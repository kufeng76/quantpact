"""Dedicated daily stdio contract. This process cannot attest DSH's selected model."""
import asyncio
import json
import os
from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, ValidationError

from . import research_memory, editorial_meeting
from .daily_controller import DailyController, daily_root, preview_fence, published_issue
from .daily_events import previous_article
from .daily_jobs import DailyJobs, JobError, local_job_view
from .daily_policy import DailyPolicy, _read, allowed_account
from .daily_types import DailyModel
from .daily_versions import Patch
from .research_api import ResearchError


INSTRUCTIONS = ("收到“今天的稿子”就用 daily_open，依 next 自动完成，不必询问是否继续。"
                "只写受限中文稿。图文完成时原样输出 fence 供本机预览，保留审校提示。"
                "无权授权、确认、外发或发布。")


class Open(DailyModel):
    pass


class Status(DailyModel):
    job_id: str = Field(pattern="^[a-f0-9]{32}$")


class Version(Status):
    revision: int = Field(ge=1, le=2147483647)


class Submit(Version):
    stage: Literal["outline", "copy", "critique", "repair"]
    request_id: str = Field(pattern="^[a-f0-9]{32}$")
    payload: dict = Field(max_length=12, description="copy 提交完整 fields，repair 仅提交 changes 对象。")


class View(Version):
    section: int | None = Field(default=None, ge=1, le=3)


class Edit(Version):
    patch: Patch


_TOOLS = {
    "daily_meeting": (editorial_meeting.Proposal, "独立合成选题会。查看后按 stamp 与 key 提议写追存弃。不能审签或改动当期作业。"),
    "daily_research": (research_memory.DailyRequest, "按成果 ref 和 version 读取许可汇总，或用 followup 退回追问。禁止启动研究或确认稿件。"),
    "daily_open": (Open, "打开或恢复当日唯一稿件，依 next 直接继续。"),
    "daily_status": (Status, "取回当前进度、剩余额度和下一步。"),
    "daily_evidence": (Version, "按核验提纲取得本次写作材料、阶段及请求号。"),
    "daily_submit": (Submit, "原样传入任务、版本、阶段及请求号。只提交指定的写作字段，不能代审。"),
    "daily_view": (View, "查看全文或指定第几节。显示 fence 原文，由本机单独取图。"),
    "daily_edit": (Edit, "仅演练可按作者要求改稿。使用当前版本，只改指定项。正式任务仅读状态。"),
    "daily_cancel": (Version, "仅在作者要求时取消本期，已使用的额度不退回。"),
}


def catalog(make_tool):
    return [make_tool(name, desc, model.model_json_schema(), model in {Status, View}, name == "daily_cancel")
            for name, (model, desc) in _TOOLS.items()]


def _dispatch(root, name, arguments):
    if name not in _TOOLS:
        raise ResearchError("UNKNOWN_TOOL")
    if len(json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode()) > 32000:
        raise ResearchError("INVALID_ARGUMENTS")
    data = _TOOLS[name][0].model_validate(arguments).model_dump()
    if name == "daily_meeting":
        from . import daily_meeting
        return daily_meeting.open_desk(daily_root(), data)
    if name == "daily_research":
        followup = data.pop("followup")
        try:
            return research_memory.receive(root, research_memory.Reference(**data), followup=followup, daily=True)
        except (OSError, KeyError, ValueError, ResearchError):
            raise PermissionError from None
    private = daily_root()
    if _read(private).mode == "live":
        # No writable ledger. Only an existing owner may read receipts or previous issues.
        alias = os.getenv("QUANTPACT_DAILY_ACCOUNT")
        policy = DailyPolicy(private, alias, None)
        if not alias or alias == "synthetic" or not allowed_account(policy, "local_research", datetime.now(timezone.utc)):
            raise PermissionError
        previous = False
        if name == "daily_open":
            try:
                view = local_job_view(private, alias, issue=published_issue(policy, root))
            except JobError as exc:
                if exc.code != "DAY_UNAVAILABLE" or not (private / "jobs.sqlite3").is_file():
                    raise
                jobs = DailyJobs(private, alias, market_root=root, read_only=True)
                view = previous_article(policy, jobs)
                if not view:
                    raise
                previous = True
        else:
            view = local_job_view(private, alias, job_id=data["job_id"])
        reply = view.model_dump(mode="json") | dict(synthetic=False, next=None, next_actions=[])
        if view.state in {"syncing", "sync_unknown", "saved_draft"}:
            jobs = DailyJobs(private, alias, market_root=root, read_only=True)
            label = jobs.draft_label(view.job_id, view.revision)
            requested = data["revision"] if name == "daily_view" else view.revision
            reply.update(fence=preview_fence(view.job_id, requested),
                         reason=f"{label}。请只原样输出下方 fence 代码块，保留换行，不再调用工具。")
        elif view.state in {"waiting", "researching", "composing", "checking", "ready", "private_only", "blocked"}:
            label = "失败回执" if view.state == "blocked" else "任务进度或图文"
            if previous:
                label = "上期图文，等待当期行情"
            requested = data["revision"] if name == "daily_view" else view.revision
            reply.update(fence=preview_fence(view.job_id, requested),
                         reason=f"本机宿主显示{label}。请只原样输出下方 fence 代码块，保留换行，不再调用工具。")
        return reply
    controller = DailyController(DailyPolicy(private, "synthetic", None), synthetic=True)
    if name == "daily_edit":
        controller.revise(data["job_id"], data["revision"], data["patch"])
        return controller.status(data["job_id"])
    methods = dict(daily_open=controller.open, daily_status=controller.status, daily_evidence=controller.prepare,
                   daily_submit=controller.submit, daily_view=controller.view, daily_cancel=controller.cancel)
    return methods[name](**data)


_ERRORS = {
    "UNKNOWN_TOOL": "仅限每日图文工具。",
    "INVALID_ARGUMENTS": "请按工具字段提交。",
    "STATE_CHANGED": "阶段或版本已变化，请重新查状态。",
    "REQUEST_CHANGED": "请求号、阶段或提交内容不符，请核对当前任务。",
    "BUSY": "已有步骤进行中，请稍后查进度。",
    "PATCH_DENIED": "请按 changes 结构只改标出问题的字段和段落。",
    "DAY_UNAVAILABLE": "等待行情，请核对目标日、休市日历和更新状态。",
    "NO_DATA": "等待行情，尚未收到已发布的批次。",
    "INVALID_DATA": "请核对批次完整性、观测日与修订依据。",
    "CLOSED_DISABLED": "已关闭休市稿。",
    "NO_TOPIC": "所选题目不在本期可用备选中。",
    "BUDGET_EXHAUSTED": "本期额度已用完。",
    "DENIED": "请由作者在受信任的本机界面检查会话和授权。",
    "INTERNAL_ERROR": "操作未完成，请在本机核对任务和数据。",
}


async def call(_root, name, arguments, encode=None):
    if encode is None:
        # Direct callers share the optional stdio adapter's result codec.
        from .mcp_tools import daily_reply as encode
    try:
        result = await asyncio.to_thread(_dispatch, _root, name, arguments)
    except ValidationError:
        code = "INVALID_ARGUMENTS"
    except PermissionError:
        code = "DENIED"
    except ResearchError as exc:
        code = exc.code if exc.code in _ERRORS else "INTERNAL_ERROR"
    except Exception:
        # SDK defaults can expose the exception, input string or a local path.
        code = "INTERNAL_ERROR"
    else:
        code = None
    if code:
        result = {"error": {"code": code, "message": _ERRORS[code]}}
    return encode(result, bool(code))
