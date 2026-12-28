"""Reversible, row-addressed series for the Column editor's for_editor payload."""
from itertools import groupby

from .daily_article import reference_id


LEGEND = (
    "facts.tables 按 columns 读 rows，shared 适用全表。row、charts、fact_ids、refs 中数字为全局行号，"
    "按原序读。[7,10] 只取两行，[[7,10]] 取第7至10行。row 单元格内数对也是闭区间，区间内各行共用该组值。charts 字符串为缺测，勿补零。"
    "表级 as_of、comparison 引 facts.dates，按展开的行对齐。表级 id 属首行，后续加下划线和 suffix 指定列的日期。勿从 id 推断观测日。"
)


def _short_refs(ids, positions):
    # Leave small lookups readable. An unknown id (e.g. a chart gap) breaks a run.
    if len(ids) < 6 or sum(len(key) for key in ids if key in positions) < 96:
        return ids
    return list(_runs([positions.get(key, key) for key in ids], legacy=True))


def _positions(tables, references):
    positions = {}
    for table in tables:
        cols = table["columns"]
        if (cols[:1] != ["row"] or "id" not in cols or len(set(cols)) != len(cols)
                or table["shared"].keys() & set(cols)):
            raise ValueError("审稿事实列冲突")
        id_index = cols.index("id")
        for row in table["rows"]:
            if len(row) != len(cols):
                raise ValueError("审稿事实列数不符")
            number, key = row[0], row[id_index]
            if (type(number) is not int or number != len(positions) + 1
                    or not isinstance(key, str) or key in positions):
                raise ValueError("审稿事实行号或编号冲突")
            positions[key] = number
    for key, value in references.items():
        if isinstance(value, list):
            number, _ = value
            if type(number) is not int or number != positions.get(reference_id(key)):
                raise ValueError("审稿引用与事实行不符")
    return positions


def _runs(items, *, legacy=False):
    # Only collapse consecutive row numbers, preserving repeats and reverse order.
    i = 0
    while i < len(items):
        first = items[i]
        end = i + 1
        if isinstance(first, int):
            while end < len(items) and items[end] == first + end - i:
                end += 1
        if end - i >= (6 if legacy else 3):
            last = items[end - 1]
            yield {"from": first, "to": last} if legacy else [first, last]
        else:
            yield from items[i:end]
        i = end


def _interval(pair, limit, *, absolute=True):
    first, last = pair
    if (type(first) is not int or type(last) is not int or not 1 <= first <= last
            or (last if absolute else last - first + 1) > limit):
        raise ValueError("审稿行号越界")
    return range(first, last + 1)


def _map_refs(data, tables, *, restore):
    positions = _positions(tables, data.get("references", {}))
    ids = {i: key for key, i in positions.items()}

    def convert(refs, *, calculation=False):
        result = []
        for ref in refs:
            if isinstance(ref, str):
                result.append(positions.get(ref, ref))
            elif type(ref) is int and ref in ids:
                result.append(ref)
            elif restore and isinstance(ref, list):
                result.extend(_interval(ref, len(ids)))
            elif not restore and isinstance(ref, dict) and ref.keys() == {"from", "to"}:
                result.extend(_interval((ref["from"], ref["to"]), len(ids)))
            else:
                raise ValueError("审稿引用与事实表不符")
        if not restore:
            return list(_runs(result))
        keys = [ids.get(i, i) for i in result]
        # Reproduce the old wire's mix of literal ids, rows and {from,to}.
        return keys if calculation else _short_refs(keys, positions)

    output = data.copy()
    if "charts" in data:
        output["charts"] = {k: convert(v) for k, v in data["charts"].items()}
    if "evidence_index" in data:
        output["evidence_index"] = [v | {"fact_ids": convert(v["fact_ids"])} for v in data["evidence_index"]]
    if "calculations" in data:
        output["calculations"] = {k: v | {"refs": convert(v["refs"], calculation=True)}
                                  for k, v in data["calculations"].items()}
    return output


def _series(table, dates):
    rows, cols = table["rows"], table["columns"]
    if len(rows) < 3 or cols[:4] != ["row", "id", "value", "as_of"]:
        return table
    pair = cols[-1] == "comparison"
    counts = cols[4:-1] if pair else cols[4:]
    if counts and counts != ["numerator", "denominator"]:
        return table
    # Prior-day facts may use the *other* date in their id. Only omit literal
    # ids when the same exact rule reproduces every one of them.
    base = rows[0][1]
    axes = {"as_of": [r[3] for r in rows]}
    if pair:
        axes["comparison"] = [r[-1] for r in rows]
    if any(not isinstance(d, str) for axis in axes.values() for d in axis):
        return table
    suffix = next((key for key, axis in axes.items() if all(
        r[1] == base + "_" + d for r, d in zip(rows[1:], axis[1:])
    )), None)
    if suffix is None:
        return table
    values = [[r[2], *r[4:4 + len(counts)]] for r in rows]
    if any(v is not None and not isinstance(v, str) for row in values for v in row):
        return table
    result = {"id": base, "suffix": suffix, "shared": table["shared"]}
    for name, axis in axes.items():
        label = next((k for k, v in dates.items() if v == axis), f"D{len(dates) + 1}")
        dates[label] = axis
        result[name] = label
    lines = []
    for value, run in groupby(enumerate(values, rows[0][0]), key=lambda item: item[1]):
        numbers = [i for i, _ in run]
        lines.append([numbers[0] if len(numbers) == 1 else [numbers[0], numbers[-1]], *value])
    return result | {"columns": ["row", "value", *counts], "rows": lines}


def _restore(table, dates):
    if "id" not in table:
        return table
    axes = {k: dates.get(table[k]) for k in ("as_of", "comparison") if k in table}
    if table["columns"] not in (["row", "value"], ["row", "value", "numerator", "denominator"]):
        raise ValueError("审稿序列表列名不符")
    if (not axes.get("as_of") or table["suffix"] not in axes
            or any(not isinstance(axis, list) or len(axis) != len(axes["as_of"]) for axis in axes.values())
            or any(not isinstance(d, str) for axis in axes.values() for d in axis)):
        raise ValueError("审稿事实日期列不符")
    cols = ["row", "id", "value", "as_of", *table["columns"][2:]]
    if "comparison" in axes:
        cols.append("comparison")
    rows = []
    size = len(axes["as_of"])
    for number, value, *counts in table["rows"]:
        numbers = _interval(number, size, absolute=False) if isinstance(number, list) else [number]
        for n in numbers:
            i = len(rows)
            if i >= size:
                raise ValueError("审稿事实日期不足")
            key = table["id"]
            if i:
                key += "_" + axes[table["suffix"]][i]
            row = [n, key, value, axes["as_of"][i], *counts]
            if "comparison" in axes:
                row.append(axes["comparison"][i])
            rows.append(row)
    if len(rows) != size:
        raise ValueError("审稿事实日期多余")
    return {"shared": table["shared"], "columns": cols, "rows": rows}


def compact(data: dict) -> dict:
    """Factor exact series and resolve ordered lookups in for_editor output."""
    if not isinstance(data.get("facts"), dict):
        return data.copy()
    tables = data["facts"]["tables"]
    output = _map_refs(data, tables, restore=False)
    dates = {}
    output["facts"] = {"dates": dates, "tables": [_series(table, dates) for table in tables]}
    return output


def expand(data: dict) -> dict:
    """Recover for_editor output, keeping the original table boundaries and ids."""
    facts = data.get("facts")
    if not isinstance(facts, dict):
        return data.copy()
    tables = [_restore(table, facts["dates"]) for table in facts["tables"]]
    return _map_refs(data, tables, restore=True) | {"facts": {"tables": tables}}
