"""Cross-process market updates. Only collectors acquire both locks, in that order."""

from contextlib import ExitStack, contextmanager
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from . import market_revisions
from .local_io import LockBusy, _write_json, refresh_lock
from .providers.pro import ProviderError
from .update_state import begin, finish, note, progress
from .update_locks import collector, wait_for_commit
from .common import checksum


def collection_lock(root: Path):
    return collector(root, "市场目录需仅当前账户可访问")


def publication_lock(root):
    return wait_for_commit(root, count_retries=True)


def read_status(root):
    path = root / "status.json"
    from datetime import date
    if path.is_symlink() or (path.exists() and path.stat().st_mode & 0o077):
        raise ProviderError("市场状态文件权限异常")
    state=json.loads(path.read_bytes()) if path.exists() else {"automatic":False}
    if (not isinstance(state,dict) or type(state.get("automatic")) is not bool
        or type(state.get("recheck",False)) is not bool
        or (state.get("phase")=="running" and not state.get("attempt_id"))):
        raise ProviderError("市场状态异常")
    if "recheck_reserved" in state and (
        "recheck_budget_day" not in state or state["recheck_reserved"] != 4
    ):
        raise ProviderError("回查额度记录不完整")
    if "recheck_budget_day" in state:
        try:
            if date.fromisoformat(state["recheck_budget_day"]).isoformat()!=state["recheck_budget_day"]:
                raise ValueError
        except (TypeError,ValueError):
            raise ProviderError("回查额度状态异常") from None
    return state


def recover(root, state, current):
    """Called only when no other collector can still be writing."""
    if state.get("phase") == "running":
        if current and current.get("attempt_id") == state["attempt_id"]:
            state.update(
                phase="published", published_digest=current["digest"], latest=max(current["days"]), message="已恢复上次发布记录"
            )
        else:
            state.update(phase="interrupted", message="上次更新中断，请核对行情日期")
        _write_json(root / "status.json", state)
    elif state.get("phase")=="published" and state.get("latest")!=(max(current["days"]) if current else None):
        state.update(latest=max(current["days"]) if current else None, message="已核对实际行情日期")
        if not current:
            state.update(phase="failed",message="当前批次缺失，请核对备份")
        _write_json(root / "status.json", state)
    return state


def status(root):
    from .market_store import load

    state = read_status(root)
    if state.get("phase") in ("running","published"):
        try:
            with collection_lock(root), refresh_lock(root):
                return recover(root, read_status(root), load(root))
        except LockBusy:
            pass
    return state


def discard_abandoned(root):
    """Under the collector lock, leave live writers and unknown files untouched."""
    folders = [root, root / "revisions", root / "followups"]
    drafts = root / "drafts"
    if not drafts.is_symlink() and drafts.is_dir():
        folders.extend(drafts.glob("[a-f0-9]" * 64))
    for folder in folders:
        if folder.is_symlink() or not folder.is_dir():
            continue
        for path in folder.glob(".*-*"):
            match = re.fullmatch(
                r"\.(?:candidate|qp-write)-([1-9][0-9]{0,7})-[a-z0-9_]{8}", path.name
            )
            if match and not path.is_symlink() and path.is_file():
                try:
                    os.kill(int(match[1]), 0)
                except ProcessLookupError:
                    path.unlink(missing_ok=True)
                except PermissionError:
                    pass


@contextmanager
def staged(root, data, prior, *, frozen=None):
    from .followup import frozen_manifest

    data = market_revisions.prepare(prior, data)
    data.pop("frozen_results", None)
    if prior and frozen is None:
        frozen = frozen_manifest(root, prior)
    if frozen:
        data["frozen_results"] = frozen
    payload = dict(data, digest=checksum(data))
    with NamedTemporaryFile(dir=root, prefix=f".candidate-{os.getpid()}-", delete=False) as stream:
        path = Path(stream.name)
        try:
            stream.write(json.dumps(payload, separators=(",", ":")).encode())
            stream.flush()
            stamps = {path: market_revisions.identity(os.fstat(stream.fileno()))}
            stream.close()
            if "revision" in payload:
                stamps.update(market_revisions.retain_pair(root, prior, payload))
            yield (path, stamps, payload), payload
        finally:
            path.unlink(missing_ok=True)


def replace_checked(root, candidate):
    path, stamps, _ = candidate
    try:
        if any(market_revisions.identity(p.lstat()) != stamp for p, stamp in stamps.items()):
            raise ProviderError("候选文件或修订依据发生变化，请重试")
    except OSError:
        raise ProviderError("候选文件或修订依据不可用") from None
    note(stage="publish")
    path.replace(root / "latest.json")


def commit(root, candidate, prior):
    from .followup import preserve_results

    _, _, payload = candidate
    frozen = preserve_results(root, prior) if prior else {}
    if frozen != payload.get("frozen_results", {}):
        # A question was pinned during staging. Bind it before making the batch visible.
        with staged(root, payload, prior, frozen=frozen) as (updated, actual):
            replace_checked(root, updated)
            payload.update(actual)
    else:
        replace_checked(root, candidate)


def run(root, now, end, slot, scheduled, collect):
    from .market_store import load

    with ExitStack() as stack:
        try:
            stack.enter_context(collection_lock(root))
        except LockBusy:
            if scheduled:
                note(busy=1,stage="lock")
                return None
            raise ProviderError("正在采集市场数据，请稍后再试") from None

        discard_abandoned(root)
        with publication_lock(root):
            prior = load(root)
            state = recover(root, read_status(root), prior)
            if scheduled and (
                not state["automatic"]
                or not slot
                or slot == state.get("slot")
                or (prior and max(prior["days"]) == str(now.date()))
            ):
                note(skip="already_attempted" if slot==state.get("slot") else "current")
                return None
            begin(state,now,end)
            base = prior["digest"] if prior else None
            attempt = uuid4().hex
            state.update(
                slot=slot,
                message="正在采集市场数据",
                phase="running",
                attempted=now.isoformat(),
                attempt_id=attempt,
                base_digest=base,
            )
            _write_json(root / "status.json", state)

        try:
            data = collect(root, now, end, prior)
            note(stage="validation")
            latest = max(data["days"])
            data.update(source="tushare.daily", fetched=now.isoformat(), attempt_id=attempt)
            note(stage="freeze")
            with staged(root, data, prior) as (path, _), publication_lock(root):
                state = read_status(root)
                current = load(root)
                if state.get("attempt_id") != attempt or (current and current["digest"]) != base:
                    raise ProviderError("原行情批次已改变，已放弃本次候选")
                commit(root, path, current)
                note(published=latest,published_digest=path[2]["digest"],stage="status")
        except LockBusy:
            raise
        except Exception as exc:
            message = (
                str(exc) if isinstance(exc, ProviderError) else "请检查数据格式、网络与本机存储"
            )
            with publication_lock(root):
                state = read_status(root)
                if state.get("attempt_id") == attempt:
                    finish(state,stage=(progress.get() or {}).get("stage","daily"))
                    state.update(phase="failed", message="更新未完成 · " + message)
                    _write_json(root / "status.json", state)
                return state

        # Failure here must never relabel a committed snapshot as a failed capture.
        with publication_lock(root):
            state = read_status(root)
            finish(state,success=latest==str(end))
            state["lock_busy_count"]=(progress.get() or {}).get("lock_busy_count",0)
            state.update(
                phase="published",
                published_digest=path[2]["digest"],
                latest=latest,
                message="" if latest == str(end) else f"{end} 尚无完整批次，可能休市或延迟",
            )
            _write_json(root / "status.json", state)
            return state


def reserve_recheck(root, now, end, data):
    """Reserve before the first optional request, even if the collector later exits."""
    today = str(now.date())
    if max(data["days"]) != str(end) or not any(
        info["source"] == "reused" for info in data["day_audit"].values()
    ):
        return False
    with publication_lock(root):
        state = read_status(root)
        if not state.get("recheck") or state.get("recheck_budget_day", "") >= today:
            return False
        state.update(recheck_budget_day=today, recheck_reserved=4)
        _write_json(root / "status.json", state)
        return True
