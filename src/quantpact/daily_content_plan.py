"""Choose a defensible headline and three distinct reader questions from a bound study.

No model text, issue identifiers or editorial scores enter this decision. Only
closed-vocabulary instructions leave it. Exact counts determine which comparison
is informative, including when a proposed contrast has no independent sample.
"""
from dataclasses import dataclass
from fractions import Fraction
from statistics import median

from .daily_measures import _board_rows
from .daily_types import Evidence


@dataclass(frozen=True)
class ContentPlan:
    focus: str
    answer: str
    work: tuple[str, str, str, str, str]


# Each explanation has a single owner. Keep the boundary and the next
# observation separate so they cannot both become closing summaries.
_PRICE = "拆开平盘与均线的判断"
_WINDOW = "检查缺口和取样日期"
_INTERSECTION = "解释合格组内的交叉结果"
_JOBS = {
    "volume_breadth": ("辨明金额和家数各自的权重", "追查共同成员内部的变化", "检验相邻配对的筛选边界",
                       "限定日成交额的解释范围", "下次只问新配对的共同名单"),
    "breadth_streak": ("检验个股的收涨判定", "区分日期顺序与达标频率", "解释窗口中位数的实际含义",
                       "说明按家数统计的局限", "下次核对收涨名单"),
    "ma20_breadth": (_PRICE, _WINDOW, _INTERSECTION, "限定价格可比性", "下次固定合格名单"),
    "indicator_explainer": (_WINDOW, _INTERSECTION, _PRICE, "限定缺失家数的解释范围", "下次追踪原有成员"),
    "turnover_concentration": ("核对逐只计算和整体计算", "检验剔除边界的取舍", "检查跨日期的比较对象",
                               "说明账面剔除的局限", "下次只看中间档"),
    "board_rank": ("解释等权均值的计算选择", "检验榜单对幅度的反应", "核对板块内部的可比性",
                   "限定均值的解释范围", "下次比较完整榜首名单"),
}


def jobs(recipe):
    return _JOBS[recipe]


def _volume(f, lines):
    prior, current = (f[k] for k in lines["daily_breadth"][-2:])
    old, new = (Fraction(f[k].value) for k in lines["daily_cash"][-2:])
    if new <= old:
        raise ValueError("末期逐日成交总额不满足选题条件")
    move = int(current.numerator)*int(prior.denominator) - int(prior.numerator)*int(current.denominator)
    answer = "按逐日名单，末期成交总额较前期大，上涨占比" + ("也较大" if move > 0 else "却较小" if move < 0 else "不变")
    same = not any(int(f[k].value) for k in ("entered", "exited"))
    if same:
        focus = "末期成交额和收涨范围的前后对照"
        answer += "，前后名单相同"
        # Do not calculate the retention rate a second time. A diagonal can
        # hide a rotation even when both measured margins are identical.
        second = ("假设共同名单既有收涨也有未收涨者，前后收涨家数相同。对比全员保持原状态与等量互换状态，"
                  "用逐只核对的方法区分，别把假设写成本期" if not move else
                  "用假设检验能否仅凭收涨家数净差还原状态变化。另设固定名单，收涨与未收涨者都充足，"
                  "先让部分成员改为收涨，再让未改动的收涨者和未收涨者等量互换状态，比较这两种方案的净差和改变状态的总家数")
    else:
        focus = "换成共同名单，前后收涨范围的比较是否改变"
        delta = int(f["joint_gain"].value) - int(f["joint_loss"].value)
        answer += "，两期都只算共同名单，末期上涨占比相较前期" + ("更大" if delta > 0 else "更小" if delta < 0 else "不变")
        second = ("在同个日期，若共同成员与当天独有成员都非空，独有成员的收涨比例更大，"
                  "说明合起来的比例在什么位置。按家数加权，别把两组比例直接平均")
    return (focus, answer,
            "假定收涨和未收涨组都有成员及成交，名单、收涨状态和总额固定。给收涨组多记些成交额，"
            "未收涨组等额扣回且仍有余额。比较收涨组的金额占比和家数占比各自是否改变",
            second,
            "设连续观测中间那天成交额严格高于左右邻日，分别检查以它为后日和前日的配对。"
            "再把右邻日金额改为与中间日相等，只看右边配对能否入选",
            "总额无法区分成交笔数和平均成交规模各自的作用",
            "若新旧观测有共同成员，追问这批成员在新观测的成交额合计是否更大")


def _streak(f, lines):
    length = int(f["streak"].value)
    total = int(f["events"].value)
    if not length:
        answer = "末期没有达标" + ("，窗口内的达标期都在此前" if total else "，此前也没有达标")
    elif length == 1:
        answer = "末尾记录只含末期，不能称为从上期延续"
    else:
        answer = "末期接续了前期的达标记录" + ("，此前另有达标期" if total > length else "，全窗达标期都在末尾")
    hit, size = map(int, (f["last_half_share"].numerator, f["last_half_share"].denominator))
    if 0 < hit < size:
        order = ("保留后段日期与已知空档，只把末位和段内某个不同的达标标记互换。"
                 "解释段内频率是否变化，换后只判断末期" + ("为何不再达标" if length else "为何能达标") + "，别推断其他配对")
    else:
        order = ("假设另有一段记录，末位达标，段内另有未达标期。保持日期和空档不变，把这两个标记互换。"
                 "比较段内频率和末位判定，不套在本期")
    focus = "末期达标情况和整窗记录的关系"
    if length > 1 and int(f["entered"].value) + int(f["exited"].value):
        a, b = int(f["common_up_share"].numerator), int(f["common_up_share"].denominator)
        focus = "末期换成前后共同成员还达标吗"
        answer += "，仅看共同成员，末期" + ("仍达标" if 2*a > b else "不达标")
    rates = [Fraction(int(f[k].numerator), int(f[k].denominator)) for k in lines["daily_breadth"]]
    if length > 1:
        answer += "，末期逐日上涨占比" + ("达到" if rates[-1] == max(rates) else "低于") + "窗口最高水平"
    centre = median(rates)
    if min(rates) == max(rates):
        distribution = ("本窗每天占比相同。若占比不为零而各日样本家数不同，"
                        "推导收涨家数能否相等，再单独考虑占比为零时")
    elif centre in (min(rates), max(rates)):
        end = "最低" if centre == min(rates) else "最高"
        position = "奇数，正中的读数" if len(rates) % 2 else "偶数，正中相邻读数的均值"
        distribution = (f"窗口期数为{position}等于{end}值。按未舍入占比排序后，"
                        f"从中间位置往{end}端推，解释为什么达到{end}值的期数严格多于其余期数，"
                        "不暗示这些日期相邻")
    else:
        distribution = ("用窗口的最高和最低值解释，中位数不能替代时间顺序。"
                        "假如把最高和最低读数所在的日期互换，说明中位数是否改变、还能否从它判断哪天更高")
    return (focus, answer,
            "若某股盘中高于前收盘但最终平盘，解释它在收涨统计中的位置。"
            "再假定当天有收涨者，误删这只平盘股将怎样影响上涨占比，条件和结论各讲一次",
            order, distribution,
            "假设收涨与未收涨者都有成交，单凭收涨家数和总家数能否求出收涨组的成交额占比",
            "若下一期与本期有共同成员，追问其中有多少在本期和下一期都收涨，不预设有人收涨")


def _ma(f, explain):
    up = int(f["up_share"].numerator)
    missing = int(f["joint_missing"].value)
    eligible = int(f["ma_share"].denominator)
    total = int(f["up_share"].denominator)
    direction = int(f["ma_share"].numerator)*total - up*eligible
    price = ("假设某股当日平盘且历史合格。把含当天的均线拆成当天收盘和此前窗口收盘均值，"
             "推导当天仍能站上均线需要的条件，别把前收盘和此前均价混为一谈")
    window = ("假设改用各股最近可得的足量收盘，比较缺口落在不同日期和缺口完全相同的情形，"
              "说明相同笔数能否保证同一组日期。不要断定起止日一定错开")
    cross = ("设当日收盘高于前收盘，却恰等于不含当天的其余窗口收盘均值，解释为何收涨也不算站上均线"
             if int(f["joint_below"].value) else
             "举一个反例检验收涨是否就会站上。假定历史齐备，前收盘低于当日收盘，"
             "此前窗口的收盘均值却更高。把当天计入均值再判断，别称本期出现过此例")
    if not direction and up and eligible != total:
        cross = ("比较合格组的站上占比和全部样本的收涨占比。假设比例相同且都不为零，前者分母更小，"
                 "推导分子大小和名单能否完全重合，别据此猜出具体是谁")
    coverage = ("收涨者中有历史不足者" if missing else "收涨者全部具备均线资格" if up else "本期无人收涨")
    if explain:
        return ("当日收涨名单和具备均线资格者的关系", coverage, window, cross, price,
                "历史不足的家数无法指出缺失在哪天",
                "若新观测齐备，追问原来缺历史的收涨者中有多少届时具备均线资格" if missing else
                "若新观测齐备，追问本期合格组中有多少仍能计算均线")
    return ("站上均线与当日收涨的比例比较",
            "末期合格组的站上占比" + ("大于" if direction > 0 else "小于" if direction < 0 else "等于")
            + "当日全部样本的上涨占比，" + ("分母相同" if eligible == total else coverage),
            price, window, cross,
            "指出未复权价格跨除权日的可比性限制，不暗示实际有除权",
            "若新观测到齐，前后都合格的成员中，本期收盘未高于本期均线、下期收盘高于下期均线的有多少")


def _turnover(f):
    net, rest = (Fraction(f[k].value) for k in ("common_net", "rest_one"))
    extra = int(f["removed_one"].value) - int(f["target_one"].value)
    return ("中间档剔除后的剩余净额与零线",
            ("中间档剔除后跨过零线" if net*rest < 0 else "中间档剔除后没有跨过零线" if rest else "中间档剔除后恰在零线")
            + "，实际剔除家数" + ("多于" if extra > 0 else "少于" if extra < 0 else "等于") + "目标家数",
            "若共同名单不变，怎样把每只的后期金额减前期金额再求和，改写成按期合计再相减。"
            "如果某股只在后期出现，误将它计入后期合计，差额里会多出什么",
            "假设并列边界只取部分，改换同差额成员作取舍，若这些成员前期成交额不同，"
            "解释剔除差额合计与保留组前期成交合计会怎样。明确实际规则不拆并列" if extra > 0 else
            "假设另有样本，入选方向的股票不足目标家数。解释为何不能按金额差的绝对值从其余成员凑足名额",
            "假设某股只在中间日期和后面日期出现，比较它在相邻配对中能否入选共同名单，说明不能默认跨对固定成员",
            "账面剔除不能说明被剔除者缺席时其余股票的交易行为",
            "若新配对可剔除且有保留样本，追问保留组净额会不会恰好落在零线上")


def _board(f):
    def top(key):
        _, ranks = _board_rows(key, f)
        return {name for name, row in ranks.items() if int(row.value) == 1}
    prices, shares = top("board_returns"), top("board_up_shares")
    overlap = ("相同" if prices == shares else "没有交集" if not prices & shares else
               "部分重合，只有等权榜另有并列者" if shares < prices else
               "部分重合，只有收涨占比榜另有并列者" if prices < shares else
               "部分重合，各有对方没有列入的板块")
    change = ("假设某板内有人收涨，只调整其中某股涨幅且仍收涨，解释哪张榜的位置可能受影响，"
              "并说明什么条件下均值变了名次仍不动")
    if len(shares) > 1:
        change = ("假设同居收涨占比首位的板块中有收涨者，只调大其中某股涨幅，"
                  "说明能否打破收涨占比的并列、等权榜何时才改名次。只在假设内作答")
    return ("等权和收涨占比的完整榜首名单是否相同", "计入全部并列者，两榜首位名单" + overlap,
            "若板内成员前收盘不同，收盘价相对前收盘的价差相同且非零，解释为何先求各自涨跌幅再等权平均",
            change,
            "假设板块名称不变而有成员更替，要固定各板成员重算前后均值，怎样配对、交集为空时怎么办",
            "板块均值无法揭示板内个股涨跌幅的离散程度，明确以多成员板块为前提",
            "若新观测板块集合相同，追问两榜首位重合的板块有哪些，允许没有交集")


def plan(evidence: Evidence) -> ContentPlan:
    """Use after daily_study.build verifies these joint and marginal series."""
    recipe = evidence.topic.recipe
    f = {row.id: row for row in evidence.facts}
    lines = {s.id: s.fact_ids for s in evidence.series}
    match recipe:
        case "volume_breadth":
            selected = _volume(f, lines)
        case "breadth_streak":
            selected = _streak(f, lines)
        case "ma20_breadth" | "indicator_explainer":
            selected = _ma(f, recipe == "indicator_explainer")
        case "turnover_concentration":
            selected = _turnover(f)
        case "board_rank":
            selected = _board(f)
        case _:
            raise ValueError("研究题材不符")
    focus, answer, *details = selected
    work = tuple(f"{goal}，{detail}" for goal, detail in zip(jobs(recipe), details, strict=True))
    return ContentPlan(focus, answer, work)
