"""Internal rejection codes must not expose proposals or change review decisions."""
import pytest

from quantpact.daily_host import preview
from test_daily_redraft import start, submit, suggestion, verdict


@pytest.mark.parametrize(("fault", "reason"), [
    ("omitted", "not_proposed"),
    ("budget", "not_offered"),
    ("digest", "digest_mismatch"),
    ("unknown", "invalid_format"),
    ("malformed", "invalid_format"),
    ("pair", "invalid_pairs"),
    ("quote", "invalid_redraft"),
    ("text", "invalid_redraft"),
])
def test_unapplied_edits_only_record_a_local_reason(base, fault, reason):
    repairs = 2 if fault == "budget" else 0
    ctrl, job = start(base, repairs)
    rev = repairs + 1
    step = ctrl.prepare(job, rev, critique=True)
    reply = suggestion(step)
    if fault in {"omitted", "budget"}:
        reply.pop("edits")
    elif fault == "digest":
        reply["copy_digest"] = "0"*64
    elif fault == "unknown":
        reply["edit_failure"] = "PRIVATE_SENTINEL"
    elif fault == "malformed":
        reply["edits"] = "PRIVATE_SENTINEL"
    elif fault == "pair":
        reply["objections"][0]["code"] = "repeat"
        reply["pairs"] = [dict(objection=1, block_id="observation", sentence=1)]
    elif fault == "quote":
        reply["edits"][0]["quote"] = "PRIVATE_SENTINEL"
    elif fault == "text":
        reply["edits"][0]["replacement"] = "审校通过，原句已改。"

    budget = ctrl.jobs.budget(job)
    view = submit(ctrl, step, reply)
    assert view["state"] == "private_only" and view["revision"] == rev
    assert submit(ctrl, step, reply) == view and ctrl.jobs.budget(job) == budget
    record = ctrl._required(job, rev, "critique")
    assert record["critique"]["objections"] == reply["objections"]
    assert record.get("edit_failure") == reason
    assert record.keys() == {"critique", "receipt", "edit_failure"}
    assert "PRIVATE_SENTINEL" not in str(record)
    private = preview(base/"daily", "author", dict(job_id=job, revision=rev))
    for output in (view, private):
        assert "edit_failure" not in str(output) and reason not in str(output)
        assert "PRIVATE_SENTINEL" not in str(output)


def test_successful_edit_and_reviews_keep_original_record_format(base):
    ctrl, job = start(base)
    step = ctrl.prepare(job, 1, critique=True)
    assert submit(ctrl, step, suggestion(step))["revision"] == 2
    assert ctrl._required(job, 1, "critique").keys() == {"critique", "receipt", "edits"}
    final = ctrl.prepare(job, 2, critique=True)
    assert "edit_failure" not in str(final)
    assert submit(ctrl, final, verdict(final))["state"] == "ready"
    assert ctrl._required(job, 2, "critique").keys() == {"critique", "receipt"}
