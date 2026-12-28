"""Offline evidence and receipt replay. Simulated replies never replace archived verdicts."""
from collections import Counter
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

from quantpact import daily_article as article, daily_composition as writing, daily_sentence as sentence
from test_daily_study_flow import draft
from test_r29_recovery_corpus import _endpoints


ROOT = Path(__file__).resolve().parents[1] / "evaluations/r29/regression"
reliability = SimpleNamespace(**runpy.run_path(str(ROOT / "reliability.py")))


@pytest.fixture(scope="module")
def rows():
    archive = list(reliability.materials())
    assert len(archive) == 118
    return archive


def test_matched_transitions_do_not_count_changed_or_missing_sentences(rows):
    report = reliability.analysis(rows)
    assert report["counts"] == dict(batches=19, manuscripts=83, versions=118, objections=483, pairs=196,
                                    partial_facts_only=2, invalid_location=2, missing=23, valid=93,
                                    duplicate_review_inputs=0)
    assert report["transitions"] == dict(comparable=30, unchanged=1614, neither=1540, newly_flagged=74,
                                         former_partners=7, pairs_with_new_flags=28)
    assert report["new_codes"] == dict(repeat=46, scope=14, unsupported=9, direction=3, counterexample=1, stance=1)


def _raw(body, desk, issues):
    return dict(reviewed=sentence.markers(body, desk), objections=issues)


def test_frozen_versions_replay_exact_dissent_or_block(rows):
    counts = Counter()
    for v, original, proof in rows:
        assert original["fields"] == v["fields"] and proof.topic.recipe == v["recipe"]
        # Early copies had no computation index. Add an empty table for transport only.
        body = {"calculations": {}} | original
        sheet = json.loads(sentence.prompt(body, "").splitlines()[-1])
        assert "editable" not in sheet and sentence.unpack(sheet) == body
        ids = {}
        for key, quotes in reliability.corpus.sentences(v["fields"]).items():
            for i, (quote, (number, text)) in enumerate(zip(quotes, sheet["fields"][key], strict=True), 1):
                assert text == quote and type(number) is int
                ids[key, i] = number
        assert len(set(ids.values())) == len(ids)
        if "missing" in v:
            desk = v.get("invalid_desk", "facts")
            if "facts" in v:
                assert desk == "editor"
                # S1 has a valid partial response, but no valid combined verdict.
                parsed = sentence.decode(body, "facts", _raw(body, "facts", v["facts"]))
                assert parsed["objections"] == v["facts"]
                counts["partial"] += len(parsed["objections"])
            with pytest.raises(sentence.InvalidReview):
                sentence.decode(body, desk, None)
            counts["blocked"] += 1
            continue

        other = {p["objection"]: ids[p["block_id"], p["sentence"]] for p in v["pairs"]}
        issues = []
        for i, o in enumerate(v["objections"], 1):
            issue = dict(id=ids.get((o["block_id"], o["sentence"])), code=o["code"])
            if i in other:
                issue["other"] = other[i]
            issues.append(issue)
        bad = [i for i, o in enumerate(issues, 1) if o["id"] is None]
        assert bad == v.get("invalid_fields", v["unlocated"])
        if bad:
            with pytest.raises(sentence.InvalidReview, match="address"):
                sentence.decode(body, "facts", _raw(body, "facts", issues))
            counts.update(blocked=1, rejected_objections=len(issues), bad_addresses=len(bad))
            continue

        # Preserve known dual01 desk attribution. Earlier verdicts have no such
        # provenance and are divided by category to exercise the new transport.
        facts = v.get("facts", [o for o in issues if o["code"] != "repeat"])
        editor = [o for o in issues if o not in facts]
        parts = [sentence.decode(body, name, _raw(body, name, group))
                 for name, group in (("facts", facts), ("editor", editor))]
        combined = sentence.expand(body, sentence.combine(body, *parts))
        assert sorted(combined["objections"], key=_order) == sorted(v["objections"], key=_order)
        assert _endpoints(combined) == _endpoints(v)
        counts.update(verified=1, objections=len(combined["objections"]), pairs=len(_endpoints(combined)))
    assert counts == dict(blocked=25, verified=93, partial=2, objections=446, pairs=196,
                          rejected_objections=37, bad_addresses=21)


def _order(item):
    return sorted(item.items())


def test_synthetic_studies_reject_wrong_desk_and_old_copy(rows):
    for _, old, proof in rows:
        prose = draft()
        item = writing.compose(proof, writing.editorial_outline(proof), prose)
        body = article._review_content(item, proof)
        from quantpact.daily_proof import verify
        body.update(verification=verify(proof),editable=writing.editable(proof, prose, source=item), slot_room=writing.slot_room(prose),
                    series_count={k: len(g) for k, g in body["plots"].items()})
        assert body["study"] and body["copy_digest"] != old["copy_digest"]
        assert any(k.startswith("joint_") for c in body["calculations"].values() for k in c["refs"])
        parts = []
        for desk, opposite in (("facts", "editor"), ("editor", "facts")):
            prompt = sentence.desk_prompt(body, "", desk)
            wire = json.loads(prompt.splitlines()[-1])
            assert wire["desk"] == desk and sentence.unpack(wire) == body
            receipt = _raw(body, desk, [])
            assert wire["reviewed"] == receipt["reviewed"] and len(set(receipt["reviewed"])) == 3
            assert all(marker in prompt for marker in receipt["reviewed"])
            parts.append(sentence.decode(body, desk, receipt))
            for stale in (_raw(body, opposite, []),
                          _raw(body | {"copy_digest": old["copy_digest"]}, desk, []),
                          _raw({k: x for k, x in body.items() if k not in {"slot_room", "editable"}}, desk, []),
                          receipt | dict(reviewed=receipt["reviewed"][:2])):
                with pytest.raises(sentence.InvalidReview):
                    sentence.decode(body, desk, stale)
        assert sentence.expand(body, sentence.combine(body, *parts)) == dict(
            copy_digest=body["copy_digest"], reviewed=body["blocks"], objections=[])
