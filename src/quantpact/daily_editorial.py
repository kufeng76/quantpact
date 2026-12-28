"""Allocate distinct editorial work to the charts actually bound to an issue."""
from dataclasses import dataclass

from .daily_story import Argument, Story
from .daily_types import Evidence


@dataclass(frozen=True)
class Panel:
    needs: tuple[str, ...]
    work: tuple[str, str, str]


# Ordered by the chart, not by the topic. In the explainer the MA discussion
# comes last. Each operation has a single owner even in a partial repair.
_PANELS = {
    "daily_cash": Panel(("turnover", "up_share"),
                        ("收涨家数换算占比差", "金额折算每家均额", "收涨组的金额归属")),
    "common_turnover": Panel(("common_prior_share", "common_cash", "common_count"),
                             ("成交额差的拆分", "名单内的收涨占比", "改列与退出收涨的净差")),
    "historical_pairs": Panel(("pairs", "events", "opposite"),
                              ("移除末对后还能否检验", "条件频率的分母", "检索名单对调所需的额外信息")),
    "daily_breadth": Panel(("streak", "gaps"),
                           ("改列后两组的家数差", "末尾长度的起算范围", "日历间隔判读")),
    "first_half_comparison": Panel(("first_half_share", "last_half_share"),
                                   ("达标与未达标期数互补", "合并频率的权重", "对调有效期的顺序，计期数不计家数")),
    "breadth_range": Panel(("window_median", "common_count", "observed"),
                           ("窗口位置", "最近配对的成员范围", "可验证配对的判据")),
    "ma_and_daily": Panel(("ma_share", "up_share"),
                          ("中点距离的尺度", "平盘与窗口内旧收盘", "同日可比记录的检验")),
    "denominators": Panel(("coverage", "ma_eligible", "up_share"),
                          ("历史窗口的起点", "合格且收涨的最低家数", "重合范围的另一个约束")),
    "eligibility_partition": Panel(("ma_not_above", "ma_missing", "ma_above"),
                                   ("移走站上者后的构成", "站上与收涨的家数差", "用覆盖率折算占比")),
    "tail_sensitivity": Panel(("common_count", "common_net", "rest_one"),
                              ("求差与合计的次序", "扣除额与跨零门槛", "剩余净额可辨认的信息")),
    "tail_sizes": Panel(("target_one", "removed_one", "removed_two"),
                        ("名额与候选数量", "边界同值的处理", "各档实取与扣除额的关系")),
    "historical_net": Panel(("common_net", "rest_one"),
                            ("跨配对的名单", "时间比较和档内比较", "重选档位的条件")),
    "board_returns": Panel(("board_return",), ("价格基数", "均值下的个体差异", "严格排名规则")),
    "board_up_shares": Panel(("board_up_share",), ("家数榜与比例榜", "误删平盘的影响", "涨幅大小与收涨状态")),
    "board_spread": Panel(("spread",), ("并列首位集合", "极差能保留的信息", "入窗条件")),
}


def allocate(axes, sections: tuple[Argument, ...]) -> dict[str, tuple[str, ...]]:
    work = {}
    questions = set()
    used = set()
    for role, axis, section in zip(("observation", "comparison", "context"), axes, sections, strict=True):
        panel = _PANELS[axis]
        if section.role != role or not set(panel.needs).issubset(section.fact_ids):
            raise ValueError("图文分工与证据不符")
        for task, action in zip(section.tasks, panel.work, strict=True):
            if not task or task in questions or action in used:
                raise ValueError("解读任务遗漏或重复")
            questions.add(task)
            used.add(action)
        work[role] = panel.work
    return work


# Alternate angles concern measurable objects. No fabricated subjects, rank
# or explanation of a change. Never interpolate free text from issue metadata.
_ANGLES = {
    "daily_cash": ("平均每家成交额", "收涨家数与金额份额"),
    "tail_sensitivity": ("预设比例和取整名额", "成交额的抵消"),
    "board_returns": ("板内平盘如何计入", "等权差距与首位名单"),
    "daily_breadth": ("达标期数与排列先后", "达标后的检验条件"),
    "ma_and_daily": ("家数差与占比离中点的距离", "历史资格与收涨范围"),
    "denominators": ("合格率与站上比例的换算", "当日涨跌与均线参照"),
}


def assignments(evidence: Evidence, story: Story, axes):
    work = allocate(axes, story.sections)
    same_pair = axes[0] in ("daily_breadth", "daily_cash") and not any(
        int(f.value) for f in evidence.facts if f.id in ("entered", "exited"))
    angles = _ANGLES[axes[0]]
    if axes[0] == "daily_cash":
        facts = {f.id: f for f in evidence.facts}
        last = facts["up_share"]
        if int(last.numerator) in (0, int(last.denominator)):
            angles = (angles[0], "收涨家数和总额各能解释什么")
            work["observation"] = (*work["observation"][:2], "个体成交额变化的归属")
        if not same_pair:
            angles = (angles[0], "名单进出是否改变各端收涨比例")
            work["comparison"] = ("进出两端的金额拆分", "单端增删对占比的影响", work["comparison"][2])
        else:
            work["comparison"] = ("同名单下证据是否独立", "连续收涨的交集下限", work["comparison"][2])
    if "denominators" in axes:
        role = story.sections[axes.index("denominators")].role
        facts = {f.id: f for f in evidence.facts}
        if not int(facts["ma_above"].value) and int(facts["ma_missing"].value):
            group = story.sections[axes.index("eligibility_partition")].role
            work[group] = (work[group][0], "缺历史者的判定资格", work[group][2])
        if not int(facts["up_share"].numerator):
            work[role] = (work[role][0], "空组交集", "未收涨者的合格率")
        elif not int(facts["ma_missing"].value):
            work[role] = (work[role][0], "全员合格下的交集", "条件占比的分母")
        else:
            work[role] = (work[role][0], work[role][1], "重合的上限及是否唯一")
    return work, angles, same_pair


def paragraph_target(facts_length):
    """Target ~1280 characters including protected paragraphs and ~100 for opening and close."""
    return max(30, min(120, round((1280 - facts_length - 100) / 90) * 10))


def writing_frame(axes, same_pair, facts_length):
    """Account for the fact text already in the reader's edition, not the token lengths."""
    # Reserve the opening question, limit and follow-up before sizing the nine
    # original explanations. Never ask for filler when evidence is sparse.
    size = paragraph_target(facts_length)
    lines = [f"解读每段只写一句核心判断，按现有事实篇幅，每段参考{size}字，能短则短。"
             "用具体前提和推理引出新判断，不用分号续写，不把同义句拼成长句。"
             "确需分句时，另句仅用于给出不同条件下可检验的结果，不能再总结。"]
    if axes[0] == "daily_breadth":
        lines.append("调序段须明说是假设，权重按有效期数，判定当期达标才数家数。"
                     "倒查段只讲末段和全窗纪录的区别，日历段只讲日期间隔。")
        lines.append("交集谈数量，局限留给身份。" if same_pair else
                     "名单段只比较末期逐日与共同口径，不加跨期收涨者推断。")
    if axes[0] == "daily_cash":
        if same_pair:
            lines.append("本期两端没有独有成员，标题都避开进出和独有组，解读直接解释同源结果为何不能再作独立证据。"
                         "交集段只谈能否确认有连续收涨者，净差段只谈状态转换。")
        lines.append("历史分析依次区分剩余检验机会、分母选择、查对调所需的双口径信息。"
                     "分母为空才无法计算频率，分母非空而命中为空仍能计算，结尾才谈金额差距。")
    if "ma_and_daily" in axes:
        lines.append("资格段先用缺历史组容量求下限，再用较小组求上限，"
                     "仅当问题涉及上下限时使用。使用平盘假设时限于历史合格者。")
    return lines
