"""Daily side of the meeting. Only the authenticated host can open a real issue."""
from datetime import date, timedelta
from pathlib import Path

from . import editorial_meeting, research_memory as memory, studio_files
from .common import checksum
from .daily_controller import daily_root, published_issue
from .daily_policy import DailyPolicy, _read, allowed_account
from .research_api import checked_source
from .research_datasets import private_dir


def demo():
    # Independent editorial exercise, deliberately distinct from the live queue.
    days = {}
    for i in range(20):
        day = str(date(2026, 6, 1) + timedelta(days=i))
        days[day] = {str(j): ["11" if (i+j) % 6 < 3 else "9", "10", "1"] for j in range(6)}
    return dict(days=days, digest=checksum(days))


def open_desk(root, request, *, target=None):
    if root != daily_root():
        raise PermissionError
    state = _read(root)
    synthetic = state.mode == "rehearsal"
    if state.paused or not synthetic and (not target or target.account == "synthetic"):
        raise PermissionError
    root.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    private_dir(root, create=True)
    market = Path.home()/".local/share/quantpact/market"

    base, current_owner = editorial_meeting.scope(
        root, "daily" if target else "rehearsal", [target.model_dump() if target else None, synthetic])

    def guard():
        config = [memory._generation(root / name) for name in ("operator.json", "wechat-draft.json", "mock-draft.json")]
        current = _read(root)
        if current.paused or current.mode != state.mode:
            raise PermissionError
        if not synthetic:
            policy = DailyPolicy(root, target.account, target.model)
            if not all(allowed_account(policy, a, memory.now()) for a in ("local_research", "reader_draft")):
                raise PermissionError
            config.append(memory._generation(market / "latest.json"))
        return checksum([config,current_owner()])

    generation = guard()
    if synthetic:
        data = demo()
        day = max(data["days"])
        channel = "agent-demo" if not target else "owner-demo"
    else:
        issue = published_issue(DailyPolicy(root, target.account, target.model), market)
        day = issue.as_of
        data, _ = checked_source(market, day, issue.batch_digest)
        channel = checksum([target.model_dump(), issue.issue_day])

    def archives():
        return [] if synthetic else memory.historical(market, day, target, synthetic=False)

    home = studio_files.folder(base, channel, day, create=True)
    return editorial_meeting.run(home, request, data, day, synthetic=synthetic, channel=channel,
                                 generation=generation, guard=guard, archives=archives, model=target is None)
