"""Bound, edition-specific observations. Keep the research outline and all its sources intact."""
from dataclasses import replace
from fractions import Fraction
from statistics import median

from .daily_findings import _counts, _display
from .daily_layout import PAIR_READING, _readings
from .daily_story import story


PAIR_FACTS = "{{read:plan:common_count}}，{{read:plan:common_cash}}，{{read:plan:common_up_share}}。"


def _range(rates):
    """Compare the two distances using exact daily fractions, never rounded chart labels."""
    low, centre, high = min(rates), median(rates), max(rates)
    if low == high:
        return ("按未舍入的上涨占比排序，窗口最低值", "与中位数相等", f"最高值也与中位数相等，{len(rates)}期的占比完全相同")
    left, right = _display(100*(centre-low), "个百分点"), _display(100*(high-centre), "个百分点")
    return ("按未舍入的上涨占比计算，窗口最低值",
            "与中位数重合" if low == centre else f"比中位数低{left}",
            "最高值与中位数重合" if high == centre else f"最高值比中位数高{right}")


def _streak(evidence, f, ids):
    length, gaps, total, observed = (int(f[k].value) for k in ("streak", "gaps", "events", "observed"))
    last = f["streak"]
    span = (f"从末期往前数至{last.comparison}，连续{length}期达标" if length > 1 else
            "从末期往前数，连续达标的记录只有末期这1期" if length else
            "末期未达标，末尾连续达标期数为0")
    period = f"{f[ids[0]].as_of}至{last.as_of}"
    breaks = (f"有{gaps}对相邻观测跨过已知空日，遇到这样的间隔就停止倒数" if gaps else
              "相邻有效观测之间没有已知空日")
    cut = ("有效观测期数为奇数，按时间顺序平分时多出的1期归入后段" if len(ids) % 2 else
           "两段按有效观测期数平分，日期间隔长短不改变各期权重")
    low, centre, high = _range([Fraction(*_counts(f[k])) for k in ids])
    check = next(c.detail for c in evidence.checks if c.id == "counterexamples")
    hits = check.partition("的日期为")[2].removesuffix("。")
    if observed:
        if hits == "未发现":
            search = "这些可核对的达标日，紧接着的一期都仍有超过半数的股票收涨。"
        else:
            dates = hits.split("、")
            search = (f"可核对的配对中有{len(dates)}次达标后紧接着的一期未达标，"
                      f"最近一次中断前的达标日是{dates[-1]}。")
    elif total:
        excluded = total - int(length > 0)
        if not excluded:
            search = "这次达标发生在末期，窗口内没有达标后的下一期可核对。"
        else:
            end = "另1次达标落在末期，窗口内没有下一期。" if length else ""
            search = f"{excluded}次达标与其下一期之间隔着已知空日，不能据此判断接续。{end}"
    else:
        search = "全窗找不到达标日作为起点，无法计算达标后下一期仍达标的比例。"
    return {"streak": "收涨家数严格过半才算达标。" + span, "gaps": f"{period}，{breaks}", "contrast": cut + "。",
            "window_min": low, "window_median": centre, "window_max": high, "counterexamples": search}


def references(evidence):
    recipe = evidence.topic.recipe
    if recipe not in ("volume_breadth", "breadth_streak") or not any(c.id == "contrast" for c in evidence.checks):
        return {}
    try:
        # The matched-list guard checks dates, membership, counts and both cash endpoints.
        story(evidence)
        lines = {s.id: s.fact_ids for s in evidence.series}
        checked = _readings(evidence, lines)
        facts = {f.id: f for f in evidence.facts if f.status == "verified"}
        if recipe == "volume_breadth":
            if "pair:common_count" not in checked:
                return {}
            n = facts["common_count"]
            step = _display(Fraction(100, int(n.value)), "个百分点")
            values = {"common_count": f"{n.comparison}和{n.as_of}的沪深样本名单相同",
                      "common_cash": "两日成交额之差不含成员进出带来的金额",
                      "common_up_share": f"在这份名单上，收涨家数相差1只就对应上涨占比相差{step}"}
        else:
            values = _streak(evidence, facts, lines["daily_breadth"])
        return {"read:plan:" + k: v for k, v in values.items()}
    except (ValueError, KeyError, TypeError, ArithmeticError, StopIteration):
        return {}


def arrange(evidence, plans):
    first, middle, last = plans
    if evidence.topic.recipe == "volume_breadth" and middle.facts == PAIR_READING:
        middle = replace(middle, facts=PAIR_FACTS, supplied="两日名单相同、总额差的范围和收涨家数与占比间的换算")
    if evidence.topic.recipe == "breadth_streak":
        first = replace(first, facts="{{read:up_share}}。{{read:plan:streak}}。{{read:plan:gaps}}。")
        middle = replace(middle, facts="{{read:first_half_share}}。{{read:last_half_share}}。{{read:plan:contrast}}",
                         supplied="前后段起止日、期数、达标频率与分段方式")
        common = "same:common_up_share" if "{{read:same:common_up_share}}" in last.facts else "common_up_share"
        last = replace(last, facts=("{{read:plan:window_min}}{{read:plan:window_median}}，{{read:plan:window_max}}。"
                                    "{{read:replacements}}。{{read:" + common + "}}。"
                                    "{{read:observed}}。{{read:plan:counterexamples}}"),
                       supplied="最低和最高值与中位数的距离、名单更替次数、最近交集对照及达标后的接续检索")
    return first, middle, last


def captions(evidence, plans, charts):
    if evidence.topic.recipe != "breadth_streak":
        return plans, charts
    notes = {"daily_breadth": "纵轴中点的粗横线标出达标分界，贴线时请核对当期样本家数和收涨家数。",
             "first_half_comparison": "斜线右侧为本段有效观测期数，前后段各自的起止日期见正文。"}
    panels, figures = [], []
    for panel, chart in zip(plans, charts, strict=True):
        if note := notes.get(panel.series[0]):
            panel = replace(panel, reading=note)
            chart = chart.model_copy(update={"caption": panel.citation + note})
        panels.append(panel)
        figures.append(chart)
    return tuple(panels), tuple(figures)
