"""The editor can address the entire visible draft in one independent request."""
import json

import pytest

from quantpact import daily_article as a, daily_composition as c
from quantpact.daily_host import _prompt
from quantpact.daily_overlap import review_bounds, writer_note
from quantpact.daily_review_pack import unpack
from test_daily_article import _editor_policy
from daily_support import COPY
from test_daily_images import _edition
from test_daily_story import proof


@pytest.mark.parametrize("recipe", c._PLANS)
def test_both_reviews_are_self_contained_and_use_current_positions(tmp_path, recipe):
    e = _edition(recipe)[1] if recipe == "board_rank" else proof(recipe)
    policy = _editor_policy(tmp_path, e.issue.account_alias)
    for initial in (True, False):
        lead = "本期需要核对哪些样本？" + ("两端有没有区别？" if initial else "")
        prose = c.parse_prose(COPY | {"lead": lead})
        article = c.compose(e, c.editorial_outline(e), prose)
        material = a.critique_material(article, e, policy)
        if initial:
            material.update(editable=c.editable(e, prose), slot_room=c.slot_room(prose))
        instructions, wire = _prompt("critique", material).rsplit("\n", 1)
        review = unpack(json.loads(wire))
        assert review["bounds"] == review_bounds(e)
        assert ("交集家数" in review["bounds"]) == (recipe not in ("turnover_concentration", "board_rank"))
        assert review["fields"] == {k: a.resolve_text(s, e) for k, s in a._fields(article)}
        starts = review["display"]["starts"]
        for key, expanded in review["fields"].items():
            sentences = [match[0] for match in a.reader_sentences(expanded)]
            if len(sentences) < 2:
                assert key not in starts
            else:
                assert starts[key] == [s[:5] for s in sentences]
        assert ("两端有没有区别？" in wire) == initial
        assert ("slot_room" in wire and "slot_room" in instructions) == initial
        assert "所有异议" in instructions and "原文" in instructions
        if initial:
            slots = {loc["slot"] for row in material["editable"].values() for loc in row}
            assert set(review["slot_room"]) == slots
            assert review["slot_room"]["lead"] == 200 - len(lead)
            assert review["slot_room"]["alternatives.1"] == 40 - len(COPY["alternatives"][0])
            assert review["slot_room"]["comparison.2"] == 250 - len(COPY["comparison"][1])
        else:
            assert "editable" not in wire and "slot_room" not in wire + instructions
        assert e.issue.batch_digest not in wire


@pytest.mark.parametrize("recipe", ["volume_breadth", "ma20_breadth", "indicator_explainer", "breadth_streak"])
def test_writer_uses_qualitative_scope_but_not_review_material(tmp_path, recipe):
    from quantpact.daily_policy import DailyPolicy

    e = proof(recipe)
    policy = DailyPolicy(tmp_path, e.issue.account_alias, None)
    for stage, scope in (("copy", None), ("repair", {"context": {1}})):
        prompt = _prompt(stage, c.writer_material(e, policy, synthetic=True, repair_scope=scope))
        assert writer_note(e) and writer_note(e) in prompt
        assert e.issue.as_of not in prompt and e.issue.batch_digest not in prompt
        assert all(key not in prompt for key in ("slot_room", "bounds", "editable", "checks", "copy_digest"))
        assert "局限只写一句" in prompt


def test_replay_keeps_natural_overlapping_claims_but_blocks_operating_instructions():
    from test_daily_story import A, DAYS

    e = proof("ma20_breadth", {d: {A: [10, 10, 1]} for d in DAYS})
    outline = c.editorial_outline(e)
    p = c.parse_prose(COPY | {"caution": "站上组与收涨组没有交集。"})
    before = c.compose(e, outline, p)
    assert c.compose(e, outline, p, source=before) == before
    for instruction in ("交集核算仅供判断条件是否适用。", "若任务含假设，先分清实际与假设，不要直接抄结论。",
                        "资格与站上分段谈，区分可能归类和确有收涨者。"):
        with pytest.raises(c.WriterError):
            c.compose(e, outline, c.parse_prose(COPY | {"caution": instruction}))
