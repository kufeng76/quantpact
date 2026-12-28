"""Tight intersection bounds from verified counts, without inferring identities."""
from .daily_story import story
from .daily_types import Evidence, Fact


def _require(condition):
    if not condition:
        raise ValueError("交集依据缺失或口径不符")


def _measure(fact: Fact, unit: str, scope: str, comparison: str | None):
    _require(fact.status == "verified" and fact.source == "Tushare 沪深日线"
             and (fact.unit, fact.scope, fact.comparison) == (unit, scope, comparison)
             and (fact.numerator is not None) == (unit == "%"))
    return int(fact.numerator if unit == "%" else fact.value)


def _bounds(total, left_min, left_max, right):
    # With a fixed left size, place as many left members outside (inside)
    # the right group as possible. Both extrema are nondecreasing in the left size.
    _require(0 <= left_min <= left_max <= total and 0 <= right <= total)
    return [max(0, left_min + right - total), min(left_max, right)]


def _ma(facts, daily):
    up = int(daily[-1].numerator)
    start = daily[0].as_of
    groups = {"stock_count": "当日沪深样本", "ma_eligible": "拥有完整二十期收盘",
              "ma_above": "严格站上未复权均线", "ma_not_above": "合格但未站上", "ma_missing": "历史不足"}
    counts = {k: _measure(facts[k], "只", scope, start) for k, scope in groups.items()}
    _measure(facts["coverage"], "%", "均线历史合格率", start)
    _measure(facts["ma_share"], "%", "合格样本站上均线占比", start)
    total, eligible = counts["stock_count"], counts["ma_eligible"]
    sets = {"合格": eligible, "站上": counts["ma_above"], "合格未站上": counts["ma_not_above"],
            "历史不足": counts["ma_missing"]}
    _require(all(eligible <= int(f.denominator) for f in daily))
    return {
        "全集": "当日全样本", "日期": [daily[-1].as_of], "总家数": total,
        "当日收涨": up, **sets,
        "交集家数": {group + "且收涨": _bounds(total, size, size, up) for group, size in sets.items()},
        "依据": [*groups, "coverage", "ma_share", "up_share"],
        "限制": "站上组属于合格组，历史不足者无法判断是否站上。各交集单独取界，不能任意组合。",
    }


def _pair(facts, daily, volume):
    old, new = daily[-2:]
    n = _measure(facts["common_count"], "只", "两期共同样本", old.as_of)
    out = _measure(facts["exited"], "只", "仅前期有记录", old.as_of)
    _measure(facts["entered"], "只", "仅当期有记录", old.as_of)
    scope = "两期共同样本当期上涨占比"
    now = _measure(facts["common_up_share"], "%", scope if volume else "最近" + scope, old.as_of)
    refs = [old.id, new.id, "common_count", "exited", "entered", "common_up_share"]
    if volume:
        low = high = _measure(facts["common_prior_share"], "%", "两期共同样本前期上涨占比", new.as_of)
        refs.append("common_prior_share")
        limit = "仅取共同名单各端收涨家数，不能用逐日全样本替代。"
    else:
        # Only the current common numerator is supplied. At most 'out'
        # earlier risers could have left, irrespective of the entrants.
        _require("common_prior_share" not in facts)
        prior = int(old.numerator)
        low, high = max(0, prior - out), min(prior, n)
        limit = "前期共同收涨下限为前期全样本收涨减前期独有家数，最低取零。只看最近两次有效观测，不外推整段连续性。"
    return {
        "全集": "最近两次有效观测的共同名单", "日期": [old.as_of, new.as_of], "总家数": n,
        "前期收涨": [low, high], "末期收涨": now,
        "交集家数": {"前后均收涨": _bounds(n, low, high, now)}, "依据": refs, "限制": limit,
    }


def review_bounds(evidence: Evidence) -> dict:
    """Audit the source facts and return JSON-ready bounds for the reviewer."""
    recipe = evidence.topic.recipe
    if recipe in {"board_rank", "turnover_concentration"}:
        return {}
    # Reuse the bound story's checks on dates, observed ratios, series order,
    # partition sums, membership changes and independent verification.
    story(evidence)
    facts = {f.id: f for f in evidence.facts}
    lines = {s.id: s.fact_ids for s in evidence.series}
    daily = [facts[k] for k in lines["daily_breadth"]]
    _require(set(lines["daily_breadth"]) == {k for k in facts if k == "up_share" or k.startswith("up_share_")})
    for row in daily:
        _measure(row, "%", "当日沪深样本上涨占比", None)
    if recipe in {"ma20_breadth", "indicator_explainer"}:
        _require(lines.get("ma_and_daily") == ("ma_share", "up_share")
                 and lines.get("denominators") == ("ma_eligible", "stock_count")
                 and lines.get("eligibility_partition") == ("ma_above", "ma_not_above", "ma_missing"))
        result = _ma(facts, daily)
    else:
        result = _pair(facts, daily, recipe == "volume_breadth")
    return result | {"读法": "家数区间含上下限，相等才锁定家数。不能据此点名。"}


def _extent(bounds):
    low, high = bounds
    if not high:
        return "没有交集"
    if not low:
        return "可能重合，也可能互不重合"
    return "必有重合，重合家数" + ("确定" if low == high else "不确定")


def writer_note(evidence: Evidence) -> str:
    """Use fixed qualitative language only. Never interpolate evidence text."""
    result = review_bounds(evidence)
    if not result:
        return ""
    bounds = result["交集家数"]
    if "站上且收涨" in bounds:
        note = ("按当日全样本看，合格组与收涨组" + _extent(bounds["合格且收涨"])
                + "，站上组与收涨组" + _extent(bounds["站上且收涨"])
                + "。资格与站上分段谈，区分可能归类和确有收涨者。")
    else:
        note = "在最近这对有效观测的共同名单内，"
        if evidence.topic.recipe == "volume_breadth":
            exceeds = result["前期收涨"][0] + result["末期收涨"] > result["总家数"]
            note += "前后收涨家数之和" + ("超过" if exceeds else "未超过") + "共同家数，"
        note += "前期与末期收涨组" + _extent(bounds["前后均收涨"]) + "。"
        if evidence.topic.recipe == "volume_breadth":
            note += "只在共同名单段解释，分清假设与实测。"
        elif any(int(f.value) for f in evidence.facts if f.id in ("entered", "exited")):
            note += "此项仅供校验，名单有变化，不要在文章中讨论跨期重合。"
        else:
            note += "只在名单对照处谈重合，别从连续达标推断整段都是同批成员收涨。"
    return note + "不猜成员，不跨段复述。"
