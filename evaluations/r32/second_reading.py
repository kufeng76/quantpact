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
    return article("昨天涨的 3 只，今天还剩几只在涨？", facts["dates"][-1], [
        "假如昨晚你把收涨的 3 只股票全加进自选，今天收盘，只有 1 只还在涨。",
        "可行情软件明明写着，今天也有 3 只涨。",
        "另外 2 只呢？都在你昨晚没选的那一栏。",
        figure("同样是 3 只，今天各有几只涨？", ["昨天涨了", "昨天没涨"],
               [pair["held"], pair["entered"]], "6 月 1 日和 2 日，同一批 6 只。昨天那 3 只里，1 只继续涨，2 只没涨。今天换进来 2 只。"),
        "要是这选股程序归我写，今天最值得表扬的功能恐怕是回收站。",
        "可要是只看这两天，就把程序改成“专挑昨天没涨的”，那该进回收站的就是我了。",
        ("quote", "以后选股，我会存两张表。一张叫“我选的”，一张叫“我嫌弃的”。只看第一张，哪知道自己这道筛子到底有没有用？"),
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
        "先别急着骂自己手臭。咱们算算，真靠蒙，五天都轮不上能有几只？",
        "给 100 只股票各写一张签。每天随手抽 60 张算上涨，当天不重复。第二天把签全放回去，重新洗匀再抽。",
        "一只股票头一天没被抽中的机会是四成。五天都没被抽中，得把五个四成乘起来，约为 1%。按这个玩法，100 只里平均只有 1 只左右这么倒霉。",
        "再看这份合成名单。每天同样是 60 只涨，五天一次都没涨的，有 20 只。",
        figure("五天一次都没涨的有几只？", ["每天重抽", "合成名单"], [float(expected), actual],
               "6 月 1 日至 5 日，同一批 100 只。上栏为独立抽签的数学期望，下栏为合成样本计数。没有实际抽签。"),
        "差在哪儿？抽签箱每天都把昨天忘得一干二净。这份名单里，却有 20 只股票连涨五天。光它们就占了 100 个上涨名额。",
        ("quote", "每天有六成股票涨，很容易被我顺手翻译成“我盯的这只，明天也有六成机会”。这笔账，错就错在“也”字上。"),
        ("note", "这组名字是特意安排来检验直觉的。它能说明相同的日涨家数可以对应很不同的经历，不能说明真实市场里有多少人遇上，更不能说明第六天该补涨了。"),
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
