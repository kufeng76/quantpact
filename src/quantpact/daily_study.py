"""Reader-facing studies derived from the independently verified aggregate and joint counts."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from fractions import Fraction

from .daily_findings import Finding, _cash, _counts, _display, _require, _units, build as baseline
from .daily_measures import _BOARDS, _board_rows
from .daily_types import Evidence


_ARCHIVED = ContextVar("study01_layout", default=False)


@contextmanager
def archived_layout():
    """Offline replay only. Never infer legacy output from model text or a failed verification."""
    token = _ARCHIVED.set(True)
    try:
        yield
    finally:
        _ARCHIVED.reset(token)


def current_layout():
    return not _ARCHIVED.get()


_PAIR = ("joint_size", "joint_both", "joint_gain", "joint_loss")
_GROUPS = ("joint_above", "joint_below", "joint_missing")


def _ratio(a, b):
    return _display(Fraction(100*a, b), "%")


def _counts_of(f, keys):
    _units(f, "只", *keys)
    _require(all(f[k].status == "verified" for k in keys))
    return tuple(int(f[k].value) for k in keys)


def _pair(f):
    size, both, gain, loss = _counts_of(f, _PAIR)
    _require(size == int(f["common_count"].value) and size >= both + gain + loss)
    _require(all(f[k].comparison == f["common_count"].comparison for k in _PAIR))
    if "common_up_share" in f:
        _require(_counts(f["common_up_share"]) == (both + gain, size))
    if "common_prior_share" in f:
        _require(_counts(f["common_prior_share"]) == (both + loss, size))
    return size, both, gain, loss


def _append(item, text, refs, brief):
    return replace(item, text=item.text + text, refs=tuple(dict.fromkeys((*item.refs, *refs))),
                   brief=item.brief + "，" + brief)


def _change(n):
    return "多" + _display(n) if n > 0 else "少" + _display(n) if n < 0 else "相同"


def _difference(n):
    return f"多了{n}只" if n > 0 else f"少了{-n}只" if n else "不变"


def _matched_changes(size, both, gain, loss, counts):
    changed = gain + loss
    if not changed:
        same = sum(x == y for x, y in zip(counts, counts[1:]))
        return (f"全窗按各期自己的名单统计，收涨家数相等的相邻观测有{same}对。"
                "只看窗口最后两期，逐只核对后，没有股票改变收涨状态。")
    text = f"两天收涨状态不同的股票占这份名单的{_ratio(changed, size)}。"
    if gain and loss:
        text += (f"把转为收涨和不再收涨的股票一一配对，能配成{min(gain, loss)}对，"
                 f"相互抵消后，末期收涨家数{_difference(gain-loss)}。")
    elif both:
        text += (f"合并两天的收涨名单，去掉重复成员，共有{both+changed}只。"
                 f"其中只在一天收涨的占{_ratio(changed, both+changed)}。")
    else:
        text += "两天中没有重复收涨者，发生变化的成员都只在" + ("末期" if gain else "前期") + "收涨。"
    return text


def _selection(f, cash, moves, item):
    """Rank a dated, explicitly included pair against the excluded pairs."""
    excluded = [(i, abs(move)) for i, (amount, move) in enumerate(moves) if amount <= 0]
    peak = max(v for _, v in excluded)
    position = max(i for i, v in excluded if v == peak)
    span = abs(moves[-1][1])
    degree = "超过" if span > peak else "等于" if span == peak else "小于"
    end = f"{f[cash[-2]].as_of}和{f[cash[-1]].as_of}"
    dates = f"{f[cash[position]].as_of}和{f[cash[position+1]].as_of}"
    text = ("在逐日成交额持平或减少的未入选组中，按未舍入的上涨占比比较变动的绝对值，"
            f"最大为{_display(100*peak, '个百分点')}，该组最近一次达到这个幅度的是{dates}这一对。"
            f"窗口最后两期（{end}）属于成交额增加组，上涨占比变动的绝对值为"
            f"{_display(100*span, '个百分点')}，{degree}未入选组的最大值。")
    return replace(item, text=text, brief="比较窗口最后两期与未入选配对的上涨占比变动幅度")


def _volume(f, lines, base, planned):
    cash, daily = lines["daily_cash"], lines["daily_breadth"]
    old, new = (_cash(f[k]) for k in cash[-2:])
    (u, n), (v, m) = (_counts(f[k]) for k in daily[-2:])
    first = base[0]
    if m != n:
        projected = old*m/n
        text = (f"把前期平均每只的成交额乘以末期家数，得到{_display(projected)}。"
                f"只换家数，试算总额与前期相比{_change(projected-old)}，实际末期总额与这笔假设金额相比则{_change(new-projected)}。")
        first = _append(first, text, (), "按前期均额试算家数变化的影响")
    elif len(cash) > 2:
        # Compare exact daily means, which need not have the same denominators.
        prior = [_cash(f[key]) / int(f[share].denominator)
                 for key, share in zip(cash[:-1], daily[:-1], strict=True)]
        greater = sum(x > new/m for x in prior)
        text = ("把每一期都折成每只股票的平均成交额，按未舍入的结果比较，"
                f"此前{len(prior)}期中，高于末期的有{greater}期，与末期相同的有{prior.count(new/m)}期。")
        first = _append(first, text, (*cash, *daily), "按各期名单比较每只均额的历史位置")

    size, both, gain, loss = _pair(f)
    prior_only, now_only = u - both - loss, v - both - gain
    _require(0 <= prior_only <= n-size and 0 <= now_only <= m-size)
    text = (f"把两日共同名单逐只配对，两次都收涨的有{both}只。"
            f"由未收涨转为收涨的有{gain}只，由收涨转为未收涨的有{loss}只。")
    brief = "共同名单内" + ("有转为收涨也有转为未收涨" if gain and loss else "只有转为收涨的变化" if gain else
                            "只有转为未收涨的变化" if loss else "收涨状态不变")
    if n != size or m != size:
        text += (f"再把只出现一次的成员算回去，前期独有组有{prior_only}只收涨，末期独有组有{now_only}只收涨。"
                 f"合并来看，共同名单的收涨家数{_difference(gain-loss)}，独有组的末期收涨家数与前期相比{_difference(now_only-prior_only)}。")
        brief += "，另核对独有组收涨家数"
    elif planned:
        text = _matched_changes(size, both, gain, loss, [_counts(f[key])[0] for key in daily])
    elif both + loss:
        text += f"以前期收涨的{both+loss}只为分母，仍收涨的占{_ratio(both, both+loss)}。"
    else:
        text += f"其中既没在前期收涨、也没在末期收涨的有{size-gain}只。"
    refs = daily if planned and n == m == size and gain == loss == 0 else daily[-2:]
    second = Finding("comparison", text, (*_PAIR, "common_count", *refs, *lines["common_breadth"]), brief)

    values = [_cash(f[k]) for k in cash]
    rates = [Fraction(*_counts(f[k])) for k in daily]
    moves = [(b - a, after - before) for a, b, before, after in zip(values, values[1:], rates, rates[1:])]
    excluded = [move for amount, move in moves if amount <= 0]
    if planned and excluded:
        last = _selection(f, cash, moves, base[2])
    elif excluded:
        peak = max(map(abs, excluded))
        span = abs(rates[-1]-rates[-2])
        degree = "超过" if span > peak else "等于" if span == peak else "小于"
        text = (f"只看上涨占比变动的绝对值，未入选组的最大值为{_display(100*peak, '个百分点')}。"
                f"按未舍入的占比算，最近这对的变动幅度{degree}这个最大值。")
        last = _append(base[2], text, (), "用未入选配对的最大变动和末对作比较")
    else:
        increases = [a for a, _ in moves]
        pair = f"{f[cash[-2]].as_of}至{f[cash[-1]].as_of}的" if planned else "最近这对"
        last = Finding("context",
                       f"从窗口起点到末期，成交额合计多了{_display(new-values[0])}。"
                       f"其中{pair}增量占{_ratio(new-old, new-values[0])}。"
                       + ("此前没有其他配对，不能做跨期比较。" if len(increases) == 1 else
                          f"此前最大的单步增量为{_display(max(increases[:-1]))}。"),
                       cash, "计算末对成交额增量在全窗增量中的占比")
    return first, second, last


def _streak(f, lines, base, planned):
    ids = lines["daily_breadth"]
    rows = [_counts(f[k]) for k in ids]
    size, both, gain, loss = _pair(f)
    u, n = rows[-2]
    _require(0 <= u-both-loss <= n-size)
    text = (f"把最近两次有效观测中的{size}只共同成员逐只配对，两次都收涨的有{both}只。"
            f"另有{gain}只由未收涨转为收涨，{loss}只由收涨转为未收涨。")
    first = _append(base[0], text, (*_PAIR, "common_count", "common_up_share", ids[-2]),
                    "共同名单中" + ("存在两端都收涨的成员" if both else "两端收涨者没有重合"))
    mid = len(rows)//2

    def pooled(group):
        up, total = map(sum, zip(*group))
        return f"{total}条记录里有{up}次收涨，占{_ratio(up, total)}"

    second = Finding("comparison",
                     "换个角度，每只股票每期有记录就算一条，同一只出现在不同日期会反复计入。"
                     f"前段{pooled(rows[:mid])}。后段{pooled(rows[mid:])}。"
                     f"如果暂时拿掉末期，其余后段观测合在一起，{pooled(rows[mid:-1])}。",
                     (*ids, "first_half_share", "last_half_share"),
                     "逐条合并收涨记录，另算去掉末期的后段比例")
    rates = [Fraction(a, b) for a, b in rows]
    prior = rates[:-1]
    high, equal = sum(r > rates[-1] for r in prior), prior.count(rates[-1])
    half = rates.count(Fraction(1, 2))
    if half:
        share = _ratio(sum(r >= Fraction(1, 2) for r in rates), len(rows))
        trial = f"全窗恰好一半的有{half}期。假如把门槛放宽到至少一半，达标频率会是{share}。"
        if planned:
            trial = (f"全窗恰有一半股票收涨的观测共{half}期。"
                     f"假设把达标条件放宽到至少一半股票收涨，全窗达标频率会是{share}。")
        brief = "另算把压线期计入时的频率"
    else:
        peak = max(prior)
        days = [f[k].as_of for k, r in zip(ids[:-1], prior, strict=True) if r == peak]
        # If the prior peak does not exceed the last rate, its position and
        # multiplicity fully specify both the higher and equal counts.
        if not high and current_layout():
            relation = "与末期持平" if equal else "低于末期"
            last = Finding("context",
                           f"按未舍入的上涨占比比较，末期之前的{len(prior)}期里，最高值为{_ratio(peak, 1)}，"
                           f"{relation}，其间共有{len(days)}期达到这一峰值，最近一次是{days[-1]}。",
                           ids, "比较末期与此前峰值，核对峰值出现的次数和最近日期")
            return first, second, last
        trial = (f"末期之前，窗口内的最高占比为{_ratio(peak, 1)}，"
                 f"有{len(days)}期达到这一读数，最近一次是{days[-1]}。")
        brief = "另查此前峰值最近出现的日期"
    last = Finding("context",
                   f"按未舍入的上涨占比比较，前{len(prior)}期中，高于末期的有{high}期，"
                   f"与末期相等的有{equal}期。" + trial,
                   ids, "比较末期与此前占比，" + brief)
    return first, second, last


def _ma(f, lines, base, explain):
    both, below, absent = _counts_of(f, _GROUPS)
    above, eligible = _counts(f["ma_share"])
    up, total = _counts(f["up_share"])
    _require(all(f[k].comparison is None for k in _GROUPS))
    _require(both+below+absent == up and both <= above and below <= eligible-above and absent <= total-eligible)
    history = lines.get("ma_history", ("ma_share",))
    rates = base[2 if explain else 0]
    earlier = [Fraction(*_counts(f[k])) for k in history[:-1] if f[k].status == "verified"]
    if earlier:
        current = Fraction(above, eligible)
        count = sum(r < current for r in earlier)
        rates = _append(rates, f"沿各期自己的合格名单计算，此前可比较的{len(earlier)}期中，"
                        f"站上占比低于本期的有{count}期，与本期相同的有{earlier.count(current)}期。",
                        history, "将末期站上占比与此前可算的日期比较")

    known = up-absent
    split = (f"把当日收涨名单和历史记录对在一起，收涨者中有{absent}只历史不足。"
             f"其余{known}只放到{eligible}只合格股中，合格组内收涨占比为{_ratio(known, eligible)}。"
             if up else "当天没有股票收涨，合格组内收涨占比为0.00%。")
    coverage = Finding("observation" if explain else "comparison",
                       split
                       + (f"单看历史不足的{total-eligible}只，其中收涨的占{_ratio(absent,total-eligible)}。"
                          if total > eligible else "当日没有历史不足者，无法另算这一组的收涨占比。"),
                       ("ma_eligible", "ma_missing", "up_share", "joint_missing"),
                       "分开统计合格组和历史不足组，" + ("有收涨者缺历史" if absent else "收涨者中没有历史不足者"))
    if len(history) > 1:
        prev = f[lines["coverage_history"][-2]]
        _require(prev.as_of == f[history[-2]].as_of)
        then, population = _counts(prev)
        detail = (f"和前一次有效观测相比，当日样本家数{_difference(total-population)}，"
                  f"合格家数{_difference(eligible-then)}。")
        coverage = _append(coverage, detail, (prev.id,), "另查合格家数和当日样本规模的变动")
    groups = Finding("comparison" if explain else "context",
                     f"只在有资格判断均线的股票里核对，既收涨又站上的有{both}只，"
                     f"收涨却未站上的有{below}只，站上却没收涨的有{above-both}只。"
                     + (f"若改问全部{total}只中有多大比例已确认站上，答案是{_ratio(above,total)}，"
                        "这个分母也包括无法判断的成员。" if total > eligible else
                        f"没有收涨也没有站上的合格股有{eligible-above-below}只。"),
                     ("ma_share", "stock_count", "joint_above", "joint_below"),
                     "交叉核对合格组内收涨者和站上者，名单" + ("吻合" if above == both and not below else "不同"))
    return (coverage, groups, rates) if explain else (rates, coverage, groups)


def _turnover(f, lines, base, planned):
    size, both, gain, loss = _pair(f)
    net, rest = _cash(f["common_net"]), _cash(f["rest_one"])
    removed = int(f["removed_one"].value)
    cut_up, = _counts_of(f, ("joint_cut_up",))
    _require(f["joint_cut_up"].comparison == f["common_count"].comparison)
    rest_up = both + gain - cut_up
    _require(cut_up <= removed and 0 <= rest_up <= size-removed)
    change = net-rest
    direction = "增加" if change > 0 else "减少"
    means = []
    if removed > 1:
        means.append(f"剔除组平均每只{direction}{_display(change/removed)}")
    if size - removed > 1:
        means.append(f"保留组平均每只的成交额与前期相比{_change(rest/(size-removed))}")
    first = Finding("observation",
                    f"用原净额减去中间档剩余净额，可以算出剔除组的成交额合计{direction}{_display(change)}。"
                    f"两边都取绝对值，剔除组的差额相当于原净额的{_ratio(change, net)}。"
                    + ("，".join(means) + "。" if means else ""),
                    ("common_net", "rest_one", "common_count", "removed_one"), base[0].brief)
    second = _append(base[1],
                     f"把中间档的名单与末期收盘结果对照，剔除组中有{cut_up}只收涨，占{_ratio(cut_up,removed)}。"
                     f"保留组中有{rest_up}只收涨，占{_ratio(rest_up,size-removed)}。",
                     (*_PAIR, "joint_cut_up"), "按剔除组和保留组另查收涨比例")
    prior = [abs(_cash(f[k])) for k in lines["historical_net"][:-1] if f[k].status == "verified"]
    pair = "窗口最后两期" if planned else "最近这对"
    if any(prior):
        larger = sum(v > abs(net) for v in prior)
        last = _append(base[2], f"另看原净额的绝对值，计入零值，此前有读数的{len(prior)}对中，"
                       f"比{pair}大的有{larger}对，相等的有{prior.count(abs(net))}对。",
                       (), "核对原净额绝对值的历史位置")
    else:
        text = (f"在{pair}的共同名单中，逐只核对两日的收盘表现，"
                f"有{gain}只由前期未收涨转为收涨，{loss}只从收涨变为未收涨。"
                if gain or loss else
                f"这批共同成员中，前期有{both}只收涨，到末期没有成员改变收涨状态。")
        last = _append(base[2], text, _PAIR, "另查最近两端的收涨状态转换家数")
    return first, second, last


def _boards(f, lines, base):
    ids = lines["board_up_shares"]
    _, ranks = _board_rows("board_returns", f)
    counts = {f[k].scope.removesuffix(_BOARDS["board_up_shares"][1]): _counts(f[k]) for k in ids}
    up, total = map(sum, zip(*counts.values()))
    flat, = _counts_of(f, ("joint_flat",))
    _require(flat <= total-up and f["joint_flat"].comparison is None)
    subset = [counts[name] for name, rank in ranks.items() if rank.value == "1"]
    winners, n = map(sum, zip(*subset))
    name = "、".join(sorted(name for name, rank in ranks.items() if rank.value == "1"))
    if n < total:
        text = (f"等权涨跌幅居首的{name}合计有{n-winners}只未收涨，占该组的{_ratio(n-winners, n)}。"
                f"其余板块合计有{total-n-up+winners}只未收涨，占其样本的{_ratio(total-n-up+winners, total-n)}。")
    else:
        largest, smallest = max(x for x, _ in subset), min(x for x, _ in subset)
        text = (f"同样的等权涨跌幅，各板块收涨家数最多为{largest}只，最少为{smallest}只。"
                if largest != smallest else f"这批并列的板块，收涨家数也相同，都是{largest}只。")
    first = replace(base[0], text=text)
    if any(key in f for key in _PAIR):
        size, both, gain, loss = _counts_of(f, _PAIR)
        day = f["joint_size"].comparison
        _require(day and all(f[k].comparison == day < f[k].as_of for k in _PAIR))
        _require(size <= total and both + gain + loss <= size and 0 <= up - both - gain <= total - size)
        if size:
            text = (f"合并各板块再按股票逐只配对，最近两次有效观测有{size}只共同成员，"
                    f"两次都收涨的有{both}只，由未收涨转为收涨的有{gain}只。")
            first = _append(first, text, _PAIR, "另核对跨板合计的收涨重合")
    if total == flat:
        alternative = "若只统计收盘价有变动者，分母为零，不能算收涨比例。"
    elif flat:
        alternative = f"假如只看收盘价有变化的{total-flat}只，收涨者占{_ratio(up, total-flat)}。"
    else:
        alternative = ""
    text = (f"将各板块合在一起看，收涨{up}只，平盘{flat}只，收跌{total-up-flat}只。"
            f"在全部{total}只样本里，收涨者占{_ratio(up,total)}。" + alternative)
    second = _append(base[1], text, ("joint_flat",), "合并板块后核对平盘家数和收涨比例")
    history = lines["board_spread"]
    last = base[2]
    if len(history) > 1:
        spread = Fraction(f["spread"].value)
        prior = [Fraction(f[k].value) for k in history[:-1]]
        greater = sum(x > spread for x in prior)
        _, ranks_up = _board_rows("board_up_shares", f)
        shared = sorted(k for k in ranks if ranks[k].value == ranks_up[k].value == "1")
        jointly = ("两榜都居首的是" + "、".join(shared)
                   if shared else "本期没有板块同时在两榜居首")
        text = (f"{jointly}。按记录的首尾差比较，此前大于本期的有{greater}期，"
                f"与本期相等的有{prior.count(spread)}期。")
        last = replace(last, text=text, brief=last.brief + "，比较同组板块的历史首尾差",
                       refs=tuple(k for k in last.refs if k != "counterexamples"))
    return first, second, last


def build(evidence: Evidence, *, revised=False, planned=False) -> tuple[Finding, Finding, Finding]:
    """Bind every conclusion to a verified edition. Never substitute a bound for a joint count."""
    base = baseline(evidence, revised=revised, planned=planned)
    facts = {f.id: f for f in evidence.facts}
    lines = {s.id: s.fact_ids for s in evidence.series}
    try:
        match evidence.topic.recipe:
            case "volume_breadth":
                return _volume(facts, lines, base, planned)
            case "breadth_streak":
                return _streak(facts, lines, base, planned)
            case "turnover_concentration":
                return _turnover(facts, lines, base, planned)
            case "ma20_breadth" | "indicator_explainer":
                return _ma(facts, lines, base, evidence.topic.recipe == "indicator_explainer")
            case "board_rank":
                return _boards(facts, lines, base)
    except (ArithmeticError, KeyError, TypeError) as exc:
        raise ValueError("交叉核验记录缺失或无效") from exc
    raise ValueError("研究题材不符")
