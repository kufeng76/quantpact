"""Local editorial decisions. Owner and rehearsal share logic, never authority."""
from copy import deepcopy
from datetime import datetime
import json
import os
from typing import Literal
import unicodedata

from pydantic import Field

from . import meeting_copy, meeting_facts, meeting_reader, research_memory as memory, studio_files
from .common import checksum, ZONE
from .daily_types import DailyModel, Digest, Text
from .local_io import _write_json, private_bytes, refresh_lock
from .research_api import checked_source


class Proposal(DailyModel):
    action: Literal["查看", "写", "追", "存", "弃"] = "查看"
    stamp: Digest | None = None
    key: str = Field(default="", max_length=64)
    layout: meeting_reader.Layout | None = None


class Review(DailyModel):
    writer: Text
    reviewer: Text
    basis: Text
    isolation: Literal["人工复核", "独立会话"]
    independent: Literal[True]


class Request(Proposal):
    action: Literal["查看", "写", "追", "存", "弃", "恢复", "复核", "终审", "否决"] = "查看"
    version: int | None = Field(default=None, gt=0)
    review: Review | None = None
    question: str | None = Field(default=None, min_length=1, max_length=200)
    gap: str | None = Field(default=None, min_length=1, max_length=300)


def _load(home):
    rows = []
    for i, path in enumerate(sorted(home.glob("*.json")), 1):
        row = studio_files.read(path)
        if (path.name != f"{i:08d}.json" or row["version"] != i or
                row["previous"] != (checksum(rows[-1]) if rows else None)):
            raise PermissionError
        rows.append(row)
    head = home / "head"
    if (rows or head.exists() or head.is_symlink()) and json.loads(private_bytes(head)) != [len(rows), checksum(rows[-1])]:
        raise PermissionError
    return rows


def _append(home, rows, event):
    v = len(rows)+1
    event.update(version=v, at=datetime.now(ZONE).isoformat(), previous=checksum(rows[-1]) if rows else None)
    studio_files.write(home / f"{v:08d}.json", event)
    _write_json(home / "head", [v, checksum(event)])
    rows.append(event)


def scope(root, surface, identity):
    """A→B→A must not resurrect either review. Keep each owner's actual journal private."""
    base = studio_files.folder(root, "meetings-v1", surface, create=True)
    owners = studio_files.folder(base, "owners", create=True)
    target = checksum(identity)
    with refresh_lock(owners):
        events = _load(owners)
        if not events or events[-1]["target"] != target:
            _append(owners, events, dict(target=target))
        epoch = checksum(events[-1])

    def current():
        with refresh_lock(owners):
            if checksum(_load(owners)[-1]) != epoch:
                raise PermissionError
        return epoch
    return studio_files.folder(base, target, create=True), current


def _review(req, last):
    if req.action == "终审" and last["action"] == "复核" and not req.review:
        return {}
    if req.action == "复核" and last["action"] == "写" and req.review:
        def identity(name):
            return "".join(unicodedata.normalize("NFKC", name).casefold().split())
        if identity(req.review.writer) != identity(req.review.reviewer):
            return dict(review=req.review.model_dump())
    raise PermissionError


def _draft(card, layout, day, synthetic, binding):
    doc = meeting_reader.compose(card, layout, day, synthetic)
    rendered = meeting_reader.render(doc)
    evidence = checksum([binding, card, layout.model_dump(), doc, rendered])
    return doc, evidence


def _position(card):
    # Both readings occur in the copy, regardless of which one leads.
    return checksum([card["key"], card["claims"], card["figures"]])


def _decision(req, cards, rows, day, synthetic, binding):
    if (req.action == "写") != bool(req.layout):
        raise PermissionError
    if req.question is not None or req.gap is not None:
        if req.key or req.action != "追" or not (req.question and req.gap and req.question.strip() and req.gap.strip()):
            raise PermissionError
        return dict(action="追", key="custom", question=req.question, reason=req.gap, related=[])
    if req.action in ("复核", "终审", "否决", "恢复"):
        if not req.version or req.version > len(rows):
            raise PermissionError
        original = rows[req.version-1]
        if original["action"] != "写":
            raise PermissionError
        key = original["key"]
        card = cards[key]
        layout = meeting_reader.Layout.model_validate(original["layout"])
        _, token = _draft(card, layout, day, synthetic, binding)
        if token != original["token"] or any(e.get("veto") == original["position"] for e in rows):
            raise PermissionError
        if req.action == "恢复":
            return dict(original, restored=req.version)
        last = rows[-1]
        if last.get("draft", last["version"]) != req.version:
            raise PermissionError
        if req.action == "否决":
            return dict(key=key, action="弃", reason="作者否决本版判断与图文。", veto=original["position"],
                        related=[req.version], question=card["question"])
        return dict(key=key, action=req.action, draft=req.version, question=card["question"],
                    **_review(req, last))
    card = cards[req.key]
    related = [r["version"] for r in rows if r["key"] == req.key]
    base = dict(key=req.key, question=card["question"], related=related)
    if req.action != "写":
        reason = card["reason"] if card["suggest"] == req.action else {
            "追": "补做另一窗口的同口径对照，核查本次发现是否反转。",
            "存": "下一期有效观测补齐后，与本题当前结果对照。",
            "弃": "本题未增加读者认识，停止跟进。"}[req.action]
        return dict(**base, action=req.action, reason=reason)
    if not req.layout:
        raise PermissionError
    doc, token = _draft(card, req.layout, day, synthetic, binding)
    position = _position(card)
    if any(e.get("veto") == position for e in rows):
        return dict(**base, action="弃", reason="作者已否决这项判断，换图不能重新采用。")
    match = next((e for e in reversed(rows) if e.get("token") == token), None)
    if match:
        return dict(**base, action="弃", reason=f"与第 {match['version']} 版图文重复，未生成新稿。")
    return dict(**base, action="写", reason=card["reason"], claim=req.layout.claim,
                counter=card["counter"], takeaway=card["takeaway"], layout=req.layout.model_dump(),
                token=token, basis=binding, position=position, reference=card.get("reference"),
                sources=checksum(card["figures"][:req.layout.charts]), corrected=card.get("corrects"),
                finding=checksum(card["finding"]),
                original=card["finding"] if req.key in meeting_copy.QUESTIONS else None, article=checksum(doc))


def _view(cards, rows, stamp, binding, day, synthetic, model):
    result = dict(stamp=stamp, day=day, synthetic=synthetic, publishable=False, history=[], cards=[])
    vetoes = {e["veto"] for e in rows if "veto" in e}
    for card in cards.values():
        detail = {k: card[k] for k in ("key", "question", "genre", "puzzle", "finding", "counter", "limit",
                                       "reason", "suggest", "claims", "takeaway", "corrects", "as_of") if k in card}
        detail.update(charts=len(card.get("figures", [])), humor=bool(card.get("joke")))
        if card.get("claims") and _position(card) in vetoes:
            detail.update(suggest="弃", claims=[], reason="作者已否决本题判断，须有新证据再议。")
        result["cards"].append(detail)
    for row in rows:
        valid = row["key"] in cards
        restorable = (valid and row["action"] == "写" and row["basis"] == binding
                      and row["position"] not in vetoes and row["reference"] == cards[row["key"]].get("reference"))
        item = {k: row[k] for k in ("version", "action", "related", "restored", "draft") if k in row}
        if valid and "reference" in row and row["reference"] != cards[row["key"]].get("reference"):
            valid = False
        if valid or row["key"] == "custom" and not model:
            item.update(question=row["question"], reason=row.get("reason", ""))
        else:
            item.update(question="原题已隔离", reason="请在原入口重新核验依据。")
        result["history"].append(dict(item, restorable=restorable))
    if not rows or rows[-1]["action"] not in ("写", "复核", "终审"):
        return result
    last = rows[-1]
    version = last.get("draft", last["version"])
    if not result["history"][version-1]["restorable"]:
        result["history"][-1]["reason"] = "原依据或接收方已变，本版已失效。"
        return result
    draft = rows[version-1]
    card = cards[draft["key"]]
    doc, token = _draft(card, meeting_reader.Layout.model_validate(draft["layout"]), day, synthetic, binding)
    if token == draft["token"]:
        result.update(version=version, state=last["action"], article=doc)
        if not model:
            if last["action"] in ("复核", "终审"):
                result["review"] = (last if last["action"] == "复核" else rows[-2])["review"]
            result.update(html=meeting_reader.page(meeting_reader.render(doc)), claim=draft["claim"],
                          trace=dict(batch=binding["batch"], dates=[card["as_of"]] if "as_of" in card else binding["dates"],
                                     plots=card["figures"][:draft["layout"]["charts"]],
                                     figures=draft["sources"], question=card["question"], counter=card["counter"],
                                     reference=card.get("reference"), corrected=draft["corrected"],
                                     previous_finding=card.get("prior")))
    return result


def run(home, request, data, day, *, synthetic, channel, generation, guard, archives=lambda: (), model=False):
    if model:
        request = Proposal.model_validate(request)
    req = Request.model_validate(request.model_dump() if model else request)
    with refresh_lock(home):
        rows = _load(home)
        facts = meeting_facts.count(data["days"], day)
        history = list(archives())
        binding = dict(batch=data["digest"], dates=facts["dates"], channel=channel, generation=generation,
                       facts=checksum(facts), synthetic=synthetic)
        cards = {c["key"]: c for c in meeting_copy.deck(deepcopy(facts), deepcopy(history))}
        meeting_facts.check_figures(facts, cards, history)
        vetoes = {e["veto"] for e in rows if "veto" in e}
        for key, card in cards.items():
            previous = next((e for e in reversed(rows) if e["key"] == key and e["action"] == "写"
                             and e["basis"]["batch"] != binding["batch"]), None)
            if (key in meeting_copy.QUESTIONS and previous and card["suggest"] == "写"
                    and previous["position"] not in vetoes and previous["finding"] != checksum(card["finding"])):
                card["corrects"] = previous["version"]
                card["prior"] = previous["original"]

        def stamp():
            return checksum([binding, cards, rows[-1] if rows else None])

        def verify():
            if guard() != generation or list(archives()) != history:
                raise PermissionError
        if req.action != "查看":
            if req.stamp != stamp():
                raise PermissionError
            event = _decision(req, cards, rows, day, synthetic, binding)
            verify()
            _append(home, rows, event)
        result = _view(cards, rows, stamp(), binding, day, synthetic, model)
        verify()
        return result


def studio(root, body):
    day, digest = body["day"], body["digest"]
    synthetic = os.environ.get("QUANTPACT_MEETING_REHEARSAL") == "1"

    def recipient():
        values = [os.getenv("QUANTPACT_MEMORY_"+k) for k in ("ACCOUNT", "HOST", "MODEL")]
        return [*values, os.getenv("QUANTPACT_DAILY_ACCOUNT", values[0])]

    identity = recipient()
    base, current = scope(root, "studio", [identity, synthetic])

    def guard():
        if recipient() != identity:
            raise PermissionError
        return [memory._generation(root / "latest.json"), current()]

    generation = guard()
    data, _ = checked_source(root, day, digest)
    home = studio_files.folder(base, day, create=True)
    return run(home, body["request"], data, day, synthetic=synthetic, channel="studio",
               archives=lambda: memory.historical(root, day, None, synthetic=synthetic),
               generation=generation, guard=guard)
