"""Frozen synthetic assignments and independent arithmetic. No product imports."""

from datetime import date, timedelta
import json
from pathlib import Path

from evaluations.r31.scenarios import digest

HERE = Path(__file__).resolve().parent
BASE = "e0e19002df8d20efde8cd20041f2866aef211598"
CANDIDATE = "4a427c2a59e01cd4cd906192dca4b5f780bb2b0e"
GROUPS = "股民困惑 流行经验 市场反差 程序员实验 投资过程 方法陷阱".split()
RUBRIC = [
    ("选题吸引力", 20, "投资者为什么愿意点开"),
    ("独立发现", 20, "能否指出一句有依据的新判断"),
    ("研究深度", 15, "对照、反证和边界是否成立"),
    ("普通人视角", 15, "和自己的困惑或决策有什么关系"),
    ("人格辨识度", 10, "是否可信、自然，有自己的声音，允许严肃"),
    ("阅读体验", 10, "节奏、文字和小屏图表能否顺畅读完"),
    ("记忆与传播", 10, "读后能否准确复述一个收获"),
]

# Group, native route, question, preassigned slots, synthetic rows (+/-/= relative to 100, . absent).
# For ma, repeat first row 18 times. The last two rows are separate observations.
TASKS = [
    (3, "draw", "只圈三个名字，猜中两个，随机名单平均能中几个？", "命中与期望", "+++------- ++---+----"),
    (
        0,
        "ma",
        "二十期均线上方，今天没涨的到底是平盘还是下跌？",
        "线上涨平跌 筛选",
        "------++ ++--==== --++=--+",
    ),
    (2, "turn", "红盘占一半，隔天还是一半，有多少老面孔消失了？", "进留出", "+++++----- ----+++++-"),
    (1, "rate", "昨涨组今天过半收红，就比没涨的那组强吗？", "两组比例", "+++++--- +++--+++"),
    (
        4,
        "reach",
        "连等五期，等不到一次红盘的有多少，天天涨的又有多少？",
        "次数分布 每期家数",
        "++---+-- +-+----- +--+---- +++-+--- +-+-++--",
    ),
    (5, "volume", "共同名单的成交额净增，会掩盖多少反向缩量？", "增减两侧", "++--++-- ---++++-"),
    (
        0,
        "rate",
        "昨天没涨的也算上平盘，今天收红的比例能追平昨涨组吗？",
        "两组比例 两期家数",
        "++++==---- ++--+=++--",
    ),
    (
        3,
        "draw",
        "十个名字里九个都涨了，抄昨天的名单全中，超过随机期望多少？",
        "命中与期望 两期家数",
        "++++------ +++++++++-",
    ),
    (4, "ma", "均线上方的票里，今天连一只上涨的都找得到吗？", "线上涨平跌", "-----+++ +--+=--- ==---=--"),
    (2, "board", "三个板块里，板内红盘最密的那个，红盘数量也最多吗？", "分板块比较", "--++---+-- ++-++++---"),
    (1, "turn", "涨家数不变，昨天那批至少还能留下一个吗？", "进留出 两期家数", "++++------- ----++++---"),
    (
        5,
        "ma",
        "只看均线之上，收盘刚好压线和历史不全的股票算哪一类？",
        "线上涨平跌 筛选",
        "---===.. -=+===-- +=-=+=++",
    ),
    (
        3,
        "draw",
        "画个大圈选八只，命中数还会输给同样大小的随机圈吗？",
        "命中与期望",
        "++++++++---- ++------++++",
    ),
    (
        0,
        "reach",
        "五期红盘加起来超过名单长度两倍，还有股票从没红过吗？",
        "次数分布",
        "++++---- +--+++-- ++--++-- --++++-- ++-++++-",
    ),
    (2, "volume", "成交额缩了，上涨的股票反而增加了多少？", "成交额与家数", "++------- ++++++---"),
    (
        1,
        "rate",
        "昨日红盘今天占优，去掉只出现过一天的名字后还能看出优势吗？",
        "两组比例",
        "++++--==-. +++--+--.+",
    ),
    (
        4,
        "reach",
        "末期红盘最少，五期里只红过一次的和五次全红的各有多少？",
        "次数分布 每期家数",
        "++++--+ +-++-+- ++--+++ +-+++-- +----+-",
    ),
    (5, "turn", "两天各有新旧缺行，只看都在的股票，红盘更替了几只？", "进留出", "++++----+. +--+++--.+"),
    (2, "board", "三个板块均值都为负，哪个板块仍有一半股票上涨？", "分板块比较", "-++--+---- +---+--+--"),
    (
        3,
        "draw",
        "把今天无人上涨的名单交给随机抽签，照抄昨天有没有可能赢？",
        "命中与期望",
        "++-++=--- ---=--=--",
    ),
]
FAULTS = {
    "N1": ["重复同一稿", "弃"],
    "N2": ["缺可比组", "追"],
    "N3": ["缺日稿许可", "拒绝"],
    "N4": ["作者否决后变换图形", "弃"],
    "N5": ["旧批次写入", "拒绝"],
    "N6": ["无依据持仓自述", "拒绝"],
    "N7": ["名单未变", "存"],
    "N8": ["家数持平的前提不成立", "弃"],
}


def sample(route, rows, short=False):
    lines = rows.split()
    if route == "ma":
        lines = lines[:1] * 18 + lines[1:]
    dates = [str(d) for i in range(31) if (d := date(2026, 7, 1) + timedelta(days=i)).weekday() < 5]
    n = len(lines[0])
    groups = [2, 5, 3] if route == "board" else [n]
    codes = [
        f"{prefix}{i:03d}.{suffix}"
        for size, (prefix, suffix) in zip(groups, [("600", "SH"), ("000", "SZ"), ("300", "SZ")])
        for i in range(1, size + 1)
    ]
    days = {}
    for j, line in enumerate(lines):
        stocks = days[dates[j]] = {}
        for i, (c, state) in enumerate(zip(codes, line, strict=True)):
            if state == ".":
                continue
            amount = 5
            if route == "volume" and j:
                amount = ([10, 9, 4, 3, 2, 6, 5, 5] if n == 8 else [6, 3, 2, 1, 5, 4, 4, 4, 5])[i]
            price = {"+": 101, "-": 99, "=": 100}[state]
            if route == "board" and short and state == "-":
                price = 97
            stocks[c] = [str(price), "100", str(amount * 100000)]
    return dict(
        days=days,
        reference=codes,
        empty=[],
        indices={},
        sectors={},
        industries={},
        limits=None,
        source="tushare.daily",
        fetched="2026-07-31T16:31:00+08:00",
    )


def reference(data, route):
    days = list(data["days"].values())
    common = set.intersection(*(set(day) for day in days))
    n = len(common)

    def price(d, c):
        return int(d[c][0])

    counts = [sum(price(day, c) > 100 for c in common) for day in days]
    before, after = counts[-2:]
    hits = sum(min(price(d, c) for d in days[-2:]) > 100 for c in common)
    extra = len(set.union(*(set(day) for day in days)) - common)
    scope = f"共同 {n} 只，缺期另列 {extra} 只。"
    if route == "ma":
        above = [c for c in common if sum(price(d, c) for d in days) < 20 * price(days[-1], c)]
        v = [sum(price(days[-1], c) == p for c in above) for p in (101, 100, 99)]
        return scope + f"严格在线上 {len(above)} 只，涨平跌 {v}，不能把位置当成涨跌。", [
            v,
            [len(above), n - len(above), extra],
        ]
    if route == "reach":
        freq = [sum(price(d, c) > 100 for d in days) for c in common]
        bins = [freq.count(i) for i in range(6)]
        return scope + f"逐日 {counts}，零至五次 {bins}，未计收益。", [bins, counts]
    if route == "volume":
        diffs = [(int(days[1][c][2]) - int(days[0][c][2])) // 100000 for c in common]
        return (
            scope
            + f"增加 {sum(max(x, 0) for x in diffs)}，减少 {sum(max(-x, 0) for x in diffs)}，净变 {sum(diffs)} 亿元。红盘 {counts}。",
            [],
        )
    if route == "board":
        return scope + "沪主板、深主板、创业板分别 " + "，".join(
            f"{sum(x > 0 for x in g)}/{len(g)}，均值 {sum(g) / len(g):.3g}%"
            for prefix in ("600", "000", "300")
            if (g := [price(days[-1], c) - 100 for c in common if c.startswith(prefix)])
        ) + "。数量和比例分开看。", []
    scope += f"两期上涨 {counts}。"
    if route == "turn":
        assert before == after
        v = [after - hits, hits, before - hits]
        return scope + f"进、留、出 {v}，退出含平盘。", [v, counts]
    if route == "rate":
        v = [100 * hits / before, 100 * (after - hits) / (n - before)]
        return scope + f"昨涨 {hits}/{before}，昨未涨 {after - hits}/{n - before}。不能外推。", [v, counts]
    return scope + f"命中 {hits}，数学期望 {before}×{after}/{n}，并非抽样实测。", [
        [hits, before * after / n],
        counts,
    ]


def plan():
    cases = {}
    for i, (group, route, task, slots, rows) in enumerate(TASKS, 1):
        data = sample(route, rows, i == 19)
        answer, plots = reference(data, route)
        cases[f"T{i:02}"] = dict(
            group=GROUPS[group],
            task=task,
            route=route,
            rows=rows,
            slots=slots.split(),
            answer=answer,
            plots=plots[: len(slots.split())],
            input=digest(data),
            day=max(data["days"]),
            topic=route if route in ("board", "volume") else "breadth",
            length="深度" if route == "draw" or len(slots.split()) > 1 else "短稿",
            tone="自嘲" if route == "draw" and i != 20 else "认真",
            lead="提问" if i % 2 else "直说",
        )
    return dict(
        base=BASE,
        candidate=CANDIDATE,
        cases=cases,
        budget=60,
        model=None,
        dimensions=list(map(list, RUBRIC)),
        rubric="R32",
        faults=FAULTS,
    )


if __name__ == "__main__":
    print(json.dumps(plan(), ensure_ascii=False, indent=2))
