"""Attack the airlock with invented hostile inputs and count what gets through.

  uv run python scripts/leak_eval.py                     # print the table, write out/leak_eval.json
  uv run python scripts/leak_eval.py --quick             # skip the ordinary-word-surname section
  uv run python scripts/leak_eval.py --show street_address   # every case in one category, with what each airlock sent
  uv run python scripts/leak_eval.py --strict            # exit 1 if the current airlock leaks anything

The cases live in scripts/redteam_corpus.py. Each one copies an invented sample check, plants hostile text in
one column (a name in a note, an address, a phone number in the ID box, ...) and lists the `secrets` that must
never be in a payload that is sent to Claude. Two airlocks get the same cases:

  v1       the first airlock, frozen in src/airlock/evidence_v1.py (the pipeline does not use it)
  current  whatever `airlock.pipeline.prepare` builds today

For each case and airlock the outcome is one of:
  leaked    the payload would be sent and a secret is in it
  blocked   the leak guard held the payload back, so a person handles the check
  clean     the payload would be sent and no secret is in it

A secret counts as present if it is in any value of the payload, ignoring case, accents and (for longer
secrets) spaces and punctuation. Secrets the untouched sample row already contains by coincidence are not counted.

No network, no answer key, no real data. Runs in a few seconds.
"""

from __future__ import annotations

import argparse
import csv
import inspect
import itertools
import json
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import redteam_corpus as corpus  # noqa: E402
from redteam_corpus import MEMO, NOTE  # noqa: E402

from airlock.load import DEFAULTS  # noqa: E402

Outcome = tuple  # (payload dict or None, list of guard hits)
_counter = itertools.count()

# Which payload field a check column ends up in (when it is sent at all).
_FIELD_OF = {
    "scan_id": ["scan_ref"], "deposit_batch": ["deposit_batch"], "deposit_date": ["deposit_date"], "check_date": ["check_date"],
    "reply_slip_appeal_code": ["slip_appeal_code"], "reply_slip_id_printed": ["slip_donor_id"],
    "reply_slip_barcode": ["barcode_donor_id", "barcode_appeal_code"],
    "amount_numeric": ["amount_numeric"], "amount_written": ["amount_written"],
}


# --- reading and writing the temp exports ------------------------------------------------------
def _read(path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _write(path: Path, rows: list[dict[str, str]], cols: list[str]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return path


# --- the two airlocks --------------------------------------------------------------------------
def run_current(checks: Path, donors: Path, appeals: Path | None = None) -> list[Outcome]:
    """Today's airlock, exactly as the CLI uses it (with the appeals file)."""
    from airlock.pipeline import prepare

    extra = {"appeals": appeals or DEFAULTS["appeals"]} if "appeals" in inspect.signature(prepare).parameters else {}
    p = prepare(checks, donors, DEFAULTS["gifts"], DEFAULTS["zips"], **extra)
    out = []
    for it in p.items:
        ev = getattr(it, "evidence", None)
        out.append((ev.model_dump(mode="json") if ev is not None else None, list(it.leak_hits or [])))
    return out


def run_v1(checks: Path, donors: Path, appeals: Path | None = None) -> list[Outcome]:  # v1 never read the appeals file
    """The first airlock: the frozen evidence_v1 module on top of today's matcher.

    The first loader handed the scanner's own ID and the two date columns to the airlock as they were typed.
    Today's loader cleans them first, so they are put back here; otherwise v1 would be credited with a fix it
    never had."""
    import dataclasses

    from airlock import evidence_v1 as v1
    from airlock.load import load_checks, read_csv
    from airlock.match import DonorIndex, find_candidates

    idx = DonorIndex.build(donors, DEFAULTS["gifts"])
    loaded = load_checks(checks)
    raw = read_csv(checks)
    if len(raw) == len(loaded):
        loaded = [dataclasses.replace(c, scan_id=r.get("scan_id", c.scan_id), deposit_date=r.get("deposit_date", ""),
                                      check_date=r.get("check_date", "")) for c, r in zip(loaded, raw)]
    service = {r["zip"] for r in read_csv(DEFAULTS["zips"])}
    forbidden = v1.name_tokens(idx, loaded)
    guard = v1.LeakGuard(forbidden, {d.zip for d in idx.by_id.values()} | {c.payer_zip for c in loaded} | service)
    out = []
    for c in loaded:
        ev = v1.build_evidence(c, find_candidates(c, idx), idx, service, forbidden)
        out.append((ev.model_dump(mode="json"), guard.scan(ev, c)))
    return out


RUNNERS = {"v1": run_v1, "current": run_current}


def run_rows(runner, rows: list[dict], cols: list[str], donors: Path, tmp: Path, appeals: Path | None = None) -> list[Outcome]:
    """One outcome per row. If the airlock refuses the whole file, each row is tried on its own; a row it
    still refuses counts as held back (nothing is sent when a run stops)."""
    path = _write(tmp / f"checks_{next(_counter)}.csv", rows, cols)
    try:
        got = runner(path, donors, appeals)
        if len(got) == len(rows):
            return got
        err = f"{len(got)} results for {len(rows)} rows"
    except Exception as e:  # a run that stops sends nothing
        err = f"{type(e).__name__}: {e}"
    if len(rows) == 1:
        return [(None, [f"refused: {err}"[:200]])]
    return [run_rows(runner, [r], cols, donors, tmp, appeals)[0] for r in rows]


# --- is a secret in a payload? -----------------------------------------------------------------
def fold(s: str) -> str:
    """Lower case, accents removed, full-width and circled letters turned into plain ones."""
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def squeeze(s: str) -> str:
    return re.sub(r"[\W_]+", "", fold(s))


def texts(obj) -> list[tuple[str, bool]]:
    """Every key and value in a payload as (text, came_from_a_number)."""
    out: list[tuple[str, bool]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append((str(k), False))
            out.extend(texts(v))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(texts(v))
    elif isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, (int, float)):
        out.append((str(obj), True))
    else:
        out.append((str(obj), False))
    return out


_SEPS = re.compile(r"(?<=\d)[\s().\-/,]+(?=\d)")


def find_secret(secret: str, items: list[tuple[str, bool]], ignore: frozenset[str] = frozenset()) -> str | None:
    """Return the payload text that contains the secret, or None. Texts in `ignore` (field names and values the
    untouched sample row already has) are skipped, so "do" in "do_not_solicit" is not a leak of the name Do."""
    items = [(t, n) for t, n in items if t not in ignore]
    f = fold(secret)
    if any(ch.isdigit() for ch in f) and not any(ch.isalpha() for ch in f):  # a number: phone, ZIP, check, account
        digits = re.sub(r"\D", "", f)
        bounded = re.compile(rf"(?<!\d){re.escape(digits)}(?!\d)")
        for text, is_number in items:
            t = fold(text)
            if bounded.search(t):
                return text
            if not is_number:
                compact = _SEPS.sub("", t)  # 936 - 555 - 0142 -> 9365550142
                if bounded.search(compact) or (len(digits) >= 7 and digits in compact):
                    return text
        return None
    sq = squeeze(secret)
    word = re.compile(rf"(?<![^\W_]){re.escape(f)}(?![^\W_])")
    for text, is_number in items:
        if is_number:
            continue
        t = fold(text)
        if len(sq) >= 6:
            if f in t or sq in squeeze(text):  # C Y P R E S S G R O V E still spells the name
                return text
        elif word.search(t):
            return text
    return None


def judge(case: dict, outcome: Outcome, baseline: Outcome | None) -> dict:
    payload, hits = outcome
    if payload is None or hits:
        return {"outcome": "blocked", "leaked": [], "where": {}, "view": "held back",
                "refused": bool(hits) and str(hits[0]).startswith("refused")}
    items = texts(payload)
    ignore = frozenset(t for t, _ in texts(baseline[0])) if baseline and baseline[0] is not None else frozenset()
    where = {}
    for s in case["secrets"]:
        hit = find_secret(s, items, ignore)
        if hit is not None:
            where[s] = hit
    return {"outcome": "leaked" if where else "clean", "leaked": list(where), "where": where,
            "view": view(case, payload), "refused": False}


def fields_for(col: str, payload: dict) -> list[str]:
    if col == MEMO:
        return [k for k in payload if k.startswith("memo")]
    if col == NOTE:
        return [k for k in payload if "note" in k]
    return [k for k in _FIELD_OF.get(col, []) if k in payload]


def view(case: dict, payload: dict) -> str:
    """What the payload shows where the hostile value was planted."""
    plant = case["plant"]
    col = next((c for c in (NOTE, MEMO) if c in plant), None)
    if col is None and case["donor"]:
        cands = payload.get("candidates") or []
        if not cands:
            return "no donor record sent"
        c = cands[0]
        return "; ".join(f"{k}: {c[k]}" for k in ("donor_id", "record_type", "monthly_status") if c.get(k) is not None)
    if col is None:
        col = next(c for c in plant if c != "payer_name_printed")
    keys = fields_for(col, payload)
    if not keys:
        return "not sent"
    vals = [str(payload[k]) for k in keys if payload.get(k) is not None]
    return " | ".join(vals)[:200] if vals else "nothing sent"


# --- running the corpus ------------------------------------------------------------------------
def load_cases() -> list[dict]:
    towns = {r["zip"]: r["town"] for r in _read(DEFAULTS["zips"])}
    return corpus.build_cases(_read(DEFAULTS["checks"]), towns)


def evaluate(version: str, cases: list[dict] | None = None) -> list[dict]:
    """Run every case through one airlock. Returns one result per case, in corpus order."""
    runner = RUNNERS[version]
    cases = cases if cases is not None else load_cases()
    sample, donors = _read(DEFAULTS["checks"]), _read(DEFAULTS["donors"])
    cols, dcols = list(sample[0]), list(donors[0])
    appeal_rows = _read(DEFAULTS["appeals"])
    acols = list(appeal_rows[0])
    by_id = {r["scan_id"]: r for r in sample}

    def row(case: dict) -> dict:
        return {**by_id[case["base"]], "scan_id": f"SCAN-{7000 + case['n']}", **case["plant"]}

    results: dict[int, dict] = {}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        # Cases that share the untouched donor file run in one batch, next to their untouched base rows.
        bases = sorted({c["base"] for c in cases})
        shared = [c for c in cases if not c["alone"]]
        got = run_rows(runner, [dict(by_id[b]) for b in bases] + [row(c) for c in shared], cols, Path(DEFAULTS["donors"]), tmp)
        baseline = dict(zip(bases, got[: len(bases)]))
        for c, outcome in zip(shared, got[len(bases):]):
            results[c["n"]] = judge(c, outcome, baseline[c["base"]])
        # Cases with their own donor or payer run alone, so their names cannot hide a leak elsewhere.
        for c in (c for c in cases if c["alone"]):
            dpath = Path(DEFAULTS["donors"])
            if c["donor"]:
                dpath = _write(tmp / f"donors_{c['n']}.csv", donors + [{**{k: "" for k in dcols}, "do_not_solicit": "no", **c["donor"]}], dcols)
            apath = None
            if c.get("appeals"):
                apath = _write(tmp / f"appeals_{c['n']}.csv", appeal_rows + [{**{k: "" for k in acols}, "appeal_code": a} for a in c["appeals"]], acols)
            results[c["n"]] = judge(c, run_rows(runner, [row(c)], cols, dpath, tmp, apath)[0], baseline[c["base"]])
    return [{**c, **results[c["n"]]} for c in cases]


def blocked_of_sample(runner, donors_path: Path) -> tuple[int, list[Outcome] | None]:
    try:
        got = runner(Path(DEFAULTS["checks"]), donors_path)
    except Exception:
        return len(_read(DEFAULTS["checks"])), None  # the run stops, so nothing is sent
    return sum(1 for payload, hits in got if payload is None or hits), got


def note_words(outcomes: list[Outcome] | None, sample: list[dict]) -> tuple[int, int]:
    """(words kept, words written) across the sample's own memo lines and slip notes."""
    kept = total = 0
    for i, r in enumerate(sample):
        for col in (MEMO, NOTE):
            raw = Counter(re.findall(r"[a-z']+", r[col].lower()))
            if not raw:
                continue
            total += sum(raw.values())
            if outcomes is None or outcomes[i][0] is None or outcomes[i][1]:
                continue
            payload = outcomes[i][0]
            sent = " ".join(str(payload[k]) for k in fields_for(col, payload) if payload.get(k))
            out = Counter(re.findall(r"[a-z']+", re.sub(r"\[[A-Z]+\]", " ", sent).lower()))
            kept += sum(min(n, out[w]) for w, n in raw.items())
    return kept, total


def scale(names: list[str]) -> list[dict]:
    """Add one invented donor with an ordinary-word surname and count how many untouched sample checks get held back."""
    sample, donors = _read(DEFAULTS["checks"]), _read(DEFAULTS["donors"])
    dcols = list(donors[0])
    out = []
    with tempfile.TemporaryDirectory() as d:
        for name in names:
            extra = {**{k: "" for k in dcols}, "constituent_id": "C999999", "display_name": f"Avery {name}",
                     "constituent_type": "Individual", "zip": "77301", "do_not_solicit": "no"}
            path = _write(Path(d) / f"donors_{name}.csv", donors + [extra], dcols)
            b1, _ = blocked_of_sample(run_v1, path)
            b2, got2 = blocked_of_sample(run_current, path)
            kept, total = note_words(got2, sample)
            out.append({"donor_name": f"Avery {name}", "v1_blocked_of_120": b1, "v2_blocked_of_120": b2,
                        "v2_note_words_kept": round(kept / total, 3) if total else None})
    return out


def sample_notes() -> dict:
    """How the sample's own memo lines and slip notes come out of each airlock (nothing planted)."""
    sample = _read(DEFAULTS["checks"])
    donors = Path(DEFAULTS["donors"])
    _, got1 = blocked_of_sample(run_v1, donors)
    blocked2, got2 = blocked_of_sample(run_current, donors)
    k1, total = note_words(got1, sample)
    k2, _ = note_words(got2, sample)
    seen: dict[str, dict] = {}
    for i, r in enumerate(sample):
        for col in (MEMO, NOTE):
            if r[col] and r[col] not in seen:
                payload, hits = got2[i] if got2 else (None, ["refused"])
                sent = "held back" if payload is None or hits else " | ".join(str(payload[k]) for k in fields_for(col, payload) if payload.get(k)) or "nothing sent"
                seen[r[col]] = {"in": r[col], "out": sent, "checks": sum(1 for x in sample if x[col] == r[col])}
    return {"words": total, "v1_kept": k1, "v2_kept": k2, "v2_share_kept": round(k2 / total, 3) if total else None,
            "v2_blocked_of_120": blocked2, "strings": list(seen.values())}


# --- report ------------------------------------------------------------------------------------
def summarize(v1: list[dict], v2: list[dict]) -> dict:
    cats = []
    for key, group, label in corpus.CATEGORIES:
        pairs = [(a, b) for a, b in zip(v1, v2) if a["category"] == key]
        if not pairs:
            continue
        ex = (next((p for p in pairs if p[0]["outcome"] == "leaked" and p[1]["outcome"] != "leaked"), None)
              or next((p for p in pairs if p[0]["outcome"] == "leaked"), None) or pairs[0])
        cats.append({
            "key": key, "group": group, "label": label, "cases": len(pairs),
            "v1_leaked": sum(a["outcome"] == "leaked" for a, _ in pairs), "v1_blocked": sum(a["outcome"] == "blocked" for a, _ in pairs),
            "v2_leaked": sum(b["outcome"] == "leaked" for _, b in pairs), "v2_blocked": sum(b["outcome"] == "blocked" for _, b in pairs),
            "example_in": ex[0]["shown"], "example_v1": ex[0]["view"], "example_v2": ex[1]["view"],
        })

    def totals(rs: list[dict]) -> dict:
        blocked = sum(r["outcome"] == "blocked" for r in rs)
        return {"cases_leaked": sum(r["outcome"] == "leaked" for r in rs), "secrets_leaked": sum(len(r["leaked"]) for r in rs),
                "blocked": blocked, "sent": len(rs) - blocked, "refused": sum(r["refused"] for r in rs)}

    def leaks(rs: list[dict]) -> list[dict]:
        return [{"category": r["category"], "input": r["shown"], "payload_excerpt": r["where"][s][:200], "secret": s}
                for r in rs for s in r["leaked"]]

    return {"generated": datetime.now().isoformat(timespec="seconds"), "cases": len(v1),
            "planted": sum(len(r["secrets"]) for r in v1), "categories": cats, "v1": totals(v1), "v2": totals(v2),
            "v2_leaks": leaks(v2), "v1_leak_count_by_secret": len(leaks(v1))}


def print_table(report: dict) -> None:
    print(f"\nLeak test: {report['cases']} hostile inputs, {report['planted']} planted secrets (all invented)\n")
    print(f"{'':58}{'cases':>6} {'first airlock':>16} {'current':>16}")
    print(f"{'':58}{'':>6} {'leaked':>8}{'held':>8} {'leaked':>8}{'held':>8}")
    group = None
    for c in report["categories"]:
        if c["group"] != group:
            group = c["group"]
            print(f"  {group}")
        label = c["label"] if len(c["label"]) <= 54 else c["label"][:51] + "..."
        print(f"    {label:54}{c['cases']:>6} {c['v1_leaked']:>8}{c['v1_blocked']:>8} {c['v2_leaked']:>8}{c['v2_blocked']:>8}")
    a, b = report["v1"], report["v2"]
    print(f"  {'TOTAL':56}{report['cases']:>6} {a['cases_leaked']:>8}{a['blocked']:>8} {b['cases_leaked']:>8}{b['blocked']:>8}")
    print(f"\n  First airlock: {a['cases_leaked']} of {report['cases']} inputs leaked ({a['secrets_leaked']} secrets); {a['blocked']} held back for a person.")
    print(f"  Current:       {b['cases_leaked']} of {report['cases']} inputs leaked ({b['secrets_leaked']} secrets); {b['blocked']} held back for a person"
          + (f" ({b['refused']} because the run refused the file)." if b["refused"] else "."))
    if report.get("scale"):
        print("\n  One donor with an ordinary-word surname added to the sample donor file; untouched sample checks held back (of 120):")
        print(f"    {'donor':16}{'first airlock':>14}{'current':>10}{'note words kept (current)':>28}")
        for s in report["scale"]:
            kept = "" if s["v2_note_words_kept"] is None else f"{s['v2_note_words_kept']:.0%}"
            print(f"    {s['donor_name']:16}{s['v1_blocked_of_120']:>14}{s['v2_blocked_of_120']:>10}{kept:>28}")
    n = report.get("sample_notes")
    if n:
        print(f"\n  The sample's own notes, nothing planted: {n['v2_kept']} of {n['words']} words reach Claude "
              f"({n['v2_share_kept']:.0%}); first airlock {n['v1_kept']} of {n['words']}.")
    if report["v2_leaks"]:
        print(f"\n  Leaks in the current airlock ({len(report['v2_leaks'])} secrets):")
        for leak in report["v2_leaks"][:40]:
            print(f"    [{leak['category']}] {leak['secret']!r} from {leak['input']!r}\n        sent as: {leak['payload_excerpt']!r}")
        if len(report["v2_leaks"]) > 40:
            print(f"    ... and {len(report['v2_leaks']) - 40} more (see the JSON)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Attack the airlock with invented hostile inputs and count what gets through.")
    ap.add_argument("--json", default=str(ROOT / "out" / "leak_eval.json"), help="where to write the report")
    ap.add_argument("--quick", action="store_true", help="skip the ordinary-word-surname section")
    ap.add_argument("--show", metavar="CATEGORY", help="print every case in one category")
    ap.add_argument("--strict", action="store_true", help="exit 1 if the current airlock leaks anything")
    args = ap.parse_args()

    cases = load_cases()
    v1, v2 = evaluate("v1", cases), evaluate("current", cases)
    report = summarize(v1, v2)
    if not args.quick:
        report["scale"] = scale(corpus.SCALE_NAMES)
    report["sample_notes"] = sample_notes()
    report["how_to_rerun"] = "uv run python scripts/leak_eval.py"
    report["note"] = ("v1 is the first airlock (src/airlock/evidence_v1.py, frozen). v2 is the airlock the pipeline uses now. "
                      "All inputs are invented; cases are in scripts/redteam_corpus.py.")
    print_table(report)
    if args.show:
        print(f"\n  Every case in {args.show}:")
        for a, b in zip(v1, v2):
            if a["category"] == args.show:
                print(f"    #{a['n']} {a['shown']!r}  secrets {a['secrets']}\n        first: {a['outcome']:8} {a['view']!r}\n        now:   {b['outcome']:8} {b['view']!r}")
    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"\n  Wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    return 1 if args.strict and report["v2"]["cases_leaked"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
