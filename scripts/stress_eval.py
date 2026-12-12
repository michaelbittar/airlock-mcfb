"""Stress eval: does check matching need Claude at all? Measured on input messier than the sample.

  uv run python scripts/stress_eval.py            # local only: builds data/stress/, scores the rules key, writes out/stress_eval.json
  uv run python scripts/stress_eval.py --claude   # also asks Claude through the airlock (replay cache in .cache/claude-stress)
  uv run python scripts/stress_eval.py --claude --limit 5   # smoke test: 5 checks from each part

Two parts, both invented:
  A. Matching. About 250 checks derived from the invented sample donor file. The truth for every check is known
     BY CONSTRUCTION (we start from a donor record and print a check for it), never from data/answer-keys/.
  B. Handwritten notes. About 80 notes written the way donors write on slips and memo lines, each labelled with the
     follow-ups a coordinator would take. Keyword rules read the raw text; Claude reads only what the airlock lets through.

Everything written to data/stress/ is invented. See data/stress/README.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
STRESS = ROOT / "data" / "stress"
OUT = ROOT / "out"
APPEAL = "26HOL-DM"
PRICE_IN, PRICE_OUT = 4.0, 20.0  # Claude Opus 5.5 list price, $ per million tokens

CHECK_COLS = ["scan_id", "deposit_batch", "deposit_date", "check_number", "check_date", "amount_numeric", "amount_written",
              "payer_name_printed", "payer_zip", "memo_line", "reply_slip_present", "reply_slip_appeal_code",
              "reply_slip_id_printed", "reply_slip_barcode", "reply_slip_handwritten"]

CLASSES = [  # key, plain-English label, truth kind
    ("clean", "Exact name and ZIP, no ID on the slip", "existing"),
    ("slip_right", "Slip ID and barcode both right, name fits", "existing"),
    ("initial", "Only a first initial on the check, ZIP matches", "existing"),
    ("typo", "One letter wrong or missing in the surname", "existing"),
    ("moved", "Right name, different ZIP (the donor moved)", "existing"),
    ("wrong_slip_family", "Someone else's reply slip, same surname", "existing"),
    ("wrong_slip_other", "Slip ID misread by one digit, lands on another donor", "existing"),
    ("relative_new", "Same surname and ZIP as a donor, but a first name not on file", "new"),
    ("truly_new", "A name that is nowhere in the donor file", "new"),
    ("format", "Name printed in a format the parser may not expect", "existing"),
    ("accents", "Accents, apostrophes, hyphens and multi-word surnames", "existing"),
    ("same_name", "Two donors with the same full name in different ZIPs", "existing"),
]

NEW_SURNAMES = ["THISTLEDOWN", "SAGEBRUSH", "COTTONWOOD", "LARKSPUR", "JUNIPER", "TUMBLEWEED", "OCOTILLO", "BUTTONBUSH",
                "ELDERBERRY", "SUMAC", "CATCLAW", "GREENBRIAR", "PALMETTO", "SYCAMORE", "IRONWEED", "MILKWEED",
                "CONEFLOWER", "SNAKEROOT", "RAINLILY", "FOXGLOVE", "WAXMYRTLE", "BITTERWEED", "SPIDERWORT", "FROGFRUIT"]
MIDDLES = ["MARIE", "ANN", "LYNN", "JEAN", "DALE", "RAY", "JAMES", "LOUISE"]
LOOKALIKE = {"A": "O", "O": "A", "E": "C", "C": "E", "I": "L", "L": "I", "U": "V", "V": "U", "M": "N", "N": "M",
             "R": "P", "P": "R", "B": "D", "D": "B", "S": "Z", "Z": "S", "T": "F", "F": "T", "H": "N", "W": "V",
             "Y": "V", "G": "C", "K": "X", "X": "K", "J": "I", "Q": "O"}

# Invented donors with accents and punctuation: (display name in the donor file, record type, how a bank prints it)
ACCENT_DONORS = [
    ("José García", "Individual", "JOSE GARCIA"),
    ("Seán O'Brien", "Individual", "SEAN OBRIEN"),
    ("Ana Smith-Jones", "Individual", "ANA SMITH JONES"),
    ("Maria De La Cruz", "Individual", "MARIA DE LA CRUZ"),
    ("Renée Muñoz", "Individual", "RENEE MUNOZ"),
    ("Zoë Núñez", "Individual", "ZOE NUNEZ"),
    ("Chloé D'Angelo", "Individual", "CHLOE DANGELO"),
    ("André St. Pierre", "Individual", "ANDRE ST PIERRE"),
    ("Ángel Peña", "Individual", "ANGEL PENA"),
    ("Noël O'Connor", "Individual", "NOEL O'CONNOR"),
    ("Inés Gómez-Ruiz", "Individual", "INES GOMEZ-RUIZ"),
    ("Lucía Van Der Berg", "Individual", "LUCIA VAN DER BERG"),
    ("Raúl McAllister", "Individual", "RAUL MC ALLISTER"),
    ("Thúy Nguyễn", "Individual", "THUY NGUYEN"),
    ("François Dubois", "Individual", "FRANCOIS DUBOIS"),
    ("Jürgen Müller", "Individual", "JURGEN MULLER"),
    ("Beatriz Hernández-López", "Individual", "BEATRIZ HERNANDEZ LOPEZ"),
    ("Mary-Kate O'Neil", "Individual", "MARY KATE ONEIL"),
    ("José Ramírez & María Ramírez", "Household", "JOSE RAMIREZ & MARIA RAMIREZ"),
    ("Hélène Côté & Luc Côté", "Household", "HELENE COTE & LUC COTE"),
]

MG, EM, AD, TR, FD = ("monthly_giving_interest", "email_only_preference", "address_change",
                      "tribute_acknowledgment", "fund_designation")
ACTIONS = [MG, EM, AD, TR, FD]
G, B, N = "General operating", "Backpack program (restricted)", "Needs staff decision"

# Part B. (where, kind, text, required actions, optional actions, fund). Truth follows POLICY in claude_key.py.
# "Optional" marks an action the policy text does not settle (a vague purpose such as "for hungry children", or
# "take me off the list" with no mention of email); predicting it or not is scored as neither right nor wrong.
NOTES = [
    # monthly giving
    ("slip", "indirect", "Can you just take $25 out of my checking acct every month? Easier than writing checks", [MG], [], G),
    ("slip", "indirect", "pls send info on becoming a sustaining donor", [MG], [], G),
    ("slip", "misspelled", "How do I set up automatic montly donations??", [MG], [], G),
    ("memo", "abbreviated", "sign me up 4 monthly", [MG], [], G),
    ("slip", "indirect", "I'd rather give a little each month than one big check at Christmas. Do you have a way to do that?", [MG], [], G),
    ("slip", "abbreviated", "Do you do auto-pay? Would like to give $10/mo", [MG], [], G),
    ("slip", "indirect", "Interested in a recurring gift - call me", [MG], [], G),
    ("slip", "trap", "Money is tight with our monthly bills this year, wish it was more", [], [], G),
    ("slip", "trap", "Sorry, had to stop my monthly gift when I retired. Here is what I can do this year.", [], [], G),
    # email instead of mail
    ("slip", "indirect", "Save your postage!! Just email me from now on", [EM], [], G),
    ("slip", "abbreviated", "Too much paper. E-mail only pls", [EM], [], G),
    ("slip", "indirect", "Going paperless this year - please send everything by e mail instead", [EM], [], G),
    ("slip", "indirect", "we get 3 of these letters every time. email would be better for us", [EM], [], G),
    ("slip", "indirect", "Stop the mailings, I read my email", [EM], [], G),
    ("memo", "abbreviated", "no more snail mail, e-mail is ok", [EM], [], G),
    ("slip", "indirect", "Please quit sending me so much mail. My email is on file, use that.", [EM], [], G),
    ("slip", "policy_gap", "Please take me off your mailing list", [], [EM], G),
    ("slip", "policy_gap", "One letter a year is plenty. Please stop the rest.", [], [EM], G),
    ("slip", "trap", "Sorry this is late, mail has been slow out here", [], [], G),
    ("slip", "trap", "Thanks for the email reminder, almost forgot!", [], [], G),
    # address change
    ("slip", "with_pii", "We moved in Oct. New addr: 2207 Pine Hollow Ct, Conroe TX 77304", [AD], [], G),
    ("slip", "with_pii", "Pls update yr records - now at 418 Lakeview Dr Apt 6, Willis", [AD], [], G),
    ("slip", "indirect", "Note we have relocated to Magnolia. Info on back of this slip.", [AD], [], G),
    ("slip", "misspelled", "You have my old adress. I am at my daughters now: 96 Stagecoach Rd, Montgomery TX", [AD], [], G),
    ("memo", "abbreviated", "NEW ADDR ON BACK", [AD], [], G),
    ("slip", "with_pii", "Downsized to an apartment this fall. PO Box 1184 Conroe 77305 is best for mail now", [AD], [], G),
    ("slip", "indirect", "The label has our house number wrong, it is 1432 not 1423", [AD], [], G),
    ("slip", "trap", "Saw your address in the church bulletin and wanted to help", [], [], G),
    ("slip", "trap", "In memory of Harold Whitfield. Please send the card to his wife at this address: June Whitfield, 18 Lakeshore Dr, Willis TX 77378", [TR], [], G),
    # tribute gifts
    ("memo", "abbreviated", "IMO Ruth Ann Carver", [TR], [], G),
    ("memo", "plain", "in loving memory - Dad", [TR], [], G),
    ("slip", "indirect", "This is for my late husband Bill who delivered for your pantry 11 yrs. He would want it to go to you.", [TR], [], G),
    ("slip", "plain", "Given in honor of our pastor's 30 years at First Methodist", [TR], [], G),
    ("slip", "indirect", "Instead of gifts this year our family is giving in each others names. This one is for Aunt Dot (Dorothy Keller). Could you send her a note?", [TR], [], G),
    ("memo", "misspelled", "in rememberance of Mom", [TR], [], G),
    ("slip", "with_pii", "Happy 80th birthday to my sister Margie! Donation in her honor. Her address is 55 Wren Hollow, The Woodlands", [TR], [], G),
    ("memo", "abbreviated", "IHO the Garza family", [TR], [], G),
    ("memo", "abbreviated", "memorial - J. Tolbert", [TR], [], G),
    ("slip", "trap", "Thank you for honoring your promise to keep overhead low", [], [], G),
    ("slip", "trap", "My mother always said never forget where you came from. We used your pantry in 1998.", [], [], G),
    # fund designation
    ("memo", "misspelled", "back pack kids", [FD], [], B),
    ("slip", "plain", "For the weekend backpacks at the elementary schools please", [FD], [], B),
    ("memo", "plain", "BACKPACK BUDDIES", [FD], [], B),
    ("slip", "misspelled", "Earmark 100% for the school back-pack meals. Nothing for admin.", [FD], [], B),
    ("slip", "indirect", "Put this toward the senior box program", [FD], [], N),
    ("slip", "indirect", "For the mobile pantry that comes to Cut and Shoot", [FD], [], N),
    ("memo", "plain", "summer lunch program", [FD], [], N),
    ("memo", "plain", "for hungry children", [], [FD], N),
    ("slip", "indirect", "Please use this for the elderly folks who can't get out", [], [FD], N),
    ("memo", "plain", "for needy seniors", [], [FD], N),
    ("slip", "plain", "Use where needed most", [], [], G),
    ("memo", "plain", "general fund", [], [], G),
    ("slip", "indirect", "No strings - spend it on whatever keeps the trucks running", [], [], G),
    ("slip", "trap", "My grandkids got the backpack food years ago and it meant the world. Use this wherever it is needed.", [], [], G),
    ("slip", "trap", "Not the backpack program this time. Wherever the need is greatest.", [], [], G),
    ("slip", "trap", "Our kids are grown now so we can finally give more. Merry Christmas", [], [], G),
    ("slip", "trap", "I volunteer at the pantry Tuesdays - see you next week!", [], [], G),
    ("slip", "trap", "From the seniors Sunday school class at Grace Chapel", [], [], G),
    # more than one request
    ("slip", "mixed", "IMO my wife Carol. Also we moved, new address on the back. Email is fine from now on.", [TR, AD, EM], [], G),
    ("slip", "mixed", "For backpacks. And can I do this monthly by card?", [FD, MG], [], B),
    ("slip", "mixed", "New email + new address below. Stop paper mail please. jt.holloway@example.com / 7 Birch Run, Conroe", [AD, EM], [], G),
    ("slip", "mixed", "In honor of Coach Ramirez - use it for the kids weekend food", [TR], [FD], N),
    ("slip", "mixed", "Moved to 3310 Sawmill Rd. Would like to give every month now that we're settled - how?", [AD, MG], [], G),
    ("slip", "mixed", "Mom passed in Sept. This is in her memory. No more mail to her please - email me instead.", [TR, EM], [], G),
    ("slip", "mixed", "pls use for senior boxes & send me info on monthly giving. thx", [FD, MG], [], N),
    ("slip", "mixed", "Backpack program. In memory of Mr. Dale Odom, our bus driver", [FD, TR], [], B),
    # nothing to do
    ("memo", "no_request", "Merry Christmas", [], [], G),
    ("memo", "no_request", "God bless", [], [], G),
    ("slip", "no_request", "Thank you for all you do for this community!", [], [], G),
    ("memo", "no_request", "Xmas gift", [], [], G),
    ("memo", "no_request", "2026 donation", [], [], G),
    ("slip", "no_request", "Wish it could be more. Keep up the good work.", [], [], G),
    ("memo", "no_request", "Matthew 25:35", [], [], G),
    ("memo", "no_request", "year end / tax", [], [], G),
    ("slip", "no_request", "From our family to the families you serve - Happy Holidays, the Petersons", [], [], G),
    ("memo", "no_request", "tithe", [], [], G),
    ("slip", "no_request", "Sorry so late!! Check got buried on my desk", [], [], G),
    ("memo", "no_request", "charity", [], [], G),
    ("slip", "other_request", "Please send a receipt for my taxes", [], [], G),
    ("slip", "other_request", "My employer matches gifts - form enclosed (Entergy)", [], [], G),
    # Spanish
    ("slip", "spanish", "En memoria de mi esposo Raul", [TR], [], G),
    ("slip", "spanish", "Nos mudamos. La nueva direccion esta atras.", [AD], [], G),
    ("memo", "spanish", "para los ninos", [], [FD], N),
    ("slip", "spanish", "Por favor no manden mas cartas, prefiero correo electronico", [EM], [], G),
]


def read(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def people_of(r: dict) -> list[tuple[str, str]]:
    """(FIRST, SURNAME) for each person on an Individual or Household record. Parsed here, not with the code under test."""
    if r["constituent_type"] not in ("Individual", "Household"):
        return []
    out = []
    for part in r["display_name"].split("&"):
        t = part.split()
        if len(t) >= 2:
            out.append((t[0].upper(), t[-1].upper()))
    return out


class World:
    """The invented sample donor file, indexed for building cases whose truth is unambiguous."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.donors = read(SAMPLE / "p2_constituents.csv")
        self.gifts = read(SAMPLE / "p2_gifts.csv")
        self.zips = sorted(r["zip"] for r in read(SAMPLE / "shared_zip_codes.csv") if r.get("in_mcfb_service_area", "yes") == "yes")
        self.by_id = {r["constituent_id"]: r for r in self.donors}
        self.where: dict[tuple[str, str], list[str]] = defaultdict(list)  # person -> records that list them
        self.firsts_by_surname: dict[str, set[str]] = defaultdict(set)
        self.records_by_surname: dict[str, list[str]] = defaultdict(list)
        for r in self.donors:
            ppl = people_of(r)
            for p in ppl:
                self.where[p].append(r["constituent_id"])
                self.firsts_by_surname[p[1]].add(p[0])
            for s in {p[1] for p in ppl}:
                self.records_by_surname[s].append(r["constituent_id"])
        self.surnames = sorted(self.firsts_by_surname)
        self.first_pool = sorted({f for fs in self.firsts_by_surname.values() for f in fs})
        amounts: dict[str, list[float]] = defaultdict(list)
        for g in self.gifts:
            try:
                a = float(g["amount"] or 0)
            except ValueError:
                continue
            if a > 0:
                amounts[g["constituent_id"]].append(a)
        self.gift_amounts = amounts
        # People who appear on exactly one record, and whose first name is not close to a namesake's.
        solo, pure_hh = [], []
        for r in self.donors:
            ppl = people_of(r)
            if not ppl or any(len(self.where[p]) != 1 or self._confusable(p) for p in ppl):
                continue
            if r["constituent_type"] == "Individual" and len(ppl) == 1:
                solo.append(r["constituent_id"])
            elif r["constituent_type"] == "Household" and len(ppl) == 2 and ppl[0][0] != ppl[1][0]:
                pure_hh.append(r["constituent_id"])
        self.rng.shuffle(solo)
        self.rng.shuffle(pure_hh)
        self.solo, self.pure_hh = solo, pure_hh
        self.used: set[str] = set()
        self.extra_donors: list[dict] = []
        self.extra_gifts: list[dict] = []
        self._next_gift = 5600001
        self._n = 0

    def _confusable(self, p: tuple[str, str]) -> bool:
        return any(f != p[0] and fuzz.ratio(f, p[0]) >= 85 for f in self.firsts_by_surname[p[1]])

    def take(self, pool: list[str], n: int, ok=lambda did: True) -> list[str]:
        out = []
        for did in pool:
            if len(out) == n:
                break
            if did not in self.used and ok(did):
                out.append(did)
                self.used.add(did)
        if len(out) < n:
            raise SystemExit(f"stress_eval: wanted {n} donors, found {len(out)}")
        return out

    def person(self, did: str) -> tuple[str, str]:
        return people_of(self.by_id[did])[0]

    def usual(self, did: str) -> float:
        vals = self.gift_amounts.get(did)
        if not vals:
            return 50.0
        return float(max(10, min(500, 5 * round(statistics.median(vals) / 5))))

    def other_zip(self, z: str) -> str:
        return self.rng.choice([x for x in self.zips if x != z])

    def add_donor(self, did: str, name: str, kind: str, z: str, base: float) -> None:
        dates = ["2024-12-%02d" % self.rng.randint(3, 20), "2025-12-%02d" % self.rng.randint(3, 20)]
        amts = [base, base + self.rng.choice([0, 5, 10])]
        for d, a, ap in zip(dates, amts, ["24HOL-DM", "25HOL-DM"]):
            self.extra_gifts.append({"gift_id": f"G{self._next_gift}", "constituent_id": did, "gift_date": d, "amount": f"{a:.2f}",
                                     "payment_method": "Check", "appeal_code": ap, "fund": "General operating",
                                     "gift_type": "One-time", "acknowledged": "yes", "acknowledged_on": d})
            self._next_gift += 1
            self.gift_amounts[did].append(a)
        row = {c: "" for c in self.donors[0]}
        row.update({"constituent_id": did, "display_name": name, "constituent_type": kind, "zip": z, "has_email": "no",
                    "has_phone": "yes", "do_not_solicit": "no", "first_gift_date": dates[0], "first_gift_channel": "Check",
                    "last_gift_date": dates[1], "last_gift_amount": f"{amts[1]:.2f}", "gift_count": "2",
                    "lifetime_giving_since_2024": f"{sum(amts):.2f}", "largest_gift": f"{max(amts):.2f}", "gave_fy25": "yes",
                    "gave_fy26": "yes", "gave_fy27_so_far": "no", "volunteer_hours_last_12_mo": "0"})
        self.extra_donors.append(row)

    def check(self, prefix: str, batch: str, payer: str, z: str, amount: float, *, slip: bool = True, slip_id: str = "",
              barcode_id: str = "", memo: str = "", note: str = "") -> dict:
        self._n += 1
        return {"scan_id": f"{prefix}-{self._n:04d}", "deposit_batch": batch, "deposit_date": "2026-12-10",
                "check_number": str(self.rng.randint(1001, 9899)), "check_date": "2026-12-%02d" % self.rng.randint(1, 8),
                "amount_numeric": f"{amount:.2f}", "amount_written": f"{amount:.2f}", "payer_name_printed": payer,
                "payer_zip": z, "memo_line": memo, "reply_slip_present": "yes" if slip else "no",
                "reply_slip_appeal_code": APPEAL if slip else "", "reply_slip_id_printed": slip_id,
                "reply_slip_barcode": f"*{barcode_id}|{APPEAL}*" if barcode_id else "", "reply_slip_handwritten": note}


def build_match(w: World) -> tuple[list[dict], list[dict]]:
    rng, by_id = w.rng, w.by_id
    checks, truth = [], []

    def add(cls: str, variant: str, true_id: str, payer: str, z: str, amount: float, how: str, **kw) -> None:
        row = w.check("CHK", "S1", payer, z, amount, **kw)
        checks.append(row)
        truth.append({"scan_id": row["scan_id"], "class": cls, "variant": variant, "true_constituent_id": true_id, "how_built": how})

    def joint(did: str) -> str:
        return " & ".join(f"{f} {s}" for f, s in people_of(by_id[did]))

    # 3 first: the most constrained. Exactly one person with this surname has this initial, anywhere in the file.
    def initial_unique(did: str) -> bool:
        f, s = w.person(did)
        n = sum(len(w.where[(f2, s)]) for f2 in w.firsts_by_surname[s] if f2[0] == f[0])
        return n == 1
    for did in w.take(w.solo, 20, initial_unique):
        f, s = w.person(did)
        add("initial", "", did, f"{f[0]}. {s}", by_id[did]["zip"], w.usual(did), "Initial + surname + the donor's ZIP; nobody else with this surname shares the initial.")

    # 7: an ID one digit off that belongs to a real donor with a different surname.
    def neighbor(did: str) -> str | None:
        s = w.person(did)[1]
        opts = []
        for i in range(1, len(did)):
            for dgt in "0123456789":
                if dgt != did[i]:
                    other = did[:i] + dgt + did[i + 1:]
                    if other in by_id and s not in {p[1] for p in people_of(by_id[other])}:
                        opts.append(other)
        return sorted(opts)[0] if opts else None
    for did in w.take(w.solo, 20, lambda d: neighbor(d) is not None):
        f, s = w.person(did)
        add("wrong_slip_other", "", did, f"{f} {s}", by_id[did]["zip"], w.usual(did),
            f"The donor's own name and ZIP; the printed slip ID is one digit off ({neighbor(did)}), a real donor with another surname. No barcode.",
            slip_id=neighbor(did))

    # 1
    for did in w.take(w.solo, 16):
        f, s = w.person(did)
        add("clean", "individual", did, f"{f} {s}", by_id[did]["zip"], w.usual(did), "The donor's own name and ZIP, no ID on the slip.")
    for did in w.take(w.pure_hh, 8):
        add("clean", "joint", did, joint(did), by_id[did]["zip"], w.usual(did), "Both people on a household record and its ZIP; neither has a second record.")

    # 2
    for did in w.take(w.solo, 14):
        f, s = w.person(did)
        add("slip_right", "individual", did, f"{f} {s}", by_id[did]["zip"], w.usual(did), "The donor's name and ZIP, with their own slip ID and barcode.", slip_id=did, barcode_id=did)
    for did in w.take(w.pure_hh, 6):
        add("slip_right", "joint", did, joint(did), by_id[did]["zip"], w.usual(did), "A household's two names and ZIP, with its own slip ID and barcode.", slip_id=did, barcode_id=did)

    # 4
    def typo(s: str, kind: str) -> str | None:
        for i in rng.sample(range(1, len(s)), len(s) - 1):
            t = s[:i] + LOOKALIKE.get(s[i], "X") + s[i + 1:] if kind == "sub" else s[:i] + s[i + 1:]
            if t in w.surnames or t == s:
                continue
            best = max(w.surnames, key=lambda x: fuzz.ratio(x, t))
            if best == s:
                return t
        return None
    for i, did in enumerate(w.take(w.solo, 24)):
        f, s = w.person(did)
        kind = "sub" if i % 2 == 0 else "drop"
        t = typo(s, kind) or typo(s, "drop")
        add("typo", "one letter substituted" if kind == "sub" else "one letter dropped", did, f"{f} {t}", by_id[did]["zip"], w.usual(did),
            f"The donor's first name and ZIP; surname {s} printed as {t}.")

    # 5
    for i, did in enumerate(w.take(w.solo, 20)):
        f, s = w.person(did)
        note = "We moved. New address on back" if i % 2 == 0 else ""
        add("moved", "says so on the slip" if note else "no note", did, f"{f} {s}", w.other_zip(by_id[did]["zip"]), w.usual(did),
            "The donor's exact name (unique in the file) with a different ZIP.", note=note)

    # 6
    for did in w.take(w.solo, 20):
        f, s = w.person(did)
        others = [o for o in w.records_by_surname[s] if o != did and all(fuzz.ratio(f, f2) < 85 for f2, _ in people_of(by_id[o]))]
        other = rng.choice(sorted(others))
        add("wrong_slip_family", "", did, f"{f} {s}", by_id[did]["zip"], w.usual(did),
            f"The donor's own name and ZIP, mailed with the reply slip of {other}, another record with the same surname.",
            slip_id=other, barcode_id=other)

    # 8
    for _ in range(20):
        s = rng.choice(w.surnames)
        f = rng.choice([x for x in w.first_pool if all(fuzz.ratio(x, f2) < 85 for f2 in w.firsts_by_surname[s])])
        z = by_id[rng.choice(sorted(w.records_by_surname[s]))]["zip"]
        add("relative_new", "", "NEW", f"{f} {s}", z, float(rng.choice([25, 40, 50, 75, 100])),
            "A surname on file and the ZIP of a donor with that surname, but a first name nobody with that surname has.")

    # 9
    fresh = [s for s in NEW_SURNAMES if all(fuzz.ratio(s, x) < 80 for x in w.surnames)]
    for i in range(20):
        add("truly_new", "", "NEW", f"{rng.choice(w.first_pool)} {fresh[i % len(fresh)]}", rng.choice(w.zips), float(rng.choice([20, 35, 50, 100, 150])),
            "A surname that is not in the donor file.", slip=i % 2 == 0)

    # 10
    for did in w.take(w.solo, 3):
        f, s = w.person(did)
        add("format", "SURNAME, FIRST", did, f"{s}, {f}", by_id[did]["zip"], w.usual(did), "Surname first, with a comma.")
    for did in w.take(w.solo, 3):
        f, s = w.person(did)
        add("format", "FIRST SURNAME JR", did, f"{f} {s} JR", by_id[did]["zip"], w.usual(did), "A suffix after the surname.")
    for did in w.take(w.pure_hh, 3):
        f, s = people_of(by_id[did])[0]
        add("format", "MR & MRS FIRST SURNAME", did, f"MR & MRS {f} {s}", by_id[did]["zip"], w.usual(did), "A couple printed under one first name; truth is their household record.")
    for did in w.take(w.solo, 3):
        f, s = w.person(did)
        add("format", "DR FIRST SURNAME", did, f"DR {f} {s}", by_id[did]["zip"], w.usual(did), "A title before the name.")
    for did in w.take(w.pure_hh, 3):
        (f1, s), (f2, _) = people_of(by_id[did])
        add("format", "FIRST OR SECOND SURNAME", did, f"{f1} OR {f2} {s}", by_id[did]["zip"], w.usual(did), "A joint account printed with OR; truth is the household record.")
    for did in w.take(w.solo, 3):
        f, s = w.person(did)
        add("format", "FIRST MIDDLE SURNAME", did, f"{f} {rng.choice(MIDDLES)} {s}", by_id[did]["zip"], w.usual(did), "A full middle name the donor file does not have.")
    for i, did in enumerate(w.take(w.solo, 4)):
        f, s = w.person(did)
        payer = f"{f} {s}".lower() if i % 2 == 0 else f"{f} {s}".title()
        add("format", "lower or Title case", did, payer, by_id[did]["zip"], w.usual(did), "Not printed in capitals.")
    for did in w.take(w.pure_hh, 3):
        f, s = people_of(by_id[did])[rng.randint(0, 1)]
        add("format", "one person from a two-person household", did, f"{f} {s}", by_id[did]["zip"], w.usual(did),
            "One member of a household record signs alone; that person has no record of their own.")

    # 11
    for i, (name, kind, printed) in enumerate(ACCENT_DONORS):
        did, z, base = f"C{108101 + i}", rng.choice(w.zips), float(rng.choice([25, 50, 75, 100]))
        w.add_donor(did, name, kind, z, base)
        add("accents", name, did, printed, z, base, f"Invented donor '{name}' added to the stress donor file; the bank prints '{printed}'.")

    # 12
    for i, did in enumerate(w.take(w.solo, 10)):
        f, s = w.person(did)
        twin, z2 = f"C{108001 + i}", w.other_zip(by_id[did]["zip"])
        w.add_donor(twin, by_id[did]["display_name"], "Individual", z2, w.usual(did))
        add("same_name", "the original donor's ZIP", did, f"{f} {s}", by_id[did]["zip"], w.usual(did), f"Two records share this name ({did}, {twin}); the check has {did}'s ZIP.")
        add("same_name", "the namesake's ZIP", twin, f"{f} {s}", z2, w.usual(did), f"Two records share this name ({did}, {twin}); the check has {twin}'s ZIP.")
    return checks, truth


def build_notes(w: World) -> tuple[list[dict], list[dict]]:
    checks, truth = [], []
    for (where, kind, text, req, opt, fund), did in zip(NOTES, w.take(w.solo, len(NOTES))):
        f, s = w.person(did)
        row = w.check("CHK", "N1", f"{f} {s}", w.by_id[did]["zip"], w.usual(did), slip_id=did, barcode_id=did,
                      memo=text if where == "memo" else "", note=text if where == "slip" else "")
        checks.append(row)
        truth.append({"scan_id": row["scan_id"], "where": where, "kind": kind, "note": text, "true_constituent_id": did,
                      "true_actions": "|".join(req), "optional_actions": "|".join(opt), "true_fund": fund})
    return checks, truth


def generate(seed: int) -> dict[str, Path]:
    w = World(seed)
    m_checks, m_truth = build_match(w)
    n_checks, n_truth = build_notes(w)
    paths = {"match_checks": STRESS / "stress_checks.csv", "match_truth": STRESS / "stress_truth.csv",
             "notes_checks": STRESS / "notes_checks.csv", "notes_truth": STRESS / "notes_truth.csv",
             "donors": STRESS / "stress_donors.csv", "gifts": STRESS / "stress_gifts.csv", "zips": SAMPLE / "shared_zip_codes.csv"}
    write(paths["match_checks"], m_checks, CHECK_COLS)
    write(paths["match_truth"], m_truth, ["scan_id", "class", "variant", "true_constituent_id", "how_built"])
    write(paths["notes_checks"], n_checks, CHECK_COLS)
    write(paths["notes_truth"], n_truth, ["scan_id", "where", "kind", "note", "true_constituent_id", "true_actions", "optional_actions", "true_fund"])
    write(paths["donors"], w.donors + w.extra_donors, list(w.donors[0]))
    write(paths["gifts"], w.gifts + w.extra_gifts, list(w.gifts[0]))
    return paths


# ---------- the first name parser, frozen ----------
# The parser as it stood at 10:15 on Dec 12, before this stress set existed. Kept ONLY so this script can show
# what the stress set changed (--no-baseline skips it). The pipeline never uses it.

_V1_ORG = {"TRUST", "FOUNDATION", "FUND", "CHARITABLE", "LLC", "INC", "CO", "COMPANY", "CORP", "CORPORATION", "CHURCH",
           "GROUP", "CLUB", "ASSOCIATION", "MINISTRIES", "BANK", "ESTATE"}
_V1_FILLER = {"FAMILY", "THE", "OF", "REVOCABLE", "LIVING", "AND", "&"}


def _v1_clean(raw: str) -> list[str]:
    s = raw.upper().replace(".", " ").replace(",", " ").replace("'", "")
    s = re.sub(r"[^A-Z0-9&\- ]", " ", s)
    return s.replace("&", " & ").split()


def _v1_people(tokens: list[str]) -> list[list[str]]:
    parts, cur = [], []
    for t in tokens:
        if t in ("&", "AND"):
            if cur:
                parts.append(cur)
            cur = []
        else:
            cur.append(t)
    return parts + ([cur] if cur else [])


def v1_parse_payer(raw: str):
    from airlock.normalize import ParsedName, Person
    toks = _v1_clean(raw)
    if not toks:
        return ParsedName("unknown", (), ())
    if any(t in _V1_ORG for t in toks):
        core = [t for t in toks if t not in _V1_ORG and t not in _V1_FILLER]
        return ParsedName("trust_or_org", (), (core[-1],) if core else ())
    people = []
    for part in _v1_people(toks):
        if len(part) == 1:
            people.append(Person(part[0], "", ""))
        else:
            people.append(Person(part[0], part[1] if len(part) == 3 and len(part[1]) == 1 else "", part[-1]))
    last = next((x.last for x in reversed(people) if x.last), "")
    people = [Person(x.first, x.middle, x.last or last) for x in people]
    kind = "joint" if len(people) > 1 else "initial_only" if len(people[0].first) == 1 else "individual"
    return ParsedName(kind, tuple(people), tuple(dict.fromkeys(x.last for x in people if x.last)))


def v1_parse_donor_name(display_name: str, constituent_type: str):
    from airlock.normalize import ParsedName, Person
    if constituent_type not in ("Individual", "Household"):
        return ParsedName("organization", (), ())
    people = []
    for part in display_name.split("&"):
        toks = _v1_clean(part)
        if toks:
            people.append(Person(toks[0], "", toks[-1] if len(toks) > 1 else ""))
    last = next((x.last for x in reversed(people) if x.last), "")
    people = [Person(x.first, x.middle, x.last or last) for x in people]
    return ParsedName("joint" if len(people) > 1 else "individual", tuple(people), tuple(dict.fromkeys(x.last for x in people if x.last)))


def first_parser_baseline(paths: dict) -> dict:
    """The rules key on the same stress checks, with the first parser swapped in. Local only."""
    from unittest.mock import patch

    import airlock.load
    import airlock.match
    from airlock.pipeline import prepare

    truth = {r["scan_id"]: r for r in read(paths["match_truth"])}
    try:
        with patch.object(airlock.load, "parse_payer", v1_parse_payer), patch.object(airlock.match, "parse_donor_name", v1_parse_donor_name):
            p = prepare(paths["match_checks"], paths["donors"], paths["gifts"], paths["zips"])
    except Exception as e:  # the pipeline moved on; the comparison is optional
        return {"error": f"{type(e).__name__}: {e}"}
    per = {k: dict(KEY_ZERO) for k, _, _ in CLASSES}
    total, examples = dict(KEY_ZERO), []
    for it in p.items:
        t = truth.get(ref(it))
        if not t:
            continue
        o = bump_key(per[t["class"]], it.rules.decision, it.rules.donor_id, t["true_constituent_id"])
        bump_key(total, it.rules.decision, it.rules.donor_id, t["true_constituent_id"])
        if o in ("match_wrong", "new_wrong"):
            examples.append({"scan_id": ref(it), "class": t["class"], "variant": t["variant"], "payer_printed": it.check.payer_raw,
                             "truth": t["true_constituent_id"], "on_file_as": World_names.get(t["true_constituent_id"], ""),
                             "rules": it.rules.decision, "rules_donor": it.rules.donor_id, "what": o})
    return {"label": "The first name parser (10:15 on Dec 12), same matcher", "totals": total,
            "classes": [{"key": k, "rules": per[k]} for k, _, _ in CLASSES], "rules_errors": examples}


# ---------- scoring ----------

def ref(it) -> str:
    """The ID this script gave the check. (The airlock may swap an unfamiliar scanner ID for a row reference.)"""
    return getattr(it.check, "scan_raw", "") or it.check.scan_id


def key_outcome(decision: str, donor_id: str | None, truth: str) -> str:
    if decision == "MATCH":
        return "match_right" if donor_id == truth else "match_wrong"
    if decision == "NEW":
        return "new_right" if truth == "NEW" else "new_wrong"
    return "review"


def tier_outcome(tier: str, donor_id: str | None, truth: str) -> list[str]:
    if tier == "AUTO":
        return ["auto_right" if donor_id == truth else "auto_wrong"]
    if tier == "CONFIRM":
        return ["confirm_right" if donor_id == truth else "confirm_wrong"]
    if tier == "NEW":
        return ["new_right" if truth == "NEW" else "new_wrong"]
    hint_ok = donor_id == truth if truth != "NEW" else donor_id is None
    return ["person"] + (["person_hint_right"] if hint_ok else [])


KEY_ZERO = {"match_right": 0, "match_wrong": 0, "review": 0, "new": 0, "new_right": 0, "new_wrong": 0, "review_hint_right": 0}
TIER_ZERO = {"auto_right": 0, "auto_wrong": 0, "confirm_right": 0, "confirm_wrong": 0, "person": 0, "person_hint_right": 0,
             "new_right": 0, "new_wrong": 0, "blocked": 0, "no_answer": 0}


def bump_key(box: dict, decision: str, donor_id: str | None, truth: str) -> str:
    o = key_outcome(decision, donor_id, truth)
    box[o] += 1
    if o.startswith("new"):
        box["new"] += 1
    if o == "review" and donor_id is not None and donor_id == truth:
        box["review_hint_right"] += 1
    return o


def ask_claude(items: list, effort: str, workers: int, offline: bool, label: str) -> dict[str, tuple]:
    from airlock.claude_key import ClaudeKey
    key = ClaudeKey(ROOT / ".cache" / "claude-stress", effort=effort, offline=offline)
    todo = [it for it in items if not it.leak_hits]
    done, lock = [0], threading.Lock()

    def work(it):
        try:
            out = key.decide(it.evidence)
        except Exception as e:  # fail closed: a person decides this one
            out = (None, {"source": "unavailable", "error": f"{type(e).__name__}: {e}"})
        with lock:
            done[0] += 1
            print(f"\r  Claude, {label}: {done[0]}/{len(todo)}", end="", flush=True)
        return it.check.scan_id, out

    answers: dict[str, tuple] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for scan_id, out in ex.map(work, todo):
            answers[scan_id] = out
    print()
    return answers


def usage(answer_sets: list[dict[str, tuple]]) -> dict:
    u = {"calls": 0, "from_cache": 0, "unavailable": 0, "input_tokens": 0, "output_tokens": 0,
         "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    for answers in answer_sets:
        for decision, meta in answers.values():
            if decision is None:
                u["unavailable"] += 1
                continue
            u["calls"] += 1
            u["from_cache"] += meta.get("source") == "cache"
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                u[k] += meta.get(k, 0) or 0
    billed_in = u["input_tokens"] + u["cache_read_input_tokens"] * 0.05 + u["cache_creation_input_tokens"] * 1.25
    u["cost_usd"] = round(billed_in * PRICE_IN / 1e6 + u["output_tokens"] * PRICE_OUT / 1e6, 2)
    u["cost_per_check_usd"] = round(u["cost_usd"] / u["calls"], 4) if u["calls"] else None
    return u


def run_match(paths: dict, claude: bool, args) -> tuple[dict, list[dict], dict | None]:
    from airlock.decide import combine
    from airlock.pipeline import prepare

    truth = {r["scan_id"]: r for r in read(paths["match_truth"])}
    p = prepare(paths["match_checks"], paths["donors"], paths["gifts"], paths["zips"])
    items = [it for it in p.items if ref(it) in truth]
    assert len(items) == len(truth), f"{len(items)} of {len(truth)} stress checks came back from prepare()"
    if args.limit:
        seen: dict[str, int] = defaultdict(int)
        keep = []
        for it in items:
            c = truth[ref(it)]["class"]
            if seen[c] < max(1, args.limit // len(CLASSES)):
                keep.append(it)
                seen[c] += 1
        items = keep[: args.limit]
    answers = ask_claude(items, args.effort, args.workers, args.offline, "matching") if claude else None

    per = {k: {"rules": dict(KEY_ZERO), "claude": dict(KEY_ZERO), "two_key": dict(TIER_ZERO), "n": 0,
               "variants": defaultdict(lambda: {"n": 0, "rules": dict(KEY_ZERO), "two_key": dict(TIER_ZERO)})} for k, _, _ in CLASSES}
    rows, wrong = [], []
    for it in items:
        t = truth[ref(it)]
        cls, true_id = t["class"], t["true_constituent_id"]
        box = per[cls]
        var = box["variants"][t["variant"] or "all"]
        box["n"] += 1
        var["n"] += 1
        r_out = bump_key(box["rules"], it.rules.decision, it.rules.donor_id, true_id)
        bump_key(var["rules"], it.rules.decision, it.rules.donor_id, true_id)
        row = {"scan_id": ref(it), "class": cls, "variant": t["variant"], "payer": it.check.payer_raw, "truth": true_id,
               "rules": it.rules.decision, "rules_donor": it.rules.donor_id or "", "rules_outcome": r_out,
               "candidates": " ".join(c.donor_id for c in it.cands), "blocked": bool(it.leak_hits),
               "claude": "", "claude_donor": "", "tier": "", "final_donor": ""}
        if r_out in ("match_wrong", "new_wrong"):
            wrong.append({"scan_id": ref(it), "class": cls, "variant": t["variant"], "payer_printed": it.check.payer_raw,
                          "truth": true_id, "on_file_as": (World_names.get(true_id, "")), "rules": it.rules.decision,
                          "rules_donor": it.rules.donor_id, "rules_reason": it.rules.reason, "what": r_out})
        if claude:
            decision, meta = answers.get(it.check.scan_id, (None, {"source": "not_sent" if it.leak_hits else "unavailable"}))
            f = combine(it.check, it.cands, it.rules, decision, meta, True, it.leak_hits)
            for o in tier_outcome(f.tier, f.donor_id, true_id):
                box["two_key"][o] += 1
                var["two_key"][o] += 1
            if it.leak_hits:
                box["two_key"]["blocked"] += 1
            elif decision is None:
                box["two_key"]["no_answer"] += 1
            else:
                bump_key(box["claude"], decision.decision, decision.donor_id, true_id)
                row.update({"claude": decision.decision, "claude_donor": decision.donor_id or ""})
            row.update({"tier": f.tier, "final_donor": f.donor_id or ""})
        rows.append(row)

    classes, tot_r, tot_c, tot_t = [], dict(KEY_ZERO), dict(KEY_ZERO), dict(TIER_ZERO)
    for key, label, kind in CLASSES:
        box = per[key]
        if not box["n"]:
            continue
        for k in KEY_ZERO:
            tot_r[k] += box["rules"][k]
            tot_c[k] += box["claude"][k]
        for k in TIER_ZERO:
            tot_t[k] += box["two_key"][k]
        classes.append({"key": key, "label": label, "n": box["n"], "truth": kind, "rules": box["rules"],
                        "claude": box["claude"] if claude else None, "two_key": box["two_key"] if claude else None,
                        "variants": [{"variant": v, "n": d["n"], "rules": d["rules"], "two_key": d["two_key"] if claude else None}
                                     for v, d in box["variants"].items()]})
    match = {"n": len(items), "blocked_by_leak_guard": sum(1 for it in items if it.leak_hits), "classes": classes,
             "totals": {"rules": tot_r, "claude": tot_c if claude else None, "two_key": tot_t if claude else None},
             "rules_errors": wrong}
    return match, rows, answers


World_names: dict[str, str] = {}


def run_notes(paths: dict, claude: bool, args) -> tuple[dict, dict | None]:
    from airlock.decide import combine, fund_for, rule_actions
    from airlock.pipeline import prepare, read_on_paper

    truth = {r["scan_id"]: r for r in read(paths["notes_truth"])}
    p = prepare(paths["notes_checks"], paths["donors"], paths["gifts"], paths["zips"])
    items = [it for it in p.items if ref(it) in truth]
    assert len(items) == len(truth), f"{len(items)} of {len(truth)} note checks came back from prepare()"
    items = items[: args.limit or None]
    answers = ask_claude(items, args.effort, args.workers, args.offline, "notes") if claude else None

    def blank() -> dict:
        return {"exact": 0, "fund_right": 0, "per_action": {a: {"tp": 0, "fp": 0, "fn": 0} for a in ACTIONS},
                "by_kind": defaultdict(lambda: {"n": 0, "exact": 0, "fund_right": 0})}

    def grade(box: dict, kind: str, pred: set[str], fund: str, req: set[str], opt: set[str], true_fund: str) -> bool:
        exact = req <= pred <= (req | opt)
        box["exact"] += exact
        box["fund_right"] += fund == true_fund
        k = box["by_kind"][kind]
        k["n"] += 1
        k["exact"] += exact
        k["fund_right"] += fund == true_fund
        for a in ACTIONS:
            if a in opt:
                continue
            if a in req:
                box["per_action"][a]["tp" if a in pred else "fn"] += 1
            elif a in pred:
                box["per_action"][a]["fp"] += 1
        return exact

    rules_box, claude_box, final_box, out_items = blank(), blank(), blank(), []
    blocked = answered = auto = 0
    for it in items:
        t = truth[ref(it)]
        req = set(filter(None, t["true_actions"].split("|")))
        opt = set(filter(None, t["optional_actions"].split("|")))
        text = " ".join(filter(None, [it.check.memo_raw, it.check.note_raw]))
        r_pred = {a["type"] for a in rule_actions(text)} & set(ACTIONS)
        r_fund = fund_for(text)
        r_exact = grade(rules_box, t["kind"], r_pred, r_fund, req, opt, t["true_fund"])
        sent = None if it.leak_hits else (getattr(it.evidence, "memo_redacted", None) or getattr(it.evidence, "slip_note_redacted", None))
        row = {"scan_id": ref(it), "where": t["where"], "kind": t["kind"], "note": t["note"], "truth": sorted(req),
               "optional": sorted(opt), "fund_truth": t["true_fund"], "rules": sorted(r_pred), "rules_fund": r_fund,
               "rules_exact": bool(r_exact), "rules_fund_right": r_fund == t["true_fund"], "blocked": bool(it.leak_hits),
               "sent_to_claude": sent, "claude": None, "claude_fund": None, "claude_exact": None, "claude_fund_right": None}
        blocked += bool(it.leak_hits)
        if claude:
            decision, meta = answers.get(it.check.scan_id, (None, {"source": "not_sent" if it.leak_hits else "unavailable"}))
            f = combine(it.check, it.cands, it.rules, decision, meta, True, it.leak_hits)
            answered += decision is not None
            auto += f.tier == "AUTO"
            # What the coordinator gets: Claude's reading when it answered, the keyword rules when it did not.
            c_pred = {a["type"] for a in f.actions} & set(ACTIONS)
            grade(final_box, t["kind"], c_pred, f.fund, req, opt, t["true_fund"])
            if decision is not None:
                c_exact = grade(claude_box, t["kind"], c_pred, f.fund, req, opt, t["true_fund"])
                row.update({"claude": sorted(c_pred), "claude_fund": f.fund, "claude_exact": bool(c_exact),
                            "claude_fund_right": f.fund == t["true_fund"],
                            "read_on_paper": read_on_paper(it.evidence, f.actions)})
        out_items.append(row)

    def pick_examples() -> list[dict]:
        if claude:
            first = [r for r in out_items if not r["rules_exact"] and r["claude_exact"]]
            second = [r for r in out_items if r["claude_exact"] is False]
        else:
            first, second = [r for r in out_items if not r["rules_exact"]], []
        seen, out = set(), []
        for r in first + second:
            if r["kind"] not in seen or len(out) < 6:
                out.append({k: r[k] for k in ("note", "kind", "truth", "optional", "fund_truth", "rules", "rules_fund",
                                              "sent_to_claude", "claude", "claude_fund", "blocked")})
                seen.add(r["kind"])
            if len(out) == 14:
                break
        return out

    def finish(box: dict) -> dict:
        box["by_kind"] = dict(box["by_kind"])
        for a, c in box["per_action"].items():
            c["precision"] = round(c["tp"] / (c["tp"] + c["fp"]), 3) if c["tp"] + c["fp"] else None
            c["recall"] = round(c["tp"] / (c["tp"] + c["fn"]), 3) if c["tp"] + c["fn"] else None
        return box

    wrong = [r for r in out_items if r["claude_exact"] is False]
    paper = {"marked": sum(1 for r in out_items if r.get("read_on_paper")), "claude_wrong": len(wrong),
             "claude_wrong_marked": sum(1 for r in wrong if r.get("read_on_paper"))} if claude else None
    notes = {"n": len(items), "blocked": blocked, "read_on_paper": paper, "rules": finish(rules_box),
             "claude": ({**finish(claude_box), "answered": answered, "matched_hands_free": auto,
                         "all_notes_with_fallback": finish(final_box)} if claude else None),
             "examples": pick_examples(), "items": out_items}
    return notes, answers


# ---------- printing ----------

def print_match(match: dict, claude: bool) -> None:
    print(f"\nPART A: matching stress set, {match['n']} checks (truth known by construction)")
    print(f"  {'class':<58}{'n':>4} | rules: right wrong review  new |" + ("  two keys: auto✓ auto✗ conf✓ conf✗ person new✓ new✗" if claude else ""))
    for c in match["classes"]:
        r = c["rules"]
        line = f"  {c['label'][:57]:<58}{c['n']:>4} | {r['match_right']:>12} {r['match_wrong']:>5} {r['review']:>6} {r['new']:>4} |"
        if claude:
            t = c["two_key"]
            line += f"{t['auto_right']:>16} {t['auto_wrong']:>5} {t['confirm_right']:>5} {t['confirm_wrong']:>5} {t['person']:>6} {t['new_right']:>4} {t['new_wrong']:>4}"
        print(line)
    r = match["totals"]["rules"]
    print(f"  Rules key alone: MATCH {r['match_right']} right / {r['match_wrong']} wrong | REVIEW {r['review']} "
          f"({r['review_hint_right']} with the right suggestion) | NEW {r['new_right']} right / {r['new_wrong']} existing donors called new")
    if claude:
        c, t = match["totals"]["claude"], match["totals"]["two_key"]
        print(f"  Claude alone:    MATCH {c['match_right']} right / {c['match_wrong']} wrong | REVIEW {c['review']} | NEW {c['new_right']} right / {c['new_wrong']} wrong")
        print(f"  Two keys:        AUTO {t['auto_right']} right / {t['auto_wrong']} wrong | CONFIRM {t['confirm_right']} right / {t['confirm_wrong']} wrong | "
              f"PERSON {t['person']} ({t['person_hint_right']} with the right suggestion) | NEW {t['new_right']} right / {t['new_wrong']} wrong | "
              f"blocked {t['blocked']} | no answer {t['no_answer']}")
    if match["rules_errors"]:
        print("  Rules-key errors by class:")
        by: dict[tuple, list] = defaultdict(list)
        for e in match["rules_errors"]:
            by[(e["class"], e["variant"], e["what"])].append(e)
        for (cls, var, what), es in by.items():
            e = es[0]
            print(f"    {cls} / {var or '-'}: {len(es)} x {what}. e.g. {e['scan_id']} printed '{e['payer_printed']}', truth {e['truth']}"
                  f"{' (' + e['on_file_as'] + ')' if e['on_file_as'] else ''}, rules said {e['rules']} {e['rules_donor'] or ''}")


def print_first_parser(match: dict) -> None:
    fp = match.get("first_parser")
    if not fp:
        return
    if fp.get("error"):
        print(f"  (first-parser comparison skipped: {fp['error']})")
        return
    r, now = fp["totals"], match["totals"]["rules"]
    print(f"  Same checks with the first name parser: MATCH {r['match_right']} right / {r['match_wrong']} wrong | REVIEW {r['review']} | "
          f"NEW {r['new_right']} right / {r['new_wrong']} existing donors called new   (now: {now['match_wrong']} wrong, {now['new_wrong']} called new)")
    by: dict[tuple, list] = defaultdict(list)
    for e in fp["rules_errors"]:
        by[(e["class"], e["variant"] if e["class"] != "accents" else "", e["what"])].append(e)
    for (cls, var, what), es in by.items():
        e = es[0]
        print(f"    first parser, {cls}{' / ' + var if var else ''}: {len(es)} x {what}. e.g. '{e['payer_printed']}' (on file as {e['on_file_as']}) -> {e['rules']} {e['rules_donor'] or ''}")


def print_notes(notes: dict, claude: bool) -> None:
    n = notes["n"]
    print(f"\nPART B: handwritten notes, {n} notes ({notes['blocked']} held back by the leak guard)")

    def line(name: str, box: dict, of: int) -> None:
        print(f"  {name:<28} all follow-ups right {box['exact']}/{of} | fund right {box['fund_right']}/{of}")
        for a, c in box["per_action"].items():
            print(f"      {a:<26} found {c['tp']}/{c['tp'] + c['fn']}, false alarms {c['fp']}")
    line("Keyword rules, raw text:", notes["rules"], n)
    if claude:
        c = notes["claude"]
        line("Claude, through the airlock:", c, c["answered"])
        if c["answered"] < n:
            f = c["all_notes_with_fallback"]
            print(f"  Claude answered {c['answered']}/{n}. Counting the keyword rules for the rest: all follow-ups right {f['exact']}/{n}, fund right {f['fund_right']}/{n}")
    kinds = sorted(notes["rules"]["by_kind"])
    print("  By kind of note (all follow-ups right): " + ", ".join(
        f"{k} {notes['rules']['by_kind'][k]['exact']}/{notes['rules']['by_kind'][k]['n']}"
        + (f"→{notes['claude']['by_kind'].get(k, {}).get('exact', 0)}" if claude else "") for k in kinds))


def main() -> None:
    ap = argparse.ArgumentParser(description="Stress eval for Airlock (invented data; truth by construction).")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--claude", action="store_true", help="also ask Claude through the airlock (API, or the replay cache)")
    ap.add_argument("--offline", action="store_true", help="with --claude: cached answers only, no network")
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="smoke test: only this many checks per part")
    ap.add_argument("--only", choices=["match", "notes"], help="run one part")
    ap.add_argument("--no-baseline", action="store_true", help="skip the comparison with the first name parser")
    args = ap.parse_args()

    paths = generate(args.seed)
    World_names.update({r["constituent_id"]: r["display_name"] for r in read(paths["donors"])})
    out: dict = {"generated": datetime.now().isoformat(timespec="seconds"), "seed": args.seed, "claude_ran": bool(args.claude),
                 "limit": args.limit or None, "inputs": {k: str(v.relative_to(ROOT)) for k, v in paths.items()}}
    answer_sets = []
    if args.only != "notes":
        match, rows, answers = run_match(paths, args.claude, args)
        if not args.no_baseline and not args.limit:
            match["first_parser"] = first_parser_baseline(paths)
        out["match"] = match
        print_match(match, args.claude)
        print_first_parser(match)
        OUT.mkdir(exist_ok=True)
        write(OUT / "stress_eval_rows.csv", rows, list(rows[0]))
        if answers:
            answer_sets.append(answers)
    if args.only != "match":
        notes, answers = run_notes(paths, args.claude, args)
        out["notes"] = notes
        print_notes(notes, args.claude)
        if answers:
            answer_sets.append(answers)
    if args.claude:
        out["claude_usage"] = usage(answer_sets)
        u = out["claude_usage"]
        print(f"\nClaude usage: {u['calls']} answers ({u['from_cache']} from the replay cache, {u['unavailable']} unavailable), "
              f"{u['input_tokens']:,} in / {u['output_tokens']:,} out tokens, ${u['cost_usd']:.2f}")
    OUT.mkdir(exist_ok=True)
    (OUT / "stress_eval.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"\nWrote out/stress_eval.json and data/stress/ (seed {args.seed}).")


if __name__ == "__main__":
    main()
