from decimal import Decimal
import pytest
from quantpact.turnover import turnover_pair


def rows(*amounts):
    return {str(i): [11, 10, str(Decimal(x) * 100000)] for i, x in enumerate(amounts)}


def pair(*changes):
    return turnover_pair(rows(*[20 for _ in changes]), rows(*(20 + x for x in changes)))


def test_same_totals_different_tail():
    a, b = (turnover_pair(rows(10, 10, 10), rows(*v)) for v in [(22, 16, 3), (20, 18, 3)])
    assert a["net"] == b["net"] == 11
    assert [x["tails"][1]["rest"] for x in (a, b)] == [-1, 1]


def test_ties_and_zero():
    t = pair(5, 5, -4)["tails"][1]
    assert (t["removed"], t["rest"], t["state"]) == (2, -4, "reverse")
    assert pair(-5, -5, 4)["tails"][1]["rest"] == 4
    assert pair(5, -5)["tails"][1]["state"] == "na"
    assert pair(0, 0)["tails"][1]["share"] is None
    assert pair(1)["tails"][0]["rest"] is None
    assert turnover_pair(rows(0), rows(1))["net"] == 1
    assert turnover_pair(dict(reversed(list(rows(1, 1, 1).items()))), rows(4, 3, 5)) == turnover_pair(
        rows(1, 1, 1), rows(4, 3, 5)
    )
    for invalid in ({}, {"0": [1, 2, None]}, rows(-1), {"0": [1, 2, "NaN"]}, [("0", [])]):
        with pytest.raises(ValueError):
            turnover_pair(rows(1), invalid)
