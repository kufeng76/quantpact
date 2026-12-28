"""A server-built editorial outline. Only verified evidence may supply claims."""

from typing import Literal
import asyncio
from pydantic import BaseModel, ConfigDict

from .stories import DEEP, PROMPTS, update_detail


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order: Literal["check", ""]
    title: Literal["direct", "question"]


async def suggest(model, topic, signal):
    if model.cloud or not model.enabled or topic not in DEEP.values():
        return None
    try:
        async with asyncio.timeout(10):
            if not await model.local_tag():
                return None
            prompt = (
                "决定研究稿结构。order 可选 check 对照在前，或空串发现优先。"
                "title 选 direct 陈述或 question 提问。仅返回这两个字段的 JSON。"
                f"方向 {topic}，有新增信号 {bool(signal)}。"
            )
            response = await model._infer(
                [dict(role="user", content=prompt)], Choice.model_json_schema()
            )
            return Choice.model_validate_json(response.choices[0].message.content).model_dump()
    except Exception:
        # An unavailable model or invalid response cannot change the evidence.
        return None


def continuation(f, view):
    def v(k):
        return f["cohort." + k].display

    x = f["cohort.new.rate"].raw
    gap = f["cohort.gap"].raw
    comparison = "低于" if gap < 0 else "高于" if gap > 0 else "持平于"
    below = f["prior5"].raw is not None and x < f["prior5"].raw
    if view["uncertain"]:
        title = "记录缺口让两组续涨率的高低难以确定"
    elif gap > 0:
        title = "新转涨组续涨更普遍" + ("，仍低于近期中位数" if below else "")
    elif x < 50:
        title = "新转涨后，续涨的股票不到一半"
    elif below:
        title = "续涨比例达到一半以上，却低于近期中位数"
    else:
        title = "新转涨组有一半以上续涨，和连续上涨组仍有差距" if gap else "两组续涨比例持平"
    a, b, c = f.dates[-3:]
    lead = (
        f"{b} 新转涨的 {v('new.total')}股票中，{c} 有 {v('new.continued')}继续上涨。"
        f"按有记录的 {v('new.observed')}计算，续涨比例为 {v('new.rate')}，"
        + ("超过一半。" if x > 50 else "恰好一半。" if x == 50 else "不到一半。")
    )
    if f["cohort.previous"].raw is not None:
        prev = f["cohort.previous"].raw
        lead += f"相较上一批新转涨股票的 {v('previous')}，这次比例" + (
            "更高。" if x > prev else "更低。" if x < prev else "持平。"
        )
    support = (
        f"这批股票在 {a} 平盘或下跌。到 {c}，其中 {v('new.other')}未涨，{v('new.missing')}缺少记录。"
    )
    if f["prior5"].raw is not None:
        support += (
            f"这次续涨比例{'低于' if below else '不低于'}此前五个窗口的中位数 {f['prior5'].display}。"
        )
    else:
        support += "此前五个完整窗口的对照暂缺。"
    if f["prior20"].raw is not None:
        support += f"拉长到此前二十个窗口，中位数为 {f['prior20'].display}。"
    else:
        support += "二十个窗口的对照暂缺。"
    check = (
        f"前两期连续上涨的股票有 {v('held.total')}。后一期有记录的 {v('held.observed')}中，"
        f"{v('held.continued')} 续涨，占 {v('held.rate')}。"
        f"可观察样本中新转涨组{comparison}该组，差值为 {v('gap')}。"
    )
    if any(f["cohort." + k + ".missing"].raw for k in ("held", "new")):
        check += (
            f"若缺记录者全未涨或全部续涨，两组可能范围分别为 {v('new.low')} 至 {v('new.high')}、"
            f"{v('held.low')} 至 {v('held.high')}。"
            + ("无法稳定排序。" if view["uncertain"] else "两组范围没有重叠。")
        )
    else:
        check += "两组后一期记录均完整。"
    limit = "未涨含下跌与平盘。历史窗口重叠，名单会变，不能据此判断成因或预测走势。" + (
        "组间占优也不代表强于自身近期水平。"
        if gap > 0 and below and not view["uncertain"]
        else "超过半数也不代表胜过连续上涨组。"
        if gap < 0 and x > 50 and not view["uncertain"]
        else ""
    )
    next_q = (
        "下一期，本期新转涨组的续涨率还能高过连续上涨组吗？"
        if gap > 0 and not view["uncertain"]
        else "下一期，两组续涨比例的差距会缩小吗？"
        if gap
        else "下一期，两组续涨比例还会相同吗？"
    )
    return title, lead, support, check, limit, next_q


def contribution(f, view):
    names = view["names"]
    lead = names[0]
    leaders = "、".join(view["leaders"])
    net = f["net"].raw
    direction = "扩大" if net > 0 else "收窄" if net < 0 else "持平"
    title = (
        f"上涨面{direction}，{leaders}的贡献绝对值最大"
        if any(f["net." + k].raw for k in names)
        else "各板块上涨家数均持平"
    )
    opening = (
        f"{leaders}对上涨面变化的影响最突出，{lead}贡献 {f['impact.' + lead].display}。"
        if any(f["net." + k].raw for k in names)
        else "没有一个板块改变上涨家数。"
    )
    opening += f"两期均有记录的 {f['common2'].display}股票中，上涨家数变化 {f['net'].display}，占比变化 {f['delta'].display}。"
    support = "按上涨家数净变化来看，" + "，".join(k + " " + f["net." + k].display for k in names) + "。"
    counter = [k for k in names if f["net." + k].raw * f["net." + lead].raw < 0]
    support += (
        "其中" + "、".join(counter) + f"与{lead}方向相反，相加时部分抵消。"
        if counter
        else "没有正负抵消。"
    )
    high = max(abs(f["internal." + k].raw) for k in names)
    strongest = [k for k in names if abs(f["internal." + k].raw) == high]
    other = strongest[0] if lead not in strongest else names[1]
    check = (
        f"改用各板块自身的样本作分母，{lead}内部上涨面变化 {f['internal.' + lead].display}，"
        f"{other}为 {f['internal.' + other].display}。内部变化幅度最大的是{'、'.join(strongest)}。"
    )
    limit = f"各板块净增家数都除以全体共同样本数，贡献受板块规模影响。即使整体{direction}，也不能从家数推断指数表现。"
    question = (
        f"下一期，{'、'.join(counter)}与{lead}还会反向变化吗？"
        if counter
        else f"下一期，{lead}的净变化幅度还会排在前面吗？"
    )
    return title, opening, support, check, limit, question


def dispersion(f, view):
    def v(k):
        return f[k].display

    names = view["names"]
    first = names[0]
    amount = f["amount.diff"].raw
    direction = "增加" if amount > 0 else "减少" if amount < 0 else "持平"
    n = f["common2"].raw
    up = f["cash.up"].raw * 2 > n
    down = f["cash.down"].raw * 2 > n
    majority = "过半股票成交额增加" if up else "过半股票成交额减少" if down else "增减家数均未过半"
    title = f"总额{direction}，{majority}"
    if not view["divergent"] and amount:
        title += f"，{first}变动幅度居前"
    lead = (
        f"总额变动 {v('amount.diff')}，{majority}。两期都有日线的 {v('common2')} 中，"
        f"成交额增加的占 {v('cash.share')}，个股金额变化的中位数是 {v('cash.median')}。"
    )
    opposite = [k for k in names if f["money." + k].raw * f["money." + first].raw < 0]
    support = f"按净额变化幅度看，{first}为 {v('money.' + first)}。" + (
        "与之相抵的是" + "、".join(k + " " + v("money." + k) for k in opposite) + "。"
        if opposite
        else "其余板块没有反向抵消。"
    )
    check = (
        f"逐只计数，增加 {v('cash.up')}、减少 {v('cash.down')}、持平 {v('cash.flat')}。"
        f"同期上涨占比变化 {v('delta')}，"
        + (
            "与成交总额方向相反。"
            if amount * f["delta"].raw < 0
            else "与成交总额方向一致。"
            if amount * f["delta"].raw > 0
            else "至少一项没有变化。"
        )
    )
    limit = "成交额同时计入买卖双方的交易，不能据此推断资金流向。"
    question = (
        f"下一期，{first}与{'、'.join(opposite)}的成交额还会反向变化吗？"
        if opposite
        else f"下一期，{first}的成交变化幅度还会居前吗？"
    )
    return title, lead, support, check, limit, question


def build_outline(story, facts, mode):
    if (story["day"], story["digest"]) != (facts.day, facts.digest):
        raise ValueError("选题日期或批次不一致")
    key = story["key"]
    view = story["view"]
    keys = story["keys"]
    if mode not in ("deep", "brief") or keys != view["keys"] or set(keys) != set(story["binding"]):
        raise ValueError("提纲证据不完整")
    for k in keys:
        if (
            k not in facts
            or facts[k] != story["binding"][k]
            or facts[k].day != facts.day
            or facts[k].digest != facts.digest
        ):
            raise ValueError("事实版本不一致")
    detail = update_detail(dict(facts=facts, depth={key: view}), key)
    if not detail or any(story[k] != value for k, value in detail.items()):
        raise ValueError("文图不匹配")
    builder = dict(breadth=continuation, board=contribution, volume=dispersion)[key]
    title, lead, support, check, limit, next_q = builder(facts, view)
    question = next(PROMPTS[k] for k, v in DEEP.items() if v == key)
    if key == "breadth":
        question = f"上期新转涨的 {int(facts['cohort.new.total'].raw):,} 只股票，下一期还有多少在涨？"
    if mode == "brief":
        if key == "breadth":
            lead += f"连续上涨组的续涨率为 {facts['cohort.held.rate'].display}。"
            if view["uncertain"]:
                lead += "缺失可能改变排名。"
            if "中位数" in title:
                lead += f"此前五期中位数为 {facts['prior5'].display}。"
        elif key == "volume":
            lead += support
    prefixes = {
        "breadth": dict(
            answer=("cohort.new.", "cohort.previous", "cohort.held.rate", "prior5"),
            support=("cohort.new.", "prior"),
            check=("cohort.",),
            chart=("cohort.new.", "cohort.held."),
        ),
        "board": dict(
            answer=("impact.", "common2", "net", "delta"),
            support=("net.",),
            check=("internal.", "net."),
            chart=("net.", "impact.", "internal.", "delta"),
        ),
        "volume": dict(
            answer=("amount.diff", "common2", "cash.", "money."),
            support=("money.",),
            check=("cash.", "amount.diff", "delta"),
            chart=("money.", "cash.up", "cash.down", "cash.flat"),
        ),
    }[key]

    def select(role):
        return [k for k in keys if k.startswith(prefixes.get(role, ("",)))]

    def ids(role):
        return [facts[k].fact_id for k in select(role)]

    refs = [facts[k].fact_id for k in keys]
    claims = [
        dict(role=role, text=text, refs=ids(role))
        for role, text in zip(
            ("answer", "support", "check", "limit", "next"), (lead, support, check, limit, next_q)
        )
        if mode == "deep" or role in ("answer", "limit", "next")
    ]
    return dict(
        question=question,
        titles=[title, question],
        refs=refs,
        claims=claims,
        chart=dict(detail["chart"], keys=select("chart"), refs=ids("chart")),
        mode=mode,
    )


def claim(facts, role, text, keys):
    """Bind a claim to exactly the confirmed metrics from this observation."""
    if not keys or any(
        k not in facts
        or facts[k].metric != k
        or facts[k].day != facts.day
        or facts[k].digest != facts.digest
        or facts[k].dates[-1] > facts.day
        for k in keys
    ):
        raise ValueError("段落与证据不匹配")
    return dict(role=role, text=text, refs=[facts[k].fact_id for k in dict.fromkeys(keys)])
