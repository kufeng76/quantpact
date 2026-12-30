"""R32-E. Real immutable envelopes and grants; only the runner is stubbed in unit tests."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from quantpact import daily_mcp, market, market_store, quotes, research_budget as budget
from quantpact import research_memory as memory
from quantpact.daily_policy import OperatorSettings
from quantpact.local_io import private_bytes
from tools.research_fixture import publish

pytest.importorskip("mcp")
from quantpact import mcp_tools

PRIVATE = "PRIVATE_SENTINEL 持仓 600000.SH"
TARGET = dict(account="synthetic", host="local", model="test:offline")
ANSWER = dict(metrics=dict(events=8, count=6, change=2), dates=[
    "2026-11-25", "2026-11-30", "2026-12-03", "2026-12-08", "2026-12-14", "2026-12-21"])
FIRST = dict(metrics=dict(pairs=19, events=8, decreased=7, unchanged=1, increased=0, change=2),
             dates=ANSWER["dates"] + ["2026-12-15", "2026-12-22"])
IMAGE = os.getenv("QUANTPACT_TEST_IMAGE")


def issue(root, monkeypatch, *, real=False, reader=True, synthetic=True, rolling=False):
    data = publish(root)
    if rolling:
        from copy import deepcopy
        for day in ("2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23"):
            data["days"][day] = deepcopy(data["days"]["2026-11-24"])
        data["day_audit"] = market.capture_audit(data["days"], set(), None)
        data = market.publish(root, dict(data, fetched="2026-12-22T16:40"))
    state = budget.start(root, IMAGE if real else "sha256:"+"a"*64, synthetic=synthetic,
                         allow_reader_draft=reader, plan_replays=True)
    rid = state["run_id"]
    base = dict(run_id=rid, as_of=max(data["days"]), batch_digest=state["batch_digest"])
    snap = budget.prepare(root, **base, dataset="market_daily_summary", observations=20)
    common = dict(run_id=rid, dataset_id=snap["dataset_id"])
    if not real:
        async def run(image, snapshot, code, *a, **kw):
            if "raise ValueError" in code:
                raise memory.ResearchError("PROGRAM_FAILED")
            return FIRST if "diff=" in code else ANSWER
        monkeypatch.setattr(budget.runner, "execute", run)

    def call(tool, **payload):
        result = asyncio.run(mcp_tools.call(root, tool, payload))
        assert not result.isError, result.structuredContent
        return result.structuredContent

    def plan(action, **args):
        return call("plan_research", **base, action=action, **args)

    plan("scan")
    fail = dict(**common, question=PRIVATE, methodology=PRIVATE, code="raise ValueError('private')")
    result = asyncio.run(mcp_tools.call(root, "run_research", fail))
    assert result.structuredContent["error"]["code"] == "PROGRAM_FAILED"
    jobs = Path(__file__).parents[1] / "evaluations/r32/experiment.json"
    for i, job in enumerate(json.loads(jobs.read_text()), 1):
        p = job["proposal"]
        if i == 2:
            p["attempt"] = 2
        p["lead"] = PRIVATE
        card = plan("propose", proposal=p)["card"]["id"]
        if i == 2:
            assert plan("get", card_id=card)["evidence"] == {"events": 8}
        attempt = call("run_research", **common, question=p["question"], methodology=p["methodology"],
                       code="# "+PRIVATE+"\n"+job["code"])["attempt"]
        assert call("verify_research", run_id=rid, attempt=attempt, replay=True)["status"] == "matched"
        plan("link", card_id=card, attempt=attempt)
    asyncio.run(budget.close(root))
    retained = budget.retain(root, rid)
    origin = memory.Origin(run_id=rid, card_id="Q2", profile=PRIVATE, hypothesis="每次背离都是独立事件",
                           counterexample="相邻两期均触发", correction="逐次八次，合并为六段",
                           next_question="共同名单下还有几段？", researcher="Codex")
    item = memory.create(root, origin)
    return retained, memory.Reference(**item)


def grant(**extra):
    values = dict(target=memory.Target(**TARGET), expires_at=datetime.now(timezone.utc)+timedelta(hours=1),
                  reviewer="offline-check", isolation="separate_session", method="从合成设定独立核算触发和段首", independent=True,
                  expected=ANSWER, subject="volume_breadth", use="current")
    return memory.Approval(**dict(values, **extra))


def configure(tmp_path, monkeypatch):
    daily = tmp_path / "daily"
    daily.mkdir(mode=0o700)
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT", str(daily))
    monkeypatch.delenv("QUANTPACT_DAILY_ACCOUNT", raising=False)
    for k, v in TARGET.items():
        monkeypatch.setenv("QUANTPACT_MEMORY_"+k.upper(), v)
    return daily


def owner(root, ref, action="read", **extra):
    return memory.operate(root, memory.Action(**ref, action=action, **extra))


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path / "market"
    daily = configure(tmp_path, monkeypatch)
    retained, item = issue(root, monkeypatch)
    approved = memory.approve(root, item, grant())
    return root, daily, retained, approved


def confirm(root, item):
    return owner(root, item, "confirm", preview=owner(root, item)["preview"])


def test_checked_studio_workflow(case, tmp_path):
    root, _, retained, ref = case
    client = TestClient(quotes.create_app(None, watch_root=tmp_path/"w", market_root=root),
                        base_url="http://127.0.0.1")
    client.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', client.get("/").text)[1]
    base = "/api/market/studio/research-"
    assert client.post(base+"library", json={}).json()["items"][0]["ref"] == ref["ref"]

    def request(target, action="read", **kwargs):
        return client.post(base+"note", json=dict(request=dict(**target, action=action, **kwargs)))
    result = request(ref).json()
    first = result["history"][0]
    assert first["origin"]["profile"] == PRIVATE and first["source"]["attempts"][0]["status"] == "PROGRAM_FAILED"
    assert [c["attempt"] for c in first["source"]["chain"]] == [2, 4]
    assert result["material"]["chart"][0]["value"] == 6
    assert request(ref, "export", preview=result["preview"]).status_code == 409
    assert request(ref, "confirm", preview="0"*64).status_code == 409
    current = request(ref, "confirm", preview=result["preview"]).json()
    key = request(current).json()["preview"]
    article = request(current, "export", preview=key).json()["markdown"]
    assert "6 段" in article and "合成演练" in article
    assert all(word not in article for word in [PRIVATE, retained.name, "analysis.py", "offline-check", "sha256"])
    restored = request(current, "restore", restore_version=2).json()
    assert request(current, "export", preview=key).status_code == 409
    assert request(restored, "export", preview=key).status_code == 409
    assert "material" not in request(restored).json()
    assert request(ref, "confirm", preview=result["preview"]).status_code == 409


@pytest.mark.parametrize("key", ["ACCOUNT", "HOST", "MODEL"])
def test_recipient_is_not_a_tool_argument(case, monkeypatch, key):
    root, _, _, ref = case
    monkeypatch.setenv("QUANTPACT_MEMORY_"+key, "other")
    for tool, service in (("daily_research", daily_mcp), ("read_research_memory", mcp_tools)):
        denied = asyncio.run(service.call(root, tool, ref))
        assert denied.isError and PRIVATE not in denied.model_dump_json()
        assert asyncio.run(service.call(root, tool, dict(ref, account="synthetic"))).isError


@pytest.mark.parametrize("reason", ["revoke", "reject", "pause", "revision", "evidence"])
def test_revocation_survives_reopen(case, reason):
    root, daily, retained, ref = case
    current = confirm(root, ref)
    key = owner(root, current)["preview"]
    if reason in ("revoke", "reject"):
        changed = owner(root, current, reason, reason="作者决定")
        assert owner(root, changed)["history"][-1]["reason"] == "作者决定"
        if reason == "revoke":
            fresh = memory.approve(root, memory.Reference(**changed), grant())
            assert fresh["version"] > current["version"]
            assert owner(root, fresh)["status"] == "approve"
    elif reason == "pause":
        OperatorSettings(daily).pause(True)
        OperatorSettings(daily).pause(False)
    elif reason == "revision":
        data, _ = market_store.load_verified(root)
        next(iter(data["days"][max(data["days"])].values()))[0] = "12"
        market.publish(root, dict(data, fetched="2026-12-23T16:15"))
    else:
        path = retained/"attempt-05"/"analysis.py"
        path.chmod(0o600)
        path.write_text(PRIVATE)
    with pytest.raises((PermissionError, memory.ResearchError)):
        memory.receive(root, memory.Reference(**ref))
    with pytest.raises((PermissionError, memory.ResearchError)):
        owner(root, current, "export", preview=key)
    assert budget.current(root) is None


def test_no_reader_or_no_independent_expected(tmp_path, monkeypatch):
    configure(tmp_path, monkeypatch)
    root = tmp_path / "market"
    _, item = issue(root, monkeypatch, reader=False)
    with pytest.raises(PermissionError):
        memory.approve(root, item, grant())
    other = tmp_path/"b"/"market"
    _, item = issue(other, monkeypatch)
    for bad in [grant(expected=FIRST), grant(subject="both_up"), grant(reviewer=" Ｃｏｄｅｘ ")]:
        with pytest.raises(PermissionError):
            memory.approve(other, item, bad)


@pytest.mark.skipif(not IMAGE, reason="requires isolated Docker")
def test_two_stdio_clients_and_followup(tmp_path, monkeypatch):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    daily = configure(tmp_path, monkeypatch)
    root = tmp_path / ".local/share/quantpact/market"
    retained, item = issue(root, monkeypatch, real=True)
    from tools.dsh_pair import render
    import yaml

    configs = {}
    for mode in ("daily", "legacy"):
        path = tmp_path / (mode + "-plugin")
        render(Path(__file__).parents[1], path, mode, "testperson")
        entries = yaml.safe_load((path / "cordis.patch.yml").read_text())[0]["insert"]
        configs[mode] = (entries[0]["config"]["plugins"][-1] if mode == "daily" else entries[0])["config"]
    assert configs["daily"]["env"]["QUANTPACT_DAILY_ACCOUNT"] == "testperson"
    target = memory.Target(account="testperson", host="dsh", model="rehearsal")
    for key, value in target.model_dump().items():
        monkeypatch.setenv("QUANTPACT_MEMORY_"+key.upper(), value)
    ref = memory.approve(root, item, grant(target=target))
    original = {p: private_bytes(p) for p in retained.rglob("*") if p.is_file()}

    async def connect(is_daily):
        cfg = configs["daily" if is_daily else "legacy"]
        env = dict(cfg["env"], HOME=str(tmp_path), QUANTPACT_DAILY_ROOT=str(daily))
        params = StdioServerParameters(command=cfg["command"], args=cfg["args"], cwd=tmp_path, env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            name = "daily_research" if is_daily else "read_research_memory"
            response = await client.call_tool(name, ref)
            assert not response.isError, response.structuredContent
            material = response.structuredContent
            assert not any(v in response.model_dump_json() for v in [
                PRIVATE, retained.name, "600000.SH", "offline-check", "analysis.py", "batch_digest", "run_id"])
            if is_daily:
                assert (await client.call_tool(name, dict(ref, followup="control"))).structuredContent["queued"]
                assert (await client.call_tool(name, dict(ref, followup=PRIVATE))).isError
                assert (await client.call_tool("run_research", {})).isError
            return {k: v for k, v in material.items() if k not in ("tool", "schema_version")}

    assert asyncio.run(connect(False)) == asyncio.run(connect(True)) == asyncio.run(connect(False))
    state = owner(root, ref)
    assert state["feedback"][0]["reason"] == "control"
    assert state["copies"][0]["status"] == "active"
    revoked = owner(root, ref, "revoke", reason="撤回本版")
    assert owner(root, revoked)["copies"][0]["status"] == "invalid"
    assert {p: private_bytes(p) for p in retained.rglob("*") if p.is_file()} == original
    assert budget.current(root) is None


@pytest.mark.parametrize("key", ["ACCOUNT", "HOST", "MODEL"])
def test_changing_back_does_not_revive_confirmation(case, monkeypatch, key):
    root, _, _, ref = case
    current = confirm(root, ref)
    old = owner(root, current)["preview"]
    with monkeypatch.context() as other:
        other.setenv("QUANTPACT_MEMORY_"+key, "other")
        assert owner(root, current)["status"] == "invalid"
    assert memory.library(root)[0]["status"] == "invalid"
    with pytest.raises(PermissionError):
        owner(root, current, "export", preview=old)


def test_truncated_revoke_cannot_restore_previous_approval(case):
    root, _, _, ref = case
    current = confirm(root, ref)
    revoked = owner(root, current, "revoke", reason="已撤权")
    path = memory._home(root)/ref["ref"]/f"{revoked['version']:08d}.json"
    path.unlink()
    with pytest.raises(PermissionError):
        memory.receive(root, memory.Reference(**ref))


def test_historical_reapproval_after_append_only(tmp_path, monkeypatch):
    from copy import deepcopy

    configure(tmp_path, monkeypatch)
    root = tmp_path / "market"
    _, item = issue(root, monkeypatch, rolling=True)
    ref = memory.approve(root, item, grant())
    data, _ = market_store.load_verified(root)
    data["days"].pop("2026-11-18")
    data["days"]["2026-12-23"] = deepcopy(data["days"]["2026-12-22"])
    data["day_audit"] = market.capture_audit(data["days"], set(data["day_audit"]), data)
    assert len(data["days"]) == 24 and data["day_audit"]["2026-12-01"]["source"] == "reused"
    market.publish(root, dict(data, fetched="2026-12-23T16:15"))
    assert memory.library(root)[0]["status"] == "invalid"
    fresh = owner(root, ref, "revoke", reason="改为历史复核")
    hist = memory.approve(root, memory.Reference(**fresh), grant(use="historical"))
    article = memory.receive(root, memory.Reference(**hist))
    assert article["as_of"] == "2026-12-22" and article["use"] == "historical"
    next(iter(data["days"]["2026-12-22"].values()))[0] = "12"
    data["day_audit"] = market.capture_audit(data["days"], set(), None)
    market.publish(root, dict(data, fetched="2026-12-23T16:30"))
    assert memory.library(root)[0]["status"] == "invalid"
    fresh = owner(root, hist, "revoke", reason="历史已修订")
    with pytest.raises(PermissionError):
        memory.approve(root, memory.Reference(**fresh), grant(use="historical"))


def test_live_host_not_stdio(tmp_path, monkeypatch):
    from quantpact.daily_policy import Grant
    from quantpact.daily_host import dispatch

    monkeypatch.setenv("HOME", str(tmp_path))
    daily = configure(tmp_path, monkeypatch)
    root = tmp_path/".local/share/quantpact/market"
    target = memory.Target(account="author", host="dsh", model="test:offline")
    for name, value in target.model_dump().items():
        monkeypatch.setenv("QUANTPACT_MEMORY_"+name.upper(), value)
    settings = OperatorSettings(daily)
    settings.set_mode("live")
    for action in ("model_summary", "reader_draft", "local_research", "autonomous_research"):
        settings.set_grant(Grant(action=action, account_alias="author", model=target.model if action=="model_summary" else None,
                                 expires_at=datetime.now(timezone.utc)+timedelta(hours=1), enabled=True, licensed=True,
                                 basis="仅本机测试"))
    _, item = issue(root, monkeypatch, synthetic=False)
    ref = memory.approve(root, item, grant(target=target))
    for service, tool in [(mcp_tools, "read_research_memory"), (daily_mcp, "daily_research")]:
        assert asyncio.run(service.call(root, tool, ref)).isError
    payload = dict(action="research", value=ref)
    reply = dispatch("settings", daily, "author", target.model, payload)
    assert not reply["synthetic"] and PRIVATE not in str(reply)
    follow = dict(action="research", value=dict(ref, followup="sample"))
    assert dispatch("settings", daily, "author", target.model, follow) == {"queued": True}
    with pytest.raises(PermissionError):
        dispatch("settings", daily, "author", "test:other", payload)
    with pytest.raises(PermissionError):
        dispatch("settings", daily, "author", target.model, payload)
    assert budget.current(root) is None


def test_list_and_mcp_mismatch_do_not_change_any_decision(case, monkeypatch):
    root, _, _, ref = case
    current = confirm(root, ref)
    home = memory._home(root)
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    with monkeypatch.context() as other:
        other.setenv("QUANTPACT_MEMORY_ACCOUNT", "unrelated")
        assert memory.library(root)[0]["status"] == "invalid"
        assert asyncio.run(mcp_tools.call(root, "read_research_memory", ref)).isError
    assert {p: p.read_bytes() for p in home.rglob("*") if p.is_file()} == before
    assert owner(root, current)["status"] == "confirm"


def test_incomplete_replay_and_equity_snapshot_not_accepted(case, monkeypatch):
    from quantpact import research_runs

    root, _, retained, ref = case
    original_read = research_runs.read

    def local_only(folder, number):
        record = original_read(folder, number)
        record.snapshot["manifest"]["dataset"] = "equity_daily"
        return record

    with monkeypatch.context() as patch:
        patch.setattr(research_runs, "read", local_only)
        assert asyncio.run(daily_mcp.call(root, "daily_research", ref)).isError
        assert "material" not in owner(root, ref)
    (retained/"attempt-05"/"result.json").unlink()
    assert asyncio.run(daily_mcp.call(root, "daily_research", ref)).isError
    assert owner(root, ref)["status"] == "invalid"
