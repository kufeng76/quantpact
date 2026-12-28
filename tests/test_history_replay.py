import sys
from pathlib import Path

import pytest
from test_research import batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from history_replay import control, freeze_history


def test_frozen_history(tmp_path):
    data = batch(tmp_path)
    r = control(data)
    for bad in (dict(r, digest="wrong"), dict(r, signals={}), dict(r, group={})):
        with pytest.raises(ValueError):
            freeze_history(tmp_path / "wrong", data, bad)
    root = tmp_path / "old"
    base = freeze_history(root, data, r)
    assert (len(base["signals"]), sum(map(len, base["group"].values())), len(base["pairs"])) == (
        10,
        30,
        6,
    )
    with pytest.raises(FileExistsError):
        freeze_history(root, data, r)


def test_history_audit(tmp_path):
    import copy

    from history_replay import audit_rows

    from quantpact import market

    d = batch(tmp_path)
    s = market.analyze(d)
    audit_rows(d, s)
    for change in ("dates", "total", "swapped", "direction", "citation"):
        r = copy.deepcopy(s)
        v = r["history_groups"]
        if change == "dates":
            v["slots"].reverse()
        if change == "total":
            v["bands"]["low"]["n"] += 1
        if change == "swapped":
            v["buckets"][0]["members"] = "wrong"
        if change == "direction":
            v["signature"] = ("mid", -1)
        if change == "citation":
            r["facts"]["history.low.net"] = s["facts"]["history.high.net"]
        with pytest.raises(ValueError):
            audit_rows(d, r)


def test_history_blind(tmp_path):
    from history_replay import evaluate_history, prepare_history

    d = batch(tmp_path)
    r = control(d)
    b = freeze_history(tmp_path / "base", d, r)
    for group in r["group"].values():
        group["history"] = "new"
    root = prepare_history(tmp_path, b, r)
    assert evaluate_history(root)["complete"] is False
    key = (root / "key.json").read_bytes()
    assert prepare_history(tmp_path, b, r) == root and key == (root / "key.json").read_bytes()
    p = root / "timing.csv"
    p.write_text(p.read_text().replace(",15,", ",13,"))
    with pytest.raises(ValueError):
        evaluate_history(root)


def test_swapped_forms_and_key(tmp_path):
    import json
    from history_replay import prepare_history, evaluate_history

    d = batch(tmp_path)
    r = control(d)
    b = freeze_history(tmp_path / "base", d, r)
    for group in r["group"].values():
        group["history"] = "new"
    root = prepare_history(tmp_path, b, r)
    f = root / "blind/scores.csv"
    old = f.read_bytes()
    f.write_text(
        "编号,a,b,c,d,e,f,g,h\n"
        + "".join(f"{i}{a},2,2,2,2,2,0,1,ok\n" for i in range(1, 7) for a in "AB")
    )
    with pytest.raises(ValueError):
        evaluate_history(root)
    f.write_bytes(old)
    key = root / "key.json"
    k = json.loads(key.read_bytes())
    k["answers"]["1"] = "A" if k["answers"]["1"] == "B" else "B"
    key.write_text(json.dumps(k))
    with pytest.raises(ValueError):
        evaluate_history(root)


def test_trial_sources(tmp_path, monkeypatch):
    import editorial_trial

    monkeypatch.setattr(editorial_trial, "__file__", str(tmp_path / "tools/editorial_trial.py"))

    for version in ("13", "14"):
        source = tmp_path / f".superpowers/sdd/2026-12-22-quantpact-round-{int(version) + 1}/start/src"
        package = source / "quantpact"
        package.mkdir(parents=True)
        with pytest.raises(SystemExit):
            editorial_trial.trial_source(version)
        (package / "lead_article.py").touch()
        if version == "14":
            with pytest.raises(SystemExit):
                editorial_trial.trial_source(version)
            (package / "cross_article.py").touch()
        assert editorial_trial.trial_source(version) == source
        (package / "history_article.py").touch()
        with pytest.raises(SystemExit):
            editorial_trial.trial_source(version)


@pytest.mark.parametrize("field", ["display", "fact_id"])
def test_independent_rate_and_id(tmp_path, field):
    from dataclasses import replace
    from history_replay import audit_rows
    from quantpact import market

    d = batch(tmp_path)
    s = market.analyze(d)
    key = "history.low.rate"
    s["facts"][key] = replace(s["facts"][key], **{field: "wrong"})
    with pytest.raises(ValueError):
        audit_rows(d, s)
