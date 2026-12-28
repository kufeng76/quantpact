"""Two independent outcomes. No raw exception, input or provider message goes to diagnostics."""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from time import monotonic as clock
from . import observations, market, market_refresh, watchlist
from .common import ZONE
from .local_io import LockBusy, _write_json
from .update_state import progress, STAGES, target


@dataclass(frozen=True)
class UpdateResult:
    outcome: str
    reason: str = ""
    target_day: str | None = None
    actual_day: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    last_success_at: str | None = None
    stage: str = "check"
    slot: str | None = None
    retry_count: int = 0
    http_retry_count: int = 0
    lock_busy_count: int = 0
    warnings: tuple[str, ...] = ()


def exit_code(results):
    return int(any(r.outcome in ("failed", "interrupted") for r in results.values()))


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.astimezone(ZONE).isoformat() if stamp.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def count(n):
    return n if type(n) is int and n >= 0 else 0


def describe(state, *, outcome, reason, actual, now, attempt=None, warnings=()):
    attempt = attempt or {}
    stage = attempt.get("stage", state.get("stage"))
    return UpdateResult(
        outcome,
        reason,
        str(target(now)),
        actual,
        now.isoformat(),
        datetime.now(ZONE).isoformat(),
        timestamp(state.get("last_success_at")),
        stage if stage in STAGES else "check",
        watchlist._slot(now),
        count(state.get("retry_count")),
        count(state.get("http_retry_count")),
        count(attempt.get("busy", 0))
        + count(attempt.get("lock_busy_count", state.get("lock_busy_count"))),
        warnings,
    )


def published_outcome(actual, end, warnings):
    if actual < end:
        return "waiting"
    return "partial" if "recheck_incomplete" in warnings else "ok"


def confirmed_publication(root, trail, now):
    if not trail.get("published_digest"):
        return None
    try:
        current = market.load(root)
        if not current or current["digest"] != trail["published_digest"]:
            return None
        actual = max(current["days"])
        warnings = ["status_pending"]
        if any(row.get("outcome") == "incomplete" for row in current.get("day_audit", {}).values()):
            warnings.append("recheck_incomplete")
        return describe(
            {},
            outcome=published_outcome(actual, str(target(now)), warnings),
            reason="status_pending",
            actual=actual,
            now=now,
            attempt=trail,
            warnings=tuple(warnings),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def manual_market(root):
    trail = {}
    token = progress.set(trail)
    now = datetime.now(ZONE)
    start=clock()
    status="failed"
    try:
        result=market.update(root)
        if result and result.get("phase")=="published":
            status="ok" if result.get("latest")==str(target(now)) else "waiting"
        return result
    except (OSError, ValueError):
        row = confirmed_publication(root, trail, now)
        if row:
            status="partial"
            return dict(
                asdict(row), message="数据已生效，状态待修复。请核对实际日期，无需重新采集。"
            )
        raise
    finally:
        progress.reset(token)
        observations.record("manual_market",dict(status=status,ms=round((clock()-start)*1000),stage=trail.get("stage","check"),
          target_day=str(target(now)),actual_day=trail.get("published")),now=now)


def _one(name, root, now, manual, client, realtime):
    trail = {}
    token = progress.set(trail)
    state = {}
    actual = None
    warnings = ()
    try:
        if name == "market":
            if manual:
                return describe({}, outcome="skipped", reason="not_selected", actual=None, now=now)
            returned = market.update(root, scheduled=True, now=None if realtime else now)
            state = returned or market_refresh.read_status(root)
            current = market.load(root)
            actual = max(current["days"]) if current else None
            if current and any(
                row.get("outcome") == "incomplete" for row in current.get("day_audit", {}).values()
            ):
                warnings = ("recheck_incomplete",)
            failed = state.get("phase") == "failed"
            interrupted = state.get("phase") == "interrupted"
            skip = returned is None
        else:
            state = watchlist.update(root, scheduled=not manual, now=now, client=client)
            if state.get("record"):
                actual = max(state["record"]["days"])
            if state.get("missing_days"):
                warnings = ("history_gap",)
            failed = state.get("status") == "failed"
            interrupted = state.get("status") == "interrupted"
            skip = bool(trail.get("skip"))
        if actual:
            actual = date.fromisoformat(actual).isoformat()
        if trail.get("busy"):
            outcome, reason = "busy", "owner_active"
        elif interrupted:
            outcome, reason = "interrupted", "previous_interrupted"
        elif skip:
            outcome = "skipped"
            reason = trail.get("skip") or ("disabled" if not state.get("automatic") else "not_due")
        elif failed:
            outcome = "failed"
            reason = "history_gap" if "history_gap" in warnings and state.get("stage") == "validation" else "update_failed"
        elif "history_gap" in warnings:
            outcome, reason = "failed", "history_gap"
        elif not actual or actual < str(target(now)):
            outcome, reason = "waiting", "awaiting_data"
        elif warnings:
            outcome, reason = "partial", "recheck_incomplete"
        else:
            outcome, reason = "ok", "current"
        return describe(
            state,
            outcome=outcome,
            reason=reason,
            actual=actual,
            now=now,
            attempt=trail,
            warnings=warnings,
        )
    except Exception as exc:
        if name == "market" and (confirmed := confirmed_publication(root, trail, now)):
            return confirmed
        busy = isinstance(exc, LockBusy) and not trail.get("attempted")
        if busy:
            trail.update(stage="lock", busy=1)
        return describe(
            {},
            outcome="busy" if busy else "failed",
            reason="owner_active" if busy else "check_failed",
            actual=None,
            now=now,
            attempt=trail,
        )
    finally:
        progress.reset(token)


def run_updates(
    *, now=None, planned=None, manual_watch=False, market_root=market.ROOT, watch_root=watchlist.ROOT, client=None
):
    results = {}
    timings = []
    for name, root in [("market",market_root),("watchlist",watch_root)]:
        started=(now or datetime.now(ZONE)).astimezone(ZONE)
        begin=clock()
        results[name]=_one(name,root,started,manual_watch,client,now is None)
        timings.append((started,begin,clock()))
    # Do not add diagnostic I/O to the second route's queue time.
    (first,a,b),(second,c,d)=timings
    delay=max(0,round((first-planned).total_seconds()*1000)) if planned else None
    if not manual_watch:
        observations.track("market",results["market"],first,b-a,delay=delay)
    observations.track("manual_watch" if manual_watch else "watchlist",results["watchlist"],second,d-c,
        queue=None if manual_watch else round((b-a)*1000),
        gap=None if manual_watch else round((c-b)*1000))
    return results


def report(results):
    payload = dict(schema=1, run_id=uuid4().hex, **{k: asdict(v) for k, v in results.items()})
    try:
        directory = Path.home() / ".local/state/quantpact/updates"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise ValueError
        _write_json(directory / (payload["run_id"] + ".json"), payload)
        files = sorted(
            directory.glob("[0-9a-f]" * 32 + ".json"), key=lambda p: p.lstat().st_mtime_ns
        )
        for path in files[:-30]:
            path.unlink(missing_ok=True)
    except (OSError, ValueError):
        payload["warning"] = "diagnostics_unavailable"
    return payload
