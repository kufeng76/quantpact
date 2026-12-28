from concurrent.futures import ThreadPoolExecutor

import pytest

from quantpact.daily_types import IssueKey


def issue(**updates):
    fields = dict(account_alias="demo", column="栏目", issue_day="2026-12-25", edition="daily",
                  as_of="2026-12-25", batch_digest="a" * 64)
    return IssueKey(**(fields | updates))


def test_race_sleep_and_revision(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    data = issue()
    def trigger(_):
        return DailyJobs(tmp_path, "demo").ensure_job(data)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = list(pool.map(trigger, range(3)))
    job, = set(jobs)
    store = DailyJobs(tmp_path, "demo")
    job = store.advance(job.job_id, "waiting", 1, "start")
    def claim(_):
        try:
            return store.claim(job.job_id, "researching", 1, "run1", {"recipe": "volume"},
                               research_seconds=30)
        except JobError as exc:
            assert exc.code == "BUSY"
    with ThreadPoolExecutor(max_workers=3) as pool:
        leases = [x for x in pool.map(claim, range(3)) if x is not None]
    lease, = leases
    result = {"fact": "synthetic"}
    store.complete(lease, result, "composed_input")
    restarted = DailyJobs(tmp_path, "demo")
    cached = restarted.claim(job.job_id, "researching", 1, "run1", {"recipe": "volume"},
                             research_seconds=30)
    assert cached.cached and cached.output == result
    assert restarted.usage(job.job_id) == (1, 30)
    assert restarted.view(job.job_id).revision == 1
    revised = issue(batch_digest="b" * 64)
    new = restarted.ensure_job(revised, previous_digest=data.batch_digest)
    assert restarted.ensure_job(data).state == "stale"
    assert restarted.current_issue(revised) == revised
    assert restarted.view(new.job_id).state == "waiting"


def test_expired_local_lease_and_ambiguous_paid_step(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    clock = [100]
    store = DailyJobs(tmp_path, "demo", clock=lambda: clock[0])
    job = store.ensure_job(issue()).job_id
    store.advance(job, "waiting", 1, "start")
    key = (job, "researching", 1, "parse", {})
    lost = store.claim(*key)
    clock[0] += 61
    renewed = store.claim(job, **store.pending(job))
    with pytest.raises(JobError, match="LEASE_LOST"):
        store.complete(lost, {})
    store.complete(renewed, None)
    assert store.claim(*key).cached
    key = (job, "researching", 1, "runner", {})
    store.claim(*key, research_seconds=60)
    clock[0] += 61
    with pytest.raises(JobError, match="STEP_UNKNOWN"):
        store.claim(*key, research_seconds=60)
    assert store.recover(job).state == "blocked"
    store.advance(job, "blocked", 1, "resume")
    with pytest.raises(JobError, match="STEP_UNKNOWN"):
        store.claim(*key, research_seconds=60)
    assert store.usage(job) == (1, 60)


def test_budget_survives_revision_and_next_issue_is_independent(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    original = issue()
    job = store.ensure_job(original).job_id
    store.advance(job, "waiting", 1, "start")
    for idx in range(5):
        lease = store.claim(job, "researching", 1, str(idx), {}, research_seconds=60)
        store.complete(lease, {})
    updated = issue(batch_digest="b" * 64)
    new = store.ensure_job(updated, previous_digest=original.batch_digest)
    store.advance(new.job_id, "waiting", 1, "start")
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        store.claim(new.job_id, "researching", 1, "again", {}, research_seconds=1)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        store.ensure_job(issue(batch_digest="c" * 64), previous_digest=original.batch_digest)
    assert store.ensure_job(issue(as_of="2026-12-24", batch_digest="d" * 64)).state == "stale"
    assert store.current_issue(original) == updated
    tomorrow = issue(issue_day="2026-12-26")
    assert store.usage(store.ensure_job(tomorrow).job_id) == (0, 0)


def test_missing_data_status_scoping_and_cancel(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    job = store.ensure_job(issue()).job_id
    assert store.advance(job, "waiting", 1, "block").state == "blocked"
    other = DailyJobs(tmp_path, "other")
    with pytest.raises(JobError, match="JOB_NOT_FOUND"):
        other.advance(job, "blocked", 1, "resume")
    assert store.view(job).state == "blocked"
    store.advance(job, "blocked", 1, "resume")
    store.advance(job, "waiting", 1, "start")
    lease = store.claim(job, "researching", 1, "x", {}, research_seconds=5)
    store.advance(job, "researching", 1, "cancel")
    with pytest.raises(JobError, match="LEASE_LOST"):
        store.complete(lease, {})
    assert store.usage(job) == (1, 5)


def test_storage_full_does_not_commit_partial_charge(tmp_path, monkeypatch):
    import sqlite3
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    job = store.ensure_job(issue()).job_id
    store.advance(job, "waiting", 1, "start")
    connect = sqlite3.connect
    def limited(*args, **kwargs):
        db = connect(*args, **kwargs)
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={pages}")
        return db
    monkeypatch.setattr(sqlite3, "connect", limited)
    with pytest.raises(JobError, match="DISK_FULL"):
        store.claim(job, "researching", 1, "x", "a" * 100000, research_seconds=60)
    assert store.usage(job) == (0, 0)
    assert store.claim(job, "researching", 1, "x", {}, research_seconds=60).token


def test_recovery_never_retries_unknown_upload(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    clock = [1]
    store = DailyJobs(tmp_path, "demo", clock=lambda: clock[0])
    job = store.ensure_job(issue()).job_id
    transitions = [("waiting", "start"), ("researching", "composed_input"),
                   ("composing", "check"), ("checking", "verified")]
    for state, event in transitions:
        store.advance(job, state, 1, event)
    digest = "c" * 64
    with pytest.raises(JobError, match="APPROVAL_REQUIRED"):
        store.begin_sync(job, 1, digest, lambda *args: False)
    assert store.begin_sync(job, 1, digest, lambda *args: True).state == "syncing"
    clock[0] += 61
    assert store.recover(job).state == "sync_unknown"
    new = store.ensure_job(issue(batch_digest="b" * 64), previous_digest="a" * 64)
    for state, event in transitions:
        store.advance(new.job_id, state, 1, event)
    with pytest.raises(JobError, match="SYNC_UNKNOWN"):
        store.begin_sync(new.job_id, 1, digest, lambda *args: True)
    with pytest.raises(JobError, match="RECEIPT_UNVERIFIED"):
        store.record_receipt(job, 1, digest, "proof", lambda *args: False)
    assert store.record_receipt(job, 1, digest, "proof", lambda *args: True).state == "saved_draft"


def test_cached_result_integrity_and_revision_cas(tmp_path):
    import sqlite3
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    job = store.ensure_job(issue()).job_id
    store.advance(job, "waiting", 1, "start")
    key = (job, "researching", 1, "parse", {})
    store.complete(store.claim(*key), {"test": 1}, "composed_input")
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        store.claim(*key[:-1], {"different": 1})
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE steps SET output='{}'")
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        store.claim(*key)
    store.advance(job, "composing", 1, "check")
    store.advance(job, "checking", 1, "verified")
    assert store.advance(job, "ready", 1, "revise").revision == 2
    with pytest.raises(JobError, match="STATE_CHANGED"):
        store.advance(job, "composing", 1, "check")


def test_optional_market_boundary_reads_published_data_only(tmp_path, monkeypatch):
    from quantpact import daily_jobs

    market = tmp_path / "empty_market"
    store = daily_jobs.DailyJobs(tmp_path / "ledger", "demo", market_root=market)
    with pytest.raises(daily_jobs.JobError, match="NO_DATA"):
        store.ensure_job(issue())
    assert store.current_issue(issue()) is None
    assert not market.exists()
    monkeypatch.setattr(daily_jobs, "get_data_status", lambda root: {
        "batch_digest": issue().batch_digest, "result": {"dates": [issue().as_of]}})
    job = store.ensure_job(issue()).job_id
    assert store.issue_for(job) == issue()
    monkeypatch.setattr(daily_jobs, "get_data_status", lambda root: {
        "batch_digest": "b" * 64, "result": {"dates": [issue().as_of]}})
    with pytest.raises(daily_jobs.JobError, match="BATCH_CHANGED"):
        store.advance(job, "waiting", 1, "start")


def test_model_and_run_count_limits_are_durable(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    job = store.ensure_job(issue()).job_id
    store.advance(job, "waiting", 1, "start")
    for index in range(10):
        store.complete(store.claim(job, "researching", 1, str(index), {}, research_seconds=1), {})
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        store.claim(job, "researching", 1, "extra-run", {}, research_seconds=1)
    store.advance(job, "researching", 1, "composed_input")
    for request, stage in enumerate(("outline", "copy", "critique", "repair", "repair")):
        store.complete(store.claim(job, "composing", 1, f"m{request}", {}, model_stage=stage), {})
    for extra in ("copy", "repair"):
        with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
            store.claim(job, "composing", 1, extra, {}, model_stage=extra)


def test_unpublished_first_issue_cannot_poison_head(tmp_path, monkeypatch):
    from quantpact import daily_jobs

    published = issue(as_of="2026-12-24", batch_digest="b" * 64)
    monkeypatch.setattr(daily_jobs, "get_data_status", lambda _: {
        "batch_digest": published.batch_digest, "result": {"dates": [published.as_of]}})
    store = daily_jobs.DailyJobs(tmp_path / "ledger", "demo", market_root=tmp_path / "market")
    with pytest.raises(daily_jobs.JobError, match="BATCH_CHANGED"):
        store.ensure_job(issue())
    assert store.current_issue(published) is None
    assert store.ensure_job(published).state == "waiting"


def test_pre_repair_verification_cannot_approve_repaired_text(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    store = DailyJobs(tmp_path, "demo")
    job = store.ensure_job(issue()).job_id
    for state, event in (("waiting", "start"), ("researching", "composed_input"), ("composing", "check")):
        store.advance(job, state, 1, event)
    assert store.advance(job, "checking", 1, "repair").revision == 2
    store.advance(job, "composing", 2, "check")
    with pytest.raises(JobError, match="STATE_CHANGED"):
        store.advance(job, "checking", 1, "verified")
    assert store.advance(job, "checking", 2, "verified").revision == 2


def test_same_account_refuses_second_operator_on_reopen(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    owner = DailyJobs(tmp_path, "demo", operator_id="alice")
    job = owner.ensure_job(issue()).job_id
    owner.advance(job, "waiting", 1, "start")
    owner.complete(owner.claim(job, "researching", 1, "run", {}, research_seconds=12), {})
    with pytest.raises(JobError, match="OPERATOR_MISMATCH"):
        DailyJobs(tmp_path, "demo", operator_id="bob")
    with pytest.raises(JobError, match="OPERATOR_MISMATCH"):
        DailyJobs(tmp_path, "demo")
    reopened = DailyJobs(tmp_path, "demo", operator_id="alice")
    assert reopened.usage(job) == (1, 12)
    assert reopened.ensure_job(issue()).job_id == job


def test_ensure_job_shortcut_validates_first_market_batch(tmp_path, monkeypatch):
    from quantpact import daily_jobs

    published = issue(as_of="2026-12-24", batch_digest="b" * 64)
    market_root = tmp_path / "market"

    def status(root):
        assert root == market_root
        return {"batch_digest": published.batch_digest, "result": {"dates": [published.as_of]}}

    monkeypatch.setattr(daily_jobs, "get_data_status", status)
    ledger = tmp_path / "ledger"
    with pytest.raises(daily_jobs.JobError, match="BATCH_CHANGED"):
        daily_jobs.ensure_job(ledger, issue(), market_root=market_root)
    assert daily_jobs.ensure_job(ledger, published, market_root=market_root).state == "waiting"


def test_reclaimed_critique_checks_same_pairs_as_checkpoint(tmp_path):
    from quantpact.daily_jobs import DailyJobs, JobError

    jobs = DailyJobs(tmp_path, "demo")
    job = jobs.ensure_job(issue()).job_id
    for state, event in [("waiting", "start"), ("researching", "composed_input"), ("composing", "check")]:
        jobs.advance(job, state, 1, event)
    key = job, "checking", 1, "critique", {}
    lease = jobs.claim(*key, model_stage="critique")
    jobs.complete(lease, {"edits": {"pairs": ["changed"]}, "pairs": ["original"]})
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        jobs.checkpoint(job, 1, "critique")
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        jobs.claim(*key, model_stage="critique")
