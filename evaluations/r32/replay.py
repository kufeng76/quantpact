"""Reproduce synthetic workbench output in disposable directories only."""
import json
import subprocess
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from evaluations.r31.oracle import inspect
from evaluations.r31.scenarios import digest

from .fixtures import RELEASE, TOPICS, fixture


def run(repo, key):
    subprocess.run(["git", "diff", "--exit-code", RELEASE, "--", "src", "pyproject.toml", "uv.lock",
                    "evaluations/r31/replay.py"], cwd=repo, check=True)
    with tempfile.TemporaryDirectory(dir=repo / "var") as work:
        started = time.monotonic()
        p = subprocess.run(
            [repo / ".venv/bin/python", "-I", "evaluations/r31/replay.py", "worker"],
            cwd=repo, input=json.dumps([fixture(key), TOPICS[key]]), text=True,
            env={"HOME": work, "TMPDIR": work, "PATH": "/usr/bin:/bin",
                 "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring"},
            capture_output=True, timeout=60)
        elapsed = round(time.monotonic() - started, 3)
    if p.returncode:
        raise RuntimeError(p.stderr)
    return json.loads(p.stdout), elapsed


def verify(result, key):
    # The R31 oracle expects whole numbers. Convert both prices to cents only in its copy.
    data = fixture(key)
    if digest(data) != result["batch"]:
        raise ValueError("wrong input batch")
    for rows in data["days"].values():
        for quote in rows.values():
            for index in (0, 1):
                cents = Decimal(quote[index]) * 100
                if cents != int(cents):
                    raise ValueError("cannot express this price in cents")
                quote[index] = str(int(cents))
    report = inspect(result, data)
    if report["issues"] or report["other"]:
        raise ValueError(report)
    return report["checked"]


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    frozen = json.loads(Path(__file__).with_name("native.json").read_text())
    for key in TOPICS:
        results = []
        for repo in [root.parent / "quantpact-control", root]:
            (repo / "var").mkdir(exist_ok=True)
            result, seconds = run(repo, key)
            results.append(result)
            (repo / "var" / f"{key}.json").write_text(json.dumps(result, ensure_ascii=False))
            print(key, repo.name, seconds, digest(result), result["charts"], result["pending"])
        print(key, "references", verify(results[0], key))
        if results[0] != results[1] or digest(results[0]) != frozen[key]["output"]:
            raise ValueError(key)
