"""Check an explicit snapshot without overwriting live work or starting a scheduler."""

import argparse
import fcntl
import json
import os
import re
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from contextlib import ExitStack
from datetime import datetime, timezone
import local_snapshot as snap


def stable():
    with ExitStack() as locks:
        held = {}
        for lock in snap.DATA.rglob(".refresh.lock"):
            if lock.is_symlink() or not lock.is_file():
                raise ValueError
            stream = locks.enter_context(lock.open("rb"))
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("有操作正在进行，请稍后核对") from exc
            held[lock] = os.fstat(stream.fileno()).st_ino
        result = snap.inventory(snap.DATA)
        as_of = datetime.now(timezone.utc).isoformat()
        if held != {p: p.lstat().st_ino for p in snap.DATA.rglob(".refresh.lock")}:
            raise ValueError("写入状态已变化")
        return result, as_of


def probe(restored, expected):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / ".local/share/quantpact"
        root.mkdir(mode=0o700, parents=True)
        snap.check(snap.inventory(restored, root), expected)
        snap.check(snap.inventory(root), expected)
        env = dict(
            HOME=tmp, PATH=os.defpath, QUANTPACT_OFFLINE="1", PYTHONNOUSERSITE="1"
        )
        subprocess.run(
            [
                sys.executable,
                "-IB",
                str(Path(__file__).with_name("recovery_probe.py")),
                str(root),
            ],
            env=env,
            cwd=tmp,
            check=True,
            timeout=120,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def check(stamp, mode):
    if mode not in ("restore", "coverage") or not re.fullmatch(snap.STAMP, stamp):
        raise ValueError
    start = time.monotonic()
    folder, count = snap.run("verify", stamp)
    expected = json.loads((folder / "sha256.json").read_bytes())

    def now():
        return datetime.now(timezone.utc).isoformat()

    values = {}
    try:
        if mode == "coverage":
            before, _ = stable()
            after, as_of = stable()
            snap.check(before, after)
            values.update(
                coverage="same" if expected == before else "changed",
                coverage_at=as_of,
                versions=sum(k.startswith("market/checkpoints/") for k in after),
                sources=sum(k.startswith("market/checkpoint-sources/") for k in after),
            )
        else:
            dest, n = snap.run("restore", stamp)
            if n != count:
                raise ValueError
            restored = dest / "data"
            snap.check(snap.inventory(restored), expected)
            probe(restored, expected)
            snap.check(snap.inventory(restored), expected)
            values.update(restore="started", restore_at=now(), last_started_at=now())
        snap.check(snap.inventory(folder / "data"), expected)
        snap.check(json.loads((folder / "sha256.json").read_bytes()), expected)
    except Exception:
        snap.receipt(
            stamp,
            action=mode + "-error",
            **{
                mode: "unknown" if mode == "coverage" else "failed",
                mode + "_at": now(),
            },
        )
        raise
    values[mode + "_seconds"] = round(time.monotonic() - start, 3)
    updated = snap.receipt(stamp, action="proof", expected=expected, **values)
    return dict(values, files=count, receipt_updated=updated)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--mode", choices=["coverage", "restore"], required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.snapshot, args.mode)))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        sys.exit("未通过核对，请检查快照和写入状态。")
