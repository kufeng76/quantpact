"""Choose one explanatory question per figure after computing the observed comparisons."""
from .daily_column import _FILL, _REPAIR, _repair_direction, edit_limits
from .daily_content_plan import jobs as goals, plan as content_plan
from .daily_flow import active as matched_flow
from .daily_panels import _subtitle
from .daily_reading import method
from .daily_study import build


_MA = (
    "设某股今天平盘，推导此前窗口均价满足什么条件时它仍会站上含今天的均线",
    "假设改用各股最近可得的足量收盘，比较缺口位置不同和缺口完全相同的情形，说明相同笔数为何不能保证日期集合相同。不要断定起止日一定错开",
    "举一个前收盘低于今天而此前窗口均价高于今天的假设，解释为何同日收涨仍可能未站上",
)
_QUESTIONS = {
    "volume_breadth": (
        "做纯算术试验，名单、各股收涨状态和成交总额不变，两组都非空，从未收涨组划出可转移的非零成交额记到收涨组。说明哪项占比随之改变，哪项不动，别断言两种占比必定不同",
        "假设另有相邻观测，共同名单中既有始终收涨者也有其余成员。把共同名单的总额差拆成这两组各自的差，用其余组成交合计相等和不等的情形说明总差何时等于始终收涨组的差。不要改用各期不同名单",
        "假定相邻观测中间那天的成交额严格高于左右邻日。按后日金额须严格较高的条件，分别说明哪对入选，再考虑中间金额恰与后日相等时，后一对如何判定。不要推断统计独立性",
        "只凭日成交额无法辨明成交笔数和平均成交规模各自的作用，避开交易动机",
        "若新配对的两期共同成员非空，只追问这批共同成员的后期成交额合计是否高于前期，不改变原筛选定义",
    ),
    "breadth_streak": (
        "假定名单固定、各股收盘与前收盘固定，给某股换成仍符合价格关系的盘中高点。说明日末分类为何不变，再用收盘恰等于前收盘的边界解释分母和分子",
        "只在后段内部调换既有观测的达标标记，日期和已知空档不动。说明该段达标频率为何不变，再假设末位和前面某个标记不同且两者互换，解释从末位回数的结果。只论这个假设，不推断本期必有这样的组合，也不延伸到其他配对",
        "假设只移出窗口最早的读数且仍有剩余，说明按时间定位要删的那项、再按数值排序取中位数的步骤。分奇偶讨论，兼顾相同读数只删对应日期那项，不猜最早读数在排序中的位置",
        "假设收涨与未收涨者都有成交，只知道家数，能否确定收涨组占总成交额多少",
        "若下个观测完整且无空档，追问纳入后末尾连续达标的期数会怎样变化，不预设已有连续记录",
    ),
    "ma20_breadth": (*_MA,
        "指出未复权价格跨除权日的可比性限制，不暗示实际有除权",
        "若新观测齐备，追问固定在前后均合格的名单中有谁从未站上转到站上，只问家数"),
    "indicator_explainer": (_MA[1], _MA[2], _MA[0],
        "缺历史的家数不能告诉读者缺口落在哪天",
        "若新观测到齐，追问原来缺历史的收涨者里有多少开始具备均线资格，不假定该组有人"),
    "turnover_concentration": (
        "从逐股金额差与先合计再相减的关系解释为何这两种算法要求同一名单，不讲剔除",
        "若边界金额差相同却按代码先后取舍，解释为何换个编号就可能影响保留名单而不改变剔除金额",
        "假设有股票只在中间日期和后面日期出现，说明相邻配对分别重选共同成员如何影响可比性",
        "实际剔除是账面重算，不能说明被剔除者缺席时其余股票的交易行为",
        "新观测有共同样本且仍可剔除时，追问中间档实际剔除家数与目标相差多少",
    ),
    "board_rank": (
        "假设板内成员前收盘不同但收盘价差相同且非零，用这例子解释为何先求各自涨跌幅再等权平均",
        "假设仅改变已收涨成员的涨幅而不改变谁收涨，解释哪张榜有可能重新排位，别假定一定改名次",
        "为什么筛选同组板块的日期仍无法排除板内成员变动，说明进一步固定成员需要怎样配对",
        "板块均值无法揭示板内个股涨跌幅的离散程度，明确以多成员板块为前提",
        "新数据到齐且板块集合相同时，追问两榜共同居首的集合会怎么变，不预设存在共同首位",
    ),
}


def archived_tasks(recipe):
    # Retained for the controller's copy-leak check on prior editions.
    return _QUESTIONS[recipe]


def tasks(recipe, evidence=None):
    if evidence is None:
        return goals(recipe)
    if recipe != evidence.topic.recipe:
        raise ValueError("写作任务与证据题材不符")
    return content_plan(evidence).work


def brief(evidence, panels, charts, plan, synthetic, repair_scope, feedback):
    recipe = evidence.topic.recipe
    from .daily_article import resolve_text
    research = build(evidence, planned=True)
    fixed = sum(len(resolve_text(p.facts, evidence))+len(r.text) for p,r in zip(panels,research,strict=True))
    target = min(210, max(120, (1290-fixed-100)//3))
    selected = content_plan(evidence)
    work = selected.work
    lines = [
        "给普通读者写一篇中文财经专栏。主线是" + selected.focus + "。本期可证明的回答是" + selected.answer + "。",
        "统计方法：" + method(recipe),
        "封面副题已定为《" + _subtitle(recipe, panels) + "》。每节已有本期读数、交叉核对和图注。"
        "下列已知结论仅用于标题选角度和摘要，正文不复述实测。实测以研究结果为准，假设只为解释原理，不能当成本期事实。",
    ]
    jobs = {
        "title": "紧扣主线拟短题，限十六字。可直接概括发现或提出正文能回答的问题",
        "cover_line": "最多十六字的名词短语，突出阅读角度，不与主备标题、小标题或副题相同",
        "alternatives": ["从中间一节的实际比较另拟短题，建议十六字内，最多四十字",
                         "从末节的历史或范围另拟短题，建议十六字内，最多四十字"],
        "summary": "约六十字，直接回答主线，明确样本和比较对象。只写本期发现，不作归因，不罗列三节",
        "lead": "用一句短问引出首组读数中的一个信息，不列清单，不重复标题，不问推论、算式或历史。首组给出"
                + panels[0].supplied,
    }
    for part, chart, panel, result, task in zip(plan.sections, charts, panels, research, work[:3], strict=True):
        if part.role != chart.id or chart.id != result.role:
            raise ValueError("图位与研究不符")
        # Measured intersections take precedence over earlier marginal bounds.
        relation = part.relation
        if matched_flow(chart):
            # The graphic now owns all four cells. Do not supply hypothetical
            # changes to empty exclusive groups as fresh observations.
            relation = "，".join(relation.split("，")[:2]) + "。配图按前后是否收涨交叉分组"
        elif panel.series[0] in ("denominators", "eligibility_partition"):
            relation = relation.partition("，")[0]
        lines.append(f"{part.role}节《{panel.heading}》已写{panel.supplied}。{relation}。{result.brief}。")
        jobs[part.role] = [task]
    jobs["caution"] = "只用一句给出适用限制。" + work[3]
    jobs["follow_up"] = "只写条件明确的问句。" + work[4]
    lines.extend([
        "主备标题、封面和导语都只描述比较，不追问原因或用为何、为什么、何以、成因等词，不预设名单变化或事件发生。假设例子明确限定条件，不把可能写成必然。"
        "读者只看到文中的图和文字，不引导查阅未刊出的表格或名单。区分无法判断日期是否相邻和日期确实不相邻。提出后续问题时写明需要哪些新记录。"
        "每节只补一段有用的解释，紧跟该节核算，每段只答指定问题。用日常表达，别自造简称。明确日期先后、分组和分母，避免指代不清。"
        f"每段约{target}字，最多两百五十字。前提和每步推理各讲一次，每段两到三句为宜，注意可能的误读，讲清即停，禁止末句重述，不凑字。"
        "含本机读数和研究全文建议一千二百至一千八百字。不讲制作过程，不预测，不猜交易动机。",
        "只填以下空位。各节是仅有一个元素的数组，每个元素写成单行，不能换行。",
    ])
    fields = {}
    for key, task in jobs.items():
        if repair_scope is not None and key not in repair_scope:
            continue
        positions = None if repair_scope is None else repair_scope[key]
        if positions is not None:
            fields[key] = {str(i): "" for i in sorted(positions)}
            for i in sorted(positions):
                lines.append(f"{key} 第{i}项 " + _repair_direction(task[i-1], feedback, key, i))
        else:
            fields[key] = [""]*len(task) if isinstance(task, list) else ""
            text = "。另题：".join(task) if isinstance(task, list) else task
            lines.append(key + " " + _repair_direction(text, feedback, key))
    lines.extend([edit_limits(recipe == "turnover_concentration"), (_REPAIR if repair_scope is not None else "") + _FILL])
    return dict(instructions="\n".join(lines), mode="合成演练，非真实行情，禁止上传" if synthetic else "市场观察",
                **({"changes": fields} if repair_scope is not None else {"fields": fields, "question": evidence.topic.question}))
