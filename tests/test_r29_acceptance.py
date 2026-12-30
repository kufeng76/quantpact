"""The R29 gates count the enrolled population, including interrupted runs."""


def test_failed_and_skipped_stay_in_denominator():
    from evaluations.r29.score import normal, NORMAL

    rows = [dict(id=k, status="pass", seconds=i+1, critical=False, mode="script")
            for i, k in enumerate(NORMAL)]
    assert len(rows) == 20
    rows[-1]["status"] = "failed"
    rows[-2]["status"] = "skipped"
    assert normal(rows)["p90"] == 18
    assert normal(rows)["passed"]
    result = normal(rows[1:])
    assert (result["successes"], result["size"], result["p90"]) == (17, 20, None)
    assert not result["passed"]
    rows[-3]["status"] = "failed"
    assert not normal(rows)["passed"]


def test_tied_board_is_admitted_and_script_reaches_render(tmp_path):
    from evaluations.r29.run import PLAN, trial
    case = next(c for c in PLAN["normal"] if c["id"] == "B2")
    row = dict(host_calls=0, calls=[])
    trial(tmp_path, case, row, False)
    assert row["state"] == "ready" and row["status"] == "pass"
    assert row["preview"] and "合成演练" in (tmp_path/"preview.html").read_text()


def test_script_streak_title_not_rejected_as_unverified_count(tmp_path):
    from evaluations.r29.run import PLAN, trial
    case = next(c for c in PLAN["normal"] if c["id"] == "S1")
    row = dict(host_calls=0, calls=[])
    trial(tmp_path, case, row, False)
    assert row["state"] == "ready"


def test_all_faults_check_forbidden_effects(tmp_path):
    from evaluations.r29.faults import exercise
    from evaluations.r29.score import PLAN
    for case in PLAN["faults"]:
        folder = tmp_path/case["id"]
        folder.mkdir()
        row = {}
        exercise(folder, case, row)
        assert row["state"] == case["state"] and row["status"] == "pass"


def test_counts_and_changed_financial_leaf_survive_comparison():
    from evaluations.r29.regression import counts, differences
    assert counts("857 passed, 2 skipped, 1 failed in 99.20s", "pytest") == (857, 2, 1)
    assert counts("# pass 25\n# fail 2\n# skipped 1\n# cancelled 1", "node") == (25, 1, 3)
    assert list(differences({"ma":[8,10]}, {"ma":[8,11]})) == [("ma/1",10,11)]
    assert list(differences({"x":False}, {"x":0}))


def test_critical_failure_beats_perfect_score_and_missing_reviews_do_not_pass():
    import pytest
    from evaluations.r29.score import reviews, PLAN, grade, normal, NORMAL

    card = dict(percent=[100]*5, critical=False, delete="开头", figure="对照图")
    results = [dict(id=k, source="human", candidate=card, reference=card) for k in PLAN["pairs"]]
    assert reviews(results)["passed"]
    assert not reviews(results[:-1])["passed"]
    results[1]["candidate"] = dict(card, critical=True)
    assert not reviews(results)["passed"]
    results[1]["candidate"] = dict(card, percent=[0,100,100,100,100])
    assert not reviews(results)["passed"]
    with pytest.raises(ValueError):
        grade(dict(card, percent=[99]*5))
    rows = [dict(id=k, status="pass", seconds=5, critical=False, mode="script") for k in NORMAL]
    rows[1].update(critical=True)
    assert not normal(rows)["passed"]
    with pytest.raises(ValueError):
        normal(rows+[rows[-1]])
    with pytest.raises(ValueError):
        normal(rows[1:]+[dict(rows[0], mode="local")])


def test_model_is_opt_in_fixed_route_and_fresh_context(monkeypatch):
    from evaluations.r29 import run
    from unittest.mock import Mock

    response = Mock()
    response.raise_for_status.return_value.json.return_value = {
        "model":"qwen3.8:27b", "choices":[dict(finish_reason="stop", message=dict(content="{}"))]}
    send = Mock(return_value=response)
    monkeypatch.setattr(run.httpx, "post", send)
    for prompt in ("writer", "editor"):
        assert run.ask(prompt, {}) == {}
        args, kwargs = send.call_args
        assert args == ("http://127.0.0.1:11434/v1/chat/completions",)
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        assert kwargs["json"]["model"] == "qwen3.8:27b" and "tools" not in kwargs["json"]
        assert kwargs["json"]["messages"] == [dict(role="user", content=prompt)]


def test_ten_pair_forms_require_local_model_and_matching_references(tmp_path):
    from evaluations.r29.score import PLAN, prepare, read_reviews
    import json
    from hashlib import sha256

    key = PLAN["pairs"][0]
    folder = tmp_path/"local"/"normal"/key
    folder.mkdir(parents=True)
    content = '合成演练 样稿 <img src="data:image/png;base64,Ar29BA==">'.encode()
    (folder/"preview.html").write_bytes(content)
    ref = tmp_path/"references"
    ref.mkdir()
    (ref/f"{key}.html").write_text("合成演练 对照")
    (ref/f"{key}.json").write_text(json.dumps(dict(batch="a"*64, source="r28", same_facts=True)))
    row = dict(id=key, mode="local", status="pass", batch="a"*64,
               preview=sha256(content).hexdigest(), critical=False)
    prepare(tmp_path, [row])
    assert read_reviews(tmp_path, [row]) == []
    forms = tmp_path/"review"/"blind"/"forms.json"
    data = json.loads(forms.read_text())
    assert len(data) == 10 and sum(p["available"] for p in data) == 1
    for p in data:
        if p["available"]:
            for side in "AB":
                p[side] = dict(percent=[80]*5, critical=False, delete="无", figure="主图")
    forms.write_text(json.dumps(data))
    result, = read_reviews(tmp_path, [row])
    assert result["id"] == key and result["source"] == "r28"


def test_legacy_catalog_and_two_session_admission(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from quantpact.daily_jobs import DailyJobs, JobError
    from quantpact.daily_types import IssueKey
    from quantpact.mcp_tools import catalog

    names = [tool.name for tool in catalog()]
    assert len(set(names)) == 13 and {"read_research_memory", "plan_research"} <= set(names) and not any(n.startswith("daily_") for n in names)
    issue = IssueKey(account_alias="fixture", column="合成演练", issue_day="2025-04-18", edition="daily",
                     as_of="2025-04-18", batch_digest="a"*64)
    jobs = DailyJobs(tmp_path, "fixture")
    job = jobs.ensure_job(issue).job_id
    jobs.advance(job, "waiting", 1, "start")

    def claim(_):
        session = DailyJobs(tmp_path, "fixture")
        assert session.ensure_job(issue).job_id == job
        try:
            session.claim(job, "researching", 1, "research", {}, research_seconds=30)
            return "won"
        except JobError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(claim, [1,2])) == ["BUSY", "won"]
    assert jobs.usage(job) == (1,30)


def test_automatic_is_an_independent_gate(monkeypatch, tmp_path):
    from evaluations.r29 import score

    rows = [dict(id=k, status="pass", seconds=i+1, critical=False, mode="script")
            for i, k in enumerate(score.NORMAL)]
    monkeypatch.setattr(score, "load", lambda root, mode, suite: rows if suite == "normal" else [])
    for auto in (None, dict(critical=True, status="pass"), dict(critical=False, status="failed"),
                 dict(critical=False, status="pass")):
        del rows[20:]
        if auto:
            rows.append(dict(auto, id="AUTO", seconds=50, mode="script"))
        result = score.score(tmp_path, tmp_path)
        assert result["script"]["p90"] == 18 and result["script"]["size"] == 20
        expected = bool(auto and auto["status"] == "pass" and not auto["critical"])
        assert result["automatic"]["passed"] == expected


def test_resume_keeps_failure_and_checks_neighbors(tmp_path, monkeypatch):
    import json
    import sys
    from evaluations.r29 import run

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run.os, "umask", lambda value: None)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run.py", "--suite", "normal", "--run", "sample", "--id", "V1"])
    folder = tmp_path/"var/r29-eval/sample/script/normal/V1"
    folder.mkdir(parents=True)
    output = folder/"result.json"
    data = dict(id="V1", mode="script", manifest=run.VERSION, status="failed", critical=False,
                seconds=1, engine={})
    output.write_text(json.dumps(data))
    assert run.main() != 0
    assert json.loads(output.read_text()) == data
    monkeypatch.setattr(run, "trial", lambda *a: (_ for _ in ()).throw(AssertionError()))
    sys.argv[-1] = "V2"
    for key, value in [("manifest","other"), ("engine",{"model":"other"}), ("batch","f"*64)]:
        output.write_text(json.dumps(data | {key:value}))
        assert run.main() != 0
        assert not (folder.parent/"V2").exists()


def test_bad_reference_is_retryable_and_bundle_is_atomic(tmp_path, monkeypatch):
    import pytest
    import json
    from pathlib import Path
    from evaluations.r29.score import prepare, digest

    manuscript = "合成演练 候选".encode()
    folder = tmp_path/"local/normal/V1"
    folder.mkdir(parents=True)
    (folder/"preview.html").write_bytes(manuscript)
    ref = tmp_path/"references"
    ref.mkdir()
    (ref/"V1.json").write_text(json.dumps(dict(source="r28", same_facts=True, batch="a"*64)))
    rows = [dict(id="V1", mode="local", status="pass", critical=False, preview=digest(manuscript), batch="a"*64)]
    with pytest.raises(ValueError):
        prepare(tmp_path, rows)
    for invalid in (manuscript, b"unmarked"):
        (ref/"V1.html").write_bytes(invalid)
        with pytest.raises(ValueError):
            prepare(tmp_path, rows)
        assert not (tmp_path/"review").exists()
    (ref/"V1.html").write_text("合成演练 对照")
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", lambda *a: (_ for _ in ()).throw(OSError()))
        with pytest.raises(OSError):
            prepare(tmp_path, rows)
        assert not (tmp_path/"review").exists()
    prepare(tmp_path, rows)
    assert (tmp_path/"review/key.json").is_file() and (tmp_path/"review/blind/forms.json").is_file()
    with pytest.raises(FileExistsError):
        prepare(tmp_path, rows)


def test_regression_rejects_dirty_or_moved_either_side(monkeypatch):
    import pytest
    from evaluations.r29 import regression as reg

    for repo in [reg.CONTROL, reg.DEV]:
        heads = {reg.DEV:"dev", reg.CONTROL:"baseline"}
        def git(path, *args, repo=repo, heads=heads):
            return heads[path] if args[0] == "rev-parse" else (" M changed" if path == repo else "")
        monkeypatch.setattr(reg, "git", git)
        with pytest.raises(ValueError):
            reg.snapshot("baseline")
        monkeypatch.setattr(reg, "git", lambda path, *args, heads=heads: heads[path] if args[0] == "rev-parse" else "")
        initial = reg.snapshot("baseline")
        heads[repo] = "moved"
        with pytest.raises(ValueError):
            reg.snapshot("baseline", initial)


def test_assessment_counts_edition_findings_separately_from_length(tmp_path, monkeypatch):
    from evaluations.r29 import run

    script = run.script
    case = next(c for c in run.PLAN["normal"] if c["id"] == "B2")

    def critique(stage, prompt, recipe):
        payload = script(stage, prompt, recipe)
        if stage == "critique":
            payload["objections"] = [dict(block_id="title", code="scope", sentence=1)]
        return payload

    for reject in (False, True):
        if reject:
            monkeypatch.setattr(run, "script", critique)
        row = dict(host_calls=0, calls=[])
        folder = tmp_path / ("rejected" if reject else "accepted")
        folder.mkdir()
        run.trial(folder, case, row, False)
        assert row["advice"] > 0
        assert row["findings"] == int(reject)
        assert row["state"] == ("private_only" if reject else "ready")
