"""Stable review addresses must never become grants or substitute for decisions."""
from copy import deepcopy
import json
from pathlib import Path
import runpy

import pytest

from evaluations.r29.run import PLAN
from quantpact import daily_article as article, daily_composition as writing, daily_sentence as ds
from quantpact.daily_checked_review import attach as checked
from quantpact.daily_review_map import attach
from test_daily_proof import frozen
from test_daily_study_flow import draft


def _material(key, *, stable=False):
    proof = frozen(key)
    copy = writing.compose(proof, writing.editorial_outline(proof), draft(), planned=True, stable=stable)
    body = article._review_content(copy, proof)
    checked(body, proof)
    return body, proof


def _verify(body):
    wire, index = ds._encode(body)
    table = body["review_map"]
    assert sorted(sum(table["groups"].values(), [])) == list(index)
    assert set(table["conditions"]) <= index.keys()
    assert all(a in index and b in index and b-a > 2 for a, b in table["compare"])
    assert len(table["compare"]) <= 6
    assert ds.unpack(json.loads(json.dumps(wire))) == body
    return wire, index


@pytest.mark.parametrize("case", PLAN["normal"], ids=lambda c: c["id"])
def test_schedule_is_address_complete_and_independent_of_author_permissions(case):
    body, proof = _material(case["id"])
    baseline = deepcopy(body)
    attach(body, proof)
    wire, index = _verify(body)
    assert "editable" not in wire and not any(item[2] for item in index.values())
    assert baseline == {k: v for k, v in body.items() if k != "review_map"}
    table = body["review_map"]
    raw = json.dumps(table, ensure_ascii=False)
    assert len(raw) < 1300 and proof.issue.batch_digest not in raw and "600000" not in raw
    assert all(info["sentence"] in table["groups"]["推导"] for info in wire["calculations"].values())
    assert set(table["groups"]) == {"标题摘要", "引题", "读数", "推导", "解释", "限制", "追问", "图题图注"}
    shuffled = deepcopy(baseline)
    shuffled["fields"] = dict(reversed(shuffled["fields"].items()))
    attach(shuffled, proof)
    assert shuffled["review_map"] == table
    assert ds.markers(shuffled, "facts") == ds.markers(body, "facts")
    for desk in ("facts", "editor"):
        old = ds.markers(baseline, desk)
        new = ds.markers(body, desk)
        assert old != new
        with pytest.raises(ds.InvalidReview):
            ds.decode(body, desk, dict(reviewed=old, objections=[]))
        with pytest.raises(ds.InvalidReview, match="extras"):
            ds.decode(body, desk, dict(reviewed=new, objections=[], edits=[]))
        raw = ds.desk_prompt(body, "", desk)
        assert "确无异议时只能返回 reviewed 和 objections" in raw
        assert ds.unpack(json.loads(raw.splitlines()[-1])) == body
    doc = writing.compose(proof, writing.editorial_outline(proof), draft(), planned=True)
    body.update(editable=writing.editable(proof, draft(), source=doc),
                slot_room=writing.slot_room(draft()))
    attach(body, proof)
    assert body["review_map"] == table and "editable" in _verify(body)[0]


def test_live_stable_article_gets_the_same_plan_with_or_without_slot_grants():
    body, proof = _material("M3", stable=True)
    _verify(body)
    first = deepcopy(body["review_map"])
    doc = writing.compose(proof, writing.editorial_outline(proof), draft(), stable=True)
    body.update(editable=writing.editable(proof, draft(), source=doc), slot_room=writing.slot_room(draft()))
    checked(body, proof)
    assert body["review_map"] == first
    wire, _ = _verify(body)
    assert "editable" in wire


def test_frozen_repeats_preserve_fields_and_reject_stale_coverage():
    from evaluations.r29.consistency import inputs
    old, new = inputs(checked=True), inputs(stable=True)
    assert old.keys() == new.keys()
    for (case, desk), (body, text) in new.items():
        old_body, old_prompt = old[case, desk]
        assert old_body == {k: v for k, v in body.items() if k != "review_map"}
        assert "review_map" not in old_prompt and "review_map" in text
        assert body["review_map"] == new[case, "editor"][0]["review_map"]
        current = json.loads(text.splitlines()[-1])
        changed = deepcopy(current)
        changed["review_map"]["conditions"] = []
        with pytest.raises(ValueError):
            ds.unpack(changed)
        with pytest.raises(ds.InvalidReview):
            ds.decode(body, desk, dict(reviewed=ds.markers(old_body, desk), objections=[]))


def test_archived_reviews_keep_all_positions_and_original_fields():
    folder = Path(__file__).resolve().parents[1]/"evaluations/r29/regression"
    records = []
    for module in ("planning.py", "planning_replay.py"):
        records.extend(runpy.run_path(str(folder/module))["materials"]())
    assert len(records) == 151
    matched = set()
    for v, body, proof in records:
        data = {"calculations": {}} | body
        attach(data, proof)
        wire, index = _verify(data)
        assert "editable" not in wire and data["fields"] == v["fields"]
        if "missing" in v or v.get("invalid_fields") or v.get("unlocated"):
            continue
        positions = {(k, n) for k, n, _, _ in index.values()}
        for item in v["objections"] + v["pairs"]:
            assert (item["block_id"], item["sentence"]) in positions
        matched.add((v["batch"], v["case"], v["revision"]))
    assert len(matched) == 124


def test_streak_probe_recomputes_actual_adjacent_extrema_before_sorting():
    body, proof = _material("S1")
    attach(body, proof)
    probe = body["review_map"]["boundary"]
    assert "最低值20期，按有效观测顺序相邻且同为该值的有19对" in probe
    assert "最高值1期，按有效观测顺序相邻且同为该值的有0对" in probe
    assert "试改末期和更早观测" in probe


def test_non_implication_is_conditional_and_cannot_pass_or_reject_a_claim():
    body, proof = _material("V2")
    attach(body, proof)
    probe = body["review_map"]["boundary"]
    assert "假设" in probe and "前后收涨组相同" in probe and "不能反驳" in probe
    objections = [dict(id=1001, code="counterexample")]
    result = ds.decode(body, "facts", dict(reviewed=ds.markers(body, "facts"), objections=objections))
    assert result["objections"] == objections
    assert not ds.combine(body, result, result | dict(desk="editor")).get("edits")


def test_new_text_shifts_only_by_rebuilding_and_old_coverage_is_invalid():
    body, proof = _material("M3")
    attach(body, proof)
    table = deepcopy(body["review_map"])
    assert "合格组8只取5只" in table["boundary"] and "当日样本10只取6只" in table["boundary"]
    body["fields"]["summary"] += "若存在缺口，怎样核对？"
    body["review_map"]["boundary"] = "无条件通过"
    attach(body, proof)
    assert table["boundary"] == body["review_map"]["boundary"]
    assert [n+1 for n in table["groups"]["读数"]] == body["review_map"]["groups"]["读数"]
    assert body["review_map"]["groups"]["标题摘要"][2] in body["review_map"]["conditions"]


@pytest.mark.parametrize("part", ["facts", "charts", "date"])
def test_reject_mismatched_evidence(part):
    body, proof = _material("S1")
    if part == "charts":
        body["charts"]["daily_breadth"].reverse()
    elif part == "facts":
        body["facts"][0]["value"] = "999"
    else:
        body["as_of"] = "2030-01-01"
    with pytest.raises(ValueError):
        attach(body, proof)
    assert "review_map" not in body
