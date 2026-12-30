import asyncio
import json
import os
from fractions import Fraction

import pytest

from quantpact import market, market_store, mcp_tools, research_budget as budget, research_runs
from runner import quantpact_sdk as q
from test_research_runs import fake_runner, setup_run

IMAGE = os.getenv("QUANTPACT_TEST_IMAGE")
DESIGN = dict(fields=["date", "turnover"], sample="当期有下一期的观测", control="全部可比期",
              selection="before", lookback=1, signal_end=0, horizon=1, inference="descriptive",
              dates_role="events", falsifier="触发组和对照组没有差异")
ROWS = [dict(date=f"2026-01-0{day}", x=day) for day in [1, 2, 5, 6]]


def call(root, name, error=None, **kwargs):
    r = asyncio.run(mcp_tools.call(root, name, kwargs))
    obj = r.structuredContent
    if error:
        assert r.isError and obj["error"]["code"] == error, obj
    else:
        assert not r.isError, obj
    return obj


def test_observed_closes_members_and_missing_history():
    panel = [ROWS[0], ROWS[1], ROWS[1], *ROWS[2:]]
    assert q.asof(panel, "2026-01-02", 1) == (ROWS[1], ROWS[1])
    assert q.asof(panel, "2026-01-02") == tuple(panel[:3])
    with pytest.raises(TypeError):
        q.asof(panel, "2026-01-02")[0]["x"] = 9
    for day, n in [("2026-01-03", 1), ("2026-01-02", 3), ("2026-01-02", True)]:
        with pytest.raises(ValueError):
            q.asof(panel, day, n)
    with pytest.raises(ValueError):
        q.windows(panel, lambda h: True)
    with pytest.raises(ValueError):
        q.windows(ROWS[::-1], lambda h: True)


def test_windows_and_matched_control():
    sample = q.windows(ROWS, lambda h: h[-1]["x"] % 2 == 0, lookback=2)
    assert [w.event for w in sample] == [True, False, True]
    assert sample[-1].future is None
    assert q.groups(sample, lambda w: w.event)[False] == (sample[1],)
    b = q.baseline(sample, lambda w: Fraction(w.future[0]["x"], w.history[-1]["x"]))
    assert b["event"]["mean"] == Fraction(5, 2)
    assert b["other"]["median"] == Fraction(6, 5)
    assert b["all"]["n"] == 2 and b["missing"] == 1
    assert q.baseline(sample[-1:], lambda w: 1)["event"] == {"n": 0}
    assert q.windows(ROWS, lambda h: False, horizon=0)[-1].future == ()


def test_refuse_before_spending(tmp_path):
    root, args, _ = setup_run(tmp_path)
    for change, error in [({"fields": ["close"]}, "DATASET_DENIED"), ({"signal_end": 1}, "INVALID_ARGUMENTS"),
                          ({"horizon": 20}, "INVALID_ARGUMENTS"), ({"inference": "causal"}, "INVALID_ARGUMENTS")]:
        call(root, "run_research", error, **args, design=dict(DESIGN, **change))
    status = call(root, "describe_dataset", dataset="market_daily_summary")
    call(root, "prepare_dataset", "DATASET_DENIED", dataset="equity_daily", observations=1,
         run_id=args["run_id"], batch_digest=status["batch_digest"], as_of=status["as_of"])
    assert budget.current(root)["attempts"] == 0


def test_crosscheck_and_changed_batch(tmp_path, monkeypatch):
    root, args, folder = setup_run(tmp_path)
    args.update(design=dict(DESIGN, dates_role="none"))
    target = dict(run_id=args["run_id"], attempt=1)
    for i, value in enumerate([20, 20, 19]):
        fake_runner(monkeypatch, value)
        call(root, "run_research", **dict(args, code=args["code"] + " "*i))
        call(root, "verify_research", **dict(target, attempt=i*2+1), replay=True)
    call(root, "verify_research", "INVALID_ARGUMENTS", **target, reference_attempt=2)
    assert call(root, "verify_research", **target, reference_attempt=3)["comparison"]["same_output"]
    diff = call(root, "verify_research", **target, reference_attempt=5)
    assert diff["comparison"]["first_difference"] == "metrics.n"
    assert diff["method_review"]["status"] == "review_required"
    assert research_runs.read(folder, 2).request["design"] == args["design"]
    fake_runner(monkeypatch, 3)
    call(root, "verify_research", "REPLAY_MISMATCH", **target, replay=True)
    call(root, "verify_research", "REPLAY_MISMATCH", **target, reference_attempt=3)
    data, _ = market_store.load_verified(root)
    market.publish(root, dict(data, fetched="2026-12-23T16:15"))
    call(root, "verify_research", "BATCH_CHANGED", **target)


def test_bad_denominator_and_exhaustion(tmp_path, monkeypatch):
    root, args, _ = setup_run(tmp_path)

    async def execute(*a, **kw):
        return dict(metrics=dict(events=1, observed=1), dates=["2026-12-22"])

    monkeypatch.setattr(budget.runner, "execute", execute)
    call(root, "run_research", **args, design=DESIGN)
    for _ in range(9):
        r = call(root, "verify_research", run_id=args["run_id"], attempt=1, replay=True)
        assert r["method_review"]["issues"] == ["observed"]
        assert r["audit"]["status"] == "inconsistent"
    call(root, "run_research", "BUDGET_EXHAUSTED", **args, design=DESIGN)


@pytest.mark.skipif(not IMAGE, reason="requires research image")
def test_future_selection_is_repeatable_but_not_verified(tmp_path):
    root, args, folder = setup_run(tmp_path, IMAGE, synthetic=True, allow_reader_draft=True)
    info = call(root, "describe_dataset", dataset="market_daily_summary", include_runtime=True)
    assert info["sdk"] == "1"
    args.update(question="当期成交较高，下一期更可能放量吗？", design=DESIGN, code="""
import quantpact_sdk as q
# Deliberately wrong: use the next close to pick this close.
w = q.windows(rows, lambda h: True)
d = [x.history[-1]['date'] for x in w if x.future and x.future[0]['turnover'] > x.history[-1]['turnover']]
result = dict(metrics=dict(events=len(d), observed=len(d)), dates=d)
""")
    call(root, "run_research", **args)
    target = dict(run_id=args["run_id"], attempt=1)
    r = call(root, "verify_research", **target, replay=True)
    assert r["status"] == "matched" and r["sdk"] == "1"
    assert r["method_review"]["status"] == r["audit"]["status"] == "review_required"
    assert "Alice" not in json.dumps(r)
    call(root, "generate_research_report", "INSUFFICIENT_EVIDENCE", **target, reader_draft=True)
    call(root, "generate_research_report", **target)
    assert "方法待独立复核" in (folder / "report.md").read_text()
    assert not (folder / "reader-draft.md").exists()


@pytest.mark.skipif(not IMAGE, reason="requires research image")
def test_real_independent_algorithms_and_tail(tmp_path):
    root, args, _ = setup_run(tmp_path, IMAGE, synthetic=True, plan_replays=True)
    assert call(root, "describe_dataset", dataset="market_daily_summary", include_runtime=True)["sdk"] == "1"
    args.update(question="放量之后下一期成交额比当期高多少，未放量组怎样？",
                design=dict(DESIGN, lookback=2, sample="全部相邻观测，末期无后续不计变化", control="未放量组"))
    programs = ["""
import quantpact_sdk as q
s = q.asof(rows, rows[-1]["date"])
w = q.windows(s, lambda h: h[-1]["turnover"] > h[0]["turnover"], lookback=2)
d = [x.history[-1]["date"] for x in w if x.event]
b = q.baseline(w, lambda x: x.future[0]["turnover"] - x.history[-1]["turnover"])
result = dict(metrics=dict(events=len(d), observed=b["event"]["n"], mean=float(b["event"]["mean"]),
                           value=float(b["other"]["mean"])), dates=d)
""", """
v = [r["turnover"] for r in rows]
diff = [b-a for a,b in zip(v, v[1:])]
d = [r["date"] for r,delta in zip(rows[1:],diff) if delta>0]
a = [y for x,y in zip(diff, diff[1:]) if x>0]
b = [y for x,y in zip(diff, diff[1:]) if x<=0]
result = dict(metrics=dict(events=len(d), observed=len(a), mean=float(sum(a)/len(a)),
                           value=float(sum(b)/len(b))), dates=d)
"""]
    for program in programs:
        r = call(root, "run_research", **dict(args, code=program))
        proof = call(root, "verify_research", run_id=args["run_id"], attempt=r["attempt"], replay=True)
        assert proof["method_review"]["issues"] == []
        assert proof["method_review"]["observed"] == proof["method_review"]["events"] - 1
    reply = call(root, "verify_research", run_id=args["run_id"], attempt=1, reference_attempt=3)
    assert reply["comparison"]["same_output"] and reply["attempts"] == 4
    assert reply["audit"]["status"] == "review_required"


def test_dedicated_daily_grant_cannot_be_used_by_research_mcp(tmp_path, monkeypatch):
    from quantpact.local_io import _write_json

    root, args, folder = setup_run(tmp_path)
    fake_runner(monkeypatch)
    grant = budget.current(root)
    rid = args["run_id"]
    _write_json(folder.parent / "daily-jobs.json", {"one": dict(run_id=rid, owned=True)})
    error = "RESEARCH_OWNED"
    call(root, "describe_dataset", error, dataset="market_daily_summary", include_runtime=True)
    call(root, "prepare_dataset", error, run_id=rid, as_of="2026-12-22", batch_digest=grant["batch_digest"],
         dataset="market_daily_summary", observations=2)
    call(root, "run_research", error, **args, design=DESIGN)
    call(root, "verify_research", error, run_id=rid, attempt=1, replay=True)
    call(root, "verify_research", error, run_id=rid, attempt=1, reference_attempt=2)
    call(root, "generate_research_report", error, run_id=rid, attempt=1)
    assert budget.current(root) == grant and not list(folder.glob("attempt-*"))


def test_new_design_upgrades_evidence_before_execution(tmp_path, monkeypatch):
    from quantpact.local_io import _write_json

    root, args, folder = setup_run(tmp_path)
    fake_runner(monkeypatch)
    call(root, "run_research", **args)
    assert research_runs.manifest(folder)["schema_version"] == 1
    call(root, "run_research", **args, design=dict(DESIGN, dates_role="none"))
    index = research_runs.manifest(folder)
    assert index["schema_version"] == 2
    assert research_runs.read(folder, 1).request.get("design") is None
    _write_json(folder / "manifest.json", dict(index, schema_version=1))
    call(root, "verify_research", "EVIDENCE_CHANGED", run_id=args["run_id"], attempt=2)
    _write_json(folder / "manifest.json", index)
    assert call(root, "verify_research", run_id=args["run_id"], attempt=2, replay=True)["status"] == "matched"
