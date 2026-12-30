"""A private log template, never a source of permissions or publication actions."""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
from statistics import median
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from evaluations.r31.ballot import require

VERSIONS = ("R31", "R32")
STAGES = ("选题", "研究", "正文", "图表", "反馈")
ORIGINS = ("原生", "外部辅助", "人工改动", "未涉及")


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Edit(Record):
    task: str
    batch: str
    standard: str
    evidence: str
    passed: bool
    # Net author time only. Null means unknown. No deduction from wall clock.
    minutes: float | None = Field(ge=0, allow_inf_nan=False)


class Day(Record):
    day: str
    state: Literal["未记录", "未计划", "跳过", "停稿", "失败", "成稿", "待终审", "达标"]
    reason: str
    attempt: str
    version: Literal["R31", "R32"] | None
    evidence: str
    sources: dict[str, list[str]]
    remedy: str | None
    approved: bool | None
    published: bool | None
    feedback: str
    corrections: str
    waiting: float | None = Field(ge=0, allow_inf_nan=False)
    edits: dict[str, Edit]
    missing: str


def template(start):
    return [
        dict(
            day=str(start + timedelta(days=i)),
            state="未记录",
            reason="",
            attempt="",
            version=None,
            evidence="",
            sources={k: [] for k in STAGES},
            remedy=None,
            approved=None,
            published=None,
            feedback="",
            corrections="",
            waiting=None,
            edits={},
            missing="",
        )
        for i in range(14)
    ]


def summarize(rows):
    days = [Day.model_validate(row) for row in rows]
    dates = [date.fromisoformat(d.day) for d in days]
    require(
        len(days) == 14 and dates == [dates[0] + timedelta(days=i) for i in range(14)],
        "须连续14日，每日一条主记录",
    )
    counts = Counter(d.state for d in days)
    pairs = []
    misses = {}
    seen = set()
    counted = set()
    for d in days:
        require(not d.published or d.state == "达标" and d.approved, d.day + " 发表缺作者确认")
        require(not d.approved or d.state == "达标", d.day + " 终审状态不符")
        require(d.state == "未记录" or d.reason, d.day + " 缺取舍或停稿依据")
        if d.state in ("未记录", "未计划", "跳过"):
            require(
                not any((d.attempt, d.edits, d.version, d.remedy, d.waiting is not None)),
                d.day + " 未尝试不能计时",
            )
            if d.state == "跳过":
                misses[d.day] = d.reason
            continue
        require(d.attempt and d.version and d.evidence and d.attempt not in seen, d.day + " 缺尝试凭据或重复")
        seen.add(d.attempt)
        require(
            set(d.sources) == set(STAGES)
            and all(
                v and set(v) <= set(ORIGINS) and ("未涉及" not in v or len(v) == 1)
                for v in d.sources.values()
            ),
            d.day + " 请分环节登记来源",
        )
        require(set(d.edits) <= set(VERSIONS), d.day + " 版本不符")
        if d.state == "达标":
            require(
                d.approved is True and d.version in d.edits and d.edits[d.version].passed,
                d.day + " 缺达标凭据",
            )
        for e in d.edits.values():
            require(e.task and e.standard and e.batch and e.evidence, d.day + " 缺同题复核凭据")
        if d.state == "达标" and len(d.edits) == 2:
            a, b = (d.edits[k] for k in VERSIONS)
            if (
                a.passed
                and b.passed
                and (a.task, a.batch, a.standard) == (b.task, b.batch, b.standard)
                and a.minutes is not None
                and b.minutes is not None
            ):
                identity = (a.task, a.batch, a.standard)
                if identity in counted:
                    misses[d.day] = "重复配对，保留记录但不重复计时"
                    continue
                counted.add(identity)
                pairs.append((Decimal(str(a.minutes)), Decimal(str(b.minutes))))
                continue
        require(d.missing, d.day + " 请说明缺测或不可配对的原因")
        misses[d.day] = d.missing
    old, new = (median(v) for v in zip(*pairs)) if pairs else (None, None)
    reduction = (old - new) / old if old else None
    return dict(
        states=dict(counts),
        planned=14 - counts["未计划"] - counts["未记录"],
        unknown=counts["未记录"],
        attempted=len(seen),
        stopped=counts["停稿"],
        remedied=sum(bool(d.remedy) for d in days),
        remedy_unknown=sum(d.remedy is None and bool(d.attempt) for d in days),
        qualified=counts["达标"],
        published=sum(d.published is True for d in days),
        publication_unknown=sum(d.state == "达标" and d.published is None for d in days),
        pairs=len(pairs),
        missing=misses,
        median_R31=float(old) if old is not None else None,
        median_R32=float(new) if new is not None else None,
        reduction=float(reduction) if reduction is not None else None,
        target_met=None if reduction is None else new * 10 <= old * 7,
    )


if __name__ == "__main__":
    os.umask(0o077)
    action, path, *args = sys.argv[1:]
    if action == "init":
        with Path(path).open("x") as f:
            json.dump(template(date.fromisoformat(args[0])), f, ensure_ascii=False, indent=2)
    elif action == "summary":
        print(json.dumps(summarize(json.loads(Path(path).read_text())), ensure_ascii=False, indent=2))
    else:
        raise SystemExit("init FILE START_DATE | summary FILE")
