"""All planning exercises use synthetic data and disposable grants."""
import asyncio
import os

import pytest

from evaluations.r32.fixtures import fixture
from quantpact import market, research_budget as budget
from quantpact.local_io import _write_json

pytest.importorskip("mcp")
from quantpact import mcp_tools

IMAGE = "sha256:" + "a" * 64
QUESTION = dict(
    question="放量时，上涨占比也必然提高吗？", origin="hypothesis",
    lead="待检验的强假设", contrast="与前一观测期的上涨占比比较",
    falsifier="至少一对放量而上涨占比回落",
    methodology="比较相邻观测的成交总额和上涨占比，计数金额增加且占比下降的反例。",
    observations=2, research_value="分清交易规模与覆盖面", priority_reason="两期即可验证反例",
)
CHILD = dict(
    question="反例中，换成共同名单后方向还一样吗？", origin="experiment",
    lead="反例计数引出的假设", contrast="逐日样本对两期交集", falsifier="交集占比回升",
    methodology="固定成员再比较两期上涨占比", observations=2,
    research_value="检验换样影响", priority_reason="先排除样本变化",
    gap="汇总缺少共同名单交叉计数", parent="Q1", attempt=1, metric="count",
)
CODE = """
a,b=rows
hit=b['turnover']>a['turnover'] and b['up_count']*a['stock_count']<a['up_count']*b['stock_count']
result={'metrics':{'count':int(hit)}}
"""


def setup(tmp_path, payload=None, image=IMAGE):
    root = tmp_path / "market"
    root.mkdir(parents=True, mode=0o700)
    data = market.publish(root, payload or fixture("B01"))
    grant = budget.start(root, image, synthetic=True, plan_replays=True)
    return root, dict(as_of=max(data["days"]), batch_digest=data["digest"], run_id=grant["run_id"])


def ask(root, args, action, error=None, **extra):
    reply = asyncio.run(mcp_tools.call(root, "plan_research", {**args, "action": action, **extra}))
    payload = reply.structuredContent
    assert len(reply.content[0].text.encode()) <= 7000
    assert "600001.SH" not in reply.model_dump_json()
    assert reply.isError == bool(error), payload
    if error:
        assert payload["error"]["code"] == error, payload
        assert "secret" not in reply.model_dump_json()
    return payload


def test_scan_and_plan_keep_original_and_budget(tmp_path):
    root, args = setup(tmp_path)
    before = budget.current(root)
    q = dict(QUESTION, origin="scan", publication_value="有反例再判断是否写")
    ask(root, args, "propose", "PLAN_MISMATCH", proposal=q)
    scan = ask(root, args, "scan")
    assert scan["signals"] == ["opposite"] and scan["checked"] == 3
    assert [row["up"] for row in scan["points"]] == [60, 55]
    assert [row["turnover_yi"] for row in scan["points"]] == ["100", "115.1"]
    first = ask(root, args, "propose", proposal=q)
    assert first["status"] == "ready" and first["card"]["scans_before"] == 1
    assert first["card"]["attempts_before"] == 0
    assert first["prepare"] == dict(args, dataset="market_daily_summary", observations=2)
    alias = dict(q, question="放量时, 上涨占比 也必然提高吗?", methodology="悄悄换方法")
    repeated = ask(root, args, "propose", proposal=alias)
    assert repeated["duplicate"] and repeated["card"] == first["card"]
    assert ask(root, args, "search", query="上涨占比")["total"] == 1
    assert budget.current(root) == before
    folder = tmp_path / "research" / args["run_id"]
    assert not list(folder.glob("attempt-*"))
    assert (folder / "agenda.json").stat().st_mode & 0o077 == 0
    asyncio.run(budget.close(root))
    ask(root, args, "get", "RESEARCH_REQUIRED", card_id="Q1")
    kept = budget.retain(root, args["run_id"])
    assert (kept / "agenda.json").read_bytes() == (folder / "agenda.json").read_bytes()


def test_quiet_day_does_not_manufacture_topic(tmp_path):
    data = fixture("B01")
    data["days"]["2026-06-02"] = data["days"]["2026-06-01"].copy()
    root, args = setup(tmp_path, data)
    assert ask(root, args, "scan")["signals"] == []
    ask(root, args, "propose", "PLAN_MISMATCH", proposal=dict(QUESTION, origin="scan"))
    assert ask(root, args, "search")["items"] == []
    early = ask(root, dict(args, as_of="2026-06-01"), "scan")
    assert len(early["points"]) == 1 and early["checked"] == 0


def test_history_gap_cutoff_and_pagination(tmp_path):
    root, args = setup(tmp_path, fixture("A01"))
    q = dict(QUESTION, origin="article", question="十年内出现过多少反例？", observations=2400)
    result = ask(root, args, "propose", proposal=q)
    assert result["status"] == "insufficient_history" and "prepare" not in result
    assert result["available"] == 5 and result["card"]["proposal"]["observations"] == 2400
    earlier = dict(args, as_of="2026-06-04")
    assert ask(root, earlier, "search")["total"] == 0
    ask(root, earlier, "get", "PLAN_NOT_FOUND", card_id="Q1")
    for i in range(5):
        ask(root, args, "propose", proposal=dict(QUESTION, question="例" * 175 + str(i), origin="feedback"))
    page = ask(root, args, "search")
    assert len(page["items"]) == 4
    assert ask(root, args, "search", offset=page["next_offset"])["items"][-1]["id"] == "Q1"
    assert "未经作者确认" in ask(root, args, "get", card_id="Q2")["attribution"]


def test_grant_and_input_boundaries(tmp_path):
    root, args = setup(tmp_path)
    ask(root, args, "get", "INVALID_ARGUMENTS", card_id="../secret")
    ask(root, args, "scan", "INVALID_ARGUMENTS", proposal=QUESTION)
    ask(root, args, "propose", "INVALID_ARGUMENTS", proposal=dict(QUESTION, author_confirmed=True))
    ask(root, args, "propose", "INVALID_ARGUMENTS", proposal=dict(CHILD, metric=None))
    ask(root, args, "scan", "DAY_UNAVAILABLE", as_of="2026-06-09")
    ask(root, args, "scan", "BATCH_CHANGED", batch_digest="0" * 64)
    ask(root, args, "scan", "RESEARCH_REQUIRED", run_id="0" * 24)
    _write_json(tmp_path / "research/daily-jobs.json", {"daily": dict(run_id=args["run_id"], owned=True)})
    ask(root, args, "scan", "RESEARCH_OWNED")
    assert budget.current(root)["attempts"] == 0
    assert not (tmp_path / "research" / args["run_id"] / "agenda.json").exists()


def test_receipts_and_budget_are_rechecked(tmp_path):
    root, args = setup(tmp_path)
    ask(root, args, "propose", proposal=QUESTION)
    folder = tmp_path / "research" / args["run_id"]
    state = budget._active(root)
    state["replay_limits"] = {"1": 60}
    state["seconds_left"] = 60
    _write_json(folder / "budget.json", state)
    assert ask(root, args, "get", card_id="Q1")["status"] == "replay_reserved"
    state["seconds_left"] = 0
    _write_json(folder / "budget.json", state)
    blocked = ask(root, args, "get", card_id="Q1")
    assert blocked["status"] == "budget_exhausted" and "prepare" not in blocked
    (folder / "agenda.json").write_text("secret")
    ask(root, args, "search", "EVIDENCE_CHANGED")


def test_child_requires_original_and_verified_replay(tmp_path, monkeypatch):
    root, args = setup(tmp_path)
    parent = ask(root, args, "propose", proposal=QUESTION)
    prepared = budget.prepare(root, **parent["prepare"])

    async def execute(*a, **kw):
        return {"metrics": {"count": 1}}

    monkeypatch.setattr(budget.runner, "execute", execute)
    rid = args["run_id"]
    run = dict(run_id=rid, dataset_id=prepared["dataset_id"], question=QUESTION["question"],
               methodology=QUESTION["methodology"], code=CODE)
    asyncio.run(budget.run_research(root, **run))
    ask(root, args, "propose", "REPLAY_REQUIRED", proposal=CHILD)
    ask(root, args, "link", "REPLAY_REQUIRED", card_id="Q1", attempt=1)
    assert ask(root, args, "get", card_id="Q1")["status"] == "ready"
    asyncio.run(mcp_tools.research_verify.verify_research(root, run_id=rid, attempt=1, replay=True))
    checked = ask(root, args, "link", card_id="Q1", attempt=1)
    assert checked["status"] == "replayed" and checked["completed_replay"] == 2
    assert checked["audit"] == "inconsistent" and checked["review_required"]
    assert "prepare" not in checked
    ask(root, args, "link", "PLAN_MISMATCH", card_id="Q1", attempt=2)
    ask(root, args, "propose", "PLAN_MISMATCH", proposal=dict(CHILD, attempt=2))
    ask(root, args, "propose", "PLAN_MISMATCH", proposal=dict(CHILD, metric="max"))
    ask(root, args, "propose", proposal=dict(QUESTION, question="另一题"))
    ask(root, args, "propose", "PLAN_MISMATCH", proposal=dict(CHILD, parent="Q2"))
    child = ask(root, args, "propose", proposal=CHILD)
    assert child["evidence"] == {"count": 1} and child["card"]["parent_replay"] == 2
    (tmp_path / "research" / rid / "attempt-01/result.json").write_text("secret")
    ask(root, args, "get", "EVIDENCE_CHANGED", card_id="Q3")


@pytest.mark.skipif(not os.getenv("QUANTPACT_TEST_IMAGE"), reason="requires isolated Docker runner")
def test_real_reconnect_and_derived_question(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root, args = setup(tmp_path / ".local/share/quantpact", image=os.environ["QUANTPACT_TEST_IMAGE"])
    params = StdioServerParameters(command="quantpact", args=["mcp"], cwd=tmp_path,
                                   env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]})

    async def exchange(stage):
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()

                async def tool(name, **kwargs):
                    response = await client.call_tool(name, kwargs)
                    assert not response.isError, response.structuredContent
                    return response.structuredContent

                if stage == 1:
                    saved = await tool("plan_research", **args, action="propose", proposal=QUESTION)
                    assert saved["card"]["id"] == "Q1"
                elif stage == 2:
                    plan = await tool("plan_research", **args, action="get", card_id="Q1")
                    p = plan["card"]["proposal"]
                    snap = await tool("prepare_dataset", **plan["prepare"])
                    result = await tool("run_research", run_id=args["run_id"], dataset_id=snap["dataset_id"],
                                        question=p["question"], methodology=p["methodology"], code=CODE)
                    assert result["result"]["metrics"] == {"count": 1}
                    verified = await tool("verify_research", run_id=args["run_id"],
                                          attempt=result["attempt"], replay=True)
                    assert verified["status"] == "matched"
                    child = await tool("plan_research", **args, action="propose",
                                       proposal=dict(CHILD, attempt=result["attempt"]))
                    assert child["status"] == "missing_evidence" and child["card"]["attempts_before"] == 2
                else:
                    parent = await tool("plan_research", **args, action="get", card_id="Q1")
                    assert parent["status"] == "replayed" and parent["completed_replay"] == 2
                    rows = await tool("plan_research", **args, action="search", query="共同名单")
                    assert rows["items"][0]["parent"] == "Q1"
                    child = await tool("plan_research", **args, action="get", card_id="Q2")
                    assert child["evidence"] == {"count": 1} and child["latest_replay"] == 2
                    assert child["research"]["attempts"] == 2

    for stage in (1, 2, 3):
        asyncio.run(exchange(stage))
    assert budget.current(root)["attempts"] == 2


@pytest.mark.skipif(not os.getenv("QUANTPACT_TEST_IMAGE"), reason="requires isolated Docker runner")
def test_replay_discovery_on_twenty_observations(tmp_path):
    import json
    from fractions import Fraction
    from itertools import groupby, pairwise
    from pathlib import Path

    from tools.research_fixture import SAMPLES, publish

    root = tmp_path / "market"
    data = publish(root)
    grant = budget.start(root, os.environ["QUANTPACT_TEST_IMAGE"], synthetic=True, plan_replays=True)
    args = dict(as_of=max(data["days"]), batch_digest=data["digest"], run_id=grant["run_id"])
    scan = ask(root, args, "scan")
    assert scan["signals"] == ["opposite", "different_size"]
    script = Path(__file__).parents[1] / "evaluations/r32/experiment.json"
    results = []
    for index, experiment in enumerate(json.loads(script.read_text()), 1):
        p = experiment["proposal"]
        plan = ask(root, args, "propose", proposal=p)
        if index == 2:
            assert plan["evidence"] == {"events": 8} and plan["parent_audit"] == "unsupported"
        prepared = budget.prepare(root, **plan["prepare"])
        r = asyncio.run(budget.run_research(root, run_id=grant["run_id"], dataset_id=prepared["dataset_id"],
                        question=p["question"], methodology=p["methodology"], code=experiment["code"]))
        verified = asyncio.run(mcp_tools.research_verify.verify_research(
            root, run_id=grant["run_id"], attempt=r["attempt"], replay=True))
        assert verified["status"] == "matched"
        saved = ask(root, args, "link", card_id=f"Q{index}", attempt=r["attempt"])
        assert saved["completed_replay"] == 2 * index
        results.append(r["result"]["metrics"])
    flags = [d > c and Fraction(y, m) < Fraction(x, n) for (n, x, c), (m, y, d) in pairwise(SAMPLES)]
    segments = [len(list(g)) for active, g in groupby(flags) if active]
    assert segments == [1, 1, 1, 1, 2, 2]
    assert results == [dict(pairs=19, events=sum(flags), decreased=7, unchanged=1, increased=0, change=2),
                        dict(events=sum(flags), count=len(segments), change=2)]
    assert ask(root, args, "get", card_id="Q2")["status"] == "replayed"
