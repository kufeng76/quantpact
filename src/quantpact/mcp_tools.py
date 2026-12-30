"""Strict MCP adapter. The workspace and available queries are fixed by the server."""
import asyncio
from datetime import date
import json
from pathlib import Path
from typing import Literal

from mcp import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .research_design import Design
from . import research_memory
from . import research_agenda, research_api, research_budget, research_datasets, research_report, research_runs, research_verify

STATUS = "get_data_status"
DESCRIPTIONS = {
    STATUS: "先查本机已发布行情的实际日期、可用日期、覆盖和修订状态，取得完整 batch_digest。无参数。",
    "get_market_overview": "指定日沪深样本涨跌平、成交额（亿元）、分布、可用指数及涨跌停价统计。",
    "analyze_breadth": "截至指定日最近至多20期上涨占比及分母。未复权 MA20 分列站上、合格、合格未站上和不合格数。",
    "analyze_turnover": "两期共同样本的成交额变化与剔除同向变化前 0.5%、1%、2% 后的结果，并列全取。",
    "analyze_boards": "指定日交易板块等权涨跌幅（%）、上涨占比（%）及家数，非行业指数。",
    "get_followup_results": "仅在需要回顾个人留题时使用。列出截止日可见的历史问题状态与核验汇总。",
    "read_research_memory": "按 ref 和 version 读取作者已批准的汇总版本。不能开通授权、复活旧稿或读取私有笔记。",
    "plan_research": "仅在同一研究授权中扫描市场汇总、登记或检索研究计划。不能执行程序、授予权限或确认作者观点。先加载 exploratory-research。",
    "describe_dataset": "查市场汇总或本机逐股数据的字段、单位、日期、批次与当前研究授权 research。",
    "prepare_dataset": "以当前授权 run_id 按实际截止日和批次制作私有只读快照，返回 dataset_id 和清单。",
    "run_research": "仅在用户授权下执行研究 Python，新实验传 design，记录样本、对照和时间边界。每次消耗预算。读 rows，给 result 赋值，不打印。先加载 exploratory-research。",
    "verify_research": "核对当前授权下的尝试证据。replay=true 消耗一次预算，在隔离容器按原程序复跑。reference_attempt 对比另一已复跑程序。先加载 research-audit。",
    "generate_research_report": "保存已复跑尝试的私人研究报告。reader_draft=true 另需本机授权和独立核算，只生成待审稿。先加载 research-report。",
}
ERRORS = {
    "MEMORY_DENIED": "成果不可用，请由作者核对版本、接收方和用途。",
    "EVIDENCE_CHANGED": "记录不完整或已变化，请核对原始证据，不要复用结论。",
    "NOT_REPRODUCIBLE": "该尝试无可用的完整证据，不能核验或复跑。",
    "ENVIRONMENT_UNAVAILABLE": "原环境不可用，请核对固定镜像及构建版本。",
    "REPLAY_MISMATCH": "复跑出现差异，不能作为已复核结果。",
    "REPLAY_REQUIRED": "请先按原记录复跑，核对结果一致性。",
    "DRAFT_DENIED": "未授权生成读者稿或数据只限本机。禁止另行转述为公开稿。",
    "INSUFFICIENT_EVIDENCE": "独立核算不支持该读者稿，请检查研究口径与证据。",
    "PLAN_NOT_FOUND": "当前研究和截止日没有此问题，请先检索。",
    "PLAN_MISMATCH": "请核对扫描记录、父问题和原实验的时间、问题、方法、窗口及复跑。",
    "RESEARCH_OWNED": "日稿专用授权不可用于研究策划。",
    "UNKNOWN_TOOL": "请从已注册工具中选择。",
    "INVALID_ARGUMENTS": "请核对工具参数、实际日期、标识长度和字段类型。",
    "NO_DATA": "无已发布批次，请先在工作台确认更新。",
    "INVALID_DATA": "数据校验失败，请检查本机数据与备份。",
    "DAY_UNAVAILABLE": "请核对可用观测日，不要替换用户指定日期。",
    "BATCH_CHANGED": "请重新查询状态并重做本组分析，不要拼接批次。",
    "REVISION_UNAVAILABLE": "修订依据缺失，请暂停分析并核对备份。",
    "RESEARCH_REQUIRED": "请由使用者在本机开启研究，核对当前 run_id。",
    "RESEARCH_BUSY": "已有研究操作占用，请稍后重试。",
    "DATASET_DENIED": "核对快照、字段和授权范围，禁止访问其他数据。",
    "RUNNER_UNAVAILABLE": "请检查本机 Docker 和指定的预构建镜像。",
    "CLEANUP_FAILED": "请由使用者检查 Docker 并关闭未结研究。",
    "REPLAY_RESERVED": "剩余额度已预留给复跑或逐股研究。停止新增程序，查当前授权的 plan。",
    "BUDGET_EXHAUSTED": "本次研究达到预算上限，停止执行。",
    "TIME_LIMIT": "程序超时，请核对剩余预算和计算复杂度。",
    "PROGRAM_FAILED": "程序失败，请检查语法、字段和数值类型。",
    "OUTPUT_REJECTED": "只允许规定的有限数值和日期，禁止日志、文件和原始表。",
    "INTERNAL_ERROR": "查询失败，请检查本机服务。",
}


class NoArguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Analysis(NoArguments):
    as_of: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", description="实际观测日 YYYY-MM-DD")
    batch_digest: str = Field(pattern=r"^[0-9a-f]{64}$", description="从 get_data_status 原样复制的完整摘要")

    @field_validator("as_of")
    @classmethod
    def valid_day(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


Dataset = Literal["market_daily_summary", "equity_daily"]


class Describe(NoArguments):
    include_runtime: bool = False
    dataset: Dataset
    as_of: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class Plan(Analysis):
    run_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    action: Literal["scan", "search", "get", "propose", "link"]
    attempt: int | None = Field(None, ge=1, le=10)
    query: research_agenda.Text | None = None
    offset: int = Field(default=0, ge=0, le=1000000)
    card_id: research_agenda.CardId | None = None
    proposal: research_agenda.Proposal | None = None

    @model_validator(mode="after")
    def check_action(self):
        if ((self.action == "propose") != bool(self.proposal)
                or (self.action in {"get", "link"}) != bool(self.card_id)
                or (self.action == "link") != bool(self.attempt)
                or (self.action != "search" and (self.query or self.offset))):
            raise ValueError("unexpected planning fields")
        return self


class Prepare(Analysis):
    dataset: Dataset
    observations: int = Field(ge=1, le=24)
    run_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    fields: list[str] | None = Field(default=None, min_length=1, max_length=6)


class Run(NoArguments):
    design: Design | None = None
    run_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    dataset_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    code: str = Field(min_length=1, max_length=16384)
    question: str = Field(min_length=1, max_length=512)
    methodology: str = Field(min_length=1, max_length=1024)


class Attempt(NoArguments):
    run_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    attempt: int = Field(ge=1, le=10)


class Verify(Attempt):
    reference_attempt: int | None = Field(None, ge=1, le=10)
    replay: bool = False


class Report(Attempt):
    reader_draft: bool = False


SCHEMAS = {STATUS: NoArguments, **dict.fromkeys(research_api.QUERIES, Analysis),
           "read_research_memory": research_memory.Reference, "plan_research": Plan, "describe_dataset": Describe, "prepare_dataset": Prepare, "run_research": Run,
           "verify_research": Verify, "generate_research_report": Report}


def daily_tool(name, description, schema, read_only, destructive):
    return types.Tool(name=name, description=description, inputSchema=schema,
                      annotations=types.ToolAnnotations(readOnlyHint=read_only,
                                                        destructiveHint=destructive, openWorldHint=False))


def daily_reply(result, error):
    return types.CallToolResult(content=[types.TextContent(type="text", text=_encode(result))],
                                structuredContent=result, isError=error)


def catalog():
    return [
        types.Tool(
            name=name, description=DESCRIPTIONS[name],
            inputSchema=schema.model_json_schema(),
            annotations=types.ToolAnnotations(readOnlyHint=schema not in (Plan, Prepare, Run, Verify, Report), destructiveHint=False,
                                              idempotentHint=schema not in (Plan, Run, Verify), openWorldHint=False),
        )
        for name, schema in SCHEMAS.items()
    ]


# DSH headless can clip long tool text mid-JSON. Keep full audit records in
# structuredContent and project only the metrics used by the review skill.
TEXT_BYTES = 7000


def _encode(payload):
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def board_comparison(rows):
    """Compare the displayed group statistics, without inferring member returns."""
    from decimal import Decimal

    if not rows:
        return dict(leaders=[], text="没有可比较的交易板块。")

    def leaders(field):
        best = max(Decimal(str(row[field])) for row in rows)
        return [row["name"] for row in rows if Decimal(str(row[field])) == best]

    def label(names):
        return "、".join(names) + ("（并列）" if len(names) > 1 else "")

    change, breadth = leaders("change"), leaders("ratio")
    same = "一致" if set(change) == set(breadth) else "不一致"
    text = (f"按展示值，等权涨跌幅最高为{label(change)}，上涨家数占比最高为{label(breadth)}，"
            f"两项领先名单{same}。等权均值计入全体成员的涨跌幅，上涨占比只统计方向。"
            "相同的两项汇总可对应不同的涨跌组合，无法据此判断上涨者的平均幅度或个股分布。")
    return dict(leaders=[change, breadth], text=text)


def _review_text(payload):
    tool = payload.get("tool")
    if tool == "analyze_boards":
        boards = [
            dict(name=row["name"], n=row["n"], up=row["up"],
                 equal_weight_return_pct=row["change"], advancing_stock_share_pct=row["ratio"])
            for row in payload["result"]["boards"]
        ]
        scope = ("等权均值包含上涨、下跌和平盘。仅凭均值与上涨家数占比不能还原上涨者涨幅。"
                 "指数贡献另需同期成分、权重及成分收益。")
        comparison = board_comparison(payload["result"]["boards"])
        return _encode(dict(payload, result=dict(boards=boards, scope=scope, comparison=comparison)))
    if tool in {"analyze_turnover", "analyze_breadth"}:
        result = dict(payload["result"])
        facts = result.pop("facts")
        if tool == "analyze_turnover":
            cuts = []
            for row in result.pop("tails"):
                prefix = "tail." + row["code"] + "."
                removed = facts[prefix + "removed"]["raw"]
                cuts.append(dict(row, preset_count=int(facts[prefix + "k"]["raw"]),
                                 actual_removed_count=None if removed is None else int(removed),
                                 remaining_count=facts[prefix + "rest"]["denominator"]
                                 if removed is not None else None))
            result["cuts"] = cuts
            if facts:
                result["dates"] = facts["common2"]["dates"]
                result["scope"] = ("两期共同样本。cash.up/down/flat 为成交额增加、减少、不变的家数，"
                                   "与股价涨跌无关。按同向成交变化排序，并列全取。rest 为剩余净变化。")
                facts = {k: v for k, v in facts.items()
                         if k in {"common2", "amount.diff", "cash.up", "cash.down", "cash.flat"}
                         or k.startswith(("tail.half.", "tail.main.", "tail.double."))}
        else:
            # Use the actual sample on the selected day, including historical queries.
            total = facts["ratio." + payload["as_of"]]["denominator"]
            result["ineligible"] = total - result["eligible"]
            result["eligible_not_above"] = (result["eligible"] - result["ma"]
                                            if result["ma"] is not None else None)
            result["scope"] = ("逐日实际样本上涨占比。未复权 MA20 按截止日样本统计。"
                               "eligible 为合格，ma 为严格站上，eligible_not_above 为合格但未站上。"
                               "不合格家数只取 ineligible。")
        result["facts"] = {
            key: {field: fact[field] for field in
                  ("display", "raw", "unit", "numerator", "denominator", "reason")}
            for key, fact in facts.items()
        }
        return _encode(dict(payload, result=result))
    if tool == "get_followup_results":
        items = payload["result"]["items"]
        # Include only complete records, newest first, with a visible omission count.
        for n in range(min(len(items), 20), -1, -1):
            result = dict(payload["result"], items=items[:n])
            if n < len(items):
                result["omitted"] = len(items) - n
            text = _encode(dict(payload, result=result))
            if len(text.encode()) <= TEXT_BYTES:
                return text
        raise ValueError("Oversize followup metadata")
    return _encode(payload)


def _reply(payload, *, error=False):
    text = _review_text(payload)
    if len(text.encode()) > TEXT_BYTES:
        raise ValueError("Oversize tool response")
    return types.CallToolResult(isError=error, structuredContent=payload,
                                content=[types.TextContent(type="text", text=text)])


async def call(root: Path, name: str, arguments: dict):
    try:
        if name not in SCHEMAS:
            raise research_api.ResearchError("UNKNOWN_TOOL")
        args = SCHEMAS[name].model_validate(arguments).model_dump()
        if name == STATUS:
            payload = await asyncio.to_thread(research_api.get_data_status, root)
        elif name == "read_research_memory":
            try:
                payload = await asyncio.to_thread(research_memory.receive, root, research_memory.Reference(**args))
            except (OSError, ValueError, KeyError, research_api.ResearchError):
                raise research_api.ResearchError("MEMORY_DENIED") from None
        elif name == "plan_research":
            payload = await asyncio.to_thread(research_agenda.plan, root, **args)
        elif name == "describe_dataset":
            include_runtime = args.pop("include_runtime")
            payload = await asyncio.to_thread(research_datasets.describe_dataset, root, **args)
            payload.update(await research_budget.describe_grant(root, include_runtime))
            if include_runtime:
                payload["history"] = research_datasets.history_scope(payload)
        elif name == "prepare_dataset":
            payload = await asyncio.to_thread(research_budget.prepare, root, standalone=True, **args)
        elif name == "run_research":
            payload = await research_budget.run_research(root, standalone=True, **args)
        elif name == "verify_research":
            payload = await research_verify.verify_research(root, standalone=True, **args)
        elif name == "generate_research_report":
            payload = await asyncio.to_thread(research_report.generate, root, standalone=True, **args)
        else:
            payload = await asyncio.to_thread(research_api.query, root, name, **args)
        if SCHEMAS[name] not in (NoArguments, Analysis):
            payload = dict(payload, tool=name, schema_version=1)
        return _reply(payload)
    except ValidationError:
        code = "INVALID_ARGUMENTS"
    except (research_runs.EvidenceError, research_verify.ReplayMismatch) as exc:
        details = dict(code=exc.code, message=ERRORS[exc.code], first_difference=exc.component)
        if isinstance(exc, research_verify.ReplayMismatch):
            details["replay_attempt"] = exc.replay_attempt
        return _reply({"error": details}, error=True)
    except research_api.ResearchError as exc:
        code = exc.code if exc.code in ERRORS else "INTERNAL_ERROR"
    except Exception:
        # Never let the SDK's fallback exception text expose file paths or inputs.
        code = "INTERNAL_ERROR"
    return _reply({"error": {"code": code, "message": ERRORS[code]}}, error=True)
