from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess

import pytest

from quantpact.indicators import compute
from quantpact.inputs import load_inputs
from quantpact.snapshot import publish
from quantpact.reconcile import QualityError

DAY = date(2026, 12, 16)
POOL = "WATCH01"
ROOT = Path(__file__).parents[1] / "examples/daily"


@pytest.fixture
def data():
    return load_inputs(ROOT)


def test_six_metrics_and_flags(data):
    flags = compute(data, DAY, POOL)
    assert tuple(flags.counts.values()) == (5, 2, 2, 1, 4, 2)
    assert flags.directions == dict(A="UP", B="UP", C="DOWN", D="DOWN", E="FLAT")
    assert flags.trends == dict(A=True, B=False, C=True, D=False, E=None)
    assert flags.trend_error is None


def test_exact_equality_adjustment_and_reference(data):
    for key in data.bars:
        if key[1] == "A":
            data.bars[key] = Decimal("20"), Decimal("20")
            data.factors[key] = Decimal(1)
    # Split halves the raw close. Compare against the supplied reference, not yesterday.
    data.bars[DAY, "A"] = Decimal("10"), Decimal("9.99")
    data.factors[DAY, "A"] = Decimal(2)
    flags = compute(data, DAY, POOL)
    assert flags.directions["A"] == "UP"
    assert flags.trends["A"] is False
    data.factors[DAY, "A"] = Decimal("2.00000000000000000000000000000001")
    assert compute(data, DAY, POOL).trends["A"] is True


def test_skip_proven_suspension_and_allow_pre_entry(data):
    d = DAY - timedelta(days=1)
    data.sessions[d, "A"] = "SUSPENDED"
    del data.bars[d, "A"]
    # Move A's entry to the last day. Earlier pool totals now exclude A,
    # but its historical quotes and proven suspension remain available.
    for key in data.manifest:
        if key[0] < DAY:
            data.manifest[key] = ("READY", 4, "before-entry")
    del data.members[POOL, "A", date(2026, 11, 1)]
    data.members[POOL, "A", DAY] = date(2027, 1, 1)
    assert compute(data, DAY, POOL).trends["A"] is True


def test_no_future_lookahead(data):
    original = compute(data, DAY, POOL)
    tomorrow = DAY + timedelta(days=1)
    data.calendar[tomorrow] = "OPEN"
    data.bars[tomorrow, "A"] = Decimal(10000), Decimal("0.01")
    data.factors[tomorrow, "A"] = Decimal("9")
    assert compute(data, DAY, POOL) == original


@pytest.mark.parametrize("missing,reason", [
    ("factors", "FACTOR_MISSING"), ("bars", "HISTORY_MISSING"),
    ("sessions", "SESSION_MISSING"), ("calendar", "CALENDAR_MISSING"),
    ("manifest", "HISTORY_NOT_READY"),
])
def test_incomplete_history_never_becomes_new_listing(data, missing, reason):
    d = date(2026, 12, 9)
    key = {"calendar": d, "manifest": (d, POOL)}.get(missing, (d, "A"))
    del getattr(data, missing)[key]
    result = compute(data, DAY, POOL)
    assert result.trend_error == reason
    assert result.trends is None
    assert tuple(result.counts.values()) == (5, 2, 2, 1)


def test_warmup_is_not_ipo(data):
    result = compute(data, date(2026, 11, 12), POOL)
    assert result.trend_error == "CALENDAR_MISSING"
    assert result.trends is None


@pytest.mark.parametrize("file,code", [("manifest", "MANIFEST_MISSING"), ("bars", "MISSING_SYMBOL")])
def test_day_missing_blocks_all(data, file, code):
    del getattr(data, file)[DAY, POOL if file == "manifest" else "C"]
    with pytest.raises(QualityError, match=code):
        compute(data, DAY, POOL)


def test_old_fixture_never_silently_skips_a_gap(sample):
    flags = compute(load_inputs(sample), DAY, POOL)
    assert flags.trends is None
    assert flags.counts["up_count"] == 2


def test_release_idempotence_history_and_repair(data, tmp_path):
    first = publish(data, tmp_path)
    assert first == publish(data, tmp_path)
    assert first.path.stat().st_mode & 0o222 == 0
    assert sha256(first.path.read_bytes()).hexdigest() == first.digest
    record = json.loads((first.path.parent / "release.json").read_text())
    assert record["input_digest"] == data.digest
    assert record["sha256"] == first.digest
    with closing(sqlite3.connect(first.path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT count(DISTINCT pool_version) FROM evidence").fetchone() == (2,)
        assert db.execute("SELECT count(*),sum(eligible),sum(above) FROM trend_flags WHERE day='2026-12-16'").fetchone() == (5, 4, 2)
        assert db.execute("SELECT state,expected_rows FROM trend_batch WHERE day='2026-12-16'").fetchone() == ("READY", 5)
    del data.factors[DAY, "C"]
    second = publish(data, tmp_path)
    assert second.path != first.path
    assert sha256(first.path.read_bytes()).hexdigest() == first.digest
    assert states(second.path) == ("READY", "BLOCKED")
    del data.bars[DAY, "A"]
    third = publish(data, tmp_path)
    assert states(third.path) == ("BLOCKED", "BLOCKED")
    with closing(sqlite3.connect(third.path)) as db:
        for table in ("market_flags", "trend_flags"):
            assert db.execute(f"SELECT count(*) FROM {table} WHERE day='2026-12-16'").fetchone() == (0,)


def states(path):
    with closing(sqlite3.connect(path)) as db:
        return tuple(db.execute(f"SELECT state FROM {group}_batch WHERE day='2026-12-16'").fetchone()[0]
                     for group in ("market", "trend"))


def test_interrupt_never_replaces_old_release(data, tmp_path, monkeypatch):
    old = publish(data, tmp_path)
    prior = set(tmp_path.iterdir())
    del data.factors[DAY, "B"]
    def fail(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(Path, "write_text", fail)
    with pytest.raises(OSError, match="disk full"):
        publish(data, tmp_path)
    assert set(tmp_path.iterdir()) == prior
    assert sha256(old.path.read_bytes()).hexdigest() == old.digest


def test_daily_cli(tmp_path):
    response = subprocess.check_output(["quantpact", "daily", "--day", DAY.isoformat(),
                                        "--out", str(tmp_path)], cwd=tmp_path)
    report = json.loads(response)
    assert report["counts"]["above_ma20_count"] == 2
    assert Path(report["snapshot"]).is_file()


def test_conflicting_past_batch_blocks_only_trend(data):
    data.manifest[date(2026, 12, 8), POOL] = ("READY", 4, "bad")
    result = compute(data, DAY, POOL)
    assert result.trend_error == "MANIFEST_CONFLICT"
    assert result.trends is None
    assert result.counts["traded_count"] == 5


def test_past_pool_shortage_cannot_be_hidden_by_member_exit(data):
    del data.bars[date(2026, 12, 9), "G"]
    assert compute(data, DAY, POOL).trend_error == "HISTORY_MISSING"


def test_entire_pool_suspended_is_a_verified_zero(data):
    for symbol in "ABCDE":
        data.sessions[DAY, symbol] = "SUSPENDED"
        del data.bars[DAY, symbol]
    data.manifest[DAY, POOL] = ("READY", 0, "halt")
    assert tuple(compute(data, DAY, POOL).counts.values()) == (0, 0, 0, 0, 0, 0)


def test_published_file_is_verified_on_reuse(data, tmp_path):
    release = publish(data, tmp_path)
    release.path.chmod(0o600)
    release.path.write_bytes(b"corrupt")
    with pytest.raises(QualityError, match="RELEASE_CONFLICT"):
        publish(data, tmp_path)


def test_20th_bar_and_missing_calendar_day(data):
    assert compute(data, date(2026, 12, 8), POOL).trends is None
    assert compute(data, date(2026, 12, 9), POOL).counts["ma20_eligible_count"] == 5
    del data.calendar[date(2026, 12, 12)]
    assert compute(data, DAY, POOL).trend_error == "CALENDAR_MISSING"


def test_release_uses_separate_pool_and_source_revisions(data, tmp_path):
    initial = publish(data, tmp_path)
    data.manifest[DAY, POOL] = ("READY", 5, "revised")
    revised = publish(data, tmp_path)
    assert initial.path != revised.path
    def versions(release):
        with closing(sqlite3.connect(release.path)) as db:
            return db.execute("SELECT pool_version,revision FROM evidence WHERE day='2026-12-16'").fetchone()
    old_pool, old_revision = versions(initial)
    assert versions(revised) == (old_pool, "revised")
    assert old_revision == "v2"


def test_daily_identifies_pool_and_source_versions(data, tmp_path):
    from quantpact.universe import universe

    result = json.loads(subprocess.check_output(
        ["quantpact", "daily", "--day", DAY.isoformat()], cwd=tmp_path))
    assert result["pool_version"] == universe(data, DAY, POOL).version
    assert result["source_revision"] == "v2"
    assert result["input_digest"] == data.digest
    assert result["members"] == 6


def test_daily_blocked_market_has_no_result(sample, tmp_path):
    proc = subprocess.run(["quantpact", "daily", "--root", str(sample), "--day", "2026-12-11"],
                          capture_output=True, text=True, cwd=tmp_path)
    assert proc.returncode != 0
    assert "MISSING_SYMBOL" in proc.stderr
    assert not proc.stdout


def test_cannot_publish_without_member_evidence(data, tmp_path):
    data.members.clear()
    with pytest.raises(QualityError):
        publish(data, tmp_path)
    assert not list(tmp_path.iterdir())


def test_cross_day_swap_detected_before_publication(data, tmp_path):
    data.bars[DAY, "G"] = data.bars.pop((DAY, "C"))
    with pytest.raises(QualityError, match="WRONG_SYMBOL"):
        compute(data, DAY, POOL)
    release = publish(data, tmp_path)
    assert states(release.path) == ("BLOCKED", "BLOCKED")
    with closing(sqlite3.connect(release.path)) as db:
        assert db.execute("SELECT reason FROM market_batch WHERE day='2026-12-16'").fetchone() == ("WRONG_SYMBOL",)
