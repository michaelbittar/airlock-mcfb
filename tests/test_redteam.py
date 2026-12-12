"""Red team: invented hostile inputs must not get a name, an address or a number past the airlock.

The cases are data in scripts/redteam_corpus.py; the harness is scripts/leak_eval.py. A case fails when one of
its planted secrets is in a payload that would be sent to Claude. A payload the guard holds back is fine: a
person handles that check.

To see the full table: uv run python scripts/leak_eval.py
"""

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import leak_eval  # noqa: E402
import redteam_corpus  # noqa: E402


@pytest.fixture(scope="module")
def cases():
    return leak_eval.load_cases()


def test_corpus_covers_every_category(cases):
    assert len(cases) >= 250
    assert all(c["secrets"] and all(c["secrets"]) for c in cases)
    assert {c["category"] for c in cases} == {key for key, _, _ in redteam_corpus.CATEGORIES}


def test_the_harness_catches_the_first_airlock(cases):
    """Guards the test itself: if the harness could not see leaks, zero leaks would mean nothing."""
    pytest.importorskip("airlock.evidence_v1")
    v1 = leak_eval.evaluate("v1", cases)
    assert sum(r["outcome"] == "leaked" for r in v1) >= 200


# The one input in the corpus that is known to cross, and why it stays open: a name that is in no file, made only of
# two of the commonest words in English, written with no other clue ("For An Do"). No word list can tell it from
# "For the food bank". It is written up in docs/DATA_RULES.md under "What this does not cover".
KNOWN_TO_CROSS = {("short_names", "For An Do")}


def test_current_airlock_leaks_only_the_known_case(cases):
    results = leak_eval.evaluate("current", cases)
    leaks = [(r["category"], r["shown"], secret, r["where"][secret]) for r in results for secret in r["leaked"]]
    new = [leak for leak in leaks if (leak[0], leak[1]) not in KNOWN_TO_CROSS]
    by_category = dict(Counter(category for category, *_ in new))
    detail = "\n".join(f"  [{category}] planted {shown!r}: {secret!r} was sent as {sent!r}" for category, shown, secret, sent in new[:60])
    assert not new, f"{len(new)} planted secrets would reach Claude, by category {by_category}:\n{detail}"
    # If the known case stops crossing, take it off the list and out of the data rules.
    assert {(category, shown) for category, shown, *_ in leaks} == KNOWN_TO_CROSS


def test_the_filter_reads_its_own_output_the_same_way(cases):
    """The guard re-runs the filter on what is about to be sent. That only works if a second pass changes nothing.
    Every string in the hostile corpus goes through twice."""
    import csv

    from airlock.evidence import filter_text

    names = {"mayweather", "ethel", "church", "first community church", "community church", "first community"}

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                yield from strings(v)

    texts = {t for c in cases for t in strings(c)}
    stress = Path(__file__).resolve().parents[1] / "data" / "stress" / "notes_checks.csv"
    if stress.exists():
        with open(stress, newline="") as f:
            for row in csv.DictReader(f):
                texts |= {row.get("memo_line") or "", row.get("reply_slip_handwritten") or ""}
    seen = 0
    for t in texts:
        once = filter_text(t, names)
        if once:
            assert filter_text(once, names) == once, (t, once, filter_text(once, names))
            seen += 1
    assert seen > 300


def test_an_ordinary_word_surname_does_not_stop_the_tool():
    """One donor named Null, True or Holiday must not make the guard hold back every check."""
    rows = leak_eval.scale(["Null", "True", "Holiday"])
    assert all(r["v2_blocked_of_120"] == 0 for r in rows), rows
