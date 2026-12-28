"""Verify the evidence table against the complete, pre-transport critique material."""
import json

import pytest

from quantpact import daily_composition as writing
from quantpact.daily_article import critique_material
from test_daily_article import _editor_policy, sample
from daily_support import COPY
from test_daily_images import _edition


def _wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _round_trip(material):
    from quantpact.daily_review_pack import pack, unpack

    before = _wire(material)
    packed = pack(material)
    assert _wire(material) == before
    for key in material.keys() - {"facts", "charts", "evidence_index"}:
        assert packed[key] == material[key]
    assert _wire(unpack(json.loads(_wire(packed)))) == before
    return packed


@pytest.mark.parametrize("recipe", ["volume_breadth", "turnover_concentration", "ma20_breadth",
                                    "indicator_explainer", "board_rank", "breadth_streak"])
def test_all_recipes_keep_exact_values_and_chart_order(tmp_path, recipe):
    evidence = sample()[1] if recipe == "turnover_concentration" else _edition(recipe)[1]
    prose = writing.parse_prose(COPY)
    article = writing.compose(evidence, writing.editorial_outline(evidence), prose)
    policy = _editor_policy(tmp_path, evidence.issue.account_alias)
    review = critique_material(article, evidence, policy)
    review["editable"] = writing.editable(evidence, prose, source=article)
    review["series_count"] = {key: len(ids) for key, ids in review["plots"].items()}
    packed = _round_trip(review)
    assert len(_wire(packed["facts"])) < .65 * len(_wire(review["facts"]))
    ids = [row[table["columns"].index("id")] for table in packed["facts"]["tables"] for row in table["rows"]]
    assert ids == [fact["id"] for fact in review["facts"]]
    if recipe == "volume_breadth":
        for name in ("charts", "evidence_index", "facts"):
            assert len(_wire(packed[name])) < .5 * len(_wire(review[name]))
        # The prior amount belongs to the earlier observation even though its id carries the later date.
        prior = next(f for f in review["facts"] if f["id"] == "common_prior_cash_2025-01-02")
        assert prior["as_of"] == "2025-01-01" and prior["comparison"] == "2025-01-02"


def test_legacy_review_without_editable_keeps_original_captions_and_missing_points(tmp_path):
    from quantpact.daily_evidence import evidence_digest
    from test_daily_recipes import example
    from test_daily_story import DAYS, proof

    article, _ = sample()
    days = example()
    days[DAYS[7]] = {"600234.SH": ["10", "10", "1"]}
    evidence = proof("turnover_concentration", days)
    article = article.model_copy(update={"evidence_digest": evidence_digest(evidence)})
    review = critique_material(article, evidence, _editor_policy(tmp_path, evidence.issue.account_alias))
    packed = _round_trip(review)
    assert packed["display"]["caption_refs"]["chart.past.caption"] == ["common_net"]
    assert "editable" not in packed
    gaps = [key for key in packed["charts"]["historical_net"] if isinstance(key, str)]
    assert gaps == ["common_net_" + day for day in DAYS[7:9]]
    assert not set(gaps).intersection(f["id"] for f in review["facts"])


def test_sparse_rows_and_interleaved_references_do_not_create_dates_or_fill_gaps():
    ids = [f"metric_2026-03-{day:02}" for day in (1, 3, 4, 7, 8, 9, 10, 11, 19, 24)]
    facts = [dict(id=key, value="0.0000000000000000000000001", unit="%", scale=2,
                  scope="共同样本", numerator="0", denominator="7", comparison=None, status="verified")
             for key in ids]
    facts[1].update(value=None, status="missing", numerator=None, denominator=None)
    facts[2].update(scale=0, scope="全样本", unit="只", value="0", denominator="8")
    facts[3].pop("comparison")
    facts[4].update(comparison="2026-03-07", extra={"values": ["1", 1]})
    facts[5].update(comparison="2026-03-07", extra={"values": ["1", True]})
    sequence = ids[:6] + ["absent"] + ids[9:5:-1] + [ids[2]]
    review = {"facts": facts, "charts": {"line": sequence, "short": ids[:2]},
              "evidence_index": [{"fact_ids": sequence, "check_ids": ["limits"], "boundary": "逐日"}]}
    packed = _round_trip(review)
    assert packed["charts"]["line"] == [{"from": 1, "to": 6}, "absent", 10, 9, 8, 7, 3]
    assert packed["charts"]["short"] == ids[:2]
    assert packed["evidence_index"][0]["fact_ids"] == packed["charts"]["line"]


@pytest.mark.parametrize("material", [{"plots": {}}, {"facts": []}, {"facts": [{"id": "a", "value": None}]}])
def test_minimal_material_round_trips(material):
    _round_trip(material)
