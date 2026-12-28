"""Protected changes must be reproducible at original sentence positions."""
from pathlib import Path
import runpy

import pytest

from quantpact import daily_article as article, daily_composition as writing, daily_images, daily_sentence
from quantpact.daily_renew import renew
from quantpact.daily_versions import _edition_outline
from test_daily_column import CASES, batch
from test_daily_cross import joint
from test_daily_renew import sentences
from test_daily_study_flow import draft


def _redraft(e, old, prose, addresses):
    after = renew(e, old, addresses)
    before_fields = sentences(article._reader_fields(old, e))
    after_fields = sentences(article._reader_fields(after, e))
    assert before_fields.keys() == after_fields.keys()
    assert {key for key in before_fields if before_fields[key] != after_fields[key]} == set(addresses)
    assert writing.compose(e, _edition_outline(after, e), prose, source=after) == after
    assert not article.validate_copy(after, e)
    article.require_consistency(after, e)
    body = article._review_content(after, e)
    body.update(editable=writing.editable(e, prose, source=after), slot_room=writing.slot_room(prose))
    assert daily_sentence.unpack(daily_sentence._encode(body)[0]) == body
    return after, after_fields


@pytest.mark.parametrize("case", CASES, ids=lambda row: row["id"])
def test_rebuild_individual_caption_sentences_and_render(case):
    e, prose = joint(case["recipe"], batch(case)["days"]), draft()
    old = writing.compose(e, writing.editorial_outline(e), prose)
    locations = [(f"chart.{c.id}.caption", i) for c in old.chart_specs for i in (1, 2)]
    first, _ = _redraft(e, old, prose, locations[::2])
    second, _ = _redraft(e, old, prose, locations[1::2])
    both, _ = _redraft(e, old, prose, locations)
    assert renew(e, first, locations[1::2]) == renew(e, second, locations[::2]) == both
    rendered = daily_images.image_map(both, e, synthetic=True)
    for c in both.chart_specs:
        assert rendered[c.id]["caption"] == article.resolve_text(c.caption, e)
    with pytest.raises(ValueError):
        renew(e, both, locations)
    with pytest.raises(ValueError):
        renew(e, old, [locations[0], ("chart.context.caption", 3)])
    c, *tail = both.chart_specs
    forged = both.model_copy(update={"chart_specs": (c.model_copy(update={"caption": c.caption + "甲"}), *tail)})
    with pytest.raises(ValueError):
        renew(e, forged, [("chart.observation.title", 1)])


def test_replay_all_last_batch_fixed_objections():
    archive = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/ruling_replay.py"))
    found = set()
    for version, body, e in archive["materials"]():
        key = version["case"]
        if version["revision"] != 1:
            continue
        prose = archive["_prose"](body["fields"])
        old = writing.compose(e, writing.editorial_outline(e), prose)
        if key in ("V1", "V2"):
            _, result = _redraft(e, old, prose, [("chart.context.caption", 1)])
            line = result["chart.context.caption", 1]
            assert "上涨面不变" in line and "成交额" in line
            assert ("0对" in line) == (next(f for f in e.facts if f.id == "breadth_flat").value == "0")
        elif key == "AUTO":
            where = ("chart.observation.title", 1)
            prior = renew(e, old, [where])
            final, result = _redraft(e, prior, prose, [where, ("chart.comparison.caption", 2)])
            assert "平盘" in result[where] and "分母" in result["chart.comparison.caption", 2]
            with pytest.raises(ValueError):
                renew(e, final, [where])
        elif key == "S1":
            where = ("observation", 5)
            final, result = _redraft(e, old, prose, [where])
            assert all(t in result[where] for t in ("仅改末期", "2只", "3只", "6只", "5只"))
            assert final.calculation_digest != old.calculation_digest
            with pytest.raises(ValueError):
                renew(e, final, [where])
        else:
            continue
        found.add(key)
    assert found == {"V1", "V2", "S1", "AUTO"}


@pytest.mark.parametrize("n,up", [(9, 0), (9, 4), (9, 5), (9, 9), (10, 5), (10, 6), (10, 10)])
def test_threshold_crossing_holds_every_other_record_fixed(n, up):
    sample = batch(dict(last=[7, 8, up]))["days"]
    if n == 9:
        # Drop one member that did not rise, keeping the requested numerator.
        sample[max(sample)].pop("600009.SH")
    e, prose = joint("breadth_streak", sample), draft()
    old = writing.compose(e, writing.editorial_outline(e), prose)
    fields = sentences(article._reader_fields(old, e))
    position, = (addr for addr, text in fields.items() if text.startswith("假定名单不变"))
    _, result = _redraft(e, old, prose, [position])
    outcome = result[position]
    delta = -1 if 2*up > n else 1
    distance = next(k for k in range(1, n+1) if (2*up > n) != (2*(up+delta*k) > n))
    assert f"改动{distance}只时收涨{up+delta*distance}只" in outcome
    assert f"收涨{up+delta*(distance-1)}只仍" in outcome
    assert "改动0只" not in outcome
    assert outcome.endswith("不再达标。" if delta < 0 else "刚好达标。")
