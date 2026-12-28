"""Historical failures, isolated from the frozen score and all model services."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from evaluations.r29 import run
from quantpact.daily_article import reader_sentences
from quantpact.daily_consistency import checks
from test_daily_story import proof


SCRIPT = Path(__file__).resolve().parents[1]/"evaluations/r29/regression/corpus.py"


def test_replay_requires_only_the_standard_library(tmp_path):
    for path in (SCRIPT, SCRIPT.with_name("failures.json")):
        shutil.copyfile(path, tmp_path/path.name)
    result = subprocess.run([sys.executable, "-IS", SCRIPT.name], cwd=tmp_path,
                            check=True, text=True, capture_output=True)
    assert "107" in result.stdout and "447" in result.stdout


def test_every_attempt_reconciles_by_batch(corpus):
    data = corpus["load"]()
    # Attempts, private previews, blocked before preview, successes, versions sent for review.
    expected = {
        "pilot01": (21, 7, 14, 0, 7), "pilot02": (21, 6, 15, 0, 6),
        "deep01": (2, 2, 0, 0, 2), "deep02": (2, 2, 0, 0, 3), "deep03": (3, 3, 0, 0, 6),
        "deep04": (3, 3, 0, 0, 5), "deep05": (4, 4, 0, 0, 5), "deep06": (5, 3, 1, 1, 4),
        "deep07": (4, 3, 0, 1, 5), "evidence01": (21, 18, 3, 0, 27),
        "evidence02": (3, 3, 0, 0, 5), "density01": (4, 4, 0, 0, 7),
        "review01": (4, 4, 0, 0, 6), "timing01": (6, 4, 0, 2, 7), "system01": (4, 3, 1, 0, 5),
    }
    assert data.keys() == expected.keys()
    reasons = Counter()
    for batch, rows in data.items():
        counts = Counter(r.get("reason", "private") for r in rows.values())
        reasons.update(counts)
        n, p, b, ok, versions = expected[batch]
        assert (len(rows), counts["private"], counts["passed"]) == (n, p, ok)
        assert sum(counts[k] for k in ("network", "invalid", "feedback")) == b
        assert sum(len(row.get("reviews", [])) for row in rows.values()) == versions
    assert reasons == dict(private=69, network=2, invalid=8, feedback=24, passed=4)


def test_review_positions_and_unavailable_reviews_are_preserved(corpus):
    drafts = list(corpus["replay"]())
    assert len(drafts) == 100
    # Independent digest over all expanded fields from source checkpoints, including second drafts.
    material = json.dumps([d["fields"] for d in drafts], ensure_ascii=False, sort_keys=True)
    assert sha256(material.encode()).hexdigest() == "2e02441cbde193af2011b38439a1ecf401c8426bd7439742cda4872c8e9f5a77"
    assert sum(len(d.get("edits", [])) for d in drafts) == 165
    assert sum(len(d["objections"]) for d in drafts) == 447
    assert sum(len(d["objections"]) > 1 for d in drafts) == 72
    assert sum(len(d["pairs"]) for d in drafts) == 180
    assert sum(p["block_id"] != d["objections"][p["objection"]-1]["block_id"]
               for d in drafts for p in d["pairs"]) == 34
    assert Counter(d["missing"] for d in drafts if "missing" in d) == dict(timeout=9, invalid=1, absent=5)
    assert all(not d["objections"] for d in drafts if "missing" in d)
    assert [(d["batch"], d["case"], len(d["unlocated"])) for d in drafts if d["unlocated"]] == [
        ("pilot02", "M2", 17)]
    v2 = next(d for d in drafts if (d["batch"], d["case"]) == ("system01", "V2"))
    assert [o["code"] for o in v2["objections"] if (o["block_id"], o["sentence"]) == ("comparison", 9)] == [
        "repeat", "unsupported"]
    before, after = [d for d in drafts if (d["batch"], d["case"]) == ("system01", "M3")]
    assert "距离之差会怎样变" in before["fields"]["context"]
    assert after["fields"]["context"].endswith("相邻观测中站上占比与上涨占比能否同时核对？")
    assert after["objections"][0]["block_id"] == "cover.title"
    assert after["pairs"][0] == dict(objection=1, block_id="title", sentence=1)
    assert after["fields"]["cover.title"] == after["fields"]["title"]
    assert after["objections"][1] == dict(code="repeat", block_id="context", sentence=11)
    assert after["pairs"][1] == dict(objection=2, block_id="comparison", sentence=2)
    lines = corpus["sentences"](after["fields"])
    assert "同时核对" in lines["context"][10] and "同时核对" in lines["comparison"][1]


def test_missing_or_changed_source_cannot_silently_change_replay(corpus, tmp_path):
    source = tmp_path/"failures.json"
    source.write_text("{}")
    with pytest.raises(ValueError):
        corpus["load"](source)


def test_repeated_facts_across_paragraphs_and_invalid_pair(corpus):
    draft = next(d for d in corpus["replay"]()
                 if (d["batch"], d["case"], d["revision"]) == ("density01", "AUTO", 2))
    lines = corpus["sentences"](draft["fields"])
    assert all("10只中有7只收涨" in lines[role][1] for role in ("context", "observation"))
    assert draft["objections"] == [dict(block_id="context", sentence=2, code="repeat")]
    pair, = draft["pairs"]
    assert pair == dict(objection=1, block_id="observation", sentence=2)
    for change in (dict(objection=2), dict(sentence=500), dict(block_id="context")):
        with pytest.raises(ValueError):
            corpus["check_review"](draft | {"pairs": [pair | change]}, draft["fields"])


def test_entire_historical_reader_copy_against_current_checks(corpus):
    cases = {c["id"]: c for c in [*run.PLAN["normal"], run.PLAN["auto"]]}
    evidence, found = {}, {}
    for d in corpus["replay"]():
        key = d["case"], d["recipe"]
        if key not in evidence:
            evidence[key] = proof(d["recipe"], run.batch(cases[d["case"]])["days"])
        fields = {k: [m[0] for m in reader_sentences(v)] for k, v in d["fields"].items()}
        assert fields == corpus["sentences"](d["fields"])
        issues = checks(fields, evidence[key])
        found.setdefault((d["batch"], d["case"]), []).append(
            {(i["block_id"], i["sentence"], i["code"]) for i in issues})
    assert len(found) == 69
    for case, issue in (("V2", ("observation", 6, "unsupported")), ("M3", ("context", 5, "scope"))):
        before, after = found["density01", case]
        assert issue in before and issue not in after
    # A reviewer comparing a cover with its own title is not proof of a content error.
    assert ("cover.title", 1, "repeat") not in found["system01", "M3"][-1]


@pytest.mark.parametrize("text", ["示例@example.org", "../private", "编号12345",
                                  "密钥测试", "{{read:fact}}", "交易账户"])
def test_unsafe_material_cannot_enter_the_fixture(corpus, text):
    with pytest.raises(ValueError):
        corpus["safe_text"](text)
