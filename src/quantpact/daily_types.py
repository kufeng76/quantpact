"""Strict JSON contracts shared by the daily controller and its adapters."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_serializer, model_validator


class DailyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


def _calendar_day(value: str) -> str:
    date.fromisoformat(value)
    return value


Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(_calendar_day)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")]
Text = Annotated[str, Field(min_length=1, max_length=4096, pattern=r"\S")]
Number = Annotated[str, Field(max_length=128, pattern=r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")]
Edition = Literal["daily", "weekly", "explain"]
Recipe = Literal["volume_breadth", "turnover_concentration", "ma20_breadth",
                 "board_rank", "breadth_streak", "indicator_explainer"]
JobState = Literal["waiting", "researching", "composing", "checking", "ready", "syncing",
                   "saved_draft", "private_only", "paused", "stale", "blocked", "sync_unknown", "cancelled"]


class IssueKey(DailyModel):
    account_alias: Id
    column: Text
    issue_day: Day
    edition: Edition
    as_of: Day
    batch_digest: Digest

    @model_validator(mode="after")
    def check_cutoff(self) -> Self:
        if self.as_of > self.issue_day:
            raise ValueError("事实截止日晚于期号")
        return self


class Topic(DailyModel):
    id: Id
    question: Text
    recipe: Recipe
    score: float = Field(ge=0, le=100)
    reasons: tuple[Text, ...]
    required_facts: tuple[Id, ...]
    contrast: Text


class Fact(DailyModel):
    id: Id
    value: Number | None
    unit: Text
    scale: int = Field(ge=0, le=28)
    as_of: Day
    scope: Text
    numerator: Number | None = None
    denominator: Number | None = None
    source: Text
    comparison: Text | None = None
    status: Literal["verified", "missing", "conflict"]

    @model_validator(mode="after")
    def check_measure(self) -> Self:
        if self.status == "verified" and self.value is None:
            raise ValueError("已核对事实需要数值")
        if (self.numerator is None) != (self.denominator is None):
            raise ValueError("分子与分母需成对")
        if self.status == "verified" and self.denominator is not None and Decimal(self.denominator) <= 0:
            raise ValueError("有效分母须为正")
        return self


class Series(DailyModel):
    id: Id
    label: Text
    fact_ids: tuple[Id, ...]


class Check(DailyModel):
    id: Id
    status: Literal["verified", "missing", "conflict"]
    detail: Text


class Evidence(DailyModel):
    issue: IssueKey
    topic: Topic
    facts: tuple[Fact, ...]
    series: tuple[Series, ...]
    checks: tuple[Check, ...]


class Block(DailyModel):
    block_id: Id
    heading: Text
    text: Text


class Cover(DailyModel):
    title: Text
    subtitle: Text


class ChartSpec(DailyModel):
    id: Id
    kind: Literal["trend", "diverging", "ranking"]
    title: Text
    caption: Text
    series_ids: Annotated[tuple[Id, ...], Field(min_length=1)]


class Article29(DailyModel):
    schema_id: Literal["article29", "column29"] = "article29"
    calculation_digest: Digest | None = None

    @model_serializer(mode="wrap")
    def serialize_edition(self, handler):
        # Preserve the historical JSON and signed checkpoint hashes verbatim.
        fields = handler(self)
        if self.calculation_digest is None:
            fields.pop("calculation_digest", None)
        return fields

    title: Text
    alternatives: tuple[Text, Text]
    summary: Text
    blocks: tuple[Block, ...]
    cover: Cover
    chart_specs: tuple[ChartSpec, ...]
    evidence_digest: Digest
    style_version: Id


class Bundle(DailyModel):
    revision: int = Field(ge=1)
    content_hash: Digest
    public_files: tuple[Text, ...]
    private_manifest: Text


class JobView(DailyModel):
    job_id: Id
    revision: int = Field(ge=1)
    state: JobState
    progress: int = Field(ge=0, le=100)
    reason: Text | None = None
    next_actions: tuple[Id, ...] = ()
