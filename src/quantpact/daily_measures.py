"""Input guards and aggregate wire format shared by the two local research engines."""
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction

from .common import checksum
from .daily_topics import SPECS
from .daily_types import Check, Fact, Series
from .market_rules import eligible


def window(issue, data):
    """Shared input validation only. Never use the latest date as a substitute."""
    if (data["source"] != "tushare.daily" or data["digest"] != issue.batch_digest
            or checksum({k: v for k, v in data.items() if k != "digest"}) != issue.batch_digest
            or issue.as_of not in data["days"]):
        raise ValueError("批次或截止日不符")
    empty = set(data.get("empty", ()))
    if empty.intersection(data["days"]) or any(date.fromisoformat(d).isoformat() != d
                                               for d in empty.union(data["days"])):
        raise ValueError("观测日期无效")
    dates = sorted(d for d in data["days"] if d <= issue.as_of)[-24:]
    days = {d: data["days"][d] for d in dates}
    for rows in days.values():
        if not rows:
            raise ValueError("观测为空")
        for code, row in rows.items():
            if (not eligible(code) or not isinstance(row, list) or len(row) != 3
                    or any(type(x) not in (str, int) for x in row)):
                raise ValueError("行情成员无效")
            try:
                p, r, t = map(Decimal, row)
            except InvalidOperation:
                raise ValueError("行情数值无效") from None
            if (not all(v.is_finite() and -100 <= v.as_tuple().exponent <= 50 for v in (p, r, t))
                    or min(p, r) <= 0 or max(p, r) >= Decimal("1e51") or not 0 <= t < 10**13):
                raise ValueError("行情数值无效")
    return days, empty


def _number(x):
    if x is None:
        return None
    if isinstance(x, Fraction):
        # The original counts accompany rates. Do not rank on this projection.
        with localcontext() as ctx:
            ctx.prec = 48
            x = Decimal(x.numerator) / x.denominator
    raw = format(x, "f") if isinstance(x, Decimal) else str(x)
    return raw.rstrip("0").rstrip(".") if "." in raw else raw


def dated(key, day, last):
    return key if day == last else key + "_" + day


_BOARD_IDS = {"沪市主板": "sh", "深市主板": "sz", "科创板": "star", "创业板": "growth"}
_BOARDS = {"board_returns": ("board_return", "等权涨跌幅"),
           "board_up_shares": ("board_up_share", "板内上涨占比")}


def _board_rows(key, facts):
    prefix, metric = _BOARDS[key]
    rank_prefix = "board_return_rank_" if key == "board_returns" else "board_up_rank_"
    ranks = {f.scope.removesuffix(metric+"排名"): f for k, f in facts.items() if k.startswith(rank_prefix)}
    if not 2 <= len(ranks) <= 4:
        raise ValueError("板块排名不完整")
    ids = []
    for i, (name, rank) in enumerate(sorted(ranks.items(), key=lambda kv: (int(kv[1].value), kv[0]))):
        suffix = rank.id.removeprefix(rank_prefix)
        field = prefix if i == 0 else prefix+"_"+suffix
        if name not in _BOARD_IDS or facts[field].scope != name+metric:
            raise ValueError("板块与名次不符")
        ids.append(field)
    return tuple(ids), ranks


class Book:
    """Wire format only. Each engine supplies its own counts, amounts, ordering and dates."""

    def __init__(self, issue, topic, percentage):
        self.percentage = percentage
        self.issue, self.topic = issue, topic
        self.end = issue.as_of
        self.facts, self.series, self.checks = {}, [], []
        spec = (topic.question, topic.required_facts, topic.contrast)
        self.supported = topic.id == topic.recipe and SPECS.get(topic.recipe) == spec

    def add(self, key, value, unit, scope, day=None, comparison=None, *, ratio=None):
        if key in self.facts:
            raise ValueError("事实编号重复")
        num, den = ratio or (None, None)
        self.facts[key] = Fact(
            id=key, value=_number(value), unit=unit, scale=2 if unit in ("%", "亿元", "个百分点") else 0,
            as_of=day or self.end, scope=scope, numerator=_number(num), denominator=_number(den),
            source="Tushare 沪深日线", comparison=comparison,
            status="verified" if value is not None else "missing",
        ).model_dump(mode="json")
        return key

    def rate(self, key, up, n, scope, day=None, comparison=None):
        return self.add(key, self.percentage(up, n), "%", scope, day, comparison,
                        ratio=(up, n))

    def line(self, key, label, ids):
        if ids:
            self.series.append(Series(id=key, label=label, fact_ids=tuple(ids)).model_dump(mode="json"))

    def note(self, key, detail):
        self.checks.append(Check(id=key, status="verified", detail=detail).model_dump(mode="json"))

    def joint(self, counts, prior=None):
        """Shared labels only. Never persist individual identifiers."""
        scope = {
            "both": "最近两次有效观测共同名单中两次均收涨",
            "gain": "最近两次有效观测共同名单中前次未收涨而末次收涨",
            "loss": "最近两次有效观测共同名单中前次收涨而末次未收涨",
            "size": "最近两次有效观测共同名单家数",
            "above": "末期收涨且站上均线",
            "below": "末期收涨且历史合格但未站上均线",
            "missing": "末期收涨且历史不足",
            "flat": "本期日行情样本中收盘等于前收盘",
            "cut_up": "中间档实际剔除者中末期收涨",
        }
        for key, value in counts.items():
            self.add("joint_"+key, value, "只", scope[key], comparison=None if key == "flat" else prior)

    def finish(self, ready=True):
        status = "ok" if ready else "missing"
        if not self.supported:
            status = "unsupported"
        if status == "ok":
            if any(self.facts[k]["status"] != "verified" for k in self.topic.required_facts):
                raise ValueError("主证据不完整")
            self.note("limits", "只描述已取得的沪深样本和所列观测，不能推断原因或预测后续。")
        return dict(issue=self.issue.model_dump(mode="json"), topic=self.topic.model_dump(mode="json"),
                    status=status, facts=self.facts, series=self.series, checks=self.checks)

    def cases(self, start, dates, criterion):
        result = "、".join(dates) or "未发现"
        self.note("counterexamples", f"{start} 至 {self.end}，{criterion}的日期为{result}。")

    def daily(self, records, *, volume=False):
        cash, shares = [], []
        for day, (up, n, amount) in records.items():
            shares.append(self.rate(dated("up_share", day, self.end), up, n, "当日沪深样本上涨占比", day))
            if volume:
                cash.append(self.add(dated("turnover", day, self.end), amount, "亿元", "当日沪深样本成交额", day))
        self.line("daily_cash", "逐日成交额", cash)
        self.line("daily_breadth", "逐日上涨占比", shares)

    def membership(self, day, old, n, entered, exited):
        for key, value, label in (("common_count", n, "两期共同样本"), ("entered", entered, "仅当期有记录"),
                                  ("exited", exited, "仅前期有记录")):
            self.add(dated(key, day, self.end), value, "只", label, day, old)

    def follow(self, start, events, observed, rises, falls, flat, label):
        for key, value, scope in (("events", events, label), ("observed", observed, "有下一期的事件"),
                                  ("rises", rises, "下一期上涨占比回升"), ("falls", falls, "下一期上涨占比回落"),
                                  ("flat", flat, "下一期上涨占比持平")):
            unit = "对" if key == "events" and self.topic.recipe == "volume_breadth" else "次"
            self.add(key, value, unit, scope, comparison=start)
        if observed:
            self.rate("rebound_share", rises, observed, "有后续事件中的上涨面回升比例", comparison=start)
        self.note("followup", "后续统计不计末期事件，过半持续性还排除跨已知空日的后续。")

    def common_pair(self, old, day, n, prev, now, before, after):
        key = dated("common_up_share", day, self.end)
        self.rate(key, now, n, "两期共同样本当期上涨占比", day, old)
        self.rate(dated("common_prior_share", day, self.end), prev, n, "两期共同样本前期上涨占比", old, day)
        self.add(dated("common_cash", day, self.end), after, "亿元", "共同样本当期成交额", day, old)
        self.add(dated("common_prior_cash", day, self.end), before, "亿元", "共同样本前期成交额", old, day)

    def volume(self, start, pairs, comparable, switched, opposite, common_events, widened, tied):
        for key, value, label in (("pairs", pairs, "相邻有效观测"), ("comparable", comparable, "有交集"),
                                  ("replacements", switched, "家数不变但成员更替"),
                                  ("opposite", len(opposite), "逐日与共同样本上涨面方向相反"),
                                  ("common_events", len(common_events), "共同样本放量且上涨面收窄"),
                                  ("both_up", widened, "逐日放量且上涨面扩大"),
                                  ("breadth_flat", tied, "逐日放量且上涨面不变")):
            self.add(key, value, "对", label, comparison=start)
        self.note("contrast", "逐日与共同样本上涨面方向相反的日期为" + ("、".join(opposite) or "未发现")
                  + "。共同样本放量且上涨面收窄的日期为" + ("、".join(common_events) or "未发现") + "。")
        self.line("common_breadth", "本对共同样本上涨占比", ["common_prior_share", "common_up_share"])
        self.line("common_turnover", "本对共同样本成交额", ["common_prior_cash", "common_cash"])
        self.line("historical_pairs", "逐日放量时上涨面变化", ["both_up", "breadth_flat", "events"])

    def turnover(self, old, n, tails, start, reversed_dates):
        ids, sizes = [], []
        for (name, label), (k, removed, rest, short) in zip(
                (("half", "0.5%"), ("one", "1%"), ("two", "2%")), tails, strict=True):
            scope = f"同向前{label}，并列全取" + ("，同向不足" if short else "")
            self.add("target_" + name, k, "只", scope + "预设家数", comparison=old)
            sizes.append(self.add("removed_" + name, removed, "只", scope + "实际剔除", comparison=old))
            self.rate("removed_share_" + name, removed, n, scope + "实际剔除占比", comparison=old)
            ids.append(self.add("rest_" + name, rest, "亿元", scope + "剩余净变化", comparison=old))
        self.line("tail_sensitivity", "剔除前后共同样本净变化", ["common_net", *ids])
        self.line("tail_sizes", "三档实际剔除家数", sizes)
        self.cases(start, reversed_dates, "剔除同向前1%后净变化反向")

    def ma(self, records, contrasts):
        shares, coverage = [], []
        for day, (start, above, n, below, missing, total) in records.items():
            for key, value, scope in (("ma_above", above, "严格站上未复权均线"),
                                      ("ma_eligible", n, "拥有完整二十期收盘"),
                                      ("ma_not_above", below, "合格但未站上"),
                                      ("ma_missing", missing, "历史不足"), ("stock_count", total, "当日沪深样本")):
                self.add(dated(key, day, self.end), value, "只", scope, day, start)
            key = "previous_ma_share" if len(records) > 1 and day == list(records)[-2] else dated("ma_share", day, self.end)
            shares.append(self.rate(key, above, n, "合格样本站上均线占比", day, start))
            coverage.append(self.rate(dated("coverage", day, self.end), n, total, "均线历史合格率", day, start))
        self.line("eligibility_partition", "均线样本分组", ["ma_above", "ma_not_above", "ma_missing"])
        self.line("denominators", "均线与当日涨跌分母", ["ma_eligible", "stock_count"])
        self.line("ma_and_daily", "站上均线与当日上涨占比", ["ma_share", "up_share"])
        if len(records) > 1:
            self.line("ma_history", "站上均线占比", shares)
            self.line("coverage_history", "历史合格率", coverage)
        self.cases(next(iter(records)), contrasts, "均线站上与当日上涨是否过半的答案不同")
        self.note("contrast", "未复权收盘等于均线计入合格未站上。两项占比分母分别计算，不能直接相减解释原因。")

    def boards(self, by_return, by_up, spreads, different):
        for prefix, ordered, label in (("board_return", by_return, "等权涨跌幅"),
                                       ("board_up_share", by_up, "板内上涨占比")):
            ids = []
            for i, (name, score, num, n, rank) in enumerate(ordered):
                suffix = _BOARD_IDS[name]
                key = prefix if not i else prefix + "_" + suffix
                ids.append(self.add(key, score, "%", name + label, ratio=(num, n)))
                metric = "board_return" if prefix == "board_return" else "board_up"
                self.add(metric + "_rank_" + suffix, rank, "名", name + label + "排名")
            self.line(prefix + "s", label, ids)
        ids = [self.add(dated("spread", d, self.end), v, "个百分点", "相同板块集合等权涨跌幅极差", d)
               for d, v in spreads.items()]
        self.line("board_spread", "板块等权涨跌幅极差", ids)
        self.cases(next(iter(spreads)), different, "同组板块两种第一名集合不一致")
        self.note("contrast", "按未舍入值并列排名，平盘计入分母。板块等权涨跌幅不代表指数贡献。")

    def streak(self, start, length, since, breaks, switched, first, last, stats, common, failures):
        self.add("streak", length, "期", "截至本期连续严格过半观测", comparison=since)
        self.add("gaps", breaks, "次", "包含已知空日的相邻观测", comparison=start)
        self.add("replacements", switched, "对", "家数不变但成员更替", comparison=start)
        for key, (left, right, m, n), label in (("first_half_share", first, "前段"), ("last_half_share", last, "后段")):
            self.rate(key, m, n, label + "严格过半期数占比", right, left)
        for key, share, label in zip(("window_min", "window_median", "window_max"), stats,
                                     ("最低", "中位", "最高"), strict=True):
            self.add(key, share, "%", "窗口上涨占比" + label, comparison=start)
        self.rate("common_up_share", *common, "最近两期共同样本当期上涨占比", comparison=self.facts["common_count"]["comparison"])
        self.line("first_half_comparison", "前后两段过半频率", ["first_half_share", "last_half_share"])
        self.line("breadth_range", "逐日上涨占比分布", ["window_min", "window_median", "window_max"])
        self.line("membership_contrast", "当期全样本与共同样本上涨占比", ["up_share", "common_up_share"])
        self.cases(start, failures, "上涨过半后下一期未过半的触发")
        self.note("contrast", "按有效观测计，前段取一半向下取整。恰好一半或已知空日打断连续性。")
