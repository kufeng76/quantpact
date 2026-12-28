"""High-confidence objections on an assembled, evidence-bound reader draft."""
from fractions import Fraction
import re

from .daily_types import Evidence


# Match complete assertions, not substrings of negations, formulae or remarks
# about direction. Ambiguous comparisons remain for the independent reviewer.
_DIFF = r"(?:的|之)?差(?:额|值)?"
_TOTAL = r"(?:成交总额|成交额(?:合计|总额)?|总额|合计额?)" + _DIFF
_MEAN = (r"(?:(?:每家|每只|单家)?(?:平均额|均额|平均成交额|平均每家的?成交额)"
         r"|(?:每家|每只|单家)的?成交额|家均成交额)" + _DIFF)
_EQUAL = r"(?:同时)?(?:也)?(?:就|直接|恰好)?(?:等于|等同于?|是|即是?|为)"
_CASH = re.compile(
    r"(?:因此|所以|故)?(?:本期|本次|两期|前后)?(?P<scope>逐日|共同|交集)?(?:样本|名单)?的?"
    rf"(?:{_TOTAL}{_EQUAL}{_MEAN}|{_MEAN}{_EQUAL}{_TOTAL}"
    rf"|(?:{_TOTAL}[与和]{_MEAN}|{_MEAN}[与和]{_TOTAL})(?:数值)?(?:完全)?(?:相同|相等|一样))"
)
_MISSING = (r"(?:缺(?:少)?历史|历史(?:记录|数据)?(?:不足|不够|不全|缺失|不完整))"
            r"(?:者|组|的?(?:股票|成员|样本|个股))?")
_MA = re.compile(
    rf"(?:把|将)?{_MISSING}(?:均|全都|都|也|就|一律)?(?:被|应|直接)?"
    r"(?:算[作成]?|当作|判作|判为|视为|计入|归[入到为]|属于|是|等于|意味着|代表|按)?"
    r"(?:合格但?)?(?:未能?|不能|不可能|无法|没[有能]?)站上(?:均线)?(?:组|者|处理)?"
)
_RISERS = re.compile(r"本期(?P<scope>逐日|共同|交集)?(?:样本)?(?:上涨|收涨)家数(?P<trend>增加|减少|持平)")
_BACKREF = re.compile(r"(?:请)?(?:回看|见|详见|参见|参照|同|如)(?:上图|上文|前文|上段|前段|开篇|上|前)(?:所示|所述)?[。；]?")

_DENIAL = re.compile(
    r"(?:这[一个种样]?|那[一个种样]?|此|上述)?(?:句话|说法|理解|判断|表述|解释|结论|说|讲|算)?"
    r"(?:显然|其实|也)?(?:并|是)?(?:不准确|不对|不正确|不严谨|不成立|有误|错误|错的|误解|混淆了)"
    r"|不能这样(?:说|理解|推断|判断)"
)
_CONDITION = re.compile(r"若|假如|假设|如果|仅当|只有|不能说|不可说|不能认为|不能断言|不能得出|并非")
_EXCEPTION = re.compile(r"一家|一只|差额?为零|(?:总额|合计)(?:相同|相等)")
_COMMON = re.compile(r"共同(?:名单|样本|成交|合计|总额|成员)|交集")


def _different(evidence: Evidence, common: bool) -> bool:
    # A single name, zero net change or two different sample sizes can make
    # equality true. Compare both differences before rounding for display.
    facts = {f.id: f for f in evidence.facts}
    lines = {s.id: s.fact_ids for s in evidence.series}
    cash, shares = ("common_turnover", "common_breadth") if common else ("daily_cash", "daily_breadth")
    before, after = (Fraction(facts[k].value) for k in lines[cash][-2:])
    n, m = (int(facts[k].denominator) for k in lines[shares][-2:])
    return after - before != after / m - before / n


def _wrong_difference(evidence: Evidence, scope: str | None, prefix: str) -> bool:
    if scope:
        return _different(evidence, scope != "逐日")
    daily, common = "逐日" in prefix, bool(_COMMON.search(prefix))
    if daily != common:
        return _different(evidence, common)
    # The reader may be referring to either population.
    return _different(evidence, False) and _different(evidence, True)


def _claim(text: str, evidence: Evidence) -> tuple[str, str] | None:
    recipe = evidence.topic.recipe
    if recipe not in {"volume_breadth", "ma20_breadth", "indicator_explainer"}:
        return
    # A question may assert a premise before asking about its consequences.
    # Do not treat a request to verify the premise itself as an assertion.
    question = text.endswith(("？", "?"))
    clauses = re.split("[，,]", text.rstrip("。；！？?"))
    pattern = _CASH if recipe == "volume_breadth" else _MA
    for i, clause in enumerate(clauses):
        match = pattern.fullmatch(clause)
        if not match and pattern is _CASH:
            match = _RISERS.fullmatch(clause)
        if not match:
            continue
        # A condition can precede an assertion and a rebuttal can follow
        # it. An unrelated question or calculation in another clause cannot
        # exempt an entire sentence.
        prefix = "，".join(clauses[:i])
        following = clauses[i + 1] if i + 1 < len(clauses) else ""
        if _CONDITION.search(prefix) or _DENIAL.match(following):
            continue
        if question and not following.startswith(("为什么", "为何", "如何看待", "意味着什么")):
            continue
        if match.re is _RISERS:
            if _COMMON.search(prefix) and not match["scope"]:
                continue
            key = "common_breadth" if match["scope"] in ("共同", "交集") else "daily_breadth"
            ids = next(s.fact_ids for s in evidence.series if s.id == key)
            counts = {f.id: f.numerator for f in evidence.facts}
            before, after = (int(counts[k]) for k in ids[-2:])
            trend = "持平" if before == after else "增加" if after > before else "减少"
            if match["trend"] != trend:
                return "unsupported", "收涨家数方向与对应样本最近两期的实际家数不符"
            continue
        if match.re is _MA:
            return "scope", "历史不足者无法判定是否站上，须与合格但未站上者分列"
        previous = clauses[i - 1] if i else ""
        if _EXCEPTION.search(previous) or following.startswith(("前提是", "条件是", "仅限")):
            continue
        if re.search(r"折算|换算|除以|均摊", previous) and not re.search(r"无须|无需|不必|不用|不需|未", previous):
            continue
        if _wrong_difference(evidence, match["scope"], prefix):
            return "unsupported", "应按两期各自的样本家数计算每家均额后再相减，不能直接用总额差"


def checks(sentences: dict[str, list[str]], evidence: Evidence, *, bodies: set[str] | None = None) -> list[dict]:
    """Use review locations. Only body sentences participate in repeat checks."""
    if bodies is None:
        bodies = {k for k in sentences if k not in {"summary", "title"} and "." not in k}
    issues = []
    seen = {}
    for block_id, field in sentences.items():
        for number, text in enumerate(field, 1):
            sentence = "".join(text.split())
            issue = _claim(sentence, evidence)
            if block_id in bodies and not _BACKREF.fullmatch(sentence):
                location = (block_id, number)
                first = seen.setdefault(sentence, location)
                if first != location and not issue:
                    issue = "repeat", f"与{first[0]}第{first[1]}句完全重复"
            if issue:
                code, reason = issue
                issues.append(dict(block_id=block_id, sentence=number, code=code, reason=reason))
    return issues
