"""Acceptance must recompute adjudication from both reviews and the original copy."""
from copy import deepcopy
import json
import sqlite3

import pytest

from evaluations.r29 import quality
from test_daily_ruling import run_trial
from quality_support import COMMON


def test_ruling_calls_cannot_be_relabelled_or_skipped(workspace):
    status, _, folder, row = run_trial(workspace, fixed=True, mixed=True)
    assert status == 0 and row["protocol"] == 5
    calls = row["calls"]
    author, facts, editor, ruling, *final = calls
    assert editor["deferred"] is True and "objections" not in editor
    assert ruling["desk"] == "ruling" and ruling["objections"] == 2
    quality.validate_redraft(folder, row)
    for sequence in ([author, facts, ruling, *final], [author, facts, editor, *final],
                     [author, facts, ruling, editor, *final]):
        with pytest.raises(ValueError):
            quality.validate_redraft(folder, row | dict(calls=sequence))
    for index, change in ((2, dict(receipt="0"*64)), (2, dict(deferred=False)), (2, dict(objections=1)),
                          (2, dict(copy_digest="f"*64)), (3, dict(desk="editor")), (3, dict(objections=1))):
        altered = deepcopy(calls)
        altered[index].update(change)
        with pytest.raises(ValueError):
            quality.validate_redraft(folder, row | dict(calls=altered))


def test_rehashed_checkpoints_do_not_replace_review_or_authority(workspace):
    status, _, folder, row = run_trial(workspace, fixed=True, mixed=True)
    assert status == 0
    database = next(folder.rglob("jobs.sqlite3"))
    with sqlite3.connect(database) as db:
        for stage, field, path, replacement in (
            ("reading", "input", ("desk",), "facts"),
            ("reading", "output", ("casebook", "fixed"), []),
            ("reading", "output", ("casebook", "groups", 0, "covers"), []),
            ("reading", "output", ("editor", "objections"), []),
            ("reading", "output", ("coverage",), []),
            ("critique", "output", ("ruling_coverage",), []),
            ("critique", "output", ("edits", "ruling", 0, "id"), 1002),
            ("critique", "output", ("edits", "ruling", 0, "replacement"), "换个范围还成立吗"),
            ("critique", "output", ("critique", "objections", 0, "code"), "stance"),
        ):
            raw, = db.execute(f"SELECT {field} FROM steps WHERE request=? AND rev=1", (stage,)).fetchone()
            data = cursor = json.loads(raw)
            for key in path[:-1]:
                cursor = cursor[key]
            assert cursor[path[-1]] != replacement
            cursor[path[-1]] = replacement
            update = f"UPDATE steps SET {field}=?, {field}_hash=? WHERE request=? AND rev=1"
            forged = json.dumps(data)
            db.execute(update, (forged, quality.score.digest(forged.encode()), stage))
            db.commit()
            with pytest.raises(ValueError):
                quality.validate_redraft(folder, row)
            db.execute(update, (raw, quality.score.digest(raw.encode()), stage))
            db.commit()
    assert quality.main([*COMMON, "--score"]) == 1


def test_full_budget_replays_three_rulings_and_one_confirmed_timeout(workspace):
    from test_daily_study_flow import study_reply
    from quality_support import dispatch

    fixes = iter(["午后收入一亿元", "怎样对照交易名单"])
    titles = iter(["重合名单怎么选", "先看日期还是金额", "名单合并后还能比吗"])
    lost = False

    def reply(request):
        nonlocal lost
        if request["stage"] == "repair":
            return dict(model=request["model"], id=request["id"], text=json.dumps({"changes": {"title": next(fixes)}}))
        response = study_reply(request)
        payload = json.loads(response["text"])
        wire = json.loads(request["prompt"].splitlines()[-1])
        if request["stage"] == "copy":
            payload["title"] = "题" * 20
        elif wire["desk"] == "editor" and "editable" in wire:
            payload["objections"] = [dict(id=wire["fields"]["title"][0][0], code="scope")]
        elif wire["desk"] == "ruling":
            if not lost:
                lost = True
                return dict(model=request["model"], id=request["id"], error="empty_timeout")
            target, = wire["casebook"]["targets"]
            payload = dict(reviewed=wire["reviewed"],
                           changes=[dict(id=target, basis="限定比较对象", replacement=next(titles))])
        return response | dict(text=json.dumps(payload))

    status, requests = dispatch(reply, "V2")
    assert status == 0 and len(requests) == 15
    folder = workspace/"normal/V2"
    row = json.loads((folder/"result.json").read_text())
    assert row["revision"] == 6 and row["budget"]["model_left"] == row["budget"]["repairs_left"] == 0
    assert sum("deferred" in c for c in row["calls"]) == 3
    timeout, = [c for c in row["calls"] if c.get("recovered")]
    assert timeout["desk"] == "ruling"
    quality.validate_redraft(folder, row)
    with pytest.raises(ValueError):
        quality.validate_redraft(folder, row | dict(calls=[c for c in row["calls"] if c is not timeout]))
