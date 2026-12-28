"""Reconstruct the exact production denominator, separately from the eight replicates."""
from collections import Counter
import json
from pathlib import Path
import runpy

from evaluations.r29 import consistency
from quantpact import daily_sentence as ds

ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"


def test_same_input_experiment_has_two_reversals_and_no_exact_repeats():
    trial = json.loads((ROOT / "consistency-planning-results.json").read_text())
    batch = json.loads((ROOT / "planning-results.json").read_text())
    for field in ("head", "manifest", "engine"):
        assert trial[field] == batch[field]
    assert trial["head"] == "29cafa03b0c9516aca5525e635f7b7c0b4c4a15b"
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
    assert len(readings) == len(trial["rows"]) == 8
    assert sum(c["decision"] for c in comparisons) == 2
    assert not any(c["exact"] for c in comparisons)
    for key in consistency.CASES:
        body, _ = work[key, "facts"]
        first, second = (ds.combine(body, *(readings[key, i, d] for d in consistency.DESKS)) for i in (1, 2))
        assert first["objections"] and first["objections"] != second["objections"]
        assert bool(second["objections"]) == (key == "S1")


def test_plan01_stops_at_third_failure_without_replacing_the_interrupted_case():
    batch = json.loads((ROOT / "planning-results.json").read_text())
    cases = batch["cases"]
    assert [c["id"] for c in cases] == ["AUTO", "V2", "S1", "M3"]
    assert all(c["status"] == "failed" and c["state"] == "private_only" and c["four_distinct_png"]
               for c in cases)
    assert batch["size"] == 20 and batch["missing"] == 17 and batch["successes"] == 0
    assert not batch["critical"] and not batch["automatic"] and not batch["passed"] and batch["p90"] is None
    assert [len(c["calls"]) for c in cases] == [6, 10, 3, 8]
    calls = [call for c in cases for call in c["calls"]]
    assert len(calls) == batch["attempted"] == 27
    assert [i for i, call in enumerate(calls, 1) if "usage" not in call] == [19]
    assert calls[18]["failure"] == "network" and calls[18]["desk"] == "editor"
    assert calls[18]["http_status"] == 402
    assert len(calls)-1 == batch["responses"] == 26
    assert sum((Counter(c.get("usage", {})) for c in calls), Counter()) == batch["usage"]
    assert Counter(c.get("desk", c["stage"]) for c in calls) == dict(copy=4, repair=1, facts=10, editor=10, ruling=2)
    assert [call.get("desk", call["stage"]) for call in cases[-1]["calls"]] == [
        "copy", "facts", "editor", "ruling", "facts", "editor", "facts", "editor"]
    assert calls[-1]["edit_failure"] == "protected"


def test_plan01_preserves_every_revision_and_both_missing_decisions():
    batch = json.loads((ROOT / "planning-results.json").read_text())
    replay = runpy.run_path(str(ROOT / "regression/planning_replay.py"))
    rows = list(replay["materials"]())
    expected = {(c["id"], r["rev"]): r for c in batch["cases"] for r in c["reviews"]}
    assert len(expected) == 8 and len(rows) == 10
    missing = {}
    for v, body, proof in rows:
        assert v["fields"] == body["fields"] and v["recipe"] == proof.topic.recipe
        key = v["case"], v["revision"]
        if "missing" in v:
            assert key not in expected
            missing[key] = (v["error"], len(v["facts"]))
        else:
            recorded = expected.pop(key)
            assert v["objections"] == recorded["objections"] and v["pairs"] == recorded["pairs"]
    assert not expected and missing == {("V2", 4): ("extras", 0), ("S1", 1): ("network", 1)}
    stats = replay["previous"].history.history.analysis(rows)
    assert stats["counts"]["objections"] == 16 and stats["counts"]["pairs"] == 3
    assert stats["transitions"]["unchanged"] == 248 and stats["transitions"]["newly_flagged"] == 10
    m3 = [v for v, _, _ in rows if v["case"] == "M3"]
    assert [len(v["objections"]) for v in m3] == [2, 1, 3]
    versions = [replay["corpus"].sentences(v["fields"]) for v in m3]
    for item in m3[-1]["objections"]:
        field, index = item["block_id"], item["sentence"]-1
        assert len({version[field][index] for version in versions}) == 1
