import pytest

from quantpact import daily_article as article, daily_composition as writing
from quantpact.daily_controller import _repair_scope
from quantpact.daily_panels import is_planned
from test_daily_study_flow import draft, joint


@pytest.mark.parametrize("recipe", ["volume_breadth", "breadth_streak", "ma20_breadth"])
def test_version_locked_panel_recomposition(recipe):
    evidence = joint(recipe)
    outline = writing.editorial_outline(evidence)
    prose = draft()
    old = writing.compose(evidence, outline, prose)
    doc = writing.compose(evidence, outline, prose, planned=True)
    assert not is_planned(old) and is_planned(doc)
    for source in (old, doc):
        assert writing.compose(evidence, outline, prose, source=source) == source
        assert article.validate_copy(source, evidence) == []
    for blocks in ((doc.blocks[0], *old.blocks[1:]), (old.blocks[0], *doc.blocks[1:])):
        mixed = doc.model_copy(update=dict(blocks=blocks))
        assert any(i.code == "reference" for i in article.validate_copy(mixed, evidence))
        with pytest.raises(ValueError):
            writing.compose(evidence, outline, prose, source=mixed)


def test_causal_headline_repair_is_local_and_only_on_planned_copy():
    evidence = joint("volume_breadth")
    outline = writing.editorial_outline(evidence)
    prose = draft().model_copy(update={"alternatives": ("频率为何有别", "名单相同还能怎么比")})
    old = writing.compose(evidence, outline, prose)
    assert writing.compose(evidence, outline, prose, source=old) == old
    with pytest.raises(writing.WriterError) as err:
        writing.compose(evidence, outline, prose, planned=True)
    record = dict(feedback=err.value.feedback, working=prose.model_dump(mode="json"))
    assert _repair_scope(record, record) == {"alternatives": {1}}


@pytest.mark.parametrize("key", ["V2", "S1"])
def test_public_render_rejects_chart_swap_in_both_directions(key):
    from quantpact.daily_images import image_map
    from test_daily_proof import frozen
    evidence = frozen(key)
    outline = writing.editorial_outline(evidence)
    old, new = (writing.compose(evidence, outline, draft(), planned=flag) for flag in (False, True))
    assert old.chart_specs != new.chart_specs
    for source, donor in ((old, new), (new, old)):
        swapped = source.model_copy(update={"chart_specs": donor.chart_specs})
        assert any(i.code == "reference" for i in article.validate_copy(swapped, evidence))
        with pytest.raises(ValueError, match="配图|交叉图"):
            image_map(swapped, evidence, synthetic=True)
