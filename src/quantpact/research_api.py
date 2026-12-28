"""Transport-independent, read-only aggregate queries over a published market batch."""

from dataclasses import asdict
from pathlib import Path

from . import followup, market, market_boards, market_refresh, market_revisions, market_store
from .common import checksum
from .market_rules import compare_members

QUERIES = (
    "get_market_overview",
    "analyze_breadth",
    "analyze_turnover",
    "analyze_boards",
    "get_followup_results",
)


class ResearchError(Exception):
    """Only the stable code should cross the transport boundary."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _check_source(root, raw):
    try:
        market_store.require_same_source(root, raw)
    except (OSError, ValueError):
        raise ResearchError("BATCH_CHANGED") from None


def _response(tool, data, day, result):
    warning = market_revisions.warning(data, day) if data else ""
    return dict(
        schema_version=1,
        tool=tool,
        batch_digest=data["digest"] if data else None,
        as_of=day,
        source=data["source"] if data else None,
        warnings=[warning] if warning else [],
        result=result,
    )


def get_data_status(root: Path, *, require_publication=False) -> dict:
    """Report the scheduler's recorded state without invoking recovery."""
    try:
        state = market_refresh.read_status(root)
        result = dict(target_day=state.get("target_day"), phase=state.get("phase"), dates=[],
                      coverage=None, revision=None)
        verified = market_store.load_verified(root)
        if not verified:
            return _response("get_data_status", None, None, result)
        data, raw = verified
        dates = sorted(data["days"])
        day = dates[-1]
        if require_publication:
            # Daily admission requires the collector receipt and snapshot to agree.
            # A direct local publication has no collector receipt.
            if data.get("attempt_id") and state.get("phase") != "published":
                raise ResearchError("DAY_UNAVAILABLE")
            if state.get("phase") == "published" and (
                    state.get("published_digest") != data["digest"] or state.get("latest") != day
                    or not state.get("target_day") or state.get("attempt_id") != data.get("attempt_id")):
                raise ResearchError("INVALID_DATA")
            if any(row.get("outcome") == "incomplete" for row in data.get("day_audit", {}).values()):
                raise ResearchError("INVALID_DATA")
        event = market_revisions.latest_event(root, data)
        result.update(
            dates=dates,
            coverage=asdict(compare_members(data["reference"], data["days"][day])),
            revision="none" if not event else "missing" if event.get("missing") else "verified",
        )
        _check_source(root, raw)
        return _response("get_data_status", data, day, result)
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        raise ResearchError("INVALID_DATA") from None


def _facts(view, keys):
    result = {}
    for key in keys:
        fact = view["facts"][key]
        result[key] = dict(asdict(fact), dates=list(fact.dates),
                           raw=None if fact.raw is None else str(fact.raw))
    return result


def _aggregate(root, data, day, tool):
    if tool == "analyze_boards":
        rows = market_boards.rank_day(data["days"][day])
        return dict(boards=[dict(row, change=str(row["change"])) for row in rows])
    if tool == "get_followup_results":
        # A pin can change independently of the published quote batch.
        keys = ("id", "question", "anchor", "status", "target", "groups", "outcome",
                "label", "band", "fixed", "whole", "group")
        items = [{k: row[k] for k in keys if k in row} for row in followup.tracked(root, data, day)]
        return dict(items=items, followup_digest=checksum(items))

    view = market.analyze(data, day)
    if tool == "get_market_overview":
        fields = ("n", "up", "down", "flat", "amount", "indices", "limits")
        return dict({k: view[k] for k in fields}, bins=[list(row) for row in view["bins"]],
                    facts=_facts(view, ["amount." + day, "ratio." + day]))
    if tool == "analyze_breadth":
        keys = ["ratio." + d for d in view["facts"].dates[-20:]]
        return dict(ma=view["ma"], eligible=view["eligible"], facts=_facts(view, keys))
    turnover = view["turnover"]
    return dict(ready=turnover["ready"], reason=turnover["reason"],
                tails=turnover.get("tails", []), facts=_facts(view, turnover["keys"]))


def checked_source(root: Path, as_of, digest, *, discovery=False):
    """Only dataset discovery may omit its cutoff or batch digest."""
    try:
        verified = market_store.load_verified(root)
        if not verified:
            raise ResearchError("NO_DATA")
        data, raw = verified
        if not discovery and data["digest"] != digest:
            raise ResearchError("BATCH_CHANGED")
        if (not discovery or as_of is not None) and (not isinstance(as_of, str) or as_of not in data["days"]):
            raise ResearchError("DAY_UNAVAILABLE")
        event = market_revisions.latest_event(root, data)
        if event and event.get("missing"):
            raise ResearchError("REVISION_UNAVAILABLE")
        return data, raw
    except (ValueError, OSError, LookupError, TypeError, AttributeError, ArithmeticError):
        raise ResearchError("INVALID_DATA") from None


def query(root: Path, tool: str, *, as_of: str, batch_digest: str) -> dict:
    """Require an explicit batch and cutoff. Never fall forward to the latest day."""
    if tool not in QUERIES:
        raise ResearchError("UNKNOWN_TOOL")
    try:
        data, raw = checked_source(root, as_of=as_of, digest=batch_digest)
        result = _aggregate(root, data, as_of, tool)
        _check_source(root, raw)
        return _response(tool, data, as_of, result)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
        raise ResearchError("INVALID_DATA") from None
