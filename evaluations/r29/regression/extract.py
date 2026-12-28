"""Reproduce the pinned corpus only from the historical synthetic trial directories."""
from contextlib import closing
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sqlite3
import sys

from corpus import CODES, DIGEST, FIELDS, FILE, check_review, redraft, require, safe_text, sentences


sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from evaluations.r29 import quality, score
from quantpact.daily_article import Article29, Evidence, _reader_fields, copy_digest

ROOT = Path(__file__).resolve().parents[3]

BATCHES = ("pilot01", "pilot02", "deep01", "deep02", "deep03", "deep04", "deep05", "deep06",
           "deep07", "evidence01", "evidence02", "density01", "review01", "timing01", "system01")
FEEDBACK = {"unsafe", "claim", "number", "history", "direction", "meta", "schema", "distribution"}


def outputs(folder):
    path = folder/".local/share/quantpact/daily/jobs.sqlite3"
    require(path.is_file() and path == path.resolve())
    # Read only committed checkpoints. No prompts, environment, account or request metadata.
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM jobs").fetchone() == (1,))
        for revision, raw, digest in db.execute("SELECT rev,output,output_hash FROM steps ORDER BY rowid"):
            require(sha256(raw.encode()).hexdigest() == digest)
            yield revision, json.loads(raw, object_pairs_hook=quality.unique_object)


def project_review(step, revision, article, fields, *, retain_bad_slots=False):
    critique = step["critique"]
    review = dict(revision=revision, objections=[], pairs=[])
    if critique is None:
        review["missing"] = step.get("failure", "absent")
        check_review(review, fields)
        return review
    require(critique["copy_digest"] == copy_digest(article))
    require(critique["reviewed"] == [b.block_id for b in article.blocks])
    review["objections"] = [{k: o[k] for k in ("block_id", "sentence", "code")} for o in critique["objections"]]
    review["pairs"] = [{k: p[k] for k in ("objection", "block_id", "sentence")} for p in step.get("pairs", [])]
    if retain_bad_slots and any(item["block_id"] not in fields for item in review["objections"]):
        # Preserve the rejected addresses verbatim. A slot is never a field or an authorization.
        require(not review["pairs"] and "edits" not in step)
        require(all(item["block_id"] in {f"{k}.{i}" for k in ("observation", "comparison", "context")
                                          for i in (1, 2)}
                    and type(item["sentence"]) is int and item["sentence"] > 0 and item["code"] in CODES
                    for item in review["objections"]))
        review["invalid_fields"] = list(range(1, len(review["objections"])+1))
    else:
        check_review(review, fields)
    if "edits" in step:
        lines = sentences(fields)
        for issue, edit in zip(review["objections"], step["edits"], strict=True):
            require(lines[issue["block_id"]][issue["sentence"]-1] == edit["quote"])
        review["edits"] = [edit["replacement"] for edit in step["edits"]]
    return review


def column_version(step, revision, article, fields, *, load=False):
    """Keep the actual reviewed text even when a change covers multiple objections."""
    from quantpact.daily_composition import Column, Edits

    require(article.schema_id == "column29")
    verdict = {k: v for k, v in step.items() if k != "edits"}
    result = dict(fields=fields, **project_review(verdict, revision, article, fields, retain_bad_slots=load))
    require("invalid_fields" not in result or "edits" not in step)
    if "edits" in step:
        edits = Edits.model_validate_json(json.dumps({"edits": step["edits"]})).model_dump(mode="json")["edits"]
        if isinstance(edits, dict):
            require(edits["pairs"] == result["pairs"])
            edits = edits["changes"]
        for edit in edits:
            require(edit["slot"].split(".")[0] in Column.model_fields)
            safe_text(edit["quote"])
            if edit["replacement"]:
                safe_text(edit["replacement"])
        result["changes"] = edits
    return result


def project(folder, row, batch, *, column=False, load=False, dual=False):
    require(row["batch"] == batch)
    if row["status"] == "pass":
        return {"reason": "passed"}
    steps = list(outputs(folder))
    evidence = Evidence.model_validate_json(json.dumps(steps[0][1]["evidence"]))
    issue = evidence.issue
    require(issue.account_alias == "fixture" and issue.column == "合成演练" and issue.batch_digest == batch
            and evidence.topic.recipe == row["recipe"])
    if row["state"] == "blocked":
        require(not any("article" in s for _, s in steps))
        last = steps[-1][1]
        if "failure" in last:
            require(last["failure"] in {"invalid", "network"} or dual and last["failure"] == "refused")
            return {"reason": last["failure"]}
        codes = sorted({f["code"] for f in last["feedback"]})
        require(codes and set(codes) <= FEEDBACK)
        return {"reason": "feedback", "codes": codes}

    require(row["state"] == "private_only")
    result = dict(recipe=row["recipe"], reviews=[])
    pending = None
    facts = None
    for revision, step in steps:
        if dual and "payload" in step and step["payload"].get("desk") == "facts":
            require(revision == pending and facts is None)
            facts = step["payload"]

        if "article" in step:
            require(pending is None)
            article = Article29.model_validate_json(json.dumps(step["article"]))
            fields = _reader_fields(article, evidence)
            require(fields.keys() == FIELDS and fields["context"].splitlines()[-1] == step["prose"]["follow_up"])
            for text in fields.values():
                safe_text(text)
            if column:
                require(article.schema_id == "column29" and article.calculation_digest)
                if result["reviews"]:
                    previous = result["reviews"][-1]
                    require("changes" in previous and step["source"] == previous["revision"] == revision-1)
            elif not result["reviews"]:
                result["fields"] = fields
            else:
                previous = result["reviews"][-1]
                require(step["source"] == previous["revision"] == revision-1
                        and fields == redraft(result["fields"], previous))
            pending = revision
        if "critique" in step:
            require(revision == pending)
            review = (column_version(step, revision, article, fields, load=load) if column
                      else project_review(step, revision, article, fields))
            if facts:
                require(facts["copy_digest"] == copy_digest(article)
                        and facts["reviewed"] == [b.block_id for b in article.blocks])
                review["facts"] = [{k: item[k] for k in ("id", "code")} for item in facts["objections"]]
                facts = None
            if dual and "review_failure" in step:
                require(step["review_failure"] == "desk" and review.get("missing") == "absent")
                review["invalid_desk"] = "editor" if "facts" in review else "facts"
            result["reviews"].append(review)
            pending = None
    require(result["reviews"] and not pending and "edits" not in result["reviews"][-1])
    preview = folder/"preview.html"
    require(preview.resolve() == preview)
    if "preview" in row:
        require(score.digest(preview.read_bytes()) == row["preview"])
    html = preview.read_text()
    require("合成演练" in html and all(escape(line) in html for k, v in fields.items()
                                   if not k.startswith("alternative.") for line in v.splitlines()))
    if column:
        require("changes" not in result["reviews"][-1])
        return dict(recipe=row["recipe"], versions=result["reviews"])
    return result


def extract(*, column=False, load=False, study=False, dual=False, reliable=False):
    require(sum((load, study, dual, reliable)) <= 1)
    dual = dual or reliable
    column = column or load or study or dual
    name = "reliable01" if reliable else "dual01" if dual else "study01" if study else "load01" if load else "arch01"
    _, batches = quality.samples()
    if study:
        from quantpact.daily_study import archived_layout
        with archived_layout():
            return _project_batches(batches, name, column, load, dual)
    return _project_batches(batches, name, column, load, dual)


def _project_batches(batches, name, column, load, dual):
    result = {}
    for batch in ((name,) if column else BATCHES):
        root = ROOT/"var/r29-eval"/batch
        mode = "local" if batch.startswith("pilot") else "host"
        folder = root/mode/"normal"
        require(folder.is_dir() and folder.resolve() == folder)
        rows = score.load(root, mode, "normal")
        keys = {r["id"] for r in rows}
        require(keys == {d.name for d in folder.iterdir()})
        if mode == "host":
            ledger = folder.parent/"ledger.jsonl"
            require(ledger.resolve() == ledger)
            events = [json.loads(line, object_pairs_hook=quality.unique_object)
                      for line in ledger.read_text().splitlines()]
            done = {e["id"]: e["digest"] for e in events if "id" in e and "digest" in e}
            reserved = [e["id"] for e in events if "id" in e and "digest" not in e]
            require(keys == done.keys() == set(reserved) and len(keys) == len(reserved)
                    and sum("id" in e for e in events) == len(keys)*2)
            for key, digest in done.items():
                require(digest == score.digest((folder/key/"result.json").read_bytes()))
        result[batch] = {row["id"]: project(folder/row["id"], row, batches[row["id"]], column=column, load=load, dual=dual)
                         for row in rows if not column or row["status"] != "pass"}
    if column:
        result = result[name]
    return (json.dumps(result, ensure_ascii=False, indent=2)+"\n").encode()


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--column"], ["--load"], ["--study"], ["--dual"], ["--reliable"]))
    column = bool(sys.argv[1:])
    path = FILE.with_name("arch01-failures.json") if column else FILE
    digest = "26dee3dfc713221949ef01c9350afa9d42df7e145db72f1f94331544515b99a9" if column else DIGEST
    load = sys.argv[1:] == ["--load"]
    if load:
        path = FILE.with_name("load01-failures.json")
        digest = "103c446162b8e4560bbea526dd8af6733d7a4811c34fc8cbb8636a0c861064ff"
    study = sys.argv[1:] == ["--study"]
    if study:
        path = FILE.with_name("study01-failures.json")
        digest = "bf3bae07a4865415343631e3be37526b1ff931c8fb3a11a2bff1f1777e3b2fea"
    dual = sys.argv[1:] == ["--dual"]
    if dual:
        path = FILE.with_name("dual01-failures.json")
        digest = "cc62a18a1ea0c68da7381f72225f1032e3cc5239fd4cb2bb7b8213ad50f76d58"
    reliable = sys.argv[1:] == ["--reliable"]
    if reliable:
        path = FILE.with_name("reliable01-failures.json")
        digest = "0d2afae859b8fac597612b8029420e7b7e9779297d9e682a059f4b24188efea3"
    data = extract(column=column, load=load, study=study, dual=dual, reliable=reliable)
    require(sha256(data).hexdigest() == digest)
    if path.exists():
        require(data == path.read_bytes())
    else:
        with path.open("xb") as out:
            out.write(data)
    print("已逐批比对合成稿件及修订前后全文")
