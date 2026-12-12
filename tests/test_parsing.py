from decimal import Decimal

from airlock.normalize import parse_amount, parse_barcode, parse_donor_name, parse_payer


def test_amounts_numbers_and_words():
    assert parse_amount("65.00") == Decimal("65.00")
    assert parse_amount("$1,250.00") == Decimal("1250.00")
    assert parse_amount("Sixty-five and 00/100") == Decimal("65.00")
    assert parse_amount("One hundred ten dollars") == Decimal("110.00")
    assert parse_amount("Two thousand five hundred and 50/100") == Decimal("2500.50")
    assert parse_amount("") is None
    assert parse_amount("illegible") is None


def test_barcode():
    assert parse_barcode("*C104775|26HOL-DM*") == ("C104775", "26HOL-DM")
    assert parse_barcode("") == ("", "")


def test_payer_kinds():
    p = parse_payer("LANE R BLUEBONNET")
    assert p.kind == "individual" and p.people[0].first == "LANE" and p.people[0].middle == "R" and p.surnames == ("BLUEBONNET",)
    assert parse_payer("N. DEWBERRY").kind == "initial_only"
    j = parse_payer("KAI MISTFLOWER & REMY MISTFLOWER")
    assert j.kind == "joint" and [x.first for x in j.people] == ["KAI", "REMY"] and j.surnames == ("MISTFLOWER",)
    shared = parse_payer("JOHN & MARY SMITH")
    assert [x.last for x in shared.people] == ["SMITH", "SMITH"]
    t = parse_payer("HORSEMINT FAMILY TRUST")
    assert t.kind == "trust_or_org" and t.surnames == ("HORSEMINT",) and t.people == ()


def test_donor_names():
    h = parse_donor_name("Hayden Basketflower & Peyton Basketflower", "Household")
    assert [p.first for p in h.people] == ["HAYDEN", "PEYTON"] and h.surnames == ("BASKETFLOWER",)
    assert parse_donor_name("Local business 001", "Business").kind == "organization"


def test_history_follow_ups():
    """$100+ gets a card; NEW gets a welcome; donor-specific flags only when the donor is known."""
    from decimal import Decimal
    from airlock.load import DEFAULTS
    from airlock.pipeline import build_finals, prepare
    p = prepare(DEFAULTS["checks"], DEFAULTS["donors"], DEFAULTS["gifts"], DEFAULTS["zips"])
    finals = build_finals(p, {}, use_claude=False)
    types = lambda f: {a["type"] for a in f.actions}
    for f in finals:
        big = (f.amount_to_record or Decimal(0)) >= 100
        assert ("thank_you_card" in types(f)) == big
        if f.tier == "NEW":
            assert "new_donor_welcome" in types(f)
        if f.tier == "PERSON" and f.person is None:
            assert not types(f) & {"returning_donor_thanks"}
    assert any("returning_donor_thanks" in types(f) for f in finals)
    assert all("[" not in a["detail"] or "NAME" not in a["detail"] for f in finals for a in f.actions)
