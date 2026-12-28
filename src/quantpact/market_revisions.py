"""Revision evidence is reachable only from a committed market snapshot."""

from decimal import Decimal
import json
from functools import lru_cache
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .market_recheck import day_digest
from .providers.pro import ProviderError
from .common import verified_record
from .local_io import private_bytes


def diff_days(before: dict, after: dict) -> dict:
    old, new = before["days"], after["days"]
    changed = {}
    for day in sorted(old.keys() & new.keys()):
        a, b = old[day], new[day]
        if a == b:
            continue
        left, right = day_digest(a), day_digest(b)
        if left == right:
            continue
        common = a.keys() & b.keys()
        changes = {
            key: sum(Decimal(a[c][i]) != Decimal(b[c][i]) for c in common)
            for i, key in enumerate(("close", "pre_close", "amount"))
        }
        changed[day] = dict(
            before=left,
            after=right,
            added=len(b.keys() - a.keys()),
            removed=len(a.keys() - b.keys()),
            **changes,
        )
    added = new.keys() - old.keys()
    return dict(
        changed=changed,
        removed=sorted(old.keys() - new.keys()),
        added=sorted(d for d in added if d > max(old)),
        backfilled=sorted(d for d in added if d <= max(old)),
    )


def prepare(prior, data):
    """Never inherit an event from a caller copying an older payload."""
    clean = {k: v for k, v in data.items() if k not in ("digest", "revision", "last_revision")}
    if prior:
        previous = prior["digest"] if "revision" in prior else prior.get("last_revision")
        if previous:
            clean["last_revision"] = previous
        delta = diff_days(prior, clean)
        if delta["changed"] or delta["backfilled"]:
            clean["revision"] = dict(base=prior["digest"], **delta)
    return clean


def read_evidence(folder, digest):
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("无效批次编号")
    path = folder / (digest + ".json")
    if (
        folder.is_symlink()
        or folder.stat().st_mode & 0o077
        or path.is_symlink()
        or path.stat().st_mode & 0o077
        or not path.is_file()
    ):
        raise ValueError("修订文件异常")
    return verified_record(private_bytes(path), expected=digest, keep_digest=True, error="修订摘要不符")


def identity(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def retain_pair(root: Path, before: dict, after: dict) -> dict:
    """Independent immutable copies. Never replace a previous record, even on retry."""
    folder = root / "revisions"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise ProviderError("修订目录异常")
    stamps = {}
    for item in (before, after):
        dest = folder / (item["digest"] + ".json")
        if not dest.exists():
            with NamedTemporaryFile(dir=folder, prefix=f".candidate-{os.getpid()}-") as stream:
                stream.write(json.dumps(item, separators=(",", ":")).encode())
                stream.flush()
                try:
                    dest.hardlink_to(stream.name)
                except FileExistsError:
                    pass
        stamps[dest] = identity(dest.lstat())
        if read_evidence(folder, item["digest"]) != item:
            raise ProviderError("修订依据不可用")
    return stamps


def event_metadata(folder, digest):
    if not re.fullmatch("[a-f0-9]{64}",digest) or folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise ValueError("修订文件异常")
    return _verified_metadata(folder,digest,identity((folder/(digest+".json")).lstat()))


@lru_cache(maxsize=32)
def _verified_metadata(folder,digest,stamp):
    # Only cache immutable file verification, never the research view or the price series.
    item=read_evidence(folder,digest)
    if identity((folder/(digest+".json")).lstat())!=stamp:
        raise ValueError("修订依据已改变")
    return json.dumps(item.get("revision")),item.get("fetched"),item.get("last_revision")


def latest_event(root, data):
    digest = data["digest"] if "revision" in data else data.get("last_revision")
    if not digest:
        return None
    try:
        folder=root/"revisions"
        metadata,fetched,previous = event_metadata(folder, digest)
        event = json.loads(metadata)
        event_metadata(folder, event["base"])
        seen={digest}
        while previous:
            if previous in seen:
                raise ValueError("修订链异常")
            seen.add(previous)
            metadata,_,previous=event_metadata(folder,previous)
            event_metadata(folder,json.loads(metadata)["base"])
        size = sum(item.lstat().st_size for item in (root / "revisions").glob("*.json"))
        return dict(event, digest=digest, fetched=fetched, size=size)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return {"missing": True}


def warning(data, day):
    missing = sorted(
        d
        for d, audit in data.get("day_audit", {}).items()
        if d <= day and audit["outcome"] == "incomplete"
    )
    return "历史回查未完成，沿用原值的日期为 " + "、".join(missing) + "。" if missing else ""
