"""Issue 15. One question and its counterexample, backed by the selected snapshot."""

from fractions import Fraction

from .cross_article import build_feature
from .history_groups import BANDS, check_binding
from .history_stories import FIXED, bounds_text, change, history_item, split_text
from .lead_article import author_checks
from .market_editorial import render_outline
from .outline import claim


def ranking(groups, rate=False):
    values = {k: Fraction(abs(g["net"]), g["n"] if rate else 1) for k, g in groups.items() if g["n"]}
    return [k for k, x in values.items() if x == max(values.values())]


def leaders(keys):
    return "、".join(BANDS[k] + "组" for k in keys)


def build_issue(summary: dict, focus: dict, edits: dict) -> dict:
    topic = edits.get("topic") or focus["primary"]
    if topic != "history":
        return build_feature(summary, focus, edits, issue15=True)
    v = summary["history_groups"]
    facts = summary["facts"]
    if not v["ready"] or facts.digest != summary["digest"] or facts.day != summary["day"]:
        raise ValueError("日期或批次无法核对")
    check_binding(summary)
    record = focus.get("record") if focus["primary"] == topic else None
    band = edits.get("band") or v["default"]
    if not isinstance(band, str) or band not in BANDS or not v["bands"][band]["n"]:
        raise ValueError("请选择非空观察组")
    item = history_item(summary)
    groups = v["bands"]
    g = groups[band]
    total = v["total"]
    net = total["net"]
    local = g["net"]
    opp = net * local < 0
    name = BANDS[band] + "组"
    common = ranking(groups)
    internal = ranking(groups, True)
    rec = record if record and record.get("question") == FIXED else None
    item["record"] = rec
    prefix = f"七期共同样本 {total['n']} 只，上涨家数从 {total['before']} 家变为 {total['after']} 家，{change(net)}。"
    compare = f"此前五期上涨 {BANDS[band]}的 {g['n']} 只股票中，上涨家数从 {g['before']} 家变为 {g['after']} 家，{change(local)}。"
    if opp:
        title = f"上涨家数{change(net)}，此前上涨 {name}却{change(local)}"
        question = f"整体{change(net)}，{name}怎么会{change(local)}？"
        answer = prefix + compare
    elif not net or not local:
        title = f"上涨家数整体{change(net)}，此前上涨 {name}{change(local)}"
        question = (
            "上涨家数持平的一组，里面的股票有没有变？" if not local else "整体持平，各组有哪些变化？"
        )
        answer = prefix + compare
    else:
        title = f"上涨家数{change(net)}，{leaders(common)}的变动幅度最大"
        question = f"按上涨家数和组内占比衡量，{leaders(common)}都排在首位吗？"
        answer = prefix + f"按此前五期上涨次数分组，{leaders(common)}的家数变化幅度最大。" + compare

        def status(n):
            return "超过半数" if n * 2 > g["n"] else "不足半数" if n * 2 < g["n"] else "恰好半数"

        before, after = status(g["before"]), status(g["after"])
        majority = f"{name}上涨股票" + (
            f"由{before}变为{after}" if before != after else f"两期均{after}"
        )
        if band in common and len(common) == 1:
            if before != after or common == internal:
                title = f"上涨家数{change(net)}，{majority}"
            elif after == "不足半数":
                title = f"{name}上涨不足半数，家数变化和占比变化各是哪一组最大？"
            else:
                title = f"上涨家数{change(net)}，{name}与{leaders(internal)}分别在哪项变化中居首？"
        answer += majority + "。"
        if common != internal:
            answer += f"但按组内占比衡量，变化幅度最大的是{leaders(internal)}。"
    if rec:
        answer = f"上期追踪 · {rec['label']}。今天重新分组后，" + answer
    pace = facts[f"history.{band}.rate"].display
    support = f"{name}中，{g['entered']} 只转涨，{g['exited']} 只退出上涨行列，相减后{change(local)}。组内上涨占比变化为 {pace}。"
    if g["held"] + g["neither"] > 0:
        support += f"另有 {g['held']} 只两期都涨，{g['neither']} 只两期都未涨。"
    split = split_text(v, band)
    check = split + f"换成各组自己的样本作分母，上涨占比变化幅度最大的是{leaders(internal)}。"
    if internal != common:
        check += "家数变化最大与组内占比变化最大，答案不同。"
    limit = bounds_text(v, band)
    if v["pair"]["net"] * net <= 0 and v["pair"]["net"] != net:
        limit += f"只要求末两期有记录时，整体上涨家数{change(v['pair']['net'])}，结论对样本范围敏感。"
    if g["n"] < 100:
        limit += "观察组不足 100 只，不能外推。"
    if not g["split_conflict"] and not opp:
        limit += f"前五期上涨 {BANDS[band]}只描述次数，无法据此判断累计涨幅。"
    next_check = f"下一期仍看这 {g['n']} 只股票，上涨家数与原整体" + (
        "还会反向变化吗？" if opp else "会出现反向变化吗？"
    )
    if local and net and not opp:
        if before != after:
            next_check = f"下一期这 {g['n']} 只股票中，上涨的还会{after}吗？原整体和这一组会继续同向吗？"
        elif g["held"] > g["entered"]:
            next_check = (
                f"下一期再看这 {g['held']} 只连续上涨的股票，有多少仍在上涨？原组与整体还同向吗？"
            )
        elif g["entered"] > g["exited"]:
            next_check = f"这次有 {g['entered']} 只转涨，下一期它们还能保持上涨吗？原组与整体还同向吗？"
        else:
            next_check = (
                f"本次退出上涨的 {g['exited']} 只股票中，下期有多少重新转涨？原组与整体还同向吗？"
            )
    if g["split_conflict"]:
        next_check += "两档的差别是否仍在，需分别复核。"
    mode = edits.get("mode") or (focus["mode"] if focus["primary"] == topic else "brief")
    if mode == "brief":
        limit = split + limit
    chart_keys = [f"history.{k}.{m}" for k in BANDS for m in ("n", "net", "rate")]
    rows = [
        [
            BANDS[k],
            facts[f"history.{k}.net"].display if h["n"] else "—",
            str(h["n"]),
            facts[f"history.{k}.rate"].display if h["n"] else "—",
        ]
        for k, h in groups.items()
    ]
    chart = dict(
        kind="history",
        deep=True,
        headers=["前五期上涨", "上涨家数净变动", "样本数", "组内占比变化"],
        rows=rows,
        keys=chart_keys,
        refs=[facts[k].fact_id for k in chart_keys],
        caption=f"{v['dates'][0]} 至 {v['dates'][4]} 分组，比较 {v['dates'][5]} 与 {v['dates'][6]}。括号内为样本数，零轴两侧为净减与净增。平盘计入未涨。",
    )
    i = 2 * list(BANDS).index(band)

    def section(role, text, parts):
        return claim(facts, role, text, [k for k in item["keys"] if k.split(".")[1] in parts])

    cs = [
        section("answer", answer, ["total", *BANDS]),
        section("support", support, [band]),
        section("check", check, [str(i), str(i + 1), *BANDS]),
        section("limit", limit, ["pair", "excluded", band, str(i), str(i + 1)]),
        section("next", next_check, [band, "total"]),
    ]
    out = dict(
        mode=mode,
        titles=[title, question],
        headings=("从转涨和退出看变化", "把相邻两档拆开"),
        chart=chart,
        claims=cs,
        refs=cs[0]["refs"],
    )
    r = author_checks(render_outline(item, facts, edits, out), edits)
    if edits.get("title") in out["titles"] and "标题" in r["pending"]:
        r["pending"].remove("标题")
    if edits.get("title") and edits["title"] not in out["titles"]:
        if any(word in edits["title"] for word in ("全部", "全市场", "必然", "普遍", "净增", "净减")):
            r["pending"].append("请核对自拟标题的范围及方向")
    r["blocks"].extend(f"观测 {i + 1} · {day} · {role} · {fp}" for i, day, role, _, fp in v["slots"])
    if rec:
        r["blocks"].append("原名单核对 · " + rec["label"])
    r["text"] = "\n\n".join(r["blocks"]) + "\n"
    r.update(
        claim=answer,
        counter=check + " " + limit,
        next_check=next_check,
        band=band,
        comparison=f"前五期上涨 {BANDS[band]} · " + bounds_text(v, band),
        cut=None,
        group=None,
        reader=r["text"].split("## 数据范围与复核")[0].strip(),
    )
    return r


def validate_issue(summary: dict, focus: dict, edits: dict, result: dict) -> None:
    if result != build_issue(summary, focus, edits):
        raise ValueError("文章与原始证据不一致")
