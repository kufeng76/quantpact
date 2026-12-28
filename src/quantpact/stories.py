"""Deterministic research questions and the evidence they depend on."""

from dataclasses import asdict

QUESTIONS = {
    "breadth": "有多少是刚转涨的？",
    "board": "均值第一的板块上涨面也最广吗？",
    "volume": "成交额和上涨面同步吗？",
}


def evidence(s, keys):
    facts = s["facts"]
    if any(k not in facts or facts[k].digest != s["digest"] or facts[k].day != s["day"] for k in keys):
        raise ValueError("证据缺失或版本不一致")
    return [asdict(facts[key]) for key in dict.fromkeys(keys)]


def describe(s, key):
    lens = s["lenses"][key]
    if not lens["ready"]:
        return None
    f = s["facts"]

    def v(k):
        return f[k].display

    keys = list(lens["keys"])
    if key == "breadth":
        delta = f["delta"].raw
        signal = abs(delta) >= 10
        count = 1 + int(bool(f["common5"].raw))
        title = "共同样本中，" + (
            "上涨面扩大，新增力量来自哪里？"
            if delta > 0
            else (
                "上涨面收窄，多少只股票退出上涨行列？"
                if delta < 0
                else "上涨家数没变，还是原来那批股票吗？"
            )
        )
        line = (
            f"两期共同样本 {v('common2')}，未涨转涨 {v('new')}，持续上涨 {v('held')}，"
            f"退出上涨 {v('lost')}。上涨占比变化 {v('delta')}。"
        )
        limit = "未涨含平盘和下跌。两期变化无法证明趋势延续。"
        trigger = "上涨占比变动至少 10 个百分点"
        for d in f.dates[-5:]:
            keys.append("ratio." + d)
    elif key == "board":
        names = lens["leaders"]
        mean, share = ("、".join(names[k]) for k in ("mean", "share"))
        signal = mean != share
        count = 2
        title = "涨幅和上涨面，为什么两份排名不同？" if signal else "涨幅与上涨面领跑者一致，中位数呢？"
        line = (
            f"等权均值居首的是{mean}（{v('mean.' + names['mean'][0])}），"
            f"上涨面最广的是{share}（{v('share.' + names['share'][0])}）。"
            f"中位数居首的是{'、'.join(names['median'])}。"
        )
        limit = "均值容易受极端涨跌幅影响，板块内每只股票按相同权重计算。"
        trigger = "均值与上涨占比领跑名单不同"
    else:
        direction = lens["direction"]
        signal = direction == "反向"
        count = sum(not f[f"amount.median{k}"].reason for k in (5, 20))
        title = (
            "成交额和上涨面走向相反，哪一项在回落？" if signal else "成交额与上涨面，这次走得一致吗？"
        )
        label = "至少一项持平" if direction == "持平" else "两者" + direction + "变化"
        line = (
            f"共同样本 {v('common2')}，成交额变化 {v('amount.diff')}，"
            f"上涨占比变化 {v('delta')}，{label}。"
        )
        limit = "成交额衡量交易规模，不能据此判断资金净流入。"
        trigger = "成交额与上涨占比反向"
        for d in f.dates[-20:]:
            keys.extend(["ratio." + d, "amount." + d])
    evidence(s, keys)
    return dict(
        key=key,
        day=f.day,
        digest=f.digest,
        lens=lens,
        signal=signal,
        count=count,
        title=title,
        summary=line,
        limit=limit,
        question=QUESTIONS[key],
        keys=keys,
        trigger=trigger if signal else "常规复盘",
    )


def rank_stories(s):
    stories = [describe(s, k) for k in QUESTIONS]
    return sorted((x for x in stories if x), key=lambda x: (not x["signal"], -x["count"], x["key"]))


DEEP = {"followup": "breadth", "impact": "board", "dispersion": "volume"}
PROMPTS = {
    "followup": "上期转涨的股票现在还有多少在涨？",
    "impact": "哪个板块影响上涨面最大？",
    "dispersion": "成交额变化是多数股票共同推动的吗？",
}


def update_detail(summary, key):
    f = summary["facts"]
    view = summary["depth"][key]
    if not view["ready"]:
        return None

    def v(k):
        return f[k].display

    if key == "breadth":
        new = "cohort.new."
        held = "cohort.held."
        gap = f["cohort.gap"].raw
        title = (
            "缺记录会改变两组的续涨排名吗？"
            if view["uncertain"]
            else "新转涨的股票，下一期有多少还在涨？"
            if f[new + "rate"].raw < 50
            else "过半新转涨股票保持上涨，延续性如何？"
            if f[new + "rate"].raw > 50
            else "新转涨股票有一半续涨，另一组呢？"
        )
        if gap > 0 and not view["uncertain"]:
            title = "新转涨组的续涨比例更高，差距有多大？"
        line = (
            f"上期新转涨 {v(new + 'total')}，后一期有记录的 {v(new + 'observed')} 中，"
            f"{v(new + 'continued')} 继续上涨，占 {v(new + 'rate')}。前两期连续上涨组的续涨比例为 {v(held + 'rate')}。"
        )
        line += f"两组相差 {v('cohort.gap')}。"
        if view["uncertain"]:
            line += "缺失样本可能改变排序。"
        limit = "同一只股票可出现在不同窗口。各组构成不同，不能据此推断下一期表现。"
        headers = ["前两期", "续涨比例", "原数", "续涨", "未涨", "未见"]
        rows = [
            [label] + [v(p + k) for k in ("rate", "total", "continued", "other", "missing")]
            for p, label in [(new, "新转涨"), (held, "连续涨")]
        ]
        caption = "两组按后一期有记录的股票计算续涨比例，未见记录单列。"
    elif key == "board":
        names = view["names"]
        lead = "、".join(view["leaders"])
        if f["net"].raw == 0:
            title = "上涨家数没变，各板块也没变吗？"
        else:
            title = f"上涨面{'收窄' if f['net'].raw < 0 else '扩大'}，{lead}的影响有多大？"
        line = (
            f"共同样本 {v('common2')}，上涨家数变化 {v('net')}。"
            f"{lead}的净变化绝对值居前，其中{names[0]}为 {v('net.' + names[0])}，"
            f"对整体上涨面的贡献为 {v('impact.' + names[0])}。"
        )
        negatives = [k for k in names if f["net." + k].raw < 0]
        line += (
            "拉低上涨占比的板块有" + "、".join(negatives) + "。"
            if negatives
            else "没有板块拉低上涨占比。"
        )
        limit = "贡献按全体共同样本计算，板块内部变化按板块自己的共同样本计算。"
        headers = ["交易板块", "整体贡献", "内部变化", "净增", "样本数"]
        rows = [
            [k, v("impact." + k), v("internal." + k), v("net." + k), str(f["net." + k].denominator)]
            for k in names
        ]
        caption = "各板块贡献按未舍入数相加，得到整体变化 " + v("delta") + "。"
    else:
        diff = f["amount.diff"].raw
        name = view["names"][0]
        title = (
            "成交额" + ("增加" if diff > 0 else "减少") + "，多数股票却走向另一边？"
            if view["divergent"]
            else f"{name}成交变化最突出，其他板块呢？"
        )
        line = (
            f"两期共同样本成交额变化 {v('amount.diff')}，其中成交额增加的占 {v('cash.share')}，"
            f"个股成交额变化中位数为 {v('cash.median')}。"
        )
        limit = "成交额衡量交易规模。涨跌方向和资金流向均不能由成交额单独判断。"
        headers = ["交易板块", "成交额变化", "样本数"]
        rows = [[k, v("money." + k), str(f["money." + k].denominator)] for k in view["names"]]
        caption = f"成交额增加 {v('cash.up')}、减少 {v('cash.down')}、持平 {v('cash.flat')}。按金额变化绝对值排列。{name}变化 {v('money.' + name)}，各板块净额可相互抵消。"
    return dict(
        title=title,
        summary=line,
        limit=limit,
        chart=dict(
            kind=key,
            deep=True,
            headers=headers,
            rows=rows,
            caption=caption,
            participation=[
                [label, v("cash." + field)]
                for label, field in (("增加", "up"), ("减少", "down"), ("持平", "flat"))
            ]
            if key == "volume"
            else [],
        ),
    )


def comparison(key, previous, current):
    if not previous or not current:
        return "上期缺少同口径对照"

    def describe_signal(sig):
        direction = {1: "增加", -1: "减少", 0: "持平"}
        if key == "board":
            return (
                "上涨家数" + direction[sig[0]] + "，贡献幅度居前的是" + "、".join(k for k, _ in sig[1])
            )
        if key == "volume":
            return (
                "成交总额"
                + direction[sig[0]]
                + "，"
                + {1: "增加家数过半", -1: "减少家数过半", 0: "增减均未过半"}[sig[1]]
                + "，上涨家数"
                + direction[sig[2]]
            )
        return (
            {1: "续涨过半", -1: "续涨不足半数", 0: "续涨一半"}[sig[0]]
            + "，"
            + {1: "高于近期中位数", -1: "低于近期中位数", 0: "等于近期中位数", None: "近期基准暂缺"}[
                sig[1]
            ]
        )

    return "上期" + describe_signal(previous) + "。本期" + describe_signal(current) + "。"


def rank_updates(summary, prior, tracked):
    depth = summary["depth"]
    results = []
    for item in rank_stories(summary):
        key = item["key"]
        view = depth[key]
        detail = update_detail(summary, key)
        ask = next(name for name, value in DEEP.items() if value == key)
        record = next(
            (
                r
                for r in tracked
                if key == "breadth"
                and r.get("question", "continuation") == "continuation"
                and r.get("target") == summary["day"]
                and r.get("current") == summary["digest"]
                and r["status"] == "resolved"
                and r["live"]
            ),
            None,
        )
        recent = [r["signature"].get(key) for r in prior[-5:]]
        now = depth.get("signature", {}).get(key)
        yesterday = recent[-1] if recent else None
        priority, reason = 0, "暂缺足够对照" if not detail else "没有新的方向或结构变化"
        if detail:
            item["optional"] = [k for k in item["keys"] if k not in view["keys"]]
            item.update(detail, keys=view["keys"], question=PROMPTS[ask], ask=ask)
            if record:
                priority, reason = 3, "上期留题已有结果"
            elif (
                yesterday
                and now != yesterday
                and not (key == "breadth" and yesterday[0] == now[0] and None in (yesterday[1], now[1]))
            ):
                priority = 2
                reason = {
                    "board": "主导板块或贡献方向变化",
                    "breadth": "续涨比例跨过半数或近期中位数",
                    "volume": "成交、家数或上涨面方向变化",
                }[key]
            elif view.get("divergent") and not yesterday:
                priority, reason = 1, "总额与增减家数方向相反"
            else:
                ratio = f"近 {len(recent)} 期已有 {recent.count(now)} 期呈现同类结构"
                reason = ratio if yesterday else "缺少上一期可比结构"
        else:
            item["ask"] = key
            reason = view["reason"] + "，仅提供基础复盘"
        evidence(summary, item["keys"])
        item.update(
            comparison=comparison(key, yesterday, now) if detail else reason,
            deep=bool(detail),
            priority=priority,
            reason=reason,
            record=record,
            signal=bool(priority),
            trigger=reason if priority else "常规简报",
            count=sum(not summary["facts"][k].reason for k in item["keys"]),
        )
        item["gap"] = (
            {
                "breadth": "缺少后一期日线，尚不能判断本期新转涨组能否延续。",
                "volume": "成交额只能衡量规模，不能识别资金去向。",
                "board": "须再核对板块内部分布，贡献大小也受板块样本数影响。",
            }[key]
            if detail
            else view["reason"]
        )
        if detail:
            item["view"] = view
            item["binding"] = {k: summary["facts"][k] for k in item["keys"]}
        results.append(item)
    return sorted(results, key=lambda x: (-x["priority"], -x["count"], x["key"]))


def turnover_answer(summary, key):
    view = summary["turnover"]
    if not view["ready"]:
        return view["reason"]
    f = summary["facts"]
    intro = f"两期共同样本 {f['common2'].display}，成交额净变化 {f['amount.diff'].display}。"
    if key == "tail_mismatch":
        return intro + "问题所指方向不适用。工作台按净额方向剔除，请核对当日增减方向。"
    if key == "cells":
        return (
            intro
            + f"持续上涨组 {f['held'].display}，成交额净变化 {f['cell.held.net'].display}，其中成交额增加 {f['cell.held.up'].display}。分组不能说明因果。"
        )
    if not view["pattern"]["direction"]:
        return intro + "总额持平，同向剔除不适用。"
    lines = []
    for t in view["tails"]:
        p = "tail." + t["code"] + "."
        lines.append(
            f"{t['label']} 档剔除 {f[p + 'removed'].display}后，"
            + (f"剩余 {f[p + 'rest'].display}" if not f[p + "rest"].reason else "无剩余样本")
        )
    return intro + f"按{view['direction']}绝对值降序，临界并列全取。" + "；".join(lines) + "。"


def daily_lead(summary: dict, updates: list, recent: list) -> dict:
    view = summary["turnover"]
    out = dict(primary=None, alternatives=[], mode="hold", reasons={}, comparison="", record=None)
    if not updates or not view["ready"]:
        return out
    recent = [x for x in recent if x["day"] < summary["day"]][-5:]
    prev = recent[-1]["pattern"] if recent and recent[-1]["day"] == summary["facts"].dates[-2] else None
    now = view["pattern"]
    ranked = []
    records = {}
    signatures = summary["depth"]["prior"]
    before = signatures[-1]["signature"] if signatures else {}
    after = summary["depth"].get("signature", {})

    def mismatch(sig):
        return bool(sig.get("board")) and tuple(k for k, _ in sig["board"][1]) != sig["inside"]

    for x in updates:
        key = x["key"]
        priority = 0
        why = x["reason"]
        record = next(
            (
                r
                for r in summary.get("tracked", [])
                if r["status"] == "resolved"
                and r.get("target") == summary["day"]
                and r.get("current") == summary["digest"]
                and r.get("live")
                and key == ("volume" if r.get("question") == "turnover_tail_v1" else "breadth")
            ),
            None,
        )
        comparable = x["deep"] and (key != "volume" or "na" not in now["states"])
        if comparable and record:
            priority, why = 4, "已有可核对的上期留题"
            records[key] = record
        elif comparable and prev:
            if key == "volume" and "na" not in prev["states"] and now["states"] != prev["states"]:
                priority, why = 3, "剔除后的方向判断发生变化"
            elif key == "board" and before.get("board") and mismatch(before) != mismatch(after):
                priority, why = 2, "整体贡献与板块内部变化的排名关系改变"
            elif (
                key == "volume"
                and after.get("volume")
                and before.get("volume")
                and after["volume"][0] * after["volume"][1] < 0
                and before["volume"][0] * before["volume"][1] >= 0
            ):
                priority, why = 2, "成交总额和多数股票首次出现反差"
            elif (
                x["signal"]
                and not x["record"]
                and (key != "board" or (before.get("board") and before["board"][0] != after["board"][0]))
            ):
                priority, why = 1, x["trigger"]
        if not priority and x["deep"]:
            why = "缺少完整对照" if not comparable or not prev else "没有新的方向变化"
        out["reasons"][key] = why
        counts = {
            "breadth": 1
            + sum(
                not summary["facts"][k].reason for k in ("prior5", "prior20") if k in summary["facts"]
            ),
            "board": 2,
            "volume": 1 + sum(not summary["facts"][k].reason for k in view["history"].values()),
        }
        ranked.append((-priority, -int(comparable), -counts[key], key))
    ranked.sort()
    first = ranked[0][-1]
    chosen = next(x for x in updates if x["key"] == first)
    out.update(
        primary=first,
        alternatives=[r[-1] for r in ranked[1:]],
        mode="deep" if ranked[0][0] else "brief",
        comparison=chosen["comparison"],
        record=records.get(first),
    )
    if first == "volume":
        labels = dict(same="同向", reverse="反向", zero="归零", na="不可比")

        def describe(p):
            return "、".join(labels[k] for k in p["states"])

        out["comparison"] = (
            "按 0.5%、1%、2% 三档，"
            + ("上期" + describe(prev) + "，" if prev else "")
            + "本期"
            + describe(now)
            + "。"
        )
        out["comparison"] += (
            f"近 {len(recent)} 期中有 {sum(x['pattern'] == now for x in recent)} 期同类。"
        )
    return out
