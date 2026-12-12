"""The two-key policy, plus deterministic gift details (amount, appeal, fund, actions).

- AUTO: the rules key and Claude independently name the same donor.
- CONFIRM: there's one suggested donor, and a person confirms it with one click.
- PERSON: the keys conflict, the evidence is thin, or Claude wasn't available. A person decides.
- NEW: no record fits, so staff create a new donor record.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .claude_key import Decision
from .load import Check
from .match import Candidate, Donor, RulesDecision, days_since

TIER_ORDER = {"AUTO": 0, "CONFIRM": 1, "PERSON": 2, "NEW": 3}


def appeal_for(check: Check) -> str:
    return check.slip_appeal or check.barcode_appeal or "UNSOL"


def fund_for(text: str) -> str:
    t = text.lower()
    if "backpack" in t:
        return "Backpack program (restricted)"
    if re.search(r"\bkids?\b|\bchildren\b|\bseniors?\b|\bpantry\b", t):
        return "Needs staff decision"
    return "General operating"


def rule_actions(text: str) -> list[dict]:
    t = text.lower()
    out = []
    if "monthly" in t:
        out.append({"type": "monthly_giving_interest", "detail": "Asked about monthly giving"})
    no_mail = any(p in t for p in ("no more mail", "stop the mail", "stop mailing", "mailing list", "remove me", "take me off"))
    if "email is fine" in t or "email only" in t or (no_mail and "email" in t):
        out.append({"type": "email_only_preference", "detail": "Prefers email over mail"})
    elif no_mail:
        out.append({"type": "mail_opt_out", "detail": "Asked for no mail, or less mail"})
    if "address" in t:
        out.append({"type": "address_change", "detail": "New address on the paper slip; update it in Raiser's Edge"})
    if "in memory" in t or "in honor" in t:
        out.append({"type": "tribute_acknowledgment", "detail": "Tribute gift; see the memo or slip"})
    if "backpack" in t:
        out.append({"type": "fund_designation", "detail": "Restricted to the Backpack program"})
    return out


CARD_THRESHOLD = Decimal("100")  # Donor Relations sends a card for gifts of $100 or more (problem 2 brief)
LAPSE_DAYS = 365  # a gift after a year or more of silence earns a thank-you for coming back


def history_actions(f: "Final", donor: Donor | None, deposit_date: str) -> list[dict]:
    """Follow-ups from giving history, by donor ID: the CEO's "did they give before, are they a big donor,
    who do I contact". Donor-specific flags only when the donor is known (both keys agreed, the coordinator
    decided, or a single suggestion is waiting for a one-click confirm)."""
    out = []
    amt = f.amount_to_record or Decimal(0)
    if amt >= CARD_THRESHOLD:
        out.append({"type": "thank_you_card", "detail": f"Gift of ${amt:,.2f}: send a card (gifts of $100 or more)"})
    is_new = f.tier == "NEW" if f.person is None else f.person.get("decision") == "NEW"
    if is_new:
        out.append({"type": "new_donor_welcome", "detail": "If no record turns up in Raiser's Edge: create one, then send a welcome"})
    elif donor is not None and (f.ready or f.tier == "CONFIRM"):
        if donor.gift_count == 0:
            out.append({"type": "new_donor_welcome", "detail": "First gift on record: send a welcome"})
        elif donor.last_gift:
            days = days_since(donor.last_gift, deposit_date)
            if days is not None and days >= LAPSE_DAYS:
                out.append({"type": "returning_donor_thanks",
                            "detail": f"First gift in {days // 30} months (last {donor.last_gift}): thank them for coming back"})
    return out


@dataclass
class Final:
    scan_id: str
    batch: str
    check_number: str  # local output only (keying field in Raiser's Edge)
    check_date: str
    tier: str
    donor_id: str | None  # ID to key (AUTO), or the suggestion to confirm or consider
    amount_to_record: Decimal | None
    amount_note: str
    appeal: str
    fund: str
    reason: str
    question: str
    actions: list[dict] = field(default_factory=list)
    rules: RulesDecision | None = None
    claude: Decision | None = None
    claude_meta: dict = field(default_factory=dict)
    leak_hits: list[str] = field(default_factory=list)
    scan_raw: str = ""  # the scanner's own ID when it is not a plain reference; local outputs only
    person: dict | None = None  # the coordinator's own decision, made in chat: {"decision": "MATCH"|"NEW", "donor_id", "at"}

    @property
    def ready(self) -> bool:
        """Ready to key: both keys agreed, or the coordinator decided."""
        return self.tier == "AUTO" or self.person is not None

    @property
    def key_id(self) -> str | None:
        """The donor ID to key: the coordinator's choice if they made one, else the (suggested) ID."""
        if self.person is not None:
            return self.person.get("donor_id")
        return self.donor_id


def combine(check: Check, cands: list[Candidate], rules: RulesDecision, claude: Decision | None,
            claude_meta: dict, use_claude: bool, leak_hits: list[str]) -> Final:
    text = " ".join(filter(None, [check.memo_raw, check.note_raw]))
    amount_note = ""
    if check.amount_conflict:
        amount_note = f"Numbers say {check.amount_numeric}, words say {check.amount_written}; record the written amount."
    base = dict(scan_id=check.scan_id, batch=check.batch, check_number=check.check_number, check_date=check.check_date,
                amount_to_record=check.amount_to_record, amount_note=amount_note, appeal=appeal_for(check),
                rules=rules, claude=claude, claude_meta=claude_meta, leak_hits=leak_hits, scan_raw=check.scan_raw)
    cand_ids = {c.donor_id for c in cands}

    if leak_hits:
        return Final(**base, tier="PERSON", donor_id=rules.donor_id, fund=fund_for(text), actions=rule_actions(text),
                     reason="Blocked by the leak guard; not sent to Claude. " + rules.reason,
                     question="Match this check by hand.")
    if not use_claude:  # rules-only mode: one key, so the best it can do is CONFIRM
        tier = {"MATCH": "CONFIRM", "NEW": "NEW"}.get(rules.decision, "PERSON")
        return Final(**base, tier=tier, donor_id=rules.donor_id, fund=fund_for(text), actions=rule_actions(text),
                     reason=rules.reason, question="" if tier == "CONFIRM" else "Which donor is this?")
    if claude is None:
        return Final(**base, tier="PERSON", donor_id=rules.donor_id, fund=fund_for(text), actions=rule_actions(text),
                     reason="Claude was unavailable, so a person decides. " + rules.reason,
                     question="Which donor is this?")

    fund, actions = claude.fund, [a.model_dump() for a in claude.actions]
    c_id = claude.donor_id if claude.donor_id in cand_ids else None
    question = claude.review_question or ""
    if claude.decision == "MATCH" and c_id is None:
        tier, donor, reason = "PERSON", rules.donor_id, "Claude named a donor outside the candidate list, so the answer was ignored."
        question = question or "Which donor is this?"
    elif rules.decision == "MATCH" and claude.decision == "MATCH" and rules.donor_id == c_id:
        tier, donor, reason = "AUTO", c_id, claude.reason
    elif rules.decision == "MATCH" and claude.decision == "MATCH":
        tier, donor = "PERSON", c_id
        reason = f"The keys disagree: rules say {rules.donor_id}, Claude says {c_id}."
        question = question or f"Is this {rules.donor_id} or {c_id}?"
    elif claude.decision == "MATCH":
        tier, donor, reason = "CONFIRM", c_id, claude.reason
        question = question or f"Confirm donor {c_id}."
    elif rules.decision == "NEW" and claude.decision == "NEW":
        tier, donor, reason = "NEW", None, claude.reason
        question = question or "Probably a new donor. Search Raiser's Edge by the name and address on the check first; create a record only if nothing fits."
    else:
        tier = "PERSON"
        donor = c_id or rules.donor_id
        reason = claude.reason
        question = question or "Which donor is this?"
    if tier == "AUTO" and check.amount_conflict:
        tier = "CONFIRM"
        question = "The amounts in words and numbers disagree. Confirm the written amount before keying."
    return Final(**base, tier=tier, donor_id=donor, fund=fund, actions=actions, reason=reason, question=question)
