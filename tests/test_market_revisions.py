from copy import deepcopy
from unittest.mock import patch
import json
import pytest
from quantpact import market, market_refresh, followup
from test_research import batch
from test_research_drafts import setup
from test_market_refresh import NOW


def changed(before, offset=-3):
    data = deepcopy(before)
    data.pop("digest")
    day = sorted(data["days"])[offset]
    data["days"][day]["000001.SZ"][0] = "9"
    return data


def test_revision_lineage_and_recovery(tmp_path):
    client, req, a = setup(tmp_path)
    original = (tmp_path / "latest.json").read_bytes()
    req.update(issue15=True)
    preview = client.post("/api/market/preview", json=req).json()
    b = market.publish(tmp_path, changed(a))
    files = tmp_path / "revisions"
    assert (files / (a["digest"] + ".json")).read_bytes() == original
    assert (files / (b["digest"] + ".json")).read_bytes() == (tmp_path / "latest.json").read_bytes()
    assert market.analyze(json.loads(original))["up"] == 1
    assert (
        client.post(
            "/api/market/export", json=dict(req, checks=[True] * 3, review=preview["review"])
        ).status_code
        == 409
    )
    c = deepcopy(b)
    c.pop("digest")
    c["fetched"] = "2026-01-07T18:00:00+08:00"
    current = market.publish(tmp_path, c)
    assert current["last_revision"] == b["digest"] and len(list(files.iterdir())) == 2
    page = client.get("/").text
    assert (
        "收盘价" in page
        and "可能受影响" in page
        and a["digest"][:12] in page
        and "依据占用" in page
    )
    (files / (a["digest"] + ".json")).write_text("{}")
    assert "依据不可用" in client.get("/").text


def test_diff_classification(tmp_path):
    from quantpact.market_revisions import diff_days

    before = batch(tmp_path)
    dates = sorted(before["days"])
    after = changed(before)
    last = after["days"][dates[-1]]
    last["600099.SH"] = last.pop("600001.SH")
    last["000001.SZ"][2] = "200000"
    after["days"][dates[2]]["000001.SZ"][2] = "100000.00"
    del before["days"][dates[1]]
    del after["days"][dates[0]]
    delta = diff_days(before, after)
    assert delta["backfilled"] == [dates[1]] and delta["removed"] == [dates[0]]
    assert set(delta["changed"]) == {dates[-3], dates[-1]}
    item = delta["changed"][dates[-1]]
    assert (item["added"], item["removed"], item["amount"]) == (1, 1, 1)


def test_fail_closed_before_replace(tmp_path):
    a = batch(tmp_path)
    with (
        patch("quantpact.market_revisions.retain_pair", side_effect=OSError),
        pytest.raises(OSError),
    ):
        market.publish(tmp_path, changed(a))
    assert market.load(tmp_path) == a
    with patch("quantpact.market_refresh.commit", side_effect=OSError), pytest.raises(OSError):
        market.publish(tmp_path, changed(a))
    assert market.load(tmp_path) == a
    assert not list(tmp_path.glob(".candidate-*"))


def test_status_after_replace_failure(tmp_path):
    a = batch(tmp_path)
    original = market_refresh._write_json

    def broken(path, state):
        if state.get("phase") == "published":
            raise OSError
        original(path, state)

    with patch.object(market_refresh, "_write_json", broken), pytest.raises(OSError):
        market_refresh.run(tmp_path, NOW, NOW.date(), "s", False, lambda *args: changed(a))
    assert market.load(tmp_path)["digest"] != a["digest"]
    assert market.status(tmp_path)["phase"] == "published"


def test_warning_binds_to_export(tmp_path):
    client, req, a = setup(tmp_path)
    a.pop("digest")
    day = sorted(a["days"])[-3]
    a["day_audit"][day]["outcome"] = "incomplete"
    d = market.publish(tmp_path, a)
    req.update(issue15=True, digest=d["digest"])
    result = client.post("/api/market/preview", json=req).json()
    assert "回查未完成" in result["text"] and day in result["text"]
    assert "回查未完成" in client.get("/").text
    download = client.post(
        "/api/market/export", json=dict(req, review=result["review"], checks=[True] * 3)
    )
    assert download.text == result["text"]


def test_unrelated_revision(tmp_path):
    a = batch(tmp_path)
    q = followup.pin_question(tmp_path, a, sorted(a["days"])[-2], "continuation")
    b = market.publish(tmp_path, changed(a, 0))
    assert followup.resolve_question(tmp_path, q, b, max(b["days"]))["status"] == "resolved"


def test_replaced_candidate_never_committed(tmp_path):
    a = batch(tmp_path)
    with market_refresh.staged(tmp_path, changed(a), a) as (candidate, _):
        next(tmp_path.glob(".candidate-*")).write_text("{}")
        with pytest.raises(market.ProviderError):
            market_refresh.commit(tmp_path, candidate, a)
    assert market.load(tmp_path) == a


def test_abandoned_staging_and_missing_base(tmp_path):
    import runpy
    from pathlib import Path

    inventory = runpy.run_path(str(Path(__file__).parents[1] / "tools/local_snapshot.py"))[
        "inventory"
    ]
    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    a = batch(root)
    b = market.publish(root, changed(a))
    files = inventory(tmp_path)
    remnant = root / ".candidate-99999999-01234567"
    remnant.write_bytes(b"partial")
    assert inventory(tmp_path) == files
    with patch.object(market_refresh, "read_status", return_value=dict(automatic=False)):
        market_refresh.run(root, NOW, NOW.date(), "s", True, None)
    assert not remnant.exists()
    (root / "revisions" / (a["digest"] + ".json")).unlink()
    with pytest.raises(ValueError):
        inventory(tmp_path)
    assert market.load(root) == b


def test_missing_frozen_cannot_be_rejudged(tmp_path):
    import runpy
    from pathlib import Path
    from quantpact import followup

    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    a = batch(root)
    anchor, target = sorted(a["days"])[-2:]
    qid = followup.pin_question(root, a, anchor, "continuation")
    b = market.publish(root, changed(a, -1))
    result = root / "followups" / (qid + ".result")
    result.unlink()
    assert followup.resolve_question(root, qid, b, target)["status"] == "review"
    with pytest.raises(ValueError, match="冻结结果"):
        followup.preserve_results(root, b)
    assert not result.exists()
    inventory = runpy.run_path(str(Path(__file__).parents[1] / "tools/local_snapshot.py"))[
        "inventory"
    ]
    with pytest.raises(ValueError):
        inventory(tmp_path)
    with pytest.raises(ValueError):
        market.publish(root, b)
    assert market.load(root) == b


@pytest.mark.parametrize("fault", ["before_check", "missing_pair"])
def test_staged_evidence_identity(tmp_path, fault):
    from quantpact import market_revisions

    a = batch(tmp_path)
    retain = market_revisions.retain_pair

    def inject(*args):
        stamps = retain(*args)
        if fault == "before_check":
            next(tmp_path.glob(".candidate-*")).write_text("{}")
        return stamps

    with patch.object(market_revisions, "retain_pair", inject), pytest.raises(market.ProviderError):
        with market_refresh.staged(tmp_path, changed(a), a) as (candidate, _):
            if fault == "missing_pair":
                (tmp_path / "revisions" / (a["digest"] + ".json")).unlink()
            market_refresh.commit(tmp_path, candidate, a)
    assert market.load(tmp_path) == a


def test_invalid_frozen_object(tmp_path):
    from quantpact import followup

    a = batch(tmp_path)
    anchor, target = sorted(a["days"])[-2:]
    qid = followup.pin_question(tmp_path, a, anchor, "continuation")
    followup.preserve_results(tmp_path, a)
    (tmp_path / "followups" / (qid + ".result")).write_text("null")
    assert followup.resolve_question(tmp_path, qid, a, target)["status"] == "review"
