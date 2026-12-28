"""Local, deterministic screening before deep research. No member rows leave rank."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction as F
from pathlib import Path
from typing import Literal, Mapping, Sequence

from . import market_revisions, market_store
from .daily_policy import DailyPolicy, allowed
from .daily_types import IssueKey, Recipe, Topic
from .market_rules import board, eligible
from .turnover import turnover_pair

RULE_VERSION = "r29-v2"
# These identifiers name the primary and mandatory contrast facts for each recipe.
SPECS = {
    "volume_breadth": ("成交额增加时，上涨面也扩大了吗？", ("turnover", "up_share", "common_up_share"),
                       "逐日样本与两期共同样本的上涨面方向"),
    "turnover_concentration": ("成交额的变化集中在哪里？", ("common_net", "rest_half", "rest_one", "rest_two"),
                               "分别剔除同向变化最大的三档成员，保留边界并列"),
    "ma20_breadth": ("站上均线的比例和当日上涨面各是多少？", ("ma_above", "ma_eligible", "up_share"),
                     "区分历史不足和合格未站上，并列全样本上涨占比"),
    "board_rank": ("涨幅领先的板块，上涨面也最广吗？", ("board_return", "board_up_share"),
                   "等权涨跌幅和板内上涨占比各自排名，并列完整保留"),
    "breadth_streak": ("最近上涨家数过半的状态持续了多久？", ("streak", "first_half_share", "up_share"),
                       "比较窗口前半段，并检查空日、样本更替和末期"),
    "indicator_explainer": ("为什么均线指标和当日上涨占比要看不同的分母？",
                            ("ma_eligible", "stock_count", "ma_missing"), "比较完整均线历史与实际到数家数"),
}


@dataclass(frozen=True)
class TopicSnapshot:
    market_root: Path
    issue: IssueKey
    policy: DailyPolicy
    calendar: Literal["open", "closed", "unknown"]
    weekends: bool = True
    long_closure: bool = False


@dataclass(frozen=True)
class HistoryEntry:
    recipe: Recipe
    as_of: str
    batch_digest: str | None = None
    signed_change: str | None = None


@dataclass(frozen=True)
class Ranking:
    topics: list[Topic]
    components: dict
    rejected: dict
    history_entries: dict[str, HistoryEntry] = field(default_factory=dict)
    available: dict = field(default_factory=dict)
    rule_version: str = RULE_VERSION


@dataclass(frozen=True)
class Observation:
    checks: tuple[str, ...]
    charts: tuple[str, ...]


# Named questions keep distinct visual roles and optional checks inspectable in the local audit.
_CHECKS = {
    "volume_breadth": ("common_base_cash", "prior_pair", "five_pairs"),
    "turnover_concentration": ("full_tail_sizes", "prior_pair", "five_tail_comparisons"),
    "breadth_streak": ("no_known_gap", "four_pairs", "nine_pairs"),
    "board_rank": ("third_board", "rank_variation", "matched_prior_boards"),
    "ma20_breadth": ("prior_eligible", "incomplete_history_group", "multi_date_ma"),
    "indicator_explainer": ("eligible_partition", "daily_breadth_recount", "previous_coverage_recount"),
}
_CHARTS = {
    "volume_breadth": ("daily_cash_and_breadth", "common_members", "historical_pairs"),
    "turnover_concentration": ("common_net", "tail_sensitivity", "historical_net"),
    "breadth_streak": ("latest_streak", "first_half_comparison", "breadth_history"),
    "board_rank": ("equal_weight_returns", "board_up_shares", "previous_spread"),
    "ma20_breadth": ("ma_eligible_share", "daily_up_share", "previous_ma_share"),
    "indicator_explainer": ("eligibility_partition", "daily_and_ma_denominators", "coverage_history"),
}


def _breadth(rows):
    return F(sum(price > ref for price, ref, _ in rows.values()), len(rows))


def _board_metrics(rows):
    groups = defaultdict(list)
    for code, (price, ref, _) in rows.items():
        groups[board(code)].append((price - ref) / ref)
    returns = {k: sum(v) / len(v) for k, v in groups.items()}
    breadth = {k: F(sum(x > 0 for x in v), len(v)) for k, v in groups.items()}
    return returns, breadth


def _ma(rows, index):
    if index < 19:
        return None
    window = rows[index-19:index+1]
    members = set.intersection(*(set(day) for day in window))
    if not members:
        return None
    above = sum(20 * window[-1][c][0] > sum(day[c][0] for day in window) for c in members)
    return F(above, len(members)), len(members)


def _observations(data, cutoff):
    dates = sorted(d for d in data["days"] if d <= cutoff)[-24:]
    source = [data["days"][d] for d in dates]
    rows = []
    for day in source:
        parsed = {}
        for c, row in day.items():
            if not eligible(c) or len(row) != 3:
                raise ValueError("行情成员无效")
            close, ref, cash = map(F, row)
            if min(close, ref) <= 0 or cash < 0:
                raise ValueError("行情数值无效")
            parsed[c] = close, ref, cash
        if not parsed:
            raise ValueError("行情观测为空")
        rows.append(parsed)

    records = {k: {} for k in SPECS}
    metrics = {k: {} for k in SPECS}
    ratios = [_breadth(day) for day in rows]
    streak = 0
    previous_spread = previous_ma = None
    previous_boards = set()
    previous_missing = None
    pair_dates = []
    tail_dates = []
    for i, (date, day) in enumerate(zip(dates, rows)):
        def save(recipe, checks, charts, *, as_of=date):
            records[recipe][as_of] = Observation(
                tuple(name for name, ok in zip(_CHECKS[recipe], checks, strict=True) if ok),
                tuple(name for name, ok in zip(_CHARTS[recipe], charts, strict=True) if ok),
            )

        old = rows[i-1] if i else {}
        common = old.keys() & day.keys()
        interval_empty = i and any(dates[i-1] < gap < date for gap in data.get("empty", []))
        current_streak = (0 if interval_empty else streak) + 1 if ratios[i] > F(1, 2) else 0
        if i and not interval_empty:
            metrics["breadth_streak"][date] = F(current_streak - streak)
        if common:
            pair_dates.append(i)
            pair_count = sum(j > i - 19 for j in pair_dates)
            old_cash = sum(old[c][2] for c in common)
            cash_change = sum(day[c][2] for c in common) - old_cash
            change_up = F(sum((day[c][0] > day[c][1]) - (old[c][0] > old[c][1])
                              for c in common), len(common))
            pair = turnover_pair(source[i-1], source[i])
            if F(pair["net"]) * 100000 != cash_change:
                raise ValueError("共同样本成交核对不符")
            all_cash = sum(r[2] for r in day.values()) - sum(r[2] for r in old.values())
            metrics["volume_breadth"][date] = change_up
            if old_cash:
                metrics["turnover_concentration"][date] = cash_change / old_cash
            if all_cash > 0:
                save("volume_breadth", (old_cash > 0, pair_count >= 2, pair_count >= 5),
                     (True, True, pair_count >= 2))
            tails = pair["tails"]
            if old_cash and cash_change and all(t["rest"] is not None for t in tails):
                tail_dates.append(i)
                tail_count = sum(j > i - 19 for j in tail_dates)
                save("turnover_concentration",
                     (not any(t["short"] for t in tails), pair_count >= 2, tail_count >= 5),
                     (True, True, pair_count >= 2))
            if i >= 2:
                save("breadth_streak",
                     (not interval_empty, pair_count >= 4, pair_count >= 9), (True, True, i >= 4))
        streak = current_streak

        returns, breadth = _board_metrics(day)
        spread = max(returns.values()) - min(returns.values())
        if len(returns) >= 2:
            rank_variation = len(set(returns.values())) > 1 and len(set(breadth.values())) > 1
            comparable = previous_boards == returns.keys()
            if comparable:
                metrics["board_rank"][date] = spread - previous_spread
            save("board_rank",
                 (len(returns) >= 3, rank_variation, comparable), (True, True, comparable))
        previous_spread, previous_boards = spread, set(returns)

        ma = _ma(rows, i)
        if ma:
            share, count = ma
            if previous_ma is not None:
                metrics["ma20_breadth"][date] = share - previous_ma
            save("ma20_breadth", (previous_ma is not None, count < len(day), i >= 21),
                 (True, True, previous_ma is not None))
            # An actual denominator mismatch; verify missing membership via a separate count.
            short = sum(any(c not in period for period in rows[i-19:i]) for c in day)
            if short != len(day) - count:
                raise ValueError("均线有效分母核对不符")
            missing_share = F(short, len(day))
            if previous_missing is not None:
                metrics["indicator_explainer"][date] = missing_share - previous_missing
            if short:
                # Reconcile the day-wide numerator independently, including ties.
                not_up = sum(close <= ref for close, ref, _ in day.values())
                recounted = F(len(day) - not_up, len(day))
                if recounted != ratios[i]:
                    raise ValueError("上涨家数核对不符")
                # Each stored coverage value already passed the independent membership count.
                has_history = previous_missing is not None
                save("indicator_explainer", (short == len(day) - count, recounted == ratios[i],
                                             has_history), (True, True, has_history))
            previous_missing = missing_share
        else:
            previous_missing = None
        previous_ma = ma[0] if ma else None
    return records, metrics


def _percentile(value, history):
    if value is None or not value or len(history) < 5:
        return F(0)
    # Midrank prevents a window of identical moves scoring as an extreme.
    return F(sum(2 * (abs(x) < abs(value)) + (abs(x) == abs(value)) for x in history),
             2 * len(history))


_CHANGE_NAME = {
    "volume_breadth": "共同样本上涨占比", "turnover_concentration": "共同样本成交额",
    "ma20_breadth": "均线站上占比", "board_rank": "板块等权涨幅极差",
    "breadth_streak": "过半持续期数", "indicator_explainer": "历史不足样本占比",
}


def _repeat_reason(metrics, entry, issue, value, prior):
    old = metrics.get(entry.as_of)
    if not value or old is None or entry.as_of >= issue.as_of or not entry.batch_digest:
        return None
    # An earlier cutoff can have a longer lookback even within the same market batch.
    if entry.signed_change != str(old):
        return None
    change_name = _CHANGE_NAME[entry.recipe]
    direction = "上升" if value > 0 else "下降"
    if old * value < 0:
        return f"相较 {entry.as_of}，{change_name}方向反转，本期{direction}"
    if len(prior) >= 5 and value != old:
        below = sum(x < value for x in prior)
        above = sum(x > value for x in prior)
        if max(below, above) * 10 >= 9 * len(prior):
            end = "高" if below > above else "低"
            return f"相较 {entry.as_of}，本期{change_name}{direction}，变化值位于可比窗口端部（{end}侧）"
    return None


def rank_with_audit(snapshot, history, prefs, *, clock=lambda: datetime.now(timezone.utc)):
    """Trusted local input; history oldest first, limited to recipe and fact cutoff."""
    issue = snapshot.issue
    def blocked(reason):
        return Ranking([], {}, dict.fromkeys(SPECS, reason))

    if not allowed(snapshot.policy, "local_research", issue, clock()):
        return blocked("缺少本机研究许可")
    closed = issue.edition in ("weekly", "explain")
    if closed:
        if snapshot.calendar != "closed" or not snapshot.weekends or issue.as_of >= issue.issue_day:
            return blocked("休市栏目未经确认")
    elif snapshot.calendar != "open" or issue.issue_day != issue.as_of:
        return blocked("目标交易日未经确认")

    locked = market_store.load_verified(snapshot.market_root)
    if not locked:
        return blocked("无已发布批次")
    data, raw = locked
    if data["digest"] != issue.batch_digest or issue.as_of not in data["days"]:
        return blocked("批次或截止日不符")
    revision = market_revisions.latest_event(snapshot.market_root, data)
    if revision and revision.get("missing"):
        return blocked("缺少修订依据")
    ranking = _rank_records(data, issue, history, prefs, long_closure=snapshot.long_closure)
    market_store.require_same_source(snapshot.market_root, raw)
    if not allowed(snapshot.policy, "local_research", issue, clock()):
        return blocked("缺少本机研究许可")
    return ranking


def _rank_records(data, issue, history, prefs, *, long_closure=False):
    """Pure screening shared with the embedded rehearsal, without access to a store."""
    records, metrics = _observations(data, issue.as_of)
    prior_dates = set(sorted(d for d in data["days"] if d < issue.as_of)[-20:])
    history = list(history)
    recent = history[-10:]
    past_recipes = {entry.recipe for entry in history} if issue.edition != "daily" and long_closure else set()
    components, rejected, candidates = {}, {}, []
    available, entries = {}, {}
    for recipe, (question, facts, contrast) in SPECS.items():
        sequence = records[recipe]
        latest = sequence.get(issue.as_of)
        if issue.edition == "explain" and recipe != "indicator_explainer":
            rejected[recipe] = "本期为休市栏目"
            continue
        if recipe in past_recipes:
            rejected[recipe] = "长假栏目仅采用未用过的题型"
            continue
        if not latest:
            rejected[recipe] = "缺少主证据或缺少必要对照"
            continue
        values = metrics[recipe]
        signed_change = values.get(issue.as_of)
        prior = [v for d, v in values.items() if d in prior_dates]
        evidence = F(len(latest.checks), len(_CHECKS[recipe]))
        available[recipe] = {"checks": latest.checks, "charts": latest.charts}
        entries[recipe] = HistoryEntry(recipe, issue.as_of, issue.batch_digest,
                                       str(signed_change) if signed_change is not None else None)
        change = _percentile(signed_change, prior)
        novelty = 1 - F(sum(e.recipe == recipe for e in recent), len(recent) or 1)
        relevance = {"preferred": F(1), "neutral": F(7, 10), "avoid": F(0)}[prefs.get(recipe, "neutral")]
        readability = F(len(latest.charts), 3)
        parts = dict(evidence=evidence, change=change, novelty=novelty, relevance=relevance,
                     readability=readability)
        components[recipe] = {k: float(v) for k, v in parts.items()}
        score = 30*evidence + 25*change + 20*novelty + 15*relevance + 10*readability
        reasons = [contrast, f"附加核验具备 {len(latest.checks)}/{len(_CHECKS[recipe])} 项，"
                   f"可比历史变化 {len(prior)} 期，可用图位 {len(latest.charts)}/3"]
        repeated = next((e for e in reversed(recent[-3:]) if e.recipe == recipe), None)
        if repeated:
            reason = _repeat_reason(values, repeated, issue, signed_change, prior)
            if not reason:
                rejected[recipe] = "近三期撞题，缺少可核算的新变化"
                continue
            reasons.append(reason)
        if score < 70:
            rejected[recipe] = "评分不足 70"
            continue
        topic = Topic(id=recipe, recipe=recipe, question=question, required_facts=facts,
                      contrast=contrast, reasons=tuple(reasons), score=float(score))
        candidates.append((score, evidence, topic))
    candidates.sort(key=lambda item: (-item[0], -item[1], item[2].recipe))
    regular = [item for item in candidates if item[2].recipe != "indicator_explainer"]
    if regular:
        for item in candidates:
            if item[2].recipe == "indicator_explainer":
                rejected[item[2].recipe] = "已有达标日稿，解释稿仅作回退"
        candidates = regular
    for _, _, topic in candidates[3:]:
        rejected[topic.recipe] = "排名在前三以外"
    return Ranking([topic for _, _, topic in candidates[:3]], components, rejected, entries, available)


def rank(snapshot: TopicSnapshot, history: Sequence[HistoryEntry],
         prefs: Mapping[Recipe, Literal["preferred", "neutral", "avoid"]]) -> list[Topic]:
    return rank_with_audit(snapshot, history, prefs).topics
