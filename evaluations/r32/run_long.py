"""Run all frozen G workloads against an operator-specified isolated test image."""
import asyncio
from copy import deepcopy
import json
import os
from time import perf_counter

from quantpact import history_demo as demo, history_fixture
from quantpact.common import checksum
from quantpact.research_api import ResearchError
from .long_reference import recalculate


def verify(report):
    source = history_fixture.snapshot(report["tier"])
    if report["snapshot"] != checksum(source) or not report["synthetic"] or report["verified_real_ranges"]:
        raise ValueError("invalid snapshot")
    for name, (summary, details) in recalculate(source["rows"]).items():
        study = report["studies"][name]
        if study["summary"] != summary or study["audit"] != checksum(details):
            raise ValueError("independent mismatch: "+name)
        if len(study["runs"]) != 2 or study["runs"][0]["program"] != study["runs"][1]["program"]:
            raise ValueError("missing replay")


async def recovery(image, quick):
    clean = history_fixture.snapshot("quick")["rows"]
    bad = deepcopy(clean)
    row = [d for d in bad if d["assets"]][6]
    row["assets"][0][3:6] = [None, None, None]
    observed, trace = await demo._attempt(image, bad, "events")
    if observed["audit"] != quick["studies"]["events"]["audit"]:
        raise ValueError("closing observations changed")
    started = perf_counter()
    try:
        await demo._attempt(image, bad, "portfolio")
    except ResearchError as error:
        if error.code != "PROGRAM_FAILED":
            raise
    else:
        raise ValueError("execution required missing evidence")
    failed = round(perf_counter()-started, 4)
    restored, rerun = await demo._attempt(image, clean, "portfolio")
    original = quick["studies"]["portfolio"]
    if restored["audit"] != original["audit"] or restored["summary"] != original["summary"]:
        raise ValueError("recovery lost the original result")
    return dict(day=row["date"], slot=0, removed=["opening", "buy", "sell"], rows_digest=checksum(bad),
                observation=trace, failure="PROGRAM_FAILED", failure_seconds=failed,
                restored=rerun, restored_audit=restored["audit"])


async def run(image):
    reports = {}
    for tier in history_fixture.PROFILES:
        report = await demo.run(image, tier)
        verify(report)
        reports[tier] = report
    return dict(profiles=reports, recovery=await recovery(image, reports["quick"]))


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(os.environ["QUANTPACT_TEST_IMAGE"])), indent=2, sort_keys=True))
