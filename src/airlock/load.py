"""Load the CSV exports staff can already pull: check scan fields, and the Raiser's Edge donor, gift and appeal files."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .normalize import ParsedName, parse_amount, parse_barcode, parse_payer

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "data" / "sample"
DEFAULTS = {
    "checks": SAMPLE / "p4b_check_scans.csv",
    "donors": SAMPLE / "p2_constituents.csv",
    "gifts": SAMPLE / "p2_gifts.csv",
    "appeals": SAMPLE / "p2_appeals.csv",
    "zips": SAMPLE / "shared_zip_codes.csv",
}


# A check reference that can be shown to Claude: a plain prefix and digits. Any other scanner ID stays local and the
# check is referred to by its row ("ROW-0007").
_SAFE_REF = re.compile(r"(?:SCAN|CHK|CHECK|IMG|DOC|ROW|ID)[-_ ]?\d{1,6}", re.I)


def safe_ref(raw_id: str, check_number: str, payer_zip: str) -> bool:
    """The scanner's ID is shown to Claude only when it is a short counter ("SCAN-0007") that does not hold this
    check's number or ZIP. Anything else is replaced by the row number."""
    if not _SAFE_REF.fullmatch(raw_id or ""):
        return False
    digits = re.sub(r"\D", "", raw_id)
    number = re.sub(r"\D", "", check_number or "").lstrip("0")
    zip5 = re.sub(r"\D", "", payer_zip or "")[:5]
    return not ((len(number) >= 3 and number in digits) or (len(zip5) == 5 and zip5 in digits))


def iso_date(text: str) -> str:
    """'2026-12-07', '12/07/2026' or '12/7/26' -> '2026-12-07'. Anything else is returned unchanged (and never sent)."""
    t = (text or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    return t


def read_csv(path: Path | str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


@dataclass
class Check:
    scan_id: str  # the reference used everywhere, safe to show Claude (see _SAFE_REF)
    batch: str
    deposit_date: str
    check_number: str  # stays local, never sent to Claude
    check_date: str
    amount_numeric: Decimal | None
    amount_written: Decimal | None
    payer_raw: str  # stays local, never sent to Claude
    payer: ParsedName  # stays local; only derived features leave
    payer_zip: str  # stays local; only match yes/no leaves
    memo_raw: str
    slip_present: bool
    slip_appeal: str
    slip_id: str
    barcode_id: str
    barcode_appeal: str
    note_raw: str
    scan_raw: str = ""  # the scanner's own ID when it differs from scan_id; stays local

    @property
    def amount_to_record(self) -> Decimal | None:
        # The amount in words is the legal amount of a check (D4).
        return self.amount_written if self.amount_written is not None else self.amount_numeric

    @property
    def amount_conflict(self) -> bool:
        return (
            self.amount_written is not None
            and self.amount_numeric is not None
            and self.amount_written != self.amount_numeric
        )


def load_checks(path: Path | str) -> list[Check]:
    out = []
    for n, r in enumerate(read_csv(path), start=1):
        raw_id = r.get("scan_id", "")
        bid, bappeal = parse_barcode(r.get("reply_slip_barcode", ""))
        out.append(Check(
            scan_id=raw_id if safe_ref(raw_id, r.get("check_number", ""), r.get("payer_zip", "")) else f"ROW-{n:04d}",
            scan_raw="" if safe_ref(raw_id, r.get("check_number", ""), r.get("payer_zip", "")) else raw_id,
            batch=r.get("deposit_batch", ""),
            deposit_date=iso_date(r.get("deposit_date", "")),
            check_number=r.get("check_number", ""),
            check_date=iso_date(r.get("check_date", "")),
            amount_numeric=parse_amount(r.get("amount_numeric", "")),
            amount_written=parse_amount(r.get("amount_written", "")),
            payer_raw=r.get("payer_name_printed", ""),
            payer=parse_payer(r.get("payer_name_printed", "")),
            payer_zip=r.get("payer_zip", ""),
            memo_raw=r.get("memo_line", ""),
            slip_present=r.get("reply_slip_present", "").lower() == "yes",
            slip_appeal=r.get("reply_slip_appeal_code", ""),
            slip_id=r.get("reply_slip_id_printed", ""),
            barcode_id=bid,
            barcode_appeal=bappeal,
            note_raw=r.get("reply_slip_handwritten", ""),
        ))
    return out
