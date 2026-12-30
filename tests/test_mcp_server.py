"""Exercise the installed CLI over real stdio, including EOF and protocol isolation."""
import asyncio
from importlib.util import find_spec
import json
import os
import subprocess
import sys

import pytest


def test_no_sdk_is_actionable_and_does_not_affect_other_commands(tmp_path):
    script = """
import sys
def reject(name, *args):
    if name.split('.')[0] == 'mcp':
        raise ModuleNotFoundError(name, name=name)
sys.meta_path.insert(0, type('NoSDK', (), {'find_spec': staticmethod(reject)}))
from quantpact.cli import main
sys.argv = ['quantpact', 'mcp']
main()
"""
    check = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path,
                           env={"HOME": str(tmp_path)}, capture_output=True, text=True)
    assert check.returncode != 0 and not check.stdout
    assert "--extra mcp" in check.stderr and "Traceback" not in check.stderr


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_probe_reconnect_and_eof(tmp_path):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "probe", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]

    async def probe():
        process = await asyncio.create_subprocess_exec(
            "quantpact", "mcp", cwd=tmp_path,
            env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            # EOF cancels in-flight SDK handlers. Finish each request before closing stdin.
            for message in messages:
                process.stdin.write((json.dumps(message) + "\n").encode())
                await process.stdin.drain()
                if "id" not in message:
                    continue
                # Only initialization includes cold imports in a fresh environment.
                initializing = message["method"] == "initialize"
                line = await asyncio.wait_for(process.stdout.readline(), 60 if initializing else 15)
                reply = json.loads(line)
                assert reply["id"] == message["id"]
                if initializing:
                    assert reply["result"]["serverInfo"]["name"] == "quantpact"
                else:
                    assert reply["result"]["tools"]
            process.stdin.close()
            extra, errors = await asyncio.wait_for(process.communicate(), 15)
            assert process.returncode == 0, errors
            assert not extra and not errors
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    for _ in range(2):
        asyncio.run(probe())
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_all_tools_and_redacted_failures_over_stdio(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from quantpact import market, research_api
    from tools.benchmark_research import build_batch, freeze

    root = tmp_path / ".local/share/quantpact/market"
    root.mkdir(mode=0o700, parents=True)
    data = build_batch(root)
    freeze(root, data)
    params = StdioServerParameters(command="quantpact", args=["mcp"], cwd=tmp_path,
                                   env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]})
    args = dict(as_of=max(data["days"]), batch_digest=data["digest"])

    async def exercise(client):
        await client.initialize()
        catalog = (await client.list_tools()).tools
        assert [t.name for t in catalog] == [
            "get_data_status", *research_api.QUERIES, "read_research_memory", "plan_research", "describe_dataset", "prepare_dataset", "run_research",
            "verify_research", "generate_research_report"
        ]
        assert [t.annotations.readOnlyHint for t in catalog[-5:]] == [True, False, False, False, False]
        before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
        for tool in catalog[:6]:
            assert tool.annotations.readOnlyHint is True
            assert tool.inputSchema["additionalProperties"] is False
            status = tool.name == "get_data_status"
            expected = (research_api.get_data_status(root) if status
                        else research_api.query(root, tool.name, **args))
            result = await client.call_tool(tool.name, {} if status else args)
            assert not result.isError
            assert result.structuredContent == expected
            visible = json.loads(result.content[0].text)
            assert len(result.content[0].text.encode()) <= 7000
            if tool.name in ("analyze_breadth", "analyze_turnover"):
                assert visible["batch_digest"] == data["digest"]
                assert visible["as_of"] == args["as_of"]
                if tool.name == "analyze_turnover":
                    cuts = visible["result"]["cuts"]
                    assert cuts[1]["preset_count"] == 50
                    assert cuts[1]["actual_removed_count"] == 4924
                    assert cuts[1]["remaining_count"] == 76
                facts = visible["result"]["facts"]
                keys = (["amount.diff", "tail.main.removed", "tail.double.rest"]
                        if tool.name == "analyze_turnover" else ["ratio." + args["as_of"]])
                for key in keys:
                    for field in ("display", "raw", "denominator"):
                        assert facts[key][field] == expected["result"]["facts"][key][field]
            elif tool.name == "analyze_boards":
                board = visible["result"]["boards"][0]
                assert board["equal_weight_return_pct"] == "0.00"
                assert board["advancing_stock_share_pct"] == 40.0
                assert board["up"] == 400 and board["n"] == 1000
            else:
                assert visible == expected
            assert "600000.SH" not in result.content[0].text
        assert before == {p: p.stat().st_mtime_ns for p in root.rglob("*")}

        async def reject(tool, arguments, code):
            result = await client.call_tool(tool, arguments)
            assert result.isError and result.structuredContent["error"]["code"] == code
            assert "secret" not in result.model_dump_json()
            assert str(tmp_path) not in result.model_dump_json()

        dataset = "market_daily_summary"
        desc = await client.call_tool("describe_dataset", dict(dataset=dataset))
        assert desc.structuredContent["research"] is None
        assert desc.structuredContent["observations"] == 24
        assert "history" not in desc.structuredContent
        runtime = (await client.call_tool("describe_dataset", dict(dataset=dataset, include_runtime=True))).structuredContent
        scope = runtime["history"]
        assert runtime["research"] is None and scope["snapshot_ceiling"] == 24
        assert scope["verified_real_ranges"] == [] and scope["simulated_execution"] == "unavailable"
        assert scope["first"] == runtime["dates"][0] and scope["through"] == runtime["as_of"]
        await reject("prepare_dataset",dict(args, dataset=dataset, observations=25, run_id="c"*24),
                     "INVALID_ARGUMENTS")
        await reject("describe_dataset", {"dataset": "secret"}, "INVALID_ARGUMENTS")
        request = dict(args, dataset=dataset, observations=2, run_id="c"*24)
        await reject("prepare_dataset", request, "RESEARCH_REQUIRED")
        await reject("prepare_dataset", dict(request, root="/secret"), "INVALID_ARGUMENTS")
        await reject("run_research", {"command": "secret"}, "INVALID_ARGUMENTS")
        for tool in ("verify_research", "generate_research_report"):
            await reject(tool, dict(run_id="a"*24, attempt=True), "INVALID_ARGUMENTS")
            await reject(tool, dict(run_id="a"*24, attempt=1, path="/secret"), "INVALID_ARGUMENTS")
        from quantpact import research_budget
        request["run_id"] = research_budget.start(root, "sha256:"+"f"*64)["run_id"]
        snap = await client.call_tool("prepare_dataset", request)
        assert snap.structuredContent["row_count"] == 2 and "rows" not in snap.structuredContent
        await reject("run_research", dict(run_id=request["run_id"], dataset_id="b"*64,
                     question="secret", methodology="secret", code="secret"), "DATASET_DENIED")
        name = "analyze_breadth"
        await reject("get_data_status", {"root": "/secret"}, "INVALID_ARGUMENTS")
        await reject("secret", {}, "UNKNOWN_TOOL")
        for bad in ({}, {"as_of": args["as_of"]}, dict(args, root="/secret"),
                    dict(args, batch_digest="secret"), dict(args, as_of=20261222),
                    dict(args, as_of="2026-02-31")):
            await reject(name, bad, "INVALID_ARGUMENTS")
        await reject(name, dict(args, as_of="2000-01-01"), "DAY_UNAVAILABLE")
        market.publish(root, dict(data, fetched="2026-12-22T18:31:00+08:00"))
        await reject(name, args, "BATCH_CHANGED")
        (root / "latest.json").write_text("secret")
        await reject(name, args, "INVALID_DATA")
        (root / "latest.json").unlink()
        await reject(name, args, "NO_DATA")
        assert (await client.call_tool("get_data_status", {})).structuredContent["as_of"] is None

    async def run():
        with (tmp_path / "stderr").open("w") as log:
            async with stdio_client(params, errlog=log) as streams:
                async with ClientSession(*streams) as client:
                    await asyncio.wait_for(exercise(client), timeout=40)

    asyncio.run(run())
    assert not (tmp_path / "stderr").read_text()


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_long_followup_summary_omits_whole_records_and_preserves_evidence():
    from quantpact.mcp_tools import _reply
    rows = [{"id": str(i), "label": "测试" * 120} for i in range(80)]
    response = _reply({"tool": "get_followup_results", "result": {"items": rows}})
    assert len(response.content[0].text.encode()) <= 7000
    view = json.loads(response.content[0].text)["result"]
    assert view["omitted"] == 80 - len(view["items"]) > 0
    assert view["items"] == rows[:len(view["items"])]
    assert response.structuredContent["result"]["items"] == rows


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_no_turnover_direction_has_no_removal_counts(tmp_path):
    from quantpact import market, mcp_tools

    row = {"600000.SH": ["10", "10", "100000"]}
    data = market.publish(tmp_path, dict(
        days={"2026-01-05": row, "2026-01-06": row}, reference=list(row),
        empty=[], indices={}, sectors={}, industries={}, limits=None,
        source="tushare.daily", fetched="2026-01-06T16:30:00+08:00",
    ))
    for day, n in (("2026-01-05", 0), ("2026-01-06", 3)):
        reply = asyncio.run(mcp_tools.call(tmp_path, "analyze_turnover",
                                           dict(as_of=day, batch_digest=data["digest"])))
        assert not reply.isError
        cuts = json.loads(reply.content[0].text)["result"]["cuts"]
        assert len(cuts) == n
        for cut in cuts:
            assert cut["actual_removed_count"] is None and cut["remaining_count"] is None


@pytest.mark.skipif(find_spec("mcp") is None or not os.getenv("QUANTPACT_TEST_IMAGE"),
                    reason="requires local Docker research image and SDK")
def test_research_grant_survives_real_stdio_restart(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from quantpact import research_budget
    from tools.research_fixture import publish

    root = tmp_path / ".local/share/quantpact/market"
    publish(root)
    grant = research_budget.start(root, os.environ["QUANTPACT_TEST_IMAGE"], allow_equity=True)
    params = StdioServerParameters(command="quantpact", args=["mcp"], cwd=tmp_path,
                                   env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]})

    async def exercise(index, dataset):
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            desc = (await client.call_tool("describe_dataset", dict(dataset=dataset))).structuredContent
            assert desc["research"]["attempts"] == index and desc["research"]["run_id"] == grant["run_id"]
            req = dict(dataset=dataset, as_of=desc["as_of"], batch_digest=grant["batch_digest"],
                       run_id=grant["run_id"], observations=20)
            snap = (await client.call_tool("prepare_dataset", req)).structuredContent
            req = dict(run_id=grant["run_id"], dataset_id=snap["dataset_id"], question="secret",
                       methodology="计数", code="result={'metrics':{'n':len(rows)}}")
            reply = await client.call_tool("run_research", req)
            assert not reply.isError and "secret" not in reply.model_dump_json()
            obj = reply.structuredContent
            assert obj["attempt"] == index+1 and 0 < obj["seconds_left"] < 300
            assert json.loads(reply.content[0].text) == obj
            if index == 0:
                assert obj["result"]["metrics"]["n"] == 20
            else:
                assert obj["local_only"] and "result" not in obj
                bad = await client.call_tool("run_research", dict(req, code="raise Exception('secret')"))
                assert bad.isError and bad.structuredContent["error"]["code"] == "PROGRAM_FAILED"
                assert "secret" not in bad.model_dump_json()

    asyncio.run(exercise(0, "market_daily_summary"))
    asyncio.run(exercise(1, "equity_daily"))
    assert research_budget.current(root)["attempts"] == 3


@pytest.mark.skipif(find_spec("mcp") is None or not os.getenv("QUANTPACT_TEST_IMAGE"),
                    reason="requires local Docker research image and SDK")
def test_verified_draft_and_tamper_diagnostics_over_stdio(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from quantpact import research_budget as budget
    from tools.research_fixture import publish

    root = tmp_path / ".local/share/quantpact/market"
    data = publish(root)
    grant = budget.start(root, os.environ["QUANTPACT_TEST_IMAGE"], allow_reader_draft=True, synthetic=True)
    rid = grant["run_id"]
    snap = budget.prepare(root, run_id=rid, dataset="market_daily_summary", observations=20,
                          as_of=max(data["days"]), batch_digest=data["digest"])
    params = StdioServerParameters(command="quantpact", args=["mcp"], cwd=tmp_path,
                                   env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]})

    async def exercise():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            program = """from statistics import median
m = median(r['turnover'] for r in rows)
d = [r['date'] for r in rows if r['turnover'] > m]
result = dict(metrics=dict(median=float(m),count=len(d)),dates=d)"""
            req = dict(run_id=rid, dataset_id=snap["dataset_id"], question="private_marker",
                       methodology="secret", code=program)
            assert not (await client.call_tool("run_research", req)).isError
            target = dict(run_id=rid, attempt=1)
            for replay, status in [(False, "intact"), (True, "matched")]:
                result = await client.call_tool("verify_research", dict(target, replay=replay))
                assert result.structuredContent["status"] == status
                assert "private_marker" not in result.model_dump_json()
            report = await client.call_tool("generate_research_report", dict(target, reader_draft=True))
            assert "15.5" in report.structuredContent["draft"]
            for word in (rid, "secret", "private_marker", str(tmp_path), snap["dataset_id"]):
                assert word not in report.model_dump_json()
            record = root.parent/"research"/rid/"attempt-01"/"result.json"
            record.write_text("secret")
            error = await client.call_tool("verify_research", dict(target, replay=True))
            assert error.isError and error.structuredContent["error"]["first_difference"] == "result.json"
            assert "secret" not in error.model_dump_json()
            assert budget.current(root)["attempts"] == 2

    asyncio.run(exercise())


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_model_projection_distinguishes_ma_eligibility_turnover_and_attribution(tmp_path):
    from evaluations.r28 import cases
    from quantpact import mcp_tools, research_api

    root = tmp_path / "market"
    cases.prepare(root, "A")
    status = research_api.get_data_status(root)

    def visible(tool, day=status["as_of"]):
        args = dict(as_of=day, batch_digest=status["batch_digest"])
        reply = asyncio.run(mcp_tools.call(root, tool, args))
        assert not reply.isError
        assert reply.structuredContent == research_api.query(root, tool, **args)
        assert len(reply.content[0].text.encode()) <= 7000
        return json.loads(reply.content[0].text)["result"]

    latest = visible("analyze_breadth")
    assert latest["ineligible"] == 1
    assert latest["eligible_not_above"] == 210
    assert latest["eligible"] == 400 and latest["ma"] == 190
    early = visible("analyze_breadth", cases.DATES[0])
    assert early["ineligible"] == 400 and early["eligible"] == 0
    assert early["ma"] is None and early["eligible_not_above"] is None
    assert "成交额增加" in visible("analyze_turnover")["scope"]
    assert "成分" in visible("analyze_boards")["scope"]


@pytest.mark.skipif(find_spec("mcp") is None, reason="requires mcp extra")
def test_board_comparison_keeps_ties_and_has_no_stock_attribution():
    from quantpact.mcp_tools import board_comparison

    assert board_comparison([])["leaders"] == []
    a = {"name": "甲", "change": "-0.20", "ratio": 60.0}
    b = {"name": "乙", "change": "-0.10", "ratio": 40.0}
    c = {"name": "丙", "change": "-0.10", "ratio": 60.0}
    result = board_comparison([a, b, c])
    assert result["leaders"] == [["乙", "丙"], ["甲", "丙"]]
    assert "并列" in result["text"] and "无法" in result["text"]
    assert "上涨者涨幅较大" not in result["text"]
    assert board_comparison([b, a]) == board_comparison([a, b])
    assert board_comparison([a])["leaders"] == [["甲"], ["甲"]]
