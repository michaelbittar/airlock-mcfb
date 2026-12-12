"""Key 1: the local rules key. It finds and scores candidate donors for each check, then
makes a conservative rules-only decision. Names are compared here, on the staff
machine, and never leave it."""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz, process
from rapidfuzz.distance import DamerauLevenshtein

from .load import Check, read_csv
from .normalize import ParsedName, Person, parse_donor_name

MAX_CANDIDATES = 5


@dataclass
class Donor:
    donor_id: str
    record_type: str
    name: ParsedName  # local only
    zip: str  # local only
    monthly_status: str
    do_not_solicit: bool
    gift_count: int = 0
    check_gift_count: int = 0
    median_amount: Decimal | None = None
    max_amount: Decimal | None = None
    last_gift: str = ""
    holiday_mail_gifts: int = 0  # past gifts to a holiday direct-mail appeal (*HOL-DM)
    raw_name: str = ""  # local only


@dataclass
class DonorIndex:
    by_id: dict[str, Donor]
    by_surname: dict[str, list[str]]

    @classmethod
    def build(cls, donors_path, gifts_path) -> "DonorIndex":
        by_id: dict[str, Donor] = {}
        by_surname: dict[str, list[str]] = defaultdict(list)
        for r in read_csv(donors_path):
            d = Donor(
                donor_id=r["constituent_id"],
                record_type=r.get("constituent_type", ""),
                name=parse_donor_name(r.get("display_name", ""), r.get("constituent_type", "")),
                zip=r.get("zip", ""),
                monthly_status=r.get("monthly_status", ""),
                do_not_solicit=r.get("do_not_solicit", "").lower() == "yes",
                raw_name=r.get("display_name", ""),
            )
            by_id[d.donor_id] = d
            for s in d.name.surnames:
                by_surname[s].append(d.donor_id)
        amounts: dict[str, list[Decimal]] = defaultdict(list)
        for g in read_csv(gifts_path):
            d = by_id.get(g["constituent_id"])
            if not d:
                continue
            d.gift_count += 1
            if g.get("payment_method", "").startswith("Check"):
                d.check_gift_count += 1
            if g.get("appeal_code", "").endswith("HOL-DM"):
                d.holiday_mail_gifts += 1
            if g.get("gift_date", "") > d.last_gift:
                d.last_gift = g["gift_date"]
            try:
                a = Decimal(g.get("amount") or "0")
                if a > 0:
                    amounts[d.donor_id].append(a)
            except Exception:
                pass
        for did, vals in amounts.items():
            by_id[did].median_amount = Decimal(str(statistics.median(vals))).quantize(Decimal("0.01"))
            by_id[did].max_amount = max(vals)
        return cls(by_id, dict(by_surname))


@dataclass
class Candidate:
    donor_id: str
    found_by: set[str] = field(default_factory=set)  # slip_id | barcode | surname | surname_close
    surname_match: str = "none"  # exact | close | none
    given_name_match: str = "not_on_check"  # exact | initial | conflict | not_on_check
    people_on_check: int = 0
    people_matched: int = 0
    zip_match: bool = False
    score: int = 0


def close_surname(a: str, b: str) -> bool:
    """YAUPAN for YAUPON. A similarity score alone misses one wrong letter in a short surname (5 letters score 80),
    so one substituted, dropped, added or swapped letter also counts when the surname has 5 or more letters."""
    return a != b and (fuzz.ratio(a, b) >= 85 or (min(len(a), len(b)) >= 5 and DamerauLevenshtein.distance(a, b) <= 1))


def _same_first(on_check: str, on_record: str) -> bool:
    """MARY on the check fits Mary-Kate on the record; MARY-KATE and MARYKATE are the same name."""
    a, b = on_check.replace("-", ""), on_record.replace("-", "")
    return on_check == on_record or a == b or fuzz.ratio(on_check, on_record) >= 90 or ("-" in on_record and on_check == on_record.split("-")[0])


def _given_match(check_people: tuple[Person, ...], donor: Donor) -> tuple[str, int]:
    rec_firsts = [p.first for p in donor.name.people if p.first]
    named = [p for p in check_people if p.first]
    if not named or not rec_firsts:
        return "not_on_check", 0
    matched, used, initial_only = 0, set(), False
    for p in named:
        for i, rf in enumerate(rec_firsts):
            if i in used:
                continue
            if len(p.first) > 1 and _same_first(p.first, rf):
                matched += 1; used.add(i); break
            if len(p.first) == 1 and rf.startswith(p.first):
                matched += 1; used.add(i); initial_only = True; break
    if matched == 0:
        return "conflict", 0
    return ("initial" if initial_only else "exact"), matched


def _score(c: Candidate) -> int:
    s = 0
    s += 100 if "slip_id" in c.found_by else 0
    s += 100 if "barcode" in c.found_by else 0
    s += {"exact": 30, "close": 18, "none": -30}[c.surname_match]
    s += {"exact": 30, "initial": 12, "conflict": -25, "not_on_check": 0}[c.given_name_match]
    if c.people_on_check > 1 and c.people_matched >= 2:
        s += 15
    s += 20 if c.zip_match else -5
    return s


def find_candidates(check: Check, idx: DonorIndex) -> list[Candidate]:
    cands: dict[str, Candidate] = {}

    def add(did: str, how: str):
        if did in idx.by_id:
            cands.setdefault(did, Candidate(did)).found_by.add(how)

    if check.slip_id:
        add(check.slip_id, "slip_id")
    if check.barcode_id:
        add(check.barcode_id, "barcode")
    surnames = list(idx.by_surname)
    for s in check.payer.surnames:
        for did in idx.by_surname.get(s, []):
            add(did, "surname")
        for close, score, _ in process.extract(s, surnames, scorer=fuzz.ratio, score_cutoff=75, limit=8):
            if close_surname(s, close):
                for did in idx.by_surname[close]:
                    add(did, "surname_close")

    out = []
    for c in cands.values():
        d = idx.by_id[c.donor_id]
        if set(check.payer.surnames) & set(d.name.surnames):
            c.surname_match = "exact"
        elif any(close_surname(a, b) for a in check.payer.surnames for b in d.name.surnames):
            c.surname_match = "close"
        c.given_name_match, c.people_matched = _given_match(check.payer.people, d)
        c.people_on_check = len(check.payer.people)
        c.zip_match = bool(check.payer_zip) and check.payer_zip == d.zip
        c.score = _score(c)
        # Surname-only hits that conflict on first name and live elsewhere are noise.
        by_id = bool(c.found_by & {"slip_id", "barcode"})
        if not by_id and c.given_name_match == "conflict" and not c.zip_match:
            continue
        out.append(c)
    out.sort(key=lambda c: (-c.score, c.donor_id))
    ids = [c for c in out if c.found_by & {"slip_id", "barcode"}]
    rest = [c for c in out if c not in ids]
    return (ids + rest)[:MAX_CANDIDATES]


@dataclass
class RulesDecision:
    decision: str  # MATCH | REVIEW | NEW
    donor_id: str | None
    reason: str


def rules_key(check: Check, cands: list[Candidate]) -> RulesDecision:
    """A conservative, explainable first key. It says MATCH only on strong, unambiguous evidence."""
    if check.slip_id and check.barcode_id and check.slip_id != check.barcode_id:
        return RulesDecision("REVIEW", None, "The printed slip ID and the barcode disagree.")
    by_id = [c for c in cands if c.found_by & {"slip_id", "barcode"}]
    if (check.slip_id or check.barcode_id) and not by_id:
        return RulesDecision("REVIEW", None, "The ID on the reply slip is not in the donor file.")
    if by_id:
        c = by_id[0]
        if c.surname_match in ("exact", "close") and c.given_name_match != "conflict":
            return RulesDecision("MATCH", c.donor_id, "The reply-slip ID matches, and the name on the check fits that record.")
        # The slip belongs to someone else (a relative's slip, or a misread digit). The person who wrote the check is
        # normally the donor, so if their own record is on file, suggest that one. A person still decides.
        own = [x for x in cands if x is not c and x.surname_match == "exact" and x.given_name_match == "exact" and x.zip_match]
        if own:
            return RulesDecision("REVIEW", own[0].donor_id, "The reply-slip ID points to a record with a different name. Another record has the name and ZIP printed on the check.")
        if c.surname_match in ("exact", "close"):
            return RulesDecision("REVIEW", c.donor_id, "The reply-slip ID matches the surname, but the first name on the check differs.")
        return RulesDecision("REVIEW", c.donor_id, "The reply-slip ID points to a record with a different name than the check.")
    strong = [c for c in cands if c.surname_match == "exact" and c.given_name_match == "exact" and c.zip_match]
    if check.payer.kind == "joint":
        both = [c for c in strong if c.people_matched >= 2]
        strong = both or strong
    if len(strong) == 1:
        return RulesDecision("MATCH", strong[0].donor_id, "One record has the same name and ZIP, and no other record fits.")
    if len(strong) > 1:
        return RulesDecision("REVIEW", strong[0].donor_id, f"{len(strong)} records have the same name and ZIP.")
    likely = [c for c in cands if c.surname_match != "none" and c.given_name_match in ("exact", "initial")]
    if likely:
        return RulesDecision("REVIEW", likely[0].donor_id, "A likely record exists, but the evidence isn't strong enough to match it.")
    household = [c for c in cands if c.surname_match == "exact" and c.zip_match]
    if household and check.payer.kind != "trust_or_org":
        # Same surname, same ZIP, different first name: often a spouse or relative in a household that already gives.
        # Calling it NEW risks a duplicate record, so a person looks at the record first.
        return RulesDecision("REVIEW", household[0].donor_id, f"No record has this first name, but {len(household)} record(s) share the surname and ZIP. Same household, or a new donor?")
    if check.payer.kind == "trust_or_org":
        same = [c for c in cands if c.surname_match != "none"]
        if same:
            zipped = [c for c in same if c.zip_match]
            hint = (zipped or same)[0].donor_id
            return RulesDecision("REVIEW", hint, f"The check is from a trust or organization, and {len(same)} records share its surname. A person must pick one or create a new record.")
    return RulesDecision("NEW", None, "No donor record fits the name on this check.")


def amount_band(check: Check, d: Donor) -> str:
    a = check.amount_to_record
    if a is None or d.median_amount is None:
        return "no_history"
    if a > (d.max_amount or a) * Decimal("1.5"):
        return "higher_than_ever"
    if a < d.median_amount * Decimal("0.5"):
        return "lower_than_usual"
    return "typical"


def days_since(iso: str, ref: str) -> int | None:
    try:
        return (date.fromisoformat(ref) - date.fromisoformat(iso)).days
    except ValueError:
        return None
