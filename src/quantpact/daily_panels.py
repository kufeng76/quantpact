"""Pure edition templates shared by the composer and the final reader validation."""
from dataclasses import dataclass, replace
from typing import Literal

from .common import checksum
from . import daily_variants as variants
from .daily_evidence import evidence_digest
from .daily_types import ChartSpec


def is_study(article):
    return article.schema_id == "column29" and any("{{finding:study_" in b.text for b in article.blocks)


REVISED = "finding:study_revised_observation"


PLANNED = "finding:study_plan_observation"
PLAN_REVISED = "finding:study_plan_revised_observation"


def is_planned(article):
    return any("{{finding:study_plan_" in b.text for b in article.blocks)


def finding_token(role, study, revised=False, planned=False, mask=None):
    if mask is not None:
        if not planned or not study or revised:
            raise ValueError("逐句替代仅适用于对应的研究版本")
        return variants.token(role, mask)
    if planned and study:
        return PLAN_REVISED if revised and role == "observation" else "finding:study_plan_" + role
    if study and revised and role == "observation":
        return REVISED
    return "finding:" + ("study_" if study else "") + role


def is_revised(article):
    return any("{{" + key + "}}" in b.text for b in article.blocks for key in (REVISED, PLAN_REVISED))


def _calculations(evidence, *, study=False, revised=False, planned=False, masks=None):
    if study:
        from .daily_study import build
    else:
        from .daily_findings import build
    if planned:
        findings = build(evidence, planned=True, revised=revised)
    else:
        findings = build(evidence, revised=True) if revised else build(evidence)
    if masks is not None:
        from .daily_protected import rewrite
        if not (study and planned and not revised):
            raise ValueError("本版不支持研究句替换")
        findings = rewrite(evidence, findings, masks)
    return {item.role: dict(text=item.text, refs=list(item.refs)) for item in findings}


def calculation_digest(evidence, *, study=False, revised=False, planned=False, masks=None):
    data = _calculations(evidence, study=study, revised=revised, planned=planned, masks=masks)
    return checksum(data if masks is None else dict(variants=masks, calculations=data))


@dataclass(frozen=True)
class _Panel:
    heading: str
    facts: str
    series: tuple[str, ...]
    kind: Literal["ranking", "diverging", "trend"]
    title: str
    citation: str
    reading: str
    supplied: str
    revised: bool = False
    planned: bool = False
    mask: int | None = None


_TURNOVER = (
    _Panel("扣除同向差额后还剩多少",
           "共同样本有{{value:common_count}}，共同样本成交额净变化为{{value:common_net}}。"
           "{{tail_direction}}。中间一档剩余净额为{{value:rest_one}}。",
           ("tail_sensitivity",), "diverging", "原净额与各档剔除后的剩余净额",
           "中间一档剩余净额为{{value:rest_one}}。", "读各档时，对照原样本那行和上方标着剔除前的大字读数。",
           "共同家数、原净额和中间档剔除结果"),
    _Panel("门槛落在并列处怎么办",
           "中间一档预设剔除{{value:target_one}}，实际剔除{{value:removed_one}}，"
           "占共同样本的{{value:removed_share_one}}。"
           "较窄一档剩余净额为{{value:rest_half}}，较宽一档剩余净额为{{value:rest_two}}。",
           ("tail_sizes",), "ranking", "各档预设与实际剔除家数",
           "中间一档实际剔除{{value:removed_one}}。", "横条末端与刻线看似重合时，仍要核对标注的预设家数和实际家数。",
           "中间档预设与实取、实取占比和相邻档剩余净额"),
    _Panel("怎样查找跨过零线的日期", "{{counterexamples}}",
           ("historical_net",), "trend", "逐对共同样本的原净额",
           "末期共同样本净变化为{{value:common_net}}。", "折线若标出缺，表示该处没有共同样本，断点不代表零。",
           "跨零检索结果"),
)

_VOLUME = (
    _Panel("金额与家数各能说明什么",
           "{{turnover}}，{{up_share}}。上次观测作对照，{{prior_cash}}，{{prior_share}}。",
           ("daily_cash", "daily_breadth"), "trend", "逐日成交额与上涨占比",
           "末期{{up_share}}。", "这个读数对应下图最右端，上图同一位置标的是成交额。",
           "相邻观测的逐日总额和上涨占比"),
    _Panel("名单有进出时怎么比",
           "共同样本有{{value:common_count}}。{{common_prior_cash}}，{{common_cash}}。"
           "{{common_prior_share}}，{{common_up_share}}。{{entered}}，{{exited}}。",
           ("common_turnover", "common_breadth"), "trend", "共同样本成交额与上涨占比",
           "{{common_up_share}}。", "下图两端用的是同一份名单，和逐日图对照时先认准日期。",
           "共同家数、两端金额与占比和进出家数"),
    _Panel("金额条件筛掉了什么",
           "{{pairs}}。其中，{{both_up}}，{{breadth_flat}}，{{events}}。{{counterexamples}}{{contrast}}",
           ("historical_pairs",), "ranking", "按上涨占比变化分组的配对数",
           "{{breadth_flat}}。", "中间一行看的是上涨面不变，判断用未舍入的占比。",
           "筛选后的分组次数、反例和名单对照"),
)

_BOARD = (
    _Panel("等权平均会掩盖什么",
           "{{returns}}。{{contrast}}",
           ("board_returns",), "ranking", "板块等权涨跌幅排名",
           "{{board_return}}。", "显示值相同也要看左侧名次，排名用的是未舍入值。",
           "各板块等权读数、未舍入排名规则、平盘口径与指数贡献限制"),
    _Panel("从收涨家数到板内占比",
           "{{shares}}。",
           ("board_up_shares",), "ranking", "板内上涨占比排名",
           "{{board_up_share}}。", "横条上方斜线左边是收涨家数，右边的分母是板内有记录的家数。",
           "各板块上涨占比"),
    _Panel("差距相同，榜首也相同吗",
           "{{spread}}。{{counterexamples}}",
           ("board_spread",), "trend", "同组板块等权涨跌幅首尾差",
           "{{spread}}。", "纵轴按百分点读，折线上的点只对应板块集合与末期相同的日期。",
           "末期首尾差及两榜首位检索"),
)

_LEGACY_SPLIT = "{{first_half_share}}，{{last_half_share}}。{{contrast}}"
_SPLIT_RATES = "{{period:first_half_share}}，{{period:last_half_share}}。"
_STREAK = (
    _Panel("这段连续记录有多长",
           "{{up_share}}，{{streak}}。{{gaps}}。",
           ("daily_breadth",), "trend", "逐日上涨占比",
           "{{up_share}}。", "贴近横线时，点位只供定位，是否达标要核对原始家数。",
           "末期占比、连续记录和已知空日"),
    _Panel("达标次数能看出连续多久吗",
           _SPLIT_RATES + "{{contrast}}",
           ("first_half_comparison",), "ranking", "前后段上涨占比达标频率",
           "从上到下，" + _SPLIT_RATES, "横条上方斜线左边是达标期数，右边是本段的观测期数。",
           "前后段日期和频率、分段取整与连续中断条件"),
    _Panel("把末期放回整个窗口",
           "{{window_min}}，{{window_median}}，{{window_max}}。{{replacements}}，{{common_up_share}}。"
           "{{observed}}。{{counterexamples}}",
           ("breadth_range",), "ranking", "上涨占比最低值、中位数与最高值",
           "{{window_median}}。", "横条从上到下依次标出最低值、中位数和最高值，行序不代表日期先后。",
           "窗口最低、中位、最高读数、样本对照和后续检索"),
)

_RATIOS = _Panel("平盘也能站上均线吗",
                 "{{ma_share}}，{{up_share}}。",
                 ("ma_and_daily",), "ranking", "站上均线占比与当日上涨占比",
                 "{{ma_share}}。", "横条上方斜线右边各列本行的样本家数，读比例时先对准行。",
                 "站上和收涨各自的占比")
_COUNTS = _Panel("缺过记录还能算均线吗",
                 "{{stock_count}}，其中{{ma_eligible}}。{{coverage}}。",
                 ("denominators",), "ranking", "历史合格家数与当日样本家数",
                 "{{stock_count}}。", "下排横条包括上排的合格成员，不能把两排相加。",
                 "当日家数、合格家数和覆盖率")
_GROUPS = _Panel("不能判断和未站上差在哪",
                 "{{ma_above}}，{{ma_not_above}}，{{ma_missing}}。{{contrast}}",
                 ("eligibility_partition",), "ranking", "按均线判定结果分组的家数",
                 "{{ma_missing}}。", "最下面一行是缺记录的成员，与中间一行的合格未站上分列。",
                 "各组家数、等于均线的归组和异分母限制")

_PLANS = {
    "turnover_concentration": _TURNOVER, "volume_breadth": _VOLUME, "board_rank": _BOARD,
    "breadth_streak": _STREAK, "ma20_breadth": (_RATIOS, _COUNTS, _GROUPS),
    "indicator_explainer": (_COUNTS, _GROUPS, _RATIOS),
}
# Short enough for a single line in the square cover crop.
_SUBTITLES = {
    "turnover_concentration": "同向剔除中的并列与缺额",
    "volume_breadth": "换份名单再看收涨范围",
    "board_rank": "涨跌幅与收涨范围分开看",
    "breadth_streak": "连续时长与出现频率分开看",
    "ma20_breadth": "同样的收盘价，不同的参照",
    "indicator_explainer": "历史不足也有当日涨跌",
}
_ROLES = ("observation", "comparison", "context")


def _subtitle(recipe, panels):
    if recipe == "volume_breadth" and any(token in panels[1].facts for token in (
            "{{read:pair:common_count}}", "{{read:plan:common_count}}")):
        return "同一名单下的收涨范围"
    return _SUBTITLES[recipe]


def _original_panels(evidence, *, legacy_split=False):
    """Frozen defaults before the new readings, including the earlier undated split."""
    plans = _PLANS[evidence.topic.recipe]
    if legacy_split and evidence.topic.recipe == "breadth_streak":
        plans = (plans[0], replace(plans[1], facts=_LEGACY_SPLIT, citation="{{last_half_share}}。"), plans[2])
    charts = tuple(ChartSpec(id=role, series_ids=p.series, kind=p.kind,
                             title=p.title, caption=p.citation + p.reading)
                   for role, p in zip(_ROLES, plans, strict=True))
    lines = {s.id: s.fact_ids for s in evidence.series}
    # Guard lookups before interpolation. Full chart validation runs on the
    # bound layout, and the controller treats ValueError as a research failure.
    if any(not lines.get(k) for chart in charts for k in chart.series_ids):
        raise ValueError("本期缺少图表所需序列")
    if evidence.topic.recipe == "board_rank":
        # Include ties in their independently checked rank order.
        def ranked(panel, placeholder):
            group = "，".join("{{"+key+"}}" for key in lines[panel.series[0]])
            return replace(panel, facts=panel.facts.replace(placeholder, group))
        plans = (ranked(plans[0], "{{returns}}"), ranked(plans[1], "{{shares}}"), plans[2])
    elif evidence.topic.recipe == "volume_breadth":
        if min(len(lines["daily_cash"]), len(lines["daily_breadth"])) < 2:
            raise ValueError("跨日比较须有前后两期读数")
        prior = plans[0].facts.replace("prior_cash", lines["daily_cash"][-2])
        prior = prior.replace("prior_share", lines["daily_breadth"][-2])
        plans = (replace(plans[0], facts=prior), *plans[1:])
    elif evidence.topic.recipe in ("ma20_breadth", "indicator_explainer"):
        plans = (*plans[:2], replace(plans[-1], facts=plans[-1].facts + "{{counterexamples}}",
                                     supplied=plans[-1].supplied + "及越线反例检索"))
    return plans, charts


# Keyed by the first plotted series, never by a test case, topic position or model text.
_TITLES = {
    "daily_cash": "沪深逐日样本的成交总额与上涨占比",
    "common_turnover": "最近两期共同样本成交额与上涨占比",
    "historical_pairs": "逐日成交额后期高于前期的相邻配对按上涨占比变化分组计数",
    "daily_breadth": "沪深逐日样本中收涨股票的占比",
    "first_half_comparison": "前后段各自的上涨占比达标频率",
    "breadth_range": "整个窗口内沪深逐日样本的上涨占比最低值、中位数与最高值",
    "tail_sensitivity": "共同名单各档剔除前后的成交额净差",
    "tail_sizes": "共同样本分档剔除的预设与实取家数",
    "historical_net": "相邻各期共同名单的成交额净变化",
    "board_returns": "末期板块内个股等权涨跌幅排名",
    "board_up_shares": "末期各板块内收涨股票占比排名",
    "board_spread": "同组板块各期等权涨跌幅首尾差",
    "ma_and_daily": "合格股站上均线占比与当日上涨占比",
    "denominators": "当日样本家数与均线历史合格家数",
    "eligibility_partition": "当日样本按均线判定及缺口分组家数",
}
_SECOND_TITLES = {
    "daily_breadth": "沪深逐日样本收涨家数占比，平盘计入分母",
}
_SEARCH = "{{read:counterexamples}}"
_EVENT = "{{read:observed}}"
_FREQUENCY = "{{read:window:observed}}"
_BASE = "{{finding:study_observation}}"
_REVISED = "{{" + REVISED + "}}"


def restore(source, plans, charts):
    """Select only locally regenerated variants. The caller compares all protected lines."""
    if is_revised(source):
        plans = (replace(plans[0], revised=True), *plans[1:])
    if (plans[0].mask is not None and variants.SCOPED in source.blocks[-1].text
            and plans[-1].facts.count(_SEARCH) == 1):
        plans = (*plans[:-1], replace(plans[-1], facts=plans[-1].facts.replace(_SEARCH, variants.SCOPED)))
    if plans[0].mask is None and _FREQUENCY in source.blocks[-1].text:
        plans = (*plans[:-1], replace(plans[-1], facts=plans[-1].facts.replace(_EVENT, _FREQUENCY)))
    from . import daily_flow, daily_chart_scope
    from .daily_layout import caption_alternatives
    result = []
    for chart, prior in zip(charts, source.chart_specs, strict=True):
        key = chart.series_ids[0]
        options_by_mode = (_TITLES, _SECOND_TITLES)
        if daily_flow.active(chart):
            options_by_mode = ({key: daily_flow.ALT_TITLE},)
        elif daily_chart_scope.active(chart):
            options_by_mode = ({key: daily_chart_scope.alternate(chart)},)
        for options in options_by_mode:
            if key in options and prior.title == options[key]:
                chart = chart.model_copy(update={"title": options[key]})
        focus, note = caption_alternatives(chart)
        anchor, _, reading = chart.caption.partition("。")
        if prior.caption.startswith(focus):
            anchor = focus[:-1]
        if prior.caption.endswith("。" + note):
            reading = note
        result.append(chart.model_copy(update={"caption": anchor + "。" + reading}))
    return plans, tuple(result)


def plan_panels(evidence, plans, charts, masks=None):
    from .daily_flow import select
    from .daily_structure import arrange, captions
    plans = tuple(replace(p, planned=True) for p in arrange(evidence, plans))
    plans, charts = captions(evidence, plans, charts)
    plans, charts = select(evidence, plans, charts)
    if masks is not None:
        from . import daily_chart_scope
        plans = tuple(replace(p, mask=masks[k]) for k,p in zip(_ROLES, plans, strict=True))
        plans, charts = daily_chart_scope.select(evidence, plans, charts)
    return plans, charts


def _panels(evidence, source=None, *, legacy_pair=False):
    planned = False
    masks = None
    # Every new observation uses a read token. Select once for all sections and
    # all charts, then verify the entire protected text against the local plan.
    current, legacy_split = True, False
    if source is not None:
        planned = is_planned(source)
        masks = variants.choices(source)
        if (source.evidence_digest != evidence_digest(evidence)
                or tuple(b.block_id for b in source.blocks) != _ROLES):
            raise ValueError("稿件与本期证据或段落不符")
        if source.schema_id == "column29":
            if source.calculation_digest != calculation_digest(evidence, study=is_study(source),
                                                                revised=is_revised(source), planned=planned, masks=masks):
                raise ValueError("研究结论与本版不符，须重新审稿")
            current = True
        else:
            current = "{{read:" in source.blocks[0].text
        legacy_split = not current and source.blocks[1].text.partition("\n")[0] == _LEGACY_SPLIT
    plans, charts = _original_panels(evidence, legacy_split=legacy_split)
    if current:
        from .daily_layout import enrich
        prior = source if source is not None and source.schema_id == "article29" else None
        legacy_common = prior is not None and "{{read:common_up_share}}" in source.blocks[-1].text
        plans, charts = enrich(evidence, plans, charts, legacy_common=legacy_common,
                               source=prior, legacy_pair=legacy_pair)
    if planned:
        plans, charts = plan_panels(evidence, plans, charts, masks)
    if source is not None:
        if is_study(source):
            plans, charts = restore(source, plans, charts)
        column = source.schema_id == "column29"
        for block, plan in zip(source.blocks, plans, strict=True):
            protected = [line for line in block.text.split("\n") if "{" in line or "}" in line]
            expected = [plan.facts]
            if column:
                expected.append("{{" + finding_token(block.block_id, is_study(source), plan.revised, planned, plan.mask) + "}}")
                if block.text.splitlines()[1 if block.block_id == "observation" else 0:][:2] != expected:
                    raise ValueError("研究结论必须与本节事实相邻")
            if protected != expected:
                raise ValueError("事实句与本机版式不符")
    return plans, charts
