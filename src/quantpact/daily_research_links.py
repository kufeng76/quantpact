"""Private job/grant associations shared by every job ledger using one market store."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json

from . import research_budget as budget, research_datasets as ds, research_runs as runs
from .local_io import _write_json
from .local_io import private_bytes
from .research_api import ResearchError


def _path(root):
    return root.parent / "research" / "daily-jobs.json"


def links(root):
    try:
        return json.loads(private_bytes(_path(root)))
    except FileNotFoundError:
        return {}


def attach(root, job, issue, run_id, *, assign_to_job):
    """The local operator may dedicate a fresh grant. Ordinary attachment only borrows."""
    with budget._lock(root):
        state = budget._active(root, run_id)
        if type(run_id) is not str or state["batch_digest"] != issue.batch_digest:
            raise ResearchError("BATCH_CHANGED")
        records = links(root)
        previous = records.get(job)
        requested = dict(run_id=run_id, issue=issue.model_dump(mode="json"), owned=assign_to_job, settled=False)
        if previous == requested:
            return
        peers = [r for r in records.values() if r["run_id"] == run_id]
        if previous or any(r["owned"] for r in peers):
            raise ResearchError("RESEARCH_OWNED")
        if assign_to_job and (peers or state["attempts"] or state["pending"]):
            raise ResearchError("RESEARCH_OWNED")
        records[job] = requested
        _write_json(_path(root), records)


def check_access(root, run_id, job, issue):
    """Called under the budget lock. Older standalone R28 runs default to borrowed."""
    records = links(root)
    if job is not None:
        record = records.get(job)
        if (not record or record["settled"] or record["run_id"] != run_id
                or record["issue"] != issue.model_dump(mode="json")):
            raise ResearchError("RESEARCH_REQUIRED")
    if any(r["run_id"] == run_id and r["owned"] and key != job for key, r in records.items()):
        raise ResearchError("RESEARCH_OWNED")


def _recover_pending(folder, state):
    # A sync ledger can be called from the stdio event loop. Only crash recovery
    # needs the async Docker cleanup. The thread holds no database transaction.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, budget._recover(folder, state)).result()


def settle(root, job):
    with budget._lock(root) as base:
        records = links(root)
        record = records.get(job)
        if not record or record["settled"]:
            return
        if record["owned"]:
            run_id = record["run_id"]
            folder = ds.run_dir(root, run_id)
            state = budget._active(root)
            if state and state["run_id"] == run_id:
                if state["pending"]:
                    _recover_pending(folder, state)
                (base / "active.json").unlink()
            runs.retain(folder)
        record["settled"] = True
        _write_json(_path(root), records)
