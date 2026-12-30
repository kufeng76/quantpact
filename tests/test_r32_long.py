"""Only synthetic data. Independent expectations for the two long-history rehearsals."""
import asyncio
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from evaluations.r32 import run_long
from quantpact import history_demo as demo, history_fixture as fixture, research_runner
from quantpact.common import checksum
from quantpact.history_events import event_summary, high_events
from quantpact.history_panel import sessions, wealth
from quantpact.history_portfolio import compare
from quantpact.research_api import ResearchError

ROOT = Path(__file__).parents[1]/"evaluations/r32"
REPORT = json.loads((ROOT/"long-receipts.json").read_text())
IMAGE = os.getenv("QUANTPACT_TEST_IMAGE")


def series(*prices):
    return [dict(date=str(date(2020,1,1)+timedelta(days=t)),session="open",
                 assets=[["trade",True,p,p,True,True,1,0,None]]) for t,p in enumerate(prices)]


def quick():
    return fixture.snapshot("quick")["rows"]


def test_strict_trigger_overlap_and_exact_recovery():
    rows = series(100, 100, 125, 150, 100, 125, 124, 96)
    events = list(high_events(rows,lookback=1,horizon=3))
    assert [(r[0],*r[2:]) for r in events] == [
        ("2020-01-03",False,"recovered",2000,3),
        ("2020-01-04",True,"unrecovered",3333,None),
        ("2020-01-06",True,"partial",None,None)]
    stats = event_summary(iter(events))
    assert stats["separated"]["events"] == 1 and stats["all"]["complete"] == 2
    assert event_summary([])["all"]["worst_bp"] is None


def test_distribution_changes_units_before_open_without_rewriting_previous_high():
    rows = series(*([1000]*5),1100,1200,590,630,620,580,600)
    rows[7]["assets"][0][6:8] = [2,20]
    assert [v[0] for v in wealth(list(sessions(rows)))] == [1000]*5+[1100,1200,1200,1280,1260,1180,1220]
    events = list(high_events(rows,horizon=4))
    assert events[0][3:] == ("no_drop",0,None)
    assert events[1][3:] == ("unrecovered",166,None)
    out, detail = compare(rows)
    trade = out["leaders"]
    assert detail["leaders"] == [
        ("2020-01-07",0,"buy",10,1201,13), ("2020-01-08",0,"action",10,20,2),
        ("2020-01-12",0,"sell",20,599,12)]
    assert trade["ending"] == 1_000_145 and trade["fees"] == 25 and trade["slippage"] == 30
    zero, _ = compare(rows,fee_bp=0,slip=0)
    assert zero["leaders"]["ending"] == 1_000_200


def test_halt_delay_stale_marks_and_delisting_cash():
    rows = series(*([1000]*5),1100,1200,1300,1300,1300,1300,1400,1400)
    rows[11]["assets"][0] = ["halt",True,None,None,False,False,1,0,None]
    assert list(high_events(rows))[0][3:] == ("gap",None,None)
    account = compare(rows[:-1])[0]["leaders"]
    assert account["stale"] == 1 and account["marked"] == 13000 and account["blocked_sell"] == 1
    assert compare(rows)[1]["leaders"][-1][2:] == ("sell",10,1399,14)
    rows[11]["assets"][0] = ["exit",False,None,None,False,False,1,0,0]
    rows[12]["assets"][0] = ["gone",False,None,None,False,False,1,0,None]
    assert list(high_events(rows))[0][3:] == ("delisted",None,None)
    book = compare(rows)[0]["leaders"]
    assert book["settlements"] == 1 and book["ending"] == 1_000_000-12010-13
    rows[11]["assets"][0][-1] = None
    assert list(high_events(rows))[0][3] == "delisted"
    with pytest.raises(ValueError,match="settlement"):
        compare(rows)


@pytest.mark.parametrize("field",[3,4,5])
def test_missing_execution_evidence_never_authorizes_simulation(field):
    rows = quick()
    original = list(high_events(rows))
    rows[0]["assets"][0][field] = None
    assert list(high_events(rows)) == original
    with pytest.raises(ValueError):
        compare(rows)


def test_decisions_never_use_future_sessions_or_opening_eligibility():
    rows = quick()
    observed = [r for r in rows if r["assets"]]
    cutoff = observed[5]["date"]
    prefix = [d for d in rows if d["date"] <= cutoff]
    out, short = compare(prefix)
    assert out["leaders"]["pending"] == 3 and out["leaders"]["fills"] == 0
    assert short["signals"][0][1][0] == (0,1,2)
    before = list(high_events(prefix))
    observed[6]["assets"][0][1] = False
    observed[6]["assets"][1][2] = 90000
    observed[-1]["assets"][5][2] = 50000
    _, full = compare(rows)
    assert full["signals"][0] == short["signals"][0]
    assert full["leaders"][0][2] == "miss"
    assert full["leaders"][1][4] == observed[6]["assets"][1][3]+1
    assert [r[:3] for r in high_events(rows) if r[0]<=cutoff] == [r[:3] for r in before]
    assert all(r[3] == "partial" for r in before)
    observed[5]["assets"][1][1] = False
    assert 1 not in compare(rows)[1]["signals"][0][1][0]


def test_changed_seed_affects_only_control():
    report, log = compare(quick())
    other, changed = compare(quick(),seed=33)
    assert report["leaders"] == other["leaders"] and log["leaders"] == changed["leaders"]
    assert log["random"] != changed["random"]
    assert (report, log) == compare(quick())


@pytest.mark.parametrize("case",["calendar","unknown","slot","resurrect","quote","member","action"])
def test_bad_history_denied(case):
    rows = quick()
    opens = [d for d in rows if d["assets"]]
    if case=="calendar":
        del rows[3]
    elif case=="unknown":
        rows[1]["session"]="missing"
    elif case=="slot":
        rows[1]["assets"].pop()
    elif case=="resurrect":
        opens[10]["assets"][0] = opens[0]["assets"][0]
    elif case=="quote":
        opens[11]["assets"][1][2] = 100
    elif case=="member":
        rows[1]["assets"][1][1] = None
    else:
        rows[2]["assets"][2][6] = 0
    for study in (lambda x:list(high_events(x)),compare):
        with pytest.raises(ValueError):
            study(rows)


@pytest.mark.parametrize("tier",list(fixture.PROFILES))
def test_rebuild_every_record(tier):
    report = REPORT["profiles"][tier]
    run_long.verify(report)
    assert report["periods"] > 24 and report["snapshot_bytes"] <= demo.MAX_SNAPSHOT
    source = fixture.snapshot(tier)["rows"]
    events = list(high_events(source))
    books, cashflows = compare(source)
    for name, summary, audit in [("portfolio",books,cashflows),("events",event_summary(events),events)]:
        observed = report["studies"][name]
        assert observed["summary"] == summary and observed["audit"] == checksum(audit)
        for record in observed["runs"]:
            assert record["program"] == sha256(demo.program(name).encode()).hexdigest()
            assert record["result_bytes"] <= demo.MAX_RESULT and 0 < record["seconds"] <= demo.TIMEOUT
            assert 0 < record["peak_kib"] <= 2*1024**2
    for category in ("partial","delisted","gap","no_drop","recovered","unrecovered"):
        assert report["studies"]["events"]["summary"]["all"][category] > 0


def test_output_contract_rejects_forged_fields_and_mismatched_counts():
    events = REPORT["profiles"]["quick"]["studies"]["events"]
    good = dict(summary=events["summary"],audit=events["audit"],peak_kib=21800)
    assert demo.checked(json.dumps(good).encode(),"events") == good
    for column, value in [("events",0),("recovered",-1),("worst_bp",10001),("extra",0),("events",True)]:
        bad = deepcopy(good)
        bad["summary"]["all"][column] = value
        with pytest.raises(ResearchError,match="OUTPUT_REJECTED"):
            demo.checked(json.dumps(bad).encode(),"events")
    with pytest.raises(ResearchError,match="OUTPUT_REJECTED"):
        research_runner.checked_output(json.dumps(good).encode(),[])
    with pytest.raises(ResearchError):
        demo.checked(b"x"*(demo.MAX_RESULT+1),"portfolio")


def test_different_replay_and_budget_fail_closed(monkeypatch):
    calls = []
    async def fake(image, rows, study):
        calls.append(1)
        return dict(value=len(calls)),dict(program="same")
    monkeypatch.setattr(demo,"_attempt",fake)
    with pytest.raises(ResearchError,match="INVALID_ARGUMENTS"):
        asyncio.run(demo.run("image","real"))
    with pytest.raises(ResearchError,match="REPLAY_MISMATCH"):
        asyncio.run(demo.run("image","quick"))
    monkeypatch.setattr(demo,"MAX_SNAPSHOT",100)
    with pytest.raises(ResearchError,match="DATASET_DENIED"):
        asyncio.run(demo.run("image","quick"))
    assert len(calls)==2


@pytest.mark.skipif(not IMAGE,reason="requires the pinned local research image")
def test_actual_isolated_replay_and_recovery():
    result = asyncio.run(demo.run(IMAGE,"quick"))
    run_long.verify(result)
    receipt = asyncio.run(run_long.recovery(IMAGE,result))
    assert receipt["failure"] == "PROGRAM_FAILED"
    assert receipt["restored_audit"] == REPORT["recovery"]["restored_audit"]
