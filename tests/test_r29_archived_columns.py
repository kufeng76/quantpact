"""Replay the complete reader fields and granted edits without a model or the original task."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from evaluations.r29 import run
from quantpact.daily_review_pack import for_desk, unpack
from test_daily_article import _editor_policy
from quantpact import daily_article as article, daily_composition as writing
from test_daily_story import proof


REGRESSION = Path(__file__).resolve().parents[1]/"evaluations/r29/regression"
DIGEST = "26dee3dfc713221949ef01c9350afa9d42df7e145db72f1f94331544515b99a9"


@pytest.mark.parametrize("name,digest", [("arch", DIGEST), ("load", "103c446162b8e4560bbea526dd8af6733d7a4811c34fc8cbb8636a0c861064ff")])
def test_failed_column_editions_are_reproducible(tmp_path, name, digest):
    raw = (REGRESSION/f"{name}01-failures.json").read_bytes()
    assert sha256(raw).hexdigest() == digest
    corpus = runpy.run_path(str(REGRESSION/"corpus.py"))
    cases = {c["id"]: c for c in [*run.PLAN["normal"], run.PLAN["auto"]]}
    records = json.loads(raw)
    report = json.loads((REGRESSION.parent/f"{name}-results.json").read_text())
    expected = {c["id"]: c for c in report["cases"] if c["status"] != "pass"}
    assert records.keys() == expected.keys()
    for key, row in records.items():
        case = expected[key]
        if "reason" in row:
            assert case["state"] == "blocked" and not case["reviews"]
            continue
        assert case["state"] == "private_only" and row["recipe"] == case["recipe"]
        evidence = proof(row["recipe"], run.batch(cases[key])["days"])
        reviews = {r["rev"]: r for r in case["reviews"]}
        calls = {t["revision"]: t for t in case["calls"] if t["stage"] == "critique"}
        revised = None
        assert list(calls) == case["column_revisions"]
        assert case["column_revisions"] == [v["revision"] for v in row["versions"]]
        for version in row["versions"]:
            fields = version["fields"]
            assert fields.keys() == corpus["FIELDS"]
            for text in fields.values():
                corpus["safe_text"](text)
            if name == "load" and key == "V2":
                assert version["invalid_fields"] == [1, 2, 3, 4] and not version["pairs"]
                assert "changes" not in version
                assert all(item["block_id"] not in fields for item in version["objections"])
                with pytest.raises(ValueError):
                    corpus["check_review"](version, fields)
            else:
                assert not corpus["check_review"](version, fields)
            obs, comp, context = (fields[k].splitlines() for k in corpus["ROLES"])
            prose = writing.parse_prose(dict(
                title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
                alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=obs[0],
                observation=obs[3:], comparison=comp[2:], context=context[2:4],
                caution=context[-2], follow_up=context[-1]))
            if revised is not None:
                assert prose == revised
                revised = None
            draft = writing.compose(evidence, writing.editorial_outline(evidence), prose)
            assert article._reader_fields(draft, evidence) == fields
            call = calls[version["revision"]]
            policy = _editor_policy(tmp_path/key/str(version["revision"]), evidence.issue.account_alias)
            material = article.critique_material(draft, evidence, policy)
            if version["revision"] == case["column_revisions"][0] and version["revision"] < 3:
                material.update(editable=writing.editable(evidence, prose, source=draft),
                                slot_room=writing.slot_room(prose))
            material["series_count"] = {role:len(ids) for role, ids in material["plots"].items()}
            assert unpack(json.loads(json.dumps(for_desk(material)))) == material
            if "missing" in version:
                if name == "load":
                    assert key == "S1" and version["missing"] == "absent" and "failure" not in call
                    assert call["timing"]["output_chars"] == 553
                    missing = article.review(writing.editorial_outline(evidence), draft, evidence, policy, None,
                                             isolated=True)
                    assert any(f.code == "manual" for f in missing)
                else:
                    assert version["missing"] == call["failure"] == "timeout"
                    assert call["timing"]["first_content_ms"] is None and call["timing"]["output_chars"] == 0
                assert version["revision"] not in reviews and "changes" not in version
                continue
            assert "failure" not in call
            review = reviews.pop(version["revision"])
            assert review["objections"] == version["objections"] and review["pairs"] == version["pairs"]
            critique = article.Critique.model_validate_json(json.dumps(dict(
                copy_digest=article.copy_digest(draft), reviewed=list(corpus["ROLES"]),
                objections=review["objections"])))
            if "invalid_fields" in version:
                issues = article.review(writing.editorial_outline(evidence), draft, evidence, policy, critique,
                                        isolated=True)
                assert any(f.code == "manual" for f in issues)
            if pairs := review["pairs"]:
                article.RepeatPairs.model_validate_json(json.dumps(dict(pairs=pairs))).check(draft, evidence, critique)
            if "changes" in version:
                edits = version["changes"]
                if pairs:
                    edits = dict(changes=edits, pairs=pairs)
                edits = writing.Edits.model_validate_json(json.dumps(dict(edits=edits)))
                revised = writing.redraft(evidence, prose, critique, edits, source=draft)
        assert not reviews and revised is None
