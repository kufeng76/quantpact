"""Full independent review, one authoritative reader sentence per position."""
from copy import deepcopy
import json

import pytest

from quantpact import daily_article as a, daily_composition as c, daily_review_pack as pack
from quantpact.daily_host import _prompt
from test_daily_article import _editor_policy
from test_daily_column import CASES, payload, proof, batch


def material(tmp_path, case, editing):
    e = proof(case["recipe"], batch(case)["days"])
    prose = c.parse_prose(payload())
    article = c.compose(e, c.editorial_outline(e), prose)
    data = a.critique_material(article, e, _editor_policy(tmp_path, e.issue.account_alias))
    if editing:
        data.update(editable=c.editable(e, prose, source=article), slot_room=c.slot_room(prose))
    return data


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_review_sheet_exactly_matches_every_authorized_sentence_and_fact(tmp_path, case):
    for editing in (True, False):
        data = material(tmp_path, case, editing)
        expected = deepcopy(data)
        expected["series_count"] = {k: len(v) for k, v in data["plots"].items()}
        rules, raw = _prompt("critique", data).rsplit("\n", 1)
        sheet = json.loads(raw)
        assert sheet["sheet"] == 1 and "editable" not in sheet
        assert "starts" not in sheet["display"] and "lines" not in sheet["display"]
        assert all(t in rules for t in ["独立验算", "所有异议", "真实重复", "预设", "封面", "未来", "calculations"])
        assert ("covers" in rules) == editing
        assert pack.unpack(sheet) == expected
        assert data == {k:v for k, v in expected.items() if k!="series_count"}
        for key, value in data["fields"].items():
            slots = {item["sentence"]:item["slot"] for item in data.get("editable",{}).get(key,[])}
            assert sheet["fields"][key] == [[i, slots.get(i, ""), m[0]]
                                            for i, m in enumerate(a.reader_sentences(value),1)]
        for role, item in data["calculations"].items():
            assert item["text"] not in raw and "text" not in sheet["calculations"][role]
        previous = json.dumps(pack.for_editor(expected), ensure_ascii=False, separators=(",",":"))
        assert len(raw) < len(previous)


def test_tampering_with_the_sheet_never_enlarges_edit_authority(tmp_path):
    data = material(tmp_path, CASES[1], True)
    data["series_count"] = {k:len(v) for k,v in data["plots"].items()}
    for key in ("sentence", "quote"):
        poisoned = deepcopy(data)
        poisoned["editable"]["summary"][0][key] = 999 if key == "sentence" else "私下换句。"
        with pytest.raises(ValueError):
            pack.for_desk(poisoned)
    for i in (0, 1, 2):
        wire = pack.for_desk(data)
        first_fixed = next(r for r in wire["fields"]["observation"] if not r[1])
        first_fixed[i] = [True, "lead", "另一行"][i]
        with pytest.raises(ValueError):
            pack.unpack(wire)
    data["calculations"]["context"]["text"] += "补写。"
    with pytest.raises(ValueError):
        pack.for_desk(data)


def test_independent_reader_can_distinguish_two_positions_and_a_range(tmp_path):
    data = material(tmp_path, next(row for row in CASES if row["id"] == "S1"), True)
    rules, raw = _prompt("critique", data).rsplit("\n", 1)
    encoded = json.loads(raw)
    assert encoded["charts"]["first_half_comparison"] == [7, 10]
    assert "counterexamples" in encoded["calculations"]["context"]["refs"]
    for term in ("[7,10]", "[[7,10]]", "字符串查 checks", "末个冒号", "仅限 replacement", "按 blocks"):
        assert term in rules


@pytest.mark.parametrize("title", ["末期边界！？", "？开篇。", "观察？比较"])
def test_review_preserves_non_sentence_punctuation_in_titles(tmp_path, title):
    e = proof(CASES[0]["recipe"], batch(CASES[0])["days"])
    prose = c.parse_prose(payload() | dict(title=title))
    article = c.compose(e, c.editorial_outline(e), prose)
    data = a.critique_material(article, e, _editor_policy(tmp_path, e.issue.account_alias))
    data.update(editable=c.editable(e, prose, source=article), slot_room=c.slot_room(prose))
    rules, raw = _prompt("critique", data).rsplit("\n", 1)
    assert pack.unpack(json.loads(raw))["fields"]["title"] == title
    assert "末句序加一" in rules and "最后一句" in rules
