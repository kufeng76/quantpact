import asyncio
import json
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from quantpact import model_settings as settings
from test_research import batch
from quantpact.quotes import create_app as quotes_app

BASE = "http://127.0.0.1"
KEY = "fake-test-key-only"


class FakeVault:
    def __init__(self):
        self.items = {}

    def get_password(self, service, provider):
        return self.items.get((service, provider))

    def set_password(self, service, provider, key):
        self.items[service, provider] = key

    def delete_password(self, service, provider):
        del self.items[service, provider]


@pytest.fixture
def sandbox(monkeypatch):
    for name in ("QUANTPACT_OFFLINE", "DEEPSEEK_API_KEY", "OPENAI_API_KEY", "DASHSCOPE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    vault = FakeVault()
    monkeypatch.setattr(settings, "vault", lambda: vault)
    choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(
        content='{"intent":"up","date_ref":"anchor","window":1}'))
    sdk = AsyncMock(return_value=SimpleNamespace(choices=[choice]))
    monkeypatch.setattr("quantpact.model._completion", sdk)
    return vault, sdk


async def open_page(web):
    page = await web.get("/models")
    assert page.status_code == 200 and KEY not in page.text
    assert page.headers["cache-control"] == "no-store"
    web.headers.update({"Origin": BASE, "X-QuantPact": re.search(
        'name="model-token" content="([^"]+)"', page.text)[1]})
    state = json.loads(re.search(r'<script id="settings" type="application/json">(.*?)</script>', page.text)[1])
    return dict(provider="deepseek", name="deepseek-flash", api_key=KEY,
                consent=True, version=state["version"])


def test_switch_test_persist_and_delete(tmp_path, sandbox):
    vault, sdk = sandbox
    data = batch(tmp_path)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=quotes_app(None, market_root=tmp_path)), base_url=BASE) as web:
            req = await open_page(web)
            check = await web.post("/api/models/test", json=req)
            assert check.status_code == 200 and KEY not in check.text
            assert sdk.call_args.kwargs["api_key"] == KEY
            assert not vault.items and not settings.SETTINGS.exists()
            saved = await web.post("/api/models/save", json=req)
            assert saved.json()["active"] == "deepseek" and KEY not in saved.text
            assert KEY not in settings.SETTINGS.read_text()
            assert settings.SETTINGS.stat().st_mode & 0o077 == 0
            assert "deepseek/deepseek-flash" in (await web.get("/")).text
            assert (await web.post("/api/models/save", json=req)).status_code == 409
            html = (await web.get("/")).text
            web.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', html)[1]
            q = dict(day=max(data["days"]), digest=data["digest"], question="上涨几家？", model_id="qwen3.8:27b")
            assert (await web.post("/api/market/ask", json=q)).status_code == 409
            sdk.assert_awaited_once()
            q["model_id"] = "deepseek/deepseek-flash"
            reply = await web.post("/api/market/ask", json=q)
            assert "云端模型" in reply.json()["source"] and KEY not in reply.text
            assert sdk.call_args.kwargs["api_key"] == KEY
        app = quotes_app(None, market_root=tmp_path / "market")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as web:
            req = await open_page(web)
            req.pop("api_key")
            assert (await web.post("/api/models/test", json=req)).status_code == 200
            assert sdk.call_args.kwargs["api_key"] == KEY
            assert (await web.post("/api/models/test", json=dict(req, provider="openai"))).status_code == 422
            deleted = await web.post("/api/models/delete", json=req)
            assert not vault.items and deleted.status_code == 200
            local = dict(provider="ollama_chat", name="test:7b", version=deleted.json()["version"])
            assert (await web.post("/api/models/save", json=local)).json()["active"] == "ollama_chat"
            assert json.loads(settings.SETTINGS.read_text())["active"] == "ollama_chat"
    asyncio.run(run())


def test_auth_validation_and_no_leaks(tmp_path, sandbox):
    vault, sdk = sandbox

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=quotes_app(None, market_root=tmp_path)), base_url=BASE) as web:
            assert (await web.get("/models", headers={"Host": "external.invalid"})).status_code == 400  # TrustedHostMiddleware rejects before the model route
            req = await open_page(web)
            for override in ({"Origin": "https://external.invalid"}, {"X-QuantPact": "wrong"}):
                assert (await web.post("/api/models/save", json=req, headers=override)).status_code == 403
            for change in (dict(consent=False), dict(name=":cloud", provider="ollama_chat"),
                           dict(api_base="https://external.invalid"), dict(api_key=[]), dict(provider="unknown")):
                res = await web.post("/api/models/save", json={**req, **change})
                assert res.status_code == 422 and KEY not in res.text
            sdk.assert_not_called()
            sdk.side_effect = RuntimeError(KEY)
            res = await web.post("/api/models/test", json=req)
            assert res.status_code == 502 and KEY not in res.text
            assert not vault.items
    asyncio.run(run())


def test_offline_blocks_tests_and_key_storage(tmp_path, sandbox, monkeypatch):
    vault, sdk = sandbox
    monkeypatch.setenv("QUANTPACT_OFFLINE", "1")

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=quotes_app(None, market_root=tmp_path)), base_url=BASE) as web:
            req = await open_page(web)
            for action in ("test", "save"):
                assert (await web.post("/api/models/" + action, json=req)).status_code == 409
            assert (await web.get("/api/models/local")).status_code == 409
            sdk.assert_not_called()
            assert not vault.items
    asyncio.run(run())


def test_vault_failure_keeps_previous_selection(tmp_path, sandbox, monkeypatch):
    vault, sdk = sandbox

    def denied(*args):
        raise PermissionError(KEY)

    monkeypatch.setattr(vault, "set_password", denied)
    monkeypatch.setattr(settings.LLMService, "local_tags", AsyncMock(return_value=[]))

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=quotes_app(None, market_root=tmp_path)), base_url=BASE) as web:
            req = await open_page(web)
            res = await web.post("/api/models/save", json=req)
            assert res.status_code == 503 and KEY not in res.text
            assert not settings.SETTINGS.exists() and not vault.items
            assert settings.WorkbenchModels().active.cloud is False
            sdk.assert_not_called()
    asyncio.run(run())


def test_explicit_config_controls_restart(tmp_path, sandbox, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("llm:\n  default: local\n  models:\n    local:\n      model: ollama_chat/selected:1b\n")
    monkeypatch.setenv("QUANTPACT_LLM_CONFIG", str(path))

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=quotes_app(None, market_root=tmp_path)), base_url=BASE) as web:
            req = await open_page(web)
            res = await web.post("/api/models/save", json=req)
            assert res.json()["active"] == "deepseek"
            assert settings.WorkbenchModels().active.name == "selected:1b"
            assert KEY not in path.read_text()
    asyncio.run(run())
