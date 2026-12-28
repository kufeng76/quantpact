from dataclasses import asdict
from itertools import product
import json
import sys
from unittest.mock import patch
import pytest
from quantpact import update_result as ur, cli, watchlist, market
from quantpact.local_io import refresh_lock
from test_market_refresh import NOW
from test_watchlist import Daily


@pytest.mark.parametrize(
    "a,b",
    list(
        product(("ok", "waiting", "skipped", "busy", "partial", "failed", "interrupted"), repeat=2)
    ),
)
def test_matrix(a, b, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    day = str(NOW.date())

    def result(outcome):
        # Simulate the two collectors independently, including future partial watchlist data.
        actual = "2026-01-05" if outcome in {"waiting", "failed", "interrupted"} else day
        return ur.UpdateResult(outcome, actual_day=actual, target_day=day)

    with patch.object(ur, "_one", side_effect=[result(a), result(b)]) as route:
        results = ur.run_updates(now=NOW)
        assert [call.args[0] for call in route.call_args_list] == ["market", "watchlist"]
    assert ur.exit_code(results) == int(bool({a, b} & {"failed", "interrupted"}))
    report = ur.report(results)
    for name, value in (("market", a), ("watchlist", b)):
        assert report[name] == asdict(result(value))


def test_market_failure_watch_success(tmp_path):
    watch = tmp_path / "w"
    watchlist.save(watch, ["600519.SH"], "empty")
    with patch.object(market, "update", return_value={"phase": "failed", "message": "fake-secret"}):
        results = ur.run_updates(
            now=NOW, market_root=tmp_path / "m", watch_root=watch, client=Daily()
        )
    assert results["market"].outcome == "failed" and results["watchlist"].outcome == "ok"
    assert ur.exit_code(results) == 1


def test_prior_failure_skipped_now(tmp_path):
    watch = tmp_path / "w"
    watchlist.save(watch, ["600519.SH"], "empty")
    watchlist.update(watch, now=NOW, client=object())
    result = ur.run_updates(now=NOW, market_root=tmp_path / "m", watch_root=watch)
    assert result["watchlist"].outcome == "skipped" and ur.exit_code(result) == 0


def test_busy_does_not_replace_owner(tmp_path):
    with refresh_lock(tmp_path / "w"):
        result = ur.run_updates(now=NOW, watch_root=tmp_path / "w", manual_watch=True)
    assert result["watchlist"].outcome == "busy"
    assert not (tmp_path / "w/watch.json").exists()


def test_cli_diagnostic_allowlist(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    with (
        patch.object(sys, "argv", ["quantpact", "quotes-update", "--json"]),
        patch.object(
            market,
            "update",
            return_value={
                "phase": "failed",
                "message": "SECRET 600519.SH /private/file",
                "stage": "SECRET",
            },
        ),
        patch.object(watchlist, "update", side_effect=ValueError("private-marker")),
    ):
        with pytest.raises(SystemExit) as ex:
            cli.main()
    assert ex.value.code == 1
    out, err = capsys.readouterr()
    assert json.loads(out)["market"]["outcome"] == "failed"
    assert not any(x in out + err for x in ("SECRET", "600519", "private", "file"))


def test_busy_counter_is_per_attempt(tmp_path):
    with refresh_lock(tmp_path / "w"):
        row = ur.run_updates(now=NOW, watch_root=tmp_path / "w", manual_watch=True)["watchlist"]
    assert row.stage == "lock" and row.lock_busy_count == 1


def test_manual_refresh_records_real_stage(tmp_path):
    with patch.object(market.stock_names, "refresh", side_effect=ValueError("broken")):
        row = market.update(tmp_path, now=NOW)
    assert row["phase"] == "failed" and row["stage"] == "directory"


def test_scheduled_abandoned_outside_slot(tmp_path):
    from quantpact.local_io import _write_json

    _write_json(tmp_path / "status.json", dict(automatic=True, phase="running", attempt_id="dead"))
    result = ur.run_updates(
        now=NOW.replace(hour=10), market_root=tmp_path, watch_root=tmp_path / "w"
    )
    assert result["market"].outcome == "interrupted"
    assert result["watchlist"].reason == "empty" and ur.exit_code(result) == 1


def test_no_cross_route_retry_or_health_write(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    from quantpact import update_health

    watch = tmp_path / "w"
    watchlist.save(watch, ["600519.SH"], "empty")
    with (
        patch.object(market, "update", side_effect=OSError("test-private-marker")),
        patch.object(watchlist, "update", wraps=watchlist.update) as run,
    ):
        trial = ur.run_updates(
            now=NOW, watch_root=watch, market_root=tmp_path / "m", client=Daily()
        )
        assert run.call_count == 1
        assert trial["market"].outcome == "failed" and trial["watchlist"].actual_day == str(
            NOW.date()
        )
        for i in range(32):
            assert "warning" not in ur.report(trial)
        logs = list((tmp_path / ".local/state/quantpact/updates").glob("*.json"))
        assert len(logs) == 30 and all(not (p.stat().st_mode & 0o077) for p in logs)
        for p in logs:
            assert all(
                k not in p.read_text() for k in ("test-private-marker", "600519.SH", str(tmp_path))
            )
        before = (watch / "watch.json").read_bytes()
        update_health.inspect_health(tmp_path / "m", watch, now=NOW)
        assert run.call_count == 1 and before == (watch / "watch.json").read_bytes()


def test_watchlist_change_starts_new_attempt_history(tmp_path):
    watchlist.save(tmp_path, ["600519.SH"], "empty")
    done = watchlist.update(tmp_path, now=NOW, client=Daily())
    assert done["last_success_at"]
    same = watchlist.save(tmp_path, done["codes"], done["revision"], automatic=False)
    assert same["last_success_at"] == done["last_success_at"]
    fresh = watchlist.save(tmp_path, ["000001.SZ"], same["revision"], automatic=True)
    assert fresh["record"] is None
    assert not any(
        fresh.get(k)
        for k in (
            "attempted",
            "finished_at",
            "last_success_at",
            "stage",
            "target_day",
            "retry_count",
            "http_retry_count",
            "lock_busy_count",
        )
    )
    assert watchlist.update(tmp_path, now=NOW, client=Daily())["retry_count"] == 0
