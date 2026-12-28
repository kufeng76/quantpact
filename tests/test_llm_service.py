import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from quantpact.model import Intent, LLMService, ModelUnavailable, _sdk

CTX = SimpleNamespace(selected="2026-12-16", metric="up", digest="private-batch")
CLOUD = """llm:
  default: hosted
  allow_cloud: true
  models:
    local:
      model: ollama_chat/other:7b
    hosted:
      model: deepseek/deepseek-flash
      api_key_env: TEST_LLM_KEY
"""


@pytest.fixture
def config(tmp_path, monkeypatch):
    path = tmp_path / "models.yaml"
    path.write_text(CLOUD)
    monkeypatch.setenv("QUANTPACT_LLM_CONFIG", str(path))
    monkeypatch.setenv("TEST_LLM_KEY", "fake-test-key")
    monkeypatch.delenv("QUANTPACT_OFFLINE", raising=False)
    return path


def response(content, reason="stop"):
    return SimpleNamespace(choices=[SimpleNamespace(
        finish_reason=reason, message=SimpleNamespace(content=content))])


def test_switch_to_cloud_and_limit_payload(config, monkeypatch):
    mock = AsyncMock(return_value=response('{"intent":"up","date_ref":"anchor","window":1}'))
    monkeypatch.setattr("quantpact.model._completion", mock)
    model = LLMService()
    assert asyncio.run(model.available()) and model.cloud
    mock.assert_not_called()
    assert asyncio.run(model.classify("涨了几家？", CTX)) == Intent(intent="up")
    kwargs = mock.call_args.kwargs
    assert kwargs["model"] == "deepseek/deepseek-flash"
    assert kwargs["api_key"] == "fake-test-key"
    assert kwargs["response_format"] == {"type": "json_object"}
    assert json.loads(kwargs["messages"][1]["content"]) == {
        "year": "2026", "previous_metric": "up", "question": "涨了几家？"}
    assert "private-batch" not in str(kwargs["messages"])
    assert "num_ctx" not in kwargs and "think" not in kwargs


@pytest.mark.parametrize("replace", [
    ("allow_cloud: true", "allow_cloud: false"),
    ("default: hosted", "default: missing"),
    ("allow_cloud: true", "auto_fallback: true"),
    ("deepseek/deepseek-flash", "unrecognized/name"),
    ("api_key_env: TEST_LLM_KEY", "api_key: fake-test-key"),
    ("other:7b", "other:cloud"),
    ("other:7b", "other:7b\n      api_base: https://remote.invalid"),
])
def test_fail_closed_for_bad_config(config, replace):
    config.write_text(CLOUD.replace(*replace))
    with pytest.raises(ValueError, match="QUANTPACT_LLM_CONFIG") as error:
        LLMService()
    assert "fake-test-key" not in str(error.value)


@pytest.mark.parametrize("offline", [True, False])
def test_no_key_or_offline_never_calls_sdk(config, monkeypatch, offline):
    if offline:
        monkeypatch.setenv("QUANTPACT_OFFLINE", "1")
    else:
        monkeypatch.delenv("TEST_LLM_KEY")
    mock = AsyncMock()
    monkeypatch.setattr("quantpact.model._completion", mock)
    model = LLMService()
    assert not asyncio.run(model.available())
    with pytest.raises(ModelUnavailable):
        asyncio.run(model.classify("上涨几只？", CTX))
    mock.assert_not_called()


def test_local_request_uses_ollama_and_never_falls_back(config):
    config.write_text(CLOUD.replace("default: hosted", "default: local"))
    seen = []
    def request(req):
        seen.append(str(req.url))
        assert b"fake-test-key" not in req.content
        if req.method == "GET":
            return httpx.Response(200, json={"models": [{"name": "other:7b"}]})
        body = json.loads(req.content)
        assert body["model"] == "other:7b" and body["think"] is False
        assert body["options"]["num_ctx"] == 4096
        return httpx.Response(200, json={"done": False, "message": {
            "content": '{"intent":"up","date_ref":"anchor","window":1}'}})
    model = LLMService(transport=httpx.MockTransport(request))
    assert asyncio.run(model.available()) and not model.cloud
    # Keep cold SDK imports outside the request timeout in transport tests.
    _sdk()
    with pytest.raises(ModelUnavailable):
        asyncio.run(model.classify("涨了几家？", CTX))
    assert seen == ["http://127.0.0.1:11434/api/tags", "http://127.0.0.1:11434/api/chat"]


@pytest.mark.parametrize("result", [
    response('{"intent":"up"}'), response('{"intent":"up","date_ref":"anchor","window":1}', "length"),
    response('{"intent":"up","date_ref":"anchor","window":true}'),
    RuntimeError("fake-test-key"),
])
def test_cloud_failure_is_sanitized_without_retry(config, monkeypatch, result):
    mock = AsyncMock(side_effect=[result])
    monkeypatch.setattr("quantpact.model._completion", mock)
    with pytest.raises(ModelUnavailable) as error:
        asyncio.run(LLMService().classify("涨了几家？", CTX))
    assert "fake-test-key" not in str(error.value)
    mock.assert_awaited_once()


def test_research_uses_selected_model(config, tmp_path, monkeypatch):
    from quantpact.research import classify
    mock = AsyncMock(return_value=response('{"intent":"up","date_ref":"anchor","window":1}'))
    monkeypatch.setattr("quantpact.model._completion", mock)

    async def run():
        mock.assert_not_called()
        assert await classify("上涨占比是多少？", {"day": CTX.selected}) == ("overview", "云端模型")
        mock.assert_awaited_once()
    asyncio.run(run())


@pytest.mark.parametrize(("name", "host"), [
    ("deepseek", "api.deepseek.com"),
    ("qwen", "dashscope.aliyuncs.com"),
    ("openai", "api.openai.com"),
])
def test_sample_cloud_profiles_through_real_sdk(config, monkeypatch, name, host):
    """Exercise LiteLLM's provider translation, replacing only the HTTP exchange."""
    from pathlib import Path
    import socket
    import yaml

    data = yaml.safe_load((Path(__file__).parents[1] / "examples/llm.yaml").read_text())
    data["llm"].update(default=name, allow_cloud=True)
    config.write_text(yaml.safe_dump(data))
    profile = data["llm"]["models"][name]
    monkeypatch.setenv(profile["api_key_env"], "fake-test-key")
    for key in ("OPENAI_BASE_URL", "OPENAI_API_BASE", "DASHSCOPE_API_BASE", "DEEPSEEK_API_BASE"):
        monkeypatch.setenv(key, "https://unrelated.invalid/v1")
    monkeypatch.setenv("DISABLE_AIOHTTP_TRANSPORT", "True")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: pytest.fail("unexpected network"))
    requests = []

    async def send(client, request, **kwargs):
        requests.append(request)
        return httpx.Response(200, request=request, json={
            "id": "chatcmpl-test", "object": "chat.completion", "created": 123456,
            "model": profile["model"].split("/", 1)[1],
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"intent":"up","date_ref":"anchor","window":1}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18}})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    _sdk()
    assert asyncio.run(LLMService().classify("上涨几只？", CTX)) == Intent(intent="up")
    request, = requests
    assert request.url.scheme == "https" and request.url.host == host
    assert request.url.path.endswith("/chat/completions")
    assert request.headers["Authorization"] == "Bearer fake-test-key"
    body = json.loads(request.content)
    assert body["model"] == profile["model"].split("/", 1)[1]
    assert body["response_format"] == {"type": "json_object"}
    assert "fake-test-key" not in str(body) and "private-batch" not in str(body)
    if name == "deepseek":
        assert body["thinking"] == {"type": "disabled"}
