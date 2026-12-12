"""Build demo/index.html, the walkthrough page, from a finished run. Every number on the page comes from the run's files.

  uv run python scripts/build_demo.py                      # reads out/two-key (run `airlock run` and `airlock eval` first)
  uv run python scripts/build_demo.py --out out/two-key --leak out/leak_eval.json --stress out/stress_eval.json

Optional inputs (a block is left off the page when its file is missing):
  --leak    the red-team result written by scripts/leak_eval.py
  --stress  the stress-set result written by scripts/stress_eval.py

The page shows the sample checks' invented payer and donor names on the "stays on this computer" side on
purpose: the point is what stays versus what is sent. Never build it from real MCFB data.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Example checks offered at the top of the page: one per kind of outcome, labelled from the check's own result so
# the labels stay true after a new run. A preferred scan is used when it still has that outcome.
EXAMPLE_KINDS = ["No ID on the slip", "A note on the slip", "Words and numbers disagree", "A person decides",
                 "Claude’s reply thrown out", "Probably a new donor"]
PREFERRED = ["SCAN-0001", "SCAN-0002", "SCAN-0026", "SCAN-0045", "SCAN-0027", "SCAN-0023"]
PRICE_IN, PRICE_OUT = 4.0, 20.0  # Claude Opus 5.5 list price, $ per million tokens
CHECKS_PER_DAY = 75  # the CEO's figure: "I get like 75 donors a day"
MAIL_DAYS = 50  # our assumption for one holiday mail season; the page lists it under "What we assumed"
LABELS = {
    "thank_you_card": ("Thank-you card, gift of $100 or more", "Donor Relations"),
    "returning_donor_thanks": ("First gift in a year or more", "Donor Relations"),
    "fund_designation": ("Restricted or unclear fund", "Accounting"),
    "new_donor_welcome": ("Welcome a new donor", "Donor Relations"),
    "email_only_preference": ("Email only, stop the mail", "Donor Relations"),
    "tribute_acknowledgment": ("Tribute gift, send a card", "Donor Relations"),
    "monthly_giving_interest": ("Asked about monthly giving", "Donor Relations"),
    "address_change": ("New address on the slip", "Development Coordinator"),
    "mail_opt_out": ("Take off the mailing list", "Donor Relations"),
    "read_the_note": ("Part of the note withheld from Claude: read the paper", "Development Coordinator"),
}

# What kind of value each payload field holds. The airlock module is the source of truth
# (FIELD_KINDS, CANDIDATE_FIELD_KINDS); this copy is used only if that import is not available.
FALLBACK_FIELD_KINDS = {
    "scan_ref": "ref", "deposit_batch": "ref", "deposit_date": "date", "check_date": "date",
    "amount_numeric": "number", "amount_written": "number", "amounts_disagree": "flag",
    "payer_kind": "label", "people_on_check": "number", "payer_zip_in_service_area": "flag",
    "reply_slip_present": "flag", "slip_appeal_code": "code", "slip_donor_id": "id",
    "barcode_donor_id": "id", "barcode_appeal_code": "code", "slip_id_not_on_file": "flag",
    "memo_redacted": "text", "slip_note_redacted": "text",
}
FALLBACK_CANDIDATE_KINDS = {
    "donor_id": "id", "found_by": "label", "surname_match": "label", "first_name_match": "label",
    "people_on_check_matched": "number", "people_on_record": "number", "zip_match": "flag",
    "record_type": "label", "monthly_status": "label", "do_not_solicit": "flag",
    "gifts_since_2024": "number", "check_gifts_since_2024": "number", "usual_gift": "number",
    "largest_gift": "number", "days_since_last_gift": "number", "past_holiday_mail_gifts": "number",
    "amount_vs_history": "label",
}

# The manifest for the "what is sent, field by field" screen. It mirrors docs/DATA_RULES.md.
# Each row: input columns, what happens to them (current airlock / first version), and the payload fields that result.
# how: stays | derived | checked | filtered | sent
MANIFEST_CHECK = [
    (["scan_id"], "sent", "sent as the reference for this check", None, ["scan_ref"]),
    (["deposit_batch"], "sent", "sent as is", None, ["deposit_batch"]),
    (["deposit_date", "check_date"], "sent", "sent as dates", None, ["deposit_date", "check_date"]),
    (["check_number"], "stays", "stays on this computer", None, []),
    (["amount_numeric"], "sent", "sent as a number", None, ["amount_numeric"]),
    (["amount_written"], "sent", "sent as a number, plus: do the two differ", None, ["amount_written", "amounts_disagree"]),
    (["payer_name_printed"], "derived", "stays here; kind of payer and head count go", None, ["payer_kind", "people_on_check"]),
    (["payer_zip"], "derived", "stays here; becomes one yes/no", None, ["payer_zip_in_service_area"]),
    (["memo_line"], "filtered", "word filter: unlisted words are replaced",
     "name words on file and long numbers replaced", ["memo_redacted"]),
    (["reply_slip_present"], "sent", "sent as yes/no", None, ["reply_slip_present"]),
    (["reply_slip_appeal_code"], "checked", "sent only if it is in the appeal list", "sent as is", ["slip_appeal_code"]),
    (["reply_slip_id_printed"], "checked", "sent only if it is an ID in the donor file", "sent as is", ["slip_donor_id", "slip_id_not_on_file"]),
    (["reply_slip_barcode"], "checked", "split into ID and appeal code, each checked", "split into ID and appeal code",
     ["barcode_donor_id", "barcode_appeal_code"]),
    (["reply_slip_handwritten"], "filtered", "word filter: unlisted words are replaced",
     "name words on file and long numbers replaced", ["slip_note_redacted"]),
]
MANIFEST_DONOR = [
    (["constituent_id"], "sent", "sent: MCFB's rule allows donor IDs", None, ["donor_id", "found_by"]),
    (["display_name"], "derived", "stays here; only the comparison goes", None,
     ["surname_match", "first_name_match", "people_on_check_matched", "people_on_record"]),
    (["zip"], "derived", "stays here; only the comparison goes", None, ["zip_match"]),
    (["constituent_type", "monthly_status", "do_not_solicit"], "sent", "sent as fixed labels and a yes/no", None,
     ["record_type", "monthly_status", "do_not_solicit"]),
    (["has_email", "has_phone", "assigned_to"], "stays", "stays here, like every column not listed", None, []),
    (["p2_gifts.csv"], "derived", "summarized into counts and typical amounts", None,
     ["gifts_since_2024", "check_gifts_since_2024", "usual_gift", "largest_gift", "days_since_last_gift",
      "past_holiday_mail_gifts", "amount_vs_history"]),
]

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
PLACEHOLDER = re.compile(r"\[(?:NAME|WORD|NUMBER|EMAIL|PHONE)\]")


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + words(n % 100) if n % 100 else "")
    return words(n // 1000) + " thousand" + (" " + words(n % 1000) if n % 1000 else "")


def in_words(x: float | None) -> str:
    if x is None:
        return ""
    dollars, cents = int(x), round((x - int(x)) * 100)
    w = words(dollars)
    return f"{w[0].upper()}{w[1:]} and {cents:02d}/100"


def read(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(fh)]


def to_float(s: str) -> float | None:
    try:
        return float(s.replace("$", "").replace(",", ""))
    except ValueError:
        return None


def field_kinds() -> tuple[dict, dict, bool]:
    """The airlock's own field-kind maps when it has them (the current guard), else the fallback copy."""
    try:
        from airlock.evidence import CANDIDATE_FIELD_KINDS, FIELD_KINDS
        return dict(FIELD_KINDS), dict(CANDIDATE_FIELD_KINDS), True
    except Exception:
        return FALLBACK_FIELD_KINDS, FALLBACK_CANDIDATE_KINDS, False


def word_list_size() -> int | None:
    try:
        from airlock.wordlist import SAFE_WORDS
        return len(SAFE_WORDS)
    except Exception:
        return None


def tally(payload: dict, kinds: dict, cand_kinds: dict) -> dict:
    """Count the values in one payload by kind, and the note words kept or replaced."""
    t: Counter = Counter()
    kept = replaced = notes = 0

    def add(field, v, kmap):
        nonlocal kept, replaced, notes
        if v is None:
            t["empty"] += 1
            return
        kind = {"labels": "label"}.get(kmap.get(field, "other"), kmap.get(field, "other"))
        if isinstance(v, list):
            t[kind] += len(v)
            return
        t[kind] += 1
        if kind == "text":
            notes += 1
            replaced += len(PLACEHOLDER.findall(v))
            kept += len(re.findall(r"[^\W\d_]+", PLACEHOLDER.sub(" ", v)))

    for k, v in payload.items():
        if k == "candidates":
            for c in v:
                for ck, cv in c.items():
                    add(ck, cv, cand_kinds)
        else:
            add(k, v, kinds)
    out = {k: t.get(k, 0) for k in ("number", "flag", "label", "id", "code", "date", "ref", "text", "other", "empty")}
    out.update(values=sum(v for k, v in t.items() if k != "empty"), kept=kept, replaced=replaced, notes=notes,
               cands=len(payload.get("candidates", [])))
    return out


def payload_tally(entry: dict, kinds: dict, cand_kinds: dict) -> dict:
    """The guard's own count for this payload when the receipt has it ("checked"), else the count made here."""
    t = tally(entry["payload"], kinds, cand_kinds)
    ch = entry.get("checked")
    if ch:
        for k in ("number", "flag", "label", "id", "code", "date", "ref", "text"):
            t[k] = ch.get(k, t[k])
        t.update(values=ch.get("values", t["values"]), kept=ch.get("note_words_kept", t["kept"]),
                 replaced=ch.get("note_words_replaced", t["replaced"]), notes=ch.get("text", t["notes"]), other=0)
    return t


def example_kind(c: dict) -> str:
    """Which kind of example a check is, from its own outcome in this run."""
    reply, ev, row = c["reply"], c["ev"] or {}, c["row"]
    cand_ids = {k["donor_id"] for k in ev.get("candidates", [])}
    if reply and reply["decision"] == "MATCH" and reply["donor_id"] not in cand_ids:
        return "Claude’s reply thrown out"
    if ev.get("amounts_disagree"):
        return "Words and numbers disagree"
    if c["t"] == "NEW":
        return "Probably a new donor"
    if c["t"] == "PERSON":
        return "A person decides"
    if row["reply_slip_handwritten"]:
        return "A note on the slip"
    if not row["reply_slip_id_printed"] and not row["reply_slip_barcode"]:
        return "No ID on the slip"
    return "ID on the slip"


def rule_quote() -> list[str]:
    """MCFB's 'stays out' lines, read from docs/DATA_RULES.md so the page quotes the same text the repo records."""
    text = (ROOT / "docs" / "DATA_RULES.md").read_text()
    m = re.search(r"Stays out:\n((?:- .*\n)+)", text)
    lines = [ln[2:].strip() for ln in m.group(1).splitlines()] if m else []
    keep = [ln for ln in lines if re.search(r"check images|donor names", ln, re.I)]
    return keep or lines


def call_costs(receipt: dict, effort: str | None) -> dict[str, dict]:
    """Token counts for this run's own calls, looked up in the replay cache by each payload's cache key."""
    try:
        from airlock.claude_key import cache_key
        from airlock.evidence import CheckEvidence
    except Exception:
        return {}
    out = {}
    for p in receipt.get("payloads", []):
        try:
            key = cache_key(CheckEvidence.model_validate(p["payload"]), effort or "medium")
            meta = json.loads((ROOT / ".cache" / "claude" / f"{key}.json").read_text()).get("meta", {})
        except Exception:
            continue
        if meta.get("output_tokens"):
            out[p["scan_ref"]] = meta
    return out


def optional_json(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path) if Path(path).is_absolute() else ROOT / path
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def stress_view(stress_path: str | None) -> dict | None:
    """One mark per stress check, for the dot matrix on the page, and a printed name or two per kind of trouble.
    Read from stress_eval_rows.csv, which scripts/stress_eval.py writes next to its JSON. All names are invented."""
    if not stress_path:
        return None
    rows_path = (Path(stress_path) if Path(stress_path).is_absolute() else ROOT / stress_path).with_name("stress_eval_rows.csv")
    if not rows_path.exists():
        return None
    on_file: dict[str, str] = {}
    for f in (ROOT / "data" / "stress" / "stress_donors.csv",):
        if f.exists():
            on_file.update({r["constituent_id"]: r["display_name"] for r in read(f)})
    dots: dict[str, str] = defaultdict(str)
    examples: dict[str, list[str]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for r in read(rows_path):
        right, is_new = r["final_donor"] == r["truth"], r["truth"] == "NEW"
        tier = r["tier"]
        # A ready to key, C one-glance confirm, P to a person with the right record suggested, Q to a person,
        # N called new and is new, X wrong (a wrong donor, or an existing donor called new).
        mark = {"AUTO": "A" if right else "X", "CONFIRM": "C" if right else "X",
                "NEW": "N" if is_new else "X"}.get(tier, "P" if right else "Q")
        dots[r["class"]] += mark
        if (r["class"], r["variant"]) not in seen and len(examples[r["class"]]) < 2:
            seen.add((r["class"], r["variant"]))
            name = on_file.get(r["truth"], "")
            same = re.sub(r"[^A-Z]", "", name.upper()) == re.sub(r"[^A-Z]", "", r["payer"].upper())
            examples[r["class"]].append(r["payer"] if is_new or not name or (same and name.isascii() and "'" not in name and "-" not in name)
                                        else f"{r['payer']} = {name}")
    return {"dots": dict(dots), "examples": dict(examples)}


def type_str(ann) -> str:
    """A field's type the way it reads in the source: Literal["MATCH", "REVIEW", "NEW"], str | None, list[Action]."""
    import types
    import typing
    origin, args = typing.get_origin(ann), typing.get_args(ann)
    if origin is typing.Literal:
        return "Literal[" + ", ".join(json.dumps(a) for a in args) + "]"
    if origin in (typing.Union, types.UnionType):
        return " | ".join(type_str(a) for a in args)
    if origin is list:
        return f"list[{type_str(args[0])}]"
    if ann is type(None):
        return "None"
    return getattr(ann, "__name__", str(ann))


def schemas() -> dict:
    """The Pydantic models Claude is sent and answers in, read from the code so the page shows the real fields."""
    from airlock.claude_key import Action, Decision
    from airlock.evidence import CandidateEvidence, CheckEvidence
    return {m.__name__: {"extra": m.model_config.get("extra"),
                         "fields": [[n, type_str(f.annotation)] for n, f in m.model_fields.items()]}
            for m in (CheckEvidence, CandidateEvidence, Decision, Action)}


def off_list(run_dir: Path) -> list[str] | None:
    """Checks where Claude matched a donor ID it was never given, in an earlier run kept on disk (None if absent)."""
    try:
        dec = json.loads((run_dir / "decisions.json").read_text())
        rec = json.loads((run_dir / "privacy_receipt.json").read_text())
    except Exception:
        return None
    ids = {p["scan_ref"]: {c["donor_id"] for c in p["payload"].get("candidates", [])} for p in rec["payloads"]}
    return [r["scan_id"] for r in dec["decisions"] if (r.get("claude") or {}).get("decision") == "MATCH"
            and r["claude"].get("donor_id") not in ids.get(r["scan_id"], set())]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/two-key")
    ap.add_argument("--leak", default="out/leak_eval.json", help="red-team result (optional)")
    ap.add_argument("--stress", default="out/stress_eval.json", help="stress-set result (optional)")
    ap.add_argument("--repeat", default="out/repeat_eval.json", help="run-to-run agreement (optional)")
    ap.add_argument("--earlier", default="out/two-key-v1", help="an earlier run, for Claude answers code threw out (optional)")
    ap.add_argument("--template", default="demo/template.html",
                    help="demo/template.html is the one-page video; demo/template.v2.html is the older step-by-step walk")
    ap.add_argument("--html", default="demo/index.html", help="where to write the page")
    args = ap.parse_args()
    run = ROOT / args.out

    from airlock.load import DEFAULTS
    from airlock.normalize import parse_donor_name, parse_payer

    decisions = json.loads((run / "decisions.json").read_text())
    score = json.loads((run / "eval.json").read_text())
    score.pop("misses", None)  # individual answer rows are never shown or read here
    receipt = json.loads((run / "privacy_receipt.json").read_text())
    entries = {p["scan_ref"]: p for p in receipt["payloads"]}
    scan_rows = read(DEFAULTS["checks"])
    scans = {r["scan_id"]: r for r in scan_rows}
    towns = {r["zip"]: r["town"] for r in read(DEFAULTS["zips"])}
    # Invented sample donor names and ZIPs, shown only on the "stays on this computer" side of the page.
    donors = {r["constituent_id"]: r for r in read(DEFAULTS["donors"])}
    sample_run = decisions["meta"].get("inputs", {}).get("checks") == Path(DEFAULTS["checks"]).name
    if not sample_run or any(r["scan_id"] not in scans for r in decisions["decisions"]):
        raise SystemExit("build_demo.py only builds from a run on the invented sample data in data/sample/. Never from real exports.")

    kinds, cand_kinds, guard_v2 = field_kinds()

    gifts: dict[str, list[dict]] = defaultdict(list)
    for g in read(DEFAULTS["gifts"]):
        gifts[g["constituent_id"]].append(g)

    # Why-this-exists counts, from the sample files.
    surnames: Counter = Counter()
    people_donors = 0
    for d in donors.values():
        parsed = parse_donor_name(d["display_name"], d["constituent_type"])
        if parsed.surnames:
            people_donors += 1
            surnames.update(parsed.surnames)
    why = {
        "donors": len(donors), "people_donors": people_donors, "surnames": len(surnames),
        "per_surname": round(people_donors / max(len(surnames), 1)),
        "checks": len(scan_rows),
        "no_id": sum(1 for r in scan_rows if not r["reply_slip_id_printed"] and not r["reply_slip_barcode"]),
        "notes": sum(1 for r in scan_rows if r["reply_slip_handwritten"]),
        "note_kinds": len({r["reply_slip_handwritten"].strip().lower() for r in scan_rows if r["reply_slip_handwritten"].strip()}),
        "memos": sum(1 for r in scan_rows if r["memo_line"]),
        "conflicts": sum(1 for r in scan_rows if r["amount_numeric"] and r["amount_written"]
                         and to_float(r["amount_written"]) is not None and to_float(r["amount_written"]) != to_float(r["amount_numeric"])),
        "quote": rule_quote(),
    }
    # amount_written may be in words; count conflicts from the payloads when the receipt has them all
    if len(entries) == len(scan_rows):
        why["conflicts"] = sum(1 for p in entries.values() if p["payload"].get("amounts_disagree"))

    costs = call_costs(receipt, decisions["meta"].get("effort"))
    tok_in = sum(m.get("input_tokens", 0) + m.get("cache_read_input_tokens", 0) * 0.05
                 + m.get("cache_creation_input_tokens", 0) * 1.25 for m in costs.values())
    tok_out = sum(m.get("output_tokens", 0) for m in costs.values())
    cost = tok_in * PRICE_IN / 1e6 + tok_out * PRICE_OUT / 1e6

    def same_surname(payer: str, skip: set[str]) -> list[dict]:
        sur = {part.split()[-1].lower() for part in re.split(r"\s*&\s*|\s+and\s+", payer, flags=re.I) if part.split()}
        return [{"id": i, "name": d["display_name"], "zip": d["zip"], "type": d["constituent_type"]} for i, d in donors.items()
                if i not in skip and sur & {w.lower() for w in re.findall(r"[A-Za-z'\-]+", d["display_name"])}]

    def local_donor(did: str) -> dict:
        d = donors[did]
        gs = sorted(gifts.get(did, []), key=lambda g: g.get("gift_date", ""))
        last = gs[-1] if gs else None
        return {"id": did, "name": d["display_name"], "zip": d["zip"], "type": d["constituent_type"],
                "monthly": d.get("monthly_status", ""), "dns": d.get("do_not_solicit", ""),
                "other": {k: d.get(k, "") for k in ("has_email", "has_phone", "assigned_to")},
                "gifts": len(gs),
                "last": last["gift_date"] if last else ""}

    checks = []
    for r in decisions["decisions"]:
        s = scans[r["scan_id"]]
        entry = entries.get(r["scan_id"]) or {}
        payload = entry.get("payload")
        cand_ids = [k["donor_id"] for k in (payload or {}).get("candidates", [])]
        others = same_surname(s["payer_name_printed"], set(cand_ids))
        num = to_float(s["amount_numeric"]) if s["amount_numeric"] else None
        wr = (payload or {}).get("amount_written") or num
        parsed = parse_payer(s["payer_name_printed"])
        meta = costs.get(r["scan_id"])
        checks.append({
            "id": r["scan_id"], "b": r["batch"], "t": r["tier"], "k": r["key_id"], "amt": r["amount_to_record"],
            "ap": r["appeal"], "fund": r["fund"], "q": r["question"], "note": r["amount_note"], "why": r["reason"],
            "rules": [r["rules"]["decision"], r["rules"]["donor_id"], r["rules"]["reason"]],
            "reply": r.get("claude"),
            "tok": [meta.get("input_tokens", 0) + meta.get("cache_read_input_tokens", 0) + meta.get("cache_creation_input_tokens", 0),
                    meta.get("output_tokens", 0)] if meta else None,
            "acts": [a["detail"] for a in r["actions"]],
            "row": s,
            "paper": {"town": towns.get(s["payer_zip"], ""), "num": num, "words": in_words(wr),
                      "slip": s["reply_slip_present"].lower() in ("yes", "true", "1")},
            "parsed": {"kind": parsed.kind, "people": [[p.first, p.middle, p.last] for p in parsed.people],
                       "surnames": list(parsed.surnames)},
            "ev": payload, "sent": bool(entry.get("sent")), "sha": entry.get("sha256", ""), "hits": r.get("leak_hits") or [],
            "tally": payload_tally(entry, kinds, cand_kinds) if payload else None,
            "loc": [local_donor(i) for i in cand_ids if i in donors],
            "near": others[:2], "more": max(0, len(others) - 2),
        })

    # How the two keys combined on this run (all counted from decisions.json).
    rows = decisions["decisions"]

    def cid(r):
        return (r.get("claude") or {}).get("donor_id")

    def cdec(r):
        return (r.get("claude") or {}).get("decision")

    sent_ids = {p["scan_ref"]: {k["donor_id"] for k in p["payload"].get("candidates", [])} for p in receipt["payloads"]}
    both_same = [r for r in rows if r["rules"]["decision"] == "MATCH" and cdec(r) == "MATCH" and r["rules"]["donor_id"] == cid(r)]
    cross = {
        "rules_match": sum(1 for r in rows if r["rules"]["decision"] == "MATCH"),
        "rules_review": sum(1 for r in rows if r["rules"]["decision"] == "REVIEW"),
        "rules_new": sum(1 for r in rows if r["rules"]["decision"] == "NEW"),
        "claude_match": sum(1 for r in rows if cdec(r) == "MATCH"),
        "claude_review": sum(1 for r in rows if cdec(r) == "REVIEW"),
        "claude_new": sum(1 for r in rows if cdec(r) == "NEW"),
        "claude_none": sum(1 for r in rows if not r.get("claude")),
        "both_same": len(both_same),
        "both_same_auto": sum(1 for r in both_same if r["tier"] == "AUTO"),
        "both_same_confirm": sum(1 for r in both_same if r["tier"] == "CONFIRM"),
        "rules_match_to_person": sum(1 for r in rows if r["rules"]["decision"] == "MATCH" and r["tier"] == "PERSON"),
        "claude_only_confirm": sum(1 for r in rows if r["tier"] == "CONFIRM" and r not in both_same),
        "off_list": [r["scan_id"] for r in rows if cdec(r) == "MATCH" and cid(r) not in sent_ids.get(r["scan_id"], set())],
    }

    by_kind: dict[str, list[str]] = defaultdict(list)
    for c in sorted(checks, key=lambda c: (c["id"] not in PREFERRED, c["id"])):
        by_kind[example_kind(c)].append(c["id"])
    featured = [{"id": by_kind[k][0], "label": k} for k in EXAMPLE_KINDS if by_kind.get(k)]

    acts = Counter(t for r in rows for t in (a["type"] for a in r["actions"]))
    with open(run / "batch_totals.csv", newline="") as fh:
        totals = list(csv.DictReader(fh))
    held = sum(1 for r in rows if r.get("leak_hits"))
    data = {
        "generated": decisions["meta"].get("generated"), "model": decisions["meta"].get("model"),
        "effort": decisions["meta"].get("effort"),
        "featured": featured,
        "why": why, "checks": checks, "score": score, "cross": cross,
        "privacy": receipt.get("leak_guard", {}), "payloads": sum(1 for p in receipt["payloads"] if p.get("sent")), "held": held,
        "guard": {"v2": guard_v2, "words": word_list_size(),
                  "name_words": receipt.get("leak_guard", {}).get("forbidden_name_tokens")},
        "manifest": {"check": MANIFEST_CHECK, "donor": MANIFEST_DONOR, "kinds": kinds, "cand_kinds": cand_kinds},
        "cost": {"total": round(cost, 2), "per_check": round(cost / len(costs), 4), "calls": len(costs),
                 "season": round(cost / len(costs) * CHECKS_PER_DAY * MAIL_DAYS, 0),
                 "per_day": CHECKS_PER_DAY, "days": MAIL_DAYS} if costs else None,
        "follow_ups": [{"label": LABELS.get(t, (t.replace("_", " ").capitalize(), ""))[0], "owner": LABELS.get(t, ("", ""))[1], "n": n}
                       for t, n in acts.most_common()],
        "totals": [{"b": t["batch"], "checks": int(t["checks"]), "total": float(t["total_to_record"]),
                    "backpack": float(t["backpack_restricted_total"]), "conflicts": int(t["amount_conflicts"])} for t in totals],
        "leak": optional_json(args.leak), "stress": optional_json(args.stress), "repeat": optional_json(args.repeat),
        "stress_view": stress_view(args.stress),
        # The one figure on the page that no script reproduces: the second build's red-team count, recorded at 12:51.
        "leak_mid": optional_json("data/redteam_history.json"),
        "assume": {"per_day": CHECKS_PER_DAY, "days": MAIL_DAYS},
        "schema": schemas(),
        "earlier_off_list": off_list(ROOT / args.earlier),
    }
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    template = Path(args.template) if Path(args.template).is_absolute() else ROOT / args.template
    html = template.read_text().replace("__DATA__", blob)
    target = Path(args.html) if Path(args.html).is_absolute() else ROOT / args.html
    target.write_text(html)
    cost_note = f"cost ${cost:.2f} over {len(costs)} calls" if costs else "no token counts found in the replay cache"
    print(f"Wrote {target} ({len(html) // 1024} KB) from {run.relative_to(ROOT)}: {len(checks)} checks, {cost_note}; "
          f"guard {'current' if guard_v2 else 'first version'}; leak {'yes' if data['leak'] else 'no'}; stress {'yes' if data['stress'] else 'no'}; repeat {'yes' if data['repeat'] else 'no'}")


if __name__ == "__main__":
    main()
