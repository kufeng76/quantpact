import pytest
from test_research import batch
from test_breadth_insights import study
from test_studio import start, saved

from quantpact import editorial, studio_document as article


def test_changing_denominators_choose_membership(tmp_path):
    s = study(batch(tmp_path), "UF" + "F" * 6, "UU" + "F" * 6, "UF" + "U" * 6)
    cards = editorial.plans(s)
    top = cards[0]
    assert top["topic"] == "breadth" and top["angle"] == "composition"
    assert all(key in top["keys"] for key in ["breadth.new_share", "breadth.retention"])
    assert "85.71%" in top["claim"] and "50.00%" in top["claim"]
    assert top["counter"] and top["takeaway"] and top["reason"]


@pytest.mark.parametrize(
    "left,right,angle",
    [
        ("UUFF", "FFUU", "rotation"),
        ("UUUU", "UUUU", "steady"),
        ("FFFF", "UUUU", "empty"),
        ("UUUU", "FFFF", "empty"),
        ("FFFF", "FFFF", "empty"),
    ],
)
def test_match_question_to_observations(tmp_path, left, right, angle):
    s = study(batch(tmp_path), left, right)
    card = next(c for c in editorial.plans(s) if c["topic"] == "breadth")
    assert card["angle"] == angle
    assert not any(s["facts"][k].reason for k in card["keys"])
    if angle == "empty":
        assert "无法" in card["counter"]


@pytest.mark.parametrize("topic", ["breadth", "volume", "board", "history"])
def test_desk_separates_proposals_article_and_audit(tmp_path, topic):
    _, call, seed = start(tmp_path, topic)
    assert len(seed["plans"]) == 4
    assert seed["doc"]["blocks"][0]["role"] == "intro"
    assert len(set(seed["titles"])) >= 3
    assert seed["doc"]["title"] == seed["titles"][0]
    for title in seed["titles"]:
        assert not article.MANUAL.search(article.TOKEN.sub("", title))
        assert all(k in seed["refs"] for k in article.TOKEN.findall(title))
    args = saved(call, seed)
    proof = call("preview", **args).json()
    assert not proof["pending"]
    assert "数据说明" in proof["reader"]
    assert "推荐理由" not in proof["reader"] and "推荐理由" in proof["editor"]
    assert "本稿引用" in proof["audit"] and "本稿引用" not in proof["editor"]
    assert call("open", **args).json()["current"] == seed["doc"]


@pytest.mark.parametrize(
    "patterns,expected,forbidden",
    [
        (("FFF", "FFF"), "两期都没有股票收涨", "0.00%"),
        (("FFF", "UUU"), "上期没有收涨股", "续涨率为0"),
        (("UUF", "FFU"), "找不到重合", "两种答案"),
        (("UFFF", "UUFF", "UFUU"), "连涨组这次领先", "落袋为安"),
        (("UFF", "UUU", "FUF"), "两组没能续涨的股票", "两组续涨率相同"),
        (("UUFF", "UUUU", "UFUF"), "两组续涨率相同", "这次领先"),
        (("UUFF", "UUUU", "U.F."), "可能改变排序", "这次领先"),
        (("FFFFFFFFFFUUUUUUUUUU", "U" * 20, "U" * 19 + "F"), "刚转涨组这次领先", "连涨组这次领先"),
    ],
)
def test_reader_uses_available_evidence(tmp_path, patterns, expected, forbidden):
    from test_breadth_insights import rows
    from quantpact import market, research_context as rc

    data = batch(tmp_path)
    del data["digest"]
    for day, pattern in zip(sorted(data["days"]), patterns):
        data["days"][day] = rows(pattern)
    data = market.publish(tmp_path, data)
    s, item = rc.context(tmp_path, dict(day=day, digest=data["digest"], topic="breadth", format="issue15"))
    seed = article.basis(s, item, {})
    p = article.render(seed["doc"], seed, day)
    assert not p["pending"]
    assert expected in p["reader"] and forbidden not in p["reader"]
    assert "date.2" in p["used"] and p["used"]["date.2"]["display"] < day
    if "这次领先" in expected:
        assert "cohort.gap" in p["used"] and "cohort.distance" in p["used"]
        assert "cohort.new.rate" in p["used"]
        assert "行业" in p["reader"]
    if len(patterns[0]) == 20:
        assert seed["plan"]["angle"] == "continuation"


def test_local_choice_only_uses_available_plans(tmp_path, monkeypatch):
    import json
    import httpx
    from quantpact import model_settings
    from quantpact.llm_config import Profile, ENDPOINT
    from quantpact.model import LLMService

    monkeypatch.delenv("QUANTPACT_OFFLINE", raising=False)
    calls = []
    answer = ["volume"]
    tag = {"name": "test:small"}

    def send(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [tag]})
        assert str(request.url) == ENDPOINT + "/api/chat"
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json=dict(
                model=tag["name"],
                done=True,
                done_reason="stop",
                message=dict(content=json.dumps(dict(suggestions=answer))),
            ),
        )

    model = LLMService(httpx.MockTransport(send), profile=Profile(model="ollama_chat/test:small"))
    monkeypatch.setattr(model_settings.WorkbenchModels, "service", lambda *a: model)
    _, call, seed = start(tmp_path)
    assert call("choose").status_code == 409
    assert call("choose", model_id="other").status_code == 409
    assert call("choose", model_id=model.name, digest="old").status_code == 409
    assert not calls
    result = call("choose", model_id=model.name, plans=["secret"], text="private", memo="private")
    assert result.json() == dict(topic="volume")
    submitted = json.loads(calls[0]["messages"][1]["content"])
    assert submitted == [
        {k: p[k] for k in ("topic", "question", "claim", "counter", "takeaway")} for p in seed["plans"]
    ]
    for answer in (["unknown"], ["volume", "board"], "volume", []):
        assert call("choose", model_id=model.name).status_code == 422
    tag["remote_model"] = "away"
    assert call("choose", model_id=model.name).status_code == 422
    assert len(calls) == 5


def test_reversal_appears_in_lead(tmp_path):
    s = study(batch(tmp_path), "UFFFUUUU", "UUFF....")
    plan = next(p for p in editorial.plans(s) if p["topic"] == "breadth")
    assert "相反" in plan["claim"]
    from quantpact.editorial_draft import compose

    titles, blocks = compose(s, plan, {})
    assert "固定" in titles[0]
    assert "相反" in blocks[1]["text"]
    assert "{{common2}}" in blocks[1]["text"]
