"""Only collectors and startup recovery take both locks, collector first."""

from dataclasses import dataclass
from pathlib import Path

from .update_locks import collector, wait_for_commit


@dataclass(frozen=True)
class Attempt:
    attempt_id: str
    revision: str
    codes: tuple[str, ...]
    automatic: bool
    target_day: str
    slot: str | None

    @classmethod
    def from_state(cls, row: dict):
        return cls(
            row["attempt_id"],
            row["revision"],
            tuple(row["codes"]),
            row["automatic"],
            row["target_day"],
            row["slot"],
        )


def owns(row: dict, attempt: Attempt) -> bool:
    return (
        row["status"] == "running"
        and row.get("attempt_id") == attempt.attempt_id
        and Attempt.from_state(row) == attempt
    )


def collection_lock(root: Path):
    return collector(root, "请检查自选目录权限")


def commit_lock(root: Path):
    return wait_for_commit(root, timeout_error="自选提交未确认，请核对本机记录")
