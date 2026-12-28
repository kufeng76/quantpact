import json
import re
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from quantpact import market, quotes, followup, checkpoints, drafts
from test_market_revisions import changed
from test_research_drafts import setup
from r19_support import process, enter, release, emit


def export(pause, root, body, phase):
    c = TestClient(
        quotes.create_app(None, watch_root=root / "w", market_root=root),
        base_url="http://127.0.0.1",
    )
    page = c.get("/?pool=watch")
    c.headers["X-QuantPact"] = re.search('name="watch-token" content="([^"]+)"', page.text)[1]
    real = market.analyze
    capture = checkpoints.capture

    def analyze(*args, **kwargs):
        if phase == "during":
            pause()
        result = real(*args, **kwargs)
        if phase == "after":
            pause()
        return result

    def write(*args, **kwargs):
        if phase == "commit":
            pause()
        return capture(*args, **kwargs)

    with (
        patch.object(market, "analyze", side_effect=analyze) as calls,
        patch.object(checkpoints, "capture", write),
    ):
        response = c.post("/api/market/export", json=body)
        return response.status_code, response.content, calls.call_count


def prepare(root, topic="board", special=None):
    root.mkdir(mode=0o700, exist_ok=True)
    c, body, data = setup(root)
    if special == "evidence":
        data = market.publish(root, changed(data))
    if special == "freeze":
        followup.pin_question(root, data, sorted(data["days"])[-2], "continuation")
        followup.preserve_results(root, data)
        assert list((root / "followups").glob("*.result"))
    body.update(digest=data["digest"], topic=topic, format="issue15")
    body["version"] = c.post("/api/market/save", json=body).raise_for_status().json()["version"]
    preview = c.post("/api/market/preview", json=body).raise_for_status().json()
    assert not preview["pending"]
    body.update(review=preview["review"], checks=[True] * 3)
    return c, body, data, preview["text"].encode()


def rejected(root, result):
    status, _, calls = result
    assert status == 409 and calls == 1
    assert not list((root / "editions").glob("*"))
    assert not any(
        json.loads(p.read_bytes())["reason"] == "export"
        for p in (root / "checkpoints").glob("*/*.json")
    )


def test_save_wins_during_analysis(tmp_path):
    with process(export) as (pipe, _):
        for i in range(50):
            root = tmp_path / str(i)
            topic = ("board", "breadth", "volume", "history")[i % 4]
            c, b, _, _ = prepare(root, topic, "freeze" if i >= 48 else None)
            entered = enter(pipe, root, b, "during")
            new = dict(b, notes="新的文字")
            start = time.monotonic_ns()
            response = c.post("/api/market/save", json=new)
            end = time.monotonic_ns()
            assert response.status_code == 200
            assert drafts.read(drafts.working_copy(root, b))["version"] == 2
            verified = time.monotonic_ns()
            go, result = release(pipe)
            rejected(root, result)
            new.update(version=2)
            preview = c.post("/api/market/preview", json=new).raise_for_status().json()
            new.update(review=preview["review"])
            assert (
                c.post("/api/market/export", json=new).raise_for_status().content
                == preview["text"].encode()
            )
            emit(
                "save",
                i,
                entered=entered,
                start=start,
                end=end,
                verified=verified,
                go=go,
                status=response.status_code,
                old=result[0],
                topic=topic,
            )


def test_source_replaced_same_day(tmp_path):
    with process(export) as (pipe, _):
        for i in range(50):
            kind = ["publish", "pin", "restore", "evidence", "tamper"][i % 5]
            root = tmp_path / str(i)
            c, b, data, _ = prepare(root, special=kind)
            enter(pipe, root, b, "after")
            if kind == "publish":
                market.publish(root, changed(data))
            elif kind == "pin":
                c.post("/api/market/pin", json=dict(b, question="continuation")).raise_for_status()
            elif kind == "restore":
                point = c.post("/api/market/checkpoints/create", json=b).raise_for_status().json()
                c.post("/api/market/save", json=dict(b, notes="改稿")).raise_for_status()
                restored = c.post(
                    "/api/market/checkpoints/restore",
                    json=dict(b, version=2, checkpoint_id=point["checkpoint_id"]),
                ).raise_for_status()
                assert restored.json()["version"] == 3
            elif kind == "evidence":
                (root / "revisions" / (data["digest"] + ".json")).unlink()
            else:
                path = root / "latest.json"
                raw = path.read_bytes()
                changed_raw = raw.replace(b"000001", b"000002")
                assert raw != changed_raw and len(raw) == len(changed_raw)
                path.write_bytes(changed_raw)
            _, result = release(pipe)
            rejected(root, result)
            emit("invalidate", i, kind=kind, status=result[0])


def test_export_wins(tmp_path):
    with process(export) as (pipe, _):
        for i in range(20):
            root = tmp_path / str(i)
            c, b, _, text = prepare(root, ("board", "breadth", "volume", "history")[i % 4])
            enter(pipe, root, b, "commit")
            new = dict(b, notes="写入下一版")
            assert c.post("/api/market/save", json=new).json()["code"] == "MARKET_BUSY"
            assert release(pipe)[1] == (200, text, 1)
            assert c.post("/api/market/save", json=new).json()["version"] == 2
            (path,) = (root / "editions").glob("*.md")
            assert path.read_bytes() == text
            emit("export", i, ok=True)
