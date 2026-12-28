"""Offline export lock probe and R19 evidence check. Run separately from total timings."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import tempfile
import time
from unittest.mock import patch

GROUPS = ("plain", "frozen", "revision")
META = ("source", "commit", "python", "machine", "lock", "path")


def require(ok):
    if not ok:
        raise ValueError("incomplete or mismatched R19 evidence")


def positive(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def summary(seq):
    require(seq and all(positive(x) for x in seq))
    return dict(
        p50=statistics.median(seq),
        p95=sorted(seq)[math.ceil(0.95 * len(seq)) - 1],
        maximum=max(seq),
        n=len(seq),
    )


def times(row, count):
    require(len(row["ms"]) == count)
    values = summary(row["ms"])
    require(all(row[k] == values[k] for k in ("p50", "p95")))
    return values


def locks(row, reference):
    require(row["mode"] == "locks" and all(row[k] == reference[k] for k in (*META, "digest")))
    rows = row["samples"]
    require(len(rows) == 30)
    for i, s in enumerate(rows):
        require(s["index"] == i and s["archive"] is True and s["status"] == 200)
    return {k: summary([s[k] for s in rows]) for k in ("wait", "hold")}


def metadata(market):
    src = Path(market.__file__).resolve().parent
    require(src == (Path("src") / "quantpact").resolve())
    digest = hashlib.sha256()
    for f in sorted(src.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            digest.update(str(f.relative_to(src)).encode())
            digest.update(f.read_bytes())

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    require(not git("status", "--porcelain", "--", "src", "uv.lock", "pyproject.toml"))
    return dict(
        source=digest.hexdigest(),
        path=str(src / "market.py"),
        commit=git("rev-parse", "HEAD"),
        python=platform.python_version(),
        machine=platform.platform(),
        lock=hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        probe=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )


def probe(root, group):
    from benchmark_research import build_batch, freeze
    from quantpact import market, quotes, research
    from fastapi.testclient import TestClient

    root.mkdir(mode=0o700)
    data = build_batch(root)
    if group == "revision":
        part = data["days"][sorted(data["days"])[-3]]
        part[next(iter(part))][0] = "103"
        data = market.publish(root, data)
    elif group == "frozen":
        freeze(root, data)
    app = quotes.create_app(None, watch_root=root / "watch", market_root=root)
    real = research.refresh_lock
    records = []

    @contextmanager
    def timed(path):
        require(path == root)
        start = time.monotonic_ns()
        with real(path):
            took = time.monotonic_ns()
            yield
        records.append(dict(wait=(took - start) / 1e6, hold=(time.monotonic_ns() - took) / 1e6))

    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.headers["X-QuantPact"] = re.search(
            'name="market-token" content="([^"]+)"', client.get("/").text
        )[1]
        body = dict(
            digest=data["digest"],
            day=max(data["days"]),
            topic="board",
            issue15=True,
            version=0,
            notes="观察记录甲",
        )

        def post(action):
            return client.post("/api/market/" + action, json=body).raise_for_status()

        body["version"] = post("save").json()["version"]
        preview = post("preview").json()
        require(not preview["pending"])
        body.update(review=preview["review"], checks=[True] * 3)
        for i in range(-5, 30):
            records.clear()
            with patch.object(research, "refresh_lock", timed):
                r = post("export")
            name = r.headers["content-disposition"].split('"')[1]
            require(
                len(records) == 1
                and r.content == preview["text"].encode() == (root / "editions" / name).read_bytes()
            )
            if i >= 0:
                yield dict(index=i, status=r.status_code, archive=True, **records[0])


def measure(dest):
    os.environ["QUANTPACT_OFFLINE"] = "1"
    os.environ.pop("QUANTPACT_LLM_CONFIG", None)
    with tempfile.TemporaryDirectory() as home:
        os.environ["HOME"] = home
        from quantpact import market

        info = metadata(market)
        dest.mkdir(mode=0o700)
        for g in GROUPS:
            root = Path(home) / g
            rows = list(probe(root, g))
            row = dict(
                info, mode="locks", group=g, digest=market.load(root)["digest"], samples=rows
            )
            require(info == metadata(market))
            (dest / (g + ".json")).write_text(json.dumps(row))
            print(g, locks(row, row), flush=True)


def read(path):
    return json.loads(path.read_bytes())


def same_build(info, expected):
    require(all(info[k] == expected[k] for k in META))


def concurrency(folder, failures, candidate):
    identity = None
    result = {}
    counts = dict(
        edit=100,
        save=50,
        race=20,
        export=20,
        invalidate=50,
        registered=5,
        daily=5,
        before=5,
        after=5,
    )
    require(len(list(folder.glob("*.json"))) == sum(counts.values()))
    samples = {name: [] for name in ("edit", "save", "directory", "daily", "retry")}
    for name, n in counts.items():
        for i in range(n):
            row = read(folder / f"{name}-{i}.json")
            same_build(row["build"], candidate)
            require(
                row["build"]["probe"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            )
            require(re.fullmatch("[0-9a-f]{32}", row["run_id"]))
            if identity is None:
                identity = row["run_id"]
            require(row["run_id"] == identity)
            require(row["index"] == i and row["name"] == name)
            if name in ("edit", "save"):
                events = [row[k] for k in ("entered", "start", "end", "verified", "go")]
                require(
                    all(positive(t) for t in events)
                    and all(a < b for a, b in zip(events, events[1:]))
                )
                require(row["status"] == 200)
                ms = (row["end"] - row["start"]) / 1e6
                samples[name].append(ms)
                if name == "edit":
                    spot = "directory" if i < 20 else "daily" if i < 80 else "retry"
                    require(
                        row["spot"] == spot
                        and row["scheduled"] is (i % 2 == 0)
                        and row["failed"] is (i % 4 >= 2)
                        and row["stale"] == "superseded"
                    )
                    samples[spot].append(ms)
                else:
                    require(
                        row["old"] == 409
                        and row["topic"] == ("board", "breadth", "volume", "history")[i % 4]
                    )
            elif name == "invalidate":
                require(
                    row["status"] == 409
                    and row["kind"] == ("publish", "pin", "restore", "evidence", "tamper")[i % 5]
                )
            else:
                require(row["ok"] is True)
    for k, v in samples.items():
        result[k] = summary(v)
        if result[k]["p95"] > 300:
            failures.append(k)
    return result


def verify(folder):
    failures = []
    a, b = [read(folder / ("replay-" + tag) / "metrics.json") for tag in ("r18", "r19")]
    report = dict(concurrency=concurrency(folder / "concurrency", failures, b), groups={})
    require(a["commit"].startswith("b01e890e0284") and a["source"] != b["source"])
    require(a["python"] == "3.13.12" and a["runs"] == 100 and a["warmup"] == 5)
    require(all(a[k] == b[k] for k in ("machine", "lock", "python", "warmup", "runs")))
    first, second = [read(folder / ("replay-" + tag) / "cases.json") for tag in ("r18", "r19")]
    require(len(first) == 80 and first == second)
    for g in GROUPS:
        require(a[g]["digest"] == b[g]["digest"])
        pair = report["groups"][g] = {}
        for tag, run in (("r18", a), ("r19", b)):
            row = read(folder / ("locks-" + tag) / (g + ".json"))
            require(
                row["group"] == g
                and row["probe"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
            )
            x = pair[tag] = locks(row, dict(run, digest=run[g]["digest"]))
            for op in ("home", "preview", "export", "save"):
                x[op] = times(run[g][op], 100 if op == "save" else 20)
        for op in ("home", "preview", "export", "save", "hold"):
            old, new = pair["r18"][op], pair["r19"][op]
            limits = (old["p50"] * 1.05, old["p95"] * 1.10)
            if op == "save":
                limits = (65, min(100, limits[1]))
            if op == "hold":
                limits = (math.inf, min(200, old["p95"] * 0.5))
            if op == "home" and g != "revision":
                limits = (limits[0], min(750, limits[1]))
            if new["p50"] > limits[0] or new["p95"] > limits[1]:
                failures.append([g, op])
    return dict(report, decision="fail" if failures else "pass", failures=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("measure").add_argument("--output", type=Path, required=True)
    sub.add_parser("verify").add_argument("--runs", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "measure":
        measure(args.output)
    else:
        try:
            result = verify(args.runs)
        except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError) as error:
            print(json.dumps(dict(decision="invalid", reason=str(error))))
            raise SystemExit(2)
        print(json.dumps(result, indent=2))
        raise SystemExit(int(result["decision"] != "pass"))
