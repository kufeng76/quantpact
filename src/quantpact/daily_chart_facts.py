"""Rebuild the labels actually painted on each chart from its bound review material.

Ranked rows are ordered top to bottom and their cells left to right. A trend
shows ticks and its endpoint, not the intermediate values retained in facts.
"""
from datetime import date
from decimal import DecimalException
from types import SimpleNamespace

from . import daily_chart_scope as scope, daily_variants
from . import daily_flow as flow
from . import daily_images as art
from .common import checksum
from .daily_evidence import _check_ma, _check_measure, _facts, _series
from .daily_layout import geometry
from .daily_reading import figures, method
from .daily_types import Fact


def _require(ok):
    if not ok:
        raise ValueError("送审图位、标签或读数与原始证据不符")


def _trend_with_gaps(key, lines, facts, cutoff):
    """Review facts omit unverified observations. Keep their slots, never fill values."""
    ids = lines[key]
    _require(key in ("historical_net", "ma_history"))
    points = []
    for i, name in enumerate(ids):
        if name in facts:
            point = facts[name]
        elif key == "ma_history":
            coverage = facts[lines["coverage_history"][i]]
            _require(coverage.numerator == "0")
            point = SimpleNamespace(status="missing", as_of=coverage.as_of, unit="%")
        else:
            # Only validate a missing point's key here. An omitted measurement
            # cannot attest to its date. Only bound evidence can restore it.
            day = date.fromisoformat(name.removeprefix("common_net_")).isoformat()
            point = SimpleNamespace(status="missing", as_of=day, unit="亿元",
                                    comparison=points[-1].as_of if points else None)
        points.append(point)
    if key == "historical_net" and points[0].status == "missing":
        dates = [f.as_of for f in points]
        _require(dates == sorted(set(dates)) and dates[-1] == cutoff and len(points) <= 24
                 and ids == tuple(art.dated("common_net", day, cutoff) for day in dates)
                 and points[-1].status == "verified" and sum(f.status == "verified" for f in points) >= 2
                 and [p.comparison for p in points[1:]] == dates[:-1])
    else:
        expected, unit = art._check_line(key, points, cutoff)
        _require(ids == expected and all(f.unit == unit for f in points))
    for point in points:
        if point.status == "missing":
            point.as_of = None
    return points


def _bound(material, evidence):
    raw = {f.id: f.model_dump() for f in evidence.facts}
    expected = [f.model_dump(mode="json", exclude={"source"}) for f in evidence.facts if f.status == "verified"]
    # Plain Python equality conflates False with a zero scale on count rows.
    _require(len(raw) == len(evidence.facts) and material["as_of"] == evidence.issue.as_of
             and material["method"] == method(evidence.topic.recipe, review=True)
             and checksum(material["facts"]) == checksum(expected))
    facts = _facts(evidence.issue, evidence.topic, raw)
    series = _series([s.model_dump(mode="json") for s in evidence.series], facts)
    _require(material["charts"] == {s.id: list(s.fact_ids) for s in series})
    return evidence, facts


def _historical(material, cutoff):
    facts = {}
    for value in material["facts"]:
        f = Fact.model_validate(dict(value, source="送审事实"))
        _require(f.id not in facts and f.status == "verified" and f.as_of <= cutoff)
        _check_measure(f, cutoff)
        facts[f.id] = f
    # The two MA recipes share the same method, required series and chart checks.
    recipe = next(k for k in art._ALLOWED if material["method"] == method(k, review=True))
    evidence = SimpleNamespace(issue=SimpleNamespace(as_of=cutoff), topic=SimpleNamespace(recipe=recipe))
    if recipe in ("ma20_breadth", "indicator_explainer"):
        _check_ma(facts, cutoff)
    return evidence, facts


def _view(material, bound):
    cutoff = material["as_of"]
    _require(date.fromisoformat(cutoff).isoformat() == cutoff)
    evidence, facts = _historical(material, cutoff) if bound is None else _bound(material, bound)
    recipe = evidence.topic.recipe
    lines = {k: tuple(ids) for k, ids in material["charts"].items()}
    if recipe == "board_rank":
        groups = [{facts[k].scope.removesuffix(art._BOARDS[key][1]): facts[k].denominator
                   for k in lines[key]} for key in ("board_returns", "board_up_shares")]
        _require(groups[0] == groups[1])
    if recipe == "breadth_streak":
        daily = [facts[k] for k in lines["daily_breadth"]]
        half = len(daily)//2
        for field, part in zip(("first_half_share", "last_half_share"), (daily[:half], daily[half:]), strict=True):
            target = facts[field]
            events = sum(2*int(f.numerator) > int(f.denominator) for f in part)
            _require(target.numerator == str(events) and target.denominator == str(len(part))
                     and target.as_of == part[-1].as_of
                     and target.comparison == part[0].as_of)
    scoped = daily_variants.masks(material.get("references", {})) is not None
    specs, used, output = [], set(), {}
    _require(set(material["blocks"]) == material["plots"].keys())
    if "series_count" in material:
        counts = {role: len(v) for role, v in material["plots"].items()}
        _require(checksum(material["series_count"]) == checksum(counts))
    for role in material["blocks"]:
        keys = tuple(material["plots"][role])
        key = keys[0]
        _require(not used.intersection(keys) and len(keys) == len(set(keys)))
        used.update(keys)
        kind = "trend" if key in art._LINES else "diverging" if key == "tail_sensitivity" else "ranking"
        spec = SimpleNamespace(id=role, series_ids=keys, kind=kind,
                               title=material["fields"][f"chart.{role}.title"])
        if flow.active(spec):
            spec.kind = "ranking"
        else:
            _require(scoped == scope.active(spec))
        specs.append(spec)
        _require(geometry(spec) == material["display"]["geometry"][role])
        if any(k not in facts for s in keys for k in lines[s]):
            _require(bound is None and len(keys) == 1 and key in art._ALLOWED[recipe])
            points = _trend_with_gaps(key, lines, facts, cutoff)
        else:
            art._check_chart(spec, evidence, lines, facts)
            points = [facts[k] for k in lines[key]]
        note = ("".join(scope.footer(spec, facts, lines)) if scope.active(spec)
                else art._NOTES.get(key, art._MA_NOTE))
        if flow.active(spec):
            display = flow.labels(facts, lines)
            note = flow.NOTE
        elif key in art._LINES:
            panels = [art._trend_labels(key, points)[0]]
            for s in keys[1:]:
                panels.append(art._trend_labels(s, [facts[k] for k in lines[s]])[0])
            display = dict(panels=panels)
        elif key == "tail_sizes":
            display = art._size_labels(facts, points)
        elif key == "tail_sensitivity":
            display = art._net_labels(facts, points)
        else:
            display = art._rank_labels(key, facts, points)[0]
        period = art._period(key, points, evidence) if bound is not None or points[0].status == "verified" else None
        output[role] = dict(period=period, note=note, **display)
    _require(art._REQUIRED.get(recipe, set()) <= used and figures(tuple(specs)) == material["figures"])
    return output


def rows(material, evidence=None):
    """Return a fresh, JSON-safe projection. Invalid bindings do not acquire plausible labels."""
    try:
        return _view(material, evidence)
    except (KeyError, TypeError, IndexError, AttributeError, StopIteration, DecimalException) as exc:
        raise ValueError("送审图表证据不完整") from exc
