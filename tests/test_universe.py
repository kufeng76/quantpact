from datetime import date

import pytest

from quantpact.calendar import previous_open, require_open
from quantpact.inputs import load_inputs
from quantpact.reconcile import QualityError, reconcile
from quantpact.universe import expected, universe

T = date(2026, 12, 16)
POOL = "WATCH01"


def test_pool_as_of_date_does_not_depend_on_quotes(sample):
    inputs = load_inputs(sample)
    inputs.bars.clear()
    inputs.manifest.clear()
    before = universe(inputs, date(2026, 12, 9), POOL)
    after = universe(inputs, date(2026, 12, 10), POOL)
    assert before.members == frozenset("ABCDFG")
    assert after.members == frozenset("ABCDEF")
    assert before.version != after.version == universe(inputs, T, POOL).version
    assert expected(inputs, T, POOL) == frozenset("ABCDE")
    inputs.sessions[T, "B"] = "INTRADAY"
    assert expected(inputs, T, POOL) == frozenset("ABCDE")
    inputs.sessions[T, "B"] = "SUSPENDED"
    assert expected(inputs, T, POOL) == frozenset("ACDE")
    assert universe(inputs, T, POOL).version == after.version


def test_listing_and_delisting_boundaries(sample):
    inputs = load_inputs(sample)
    inputs.listings["A"] = (date(2026, 12, 15), T)
    assert "A" not in expected(inputs, date(2026, 12, 14), POOL)
    assert "A" in expected(inputs, date(2026, 12, 15), POOL)
    assert "A" not in expected(inputs, T, POOL)


def test_calendar_never_skips_unknown_dates(sample):
    inputs = load_inputs(sample)
    monday = date(2026, 12, 14)
    saturday = date(2026, 12, 12)
    assert previous_open(inputs, monday) == date(2026, 12, 11)
    with pytest.raises(QualityError, match="CLOSED"):
        require_open(inputs, saturday)
    del inputs.calendar[saturday]
    with pytest.raises(QualityError, match="CALENDAR_MISSING"):
        previous_open(inputs, monday)


@pytest.mark.parametrize("missing", ["calendar", "members", "sessions", "listings"])
def test_missing_evidence(sample, missing):
    inputs = load_inputs(sample)
    getattr(inputs, missing).clear()
    with pytest.raises(QualityError, match="MISSING"):
        expected(inputs, T, POOL)


def test_overlapping_membership(sample):
    inputs = load_inputs(sample)
    inputs.members[POOL, "A", T] = date(2027, 1, 1)
    with pytest.raises(QualityError, match="OVERLAP"):
        expected(inputs, T, POOL)


@pytest.mark.parametrize("actual,code", [
    ("ABCD", "MISSING_SYMBOL"), ("ABCDEG", "EXTRA_SYMBOL"),
    ("ABGDE", "WRONG_SYMBOL"), ("ABADE", "DUPLICATE_SYMBOL"),
])
def test_reconcile_exact_set(actual, code):
    reconcile(frozenset("ABCDE"), list("EDCBA"))
    with pytest.raises(QualityError) as exc:
        reconcile(frozenset("ABCDE"), list(actual))
    assert exc.value.code == code


def test_bad_listing_range(sample):
    path = sample / "listings.csv"
    path.write_text("symbol,listed,delisted\nA,2026-12-16,2026-12-16\n")
    with pytest.raises(ValueError, match="listings"):
        load_inputs(sample)
