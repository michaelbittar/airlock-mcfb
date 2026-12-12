"""report.html: one page per run for the coordinator and the technical owner. It shows donor IDs only."""

from __future__ import annotations

import json
from collections import Counter
from html import escape
from pathlib import Path

TIERS = [
    ("AUTO", "#2d6a4f", "#d8f3dc", "Both keys agree. Key it."),
    ("CONFIRM", "#9c6644", "#fff1c1", "One suggested donor. Glance, confirm, key."),
    ("PERSON", "#bc4749", "#ffe0d6", "Conflicting or thin evidence. A person decides."),
    ("NEW", "#1d4e89", "#dbe7ff", "Probably new. Search Raiser's Edge first, then create."),
]
ACTION_LABEL = {
    "monthly_giving_interest": ("Asked how to give monthly", "Donor Relations"),
    "email_only_preference": ("Wants email, not mail", "Donor Relations"),
    "mail_opt_out": ("Asked for no mail, or less mail", "Donor Relations"),
    "tribute_acknowledgment": ("Tribute gift: send a card", "Donor Relations"),
    "address_change": ("New address on the slip", "Development Coordinator"),
    "fund_designation": ("Restricted or unclear fund", "Accounting"),
    "read_the_note": ("Part of the note was withheld from Claude: read it on paper", "Development Coordinator"),
}

CSS = """
*{box-sizing:border-box}body{font:15px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#1f2933;margin:0;background:#f6f7f9}
main{max-width:1180px;margin:0 auto;padding:28px 24px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 10px}
.sub{color:#52606d;margin:0 0 22px}.grid{display:grid;gap:12px}.g4{grid-template-columns:repeat(4,1fr)}.g3{grid-template-columns:1.1fr 1fr 1fr}
.card{background:#fff;border:1px solid #e4e7eb;border-radius:10px;padding:14px 16px}.tile .n{font-size:34px;font-weight:700;line-height:1}
.tile .l{font-weight:600;margin-top:6px}.tile .d{color:#52606d;font-size:13px}.big{font-size:22px;font-weight:700}
.lock{display:grid;grid-template-columns:1fr 36px 1fr 36px 1fr;align-items:stretch}.arrow{display:flex;align-items:center;justify-content:center;font-size:22px;color:#9aa5b1}
.lock .card h3{margin:0 0 6px;font-size:14px;text-transform:uppercase;letter-spacing:.04em;color:#52606d}.lock ul{margin:0;padding-left:18px}
.bar{display:inline-block;background:#1f2933;border-radius:3px;height:12px;vertical-align:middle}
pre{background:#0f172a;color:#e2e8f0;border-radius:8px;padding:12px;font-size:12px;overflow:auto;max-height:420px;margin:0}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e4e7eb;border-radius:10px;overflow:hidden;font-size:13px}
th{background:#2f3e46;color:#fff;text-align:left;padding:7px 8px;font-weight:600}td{padding:6px 8px;border-top:1px solid #eef0f2;vertical-align:top}
.pill{display:inline-block;border-radius:999px;padding:1px 8px;font-size:12px;font-weight:700}.ok{color:#2d6a4f}.bad{color:#bc4749}
.muted{color:#7b8794}.score td,.score th{font-size:14px}@media print{body{background:#fff}.card{break-inside:avoid}}
"""


def _tile(tier, fg, bg, desc, n):
    return (f'<div class="card tile" style="background:{bg};border-color:{bg}"><div class="n" style="color:{fg}">{n}</div>'
            f'<div class="l" style="color:{fg}">{tier}</div><div class="d">{escape(desc)}</div></div>')


def render(out_dir: Path) -> Path:
    data = json.loads((out_dir / "decisions.json").read_text())
    meta, rows = data["meta"], data["decisions"]
    receipt = json.loads((out_dir / "privacy_receipt.json").read_text())
    ev_path = out_dir / "eval.json"
    ev = json.loads(ev_path.read_text()) if ev_path.exists() else None
    tiers = Counter(r["tier"] for r in rows)
    total = sum(r["amount_to_record"] or 0 for r in rows)
    batches = sorted({r["batch"] for r in rows})
    actions = Counter(a["type"] for r in rows for a in r["actions"])
    pv = meta.get("privacy", {})
    colors = {t: (fg, bg) for t, fg, bg, _ in TIERS}

    h = [f"<!doctype html><html><head><meta charset='utf-8'><title>Airlock run, {escape(meta.get('generated', ''))}</title><style>{CSS}</style></head><body><main>"]
    h.append("<h1>Airlock: mailed checks matched to donor IDs</h1>")
    h.append(f"<p class='sub'>{len(rows)} checks · {len(batches)} deposit batches ({', '.join(batches)}) · <b>${total:,.2f}</b> to record · "
             f"mode: {escape(meta.get('mode', ''))}{' · model ' + escape(meta['model']) if meta.get('model') else ''} · generated {escape(meta.get('generated', ''))}</p>")
    h.append("<div class='grid g4'>" + "".join(_tile(t, fg, bg, d, tiers.get(t, 0)) for t, fg, bg, d in TIERS) + "</div>")

    if ev:
        prec = ev.get("auto_precision")
        h.append("<h2>Scored against the answer key (sample data)</h2><table class='score'><tr><th>Measure</th><th>Result</th></tr>")
        h.append(f"<tr><td>Auto-matched checks that named the wrong donor</td><td class='{'ok' if ev['auto_wrong'] == 0 else 'bad'}'><b>{ev['auto_wrong']}</b> of {ev['auto_correct'] + ev['auto_wrong']} (precision {prec if prec is not None else 'n/a'})</td></tr>")
        h.append(f"<tr><td>One-click confirmations with the right suggestion</td><td>{ev['confirm_suggestion_correct']} of {ev['confirm_suggestion_correct'] + ev['confirm_suggestion_wrong']}</td></tr>")
        h.append(f"<tr><td>Matched with no review, or with one confirmation (correct)</td><td><b>{ev['hands_free_or_one_click']}</b> of {ev['checks']}</td></tr>")
        h.append(f"<tr><td>New donors flagged correctly</td><td>{ev['new_correct']} (the key has {ev['truly_new_in_key']} truly new; wrongly flagged new: {ev['new_wrong']})</td></tr>")
        h.append(f"<tr><td>Appeal code / amount to record correct</td><td>{ev['appeal_correct']} / {ev['amount_correct']} of {ev['checks']}</td></tr>")
        h.append(f"<tr><td>Each key alone (MATCH right / wrong)</td><td>rules {ev['rules_key_match_correct']} / {ev['rules_key_match_wrong']} · Claude {ev['claude_key_match_correct']} / {ev['claude_key_match_wrong']}</td></tr></table>")

    h.append("<h2>What stays on this computer, and what is sent to Claude</h2><div class='lock'>")
    h.append("<div class='card'><h3>Stays on this computer</h3><ul><li>Payer names on checks</li><li>Donor names and ZIPs from Raiser's Edge</li>"
             "<li>Check numbers and deposit batch labels</li><li>Any word of a memo or note that is not on the word list</li></ul><p class='muted'>Names are compared here, by ordinary code.</p></div>")
    h.append("<div class='arrow'>→</div><div class='card'><h3>Sent to Claude</h3><ul><li>Donor IDs of the candidates</li>"
             "<li>Match quality: surname, first name, ZIP yes/no</li><li>Amounts, appeal codes, dates</li><li>Giving patterns</li><li>Memo and note text: only words on the word list</li></ul></div>")
    h.append(f"<div class='arrow'>→</div><div class='card'><h3>Claude, the second key</h3><ul><li>MATCH, REVIEW or NEW, with a reason</li>"
             f"<li>Fund and follow-up actions read from notes</li></ul><p><span class='big'>{pv.get('sent_to_claude', 0)}</span> payloads sent · "
             f"<span class='big {'ok' if not pv.get('leak_hits') else 'bad'}'>{pv.get('leak_hits', 0)}</span> blocked by the leak guard · "
             f"{pv.get('forbidden_name_tokens', 0)} name words replaced wherever they appear in a note</p></div></div>")

    ex = next((r for r in rows if r["tier"] in ("PERSON", "CONFIRM") and r.get("claude")), None) or next((r for r in rows if r["tier"] != "AUTO"), rows[0])
    payload = next((p["payload"] for p in receipt["payloads"] if p["scan_ref"] == ex["scan_id"]), None)
    if payload:
        trimmed = dict(payload)
        trimmed["candidates"] = payload["candidates"][:2] + ([f"... {len(payload['candidates']) - 2} more"] if len(payload["candidates"]) > 2 else [])
        h.append(f"<h2>One check, two views ({escape(ex['scan_id'])})</h2><div class='grid' style='grid-template-columns:1fr 1.4fr'>")
        h.append("<div class='card'><h3 style='margin-top:0'>The paper check (stays on the desk)</h3>"
                 "<p>Pay to the order of Montgomery County Food Bank</p><p>From <span class='bar' style='width:190px'></span></p>"
                 "<p>ZIP <span class='bar' style='width:60px'></span> · Check # <span class='bar' style='width:48px'></span></p>"
                 f"<p>Amount <b>${(ex['amount_to_record'] or 0):,.2f}</b> · Appeal {escape(ex['appeal'])}</p><hr>"
                 f"<p><span class='pill' style='background:{colors[ex['tier']][1]};color:{colors[ex['tier']][0]}'>{ex['tier']}</span> "
                 f"Suggested donor <b>{escape(ex['donor_id'] or 'none')}</b></p><p>{escape(ex['reason'])}</p>"
                 f"<p class='muted'>{escape(ex['question'] or '')}</p></div>")
        h.append(f"<div><pre>{escape(json.dumps(trimmed, indent=1))}</pre></div></div>")

    h.append("<h2>Follow-ups found on the reply slips and memos</h2><table><tr><th>What</th><th>Owner</th><th>Checks</th></tr>")
    for k, (label, owner) in ACTION_LABEL.items():
        h.append(f"<tr><td>{escape(label)}</td><td>{escape(owner)}</td><td><b>{actions.get(k, 0)}</b></td></tr>")
    h.append("</table>")

    h.append("<h2>Every check</h2><table><tr><th>Tier</th><th>Scan</th><th>Batch</th><th>Donor ID</th><th>Amount</th><th>Appeal</th><th>Fund</th><th>Why</th><th>What a person checks</th></tr>")
    order = {t: i for i, (t, *_) in enumerate(TIERS)}
    for r in sorted(rows, key=lambda r: (order[r["tier"]], r["scan_id"])):
        fg, bg = colors[r["tier"]]
        h.append(f"<tr><td><span class='pill' style='background:{bg};color:{fg}'>{r['tier']}</span></td><td>{escape(r['scan_id'])}</td><td>{escape(r['batch'])}</td>"
                 f"<td>{escape(r['donor_id'] or '')}</td><td>${(r['amount_to_record'] or 0):,.2f}</td><td>{escape(r['appeal'])}</td><td>{escape(r['fund'])}</td>"
                 f"<td>{escape(r['reason'])}</td><td>{escape(' '.join(filter(None, [r['question'], r['amount_note']])))}</td></tr>")
    h.append("</table><p class='muted'>Donor IDs only: names stay on the paper check and in Raiser's Edge. Nothing here was written to Raiser's Edge; a person keys every gift.</p>")
    h.append("</main></body></html>")
    path = out_dir / "report.html"
    path.write_text("".join(h))
    return path
