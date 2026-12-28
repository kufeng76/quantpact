from copy import deepcopy
from unittest.mock import patch

import pytest
from test_research import batch
from test_research_drafts import setup

from quantpact import drafts, followup, market, quotes, research


def test_save_without_analysis(tmp_path):
    client, request, _ = setup(tmp_path)
    with (
        patch.object(market, "analyze", wraps=market.analyze) as analyze,
        patch.object(followup, "tracked", wraps=followup.tracked) as tracked,
        patch.object(research, "rank_updates", wraps=research.rank_updates) as rank,
    ):
        result = client.post("/api/market/save", json=dict(request, issue15=True))
    assert (result.status_code, result.json()["version"]) == (200, 1)
    assert (analyze.call_count, tracked.call_count, rank.call_count) == (0, 0, 0)


def test_eligibility_parity(tmp_path):
    original = batch(tmp_path)
    days = sorted(original["days"])
    for n in (1, 2, 6, 7, 20, 24):
        for case in range(5):
            data = dict(original, days={k: deepcopy(original["days"][k]) for k in days[:n]})
            for i, rows in enumerate(data["days"].values()):
                if case == 1:
                    rows.pop("600001.SH")
                    rows.pop("300001.SZ")
                if case == 2:
                    for c in list(rows):
                        if (i % 2 == 1) != (c == "600001.SH"):
                            rows.pop(c)
                if case == 3 and i == 1:
                    rows.pop("000001.SZ")
                if case == 4:
                    for r in rows.values():
                        r[2] = "0"
            for day in data["days"]:
                full = market.analyze(data, day)
                eligible = {
                    x["key"] for x in research.rank_updates(full, full["depth"]["prior"], [])
                }
                assert drafts.eligible_topics(data, day, issue15=False) == eligible
                if full["history_groups"]["ready"]:
                    eligible.add("history")
                assert drafts.eligible_topics(data, day, issue15=True) == eligible


def test_save_rejects_invalid_and_rechecks(tmp_path):
    client, req, data = setup(tmp_path)
    req["issue15"] = True

    def post(action, **changes):
        return client.post("/api/market/" + action, json=dict(req, **changes))

    for change in ({"lead": True}, {"digest": "wrong"}, {"topic": []}, {"title": "x" * 81}):
        assert post("save", **change).status_code in (409, 422)
        assert not (tmp_path / "drafts").exists()
    assert post("save").status_code == 200
    with patch.object(market, "analyze", wraps=market.analyze) as analyze:
        review = post("preview", version=1).json()["review"]
        assert post("export", version=1, review=review, checks=[True] * 3).status_code == 200
        assert analyze.call_count == 2
    file = tmp_path / "latest.json"
    file.write_bytes(file.read_bytes() + b"!")
    assert post("save", version=1).status_code == 409
    assert drafts.restore(tmp_path, req)["current"]["version"] == 1


@pytest.mark.parametrize("row", [["0", "10", "100"], ["1", "2"], ["1", "10", "1e14"]])
def test_reject_damaged_batch_even_with_digest(tmp_path, row):
    import json

    client, req, data = setup(tmp_path)
    data.pop("digest")
    data["days"][req["day"]]["000001.SZ"] = row
    req["digest"] = data["digest"] = quotes.checksum(data)
    (tmp_path / "latest.json").write_text(json.dumps(data))
    r = client.post("/api/market/save", json=dict(req, issue15=True))
    assert r.status_code == 409 and not (tmp_path / "drafts").exists()


@pytest.mark.parametrize(
    "fault",
    ["indices", "reference", "limits", "industries", "empty", "bad_number", "float", "bool"],
)
def test_reject_unusable_snapshot(tmp_path, fault):
    import json

    client, req, data = setup(tmp_path)
    data.pop("digest")
    if fault in data:
        data.pop(fault)
    else:
        data["days"][req["day"]]["000001.SZ"][0] = {
            "bad_number": "1e51",
            "float": 1.5,
            "bool": True,
        }[fault]
    req["digest"] = data["digest"] = quotes.checksum(data)
    (tmp_path / "latest.json").write_text(json.dumps(data))
    result = client.post("/api/market/save", json=dict(req, issue15=True))
    assert result.status_code == 409 and not (tmp_path / "drafts").exists()
