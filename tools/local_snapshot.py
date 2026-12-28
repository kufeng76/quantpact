"""Owner-only, offline copies of QuantPact data. Never overwrite the live tree."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

DATA = Path.home() / ".local/share/quantpact"
STORE = Path.home() / ".local/backups/quantpact"
AREAS = {"market", "watchlist", "daily-view", "tushare"}
# These live alongside market data but have independent backup and restore procedures.
SEPARATE_AREAS = {"daily", "releases", "plugins", "acceptance", "trials"}
STAMP = r"[0-9]{8}T[0-9]{12}Z"


def timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def content_id(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def check_evidence(path, rel):
    """Narrow exceptions for frozen observations, never arbitrary binary files."""
    if rel.parts[:2] == ("market","checkpoints"):
        if not re.fullmatch(r"market/checkpoints/[0-9a-f]{64}/[0-9a-f]{64}\.json",rel.as_posix()):
            raise ValueError("检查点位置错误")
        row=json.loads(path.read_bytes())
        if (content_id(row)!=path.stem or content_id([row["day"],row["topic"]])!=path.parent.name
                or row["reason"] not in ("manual","restore","export","auto")):
            raise ValueError("检查点校验失败")
        if row["reason"]!="auto":
            name=row["digest"]
            if not re.fullmatch("[0-9a-f]{64}",name) or not (path.parents[2]/"checkpoint-sources"/(name+".json")).is_file():
                raise ValueError("检查点缺少批次依据")
    elif rel.parts[:2]==("market","checkpoint-sources"):
        row=json.loads(path.read_bytes())
        if (not re.fullmatch(r"market/checkpoint-sources/[0-9a-f]{64}\.json",rel.as_posix())
                or row.pop("digest",None)!=path.stem or content_id(row)!=path.stem):
            raise ValueError("检查点依据校验失败")
    elif path.suffix == ".result":
        if not re.fullmatch(r"market/followups/[0-9a-f]{64}\.result", rel.as_posix()):
            raise ValueError("留题文件位置错误")
        question = path.with_suffix(".json")
        if question.is_symlink() or not question.is_file():
            raise ValueError("缺少原留题")
        record = json.loads(path.read_bytes())
        digest = record.pop("checksum", None)
        if (record.get("id") != path.stem or content_id(record) != digest
                or content_id(json.loads(question.read_bytes())) != path.stem):
            raise ValueError("留题结果校验失败")
    elif rel.parts[:2] == ("market", "revisions"):
        if not re.fullmatch(r"market/revisions/[0-9a-f]{64}\.json", rel.as_posix()):
            raise ValueError("修订记录位置错误")
        record = json.loads(path.read_bytes())
        if record.pop("digest", None) != path.stem or content_id(record) != path.stem:
            raise ValueError("修订记录校验失败")


def abandoned_watch_write(path, rel):
    """Ignore only a dead writer's private staging file, never remove it."""
    match = re.fullmatch(r"watchlist/\.qp-write-([1-9][0-9]{0,7})-[a-z0-9_]{8}", rel.as_posix())
    if not match or not path.is_file():
        return False
    import fcntl
    import stat
    info = path.lstat()
    if (info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1
            or not stat.S_ISREG(info.st_mode)):
        return False
    try:
        os.kill(int(match[1]), 0)
    except ProcessLookupError:
        pass
    except PermissionError:
        return False
    else:
        return False
    for folder in (path.parent, path.parent / "collector"):
        lock = folder / ".refresh.lock"
        if folder.is_symlink() or lock.is_symlink():
            return False
        if lock.exists():
            if not lock.is_file():
                return False
            try:
                with lock.open("rb") as stream:
                    fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
    return True


def inventory(root, target=None):
    """Walk the real tree, never paths supplied by a manifest."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("数据目录缺失或为链接")
    files = {}

    def fail(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=fail):
        if root == DATA and Path(folder) == DATA:
            # Never relax verification of a stored snapshot or follow an installation link.
            for name in SEPARATE_AREAS.intersection(dirs):
                if not (root / name).is_symlink():
                    dirs.remove(name)
        for name in dirs + names:
            path = Path(folder) / name
            rel = path.relative_to(root)
            area = rel.parts[0]
            if path.is_symlink() or not (
                area in AREAS or re.fullmatch(r"editorial-review-[0-9]+", area)
            ):
                raise ValueError("发现链接或未知目录，请先核对备份范围")
            if (path.is_file() and not path.stat().st_mode & 0o077 and re.fullmatch(
                r"market/editions/\.edition-[1-9][0-9]{0,7}-[a-z0-9_]{8}",rel.as_posix()
            )):
                continue
            if abandoned_watch_write(path, rel):
                continue
            if name in dirs or name in {".refresh.lock", ".DS_Store"}:
                continue
            if path.is_file() and re.fullmatch(
                r"market/(checkpoints/[0-9a-f]{64}|checkpoint-sources)/\.checkpoint-[a-z0-9_]{8}",rel.as_posix()
            ):
                continue
            if path.is_file() and re.fullmatch(
                r"market/(?:(?:revisions/)?\.candidate|(?:followups/|drafts/[a-f0-9]{64}/|studio/[a-f0-9]{32}/|editions/)?\.qp-write)"
                r"-[1-9][0-9]{0,7}-[a-z0-9_]{8}", rel.as_posix()
            ):
                continue
            if not path.is_file() or (
                path.suffix not in {".json", ".md", ".csv", ".result"} and name != "ready"
            ):
                raise ValueError("发现范围外文件，请先核对或等待写入结束")
            check_evidence(path, rel)
            content = path.read_bytes()
            files[rel.as_posix()] = sha256(content).hexdigest()
            if target is not None:
                dest = target / rel
                dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                with dest.open("xb") as out:
                    os.fchmod(out.fileno(),0o600)
                    out.write(content)
    if "market/latest.json" in files:
        current = json.loads((root / "market/latest.json").read_bytes())
        digest = current.pop("digest", None)
        if content_id(current) != digest:
            raise ValueError("当前批次校验失败")
        for qid, expected in current.get("frozen_results", {}).items():
            name = f"market/followups/{qid}.result"
            if name not in files or json.loads((root / name).read_bytes())["checksum"] != expected:
                raise ValueError("缺少冻结依据或摘要不符")
        pointer = digest if "revision" in current else current.get("last_revision")
        seen = set()
        while pointer:
            name = f"market/revisions/{pointer}.json"
            if name not in files or pointer in seen:
                raise ValueError("缺少有效修订记录")
            seen.add(pointer)
            event = json.loads((root / name).read_bytes())
            base = event["revision"]["base"]
            if f"market/revisions/{base}.json" not in files:
                raise ValueError("缺少修订前批次")
            pointer = event.get("last_revision")
    if not files:
        raise ValueError("空目录不能作为备份")
    return files


def check(actual, expected):
    if actual != expected:
        raise ValueError("文件清单或内容有变，停止操作")


def _run(action, stamp=None):
    STORE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if STORE.is_symlink() or STORE.stat().st_mode & 0o077:
        raise ValueError("请检查备份目录权限")
    if action == "backup":
        dest = STORE / timestamp()
        expected = inventory(DATA)
        source = DATA
    else:
        if not re.fullmatch(STAMP, stamp or ""):
            raise ValueError("请提供时间戳目录名")
        copy = STORE / stamp
        manifest = copy / "sha256.json"
        if copy.is_symlink() or manifest.is_symlink():
            raise ValueError("备份不能为链接")
        expected = json.loads(manifest.read_bytes())
        source = copy / "data"
        check(inventory(source), expected)
        if action == "verify":
            receipt(stamp,action="verify",expected=expected)
            return copy, len(expected)
        dest = STORE / ("restored-" + timestamp())
    with TemporaryDirectory(dir=STORE) as tmp:
        pending = Path(tmp) / "snapshot"
        pending.mkdir(mode=0o700)
        (pending/"data").mkdir(mode=0o700)
        check(inventory(source, pending / "data"), expected)
        check(inventory(pending / "data"), expected)
        check(inventory(source), expected)
        (pending / "sha256.json").write_text(json.dumps(expected, sort_keys=True))
        for path in pending.rglob("*"):
            path.chmod(0o700 if path.is_dir() else 0o600)
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        pending.rename(dest)
    receipt(stamp or dest.name,action=action,expected=expected)
    return dest, len(expected)


def receipt(stamp, *, action, expected=None, **updates):
    """Only update the active snapshot. Serialize evidence alongside, never in, the backup."""
    import fcntl
    import sys

    try:
        if not re.fullmatch(STAMP, stamp):
            raise ValueError
        folder = Path.home() / ".local/state/quantpact"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_mode & 0o077:
            raise ValueError
        path = folder / "snapshot.json"
        stamp_at = datetime.strptime(stamp, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=timezone.utc).isoformat()
        now = datetime.now(timezone.utc).isoformat()
        with os.fdopen(
            os.open(folder / ".snapshot.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b"
        ) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if action == "backup":
                row = dict(snapshot_at=stamp_at, stamp=stamp)
            else:
                if not path.exists() or path.is_symlink() or path.stat().st_mode & 0o077:
                    return False
                row = json.loads(path.read_bytes())
                if row.get("snapshot_at") != stamp_at:
                    return False
                proof = row.pop("proof", None)
                if proof != content_id(row):
                    if expected is None:
                        raise ValueError
                    row = dict(snapshot_at=stamp_at, stamp=stamp)
            if expected is not None:
                binding = content_id(expected)
                if row.get("manifest_id", binding) != binding:
                    raise ValueError
                row.update(
                    status="verified", verified_at=now, files=len(expected), manifest_id=binding, stamp=stamp
                )
                if STORE == Path.home() / ".local/backups/quantpact":
                    info = (STORE / stamp / "sha256.json").lstat()
                    row["identity"] = [info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
                if action == "restore":
                    row.update(restore="copied", restore_at=now)
            if action == "failed":
                row.update(status="failed", coverage="unknown", restore="unknown")
            row.update(updates)
            row["proof"] = content_id(row)
            with TemporaryDirectory(dir=folder) as tmp:
                file = Path(tmp) / "receipt"
                file.write_text(json.dumps(row))
                file.chmod(0o600)
                file.replace(path)
        return True
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        print("未能更新本机回执，请单独核对快照", file=sys.stderr)
        return False


def run(action, stamp=None):
    try:
        return _run(action, stamp)
    except (OSError, ValueError, KeyError, TypeError):
        if action == "verify" and stamp:
            receipt(stamp, action="failed")
        raise


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "verify", "restore"))
    parser.add_argument("stamp", nargs="?")
    args = parser.parse_args()
    if (args.action == "backup") != (args.stamp is None):
        parser.error("backup 无参数，verify 和 restore 需要时间戳目录名")
    path, count = run(args.action, args.stamp)
    print(path, count)
