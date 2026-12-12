"""Files staff use on Monday: the keying sheet, review queue, Donor Relations actions, batch totals, and the privacy receipt.

Outputs carry donor IDs, never names. The coordinator sees names where they already
are: on the paper check and in Raiser's Edge.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .decide import TIER_ORDER, Final
from .evidence import CheckEvidence, tally

TIER_FILL = {"AUTO": "D9F2D0", "CONFIRM": "FFF4C2", "PERSON": "FFD9B3", "NEW": "D6E6FF"}
TIER_HELP = {
    "AUTO": "The rules and Claude independently agree. Key it.",
    "CONFIRM": "One suggested donor. Glance at the check, confirm, key it.",
    "PERSON": "Conflicting or thin evidence. Read the question and decide.",
    "NEW": "Probably a new donor. Search Raiser's Edge first; create a record only if nothing fits.",
}
OWNER = {
    "monthly_giving_interest": "Donor Relations",
    "email_only_preference": "Donor Relations",
    "mail_opt_out": "Donor Relations",
    "address_change": "Development Coordinator",
    "tribute_acknowledgment": "Donor Relations",
    "fund_designation": "Accounting",
    "thank_you_card": "Donor Relations",
    "new_donor_welcome": "Donor Relations",
    "returning_donor_thanks": "Donor Relations",
    "read_the_note": "Development Coordinator",
}


def _money(d: Decimal | None) -> float | None:
    return float(d) if d is not None else None


def decision_rows(finals: list[Final]) -> list[dict]:
    rows = []
    for f in finals:
        rows.append({
            "scan_id": f.scan_id, "batch": f.batch, "tier": f.tier, "donor_id": f.donor_id,
            "amount_to_record": _money(f.amount_to_record), "amount_note": f.amount_note, "appeal": f.appeal,
            "fund": f.fund, "reason": f.reason, "question": f.question, "actions": f.actions,
            "rules": {"decision": f.rules.decision, "donor_id": f.rules.donor_id, "reason": f.rules.reason} if f.rules else None,
            "claude": f.claude.model_dump(mode="json") if f.claude else None,
            "claude_source": f.claude_meta.get("source"), "leak_hits": f.leak_hits,
            "person": f.person, "ready_to_key": f.ready, "key_id": f.key_id,
        })
    return rows


def _sheet(ws, header: list[str], rows: list[list], widths: list[int], tier_col: int | None = None):
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2F3E46")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
        if tier_col is not None:
            fill = PatternFill("solid", fgColor=TIER_FILL.get(r[tier_col], "FFFFFF"))
            for c in ws[ws.max_row]:
                c.fill = fill
                c.alignment = Alignment(vertical="top", wrap_text=True)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def write_all(finals: list[Final], evidences: dict[str, CheckEvidence], out: Path, meta: dict) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    finals = sorted(finals, key=lambda f: (f.batch, TIER_ORDER[f.tier], f.scan_id))

    # decisions.json: machine-readable, IDs only
    (out / "decisions.json").write_text(json.dumps({"meta": meta, "decisions": decision_rows(finals)}, indent=1))

    # batch totals for Accounting
    batches: dict[str, dict] = defaultdict(lambda: {"checks": 0, "total": Decimal(0), "amount_conflicts": 0,
                                                    "backpack_restricted": Decimal(0), "fund_needs_decision": 0})
    for f in finals:
        b = batches[f.batch]
        b["checks"] += 1
        b["total"] += f.amount_to_record or 0
        b["amount_conflicts"] += 1 if f.amount_note else 0
        if f.fund.startswith("Backpack"):
            b["backpack_restricted"] += f.amount_to_record or 0
        if f.fund == "Needs staff decision":
            b["fund_needs_decision"] += 1
    with open(out / "batch_totals.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["batch", "checks", "total_to_record", "amount_conflicts", "backpack_restricted_total", "fund_needs_staff_decision"])
        for k in sorted(batches):
            b = batches[k]
            w.writerow([k, b["checks"], f"{b['total']:.2f}", b["amount_conflicts"], f"{b['backpack_restricted']:.2f}", b["fund_needs_decision"]])

    # review queue: everything a person still has to look at
    review = [f for f in finals if not f.ready]
    with open(out / "review_queue.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tier", "scan_id", "batch", "check_number", "suggested_donor_id", "amount_to_record", "question", "why"])
        for f in sorted(review, key=lambda f: (TIER_ORDER[f.tier], f.scan_id)):
            w.writerow([f.tier, f.scan_id, f.batch, f.check_number, f.donor_id or "", f"{f.amount_to_record:.2f}" if f.amount_to_record is not None else "",
                        f.question, f.reason])

    # follow-up actions
    action_rows = []
    for f in finals:
        for a in f.actions:
            action_rows.append([OWNER.get(a["type"], "Development"), a["type"], f.key_id or "(new donor: see check)", f.scan_id, f.tier, a["detail"]])
    action_rows.sort(key=lambda r: (r[0], r[1], r[3]))
    with open(out / "donor_relations_actions.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["owner", "action", "donor_id", "scan_id", "match_tier", "detail"])
        w.writerows(action_rows)

    # keying sheet (xlsx)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    tiers = Counter(f.tier for f in finals)
    ws.append(["Airlock keying sheet", f"generated {meta.get('generated', '')}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Donor IDs only. Names stay on the paper check and in Raiser's Edge. Nothing here was written to Raiser's Edge."])
    ws.append([])
    ws.append(["Tier", "Checks", "What to do"])
    for t in ("AUTO", "CONFIRM", "PERSON", "NEW"):
        ws.append([t, tiers.get(t, 0), TIER_HELP[t]])
        for c in ws[ws.max_row]:
            c.fill = PatternFill("solid", fgColor=TIER_FILL[t])
    ready = sum(1 for f in finals if f.ready)
    by_person = sum(1 for f in finals if f.person is not None)
    ws.append([])
    ws.append(["Ready to key", ready, f"{tiers.get('AUTO', 0)} where both keys agree, {by_person} decided by the coordinator in chat"])
    ws.append(["Needs you", len(finals) - ready, "See the 'Status' column on each batch tab"])
    ws.append([])
    ws.append(["Batch", "Checks", "Total to record", "Amount conflicts", "Backpack (restricted)", "Fund needs decision"])
    for k in sorted(batches):
        b = batches[k]
        ws.append([k, b["checks"], float(b["total"]), b["amount_conflicts"], float(b["backpack_restricted"]), b["fund_needs_decision"]])
    ws.append([])
    pr = meta.get("privacy", {})
    ws.append(["Privacy", f"{pr.get('sent_to_claude', 0)} evidence payloads sent to Claude; {pr.get('leak_hits', 0)} leak-guard hits; "
               f"0 names, addresses, ZIPs or check numbers in any payload."])
    for col, wdt in zip("ABCDEF", (16, 12, 70, 16, 20, 20)):
        ws.column_dimensions[col].width = wdt

    header = ["Tier", "Status", "Scan", "Check #", "Check date", "Donor ID", "Amount to record", "Appeal", "Fund", "Why", "What to check", "Follow-ups"]
    widths = [10, 22, 11, 9, 11, 11, 10, 11, 18, 50, 42, 36]
    by_batch: dict[str, list[Final]] = defaultdict(list)
    for f in finals:
        by_batch[f.batch].append(f)
    for k in sorted(by_batch):
        rows = [[f.tier, _status(f), f"{f.scan_id} ({f.scan_raw})" if f.scan_raw else f.scan_id, f.check_number, f.check_date, f.key_id or "", _money(f.amount_to_record), f.appeal, f.fund,
                 f.reason, "" if f.person else " ".join(filter(None, [f.question, f.amount_note])), "; ".join(a["detail"] for a in f.actions)]
                for f in by_batch[k]]
        _sheet(wb.create_sheet(f"Batch {k}"), header, rows, widths, tier_col=0)
    _sheet(wb.create_sheet("Follow-ups"), ["Owner", "Action", "Donor ID", "Scan", "Match tier", "Detail"], action_rows, [18, 24, 20, 11, 10, 50])
    wb.save(out / "keying_sheet.xlsx")

    # privacy receipt
    payloads = []
    for f in finals:
        ev = evidences.get(f.scan_id)
        if ev is None:
            continue
        body = ev.model_dump(mode="json")
        payloads.append({"scan_ref": f.scan_id, "sent": f.claude_meta.get("source") in ("api", "cache", "desktop"),
                         "sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16],
                         "leak_hits": f.leak_hits, "checked": tally(ev), "payload": body})
    receipt = {
        "generated": meta.get("generated"), "model": meta.get("model"),
        "fields_sent": sorted(CheckEvidence.model_fields), "never_sent": meta.get("never_sent", []),
        "leak_guard": meta.get("privacy", {}), "payloads": payloads,
    }
    (out / "privacy_receipt.json").write_text(json.dumps(receipt, indent=1))
    return {"tiers": dict(tiers), "ready_to_key": ready, "needs_you": len(finals) - ready, "batches": {k: {"checks": v["checks"], "total": float(v["total"])} for k, v in batches.items()},
            "actions": Counter(r[1] for r in action_rows)}


def _status(f: Final) -> str:
    if f.person is not None:
        what = "new donor" if f.person.get("decision") == "NEW" else f"donor {f.person.get('donor_id')}"
        return f"Ready: coordinator chose {what}"
    return "Ready to key" if f.tier == "AUTO" else "Needs you"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
