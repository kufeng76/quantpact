"""Offline only. Keep archived wording and historical dissent separate from new synthetic reviews."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

from quantpact import daily_article as article, daily_composition as writing, daily_sentence as sentence
from quantpact.daily_study import archived_layout
from test_daily_study_flow import draft


ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29/regression"
study = SimpleNamespace(**runpy.run_path(str(ROOT / "study.py")))


def studies():
    data = (ROOT / "study01-failures.json").read_bytes()
    assert sha256(data).hexdigest() == "bf3bae07a4865415343631e3be37526b1ff931c8fb3a11a2bff1f1777e3b2fea"
    for key, row in json.loads(data).items():
        if "reason" in row:
            assert key == "V3" and "versions" not in row
            continue
        case = study.CASES[key]
        old = study.base._evidence(case, row["recipe"])
        proof = study._compute(study.run.batch(case), old, study=True)
        for v in row["versions"]:
            fields = v["fields"]
            assert not study.corpus.check_review(v, fields)
            first, middle, last = (fields[k].splitlines() for k in study.corpus.ROLES)
            prose = writing.parse_prose(dict(
                title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
                alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=first[0],
                observation=first[3:], comparison=middle[2:], context=last[2:-2],
                caution=last[-2], follow_up=last[-1]))
            item = writing.compose(proof, writing.editorial_outline(proof), prose)
            body = article._review_content(item, proof)
            body["series_count"] = {k: len(g) for k, g in body["plots"].items()}
            yield dict(batch="study01", case=key, recipe=row["recipe"], unlocated=[], **v), body, proof


@pytest.fixture(scope="module")
def archive():
    rows = list(study.materials())
    with archived_layout():
        rows.extend(studies())
    assert len(rows) == len({(v["batch"], v["case"], v["revision"]) for v, _, _ in rows}) == 114
    assert len({(v["batch"], v["case"]) for v, _, _ in rows}) == 80
    assert len({v["batch"] for v, _, _ in rows}) == 18
    return rows


def test_every_archived_sentence_and_verdict_survives_or_blocks(archive):
    totals = Counter()
    for v, original, proof in archive:
        assert original["fields"] == v["fields"] and v["fields"].keys() == study.corpus.FIELDS
        assert proof.topic.recipe == v["recipe"]
        assert proof.issue.batch_digest == study.base.checksum(study.run.batch(study.CASES[v["case"]]))
        # The earliest 100 versions have no calculation paragraphs. Supply the empty
        # index for address testing only, with no new finding, text or edit rights.
        body = {"calculations": {}} | original
        wire = json.loads(sentence.prompt(body, "").splitlines()[-1])
        assert sentence.unpack(wire) == body and "editable" not in wire
        addresses = {}
        for key, quotes in study.corpus.sentences(v["fields"]).items():
            for i, (quote, (number, text)) in enumerate(zip(quotes, wire["fields"][key], strict=True), 1):
                assert text == quote and type(number) is int
                addresses[key, i] = number
        assert len(set(addresses.values())) == len(addresses)
        clean = dict(copy_digest=wire["copy_digest"], reviewed=wire["blocks"], objections=[])
        for change, reason in [
            (dict(copy_digest="bad"), "digest"),
            (dict(reviewed=wire["blocks"][:-1]), "coverage"),
            (dict(reviewed=list(reversed(wire["blocks"]))), "coverage"),
            (dict(objections=None), "objections"),
            (dict(objections=[dict(id=0, code="scope")]), "address"),
        ]:
            with pytest.raises(sentence.InvalidReview) as rejected:
                sentence.expand(body, clean | change)
            assert rejected.value.code == reason
        if "missing" in v:
            totals[v["missing"]] += 1
            with pytest.raises(sentence.InvalidReview):
                sentence.expand(body, None)
            with pytest.raises(sentence.InvalidReview):
                sentence.combine(body, clean | dict(desk="facts"), None)
            continue

        pairs = {p["objection"]: addresses[p["block_id"], p["sentence"]] for p in v["pairs"]}
        issues, unresolved = [], []
        for i, issue in enumerate(v["objections"], 1):
            # Invalid historical addresses must not alias another field's valid sentence.
            number = addresses.get((issue["block_id"], issue["sentence"]))
            if number is None:
                unresolved.append(i)
            issues.append(dict(id=number, code=issue["code"]))
            if i in pairs:
                issues[-1]["other"] = pairs[i]
        assert unresolved == v.get("invalid_fields", v["unlocated"])
        totals["objections"] += len(issues)
        totals["pairs"] += len(pairs)
        reply = clean | dict(objections=issues)
        if unresolved:
            totals["unresolved"] += len(unresolved)
            with pytest.raises(sentence.InvalidReview) as rejected:
                sentence.expand(body, reply)
            assert rejected.value.code == "address"
            with pytest.raises(sentence.InvalidReview):
                sentence.combine(body, reply | dict(desk="facts"), clean | dict(desk="editor"))
            continue
        result = sentence.expand(body, reply)
        assert result["objections"] == v["objections"] and result["objections"]
        assert result.get("pairs", []) == v["pairs"]
        # Use the actual locations and pairings to simulate division of labour.
        # Combined indices can differ because each desk submits its own list.
        facts = [o for o in issues if o["code"] != "repeat"]
        editor = [o for o in issues if o["code"] == "repeat"]
        union = sentence.combine(body, clean | dict(desk="facts", objections=facts),
                                 clean | dict(desk="editor", objections=editor))
        joined = sentence.expand(body, union)
        assert sorted(joined["objections"], key=study.base._json) == sorted(v["objections"], key=study.base._json)
        assert _endpoints(joined) == _endpoints(v)
        totals["dissent"] += 1
    assert totals == dict(objections=472, pairs=194, unresolved=21, dissent=91,
                          timeout=13, absent=7, invalid=1)


def _endpoints(verdict):
    return Counter((a["block_id"], a["sentence"], p["block_id"], p["sentence"])
                   for p in verdict.get("pairs", [])
                   for a in [verdict["objections"][p["objection"] - 1]])


def test_current_review_keeps_historical_inputs_separate(archive):
    for _, old, proof in archive:
        # No attempt to fit archival prose into a different writer contract.
        prose = draft()
        item = writing.compose(proof, writing.editorial_outline(proof), prose)
        body = article._review_content(item, proof)
        body.update(editable=writing.editable(proof, prose, source=item),
                    slot_room=writing.slot_room(prose),
                    series_count={k: len(g) for k, g in body["plots"].items()})
        assert body["study"] and body["copy_digest"] != old["copy_digest"]
        assert any(k.startswith("joint_") for calc in body["calculations"].values() for k in calc["refs"])
        desks = ("facts", "editor")
        forms = [sentence.desk_prompt(body, "", name) for name in desks]
        assert forms[0] != forms[1]
        fields = []
        for name, form in zip(desks, forms, strict=True):
            wire = json.loads(form.splitlines()[-1])
            assert wire["desk"] == name
            assert sentence.unpack(wire) == body
            fields.append(wire["fields"])
        assert fields[0] == fields[1]
        base = dict(copy_digest=body["copy_digest"], reviewed=body["blocks"], objections=[])
        facts, editor = [base | dict(desk=name) for name in desks]
        assert sentence.expand(body, sentence.combine(body, facts, editor)) == base
        for change in (
            dict(copy_digest=old["copy_digest"]), dict(reviewed=body["blocks"][1:]),
            dict(reviewed=list(reversed(body["blocks"]))), dict(objections=None),
        ):
            with pytest.raises(sentence.InvalidReview):
                sentence.combine(body, facts | change, editor)
            with pytest.raises(sentence.InvalidReview):
                sentence.combine(body, facts, editor | change)
        for pair in ((facts, facts), (editor, editor), (None, editor), (facts, None)):
            with pytest.raises(sentence.InvalidReview):
                sentence.combine(body, *pair)
        target = fields[0]["title"][0][0]
        left = facts | dict(objections=[dict(id=target, code="scope")],
                            edits=[dict(id=target, replacement="同组成员怎样变化")])
        right = editor | dict(objections=[dict(id=target, code="unsupported")],
                              edits=[dict(id=target, replacement="从分组看变化")])
        merged = sentence.expand(body, sentence.combine(body, left, right))
        assert not merged.get("edits")
        assert sorted(merged["objections"], key=lambda x: x["code"]) == [
            dict(block_id="title", sentence=1, code=code) for code in ("scope", "unsupported")]
