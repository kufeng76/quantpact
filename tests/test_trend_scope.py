"""Scope follows effective history, independently of the displayed range."""
from dataclasses import replace
from datetime import date, timedelta
from unittest.mock import patch

import pytest

from quantpact import participants as audit, reference as pilot
from quantpact.indicators import DailyEngine
from quantpact.reconcile import QualityError
from quantpact.trend_scope import trend_dependencies

SOURCE = "2025-02-13"
NEXT = "2025-02-14"
LATER = "2025-02-20"
LAST = "2025-03-04"


@pytest.fixture(scope="module")
def extended(tmp_path_factory):
    market = pilot.Market()
    for _ in range(14):
        day = market.dates[-1] + timedelta(days=1)
        market.dates.append(day)
        if day.weekday() < 5:
            market.days.append(day)
    with patch.object(pilot, "Market", return_value=market):
        return pilot.collect(tmp_path_factory.mktemp("extended"), rehearse=True, swap_suspension=True)


def reference():
    return audit.read_participants(audit.PARTICIPANTS)


def test_conflict_outlives_visible_window(tmp_path):
    for variant in ({}, {"revised": True}, {"swap_suspension": True}):
        inputs = pilot.collect(tmp_path, rehearse=True, **variant)
        days = tuple(pilot.check(inputs, True))
        pairs = trend_dependencies(inputs, reference(), days[::-1])
        expected = tuple((d, SOURCE) for d in sorted(days) if d > SOURCE)
        assert len(expected) == 13
        assert pairs == (expected if "swap_suspension" in variant else ())
        assert trend_dependencies(inputs, reference(), (LAST,)) == pairs[-1:]


def test_missing_and_extra_bars_are_symmetric(extended):
    ref = reference()
    for expected in (ref.cases[SOURCE] | {"SH699004"}, ref.cases[SOURCE] - {"SH699000"}):
        one = replace(ref, cases={**ref.cases, SOURCE: expected})
        assert trend_dependencies(extended, one, (NEXT,)) == ((NEXT, SOURCE),)
    two = replace(ref, cases={**ref.cases, NEXT: ref.cases[NEXT] - {"SZ099005"}})
    assert trend_dependencies(extended, two, (LAST, LAST)) == ((LAST, SOURCE), (LAST, NEXT))


def test_twentieth_valid_bar_expires_dependency(extended):
    d19, d20, d21 = "2025-03-12", "2025-03-13", "2025-03-14"
    assert trend_dependencies(extended, reference(), (d19, d20)) == ((d19, SOURCE),)
    # Exclude only the stock actually trading on the disputed day.
    ref = reference()
    ref = replace(ref, cases={**ref.cases, SOURCE: ref.cases[SOURCE] - {"SH699000"}})
    key = (date(2025, 3, 10), "SH699004")
    data = replace(extended, sessions=extended.sessions.copy(), bars=extended.bars.copy(),
                   factors=extended.factors.copy(), manifest=extended.manifest.copy())
    data.sessions[key] = "SUSPENDED"
    del data.bars[key], data.factors[key]
    data.manifest[key[0], "MOCK20"] = ("READY", 19, "test")
    assert trend_dependencies(data, ref, ("2025-03-10", d20, d21)) == ((d20, SOURCE),)
    data.sessions[key] = "INTRADAY"
    assert trend_dependencies(replace(extended, sessions=data.sessions), ref, (d20,)) == ()
    assert DailyEngine(extended, "MOCK20").compute(date.fromisoformat(d20)).trend_error is None


def test_new_listing_and_invalid_history(extended):
    ref = reference()
    # A disputed omission before the actual listing only matters once trading starts.
    ref = replace(ref, cases={**ref.cases, SOURCE: (ref.cases[SOURCE] - {"SH699000"}) | {"SH699004", "SZ099003"}})
    assert trend_dependencies(extended, ref, (NEXT, "2025-02-19")) == (("2025-02-19", SOURCE),)
    day = date(2025, 2, 18)
    for field in ("calendar", "bars", "sessions", "factors", "manifest"):
        values = getattr(extended, field).copy()
        del values[day if field == "calendar" else (day, "MOCK20" if field == "manifest" else "SH699004")]
        with pytest.raises(QualityError):
            trend_dependencies(replace(extended, **{field: values}), reference(), (LAST,))



def test_window_uses_valid_bars_across_suspension(tmp_path):
    from quantpact.trend_scope import factor_in_window
    from datetime import date
    data = pilot.collect(tmp_path, rehearse=True)
    symbol = "SH699004"
    days = sorted(d for d, s in data.bars if s == symbol)
    assert date(2025, 2, 13) not in days[-20:] and len(days) >= 21
    assert factor_in_window(data, (days[-20], symbol), days[-1])
    assert not factor_in_window(data, (days[-21], symbol), days[-1])
    assert not factor_in_window(data, (date(2025, 2, 13), symbol), days[-1])
