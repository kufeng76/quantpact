"""Historical amounts are local to one traversal of the same immutable batch."""

from unittest.mock import patch

import pytest
from quantpact import market, turnover
from test_research_drafts import setup


def reference(days, dates):
    for a, b in zip(dates, dates[1:]):
        if days[a].keys() & days[b].keys():
            yield a, b, turnover.turnover_pair(days[a], days[b])
        else:
            yield a, b, None


def test_adjacent_pairs_only_reuse_common_members():
    days = {
        i: {k: ["10", "12", str(i * 11 + j)] for j, k in enumerate(keys)}
        for i, keys in enumerate(("AB", "ABC", "AC", "Z", "AZ", "A"))
    }
    dates = sorted(days)
    expected = list(reference(days, dates))
    with patch.object(turnover, "amount", wraps=turnover.amount) as checked:
        assert list(turnover._history_pairs(days, dates)) == expected
        assert checked.call_count == 11  # 12 endpoints, only day 1 member A is shared
    days[1]["A"][2] = "-1"
    with pytest.raises(ValueError):
        list(turnover._history_pairs(days, dates))


def test_complete_analysis_matches_independent_pairs(tmp_path):
    _, _, batch = setup(tmp_path)
    day = max(batch["days"])
    with patch.object(turnover, "_history_pairs", reference):
        old = market.analyze(batch, day)
    new = market.analyze(batch, day)
    for field in ("turnover", "cross", "boards"):
        assert new[field] == old[field]
