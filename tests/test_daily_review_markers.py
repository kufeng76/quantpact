import json
import pytest
from quantpact import daily_sentence as ds
from test_daily_study_flow import study_reply
from quality_support import dispatch


@pytest.mark.parametrize("fault,reason", [
    ("absent","coverage_missing"),("shape","coverage_type"),("short","coverage_count"),
    ("order","coverage_order"),("desk","coverage_other_desk"),("stale","coverage_mismatch"),
    ("unexpected","extras"),("address","address"),("clean",None)])
def test_review_marker_protocol_is_enforced_by_host(workspace, fault, reason):
    import sqlite3
    def reply(req):
        response = study_reply(req)
        if req["stage"] == "critique":
            form = json.loads(req["prompt"].splitlines()[-1])
            data = json.loads(response["text"])
            assert data.keys() == {"reviewed","objections"}
            body = ds.unpack(form)
            assert data["reviewed"] == ds.markers(body, form["desk"])
            if form["desk"] == "editor":
                if fault == "absent":
                    del data["reviewed"]
                elif fault == "shape":
                    data["reviewed"] = {}
                elif fault == "short":
                    data["reviewed"].pop()
                elif fault == "order":
                    data["reviewed"].reverse()
                elif fault == "desk":
                    data["reviewed"] = ds.markers(body, "facts")
                elif fault == "stale":
                    data["reviewed"] = ds.markers(body | {"copy_digest":"0"*64}, "editor")
                elif fault == "unexpected":
                    data["edits"] = []
                elif fault == "address":
                    data["objections"] = [dict(id=True, code="scope")]
                response["text"] = json.dumps(data)
        return response
    status, calls = dispatch(reply, "S1")
    assert status == int(bool(reason)) and len(calls)==3
    with sqlite3.connect(next(workspace.rglob("jobs.sqlite3"))) as conn:
        output, = conn.execute("SELECT output FROM steps WHERE request='critique'").fetchone()
        result = json.loads(output)
    assert result.get("review_failure") == reason
    assert (result["critique"] is None) == bool(reason)


def test_previous_desk_must_still_match_in_editor_submission(workspace):
    import sqlite3
    from hashlib import sha256
    def reply(req):
        response = study_reply(req)
        if json.loads(req["prompt"].splitlines()[-1]).get("desk") == "editor":
            with sqlite3.connect(next(workspace.rglob("jobs.sqlite3"))) as db:
                out, = db.execute("select output from steps where request='facts'").fetchone()
                data = json.loads(out)
                data["coverage"].reverse()
                raw = json.dumps(data)
                db.execute("update steps set output=?,output_hash=? where request='facts'",
                           (raw,sha256(raw.encode()).hexdigest()))
        return response
    status,calls = dispatch(reply,"V2")
    assert status == 1 and len(calls)==3
    with sqlite3.connect(next(workspace.rglob("jobs.sqlite3"))) as db:
        out, = db.execute("select output from steps where request='critique'").fetchone()
        assert json.loads(out)["review_failure"] == "facts_changed"
