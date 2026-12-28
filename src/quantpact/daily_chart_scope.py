"""Closed, edition-specific chart titles and footnotes shared by PNG and both desks."""
from dataclasses import replace

from . import daily_flow as flow


# Both title variants select the same drawing. Older editions keep their original labels.
_TITLES = {
    "daily_cash": ("沪深逐日样本成交额与上涨占比", "沪深样本每日成交总额与收涨家数占比"),
    "common_turnover": ("沪深共同样本成交额与上涨占比", "沪深两期共同名单的成交总额与收涨占比"),
    "historical_pairs": ("沪深逐日样本成交额与上涨面配对统计", "沪深样本按上涨占比变化分组的配对数"),
    "tail_sensitivity": ("沪深共同样本剔除前后的成交额净变化", "沪深共同名单分档剔除后的成交额净差"),
    "tail_sizes": ("沪深共同样本各档剔除家数", "沪深共同名单剔除家数与预设目标"),
    "historical_net": ("沪深共同样本逐对成交额净变化", "沪深相邻观测共同名单的成交额净差"),
    "board_returns": ("沪深样本各板块等权涨跌幅排名", "沪深样本按板内平均涨跌幅排位"),
    "board_up_shares": ("沪深样本各板块上涨占比排名", "沪深样本按板内收涨家数占比排位"),
    "board_spread": ("沪深样本板块等权涨跌幅首尾差", "沪深样本同组板块平均涨跌幅极差"),
    "daily_breadth": ("沪深样本逐日上涨占比", "沪深样本各期收涨家数占比"),
    "first_half_comparison": ("沪深样本前后段达标频率", "沪深样本各段达标期数占比"),
    "breadth_range": ("沪深样本逐日上涨占比的范围与中位数", "沪深样本收涨占比最低、中位和最高值"),
    "ma_and_daily": ("沪深样本站上均线与收涨占比", "沪深合格股站上均线占比与当日样本收涨占比"),
    "denominators": ("沪深样本均线合格与当日全部家数", "沪深样本合格家数与当日总家数"),
    "eligibility_partition": ("沪深样本按均线历史与站上情况分组", "沪深样本均线判定与历史不足家数"),
}


def active(chart):
    return getattr(chart, "title", None) in _TITLES.get(chart.series_ids[0], ())


def alternate(chart):
    if not active(chart):
        raise ValueError("图题不属于本版样本说明")
    return _TITLES[chart.series_ids[0]][1]


def select(evidence, plans, charts):
    updated, figures = [], []
    facts = {f.id: f for f in evidence.facts}
    lines = {s.id: s.fact_ids for s in evidence.series}
    for panel, chart in zip(plans, charts, strict=True):
        if not flow.active(chart):
            key = chart.series_ids[0]
            title = _TITLES[key][0]
            anchor = panel.citation
            if key == "historical_pairs":
                anchor = anchor.removesuffix("。") + "，横条看不清时按右侧标数核对。"
            reading = _READING.get(key, panel.reading)
            panel = replace(panel, title=title, citation=anchor, reading=reading)
            chart = chart.model_copy(update={"title": title, "caption": anchor + reading})
            footer(chart, facts, lines)
        updated.append(panel)
        figures.append(chart)
    return tuple(updated), tuple(figures)


# Captions tell the reader how to combine marks; printed footnotes supply the scope.
_READING = {
    "first_half_comparison": "沿同一行读斜线右侧的有效期数，再与图底该段的起止日期核对。",
    "ma_and_daily": "别直接比斜线左侧的家数，先对照右侧分母，再看同一行的百分数。",
    "historical_pairs": "把各行次数相加，才是符合成交额条件的配对总数。",
    "breadth_range": "要找某个极值出现在哪天，还须回看逐日记录，不能从行序推断。",
}

_UP = "收涨指收盘价高于当日记录所列前收盘价。"
_DAILY = "上涨占比为收涨家数除以当期样本家数。"
_WINDOW = "合格须在固定的20期内都有未复权收盘价。"
_AVERAGE = "收盘严格高于这20期的算术平均价才算站上。"
_NOTES = {
    "daily_cash": ("各期按当天名单合计成交额，名单可能变化。", _UP, _DAILY),
    "common_turnover": ("成交总额和上涨占比只看两期共同成员。", _UP, "两期收涨家数均除以共同成员总数。"),
    "historical_pairs": ("只计后期成交总额严格高于前期的相邻有效观测对。", _UP, _DAILY,
                         "按未舍入占比的变化分组，各期名单可能不同。"),
    "tail_sensitivity": ("共同名单成交总额以后期减前期算净变化。", "各档按差额绝对值从大到小剔除与净差同向者。",
                         "按共同家数乘比例向上取整，并列全取。", "同向成员不足时只扣除实际同向者。"),
    "tail_sizes": ("逐股成交额后期减前期，按差额绝对值排序。", "只取与净差同向者，边界并列全取。",
                   "各档独立按共同家数乘比例向上取整。", "同向不足时实际剔除家数少于预设。"),
    "historical_net": ("各点取相邻有效观测的共同名单。", "成交额合计以后期减前期，按后期标日期。",
                       "各点均为剔除前的净变化。"),
    "board_returns": ("个股相对当日记录的前收盘算涨跌幅。", "板内有记录的个股等权平均，按未舍入值排名。",
                      "相等者并列，板块均值不代表指数贡献。"),
    "board_up_shares": (_UP, "收涨家数除以板内有记录的家数，含平盘。", "按未舍入占比排名，相等者并列。"),
    "board_spread": ("仅列板块集合与末期一致的日期。", "个股相对当日记录的前收盘算涨跌幅。",
                     "板内等权平均后，最高板块均值减最低值。"),
    "daily_breadth": (_UP, _DAILY, "收涨家数严格多于其余家数才算达标。"),
    "breadth_range": (_UP, _DAILY, "按未舍入占比排序，偶数期取中间两项的均值。"),
    "first_half_comparison": (_UP, "当期样本中收涨家数严格过半才达标。", "各段达标期数除以本段有效期数。"),
    "ma_and_daily": (_WINDOW, _AVERAGE, "站上家数除以合格家数。", _UP, "收涨家数除以当日样本总家数。"),
    "denominators": (_WINDOW, "下排按当日记录计数，历史不足也计入。"),
    "eligibility_partition": (_WINDOW, _AVERAGE, "等于均线计入合格未站上，缺任一期归历史不足。"),
}


def footer(chart, facts, lines):
    """Recheck windows, even on a reconstructed review without the original Evidence."""
    if not active(chart):
        raise ValueError("图题与统计范围不符")
    key = chart.series_ids[0]
    note = _NOTES[key]
    if key in ("ma_and_daily", "denominators", "eligibility_partition", "first_half_comparison"):
        daily = [facts[k] for k in lines["daily_breadth"]]
        days = [point.as_of for point in daily]
        if days != sorted(set(days)) or any(row.status != "verified" for row in daily):
            raise ValueError("图示日期未核对")
        if key == "first_half_comparison":
            rows = []
            mid = len(days)//2
            for name, label, dates in (("first_half_share", "前段", days[:mid]),
                                       ("last_half_share", "后段", days[mid:])):
                f = facts[name]
                if not dates or (f.comparison, f.as_of, f.denominator) != (dates[0], dates[-1], str(len(dates))):
                    raise ValueError("图中分段起止或期数不同")
                rows.append(f"{label}  {f.comparison} 至 {f.as_of}。")
            return (*rows, *note, "按有效期数平分，奇数时多出的1期归后段。")
        if len(days) != 20 or any((facts[k].comparison, facts[k].as_of) != (days[0], days[-1])
                                  for k in lines[key] if k != "up_share"):
            raise ValueError("均线固定窗口与观测日期不符")
        return (f"均线窗口  {days[0]} 至 {days[-1]}。", *note)
    return note
