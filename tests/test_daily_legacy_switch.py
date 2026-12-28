"""Verify the saved plan across an upgrade, including branches with no finished draft."""
import pytest

from quantpact import daily_composition as writing, daily_layout
from quantpact.daily_jobs import JobError, _digest, _json
from daily_support import COPY
from daily_support import _authorize, _published, _trusted
from daily_support import sample, write


def _fresh():
    # Exercise the real originality check on the second question.
    def different(text):
        return "再看" + text
    return {k: [different(x) for x in v] if isinstance(v, list) else different(v) for k, v in COPY.items()}


def _legacy_question(tmp_path, monkeypatch, stage=None, *, live=False):
    if live:
        _published(tmp_path)
        permissions = _authorize(tmp_path, "local_research", "model_summary", "model_copy")
        service = _trusted(tmp_path)
        job = service.open()["job_id"]
        assert write(service, job, 1)["state"] == "private_only"
    else:
        service, job = sample(tmp_path)
        permissions = None
    with monkeypatch.context() as old:
        old.setattr(daily_layout, "_matched_volume", lambda *_: {})
        assert service.revise(job, 1, dict(op="topic", rank=3)).revision == 2
        assert service._evidence(job, 2).topic.recipe == "volume_breadth"
        if stage == "prepared":
            return service, job, service.prepare(job, 2)
        if stage == "written":
            assert write(service, job, 2, _fresh())["state"] == "private_only"
        if stage == "repair":
            assert write(service, job, 2, _fresh() | {"title": "有2次"})["stage"] == "repair"
    return service, job, permissions


@pytest.mark.parametrize("written", [False, True])
def test_reselecting_a_legacy_question_checks_history_then_starts_a_fresh_copy(tmp_path, monkeypatch, written):
    s, job, _ = _legacy_question(tmp_path, monkeypatch, "written" if written else None)
    research = s._required(job, 2, "research")
    original = s.preview(job, 2) if written else None
    assert s.revise(job, 2, dict(op="restore", revision=1)).revision == 3
    before = s.jobs.budget(job)
    choice = dict(op="topic", rank=3)
    if written:
        with pytest.raises(JobError, match="PRIVATE_CONSENT_REQUIRED"):
            s.revise(job, 3, choice)
    assert s.revise(job, 3, choice | {"accept_private": written}).revision == 4
    assert s.jobs.budget(job) == before
    current = writing.editorial_outline(s._evidence(job, 2)).model_dump(mode="json")
    assert current != research["outline"]
    assert s._required(job, 4, "research") == research | {"outline": current}
    assert s._required(job, 2, "research") == research
    if written:
        assert s.preview(job, 2) == original
    assert write(s, job, 4, _fresh())["state"] == "private_only"
    assert "{{read:pair:" in s._draft(job, 4)["article"]["blocks"][1]["text"]


@pytest.mark.parametrize("stage", [None, "prepared", "repair"])
def test_inflight_copy_and_repair_retain_the_verified_research_layout(tmp_path, monkeypatch, stage):
    s, job, prepared = _legacy_question(tmp_path, monkeypatch, stage)
    revision = 3 if stage == "repair" else 2
    step = prepared or s.prepare(job, revision)
    assert "名单有进出时怎么比" in step["material"]["instructions"]
    payload = {"changes": {"title": _fresh()["title"]}} if stage == "repair" else _fresh()
    assert s.submit(job, revision, step["stage"], step["request_id"], payload)["state"] == "private_only"
    article = s._draft(job, revision)["article"]
    assert "{{read:common_prior_cash}}" in article["blocks"][1]["text"]
    assert article["cover"]["subtitle"] == "换份名单再看收涨范围"
    assert s.revise(job, revision, dict(op="style", style="compact")).state == "private_only"


@pytest.mark.parametrize("corrupt", ["hash", "digest", "reference", "heading", "evidence"])
def test_compatibility_is_not_a_bypass_for_a_changed_research_record(tmp_path, monkeypatch, corrupt):
    s, job, _ = _legacy_question(tmp_path, monkeypatch)
    s.revise(job, 2, dict(op="restore", revision=1))
    raw = s._required(job, 2, "research")
    if corrupt == "digest":
        raw["outline"]["evidence_digest"] = "0" * 64
    elif corrupt == "reference":
        raw["outline"]["sections"][1]["references"].reverse()
    elif corrupt == "heading":
        raw["outline"]["sections"][1]["purpose"] = "错误的标题"
    elif corrupt == "evidence":
        raw["evidence"]["facts"][0]["source"] = "非本期材料"
    data = _json(raw)
    with s.jobs._tx() as db:
        db.execute("UPDATE steps SET output=?, output_hash=? WHERE job=? AND rev=2 AND request='research'",
                   (data, "0"*64 if corrupt == "hash" else _digest(data), job))
    before = s.jobs.budget(job)
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        s.revise(job, 3, dict(op="topic", rank=3))
    assert s.jobs.view(job).revision == 3 and not s.jobs.pending(job)
    assert s.jobs.budget(job) == before


def test_legacy_reuse_does_not_restore_revoked_model_permission(tmp_path, monkeypatch):
    s, job, permissions = _legacy_question(tmp_path, monkeypatch, live=True)
    permissions.revoke("model_summary")
    before = s.jobs.budget(job)
    with pytest.raises(PermissionError):
        s.prepare(job, 2)
    assert s.jobs.budget(job) == before and not s.jobs.pending(job)
    permissions.revoke("local_research")
    with pytest.raises(PermissionError):
        s.revise(job, 2, dict(op="restore", revision=1))


@pytest.mark.parametrize("stage", [None, "prepared", "repair"])
def test_inflight_legacy_layout_cannot_mix_an_old_heading_and_a_new_reference_list(tmp_path, monkeypatch, stage):
    s, job, step = _legacy_question(tmp_path, monkeypatch, stage)
    revision = 3 if stage == "repair" else 2
    record = s._required(job, 2, "research")
    current = writing.editorial_outline(s._evidence(job, revision))
    record["outline"]["sections"][1]["references"] = list(current.sections[1].references)
    raw = _json(record)
    with s.jobs._tx() as db:
        db.execute("UPDATE steps SET output=?, output_hash=? WHERE job=? AND rev=2 AND request='research'",
                   (raw, _digest(raw), job))
    before = s.jobs.budget(job)
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        if stage == "prepared":
            s.submit(job, 2, "copy", step["request_id"], _fresh())
        else:
            s.prepare(job, revision)
    assert s.jobs.budget(job) == before
    assert s.jobs.revisions(job, "edition", revision) == [1]
