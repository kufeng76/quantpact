"""Bounded, local daily counts. Never serialize a request, exception or instrument name."""

import fcntl
import json
import os
import stat
import struct
import sys
import time
from contextlib import ExitStack, contextmanager, suppress
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from threading import Lock

from .common import ZONE
from .local_io import atomic_output
from .update_state import STAGES

KINDS = set(
    "market watchlist manual_market manual_watch history audit home boards preset text invalid save export point browser_save browser_first browser_export preview browser_preview".split()
)
RESULTS = set(
    "ok failed partial skipped waiting busy interrupted invalid conflict expired unconfirmed confirmed canceled retry protected unprotected created unchanged superseded first ongoing restored expired_gap changed refetch unknown closed".split()
)
LIMITS = (
    5,
    10,
    25,
    50,
    65,
    75,
    100,
    150,
    200,
    300,
    500,
    650,
    700,
    800,
    1000,
    2000,
    5000,
    10000,
    30000,
    60000,
    120000,
    300000,
    86400000,
)
NUM = set("ms delay_ms queue_ms gap_ms retries locks".split())
DATES = {"actual_day", "target_day"}
SETS = {"eligible", "verified", "incomplete"}
BUCKETS = frozenset(map(str, LIMITS))
COUNTERS = {
    "results": RESULTS,
    "buckets": BUCKETS,
    "confirmed_buckets": BUCKETS,
    "stages": STAGES,
    "slots": ("1630", "1730", "1930"),
}
MAX_BYTES = 80 * 1024
LOCK_TIMEOUT = 0.25
# Only the first upgrade may have to consolidate 3,840 previously published files.
UPGRADE_TIMEOUT = 3.0
F_OFD_SETLKWTIMEOUT = 93  # Darwin sys/fcntl.h
SUFFIXES = frozenset(f".{i:02}" for i in range(1, 64))
OLD_LOCKS = {".publish", *(".lock" + suffix for suffix in SUFFIXES)}
ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    OverflowError,
    RecursionError,
)


@lru_cache(maxsize=1)
def _process_lock(pid):
    # A child process must not inherit a lock held by a vanished parent thread.
    return Lock()


def _acquire(lock, deadline, browser):
    if sys.platform == "darwin":
        # Darwin's F_OFD_SETLKWTIMEOUT uses struct flocktimeout (sys/fcntl.h).
        # Like flock, ownership ends on close. Kernel waiters do not poll the disk.
        # Separate admission for browser reports keeps bursts from queuing
        # ahead of interactive operations. Byte zero protects every replacement.
        group = (9 if browser else 1) + os.getpid() % 8
        for offset in (group, 0):
            ns = max(1, int((deadline - time.monotonic()) * 1e9))
            request = struct.pack("qqihhqq", offset, 1, 0, fcntl.F_WRLCK, os.SEEK_SET, *divmod(ns, 10**9))
            fcntl.fcntl(lock, F_OFD_SETLKWTIMEOUT, request)
        return
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.0005)


@contextmanager
def _locked_file(path, deadline, *, create=False, browser=False):
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags | (os.O_CREAT if create else 0), 0o600), "r+b") as lock:
        info = os.fstat(lock.fileno())
        _ensure(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_uid == os.getuid() and not info.st_mode & 0o077)
        _acquire(lock, deadline, browser)
        yield lock


@contextmanager
def _writer(root, day=None, *, browser=False):
    upgrading = os.path.lexists(root / ".publish")
    timeout = UPGRADE_TIMEOUT if upgrading else LOCK_TIMEOUT
    deadline = time.monotonic() + timeout
    mutex = _process_lock(os.getpid())
    if not mutex.acquire(timeout=timeout):
        raise BlockingIOError
    try:
        with _locked_file(root / ".lock", deadline, create=True, browser=browser) as lock:
            if day and not upgrading and lock.read(11) == str(day).encode():
                yield
                return
            names = os.listdir(root)
            if _needs_upgrade(names):
                lock.truncate(0)
                _upgrade(root, names, deadline)
                names = os.listdir(root)
            if day:
                _maintain(root, day, names)
            yield
            if day:
                with suppress(OSError):
                    os.pwrite(lock.fileno(), str(day).encode(), 0)
    finally:
        mutex.release()


def directory():
    return Path.home() / ".local/state/quantpact/observations"


def enabled():
    return not os.path.lexists(Path.home() / ".config/quantpact/observations.off")


def _ensure(ok):
    if not ok:
        raise ValueError("invalid observation")


def _safe(root, create):
    for folder in (root.parent, root):
        if create:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        _ensure(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o077
        )


def _day(value):
    _ensure(type(value) is str and str(date.fromisoformat(value)) == value)
    return value


def _num(n):
    _ensure(type(n) is int and 0 <= n <= 10**14)


def _validate(event):
    _ensure(type(event) is dict)
    for k, v in event.items():
        if k in NUM or k == "count":
            _num(v)
        elif k in DATES:
            _day(v)
        elif k in SETS or k == "published_days":
            _ensure(isinstance(v, list) and len(v) <= 128)
            for d in v:
                _day(d)
        elif k in ("first", "last"):
            _ensure(datetime.fromisoformat(v).isoformat() == v)
        elif k in COUNTERS:
            allowed = COUNTERS[k]
            for label, count in v.items():
                _ensure(label in allowed)
                _num(count)
        else:
            raise ValueError


def _read(path):
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        info = os.fstat(stream.fileno())
        _ensure(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o077
            and info.st_size <= MAX_BYTES
        )
        row = json.loads(stream.read())
    _ensure(set(row) == {"day", "events"} and _day(row["day"]) == path.name[:10])
    for key, ev in row["events"].items():
        _ensure(key in KINDS)
        _validate(ev)
        _ensure(
            ev["count"] == sum(ev["results"].values()) and ev["first"] <= ev["last"]
        )
    return row


def _replace(stream, row):
    payload = json.dumps(row, separators=(",", ":")).encode()
    _ensure(len(payload) <= MAX_BYTES)
    stream.write(payload)


def _combine_day(paths):
    row = _read(paths[0])
    for path in paths[1:]:
        for kind, part in _read(path)["events"].items():
            if kind in row["events"]:
                _combine(row["events"][kind], part)
            else:
                row["events"][kind] = part
    return row


def _needs_upgrade(names):
    return bool(OLD_LOCKS.intersection(names)) or any(
        name.endswith(".fold") or (len(name) == 18 and name.endswith(".json")) for name in names
    )


def _upgrade(root, names, deadline):
    with ExitStack() as locks:
        old = sorted(OLD_LOCKS.intersection(names))
        for name in old:
            locks.enter_context(_locked_file(root / name, deadline))
        _compact(root, os.listdir(root))
        for name in old:
            (root / name).unlink()


def _compact(root, names):
    """Fold the previous release's numbered files once under the legacy writer lock."""
    groups = {}
    for name in sorted(names):
        if len(name) == 18 and name[4:5] == "-" and name.endswith(".json"):
            _ensure(name[10:13] in SUFFIXES)
            groups.setdefault(_day(name[:10]), []).append(root / name)
        elif len(name) == 15 and name.endswith(".fold"):
            groups.setdefault(_day(name[:10]), [])
    for day, parts in groups.items():
        primary = root / f"{day}.json"
        pending = root / f"{day}.fold"
        # A published fold contains the complete day. On restart only finish
        # retiring its inputs, never add them to the total a second time.
        sources = parts + ([primary] if os.path.lexists(primary) else [])
        if os.path.lexists(pending):
            _read(pending)
            # A rollback may have changed an input after the interruption.
            stamp = pending.stat().st_mtime_ns
            for path in sources:
                _read(path)
                _ensure(path.stat().st_mtime_ns <= stamp)
        else:
            with atomic_output(pending, prefix=".day-") as stream:
                _replace(stream, _combine_day(sources))
        for path in parts:
            path.unlink()
        pending.replace(primary)


def _maintain(root, day, names):
    stamp = str(day)
    cutoff = str(day - timedelta(days=60))
    for name in names:
        if name.endswith(".json") and name[4:5] == "-":
            _ensure(name[:10] <= stamp)
            if name[:10] <= cutoff:
                _read(root / name)
                (root / name).unlink()


def _merge(ev, fields, now):
    def bump(k, v):
        group = ev.setdefault(k, {})
        group[v] = group.get(v, 0) + 1

    _ensure(fields.keys() <= NUM | SETS | DATES | {"slot", "stage", "status"})
    bump("results", fields["status"])
    ev["count"] = ev.get("count", 0) + 1
    stamp = now.isoformat()
    ev["first"] = min(ev.get("first", stamp), stamp)
    ev["last"] = max(ev.get("last", stamp), stamp)
    for k, v in fields.items():
        if v is None:
            continue
        if k in NUM:
            _num(v)
            ev[k] = ev.get(k, 0) + v
            if k == "ms":
                bucket = str(next((n for n in LIMITS if n >= v), LIMITS[-1]))
                bump("buckets", bucket)
                if fields["status"] == "confirmed":
                    bump("confirmed_buckets", bucket)
        elif k in SETS:
            ev[k] = sorted(set(ev.get(k, [])).union(v))
        elif k in DATES:
            ev[k] = v
        elif k in {"stage", "slot"}:
            bump(k + "s", v)
    _validate(ev)


def record(kind: str, fields: dict, *, now: datetime) -> bool:
    return _record(((kind, fields),), now)


def interaction(kind, status, ms, protection):
    updates = [(kind, dict(status=status, ms=ms))]
    if protection in ("created", "unchanged", "failed"):
        updates.append(("point", dict(status=protection)))
    return _record(updates, datetime.now(ZONE))


def _record(updates, now):
    root = directory()
    try:
        if not enabled():
            return False
        _ensure(all(kind in KINDS for kind, _ in updates))
        now = now.astimezone(ZONE)
        day = now.date()
        _safe(root, True)
        path = root / f"{day}.json"
        # Create the temporary file before queueing, then hold the writer lock
        # through the atomic rename (contexts leave in reverse order).
        with ExitStack() as locks, atomic_output(path, prefix=".day-") as stream:
            locks.enter_context(_writer(root, day, browser=updates[0][0].startswith("browser_")))
            try:
                row = _read(path)
            except FileNotFoundError:
                row = dict(day=str(day), events={})
            for kind, fields in updates:
                event = row["events"].setdefault(kind, {})
                _merge(event, fields, now)
                if (
                    kind in ("market", "manual_market")
                    and fields.get("actual_day")
                    and fields["status"] in ("ok", "partial", "waiting")
                ):
                    event["published_days"] = sorted(
                        set(event.get("published_days", [])) | {fields["actual_day"]}
                    )
            _replace(stream, row)
        return True
    except ERRORS:
        try:
            _safe(root, False)
            (root / ".incomplete").mkdir(mode=0o700, exist_ok=True)
        except ERRORS:
            pass
        return False


def emit(kind, status, **fields):
    return record(kind, dict(status=status, **fields), now=datetime.now(ZONE))


def _combine(event, part):
    """Fold disjoint counters without recounting an observation or modifying disk."""
    newer = part["last"] >= event["last"]
    for key, value in part.items():
        if key in NUM or key == "count":
            event[key] = event.get(key, 0) + value
        elif key == "first":
            event[key] = min(event[key], value)
        elif key == "last":
            event[key] = max(event[key], value)
        elif key in DATES:
            if newer or key not in event:
                event[key] = value
        elif key in SETS or key == "published_days":
            event[key] = sorted(set(event.get(key, ())).union(value))
        else:
            totals = event.setdefault(key, {})
            for label, count in value.items():
                totals[label] = totals.get(label, 0) + count
    _validate(event)


def _daily_rows(root, today):
    names = os.listdir(root)
    if _needs_upgrade(names):
        with _writer(root):
            names = os.listdir(root)
    for name in sorted(names, reverse=True):
        if len(name) == 15 and name[4] == name[7] == "-" and name.endswith(".json"):
            day = date.fromisoformat(_day(name[:10]))
            if (today - day).days < 60:
                yield day, _read(root / name)


def summary(*, now: datetime) -> dict:
    days = []
    try:
        if not enabled():
            return dict(state="disabled", days=[])
        root = directory()
        if not os.path.lexists(root):
            return dict(state="empty", days=[])
        _safe(root, False)
        day = now.astimezone(ZONE).date()
        incomplete = os.path.lexists(root / ".incomplete")
        for d, row in _daily_rows(root, day):
            if d > day:
                incomplete = True
            else:
                days.append(row)
        coverage = {k: set() for k in SETS}
        observed = set()
        anchor = None
        pending = False
        refetches = 0
        for row in reversed(days):
            events = row["events"]
            for route in ("market", "manual_market"):
                ev = events.get(route, {})
                if ev.get("actual_day") and anchor is None:
                    anchor = ev["actual_day"]
                observed.update(ev.get("published_days", []))
            for k in SETS:
                coverage[k].update(events.get("audit", {}).get(k, []))
            for _, kind in sorted(
                (event["last"], key) for key, event in events.items() if "last" in event
            ):
                bucket = events[kind]
                if kind == "history" and bucket["results"].get("superseded"):
                    pending = True
                elif (
                    pending
                    and kind in ("watchlist", "manual_watch")
                    and "buckets" in bucket
                ):
                    refetches += 1
                    pending = False
        return dict(
            coverage={k: len(v) for k, v in coverage.items()},
            possible_refetch_days=refetches,
            new_days=sum(day > anchor for day in observed) if anchor else 0,
            state="incomplete" if incomplete else "ok" if days else "empty",
            days=days,
        )
    except ERRORS:
        return dict(state="incomplete", days=days)


def track(kind, result, now, duration, *, delay=None, queue=None, gap=None):
    slot = result.slot.rsplit("-", 1)[-1] if result.slot else None
    attempted = result.outcome not in {"skipped", "busy"}
    record(
        kind,
        dict(
            status=result.outcome,
            stage=result.stage,
            slot=slot,
            ms=round(duration * 1000) if attempted else None,
            delay_ms=delay,
            queue_ms=queue if attempted else None,
            gap_ms=gap if attempted else None,
            target_day=result.target_day,
            actual_day=result.actual_day,
            retries=result.http_retry_count if attempted else 0,
            locks=result.lock_busy_count,
        ),
        now=now,
    )


def history(prior, record, current):
    if current.get("missing_days"):
        return "ongoing" if prior else "first"
    if not prior or current["status"] not in ("ok", "waiting"):
        return None
    if all(d in record["days"] for d in prior):
        return "restored"
    if all(d < record["start"] for d in prior):
        return "expired_gap"
    return "unknown"


def audit(data, recheck):
    if not recheck:
        return {"status": "closed"}
    days = {d: v for d, v in data["day_audit"].items() if v["source"] != "daily"}
    return dict(
        status="ok" if days else "unknown",
        eligible=list(days),
        verified=[d for d, v in days.items() if v["source"] == "rechecked"],
        incomplete=[d for d, v in days.items() if v["outcome"] == "incomplete"],
    )
