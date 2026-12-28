"""Evidence-first copy stage. The controller owns the bound evidence and outline."""
from datetime import datetime, timezone
import json
import re
from typing import Annotated

from pydantic import Field, ValidationError

from .daily_archived_copy import ARCHIVED_INSTRUCTIONS, archived_relations
from .daily_article import (TOKEN, Critique, Outline, RepeatPairs, Section, _canonical, check_outline, copy_digest,
                            reader_sentences, reference_id, reference_texts, resolve_text, validate_copy)
from .daily_column import (_COPY, _FILL, _HINTS, _OPENINGS, _REPAIR, _repair_direction, brief, edit_limits, orders)
from .daily_panels import (_PLANS, _ROLES, _SUBTITLES as _SUBTITLES, _original_panels as _original_panels, _panels as bind_panels,
                           _subtitle, calculation_digest, finding_token, plan_panels)
from .daily_evidence import evidence_digest
from .daily_editorial import assignments, writing_frame
from .daily_overlap import writer_note
from .daily_images import check_chart_specs
from .daily_policy import DailyPolicy, _effective_settings, allowed
from .daily_reading import figures, method
from .daily_story import Story, story
from .daily_study import current_layout
from .daily_types import Article29, Block, Cover, DailyModel, Evidence, Text


Alternative = Annotated[Text, Field(max_length=40)]
Paragraph = Annotated[Text, Field(max_length=250)]
Passage = tuple[Paragraph, Paragraph, Paragraph]


class Prose(DailyModel):
    title: Annotated[Text, Field(max_length=16)]
    alternatives: tuple[Alternative, Alternative]
    summary: Annotated[Text, Field(max_length=150)]
    lead: Annotated[Text, Field(max_length=200)]
    observation: Passage
    comparison: Passage
    context: Passage
    caution: Annotated[Text, Field(max_length=240)]
    follow_up: Annotated[Text, Field(max_length=240)]


class Column(Prose):
    """Second generation, with a distinct cover and two author paragraphs per figure."""
    cover_line: Annotated[Text, Field(max_length=16)]
    observation: tuple[Paragraph, Paragraph]
    comparison: tuple[Paragraph, Paragraph]
    context: tuple[Paragraph, Paragraph]


class Study(Column):
    """A single authored explanation follows each protected comparison."""
    observation: tuple[Paragraph]
    comparison: tuple[Paragraph]
    context: tuple[Paragraph]


def prose_schema(data):
    if (isinstance(data, dict) and "cover_line" in data
            and sum(isinstance(data.get(k), (list, tuple)) and len(data[k]) == 1 for k in _ROLES) >= 2):
        return Study
    # A version is pinned by the field set, not by the model or the topic.
    return Column if isinstance(data, dict) and "cover_line" in data else Prose


def _panels(evidence, source=None, *, legacy_pair=False):
    plans, charts = bind_panels(evidence, source, legacy_pair=legacy_pair)
    check_chart_specs(charts, evidence)
    return plans, charts


def _prepare(evidence: Evidence, source=None, *, legacy_pair=False, planned=False, stable=False):
    if (not {"limits", "independent", "counterexamples"} <= {c.id for c in evidence.checks}
            or any(c.status != "verified" for c in evidence.checks)):
        raise ValueError("缺少独立核验记录，请补查证据")
    if legacy_pair:
        if source is not None or evidence.topic.recipe != "volume_breadth":
            raise ValueError("旧版共同名单只用于尚无原稿的成交额题")
        plans, charts = _panels(evidence, legacy_pair=True)
    else:
        plans, charts = _panels(evidence, source)
        if planned and source is None:
            plans, charts = plan_panels(evidence, plans, charts, dict.fromkeys(_ROLES, 0) if stable else None)
            check_chart_specs(charts, evidence)
    sections = tuple(Section(block_id=role, purpose=p.heading, references=tuple(
        reference_id(k) for k in TOKEN.findall(p.facts)))
        for role, p in zip(_ROLES, plans, strict=True))
    outline = Outline(evidence_digest=evidence_digest(evidence), question=evidence.topic.question, sections=sections)
    check_outline(outline, evidence)
    return outline, plans, charts


def editorial_outline(evidence: Evidence, *, source=None, legacy_pair=False) -> Outline:
    return _prepare(evidence, source, legacy_pair=legacy_pair)[0]


_FIELDS = {
    "title": "点出指标与本期值得追问的发现，不预设答案，含标点最多十六字",
    "alternatives": ["从对照中挑一种可能的误读发问，不代读者表态，最多四十字", "从样本边界另拟短题，最多四十字"],
    "summary": "约六十字，独立回答标题，点明本期样本、最有用的发现和限度，不借助下文或图号，不改写封面副题",
    "lead": "一句短问，三十字左右，只问紧跟的首段事实句能直接回答的本期问题，不设假设，不讲算法，不重复标题和小标题",
}

# Limit the lead to the very next printed observation. The issue's angle may
# depend on a later chart, especially for the explainer and the board rankings.
_ENDINGS = {
    "historical_net": ("若有成员只在某端出现，仅靠共同净额能否还原逐日总额差", "下次换档时，实取占比与预设比例相差多少"),
    "historical_pairs": ("配对按次计，能否从次数读出成交额差距大小", "下次若共同名单非空，逐日与共同名单的成交额差是否相等"),
    "board_spread": ("板块集合相同，能否确认板内成员也相同", "下次同组板块的等权首位有无并列"),
    "breadth_range": ("逐日家数能否识别跨日反复收涨的具体成员", "窗口滚动后，末期占比和新窗口中位数相距多远"),
    "eligibility_partition": ("估计站上与收涨的重合上限时，应采用哪个群体的家数代替合格家数", "下次可算时，站上占比与中点的距离如何变化"),
    "ma_and_daily": ("历史不足的家数能否定位缺口在哪天", "窗口滚动后合格家数占当日样本的比例怎样变"),
}

_OVERLAP = "交集核算仅供判断条件是否适用。若任务含假设，先分清实际与假设，不要直接抄结论。"
_STYLE = (
    "给普通读者写中文财经专栏。写前先找本期最值得追问的差别，用事实和对照交叉核对，别写成操作教程。"
    "标题提出主问题，导语只引出眼前的数字。摘要能独立读懂，封面副题、小标题及各图都已排好。"
    "每节的顺序是本机事实句、你的解读、图和图注。图只画汇总，图注专管读图位置，正文只补读者看过数据仍不知道的推理。"
    "关系、统计定义和边界供核对，不复述实测、检索结果、图注或读图步骤。不猜具体读数、日期、个体或板块名称。"
    "解读每段只答对应的一个问题，每段只增加一个结论，直接推理，不重复题干，不用能、是、不能单独成句。"
    "不要每段两到三句来回解释，不用“换句话说”补字。"
    "局限只写一句，直接说明还缺哪项证据或哪一步无法判定，不再解释题意。摘要不提前复述这句局限。"
    "假设只用于检验边界，明说条件与不变量，不能冒充本期事实。严格区分原值和舍入显示，不能从图上相等推出精确相等。"
    "全文一千二百至一千八百字，按含事实句的正文计，不含图注、标题和摘要。篇幅取决于证据，不为凑字扩写。"
    "只写中文，语气克制，不以身说法，不揣测读者心理、交易动机或盘中过程，不编个股、人物、经历。"
    "不手写数值、方向、走势、因果、建议、预测和来源。"
)
_POLISH = (
    "同一结论在全篇只论证一次，解读与结尾分别承担推导和局限。"
    "交稿前静默精编。逐句试删，删后不损失可验证信息的句子直接删。每个结论只留在最有证据的一处。"
    "每个问句都要能在本期找到依据，不假定某种成员存在。备选题用不同疑问，不给问句附带断言。"
    "末尾只留判断限度和下次问题。回看各节首句和配图的已有内容，查每段有没有独立的新信息。反例、标题和问句也要检查隐含的日期、样本和分母。"
)

# Retired writing prompts are never sent to the model. Keep blocking literal copies.
_RETIRED_STYLE = (
    "解读每段只答对应的一个问题，每段只增加一个结论",
    "直接从已有证据往前走，不重列题干或整节概述",
    "先讲清一条有用的推论", "不必每段两到三句", "仅在引入新检验或新限制时续写，不以换个说法再总结",
    "解读平均约百字，按信息量长短交错", "同段不以换个说法作结",
    "特别查定义与例子、前提与结论、结尾与前文是否同义，不用“换句话说”补字",
    "通常每段两到三句，首句落到具体区别，下一句交代怎样验证或由此多知道什么",
    "若两句互为正反、同义或仅换主语，合为一句",
    "给普通读者写克制的中文财经专栏",
    "写前交叉核对本期关系、统计定义和配图",
    "标题问大问题，导语把视线落在当期，首屏随即给数字",
    "每节开头已有本机事实句，后面才是你写的解读，节末配图",
    "本期关系供判断，边界限定推理范围",
    "正文只补读数的意义，不复述实测、检索结果或图注，不重教读图步骤",
    "切口只用来取舍材料，不另作答",
    "本机已报反例检索，除指定的检验外不再补例或重述结论",
    "解读每段只答对应的疑问，不写问句",
    "直接接着已有事实推理，不先概括整节，不替后段作答",
    "用已给关系推理，不猜具体读数、日期、个体或板块名称",
    "仅在检验边界时酌用假设",
    "条件例证须明说假设、哪些量固定、哪些可变，不可将假设写成本期事实，不能由分组总数杜撰成员身份",
    "别用“才能”拼接条件",
    "全文目标一千二百至一千八百字，按正文含事实句计，不含图注、标题和摘要",
    "解读每段两到三句，平均约一百一十字，可长短交错",
    "不用套话，不以身说法，不虚构个股、人物、经历或事件，不揣测读者心理和习惯",
    "不手写实际数值、方向、走势、因果、预测、建议或来源",
    "交易动机与盘中过程不可知，不展开",
    "图只画汇总，不把图外事实当作图示，不要求读者查原表或从舍入读数反推精确家数",
    "交稿前静默精编，不输出思路",
    "核对标题、备选、摘要和问句暗含的条件，按已给关系逐句核对样本、分母和严格边界",
    "同一定义只解释一次",
    "逐段对照事实句和图注，删去相邻句里同义、正反复述的部分，不用“换句话说”补字",
    "篇幅不足只补缺失的推理，不按句数填充",
    "末尾只留判断限度和下次可核对的新问题，不回顾前文",
)

def _guides(panels, plan: Story):
    fields = {**_FIELDS, "alternatives": list(_FIELDS["alternatives"])}
    fields["lead"] += "，范围限于" + _OPENINGS[panels[0].series[0]]
    fields.update({section.role: list(section.tasks) for section in plan.sections})
    limit, question = _ENDINGS[panels[-1].series[0]]
    fields["caution"] = "约五十字，用陈述句指出判断的限度，回答" + limit
    fields["follow_up"] = "约四十字，留一个下次能核对的新问题，用问句收尾，" + question
    return fields


def _editorial_guides(evidence, panels, plan):
    guides = _guides(panels, plan)
    axes = tuple(p.series[0] for p in panels)
    work, angles, same_pair = assignments(evidence, plan, axes)
    guides["alternatives"] = [guide + "，只问" + angle + "，不预设结果"
                              for guide, angle in zip(_FIELDS["alternatives"], angles, strict=True)]
    if axes[-1] == "eligibility_partition":
        guides["follow_up"] = "约四十字，留一个下次能核对的新问题，若两项可算，收涨和站上各自离中点的距离之差会怎样变"
    return guides, work, axes, same_pair


def _local_sections(evidence, panels):
    """Local readers use verified numbers. Host writing requests omit this map."""
    sections = {role: {"heading": p.heading, "facts": resolve_text(p.facts, evidence)}
                for role, p in zip(_ROLES, panels, strict=True)}
    if evidence.topic.recipe == "board_rank":
        refs = reference_texts(evidence)
        for role, prefix in (("observation", "board_return_rank_"), ("comparison", "board_up_rank_")):
            sections[role]["ranks"] = "，".join(v for k, v in refs.items() if k.startswith(prefix))
    return sections


def writer_material(evidence: Evidence, policy: DailyPolicy, *, synthetic: bool,
                    repair_scope=None, repair_feedback=(), legacy_pair=False, column=False, prior_schema=None) -> dict:
    """Only a trusted controller selects rehearsal input or the actual model destination."""
    settings = _effective_settings(policy.root)
    if (type(synthetic) is not bool or settings.paused or policy.account_alias != evidence.issue.account_alias
            or (synthetic and settings.mode != "rehearsal")
            or (not synthetic and not allowed(policy, "model_summary", evidence.issue, datetime.now(timezone.utc)))):
        raise PermissionError("当前任务或模型未获汇总许可")
    planned = column and prior_schema is not Column and any(f.id.startswith("joint_") for f in evidence.facts)
    _, panels, charts = _prepare(evidence, legacy_pair=legacy_pair, planned=planned, stable=planned)
    plan = story(evidence)
    if column:
        make_brief = brief
        if planned:
            from .daily_study_brief import brief as make_brief
        material = make_brief(evidence, panels, charts, plan, synthetic, repair_scope, repair_feedback)
        if repair_scope is None:
            material.update(sections=_local_sections(evidence, panels), as_of=evidence.issue.as_of,
                            contrast=evidence.topic.contrast)
        return material
    guides, work, axes, same_pair = _editorial_guides(evidence, panels, plan)
    recipe = evidence.topic.recipe
    descriptions = figures(charts)
    instructions = ["本期切口，供选材，不用作导语：" + plan.angle,
                    "主问题：" + plan.question, _STYLE, "统计定义：" + method(recipe),
                    "已排好封面副题《" + _subtitle(recipe, panels) + "》与下列小标题、图题和图注，正文勿复述。"]
    section_notes = {}
    for section, panel, chart in zip(plan.sections, panels, charts, strict=True):
        if section.role != chart.id:
            raise ValueError("论证与图位不符")
        section_notes[section.role] = (
            f"{section.role}节《{panel.heading}》事实句已给{panel.supplied}。"
            f"本期关系：{section.relation}。边界：{section.boundary}。"
            f"配图《{chart.title}》：{descriptions[chart.id]}。图注已给读图位置：{panel.reading}"
        )
    instructions.append("每节任务以分号分隔，依次对应段落。分工按同样顺序列出，每项只在指定段处理，"
                        "其余段不用铺垫、回顾或预告。只写末行要求的部分，不照抄。")
    instructions.extend(f"{role}分工：" + "｜".join(items) for role, items in work.items())
    fields = {}
    for key, guide in guides.items():
        # Keep the local fact/figure brief next to its writing slots. A patch
        # still needs the other sections' scopes, never their rejected prose.
        if key in section_notes:
            instructions.append(section_notes[key])
        if repair_scope is not None and key not in repair_scope:
            continue
        slots = repair_scope[key] if repair_scope is not None else None
        if slots is not None:
            fields[key] = {str(i): "" for i in sorted(slots)}
            for i in sorted(slots):
                direction = _repair_direction(guide[i-1], repair_feedback, key, i)
                instructions.append(f"{key} 第{i}项 {direction}")
            continue
        if isinstance(guide, list):
            fields[key] = [""] * len(guide)
            directions = "；".join(guide)
        else:
            fields[key], directions = "", guide
        if repair_scope is not None:
            directions = _repair_direction(directions, repair_feedback, key)
        instructions.append(key + " " + directions)
    if recipe in ("ma20_breadth", "indicator_explainer"):
        instructions.append("历史不足意味着不能判断是否站上。分开写缺少判定条件与有资格但未站上，交集只讨论合格组内可证的范围。")
    if recipe == "volume_breadth":
        instructions.append("核对量纲。等家数下总额差除以家数才是均额差，家数不等时分别求均额。对照逐日和交集时分别写清名单和金额条件。")
    if note := writer_note(evidence):
        instructions.append(_OVERLAP + note)
    length = sum(len("".join(resolve_text(p.facts, evidence).split())) for p in panels)
    instructions.extend(writing_frame(axes, same_pair, length))
    instructions.append(_POLISH)
    instructions.append(edit_limits(recipe == "turnover_concentration"))
    if repair_scope is not None and recipe in {"turnover_concentration", "volume_breadth"}:
        instructions.append("解释成交额时只谈金额合计、样本范围和统计条件。")
    instructions.append((_REPAIR if repair_scope is not None else _COPY) + _FILL)
    instructions = "\n".join(instructions)
    mode = "合成演练，非真实行情，禁止上传" if synthetic else "市场观察"
    if repair_scope is not None:
        return {"mode": mode, "instructions": instructions, "changes": fields}
    return {"instructions": instructions, "mode": mode,
            "question": evidence.topic.question, "as_of": evidence.issue.as_of, "contrast": evidence.topic.contrast,
            "sections": _local_sections(evidence, panels), "fields": fields}


def writer_prompt(evidence: Evidence, policy: DailyPolicy, *, synthetic: bool) -> str:
    material = writer_material(evidence, policy, synthetic=synthetic)
    instructions = material.pop("instructions")
    fields = material.pop("fields")
    return ("已核验的背景，仅供核对，不复述。\n" + json.dumps(material, ensure_ascii=False)
            + "\n" + instructions + "\n" + json.dumps(fields, ensure_ascii=False))


class RejectedEdit(ValueError):
    """Only local field names and constant check identifiers may leave the failing edit."""
    def __init__(self, field, check, message):
        self.field = field if field in Study.model_fields else "fields"
        self.check = check
        super().__init__(message)


class WriterError(ValueError):
    """Safe field feedback. Never include pasted text, unknown keys or private preferences."""
    def __init__(self, feedback: list[dict]):
        self.feedback = feedback
        super().__init__("请修正标出的写作字段")


def parse_prose(payload: str | dict) -> Prose:
    schema = Prose
    try:
        raw = payload if isinstance(payload, str) else json.dumps(payload, allow_nan=False)
        schema = prose_schema(json.loads(raw) if isinstance(payload, str) else payload)
        return schema.model_validate_json(raw)
    except ValidationError as exc:
        errors = exc.errors(include_input=False)
    except (ValueError, TypeError):
        errors = [{"loc": ()}]
    feedback = []
    for error in errors[:32]:
        loc = error["loc"]
        key = loc[0] if loc and loc[0] in schema.model_fields else "fields"
        limit = error.get("ctx", {}).get("max_length")
        reason = f"字段最长 {limit} 字" if limit else "字段缺失、类型或长度不符，或含额外内容"
        index = loc[1] + 1 if len(loc) == 2 and isinstance(loc[1], int) else None
        if error.get("type") == "too_long":
            reason = f"数组须有 {limit} 项"
        feedback.append({"field": key, "paragraph": index, "sentence": None, "code": "schema", "reason": reason,
                         "suggestion": _FIELDS.get(key, "仅按 fields 里的字段提交完整 JSON 对象")})
    raise WriterError(feedback)


# Only scan model prose. Trusted headings may explain a two-period sample.
# Preserve relative time expressions such as 下一期 and 每一次.
_MEASURE = re.compile(
    r"(?:[零二两三四五六七八九十百千万亿]|(?<![每这那同上下前后另逐统])一)(?:多|余|来)?"
    r"(?:期|次|名|对|个?(?:有效)?观测|个(?:交易日|板块|样本|名次|周期))"
    r"|(?:[零二两三四五六七八九十百千万亿]|(?<![每这那同上下前后另逐统])一)(?:多|余)?"
    r"(?:(?:个|位|条|支)?(?:成员|股票|名字|标的|企业|公司)"
    r"|(?:个|位|条|支)(?:了|吗|呢|而已)?(?=$|[，,、：:！？。；]))"
    r"|(?:剔除|去掉|划去|划掉|排除|移除|选取)(?:了|前)?[零一二两三四五六七八九十]"
    r"|(?:排名|名列|位列|排在|位居|排名为)第?[零一二两三四五六七八九十]"
    r"|第[零一二两三四五六七八九十](?:名|位|的|是|为|[，,、：:]|$)"
)


_META = re.compile(
    "审校|审稿|修订建议|异议|原句|替换后|复核通过|"
    "每段只写|每段参考|分号续写|同义句拼成|分工按同样|只在指定段|开篇的读数已给|另拟短题|"
    "程序|写作要求|提示语|主证据|每段约|每段写|最多.{0,5}字|用自己的话写|填入正文|字段|"
    "返回对象|提交稿件|备选标题|原样保留|切入点是|本期切口|本期关系|原创文字|写作提示|段号键|写作提纲|勿照抄|字符串"
)
_CLAIM = re.compile(
    "逐笔|每笔|买卖单|成交单据|交易单据|交易明细|成交明细|委托单|订单簿|资金流|"
    "常被|(?:读者|人们|大家|投资者|我们)(?:经常|通常|常常|往往|习惯)|(?:很多|许多|不少)人(?:会|习惯|常)|"
    "大幅波动|资金.{0,6}(?:流入|涌入|流出|出逃|撤离)|市场情绪.{0,4}(?:升温|回暖|降温|转冷)"
)


# Free prose never needs to assert the sign or the distribution of the net amount.
_DIRECTION = re.compile(
    "反向|逆向|逆转|翻转|走强|走弱|转强|转弱|增长|下滑|攀升|缩小|骤降|飙升|"
    "变号|正负|正值|负值|正数|负数|由[正负]|变[正负]|(?:净额|净变化|原值|结果|差额).{0,6}为[正负]|异号|同号|"
    "相反|符号.{0,6}(?:不同|一致|相同)|方向.{0,6}(?:一致|相同|不同)|一致方向|真实方向|方向(?:变了|改变|翻转|扭转)"
)
_DISTRIBUTION = re.compile("集中|头部|尾部|少数|极端|分布|均匀|均衡|分散|主导|显著|悬殊|独占|大量微小|数值密集")
_HISTORY = re.compile("未发现|未找到|没有找到|没有反例|无反例|未提供反例|普遍规律|必然|每次都出现")
_REASONS = {
    "meta": "混入写作提示或流程说明", "claim": "缺少依据的市场判断",
    "number": "不要手写数量和比例", "direction": "不要手写方向和符号",
    "reference": "只写解读，不接收引用", "repeat": "与其他字段重复",
    "distribution": "实际剔除范围可能远超预设，净额不能证明成员的分布",
    "history": "反例检索由程序报告，不能外推",
}


def _correction(field, code, sentence=None, paragraph=None, reason=None):
    return {"field": field, "paragraph": paragraph, "sentence": sentence, "code": code,
            "reason": _REASONS.get(code, reason),
            "suggestion": _HINTS.get(code, _FIELDS.get(field, "请控制器复查固定证据句或图位"))}


def _feedback(issue, locations, schema=Prose):
    key, sentence, paragraph = issue.block_id, issue.sentence, None
    if key in _ROLES and sentence:
        key, paragraph, sentence = locations[key][sentence-1]
    if key.startswith("alternative."):
        paragraph, key = int(key.split(".")[1])+1, "alternatives"
    if key == "cover.title":
        key = "cover_line" if issubclass(schema, Column) else "title"
    if issue.code == "short":
        key = "observation"
    if key not in schema.model_fields:
        key = "controller"
    return _correction(key, issue.code, sentence, paragraph, issue.basis)


def _instruction_fragments(prose, evidence, planned):
    recipe = evidence.topic.recipe
    plan = story(evidence)
    fields = _guides(_PLANS[recipe], plan)
    guides = [guide for v in fields.values() for guide in (v if isinstance(v, list) else [v])]
    current, work, axes, same_pair = _editorial_guides(evidence, _PLANS[recipe], plan)
    if isinstance(prose, Column):
        guides.extend(orders(evidence, axes))
    guides.extend(current["alternatives"])
    guides.append(current["follow_up"])
    # Variable word targets are caught by _META. Do not block individual facts
    # or short topical labels when the author uses them in a natural sentence.
    for line in writing_frame(axes, same_pair, 0):
        guides.extend(line.rstrip("。").split("。"))
    guides.extend("｜".join(group) for group in work.values())
    guides.extend((_STYLE + _POLISH).rstrip("。").split("。"))
    if note := writer_note(evidence):
        # A natural conclusion from the facts is valid in earlier editions.
        # Only the instructions, not the opening calculation, are boilerplate.
        guides.extend(_OVERLAP.rstrip("。").split("。"))
        guides.extend(note.rstrip("。").split("。")[1:])
    if isinstance(prose, Study):
        from .daily_study_brief import archived_tasks, tasks
        guides.extend(archived_tasks(recipe))
        if planned:
            guides.extend(tasks(recipe))
            for task in (*tasks(recipe, evidence), *archived_tasks(recipe)):
                guides.extend(part for part in re.split("[。！？；]", task) if len(part) >= 10)
    guides.extend(_HINTS.values())
    guides.append(_FIELDS["lead"])
    guides.extend(ARCHIVED_INSTRUCTIONS)
    guides.extend(_RETIRED_STYLE)
    for section in plan.sections:
        guides.extend((section.relation, section.boundary))
        guides.extend(archived_relations(section.relation))
        if recipe == "breadth_streak" and section.role == "context":
            # The old relation ended before the recent intersection was added.
            guides.append(section.relation.partition("，最近共同占比")[0])
    # Compare inside sentence spans. The question mark ends the span.
    return {g.rstrip("？") for g in guides}


def _prose_issues(prose, evidence, *, planned=False):
    guides = _instruction_fragments(prose, evidence, planned)
    recipe = evidence.topic.recipe
    previous = set()
    for field, value in prose.model_dump().items():
        for n, text in enumerate(value if isinstance(value, tuple) else (value,), 1):
            if (planned and field in ("title", "alternatives", "cover_line", "lead")
                    and re.search(r"为什[么麽]|为何|何以|原因|缘何|成因|背后推手|谁在驱动", "".join(text.split()))):
                yield _correction(field, "unsafe", paragraph=n, reason="本期数据仅能作描述性比较，请收窄提问范围")
            if text.strip() in previous:
                yield _correction(field, "repeat", paragraph=n)
            previous.add(text.strip())
            if isinstance(prose, Column) and (text.splitlines() != [text] or not _canonical(text)):
                yield _correction(field, "schema", paragraph=n, reason="每个写作位置只填一段中文，不换行")
            elif isinstance(prose, Study) and current_layout() and text.rstrip().endswith(("；", "，", "、", "：")):
                yield _correction(field, "schema", paragraph=n, reason="段尾不能留下未完的标点")
            elif field in {"title", "cover_line"} and "\n" in text:
                yield _correction(field, "schema", reason="封面标题不能换行")
            yield from _sentence_issues(field, n, text, recipe, guides)


def _sentence_issues(field, n, text, recipe, guides):
    for i, sentence in enumerate(re.split("[。！？；\n]", text), 1):
        compact = "".join(sentence.split())
        if "{" in sentence or "}" in sentence:
            yield _correction(field, "reference", i, n)
        if _META.search(compact) or any(guide in compact for guide in guides):
            yield _correction(field, "meta", i, n)
        if _CLAIM.search(compact):
            yield _correction(field, "claim", i, n)
        if _MEASURE.search(compact):
            yield _correction(field, "number", i, n)
        if _DIRECTION.search(compact):
            yield _correction(field, "direction", i, n)
        if recipe == "turnover_concentration" and _DISTRIBUTION.search(compact):
            yield _correction(field, "distribution", i, n)
        if _HISTORY.search(compact):
            yield _correction(field, "history", i, n)


def _parts(role, panel, prose):
    if role == "observation":
        yield "lead", None, prose.lead
    yield "controller", None, panel.facts
    if isinstance(prose, Column):
        yield "controller", None, "{{" + finding_token(role, isinstance(prose, Study), panel.revised, panel.planned, panel.mask) + "}}"
    for n, text in enumerate(getattr(prose, role), 1):
        yield role, n, text
    if role == "context":
        yield "caution", None, prose.caution
        yield "follow_up", None, prose.follow_up


def _assemble(evidence, outline, prose, source, *, legacy_pair=False, planned=False, stable=False):
    """Bind structure and fact sentences. Do not publish before checking the selected layout."""
    if planned and (not isinstance(prose, Study) or legacy_pair):
        raise ValueError("内容规划需要完整的联合研究")
    expected, plans, charts = _prepare(evidence, source, legacy_pair=legacy_pair, planned=planned, stable=stable)
    if source is not None and isinstance(prose, Column) != (source.schema_id == "column29"):
        raise ValueError("写作结构与原稿不符")
    if outline != expected:
        raise ValueError("提纲与本期证据不符")
    return _bind(evidence, prose, outline, plans, charts)


def _bind(evidence, prose, outline, plans, charts):
    blocks, locations = [], {}
    for role, p in zip(_ROLES, plans, strict=True):
        parts = list(_parts(role, p, prose))
        # validate_copy numbers sentences in the assembled block, including empty splits.
        locations[role] = [(name, n, i) for name, n, text in parts
                           for i, _ in enumerate(re.split("[。！？；\n]", text), 1)]
        blocks.append(Block(block_id=role, heading=p.heading, text="\n".join(text for _, _, text in parts)))
    masks = {k: p.mask for k,p in zip(_ROLES, plans, strict=True)} if plans[0].mask is not None else None
    article = Article29(schema_id="column29" if isinstance(prose, Column) else "article29",
                        calculation_digest=calculation_digest(evidence, study=isinstance(prose, Study),
                                                              revised=plans[0].revised, planned=plans[0].planned, masks=masks)
                        if isinstance(prose, Column) else None,
                        title=prose.title, alternatives=prose.alternatives, summary=prose.summary,
                        blocks=tuple(blocks), chart_specs=charts,
                        cover=Cover(title=prose.cover_line if isinstance(prose, Column) else prose.title,
                                    subtitle=_subtitle(evidence.topic.recipe, plans)),
                        evidence_digest=outline.evidence_digest, style_version="plain")
    check_outline(outline, evidence, article)
    return article, locations


def _checked(article, locations, evidence, prose, *, banned_words, rejected=()):
    from .daily_panels import is_planned
    feedback = list(_prose_issues(prose, evidence, planned=is_planned(article)))
    # A broken slot can shift every subsequent row. Do not turn the resulting
    # layout error into permission to rewrite an otherwise valid section.
    if isinstance(prose, Column) and any(f["code"] == "schema" for f in feedback):
        raise WriterError(feedback[:32])
    for issue in validate_copy(article, evidence, banned_words=banned_words, rejected=rejected):
        item = _feedback(issue, locations, type(prose))
        if len(feedback) >= 32:
            break
        if item not in feedback:
            feedback.append(item)
    if feedback:
        raise WriterError(feedback[:32])
    return article


def compose(evidence: Evidence, outline: Outline, prose: Prose, *, banned_words=(), rejected=(),
            source: Article29 | None = None, legacy_pair=False, planned=False, stable=False) -> Article29:
    article, locations = _assemble(evidence, outline, prose, source, legacy_pair=legacy_pair,
                                   planned=planned or stable, stable=stable)
    if source is not None and source.chart_specs != article.chart_specs:
        raise ValueError("配图与本机版式不符")
    return _checked(article, locations, evidence, prose, banned_words=banned_words, rejected=rejected)


class _Edit(DailyModel):
    slot: Text
    quote: Paragraph
    replacement: Annotated[str, Field(max_length=250)]


class _GroupedEdit(_Edit):
    covers: Annotated[tuple[Annotated[int, Field(ge=1, le=100)], ...], Field(min_length=1, max_length=100)]


_Changes = (Annotated[tuple[_Edit, ...], Field(min_length=1, max_length=100)]
            | Annotated[tuple[_GroupedEdit, ...], Field(min_length=1, max_length=100)])


class _PairedEdits(RepeatPairs):
    # Replay receives only the stored edits. Keep their exact pair authority with them.
    changes: _Changes


class Edits(DailyModel):
    edits: _Changes | _PairedEdits


def _targets(evidence, prose, source=None, *, critique=None):
    """Count nonempty sentences in the reader's fields, including protected, expanded facts."""
    outline, panels, charts = _prepare(evidence, source)
    if source is not None or critique is not None:
        article, _ = _bind(evidence, prose, outline, panels, charts)
        if source is not None and article != source:
            raise ValueError("改稿目标与原稿不符")
        if critique is not None and critique.copy_digest != copy_digest(article):
            raise ValueError("审稿意见与原稿不符")
    fields = {"title": [("title", None, prose.title)], "summary": [("summary", None, prose.summary)]}
    if isinstance(prose, Column):
        fields["cover.title"] = [("cover_line", None, prose.cover_line)]
    for i, text in enumerate(prose.alternatives):
        fields[f"alternative.{i}"] = [("alternatives", i+1, text)]
    for role, panel in zip(_ROLES, panels, strict=True):
        fields[role] = _parts(role, panel, prose)
    for block, parts in fields.items():
        number = 0
        for key, index, text in parts:
            protected = key == "controller"
            if protected:
                text = resolve_text(text, evidence)
            for match in reader_sentences(text):
                number += 1
                if not protected:
                    slot = key if index is None else f"{key}.{index}"
                    yield block, dict(sentence=number, slot=slot, quote=match[0]), key, index, match.start()


def slot_room(prose: Prose) -> dict[str, int]:
    """Remaining growth per whole slot, not per replacement or reader paragraph."""
    room = {}
    schema = type(prose).model_json_schema()["properties"]
    for name, value in prose.model_dump().items():
        spec = schema[name]
        if isinstance(value, tuple):
            for n, (item, limit) in enumerate(zip(value, spec["prefixItems"], strict=True), 1):
                room[f"{name}.{n}"] = limit["maxLength"] - len(item)
        else:
            room[name] = spec["maxLength"] - len(value)
    return room


def editable(evidence, prose, *, source=None):
    slots = {}
    for block, target, *_ in _targets(evidence, prose, source):
        slots.setdefault(block, []).append(target)
    return slots


def _sentence(edit, prose, key, index, start, archived):
    new = edit.replacement
    if archived:
        return (re.fullmatch(r"[\u3400-\u9fff，、：（）《》“”‘’…—·｜]+[。！？；]?", new)
                and (edit.quote[-1] not in "。！？；" or new[-1] in "。！？；"))
    if key in {"title", "cover_line", "alternatives"}:
        title = prose.alternatives[index-1] if key == "alternatives" else getattr(prose, key)
        if start + len(edit.quote) == len(title):
            return re.fullmatch(r"[\u3400-\u9fff，、]+[。？]?", new)
    return re.fullmatch(r"[\u3400-\u9fff，、]+[。？]", new)


def redraft(evidence: Evidence, prose: Prose, critique: Critique, edits: Edits, *,
            source=None, archived=False) -> Prose:
    """Change only complete, individually cited sentences. Archived grammar is for offline replay only."""
    targets = {(block, target["sentence"]): (target, key, index, offset)
               for block, target, key, index, offset in _targets(evidence, prose, source, critique=critique)}
    changes = edits.edits
    counterparts = {}
    if isinstance(changes, _PairedEdits):
        if source is None:
            raise ValueError("配对修订须核对原稿")
        changes.check(source, evidence, critique)
        counterparts = {p.objection: (p.block_id, p.sentence) for p in changes.pairs}
        changes = changes.changes

    # Derive the entire scope from the original report before considering any
    # suggested text. Only a protected repeat can move to its verified partner.
    groups = {}
    for n, issue in enumerate(critique.objections, 1):
        location = (issue.block_id, issue.sentence)
        if location not in targets and issue.code == "repeat":
            location = counterparts.get(n)
        if location not in targets:
            raise ValueError("异议位置不允许修改")
        groups.setdefault(location, []).append(n)

    disputed = {_canonical(edit.quote) for edit in changes}
    patches = {}
    for n, ((location, group), edit) in enumerate(zip(groups.items(), changes, strict=True), 1):
        covered = edit.covers if isinstance(edit, _GroupedEdit) else (n,)
        if covered != tuple(group):
            raise ValueError("每句须一次覆盖该处全部异议")
        target, key, index, start = targets[location]
        if edit.slot != target["slot"] or edit.quote != target["quote"]:
            raise ValueError("异议与引用不符")
        new = edit.replacement
        normalized = _canonical(new)
        if new and (not _sentence(edit, prose, key, index, start, archived) or not normalized):
            raise RejectedEdit(key, "sentence_form", "须就该句给出实质修订")
        if new and any(quote in normalized for quote in disputed):
            raise RejectedEdit(key, "retained_quote", "须就该句给出实质修订")
        patches.setdefault((key, index), []).append((start, len(edit.quote), new))
    result = prose.model_dump(mode="json")
    for (key, index), changes in patches.items():
        container, pos = (result, key) if index is None else (result[key], index-1)
        text = container[pos]
        for start, size, new in sorted(changes, reverse=True):
            text = text[:start] + new + text[start+size:]
        if not _canonical(text) or _canonical(text) == _canonical(container[pos]):
            raise RejectedEdit(key, "empty_or_unchanged", "段落不可为空或未作修订")
        # Only a deletion at the end of this authorized slot may turn a
        # retained clause separator into its final stop. Re-review sees it.
        if (isinstance(prose, Study) and current_layout() and not archived
                and text.rstrip().endswith("；")
                and any(not new and not container[pos][start+size:].strip() for start, size, new in changes)):
            end = len(text.rstrip())
            text = text[:end-1] + "。" + text[end:]
        container[pos] = text
    return parse_prose(result)


def length_feedback(article: Article29, evidence: Evidence) -> list[dict]:
    """Advisory for an assembled draft. The host still owns review and the repair budget."""
    if article.evidence_digest != evidence_digest(evidence):
        raise ValueError("稿件与本期证据不符")
    sizes = {b.block_id: len("".join(resolve_text(b.text, evidence).split())) for b in article.blocks}
    total = sum(sizes.values())
    if 1200 <= total <= 1800:
        return []
    short = total < 1200
    return [_correction(role, "length", reason=f"含事实句正文约{total}字，建议一千二百至一千八百字")
            for role, size in sizes.items() if (size < 400 if short else size > 600)]
