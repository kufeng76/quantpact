import runpy
from pathlib import Path
import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"


def test_dynamic_import_edges(tmp_path):
    measure = runpy.run_path(str(TOOLS / "check_imports.py"))["measure"]
    (tmp_path / "a.py").write_text("def f():\n from .b import g\n")
    (tmp_path / "b.py").write_text("from . import c")
    (tmp_path / "c.py").write_text("from quantpact import a")
    assert measure(tmp_path)["groups"] == [["a", "b", "c"]]


def test_replay_rejects_missing_case():
    check = runpy.run_path(str(TOOLS / "replay_r17.py"))["validate"]
    with pytest.raises(ValueError):
        check({}, {})


def test_preflight_records_every_scenario(tmp_path):
    harness = runpy.run_path(str(TOOLS / "replay_r17.py"))
    cases = harness["scenarios"](["2026-01-0" + str(i) for i in range(1, 6)])
    assert len(cases) == 80 and len(set(cases)) == 80
    assert sum(x.endswith("history") for x in cases) == 5
    ledger = tmp_path / "runs.json"
    harness["record"](ledger, dict.fromkeys(cases, "unexecuted"))
    assert len(__import__("json").loads(ledger.read_bytes())) == 80
