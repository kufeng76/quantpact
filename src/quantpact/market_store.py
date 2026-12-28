"""Read the active batch, never an unpublished candidate."""

from pathlib import Path

from .common import verified_record
from .local_io import private_bytes as private_bytes
from .providers.pro import ProviderError


def load(root: Path) -> dict | None:
    verified = load_verified(root)
    return verified[0] if verified else None


def require_same_source(root: Path, raw: bytes) -> None:
    if private_bytes(root / "latest.json") != raw:
        raise ValueError("市场批次已改变")


def load_verified(root: Path) -> tuple[dict, bytes] | None:
    path = root / "latest.json"
    try:
        raw = private_bytes(path)
        data = verified_record(raw, keep_digest=True)
        if data["source"] != "tushare.daily":
            raise ValueError
        return data, raw
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, OSError, TypeError):
        raise ProviderError("市场批次未通过完整性检查，请检查本机备份") from None
