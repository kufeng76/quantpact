"""Local, reproducible inferences from a bound batch. Only brief goes to the writer."""
from dataclasses import dataclass
from fractions import Fraction

from .daily_measures import _BOARDS, _board_rows
from .daily_story import story
from .daily_types import Evidence


@dataclass(frozen=True)
class Finding:
    role: str
    text: str
    refs: tuple[str, ...]
    brief: str


def _require(condition):
    if not condition:
        raise ValueError("推论与核验依据不符")


def _units(f, unit, *keys):
    _require(all(f[k].unit == unit for k in keys))


def _counts(row):
    _require(row.unit == "%")
    return int(row.numerator), int(row.denominator)


def _cash(row):
    _require(row.unit == "亿元")
    return Fraction(row.value)


def _display(change, unit="亿元"):
    """Round the absolute difference once, half up. Never print a nonzero as zero."""
    value = abs(change) * 100
    cents = int(value + Fraction(1, 2))
    if value and not cents:
        return "不到0.01" + unit
    return ("约" if value != cents else "") + f"{cents//100}.{cents%100:02}" + unit


def _overlap(a, b, total):
    # Count how many of a fit outside b, then cross-check by inclusion-exclusion.
    low, high = a - min(a, total-b), min(a, b)
    _require(0 <= low <= high <= total and low == max(0, a+b-total))
    return f"恰有{low}只" if low == high else f"有{low}至{high}只"


def _volume(f, lines, *, revised=False):
    cash, daily = lines["daily_cash"], lines["daily_breadth"]
    _units(f, "对", "pairs", "both_up", "breadth_flat", "events")
    _units(f, "只", "common_count")
    old, new = (_cash(f[k]) for k in cash[-2:])
    (u, n), (v, m) = (_counts(f[k]) for k in daily[-2:])
    mean = new/m - old/n
    per = ("多了" + _display(mean) if mean > 0 else "反而少了" + _display(mean) if mean else "与前期相同")
    move = Fraction(v, m) - Fraction(u, n)
    breadth = (("高了" if move > 0 else "低了") + _display(100*move, "个百分点") if move else "不变")
    average = (f"按各日总额除以当天样本家数，平均每只成交额前期为{_display(old/n)}，"
               f"末期为{_display(new/m)}，按未舍入值比较，末期{per}。" if revised else
               f"把两天的成交额分别除以当天样本家数，末期平均每只{per}。")
    first = Finding("observation",
                    f"末期成交总额多了{_display(new-old)}。{average}"
                    f"同期逐日样本的上涨占比{breadth}。",
                    (*cash[-2:], *daily[-2:]),
                    "每只平均成交额" + ("较大" if mean > 0 else "较小" if mean < 0 else "不变")
                    + "，逐日上涨占比" + ("较大" if move > 0 else "较小" if move < 0 else "不变"))

    (a, size), (b, _) = (_counts(f[k]) for k in lines["common_breadth"])
    delta = b-a
    if delta:
        change = "由未收涨转为收涨" if delta > 0 else "由收涨转为未收涨"
        text = f"共同名单的收涨家数净{'多' if delta > 0 else '少'}{abs(delta)}只，至少{abs(delta)}只{change}。"
        brief = "共同名单中必有成员" + change
    elif 0 < a < size:
        text = "共同名单里的收涨家数相等。若有成员改为收涨，必有同样多的成员不再收涨。"
        brief = "收涨家数相同，收涨成员可能有更替"
    else:
        text = "共同名单里的成员两天都收涨。" if a else "共同名单里的成员两天均未收涨。"
        brief = "共同名单中的收涨状态没有变化"
    basis = (f"两天合计收涨{a+b}次，共同名单只有{size}只，" if a+b > size else
             f"两天合计收涨{a+b}次，不超过名单里的{size}只，")
    middle = Finding("comparison", text + basis + f"两天都收涨的{_overlap(a, b, size)}。",
                     ("common_count", *lines["common_breadth"]), brief)

    # Count the prefix directly and also subtract the last pair from the verified totals.
    values = [_cash(f[k]) for k in cash]
    rates = [Fraction(*_counts(f[k])) for k in daily]
    prior = [rates[i] - rates[i-1] for i in range(1, len(values)-1) if values[i] > values[i-1]]
    smaller = sum(change < 0 for change in prior)
    _require(len(prior)+1 == sum(int(f[k].value) for k in ("both_up", "breadth_flat", "events"))
             and smaller + (rates[-1] < rates[-2]) == int(f["events"].value))
    if prior:
        history = f"去掉最近这对，此前有{len(prior)}对成交额也变大，其中上涨面收窄的有{smaller}对。"
        brief = "此前也有成交额较大而上涨面较小的配对" if smaller else "此前成交额较大的配对中没有上涨面变小的情况"
    elif len(rates) == 2:
        latest = "收窄" if move < 0 else "扩大" if move > 0 else "不变"
        history = f"此前没有其他配对可用来核对，不能据这次上涨面{latest}判断别的日期。"
        brief = "此前没有其他配对"
    else:
        wider = sum(a < b for a, b in zip(rates, rates[1:-1]))
        smaller = sum(a > b for a, b in zip(rates, rates[1:-1]))
        counts = [("扩大", wider), ("收窄", smaller), ("不变", len(rates)-2-wider-smaller)]
        history = "在没入选的配对里，上涨面" + "，".join(f"{label}{n}对" for label, n in counts if n) + "。"
        brief = "此前没有符合金额条件的配对，未入选的配对中上涨面" + "、".join(
            "有" + label for label, n in (("变大", wider), ("变小", smaller), ("不变", counts[-1][1])) if n)
    pairs = int(f["pairs"].value)
    _require(pairs == len(rates)-1)
    share = _display(Fraction(100*(1+len(prior)), pairs), "%")
    last = Finding("context", f"按逐日成交额筛选，入选配对占全部相邻配对的{share}。{history}",
                   (*cash, *daily, "pairs", "both_up", "breadth_flat", "events"), brief)
    return first, middle, last


def _streak(f, lines, hits, *, revised=False, planned=False):
    _units(f, "次", "events", "observed", "falls", "gaps")
    _units(f, "期", "streak")
    up, n = _counts(f["up_share"])
    threshold = n//2 + 1
    passed = up >= threshold
    shift = (f"至少{up-threshold+1}只由收涨改为未收涨，才会中断这段记录" if passed else
             f"至少{threshold-up}只由未收涨改为收涨，才够得上这条线")
    trial = f"假定名单不变，其余股票的收涨状态也不变，{shift}。"
    if planned:
        state = "不再达标" if passed else "达标"
        delta = up-threshold+1 if passed else threshold-up
        resulting = threshold-1 if passed else threshold
        change = "减少" if passed else "增加"
        trial = ("固定此前各期记录和末期名单，只改末期的收涨状态，"
                 f"要让末期{state}，收涨家数至少得{change}{delta}只，此时收涨的有{resulting}只。")
    if revised:
        # Hold every preceding observation and the last denominator fixed.
        # Show both sides of the boundary, including odd-sized universes.
        step = -1 if passed else 1
        distance = up - threshold + 1 if passed else threshold - up
        near, far = up + step*(distance-1), up + step*distance
        _require(0 <= near <= n and 0 <= far <= n and (2*near > n) == passed and (2*far > n) != passed)
        direction = "由收涨改为未收涨" if passed else "由未收涨改为收涨"
        same, changed = ("仍达标", "不再达标") if passed else ("仍未达标", "刚好达标")
        first_step = f"改动{distance-1}只时" if distance > 1 else "改动前"
        trial = (f"固定各期名单，仅改末期，让部分股票{direction}，其余记录不变，"
                 f"{first_step}收涨{near}只{same}，改动{distance}只时收涨{far}只{changed}。")
    first = Finding("observation", f"末期的{n}只中，收涨至少要有{threshold}只才算严格过半。" + trial,
                    ("up_share",), "末期收涨家数" + ("高于中点" if passed else "没有超过中点"))

    halves = ("first_half_share", "last_half_share")
    (a, x), (b, y) = (_counts(f[k]) for k in halves)
    length = int(f["streak"].value)
    total, observed, falls = (int(f[k].value) for k in ("events", "observed", "falls"))
    outside = total-length
    _require(total == a+b and outside >= 0 and x+y == len(lines["daily_breadth"]))
    tail = ("这些达标期全在末期之前，末期并没有接续下来。" if total and not length else
            f"扣去末尾连续的{length}期，另有{outside}期也曾达标。" if outside else
            "这些达标期全部连在窗口末尾。" if total else "各期都没有越过中点，末尾也就没有连续记录。")
    rate = _display(Fraction(100*total, x+y), "%")
    middle = Finding("comparison", f"把两段达标期数相加，{x+y}期里有{total}期达标，占{rate}。{tail}",
                     (*halves, "streak", "events", "gaps"),
                     "有达标期在末尾记录之外" if outside else "达标期全部集中在末尾" if total else "窗口内没有达标期")

    skipped = total - int(passed) - observed
    continued, down = observed-len(hits), falls-len(hits)
    _require(0 <= down <= continued and skipped >= 0)
    if observed:
        if hits:
            text = f"从可核对后续的{observed}次达标中扣掉{len(hits)}次中断，下一期仍过半的有{continued}次。"
            text += (f"可核对的达标配对中占比回落共{falls}次，减去中断次数，回落但仍过半的有{down}次。" if down else
                     "可核对的达标配对中，唯一一次占比回落正是这次中断。" if falls == 1 else
                     f"达标后占比回落的{falls}次，恰好都对应中断的记录。")
        elif down:
            text = (f"有后续可核对的{observed}次达标里，下一期占比回落但仍过半的有{down}次。"
                    "接续记录只要求仍在中点以上，不要求超过前一期。")
        else:
            text = (f"在{observed}次可核对的接续中，下一期占比都不低于达标日。"
                    "这些配对中没有占比回落的例子，无法检验回落后能否守住过半的记录。")
        brief = "有占比变小仍达标的后项" if down else "占比变小的后项均未达标" if falls else "可核对的后项占比均未变小"
    elif total:
        reason = (f"有{skipped}次达标后跨过已知空日，另有1次落在窗口末期" if skipped and passed else
                  f"全部{skipped}次达标后都跨过已知空日" if skipped else "仅在末期达标，窗口里没有它的下一期")
        text = reason + "。能验证是否接续的只有0次，不能据此给出接续比例。"
        brief = "达标后都没有可核对的后项"
    else:
        text = (f"窗口内的{x+y}期没有收涨家数严格过半的记录。要算过半后还能维持的比例，"
                "连起算的那一期都找不到，分母为0。")
        brief = "没有达标记录，接续比例无从计算"
    refs = (*lines["daily_breadth"], *halves, "events", "observed", "falls", "gaps", "counterexamples")
    last = Finding("context", text, refs, brief)
    return first, middle, last


def _ma(f, explainer):
    up, n = _counts(f["up_share"])
    _units(f, "只", "ma_above", "ma_not_above", "ma_eligible", "ma_missing", "stock_count")
    above, eligible = _counts(f["ma_share"])
    missing = int(f["ma_missing"].value)
    _require(n == eligible + missing and int(f["ma_above"].value) == above)

    def margin(count, size):
        gap = count - (size//2+1)
        return f"多出{gap}只" if gap > 0 else f"还差{-gap}只" if gap < 0 else "刚好够"

    rates = Finding("context" if explainer else "observation",
                    f"严格过半的门槛要按各自的分母算。合格组至少要有{eligible//2+1}只站上均线，实际{margin(above, eligible)}。"
                    f"当天全部样本至少要有{n//2+1}只收涨，实际{margin(up, n)}。",
                    ("ma_share", "up_share"), "站上与收涨的越线判断" +
                    ("相同" if (above*2 > eligible) == (up*2 > n) else "不同"))

    if not up:
        text = f"当天无人收涨。即使{eligible}只股票有完整的收盘记录，把收涨名单和合格名单对在一起，重合的也恰有0只。"
        brief = "收涨组为空，合格组与收涨组没有重合"
    elif not missing:
        text = (f"当天的{n}只都有完整的收盘记录，收涨且合格的恰有{up}只。"
                "只在合格组里算收涨占比，分子和分母都跟全组相同。")
        brief = "当日全员合格，收涨名单全部在合格组内"
    else:
        lower = (f"当日{up}只收涨股中，最多{missing}只缺少历史记录。" if up > missing else
                 f"历史不足的{missing}只足以容纳当天全部{up}只收涨股。")
        upper = ("合格组容得下全部收涨股" if up <= eligible else f"合格股又只有{eligible}只")
        text = lower + upper + f"，所以收涨且合格的{_overlap(up, eligible, n)}。"
        brief = ("收涨与合格的重合下限为正" if up > missing else "收涨与合格可能没有重合") + (
            "，上限是合格家数" if up > eligible else "，上限是收涨家数")
    coverage = Finding("observation" if explainer else "comparison", text,
                       ("ma_eligible", "stock_count", "ma_missing", "up_share"), brief)

    if up > above:
        diff = up-above
        text = (f"{up}只收涨股中最多{above}只站上均线，至少{diff}只不在已站上名单里。" if above else
                f"当天无人站上均线，{up}只收涨股都在已站上名单之外。")
        if not missing:
            text += "当天每只股票都有完整历史，这部分收涨股的收盘价都没有超过均线。"
        elif diff > missing:
            text += f"再扣掉最多{missing}只历史不足者，至少{diff-missing}只收涨股合格却未站上。"
        else:
            text += f"历史不足的{missing}只足以容纳这{diff}只，不能断定有收涨股合格却未站上。"
        brief = "必有收涨者合格却未站上" if diff > missing else "不能确定收涨者中有合格却未站上的成员"
    elif up < above:
        text = (f"当天只有{up}只收涨，就算都站上了均线，{above}只站上者里也至少有{above-up}只没收涨。" if up else
                f"当天无人收涨，站上均线的{above}只也都没有收涨。")
        text += "这些成员的收盘价高于均线，却没有超过前收盘价。"
        brief = "必有站上者没有收涨"
    elif explainer and 0 < up < eligible:
        text = (f"收涨和站上均线的各有{up}只。若两份名单完全相同，收涨股就得全部合格，"
                f"另有{eligible-up}只合格股既没收涨也没站上。家数相等还不能证实这点。")
        brief = "家数相同，名单可能有别"
    else:
        text = (f"收涨和站上均线的都是{up}只。放在当天{n}只的范围里，同时收涨又站上的{_overlap(up, above, n)}。"
                + ("只凭家数不能认定两份名单相同。" if 0 < up < n else "两份名单在这一天完全相同。"))
        brief = "家数相同，名单可能有别" if 0 < up < n else "收涨名单与站上名单相同"
    groups = Finding("comparison" if explainer else "context", text,
                     ("ma_above", "ma_not_above", "ma_missing", "ma_eligible", "stock_count", "up_share"), brief)
    return (coverage, groups, rates) if explainer else (rates, coverage, groups)


def _turnover(f, lines, hits, planned=False):
    _units(f, "只", "common_count", "target_half", "target_one", "target_two", "removed_half", "removed_one", "removed_two")
    net, rest = _cash(f["common_net"]), _cash(f["rest_one"])
    taken = net-rest
    _require(taken*net > 0)
    direction = "增加" if taken > 0 else "减少"
    if net*rest < 0:
        outcome, brief = f"比抵消原净额所需的金额还多{_display(rest)}", "剔除的差额足以抵掉原净额且有余"
    elif rest:
        outcome, brief = f"离抵消原净额还差{_display(rest)}", "剔除的差额不足以抵掉原净额"
    else:
        outcome, brief = "恰好抵消原净额，余下成员的成交额合计前后相等", "剔除的差额恰好抵掉原净额"
    first = Finding("observation", f"用原净额减去中间档剩余净额，剔除的{f['removed_one'].value}只股票成交额合计"
                    f"{direction}{_display(taken)}。这笔差额的绝对值{outcome}。",
                    ("common_net", "rest_one", "removed_one"), brief)

    narrow, wide = int(f["removed_half"].value), int(f["removed_two"].value)
    extra = _cash(f["rest_half"])-_cash(f["rest_two"])
    _require((wide == narrow and not extra) or (wide > narrow and extra*net > 0))
    if wide > narrow:
        text = (f"从窄档换到宽档，多剔除{wide-narrow}只。用窄档剩余净额减去宽档剩余净额，"
                f"多剔除的这批股票成交额合计{direction}{_display(extra)}。")
        brief = "宽档多剔除了同向成员，剩余净额有别"
    else:
        reason = ("宽档同向成员不足" if wide < int(f["target_two"].value) else
                  "窄档取齐了边界上的并列成员" if narrow > int(f["target_half"].value) else
                  "按共同家数向上取整后，各档名额相同")
        text = f"{reason}。沿同一排序，窄档和宽档都剔除了前{wide}只，中间档也只能是这批，换档没有多扣成交额差。"
        brief = "各档剔除的成员相同"
    middle = Finding("comparison", text, ("common_count", "common_net", "target_half", "target_one", "target_two",
                                          "removed_half", "removed_one", "removed_two", "rest_half", "rest_two"), brief)

    history = lines["historical_net"]
    prior = [f[k] for k in history[:-1]]
    known = [_cash(row) for row in prior if row.status == "verified"]
    missing, zero = len(prior)-len(known), known.count(0)
    possible = len(known)-zero
    earlier = len(hits)-int(net*rest < 0)
    _require(0 <= earlier <= possible)
    pair = "窗口最后两期组成的配对" if planned else "最近这对"
    if possible:
        text = f"去掉{pair}，此前有{possible}对原净额不为零，其中按中间档剔除后跨零的有{earlier}对。"
    elif prior:
        excluded = [phrase for count, phrase in (
            (missing, f"{missing}对无交集"), (zero, f"{zero}对原净额为零")) if count]
        text = ("此前" + "，".join(excluded)
                + f"。没有原来的正负方向作比较，检验中间档剔除后是否跨零只能看{pair}。")
    else:
        text = f"整个窗口只有1对相邻观测。扣掉{pair}，没有更早的共同样本净额可以拿来检验中间档剔除后是否跨零。"
    brief = "此前有跨零记录" if earlier else "此前没有跨零记录" if possible else "此前没有非零原净额可核对"
    last = Finding("context", text, (*history, "rest_one", "counterexamples"), brief)
    return first, middle, last


def _boards(f, lines, hits):
    _, ranks = _board_rows("board_returns", f)
    _, shares = _board_rows("board_up_shares", f)
    _units(f, "名", *(row.id for row in (*ranks.values(), *shares.values())))
    _units(f, "%", *lines["board_returns"])
    _units(f, "个百分点", *lines["board_spread"])
    leaders = {name for name in ranks if int(ranks[name].value) == 1}
    breadth = {name for name in shares if int(shares[name].value) == 1}
    ids = lines["board_up_shares"]
    counts = {f[k].scope.removesuffix(_BOARDS["board_up_shares"][1]): _counts(f[k]) for k in ids}
    top = max(u for u, n in counts.values())
    raw = {name for name, (u, _) in counts.items() if u == top}
    best = max(Fraction(*pair) for pair in counts.values())
    _require(breadth == {name for name, pair in counts.items() if Fraction(*pair) == best})
    size = sum(counts[name][1] for name in leaders)
    rising = sum(counts[name][0] for name in leaders)
    names = "、".join(sorted(leaders))
    detail = (f"扣去{rising}只收涨股，还有{size-rising}只未收涨。平盘也按未收涨计。" if 0 < rising < size else
              "这只股票独自决定板块均值，它收涨就意味着本板全部收涨。" if size == rising == 1 else
              "这些股票全部收涨。只看收涨家数，分不出它们各自的涨幅对均值贡献了多少。" if rising == size else
              "其中全部未收涨。只要其他板块的平均涨跌幅不比它高，仍然可以排在等权榜首。")
    first = Finding("observation", f"按板块名核对收涨家数，等权榜首的{names}共{size}只。{detail}",
                    (*lines["board_returns"], *(r.id for r in ranks.values()), *ids),
                    "等权榜首中有未收涨者" if size > rising else "等权榜首中全员收涨")
    shared = len(raw & breadth)
    count_rank = "并列首位" if len(raw) > 1 else "独居首位"
    relation = "完全相同" if raw == breadth else "部分重合" if shared else "没有重合"
    if top:
        text = (f"只排收涨家数，{'、'.join(sorted(raw))}以{top}只{count_rank}。"
                f"各板块的收涨家数除以本板样本家数后，居首的有{len(breadth)}个板块，首位名单{relation}。")
    else:
        text = (f"这{len(raw)}个板块都无人收涨。"
                "无论各板块样本有多少，按收涨家数或收涨占比排名都是全部并列。")
    middle = Finding("comparison", text, (*ids, *(r.id for r in shares.values())), "收涨家数和占比首位" + relation)
    periods = len(lines["board_spread"])-1
    earlier = len(hits)-int(leaders != breadth)
    _require(0 <= earlier <= periods)
    overlap = len(leaders & breadth)
    tail = (f"此前板块集合相同的{periods}期中，有{earlier}期两榜首位名单不同。" if earlier else
            f"此前板块集合相同的{periods}期，两榜首位名单每期都吻合。" if periods else
            "此前没有板块集合相同的观测，不能核对两榜首位是否也有这样的关系。")
    intersection = f"共同居首的有{overlap}个" if overlap else "没有板块同时居首"
    last = Finding("context", f"计入并列者，等权榜有{len(leaders)}个板块居首，收涨占比榜有{len(breadth)}个，"
                   f"{intersection}。{tail}",
                   (*(r.id for r in ranks.values()), *(r.id for r in shares.values()), *lines["board_spread"],
                    "counterexamples"), "等权与收涨占比的首位名单" +
                   ("相同" if leaders == breadth else "部分重合" if overlap else "没有重合"))
    return first, middle, last


def build(evidence: Evidence, *, revised=False, planned=False) -> tuple[Finding, Finding, Finding]:
    """Recheck all series and counterexample dates before deriving any local text."""
    story(evidence)
    _require(not revised or evidence.topic.recipe in ("volume_breadth", "breadth_streak"))
    facts = {row.id: row for row in evidence.facts}
    lines = {line.id: line.fact_ids for line in evidence.series}
    cases = next(c.detail for c in evidence.checks if c.id == "counterexamples")
    dates = cases.partition("的日期为")[2].removesuffix("。")
    hits = [] if dates == "未发现" else dates.split("、")
    match evidence.topic.recipe:
        case "volume_breadth":
            return _volume(facts, lines, revised=revised)
        case "breadth_streak":
            return _streak(facts, lines, hits, revised=revised, planned=planned)
        case "turnover_concentration":
            return _turnover(facts, lines, hits, planned)
        case "ma20_breadth" | "indicator_explainer":
            return _ma(facts, evidence.topic.recipe == "indicator_explainer")
        case "board_rank":
            return _boards(facts, lines, hits)
    raise ValueError("无对应研究结论")
