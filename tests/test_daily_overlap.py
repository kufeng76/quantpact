"""Cross-check attainable bounds against tiny sets and earlier synthetic drafts."""
from itertools import combinations, product
import json
import re

import pytest

from quantpact.daily_article import _unsafe
from quantpact.daily_overlap import review_bounds, writer_note
from test_daily_story import A, B, C, D, DAYS, proof


def _subsets(names):
    return [set(group) for n in range(len(names)+1) for group in combinations(names, n)]


def _interval(values):
    assert values == set(range(min(values), max(values)+1))
    return [min(values), max(values)]


@pytest.mark.parametrize("recipe", ["ma20_breadth", "indicator_explainer"])
def test_each_ma_intersection_uses_the_whole_day(recipe):
    names = (A, B, C)
    for eligible in _subsets(names):
        if not eligible or (recipe == "indicator_explainer" and len(eligible) == len(names)):
            continue
        days = {d: {c: [10, 10, 1] for c in eligible} for d in DAYS[:-1]}
        for above, n in product(_subsets(eligible), range(len(names)+1)):
            days[DAYS[-1]] = {c: [10 + (c in above), 9 if i < n else 11, 1] for i, c in enumerate(names)}
            result = review_bounds(proof(recipe, days))
            assert result["总家数"] == len(names)
            assert result["当日收涨"] == n
            groups = {"合格": eligible, "站上": above, "合格未站上": eligible-above, "历史不足": set(names)-eligible}
            expected = {k+"且收涨": _interval({len(s & up) for up in _subsets(names) if len(up) == n})
                        for k, s in groups.items()}
            assert result["交集家数"] == expected


@pytest.mark.parametrize("recipe", ["volume_breadth", "breadth_streak"])
@pytest.mark.parametrize("before,after", [((A, B, C), (A, B, D)), ((A, B, C), (A, B)), ((A, B), (A, B, C))])
def test_recent_pair_bounds_allow_every_assignment_of_exclusive_risers(recipe, before, after):
    # The current common count is known. Only volume also observes the prior
    # common count, so the same full-day counts can give different bounds.
    common = set(before) & set(after)
    choices = {}
    for old, new in product(_subsets(before), _subsets(after)):
        key = (len(old), len(new), len(new & common), len(old & common) if recipe == "volume_breadth" else None)
        choices.setdefault(key, []).append((old, new))
    for matches in choices.values():
        left, right = matches[0]
        days = {DAYS[0]: {A: [10, 10, 1]},
                DAYS[1]: {c: [10, 10-int(c in left), 1] for c in before},
                DAYS[2]: {c: [10, 10-int(c in right), 2] for c in after}}
        result = review_bounds(proof(recipe, days))
        assert result["总家数"] == len(common)
        assert result["日期"] == DAYS[1:3]
        assert result["前期收涨"] == _interval({len(old & common) for old, _ in matches})
        assert result["末期收涨"] == len(right & common)
        assert result["交集家数"] == {"前后均收涨": _interval({len(old & new) for old, new in matches})}


@pytest.mark.parametrize("case,expected,phrase", [
    ("V2", {"前后均收涨": [0, 3]}, "未超过共同家数"),
    ("V3", {"前后均收涨": [0, 5]}, "未超过共同家数"),
    ("V1", {"前后均收涨": [2, 4]}, "之和超过共同家数"),
    ("S1", {"前后均收涨": [4, 6]}, "必有重合"),
    ("AUTO", {"前后均收涨": [0, 2]}, "可能互不重合"),
    ("S3", {"前后均收涨": [1, 4]}, "必有重合"),
    ("M3", {"站上且收涨": [0, 4], "合格且收涨": [3, 5], "合格未站上且收涨": [0, 4], "历史不足且收涨": [0, 2]},
     "站上组与收涨组可能重合，也可能互不重合"),
])
def test_frozen_cases_including_review01_objections(case, expected, phrase):
    from evaluations.r29.run import PLAN, batch

    spec = next(row for row in [*PLAN["normal"], PLAN["auto"]] if row["id"] == case)
    e = proof(spec.get("recipe", "breadth_streak"), batch(spec)["days"])
    before = e.model_dump_json()
    result = review_bounds(e)
    assert json.loads(json.dumps(result))["交集家数"] == expected
    assert set(result["依据"]) <= {f.id for f in e.facts if f.status == "verified"}
    note = writer_note(e)
    assert re.fullmatch(r"[\u4e00-\u9fff，。]+", note)
    assert not re.search("[零一二两三四五六七八九十]", note)
    assert not _unsafe(note, {}, ())
    assert phrase in note and "不猜成员" in note and "不跨段复述" in note
    assert before == e.model_dump_json()


def test_known_gap_does_not_make_the_latest_endpoints_a_streak():
    days = {d: {A: [11, 10, 1]} for d in (DAYS[0], DAYS[1], DAYS[3])}
    e = proof("breadth_streak", days, [DAYS[2]])
    result = review_bounds(e)
    assert result["日期"] == [DAYS[1], DAYS[3]]
    assert result["交集家数"] == {"前后均收涨": [1, 1]}
    assert "重合家数确定" in writer_note(e) and "连续收涨" not in writer_note(e)


def test_earlier_missing_window_and_empty_current_intersection():
    days = {d: {A: [10, 10, 1]} for d in DAYS}
    days[DAYS[0]] = {B: [10, 10, 1]}
    days["2025-01-21"] = {A: [10, 9, 1]}
    e = proof("ma20_breadth", days)
    assert any(f.id == "previous_ma_share" and f.status == "missing" for f in e.facts)
    assert review_bounds(e)["交集家数"]["站上且收涨"] == [0, 0]
    assert "站上组与收涨组没有交集" in writer_note(e)


@pytest.mark.parametrize("recipe,key,changes", [
    ("volume_breadth", "common_prior_share", dict(as_of=DAYS[1])),
    ("volume_breadth", "common_prior_share", dict(comparison=DAYS[0])),
    ("volume_breadth", "common_up_share", dict(source="PRIVATE_SENTINEL")),
    ("volume_breadth", "common_count", dict(unit="期")),
    ("volume_breadth", "entered", dict(value="4")),
    ("breadth_streak", "common_up_share", dict(scope="当日沪深样本上涨占比")),
    ("breadth_streak", "common_up_share", dict(value="0", numerator="0")),
    ("breadth_streak", "up_share_" + DAYS[18], dict(comparison=DAYS[0])),
    ("breadth_streak", "exited", dict(unit="对")),
    ("ma20_breadth", "ma_eligible", dict(value="8")),
    ("ma20_breadth", "ma_share", dict(status="missing", value=None)),
    ("ma20_breadth", "ma_missing", dict(comparison=DAYS[1])),
    ("ma20_breadth", "stock_count", dict(value="9")),
    ("ma20_breadth", "ma_not_above", dict(unit="名")),
    ("indicator_explainer", "ma_above", dict(source="PRIVATE_SENTINEL")),
    ("indicator_explainer", "up_share", dict(value="60.01")),
    ("indicator_explainer", "coverage", dict(denominator="7", value="100")),
])
def test_invalid_inputs_are_not_spoken_or_silently_ignored(recipe, key, changes):
    e = proof(recipe)
    bad = e.model_copy(update={"facts": tuple(f.model_copy(update=changes) if f.id == key else f for f in e.facts)})
    for fn in (writer_note, review_bounds):
        with pytest.raises(ValueError) as denied:
            fn(bad)
        assert "PRIVATE_SENTINEL" not in str(denied.value)


@pytest.mark.parametrize("recipe", ["board_rank", "turnover_concentration"])
def test_unrelated_recipes_do_not_acquire_overlap_claims(recipe):
    e = proof(recipe)
    assert review_bounds(e) == {}
    assert writer_note(e) == ""


@pytest.mark.parametrize("change", ["duplicate", "missing", "independent", "wrong_group"])
def test_incomplete_binding_or_mislabeled_series_cannot_supply_an_intersection(change):
    e = proof("ma20_breadth")
    if change == "duplicate":
        updates = {"facts": (*e.facts, e.facts[0])}
    elif change == "missing":
        updates = {"facts": tuple(f for f in e.facts if f.id != "up_share")}
    elif change == "independent":
        updates = {"checks": tuple(c for c in e.checks if c.id != "independent")}
    else:
        updates = {"series": tuple(s.model_copy(update={"fact_ids": ("ma_above", "stock_count")})
                                   if s.id == "denominators" else s for s in e.series)}
    with pytest.raises(ValueError):
        review_bounds(e.model_copy(update=updates))


def test_local_labels_and_private_editor_notes_stay_local():
    e = proof("ma20_breadth")
    private = "私密文字 PRIVATE_SENTINEL"
    relabeled = e.model_copy(update={
        "issue": e.issue.model_copy(update={"column": private}),
        "topic": e.topic.model_copy(update={"reasons": (private,)}),
        "series": tuple(s.model_copy(update={"label": private}) for s in e.series),
    })
    assert review_bounds(relabeled) == review_bounds(e)
    assert writer_note(relabeled) == writer_note(e)
