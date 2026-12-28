import asyncio
import json

import pytest

from quantpact import research_budget as budget, research_report as report
from quantpact.research_api import ResearchError
from test_research_runs import setup_run
from test_research_verify import check

EVENT = dict(metrics=dict(count=8, observed=7, rises=2, falls=3, flat=2, pairs=19,
                          increased=2, decreased=1, unchanged=16),
             dates=["2026-11-25","2026-11-30","2026-12-03","2026-12-08",
                    "2026-12-14","2026-12-15","2026-12-21","2026-12-22"])


def job(tmp_path, monkeypatch, value=EVENT, allow=True, equity=False):
    async def execute(*args, **kwargs):
        return value
    monkeypatch.setattr(budget.runner, "execute", execute)
    root, args, folder = setup_run(tmp_path, allow_reader_draft=allow, synthetic=True, equity=equity)
    asyncio.run(budget.run_research(root, **args))
    return root, args, folder


def generate(root, args, draft=True):
    return report.generate(root, run_id=args["run_id"], attempt=1, reader_draft=draft)


def test_distinct_reports_no_private_text_or_internal_ids(tmp_path, monkeypatch):
    root, args, folder = job(tmp_path, monkeypatch)
    with pytest.raises(ResearchError, match="REPLAY_REQUIRED"):
        generate(root, args)
    reply = check(root, args, True)
    assert reply["audit"]["status"] == "corroborated"
    result = generate(root, args)
    assert generate(root, args) == result and budget.current(root)["attempts"] == 2
    private = (folder/"report.md").read_text()
    reader = (folder/"reader-draft.md").read_text()
    for token in (args["run_id"], args["dataset_id"], "Alice", "/private/token", "analysis.py",
                  reply["batch_digest"]):
        assert token in private and token not in reader and token not in json.dumps(result,ensure_ascii=False)
    assert result["draft"] == reader
    assert "2/7" in reader and "2026-12-04" in reader
    assert "前视" in private and "指数涨跌" in private
    assert reader.index("合成") < reader.index("19 对")
    assert "合成" in reader and "人工" in reader and "2026-12-09" in reader
    assert "7 次" in reader and "2 次" in reader and "3 次" in reader
    assert "2026-12-22" in reader and "发布" in reader
    assert private == (folder/"attempt-01"/"report.md").read_text()
    assert reader == (folder/"attempt-01"/"reader-draft.md").read_text()
    (folder/"attempt-02"/"analysis.py").write_text("secret")
    with pytest.raises(ResearchError, match="EVIDENCE_CHANGED"):
        generate(root,args)


def test_reader_authorization_is_independent(tmp_path, monkeypatch):
    root, args, folder = job(tmp_path, monkeypatch, allow=False)
    check(root,args,True)
    assert "draft" not in generate(root, args, False)
    with pytest.raises(ResearchError, match="DRAFT_DENIED"):
        generate(root,args)
    assert not (folder/"reader-draft.md").exists()


@pytest.mark.parametrize("bad", [
    dict(EVENT, metrics=dict(EVENT["metrics"], observed=8)),
    dict(EVENT, metrics=dict(EVENT["metrics"], rises=3, flat=1)),
    dict(EVENT, dates=EVENT["dates"][:-1]),
    dict(EVENT, metrics=dict(EVENT["metrics"], value=987654321)),
])
def test_repeatable_does_not_mean_supported(tmp_path, monkeypatch, bad):
    root, args, folder = job(tmp_path, monkeypatch, bad)
    reply = check(root,args,True)
    assert reply["status"] == "matched" and reply["audit"]["status"] != "corroborated"
    with pytest.raises(ResearchError, match="INSUFFICIENT_EVIDENCE"):
        generate(root,args)
    assert not (folder/"reader-draft.md").exists()


def test_equity_no_projection_even_with_draft_grant(tmp_path, monkeypatch):
    root, args, folder = job(tmp_path, monkeypatch, equity=True)
    reply = check(root,args,True)
    assert "audit" not in reply
    assert "result" not in generate(root, args, False)
    with pytest.raises(ResearchError, match="DRAFT_DENIED"):
        generate(root,args)


@pytest.mark.parametrize("metrics,days,topic", [
    (dict(count=11, max=4), None, "majority"),
    (dict(count=4), [3, 7, 10, 16], "both_up"),
    (dict(min=.2, max=.8), [9], "breadth_range"),
    (dict(median=15.5, count=10), [10,11,12,14,15,16,17,18,19,20], "turnover_median"),
])
def test_other_stage_c_results_use_independent_facts(tmp_path, monkeypatch, metrics, days, topic):
    value = dict(metrics=metrics)
    root, args, folder = job(tmp_path, monkeypatch, value)
    if days:
        snapshot = folder / (args["dataset_id"] + ".json")
        dates = json.loads(snapshot.read_text())["manifest"]["dates"]
        value["dates"] = [dates[i-1] for i in days]
        asyncio.run(budget.run_research(root, **args))
        number = 2
    else:
        number = 1
    reply = check(root, args, True, number)
    assert reply["audit"]["topic"] == topic
    out = report.generate(root, run_id=args["run_id"], attempt=number, reader_draft=True)
    assert out["published"] is False and "私人" not in out["draft"]


def test_status_forgery_does_not_authorize_report(tmp_path, monkeypatch):
    root, args, folder = job(tmp_path, monkeypatch)
    (folder/"attempt-01"/"verification.json").write_text('{"status":"matched"}')
    with pytest.raises(ResearchError, match="REPLAY_REQUIRED"):
        generate(root,args)
    assert not (folder/"reader-draft.md").exists()


def test_unilateral_edit_of_active_grant_cannot_authorize_draft(tmp_path, monkeypatch):
    root, args, folder = job(tmp_path, monkeypatch, allow=False)
    assert budget.current(root)["allow_reader_draft"] is False
    check(root, args, True)
    state = folder / "budget.json"
    state.write_text(json.dumps(dict(json.loads(state.read_text()), allow_reader_draft=True)))
    with pytest.raises(ResearchError, match="DRAFT_DENIED"):
        generate(root, args)
    assert not (folder / "reader-draft.md").exists()
