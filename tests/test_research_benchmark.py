from pathlib import Path
import runpy

import pytest


def tool():
    return runpy.run_path(str(Path(__file__).parents[1] / "tools/benchmark_research.py"))


def test_repeatable_fixture(tmp_path):
    make = tool()["build_batch"]
    batch = make(tmp_path)
    days = batch["days"]
    assert (len(days), sum(map(len, days.values()))) == (24, 120000)
    assert make(tmp_path)["digest"] == batch["digest"]


@pytest.mark.parametrize(
    "status,version,stored,samples",
    [
        (409, 1, 1, [1, 2]),
        (200, 2, 1, [1, 2]),
        (200, 1, None, [1, 2]),
        (200, 1, 1, [1]),
    ],
)
def test_reject_failed_sample(status, version, stored, samples):
    b = tool()
    with pytest.raises(ValueError):
        b["check_save"](status, version, 1, stored)
        b["summarize"](samples, 2)
