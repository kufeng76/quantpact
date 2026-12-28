from datetime import datetime, timedelta
from unittest.mock import patch
import pytest
from quantpact import checkpoints as cp, drafts
from test_market_refresh import NOW
from test_research_drafts import setup


def test_three_saves_and_manual_mark(tmp_path):
    c, req, data = setup(tmp_path)
    req.update(issue15=True)
    for i in range(3):
        req.update(notes=str(i), version=i)
        assert c.post("/api/market/save", json=req).status_code == 200
        if i == 1:
            mark = cp.capture(
                tmp_path,
                data,
                drafts.restore(tmp_path, req)["current"],
                reason="manual",
                now=datetime.now(NOW.tzinfo),
            )
    assert cp.read_checkpoint(tmp_path, mark)["version"] == 2
    assert drafts.restore(tmp_path, req)["current"]["version"] == 3
    assert len(cp.list_versions(tmp_path, req)) == 2


def test_periodic_failure_keeps_saved_version(tmp_path):
    c, req, data = setup(tmp_path)
    req["issue15"] = True
    with patch.object(cp, "capture", side_effect=OSError):
        result = c.post("/api/market/save", json=req).json()
    assert result["version"] == 1 and result["protection"] == "failed"
    second = c.post("/api/market/save", json=dict(req, version=1, notes="修改")).json()
    assert second["version"] == 2 and second["protection"] == "created"


def test_duplicate_export_reuses_source(tmp_path):
    c, req, data = setup(tmp_path)
    req.update(issue15=True)
    req.update(review=c.post("/api/market/preview", json=req).json()["review"], checks=[True] * 3)
    for _ in range(2):
        assert c.post("/api/market/export", json=req).status_code == 200
    assert len(cp.list_versions(tmp_path, req)) == 1
    assert len(list((tmp_path / "checkpoint-sources").glob("*.json"))) == 1
    next((tmp_path / "checkpoint-sources").glob("*.json")).write_text("{}")
    assert c.post("/api/market/export", json=req).status_code == 409


@pytest.mark.parametrize("seconds,created", [(299, False), (300, True), (301, True), (-100, True)])
def test_periodic_boundaries(tmp_path, seconds, created):
    _, req, data = setup(tmp_path)
    req.update(issue15=True)
    r = drafts.save(tmp_path, req, drafts.edits(req))
    cp.capture(tmp_path, data, r, reason="auto", now=NOW)
    changed = dict(r, version=2, edits=dict(r["edits"], title="新"))
    assert (
        cp.periodic(tmp_path, data, changed, NOW + timedelta(seconds=seconds)) == "created"
    ) == created


def test_auto_timer_uses_latest_success_even_on_same_version(tmp_path):
    _, req, data = setup(tmp_path)
    req.update(issue15=True)
    record = drafts.save(tmp_path, req, drafts.edits(req))
    cp.capture(tmp_path, data, record, reason="auto", now=NOW)
    cp.capture(tmp_path, data, record, reason="manual", now=NOW + timedelta(seconds=240))
    changed = dict(record, version=2, edits=dict(record["edits"], notes="新稿"))
    with patch.object(
        cp,
        "_records",
        return_value=iter(sorted(cp._records(tmp_path, record), key=lambda r: r["created"])),
    ):
        assert cp.periodic(tmp_path, data, changed, NOW + timedelta(seconds=301)) == "unchanged"
