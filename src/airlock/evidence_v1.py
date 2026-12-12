"""The airlock. Builds the de-identified evidence that is the ONLY thing Claude ever sees, plus redaction and a leak guard.

House rule (CLAUDE.md): `CheckEvidence` never gets a field that carries a name, address,
ZIP, check number or bank number. Free text passes through `redact()` first, and every payload
goes through `LeakGuard.scan()` before any network call.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .load import Check
from .match import Candidate, DonorIndex, amount_band, days_since

GENERIC_WORDS = {
    "and", "the", "family", "trust", "foundation", "fund", "local", "business", "congregation",
    "club", "group", "church", "charitable", "or", "of",
}


class CandidateEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    donor_id: str
    found_by: list[Literal["slip_id", "barcode", "surname", "surname_close"]]
    surname_match: Literal["exact", "close", "none"]
    first_name_match: Literal["exact", "initial", "conflict", "not_on_check"]
    people_on_check_matched: int
    people_on_record: int
    zip_match: bool
    record_type: str
    monthly_status: str | None
    do_not_solicit: bool
    gifts_since_2024: int
    check_gifts_since_2024: int
    usual_gift: float | None
    largest_gift: float | None
    days_since_last_gift: int | None
    past_holiday_mail_gifts: int
    amount_vs_history: Literal["typical", "higher_than_ever", "lower_than_usual", "no_history"]


class CheckEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scan_ref: str
    deposit_batch: str
    deposit_date: str
    check_date: str
    amount_numeric: float | None
    amount_written: float | None
    amounts_disagree: bool
    payer_kind: Literal["individual", "joint", "initial_only", "trust_or_org", "organization", "unknown"]
    people_on_check: int
    payer_zip_in_service_area: bool
    reply_slip_present: bool
    slip_appeal_code: str | None
    slip_donor_id: str | None
    barcode_donor_id: str | None
    barcode_appeal_code: str | None
    memo_redacted: str | None
    slip_note_redacted: str | None
    candidates: list[CandidateEvidence]


_DIGITS = re.compile(r"\d{5,}")
_EMAIL = re.compile(r"\S+@\S+")
_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def name_tokens(idx: DonorIndex, checks: list[Check]) -> set[str]:
    toks: set[str] = set()
    for d in idx.by_id.values():
        for p in d.name.people:
            toks.update(t.lower() for t in (p.first, p.last) if len(t) >= 3)
    for c in checks:
        toks.update(t.lower() for t in _WORD.findall(c.payer_raw) if len(t) >= 3)
    return toks - GENERIC_WORDS


def redact(text: str, forbidden: set[str]) -> str | None:
    if not text:
        return None
    t = _EMAIL.sub("[EMAIL]", text)
    t = _PHONE.sub("[PHONE]", t)
    t = _DIGITS.sub("[NUMBER]", t)
    return _WORD.sub(lambda m: "[NAME]" if m.group(0).lower() in forbidden else m.group(0), t)


def build_evidence(check: Check, cands: list[Candidate], idx: DonorIndex, service_zips: set[str],
                   forbidden: set[str]) -> CheckEvidence:
    rows = []
    for c in cands:
        d = idx.by_id[c.donor_id]
        rows.append(CandidateEvidence(
            donor_id=c.donor_id,
            found_by=sorted(c.found_by),
            surname_match=c.surname_match,
            first_name_match=c.given_name_match,
            people_on_check_matched=c.people_matched,
            people_on_record=len(d.name.people),
            zip_match=c.zip_match,
            record_type=d.record_type,
            monthly_status=d.monthly_status or None,
            do_not_solicit=d.do_not_solicit,
            gifts_since_2024=d.gift_count,
            check_gifts_since_2024=d.check_gift_count,
            usual_gift=float(d.median_amount) if d.median_amount is not None else None,
            largest_gift=float(d.max_amount) if d.max_amount is not None else None,
            days_since_last_gift=days_since(d.last_gift, check.deposit_date) if d.last_gift else None,
            past_holiday_mail_gifts=d.holiday_mail_gifts,
            amount_vs_history=amount_band(check, d),
        ))
    return CheckEvidence(
        scan_ref=check.scan_id,
        deposit_batch=check.batch,
        deposit_date=check.deposit_date,
        check_date=check.check_date,
        amount_numeric=float(check.amount_numeric) if check.amount_numeric is not None else None,
        amount_written=float(check.amount_written) if check.amount_written is not None else None,
        amounts_disagree=check.amount_conflict,
        payer_kind=check.payer.kind,
        people_on_check=len(check.payer.people),
        payer_zip_in_service_area=check.payer_zip in service_zips,
        reply_slip_present=check.slip_present,
        slip_appeal_code=check.slip_appeal or None,
        slip_donor_id=check.slip_id or None,
        barcode_donor_id=check.barcode_id or None,
        barcode_appeal_code=check.barcode_appeal or None,
        memo_redacted=redact(check.memo_raw, forbidden),
        slip_note_redacted=redact(check.note_raw, forbidden),
        candidates=rows,
    )


class LeakGuard:
    """Fails closed. A payload that contains any name token, any ZIP from the input
    files, or the check's own number in free text is never sent."""

    def __init__(self, forbidden_names: set[str], zips: set[str]):
        self.names = forbidden_names
        self.zips = {z for z in zips if z}

    def scan(self, ev: CheckEvidence, check: Check) -> list[str]:
        payload = ev.model_dump_json()
        hits = [f"name:{w}" for w in {m.group(0).lower() for m in _WORD.finditer(payload)} if w in self.names]
        hits += [f"zip:{n}" for n in set(re.findall(r"\b\d{5}\b", payload)) if n in self.zips]
        free = " ".join(filter(None, [ev.memo_redacted, ev.slip_note_redacted]))
        if check.check_number and re.search(rf"\b{re.escape(check.check_number)}\b", free):
            hits.append("check_number")
        if _DIGITS.search(free):
            hits.append("long_number_in_free_text")
        return sorted(hits)

    def scrub(self, obj):
        """Defense in depth for everything else that leaves this computer (MCP tool results): walks
        dicts, lists and strings and replaces any name token or input ZIP with a marker. Returns (clean, hits)."""
        hits: list[str] = []

        def clean(v):
            if isinstance(v, str):
                def word(m):
                    if m.group(0).lower() in self.names:
                        hits.append("name")
                        return "[REDACTED]"
                    return m.group(0)

                def zip_(m):
                    if m.group(0) in self.zips:
                        hits.append("zip")
                        return "[REDACTED]"
                    return m.group(0)
                return re.sub(r"\b\d{5}\b", zip_, _WORD.sub(word, v))
            if isinstance(v, dict):
                return {k: clean(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [clean(x) for x in v]
            return v
        return clean(obj), hits
