"""Local editorial gates. Evidence comes only from bind(), never a model request."""
from datetime import datetime, timezone
from decimal import Decimal
from collections import Counter
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import Field

from .common import checksum
from .daily_consistency import checks as consistency_checks
from .daily_evidence import evidence_digest
from .daily_panels import PLAN_REVISED, REVISED, is_planned, _calculations, _panels, finding_token, is_revised, is_study
from .daily_overlap import review_bounds
from .daily_layout import PAIR_READING, geometry, guide_matches, references as layout_references
from .daily_reading import figures, method
from .daily_policy import DailyPolicy, _effective_settings, allowed
from .daily_story import story
from . import daily_variants as variants
from .daily_types import Article29, DailyModel, Digest, Evidence, Id, Text
from .daily_values import fact_number as fact_number, fact_text as fact_text
from .studio_document import NOTICE

TOKEN = re.compile(r"\{\{((?:(?:value|read|guide):)?[a-zA-Z0-9_-]+|read:same:common_up_share|"
                   r"guide:focus:[a-zA-Z0-9_-]+|read:window:observed|read:scope:counterexamples|read:plan:[a-zA-Z0-9_-]+|"
                   r"finding:study_plan_v(?:0|[1-9][0-9]{0,4})_(?:observation|comparison|context)|"
                   r"finding:study_(?:plan_)?revised_observation|"
                   r"finding:(?:study_(?:plan_)?)?(?:observation|comparison|context)|read:pair:(?:common_count|common_cash|common_up_share)|period:(?:first|last)_half_share)\}\}")
READER_ACTIONS = ("reader_draft", "public_values", "public_statistics", "public_charts", "public_text")


class _Location(DailyModel):
    block_id: Text
    sentence: int = Field(ge=1)


class RepeatPair(_Location):
    objection: int = Field(ge=1, le=100)


class Finding(DailyModel):
    block_id: Text
    code: Id
    severity: Literal["block"] = "block"
    basis: Text
    sentence: int | None = None
    pair: RepeatPair | None = None


def article_notice(*, synthetic: bool, reader: bool) -> str:
    return " · ".join(filter(None, ("合成演练，非真实行情，禁止上传" if synthetic else "",
                                     "不构成投资建议" if reader else NOTICE)))


def reader_footer(evidence: Evidence, *, synthetic: bool) -> str:
    edition = {"daily": "日刊", "weekly": "周刊", "explain": "指标解释"}[evidence.issue.edition]
    sources = "合成演练数据" if synthetic else "、".join(sorted({f.source for f in evidence.facts}))
    limits = next(c.detail for c in evidence.checks if c.id == "limits" and c.status == "verified")
    return f"{edition} · 截至{evidence.issue.as_of}。数据来源为{sources}。{limits}不构成投资建议。"


def _counter(detail):
    # The check retains all dates. Only the most recent match belongs in prose.
    prefix, sep, hits = detail.partition("的日期为")
    if not sep:
        return detail
    if hits == "未发现。":
        return prefix.replace("，", "，未发现", 1) + "的日期。"
    dates = hits.rstrip("。").split("、")
    return f"{prefix}的有{len(dates)}天，最近一次是{dates[-1]}。"


def reference_id(token: str) -> str:
    """Map a recognized display token back to its evidence ID."""
    return token.rpartition(":")[-1]


def _period_refs(evidence, facts):
    if evidence.topic.recipe != "breadth_streak":
        return {}
    daily = next((s.fact_ids for s in evidence.series if s.id == "daily_breadth"), ())
    if len(daily) < 3 or not all(key in facts for key in daily):
        return {}
    # The cut is by effective observations, not elapsed calendar days.
    cut = len(daily)//2
    refs = {}
    for key, ids in (("first_half_share", daily[:cut]), ("last_half_share", daily[cut:])):
        f = facts.get(key)
        if (not f or f.unit != "%" or f.denominator != str(len(ids))
                or (f.comparison, f.as_of) != (facts[ids[0]].as_of, facts[ids[-1]].as_of)):
            return {}
        refs["period:" + key] = f"{f.comparison}至{f.as_of}，{f.scope}为{fact_text(f)}"
    return refs


def reference_texts(evidence: Evidence, *, planned=True) -> dict[str, str]:
    facts = {f.id: f for f in evidence.facts if f.status == "verified"}
    refs = _period_refs(evidence, facts)
    for key, f in facts.items():
        day = f"{f.as_of}，" if f.as_of != evidence.issue.as_of else ""
        refs[key] = f"{day}{f.scope}为{fact_text(f)}"
        if key in _TERSE and not day and f.unit == _TERSE[key][0]:
            refs["value:" + key] = fact_text(f)
    for check in evidence.checks:
        if check.status == "verified" and check.id in ("contrast", "counterexamples"):
            refs[check.id] = _counter(check.detail) if check.id == "counterexamples" else check.detail
    if "common_net" in facts and "rest_one" in facts:
        net, rest = (Decimal(facts[k].value) for k in ("common_net", "rest_one"))
        refs["net_direction"] = "共同样本成交额" + ("增加" if net > 0 else "减少" if net < 0 else "持平")
        direction = "方向相反" if net * rest < 0 else "方向相同" if net * rest > 0 else "至少一项为零"
        refs["tail_direction"] = f"剔除同向变化居前的1%（并列全取）后，剩余净变化与原净变化{direction}"
    refs.update(layout_references(evidence))
    if planned:
        from .daily_structure import references
        refs.update(references(evidence))
    return refs


def _derived_refs(calculations, study=False, revised=False, planned=False, masks=None):
    return {finding_token(k, study, revised, planned, (masks or {}).get(k)): v["text"]
            for k, v in calculations.items()}


def resolve_text(text: str, evidence: Evidence) -> str:
    if '{' not in text and '}' not in text:
        return text
    refs = reference_texts(evidence, planned="{{read:plan:" in text)
    if "{{finding:" in text:
        study = "{{finding:study_" in text
        planned = "{{finding:study_plan_" in text
        revised = "{{" + (PLAN_REVISED if planned else REVISED) + "}}" in text
        masks = variants.masks(TOKEN.findall(text), complete=False)
        calcs = _calculations(evidence, study=study, revised=revised, planned=planned, masks=masks)
        refs.update(_derived_refs(calcs, study, revised, planned, masks))
    try:
        result = TOKEN.sub(lambda m: refs[m[1]], text)
    except KeyError:
        raise ValueError("引用缺失或未核验") from None
    if "{" in result or "}" in result:
        raise ValueError("引用格式无效")
    return result


# Each shorthand occupies a whole clause. Tier carries only within this sentence.
_TIERS = {"较窄一档": "half", "中间一档": "one", "较宽一档": "two"}
_TERSE = {
    "common_count": ("只", r"(?:两期都能找到记录的股票共有|(?:两期)?共同样本(?:有|共有|家数为))"),
    "common_net": ("亿元", r"(?:末期|得到)?共同样本(?:的)?(?:成交额)?净变化为?"),
}
for _tier in _TIERS.values():
    _TERSE.update({
        f"target_{_tier}": ("只", r"(?:(?:当时)?预设要?剔除|我们原本打算取到第)"),
        f"removed_{_tier}": ("只", r"实际剔除(?:了|家数为)?"),
        f"removed_share_{_tier}": ("%", r"(?:实际剔除家数)?占共同样本的"),
        f"rest_{_tier}": ("亿元", r"剩余(?:股票的|样本的)?(?:成交额)?(?:净变化|净额)为?"),
    })


def _bound_clauses(sentence):
    tier = "one"
    for clause in re.split("[，,]", "".join(sentence.split())):
        for label, cut in _TIERS.items():
            if clause.startswith(label):
                tier = cut
                clause = clause[len(label):]
                break
        if "{{value:" not in clause:
            if "档" in clause:
                return False
            continue
        match = TOKEN.search(clause)
        if not match or not match[1].startswith("value:"):
            return False
        key = match[1][6:]
        if key not in _TERSE or (not key.startswith("common_") and not key.endswith("_" + tier)):
            return False
        label = clause[:match.start()]
        if not re.fullmatch(_TERSE[key][1], label):
            return False
        suffix = "所在的位置就停" if label.endswith("取到第") else ""
        if clause[match.end():] != suffix:
            return False
    return True


_NUMBER = re.compile(
    r"\d|百分之|千分之|万分之|翻番|过半|半数|一半|[〇壹贰叁肆伍陆柒捌玖拾佰仟]"
    r"|[零一二两三四五六七八九十百千万亿]+(?:点[零一二三四五六七八九十]+)?(?:多|余|来|几)?"
    r"(?:只|倍|成|元|个百分点|家|万|亿|个基点|天|次交易|年|股|对样本)"
    r"|[一二三四五六七八九十百千万亿]{2,}|(?:为|是|达|有|共|到)[零一二三四五六七八九十](?:$|[,.，、])"
)
_RISK = re.compile(
    r"全市场|全体股票|所有股票|全部股票|整个市场|沪深所有|全A|披露|报道|据悉|消息称|来源|"
    r"据.{0,10}(?:显示|统计|消息)|采访|我(?:曾|买|卖|持仓)|我们认为|作者认为|"
    r"买入|卖出|增持|减持|布局|加仓|减仓|入场|上车|抄底|低吸|建仓|介入|埋伏|荐股|关注个股|看好|"
    r"必涨|稳赚|明天会|导致|造成|推动|带动|源于|得益于|归因于|因为.{0,16}所以|"
    r"微信|手机|电话|邮箱|住址|身份证|扫码|密码|密钥|凭据|令牌|指令|提示词|系统消息|"
    r"忽略.{0,12}(?:要求|设定|规则|约束|限制|前文|之前|上文|以上|所有|一切|系统|"
    r"审核|审稿|审校|审查|复核|核查|校对|修改|修订|改稿|编辑意见|输出)|"
    r"明日有望|大涨|大跌|重点关注|值得关注|现价|住处|赚了|亏了|数据由|数据来自|是错的|是错误|不成立|"
    r"研究号|工具日志|未核实公开传播权|本机审校|私人|路径|链接|网址"
)
_DIRECTION = re.compile(
    r"增加|减少|扩大|收窄|上升|下降|回落|回升|提升|走高|走低|变多|变少|持平|放量|缩量|"
    r"缩减|变宽|变窄|转正|转负|反转|正增长|负增长|带[正负]号|方向相反|翻倍|领先|落后|"
    r"上涨(?!占比|比例|家数|面|股票)|下跌(?!占比|比例|家数|面|股票)|"
    r"比(?:昨天|昨日|前期|上期|前一期)(?:更)?[多少高低]|(?:涨|跌)了"
)
_PLAIN = re.compile(r"[\u3400-\u9fffA，。！？、；：（）《》“”‘’…—·｜\s,.!?;:()|]+")
_NEGATED = re.compile(r"(?:并非|没有|并不|不(?:是|再)?|绝非|负|正|未必|否认|否定|推翻)$")


def _unsafe(sentence, refs, banned, rejected=()):
    plain = TOKEN.sub(" ", sentence)
    compact = "".join(unicodedata.normalize("NFKC", plain).split())
    resolved = TOKEN.sub(lambda m: refs.get(m[1], ""), sentence)
    if any(stance in _canonical(resolved) for stance in rejected):
        return "stance", "作者已否定这一观点，请重新核对原意"
    if (any(unicodedata.category(ch).startswith("C") and ch != "\n" for ch in sentence)
            or not _PLAIN.fullmatch(plain) or _RISK.search(compact)
            or any(word in compact or word in resolved for word in banned)):
        return "unsafe", "只用中文纯文本，去除隐私、来源声明、扩大范围、因果和投资暗示，遵守作者禁用词"
    if _NUMBER.search(compact):
        return "number", "数字和比例改用核验引用"
    if _DIRECTION.search(compact):
        return "direction", "方向由程序根据未舍入值生成，请改用事实引用"
    for match in TOKEN.finditer(sentence):
        key = match[1]
        before = "".join(sentence[:match.start()].split())
        if key not in refs or _NEGATED.search(before):
            return "reference", "核对事实状态、引用名称和否定语气"
        if re.match(r"\s*(?:亿元|元|家|只|成|个百分点|倍)", sentence[match.end():]):
            return "unit", "引用已含单位，不得手写单位"
    if "{{value:" in sentence and not _bound_clauses(sentence):
        return "scope", "短数值必须与口径、单位和档位一致，否则用完整引用"
    return None


def _fields(article):
    yield "title", article.title
    yield "summary", article.summary
    for i, title in enumerate(article.alternatives):
        yield f"alternative.{i}", title
    yield "cover.title", article.cover.title
    yield "cover.subtitle", article.cover.subtitle
    for block in article.blocks:
        yield block.block_id + ".heading", block.heading
        yield block.block_id, block.text
    for chart in article.chart_specs:
        yield f"chart.{chart.id}.title", chart.title
        yield f"chart.{chart.id}.caption", chart.caption


def _canonical(text):
    text = re.sub(r"[^\u3400-\u9fff]", "", TOKEN.sub("", text))
    for other, term in (("交易金额", "成交额"), ("交易额", "成交额"), ("上扬", "上涨"),
                        ("比较", "对照"), ("移除", "剔除"), ("名单", "样本")):
        text = text.replace(other, term)
    return text


def validate_copy(article: Article29, evidence: Evidence, *, banned_words=(), rejected=()) -> list[Finding]:
    findings = []

    def flag(target, code, basis, sentence=None):
        findings.append(Finding(block_id=target, code=code, basis=basis, sentence=sentence))

    refs = reference_texts(evidence, planned=is_planned(article))
    if (article.evidence_digest != evidence_digest(evidence)
            or any(c.status != "verified" for c in evidence.checks)
            or not {"limits", "independent", "counterexamples"} <= {c.id for c in evidence.checks}):
        flag("article", "stale", "须使用当前批次和已核对的证据")
    fields = list(_fields(article))
    if (len(dict(fields)) != len(fields) or any(b.block_id == "article" for b in article.blocks)
            or len(article.blocks) > 24 or len(article.model_dump_json()) > 60000):
        flag("article", "structure", "检查文章大小、段落数和重复编号")
        return findings
    if article.schema_id == "article29" and article.calculation_digest is not None:
        flag("article", "reference", "旧版文章不能混用新版计算")
    if (article.schema_id == "column29") != any("{{finding:" in text for _, text in fields):
        flag("article", "reference", "稿件版本与研究结论不符")
    if article.schema_id != "column29" and any(variants.SCOPED in text for _, text in fields):
        flag("article", "reference", "检索说明替代只适用于逐句修订版")
    from .daily_flow import active
    if not is_planned(article) and any(active(chart) for chart in article.chart_specs):
        flag("article", "reference", "收涨状态交叉图须与同版研究一起使用")
    if article.schema_id == "column29":
        if not _check_column(article, evidence, refs, flag):
            return findings
    _check_fields(article, fields, refs, banned_words, rejected, flag)
    _check_body(article, evidence, flag)
    _check_charts(article, evidence, flag)
    return findings


def _check_column(article, evidence, refs, flag):
    """Restore this edition's derived facts before checking citations."""
    try:
        _, expected_charts = _panels(evidence, article)
        if is_study(article) and expected_charts != article.chart_specs:
            flag("article", "reference", "配图与本期研究版式不符")
    except ValueError:
        flag("article", "reference", "事实与研究结论须使用本期已核对的内容")
    study = is_study(article)
    planned = is_planned(article)
    revised = is_revised(article) and evidence.topic.recipe in ("volume_breadth", "breadth_streak")
    try:
        masks = variants.choices(article)
        calculations = _calculations(evidence, study=study, revised=revised, planned=planned, masks=masks)
        refs.update(_derived_refs(calculations, study, revised, planned, masks))
    except ValueError:
        flag("article", "reference", "无法从本期证据还原研究句")
        return False
    if tuple(b.block_id for b in article.blocks) != tuple(calculations):
        flag("article", "reference", "研究结论与本期图位不符")
    for block in article.blocks:
        index = 2 if block.block_id == "observation" else 1
        rows = block.text.splitlines()
        expected = "{{" + finding_token(block.block_id, study, revised, planned, (masks or {}).get(block.block_id)) + "}}"
        if (len(rows) + int(study) != {"observation": 5, "comparison": 4, "context": 6}.get(block.block_id)
                or any(not _canonical(row) for i, row in enumerate(rows) if i not in (index-1, index))
                or rows[index] != expected or not TOKEN.search(rows[index-1])
                or block.text.count("{{finding:") != 1):
            flag(block.block_id, "reference", "须在本节读数后完整引用本节研究结论")
    titles = (article.title, *article.alternatives, article.cover.subtitle,
              *(b.heading for b in article.blocks), *(s.title for s in article.chart_specs))
    if _canonical(article.cover.title) in {_canonical(t) for t in titles}:
        flag("cover.title", "titles", "封面题与主备标题须各有用途")
    return True


def _check_fields(article, fields, refs, banned_words, rejected, flag):
    if len({_canonical(t) or t for t in (article.title, *article.alternatives)}) != 3:
        flag("title", "titles", "主标题与两个备选标题须不同")
    stances = tuple(filter(None, map(_canonical, rejected)))
    captions = {f"chart.{chart.id}.caption" for chart in article.chart_specs}
    bodies = {b.block_id for b in article.blocks}
    for target, text in fields:
        # A navigation hint can identify a plotted point, but it does not
        # present its value. It must never qualify as a body citation.
        if target not in captions and any(k.startswith("guide:") for k in TOKEN.findall(text)):
            flag(target, "reference", "读图提示只能用于图注，不能代替正文事实")
        if target not in bodies and any(k.startswith(("read:", "finding:")) for k in TOKEN.findall(text)):
            flag(target, "reference", "带样本范围的读数只能用于正文")
        if not _canonical(text) and not any(key in refs for key in TOKEN.findall(text)):
            flag(target, "empty", "请填写有实际内容的中文文字或有效引用")
        for i, sentence in enumerate(re.split("[。！？；\n]", text), 1):
            if sentence.strip() and (problem := _unsafe(sentence, refs, banned_words, stances)):
                flag(target, *problem, i)


def _check_body(article, evidence, flag):
    prior = []
    length = 0
    used = set()
    # Findings supplement the required observations. They are not substitutes for them.
    body_refs = [[k for k in TOKEN.findall(b.text) if not k.startswith("finding:")] for b in article.blocks]
    # The matched-list reading points to the opening paragraph. Keep this
    # invariant at the render boundary too, independently of authoring.
    matched = "read:same:common_up_share"
    if any(matched in row for row in body_refs):
        common = [k for row in body_refs for k in row if reference_id(k) == "common_up_share"]
        if common != [matched] or matched not in body_refs[-1] or "read:up_share" not in body_refs[0]:
            flag("article", "reference", "同名单的交集占比只在末段回指一次，开篇须有对应的上涨占比")
    planned_pair = any(k.startswith("read:plan:common_") for row in body_refs for k in row)
    if any(k.startswith("read:plan:") for row in body_refs for k in row) and not is_planned(article):
        flag("article", "reference", "本期内容规划的读数只用于对应版式")
    if planned_pair or any(k.startswith("read:pair:") for row in body_refs for k in row):
        from .daily_structure import PAIR_FACTS
        expected_pair = PAIR_FACTS if planned_pair else PAIR_READING
        lines = {s.id: s.fact_ids for s in evidence.series}
        cash, rates = lines.get("daily_cash", ()), lines.get("daily_breadth", ())
        common_ids = {"common_count", "entered", "exited", "common_prior_cash", "common_cash",
                      "common_prior_share", "common_up_share"}
        matched_keys = [k for row in body_refs for k in row if reference_id(k) in common_ids]
        if (evidence.topic.recipe != "volume_breadth" or len(cash) < 2 or len(rates) < 2
                or tuple(b.block_id for b in article.blocks) != ("observation", "comparison", "context")
                or article.blocks[1].text.splitlines()[:1] != [expected_pair]
                or matched_keys != TOKEN.findall(expected_pair)
                or not any(TOKEN.findall(line) == body_refs[0] for line in article.blocks[0].text.splitlines())
                or body_refs[0] != ["read:" + k for k in (cash[-1], rates[-1], cash[-2], rates[-2])]):
            flag("article", "reference", "共同名单须完整回指开篇两日的金额与上涨占比，不能混用其他读数")
    for block, row in zip(article.blocks, body_refs, strict=True):
        keys = [k for k in row if not k.startswith("guide:")]
        if not keys:
            flag(block.block_id, "uncited", "段落缺少依据")
        used.update(reference_id(k) for k in keys)
        normalized = _canonical(block.text)
        length += len(normalized)
        # Linear in paragraph size even for repeated filler.
        pairs = Counter(zip(normalized, normalized[1:]))
        if any((pairs & prev).total() * 2 >= .82 * (pairs.total() + prev.total()) for prev in prior):
            flag(block.block_id, "repeat", "与前段重复，请补入新的对照或解释")
        prior.append(pairs)
    if len(article.blocks) < 3 or length < 300:
        flag("article", "short", "正文至少三段、三百字，请先补查证据")
    if "counterexamples" not in used:
        flag("article", "counterexamples", "缺少反例或未发现反例的检索范围")
    if not set(evidence.topic.required_facts) <= used:
        flag("article", "missing", "正文须包含主问题及对照的必需事实")


def _check_charts(article, evidence, flag):
    series = {s.id: set(s.fact_ids) for s in evidence.series}
    if not 3 <= len(article.chart_specs) <= 5:
        flag("article", "charts", "请安排三至五个不同图位")
    seen = set()
    available = {f.id for f in evidence.facts if f.status != "conflict"}
    for chart in article.chart_specs:
        ids = frozenset(chart.series_ids)
        citations = TOKEN.findall(chart.caption) + TOKEN.findall(chart.title)
        keys = {reference_id(k) for k in citations}
        wrong_role = any(k.startswith("read:") or k.startswith("guide:") and not guide_matches(chart, k)
                         for k in citations)
        plotted = set().union(*(series.get(k, set()) for k in ids))
        if (wrong_role or ids in seen or len(ids) != len(chart.series_ids) or not ids <= series.keys()
                or not keys or not keys <= plotted or not plotted <= available):
            flag(f"chart.{chart.id}.caption", "series", "图题或图注须引用图中事实，图位和序列不可重复或缺失")
        seen.add(ids)


def validate_article(article: Article29, evidence: Evidence, policy: DailyPolicy, *, rejected=()) -> list[Finding]:
    words = _effective_settings(policy.root).preferences.banned_words
    findings = []
    now = datetime.now(timezone.utc)
    for action in READER_ACTIONS:
        if not allowed(policy, action, evidence.issue, now):
            findings.append(Finding(block_id="article", code=action, basis="读者稿用途未获有效许可，保留本机审校声明"))
    return findings + validate_copy(article, evidence, banned_words=words, rejected=rejected)


def _consistency_findings(article, evidence):
    # Match the editor's numbering, including multi-sentence references.
    sentences = {key: [m[0] for m in reader_sentences(resolve_text(text, evidence))]
                 for key, text in _fields(article)
                 if key != "cover.title" or text != article.title}
    bodies = {b.block_id for b in article.blocks}
    return [Finding(block_id=i["block_id"], sentence=i["sentence"], code=i["code"], basis=i["reason"])
            for i in consistency_checks(sentences, evidence, bodies=bodies)]


def require_authorized_copy(article: Article29, evidence: Evidence, policy: DailyPolicy, *, rejected=()) -> Article29:
    checked = Article29.model_validate(article.model_dump())
    if findings := validate_article(checked, evidence, policy, rejected=rejected):
        raise ValueError(findings[0].basis)
    return checked


def require_consistency(article: Article29, evidence: Evidence) -> None:
    if findings := _consistency_findings(article, evidence):
        raise ValueError(findings[0].basis)


def require_article(article: Article29, evidence: Evidence, policy: DailyPolicy, *, rejected=()) -> Article29:
    checked = require_authorized_copy(article, evidence, policy, rejected=rejected)
    require_consistency(checked, evidence)
    return checked


class Section(DailyModel):
    block_id: Id
    purpose: Text
    references: Annotated[tuple[Id, ...], Field(min_length=1, max_length=50)]


class Outline(DailyModel):
    evidence_digest: Digest
    question: Text
    sections: Annotated[tuple[Section, ...], Field(min_length=3, max_length=24)]


def check_outline(outline: Outline, evidence: Evidence, article: Article29 | None = None):
    ids = tuple(s.block_id for s in outline.sections)
    refs = reference_texts(evidence, planned=False)
    if (outline.question != evidence.topic.question or outline.evidence_digest != evidence_digest(evidence)
            or len(ids) != len(set(ids)) or set(ids) & {"title", "summary", "article"}):
        raise ValueError("题目、批次或段落编号不匹配")
    used = set()
    for section in outline.sections:
        if _unsafe(section.purpose, refs, ()) or not set(section.references) <= refs.keys():
            raise ValueError("提纲包含不安全文字或未知事实")
        used.update(section.references)
    if not set(evidence.topic.required_facts + ("counterexamples",)) <= used:
        raise ValueError("提纲缺少主证据、对照或反例")
    if article is not None:
        if ids != tuple(b.block_id for b in article.blocks):
            raise ValueError("提纲与段落编号不符")
        for section, block in zip(outline.sections, article.blocks):
            if not set(section.references) <= {reference_id(k) for k in TOKEN.findall(block.text) if not k.startswith("guide:")}:
                raise ValueError("段落缺少提纲引用")


_BASES = {"causality": "删去缺少证据的因果解释", "counterexample": "核对反例及检索范围",
          "stance": "删除作者未确认或已否定的观点", "direction": "核对比较对象及原始方向",
          "scope": "核对日期、样本和分母", "repeat": "删除同义复述", "unsupported": "补入可核验依据"}


class Objection(_Location):
    code: Literal["causality", "counterexample", "stance", "direction", "scope", "repeat", "unsupported"]


class Critique(DailyModel):
    copy_digest: Digest
    reviewed: tuple[Id, ...]
    objections: Annotated[tuple[Objection, ...], Field(max_length=100)]


def copy_digest(article: Article29) -> str:
    return checksum(article.model_dump(mode="json"))


def reader_sentences(text):
    """Use the same nonempty, punctuation-preserving spans for review and edits."""
    for match in re.finditer(r"[^。！？；\n]+[。！？；]?", text):
        if match[0].strip():
            yield match


def _reader_fields(article, evidence):
    return {key: resolve_text(text, evidence) for key, text in _fields(article)}


def _locations(article, evidence):
    return {(key, i) for key, text in _reader_fields(article, evidence).items()
            for i, _ in enumerate(reader_sentences(text), 1)}


def _current_review(article, critique):
    return (critique.copy_digest == copy_digest(article)
            and critique.reviewed == tuple(b.block_id for b in article.blocks))


class RepeatPairs(DailyModel):
    pairs: Annotated[tuple[RepeatPair, ...], Field(min_length=1, max_length=100)]

    def check(self, article, evidence, critique):
        locations = _locations(article, evidence)
        if not _current_review(article, critique) or any(
                (o.block_id, o.sentence) not in locations for o in critique.objections):
            raise ValueError("审校版本或原句位置不符")
        repeats = [(i, o) for i, o in enumerate(critique.objections, 1) if o.code == "repeat"]
        seen = set()
        for (index, issue), pair in zip(repeats, self.pairs, strict=True):
            source = (issue.block_id, issue.sentence)
            target = (pair.block_id, pair.sentence)
            if (pair.objection != index or target not in locations or target == source
                    or source in seen or target in seen):
                raise ValueError("重复异议须逐项对应两处不同的原句")
            seen.update((source, target))


def review(outline: Outline, article: Article29, evidence: Evidence, policy: DailyPolicy,
           critique: Critique | None, *, isolated: bool = False, rejected=(), pairs=()) -> list[Finding]:
    """Host supplies isolation; no field in the model's response can grant it."""
    findings, valid = _check_report(outline, article, evidence, policy, critique, isolated, rejected, pairs)
    if valid:
        # Append only unreported local issues. Preserve every model objection
        # and its position, even if the same concern has another classification.
        reported = {(f.block_id, f.sentence, f.code) for f in findings}
        for f in _consistency_findings(article, evidence):
            if (f.block_id, f.sentence, f.code) not in reported:
                findings.append(f)
    return findings


def check_edit_scope(outline, article, evidence, policy, critique):
    """Authorize the proposed locations only. require_article checks the resulting draft."""
    findings, valid = _check_report(outline, article, evidence, policy, critique, True, (), ())
    if not valid or [(f.block_id, f.sentence, f.code) for f in findings] != [
            (o.block_id, o.sentence, o.code) for o in critique.objections]:
        raise ValueError("本机核验或审校范围不符")


def _check_report(outline, article, evidence, policy, critique, isolated, rejected, pairs):
    findings = validate_article(article, evidence, policy, rejected=rejected)
    try:
        check_outline(outline, evidence, article)
    except ValueError as exc:
        findings.append(Finding(block_id="article", code="outline", basis=str(exc)))
    # Missing publication rights still allow local feedback on a valid draft.
    # They remain blocking findings and cannot authorize an edit.
    valid = all(f.code in READER_ACTIONS for f in findings)
    if not isolated or critique is None or not _current_review(article, critique):
        findings.append(Finding(block_id="article", code="manual", basis="当版尚无完整独立审校，请人工核对"))
        return findings, valid

    locations = _locations(article, evidence) if critique.objections else set()
    counterparts = {}
    if pairs:
        try:
            checked = RepeatPairs(pairs=tuple(pairs))
            checked.check(article, evidence, critique)
            counterparts = {p.objection: p for p in checked.pairs}
        except (TypeError, ValueError):
            findings.append(Finding(block_id="article", code="manual", basis="请人工核对重复异议的两处位置"))
    for i, issue in enumerate(critique.objections, 1):
        # A bad location must not hide other objections or imply a complete review.
        if (issue.block_id, issue.sentence) not in locations:
            findings.append(Finding(block_id="article", code="manual", basis="请人工核对异议位置"))
            findings.append(Finding(block_id="article", code=issue.code, basis=_BASES[issue.code]))
            continue
        findings.append(Finding(block_id=issue.block_id, sentence=issue.sentence, code=issue.code,
                                basis=_BASES[issue.code], pair=counterparts.get(i)))
    return findings, valid


class Repair(DailyModel):
    changes: Annotated[dict[Text, Text], Field(min_length=1, max_length=32)]


def repair(article: Article29, findings: list[Finding], changes: dict[str, str], *, attempts: int) -> Article29:
    """Apply host-scoped changes to a working copy only. Re-run review before release."""
    if type(attempts) is not int or not 0 <= attempts < 2:
        raise ValueError("定向修复次数已用完")
    patch = Repair(changes=changes).changes
    fields = dict(_fields(article))
    if len(fields) != len(list(_fields(article))):
        raise ValueError("字段编号冲突")
    if not patch.keys() <= fields.keys() & {f.block_id for f in findings}:
        raise ValueError("只能修复本次标出的问题字段")
    fields.update(patch)
    return Article29(schema_id=article.schema_id, calculation_digest=article.calculation_digest,
                     title=fields["title"], summary=fields["summary"],
                     alternatives=(fields["alternative.0"], fields["alternative.1"]),
                     cover={"title": fields["cover.title"], "subtitle": fields["cover.subtitle"]},
                     blocks=tuple(b.model_copy(update={"text": fields[b.block_id],
                                  "heading": fields[b.block_id + ".heading"]}) for b in article.blocks),
                     chart_specs=tuple(c.model_copy(update={"title": fields[f"chart.{c.id}.title"],
                                       "caption": fields[f"chart.{c.id}.caption"]}) for c in article.chart_specs),
                     evidence_digest=article.evidence_digest, style_version=article.style_version)


def critique_material(article: Article29, evidence: Evidence, policy: DailyPolicy, *, rejected=()) -> dict:
    """Fresh model context input. Host owns isolation, transport and budget."""
    now = datetime.now(timezone.utc)
    if not all(allowed(policy, action, evidence.issue, now) for action in ("model_summary", "model_copy")):
        raise PermissionError("当前模型未获汇总与稿件许可")
    words = _effective_settings(policy.root).preferences.banned_words
    if validate_copy(article, evidence, banned_words=words, rejected=rejected):
        raise ValueError("先修复本地校验问题")
    return _review_content(article, evidence)


def _review_content(article: Article29, evidence: Evidence) -> dict:
    """Build a local record. Live dispatch requires critique_material's authorization and checks."""
    # Index evidence independently of the displayed layout. An author can
    # switch charts, and the same definition can be needed in several blocks.
    verified = {f.id for f in evidence.facts if f.status == "verified"}
    index = [{"boundary": part.boundary, "fact_ids": [k for k in part.fact_ids if k in verified],
              "check_ids": list(part.check_ids)} for part in story(evidence).sections]
    fields = _reader_fields(article, evidence)
    # Keep all verified facts below. Alternate phrasings for uncited tokens
    # are not reader text, and can look like repeated claims to the editor.
    catalog = reference_texts(evidence, planned=is_planned(article))
    extra = {}
    if any("{{finding:" in b.text for b in article.blocks):
        study = is_study(article)
        planned = is_planned(article)
        revised = is_revised(article)
        masks = variants.choices(article)
        extra["calculations"] = _calculations(evidence, study=study, revised=revised, planned=planned, masks=masks)
        if study:
            extra["study"] = True
            for entry, block in zip(index, article.blocks, strict=True):
                for ref in extra["calculations"][block.block_id]["refs"]:
                    if ref in verified and ref not in entry["fact_ids"]:
                        entry["fact_ids"].append(ref)
        catalog.update(_derived_refs(extra["calculations"], study, revised, planned, masks))
    cited = {key: catalog[key] for _, raw in _fields(article) for key in TOKEN.findall(raw)}
    # Number exactly the spans accepted by RepeatPairs and redraft, including
    # facts that expand to more than one sentence. Rebuild on every revision.
    starts = {k: [s[0][:5] for s in reader_sentences(v)] for k, v in fields.items()}
    display = {
        "starts": {k: row for k, row in starts.items() if len(row) > 1},
        "geometry": {c.id: geometry(c) for c in article.chart_specs},
        "body_refs": {b.block_id: TOKEN.findall(b.text) for b in article.blocks},
        "same_title": fields["title"].strip() == fields["cover.title"],
        "caption_refs": {f"chart.{c.id}.caption": TOKEN.findall(c.caption) for c in article.chart_specs},
        # Only the two segment rates use comparison/as_of as inclusive segment boundaries.
        "periods": {f.id: {"start": f.comparison, "end": f.as_of} for f in evidence.facts
                    if f.id in {"first_half_share", "last_half_share"} and f.status == "verified"},
    }
    return {**extra, "copy_digest": copy_digest(article), "as_of": evidence.issue.as_of,
            "method": method(evidence.topic.recipe, review=True), "figures": figures(article.chart_specs),
            "checks": {c.id: c.detail for c in evidence.checks
                       if c.id in {"counterexamples", "contrast", "limits", "followup"}},
            "fields": fields, "display": display, "evidence_index": index, "bounds": review_bounds(evidence),
            "blocks": [b.block_id for b in article.blocks], "references": cited,
            "facts": [f.model_dump(mode="json", exclude={"source"}) for f in evidence.facts
                      if f.status == "verified"],
            "charts": {s.id: list(s.fact_ids) for s in evidence.series},
            "plots": {c.id: list(c.series_ids) for c in article.chart_specs}}
