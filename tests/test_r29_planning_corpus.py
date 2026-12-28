"""Freeze the pretrial denominator, including missing readings and unlocatable issues."""
from pathlib import Path
import runpy


def test_141_original_reviews_and_new_content_plans():
    audit = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/planning.py"))["audit"]
    result = audit()
    assert result["counts"] == dict(batches=22, manuscripts=98, versions=141, objections=542, pairs=207,
                                    partial_facts_only=2, invalid_location=2, missing=23, valid=116,
                                    duplicate_review_inputs=0)
    assert result["checks"] == dict(historical_panels=423, planned_panels=423, addresses=712,
                                    reviewed=116, unusable=25, flow=26, rebuilt=141)
    assert result["historical_phrases"] == dict(relative_pair=15, ambiguous_state=1, aggregate=1,
                                                no_next=6, causal_question=8)
    assert result["located_issues"]["repeat"] == 274
    assert sum(result["located_issues"].values()) == 505
