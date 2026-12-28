"""Rebuild every historical address and independently bind a new layout to the same input.

The control text used for new drafts is constant. This tests selection, references
and review transport, not the quality of hypothetical new prose or verdicts.
"""
from collections import Counter
import json
from pathlib import Path
import re
import runpy
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_article as article, daily_composition as writing, daily_sentence as ds
from quantpact.daily_chart_facts import rows
from quantpact.daily_checked_review import attach
from quantpact.daily_content_plan import plan
from quantpact.daily_flow import active
from quantpact.daily_panels import is_planned

ROOT = Path(__file__).resolve().parents[3]

checked = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("checked.py"))))
require = checked.require


def materials():
    yield from checked.materials()
    yield from checked.recent.materials(checked=True)


def audit():
    archive = list(materials())
    stats = checked.history.history.analysis(archive)
    totals, flags, issues = Counter(), Counter(), Counter()
    # Use already published synthetic writer slots only. Never replay an old
    # authorization on a new sentence, even if the text is unchanged.
    sample = next(v for v, _, _ in archive if v["batch"] == "verdict01" and v["case"] == "V1")
    control = checked.recent._prose(sample["fields"])
    for v, old, evidence in archive:
        require(old["fields"] == v["fields"])
        require(list(rows(old)) == old["blocks"])
        totals["historical_panels"] += len(old["blocks"])
        old_sheet = {"calculations": {}} | old
        wire, index = ds._encode(old_sheet)
        require(ds.unpack(wire) == old_sheet and "editable" not in wire)
        if "missing" in v or v.get("invalid_fields") or v.get("unlocated"):
            totals["unusable"] += 1
        else:
            totals["reviewed"] += 1
            addresses = {(k, n) for k, n, _, _ in index.values()}
            for location in v["objections"] + v["pairs"]:
                require((location["block_id"], location["sentence"]) in addresses)
                totals["addresses"] += 1
            issues.update(o["code"] for o in v["objections"])
        for k, pattern in (("relative_pair", "最近这对"), ("ambiguous_state", "由从未站上"),
                           ("aggregate", "其余成员自身"), ("no_next", "没有后续观测")):
            if any(pattern in text for text in old["fields"].values()):
                flags[k] += 1
        if re.search("为何|为什么|何以|原因", old["fields"]["title"]):
            flags["causal_question"] += 1
        outline = writing.editorial_outline(evidence)
        selected = plan(evidence)
        require(selected.answer and selected.focus and len(set(selected.work)) == 5)
        draft = writing.compose(evidence, outline, control, planned=True)
        require(is_planned(draft) and writing.editorial_outline(evidence, source=draft) == outline)
        require(writing.compose(evidence, outline, control, source=draft) == draft)
        body = article._review_content(draft, evidence)
        attach(body, evidence)
        body.update(series_count={k: len(g) for k, g in body["plots"].items()},
                    editable=writing.editable(evidence, control, source=draft), slot_room=writing.slot_room(control))
        require(len(body["rendered"]) == len(body["calculations"]) == 3)
        require(all(body["fields"][b.block_id] == article.resolve_text(b.text, evidence) for b in draft.blocks))
        for b in draft.blocks:
            start = int(b.block_id == "observation")
            fixed = body["fields"][b.block_id].splitlines()[start:start+2]
            require(all(not re.search("最近这对|由从未站上|其余成员自身", s) for s in fixed))
        wire, _ = ds._encode(body)
        require(ds.unpack(json.loads(json.dumps(wire))) == body)
        require(ds.markers(body, "facts") != ds.markers(body, "editor"))
        totals["planned_panels"] += len(draft.chart_specs)
        totals["flow"] += int(active(draft.chart_specs[1]))
        totals["rebuilt"] += 1
    return dict(counts=stats["counts"], checks=totals, historical_phrases=flags, located_issues=issues)


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2, sort_keys=True))
