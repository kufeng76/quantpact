"""Pin repeated readings separately from accepted or refused production attempts."""
import json
from pathlib import Path

from evaluations.r29 import consistency as trial
from quantpact.daily_review_sheet import _authorized
from quantpact import daily_sentence as ds


ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"


def test_repeated_readings_are_replicates_not_extra_acceptance_attempts():
    result = json.loads((ROOT/"consistency-results.json").read_text())
    work = trial.inputs()
    for r in result["rows"]:
        body, text = work[r["case"],r["desk"]]
        assert trial.sha256(text.encode()).hexdigest() == r["prompt_hash"]
        payload = dict(reviewed=ds.markers(body,r["desk"]), objections=r["issues"])
        assert ds.decode(body,r["desk"],payload)["objections"] == r["issues"]
    groups = trial.summarize(result["rows"])
    assert groups == result["comparisons"]
    assert sum(x["decision"] for x in groups)==2 and not any(x["exact"] for x in groups)
    assert sum(x["common"] for x in groups)==3 and sum(x["union"] for x in groups)==13
    for c in trial.CASES:
        assert all(any(r["issues"] for r in result["rows"] if r["round"]==i and r["case"]==c)
                   for i in (1,2))


def test_reliable01_replays_every_target_and_distinguishes_noneditable_pairs():
    result = json.loads((ROOT/"reliable-results.json").read_text())
    assert result["head"] == json.loads((ROOT/"consistency-results.json").read_text())["head"]
    assert not result["automatic"] and not result["successes"] and result["missing"]==17
    rows = {r["id"]:r for r in result["cases"]}
    frozen = {}
    for v, body, _ in trial.reliability._recent("reliable01"):
        key = v["case"]
        r = rows[key]
        assert r["four_distinct_png"] and r["state"]=="private_only"
        assert [c.get("desk",c["stage"]) for c in r["calls"]] == ["copy","facts","editor"]
        assert r["calls"][-1]["edit_failure"]=="not_proposed"
        assert r["calls"][1]["issues"]==len(v["facts"])
        assert r["reviews"][0]["objections"]==v["objections"] and r["reviews"][0]["pairs"]==v["pairs"]
        allowed = {(k,n) for k,n,_ in _authorized(body["fields"],study=True)}
        pairs = {p["objection"]:(p["block_id"],p["sentence"]) for p in v["pairs"]}
        frozen[key] = [o["block_id"] for i,o in enumerate(v["objections"],1)
                       if (o["block_id"],o["sentence"]) not in allowed and pairs.get(i) not in allowed]
    assert frozen == {"AUTO":["context"],"S1":["chart.context.title"],
                      "V2":["observation","chart.context.title"],"M3":[]}
