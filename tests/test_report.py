from dataclasses import replace
from pathlib import Path

import pytest

from quantpact.report import Fact, Request, COUNTS
from quantpact.report import build_report
from quantpact.snapshot import Release

RELEASE = Release(Path("test"), "hash")


def rows(values=(5, 2, 2, 1, 4, 2)):
    return [Fact(Request("2026-12-16", "WATCH01", name, RELEASE),
                 "OK" if v is not None else "NOT_READY", v)
            for name, v in zip(COUNTS, values, strict=True)]


def test_percentages():
    report = build_report(rows(), RELEASE)
    assert (report.advance, report.ma20) == (40.0, 50.0)
    empty = build_report(rows((0, 0, 0, 0, 0, 0)), RELEASE)
    assert empty.advance is empty.ma20 is None
    partial = build_report(rows((5, 2, 2, 1, None, None)), RELEASE)
    assert partial.advance == 40 and partial.ma20 is None and not partial.complete


@pytest.mark.parametrize("values", [(5,2,2,2,4,2), (5,2,2,1,6,2), (5,2,2,1,4,5)])
def test_reject_inconsistent_results(values):
    with pytest.raises(ValueError):
        build_report(rows(values), RELEASE)


def test_mixed_request_rejected():
    facts = rows()
    for override in [{"day": "2026-12-15"}, {"pool": "other"}, {"release": Release(Path("y"), "y")}]:
        bad = replace(facts[0], request=replace(facts[0].request, **override))
        with pytest.raises(ValueError):
            build_report([bad, *facts[1:]], RELEASE)
