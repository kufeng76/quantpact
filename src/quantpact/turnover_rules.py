"""Turnover cut thresholds and transition accounting."""

from decimal import Decimal, InvalidOperation

CUTS = (("half", 200, "0.5%"), ("main", 100, "1%"), ("double", 50, "2%"))


def amount(row):
    try:
        value = Decimal(str(row[2]))
        if value.is_finite() and 0 <= value < 10**13:
            return value
    except (TypeError, IndexError, KeyError, InvalidOperation):
        pass
    raise ValueError("缺少有效成交额")


def transition_totals(pair, left, right):
    totals, boards, _ = checked_transitions(pair, left, right)
    return totals, boards


def checked_transitions(pair, left, right):
    """Return only transient membership for the same pair's three cut checks."""
    from .lenses import STATES
    from .market_rules import board
    from .market_rules import rising

    if pair["changes"].keys() != left.keys() & right.keys():
        raise ValueError("共同成员不一致")
    a, b = rising(left), rising(right)
    totals = {k: dict(net=Decimal(0), up=0, down=0, flat=0) for k in STATES}
    by_board = {}
    membership = {}
    for c, x in pair["changes"].items():
        if x * 100000 != amount(right[c]) - amount(left[c]):
            raise ValueError("逐只金额不一致")
        key = ("held" if c in a else "new") if c in b else ("lost" if c in a else "neither")
        membership[c] = key
        totals[key]["net"] += x
        totals[key]["up" if x > 0 else "down" if x < 0 else "flat"] += 1
        name = board(c)
        by_board[name] = by_board.get(name, Decimal(0)) + x
    return totals, by_board, membership
