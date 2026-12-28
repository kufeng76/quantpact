"""Reserve questions answered by this edition before assigning interpretation.

Topic names describe *answers*, not words to search in prose. A guide may use
the same evidence as a reading without asking for the same conclusion.
"""
from dataclasses import dataclass, replace
from fractions import Fraction

from .daily_types import Evidence


@dataclass(frozen=True)
class Coverage:
    reading: tuple[str, ...]
    finding: tuple[str, ...]
    caption: str

    @property
    def topics(self):
        return (*self.reading, *self.finding, self.caption)


# Keyed by the first plotted series, since the explainer moves the MA panels.
_FIXED = {
    "daily_breadth": Coverage(("末期占比和连续记录", "跨空日次数"), ("严格门槛", "改列家数"), "贴线读图"),
    "first_half_comparison": Coverage(("分段取整和频率", "连续中断条件"), ("全窗频率", "末段外的达标期"), "分段图的期数"),
    "breadth_range": Coverage(("窗口极值与中位数", "名单更替及最近交集", "后续检索"),
                              ("接续核算",), "高低与时间顺序"),
    "daily_cash": Coverage(("逐日金额与上涨占比",), ("总额差", "均额差", "逐日占比差"), "双图的单位"),
    "common_turnover": Coverage(("共同金额与占比", "独有家数"), ("净改列", "连续收涨家数范围"), "跨图的日期"),
    "historical_pairs": Coverage(("金额筛选和分组", "反例和交集检索"), ("入选比例", "末对以外的记录"), "次数与占比幅度"),
    "ma_and_daily": Coverage(("收涨和站上占比",), ("各自的越线家数余缺",), "横条的分子分母"),
    "denominators": Coverage(("历史资格和覆盖率", "可比期数"), ("合格且收涨的家数范围",), "总家数与合格家数"),
    "eligibility_partition": Coverage(("各组家数", "等于均线的归组", "异分母限制"), ("收涨和站上的名单约束",), "各组横条的尺度"),
    "tail_sensitivity": Coverage(("共同净额与中间档结果",), ("扣除金额和抵消余缺",), "横条与零线"),
    "tail_sizes": Coverage(("实取家数和占比", "相邻档结果"), ("换档多扣的家数和金额",), "预设刻线与实取标注"),
    "historical_net": Coverage(("跨零检索",), ("此前可检验与跨零的配对",), "折线缺口"),
    "board_returns": Coverage(("等权榜和并列规则", "平盘口径", "指数贡献限制"), ("等权榜首的收涨构成",), "名次和零刻线"),
    "board_up_shares": Coverage(("板内收涨占比和名次",), ("家数与占比首位对照",), "分母和跨榜对行"),
    "board_spread": Coverage(("首尾差", "同组检索"), ("两榜首位交集", "此前两榜吻合情况"), "折线间距"),
}


def _coverage(axes, facts, checks):
    fixed = [_FIXED[key] for key in axes]
    if "denominators" in axes:
        fixed[-1] = replace(fixed[-1], reading=(*fixed[-1].reading, "越线分歧检索"))
        if not int(facts["ma_missing"].value) and int(facts["up_share"].numerator):
            i = axes.index("denominators")
            fixed[i] = replace(fixed[i], finding=(*fixed[i].finding, "合格组收涨占比"))
    elif axes[0] == "daily_breadth":
        if int(facts["observed"].value):
            fixed[-1] = replace(fixed[-1], finding=("接续核算", "占比变小与接续"))
            # A smaller share need not end a run. Only a verified hit prints a date.
            result = next(row.detail for row in checks if row.id == "counterexamples")
            if not result.endswith("的日期为未发现。"):
                fixed[-1] = replace(fixed[-1], reading=(*fixed[-1].reading, "触发日归属"))
    elif axes[0] == "daily_cash":
        # The no-hit, no-exclusion reading itself explains shared dates.
        other = int(facts["both_up"].value) + int(facts["breadth_flat"].value)
        if not int(facts["events"].value) and int(facts["pairs"].value) == other:
            fixed[-1] = replace(fixed[-1], reading=(*fixed[-1].reading, "共用日期"))
    elif axes[0] == "tail_sensitivity" and facts["removed_half"].value == facts["removed_two"].value:
        fixed[1] = replace(fixed[1], finding=("各档实取相同的原因",))
    return fixed


@dataclass(frozen=True)
class Task:
    topic: str
    guide: str


def _candidates(axis, f):
    # A conditional example must specify its premise, even in an edge case.
    if axis == "daily_breadth":
        yield Task("涨幅与达标记录", "若只改变涨跌幅大小而各股收涨状态不变，连续记录能否辨认涨幅差别")
        yield Task("同占比下的家数", "若不同大小的名单有相同且非零的精确上涨占比，怎样从名单规模判断收涨家数能否相等")
    elif axis == "first_half_comparison":
        a, b = f["first_half_share"], f["last_half_share"]
        if a.denominator == b.denominator:
            yield Task("合并频率的权重", "本期段长相同，解释为何可以把未舍入的分段频率等权平均，勿另报合计")
        else:
            yield Task("合并频率的权重", "本期段长不同，解释为何按各段有效期数加权，勿断言等权结果必有差异")
        if 0 < int(b.numerator) < int(b.denominator):
            yield Task("调序与末期状态", "假设后段末项与段内达标状态不同的观测对调，说明保留段内频率为何仍能改写末期判定")
        else:
            yield Task("频率的两端", "后段各期达标状态相同，解释在这种情形下仅凭精确的段内频率怎样判断末期状态")
    elif axis == "breadth_range":
        yield Task("中位数与最高值", "假设别的窗口仅最高读数变得更大，居中读数不变，比较中位数和算术平均对这种改动的反应")
        yield Task("全窗共同名单", "若改查全窗都有记录的成员，只有最近相邻观测的共同名单还须怎样逐日核对")
    elif axis == "daily_cash":
        yield Task("等额与等权", "若名单不变，各股成交额等量变动而收涨状态不变，为什么上涨占比不会随总额改变")
        if 0 < int(f["up_share"].numerator) < int(f["up_share"].denominator):
            yield Task("收涨组金额份额", "若要改算收涨组的金额份额，需要哪项分组汇总，为什么全体均额不足以代用")
        else:
            yield Task("收涨组的均额", "假设另有样本同时包含收涨与未收涨者，若想核对收涨组的平均成交额，还需哪项分组汇总")
    elif axis == "common_turnover":
        if int(f["entered"].value) or int(f["exited"].value):
            yield Task("独有金额拆分", "怎样在各端用同日口径拆出独有组成交额，解释为什么不能跨日相减，空组不另扣")
            yield Task("合并独有组", "若某端有独有成员，怎样用组内占比和组别家数还原该端的逐日上涨占比")
        else:
            yield Task("相同名单与金额口径", "解释为何名单相同时两种金额口径不能当成独立印证")
            if int(f["common_count"].value) > 1:
                yield Task("共同金额的抵消", "若共同成员间的成交额差存在抵消，为什么从合计前后差额看不出抵掉的金额")
            else:
                yield Task("金额与收盘参照", "若要核对共同成员是否收涨，为什么知道它的成交额差仍缺少价格参照")
    elif axis == "historical_pairs":
        if int(f["pairs"].value) > 1:
            yield Task("共用日期", "假设窗口内部某日的成交额经核对后有改动，为什么要同时重查以该日为前端和后端的配对资格")
        yield Task("互换筛选条件", "若改查上涨面变小的配对中金额达标的比例，分母该选谁，怎样判断能否计算")
        yield Task("改用均额筛选", "若改用每家均额作筛选条件，说明逐对比较时须另核对哪项家数")
    elif axis == "ma_and_daily":
        yield Task("平盘者的历史均值", "假定有历史合格的平盘股且同一窗口内此前收盘均值低于前收盘，推导加入当日收盘后为何仍可站上，只写该情形")
        yield Task("均线滚动", "假设相邻窗口都合格，解释为何更新均线要同时看移出的旧收盘和新纳入的收盘")
    elif axis == "denominators":
        yield Task("补齐与可比性", "假设向窗口外另找旧收盘补缺，解释为何各股即使凑齐相同长度也可能比较不同日期")
        if int(f["up_share"].numerator):
            yield Task("合格组收涨占比", "若只比较合格组内的收涨情况，怎样把收涨名单限定在同组，勿重算交集范围")
        yield Task("资格与复核", "若要区分合格率与合格家数，假设名单中只添历史不足者，解释哪项读数会变")
    elif axis == "eligibility_partition":
        yield Task("名单之外的判定资格", "假设另有样本，只知道有成员未列入站上名单及其总家数，若无分组信息，怎样区分可判断者与历史不足者")
        if int(f["ma_missing"].value) and int(f["ma_above"].value):
            yield Task("全体口径折算", "若只算已确认站上者占全体的比例，为什么用覆盖率乘合格组站上占比即可折算")
        else:
            yield Task("合并样本", "假设把互不重叠且都有合格者的样本合并，说明合并站上占比时各组权重取决于谁")
    elif axis == "tail_sensitivity":
        yield Task("合计与求差", "从同一名单逐股求差解释为什么可以先合计再相减")
        yield Task("金额与收盘参照", "若改按股价涨跌选股，为什么不能保证挑出的成员在成交额差上符合要求")
    elif axis == "tail_sizes":
        if int(f["removed_one"].value) > int(f["target_one"].value):
            yield Task("并列与取舍", "本期边界并列，假设仅在中间档边界同值者中按代码补足名额，重新编号对名单和所扣差额合计各有何影响")
        else:
            yield Task("并列与取舍", "假设另有边界并列的样本，按代码打破并列时重新编号能改变名单，为什么未必改变扣除金额")
        yield Task("候选不足", "假设同向候选不足，若拿金额不变者补位，比较对实取占比和扣除金额的影响")
    elif axis == "historical_net":
        yield Task("相邻配对的共同名单", "假设前后配对共用观测日，解释为什么该日计入的成交额仍可能取自不同成员")
        yield Task("跨期与档内", "为什么不能用相邻原净额之间的过零替代同一配对内的剔除检验，说明各自比什么")
    elif axis == "board_returns":
        yield Task("价格基数", "假设非零价格差相同而前收盘不同，解释直接平均价格差会丢掉什么尺度")
        yield Task("板块均值合并", "若用各板未舍入均值还原样本整体等权涨跌幅，各板块的权重怎样确定")
    elif axis == "board_up_shares":
        yield Task("平盘误删", "假设某板收涨与平盘者并存，说明误删平盘为何会影响比例却不影响收涨家数")
        yield Task("涨幅与名次", "假设只调动涨跌幅大小，所有成员的收涨状态不变，解释哪些名次由收涨状态锁定，等权排名还取决于什么")
    elif axis == "board_spread":
        if Fraction(f["spread"].value):
            yield Task("极差与身份", "假设将最高与最低两组板块的等权读数互换，首尾差能否辨认榜首更换")
        else:
            yield Task("并列时的首尾差", "假设仍是各板等权读数全相同，但共同读数换了，解释为何首尾差不能辨认这种变化")
        yield Task("同组与可比性", "若改用固定的板内成员作跨期比较，仅核对板块名称还缺哪步检验")


_ENDINGS = {
    "daily_breadth": (Task("日内观测", "说明每日收盘时的家数能否判断盘中曾有多少成员高于前收盘"),
                      Task("新窗中的记录差", "有新观测且前后均有读数时，末尾长度与窗口达标总期数的差如何变")),
    "daily_cash": (Task("金额差距", "解释为什么配对次数不能替代每对的成交额差距"),
                   Task("新配对的均额差", "新观测到齐且有共同样本时，两种口径下的平均每家成交额变化是否吻合")),
    "ma_and_daily": (Task("起点名单", "指出完整历史不能证明起点名单都留到末期"),
                     Task("新观测的距离", "新观测到齐且两项可算时，收涨和站上各自离中点的距离之差会怎样变")),
    "denominators": (Task("缺失日期", "说明仅凭缺历史家数能否定位到具体缺失日期"),
                     Task("新观测的未站上者", "新观测到齐且均线可算时，合格未站上者与缺历史者的家数相差多少")),
    "tail_sensitivity": (Task("独有金额拆分", "说明只用共同名单无法还原的逐日金额差成分"),
                         Task("新配对的名额", "若下次仍可剔除，中间档实取占比与预设比例相差多少")),
    "board_returns": (Task("个股极值", "假设板内有多名成员，仅凭等权均值能否确定个股涨跌幅极值"),
                      Task("新榜单差距", "若下次仍有可比板块，板内上涨占比的最高与最低读数相差多少")),
}


@dataclass(frozen=True)
class Allocation:
    covered: tuple[Coverage, ...]
    sections: tuple[tuple[Task, Task], ...]
    ending: tuple[Task, Task]


def allocate(evidence: Evidence, axes) -> Allocation:
    """Choose once across all sections. Never reallocate for a partial repair."""
    f = {row.id: row for row in evidence.facts}
    covered = tuple(_coverage(axes, f, evidence.checks))
    used = {topic for group in covered for topic in group.topics}
    guides = set()
    sections = []
    ending = _ENDINGS[axes[0]]
    for task in ending:
        if task.topic in used or task.guide in guides:
            raise ValueError("结尾与已答主题重复")
        used.add(task.topic)
        guides.add(task.guide)
    for key in axes:
        pair = []
        for task in _candidates(key, f):
            if task.topic in used or task.guide in guides:
                continue
            used.add(task.topic)
            guides.add(task.guide)
            pair.append(task)
            if len(pair) == 2:
                break
        if len(pair) != 2:
            raise ValueError("缺少独立的解读任务")
        sections.append(tuple(pair))
    return Allocation(covered, tuple(sections), ending)
