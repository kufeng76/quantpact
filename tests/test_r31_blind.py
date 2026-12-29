"""Fictional ballots only. No author opinions or real reader data."""

from fractions import Fraction
import json

import pytest

from evaluations.r31 import ballot, oracle, scenarios


def test_frozen_assignments():
    spec = scenarios.plan()
    assert spec == ballot.read(scenarios.HERE / "plan.json")
    assert len(spec["cases"]) == 20
    assert sum(len(c["slots"]) for c in spec["cases"].values()) == 21
    cases = {k: oracle.expected(scenarios.sample(k)) for k in spec["cases"]}
    assert cases["M1"]["breadth.held_share"] == 20 and cases["M1"]["breadth.retention"] == 50
    assert cases["M2"]["net"] == 0 and cases["M2"]["breadth.changed"] == 4
    assert cases["M3"]["breadth.held_share"] is None
    assert cases["M4"]["delta"] == 25
    assert cases["B2"]["net.深市主板"] == 4 and "4 只" in ballot.ERRATA["B2"]
    assert cases["B3"]["share.深市主板"] > cases["B3"]["share.沪市主板"]
    assert cases["V2"]["tail.main.removed"] == 2 and cases["V2"]["tail.main.rest"] == -1
    assert cases["V3"]["amount.diff"] == 0 and "tail.main.share" not in cases["V3"]
    assert cases["V4"]["amount.diff"] == -1
    assert cases["H1"]["cohort.gap"] == Fraction(100, 3)
    assert cases["H1"]["cohort.unclassified"] == 1


def test_machine_flags_stale_and_wrong():
    f = dict(
        raw="20", display="20.00%", unit="%", dates=["2026-06-02"], formula="比例", fact_id="a", digest="x"
    )
    draft = dict(refs={"breadth.held_share": f}, batch="x", html="article", charts=0, warning="", pending=[])
    data = scenarios.sample("M1")
    assert not oracle.inspect(draft, data)["issues"]
    f.update(display="19.99%", digest="y")
    assert len(oracle.inspect(draft, data)["issues"]) == 2


def test_blind_packet_is_separate_and_keeps_failures(tmp_path):
    spec = scenarios.plan()
    for key, task in spec["cases"].items():
        for side in ballot.SIDES:
            (tmp_path / f"{key}-{side}.json").write_text(
                json.dumps(
                    dict(input=task["input"], source=spec[side], seconds=1, error="synthetic worker error")
                )
            )
    dest = tmp_path / "anonymous"
    ballot.package(tmp_path, dest)
    page = (dest / "review.html").read_text()
    key = ballot.read(dest / "sealed/key.json")
    assert all(x not in page for x in ("synthetic worker error", spec["base"], spec["candidate"], '"side"'))
    assert len(key["cases"]) == 20 and len(list((dest / "sealed/paired").glob("*.json"))) == 40
    assert not key["cases"]["B1"]["A"]["available"]
    assert key["page"] == ballot.sha(page.encode())


@pytest.fixture
def review():
    spec = scenarios.plan()
    secret = dict(protocol=scenarios.digest(spec), rubric="R31.1", run="test", cases={})
    form = dict(run="test", final=True, rubric="R31.1", rows={})
    for key, task in spec["cases"].items():
        articles = secret["cases"][key] = {}
        row = form["rows"][key] = dict(
            ids={}, mode="review", winner="B", why="模拟依据", timed="yes", target="合成定稿"
        )
        for label, side, duration in (("A", "base", "10"), ("B", "candidate", "7")):
            row["ids"][label] = key + label
            articles[label] = dict(side=side, available=True, id=key + label, issues=[], charts=2)
            p = label + "."
            row.update(
                {
                    p + "facts": "pass",
                    p + "answer": "yes",
                    p + "lead": "yes",
                    p + "note": "模拟复核",
                    p + "minutes": duration,
                }
            )
            for i, (_, limit, _) in enumerate(ballot.DIMENSIONS):
                row[p + f"m{i}"] = str(limit)
                row[p + f"r{i}"] = "模拟理由"
            for i in range(len(task["slots"])):
                row[p + f"chart{i}"] = str(i + 1)
    return secret, form


def test_all_cutoffs_and_pairing(review):
    secret, form = review
    for i, row in enumerate(form["rows"].values()):
        row["B.m0"] = "0"
        if i < 3:
            row.update({"B.m1": "14", "B.chart0": "0"})
        if i < 2:
            row["B.lead"] = "no"
        if i < 6:
            row["winner"] = "tie"
    report = ballot.tally(secret, form)
    assert all(report["gates"].values())
    assert report["ties"] == 6 and report["pairs"] == 20 and report["reduction"] == 0.30
    assert report["stats"]["candidate"]["direct"] == 18
    form["rows"]["K4"].update({"B.m1": "14", "B.chart0": "0", "B.lead": "no", "winner": "A"})
    for row in form["rows"].values():
        row["B.minutes"] = "7.01"
    assert ballot.tally(secret, form)["gates"] == dict(
        facts=True, quality=False, wins=False, lead=False, charts=False, time=False
    )


def test_partial_pairs_unknown_and_reversed_order(review):
    secret, form = review
    for row in form["rows"].values():
        row.update(timed="no", untimed="无编辑基准")
    assert ballot.tally(secret, form)["gates"]["time"] is None
    for label, side in zip("AB", reversed(ballot.SIDES), strict=True):
        secret["cases"]["M1"][label]["side"] = side
    form["rows"]["M1"]["timed"] = "yes"
    form["rows"]["H3"].update(mode="missing", winner="")
    report = ballot.tally(secret, form)
    assert report["missing"] == 1 and report["pairs"] == 1 and report["unpaired"] == 19
    assert report["stats"]["candidate"]["wins"] == 18 and report["stats"]["base"]["median_minutes"] == 7
    form["rows"]["M1"]["B.minutes"] = "0"
    assert ballot.tally(secret, form)["reduction"] is None


def test_full_points_do_not_override_facts_or_off_topic(review):
    secret, form = review
    form["rows"]["B1"]["B.facts"] = "fail"
    form["rows"]["B2"]["B.facts"] = "unknown"
    form["rows"]["H3"]["B.answer"] = "no"
    secret["cases"]["V3"]["B"]["issues"].append("错数")
    r = ballot.tally(secret, form)
    assert not r["gates"]["facts"] and r["stats"]["candidate"]["qualified"] == 16


@pytest.mark.parametrize(
    "field,value",
    [
        ("B.r0", " "),
        ("B.m1", "16"),
        ("A.m0", True),
        ("B.m0", "9.5"),
        ("A.minutes", "nan"),
        ("B.chart1", "1"),
        ("A.chart0", "3"),
        ("ids", {}),
        ("mode", "missing"),
    ],
)
def test_bad_ballot(review, field, value):
    secret, form = review
    form["rows"]["M1"][field] = value
    with pytest.raises(ValueError):
        ballot.tally(secret, form)


@pytest.mark.parametrize("change", ["incomplete", "wrong_run", "progress", "no_baseline"])
def test_no_early_unblinding(review, change):
    secret, form = review
    if change == "incomplete":
        form["rows"].pop("K4")
    elif change == "wrong_run":
        form["run"] = "elsewhere"
    elif change == "progress":
        form["final"] = False
    else:
        secret["cases"]["K4"]["A"]["available"] = False
    with pytest.raises(ValueError):
        ballot.tally(secret, form)
