"""Evidence-bound reader copy for automatic workbench drafts. No model or I/O."""

from datetime import date

from .editorial import HISTORY_LABEL


def _breadth(s, plan, charts, add):
    f = s["facts"]
    angle = plan["angle"]
    left, right = map(date.fromisoformat, f.dates[-2:])
    prior_day, current_day = "上期", "本期"
    if (right - left).days < 7:
        prior_day, current_day = ("周" + "一二三四五六日"[d.weekday()] for d in (left, right))
    current = f["breadth.after"].raw
    prior = f["breadth.before"].raw
    if angle == "continuation":
        title = "刚转涨和连续上涨，续涨率分别是{{cohort.new.rate}}和{{cohort.held.rate}}"
        add("上期都收涨，往前多看一期，却能分出两拨股票。")
        add("刚转涨的那组，本期有{{cohort.new.rate}}继续涨。已经连涨的那组，续涨率为{{cohort.held.rate}}。")
    elif angle == "rotation":
        title = "上涨家数没变，{{breadth.changed}}股票却换了状态"
        add("两期各有{{breadth.after}}收涨。只看总数，很容易以为上涨的还是原来那批股票。")
        add("把名字对一遍，{{new}}刚进来，{{lost}}刚出去。两边一抵，净变化为零。")
    elif angle == "empty":
        title = "从{{breadth.before}}到{{breadth.after}}，上涨名单里的空白怎么读？"
        add("只看两期都有记录的股票，上期收涨{{breadth.before}}，本期收涨{{breadth.after}}。")
        if not plan["comparison"]:
            add(plan["counter"])
    elif angle == "steady":
        title = "{{held}}连续收涨，上涨名单原封未动"
        add("前后两张上涨名单，连名字都对得上。{{held}}连续收涨，没有股票转涨或退出。")
        add("小涨和大涨，在这张名单上占的地方一样大。")
    elif not f["new"].raw:
        title = current_day + "收涨的 {{breadth.after}} 全是老面孔，上期的上涨股都留下了吗？"
        add(current_day + "收涨的股票，" + prior_day + "也都涨了。")
        add("可翻回" + prior_day + "的名单，接着涨的占 {{breadth.retention}}。", "quote")
    else:
        title = current_day + "收涨的 {{breadth.after}}股票里，新面孔占 {{breadth.new_share}}"
        add(current_day + "收涨的股票里，{{breadth.new_share}} 在" + prior_day + "没涨。")
        if angle == "replace":
            add("把两张上涨名单放在一起，竟然找不到重合的名字。")
        else:
            add("那" + prior_day + "收涨的股票，到了" + current_day + "还剩多少？")
            add("翻回" + prior_day + "的名单，{{breadth.retention}} 接着涨。", "quote")
    if "composition" in charts and angle in ("composition", "replace"):
        add("composition", "chart")
    add("同样的 {{held}}，两种答案" if angle == "composition" else "名单里谁进谁出？", "heading")
    if prior and current and angle != "steady":
        add(
            "只看两期都有记录的股票。"
            + prior_day
            + "收涨的 {{breadth.before}} 里，{{held}} 留下，{{lost}} 退出。"
        )
        add(
            "再看"
            + current_day
            + "。加上 {{new}} 新面孔，名单上共有 {{breadth.after}}。老面孔占 {{breadth.held_share}}。"
        )
    elif angle == "empty":
        if prior:
            add("上期收涨的股票全部退出，续涨率为{{breadth.retention}}。本期没有上涨名单可供拆分。")
        elif current:
            add("本期收涨的全部是新面孔。上期没有收涨股，自然也就谈不上留下了几成。")
        else:
            add("两期都没有股票收涨。平盘也在未涨之列，不能由此断言它们全都下跌。")
    if "flow" in charts and prior and current and f["breadth.changed"].raw:
        add("flow", "chart")
    else:
        add("groups", "chart")
    if angle == "rotation":
        add("把进出两拨相加，改变收涨状态的有{{breadth.changed}}，占共同样本的{{breadth.changed_share}}。")
    elif angle not in ("steady", "empty"):
        add(
            "这批股票里，上涨家数的净变化是 {{net}}。把进来的和离开的都算上，有 {{breadth.changed}} 换了状态。"
        )
        if current > prior:
            add(
                "名单变长了，老面孔的占比能有多高？就算上期收涨的全留下，放进这张 {{breadth.after}} 的名单，也只占 {{breadth.held_ceiling}}。"
            )
        elif current < prior:
            add("名单短了。就算本期收涨的全是老面孔，上期的上涨股里也会有人掉队。")
    depth = s["depth"]["breadth"]
    if depth["ready"]:
        add("已经连涨，接下来更占优吗？", "heading")
        add("把日历再往前翻。" + prior_day + "收涨的股票，有些前一期还没涨，有些已经连涨两期。")
        same = f["cohort.new.other"].raw == f["cohort.held.other"].raw
        if (
            same
            and f["cohort.new.other"].raw
            and f["cohort.new.observed"].raw != f["cohort.held.observed"].raw
        ):
            add("有个巧合。两组没能续涨的股票，恰好都是{{cohort.new.other}}。")
        add("刚转涨的 {{cohort.new.observed}} 里，{{cohort.new.continued}} 接着涨，占 {{cohort.new.rate}}。")
        add(
            "已经连涨的 {{cohort.held.observed}} 里，{{cohort.held.continued}} 接着涨，占 {{cohort.held.rate}}。"
        )
        if "continuation" in charts:
            add("continuation", "chart")
        gap = f["cohort.gap"]
        if depth["uncertain"]:
            add(
                "按有记录的股票算，前一组减后一组为{{cohort.gap}}。缺失的记录有可能改变排序，先别给两组排座次。"
            )
        elif not gap.raw:
            add("两组续涨率相同。仅看这次，连涨经历没能把它们分开。")
        elif abs(gap.raw) < 0.005:
            add("两组续涨率非常接近，按当前显示精度难以区分。")
        else:
            add(
                "两组续涨率相差 {{cohort.distance}}，"
                + ("刚转涨组" if gap.raw > 0 else "连涨组")
                + "这次领先。"
            )
            if gap.raw > 0:
                add("连涨之后，有人想落袋为安？收盘价看不出谁在卖，更不知道他们的成本。")
            else:
                add("强势股吸引了更多人跟进吗？只凭收盘记录，很难分清买方的动机。")
            add("还有一种可能。两组股票恰好集中在不同的行业，碰上的行情也不同。")
            add("想知道行业差异能解释多少，可以先把同行业的股票放在一起比，再换一段时间，看差距还在不在。")
    add("下次打开行情页", "heading")
    add(plan["takeaway"], "quote")
    add("数据说明", "heading")
    add("{{date.2}} 和 {{date.1}} 均有记录的沪深样本共 {{common2}}。新面孔指上期未涨、本期收涨的股票。")
    if depth["ready"]:
        add("分组还用到 {{date.3}} 的收盘记录。续涨率只看本期有记录的成员。")
        if f["cohort.unclassified"].raw:
            add("上期收涨中有{{cohort.unclassified}}缺少更早一期记录，未分组。")
        for group, label in (("new", "刚转涨组"), ("held", "连涨组")):
            key = "cohort." + group + ".missing"
            if f[key].raw:
                add(label + "有 {{" + key + "}} 缺本期记录，未计入该组续涨率。")
        add("组间差按未舍入比例计算。本次观察不能用于推断长期胜率。")
    return [title, plan["question"], "把两张上涨名单叠起来，谁留下了，谁刚进来？"]


def _volume(s, plan, charts, add):
    f = s["facts"]
    mixed = f["amount.diff"].raw * f["net"].raw < 0
    title = "成交额与上涨家数，这次朝两个方向走" if mixed else "成交额变化{{amount.diff}}，上涨名单怎么变了？"
    add("同一批股票，两期成交额的变化为{{amount.diff}}。上涨家数的净变化为{{net}}。")
    if mixed:
        add("一个向上，一个向下。成交最热闹的地方，未必有更多股票在涨。", "quote")
    else:
        add("看成交额时，每笔交易都算钱。看上涨面时，哪怕成交额再大，每只股票都只算一个名字。")
    add("把钱和家数分开看", "heading")
    add(
        "这批股票上期成交{{cash2.0}}，本期成交{{cash2.1}}。其中成交额增加的有{{cash.up}}，减少的有{{cash.down}}。"
    )
    add("再看收盘表现。上涨占比从{{fixed2.0}}变为{{fixed2.1}}，变化为{{delta}}。")
    if "threshold" in charts:
        add("如果拿掉变化最集中的那批股票，剩下的成交额还朝原来的方向走吗？")
        add("threshold", "chart")
        rest = "tail.main.rest"
        if rest in f and not f[rest].reason:
            add("按中间档剔除{{tail.main.removed}}后，剩余净变化为{{tail.main.rest}}。")
            if f[rest].raw * f["amount.diff"].raw < 0:
                add("剔除后方向反了。总数里最显眼的变化，和其余股票合起来的表现刚好相反。")
    else:
        add("groups", "chart")
    add(plan["counter"])
    add(plan["takeaway"], "quote")
    add("数据说明", "heading")
    add("按 {{date.2}} 和 {{date.1}} 都有记录的 {{common2}} 股票比较。不能据此识别交易者的动机。")
    return [title, plan["question"], "拆开成交额，看热闹的是哪些股票"]


def _board(s, plan, charts, add):
    leaders = s["lenses"]["board"]["leaders"]
    mean, share = ("、".join(leaders[k]) for k in ("mean", "share"))
    title = mean + "等权平均涨跌幅居首，上涨面也最广吗？"
    add("按平均涨跌幅排，" + mean + "居首。换成上涨占比，排在最前面的是" + share + "。")
    add("一张榜看每只股票平均涨跌多少，另一张只问收盘有没有涨。")
    add("先看涨幅，再数名字", "heading")
    for name in dict.fromkeys(leaders["mean"] + leaders["share"]):
        add(
            name
            + "的平均涨跌幅是{{mean."
            + name
            + "}}，中位数是{{median."
            + name
            + "}}，收涨的占{{share."
            + name
            + "}}。"
        )
    add("ranking", "chart")
    add("假如少数股票涨得很高，均值会被抬起。可只要其余股票的涨跌方向没变，上涨占比就不会因此继续升高。")
    add(plan["counter"])
    add(plan["takeaway"], "quote")
    add("数据说明", "heading")
    add("沪深交易板块按当期实际日线分组。平均涨跌幅按个股等权计算。排名使用未舍入数值，并列保留。")
    return [title, plan["question"], "从均值到中位数，换个角度读板块排名"]


def _history(s, plan, charts, add):
    h = s["history_groups"]
    band = h["opposite"][0] if h["opposite"] else h["default"]
    name = HISTORY_LABEL[band]
    prefix = "history." + band + "."
    add("七期都有记录的股票中，最后两期上涨家数净变化为{{history.total.net}}。")
    add("如果只看" + name + "的那组，净变化为{{" + prefix + "net}}。")
    add("先分组，再看结果", "heading")
    add("把最后两期先遮住，只数此前五期里每只股票涨了几回。分好组，再把最后两期摊开。")
    add("groups", "chart")
    add(
        "刚才这组有{{"
        + prefix
        + "n}}股票。其中{{"
        + prefix
        + "entered}}转涨，{{"
        + prefix
        + "exited}}退出上涨。"
    )
    if band in s["history_groups"]["opposite"]:
        add("这一组和整体走向相反。只看上涨家数的总变化，会漏掉这批股票。")
    add("如果只要求最后两期有记录，样本变成{{history.pair.n}}，上涨家数净变化为{{history.pair.net}}。")
    add(plan["takeaway"], "quote")
    add("数据说明", "heading")
    add(
        "末两期是 {{date.2}} 和 {{date.1}}。前五期按上涨次数分为低、中、高三组。末两期有记录但此前记录不全的{{history.excluded.n}}股票未进入分组。"
    )
    return [
        "上涨家数变化{{history.total.net}}，哪些股票在变？",
        plan["question"],
        "遮住最后两期，再看上涨名单",
    ]


def compose(summary, plan, charts):
    blocks = []

    def add(text, kind="paragraph"):
        if kind == "chart":
            blocks.append(dict(kind=kind, chart=text, role="figure"))
        else:
            role = "intro" if not blocks else "ending" if kind == "quote" else "paragraph"
            blocks.append(dict(kind=kind, text=text, role=role))

    writer = {"breadth": _breadth, "volume": _volume, "board": _board, "history": _history}[plan["topic"]]
    if plan["comparison"]:
        first, rest = plan["comparison"].split("。", 1)
        add(first + "。")
        add(rest)
        add("下面只追踪两期都在名单里的股票。", "heading")
    titles = writer(summary, plan, charts, add)
    if plan["comparison"]:
        titles[0] = (
            "固定 {{common2}} 再看，"
            + ("上涨面" if plan["topic"] == "breadth" else "成交额")
            + "的变化有了不同答案"
        )
    return titles, blocks
