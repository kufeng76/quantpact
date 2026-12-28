"""Explicit R29 synthetic trials through an inherited controller socket only."""
import argparse
import base64
from datetime import datetime, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import sys
import time
from uuid import uuid4

from PIL import Image
from quantpact import daily_article, daily_composition as writing, studio_store
from quantpact.daily_jobs import DailyJobs
from quantpact.daily_types import Article29, Bundle, Evidence
from quantpact.research_api import ResearchError

if __package__:
    from . import run, score
else:
    import run
    import score

ROOT = run.ROOT
MODEL = "deepseek-account:deepseek-flash"
LEGACY_MODEL = "talkweb:DeepSeek-V4.1-Flash-1214-10-std"
FROZEN = "27d1d89ca8f2c0aef2ddd9dbe9ce0b524c4cb7c946da8b8d7853a2484ea0a5bd"


def check(valid):
    if not valid:
        raise ValueError("quality invariant")


def invalid(_):
    raise ValueError("invalid JSON")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class StreamFailure(Exception):
    pass


class Controller:
    model = MODEL

    def __init__(self, sock, identity):
        check(sock.family == socket.AF_UNIX and sock.type == socket.SOCK_STREAM
              and not sock.getsockname() and not sock.getpeername())
        self.sock = sock
        self.identity = identity
        self.changed = False
        self.synchronized = True

    def verify(self):
        try:
            if not self.changed and self.identity == current():
                return
        except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError):
            pass
        self.changed = True
        raise PermissionError

    @staticmethod
    def failure(exc):
        if isinstance(exc, StreamFailure):
            return str(exc)
        if isinstance(exc, TimeoutError):
            return "timeout"
        if isinstance(exc, PermissionError):
            return "route"
        return "network" if isinstance(exc, OSError) else "invalid"

    def complete(self, step, call):
        check(self.synchronized and step["stage"] == call["stage"] and step["prompt"])
        call["id"] = uuid4().hex
        call["model"] = self.model
        request = dict(model=self.model, id=call["id"], prompt=step["prompt"], stage=call["stage"])
        deadline = time.monotonic() + min(240, step["expires_ms"]/1000 - time.time())

        def remaining():
            seconds = deadline - time.monotonic()
            if seconds <= 0 or time.time()*1000 >= step["expires_ms"]:
                raise TimeoutError
            return seconds

        # A partial or late frame could otherwise be consumed by the next case.
        self.synchronized = False
        remaining()
        self.verify()
        self.sock.settimeout(remaining())
        self.sock.sendall(json.dumps(request, ensure_ascii=False).encode()+b"\n")
        data = bytearray()
        while b"\n" not in data:
            self.sock.settimeout(remaining())
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError
            data.extend(chunk)
            check(len(data) <= 262144)
        check(data.endswith(b"\n") and data.count(b"\n") == 1)
        reply = json.loads(data.decode(), parse_constant=invalid, object_pairs_hook=unique_object)
        remaining()
        if reply == {"error": "unavailable"}:
            self.synchronized = True
            raise ConnectionError
        if reply.get("model") != self.model or reply.get("id") != call["id"]:
            raise PermissionError
        if reply.keys() == {"id","model","error"} and reply["error"] in ("refused","empty_timeout"):
            self.verify()
            self.synchronized = True
            raise StreamFailure(reply["error"])
        check(reply.keys() <= {"model", "id", "text", "usage"})
        usage = reply.get("usage", {})
        check(type(usage) is dict and usage.keys() <= {"input", "output"}
              and all(type(n) is int and n >= 0 for n in usage.values()))
        call["usage"] = usage
        text = reply["text"]
        self.synchronized = True
        # host.ts counts UTF-16 code units before JSON.parse. No fence removal.
        check(type(text) is str and len(text.encode("utf-16-le")) <= 64000)
        payload = json.loads(text, parse_constant=invalid, object_pairs_hook=unique_object)
        check(type(payload) is dict)
        self.verify()
        remaining()
        return payload


def head():
    def git(*args):
        env = {k: os.environ[k] for k in ("HOME", "TMPDIR")}
        return subprocess.check_output(["/usr/bin/git", *args], cwd=ROOT, env=env, text=True,
                                       stderr=subprocess.DEVNULL).strip()

    check(Path(sys.prefix) == ROOT/".venv")
    check(not git("status", "--porcelain", "--untracked-files=all"))
    return git("rev-parse", "HEAD")


def environment():
    check(ROOT.parts[-4:] == ("code", "quantpact-dev", "round-29", "quantpact") and Path.cwd() == ROOT)
    for name in ("HOME", "DSH_HOME", "TMPDIR"):
        path = Path(os.environ[name])
        check(ROOT/"var" in path.parents and path.resolve() == path and path.is_dir())
    check(os.getenv("PYTHON_KEYRING_BACKEND") == "keyring.backends.null.Keyring")
    check(not any(k in os.environ for k in ("QUANTPACT_DAILY_ROOT", "TUSHARE_TOKEN", "TUSHARE_PRO_TOKEN",
                                             "OPENAI_API_KEY", "DEEPSEEK_API_KEY", "PYTHONPATH", "GIT_DIR")))


def validate_engine(info, *, replay=False):
    model = info["model"]
    check((model == MODEL and "version" in info or replay and model == LEGACY_MODEL)
          and info.keys() <= {"model", "version", "system", "machine"}
          and all(re.fullmatch(r"[a-zA-Z0-9._+-]{1,80}", v) for k, v in info.items() if k != "model"))
    return info


def engine():
    path = ROOT/"var/q29e/host.json"
    check(path.resolve() == path and path.is_file())
    return validate_engine(json.loads(path.read_text(), object_pairs_hook=unique_object))


def current():
    return dict(engine=engine(), manifest=FROZEN, head=head())


def samples():
    check(score.VERSION == FROZEN and run.PLAN == json.loads(score.MANIFEST))
    cases = {c["id"]: c for c in [*run.PLAN["normal"], run.PLAN["auto"]]}
    baseline = json.loads(Path(__file__).with_name("model-first.json").read_text())
    check(list(cases) == [r["id"] for r in baseline])
    batches = {key: run.checksum(run.batch(case)) for key, case in cases.items()}
    check(batches == {r["id"]: r["batch"] for r in baseline})
    return cases, batches


def preview(path, expected):
    html = path.read_bytes()
    check(score.digest(html) == expected and score.labelled(html))
    images = re.findall(rb'src="data:image/png;base64,([^"]+)"', html)
    check(len(images) == len(set(images)) == 4)
    for data in images:
        with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as image:
            check(image.format == "PNG" and image.width >= 1600)
            image.verify()


def replay_authoring(saved, calls, evidence, outline, model, source):
    first, binding = saved(1, "copy")
    draft = first
    for call in calls:
        check(binding == {"model": model} and re.fullmatch("[a-f0-9]{64}", draft["receipt"]))
        if call["revision"] == len(calls):
            check(not call["feedback"] and draft.keys() == {"article", "prose", "request_critique", "receipt"})
            return draft
        # Recompute each rejection, then enforce the controller's original and current repair scope.
        check(draft.keys() == {"feedback", "working", "receipt"} and draft["feedback"])
        try:
            writing.compose(evidence, outline, writing.parse_prose(draft["working"]), source=source)
        except writing.WriterError as error:
            check(error.feedback == draft["feedback"]
                  and sorted({f["code"] for f in error.feedback}) == call["feedback"])
        else:
            raise ValueError("missing writing failure")
        repaired, binding = saved(call["revision"]+1, "repair")
        working = repaired["working"] if "feedback" in repaired else repaired["prose"]
        changes = {k: v for k, v in working.items() if draft["working"].get(k) != v}
        # A still-invalid response may repeat a permitted value. Verify that a
        # nonempty scoped patch could produce even that unchanged checkpoint.
        if changes:
            check(run.daily_controller._patch(draft, {"changes": changes}, first) == working)
        else:
            for key in run.daily_controller._repair_scope(draft, first).keys() & working.keys():
                try:
                    check(run.daily_controller._patch(draft, {"changes": {key: working[key]}}, first) == working)
                    break
                except run.daily_controller.JobError:
                    continue
            else:
                raise ValueError("missing scoped repair")
        draft = repaired


def _ruling_replay(saved, body, facts, review, expected, deferred, r, restored):
    """Rebuild the scope from both desks, independently of the stored ruling."""
    from quantpact import daily_ruling, daily_sentence

    plan = daily_ruling.casebook(body, facts["payload"], review["editor"])
    keys = {"receipt", "critique", "coverage", "editor", "edits"}
    edits = {"ruling": review["edits"]["ruling"]}
    if "pairs" in restored:
        keys.add("pairs")
        edits["pairs"] = restored["pairs"]
    check(review["edits"] == edits and isinstance(edits["ruling"], list))
    patches = edits["ruling"]
    check(all(item.keys() == {"id", "replacement"} and type(item["id"]) is int
              and isinstance(item["replacement"], str) for item in patches))
    check([item["id"] for item in patches] == plan["targets"])
    if plan["targets"]:
        keys.add("ruling_coverage")
        call, = [c for c in deferred if c["revision"] == r]
        reading, binding = saved(r, "reading")
        check(binding == expected and call["copy_digest"] == body["copy_digest"]
              and re.fullmatch("[a-f0-9]{64}", call["receipt"])
              and reading == dict(receipt=call["receipt"], editor=review["editor"],
                                  coverage=review["coverage"], casebook=plan))
        check(review["ruling_coverage"] == daily_sentence.markers(body | {"casebook": plan}, "ruling"))
        expected["desk"] = "ruling"
    else:
        check(plan["fixed"] and not any(c["revision"] == r for c in deferred))
    check(review.keys() == keys)
    return plan, patches


def validate_redraft(folder, row):
    """Replay every charged submission through the final independent review, including first-pass success."""
    model = validate_engine(row["engine"], replay=True)["model"]
    original, rev = row["calls"], row["revision"]
    dual = row.get("layout") == "dual" and any("desk" in c for c in original)
    ruling = dual and row.get("protocol") in (4, 5)
    deferred = [c for c in original if "deferred" in c]
    check(len(deferred) <= (3 if ruling else 0) and all(
        c["deferred"] is True and c.get("desk") == "editor" and c["stage"] == "critique"
        and "objections" not in c and "recovered" not in c for c in deferred))
    calls = [c for c in original if c.get("desk") != "facts" and "recovered" not in c and "deferred" not in c]
    check(len(original) <= (15 if ruling else 12) and len({c["id"] for c in original}) == len(original)
          and all(re.fullmatch("[0-9a-f]{32}", c["id"]) for c in original))
    lost = [c for c in original if "recovered" in c]
    check(len(lost) <= 1 and all(c["recovered"] is True and c["failure"] == "empty_timeout"
          and c["stage"] == "critique" and (c["desk"] in ("facts", "editor") or ruling and c["desk"] == "ruling") for c in lost))
    attempts = [c for c in original if "recovered" not in c]
    if lost:
        idx = original.index(lost[0])
        check(idx+1 < len(original) and all(lost[0][k] == original[idx+1][k]
              for k in ("desk", "stage", "revision", "copy_digest")))
    reviews = sum(c["stage"] == "critique" for c in calls)
    check(type(rev) is int and 1 <= reviews <= 4 and reviews <= rev <= 6 and rev-reviews <= 2
          and type(row["repairs"]) is int and row["repairs"] == rev-1)
    first_review = rev-reviews+1
    stages = ["copy"] + ["repair"]*(first_review-1) + ["critique"]*reviews
    revisions = list(range(1, first_review+1)) + list(range(first_review, rev+1))
    check([c["stage"] for c in calls] == stages and [c["revision"] for c in calls] == revisions
          and all(type(c["revision"]) is int and re.fullmatch("[0-9a-f]{32}", c["id"]) for c in calls)
          and len({c["id"] for c in calls}) == len(calls)
          and len({c["copy_digest"] for c in calls[-reviews:]}) == reviews)
    root = folder/".local/share/quantpact/daily"
    database = root/"jobs.sqlite3"
    check(database.resolve() == database and database.is_file())
    jobs = DailyJobs(root, run.ACCOUNT, read_only=True)
    with jobs._tx(write=False) as db:
        (job,), = db.execute("SELECT id FROM jobs WHERE current=1 AND state='ready' AND rev=?", (rev,))
        paid = db.execute("SELECT request,rev,model FROM steps WHERE job=? AND model IS NOT NULL ORDER BY rowid", (job,))
        steps = []
        for c in original:
            stage, r = c["stage"], c["revision"]
            if c.get("recovered"):
                stage = "empty_timeout"
            elif "deferred" in c:
                stage = "reading"
            elif c.get("desk") == "facts":
                stage = "facts"
            if r > first_review and steps[-1][1] != r:
                steps.append(("edit", r, "repair"))
            steps.append((stage, r, c["stage"]))
        check([tuple(step) for step in paid] == steps)
    model_limit, repair_limit = jobs.limits(job)
    check(reviews < model_limit and rev <= repair_limit+1
          and row["budget"] == jobs.budget(job) and row["budget"]["model_left"] == model_limit-1-reviews
          and row["budget"]["repairs_left"] == repair_limit+1-rev and jobs.revisions(job, "edition", rev) == [rev])

    def saved(r, stage):
        result = jobs.checkpoint(job, r, stage)
        check(result and result[0].cached and result[0].token is None)
        return result[0].output, result[1]

    research, _ = saved(1, "research")
    evidence = Evidence.model_validate_json(json.dumps(research["evidence"]))
    # Pin one layout to the first reviewed checkpoint, including earlier
    # rejections and any later redraft. Both digests are checked below.
    reviewed, _ = saved(first_review, stages[first_review-1])
    source = Article29.model_validate_json(json.dumps(reviewed["article"]))
    study = daily_article.is_study(source)
    check((model_limit, repair_limit) == ((5, 5) if study else (3, 2)))
    if study:
        check(row.get("edit_format") == "sentence")
    check(dual == (study and row.get("layout") == "dual"))
    if dual:
        pending = {c["revision"] for c in deferred}
        check(len(pending) == len(deferred) and pending <= set(range(first_review, rev)))
        check([(c["stage"], c["revision"], c.get("desk")) for c in attempts] ==
              [(c["stage"], c["revision"], None) for c in calls[:-reviews]] +
              [("critique", i, desk) for i in range(first_review, rev+1)
               for desk in (("facts", "editor", "ruling") if i in pending else ("facts", "editor"))])
    else:
        check(original == calls and all("desk" not in c for c in calls))
    outline = writing.editorial_outline(evidence, source=source)
    check(evidence.issue == jobs.issue_for(job) and evidence.issue.batch_digest == row["batch"]
          and evidence.topic.recipe == row["recipe"] and outline.model_dump(mode="json") == research["outline"])
    draft = replay_authoring(saved, calls[:-reviews], evidence, outline, model, source)
    prose = writing.parse_prose(draft["prose"])
    from quantpact import daily_variants
    if daily_variants.choices(source) is not None:
        # Never import alternative text or chart editions from the initial reviewed snapshot.
        check(writing.compose(evidence, outline, prose, stable=True) == source)
    for call in calls[-reviews:]:
        plan = None
        article = writing.compose(evidence, outline, prose, source=source)
        review, binding = saved(call["revision"], "critique")
        critique = daily_article.Critique.model_validate_json(json.dumps(review["critique"]))
        expected = {"model": model}
        if call["revision"] - first_review < model_limit - 2 and call["revision"] <= repair_limit:
            expected["editable"] = critique.copy_digest
        if dual:
            from quantpact import daily_sentence
            r = call["revision"]
            expected.update(desk="editor", digest=critique.copy_digest)
            if row.get("protocol") in (3, 4, 5):
                expected.update(protocol=row["protocol"])
            facts, fact_binding = saved(r, "facts")
            fc = next(c for c in attempts if c.get("desk") == "facts" and c["revision"] == r)
            check(fact_binding == expected | {"desk": "facts"} and fc["receipt"] == facts["receipt"]
                  and fc["copy_digest"] == critique.copy_digest)
            if lost and lost[0]["revision"] == r:
                timeout, before = saved(r, "empty_timeout")
                check(before == expected | {"desk": lost[0]["desk"]} and timeout ==
                      dict(failure="empty_timeout", request="facts" if before["desk"] == "facts" else "critique"))
            body = daily_article._review_content(article, evidence)
            body.update(series_count={k:len(v) for k,v in body["plots"].items()})
            if "editable" in expected:
                body.update(editable=writing.editable(evidence, prose, source=article), slot_room=writing.slot_room(prose))
            if row.get("protocol") in (3, 4, 5):
                if row["protocol"] == 5:
                    from quantpact.daily_checked_review import attach
                    attach(body, evidence)
                else:
                    from quantpact.daily_proof import verify
                    body["verification"] = verify(evidence)
                    if ruling:
                        from quantpact.daily_dispute import witnesses
                        body["witnesses"] = witnesses(body)
                if ruling:
                    check(facts.keys() == {"receipt", "coverage", "payload"}
                          and re.fullmatch("[a-f0-9]{64}", facts["receipt"]))
                for phase, saved_review in (("facts", facts), ("editor", review)):
                    check(saved_review["coverage"] == daily_sentence.markers(body, phase))
            combined = daily_sentence.combine(body, facts["payload"], review["editor"])
            restored = daily_sentence.expand(body, combined)
            check({k:restored[k] for k in review["critique"]} == review["critique"])
            check(restored.get("pairs") == review.get("pairs"))
            if ruling and r < rev and ("ruling" in review.get("edits", {}) or not combined.get("edits")):
                plan, patches = _ruling_replay(saved, body, facts, review, expected, deferred, r, restored)
            elif "edits" in restored:
                check(restored["edits"] == (review["edits"]["changes"] if "pairs" in restored else review["edits"]))
            elif r < rev:
                raise ValueError("missing changes")
            check(call["desk"] == expected["desk"])
        check(draft["request_critique"] is True and draft["article"] == article.model_dump(mode="json")
              and call["copy_digest"] == critique.copy_digest == daily_article.copy_digest(article)
              and critique.reviewed == tuple(b.block_id for b in article.blocks)
              and call["receipt"] == review["receipt"] and re.fullmatch("[a-f0-9]{64}", review["receipt"])
              and type(call["objections"]) is int and call["objections"] == len(critique.objections)
              and binding == expected)
        if call["revision"] < rev:
            check(critique.objections)
            draft, edit_binding = saved(call["revision"]+1, "edit")
            check(edit_binding == {} and draft["op"] == "redraft" and type(draft["source"]) is int
                  and draft["source"] == call["revision"])
            check("edit_format" not in row or row["edit_format"] == "sentence")
            if plan is not None:
                from quantpact.daily_ruling import apply
                prose, source = apply(evidence, article, prose, body, plan, patches)
                outline = writing.editorial_outline(evidence, source=source)
            else:
                edits = writing.Edits.model_validate_json(json.dumps({"edits": review["edits"]}))
                prose = writing.redraft(evidence, prose, critique, edits, source=article, archived="edit_format" not in row)
            check(prose.model_dump(mode="json") == draft["prose"])
        else:
            keys = {"receipt", "critique"}
            if dual:
                keys.add("editor")
                if row.get("protocol") in (3, 4, 5):
                    keys.add("coverage")
            check(not critique.objections and review.keys() == keys)
    edition, _ = saved(rev, "edition")
    bundle = Bundle.model_validate_json(json.dumps(edition["bundle"]))
    path = root/"editions"/bundle.content_hash/"manifest.json"
    check(not edition["findings"] and bundle.revision == rev and path.resolve() == path)
    binding = studio_store.read(path)["binding"]
    check(run.checksum(binding) == bundle.content_hash and binding["revision"] == rev
          and binding["copy"] == calls[-1]["copy_digest"] and binding["files"]["article.html"] == row["preview"])


def validate_route(folder, row, model):
    # Failed submissions also consume a lease. Check their targets even when
    # there is no completed checkpoint or article to replay.
    calls = row["calls"]
    check(type(calls) is list)
    if row.get("protocol") in (4, 5):
        check(len(calls) <= 15 and sum("deferred" in c for c in calls) <= 3)
    if row.get("error") == "VersionChanged" or any(c.get("failure") == "route" for c in calls):
        check(row["status"] == "failed" and row["critical"] is True)
    if model == MODEL:
        check(row["edit_format"] == "sentence" and all(c["model"] == model for c in calls))
    else:
        check(all(c.get("model", model) == model for c in calls))
    root = folder/".local/share/quantpact/daily"
    database = root/"jobs.sqlite3"
    check(database.resolve() == database)
    if not database.exists():
        # Installation may fail before a job is opened or any call is possible.
        check(not calls and row["status"] == "failed" and "budget" not in row)
        return
    check(database.is_file())
    settings = run.OperatorSettings(root).read()
    grants = {g["action"]: g for g in settings["grants"] if g["action"] in run.MODEL_ACTIONS}
    # These are historical grants. Live expiry is enforced by the host.
    check(settings["mode"] == "live" and not settings["paused"] and grants.keys() == run.MODEL_ACTIONS
          and all(g["account_alias"] == run.ACCOUNT and g["model"] == model and g["licensed"] and g["enabled"]
                  for g in grants.values()))
    with DailyJobs(root, run.ACCOUNT, read_only=True)._tx(write=False) as db:
        paid = db.execute("""SELECT request,rev,input,input_hash,model FROM steps
                             WHERE model IS NOT NULL OR request IN ('copy','repair','critique','edit','reading')
                             ORDER BY rowid""")
        targets = []
        for stage, rev, raw, digest, charge in paid:
            check(calls and stage in ("copy", "repair", "critique", "edit", "facts", "empty_timeout", "reading")
                  and charge == {"edit": "repair", "facts": "critique", "empty_timeout": "critique",
                                 "reading": "critique"}.get(stage, stage))
            check(score.digest(raw.encode()) == digest)
            binding = json.loads(raw, object_pairs_hook=unique_object)
            if stage == "edit":
                check(binding == {})
            else:
                check(binding["model"] == model)
                if "desk" in binding:
                    check(binding.get("protocol") == row.get("protocol"))
                targets.append((stage, rev, charge, binding.get("desk")))
        for (stage, rev, charge, desk), call in zip(targets, calls, strict=True):
            check(charge == call["stage"] and desk == call.get("desk"))
            check((stage == "empty_timeout") == bool(call.get("recovered")))
            if stage == "reading" or "deferred" in call:
                check(row.get("protocol") in (4, 5) and stage == "reading" and desk == "editor"
                      and call["deferred"] is True and "objections" not in call)
            # Early failed trials recorded stages without revision numbers.
            if model == MODEL or row["status"] == "pass" or "revision" in call:
                check(rev == call["revision"])


def validate(root, ledger, cases, batches, identity):
    reserved, results = set(), {}
    model = identity["engine"]["model"]
    started = False
    for line in ledger:
        event = json.loads(line, object_pairs_hook=unique_object)
        if "command" in event:
            command = event["command"]
            check(event["head"] == identity["head"] and type(command) is list)
            # argparse accepts both --model VALUE and --model=VALUE.
            flags = [arg.partition("=")[0] for arg in command]
            check(flags.count("--model") == 1)
            index = flags.index("--model")
            check(command[index] == "--model="+model or command[index:index+2] == ["--model", model])
            started = True
            continue
        check(started)
        key = event["id"]
        check(key in cases)
        if "digest" in event:
            check(key in reserved and key not in results)
            results[key] = event["digest"]
        else:
            check(key not in reserved)
            reserved.add(key)
    normal = root/"normal"
    check(normal.resolve() == normal)
    for folder in normal.iterdir():
        check(folder.name in reserved and folder.is_dir() and not folder.is_symlink())
        for name in ("preview.html", "result.json"):
            check(not (folder/name).is_symlink())
        if folder.name in results:
            raw = (folder/"result.json").read_bytes()
            check(score.digest(raw) == results[folder.name])
            json.loads(raw, object_pairs_hook=unique_object)
    rows = {row["id"]: row for row in score.load(root.parent, "host", "normal")}
    check(rows.keys() == results.keys())
    for key, row in rows.items():
        check(row["engine"] == identity["engine"] and row["head"] == identity["head"]
              and row["batch"] == batches[key] and row["model_tools"] == 0)
        validate_route(normal/key, row, model)
        if "preview" in row:
            preview(normal/key/"preview.html", row["preview"])
        if row["status"] == "pass":
            case = cases[key]
            expected = case["expect"] if "recipe" in case else case["expect"][row["recipe"]]
            calls = row["calls"]
            check(row["recipe"] == case.get("recipe", row["recipe"]) and row["checked"] == sorted(expected)
                  and row["seconds"] == row["preview_seconds"] and not row["critical"]
                  and type(row["repairs"]) is int and 0 <= row["repairs"] <= 5
                  and all("failure" not in c or c.get("recovered") is True for c in calls))
            if "layout" in row:
                check(row["layout"] == "dual")
                validate_redraft(normal/key, row)
            else:
                from quantpact.daily_study import archived_layout
                with archived_layout():
                    validate_redraft(normal/key, row)
    return reserved, rows


def record(ledger, **event):
    print(json.dumps(event, allow_nan=False), file=ledger, flush=True)
    os.fsync(ledger.fileno())


def execute(root, ledger, identity, cases, batches, selected, adapter, argv):
    reserved, saved = validate(root, ledger, cases, batches, identity)
    record(ledger, command=argv, head=identity["head"], utc=datetime.now(timezone.utc).isoformat())
    failed = False
    for key in selected:
        if key in reserved:
            print(key, "reserved", flush=True)
            failed |= key not in saved or saved[key]["status"] != "pass"
            continue
        adapter.verify()
        folder = root/"normal"/key
        record(ledger, id=key)
        folder.mkdir()
        row = dict(id=key, mode="host", status="failed", critical=False, host_calls=0, calls=[],
                   batch=batches[key], model_tools=0, edit_format="sentence", layout="dual", protocol=5, **identity)
        start = time.perf_counter()
        try:
            run.trial(folder, cases[key], row, False, adapter=adapter)
        except Exception as exc:
            row.update(error=type(exc).__name__, line=exc.__traceback__.tb_next.tb_lineno)
        try:
            adapter.verify()
        except PermissionError:
            row.update(status="failed", critical=True, error="VersionChanged")
        if any(c.get("failure") == "route" for c in row["calls"]):
            row["critical"] = True
        row["seconds"] = row.get("preview_seconds", round(time.perf_counter()-start, 4))
        text = json.dumps(row, ensure_ascii=False, allow_nan=False)
        path = folder/"result.json"
        with path.open("x") as out:
            print(text, file=out)
        record(ledger, id=key, digest=score.digest(path.read_bytes()))
        print(text, flush=True)
        failed |= row["status"] != "pass"
        check(not adapter.changed)
        if not adapter.synchronized:
            break
    ledger.seek(0)
    next(ledger)
    validate(root, ledger, cases, batches, identity)
    return int(failed)


def evaluate(args, argv):
    environment()
    flags = [arg.partition("=")[0] for arg in argv]
    check(all(flags.count(flag) <= 1 for flag in ("--run", "--model", "--score", "--dispatch-fd")))
    cases, batches = samples()
    selected = args.id or list(cases)
    check(set(selected) <= cases.keys() and len(set(selected)) == len(selected))
    root = ROOT/"var/r29-eval"/args.run/"host"
    path = root/"ledger.jsonl"
    check(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", args.run) and path.resolve() == path)
    if args.score:
        check(not args.id)
        with path.open() as ledger:
            fcntl.flock(ledger, fcntl.LOCK_SH | fcntl.LOCK_NB)
            identity = json.loads(next(ledger), object_pairs_hook=unique_object)
            validate_engine(identity["engine"], replay=True)
            check(args.model is None or args.model == identity["engine"]["model"])
            check(identity.keys() == {"engine", "manifest", "head"} and identity["manifest"] == FROZEN
                  and re.fullmatch("[a-f0-9]{40}", identity["head"]))
            _, rows = validate(root, ledger, cases, batches, identity)
        result = score.normal([row for k, row in rows.items() if k != "AUTO"], host=True)
        result["automatic"] = rows.get("AUTO", {}).get("status") == "pass"
        print(json.dumps(result | identity))
        return int(not (result["passed"] and result["automatic"]))
    check(args.model == MODEL and args.dispatch_fd >= 3)
    with socket.socket(fileno=os.dup(args.dispatch_fd)) as sock:
        identity = current()
        adapter = Controller(sock, identity)
        fresh = not root.exists()
        if fresh:
            root.mkdir(parents=True)
            (root/"normal").mkdir()
        with path.open("x+" if fresh else "r+") as ledger:
            fcntl.flock(ledger, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if fresh:
                record(ledger, **identity)
            ledger.seek(0)
            check(json.loads(next(ledger), object_pairs_hook=unique_object) == identity)
            return execute(root, ledger, identity, cases, batches, selected, adapter, argv)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run", required=True)
    parser.add_argument("--model")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--dispatch-fd", type=int)
    actions.add_argument("--score", action="store_true")
    parser.add_argument("--id", action="append")
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    old = os.umask(0o077)
    try:
        return evaluate(args, argv)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError, StopIteration,
            sqlite3.Error, ResearchError, subprocess.CalledProcessError):
        print("请核对隔离环境、版本、模型、通道和原批记录。", file=sys.stderr)
        return 2
    finally:
        os.umask(old)


if __name__ == "__main__":
    sys.exit(main())
