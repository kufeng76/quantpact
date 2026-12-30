"""Round-trip through the installed CLI and a separately opened trusted reader."""
import asyncio
import json
import os

import pytest

from daily_support import COPY, _authorize, _published, _trusted


def test_one_request_full_article_without_shell(tmp_path):
    mcp = pytest.importorskip("mcp")
    from mcp.client.stdio import stdio_client

    root = tmp_path / "daily"
    params = mcp.StdioServerParameters(command="quantpact", args=["mcp", "--daily"], cwd=tmp_path,
                                       env={"HOME": str(tmp_path), "PATH": os.environ["PATH"],
                                            "QUANTPACT_DAILY_ROOT": str(root)})

    async def exercise():
        async with stdio_client(params) as streams, mcp.ClientSession(*streams) as client:
            await client.initialize()
            catalog = (await client.list_tools()).tools
            assert {tool.name for tool in catalog} == {
                "daily_open", "daily_status", "daily_evidence", "daily_submit",
                "daily_view", "daily_edit", "daily_cancel", "daily_research", "daily_meeting"}
            assert all(t.inputSchema["additionalProperties"] is False for t in catalog)

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.isError, result
                assert len(result.content) == 1 and result.content[0].type == "text"
                visible = result.model_dump_json()
                for item in ("PRIVATE_SENTINEL", str(tmp_path), "manifest", ".png", "iVBORw0",
                             "batch_digest", "account_alias", "600000.SH"):
                    assert item not in visible
                assert result.structuredContent == json.loads(result.content[0].text)
                return result.structuredContent

            # The host translates “今天的稿子” to the single fixed intent. The writer
            # can only fill the text fields. The tool supplies all numerical content.
            opened = await call("daily_open")
            assert opened["next"] == "daily_evidence" and opened["synthetic"] is True
            job = dict(job_id=opened["job_id"], revision=1)
            ready = await call("daily_evidence", **job)
            assert ready["stage"] == "copy" and ready["next"] == "daily_submit"
            assert "8.00亿元" in ready["material"]["sections"]["observation"]["facts"]
            assert "合成" in ready["material"]["mode"]
            request = dict(job, request_id=ready["request_id"], stage="copy", payload=COPY)
            written = await call("daily_submit", **request)
            assert written["state"] == "private_only" and "人工" in written["reason"]
            assert written["next"] == "daily_view"
            assert (await call("daily_submit", **request)) == written
            shown = await call("daily_view", **job)
            assert shown["article"]["title"] == COPY["title"]
            assert len(shown["images"]) == 4
            assert "8.00亿元" in str(shown["article"]) and "-2.00亿元" in str(shown["article"])
            assert COPY["follow_up"] in str(shown["article"])
            assert json.loads(shown["fence"].splitlines()[1]) == job
            assert (await call("daily_open"))["job_id"] == job["job_id"]
            for name, args in [
                ("daily_open", {"model": "PRIVATE_SENTINEL"}),
                ("daily_view", dict(job, path="PRIVATE_SENTINEL")),
                ("daily_submit", dict(request, isolated=True)),
                ("daily_submit", dict(request, stage="critique", payload={"secret": "PRIVATE_SENTINEL"})),
                ("daily_approve", job),
            ]:
                result = await client.call_tool(name, args)
                assert result.isError and "PRIVATE_SENTINEL" not in result.model_dump_json()
            return job

    job = asyncio.run(asyncio.wait_for(exercise(), timeout=30))
    from quantpact.daily_controller import local_controller

    files = local_controller(root=root).preview(**job)
    assert COPY["title"] in files["article.html"].decode()
    assert json.loads(files["article.json"])["blocks"][0]["paragraphs"][0] == COPY["lead"]
    for name in ("cover", "01", "02", "03"):
        assert files[name + ".png"].startswith(b"\x89PNG")


def test_repair_persists_only_scoped_changes_and_exhausts_budget(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError

    service = local_controller(root=tmp_path)
    job = service.open()["job_id"]

    def submit(controller, rev, payload):
        ready = controller.prepare(job, rev)
        return controller.submit(job, rev, ready["stage"], ready["request_id"], payload)

    broken = dict(COPY, title="成交额变了9次", comparison=["变化上升", *COPY["comparison"][1:]])
    first = submit(service, 1, broken)
    assert first["revision"] == 2
    assert {f["field"] for f in first["feedback"]} == {"title", "comparison"}
    second = local_controller(root=tmp_path)
    ready = second.prepare(job, 2)
    assert ready["stage"] == "repair" and ready["budget"]["repairs_left"] == 1
    assert "变化上升" not in str(ready)
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        second.submit(job, 2, "repair", "0"*32, {"changes": {}})
    with pytest.raises(JobError, match="PATCH_DENIED"):
        second.submit(job, 2, "repair", ready["request_id"], {"changes": {"lead": "无关改动"}})
    with pytest.raises(JobError, match="PATCH_DENIED"):
        second.submit(job, 2, "repair", ready["request_id"], {"changes": {"comparison": [
            COPY["comparison"][0], "无关改动", COPY["comparison"][2]]}})
    fixed = submit(second, 2, {"changes": {"comparison": COPY["comparison"], "title": COPY["title"]}})
    assert fixed["state"] == "private_only" and fixed["revision"] == 2
    assert COPY["lead"] in str(service.view(job, 2)["article"])
    with pytest.raises(JobError, match="STATE_CHANGED"):
        service.preview(job, 1)

    other = local_controller(root=tmp_path / "other")
    job = other.open()["job_id"]
    submit(other, 1, dict(COPY, title="股价上升"))
    for rev in (2, 3):
        last = submit(other, rev, {"changes": {"title": "股价下降"}})
    assert last["state"] == "blocked" and last["budget"]["repairs_left"] == 0
    assert "额度" in last["reason"] and last["feedback"]
    assert other.open() == last


def test_pause_reopen_cancel_and_tampered_files(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError
    from quantpact.daily_policy import OperatorSettings

    controller = local_controller(root=tmp_path)
    job = controller.open()["job_id"]
    request = controller.prepare(job, 1)
    assert local_controller(root=tmp_path).prepare(job, 1) == request
    settings = OperatorSettings(tmp_path)
    settings.pause(True)
    with pytest.raises(PermissionError):
        controller.prepare(job, 1)
    settings.pause(False)
    controller.submit(job, 1, "copy", request["request_id"], COPY)
    settings.pause(True)
    with pytest.raises(PermissionError):
        controller.preview(job, 1)
    settings.pause(False)
    next((tmp_path / "editions").glob("*/reader/cover.png")).write_bytes(b"another image")
    with pytest.raises(ValueError):
        controller.preview(job, 1)
    assert controller.cancel(job, 1)["state"] == "cancelled"
    with pytest.raises(JobError):
        controller.view(job, 1)
    assert controller.open()["state"] == "cancelled"


def test_live_host_only_current_target_issue_and_isolated_critique(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from quantpact.daily_article import READER_ACTIONS
    from quantpact.daily_jobs import JobError
    from quantpact.daily_mcp import call
    from quantpact.market import publish

    batch = _published(tmp_path)
    settings = _authorize(tmp_path, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    trusted = _trusted(tmp_path)
    issue = trusted.precheck()
    assert issue.batch_digest == batch["digest"] and issue.issue_day == max(batch["days"])
    before = {p: p.stat().st_mtime_ns for p in (tmp_path / "market").rglob("*")}
    job = trusted.open()["job_id"]
    assert before == {p: p.stat().st_mtime_ns for p in (tmp_path / "market").rglob("*")}
    with pytest.raises(JobError, match="OPERATOR_MISMATCH"):
        _trusted(tmp_path, operator_id="different")
    for wrong in (None, "other:model"):
        with pytest.raises(PermissionError):
            _trusted(tmp_path, wrong).prepare(job, 1)
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT", str(tmp_path / "daily"))
    monkeypatch.setenv("QUANTPACT_DAILY_ACCOUNT", "author")

    def mcp(name, **params):
        result = asyncio.run(call(tmp_path / "market", name, params))
        assert not result.isError
        reply = result.structuredContent
        for secret in ("author", "host:chosen", str(tmp_path), "PRIVATE_SENTINEL",
                       "8.00亿", "material", "稿子", "cover", COPY["title"]):
            assert secret not in result.model_dump_json()
        assert reply["job_id"] == job and not reply["next"] and not reply["next_actions"]
        assert "原样" in reply["reason"] and "绑定" not in reply["reason"]
        assert reply["fence"] == f'```quantpact-daily\n{{"job_id":"{job}","revision":1}}\n```'
        return reply

    assert mcp("daily_open")["state"] == "composing"
    assert mcp("daily_evidence", job_id=job, revision=1)["state"] == "composing"
    writer = trusted.prepare(job, 1)
    assert "8.00亿元" in str(writer) and "PRIVATE_SENTINEL" not in str(writer)
    with pytest.raises(JobError, match="BUSY"):
        _trusted(tmp_path).prepare(job, 1)
    with pytest.raises(PermissionError):
        _trusted(tmp_path, "another:model").submit(job, 1, "copy", writer["request_id"], COPY)
    written = trusted.submit(job, 1, "copy", writer["request_id"], COPY, request_critique=True)
    assert written["state"] == "checking"
    settings.revoke("model_copy")
    with pytest.raises(PermissionError):
        trusted.prepare(job, 1, critique=True)
    _authorize(tmp_path, "model_copy")
    critic = trusted.prepare(job, 1, critique=True)
    material = critic["material"]
    assert material["fields"]["title"] == COPY["title"] and "PRIVATE_SENTINEL" not in str(material)
    verdict = dict(copy_digest=material["copy_digest"], reviewed=material["blocks"], objections=[])
    with pytest.raises(PermissionError):
        trusted.submit(job, 1, "critique", critic["request_id"], verdict)
    finished = _trusted(tmp_path).submit(job, 1, "critique", critic["request_id"], verdict, isolated=True)
    assert finished["state"] == "ready" and finished["budget"]["model_left"] == 1
    assert mcp("daily_view", job_id=job, revision=1)["state"] == "ready"
    files = trusted.preview(job, 1)
    assert COPY["title"] in files["article.html"].decode()
    assert "reader.zip" in files
    settings.revoke("public_values")
    with pytest.raises((ValueError, PermissionError)):
        trusted.preview(job, 1)
    _authorize(tmp_path, "public_values")
    rows = batch["days"][max(batch["days"])]
    next(iter(rows.values()))[0] = "11"
    publish(tmp_path / "market", batch)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        trusted.preview(job, 1)
    newer = trusted.open()
    assert newer["job_id"] != job and trusted.status(job)["state"] == "stale"
    assert newer["budget"]["model_left"] == 1


def test_no_assumed_holiday_no_automatic_rights_and_private_preview(tmp_path):
    from quantpact.daily_jobs import JobError

    _authorize(tmp_path)
    trusted = _trusted(tmp_path)
    with pytest.raises(PermissionError):
        trusted.open()
    settings = _authorize(tmp_path, "local_research")
    with pytest.raises(JobError, match="NO_DATA"):
        trusted.open()
    _published(tmp_path, offset=-1)
    with pytest.raises(JobError, match="DAY_UNAVAILABLE"):
        trusted.open()
    _published(tmp_path)
    job = trusted.open()["job_id"]
    with pytest.raises(PermissionError):
        trusted.prepare(job, 1)
    _authorize(tmp_path, "model_summary")
    writer = trusted.prepare(job, 1)
    result = trusted.submit(job, 1, "copy", writer["request_id"], COPY)
    assert result["state"] == "private_only" and "人工" in result["reason"]
    files = _trusted(tmp_path).preview(job, 1)
    assert "reader.zip" not in files and "article.md" not in files
    assert "仅供本机审校" in files["article.html"].decode() and COPY["title"] in files["article.json"].decode()
    assert files["cover.png"].startswith(b"\x89PNG")
    assert not (tmp_path / "daily" / "editions").exists()
    assert not settings.read()["paused"] and len(settings.read()["grants"]) == 2
    settings.revoke("local_research")
    with pytest.raises(PermissionError):
        trusted.preview(job, 1)


def test_persisted_previous_issues_feed_ranking_and_no_qualified_topic(tmp_path):
    from quantpact.market import publish

    batch = _published(tmp_path)
    _authorize(tmp_path, "local_research")
    ctrl = _trusted(tmp_path)
    issue = ctrl.precheck()
    yesterday = sorted(batch["days"])[-2]
    # A known prior issue in the account/column. No signed comparison means
    # the previously used question cannot be repeated on the current batch.
    old = issue.model_copy(update=dict(issue_day=yesterday, as_of=yesterday))
    old_id = ctrl.jobs.ensure_job(old).job_id
    ctrl.jobs.advance(old_id, "waiting", 1, "start")
    lease = ctrl.jobs.claim(old_id, "researching", 1, "research", {})
    ctrl.jobs.complete(lease, {"history": {"recipe": "turnover_concentration", "as_of": yesterday}},
                       "composed_input")
    ctrl.jobs.advance(old_id, "composing", 1, "private")
    new = _trusted(tmp_path).open()
    assert ctrl.jobs.checkpoint(new["job_id"], 1, "research")[0].output["evidence"]["topic"]["recipe"] != (
        "turnover_concentration")
    day = issue.as_of
    publish(tmp_path / "market", batch | {"days": {day: batch["days"][day]}})
    stopped = ctrl.open()
    assert stopped["state"] == "blocked" and "无合格选题" in stopped["reason"]
    assert ctrl.open() == stopped


def test_live_incomplete_critique_private_only(tmp_path):
    from quantpact.daily_article import READER_ACTIONS

    _published(tmp_path)
    _authorize(tmp_path, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    ctrl = _trusted(tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", writer["request_id"], COPY, request_critique=True)
    critic = ctrl.prepare(job, 1, critique=True)
    verdict = dict(copy_digest="0"*64, reviewed=critic["material"]["blocks"], objections=[])
    result = ctrl.submit(job, 1, "critique", critic["request_id"], verdict, isolated=True)
    assert result["state"] == "private_only" and "人工" in result["reason"]
    assert "reader.zip" not in ctrl.preview(job, 1)


def test_critique_unavailable_preserves_local_work_without_permission(tmp_path):
    _published(tmp_path)
    _authorize(tmp_path, "local_research", "model_summary")
    ctrl = _trusted(tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", writer["request_id"], COPY, request_critique=True)
    result = _trusted(tmp_path).finish_private(job, 1)
    assert result["state"] == "private_only" and result["budget"]["model_left"] == 2
    assert "reader.zip" not in ctrl.preview(job, 1)


def test_repair_by_paragraph_and_extra_input_rejected(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    request = ctrl.prepare(job, 1)["request_id"]
    with pytest.raises(JobError, match="INVALID_ARGUMENTS"):
        ctrl.submit(job, 1, "copy", request, dict(COPY, root="/private"))
    payload = dict(COPY, context=["变化上升", *COPY["context"][1:]])
    ctrl.submit(job, 1, "copy", request, payload)
    patch = {"changes": {"context": {"1": COPY["context"][0]}}}
    ready = ctrl.prepare(job, 2)
    done = ctrl.submit(job, 2, "repair", ready["request_id"], patch)
    assert done["state"] == "private_only" and done["advice"]
    assert COPY["context"][1] in str(ctrl.view(job, 2, section=3)["article"])


@pytest.mark.parametrize("resume", ["finish_private", "open"])
def test_timed_out_critique_fences_late_receipt_and_keeps_valid_copy(tmp_path, resume):
    from quantpact.daily_article import READER_ACTIONS
    from quantpact.daily_jobs import JobError

    _published(tmp_path)
    _authorize(tmp_path, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    ctrl = _trusted(tmp_path)
    ctrl.jobs.clock = lambda: 100
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", writer["request_id"], COPY, request_critique=True)
    critic = ctrl.prepare(job, 1, critique=True)
    verdict = dict(copy_digest=critic["material"]["copy_digest"], reviewed=critic["material"]["blocks"],
                   objections=[])
    with pytest.raises(JobError, match="BUSY"):
        ctrl.finish_private(job, 1)
    ctrl.jobs.clock = lambda: 400
    if resume == "finish_private":
        state = ctrl.status(job)
        assert state["next"] == "daily_open" and "超时" in state["reason"]
        result = _trusted(tmp_path).finish_private(job, 1)
    else:
        result = _trusted(tmp_path).open()
    assert result["state"] == "private_only" and result["budget"]["model_left"] == 1
    assert "人工" in result["reason"] and "超时" in result["reason"]
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        ctrl.submit(job, 1, "critique", critic["request_id"], verdict, isolated=True)
    assert ctrl.jobs.pending(job) is None and ctrl.open() == result
    files = ctrl.preview(job, 1)
    assert COPY["title"] in files["article.html"].decode() and "reader.zip" not in files


@pytest.fixture
def live_mcp(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from quantpact.daily_mcp import call

    _published(tmp_path)
    _authorize(tmp_path, "local_research")
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT", str(tmp_path / "daily"))
    monkeypatch.setenv("QUANTPACT_DAILY_ACCOUNT", "author")

    def request(name, **args):
        return asyncio.run(call(tmp_path / "market", name, args))
    return request


def test_live_mcp_never_claims_empty_ledger_or_host_identity(tmp_path, live_mcp):
    ledger = tmp_path / "daily" / "jobs.sqlite3"
    assert live_mcp("daily_open").isError
    assert live_mcp("daily_status", job_id="0"*32).isError
    assert not ledger.exists()
    ctrl = _trusted(tmp_path, operator_id="chosen")
    job = ctrl.open()["job_id"]
    before = ledger.read_bytes()
    for response in (live_mcp("daily_open"), live_mcp("daily_status", job_id=job)):
        assert response.isError and job not in response.model_dump_json()
    assert ledger.read_bytes() == before


def test_live_mcp_does_not_settle_unfinished_research_cleanup(tmp_path, live_mcp, monkeypatch):
    from quantpact import research_budget

    ctrl = _trusted(tmp_path)
    jobs = ctrl.jobs
    job = jobs.ensure_job(ctrl.precheck()).job_id
    jobs.advance(job, "waiting", 1, "start")
    market = tmp_path / "market"
    grant = research_budget.start(market, "sha256:" + "a"*64, synthetic=True)["run_id"]
    jobs.attach_research(job, grant, assign_to_job=True)
    # Simulate interruption between committing the transition and cleanup.
    monkeypatch.setattr(jobs, "_settle_research", lambda db, job_ids: None)
    jobs.advance(job, "researching", 1, "cancel")
    assert research_budget.current(market)["run_id"] == grant
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    cancelled = live_mcp("daily_status", job_id=job).structuredContent
    assert cancelled["state"] == "cancelled" and "fence" not in cancelled
    assert live_mcp("daily_open").structuredContent["job_id"] == job
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert research_budget.current(market)["run_id"] == grant
    _trusted(tmp_path)  # Only the trusted workflow should resume cleanup.
    assert research_budget.current(market) is None


@pytest.mark.parametrize("invalid", [None, "", "超"*251])
def test_bad_patch_cannot_broaden_paragraph_scope(tmp_path, invalid):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    payload = dict(COPY, comparison=["变化上升", *COPY["comparison"][1:]])
    ctrl.submit(job, 1, "copy", writer["request_id"], payload)
    first = ctrl.prepare(job, 2)
    for replacement in ({"1": invalid}, [invalid, *COPY["comparison"][1:]]):
        with pytest.raises(JobError, match="PATCH_DENIED"):
            ctrl.submit(job, 2, "repair", first["request_id"], {"changes": {"comparison": replacement}})
    ctrl.submit(job, 2, "repair", first["request_id"], {"changes": {"comparison": {"1": "变化下降"}}})
    second = ctrl.prepare(job, 3)
    with pytest.raises(JobError, match="PATCH_DENIED"):
        ctrl.submit(job, 3, "repair", second["request_id"], {"changes": {"comparison": {"2": "别的解读"}}})


def test_live_status_reports_in_flight_and_exhausted_model_budget(tmp_path):
    from quantpact.market import publish

    batch = _published(tmp_path)
    _authorize(tmp_path, "local_research", "model_summary", "model_copy")
    ctrl = _trusted(tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    pending = ctrl.open()
    assert pending["stage"] == "copy" and pending["next"] == "daily_status" and "回执" in pending["reason"]
    ctrl.submit(job, 1, "copy", writer["request_id"], COPY, request_critique=True)
    ctrl.prepare(job, 1, critique=True)
    pending = ctrl.status(job)
    assert pending["stage"] == "critique" and pending["next"] == "daily_status" and "回执" in pending["reason"]
    next(iter(batch["days"][max(batch["days"])].values()))[0] = "11"
    publish(tmp_path / "market", batch)
    new = ctrl.open()
    writer = ctrl.prepare(new["job_id"], 1)
    waiting = ctrl.submit(new["job_id"], 1, "copy", writer["request_id"], COPY, request_critique=True)
    assert waiting["next"] == "finish_private" and "额度" in waiting["reason"]
    next(iter(batch["days"][max(batch["days"])].values()))[0] = "12"
    publish(tmp_path / "market", batch)
    exhausted = ctrl.open()
    assert exhausted["stage"] == "copy" and "额度" in exhausted["reason"]
    assert not exhausted["next"] and not exhausted["next_actions"]


def test_repair_newly_revealed_content_error_after_schema_fix(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    payload = dict(COPY, title="字"*17, comparison=["变化上升", *COPY["comparison"][1:]])
    initial = ctrl.submit(job, 1, "copy", writer["request_id"], payload)
    assert {e["field"] for e in initial["feedback"]} == {"title"}
    first = ctrl.prepare(job, 2)
    updated = ctrl.submit(job, 2, "repair", first["request_id"], {"changes": {"title": COPY["title"]}})
    assert {(e["field"], e["paragraph"]) for e in updated["feedback"]} == {("comparison", 1)}
    second = ctrl.prepare(job, 3)
    assert second["budget"]["repairs_left"] == 0
    for changes in ({"title": "再改标题"}, {"comparison": {"2": "无关改动"}}):
        with pytest.raises(JobError, match="PATCH_DENIED"):
            ctrl.submit(job, 3, "repair", second["request_id"], {"changes": changes})
    patch = {"changes": {"comparison": {"1": COPY["comparison"][0]}}}
    result = ctrl.submit(job, 3, "repair", second["request_id"], patch)
    assert result["state"] == "private_only" and result["revision"] == 3
    article = ctrl.view(job, 3)["article"]
    assert article["title"] == COPY["title"]
    assert article["blocks"][1]["paragraphs"][-3:] == COPY["comparison"]


@pytest.mark.parametrize("bad,indices", [
    ([COPY["comparison"][0], None, COPY["comparison"][2]], {"2"}),
    ([COPY["comparison"][0]], {"2", "3"}),
    ([COPY["comparison"][0], "错"*251, "末段"], {"2"}),
])
def test_repair_array_schema_limits_to_invalid_or_missing_slots(tmp_path, bad, indices):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", writer["request_id"], dict(COPY, comparison=bad))
    req = ctrl.prepare(job, 2)
    assert req["material"]["changes"]["comparison"].keys() == indices
    with pytest.raises(JobError, match="PATCH_DENIED"):
        ctrl.submit(job, 2, "repair", req["request_id"], {"changes": {"comparison": ["另写", *COPY["comparison"][1:]]}})
    patch = {"comparison": {i: COPY["comparison"][int(i)-1] for i in indices}}
    done = ctrl.submit(job, 2, "repair", req["request_id"], {"changes": patch})
    assert done["state"] == "private_only"
    assert ctrl.view(job, 2)["article"]["blocks"][1]["paragraphs"][-3] == bad[0]


def test_partial_repair_prompt_drops_fixed_slots_and_rejected_text(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_host import _prompt

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    req = ctrl.prepare(job, 1)
    invalid = dict(COPY, summary="秘密原文上涨九只", alternatives=[COPY["alternatives"][0], "买入"],
                   context=["增长。上涨。", COPY["context"][1], "下降。"])
    ctrl.submit(job, 1, "copy", req["request_id"], invalid)
    first = ctrl.prepare(job, 2)
    prompt = _prompt("repair", first["material"])
    assert "沪深股票" in prompt and "按日汇总" in prompt and "只谈金额合计、样本范围和统计条件" in prompt
    assert "资金净流入" not in prompt and "禁用以下字词" in prompt and "、资金、" in prompt
    assert all(s not in prompt for s in ("秘密原文", "买入", "反馈原文", "8.00亿元", COPY["title"], "feedback"))
    changes = json.loads(prompt.splitlines()[-1])["changes"]
    assert changes.keys() == {"summary", "alternatives", "context"}
    assert changes["summary"] == "" and changes["context"] == {"1": "", "3": ""}
    assert changes["alternatives"].keys() == {"2"} and changes["context"].keys() == {"1", "3"}
    patch = {"summary": COPY["summary"], "context": {"3": COPY["context"][2]}}
    ctrl.submit(job, 2, "repair", first["request_id"], {"changes": patch})
    second = ctrl.prepare(job, 3)
    updated = json.loads(_prompt("repair", second["material"]).splitlines()[-1])["changes"]
    assert updated.keys() == {"alternatives", "context"} and updated["context"].keys() == {"1"}


def test_repair_missing_arrays_and_schema_error_only_ask_for_bad_fields(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_host import _prompt

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    req = ctrl.prepare(job, 1)
    invalid = dict(COPY, lead=["PRIVATE_SENTINEL"], context=[*COPY["context"], "EXTRA"])
    del invalid["alternatives"]
    first = ctrl.submit(job, 1, "copy", req["request_id"], invalid)
    assert "3 项" in next(i["reason"] for i in first["feedback"] if i["field"] == "context")
    repair = ctrl.prepare(job, 2)
    prompt = _prompt("repair", repair["material"])
    assert "PRIVATE_SENTINEL" not in prompt and "EXTRA" not in prompt
    changes = json.loads(prompt.splitlines()[-1])["changes"]
    assert changes.keys() == {"alternatives", "context", "lead"}
    assert len(changes["alternatives"]) == 2 and len(changes["context"]) == 3
    assert isinstance(changes["lead"], str)
    patch = {"changes": {k: COPY[k] for k in changes}}
    assert ctrl.submit(job, 2, "repair", repair["request_id"], patch)["state"] == "private_only"


def test_live_mcp_blocked_fence_only_displays_current_failure_receipt(tmp_path, live_mcp):
    _authorize(tmp_path, "model_summary", "model_copy")
    ctrl = _trusted(tmp_path)
    job = ctrl.open()["job_id"]
    req = ctrl.prepare(job, 1)
    ctrl.submit(job, 1, "copy", req["request_id"], dict(COPY, title="PRIVATE_SENTINEL"))
    repair = ctrl.prepare(job, 2)
    ctrl.fail_dispatch(job, 2, "repair", repair["request_id"], "submit")
    reply = live_mcp("daily_open").structuredContent
    assert reply["state"] == "blocked" and reply["next"] is None and not reply["next_actions"]
    assert "失败回执" in reply["reason"] and "原样" in reply["reason"]
    assert json.loads(reply["fence"].splitlines()[1]) == {"job_id": job, "revision": 2}
    assert not any(t in str(reply) for t in ("PRIVATE_SENTINEL", "绑定", "material", str(tmp_path)))


def test_hidden_error_outside_original_slots_stops_without_dispatch(tmp_path):
    from quantpact.daily_controller import local_controller

    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    writer = ctrl.prepare(job, 1)
    payload = dict(COPY, comparison=["股价上升", None, COPY["comparison"][2]])
    ctrl.submit(job, 1, "copy", writer["request_id"], payload)
    first = ctrl.prepare(job, 2)
    assert first["material"]["changes"]["comparison"] == {"2": ""}
    patch = {"changes": {"comparison": {"2": COPY["comparison"][1]}}}
    done = ctrl.submit(job, 2, "repair", first["request_id"], patch)
    assert done["state"] == "blocked" and not done["next"]
    assert done["budget"]["repairs_left"] == 1 and "范围" in done["reason"]
    assert ctrl.jobs.pending(job) is None


def test_repair_advice_intersects_slots_and_never_copies_metadata(tmp_path, monkeypatch):
    from quantpact.daily_composition import WriterError
    from quantpact.daily_controller import local_controller
    from quantpact.daily_host import _prompt

    original = WriterError.__init__

    def taint(error, feedback):
        for item in feedback:
            item.update(reason="PRIVATE_REASON", suggestion="PRIVATE_NOTE", sentence="PRIVATE_SENTENCE")
        feedback.extend([dict(field="PRIVATE_FIELD", code="history", paragraph=None),
                         dict(field="comparison", code="PRIVATE_CODE", paragraph=2)])
        original(error, feedback)

    monkeypatch.setattr(WriterError, "__init__", taint)
    ctrl = local_controller(root=tmp_path)
    job = ctrl.open()["job_id"]
    req = ctrl.prepare(job, 1)
    # The schema error hides a direction claim in an out-of-scope paragraph.
    bad = dict(COPY, comparison=["股价走强。", None, None])
    ctrl.submit(job, 1, "copy", req["request_id"], bad)
    first = ctrl.prepare(job, 2)
    prompt = _prompt("repair", first["material"])
    assert "PRIVATE" not in prompt and "按空位填写" in prompt
    patch = {"changes": {"comparison": {"2": "逐笔核对三只。逐笔再查两只。", "3": "接下来程序将展示。"}}}
    ctrl.submit(job, 2, "repair", first["request_id"], patch)
    second = _prompt("repair", ctrl.prepare(job, 3)["material"])
    assert json.loads(second.splitlines()[-1]) == {"changes": {"comparison": {"2": "", "3": ""}}}
    assert not any(s in second for s in ("PRIVATE", "按空位填写", "写比较对象和基准", "逐笔核对", "程序"))
    slot_two = next(line for line in second.splitlines() if line.startswith("comparison 第2项"))
    slot_three = next(line for line in second.splitlines() if line.startswith("comparison 第3项"))
    for advice in ("用选样条件代替数量", "限于日行情"):
        assert slot_two.count(advice) == 1 and advice not in slot_three
    assert "直接向读者解释" in slot_three and "直接向读者解释" not in slot_two
