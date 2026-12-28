"""Run both independent desks through the actual host and isolated socket."""
import json
import pytest
from quality_support import dispatch, COMMON
from test_daily_study_flow import study_reply
from evaluations.r29 import quality


@pytest.mark.parametrize("lost", ["facts", "editor"])
def test_single_confirmed_empty_timeout_uses_fresh_lease(workspace, capsys, lost):
    attempts = []
    def reply(req):
        if req["stage"] == "critique":
            desk = json.loads(req["prompt"].splitlines()[-1])["desk"]
            attempts.append(desk)
            if desk == lost and attempts.count(desk) == 1:
                return dict(id=req["id"],model=req["model"],error="empty_timeout")
        return study_reply(req)
    status, requests = dispatch(reply, "V2")
    assert status == 0 and len({r["id"] for r in requests}) == 4
    assert attempts == ["facts",lost,"editor"]
    capsys.readouterr()
    assert quality.main([*COMMON,"--score"]) == 1
    assert json.loads(capsys.readouterr().out)["successes"] == 1


@pytest.mark.parametrize("fault", ["empty_timeout","refused","coverage","wrong_desk","dissent"])
def test_incomplete_or_negative_review_never_passes(workspace, fault):
    def reply(req):
        result = study_reply(req)
        if req["stage"] == "critique":
            data = json.loads(result["text"])
            if json.loads(req["prompt"].splitlines()[-1])["desk"] == "facts":
                if fault in {"empty_timeout","refused"}:
                    return dict(id=req["id"],model=req["model"],error=fault)
                if fault == "coverage":
                    data["reviewed"].pop()
                if fault == "wrong_desk":
                    data["reviewed"][0] = "editor"
                if fault == "dissent":
                    data["objections"] = [dict(id=1001, code="unsupported")]
                result["text"] = json.dumps(data)
        return result
    status, requests = dispatch(reply, "V2")
    assert status == 1 and len(requests) == {"empty_timeout":3, "dissent":4}.get(fault, 2)
    row = json.loads((workspace/"normal/V2/result.json").read_text())
    assert row["state"] == "private_only"


def test_untrusted_extras_are_not_recorded_even_with_valid_dissent(workspace):
    import sqlite3

    def reply(req):
        result = study_reply(req)
        verdict = json.loads(result["text"])
        if json.loads(req["prompt"].splitlines()[-1]).get("desk") == "facts":
            verdict.update(objections=[dict(id=1001, code="scope", raw="SECRET EXTRA")],
                           edits=[dict(id=1001, replacement="SECRET EXTRA")], extra="SECRET EXTRA")
            result["text"] = json.dumps(verdict)
        return result
    status, requests = dispatch(reply, "V2")
    assert status == 1 and len(requests) == 4
    with sqlite3.connect(next(workspace.rglob("jobs.sqlite3"))) as db:
        rows = dict(db.execute("select request,output from steps"))
        assert "SECRET EXTRA" not in str(rows)
        assert json.loads(rows["critique"])["critique"]["objections"][0]["code"] == "scope"
