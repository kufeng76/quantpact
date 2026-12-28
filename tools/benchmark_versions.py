"""Offline version-scale matrix. Reset only records created inside a disposable HOME."""

import argparse
import json
import os
import re
import runpy
import tempfile
import math
import statistics
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from contextlib import contextmanager
from fastapi.testclient import TestClient
from quantpact import checkpoints as cp, drafts, market, quotes, research
from quantpact.common import ZONE

BUDGET = {
    "save": 100,
    "due": 200,
    "create": 500,
    "list": 300,
    "early": 300,
    "middle": 300,
    "late": 300,
    "restore": 500,
}


def trigger(small, large, budget):
    if (
        len(small) != 3
        or len(large) != 3
        or not all(math.isfinite(x) and x > 0 for x in small + large)
    ):
        raise ValueError
    return (
        sum(b > budget or (b >= 2 * a and b - a >= 50) for a, b in zip(small, large))
        >= 2
    )


def assert_ids(expected, actual):
    if sorted(expected) != sorted(actual):
        raise ValueError("missing version")


def seed(root, batch, req, n, now):
    # Only during fixture creation: keys are already unique by version.
    ids = []
    with patch.object(cp, "_records", return_value=()):
        for i in range(n):
            record = drafts.save(
                root,
                dict(req, version=i),
                drafts.edits(dict(req, notes=f"合成记录{i // 2}")),
            )
            ids.append(
                cp.capture(
                    root,
                    batch,
                    record,
                    reason="manual",
                    now=now - timedelta(seconds=(n - i - 1) // 2),
                )
            )
    return ids


def fixture(root, n, directories):
    build = runpy.run_path("tools/benchmark_research.py")["build_batch"]
    batch = build(root)
    q = dict(
        day=max(batch["days"]),
        topic="board",
        format="issue15",
        digest=batch["digest"],
        version=0,
    )
    now = datetime.now(ZONE)
    ids = seed(root, batch, q, n, now)
    q.update(version=n, notes="工作稿")
    record = drafts.save(root, q, drafts.edits(q))
    q.update(version=record["version"])
    for i in range(directories - 1):
        # Additional auto points do not need non-current source files.
        d = (now.date() - timedelta(days=200 + i)).isoformat()
        end = now.date() - timedelta(days=200 + i)
        prior = {
            **batch,
            "fetched": d,
            "days": {
                str(end - timedelta(days=j)): dict(list(rows.items())[:5])
                for j, rows in enumerate(batch["days"].values())
            },
        }
        prior.pop("digest")
        prior["reference"] = list(prior["days"][d])
        prior["digest"] = cp.checksum(prior)
        other = dict(record, day=d, digest=prior["digest"])
        cp.capture(root, prior, other, reason="auto", now=now)
    return batch, q, ids, now


def run_cell(root, n, dirs):
    batch, q, ids, now = fixture(root, n, dirs)
    slot = cp._slot(q)
    folder = root / "checkpoints" / slot
    path = drafts.working_copy(root, q)
    before = path.read_bytes()
    sources = list((root / "checkpoint-sources").glob("*.json"))
    info = dict(
        point_bytes=sum(p.stat().st_size for p in folder.iterdir()),
        sources=len(sources),
        source_bytes=sum(p.stat().st_size for p in sources),
        position=[p.name for p in (root / "checkpoints").glob("[a-f0-9]" * 64)].index(
            slot
        )
        + 1,
    )
    start = perf_counter()
    lock = research.refresh_lock
    holds = []

    @contextmanager
    def timed(*a, **kw):
        with lock(*a, **kw):
            t = perf_counter()
            yield
            holds.append((perf_counter() - t) * 1000)

    with TestClient(
        quotes.create_app(None, watch_root=root / "w", market_root=root),
        base_url="http://127.0.0.1",
    ) as c:
        c.headers["X-QuantPact"] = re.search(
            'name="market-token" content="([^"]+)"', c.get("/").text
        )[1]
        info["startup_ms"] = (perf_counter() - start) * 1000
        for op in BUDGET:
            url = "/api/market/" + (
                "save"
                if op in ("save", "due")
                else "checkpoints/"
                + ("compare" if op in ("early", "middle", "late") else op)
            )
            key = ids[{"middle": n // 2, "late": -1}.get(op, 0)]
            payload = dict(q, checkpoint_id=key, notes="新内容")
            rows = []
            with (
                patch.object(research, "refresh_lock", timed),
                patch.object(research, "datetime") as clock,
            ):
                clock.now.return_value = now + timedelta(
                    seconds=300 if op == "due" else 1
                )
                for i in range(55):
                    holds.clear()
                    start = perf_counter()
                    r = c.post(url, json=payload)
                    ms = (perf_counter() - start) * 1000
                    obj = r.raise_for_status().json()
                    if len(holds) != 1:
                        raise ValueError
                    if op == "list":
                        assert_ids(ids, [v["checkpoint_id"] for v in obj["versions"]])
                    elif op in ("save", "due"):
                        assert obj["protection"] == (
                            "created" if op == "due" else "unchanged"
                        )
                    elif op == "restore":
                        assert obj["requires_review"] and obj["version"] == n + 2
                        assert (
                            drafts.read(path)["edits"]
                            == cp.read_checkpoint(root, key)["edits"]
                        )
                    elif op == "create":
                        assert obj["protected"]
                    else:
                        assert obj["edits"] == cp.read_checkpoint(root, key)["edits"]
                    rows.append([ms, holds[0]])
                    if op in ("create", "restore", "save", "due"):
                        extra = set(p.stem for p in folder.glob("*.json")) - set(ids)
                        assert len(extra) == int(op != "save")
                        for point in extra:
                            item = cp.read_checkpoint(root, point)
                            assert (
                                item["reason"]
                                == {
                                    "create": "manual",
                                    "restore": "restore",
                                    "due": "auto",
                                }[op]
                            )
                            (folder / (point + ".json")).unlink()
                        path.write_bytes(before)
            info[op] = dict(
                samples=rows,
                p50=statistics.median(x[0] for x in rows[5:]),
                p95=sorted(x[0] for x in rows[5:])[47],
                hold95=sorted(x[1] for x in rows[5:])[47],
            )
    return info


def trial(params):
    output, iteration = params
    from benchmark_r19 import metadata

    data = {"meta": metadata(market)}
    for size in (20, 100, 500):
        for dirs in (1, 100):
            with tempfile.TemporaryDirectory() as home:
                os.environ["HOME"] = home
                root = Path(home) / "market"
                root.mkdir(mode=0o700)
                data[f"{size}-{dirs}"] = run_cell(root, size, dirs)
                (output / f"{iteration}.json").write_text(json.dumps(data))
                print(iteration, size, dirs, flush=True)


def distinct_trials(rows):
    if len({json.dumps(steps) for steps in rows}) != 3:
        raise ValueError("duplicate trial")


def decision(output):
    runs = [json.loads((output / f"{i}.json").read_bytes()) for i in range(3)]
    report = {}
    for dirs in (1, 100):
        for op, budget in BUDGET.items():
            values = {}
            for n in (20, 100, 500):
                distinct_trials([row[f"{n}-{dirs}"][op]["samples"] for row in runs])
                times = []
                for row in runs:
                    samples = row[f"{n}-{dirs}"][op]["samples"]
                    if len(samples) != 55 or not all(
                        0 < h <= x and math.isfinite(x) for x, h in samples
                    ):
                        raise ValueError
                    times.append(sorted(x for x, h in samples[5:])[47])
                values[n] = times
            report[f"{op}-{dirs}"] = dict(
                p95=values,
                trigger=trigger(values[20], values[500], budget),
                passed=all(statistics.median(v) <= budget for v in values.values()),
            )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(3) as pool:
        list(pool.map(trial, [(args.output, i) for i in range(3)]))
    (args.output / "decision.json").write_text(json.dumps(decision(args.output)))
