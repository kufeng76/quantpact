"""Operator settings and point-of-use checks for daily material.

Only the native operator surface receives OperatorSettings. Model tools receive
a DailyPolicy bound by the host to its actual account and model destination.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Self, get_args

from pydantic import AwareDatetime, Field, SecretStr, TypeAdapter, model_validator

from .daily_types import DailyModel, Id, IssueKey, Text
from .local_io import _write_json, refresh_lock
from .local_io import private_bytes
from .research_api import ResearchError
from .research_datasets import private_dir

Action = Literal["local_research", "model_summary", "model_copy", "reader_draft", "public_values",
                 "public_statistics", "public_charts", "public_text", "background", "account_draft",
                 "autonomous_research"]
Mode = Literal["rehearsal", "live"]
ModelId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,150}$")]
MODEL_ACTIONS = {"model_summary", "model_copy"}
ACCOUNT_SERVICE = "QuantPact.Daily.WeChat"


class Preferences(DailyModel):
    column: Text = "每日市场观察"
    audience: Text = "普通 A 股读者"
    byline: str = Field(default="", max_length=96)
    tone: Text = "克制通俗，重点解释数据"
    length: Text = "中篇"
    theme: Text = "简洁"
    banned_words: tuple[Text, ...] = ()
    weekends: bool = True
    private_examples: Annotated[tuple[Text, ...], Field(max_length=3)] = ()


class MockAccount(DailyModel):
    account_alias: Id
    account_id: str = Field(pattern=r"^mock-[A-Za-z0-9_-]{1,48}$")


class WechatAccount(DailyModel):
    account_alias: Id
    account_id: str = Field(pattern=r"^wx[0-9a-f]{16}$")
    allow_draft_upload: bool


def draft_account(root, alias):
    """Both the local grant and the single-use review must name this exact destination."""
    mock, real = root / "mock-draft.json", root / "wechat-draft.json"
    if (mock.exists() or mock.is_symlink()) == (real.exists() or real.is_symlink()):
        raise PermissionError
    if real.exists():
        path, schema, route = real, WechatAccount, "wechat"
    else:
        path, schema, route = mock, MockAccount, "mock"
    account = schema.model_validate_json(private_bytes(path))
    if account.account_alias != alias or (isinstance(account, WechatAccount) and not account.allow_draft_upload):
        raise PermissionError
    return account, path, route


def draft_target(root, alias):
    try:
        return draft_account(root, alias)[0].account_id
    except (OSError, ValueError, ResearchError):
        return None


class Grant(DailyModel):
    action: Action
    account_alias: Id
    account_id: Id | None = None
    model: ModelId | None = None
    basis: Text
    expires_at: AwareDatetime
    enabled: bool
    licensed: bool

    @model_validator(mode="after")
    def require_target(self) -> Self:
        if self.account_id is not None and self.action != "account_draft":
            raise ValueError("仅草稿用途可指定公众号")
        if self.action in MODEL_ACTIONS and self.model is None:
            raise ValueError("模型授权缺少目标模型")
        return self


class Automatic(DailyModel):
    account_alias: Id
    model: ModelId
    session: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,150}$")


class _Settings(DailyModel):
    automatic: Automatic | None = None
    mode: Mode = "rehearsal"
    paused: bool = False
    preferences: Preferences = Preferences()
    grants: tuple[Grant, ...] = ()

    @model_validator(mode="after")
    def unique_purposes(self) -> Self:
        if len({grant.action for grant in self.grants}) != len(self.grants):
            raise ValueError("同一用途存在多份授权")
        return self


def _read(root: Path) -> _Settings:
    if not root.exists():
        return _Settings()
    private_dir(root)
    try:
        data = private_bytes(root / "operator.json")
    except FileNotFoundError:
        return _Settings()
    return _Settings.model_validate_json(data)


@dataclass(frozen=True)
class DailyPolicy:
    root: Path
    account_alias: str
    model: str | None


class OperatorSettings:
    """Local, read-modify-write operations. Do not register as model tools."""
    def __init__(self, root: Path):
        self.root = root

    def _update(self, transform):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        private_dir(self.root)
        with refresh_lock(self.root):
            current = _read(self.root)
            fields = current.model_dump() | transform(current)
            checked = _Settings.model_validate(fields)
            _write_json(self.root / "operator.json", checked.model_dump(mode="json"))

    def read(self) -> dict:
        """Private native settings snapshot, including the author's local examples."""
        result = _read(self.root).model_dump(mode="json")
        # Keep existing reader grant fingerprints byte-compatible.
        for grant in result["grants"]:
            if grant["account_id"] is None:
                del grant["account_id"]
        return result

    def set_preferences(self, preferences: Preferences):
        self._update(lambda _: {"preferences": preferences})

    def set_mode(self, mode: Mode):
        self._update(lambda s: {"mode": mode, "automatic": s.automatic if mode == s.mode else None})

    def set_automatic(self, account_alias, model, session):
        target = Automatic(account_alias=account_alias, model=model, session=session) if session is not None else None
        self._update(lambda _: {"automatic": target})

    def pause(self, paused: bool):
        self._update(lambda _: {"paused": paused})

    def set_grant(self, grant: Grant):
        def replace(settings):
            if grant.action == "account_draft" and (
                    not grant.account_id or grant.account_id != draft_target(self.root, grant.account_alias)):
                raise PermissionError
            return {"grants": tuple(g for g in settings.grants if g.action != grant.action) + (grant,)}
        self._update(replace)

    def revoke(self, action: Action):
        TypeAdapter(Action).validate_python(action)
        self._update(lambda s: {"grants": tuple(g for g in s.grants if g.action != action),
                                "automatic": None if action in {"local_research", "background", "model_summary"}
                                else s.automatic})


def _effective_settings(root: Path) -> _Settings:
    try:
        return _read(root)
    except (OSError, ValueError, ResearchError):
        # A malformed field name or filesystem error can itself contain private text.
        return _Settings(paused=True)


def allowed(policy: DailyPolicy, action: str, issue: IssueKey, now: datetime) -> bool:
    """Read current rights immediately before each individual protected operation."""
    return issue.account_alias == policy.account_alias and allowed_account(policy, action, now)


def allowed_account(policy: DailyPolicy, action: str, now: datetime) -> bool:
    """Preflight local data access before the first verified batch supplies an issue key."""
    if action not in get_args(Action) or now.tzinfo is None or now.utcoffset() is None:
        return False
    return _grant(_effective_settings(policy.root), policy, action, now) is not None


def _grant(settings, policy, action, now):
    if settings.mode != "live" or settings.paused:
        return None
    return next((g for g in settings.grants
                 if g.action == action and g.enabled and g.licensed and g.expires_at > now
                 and g.account_alias == policy.account_alias
                 and (action not in MODEL_ACTIONS or g.model == policy.model)
                 and (action != "account_draft" or
                      g.account_id and g.account_id == draft_target(policy.root, policy.account_alias))), None)


def dispatch_deadline(policy, stage, now, *, session=None):
    """Earliest expiry across all required rights from one private snapshot."""
    settings = _effective_settings(policy.root)
    actions = {"local_research", "model_summary"}
    if stage != "copy":
        actions.add("model_copy")
    if session is not None:
        if settings.automatic != Automatic(account_alias=policy.account_alias, model=policy.model, session=session):
            raise PermissionError
        actions.add("background")
    grants = [_grant(settings, policy, action, now) for action in actions]
    if None in grants:
        raise PermissionError
    return int(min(g.expires_at for g in grants).timestamp() * 1000)


def public_view(policy: DailyPolicy) -> dict:
    """Model-visible status deliberately contains no user-controlled free text."""
    settings = _effective_settings(policy.root)
    return {"mode": settings.mode, "paused": settings.paused}


def account_secret(policy: DailyPolicy, issue: IssueKey, now: datetime) -> SecretStr:
    """For the trusted connector after its separate exact-version approval."""
    if not allowed(policy, "account_draft", issue, now):
        raise PermissionError("草稿账号未获授权")
    from .model_settings import vault

    secret = vault().get_password(ACCOUNT_SERVICE, issue.account_alias)
    if not secret:
        raise LookupError("未配置公众号凭据")
    return SecretStr(secret)
