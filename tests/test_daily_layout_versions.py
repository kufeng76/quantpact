"""Local templates own every protected sentence, including historical revisions."""
import json

import pytest

from quantpact import daily_article, daily_composition as writing, daily_versions
from quantpact.daily_evidence import bind
from daily_support import COPY
from test_daily_evidence import inputs
from test_daily_images import _edition
from daily_support import sample


def historical(monkeypatch, legacy_split):
    def panels(evidence, source=None):
        return writing._original_panels(evidence, legacy_split=legacy_split)
    monkeypatch.setattr(writing, "_panels", panels)


def generate(evidence):
    outline = writing.editorial_outline(evidence)
    return outline, writing.compose(evidence, outline, writing.parse_prose(COPY))


@pytest.mark.parametrize("recipe", writing._PLANS)
def test_first_block_marks_version_and_each_default_caption_matches_it(monkeypatch, recipe):
    e = _edition(recipe)[1] if recipe == "board_rank" else bind(*inputs(recipe))
    outline, article = generate(e)
    assert "{{read:" in article.blocks[0].text
    assert all("{{guide:" in s.caption for s in article.chart_specs)
    with monkeypatch.context() as earlier:
        historical(earlier, False)
        original, old = generate(e)
    assert outline == original
    assert old != article
    for source, other in ((old, article), (article, old)):
        assert writing.compose(e, outline, writing.parse_prose(COPY), source=source) == source
        for field in ("blocks", "chart_specs"):
            for n, item in enumerate(getattr(other, field)):
                items = list(getattr(source, field))
                if items[n] == item:
                    continue
                items[n] = item
                mixed = source.model_copy(update={field: tuple(items)})
                with pytest.raises(ValueError):
                    writing.compose(e, outline, writing.parse_prose(COPY), source=mixed)
                with pytest.raises(ValueError):
                    writing.editable(e, writing.parse_prose(COPY), source=mixed)
                with pytest.raises(ValueError):
                    daily_versions._apply(dict(article=mixed.model_dump(mode="json"), prose=COPY),
                                          daily_versions.Style(op="style", style="compact"), e, ())


@pytest.mark.parametrize("legacy", [True, False, None])
def test_correct_quotes_and_manual_variants_survive_each_streak_layout(monkeypatch, legacy):
    e = bind(*inputs("breadth_streak"))
    with monkeypatch.context() as earlier:
        if legacy is not None:
            historical(earlier, legacy)
        outline, source = generate(e)
    assert outline == writing.editorial_outline(e)
    assert writing.compose(e, outline, writing.parse_prose(COPY), source=source) == source
    assert source.blocks[1].text.startswith({True: "{{first_half_share}}", False: "{{period:first_half_share}}",
                                             None: "{{read:first_half_share}}"}[legacy])
    prose = writing.parse_prose(COPY)
    editable = writing.editable(e, prose, source=source)
    for block in source.blocks:
        sentences = list(daily_article.reader_sentences(daily_article.resolve_text(block.text, e)))
        for item in editable[block.block_id]:
            assert sentences[item["sentence"]-1][0] == item["quote"]
    target = editable["comparison"][0]
    objection = daily_article.Objection(block_id="comparison", sentence=target["sentence"], code="scope")
    critique = daily_article.Critique(copy_digest=daily_article.copy_digest(source),
                                      reviewed=tuple(b.block_id for b in source.blocks), objections=(objection,))
    edits = writing.Edits.model_validate_json(json.dumps({"edits": [
        dict(slot=target["slot"], quote=target["quote"], replacement="两段都只看各自的记录。")]}))
    with monkeypatch.context() as other_layout:
        historical(other_layout, legacy is not True)
        _, other = generate(e)
    # Identical prose and matching sentence offsets cannot transfer a review.
    with pytest.raises(ValueError):
        writing.redraft(e, prose, critique, edits, source=other)
    revised = writing.redraft(e, prose, critique, edits, source=source)
    updated = writing.compose(e, outline, revised, source=source)
    assert updated.blocks[1].text == source.blocks[1].text.replace(target["quote"], "两段都只看各自的记录。")
    assert updated.chart_specs == source.chart_specs
    article = source
    for variant in ("method", "original"):
        draft = dict(article=article.model_dump(mode="json"), prose=COPY)
        patch = daily_versions.Chart(op="chart", block_id="comparison", variant=variant)
        article, _ = daily_versions._apply(draft, patch, e, ())
        assert article.blocks == source.blocks and (article == source) == (variant == "original")


@pytest.mark.parametrize("field", ["caption", "facts"])
def test_protected_fragments_are_rebuilt_not_adopted(field):
    e = bind(*inputs("volume_breadth"))
    outline, article = generate(e)
    key, attr = ("chart_specs", "caption") if field == "caption" else ("blocks", "text")
    parts = list(getattr(article, key))
    parts[1] = parts[1].model_copy(update={attr: "临时改动" + getattr(parts[1], attr)})
    changed = article.model_copy(update={key: tuple(parts)})
    with pytest.raises(ValueError):
        writing.compose(e, outline, writing.parse_prose(COPY), source=changed)
    patch = daily_versions.Paragraph(op="paragraph", block_id="comparison", text="先从原名单核对边界并列。")
    with pytest.raises(ValueError):
        daily_versions._apply(dict(article=changed.model_dump(mode="json"), prose=COPY), patch, e, ())


def test_edit_and_restore_old_edition_without_changing_its_facts_or_figures(monkeypatch, tmp_path):
    with monkeypatch.context() as earlier:
        historical(earlier, False)
        service, job = sample(tmp_path)
        original = service.preview(job, 1)
    budget = service.jobs.budget(job)
    assert service.preview(job, 1) == original
    change = dict(op="paragraph", block_id="comparison", paragraph=2, text="先从原名单核对边界并列。")
    assert service.revise(job, 1, change).revision == 2
    edited = service.preview(job, 2)
    assert edited["article.html"] == original["article.html"].replace(COPY["comparison"][1].encode(),
                                                                    change["text"].encode())
    assert all(edited[k] == original[k] for k in original if k.endswith(".png"))
    assert service.revise(job, 2, dict(op="restore", revision=1)).revision == 3
    assert service.preview(job, 3) == original
    assert service.jobs.budget(job) == budget


def test_render_rechecks_the_selected_body_and_charts_together(monkeypatch, tmp_path):
    from quantpact.daily_controller import local_controller
    from daily_support import write

    service = local_controller(root=tmp_path)
    job = service.open()["job_id"]
    evidence = service._evidence(job, 1)
    _, charts = writing._original_panels(evidence)
    original = service._draft

    def mixed(*args):
        draft = original(*args)
        draft["article"]["chart_specs"][0] = charts[0].model_dump(mode="json")
        return draft

    monkeypatch.setattr(service, "_draft", mixed)
    assert write(service, job, 1)["state"] == "blocked"
    assert not service._result(job, 1, "edition")


# Historical turnover figures from the install drill and the subsequent
# three-panel release. These values must remain independent of the catalogue.
_FIRST = (
    ("把同向变化居前的成员单列", "剔除前后，净额怎么算", "剩余净额为{{value:rest_one}}。中间一档只剔除与原净额同向的成员。"),
    ("门槛和实际家数有多远", "换档时，哪些成员算在内", "中间一档实际剔除{{value:removed_one}}。边界并列时，同样幅度的成员都算在内。"),
    ("换个日期再做这道减法", "相邻观测的成交额差", "末期共同样本净变化为{{value:common_net}}。折线记录剔除前的差额，各期名单可能不同。"),
)
_NEXT = (
    "中间一档剩余净额为{{value:rest_one}}。各档都从原样本扣起，读剩余净额时都与原净额对照。",
    "中间一档实际剔除{{value:removed_one}}。同向候选不足时，横条会在预设刻线前停下。",
    "末期共同样本净变化为{{value:common_net}}。检验剔除后是否跨过零线，还要另算当时的剩余净额。",
)


def earlier_turnover(monkeypatch, version):
    from dataclasses import replace

    def panels(evidence, source=None):
        plans, charts = writing._original_panels(evidence)
        if version == "951ccc7f":
            plans = tuple(replace(p, heading=heading) for p, (heading, _, _) in zip(plans, _FIRST, strict=True))
            charts = tuple(c.model_copy(update=dict(title=title, caption=caption))
                           for c, (_, title, caption) in zip(charts, _FIRST, strict=True))
        else:
            captions = list(_NEXT)
            if version == "be8f95c":
                captions[1] = charts[1].caption
            charts = tuple(c.model_copy(update=dict(caption=v)) for c, v in zip(charts, captions, strict=True))
        return plans, charts

    monkeypatch.setattr(writing, "_panels", panels)
    if version == "951ccc7f":
        monkeypatch.setitem(writing._SUBTITLES, "turnover_concentration", _FIRST[0][0])


@pytest.mark.parametrize("version", ["951ccc7f", "0ef5f13", "be8f95c"])
def test_early_figures_survive_upgrade_with_local_variants(monkeypatch, tmp_path, version):
    with monkeypatch.context() as earlier:
        earlier_turnover(earlier, version)
        service, job = sample(tmp_path)
        original = service.preview(job, 1)
    old = service._draft(job, 1)["article"]
    assert service.revise(job, 1, dict(op="title", text="并列边界怎么读")).state == "private_only"
    assert service._draft(job, 2)["article"]["chart_specs"] == old["chart_specs"]
    patch = dict(op="chart", block_id="comparison")
    assert service.revise(job, 2, patch | dict(variant="method")).state == "private_only"
    assert service.revise(job, 3, patch | dict(variant="original")).state == "private_only"
    assert service._draft(job, 4)["article"] == service._draft(job, 2)["article"]
    assert service.revise(job, 4, dict(op="restore", revision=1)).state == "private_only"
    assert service.preview(job, 5) == original


@pytest.mark.parametrize("version", ["951ccc7f", "0ef5f13"])
def test_early_figures_require_the_complete_matching_set(monkeypatch, version):
    e = bind(*inputs("turnover_concentration"))
    with monkeypatch.context() as earlier:
        earlier_turnover(earlier, version)
        _, old = generate(e)
    _, recent = generate(e)
    _, pre_density = writing._original_panels(e)
    own = old.chart_specs[0]
    for chart in (recent.chart_specs[0], pre_density[0], own.model_copy(update=dict(caption=own.caption + "改动。")),
                  own.model_copy(update=dict(title="临时图题"))):
        mixed = old.model_copy(update=dict(chart_specs=(chart, *old.chart_specs[1:])))
        with pytest.raises(ValueError):
            daily_versions._edition_outline(mixed, e)
    with pytest.raises(ValueError):
        daily_versions._edition_outline(recent.model_copy(update=dict(chart_specs=old.chart_specs)), e)


@pytest.mark.parametrize("earlier", [True, False])
def test_unchanged_caption_does_not_authorize_an_arbitrary_title(monkeypatch, earlier):
    e = bind(*inputs("turnover_concentration"))
    if earlier:
        historical(monkeypatch, False)
    _, source = generate(e)
    chart = source.chart_specs[0].model_copy(update={"title": "临时图题"})
    changed = source.model_copy(update={"chart_specs": (chart, *source.chart_specs[1:])})
    with pytest.raises(ValueError):
        daily_versions._edition_outline(changed, e)
