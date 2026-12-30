"""An allowlisted public view rebuilt from dated summary observations, never private prose."""
from decimal import Decimal
from fractions import Fraction
from itertools import groupby, pairwise
from statistics import median

from .research_audit import audit

SUBJECTS = {
    "volume_breadth": "成交额上升、上涨占比下降",
    "both_up": "成交额与上涨占比同时上升",
    "majority": "上涨家数严格过半",
    "turnover_median": "成交额高于窗口中位数",
    "volume_up": "成交额高于上一观测",
}


def _flags(rows, subject):
    if subject == "turnover_median":
        values = [Decimal(r["turnover"]) for r in rows]
        mid = median(values)
        return [v > mid for v in values]
    if subject == "majority":
        return [2*r["up_count"] > r["stock_count"] for r in rows]

    def share(row):
        return Fraction(row["up_count"], row["stock_count"])

    return [Decimal(b["turnover"]) > Decimal(a["turnover"]) and
            (subject == "volume_up" or (share(b) < share(a) if subject == "volume_breadth" else share(b) > share(a)))
            for a, b in pairwise(rows)]


def project(record, subject, use, synthetic):
    meta = record.snapshot["manifest"]
    rows = record.snapshot["rows"]
    dates = [r["date"] for r in rows]
    if not dates or dates != meta["dates"] or dates[-1] != meta["as_of"]:
        raise PermissionError
    flags = _flags(rows, subject)
    if not flags:
        raise PermissionError
    days = dates[-len(flags):]
    hits = [d for d, hit in zip(days, flags, strict=True) if hit]
    segments = [list(g) for yes, g in groupby(zip(days, flags, strict=True), key=lambda x: x[1]) if yes]
    starts = [group[0][0] for group in segments]
    expected = dict(metrics=dict(events=len(hits), count=len(starts), change=len(hits)-len(starts)), dates=starts)
    # Bound the entire result, not a single coincidentally correct count.
    if record.result["result"] != expected:
        facts = audit(record)
        if facts.get("topic") != subject or facts["status"] != "corroborated":
            raise PermissionError
    subject_text = SUBJECTS[subject]
    unit = "期" if len(days) == len(rows) else "对"
    scope = (f"{dates[0]} 至 {dates[-1]}，沪深逐日实际样本，共 {len(rows)} 期。"
             f"上涨占比按各期上涨家数除以当期样本家数。按有效观测相邻，空白日不补值。")
    if meta["missing_dates"]:
        scope += "空白日期为" + "、".join(meta["missing_dates"]) + "。"
    if meta["warnings"]:
        scope += "该窗口有修订提示，按本版快照复核。"
    repeat = len(hits) - len(starts)
    counter = next((g[1][0] for g in segments if len(g) > 1), None)
    example = (f"例如 {counter} 紧接着上一次触发，按段计就不会多算一段。"
               if counter else "这个窗口没有相邻的重复触发。")
    sentence = (f"{len(flags)} {unit}可比较观测中，{subject_text}共 {len(hits)} 次。"
                f"把相邻触发合并，只剩 {len(starts)} 段，少计 {repeat} 次。")
    chart = [{"label": "每段首次", "value": len(starts)}, {"label": "段内重复", "value": repeat}]
    return dict(title=f"{subject_text}，逐次看和合并看差多少？", as_of=dates[-1],
                synthetic=synthetic, use=use, scope=scope, sentence=sentence, chart=chart,
                counterexample=example, limits="样本成员可能变化。相邻观测未必是连续交易日，分段也不等于独立试验。"
                "结果只描述该窗口，不能证明交易动机、因果或未来收益。")


def reader(item):
    mode = "历史专题" if item["use"] == "historical" else "当期观察"
    label = ("合成演练 · " if item["synthetic"] else "") + mode
    rows = [f"| {p['label']} | {p['value']} |" for p in item["chart"]]
    return "\n".join([f"# {item['title']}", "", f"{label} · 截至 {item['as_of']} · 成果第 {item['version']} 版",
                      "", item["sentence"], "", "| 触发类型 | 次数 |", "|---|---:|", *rows,
                      "", item["counterexample"], "", item["scope"], "", item["limits"], ""])
