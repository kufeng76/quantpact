"""Cross-route failure and author recovery using only synthetic market data."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import patch
import pytest

from quantpact import (
    checkpoints,
    drafts,
    followup,
    market,
    market_refresh,
    update_health,
    watchlist,
)
from quantpact.local_io import _write_json, refresh_lock
from quantpact.update_result import run_updates
from test_market_refresh import NOW
from test_market_revisions import changed
from test_research_drafts import setup

TOPICS = ("volume", "history", "board", "breadth")


def test_three_paths_together(tmp_path):
    client, req, data = setup(tmp_path)
    req.update(format="issue15")
    watch = tmp_path / "w"
    watchlist.save(watch, ["600519.SH"], "empty")
    followup.pin_question(tmp_path, data, sorted(data["days"])[-2], "continuation")
    _write_json(tmp_path / "status.json", dict(automatic=True, recheck=False))
    started, release = Event(), Event()

    def collect(*args, **kwargs):
        started.set()
        assert release.wait(30)
        return changed(data)

    def fail_status(path, state):
        if state.get("phase") == "published":
            raise OSError("simulated")
        _write_json(path, state)

    def post(action, **kw):
        return client.post("/api/market/" + action, json=dict(req, **kw))

    with (
        patch.object(market, "_collect", collect),
        patch.object(market_refresh, "_write_json", fail_status),
        ThreadPoolExecutor() as pool,
    ):
        task = pool.submit(market.update, tmp_path, now=NOW)
        assert started.wait(10)
        try:
            req["version"] = post("save").json()["version"]
            req["checkpoint_id"] = post("checkpoints/create").json()["checkpoint_id"]
            review = post("preview").json()["review"]
            assert post("save", notes="第二页").json()["version"] == 2
            assert post("checkpoints/restore").json()["code"] == "VERSION_CHANGED"
            assert post("checkpoints/restore", version=2).json()["version"] == 3
            failed = run_updates(now=NOW, manual_watch=True, watch_root=watch, client=object())
            assert failed["watchlist"].outcome == "failed"
        finally:
            release.set()
        with pytest.raises(OSError):
            task.result()
    assert (
        update_health.inspect_health(tmp_path, watch, now=NOW)["market"]["reason"]
        == "status_pending"
    )
    update_health.reconcile(tmp_path, watch)
    status = update_health.inspect_health(tmp_path, watch, now=NOW)
    assert status["market"]["actual_day"] == req["day"]
    assert status["watchlist"]["outcome"] == "failed" and status["watchlist"]["actual_day"] is None
    latest = market.load(tmp_path)
    assert latest["revision"]["base"] == data["digest"] and latest["frozen_results"]
    assert drafts.restore(tmp_path, req)["current"]["edits"]["notes"] == req["notes"]
    point = next(
        p
        for p in checkpoints.list_versions(tmp_path, dict(req, issue15=True))
        if p["reason"] == "restore"
    )
    assert (
        checkpoints.read_checkpoint(tmp_path, point["checkpoint_id"])["edits"]["notes"] == "第二页"
    )
    for action in ["save", "checkpoints/restore", "export"]:
        assert post(action, review=review, checks=[True] * 3).json()["code"] == "BATCH_CHANGED"


@pytest.mark.parametrize("topic", TOPICS)
def test_25_versions(tmp_path, topic):
    client, body, data = setup(tmp_path)
    body.update(topic=topic, format="issue15")

    def post(action, **kw):
        return client.post("/api/market/" + action, json=dict(body, **kw))

    for i in range(25):
        body.update(notes="本轮" + str(i))
        assert post("save").json()["version"] == 2 * i + 1
        body.update(version=2 * i + 1)
        key = post("checkpoints/create").json()["checkpoint_id"]
        assert post("checkpoints/create").json()["checkpoint_id"] == key
        if i == 0:
            body["checkpoint_id"] = key
        assert (
            post("checkpoints/compare", checkpoint_id=key).json()["edits"]["notes"] == body["notes"]
        )
        if i < 5:
            with ThreadPoolExecutor() as workers:
                outcomes = list(workers.map(post, ["checkpoints/restore"] * 2))
            assert sorted(x.status_code for x in outcomes) == [200, 409]
        else:
            assert post("checkpoints/restore").json()["version"] == 2 * i + 2
        assert post("checkpoints/restore").json()["code"] == "VERSION_CHANGED"
        current = drafts.restore(tmp_path, body)["current"]
        assert current["version"] == 2 * i + 2 and current["edits"]["notes"] == "本轮0"
        body["version"] = current["version"]


def test_ten_interruptions(tmp_path):
    _, q, d = setup(tmp_path)
    w = tmp_path / "w"
    w.mkdir(mode=0o700, exist_ok=True)
    for n in range(10):
        row = dict(
            automatic=False,
            recheck=True,
            recheck_budget_day=q["day"],
            recheck_reserved=4,
            phase="running",
            attempt_id=str(n),
        )
        _write_json(tmp_path / "status.json", row)
        watchlist._write(w, dict(watchlist.read(w), status="running"))
        with refresh_lock(tmp_path / "collector"), refresh_lock(w):
            update_health.reconcile(tmp_path, w)
            assert (
                market_refresh.read_status(tmp_path) == row
                and watchlist.read(w)["status"] == "running"
            )
        update_health.reconcile(tmp_path, w)
        assert (
            market.status(tmp_path)["phase"] == "interrupted"
            and watchlist.read(w)["status"] == "interrupted"
        )
        _write_json(tmp_path / "status.json", row)
        d = market.publish(tmp_path, dict(d, attempt_id=str(n)))
        update_health.reconcile(tmp_path, w)
        assert market.status(tmp_path)["phase"] == "published"
        _write_json(tmp_path / "status.json", dict(row, phase="published", latest="1990-01-01"))
        update_health.reconcile(tmp_path, w)
        final = market.status(tmp_path)
        assert final["latest"] == q["day"] and not final["automatic"] and final["recheck"]
        assert final["recheck_reserved"] == 4 and market.load(tmp_path) == d


@pytest.mark.parametrize("topic", TOPICS)
def test_review_inputs(tmp_path, topic):
    client, q, d = setup(tmp_path)
    q.update(topic=topic, format="issue15")
    proof = client.post("/api/market/preview", json=q).json()["review"]

    def reject(**kwargs):
        payload = dict(q, review=proof, checks=[True] * 3)
        assert client.post("/api/market/export", json=dict(payload, **kwargs)).status_code in (
            409,
            422,
        )

    reject(notes="改稿")
    reject(checks=[1, True, True])
    reject(
        **(
            {"band": "high"}
            if topic == "history"
            else {"group": "lost"}
            if topic == "volume"
            else {"angle": "other"}
        )
    )
    followup.pin_question(tmp_path, d, sorted(d["days"])[-2], "continuation")
    reject()
    assert not (tmp_path / "editions").exists()


def test_bad_state_and_private_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    c, body, data = setup(tmp_path)
    marker = "fake-credential/offline/600519.SH/私人问题和稿件"
    _write_json(
        tmp_path / "status.json",
        dict(automatic=True, stage=marker, message=marker, phase="failed", attempted=marker),
    )
    assert c.post("/api/update/health", headers={"X-QuantPact": ""}).status_code == 403
    assert marker not in c.post("/api/update/health").text
    _write_json(
        tmp_path / "status.json",
        dict(automatic=True, phase="published", latest=body["day"], attempt_id="wrong"),
    )
    assert "batch_mismatch" in c.post("/api/update/health").json()["market"]["warnings"]


def test_single_day_aggregate_pass(tmp_path):
    from quantpact import facts

    _, req, data = setup(tmp_path)
    data["days"][req["day"]]["000001.SZ"][2] = "987.0000001"
    expected = facts.build_facts(data, req["day"])
    with patch.object(facts, "aggregate", wraps=facts.aggregate) as agg:
        view = market.analyze(data)
        assert all(view["facts"][k] == v for k, v in expected.items())
        assert not any(call.args[0] is call.args[1] for call in agg.call_args_list)


def test_evidence_lost_after_preview(tmp_path):
    c, q, data = setup(tmp_path)
    new = market.publish(tmp_path, changed(data))
    q.update(digest=new["digest"], format="issue15")
    preview = c.post("/api/market/preview", json=q).json()
    (tmp_path / "revisions" / (data["digest"] + ".json")).write_bytes(b"{}")
    assert (
        c.post(
            "/api/market/export", json=dict(q, review=preview["review"], checks=[True] * 3)
        ).status_code
        == 409
    )
    assert not (tmp_path / "editions").exists()


def test_one_transition_check_per_pair(tmp_path):
    from quantpact import turnover_rules

    _, q, data = setup(tmp_path)
    rows = data["days"]
    for i, day in enumerate(sorted(rows)):
        rows[day]["000001.SZ"][2] = str(10000 + i)
    # Six adjacent pairs need the full cross-check. Validate each member only once.
    with patch.object(turnover_rules, "amount", wraps=turnover_rules.amount) as amount:
        market.analyze(data)
        expected = sum(
            len(rows[a].keys() & rows[b].keys())
            for a, b in zip(sorted(rows)[-7:-1], sorted(rows)[-6:])
        )
        assert amount.call_count == 2 * expected


@pytest.mark.parametrize(
    "lag,incomplete,expected",
    [(0, False, "ok"), (0, True, "partial"), (1, False, "waiting"), (1, True, "waiting")],
)
def test_verified_publication_pending_status(tmp_path, lag, incomplete, expected):
    from quantpact.update_result import exit_code

    _, req, batch = setup(tmp_path)
    _write_json(tmp_path / "status.json", dict(automatic=True))
    now = NOW + timedelta(days=1 + lag)

    def capture(*args, **kw):
        next_day = (NOW + timedelta(days=1)).date().isoformat()
        days = dict(batch["days"])
        days[next_day] = days[req["day"]]
        return dict(
            batch,
            days=days,
            day_audit={req["day"]: dict(outcome="incomplete")} if incomplete else {},
        )

    def fail_status(path, state):
        if state.get("phase") == "published":
            raise OSError("stopped")
        _write_json(path, state)

    with (
        patch.object(market, "_collect", side_effect=capture) as collect,
        patch.object(market_refresh, "_write_json", side_effect=fail_status),
    ):
        result = run_updates(now=now, market_root=tmp_path, watch_root=tmp_path / "w")
        health = update_health.inspect_health(tmp_path, None, now=now)["market"]
    assert result["market"].outcome == health["outcome"] == expected
    assert exit_code(result) == 0
    assert result["market"].actual_day == health["actual_day"] == "2026-01-07"
    for row in (vars(result["market"]), health):
        assert row["reason"] == "status_pending"
        assert "status_pending" in row["warnings"]
        assert ("recheck_incomplete" in row["warnings"]) == incomplete
    with patch.object(market, "_collect", side_effect=AssertionError) as repeated:
        run_updates(now=now, market_root=tmp_path, watch_root=tmp_path / "w")
        assert not repeated.called
    assert collect.call_count == 1


def test_earliest_revision_unavailable_invalidates_proof(tmp_path):
    c, q, data = setup(tmp_path)
    second = market.publish(tmp_path, changed(data))
    current = market.publish(tmp_path, changed(second, -4))
    q.update(digest=current["digest"], format="issue15")
    review = c.post("/api/market/preview", json=q).json()["review"]
    (tmp_path / "revisions" / (data["digest"] + ".json")).unlink()
    assert (
        c.post("/api/market/export", json=dict(q, review=review, checks=[True] * 3)).status_code
        == 409
    )
    assert "依据不可用" in c.get("/").text


def test_web_manual_commit_followed_by_status_io_error(tmp_path):
    client, req, batch = setup(tmp_path)

    def fail(path, state):
        if state.get("phase") == "published":
            raise OSError("private")
        _write_json(path, state)

    with (
        patch.object(market, "_collect", return_value=changed(batch)),
        patch.object(market_refresh, "_write_json", fail),
    ):
        reply = client.post("/api/market/update")
    assert reply.status_code == 200 and reply.json()["reason"] == "status_pending"
    assert "数据已生效" in reply.json()["message"] and "private" not in reply.text
    assert market.load(tmp_path)["digest"] != req["digest"]
