"""Grouped sentence edits, repeat authority and independent R29 replay."""
import json
import sqlite3

import pytest

from quantpact.daily_host import _prompt
from test_daily_redraft import pair, start, submit, suggestion, verdict
from quality_support import dispatch, scripted


def issue(block, number, code):
    return dict(block_id=block, sentence=number, code=code)


def grouped(step):
    reply = suggestion(step)
    reply["objections"].extend([issue("observation", 3, "repeat"), issue("observation", 1, "scope")])
    reply["pairs"] = [pair(2, "observation", 1)]
    reply["edits"][0]["covers"] = [1, 2, 3]
    return reply


def test_repeat_and_multiple_objections_require_a_fresh_verdict(base):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    reply = grouped(step)
    view = submit(ctrl, step, reply)
    assert view["revision"] == 2 and view["next"] == "host_critique"
    assert view["budget"]["repairs_left"] == 1 and view["budget"]["model_left"] == 1
    first = ctrl._required(job, 1, "critique")
    assert first["critique"]["objections"] == reply["objections"]
    assert first["pairs"] == reply["pairs"]
    assert first["edits"] == dict(changes=reply["edits"], pairs=reply["pairs"])
    new = ctrl.prepare(job, 2, critique=True)
    assert not {"edits", "editable", "objections", "pairs"} & new["material"].keys()
    assert new["material"]["fields"]["observation"] == step["material"]["fields"]["observation"].replace(
        reply["edits"][0]["quote"], reply["edits"][0]["replacement"])
    final = submit(ctrl, new, verdict(new, objections=[issue("observation", 1, "scope")]))
    assert final["state"] == "private_only" and final["budget"]["model_left"] == 0


@pytest.mark.parametrize("tampered", ["review", "edit", "bool", "float"])
def test_independent_quality_replay_uses_only_checkpoint_edits(workspace, tampered):
    from quantpact.daily_jobs import JobError
    from evaluations.r29 import quality

    def reply(request):
        response = scripted(request)
        material = json.loads(request["prompt"].splitlines()[-1])
        if request["stage"] == "copy" and tampered == "review":
            assert "cover_line" in material
            payload = json.loads(response["text"])
            payload["cover_line"] = "名单之外的读图线索"
            for k in ("observation", "comparison", "context"):
                assert len(material[k]) == 1  # Simulate a saved two-paragraph client against the new brief.
                payload[k] = [payload[k][0], "".join(payload[k][1:])]
            response["text"] = json.dumps(payload)
        if request["stage"] == "critique":
            assert ("calculations" in material) == (tampered == "review")
            if tampered == "review":
                from quantpact.daily_review_pack import unpack
                assert material["sheet"] == 1
                material = unpack(material)
            if "editable" in material:
                result = json.loads(response["text"])
                lead = material["editable"]["observation"][0]
                result.update(objections=[issue("chart.observation.caption", 1, "repeat"),
                                          issue("summary", 1, "scope"), issue("observation", 1, "unsupported")],
                              pairs=[pair(1, "observation", 1)],
                              edits=[dict(covers=[1, 3], slot="lead", quote=lead["quote"],
                                          replacement="两边都列出的名字有哪些？"),
                                     dict(covers=[2], slot="summary", quote=material["editable"]["summary"][0]["quote"],
                                          replacement="两份名单的差异会怎样影响合计？")])
                response["text"] = json.dumps(result)
        return response

    code, requests = dispatch(reply, "V1")
    assert code == 0 and [r["stage"] for r in requests] == ["copy", "critique", "critique"]
    folder = workspace/"normal/V1"
    row = json.loads((folder/"result.json").read_text())
    assert [c["objections"] for c in row["calls"][-2:]] == [3, 0]
    quality.validate_redraft(folder, row)

    # Recompute the local step hash. Even if the proposed text still matches
    # the second draft, a different pair cannot authorize that substitution.
    with sqlite3.connect(folder/".local/share/quantpact/daily/jobs.sqlite3") as db:
        query = "SELECT output FROM steps WHERE request='critique' AND rev=1"
        record = json.loads(db.execute(query).fetchone()[0])
        target = record["edits"] if tampered == "edit" else record
        if tampered in {"bool", "float"}:
            target["pairs"][0]["sentence"] = True if tampered == "bool" else 1.0
        else:
            target["pairs"][0] = pair(1, "summary", 1)
        raw = json.dumps(record)
        db.execute("UPDATE steps SET output=?,output_hash=? WHERE request='critique' AND rev=1",
                   (raw, quality.score.digest(raw.encode())))
    with pytest.raises(JobError, match="RESULT_CHANGED"):
        quality.validate_redraft(folder, row)


@pytest.mark.parametrize("fault", ["omitted", "duplicate", "bool", "extra", "unrelated", "unpaired",
                                   "other", "both_fixed", "not_repeat", "injected", "split"])
def test_group_or_pair_cannot_authorize_an_unrelated_edit(base, fault):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    reply = grouped(step)
    edit = reply["edits"][0]
    if fault in {"omitted", "duplicate", "bool", "extra"}:
        edit["covers"] = dict(omitted=[1, 2], duplicate=[1, 2, 2, 3], bool=[True, 2, 3], extra=[1, 2, 3, 4])[fault]
    elif fault == "unrelated":
        reply["objections"][2]["block_id"] = "title"
    elif fault == "unpaired":
        del reply["pairs"]
    elif fault == "other":
        reply["pairs"][0]["sentence"] = 2
    elif fault == "both_fixed":
        reply["pairs"][0] = pair(2, "chart.observation.caption", 1)
    elif fault == "not_repeat":
        reply["objections"][1]["code"] = "scope"
    elif fault == "injected":
        reply["edits"] = dict(changes=reply["edits"], pairs=reply.pop("pairs"))
    else:
        edit["covers"] = [1, 2]
        reply["edits"].append(edit | dict(covers=[3]))
    result = submit(ctrl, step, reply)
    assert result["state"] == "private_only" and result["revision"] == 1
    first = ctrl._required(job, 1, "critique")
    assert first["critique"]["objections"] == reply["objections"] and "edits" not in first
    assert not ctrl.jobs.checkpoint(job, 2, "edit")


def test_editor_checks_conditional_premises_cover_function_and_calculations_in_both_rounds(base):
    ctrl, job = start(base)
    first = ctrl.prepare(job, 1, critique=True)
    assert submit(ctrl, first, suggestion(first))["revision"] == 2
    final = ctrl.prepare(job, 2, critique=True)
    calculations = {"comparison": {"text": "核算读数", "refs": ["common_count"]}}
    for step in (first, final):
        material = step["material"] | dict(calculations=calculations)
        rules, data = _prompt("critique", material).rsplit("\n", 1)
        assert json.loads(data)["calculations"] == calculations
        assert all(word in rules for word in ("未来", "预设", "封面", "用途", "真实重复", "calculations", "独立验算"))
        assert ("covers" in rules) == (step is first)


@pytest.mark.parametrize("paired", [False, True])
def test_plain_group_and_single_legacy_edit_on_protected_repeat(base, paired):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    reply = suggestion(step)
    if paired:
        reply.update(objections=[issue("observation", 3, "repeat")], pairs=[pair(1, "observation", 1)])
    else:
        reply["objections"].append(issue("observation", 1, "scope"))
        reply["edits"][0]["covers"] = [1, 2]
    view = submit(ctrl, step, reply)
    assert view["revision"] == 2 and view["state"] == "checking"
    assert ctrl._required(job, 1, "critique")["critique"]["objections"] == reply["objections"]
