"""Local arguments for a bound issue. Only the qualitative strings are writer cues."""
from collections import Counter
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from statistics import median

from .daily_evidence import _facts, _series
from .daily_measures import _BOARDS, _board_rows, _number, dated
from .daily_topics import SPECS
from .daily_types import Evidence


@dataclass(frozen=True)
class Argument:
    role: str
    fact_ids: tuple[str, ...]
    relation: str
    boundary: str
    tasks: tuple[str, str, str]
    check_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Story:
    question: str
    angle: str
    sections: tuple[Argument, Argument, Argument]


def _require(condition):
    if not condition:
        raise ValueError("论证依据不完整或口径冲突")


def _delta(change):
    return "较大" if change > 0 else "较小" if change < 0 else "不变"


def _level(rate):
    return "严格越线" if rate*2 > 1 else "压线" if rate*2 == 1 else "未到中点"


def _rate(f):
    return Fraction(int(f.numerator), int(f.denominator))


def _daily(f, lines):
    rows = [f[key] for key in lines["daily_breadth"]]
    dates = [r.as_of for r in rows]
    end = f["up_share"].as_of
    _require(len(rows) >= 2 and dates == sorted(set(dates)) and dates[-1] == end)
    _require(all(r.id == dated("up_share", r.as_of, end) and r.status == "verified" for r in rows))
    return rows


def _cases(detail, start, end, criterion, allowed):
    # Book.cases records the *trigger* for streaks and the pair end for turnover.
    prefix = f"{start} 至 {end}，{criterion}的日期为"
    _require(detail.startswith(prefix) and detail.endswith("。"))
    result = detail[len(prefix):-1]
    hits = [] if result == "未发现" else result.split("、")
    _require(hits == sorted(set(hits)) and set(hits) <= set(allowed))
    return hits


def _volume_history(f, rows, cash, checks):
    """Check the daily filter separately from the unrestricted common-pair contrast."""
    dates = [r.as_of for r in rows]
    totals = ("pairs", "both_up", "breadth_flat", "events", "comparable", "opposite", "common_events")
    refs = [*totals, *cash, *(r.id for r in rows)]
    events, opposite, common_events = [], [], []
    wider = flat = comparable = 0
    for i, (old, new) in enumerate(zip(rows, rows[1:])):
        left, right = (Fraction(f[k].value) for k in cash[i:i+2])
        daily = _rate(new)-_rate(old)
        if right > left:
            wider += daily > 0
            flat += not daily
            if daily < 0:
                events.append(new.as_of)

        members = [dated(k, new.as_of, dates[-1]) for k in ("common_count", "exited", "entered")]
        refs.extend(members)
        n, out, entered = (int(f[k].value) for k in members)
        _require(all(f[k].comparison == old.as_of for k in members)
                 and int(old.denominator) == n+out and int(new.denominator) == n+entered)
        group = [dated(k, new.as_of, dates[-1]) for k in
                 ("common_prior_share", "common_up_share", "common_prior_cash", "common_cash")]
        if not n:
            _require(new.as_of != dates[-1] and not set(group).intersection(f))
            continue
        comparable += 1
        refs.extend(group)
        before, after, start, end = (f[k] for k in group)
        prior, current = Fraction(start.value), Fraction(end.value)
        _require(before.denominator == after.denominator == str(n)
                 and before.as_of == start.as_of == after.comparison == end.comparison == old.as_of
                 and 0 <= int(old.numerator)-int(before.numerator) <= out
                 and 0 <= int(new.numerator)-int(after.numerator) <= entered
                 and left >= prior >= 0 and right >= current >= 0
                 and (out or left == prior) and (entered or right == current))
        common = _rate(after)-_rate(before)
        if common*daily < 0:
            opposite.append(new.as_of)
        if current > prior and common < 0:
            common_events.append(new.as_of)

    counts = (len(rows)-1, wider, flat, len(events), comparable, len(opposite), len(common_events))
    _require(all(int(f[k].value) == count and f[k].comparison == dates[0]
                 for k, count in zip(totals, counts, strict=True)))
    _require(events == _cases(checks["counterexamples"], dates[0], dates[-1], "逐日放量但上涨面收窄", dates[1:]))
    _require(checks["contrast"] == "逐日与共同样本上涨面方向相反的日期为" + ("、".join(opposite) or "未发现")
             + "。共同样本放量且上涨面收窄的日期为" + ("、".join(common_events) or "未发现") + "。")
    earlier = any(d != dates[-1] for d in events)
    selected = wider + flat + len(events)
    return Argument("context", tuple(refs),
                    ("逐日金额达标者中有收涨范围变小的配对" if events else "逐日金额达标者中无收涨范围变小的配对")
                    + ("，有配对未入选" if selected < len(rows)-1 else "，相邻配对全入选")
                    + ("，另有名单切换后高低对调的配对" if opposite else "，没有高低对调的配对")
                    + ("，此前也有入选后收涨范围变小的配对" if earlier else
                       "，此前无入选后收涨范围变小的配对" if selected > 1 else "，此前没有入选配对"),
                    "逐日分组要求末期金额严格较大，名单高低对调另查所有有交集的配对，不限金额",
                    ("拿掉末期配对，仍能检验逐日金额条件与上涨面变小是否同时出现吗？",
                     "若改用全部相邻配对作分母，所算频率与只看入选配对各回答什么问题？",
                     "逐日与共同占比高低对调的检索，能从逐日入选各组的次数推得吗？"),
                    ("counterexamples", "contrast"))


def _exclusive(total, common):
    """Only same-date subtraction gives the size and the risers in an exclusive group."""
    _require(total.as_of == common.as_of)
    n = int(total.denominator) - int(common.denominator)
    up = int(total.numerator) - int(common.numerator)
    _require(0 <= up <= n)
    return "为空" if not n else "无人收涨" if not up else "全员收涨" if n == up else "部分收涨"


def _volume(f, lines, checks):
    rows = _daily(f, lines)
    old, new = rows[-2:]
    before, after = f["common_prior_share"], f["common_up_share"]
    cash = lines["daily_cash"]
    _require(cash == tuple(dated("turnover", r.as_of, new.as_of) for r in rows))
    _require(lines["common_breadth"] == (before.id, after.id)
             and lines["common_turnover"] == ("common_prior_cash", "common_cash"))
    _require(Fraction(f[cash[-1]].value) > Fraction(f[cash[-2]].value))
    last = _volume_history(f, rows, cash, checks)
    out, entered = (int(f[k].value) for k in ("exited", "entered"))
    prior, current = (Fraction(f[k].value) for k in lines["common_turnover"])
    daily = _rate(new)-_rate(old)
    common = _rate(after)-_rate(before)
    old_cash, new_cash = (Fraction(f[k].value) for k in cash[-2:])
    old_extra, new_extra = old_cash-prior, new_cash-current
    average = new_cash / int(new.denominator) - old_cash / int(old.denominator)
    population = "家数相同但有更替" if out == entered and out else "名单相同" if not (out or entered) else "家数有别"
    first = Argument("observation", (*cash[-2:], old.id, new.id, "entered", "exited"),
                     "末期逐日金额较大，逐日上涨占比" + _delta(daily) + "，" + population
                     + "，逐日收涨家数" + _delta(int(new.numerator)-int(old.numerator))
                     + "，平均每家成交额" + _delta(average),
                     "金额按成交额合计，家数按当日有记录的成员计",
                     ("本期逐日占比已是同分母，收涨家数之差能直接判断范围吗？" if out == entered else
                      "逐日占比换成同分母来比，各期收涨家数分别要乘哪期的样本家数？",
                      "前后平均每家的成交额是否有别，样本家数起什么作用？" if out == entered else
                      "本期逐日总额有别，换算成平均每家成交额后，原来的大小关系还保留吗？",
                      "能从末期总额和收涨家数分出收涨组的成交额吗？"
                      if 0 < int(new.numerator) < int(new.denominator) else
                      "相邻两端只有相同的唯一成员，能从前后成交额差看出这名成员是否收涨吗？"
                      if not (out or entered) and int(new.denominator) == 1 else
                      "末期全体收涨状态相同，能据此辨认前后成交额差来自哪些成员吗？"))
    second = Argument("comparison",
                      (*cash[-2:], old.id, new.id, before.id, after.id, "common_count", "exited", "entered",
                       "common_prior_cash", "common_cash"),
                      "末期共同金额" + _delta(current-prior) + "，共同上涨占比" + _delta(common)
                      + "，前期扣除独有成员后占比" + _delta(_rate(before)-_rate(old))
                      + "，末期加回独有成员后占比" + _delta(_rate(new)-_rate(after))
                      + "，前后独有组成交额" + ("相等" if old_extra == new_extra else "有别")
                      + "，前期独有组" + _exclusive(old, before) + "，末期独有组" + _exclusive(new, after),
                      "前期无人收涨时只删未收涨者且仍非空，末期共同名单全员收涨时只添收涨者，占比均不变",
                      ("逐日成交额差与共同成交额差之间，前期独有组和末期独有组各算在哪边？" if out or entered else
                       "本次独有组都为空，逐日成交额差与共同成交额差能互相独立印证吗？",
                       "前期从逐日扣去独有组，末期从共同加回独有组，各自的上涨占比是否受影响？" if out and entered else
                       "只在末期有独有成员，前期占比不动时，末期加回成员改变了什么？" if entered else
                       "只在前期有独有成员，末期占比不动时，前期扣掉成员改变了什么？" if out else
                       "若前期和末期收涨家数之和超过共同家数，能推断有成员连续收涨吗？",
                       "共同收涨家数的净差，怎样由改为收涨和不再收涨的家数相抵得到？"))
    angle = ("换名单后为何高低对调？" if daily*common < 0 else
             "逐日金额达标，固定名单还达标吗？" if current <= prior else
             "逐日占比相等，换成共同名单还相等吗？" if not daily and common else
             "逐日占比有别，换成共同名单还不同吗？" if daily and not common else
             "上涨面判断对名单有多敏感？" if out or entered else
             "金额有别，收涨家数为何能不变？" if not daily else "名单固定，金额能代替家数吗？")
    return Story("成交额更大，收涨范围也更广吗？", angle, (first, second, last))


def _ma(f, lines, explainer, detail):
    daily = _daily(f, lines)
    counts = ("stock_count", "ma_eligible", "ma_missing", "up_share")
    total, eligible, missing = (int(f[k].value) for k in counts[:3])
    rising = int(f["up_share"].numerator)
    _require(eligible > 0 and (missing or not explainer) and len(daily) == 20)
    _require(all(f[k].comparison == daily[0].as_of for k in
                 ("stock_count", "ma_eligible", "ma_missing", "ma_share", "ma_above", "ma_not_above", "coverage")))
    # The possible intersection concerns eligibility, never the subset above the average.
    low, high = max(0, rising-missing), min(rising, eligible)
    overlap = ("当日无人收涨" if not rising else
               "必有重合" if low else "收涨者可能全在合格组外")
    if rising:
        overlap += "，收涨者能全部合格" if high == rising else "，有收涨者缺历史"
    overlap += "，重合家数确定" if low == high else "，重合家数有多种可能"
    coverage = Argument("observation" if explainer else "comparison",
                        (*counts, "coverage", daily[0].id),
                        "合格率" + _level(_rate(f["coverage"])) + ("，有缺历史者" if eligible < total else "，全员合格")
                        + "，" + overlap,
                        "固定窗口含当日，缺记录不能拿更早日期补齐，重合指合格且收涨，汇总不能点名",
                        ("向窗口外补找缺失收盘，会破坏哪项跨成员的可比条件？" if missing else
                         "当日成员历史齐全，是否足以证明起点成员都留到了当日，还要看什么家数？",
                         "本期缺历史组的容量能否容纳全部收涨者，怎样判断重合下限？" if missing and rising else
                         "收涨组为空时，合格率对重合家数还有影响吗？" if not rising else
                         "本期全员合格，收涨与合格的重合家数为何能锁定？",
                         "收涨与合格中哪组限制重合上限，本期上下限之间还有余地吗？" if missing and rising else
                         "全体未收涨者中的合格比例，和当日合格率能否用同一批记录核对？" if not rising else
                         "限定在合格组里询问收涨比例，和在收涨组里询问合格比例有何不同？"))
    above, up = _rate(f["ma_share"]), _rate(f["up_share"])
    history = lines.get("ma_history", ("ma_share",))
    dates = [f[k].as_of for k in history]
    _require(history[-1] == "ma_share" and dates == sorted(set(dates)))
    hits = _cases(detail, dates[0], dates[-1], "均线站上与当日上涨是否过半的答案不同",
                  [f[k].as_of for k in history if f[k].status == "verified"])
    # Index the same date-matched rates used to verify every historical hit.
    pairs = [(k, dated("up_share", f[k].as_of, dates[-1])) for k in history if f[k].status == "verified"]
    expected = [f[k].as_of for k, daily_key in pairs if (_rate(f[k])*2 > 1) != (_rate(f[daily_key])*2 > 1)]
    _require(hits == expected)
    distance = abs(above-Fraction(1, 2)) - abs(up-Fraction(1, 2))
    rates = Argument("context" if explainer else "observation", tuple(k for pair in pairs for k in pair),
                     "站上占比" + _level(above) + "，收涨占比" + _level(up)
                     + ("，本期命中越线分歧" if dates[-1] in hits else "，本期越线判断相同")
                     + "，站上占比离中点的距离" + ("较远" if distance > 0 else "较近" if distance else "与收涨占比相同"),
                     "收涨比前收盘，站上比含当日的未复权均线，严格超过才算",
                     ("比较各自离中点的距离，组内家数差的绝对值为何还要按组的规模折算？",
                      "若收盘与前收盘相同且历史合格，窗口内此前收盘的平均值怎样影响平盘者能否站上？",
                      "本期越线结论不同，能凭当天的分歧认定整个窗口都能区分两项指标吗？"
                      if dates[-1] in hits else
                      "本期越线判断吻合，怎样用同日可算的历史记录检验这种吻合能否逐日保持？" if len(pairs) > 1 else
                      "当日之外没有可对照的日期，这次越线判断吻合能代表此前的观测吗？"),
                     ("counterexamples",))
    size = "少于" if rising < eligible else "多于" if rising > eligible else "等于"
    count = int(f["ma_above"].value)
    amount = "少于" if count < rising else "多于" if count > rising else "等于"
    # The eligible share and the whole-sample share can agree even with missing
    # histories when nobody is above. A completely empty remainder has no rate.
    remaining = total - count
    remainder = ("余下样本的缺历史占比" + _delta(Fraction(missing, remaining) - Fraction(missing, total))
                 if remaining else "余下样本为空，不算占比")
    whole = "相同" if Fraction(count, total) == above else "有别"
    groups = Argument("comparison" if explainer else "context",
                      ("ma_above", "ma_not_above", "ma_missing", "ma_eligible", "stock_count", "up_share",
                       "ma_share", "coverage"),
                      "收涨家数" + size + "合格家数，" + ("合格组有未站上者" if above < 1 else "合格组全站上")
                      + ("，另有历史不足者" if missing else "，没有历史不足者")
                      + "，站上家数" + amount + "收涨家数"
                      + ("，有成员站上" if count else "，无人站上")
                      + "，" + remainder + "，全体站上占比与合格组" + whole,
                      "未站上包括等于和低于均线，缺历史者无法判定",
                      ("从当日全体中扣去已站上者，缺历史者在余下样本中的占比是否改变？" if missing else
                       "本期无人缺历史，站上之外的家数能否用当日总家数直接核对？",
                       "无人站上且有缺历史者，能把缺历史者的收涨状态用来判定是否站上吗？" if not count and missing else
                       "按收涨状态拆开已站上者，当日无人收涨时还有共同成员可抵掉吗？" if count and not rising else
                       "按收涨状态拆开已站上者，站上家数减收涨家数时哪类成员会被抵掉？" if count else
                       "无人站上时，收涨状态与站上状态不同的家数为何能用家数差的绝对值核对？",
                       "合格率乘合格组站上占比后，得到的全体占比与原占比在本期是否有别？"))
    if explainer:
        angle = ("没有收涨者，仍能站上均线吗？" if not rising else
                 "家数相等能认作同批成员吗？" if rising == eligible else
                 "为何有收涨者无法比较均线？" if rising > eligible else "缺历史组容得下全部收涨者吗？")
        question = "收涨者都有资格比较均线吗？" if rising else "无人收涨时，历史资格还能判断什么？"
        return Story(question, angle, (coverage, groups, rates))
    angle = ("中点重合，站上和收涨家数也相同吗？" if above == up == Fraction(1, 2) else
             "恰好压线算达标吗？" if above*2 == 1 or up*2 == 1 else
             "站上者占多数，收涨者也占多数吗？" if above*2 > 1 > up*2 else
             "收涨者占多数，站上者也占多数吗？" if up*2 > 1 > above*2 else
             "全员合格，收涨与站上就等价吗？" if not missing else "越线判断相同，能证明名单相同吗？")
    return Story("收涨与站上均线能互相替代吗？", angle, (rates, coverage, groups))


def _check_followup(dates, shares, flags, length, gaps, hits, observed, censored):
    """Bound feasible follow-ups without guessing which intervals contain known empty days."""
    lower, upper = Counter(), Counter()
    other_gaps = 0
    tail = len(dates)-length
    days = list(map(date.fromisoformat, dates))
    for i, (a, b) in enumerate(zip(days, days[1:])):
        can_skip = (b-a).days > 1
        if not flags[i]:
            other_gaps += can_skip
            continue
        # A failure not recorded as a counterexample, or a break just
        # before the final run of successes, requires a known empty day.
        missed = not flags[i+1] and dates[i] not in hits
        if missed or (length and i+1 == tail):
            _require(can_skip)
            continue
        direction = _delta(shares[i+1]-shares[i])
        upper[direction] += 1
        if not can_skip or i >= tail or dates[i] in hits:
            lower[direction] += 1
    _require(0 <= gaps-censored <= other_gaps)
    _require(all(lower[k] <= count <= upper[k] for k, count in observed.items()))


def _streak(f, lines, detail):
    rows = _daily(f, lines)
    dates = [r.as_of for r in rows]
    shares = [_rate(r) for r in rows]
    flags = [s*2 > 1 for s in shares]
    length, gaps = int(f["streak"].value), int(f["gaps"].value)
    _require(len(rows) >= 3 and length <= len(rows) and bool(length) == flags[-1])
    _require(f["streak"].comparison == (dates[-length] if length else None))
    _require(not length or (all(flags[-length:]) and
                            (length == len(rows) or gaps or not flags[-length-1])))
    span = ("末尾无连续记录" if not length else "仅末期" if length == 1 else
            "从窗口起点延续" if length == len(rows) else "起点是紧邻前项" if length == 2 else "起点早于紧邻前项")
    ids = lines["daily_breadth"]
    first = Argument("observation", (*ids, "streak", "gaps"),
                     "末期" + _level(shares[-1]) + "，" + span + ("，窗口有已知空日" if gaps else "，无已知空日"),
                     "末尾向前数，压线与已知空日均截断，窗口外不延长"
                     + ("，已知空日只给汇总次数，不猜具体位置" if gaps else ""),
                     ("末期收涨和其余家数谁多，平盘误删可能把压线判成什么？" if shares[-1]*2 == 1 else
                      "不靠图上点距，末期达标时若有收涨者改作平盘，家数优势如何同时受两组变化影响？"
                      if flags[-1] else "末期收涨家数偏少，若有平盘者改为收涨，家数差如何同时受两组变化影响？",
                      "追到窗口开头仍达标，为何只能说到这里？" if length == len(rows) else
                      "从末尾倒查所得长度与窗口内最长记录有什么区别？",
                      "有已知空日的日期间隔按段计次，能把这个次数当作缺失的天数吗？" if gaps else
                      "无已知空日时，能仅凭日期间隔判定接续被打断吗？"))
    mid = len(rows)//2
    half_ids = ("first_half_share", "last_half_share")
    for key, segment in zip(half_ids, (rows[:mid], rows[mid:])):
        h = f[key]
        _require((h.comparison, h.as_of) == (segment[0].as_of, segment[-1].as_of)
                 and int(h.denominator) == len(segment)
                 and int(h.numerator) == sum(_rate(r)*2 > 1 for r in segment))
    delta = _rate(f["last_half_share"]) - _rate(f["first_half_share"])
    mixed = any(flags[mid:]) and not all(flags[mid:])
    second = Argument("comparison", (*half_ids, *ids),
                      ("后段频率" + _delta(delta) if delta else "前后段频率相等")
                      + ("，段长相同" if len(rows)%2 == 0 else "，后段较长")
                      + ("，后段兼有达标和未达标" if mixed else "，后段达标状态相同"),
                      "段内按有效期计，频率不记录达标顺序",
                      ("未达标期数在本段分母中占的份额，与该段达标频率能否彼此核对？",
                       "合成全窗达标频率时，本期段长怎样决定各段的权重？",
                       "把后段末项与段内达标状态不同的观测对调，频率和末尾记录谁会变？" if mixed else
                       "后段达标状态相同，段内对调还能改变末期判定吗？"))

    follow = ("events", "observed", "rises", "falls", "flat")
    events, observed, rises, falls, flat = (int(f[k].value) for k in follow)
    censored = events - flags[-1] - observed
    _require(events == sum(flags) and 0 <= censored <= gaps < len(rows)
             and observed == rises+falls+flat and observed >= length-1)
    failures = {dates[i]: shares[i+1] for i in range(len(rows)-1) if flags[i] and not flags[i+1]}
    hits = _cases(detail, dates[0], dates[-1], "上涨过半后下一期未过半的触发", failures)
    _check_followup(dates, shares, flags, length, gaps, hits,
                    {"较大": rises, "较小": falls, "不变": flat}, censored)
    result = ("没有达标事件，无可验证配对" if not events else "无可验证配对" if not observed else
              "可验证配对都续达标" if not hits else "可验证配对都未续达标" if len(hits) == observed else
              "可验证配对有续达标也有中断")
    if flags[-1]:
        result += "，末期达标无后续"
    if censored:
        result += "，有触发跨已知空日被剔除"
    at_line = any(failures[d]*2 == 1 for d in hits)
    if at_line:
        result += "，有验证日压线"
    if falls > len(hits):
        result += "，有占比变小仍达标"
    # Project only after computing the median from the exact daily fractions.
    low, high = min(shares), max(shares)
    center = median(shares)
    stats = ("window_min", "window_median", "window_max")
    _require(lines["breadth_range"] == stats)
    for key, rate in zip(stats, (low, center, high), strict=True):
        fact = f[key]
        _require((fact.comparison, fact.as_of) == (dates[0], dates[-1])
                 and fact.unit == "%" and fact.numerator is None and fact.value == _number(100*rate))
    result += "，末期处于窗口最高水平" if shares[-1] == high else "，末期低于窗口最高水平"
    # The most recent intersection is required by this recipe. A window
    # replacement count cannot tell us whether the last pair changed members.
    members = ("common_count", "entered", "exited", "common_up_share")
    n, entered, out = (int(f[k].value) for k in members[:3])
    common = f["common_up_share"]
    _require(lines["membership_contrast"] == ("up_share", common.id)
             and all(f[k].comparison == dates[-2] for k in members)
             and n > 0 and common.denominator == str(n)
             and n+out == int(rows[-2].denominator) and n+entered == int(rows[-1].denominator)
             and 0 <= int(rows[-1].numerator)-int(common.numerator) <= entered)
    result += "，最近共同占比" + _level(_rate(common))
    if shares[-1] == center:
        result += "，末期占比与窗口中位数相等"
    else:
        result += "，末期相对窗口中位数" + _delta(shares[-1]-center)
    if low == high:
        result += "，窗口内逐日均有收涨者" if high else "，窗口内逐日均无人收涨"
        window = ("窗口内各期占比相同且均有收涨者，若分母有别，收涨家数还会相等吗？" if high else
                  "窗口内逐日无人收涨，能否分清平盘与收盘低于前收盘的各有多少？")
    else:
        window = ("末期处在窗口中位数，能认定严格高于和低于它的观测同样多吗？" if shares[-1] == center else
                  "末期与窗口中位数有差距，能据此确定末期在窗口内的确切排序吗？")
    membership = ("移出末期独有成员后，共同占比与逐日占比的越线判断是否一致？" if entered else
                  "共同名单已覆盖末期全体，前期独有成员会改变末期分母吗？" if out else
                  "最近共同名单内，前后收涨组的交集能从家数推到哪一步？")
    if not events:
        followup = "窗口内缺少达标事件，计算续接比例时分母有什么限制？"
    elif not observed:
        followup = ("跨已知空日的触发为何不能进入可验证配对？" if censored else
                    "仅末期达标，为什么能计入频率却不能进入可验证配对？")
    elif hits:
        followup = ("可验证配对里，触发日与压线日各在中断检验中起什么作用？"
                    if at_line else
                    "可验证配对中，怎样由验证日未达标定位中断的触发日？")
    elif falls:
        followup = "可验证配对都续达标，为什么占比变小也不算中断？"
    else:
        followup = "可验证配对都续达标，判断中断要比较后项与参考线还是与前项？"
    last = Argument("context", (*ids, *stats, *follow, "gaps", *members), result,
                    "反例记触发日，验证看紧邻后项，未观察到后续不能判为失败",
                    (window, membership, followup),
                    ("counterexamples",))
    angle = ("已知空日隔开的达标还能相连吗？" if gaps else
             "压线能接续此前记录吗？" if shares[-1]*2 == 1 else
             "末期未达标，此前的记录还算吗？" if not length else
             "只在末尾刚达标，能说延续吗？" if length == 1 else
             "出现得同样频繁，末尾也一样长吗？" if not delta else
             "连续达标要每次都创新高吗？" if shares[-1] < high else "频率能代替连续长度吗？")
    return Story("收涨者占多数的记录有多长？", angle, (first, second, last))


def _turnover(f, lines, detail):
    net = Fraction(f["common_net"].value)
    n = int(f["common_count"].value)
    _require(net and n > 0)
    prior_target = previous = 0
    prior_rest = net
    cuts, sizes = [], []
    for cut, divisor in (("half", 200), ("one", 100), ("two", 50)):
        keys = tuple(prefix + cut for prefix in ("target_", "removed_", "removed_share_", "rest_"))
        target, taken, ratio, rest = (f[k] for k in keys)
        k, count, amount = int(target.value), int(taken.value), Fraction(rest.value)
        _require(k == (n+divisor-1)//divisor and previous <= count < n and count > 0
                 and (ratio.numerator, ratio.denominator) == (taken.value, str(n))
                 and all(f[key].comparison == f["common_net"].comparison for key in (*keys, "common_count")))
        # A prior shortfall exhausts the pool. A prior tie can cover this target already.
        _require((count == previous and amount == prior_rest)
                 or (prior_target <= previous < k and count > previous and (prior_rest-amount)*net > 0))
        _require(count >= k or amount*net <= 0)
        cuts.append("并列超额" if count > k else "同向不足" if count < k else "实取等于预设")
        sizes.extend(keys)
        prior_target, previous, prior_rest = k, count, amount
    rest = Fraction(f["rest_one"].value)
    crossing = net*rest < 0
    state = "跨零" if crossing else "归零" if not rest else "仍在原侧"
    first = Argument("observation", ("common_count", "common_net", "rest_one", "removed_one"),
                     ("原净额在零线上方" if net > 0 else "原净额在零线下方") + "，中间档" + state,
                     "同向按原净额判定，差额有符号，归零不算跨零",
                     ("同一批成员逐股算成交额差再合计，与先合计再相减为何等价？",
                      "中间档扣去的差额合计，绝对值够不够抵掉原净额，恰好抵掉和跨零差在哪？",
                      "中间档余下成员间有无抵消，只看剩余净额能确定吗？"
                      if n-int(f["removed_one"].value) > 1 else
                      "中间档只余单个成员，不存在内部抵消，能据净额判断该成员前后各自的成交额吗？"))
    same = f["removed_half"].value == f["removed_two"].value
    same_target = f["target_half"].value == f["target_two"].value
    if cuts[1] == "同向不足":
        tie = "中间档同向不足，为什么不能把名额空缺解读成边界并列的结果？"
    elif cuts[1] == "并列超额":
        tie = "中间档边界并列多取的成员，为什么不能任意挑出一部分？"
    elif int(f["removed_one"].value) == 1:
        tie = "中间档只取单个成员，能排除边界并列吗，未入选者之间呢？"
    else:
        tie = "中间档实取多个成员且恰好用完名额，边界并列能否刚好落在名额内？"
    middle = Argument("comparison", ("common_count", *sizes),
                      "窄档" + cuts[0] + "，中间档" + cuts[1] + "，宽档" + cuts[2]
                      + ("，各档实取相同" if same else "，各档实取有别")
                      + ("，各档预设名额相同" if same_target else "，各档预设名额有别"),
                      "各档从原名单起算，按共同家数向上取整，边界并列全取",
                      ("若同向候选不够，为何不能用成交额差为零或异向的成员凑够名额？" if "同向不足" in cuts else
                       "本期预设比例有别，按共同家数取整后是否还有名额差？",
                       tie,
                       "从同一排序取齐并列者，实取相同还能扣出不同的合计吗？" if same else
                       "若较宽档多取了同向非零差额，剩余净额还能与窄档相等吗？"))
    history = lines["historical_net"]
    dates = [f[k].as_of for k in history]
    start = f[history[0]].comparison
    _require(history[-1] == "common_net" and start < dates[0] and dates == sorted(set(dates))
             and [f[k].comparison for k in history[1:]] == dates[:-1])
    hits = _cases(detail, start, dates[-1], "剔除同向前1%后净变化反向",
                  [f[k].as_of for k in history if f[k].value and Fraction(f[k].value)])
    _require((dates[-1] in hits) == crossing)
    previous_hit = ("，此前有跨零记录" if any(d != dates[-1] for d in hits) else
                    "，此前无可比净额" if not any(f[k].status == "verified" for k in history[:-1]) else
                    "，窗口内此前无跨零记录")
    last = Argument("context", (*history, "rest_one"),
                    ("本对命中" if crossing else "本对未命中") + previous_hit,
                    "只核中间档，折线仅有剔除前净额，无共同名单不能填零",
                    ("相邻配对共用日期，能保证该日计入的成交额来自相同交集吗？",
                     "相邻原净额之间的过零与同一配对剔除前后的跨零，用的比较对象有何不同？",
                     "中间档检索按配对后端记日，重选其他档位时为何要另查剩余净额？"),
                    ("counterexamples",))
    return Story("扣掉同向差额，净额还在原侧吗？",
                 "同向不够时，剩余净额还能留在原侧吗？" if "同向不足" in cuts else
                 "并列取齐会多扣名额外的差额吗？" if "并列超额" in cuts else
                 "换档多扣同向差额，净额还能不变吗？" if not same else "剔除多少才算跨零？",
                 (first, middle, last))


def _leaders(f, lines, key):
    ids, ranks = _board_rows(key, f)
    _require(ids == lines[key])
    names = sorted(ranks, key=lambda k: (int(ranks[k].value), k))
    sizes = {}
    leaders = set()
    previous = place = None
    for i, (name, field) in enumerate(zip(names, ids)):
        rank = int(ranks[name].value)
        score = _rate(f[field]) if key == "board_up_shares" else Fraction(f[field].value)
        # Equal projections of the return can conceal a difference in the exact ranks.
        if previous is None:
            _require(rank == 1)
        else:
            _require((score < previous and rank == i+1)
                     or (score == previous and (rank == place or (key == "board_returns" and rank == i+1))))
        if rank == 1:
            leaders.add(name)
        sizes[name] = int(f[field].denominator)
        previous, place = score, rank
    return leaders, sizes, (*ids, *(ranks[name].id for name in names))


def _board(f, lines, detail):
    returns, sizes, prices = _leaders(f, lines, "board_returns")
    breadth, counts, shares = _leaders(f, lines, "board_up_shares")
    _require(sizes == counts)
    first = Argument("observation", prices,
                     ("等权首位并列" if len(returns) > 1 else "等权首位唯一")
                     + ("，各板块等权值相同" if len(returns) == len(sizes) else "，等权值有别"),
                     "按未舍入均值排位，板内等权不代表指数贡献",
                     ("同样的价格差放在不同前收盘上，为什么要先算各股涨跌幅再平均？",
                      "涨跌恰好抵消和全员平盘，能凭等权均值区分吗？",
                      "有并列时，怎样按严格超过它的板块数核对名次？" if len(returns) > 1 else
                      "若板块按未舍入的等权值并列，核对其中某板的名次时，同值者算严格超过它吗？"))
    unequal = len(set(sizes.values())) > 1
    leader_sizes = {counts[name] for name in breadth}
    metric = _BOARDS["board_up_shares"][1]
    risers = {f[k].scope.removesuffix(metric): int(f[k].numerator) for k in lines["board_up_shares"]}
    most = max(risers.values())
    raw_leaders = {name for name, n in risers.items() if n == most}
    match = "完全相同" if raw_leaders == breadth else "部分重合" if raw_leaders & breadth else "互不重合"
    middle = Argument("comparison", shares,
                      ("收涨占比首位并列" if len(breadth) > 1 else "收涨占比首位唯一")
                      + ("，板内分母有别" if unequal else "，板内分母相等")
                      + ("，首位板块内样本家数有别" if len(leader_sizes) > 1 else
                         "，首位板块内样本家数均为最大" if max(counts.values()) in leader_sizes else
                         "，首位板块内样本家数未达最大")
                      + "，收涨家数与占比首位" + match,
                      "每板只用本板有记录的家数，平盘留在分母",
                      ("各板无人收涨，按收涨家数排名时板块大小还会影响并列吗？" if not most else
                       "占比并列首位但板块家数有别，收涨家数还会相等吗？" if len(leader_sizes) > 1 else
                       "占比首位的板块样本家数也最多，按收涨家数能排在别的板块之后吗？"
                       if unequal and max(counts.values()) in leader_sizes else
                       "收涨占比首位的板块规模未达最大，按收涨家数重排还居首吗？" if unequal else
                       "当板内分母相同，直接排收涨家数会不会换名次？",
                       "若板内收涨者和平盘者并存，漏掉平盘会怎样影响板内占比？" if most else
                       "若某板成员全是平盘，误删平盘会使该板失去哪项计算条件？",
                       "若只调大已有收涨者的涨幅，能否打破占比的并列？" if len(breadth) > 1 and most else
                       "只改收涨者的涨幅且仍收涨，板内占比的名次会受影响吗？" if most else
                       "占比并列时，等权榜还能靠未收涨者的跌幅排出先后吗？"))
    if returns == breadth:
        overlap = "首位相同"
    elif not returns & breadth:
        overlap = "首位没有交集"
    else:
        # Ties on both boards do not tell the writer whether one set includes the other.
        overlap = "首位部分重合，" + ("只有等权榜多出并列首位" if returns > breadth else
                                "只有收涨占比榜多出并列首位" if breadth > returns else
                                "两榜各有对方未列入的首位")
    ids = lines["board_spread"]
    dates = [f[k].as_of for k in ids]
    _require(ids[-1] == "spread" and dates == sorted(set(dates))
             and (Fraction(f["spread"].value) > 0) == (len(returns) < len(sizes)))
    hits = _cases(detail, dates[0], dates[-1], "同组板块两种第一名集合不一致", dates)
    _require((dates[-1] in hits) == (returns != breadth))
    last = Argument("context", (*prices, *shares, *ids),
                    "两榜" + overlap + ("，同组窗口有首位名单不同的观测" if hits else "，同组窗口内首位名单均吻合"),
                    "同组指板块集合相同，不保证板内成员相同",
                    ("只保留共同首位，会漏掉哪侧的并列者？" if returns & breadth and returns != breadth else
                     "首位名单是否吻合，为什么必须对照完整的并列名单？",
                     "把等权最高和最低读数对调，首尾差能记录榜首更换吗？" if len(returns) < len(sizes) else
                     "等权首尾没有差距时，各板收涨比例还可能排出先后吗？",
                     "若板块集合改变，首尾差即使不变，该日能否进入对照？"),
                    ("counterexamples",))
    return Story("等权榜首的收涨范围也最广吗？",
                 "首位相同，能据此比较各榜差距吗？" if returns == breadth else
                 "等权榜首都在收涨占比榜首之列吗？" if returns & breadth and returns - breadth else
                 "等权首位涵盖了收涨占比的全部首位吗？" if returns & breadth else "涨幅大小能代替收涨家数吗？",
                 (first, middle, last))


def story(evidence: Evidence) -> Story:
    """Use only bind() results. No local IDs, original labels or counts belong in prompt text."""
    topic = evidence.topic
    _require(topic.id == topic.recipe and SPECS.get(topic.recipe) ==
             (topic.question, topic.required_facts, topic.contrast))
    checks = {c.id: c.detail for c in evidence.checks}
    _require(len(checks) == len(evidence.checks) and all(c.status == "verified" for c in evidence.checks)
             and {"independent", "limits", "counterexamples"} <= checks.keys())
    raw = {fact.id: fact.model_dump() for fact in evidence.facts}
    _require(len(raw) == len(evidence.facts))
    try:
        f = _facts(evidence.issue, topic, raw)
        lines = {s.id: s.fact_ids for s in _series([s.model_dump(mode="json") for s in evidence.series], f)}
        match topic.recipe:
            case "volume_breadth":
                plan = _volume(f, lines, checks)
            case "ma20_breadth" | "indicator_explainer":
                plan = _ma(f, lines, topic.recipe == "indicator_explainer", checks["counterexamples"])
            case "breadth_streak":
                plan = _streak(f, lines, checks["counterexamples"])
            case "turnover_concentration":
                plan = _turnover(f, lines, checks["counterexamples"])
            case "board_rank":
                plan = _board(f, lines, checks["counterexamples"])
            case _:
                raise ValueError("无对应论证")
        for section in plan.sections:
            for k in section.fact_ids:
                _require(f[k].status == "verified" or (k.startswith("common_net_") and f[k].scope == "两期无交集"))
        return plan
    except (KeyError, IndexError, TypeError, ArithmeticError) as error:
        raise ValueError("论证依据缺失或无效") from error
