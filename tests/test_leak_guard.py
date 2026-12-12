"""The airlock's promise, as tests: no name, address, ZIP, check number or other free text reaches Claude.

Every name and address planted here is invented. The bigger adversarial run is scripts/leak_eval.py.
"""

import csv
import typing

import pytest

from airlock import evidence as E
from airlock.evidence import CandidateEvidence, CheckEvidence, LeakGuard, build_evidence, filter_text, name_tokens
from airlock.load import DEFAULTS, load_checks, read_csv
from airlock.match import DonorIndex, find_candidates
from airlock.pipeline import prepare
from airlock.wordlist import SAFE_WORDS

# Common English words that are also first names, surnames, streets or towns. None may be on the word list.
NAME_WORDS = """will may mark bill hope grace faith joy rose art pat sue don rob frank grant chase june april august
summer autumn dawn eve jack john mary james young long brown green white black gray king baker cook hill lake park
forest oak pine main wells banks bell ford rich bishop page mason carter cooper hunter parker taylor miller smith
jones lee kim ray jay lane drew glen dale penny daisy lily violet ivy holly angel jesus christian noel carol merry
love little small cash son weeks day best good price rice wood woods stone rivers brooks field fields spring
winter north west east south bush berry cherry olive ruby pearl amber crystal jewel star sky dean earl duke
prince major judge sage reed heath cliff ridge glenn robin jean gene skip buddy sonny gay lacy ward""".split()


@pytest.fixture(scope="module")
def world():
    idx = DonorIndex.build(DEFAULTS["donors"], DEFAULTS["gifts"])
    checks = load_checks(DEFAULTS["checks"])
    service = {r["zip"] for r in read_csv(DEFAULTS["zips"])}
    appeals = {r["appeal_code"] for r in read_csv(DEFAULTS["appeals"])}
    forbidden = name_tokens(idx, checks)
    zips = {d.zip for d in idx.by_id.values()} | {c.payer_zip for c in checks} | service
    return idx, checks, service, forbidden, LeakGuard(forbidden, zips, donor_ids=set(idx.by_id), appeals=appeals), appeals


def test_every_sample_payload_is_clean(world):
    idx, checks, service, forbidden, guard, appeals = world
    assert len(checks) == 120
    for c in checks:
        ev = build_evidence(c, find_candidates(c, idx), idx, service, forbidden, appeals)
        assert guard.scan(ev, c) == [], c.scan_id
        blob = ev.model_dump_json().lower()
        for tok in c.payer_raw.lower().replace("&", " ").split():
            if len(tok) >= 3 and tok not in ("family", "trust", "and"):
                assert tok not in blob, (c.scan_id, tok)
        assert c.payer_zip not in blob
        assert f'"{c.check_number}"' not in blob


def test_sample_notes_survive_the_word_list(world):
    """The filter must not cost the sample anything: every word of every sample memo and note is on the list."""
    _, checks, _, forbidden, _, _ = world
    for c in checks:
        for raw in (c.memo_raw, c.note_raw):
            assert (filter_text(raw, forbidden) or "") == raw, raw


def test_schema_has_no_identifying_fields():
    banned = ("name", "address", "zip", "check_number", "phone", "email", "account", "routing")
    fields = set(CheckEvidence.model_fields) | {f"cand.{f}" for f in CandidateEvidence.model_fields}
    for f in fields:
        low = f.lower()
        # allowed: derived yes/no or match-quality fields
        if low in ("payer_zip_in_service_area", "cand.zip_match", "cand.surname_match", "cand.first_name_match"):
            continue
        assert not any(b in low for b in banned), f


def test_every_field_has_a_kind_and_no_string_is_free():
    """A field added to the schema without a kind fails here, before it can carry anything."""
    assert set(CheckEvidence.model_fields) == set(E.FIELD_KINDS)
    assert set(CandidateEvidence.model_fields) == set(E.CANDIDATE_FIELD_KINDS)
    for model, kinds in ((CheckEvidence, E.FIELD_KINDS), (CandidateEvidence, E.CANDIDATE_FIELD_KINDS)):
        for name, field in model.model_fields.items():
            if str in typing.get_args(field.annotation) or field.annotation is str:  # a plain string, not a fixed label
                assert kinds[name] in ("id", "code", "date", "ref", "text"), name


def test_a_field_without_a_kind_blocks_every_payload(world, monkeypatch):
    idx, checks, service, forbidden, guard, appeals = world
    ev = build_evidence(checks[0], find_candidates(checks[0], idx), idx, service, forbidden, appeals)
    monkeypatch.delitem(E.FIELD_KINDS, "payer_kind")
    assert any(h.startswith("field_without_a_kind") for h in guard.scan(ev, checks[0]))


def test_word_list_holds_no_names(world):
    _, _, _, forbidden, _, _ = world
    assert not SAFE_WORDS & forbidden, sorted(SAFE_WORDS & forbidden)
    assert not SAFE_WORDS & set(NAME_WORDS), sorted(SAFE_WORDS & set(NAME_WORDS))
    assert all(w == w.lower() and w.isascii() for w in SAFE_WORDS)


@pytest.mark.parametrize("note, secrets", [
    ("In memory of Jesse Cypressgrove's mother", ["Jesse", "Cypressgrove"]),      # the payer's own surname, possessive
    ("We moved: 123 Oak Hollow Ct, Conroe TX 77301", ["123", "Oak", "Hollow", "Conroe", "77301"]),
    ("In honor of Ethel Mayweather", ["Ethel", "Mayweather"]),                    # a name in no file
    ("Gift from Li Wu and Bo Ng", ["Li", "Wu", "Bo", "Ng"]),                      # two-letter names
    ("for José García and Seán O’Brien", ["Jos", "Garc", "Brien", "Se"]),         # accents, curly apostrophe
    ("call 555-0142 or (936) 555-0100", ["555", "0142", "936"]),
    ("write me at ethel dot m at gmail", ["ethel", "gmail"]),
    ("acct ending 4417, ck 4461", ["4417", "4461"]),
    ("S​m​ith family, SMITHJOHN, Sm1th", ["mith", "SMITHJOHN", "Sm"]),  # zero-width, glued, leetspeak
    ("matching gift from Exxon, see Dr. Patel", ["Exxon", "Patel"]),
])
def test_filter_keeps_only_listed_words(world, note, secrets):
    _, _, _, forbidden, _, _ = world
    out = filter_text(note, forbidden) or ""
    for s in secrets:
        assert s.lower() not in out.lower(), (s, out)
    assert not any(ch.isdigit() for ch in out), out
    assert E.text_problems(out, forbidden) == [], out


def test_filter_keeps_the_request(world):
    _, _, _, forbidden, _, _ = world
    assert filter_text("Please stop the mailings, email is fine", forbidden) == "Please stop the mailings, email is fine"
    out = filter_text("We moved! New address: 45 Pine Hollow Ct, Conroe", forbidden)
    assert out.startswith("We moved! New address: [NUMBER] [WORD] [WORD] [WORD], [WORD]")


def test_guard_catches_a_leak_that_skips_the_filter(world):
    idx, checks, service, forbidden, guard, appeals = world
    c = checks[0]
    ev = build_evidence(c, find_candidates(c, idx), idx, service, forbidden, appeals)
    leaked = ev.model_copy(update={"memo_redacted": f"from {c.payer_raw} {c.payer_zip} check {c.check_number}"})
    hits = guard.scan(leaked, c)
    assert "text_has_a_name:memo_redacted" in hits
    assert "text_has_digits:memo_redacted" in hits
    assert guard.scan(ev.model_copy(update={"slip_note_redacted": "moved to Oak Hollow"}), c) == ["text_has_a_word_off_the_list:slip_note_redacted"]


def test_guard_blocks_values_that_are_not_their_kind(world):
    idx, checks, service, forbidden, guard, appeals = world
    c = checks[0]
    ev = build_evidence(c, find_candidates(c, idx), idx, service, forbidden, appeals)
    for update, expected in [
        ({"slip_donor_id": "C000000"}, "id_not_in_the_donor_file:slip_donor_id"),
        ({"slip_donor_id": "Mayweather"}, "id_not_in_the_donor_file:slip_donor_id"),
        ({"slip_appeal_code": "per Ethel"}, "code_not_in_the_appeals_file:slip_appeal_code"),
        ({"check_date": "see Mayweather"}, "not_a_date:check_date"),
        ({"scan_ref": "mayweather_check_0042"}, "reference_not_plain:scan_ref"),
        ({"payer_kind": "Mayweather"}, "label_off_the_list:payer_kind"),
    ]:
        assert expected in guard.scan(ev.model_copy(update=update), c), update


def _run_with(tmp_path, *, donors_extra=(), check_overrides=None):
    """The sample files with invented rows added or changed, run through the whole local pipeline."""
    donors = list(csv.DictReader(open(DEFAULTS["donors"], newline="", encoding="utf-8-sig")))
    checks = list(csv.DictReader(open(DEFAULTS["checks"], newline="", encoding="utf-8-sig")))
    for i, name in enumerate(donors_extra):
        donors.append({**donors[0], "constituent_id": f"C9{i:05d}", "display_name": name})
    for row, changes in (check_overrides or {}).items():
        checks[row].update(changes)
    for name, rows in (("donors.csv", donors), ("checks.csv", checks)):
        with open(tmp_path / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return prepare(tmp_path / "checks.csv", tmp_path / "donors.csv", DEFAULTS["gifts"], DEFAULTS["zips"], DEFAULTS["appeals"])


def test_donors_named_like_ordinary_words_do_not_block_the_run(tmp_path):
    """The first airlock blocked all 120 checks when one donor was named Null or True (the words are in every payload)."""
    p = _run_with(tmp_path, donors_extra=["Avery Null", "Blake True", "Casey Holiday", "Devon Gift", "Emery Close", "Finn Do"])
    assert sum(1 for it in p.items if it.leak_hits) == 0
    memos = {it.evidence.memo_redacted for it in p.items}
    assert "[NAME]" in memos and "holiday" not in memos  # the word "holiday" is now a name in this run, so it is replaced


def test_hostile_columns_do_not_cross(tmp_path):
    p = _run_with(tmp_path, check_overrides={
        0: {"scan_id": "mayweather_ethel_0042", "deposit_batch": "Mayweather estate", "check_date": "see Mayweather",
            "reply_slip_appeal_code": "per Ethel Mayweather", "reply_slip_id_printed": "MAYWEATHER 4417",
            "reply_slip_barcode": "*Mayweather|ETHEL*"},
    })
    it = p.items[0]
    blob = it.evidence.model_dump_json().lower()
    assert "mayweather" not in blob and "ethel" not in blob and "4417" not in blob
    assert it.evidence.scan_ref == "ROW-0001" and it.check.scan_raw == "mayweather_ethel_0042"
    assert it.evidence.slip_id_not_on_file is True and it.evidence.slip_donor_id is None
    assert it.evidence.check_date is None and it.evidence.slip_appeal_code is None
    assert it.leak_hits == []


def test_accented_names_match_the_ascii_a_bank_prints(tmp_path):
    p = _run_with(tmp_path, donors_extra=["José García", "Seán O’Brien", "Ana Smith-Jones"], check_overrides={
        0: {"payer_name_printed": "JOSE GARCIA", "reply_slip_id_printed": "", "reply_slip_barcode": ""},
        1: {"payer_name_printed": "OBRIEN, SEAN", "reply_slip_id_printed": "", "reply_slip_barcode": ""},
        2: {"payer_name_printed": "MR & MRS ANA SMITH JONES", "reply_slip_id_printed": "", "reply_slip_barcode": ""},
    })
    for row, donor in ((0, "C900000"), (1, "C900001"), (2, "C900002")):
        c = next(c for c in p.items[row].cands if c.donor_id == donor)
        assert c.surname_match == "exact" and c.given_name_match == "exact", (row, c)
    assert all("garc" not in it.evidence.model_dump_json().lower() for it in p.items)


# --- Rules added after the red-team run (D19) ---------------------------------------------------------------------

@pytest.mark.parametrize("note, gone, sent", [
    ("In memory of Blessing", ["Blessing"], "In memory of [NAME]"),                      # a list word used as a name
    ("In memory of Mr. Do", ["Do"], None),
    ("IN MEMORY OF BLESSING", ["BLESSING"], "IN MEMORY OF [NAME]"),                      # all capitals: no case to go by
    ("From Gift and Happy", ["Gift", "Happy"], "From [NAME] and [NAME]"),
    ("Thank you - Honor Close", ["Honor", "Close"], "Thank you - [NAME] [NAME]"),         # a signature
    ("New address: 1200 Memorial Drive", ["Memorial", "Drive", "1200"], None),             # a street made of list words
    ("we moved to Veterans Memorial Drive", ["Veterans", "Memorial", "Drive"], None),
    ("corner of High School Drive and Mission Way", ["School", "Mission", "Way"], None),
    ("my employer First Community Bank matches gifts", ["First", "Community", "Bank"], None),
    ("zip seven seven three eight one", ["seven", "three", "eight"], None),               # numbers spelled out
])
def test_words_where_a_name_or_address_goes_are_withheld(note, gone, sent):
    out = filter_text(note, set()) or ""
    for word in gone:
        assert word not in out.split() and word not in out.replace(",", " ").split(), (word, out)
    if sent:
        assert out == sent
    assert filter_text(out, set()) == out          # a second pass changes nothing
    assert E.text_problems(out, set()) == []


@pytest.mark.parametrize("note", [
    "In memory of my husband", "In honor of Mom and Dad", "Please use for the Backpack Program",
    "Holiday Food Drive", "Please update my address. Email receipts only", "Thank you for the Backpack Program",
    "Happy Holidays from our family", "Monthly? how do I sign up", "one more gift: thank you",
])
def test_ordinary_notes_are_not_touched_by_those_rules(note):
    assert filter_text(note, set()) == note


def test_an_organization_donor_is_watched_as_a_phrase():
    names = E._org_phrases("First Community Church") | {"avery"}
    assert "first community church" in names and "community church" in names
    assert filter_text("gift for First Community Church today", names) == "gift for [NAME] [NAME] [NAME] today"
    assert filter_text("our first gift to the community", names) == "our first gift to the community"
    assert "text_has_a_name" in E.text_problems("gift for First Community Church", names) or \
        "text_has_a_word_where_a_name_goes" in E.text_problems("gift for First Community Church", names)


def test_a_person_named_church_is_watched(tmp_path):
    donors = tmp_path / "donors.csv"
    rows = list(csv.DictReader(open(DEFAULTS["donors"], newline="")))
    rows[0]["display_name"] = "Avery Church"
    with open(donors, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    forbidden = name_tokens(DonorIndex.build(donors, DEFAULTS["gifts"]), [])
    assert "church" in forbidden
    assert filter_text("the Church family", forbidden) == "the [NAME] family"


def test_numbers_in_the_wrong_column_are_held_back(world):
    idx, checks, service, forbidden, guard, appeals = world
    c = checks[0]
    ev = build_evidence(c, find_candidates(c, idx), idx, service, forbidden, appeals)
    as_check_number = ev.model_copy(update={"amount_numeric": float(c.check_number)})
    assert any(h.startswith("number_is_the_check_number_or_a_zip") for h in guard.scan(as_check_number, c))
    as_zip = ev.model_copy(update={"amount_written": float(c.payer_zip)})
    assert any(h.startswith("number_is_the_check_number_or_a_zip") for h in guard.scan(as_zip, c))
    assert "not_a_number:amount_numeric" in guard.scan(ev.model_copy(update={"amount_numeric": 5550142.0}), c)
    assert any(h.startswith("reference_") for h in guard.scan(ev.model_copy(update={"scan_ref": f"CHK-{c.check_number}"}), c))
    assert any(h.startswith("reference_") for h in guard.scan(ev.model_copy(update={"scan_ref": "DOC-000123456"}), c))


def test_an_id_or_code_unlike_the_rest_of_the_file_is_held_back(world):
    idx, checks, service, forbidden, _, appeals = world
    zips = {d.zip for d in idx.by_id.values()}
    guard = LeakGuard(forbidden, zips, donor_ids=set(idx.by_id) | {"77355", "9365550142"}, appeals=appeals | {"MEM-HACKBERRY", "In memory of Ethel"})
    c = next(c for c in checks if c.slip_id in idx.by_id)
    ev = build_evidence(c, find_candidates(c, idx), idx, service, forbidden, appeals)
    assert guard.scan(ev, c) == []
    assert "id_unlike_the_rest_of_the_file:slip_donor_id" in guard.scan(ev.model_copy(update={"slip_donor_id": "77355"}), c)
    assert "id_unlike_the_rest_of_the_file:slip_donor_id" in guard.scan(ev.model_copy(update={"slip_donor_id": "9365550142"}), c)
    for code in ("MEM-HACKBERRY", "In memory of Ethel"):
        assert "code_not_in_the_appeals_file:slip_appeal_code" in guard.scan(ev.model_copy(update={"slip_appeal_code": code}), c)
    assert all(E.code_ok(code, appeals, forbidden) for code in appeals)   # every sample code still crosses
