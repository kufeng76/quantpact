from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta
import fcntl
import json
import multiprocessing
from unittest.mock import patch
from test_market_refresh import NOW
from quantpact import update_result as ur, observations as obs
import pytest


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


def test_market_delay_is_not_watch_fetch_time():
    with (
        patch.object(
            ur, "_one", side_effect=[ur.UpdateResult("ok"), ur.UpdateResult("ok")]
        ),
        patch.object(ur, "clock", side_effect=[0, 120, 120, 123]),
    ):
        ur.run_updates(now=NOW + timedelta(seconds=8), planned=NOW)
    items = obs.summary(now=NOW)["days"][0]["events"]
    assert items["market"]["delay_ms"] == 8000
    assert items["watchlist"]["queue_ms"] == 120000
    assert items["watchlist"]["ms"] == 3000
    assert items["watchlist"]["gap_ms"] == 0


def test_daily_rollover_and_faults(tmp_path):
    for i in range(65):
        assert obs.record(
            "home", {"status": "ok", "ms": 5}, now=NOW + timedelta(days=i)
        )
    now = NOW + timedelta(days=64)
    assert len(obs.summary(now=now)["days"]) == 60
    assert obs.summary(now=NOW)["state"] == "incomplete"
    f = obs.directory() / f"{now.date()}.json"
    assert not f.stat().st_mode & 0o077
    f.write_text('{"events":{"secret":{}}}')
    assert not obs.record("home", {"status": "ok"}, now=now)
    report = obs.summary(now=now)
    assert "secret" not in json.dumps(report) and report["state"] == "incomplete"
    assert sum(p.stat().st_size for p in f.parent.iterdir()) <= 5 * 1024**2


def _write_many():
    for _ in range(100):
        assert obs.record("home", {"status": "ok", "ms": 20}, now=NOW)


def test_two_processes():
    jobs = [multiprocessing.Process(target=_write_many) for _ in range(2)]
    for p in jobs:
        p.start()
    for p in jobs:
        p.join(30)
        assert p.exitcode == 0
    assert obs.summary(now=NOW)["days"][0]["events"]["home"]["count"] == 200


def test_disable_and_unsafe(tmp_path):
    flag = tmp_path / ".config/quantpact/observations.off"
    flag.parent.mkdir(parents=True)
    flag.touch()
    assert not obs.record("home", {"status": "ok"}, now=NOW)
    assert obs.summary(now=NOW)["state"] == "disabled"
    flag.unlink()
    obs.directory().parent.mkdir(parents=True, mode=0o700)
    obs.directory().symlink_to(tmp_path)
    assert not obs.record("home", {"status": "ok"}, now=NOW)
    assert not list(tmp_path.glob("*.json"))


def test_scheduled_ten_days():
    for i in range(10):
        day = NOW + timedelta(days=i)
        for hour, status in zip([16, 17, 19], ["ok", "waiting", "skipped"]):
            result = ur.UpdateResult(
                status, actual_day=str(day.date()), target_day=str(day.date())
            )
            with patch.object(ur, "_one", return_value=result):
                ur.run_updates(now=day.replace(hour=hour))
    report = obs.summary(now=day)
    assert len(report["days"]) == 10
    for row in report["days"]:
        for event in row["events"].values():
            assert event["results"] == {"ok": 1, "waiting": 1, "skipped": 1}
            assert sum(event["buckets"].values()) == 2


def test_disk_full_and_invalid():
    assert not obs.record("home", dict(status="secret"), now=NOW)
    with patch.object(obs, "_replace", side_effect=OSError("full")):
        assert not obs.record("home", dict(status="ok"), now=NOW)
    assert obs.summary(now=NOW)["state"] == "incomplete"


def test_history_outcomes_and_recheck():
    days = ["2026-01-02"]
    record = dict(start="2026-01-01", days={"2026-01-02": []})
    assert obs.history([], record, dict(missing_days=days)) == "first"
    assert obs.history(days, record, dict(missing_days=days)) == "ongoing"
    assert obs.history(days, record, dict(status="ok")) == "restored"
    assert (
        obs.history(days, dict(start="2026-01-03", days={}), dict(status="ok"))
        == "expired_gap"
    )
    assert obs.audit({}, False) == {"status": "closed"}
    for day in range(3):
        assert obs.record(
            "audit",
            dict(status="ok", eligible=["2026-01-02", "2026-01-03"], verified=days),
            now=NOW + timedelta(days=day),
        )
    assert obs.summary(now=NOW + timedelta(days=2))["coverage"] == {
        "eligible": 2,
        "verified": 1,
        "incomplete": 0,
    }


def test_manual_and_realtime(tmp_path):
    with patch.object(
        ur.market,
        "update",
        return_value=dict(phase="published", latest=str(NOW.date())),
    ):
        ur.manual_market(tmp_path)
    assert (
        obs.summary(now=ur.datetime.now(ur.ZONE))["days"][0]["events"]["manual_market"][
            "count"
        ]
        == 1
    )


def test_subset_does_not_restore_original_gap(tmp_path):
    from test_watch_history import Feed, CODES, GAP
    from quantpact import watchlist as wl

    root = tmp_path / "watch"
    wl.save(root, CODES, "empty")
    wl.update(root, client=Feed(), now=NOW)
    state = wl.update(root, client=Feed({GAP}), now=NOW)
    with patch.object(
        obs,
        "emit",
        side_effect=lambda kind, status: obs.record(kind, dict(status=status), now=NOW),
    ):
        wl.save(root, CODES[:1], state["revision"])
    assert wl.read(root)["missing_days"] == [GAP]
    wl.update(root, client=Feed(), now=NOW)
    events = obs.summary(now=NOW)["days"]
    assert not any("restored" in row["events"]["history"]["results"] for row in events)


def test_confirmed_only_and_new_days():
    for i in range(12):
        when = NOW + timedelta(days=i)
        for status, ms in [("confirmed", 650), ("unconfirmed", 5000), ("failed", 2000)]:
            assert obs.record("browser_save", dict(status=status, ms=ms), now=when)
        for _ in range(2):
            assert obs.record(
                "market",
                dict(
                    status="ok" if i != 11 else "failed",
                    actual_day=str((NOW + timedelta(days=min(i, 10))).date()),
                ),
                now=when,
            )
    report = obs.summary(now=when)
    assert report["new_days"] == 10
    assert report["days"][0]["events"]["browser_save"]["confirmed_buckets"] == {
        "650": 1
    }


def test_contended_lock_marks_gap_without_rewriting_the_day():
    assert obs.record("home", {"status": "ok"}, now=NOW)
    path = obs.directory() / f"{NOW.date()}.json"
    before = path.read_bytes()
    with (obs.directory() / ".lock").open("rb") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        assert not obs.record("home", {"status": "ok"}, now=NOW)
    assert path.read_bytes() == before
    assert obs.summary(now=NOW)["state"] == "incomplete"


def test_parallel_summaries_match_serial_fields_and_rotate(monkeypatch, tmp_path):

    def sample(i):
        stamp = NOW + timedelta(seconds=i)
        day = str(NOW.date() + timedelta(days=i))
        assert obs.record("market", dict(
            status="ok", ms=20, delay_ms=i, locks=i, stage="publish", slot="1630",
            actual_day=day, target_day=day,
        ), now=stamp)
        assert obs.record("audit", dict(
            status="ok", eligible=[day, str(NOW.date())], verified=[day], incomplete=[],
        ), now=stamp)
        assert obs.record("browser_save", dict(status="confirmed", ms=50), now=stamp)

    sample(0)
    sample(1)
    expected = obs.summary(now=NOW)
    monkeypatch.setenv("HOME", str(tmp_path / "parallel"))
    sample(0)
    root = obs.directory()
    primary = root / f"{NOW.date()}.json"
    primary.rename(root / f"{NOW.date()}.01.json")
    sample(1)
    assert obs.summary(now=NOW) == expected
    assert list(root.glob("*.json")) == [primary]
    future = NOW + timedelta(days=60)
    assert obs.record("home", dict(status="ok"), now=future)
    assert [p.name for p in root.glob("*.json")] == [f"{future.date()}.json"]
    assert not obs.record("home", dict(status="ok"), now=NOW)


def test_daily_limit_preserves_previous_file(monkeypatch):
    assert obs.record("home", dict(status="ok"), now=NOW)
    path = obs.directory() / f"{NOW.date()}.json"
    before = path.read_bytes()
    monkeypatch.setattr(obs, "MAX_BYTES", len(before))
    assert not obs.record("home", dict(status="ok", ms=25), now=NOW)
    assert path.read_bytes() == before
    assert obs.summary(now=NOW)["state"] == "incomplete"


def test_interrupted_allocation_is_rebuilt_without_replaying():
    assert obs.record("home", dict(status="ok"), now=NOW)
    hint = obs.directory() / ".publish"
    hint.touch(mode=0o600)
    hint.write_bytes(b'["2026-01')
    assert obs.record("home", dict(status="ok"), now=NOW)
    assert obs.summary(now=NOW)["days"][0]["events"]["home"]["count"] == 2
    assert not hint.exists()


def test_publish_lock_never_follows_a_link(tmp_path):
    assert obs.record("home", dict(status="ok"), now=NOW)
    path = obs.directory() / ".publish"
    external = tmp_path / "external"
    external.write_bytes(b"unchanged")
    external.chmod(0o600)
    path.symlink_to(external)
    assert not obs.record("home", dict(status="ok"), now=NOW)
    assert external.read_bytes() == b"unchanged"
    assert obs.summary(now=NOW)["state"] == "incomplete"


def test_simultaneous_first_writes_share_a_single_day():
    from threading import Barrier

    start = Barrier(32)

    def reports(_):
        start.wait(timeout=10)
        for _ in range(75):
            assert obs.record("home", dict(status="ok", ms=25), now=NOW)

    with ThreadPoolExecutor(start.parties) as pool:
        list(pool.map(reports, range(start.parties)))
    result = obs.summary(now=NOW)
    assert result["state"] == "ok"
    event = result["days"][0]["events"]["home"]
    assert event["count"] == 2400
    assert event["ms"] == 60000


def test_day_hint_write_failure_does_not_replay_a_committed_event():
    with patch.object(obs.os, "pwrite", side_effect=OSError("full")):
        assert obs.record("home", dict(status="ok"), now=NOW)
    assert obs.record("home", dict(status="ok"), now=NOW)
    result = obs.summary(now=NOW)
    assert result["state"] == "ok"
    assert result["days"][0]["events"]["home"]["count"] == 2


def test_writes_leave_one_legacy_readable_day():
    from threading import Event

    assert obs.record("home", dict(status="ok", ms=25), now=NOW)
    root = obs.directory()
    started = Event()

    def write():
        started.set()
        return obs.record("home", dict(status="ok", ms=25), now=NOW)

    with ThreadPoolExecutor(1) as pool:
        with (root / ".lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = pool.submit(write)
            assert started.wait(1)
            # Simulate a stalled writer holding the file past the former 250 ms budget.
            assert not wait([result], timeout=0.35).done
        assert result.result()
    row = json.loads((root / f"{NOW.date()}.json").read_bytes())
    assert row["events"]["home"]["count"] == 2
    assert set(p.name for p in root.iterdir()) == {".lock", f"{NOW.date()}.json"}


def test_previous_parts_are_compacted_on_read():
    import shutil

    assert obs.record("home", dict(status="ok", ms=25), now=NOW)
    root = obs.directory()
    path = root / f"{NOW.date()}.json"
    for i in range(1, 64):
        shutil.copy(path, root / f"{NOW.date()}.{i:02}.json")
        (root / f".lock.{i:02}").touch(mode=0o600)
    (root / ".publish").touch(mode=0o600, exist_ok=True)
    report = obs.summary(now=NOW)
    assert report["days"][0]["events"]["home"]["count"] == 64
    assert json.loads(path.read_bytes()) == report["days"][0]
    assert {p.name for p in root.iterdir()} == {".lock", path.name}
    assert obs.summary(now=NOW) == report


@pytest.mark.parametrize("fault", ["prepare", "retire", "publish"])
def test_resume_compaction_once(monkeypatch, fault):
    from pathlib import Path
    import shutil

    assert obs.record("home", dict(status="ok", ms=25), now=NOW)
    root = obs.directory()
    primary = root / f"{NOW.date()}.json"
    parts = [root / f"{NOW.date()}.{n:02}.json" for n in (1, 2)]
    for path in parts:
        shutil.copy(primary, path)
    replace = Path.replace
    unlink = Path.unlink

    def interrupt_replace(path, dest):
        if (fault == "publish" and dest == primary) or (fault == "prepare" and dest.suffix == ".fold"):
            raise OSError("interrupted")
        return replace(path, dest)

    def interrupt_unlink(path, *args, **kwargs):
        if fault == "retire" and path == parts[1]:
            raise OSError("interrupted")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "replace", interrupt_replace)
        m.setattr(Path, "unlink", interrupt_unlink)
        assert obs.summary(now=NOW)["state"] == "incomplete"
    if fault == "prepare":
        assert all(path.exists() for path in parts)
    else:
        assert json.loads(primary.with_suffix(".fold").read_bytes())["events"]["home"]["count"] == 3
    result = obs.summary(now=NOW)
    assert result["state"] == "ok"
    assert result["days"][0]["events"]["home"]["count"] == 3
    assert obs.summary(now=NOW) == result
    assert sorted(p.name for p in root.iterdir()) == [".lock", primary.name]


def test_invalid_part_is_never_discarded():
    assert obs.record("home", dict(status="ok"), now=NOW)
    root = obs.directory()
    primary = root / f"{NOW.date()}.json"
    before = primary.read_bytes()
    part = root / f"{NOW.date()}.03.json"
    part.write_bytes(b"damaged")
    part.chmod(0o600)
    assert obs.summary(now=NOW)["state"] == "incomplete"
    assert primary.read_bytes() == before and part.read_bytes() == b"damaged"


def test_first_upgrade_and_waiting_threads_all_commit(monkeypatch):
    from threading import Barrier
    from time import sleep
    import shutil

    assert obs.record("home", dict(status="ok"), now=NOW)
    root = obs.directory()
    (root / ".publish").touch(mode=0o600)
    shutil.copy(root / f"{NOW.date()}.json", root / f"{NOW.date()}.01.json")
    original = obs._compact

    def slow_upgrade(*args):
        sleep(0.08)
        return original(*args)

    monkeypatch.setattr(obs, "_compact", slow_upgrade)
    monkeypatch.setattr(obs, "LOCK_TIMEOUT", 0.04)
    gate = Barrier(8)

    def report(_):
        gate.wait(timeout=10)
        return obs.record("home", dict(status="ok"), now=NOW)

    with ThreadPoolExecutor(8) as pool:
        assert all(pool.map(report, range(8)))
    result = obs.summary(now=NOW)
    assert result["state"] == "ok"
    assert result["days"][0]["events"]["home"]["count"] == 10


def test_portable_wait_stops_at_deadline(monkeypatch):
    monkeypatch.setattr(obs, "sys", type("Platform", (), {"platform": "linux"}))
    with patch.object(obs, "time") as clock, patch.object(
        obs.fcntl, "flock", side_effect=BlockingIOError
    ) as lock:
        clock.monotonic.side_effect = [0.019, 0.020]
        with pytest.raises(BlockingIOError):
            obs._acquire(None, 0.020, False)
        assert lock.call_count == 2
        clock.sleep.assert_called_once()
