from pathlib import Path
import runpy


def test_all_131_reconstructed_reviews_keep_original_addresses_and_recheck_chart_data():
    report = runpy.run_path(str(Path(__file__).resolve().parents[1]/"evaluations/r29/regression/checked.py"))["audit"]()
    assert report["counts"] == dict(batches=21, manuscripts=92, versions=131, objections=517, pairs=204,
                                    partial_facts_only=2, invalid_location=2, missing=23, valid=106,
                                    duplicate_review_inputs=0)
    assert report["checks"] == dict(panels=393, desks=262, unusable=25, locations=684, reviewed=106)
