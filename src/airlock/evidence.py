"""The airlock: the one place where data is prepared for Claude, and the one place where it is checked.

Every value that crosses is one of eight kinds, and there is no ninth:

  number   an amount or a count, computed on this computer
  flag     yes or no
  label    one of a fixed set of words written in this file ("exact", "joint", "Household", ...)
  id       a donor ID that exists in the food bank's own donor file
  code     an appeal code that exists in the food bank's own appeals file
  date     a calendar date
  ref      this run's own reference for the check ("SCAN-0007")
  text     a memo or slip note in which every word is on the public word list (wordlist.py);
           every other word is replaced by [WORD] or [NAME], every run of digits by [NUMBER]

A name, a street, a ZIP, a check number or a bank number is none of these kinds, so there is no field it could
travel in. `build_evidence` produces the payload. `LeakGuard.scan` then re-checks the finished payload value by
value, without trusting the builder; one failure and the payload is not sent, and a person handles that check.

House rule (CLAUDE.md): a new field must be given a kind in FIELD_KINDS or the guard blocks every payload.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .load import Check
from .match import Candidate, DonorIndex, amount_band, days_since
from .wordlist import SAFE_WORDS

# Words that join the names on a payer line or a donor record ("MR AND MRS ...", "... FAMILY TRUST"). Never watched.
GLUE_WORDS = {"and", "or", "the", "of", "mr", "mrs", "ms", "dr", "jr", "sr", "family", "trust", "revocable", "living",
              "estate"}
# Words that say what an organization is. Dropped from an organization's name only: a person can be named Church.
ORG_WORDS = {"foundation", "fund", "local", "business", "congregation", "club", "group", "church", "charitable",
             "company", "inc", "llc"}
GENERIC_WORDS = GLUE_WORDS | ORG_WORDS

# --- Places in a note where a name or an address is expected -------------------------------------------------------
# A word on the list can still be a name (Blessing, Hope) or a street (Memorial Drive). The list cannot tell, so in
# the places below a capitalised word is withheld even when it is on the list. In a note with no lowercase words
# (ALL CAPITALS) every word in such a place counts as capitalised.
_SLOT_KEEP = frozenset(
    "my our the a his her their your late beloved dear and mom dad mother father grandma grandpa grandmother "
    "grandfather husband wife parents daughter sister brother aunt uncle family".split())
_TITLES = ("mr", "mrs", "ms", "miss", "dr", "rev", "pastor", "mister")
_PERSON_END, _PLACE_END = ".,;!?\n(", ".;!?\n"
# (the words that open the place, how many words after them are looked at, the characters that close it)
_CUES: tuple[tuple[tuple[str, ...], int, str], ...] = (
    *(((t,), 2, _PERSON_END) for t in _TITLES),
    *((c, 4, _PERSON_END) for c in (("memory", "of"), ("honor", "of"), ("honour", "of"), ("behalf", "of"),
                                    ("celebration", "of"), ("imo",), ("iho",), ("dear",), ("attn",), ("from",))),
    *((c, 5, _PLACE_END) for c in (("address",), ("moved",), ("moving",), ("relocated",), ("now", "at"),
                                   ("live", "at"), ("lives", "at"), ("mail", "to"), ("corner", "of"))),
    *((c, 4, _PERSON_END) for c in (("employer",), ("company",), ("work", "at"), ("works", "at"), ("work", "for"),
                                    ("works", "for"), ("retired", "from"))),
)
_STREET = frozenset("drive street road lane way avenue boulevard court circle trail parkway highway "
                    "dr st rd ln ave blvd ct cir trl pkwy hwy".split())
_DRIVES = frozenset("food toy coat blood supply supplies donation canned can turkey book clothing diaper fund "
                    "pantry giving hunger".split())  # "Food Drive" is not a street
_SIGNOFF = frozenset("love sincerely regards blessings yours truly thanks you cheers best respectfully gratefully "
                     "bless signed wishes peace".split())
_NUMBER_WORDS = frozenset(
    "zero oh one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million".split())

PAYER_KINDS = ("individual", "joint", "initial_only", "trust_or_org", "organization", "unknown")
RECORD_TYPES = ("Individual", "Household", "Business", "Faith or civic group", "Foundation", "Other")
MONTHLY_STATUSES = ("Active", "Ended by donor", "Card failed", "Other")
FOUND_BY = ("slip_id", "barcode", "surname", "surname_close")
SURNAME_MATCH = ("exact", "close", "none")
FIRST_NAME_MATCH = ("exact", "initial", "conflict", "not_on_check")
AMOUNT_BANDS = ("typical", "higher_than_ever", "lower_than_usual", "no_history")
PLACEHOLDERS = ("[NAME]", "[WORD]", "[NUMBER]", "[EMAIL]", "[PHONE]")
MAX_TEXT = 300
MAX_CANDIDATES_SENT = 8


class CandidateEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    donor_id: str
    found_by: list[Literal["slip_id", "barcode", "surname", "surname_close"]]
    surname_match: Literal["exact", "close", "none"]
    first_name_match: Literal["exact", "initial", "conflict", "not_on_check"]
    people_on_check_matched: int
    people_on_record: int
    zip_match: bool
    record_type: Literal["Individual", "Household", "Business", "Faith or civic group", "Foundation", "Other"]
    monthly_status: Literal["Active", "Ended by donor", "Card failed", "Other"] | None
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
    deposit_date: str | None
    check_date: str | None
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
    slip_id_not_on_file: bool
    memo_redacted: str | None
    slip_note_redacted: str | None
    candidates: list[CandidateEvidence]


# The kind of every field. The guard checks each value against its kind and blocks a field it does not know.
FIELD_KINDS: dict[str, str] = {
    "scan_ref": "ref", "deposit_date": "date", "check_date": "date",
    "amount_numeric": "number", "amount_written": "number", "amounts_disagree": "flag",
    "payer_kind": "label", "people_on_check": "number", "payer_zip_in_service_area": "flag",
    "reply_slip_present": "flag", "slip_appeal_code": "code", "slip_donor_id": "id", "barcode_donor_id": "id",
    "barcode_appeal_code": "code", "slip_id_not_on_file": "flag",
    "memo_redacted": "text", "slip_note_redacted": "text", "candidates": "candidates",
}
CANDIDATE_FIELD_KINDS: dict[str, str] = {
    "donor_id": "id", "found_by": "labels", "surname_match": "label", "first_name_match": "label",
    "people_on_check_matched": "number", "people_on_record": "number", "zip_match": "flag",
    "record_type": "label", "monthly_status": "label", "do_not_solicit": "flag",
    "gifts_since_2024": "number", "check_gifts_since_2024": "number", "usual_gift": "number",
    "largest_gift": "number", "days_since_last_gift": "number", "past_holiday_mail_gifts": "number",
    "amount_vs_history": "label",
}
LABELS: dict[str, tuple[str, ...]] = {
    "payer_kind": PAYER_KINDS, "found_by": FOUND_BY, "surname_match": SURNAME_MATCH,
    "first_name_match": FIRST_NAME_MATCH, "record_type": RECORD_TYPES, "monthly_status": MONTHLY_STATUSES,
    "amount_vs_history": AMOUNT_BANDS,
}
NULLABLE = {"deposit_date", "check_date", "amount_numeric", "amount_written", "slip_appeal_code", "slip_donor_id",
            "barcode_donor_id", "barcode_appeal_code", "memo_redacted", "slip_note_redacted", "monthly_status",
            "usual_gift", "largest_gift", "days_since_last_gift"}

_ID_OK = re.compile(r"[A-Za-z]{0,3}\d{3,12}")
_REF_OK = re.compile(r"(?:SCAN|CHK|CHECK|IMG|DOC|ROW|ID)[-_ ]?\d{1,6}", re.I)
_CODE_OK = re.compile(r"[A-Z0-9]{2,9}(?:-[A-Z0-9]{2,4})?")
_EMAIL = re.compile(r"\S+@\S+")
_PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.\-]?)?(?:\(?\d{3}\)?[\s.\-]?)?\d{3}[\s.\-]?\d{4}(?!\d)")
_TOKEN = re.compile(r"\[(?:NAME|WORD|NUMBER|EMAIL|PHONE)\]|[^\W\d_]+(?:['’][^\W\d_]+)*|\d+|\s+|.", re.S)
_SAFE_PUNCT = set(".,;:!?&()/+$%#\"'-")


def fold(word: str) -> str:
    """The form a word is compared in: lowercase, accents removed, apostrophes straightened, possessive dropped."""
    w = unicodedata.normalize("NFKD", word)
    w = "".join(ch for ch in w if not unicodedata.combining(ch)).casefold()
    w = w.replace("’", "'").replace("`", "'").strip("'")
    return w[:-2] if w.endswith("'s") else w


def _name_keys(raw: str) -> set[str]:
    keys: set[str] = set()
    for m in _TOKEN.finditer(unicodedata.normalize("NFKC", raw or "")):
        tok = m.group(0)
        if tok[0].isalpha():
            w = fold(tok)
            keys.update({w, w.replace("'", "")})
    return {k for k in keys if len(k) >= 2}


def _org_phrases(raw: str) -> set[str]:
    """An organization's name as phrases of two or more words ("first community church", "community church").
    Watched as a phrase, because its single words (first, community, church) are everyday words."""
    keys = [fold(m.group(0)) for m in _TOKEN.finditer(unicodedata.normalize("NFKC", raw or "")) if m.group(0)[0].isalpha()]
    out: set[str] = set()
    for a in range(len(keys)):
        for b in range(a + 2, min(len(keys), a + 6) + 1):
            run = keys[a:b]
            if not all(k in GENERIC_WORDS for k in run):
                out.add(" ".join(run))
    return out


def name_tokens(idx: DonorIndex, checks: list[Check]) -> set[str]:
    """What is watched for in notes, in the form `fold` gives: every word of every person's name in the donor file
    and on the checks, and every organization's name as a phrase (an entry with a space in it). Even when one of
    these is on the word list (a donor named Holiday or Church), it is replaced in notes."""
    words: set[str] = set()
    org_words: set[str] = set()
    phrases: set[str] = set()
    for d in idx.by_id.values():
        if d.name.people:  # individual and household records
            words |= _name_keys(d.raw_name)
        else:
            phrases |= _org_phrases(d.raw_name)
    for c in checks:
        if c.payer.kind == "organization":
            org_words |= _name_keys(c.payer_raw)
            phrases |= _org_phrases(c.payer_raw)
        else:
            words |= _name_keys(c.payer_raw)
    return (words - GLUE_WORDS) | (org_words - GENERIC_WORDS) | phrases


def _marks(toks: list[str], names: set[str]) -> list[str]:
    """One mark per token. For a word: K kept, N a name (or a word where a name goes), W off the list. For
    everything else: "" (handled by the caller). Numbers spelled out are rewritten to [NUMBER] in `toks` itself.
    [NAME] and [WORD] already in the text count as words, so a text that has been through once reads the same
    the second time (the guard relies on that)."""
    real = [i for i, t in enumerate(toks) if t not in PLACEHOLDERS and t[0].isalpha()]

    # Numbers spelled out: two or more number words in a row ("seven seven three eight one").
    w = 0
    while w < len(real):
        e = w
        while e + 1 < len(real) and fold(toks[real[e]]) in _NUMBER_WORDS and fold(toks[real[e + 1]]) in _NUMBER_WORDS \
                and not "".join(toks[real[e] + 1:real[e + 1]]).replace("-", "").strip():
            e += 1
        if e > w:
            for i in real[w:e + 1]:
                toks[i] = "[NUMBER]"
        w = e + 1

    W = [i for i, t in enumerate(toks) if t in ("[NAME]", "[WORD]") or (t not in PLACEHOLDERS and t[0].isalpha())]
    keys = {i: ("" if toks[i][0] == "[" else fold(toks[i])) for i in W}
    mark = [""] * len(toks)
    for i in W:
        k = keys[i]
        if k:
            mark[i] = "N" if (k in names or k.replace("'", "") in names) else ("K" if k in SAFE_WORDS else "W")

    def gap(a: int, b: int) -> str:  # what stands between two tokens
        return "".join(toks[a + 1:b])

    def joined(a: int, b: int) -> bool:  # only spaces between them
        return not gap(a, b).strip()

    def withhold(i: int) -> None:
        if mark[i] == "K":
            mark[i] = "N"

    # An organization's name, as a phrase.
    phrases = {tuple(n.split(" ")) for n in names if " " in n}
    if phrases:
        longest = max(map(len, phrases))
        for w in range(len(W)):
            for size in range(min(longest, len(W) - w), 1, -1):
                run = W[w:w + size]
                if tuple(keys[i] for i in run) in phrases and all(joined(a, b) for a, b in zip(run, run[1:])):
                    for i in run:
                        mark[i] = "N"
                    break

    mixed = any(toks[i][0].islower() for i in W)  # the note uses lowercase, so a capital letter means something

    def capital(i: int) -> bool:
        return toks[i][0].isupper() or not mixed

    # After words that introduce a person, an address or an employer.
    for w in range(len(W)):
        for cue, window, end in _CUES:
            last = w + len(cue) - 1
            if last + 1 >= len(W) or tuple(keys[i] for i in W[w:last + 1]) != cue:
                continue
            if not all(joined(a, b) for a, b in zip(W[w:last + 1], W[w + 1:last + 1])):
                continue
            seen, prev = 0, W[last]
            for n, i in enumerate(W[last + 1:]):
                g = gap(prev, i)
                stops = end
                if n == 0:  # right after the cue: "Mr. Do", "New address: ...", "love, ..."
                    stops = "".join(ch for ch in end if ch not in (".," if cue[0] in _TITLES else ","))
                if any(ch in g for ch in stops):
                    break
                prev = i
                if keys[i] in _SLOT_KEEP and mark[i] == "K":
                    continue
                seen += 1
                if capital(i):
                    withhold(i)
                if seen >= window:
                    break

    # A street: capitalised words that end in Drive, Road, Way ... ("Old Church Way"), but not "Food Drive".
    for w in range(1, len(W)):
        i = W[w]
        if keys[i] not in _STREET or not capital(i):
            continue
        run, prev = [], i
        for j in reversed(W[max(0, w - 3):w]):
            if not joined(j, prev) or not capital(j):
                break
            run.append(j)
            prev = j
        if run and not (keys[i] == "drive" and keys[run[0]] in _DRIVES):
            for j in (*run, i):
                withhold(j)

    if mixed:
        for w in range(len(W)):
            i = W[w]
            before = [t for t in toks[(W[w - 1] + 1 if w else 0):i] if t.strip()]
            run = [i]
            for j in W[w + 1:w + 4]:
                if not joined(run[-1], j) or not toks[j][0].isupper():
                    break
                run.append(j)
            if not toks[i][0].isupper():
                continue
            # A house number, then two or more capitalised words ("1200 Memorial Drive").
            if before and (before[-1][0].isdigit() or before[-1] == "[NUMBER]") and "$" not in before[-2:-1] and len(run) >= 2:
                for j in run:
                    withhold(j)
            # A signature: capitalised words after "Thank you -", "love," ...
            if w and keys[W[w - 1]] in _SIGNOFF and before and all(t in ",-:" for t in before):
                for j in run[:3]:
                    withhold(j)
            elif w and keys[W[w - 1]] in _SIGNOFF and "\n" in gap(W[w - 1], i) and not before:
                for j in run[:3]:
                    withhold(j)
    return mark


def filter_text(text: str, names: set[str]) -> str | None:
    """A memo or slip note, word by word. On the list, not a name, and not standing where a name or an address
    goes: kept. Anything else: replaced."""
    if not text or not text.strip():
        return None
    t = unicodedata.normalize("NFKC", text).replace("\r", "\n")
    t = "".join(ch if ch == "\n" or unicodedata.category(ch)[0] != "C" else " " for ch in t)  # control, zero-width
    t = re.sub(r"\be[\s\-]mail", "email", t, flags=re.I)  # "e-mail" is one word
    t = _PHONE.sub(" [PHONE] ", _EMAIL.sub(" [EMAIL] ", t))
    toks = [m.group(0) for m in _TOKEN.finditer(t)]
    mark = _marks(toks, names)
    out: list[str] = []
    size = 0
    for tok, mk in zip(toks, mark):
        if tok in PLACEHOLDERS:
            piece = tok
        elif tok[0].isdigit():
            piece = "[NUMBER]"
        elif tok.isspace():
            piece = " "
        elif mk:
            piece = {"N": "[NAME]", "W": "[WORD]"}.get(mk) or (tok if tok.isascii() else fold(tok))
        else:
            piece = tok if tok in _SAFE_PUNCT else " "
        if size + len(piece) > MAX_TEXT:
            break
        out.append(piece)
        size += len(piece)
    s = re.sub(r"\s+", " ", "".join(out)).strip()
    return s or None


def redact(text: str, forbidden: set[str]) -> str | None:  # the name the rest of the code and the docs use
    return filter_text(text, forbidden)


def text_problems(s: str, names: set[str]) -> list[str]:
    """The guard's own reading of a text value. It does not trust `filter_text`."""
    hits: list[str] = []
    if len(s) > MAX_TEXT:
        hits.append("text_too_long")
    if not s.isascii():
        hits.append("text_has_non_ascii")
    for m in _TOKEN.finditer(s):
        tok = m.group(0)
        if tok in PLACEHOLDERS or tok == " " or tok in _SAFE_PUNCT:
            continue
        if tok[0].isdigit():
            hits.append("text_has_digits")
        elif tok[0].isalpha():
            key = fold(tok)
            if key in names or key.replace("'", "") in names:
                hits.append("text_has_a_name")
            elif key not in SAFE_WORDS:
                hits.append("text_has_a_word_off_the_list")
        else:
            hits.append("text_has_a_character_off_the_list")
    if not hits and filter_text(s, names) != s:
        # The rules for organization names, spelled-out numbers and the places where a name goes: a text that has
        # been through the filter does not change when it goes through again.
        hits.append("text_has_a_word_where_a_name_goes")
    return hits


def code_ok(x, appeals: set[str] | None, names: set[str]) -> bool:
    """An appeal code crosses only if it is in the appeals file, has the shape of a code (capitals and digits, one
    optional dash, no spaces), and holds no watched name ("MEM-MAYWEATHER" does not cross)."""
    if not isinstance(x, str) or not _CODE_OK.fullmatch(x) or (appeals is not None and x not in appeals):
        return False
    return not any(fold(run) in names for run in re.findall(r"[A-Za-z]{2,}", x))


def _shape(x: str) -> str:
    return re.sub(r"[A-Za-z]", "A", re.sub(r"\d", "9", x))


def _iso(s: str) -> str | None:
    try:
        return date.fromisoformat(s).isoformat() if s and len(s) == 10 else None
    except ValueError:
        return None


def _label(value: str, allowed: tuple[str, ...], default: str | None) -> str | None:
    return value if value in allowed else default


def build_evidence(check: Check, cands: list[Candidate], idx: DonorIndex, service_zips: set[str],
                   forbidden: set[str], appeals: set[str] | None = None) -> CheckEvidence:
    def donor_id(x: str) -> str | None:  # an ID is sent only if it is in the donor file
        return x if x and x in idx.by_id else None

    def appeal(x: str) -> str | None:  # an appeal code is sent only if it is in the appeals file and looks like a code
        return x if x and code_ok(x, appeals, forbidden) else None

    rows = []
    for c in cands[:MAX_CANDIDATES_SENT]:
        d = idx.by_id[c.donor_id]
        rows.append(CandidateEvidence(
            donor_id=c.donor_id,
            found_by=sorted(c.found_by),
            surname_match=c.surname_match,
            first_name_match=c.given_name_match,
            people_on_check_matched=c.people_matched,
            people_on_record=len(d.name.people),
            zip_match=c.zip_match,
            record_type=_label(d.record_type, RECORD_TYPES, "Other"),
            monthly_status=_label(d.monthly_status, MONTHLY_STATUSES, "Other") if d.monthly_status else None,
            do_not_solicit=d.do_not_solicit,
            gifts_since_2024=d.gift_count,
            check_gifts_since_2024=d.check_gift_count,
            usual_gift=float(d.median_amount) if d.median_amount is not None else None,
            largest_gift=float(d.max_amount) if d.max_amount is not None else None,
            days_since_last_gift=days_since(d.last_gift, check.deposit_date) if d.last_gift else None,
            past_holiday_mail_gifts=d.holiday_mail_gifts,
            amount_vs_history=amount_band(check, d),
        ))
    unknown_id = any(x and x not in idx.by_id for x in (check.slip_id, check.barcode_id))
    return CheckEvidence(
        scan_ref=check.scan_id,
        deposit_date=_iso(check.deposit_date),
        check_date=_iso(check.check_date),
        amount_numeric=float(check.amount_numeric) if check.amount_numeric is not None else None,
        amount_written=float(check.amount_written) if check.amount_written is not None else None,
        amounts_disagree=check.amount_conflict,
        payer_kind=_label(check.payer.kind, PAYER_KINDS, "unknown"),
        people_on_check=len(check.payer.people),
        payer_zip_in_service_area=check.payer_zip in service_zips,
        reply_slip_present=check.slip_present,
        slip_appeal_code=appeal(check.slip_appeal),
        slip_donor_id=donor_id(check.slip_id),
        barcode_donor_id=donor_id(check.barcode_id),
        barcode_appeal_code=appeal(check.barcode_appeal),
        slip_id_not_on_file=unknown_id,
        memo_redacted=filter_text(check.memo_raw, forbidden),
        slip_note_redacted=filter_text(check.note_raw, forbidden),
        candidates=rows,
    )


def tally(ev: CheckEvidence) -> dict[str, int]:
    """How many values of each kind one payload holds. Written to the privacy receipt and shown on the demo page."""
    out = {k: 0 for k in ("number", "flag", "label", "id", "code", "date", "ref", "text")}
    words = {"note_words_kept": 0, "note_words_replaced": 0}

    def count(fields: dict[str, str], row: dict) -> None:
        for name, value in row.items():
            kind = fields.get(name)
            if value is None or kind in (None, "candidates"):
                continue
            if kind == "labels":
                out["label"] += len(value)
            else:
                out[kind] += 1
            if kind == "text":
                for m in _TOKEN.finditer(value):
                    if m.group(0) in PLACEHOLDERS:
                        words["note_words_replaced"] += 1
                    elif m.group(0)[0].isalpha():
                        words["note_words_kept"] += 1

    body = ev.model_dump(mode="json")
    count(FIELD_KINDS, body)
    for cand in body["candidates"]:
        count(CANDIDATE_FIELD_KINDS, cand)
    return {**out, **words, "values": sum(out.values())}


class LeakGuard:
    """Fails closed. It re-checks a finished payload value by value against the eight kinds. A payload with any
    value that is not provably one of them is never sent; that check goes to a person."""

    def __init__(self, forbidden_names: set[str], zips: set[str], donor_ids: set[str] | None = None,
                 appeals: set[str] | None = None):
        self.names = forbidden_names
        self.zips = {z for z in zips if z}
        self.donor_ids = set(donor_ids or ())
        self.appeals = appeals
        shapes: dict[str, int] = {}
        for i in self.donor_ids:
            shapes[_shape(i)] = shapes.get(_shape(i), 0) + 1
        # The shapes most IDs in the file have ("A999999"). In a file of 20 or more, an ID shaped like fewer than
        # 1 in 20 of the others is treated as a number that landed in the wrong column.
        self.id_shapes = {sh for sh, n in shapes.items() if len(self.donor_ids) < 20 or n * 20 >= len(self.donor_ids)}
        self._literals = {v for vals in LABELS.values() for v in vals} | set(PLACEHOLDERS)

    def _value(self, name: str, kind: str | None, v) -> list[str]:
        if kind is None:
            return [f"field_without_a_kind:{name}"]
        if v is None:
            return [] if name in NULLABLE else [f"missing:{name}"]
        if kind == "number":
            top = 1e6 if name in ("amount_numeric", "amount_written") else 1e8  # a check of $1,000,000 goes to a person
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v < top
            return [] if ok else [f"not_a_number:{name}"]
        if kind == "flag":
            return [] if isinstance(v, bool) else [f"not_yes_or_no:{name}"]
        if kind == "label":
            return [] if isinstance(v, str) and v in LABELS[name] else [f"label_off_the_list:{name}"]
        if kind == "labels":
            ok = isinstance(v, list) and all(isinstance(x, str) and x in LABELS[name] for x in v)
            return [] if ok else [f"label_off_the_list:{name}"]
        if kind == "id":
            if not (isinstance(v, str) and v in self.donor_ids and _ID_OK.fullmatch(v)):
                return [f"id_not_in_the_donor_file:{name}"]
            return [] if _shape(v) in self.id_shapes else [f"id_unlike_the_rest_of_the_file:{name}"]
        if kind == "code":
            return [] if code_ok(v, self.appeals, self.names) else [f"code_not_in_the_appeals_file:{name}"]
        if kind == "date":
            return [] if isinstance(v, str) and _iso(v) == v else [f"not_a_date:{name}"]
        if kind == "ref":
            return [] if isinstance(v, str) and _REF_OK.fullmatch(v) else [f"reference_not_plain:{name}"]
        if kind == "text":
            return [f"{h}:{name}" for h in text_problems(v, self.names)] if isinstance(v, str) else [f"not_text:{name}"]
        return [f"field_without_a_kind:{name}"]

    def scan(self, ev: CheckEvidence, check: Check | None = None) -> list[str]:
        body = ev.model_dump(mode="json")
        hits: list[str] = []
        for name, v in body.items():
            if name == "candidates":
                continue
            hits += self._value(name, FIELD_KINDS.get(name), v)
        if check is not None:
            # A number that sits in the wrong column: the check number or a ZIP in the amount box or the reference.
            number = re.sub(r"\D", "", check.check_number or "").lstrip("0")
            zip5 = re.sub(r"\D", "", check.payer_zip or "")[:5]
            for name in ("amount_numeric", "amount_written"):
                v = body.get(name)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and float(v).is_integer():
                    digits = str(int(v))
                    if (len(number) >= 3 and digits == number) or (len(digits) == 5 and (digits == zip5 or digits in self.zips)):
                        hits.append(f"number_is_the_check_number_or_a_zip:{name}")
            ref = re.sub(r"\D", "", str(body.get("scan_ref") or ""))
            if (len(number) >= 3 and number in ref) or (len(zip5) == 5 and zip5 in ref):
                hits.append("reference_holds_a_number_from_the_check:scan_ref")
        cands = body.get("candidates") or []
        if len(cands) > MAX_CANDIDATES_SENT:
            hits.append("too_many_candidates")
        for cand in cands:
            for name, v in cand.items():
                hits += self._value(name, CANDIDATE_FIELD_KINDS.get(name), v)
        return sorted(set(hits))

    def scrub(self, obj):
        """For everything else that leaves this computer (the desktop add-on's tool results): walks dicts, lists and
        strings and replaces any name word or input ZIP with a marker. Labels and on-file IDs pass untouched.
        Returns (clean, hits)."""
        hits: list[str] = []

        def clean(v):
            if isinstance(v, str):
                if v in self._literals or v in self.donor_ids:
                    return v
                parts = []
                for m in _TOKEN.finditer(v):
                    tok = m.group(0)
                    if tok not in PLACEHOLDERS and tok[0].isalpha() and (fold(tok) in self.names or fold(tok).replace("'", "") in self.names):
                        hits.append("name")
                        parts.append("[REDACTED]")
                    elif tok.isdigit() and len(tok) == 5 and tok in self.zips:
                        hits.append("zip")
                        parts.append("[REDACTED]")
                    else:
                        parts.append(tok)
                return "".join(parts)
            if isinstance(v, dict):
                return {k: clean(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [clean(x) for x in v]
            return v
        return clean(obj), hits
