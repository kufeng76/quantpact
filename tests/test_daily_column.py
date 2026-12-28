"""Check the published column, not just the existence of a writing prompt."""
import json
from pathlib import Path

import pytest

from quantpact import daily_composition as c, daily_article as a
from quantpact.daily_host import _prompt
from quantpact.daily_policy import DailyPolicy
from daily_support import COPY
from test_daily_article import _editor_policy
from test_daily_story import proof
from evaluations.r29.run import batch

ROLES = ("observation", "comparison", "context")
CASES = json.loads((Path(__file__).parents[1]/"evaluations/r29/cases.json").read_text())["normal"]


def payload():
    return COPY | {k: [COPY[k][0], "".join(COPY[k][1:])] for k in ROLES} | dict(cover_line="总数之外的线索")


def test_column_fields_are_distinct_and_repairable():
    from quantpact.daily_controller import _patch, JobError
    raw = payload()
    prose = c.parse_prose(raw)
    assert c.slot_room(prose)["cover_line"] == 16-len(raw["cover_line"])
    bad = raw | dict(cover_line="标题"*10)
    with pytest.raises(c.WriterError) as err:
        c.parse_prose(bad)
    record = dict(working=bad, feedback=err.value.feedback)
    assert _patch(record, {"changes": {"cover_line": raw["cover_line"]}}, record) == raw
    with pytest.raises(JobError):
        _patch(record, {"changes": {"lead": "越权替换"}}, record)
    assert c.parse_prose(COPY).model_dump(mode="json") == COPY


@pytest.mark.parametrize("case", CASES, ids=lambda x: x["id"])
def test_column_publication_and_independent_review_are_identical(tmp_path, case):
    e = proof(case["recipe"], batch(case)["days"])
    body = c.writer_material(e, DailyPolicy(tmp_path, e.issue.account_alias, None), synthetic=True, column=True)
    assert set(body["sections"]) == set(ROLES)
    assert body["as_of"] == e.issue.as_of
    request = _prompt("copy", body)
    # Local client metadata must not cross the host writing boundary.
    assert request == _prompt("copy", body | dict(sections="PRIVATE", as_of="PRIVATE", contrast="PRIVATE"))
    fields = json.loads(request.splitlines()[-1])
    assert fields["cover_line"] == "" and all(fields[k] == ["", ""] for k in ROLES)
    assert not any(s in request for s in [e.issue.as_of, "亿元", "600000", "copy_digest", "checks", "editable"])
    prose = c.parse_prose(payload())
    article = c.compose(e, c.editorial_outline(e), prose)
    assert article.title != article.cover.title == prose.cover_line
    policy = _editor_policy(tmp_path, e.issue.account_alias)
    review = a.critique_material(article, e, policy)
    from quantpact.daily_findings import build
    editable = c.editable(e, prose, source=article)
    assert editable["cover.title"][0]["slot"] == "cover_line"
    for k, finding, b in zip(ROLES, build(e), article.blocks, strict=True):
        assert k == finding.role == b.block_id
        assert finding.brief in request and finding.text not in request
        assert review["calculations"][k] == dict(text=finding.text, refs=list(finding.refs))
        readers = a.resolve_text(b.text, e)
        assert readers.count(finding.text) == 1 and readers == review["fields"][k]
        for item in editable[k]:
            assert item["quote"] == list(a.reader_sentences(readers))[item["sentence"]-1][0]
            assert item["quote"] not in finding.text
    assert c.compose(e, c.editorial_outline(e, source=article), prose, source=article) == article
    assert c.compose(e, c.editorial_outline(e), c.parse_prose(COPY)).cover.title == COPY["title"]


def test_findings_cannot_be_moved_repeated_or_faked(tmp_path):
    e = proof("volume_breadth")
    draft = c.compose(e, c.editorial_outline(e), c.parse_prose(payload()))
    first = draft.blocks[0]
    for replacement in ["", "{{finding:comparison}}", "{{finding:observation}}另有解释。",
                        "{{finding:observation}}\n{{finding:observation}}"]:
        block = first.model_copy(update=dict(text=first.text.replace("{{finding:observation}}", replacement)))
        edited = draft.model_copy(update=dict(blocks=(block, *draft.blocks[1:])))
        assert a.validate_copy(edited, e)
        with pytest.raises(ValueError):
            c.editorial_outline(e, source=edited)
    for bad in (payload()|dict(cover_line=COPY["title"]), payload()|dict(summary="{{finding:observation}}")):
        with pytest.raises(c.WriterError):
            c.compose(e, c.editorial_outline(e), c.parse_prose(bad))


def test_column_version_and_edit_scope(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_jobs import JobError
    from daily_support import write, sample
    svc = local_controller(root=tmp_path/"current")
    job = svc.open()["job_id"]
    assert write(svc, job, 1, payload())["state"] == "private_only"
    draft = svc._draft(job, 1)
    assert draft["article"]["schema_id"] == "column29"
    assert svc.revise(job, 1, dict(op="title", text="谁进了共同名单")).revision == 2
    assert svc._draft(job, 2)["article"]["cover"] == draft["article"]["cover"]
    patch = dict(op="paragraph", block_id="cover_line", text="范围与口径")
    assert svc.revise(job, 2, patch).revision == 3
    edited = svc._draft(job, 3)["article"]
    assert edited["cover"]["title"] == patch["text"] and edited["title"] == "谁进了共同名单"
    assert edited["blocks"] == draft["article"]["blocks"]
    with pytest.raises(JobError):
        svc.revise(job, 3, patch | dict(block_id="comparison", paragraph=3))
    legacy, old = sample(tmp_path/"prior")
    with pytest.raises(JobError):
        legacy.revise(old, 1, patch)


def test_all_protected_lines_deleted_or_misplaced():
    e = proof("volume_breadth")
    draft = c.compose(e, c.editorial_outline(e), c.parse_prose(payload()))
    stripped = tuple(b.model_copy(update=dict(text=b.text.replace("{{finding:"+b.block_id+"}}\n", "")))
                     for b in draft.blocks)
    for modified in (draft.model_copy(update=dict(blocks=stripped)),
                     draft.model_copy(update=dict(schema_id="article29"))):
        assert a.validate_copy(modified, e)
        with pytest.raises(ValueError):
            c.editorial_outline(e, source=modified)
    with pytest.raises(c.WriterError):
        c.compose(e, c.editorial_outline(e), c.parse_prose(payload()|dict(lead="怎样看？\n如何算？")))


@pytest.mark.parametrize("bad", ["？", "先看谁？\n", "换行\r再看。"])
def test_reject_empty_or_multiline_column_slot(bad):
    e = proof("volume_breadth")
    with pytest.raises(c.WriterError) as exc:
        c.compose(e, c.editorial_outline(e), c.parse_prose(payload()|dict(lead=bad)))
    assert any(row["field"] == "lead" for row in exc.value.feedback)


def test_edition_rechecks_calculation_digest_and_layout(monkeypatch):
    from dataclasses import replace
    from quantpact import daily_findings
    e = proof("volume_breadth")
    prose = c.parse_prose(payload())
    draft = c.compose(e, c.editorial_outline(e), prose)
    old, charts = c._original_panels(e)
    blocks = []
    for block, plan in zip(draft.blocks, old, strict=True):
        rows = block.text.splitlines()
        rows[int(block.block_id == "observation")] = plan.facts
        blocks.append(block.model_copy(update=dict(text="\n".join(rows))))
    mixed = draft.model_copy(update={"blocks": tuple(blocks), "chart_specs": charts})
    assert a.validate_copy(mixed, e)
    broken = draft.blocks[0].model_copy(update=dict(text=draft.blocks[0].text+"\n多出一段。"))
    assert a.validate_copy(draft.model_copy(update=dict(blocks=(broken,*draft.blocks[1:]))), e)
    findings = daily_findings.build(e)
    monkeypatch.setattr(daily_findings, "build", lambda _: tuple(replace(x, text="重算后，"+x.text) for x in findings))
    assert a.validate_copy(draft, e)
    assert a.copy_digest(c.compose(e, c.editorial_outline(e), prose)) != a.copy_digest(draft)
    with pytest.raises(ValueError):
        c.editorial_outline(e, source=draft)


def test_omitted_cover_uses_single_slot_and_localized_feedback(tmp_path):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_host import _location
    from daily_support import write
    svc = local_controller(root=tmp_path)
    job = svc.open()["job_id"]
    bad = payload()
    cover = bad.pop("cover_line")
    assert write(svc, job, 1, bad)["revision"] == 2
    step = svc.prepare(job, 2)
    assert step["material"]["changes"] == {"cover_line": ""}
    assert _location({"field":"cover_line"}) == "封面标题"
    svc.submit(job, 2, "repair", step["request_id"], {"changes":{"cover_line":cover}})
    assert svc._draft(job, 2)["article"]["schema_id"] == "column29"


@pytest.mark.parametrize("field,extra,other", [("lead","先看谁？\n","observation"),("caution","？","context")])
def test_bad_slot_must_not_authorize_section_replacement(field, extra, other):
    from quantpact.daily_controller import _patch, _repair_scope, JobError
    e = proof("volume_breadth")
    raw = payload() | {field: extra}
    with pytest.raises(c.WriterError) as exc:
        c.compose(e, c.editorial_outline(e), c.parse_prose(raw))
    record = dict(working=raw, feedback=exc.value.feedback)
    assert _repair_scope(record, record) == {field: None}
    with pytest.raises(JobError):
        _patch(record, {"changes": {field: payload()[field], other: [s+"还需核对名单。" for s in raw[other]]}}, record)


@pytest.mark.parametrize("recipe,key", [("volume_breadth", "daily_cash"), ("volume_breadth", "daily_breadth"),
                                         ("board_rank","board_returns"), ("board_rank","board_up_shares")])
def test_incomplete_series_is_a_controlled_validation_failure(recipe, key):
    evidence = proof(recipe)
    partial = evidence.model_copy(update={"series":tuple(s for s in evidence.series if s.id != key)})
    with pytest.raises(ValueError):
        c.editorial_outline(partial)
    if recipe == "volume_breadth":
        single = tuple(s.model_copy(update=dict(fact_ids=s.fact_ids[-1:])) if s.id == key else s for s in evidence.series)
        with pytest.raises(ValueError):
            c.editorial_outline(evidence.model_copy(update=dict(series=single)))
