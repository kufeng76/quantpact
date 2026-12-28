import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from quantpact import market_store, research_budget as budget
from quantpact.daily_policy import DailyPolicy, Grant, OperatorSettings
from quantpact.daily_check import recheck
from quantpact.daily_recipes import compute
from quantpact.daily_topics import SPECS
from quantpact.research_api import ResearchError
from test_daily_recipes import batch, example, topic
from test_research_report import EVENT
from test_research_runs import setup_run
from test_research_verify import check


def inputs(recipe="ma20_breadth"):
    issue, data = batch(example())
    selected = topic(recipe)
    return issue, selected, compute(issue, selected, data), recheck(issue, selected, data)


def augmented(tmp_path, monkeypatch, result, *, reader=True, planned=True):
    from quantpact.daily_evidence import AuthorizedAttempt

    root, args, folder = setup_run(tmp_path, synthetic=True, allow_reader_draft=reader,
                                   plan_replays=planned)
    async def execute(*args, **kwargs):
        return result
    monkeypatch.setattr(budget.runner, "execute", execute)
    selected = topic("volume_breadth")
    args["question"] = selected.question
    asyncio.run(budget.run_research(root, **args))
    data, _ = market_store.load_verified(root)
    issue, _ = batch(data["days"])
    issue = issue.model_copy(update={"issue_day": max(data["days"]), "batch_digest": data["digest"]})
    settings = OperatorSettings(tmp_path / "policy")
    settings.set_mode("live")
    for action in ("local_research", "autonomous_research", "reader_draft"):
        settings.set_grant(Grant(action=action, account_alias=issue.account_alias, basis="合成演练",
                           expires_at=datetime.now(timezone.utc)+timedelta(hours=1), enabled=True, licensed=True))
    ref = AuthorizedAttempt(root, args["run_id"], 1, DailyPolicy(settings.root, issue.account_alias, None))
    return (issue, selected, compute(issue, selected, data), recheck(issue, selected, data)), ref, args


def test_replay_is_not_corroboration(tmp_path, monkeypatch):
    from quantpact.daily_evidence import bind

    reports, ref, args = augmented(tmp_path, monkeypatch, {"metrics": {"unknown": 5}})
    assert check(ref.root, args, True)["status"] == "matched"
    with pytest.raises(ResearchError, match="INSUFFICIENT_EVIDENCE"):
        bind(*reports, optional_run=ref)


@pytest.mark.parametrize("recipe", SPECS)
def test_standard_evidence_is_frozen_repeatable_and_offline(recipe, monkeypatch):
    from quantpact.daily_evidence import bind, evidence_digest

    def forbidden(*args, **kwargs):
        pytest.fail("标准研究访问容器")
    monkeypatch.setattr(budget.runner, "execute", forbidden)
    args = inputs(recipe)
    evidence = bind(*args)
    assert evidence_digest(evidence) == evidence_digest(bind(*args))
    assert all(isinstance(s.fact_ids, tuple) for s in evidence.series)
    facts = {f.id: f for f in evidence.facts}
    if recipe == "ma20_breadth":
        assert facts["ma_not_above"].value == facts["ma_missing"].value == "3"
        assert facts["ma_eligible"].value == "7"
    args[2]["facts"].clear()
    assert facts.keys() >= set(evidence.topic.required_facts)


@pytest.mark.parametrize("fault", ["same_origin", "dictionary", "mismatch", "bool", "future", "date",
                                    "fact_id", "dangling", "repeated", "mixed_units", "missing",
                                    "extra", "question", "denominator", "duplicate_checks"])
def test_invalid_contract_cannot_bind(fault):
    from quantpact.daily_evidence import bind

    issue, selected, primary, control = inputs()
    if fault == "same_origin":
        control = primary
    elif fault == "dictionary":
        primary = dict(primary)
    elif fault == "mismatch":
        control["facts"]["ma_missing"]["value"] = "0"
    elif fault == "question":
        selected = selected.model_copy(update={"question": "替换后的问题"})
    for report in (primary, control):
        fact = report["facts"]["ma_above"]
        if fault == "bool":
            fact["scale"] = False
        elif fault == "future":
            fact["as_of"] = "2099-01-01"
        elif fault == "date":
            fact["comparison"] = "2025-02-30"
        elif fault == "fact_id":
            fact["id"] = "wrong"
        elif fault == "dangling":
            report["series"][0]["fact_ids"][0] = "unknown"
        elif fault == "repeated":
            report["series"].append(deepcopy(report["series"][0]))
        elif fault == "mixed_units":
            report["series"][0]["fact_ids"][0] = "ma_above"
        elif fault == "missing":
            fact.update(status="missing", value=None)
        elif fault == "extra":
            report["private"] = "额外属性"
        elif fault == "question":
            report["topic"] = selected.model_dump(mode="json")
        elif fault == "denominator":
            report["facts"]["ma_share"]["denominator"] = "10"
        elif fault == "duplicate_checks":
            report["checks"].append(deepcopy(report["checks"][0]))
    with pytest.raises(ValueError):
        bind(issue, selected, primary, control)


def test_original_only_active_grant_same_scope_and_retained_proof(tmp_path, monkeypatch):
    from quantpact.daily_evidence import bind

    reports, ref, args = augmented(tmp_path, monkeypatch, EVENT)
    with pytest.raises(ResearchError, match="REPLAY_REQUIRED"):
        bind(*reports, optional_run=ref)
    check(ref.root, args, True)
    proof = bind(*reports, optional_run=ref)
    assert {f.id: f.value for f in proof.facts if f.id.startswith("sample_")} == {
        "sample_increased": "2", "sample_decreased": "1", "sample_unchanged": "16"}
    assert proof.series[-1].fact_ids == ("sample_increased", "sample_decreased", "sample_unchanged")
    assert proof.checks[-1].id == "autonomous_research"
    assert "合成" in proof.checks[-1].detail and ref.run_id not in proof.model_dump_json()
    assert budget.current(ref.root)["attempts"] == 2
    with pytest.raises(ResearchError, match="ORIGINAL_REQUIRED"):
        bind(*reports, optional_run=replace(ref, attempt=2))
    with pytest.raises(ResearchError, match="BATCH_CHANGED"):
        bind(*inputs("volume_breadth"), optional_run=ref)
    OperatorSettings(ref.policy.root).revoke("autonomous_research")
    with pytest.raises(PermissionError):
        bind(*reports, optional_run=ref)
    other = budget.start(ref.root, "sha256:"+"a"*64)
    assert budget.current(ref.root)["run_id"] == other["run_id"]
    asyncio.run(budget.close(ref.root))
    assert budget.current(ref.root) is None
    assert (ref.root.parent / "research" / ref.run_id / "attempt-02" / "verification.json").is_file()


@pytest.mark.parametrize("case", ["wrong_topic", "no_reader", "no_reservation", "budget"])
def test_augmented_preconditions(tmp_path, monkeypatch, case):
    from quantpact.daily_evidence import bind

    metrics = {"metrics": {"count": 11, "max": 4}} if case == "wrong_topic" else EVENT
    reports, ref, args = augmented(tmp_path, monkeypatch, metrics, reader=case != "no_reader",
                                   planned=case != "no_reservation")
    if case == "budget":
        import json
        state = tmp_path / "research" / ref.run_id / "budget.json"
        state.write_text(json.dumps(dict(json.loads(state.read_text()), seconds_left=0)))
        with pytest.raises(ResearchError, match="BUDGET_EXHAUSTED"):
            check(ref.root, args, True)
        error = "REPLAY_REQUIRED"
    else:
        check(ref.root, args, True)
        error = {"wrong_topic": "INSUFFICIENT_EVIDENCE", "no_reader": "DRAFT_DENIED",
                 "no_reservation": "REPLAY_PLAN_REQUIRED"}[case]
    with pytest.raises(ResearchError, match=error):
        bind(*reports, optional_run=ref)


@pytest.mark.parametrize("fault", ["ma_partition", "scope_denominator", "unscaled", "tuple_refs", "dated_id"])
def test_shared_encoding_mistakes_fail_closed(fault):
    from quantpact.daily_evidence import bind

    issue, selected, primary, control = inputs()
    for report in (primary, control):
        facts = report["facts"]
        if fault == "ma_partition":
            facts["ma_missing"]["value"] = "6"
        elif fault == "scope_denominator":
            facts["ma_share"].update(value="40", numerator="4", denominator="10")
        elif fault == "unscaled":
            facts["ma_share"]["scale"] = 0
        elif fault == "tuple_refs":
            line = report["series"][0]
            line["fact_ids"] = tuple(line["fact_ids"])
        elif fault == "dated_id":
            dated = next(k for k in facts if k.startswith("up_share_"))
            facts[dated]["as_of"] = issue.as_of
    with pytest.raises(ValueError):
        bind(issue, selected, primary, control)

def test_missing_historical_point_survives_without_becoming_zero():
    from quantpact.daily_evidence import bind

    days = example()
    days["2025-01-21"] = deepcopy(days["2025-01-20"])
    days["2025-01-01"] = {"688999.SH": ["10", "10", "0"]}
    issue, data = batch(days)
    selected = topic("ma20_breadth")
    evidence = bind(issue, selected, compute(issue, selected, data), recheck(issue, selected, data))
    point = next(f for f in evidence.facts if f.id == "previous_ma_share")
    assert point.value is None and point.status == "missing" and point.denominator == "0"
    assert "previous_ma_share" in next(s.fact_ids for s in evidence.series if s.id == "ma_history")


def test_unavailable_runner_leaves_standard_path_usable(tmp_path, monkeypatch):
    from quantpact.daily_evidence import bind

    reports, ref, args = augmented(tmp_path, monkeypatch, EVENT)

    async def offline(*args, **kwargs):
        raise ResearchError("RUNNER_UNAVAILABLE")

    monkeypatch.setattr(budget.runner, "execute", offline)
    with pytest.raises(ResearchError, match="RUNNER_UNAVAILABLE"):
        check(ref.root, args, True)
    with pytest.raises(ResearchError, match="NOT_REPRODUCIBLE|REPLAY_REQUIRED"):
        bind(*reports, optional_run=ref)
    assert bind(*reports).checks[-1].id == "independent"


def test_two_jobs_finish_and_recover_owned_only(tmp_path, monkeypatch):
    from quantpact.daily_jobs import DailyJobs
    from quantpact.daily_evidence import bind

    reports, ref, args = augmented(tmp_path, monkeypatch, EVENT)
    check(ref.root, args, True)
    issue = reports[0]
    jobs_root = tmp_path / "jobs"
    def reopen():
        return DailyJobs(jobs_root, issue.account_alias, market_root=ref.root)
    jobs = reopen()
    def begin(column):
        job = jobs.ensure_job(issue.model_copy(update={"column": column}))
        return jobs.advance(job.job_id, "waiting", 1, "start").job_id
    a, b = begin("借用一"), begin("借用二")
    for job in (a, b):
        jobs.attach_research(job, ref.run_id)
        job_issue = jobs.issue_for(job)
        data, _ = market_store.load_verified(ref.root)
        primary, control = compute(job_issue, reports[1], data), recheck(job_issue, reports[1], data)
        assert bind(job_issue, reports[1], primary, control,
                    optional_run=replace(ref, job_id=job)).checks[-1].id == "autonomous_research"
    jobs.advance(a, "researching", 1, "composed_input")
    reopen().advance(b, "researching", 1, "cancel")
    assert budget.current(ref.root)["run_id"] == ref.run_id
    assert not (ref.root.parent / "research" / "retained" / ref.run_id).exists()

    grant = budget.start(ref.root, "sha256:" + "a"*64, allow_reader_draft=True,
                         synthetic=True, plan_replays=True)["run_id"]
    owner, other = begin("独占"), begin("另一任务")
    jobs.attach_research(owner, grant, assign_to_job=True)
    with pytest.raises(ResearchError, match="RESEARCH_OWNED"):
        jobs.attach_research(other, grant)
    ds = budget.prepare(ref.root, run_id=grant, dataset="market_daily_summary", as_of=issue.as_of,
                        batch_digest=issue.batch_digest, observations=20)
    run = dict(args, run_id=grant, dataset_id=ds["dataset_id"])
    asyncio.run(budget.run_research(ref.root, **run))
    check(ref.root, run, True)
    for unauthorized in (replace(ref, run_id=grant), replace(ref, run_id=grant, job_id=other)):
        with pytest.raises(ResearchError, match="RESEARCH_OWNED|RESEARCH_REQUIRED"):
            bind(*reports, optional_run=unauthorized)
    owned = replace(ref, run_id=grant, job_id=owner)
    with pytest.raises(ResearchError, match="RESEARCH_REQUIRED"):
        bind(*reports, optional_run=owned)
    job_issue = jobs.issue_for(owner)
    selected = reports[1]
    proof = bind(job_issue, selected, compute(job_issue, selected, data), recheck(job_issue, selected, data),
                 optional_run=owned)
    assert proof.checks[-1].id == "autonomous_research"
    jobs.advance(other, "researching", 1, "cancel")
    assert budget.current(ref.root)["run_id"] == grant
    # Restart after committing the terminal state, before the post-commit cleanup.
    monkeypatch.setattr(jobs, "_settle_research", lambda db, job_ids: None)
    jobs.advance(owner, "researching", 1, "cancel")
    assert budget.current(ref.root)["run_id"] == grant
    reopen()
    assert budget.current(ref.root) is None
    retained = ref.root.parent / "research" / "retained" / grant
    assert (retained / "attempt-01" / "verification.json").is_file()
    assert (retained / "attempt-02" / "result.json").is_file()
    reopen()
    assert (retained / "manifest.json").is_file()


def test_matched_counts_require_same_event_dates(tmp_path, monkeypatch):
    from quantpact.daily_evidence import bind

    reports, ref, args = augmented(tmp_path, monkeypatch, EVENT)
    check(ref.root, args, True)
    # Same two engines, same counts and follow-up totals, shifted historical turnover peak.
    for report in reports[2:]:
        facts = report["facts"]
        facts["turnover_2026-11-25"]["value"] = "10"
        facts["turnover_2026-12-04"]["value"] = "15.5"
    with pytest.raises(ResearchError, match="INSUFFICIENT_EVIDENCE"):
        bind(*reports, optional_run=ref)


def test_borrow_cannot_be_promoted_and_replacement_survives(tmp_path, monkeypatch):
    from quantpact.daily_jobs import DailyJobs

    reports, ref, _ = augmented(tmp_path, monkeypatch, EVENT)
    jobs = DailyJobs(tmp_path / "jobs", reports[0].account_alias, market_root=ref.root)
    first, second = (jobs.ensure_job(reports[0].model_copy(update={"column": c})).job_id
                     for c in ("甲", "乙"))
    for job in (first, second):
        jobs.advance(job, "waiting", 1, "start")
    def new_grant():
        return budget.start(ref.root, "sha256:"+"a"*64, plan_replays=True)["run_id"]
    shared = new_grant()
    jobs.attach_research(first, shared)
    with pytest.raises(ResearchError, match="RESEARCH_OWNED"):
        jobs.attach_research(second, shared, assign_to_job=True)
    owned = new_grant()
    jobs.attach_research(second, owned, assign_to_job=True)
    latest = new_grant()
    jobs.advance(second, "researching", 1, "composed_input")
    assert budget.current(ref.root)["run_id"] == latest
    assert (ref.root.parent / "research" / "retained" / owned / "manifest.json").is_file()


@pytest.mark.parametrize("failure", [OSError("private /path"), ResearchError("EVIDENCE_CHANGED")])
def test_retention_failure_is_visible_only_on_affected_job(tmp_path, monkeypatch, failure):
    from quantpact.daily_jobs import DailyJobs
    from quantpact import research_runs

    reports, ref, _ = augmented(tmp_path, monkeypatch, EVENT)
    issue = reports[0]
    def reopen():
        return DailyJobs(tmp_path / "jobs", issue.account_alias, market_root=ref.root)
    jobs = reopen()
    owner = jobs.ensure_job(issue).job_id
    ordinary = jobs.ensure_job(issue.model_copy(update={"column": "标准配方"})).job_id
    jobs.advance(owner, "waiting", 1, "start")
    grant = budget.start(ref.root, "sha256:"+"a"*64, plan_replays=True)["run_id"]
    jobs.attach_research(owner, grant, assign_to_job=True)
    calls = []
    def broken(folder):
        calls.append(folder)
        raise failure
    with monkeypatch.context() as patch:
        patch.setattr(research_runs, "retain", broken)
        assert jobs.advance(owner, "researching", 1, "cancel").state == "cancelled"
        jobs = reopen()
        reason = jobs.view(owner).reason
        assert "待留存" in reason and "/path" not in reason
        before = len(calls)
        assert jobs.advance(ordinary, "waiting", 1, "start").state == "researching"
        assert jobs.advance(ordinary, "researching", 1, "composed_input").state == "composing"
        assert jobs.view(ordinary).reason is None and len(calls) == before
    jobs.recover(owner)
    assert "待留存" not in jobs.view(owner).reason
    assert (ref.root.parent / "research" / "retained" / grant / "manifest.json").is_file()
