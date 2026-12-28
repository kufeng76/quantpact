"""Local presentation of a bound issue. Only qualitative panel notes go to the writer."""
from dataclasses import replace
import re

from . import daily_flow as flow
from .daily_flow import _matched_volume
from .daily_archived_charts import LEGACY_PARTITION
from .daily_measures import _BOARDS, _board_rows
from .daily_story import story
from .daily_study import _ratio
from .daily_types import Evidence
from .daily_values import fact_text


# First series -> plotted fact, visual anchor, reading note. The anchor replaces the
# old caption's numerical recap. Keep the second sentence available to the writer.
_GUIDES = {
    "daily_cash": ("turnover", "上图最右侧的大圆点标出末期成交额",
                   "沿同一列往下找上涨占比，两幅图的纵轴单位各不相同。"),
    "common_turnover": ("common_cash", "上图右侧的大圆点标出共同名单的末期成交额",
                        "从左到右，两端依次对应逐日图最右边的两个点，别按点间距配对。"),
    "historical_pairs": ("breadth_flat", "中间一行对应上涨占比不变的配对",
                         "上下两行也按配对数画条，长短不表示占比变化的幅度。"),
    "tail_sensitivity": ("rest_one", "先找到原样本行，再往下数第二行就是中间档",
                         "沿贯穿各行的零线看横条伸向哪侧，极短的条要核对右端标注。"),
    "tail_sizes": ("removed_one", "中间档横条上方靠右的数字是实际剔除家数",
                   "横条末端与刻线看似重合时，仍要核对标注的预设家数和实际家数。"),
    "historical_net": ("common_net", "折线最右端的大圆点对应最近一对的原净额",
                       "若图中标出缺，表示该处没有共同样本，断点不能当成零。"),
    "board_returns": ("board_return", "最上排左侧是板块名次，中间标出板内家数",
                      "各行以竖刻线为零点，向左和向右的横条要分开读。"),
    "board_up_shares": ("board_up_share", "首行横条上方的斜线左侧标出收涨家数",
                        "斜线右侧的分母是板内有记录的家数，跨榜对照按板块名找行。"),
    "board_spread": ("spread", "右上角的末期读数对应最右侧的大圆点",
                     "纵轴按百分点读，相邻点等距排开，日期间隔未必相等。"),
    "daily_breadth": ("up_share", "最右侧的大圆点对应末期上涨占比",
                      "贴近中间横线时，点位只供定位，是否达标要核对原始家数。"),
    "first_half_comparison": ("last_half_share", "下排横条上方的斜线左侧标出后段达标期数",
                              "斜线右侧是本段期数，图顶的起止日覆盖整个窗口。"),
    "breadth_range": ("window_median", "中间一行标出中位数",
                      "上下两行按读数高低分列，行序不代表日期先后。"),
    "denominators": ("stock_count", "下排横条以当日样本总数为满格",
                     "两行共用左侧起点，条尾挨得近时按右侧数字核对家数差。"),
    "eligibility_partition": ("ma_missing", "末行单列历史不足的家数",
                              "横条按各组家数画长短，以最大家数为满格。"),
    "ma_and_daily": ("ma_share", "上排横条上方的斜线左侧标出站上均线的家数",
                     "右侧是本行分母，换到下排要沿同一行读收涨家数和分母。"),
}


# Exactly one alternate for each reader sentence, bound to the original
# plotted anchor. These variants never change the writer's supplied text.
_ALT_GUIDES = {
    "daily_cash": ("末期成交额在上幅折线右上角，单位为亿元",
                   "同一日期的金额和比例分别读数，不能拿两幅图上的高度直接比较。"),
    "common_turnover": ("上幅右端标的是两期都有记录的股票在末期的成交额",
                        "比较两端时先对齐日期，再与逐日样本的同日读数核对。"),
    "historical_pairs": ("只看后期成交额严格较高的相邻观测，中间的“上涨面不变”一行",
                         "沿每一行读右侧的配对数，横条长度只反映出现次数。"),
    "tail_sensitivity": ("中间档的剩余净额在原样本行下方的第二行",
                         "同一档的横条与右侧净额对应，靠近零线时按标注区分正负和零。"),
    "tail_sizes": ("中间档的实取家数在最右列，可与同一行的预设家数对照",
                   "横条和刻线都按共同样本家数折算，接近时以同一行标出的家数为准。"),
    "historical_net": ("最右端的日期取自最近一对有效观测的后一期",
                       "各点分别取相邻两期的交集，遇到标缺的日期要分段读。"),
    "board_returns": ("首行按板块内个股等权涨跌幅排位，家数标在板块名右边",
                      "看各行横条相对零点的位置，接近零时再核对右侧读数。"),
    "board_up_shares": ("第一行在板块名旁并列标出收涨家数与本板块样本家数",
                        "各行按本板块样本算占比，与等权榜对读时按板块名匹配。"),
    "board_spread": ("折线右端与右上角标出的末期首尾差对应，单位为百分点",
                     "相邻点按有效观测等距排列，实际间隔请看横轴日期。"),
    "daily_breadth": ("右上角标出末期收涨家数在当期样本中的占比",
                      "中间横线是判断收涨家数是否达标的参照，临界处要看未舍入值。"),
    "first_half_comparison": ("下排对应窗口后段，斜线左侧只计这一段达标的观测",
                              "每行斜线右侧的有效观测期数是该行分母，两段各算各的达标频率。"),
    "breadth_range": ("“中位”这一行取窗口内各期上涨占比排序后的中位数",
                      "按行名比较最低和最高读数，不能从排列位置推断出现日期。"),
    "denominators": ("下排包含当日有记录的成员，上排只计其中均线历史合格者",
                     "先分别读右侧家数，再用下排减上排核对历史不足的家数。"),
    "eligibility_partition": ("末行的“历史不足”只统计无法按完整窗口判断的成员",
                              "中间一行只计合格但未站上者，核对样本总数时要把各行相加。"),
    "ma_and_daily": ("上排斜线左侧的家数只计收盘严格高于均线的成员",
                     "上排以历史合格者为分母，下排以当日有记录的成员为分母。"),
}


def caption_alternatives(chart):
    if flow.active(chart):
        return "{{guide:focus:common_up_share}}。", flow.ALT_READING
    series = chart.series_ids[0]
    key = _GUIDES[series][0]
    return "{{guide:focus:" + key + "}}。", _ALT_GUIDES[series][1]


def guide_matches(chart, key):
    """A fact present in both a trend and a bar chart has different visual roles."""
    if flow.active(chart):
        return chart.kind == "ranking" and key in ("guide:common_up_share", "guide:focus:common_up_share")
    first = chart.series_ids[0]
    entry = _GUIDES.get(first)
    if not entry or key not in ("guide:" + entry[0], "guide:focus:" + entry[0]):
        return False
    facets = {"daily_cash": "daily_breadth", "common_turnover": "common_breadth"}
    if first in facets:
        return chart.series_ids == (first, facets[first]) and chart.kind == "trend"
    kind = ("trend" if first in ("historical_net", "board_spread", "daily_breadth") else
            "diverging" if first == "tail_sensitivity" else "ranking")
    return len(chart.series_ids) == 1 and chart.kind == kind


def geometry(chart):
    """Give the editor the actual drawing conventions independently of the caption."""
    if flow.active(chart):
        return flow.GEOMETRY
    key = chart.series_ids[0]
    if chart.kind == "trend":
        return ("序列按图中顺序上下排布，每幅右上角标末期读数，最右端圆点较大。"
                "横轴标注首尾，至少五点时另标两个三等分位置，缺值处断线标缺。")
    if key == "tail_sizes":
        return "横条上方从左至右标门槛、预设与实际家数，满格为共同家数，刻线为预设。"
    if key == "tail_sensitivity":
        return "横条从上至下为原样本和三档剩余净额，零线贯穿各行，数字标在右边。"
    order = "横条自上而下与序列顺序一致，值在条上方靠右。"
    if key == "board_returns":
        return order + "左侧列板块名次，中间列家数，横条以零为基准。"
    if key == "board_up_shares":
        order += "左侧列板块名次。"
    if key in ("board_up_shares", "first_half_comparison", "ma_and_daily", "membership_contrast"):
        return order + "横条上方中间标出分子分母，斜线左为分子、右为分母，满格为百分之百。"
    if key == "breadth_range":
        return order + "满格为百分之百。"
    return order + "计数以最大值为满格。"


# Describe every added reading by scope, never by interpolating its local value.
_SUPPLIED = {
    "daily_cash": "前后观测各自的日期、逐日总额、收涨和样本家数、上涨占比",
    "common_turnover": "共同名单两端日期和各自的金额、收涨家数与占比、各端独有家数",
    "historical_pairs": "全窗相邻配对数、逐日金额筛选后的分组次数、反例和交集检索范围",
    "tail_sensitivity": "配对日期、共同家数、后期减前期的净额和中间档剔除结果",
    "tail_sizes": "中间档预设与实取、实取占比、相邻档门槛和各自剩余家数与净额",
    "board_returns": "各板块日期、家数、等权涨跌幅和名次、未舍入排名规则、平盘口径与指数贡献限制",
    "board_up_shares": "各板块的日期、收涨家数、板内有记录的家数、板内上涨占比和名次",
    "board_spread": "末期日期和等权首尾差、同组观测总期数与两榜首位检索",
    "daily_breadth": "末期日期、收涨和样本家数、上涨占比、连续记录和跨已知空日次数",
    "first_half_comparison": "前后段各自起止日期、达标和观测期数、频率、分段取整与连续中断条件",
    "breadth_range": "窗口最低、中位、最高读数、名单更替次数、最近交集末期家数与占比、达标和可验证次数及反例",
    "ma_and_daily": "当日站上均线和收涨各自的家数、分母与占比",
    "denominators": "窗口起止日期、期数、未复权收盘要求、当日与合格家数、覆盖率和可核对的期数",
}


def _percent(fact):
    display = fact_text(fact)
    if display == "50.00%":
        delta = int(fact.numerator) * 2 - int(fact.denominator)
        if delta:
            return display + ("，未舍入时高于中点" if delta > 0 else "，未舍入时低于中点")
    return display


def _up(fact):
    return f"{fact.denominator}只中有{fact.numerator}只收涨（上涨占比为{_percent(fact)}）"


PAIR_READING = "{{read:pair:common_count}}。{{read:pair:common_cash}}{{read:pair:common_up_share}}。"


def _volume(f, lines):
    count, pairs = f["common_count"], f["pairs"]
    filtered = sum(int(f[k].value) for k in ("both_up", "breadth_flat", "events"))
    readings = {
        "common_count": f"{count.comparison}和{count.as_of}都有记录的股票共{fact_text(count)}",
        "entered": f"只比较这两日，仅在{count.as_of}有记录的为{fact_text(f['entered'])}",
        "exited": f"只在{count.comparison}有记录的为{fact_text(f['exited'])}",
        "pairs": f"{pairs.comparison}至{pairs.as_of}，相邻有效观测共{fact_text(pairs)}，"
                 f"其中{fact_text(f['comparable'])}有交集",
        "both_up": f"逐日样本成交额后期严格高于前期的有{filtered}对，"
                   f"按未舍入的上涨占比看，扩大{fact_text(f['both_up'])}",
        "breadth_flat": f"不变{fact_text(f['breadth_flat'])}",
        "events": f"收窄{fact_text(f['events'])}",
    }
    for key in lines["daily_cash"][-2:]:
        readings[key] = f"{f[key].as_of}沪深样本成交额为{fact_text(f[key])}"
    for key in lines["daily_breadth"][-2:]:
        readings[key] = _up(f[key])
    for key in lines["common_turnover"]:
        readings[key] = f"{f[key].as_of}共同样本成交额为{fact_text(f[key])}"
    for key in lines["common_breadth"]:
        readings[key] = f"{f[key].as_of}共同样本{_up(f[key])}"
    return readings | _matched_volume(f, lines)


def _turnover(f):
    count = f["common_count"]
    readings = {"common_count": f"{count.comparison}和{count.as_of}都有记录的股票共{fact_text(count)}"
                                "，按后期减前期计算"}
    for cut, label in (("half", "0.5%"), ("two", "2%")):
        left = int(count.value) - int(f["removed_" + cut].value)
        readings["rest_" + cut] = f"按{label}档剔除后余{left}只，剩余净额为{fact_text(f['rest_' + cut])}"
    return readings


def _ma(f, lines):
    history = lines.get("ma_history", ("ma_share",))
    comparable = sum(key in f for key in history)
    scope = (f"滚动检索的{len(history)}期中，有{comparable}期能同时核对站上占比和上涨占比"
             if len(history) > 1 else "本窗口内只有末期能同时核对站上占比和上涨占比")
    eligible, share, daily = f["ma_eligible"], f["ma_share"], f["up_share"]
    return {
        "ma_share": f"{share.as_of}，历史合格的{share.denominator}只中有{share.numerator}只收盘严格高于"
                    f"未复权收盘价的20期均线，站上占比为{_percent(share)}",
        "up_share": f"当日沪深样本{_up(daily)}",
        "stock_count": f"{daily.as_of}沪深样本有{fact_text(f['stock_count'])}",
        "ma_eligible": f"有{fact_text(eligible)}在{eligible.comparison}至{eligible.as_of}的20期有效观测中"
                       "都有未复权收盘记录",
        "coverage": f"当日均线历史合格率为{_percent(f['coverage'])}，{scope}",
        "ma_above": f"{daily.as_of}，站上均线的有{fact_text(f['ma_above'])}",
    }


def _streak(f, lines):
    last, run, gaps = f["up_share"], f["streak"], f["gaps"]
    common, low = f["common_up_share"], f["window_min"]
    events = f"全窗收涨家数严格过半共{fact_text(f['events'])}"
    rate = _ratio(int(f["events"].value), len(lines["daily_breadth"]))
    follow_up = (f"，其中有紧邻后续观测且不跨已知空日的有{fact_text(f['observed'])}"
                 if int(f["observed"].value) else "")
    readings = {
        "up_share": f"{last.as_of}沪深样本{_up(last)}",
        "streak": (f"自{run.comparison}起连续{fact_text(run)}收涨家数严格过半" if run.comparison else
                   f"截至当日连续严格过半的记录为{fact_text(run)}"),
        "gaps": f"{gaps.comparison}至{gaps.as_of}，相邻有效观测跨过已知空日的情况有{fact_text(gaps)}",
        "window_min": f"窗口内{len(lines['daily_breadth'])}期的上涨占比最低为{fact_text(low)}",
        "replacements": f"全窗相邻观测中，家数不变但成员更替的有{fact_text(f['replacements'])}",
        "common_up_share": f"在{common.comparison}和{common.as_of}的共同样本中，末期{_up(common)}",
        "observed": events + follow_up,
        "window:observed": f"{events}，占有效观测期数的{rate}{follow_up}",
    }
    # The last intersection is identical only with no entries AND no exits.
    # Equal rounded rates, equal sizes or a zero replacement count are insufficient.
    if f["entered"].value == f["exited"].value == "0":
        prior = f[lines["daily_breadth"][-2]]
        if (any((f[k].unit, f[k].comparison, f[k].as_of) != ("只", prior.as_of, last.as_of)
                for k in ("entered", "exited", "common_count"))
                or (common.unit, common.comparison, common.as_of) != ("%", prior.as_of, last.as_of)
                or not prior.denominator == last.denominator == common.denominator == f["common_count"].value
                or (last.numerator, last.value) != (common.numerator, common.value)):
            raise ValueError("最近两期的共同样本与逐日读数不一致")
        readings["same:common_up_share"] = (f"{prior.as_of}和{last.as_of}两日名单相同，"
                                            "按交集计算的末期上涨占比与开篇读数一致")
    for key, name in (("first_half_share", "前段"), ("last_half_share", "后段")):
        rate = f[key]
        readings[key] = (f"{rate.comparison}至{rate.as_of}，{name}{rate.denominator}期中"
                         f"有{rate.numerator}期收涨家数严格过半，占{fact_text(rate)}")
    return readings


def _boards(f, lines):
    spread = f["spread"]
    readings = {"spread": f"{spread.as_of}，板块等权涨跌幅最高与最低相差{fact_text(spread)}，"
                          f"本窗口内板块集合与当日相同的观测共{len(lines['board_spread'])}期"}
    for line, (_, metric) in _BOARDS.items():
        ids, ranks = _board_rows(line, f)
        for i, key in enumerate(ids):
            fact = f[key]
            name = fact.scope.removesuffix(metric)
            date = f"{fact.as_of}，" if not i else ""
            detail = (f"{fact.denominator}只" if line == "board_returns" else
                      f"{fact.denominator}只中有{fact.numerator}只收涨")
            score = fact_text(fact, signed=line == "board_returns")
            readings[key] = f"{date}{name}{metric}为{score}（{detail}，第{fact_text(ranks[name])}）"
    return readings


def _search_readings(evidence, facts):
    """Summarise the already checked search. Keep its full evidence in the review."""
    recipe = evidence.topic.recipe
    if recipe not in ("breadth_streak", "volume_breadth"):
        return {}
    checks = {c.id: c.detail for c in evidence.checks if c.status == "verified"}
    # story() validates the date lists against actual adjacent observations.
    window, _, result = checks["counterexamples"].partition("，")
    days = result.partition("的日期为")[2].removesuffix("。")
    hits = [] if days == "未发现" else days.split("、")
    if recipe == "breadth_streak":
        if not int(facts["observed"].value):
            finding = "没有可验证的后续观测，无法判断达标是否延续"
        elif not hits:
            finding = "可验证的后续均继续达标"
        else:
            finding = (f"达标后紧邻的有效观测未达标，共{len(hits)}次，"
                       f"最近一次的触发日为{hits[-1]}（取前一项达标日）")
        return {"counterexamples": f"{window}，{finding}。"}

    # Group counts are directly above. Add the search dates instead of
    # restating the counts or suggesting that all lists are the same.
    excluded = int(facts["pairs"].value) - sum(int(facts[k].value) for k in ("both_up", "breadth_flat", "events"))
    if hits:
        note = f"最近一次逐日放量而上涨面收窄发生在{hits[-1]}"
    elif excluded:
        note = f"成交额不变或更小的{excluded}对不在检索范围内"
    else:
        note = "相邻配对可以共用一个观测日，配对数与交易日数不能混用"
    found = "反例按后期记日，" + note
    # Independently replaceable wording for the same verified search. A date
    # belongs to an observed event only. Nonmatches describe the filter.
    if hits:
        scope = f"按相邻配对的后期日期记录，最近一次成交额增加且逐日上涨占比下降出现在{hits[-1]}"
    elif excluded:
        scope = f"只检索后期成交额高于前期的相邻配对，成交额不变或更小的{excluded}对未入选"
    else:
        scope = "所有相邻配对的后期成交额都高于前期，同一观测日可以出现在前后两对中"
    dates = [part.partition("的日期为")[2] for part in checks["contrast"].removesuffix("。").split("。")]
    opposite, narrower = dates

    def summary(label, days):
        if days == "未发现":
            return "未发现" + label + "的配对。"
        matches = days.split("、")
        return f"{label}的有{len(matches)}对，最近一对的后期为{matches[-1]}。"
    return {"counterexamples": found + "。", "scope:counterexamples": scope + "。",
            "contrast": "在有交集的配对中，" + summary("逐日与共同样本上涨面方向相反", opposite)
                        + summary("共同样本成交额扩大而上涨面收窄", narrower)}


def _check_reading_scope(recipe, f, lines):
    """Check the units and comparison dates assumed by new labels, including indirect counts."""
    def expect(unit, *keys, comparison=None):
        if any((f[k].unit, f[k].comparison) != (unit, comparison) for k in keys):
            raise ValueError("事实句依赖的单位或对照日期不符")

    if recipe == "board_rank":
        expect("名", *(k for k in f if k.startswith(("board_return_rank_", "board_up_rank_"))))
        expect("%", *lines["board_returns"], *lines["board_up_shares"])
        expect("个百分点", *lines["board_spread"])
        return
    if recipe == "turnover_concentration":
        # The preceding pair may be missing. Its date chain is checked in story().
        prior = f["common_net"].comparison
        expect("只", "common_count", "removed_half", "removed_two", comparison=prior)
        expect("亿元", "rest_half", "rest_two", comparison=prior)
        return

    daily = lines["daily_breadth"]
    start = f[daily[0]].as_of
    expect("%", *daily)
    if recipe == "volume_breadth":
        prior = f[daily[-2]].as_of
        expect("只", "common_count", "entered", "exited", comparison=prior)
        expect("对", "pairs", "comparable", "both_up", "breadth_flat", "events", comparison=start)
        expect("亿元", *lines["daily_cash"])
        expect("亿元", "common_cash", comparison=prior)
        expect("亿元", "common_prior_cash", comparison=f["up_share"].as_of)
    elif recipe == "breadth_streak":
        expect("次", "gaps", "events", "observed", comparison=start)
        expect("对", "replacements", comparison=start)
        length = int(f["streak"].value)
        if not 0 <= length <= len(daily):
            raise ValueError("连续期数超出观测窗口")
        expect("期", "streak", comparison=f[daily[-length]].as_of if length else None)
    elif recipe in ("ma20_breadth", "indicator_explainer"):
        expect("只", "stock_count", "ma_eligible", "ma_above", comparison=start)
        expect("%", "ma_share", "coverage", comparison=start)


def _readings(evidence, lines):
    f = {fact.id: fact for fact in evidence.facts if fact.status == "verified"}
    _check_reading_scope(evidence.topic.recipe, f, lines)
    match evidence.topic.recipe:
        case "volume_breadth":
            return _volume(f, lines) | _search_readings(evidence, f)
        case "turnover_concentration":
            return _turnover(f)
        case "board_rank":
            return _boards(f, lines)
        case "breadth_streak":
            return _streak(f, lines) | _search_readings(evidence, f)
        case "ma20_breadth" | "indicator_explainer":
            return _ma(f, lines)
    raise ValueError("无对应版式")


def references(evidence: Evidence) -> dict[str, str]:
    """Fail closed for new tokens without changing the legacy reference catalogue."""
    lines = {s.id: s.fact_ids for s in evidence.series}
    try:
        # Validate exact counts, dates, ranks and check records independently of presentation.
        story(evidence)
        readings = _readings(evidence, lines)
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return {}
    result = {"read:" + key: text for key, text in readings.items()}
    if "pair:common_count" in readings and "common_up_share" in lines.get("common_breadth", ()):
        result["guide:common_up_share"] = flow.GUIDE
        result["guide:focus:common_up_share"] = flow.FOCUS
    for line, (key, text, _) in _GUIDES.items():
        if key in lines.get(line, ()) and not (line == "daily_breadth" and evidence.topic.recipe != "breadth_streak"):
            result["guide:" + key] = text
            anchor = _ALT_GUIDES[line][0]
            if line == "historical_pairs":
                # Zero is a displayed count even though no filled bar appears.
                flat = next(f for f in evidence.facts if f.id == key)
                anchor += "标为" + fact_text(flat)
                if flat.value == "0":
                    anchor += "，有行名但没有着色横条"
            result["guide:focus:" + key] = anchor
    return result


def enrich(evidence: Evidence, plans, charts, *, legacy_common=False, source=None, legacy_pair=False):
    """Reconstruct protected text from local defaults for the selected edition."""
    lines = {s.id: s.fact_ids for s in evidence.series}
    try:
        readings = _readings(evidence, lines)
    except (KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError("事实句缺少已核验的读数") from exc

    def bind(match):
        key = match[1]
        return "{{read:" + key + "}}" if key in readings else match[0]

    updated, figures = [], []
    for panel, chart in zip(plans, charts, strict=True):
        key, _, reading = _GUIDES[panel.series[0]]
        citation = "{{guide:" + key + "}}。"
        if (panel.series[0] == "eligibility_partition" and source is not None
                and any(c.id == chart.id and c.caption == citation + LEGACY_PARTITION for c in source.chart_specs)):
            reading = LEGACY_PARTITION
        text = panel.facts.replace("共同样本有{{value:common_count}}", "{{common_count}}")
        text = text.replace("较窄一档剩余净额为{{value:rest_half}}，较宽一档剩余净额为{{value:rest_two}}",
                            "{{rest_half}}，{{rest_two}}")
        text = text.replace("其中，{{both_up}}", "{{both_up}}")
        text = re.sub(r"\{\{(?:period:)?([a-z0-9_-]+)\}\}", bind, text)
        supplied = _SUPPLIED.get(panel.series[0], panel.supplied)
        if (not legacy_pair and panel.series[0] == "common_turnover" and "pair:common_count" in readings
                and (source is None or "{{read:pair:" in source.blocks[1].text)):
            text = PAIR_READING
            panel = replace(panel, heading="怎样判断收涨组有无重合")
            supplied = "两日名单相同，交集的两端金额与上涨占比均回指开篇，双方均无独有成员"
        if not legacy_common and "same:common_up_share" in readings and panel.series[0] == "breadth_range":
            text = text.replace("{{read:common_up_share}}", "{{read:same:common_up_share}}")
            supplied = supplied.replace("最近交集末期家数与占比", "最近两期名单相同及交集读数与开篇的关系")
        if panel.series[0] == "ma_and_daily" and "{{counterexamples}}" in text:
            supplied += "及越线反例检索"
        updated.append(replace(panel, facts=text, citation=citation, reading=reading, supplied=supplied))
        figures.append(chart.model_copy(update={"caption": citation + reading}))
    return tuple(updated), tuple(figures)
