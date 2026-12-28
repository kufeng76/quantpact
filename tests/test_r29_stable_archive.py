"""Keep the diagnostic inputs separate from the one frozen production batch."""
from collections import Counter
import json
from pathlib import Path
import runpy

import pytest

from evaluations.r29 import consistency
from quantpact import daily_sentence as ds, daily_ruling, daily_renew
from quantpact import daily_composition as writing, daily_checked_review, daily_article

ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"
REPLAY = runpy.run_path(str(ROOT / "regression/stable_replay.py"))
BATCH = json.loads((ROOT / "stable-results.json").read_text())


def test_eight_readings_with_identical_inputs_and_one_changed_issue_list():
    trial = json.loads((ROOT / "consistency-stable-results.json").read_text())
    for field in ("head", "manifest", "engine"):
        assert trial[field] == BATCH[field]
    assert trial["head"] == REPLAY["HEAD"]
    assert trial["engine"] == dict(model="deepseek-account:deepseek-flash", version="0.3.0-rc.5")
    work = consistency.inputs(stable=True)
    readings = {}
    for row in trial["rows"]:
        key, desk = row["case"], row["desk"]
        body, text = work[key, desk]
        assert "review_map" in body
        assert consistency.sha256(text.encode()).hexdigest() == row["prompt_hash"]
        raw = dict(reviewed=ds.markers(body, desk), objections=row["issues"])
        readings[key, row["round"], desk] = ds.decode(body, desk, raw)
        assert all(set(n) == {"issue", "digest"} for n in row.get("audit", {}).get("notes", []))
    assert len(readings) == len(trial["rows"]) == 8
    assert sum((Counter(r["usage"]) for r in trial["rows"]), Counter()) == trial["usage"]
    comparisons = consistency.summarize(trial["rows"])
    assert comparisons == trial["comparisons"] and len(comparisons) == 4
    assert all(c["comparable"] and c["decision"] for c in comparisons)
    assert [(c["case"], c["desk"]) for c in comparisons if not c["exact"]] == [("S1", "editor")]
    for key in consistency.CASES:
        body, _ = work[key, "facts"]
        for i in (1, 2):
            combined = ds.combine(body, *(readings[key, i, d] for d in consistency.DESKS))
            assert combined["objections"]


def test_fixed_denominator_and_time_gate():
    cases = BATCH["cases"]
    assert [c["id"] for c in cases] == list(REPLAY["REVISIONS"])
    assert [c["id"] for c in cases if c["status"] == "pass"] == REPLAY["PASSED"]
    assert [c["id"] for c in cases[1:] if c["status"] == "pass" and c["seconds"] <= 900] == ["V2", "V1"]
    failed = [c for c in cases if c["status"] != "pass"]
    assert [c["id"] for c in failed] == ["M3", "V3", "V4"] and cases[-1] == failed[-1]
    assert [c["calls"][-1]["edit_failure"] for c in failed] == ["invalid_redraft", "protected", "protected"]
    assert all(c["state"] == "private_only" for c in failed)
    assert BATCH["size"] == 20 and BATCH["successes"] == 3 and BATCH["missing"] == 14
    assert not BATCH["critical"] and BATCH["automatic"] and not BATCH["passed"] and BATCH["p90"] is None
    assert all(c["four_distinct_png"] and not c["failures"] for c in cases)
    calls = [q for c in cases for q in c["calls"]]
    assert [len(c["calls"]) for c in cases] == [8, 8, 13, 4, 6, 3, 3]
    assert len(calls) == BATCH["attempted"] == BATCH["responses"] == 45
    assert sum((Counter(c["usage"]) for c in calls), Counter()) == BATCH["usage"]
    assert Counter(c.get("desk", c["stage"]) for c in calls) == dict(copy=7, repair=4, facts=14, editor=14, ruling=6)
    assert all(c["effort"] == ("low" if "desk" in c else "default") for c in calls)


def test_replay_all_14_production_versions_and_locate_the_three_blocks():
    expected = {(c["id"], r["rev"]): r for c in BATCH["cases"] for r in c["reviews"]}
    rows = list(REPLAY["materials"]())
    stats = REPLAY["base"].previous.history.history.analysis(rows)
    assert stats["counts"] == dict(versions=14, valid=14, objections=29, pairs=3,
                                   batches=1, manuscripts=7, duplicate_review_inputs=0)
    assert stats["transitions"]["unchanged"] == 361 and stats["transitions"]["newly_flagged"] == 5
    for v, body, evidence in rows:
        key = v["case"]
        reading = expected.pop((key, v["revision"]))
        assert (reading["objections"], reading["pairs"]) == (v["objections"], v["pairs"])
        if key in REPLAY["PASSED"]:
            continue
        prose = REPLAY["base"].previous._prose(v["fields"])
        doc = writing.compose(evidence, writing.editorial_outline(evidence), prose, stable=True)
        body.update(editable=writing.editable(evidence, prose, source=doc), slot_room=writing.slot_room(prose))
        daily_checked_review.attach(body, evidence)
        _, index = ds._encode(body)
        ids = {value[:2]: n for n, value in index.items()}
        issues = [dict(id=ids[o["block_id"], o["sentence"]], code=o["code"]) for o in v["objections"]]
        for pair in v["pairs"]:
            issues[pair["objection"]-1]["other"] = ids[pair["block_id"], pair["sentence"]]
        plan = daily_ruling.partition(body, issues)
        if key == "M3":
            assert not plan["fixed"] and len(plan["targets"]) == 4
        else:
            places = daily_ruling.places(body, plan)
            assert places == [("context", 3)] and plan["fixed"][0] in body["review_map"]["groups"]["读数"]
            assert daily_renew._sentences(evidence, doc)[places[0]] == "反例按后期记日，成交额不变或更小的18对不在检索范围内。"
            # Frozen receipts record the original failure above. Replay the offline repair
            # separately, with the same author targets still open and no new verdict.
            revised = daily_renew.renew(evidence, doc, places)
            before = daily_renew._sentences(evidence, doc)
            after = daily_renew._sentences(evidence, revised)
            assert after == before | {places[0]: "只检索后期成交额高于前期的相邻配对，成交额不变或更小的18对未入选。"}
            assert not daily_article.validate_copy(revised, evidence)
            assert writing.compose(evidence, writing.editorial_outline(evidence), prose, source=revised) == revised
            with pytest.raises(ValueError):
                daily_renew.renew(evidence, revised, places)
    assert not expected


def test_prior_identical_reading_was_flagged_before_stable01():
    old = runpy.run_path(str(ROOT / "regression/stable.py"))
    history = list(old["materials"]()) + list(REPLAY["materials"]())
    stats = REPLAY["base"].previous.history.history.analysis(history)
    assert stats["counts"] == dict(batches=24, manuscripts=109, versions=165, valid=138, objections=587,
                                   pairs=213, missing=25, invalid_location=2, partial_facts_only=3,
                                   duplicate_review_inputs=0)
    flagged, occurrences = [], Counter()
    control = REPLAY["base"].previous._prose(next(v["fields"] for v, _, _ in history
                                                 if v["batch"] == "verdict01" and v["case"] == "V1"))
    checked, identical = 0, 0
    for v, _, evidence in history:
        if v["recipe"] == "volume_breadth":
            # Only rebuild the reading from each matched evidence set. Never rewrite a receipt.
            doc = writing.compose(evidence, writing.editorial_outline(evidence), control, stable=True)
            position = ("context", 3)
            original = daily_renew._sentences(evidence, doc)
            revised = daily_renew.renew(evidence, doc, [position])
            after = daily_renew._sentences(evidence, revised)
            assert original.keys() == after.keys() and {k for k in original if original[k] != after[k]} == {position}
            assert "反例按后期记日" in original[position] and "反例" not in after[position]
            assert not daily_article.validate_copy(revised, evidence)
            checked += 1
        text = REPLAY["base"].corpus.sentences(v["fields"])["context"]
        for n, sentence in enumerate(text, 1):
            if sentence != "反例按后期记日，成交额不变或更小的18对不在检索范围内。":
                continue
            assert v["recipe"] == "volume_breadth" and original[position] == sentence
            identical += 1
            valid = not ("missing" in v or v.get("unlocated") or v.get("invalid_fields"))
            occurrences[v["batch"] == "stable01", valid] += 1
            if valid and any((o["block_id"], o["sentence"]) == ("context", n) for o in v["objections"]):
                flagged.append((v["batch"], v["case"], v["revision"]))
    assert (checked, identical) == (44, 30)
    assert occurrences == {(False, True): 19, (False, False): 6, (True, True): 5}
    assert flagged == [("dual01", "V2", 3), ("stable01", "V3", 1), ("stable01", "V4", 1)]
