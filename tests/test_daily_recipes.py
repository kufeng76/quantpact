"""Hand-calculated synthetic cases. No operator or published market data required."""
import json
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from quantpact.common import checksum
from quantpact.daily_policy import DailyPolicy, Grant, OperatorSettings
from quantpact.daily_topics import SPECS, TopicSnapshot
from quantpact.daily_types import Check, Fact, IssueKey, Series, Topic
from quantpact.daily_recipes import Primary, compute, research
from quantpact.daily_check import Independent, recheck


def topic(recipe):
    question, required, contrast = SPECS[recipe]
    return Topic(id=recipe, recipe=recipe, question=question, required_facts=required,
                 score=75, contrast=contrast, reasons=(contrast,))


def batch(days, empty=(), cutoff=None):
    data = dict(source="tushare.daily", days=days, empty=list(empty))
    data["digest"] = checksum(data)
    day = cutoff or max(days)
    issue = IssueKey(account_alias="demo", column="合成", edition="daily", as_of=day,
                     issue_day=day, batch_digest=data["digest"])
    return issue, data


def example():
    # Seven stable names, three new names. Previous day all rose, now 6/10.
    days = {}
    for j in range(1, 21):
        rows = {}
        for i in range(10):
            code = f"600{i:03}.SH" if i < 7 or j < 20 else f"300{i:03}.SZ"
            close = "11" if j == 20 and i < 4 else "10"
            ref = "9" if j == 19 or (j == 20 and i >= 8) else "10"
            cash = [15, 15, 8, 10, 10, 10, 10, 10, 10, 10][i] if j == 20 else 10
            rows[code] = [close, ref, str(cash * 100000)]
        days[f"2025-01-{j:02}"] = rows
    return days


def study(recipe, days, *, expected="ok", **kwargs):
    issue, data = batch(days, **kwargs)
    question = topic(recipe)
    before = deepcopy(data)
    primary = compute(issue, question, data)
    control = recheck(issue, question, data)
    assert data == before
    assert type(primary) is Primary and type(control) is Independent
    assert primary == control
    assert primary["status"] == expected
    facts = primary["facts"]
    if expected == "ok":
        assert set(question.required_facts) <= facts.keys()
        assert all(Fact.model_validate(f).id == k and f["as_of"] <= issue.as_of for k, f in facts.items())
        for s in primary["series"]:
            assert set(Series.model_validate_json(json.dumps(s)).fact_ids) <= facts.keys()
        assert all(Check.model_validate(c) for c in primary["checks"])
        assert not any(c in json.dumps(primary) for c in days[issue.as_of])
    return facts


def test_denominators_ties_and_last_event():
    days = example()
    ma = study("ma20_breadth", days)
    assert ma["ma_above"]["value"] == "4"
    assert ma["ma_eligible"]["value"] == "7"
    assert ma["ma_not_above"]["value"] == "3"
    assert ma["ma_missing"]["value"] == "3"
    assert (ma["ma_share"]["numerator"], ma["ma_share"]["denominator"]) == ("4", "7")
    assert (ma["up_share"]["numerator"], ma["up_share"]["denominator"]) == ("6", "10")
    assert "previous_ma_share" not in ma

    cash = study("turnover_concentration", days)
    assert cash["common_net"]["value"] == "8"
    for cut in ("half", "one", "two"):
        assert cash["removed_" + cut]["value"] == "2"
        assert cash["rest_" + cut]["value"] == "-2"

    volume = study("volume_breadth", days)
    assert volume["pairs"]["value"] == "19"
    assert volume["events"]["value"] == "1"
    assert volume["observed"]["value"] == "0"
    assert volume["turnover"]["value"] == "108"
    assert volume["common_up_share"]["denominator"] == "7"
    assert volume["replacements"]["value"] == "1"
    assert volume["entered"]["value"] == volume["exited"]["value"] == "3"

    run = study("breadth_streak", days)
    assert run["streak"]["value"] == "2"
    assert run["first_half_share"]["value"] == "0"
    assert run["observed"]["value"] == "1"
    assert run["replacements"]["value"] == "1"

    explainer = study("indicator_explainer", days)
    assert explainer["stock_count"]["value"] == "10"
    assert explainer["ma_missing"]["value"] == "3"
    assert explainer["ma_share"]["denominator"] == "7"


def test_exact_board_ranks_include_flat_and_preserve_ties():
    rows = {"600001.SH": ["110", "100", "0"], "600002.SH": ["100", "100", "0"],
            "300001.SZ": ["105", "100", "0"], "688001.SH": ["105.001", "100", "0"]}
    f = study("board_rank", {"2025-01-01": rows})
    assert f["board_return"]["scope"].startswith("科创板")
    assert f["board_return"]["value"] == "5.001"
    assert f["board_return_rank_sh"]["value"] == f["board_return_rank_growth"]["value"] == "2"
    assert f["board_up_rank_star"]["value"] == f["board_up_rank_growth"]["value"] == "1"
    assert f["board_up_rank_sh"]["value"] == "3"
    assert f["board_up_share_sh"]["denominator"] == "2"
    assert f["board_up_share_sh"]["value"] == "50"


def test_observation_cutoff_gap_exact_half_and_future():
    days = example()
    for i in range(21, 26):
        days[f"2025-01-{i}"] = deepcopy(days["2025-01-20"])
    del days["2025-01-22"]
    days["2025-01-21"]["600000.SH"][0] = "10"
    days["2025-01-25"] = {"688999.SH": ["999", "1", "1"]}
    f = study("breadth_streak", days, empty=["2025-01-22"], cutoff="2025-01-24")
    assert f["streak"]["value"] == "2"
    assert f["gaps"]["value"] == "1"
    assert f["events"]["value"] == "4"
    assert f["observed"]["value"] == "3"
    assert f["window_max"]["value"] == "100"
    assert f["window_median"]["value"] == "0"
    assert f["window_min"]["value"] == "0"
    # A gap between two majorities must also end the run and censor follow-up.
    days["2025-01-21"]["600000.SH"][0] = "11"
    f = study("breadth_streak", days, empty=["2025-01-22"], cutoff="2025-01-24")
    assert f["streak"]["value"] == "2"
    assert f["observed"]["value"] == "3"


def test_sub_display_precision_reversal_and_prior_ma():
    days = example()
    days["2025-01-21"] = deepcopy(days["2025-01-20"])
    days["2025-01-21"]["600000.SH"][2] = "1499999.99999"
    days["2025-01-21"]["600001.SH"][2] = "1500000.00001"
    study("turnover_concentration", days, expected="missing")  # net zero
    days["2025-01-21"]["600000.SH"][2] = "1499999.99998"
    cash = study("turnover_concentration", days)
    assert Decimal(cash["common_net"]["value"]) == Decimal("-0.0000000001")
    assert Decimal(cash["rest_one"]["value"]) == Decimal("0.0000000001")
    ma = study("ma20_breadth", days)
    assert ma["previous_ma_share"]["as_of"] == "2025-01-20"
    assert ma["previous_ma_share"]["denominator"] == "7"


def test_no_intersection_or_history_or_example_is_not_zero():
    days = {"2025-01-01": {"600001.SH": ["10", "9", "3"]},
            "2025-01-02": {"600002.SH": ["10", "9", "5"]}}
    for recipe in SPECS:
        study(recipe, days, expected="missing")
    study("indicator_explainer", {f"2025-01-{j:02}": days["2025-01-01"] for j in range(1, 21)},
          expected="missing")
    days["2025-01-01"] = {"600002.SH": ["9", "8", "2"]}
    study("turnover_concentration", days, expected="missing")  # no remaining members


@pytest.mark.parametrize("recipe", SPECS)
def test_each_topic_detects_wrong_unit_denominator_date_and_rows(recipe):
    question = topic(recipe)
    issue, data = batch(example())
    primary = compute(issue, question, data)
    key = next(k for k, f in primary["facts"].items() if f["denominator"])
    for field, value in (("unit", "元"), ("as_of", "2025-01-21"),
                         ("denominator", str(1 + int(primary["facts"][key]["denominator"])))):
        corrupted = deepcopy(primary)
        corrupted["facts"][key][field] = value
        assert corrupted != recheck(issue, question, data)
    data["days"][issue.as_of]["600001.SH"][0] = "99"
    for fn in (compute, recheck):
        with pytest.raises(ValueError):
            fn(issue, question, data)


def test_recheck_is_independent_of_primary_aggregation(monkeypatch):
    from quantpact import daily_recipes
    issue, data = batch(example())
    question = topic("volume_breadth")
    correct = recheck(issue, question, data)
    original = daily_recipes.aggregate
    monkeypatch.setattr(daily_recipes, "aggregate", lambda *a: (0, original(*a)[1]))
    assert compute(issue, question, data) != correct
    assert recheck(issue, question, data) == correct
    bad = question.model_copy(update={"recipe": "custom"})
    assert compute(issue, bad, data)["status"] == recheck(issue, bad, data)["status"] == "unsupported"


@pytest.mark.parametrize("study", [False, True])
def test_research_locks_calendar_grant_and_one_published_batch(tmp_path, monkeypatch, study):
    from quantpact import daily_check
    issue, data = batch(example())
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    policy = DailyPolicy(tmp_path / "settings", "demo", None)
    snapshot = TopicSnapshot(tmp_path, issue, policy, "open")
    question = topic("volume_breadth")
    with pytest.raises(PermissionError):
        research(snapshot, question, study=study)
    settings = OperatorSettings(policy.root)
    settings.set_mode("live")
    settings.set_grant(Grant(action="local_research", account_alias="demo", basis="合成",
                             expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                             enabled=True, licensed=True))
    with pytest.raises(ValueError):
        research(replace(snapshot, calendar="unknown"), question, study=study)
    first, second = research(snapshot, question, study=study)
    assert first == second and first["status"] == "ok"
    original = daily_check.recheck

    def changed(*args, **kwargs):
        path.write_text(json.dumps(data, indent=2))
        return original(*args, **kwargs)

    monkeypatch.setattr(daily_check, "recheck", changed)
    with pytest.raises(ValueError, match="批次"):
        research(snapshot, question, study=study)


def test_series_units_and_board_return_ratio():
    issue, data = batch(example())
    vol = compute(issue, topic("volume_breadth"), data)
    for line in vol["series"]:
        assert len({vol["facts"][key]["unit"] for key in line["fact_ids"]}) == 1
    board = compute(issue, topic("board_rank"), data)["facts"]["board_return_sh"]
    assert board["numerator"] == "0.4" and board["denominator"] == "7"


def test_opposite_direction_with_replacement_and_distinct_tail_sizes():
    before, after = {}, {}
    for i in range(201):
        code = f"600{i:03}.SH"
        before[code] = ["10", "10", "100"]
        after[code] = ["10", "10", str(100 + max(0, 10-i))]
    before["300000.SZ"] = before["300001.SZ"] = ["11", "10", "0"]
    after["600000.SH"][0] = "11"
    days = {"2025-01-01": before, "2025-01-02": after}
    v = study("volume_breadth", days)
    assert v["opposite"]["value"] == "1" and v["events"]["value"] == "1"
    assert v["common_events"]["value"] == "0"
    cash = study("turnover_concentration", days)
    assert [cash["removed_" + k]["value"] for k in ("half", "one", "two")] == ["2", "3", "5"]
    assert [cash["rest_" + k]["value"] for k in ("half", "one", "two")] == ["0.00036", "0.00028", "0.00015"]


def test_no_eligible_prior_ma_is_a_missing_comparison():
    days = example()
    days["2025-01-21"] = deepcopy(days["2025-01-20"])
    days["2025-01-01"] = {"688999.SH": ["10", "10", "0"]}
    facts = study("ma20_breadth", days)
    assert facts["previous_ma_share"]["value"] is None
    assert facts["previous_ma_share"]["status"] == "missing"
    assert facts["ma_eligible"]["value"] == "7"


@pytest.mark.parametrize("bad", ["123", ["10", "11", "NaN"], ["abc", "11", "3"]])
def test_malformed_source_rejected_before_aggregation(bad):
    days = example()
    days[max(days)]["600000.SH"] = bad
    issue, data = batch(days)
    for fn in (compute, recheck):
        with pytest.raises(ValueError, match="行情"):
            fn(issue, topic("volume_breadth"), data)


@pytest.mark.parametrize(("field", "replacement"), [
    ("question", "成交放量后下一周的市场表现如何？"),
    ("contrast", "用全样本成交额与板块指数贡献对照"),
])
def test_unsupported_question_or_contrast_never_reuses_recipe(field, replacement):
    issue, data = batch(example())
    altered = topic("volume_breadth").model_copy(update={field: replacement})
    reports = [fn(issue, altered, data) for fn in (compute, recheck)]
    assert [report["status"] for report in reports] == ["unsupported", "unsupported"]
    assert all(not report["facts"] and not report["series"] for report in reports)
