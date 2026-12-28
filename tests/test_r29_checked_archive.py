"""Reconstruct the exact production denominator, separately from the eight replicates."""
from collections import Counter
import json
from pathlib import Path
import runpy

from evaluations.r29 import consistency
from quantpact import daily_sentence as ds

ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"


def test_checked_readings_keep_role_variation_and_merged_agreement_separate():
    trial = json.loads((ROOT / "consistency-checked-results.json").read_text())
    batch = json.loads((ROOT / "checked-results.json").read_text())
    for field in ("head", "manifest", "engine"):
        assert trial[field] == batch[field]
    assert trial["head"] == "28dd1cac1840b0ee829d6a088479e2bafc5ff870"
    work = consistency.inputs(checked=True)
    readings = {}
    for row in trial["rows"]:
        key, desk = row["case"], row["desk"]
        body, text = work[key, desk]
        assert consistency.sha256(text.encode()).hexdigest() == row["prompt_hash"]
        raw = dict(reviewed=ds.markers(body, desk), objections=row["issues"])
        readings[key,row["round"],desk] = ds.decode(body, desk, raw)
        assert all(set(n) == {"issue","digest"} for n in row.get("audit", {}).get("notes", []))
    comparisons = consistency.summarize(trial["rows"])
    assert comparisons == trial["comparisons"] and all(c["comparable"] for c in comparisons)
    assert sum(c["decision"] for c in comparisons) == sum(c["exact"] for c in comparisons) == 2
    for key in consistency.CASES:
        body, _ = work[key,"facts"]
        first, second = (ds.combine(body, *(readings[key,i,d] for d in consistency.DESKS)) for i in (1,2))
        assert first["objections"] and first["objections"] == second["objections"]


def test_all_checked_revisions_and_charged_requests():
    trial = json.loads((ROOT / "consistency-checked-results.json").read_text())
    batch = json.loads((ROOT / "checked-results.json").read_text())
    cases = batch["cases"]
    assert [c["id"] for c in cases] == ["AUTO","V2","S1","M3","V1","V3"]
    assert [c["id"] for c in cases if c["status"] == "pass"] == ["M3","V1"]
    assert batch["successes"] == 2 and batch["missing"] == 15 and batch["p90"] is None
    assert not batch["critical"] and not batch["automatic"] and not batch["passed"]
    assert all(c["four_distinct_png"] for c in cases)
    calls = [x for c in cases for x in c["calls"]]
    assert batch["attempted"] == batch["responses"] == len(calls) == 29
    assert Counter(x.get("desk", x["stage"]) for x in calls) == dict(copy=6,repair=1,facts=10,editor=10,ruling=2)
    for source, rows in ((trial, trial["rows"]), (batch, calls)):
        assert sum((Counter(r["usage"]) for r in rows), Counter()) == source["usage"]
    assert batch["usage"]["total"] + trial["usage"]["total"] == 899369
    replay = runpy.run_path(str(ROOT/"regression/ruling_replay.py"))
    versions = list(replay["materials"](checked=True))
    expected = {(c["id"], r["rev"]): r for c in cases for r in c["reviews"]}
    for v, body, proof in versions:
        recorded = expected.pop((v["case"],v["revision"]))
        assert v["fields"] == body["fields"] and proof.topic.recipe == v["recipe"]
        assert v["objections"] == recorded["objections"] and v["pairs"] == recorded["pairs"]
    assert not expected and len(versions) == 10
    result = replay["history"].history.analysis(versions)
    assert result["counts"]["objections"] == 25
    assert result["transitions"]["unchanged"] == 205
    assert result["transitions"]["newly_flagged"] == 7


def test_ambiguous_latest_pair_changes_the_answer_even_in_the_accepted_control():
    """Pin the manual finding separately. Never promote the archive to a new verdict."""
    from fractions import Fraction
    from itertools import pairwise

    replay = runpy.run_path(str(ROOT / "regression/ruling_replay.py"))
    examples = {}
    for version, body, evidence in replay["materials"](checked=True):
        case = version["case"]
        if case not in ("V1", "V3"):
            continue
        assert "最近这对的变动幅度小于这个最大值" in body["fields"]["context"]
        facts = {f.id:f for f in evidence.facts}
        lines = {s.id:s.fact_ids for s in evidence.series}
        cash = [Fraction(facts[k].value) for k in lines["daily_cash"]]
        rates = [Fraction(int(facts[k].numerator), int(facts[k].denominator)) for k in lines["daily_breadth"]]
        moves = [100*abs(b-a) for a,b in pairwise(rates)]
        excluded = [move for move,(a,b) in zip(moves,pairwise(cash),strict=True) if b <= a]
        assert cash[-1] > cash[-2] and moves[-1] < max(excluded) == excluded[-1]
        examples[case] = moves[-1], excluded[-1], bool(version["objections"])
    assert examples == {"V1": (40,80,False), "V3": (0,50,True)}
