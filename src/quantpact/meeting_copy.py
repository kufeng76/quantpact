"""Question, defensible readings, boundaries and their figure slots travel together."""
from fractions import Fraction

from .common import checksum

QUESTIONS = {
    "ma": ("站上均线的股票今天都涨了吗？", "严肃研究", "站得高和今天往上走，是一回事吗？"),
    "turn": ("家数持平时名单换了多少？", "市场反差", "涨的还是那么多，怎么自选股看起来换了天？"),
    "rate": ("昨天上涨的股票，今天是否更容易上涨？", "经验验证", "看到续涨率，拿什么判断它算不算高？"),
    "draw": ("昨天的上涨名单能赢过抽签吗？", "模拟实验", "把昨天的名单抄下来，能比随手圈一样多的名字多猜中几只？"),
    "reach": ("连看五期，上涨能轮到每一只吗？", "投资体验", "天天都有人涨，为什么总有种没轮到自己的感觉？"),
}


def figure(title, labels, values, caption, unit="只"):
    return dict(title=title, labels=labels, values=values, caption=caption, unit=unit)


def number(value):
    if value.denominator == 1:
        return str(int(value))
    return f"约{float(value):.6g}"


def story(key, answer, insight, counter, limit, takeaway, core, extra, deep, *, title=None, joke=None):
    question, genre, puzzle = QUESTIONS[key]
    return dict(key=key, question=question, genre=genre, puzzle=puzzle, finding=answer, reason=insight,
                counter=counter, limit=limit, takeaway=takeaway, claims=[answer, insight],
                title=title or question, figures=[core, extra], deep=deep, joke=joke, suggest="写")


def pair_story(key, dates, n, before, after, held, entered, left, excluded):
    scope = f"{dates[-2]} 和 {dates[-1]} 都有记录的 {n} 只。"
    if excluded:
        scope += f"另有 {excluded} 只仅有一期记录，不参与比较。"
    totals = figure("两期各有多少只收涨", dates[-2:], [before, after], scope)
    if key == "turn":
        return story(key,
            f"两期各有 {before} 只收涨。摊开名单，{held} 只两次都在，换了 {entered} 只。" if entered else
            f"两期各有 {before} 只收涨，名单一个名字也没换。",
            "上涨家数只报净变化。有人进、有人出，刚好可以抵消。",
            f"从上一期往后找，{left} 只没留下。倒过来找，这一期多了 {entered} 张新面孔。",
            "退出上涨名单也可能只是平盘。这里看不出资金去了哪儿。",
            f"{before} 个座位，{held} 个老面孔。下次听到“没变化”，先问一句，数的是座位，还是坐在上面的人？",
            figure("上涨名单里，谁去谁留", ["新进", "留下", "退出"], [entered, held, left],
                   scope+f"上期涨 {before} 只，本期涨 {after} 只。两期都涨的算留下。"),
            totals, ["把两张名单左右摆好。左边算留下加退出，右边算留下加新进。三栏一起相加，算出来的是两期至少涨过一次的名字。",
                     "只看家数，就像隔着门数会议室里有几个人。两次数到的一样多，不能说明散会后进来的还是原班人马。"],
            title=f"上涨家数没变，名单换了 {entered} 只")
    if key == "rate":
        other = n-before
        a, b = Fraction(held*100, before), Fraction(entered*100, other)
        gap = a-b
        verdict = ("没看出差别" if not gap else ("昨涨组更高" if gap > 0 else "昨涨组更低"))
        return story(key, f"这一次，{verdict}。上一期涨过的，今天有 {number(a)}% 收涨。没涨过的那组有 {number(b)}%。",
            f"把昨天没涨的也算上，两组今天的上涨比例相差 {number(abs(gap))} 个百分点。",
            f"前一组 {before} 只里涨了 {held} 只，后一组 {other} 只里涨了 {entered} 只。上期平盘也算上期未涨。",
            "只有这一对观测，回答不了长期胜率，也没算涨跌幅。",
            "以后谁再说续涨率高，先请他把昨天没涨的那一列也贴出来。",
            figure("按上期表现分组，今天各有多大比例收涨", ["上期涨", "上期未涨"],
                   [float(a), float(b)], scope+f"两组分别有 {before} 只和 {other} 只。", "%"), totals,
            ["如果只报续涨率，行情普遍上涨时，随手挑一组也可能好看。要看昨涨这个条件究竟多给了多少信息，得给它找个对手。",
             "要是两组人数不同，直接比涨了几只会偏向人多的一组。各自除以各自的人数，再看两根柱子差了多远。"])
    expected = Fraction(before*after, n)
    delta = held-expected
    result = "正好打平" if not delta else ("高于平均数" if delta > 0 else "低于平均数")
    luck = ("所有名字今天的涨跌分类都一样，怎么抽都只能得到同一个数。" if after in (0,n)
            else "真摸一回，结果可能高于平均数，也可能低于平均数。")
    return story(key,
        f"照着上一期的上涨名单猜，这次猜中 {held} 只。闭眼抽同样多的名字，平均能中 {number(expected)} 只。{result}。",
        f"在这 {n} 只里，光是圈出 {before} 个名字，就得先给运气记上一笔。",
        f"不看昨天，光看今天，就有 {after} 只收涨。{luck}",
        "这是收盘后用两期共同名单做的纸上实验，算的是数学期望，没有真的抽签。只看两期，谈不上检验长期本事。",
        "我更想记的是这笔差额。扣掉抽签的平均数，昨天那张名单这次" +
        (f"多猜中 {number(delta)} 只。" if delta > 0 else f"少猜中 {number(-delta)} 只。" if delta < 0 else "一只也没多猜中。"),
        figure("同样多的名字，能猜中几只", ["照抄名单", "抽签期望"], [held, float(expected)],
               scope+f"都选 {before} 只，今天有 {after} 只收涨。抽签一栏为数学期望。"),
        totals, [f"先把 {n} 个名字各写在一张纸上。揉成团，混匀，一次摸出 {before} 张，不放回。打开一看，只数里面有几只今天涨了。每个名字被摸到的机会一样大。",
                 f"换个方向想。今天收涨的 {after} 只，每一只进纸团名单的机会都是 {before}/{n}。把这 {after} 份机会加起来，就是抽签平均能猜中的数量。",
                 "这条线有个好处。圈的名字一样多，市场里上涨的比例越高，它就跟着往上抬。满屏都是红的时候，多蒙对几只，实在不必急着给选股程序发奖状。"],
        joke="要是让我给这套选股程序写份竞争对手分析，第一行恐怕得写上“纸团”。我还得给它让个座，人家连电都不费。")


def reach(dates, n, daily, bins):
    prefix = f"每期都有 {daily[0]} 只上涨" if len(set(daily)) == 1 else f"五期合计上涨 {sum(daily)} 人次"
    return story("reach", f"同一批 {n} 只，{prefix}。" +
        (f"可从头数到尾，有 {bins[0]} 只一次都没涨过。" if bins[0] else "这回每只至少涨过一次。"),
        f"把名字去重，五期里真正轮到过的有 {n-bins[0]} 只。",
        f"再看另一头，五期全涨的有 {bins[5]} 只。每期数红盘，同一个名字最多能被算上五回。",
        "涨过一次，照样可能五期下来还亏着。这里只数次数，没算买卖和收益。",
        "想知道上涨波及多少只股票，先别把每天的红盘往一块儿加。把名单叠起来，数数不同的名字。",
        figure("每只股票在五期里涨了几次", [f"{i} 次" for i in range(6)], bins,
               f"{dates[-5]} 至 {dates[-1]}，只数五期都有记录的 {n} 只。每只股票只进一栏。"),
        figure("每天数一遍红盘", dates[-5:], daily, "同一批股票，每期分别计数。"),
        ["假设把每天收涨的股票印在一张透明纸上，每只股票都有自己的固定位置。五张叠好，最黑的地方，是回回都在涨的。透着光的空白，才是这道题要找的。",
         "行情页每天刷新，昨天涨过的名字，今天还能再占一个红盘名额。可你要是只盯着自选股里的一个名字，隔壁那只连涨五天，跟你等的这一次有什么关系？"],
        title=f"五期里，有 {bins[0]} 只一次都没涨" if bins[0] else None)


def moving(dates, n, missing, above, up, flat, down):
    return story("ma", ("没有。" if up != above else "这批样本里，确实全涨了。") +
        f"收盘站在二十期均线上方的 {above} 只里，{up} 只上涨，{flat} 只平盘，{down} 只下跌。",
        "均线量的是今天站得多高，涨跌看的是今天往哪儿走。",
        "只要过去的价格足够低，即使今天原地不动，收盘价也可以高于这条线。",
        f"取含当天在内的二十期未复权收盘价，严格高于平均值才算站上。今天有记录但历史不齐的另有 {missing} 只，单列在外。除权可能影响比较。",
        "看见“站上”两个字，先问跟谁比。收盘价跟均线比，能看出位置。要看当天涨没涨，还得跟当天的涨跌基准价比。",
        figure("站在均线上方的股票，今天怎么走", ["上涨", "平盘", "下跌"], [up, flat, down],
               f"{dates[0]} 至 {dates[-1]}，二十期齐全的 {n} 只中，{above} 只站上均线。"),
        figure("今天的样本怎么筛", ["站上", "未站上", "历史不齐"], [above, n-above, missing], "历史不齐的单列，不当作未站上。"),
        ["“站上”听着像一个动作。只看今天的收盘位置，连昨天是否在线下都无从判断。要判断今天有没有刚刚上穿，还得另看上一期的均线和收盘价。",
         "再看今天有没有涨。这一问可以先把均线整列遮住。只用当天收盘价和涨跌基准价，就能分出上涨、平盘和下跌。"])


def archive(item):
    chart = item["chart"]
    return dict(key="history-"+item["ref"], question=item["title"], title="历史专题｜"+item["title"],
                genre="历史专题", puzzle="连续出现的信号，能当几份证据？", finding=item["sentence"],
                claims=[item["sentence"]], limit=item["limits"], counter=item["counterexample"],
                reason="同一段行情可能反复触发，值得合起来看。", takeaway="下次看到触发次数，先问其中有几段连续出现。",
                joke=None, deep=[item["scope"]], as_of=item["as_of"],
                reference=dict(ref=item["ref"], version=item["version"], digest=checksum(item)),
                figures=[figure("把每段开头与后续触发拆开", [p["label"] for p in chart],
                                [p["value"] for p in chart], item["scope"], "次")], suggest="写")


def deck(facts, history):
    dates = facts["dates"]
    pair, week, ma = (facts.get(k, {}) for k in ("pair", "week", "ma"))
    cards = []
    for key, (question, genre, puzzle) in QUESTIONS.items():
        reason, decision = "", "追"
        if key == "ma":
            if not ma or not ma["n"]:
                reason = "补齐含今天在内的二十期同股收盘价，再按今天涨跌拆分。"
            elif not ma["above"]:
                reason, decision = "等到有站上均线的样本再拆分。", "存"
            else:
                card = moving(dates, **ma)
        elif key == "reach":
            if not week or not week["n"]:
                reason = "补齐五期共同名单，再统计每个名字的收涨次数。"
            else:
                card = reach(dates, **week)
        elif not pair or not pair["n"]:
            reason = "缺两期逐股交叉证据。补齐共同名单，分别核对昨涨和昨未涨两组今天的上涨数。"
        elif key == "turn" and pair["before"] != pair["after"]:
            reason, decision = "两期上涨家数不同，家数持平的前提不成立。", "弃"
        elif not pair["before"] or (key != "turn" and pair["before"] == pair["n"]):
            reason = "缺可比较的组。等昨涨、昨未涨两组都有样本再核对。"
        else:
            card = pair_story(key, dates, **pair)
        if facts["quiet"] and not reason:
            reason, decision = "两期上涨名单相同。等成员或上涨名单变化再看。", "存"
        if reason:
            card = dict(key=key, question=question, genre=genre, puzzle=puzzle, finding="暂未成稿",
                        reason=reason, counter="不能用总数替代名单。", limit=reason, suggest=decision)
        cards.append(card)
    return [archive(item) for item in history] + cards
