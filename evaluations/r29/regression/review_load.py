"""Offline R29 review transport replay.

The pinned reader text and historical review are originals. Evidence, layout bindings,
and copy digests are reconstructed from the synthetic cases. No original request,
edit rights, or new verdict is implied. Only the reconstructed input crosses the wire.
"""
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evaluations.r29 import run
from quantpact import daily_article as article, daily_layout, daily_panels, daily_review_pack
from quantpact.common import checksum
from quantpact.daily_check import recheck
from quantpact.daily_evidence import bind, evidence_digest
from quantpact.daily_recipes import compute
from quantpact.daily_topics import _rank_records
from quantpact.daily_types import Article29, Block, Cover, IssueKey


corpus = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("corpus.py"))))
COLUMNS = Path(__file__).with_name("arch01-failures.json")
COLUMN_DIGEST = "26dee3dfc713221949ef01c9350afa9d42df7e145db72f1f94331544515b99a9"
PLAN_DIGEST = "27d1d89ca8f2c0aef2ddd9dbe9ce0b524c4cb7c946da8b8d7853a2484ea0a5bd"


def _versions():
    raw = COLUMNS.read_bytes()
    corpus.require(sha256(raw).hexdigest() == COLUMN_DIGEST and run.VERSION == PLAN_DIGEST)
    yield from corpus.replay()
    for case, row in json.loads(raw).items():
        for review in row.get("versions", []):
            fields = review["fields"]
            corpus.require(fields.keys() == corpus.FIELDS)
            for text in fields.values():
                corpus.safe_text(text)
            yield dict(batch="arch01", case=case, recipe=row["recipe"],
                       unlocated=corpus.check_review(review, fields), **review)


def _evidence(case, recipe):
    corpus.require(recipe == case.get("recipe") if case["id"] != "AUTO" else recipe in case["expect"])
    batch = run.batch(case)
    batch["digest"] = checksum(batch)
    edition = case.get("edition", "daily")
    gap = {"daily": 0, "weekly": 1, "explain": 2}[edition]
    issue = IssueKey(account_alias=run.ACCOUNT, column="合成演练", edition=edition,
                     as_of=run.PLAN["as_of"], issue_day=str(run.END.date()+timedelta(days=gap)),
                     batch_digest=batch["digest"])
    ranking = _rank_records(batch, issue, (), {})
    topic, = (item for item in ranking.topics if item.recipe == recipe)
    return bind(issue, topic, compute(issue, topic, batch), recheck(issue, topic, batch))


def _layouts(evidence):
    plans, charts = daily_panels._original_panels(evidence)
    yield daily_layout.enrich(evidence, plans, charts)
    yield daily_layout.enrich(evidence, plans, charts, legacy_common=True, legacy_pair=True)
    yield plans, charts
    yield daily_panels._original_panels(evidence, legacy_split=True)


def _reconstruct(version, evidence):
    """Recover only matching citation spans. Do not feed old prose through a new writer."""
    fields = version["fields"]
    column = version["batch"] == "arch01"
    parts = {r: fields[r].split("\n") for r in corpus.ROLES}
    for panels, charts in _layouts(evidence):
        if all(article.resolve_text(p.facts, evidence) == parts[r][int(r == "observation")]
               for r, p in zip(corpus.ROLES, panels, strict=True)):
            break
    else:
        raise ValueError("无法按原题核实历史读数")

    blocks, figures = [], []
    for role, panel, chart in zip(corpus.ROLES, panels, charts, strict=True):
        lines = parts[role]
        offset = int(role == "observation")
        lines[offset] = panel.facts
        if column:
            lines[offset+1] = "{{finding:" + role + "}}"
        blocks.append(Block(block_id=role, heading=fields[role+".heading"], text="\n".join(lines)))
        caption = fields[f"chart.{role}.caption"]
        citation = panel.citation
        # Three early turnover captions precede the addition of the middle-tier label.
        if role == "observation" and version["recipe"] == "turnover_concentration" and caption.startswith("剩余净额为"):
            citation = "剩余净额为{{value:rest_one}}。"
        prefix = article.resolve_text(citation, evidence)
        corpus.require(caption.startswith(prefix))
        figures.append(chart.model_copy(update={"title": fields[f"chart.{role}.title"],
                                                 "caption": citation + caption[len(prefix):]}))
    return Article29(schema_id="column29" if column else "article29", style_version="plain",
                     calculation_digest=daily_panels.calculation_digest(evidence) if column else None,
                     evidence_digest=evidence_digest(evidence), title=fields["title"], summary=fields["summary"],
                     alternatives=(fields["alternative.0"], fields["alternative.1"]),
                     cover=Cover(title=fields["cover.title"], subtitle=fields["cover.subtitle"]),
                     blocks=tuple(blocks), chart_specs=tuple(figures))


def materials():
    """Yield (archived version, reconstructed review input) for all 105 editions."""
    cases = {case["id"]: case for case in [*run.PLAN["normal"], run.PLAN["auto"]]}
    proofs = {}
    for version in _versions():
        case, recipe = key = version["case"], version["recipe"]
        if key not in proofs:
            proofs[key] = _evidence(cases[case], recipe)
        evidence = proofs[key]
        draft = _reconstruct(version, evidence)
        corpus.require(article._reader_fields(draft, evidence) == version["fields"])
        body = article._review_content(draft, evidence)
        body["series_count"] = {role: len(series) for role, series in body["plots"].items()}
        yield version, body


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def verify(version, material):
    """Compare each JSON field after transport, including types, missing keys and list order."""
    before = {key: _json(value) for key, value in material.items()}
    wire = json.loads(json.dumps(daily_review_pack.for_desk(material), ensure_ascii=False, allow_nan=False))
    # Check exactly what an independent reviewer can see before the local decoder runs.
    expected = corpus.sentences(version["fields"])
    corpus.require(wire["sheet"] == 1 and wire["fields"] == {
        key: [[n, "", text] for n, text in enumerate(lines, 1)] for key, lines in expected.items()
    })
    restored = daily_review_pack.unpack(wire)
    for body in (material, restored):
        for key in before.keys() | body.keys():
            if key not in body or key not in before or _json(body[key]) != before[key]:
                raise ValueError(f"审稿回放字段不符 {key}")
    fields = restored["fields"]
    corpus.require(fields == version["fields"])
    lines = {k: [m[0] for m in article.reader_sentences(v)] for k, v in fields.items()}
    corpus.require(lines == expected)
    corpus.require(corpus.check_review(version, fields) == version["unlocated"])
    return wire


if __name__ == "__main__":
    for version, material in materials():
        wire = verify(version, material)
        print(version["batch"], version["case"], version["revision"],
              len(_json(daily_review_pack.for_editor(material))), len(_json(wire)))
