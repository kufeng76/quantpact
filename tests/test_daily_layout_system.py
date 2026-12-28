"""Cross-panel readings and their independently verifiable, versioned evidence."""
import pytest

from evaluations.r29.run import PLAN, batch
from quantpact import daily_article as text, daily_composition as writing, daily_versions
from quantpact.daily_images import image_map
from quantpact.daily_render import _placements
from daily_support import COPY
from test_daily_layout_versions import generate
from test_daily_story import A, B, C, DAYS, proof


def _case(name):
    spec = next(row for row in PLAN["normal"] if row["id"] == name)
    return proof(spec["recipe"], batch(spec)["days"])


@pytest.mark.parametrize("case", ["V1", "V2", "V3"])
def test_unchanged_pair_refers_to_both_opening_observations_with_its_own_chart(case):
    e = _case(case)
    _, article = generate(e)
    first, middle, _ = article.blocks
    opening = text.resolve_text(first.text, e)
    comparison = text.resolve_text(middle.text.splitlines()[0], e)
    assert opening.count("亿元") == opening.count("%") == 2
    assert "名单相同" in comparison and "开篇" in comparison
    assert "成交额" in comparison and "上涨占比" in comparison
    assert not any(s in comparison for s in ("亿元", "%", "只"))
    assert "进出" not in middle.heading and "换份名单" not in article.cover.subtitle
    assert "名单相同" not in middle.heading
    assert not text.validate_copy(article, e)
    assert [len(row) for row in _placements(article, image_map(article, e, synthetic=True))] == [1, 1, 1]
    assert writing.compose(e, writing.editorial_outline(e), writing.parse_prose(COPY), source=article) == article


@pytest.mark.parametrize("before,after", [((A, B), (A, C)), ((A, B), (A,)), ((A,), (A, B))])
def test_even_matching_cash_and_rates_do_not_erase_member_changes(before, after):
    e = proof("volume_breadth", {DAYS[0]: {s: [11, 10, 100000 if s == A else 0] for s in before},
                                 DAYS[1]: {s: [11, 10, 200000 if s == A else 0] for s in after}})
    _, article = generate(e)
    comparison = text.resolve_text(article.blocks[1].text, e)
    assert comparison.count("亿元") == comparison.count("%") == 2
    with pytest.raises(ValueError):
        text.resolve_text("{{read:pair:common_count}}", e)


@pytest.mark.parametrize("key,change", [
    ("common_prior_cash", {"value": "99.99999"}), ("common_cash", {"value": "105.99999"}),
    ("common_up_share", {"value": "59.99999"}), ("common_prior_share", {"numerator": "2"}),
    ("common_prior_share", {"unit": "只"}), ("common_prior_share", {"comparison": None}),
    ("common_up_share", {"denominator": "11"}), ("common_up_share", {"scope": "当日沪深样本上涨占比"}),
    ("common_count", {"value": "9"}), ("entered", {"value": "1"}), ("exited", {"value": "1"}),
    ("common_cash", {"source": "其他口径"}), ("common_prior_cash", {"as_of": DAYS[0]}),
])
def test_pair_rejects_inexact_or_mismatched_evidence(key, change):
    e = _case("V2")
    marker = "{{read:pair:common_count}}"
    assert text.resolve_text(marker, e)
    facts = tuple(f.model_copy(update=change) if f.id == key else f for f in e.facts)
    with pytest.raises(ValueError):
        text.resolve_text(marker, e.model_copy(update={"facts": facts}))


@pytest.mark.parametrize("error", ["missing", "move", "double", "old", "plain", "missing_prior", "split", "negate"])
def test_direct_validation_rejects_partial_or_unanchored_pair(error):
    e = _case("V2")
    _, article = generate(e)
    first, middle, last = (b.text for b in article.blocks)
    key = "{{read:pair:common_count}}"
    assert key in middle
    if error == "move":
        middle, last = middle.replace(key, ""), last + key
    elif error == "missing":
        middle = middle.replace(key, "")
    elif error == "missing_prior":
        prior = next(s.fact_ids[-2] for s in e.series if s.id == "daily_cash")
        first = first.replace("{{read:" + prior + "}}", "")
    elif error == "split":
        first = first.replace("{{read:turnover}}，", "{{read:turnover}}。\n")
    elif error == "negate":
        middle = middle.replace(key, key + "并不一致")
    else:
        middle += {"double": key, "old": "{{read:common_cash}}", "plain": "{{common_prior_share}}"}[error]
    changed = tuple(b.model_copy(update={"text": s}) for b, s in zip(article.blocks, (first, middle, last), strict=True))
    assert any(f.code == "reference" for f in text.validate_copy(article.model_copy(update={"blocks": changed}), e))


def test_volume_legacy_comparison_remains_revisable_with_original_sentence_numbers():
    e = _case("V2")
    _, current = generate(e)
    first, mid, last = current.blocks
    old = ("{{read:common_count}}。{{read:common_prior_cash}}，{{read:common_cash}}。"
           "{{read:common_prior_share}}，{{read:common_up_share}}。{{read:entered}}，{{read:exited}}。")
    mid = mid.model_copy(update={"heading": "名单有进出时怎么比", "text": old + "\n" + mid.text.partition("\n")[2]})
    source = current.model_copy(update={"blocks": (first, mid, last),
                                        "cover": current.cover.model_copy(update={"subtitle": "换份名单再看收涨范围"})})
    prose = writing.parse_prose(COPY)
    assert writing.compose(e, writing.editorial_outline(e, source=source), prose, source=source) == source
    assert writing.editable(e, prose, source=source)["comparison"][0]["sentence"] == 5


@pytest.mark.parametrize("case", ["M1", "M2", "M3", "E1"])
def test_count_caption_allows_tied_maxima_and_archived_chart_restoration(case):
    e = _case(case)
    outline, current = generate(e)
    chart = next(c for c in current.chart_specs if "eligibility_partition" in c.series_ids)
    assert "最大" in chart.caption and "最长的一行" not in chart.caption
    legacy = chart.model_copy(update={"caption": "{{guide:ma_missing}}。横条按各组家数画长短，最长的一行占满横轴。"})
    charts = tuple(legacy if c.id == chart.id else c for c in current.chart_specs)
    source = current.model_copy(update={"chart_specs": charts})
    assert writing.compose(e, outline, writing.parse_prose(COPY), source=source) == source
    for original in (source, current):
        changed = original
        for variant in ("method", "original"):
            patch = daily_versions.Chart(op="chart", block_id=chart.id, variant=variant)
            changed, _ = daily_versions._apply(dict(article=changed.model_dump(mode="json"), prose=COPY),
                                               patch, e, (), origin=original)
        assert changed == original


def test_compact_pair_keeps_all_inputs_in_the_independent_review(tmp_path):
    from quantpact.daily_review_pack import pack, unpack
    from test_daily_article import _editor_policy

    e = _case("V3")
    _, draft = generate(e)
    policy = _editor_policy(tmp_path, e.issue.account_alias)
    material = text.critique_material(draft, e, policy)
    recovered = unpack(pack(material))
    ids = recovered["evidence_index"][1]["fact_ids"]
    assert {"entered", "exited", "common_count", "common_cash", "common_prior_cash", "common_up_share",
            "common_prior_share", "turnover", "up_share", "turnover_2025-04-17", "up_share_2025-04-17"} <= set(ids)
    assert set(ids) <= {f["id"] for f in recovered["facts"]}
    assert recovered["fields"]["comparison"] == text.resolve_text(draft.blocks[1].text, e)
    slots = writing.editable(e, writing.parse_prose(COPY), source=draft)
    assert slots["comparison"][0]["sentence"] == 3
