"""Read a trusted, explicitly selected model configuration once at startup."""
import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


ENDPOINT = "http://127.0.0.1:11434"
MODEL = "qwen3.8:27b"
# Keep a provider's destination independent of unrelated SDK base URL overrides.
CLOUD_ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com",
    "dashscope": "https://dashscope.aliyuncs.com/compatible-mode/v1",
}


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    model: str = Field(pattern=r"^[a-z_]+/[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,150}$")
    api_base: str | None = None
    api_key_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")

    @property
    def provider(self) -> str:
        return self.model.split("/", 1)[0]

    @property
    def cloud(self) -> bool:
        return self.provider in CLOUD_ENDPOINTS

    @property
    def endpoint(self) -> str:
        return CLOUD_ENDPOINTS[self.provider] if self.cloud else ENDPOINT

    @model_validator(mode="after")
    def check_provider(self):
        if self.cloud:
            if not self.api_key_env or self.api_base is not None:
                raise ValueError("云端模型须指定 api_key_env，使用供应商默认地址")
        elif (self.provider != "ollama_chat" or self.api_base not in (None, ENDPOINT)
              or self.api_key_env or "cloud" in self.model.lower()):
            raise ValueError("本地模式仅支持本机 Ollama 模型")
        return self


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    default: str
    allow_cloud: bool = False
    auto_fallback: Literal[False] = False
    models: dict[str, Profile]


class ConfigFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm: Settings


def selected_profile() -> Profile:
    path = os.environ.get("QUANTPACT_LLM_CONFIG")
    if path is None or os.environ.get("QUANTPACT_OFFLINE") == "1":
        return Profile(model=f"ollama_chat/{MODEL}")
    try:
        settings = ConfigFile.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8"))).llm
        profile = settings.models[settings.default]
    except (OSError, ValueError, KeyError, yaml.YAMLError):
        # YAML and Pydantic errors can contain literal credentials from invalid input.
        raise ValueError("请检查 QUANTPACT_LLM_CONFIG 文件路径、模型名称和配置字段。") from None
    if profile.cloud and not settings.allow_cloud:
        raise ValueError("QUANTPACT_LLM_CONFIG 选择了云端模型，请显式设置 allow_cloud: true。")
    return profile
