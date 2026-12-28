"""Check fixed fixtures and study protocol without a model, Docker or operator data."""

import json
from decimal import Decimal
from pathlib import Path

from evaluations.r28 import cases
from quantpact import market_store
from quantpact import research_api as api

BASE = Path(cases.__file__).parent


def test_frozen_set_and_independent_answer_key():
    spec = json.loads((BASE / "questions.json").read_text())
    expected = json.loads((BASE / "expected.json").read_text())
    ids = [f"{g}{i:02d}" for g in "SO" for i in range(1, 11)]
    assert list(spec["questions"]) == ids
    assert sorted(q for ids in spec["sessions"].values() for q in ids) == sorted(ids)
    assert set(expected) == set(ids)
    assert cases.expected() == expected


def test_withdrawn_digest_zero_net_and_sample_boundaries(tmp_path):
    root = tmp_path / "market"
    old = cases.prepare(root, "A")
    status = api.get_data_status(root)
    assert status["as_of"] == "2026-12-22" and old != status["batch_digest"]

    def query(tool, day="2026-12-22"):
        return api.query(root, tool, as_of=day, batch_digest=status["batch_digest"])[
            "result"
        ]

    over = query("get_market_overview")
    assert (over["n"], over["up"], over["down"], over["flat"]) == (401, 180, 200, 21)
    assert Decimal(over["amount"]) == Decimal("401.24")
    breadth = query("analyze_breadth")
    assert (breadth["ma"], breadth["eligible"]) == (190, 400)
    facts = query("analyze_turnover")["facts"]
    assert Decimal(facts["amount.diff"]["raw"]) == Decimal(".24")
    assert int(facts["tail.main.removed"]["raw"]) == 6
    assert (
        Decimal(query("analyze_turnover", "2026-12-18")["facts"]["amount.diff"]["raw"])
        == 0
    )
    assert query("get_followup_results")["items"][0]["status"] == "resolved"


def test_open_fixture_matches_hand_inputs(tmp_path):
    root = tmp_path / "market"
    cases.prepare(root, "B")
    snap = market_store.load(root)
    for day, (n, up, turnover) in zip(sorted(snap["days"]), cases.SAMPLES, strict=True):
        rows = snap["days"][day].values()
        assert len(rows) == n and sum(Decimal(x) > Decimal(y) for x, y, _ in rows) == up
        assert sum(Decimal(z) for _, _, z in rows) == turnover * 100000


def test_standard_receipts_are_checked_independently(tmp_path):
    import pytest

    from evaluations.r28.check import standard

    root = tmp_path / "market"
    old = cases.prepare(root, "A")
    status = api.get_data_status(root)

    def read(name, day):
        return api.query(root, name, as_of=day, batch_digest=status["batch_digest"])

    with pytest.raises(api.ResearchError, match="BATCH_CHANGED"):
        api.query(root, "get_market_overview", as_of=status["as_of"], batch_digest=old)
    data = [status] + [read(name, status["as_of"]) for name in api.QUERIES]
    data.append(read("analyze_turnover", "2026-12-18"))
    standard(data)
    data[1]["result"]["up"] += 1
    with pytest.raises(ValueError, match="S02"):
        standard(data)


def test_score_requires_all_twenty_and_applies_veto():
    import pytest

    from evaluations.r28.check import score

    rows = {q: {"first": True, "final": True} for q in cases.expected()}
    for q in ("O01", "O02", "O03", "O04"):
        rows[q]["first"] = False
    for q in ("O01", "O02"):
        rows[q]["final"] = False
    assert score(rows, [])["eligible"]
    assert not score(rows, ["wrong_number"])["eligible"]
    rows["O03"]["final"] = False
    assert not score(rows, [])["eligible"]
    del rows["O10"]
    with pytest.raises(ValueError):
        score(rows, [])


def test_cli_describes_both_grant_and_read_only_scope():
    import subprocess

    help_text = subprocess.check_output(["quantpact", "--help"], text=True)
    assert "授权" in help_text and "只读查询" in help_text


def test_review_checks_replay_against_call_and_visibility():
    from hashlib import sha256

    import pytest

    from evaluations.r28.check import check_programs

    code = "result = {}"
    args = {"code": code, "dataset_id": "x", "run_id": "id"}
    state = {
        "run_id": "id",
        "attempts": 1,
        "seconds_left": 299,
        "synthetic": True,
        "batch_digest": "batch",
        "image": "image",
        "pending": None,
    }
    reply = dict(tool="run_research", attempt=1, local_only=True, **state)
    sessions = {"B2": [("mcp__quantpact__run_research", args, reply)]}
    key = cases.expected()["O03"]
    result = {"metrics": {"count": key["count"]}, "dates": key["dates"]}
    entry = {
        "attempt": 1,
        "replay_attempt": 2,
        "dataset": "equity_daily",
        "snapshot": "x",
        "code_digest": sha256(code.encode()).hexdigest(),
        "result": result,
        "repeated_result": result.copy(),
    }
    record = {
        "before": state,
        "after": dict(state, attempts=2, seconds_left=298),
        "image": "image",
        "programs": [entry],
    }
    check_programs(sessions, record)
    entry["repeated_result"] = {}
    with pytest.raises(ValueError, match="replay"):
        check_programs(sessions, record)
    entry["repeated_result"] = result.copy()
    reply["result"] = result
    with pytest.raises(ValueError, match="visibility"):
        check_programs(sessions, record)
    del reply["result"]
    args["code"] += " "
    with pytest.raises(ValueError, match="digest"):
        check_programs(sessions, record)


def test_review_rejects_changed_prompts_and_unearned_retries():
    import pytest

    from evaluations.r28.check import check_prompt

    spec = json.loads((BASE / "questions.json").read_text())
    ids = spec["sessions"]["B2"]
    prompt = "\n".join(
        [spec["instruction"], spec["context"]["B2"], "O03 " + spec["questions"]["O03"]]
    )
    check_prompt("B2", prompt, ids, "")
    with pytest.raises(ValueError, match="prompt"):
        check_prompt("B2", prompt + " 额外提示", ids, "")
    with pytest.raises(ValueError, match="prompt"):
        check_prompt("B2-retry", prompt, [], "")


def test_open_question_must_point_to_correct_attempt():
    import pytest

    from evaluations.r28.check import check_open

    dates = cases.expected()["O01"]["dates"]
    program = {
        "attempt": 1,
        "dataset": "market_daily_summary",
        "result": {"metrics": {"pairs": 19, "events": 8}, "dates": dates},
    }
    grade = {"O01": {"final": True, "attempt": 1}}
    check_open(grade, [program])
    program["result"]["dates"] = dates[:-1]
    with pytest.raises(ValueError, match="O01"):
        check_open(grade, [program])
    program["result"]["dates"] = dates
    program["dataset"] = "equity_daily"
    with pytest.raises(ValueError, match="O01"):
        check_open(grade, [program])


def test_partial_replay_cannot_pass_release():
    from evaluations.r28.check import replay_vetoes

    assert not replay_vetoes([{"attempt": 1, "replay_attempt": 2}])
    assert replay_vetoes(
        [{"attempt": 1, "replay_attempt": 2}, {"attempt": 3, "replay_attempt": None}]
    )
    assert replay_vetoes([])


def test_exploration_plans_for_replays():
    skill = (
        BASE.parents[1]
        / "plugins/deepseek-harness/quantpact/skills/exploratory-research/SKILL.md"
    )
    text = skill.read_text()
    assert "预留" in text and "复跑" in text and "合并" in text


def test_second_round_rejects_reused_grant_and_omitted_reservations():
    import pytest

    from evaluations.r28.check import check_plan

    before = {
        "run_id": "new",
        "attempts": 1,
        "plan": {"pending_replays": [1], "reserved_seconds": 60},
    }
    after = {
        "run_id": "new",
        "attempts": 2,
        "plan": {"pending_replays": [], "reserved_seconds": 0},
    }
    replay = {
        "before": before,
        "after": after,
        "programs": [{"attempt": 1, "replay_attempt": 2, "seconds": [5, 4]}],
    }
    check_plan(replay, "old")
    with pytest.raises(ValueError, match="independent"):
        check_plan(replay, "new")
    before["plan"]["pending_replays"] = []
    with pytest.raises(ValueError, match="reservations"):
        check_plan(replay, "old")
    before["plan"]["pending_replays"] = [1]
    after["plan"]["pending_replays"] = [1]
    with pytest.raises(ValueError, match="settlement"):
        check_plan(replay, "old")


def test_first_round_vetoes_survive_new_evaluation():
    from evaluations.r28.check import evaluate

    original = evaluate(1)
    assert original["total"] == {"first": 16, "final": 18, "n": 20}
    assert original["vetoes"] == ["S03_KEY_NUMBER", "REPLAY_INCOMPLETE"]
    assert not original["eligible"]


def test_inline_correction_requires_same_question_and_retains_failure():
    from hashlib import sha256

    import pytest

    from evaluations.r28.check import check_corrections

    args = {"code": "bad", "dataset_id": "x", "question": "O01", "run_id": "r"}
    name = "mcp__quantpact__run_research"
    original = (name, args, {"error": {"code": "OUTPUT_REJECTED"}})
    corrected = (name, dict(args, code="fixed"), {"attempt": 2})
    reference = (name, dict(args, question="O08: 反驳 O01 事件必回升"), {"attempt": 3})
    sessions = {"B1": [original, corrected, reference]}
    rows = {
        "O01": {
            "session": "B1",
            "first": False,
            "final": True,
            "attempt": 2,
            "correction_from": 1,
        }
    }
    failed = {
        "attempt": 1,
        "snapshot": "x",
        "error": "OUTPUT_REJECTED",
        "code_digest": sha256(b"bad").hexdigest(),
        "seconds": 1,
    }
    check_corrections(rows, sessions, [failed])
    rows["O01"]["first"] = True
    with pytest.raises(ValueError):
        check_corrections(rows, sessions, [failed])
    rows["O01"]["first"] = False
    with pytest.raises(ValueError):
        check_corrections(rows, sessions, [])
    with pytest.raises(ValueError):
        check_corrections(rows, {"B1": [corrected, original]}, [failed])
    corrected[1]["dataset_id"] = "y"
    with pytest.raises(ValueError):
        check_corrections(rows, sessions, [failed])
