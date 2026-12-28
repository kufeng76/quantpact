"""Local, immutable round 10 control group. Never run a market fetch."""

import argparse
import json
import os
import re
import secrets
from collections import Counter
from itertools import combinations

from quantpact import market, research
from quantpact.market_editorial import compose
from quantpact.stories import rank_stories

ROOT = market.ROOT.parent / "editorial-review-11"
KEYS = ("breadth", "board", "volume")


def shared_blocks(texts):
    return len(set.intersection(*(set(t.strip().split("\n\n")) for t in texts)))


def body(text):
    blocks = text.split("## 数据范围与复核")[0].split("\n\n")
    exclude = ("#", "|", "仅供本机", "每日市场观察｜", "图注", "来源")
    return Counter(
        " ".join(b.split())
        for b in blocks
        if b.strip() and not b.startswith(exclude) and not re.search("[▁-█]", b)
    )


def overlap(a, b):
    left, right = body(a), body(b)
    if not left or not right:
        raise ValueError("空正文")
    return (left & right).total() / min(left.total(), right.total())


def render(data, day, old):
    s = market.analyze(data, day)
    article = getattr(research, "legacy_article", research.article) if old else research.article
    return {key: article(s, key, "", "") for key in KEYS}


def measure(group):
    return [round(overlap(a, b), 4) for a, b in combinations(group.values(), 2)]


def freeze(root):
    if root.exists():
        raise SystemExit("已保留旧稿，不覆盖")
    data = market.load()
    days = sorted(data["days"])[-5:]
    if len(days) < 5:
        raise SystemExit("缺少五期")
    group = {day: render(data, day, True) for day in days}
    root.mkdir(mode=0o700)
    (root / "latest.json").write_text(json.dumps(data))
    assert market.load(root)["digest"] == data["digest"]
    (root / "baseline.json").write_text(
        json.dumps(dict(version=10, digest=data["digest"], group=group), ensure_ascii=False)
    )
    for day, texts in group.items():
        print(day, shared_blocks(texts.values()), measure(texts))
    (root / "timing.csv").write_text(
        "日期,选题,版本,分钟,抄数次数,纠错次数,恢复,标题,论点,证据,反向检验,可读性,修改理由\n"
    )


def audit(s, drafts, data=None):
    f = s["facts"]
    if f["common2"].raw:
        n = f["common2"].raw
        states = ("new", "held", "lost", "neither")
        if (
            any(f[k].denominator != n for k in states)
            or sum(f[k].raw for k in states) != n
            or f["new"].raw - f["lost"].raw != f["net"].raw
            or f["fixed2.1"].numerator != f["new"].raw + f["held"].raw
            or f["fixed2.0"].numerator != f["lost"].raw + f["held"].raw
        ):
            raise ValueError("共同样本或转移分母错误")
        if data is not None:
            from decimal import Decimal

            a, b = (data["days"][d] for d in f.dates[-2:])

            def up(rows):
                return {c for c, (p, r, _) in rows.items() if Decimal(p) > Decimal(r)}

            both = set(a) & set(b)
            left, right = up(a) & both, up(b) & both
            expected = (right - left, left & right, left - right, both - left - right)
            if any(len(group) != f[k].raw for k, group in zip(states, expected)):
                raise ValueError("独立名单复算失败")
            if f["ratio." + s["day"]].display not in research.answer(s, "overview"):
                raise ValueError("概览占比不一致")
    stories = rank_stories(s)
    if set(drafts) != {x["key"] for x in stories}:
        raise ValueError("选题缺失")
    signatures = {}
    for story in stories:
        key = story["key"]
        if story["summary"] not in research.answer(s, key):
            raise ValueError("助手回答与选题不一致")
        item = drafts[key]
        allowed = {s["facts"][k].fact_id for k in story["keys"]}
        signatures[key] = set()
        for part in item["sections"] + [item["chart"]]:
            if not part["refs"] or not set(part["refs"]) <= allowed:
                raise ValueError("越界引用")
            signatures[key].update(part["refs"])
        if (
            item["chart"]["kind"] != key
            or s["digest"] not in item["text"]
            or item["text"] != research.article(s, key, "", "")
            or item != compose(story, s["facts"], {})
        ):
            raise ValueError("稿件或图表无法复现")
        for row in item["chart"]["rows"]:
            if "| " + " | ".join(row) + " |" not in item["text"]:
                raise ValueError("正文缺少图表数据")
    for key, refs in signatures.items():
        if len(refs.difference(*(v for k, v in signatures.items() if k != key))) < 2:
            raise ValueError("专属证据不足")
    for a, b in combinations(drafts.values(), 2):
        if overlap(a["text"], b["text"]) > 0.30:
            raise ValueError("正文重复")


def compare(root):
    base = json.loads((root / "baseline.json").read_text())
    data = market.load(root)
    if data["digest"] != base["digest"]:
        raise ValueError("批次变化")
    pairs = {}
    for index, (day, old) in enumerate(base["group"].items()):
        s = market.analyze(data, day)
        stories = rank_stories(s)
        drafts = {x["key"]: compose(x, s["facts"], {}) for x in stories}
        audit(s, drafts, data)
        new = {k: drafts[k]["text"] for k in old if k in drafts}
        print(
            day,
            measure(old),
            measure(new),
            len(new),
            "signals",
            [x["key"] for x in stories if x["signal"]],
        )
        if index in (0, 2, 4):
            key = KEYS[index // 2]
            if key in new:
                pairs[day] = (old[key], new[key])
    target = root / "blind"
    if not target.exists() and len(pairs) == 3:
        target.mkdir(mode=0o700)
        answer = {}
        for day, pair in pairs.items():
            flip = secrets.randbelow(2)
            answer[day] = "AB"[1 - flip]
            for i, label in enumerate("AB"):
                (target / (day + "-" + label + ".md")).write_text(pair[i ^ flip])
        (root / "key.json").write_text(json.dumps(answer))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--baseline", action="store_true")
    action.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    (freeze if args.baseline else compare)(ROOT)
