"""Lossless JSON tables for the reviewer's verified facts and ordered references."""
from collections import Counter
from itertools import groupby

from . import daily_review_sheet, daily_review_tables
from .common import checksum
from .daily_article import reader_sentences, reference_id
from .daily_review_tables import _short_refs


LEGEND = (
    "facts.tables 各表的 shared 属于该表每行，rows 按 columns 读，row 为全局行号。"
    "charts 和 evidence_index.fact_ids 中字符串是事实 id，整数指 row，"
    "{from,to} 指从 from 到 to 的连续行号（含首尾），按列出次序查，不按表序重排。"
    "charts 中无已核验行的引用是缺测位置，保留缺口，不补零。日期以 as_of 和 comparison 为准，勿从 id 推断。"
)


def _groups(facts):
    # Never sort rows. Only contiguous runs share a header, and a missing key
    # starts a new schema so that absence and an explicit null stay distinct.
    for _, same_keys in groupby(facts, key=tuple):
        short = []
        for _, run in groupby(same_keys, key=lambda f: f.get("scope")):
            group = list(run)
            if len(group) < 3:
                short.extend(group)
                continue
            if short:
                yield short
                short = []
            yield group
        if short:
            yield short


def _table(group, start):
    # Keep values and real counts together on each line, even when constant.
    shared = {}
    for key, value in group[0].items():
        metadata = key in ("scope", "unit", "scale", "as_of", "comparison", "status")
        if not metadata and not (key in ("numerator", "denominator") and value is None):
            continue
        if all(type(f[key]) is type(value) and f[key] == value for f in group):
            shared[key] = value
    columns = [key for key in group[0] if key not in shared]
    rows = [[i, *(f[k] for k in columns)] for i, f in enumerate(group, start)]
    return {"shared": shared, "columns": ["row", *columns], "rows": rows}


def _map_refs(material, convert):
    if "charts" in material:
        material["charts"] = {k: convert(ids) for k, ids in material["charts"].items()}
    if "evidence_index" in material:
        material["evidence_index"] = [
            item | {"fact_ids": convert(item["fact_ids"])} for item in material["evidence_index"]
        ]
    return material


def pack(material: dict) -> dict:
    """Pack only the evidence portion of critique_material, without mutating it."""
    facts = material.get("facts")
    if not isinstance(facts, list) or not facts:
        return material.copy()
    if any("row" in f or not isinstance(f.get("id"), str) for f in facts):
        return material.copy()
    tables = []
    positions = {}
    start = 1
    for group in _groups(facts):
        tables.append(_table(group, start))
        for i, fact in enumerate(group, start):
            positions[fact["id"]] = i
        start += len(group)
    packed = material | {"facts": {"tables": tables}}
    return _map_refs(packed, lambda ids: _short_refs(ids, positions))


def _locations(fields):
    starts, lines = {}, {}
    for key, text in fields.items():
        sentences = [match[0] for match in reader_sentences(text)]
        if len(sentences) < 2:
            continue
        # Extend repeated heads (especially dates), but bound the size of this
        # index. Even identical sentences retain distinct, explicit numbers.
        starts[key] = [s[:5] for s in sentences]
        counts = Counter(starts[key])
        lines[key] = {str(n): s[:16] if counts[s[:5]] > 1 else s[:5]
                      for n, s in enumerate(sentences, 1)}
    return starts, lines


def for_editor(material: dict) -> dict:
    """Number the existing cues and link readings to verified rows on the wire only."""
    packed = pack(material)
    display = packed.get("display", {})
    if "starts" not in display or not isinstance(packed.get("facts"), dict):
        return packed
    display = display.copy()
    starts, lines = _locations(material["fields"])
    if display.pop("starts") != starts:
        raise ValueError("审稿定位与本版原文不符")
    packed["display"] = display | {"lines": lines}
    rows = {f["id"]: i for i, f in enumerate(material["facts"], 1)}
    refs = {}
    for key, text in material["references"].items():
        number = rows.get(reference_id(key))
        refs[key] = [number, text] if number else text
    packed["references"] = refs
    return packed


def for_desk(material: dict) -> dict:
    """Do not dispatch if any reader sentence, authorization or evidence would be lost."""
    wire = daily_review_sheet.encode(daily_review_tables.compact(for_editor(material)))
    if checksum(unpack(wire)) != checksum(material):
        raise ValueError("审稿材料不能完整回放")
    return wire


def unpack(packed: dict) -> dict:
    """Expand the exact ordered evidence for local comparisons, including old flat inputs."""
    if "sheet" in packed:
        packed = daily_review_sheet.decode(packed)
        packed["display"]["lines"] = _locations(packed["fields"])[1]
        packed = daily_review_tables.expand(packed)
    if not isinstance(packed.get("facts"), dict):
        return packed.copy()
    facts = []
    ids = {}
    for table in packed["facts"]["tables"]:
        for row in table["rows"]:
            values = dict(zip(table["columns"], row, strict=True))
            number = values.pop("row")
            if number != len(facts) + 1 or values.keys() & table["shared"].keys():
                raise ValueError("审稿事实表行号或列名冲突")
            fact = table["shared"] | values
            facts.append(fact)
            ids[number] = fact["id"]

    def expand(refs):
        result = []
        for ref in refs:
            if isinstance(ref, dict):
                result.extend(ids[i] for i in range(ref["from"], ref["to"] + 1))
            else:
                result.append(ids[ref] if isinstance(ref, int) else ref)
        return result

    restored = _map_refs(packed | {"facts": facts}, expand)
    if "lines" in packed.get("display", {}):
        display = packed["display"].copy()
        starts, lines = _locations(packed["fields"])
        if display.pop("lines") != lines:
            raise ValueError("审稿定位与本版原文不符")
        display["starts"] = starts
        restored["display"] = display
        refs = {}
        for key, value in packed["references"].items():
            if isinstance(value, list):
                number, value = value
                if ids[number] != reference_id(key):
                    raise ValueError("审稿引用与事实行不符")
            refs[key] = value
        restored["references"] = refs
    return restored
