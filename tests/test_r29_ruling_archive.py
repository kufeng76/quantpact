"""Keep the diagnostic replicates separate from the production denominator."""
from collections import Counter
import json
from pathlib import Path
import runpy

from evaluations.r29 import consistency
from quantpact import daily_sentence as ds

ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"


def test_ruling_readings_and_attempts_are_distinct():
    trial = json.loads((ROOT/"consistency-ruling-results.json").read_text())
    batch = json.loads((ROOT/"ruling-results.json").read_text())
    assert trial["engine"] == batch["engine"]
    assert trial["manifest"] == batch["manifest"]
    assert trial["head"] == batch["head"] == "990c9d74f64118ca1af14cf3e309233ffe3c342a"
    work = consistency.inputs(current=True)
    for row in trial["rows"]:
        body, text = work[row["case"], row["desk"]]
        assert consistency.sha256(text.encode()).hexdigest() == row["prompt_hash"]
        payload = dict(reviewed=ds.markers(body, row["desk"]), objections=row["issues"])
        assert ds.decode(body, row["desk"], payload)["objections"] == row["issues"]
    comparisons = consistency.summarize(trial["rows"])
    assert comparisons == trial["comparisons"] and all(c["comparable"] for c in comparisons)
    assert sum(c["decision"] for c in comparisons) == 3 and not any(c["exact"] for c in comparisons)
    assert sum(c["common"] for c in comparisons) == 2 and sum(c["union"] for c in comparisons) == 8
    assert [c["id"] for c in batch["cases"]] == ["AUTO","V2","S1","M3","V1"]
    assert [c["id"] for c in batch["cases"] if c["status"] == "pass"] == ["M3"]
    assert batch["successes"] == 1 and batch["missing"] == 16 and batch["p90"] is None
    assert not batch["automatic"] and not batch["passed"] and not batch["critical"]
    calls = [x for c in batch["cases"] for x in c["calls"]]
    assert batch["attempted"] == batch["responses"] == len(calls) == 26
    assert Counter(x.get("desk", x["stage"]) for x in calls) == dict(copy=5, facts=9, editor=9, ruling=3)
    for report, rows in ((batch, calls), (trial, trial["rows"])):
        assert sum((Counter(r["usage"]) for r in rows), Counter()) == report["usage"]
    assert batch["usage"]["total"] + trial["usage"]["total"] == 850306


def test_nine_ruling_versions_regenerated_from_synthetic_evidence():
    replay = runpy.run_path(str(ROOT/"regression/ruling_replay.py"))
    rows = list(replay["materials"]())
    report = json.loads((ROOT/"ruling-results.json").read_text())
    assert all(case["four_distinct_png"] for case in report["cases"])
    expected = {(case["id"], r["rev"]):r for case in report["cases"] for r in case["reviews"]}
    for v, body, proof in rows:
        r = expected.pop((v["case"], v["revision"]))
        assert v["objections"] == r["objections"] and v["pairs"] == r["pairs"]
        assert v["fields"] == body["fields"] and v["recipe"] == proof.topic.recipe
    assert not expected and len(rows) == 9
    analysis = replay["history"].history.analysis(rows)
    assert analysis["counts"]["objections"] == 21
    assert analysis["transitions"]["comparable"] == 4
    assert analysis["transitions"]["newly_flagged"] == 3
    assert analysis["transitions"]["unchanged"] == 196
