"""Airlock: the product. A local MCP server for the Claude desktop app.

Staff use their normal Claude subscription: no API key, no terminal. This server runs on the coordinator's
computer and is the only thing that opens the export files. Claude works through its tools, and every tool
result is de-identified: donor IDs, match flags, amounts, giving patterns, redacted notes. No tool returns
a name, address, ZIP or check number, and every result passes the leak guard on its way out.

Flow: find_check_files -> start_deposit -> get_checks / record_decisions (Claude is the second key)
      -> finish_deposit (Excel keying sheet) -> review_queue / resolve_checks (the coordinator decides in chat).

Install: double-click the .mcpb bundle (see docs/HANDOFF.md). Settings come from the environment:
  AIRLOCK_HOME     where results go (default ~/Documents/Airlock)
  AIRLOCK_EXPORTS  the folder the exports are saved in (default: Downloads, Desktop, Documents)
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel

from .claude_key import POLICY, Decision
from .decide import TIER_ORDER, Final
from .load import DEFAULTS, SAMPLE
from .pipeline import Prepared, build_finals, finish, prepare

PAGE_SIZE = 20

INSTRUCTIONS = """Airlock helps the Montgomery County Food Bank's Development Coordinator match mailed checks to Raiser's Edge donor IDs. Donor names, addresses, ZIPs and check numbers never leave this computer: Airlock reads the export files itself and gives you only de-identified evidence.

The user is not technical. Use plain, friendly words, short messages, and no jargon (don't say JSON, MCP, tool or payload).

Matching a deposit:
1. Call find_check_files. Tell the user which check-scan file and Raiser's Edge donor export you found (prefer the newest), and confirm before going on. If a file holds several bank deposits, offer to do one at a time.
2. Call start_deposit. Then, for every page, call get_checks, decide each check by the decision policy start_deposit returns, and send your decisions with record_decisions.
3. Call finish_deposit. Tell the user how many checks are ready to key, how many need them, and where the keying sheet is (offer to open it with open_results). Mention the follow-ups found (monthly-giving interest, email-only requests, address changes, tribute gifts, Backpack gifts) and the deposit totals for Accounting.
4. Offer to go through the checks that need them, one at a time, with review_queue. For each, explain the evidence in a sentence or two (for example: "The slip has no ID. Two records share the surname and ZIP: C104775 gives by check every December; C104812 gave once online."), ask them to look at the paper check and Raiser's Edge, and record their answer with resolve_checks.

Earlier work: list_deposits shows recent deposits, so you can pick up a review from another day.

Privacy rules:
- Never ask the user to attach, upload or paste export files, and never open them with any other tool or extension (file, folder or computer tools included). Airlock is the only way to work with them.
- Refer to donors only by donor ID. Never ask for a name. If the user types a donor's name, don't repeat it; remind them gently that Airlock works with donor IDs.
- Nothing is ever written into Raiser's Edge. The coordinator keys every gift from the keying sheet."""

mcp = FastMCP("airlock", instructions=INSTRUCTIONS)
_DEPOSITS: dict[str, dict] = {}
_ID = re.compile(r"^[0-9a-f]{8}$")
_BATCH_OK = re.compile(r"[A-Za-z]{0,3}[-_ ]?\d{1,8}")  # a deposit label that can be shown to Claude ("B1", "1207")


def _batch_label(label: str) -> str:
    return label if _BATCH_OK.fullmatch(label or "") else "(label kept on this computer)"


# ---------- settings and state ----------

def _env_path(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    return Path(v).expanduser() if v and "${" not in v else None  # ignore unfilled bundle placeholders


def airlock_home() -> Path:
    return _env_path("AIRLOCK_HOME") or Path.home() / "Documents" / "Airlock"


def export_folders() -> list[Path]:
    home = Path.home()
    first = _env_path("AIRLOCK_EXPORTS")
    return ([first] if first else []) + [home / "Downloads", home / "Desktop", home / "Documents"]


def _state_path(dep_id: str) -> Path:
    return airlock_home() / ".deposits" / f"{dep_id}.json"


def _prepare(files: dict, batch: str) -> Prepared:
    p = prepare(Path(files["checks"]), Path(files["donors"]), Path(files["gifts"]), Path(files["zips"]))
    if batch:
        known = sorted({_batch_label(it.check.batch) for it in p.items})
        p.items = [it for it in p.items if it.check.batch == batch]
        if not p.items:
            raise ValueError(f"No checks in that deposit batch. Batches in this file: {known}")
    return p


def _save(dep_id: str) -> None:
    dep = _DEPOSITS[dep_id]
    state = {"deposit_id": dep_id, "created": dep["created"], "files": dep["files"], "batch": dep["batch"],
             "decisions": {k: v.model_dump(mode="json") for k, v in dep["decisions"].items()},
             "person": dep["person"], "out": str(dep["out"]) if dep["out"] else None, "counts": dep.get("counts")}
    path = _state_path(dep_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1))


def _get(dep_id: str) -> dict:
    """The deposit, from memory or from disk (so work survives an app restart or a new chat)."""
    if dep_id in _DEPOSITS:
        return _DEPOSITS[dep_id]
    if not _ID.match(dep_id or "") or not _state_path(dep_id).exists():
        raise ValueError("Unknown deposit_id. Call list_deposits to find earlier work, or start_deposit to begin.")
    st = json.loads(_state_path(dep_id).read_text())
    _DEPOSITS[dep_id] = {
        "prepared": _prepare(st["files"], st["batch"]), "created": st["created"], "files": st["files"], "batch": st["batch"],
        "decisions": {k: Decision.model_validate(v) for k, v in st["decisions"].items()},
        "person": st.get("person") or {}, "out": Path(st["out"]) if st.get("out") else None, "counts": st.get("counts"),
    }
    return _DEPOSITS[dep_id]


def _safe(dep: dict, payload: dict) -> dict:
    """Every tool result passes the leak guard on its way to Claude."""
    clean, hits = dep["prepared"].guard.scrub(payload)
    if hits:
        clean["privacy_note"] = f"The leak guard removed {len(hits)} item(s) from this answer."
    return clean


def _finals(dep: dict) -> list[Final]:
    answers = {k: (d, {"source": "desktop"}) for k, d in dep["decisions"].items()}
    return build_finals(dep["prepared"], answers, True, dep["person"])


def _write(dep_id: str) -> dict:
    dep = _get(dep_id)
    if dep["out"] is None:
        label = dep["batch"] or Path(dep["files"]["checks"]).stem
        dep["out"] = airlock_home() / f"{datetime.now():%Y-%m-%d %H%M} {label}"
    answers = {k: (d, {"source": "desktop"}) for k, d in dep["decisions"].items()}
    finals, meta, summary = finish(dep["prepared"], answers, True, dep["out"], mode="two-key (Claude desktop)",
                                   model="Claude (desktop app)", person=dep["person"])
    dep["counts"] = {"checks": len(finals), "ready_to_key": summary["ready_to_key"], "needs_you": summary["needs_you"]}
    _save(dep_id)
    return {"finals": finals, "meta": meta, "summary": summary}


def _needs_you(finals: list[Final]) -> list[Final]:
    return sorted((f for f in finals if not f.ready), key=lambda f: (TIER_ORDER[f.tier], f.scan_id))


# ---------- tools ----------

def _kind(header: list[str]) -> str | None:
    h = set(header)
    if {"scan_id", "payer_name_printed"} <= h or {"scan_id", "amount_numeric"} <= h:
        return "check scans"
    if {"constituent_id", "display_name"} <= h:
        return "donor export (Raiser's Edge)"
    if {"gift_id", "constituent_id"} <= h:
        return "gift export (Raiser's Edge)"
    if {"zip", "in_mcfb_service_area"} <= h:
        return "service-area ZIP list"
    return None


@mcp.tool()
def find_check_files(folder: str = "") -> dict:
    """Find the export files Airlock can use: check-scan files, the Raiser's Edge donor export, the gift export and
    the service-area ZIP list. Looks in the exports folder from Airlock's settings, Downloads, Desktop and Documents
    (and `folder`, if given). Returns each file's location, type, row count and date, never its contents.
    The practice files that come with Airlock are marked sample_data."""
    home = Path.home()
    places = ([Path(folder).expanduser()] if folder else []) + export_folders() + [SAMPLE]
    found, seen = [], set()
    for place in places:
        if not place.is_dir():
            continue
        for path in sorted(place.glob("*.csv")) + sorted(place.glob("*/*.csv")):
            rp = path.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            try:
                with open(path, newline="", encoding="utf-8-sig") as fh:
                    reader = csv.reader(fh)
                    kind = _kind([h.strip() for h in next(reader, [])])
                    if not kind:
                        continue
                    batches, rows = set(), 0
                    for r in reader:
                        rows += 1
                        if kind == "check scans" and len(r) > 1:
                            batches.add(r[1])
            except (OSError, UnicodeDecodeError):
                continue
            item = {"file": "~/" + str(path.relative_to(home)) if home in path.parents else str(path), "kind": kind,
                    "rows": rows, "modified": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "sample_data": SAMPLE.resolve() in rp.parents}
            if kind == "check scans":
                item["deposit_batches"] = sorted(b for b in batches if _BATCH_OK.fullmatch(b))
            found.append(item)
    found.sort(key=lambda f: (f["kind"], f["sample_data"], f["modified"]))
    return {"files": found, "note": "No file contents were shared. Confirm with the user which check-scan file and donor export to use."}


@mcp.tool()
def start_deposit(check_scans_file: str, donor_file: str, gift_file: str = "", zip_file: str = "", deposit_batch: str = "") -> dict:
    """Prepare a deposit of mailed checks. Reads the files on this computer, matches names and ZIPs locally, and runs
    the leak guard. Returns a deposit_id, the number of pages, and the decision policy for you to apply.
    Set deposit_batch (for example "B1") to work on one bank deposit. The gift export is optional but improves
    matching; if left empty next to the sample donor file, the sample gift file is used."""
    checks_p, donors_p = Path(check_scans_file).expanduser(), Path(donor_file).expanduser()
    for f in (checks_p, donors_p):
        if not f.is_file():
            raise ValueError(f"File not found: {f}. Use find_check_files to list available exports.")
    if gift_file:
        gifts_p = Path(gift_file).expanduser()
        if not gifts_p.is_file():
            raise ValueError(f"File not found: {gift_file}")
    else:
        gifts_p = DEFAULTS["gifts"] if donors_p.resolve().parent == SAMPLE.resolve() else _empty_gifts()
    zips_p = Path(zip_file).expanduser() if zip_file else DEFAULTS["zips"]
    files = {"checks": str(checks_p.resolve()), "donors": str(donors_p.resolve()),
             "gifts": str(Path(gifts_p).resolve()), "zips": str(Path(zips_p).resolve())}
    p = _prepare(files, deposit_batch)
    dep_id = uuid.uuid4().hex[:8]
    _DEPOSITS[dep_id] = {"prepared": p, "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "files": files,
                         "batch": deposit_batch, "decisions": {}, "person": {}, "out": None, "counts": None}
    _save(dep_id)
    sendable = [it for it in p.items if not it.leak_hits]
    batches: dict[str, int] = {}
    for it in p.items:
        batches[_batch_label(it.check.batch)] = batches.get(_batch_label(it.check.batch), 0) + 1
    pages = (len(sendable) + PAGE_SIZE - 1) // PAGE_SIZE
    return {
        "deposit_id": dep_id, "checks": len(p.items), "deposit_batches": batches, "pages": pages, "page_size": PAGE_SIZE,
        "privacy": {"blocked_by_leak_guard": len(p.items) - len(sendable), "name_tokens_watched": p.forbidden_tokens,
                    "what_you_will_see": "donor IDs, match flags, amounts, appeal codes, giving patterns, and notes with every word that is not on a fixed word list replaced",
                    "never_sent": "payer and donor names, addresses, ZIPs, check numbers, bank details"},
        "decision_policy": "Apply this policy to EVERY check in every page. The 'request' is one check's evidence.\n\n" + POLICY,
        "next_step": f"Call get_checks(deposit_id='{dep_id}', page=1) through page {pages}, decide each check, and send the decisions with record_decisions.",
    }


def _empty_gifts() -> Path:
    path = Path(tempfile.gettempdir()) / "airlock_empty_gifts.csv"
    if not path.exists():
        path.write_text("gift_id,constituent_id,gift_date,amount,payment_method,appeal_code,fund,gift_type,acknowledged,acknowledged_on\n")
    return path


@mcp.tool()
def get_checks(deposit_id: str, page: int = 1) -> dict:
    """The de-identified evidence for one page of checks: each item has a scan_ref and its candidate donor records."""
    dep = _get(deposit_id)
    sendable = [it for it in dep["prepared"].items if not it.leak_hits]
    pages = max(1, (len(sendable) + PAGE_SIZE - 1) // PAGE_SIZE)
    if page < 1 or page > pages:
        raise ValueError(f"page must be between 1 and {pages}")
    chunk = sendable[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    return _safe(dep, {"page": page, "of": pages, "checks": [it.evidence.model_dump(mode="json", exclude_none=True) for it in chunk]})


class CheckDecision(Decision):
    scan_ref: str


@mcp.tool()
def record_decisions(deposit_id: str, decisions: list[CheckDecision]) -> dict:
    """Record your decision for each check (MATCH, REVIEW or NEW, with reason, amount, appeal, fund and actions).
    A MATCH must name one of that check's candidate donor IDs. Send one page at a time."""
    dep = _get(deposit_id)
    by_scan = dep["prepared"].by_scan()
    problems, ok = [], 0
    for d in decisions:
        it = by_scan.get(d.scan_ref)
        if not it:
            problems.append({"scan_ref": d.scan_ref, "problem": "not in this deposit"})
            continue
        if d.decision == "MATCH" and d.donor_id not in {c.donor_id for c in it.cands}:
            problems.append({"scan_ref": d.scan_ref, "problem": f"{d.donor_id} is not one of this check's candidates; use REVIEW instead"})
            continue
        dep["decisions"][d.scan_ref] = Decision.model_validate(d.model_dump(exclude={"scan_ref"}))
        ok += 1
    _save(deposit_id)
    remaining = [it.check.scan_id for it in dep["prepared"].items if not it.leak_hits and it.check.scan_id not in dep["decisions"]]
    return _safe(dep, {"recorded": ok, "problems": problems, "total_recorded": len(dep["decisions"]), "remaining": len(remaining),
                       "next_step": "Call finish_deposit." if not remaining else f"{len(remaining)} checks still need a decision (for example {remaining[:5]})."})


@mcp.tool()
def finish_deposit(deposit_id: str) -> dict:
    """Apply the two-key policy and save the results on this computer: the Excel keying sheet, review queue,
    Donor Relations follow-ups, deposit totals for Accounting, a privacy receipt and a one-page report.
    Checks without a decision go to a person. Returns the counts, what needs the coordinator, and the folder."""
    dep = _get(deposit_id)
    res = _write(deposit_id)
    finals, summary = res["finals"], res["summary"]
    needs = _needs_you(finals)
    return _safe(dep, {
        "folder": str(dep["out"]), "keying_sheet": str(dep["out"] / "keying_sheet.xlsx"),
        "ready_to_key": summary["ready_to_key"], "needs_you": summary["needs_you"], "tiers": summary["tiers"],
        "deposit_totals": summary["batches"], "follow_ups": dict(summary["actions"]),
        "needs_you_preview": [{"scan_ref": f.scan_id, "tier": f.tier, "suggested_donor_id": f.donor_id, "question": f.question} for f in needs[:10]],
        "privacy": res["meta"]["privacy"],
        "next_step": "Tell the user the results in plain words, offer to open the keying sheet (open_results), and offer to go through the checks that need them (review_queue).",
        "reminder": "Nothing was written to Raiser's Edge. The coordinator keys each gift from the keying sheet.",
    })


@mcp.tool()
def review_queue(deposit_id: str, limit: int = 5) -> dict:
    """The checks that still need the coordinator, most important first, with the evidence to explain each one:
    the question, the suggested donor ID, what the rules and Claude each said, and the candidate records
    (IDs, match flags, giving history). Go through them one at a time and record answers with resolve_checks."""
    dep = _get(deposit_id)
    by_scan = dep["prepared"].by_scan()
    needs = _needs_you(_finals(dep))
    items = []
    for f in needs[:max(1, limit)]:
        it = by_scan[f.scan_id]
        items.append({
            "scan_ref": f.scan_id, "tier": f.tier, "question": f.question, "why": f.reason,
            "suggested_donor_id": f.donor_id,
            "amount_to_record": float(f.amount_to_record) if f.amount_to_record is not None else None,
            "amount_note": f.amount_note or None,
            "rules_said": {"decision": f.rules.decision, "donor_id": f.rules.donor_id} if f.rules else None,
            "claude_said": {"decision": f.claude.decision, "donor_id": f.claude.donor_id, "confidence": f.claude.confidence} if f.claude else None,
            "evidence": "withheld by the leak guard" if it.leak_hits else it.evidence.model_dump(mode="json", exclude_none=True),
        })
    return _safe(dep, {"needs_you": len(needs), "showing": len(items), "items": items,
                       "how_to_answer": "Ask the coordinator to check the paper check and Raiser's Edge, then call resolve_checks with MATCH and the donor ID, or NEW."})


class Resolution(BaseModel):
    scan_ref: str
    decision: Literal["MATCH", "NEW", "UNDO"]
    donor_id: str | None = None


@mcp.tool()
def resolve_checks(deposit_id: str, resolutions: list[Resolution]) -> dict:
    """Record the coordinator's own decisions: MATCH with the donor ID they chose (any ID in the donor export),
    NEW when they will create a new donor record, or UNDO to clear an earlier answer. Only record what the
    coordinator said. Updates the keying sheet if it has been saved."""
    dep = _get(deposit_id)
    by_scan, donor_ids = dep["prepared"].by_scan(), dep["prepared"].donor_ids
    problems, ok = [], 0
    for r in resolutions:
        if r.scan_ref not in by_scan:
            problems.append({"scan_ref": r.scan_ref, "problem": "not in this deposit"})
        elif r.decision == "UNDO":
            dep["person"].pop(r.scan_ref, None)
            ok += 1
        elif r.decision == "MATCH" and (r.donor_id or "") not in donor_ids:
            problems.append({"scan_ref": r.scan_ref, "problem": f"{r.donor_id!r} is not in the donor export. Ask the coordinator to check the ID."})
        else:
            dep["person"][r.scan_ref] = {"decision": r.decision, "donor_id": r.donor_id if r.decision == "MATCH" else None,
                                         "at": datetime.now().strftime("%Y-%m-%d %H:%M")}
            ok += 1
    if dep["out"] is not None:
        _write(deposit_id)
    else:
        _save(deposit_id)
    needs = _needs_you(_finals(dep))
    return _safe(dep, {"recorded": ok, "problems": problems, "still_needs_you": len(needs),
                       "next": [f.scan_id for f in needs[:5]], "keying_sheet_updated": dep["out"] is not None})


@mcp.tool()
def list_deposits(limit: int = 10) -> dict:
    """Recent deposits on this computer, newest first, with how many checks are ready and how many still need the
    coordinator. Use it to pick up earlier work."""
    folder = airlock_home() / ".deposits"
    rows = []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:max(1, limit)]:
        try:
            st = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        rows.append({"deposit_id": st["deposit_id"], "started": st["created"], "checks_file": Path(st["files"]["checks"]).name,
                     "deposit_batch": st["batch"] or "all", "decided_by_claude": len(st["decisions"]),
                     "decided_by_coordinator": len(st.get("person") or {}), "counts": st.get("counts"), "folder": st.get("out")})
    return {"deposits": rows}


@mcp.tool()
def open_results(deposit_id: str, which: Literal["keying sheet", "report", "folder"] = "keying sheet") -> dict:
    """Open a finished deposit's results on this computer: the keying sheet (Excel), the one-page report (browser),
    or the folder. Use when the user asks to see or open the results."""
    import subprocess
    dep = _get(deposit_id)
    if dep["out"] is None:
        raise ValueError("No saved results for that deposit yet. Call finish_deposit first.")
    target = {"keying sheet": dep["out"] / "keying_sheet.xlsx", "report": dep["out"] / "report.html", "folder": dep["out"]}[which]
    if sys.platform == "darwin":
        subprocess.run(["open", str(target)], check=False)
    elif os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    else:
        subprocess.run(["xdg-open", str(target)], check=False)
    return {"opened": str(target)}


# ---------- prompts (shown in the Claude app's menu) ----------

@mcp.prompt(name="match_checks", description="Match today's mailed checks to donor IDs")
def match_checks() -> str:
    return ("Use Airlock to match today's mailed checks. Find the export files and check with me which ones to use. "
            "Then decide every check, save the keying sheet, and tell me in plain words what's ready to key and what needs me.")


@mcp.prompt(name="review_checks", description="Go through the checks that still need me")
def review_checks() -> str:
    return ("Use Airlock to go through the checks that still need me, one at a time. If you don't know which deposit, "
            "show me my recent deposits first.")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
