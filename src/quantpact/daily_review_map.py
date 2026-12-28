"""Edition-local reading order and boundary probes, never a verdict or edit grant."""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, pairwise
import re

from .daily_article import reader_sentences
from .daily_measures import _board_rows
from .daily_sentence import _numbers


def _require(valid):
    if not valid:
        raise ValueError("审读定位与正文或本期证据不符")


def _boundary(recipe, facts, lines):
    """Derive only from rows visible to this reviewer, even in a historical replay."""
    if recipe == "breadth_streak":
        rows = [facts[k] for k in lines["daily_breadth"]]
        rates = [Fraction(int(f.numerator), int(f.denominator)) for f in rows]
        counts = []
        for key, rate in (("最低", min(rates)), ("最高", max(rates))):
            equal = [v == rate for v in rates]
            pairs = sum(a and b for a, b in pairwise(equal))
            counts.append(f"{key}值{sum(equal)}期，按有效观测顺序相邻且同为该值的有{pairs}对")
        gaps = int(facts["gaps"].value)
        caution = "有已知空日，无法仅据总数定位跨空日的间隔" if gaps else "没有已知空日"
        return ("按未舍入占比核对，" + "。".join(counts) + "。" + caution +
                "。查最少改动时，分别试改末期和更早观测。分清改变末期达标与中断原连续记录。")
    if recipe == "volume_breadth":
        return ("假设共同成员甲两期均收涨、乙两期均未收涨，仅此两只。此时收涨者仅甲，"
                "但前后收涨组相同。若原文另要求有人改变状态，这一假设不能反驳它。"
                "区分逐日名单、共同名单与收涨子组。")
    if recipe in ("ma20_breadth", "indicator_explainer"):
        eligible, total = (int(facts[k].denominator) for k in ("ma_share", "up_share"))
        return (f"严格过半门槛分别按合格组{eligible}只取{eligible//2+1}只、当日样本{total}只取{total//2+1}只。"
                "记录所列前收盘与窗口内前次收盘没有相等保证。检查历史有效日、未复权口径与当日收涨参照是否混用。")
    if recipe == "turnover_concentration":
        return ("假设其余成员金额差为等额的一正一负，合计零但成员各自有变化。"
                "核对净差、逐只差、同向入选条件与并列边界，勿跨档沿用名单。")
    if recipe == "board_rank":
        leaders = []
        for key in ("board_returns", "board_up_shares"):
            _, ranks = _board_rows(key, facts)
            leaders.append("、".join(sorted(k for k, v in ranks.items() if int(v.value) == 1)))
        return (f"含并列的等权涨跌幅首位为{leaders[0]}，上涨占比首位为{leaders[1]}。"
                "区分同一板块居首、两榜首位集合相同与全榜一致。")
    raise ValueError("审读缺少题材依据")


# Cues describe a possible test, never the truth or even the intent of a sentence.
_CONDITION = re.compile("假[定设如]|若|如果|即便|即使|只改|只让|只交换|移出|不变时|设想|只要|设有|一旦|才[会算能]|至少")
_CONCEPTS = (
    "盘中|触及|高点", "收盘|日末", "达标|过半|越线|门槛", "频率|次数", "连续|接续|中断",
    "金额|成交额", "家数|多少只|股票数", "名单|成员|样本", "中位|排序|居中", "前收|平盘",
    "站上|均线", "合格|历史不足", "并列|名次|居首", "占比|比例|份额", "合计|总额|求和",
    "共同|交集|重合", "收涨|上涨", "各自|分别", "除以|分母", "等权|平均|均值",
)
_CONCEPTS = tuple(map(re.compile, _CONCEPTS))


def _compare(parts):
    """Bounded list of pairs to read side by side. It must not restrict repeat checks."""
    # Neighbours are covered by a separate exhaustive local sweep.
    cues = {}
    pairs = []
    for n, text in parts.items():
        words = {j for j, term in enumerate(_CONCEPTS) if term.search(text)}
        letters = set(re.findall(r"(?=([一-鿿]{2}))", text))
        if len(letters) >= 6 and len(cues) < 256:
            cues[n] = words, letters
    for a, b in combinations(cues, 2):
        if b-a <= 2:
            continue
        x, left = cues[a]
        y, right = cues[b]
        overlap = len(left & right)
        if overlap < 2 and len(x & y) < 3:
            continue
        score = (len(x & y) / max(1, len(x | y)) + 2*overlap / min(len(left), len(right)))
        # Two measurements can share almost all their boilerplate yet convey
        # different observations. Never let them crowd out all comparisons of prose.
        if any(c.isdigit() for c in parts[a]) and any(c.isdigit() for c in parts[b]) and parts[a] != parts[b]:
            score /= 2
        if score >= .78:
            pairs.append((-score, a, b))
    return [[a, b] for _, a, b in sorted(pairs)[:6]]


def _schedule(body):
    """Number by the same canonical field order as the controller, regardless of edit rights."""
    fields = {k: list(reader_sentences(text)) for k, text in body["fields"].items()}
    offsets = _numbers({"blocks": body["blocks"], "fields": fields})
    groups = defaultdict(list)
    sentences = {}
    cues = []
    for name, start in offsets.items():
        paragraphs = body["fields"][name].splitlines()
        if name in body["blocks"]:
            # Legacy editions had a lead, one observation line and up to three prose lines.
            roles = (["引题"] if name == "observation" else []) + ["读数"]
            if body.get("calculations"):
                roles.append("推导")
            count = len(paragraphs) - len(roles) - (2 if name == "context" else 0)
            _require(count > 0)
            roles.extend(["解释"]*count)
            if name == "context":
                roles.extend(["限制", "追问"])
        else:
            roles = ["图题图注" if name.startswith("chart.") else "标题摘要"]*len(paragraphs)
        n = start
        for role, line in zip(roles, paragraphs, strict=True):
            for match in reader_sentences(line):
                n += 1
                groups[role].append(n)
                if _CONDITION.search(match[0]):
                    cues.append(n)
                if name in body["blocks"] or name == "summary" or name.endswith(".caption"):
                    sentences[n] = match[0]
        _require(n == start+len(fields[name]))
    return dict(groups=dict(groups), conditions=cues, compare=_compare(sentences))


def attach(body, evidence):
    """Recompute on every submission. No free text from the article enters the map."""
    _require(body["as_of"] == evidence.issue.as_of)
    lines = {s.id: list(s.fact_ids) for s in evidence.series}
    _require(lines == body["charts"])
    verified = {r.id: r for r in evidence.facts if r.status == "verified"}
    facts = {}
    for row in body["facts"]:
        key = row["id"]
        _require(key in verified and key not in facts and
                 row == verified[key].model_dump(mode="json", exclude={"source"}))
        facts[key] = verified[key]
    try:
        boundary = _boundary(evidence.topic.recipe, facts, lines)
    except (KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError("审读缺少已核验依据") from exc
    body["review_map"] = _schedule(body) | dict(boundary=boundary)
