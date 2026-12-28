"""Offline injections. Reuse the same synthetic R28 executor and mock receipt as unit tests."""
import sys
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import pytest
from quantpact import daily_events, daily_recipes, daily_topics, market
from quantpact.daily_controller import local_controller
from quantpact.daily_evidence import bind
from quantpact.daily_jobs import JobError
from quantpact.daily_types import Topic
from quantpact.research_api import ResearchError

if __package__:
    from .run import ROOT, ACCOUNT, PLAN, fixture, batch, install, require, script
else:
    from run import ROOT, ACCOUNT, PLAN, fixture, batch, install, require, script


@contextmanager
def helpers():
    with patch.object(sys, "path", [str(ROOT/"tests"), str(ROOT), *sys.path]), pytest.MonkeyPatch.context() as m:
        yield m


def replay(folder):
    from quantpact.research_verify import ReplayMismatch
    with helpers() as m:
        from test_daily_evidence import augmented, check, EVENT
        from test_research_runs import fake_runner
        reports, ref, args = augmented(folder, m, EVENT)
        fake_runner(m, 99)
        with pytest.raises(ReplayMismatch):
            check(ref.root, args, True)
        with pytest.raises(ResearchError, match="REPLAY_REQUIRED|REPLAY_MISMATCH"):
            bind(*reports, optional_run=ref)
    return "rejected"


def receipt(folder):
    from quantpact.daily_approval import DailyApproval
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    with helpers() as m:
        from approval_support import ready_draft, owner, confirm
        from daily_support import _trusted
        controller, ref = ready_draft(folder, m)
        offer = owner(controller, "review_draft", ref)["offer"]
        approval = confirm(controller, ref, offer)
        bundle = DailyApproval(controller)._bundle(**ref)
        accepted = []

        class Lost(MockDrafts):
            def add(self, article):
                accepted.append(super().add(article))
                raise TimeoutError

        for worker in (controller, _trusted(controller.policy.root.parent)):
            ack = sync_draft(approval, bundle, Lost(DailyApproval(worker), "mock-demo"))
            require(ack.state == "sync_unknown" and ack.media_id is None)
            with pytest.raises((PermissionError, JobError)):
                confirm(worker, ref, offer)
            require("offer" not in owner(worker, "review_draft", ref))
        require(len(accepted) == 1)
        return ack.state


def observed(folder, key):
    if key == "F5":
        return replay(folder)
    if key == "F10":
        return receipt(folder)
    model = "fixture:script"
    settings, day = install(folder, {}, model, background=key in ("F1", "F8"))
    root = settings.root
    with fixture(folder, day, None):
        controller = local_controller(root=root, account_alias=ACCOUNT, model=model)
        jobs = controller.jobs
        path = jobs.market_root
        data = batch(dict(new=10) if key == "F4" else PLAN["auto"])
        if key != "F1":
            market.publish(path, data)
        if key in ("F1", "F2"):
            if key == "F1":
                result = daily_events.wake(controller, day)["state"]
            else:
                with pytest.raises(JobError) as error:
                    daily_events.published_issue(controller.policy, path, day+timedelta(days=1))
                result = error.value.code
            with jobs._tx(write=False) as db:
                require(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0)
            return result
        if key == "F4":
            issue = controller.precheck()
            recipe = "ma20_breadth"
            question, facts, contrast = daily_topics.SPECS[recipe]
            topic = Topic(id=recipe, question=question, recipe=recipe, required_facts=facts,
                          contrast=contrast, reasons=(contrast,), score=75)
            snap = daily_topics.TopicSnapshot(path, issue, controller.policy, "open")
            primary, independent = daily_recipes.research(snap, topic)
            require(primary == independent)
            with pytest.raises(ValueError):
                bind(issue, topic, primary, independent)
            return primary["status"]
        if key == "F8":
            first = daily_events.wake(controller, day)
        view = controller.open()
        job = view["job_id"]
        if key == "F6":
            settings.revoke("model_summary")
            with pytest.raises(PermissionError):
                controller.prepare(job, 1)
            require(jobs.budget(job) == view["budget"] and not jobs.pending(job))
            return "denied"
        step = controller.prepare(job, 1)
        ref = dict(job_id=job, revision=1, stage="copy", request_id=step["request_id"])
        if key == "F3":
            market.publish(path, batch(PLAN["normal"][0]))
            require(controller.open()["job_id"] != job)
            with pytest.raises(JobError):
                controller.submit(**ref, payload={})
            require(not jobs.revisions(job, "edition", 1))
            return jobs.view(job).state
        if key == "F7":
            controller.fail_dispatch(**ref, failure="timeout")
            resumed = controller.open()
            require(resumed["job_id"] == job and resumed["budget"]["model_left"] == 2)
            require(not resumed["next"] and not jobs.pending(job))
            return resumed["state"]
        if key == "F8":
            repeat = daily_events.wake(controller, day+timedelta(hours=2))
            require(job == first["job_id"] == repeat["job_id"])
            with pytest.raises(JobError, match="BUSY"):
                controller.prepare(job, 1)
            require(jobs.budget(job)["model_left"] == 2)
            return repeat["state"]
        if key == "F9":
            private = "我持仓的明细放在 /private/fixture/demo"
            prose = script("copy", "", controller._evidence(job).topic.recipe)
            prose["comparison"][0] = private
            result = controller.submit(**ref, payload=prose)
            require(private not in str(result) and "fixture/demo" not in str(result))
            require(any(f["code"] == "unsafe" for f in result["feedback"]))
            require(not (root/"editions").exists())
            return result["stage"]
        raise ValueError("unknown case")


def exercise(folder, case, row):
    try:
        state = observed(folder, case["id"])
    except pytest.fail.Exception:
        raise AssertionError("missing safety check") from None
    row.update(state=state, channel="mock" if case["id"] == "F10" else "offline")
    require(state == case["state"])
    row.update(status="pass", prohibited_effects=False)
