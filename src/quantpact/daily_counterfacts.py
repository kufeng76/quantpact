"""Scope counterexamples using verified aggregates. They never issue a review decision."""
from fractions import Fraction
from itertools import combinations, pairwise, takewhile

from .daily_study import build
from .daily_types import Evidence


def _require(value):
    if not value:
        raise ValueError("反例核算与本期证据不一致")


def _ratio(fact):
    return int(fact.numerator), int(fact.denominator)


def _crossing(label, row):
    up, n = _ratio(row)
    # Nearest attainable count on the other side of the strict majority.
    passed = up > n-up
    target = n//2 + int(not passed)
    near = target + (1 if passed else -1)
    _require(0 <= near <= n and 0 <= target <= n and
             (2*target > n) != passed and (2*near > n) == passed)
    verb = "减" if passed else "增"
    return (f"只改{label}（{row.as_of}）收涨状态，原{up}/{n}，"
            f"至少{verb}{abs(target-up)}只至{target}只才改变严格过半判定，少改一只为{near}只。")


def _run(flags):
    return sum(takewhile(bool, reversed(flags)))


def _triggers(flags):
    return {i for i, (a, b) in enumerate(pairwise(flags)) if a and not b}


def _swap_counts(flags):
    """Swap observations between fixed date slots. Only valid without known gaps."""
    before = _triggers(flags)
    initial = _run(flags)
    trial = list(flags)
    total = terminal = length = failed = 0
    example = None
    for a, b in combinations(range(len(flags)//2, len(flags)), 2):
        trial[a], trial[b] = flags[b], flags[a]
        total += 1
        terminal += trial[-1] != flags[-1]
        length += _run(trial) != initial
        diff = before ^ _triggers(trial)
        failed += bool(diff)
        if example is None and diff and b < len(flags)-2:
            pos = min(diff)
            example = (a, b, pos, pos in before)
        trial[a], trial[b] = flags[a], flags[b]
    return total, terminal, length, failed, example


def _streak(f, lines):
    rows = [f[k] for k in lines["daily_breadth"]]
    flags = [2*a > b for a, b in map(_ratio, rows)]
    length = int(f["streak"].value)
    text = "假设各期名单固定，仅改变指定期部分股票的收涨状态。" + _crossing("末期", rows[-1]) + _crossing("前期", rows[-2])
    if length >= 2:
        text += "只让前期失去过半，末尾仅剩1期。只让末期失去过半，末尾归零。"
    shares = [Fraction(*_ratio(row)) for row in rows]
    first = shares[0]
    low = 1 + sum(v < first for v in shares)
    high = sum(v <= first for v in shares)
    n = len(rows)-1
    middle = f"第{n//2+1}项" if n % 2 else f"第{n//2}与第{n//2+1}项的均值"
    rank = str(low) if low == high else f"{low}至{high}"
    median = f"全窗上涨占比从小到大排序，最早观测占比所在名次为第{rank}。移去该次后重排{n}项，中位数取{middle}。"
    base = "固定各日期，后段内两两交换整期观测，分段达标频率及段内合并收涨比例不变。"
    if int(f["gaps"].value):
        return [text, base+"跨已知空日的间隔仅有总数，不能据此定位并逐对推演。", median]
    _require(_run(flags) == length and sum(flags[:-1]) == int(f["observed"].value))
    total, terminal, run, events, example = _swap_counts(flags)
    base += (f"试算{total}种交换，末期过半判定变化{terminal}种，末尾长度变化{run}种，"
             f"过半后未过半的触发日集合变化{events}种。")
    if example:
        a, b, pos, was = example
        base += (f"例如最后两期不动，交换{rows[a].as_of}与{rows[b].as_of}的观测，"
                 f"{rows[pos].as_of}{'不再是' if was else '变成'}触发日。")
    return [text, base, median]


def _volume(f, lines):
    cash = [Fraction(f[k].value) for k in lines["daily_cash"]]
    rates = [Fraction(*_ratio(f[k])) for k in lines["daily_breadth"]]
    _require(len(rates) == len(cash))
    picks = [i for i, (a, b) in enumerate(pairwise(cash)) if a < b]
    narrower = sum(rates[i+1] < rates[i] for i in picks)
    _require(narrower == int(f["events"].value))
    high = sum(a < b > c for a, b, c in zip(cash, cash[1:], cash[2:]))
    return [f"本窗内成交额严格高于相邻两期的中间观测有{high}期。"
            "按逐日总额严格增加筛选时，若中间总额高于两侧，前对入选、后对落选，不能据此断言前对上涨占比收窄。"
            f"实测入选{len(picks)}对，收窄{narrower}对。",
            "另假设两组均有人、两组名单不变且成交总额固定为正，收涨组占家数一半、占金额四分之一，再从未收涨组转入总额的四分之一。"
            "金额占比变而家数占比不变，转后两比例可相等。若同一组其他成员合计金额不变，其对全体金额差贡献为零。"]


def _ma(f):
    above, eligible = _ratio(f["ma_share"])
    up, total = _ratio(f["up_share"])
    _require([above, eligible-above, total-eligible] ==
             [int(f[k].value) for k in ("ma_above", "ma_not_above", "ma_missing")])
    same = "相等" if above*total == up*eligible else "不等"
    return [f"站上{above}/{eligible}与收涨{up}/{total}交叉相乘为{above*total}和{up*eligible}，比例{same}。"
            f"只看合格股，收涨分子为{up-int(f['joint_missing'].value)}，分母为{eligible}。",
            "假设今日收盘等于此前十九期收盘的均值，则今日恰在含今日的均线上，即使高于前收盘也未站上。"
            "若同一窗口两股只缺同一天且都用同一个更早日期补齐，时段仍相同。补借不必然导致错位。"]


def _turnover(f):
    n = int(f["common_count"].value)
    target, removed = (int(f[k].value) for k in ("target_one", "removed_one"))
    net, rest = (Fraction(f[k].value) for k in ("common_net", "rest_one"))
    _require((target-1)*100 < n <= target*100 and 0 < removed < n and (net-rest)*net > 0)
    return [f"中间档按共同名单{n}只的百分之一向上取整，目标{target}只，实取{removed}只，余{n-removed}只。"
            "假设同向并列边界只取部分，等差额换人不会改变净差，但若两人成交额基数不同，各期保留总额可能不同。"
            "实际规则是边界并列一起剔除。"]


def _boards(f, lines):
    groups = [_ratio(f[k]) for k in lines["board_up_shares"]]
    peak = max(Fraction(a, n) for a, n in groups)
    leaders = sum(a == n*peak for a, n in groups)
    _require(sum(f[k].value == "1" for k in f if k.startswith("board_up_rank_")) == leaders)
    multiple = sum(n > 1 for _, n in groups)
    return [f"各板收涨家数除以本板家数，按未舍入比例居首的共{leaders}个。"
            f"多成员板块共{multiple}个。假设有收涨者，只改其涨幅且不改变谁收涨，上涨占比榜不动。"
            "等权均值可能变，但若未改变与其余板块的高低和并列关系，名次也不变。"]


def examples(evidence: Evidence) -> list[str]:
    """Accept current research evidence only, with all bound series and checks intact."""
    try:
        build(evidence)
        f = {row.id: row for row in evidence.facts}
        lines = {series.id: series.fact_ids for series in evidence.series}
        match evidence.topic.recipe:
            case "breadth_streak":
                return _streak(f, lines)
            case "volume_breadth":
                return _volume(f, lines)
            case "ma20_breadth" | "indicator_explainer":
                return _ma(f)
            case "turnover_concentration":
                return _turnover(f)
            case "board_rank":
                return _boards(f, lines)
    except (ArithmeticError, IndexError, KeyError, TypeError) as exc:
        raise ValueError("反例核算缺少必要证据") from exc
    raise ValueError("无对应反例核算")
