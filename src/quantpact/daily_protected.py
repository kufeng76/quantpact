"""Evidence-bound, independently selectable alternatives to planned research sentences."""
from dataclasses import replace
from fractions import Fraction
import re

from .daily_findings import Finding, _cash, _counts, _display, _require
from .daily_measures import _BOARDS, _board_rows
from .daily_study import _GROUPS, _PAIR, _counts_of, _pair, _ratio, build
from .daily_types import Evidence


def _points(delta):
    return _display(delta * 100, "个百分点")


def _ma(f, lines, explain):
    above, eligible = _counts(f["ma_share"])
    up, total = _counts(f["up_share"])
    both, below, missing_up = _counts_of(f, _GROUPS)
    threshold, rising = eligible//2+1, total//2+1
    step, daily = _points(Fraction(1, eligible)), _points(Fraction(1, total))
    rates = [
        f"判断是否严格过半时，若分母固定，站上家数相差1只对应站上占比相差{step}，收涨家数相差1只对应上涨占比相差{daily}。",
        f"合格的{eligible}只中，站上{threshold-1}只还不够，严格过半至少要{threshold}只，占{_ratio(threshold, eligible)}。",
        f"当日{total}只样本中，收涨{rising-1}只还不算过半，最低要有{rising}只，对应上涨占比为{_ratio(rising, total)}。",
    ]
    history = lines.get("ma_history", ("ma_share",))
    previous = [Fraction(*_counts(f[k])) for k in history[:-1] if f[k].status == "verified"]
    if previous:
        greater = sum(x > Fraction(above, eligible) for x in previous)
        rates.append(f"只看此前能算出站上占比的{len(previous)}期，按各期合格组核算，超过本期的有{greater}期。")
    # The coverage section cites the eligibility count, the cross-table section
    # cites stock_count and the thresholds cite the two fractions. Bind the
    # denominators to these separate, independently verified witnesses.
    missing = int(f["ma_missing"].value)
    _require(eligible == int(f["ma_eligible"].value) and total == eligible + missing == int(f["stock_count"].value))
    known = up-missing_up
    if up:
        coverage = [
            f"当日{up}只收涨股中，缺完整历史记录的有{missing_up}只，占收涨组的{_ratio(missing_up, up)}。",
            f"合格组内收涨{known}只，另有{eligible-known}只没有收涨，合格组的上涨占比为{_ratio(known, eligible)}。",
        ]
    else:
        coverage = [f"全体样本的收涨名单为空，{eligible}只历史合格股中，未收涨的占100.00%。"]
    coverage.append(f"历史不足组有{missing_up}只收涨、{missing-missing_up}只未收涨，组内上涨占比为{_ratio(missing_up, missing)}。"
                    if missing else "历史不足组为空，不能把这一组的上涨占比记作零。")
    if len(history) > 1:
        prev = f[lines["coverage_history"][-2]]
        n, size = _counts(prev)
        coverage.append(f"用样本家数减合格家数，历史不足的股票在{prev.as_of}有{size-n}只，在本期有{missing}只。")
    groups = [
        f"合格组里，收涨与站上至少满足一项的有{above+below}只，其中两项都满足的有{both}只，"
        f"只满足一项的有{above-both+below}只。",
        f"合格组有{eligible-above}只可以确认未站上，另有{missing}只历史不足，两类合计占全部样本的{_ratio(total-above, total)}。"
        if missing else f"合格组里有{eligible-above-below}只既未收涨也未站上，占该组的{_ratio(eligible-above-below, eligible)}。",
    ]
    return (coverage, groups, rates) if explain else (rates, coverage, groups)


def _streak(f, lines):
    keys = lines["daily_breadth"]
    rows = [_counts(f[k]) for k in keys]
    size, both, gain, loss = _pair(f)
    up, n = rows[-1]
    low = n//2
    high = low + 1
    count = up-low if up > low else high-up
    change = "收涨改为未收涨" if up > low else "未收涨改为收涨"
    near, far = (high, low) if up > low else (low, high)
    first = [
        f"末期样本固定为{n}只，严格过半所需的最低收涨占比是{_ratio(high, n)}，对应{high}只。",
        f"只改末期，名单和此前记录不动，把{count}只股票由{change}，收涨数会变为{far}只，"
        f"恰好改变达标判定，少改1只则有{near}只收涨，判定不变。",
        f"前后两次有效观测的共同名单共{size}只，有{both}只两次都收涨、{size-both-gain-loss}只两次都未收涨。",
        f"这{size}只共同成员中，有{gain+loss}只的收涨状态改变，末期收涨{both+gain}只，前期收涨{both+loss}只。",
    ]
    mid = len(rows)//2

    def pooled(name, part):
        rise, all_rows = map(sum, zip(*part))
        return f"{name}合计有{rise}次收涨、{all_rows-rise}次未收涨，按股票记录数计算的收涨比例为{_ratio(rise, all_rows)}。"

    middle = [
        f"把股票逐日计次，全窗共{sum(m for _, m in rows)}条记录，同一只股票在不同日期分别计入。",
        pooled(f"前段{mid}期", rows[:mid]),
        pooled(f"后段{len(rows)-mid}期", rows[mid:]),
        pooled(f"从后段扣掉末期的{n}条记录后，余下各期", rows[mid:-1]),
    ]
    rates = [Fraction(*pair) for pair in rows]
    previous = rates[:-1]
    minimum = min(rates)
    low_dates = [f[k].as_of for k, r in zip(keys, rates, strict=True) if r == minimum]
    range_check = (f"按未舍入的上涨占比核对，窗口内有{len(low_dates)}期达到最低值，"
                   f"首次出现在{low_dates[0]}，最近一次是{low_dates[-1]}。")
    peak = max(previous)
    half = sum(2*a == b for a, b in rows)
    if half:
        strict = sum(2*a > b for a, b in rows)
        day = max(f[k].as_of for k, (a, b) in zip(keys, rows, strict=True) if 2*a == b)
        last = [range_check, f"全窗有{half}期收涨家数恰好等于样本家数的一半，最近一次是{day}。",
                f"达标标准若从严格过半改为至少一半，全窗{len(rows)}期里的达标期数就从{strict}期变成{strict+half}期。"]
    elif peak > rates[-1]:
        last = [range_check, f"此前最高上涨占比高出末期{_points(peak-rates[-1])}，比较时均以当天实际样本作分母。"]
    else:
        last = [range_check]
    return first, middle, last


def _volume(f, lines):
    cash, daily = lines["daily_cash"], lines["daily_breadth"]
    money = [_cash(f[k]) for k in cash]
    rows = [_counts(f[k]) for k in daily]
    rates = [Fraction(*row) for row in rows]
    (a, n), (b, m) = rows[-2:]
    old, new = money[-2:]
    first = [
        f"从{f[cash[-2]].as_of}到{f[cash[-1]].as_of}，按各日名单计算，成交总额之差占末期总额的{_ratio(new-old, new)}。",
        f"按各自的样本家数折算，每只平均成交额在前期为{_display(old/n)}，末期为{_display(new/m)}。",
        f"用各期的收涨家数除以当日样本家数，按未舍入值比较，前后两期的上涨占比相差{_points(rates[-1]-rates[-2])}。",
    ]
    if n != m:
        first += [f"如果末期每只均额仍与前期相同，仅家数从{n}只换成{m}只，试算总额为{_display(old*m/n)}。",
                  f"实际末期总额与沿用前期均额的试算值相差{_display(new-old*m/n)}，相差金额按未舍入值计算。"]
    elif len(cash) > 2:
        lower = sum(x/size < new/m for x, (_, size) in zip(money[:-1], rows[:-1], strict=True))
        first.append(f"按各日名单计算每只平均成交额，在此前{len(cash)-1}期中，低于末期的有{lower}期，"
                     f"另外{len(cash)-1-lower}期不低于末期。")
    size, both, gain, loss = _pair(f)
    changed = gain+loss
    union = both+changed
    if n != size or m != size:
        middle = [
            f"在共同名单的{size}只中，两期都收涨的有{both}只，两期都未收涨的有{size-union}只。",
            f"共同成员中有{changed}只收涨状态改变，其中仅末期收涨的有{gain}只，仅前期收涨的有{loss}只。",
            f"前期独有的{n-size}只中有{a-both-loss}只收涨，末期独有的{m-size}只中有{b-both-gain}只收涨。",
            f"只看收涨家数，共同成员前期有{both+loss}只、末期有{both+gain}只，算上各日独有成员后分别为{a}只、{b}只。",
        ]
    elif not changed:
        unequal = sum(left[0] != right[0] for left, right in zip(rows, rows[1:]))
        middle = [f"全窗有{len(rows)-1}对相邻观测，按各期自己的名单统计，收涨家数不同的有{unequal}对。",
                  f"窗口最后两期共同名单里，两期都收涨的有{both}只，两期都未收涨的有{size-both}只，两组合计恰为全部{size}只。"]
    else:
        middle = [f"按股票逐只核对，收涨状态两天相同的有{size-changed}只，占共同名单的{_ratio(size-changed, size)}。"]
        if gain and loss:
            middle.append(f"收涨状态改变的有{changed}只，收涨家数的净差绝对值为{abs(gain-loss)}只，两者相差{2*min(gain, loss)}只。")
        elif both:
            middle += [f"两天合计收涨{union+both}次，扣掉重复计入的{both}次，至少有一天收涨的股票共{union}只。",
                       f"在至少有一天收涨的{union}只里，两天都收涨的有{both}只，占{_ratio(both, union)}。"]
        else:
            middle.append(f"共同名单中至少有一天收涨的共{union}只，余下{size-union}只两天都没收涨。")
    excluded = [(i, abs(rates[i]-rates[i-1])) for i in range(1, len(rows)) if money[i] <= money[i-1]]
    if excluded:
        peak = max(x for _, x in excluded)
        peaks = [i for i, x in excluded if x == peak]
        i = peaks[-1]
        span = abs(rates[-1]-rates[-2])
        larger = sum(x > span for _, x in excluded)
        last = [f"在成交总额没有增加的{len(excluded)}对中，上涨占比变动绝对值最大为{_points(peak)}，"
                f"共{len(peaks)}对达到，最近一对是{f[cash[i-1]].as_of}和{f[cash[i]].as_of}。",
                f"只看上述未入选组，有{larger}对的变动幅度大于窗口最后两期"
                f"（{f[cash[-2]].as_of}和{f[cash[-1]].as_of}）的{_points(span)}，按未舍入的上涨占比核对。"]
    else:
        previous = [y-x for x, y in zip(money, money[1:-1])]
        last = [f"按逐日名单计算，窗口内{len(cash)-1}次成交总额增量相加为{_display(new-money[0])}。",
                f"从窗口起点至前期的累计增量为{_display(old-money[0])}，最后两期之间另增{_display(new-old)}。",
                (f"此前{len(previous)}次增量中，有{sum(v > new-old for v in previous)}次高于最后一次增量。"
                 if previous else "只有两个有效观测日，无法把末期增量与更早的单步增量作比较。")]
    return first, middle, last


def _turnover(f, lines):
    size, both, gain, loss = _pair(f)  # _pair requires joint_size == common_count.
    net, rest = _cash(f["common_net"]), _cash(f["rest_one"])
    cut = net-rest
    removed = int(f["removed_one"].value)
    keep = size-removed
    direction = "增加" if cut > 0 else "减少"
    first = [
        f"中间档剔除的{removed}只股票，成交额合计{direction}{_display(cut)}，这是共同样本与保留组净变化之差。",
        f"以剔除前的净变化为基准，扣掉这组后，剩余净额的绝对值是原净额绝对值的{_ratio(rest, net)}。",
    ]
    if max(removed, keep) > 1:
        first.append(f"逐组平均后，剔除组和保留组的每只平均净变化相差{_display(cut/removed-rest/keep)}，"
                     "按未舍入的均额计算。")
    taken = int(f["joint_cut_up"].value)
    kept = both+gain-taken
    narrow, wide = (int(f[k].value) for k in ("removed_half", "removed_two"))
    extra = _cash(f["rest_half"])-_cash(f["rest_two"])
    second = [
        f"窄档预定剔除{f['target_half'].value}只、宽档预定剔除{f['target_two'].value}只，实际剔除家数相差{wide-narrow}只。",
        (f"沿同一排序从窄档换到宽档，新增的{wide-narrow}只平均每只成交额{direction}{_display(extra/(wide-narrow))}。"
         if wide > narrow else f"排序和并列处理相同，三档实际保留的都是同一批{size-wide}只股票。"),
        f"末期中间档剔除的{removed}只中，有{removed-taken}只未收涨，占剔除组的{_ratio(removed-taken, removed)}。",
        f"末期中间档保留的{keep}只中，有{keep-kept}只未收涨，占保留组的{_ratio(keep-kept, keep)}。",
    ]
    history = lines["historical_net"]
    prior = [_cash(f[k]) for k in history[:-1] if f[k].status == "verified"]
    possible = sum(x != 0 for x in prior)
    if possible:
        last = [f"此前共同样本原净额非零的{possible}对里，{sum(x*net > 0 for x in prior)}对的原净额和末对同号。",
                f"此前有原净额读数的{len(prior)}对中，绝对值小于末对的有{sum(abs(x)<abs(net) for x in prior)}对，零值计入。"]
    else:
        last = [f"窗口最后一对之前还有{len(history)-1}对可查，其中原净额有读数的{len(prior)}对全是零值。"
                if prior else f"除窗口最后一对外，另有{len(history)-1}对相邻观测没有共同样本净额读数。",
                f"在窗口的{len(history)}对相邻观测中，原净额非零、能核对剔除后有无跨零的只有最后一对。",
                f"窗口最后两期的共同名单中，{size-gain-loss}只收涨状态不变，仅在一期收涨的有{gain+loss}只。"]
    return first, second, last


def _boards(f, lines):
    _, equal = _board_rows("board_returns", f)
    _, breadth = _board_rows("board_up_shares", f)
    counts = {f[k].scope.removesuffix(_BOARDS["board_up_shares"][1]): _counts(f[k]) for k in lines["board_up_shares"]}
    up, total = map(sum, zip(*counts.values()))
    flat = int(f["joint_flat"].value)
    winners, leaders = ({k for k, row in rows.items() if row.value == "1"} for rows in (equal, breadth))
    hits, size = map(sum, zip(*(counts[k] for k in winners)))
    if size < total:
        first = [f"等权榜首组共{size}只，按股票逐只合并，收涨{hits}只，未收涨{size-hits}只。",
                 f"扣除等权榜首组后，余下板块的{total-size}只中，收涨者合计占{_ratio(up-hits, total-size)}。"]
    else:
        first = [f"等权榜所有板块并列居首，合并样本后，未收涨家数为{total-up}只。"]
    if "joint_size" in f:
        n, _, gain, loss = _counts_of(f, _PAIR)
        if n:
            first.append(f"合并各板块后按股票逐只配对，最近两次观测有{n}只共同成员，其中{gain+loss}只的收涨状态改变。")
    most = max(n for n, _ in counts.values())
    top = {k for k, (n, _) in counts.items() if n == most}
    second = [
        f"收涨家数最多的板块有{len(top)}个，各有{most}只收涨，与最少的板块相差{most-min(n for n, _ in counts.values())}只。",
        f"把收涨家数居首和上涨占比居首的板块逐个核对，两份名单共同包含{len(top&leaders)}个板块。",
        f"合并板块后，未收涨的{total-up}只中，有{flat}只平盘，另有{total-up-flat}只收跌。",
        f"用全部{total}只作分母，合并后未收涨者占{_ratio(total-up, total)}，平盘计在其中。"]
    if flat:
        second.append(f"若排除平盘，余下{total-flat}只，收涨与收跌的家数相差{abs(2*up-total+flat)}只。"
                      if total > flat else "若排除平盘，就没有任何样本可供计算收涨比例。")
    prior = [Fraction(f[k].value) for k in lines["board_spread"][:-1]]
    spread = Fraction(f["spread"].value)
    last = [f"计入全部并列者，等权榜和收涨占比榜至少一榜居首的有{len(winners|leaders)}个板块，其中只在一榜居首的有{len(winners^leaders)}个。",
            f"此前可比的{len(prior)}期里，首尾差小于本期的有{sum(x < spread for x in prior)}期。"
            if prior else "窗口内没有更早且板块集合相同的读数，不能比较首尾差的历史位置。"]
    return first, second, last


def rewrite(evidence: Evidence, findings: tuple[Finding, ...], variants: dict[str, int]) -> tuple[Finding, ...]:
    """Regenerate exactly the selected sentences. Bit zero selects the first sentence of a finding."""
    if (not isinstance(variants, dict) or not variants.keys() <= {"observation", "comparison", "context"}
            or any(type(n) is not int or n < 0 for n in variants.values())):
        raise ValueError("研究句选择无效")
    if not any(variants.values()):
        return findings
    recipe = evidence.topic.recipe
    if findings != build(evidence, planned=True):
        if recipe not in ("breadth_streak", "volume_breadth") or findings != build(evidence, planned=True, revised=True):
            raise ValueError("研究句与本批原文不符")
    f = {row.id: row for row in evidence.facts}
    lines = {line.id: line.fact_ids for line in evidence.series}
    try:
        if recipe in ("ma20_breadth", "indicator_explainer"):
            table = _ma(f, lines, recipe == "indicator_explainer")
        else:
            table = {"breadth_streak": _streak, "volume_breadth": _volume,
                     "turnover_concentration": _turnover, "board_rank": _boards}[recipe](f, lines)
    except (ArithmeticError, KeyError, TypeError) as exc:
        raise ValueError("研究句缺少可核对的数据") from exc
    result = []
    for finding, alternatives in zip(findings, table, strict=True):
        bits = variants.get(finding.role, 0)
        original = re.findall(r"[^。！？；\n]+[。！？；]?", finding.text)
        _require(len(original) == len(alternatives) and bits < 1 << len(original))
        for i, replacement in enumerate(alternatives):
            if bits & 1 << i:
                _require(original[i] != replacement and re.fullmatch(r"[^。！？；\n]+。", replacement))
                original[i] = replacement
        result.append(replace(finding, text="".join(original)))
    return tuple(result)
