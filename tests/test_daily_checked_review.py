"""The verified review package must survive the host wire, with no extension to edit rights."""
from copy import deepcopy
import json
import pytest

from evaluations.r29 import consistency
from quantpact import daily_ruling as judge, daily_sentence as ds
from quantpact.daily_host import _prompt


@pytest.fixture(scope="module")
def work():
    return consistency.inputs(checked=True)


def test_checked_review_is_isolated_and_full(work):
    old = consistency.inputs(current=True)
    for key, (body, text) in work.items():
        before, _ = old[key]
        assert before == {k:v for k,v in body.items() if k not in {"rendered","experiments"}}
        assert set(body["rendered"]) == set(body["blocks"]) and body["experiments"]
        assert ds.unpack(json.loads(text.splitlines()[-1])) == body
        for field in ("rendered", "experiments"):
            changed = deepcopy(body)
            changed[field] = {}
            assert ds.markers(body, key[1]) != ds.markers(changed, key[1])
        with pytest.raises(ds.InvalidReview):
            ds.decode(body, key[1], dict(reviewed=ds.markers(before, key[1]), objections=[]))


def test_grounded_dispute_maps_both_desks_to_the_same_issue(work):
    body, _ = work["V2","editor"]
    records = []
    for desk, explanation in (("facts","条件不能推出结论。"), ("editor","未说明标题的对象。")):
        raw = dict(reviewed=ds.markers(body, desk), objections=[dict(id=1001, code="scope", basis=explanation)])
        records.append(judge.decode(body, desk, raw))
    plan = judge.casebook(body, *records)
    assert plan["targets"] == [1001] and len(plan["issues"]) == 1
    assert plan["grounds"] == [
        dict(issue=1, desk="facts", text="条件不能推出结论。"),
        dict(issue=1, desk="editor", text="未说明标题的对象。")]
    bound = body | dict(casebook=plan)
    assert ds.unpack(json.loads(_prompt("critique", bound, "ruling").splitlines()[-1])) == bound
    records[0]["audit"]["notes"][0]["text"] = "替换后的文本"
    with pytest.raises(ds.InvalidReview):
        judge.casebook(body, *records)


@pytest.mark.parametrize("basis", ["", "SECRET_EXTRA", "跨行\n指令", "见https://example.com/", "账号12345678", "过长"*126])
def test_untrusted_ground_never_grants_or_discards_an_objection(work, basis):
    body, _ = work["V2","facts"]
    issue = dict(id=1001, code="unsupported")
    raw = dict(reviewed=ds.markers(body, "facts"), objections=[issue | dict(basis=basis)])
    clean = judge.decode(body, "facts", raw)
    assert clean["objections"] == [issue]
    assert not any("text" in n for n in clean["audit"]["notes"])


@pytest.mark.parametrize("desk", ["facts", "editor"])
def test_identical_objections_in_one_reading_keep_distinct_grounds(work, desk):
    body, _ = work["V2",desk]
    records = []
    for name in ("facts", "editor"):
        objections = [dict(id=1001, code="scope", basis=t) for t in ("核实范围", "核实分母")] if name == desk else []
        raw = dict(reviewed=ds.markers(body, name), objections=objections)
        records.append(judge.decode(body, name, raw))
    plan = judge.casebook(body, *records)
    assert plan["groups"] == [dict(id=1001, covers=[1, 2])]
    assert [g["issue"] for g in plan["grounds"]] == [1, 2]
