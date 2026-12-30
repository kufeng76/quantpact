"""Offline editorial fixtures only. No language inference or production approvals."""
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from evaluations.r31.scenarios import digest, sample

from .fixtures import EXPECTED, TOPICS, fixture

HERE = Path(__file__).resolve().parent
BANNER = '<aside style="padding:12px;background:#ffebbc;color:#562d12">合成演练 · R31 工作台原稿 · 仅供对读，禁止发表。文内来源系原模板。</aside>'


def table(name):
    with (HERE / name).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def assess(claim, receipt):
    if not receipt or not receipt.get("note") or receipt.get("revoked") or receipt.get("rejected"):
        return "退回"
    if claim["require"] != claim["source"] or not claim["source"]:
        return "退回"
    if claim["require"] == "事前作者记录" and receipt.get("before") is not True:
        return "退回"
    if claim["claim"] == "收涨数" and (
        receipt.get("verified") is None or receipt.get("value") != receipt["verified"]
    ):
        return "退回"
    return "放行"


def check_pairs():
    claims = table("cases.tsv")
    receipts = json.loads((HERE / "receipts.json").read_text())
    assert len(claims) == len(receipts) == 24
    assert {r["id"] for r in claims} == set(receipts)
    assert len({r["scope"] for r in claims}) == 12
    for a, b in zip(claims[::2], claims[1::2], strict=True):
        assert a["scope"] == b["scope"]
        assert [row["decision"] for row in (a, b)] == ["退回", "放行"]
        for row in (a, b):
            assert assess(row, receipts[row["id"]]) == row["decision"], row["id"]


def check_bank():
    questions = table("questions.tsv")
    expected = [f"{k}{i + 1:02}" for k, n in zip("ABCDEF", (12, 10, 10, 8, 6, 4), strict=True) for i in range(n)]
    assert [r["编号"] for r in questions] == expected
    assert len({r["问题"] for r in questions}) == len(expected)
    assert all(len(r) == 8 and None not in r and all(r.values()) for r in questions)
    counts = Counter(r["可行性"] for r in questions)
    assert set(counts) == {"当前可做", "需补能力", "证据不足"}
    return counts


def recount():
    # Infer from the generated daily rows, never the generating interval definitions.
    def days(key):
        return [{code: tuple(map(Decimal, row)) for code, row in data.items()}
                for data in fixture(key)["days"].values()]

    def rising(row):
        return {code for code, (close, ref, _) in row.items() if close > ref}

    a = days("A01")
    assert len(a[0]) == 100 and all(day.keys() == a[0].keys() for day in a)
    hist = Counter(sum(code in rising(day) for day in a) for code in a[0])
    b, c = days("B01")
    assert b.keys() == c.keys()
    delta = [(c[k][2] - b[k][2]) / 100000 for k in b]
    groups = {}
    for code, (close, ref, _) in days("C01")[-1].items():
        groups.setdefault(code.split(".")[-1], []).append(100 * (close - ref) / ref)
    g = [groups[k] for k in ("SH", "SZ")]
    assert sorted(g[0]) == [Decimal("-0.5")] * 9 + [9]
    assert sorted(g[1]) == [Decimal("-0.5")] * 2 + [Decimal("0.5")] * 8
    assert round((sum(g[1]) - max(g[1])) / 9, 2) == Decimal("0.28")
    assert set(delta) == {Decimal("-0.1"), Decimal(25)}
    assert all(r[2] == 100000 for r in b.values())
    d, e = days("D01")
    assert d.keys() == e.keys() and len(d) == 100
    x, y = rising(d), rising(e)
    return {
        "A01": {"daily": [len(rising(row)) for row in a], "histogram": [hist[i] for i in range(6)]},
        "B01": {"amounts": [str(sum(r[2] for r in row.values()) / 100000) for row in (b, c)],
                "up": [len(rising(row)) for row in (b, c)],
                "more": sum(v > 0 for v in delta), "less": sum(v < 0 for v in delta),
                "rest_change": str(sum(delta) - max(delta))},
        "C01": {"up": [sum(v > 0 for v in s) for s in g], "size": list(map(len, g)),
                "mean": [str((sum(s) / len(s)).normalize()) for s in g],
                "without_top": str(((sum(g[0]) - max(g[0])) / (len(g[0]) - 1)).normalize())},
        "D01": {"up": [len(x), len(y)], "cells": [len(x & y), len(x - y), len(y - x), len(d.keys() - x - y)],
                "random_expectation": len(x) * len(y) / len(d)},
    }


def check_remaining():
    assert len(fixture("A01")["days"]) == 5
    old, new = sample("M4")["days"].values()
    both = old.keys() & new.keys()
    assert [(sum(Decimal(row[k][0]) > Decimal(row[k][1]) for k in members), len(members))
            for row in (old, new) for members in (row, both)] == [(5, 7), (2, 4), (3, 7), (3, 4)]


def check_originals():
    native = json.loads((HERE / "native.json").read_text())
    assert native.keys() == TOPICS.keys()
    for name, record in native.items():
        assert digest(fixture(name)) == record["input"]
        marked = (HERE / "original" / f"{name}.html").read_text()
        assert marked.count(BANNER) == 1
        original = marked.replace(BANNER, "")
        assert hashlib.sha256(original.encode()).hexdigest() == record["html"]
        assert original.count("<img ") == record["charts"]


if __name__ == "__main__":
    check_pairs()
    print("配对案例通过", check_bank())
    result = recount()
    print(result)
    assert result == EXPECTED
    check_remaining()
    check_originals()
