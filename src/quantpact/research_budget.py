"""Operator-issued research grants. Only the active grant can spend time."""
import argparse
import asyncio
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import secrets
from time import monotonic
import uuid

from . import research_datasets as ds, research_runner as runner, research_runs as runs
from . import research_design
from .local_io import _write_json
from .local_io import private_bytes
from .research_api import ResearchError, checked_source


@contextmanager
def _lock(root, *, create=False):
    base = root.parent / "research"
    if not create and not base.exists():
        raise ResearchError("RESEARCH_REQUIRED")
    ds.private_dir(base, create=create)
    fd = os.open(base / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b"):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ResearchError("RESEARCH_BUSY") from None
        yield base


def _active(root, run_id=None, *, standalone=False):
    pointer = root.parent / "research" / "active.json"
    if not pointer.exists():
        if run_id is None:
            return None
        raise ResearchError("RESEARCH_REQUIRED")
    ds.private_dir(pointer.parent)
    active = json.loads(private_bytes(pointer))["run_id"]
    if run_id is not None and run_id != active:
        raise ResearchError("RESEARCH_REQUIRED")
    state = json.loads(private_bytes(ds.run_dir(root, active) / "budget.json"))
    if state["run_id"] != active:
        raise ResearchError("RESEARCH_REQUIRED")
    if standalone:
        from .daily_research_links import check_access
        check_access(root, active, None, None)
    return state


def _capacity(state, *, equity=False, replay_of=None):
    """Leave room for one real replay per original and a planned equity pair."""
    held = state["replay_limits"]
    other = [limit for key, limit in held.items() if key != str(replay_of)]
    future = state["equity_due"] and not (equity and replay_of is None)
    free = 10 - state["attempts"] - len(other) - (2 if future else 0)
    seconds = state["seconds_left"] - sum(other) - (20 if future else 0)
    cost = 2 if replay_of is None else 1
    return max(0, free // cost) if seconds > 0 else 0, max(0, min(60, seconds / cost))


def _public(state):
    public = {k: state[k] for k in ("run_id", "attempts", "seconds_left", "allow_equity", "batch_digest")}
    public.update(allow_reader_draft=state.get("allow_reader_draft", False),
                  synthetic=state.get("synthetic", False))
    if "replay_limits" in state:
        held = state["replay_limits"]
        public["plan"] = dict(
            pending_replays=sorted(int(key) for key in held),
            reserved_seconds=sum(held.values()) + (20 if state["equity_due"] else 0),
            equity_pair_reserved=state["equity_due"],
            summary_slots=_capacity(state)[0],
            equity_slots=_capacity(state, equity=True)[0] if state["allow_equity"] else 0,
            guidance="slots 是可新增的原程序上限，两种输入共享次数，不可相加。"
                     "先合并同快照的标量统计与日期查询，复跑另计。")
    return public


async def describe_grant(root, include_runtime):
    if not (root.parent / "research" / "active.json").exists():
        return {"research": None}
    with _lock(root):
        state = _active(root, standalone=True)
        reply = {"research": _public(state) if state else None}
        if not state or not include_runtime:
            return reply
        try:
            async with asyncio.timeout(5):
                runtime = await runner.image_environment(state["image"])
        except TimeoutError:
            raise ResearchError("RUNNER_UNAVAILABLE") from None
        reply["sdk"] = "1" if runtime.get("sdk") == "1" else None
        return reply


def current(root):
    state = _active(root)
    return _public(state) if state else None


def start(root, image, *, allow_equity=False, allow_reader_draft=False, synthetic=False,
          plan_replays=False):
    if not runner.IMAGE.fullmatch(image):
        raise ResearchError("RUNNER_UNAVAILABLE")
    with _lock(root, create=True) as base:
        if (_active(root) or {}).get("pending"):
            raise ResearchError("CLEANUP_FAILED")
        digest = ds.describe_dataset(root, ds.SUMMARY)["batch_digest"]
        run_id = secrets.token_hex(12)
        folder = ds.run_dir(root, run_id, create=True)
        state = dict(run_id=run_id, image=image, batch_digest=digest, allow_equity=allow_equity,
                     allow_reader_draft=allow_reader_draft, synthetic=synthetic,
                     attempts=0, seconds_left=300, pending=None)
        if plan_replays:
            state.update(replay_limits={}, equity_due=allow_equity)
        runs.initialize(folder, state)
        _write_json(folder / "budget.json", state)
        _write_json(base / "active.json", dict(run_id=run_id))
        return _public(state)


def _reserve(state, attempt, limit, local_only):
    state["replay_limits"][str(attempt)] = limit
    if local_only:
        state["equity_due"] = False


async def _recover(folder, state):
    if state["pending"]:
        await runner.cleanup(state["pending"])
        attempt = ds.private_dir(folder / f"attempt-{state['attempts']:02d}", create=True)
        if not (attempt / "result.json").exists():
            _write_json(attempt / "result.json", dict(error="INTERRUPTED"))
        if (folder/"manifest.json").exists():
            number = state["attempts"]
            runs.finalize(folder, number, "INTERRUPTED")
            if "replay_limits" in state:
                # Finalization may have committed before budget settlement crashed.
                entry = runs.manifest(folder)["attempts"][str(number)]
                if entry["status"] == "completed" and entry.get("replay_of") is None:
                    saved = runs.read(folder, number)
                    _reserve(state, number, saved.environment["limit_seconds"],
                             saved.snapshot["manifest"]["dataset"] == ds.EQUITY)
        state["pending"] = None
        _write_json(folder / "budget.json", state)


async def close(root):
    """Close the current grant on the operator's explicit request."""
    with _lock(root) as base:
        state = _active(root)
        if state:
            await _recover(ds.run_dir(root, state["run_id"]), state)
            (base / "active.json").unlink()


def prepare(root, *, run_id, standalone=False, **args):
    with _lock(root):
        state = _active(root, run_id, standalone=standalone)
        if args["batch_digest"] != state["batch_digest"]:
            raise ResearchError("BATCH_CHANGED")
        return ds.prepare_dataset(root, run_id=run_id, allow_equity=state["allow_equity"], **args)


def retain(root, run_id):
    with _lock(root):
        if (_active(root) or {}).get("run_id") == run_id:
            raise ResearchError("RESEARCH_BUSY")
        return runs.retain(ds.run_dir(root, run_id))


async def run_research(root, *, run_id, dataset_id, question, methodology, code, design=None, standalone=False):
    with _lock(root):
        state = _active(root, run_id, standalone=standalone)
        await _recover(ds.run_dir(root, run_id), state)
        return await execute_locked(root, state, dataset_id=dataset_id, question=question,
                                    methodology=methodology, code=code, design=design)


async def execute_locked(root, state, *, dataset_id, question, methodology, code, design=None, replay_of=None):
    run_id = state["run_id"]
    folder = ds.run_dir(root, run_id)
    if not (folder/"manifest.json").exists():
        raise ResearchError("NOT_REPRODUCIBLE")
    index = runs.manifest(folder)
    limit = min(60, state["seconds_left"])
    if state["attempts"] >= 10 or limit <= 0:
        raise ResearchError("BUDGET_EXHAUSTED")
    snapshot = await asyncio.to_thread(ds.load_dataset, root, run_id, dataset_id)
    info = snapshot["manifest"]
    local_only = info["dataset"] == ds.EQUITY
    if info["batch_digest"] != state["batch_digest"] or (local_only and not state["allow_equity"]):
        raise ResearchError("DATASET_DENIED")
    if "replay_limits" in state:
        slots, limit = _capacity(state, equity=local_only, replay_of=replay_of)
        if not slots:
            raise ResearchError("REPLAY_RESERVED")
    design = research_design.validate(design, info)
    if design and index["schema_version"] == 1:
        # Older versions must fail closed before any designed attempt is recorded.
        _write_json(folder / "manifest.json", dict(index, schema_version=2))
    attempt = state["attempts"] + 1
    available = state["seconds_left"]
    state.update(pending="qp-r28-"+uuid.uuid4().hex, attempts=attempt, seconds_left=available-limit)
    _write_json(folder / "budget.json", state)
    path = folder / f"attempt-{attempt:02d}"
    path.mkdir(mode=0o700)
    with (path / "analysis.py").open("xb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(code.encode())
    _write_json(path / "input.json", dict(run_id=run_id, attempt=attempt, replay_of=replay_of,
                                         dataset_id=dataset_id, question=question, design=design,
                                         methodology=methodology, batch_digest=info["batch_digest"],
                                         code_digest=hashlib.sha256(code.encode()).hexdigest()))
    environment = dict(image=state["image"], seed=28, limit_seconds=limit)
    _write_json(path / "environment.json", environment)
    started = monotonic()
    error = None
    record = None
    try:
        result = await runner.execute(state["image"], snapshot, code, limit, name=state["pending"],
                                      environment=environment)
        await asyncio.to_thread(checked_source, root, info["as_of"], info["batch_digest"])
        record = dict(result=result)
    except ResearchError as exc:
        error = exc.code
        record = dict(error=error)
    except asyncio.CancelledError:
        record = dict(error="CANCELLED")
        raise
    finally:
        # An abrupt exit leaves the full reservation and pending name for recovery.
        if record is not None:
            elapsed = min(limit, max(0, monotonic()-started))
            if error in {"TIME_LIMIT", "CLEANUP_FAILED"}:
                elapsed = limit
            _write_json(path / "environment.json", environment)
            _write_json(path / "result.json", dict(record, elapsed=elapsed))
            runs.finalize(folder, attempt, record.get("error", "completed"))
            if "replay_limits" in state and "result" in record and replay_of is None:
                _reserve(state, attempt, limit, local_only)
            if error != "CLEANUP_FAILED":
                state.update(pending=None, seconds_left=max(0, available-elapsed))
                _write_json(folder / "budget.json", state)
    if error:
        raise ResearchError(error)
    reply = dict(attempt=attempt, dataset_id=dataset_id, local_only=local_only,
                 as_of=info["as_of"], **_public(state))
    if not local_only:
        reply["result"] = result
        reply["method_review"] = {"status": "review_required"}
    return reply


def main():
    from .market import ROOT
    parser = argparse.ArgumentParser(description="本机控制研究授权。新授权取代旧授权。")
    commands = parser.add_subparsers(dest="command", required=True)
    grant = commands.add_parser("start")
    grant.add_argument("--image", required=True, help="已核对的本地 sha256 镜像 ID")
    grant.add_argument("--allow-equity", action="store_true")
    grant.add_argument("--allow-reader-draft", action="store_true")
    grant.add_argument("--synthetic", action="store_true")
    grant.add_argument("--plan-replays", action="store_true",
                       help="为每个成功原程序预留复跑。允许逐股时还预留一组逐股计算与复跑。")
    keep = commands.add_parser("retain")
    keep.add_argument("--run-id", required=True)
    commands.add_parser("close")
    commands.add_parser("status")
    args = parser.parse_args()
    try:
        if args.command == "start":
            start(ROOT, args.image, allow_equity=args.allow_equity,
                  allow_reader_draft=args.allow_reader_draft, synthetic=args.synthetic,
                  plan_replays=args.plan_replays)
        elif args.command == "retain":
            print(retain(ROOT, args.run_id))
            return
        elif args.command == "close":
            asyncio.run(close(ROOT))
        print(json.dumps(current(ROOT)))
    except ResearchError as exc:
        parser.error(exc.code)


if __name__ == "__main__":
    main()
