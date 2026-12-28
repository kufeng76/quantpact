"""Author edits cross the real controller, ledger, evidence and render boundaries."""
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import pytest
from daily_support import COPY, _authorize, _published, _trusted, sample, write

from quantpact.daily_controller import local_controller
from quantpact.daily_jobs import JobError


def hashes(service, job, revision):
    draft = service._draft(job, revision)["article"]
    return {b["block_id"]: sha256(json.dumps(b, sort_keys=True).encode()).hexdigest() for b in draft["blocks"]}


def test_layout_upgrade_preserves_verified_editions_and_local_edit_scope(tmp_path, monkeypatch):
    from quantpact import daily_composition as writing

    service, job = sample(tmp_path / "before")
    original = service.preview(job, 1)
    article = service._draft(job, 1)["article"]
    budget = service.jobs.budget(job)

    # Change the editorial defaults only after the controller has frozen the first edition.
    recipe = service._evidence(job, 1).topic.recipe
    panels = writing._PLANS[recipe]
    panel = replace(panels[0], heading="谁进入共同名单", title="各档剩余净额与原净额对照")
    monkeypatch.setitem(writing._PLANS, recipe, (panel, *panels[1:]))
    monkeypatch.setitem(writing._SUBTITLES, recipe, "核对并列的边界")
    fresh, current = sample(tmp_path / "after")
    latest = fresh._draft(current, 1)["article"]
    assert latest["blocks"][0]["heading"] == panel.heading != article["blocks"][0]["heading"]
    assert latest["chart_specs"][0]["title"] == panel.title != article["chart_specs"][0]["title"]
    assert latest["cover"]["subtitle"] == "核对并列的边界" != article["cover"]["subtitle"]

    service = local_controller(root=tmp_path / "before")
    assert service.preview(job, 1) == original
    title = "怎样对照并列的名单"
    assert service.revise(job, 1, dict(op="title", text=title)).revision == 2
    renamed = service.preview(job, 2)
    expected = article | dict(title=title, cover=article["cover"] | dict(title=title))
    assert service._draft(job, 2)["article"] == expected
    assert original["cover.png"] != renamed["cover.png"]
    assert all(original[name] == renamed[name] for name in ("01.png", "02.png", "03.png"))

    text = "先从原名单核对边界并列。"
    patch = dict(op="paragraph", block_id="comparison", paragraph=2, text=text)
    assert service.revise(job, 2, patch).revision == 3
    edited = service.preview(job, 3)
    blocks = expected["blocks"].copy()
    block = blocks[1]
    blocks[1] = block | dict(text=block["text"].replace(COPY["comparison"][1], text))
    assert service._draft(job, 3)["article"] == expected | dict(blocks=blocks)
    assert all(renamed[name] == edited[name] for name in ("cover.png", "01.png", "02.png", "03.png"))
    with pytest.raises(JobError, match="PATCH_DENIED"):
        service.revise(job, 3, patch | dict(text="只有2只入选。"))
    assert service.revise(job, 3, dict(op="restore", revision=1)).revision == 4
    assert service.preview(job, 4) == service.preview(job, 1) == original
    assert service.preview(job, 2) == renamed and service.preview(job, 3) == edited
    assert service.jobs.budget(job) == budget


def test_paragraph_edit_cannot_adopt_new_fact_text_in_the_same_block(tmp_path, monkeypatch):
    from quantpact import daily_composition as writing

    service, job = sample(tmp_path)
    recipe = service._evidence(job, 1).topic.recipe
    panels = writing._PLANS[recipe]
    facts = panels[0].facts.replace("共同样本有", "共同样本共有")
    assert facts != panels[0].facts
    monkeypatch.setitem(writing._PLANS, recipe, (replace(panels[0], facts=facts), *panels[1:]))
    with pytest.raises(JobError, match="PATCH_DENIED"):
        service.revise(job, 1, dict(op="paragraph", block_id="lead", text="先看共同名单吗？"))
    assert service.jobs.view(job).revision == 1


def test_edit_rejects_changed_frozen_source_before_fork(tmp_path):
    service, job = sample(tmp_path)
    bundle = service._required(job, 1, "edition")["bundle"]
    image = Path(bundle["private_manifest"]).parent / "reader" / "01.png"
    assert image.read_bytes() == service.preview(job, 1)["01.png"]
    image.write_bytes(b"changed")
    with pytest.raises(JobError, match="PATCH_DENIED"):
        service.revise(job, 1, dict(op="title", text="怎样对照并列的名单"))
    assert service.jobs.view(job).revision == 1


def test_edit_invalidates_only_dependencies(tmp_path):
    service, job = sample(tmp_path)
    before = service.preview(job, 1)
    budget = service.jobs.budget(job)
    initial = hashes(service, job, 1)
    half = COPY["lead"].split("？")[0] + "？"
    new = service.revise(job, 1, dict(op="paragraph", block_id="lead", text=half))
    assert new.revision == 2 and new.state == "private_only"
    edited = service.preview(job, 2)
    assert json.loads(edited["article.json"])["blocks"][0]["paragraphs"][0] == half
    assert (initial.items() - hashes(service, job, 2).items()) == {("observation", initial["observation"])}
    assert all(before[name] == edited[name] for name in ("cover.png", "01.png", "02.png", "03.png"))
    with pytest.raises(JobError, match="STATE_CHANGED"):
        service.revise(job, 1, dict(op="title", text="先看样本"))
    change = service.revise(job, 2, dict(op="chart", block_id="comparison", variant="method"))
    assert change.revision == 3
    changed = service.preview(job, 3)
    assert changed["02.png"] != edited["02.png"]
    assert json.loads(changed["article.json"])["blocks"][1]["figures"][0]["caption"] != (
        json.loads(edited["article.json"])["blocks"][1]["figures"][0]["caption"])
    assert all(changed[name] == edited[name] for name in ("cover.png", "01.png", "03.png"))
    assert hashes(service, job, 3) == hashes(service, job, 2)
    assert service.jobs.budget(job) == budget
    restored = service.revise(job, 3, dict(op="restore", revision=1))
    assert restored.revision == 4 and service.preview(job, 4) == before == service.preview(job, 1)
    assert service.preview(job, 2) == edited
    from quantpact.daily_host import preview
    changes = preview(tmp_path, "author", dict(job_id=job, revision=2))["changes"]
    assert changes == [{"field": "lead", "before": COPY["lead"], "after": half}]
    figure, = preview(tmp_path, "author", dict(job_id=job, revision=3))["changes"]
    assert figure["field"] == "chart.comparison" and "共同样本" in figure["after"]
    assert "{{" not in str(figure)
    with pytest.raises(JobError, match="STATE_CHANGED"):
        service.jobs.begin_sync(job, 1, "a"*64, lambda *_: True)


def test_revise_live_critique_must_be_fresh_and_never_a_repair(tmp_path, monkeypatch):
    from quantpact.daily_article import READER_ACTIONS
    from quantpact.daily_host import preview, settings
    from quantpact.daily_mcp import _dispatch
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    service = _trusted(base)
    job = service.open()["job_id"]

    def pass_review(rev):
        step = service.prepare(job, rev, critique=True)
        material = step["material"]
        result = dict(copy_digest=material["copy_digest"], reviewed=material["blocks"], objections=[])
        assert service.submit(job, rev, "critique", step["request_id"], result, isolated=True)["state"] == "ready"
        return material

    write(service, job, 1, review=True)
    first = pass_review(1)
    old = service._required(job, 1, "edition")["bundle"]
    patch = dict(op="title", text="并列边界怎么读")
    root = base / "daily"
    monkeypatch.setenv("QUANTPACT_DAILY_ACCOUNT", "author")
    value = dict(job_id=job, revision=1, patch=patch)
    status = _dispatch(base/"market", "daily_edit", value)
    assert status["revision"] == 1 and not status["next"] and "fence" in status
    for secret in (COPY["title"], "host:chosen", "author", "material", "audit", "png"):
        assert secret not in str(status)
    saved = settings(root, "author", "host:chosen", dict(action="revise", value=value | {"review": True}))
    assert saved["revision"] == 2 and service.open()["stage"] == "critique"
    latest = pass_review(2)
    assert latest["copy_digest"] != first["copy_digest"] and latest["fields"]["title"] == patch["text"]
    assert service.jobs.budget(job)["repairs_left"] == 2
    for rev in [1, 2]:
        with pytest.raises(JobError, match="STATE_CHANGED|APPROVAL_REQUIRED"):
            service.jobs.begin_sync(job, rev, old["content_hash"], lambda _, r, *args: r == 1)
    with pytest.raises(JobError, match="STATE_CHANGED|APPROVAL_REQUIRED"):
        service.jobs.begin_sync(job, 2, old["content_hash"], lambda *_: True)
    historical = _dispatch(base/"market", "daily_view", dict(job_id=job, revision=1))
    assert json.loads(historical["fence"].splitlines()[1])["revision"] == 1
    prior = preview(root, "author", dict(job_id=job, revision=1))
    assert prior["reader"]["title"] == COPY["title"] and prior["current_revision"] == 2
    assert not prior.get("next_revision") and not prior.get("editable")
    view = service.revise(job, 2, {"op": "restore", "revision": 1})
    assert view.state == "private_only" and view.revision == 3
    assert "reader.zip" not in service.preview(job, 3)
    with pytest.raises(JobError, match="BUDGET_EXHAUSTED"):
        service.revise(job, 3, {"op": "topic", "rank": 2})


def test_branch_second_topic_from_published_batch_then_restore(tmp_path, monkeypatch):
    from quantpact.daily_host import live_step, preview
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary", "model_copy")
    service = _trusted(base)
    job = service.open()["job_id"]
    write(service, job, 1)
    service.revise(job, 1, dict(op="paragraph", block_id="lead", text="成交额能代表谁？"))
    service.revise(job, 2, dict(op="style", style="compact"))
    previous = service.preview(job, 3)
    assert previous["article.html"] != service.preview(job, 2)["article.html"]
    branch = service.revise(job, 3, dict(op="topic", rank=2))
    assert branch.revision == 4 and branch.state == "composing" and service.open()["stage"] == "copy"
    step = service.prepare(job, 4)
    assert "上涨家数" in step["material"]["question"]
    assert all(old not in str(step) for old in [COPY["title"], "成交额能代表谁", "host:chosen", "audit"])
    with pytest.raises(JobError, match="BUSY"):
        service.revise(job, 4, dict(op="restore", revision=3))
    prose = dict(title="今日上涨面怎么看", alternatives=["只看连续够吗", "名单中的平盘算在哪边"],
                 summary="把逐日收涨占比和连续记录放在一起读，再向前追溯哪些观测可以相互比较。",
                 lead="记得昨天的名单，今天再看时，里面的名字还能逐个对得上吗？",
                 observation=["先在当天的记录中找出以收盘价和前收盘相比收涨的股票，平盘仍留在名单里。",
                              "把这些收涨的名字同有记录的家数相比，才是图中当天的读数。",
                              "读折线时不妨从末端回头找，碰到压线的点就得停下来。"],
                 comparison=["按先后把日期切开，再分别去数满足要求的日期，可以把注意力放在频率上。",
                             "这里按日期统计有效观测，分母和按股票计的口径不同。",
                             "把相同的日期重新排序，频率不受影响，连续的长度却可能不同。"],
                 context=["把每天的读数排好序可以看到两端，但光看两端并不知道日期的次序。",
                          "同样多的名字仍有可能出现更替，必须把前后名单放在一起核对。",
                          "要看下一期表现，还得确认后面有可供配对的观测。"],
                 caution="遇到空日不去填补缺口，也不能假定当天收涨的股票在缺口之后仍然收涨。",
                 follow_up="等新的交易记录到了，前后都在的名字和当天整份名单能否给出相近的读数？")
    result = service.submit(job, 4, "copy", step["request_id"], prose | {"title": "有2次"})
    assert result["stage"] == "repair" and result["revision"] == 5, result
    assert write(service, job, 5, {"changes": {"title": prose["title"]}})["state"] == "private_only"
    root = base / "daily"
    assert preview(root, "author", dict(job_id=job, revision=4))["next_revision"] == 5
    assert preview(root, "author", dict(job_id=job, revision=5))["reader"]["title"] == prose["title"]
    assert live_step("open", root, "author", "host:chosen", {})["revision"] == 5
    service.revise(job, 5, dict(op="chart", block_id="context", variant="common"))
    with_common = json.loads(service.preview(job, 6)["article.json"])
    assert "共同样本" in with_common["blocks"][-1]["figures"][0]["title"]
    restored = service.revise(job, 6, dict(op="restore", revision=3))
    assert restored.revision == 7 and service.preview(job, 7) == previous
    assert service.jobs.budget(job) == dict(model_left=1, repairs_left=1, research_left=10, seconds_left=300)


def test_rehearsal_edit_and_private_feedback(tmp_path, monkeypatch):
    from quantpact.daily_host import preview, settings
    from quantpact.daily_mcp import _dispatch
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT", str(tmp_path))
    service, job = sample(tmp_path)
    base = dict(job_id=job, revision=1)
    bad = [dict(op="feedback", rating="采用"), dict(op="title", text="<img>"),
           dict(op="chart", block_id="context", variant="method", caption="冒充图注"),
           dict(op="paragraph", block_id="lead", text="{{up_share}}"),
           dict(op="topic", rank=4), dict(op="restore", revision=True)]
    for patch in bad:
        with pytest.raises((JobError, ValueError)):
            _dispatch(tmp_path, "daily_edit", base | dict(patch=patch))
    assert service.jobs.view(job).revision == 1
    patch = dict(op="paragraph", block_id="comparison", paragraph=2, text="先从原名单核对边界并列。")
    revised = _dispatch(tmp_path, "daily_edit", base | dict(patch=patch))
    assert revised["revision"] == 2 and not revised.get("feedback")
    now = dict(job_id=job, revision=2)
    view = preview(tmp_path, "author", now)
    assert view["reader"]["blocks"][1]["paragraphs"][2] == patch["text"]
    assert view["editable"] and not view["week"]["ratings"]
    assert view["changes"] == [{"field": "comparison", "paragraph": 2,
                                "before": COPY["comparison"][1], "after": patch["text"]}]
    assert "changes" not in _dispatch(tmp_path, "daily_view", now)["edit"]
    with pytest.raises(ValueError):
        service.feedback(job, 2, "采用", "任意私人文字")
    ack = settings(tmp_path, "author", None, dict(action="feedback", value=now | dict(
        rating="小改", reason="事实修正", seconds=17)))
    assert ack["saved"] and ack["week"]["issues"] == {"事实修正": 1}
    assert ack["week"]["seconds"] == 17
    service.feedback(job, 2, "重写", "重复选题")
    assert preview(tmp_path, "author", now)["week"]["ratings"] == {"重写": 1}
    assert "重复选题" not in str(_dispatch(tmp_path, "daily_view", now))


def test_local_edit_latency_and_unchanged_blocks(tmp_path):
    service, job = sample(tmp_path)
    original = hashes(service, job, 1)
    from quantpact.daily_host import preview
    samples = []
    for revision in range(1, 11):
        start = perf_counter()
        text = "这份名单能代表谁？" if revision % 2 else COPY["lead"]
        new = service.revise(job, revision, dict(op="paragraph", block_id="lead", text=text))
        result = preview(tmp_path, "author", dict(job_id=job, revision=revision+1))
        samples.append(perf_counter()-start)
        assert new.revision == revision+1 and result["reader"]["blocks"][0]["paragraphs"][0] == text
        assert result["changes"][0]["field"] == "lead"
        current = hashes(service, job, revision+1)
        for key in ("comparison", "context"):
            assert current[key] == original[key]
    assert service.jobs.budget(job) == dict(model_left=2, repairs_left=2, research_left=10, seconds_left=300)
    print("Local seconds", [round(v, 3) for v in samples], "P90", round(sorted(samples)[8], 3))
    assert sorted(samples)[8] <= 90


def test_initial_repair_fence_stops_at_first_edition_even_after_author_edits(tmp_path, monkeypatch):
    from quantpact.daily_host import preview
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary", "model_copy")
    service = _trusted(base)
    job = service.open()["job_id"]
    assert write(service, job, 1, dict(COPY, title="有4次"))["stage"] == "repair"
    assert write(service, job, 2, {"changes": {"title": COPY["title"]}})["state"] == "private_only"
    service.revise(job, 2, dict(op="title", text="先核对谁"))
    service.revise(job, 3, dict(op="title", text="谁在界线上"))
    view = preview(base/"daily", "author", dict(job_id=job, revision=1))
    assert view["next_revision"] == 2
    old = preview(base/"daily", "author", dict(job_id=job, revision=2))
    assert old["reader"]["title"] == COPY["title"] and old["current_revision"] == 4


def test_branch_never_adopts_previous_copy_and_can_recover_before_completion(tmp_path):
    from quantpact.daily_host import preview
    service, job = sample(tmp_path)
    view = service.revise(job, 1, dict(op="topic", rank=2))
    assert view.state == "composing"
    result = write(service, job, 2)
    assert result["stage"] == "repair" and COPY["title"] not in str(result)
    receipt = preview(tmp_path, "author", dict(job_id=job, revision=3))
    assert receipt["recoverable"] and receipt["previous"] == [1]
    restored = service.revise(job, 3, dict(op="restore", revision=1))
    assert restored.state == "private_only" and restored.revision == 4
    assert service.preview(job, 4) == service.preview(job, 1)
    assert service.jobs.budget(job)["model_left"] == 1


def test_published_batch_with_one_qualified_question(tmp_path):
    from quantpact.market import publish
    batch = _published(tmp_path)
    for row in batch["days"][max(batch["days"])].values():
        row[2] = "1000000"
    publish(tmp_path / "market", batch)
    _authorize(tmp_path, "local_research", "model_summary")
    service = _trusted(tmp_path)
    job = service.open()["job_id"]
    assert write(service, job, 1)["state"] == "private_only"
    assert not service.edit_info(job, 1)["topics"]
    before = service.jobs.budget(job)
    with pytest.raises(JobError, match="NO_TOPIC"):
        service.revise(job, 1, dict(op="topic", rank=2))
    assert service.jobs.budget(job) == before and service.open()["revision"] == 1


@pytest.mark.parametrize("recipe", ["turnover_concentration", "volume_breadth", "board_rank", "breadth_streak",
                                    "ma20_breadth", "indicator_explainer"])
def test_method_graphics_teach_an_alternate_reading_for_each_slot(recipe):
    from test_daily_evidence import inputs
    from test_daily_images import _edition

    from quantpact import daily_composition as writing
    from quantpact import daily_versions
    from quantpact.daily_evidence import bind
    from quantpact.daily_images import image_map
    evidence = _edition(recipe)[1] if recipe == "board_rank" else bind(*inputs(recipe))
    article = writing.compose(evidence, writing.editorial_outline(evidence), writing.parse_prose(COPY))
    charts = tuple(daily_versions._variant(chart, "method", evidence) for chart in article.chart_specs)
    with_method = article.model_copy(update={"chart_specs": charts})
    rendered = image_map(with_method, evidence, synthetic=True)
    for a, b in zip(article.chart_specs, charts, strict=True):
        assert a.title not in b.title and a.caption not in b.caption
        assert rendered[b.id]["title"] == b.title and "{{" not in rendered[b.id]["caption"]


def test_persistent_edition_failure_does_not_trap_reader(tmp_path, monkeypatch):
    from quantpact import daily_controller
    from quantpact.daily_host import preview, settings
    service, job = sample(tmp_path)
    original = daily_controller.draw_assets
    before = service.jobs.budget(job)

    def fail_for_new_title(article, *args, **kwargs):
        if article.title == "哪些股票在边界":
            raise ValueError("PRIVATE_SENTINEL")
        return original(article, *args, **kwargs)

    monkeypatch.setattr(daily_controller, "draw_assets", fail_for_new_title)
    ref = dict(job_id=job, revision=2)
    change = dict(job_id=job, revision=1, patch=dict(op="title", text="哪些股票在边界"))
    reply = settings(tmp_path, "author", None, dict(action="revise", value=change))
    assert reply["revision"] == 2 and reply["state"] == "blocked"
    assert not service.jobs.pending(job)
    assert service.open()["state"] == "blocked"
    receipt = preview(tmp_path, "author", ref)
    assert receipt["recoverable"] and not receipt["pending"] and "恢复" in receipt["reason"]
    assert receipt["previous"] == [1] and "PRIVATE_SENTINEL" not in str(receipt)
    restored = settings(tmp_path, "author", None, dict(
        action="revise", value=ref | dict(patch=dict(op="restore", revision=1))))
    assert restored["revision"] == 3
    assert service.preview(job, 3) == service.preview(job, 1)
    assert service.jobs.budget(job) == before


def test_interrupted_edition_recovery_fences_expired_worker(tmp_path, monkeypatch):
    from quantpact import daily_controller
    from quantpact.daily_host import preview
    service, job = sample(tmp_path)
    before = service.jobs.budget(job)
    ref = dict(job_id=job, revision=2)

    def stopped(*args, **kwargs):
        raise SystemExit

    with monkeypatch.context() as patch:
        patch.setattr(daily_controller, "draw_assets", stopped)
        with pytest.raises(SystemExit):
            service.revise(job, 1, dict(op="title", text="哪些股票在边界"))
    old = service.jobs.checkpoint(job, 2, "edition")[0]
    assert not preview(tmp_path, "author", ref)["recoverable"]
    with pytest.raises(JobError, match="BUSY"):
        service.revise(job, 2, dict(op="restore", revision=1))
    service.jobs.clock = lambda: 10**11
    successor = service.jobs.claim(job, "checking", 2, "edition", {})
    with pytest.raises(JobError, match="LEASE_LOST"):
        service.jobs.fail_edition(old)
    assert service.jobs.checkpoint(job, 2, "edition")[0].token == successor.token
    with monkeypatch.context() as patch:
        patch.setattr(daily_controller.DailyJobs, "__init__", with_expired_clock(daily_controller.DailyJobs.__init__))
        assert preview(tmp_path, "author", ref)["recoverable"]
        assert service.jobs.checkpoint(job, 2, "edition")[0].token == successor.token
        reopened = local_controller(root=tmp_path)
        assert reopened.revise(job, 2, dict(op="restore", revision=1)).revision == 3
    with pytest.raises(JobError, match="LEASE_LOST"):
        service.jobs.complete(successor, {}, "verified")
    assert service.preview(job, 1) == service.preview(job, 3)
    assert service.jobs.budget(job) == before


def with_expired_clock(constructor):
    def reopen(self, *args, **kwargs):
        constructor(self, *args, clock=lambda: 10**11 + 61, **kwargs)
    return reopen


def test_concurrent_topic_choice_computes_once_and_reuses_returning_topic(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    service, job = sample(tmp_path)
    original = service._research
    started, release = Event(), Event()
    calls = []

    def pause(*args, **kwargs):
        calls.append(kwargs["choice"])
        started.set()
        if len(calls) == 1:
            assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_research", pause)
    choice = dict(op="topic", rank=2)
    with ThreadPoolExecutor() as pool:
        winner = pool.submit(service.revise, job, 1, choice)
        try:
            assert started.wait(5)
            with pytest.raises(JobError, match="BUSY"):
                service.revise(job, 1, choice)
            with pytest.raises(JobError, match="BUSY"):
                service.revise(job, 1, dict(op="topic", rank=3))
        finally:
            release.set()
        assert winner.result().revision == 2
    assert service.revise(job, 2, dict(op="restore", revision=1)).revision == 3
    assert service.revise(job, 3, choice).revision == 4
    assert calls == [2]
    assert service._evidence(job, 4) == service._evidence(job, 2)
    assert service.jobs.budget(job)["model_left"] == 2


def test_failed_topic_lease_releases_for_retry(tmp_path, monkeypatch):
    service, job = sample(tmp_path)
    choice = dict(op="topic", rank=2)

    def fail(*args, **kwargs):
        assert service.jobs.pending(job)["request"] == "topic"
        raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(service, "_research", fail)
        with pytest.raises(OSError):
            service.revise(job, 1, choice)
    assert service.jobs.pending(job) is None
    assert service.revise(job, 1, choice).revision == 2


def test_old_copy_moved_across_fields_still_needs_rewriting(tmp_path):
    service, job = sample(tmp_path)
    service.revise(job, 1, dict(op="topic", rank=2))
    copied = COPY | dict(lead="  " + COPY["summary"].replace("，", "、 ") + " ",
                         comparison=[COPY["observation"][1], COPY["title"], "先核对当天收涨的股票。"])
    result = write(service, job, 2, copied)
    assert result["stage"] == "repair"
    flagged = {(item["field"], item["paragraph"]) for item in result["feedback"]}
    assert {("lead", None), ("comparison", 1), ("comparison", 2)} <= flagged
    assert ("comparison", 3) not in flagged and COPY["title"] not in str(result)


def test_expired_topic_worker_cannot_release_the_new_reservation(tmp_path):
    service, job = sample(tmp_path)
    store = service.jobs
    key = (job, "private_only", 1, "breadth_streak")
    store.clock = lambda: 100
    first = store.reserve_topic(*key)
    store.clock = lambda: 401
    next_lease = store.reserve_topic(*key)
    store.release_topic(first)
    assert store.checkpoint(job, 1, "topic")[0].token == next_lease.token
    with pytest.raises(JobError, match="BUSY"):
        service.revise(job, 1, dict(op="title", text="先看谁在名单里"))
    store.release_topic(next_lease)
    assert service.revise(job, 1, dict(op="title", text="先看谁在名单里")).revision == 2


@pytest.mark.parametrize("branch", ["topic", "critique", "blocked"])
def test_cancel_edit_keeps_verified_history(tmp_path, monkeypatch, branch):
    from quantpact.daily_host import preview, settings
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    grants = _authorize(base, "local_research", "model_summary", "model_copy")
    service = _trusted(base)
    job = service.open()["job_id"]
    write(service, job, 1, dict(COPY, title="有4次"))
    write(service, job, 2, {"changes": {"title": COPY["title"]}})
    service.revise(job, 2, dict(op="title", text="再看并列"))
    originals = [service.preview(job, n) for n in [2, 3]]
    if branch == "critique":
        service.revise(job, 3, dict(op="style", style="compact"), review=True)
    else:
        service.revise(job, 3, dict(op="topic", rank=2))
    step = service.prepare(job, 4, critique=branch == "critique")
    if branch == "blocked":
        service.fail_dispatch(job, 4, step["stage"], step["request_id"], "invalid")
    budget = service.jobs.budget(job)
    ref = dict(job_id=job, revision=4)
    root = base / "daily"
    assert settings(root, "author", "host:chosen", dict(action="cancel", value=ref))["saved"]
    assert not service.open()["next"] and service.jobs.budget(job) == budget
    assert not service.jobs.pending(job)
    for name in ("research", "copy", "edit", "critique"):
        assert not service.jobs.checkpoint(job, 4, name)
    assert preview(root, "author", ref)["previous"] == [3, 2]
    for rev, files in enumerate(originals, 2):
        assert service.preview(job, rev) == files
        view = preview(root, "author", dict(job_id=job, revision=rev))
        assert view["stage"] == "history" and not view["editable"]
    with pytest.raises(JobError):
        service.submit(job, 4, step["stage"], step["request_id"], COPY, isolated=True)
    grants.revoke("local_research")
    with pytest.raises(PermissionError):
        service.preview(job, 2)


def test_last_model_call_switch_requires_acceptance(tmp_path):
    service, job = sample(tmp_path)
    service.revise(job, 1, dict(op="topic", rank=2))
    write(service, job, 2)
    service.revise(job, 3, dict(op="restore", revision=1))
    assert service.jobs.budget(job)["model_left"] == 1
    choice = dict(op="topic", rank=2)
    with pytest.raises(JobError, match="PRIVATE_CONSENT_REQUIRED"):
        service.revise(job, 4, choice)
    assert not service.jobs.pending(job)
    assert service.revise(job, 4, choice | {"accept_private": True}).revision == 5


def test_owner_receives_local_length_advice(tmp_path):
    from quantpact.daily_host import preview
    service, job = sample(tmp_path)
    advice = service.status(job)["advice"]
    assert advice
    view = preview(tmp_path, "author", dict(job_id=job, revision=1))
    assert all(any(item["reason"] in text for text in view["notes"]) for item in advice)


def test_old_claim_can_only_be_fixed_by_a_compliant_revision(tmp_path, monkeypatch):
    import re

    from quantpact import daily_composition as writing

    with monkeypatch.context() as old:
        old.setattr(writing, "_CLAIM", re.compile("逐笔"))
        service = local_controller(root=tmp_path)
        job = service.open()["job_id"]
        payload = COPY | dict(lead="读者通常会把这两项混淆。")
        assert write(service, job, 1, payload)["state"] == "private_only"
    before = service.preview(job, 1)
    budget = service.jobs.budget(job)
    change = dict(op="paragraph", block_id="lead", text=COPY["lead"])
    for patch in (dict(op="title", text="样本怎么选"), dict(op="style", style="compact"),
                  dict(op="chart", block_id="observation", variant="method"),
                  change | dict(text="不少人会混淆样本。"), change | dict(text="这里有5家。")):
        with pytest.raises(JobError, match="PATCH_DENIED"):
            service.revise(job, 1, patch)
    assert service.revise(job, 1, change).revision == 2
    assert service._draft(job, 2)["prose"] == COPY
    with pytest.raises(JobError, match="PATCH_DENIED"):
        service.revise(job, 2, dict(op="restore", revision=1))
    assert service.jobs.view(job).revision == 2
    assert service.preview(job, 1) == before and service.jobs.budget(job) == budget


def test_banned_words_only_check_the_selected_layout(tmp_path, monkeypatch):
    from quantpact import daily_composition as writing
    from quantpact.daily_policy import OperatorSettings, Preferences

    OperatorSettings(tmp_path).set_preferences(Preferences(banned_words=("新版专用",)))
    service, job = sample(tmp_path)
    old = service._draft(job, 1)["article"]
    recipe = service._evidence(job, 1).topic.recipe
    panels = writing._PLANS[recipe]
    panel = replace(panels[0], heading="新版专用小标题", title="新版专用图题")
    monkeypatch.setitem(writing._PLANS, recipe, (panel, *panels[1:]))
    monkeypatch.setitem(writing._SUBTITLES, recipe, "新版专用副题")
    assert service.revise(job, 1, dict(op="title", text="怎样核对并列的名单")).revision == 2
    edited = service._draft(job, 2)["article"]
    assert edited["blocks"] == old["blocks"] and edited["chart_specs"] == old["chart_specs"]
    assert edited["cover"]["subtitle"] == old["cover"]["subtitle"]
    for patch in (dict(op="title", text="新版专用标题"),
                  dict(op="chart", block_id="observation", variant="original")):
        with pytest.raises(JobError, match="PATCH_DENIED"):
            service.revise(job, 2, patch)
    assert service.jobs.view(job).revision == 2
