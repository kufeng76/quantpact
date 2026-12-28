"""Replay the frozen dual review trial independently of the original working directories."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from evaluations.r29 import run
from quantpact import daily_article as article, daily_composition as writing, daily_sentence
from test_daily_cross import joint


ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29"


def test_dual01_rebuilds_both_roles_and_preserves_unresolved_objections():
    raw = (ROOT / "regression/dual01-failures.json").read_bytes()
    assert sha256(raw).hexdigest() == "cc62a18a1ea0c68da7381f72225f1032e3cc5239fd4cb2bb7b8213ad50f76d58"
    records = json.loads(raw)
    report = json.loads((ROOT / "dual-results.json").read_text())
    assert report["manifest"] == run.VERSION
    assert not report["automatic"] and report["successes"] == 0 and report["missing"] == 17
    assert sum(len(c["calls"]) for c in report["cases"]) == report["attempted"] == 13
    assert records.keys() == {c["id"] for c in report["cases"] if c["status"] == "failed"}
    cases = {c["id"]: c for c in [*run.PLAN["normal"],run.PLAN["auto"]]}
    for result in report["cases"]:
        row = records[result["id"]]
        if "reason" in row:
            assert row["reason"] == "refused" and result["calls"][-1]["adapter"] == "CONTENT_REFUSED"
            continue
        assert result["four_distinct_png"] and result["state"] == "private_only"
        e = joint(row["recipe"], run.batch(cases[result["id"]])["days"])
        outline = writing.editorial_outline(e)
        last = set()
        expected = None
        for v in row["versions"]:
            fields = v["fields"]
            first, middle, end = (fields[k].splitlines() for k in ("observation","comparison","context"))
            prose = writing.parse_prose(dict(title=fields["title"],cover_line=fields["cover.title"],
                alternatives=[fields["alternative.0"],fields["alternative.1"]],summary=fields["summary"],
                lead=first[0],observation=first[3:],comparison=middle[2:],context=end[2:-2],
                caution=end[-2],follow_up=end[-1]))
            if expected:
                assert prose == expected
                expected = None
            draft = writing.compose(e, outline, prose)
            body = article._review_content(draft,e)
            assert body["fields"] == fields
            body.update(series_count={k:len(g) for k,g in body["plots"].items()},
                        editable=writing.editable(e,prose,source=draft),slot_room=writing.slot_room(prose))
            wire = json.loads(daily_sentence.desk_prompt(body,"","facts").splitlines()[-1])
            ids = {(k, i): n for k, rows in wire["fields"].items() for i,(n,_) in enumerate(rows,1)}
            texts = {n: q for rows in wire["fields"].values() for n,q in rows}
            calls = [c for c in result["calls"] if c.get("desk") and c["revision"] == v["revision"]]
            payload = dict(copy_digest=body["copy_digest"], reviewed=body["blocks"], objections=v.get("facts",[]))
            facts = dict(payload,desk="facts")
            if "facts" in v:
                assert calls[0]["issues"] == len(v["facts"])
                daily_sentence.validate_desk(body,facts,"facts")
            if "invalid_desk" in v:
                assert calls[-1]["review_failure"] == "desk" and calls[-1]["desk"] == v["invalid_desk"]
                # Invalid raw replies are deliberately not retained. Exercise both failure forms.
                for bad in (payload, dict(payload,desk="wrong")):
                    with pytest.raises(daily_sentence.InvalidReview,match="desk"):
                        daily_sentence.validate_desk(body,bad,v["invalid_desk"])
                continue
            verdict = next(r for r in result["reviews"] if r["rev"] == v["revision"])
            assert verdict["objections"] == v["objections"] and verdict["pairs"] == v["pairs"]
            issues = [dict(id=ids[o["block_id"],o["sentence"]],code=o["code"]) for o in v["objections"]]
            assert issues[:len(v["facts"])] == v["facts"]
            if last:
                assert len(issues) == 8 and all(texts[o["id"]] in last for o in issues)
                assert calls[-1]["edit_failure"] == "not_proposed"
            last = set(texts.values())
            if "changes" in v:
                critique = article.Critique.model_validate_json(json.dumps(payload | {"objections":v["objections"]}))
                patch = writing.Edits.model_validate_json(json.dumps(
                    dict(edits=dict(changes=v["changes"],pairs=v["pairs"]))))
                expected = writing.redraft(e, prose, critique, patch, source=draft)
        assert expected is None
