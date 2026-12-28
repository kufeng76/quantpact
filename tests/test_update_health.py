from quantpact import market, watchlist, update_health as health
from quantpact.local_io import _write_json, refresh_lock
from test_market_refresh import NOW
from test_research_drafts import setup


def test_stale_published_date(tmp_path):
    c, _, d = setup(tmp_path)
    path = tmp_path / "status.json"
    _write_json(path, dict(automatic=True, phase="published", latest="2000-01-01"))
    original = path.read_bytes()
    url = "/api/update/health"
    result = c.post(url, json={}).json()["market"]
    assert result["actual_day"] == max(d["days"]) and "date_mismatch" in result["warnings"]
    assert path.read_bytes() == original
    assert c.post(url, headers={"X-QuantPact": "bad"}).status_code == 403
    assert market.status(tmp_path)["latest"] == max(d["days"])


def test_crash_after_replace(tmp_path):
    c, _, d = setup(tmp_path)
    d = market.publish(tmp_path, dict(d, attempt_id="a"))
    _write_json(tmp_path / "status.json", dict(automatic=True, phase="running", attempt_id="a"))
    assert health.inspect_health(tmp_path, None, now=NOW)["market"]["reason"] == "status_pending"
    health.reconcile(tmp_path, None)
    assert market.status(tmp_path)["phase"] == "published"


def test_watch_owner_died(tmp_path):
    state = watchlist.read(tmp_path)
    watchlist._write(tmp_path, dict(state, status="running"))
    with refresh_lock(tmp_path):
        health.reconcile(None, tmp_path)
        assert watchlist.read(tmp_path)["status"] == "running"
    health.reconcile(None, tmp_path)
    assert watchlist.read(tmp_path)["status"] == "interrupted"


def test_bad_state_preserves_budget(tmp_path):
    c, _, _ = setup(tmp_path)
    path = tmp_path / "status.json"
    _write_json(path, dict(automatic="true", recheck_budget_day="2026-01-06"))
    original = path.read_bytes()
    assert c.get("/").status_code == 200
    assert health.inspect_health(tmp_path, None, now=NOW)["market"]["outcome"] == "failed"
    assert c.post("/api/market/schedule", json={"automatic": True}).status_code == 409
    assert path.read_bytes() == original


def test_bad_budget_never_reenabled(tmp_path):
    c, q, data = setup(tmp_path)
    p = tmp_path / "status.json"
    _write_json(p, dict(automatic=True, recheck=True, recheck_reserved=4))
    initial = p.read_bytes()
    assert health.inspect_health(tmp_path, None, now=NOW)["market"]["reason"] == "invalid_state"
    assert c.post("/api/market/schedule", json={"automatic": True}).status_code == 409
    assert initial == p.read_bytes()


def test_bad_watch_config_is_read_only(tmp_path):
    watchlist._write(tmp_path, dict(watchlist.read(tmp_path), automatic="false", status="running"))
    path = tmp_path / "watch.json"
    before = path.read_bytes()
    health.reconcile(None, tmp_path)
    assert path.read_bytes() == before
    assert health.inspect_health(None, tmp_path, now=NOW)["watchlist"]["reason"] == "invalid_state"
