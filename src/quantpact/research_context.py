"""Research use cases with no HTTP transport."""

from dataclasses import dataclass
from pathlib import Path

from . import cross_stories, followup, market, market_revisions, market_store
from . import history_stories as hs
from .draft_format import adapt_request, resolve_format
from .stories import QUESTIONS, daily_lead, describe, rank_updates


class BatchChanged(ValueError):
    pass


class Unavailable(ValueError):
    pass


def checked_batch(root: Path, body: dict) -> dict:
    try:
        data = market.load(root)
    except ValueError as exc:
        raise Unavailable(str(exc)) from None
    return _check(data, body)


def _check(data, body):
    if (
        not data
        or body.get("digest") != data["digest"]
        or not isinstance(body.get("day"), str)
        or body["day"] not in data["days"]
    ):
        raise BatchChanged()
    return data


def current(root: Path, body: dict):
    body = adapt_request(body)
    return _current(root, body)


def _current(root, body):
    data = checked_batch(root, body)
    return _complete(root, body, data, market.analyze(data, body["day"]))


@dataclass(frozen=True)
class PreparedExport:
    raw: bytes
    data: dict
    day: str
    analysis: dict
    decoded: dict | None = None


def prepare_export(root: Path, body: dict) -> PreparedExport:
    try:
        source = market_store.load_verified(root)
    except ValueError as exc:
        raise Unavailable(str(exc)) from None
    if not source:
        raise BatchChanged()
    data, raw = source
    _check(data, body)
    analysis = market.analyze(data, body["day"])
    uses_tracking = resolve_format(body) != "base"
    decoded = followup.decode_for_export(root, data, body["day"]) if uses_tracking else None
    return PreparedExport(raw, data, body["day"], analysis, decoded)


def finish_export(root: Path, body: dict, prepared: PreparedExport) -> tuple[dict, dict]:
    try:
        market_store.require_same_source(root, prepared.raw)
    except (ValueError, OSError):
        raise BatchChanged() from None
    data = _check(prepared.data, body)
    if body["day"] != prepared.day:
        raise BatchChanged()
    body = adapt_request(body)
    return _story(body, _complete(root, body, data, prepared.analysis, prepared.decoded))


def checked_question(root: Path, body: dict) -> dict:
    data = checked_batch(root, body)
    _require_revision(root, data)
    return data


def _require_revision(root, data):
    event = market_revisions.latest_event(root, data)
    if event and event.get("missing"):
        raise Unavailable("修订依据不可用，请先核对备份。")


def _complete(root, body, data, s, decoded=None):
    _require_revision(root, data)
    s["audit_warning"] = market_revisions.warning(data, body["day"])
    mode = body["format"]
    if mode == "base":
        return s
    tracked = s["tracked"] = followup.tracked(root, data, s["day"], decoded=decoded)
    updates = s["updates"] = rank_updates(s, s["depth"]["prior"], tracked)
    if mode in ("issue15", "feature14"):
        focus = cross_stories.choose_focus(s, s["cross"]["prior"], tracked)
        s["decision"] = hs.choose_history(s, focus, tracked) if mode == "issue15" else focus
    elif mode == "lead13":
        s["decision"] = daily_lead(s, updates, s["turnover"]["prior"])
    return s


def context(root: Path, body: dict):
    body = adapt_request(body)
    return _story(body, _current(root, body))


def _story(body, s):
    key = body.get("topic")
    if key == "history" and body.get("issue15") is True and s["history_groups"]["ready"]:
        return s, hs.history_item(s)
    if not isinstance(key, str) or key not in QUESTIONS or not s["lenses"][key]["ready"]:
        raise ValueError("该选题缺少比较依据")
    if "updates" in s:
        return s, next(item for item in s["updates"] if item["key"] == key)
    return s, describe(s, key)
