"""Review addresses are independent of JSON key order, writer slots and table rows."""
from copy import deepcopy
import json

import pytest

from quantpact import daily_article as a, daily_composition as c, daily_sentence as review
from test_daily_column import CASES, batch, payload, proof
from test_daily_review_sheet import material


def verdict(data, *issues, **extras):
    return dict(copy_digest=data["copy_digest"], reviewed=data["blocks"], objections=list(issues), **extras)


def message(data):
    rules, body = review.prompt(data, "仅用中文").rsplit("\n", 1)
    return rules, json.loads(body)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_sentences_and_complete_proof_roundtrip_even_after_object_sorting(tmp_path, case):
    for editing in (False, True):
        data = material(tmp_path, case, editing)
        initial = deepcopy(data)
        rules, sheet = message(data)
        assert data == initial
        assert review.unpack(json.loads(json.dumps(sheet, sort_keys=True))) == initial
        assert all(t in rules for t in ("所有异议", "独立验算", "真实重复", "图注", "未来", "封面"))
        assert ("edits" in rules) == editing
        assert "slot" not in json.dumps(sheet) and "observation.2" not in json.dumps(sheet)
        assert ("editable" in sheet) == editing
        assert review.expand(data, verdict(data)) == verdict(data)
        ids = set()
        for key, cells in sheet["fields"].items():
            assert [row[1] for row in cells] == [m[0] for m in a.reader_sentences(data["fields"][key])]
            for number, _ in cells:
                assert type(number) is int and number >= 1001 and number not in ids
                ids.add(number)
        for block, item in sheet["calculations"].items():
            quote, = [text for n, text in sheet["fields"][block] if n == item["sentence"]]
            assert initial["calculations"][block]["text"].startswith(quote)


def test_edits_bind_exact_reader_sentence_and_group_all_objections(tmp_path):
    case = CASES[1]
    data = material(tmp_path, case, True)
    _, sheet = message(data)
    fixed = sheet["fields"]["observation"][2][0]
    new = "先逐股配对核对两天都有记录的成员。"
    payload_ = verdict(data, dict(id=fixed, code="repeat", other=1002), dict(id=1002, code="scope"),
                       edits=[dict(id=1002, replacement=new)])
    reordered = json.loads(json.dumps(data, sort_keys=True))
    result = review.expand(reordered, payload_)
    assert result["objections"] == [dict(block_id="observation", sentence=3, code="repeat"),
                                    dict(block_id="summary", sentence=1, code="scope")]
    assert result["pairs"] == [dict(objection=1, block_id="summary", sentence=1)]
    assert result["edits"] == [dict(covers=[1, 2], slot="summary", quote=payload()["summary"], replacement=new)]
    evidence = proof(case["recipe"], batch(case)["days"])
    prose = c.parse_prose(payload())
    source = c.compose(evidence, c.editorial_outline(evidence), prose)
    critique = a.Critique.model_validate_json(json.dumps({k: result[k] for k in verdict(data)}))
    edits = c.Edits.model_validate_json(json.dumps(dict(edits=dict(changes=result["edits"], pairs=result["pairs"]))))
    changed = c.redraft(evidence, prose, critique, edits, source=source)
    assert changed.model_dump(mode="json") == payload() | {"summary": new}


def test_no_grant_from_unknown_mixed_reused_or_changed_addresses(tmp_path):
    data = material(tmp_path, CASES[1], True)
    baseline = dict(id=1002, code="repeat", other=1001)
    assert review.expand(data, verdict(data, baseline))["pairs"] == [dict(objection=1, block_id="title", sentence=1)]
    for change in [dict(other=1002), dict(other=True), dict(other=999999), dict(other=1001.0),
                   dict(extra=True), dict(other="observation.2"), dict(code="scope")]:
        result = review.expand(data, verdict(data, baseline | change))
        assert result["objections"][0]["block_id"] == "summary"
        assert result["edits"] is None and "pairs" not in result
    result = review.expand(data, verdict(data, baseline, baseline | dict(id=1003)))
    assert len(result["objections"]) == 2 and result["edits"] is None and "pairs" not in result
    for edits in (None, [], [dict(id=1001, replacement="越权")], [dict(id=1002, replacement="改", covers=[1])],
                  [dict(id=1002.0, replacement="非整句号")], [dict(id=1002, replacement="改")]*2):
        result = review.expand(data, verdict(data, baseline, edits=edits))
        assert result["objections"] and result["pairs"] and result["edits"] is None
    reread = material(tmp_path/"private", CASES[1], False)
    result = review.expand(reread, verdict(reread, baseline, edits=[dict(id=1002, replacement="越权。")]))
    assert result["edits"] is None and result["objections"]


def test_invalid_verdict_never_passes_and_reason_is_redacted(tmp_path):
    data = material(tmp_path, CASES[1], True)
    bad = [
        ({}, "digest"),
        ({"copy_digest": "私密原稿"}, "digest"),
        (verdict(data) | {"reviewed": ["observation"]}, "coverage"),
        (verdict(data) | {"objections": None}, "objections"),
        (verdict(data, dict(id=1001, code="私密原稿")), "objections"),
        (verdict(data) | {"edits": []}, "extras"),
        (verdict(data, *[dict(id=1001, code="scope")]*101), "objections"),
    ]
    for n in (True, 1002.0, 1, 999999, None, "observation.2", [], {}):
        bad.append((verdict(data, dict(id=n, code="scope")), "address"))
    for raw, code in bad:
        with pytest.raises(review.InvalidReview) as err:
            review.expand(data, raw)
        assert err.value.code == code and "私密原稿" not in str(err.value)


def test_edited_wire_cannot_grant_fixed_text_or_switch_numbers(tmp_path):
    data = material(tmp_path, CASES[1], True)
    _, sheet = message(data)
    bad = deepcopy(sheet)
    bad["editable"][0][0][0] = bad["fields"]["observation"][2][0]
    with pytest.raises(ValueError):
        review.unpack(bad)
    sheet["fields"]["title"][0][0] = 1002
    with pytest.raises(ValueError):
        review.unpack(sheet)
