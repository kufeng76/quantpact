"""Question selection and evidence for joint price/turnover research."""

import re
from .lenses import STATES
from .cross_section import precise_view
from .stories import daily_lead, rank_updates, evidence
from .turnover import CUTS

LABELS = {k: v for k, _, v in CUTS}
ASK = ("cross_overlap", "cross_rest", "cross_threshold")
QUESTIONS = dict(
    volume="去掉同一批股票，整体和组内方向一致吗？",
    board="换个分母，板块首位还一样吗？",
    breadth="新转涨组的续涨表现更强吗？",
)
COUNTERS = dict(
    volume="固定观察组，比较剔除 0.5%、1%、2% 后的净变化。",
    board="对照板块内部与全体共同样本的变化。",
    breadth="比较两组缺失记录全涨或全未涨时的边界。",
)


def choose_focus(summary: dict, prior: list, tracked: list) -> dict:
    legacy = [
        r for r in tracked if r.get("question", "continuation") in ("continuation", "turnover_tail_v1")
    ]
    items = rank_updates(summary, summary["depth"]["prior"], legacy)
    decision = daily_lead(dict(summary, tracked=legacy), items, summary["turnover"]["prior"])
    decision.update(question="", claim="", counter="")
    if not decision["primary"]:
        return decision
    v = summary["cross"]
    recent = [x for x in prior if x["day"] < summary["day"]][-5:]
    last = (
        recent[-1]["signature"] if recent and recent[-1]["day"] == summary["facts"].dates[-2] else None
    )
    now = v.get("signature")
    record = next(
        (
            r
            for r in tracked
            if r.get("live")
            and r.get("current") == summary["digest"]
            and r.get("target") == summary["day"]
            and r.get("status") == "resolved"
            and r.get("question") == "cross_group_v1"
        ),
        None,
    )
    reason = ""
    if record and now and any(x["key"] == "volume" and x["deep"] for x in items):
        decision.update(record=record)
        reason = "上期观察组已有回访结果"
    elif (
        not decision["record"]
        and now
        and now["group"]
        and last
        and last["group"]
        and "na" not in now["states"] + last["states"]
    ):
        if last["opposite"][1] != now["opposite"][1]:
            reason = "主档下，整体与各期最大组的方向关系改变"
        elif last["states"] != now["states"]:
            reason = "三档剔除的方向判断改变"
    if reason:
        decision.update(
            primary="volume", mode="deep", alternatives=[x["key"] for x in items if x["key"] != "volume"]
        )
        decision["reasons"]["volume"] = reason
    elif not decision["record"] and (
        not recent or decision["primary"] == "volume" and (not now or not now["group"] or not last)
    ):
        decision["mode"] = "brief"
        decision["reasons"][decision["primary"]] = "缺少唯一观察组或可比上期，先看简报"
    if decision["primary"] == "volume" and v["ready"]:
        group = (decision["record"] or {}).get("group") or v["default"]
        if not group or not summary["facts"][f"cross.main.{group}.rest.n"].raw:
            decision["mode"] = "brief"
            decision["reasons"]["volume"] = "主档缺少可比较的唯一观察组"
    k = decision["primary"]
    if k == "volume" and now:
        n = sum(
            all(x["signature"].get(a) == now[a] for a in ("direction", "states", "opposite", "groups"))
            for x in recent
            if x["signature"]
        )
        decision["comparison"] = f"此前 {len(recent)} 期中有 {n} 期呈现相同方向与组内对照。"
    decision.update(question=QUESTIONS[k], claim=decision["reasons"][k], counter=COUNTERS[k])
    return decision


def scope(s, body):
    v = s["cross"]
    if not v["ready"]:
        raise ValueError(v["reason"])
    text = body.get("question", "")
    if not isinstance(text, str):
        raise ValueError("问题格式无效")
    cut = body.get("cut") or "main"
    group = body.get("group") or v["default"]
    if (
        not isinstance(cut, str)
        or cut not in LABELS
        or (group is not None and (not isinstance(group, str) or group not in STATES))
    ):
        raise ValueError("请选择有效档位和观察组")
    vals = re.findall(r"(\d+(?:\.\d+)?)\s*[%％]", text)
    if vals:
        if len(vals) != 1 or vals[0] + "%" not in LABELS.values():
            raise ValueError("请选择一个档位，支持 0.5%、1%、2%")
        cut = next(k for k, label in LABELS.items() if label == vals[0] + "%")
    mentions = [k for k, vv in STATES.items() if vv in text.replace("连续上涨", "持续上涨")]
    if len(mentions) > 1:
        raise ValueError("请一次选择一个观察组")
    if mentions:
        group = mentions[0]
    if ("增额" in text and v["direction"] != "增额") or ("减额" in text and v["direction"] != "减额"):
        raise ValueError(f"当日按{v['direction']}剔除，问题方向不适用")
    return cut, group


def query(s, key, body):
    s = precise_view(s)
    cut, g = scope(s, body)
    v = s["cross"]
    if not g:
        raise ValueError("最大组并列，请明确选择观察组")
    f = s["facts"]
    p = f"cross.{cut}.{g}."
    keys = [
        "common2",
        "amount.diff",
        g,
        "cell." + g + ".net",
        "tail." + cut + ".removed",
        "tail." + cut + ".rest",
    ]
    keys.extend(k for k in v["keys"] if k.startswith(p))

    def val(k):
        return f[k].display

    t = f"共同样本 {val('common2')}，按{v['direction']}前 {LABELS[cut]} 统一剔除 {val('tail.' + cut + '.removed')}。"
    if key == "cross_overlap":
        t += (
            f"{STATES[g]}共 {val(g)}，其中入选 {val(p + 'head.n')}，成交额净变化 {val(p + 'head.net')}。"
        )
        t += "两份金额不能直接相加，会重复计算。" if f[p + "head.n"].raw else "本档没有重叠。"
    elif key == "cross_rest":
        for group, label in STATES.items():
            prefix = f"cross.{cut}.{group}.rest."
            keys.extend([prefix + "net", prefix + "n"])
            t += (
                label
                + (
                    "余 " + val(prefix + "n") + "，净变化 " + val(prefix + "net")
                    if f[prefix + "n"].raw
                    else "无剩余样本"
                )
                + "。"
            )
    else:
        for c, cut_label in LABELS.items():
            prefix = f"cross.{c}.{g}.rest."
            keys.extend(["tail." + c + ".rest", "tail." + c + ".removed", prefix + "n", prefix + "net"])
            t += (
                f"{cut_label} 档剔除 {val('tail.' + c + '.removed')}，剩余整体净变化 {val('tail.' + c + '.rest')}，{STATES[g]}"
                + (
                    f"余 {val(prefix + 'n')}，净变化 {val(prefix + 'net')}"
                    if f[prefix + "n"].raw
                    else "无剩余样本"
                )
                + "。"
            )
    return dict(
        text=t,
        cut=cut,
        group=g,
        topic="volume",
        facts=evidence(s, keys),
        source=f"{s['day']} · 两期共同样本 · 规则核对 · {s['digest'][:12]}",
    )
