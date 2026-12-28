import json
import sqlite3
import pytest

from quality_support import dispatch, COMMON
from test_daily_study_flow import study_reply
from evaluations.r29 import quality


def run_trial(workspace, fault=None, *, fixed=False, mixed=False):
    start = True
    def reply(req):
        nonlocal start
        wire = json.loads(req["prompt"].splitlines()[-1])
        response = study_reply(req)
        data = json.loads(response["text"])
        if wire.get("desk") == "ruling":
            assert len(wire["casebook"]["targets"]) == 1
            num = wire["casebook"]["targets"][0]
            data = dict(reviewed=wire["reviewed"], changes=[dict(id=num, basis="标题未限定比较范围",replacement="中间名单怎么看")])
            if fault == "coverage":
                data["reviewed"].pop()
            elif fault == "omit":
                data["changes"].clear()
            elif fault == "scope":
                data["changes"][0]["id"] += 1
            elif fault == "deny":
                data["objections"] = []
            elif fault == "invalid":
                data["changes"][0]["replacement"] = "不安全3"
            elif fault == "sentence":
                data["changes"][0]["replacement"] = "替代稿不可记录；"
        elif start and wire.get("desk") == "editor":
            start = False
            title = wire["fields"]["title"][0][0]
            chart = wire["fields"]["chart.context.title"][0][0]
            data["objections"] = [dict(id=chart if fixed else title,code="scope")]
            if mixed:
                data["objections"].append(dict(id=title,code="unsupported"))
        return response | dict(text=json.dumps(data))
    status, requests = dispatch(reply, "V2")
    folder = workspace/"normal/V2"
    return status,requests,folder,json.loads((folder/"result.json").read_text())


@pytest.mark.parametrize("fault",["coverage","omit","scope","deny","invalid"])
def test_bad_ruling_never_removes_the_recorded_objection(workspace, fault):
    status,requests,folder,row = run_trial(workspace,fault)
    assert status == 1 and len(requests)==4 and row["state"]=="private_only"
    with sqlite3.connect(next(folder.rglob("jobs.sqlite3"))) as conn:
        output, = conn.execute("SELECT output FROM steps WHERE request='reading'").fetchone()
        assert json.loads(output)["editor"]["objections"]
        assert not conn.execute("SELECT 1 FROM steps WHERE request='edit'").fetchone()


@pytest.mark.parametrize("fixed,mixed",[(False,False),(True,False),(True,True)])
def test_ruling_rebuilds_and_rechecks_entire_revision(workspace, capsys, fixed, mixed):
    status,requests,folder,row = run_trial(workspace,fixed=fixed,mixed=mixed)
    assert status==0 and row["revision"]==2 and row["state"]=="ready"
    desks = [json.loads(r["prompt"].splitlines()[-1]).get("desk") for r in requests]
    assert desks == [None,"facts","editor"] + ([] if fixed and not mixed else ["ruling"]) + ["facts","editor"]
    quality.validate_redraft(folder,row)
    capsys.readouterr()
    assert quality.main([*COMMON,"--score"])==1
    assert json.loads(capsys.readouterr().out)["successes"]==1


@pytest.mark.parametrize("mode", ["reused", "partial", "conflict", "rejected", "timeout", "refused"])
def test_proposals_never_extend_authority(workspace, mode):
    start = True
    timeout = True
    def reply(req):
        nonlocal start, timeout
        wire = json.loads(req["prompt"].splitlines()[-1])
        response = study_reply(req)
        data = json.loads(response["text"])
        desk = wire.get("desk")
        if desk == "ruling":
            if mode == "timeout" and timeout:
                timeout = False
                return dict(id=req["id"], model=req["model"], error="empty_timeout")
            if mode == "refused":
                return dict(id=req["id"], model=req["model"], error="refused")
            if mode == "conflict":
                assert wire["casebook"]["conflicts"] == [1001]
            data = dict(reviewed=wire["reviewed"], changes=[
                dict(id=1001, basis="明确范围", replacement="中间名单怎么看")])
        elif start and desk:
            if mode in ("reused","partial"):
                issue = dict(id=1007,code="repeat",other=1001)
                if desk == "editor":
                    issue = dict(id=1007,code="repeat",other=1002) if mode=="reused" else dict(id=1002,code="repeat")
                data["objections"]=[issue]
            elif mode=="conflict" or desk=="editor":
                data["objections"]=[dict(id=1001,code="scope")]
                data["edits"]=[dict(id=1001,replacement="含数字5" if desk=="editor" else "问名单")]
            if desk=="editor":
                start=False
        return response | dict(text=json.dumps(data))
    status,requests=dispatch(reply,"V2")
    folder=workspace/"normal/V2"
    row=json.loads((folder/"result.json").read_text())
    if mode in ("reused","partial","refused"):
        assert status==1 and row["state"]=="private_only" and len(requests)==(4 if mode=="refused" else 3)
        with sqlite3.connect(next(folder.rglob("jobs.sqlite3"))) as conn:
            obj=json.loads(conn.execute("select output from steps where request='critique'").fetchone()[0])
        assert len(obj["critique"]["objections"])==(1 if mode=="refused" else 2)
        if mode=="refused":
            assert obj["failure"]=="refused"
    else:
        assert status==0 and len(requests)==(7 if mode=="timeout" else 6)
        quality.validate_redraft(folder,row)


def test_bad_proposal_does_not_destroy_verified_repeat():
    from evaluations.r29.consistency import inputs
    from quantpact import daily_ruling, daily_sentence
    body, _ = inputs(current=True)["V2", "facts"]
    raw = dict(reviewed=daily_sentence.markers(body, "facts"),
               objections=[dict(code="repeat", id=1007, other=1001, basis="无"),
                           dict(code="unsupported", id=1003)],
               edits=[dict(id=1003, replacement="中间名单怎么看")])
    checked = daily_ruling.decode(body, "facts", raw)
    assert "edits" not in checked and checked["audit"]["offer"] == "partial"
    assert checked["objections"][0]["other"] == 1001 and len(checked["audit"]["notes"]) == 1
    assert daily_ruling.partition(body, checked["objections"])["targets"] == [1001, 1003]


def test_rejected_sentence_saves_only_a_local_check_and_field(workspace):
    status, requests, folder, row = run_trial(workspace, "sentence")
    assert status == 1 and len(requests) == 4 and row["state"] == "private_only"
    with sqlite3.connect(next(folder.rglob("jobs.sqlite3"))) as conn:
        raw, = conn.execute("SELECT output FROM steps WHERE request='critique'").fetchone()
    item = json.loads(raw)
    assert item["edit_failure"] == "invalid_redraft"
    assert item["redraft_check"] == dict(field="title", code="sentence_form")
    assert "替代稿不可记录" not in json.dumps(item, ensure_ascii=False)
    assert "edits" not in item and item["critique"]["objections"]
