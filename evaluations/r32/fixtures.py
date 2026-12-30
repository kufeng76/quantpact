"""Public synthetic experiments. Lock definitions and numerical expectations before drafting."""
from decimal import Decimal

BASE = "07f520b100439838b45aef932ea6d5deaef6dd04"
RELEASE = "e0e19002df8d20efde8cd20041f2866aef211598"
TOPICS = {"A01": "breadth", "B01": "volume", "C01": "board", "D01": "breadth"}
EXPECTED = {
    "A01": {"daily": [60] * 5, "histogram": [20, 0, 0, 40, 20, 20]},
    "B01": {"amounts": ["100", "115.1"], "up": [60, 55], "more": 1, "less": 99, "rest_change": "-9.9"},
    "C01": {"up": [1, 8], "size": [10, 10], "mean": ["0.45", "0.3"], "without_top": "-0.5"},
    "D01": {"up": [60, 60], "cells": [36, 24, 24, 16], "random_expectation": 36},
}


def fixture(key):
    size = 20 if key == "C01" else 100
    n = 5 if key == "A01" else 2
    members = [
        f"000{i - 9:03}.SZ" if key == "C01" and i >= 10 else f"600{i + 1:03}.SH"
        for i in range(size)
    ]
    days = {}
    for t in range(n):
        rows = days[f"2026-06-{t + 1:02}"] = {}
        for i, member in enumerate(members):
            volume = 100000
            if key == "A01":
                up = i < 20 or (20 <= i < 80 and (i - 20) // 20 != t % 3)
            elif key == "B01":
                up = i < (55 if t else 60)
                if t:
                    volume = 2600000 if i == 0 else 90000
            elif key == "C01":
                up = None
            elif key == "D01":
                up = i < 60 if not t else i < 36 or 60 <= i < 84
            else:
                raise ValueError(key)
            change = Decimal(0 if up is None else 1 if up else -1)
            if key == "C01" and t:
                change = Decimal("9" if not i else "0.5" if 10 <= i < 18 else "-0.5")
            prev = Decimal(list(days.values())[t - 1][member][0]) if t else Decimal(100)
            rows[member] = [str(prev + change), str(prev), str(volume)]
    return dict(days=days, reference=members, empty=[], indices={}, sectors={}, industries={},
                limits=None, source="tushare.daily", fetched="2026-06-05T16:31:00+08:00")
