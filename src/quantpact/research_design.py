"""Pre-execution declarations and independent checks. Never certify arbitrary Python."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .research_api import ResearchError

Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=180)]


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    fields: list[Annotated[str, Field(pattern=r"^[a-z_]{1,24}$")]] = Field(min_length=1, max_length=6)
    sample: Note
    control: Note
    selection: Literal["before", "scan", "followup"]
    lookback: int = Field(ge=1, le=24, description="判断条件至少需要的观测数，含本期")
    signal_end: int = Field(le=0, ge=-23, description="信号最后可见收盘相对本期的偏移，禁止未来信息")
    horizon: int = Field(ge=0, le=23, description="需要完整后续的观测数，纯描述为零")
    dates_role: Literal["events", "other", "none"]
    inference: Literal["descriptive"]
    falsifier: Note


def validate(design, info):
    if design is None:
        return None
    d = Design.model_validate(design)
    if len(set(d.fields)) != len(d.fields) or not set(d.fields) <= info["fields"].keys():
        raise ResearchError("DATASET_DENIED")
    if d.lookback + d.horizon > info["observations"] or -d.signal_end >= d.lookback:
        raise ResearchError("INVALID_ARGUMENTS")
    return d.model_dump()


def review(record):
    """Check calendar support independently of the signal and every declared denominator."""
    d = record.request.get("design")
    if d is None:
        return {"status": "review_required", "reason": "undeclared"}
    meta = record.snapshot["manifest"]
    result = record.result["result"]
    dates = meta["dates"][d["lookback"] - 1:]
    complete = dates[:len(dates) - d["horizon"]]
    flags = []
    check = dict(status="review_required", selection=d["selection"], inference=d["inference"],
                 possible=len(dates), complete=len(complete), signal_end=d["signal_end"],
                 horizon=d["horizon"], issues=flags)
    if ("dates" in result) != (d["dates_role"] != "none"):
        flags.append("dates_role")
    if d["dates_role"] == "events":
        events = result.get("dates", [])
        if not set(events) <= set(dates):
            flags.append("insufficient_history")
        observed = len(set(events).intersection(complete))
        check.update(events=len(events), observed=observed)
        for key in ("events", "observed"):
            if result["metrics"].get(key, check[key]) != check[key]:
                flags.append(key)
    if flags:
        check["status"] = "inconsistent"
    return check
