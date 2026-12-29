"""Build and verify a reader document against one immutable analysis, never browser-supplied facts."""

import re
from copy import deepcopy
from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import editorial, editorial_draft, story_charts
from .editorial import TOKEN
from .breadth_insights import INPUTS
from .common import checksum
from .history_article import build_issue


NUMBER = re.compile(r"(?<![A-Za-z])[-+−]?\d+(?:\.\d+)?(?:%|个百分点|亿元|只|家|期|次)?")
MANUAL = re.compile(
    r"\d|百分之|[零〇一二两三四五六七八九十百千万亿数壹贰叁肆伍陆柒捌玖拾佰仟]+(?:点[零一二三四五六七八九十]+)?(?:多|余|来|几)?(?:只|倍|成|元|个百分点|家|%|％|万|亿|个基点|点)"
)
NOTICE = "仅供本机审校 · 未核实公开传播权 · 不构成投资建议"
SOURCE = "数据来源为 Tushare Pro daily，仅统计沪深 A 股实际返回日线。涨跌按参考昨收计算，未涨包含平盘。缺失记录不代表停牌。"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Block(Strict):
    kind: Literal["paragraph", "heading", "quote", "chart", "table"]
    text: str = Field(default="", max_length=4000)
    chart: str = Field(default="", max_length=40)
    caption: str = Field(default="", max_length=150)
    color: Literal["auto", "red", "blue", "green"] = "auto"
    hide: list[int] = Field(default_factory=list, max_length=100)
    role: str = Field(default="", max_length=32)


class Document(Strict):
    schema_id: Literal["article26"]
    title: str = Field(max_length=240)
    theme: Literal["clean", "ink", "light"]
    blocks: list[Block] = Field(max_length=80)
    assisted: list[Literal["rewrite", "intro", "ending", "shorten", "title"]] = Field(
        default_factory=list, max_length=5
    )
    memo: str = Field(default="", max_length=1000)
    basis: str = Field(pattern=r"^[0-9a-f]{64}$")
    mode: Literal["", "brief", "deep"] = ""
    angle: Literal["", "other"] = ""
    cut: Literal["", "main", "half", "double"] = ""
    group: Literal["", "new", "held", "lost", "neither"] = ""
    band: Literal["", "low", "mid", "high"] = ""


def validate(data):
    d = Document.model_validate(data)
    if (
        sum(b.kind in ("chart", "table") for b in d.blocks) > 8
        or len(d.model_dump_json()) > 90000
    ):
        raise ValueError("单篇最多八幅图表，请精简文章。")
    if "\\u0000" in d.model_dump_json() or any(c in d.title for c in "\n\r"):
        raise ValueError("请检查标题和正文格式。")
    return d.model_dump(exclude_defaults=True)


def reference(f):
    return dict(asdict(f), raw=str(f.raw) if f.raw is not None else None)


def basis(summary, item, settings, *, legacy=False):
    from .figures import catalog

    options = {
        k: settings.get(k, "") for k in ("mode", "angle", "cut", "group", "band")
    }
    result = build_issue(summary, summary["decision"], dict(options, topic=item["key"]))
    from .cross_section import precise_view

    facts = precise_view(summary)["facts"]
    charts = catalog(summary, result)
    refs = {
        k: reference(f)
        for k, f in facts.items()
        if not f.reason and f.dates[-1] <= facts.day
    }
    for offset, label in enumerate(("本期", "上期", "再前一期"), 1):
        if len(facts.dates) < offset:
            break
        day = facts.dates[-offset]
        anchor = facts["ratio." + day]
        key = f"date.{offset}"
        refs[key] = dict(
            display=day, formula=label + "观测日", scope="日线日期", dates=[day],
            denominator=None, fact_id=key + "." + anchor.fact_id,
            evidence=[anchor.fact_id], source=facts.source, digest=facts.digest,
        )
    for key, inputs in INPUTS.items():
        if key not in refs:
            continue
        window = facts.dates[-3:] if key == "cohort.gap" else facts.dates[-2:]
        expected = (facts.digest, facts.day, facts.source, window)
        for k in (key, *inputs):
            if k not in refs or (facts[k].digest, facts[k].day, facts[k].source, facts[k].dates) != expected:
                raise ValueError("派生指标的引用批次或日期不一致")
        refs[key]["evidence"] = [facts[k].fact_id for k in inputs]
    if "cohort.gap" in refs:
        gap = facts["cohort.gap"]
        refs["cohort.distance"] = dict(
            refs["cohort.gap"], fact_id="abs." + gap.fact_id, metric="cohort.distance",
            display=gap.display.lstrip("+-−"), raw=str(abs(gap.raw)),
            formula="两组续涨率差的绝对值", evidence=[gap.fact_id],
        )
    charts.update(story_charts.catalog(refs, facts.dates, facts.digest, facts.source))
    insights = summary.get("breadth_insights", []) if item["key"] == "breadth" else []
    index = {f.fact_id: k for k, f in facts.items()}
    relevant = list(
        dict.fromkeys(
            [k for card in insights for k in card["keys"]]
            + item["keys"]
            + [index[r] for c in result["sections"] for r in c["refs"] if r in index]
        )
    )

    # Numeric literals from the verified outline (dates, cut-offs, derived counts) stay
    # traceable even when several independent metrics have the same displayed value.
    def bind(text, section):
        ids = section.get("refs", [])

        def mark(match):
            value = match[0]
            exact = [
                index[i]
                for i in ids
                if i in index
                and index[i] in refs
                and facts[index[i]].display == value
                and facts[index[i]].unit
            ]
            if len(exact) == 1:
                return "{{" + exact[0] + "}}"
            key = "outline." + checksum([value, text, ids])[:20]
            refs[key] = dict(
                display=value,
                formula=text,
                scope="原文数字",
                dates=[facts.day],
                denominator=None,
                fact_id=key,
                evidence=ids,
                source=facts.source,
                digest=facts.digest,
            )
            return "{{" + key + "}}"

        return NUMBER.sub(mark, text)

    blocks = []
    title_options = [
        bind(t, dict(refs=result.get("title_refs", []))) for t in result["titles"]
    ]

    def add(kind, text, role):
        blocks.append(dict(kind=kind, text=text, role=role))

    intros = {
        "volume": "成交额的变化，集中在少数股票上，还是分散在更多股票里？",
        "board": "市场的涨跌分布变了，哪些板块对整体影响更大？",
        "breadth": "今天上涨的股票里，有多少延续了上一次的涨势？",
        "history": "把股票按此前上涨的次数分组，看看这次谁在转涨，谁在退出。",
    }
    add("paragraph", intros[item["key"]], "intro")
    if "common2" in refs and item["key"] != "history":
        add(
            "paragraph",
            "比较相邻两期收盘表现时，两期都有日线记录的股票共 {{common2}}。",
            "context",
        )
    sections = {
        c.get("role", fallback): c
        for fallback, c in zip(
            ("answer", "support", "check", "limit", "next"), result["sections"]
        )
    }
    if "role" not in result["sections"][0]:
        sections["limit"] = dict(text=item["limit"], refs=[])
    headings = [
        line[3:]
        for line in result["blocks"]
        if line.startswith("## ") and line != "## 数据范围与复核"
    ]
    for role in ("answer", "support", "check", "limit"):
        if role not in sections or (
            result["mode"] == "brief" and role in ("support", "check")
        ):
            continue
        section = sections[role]
        if role in ("support", "check") and headings:
            add("heading", bind(headings.pop(0), section), role + "Title")
        add("paragraph", bind(section["text"], section), role)
        if role == "answer" and charts:
            blocks.append(dict(kind="chart", chart=next(iter(charts)), role="figure"))
    add("paragraph", "", "notes")
    add(
        "paragraph",
        bind(sections["next"]["text"], sections["next"]) if "next" in sections else "",
        "ending",
    )
    plans = editorial.plans(summary)
    plan = next(p for p in plans if p["topic"] == item["key"])
    planned = not legacy and not any(options.values())
    if planned:
        title_options, blocks = editorial_draft.compose(summary, plan, charts)
    # Planning is a proposal. The source binding stays compatible with earlier
    # documents and their editable blocks, never a hash of the generated prose.
    signature = checksum(
        [
            result["text"],
            summary["digest"],
            summary.get("tracked"),
            summary.get("audit_warning"),
            options,
        ]
    )
    doc = validate(
        dict(
            schema_id="article26",
            title=title_options[0],
            theme="clean",
            blocks=blocks,
            basis=signature,
            **options,
        )
    )
    evidence = [
        dict(
            role=k,
            text=c["text"],
            keys=[index[i] for i in c.get("refs", []) if i in index],
        )
        for k, c in sections.items()
    ]
    previous = [
        r.get("anchor", "") + " " + r.get("label", "待复核")
        for r in summary.get("tracked", [])
    ]
    return dict(
        doc=doc,
        refs=refs,
        charts=charts,
        relevant=relevant,
        titles=title_options,
        plans=plans,
        plan=plan,
        planned=planned,
        editor=editorial.editor_note(plan, [
            TOKEN.sub(lambda m: refs[m[1]]["display"], t) for t in title_options
        ]),
        evidence=insights + evidence,
        previous=previous,
        original=result,
        warning=summary.get("audit_warning", ""),
    )


def convert(seed, legacy):
    doc = deepcopy(seed["doc"])
    if legacy.get("title"):
        doc["title"] = next(
            (
                t
                for t, raw in zip(seed["titles"], seed["original"]["titles"])
                if raw == legacy["title"]
            ),
            legacy["title"],
        )
    for block in doc["blocks"]:
        role = block.get("role")
        if role in ("intro", "notes", "ending") and legacy.get(role):
            block["text"] = legacy[role]
    if legacy.get("order") == "check":
        body = doc["blocks"]
        support = [b for b in body if b.get("role", "").startswith("support")]
        check = [b for b in body if b.get("role", "").startswith("check")]
        if support and check:
            body[body.index(support[0]) : body.index(check[-1]) + 1] = check + support
    if legacy.get("extra"):
        doc["blocks"].insert(1, dict(kind="quote", text="{{" + legacy["extra"] + "}}"))
    doc["memo"] = legacy.get("rationale", "")
    return validate(doc)


def render(data, seed, day):
    from . import publication

    used, pending, blocks, denominators = {}, [], [], set()
    if data["basis"] != seed["doc"]["basis"]:
        pending.append("研究依据已变化，请对比新初稿并重新选用依据")
    refs = seed["refs"]

    def resolve(raw, label):
        plain = TOKEN.sub("", raw)
        if MANUAL.search("".join(plain.split())) or re.search(
            r"[{}]|需重新引用", plain
        ):
            pending.append(label + "含手填数字或失效引用")

        def substitute(m):
            k = m[1]
            f = refs.get(k)
            if not f:
                pending.append(label + "的引用不可用")
                return "〔需重新引用〕"
            used[k] = f
            if f.get("denominator"):
                denominators.add(f["denominator"])
            value = f["display"]
            prefix = raw[: m.start()].rstrip()
            if value.startswith(("-", "−", "+")) and prefix.endswith(
                (
                    "增",
                    "减",
                    "上升",
                    "下降",
                    "增加",
                    "减少",
                    "增加了",
                    "减少了",
                    "下跌",
                    "上涨",
                    "回落",
                    "增长",
                )
            ):
                pending.append(label + "的方向和正负号需核对，请改用“净变化为”")
            return value

        return TOKEN.sub(substitute, raw).strip()

    title = resolve(data["title"], "标题")
    if not title or len(title) > 80:
        pending.append("标题需要 1 至 80 字")
    for i, b in enumerate(data["blocks"], 1):
        label = f"第 {i} 段"
        text = resolve(b.get("text", ""), label)
        if b["kind"] in ("chart", "table"):
            chart = _reader_chart(seed, b, text, label, resolve, pending)
            if chart is None:
                continue
            if chart.get("story"):
                story_charts.verify(chart, refs, day)
                if b["kind"] == "chart":
                    chart["number"] = 1 + sum(block["kind"] == "chart" for block in blocks)
            for k in chart.get("keys", []):
                if k in refs:
                    used[k] = refs[k]
            blocks.append(dict(kind=b["kind"], chart=chart))
        elif text:
            blocks.append(dict(kind=b["kind"], text=text))
    if not any(b["kind"] == "paragraph" for b in blocks):
        pending.append("请补充正文")
    source = SOURCE + (" " + seed["warning"] if seed["warning"] else "")
    doc = dict(title=title, day=day, theme=data["theme"], blocks=blocks, source=source)
    illustrated = (data["title"] == seed["titles"][0]
                   and "{{breadth.new_share}}" in data["title"])
    doc["cover"] = story_charts.cover(doc, illustrated)
    reader = publication.markdown(doc)
    inspection = story_charts.inspection(doc)
    private_notes = "\n\n".join(publication.literal(line) for line in inspection.split("\n\n"))
    audit = _audit_notes(seed, used) + "\n\n### 图表核验\n\n" + private_notes
    return dict(
        doc=doc,
        reader=reader,
        inspection=inspection,
        editor=seed["editor"],
        audit=reader.rstrip() + "\n\n" + audit + "\n",
        used=used,
        pending=list(dict.fromkeys(pending)),
        denominators=sorted(denominators),
    )


def _reader_chart(seed, b, text, label, resolve, pending):
    chart = seed["charts"].get(b.get("chart"))
    if not chart:
        pending.append(label + "图表缺失")
        return None
    chart = dict(chart)
    if chart.get("story"):
        if text or b.get("caption") or b.get("hide") or b.get("color", "auto") != "auto":
            pending.append(label + "叙事图需保留完整分组、标题、图注和配色，请重新选择图表")
        return chart
    if text:
        chart["title"] = text
    if len(chart["title"]) > 80:
        pending.append(label + "图题过长")
    if b.get("caption"):
        chart["caption"] = resolve(b["caption"], label + "图注")
    if len(chart["caption"]) > 150:
        pending.append(label + "图注过长")
    hide = set(b.get("hide", []))
    valid = set(range(len(chart["rows"])))
    if not hide < valid:
        pending.append(label + "至少保留一行有效数据")
        return None
    for k in ("rows", "values"):
        if chart.get(k):
            chart[k] = [v for j, v in enumerate(chart[k]) if j not in hide]
    chart["color"] = b.get("color", "auto")
    return chart


def _audit_notes(seed, used):
    from . import publication

    refs = seed["refs"]
    original = seed["original"]["text"].partition("## 数据范围与复核")[2]
    evidence = ["## 数据范围与复核", original.strip(), "### 本稿引用"]
    index = {f["fact_id"]: k for k, f in refs.items()}
    pending = list(used.values())
    while pending:
        for fact_id in pending.pop().get("evidence", []):
            key = index.get(fact_id)
            if key is not None and key not in used:
                used[key] = refs[key]
                pending.append(refs[key])
    for key, f in used.items():
        origin = "、".join(f.get("evidence", []))
        value = (
            f"未舍入 {f['raw']} {f.get('unit', '')} · 分母 {f.get('denominator')}"
            if f.get("raw") is not None
            else "原句依据 " + origin
        )
        if f.get("numerator") is not None:
            value += f" · 分子 {f['numerator']}"
        if key in INPUTS or key == "cohort.distance":
            value += " · 计算依据 " + origin
        evidence.append(
            publication.literal(
                f"{key} · {f['scope']} · {f['formula']} · {f['display']} · {value} · {f['fact_id']}"
            )
        )
    return "\n\n".join(evidence)
