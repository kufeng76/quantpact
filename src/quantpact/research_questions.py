"""Only explicit, validated shortcuts may bypass the full analysis."""

import re
from datetime import datetime
from types import SimpleNamespace

from . import cross_stories, history_stories
from .common import ZONE
from .model import LLMService, ModelUnavailable
from .stories import DEEP, QUESTIONS, describe, evidence, rank_stories, turnover_answer, update_detail

BASIC = (
    "tail",
    "cells",
    "tail_mismatch",
    "overview",
    "trend",
    "amount",
    "ma20",
    "industry",
    "boards",
    "indices",
    "limits",
    "quality",
    "topics",
)
SUPPORTED = (*DEEP, *QUESTIONS, *BASIC, *cross_stories.ASK, *history_stories.ASK)
UNSUPPORTED = "请询问所选日期的市场统计、板块或选题。暂不支持预测、个股建议或指定其他日期。"


def route(body: dict) -> str:
    key = body.get("preset")
    if key and (not isinstance(key, str) or key not in SUPPORTED):
        return "reject"
    return "boards" if key == "boards" else "full"


def answer(s, key):
    if key in ("tail", "cells", "tail_mismatch"):
        return turnover_answer(s, key)
    if key in DEEP:
        view = update_detail(s, DEEP[key])
        return view["summary"] + view["limit"] if view else s["depth"][DEEP[key]]["reason"]
    if key in QUESTIONS:
        story = describe(s, key)
        return (story["summary"] + story["limit"]) if story else s["lenses"][key]["reason"]
    previous = s.get("previous")
    if key == "overview":
        summary = (
            f"沪深 A 股有日线的 {s['n']} 只股票中，{s['up']} 只上涨、{s['down']} 只下跌、"
            f"{s['flat']} 只平盘，上涨占比 {s['ratio']:.2f}%。"
        )
        if previous:
            summary += (
                f"相比 {previous['day']} 的 {previous['ratio']:.2f}%，"
                f"变动 {s['actual_delta']:+.2f} 个百分点。"
            )
        return summary
    if key == "trend":
        recent = s["history"][-5:]
        return (
            f"最近 {len(recent)} 个观测日的上涨占比依次为 "
            + "、".join(f"{r['day'][5:]} {r['ratio']:.2f}%（{r['up']}/{r['n']}）" for r in recent)
            + "。"
        )
    if key == "amount":
        text = f"样本成交额合计 {s['amount']} 亿元。"
        if previous:
            text += f"上一观测日为 {previous['amount']} 亿元，两期样本数量可能不同。"
        return text
    if key == "ma20":
        if not s["eligible"]:
            return "缺少连续 20 个观测日的合格样本，无法计算均线。"
        return (
            f"连续 20 期有日线的 {s['eligible']} 只股票中，{s['ma']} 只收盘站上未复权 MA20，"
            f"占 {s['ma'] / s['eligible']:.2%}。除权除息可能影响比较。"
        )
    if key == "industry" and s["sectors"]:
        return (
            f"在取得的 {len(s['sectors'])} 个中证行业指数中，涨跌幅居前的是 "
            + "、".join(f"{g['name']} {g['change']}" for g in s["sectors"][:3])
            + "。"
        )
    if key in ("boards", "industry"):
        groups = s["boards" if key == "boards" else "industries"]
        if not groups:
            return "暂无可用的行业分类，本批次只能比较交易板块。"
        label = "交易板块" if key == "boards" else "行业（按采集时分类）"
        return (
            label
            + "按样本等权平均涨跌幅排序，前列为 "
            + "、".join(f"{g['name']} {g['change']:+.2f}%（{g['n']} 只）" for g in groups[:4])
            + "。"
        )
    if key == "limits":
        if s["limits"] is None:
            return "未取得覆盖样本的涨跌停价格，不能推算涨跌停家数。"
        return f"收盘触及涨停价 {s['limits'][0]} 只，触及跌停价 {s['limits'][1]} 只。"
    if key == "indices":
        return (
            "；".join(f"{i['name']} {i['close']} 点（{i['change']}）" for i in s["indices"])
            or "本日暂无可用指数日线。"
        )
    if key == "quality":
        return (
            f"与当前目录相交 {s['coverage'].matched} 只，目录有而日线未见 {s['coverage'].missing} 只，"
            f"日线额外 {s['coverage'].extra} 只。目录含历史条目，无法据此认定停牌或缺报。"
        )
    if key == "topics":
        return (
            " ".join(item["trigger"] + " · " + item["title"] for item in rank_stories(s))
            or "可比较样本不足。"
        )
    raise ValueError("不支持该题目")


def topics(s):
    return {item["key"]: item["title"] for item in rank_stories(s)}


async def classify(text, s, model=None):
    if re.search(
        r"\d{1,2}\s*[-./月]\s*\d{1,2}|[零一二三四五六七八九十\d]+月|上个?月|前天|前日|上期(?!新?转涨)|上个交易日|(?<!近)\d+日",
        re.sub(r"\d+\.\d+\s*[%％]", "", text),
    ):
        return None, "日期不一致"
    if re.search("今天|今日", text) and s["day"] != str(datetime.now(ZONE).date()):
        return None, "日期不一致"
    if re.search(
        r"预测|推荐(?!.*选题)|买入|卖出|明天|明日|下周|指令|密钥|持仓|自选|个股|\d{4}[-年]|昨日|昨天|上周",
        text,
    ):
        return None, "范围检查"
    if re.search("拆开后|拆组|上涨次数|此前涨过|缺少记录|[多少]出.*家从哪", text):
        return (
            "history_bounds" if "缺" in text else "history_split" if "拆" in text else "history_flow"
        ), "分组核对"
    for pattern, key in [
        ("相加|重叠|交集|增额.*中.*多少|减额.*中.*多少", "cross_overlap"),
        ("换成.*[%％]|三档", "cross_threshold"),
        ("哪组|组内|哪些.*组|去掉.*[%％]|剔除.*[%％]", "cross_rest"),
        ("选题|文章", "topics"),
        ("剔除|去掉.*增额|去掉.*减额", "tail"),
        ("连续上涨.*成交|持续上涨.*成交", "cells"),
        ("续涨|上期新?转涨|转涨.*(还|继续)", "followup"),
        ("板块.*(贡献|拉低|拉高|影响|拖累)|贡献.*板块", "impact"),
        ("成交.*(多数|普遍|集中|增减家数)|多少.*放量", "dispersion"),
        ("转涨|持续上涨|连续上涨|退出上涨", "breadth"),
        ("(板块|均值).*?(最广|上涨面|中位数|上涨占比)|板块分化", "board"),
        ("量价|(放量|缩量|成交).*?(同步|背离|上涨|反向)|上涨.*?成交", "volume"),
        ("涨停|跌停", "limits"),
        ("行业", "industry"),
        ("板块|风格", "boards"),
        ("指数|上证|沪深300", "indices"),
        ("成交|放量|缩量", "amount"),
        ("近五|近5|五日|5日", "trend"),
        ("均线|MA20", "ma20"),
        ("完整|质量|缺失", "quality"),
    ]:
        if re.search(pattern, text, re.I):
            if key == "tail" and s["turnover"]["ready"]:
                direction = s["turnover"]["pattern"]["direction"]
                if ("增额" in text and direction < 0) or ("减额" in text and direction > 0):
                    return "tail_mismatch", "指标匹配"
            return key, "指标匹配"
    try:
        model = model or LLMService()
        intent = await model.classify(text, SimpleNamespace(selected=s["day"], metric=None))
        if intent.date_ref == "today" and s["day"] != str(datetime.now(ZONE).date()):
            return None, "日期不一致"
        if intent.date_ref not in ("anchor", "selected", "today"):
            return None, model.label
        key = dict(ma20="ma20", eligible="ma20", quality="quality").get(intent.intent)
        if intent.intent in ("overview", "traded", "up", "down", "flat"):
            key = "trend" if intent.window == 5 else "overview"
        return key, model.label
    except ModelUnavailable:
        return ("overview" if re.search("复盘|概览|涨跌|上涨|下跌|平盘|市场表现", text) else None), "离线规则"


def _history_answer(s, key, body):
    band = body.get("band")
    question = body.get("question", "")
    if not isinstance(question, str):
        raise ValueError("问题格式无效")
    result = history_stories.history_answer(s, key, band)
    n = s["history_groups"]["bands"][band]["net"]
    claim = re.search(r"(多出|少了|净增|净减|减少|增加)的?\s*(\d+)\s*家", question)
    if claim and int(claim[2]) * (-1 if claim[1] in ("少了", "净减", "减少") else 1) != n:
        raise ValueError("所问变化与观察组不符，请先核对上涨家数。")
    return result


def response(s, key, route, body):
    if not isinstance(key, str) or key not in SUPPORTED:
        raise ValueError(UNSUPPORTED)
    if key in history_stories.ASK:
        return _history_answer(s, key, body)
    if key in cross_stories.ASK:
        return cross_stories.query(s, key, body)
    if key in ("tail", "cells", "tail_mismatch"):
        view = s["turnover"]
        return dict(
            text=answer(s, key),
            topic="volume" if view["ready"] else None,
            facts=evidence(s, view["keys"]),
            source=f"{s['day']} · 共同名单 · {route} · {s['digest'][:12]}",
        )
    if key in DEEP:
        topic = DEEP[key]
        detail = update_detail(s, topic)
        return dict(
            text=answer(s, key),
            topic=topic if detail else None,
            facts=evidence(s, s["depth"][topic]["keys"]) if detail else [],
            source=f"{s['day']} · 当前批次回算 · {route} · {s['digest'][:12]}",
        )
    if key == "topics" and "decision" in s:
        decision = s["decision"]
        names = {
            "history": "前五期上涨次数",
            "volume": "成交结构",
            "breadth": "续涨回访",
            "board": "板块贡献",
        }
        text = "暂缓推荐主稿"
        if decision["primary"]:
            text = (
                ("深度主稿" if decision["mode"] == "deep" else "常规简报")
                + " · "
                + names[decision["primary"]]
                + "。"
                + decision["comparison"]
            )
        return dict(text=text, source=f"{s['day']} · {s['digest'][:12]}")
    if key == "topics" and "updates" in s:
        return dict(
            text=" ".join(i["trigger"] + " · " + i["title"] for i in s["updates"]) or "缺少对照",
            source=f"{s['day']} · {s['digest'][:12]}",
        )
    story = describe(s, key) if key in QUESTIONS else None
    return dict(
        text=answer(s, key),
        topic=key if story else None,
        facts=evidence(s, story["keys"]) if story else [],
        source=f"{s['day']} · 沪深日线样本 · {route} · 批次 {s['digest'][:12]}",
    )
