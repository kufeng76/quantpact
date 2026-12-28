"""Reproduce the frozen synthetic reviews and all applied changes for both adjudication protocols."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_article as article, daily_composition as writing, daily_ruling, daily_sentence
from quantpact.daily_dispute import witnesses
from quantpact.daily_proof import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

history = SimpleNamespace(**runpy.run_path(str(HERE / "ruling.py")))
study = history.history.study
corpus, require = study.corpus, study.require
FILE = HERE / "ruling01-versions.json"
DIGEST = "40672d54c377f2ad265568e18943cac833e2f86a7c25a2066fa4411499965ad5"


def extract(*, checked=False):
    """Optional read-only verification while the original synthetic task directories exist."""
    sys.path.insert(0, str(HERE))
    old = SimpleNamespace(**runpy.run_path(str(HERE / "extract.py")))
    trial = ROOT / "var/r29-eval" / ("verdict01" if checked else "ruling01") / "host"
    events = [json.loads(line) for line in (trial/"ledger.jsonl").read_text().splitlines()]
    ids = [r["id"] for r in events if list(r) == ["id"]]
    done = {r["id"]: r["digest"] for r in events if "digest" in r}
    require(ids == list(done) == ["AUTO", "V2", "S1", "M3", "V1"] + (["V3"] if checked else []))
    result = {}
    for key in ids:
        folder = trial/"normal"/key
        raw = (folder/"result.json").read_bytes()
        require(sha256(raw).hexdigest() == done[key])
        case = json.loads(raw)
        require(case["protocol"] == (5 if checked else 4) and case["head"] == events[0]["head"])
        old.quality.validate_route(folder, case, case["engine"]["model"])
        if case["status"] == "pass":
            old.quality.validate_redraft(folder, case)
        versions = []
        result[key] = dict(recipe=case["recipe"], versions=versions)
        for rev, step in old.outputs(folder):
            if "evidence" in step:
                proof = old.Evidence.model_validate_json(json.dumps(step["evidence"]))
                require(proof.issue.account_alias == "fixture" and proof.issue.column == "合成演练"
                        and proof.issue.batch_digest == case["batch"])
            if "article" in step:
                draft = old.Article29.model_validate_json(json.dumps(step["article"]))
                fields = old._reader_fields(draft, proof)
                for text in fields.values():
                    corpus.safe_text(text)
            if "critique" not in step:
                continue
            verdict = step["critique"]
            require(verdict["copy_digest"] == article.copy_digest(draft)
                    and verdict["reviewed"] == [b.block_id for b in draft.blocks])
            v = dict(revision=rev, fields=fields, objections=verdict["objections"], pairs=step.get("pairs", []))
            if "edits" in step:
                edits = step["edits"]
                if isinstance(edits, dict):
                    require(edits.get("pairs", []) == v["pairs"])
                    v["ruling"] = edits["ruling"]
                else:
                    v["changes"] = edits
            versions.append(v)
        # A schema repair precedes V1's first review, and is not a separate manuscript.
        require([v["revision"] for v in versions] ==
                list(range(2 if checked and key == "V1" else 1, case["revision"] + 1)))
    return (json.dumps(result, ensure_ascii=False, indent=2)+"\n").encode()


def _prose(fields):
    first, middle, last = (fields[k].splitlines() for k in corpus.ROLES)
    return writing.parse_prose(dict(
        title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
        alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=first[0],
        observation=first[3:], comparison=middle[2:], context=last[2:-2],
        caution=last[-2], follow_up=last[-1]))


CHECKED = HERE / "verdict01-versions.json"
CHECKED_DIGEST = "ede4d857fdd1f982a12ef4cdf05b1b23c6425f3e008c4bbe6a3a8a696dcb23cf"


def materials(*, checked=False):
    raw = (CHECKED if checked else FILE).read_bytes()
    require(sha256(raw).hexdigest() == (CHECKED_DIGEST if checked else DIGEST))
    accepted = {("M3", 1), ("V1", 2)} if checked else {("M3", 3)}
    for key, row in json.loads(raw).items():
        sample = study.CASES[key]
        original = study.base._evidence(sample, row["recipe"])
        e = study._compute(study.run.batch(sample), original, study=True)
        versions = row["versions"]
        prose, source = _prose(versions[0]["fields"]), None
        for n, v in enumerate(versions, 1):
            outline = writing.editorial_outline(e, source=source)
            doc = writing.compose(e, outline, prose, source=source)
            body = article._review_content(doc, e)
            body["series_count"] = {k: len(g) for k, g in body["plots"].items()}
            require(v["fields"] == body["fields"] and v["revision"] == n + int(checked and key == "V1"))
            require(bool(v["objections"]) == ((key, v["revision"]) not in accepted))
            if v["objections"]:
                require(not corpus.check_review(v, v["fields"]))
            else:
                require(not v["pairs"])
            for text in v["fields"].values():
                corpus.safe_text(text)
            material = body | dict(verification=verify(e), witnesses=witnesses(body),
                                   editable=writing.editable(e, prose, source=doc), slot_room=writing.slot_room(prose))
            if checked:
                from quantpact.daily_checked_review import attach
                attach(material, e)
            wire, index = daily_sentence._encode(material)
            require(daily_sentence.unpack(wire) == material)
            ids = {(k, i): num for num, (k, i, _, _) in index.items()}
            issues = [dict(id=ids[o["block_id"], o["sentence"]], code=o["code"]) for o in v["objections"]]
            for p in v["pairs"]:
                issues[p["objection"]-1]["other"] = ids[p["block_id"], p["sentence"]]
            plan = daily_ruling.partition(material, issues) | dict(issues=issues)
            require(("changes" in v) + ("ruling" in v) == int(n < len(versions)))
            if "ruling" in v:
                prose, source = daily_ruling.apply(e, doc, prose, material, plan, v["ruling"])
            elif "changes" in v:
                review = dict(copy_digest=body["copy_digest"], reviewed=body["blocks"], objections=v["objections"])
                verdict = article.Critique.model_validate_json(json.dumps(review))
                edits = writing.Edits.model_validate_json(json.dumps(dict(edits=v["changes"])))
                prose, source = writing.redraft(e, prose, verdict, edits, source=doc), doc
            yield dict(batch="verdict01" if checked else "ruling01", case=key, recipe=row["recipe"], unlocated=[], **v), body, e


if __name__ == "__main__":
    args = sys.argv[1:]
    require(args in ([], ["--checked"], ["--verify-local"], ["--checked", "--verify-local"]))
    checked = "--checked" in args
    if "--verify-local" in args:
        require(extract(checked=checked) == (CHECKED if checked else FILE).read_bytes())
    print(sum(1 for _ in materials(checked=checked)), "versions")
