"""Private, per-attempt evidence. The manifest detects changes, not a hostile owner."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .local_io import _write_json, atomic_output, private_bytes
from .research_api import ResearchError
from .research_datasets import private_dir

FILES = ("input.json", "analysis.py", "environment.json", "result.json")


@dataclass(frozen=True)
class ResearchRun:
    path: Path
    request: dict
    code: str
    environment: dict
    result: dict
    snapshot: dict


class EvidenceError(ResearchError):
    def __init__(self, component):
        super().__init__("EVIDENCE_CHANGED")
        self.component = component


def write_text(path, text):
    with atomic_output(path) as stream:
        stream.write(text.encode())


def initialize(folder, state):
    _write_json(folder / "manifest.json", dict(schema_version=1, run_id=folder.name,
                batch_digest=state["batch_digest"], image=state["image"], attempts={},
                synthetic=state["synthetic"], allow_reader_draft=state["allow_reader_draft"]))
    for name, title in (("question", "研究问题"), ("methodology", "研究方法"), ("report", "待复核")):
        write_text(folder / (name+".md"), "# "+title+"\n")


def manifest(folder):
    try:
        obj = json.loads(private_bytes(private_dir(folder) / "manifest.json"))
        if obj["schema_version"] not in (1, 2) or obj["run_id"] != folder.name:
            raise ValueError
        return obj
    except (OSError, KeyError, TypeError, ValueError):
        raise EvidenceError("manifest.json") from None


def finalize(folder, attempt, status):
    index = manifest(folder)
    key = str(attempt)
    if key in index["attempts"]:
        return
    path = private_dir(folder / f"attempt-{attempt:02d}")
    private_dir(path / "charts", create=True)
    _write_json(path / "verification.json", {"status": "unchecked"})
    entry = dict(status=status)
    if status != "INTERRUPTED":
        entry["digests"] = {name: sha256(private_bytes(path/name)).hexdigest() for name in FILES}
        req = json.loads(private_bytes(path/"input.json"))
        entry["dataset_id"] = req["dataset_id"]
        entry["replay_of"] = req["replay_of"]
    index["attempts"][key] = entry
    _write_json(folder/"manifest.json", index)
    refresh_notes(folder)


def refresh_notes(folder):
    notes = {"question": "# 研究问题\n", "methodology": "# 研究方法\n"}
    for number, entry in manifest(folder)["attempts"].items():
        if "digests" not in entry:
            continue
        path = private_dir(folder / f"attempt-{int(number):02d}")
        body = private_bytes(path/"input.json")
        if sha256(body).hexdigest() != entry["digests"]["input.json"]:
            raise EvidenceError("input.json")
        req = json.loads(body)
        for field in notes:
            notes[field] += f"\n## 尝试 {number}\n\n{req[field]}\n"
    for field, text in notes.items():
        write_text(folder / (field+".md"), text)


def read(folder, attempt):
    index = manifest(folder)
    if type(attempt) is not int or not 1 <= attempt <= 10:
        raise ResearchError("NOT_REPRODUCIBLE")
    entry = index["attempts"].get(str(attempt))
    if not entry or entry["status"] != "completed":
        raise ResearchError("NOT_REPRODUCIBLE")
    component = "attempt"
    try:
        path = private_dir(folder / f"attempt-{attempt:02d}")
        files = {}
        for component in FILES:
            raw = private_bytes(path/component)
            if sha256(raw).hexdigest() != entry["digests"][component]:
                raise ValueError
            files[component] = raw
        component = "input.json"
        request = json.loads(files[component])
        did = request["dataset_id"]
        if (request.get("design") is not None and index["schema_version"] != 2):
            raise ValueError
        if (request["run_id"] != folder.name or request["attempt"] != attempt
                or request["batch_digest"] != index["batch_digest"] or did != entry["dataset_id"]
                or request["code_digest"] != entry["digests"]["analysis.py"]
                or not re.fullmatch("[0-9a-f]{64}", did)):
            raise ValueError
        component = "environment.json"
        env = json.loads(files[component])
        if env["image"] != index["image"]:
            raise ValueError
        component = "snapshot"
        data = private_bytes(folder / (did+".json"))
        if sha256(data).hexdigest() != did:
            raise ValueError
        snap = json.loads(data)
        meta = snap["manifest"]
        if meta["run_id"] != folder.name or meta["batch_digest"] != request["batch_digest"]:
            raise ValueError
        return ResearchRun(path, request, files["analysis.py"].decode(), env,
                           json.loads(files["result.json"]), snap)
    except (OSError, KeyError, TypeError, ValueError, ResearchError):
        raise EvidenceError(component) from None


def retain(folder):
    """Copy only referenced evidence into a separate private, atomically installed archive."""
    index = manifest(folder)
    base = private_dir(folder.parent/"retained", create=True)
    target = base/folder.name
    if target.exists():
        agenda = folder / "agenda.json"
        if agenda.exists() and (not (target / agenda.name).exists()
                                or private_bytes(agenda) != private_bytes(target / agenda.name)):
            raise EvidenceError(agenda.name)
        if manifest(target) != index:
            raise EvidenceError("manifest.json")
        for n, entry in index["attempts"].items():
            if entry["status"] == "completed":
                read(target, int(n))
        return target
    with TemporaryDirectory(dir=base) as scratch:
        staged = private_dir(Path(scratch)/folder.name, create=True)
        def copy(relative):
            body = private_bytes(folder/relative)
            with (staged/relative).open("xb") as output:
                output.write(body)
            (staged/relative).chmod(0o400)
        for name in ("manifest.json", "question.md", "methodology.md", "report.md", "reader-draft.md", "agenda.json"):
            if (folder/name).exists():
                copy(name)
        for number, entry in index["attempts"].items():
            num = int(number)
            sub = Path(f"attempt-{num:02d}")
            private_dir(folder/sub)
            private_dir(staged/sub, create=True)
            private_dir(staged/sub/"charts", create=True)
            for name in (*FILES, "verification.json", "report.md", "reader-draft.md"):
                if (folder/sub/name).exists():
                    copy(sub/name)
            if "dataset_id" in entry:
                did = entry["dataset_id"]
                if not re.fullmatch("[0-9a-f]{64}", did):
                    raise EvidenceError("snapshot")
                if not (staged/(did+".json")).exists():
                    copy(did+".json")
                if sha256(private_bytes(staged/(did+".json"))).hexdigest() != did:
                    raise EvidenceError("snapshot")
            if entry["status"] == "completed":
                read(staged, num)
        staged.rename(target)
    return target
