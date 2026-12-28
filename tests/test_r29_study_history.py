"""Fixed synthetic controls for loss of information and reviewer disagreement."""
from collections import Counter
from pathlib import Path
import runpy

import pytest


study = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/study.py"))


@pytest.fixture(scope="module")
def rows():
    return list(study["materials"]())


def test_old_evidence_collides_where_new_counts_distinguish_two_inputs():
    # V2 originally has 3 persistent risers. Substitute 3 previously flat members.
    # M3 originally has 4 rising members above MA20, no rising member below,
    # and one rising member outside the eligible set. Move one rise to the latter.
    assert study["controls"]() == {
        "V2": {"legacy_facts": 185, "actual": [3], "alternate": [0]},
        "M3": {"legacy_facts": 55, "actual": [4, 0, 1], "alternate": [3, 0, 2]},
    }


def test_every_original_is_preserved_and_joins_by_source(rows):
    assert len(rows) == len({(v["batch"], v["case"], v["revision"]) for v, _, _ in rows}) == 110
    assert len({(v["batch"], v["case"]) for v, _, _ in rows}) == 77
    digests = {k: study["base"].checksum(study["run"].batch(c)) for k, c in study["CASES"].items()}
    for v, old, new in rows:
        assert v["fields"] == old["fields"] and len(old["fields"]) == 18
        assert v["recipe"] == new.topic.recipe
        assert new.issue.batch_digest == digests[v["case"]]
        if v["case"] == "V2":
            assert {f.id: f.value for f in new.facts}["joint_both"] == "3"
    assert Counter(v.get("missing") for v, _, _ in rows) == {None: 91, "timeout": 12, "absent": 6, "invalid": 1}


def test_dont_drop_unusable_verdicts_or_count_them_as_clear(rows):
    report = study["analysis"](rows)
    assert report["codes"] == dict(repeat=257, scope=83, unsupported=84, counterexample=26,
                                    causality=8, direction=8, stance=1)
    assert report["positions"] == dict(invalid_fields=4, out_of_range=17)
    assert sum(report["pair_sources"].values()) == 193
    assert report["cases"]["V2"]["versions"] == 8
    assert report["cases"]["V2"]["reviewed"] == 4
    assert report["cases"]["S1"]["versions"] == 19
    assert report["cases"]["M3"]["versions"] == 16


def test_same_evidence_rereview_preserves_prior_sentences(rows):
    sample = [r for r in rows if (r[0]["batch"], r[0]["case"]) == ("deep07", "S1")]
    assert study["analysis"](sample)["revisions"] == {
        "comparable": 1, "more": 1, "fewer": 0, "same": 0,
        "repeat_pairs": 2, "unchanged_endpoints": 2, "newly_flagged_unchanged": 2,
    }
    sample = [r for r in rows if r[0]["batch"] == "load01"]
    assert study["analysis"](sample)["pair_sources"] == {"fixed-fixed": 2, "prose-prose": 5}


def test_synthetic_diversity_excludes_date_labels_and_repeated_versions(rows):
    # The 20 distinct questions represented include AUTO and omit B3.
    report = study["analysis"](rows)
    assert report["by_distinct_days"] == {
        2: {"cases": 9, "versions": 50, "reviewed": 40, "repeat_versions": 35,
            "body_repeats": 103, "body_sentences": 1633},
        3: {"cases": 7, "versions": 33, "reviewed": 27, "repeat_versions": 23,
            "body_repeats": 80, "body_sentences": 1123},
        4: {"cases": 3, "versions": 24, "reviewed": 20, "repeat_versions": 16,
            "body_repeats": 45, "body_sentences": 800},
        6: {"cases": 1, "versions": 3, "reviewed": 2, "repeat_versions": 1,
            "body_repeats": 8, "body_sentences": 92},
    }
    assert report["totals"] == {"cases": 20, "versions": 110, "reviewed": 89,
                                "repeat_versions": 75, "body_sentences": 3648, "body_repeats": 236}


def test_no_duplicate_version_or_wrong_repair_order(rows):
    m3 = [r for r in rows if (r[0]["batch"], r[0]["case"]) == ("load01", "M3")]
    for wrong in (m3[::-1], m3 + m3[-1:]):
        with pytest.raises(ValueError):
            study["analysis"](wrong)
