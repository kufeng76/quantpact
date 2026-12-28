"""Bind two in-process local calculations, optionally borrowing an operator-issued R28 run."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
import json
import re
from pathlib import Path

from . import daily_research_links, research_budget as budget, research_verify as verify
from .common import checksum
from .daily_check import Independent
from .daily_policy import DailyPolicy, allowed
from .daily_recipes import Primary
from .daily_topics import SPECS
from .daily_types import Check, Evidence, Fact, IssueKey, Series, Topic
from .research_api import ResearchError
from .research_audit import audit
from .research_report import require_reader_grant


@dataclass(frozen=True)
class AuthorizedAttempt:
    """Internal reference supplied by the local controller, never a tool argument."""
    root: Path
    run_id: str
    attempt: int
    policy: DailyPolicy
    job_id: str | None = None

    def __post_init__(self):
        if type(self.run_id) is not str or not re.fullmatch("[0-9a-f]{24}", self.run_id):
            raise ValueError("需要已授权的研究编号")
        if type(self.attempt) is not int or not 1 <= self.attempt <= 10:
            raise ValueError("原始尝试编号无效")


def evidence_digest(evidence: Evidence) -> str:
    return checksum(evidence.model_dump(mode="json"))


def _wire(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _json_tree(value):
    # json.dumps would silently coerce Python tuples and non-string keys.
    if isinstance(value, dict):
        return all(type(k) is str and _json_tree(v) for k, v in value.items())
    if isinstance(value, list):
        return all(_json_tree(v) for v in value)
    return type(value) in (str, int, float, bool, type(None))


def _check_reports(issue, topic, primary, check):
    if type(primary) is not Primary or type(check) is not Independent:
        raise ValueError("主算与独立复核来源不符")
    if (topic.id != topic.recipe
            or SPECS.get(topic.recipe) != (topic.question, topic.required_facts, topic.contrast)):
        raise ValueError("选题与配方不符")
    if (primary.keys() != {"issue", "topic", "facts", "series", "checks", "status"}
            or not _json_tree(primary) or not _json_tree(check)
            or primary["status"] != "ok" or _wire(primary) != _wire(check)
            or _wire(primary["issue"]) != _wire(issue.model_dump(mode="json"))
            or _wire(primary["topic"]) != _wire(topic.model_dump(mode="json"))):
        raise ValueError("两份完整计算结果、批次或选题不一致")


def _check_ratio(fact):
    num, den = fact.numerator, fact.denominator
    if num is None:
        if fact.unit == "%" and fact.id not in {"window_min", "window_median", "window_max"}:
            raise ValueError("比例缺少分子分母")
        return
    n, d = Decimal(num), Decimal(den)
    if fact.unit != "%" or d < 0 or d != d.to_integral_value():
        raise ValueError("分母口径无效")
    if fact.status != "verified":
        if n or d:
            raise ValueError("缺失比例与原始分母不符")
        return
    v = Decimal(fact.value)
    if fact.id == "board_return" or fact.id.startswith("board_return_"):
        # Both the sum of returns and the mean are 48-significant-digit projections.
        # Their underlying exact fractions need not terminate.
        def half_ulp(x):
            return Fraction(10) ** (x.adjusted() - 47) / 2 if x else 0
        error = abs(Fraction(v) - 100 * Fraction(n) / Fraction(d))
        if error > half_ulp(v) + 100 * half_ulp(n) / Fraction(d):
            raise ValueError("板块等权涨跌幅与样本口径不符")
    else:
        with localcontext() as ctx:
            ctx.prec = 48
            if n != n.to_integral_value() or not 0 <= n <= d or n.scaleb(2) / d != v:
                raise ValueError("比例与原始家数或期数不符")


def _check_measure(fact, cutoff):
    scale = {"%": 2, "亿元": 2, "个百分点": 2, "只": 0, "对": 0, "次": 0, "名": 0, "期": 0}
    if fact.scale != scale.get(fact.unit):
        raise ValueError("事实单位或显示精度无效")
    if fact.scale == 0 and fact.value is not None:
        n = Decimal(fact.value)
        if n < 0 or n != n.to_integral_value():
            raise ValueError("计数无效")
    _check_date(fact, cutoff)
    _check_ratio(fact)


def _check_date(fact, cutoff):
    if fact.comparison is not None:
        day = date.fromisoformat(fact.comparison).isoformat()
        if day != fact.comparison or day > cutoff:
            raise ValueError("对照日期无效")
    suffix = re.search(r"_(\d{4}-\d{2}-\d{2})$", fact.id)
    pair_end = suffix[1] if suffix else cutoff
    if fact.id.startswith("common_prior_"):
        # Prior observations are indexed by the end of their pair.
        valid = fact.comparison == pair_end and fact.as_of < pair_end
    elif fact.id in {"previous_ma_share", "first_half_share"}:
        valid = fact.as_of < cutoff
    else:
        valid = fact.as_of == pair_end
    if not valid:
        raise ValueError("事实引用日期不符")


def _check_ma(facts, cutoff):
    # Each rolling date has its own qualified universe and full daily population.
    shares = {f.as_of: f for f in facts.values() if f.id.startswith("ma_share") or f.id == "previous_ma_share"}
    for day, share in shares.items():
        suffix = "" if day == cutoff else "_" + day
        try:
            above, eligible, below, missing, total = (
                int(facts[key + suffix].value)
                for key in ("ma_above", "ma_eligible", "ma_not_above", "ma_missing", "stock_count"))
            daily = facts["up_share" + suffix]
            coverage = facts["coverage" + suffix]
        except (KeyError, TypeError, ValueError):
            raise ValueError("均线分组不完整") from None
        if (above + below != eligible or missing + eligible != total
                or (share.numerator, share.denominator) != (str(above), str(eligible))
                or (coverage.numerator, coverage.denominator) != (str(eligible), str(total))
                or daily.denominator != str(total)):
            raise ValueError("均线与逐日样本分组或分母不符")
    if cutoff not in shares:
        raise ValueError("缺少当期均线占比")


def _facts(issue, topic, raw):
    if type(raw) is not dict:
        raise ValueError("事实目录格式无效")
    facts = {}
    for key, value in raw.items():
        fact = Fact.model_validate(value)
        if (fact.id != key or fact.as_of > issue.as_of or fact.status == "conflict"
                or (fact.status == "missing" and fact.value is not None)):
            raise ValueError("事实编号、状态或日期不符")
        _check_measure(fact, issue.as_of)
        facts[key] = fact
    if any(key not in facts or facts[key].status != "verified" for key in topic.required_facts):
        raise ValueError("缺少已核对的必需事实")
    if topic.recipe in {"ma20_breadth", "indicator_explainer"}:
        _check_ma(facts, issue.as_of)
    return facts


def _items(model, values):
    if not isinstance(values, list):
        raise ValueError("目录格式无效")
    items = tuple(model.model_validate_json(_wire(v)) for v in values)
    if len({v.id for v in items}) != len(items):
        raise ValueError("目录编号重复")
    return items


def _series(raw, facts):
    lines = _items(Series, raw)
    if not lines:
        raise ValueError("缺少图表序列")
    for s in lines:
        ids = set(s.fact_ids)
        if (not ids or len(ids) != len(s.fact_ids) or not ids <= facts.keys()
                or len({(facts[k].unit, facts[k].scale) for k in ids}) != 1):
            raise ValueError("序列引用或单位无效")
    return lines


def _authorize(ref, issue):
    now = datetime.now(timezone.utc)
    if not all(allowed(ref.policy, action, issue, now)
               for action in ("local_research", "autonomous_research", "reader_draft")):
        raise PermissionError("缺少自主研究或读者稿许可")


def _checked_record(ref, issue, topic):
    state = budget._active(ref.root, ref.run_id)
    daily_research_links.check_access(ref.root, ref.run_id, ref.job_id, issue)
    if state["pending"]:
        raise ResearchError("RESEARCH_BUSY")
    if state["batch_digest"] != issue.batch_digest:
        raise ResearchError("BATCH_CHANGED")
    if "replay_limits" not in state:
        raise ResearchError("REPLAY_PLAN_REQUIRED")
    record = verify.load_authorized(ref.root, state, ref.attempt)
    if record.request["replay_of"] is not None:
        raise ResearchError("ORIGINAL_REQUIRED")
    require_reader_grant(state, record)
    verify.latest_match(record)
    proof = audit(record)
    if (proof.get("status") != "corroborated" or proof["topic"] != topic.recipe
            or record.request["question"] != topic.question or topic.recipe != "volume_breadth"
            or record.snapshot["manifest"]["as_of"] != issue.as_of):
        raise ResearchError("INSUFFICIENT_EVIDENCE")
    return record, proof["dates"], state["synthetic"]


def _event_dates(dates, facts, series):
    lines = {s.id: s.fact_ids for s in series}
    cash, breadth = lines.get("daily_cash", ()), lines.get("daily_breadth", ())
    if any([facts[k].as_of for k in ids] != dates for ids in (cash, breadth)):
        raise ResearchError("INSUFFICIENT_EVIDENCE")
    amounts = [Decimal(facts[k].value) for k in cash]
    shares = [Fraction(int(facts[k].numerator), int(facts[k].denominator)) for k in breadth]
    return [dates[i] for i in range(1, len(dates))
            if amounts[i] > amounts[i-1] and shares[i] < shares[i-1]]


def _augmentation(ref, issue, topic, facts, series):
    _authorize(ref, issue)
    with budget._lock(ref.root):
        record, event_dates, synthetic = _checked_record(ref, issue, topic)
        metrics = record.result["result"]["metrics"]
        dates = record.snapshot["manifest"]["dates"]
        if (_event_dates(dates, facts, series) != event_dates or any(type(v) is not int for v in metrics.values())
                or any(key not in facts or int(facts[key].value) != metrics[metric]
                       for metric, key in (("count", "events"), ("observed", "observed"),
                                           ("pairs", "pairs"), ("rises", "rises"),
                                           ("falls", "falls"), ("flat", "flat")))):
            raise ResearchError("INSUFFICIENT_EVIDENCE")
        source = ("合成演练，" if synthetic else "") + "同批汇总原始尝试、复跑与独立核算"
        extra = tuple(Fact(id="sample_" + key, value=str(metrics[key]), unit="对", scale=0,
                           as_of=issue.as_of, scope="逐日样本家数" + label + "的相邻观测",
                           comparison=dates[0], source=source, status="verified")
                      for key, label in (("increased", "增加"), ("decreased", "减少"), ("unchanged", "不变")))
        _authorize(ref, issue)
        return extra, Check(id="autonomous_research", status="verified", detail=source)


def bind(issue: IssueKey, topic: Topic, primary: Primary, check: Independent,
         optional_run: AuthorizedAttempt | None = None) -> Evidence:
    _check_reports(issue, topic, primary, check)
    facts = _facts(issue, topic, primary["facts"])
    series = _series(primary["series"], facts)
    checks = _items(Check, primary["checks"])
    ids = {c.id for c in checks}
    if (not {"counterexamples", "limits"} <= ids or ids & {"independent", "autonomous_research"}
            or any(c.status != "verified" for c in checks)):
        raise ValueError("复核记录不完整")
    checks += (Check(id="independent", status="verified", detail="同批原始行独立核算，逐项一致。"),)
    if optional_run is not None:
        extra, proof = _augmentation(optional_run, issue, topic, facts, series)
        if any(f.id in facts for f in extra) or any(s.id == "sample_changes" for s in series):
            raise ValueError("增强事实编号冲突")
        facts.update((f.id, f) for f in extra)
        series += (Series(id="sample_changes", label="逐日样本数量变化", fact_ids=tuple(f.id for f in extra)),)
        checks += (proof,)
    return Evidence(issue=issue, topic=topic, facts=tuple(facts[k] for k in sorted(facts)),
                    series=series, checks=checks)
