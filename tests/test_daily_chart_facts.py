"""Compare the exact review labels to the arguments consumed by the PNG painter."""
from copy import deepcopy
import json
from pathlib import Path
import runpy

import pytest

from quantpact import daily_images as art
from quantpact.daily_chart_facts import rows
from test_daily_dispute import _inputs, PLAN, draft, writing


def test_zero_value_still_has_a_visible_row_and_does_not_mean_no_row():
    _, body = _inputs("V2")
    view = rows(body)["context"]
    assert view["period"] == "2025-03-24 至 2025-04-18"
    assert view["rows"] == [["上涨面扩大", "1"], ["上涨面不变", "0"], ["上涨面收窄", "0"]]
    assert view["axis"] == "逐日样本放量时  /  对"
    assert "caption" not in view
    assert rows(body)["observation"]["panels"][1]["axis"] == "逐日上涨占比 / %"


@pytest.mark.parametrize("case", PLAN["normal"], ids=lambda case: case["id"])
def test_exact_order_and_strings_actually_painted(case, monkeypatch):
    proof, material = _inputs(case["id"])
    visible = rows(material)
    page = art._Page
    doc = writing.compose(proof, writing.editorial_outline(proof), draft())
    theme = art.ImageTheme(doc, proof, True)
    original = page.text
    labels = []
    def recorder(self, x, y, label, *args, **kwargs):
        labels.append(label)
        return original(self, x, y, label, *args, **kwargs)
    monkeypatch.setattr(page, "text", recorder)
    for spec in doc.chart_specs:
        labels.clear()
        art._chart(spec, theme)
        chart = visible[spec.id]
        assert chart["period"] in labels and chart["note"] in "".join(labels)
        seq = iter(labels)
        if "rows" in chart:
            assert chart["axis"] in labels
            assert all(cell in seq for row in chart["rows"] for cell in row)
            if "common" in chart:
                assert chart["common"] in labels
            if "callout" in chart:
                assert all(label in labels for label in chart["callout"])
        else:
            for panel in chart["panels"]:
                assert panel["axis"] in seq and panel["end"] in seq
                assert all(value in seq for value in panel["ticks"])
                assert all(day in seq for day in panel["dates"])


@pytest.mark.parametrize("bad", ["order", "swap", "unit", "ratio", "cross_denominator", "missing",
                                  "line_order", "wrong_chart", "same_ratio", "segment", "spoofed_gap"])
def test_conflicting_row_evidence_blocks_review(bad):
    _, body = _inputs("M3" if bad in ("ratio", "cross_denominator") else
                      "S1" if bad in ("segment", "same_ratio") else "V2")
    facts = {f["id"]: f for f in body["facts"]}
    plots, charts = body["plots"], body["charts"]
    if bad == "order":
        charts["historical_pairs"].reverse()
    elif bad == "swap":
        charts["historical_pairs"][1] = "pairs"
    elif bad == "unit":
        facts["breadth_flat"]["unit"] = "只"
    elif bad == "ratio":
        facts["ma_share"]["denominator"] = "2"
    elif bad == "cross_denominator":
        facts["ma_eligible"]["value"] = "6"
    elif bad == "missing":
        body["facts"].remove(facts["breadth_flat"])
    elif bad == "line_order":
        charts["daily_breadth"].reverse()
    elif bad == "same_ratio":
        facts["first_half_share"]["denominator"] = "99"
    elif bad == "segment":
        facts["last_half_share"]["comparison"] = facts["first_half_share"]["as_of"]
    elif bad == "spoofed_gap":
        body["facts"].remove(facts[charts["daily_cash"][1]])
    else:
        plots["observation"], plots["comparison"] = plots["comparison"], plots["observation"]
    with pytest.raises(ValueError):
        rows(body)


def test_a_missing_net_is_never_a_displayed_zero_or_a_later_period():
    _, body = _inputs("T1")
    ids = body["charts"]["historical_net"]
    body["facts"] = [f for f in body["facts"] if f["id"] not in ids[:2]]
    chart = rows(body)["context"]
    assert chart["period"] is None
    assert chart["panels"][0]["gaps"] == [1, 2]
    assert "values" not in chart["panels"][0]
    assert chart["panels"][0]["end"].startswith("末期  +")


def test_rebuild_all_historic_graphs_without_assuming_current_authorization():
    root = Path(__file__).resolve().parents[1]/"evaluations/r29/regression"
    archive = runpy.run_path(str(root/"ruling_replay.py"))
    seen = 0
    for _, material, proof in [*archive["history"].materials(), *archive["materials"]()]:
        before = deepcopy(material)
        visible = rows(material)
        assert json.loads(json.dumps(visible)) == visible
        assert before == material
        facts = {f.id:f for f in proof.facts}
        for role, entry in visible.items():
            key = material["plots"][role][0]
            points = [facts[i] for i in material["charts"][key]]
            assert entry["period"] == art._period(key, points, proof)
            assert entry["note"] == art._NOTES.get(key, art._MA_NOTE)
            if "rows" in entry:
                assert len(entry["rows"]) == len(points)
            else:
                assert len(entry["panels"]) == len(material["plots"][role])
            seen += 1
    assert seen == 393


def test_bound_net_keeps_verified_calendar_even_when_first_pair_missing():
    proof, body = _inputs("T1")
    first = body["charts"]["historical_net"][0]
    changed = proof.model_copy(update={"facts": tuple(
        f.model_copy(update={"status":"missing", "value":None}) if f.id == first else f for f in proof.facts)})
    body["facts"] = [f for f in body["facts"] if f["id"] != first]
    partial = rows(body)["context"]
    assert partial["period"] is None and partial["panels"][0]["dates"][0] is None
    with pytest.raises(ValueError):
        rows(body, proof)
    complete = rows(body, changed)["context"]
    assert complete["period"] == "2025-03-24 至 2025-04-18"
    assert complete["panels"][0]["gaps"] == [1] and complete["panels"][0]["dates"][0] == "03/25"


def test_bound_views_reject_any_foreign_series_or_fact_even_when_not_plotted():
    proof, body = _inputs("M3")
    assert rows(body, proof) == rows(body)
    for bad in ("fact", "series", "date", "false_scale", "count"):
        changed = deepcopy(body)
        if bad == "fact":
            next(f for f in changed["facts"] if f["id"]=="joint_below")["value"] = "100"
        elif bad == "series":
            changed["charts"]["daily_breadth"].reverse()
        elif bad == "false_scale":
            next(f for f in changed["facts"] if f["scale"] == 0)["scale"] = False
        elif bad == "count":
            changed["series_count"] = {"observation": 2, "comparison": 1, "context": 1}
        else:
            changed["as_of"] = "2026-04-18"
        with pytest.raises(ValueError):
            rows(changed, proof)


def test_equal_percentages_keep_their_own_denominators():
    proof, body = _inputs("M3")
    assert rows(body, proof)["observation"]["rows"] == [
        ["站上均线", "4 / 8", "50.00"], ["当日上涨", "5 / 10", "50.00"]]
    _, board = _inputs("B2")
    # Doubling both counts would retain 100% but contradict the other panel.
    ratio = next(f for f in board["facts"] if f["id"]=="board_up_share")
    ratio.update(numerator="6", denominator="6")
    with pytest.raises(ValueError):
        rows(board)
