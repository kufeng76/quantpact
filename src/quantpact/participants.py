"""Predeclared MOCK20 trading eligibility, independent of the captured inputs."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from .inputs import Inputs
from .reconcile import QualityError, reconcile
from .snapshot import CALCULATION
from .universe import universe

PARTICIPANTS = Path(__file__).with_name("fixtures") / "mock20_participants.json"
DAYS = ("2025-02-13", "2025-02-14", "2025-02-17", "2025-02-19", "2025-03-04")
PARTICIPANTS_V1 = "52d7de78bcd75734541326b0308a099daf4ef9570ffc8de1b5dee025f5aa3785"


@dataclass(frozen=True)
class ParticipantReference:
    digest: str
    cases: dict[str, frozenset[str]]


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("核对文件有重复字段")
    return dict(pairs)


def _codes(items):
    if (not isinstance(items, list)
            or any(not isinstance(s, str) or not re.fullmatch(r"(SH|SZ)[0-9]{6}", s) for s in items)
            or len(set(items)) != len(items)):
        raise ValueError("交易名单有重复或无效代码")
    return frozenset(items)


def read_participants(path: Path) -> ParticipantReference:
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError("交易名单格式无效")
    codes = _codes(data.pop("codes", None))
    exclusions = data.pop("excluded", None)
    if (data != dict(id="mock20-trading-v1", source="synthetic-rules", pool="MOCK20", method=CALCULATION)
            or len(codes) != 20 or not isinstance(exclusions, dict) or set(exclusions) != set(DAYS)):
        raise ValueError("交易名单范围或版本不匹配")
    cases = {}
    for day in DAYS:
        excluded = _codes(exclusions[day])
        if not excluded <= codes:
            raise ValueError("交易名单包含池外代码")
        cases[day] = codes - excluded
    if sha256(raw).hexdigest() != PARTICIPANTS_V1:
        raise ValueError("请恢复安装时的交易名单")
    return ParticipantReference(PARTICIPANTS_V1, cases)


def participant_conflicts(inputs: Inputs, reference: ParticipantReference) -> tuple[str, ...]:
    conflicts = []
    for day in DAYS:
        actual = universe(inputs, date.fromisoformat(day), "MOCK20").trading
        try:
            reconcile(reference.cases[day], sorted(actual))
        except QualityError as exc:
            if exc.code not in {"WRONG_SYMBOL", "MISSING_SYMBOL", "EXTRA_SYMBOL"}:
                raise
            conflicts.append(day)
    return tuple(conflicts)
