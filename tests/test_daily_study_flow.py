import json


from quantpact import daily_composition as writing, daily_article as article
from quantpact.daily_host import _prompt
from quantpact.daily_policy import DailyPolicy
from test_daily_article import _editor_policy
from test_daily_column import payload, ROLES
from test_daily_cross import joint
from quality_support import dispatch, scripted, COMMON


def draft():
    raw = payload()
    return writing.parse_prose(raw | {r:["".join(raw[r])] for r in ROLES})


def test_study_has_three_distinct_local_claims_and_only_one_explanation_per_figure(tmp_path):
    from quantpact.daily_sentence import unpack
    evidence = joint("volume_breadth")
    prose = draft()
    story = writing.compose(evidence, writing.editorial_outline(evidence), prose)
    policy = _editor_policy(tmp_path, evidence.issue.account_alias)
    assert writing.compose(evidence, writing.editorial_outline(evidence, source=story), prose, source=story) == story
    material = article.critique_material(story, evidence, policy)
    assert material["study"] and "joint_both" in material["calculations"]["comparison"]["refs"]
    assert len(material["fields"]["context"].splitlines()) == 5
    material.update(editable=writing.editable(evidence, prose, source=story),slot_room=writing.slot_room(prose))
    data = json.loads(_prompt("critique",material).splitlines()[-1])
    assert data["sheet"] == 2
    assert unpack(data) == material | {"series_count":{k:len(v) for k,v in material["plots"].items()}}
    assert not article.validate_copy(story, evidence)
    assert article.validate_copy(story.model_copy(update={"calculation_digest":"0"*64}), evidence)


def test_study_brief_protects_member_data(tmp_path):
    evidence = joint("ma20_breadth")
    policy = DailyPolicy(tmp_path,evidence.issue.account_alias,None)
    step = writing.writer_material(evidence,policy,synthetic=True,column=True)
    wire = _prompt("copy", step)
    assert "600000" not in wire and "joint_" not in wire and "2025-" not in wire
    fields = json.loads(wire.splitlines()[-1])
    assert all(fields[k]==[""] for k in ROLES)




def study_reply(request):
    response = scripted(request)
    material = json.loads(request["prompt"].splitlines()[-1])
    if request["stage"] == "copy":
        data = json.loads(response["text"])
        assert material["observation"] == [""]
        data["cover_line"] = "名单之外的读图线索"
        for k in ROLES:
            data[k] = ["".join(data[k])]
        response["text"] = json.dumps(data)
    else:
        assert request["stage"] == "critique" and material["sheet"] == 2
    return response


def test_complete_study_review_series(workspace, capsys):
    from evaluations.r29 import quality
    titles = iter(["中间名单怎么看", "换个范围还成立吗", "同样的样本怎么比", None])
    def reply(request):
        answer = study_reply(request)
        if request["stage"] == "critique":
            wire = json.loads(request["prompt"].splitlines()[-1])
            if wire["desk"] == "facts":
                return answer
            new = next(titles)
            assert ("editable" in wire) == bool(new)
            if new:
                result = json.loads(answer["text"])
                key = wire["fields"]["title"][0][0]
                result.update(objections=[dict(id=key,code="scope")], edits=[dict(id=key,replacement=new)])
                answer["text"] = json.dumps(result)
        return answer
    code, requests = dispatch(reply,"V2")
    assert code == 0 and len(requests) == 9
    capsys.readouterr()
    assert quality.main([*COMMON,"--score"]) == 1
    assert json.loads(capsys.readouterr().out)["successes"] == 1


def test_observed_cohorts_supersede_old_possibilities(tmp_path):
    from evaluations.r29.run import batch, PLAN
    for case in PLAN["normal"]:
        if case["recipe"] in ("indicator_explainer", "ma20_breadth"):
            e = joint(case["recipe"],batch(case)["days"])
            policy = DailyPolicy(tmp_path,e.issue.account_alias,None)
            raw = _prompt("copy", writing.writer_material(e,policy,synthetic=True,column=True))
            for phrase in ("重合家数有多种可能", "收涨者能全部合格", "收涨者可能全在合格组外"):
                assert phrase not in raw


def test_every_historical_input_has_reproducible_study_and_review(tmp_path):
    import runpy
    from pathlib import Path
    from quantpact.daily_sentence import unpack
    study = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/study.py"))
    count = 0
    for version, previous, evidence in study["materials"]():
        assert previous["fields"] == version["fields"]
        prose = draft()
        item = writing.compose(evidence,writing.editorial_outline(evidence),prose)
        material = article._review_content(item,evidence)
        assert material["study"] and len(material["calculations"]) == 3
        assert any(k.startswith("joint_") for row in material["calculations"].values() for k in row["refs"])
        material.update(editable=writing.editable(evidence,prose,source=item),slot_room=writing.slot_room(prose))
        data = json.loads(_prompt("critique",material).splitlines()[-1])
        assert unpack(data)==material|{"series_count":{k:len(v) for k,v in material["plots"].items()}}
        count += 1
    assert count == 110


def test_all_frozen_cases_use_new_research_protocol(workspace, capsys):
    from evaluations.r29 import quality
    code, requests = dispatch(study_reply)
    assert code == 0 and len(requests) == 63
    capsys.readouterr()
    assert quality.main([*COMMON, "--score"]) == 0
    score = json.loads(capsys.readouterr().out)
    assert score["automatic"] and score["successes"] == 20 and score["passed"]


def test_old_two_slot_repair_does_not_move_onto_new_single_slot_contract(tmp_path):
    from quantpact.daily_controller import local_controller
    from daily_support import write
    service = local_controller(root=tmp_path)
    job = service.open()["job_id"]
    data = payload()
    data["comparison"][1] = "私有错误3次。"
    assert write(service,job,1,data)["revision"] == 2
    material = service.prepare(job,2)["material"]
    assert material["changes"]["comparison"] == {"2":""}
    assert "私有错误" not in material["instructions"]


def test_rejected_study_cover_never_authorizes_a_title_change():
    import pytest
    from quantpact.daily_controller import _patch, _repair_scope, JobError
    e = joint("volume_breadth")
    prose = draft().model_copy(update={"cover_line":"测试封面3"})
    with pytest.raises(writing.WriterError) as error:
        writing.compose(e,writing.editorial_outline(e),prose)
    bad = dict(working=prose.model_dump(mode="json"), feedback=error.value.feedback)
    assert _repair_scope(bad,bad) == {"cover_line":None}
    with pytest.raises(JobError):
        _patch(bad,{"changes":{"title":"越权修改"}},bad)
    amended = _patch(bad,{"changes":{"cover_line":"收涨者的交集"}},bad)
    assert amended["title"] == prose.title
    writing.compose(e,writing.editorial_outline(e),writing.parse_prose(amended))
