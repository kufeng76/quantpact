"""Run five submissions unchanged via stdio MCP on one synthetic, summary-only grant."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from quantpact import research_budget as budget
from tools.research_fixture import publish

BASE = Path(__file__).parent


async def exercise(home, jobs):
    root = home / ".local/share/quantpact/market"
    publish(root)
    image = os.environ["QUANTPACT_TEST_IMAGE"]
    budget.start(root, image, synthetic=True, plan_replays=True)
    command = Path(sys.executable).with_name("quantpact")
    print(command, file=sys.stderr, flush=True)
    server = StdioServerParameters(command=str(command), args=["mcp"], cwd=home,
                                   env={"HOME": str(home), "PATH": os.environ["PATH"]})
    calls = []
    record = dict(image=image, calls=calls)
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def send(name, **args):
            start = monotonic()
            r = await client.call_tool(name, args)
            obj = r.structuredContent
            keys = ("error", "attempt", "attempts", "status", "replay_attempt", "seconds_left",
                    "as_of", "batch_digest", "sdk", "synthetic", "observations", "missing_dates",
                    "audit", "method_review", "local_only")
            entry = {k: obj[k] for k in keys if k in obj}
            if name in ("run_research", "verify_research") and not r.isError:
                entry["result"] = obj["result"]
            if name == "run_research":
                entry["code_digest"] = sha256(args["code"].encode()).hexdigest()
            calls.append(dict(tool=name, seconds=round(monotonic()-start, 3), **entry))
            print(json.dumps(calls[-1], ensure_ascii=False), file=sys.stderr, flush=True)
            return None if r.isError else obj

        status = await send("get_data_status")
        dataset = "market_daily_summary"
        info = await send("describe_dataset", dataset=dataset, include_runtime=True)
        grant = info["research"]
        assert grant["synthetic"] and not grant["allow_equity"] and not grant["allow_reader_draft"]
        assert info["batch_digest"] == status["batch_digest"] == grant["batch_digest"]
        assert info["sdk"] == "1" and info["as_of"] == status["as_of"]
        rid = grant["run_id"]
        snap = await send("prepare_dataset", dataset=dataset, observations=20, run_id=rid,
                          as_of=status["as_of"], batch_digest=status["batch_digest"])
        for job in jobs:
            r = await send("run_research", run_id=rid, dataset_id=snap["dataset_id"], **job)
            if r:
                await send("verify_research", run_id=rid, attempt=r["attempt"], replay=True)
    await budget.close(root)
    return record


if __name__ == "__main__":
    jobs = json.loads((BASE / "submissions.json").read_text())
    assert len(jobs) == 5
    with TemporaryDirectory(dir=Path("var").resolve()) as path:
        result = asyncio.run(exercise(Path(path), jobs))
    print(json.dumps(result, indent=2, ensure_ascii=False))
