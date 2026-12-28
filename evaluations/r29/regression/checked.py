"""Frozen denominator of 131 original reviews. Reconstructed evidence cannot change past verdicts."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_sentence as ds
from quantpact.daily_chart_facts import rows
from quantpact.daily_counterfacts import examples
from quantpact.daily_dispute import witnesses
from quantpact.daily_proof import verify

recent = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("ruling_replay.py"))))
history = recent.history
require = recent.require


def materials():
    yield from history.materials()
    yield from recent.materials()


def audit():
    archive = list(materials())
    stats = history.history.analysis(archive)
    results = Counter()
    for v, body, proof in archive:
        require(v["fields"] == body["fields"])
        # Earlier articles have no joint observations in their original review.
        # Never insert new evidence into those old records or grant editing rights.
        rendered, marks = rows(body), witnesses(body)
        require(body["blocks"] == list(rendered) == list(marks))
        for role, view in rendered.items():
            require(view["period"] == marks[role]["period"] and view["note"] == marks[role]["note"])
            results["panels"] += 1
        extra = dict(rendered=rendered, witnesses=marks, experiments=examples(proof), verification=verify(proof))
        require(extra["experiments"] and extra["verification"])
        restored = {"calculations": {}} | body | extra
        wire, index = ds._encode(restored)
        require("editable" not in wire and ds.unpack(json.loads(json.dumps(wire))) == restored)
        for desk in ("facts", "editor"):
            markers = ds.markers(restored, desk)
            require(markers != ds.markers(body, desk))
            results["desks"] += 1
        if "missing" in v or v.get("invalid_fields") or v.get("unlocated"):
            results["unusable"] += 1
            continue
        locations = {(k, n) for k, n, slot, text in index.values() if not slot}
        for item in v["objections"] + v["pairs"]:
            require((item["block_id"], item["sentence"]) in locations)
            results["locations"] += 1
        results["reviewed"] += 1
    return dict(**stats, checks=results)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
