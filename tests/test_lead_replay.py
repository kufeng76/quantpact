import sys
from pathlib import Path
import pytest
from test_research import batch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from lead_replay import freeze_leads


def test_baseline_is_complete_and_immutable(tmp_path):
    root = tmp_path / "control"
    d = batch(tmp_path)
    base = freeze_leads(root, d)
    assert (len(base["days"]), len(base["pairs"]), sum(map(len, base["group"].values()))) == (10, 6, 30)
    with pytest.raises(FileExistsError):
        freeze_leads(root, d)


def test_audit_rejects_faults(tmp_path):
    from lead_replay import audit_turnover, check_draft
    from dataclasses import replace
    from quantpact.lead_article import build_lead
    from quantpact import market
    from quantpact.stories import rank_updates, daily_lead
    from copy import deepcopy

    data = batch(tmp_path)
    d = max(data["days"])
    for row, x in zip(data["days"][d].values(), [200000, 200000, 0]):
        row[2] = str(x)
    s = market.analyze(data)
    audit_turnover(data, s)
    wrong = deepcopy(data)
    for row, x in zip(wrong["days"][d].values(), [210000, 190000, 0]):
        row[2] = str(x)
    with pytest.raises(ValueError):
        audit_turnover(wrong, s)
    for k in ("tail.main.removed", "tail.main.share", "cell.held.net"):
        f = s["facts"][k]
        s["facts"][k] = replace(f, raw=f.raw + 1)
        with pytest.raises(ValueError):
            audit_turnover(data, s)
        s["facts"][k] = f
    dec = daily_lead(s, rank_updates(s, s["depth"]["prior"], []), s["turnover"]["prior"])
    edits = dict(topic="volume", mode="deep")
    result = build_lead(s, dec, edits)
    check_draft(s, dec, edits, result)
    for field in ("refs", "counter", "text"):
        bad = deepcopy(result)
        if field == "refs":
            bad["sections"][0]["refs"] = bad["sections"][2]["refs"]
        if field == "counter":
            bad["sections"].pop(2)
        if field == "text":
            bad["text"] = bad["text"].replace(s["digest"], "old")
        with pytest.raises(ValueError):
            check_draft(s, dec, edits, bad)


def test_equal_group_same_values_swapped(tmp_path):
    from lead_replay import audit_turnover
    from quantpact import market
    from quantpact.turnover import turnover_pair, transition_totals
    from copy import deepcopy

    data = batch(tmp_path)
    a, b = sorted(data["days"])[-2:]
    left = data["days"][a] = {f"60000{i}.SH": [11, 10, 1000000] for i in range(3)}
    right = data["days"][b] = {c: [11, 10, 100000 * v] for c, v in zip(left, [22, 16, 3])}
    s = market.analyze(data)
    wrong = deepcopy(data)
    one, two, _ = left
    r = wrong["days"][b]
    r[one], r[two] = r[two], r[one]
    with pytest.raises(ValueError):
        audit_turnover(wrong, s)
    with pytest.raises(ValueError):
        transition_totals(turnover_pair(left, r), left, right)
