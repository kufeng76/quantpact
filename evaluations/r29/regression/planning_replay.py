"""Offline replay of plan01. Preserve incomplete readings without issuing a verdict."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_article as article, daily_composition as writing, daily_sentence as ds, daily_ruling
from quantpact.daily_checked_review import attach
from quantpact.daily_panels import is_planned

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

previous = SimpleNamespace(**runpy.run_path(str(HERE / "ruling_replay.py")))
require, study, corpus = previous.require, previous.study, previous.corpus
HEAD = "29cafa03b0c9516aca5525e635f7b7c0b4c4a15b"
FILE = HERE / "plan01-versions.json"
PIN = "3dfbea029516203d11ab11e389c90317757e12b17886dc8afee7c660a0cafddb"
# AUTO's first response needed a schema repair before it could be reviewed.
REVISIONS = {"AUTO": [2, 3], "V2": [1, 2, 3, 4], "S1": [1], "M3": [1, 2, 3]}
INCOMPLETE = {("V2", 4): "extras", ("S1", 1): "network"}


def _review(key, revision, step, draft, fields, facts, incomplete):
    v = dict(revision=revision, fields=fields, objections=[], pairs=step.get("pairs", []))
    verdict = step["critique"]
    if verdict is None:
        error = step.get("review_failure", step.get("failure"))
        require(incomplete[key, revision] == error and "edits" not in step and not v["pairs"])
        v.update(missing="invalid" if error == "extras" else "absent", error=error,
                 facts=[dict(id=o["id"], code=o["code"]) for o in facts["objections"]])
        return v
    require((key, revision) not in incomplete and verdict["copy_digest"] == article.copy_digest(draft)
            and verdict["reviewed"] == list(corpus.ROLES))
    v.update(objections=verdict["objections"])
    if "edits" in step:
        edits = step["edits"]
        if isinstance(edits, dict):
            require(edits.get("pairs", []) == v["pairs"] and ("ruling" in edits) != ("changes" in edits))
            v.update({k: edits[k] for k in ("ruling", "changes") if k in edits})
        else:
            v["changes"] = edits
    return v


def extract(*, batch="plan01", head=HEAD, revisions=REVISIONS, incomplete=INCOMPLETE, passed=()):
    """Optional read-only verification against the original synthetic task checkpoints."""
    sys.path.insert(0, str(HERE))
    old = SimpleNamespace(**runpy.run_path(str(HERE / "extract.py")))
    trial = ROOT / "var/r29-eval" / batch / "host"
    events = [json.loads(line) for line in (trial / "ledger.jsonl").read_text().splitlines()]
    done = [e for e in events if "digest" in e]
    require(events[0]["head"] == head and [e["id"] for e in done] == list(revisions)
            and [e["id"] for e in events if list(e) == ["id"]] == list(revisions))
    archive = {}
    for entry in done:
        key = entry["id"]
        folder = trial / "normal" / key
        raw = (folder / "result.json").read_bytes()
        require(sha256(raw).hexdigest() == entry["digest"])
        row = json.loads(raw)
        require(row["protocol"] == 5 and row["head"] == head and row["state"] == ("ready" if key in passed else "private_only")
                and row["status"] == ("pass" if key in passed else "failed") and row["revision"] == revisions[key][-1])
        old.quality.validate_route(folder, row, row["engine"]["model"])
        if key in passed:
            old.quality.validate_redraft(folder, row)
        versions = []
        archive[key] = dict(recipe=row["recipe"], versions=versions)
        proof = draft = facts = pending = None
        for n, step in old.outputs(folder):
            if "evidence" in step:
                proof = old.Evidence.model_validate_json(json.dumps(step["evidence"]))
                require(proof.issue.account_alias == "fixture" and proof.issue.column == "合成演练"
                        and proof.issue.batch_digest == row["batch"])
            if "article" in step:
                draft = old.Article29.model_validate_json(json.dumps(step["article"]))
                require(pending is None and is_planned(draft))
                pending = n
                fields = old._reader_fields(draft, proof)
                for text in fields.values():
                    corpus.safe_text(text)
            if "payload" in step:
                require(pending == n and facts is None)
                facts = step["payload"]
                require(facts["copy_digest"] == article.copy_digest(draft) and facts["desk"] == "facts")
            if "critique" in step:
                require(n == pending and facts is not None)
                versions.append(_review(key, n, step, draft, fields, facts, incomplete))
                pending = facts = None
        require(pending is None and [v["revision"] for v in versions] == revisions[key])
    return (json.dumps(archive, ensure_ascii=False, indent=2)+"\n").encode()


def _apply(v, evidence, doc, prose, body, index):
    if "ruling" in v:
        ids = {(k, j): num for num, (k, j, _, _) in index.items()}
        issues = [dict(id=ids[o["block_id"], o["sentence"]], code=o["code"]) for o in v["objections"]]
        for pair in v["pairs"]:
            issues[pair["objection"]-1]["other"] = ids[pair["block_id"], pair["sentence"]]
        plan = daily_ruling.partition(body, issues) | dict(issues=issues)
        return daily_ruling.apply(evidence, doc, prose, body, plan, v["ruling"])
    review = dict(copy_digest=body["copy_digest"], reviewed=body["blocks"], objections=v["objections"])
    verdict = article.Critique.model_validate_json(json.dumps(review))
    changes = {k: v[k] for k in ("changes", "pairs")} if v["pairs"] else v["changes"]
    edits = writing.Edits.model_validate_json(json.dumps(dict(edits=changes)))
    return writing.redraft(evidence, prose, verdict, edits, source=doc), doc


def materials(*, batch="plan01", file=FILE, pin=PIN, revisions=REVISIONS, incomplete=INCOMPLETE,
              stable=False, passed=()):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == pin)
    archive = json.loads(raw)
    require(list(archive) == list(revisions))
    for key, row in archive.items():
        sample = study.CASES[key]
        original = study.base._evidence(sample, row["recipe"])
        evidence = study._compute(study.run.batch(sample), original, study=True)
        versions = row["versions"]
        require([v["revision"] for v in versions] == revisions[key])
        prose, source = previous._prose(versions[0]["fields"]), None
        for i, v in enumerate(versions, 1):
            outline = writing.editorial_outline(evidence, source=source)
            doc = writing.compose(evidence, outline, prose, source=source, planned=not stable, stable=stable)
            body = article._review_content(doc, evidence)
            body.update(series_count={k: len(g) for k, g in body["plots"].items()})
            require(v["fields"] == body["fields"] and is_planned(doc))
            for text in v["fields"].values():
                corpus.safe_text(text)
            if key in passed and i == len(versions):
                # The original failed-only corpus requires objections. A successful job must
                # have an explicit final double reading with no objections and no further edit.
                require(v["objections"] == v["pairs"] == [] and "missing" not in v)
            else:
                require(not corpus.check_review(v, v["fields"]))
            material = body | dict(editable=writing.editable(evidence, prose, source=doc),
                                   slot_room=writing.slot_room(prose))
            attach(material, evidence)
            wire, index = ds._encode(material)
            require(ds.unpack(wire) == material)
            require(("changes" in v) + ("ruling" in v) == int(i < len(versions)))
            if "missing" in v:
                require(incomplete[key, v["revision"]] == v["error"] and i == len(versions))
                require(all(o["id"] in index and o["code"] in corpus.CODES for o in v["facts"]))
            elif i < len(versions):
                prose, source = _apply(v, evidence, doc, prose, material, index)
            yield dict(batch=batch, case=key, recipe=row["recipe"], unlocated=[], **v), body, evidence


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--verify-local"]))
    if "--verify-local" in sys.argv:
        require(extract() == FILE.read_bytes())
    print(json.dumps(previous.history.history.analysis(materials()), indent=2))
