"""R16 release scenarios. Provider barriers are in a separate process."""

import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from time import perf_counter

from fastapi.testclient import TestClient
import pytest
from quantpact import drafts, followup, market, quotes
from quantpact.local_io import _write_json
from test_cross_evidence import cross_batch
from test_market_refresh import NOW, paused
from test_research_drafts import setup

TOOLS = Path(__file__).parents[1] / "tools"
TOPICS = ("breadth", "board", "volume", "history")


def test_network_barrier(tmp_path):
    bench = runpy.run_path(str(TOOLS / "benchmark_research.py"))
    d = bench["build_batch"](tmp_path)
    app = quotes.create_app(None, watch_root=tmp_path / "watch", market_root=tmp_path)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        page = client.get("/")
        client.headers["X-QuantPact"] = re.search(
            'name="market-token" content="([^"]+)"', page.text
        )[1]
        samples = []
        with paused(tmp_path) as (_, release):
            for topic in TOPICS:
                for i in range(25):
                    req = dict(
                        day=max(d["days"]),
                        digest=d["digest"],
                        topic=topic,
                        notes=f"记录{i}",
                        issue15=True,
                        version=i,
                    )
                    start = perf_counter()
                    r = client.post("/api/market/save", json=req)
                    samples.append(round((perf_counter() - start) * 1000, 2))
                    assert r.status_code == 200 and r.json()["version"] == i + 1
                    record = drafts.read(drafts.working_copy(tmp_path, req))
                    assert (record["version"], record["edits"]["notes"]) == (i + 1, req["notes"])
                    assert not release.is_set()
        summary = bench["summarize"](samples, 100)
        print("A1", json.dumps(summary))
        assert summary["p95"] <= 300


def publish_at_barrier(root, channel):
    from unittest.mock import patch
    from quantpact import market_refresh

    commit = market_refresh.commit

    def held(*args):
        channel.send("locked")
        assert channel.poll(15) and channel.recv() == "release"
        commit(*args)

    with patch.object(market_refresh, "commit", held):
        for i in range(50):
            data = market.load(root)
            channel.send("ready")
            assert channel.poll(15) and channel.recv() == "publish"
            market.publish(root, dict(data, fetched=f"2026-01-06T17:{i:02}:00+08:00"))
            channel.send("done")


def test_publication_order(tmp_path):
    from multiprocessing import get_context

    client, req, data = setup(tmp_path)
    ctx = get_context("spawn")
    parent, child = ctx.Pipe()
    publisher = ctx.Process(target=publish_at_barrier, args=(tmp_path, child))
    publisher.start()
    try:
        for i in range(50):
            assert parent.poll(15) and parent.recv() == "ready"
            req.update(issue15=True, digest=data["digest"])
            assert client.post("/api/market/save", json=req).status_code == 200
            current = dict(req, version=1)
            preview = client.post("/api/market/preview", json=current).json()
            a = dict(current, review=preview["review"], checks=[True] * 3)
            assert not preview["pending"]
            assert client.post("/api/market/export", json=a).text == preview["text"]
            parent.send("publish")
            assert parent.poll(15) and parent.recv() == "locked"
            retry = dict(current, notes="late")
            busy = client.post("/api/market/save", json=retry)
            assert busy.status_code == 409 and busy.json()["code"] == "MARKET_BUSY"
            parent.send("release")
            assert parent.poll(15) and parent.recv() == "done"
            data = market.load(tmp_path)
            late = client.post("/api/market/save", json=retry)
            assert late.status_code == 409 and late.json()["code"] == "BATCH_CHANGED"
            assert client.post("/api/market/export", json=a).status_code == 409
            assert drafts.read(drafts.working_copy(tmp_path, req))["version"] == 1
            assert not drafts.working_copy(tmp_path, dict(req, digest=data["digest"])).exists()
        publisher.join(10)
        assert publisher.exitcode == 0
        assert len(list((tmp_path / "editions").glob("*.md"))) == 50
    finally:
        if publisher.is_alive():
            publisher.kill()
            publisher.join()


def test_reentry_toggle_and_interrupt(tmp_path):
    client, _, _ = setup(tmp_path)
    for _ in range(10):
        _write_json(tmp_path / "status.json", dict(automatic=True))
        with paused(tmp_path) as (job, _):
            assert market.update(tmp_path, scheduled=True, now=NOW) is None
            assert client.post("/api/market/update").status_code == 409
            assert (
                client.post("/api/market/schedule", json=dict(automatic=False)).status_code == 200
            )
            job.kill()
            job.join(5)
        assert market.status(tmp_path)["phase"] == "interrupted"
        with paused(tmp_path):
            assert market.status(tmp_path)["phase"] == "running"
        state = market.status(tmp_path)
        assert state["phase"] == "published" and not state["automatic"]


@pytest.mark.parametrize("topic", TOPICS)
def test_four_topic_review(tmp_path, topic):
    client, body, d = setup(tmp_path)
    body.update(topic=topic, issue15=True)

    def post(action, **kwargs):
        return client.post("/api/market/" + action, json=dict(body, **kwargs))

    assert post("save").json()["version"] == 1
    body["version"] = 1
    preview = post("preview").json()
    body.update(review=preview["review"], checks=[True] * 3)
    for change in [
        dict(title="new"),
        dict(topic="volume" if topic != "volume" else "board"),
        dict(version=0),
        dict(checks=[True, True, False]),
    ]:
        assert post("export", **change).status_code in (409, 422)
    assert not (tmp_path / "editions").exists()
    assert post("export").text == preview["text"]
    assert post("save", notes="上涨123家").json()["version"] == 2
    pending = post("preview", version=2, notes="上涨123家").json()
    assert pending["pending"]
    assert post("export", version=2, notes="上涨123家", review=pending["review"]).status_code == 409
    d.pop("digest")
    market.publish(tmp_path, dict(d, fetched="2026-01-06T19:30:00+08:00"))
    assert post("export").status_code == 409
    assert len(list((tmp_path / "editions").glob("*.md"))) == 1


def test_complete_recovery(tmp_path):
    def invoke(*args, ok=True):
        p = subprocess.run(
            [sys.executable, str(TOOLS / "local_snapshot.py"), *args],
            capture_output=True,
            text=True,
            env=dict(os.environ, HOME=str(tmp_path)),
        )
        assert (p.returncode == 0) == ok, p.stderr
        return Path(p.stdout.rsplit(" ", 1)[0])

    root = tmp_path / ".local/share/quantpact/market"
    root.mkdir(parents=True, mode=0o700)
    client, req, a = setup(root)
    a.pop("digest")
    a["days"][sorted(a["days"])[-2]]["000001.SZ"][2] = "200000"
    a = market.publish(root, a)
    req["digest"] = a["digest"]
    for q, g in [("continuation", None), ("turnover_tail_v1", None), ("history_fixed_v1", "high")]:
        followup.pin_question(root, a, sorted(a["days"])[-2], q, g)
    req.update(issue15=True)
    assert client.post("/api/market/save", json=req).status_code == 200
    assert client.post("/api/market/save", json=dict(req, notes="冲突")).status_code == 409
    req.update(version=1)
    review = client.post("/api/market/preview", json=req).json()["review"]
    assert (
        client.post(
            "/api/market/export", json=dict(req, review=review, checks=[True] * 3)
        ).status_code
        == 200
    )
    b = cross_batch(root)
    b.pop("digest")
    b = market.publish(root, b)
    day = max(b["days"])
    followup.pin_question(root, b, day, "cross_group_v1")
    b.pop("digest")
    b["days"]["2026-01-07"] = b["days"][day]
    c = market.publish(root, b)
    followup.preserve_results(root, c)
    assert len(list((root / "followups").glob("*.result"))) == 4
    backup = invoke("backup")
    invoke("verify", backup.name)
    restored = invoke("restore", backup.name) / "data/market"

    def contents(folder):
        return {
            p.relative_to(folder): p.read_bytes()
            for p in folder.rglob("*")
            if p.is_file() and p.name != ".refresh.lock"
        }

    assert contents(root) == contents(restored)
    assert market.analyze(market.load(restored))["up"] == 2
    original = json.loads((restored / "editions" / (a["digest"] + ".json")).read_bytes())
    assert market.analyze(original)["up"] == 1
    next((backup / "data/market/revisions").glob("*.json")).write_text("{}")
    invoke("verify", backup.name, ok=False)


def test_stale_recommendation_rejects_unchanged_board_copy(tmp_path):
    client, body, data = setup(tmp_path)
    day = max(data["days"])
    token = followup.pin_question(tmp_path, data, day, "continuation")
    data["days"]["2026-01-07"] = data["days"][day]
    active = market.publish(tmp_path, data)
    body.update(
        issue15=True, topic="board", mode="brief", day="2026-01-07", digest=active["digest"]
    )
    original = client.post("/api/market/preview", json=body).json()
    assert "text" in original
    (tmp_path / "followups" / (token + ".json")).write_text("{}")
    updated = client.post("/api/market/preview", json=body).json()
    assert updated["text"] == original["text"]
    response = client.post(
        "/api/market/export", json=dict(body, review=original["review"], checks=[True] * 3)
    )
    assert response.status_code == 409
    assert updated["review"] != original["review"]
