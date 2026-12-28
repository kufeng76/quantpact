"""Publish a complete reviewed document without replacing an existing edition."""

import os
from pathlib import Path
from uuid import uuid4

from .local_io import create_immutable, private_bytes


def publish(root: Path, day: str, digest: str, raw: bytes, text: str) -> str:
    archive = root / "editions"
    archive.mkdir(mode=0o700, exist_ok=True)
    if archive.is_symlink() or archive.stat().st_mode & 0o077:
        raise ValueError("请核对归档目录权限")
    source = archive / (digest + ".json")
    if not source.exists():
        source.hardlink_to(root / "latest.json")
    if private_bytes(source) != raw:
        raise ValueError("归档来源与本次批次不一致")
    name = f"QP-{day}-{uuid4().hex[:10]}.md"
    create_immutable(archive / name, text.encode("utf-8"), prefix=f".edition-{os.getpid()}-")
    return name
