"""Replay the archived reader fields, keeping the old reviews outside the new request."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from quantpact import daily_review_pack as pack


SCRIPT = Path(__file__).resolve().parents[1]/"evaluations/r29/regression/review_load.py"


@pytest.fixture(scope="module")
def replay():
    return runpy.run_path(str(SCRIPT))


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def test_every_edition_crosses_the_new_transport(replay, monkeypatch):
    calls = []
    send = pack.for_desk

    def observe(material):
        calls.append(material["copy_digest"])
        return send(material)

    monkeypatch.setattr(pack, "for_desk", observe)
    versions, columns = {}, []
    sentences = 0
    for version, material in replay["materials"]():
        key = version["batch"], version["case"], version["revision"]
        assert key not in versions
        versions[key] = version
        assert not material.keys() & {"edits", "changes", "pairs", "objections", "missing", "editable", "slot_room"}
        assert material["fields"] == version["fields"] and len(material["fields"]) == 18
        assert material["facts"] and material["references"] and material["checks"]
        assert len(material["evidence_index"]) == len(material["plots"]) == len(material["series_count"]) == 3
        assert ("calculations" in material) == (key[0] == "arch01")
        wire = replay["verify"](version, material)
        assert wire["sheet"] == 1 and calls[-1] == material["copy_digest"]
        assert len(json.dumps(wire, ensure_ascii=False, separators=(",", ":"))) < len(
            json.dumps(pack.for_editor(material), ensure_ascii=False, separators=(",", ":")))
        sentences += sum(map(len, wire["fields"].values()))
        if key[0] == "arch01":
            columns.append((f"{key[1]}.{key[2]}", material))
    assert sentences == 6387
    # Five arch01 checkpoint projections, including copy digests, excluding edit grants, with series counts.
    assert digest(columns) == "09378840bfa59f3bc599b786100fbbc349dc16cd5ae649d81919b255c6facc9e"
    assert len(versions) == len(calls) == 105
    assert len({k[:2] for k in versions}) == 73
    rows = list(versions.values())
    # Both pinned archives, including all revisions, substitutions, missing replies and unlocated ids.
    assert digest(rows) == "14ed979f782101b74b5368a8dd0c66fe7b9e8c8a88bafa245fe31a3c87ee8c2a"
    assert sum(len(r["objections"]) for r in rows) == 455
    assert sum(len(r["pairs"]) for r in rows) == 186
    assert sum(p["block_id"] != r["objections"][p["objection"]-1]["block_id"]
               for r in rows for p in r["pairs"]) == 36
    assert Counter(r["missing"] for r in rows if "missing" in r) == dict(timeout=12, absent=5, invalid=1)
    assert [(k, len(r["unlocated"])) for k, r in versions.items() if r["unlocated"]] == [
        (("pilot02", "M2", 2), 17)]
    assert {case for (batch, case, _), r in versions.items()
            if batch == "arch01" and r.get("missing") == "timeout"} == {"AUTO", "M3", "V2"}
    s1 = versions["arch01", "S1", 2]
    assert [(o["block_id"], o["sentence"], p["block_id"], p["sentence"])
            for o, p in zip(s1["objections"], s1["pairs"], strict=True)] == [
        ("comparison", 3, "observation", 6), ("context", 11, "context", 4), ("context", 13, "observation", 4)]


@pytest.mark.parametrize("field", ["facts", "fields", "plots", "references", "display", "evidence_index"])
def test_a_lost_field_breaks_the_replay(replay, monkeypatch, field):
    version, material = next(replay["materials"]())
    # Corrupt only the replay decoder, leaving the encoder's own preflight intact.
    encoded = pack.for_desk(material)
    monkeypatch.setattr(pack, "for_desk", lambda data: encoded)
    expand = pack.unpack

    def drop(wire):
        result = expand(wire)
        del result[field]
        return result

    monkeypatch.setattr(pack, "unpack", drop)
    with pytest.raises(ValueError, match=field):
        replay["verify"](version, material)
