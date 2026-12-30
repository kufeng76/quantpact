"""Two externally written, fixture-bound proposals. No change to the production desk."""
from fractions import Fraction
from math import prod
from pathlib import Path

from evaluations.r31.scenarios import sample
from evaluations.r32.fixtures import fixture
from quantpact import meeting_facts, meeting_reader
from quantpact.meeting_copy import figure


def counts(data):
    return meeting_facts.count(data["days"], max(data["days"]))


def redraw(n, daily):
    """Expected never-selected names, holding each day's sample size fixed."""
    return n * prod(Fraction(n-up, n) for up in daily)


def article(title, day, paragraphs):
    blocks = []
    for paragraph in paragraphs:
        if isinstance(paragraph, dict):
            blocks.append(dict(kind="chart", chart=meeting_reader.chart_data(paragraph)))
        elif isinstance(paragraph, tuple):
            kind, text = paragraph
            blocks.append(dict(kind=kind, text=text))
        else:
            blocks.append(dict(kind="paragraph", text=paragraph))
    return dict(title=title, blocks=blocks, day=f"合成演练 · 不可发布 · 截至 {day}",
                source="本篇使用虚构的日线样本，仅演示研究方法。")


def shortlist(facts):
    pair = facts["pair"]
    if (facts["dates"] != ["2026-06-01", "2026-06-02"] or
            pair != dict(n=6, before=3, after=3, held=1, entered=2, left=2, excluded=0)):
        raise ValueError("两期共同名单已变，重审短稿")
    return article("昨天收涨的 3 只，今天还有几只收涨？", facts["dates"][-1], [
        "假如昨晚你把收涨的 3 只股票全加进自选，今天收盘，里面只有 1 只收涨。",
        "可行情软件明明写着，今天也有 3 只涨。",
        "另外 2 只呢？都在你昨晚没选的那一栏。",
        figure("同样是 3 只，今天各有几只涨？", ["昨天涨了", "昨天没涨"],
               [pair["held"], pair["entered"]], "6 月 1 日和 2 日，同一批 6 只。昨天那 3 只里，1 只今天也收涨，2 只没涨。今天换进来 2 只。"),
        "要是这选股程序归我写，今天最值得表扬的功能恐怕是回收站。",
        "可要是只看这两天，就把程序改成“专挑昨天没涨的”，那该进回收站的就是我了。",
        ("quote", "想验一验选股条件，先把“我嫌弃的”也存下来。到时候比一比，两张表各有几成收涨？"),
        ("note", "这里只比较收涨家数，平盘算没涨。没算买卖收益，也看不出哪种选法长期更好。"),
    ])


def missed(facts):
    week = facts["week"]
    n, daily, actual = week["n"], week["daily"], week["bins"][0]
    expected = redraw(n, daily)
    if (facts["dates"] != [f"2026-06-0{d}" for d in range(1, 6)] or
            week["bins"] != [20, 0, 0, 40, 20, 20] or
            (n, daily, actual, expected) != (100, [60]*5, 20, Fraction(128, 125))):
        raise ValueError("五期对照已变，不能沿用原结论")
    return article("每天六成股票涨，偏偏它五天没涨。得多倒霉？", facts["dates"][-1], [
        "假如你盯着一只股票，连着五天，每天都有六成股票上涨，它愣是一次都没赶上。",
        "这时候最扎心的，可能是自己心里冒出来的那句“我这手气，蒙也不至于吧？”",
        "先别急着骂自己手臭。这里有两种蒙法，答案差得有点离谱。",
        "第一种，蒙一只股票。就从这份合成名单里，闭眼挑一个名字，五天盯着它不换。100 只里有 20 只五天一次都没涨。碰上它们的机会是五分之一。",
        "第二种，股票还是那一只，换的是每天谁涨。把 100 个名字写成签，每天随机抽出 60 个算上涨，当天不重复。第二天把签全放回去，重新洗匀再抽。",
        "这么抽，一只股票每天落空的机会都是四成。五个四成乘起来，五天全落空的机会只剩 1.024%。",
        figure("同样每天六成涨，五天都没轮上的机会", ["随机挑一只", "每天重抽名单"],
               [actual*100/n, float(expected*100/n)],
               "6 月 1 日至 5 日，同一批 100 只。上栏按合成名单计数，下栏按每天独立抽签计算。没有实际抽签。", "%"),
        "假如我的程序算出 1.024%，就弹窗说“您这手气可真够差的”，那这 bug 得算我的。人家只挑了一只股票，我倒好，替他把整个市场每天重抽了一遍。",
        ("quote", "每天有六成股票涨，没告诉你一件要紧事。今天涨的，跟昨天涨的，到底重了多少？"),
        ("note", "名单为演示特意构造。五天没收涨不等于连跌五天。这两个数都不能用来预测真实股票第六天会怎样。"),
    ])


def render():
    drafts = [shortlist(counts(sample("M2"))), missed(counts(fixture("A01")))]
    links = "".join(f'<a href="#story{i}"><span>{kind}</span>{doc["title"]}</a>'
                    for i, (doc, kind) in enumerate(zip(drafts, ("短稿重写", "另题试写"), strict=True), 1))
    intro = ('<nav><header>市场手记　/　第二次试读</header><h1>两张名单，两种误会</h1>'+links+
             '<small>合成演练 · 外部辅助试稿 · 待主编评审。<a href="meeting.html">回看首轮四篇</a></small></nav>')
    return meeting_reader.page(intro+"".join(
        f'<section id="story{i}">{meeting_reader.render(doc)}</section>' for i, doc in enumerate(drafts, 1)))


if __name__ == "__main__":
    Path(__file__).with_name("second-reading.html").write_text(render(), encoding="utf-8")
