"""Reader-visible chart evidence reconstructed from the bound, unpacked review.

This is a view of existing evidence, never an alternate source of facts or a
verdict. In particular, section boundaries and verification are not PNG text.
"""
from types import SimpleNamespace

from . import daily_chart_scope as scope
from . import daily_flow as flow
from . import daily_images as art
from .daily_values import fact_text


def _axis(key, rows, facts):
    if key in art._LINES:
        _, label, unit = art._LINES[key]
    elif key in art._BOARDS:
        label, unit = art._BOARDS[key][1], "%"
    elif key in art._ROWS:
        label, unit = art._ROWS[key][:2]
    else:
        raise ValueError("图示口径未知")
    if not rows or rows[-1] is None or (key not in art._LINES and None in rows):
        raise ValueError("图示样本不符")
    if any(row.unit != unit for row in rows if row is not None):
        raise ValueError("图示单位不符")
    if key in ("tail_sizes", "tail_sensitivity"):
        count = facts["common_count"]
        if count.unit != "只":
            raise ValueError("共同样本单位不符")
        if key == "tail_sizes":
            return f"两期共同样本 {fact_text(count)}，预设（只），实际剔除（只）"
        return f"共同样本 {fact_text(count)}，净变化 / 亿元"
    return f"{label} / {unit}"


def witnesses(material) -> dict:
    """Mirror the renderer without substituting a later observation for a gap."""
    facts = {f["id"]: SimpleNamespace(**f) for f in material["facts"] if f["status"] == "verified"}
    if len(facts) != len(material["facts"]):
        raise ValueError("图示核验需要唯一的已核事实")
    evidence = SimpleNamespace(issue=SimpleNamespace(as_of=material["as_of"]))
    result = {}
    for role, section in zip(material["blocks"], material["evidence_index"], strict=True):
        axes = []
        period = None
        series = material["plots"][role]
        for i, key in enumerate(series):
            if key not in material["charts"]:
                raise ValueError("图示口径缺失")
            rows = [facts.get(k) for k in material["charts"][key]]
            axes.append(_axis(key, rows, facts))
            # Unverified points are absent from review facts. The PNG period
            # starts at the first plotted point, even when it is a gap.
            if i == 0 and rows[0] is not None:
                period = art._period(key, rows, evidence)
        if not axes:
            raise ValueError("图示序列为空")
        title = material["fields"][f"chart.{role}.title"]
        spec = SimpleNamespace(series_ids=series, title=title)
        if scope.active(spec):
            note = "".join(scope.footer(spec, facts, material["charts"]))
        elif flow.active(spec):
            axes, note = list(flow.COLUMNS), flow.NOTE
        else:
            note = art._NOTES.get(series[0], art._MA_NOTE)
        result[role] = dict(title=title, period=period, axes=axes, note=note,
                            boundary=section["boundary"])
    return result


def guidance(desk) -> str:
    task = {
        "facts": "逐项核算日期、单位、分母、方向及阈值。声称最少时，验算该数和少一个的结果。",
        "editor": "逐句核标题承诺、论证深度、图文分工、指代及衔接。查无依据的因果、立场和预测。",
    }.get(desk, "逐项回查争议原句和相反证据，不按票数裁定。证据不足不能判为已解决。")
    if desk in ("facts", "editor"):
        task += ("跨职责发现的问题照报。反例与重复异议另附 basis 字符串，"
                 "前者写一个满足前提却推翻结论的具体情形，后者写删去会损失什么，若无则写无。")
    return (task + "覆盖全部字段，固定句也要查。"
            "反例须满足原句全部前提仍推翻结论。区分实测、假设和追问，核查隐含前提与边界。"
            "判重复先配对比对象、条件、结论，再试删。核查有无独有读数、推导或读图用途，也查局部复述。"
            "图题连同图内日期period、指标单位axes和脚注note独立核对。留意范围遗漏、冲突和外推，图外文字不能补救。"
            "period为null时起点未核明。boundary是本节证据边界，verification是核算路径，均非图中文字，须据原始事实复核。")


def crosscheck():
    return ("rendered 按实图顺序列标注。横条逐行从上往下读，数值为零仍占原行；先定位行名和列名，再验事实。"
            "区分图中可见、正文解释和读者能推导的内容，图题、图注仍须核查。"
            "experiments 是限定条件下的核算，与原文对照，不能当作原文已写明的条件。"
            "反例要明确保持了哪些条件、改变了什么、结论如何被推翻。若有歧义说明两种读法。"
            "每条异议请附 basis，用简短中文写出可复核的证据、缺口或删句损失。不要在无异议时添加字段。")
