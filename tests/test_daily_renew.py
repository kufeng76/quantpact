"""Fixed reader text can change only through a locally recomputed, addressed variant."""
import pytest

from evaluations.r29.consistency import reliability
from quantpact import daily_article as article, daily_composition as writing, daily_images, daily_sentence
from quantpact.daily_jobs import DailyJobs
from quantpact.daily_renew import renew
from test_daily_column import CASES, batch


@pytest.fixture(scope="module")
def archives():
    result = {}
    for version, material, e in reliability._recent("reliable01"):
        f = material["fields"]
        first, middle, last = (f[k].splitlines() for k in ("observation", "comparison", "context"))
        p = writing.parse_prose(dict(
            title=f["title"], cover_line=f["cover.title"], summary=f["summary"],
            alternatives=[f["alternative.0"], f["alternative.1"]], lead=first[0],
            observation=first[3:], comparison=middle[2:], context=last[2:-2],
            caution=last[-2], follow_up=last[-1]))
        original = writing.compose(e, writing.editorial_outline(e), p)
        assert article._reader_fields(original, e) == f
        result[version["case"]] = e, p, original
    return result


def sentences(fields):
    return {(key, i): m[0] for key, text in fields.items()
            for i, m in enumerate(article.reader_sentences(text), 1)}


@pytest.mark.parametrize("case,locations", [
    ("AUTO", [("context", 3)]),
    ("S1", [("chart.context.title", 1)]),
    ("V2", [("observation", 5), ("chart.context.title", 1)]),
    ("M3", [("chart.comparison.title", 1)]),
])
def test_archive_revisions_change_only_the_addressed_sentences(archives, case, locations):
    e, p, old = archives[case]
    source = renew(e, old, locations)
    assert article.copy_digest(old) != article.copy_digest(source)
    assert DailyJobs._study({"article": source.model_dump(mode="json")})
    assert not article.validate_copy(source, e)
    article.require_consistency(source, e)
    outline = writing.editorial_outline(e)
    assert writing.editorial_outline(e, source=source) == outline
    assert writing.compose(e, outline, p, source=source) == source
    data = article._review_content(source, e)
    data.update(editable=writing.editable(e, p, source=source), slot_room=writing.slot_room(p))
    assert data["editable"] == writing.editable(e, p, source=old)
    assert daily_sentence.unpack(daily_sentence._encode(data)[0]) == data
    prior = article._review_content(old, e)
    assert {k: v["refs"] for k, v in data["calculations"].items()} == {
        k: v["refs"] for k, v in prior["calculations"].items()}
    before, after = sentences(prior["fields"]), sentences(data["fields"])
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == set(locations)
    if case == "AUTO":
        assert "严格过半共1次，占有效观测期数的约4.17%" in after["context", 3]
    if case == "V2":
        assert all(x in after["observation", 5] for x in ("10.00亿元", "10.60亿元", "多了0.60亿元"))
        assert "逐日成交额后期高于前期" in after["chart.context.title", 1]
        assert source.calculation_digest != old.calculation_digest
    assert "context" in daily_images.image_map(source, e, synthetic=True)
    with pytest.raises(ValueError):
        renew(e, source, locations)


def test_order_independent_and_fail_closed(archives):
    e, p, source = archives["V2"]
    body, chart = ("observation", 5), ("chart.context.title", 1)
    updated = renew(e, source, [body, chart])
    assert renew(e, renew(e, source, [body]), [chart]) == updated
    assert renew(e, renew(e, source, [chart]), [body]) == updated
    for locations in ([], [body, ("summary", 1)], [("observation", 4)], [("chart.context.title", True)],
                      [("chart.context.title", 2)], [("context", 3)], [("unknown", 1)]):
        with pytest.raises(ValueError):
            renew(e, source, locations)
    first, *others = updated.blocks
    *charts, last = updated.chart_specs
    for patch in ({"calculation_digest": source.calculation_digest},
                  {"blocks": (first.model_copy(update={"text": first.text.replace("{{finding:", "假{{finding:")}),
                              *others)},
                  {"chart_specs": (*charts, last.model_copy(update={"title": last.title+"假"}))}):
        forged = updated.model_copy(update=patch)
        with pytest.raises(ValueError):
            renew(e, forged, [("chart.observation.title", 1)])
        with pytest.raises(ValueError):
            writing.compose(e, writing.editorial_outline(e), p, source=forged)


@pytest.mark.parametrize("case", CASES, ids=lambda row: row["id"])
def test_all_chart_families_support_a_follow_up_prose_edit(case):
    from quantpact.daily_versions import _edition_outline
    from test_daily_cross import joint
    from test_daily_study_flow import draft

    e, p = joint(case["recipe"], batch(case)["days"]), draft()
    original = writing.compose(e, writing.editorial_outline(e), p)
    locations = [(f"chart.{c.id}.title", 1) for c in original.chart_specs]
    renewed = renew(e, original, locations)
    assert not article.validate_copy(renewed, e)
    assert "context" in daily_images.image_map(renewed, e, synthetic=True)
    edited = p.model_copy(update={"title": "跨期对照要看哪些条件"})
    follow_up = writing.compose(e, _edition_outline(renewed, e), edited, source=renewed)
    assert follow_up == renewed.model_copy(update={"title": edited.title})


def test_growing_list_and_shrinking_mean_are_not_reversed():
    from test_daily_cross import joint
    from test_daily_story import A, B, DAYS
    from test_daily_study_flow import draft

    days = {DAYS[0]: {A: [11, 10, 300000]},
            DAYS[1]: {A: [11, 10, 200000], B: [10, 10, 200000]}}
    e = joint("volume_breadth", days)
    original = writing.compose(e, writing.editorial_outline(e), draft())
    # This lead spans two reader sentences. Its calculation starts one sentence later.
    with pytest.raises(ValueError):
        renew(e, original, [("observation", 5)])
    renewed = renew(e, original, [("observation", 6)])
    text = sentences(article._reader_fields(renewed, e))
    assert "总额多了1.00亿元" in text["observation", 5]
    assert "前期为3.00亿元，末期为2.00亿元" in text["observation", 6]
    assert "反而少了1.00亿元" in text["observation", 6]


def test_frequency_does_not_drop_followup_count(archives):
    e, _, source = archives["S1"]
    prior = sentences(article._reader_fields(source, e))["context", 3]
    after = sentences(article._reader_fields(renew(e, source, [("context", 3)]), e))["context", 3]
    assert "紧邻后续观测" in prior
    assert after.replace("，占有效观测期数的12.50%", "") == prior
