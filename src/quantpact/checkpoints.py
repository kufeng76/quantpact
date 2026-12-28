"""Immutable author versions. Writers must already hold the market lock."""

from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import re

from .draft_format import resolve_format
from . import drafts
from .common import checksum, verified_record
from .local_io import create_immutable
from .market_revisions import identity

FLAGS = ("issue15", "feature", "lead", "series")
REASONS = ("auto", "manual", "export", "restore")


def _id(token):
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("版本编号无效")
    return token


def _private(path):
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("版本路径或权限异常")


def _folder(root, *parts, create=False):
    path = root
    for part in parts:
        path = path / part
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        if path.is_symlink() or path.exists():
            _private(path)
    return path


def _put(dest, payload):
    create_immutable(dest, payload, prefix=".checkpoint-")


@lru_cache(maxsize=64)
def _verify_source(path, stamp):
    verified_record(path.read_bytes(), expected=path.stem, error="检查点依据已改变")
    if identity(path.lstat()) != stamp:
        raise ValueError("检查点依据已改变")
    return True


def _source(root, digest, *, create=False):
    path = _folder(root, "checkpoint-sources", create=create) / (_id(digest) + ".json")
    if create and not path.exists():
        current = root / "latest.json"
        _private(current)
        raw = current.read_bytes()
        verified_record(raw, expected=digest, error="批次已变化")
        _put(path, raw)
    _private(path)
    _verify_source(path, identity(path.lstat()))


def _slot(body):
    return checksum([body["day"], body["topic"]])


def _read(path):
    _private(path)
    item = json.loads(path.read_bytes())
    if not isinstance(item, dict) or checksum(item) != path.stem or _slot(item) != path.parent.name:
        raise ValueError("版本校验失败")
    if item["reason"] not in REASONS or drafts.edits({**item, **item["edits"]}) != item["edits"]:
        raise ValueError("版本内容无效")
    _id(item["digest"])
    drafts.version(item)
    return dict(item, checkpoint_id=path.stem)


def read_checkpoint(root: Path, checkpoint_id: str) -> dict:
    token = _id(checkpoint_id)
    for directory in _folder(root, "checkpoints").glob("[a-f0-9]" * 64):
        _private(directory)
        path = directory / (token + ".json")
        if path.is_symlink() or path.exists():
            item = _read(path)
            if item["reason"] != "auto":
                _source(root, item["digest"])
            return item
    raise ValueError("未找到检查点")


def _records(root, body):
    folder = _folder(root, "checkpoints", _slot(body))
    for path in folder.glob("*.json"):
        item = _read(path)
        if resolve_format(item) == resolve_format(body):
            yield item


def list_versions(root: Path, body: dict, *, limit: int = 20) -> list[dict]:
    rows = sorted(_records(root, body), key=lambda r: r["created"], reverse=True)
    return [{k: v for k, v in r.items() if k != "edits"} for r in rows[:limit]]


def capture(root: Path, batch: dict, record: dict, *, reason: str, now: datetime) -> str:
    if reason not in REASONS or record.get("conflict") or batch["digest"] != record["digest"]:
        raise ValueError("当前稿件与批次不匹配")
    if reason != "auto":
        _source(root, record["digest"], create=True)
    point = {k: record[k] for k in ("day", "topic", "digest", "version", "edits")}
    point.update({k: record.get(k) is True for k in FLAGS}, reason=reason)
    for prior in _records(root, point):
        if all(prior[k] == v for k, v in point.items()):
            return prior["checkpoint_id"]
    point["created"] = now.isoformat()
    key = checksum(point)
    dest = _folder(root, "checkpoints", _slot(point), create=True) / (key + ".json")
    _put(dest, json.dumps(point, ensure_ascii=False).encode())
    return key


def periodic(root, batch, record, now):
    try:
        previous = max(
            (row for row in _records(root, record) if row["digest"] == record["digest"]),
            key=lambda row: (row["version"],row["created"]),
            default=None,
        )
        if previous:
            age = (now - datetime.fromisoformat(previous["created"])).total_seconds()
            if previous["edits"] == record["edits"] or 0 <= age < 300:
                return "unchanged"
        capture(root, batch, record, reason="auto", now=now)
        return "created"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "failed"


def operate(root, body, action, now):
    """Caller owns the publication lock and has checked batch and eligibility."""
    if action == "list":
        return dict(versions=list_versions(root, body, limit=None))
    path = drafts.working_copy(root, body)
    prior = drafts.read(path) if path.exists() else None
    if prior is not None and (
        prior["conflict"]
        or drafts.working_copy(root, prior) != path
        or drafts.edits({**prior, **prior["edits"]}) != prior["edits"]
    ):
        raise ValueError
    if drafts.version(body) != (drafts.version(prior) if prior is not None else 0):
        return None
    if action == "create" and prior:
        key = capture(root, body, prior, reason="manual", now=now)
        return dict(
            checkpoint_id=key,
            version=prior["version"],
            protected=True,
            created=read_checkpoint(root, key)["created"],
        )
    item = read_checkpoint(root, body.get("checkpoint_id"))
    if _slot(body) != _slot(item) or resolve_format(item) != resolve_format(body):
        raise ValueError
    other = item["digest"] != body["digest"]
    if action == "compare":
        return dict(
            edits=item["edits"],
            other_batch=other,
            version=item["version"],
            day=item["day"],
            digest=item["digest"],
            created=item["created"],
        )
    if action != "restore" or other or not prior:
        raise ValueError
    values = drafts.edits(dict(body, **item["edits"]))
    capture(root, body, prior, reason="restore", now=now)
    result = drafts.save(root, body, values)
    return dict(
        version=result["version"], saved=result["saved"], requires_review=True, protected=True
    )
