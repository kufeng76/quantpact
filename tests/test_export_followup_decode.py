from unittest.mock import patch

from quantpact import followup, research_context
from test_export_concurrency import prepare


def test_locked_followup_only_reuses_identical_bytes(tmp_path):
    _, body, data, _ = prepare(tmp_path, special="freeze")
    path = next((tmp_path / "followups").glob("*.json"))
    expected = followup.tracked(tmp_path, data, body["day"])
    assert expected[0]["status"] == "resolved"
    raw = path.read_bytes()
    prepared = research_context.prepare_export(tmp_path, body)
    with patch.object(followup.json, "loads", wraps=followup.json.loads) as loads:
        state, _ = research_context.finish_export(tmp_path, body, prepared)
        assert state["tracked"] == expected
        assert not any(call.args[0] == raw for call in loads.call_args_list)
    path.write_bytes(raw.replace(b"continuation", b"questionFAIL"))
    assert path.stat().st_size == len(raw) and path.read_bytes() != raw
    state, _ = research_context.finish_export(tmp_path, body, prepared)
    assert state["tracked"][0]["status"] == "review"


def test_permissions_result_and_missing_record_rechecked(tmp_path):
    _, body, _, _ = prepare(tmp_path, special="freeze")
    path = next((tmp_path / "followups").glob("*.json"))
    prepared = research_context.prepare_export(tmp_path, body)
    path.chmod(0o644)
    state, _ = research_context.finish_export(tmp_path, body, prepared)
    assert state["tracked"][0]["status"] == "review"
    path.chmod(0o600)
    path.with_suffix(".result").write_text("{}")
    state, _ = research_context.finish_export(tmp_path, body, prepared)
    assert state["tracked"][0]["status"] == "review"
    path.unlink()
    state, _ = research_context.finish_export(tmp_path, body, prepared)
    assert not any(x["status"] == "resolved" for x in state["tracked"])


def test_fixed_history_is_prepared_but_frozen_evidence_is_rechecked(tmp_path):
    from quantpact import history_followup

    _, body, data, _ = prepare(tmp_path)
    day = sorted(data["days"])[-2]
    key = followup.pin_question(tmp_path, data, day, "history_fixed_v1", "high")
    followup.preserve_results(tmp_path, data)
    expected = followup.tracked(tmp_path, data, body["day"])
    assert expected[0]["status"] == "resolved"
    with patch.object(
        history_followup, "resolve_history", wraps=history_followup.resolve_history
    ) as resolve:
        prepared = research_context.prepare_export(tmp_path, body)
        assert resolve.call_count == 1
        state, _ = research_context.finish_export(tmp_path, body, prepared)
        assert state["tracked"] == expected and resolve.call_count == 1
        # A different selected day cannot reuse the prepared result.
        earlier = followup.tracked(
            tmp_path, prepared.data, day, decoded=prepared.decoded
        )
        assert earlier[0]["status"] == "waiting" and resolve.call_count == 2
        (tmp_path / "followups" / (key + ".result")).write_text("{}")
        state, _ = research_context.finish_export(tmp_path, body, prepared)
        assert state["tracked"][0]["status"] == "review"
