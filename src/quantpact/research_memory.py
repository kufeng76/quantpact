"""Owner decisions over retained experiments. No model-callable write or grant path."""
from datetime import datetime, timezone
import json
import os
import secrets
import unicodedata
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, TypeAdapter

from . import research_agenda, research_runs, research_verify, studio_files
from .common import checksum
from .daily_policy import DailyPolicy, ModelId, _read, allowed_account
from .daily_types import DailyModel, Id, Text
from .local_io import refresh_lock, _write_json, private_bytes
from .research_api import ResearchError, checked_source
from .research_datasets import SUMMARY
from .research_design import review

Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Revision = Annotated[int, Field(ge=1, le=99999999)]


Followup = Literal["sample", "control", "counterexample", "update"]


class Target(DailyModel):
    account: Id
    host: Id
    model: ModelId


class Reference(DailyModel):
    ref: Key
    version: Revision


class DailyRequest(Reference):
    followup: Followup | None = None


class Origin(DailyModel):
    run_id: Annotated[str, Field(pattern=r"^[0-9a-f]{24}$")]
    card_id: research_agenda.CardId
    profile: Text
    hypothesis: Text
    counterexample: Text
    correction: Text
    next_question: Text
    researcher: Text


class Approval(DailyModel):
    target: Target
    expires_at: AwareDatetime
    reviewer: Text
    method: Text
    independent: Literal[True]
    isolation: Literal["separate_session", "human"]
    expected: dict
    subject: Literal["volume_breadth", "both_up", "turnover_median", "majority", "volume_up"]
    use: Literal["current", "historical"]


class Action(Reference):
    action: Literal["read", "confirm", "export", "reject", "revoke", "restore"]
    reason: Text | None = None
    restore_version: Revision | None = None
    preview: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


def now():
    return datetime.now(timezone.utc)


def client():
    # Supplied by the trusted launcher only. Never infer a recipient from tool arguments.
    try:
        target = Target(**{k: os.environ["QUANTPACT_MEMORY_" + k.upper()] for k in ("account", "host", "model")})
    except (KeyError, ValueError):
        raise PermissionError from None
    if os.environ.get("QUANTPACT_DAILY_ACCOUNT", target.account) != target.account:
        raise PermissionError
    return target


def _home(root, create=False):
    return studio_files.folder(root.parent, "research", "memory-v1", create=create)


def _events(home, ref):
    directory = studio_files.folder(home, studio_files.identifier(ref))
    history = []
    for i, path in enumerate(sorted(directory.glob("*.json")), 1):
        row = studio_files.read(path)
        if (path.name != f"{i:08d}.json" or row["version"] != i or row["ref"] != ref
                or row["previous"] != (checksum(history[-1]) if history else None)):
            raise PermissionError
        history.append(row)
    if not history:
        raise PermissionError
    # A partial restore must never turn deletion of a revocation into approval.
    head = json.loads(private_bytes(studio_files.folder(home, "heads") / (ref + ".json")))
    if head != [len(history), checksum(history[-1])]:
        raise PermissionError
    return history


def _append(home, ref, history, action, **payload):
    directory = studio_files.folder(home, ref, create=True)
    version = len(history) + 1
    event = dict(ref=ref, version=version, action=action, at=now().isoformat(),
                 previous=checksum(history[-1]) if history else None, **payload)
    studio_files.write(directory / f"{version:08d}.json", event)
    _write_json(studio_files.folder(home, "heads", create=True) / (ref + ".json"), [version, checksum(event)])
    return Reference(ref=ref, version=version).model_dump()


def _source(root, origin):
    """Resolve a linked question and its ancestors from the sealed, closed grant."""
    directory = studio_files.folder(root.parent, "research", "retained", origin.run_id)
    index = research_runs.manifest(directory)
    book = research_agenda._read(directory / "agenda.json", index)
    card = research_agenda._get(book.cards, origin.card_id)
    chain = []
    seen = set()
    while True:
        if card.id in seen or not card.completed_attempt or card.completed_attempt <= card.attempts_before:
            raise PermissionError
        seen.add(card.id)
        record = research_runs.read(directory, card.completed_attempt)
        meta = record.snapshot["manifest"]
        p = card.proposal
        if (record.request["replay_of"] is not None or meta["dataset"] != SUMMARY or p.gap
                or p.question != record.request["question"] or p.methodology != record.request["methodology"]
                or meta["as_of"] != card.as_of or p.observations != meta["observations"]):
            raise PermissionError
        replay = research_verify.latest_match(record)
        if chain:
            child = chain[-1]
            if (child["parent_attempt"] != card.completed_attempt or child["parent_replay"] != replay
                    or child["metric"] not in record.result["result"]["metrics"]):
                raise PermissionError
        chain.append(dict(start=meta["dates"][0], card=card.id, question=p.question, method=p.methodology, at=card.created,
                          attempt=card.completed_attempt, replay=replay, parent_attempt=p.attempt,
                          parent_replay=card.parent_replay, metric=p.metric, metrics=record.result["result"]["metrics"],
                          code_digest=record.request["code_digest"], method_review=review(record)["status"]))
        if len(chain) == 1:
            selected = record
        if not p.parent:
            break
        card = research_agenda._get(book.cards, p.parent)
    attempts = [dict(attempt=int(k), status=v["status"], replay_of=v.get("replay_of"))
                for k, v in sorted(index["attempts"].items(), key=lambda pair: int(pair[0]))]
    evidence = [directory / "manifest.json", directory / "agenda.json"]
    for step in chain:
        for number in (step["attempt"], step["replay"]):
            evidence.extend(directory / f"attempt-{number:02d}" / name for name in research_runs.FILES)
            evidence.append(directory / (index["attempts"][str(number)]["dataset_id"] + ".json"))
    return selected, dict(chain=chain[::-1], attempts=attempts, synthetic=index["synthetic"],
                          reader=index["allow_reader_draft"], seal=checksum([index, book.model_dump()]),
                          generation=checksum([_generation(path) for path in evidence]))


def _window(data, day, source):
    # Rechecks change bookkeeping on reused dates. Bind the observations and gaps,
    # not the fetch timestamps or rows outside the referenced windows.
    start = min(step["start"] for step in source["chain"])
    return checksum([data["source"], {d: rows for d, rows in data["days"].items() if start <= d <= day},
                     sorted(d for d in data["empty"] if start <= d <= day),
                     sorted(d for d, v in data.get("day_audit", {}).items()
                            if start <= d <= day and v.get("outcome") == "incomplete")])


def create(root, origin):
    record, source = _source(root, origin)
    day = record.snapshot["manifest"]["as_of"]
    data, _ = checked_source(root, day, record.request["batch_digest"])
    ref = secrets.token_hex(16)
    home = _home(root, True)
    with refresh_lock(home):
        return _append(home, ref, [], "record", origin=origin.model_dump(), source=source,
                       as_of=day, window=_window(data, day, source), batch=record.request["batch_digest"])


def _generation(path):
    if path.is_symlink():
        raise PermissionError
    if not path.exists():
        return None
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_ctime_ns]


def _rights(root, first, grant, *, export=False):
    from .daily_controller import daily_root
    from .daily_article import READER_ACTIONS

    target = grant.target
    private = daily_root()
    policy = DailyPolicy(private, target.account, target.model)

    def stamp():
        return checksum([str(private.resolve()), *(_generation(private / name) for name in
                         ("operator.json", "wechat-draft.json", "mock-draft.json")), _generation(root / "latest.json")])

    before = stamp()
    settings = _read(private)
    synthetic = first["source"]["synthetic"]
    if (not synthetic and target.account == "synthetic" or synthetic != (settings.mode == "rehearsal")
            or settings.paused or grant.expires_at <= now() or not first["source"]["reader"]):
        raise PermissionError
    actions = ["local_research", "autonomous_research", "reader_draft", "model_summary"]
    if export:
        actions.extend(READER_ACTIONS)
    if not synthetic and not all(allowed_account(policy, a, now()) for a in actions):
        raise PermissionError
    historical = grant.use == "historical"
    data, _ = checked_source(root, first["as_of"], first["batch"], discovery=historical)
    if (not historical and max(data["days"]) != first["as_of"]
            or first["as_of"] not in data["days"] or _window(data, first["as_of"], first["source"]) != first["window"]):
        raise PermissionError
    if before != stamp():
        raise PermissionError
    return before


def _resolve(root, first, grant):
    from .research_projection import project

    record, source = _source(root, Origin.model_validate(first["origin"]))

    def identity(value):
        return "".join(unicodedata.normalize("NFKC", value).casefold().split())

    if (source != first["source"] or not grant.independent
            or identity(grant.reviewer) == identity(first["origin"]["researcher"])
            or review(record)["status"] == "inconsistent"
            or checksum(grant.expected) != checksum(record.result["result"])):
        raise PermissionError
    return project(record, grant.subject, grant.use, source["synthetic"])


def _current(home, request):
    events = _events(home, request.ref)
    if events[-1]["version"] != request.version:
        raise PermissionError
    return events


def approve(root, request, grant):
    """Explicit local grant for one retained result. Never implied by the research budget."""
    home = _home(root)
    with refresh_lock(home):
        history = _current(home, request)
        first = history[0]
        if history[-1]["action"] not in ("record", "restore", "revoke"):
            raise PermissionError
        projection = _resolve(root, first, grant)
        if history[-1]["action"] == "restore" and history[-1]["subject"] != grant.subject:
            raise PermissionError
        binding = _rights(root, first, grant)
        return _append(home, request.ref, history, "approve", grant=grant.model_dump(mode="json"),
                       projection=checksum(projection), binding=binding)


def _material(root, events, *, export=False, recipient=None, stdio=False, observe=True):
    first, last = events[0], events[-1]
    if last["action"] not in ("approve", "confirm"):
        raise PermissionError
    release = events[-2] if last["action"] == "confirm" else last
    grant = Approval.model_validate_json(json.dumps(release["grant"]))
    if stdio and not first["source"]["synthetic"]:
        # The standard input adapter cannot attest the current model. Live material requires the owner hook.
        raise PermissionError
    path = studio_files.folder(_home(root), "heads") / f"{first['ref']}-{release['version']}.invalid"
    if path.exists() or path.is_symlink():
        raise PermissionError
    try:
        actual = recipient or client()
        if actual != grant.target:
            raise PermissionError
    except PermissionError:
        # Do not let a missing launch configuration revoke another user's real grant.
        if (observe and not stdio and
                (recipient or all(os.getenv("QUANTPACT_MEMORY_"+k) for k in ("HOST", "ACCOUNT", "MODEL")))):
            studio_files.write(path, dict(reason="recipient_changed", at=now().isoformat()))
        raise
    projection = _resolve(root, first, grant)
    if release["binding"] != _rights(root, first, grant, export=export) or checksum(projection) != release["projection"]:
        raise PermissionError
    return dict(ref=first["ref"], version=release["version"], **projection)


def _feedback(ref):
    from .daily_controller import daily_root

    path = studio_files.folder(daily_root(), "research-returns", ref)
    return [studio_files.read(item) for item in sorted(path.glob("*.json"))]


def _copies(ref, material):
    from .daily_controller import daily_root

    copies = []
    for path in sorted(studio_files.folder(daily_root(), "research-notes", ref).glob("*.json")):
        note = studio_files.read(path)
        valid = (material and note["ref"] == ref and note["version"] == material["version"]
                 and note["article"] == checksum(material))
        copies.append(dict(version=note["version"], status="active" if valid else "invalid"))
    return copies


def receive(root, request, *, followup=None, recipient=None, daily=False):
    """Recipient boundary. No private text, source paths, execution metadata or model-supplied prose."""
    from .daily_controller import daily_root

    home = _home(root)
    if not home.exists():
        raise PermissionError
    with refresh_lock(home):
        events = _events(home, request.ref)
        release = events[-2] if events[-1]["action"] == "confirm" else events[-1]
        if request.version != release["version"]:
            raise PermissionError
        public = _material(root, events, recipient=recipient, stdio=recipient is None)
        if daily:
            # A separate review copy. Never attach untracked prose to a daily job.
            private = daily_root()
            private.mkdir(mode=0o700, parents=True, exist_ok=True)
            notes = studio_files.folder(private, "research-notes", request.ref, create=True)
            path = notes / f"{request.version:08d}.json"
            row = dict(**request.model_dump(), article=checksum(public))
            if not path.exists():
                studio_files.write(path, row)
            elif studio_files.read(path) != row:
                raise PermissionError
        if followup is not None:
            if not daily:
                raise PermissionError
            followup = TypeAdapter(Followup).validate_python(followup)
            directory = studio_files.folder(private, "research-returns", request.ref, create=True)
            path = directory / f"{request.version:08d}-{followup}.json"
            if not path.exists():
                studio_files.write(path, dict(**request.model_dump(), reason=followup, at=now().isoformat()))
            return {"queued": True}
        return public


def operate(root, request):
    """Authenticated local workbench. Every change names the last observed revision."""
    from .research_projection import reader

    home = _home(root)
    with refresh_lock(home):
        history = _current(home, request)
        last = history[-1]
        action = request.action
        if action == "read":
            result = dict(history=history, feedback=_feedback(request.ref), status=last["action"])
            if last["action"] in ("approve", "confirm"):
                try:
                    material = _material(root, history)
                except (OSError, ValueError, ResearchError, KeyError):
                    result["status"] = "invalid"
                else:
                    result.update(material=material, preview=checksum([last, material]))
            result["copies"] = _copies(request.ref, result.get("material"))
            return result
        if action in ("reject", "revoke"):
            if not request.reason:
                raise ValueError
            return _append(home, request.ref, history, action, reason=request.reason)
        if action == "restore":
            n = request.restore_version
            if not n or n > len(history) or history[n-1]["action"] not in ("approve", "confirm"):
                raise ValueError
            release = history[n-2] if history[n-1]["action"] == "confirm" else history[n-1]
            return _append(home, request.ref, history, action, from_version=n,
                           restored_projection=release["projection"], subject=release["grant"]["subject"])
        material = _material(root, history, export=True)
        if request.preview != checksum([last, material]):
            raise PermissionError
        if action == "confirm" and last["action"] == "approve":
            return _append(home, request.ref, history, action, preview=request.preview)
        if action == "export" and last["action"] == "confirm":
            return dict(markdown=reader(material))
        raise PermissionError


def library(root):
    home = _home(root)
    if not home.exists():
        return []
    with refresh_lock(home):
        results = []
        for directory in sorted(home.glob("?"*32)):
            events = _events(home, directory.name)
            last = events[-1]
            status = last["action"]
            if status in ("approve", "confirm"):
                try:
                    _material(root, events, observe=False)
                except (OSError, ValueError, ResearchError, KeyError):
                    status = "invalid"
            results.append(dict(ref=directory.name, version=last["version"], status=status,
                                question=events[0]["source"]["chain"][0]["question"], day=events[0]["as_of"]))
        return results


def main():
    import argparse
    import sys
    from .market import ROOT
    parser = argparse.ArgumentParser(description="仅供本机作者。标准输入接收私有 JSON，不能注册为模型工具。")
    parser.add_argument("operation", choices=("record", "approve", "list", "review"))
    op = parser.parse_args().operation
    if op == "list":
        result = library(ROOT)
    elif op == "record":
        result = create(ROOT, Origin.model_validate_json(sys.stdin.read()))
    elif op == "review":
        result = operate(ROOT, Action.model_validate_json(sys.stdin.read()))
    else:
        body = json.load(sys.stdin)
        result = approve(ROOT, Reference.model_validate(body["reference"]),
                         Approval.model_validate_json(json.dumps(body["approval"])))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()


def historical(root, day, recipient, *, synthetic):
    """Only confirmed historical projections. Enumeration cannot alter a recipient's grant."""
    home = _home(root)
    if not home.exists():
        return []
    results = []
    with refresh_lock(home):
        for directory in sorted(home.glob("?"*32)):
            try:
                events = _events(home, directory.name)
                first = events[0]
                if (events[-1]["action"] != "confirm" or first["as_of"] > day
                        or first["source"]["synthetic"] != synthetic or events[-2]["grant"]["use"] != "historical"):
                    continue
                results.append(_material(root, events, recipient=recipient, observe=False))
            except (OSError, ValueError, KeyError, ResearchError):
                continue
    return results
