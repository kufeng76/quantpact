"""Run only packaged synthetic studies under the existing container limits."""
import argparse
import asyncio
from hashlib import sha256
from importlib.resources import files
import json
import re
from time import perf_counter

from . import history_fixture, research_runner as runner
from .common import checksum
from .research_api import ResearchError

STUDIES = ("events", "portfolio")
EVENTS = {"events", "complete", "recovered", "unrecovered", "no_drop", "partial", "gap",
          "delisted", "worst_bp", "total_bp"}
BOOK = {"initial", "cash", "marked", "ending", "held", "stale", "pending", "fills", "fees",
        "slippage", "blocked_buy", "blocked_sell", "settlements", "dividends"}
FOOTER = """
import hashlib, json, resource
result = dict(summary=summary,
    audit=hashlib.sha256(json.dumps(audit, sort_keys=True).encode()).hexdigest(),
    peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
"""


def program(study):
    entry = {"events": "audit = list(high_events(rows))\nsummary = event_summary(audit)",
             "portfolio": f"summary, audit = compare(rows, seed={history_fixture.SEED})"}[study]
    package = files("quantpact")
    return "\n".join([package.joinpath(f"history_{part}.py").read_text(encoding="utf-8")
                      for part in ("panel", study)] + [entry, FOOTER])


def checked(body, study):
    try:
        if len(body) > runner.LIMIT:
            raise ValueError
        out = json.loads(body.decode(), object_pairs_hook=runner._unique)
        if (type(out) is not dict or out.keys() != {"summary", "audit", "peak_kib"}
                or not re.fullmatch("[a-f0-9]{64}", out["audit"]) or type(out["peak_kib"]) is not int
                or not 0 < out["peak_kib"] <= 2*1024**2):
            raise ValueError
        groups, columns = ({"all", "separated"}, EVENTS) if study == "events" else ({"leaders", "random"}, BOOK)
        if out["summary"].keys() != groups:
            raise ValueError
        for row in out["summary"].values():
            if row.keys() != columns:
                raise ValueError
            for k, v in row.items():
                if k == "worst_bp" and v is None and not row["complete"]:
                    continue
                if type(v) is not int or not 0 <= v <= 10**15:
                    raise ValueError
            if study == "events":
                if (row["complete"] != row["recovered"]+row["unrecovered"]+row["no_drop"]
                        or row["events"] != row["complete"]+row["gap"]+row["partial"]+row["delisted"]):
                    raise ValueError
            elif row["ending"] != row["cash"]+row["marked"]:
                raise ValueError
        return out
    except (TypeError, KeyError, ValueError, AttributeError, RecursionError):
        raise ResearchError("OUTPUT_REJECTED") from None


async def _attempt(image, rows, study):
    code = program(study)
    start = perf_counter()
    raw = await runner._isolated(image, rows, code, 60)
    out = checked(raw, study)
    return out, dict(seconds=round(perf_counter()-start, 4), peak_kib=out.pop("peak_kib"),
                     result_bytes=len(raw), program=sha256(code.encode()).hexdigest())


async def run(image, tier):
    """One operator-selected profile, four bounded attempts. No arbitrary input, code or grant."""
    snapshot = history_fixture.snapshot(tier)
    report = dict(**snapshot["manifest"], image=image, verified_real_ranges=[],
                  snapshot=checksum(snapshot), snapshot_bytes=len(json.dumps(snapshot, separators=(",", ":")).encode()),
                  studies={})
    for study in STUDIES:
        answer, first = await _attempt(image, snapshot["rows"], study)
        replay, second = await _attempt(image, snapshot["rows"], study)
        if answer != replay or first["program"] != second["program"]:
            raise ResearchError("REPLAY_MISMATCH")
        report["studies"][study] = dict(**answer, runs=[first, second])
    return report


def main():
    parser = argparse.ArgumentParser(description="长期研究合成演练。只跑内置实验，不能读取真实历史或生成读者稿。")
    parser.add_argument("--tier", required=True, choices=history_fixture.PROFILES)
    parser.add_argument("--image", required=True, help="本机已核验的研究镜像 sha256 标识")
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args.image, args.tier))
    except ResearchError as error:
        parser.error(error.code)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
