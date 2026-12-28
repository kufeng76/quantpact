from unittest.mock import patch
import json
from quantpact import research, observations
from quantpact.local_io import refresh_lock
from test_research_drafts import setup
import pytest


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return setup(tmp_path)


URL = "/api/market/observations"


def events(c):
    return c.post("/api/update/health").json()["observations"]["days"][0]["events"]


def test_retry_is_one_save(web, tmp_path):
    c, body, _ = web
    body.update(format="issue15", notes="PRIVATE_SENTINEL")
    with refresh_lock(tmp_path):
        for _ in range(2):
            assert c.post("/api/market/save", json=body).status_code == 409
    assert c.post("/api/market/save", json=body).json()["version"] == 1
    assert (
        c.post(
            URL, json=dict(kind="browser_save", status="confirmed", ms=800)
        ).status_code
        == 204
    )
    items = events(c)
    assert items["save"]["results"] == {"busy": 2, "ok": 1}
    assert items["browser_save"]["count"] == 1
    assert "PRIVATE_SENTINEL" not in json.dumps(items)
    assert all(
        b"PRIVATE_SENTINEL" not in f.read_bytes()
        for f in observations.directory().glob("*")
        if f.is_file()
    )


def test_lost_export_ack(web):
    c, body, _ = web
    body.update(
        review=c.post("/api/market/preview", json=body).json()["review"],
        checks=[True] * 3,
    )
    assert c.post("/api/market/export", json=body).status_code == 200
    c.post(URL, json=dict(kind="browser_export", status="unconfirmed", ms=500))
    items = events(c)
    assert items["export"]["results"] == {"ok": 1}
    assert items["browser_export"]["results"] == {"unconfirmed": 1}


def test_client_never_supplies_server_events(web):
    c, b, _ = web
    payload = dict(kind="browser_save", status="confirmed", ms=500)
    assert c.post(URL, json=payload, headers={"X-QuantPact": "bad"}).status_code == 403
    for change in [
        dict(kind="save"),
        dict(status="secret"),
        dict(ms=-1),
        dict(ms=True),
        dict(ms=501),
        dict(text="secret"),
    ]:
        assert c.post(URL, json=dict(payload, **change)).status_code == 422
    assert c.post(URL, content="x" * 2049).status_code == 413
    with patch.object(observations, "_replace", side_effect=OSError):
        assert c.post("/api/market/save", json=b).status_code == 200


def test_explicit_unconfirmed_export(web):
    c, body, _ = web
    body.update(
        review=c.post("/api/market/preview", json=body).json()["review"],
        checks=[True] * 3,
    )
    with patch.object(research.editions, "publish", side_effect=OSError):
        res = c.post("/api/market/export", json=body)
    assert res.status_code == 409 and res.json().get("code") == "EXPORT_UNCONFIRMED"


def test_save_and_its_protection_are_published_together(web):
    c, body, _ = web
    with patch.object(observations, "_replace", wraps=observations._replace) as write:
        result = c.post("/api/market/save", json=body)
        assert result.status_code == 200
        assert result.json()["protection"] in ("created", "unchanged", "failed")
        assert write.call_count == 1
    items = events(c)
    assert items["save"]["count"] == items["point"]["count"] == 1
