"""Exercise the real daily counter in an isolated HOME and reconcile every report."""

import argparse
import json
import multiprocessing
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier, Thread
from queue import Queue
from time import perf_counter_ns
from unittest.mock import patch

from quantpact import observations as obs


NOW = datetime(2026, 12, 25, 18, tzinfo=obs.ZONE)


def write(start, out, events):
    times = []
    failures = 0
    start.wait(timeout=90)
    for i in range(events):
        status = "confirmed" if i % 2 == 0 else "failed"
        before = perf_counter_ns()
        ok = obs.record("browser_save", dict(status=status, ms=25), now=NOW)
        times.append((perf_counter_ns() - before) / 1_000_000)
        failures += not ok
    out.put((failures, times))


def run(writers, events, threaded):
    if threaded:
        worker, start, out = Thread, Barrier(writers), Queue()
    else:
        ctx = multiprocessing.get_context("spawn")
        worker, start, out = ctx.Process, ctx.Barrier(writers), ctx.Queue()
    for offset in range(59, 0, -1):
        if not obs.record("home", dict(status="ok"), now=NOW - timedelta(days=offset)):
            raise RuntimeError("could not prepare history")
    jobs = [worker(target=write, args=(start, out, events)) for _ in range(writers)]
    times = []
    failures = 0
    for job in jobs:
        job.start()
    for job in jobs:
        missed, samples = out.get(timeout=120)
        failures += missed
        times.extend(samples)
    for job in jobs:
        job.join(timeout=30)
        if job.is_alive() or (not threaded and job.exitcode != 0):
            raise RuntimeError("writer did not exit cleanly")
    if not threaded:
        out.close()

    times.sort()
    total = writers * events
    confirmed = writers * ((events + 1) // 2)
    report = obs.summary(now=NOW)
    event = report["days"][0]["events"].get("browser_save", {})
    count = event.get("count", 0)
    valid = (
        failures == 0
        and count == total
        and report["state"] == "ok"
        and len(report["days"]) == 60
        and event["results"] == {"confirmed": confirmed, "failed": total - confirmed}
        and event["ms"] == total * 25
        and event["buckets"] == {"25": total}
        and event["confirmed_buckets"] == {"25": confirmed}
        and obs.summary(now=NOW) == report
    )
    print(
        json.dumps(
            dict(
                mode="threads" if threaded else "processes",
                writers=writers,
                sent=total,
                rejected=failures,
                counted=count,
                valid=valid,
                **{f"p{p}_ms": round(times[(p * total - 1) // 100], 3) for p in (50, 95, 99)},
            )
        ),
        flush=True,
    )
    return valid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--writers", nargs="+", type=int, default=[1, 2, 8, 16, 32])
    parser.add_argument("--events", type=int, default=200)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--threads", action="store_true")
    args = parser.parse_args()
    if min(args.writers) < 1 or args.events < 2 or args.rounds < 1:
        parser.error("use at least one writer, two events and one round")
    temp = Path("var").resolve()
    temp.mkdir(exist_ok=True)
    valid = True
    for _ in range(args.rounds):
        for writers in args.writers:
            with tempfile.TemporaryDirectory(dir=temp) as home, patch.dict(os.environ, HOME=home):
                valid &= run(writers, args.events, args.threads)
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
