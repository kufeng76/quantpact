"""Study grants are earned by a completed local draft and shared within its issue."""
import json
import sqlite3

import pytest

from quantpact.daily_jobs import DailyJobs, JobError
from test_daily_jobs import issue
from quality_support import MODEL, dispatch


STUDY = {"schema_id": "column29", "blocks": [{"text": "导语\n读数\n{{finding:study_observation}}\n解读"}]}


def author(root, article=STUDY, rejected=0):
    jobs = DailyJobs(root, "demo")
    job = jobs.ensure_job(issue()).job_id
    jobs.advance(job, "waiting", 1, "start")
    jobs.advance(job, "researching", 1, "composed_input")
    for rev in range(1, rejected + 2):
        stage = "copy" if rev == 1 else "repair"
        lease = jobs.claim(job, "composing", rev, stage, {"article": STUDY}, model_stage=stage)
        assert jobs.limits(job) == (3, 2)
        if rev <= rejected:
            jobs.complete(lease, {"working": {"article": STUDY}}, "repair")
        else:
            jobs.complete(lease, {"article": article, "request_critique": True}, "check")
    return jobs, job


def edit(jobs, job, rev, *, source=None, article=STUDY):
    lease = jobs.claim(job, "checking", rev, "critique", {"editable": "d"}, model_stage="critique")
    return jobs.complete(lease, {"critique": {"objections": ["issue"]}},
                         redraft={"op": "redraft", "source": rev if source is None else source,
                                  "request_critique": True, "article": article})


@pytest.mark.parametrize("rejected", [0, 1, 2])
def test_study_reviewer_can_repair_three_successive_revisions_and_no_more(tmp_path, rejected):
    jobs, job = author(tmp_path, rejected=rejected)
    assert jobs.limits(job) == (5, 5)
    for n in range(3):
        rev = 1 + rejected + n
        assert edit(jobs, job, rev).revision == rev + 1
        jobs = DailyJobs(tmp_path, "demo")
        assert jobs.budget(job)["repairs_left"] == 4 - rejected - n
    assert edit(jobs, job, rejected + 4).revision == rejected + 4
    assert jobs.budget(job)["model_left"] == 0
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        jobs.claim(job, "checking", rejected + 4, "extra", {}, model_stage="critique")
    jobs.advance(job, "checking", rejected + 4, "verified")
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        jobs.fork(job, "ready", rejected + 4, edit={"op": "title", "request_critique": True})


@pytest.mark.parametrize("draft", [{"schema_id": "article29", "blocks": STUDY["blocks"]},
                                   {"schema_id": "column29", "blocks": [{"text": "{{finding:observation}}"}]}])
def test_old_article_does_not_inherit_study_budget_from_model_input(tmp_path, draft):
    jobs, job = author(tmp_path, draft)
    assert jobs.limits(job) == (3, 2)
    assert edit(jobs, job, 1, article=draft).revision == 2
    assert edit(jobs, job, 2, article=draft).revision == 2


def test_no_extra_writer_repairs_after_shared_study_allowance(tmp_path):
    jobs, job = author(tmp_path, rejected=2)
    assert not jobs.writer_repairs_left(job)
    jobs.advance(job, "checking", 3, "repair")
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        jobs.claim(job, "composing", 4, "repair", {}, model_stage="repair")


def test_no_forged_redraft_or_manual_chain_gets_another_automatic_edit(tmp_path):
    jobs, job = author(tmp_path)
    assert edit(jobs, job, 1, source=2).revision == 1
    jobs.advance(job, "checking", 1, "verified")
    jobs.fork(job, "ready", 1, edit={"op": "title", "request_critique": True, "article": STUDY})
    assert edit(jobs, job, 2).revision == 2
    assert jobs.budget(job)["repairs_left"] == 5


def test_study_quota_not_refilled_by_a_batch_change_or_tampered_copy(tmp_path):
    jobs, job = author(tmp_path)
    assert edit(jobs, job, 1).revision == 2
    new = jobs.ensure_job(issue(batch_digest="b" * 64), previous_digest=issue().batch_digest).job_id
    assert jobs.limits(new) == (5, 5)
    assert jobs.budget(new) == jobs.budget(job)
    with sqlite3.connect(tmp_path/"jobs.sqlite3") as db:
        db.execute("UPDATE steps SET output='{}' WHERE request='copy'")
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        jobs.limits(new)


def test_extra_repairs_are_never_opened_as_writer_leases_or_downgraded_editions(tmp_path):
    jobs, job = author(tmp_path)
    with pytest.raises(JobError, match="INVALID_STEP"):
        jobs.claim(job, "checking", 1, "edit", {}, model_stage="repair")
    legacy = {"schema_id": "column29", "blocks": [{"text": "{{finding:observation}}"}]}
    assert edit(jobs, job, 1, article=legacy).revision == 1


@pytest.mark.parametrize("lost", [None, "facts", "editor"])
def test_quality_replays_full_budget_and_rejects_middle_edit_mutation(workspace, lost):
    from evaluations.r29 import quality
    from test_daily_study_flow import study_reply

    recovery = iter([False, False, False, True, False])
    fixes = iter(["午后收入一亿元", "怎样对照交易名单"])
    titles = iter(["重合名单怎么选", "先看日期还是金额", "名单合并后还能比吗", None])

    def reply(request):
        if request["stage"] == "repair":
            return dict(model=MODEL, id=request["id"], text=json.dumps({"changes": {"title": next(fixes)}}))
        response = study_reply(request)
        payload = json.loads(response["text"])
        if request["stage"] == "copy":
            payload["title"] = "题" * 20
        elif json.loads(request["prompt"].splitlines()[-1])["desk"] == lost and next(recovery):
            return dict(model=MODEL, id=request["id"], error="empty_timeout")
        elif json.loads(request["prompt"].splitlines()[-1])["desk"] == "editor" and (title := next(titles)):
            rows = json.loads(request["prompt"].splitlines()[-1])["fields"]["title"]
            payload.update(objections=[dict(id=rows[0][0], code="scope")],
                           edits=[dict(id=rows[0][0], replacement=title)])
        return response | {"text": json.dumps(payload)}

    status, calls = dispatch(reply, "V2")
    assert status == 0 and len(calls) == 11 + int(bool(lost))
    folder = workspace/"normal/V2"
    row = json.loads((folder/"result.json").read_text())
    assert row["repairs"] == 5 and row["revision"] == 6
    assert row["budget"]["model_left"] == row["budget"]["repairs_left"] == 0
    quality.validate_redraft(folder, row)
    from quantpact.daily_host import preview
    db_path = folder/".local/share/quantpact/daily/jobs.sqlite3"
    with sqlite3.connect(db_path) as conn:
        job, = conn.execute("select id from jobs").fetchone()
    assert preview(db_path.parent, quality.run.ACCOUNT, dict(job_id=job,revision=1))["next_revision"] == 6
    with sqlite3.connect(folder/".local/share/quantpact/daily/jobs.sqlite3") as db:
        clause = " WHERE request='edit' AND rev=5"
        record = json.loads(db.execute("SELECT output FROM steps" + clause).fetchone()[0])
        record["source"] = 3
        raw = json.dumps(record)
        db.execute("UPDATE steps SET output=?,output_hash=?" + clause, (raw, quality.score.digest(raw.encode())))
    with pytest.raises(ValueError):
        quality.validate_redraft(folder, row)
