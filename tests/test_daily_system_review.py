"""The wire points to sentences and facts without changing the review record."""
from copy import deepcopy
import json

import pytest

from quantpact import daily_article as article, daily_composition as writing
from quantpact.daily_host import _prompt
from quantpact.daily_review_pack import unpack
from test_daily_article import _editor_policy, sample
from daily_support import COPY
from test_daily_images import _edition


def _wire(material):
    before = deepcopy(material)
    rules, wire = _prompt("critique", material).rsplit("\n", 1)
    raw = json.loads(wire)
    assert material == before
    assert raw["fields"] == material["fields"]
    assert unpack(raw) == before | {"series_count": {key: len(ids) for key, ids in before["plots"].items()}}
    return rules, raw


@pytest.mark.parametrize("recipe", writing._PLANS)
def test_review_indexes_current_sentences_and_direct_fact_rows(tmp_path, recipe):
    evidence = sample()[1] if recipe == "turnover_concentration" else _edition(recipe)[1]
    policy = _editor_policy(tmp_path, evidence.issue.account_alias)
    for first in (True, False):
        lead = "同一份名单中谁收涨？同一份名单中谁平盘？" if first else "如何核对当期记录？"
        prose = writing.parse_prose(COPY | {"lead": lead})
        draft = writing.compose(evidence, writing.editorial_outline(evidence), prose)
        material = article.critique_material(draft, evidence, policy)
        if first:
            material.update(editable=writing.editable(evidence, prose), slot_room=writing.slot_room(prose))
        rules, raw = _wire(material)
        assert "句序" in rules and "所有异议" in rules
        index = raw["display"]["lines"]
        assert "starts" not in raw["display"]
        for key, text in raw["fields"].items():
            sentences = [match[0] for match in article.reader_sentences(text)]
            if len(sentences) < 2:
                assert key not in index
                continue
            assert list(index[key]) == [str(n) for n in range(1, len(sentences) + 1)]
            for n, sentence in enumerate(sentences, 1):
                assert sentence.startswith(index[key][str(n)])
        if first:
            assert index["observation"]["1"] != index["observation"]["2"]
            assert raw["editable"] == material["editable"]
        else:
            assert "editable" not in raw and "谁收涨" not in str(raw)
        facts = {fact["id"]: n for n, fact in enumerate(material["facts"], 1)}
        for key, text in material["references"].items():
            row = facts.get(key.split(":")[-1])
            assert raw["references"][key] == ([row, text] if row else text)


def test_review_locations_keep_identical_sentences_separate_and_do_not_invent_facts():
    text = "同样的开头；同样的开头；\n前后相同吗？"
    starts = [m[0][:5] for m in article.reader_sentences(text)]
    material = dict(plots={}, fields={"context": text}, display={"starts": {"context": starts}},
                    references={"read:old": "缺测"}, facts=[dict(id="other", value="0")])
    _, raw = _wire(material)
    lines = raw["display"]["lines"]["context"]
    assert lines["1"] == lines["2"] and lines["3"] == "前后相同吗"
    assert raw["references"] == material["references"]


def test_review_detects_a_changed_sentence_or_misdirected_table_link():
    material = dict(plots={}, fields={"summary": "先看样本。然后看收盘。"},
                    display={"starts": {"summary": ["先看样本。", "然后看收盘"]}},
                    references={"read:pair:common_cash": "成交额"},
                    facts=[dict(id="common_cash", value="7"), dict(id="other", value="8")])
    rules, raw = _wire(material)
    assert "read:pair:" in rules
    raw["references"]["read:pair:common_cash"][0] = 2
    with pytest.raises(ValueError, match="事实行"):
        unpack(raw)
    _, raw = _wire(material)
    raw["display"]["lines"]["summary"]["1"] = "错误的定位"
    with pytest.raises(ValueError, match="审稿定位"):
        unpack(raw)
    material["fields"]["summary"] = "短句。"
    with pytest.raises(ValueError, match="审稿定位"):
        _prompt("critique", material)
