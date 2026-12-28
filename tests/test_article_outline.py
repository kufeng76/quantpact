import asyncio
from copy import deepcopy
import pytest
from test_research import batch
from quantpact.market import analyze
from quantpact.stories import rank_updates
from quantpact.outline import build_outline, suggest
from quantpact.market_editorial import compose_series


def sample(tmp_path):
    d = batch(tmp_path)
    for i, k in enumerate(sorted(d["days"])):
        d["days"][k]["600001.SH"][0] = 11 if i % 2 == 0 else 9
    s = analyze(d)
    return s["facts"], rank_updates(s, s["depth"]["prior"], [])


def test_refs_bound_and_rebuilt(tmp_path):
    facts, stories = sample(tmp_path)
    assert len(stories) == 3
    for item in stories:
        out = build_outline(item, facts, "deep")
        ids = {facts[k].fact_id for k in item["keys"]}
        for claim in out["claims"] + [out["chart"]]:
            assert claim["refs"] and set(claim["refs"]) <= ids
        assert len(out["titles"]) == 2 and out["titles"][1].endswith("？")
        full = compose_series(item, facts, {"mode": "deep"})
        assert "## 数据范围与复核" in full["text"] and "按当前批次回算" in full["text"]
        for field in ["title", "summary", "keys", "chart"]:
            bad = deepcopy(item)
            if field == "keys":
                bad[field].pop()
            elif field == "chart":
                bad[field]["caption"] = "方向相反"
            else:
                bad[field] = "资金流入导致上涨"
            with pytest.raises(ValueError):
                build_outline(bad, facts, "deep")
    facts["cohort.new.rate"] = facts["cohort.held.rate"]
    with pytest.raises(ValueError):
        build_outline(next(i for i in stories if i["key"] == "breadth"), facts, "deep")


def test_local_only_choices():
    class Cloud:
        cloud = True
        enabled = True

    assert asyncio.run(suggest(Cloud(), "board", True)) is None


def test_brief_keeps_main_comparison_and_refs_are_specific(tmp_path):
    f, stories = sample(tmp_path)
    item = next(x for x in stories if x["key"] == "breadth")
    result = compose_series(item, f, {"mode": "brief"})
    assert f["cohort.held.rate"].display in result["sections"][0]["text"]
    ordered = compose_series(item, f, {"mode": "deep", "order": "check"})
    assert ordered["sections"][1]["role"] == "check"
    assert f["prior5"].fact_id not in ordered["chart"]["refs"]
    assert f["prior5"].fact_id in ordered["sections"][2]["refs"]
    assert "上期" in next(x for x in stories if x["key"] == "board")["comparison"]
    with pytest.raises(ValueError):
        build_outline(dict(item, day="wrong"), f, "deep")


def test_local_prompt_is_enum_only():
    from types import SimpleNamespace

    class Local:
        enabled = True
        cloud = False

        async def local_tag(self):
            return True

        async def _infer(self, messages, schema):
            self.prompt = messages
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))]
            )

    model = Local()
    model.content = '{"title":"direct","order":"check"}'
    assert asyncio.run(suggest(model, "volume", True))["order"] == "check"
    model.content = '{"title":"direct","order":"check","number":42}'
    assert asyncio.run(suggest(model, "volume", "私人文本")) is None
    assert "私人文本" not in str(model.prompt)
