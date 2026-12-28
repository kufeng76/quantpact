from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import sys
import json
import pytest
from quantpact import update_health
from quantpact.local_io import refresh_lock
from test_research_drafts import setup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import local_snapshot as snap
import check_local_recovery as recovery


@pytest.fixture
def copy(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(snap, "DATA", tmp_path / ".local/share/quantpact")
    monkeypatch.setattr(snap, "STORE", tmp_path / ".local/backups/quantpact")
    root = snap.DATA / "market"
    root.mkdir(mode=0o700, parents=True)
    setup(root)
    (root / "extra.md").write_text("old")
    return snap.run("backup")[0]


def current(now=None):
    return update_health.backup_health(now or datetime.now(timezone.utc), local=True)


def test_old_receipt_cannot_cover_new_work(copy):
    recovery.check(copy.name, "coverage")
    assert current()["coverage"] == "same"
    (snap.DATA / "market/extra.md").write_text("new")
    recovery.check(copy.name, "coverage")
    assert current()["coverage"] == "changed"
    with refresh_lock(snap.DATA / "market"), pytest.raises(ValueError):
        recovery.check(copy.name, "coverage")
    assert current()["coverage"] == "unknown"


def test_restore_receipt_is_bound_to_manifest(copy):
    snap.run("restore", copy.name)
    assert current()["restore"] == "copied"
    recovery.check(copy.name, "restore")
    assert current()["restore"] == "started"
    previous = current()["last_started_at"]
    with (
        patch.object(recovery, "probe", side_effect=TimeoutError),
        pytest.raises(TimeoutError),
    ):
        recovery.check(copy.name, "restore")
    assert current()["restore"] == "failed" and current()["last_started_at"] == previous
    path = copy / "sha256.json"
    path.write_text("{}")
    assert current()["restore"] == "unknown"
    assert current()["status"] != "verified"
    snap.run("backup")
    assert current()["restore"] == "unknown"


def test_clock_and_aging(copy):
    t = datetime.fromisoformat(current()["snapshot_at"])
    snap.run("verify", copy.name)
    assert not current(t + timedelta(hours=24))["stale"]
    assert current(t + timedelta(hours=24, seconds=1))["stale"]
    assert current(t - timedelta(seconds=1))["status"] == "unknown"


def test_missing_and_symlink(copy):
    recovery.check(copy.name, "coverage")
    temp = copy.with_name("moved")
    copy.rename(temp)
    assert current()["coverage"] == "unknown"
    copy.symlink_to(temp)
    with pytest.raises(ValueError):
        recovery.check(copy.name, "coverage")
    assert current()["coverage"] == "unknown"


def test_writer_during_final_inventory_cannot_invalidate_confirmation(copy):
    from quantpact.local_io import LockBusy

    root = snap.DATA / "market"
    with refresh_lock(root):
        pass
    count = 0
    inventory = snap.inventory

    def race(path, *args):
        nonlocal count
        row = inventory(path, *args)
        if path == snap.DATA:
            count += 1
            if count == 2:
                with pytest.raises(LockBusy), refresh_lock(root):
                    (root / "new.md").write_text("later")
        return row

    with patch.object(snap, "inventory", race):
        assert recovery.check(copy.name, "coverage")["coverage"] == "same"
    assert count == 2


def test_wrong_digest_and_missing_identity(copy):
    recovery.check(copy.name, "restore")
    receipt = Path.home() / ".local/state/quantpact/snapshot.json"
    original = json.loads(receipt.read_bytes())
    for change in ("identity", "manifest_id"):
        altered = original.copy()
        if change == "identity":
            del altered[change]
        else:
            altered[change] = "a" * 64
        receipt.write_text(json.dumps(altered))
        assert current()["status"] == "unknown" and current()["restore"] == "unknown"
