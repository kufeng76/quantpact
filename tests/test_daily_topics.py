import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from quantpact.common import checksum
from quantpact.daily_policy import DailyPolicy, Grant, OperatorSettings
from quantpact.daily_topics import HistoryEntry, TopicSnapshot, rank, rank_with_audit
from quantpact.daily_types import IssueKey


def setup_batch(tmp_path, days, **issue_fields):
    data = dict(days=days, empty=[], source="tushare.daily")
    digest = checksum(data)
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(dict(data, digest=digest)))
    path.chmod(0o600)
    day = max(days)
    issue = IssueKey(**(dict(account_alias="demo", column="演练", issue_day=day,
                            edition="daily", as_of=day, batch_digest=digest) | issue_fields))
    settings = OperatorSettings(tmp_path / "settings")
    settings.set_mode("live")
    settings.set_grant(Grant(action="local_research", account_alias="demo", basis="合成样本",
                             expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                             enabled=True, licensed=True))
    return TopicSnapshot(tmp_path, issue, DailyPolicy(settings.root, "demo", None), "open")


def prior_record(snapshot, day, recipe):
    issue = snapshot.issue.model_copy(update={"issue_day": day, "as_of": day})
    return rank_with_audit(replace(snapshot, issue=issue), (), {}).history_entries[recipe]


def test_novelty_never_overrides_missing_contrast(tmp_path):
    days = {"2025-01-01": {"600001.SH": ["11", "10", "9"]},
            "2025-01-02": {"600002.SH": ["12", "10", "18"]}}
    snapshot = setup_batch(tmp_path, days)
    audit = rank_with_audit(snapshot, (), {})
    assert "缺少必要对照" in audit.rejected["volume_breadth"]
    assert all(topic.recipe != "volume_breadth" for topic in rank(snapshot, (), {}))


FIXTURE = json.loads((Path(__file__).parents[1] / "evaluations/r29/topics.json").read_text())


def scenario(case):
    days = {}
    periods = case.get("periods", 12)
    for i in range(periods):
        d = str(date(2025, 1, 1) + timedelta(days=i))
        levels = case["last"] if i == periods-1 else (
            case.get("previous", case["base"]) if i == periods-2 else case["base"])
        # Historical turnover rises, making each earlier breadth change comparable.
        cash = case["cash"] if i == periods-1 else [10 + i * step for step in
                                                  case.get("cash_steps", [1] * 4)]
        days[d] = {c: [str(10 + level), "10", str(value)]
                   for c, level, value in zip(FIXTURE["codes"], levels, cash)}
    return days


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["name"])
def test_rank_cases(tmp_path, case):
    days = scenario(case)
    snapshot = setup_batch(tmp_path, days)
    history = ([prior_record(snapshot, sorted(days)[-2], case["repeat"])] if "repeat" in case else [])
    topics = rank(snapshot, history, {})
    assert topics == rank(snapshot, history, {})
    assert [topic.recipe for topic in topics] == case.get("expected", [])
    if history:
        assert "反转" in next(t for t in topics if t.recipe == case["repeat"]).reasons[-1]


def test_local_grant_calendar_and_digest_gates(tmp_path):
    snapshot = setup_batch(tmp_path, scenario(FIXTURE["cases"][2]))
    assert not rank(replace(snapshot, calendar="unknown"), (), {})
    wrong = snapshot.issue.model_copy(update={"batch_digest": "f"*64})
    assert not rank(replace(snapshot, issue=wrong), (), {})
    assert not rank_with_audit(snapshot, (), {}, clock=lambda: datetime.now(timezone.utc) +
                              timedelta(days=2)).topics
    OperatorSettings(snapshot.policy.root).revoke("local_research")
    assert "许可" in rank_with_audit(snapshot, (), {}).rejected["board_rank"]


def test_holiday_requires_verified_denominator_example(tmp_path):
    days = scenario(FIXTURE["cases"][0] | {"periods": 22})
    closed = setup_batch(tmp_path, days, edition="explain", issue_day="2025-01-26")
    assert not rank(replace(closed, calendar="closed"), (), {})
    days[max(days)]["600002.SH"] = ["12", "10", "11"]
    snapshot = setup_batch(tmp_path, days, edition="explain", issue_day="2025-01-26")
    assert not rank(snapshot, (), {})
    assert not rank(replace(snapshot, calendar="unknown"), (), {})
    assert not rank(replace(snapshot, calendar="closed", weekends=False), (), {})
    audit = rank_with_audit(replace(snapshot, calendar="closed"), (), {})
    assert "coverage_history" in audit.available["indicator_explainer"]["charts"]
    assert "previous_coverage_recount" in audit.available["indicator_explainer"]["checks"]
    pick, = audit.topics
    assert pick.recipe == "indicator_explainer"
    assert pick.score == 70.5


def test_recent_repeat_needs_new_information_and_extreme_needs_a_prior_observation(tmp_path):
    days = scenario(FIXTURE["cases"][2])
    snapshot = setup_batch(tmp_path, days)
    # Even the most significant jump cannot justify a repeat against absent older evidence.
    unavailable = HistoryEntry("volume_breadth", "2024-12-01")
    audit = rank_with_audit(snapshot, [unavailable], {"volume_breadth": "preferred"})
    assert "撞题" in audit.rejected["volume_breadth"]
    # Latest signed value is strictly below historical moves, against a dated prior article.
    known = prior_record(snapshot, sorted(days)[-2], "volume_breadth")
    chosen = rank(snapshot, [known], {"volume_breadth": "preferred"})
    assert "端部" in next(t for t in chosen if t.recipe == known.recipe).reasons[-1]
    flat = setup_batch(tmp_path, scenario(FIXTURE["cases"][0]))
    previous = HistoryEntry("breadth_streak", sorted(days)[-2])
    assert "撞题" in rank_with_audit(flat, [previous], {}).rejected["breadth_streak"]


def test_short_window_ties_and_no_future_data(tmp_path):
    days = scenario(FIXTURE["cases"][2] | {"periods": 5})
    snapshot = setup_batch(tmp_path, days)
    audit = rank_with_audit(snapshot, (), {})
    assert audit.components["volume_breadth"]["change"] == 0
    days["2025-01-30"] = {"688008.SH": ["100", "1", "999"]}
    future_batch = setup_batch(tmp_path, days, issue_day=snapshot.issue.issue_day,
                               as_of=snapshot.issue.as_of)
    later = rank_with_audit(future_batch, (), {})
    assert later.history_entries != audit.history_entries
    assert replace(later, history_entries={}) == replace(audit, history_entries={})


def test_same_batch_at_return(tmp_path, monkeypatch):
    from quantpact import market_store
    snapshot = setup_batch(tmp_path, scenario(FIXTURE["cases"][2]))
    original = market_store.require_same_source
    def change_batch(root, raw):
        (root / "latest.json").write_text("{}")
        original(root, raw)
    monkeypatch.setattr(market_store, "require_same_source", change_batch)
    with pytest.raises(ValueError, match="批次已改变"):
        rank(snapshot, (), {})


def test_component_values_tie_break_and_preference(tmp_path):
    case = FIXTURE["cases"][-1]
    days = scenario(case)
    snapshot = setup_batch(tmp_path, days)
    prior = prior_record(snapshot, sorted(days)[-2], "volume_breadth")
    audit = rank_with_audit(snapshot, [prior], {})
    assert audit.components["volume_breadth"] == dict(evidence=1, change=1, novelty=0,
                                                       relevance=0.7, readability=1)
    assert [t.score for t in audit.topics] == [95.5, 95.5, 75.5]
    assert audit.topics[0].id < audit.topics[1].id
    filtered = rank(snapshot, [prior], {"volume_breadth": "avoid"})
    assert all(t.recipe != "volume_breadth" for t in filtered)


def test_ma20_requires_eligible_members_and_tracks_short_history(tmp_path):
    days = scenario(FIXTURE["cases"][0] | {"periods": 22})
    days[max(days)]["600099.SH"] = ["10", "10", "15"]
    snapshot = setup_batch(tmp_path, days)
    audit = rank_with_audit(snapshot, (), {"ma20_breadth": "preferred"})
    assert audit.topics[0].recipe == "ma20_breadth"
    assert audit.components["ma20_breadth"]["change"] == 0
    assert "回退" in audit.rejected["indicator_explainer"]


def test_missing_revision_evidence(tmp_path):
    days = scenario(FIXTURE["cases"][0])
    snapshot = setup_batch(tmp_path, days)
    data = json.loads((tmp_path / "latest.json").read_text())
    data.pop("digest")
    data["last_revision"] = "b"*64
    digest = checksum(data)
    (tmp_path / "latest.json").write_text(json.dumps(dict(data, digest=digest)))
    snapshot = replace(snapshot, issue=snapshot.issue.model_copy(update={"batch_digest": digest}))
    audit = rank_with_audit(snapshot, (), {})
    assert not audit.topics
    assert set(audit.rejected.values()) == {"缺少修订依据"}


def test_long_closure_uses_only_previously_unused_topics(tmp_path):
    days = scenario(FIXTURE["cases"][0] | {"periods": 22})
    days[max(days)]["600099.SH"] = ["10", "10", "1"]
    snapshot = setup_batch(tmp_path, days, edition="explain", issue_day="2025-01-31")
    snapshot = replace(snapshot, calendar="closed", long_closure=True)
    assert rank(snapshot, (), {})[0].recipe == "indicator_explainer"
    history = [HistoryEntry("indicator_explainer", "2024-12-01")]
    history += [HistoryEntry("board_rank", "2025-01-01")] * 10
    audit = rank_with_audit(snapshot, history, {})
    assert not audit.topics
    assert "长假" in audit.rejected["indicator_explainer"]


def test_historical_zero_net_changes_count_without_valid_tail_charts(tmp_path):
    days = scenario(FIXTURE["cases"][-1] | {"cash_steps": [0] * 4})
    snapshot = setup_batch(tmp_path, days)
    audit = rank_with_audit(snapshot, (), {})
    assert audit.components["turnover_concentration"]["change"] == 1
    topic = next(t for t in audit.topics if t.recipe == "turnover_concentration")
    assert "10 期" in topic.reasons[1]


def test_first_ma_case_has_no_history_chart_or_historical_check(tmp_path):
    days = scenario(FIXTURE["cases"][0] | {"periods": 20})
    days[max(days)]["600099.SH"] = ["10", "10", "1"]
    snapshot = setup_batch(tmp_path, days, edition="explain", issue_day="2025-01-25")
    audit = rank_with_audit(replace(snapshot, calendar="closed"), (), {})
    assert not audit.topics
    parts = audit.components["indicator_explainer"]
    assert parts["readability"] == pytest.approx(2/3)
    assert parts["evidence"] == pytest.approx(2/3)
    assert audit.available["indicator_explainer"]["charts"] == (
        "eligibility_partition", "daily_and_ma_denominators")
    assert "previous_coverage_recount" not in audit.available["indicator_explainer"]["checks"]


def test_revised_prior_direction_cannot_create_a_repeat_exception(tmp_path):
    case = FIXTURE["cases"][-1]
    days = scenario(case)
    previous_day = sorted(days)[-2]
    # The previous published move was positive. A later batch revises it to negative.
    original = {k: dict(v) for k, v in days.items() if k <= previous_day}
    original[previous_day] = {k: ["12", "10", row[2]] for k, row in original[previous_day].items()}
    before = setup_batch(tmp_path, original)
    record = rank_with_audit(before, (), {}).history_entries["volume_breadth"]
    assert record.batch_digest == before.issue.batch_digest
    snapshot = setup_batch(tmp_path, days)
    audit = rank_with_audit(snapshot, [record], {})
    assert "撞题" in audit.rejected["volume_breadth"]


def test_prior_edition_record_allows_reversal_across_an_unrevised_append(tmp_path):
    days = scenario(FIXTURE["cases"][-1])
    previous = sorted(days)[-2]
    old = setup_batch(tmp_path, {d: rows for d, rows in days.items() if d <= previous})
    record = rank_with_audit(old, (), {}).history_entries["volume_breadth"]
    assert record.signed_change == "-1/2"
    current = setup_batch(tmp_path, days)
    assert current.issue.batch_digest != record.batch_digest
    picks = rank(current, [record], {})
    assert "反转" in next(t for t in picks if t.recipe == record.recipe).reasons[-1]
    unbound = HistoryEntry(record.recipe, previous)
    assert "撞题" in rank_with_audit(current, [unbound], {}).rejected[record.recipe]
