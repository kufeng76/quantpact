"""Compare matched members when both daily endpoints already cover exactly the same stocks."""
from dataclasses import replace

from .daily_findings import _cash, _display
from .daily_study import _PAIR, _pair


TITLE = "沪深共同样本两期收涨状态分组"
ALT_TITLE = "沪深两期共同名单按收涨与否分组"
SERIES = ("common_turnover", "common_breadth")
SUPPORT = (*_PAIR, "common_count", "entered", "exited")
COLUMNS = ("前期", "末期", "家数（只）")
NOTE = "收盘价高于当天记录的前收盘价才算收涨。"
FIGURE = "最近两期共同样本，按两期收涨状态交叉分组，另列成交总额的变化"
GEOMETRY = "横条从上到下，每行列前、末期状态和家数，满格为共同样本家数，零值保留行名。"
GUIDE = "末期一列标为收涨的各行，合起来就是末期上涨占比的分子"
READING = "横条长短按共同样本总家数折算，不能读成各组内部的比例。"
FOCUS = "核对末期收涨家数时，把首行和第三行右端的家数相加"
ALT_READING = "短条和空行容易混淆，是否有成员落入这一组要看右端数字。"


def active(chart):
    return tuple(chart.series_ids) == SERIES and getattr(chart, "title", None) in (TITLE, ALT_TITLE)


def _matched_volume(f, lines):
    """Match both ends by original measurement, never rounded labels or just list sizes."""
    if f["entered"].value != "0" or f["exited"].value != "0":
        return {}
    count = f["common_count"]
    old, new = (f[k] for k in lines["daily_breadth"][-2:])

    def check(row, scope, day, comparison):
        if (row.scope, row.as_of, row.comparison, row.source) != (scope, day, comparison, count.source):
            raise ValueError("共同样本的日期、来源或统计范围不符")

    for key, scope in (("common_count", "两期共同样本"), ("entered", "仅当期有记录"), ("exited", "仅前期有记录")):
        check(f[key], scope, new.as_of, old.as_of)
    for daily, cash, other, prefix, amount, share in (
        (old, f[lines["daily_cash"][-2]], new, "前期", f["common_prior_cash"], f["common_prior_share"]),
        (new, f[lines["daily_cash"][-1]], old, "当期", f["common_cash"], f["common_up_share"]),
    ):
        check(cash, "当日沪深样本成交额", daily.as_of, None)
        check(daily, "当日沪深样本上涨占比", daily.as_of, None)
        check(amount, "共同样本" + prefix + "成交额", daily.as_of, other.as_of)
        check(share, "两期共同样本" + prefix + "上涨占比", daily.as_of, other.as_of)
        if (amount.value != cash.value or share.unit != "%" or share.value != daily.value
                or share.numerator != daily.numerator or not share.denominator == daily.denominator == count.value):
            raise ValueError("两日共同样本与逐日金额或上涨占比不一致")
    return {"pair:common_count": "两日名单相同", "pair:common_cash": "按共同名单计算的两日成交额",
            "pair:common_up_share": "和上涨占比均与开篇各日的读数一致"}


def labels(f, lines):
    """Rebuild all four cells, including neither, from the checked joint and marginal counts."""
    if not _matched_volume(f, lines):
        raise ValueError("共同名单与逐日样本不同，不能替代双折线图")
    count = f["common_count"]
    if any((f[k].as_of, f[k].source, f[k].status) != (count.as_of, count.source, "verified")
           for k in SUPPORT):
        raise ValueError("两期交叉分组的截止日期或来源不符")
    size, both, gain, loss = _pair(f)
    if min(both, gain, loss) < 0 or size <= 0:
        raise ValueError("共同名单交叉分组家数不符")
    prior = _cash(f["common_prior_cash"])
    delta = _cash(f["common_cash"]) - prior
    if prior:
        movement = ("增加" if delta > 0 else "减少") + _display(100*delta/prior, "%") if delta else "不变"
        change = "末期成交总额较前期" + movement
    else:
        change = "前期成交总额为零，无法计算增幅"
    return dict(common=f"共同样本  {size}只", change=change,
                columns=list(COLUMNS),
                rows=[["收涨", "收涨", str(both)], ["收涨", "未收涨", str(loss)],
                      ["未收涨", "收涨", str(gain)], ["未收涨", "未收涨", str(size-both-gain-loss)]])


def select(evidence, plans, charts):
    if evidence.topic.recipe != "volume_breadth":
        return plans, charts
    f = {row.id: row for row in evidence.facts if row.status == "verified"}
    lines = {s.id: s.fact_ids for s in evidence.series}
    if not _matched_volume(f, lines):
        return plans, charts
    labels(f, lines)
    panel, chart = plans[1], charts[1]
    if panel.series != SERIES or chart.series_ids != SERIES:
        raise ValueError("共同名单的图位不符")
    citation = "{{guide:common_up_share}}。"
    panel = replace(panel, kind="ranking", title=TITLE, citation=citation, reading=READING)
    chart = chart.model_copy(update={"kind": "ranking", "title": TITLE, "caption": citation + READING})
    return (plans[0], panel, plans[2]), (charts[0], chart, charts[2])
