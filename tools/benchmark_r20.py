"""Offline, same driver for both checkouts. Use one private HOME per process."""

import argparse
import json
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter_ns
from r20_gate import GROUPS, KEYS, require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def driver(args):
    from benchmark_research import build_batch, freeze
    from benchmark_r19 import metadata
    from fastapi.testclient import TestClient
    from quantpact import quotes, market, model_settings

    root = Path.home() / "batch"
    root.mkdir(mode=0o700)
    model_settings.SETTINGS = root / "settings.json"
    batch = build_batch(root)
    if args.group == "revision":
        rows = batch["days"][sorted(batch["days"])[-3]]
        rows[next(iter(rows))][0] = "103"
        batch = market.publish(root, batch)
        require("revision" in batch)
    if args.group == "frozen":
        freeze(root, batch)
    meta = metadata(market)
    meta.update(
        run=args.run,
        side=args.side,
        executable=sys.executable,
        workload=args.group,
        iteration=args.index,
        order="BA" if args.index == 1 else "AB",
        mode="unprobed",
        inputs=batch["digest"],
        samples={},
        digests={},
        tool=digest(Path(__file__).read_bytes()),
    )
    with TestClient(
        quotes.create_app(None, watch_root=root / "watch", market_root=root),
        base_url="http://127.0.0.1",
    ) as web:
        web.headers["X-QuantPact"] = re.search(
            'name="market-token" content="([^"]+)"', web.get("/").text
        )[1]
        body = dict(day=max(batch["days"]), digest=batch["digest"], format="issue15")
        if args.action == "matrix":
            meta["matrix"] = matrix(web, body, batch)
        else:
            for key in KEYS:
                items = meta["samples"][key] = []
                payload = dict(body, preset=key)
                for i in range(2 if args.action == "smoke" else 55):
                    start = perf_counter_ns()
                    resp = web.post("/api/market/ask", json=payload)
                    items.append([i, (perf_counter_ns() - start) / 1e6])
                    require(resp.status_code == (422 if key == "invalid" else 200))
                    value = digest(resp.content)
                    require(meta["digests"].setdefault(key, value) == value)
    require(metadata(market)["source"] == meta["source"])
    args.output.write_text(json.dumps(meta))


def matrix(web, body, batch):
    from quantpact import research as r

    keys = (
        *r.hs.ASK,
        *r.cross_stories.ASK,
        *r.DEEP,
        *r.QUESTIONS,
        "tail",
        "cells",
        "tail_mismatch",
        "overview",
        "trend",
        "amount",
        "ma20",
        "industry",
        "boards",
        "indices",
        "limits",
        "quality",
        "topics",
    )
    require(len(set(keys)) == 25)
    rows = {}

    def ask(name, data):
        resp = web.post("/api/market/ask", json=data)
        require(resp.status_code in (200, 409, 422))
        rows[name] = (resp.status_code, digest(resp.content))

    for day in sorted(batch["days"])[-5:]:
        for k in keys:
            ask(
                day + "/" + k,
                dict(
                    body,
                    day=day,
                    preset=k,
                    band="mid",
                    cut="main",
                    group=next(iter(r.cross_stories.STATES)),
                ),
            )
    for fmt in ("issue15", "feature14", "lead13", "series12", "base"):
        for k in KEYS:
            ask(fmt + "/" + k, dict(body, format=fmt, preset=k))
    for i, text in enumerate(
        [
            "板块",
            "选题",
            "指数",
            "上周",
            "成交额",
            "转涨",
            "今天",
            "预测",
            "趋势",
            "上涨次数",
        ]
    ):
        for j, extra in enumerate(["", "？", "怎么样", "呢"]):
            ask(f"text/{i}/{j}", dict(body, question=text + extra))
    for i, key in enumerate(
        ["invalid", "boards", "cross_overlap", "history_flow", "topics", ""]
    ):
        for j, change in enumerate(
            [
                dict(digest="old"),
                dict(day="bad"),
                dict(format="bad"),
                dict(band="bad", group="bad"),
                dict(question=0),
                dict(feature=1),
            ]
        ):
            ask(f"error/{i}/{j}", dict(body, preset=key, **change))
    return rows


def run(args):
    run_id = uuid.uuid4().hex
    args.output.mkdir(parents=True, exist_ok=False)

    def workload(group):
        for i in range(3 if args.action == "pairs" else 1):
            for side in "BA" if i == 1 else "AB":
                repo = (args.baseline if side == "A" else args.candidate).resolve()
                output = args.output.resolve() / f"{group}-{i}-{side}.json"
                with tempfile.TemporaryDirectory() as home:
                    subprocess.run(
                        [
                            str(repo / ".venv/bin/python"),
                            str(Path(__file__).resolve()),
                            args.action,
                            "--side",
                            side,
                            "--index",
                            str(i),
                            "--group",
                            group,
                            "--run",
                            run_id,
                            "--output",
                            str(output),
                        ],
                        cwd=repo,
                        env=dict(os.environ, HOME=home, QUANTPACT_OFFLINE="1"),
                        check=True,
                    )
                print(output.name, flush=True)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(workload, GROUPS[:1] if args.action == "smoke" else GROUPS))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["pairs", "smoke", "matrix"])
    for k in ("baseline", "candidate", "output"):
        p.add_argument("--" + k, type=Path)
    for k in ("group", "side", "run"):
        p.add_argument("--" + k)
    p.add_argument("--index", type=int)
    args = p.parse_args()
    if args.side:
        driver(args)
    else:
        run(args)
