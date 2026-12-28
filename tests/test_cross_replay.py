import sys
from pathlib import Path
import pytest
from test_research import batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from cross_replay import freeze_cross, control


def test_frozen_controls(tmp_path):
    data = batch(tmp_path)
    r = control(data)
    for bad in (dict(r, digest="wrong"), dict(r, signals={}), dict(r, group={})):
        with pytest.raises(ValueError):
            freeze_cross(tmp_path / "wrong", data, bad)
    root = tmp_path / "old"
    base = freeze_cross(root, data, r)
    assert (len(base["signals"]), sum(map(len, base["group"].values())), len(base["pairs"])) == (
        10,
        30,
        6,
    )
    with pytest.raises(FileExistsError):
        freeze_cross(root, data, r)


def test_private_evaluation(tmp_path):
    from cross_replay import evaluate, prepare
    import csv

    d = batch(tmp_path)
    root = tmp_path / "test"
    r = control(d)
    b = freeze_cross(root, d, r)
    dest = prepare(root, b, r)
    assert evaluate(dest) == {"complete": False, "scores": 0, "timings": 0}
    for name in ("blind/scores.csv", "timing.csv"):
        p = dest / name
        rows = list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))
        for row in rows[1:]:
            if name.startswith("blind"):
                row[1:] = ["2"] * 5 + ["0", "1", ""]
            else:
                row[4:] = ["8", "0", "1", "0", "0"]
        with p.open("w", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(rows)
    full = evaluate(dest)
    assert full["complete"] and full["wins"] == 0 and not full["passed"]
    p.write_text(p.read_text().replace(",13,", ",12,"))
    with pytest.raises(ValueError):
        evaluate(dest)


def test_cross_audit_rejects_faults(tmp_path):
    from cross_replay import audit_cells, audit_feature
    from test_cross_article import sample
    from test_cross_evidence import cross_batch
    from copy import deepcopy
    from dataclasses import replace

    s, focus, edits, r = sample(tmp_path)
    d = cross_batch(tmp_path)
    audit_cells(d, s)
    f = s["facts"]
    for k in ("cross.main.held.rest.net", "cross.half.held.head.n", "cross.double.lost.rest.n"):
        old = f[k]
        for fault in (
            replace(old, raw=old.raw + 1),
            replace(old, denominator=1000),
            replace(old, digest="wrong"),
        ):
            f[k] = fault
            with pytest.raises(ValueError):
                audit_cells(d, s)
        f[k] = old
    for key in ("group", "counter", "sections", "text", "chart"):
        bad = deepcopy(r)
        bad[key] = None
        with pytest.raises(ValueError):
            audit_feature(s, focus, edits, bad)
    day = d["days"][s["day"]]
    a, b = list(day)[:2]
    day[a], day[b] = day[b], day[a]
    with pytest.raises(ValueError):
        audit_cells(d, s)


def test_trial_sandbox(tmp_path):
    from editorial_trial import trial
    from fastapi.testclient import TestClient

    batch(tmp_path)
    with TestClient(trial(tmp_path, tmp_path / "trial"), base_url="http://127.0.0.1") as c:
        assert c.get("/").status_code == 200
        for p in ("update", "schedule", "export", "pin", "suggest"):
            assert c.post("/api/market/" + p, json={}).status_code == 403
        assert c.get("/models").status_code == 403
        assert not (tmp_path / "trial" / "market" / "latest.json").samefile(tmp_path / "latest.json")


def test_direction_independent_of_render(tmp_path):
    from cross_replay import audit_cells
    from test_cross_article import sample
    from test_cross_evidence import cross_batch

    s, _, _, _ = sample(tmp_path)
    d = cross_batch(tmp_path)
    s["cross"]["views"]["main"]["opposite"]["held"] = False
    with pytest.raises(ValueError):
        audit_cells(d, s)
    s["cross"]["views"]["main"]["opposite"]["held"] = True
    s["cross"]["members"]["main"] = "other"
    with pytest.raises(ValueError):
        audit_cells(d, s)
