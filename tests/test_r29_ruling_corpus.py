"""Replay the frozen 122 editions. Structural editability never counts as a pass."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

from quantpact import daily_composition as writing, daily_ruling as ruling, daily_sentence as sentence
from quantpact.daily_dispute import witnesses
from quantpact.daily_proof import verify
from quantpact.daily_review_sheet import _authorized
from test_r29_recovery_corpus import _endpoints
from test_r29_reliability_corpus import _order, _raw


ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29/regression"
audit = SimpleNamespace(**runpy.run_path(str(ROOT / "ruling.py")))


@pytest.fixture(scope="module")
def rows():
    return list(audit.materials())


def test_complete_patch_limits_from_original_positions(rows):
    report = audit.analysis(rows)
    assert report["counts"] == dict(batches=20, manuscripts=87, versions=122, objections=496, pairs=202,
                                    partial_facts_only=2, invalid_location=2, missing=23, valid=97,
                                    duplicate_review_inputs=0)
    assert report["issues"] == dict(direct=393, partner=14, fixed=52)
    assert report["editions"] == dict(direct_only=59, needs_partner=9, fixed_only=5, mixed=24)
    assert report["plans"] == dict(groups=455, addressable_issues=311, editable_issues_blocked_by_fixed=96,
                                   versions_with_archived_edits=35)
    assert report["reliable01"] == {
        "AUTO/1": dict(direct=3, fixed=1, groups=3), "M3/1": dict(direct=5, groups=4),
        "S1/1": dict(fixed=1, groups=1), "V2/1": dict(direct=1, fixed=2, groups=3)}


def _grant(original):
    """Recreate grants only for compatible Column and Study layouts."""
    fields = original["fields"]
    first, middle, last = (fields[k].splitlines() for k in audit.corpus.ROLES)
    prose = writing.parse_prose(dict(
        title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
        alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=first[0],
        observation=first[3:], comparison=middle[2:], context=last[2:-2],
        caution=last[-2], follow_up=last[-1]))
    quotes = audit.corpus.sentences(fields)
    editable = {}
    for block, n, slot in _authorized(fields, study=original.get("study", False)):
        editable.setdefault(block, []).append(dict(sentence=n, quote=quotes[block][n-1], slot=slot))
    assert {(b, t["sentence"]) for b, seq in editable.items() for t in seq} == set(audit.writable(original))
    return original | dict(editable=editable, slot_room=writing.slot_room(prose))


def _desks(v, body, issues):
    # Fact archives save the address and code only. Recover repeat partners
    # from the combined archive, never guess one from adjacent sentences.
    if "facts" in v:
        facts = issues[:len(v["facts"])]
        assert [dict(id=i["id"], code=i["code"]) for i in facts] == v["facts"]
    else:
        facts = [o for o in issues if o["code"] != "repeat"]
    editor = [o for o in issues if o not in facts]
    return [ruling.decode(body, name, _raw(body, name, group))
            for name, group in (("facts", facts), ("editor", editor))]


def _scope(body, issues, ids):
    grant = set(audit.writable(body)) if "editable" in body else set()
    writable = {ids[p] for p in grant}
    groups = {}
    for n, issue in enumerate(issues, 1):
        target = issue["id"]
        if target not in writable and issue["code"] == "repeat" and issue.get("other") in writable:
            target = issue["other"]
        groups.setdefault(target, []).append(n)
    return dict(fixed=[k for k in groups if k not in writable], targets=[k for k in groups if k in writable],
                groups=[dict(id=k, covers=v) for k, v in groups.items()])


def test_every_original_dissent_reaches_ruling_or_stays_blocked(rows):
    counts = Counter()
    for v, original, proof in rows:
        assert original["fields"] == v["fields"] and proof.topic.recipe == v["recipe"]
        # Early three-paragraph editions do not have a current editing contract.
        body = {"calculations": {}} | original
        wire, index = sentence._encode(body)
        assert sentence.unpack(wire) == body and "editable" not in wire
        quotes = audit.corpus.sentences(v["fields"])
        ids = {(key, n): number for number, (key, n, slot, text) in index.items()
               if not slot and quotes[key][n-1] == text}
        assert len(ids) == len(index) == sum(map(len, quotes.values()))
        if "missing" in v:
            if "facts" in v:
                partial = sentence.decode(body, "facts", _raw(body, "facts", v["facts"]))
                assert partial["objections"] == v["facts"]
                counts["partial"] += len(v["facts"])
            with pytest.raises(sentence.InvalidReview):
                sentence.decode(body, v.get("invalid_desk", "facts"), None)
            counts["missing"] += 1
            continue

        issues = [dict(id=ids.get((o["block_id"], o["sentence"])), code=o["code"]) for o in v["objections"]]
        for p in v["pairs"]:
            issues[p["objection"]-1]["other"] = ids[p["block_id"], p["sentence"]]
        bad = [n for n, o in enumerate(issues, 1) if o["id"] is None]
        assert bad == v.get("invalid_fields", v["unlocated"])
        if bad:
            with pytest.raises(sentence.InvalidReview, match="address"):
                sentence.decode(body, "facts", _raw(body, "facts", issues))
            with pytest.raises(sentence.InvalidReview, match="address"):
                ruling.partition(body, issues)
            counts.update(invalid=1, bad=len(bad), rejected=len(issues))
            continue

        before = deepcopy(issues)
        assert ruling.partition(body, issues) == _scope(body, before, ids)
        assert issues == before
        if "calculations" in original:
            body = _grant(original)
            wire, _ = sentence._encode(body)
            assert sentence.unpack(wire) == body
            counts["granted"] += 1
        if body.get("study"):
            body["verification"] = verify(proof)
        body["witnesses"] = witnesses(body)
        desks = _desks(v, body, issues)
        merged = sentence.combine(body, *desks)
        combined = sentence.expand(body, merged)
        assert sorted(combined["objections"], key=_order) == sorted(v["objections"], key=_order)
        assert _endpoints(combined) == _endpoints(v)
        if "editable" in body:
            expected = _scope(body, merged["objections"], ids)
            offers = {d["desk"]: "missing" if d["objections"] else "none" for d in desks}
            assert ruling.casebook(body, *desks) == expected | dict(
                issues=merged["objections"], proposals=[], offers=offers, conflicts=[])
        counts.update(verified=1, objections=len(combined["objections"]), pairs=len(_endpoints(combined)))
    assert counts == dict(missing=23, partial=2, invalid=2, bad=21, rejected=37,
                          verified=97, objections=459, pairs=202, granted=13)
