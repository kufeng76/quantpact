"""Plan a column around protected analysis, independently of the model adapter."""
from dataclasses import dataclass

from .daily_assignments import allocate
from .daily_editorial import allocate as validate_outline
from .daily_findings import build
from .daily_panels import _subtitle
from .daily_reading import method
from .daily_types import Evidence


_OPENINGS = {
    "daily_cash": "逐日成交额与上涨占比的前后对照，暂不换名单",
    "tail_sensitivity": "共同样本的家数与中间档剩余净额，不先问剔除家数",
    "board_returns": "本期板块等权涨跌幅在显示精度下是否有差别，暂不判断是否并列",
    "daily_breadth": "末期是否达标，连续记录能否追到前次观测，不预设已延续",
    "ma_and_daily": "收涨与站上均线各自的占比，显示值在中点时不凭舍入数判断越线",
    "denominators": "当日样本有多少历史合格可比较均线，不先问收涨者",
}

# The last chart determines which limit and follow-up are still open.
_LIMITS = (
    "硬性限制（含标题、假设和否定句）：仅汉字和中文标点，禁用数字、字母、中文计数、日期、名次值；"
    "避开一只、一期、两期、一次、一半、过半、半数等，改用相邻观测、前后、参考线、严格越线。"
    "禁用以下字词：字段、来源、路径、入场、所有股票、全市场、资金、逐笔、每笔、买卖单、"
    "导致、造成、推动、带动、源于、归因于、增加、减少、扩大、收窄、上升、下降、回落、回升、提升、"
    "走高、走低、变多、变少、缩减、变宽、变窄、转正、转负、翻倍、"
    "持平、放量、缩量、反向、相反、正负、增长、缩小、反转、领先、落后、未发现、必然、不成立、常被、通常、往往、经常。"
    "别写方向不同、方向相同、方向一致、比前期高或比前期低等方向判断。"
    "用收涨、上涨占比、不变、差异、不满足条件等说法，不单写上涨或下跌。输出前默查并改掉禁词。"
)
_FILL = "只返回一个无围栏的 JSON 对象，严格保留写作结构中的键、层级和数组长度，在每个空字符串内填入原创文字，不能照抄提纲。"
_COPY = "正文按图序写 observation、comparison、context，各为三段字符串数组。"
_REPAIR = (
    "只写指定位置。未改段落按原分工保留，不替别段下结论，不猜原文，不添承上启下的空话。"
    "按本节图意核对新句，读一遍确认单独成立、接回原位也通顺。"
    "最外层只有 changes，照末行结构填写。带段号的对象保留原段号字符串，不从头编号、不改成数组。"
    "只替换空字符串，每处交完整新文字，别写修改说明。"
)


# Only these local phrases may cross into the writer's prompt. Feedback also
# contains operator-facing diagnostics, which are never interpolated here.
_HINTS = {
    "meta": "直接向读者解释本期问题，略去写作过程",
    "claim": "限于日行情，不推测读者习惯、交易过程和动机，否定句也不用",
    "number": "用选样条件代替数量、日期和名次",
    "direction": "省去走势和符号判断，需要写比较对象和基准时才点明谁和谁比，别照写“比较对象”“基准”或另加说明句",
    "unsafe": "限于核验样本，避开因果、来源、入场等字眼和建议",
    "stance": "只写本段证据可检验的内容，不替作者作判断",
    "reference": "省去引用和花括号，事实句已有本机读数",
    "short": "补出本段证据到结论之间缺少的推理",
    "distribution": "限于已知净额和剔除范围，不猜成员间的差额大小",
    "history": "不代报检索结果，不向样本外推",
    "repeat": "只保留本处独有的信息，省去与别处相同的解释",
    "titles": "从本期对照里选与其余标题不同的疑问",
    "empty": "填入有具体含义的中文",
    "schema": "按空位填写单行文字，遵守字数和项数限制",
    "unit": "用指标名称代替数值和单位",
    "scope": "讲清比较时选用的名单和口径",
}


def _repair_direction(guide, feedback, key, index=1):
    # Single text fields can be flagged as a whole or as their first paragraph.
    codes = {item["code"] for item in feedback
             if item.get("field") == key and item.get("paragraph") in (None, index)
             and isinstance(item.get("code"), str)}
    advice = "".join(hint + "。" for code, hint in _HINTS.items() if code in codes)
    if not advice:
        return guide
    return guide + ("" if guide.endswith(("。", "？")) else "。") + advice


def edit_limits(turnover):
    if turnover:
        return _LIMITS + "也禁用集中、头部、尾部、少数、极端、分布、均匀、均衡、分散、主导、显著、悬殊、独占。"
    return _LIMITS


# Retain the original instructions for the copy-leak check on archived columns.
@dataclass(frozen=True)
class Desk:
    # The local calculation answers a numerical question. Each writer position
    # owns a different interpretation or a falsifiable boundary of the result.
    explain: str
    contrast: str


_DESKS = {
    "daily_cash": Desk("解释为什么算上涨占比时成交额不同的股票各算同一份",
                       "换成按金额衡量收涨范围，需要另取什么分组汇总，为什么全体均额不能代用"),
    "common_turnover": Desk("解释为何名单重合时两种金额口径不能当成独立印证",
                            "若要点名具体谁改为收涨，怎样按股票逐一配对，为什么只比收涨总数不够"),
    "historical_pairs": Desk("解释金额门槛改变了问题的分母，未入选的一对为什么不能充当反例",
                             "讲清名单切换前后高低对调的检索为什么还需要共同口径"),
    "daily_breadth": Desk("解释从末尾倒查和在整个窗口找最长记录，具体怎样选取起点",
                          "说明日历间隔和有效观测之间已知空日的区别，勿重列倒查规则"),
    "first_half_comparison": Desk("说明分段频率合并时权重从哪里来，只谈期数",
                                  "在后段内部假设只对调观测次序，解释频率与末端判定能否保留"),
    "breadth_range": Desk("解释窗口中位数能回答什么位置问题，别替末期排具体名次",
                          "解释为什么中断记在触发日而判定要看后项，末期如何处理"),
    "ma_and_daily": Desk("假定有历史合格的平盘股，用此前收盘均值推导何时它仍会站上含当日的均线",
                         "说明同日越线判断要配对核对，怎样的观测才足以证明两项指标不能互换"),
    "denominators": Desk("解释若拿更早收盘补齐缺口，为什么比较的窗口会错开",
                         "若要单看合格组内的收涨占比，应取谁作分母，和合格率有什么区别"),
    "eligibility_partition": Desk("说明把历史不足者并入合格未站上组会给哪项判断带来误读",
                                  "改为计算已确认站上者占全体的比例，为什么要用合格率折算"),
    "tail_sensitivity": Desk("从同一名单逐股求差解释为什么可以先合计再相减",
                             "说明为何同向要按成交额差判断，不能改按个股收盘涨跌筛选"),
    "tail_sizes": Desk("解释边界同值不能按代码随意取舍的统计理由，不假定本期有并列",
                       "如果某档同向候选不足，换入差额为零或异向成员会怎样改变检验条件"),
    "historical_net": Desk("说明相邻配对共享日期为何仍可能采用不同成员",
                           "分清折线上的跨期过零与检索的同一配对内跨零，解释比较对象"),
    "board_returns": Desk("解释等权为什么先按各股前收盘换算，不能直接平均价格差",
                          "说明未舍入值并列时名次如何由严格超过它的板块数决定"),
    "board_up_shares": Desk("假设另一个样本里有平盘者，解释误删平盘会改动哪个分母，别假定实际有平盘者",
                            "假设只调动涨跌幅大小，所有成员的收涨状态不变，解释哪张榜单的次序仍有变化余地"),
    "board_spread": Desk("解释首尾差能否识别居首板块的身份，以条件明确的对调作检验",
                         "说明为什么检索要求同组板块，板块集合相同能否保证板内样本相同"),
}

# Final questions are conditional tests on a fresh observation, not new claims.
_CLOSE = {
    "daily_cash": ("解释为什么配对次数不能替代每对的成交额差距", "新观测到齐且有共同样本时，两种口径下的平均每家成交额变化是否吻合"),
    "daily_breadth": ("解释逐日家数为何不能点名哪些成员贯穿一段记录", "有新观测且前后均有读数时，末尾长度与窗口达标总期数的差如何变"),
    "ma_and_daily": ("缺历史家数无法定位到具体缺失日期", "有新观测且仍可计算时，合格率与合格组的站上占比将怎样搭配"),
    "denominators": ("指出完整历史不能证明起点名单都留到末期", "若下次有新观测，缺历史组还能否容纳当日全部收涨者"),
    "tail_sensitivity": ("只用共同名单无法还原的逐日金额差成分", "若下次仍可剔除，中间档实取占比与预设比例相差多少"),
    "board_returns": ("假设板内有多名成员，仅凭等权均值能否确定个股涨跌幅极值", "若下次板块集合仍相同，两榜共同居首的板块有哪些"),
}


def _desks(evidence, axes):
    selected = [_DESKS[key] for key in axes]
    f = {row.id: row for row in evidence.facts}
    if axes[0] == "daily_cash":
        old, new = (int(f[k].value) for k in ("exited", "entered"))
        if old or new:
            selected[1] = Desk("分析前后两端独有成员的金额各算在哪边，若某端无人独有则该端不另扣",
                               "说明逐日与共同口径收涨比例为何可能不同，区分改变分子与只改变分母")
        elif int(f["common_count"].value) == 1:
            selected[1] = Desk(selected[1].explain, "共同名单仅含单个成员，能否用成交额差判定它是否收涨")
        if int(f["up_share"].numerator) in (0, int(f["up_share"].denominator)):
            selected[0] = Desk(selected[0].explain, "只看当日总额和家数，怎样核对全体的平均成交额而不冒充个体读数")
    if "denominators" in axes and not int(f["ma_missing"].value):
        selected[axes.index("eligibility_partition")] = Desk(
            "假设有历史合格者收盘恰等于均线，说明为什么它和低于均线者同组",
            "合格名单覆盖全体时，改用全体作分母会否改变已站上者的占比")
    if axes[0] == "board_returns":
        from .daily_measures import _board_rows
        _, ranks = _board_rows("board_returns", f)
        if all(int(row.value) == 1 for row in ranks.values()):
            selected[2] = Desk("若已知首尾差精确为零且板块集合已知，能否确定哪些板块居首",
                               selected[2].contrast)
    return selected


_STREAK_LEAD = "末期收涨家数与样本家数，不先问连续长度或能否延续"
_STREAK_SUMMARY = "摘要只答本期能否接续此前记录，注明样本范围，不列判定规则"


def _front(axes, work):
    angles = (work.sections[1][0].topic, work.sections[2][0].topic)
    opening = _OPENINGS[axes[0]]
    if axes[0] == "daily_breadth":
        opening = _STREAK_LEAD
    return {
        "title": "用具体的指标提出全篇核心疑问，最多十六字",
        "cover_line": "另起一个短的封面主题，最多十六字，用名词短语，别复写主备标题、封面副题或小标题",
        "alternatives": ["聚焦" + angle + "，用不预设答案的短标题，最多四十字" for angle in angles],
        "summary": "独立回答主问题，给出本期最重要的发现及适用范围，约六十字",
        "lead": "用一句简短提问引向紧接的首组读数，避免与主标题同义，限于" + opening,
    }


def orders(evidence: Evidence, axes):
    for job in _desks(evidence, axes):
        yield job.explain
        yield job.contrast
    yield from _CLOSE[axes[0]]
    work = allocate(evidence, axes)
    if axes[0] == "daily_breadth":
        yield _STREAK_SUMMARY
        yield _STREAK_LEAD
    for item in _front(axes, work).values():
        if isinstance(item, list):
            yield from item
        else:
            yield item
    for group in (*work.sections, work.ending):
        for task in group:
            yield task.guide


def brief(evidence, panels, charts, plan, synthetic, repair_scope, feedback):
    axes = tuple(p.series[0] for p in panels)
    validate_outline(axes, plan.sections)
    findings = build(evidence)
    work = allocate(evidence, axes)
    jobs = _front(axes, work)
    subtitle = _subtitle(evidence.topic.recipe, panels)
    question = plan.question
    if axes[0] == "daily_breadth":
        question += _STREAK_SUMMARY
    lines = [
        "选材角度：" + plan.angle, "主问题：" + question,
        "写一篇让普通读者看懂本期差别的中文财经专栏。只用下面的核验信息。封面副题已定为《" + subtitle + "》。",
        "读数、推论和图注均已写好。"
        "不复述实测或算式，不讲图的位置。每段只答指定问题，直接说明推理，不猜读者想法。"
        "每段两到三句为宜，先讲推理，必要时指出一种具体误读，说清即止，别正说反说或换词重讲。"
        "全文含已排好的读数与推导建议一千二百至一千八百字，不凑字。"
        "不猜交易动机、市场原因、新闻和个体表现。假设需标明，不把可能当成确实，不声称新的读数。",
        "统计方法：" + method(evidence.topic.recipe),
        "研究底稿只供核对。备查问题不是写作任务。全篇已答的主题不得在任何段落换说法重讲。",
    ]
    for panel, chart, part, result, fixed, pair in zip(
            panels, charts, plan.sections, findings, work.covered, work.sections, strict=True):
        if part.role != result.role or part.role != chart.id:
            raise ValueError("研究结论与图文位置不符")
        lines.append(f"{part.role}节《{panel.heading}》{part.relation}。{part.boundary}。"
                     f"已答：读数含{'、'.join(fixed.reading)}，推论含{'、'.join(fixed.finding)}（{result.brief}），图注含{fixed.caption}。")
        lines.append(part.role + " 备查：" + "；".join(part.tasks))
        jobs[part.role] = [task.guide for task in pair]
    jobs["caution"] = "仅用一句说明判断限度，" + work.ending[0].guide
    jobs["follow_up"] = "只提一个以新数据到齐为条件的具体追问，不预言结果，" + work.ending[1].guide
    if repair_scope is not None:
        kept = [task.topic for part, pair in zip(plan.sections, work.sections, strict=True)
                for i, task in enumerate(pair, 1)
                if part.role not in repair_scope or (repair_scope[part.role] is not None and i not in repair_scope[part.role])]
        kept.extend(task.topic for key, task in zip(("caution", "follow_up"), work.ending, strict=True)
                    if key not in repair_scope)
        if kept:
            lines.append("其余段已分工，不代答：" + "、".join(kept))
    lines.append("只写以下位置，各节数组依次填两段。标题和结尾也不暗示未经证实的前提。")
    fields = {}
    for key, task in jobs.items():
        if repair_scope is not None and key not in repair_scope:
            continue
        slots = None if repair_scope is None else repair_scope[key]
        if slots is not None:
            fields[key] = {str(i): "" for i in sorted(slots)}
            for i in sorted(slots):
                lines.append(f"{key} 第{i}项 " + _repair_direction(task[i-1], feedback, key, i))
        else:
            fields[key] = [""]*len(task) if isinstance(task, list) else ""
            text = "。另段：".join(task) if isinstance(task, list) else task
            lines.append(key + " " + _repair_direction(text, feedback, key))
    lines.append(edit_limits(axes[0] == "tail_sensitivity"))
    lines.append((_REPAIR if repair_scope is not None else "") + _FILL)
    return dict(instructions="\n".join(lines), mode="合成演练，非真实行情，禁止上传" if synthetic else "市场观察",
                **({"changes": fields} if repair_scope is not None else {"fields": fields, "question": evidence.topic.question}))
