"""Public readers must never count a chart locator as a numerical assertion."""
import pytest

from quantpact import daily_article as text
from test_daily_article import sample


def test_chart_locator_cannot_stand_in_for_body_evidence():
    article, evidence = sample()
    key = "guide:rest_one"
    assert text.TOKEN.findall("{{guide:rest_one}}") == [key]
    assert text.reference_id(key) == "rest_one"
    block = article.blocks[1]
    changed = block.model_copy(update={"text": block.text.replace("{{rest_one}}", "{{guide:rest_one}}")})
    article = article.model_copy(update={"blocks": (article.blocks[0], changed, article.blocks[2])})
    assert any(f.code == "reference" and f.block_id == "test" for f in text.validate_copy(article, evidence))


@pytest.mark.parametrize("marker", ["read:not_a_fact", "guide:not_a_fact", "read:contrast", "read:value:up_share"])
def test_unbound_layout_token_cannot_render(marker):
    _, evidence = sample()
    with pytest.raises(ValueError):
        text.resolve_text("{{" + marker + "}}", evidence)


@pytest.mark.parametrize("recipe", ["volume_breadth", "breadth_streak", "turnover_concentration",
                                    "ma20_breadth", "indicator_explainer", "board_rank"])
def test_plan_binds_each_task_to_local_output_and_checks_the_whole_story(tmp_path, recipe):
    import json
    from quantpact.daily_composition import writer_material
    from quantpact.daily_host import _prompt
    from quantpact.daily_policy import DailyPolicy
    from test_daily_images import _edition

    e = sample()[1] if recipe == "turnover_concentration" else _edition(recipe)[1]
    policy = DailyPolicy(tmp_path, e.issue.account_alias, None)
    body = writer_material(e, policy, synthetic=True)
    prompt = _prompt("copy", body)
    repair = _prompt("repair", writer_material(e, policy, synthetic=True, repair_scope={"comparison": {2}}))
    for request in (prompt, repair):
        assert "每段只增加一个结论" in request
        assert "原值" in request and "舍入" in request
        assert "读图位置" in request and "图注已给" in request
        assert "read:" not in request and "guide:" not in request
        assert e.issue.as_of not in request and e.issue.batch_digest not in request
        assert "每段两到三句" in request and "一千二百至一千八百字" in request
    for role in ("observation", "comparison", "context"):
        i = prompt.index(role + "节")
        assert prompt.index("\n"+role+" ") == prompt.index("\n", i)
    assert json.loads(repair.splitlines()[-1]) == {"changes": {"comparison": {"2": ""}}}
    assert "comparison 第2项" in repair
    assert "\nobservation " not in repair and "\ncontext " not in repair
    review = _prompt("critique", {"plots": {}, "editable": {}})
    assert all(term in review for term in ("read:", "guide:", "表外原文", "每处真实重复", "无法修改也照报"))


@pytest.mark.parametrize("flags,skip,expected", [
    ((0, 0, 1), None, "没有可验证的后续观测"),
    ((1, 0, 0), 1, "没有可验证的后续观测"),
    ((1, 1, 1), None, "可验证的后续均继续达标"),
    ((1, 0, 0), None, "达标后紧邻的有效观测未达标"),
])
def test_streak_search_reports_evaluable_pairs_before_drawing_a_conclusion(flags, skip, expected):
    from test_daily_story import DAYS, streak
    from quantpact import daily_composition as writing

    e = streak(flags, skip)
    old = text.resolve_text("{{counterexamples}}", e)
    line = writing._panels(e)[0][-1].facts
    assert "{{read:counterexamples}}" in line
    public = text.resolve_text(line, e)
    assert expected in public and "触发的日期" not in public
    assert text.resolve_text("{{counterexamples}}", e) == old
    assert len(list(text.reader_sentences(text.resolve_text("{{read:counterexamples}}", e)))) == 1
    if expected.startswith("达标后"):
        assert "触发日为" + DAYS[0] in public
    if expected.startswith("没有"):
        assert "均继续" not in public and "未发现" not in public


def test_common_search_separates_daily_and_matched_lists():
    from quantpact import daily_composition as writing
    from test_daily_story import proof

    e = proof("volume_breadth")
    body = text.resolve_text(writing._panels(e)[0][-1].facts, e)
    assert "日期为未发现" not in body
    assert "按后期" in body and "有交集" in body and "方向相反" in body


@pytest.mark.parametrize("token,series,kind", [
    ("guide:up_share", ("membership_contrast",), "ranking"),
    ("guide:up_share", ("daily_breadth",), "ranking"),
    ("read:up_share", ("daily_breadth",), "trend"),
])
def test_same_metric_is_not_the_same_chart_or_allowed_in_a_caption(token, series, kind):
    from quantpact import daily_composition as c
    from daily_support import COPY
    from test_daily_story import streak

    e = streak((1, 0, 0, 1))
    article = c.compose(e, c.editorial_outline(e), c.parse_prose(COPY))
    assert token in text.reference_texts(e)
    chart = article.chart_specs[0].model_copy(update={
        "series_ids": series, "kind": kind, "caption": "{{" + token + "}}。"
    })
    altered = article.model_copy(update={"chart_specs": (chart, *article.chart_specs[1:])})
    assert any(x.code == "series" and x.block_id == "chart.observation.caption"
               for x in text.validate_copy(altered, e))


def test_scope_of_each_chart_is_visible_to_the_reviewer(tmp_path):
    from quantpact import daily_composition as c
    from daily_support import COPY
    from test_daily_story import proof
    from test_daily_article import _editor_policy

    e = proof("volume_breadth")
    article = c.compose(e, c.editorial_outline(e), c.parse_prose(COPY))
    review = text.critique_material(article, e, _editor_policy(tmp_path, e.issue.account_alias))
    assert "最右" in review["display"]["geometry"]["comparison"]
    assert "标注" in review["display"]["geometry"]["observation"]
    assert "横条" in review["display"]["geometry"]["context"]


def test_every_eligible_pair_and_no_narrowing_is_not_a_second_zero_count():
    from quantpact import daily_composition as c
    from test_daily_story import A, DAYS, proof

    e = proof("volume_breadth", {day: {A: [11, 10, i + 1]} for i, day in enumerate(DAYS[:3])})
    result = text.resolve_text(c._panels(e)[0][-1].facts, e)
    assert "收窄0对" in result
    assert "排除了成交额不变或更小的0对" not in result
    assert "共用" in result and "按后期" in result


@pytest.mark.parametrize("recipe", ["volume_breadth", "breadth_streak", "ma20_breadth",
                                    "indicator_explainer", "board_rank"])
def test_review_bar_labels_follow_rendered_facts(tmp_path, recipe):
    from quantpact import daily_composition as c
    from daily_support import COPY
    from test_daily_images import _edition
    from test_daily_article import _editor_policy

    e = _edition(recipe)[1]
    article = c.compose(e, c.editorial_outline(e), c.parse_prose(COPY))
    review = text.critique_material(article, e, _editor_policy(tmp_path, e.issue.account_alias))
    for chart in article.chart_specs:
        if chart.kind != "ranking":
            continue
        hint = review["display"]["geometry"][chart.id]
        key = chart.series_ids[0]
        assert ("名次" in hint) == key.startswith("board_")
        assert ("中间列家数" in hint) == (key == "board_returns")
        assert ("分子分母" in hint) == (key in {"ma_and_daily", "first_half_comparison", "board_up_shares"})
        if key in {"historical_pairs", "denominators", "eligibility_partition", "breadth_range"}:
            assert "中间" not in hint


def test_identical_membership_points_back_without_repeating_the_observation():
    from quantpact import daily_composition as c
    from daily_support import COPY
    from test_daily_story import streak

    e = streak((0, 0, 1, 0))
    outline = c.editorial_outline(e)
    prose = c.parse_prose(COPY)
    current = c.compose(e, outline, prose)
    key = "{{read:same:common_up_share}}"
    last = current.blocks[-1]
    assert key in last.text
    assert "common_up_share" in outline.sections[-1].references
    label = text.resolve_text(key, e)
    assert "名单相同" in label and "上涨占比" in label and "%" not in label
    old = last.model_copy(update={"text": last.text.replace(key, "{{read:common_up_share}}")})
    legacy = current.model_copy(update={"blocks": (*current.blocks[:-1], old)})
    assert "末期2只中有1只收涨" in text.resolve_text(old.text, e)
    assert c.compose(e, outline, prose, source=legacy) == legacy
    assert c.compose(e, outline, prose, source=current) == current
    assert c.editable(e, prose, source=legacy) == c.editable(e, prose, source=current)
    bad = last.model_copy(update={"text": last.text + "{{read:common_up_share}}"})
    with pytest.raises(ValueError):
        c.compose(e, outline, prose, source=current.model_copy(update={"blocks": (*current.blocks[:-1], bad)}))


@pytest.mark.parametrize("before,after", [("AB", "AC"), ("AB", "A"), ("A", "AB")])
def test_matching_rates_do_not_imply_matching_membership(before, after):
    from quantpact import daily_composition as c
    from test_daily_story import A, B, C, DAYS, proof

    codes = {"A": A, "B": B, "C": C}
    e = proof("breadth_streak", {day: {codes[x]: [11, 10, 1] for x in group}
                                for day, group in zip(DAYS[:3], ("AB", before, after), strict=True)})
    panel = c._panels(e)[0][-1]
    assert "{{read:common_up_share}}" in panel.facts
    assert "末期1只中有1只收涨" in text.resolve_text(panel.facts, e)
    with pytest.raises(ValueError):
        text.resolve_text("{{read:same:common_up_share}}", e)


@pytest.mark.parametrize("error", ["missing", "move", "repeat", "old", "plain"])
def test_direct_render_rejects_dangling_and_mixed_intersection_references(error):
    from quantpact import daily_composition as c
    from daily_support import COPY
    from test_daily_story import streak

    e = streak((0, 1, 1, 0))
    a = c.compose(e, c.editorial_outline(e), c.parse_prose(COPY))
    key = "{{read:same:common_up_share}}"
    first, middle, last = (b.text for b in a.blocks)
    if error == "missing":
        first = first.replace("{{read:up_share}}", "{{streak}}")
    elif error == "move":
        middle += key
        last = last.replace(key, "")
    else:
        last += {"repeat": key, "old": "{{read:common_up_share}}", "plain": "{{common_up_share}}"}[error]
    blocks = tuple(b.model_copy(update={"text": t}) for b, t in zip(a.blocks, (first, middle, last), strict=True))
    assert any(f.code == "reference" for f in text.validate_copy(a.model_copy(update={"blocks": blocks}), e))


@pytest.mark.parametrize("key,change", [("exited", {"unit": "对"}), ("entered", {"comparison": None}),
                                         ("common_up_share", {"value": "49.99"})])
def test_matching_membership_needs_verified_counts_dates_and_rates(key, change):
    from test_daily_story import streak

    e = streak((0, 1, 0))
    facts = tuple(f.model_copy(update=change) if f.id == key else f for f in e.facts)
    with pytest.raises(ValueError):
        text.resolve_text("{{read:same:common_up_share}}", e.model_copy(update={"facts": facts}))
