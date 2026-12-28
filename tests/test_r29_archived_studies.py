"""The trial stays separate from the 110 pre-study editions."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

from quantpact import daily_article as article, daily_composition as writing, daily_sentence
from quantpact.daily_host import _prompt
from quantpact.daily_study import archived_layout
from test_daily_article import _editor_policy
from test_daily_cross import joint
from evaluations.r29 import run


ROOT = Path(__file__).resolve().parents[1]/"evaluations/r29"
REGRESSION = ROOT/"regression"


@archived_layout()
def test_actual_failed_studies_rebuild_and_replay_only_authorized_edits(tmp_path):
    raw = (REGRESSION/"study01-failures.json").read_bytes()
    assert sha256(raw).hexdigest() == "bf3bae07a4865415343631e3be37526b1ff931c8fb3a11a2bff1f1777e3b2fea"
    records = json.loads(raw)
    corpus = runpy.run_path(str(REGRESSION/"corpus.py"))
    cases = {c["id"]:c for c in [*run.PLAN["normal"],run.PLAN["auto"]]}
    report = json.loads((ROOT/"study-results.json").read_text())
    assert report["manifest"] == run.VERSION
    failed = {row["id"]:row for row in report["cases"] if row["status"]=="failed"}
    assert records.keys() == failed.keys()
    for key, row in records.items():
        test = failed[key]
        if "reason" in row:
            assert test["state"] == "blocked" and not test["reviews"]
            continue
        assert test["state"] == "private_only" and test["recipe"] == row["recipe"]
        e = joint(row["recipe"], run.batch(cases[key])["days"])
        outline = writing.editorial_outline(e)
        calls = {c["revision"]:c for c in test["calls"] if c["stage"]=="critique"}
        reviews = {r["rev"]:r for r in test["reviews"]}
        assert test["column_revisions"] == list(calls) == [v["revision"] for v in row["versions"]]
        assert len(test["calls"]) <= 7 and len(calls) <= 4
        expected = None
        for i,v in enumerate(row["versions"]):
            call = calls[v["revision"]]
            fields = v["fields"]
            assert fields.keys() == corpus["FIELDS"]
            for text in fields.values():
                corpus["safe_text"](text)
            assert not corpus["check_review"](v,fields)
            first, middle, last = (fields[k].splitlines() for k in corpus["ROLES"])
            prose = writing.parse_prose(dict(title=fields["title"],cover_line=fields["cover.title"],
                alternatives=[fields["alternative.0"],fields["alternative.1"]],summary=fields["summary"],
                lead=first[0],observation=first[3:],comparison=middle[2:],context=last[2:-2],
                caution=last[-2],follow_up=last[-1]))
            assert isinstance(prose,writing.Study)
            if i:
                assert prose == expected
                expected = None
            draft = writing.compose(e,outline,prose)
            assert article._reader_fields(draft,e)==fields
            policy = _editor_policy(tmp_path/key/str(i),e.issue.account_alias)
            material = article.critique_material(draft,e,policy)
            if i < 3:
                material.update(editable=writing.editable(e,prose,source=draft),slot_room=writing.slot_room(prose))
            wire = json.loads(_prompt("critique",material).splitlines()[-1])
            assert daily_sentence.unpack(wire) == material | {"series_count":{k:len(g) for k,g in material["plots"].items()}}
            if "missing" in v:
                assert v["revision"] not in reviews and "changes" not in v
                assert v["missing"] == call.get("failure","absent")
                assert any(f.code=="manual" for f in article.review(outline,draft,e,policy,None,isolated=True))
                continue
            verdict = reviews.pop(v["revision"])
            assert verdict["objections"] == v["objections"] and verdict["pairs"] == v["pairs"]
            critique = article.Critique.model_validate_json(json.dumps(dict(
                copy_digest=article.copy_digest(draft),reviewed=list(corpus["ROLES"]),objections=v["objections"])))
            if pairs := v["pairs"]:
                article.RepeatPairs.model_validate_json(json.dumps(dict(pairs=pairs))).check(draft,e,critique)
            if "changes" in v:
                edits = dict(changes=v["changes"],pairs=pairs) if pairs else v["changes"]
                patch = writing.Edits.model_validate_json(json.dumps(dict(edits=edits)))
                expected = writing.redraft(e,prose,critique,patch,source=draft)
        assert expected is None and not reviews


def test_study01_keeps_distinct_reasons_for_missing_verdicts():
    report = json.loads((ROOT / "study-results.json").read_text())
    last = {c["id"]: c["calls"][-1] for c in report["cases"] if c.get("calls")}
    assert last["V1"]["review_failure"] == "coverage"
    assert last["V1"]["timing"]["output_chars"] == 2344
    assert last["V2"]["adapter"] == "TIMEOUT"
    assert last["V2"]["timing"]["output_chars"] == 0
    assert last["V3"]["stage"] == "copy"
    assert last["V3"]["adapter"] == "CONTENT_REFUSED"
    assert last["V3"]["timing"]["output_chars"] == 0
