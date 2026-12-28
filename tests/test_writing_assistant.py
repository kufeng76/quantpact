import asyncio
import json

import httpx
import pytest

from quantpact.llm_config import ENDPOINT, Profile
from quantpact.model import LLMService
from quantpact.writing_assistant import suggest


@pytest.fixture
def local(monkeypatch):
    monkeypatch.delenv("QUANTPACT_OFFLINE", raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "https://elsewhere.invalid")
    profile = Profile(model="ollama_chat/test:small")
    requests = []
    tag = {"name": "test:small"}
    answer = {"model": "test:small", "done": True, "done_reason": "stop", "message": {}}

    def send(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"models": [tag]})
        return httpx.Response(200, json=answer)

    model = LLMService(
        httpx.MockTransport(send), profile=profile, api_key="private-key"
    )

    def run(action, text, replies):
        answer["message"]["content"] = json.dumps({"suggestions": replies})
        return asyncio.run(suggest(model, action, text))

    return run, requests, tag, answer


@pytest.mark.parametrize("action", ["rewrite", "intro", "ending", "shorten"])
def test_only_selected_text_reaches_loopback(local, action):
    run, requests, _, _ = local
    text = "从本期的情况来看，上涨家数增加 {{net.主板}}。"
    candidate = "本期上涨家数增加 {{net.主板}}。"
    result = run(action, text, [candidate])
    assert result == dict(suggestions=[candidate], action=action, can_apply=True)
    assert [str(r.url) for r in requests] == [
        ENDPOINT + "/api/tags",
        ENDPOINT + "/api/chat",
    ]
    request = requests[-1]
    assert (
        "authorization" not in request.headers and b"private-key" not in request.content
    )
    payload = json.loads(request.content)
    assert payload["model"] == "test:small" and payload["stream"] is False
    assert payload["messages"][1:] == [{"role": "user", "content": text}]


def test_title_choices_and_read_only_logic_review(local):
    run, *_ = local
    titles = ["成交额增加的背后", "成交额增加，如何解读？"]
    result = run("title", "成交额增加", [*titles, "成交额减少"])
    assert result["suggestions"] == titles
    result = run("check", "样本变化导致结果变化。", ["因果"])
    assert result["can_apply"] is False and "因果" in result["suggestions"][0]
    with pytest.raises(ValueError):
        run("check", "样本变化。", ["建议买入。"])


@pytest.mark.parametrize(
    "candidate",
    [
        "上涨家数减少 {{net}}，占比为 5%。",
        "上涨家数未增加 {{net}}，占比为 5%。",
        "上涨家数增加 {{delta}}，占比为 5%。",
        "上涨家数增加，占比为 5%。",
        "上涨家数增加 {{net}}，占比为 -5%。",
        "上涨家数增加 {{net}}，占比为 6%。",
        "上涨家数增加 {{net}}，占比为 5 个百分点。",
        "上涨家数增加 {{net}}，占比为 5%，多出三家。",
        "上涨家数增加 {{net}}，占比为 5%，建议买入。",
        "上涨家数增加 {{net}}，占比为 5%。<script>",
        "上涨家数增加 {{net}}，占比为 5%。{{x",
        "上涨家数增加 {{net}}，占比为 5%。\u202e",
    ],
)
def test_unsafe_changes_are_never_candidates(local, candidate):
    with pytest.raises(ValueError):
        local[0]("rewrite", "上涨家数增加 {{net}}，占比 5%。", [candidate])


@pytest.mark.parametrize(
    "source,candidate",
    [
        ("{{up}}上涨，{{down}}下跌。", "{{down}}上涨，{{up}}下跌。"),
        ("今日上涨 {{n}}。", "今日上涨 {{n}}{{n}}。"),
        ("低于此前水平。", "高于此前水平。"),
        ("成交额增加，上涨家数减少。", "上涨家数增加，成交额减少。"),
        ("并不能据此判断。", "据此判断。"),
        ("上涨 {{n}} 家。", "本期上涨 {{n}} 倍。"),
        ("涉及三家。", "涉及三倍。"),
        ("金额为 1 2。", "金额为 12。"),
        ("占比为 5%。", "占比为 ５％。"),
        ("本周表现如何？", "本周表现反弹。"),
        ("市场保持平稳。", "市场保持平稳，将迎来牛市。"),
        ("收红家数变化。", "收绿家数有变化。"),
        ("投资者需了解样本。", "投资者应立即买进。"),
    ],
)
def test_order_repetition_and_direction(local, source, candidate):
    with pytest.raises(ValueError):
        local[0]("rewrite", source, [candidate])


@pytest.mark.parametrize(
    "action,text",
    [
        ("other", "段落"),
        ([], "段落"),
        ("title", "  "),
        ("intro", "字" * 1201),
        ("check", "API_KEY=synthetic"),
        ("intro", "Bearer synthetic-token"),
        ("ending", "缺少 {{net}"),
        ("rewrite", "段落\x00"),
        ("rewrite", {"other": "private"}),
    ],
)
def test_invalid_selection_precedes_model_access(local, action, text):
    with pytest.raises(ValueError):
        local[0](action, text, [])
    assert not local[1]


def test_never_contact_cloud_offline_or_remote_alias(local, monkeypatch):
    run, requests, tag, _ = local
    cloud = LLMService(
        profile=Profile(model="openai/example", api_key_env="EXAMPLE_KEY"),
        key_reader=lambda: pytest.fail("credential read"),
        transport=httpx.MockTransport(lambda r: pytest.fail("cloud request")),
    )
    with pytest.raises(ValueError):
        asyncio.run(suggest(cloud, "title", "选文"))
    monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
    with pytest.raises(ValueError):
        run("title", "选文", [])
    assert not requests
    monkeypatch.delenv("QUANTPACT_OFFLINE")
    for key, value in (
        ("remote_host", "remote"),
        ("remote_model", "remote"),
        ("name", "other"),
    ):
        tag[key] = value
        with pytest.raises(ValueError):
            run("title", "选文", [])
        del tag[key]
    assert [req.method for req in requests] == ["GET"] * 3


@pytest.mark.parametrize(
    "bad", [{"done": False}, {"done_reason": "length"}, {"error": "private-key"}]
)
def test_failed_or_incomplete_response_is_sanitized(local, bad):
    run, requests, _, answer = local
    answer.update(bad)
    with pytest.raises(ValueError) as exc:
        run("intro", "选文", ["修改选文"])
    assert "private-key" not in str(exc.value) and "选文" not in str(exc.value)
    assert len(requests) == 2


@pytest.mark.parametrize(
    "action,candidate",
    [
        ("title", "字" * 81),
        ("title", "标题\n尾行"),
        ("ending", "字" * 601),
        ("intro", "字" * 601),
        ("shorten", "这段字数增加了"),
        ("shorten", "改稿"),
        ("intro", "原文"),
        ("rewrite", 45),
        ("rewrite", "  "),
    ],
)
def test_malformed_unchanged_or_too_long(local, action, candidate):
    with pytest.raises(ValueError):
        local[0](action, "原文", [candidate])


@pytest.mark.parametrize("stage", ["discovery", "completion"])
def test_disable_mid_request_discards_result(monkeypatch, stage):
    monkeypatch.delenv("QUANTPACT_OFFLINE", raising=False)
    seen = []

    def send(request):
        seen.append(request.method)
        if request.method == "GET":
            if stage == "discovery":
                monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
            return httpx.Response(200, json={"models": [{"name": "test:small"}]})
        monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
        return httpx.Response(
            200,
            json={
                "model": "test:small",
                "done": True,
                "done_reason": "stop",
                "message": {"content": json.dumps({"suggestions": ["修改选文"]})},
            },
        )

    service = LLMService(
        httpx.MockTransport(send), profile=Profile(model="ollama_chat/test:small")
    )
    with pytest.raises(ValueError):
        asyncio.run(suggest(service, "rewrite", "选文"))
    assert seen == (["GET"] if stage == "discovery" else ["GET", "POST"])


def test_wrong_response_model(local):
    run, _, _, answer = local
    answer["model"] = "another:tag"
    with pytest.raises(ValueError):
        run("intro", "选文", ["修改选文"])


def test_one_review_cannot_both_warn_and_clear(local):
    result = local[0]("check", "样本观察。", ["范围", "无明显问题"])
    assert len(result["suggestions"]) == 1 and "范围" in result["suggestions"][0]
