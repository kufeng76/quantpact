"""Partition by what was known at the anchor, then observe exactly one later period."""

import json
import re
from dataclasses import dataclass

from .local_io import _write_json
from .market_rules import rising
from .common import checksum

VERSION = 1
QUESTION = "continuation"
TAIL = "turnover_tail_v1"
CROSS = "cross_group_v1"
TAIL_LABELS = {
    "repeat": "同方向，主档再次反向",
    "first": "同方向，主档本期转为反向",
    "changed": "成交净变化方向改变",
    "flat": "本期净额为零",
    "same": "同方向，剔除后未反向",
    "na": "本期无剩余可比样本",
}


def tail_rule(left, right):
    from .turnover import turnover_pair

    pair = turnover_pair(left, right)
    return dict(
        version=1,
        thresholds=[200, 100, 50],
        direction=(pair["net"] > 0) - (pair["net"] < 0),
        state=pair["tails"][1]["state"],
    )


def members(first, second, third):
    a, b, c = map(rising, (first, second, third))
    result = {"unclassified": b - first.keys()}
    for label, cohort in (("new", (b & first.keys()) - a), ("held", b & a)):
        observed = cohort & third.keys()
        continued = observed & c
        result[label] = dict(continued=continued, other=observed - continued, missing=cohort - observed)
    return result


def partition(rows_a, rows_b, rows_c):
    sets = members(rows_a, rows_b, rows_c)
    result = {"unclassified": len(sets.pop("unclassified"))}
    for name, buckets in sets.items():
        n = {k: len(v) for k, v in buckets.items()}
        result[name] = dict(n, observed=n["continued"] + n["other"], total=sum(n.values()))
    return result


def cross_rule(left, right, group=None):
    from .turnover import turnover_pair
    from .cross_section import split_turnover, verdict
    from .lenses import STATES

    p = turnover_pair(left, right)
    split = split_turnover(left, right, p)
    if not split["ready"]:
        raise ValueError("净额为零")
    v = verdict(split, "main")
    if not group and len(v["leaders"]) == 1:
        group = v["leaders"][0]
    if group not in STATES or not v["opposite"][group]:
        raise ValueError("请锁定主档存在分歧的组")
    return dict(
        version=1,
        group=group,
        cut="main",
        divisor=100,
        direction=1 if p["net"] > 0 else -1,
        inputs=[checksum(left), checksum(right)],
    )


def cross_result(left, right, rule):
    from .turnover import turnover_pair
    from .cross_section import split_turnover, verdict
    from .lenses import STATES

    g = rule["group"]
    p = turnover_pair(left, right)
    if not p["net"]:
        outcome = "flat"
    elif p["net"] * rule["direction"] < 0:
        outcome = "changed"
    else:
        split = split_turnover(left, right, p)
        rest = split["cuts"]["main"][g]["rest"]
        v = verdict(split, "main")
        if not rest["n"]:
            outcome = "missing"
        elif not rest["net"] or not v["net"]:
            outcome = "zero"
        elif v["opposite"][g]:
            outcome = "repeat"
        else:
            outcome = "same"
    labels = dict(
        flat="本期净额归零",
        changed="净变化方向改变，前提不成立",
        missing="没有组内剩余样本",
        zero="剔除后整体或组内归零",
        repeat="整体与组内再次反向",
        same="整体与组内方向相同",
    )
    return dict(
        group=g,
        outcome=outcome,
        label=f"固定{STATES[g]}组定义，按本期共同样本重排前 1% · " + labels[outcome],
    )


def pin_question(root, snapshot, day, question, group=None):
    dates = sorted(d for d in snapshot["days"] if d <= day)
    if (
        question not in (QUESTION, TAIL, CROSS, "history_fixed_v1")
        or len(dates) < 2
        or day != dates[-1]
        or snapshot["source"] != "tushare.daily"
    ):
        raise ValueError("请选择至少两期有效日线")
    anchors = dates[-2:]
    record = dict(
        question=question,
        version=VERSION,
        origin=snapshot["digest"],
        live=day == max(snapshot["days"]),
        anchors=anchors,
        inputs={d: snapshot["days"][d] for d in anchors},
    )
    if question == CROSS:
        record["rule"] = cross_rule(*(snapshot["days"][x] for x in anchors), group)
    if question == TAIL:
        rule = tail_rule(*(snapshot["days"][x] for x in anchors))
        if rule["state"] == "na":
            raise ValueError("无法锁定方向")
        record["rule"] = rule
    if question=="history_fixed_v1":
        from .history_followup import pin_history
        record=pin_history(snapshot,day,group)
    qid = checksum(record)
    path = root / "followups"
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("跟踪目录不可用")
    dest = path / (qid + ".json")
    if not dest.exists():
        _write_json(dest, record)
    return qid


@dataclass(frozen=True)
class _PreparedQuestion:
    raw: bytes
    record: dict
    digest: str
    day: str
    history: dict | None


def decode_for_export(root, data, as_of):
    """Optional request-local parsing. Never decide eligibility before the lock."""
    folder = root / "followups"
    parsed = {}
    remaining = 4 * 1024 * 1024
    try:
        if folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077:
            return parsed
        for path in folder.glob("*.json"):
            if len(parsed) == 16 or not remaining:
                break
            if (not re.fullmatch("[0-9a-f]{64}", path.stem) or path.is_symlink()
                    or not path.is_file() or path.stat().st_mode & 0o077
                    or path.stat().st_size > remaining):
                continue
            with path.open("rb") as stream:
                raw = stream.read(remaining + 1)
            if len(raw) > remaining:
                break
            remaining -= len(raw)
            record = json.loads(raw)
            if not isinstance(record, dict) or checksum(record) != path.stem:
                continue
            history = None
            if record.get("question") == "history_fixed_v1":
                # This part uses only the verified input batch and the pin.
                # All file checks, including the live .result, remain in resolve_question.
                from .history_followup import resolve_history

                history = resolve_history(record, data, as_of)
            parsed[path.stem] = _PreparedQuestion(raw, record, data["digest"], as_of, history)
    except (OSError, ValueError, RecursionError, KeyError, TypeError, IndexError):
        # The locked path handles missing, malformed and changed records.
        pass
    return parsed


def resolve_question(root, question_id, data, as_of, *, decoded=None):
    if not re.fullmatch("[0-9a-f]{64}", question_id) or as_of not in data["days"]:
        raise ValueError("无效跟踪请求")
    path = root / "followups" / (question_id + ".json")
    review = dict(status="review", id=question_id)
    try:
        if (
            path.parent.is_symlink()
            or path.parent.stat().st_mode & 0o077
            or path.is_symlink()
            or path.stat().st_mode & 0o077
        ):
            return review
        raw = path.read_bytes()
        cached = decoded.get(question_id) if decoded else None
        if cached and (cached.raw != raw or cached.digest != data["digest"] or cached.day != as_of):
            cached = None
        record = cached.record if cached else json.loads(raw)
        if checksum(record) != question_id:
            return review
        fixed = record["question"]=="history_fixed_v1"
        a, b = record["anchors"][-2:] if fixed else record["anchors"]
        if b > as_of:
            return dict(status="hidden")
        review.update(
            question=record["question"],
            anchor=b,
            origin=record["origin"],
            current=data["digest"],
            live=record["live"],
        )
        days = data["days"]
        if (
            record["question"] not in (QUESTION, TAIL, CROSS, "history_fixed_v1")
            or record["version"] != VERSION
            or data["source"] != "tushare.daily"
            or sorted(d for d in days if d <= b)[-2:] != [a, b]
            or any(days[d] != record["inputs"][d] for d in (a, b))
        ):
            return review
        if record["question"] == TAIL and record["rule"] != tail_rule(days[a], days[b]):
            return review
        if record["question"] == CROSS and record["rule"] != cross_rule(
            days[a], days[b], record["rule"]["group"]
        ):
            return review
        target = min((d for d in days if b < d <= as_of), default=None)
        frozen = path.with_suffix(".result")
        expected = data.get("frozen_results", {}).get(question_id)
        if frozen.is_symlink() or (expected and not frozen.exists()):
            return review
        if frozen.exists():
            if frozen.stat().st_mode & 0o077:
                return review
            saved = json.loads(frozen.read_bytes())
            if not isinstance(saved, dict) or (expected and saved.get("checksum") != expected):
                return review
            if saved.pop("checksum") != checksum(saved) or saved["id"] != question_id:
                return review
            if (target or saved["target"] <= as_of) and (
                saved["target"] != target or saved["fingerprint"] != checksum(days[target])
            ):
                return review
        if fixed:
            from .history_followup import resolve_history
            history = cached.history if cached else None
            if history is None:
                history = resolve_history(record, data, as_of)
            return {**review, **history}
        if not target:
            return {**review, "status": "waiting"}
        if record["question"] == CROSS:
            return {
                **review,
                "status": "resolved",
                "target": target,
                **cross_result(days[b], days[target], record["rule"]),
            }
        if record["question"] == TAIL:
            original = record["rule"]
            now = tail_rule(days[b], days[target])
            outcome = (
                "flat"
                if not now["direction"]
                else "changed"
                if now["direction"] != original["direction"]
                else "na"
                if now["state"] == "na"
                else "same"
                if now["state"] != "reverse"
                else "repeat"
                if original["state"] == "reverse"
                else "first"
            )
            return {
                **review,
                "status": "resolved",
                "target": target,
                "outcome": outcome,
                "label": TAIL_LABELS[outcome],
            }
        return {
            **review,
            "status": "resolved",
            "target": target,
            "groups": partition(days[a], days[b], days[target]),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return review


def tracked(root, data, day, *, decoded=None):
    folder = root / "followups"
    if folder.is_symlink() or (folder.exists() and folder.stat().st_mode & 0o077):
        return [dict(status="review")]
    results = []
    ids = {p.stem for p in folder.glob("*.json")} | set(data.get("frozen_results", {}))
    for qid in sorted(ids):
        if re.fullmatch("[0-9a-f]{64}", qid):
            result = resolve_question(root, qid, data, day, decoded=decoded)
            if result["status"] != "hidden":
                results.append(result)
    return sorted(results, key=lambda x: x.get("anchor", ""), reverse=True)


def frozen_manifest(root, previous, *, write=False):
    """Bind verified old answers to the next batch, including R15 files on first use."""
    folder = root / "followups"
    checks = dict(previous.get("frozen_results", {}))
    if folder.is_symlink():
        raise ValueError("跟踪目录不可用")
    if not folder.exists() and not checks:
        return {}
    for qid in set(checks) | {p.stem for p in folder.glob("*.result")}:
        if not re.fullmatch("[0-9a-f]{64}", qid):
            raise ValueError("留题编号错误")
        path = folder / (qid + ".result")
        question = path.with_suffix(".json")
        if (path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077
                or question.is_symlink() or not question.is_file()
                or checksum(json.loads(question.read_bytes())) != qid):
            raise ValueError("缺少原留题或冻结结果")
        saved = json.loads(path.read_bytes())
        if not isinstance(saved, dict) or saved.get("id") != qid:
            raise ValueError("冻结结果异常")
        digest = saved.pop("checksum", None)
        if checksum(saved) != digest or checks.setdefault(qid, digest) != digest:
            raise ValueError("冻结结果发生变化")
    for result in tracked(root, previous, max(previous["days"])):
        if result["status"] != "resolved" or result["id"] in checks:
            continue
        saved = dict(result, fingerprint=checksum(previous["days"][result["target"]]))
        digest = checks[result["id"]] = checksum(saved)
        if write:
            _write_json(folder / (result["id"] + ".result"), dict(saved, checksum=digest))
    return checks


def preserve_results(root, previous):
    """Remember the first observed answer before the next atomic snapshot replacement."""
    return frozen_manifest(root, previous, write=True)
