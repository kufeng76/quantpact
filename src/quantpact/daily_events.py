"""DSH wakes inspect the published batch only. No scheduler or collection writes."""
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import TypeAdapter

from .local_io import private_bytes
from . import market_refresh
from .common import ZONE
from .daily_jobs import JobError
from .daily_policy import DailyPolicy, _effective_settings, allowed_account
from .daily_types import Day, IssueKey
from .research_api import ResearchError, get_data_status
from .schedule import SLOTS


_CALENDAR = TypeAdapter(dict[Day, Literal["OPEN", "CLOSED"]])
_REQUIRED = ("local_research", "background", "model_summary")


def calendar_days(root):
    # Only explicit, dated evidence in the operator's private directory. No weekend heuristic.
    try:
        raw = private_bytes(root / "calendar.json")
    except FileNotFoundError:
        return {}
    return {date.fromisoformat(k): v for k, v in _CALENDAR.validate_json(raw).items()}


def classify_event(status, calendar, policy: DailyPolicy, now: datetime) -> IssueKey | str:
    """A verified, same-day observation is itself evidence of trading that day."""
    if not allowed_account(policy, "local_research", now):
        raise PermissionError
    prefs = _effective_settings(policy.root).preferences
    day = now.astimezone(ZONE).date()
    today = str(day)
    digest = status["batch_digest"]
    if not digest:
        return "NO_DATA"
    result = status["result"]
    actual = status["as_of"]
    if result["phase"] not in (None, "published") or actual > today:
        return "DAY_UNAVAILABLE"
    edition = "daily"
    if calendar.get(day) == "CLOSED":
        if not prefs.weekends:
            return "CLOSED_DISABLED"
        if actual >= today:
            return "INVALID_DATA"
        # Every day after the last observation must be accounted for, including
        # the intervening weekdays of long closures.
        cursor = day
        while str(cursor) > actual:
            if calendar.get(cursor) != "CLOSED":
                return "DAY_UNAVAILABLE"
            cursor -= timedelta(days=1)
        if calendar.get(cursor) == "CLOSED":
            return "INVALID_DATA"
        edition = "explain" if day.weekday() == 6 else "weekly"
    elif actual != today:
        return "DAY_UNAVAILABLE"
    target = result["target_day"] or actual
    if date.fromisoformat(target).isoformat() != target or not actual <= target <= today:
        return "DAY_UNAVAILABLE"
    coverage = result["coverage"]
    dates = result["dates"]
    if (not 1 <= len(dates) <= 24 or dates != sorted(set(dates)) or dates[-1] != actual
            or result["revision"] not in {"none", "verified"} or coverage["reference_duplicates"]
            or coverage["actual_duplicates"] or not coverage["matched"]
            or coverage["matched"] < 9 * coverage["missing"]):
        return "INVALID_DATA"
    return IssueKey(account_alias=policy.account_alias, column=prefs.column, issue_day=today,
                    as_of=actual, edition=edition, batch_digest=digest)


def published_issue(policy, root, now=None, *, unattended=False):
    """Manual and background admission use the same verified issue."""
    now = (now or datetime.now(ZONE)).astimezone(ZONE)
    if not allowed_account(policy, "local_research", now):
        raise PermissionError
    status = get_data_status(root, require_publication=True)
    state = market_refresh.read_status(root)
    if (state.get("phase") != status["result"]["phase"]
            or state.get("target_day") != status["result"]["target_day"]
            or state.get("published_digest", status["batch_digest"]) != status["batch_digest"]
            or state.get("latest", status["as_of"]) != status["as_of"]):
        raise JobError("DAY_UNAVAILABLE")
    result = classify_event(status, calendar_days(policy.root), policy, now)
    if isinstance(result, str):
        raise JobError(result)
    # A closed weekday never satisfies the collector's same-day observation
    # check. Even unchanged quotes are republished with a fresh digest each slot.
    if (unattended and result.edition != "daily" and now.weekday() < 5 and state["automatic"]
            and (now.hour * 100 + now.minute < SLOTS[-1] or state.get("phase") != "published"
                 or not state.get("attempt_id") or state.get("slot") != f"{result.issue_day}-{SLOTS[-1]}"
                 or state.get("target_day") != result.issue_day)):
        raise JobError("CLOSURE_PENDING")
    return result


def previous_article(policy, jobs, *, requested=None):
    """An older edition stays visible only while its actual batch is still current."""
    now = datetime.now(ZONE)
    if not allowed_account(policy, "local_research", now):
        raise PermissionError
    if requested is not None and requested.issue_day >= str(now.date()):
        return None
    column = _effective_settings(policy.root).preferences.column
    view = jobs.previous_article(str(now.date()), column)
    if view:
        issue = jobs.issue_for(view.job_id)
        status = get_data_status(jobs.market_root)
        if (issue.batch_digest == status["batch_digest"] and issue.as_of == status["as_of"]
                and status["result"]["revision"] in {"none", "verified"}):
            return view
    return None


def can_automate(policy, now):
    return bool(policy.model and all(allowed_account(policy, action, now) for action in _REQUIRED))


def automatic_target(policy, now):
    target = _effective_settings(policy.root).automatic
    if (not target or target.model != policy.model or target.account_alias != policy.account_alias
            or not can_automate(policy, now)):
        return None
    return target.session


def wake(controller, now):
    """Deliver one waiting job to a trusted host. Never dispatch from chat or an inbox."""
    session = automatic_target(controller.policy, now)
    if not session:
        return dict(state="off")
    now = now.astimezone(ZONE)
    day = str(now.date())
    hhmm = now.hour * 100 + now.minute
    jobs = controller.jobs
    jobs.expire_pending(day)
    try:
        if hhmm < SLOTS[0] and calendar_days(controller.policy.root).get(now.date()) != "CLOSED":
            return dict(state="waiting", day=day, reason="等待行情，上海时间 16:30 起检查。")
        issue = published_issue(controller.policy, jobs.market_root, now, unattended=True)
    except (ResearchError, OSError, ValueError) as error:
        if isinstance(error, JobError) and error.code == "CLOSED_DISABLED":
            return dict(state="off", reason="已关闭休市稿。")
        late = hhmm >= SLOTS[-1]
        kind = "missing" if late else "waiting"
        first = jobs.record_event(day, kind)
        later = next((s for s in SLOTS if s > hhmm), None)
        tip = f"下次补采时间 {later//100}:{later%100:02}。" if later else "19:30 后仍未就绪，补齐后继续。"
        if isinstance(error, JobError) and error.code == "CLOSURE_PENDING":
            tip = "工作日休市，待 19:30 末次补采完成后再自动准备。"
        return dict(state="waiting", day=day, notify=late and first,
                    reason="等待行情，请核对目标日、批次和休市日历。" + tip)
    if session != automatic_target(controller.policy, now):
        return dict(state="off")
    head = jobs.current_issue(issue)
    view = jobs.ensure_job(issue, previous_digest=head.batch_digest if head else None, unattended=True)
    jobs.record_event(day, "received")
    job = view.job_id
    view = jobs.recover(job)
    ref = dict(day=day, job_id=job, revision=view.revision, state=view.state)
    if view.state not in {"waiting", "researching", "composing", "checking"}:
        return ref
    if (pending := jobs.pending(job)) and pending["model_stage"]:
        return ref | dict(state="in_flight")
    if jobs.revisions(job, "edition", view.revision):
        return ref | dict(reason="作者改稿待打开会话。")
    if view.state == "composing":
        status = controller.status(job)
        if status["next"] != "daily_evidence":
            return ref | dict(reason=status["reason"])
        if status["stage"] == "repair" and not allowed_account(controller.policy, "model_copy", now):
            return ref | dict(reason="返修需要待审稿件许可。")
    return ref | dict(session=session)
