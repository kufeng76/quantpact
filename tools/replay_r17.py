"""Offline, synthetic R16/R17 replay. Select the baseline via PYTHONPATH."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def validate(before, after):
    if len(before) != 80 or before != after:
        raise ValueError("incomplete or changed replay")


def scenarios(days):
    return {
        f"{day}-{idx}-{topic}": (day, idx, topic)
        for day in days
        for idx in range(5)
        for topic in ["breadth", "board", "volume"] + (["history"] if idx == 4 else [])
    }


def record(ledger, rows):
    pending = ledger.with_suffix(".tmp")
    pending.write_text(json.dumps(rows, sort_keys=True))
    pending.replace(ledger)


def replay(root, ledger, *, explicit=False):
    from test_research_drafts import setup
    from quantpact import drafts

    result = {}
    client, body, data = setup(root)
    flags = [
        {},
        dict(series=True),
        dict(series=True, lead=True),
        dict(series=True, lead=True, feature=True),
        dict(issue15=True),
    ]
    formats = ("base", "series12", "lead13", "feature14", "issue15")
    runs = scenarios(sorted(data["days"])[-5:])
    status = dict.fromkeys(runs, "unexecuted")
    record(ledger, status)
    def post(action, req, counts):
        counts[action] = counts.get(action, 0) + 1
        response = client.post("/api/market/" + action, json=req)
        response.raise_for_status()
        return response

    for key, (day, idx, topic) in runs.items():
        req = dict(body, day=day, topic=topic)
        req.update(dict(format=formats[idx]) if explicit else flags[idx])
        counts = {}

        status[key] = dict(status="running", calls=counts)
        record(ledger, status)
        try:
            req["version"] = post("save", req, counts).json()["version"]
            draft = post("restore", req, counts).json()["current"]
            if draft["version"] != 1:
                raise ValueError("unexpected draft version")
            preview = post("preview", req, counts).json()
            req.update(review=preview["review"], checks=[True] * 3)
            archive = post("export", req, counts).content
            if archive != preview["text"].encode():
                raise ValueError("archive mismatch")
            result[key] = dict(
                slot=str(drafts.working_copy(root, req).relative_to(root)),
                edits=draft["edits"],
                preview=preview,
                archive=sha256(archive).hexdigest(),
            )
            status[key].update(status="passed", version=draft["version"])
        except Exception:
            status[key].update(status="failed")
            raise
        finally:
            record(ledger, status)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    opts = parser.parse_args()
    dest = opts.output
    dest.mkdir(mode=0o700, parents=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        os.environ.update(HOME=tmp, QUANTPACT_OFFLINE="1")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
        from quantpact import market
        from benchmark_research import run_benchmark

        source = Path(market.__file__).resolve()
        print("source", source, flush=True)
        cases = replay(root, dest / "runs.json", explicit=bool(opts.compare))
        validate(cases, cases)
        (dest / "cases.json").write_text(json.dumps(cases, sort_keys=True))
        if opts.compare:
            validate(json.loads((opts.compare / "cases.json").read_bytes()), cases)
        stats = run_benchmark(root, 5, 100, revision=True)
        stats["path"] = str(source)
        (dest / "metrics.json").write_text(json.dumps(stats, indent=2))
        if opts.compare:
            base = json.loads((opts.compare / "metrics.json").read_bytes())
            if base["source"] == stats["source"]:
                raise ValueError("both runs loaded the same source")
            for key in ["machine", "python", "lock", "warmup", "runs"]:
                assert stats[key] == base[key]
            failures = []
            for group in ("plain", "frozen", "revision"):
                assert stats[group]["digest"] == base[group]["digest"]
                for op in ("home", "preview", "export", "save"):
                    a, b = base[group][op], stats[group][op]
                    limits = (65, 100) if op == "save" else (a["p50"] * 1.05, a["p95"] * 1.10)
                    if group != "revision" and op == "home":
                        limits = (limits[0], min(750, limits[1]))
                    if b["p50"] > limits[0] or b["p95"] > limits[1]:
                        failures.append((group, op, limits))
            record(dest / "violations.json", failures)
            if failures:
                raise ValueError(failures)


if __name__ == "__main__":
    main()
