"""Collectors take the collector lock first, then briefly lock the published state."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic, sleep

from .local_io import LockBusy, refresh_lock
from .providers.pro import ProviderError
from .update_state import note, progress


def collector(root: Path, error: str):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = root / "collector"
    if (
        root.is_symlink()
        or root.stat().st_mode & 0o077
        or folder.is_symlink()
        or (folder / ".refresh.lock").is_symlink()
    ):
        raise ProviderError(error)
    return refresh_lock(folder)


@contextmanager
def wait_for_commit(root: Path, *, timeout_error=None, count_retries=False):
    deadline = monotonic() + 2
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(refresh_lock(root))
                break
            except LockBusy:
                if count_retries and (trail := progress.get()) is not None:
                    trail["lock_busy_count"] = trail.get("lock_busy_count", 0) + 1
                if monotonic() >= deadline:
                    note(stage="lock")
                    if timeout_error:
                        raise ProviderError(timeout_error) from None
                    raise
                sleep(0.05)
        # A busy error inside the critical section must never retry a write.
        yield
