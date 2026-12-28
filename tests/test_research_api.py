"""Read-only consumer contract for the R28 research adapter."""
from datetime import date, timedelta
import json

import pytest

from quantpact import followup, market, research_api as api


def sample():
    days = {}
    for i in range(20):
        days[str(date(2026, 1, 1) + timedelta(days=i))] = {
            "600000.SH": ["11" if i == 19 else "10", "10", "300000" if i == 19 else "100000"],
            "000001.SZ": ["9", "10", "100000"],
            "300001.SZ": ["10", "10", "100000"],
        }
    return dict(days=days, reference=list(days["2026-01-01"]), empty=[], limits=None,
                indices={}, sectors={}, industries={}, source="tushare.daily",
                fetched="2026-01-20T16:31:00+08:00")


def files(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def ask(root, data, tool, day="2026-01-20"):
    response = api.query(root, tool, as_of=day, batch_digest=data["digest"])
    assert response["batch_digest"] == data["digest"]
    assert response["as_of"] == day
    assert response["tool"] == tool
    assert response["source"] == "tushare.daily"
    encoded = json.dumps(response, allow_nan=False)
    assert all(code not in encoded for code in data["reference"])
    return response["result"]


def test_empty_no_writes(tmp_path):
    root = tmp_path / "missing"
    assert api.get_data_status(root)["result"]["dates"] == []
    with pytest.raises(api.ResearchError) as error:
        api.query(root, "get_market_overview", as_of="2026-01-20", batch_digest="0" * 64)
    assert error.value.code == "NO_DATA"
    assert not root.exists()


def test_status_never_recovers_or_discloses_private_fields(tmp_path):
    data = market.publish(tmp_path, sample())
    state = tmp_path / "status.json"
    state.write_text(json.dumps(dict(automatic=True, phase="running", attempt_id="private",
                                     target_day="2026-01-21", message="private")))
    state.chmod(0o600)
    before = files(tmp_path)
    response = api.get_data_status(tmp_path)
    assert response["batch_digest"] == data["digest"]
    assert response["as_of"] == "2026-01-20"
    assert response["result"]["target_day"] == "2026-01-21"
    assert response["result"]["phase"] == "running"
    assert response["result"]["coverage"]["matched"] == 3
    assert "private" not in json.dumps(response)
    assert files(tmp_path) == before


def test_same_batch_aggregates_and_fact_precision(tmp_path):
    data = market.publish(tmp_path, sample())
    before = files(tmp_path)
    overview = ask(tmp_path, data, "get_market_overview")
    assert (overview["n"], overview["up"], overview["flat"], overview["down"]) == (3, 1, 1, 1)
    assert overview["amount"] == "5.00"
    assert overview["limits"] is None and overview["indices"] == []
    breadth = ask(tmp_path, data, "analyze_breadth")
    assert (breadth["ma"], breadth["eligible"]) == (1, 3)
    fact = breadth["facts"]["ratio.2026-01-20"]
    assert (fact["numerator"], fact["denominator"]) == (1, 3)
    assert fact["raw"] == "33.33333333333333333333333333"
    assert fact["display"] == "33.33%" and fact["digest"] == data["digest"]
    assert len(fact["fact_id"]) == 64
    turnover = ask(tmp_path, data, "analyze_turnover")
    assert turnover["facts"]["amount.diff"]["raw"] == "2"
    assert turnover["facts"]["tail.main.removed"]["raw"] == "1"
    assert turnover["facts"]["tail.main.rest"]["raw"] == "0"
    boards = ask(tmp_path, data, "analyze_boards")["boards"]
    assert boards[0]["name"] == "沪市主板" and boards[0]["change"] == "10.00"
    assert files(tmp_path) == before


def test_historical_cutoff_and_followups(tmp_path):
    data = market.publish(tmp_path, sample())
    followup.pin_question(tmp_path, data, "2026-01-19", "continuation")
    before = files(tmp_path)
    early = ask(tmp_path, data, "analyze_breadth", "2026-01-01")
    assert list(early["facts"]) == ["ratio.2026-01-01"]
    assert early["eligible"] == 0 and early["ma"] is None
    assert not ask(tmp_path, data, "analyze_turnover", "2026-01-01")["ready"]
    tool = "get_followup_results"
    assert ask(tmp_path, data, tool, "2026-01-18")["items"] == []
    assert ask(tmp_path, data, tool, "2026-01-19")["items"][0]["status"] == "waiting"
    item = ask(tmp_path, data, tool)["items"][0]
    assert item["status"] == "resolved" and item["target"] == "2026-01-20"
    assert item["groups"]["new"]["total"] == 0
    assert "inputs" not in item
    assert files(tmp_path) == before


@pytest.mark.parametrize("tool,day,digest,code", [
    ("get_market_overview", "2026-01-21", None, "DAY_UNAVAILABLE"),
    ("analyze_boards", "2026-01-20", "0" * 64, "BATCH_CHANGED"),
    ("update", "2026-01-20", None, "UNKNOWN_TOOL"),
])
def test_rejects_unsupported_request(tmp_path, tool, day, digest, code):
    data = market.publish(tmp_path, sample())
    with pytest.raises(api.ResearchError) as error:
        api.query(tmp_path, tool, as_of=day, batch_digest=digest or data["digest"])
    assert error.value.code == code


def test_same_day_replacement_during_analysis(tmp_path, monkeypatch):
    data = market.publish(tmp_path, sample())
    original = market.analyze

    def replace(data, day):
        result = original(data, day)
        market.publish(tmp_path, dict(sample(), fetched="2026-01-20T17:00:00+08:00"))
        return result

    monkeypatch.setattr(market, "analyze", replace)
    with pytest.raises(api.ResearchError) as error:
        ask(tmp_path, data, "get_market_overview")
    assert error.value.code == "BATCH_CHANGED"


def test_corrupt_or_missing_evidence(tmp_path):
    old = market.publish(tmp_path, sample())
    revised = sample()
    revised["days"]["2026-01-19"]["600000.SH"][0] = "12"
    current = market.publish(tmp_path, revised)
    (tmp_path / "revisions" / (old["digest"] + ".json")).unlink()
    assert api.get_data_status(tmp_path)["result"]["revision"] == "missing"
    with pytest.raises(api.ResearchError) as error:
        ask(tmp_path, current, "analyze_boards")
    assert error.value.code == "REVISION_UNAVAILABLE"
    (tmp_path / "latest.json").write_text("invalid")
    with pytest.raises(api.ResearchError) as error:
        api.get_data_status(tmp_path)
    assert error.value.code == "INVALID_DATA"


def test_turnover_uses_intersection_and_keeps_boundary_ties(tmp_path):
    data = sample()
    last = data["days"]["2026-01-20"]
    last["000001.SZ"][2] = "300000"
    del last["300001.SZ"]
    last["688000.SH"] = ["11", "10", "900000"]
    batch = market.publish(tmp_path, data)
    facts = ask(tmp_path, batch, "analyze_turnover")["facts"]
    assert facts["common2"]["raw"] == "2"
    assert facts["amount.diff"]["raw"] == "4"
    assert facts["tail.main.removed"]["raw"] == "2"
    assert facts["tail.main.rest"]["raw"] is None
    assert facts["tail.main.rest"]["reason"] == "无剩余样本"


def test_incomplete_audit_warning_respects_cutoff(tmp_path):
    data = sample()
    data["day_audit"] = {"2026-01-20": {"outcome": "incomplete"}}
    batch = market.publish(tmp_path, data)
    assert "2026-01-20" in api.get_data_status(tmp_path)["warnings"][0]
    historical = api.query(tmp_path, "analyze_boards", as_of="2026-01-19",
                           batch_digest=batch["digest"])
    assert historical["warnings"] == []


@pytest.mark.parametrize(("day", "use_digest", "expected"), [
    ("2026-01-20", False, "BATCH_CHANGED"),
    (None, True, "DAY_UNAVAILABLE"),
])
def test_query_must_explicitly_pin_both_batch_and_day(tmp_path, day, use_digest, expected):
    data = market.publish(tmp_path, sample())
    with pytest.raises(api.ResearchError, match=expected):
        api.query(tmp_path, "analyze_boards", as_of=day,
                  batch_digest=data["digest"] if use_digest else None)
