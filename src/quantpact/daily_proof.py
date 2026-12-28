"""Short, scoped arithmetic witnesses for reviewers, never an editorial verdict."""
from fractions import Fraction
from itertools import pairwise

from .daily_measures import _board_rows
from .daily_study import build
from .daily_types import Evidence


def _require(ok):
    if not ok:
        raise ValueError("审校复算与本期证据不一致")


def _counts(f, *names):
    return tuple(int(f[k].value) for k in names)


def _ratio(row):
    return int(row.numerator), int(row.denominator)


def _volume(f, lines):
    daily = [_ratio(f[k]) for k in lines["daily_breadth"]]
    cash = [Fraction(f[k].value) for k in lines["daily_cash"]]
    # Compare cross-products, not the displayed percentage or its delta.
    changes = [b * n - a * m for (a, n), (b, m) in pairwise(daily)]
    selected = [i for i, (a, b) in enumerate(pairwise(cash)) if b > a]
    wider = sum(changes[i] > 0 for i in selected)
    flat = sum(changes[i] == 0 for i in selected)
    events = [i for i in selected if changes[i] < 0]
    follow = [changes[i+1] for i in events if i+1 < len(changes)]
    rebound = sum(v > 0 for v in follow)
    _require(_counts(f, "pairs", "both_up", "breadth_flat", "events")
             == (len(changes), wider, flat, len(events)))
    _require(_counts(f, "observed", "rises", "falls", "flat")
             == (len(follow), rebound, sum(v < 0 for v in follow), follow.count(0)))
    _require(_ratio(f["rebound_share"]) == (rebound, len(follow)) if follow else "rebound_share" not in f)
    size, both, gain, loss = _counts(f, "joint_size", "joint_both", "joint_gain", "joint_loss")
    equal = sum(a == b for a, b in pairwise(cash))
    excluded = len(changes)-len(selected)
    direction = "扩大" if changes[-1] > 0 else "收窄" if changes[-1] < 0 else "持平"
    return [
        f"逐日总额按后期记日，{len(changes)}对中后期严格较高入选{len(selected)}对，"
        f"排除{excluded}对（相等{equal}、较低{excluded-equal}）。末对上涨占比{direction}。",
        f"入选组上涨占比扩大{wider}、持平{flat}、收窄{len(events)}。仅从收窄组查后一期，"
        f"可观察后续{len(follow)}对，其中回升{rebound}次。",
        f"末对共同名单{size}只，两次收涨{both}只，收涨组转入{gain}只、转出{loss}只，"
        f"两次均未收涨{size-both-gain-loss}只。名单相同不保证收涨组相同。",
    ]


def _streak(f, lines):
    rows = [_ratio(f[k]) for k in lines["daily_breadth"]]
    up, n = rows[-1]
    # At most floor(n / 2) winners can fail a strict majority.
    low = n // 2
    if up > low:
        lost = up-low
        step = f"减少{lost}只才不达标（{up}−{lost}={low}），少减一只仍达标（{up}−{lost-1}={low+1}）"
    else:
        step = f"增加{low+1-up}只才达标（{up}+{low+1-up}={low+1}）"
    passed = [a > b-a for a, b in rows]
    length, gaps = _counts(f, "streak", "gaps")
    if not gaps:
        count = next((i for i, hit in enumerate(reversed(passed)) if not hit), len(rows))
        _require(length == count)
    return [
        f"末期收涨{up}/{n}，严格过半至少{low+1}只。仅改末期收涨状态，名单和其余状态固定，{step}。"
        "这是末期反事实，不预测下一期。",
        f"全窗{sum(passed)}期严格过半，末尾连续{length}期。恰半或已知空日中断，"
        f"有{gaps}个相邻间隔跨已知空日。",
    ]


def _ma(f):
    above, eligible = _ratio(f["ma_share"])
    rising, total = _ratio(f["up_share"])
    both, below, missing = _counts(f, "joint_above", "joint_below", "joint_missing")
    return [
        f"末期站上比例按合格名单算为{above}/{eligible}，全体中确认站上为{above}/{total}。"
        f"收涨组{rising}只拆为站上{both}、合格未站上{below}、缺历史{missing}。"
        f"站上却未收涨{above-both}只。缺历史者不参与均线判定。",
    ]


def _turnover(f):
    size, removed, both, gain, cut = _counts(f, "joint_size", "removed_one", "joint_both",
                                             "joint_gain", "joint_cut_up")
    net, rest = (Fraction(f[k].value) for k in ("common_net", "rest_one"))
    relation = "归零" if not rest else "反向" if net * rest < 0 else "同向"
    return [
        f"以原净变化定方向，按实际名单剔除。中间档剔除后净变化{relation}。"
        f"末期收涨家数在剔除组为{cut}/{removed}，保留组为{both+gain-cut}/{size-removed}。"
        "收涨比较收盘价与前收盘，和成交额增减分开。",
    ]


def _boards(f, lines):
    up, total = map(sum, zip(*(_ratio(f[k]) for k in lines["board_up_shares"])))
    flat = int(f["joint_flat"].value)
    leaders = []
    for key in ("board_returns", "board_up_shares"):
        _, ranks = _board_rows(key, f)
        leaders.append({name for name, rank in ranks.items() if rank.value == "1"})
    return [
        f"末期合并{total}只，收涨{up}、平盘{flat}、收跌{total-up-flat}，平盘留在分母。"
        f"含全部并列，等权涨跌幅首位{len(leaders[0])}个，板内上涨占比首位{len(leaders[1])}个，"
        f"共同居首{len(leaders[0] & leaders[1])}个。",
    ]


def verify(evidence: Evidence) -> list[str]:
    """Operate on a bound study only. Reuse its series, cut, rank and cross-count checks."""
    try:
        build(evidence)
        facts = {row.id: row for row in evidence.facts}
        lines = {line.id: line.fact_ids for line in evidence.series}
        match evidence.topic.recipe:
            case "volume_breadth":
                return _volume(facts, lines)
            case "breadth_streak":
                return _streak(facts, lines)
            case "indicator_explainer" | "ma20_breadth":
                return _ma(facts)
            case "turnover_concentration":
                return _turnover(facts)
            case "board_rank":
                return _boards(facts, lines)
    except (ArithmeticError, IndexError, KeyError, TypeError) as exc:
        raise ValueError("审校复算所需的本期证据缺失或无效") from exc
    raise ValueError("无对应审校复算")
