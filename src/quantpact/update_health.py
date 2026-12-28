"""Read-only diagnosis. Reconcile only at startup or under the appropriate writer lock."""

import fcntl
import json
from datetime import date, datetime
from pathlib import Path

from . import market_refresh, market_store, watch_refresh, watchlist
from .common import ZONE, checksum
from .local_io import refresh_lock
from .update_result import STAGES, count, published_outcome, timestamp
from .update_state import target

ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def reconcile(market_root, watch_root):
    if market_root and (market_root / "status.json").exists():
        try:
            market_refresh.status(market_root)
        except ERRORS:
            pass
    if watch_root and (watch_root / "watch.json").exists():
        try:
            with watch_refresh.collection_lock(watch_root), refresh_lock(watch_root):
                row = watchlist.read(watch_root)
                if row["status"] == "running":
                    watchlist._write(
                        watch_root,
                        dict(row, status="interrupted", message="上次自选更新中断"),
                    )
        except ERRORS:
            pass


def display_state(root):
    try:
        return market_refresh.read_status(root)
    except ERRORS:
        return dict(unavailable=True, message="更新状态不可用，请检查本机备份。")


def locked(root):
    path = root / ".refresh.lock"
    if not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def _inspect(root, market, now):
    if root is None:
        return dict(outcome="skipped", reason="not_configured")
    end = str(target(now))
    data = market_store.load(root) if market else None
    actual = max(data["days"]) if data else None
    try:
        row = market_refresh.read_status(root) if market else watchlist.read(root)
        if type(row.get("automatic")) is not bool:
            raise ValueError
    except ERRORS:
        return dict(outcome="failed", reason="invalid_state", actual_day=actual, target_day=end)
    if not market:
        data = row["record"]
        actual = max(data["days"]) if data else None
    if actual:
        actual = date.fromisoformat(actual).isoformat()
    warnings = []
    stage = row.get("stage", "check")
    if market and data:
        if row.get("latest") and row["latest"] != actual:
            warnings.append("date_mismatch")
        if row.get("phase") == "published" and (
            row.get("attempt_id")
            and row["attempt_id"] != data.get("attempt_id")
            or row.get("published_digest")
            and row["published_digest"] != data["digest"]
        ):
            warnings.append("batch_mismatch")
        if any(d["outcome"] == "incomplete" for d in data.get("day_audit", {}).values()):
            warnings.append("recheck_incomplete")
    missing = row.get("missing_days", []) if not market else []
    if missing:
        warnings.append("history_gap")
    outcome, reason = _outcome(root, market, data, row, actual, end, warnings)
    next_check = _next_check(now, row, actual, empty=reason == "empty")
    return dict(
        outcome=outcome,
        reason=reason,
        actual_day=actual,
        target_day=end,
        started_at=timestamp(row.get("attempted")),
        finished_at=timestamp(row.get("finished_at")),
        last_success_at=timestamp(row.get("last_success_at")),
        retry_count=count(row.get("retry_count")),
        lock_busy_count=count(row.get("lock_busy_count")),
        http_retry_count=count(row.get("http_retry_count")),
        stage=stage if stage in STAGES else "check",
        next_check=next_check,
        warnings=warnings,
        missing_days=missing,
    )


def _outcome(root, market, data, row, actual, end, warnings):
    phase = row.get("phase" if market else "status")
    if phase == "running":
        if market and data and data.get("attempt_id") and data["attempt_id"] == row.get("attempt_id"):
            warnings.append("status_pending")
            outcome, reason = published_outcome(actual, end, warnings), "status_pending"
        elif locked(root / "collector") or (not market and locked(root)):
            outcome, reason = "busy", "owner_active"
        else:
            outcome, reason = "interrupted", "previous_interrupted"
    elif "history_gap" in warnings and (
        phase not in ("failed", "interrupted") or row.get("stage") == "validation"
    ):
        outcome, reason = "failed", "history_gap"
    elif phase in ("failed", "interrupted"):
        outcome, reason = phase, "update_failed"
    elif not market and not row["codes"]:
        outcome, reason = "skipped", "empty"
    elif "batch_mismatch" in warnings:
        outcome, reason = "failed", "batch_mismatch"
    elif "date_mismatch" in warnings:
        outcome, reason = "failed", "date_mismatch"
    elif not actual or actual < end:
        outcome, reason = "waiting", "awaiting_data"
    else:
        outcome, reason = ("partial", "recheck_incomplete") if warnings else ("ok", "current")
    return outcome, reason


def _next_check(now, row, actual, *, empty):
    slot = watchlist._slot(now)
    later = [v for v in watchlist.SLOTS if v > now.hour * 100 + now.minute]
    if not row["automatic"] or empty:
        next_check = "自动更新已暂停" if not row["automatic"] else "请先添加自选"
    elif now.weekday() < 5 and slot and row.get("slot") != slot and actual != str(now.date()):
        next_check = "下一次后台检查"
    elif now.weekday() < 5 and later and actual != str(now.date()):
        next_check = f"{later[0] // 100:02}:{later[0] % 100:02}"
    else:
        next_check = "下一工作日 16:30"
    return next_check


def inspect_health(market_root, watch_root, *, now):
    report = {}
    for key, root in [("market", market_root), ("watchlist", watch_root)]:
        try:
            report[key] = _inspect(root, key == "market", now.astimezone(ZONE))
        except ERRORS:
            report[key] = dict(outcome="failed", reason="invalid_state")
    from . import observations

    report["observations"] = observations.summary(now=now)
    report["backup"] = backup_health(now)
    report["local_backup"] = backup_health(now, local=True)
    return report


def backup_health(now, *, local=False):
    result = dict(status="unknown", online="unknown", stale=True)
    if local:
        result.update(coverage="unknown", restore="unknown")
    path = Path.home() / ".local/state/quantpact" / ("snapshot.json" if local else "backup.json")
    try:
        if (
            path.is_symlink()
            or path.parent.is_symlink()
            or not path.is_file()
            or path.stat().st_size > 32768
            or path.stat().st_mode & 0o077
            or path.parent.stat().st_mode & 0o077
        ):
            return result
        row = json.loads(path.read_bytes())
        if row["status"] not in ("failed", "verified"):
            return result
        stamp = timestamp(row.get("snapshot_at"))
        age = (now - datetime.fromisoformat(stamp)).total_seconds() if stamp else -1
        if local:
            if age < 0:
                return result
            proof = _local_proof(row, now, stamp)
            proof.pop("verified_at", None)
            result.update(proof)
        seconds = row.get("seconds")
        return dict(
            result,
            status=row["status"],
            verified_at=timestamp(row.get("verified_at")),
            snapshot_at=stamp,
            stale=not 0 <= age <= 86400,
            files=count(row.get("files")),
            size=count(row.get("size")),
            seconds=seconds if type(seconds) in (int, float) and 0 <= seconds < 1e8 else None,
            reason=row.get("reason")
            if row.get("reason")
            in (
                "copy",
                "restore-check",
                "unknown_disk",
                "missing_mount",
                "encryption_unverified",
                "same_disk",
                "disk_changed",
                "missing_market",
                "missing_code",
                "already_exists",
                "no_space",
                "unsafe_destination",
            )
            else "invalid_package",
        )
    except (*ERRORS, OverflowError):
        return result


def _local_proof(row, now, stamp):
    """Read bounded receipt and manifest metadata, never scan a live directory here."""
    import re
    import stat
    from datetime import timezone

    name = datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    evidence = dict(row)
    if evidence.pop("proof", None) != checksum(evidence):
        raise ValueError
    if "identity" not in row:
        if any(k in row for k in ("coverage", "restore")):
            raise ValueError
        return {}
    if name != row["stamp"] or not re.fullmatch("[0-9a-f]{64}", row["manifest_id"]):
        raise ValueError
    folder = Path.home() / ".local/backups/quantpact" / name
    for directory in (folder.parent, folder, folder / "data"):
        if directory.is_symlink() or not directory.is_dir() or directory.stat().st_mode & 0o077:
            raise ValueError
    info = (folder / "sha256.json").lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_mode & 0o077
        or row["identity"] != [info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
    ):
        raise ValueError
    result = dict(stamp=name)
    for k in ("coverage_at", "restore_at", "last_started_at", "verified_at"):
        if k in row:
            value = timestamp(row[k])
            if not value or not datetime.fromisoformat(stamp) <= datetime.fromisoformat(value) <= now:
                raise ValueError
            result[k] = value
    for k, allowed in [
        ("coverage", ("same", "changed", "unknown")),
        ("restore", ("started", "copied", "failed", "unknown")),
    ]:
        if k + "_at" in result and row.get(k) in allowed:
            result[k] = row[k]
    if result.get("restore") == "started" and not result.get("last_started_at"):
        raise ValueError
    for k in ("versions", "sources", "restore_seconds", "coverage_seconds"):
        if type(row.get(k)) in (int, float) and 0 <= row[k] < 10**9:
            result[k] = row[k]
    return result
