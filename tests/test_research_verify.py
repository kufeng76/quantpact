import asyncio
import json
import os

import pytest

from quantpact import research_budget as budget, research_verify as verify, research_runs as runs
from quantpact.research_api import ResearchError
from test_research_runs import fake_runner, setup_run


def check(root, args, replay=False, attempt=1):
    return asyncio.run(verify.verify_research(root, run_id=args["run_id"], attempt=attempt, replay=replay))


@pytest.fixture
def job(tmp_path, monkeypatch):
    fake_runner(monkeypatch)
    root, args, folder = setup_run(tmp_path)
    asyncio.run(budget.run_research(root, **args))
    return root, args, folder


@pytest.mark.parametrize("name", ["analysis.py", "environment.json", "result.json", "input.json", "snapshot"])
def test_corrupt_evidence_is_not_executed(job, name):
    root, args, folder = job
    file = folder/(args["dataset_id"]+".json") if name == "snapshot" else folder/"attempt-01"/name
    file.chmod(0o600)
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(runs.EvidenceError) as err:
        check(root, args, True)
    assert err.value.component == name
    assert budget.current(root)["attempts"] == 1


def test_pure_check_replay_and_exhaustion(job, monkeypatch):
    root, args, folder = job
    assert check(root, args)["status"] == "intact"
    assert budget.current(root)["attempts"] == 1
    assert check(root, args, True)["status"] == "matched"
    assert runs.read(folder, 2).request["replay_of"] == 1
    original = (folder/"attempt-01"/"result.json").read_bytes()
    fake_runner(monkeypatch, 21)
    with pytest.raises(verify.ReplayMismatch) as err:
        check(root, args, True)
    assert err.value.component == "metrics.n"
    assert (folder/"attempt-01"/"result.json").read_bytes() == original
    assert json.loads((folder/"attempt-01"/"verification.json").read_text())["status"] == "mismatch"
    fake_runner(monkeypatch)
    for _ in range(7):
        check(root, args, True)
    with pytest.raises(ResearchError, match="BUDGET_EXHAUSTED"):
        check(root, args, True)
    assert check(root, args)["status"] == "intact"
    assert budget.current(root)["attempts"] == 10


@pytest.mark.parametrize("other,key", [
    ({"metrics":{"n":2.0},"dates":["a"]}, "metrics.n"),
    ({"metrics":{"n":2,"up":0},"dates":["a"]}, "metrics.up"),
    ({"metrics":{"n":2},"dates":["b"]}, "dates[0]"),
    ({"metrics":{"n":2},"dates":[]}, "dates[0]"),
    ({"metrics":{"n":2}}, "dates"),
])
def test_first_difference(other, key):
    assert verify.first_difference({"metrics":{"n":2},"dates":["a"]}, other) == key


def test_wrong_grant_or_changed_environment(job):
    root, args, folder = job
    with pytest.raises(ResearchError, match="RESEARCH_REQUIRED"):
        check(root, dict(args,run_id="f"*24), True)
    path = folder/"budget.json"
    path.write_text(json.dumps(dict(json.loads(path.read_bytes()), image="sha256:"+"b"*64)))
    with pytest.raises(ResearchError, match="ENVIRONMENT_UNAVAILABLE"):
        check(root, args, True)
    assert budget.current(root)["attempts"] == 1


def test_equity_is_never_returned(tmp_path, monkeypatch):
    fake_runner(monkeypatch, 987654321)
    root, args, folder = setup_run(tmp_path, equity=True)
    asyncio.run(budget.run_research(root, **args))
    reply = check(root, args, True)
    assert reply["local_only"] and "987654321" not in json.dumps(reply) and "result" not in reply


@pytest.mark.skipif(not os.getenv("QUANTPACT_TEST_IMAGE"), reason="needs research image")
def test_real_replay_seeded_and_non_deterministic(tmp_path):
    root, args, folder = setup_run(tmp_path, os.environ["QUANTPACT_TEST_IMAGE"])
    for i, source in enumerate(["random.randrange(10000000)", "secrets.randbits(48)"]):
        args["code"] = "import random, secrets\nresult={'metrics':{'n':"+source+"}}"
        asyncio.run(budget.run_research(root, **args))
        if i == 0:
            assert check(root, args, True)["replay_attempt"] == 2
            assert "numpy" in runs.read(folder, 2).environment["libraries"]
        else:
            with pytest.raises(verify.ReplayMismatch, match="REPLAY_MISMATCH"):
                check(root, args, True, attempt=3)
    assert budget.current(root)["attempts"] == 4
