"""Offline R16 comparison. Run from the project root, without a live workspace."""

import argparse
import asyncio
from datetime import date, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import httpx
from quantpact import drafts, followup, market, model_settings, quotes


def build_batch(root: Path) -> dict:
    groups = [("600", "SH"), ("601", "SH"), ("688", "SH"), ("000", "SZ"), ("300", "SZ")]
    codes = [f"{prefix}{i:03d}.{ex}" for prefix, ex in groups for i in range(1000)]
    days = {}
    d = date(2026, 12, 22)
    while len(days) < 24:
        if d.weekday() < 5:
            k = len(days)
            days[str(d)] = {
                c: [
                    str(98 + (i * 7 + k * (i % 7 + 1)) % 5),
                    "100",
                    str(10000 + (i * 17 + k * 31) % 2000),
                ]
                for i, c in enumerate(codes)
            }
        d -= timedelta(days=1)
    return market.publish(
        root,
        dict(
            days=days,
            reference=codes,
            empty=[],
            indices={},
            sectors={},
            industries={},
            limits=None,
            source="tushare.daily",
            fetched="2026-12-22T16:31:00+08:00",
        ),
    )


def freeze(root, batch):
    day = sorted(batch["days"])[-2]
    for q, group in [
        ("continuation", None),
        ("turnover_tail_v1", None),
        ("history_fixed_v1", "mid"),
    ]:
        followup.pin_question(root, batch, day, q, group)
    followup.preserve_results(root, batch)
    if len(list((root / "followups").glob("*.result"))) != 3:
        raise ValueError("missing frozen result")


def check_save(status, version, expected, stored):
    if status != 200 or version != expected or stored != expected:
        raise ValueError("invalid save response or stored version")


def summarize(samples, count):
    if len(samples) != count or not count:
        raise ValueError("incomplete run")
    return dict(
        p50=statistics.median(samples), p95=sorted(samples)[math.ceil(count * 0.95) - 1], ms=samples
    )


async def measure(root, warmup, runs, frozen):
    root.mkdir(mode=0o700)
    batch = build_batch(root)
    if frozen == "revision":
        day = sorted(batch["days"])[-3]
        rows = batch["days"][day]
        rows[next(iter(rows))][0] = "103"
        batch = market.publish(root, batch)
        assert "revision" in batch and len(list((root/"revisions").glob("*.json"))) == 2
    elif frozen:
        freeze(root, batch)
    app = quotes.create_app(None, watch_root=root / "watch", market_root=root)
    result = dict(digest=batch["digest"])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as web:
        page = await web.get("/")
        web.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', page.text)[
            1
        ]
        body = dict(
            digest=batch["digest"], day=max(batch["days"]), issue15=True, topic="board", version=0
        )
        for op in ["load", "analyze", "home", "save", "preview", "export"]:
            samples = []
            count = runs if op == "save" else max(1, runs // 5)
            for i in range(count + warmup):
                if op == "save":
                    body["notes"] = "观察记录" + ("甲" if i % 2 else "乙")
                start = perf_counter()
                if op == "load":
                    market.load(root)
                elif op == "analyze":
                    market.analyze(batch)
                else:
                    r = (
                        await web.get("/")
                        if op == "home"
                        else await web.post("/api/market/" + op, json=body)
                    )
                    r.raise_for_status()
                elapsed = round((perf_counter() - start) * 1000, 3)
                if op == "save":
                    record = drafts.read(drafts.working_copy(root, body))
                    check_save(r.status_code, r.json()["version"], i + 1, record["version"])
                    if record["edits"] != drafts.edits(body):
                        raise ValueError("incorrect edits")
                    body["version"] += 1
                if op == "preview":
                    preview = r.json()
                    if preview["pending"]:
                        raise ValueError("pending preview")
                    body.update(review=preview["review"], checks=[True] * 3)
                if op == "export" and r.text != preview["text"]:
                    raise ValueError("export mismatch")
                if i >= warmup:
                    samples.append(elapsed)
            result[op] = summarize(samples, count)
            print(frozen, op, result[op]["p50"], result[op]["p95"], flush=True)
    return result


def run_benchmark(root: Path, warmup: int, runs: int, *, revision=False) -> dict:
    src = Path(market.__file__).parent
    digest = hashlib.sha256()
    for p in sorted(src.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            digest.update(str(p.relative_to(src)).encode())
            digest.update(p.read_bytes())
    result = dict(
        machine=platform.platform(),
        python=platform.python_version(),
        source=digest.hexdigest(),
        lock=hashlib.sha256(Path("uv.lock").read_bytes()).hexdigest(),
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        warmup=warmup,
        runs=runs,
    )
    with (
        patch.dict(os.environ, HOME=str(root), QUANTPACT_OFFLINE="1"),
        patch.object(model_settings, "SETTINGS", root / "settings.json"),
    ):
        os.environ.pop("QUANTPACT_LLM_CONFIG", None)
        for group in ("plain", "frozen"):
            result[group] = asyncio.run(measure(root / group, warmup, runs, group == "frozen"))
        if revision:
            result["revision"] = asyncio.run(measure(root / "revision", warmup, runs, "revision"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--runs", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.warmup < 0 or args.runs < 1:
        parser.error("choose a fresh output path, positive runs and nonnegative warmup")
    with TemporaryDirectory() as temp:
        report = run_benchmark(Path(temp), args.warmup, args.runs)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as f:
        json.dump(report, f, indent=2)
