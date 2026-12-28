"""Stable snapshot encoding and local observation clock."""

import json
from hashlib import sha256
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Shanghai")


def checksum(data):
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def verified_record(raw: bytes, *, expected: str | None = None, keep_digest=False, error="摘要不符") -> dict:
    """Check the stored digest and, for archived records, its external identity."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(error)
    digest = data.pop("digest", None)
    if (
        not isinstance(digest, str)
        or (expected is not None and digest != expected)
        or checksum(data) != digest
    ):
        raise ValueError(error)
    if keep_digest:
        data["digest"] = digest
    return data
