"""Evidence and editorial eligibility for the fixed seven-observation comparison."""

from .history_groups import BANDS, check_binding
from .stories import evidence

ASK = ("history_flow", "history_split", "history_bounds")
FIXED = "history_fixed_v1"


def choose_history(summary: dict, previous: dict, tracked: list) -> dict:
    v = summary["history_groups"]
    if not v["ready"]:
        return previous
    out = dict(
        previous, reasons=dict(previous["reasons"]), alternatives=[*previous["alternatives"], "history"]
    )
    active = sorted(
        (
            r
            for r in tracked
            if r.get("live")
            and r.get("target") == summary["day"]
            and r.get("current") == summary["digest"]
            and r.get("status") == "resolved"
        ),
        key=lambda r: r["id"],
    )
    active.sort(key=lambda r: r["anchor"], reverse=True)
    record = active[0] if active else previous["record"]
    sig = v["signature"]
    g = v["bands"][v["default"]]
    reason = "没有唯一的反向组，保留为对照"
    pick = False
    if record:
        if record.get("question") == FIXED:
            reason = "上期固定名单已有回访结果"
            pick = True
        else:
            reason = "先回答上期留题"
            if active and record != previous["record"]:
                from .cross_stories import choose_focus

                old = choose_focus(summary, summary["cross"]["prior"], [record])
                out.update(
                    old, reasons=dict(old["reasons"]), alternatives=[*old["alternatives"], "history"]
                )
    elif sig:
        if v["pair"]["net"] * v["total"]["net"] <= 0 or not g["robust"]:
            reason = "排除项可能影响方向，先核对范围"
        elif g["n"] < 100:
            reason = "反向组不足 100 只，仅供观察"
        elif v["previous"] is None:
            reason = "缺少相邻窗口"
        elif v["previous"] == sig or sig in v["prior_opposites"]:
            reason = "反向关系与上期相同"
        else:
            reason = "前五期上涨 " + BANDS[sig[0]] + "的股票与整体变化反向"
            pick = True
    out["reasons"]["history"] = reason
    if pick:
        out.update(
            primary="history",
            mode="deep",
            alternatives=list(previous["reasons"]),
            record=record,
            comparison=record["label"] if record else "先用五期分组，再看随后两期上涨家数。",
            question="此前上涨次数不同，变化方向相同吗？",
            claim=reason,
            counter="拆开相邻两档，再查缺失范围。",
        )
    return out


def change(n):
    return f"净增 {n} 家" if n > 0 else f"净减 {-n} 家" if n < 0 else "持平"


def split_text(v, band):
    start = 2 * list(BANDS).index(band)
    parts = []
    for i in [start, start + 1]:
        r = v["buckets"][i]
        parts.append(
            f"上涨 {i} 次的 {r['n']} 只中，上涨家数{change(r['net'])}"
            if r["n"]
            else f"上涨 {i} 次的分档没有样本"
        )
    if v["bands"][band]["split_conflict"]:
        parts.append("两档方向不同，合计变化不能代表每一档")
    if any(0 < r["n"] < 30 for r in v["buckets"][start : start + 2]):
        parts.append("其中有不足 30 只的小样本")
    return "。".join(parts) + "。"


def bounds_text(v, band):
    g = v["bands"][band]
    e = v["excluded"]
    a, b = g["bounds"]
    if not e["n"]:
        return "末两期共同样本均有此前五期记录。"
    return (
        f"末两期共同样本中有 {e['n']} 只此前记录不全，其中转涨 {e['entered']} 只，退出上涨 {e['exited']} 只。"
        f"若把可能归入该组的缺失项计入，上涨家数净变动范围为 {a:+} 至 {b:+} 家。"
        + ("范围含零，方向不能确定。" if not g["robust"] else "在此范围内方向不变。")
    )


def history_answer(summary: dict, key: str, band: str) -> dict:
    v = summary["history_groups"]
    if (
        not v["ready"]
        or not isinstance(band, str)
        or band not in BANDS
        or not v["bands"][band]["n"]
        or key not in ASK
    ):
        raise ValueError("请选择有记录的上涨次数组")
    check_binding(summary)
    g = v["bands"][band]
    t = f"转涨 {g['entered']} 家，退出上涨 {g['exited']} 家，两者相减，上涨家数{change(g['net'])}。"
    if key == "history_split":
        t = split_text(v, band)
    if key == "history_bounds":
        t = (
            f"七期共同 {v['total']['n']} 只，上涨家数{change(v['total']['net'])}。"
            f"仅要求末两期有记录时共 {v['pair']['n']} 只，上涨家数{change(v['pair']['net'])}。"
            + bounds_text(v, band)
        )
    i = 2 * list(BANDS).index(band)
    scope = [band] + (
        [str(i), str(i + 1)]
        if key == "history_split"
        else ["excluded", "pair", "total"]
        if key == "history_bounds"
        else []
    )
    keys = [
        k
        for k in v["keys"]
        if k.split(".")[1] in scope and k.split(".")[-1] in ("n", "net", "entered", "exited")
    ]
    return dict(
        text=f"此前五期上涨 {BANDS[band]}的 {g['n']} 只股票，组内上涨家数{change(g['net'])}。" + t
        if key != "history_flow"
        else f"此前五期上涨 {BANDS[band]}的 {g['n']} 只股票中，" + t,
        band=band,
        topic="history",
        facts=evidence(summary, keys),
        source=f"{v['dates'][0]} 至 {summary['day']} · 七期共同样本 · {summary['digest'][:12]}",
    )


def history_item(s):
    v = s["history_groups"]
    k = v["default"]
    return dict(
        key="history",
        keys=v["keys"],
        deep=True,
        signal=False,
        ask="history_flow",
        record=None,
        limit="平盘计入未涨。上涨次数不代表累计收益。",
        reason="按此前五个观测日分组。",
        comparison=bounds_text(v, k),
    )
