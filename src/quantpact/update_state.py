"""Progress of one execution. Local to the calling thread/task, never a shared market cache."""

from contextvars import ContextVar
from datetime import datetime, timedelta
from .common import ZONE

STAGES = (
    "check",
    "directory",
    "daily",
    "recheck",
    "validation",
    "freeze",
    "publish",
    "status",
    "lock",
)
progress = ContextVar("update_progress", default=None)


def note(**fields):
    active = progress.get()
    if active is not None:
        active.update(fields)


def target(now):
    end = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    while end.weekday() > 4:
        end -= timedelta(days=1)
    return end


def begin(state, now, end):
    retry = state.get("retry_count", 0) + 1 if state.get("target_day") == str(end) else 0
    state.update(
        target_day=str(end),
        retry_count=retry,
        finished_at=None,
        stage="check",
        http_retry_count=0,
        lock_busy_count=0,
        attempted=now.isoformat(),
    )
    note(stage="check", attempted=True)


def finish(state, *, success=False, stage="status"):
    stamp = datetime.now(ZONE).isoformat()
    state.update(finished_at=stamp, stage=stage)
    if success:
        state["last_success_at"] = stamp
