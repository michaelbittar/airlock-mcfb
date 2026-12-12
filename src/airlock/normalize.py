"""Parsing helpers. These run locally and never call Claude.

Covers payer names printed on checks, donor display names from Raiser's Edge,
amounts written in words or numbers, and reply-slip barcodes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

ORG_WORDS = {
    "TRUST", "FOUNDATION", "FUND", "CHARITABLE", "LLC", "INC", "CO", "COMPANY", "CORP",
    "CORPORATION", "CHURCH", "GROUP", "CLUB", "ASSOCIATION", "MINISTRIES", "BANK", "ESTATE",
}
FILLER = {"FAMILY", "THE", "OF", "REVOCABLE", "LIVING", "AND", "&"}
TITLES = {"MR", "MRS", "MS", "MISS", "DR", "REV", "JR", "SR", "II", "III", "IV", "MD", "PHD"}
_LETTERS = str.maketrans({"Đ": "D", "đ": "d", "Ø": "O", "ø": "o", "Ł": "L", "ł": "l", "ß": "ss", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe"})


def to_ascii(text: str) -> str:
    """'José García' -> 'Jose Garcia'. A bank prints JOSE GARCIA; the donor file may say José García."""
    s = unicodedata.normalize("NFKD", (text or "").translate(_LETTERS))
    return "".join(ch for ch in s if not unicodedata.combining(ch))


@dataclass(frozen=True)
class Person:
    first: str  # full first name, a single-letter initial, or "" when unknown
    middle: str  # middle initial or ""
    last: str


@dataclass(frozen=True)
class ParsedName:
    # individual | joint | initial_only | trust_or_org | organization | unknown
    kind: str
    people: tuple[Person, ...]
    surnames: tuple[str, ...]


def _clean(raw: str) -> list[str]:
    s = to_ascii(raw).upper().replace(".", " ").replace(",", " ")
    s = re.sub(r"['’`]", "", s)  # O'BRIEN and O’BRIEN -> OBRIEN
    s = re.sub(r"[^A-Z0-9&\- ]", " ", s)
    s = s.replace("&", " & ")
    return [t for t in s.split() if t not in TITLES]


def _surname_keys(last: str) -> list[str]:
    """SMITH-JONES is also found as SMITH and as JONES."""
    return [last] + ([p for p in last.split("-") if p] if "-" in last else [])


def _split_people(tokens: list[str]) -> list[list[str]]:
    parts, cur = [], []
    for t in tokens:
        if t in ("&", "AND", "OR"):
            if cur:
                parts.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        parts.append(cur)
    return parts


def parse_payer(raw: str) -> ParsedName:
    """Parse the payer name printed on a check, e.g. 'LANE R BLUEBONNET', 'N. DEWBERRY',
    'KAI MISTFLOWER & REMY MISTFLOWER', 'HORSEMINT FAMILY TRUST'."""
    if "," in raw and "&" not in raw:  # "BLUEBONNET, LANE R" -> "LANE R BLUEBONNET"
        left, _, right = raw.partition(",")
        if _clean(right) and _clean(left):
            raw = f"{right} {left}"
    toks = _clean(raw)
    if not toks:
        return ParsedName("unknown", (), ())
    if any(t in ORG_WORDS for t in toks):
        core = [t for t in toks if t not in ORG_WORDS and t not in FILLER]
        return ParsedName("trust_or_org", (), (core[-1],) if core else ())
    people: list[Person] = []
    for part in _split_people(toks):
        if len(part) == 1:
            people.append(Person(part[0], "", ""))  # first name only ("JOHN & MARY SMITH")
        else:
            middle = part[1] if len(part) == 3 and len(part[1]) == 1 else ""
            people.append(Person(part[0], middle, part[-1]))
    last = next((p.last for p in reversed(people) if p.last), "")
    people = [Person(p.first, p.middle, p.last or last) for p in people]
    if len(people) > 1:
        kind = "joint"
    elif len(people[0].first) == 1:
        kind = "initial_only"
    else:
        kind = "individual"
    surnames = tuple(dict.fromkeys(k for p in people if p.last for k in _surname_keys(p.last)))
    return ParsedName(kind, tuple(people), surnames)


def parse_donor_name(display_name: str, constituent_type: str) -> ParsedName:
    """Parse a Raiser's Edge display name: 'Arden Firewheel' or 'A Basketflower & B Basketflower'."""
    if constituent_type not in ("Individual", "Household"):
        return ParsedName("organization", (), ())
    people = []
    for part in display_name.split("&"):
        toks = _clean(part)
        if not toks:
            continue
        people.append(Person(toks[0], "", toks[-1] if len(toks) > 1 else ""))
    last = next((p.last for p in reversed(people) if p.last), "")
    people = [Person(p.first, p.middle, p.last or last) for p in people]
    kind = "joint" if len(people) > 1 else "individual"
    return ParsedName(kind, tuple(people), tuple(dict.fromkeys(k for p in people if p.last for k in _surname_keys(p.last))))


_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}


def _words_to_amount(text: str) -> Decimal | None:
    s = text.lower().replace("-", " ").replace(",", " ")
    cents = Decimal(0)
    m = re.search(r"(\d{1,2})\s*/\s*100", s)
    if m:
        cents = Decimal(int(m.group(1))) / 100
        s = s[: m.start()]
    total, cur, seen = 0, 0, False
    for w in s.split():
        if w in _UNITS:
            cur += _UNITS[w]; seen = True
        elif w in _TENS:
            cur += _TENS[w]; seen = True
        elif w == "hundred":
            cur = (cur or 1) * 100; seen = True
        elif w == "thousand":
            total += (cur or 1) * 1000; cur = 0; seen = True
        elif w in ("and", "dollars", "dollar", "only", "no", "xx", "exactly"):
            continue
        else:
            return None
    return (Decimal(total + cur) + cents) if seen else None


def parse_amount(text: str) -> Decimal | None:
    """Parse '65.00', '$1,250.00', or 'Sixty-five and 00/100' into a Decimal."""
    t = (text or "").strip()
    if not t:
        return None
    try:
        return Decimal(t.replace("$", "").replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        val = _words_to_amount(t)
        return val.quantize(Decimal("0.01")) if val is not None else None


def parse_barcode(text: str) -> tuple[str, str]:
    """'*C104775|26HOL-DM*' -> ('C104775', '26HOL-DM'). Returns ('', '') if absent."""
    t = (text or "").strip().strip("*")
    if not t:
        return "", ""
    donor, _, appeal = t.partition("|")
    return donor.strip(), appeal.strip()
