import runpy
from pathlib import Path
import pytest
from test_research_drafts import setup
from quantpact import drafts, checkpoints as cp, market
from test_market_refresh import NOW


@pytest.fixture
def bench():
    return runpy.run_path(
        str(Path(__file__).parents[1] / "tools/benchmark_versions.py")
    )


def test_every_version_reachable(tmp_path, bench):
    _, q, b = setup(tmp_path)
    q.update(format="issue15")
    ids = bench["seed"](tmp_path, b, q, 20, NOW)
    assert len(set(ids)) == 20
    for i, key in enumerate(ids):
        assert cp.read_checkpoint(tmp_path, key)["version"] == i + 1
    assert {
        p["checkpoint_id"] for p in cp.list_versions(tmp_path, q, limit=None)
    } == set(ids)
    with pytest.raises(ValueError):
        bench["assert_ids"](ids, ids[:-1])
    next((tmp_path / "checkpoint-sources").glob("*.json")).write_text("{}")
    with pytest.raises(ValueError):
        cp.read_checkpoint(tmp_path, ids[0])


def test_restore_never_crosses_batch(tmp_path, bench):
    c, q, b = setup(tmp_path)
    q.update(format="issue15")
    ids = bench["seed"](tmp_path, b, q, 4, NOW)
    b["fetched"] = "next"
    other = market.publish(tmp_path, b)
    req = dict(q, digest=other["digest"], checkpoint_id=ids[0])
    assert c.post("/api/market/checkpoints/restore", json=req).status_code == 409


def test_scale_decision_needs_repeated_evidence(bench):
    trigger = bench["trigger"]
    assert not trigger([50] * 3, [101, 99, 99], 100)
    assert trigger([50] * 3, [101, 99, 101], 100)
    assert trigger([50] * 3, [100] * 3, 200)
    with pytest.raises(ValueError):
        trigger([50], [99], 100)


def test_periodic_checks_all_points(tmp_path, bench):
    from unittest.mock import patch
    from datetime import timedelta

    _, q, b = setup(tmp_path)
    q.update(format="issue15")
    bench["seed"](tmp_path, b, q, 20, NOW)
    record = drafts.save(
        tmp_path, dict(q, version=20), drafts.edits(dict(q, notes="next"))
    )
    with patch.object(cp, "_read", wraps=cp._read) as read:
        assert (
            cp.periodic(tmp_path, b, record, NOW + timedelta(seconds=300)) == "created"
        )
        assert len({c.args[0] for c in read.call_args_list}) == 20
    assert cp.periodic(tmp_path, b, record, NOW + timedelta(seconds=700)) == "unchanged"
    assert len(cp.list_versions(tmp_path, q, limit=None)) == 21


def test_slot_checks_reject_links(tmp_path):
    link = tmp_path / "link"
    link.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        cp._private(link)


def test_duplicate_trial_samples_rejected(bench):
    with pytest.raises(ValueError):
        bench["distinct_trials"]([[[10, 5]] * 55] * 3)


def test_five_formats_sources(tmp_path):
    _, q, b = setup(tmp_path)
    formats = ("base", "series12", "lead13", "feature14", "issue15")
    for i, fmt in enumerate(formats):
        req = dict(q, format=fmt)
        rows = drafts.save(tmp_path, req, drafts.edits(req))
        cp.capture(tmp_path, b, rows, reason="manual", now=NOW)
        assert len(cp.list_versions(tmp_path, req, limit=None)) == 1
    assert len(list((tmp_path / "checkpoint-sources").glob("*.json"))) == 1
    b["fetched"] = "separate"
    new = market.publish(tmp_path, b)
    req = dict(q, format="issue15", digest=new["digest"])
    rows = drafts.save(tmp_path, req, drafts.edits(req))
    cp.capture(tmp_path, new, rows, reason="manual", now=NOW)
    items = cp.list_versions(tmp_path, req, limit=None)
    assert len({item["digest"] for item in items}) == 2
    assert len(list((tmp_path / "checkpoint-sources").glob("*.json"))) == 2
