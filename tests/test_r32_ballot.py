"""Synthetic ballots test accounting, not a human opinion on any actual article."""

from datetime import date
import json

import pytest

from evaluations.r32.h import ballot as b, trial


def paper():
    spec = b.plan()
    key = dict(run="test", protocol=b.digest(spec), cases={})
    ballot = dict(run="test", rubric="R32", final=True, rows={})
    for k, t in spec["cases"].items():
        key["cases"][k] = {}
        row = ballot["rows"][k] = dict(ids={}, mode="review", winner="B", why="test")
        for label, side in zip("AB", b.SIDES, strict=True):
            row["ids"][label] = k + label
            key["cases"][k][label] = dict(side=side, id=k + label, charts=2, available=True, issues=[])
            for field in ["answer", "lead", "phone"]:
                row[label + "." + field] = "yes"
            for field in b.GATES:
                row[label + "." + field] = "pass"
            row[label + ".note"] = "test"
            for i, (_, cap, _) in enumerate(b.RUBRIC):
                row[f"{label}.m{i}"] = str(cap)
                row[f"{label}.r{i}"] = "test"
            for i, _ in enumerate(t["slots"]):
                row[f"{label}.chart{i}"] = str(i + 1)
    return key, ballot


def test_hard_conditions_and_denominators():
    key, form = paper()
    for i, field in enumerate(b.GATES, 1):
        form["rows"][f"T{i:02}"]["B." + field] = "unknown"
    form["rows"]["T05"]["winner"] = "tie"
    form["rows"]["T06"].update(mode="missing", winner="")
    key["cases"]["T07"]["B"]["issues"] = ["machine"]
    form["rows"]["T08"]["B.answer"] = "no"
    result = b.tally(key, form)
    assert result["total"] == 20 and result["slots"] == 27
    assert result["ties"] == result["missing"] == 1
    assert result["stats"]["candidate"] == dict(
        wins=18, qualified=13, verified=14, answered=18, lead=18, direct=19, phone_checked=19
    )
    assert result["gates"] == dict(wins=True, lead=True, quality=False, charts=False)


@pytest.mark.parametrize(
    "field,value",
    [
        ("B.chart1", "1"),
        ("A.chart0", "3"),
        ("B.m0", "21"),
        ("B.r3", " "),
        ("B.rights", ""),
        ("ids", {}),
        ("mode", "missing"),
    ],
)
def test_invalid_answers(field, value):
    key, form = paper()
    form["rows"]["T02"][field] = value
    with pytest.raises(ValueError):
        b.tally(key, form)


def test_no_draft_cannot_win():
    key, form = paper()
    key["cases"]["T01"]["A"]["available"] = False
    with pytest.raises(ValueError):
        b.tally(key, form)
    form["rows"]["T01"].update(mode="missing", winner="")
    assert b.tally(key, form)["stats"]["candidate"]["wins"] == 19
    form["rows"]["T01"]["mode"] = "single"
    stats = b.tally(key, form)["stats"]
    assert stats["candidate"]["qualified"] == 20 and stats["base"]["qualified"] == 19
    assert stats["candidate"]["wins"] == 19 and stats["candidate"]["direct"] == 27


def test_seal(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    dest = tmp_path / "pack"
    spec = b.plan()
    for k, t in spec["cases"].items():
        for side in b.SIDES:
            (src / f"{k}-{side}.json").write_bytes(
                b.encode(dict(source=spec[side], input=t["input"], error="test", seconds=0.1))
            )
    original = src / "T01-base.json"
    draft = b.read(original)
    original.write_bytes(b.encode(dict(draft, html="<h1>test</h1>")))
    with pytest.raises(ValueError, match="失败记录异常"):
        b.package(src, tmp_path / "conflict")
    del draft["error"]
    draft.update(html="<h1>test</h1>", batch="incorrect", charts=0, pending=[], warning="", refs={})
    original.write_bytes(b.encode(dict(draft, seconds=60.01)))
    with pytest.raises(ValueError, match="超过时限"):
        b.package(src, tmp_path / "timeout")
    original.write_bytes(b.encode(draft))
    anchor = b.package(src, dest)
    key = b.verify(dest, anchor)
    base = next(item for item in key["cases"]["T01"].values() if item["side"] == "base")
    assert base["available"] and "批次不匹配" in base["issues"]
    form = dict(
        run=key["run"],
        rubric="R32",
        rows={
            k: dict(mode="missing", why="test", ids={label: m["id"] for label, m in v.items()})
            for k, v in key["cases"].items()
        },
    )
    with pytest.raises(ValueError):
        b.tally(key, form)
    final = tmp_path / "final.json"
    final.write_text(json.dumps(dict(form, final=True)))
    b.finish(dest, anchor, final)
    with pytest.raises(FileExistsError):
        b.finish(dest, anchor, final)
    for name in ("review.html", "sealed/key.json", "sealed/paired/T11-base.json"):
        file = dest / name
        raw = file.read_bytes()
        file.write_bytes(raw + b" ")
        with pytest.raises(ValueError):
            b.verify(dest, anchor)
        file.write_bytes(raw)


def test_trial():
    rows = trial.template(date(2026, 12, 29))
    blank = trial.summarize(rows)
    assert blank["unknown"] == 14 and blank["target_met"] is None
    for i, (a, c) in enumerate([(10, 7), (5, None), (40, 28), (70, 49)]):
        rows[i].update(
            state="达标",
            reason="test",
            attempt=str(i),
            version="R32",
            evidence="test",
            sources={k: ["原生"] for k in trial.STAGES},
            approved=True,
            published=i == 0,
            missing="未计时",
            edits={
                v: dict(task=str(i), standard="same", batch="test", evidence=v, passed=True, minutes=m)
                for v, m in zip(trial.VERSIONS, [a, c], strict=True)
            },
        )
    rows[4].update(state="跳过", reason="test")
    result = trial.summarize(rows)
    assert (result["planned"], result["attempted"], result["published"], result["pairs"]) == (5, 4, 1, 3)
    assert result["target_met"] and result["reduction"] == 0.30 and len(result["missing"]) == 2
    rows[0]["edits"]["R31"]["batch"] = "other"
    assert trial.summarize(rows)["pairs"] == 2
    rows[0]["approved"] = False
    with pytest.raises(ValueError):
        trial.summarize(rows)
    with pytest.raises(ValueError):
        trial.summarize(rows[1:] + rows[1:2])


def test_trial_retries_and_boundary():
    rows = trial.template(date(2026, 12, 29))
    for i in range(3):
        rows[i].update(
            state="达标",
            reason="test",
            attempt=str(i),
            version="R32",
            evidence="test",
            sources={k: ["原生"] for k in trial.STAGES},
            approved=True,
            edits={
                v: dict(task=str(i % 2), standard="same", batch="test", evidence=v, passed=True, minutes=m)
                for v, m in zip(trial.VERSIONS, [10.1, 7.07 if i < 2 else 50], strict=True)
            },
        )
    result = trial.summarize(rows)
    assert result["pairs"] == 2 and result["target_met"] and result["reduction"] == 0.30
    assert "重复" in result["missing"][rows[2]["day"]]
    for row in rows[:3]:
        row["edits"]["R31"]["minutes"] = 0
    assert trial.summarize(rows)["target_met"] is None


def test_swapped_labels_keep_scores_with_drafts():
    key, form = paper()
    task = key["cases"]["T01"]
    task["A"], task["B"] = task["B"], task["A"]
    row = form["rows"]["T01"]
    row.update(ids={label: entry["id"] for label, entry in task.items()}, winner="A")
    row["B.m1"] = "0"
    result = b.tally(key, form)
    assert result["stats"]["candidate"]["wins"] == 20
    assert result["stats"]["candidate"]["qualified"] == 20
    assert result["stats"]["base"]["qualified"] == 19


def test_structured_figure_recheck(tmp_path, monkeypatch):
    from evaluations.r32.meeting import client_for

    monkeypatch.setenv("QUANTPACT_MEETING_REHEARSAL", "1")
    data = b.sample("turn", "+++------ +--++----")
    post = client_for(tmp_path / "market", data)
    view = post()
    claim = next(c for c in view["cards"] if c["key"] == "turn")["claims"][0]
    draft = post(stamp=view["stamp"], action="写", key="turn", layout=dict(claim=claim))
    draft.update(batch=draft["trace"]["batch"], charts=1)
    task = dict(plots=[[2, 1, 2]], slots=["进留出"], day=max(data["days"]))
    assert b.checks(draft, data, task, "candidate") == dict(issues=[], checked=3)
    draft["trace"]["plots"][0]["values"][0] = 1
    assert "图值与独立计算不一致" in b.checks(draft, data, task, "candidate")["issues"]
