"""Spend remaining evaluation budget once per completed program, never reset it."""

import argparse
import asyncio
import json
from hashlib import sha256

from quantpact import research_budget as budget
from quantpact import research_runs as runs
from quantpact.market_store import private_bytes
from quantpact.research_verify import comparison, verify_research

from .check import require
from .run import ROOT, fingerprint


async def replay(base):
    home = base / "B"
    root = home / ".local/share/quantpact/market"
    state = budget.current(root)
    require(state and state["synthetic"], "Expected an active synthetic grant")
    folder = root.parent / "research" / state["run_id"]
    index = runs.manifest(folder)
    require(index["synthetic"], "Only synthetic exercises can be exported")
    out = {"before": state, "image": index["image"], "programs": [], "failures": []}
    for key, entry in index["attempts"].items():
        if entry["status"] != "completed":
            # Verify the recorded failure without re-executing the rejected source.
            attempt = folder / f"attempt-{int(key):02d}"
            data = {name: private_bytes(attempt / name) for name in runs.FILES}
            for name, content in data.items():
                require(
                    sha256(content).hexdigest() == entry["digests"][name],
                    "changed failure",
                )
            result = json.loads(data["result.json"])
            require(result["error"] == entry["status"], "failed status")
            out["failures"].append(
                {
                    "attempt": int(key),
                    "snapshot": entry["dataset_id"],
                    "error": entry["status"],
                    "seconds": result["elapsed"],
                    "code_digest": entry["digests"]["analysis.py"],
                }
            )
            continue
        if entry.get("replay_of") is not None:
            continue
        number = int(key)
        source = runs.read(folder, number)
        trials = [
            int(k) for k, v in index["attempts"].items() if v.get("replay_of") == number
        ]
        info = source.snapshot["manifest"]
        item = {
            "attempt": number,
            "replay_attempt": None,
            "dataset": info["dataset"],
            "code_digest": sha256(source.code.encode()).hexdigest(),
            "snapshot": source.request["dataset_id"],
            "result": source.result["result"],
            "seconds": [source.result["elapsed"]],
        }
        out["programs"].append(item)
        current = budget.current(root)
        if trials:
            last = max(trials)
        elif current["attempts"] >= 10 or current["seconds_left"] <= 0:
            # Do not submit further execution requests after the grant runs out.
            item["reason"] = "BUDGET_EXHAUSTED"
            continue
        else:
            receipt = await verify_research(
                root, run_id=state["run_id"], attempt=number, replay=True
            )
            require(receipt["status"] == "matched", "Reproduction failed")
            last = receipt["replay_attempt"]
        repeated = runs.read(folder, last)
        require(comparison(source, repeated) is None, "Mismatch")
        require(
            source.code == repeated.code and source.snapshot == repeated.snapshot,
            "Different inputs",
        )
        item.update(replay_attempt=last, repeated_result=repeated.result["result"])
        item["seconds"].append(repeated.result["elapsed"])
    require(out["programs"], "No completed programs")
    out["after"] = budget.current(root)
    for fixture in ("A", "B"):
        folder = base / fixture
        require(
            fingerprint(folder / ".local/share/quantpact/market")
            == json.loads((folder / "fixture.json").read_text())["files"],
            "Changed market files",
        )
    (base / "replay.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    )
    matched = sum(item["replay_attempt"] is not None for item in out["programs"])
    print(
        matched,
        "of",
        len(out["programs"]),
        "matched",
        out["after"]["attempts"],
        "attempts consumed",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    path = (ROOT / "var" / parser.parse_args().workspace).resolve()
    require(path.parent == (ROOT / "var").resolve(), "Invalid workspace")
    asyncio.run(replay(path))
