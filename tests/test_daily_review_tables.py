"""The Column reviewer can recover the entire for_editor payload from JSON."""
import json

import pytest

from quantpact import daily_composition as writing
from quantpact.daily_article import critique_material
from quantpact.daily_review_pack import for_editor, unpack
from quantpact.daily_review_tables import compact, expand
from test_daily_article import _editor_policy, sample
from test_daily_column import payload
from test_daily_images import _edition


def _wire(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _round_trip(editor):
    before = _wire(editor)
    result = compact(editor)
    assert _wire(editor) == before
    encoded = _wire(result)
    assert _wire(expand(json.loads(encoded))) == before
    for key in editor.keys() - {"facts", "evidence_index", "calculations", "charts"}:
        assert result[key] == editor[key]
    return result


@pytest.mark.parametrize("recipe", ["volume_breadth", "turnover_concentration", "ma20_breadth",
                                    "indicator_explainer", "board_rank", "breadth_streak"])
def test_recipes_keep_exact_evidence_and_readings(tmp_path, recipe):
    evidence = sample()[1] if recipe == "turnover_concentration" else _edition(recipe)[1]
    prose = writing.parse_prose(payload())
    article = writing.compose(evidence, writing.editorial_outline(evidence), prose)
    review = critique_material(article, evidence, _editor_policy(tmp_path, evidence.issue.account_alias))
    review["series_count"] = {k: len(ids) for k, ids in review["plots"].items()}
    editor = for_editor(review)
    result = _round_trip(editor)
    assert _wire(unpack(expand(result))) == _wire(review)
    if recipe == "volume_breadth":
        assert len(_wire(result["facts"])) < .45 * len(_wire(editor["facts"]))
        assert len(_wire(result["calculations"])) < .45 * len(_wire(editor["calculations"]))
        table = next(t for t in result["facts"]["tables"] if t.get("id") == "common_prior_cash")
        assert table["suffix"] == "comparison"
        assert result["facts"]["dates"][table["as_of"]][1] == "2025-01-01"
        assert result["facts"]["dates"][table["comparison"]][1] == "2025-01-02"


def _sample():
    dates = ["2026-04-13", "2026-03-27", "2026-03-30", "2026-03-31", "2026-04-02",
             "2026-04-03", "2026-04-07", "2026-04-08", "2026-04-10"]
    ids = ["up_share"] + [f"up_share_{d}" for d in dates[1:]]
    facts = [dict(id=key, value="0.0000000000000000000000001", as_of=d, numerator="1",
                  denominator="1000000000000000000000000000", scope="共同样本", comparison=None)
             for key, d in zip(ids, dates, strict=True)]
    facts[-1]["numerator"] = "2"
    ordered = ids[1:7] + ["gap"] + ids[-1:-3:-1] + [ids[0], ids[0]]
    return for_editor({"facts": facts, "charts": {"daily": ordered, "last": ids[:2]},
                       "references": {"read:up_share": "末期"}, "fields": {}, "display": {"starts": {}},
                       "calculations": {"context": {"refs": ids + ["contrast"], "text": "保留"}},
                       "evidence_index": [{"fact_ids": ordered, "check_ids": [], "boundary": "逐日"}]})


def test_equal_runs_are_explicit_and_gaps_break_ordered_references():
    result = _round_trip(_sample())
    table = result["facts"]["tables"][0]
    assert table["columns"] == ["row", "value", "numerator", "denominator"]
    assert [row[0] for row in table["rows"]] == [[1, 8], 9]
    assert result["charts"] == {"daily": [[2, 7], "gap", 9, 8, 1, 1], "last": [1, 2]}
    assert result["evidence_index"][0]["fact_ids"] == result["charts"]["daily"]
    assert result["calculations"]["context"]["refs"] == [[1, 9], "contrast"]


@pytest.mark.parametrize("conflict", ["duplicate", "row", "column", "reference", "range"])
def test_refuse_conflicts(conflict):
    editor = _sample()
    table = editor["facts"]["tables"][0]
    if conflict == "duplicate":
        table["rows"][1][1] = "up_share"
    elif conflict == "row":
        table["rows"][1][0] = 1
    elif conflict == "column":
        table["shared"]["value"] = "1"
    elif conflict == "reference":
        editor["references"]["read:up_share"][0] = 2
    else:
        editor["charts"]["daily"][0]["to"] = 10
    with pytest.raises(ValueError):
        compact(editor)


def test_reject_misaligned_and_overlapping_ranges():
    result = compact(_sample())
    table = result["facts"]["tables"][0]
    table["rows"][0][0][1] += 1
    with pytest.raises(ValueError):
        expand(result)
    table["rows"][0][0][1] -= 1
    result["facts"]["dates"][table["as_of"]].pop()
    with pytest.raises(ValueError):
        expand(result)


def test_unfamiliar_schema_does_not_change_values_or_require_id_first():
    facts = [dict(value=1, id="a", as_of="2026-04-14"),
             dict(value=True, id="b", as_of="2026-04-15"),
             dict(value=None, id="c", as_of="2026-04-16")]
    editor = for_editor({"facts": facts, "charts": {"line": ["c", "a", "b"]}})
    assert _round_trip(editor)["facts"]["tables"] == editor["facts"]["tables"]


@pytest.mark.parametrize("corruption", ["cols", "axis", "range"])
def test_reject_corrupt_series(corruption):
    result = compact(_sample())
    table = result["facts"]["tables"][0]
    if corruption == "cols":
        table["columns"][1] = "row"
    elif corruption == "axis":
        result["facts"]["dates"][table["as_of"]][3] = None
    else:
        result["charts"]["daily"][0].append(9)
    with pytest.raises(ValueError):
        expand(result)
