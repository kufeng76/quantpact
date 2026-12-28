"""Offline position audit of 122 historical versions. No new verdicts.

Count what a complete sentence patch could address by position alone, before
validation of replacements, any regeneration of fixed text or a fresh review.
Historical authorizations are reconstructed from each edition's own layout.
"""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

history = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("reliability.py"))))
corpus, require = history.corpus, history.require


def materials():
    yield from history.materials()
    yield from history._recent("reliable01")


def writable(body):
    """Count original paragraph boundaries independently of the current encoder."""
    column = "calculations" in body
    for block, text in body["fields"].items():
        if block in corpus.ROLES:
            first = int(block == "observation")
            protected = range(first, first + 1 + int(column))
        elif block in ("title", "summary", "alternative.0", "alternative.1") or (column and block == "cover.title"):
            protected = ()
        else:
            continue
        n = 0
        for i, line in enumerate(text.splitlines()):
            for _ in corpus.sentences({block: line})[block]:
                n += 1
                if i not in protected:
                    yield block, n


def routes(v, body):
    """An unpaired repetition on protected text cannot authorize an edit."""
    grant = set(writable(body))
    pairs = {p["objection"]: (p["block_id"], p["sentence"]) for p in v["pairs"]}
    for i, o in enumerate(v["objections"], 1):
        location = o["block_id"], o["sentence"]
        if location in grant:
            yield "direct", location
        elif o["code"] == "repeat" and pairs.get(i) in grant:
            yield "partner", pairs[i]
        else:
            yield "fixed", location


def analysis(rows):
    rows = list(rows)
    report = history.analysis(rows)
    issues, editions, plans, latest = Counter(), Counter(), Counter(), {}
    for v, body, _ in rows:
        if "missing" in v or v.get("unlocated") or v.get("invalid_fields"):
            continue
        mapped = list(routes(v, body))
        counts = Counter(route for route, _ in mapped)
        issues.update(counts)
        groups = len({location for _, location in mapped})
        plans["groups"] += groups
        if counts["fixed"]:
            editions["mixed" if counts["direct"] + counts["partner"] else "fixed_only"] += 1
            plans["editable_issues_blocked_by_fixed"] += len(mapped) - counts["fixed"]
        else:
            editions["needs_partner" if counts["partner"] else "direct_only"] += 1
            plans["addressable_issues"] += len(mapped)
        if "edits" in v or "changes" in v:
            require(not counts["fixed"])
            plans["versions_with_archived_edits"] += 1
        if v["batch"] == "reliable01":
            latest[v["case"], v["revision"]] = dict(counts, groups=groups)
    return dict(counts=report["counts"], issues=issues, editions=editions, plans=plans,
                reliable01={f"{case}/{revision}": value for (case, revision), value in latest.items()})


if __name__ == "__main__":
    print(json.dumps(analysis(materials()), indent=2, sort_keys=True))
