"""Barriers are signalled inside the provider, never by an arbitrary sleep."""

from contextlib import contextmanager
from datetime import datetime
from multiprocessing import get_context
from unittest.mock import patch

from quantpact import market, quotes, drafts
from quantpact.local_io import _write_json
from test_research_drafts import setup

NOW = datetime(2026, 1, 6, 16, 30, tzinfo=quotes.ZONE)


def collect(root, waiting, release):
    def capture(client, end, reference, previous, **kw):
        waiting.set()
        assert release.wait(90)
        return {k: v for k, v in previous.items() if k not in ("digest", "fetched", "attempt_id")}

    with (
        patch.object(market.stock_names, "refresh"),
        patch.object(
            market.stock_names, "load", return_value=[f"60{i:04}.SH" for i in range(4000)]
        ),
        patch.object(market, "eligible", return_value=True),
        patch.object(market, "read_token", return_value="offline"),
        patch.object(market, "MarketClient"),
        patch.object(market, "capture", capture),
    ):
        market.update(root, now=NOW)


@contextmanager
def paused(root):
    ctx = get_context("spawn")
    waiting, release = ctx.Event(), ctx.Event()
    job = ctx.Process(target=collect, args=(root, waiting, release))
    job.start()
    try:
        assert waiting.wait(15)
        yield job, release
    finally:
        if job.is_alive():
            release.set()
            job.join(15)
            assert job.exitcode == 0


def test_save_while_provider_waits(tmp_path):
    client, req, _ = setup(tmp_path)
    with paused(tmp_path) as (_, release):
        req.update(issue15=True)
        save = client.post("/api/market/save", json=req)
        assert save.status_code == 200
        assert (drafts.restore(tmp_path, req)["current"]["version"], release.is_set()) == (1, False)
    assert market.load(tmp_path)["digest"] != req["digest"]
    assert client.post("/api/market/save", json=req).status_code == 409


def test_two_process_one_capture(tmp_path):
    c, _, _ = setup(tmp_path)
    _write_json(tmp_path / "status.json", dict(automatic=True))
    with paused(tmp_path), patch.object(market.stock_names, "refresh", side_effect=AssertionError):
        assert market.update(tmp_path, scheduled=True, now=NOW) is None
        r = c.post("/api/market/update")
        assert r.status_code == 409 and "正在采集" in r.json()["detail"]


def test_switch_survives_completion(tmp_path):
    c, _, _ = setup(tmp_path)
    _write_json(tmp_path / "status.json", dict(automatic=True))
    with paused(tmp_path):
        assert c.post("/api/market/schedule", json=dict(automatic=False)).status_code == 200
    assert not market.status(tmp_path)["automatic"]


def test_base_changed(tmp_path):
    _, _, data = setup(tmp_path)
    with paused(tmp_path):
        data.pop("digest")
        new = market.publish(tmp_path, dict(data, fetched="2026-01-06T18:00:00+08:00"))
    assert market.load(tmp_path) == new
    assert market.status(tmp_path)["message"].startswith("更新未完成")


def test_pin_during_capture(tmp_path):
    c, req, data = setup(tmp_path)
    with paused(tmp_path):
        r = c.post(
            "/api/market/pin", json=dict(req, day=sorted(data["days"])[-2], question="continuation")
        )
        assert r.status_code == 200
    assert (tmp_path / "followups" / (r.json()["id"] + ".result")).exists()


def test_abandoned_attempt(tmp_path):
    _, _, data = setup(tmp_path)
    with paused(tmp_path) as (job, _):
        job.kill()
        job.join(5)
    assert market.status(tmp_path)["phase"] == "interrupted"
    assert market.load(tmp_path) == data
    with paused(tmp_path):
        assert market.status(tmp_path)["phase"] == "running"
    assert market.status(tmp_path)["phase"] == "published"


def test_first_update_creates_private_market_root(tmp_path):
    import os

    root = tmp_path / "new" / "market"
    old = os.umask(0o022)
    try:
        with market.market_refresh.collection_lock(root):
            assert root.stat().st_mode & 0o777 == 0o700
            with market.market_refresh.publication_lock(root):
                assert (root / "collector").stat().st_mode & 0o777 == 0o700
    finally:
        os.umask(old)
