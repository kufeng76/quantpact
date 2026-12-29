"""Owner-only, immutable JSON records shared by drafts and editorial decisions."""

import json
import os
import re

from .common import checksum
from .local_io import create_immutable, private_bytes


def folder(root, *parts, create=False):
    for part in parts:
        root = root / part
        if create:
            root.mkdir(mode=0o700, exist_ok=True)
        if root.is_symlink() or root.exists() and (root.stat().st_mode & 0o077 or not root.is_dir()):
            raise ValueError("请核对创作目录权限")
    return root


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("无效文章编号")
    return value


def write(path, row):
    data = json.dumps(dict(payload=row, checksum=checksum(row)), ensure_ascii=False).encode()
    create_immutable(path, data, prefix=f".qp-write-{os.getpid()}-")


def read(path):
    saved = json.loads(private_bytes(path))
    if checksum(saved["payload"]) != saved["checksum"]:
        raise ValueError("文件校验失败，请核对备份")
    return saved["payload"]


def scope(data):
    return {k: data[k] for k in ("digest", "day", "topic")}
