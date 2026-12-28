"""Identical decimal group statistics for full and single-day questions."""

from decimal import Decimal
from .market_rules import board


def add(groups, label, move):
    if label:
        if label not in groups:
            groups[label] = dict(name=label, n=0, up=0, change=Decimal(0))
        group = groups[label]
        group["n"] += 1
        group["up"] += move > 0
        group["change"] += move


def ranked(groups):
    for g in groups.values():
        g["change"] = round(g["change"] / g["n"], 2)
        g["ratio"] = round(g["up"] * 100 / g["n"], 1)
    return sorted(groups.values(), key=lambda g: (-g["change"], g["name"]))


def rank_day(rows: dict) -> list[dict]:
    groups = {}
    for code, (p, r, _) in rows.items():
        reference = Decimal(r)
        add(groups, board(code), (Decimal(p) - reference) * 100 / reference)
    return ranked(groups)
