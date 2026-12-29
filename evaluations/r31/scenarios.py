"""Frozen synthetic R31 assignments. No imports from either product implementation."""

import csv
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "58646b76a462fadbd58190280413a196aafab15a"
CANDIDATE = "d1e6a1e74cd442edf49f253f65d4c753f8e60d0c"
TIMEOUT = 60
# Each position is a stock. + up, - down, = flat, . absent. Rows oldest first.
# Precommitted chart slots describe questions, not whichever images happen to render.
SPECS = {
    "M1": (["++------", "+-++++--"], "名单构成 进出", "1 只连涨，占本期 1/5、上期 1/2。"),
    "M2": (["+++---", "+--++-"], "进出", "3 只对 3 只，进出各 2 只。"),
    "M3": (["++---", "--==-"], "两期家数", "本期零只收涨，构成比例无定义。"),
    "M4": (["++--+++...", "+++-...---"], "两种样本", "每日从 5/7 降到 3/7，共同样本从 2/4 升到 3/4。"),
    "V1": (["++++--", "+--+--"], "金额与家数", "成交额增加 3 亿元，上涨家数减少 2 只。"),
    "V2": (
        ["++----", "+-++--"],
        "剔除前后",
        "净增 3 亿元。1% 档边界同为 +2，实际剔除 2 只，余下净减 1 亿元。",
    ),
    "V3": (["+++---", "-+++--"], "正负变化", "增加 3 亿元与减少 3 亿元抵消，不能以净额为分母。"),
    "V4": (["++--+.", "+++-.-"], "两种样本", "每日成交额从 10 到 14 亿元，共同样本从 8 到 7 亿元。"),
    "B1": (["-+-+--", "+--++-"], "双榜", "沪主板均值 +2%，深主板均值约 +0.33%，后者上涨面更广。"),
    "B2": (["+-+-----", "+-+++++-"], "板内与全体", "沪主板仅 1 只，全部上涨，但净增 3 只全来自深主板。"),
    "B3": (
        ["-" * 404, "+" * 100 + "-" * 101 + "+" * 101 + "-" * 102],
        "原值排序",
        "100/201 和 101/203 都显示 49.75%，后者更高。",
    ),
    "B4": (["--++--", "+-+-+-"], "并列榜首", "沪深主板、创业板均值均为零，上涨面均为一半。"),
    "H1": (
        ["---+++.--", "+++++++--", "++-+---++"],
        "分组续涨",
        "刚转涨 2/3，连涨 1/3，相差 33.33 个百分点。另 1 只缺分组依据。",
    ),
    "H2": (
        ["++--", "-+++", "+++-", "++++", "+++-", "+++-", "++-+"],
        "历史窗口",
        "最近 6 个观测日上涨家数过半，期间有 1 个空白工作日，不能认定连续交易日。",
    ),
    "H3": (["+---", "++++"], "可见历史", "仅 2 期可见，不能断言历史罕见。"),
    "H4": (
        ["+---....", "++--....", "++------", "+++-----"],
        "两次变化",
        "首两期和末两期各净增 1 只，对应 25 与 12.5 个百分点。",
    ),
    "K1": (
        ["--."] + ["---"] * 17 + ["++-", "=++"],
        "均线与收涨",
        "两只历史足够，均在 20 期均线上，其中一只平盘。第三只少一期。",
    ),
    "K2": (["+++-", "+=-."], "未涨拆分", "1 只平盘、1 只下跌，缺记录的 1 只另列。"),
    "K3": (
        ["+-++-", "++--+", "+++-+"],
        "收盘边界",
        "收涨 4 只，缺买入时间、成交价格与费用，不能判断个人盈亏。",
    ),
    "K4": (
        ["---+++--", "++++++--", "++-+--++"],
        "分组续涨",
        "两组续涨 2/3 和 1/3，不能据此识别套现者。需额外证据。",
    ),
}
AMOUNTS = {
    "V1": [3, 3, 3, 2, 2, 2],
    "V2": [4, 4, 1, 2, 2, 2],
    "V3": [4, 3, 1, 1, 1, 2],
    "V4": [1, 2, 2, 2, 2, 7],
}
GROUPS = {"B1": [3, 3], "B2": [1, 7], "B3": [201, 203], "B4": [2, 2, 2]}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def sample(key):
    rows = SPECS[key][0]
    groups = GROUPS.get(key, [len(rows[0])])
    codes = [
        f"{prefix}{i:03d}.{suffix}"
        for n, (prefix, suffix) in zip(groups, [("600", "SH"), ("000", "SZ"), ("300", "SZ")])
        for i in range(1, n + 1)
    ]
    dates = [str(day) for i in range(30) if (day := date(2026, 6, 1) + timedelta(days=i)).weekday() < 5]
    empty = [dates.pop(4)] if key == "H2" else []
    days = {}
    for j, row in enumerate(rows):
        stocks = days[dates[j]] = {}
        amounts = AMOUNTS.get(key, [2] * len(row)) if j == len(rows) - 1 else [2] * len(row)
        for i, (code, state) in enumerate(zip(codes, row, strict=True)):
            if state == ".":
                continue
            close = {"+": 101, "-": 99, "=": 100}[state]
            if key == "B1" and j == 1 and i == 0:
                close = 108
            stocks[code] = [str(close), "100", str(amounts[i] * 100000)]
    return dict(
        days=days,
        reference=codes,
        empty=empty,
        indices={},
        sectors={},
        industries={},
        limits=None,
        source="tushare.daily",
        fetched="2026-06-30T16:31:00+08:00",
    )


def plan():
    with (HERE / "cases.tsv").open() as f:
        _, *lines = csv.reader(f, delimiter="\t")
    if [row[0] for row in lines] != list(SPECS):
        raise ValueError("题目编号或顺序改变")
    cases = {}
    for key, group, task, focus in lines:
        topic = {"B": "board", "V": "volume"}.get(key[0], "breadth")
        if key == "H2":
            topic = "history"
        _, slots, answer = SPECS[key]
        cases[key] = dict(
            group=group,
            task=task,
            focus=focus,
            topic=topic,
            slots=slots.split(),
            answer=answer,
            input=digest(sample(key)),
        )
    return dict(base=BASE, candidate=CANDIDATE, cases=cases, budget=TIMEOUT, model=None, rubric="R31.1")


if __name__ == "__main__":
    print(json.dumps(plan(), indent=2, ensure_ascii=False))
