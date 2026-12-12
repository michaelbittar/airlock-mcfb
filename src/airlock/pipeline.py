"""Shared pipeline used by the CLI (API path) and the Claude desktop extension (subscription path).

prepare(): local only. Loads the exports, runs the rules key, builds the evidence, runs the leak guard.
finish():  the two-key policy, then writes the outputs and the report.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .claude_key import Decision
from .decide import Final, combine, history_actions
from .evidence import CheckEvidence, LeakGuard, build_evidence, name_tokens, tally
from .load import Check, load_checks, read_csv
from .match import Candidate, Donor, DonorIndex, RulesDecision, find_candidates, rules_key
from .outputs import now, write_all
from .report import render

NEVER_SENT = ["payer_name_printed", "payer_zip", "check_number", "deposit_batch", "display_name", "donor zip",
              "has_email / has_phone", "assigned_to", "events / volunteer hours",
              "any slip ID that is not in the donor file", "any appeal code that is not in the appeals file",
              "any word of a memo or slip note that is not on the word list (src/airlock/wordlist.py)"]


# Follow-ups that come from reading the memo and the slip note.
NOTE_ACTIONS = {"monthly_giving_interest", "email_only_preference", "mail_opt_out", "address_change",
                "tribute_acknowledgment", "fund_designation"}


def read_on_paper(ev: CheckEvidence, actions: list[dict]) -> bool:
    """Words were withheld from Claude (a name, an address, an abbreviation, another language) and either most of
    the note is gone or no request was found in what was left. Then a person reads the paper slip."""
    words = tally(ev)
    mostly = words["note_words_replaced"] >= 3 and words["note_words_replaced"] > words["note_words_kept"]
    nothing_found = not any(a["type"] in NOTE_ACTIONS for a in actions)
    return bool(words["note_words_replaced"]) and (mostly or nothing_found)


@dataclass
class Item:
    check: Check
    cands: list[Candidate]
    rules: RulesDecision
    evidence: CheckEvidence
    leak_hits: list[str]


@dataclass
class Prepared:
    items: list[Item]
    forbidden_tokens: int
    inputs: dict[str, str]
    guard: LeakGuard
    donor_ids: set[str]
    donors: dict[str, Donor]

    def by_scan(self) -> dict[str, Item]:
        return {it.check.scan_id: it for it in self.items}


def prepare(checks: str | Path, donors: str | Path, gifts: str | Path, zips: str | Path,
            appeals: str | Path | None = None) -> Prepared:
    """appeals: the appeals export. With it, an appeal code is sent only if it is in that file; without it, only if
    it has the shape of a code (two digits, letters, optional suffix)."""
    idx = DonorIndex.build(donors, gifts)
    loaded = load_checks(checks)
    service = {r["zip"] for r in read_csv(zips)} if zips and Path(zips).exists() else set()
    codes = {r["appeal_code"] for r in read_csv(appeals) if r.get("appeal_code")} if appeals and Path(appeals).exists() else None
    forbidden = name_tokens(idx, loaded)
    guard = LeakGuard(forbidden, {d.zip for d in idx.by_id.values()} | {c.payer_zip for c in loaded} | service,
                      donor_ids=set(idx.by_id), appeals=codes)
    items = []
    for c in loaded:
        cands = find_candidates(c, idx)
        ev = build_evidence(c, cands, idx, service, forbidden, codes)
        items.append(Item(c, cands, rules_key(c, cands), ev, guard.scan(ev, c)))
    return Prepared(items, len(forbidden), {"checks": Path(checks).name, "donors": Path(donors).name, "gifts": Path(gifts).name}, guard, set(idx.by_id), idx.by_id)


def build_finals(p: Prepared, answers: dict[str, tuple[Decision | None, dict]], use_claude: bool,
                 person: dict[str, dict] | None = None) -> list[Final]:
    finals = []
    for it in p.items:
        decision, meta = answers.get(it.check.scan_id, (None, {"source": "not_sent" if it.leak_hits else ("unavailable" if use_claude else "rules_only")}))
        f = combine(it.check, it.cands, it.rules, decision, meta, use_claude, it.leak_hits)
        f.person = (person or {}).get(it.check.scan_id)
        if read_on_paper(it.evidence, f.actions):
            f.actions = list(f.actions) + [{"type": "read_the_note", "detail": "Part of the note was withheld from Claude. Read it on the paper slip."}]
        f.actions = list(f.actions) + history_actions(f, p.donors.get(f.key_id or ""), it.check.deposit_date)
        finals.append(f)
    return finals


def finish(p: Prepared, answers: dict[str, tuple[Decision | None, dict]], use_claude: bool, out: Path,
           mode: str, model: str | None, effort: str | None = None,
           person: dict[str, dict] | None = None) -> tuple[list[Final], dict, dict]:
    """person: decisions the coordinator made in chat ({scan_ref: {"decision", "donor_id", "at"}}). They never
    change the machine tier (kept for audit and scoring); they set what gets keyed."""
    finals = build_finals(p, answers, use_claude, person)
    sources: dict[str, int] = {}
    for f in finals:
        s = f.claude_meta.get("source", "")
        sources[s] = sources.get(s, 0) + 1
    sent = sum(v for k, v in sources.items() if k in ("api", "cache", "desktop"))
    meta = {
        "generated": now(), "model": model, "mode": mode, "effort": effort, "inputs": p.inputs,
        "claude_sources": sources, "never_sent": NEVER_SENT,
        "privacy": {"forbidden_name_tokens": p.forbidden_tokens, "sent_to_claude": sent,
                    "leak_hits": sum(1 for f in finals if f.leak_hits)},
    }
    summary = write_all(finals, {it.check.scan_id: it.evidence for it in p.items if not it.leak_hits}, out, meta)
    render(out)
    return finals, meta, summary
