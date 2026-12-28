import pytest
from quantpact import market
from quantpact.followup import partition, pin_question, resolve_question
from test_research import batch


def rows(**kw):
    return {c: [p, 10, 100] for c, p in kw.items()}


def test_first_partition_then_observe():
    a = rows(a=10, b=9, c=10, d=11)
    b = rows(a=11, b=11, c=12, d=13, e=12)
    c = rows(a=11, b=9, e=10)
    p = partition(a, b, c)
    assert p["new"] == dict(total=3, observed=2, continued=1, missing=1, other=1)
    assert p["held"]["observed"] == 0 and p["held"]["missing"] == 1
    assert p["unclassified"] == 1
    assert partition(a, b, rows(a=9))["new"]["continued"] == 0
    assert partition(a, a, c)["new"]["total"] == 0
    with pytest.raises(ValueError):
        partition(a, [("b", 1), ("b", 2)], c)


def test_asof_and_revision(tmp_path):
    data = batch(tmp_path)
    a, b, c, d = sorted(data["days"])[-4:]
    q = pin_question(tmp_path, data, b, "continuation")
    assert resolve_question(tmp_path, q, data, b)["status"] == "waiting"
    assert resolve_question(tmp_path, q, data, d)["target"] == c
    assert resolve_question(tmp_path, q, data, a)["status"] == "hidden"
    data["days"][a]["swap"] = data["days"][a].pop("600001.SH")
    assert resolve_question(tmp_path, q, data, d)["status"] == "review"
    with pytest.raises(ValueError):
        pin_question(tmp_path, data, d, "private")
    with pytest.raises(ValueError):
        resolve_question(tmp_path, "../bad", data, c)


def test_new_batch_preserves_anchor(tmp_path):
    data = batch(tmp_path)
    a, b, c = sorted(data["days"])[-3:]
    before = dict(data, days={k: v for k, v in data["days"].items() if k <= b})
    del before["digest"]
    initial = market.publish(tmp_path, before)
    q = pin_question(tmp_path, initial, b, "continuation")
    result = resolve_question(tmp_path, q, data, c)
    assert result["status"] == "resolved" and result["origin"] == initial["digest"]
    assert result["current"] == data["digest"] and result["live"]
    assert resolve_question(tmp_path, q, dict(data, days={c: data["days"][c]}), c)["status"] == "review"


def test_group_membership_independent_oracle():
    from quantpact.market_rules import compare_members
    from itertools import chain

    ref = list("abc")
    expected = [["a"], ["b"], ["c"]]
    observed = [["b"], ["a"], ["c"]]
    assert compare_members(ref, chain.from_iterable(observed)).exact
    assert not all(compare_members(a, b).exact for a, b in zip(expected, observed))
    import itertools

    for x, y, z in itertools.product([None, 9, 10, 11], repeat=3):
        values = dict(a=x, b=y, c=z)
        out = partition(
            rows(a=9, b=10, c=10),
            rows(a=11, b=11, c=11),
            rows(**{k: v for k, v in values.items() if v is not None}),
        )
        assert out["new"]["continued"] == sum(v == 11 for v in values.values())
        assert out["new"]["missing"] == list(values.values()).count(None)


def test_replaced_result_is_not_silently_reclassified(tmp_path):
    from copy import deepcopy

    data = batch(tmp_path)
    b, c = sorted(data["days"])[-2:]
    q = pin_question(tmp_path, data, b, "continuation")
    before = resolve_question(tmp_path, q, data, c)
    assert before["status"] == "resolved"
    changed = deepcopy(data)
    del changed["digest"]
    changed["days"][c]["000001.SZ"][0] = "9"
    revised = market.publish(tmp_path, changed)
    assert resolve_question(tmp_path, q, revised, c)["status"] == "review"
    assert resolve_question(tmp_path, q, revised, b)["status"] == "waiting"
    again = pin_question(tmp_path, revised, b, "continuation")
    assert again != q and resolve_question(tmp_path, again, revised, c)["status"] == "resolved"
    (tmp_path / "followups").chmod(0o755)
    assert "groups" not in resolve_question(tmp_path, again, revised, c)


def test_backfill_between_anchor_and_saved_target(tmp_path):
    data = batch(tmp_path)
    b, c, d = sorted(data["days"])[-3:]
    data.pop("digest")
    first = market.publish(tmp_path, dict(data, days={k: v for k, v in data["days"].items() if k != c}))
    q = pin_question(tmp_path, first, b, "continuation")
    revised = market.publish(tmp_path, data)
    assert resolve_question(tmp_path, q, revised, c)["status"] == "review"
    assert resolve_question(tmp_path, q, revised, d)["status"] == "review"
