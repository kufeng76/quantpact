"""R31: membership, composition and follow-through use different denominators."""

from dataclasses import replace
from decimal import Decimal
from itertools import product

import pytest
from test_research import batch
from test_studio import saved, start

from quantpact import market
from quantpact.studio_document import basis


def rows(pattern):
    # A dot means no observation, never a flat day.
    return {
        f"60{i:04d}.SH": [{"U": 11, "D": 9, "F": 10}[state], 10, 100]
        for i, state in enumerate(pattern)
        if state != "."
    }


def study(data, *patterns):
    dates = sorted(data["days"])
    for day, pattern in zip(dates, patterns):
        data["days"][day] = rows(pattern)
    return market.analyze(data, dates[len(patterns) - 1])


def test_different_denominators_and_reference_ceiling(tmp_path):
    data = batch(tmp_path)
    summary = study(data, "U" * 10 + "F" * 12 + "U.", "U" * 4 + "F" * 6 + "U" * 12 + ".U")
    f = summary["facts"]
    assert [f["breadth." + k].raw for k in ("before", "after", "changed")] == [10, 16, 18]
    assert f["net"].raw == 6
    assert f["breadth.changed_share"].display == "81.82%"
    for key, num, den, pct in [
        ("new_share", 12, 16, "75.00%"),
        ("held_share", 4, 16, "25.00%"),
        ("retention", 4, 10, "40.00%"),
        ("exit_share", 6, 10, "60.00%"),
        ("held_ceiling", 10, 16, "62.50%"),
    ]:
        item = f["breadth." + key]
        assert (item.numerator, item.denominator, item.display) == (num, den, pct)
        assert item.dates == f["net"].dates
    assert "上限" in f["breadth.held_ceiling"].formula
    assert "不足三个观测日" in str(summary["breadth_insights"])


def test_constant_net_and_empty_lists(tmp_path):
    data = batch(tmp_path)
    for a, b in product(["UU", "UF", "FU", "FF"], repeat=2):
        s = study(data, a, b)
        f = s["facts"]
        before, after = a.count("U"), b.count("U")
        matching = sum(x == y == "U" for x, y in zip(a, b))
        assert f["net"].raw == after - before
        assert f["breadth.changed"].raw == before + after - 2 * matching
        for key, num, den in [
            ("new_share", after - matching, after),
            ("held_share", matching, after),
            ("retention", matching, before),
            ("exit_share", before - matching, before),
            ("held_ceiling", min(before, after), after),
        ]:
            item = f["breadth." + key]
            if den:
                assert item.raw == Decimal(num * 100) / den
            else:
                assert item.raw is None and item.reason and item.display == "—"
                assert all(item.metric not in card["keys"] for card in s["breadth_insights"])
        if not before or not after:
            assert "没有收涨" in str(s["breadth_insights"])
    assert study(data, "U.", ".U")["breadth_insights"] == []
    assert study(data, "U")["breadth_insights"] == []


def test_three_day_rate_gap_missing_and_cutoff(tmp_path):
    data = batch(tmp_path)
    s = study(data, "FFFUUU.F", "UUUUUUUU", "UUFUFFU.")
    f = s["facts"]
    assert f["cohort.unclassified"].raw == f["cohort.new.missing"].raw == 1
    assert f["cohort.gap"].display == "+33.33个百分点"
    assert f["breadth.retention"].denominator == 7
    assert f["breadth.retention"].numerator == 4
    assert f["cohort.new.rate"].denominator == f["cohort.held.rate"].denominator == 3
    text = str(s["breadth_insights"])
    assert "66.67%" in text and "33.33%" in text and "+33.33个百分点" in text
    assert "未分组" in text and "缺记录" in text
    data["days"][max(data["days"])] = rows("FFFF")
    assert market.analyze(data, s["day"])["breadth_insights"] == s["breadth_insights"]


def test_studio_inserts_evidence_and_rejects_stale_batch(tmp_path):
    client, call, seed = start(tmp_path)
    key = "breadth.retention"
    assert key in seed["relevant"]
    assert any(key in card["keys"] for card in seed["evidence"])
    assert "上涨名单" in client.get("/").text
    doc = seed["doc"]
    doc["blocks"] = [dict(kind="paragraph", text="上期收涨名单的续涨率为{{breadth.retention}}。")]
    args = saved(call, seed)
    review = call("preview", **args).json()
    assert not review["pending"] and "100.00%" in review["reader"]
    used = review["used"]
    assert {"held", "lost", "breadth.before", key} <= used.keys()
    assert used[key]["evidence"] == [used[k]["fact_id"] for k in ("held", "breadth.before")]
    assert "分子 1" in review["audit"] and "分母 1" in review["audit"]
    assert used[key]["fact_id"] not in review["reader"]
    ok = dict(**args, review=review["review"], checks=[True] * 3)
    assert call("export", **ok).status_code == 200
    d = market.load(tmp_path)
    del d["digest"]
    d["fetched"] = "different"
    newer = market.publish(tmp_path, d)
    assert call("preview", **args).status_code == 409
    assert call("export", **ok).status_code == 409
    fresh = call("open", digest=newer["digest"]).json()
    assert fresh["refs"][key]["fact_id"] != used[key]["fact_id"]


def test_mixed_source_fact_rejected(tmp_path):
    from quantpact.research_context import context

    d = batch(tmp_path)
    s, item = context(tmp_path, dict(day=max(d["days"]), digest=d["digest"], topic="breadth", issue15=True))
    s["facts"]["held"] = replace(s["facts"]["held"], digest="foreign")
    with pytest.raises(ValueError):
        basis(s, item, {})


def test_same_other_count_distinct_rates_and_no_lookahead(tmp_path):
    data = batch(tmp_path)
    s = study(data, "FFFUU", "UUUUU", "UUFUF")
    assert s["facts"]["cohort.gap"].raw == Decimal(100) / 6
    assert "未续涨的都是1只" in s["breadth_insights"][-1]["text"]
    assert "缺记录" not in s["breadth_insights"][-1]["text"]
    next_s = study(data, "FFFUU", "UUUUU", "UUFUF", "FFFFF")
    assert s["facts"]["cohort.gap"].raw == next_s["facts"]["previous.gap"].raw


def test_zero_denominator_not_citable_even_with_manually_inserted_key(tmp_path):
    from quantpact.research_context import context
    from quantpact.studio_document import render

    d = batch(tmp_path)
    del d["digest"]
    day = max(d["days"])
    for values in d["days"][day].values():
        values[0] = values[1]
    d = market.publish(tmp_path, d)
    s, item = context(tmp_path, dict(day=day, digest=d["digest"], topic="breadth", issue15=True))
    seed = basis(s, item, {})
    assert "breadth.new_share" not in seed["refs"]
    assert seed["refs"]["breadth.retention"]["display"] == "0.00%"
    doc = dict(seed["doc"], blocks=[dict(kind="paragraph", text="{{breadth.new_share}}")])
    assert render(doc, seed, day)["pending"]


def test_manual_total_is_flagged_and_legacy_refs_are_unchanged(tmp_path):
    from quantpact import research
    from quantpact.research_context import context
    from quantpact.studio_document import render

    d = batch(tmp_path)
    s, item = context(tmp_path, dict(day=max(d["days"]), digest=d["digest"], topic="breadth", issue15=True))
    seed = basis(s, item, {})
    doc = dict(seed["doc"], blocks=[dict(kind="paragraph", text="收涨状态改变合计999只。")])
    assert render(doc, seed, s["day"])["pending"]
    doc["blocks"][0]["text"] = "状态改变合计{{breadth.changed}}，占{{breadth.changed_share}}。"
    result = render(doc, seed, s["day"])
    assert not result["pending"]
    assert "状态改变合计0只，占0.00%" in result["reader"]
    assert {"new", "lost", "common2", "breadth.changed"} <= result["used"].keys()
    _, _, stories, _ = research._home_stories(tmp_path, d, s)
    story = next(i for i in stories if i["key"] == "breadth")
    assert "breadth.changed" in story["study_keys"]
    assert "breadth.changed" not in dict(story["refs"])
