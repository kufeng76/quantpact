"""Model selection for the two local workbenches. Never serialize credentials."""
import asyncio
import os
from pathlib import Path
import secrets
import stat
import sys
from time import monotonic
from types import SimpleNamespace
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .llm_config import MODEL, Profile, selected_profile
from .model import LLMService, ModelUnavailable
from .local_io import _write_json, refresh_lock

SETTINGS = Path.home() / ".config/quantpact/models/settings.json"
KEY_SERVICE = "QuantPact.LLM"
PROVIDERS = {
    "ollama_chat": ("Ollama", MODEL, None),
    "deepseek": ("DeepSeek", "deepseek-flash", "DEEPSEEK_API_KEY"),
    "dashscope": ("通义千问 · 百炼", "qwen-plus", "DASHSCOPE_API_KEY"),
    "openai": ("OpenAI", "gpt-4o-mini", "OPENAI_API_KEY"),
}
Provider = Literal["ollama_chat", "deepseek", "dashscope", "openai"]


def vault():
    # Select only native credential stores. Never fall back to a plaintext backend.
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: Provider = "ollama_chat"
    names: dict[Provider, str] = Field(default_factory=dict)
    saved: list[Provider] = Field(default_factory=list)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: Provider
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,150}$")
    api_key: SecretStr = SecretStr("")
    consent: bool = False
    version: str


def read_preferences():
    try:
        info = SETTINGS.lstat()
    except FileNotFoundError:
        return Preferences()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise ValueError("请检查模型配置文件权限")
    return Preferences.model_validate_json(SETTINGS.read_bytes())


def prepare_folder():
    folder = SETTINGS.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("请检查模型配置目录权限")
    return folder


class WorkbenchModels:
    def __init__(self):
        self.version = secrets.token_urlsafe(16)
        self.lock = asyncio.Lock()
        self.edited = False
        self.offline = os.environ.get("QUANTPACT_OFFLINE") == "1"
        self.explicit = "QUANTPACT_LLM_CONFIG" in os.environ
        self.initial = selected_profile()
        self.prefs = Preferences() if self.offline else read_preferences()
        if self.explicit or self.offline:
            self.active = self.service(self.initial)
        else:
            provider = self.prefs.active
            profile = self.profile(provider, self.name(provider))
            self.active = self.service(profile)

    def name(self, provider):
        if self.explicit and provider == self.initial.provider and provider not in self.prefs.names:
            return self.initial.model.split("/", 1)[1]
        return self.prefs.names.get(provider, PROVIDERS[provider][1])

    def profile(self, provider, name):
        env = self.initial.api_key_env if provider == self.initial.provider else PROVIDERS[provider][2]
        return Profile(model=f"{provider}/{name}", api_key_env=env)

    def service(self, profile, key=""):
        if key:
            return LLMService(profile=profile, api_key=key)
        if profile.provider in self.prefs.saved and profile.cloud:
            return LLMService(profile=profile, key_reader=lambda: vault().get_password(KEY_SERVICE, profile.provider))
        return LLMService(profile=profile)

    def changed(self, model, displayed):
        # Never forward an old local tab's question to a newly selected cloud.
        if displayed is None:
            return model.cloud and (self.edited or not self.explicit)
        return displayed != model.name

    def public(self):
        current = self.active.profile
        providers = []
        for provider, (label, _, env) in PROVIDERS.items():
            name = current.model.split("/", 1)[1] if provider == current.provider else self.name(provider)
            profile = self.profile(provider, name)
            providers.append(dict(id=provider, label=label, name=name, endpoint=profile.endpoint,
                                  cloud=profile.cloud, saved=provider in self.prefs.saved,
                                  env=bool(env and os.getenv(profile.api_key_env, "").strip())))
        return dict(version=self.version, providers=providers, active=current.provider,
                    offline=self.offline, explicit=self.explicit)

    def update(self, action, profile, key):
        with refresh_lock(prepare_folder()):
            if read_preferences() != self.prefs:
                raise HTTPException(409, "另一工作台已修改配置，请重新打开模型配置页。")
            self._save(action, profile, key)

    def _save(self, action, profile, key):
        provider = profile.provider
        prefs = self.prefs.model_copy(deep=True)
        if action == "delete":
            if provider not in prefs.saved:
                raise HTTPException(409, "没有已保存的密钥。")
            store = vault()
            if store.get_password(KEY_SERVICE, provider) is not None:
                store.delete_password(KEY_SERVICE, provider)
            prefs.saved.remove(provider)
        else:
            if key:
                store = vault()
                store.set_password(KEY_SERVICE, provider, key)
                if provider not in prefs.saved:
                    prefs.saved.append(provider)
            if not self.explicit:
                prefs.active = provider
            prefs.names[provider] = profile.model.split("/", 1)[1]
        _write_json(SETTINGS, prefs.model_dump())
        self.edited = True
        self.prefs = prefs
        if action == "save":
            self.active = self.service(profile)
        elif provider == self.active.profile.provider:
            self.active = self.service(self.active.profile)
        self.version = secrets.token_urlsafe(16)


def mount_models(app, templates):
    models = WorkbenchModels()
    token = secrets.token_urlsafe(32)
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
               "X-Frame-Options": "DENY", "Content-Security-Policy":
               "default-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"}

    def authorize(request, *, post=False):
        if request.url.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise HTTPException(403, "请从本机工作台打开模型配置。")
        if post and (request.headers.get("origin") != str(request.base_url).rstrip("/")
                     or request.headers.get("x-quantpact") != token
                     or request.headers.get("content-type", "").split(";")[0] != "application/json"):
            raise HTTPException(403, "请重新打开本机模型配置页。")

    @app.get("/models")
    async def page(request: Request):
        authorize(request)
        async with models.lock:
            # Keep this process's active model until the operator explicitly switches it.
            if not models.offline:
                latest = read_preferences()
                if latest != models.prefs:
                    models.prefs = latest
                    models.version = secrets.token_urlsafe(16)
        return templates.TemplateResponse(request, "models.html",
                                          dict(token=token, state=models.public()), headers=headers)

    @app.get("/api/models/local")
    async def tags(request: Request):
        authorize(request)
        if models.offline:
            raise HTTPException(409, "离线模式已关闭模型访问。")
        local = LLMService(profile=models.profile("ollama_chat", MODEL))
        names = [tag["name"] for tag in await local.local_tags() if "cloud" not in tag["name"].lower()]
        return JSONResponse({"names": names}, headers=headers)

    @app.post("/api/models/{action}")
    async def change(request: Request, action: Literal["test", "save", "delete"]):
        authorize(request, post=True)
        if models.offline or os.getenv("QUANTPACT_OFFLINE") == "1":
            raise HTTPException(409, "当前为离线模式，请移除 QUANTPACT_OFFLINE 后重启。")
        try:
            # Do not let FastAPI's default validation handler echo any submitted input.
            item = Selection.model_validate_json(await request.body())
            profile = models.profile(item.provider, item.name)
            key = item.api_key.get_secret_value().strip()
            if key and (not profile.cloud or len(key) > 4096 or not key.isascii()
                        or not key.isprintable() or " " in key):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "请检查服务商、模型名称和 API Key 格式。") from None
        if item.version != models.version:
            raise HTTPException(409, "模型配置已更新，请刷新页面。")
        if action != "delete" and profile.cloud and not item.consent:
            raise HTTPException(422, "请先确认允许向所选云端服务发送问题。")
        candidate = models.service(profile, key)
        if action != "delete" and not candidate.enabled:
            raise HTTPException(422, "请先输入 API Key。")
        if action == "test":
            start = monotonic()
            try:
                await candidate.classify("上涨的股票有多少只？", SimpleNamespace(selected="2026", metric=None))
            except ModelUnavailable:
                detail = ("连接失败，请检查 API Key、模型名称、网络和服务额度。" if profile.cloud
                          else "连接失败，请确认 Ollama 正在运行且已安装所选模型。")
                raise HTTPException(502, detail) from None
            return JSONResponse({"elapsed": round(monotonic() - start, 2)}, headers=headers)
        async with models.lock:
            if item.version != models.version:
                raise HTTPException(409, "模型配置已更新，请刷新页面。")
            try:
                await asyncio.to_thread(models.update, action, profile, key)
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(503, "操作失败，请检查系统钥匙串和配置目录权限。") from None
            return JSONResponse(models.public(), headers=headers)

    return models
