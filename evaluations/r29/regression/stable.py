"""Audit the original 151 reviews and exercise each matched input without inventing new verdicts."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_article as article, daily_composition as writing, daily_sentence as ds
from quantpact import daily_review_map, daily_renew, daily_variants
from quantpact.daily_chart_facts import rows
from quantpact.daily_checked_review import attach

HERE = Path(__file__).resolve().parent

planning = SimpleNamespace(**runpy.run_path(str(HERE / "planning.py")))
latest = SimpleNamespace(**runpy.run_path(str(HERE / "planning_replay.py")))
require = planning.require


def materials():
    yield from planning.materials()
    yield from latest.materials()


def _original(version, body, proof, totals):
    # Old observations stay exactly as received. Do not insert new evidence or grant edits.
    require(body["fields"] == version["fields"] and list(rows(body)) == body["blocks"])
    review = {"calculations": {}} | body
    daily_review_map.attach(review, proof)
    wire, index = ds._encode(review)
    require("editable" not in wire and ds.unpack(json.loads(json.dumps(wire))) == review)
    listed = [n for group in review["review_map"]["groups"].values() for n in group]
    require(sorted(listed) == sorted(index))
    totals["historical_sentences"] += len(index)
    totals["historical_charts"] += len(body["blocks"])
    if "missing" in version or version.get("invalid_fields") or version.get("unlocated"):
        totals["unusable"] += 1
        return
    ids = {(k, n): number for number, (k, n, _, _) in index.items()}
    for issue in version["objections"] + version["pairs"]:
        require((issue["block_id"], issue["sentence"]) in ids)
        totals["locations"] += 1
    for pair in version["pairs"]:
        issue = version["objections"][pair["objection"]-1]
        require(issue["code"] == "repeat")
        totals["paired"] += 1
        if pair["block_id"] == issue["block_id"]:
            totals["same_field"] += 1
    totals["reviewed"] += 1


def _control(evidence, prose, totals):
    # Fixed free-writing slots isolate layout changes. For plan01 use the actual author slots.
    outline = writing.editorial_outline(evidence)
    doc = writing.compose(evidence, outline, prose, stable=True)
    require(daily_variants.choices(doc) == dict.fromkeys(daily_variants.ROLES, 0))
    body = article._review_content(doc, evidence)
    body.update(series_count={k: len(g) for k, g in body["plots"].items()},
                editable=writing.editable(evidence, prose, source=doc), slot_room=writing.slot_room(prose))
    attach(body, evidence)
    wire, index = ds._encode(body)
    require(ds.unpack(wire) == body and len(body["rendered"]) == 3)
    second = ds.unpack(json.loads(json.dumps(wire)))
    del second["review_map"]
    attach(second, evidence)
    require(second == body)
    for desk in ("facts", "editor"):
        require(ds.markers(body, desk) == ds.markers(second, desk))
        totals["desks"] += 1
    require(ds.markers(body, "facts") != ds.markers(body, "editor"))
    locations = {index[n][:2] for n in body["review_map"]["groups"]["推导"]}
    require(locations and all(not index[n][2] for n in body["review_map"]["groups"]["推导"]))
    totals["research_sentences"] += len(locations)
    locations.update((f"chart.{s.id}.{key}", n) for s in doc.chart_specs
                     for key, n in (("title", 1), ("caption", 1), ("caption", 2)))
    amended = daily_renew.renew(evidence, doc, locations)
    before = daily_renew._sentences(evidence, doc)
    after = daily_renew._sentences(evidence, amended)
    require(before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == locations)
    require(writing.compose(evidence, outline, prose, source=amended) == amended)
    final = article._review_content(amended, evidence)
    attach(final, evidence)
    require(len(final["rendered"]) == 3 and final["review_map"]["groups"] == body["review_map"]["groups"])
    totals["renewed"] += len(locations)
    totals["rebuilt"] += 1


def audit():
    archive = list(materials())
    summary = latest.previous.history.history.analysis(archive)
    totals = Counter()
    control = latest.previous._prose(next(v["fields"] for v, _, _ in archive
                                          if v["batch"] == "verdict01" and v["case"] == "V1"))
    for version, body, proof in archive:
        _original(version, body, proof, totals)
        prose = latest.previous._prose(version["fields"]) if version["batch"] == "plan01" else control
        _control(proof, prose, totals)
        if (version["batch"], version["case"], version["revision"]) == ("plan01", "M3", 3):
            # Actual fixed targets and original lead length, without manufacturing the writer's edit.
            original = writing.compose(proof, writing.editorial_outline(proof), prose, stable=True)
            targets = {(o["block_id"], o["sentence"]) for o in version["objections"]
                       if o["block_id"] != "comparison"}
            require(targets == {("observation", 3), ("chart.observation.caption", 1)})
            revised = daily_renew.renew(proof, original, targets)
            text = daily_renew._sentences(proof, revised)
            require("严格过半" in text["observation", 3] and "至少要有5只" in text["observation", 4])
            require(text["comparison", 7] == daily_renew._sentences(proof, original)["comparison", 7])
    return summary | dict(checks=totals)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
