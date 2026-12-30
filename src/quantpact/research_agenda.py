"""Grant-local research questions. Planning never prepares a snapshot or spends a slot."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from . import daily_research_links, research_budget as budget, research_datasets as ds, research_verify
from .local_io import _write_json, private_bytes
from .market_rules import rising
from .research_api import ResearchError, _check_source, checked_source
from .research_audit import audit


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
CardId = Annotated[str, Field(pattern=r"^Q[1-9][0-9]{0,5}$")]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Proposal(Strict):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=180)]
    origin: Literal["hypothesis", "scan", "feedback", "article", "experiment"]
    lead: Text = Field(description="来源线索或假设，不得录入私人材料或冒充读者、作者原话")
    contrast: Text = Field(description="同口径朴素对照")
    falsifier: Text = Field(description="何种结果会推翻判断")
    methodology: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=220)]
    priority_reason: Text
    research_value: Text
    publication_value: Text | None = None
    observations: int = Field(ge=1, le=100000)
    gap: Text | None = Field(None, description="尚缺的字段或证据，非空则暂存")
    parent: CardId | None = None
    attempt: int | None = Field(None, ge=1, le=10)
    metric: Annotated[str, Field(pattern=r"^[a-z_]{1,20}$")] | None = None

    @model_validator(mode="after")
    def check_dependencies(self):
        if self.origin == "experiment":
            if not self.parent or not self.attempt or not self.metric:
                raise ValueError("missing experiment")
        elif self.parent or self.attempt or self.metric:
            raise ValueError("unexpected experiment")
        if not _normalize(self.question):
            raise ValueError("empty question")
        # Reserve space for provenance and budget in the bounded tool response.
        if len(json.dumps(self.model_dump(), ensure_ascii=False).encode()) > 4100:
            raise ValueError("oversize proposal")
        return self


class Card(Strict):
    id: CardId
    as_of: Day
    created: str
    attempts_before: int
    scans_before: int
    proposal: Proposal
    parent_replay: int | None = None
    completed_attempt: int | None = Field(None, ge=1, le=10)


class Book(Strict):
    version: Literal[1] = 1
    run_id: str
    batch_digest: str
    scans: dict[str, int] = Field(default_factory=dict)
    cards: list[Card] = Field(default_factory=list)


def _normalize(text):
    # Keep arithmetic and comparison signs, especially negative values and percentages.
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold()
                   if not c.isspace() and c not in "?!。")


def _read(path, state):
    try:
        book = Book.model_validate_json(private_bytes(path))
        if (book.run_id != state["run_id"] or book.batch_digest != state["batch_digest"]
                or any(c.id != f"Q{i}" for i, c in enumerate(book.cards, 1))):
            raise ValueError
        return book
    except FileNotFoundError:
        if not path.is_symlink():
            return Book(run_id=state["run_id"], batch_digest=state["batch_digest"])
    except (ValidationError, ValueError, OSError):
        pass
    raise ResearchError("EVIDENCE_CHANGED")


def _observe(data, dates):
    points = []
    for day in dates[-2:]:
        rows = data["days"][day]
        cash = sum(Decimal(row[2]) for row in rows.values()) / 100000
        points.append(dict(date=day, n=len(rows), up=len(rising(rows)), turnover_yi=str(cash)))
    checks = {}
    if len(points) == 2:
        a, b = points
        breadth = b["up"] * a["n"] - a["up"] * b["n"]
        cash = Decimal(b["turnover_yi"]) - Decimal(a["turnover_yi"])
        checks = dict(opposite=cash * breadth < 0, different_size=a["n"] != b["n"],
                      flat_breadth_with_cash_change=not breadth and bool(cash))
    return dict(points=points, checks=checks, checked=len(checks), signals=[k for k, v in checks.items() if v],
                scope="最近至多两期逐日实际样本。家数相同不保证成员相同。仅为线索，未验证任何共识。")


def _get(cards, key):
    for card in cards:
        if card.id == key:
            return card
    raise ResearchError("PLAN_NOT_FOUND")


def _proof(root, state, parent, attempt):
    if attempt <= parent.attempts_before:
        raise ResearchError("PLAN_MISMATCH")
    record = research_verify.load_authorized(root, state, attempt)
    meta = record.snapshot["manifest"]
    p = parent.proposal
    if (record.request["replay_of"] is not None or meta["dataset"] != ds.SUMMARY
            or meta["as_of"] != parent.as_of or meta["observations"] != p.observations
            or record.request["question"] != p.question or record.request["methodology"] != p.methodology
            or p.gap):
        raise ResearchError("PLAN_MISMATCH")
    replay = research_verify.latest_match(record)
    review = audit(record)["status"]
    # The bounded audit can match the key set of an unrelated experiment.
    # Keep its verdict explicit, separate from factual replay and publication.
    return replay, record.result["result"]["metrics"], review


def _status(card, state, available):
    if card.completed_attempt:
        return "replayed"
    if card.proposal.gap:
        return "missing_evidence"
    if card.proposal.observations > available:
        return "insufficient_history"
    if state["seconds_left"] <= 0 or state["attempts"] >= 10:
        return "budget_exhausted"
    if state["attempts"] >= 9 or ("replay_limits" in state and not budget._capacity(state)[0]):
        return "replay_reserved"
    return "ready"


def _dispatch(root, data, dates, book, state, *, action, proposal, query, offset, card_id, attempt):
    day = dates[-1]
    cards = [c for c in book.cards if c.as_of == day]
    scans = book.scans.get(day, 0)
    available = min(24, len(dates))

    def detail(card):
        p = card.proposal
        status = _status(card, state, available)
        info = dict(card=card.model_dump(), status=status, dataset=ds.SUMMARY,
                    attribution="Agent 提案，未经作者确认。线索非共识，发表价值不代表可发表。")
        if p.parent:
            replay, metrics, review = _proof(root, state, _get(cards, p.parent), p.attempt)
            if p.metric not in metrics:
                raise ResearchError("PLAN_MISMATCH")
            info.update(latest_replay=replay, parent_audit=review, evidence={p.metric: metrics[p.metric]})
        if card.completed_attempt:
            info["completed_replay"], _, info["audit"] = _proof(root, state, card, card.completed_attempt)
        if "audit" in info or "parent_audit" in info:
            info["method_review"] = {"status": "review_required"}
        if any(info.get(k, "corroborated") != "corroborated" for k in ("audit", "parent_audit")):
            info["review_required"] = "仅有复跑证据，固定核算未确认。先复查方法与数值，不可当成已核实结论。"
        if status == "ready":
            info["prepare"] = dict(run_id=state["run_id"], batch_digest=data["digest"], as_of=day,
                                   dataset=ds.SUMMARY, observations=p.observations)
        return info

    if action == "scan":
        book.scans[day] = scans + 1
        return _observe(data, dates)
    if action == "search":
        key = _normalize(query or "")
        matched = [c for c in reversed(cards) if key in _normalize(c.proposal.question)]
        items = [dict(id=c.id, question=c.proposal.question, status=detail(c)["status"],
                      parent=c.proposal.parent) for c in matched[offset:offset+4]]
        return dict(items=items, total=len(matched),
                    next_offset=offset+4 if offset+4 < len(matched) else None)
    if action in {"get", "link"}:
        selected = _get(cards, card_id)
        if action == "link":
            if selected.completed_attempt not in (None, attempt):
                raise ResearchError("PLAN_MISMATCH")
            selected.completed_attempt = attempt
        return detail(selected)

    p = Proposal.model_validate(proposal)
    for old in cards:
        if _normalize(p.question) == _normalize(old.proposal.question):
            return dict(duplicate=True, **detail(old))
    if p.origin == "scan" and (not scans or not _observe(data, dates)["signals"]):
        raise ResearchError("PLAN_MISMATCH")
    card = Card(id=f"Q{len(book.cards)+1}", as_of=day, created=datetime.now(timezone.utc).isoformat(),
                attempts_before=state["attempts"], scans_before=scans, proposal=p)
    result = detail(card)
    if p.parent:
        parent = _get(cards, p.parent)
        if parent.completed_attempt not in (None, p.attempt):
            raise ResearchError("PLAN_MISMATCH")
        parent.completed_attempt = p.attempt
        card.parent_replay = result["latest_replay"]
        result["card"]["parent_replay"] = card.parent_replay
    book.cards.append(card)
    return dict(duplicate=False, **result)


def plan(root, *, run_id, as_of, batch_digest, **request):
    with budget._lock(root):
        state = budget._active(root, run_id)
        daily_research_links.check_access(root, run_id, None, None)
        if state["batch_digest"] != batch_digest:
            raise ResearchError("BATCH_CHANGED")
        if state["pending"]:
            raise ResearchError("RESEARCH_BUSY")
        data, raw = checked_source(root, as_of, batch_digest)
        dates = sorted(d for d in data["days"] if d <= as_of)
        path = ds.run_dir(root, run_id) / "agenda.json"
        book = _read(path, state)
        result = _dispatch(root, data, dates, book, state, **request)
        _check_source(root, raw)
        if request["action"] in {"scan", "link"} or result.get("duplicate") is False:
            _write_json(path, book.model_dump())
        return dict(as_of=as_of, available=min(len(dates), 24), scans=book.scans.get(as_of, 0),
                    research=budget._public(state), **result)
