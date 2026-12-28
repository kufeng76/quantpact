"""Offline matched controls for 110 archived R29 reviews. Never requests a verdict."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

base = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("review_load.py"))))
corpus, run = base.corpus, base.run
require = corpus.require
CASES = {c["id"]: c for c in [*run.PLAN["normal"], run.PLAN["auto"]]}
LOAD = "103c446162b8e4560bbea526dd8af6733d7a4811c34fc8cbb8636a0c861064ff"


def _versions():
    yield from base._versions()
    raw = Path(__file__).with_name("load01-failures.json").read_bytes()
    require(sha256(raw).hexdigest() == LOAD)
    for case, row in json.loads(raw).items():
        for version in row["versions"]:
            fields = version["fields"]
            require(fields.keys() == corpus.FIELDS)
            for text in fields.values():
                corpus.safe_text(text)
            if "invalid_fields" in version:
                # Preserve every rejected slot. Never use its trailing digit as a sentence id.
                require(case == "V2" and not version["pairs"] and "changes" not in version
                        and version["invalid_fields"] == [1, 2, 3, 4] and len(version["objections"]) == 4
                        and all(o["block_id"] not in fields for o in version["objections"]))
            else:
                require(not corpus.check_review(version, fields))
            yield dict(batch="load01", case=case, recipe=row["recipe"], unlocated=[], **version)


def _compute(batch, template, *, study):
    require("digest" not in batch)
    batch = dict(batch, digest=base.checksum(batch))
    issue = template.issue.model_copy(update={"batch_digest": batch["digest"]})
    topic, = (t for t in base._rank_records(batch, issue, (), {}).topics if t.recipe == template.topic.recipe)
    primary = base.compute(issue, topic, batch, study=study)
    independent = base.recheck(issue, topic, batch, study=study)
    return base.bind(issue, topic, primary, independent)


def materials():
    """Yield (unaltered archived edition, reconstructed old review input, fresh study Evidence)."""
    proofs = {}
    for v in _versions():
        case, recipe = key = v["case"], v["recipe"]
        if key not in proofs:
            old = base._evidence(CASES[case], recipe)
            new = _compute(run.batch(CASES[case]), old, study=True)
            require(old.issue == new.issue and old.topic == new.topic)
            require(tuple(f for f in new.facts if not f.id.startswith("joint_")) == old.facts)
            require(any(f.id.startswith("joint_") and f.status == "verified" for f in new.facts))
            proofs[key] = old, new
        old, new = proofs[key]
        # Both column batches have identical template contracts. Keep their provenance separate.
        template = dict(v, batch="arch01") if v["batch"] == "load01" else v
        draft = base._reconstruct(template, old)
        body = base.article._review_content(draft, old)
        body["series_count"] = {k: len(ids) for k, ids in body["plots"].items()}
        require(body["fields"] == v["fields"])
        if "invalid_fields" in v:
            # Check this rejected response separately from its still-valid reader copy.
            wire = json.loads(base._json(base.daily_review_pack.for_desk(body)))
            require(base._json(base.daily_review_pack.unpack(wire)) == base._json(body))
            require(wire["fields"] == {k: [[n, "", text] for n, text in enumerate(lines, 1)]
                                       for k, lines in corpus.sentences(body["fields"]).items()})
        else:
            base.verify(v, body)
        yield v, body, new


def controls():
    """Change member attribution while preserving *all* old result rows, series and checks."""
    results = {}
    for key, ids in (("V2", ["joint_both"]), ("M3", ["joint_above", "joint_below", "joint_missing"])):
        case = CASES[key]
        old = base._evidence(case, case["recipe"])
        changed = run.batch(case)
        days = changed["days"]
        left, right = (days[d] for d in sorted(days)[-2:])
        names = sorted(right)
        if key == "V2":
            for a, b in zip(names[:3], names[-3:], strict=True):
                right[a][0], right[b][0] = right[b][0], right[a][0]
        else:
            # Keep one eligible stock above MA20 with a flat close. Transfer its rise
            # to a new member. Supplied reference prices stay fixed as in the fixtures.
            a, b = names[0], names[-2]
            left[a][0] = "99"
            right[a][0], right[b][0] = right[b][0], right[a][0]
        alternate = _compute(changed, old, study=False)
        require(old.issue.batch_digest != alternate.issue.batch_digest)
        require((old.topic, old.facts, old.series, old.checks) ==
                (alternate.topic, alternate.facts, alternate.series, alternate.checks))
        measured = []
        for batch in (run.batch(case), changed):
            updated = _compute(batch, old, study=True)
            facts = {f.id: f for f in updated.facts}
            require(all(facts[k].status == "verified" for k in ids))
            measured.append([int(facts[k].value) for k in ids])
        require(measured[0] != measured[1])
        results[key] = dict(legacy_facts=len(old.facts), actual=measured[0], alternate=measured[1])
    return results


def _source(v, item):
    role = item["block_id"]
    if role not in corpus.ROLES:
        return "other"
    start = int(role == "observation")
    fixed = 2 if v["batch"] in ("arch01", "load01") else 1
    origins = [("fixed" if start <= n < start+fixed else "prose")
               for n, line in enumerate(v["fields"][role].splitlines())
               for _ in corpus.sentences({role: line})[role]]
    return origins[item["sentence"]-1]


def _endpoints(v, pair):
    return v["objections"][pair["objection"]-1], pair


def _comparisons(before, after, stats):
    def pairs(v):
        lines = corpus.sentences(v["fields"])
        for p in v["pairs"]:
            yield frozenset((o["block_id"], lines[o["block_id"]][o["sentence"]-1]) for o in _endpoints(v, p))

    def count(v):
        return sum(o["code"] == "repeat" for o in v["objections"])

    stats["comparable"] += 1
    delta = count(after) - count(before)
    stats["more" if delta > 0 else "fewer" if delta < 0 else "same"] += 1
    lines = corpus.sentences(before["fields"])
    for pair in pairs(after):
        stats["repeat_pairs"] += 1
        if len(pair) == 2 and all(lines[k].count(t) == 1 for k, t in pair):
            stats["unchanged_endpoints"] += 1
            # Older protocols sometimes lacked pair information. Only claim newly
            # reported pairs if there were no repeat objections or pairings are complete.
            if count(before) == len(before["pairs"]) and pair not in set(pairs(before)):
                stats["newly_flagged_unchanged"] += 1


def analysis(rows):
    codes, sources, positions, missing = Counter(), Counter(), Counter(), Counter()
    cases, prior, identities, latest = {}, {}, {}, {}
    revisions = dict(comparable=0, more=0, fewer=0, same=0, repeat_pairs=0,
                     unchanged_endpoints=0, newly_flagged_unchanged=0)
    for v, material, evidence in rows:
        key = v["case"]
        digest = base.evidence_digest(evidence)
        require(identities.setdefault(key, digest) == digest)
        if key not in cases:
            days = run.batch(CASES[key])["days"]
            cases[key] = dict(distinct_days=len({base._json(day) for day in days.values()}),
                              days=len(days), verified=len(material["facts"]),
                              versions=0, reviewed=0, repeat_versions=0, body_sentences=0, body_repeats=0)
        stats = cases[key]
        stats["versions"] += 1
        codes.update(o["code"] for o in v["objections"])
        positions["invalid_fields"] += len(v.get("invalid_fields", []))
        positions["out_of_range"] += len(v["unlocated"])
        for p in v["pairs"]:
            sources["-".join(sorted(_source(v, o) for o in _endpoints(v, p)))] += 1
        article = v["batch"], key
        require(v["revision"] > latest.get(article, 0))
        latest[article] = v["revision"]
        previous = prior.get(article)
        prior[article] = None
        if "missing" in v:
            missing[v["missing"]] += 1
            continue
        if v.get("invalid_fields") or v["unlocated"]:
            continue
        stats["reviewed"] += 1
        repeats = [o for o in v["objections"] if o["code"] == "repeat"]
        stats["repeat_versions"] += bool(repeats)
        stats["body_repeats"] += sum(o["block_id"] in corpus.ROLES for o in repeats)
        lines = corpus.sentences(v["fields"])
        stats["body_sentences"] += sum(len(lines[k]) for k in corpus.ROLES)
        if previous:
            _comparisons(previous, v, revisions)
        prior[article] = v

    def aggregate(rows):
        fields = "versions", "reviewed", "repeat_versions", "body_sentences", "body_repeats"
        return dict(cases=len(rows), **{k: sum(s[k] for s in rows) for k in fields})

    groups = {n: aggregate([s for s in cases.values() if s["distinct_days"] == n])
              for n in {s["distinct_days"] for s in cases.values()}}
    return dict(cases=cases, codes=codes, positions=positions, missing=missing, revisions=revisions,
                pair_sources=sources, totals=aggregate(cases.values()), by_distinct_days=groups)


if __name__ == "__main__":
    report = analysis(materials())
    require(report["totals"]["versions"] == 110)
    print(json.dumps(dict(report, controls=controls()), indent=2, sort_keys=True))
