"""Freeze all original readings, including unusable ones, before the new trial."""
from pathlib import Path
import runpy


def test_151_original_versions_and_rebuilt_research():
    audit = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/stable.py"))["audit"]
    result = audit()
    assert result["counts"] == dict(batches=23, manuscripts=102, versions=151, objections=558, pairs=210,
                                    partial_facts_only=3, invalid_location=2, missing=25, valid=124,
                                    duplicate_review_inputs=0)
    assert result["checks"] == dict(desks=302, historical_charts=453, historical_sentences=8787,
                                    locations=731, paired=210, rebuilt=151, renewed=2841,
                                    research_sentences=1482, reviewed=124, same_field=169, unusable=27)
    assert result["transitions"] == dict(comparable=43, former_partners=7, neither=2167, unchanged=2263,
                                         newly_flagged=94, no_longer_flagged=2, pairs_with_new_flags=39)
    assert result["new_codes"]["repeat"] == 52
