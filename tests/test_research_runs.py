import asyncio
import json
import shutil

import pytest

from quantpact import research_budget as budget, research_runs as runs
from quantpact.research_api import ResearchError
from tools.research_fixture import publish


def setup_run(tmp_path, image="sha256:"+"a"*64, equity=False, **options):
    root = tmp_path / "market"
    data = publish(root)
    state = budget.start(root, image, allow_equity=equity, **options)
    rid = state["run_id"]
    snap = budget.prepare(root, run_id=rid, dataset="equity_daily" if equity else "market_daily_summary",
                          as_of=max(data["days"]), batch_digest=data["digest"], observations=20)
    args = dict(run_id=rid, dataset_id=snap["dataset_id"], question="私人问题 Alice 持仓",
                methodology="私有笔记 /private/token", code="result={'metrics':{'n':len(rows)}}")
    return root, args, tmp_path / "research" / rid


def fake_runner(monkeypatch, value=20):
    async def execute(*args, **kwargs):
        return {"metrics": {"n": value}}
    monkeypatch.setattr(budget.runner, "execute", execute)


def test_record_and_keep_after_temporary_files_removed(tmp_path, monkeypatch):
    fake_runner(monkeypatch)
    root, args, folder = setup_run(tmp_path)
    for i in range(1, 3):
        asyncio.run(budget.run_research(root, **dict(args, question=f"问题{i}")))
    rid = args["run_id"]
    for name in ("manifest.json", "question.md", "methodology.md", "report.md"):
        assert (folder/name).is_file() and (folder/name).stat().st_mode & 0o077 == 0
    assert "问题1" in (folder/"question.md").read_text() and "问题2" in (folder/"question.md").read_text()
    for i in range(1, 3):
        record = runs.read(folder, i)
        assert record.request["question"] == f"问题{i}"
        assert record.environment["seed"] == 28
        assert record.result["result"]["metrics"]["n"] == 20
        assert (record.path/"verification.json").is_file()
        assert (record.path/"charts").is_dir()
    asyncio.run(budget.close(root))
    saved = budget.retain(root, rid)
    assert budget.retain(root, rid) == saved
    assert len(list(saved.glob("?"*64+".json"))) == 1
    shutil.rmtree(folder)
    shutil.rmtree(root)
    assert runs.read(saved, 1).snapshot["manifest"]["observations"] == 20
    assert runs.read(saved, 2).code == args["code"]


def test_interrupted_run_does_not_certify_partial_files(tmp_path, monkeypatch):
    root, args, folder = setup_run(tmp_path)
    async def crash(*args, **kwargs):
        raise SystemExit
    async def clean(name):
        pass
    monkeypatch.setattr(budget.runner, "execute", crash)
    monkeypatch.setattr(budget.runner, "cleanup", clean)
    with pytest.raises(SystemExit):
        asyncio.run(budget.run_research(root, **args))
    fake_runner(monkeypatch)
    assert asyncio.run(budget.run_research(root, **args))["attempt"] == 2
    assert json.loads((folder/"manifest.json").read_text())["attempts"]["1"]["status"] == "INTERRUPTED"
    with pytest.raises(ResearchError, match="NOT_REPRODUCIBLE"):
        runs.read(folder, 1)
    assert runs.read(folder, 2).request["question"] == args["question"]


def test_no_unchecked_files_in_retention(tmp_path, monkeypatch):
    fake_runner(monkeypatch)
    root, args, folder = setup_run(tmp_path)
    asyncio.run(budget.run_research(root, **args))
    (folder/"attempt-01"/"charts"/"link").symlink_to(folder/"question.md")
    with pytest.raises(ResearchError, match="RESEARCH_BUSY"):
        budget.retain(root, args["run_id"])
    asyncio.run(budget.close(root))
    saved = budget.retain(root, args["run_id"])
    assert not list(saved.rglob("link"))
    assert not list(saved.rglob("members.key"))
    with pytest.raises(ResearchError):
        budget.retain(root, "../escape")
