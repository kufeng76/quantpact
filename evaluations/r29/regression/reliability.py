"""Matched historical review comparisons. No model access or inferred verdicts.

The unit is one revision pair in one source batch. An objection marks its
primary sentence only. A second sentence named for a repetition establishes
pair context, not a second objection. Changed wording is never aligned fuzzily.
"""
from collections import Counter, defaultdict
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from quantpact import daily_article as article, daily_composition as writing
from quantpact.daily_study import archived_layout

study = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("study.py"))))
corpus, require = study.corpus, study.require
FROZEN = {
    "reliable01": "0d2afae859b8fac597612b8029420e7b7e9779297d9e682a059f4b24188efea3",
    "study01": "bf3bae07a4865415343631e3be37526b1ff931c8fb3a11a2bff1f1777e3b2fea",
    "dual01": "cc62a18a1ea0c68da7381f72225f1032e3cc5239fd4cb2bb7b8213ad50f76d58",
}


def _recent(batch):
    raw = Path(__file__).with_name(f"{batch}-failures.json").read_bytes()
    require(sha256(raw).hexdigest() == FROZEN[batch])
    for case, row in json.loads(raw).items():
        if "reason" in row:
            require("versions" not in row)
            continue
        plan = study.CASES[case]
        old = study.base._evidence(plan, row["recipe"])
        proof = study._compute(study.run.batch(plan), old, study=True)
        require(old.issue == proof.issue and old.topic == proof.topic)
        for v in row["versions"]:
            fields = v["fields"]
            require(fields.keys() == corpus.FIELDS and not corpus.check_review(v, fields))
            for text in fields.values():
                corpus.safe_text(text)
            first, middle, last = (fields[k].splitlines() for k in corpus.ROLES)
            prose = writing.parse_prose(dict(
                title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
                alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=first[0],
                observation=first[3:], comparison=middle[2:], context=last[2:-2],
                caution=last[-2], follow_up=last[-1]))
            # Restore only inside reconstruction. Never yield in the historical layout.
            with archived_layout() if batch == "study01" else nullcontext():
                draft = writing.compose(proof, writing.editorial_outline(proof), prose)
                material = article._review_content(draft, proof)
                material["series_count"] = {k: len(g) for k, g in material["plots"].items()}
            require(material["fields"] == fields)
            yield dict(batch=batch, case=case, recipe=row["recipe"], unlocated=[], **v), material, proof


def materials():
    yield from study.materials()
    # Pre-experiment denominator stays at 118. Post-test records replay separately.
    for batch in ("study01", "dual01"):
        yield from _recent(batch)


def _annotations(v):
    lines = corpus.sentences(v["fields"])
    counts = Counter((k, text) for k, seq in lines.items() for text in seq)
    by_text = {key: set() for key, n in counts.items() if n == 1}
    partners = set()
    for item in v["objections"] + v["pairs"]:
        field = item["block_id"]
        key = field, lines[field][item["sentence"]-1]
        if key not in by_text:
            continue
        if "code" in item:
            by_text[key].add(item["code"])
        else:
            partners.add(key)
    return by_text, partners


def _comparison(before, after):
    left, partners = _annotations(before)
    right, _ = _annotations(after)
    keys = left.keys() & right.keys()
    new = {key for key in keys if not left[key] and right[key]}
    counts = Counter(unchanged=len(keys), newly_flagged=len(new), former_partners=len(new & partners),
                     pairs_with_new_flags=int(bool(new)), comparable=1)
    for key in keys:
        if left[key]:
            counts["same_codes" if left[key] == right[key] else
                   "changed_codes" if right[key] else "no_longer_flagged"] += 1
        elif not right[key]:
            counts["neither"] += 1
    return counts, Counter(code for k in new for code in right[k])


def analysis(rows):
    prior, seen = {}, set()
    counts, transitions, codes = Counter(), Counter(), Counter()
    copies = defaultdict(list)
    for v, material, proof in rows:
        key = v["batch"], v["case"]
        identity = (*key, v["revision"])
        require(identity not in seen and material["fields"] == v["fields"])
        seen.add(identity)
        require(proof.issue.batch_digest == study.base.checksum(study.run.batch(study.CASES[key[1]])))
        counts["versions"] += 1
        counts["objections"] += len(v["objections"])
        counts["pairs"] += len(v["pairs"])
        previous = prior.get(key)
        prior[key] = None
        if "missing" in v:
            counts["missing"] += 1
            counts["partial_facts_only"] += len(v.get("facts", []))
            continue
        if v.get("unlocated") or v.get("invalid_fields"):
            counts["invalid_location"] += 1
            continue
        counts["valid"] += 1
        copies[study.base.checksum(material)].append(identity)
        if previous:
            require(previous["revision"] + 1 == v["revision"])
            diff, added = _comparison(previous, v)
            transitions.update(diff)
            codes.update(added)
        prior[key] = v
    counts.update(batches=len({k[0] for k in prior}), manuscripts=len(prior),
                  duplicate_review_inputs=sum(len(ids)-1 for ids in copies.values()))
    return dict(counts=counts, transitions=transitions, new_codes=codes)


if __name__ == "__main__":
    print(json.dumps(analysis(materials()), indent=2, sort_keys=True))
