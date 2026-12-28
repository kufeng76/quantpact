import base64
import json
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image, PngImagePlugin

from quantpact.daily_images import draw_assets
from quantpact.daily_policy import OperatorSettings, Preferences
from test_daily_article import sample, licensed


def test_public_bundle_excludes_private_material(tmp_path):
    from quantpact.daily_render import render, verified_files

    article, evidence = sample()
    policy = licensed(tmp_path)
    marker = "PRIVATE_SENTINEL"
    OperatorSettings(policy.root).set_preferences(Preferences(private_examples=(marker,), byline="林舟"))
    assets = draw_assets(article, evidence, synthetic=False)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("debug", marker)
    edited = BytesIO()
    Image.open(BytesIO(assets["cut"])).save(edited, format="PNG", pnginfo=meta)
    for bad in (assets | {"cut": edited.getvalue()}, assets | {"../"+marker: b""},
                assets | {"cut": assets["size"], "size": assets["cut"]}, dict(reversed(assets.items()))):
        with pytest.raises(ValueError):
            render(article, evidence, bad, policy)
    for extra in (marker, "<script>", "https://example.org", "{{none}}", "/Users/隐私"):
        chart, *rest = article.chart_specs
        bad = chart.model_copy(update={"caption": chart.caption + extra})
        with pytest.raises(ValueError):
            render(article.model_copy(update={"chart_specs": (bad, *rest)}), evidence, assets, policy)
    bundle = render(article, evidence, assets, policy, review={"debug": marker})
    files = verified_files(bundle, article, evidence, policy)
    assert marker in Path(bundle.private_manifest).read_text()
    with ZipFile(BytesIO(files.pop("reader.zip"))) as archive:
        assert archive.namelist() == list(files) == [
            "article.html", "article.md", "article.json", "cover.png", "01.png", "02.png", "03.png"]
        for name, raw in files.items():
            assert archive.read(name) == raw
            assert marker.encode() not in raw
            if name.endswith(".png"):
                assert not Image.open(BytesIO(raw)).info
            else:
                text = raw.decode()
                assert not any(term in text for term in ("<script", "http:", "https:", "{{", "../",
                                                          str(tmp_path), article.alternatives[0], article.evidence_digest))
                assert "林舟" in text and "不构成投资建议" in text


def test_same_offline_edition_and_channel_slots(tmp_path):
    from quantpact.daily_render import Reader, render, verified_files, wechat_parts

    article, evidence = sample()
    policy = licensed(tmp_path)
    assets = draw_assets(article, evidence, synthetic=False)
    bundle = render(article, evidence, assets, policy, revision=3)
    files = verified_files(bundle, article, evidence, policy)
    doc = Reader.model_validate_json(files["article.json"])
    assert Reader.model_json_schema() == json.loads(Path("evaluations/r29/reader-schema.json").read_text())
    html = files["article.html"].decode()
    md = files["article.md"].decode()
    assert list(map(base64.b64decode, re.findall(r'src="data:image/png;base64,([^"]+)"', html))) == list(assets.values())
    assert html.count('src=') == 4 and "href=" not in html
    assert re.findall(r'\]\((.*?png)\)', md) == ["cover.png", "01.png", "02.png", "03.png"]
    parts = wechat_parts(bundle, article, evidence, policy)
    assert [p for p in parts if isinstance(p, bytes)] == list(assets.values())[1:]
    channel = "".join(p for p in parts if isinstance(p, str))
    assert "src=" not in channel
    for text in (html, md, channel):
        assert doc.title == article.title and doc.title in text and "-2.00亿元" in text
        assert doc.summary in text and doc.footer in text
        pos = 0
        for block in doc.blocks:
            pos = text.index(block.heading, pos)
            for figure in block.figures:
                pos = text.index(figure.caption, pos)
    assert render(article, evidence, assets, policy, revision=3) == bundle
    assert render(article, evidence, assets, policy, revision=4).content_hash != bundle.content_hash


def test_mutation_and_revoke_block_reuse(tmp_path):
    from quantpact.daily_render import render, verified_files

    article, evidence = sample()
    policy = licensed(tmp_path)
    assets = draw_assets(article, evidence, synthetic=False)
    bundle = render(article, evidence, assets, policy)
    for bad in (bundle.model_copy(update={"public_files": ("../x",)}), bundle.model_copy(update={"revision": 2})):
        with pytest.raises(ValueError):
            verified_files(bad, article, evidence, policy)
    path = Path(bundle.private_manifest).parent / "reader" / "01.png"
    path.write_bytes(assets["size"])
    with pytest.raises(ValueError):
        verified_files(bundle, article, evidence, policy)
    path.write_bytes(assets["cut"])
    settings = OperatorSettings(policy.root)
    settings.set_preferences(Preferences(byline="https://隐私"))
    with pytest.raises(ValueError):
        render(article, evidence, assets, policy)
    settings.set_preferences(Preferences())
    settings.revoke("public_text")
    with pytest.raises(ValueError, match="未获"):
        verified_files(bundle, article, evidence, policy)


def test_rehearsal_is_local_only(tmp_path):
    from quantpact.daily_render import render, render_rehearsal, verified_files, wechat_parts

    article, evidence = sample()
    policy = licensed(tmp_path)
    OperatorSettings(policy.root).set_mode("rehearsal")
    assets = draw_assets(article, evidence, synthetic=True)
    with pytest.raises(ValueError):
        render(article, evidence, assets, policy)
    bundle = render_rehearsal(article, evidence, assets, policy)
    files = verified_files(bundle, article, evidence, policy, rehearsal=True)
    for name in ("article.html", "article.md", "article.json"):
        assert "合成演练，非真实行情，禁止上传" in files[name].decode()
    OperatorSettings(policy.root).set_mode("live")
    with pytest.raises(ValueError):
        wechat_parts(bundle, article, evidence, policy)
    with pytest.raises(ValueError):
        render(article, evidence, assets, policy)


def test_small_amounts_use_escaped_inequalities(tmp_path):
    from copy import deepcopy
    from quantpact.daily_check import recheck
    from quantpact.daily_evidence import bind, evidence_digest
    from quantpact.daily_recipes import compute
    from quantpact.daily_render import render, verified_files, wechat_parts
    from test_daily_recipes import batch, example, topic

    days = example()
    days["2025-01-21"] = deepcopy(days["2025-01-20"])
    days["2025-01-21"]["600000.SH"][2] = "1499999.99998"
    days["2025-01-21"]["600001.SH"][2] = "1500000.00001"
    issue, data = batch(days)
    selection = topic("turnover_concentration")
    evidence = bind(issue, selection, compute(issue, selection, data), recheck(issue, selection, data))
    article = sample()[0].model_copy(update={"evidence_digest": evidence_digest(evidence)})
    policy = licensed(tmp_path)
    bundle = render(article, evidence, draw_assets(article, evidence, synthetic=False), policy)
    files = verified_files(bundle, article, evidence, policy)
    channel = "".join(p for p in wechat_parts(bundle, article, evidence, policy) if isinstance(p, str))
    for view in (files["article.html"].decode(), files["article.md"].decode(), channel):
        assert "&lt;0.01亿元" in view and "&gt;-0.01亿元" in view
    assert "<0.01亿元" in files["article.json"].decode()
    from types import SimpleNamespace
    from quantpact.daily_jobs import DailyJobs
    from quantpact.wechat_drafts import MockDrafts, _article, audit, prepare
    doc, images = prepare(files, False)
    client = MockDrafts(SimpleNamespace(jobs=DailyJobs(policy.root, policy.account_alias)), "mock-demo")
    cover = client.upload(images[0], True)
    draft = _article(doc, False, cover, [client.upload(image, False) for image in images[1:]])
    assert "&lt;0.01亿元" in draft["content"] and "&gt;-0.01亿元" in draft["content"]
    assert not audit(draft, client.get(client.add(draft)))
    for bad in ("<b>", "<0.1亿元", ">0.01亿元", "<0.01亿元>", "<0.01亿元https://example.org"):
        raw = files["article.json"].decode().replace("<0.01亿元", bad)
        with pytest.raises(ValueError):
            prepare(files | {"article.json": raw}, False)


def test_private_review_and_rights_change(tmp_path):
    from quantpact.daily_policy import Grant
    from quantpact.daily_render import render, verified_files
    article, evidence = sample()
    policy = licensed(tmp_path)
    settings = OperatorSettings(policy.root)
    assets = draw_assets(article, evidence, synthetic=False)
    with pytest.raises(ValueError):
        render(article, evidence, assets, policy, review={"debug": ("not", "json")})
    assert not list(policy.root.glob("editions/*/manifest.json"))
    bundle = render(article, evidence, assets, policy)
    grant = Grant.model_validate_json(json.dumps(settings.read()["grants"][0]))
    settings.set_grant(grant.model_copy(update={"basis": "更新授权"}))
    with pytest.raises(ValueError):
        verified_files(bundle, article, evidence, policy)
    assert render(article, evidence, assets, policy).content_hash != bundle.content_hash


def test_chart_placement_tracks_reordered_blocks_across_formats(tmp_path):
    from quantpact.daily_render import Reader, render, verified_files, wechat_parts
    from quantpact.daily_types import Block

    article, evidence = sample()
    policy = licensed(tmp_path)
    lead, cuts, history = article.blocks
    net, size, trend = article.chart_specs
    before, after = cuts.text.split("{{rest_half}}")
    count = Block(block_id="count", heading="预设与实际", text=before)
    cuts = cuts.model_copy(update={"text": "{{rest_half}}" + after})
    article = article.model_copy(update={"blocks": (lead, count, cuts, history),
                                         "chart_specs": (size, net, trend)})
    assets = draw_assets(article, evidence, synthetic=False)
    swapped = article.model_copy(update={"blocks": (lead, cuts, count, history)})
    with pytest.raises(ValueError, match="图序"):
        render(swapped, evidence, assets, policy)

    for edition in (article, swapped.model_copy(update={"chart_specs": (net, size, trend)})):
        assets = draw_assets(edition, evidence, synthetic=False)
        bundle = render(edition, evidence, assets, policy)
        files = verified_files(bundle, edition, evidence, policy)
        doc = Reader.model_validate_json(files["article.json"])
        parts = wechat_parts(bundle, edition, evidence, policy)
        assert [p for p in parts if isinstance(p, bytes)] == list(assets.values())[1:]
        channel = "".join(p for p in parts if isinstance(p, str))
        assert not doc.blocks[0].figures
        for block in doc.blocks[1:]:
            figure, = block.figures
            assert figure.title == {count.heading: size.title, cuts.heading: net.title,
                                    history.heading: trend.title}[block.heading]
            for text in (files["article.html"].decode(), files["article.md"].decode(), channel):
                start = text.index(block.heading)
                end = min([text.index(other.heading) for other in doc.blocks
                           if text.index(other.heading) > start], default=len(text))
                assert figure.caption in text[start:end]


def test_ambiguous_figure_reference_requires_author_clarification(tmp_path):
    from quantpact.daily_render import render
    article, evidence = sample()
    lead, cuts, history = article.blocks
    extra = history.model_copy(update={"text": history.text + "{{removed_one}}。"})
    article = article.model_copy(update={"blocks": (lead, cuts, extra)})
    with pytest.raises(ValueError, match="对应段落不明确"):
        render(article, evidence, draw_assets(article, evidence, synthetic=False), licensed(tmp_path))


def test_unique_chart_location_does_not_waive_duplicate_check(tmp_path):
    from quantpact.daily_render import render

    article, evidence = sample()
    lead, cuts, history = article.blocks
    repeated = lead.text.split("？")[1].split("。")[0] + "。"
    assert "{{" not in repeated and len(repeated) >= 15
    extra = history.model_copy(update={"text": history.text + repeated})
    article = article.model_copy(update={"blocks": (lead, cuts, extra)})
    policy = licensed(tmp_path)
    with pytest.raises(ValueError, match="完全重复"):
        render(article, evidence, draw_assets(article, evidence, synthetic=False), policy)
    assert not (policy.root / "editions").exists()
