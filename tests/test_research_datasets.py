import json

import pytest

from quantpact import market
from quantpact.research_api import ResearchError
from quantpact import research_datasets as ds


@pytest.fixture
def batch(tmp_path):
    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    days = {
        "2026-01-05": {"600001.SH": ["10", "9", "30"], "000001.SZ": ["8", "9", "50"]},
        "2026-01-06": {"600001.SH": ["8", "10", "101"], "300001.SZ": ["7", "7", "9"]},
        "2026-01-08": {"300001.SZ": ["8", "7", "12"]},
    }
    b = market.publish(root, dict(days=days, source="tushare.daily", fetched="2026-01-08T16:00",
                                  reference=list(days["2026-01-05"]), empty=["2026-01-07"],
                                  indices={}, industries={}, sectors={}, limits=None))
    return root, b


def test_describe_available_columns_and_limits(batch):
    root, _ = batch
    d = ds.describe_dataset(root, "market_daily_summary", "2026-01-06")
    assert d["dates"] == ["2026-01-05", "2026-01-06"]
    assert "亿元" in d["fields"]["turnover"] and "stock_count" in d["fields"]
    e = ds.describe_dataset(root, "equity_daily")
    assert e["missing_dates"] == ["2026-01-07"]
    assert "千元" in e["fields"]["amount"] and "code" not in e["fields"]
    with pytest.raises(ResearchError, match="DAY_UNAVAILABLE"):
        ds.describe_dataset(root, "equity_daily", "2026-01-09")
    with pytest.raises(ResearchError, match="DATASET_DENIED"):
        ds.describe_dataset(root, "../watch")
    assert not (root.parent / "research").exists()


def prepare(batch, dataset="market_daily_summary", **kw):
    root, b = batch
    defaults = dict(as_of="2026-01-06", batch_digest=b["digest"], observations=2,
                    dataset=dataset, run_id="a"*24, allow_equity=True)
    return ds.prepare_dataset(root, **(defaults | kw))


def test_snapshot_precision_cutoff_and_reuse(batch):
    root, _ = batch
    m = prepare(batch)
    assert m["row_count"] == 2 and m["dates"][-1] == "2026-01-06"
    assert m == prepare(batch)
    assert "600001" not in json.dumps(m)
    snap = ds.load_dataset(root, "a"*24, m["dataset_id"])
    assert snap["rows"][0] == dict(date="2026-01-05", stock_count=2, up_count=1,
                                    down_count=1, flat_count=0, turnover="0.0008")
    assert snap["rows"][1]["turnover"] == "0.0011"
    assert snap["rows"][1]["flat_count"] == 1
    assert prepare(batch, observations=1, fields=["date", "up_count"])["row_count"] == 1


def test_members_stable_only_within_run_and_no_original_codes(batch):
    root, _ = batch
    args = dict(dataset="equity_daily", fields=["date", "member", "close"])
    m = prepare(batch, **args)
    data = ds.load_dataset(root, "a"*24, m["dataset_id"])
    assert all(set(r)==set(args["fields"]) for r in data["rows"])
    assert ".SH" not in json.dumps(data) and ".SZ" not in json.dumps(data)
    by_day = [{r["member"] for r in data["rows"] if r["date"]==d} for d in m["dates"]]
    assert len(by_day[0] & by_day[1]) == 1
    other = prepare(batch, **args, run_id="b"*24)
    other_rows = ds.load_dataset(root, "b"*24, other["dataset_id"])["rows"]
    assert not {r["member"] for r in other_rows} & set.union(*by_day)
    with pytest.raises(ResearchError):
        ds.load_dataset(root, "b"*24, m["dataset_id"])
    with pytest.raises(ResearchError, match="DATASET_DENIED"):
        prepare(batch, **args, allow_equity=False)


@pytest.mark.parametrize("options", [dict(fields=["code"]),dict(fields=["date","date"]),
    dict(fields=[]),dict(observations=3),dict(observations=0),dict(observations=True),
    dict(as_of="2026-02-01"),dict(batch_digest="0"*64),dict(run_id="../bad")])
def test_denied_inputs(batch, options):
    with pytest.raises(ResearchError):
        prepare(batch, **options)


def test_snapshot_rechecks_batch_and_rejects_links_and_tampering(batch):
    root, b = batch
    key = prepare(batch)["dataset_id"]
    path = next((root.parent / "research").rglob(key+".json"))
    assert path.stat().st_mode & 0o377 == 0
    for invalid in ("0"*64, "../secret"):
        with pytest.raises(ResearchError):
            ds.load_dataset(root, "a"*24, invalid)
    copy = path.rename(path.with_suffix(".copy"))
    path.symlink_to(copy)
    with pytest.raises(ResearchError):
        ds.load_dataset(root, "a"*24, key)
    with pytest.raises(ResearchError):
        prepare(batch)
    path.unlink()
    copy.rename(path)
    market.publish(root, dict(b, fetched="2026-01-08T17:00"))
    with pytest.raises(ResearchError, match="BATCH_CHANGED"):
        ds.load_dataset(root, "a"*24, key)
    path.chmod(0o600)
    path.write_text("{}")
    with pytest.raises(ResearchError, match="DATASET_DENIED"):
        ds.load_dataset(root, "a"*24, key)


def test_workspace_symlink_denied(batch, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (tmp_path/"research").symlink_to(other)
    with pytest.raises(ResearchError):
        prepare(batch)
    assert not list(other.iterdir())


@pytest.mark.parametrize("change", [
    {"fields": ["date", {}]}, {"fields": [[]]}, {"dataset": []}, {"run_id": None},
])
def test_invalid_request_is_denied_without_creating_files(batch, change):
    with pytest.raises(ResearchError, match="DATASET_DENIED"):
        prepare(batch, **change)
    assert not (batch[0].parent / "research").exists()
