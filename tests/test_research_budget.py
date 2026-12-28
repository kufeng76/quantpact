import asyncio
import json

import pytest

from quantpact import market, market_store, research_budget as budget
from quantpact.research_api import ResearchError

IMAGE = "sha256:"+"a"*64


@pytest.fixture
def job(tmp_path, monkeypatch):
    root = tmp_path/"market"
    root.mkdir(mode=0o700)
    row = {"600000.SH": ["10", "11", "300"]}
    data = market.publish(root, dict(days={"2026-01-05": row}, reference=list(row),
                                      indices={}, industries={}, sectors={}, limits=None, empty=[],
                                      fetched="2026-01-05T16:00", source="tushare.daily"))
    args = dict(dataset="market_daily_summary", as_of="2026-01-05", observations=1,
                batch_digest=data["digest"])
    assert budget.current(root) is None
    with pytest.raises(ResearchError, match="RESEARCH_REQUIRED"):
        budget.prepare(root, run_id="b"*24, **args)
    grant = budget.start(root, IMAGE)
    args["run_id"] = grant["run_id"]
    snap = budget.prepare(root, **args)
    run = dict(run_id=grant["run_id"], dataset_id=snap["dataset_id"], question="变化",
               methodology="计数", code="result={'metrics':{'n':len(rows)}}")
    return root, args, run


def test_reserve_before_run_reconnect_and_last_second(job, monkeypatch):
    root, args, run = job
    clock = [0]
    monkeypatch.setattr(budget, "monotonic", lambda: clock[0])
    times = [34]*8+[27, 1]
    async def execute(image, snapshot, code, seconds, **kw):
        n = budget.current(root)["attempts"]
        assert n == 11-len(times)
        assert seconds == min(60, 300-clock[0])
        assert budget.current(root)["seconds_left"] == 300-clock[0]-seconds
        clock[0] += times.pop(0)
        return {"metrics":{"n":1}}
    monkeypatch.setattr(budget.runner, "execute", execute)
    for i in range(10):
        if i == 9:
            run["dataset_id"] = budget.prepare(root, fields=["date"], **args)["dataset_id"]
            assert budget.current(root)["seconds_left"] == 1
        res = asyncio.run(budget.run_research(root, **run))
        assert res["attempt"] == i+1 and res["result"]["metrics"]["n"] == 1
    with pytest.raises(ResearchError, match="BUDGET_EXHAUSTED"):
        asyncio.run(budget.run_research(root, **run))
    folder = root.parent/"research"/args["run_id"]/"attempt-10"
    assert (folder/"analysis.py").read_text() == run["code"]
    assert json.loads((folder/"environment.json").read_text())["image"] == IMAGE
    assert json.loads((folder/"result.json").read_text())["elapsed"] == 1


def test_ten_fast_failures_and_busy(job, monkeypatch):
    root, args, run = job
    async def execute(*a, **kw):
        with pytest.raises(ResearchError, match="RESEARCH_BUSY"):
            await budget.run_research(root, **run)
        with pytest.raises(ResearchError, match="RESEARCH_BUSY"):
            budget.start(root, IMAGE)
        raise ResearchError("PROGRAM_FAILED")
    monkeypatch.setattr(budget.runner, "execute", execute)
    for i in range(10):
        with pytest.raises(ResearchError, match="PROGRAM_FAILED"):
            asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["seconds_left"] > 290
    with pytest.raises(ResearchError, match="BUDGET_EXHAUSTED"):
        asyncio.run(budget.run_research(root, **run))


def test_crash_recovery_then_four_timeouts(job, monkeypatch):
    root, args, run = job
    names = []
    async def interrupted(*a, name, **kw):
        names.append(name)
        raise SystemExit
    monkeypatch.setattr(budget.runner, "execute", interrupted)
    with pytest.raises(SystemExit):
        asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["seconds_left"] == 240
    async def cleanup(name):
        assert name == names.pop()
    async def timeout(*a, **kw):
        assert not names
        raise ResearchError("TIME_LIMIT")
    monkeypatch.setattr(budget.runner, "cleanup", cleanup)
    monkeypatch.setattr(budget.runner, "execute", timeout)
    for i in range(4):
        with pytest.raises(ResearchError, match="TIME_LIMIT"):
            asyncio.run(budget.run_research(root, **run))
    with pytest.raises(ResearchError, match="BUDGET_EXHAUSTED"):
        asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["attempts"] == 5


def test_equity_stays_local_and_previous_grant_expires(job, monkeypatch):
    root, args, run = job
    args["dataset"] = "equity_daily"
    with pytest.raises(ResearchError, match="DATASET_DENIED"):
        budget.prepare(root, **args)
    args["run_id"] = budget.start(root, IMAGE, allow_equity=True)["run_id"]
    with pytest.raises(ResearchError, match="RESEARCH_REQUIRED"):
        asyncio.run(budget.run_research(root, **run))
    run.update(run_id=args["run_id"], dataset_id=budget.prepare(root, **args)["dataset_id"])
    async def execute(*a, **kw):
        return {"metrics":{"n":123456789}}
    monkeypatch.setattr(budget.runner, "execute", execute)
    reply = asyncio.run(budget.run_research(root, **run))
    assert "123456789" not in json.dumps(reply) and reply["local_only"] and "result" not in reply
    asyncio.run(budget.close(root))
    assert budget.current(root) is None


def test_batch_change_during_run(job, monkeypatch):
    root, args, run = job
    async def changed(*a, **kw):
        data, _ = market_store.load_verified(root)
        market.publish(root, dict(data, fetched="2026-01-05T16:15"))
        return {"metrics":{"n":1}}
    monkeypatch.setattr(budget.runner, "execute", changed)
    with pytest.raises(ResearchError, match="BATCH_CHANGED"):
        asyncio.run(budget.run_research(root, **run))


def test_cancelled_attempt_is_charged(job, monkeypatch):
    root, _, run = job
    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError
    monkeypatch.setattr(budget.runner, "execute", cancelled)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["attempts"] == 1


def test_real_equity_intersections_are_local_only(tmp_path):
    import os
    from tools.research_fixture import publish

    image = os.getenv("QUANTPACT_TEST_IMAGE")
    if not image:
        pytest.skip("requires local research image")
    root = tmp_path / "market"
    data = publish(root)
    grant = budget.start(root, image, allow_equity=True)
    run_id = grant["run_id"]
    snap = budget.prepare(root, run_id=run_id, dataset="equity_daily", observations=20,
                          as_of=max(data["days"]), batch_digest=data["digest"])
    assert snap["missing_dates"] == ["2026-12-09"]
    code = """
from collections import defaultdict
days = defaultdict(dict)
for row in rows:
    days[row['date']][row['member']] = row
def compare(a, b):
    shared = a.keys() & b.keys()
    def totals(d):
        return sum(d[k]['amount'] for k in shared), sum(d[k]['close']>d[k]['pre_close'] for k in shared)
    v0, u0 = totals(a)
    v1, u1 = totals(b)
    return v1 > v0 and u1 < u0, u1-u0
dates = sorted(days)
pairs = [compare(days[a], days[b]) for a,b in zip(dates, dates[1:])]
events = [i+1 for i, pair in enumerate(pairs) if pair[0]]
changes = [pairs[i][1] for i in events if i<len(pairs)]
result = dict(metrics=dict(events=len(events), observed=len(changes),
                           rises=sum(x>0 for x in changes), falls=sum(x<0 for x in changes),
                           flat=changes.count(0)), dates=[dates[i] for i in events])
"""
    response = asyncio.run(budget.run_research(root, run_id=run_id, dataset_id=snap["dataset_id"],
                            question="交集复核", methodology="逐对取交集，下一对重新取交集", code=code))
    assert response["local_only"] and "result" not in response
    path = root.parent / "research" / run_id / "attempt-01" / "result.json"
    saved = json.loads(path.read_text())["result"]
    assert saved["metrics"] == dict(events=7, observed=7, rises=2, falls=2, flat=3)
    assert saved["dates"] == ["2026-11-25","2026-11-30","2026-12-03","2026-12-08",
                              "2026-12-14","2026-12-15","2026-12-21"]


def test_real_recover_after_controller_exit(tmp_path):
    import os
    import subprocess
    import sys
    import time
    from tools.research_fixture import publish

    image = os.getenv("QUANTPACT_TEST_IMAGE")
    if not image:
        pytest.skip("requires local research image")
    root = tmp_path / "market"
    data = publish(root)
    grant = budget.start(root, image)
    rid = grant["run_id"]
    snap = budget.prepare(root, run_id=rid, dataset="market_daily_summary", observations=20,
                          as_of=max(data["days"]), batch_digest=data["digest"])
    script = """
from pathlib import Path
import sys, asyncio
from quantpact.research_budget import run_research
asyncio.run(run_research(Path(sys.argv[1]), run_id=sys.argv[2], dataset_id=sys.argv[3],
    question='Crash', methodology='Wait', code='import time; time.sleep(45)'))
"""
    folder = tmp_path / "research" / rid
    proc = subprocess.Popen([sys.executable, "-I", "-c", script, str(root), rid, snap["dataset_id"]])
    try:
        for _ in range(60):
            time.sleep(.15)
            name = json.loads((folder / "budget.json").read_bytes())["pending"]
            if name and subprocess.check_output(["docker", "ps", "-q", "--filter", "name="+name]).strip():
                break
        else:
            pytest.fail("child never reached execution")
    finally:
        proc.kill()
        proc.wait(timeout=5)
        assert budget.current(root)["seconds_left"] == 240
        asyncio.run(budget.close(root))
    assert not subprocess.check_output(["docker", "ps", "-aq", "--filter", "name="+name]).strip()
    assert json.loads((folder/"attempt-01"/"result.json").read_text())["error"] == "INTERRUPTED"


def test_cleanup_failure_keeps_reservation_until_recovered(job, monkeypatch):
    root, _, run = job
    async def failed(*args, **kwargs):
        raise ResearchError("CLEANUP_FAILED")
    monkeypatch.setattr(budget.runner, "execute", failed)
    monkeypatch.setattr(budget.runner, "cleanup", failed)
    for _ in range(2):
        with pytest.raises(ResearchError, match="CLEANUP_FAILED"):
            asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["attempts"] == 1
    assert budget.current(root)["seconds_left"] == 240
    with pytest.raises(ResearchError, match="CLEANUP_FAILED"):
        budget.start(root, IMAGE)
    async def recovered(name):
        assert budget.runner.NAME.fullmatch(name)
    monkeypatch.setattr(budget.runner, "cleanup", recovered)
    asyncio.run(budget.close(root))
    assert budget.current(root) is None


def test_crash_during_attempt_setup_preserves_accounting(job, monkeypatch):
    root, _, run = job
    write = budget._write_json
    def fail(path, obj):
        if path.name == "input.json":
            raise OSError("no space")
        write(path, obj)
    monkeypatch.setattr(budget, "_write_json", fail)
    with pytest.raises(OSError):
        asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["attempts"] == 1
    assert budget.current(root)["seconds_left"] == 240
    monkeypatch.setattr(budget, "_write_json", write)
    async def cleanup(name):
        pass
    async def success(*args, **kwargs):
        return {"metrics": {"n": 1}}
    monkeypatch.setattr(budget.runner, "cleanup", cleanup)
    monkeypatch.setattr(budget.runner, "execute", success)
    assert asyncio.run(budget.run_research(root, **run))["attempt"] == 2


def test_replay_plan_preserves_equity_and_every_replay(job, monkeypatch):
    from quantpact.research_verify import verify_research

    root, args, run = job
    grant = budget.start(root, IMAGE, allow_equity=True, plan_replays=True)
    run_id = args["run_id"] = run["run_id"] = grant["run_id"]
    run["dataset_id"] = budget.prepare(root, **args)["dataset_id"]
    clock = [0]
    limits = []
    monkeypatch.setattr(budget, "monotonic", lambda: clock[0])

    async def execute(image, snapshot, code, seconds, **kw):
        limits.append(seconds)
        clock[0] += 5
        return {"metrics": {"n": 1}}

    monkeypatch.setattr(budget.runner, "execute", execute)
    assert grant["plan"]["summary_slots"] == 4
    for i in range(4):
        res = asyncio.run(budget.run_research(root, **run))
        assert res["plan"]["summary_slots"] == 3 - i
        assert res["plan"]["pending_replays"] == list(range(1, i + 2))
        assert budget.current(root)["plan"] == res["plan"]
    assert res["plan"]["equity_slots"] == 1
    with pytest.raises(ResearchError, match="REPLAY_RESERVED"):
        asyncio.run(budget.run_research(root, **run))
    assert len(limits) == 4 and budget.current(root)["attempts"] == 4
    args["dataset"] = "equity_daily"
    run["dataset_id"] = budget.prepare(root, **args)["dataset_id"]
    res = asyncio.run(budget.run_research(root, **run))
    assert res["local_only"] and "result" not in res
    assert res["plan"]["equity_slots"] == 0
    assert 0 < res["plan"]["reserved_seconds"] <= res["seconds_left"]
    with pytest.raises(ResearchError, match="REPLAY_RESERVED"):
        asyncio.run(budget.run_research(root, **run))
    for n in range(1, 6):
        result = asyncio.run(verify_research(root, run_id=run_id, attempt=n, replay=True))
        assert result["status"] == "matched"
        assert result["plan"]["pending_replays"] == list(range(n + 1, 6))
        if n == 1:
            with pytest.raises(ResearchError, match="REPLAY_RESERVED"):
                asyncio.run(verify_research(root, run_id=run_id, attempt=1, replay=True))
    assert len(limits) == 10 and max(limits) <= 60
    assert result["attempts"] == 10 and result["seconds_left"] == 250
    assert result["plan"]["reserved_seconds"] == 0


def test_replay_plan_debits_failure_and_keeps_pending_on_mismatch(job, monkeypatch):
    from quantpact.research_verify import verify_research

    root, args, run = job
    grant = budget.start(root, IMAGE, plan_replays=True)
    args["run_id"] = run["run_id"] = grant["run_id"]
    run["dataset_id"] = budget.prepare(root, **args)["dataset_id"]
    answers = iter([None, 3, 4, 3])

    async def execute(*args, **kwargs):
        n = next(answers)
        if not n:
            raise ResearchError("TIME_LIMIT")
        return {"metrics": {"n": n}}

    monkeypatch.setattr(budget.runner, "execute", execute)
    assert grant["plan"]["summary_slots"] == 5
    with pytest.raises(ResearchError, match="TIME_LIMIT"):
        asyncio.run(budget.run_research(root, **run))
    assert budget.current(root)["seconds_left"] == 240
    assert budget.current(root)["plan"]["summary_slots"] == 4
    original = asyncio.run(budget.run_research(root, **run))
    assert original["plan"]["pending_replays"] == [2]
    with pytest.raises(ResearchError, match="REPLAY_MISMATCH"):
        asyncio.run(verify_research(root, run_id=grant["run_id"], attempt=2, replay=True))
    assert budget.current(root)["plan"]["pending_replays"] == [2]
    verified = asyncio.run(verify_research(root, run_id=grant["run_id"], attempt=2, replay=True))
    assert verified["plan"]["pending_replays"] == []
    assert verified["attempts"] == 4


def test_reservation_recovers_completed_original_after_interrupted_settlement(job, monkeypatch):
    root, args, run = job
    grant = budget.start(root, IMAGE, plan_replays=True)
    args["run_id"] = run["run_id"] = grant["run_id"]
    run["dataset_id"] = budget.prepare(root, **args)["dataset_id"]

    async def execute(*args, **kwargs):
        return {"metrics": {"n": 1}}

    async def cleanup(*args):
        pass

    write = budget._write_json

    def interrupted(path, value):
        if path.name == "budget.json" and value["pending"] is None:
            raise SystemExit
        write(path, value)

    monkeypatch.setattr(budget.runner, "execute", execute)
    monkeypatch.setattr(budget.runner, "cleanup", cleanup)
    monkeypatch.setattr(budget, "_write_json", interrupted)
    with pytest.raises(SystemExit):
        asyncio.run(budget.run_research(root, **run))
    monkeypatch.setattr(budget, "_write_json", write)
    result = asyncio.run(budget.run_research(root, **run))
    assert result["plan"]["pending_replays"] == [1, 2]
    assert result["plan"]["reserved_seconds"] == 120
