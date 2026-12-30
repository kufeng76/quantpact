"""Verify evidence without executing code, or replay under the original active grant."""
import asyncio
from itertools import zip_longest

from . import research_budget as budget, research_datasets as ds, research_runs as runs
from .local_io import _write_json
from .research_api import ResearchError, checked_source
from .research_audit import audit
from .research_design import review


class ReplayMismatch(ResearchError):
    def __init__(self, component, replay_attempt):
        super().__init__("REPLAY_MISMATCH")
        self.component = component
        self.replay_attempt = replay_attempt


def first_difference(left, right):
    """Compare all permitted outputs exactly. Never include differences in values in diagnostics."""
    for key in sorted(left["metrics"].keys() | right["metrics"].keys()):
        a, b = left["metrics"].get(key), right["metrics"].get(key)
        if type(a) is not type(b) or a != b:
            return "metrics."+key
    if ("dates" in left) != ("dates" in right):
        return "dates"
    for i, (a, b) in enumerate(zip_longest(left.get("dates", []), right.get("dates", []))):
        if a != b:
            return f"dates[{i}]"
    return None


def comparison(original, repeat):
    for field in ("dataset_id", "code_digest"):
        if original.request[field] != repeat.request[field]:
            return field
    if original.request.get("design") != repeat.request.get("design"):
        return "design"
    for field in ("image", "seed", "python", "libraries", "sdk"):
        if original.environment.get(field) != repeat.environment.get(field):
            return field
    return first_difference(original.result["result"], repeat.result["result"])


def load_authorized(root, state, attempt):
    folder = ds.run_dir(root, state["run_id"])
    if not (folder/"manifest.json").exists():
        raise ResearchError("NOT_REPRODUCIBLE")
    record = runs.read(folder, attempt)
    info = record.snapshot["manifest"]
    if state["image"] != record.environment["image"]:
        raise ResearchError("ENVIRONMENT_UNAVAILABLE")
    if info["dataset"] == ds.EQUITY and not state["allow_equity"]:
        raise ResearchError("DATASET_DENIED")
    if info["batch_digest"] != state["batch_digest"]:
        raise ResearchError("BATCH_CHANGED")
    checked_source(root, info["as_of"], state["batch_digest"])
    return record


def latest_match(record):
    """Re-evaluate the latest recorded replay. A status string alone is not proof."""
    folder = record.path.parent
    number = record.request["attempt"]
    ids = [int(k) for k, v in runs.manifest(folder)["attempts"].items() if v.get("replay_of") == number]
    if not ids:
        raise ResearchError("REPLAY_REQUIRED")
    last = max(ids)
    repeat = runs.read(folder, last)
    if repeat.request["replay_of"] != number:
        raise runs.EvidenceError("input.json")
    difference = comparison(record, repeat)
    if difference:
        raise ReplayMismatch(difference, last)
    return last


def _crosscheck(root, state, original, number):
    other = load_authorized(root, state, number)
    a, b = original.request, other.request
    if (a["replay_of"] is not None or b["replay_of"] is not None
            or a["dataset_id"] != b["dataset_id"] or a["code_digest"] == b["code_digest"]
            or a["question"] != b["question"] or not a.get("design") or a["design"] != b.get("design")):
        raise ResearchError("INVALID_ARGUMENTS")
    latest_match(original)
    latest_match(other)
    diff = first_difference(original.result["result"], other.result["result"])
    return dict(reference_attempt=number, same_output=diff is None, first_difference=diff)


async def verify_research(root, *, run_id, attempt, replay=False, reference_attempt=None, standalone=False):
    with budget._lock(root):
        state = budget._active(root, run_id, standalone=standalone)
        folder = ds.run_dir(root, run_id)
        await budget._recover(folder, state)
        original = await asyncio.to_thread(load_authorized, root, state, attempt)
        meta = original.snapshot["manifest"]
        local = meta["dataset"] == ds.EQUITY
        response = dict(status="intact", attempt=attempt, local_only=local, as_of=meta["as_of"],
                        dates=meta["dates"], missing_dates=meta["missing_dates"],
                        warnings=meta["warnings"], observations=meta["observations"],
                        dataset=meta["dataset"], synthetic=state["synthetic"])
        if reference_attempt is not None:
            if replay or local:
                raise ResearchError("INVALID_ARGUMENTS")
            response["comparison"] = await asyncio.to_thread(_crosscheck, root, state, original, reference_attempt)
        if replay:
            args = original.request
            reply = await budget.execute_locked(root, state, dataset_id=args["dataset_id"],
                        question=args["question"], methodology=args["methodology"], code=original.code,
                        replay_of=attempt, design=args.get("design"))
            last = reply["attempt"]
            original = await asyncio.to_thread(load_authorized, root, state, attempt)
            repeated = await asyncio.to_thread(runs.read, folder, last)
            diff = comparison(original, repeated)
            proof = dict(status="mismatch" if diff else "matched", attempt=attempt,
                         replay_attempt=last, first_difference=diff)
            _write_json(original.path/"verification.json", proof)
            _write_json(repeated.path/"verification.json", proof)
            if diff:
                raise ReplayMismatch("result" if local else diff, last)
            if "replay_limits" in state:
                state["replay_limits"].pop(str(attempt), None)
                _write_json(folder / "budget.json", state)
            response.update(proof)
        if not local:
            response["result"] = original.result["result"]
            response["audit"] = audit(original)
            response["method_review"] = review(original)
            response["sdk"] = original.environment.get("sdk")
        return dict(response, **budget._public(state))
