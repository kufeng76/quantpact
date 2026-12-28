"""Frozen synthetic repeat readings. Inherited socket only. No path to a publication verdict."""
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import socket
import sys
import time

from quantpact import daily_composition as writing, daily_sentence as ds
from quantpact.daily_host import _prompt
from quantpact.daily_proof import verify
from . import quality
import runpy
from types import SimpleNamespace

reliability = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("regression")/"reliability.py")))

CASES = {"V2": 3, "S1": 1}
DESKS = ("facts", "editor")
ORDER = [(i, c, d) for i in (1, 2) for c in CASES for d in DESKS]


def inputs(*, current=False, checked=False, stable=False):
    result = {}
    for v, body, proof in reliability._recent("dual01"):
        case = v["case"]
        if CASES.get(case) != v["revision"]:
            continue
        fields = body["fields"]
        first, middle, end = (fields[k].splitlines() for k in reliability.corpus.ROLES)
        prose = writing.parse_prose(dict(
            title=fields["title"], cover_line=fields["cover.title"], summary=fields["summary"],
            alternatives=[fields["alternative.0"], fields["alternative.1"]], lead=first[0],
            observation=first[3:], comparison=middle[2:], context=end[2:-2],
            caution=end[-2], follow_up=end[-1]))
        doc = writing.compose(proof, writing.editorial_outline(proof), prose)
        body.update(verification=verify(proof), editable=writing.editable(proof, prose, source=doc),
                    slot_room=writing.slot_room(prose))
        if checked or stable:
            from quantpact.daily_checked_review import attach
            attach(body, proof, stable=stable)
        elif current:
            from quantpact.daily_dispute import witnesses
            body["witnesses"] = witnesses(body)
        for desk in DESKS:
            text = _prompt("critique", body, desk)
            wire = json.loads(text.splitlines()[-1])
            quality.check(ds.unpack(wire) == body and (case, desk) not in result)
            result[case, desk] = (body, text)
    quality.check(len(result) == 4)
    return result


def summarize(rows):
    quality.check([(x["round"], x["case"], x["desk"]) for x in rows] == ORDER)
    comparisons = []
    for case in CASES:
        for desk in DESKS:
            left, right = [r for r in rows if r["case"] == case and r["desk"] == desk]
            quality.check(left["prompt_hash"] == right["prompt_hash"])
            comparison = dict(case=case, desk=desk, comparable=False)
            comparisons.append(comparison)
            if "issues" not in left or "issues" not in right:
                continue
            a, b = ({(o["id"], o["code"]) for o in row["issues"]} for row in (left,right))
            endpoints = [{tuple(sorted((o["id"],o["other"]))) for o in row["issues"] if "other" in o}
                         for row in (left,right)]
            comparison.update(comparable=True, decision=bool(a)==bool(b), exact=a==b,
                              common_pairs=len(endpoints[0] & endpoints[1]),
                              union_pairs=len(endpoints[0] | endpoints[1]),
                              common=len(a & b), union=len(a | b),
                              common_positions=len({n for n,_ in a} & {n for n,_ in b}),
                              union_positions=len({n for n,_ in a} | {n for n,_ in b}))
    return comparisons


def read(adapter, case, desk, trial, body, prompt):
    row = dict(case=case, desk=desk, round=trial, prompt_hash=sha256(prompt.encode()).hexdigest())
    call = dict(stage="critique")
    start = time.monotonic()
    try:
        response = adapter.complete(dict(prompt=prompt, stage="critique", expires_ms=int(time.time()*1000)+240000), call)
        from quantpact.daily_ruling import decode
        clean = decode(body, desk, response)
        if "audit" in clean:
            row["audit"] = clean["audit"]
        row["issues"] = clean["objections"]
    except ds.InvalidReview as exc:
        row["error"] = exc.code
    except (ValueError, OSError, quality.StreamFailure) as exc:
        if not adapter.synchronized or adapter.changed:
            raise
        row["error"] = adapter.failure(exc)
    return row | dict(seconds=round(time.monotonic()-start, 4), **call)


def main(fd):
    quality.environment()
    identity = quality.current()
    quality.check(identity["engine"]["model"] == quality.MODEL)
    work = inputs(stable=True)
    folder = quality.ROOT / "var/r29study/repeat05"
    quality.check(folder.resolve() == folder)
    ledger = folder / "readings.jsonl"
    with socket.socket(fileno=os.dup(fd)) as sock, ledger.open("a+") as out:
        fcntl.flock(out, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out.seek(0)
        events = [json.loads(line, object_pairs_hook=quality.unique_object) for line in out]
        quality.check(not events or events[0] == identity)
        adapter = quality.Controller(sock,identity)
        def record(item):
            print(json.dumps(item, allow_nan=False), file=out, flush=True)
            os.fsync(out.fileno())
        if not events:
            record(identity)
        rows = []
        for seq, (trial, case, desk) in enumerate(ORDER):
            reserved = dict(reserved=[trial, case, desk])
            if len(events) > 2*seq+1:
                quality.check(events[2*seq+1] == reserved)
                if len(events) == 2*seq+2:
                    # Never reuse a reserved identity after an interrupted stream.
                    row = dict(case=case, desk=desk, round=trial, error="interrupted",
                               prompt_hash=sha256(work[case,desk][1].encode()).hexdigest())
                    record(row)
                else:
                    row = events[2*seq+2]
                rows.append(row)
                continue
            record(reserved)
            row = read(adapter, case, desk, trial, *work[case,desk])
            record(row)
            rows.append(row)
            quality.check(adapter.synchronized and not adapter.changed)
        quality.check(len(events) <= 1+2*len(ORDER))
        record(dict(comparisons=summarize(rows)))


if __name__ == "__main__":
    quality.check(len(sys.argv) == 2 and int(sys.argv[1]) >= 3)
    main(int(sys.argv[1]))
