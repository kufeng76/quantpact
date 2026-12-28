import runpy
from pathlib import Path
import pytest

gate = runpy.run_path(str(Path(__file__).parents[1] / "tools/r20_gate.py"))


def test_reject_mixed_runs():
    with pytest.raises(ValueError):
        gate["pair"]({"run": "a"}, {"run": "b"})


@pytest.mark.parametrize(
    "index,value", [(1, 4), (0, -1), (0, float("nan")), (0, float("inf"))]
)
def test_no_missing_or_duplicate_samples(index, value):
    rows = [[i, 10] for i in range(55)]
    rows[0] = [index, value]
    with pytest.raises(ValueError):
        gate["stats"](rows)
    with pytest.raises(ValueError):
        gate["stats"](rows[1:])


def test_gate_boundaries():
    assert gate["stats"]([[i, i + 1] for i in range(55)]) == [30.5, 53]
    assert gate["passed"]("boards", [(1, 0.7, 70)] * 3)
    assert not gate["passed"]("boards", [(1, 1, 100)] * 3)
    assert not gate["passed"]("invalid", [(1, 0.5, 101)] * 3)
    assert not gate["passed"]("board", [(1.06, 1, 80)] * 3)


def test_missing_gate_never_passes(tmp_path):
    with pytest.raises((ValueError, OSError)):
        gate["verify"](tmp_path)


def test_failed_report_cannot_be_relabelled():
    groups = {f"G{i}": {"passed": True} for i in range(1, 9)}
    groups["G5"]["passed"] = False
    assert gate["decision"](groups) == "fail"
    del groups["G5"]
    with pytest.raises(ValueError):
        gate["decision"](groups)


def test_version_adoption_baseline():
    before = {
        str(n): [60, 61, 59] if n != 500 else [120, 120, 120] for n in (20, 100, 500)
    }
    assert not gate["adopt"](before, dict(before, **{"500": [91] * 3}))
    assert gate["adopt"](before, dict(before, **{"500": [90] * 3}))
    assert not gate["adopt"](before, dict(before, **{"20": [67] * 3, "500": [80] * 3}))


def test_reject_duplicate_test_identity():
    with pytest.raises(ValueError):
        gate["identities"](["a", "b"], ["a", "a"])
