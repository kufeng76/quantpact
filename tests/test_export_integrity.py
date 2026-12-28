from pathlib import Path
import os
import runpy
from unittest.mock import patch
import pytest
from quantpact import checkpoints
from test_export_concurrency import prepare

URL = "/api/market/export"


@pytest.mark.parametrize(
    "delta",
    [
        dict(checks=[True, True]),
        dict(checks=[True, True, 1]),
        dict(review="stale"),
        dict(notes="改稿"),
        dict(notes="123家"),
    ],
)
def test_review_rejected(tmp_path, delta):
    c, b, _, _ = prepare(tmp_path)
    assert c.post(URL, json=dict(b, **delta)).status_code == 409
    assert not (tmp_path / "editions").exists()


@pytest.mark.parametrize("fault", ["checkpoint", "source", "write", "symlink", "permission"])
def test_no_false_success(tmp_path, fault):
    c, b, _, _ = prepare(tmp_path)
    archive = tmp_path / "editions"
    archive.mkdir(mode=0o700)
    source = archive / (b["digest"] + ".json")
    if fault == "source":
        source.write_bytes(b"wrong")
        source.chmod(0o600)
    if fault == "permission":
        archive.chmod(0o755)
    if fault == "symlink":
        source.symlink_to(tmp_path / "latest.json")
    from quantpact import editions

    publish = editions.publish

    def fail_write(*args):
        with patch.object(os, "fsync", side_effect=OSError):
            return publish(*args)

    with (
        patch.object(checkpoints, "capture", side_effect=OSError)
        if fault == "checkpoint"
        else patch.object(editions, "publish", side_effect=fail_write)
        if fault == "write"
        else patch.object(checkpoints, "capture", wraps=checkpoints.capture)
    ):
        assert c.post(URL, json=b).status_code == 409
    if fault == "write":
        assert source.exists()
    assert not list(archive.glob("*.md")) and not list(archive.glob(".edition-*"))


def test_uncertain_receipt(tmp_path):
    c, b, _, text = prepare(tmp_path)
    with patch("quantpact.research.Response", side_effect=OSError):
        assert c.post(URL, json=b).status_code == 409
    (only,) = (tmp_path / "editions").glob("*.md")
    assert only.read_bytes() == text


def test_partial_file_is_not_an_edition(tmp_path):
    inventory = runpy.run_path(str(Path(__file__).parents[1] / "tools/local_snapshot.py"))[
        "inventory"
    ]
    folder = tmp_path / "market/editions"
    folder.mkdir(parents=True)
    (folder / "good.md").write_text("complete")
    path = folder / ".edition-123-abcdefgh"
    path.write_bytes(b"incomplete")
    path.chmod(0o600)
    inventory(tmp_path)
    path.rename(folder / ".edition-123-other")
    with pytest.raises(ValueError):
        inventory(tmp_path)
    (folder / ".edition-123-other").unlink()
    path.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        inventory(tmp_path)


def _stop_during_edition(pause, root, content):
    from quantpact import editions

    with patch.object(os, "fsync", lambda fd: pause()):
        editions.publish(root, "2026-01-06", "0" * 64, content, "完整文字")


def test_killed_during_edition(tmp_path):
    from r19_support import process, enter

    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    content = b'{"source":"synthetic"}'
    (root / "latest.json").write_bytes(content)
    (root / "latest.json").chmod(0o600)
    with process(_stop_during_edition) as (pipe, child):
        enter(pipe, root, content)
        child.kill()
        child.join()
    folder = root / "editions"
    assert list(folder.glob(".edition-*"))
    assert not list(folder.glob("*.md"))
    # A legitimate batch is required for an inventory.
    (root / "latest.json").unlink()
    inventory = runpy.run_path(str(Path(__file__).parents[1] / "tools/local_snapshot.py"))[
        "inventory"
    ]
    assert list(inventory(tmp_path)) == ["market/editions/" + ("0" * 64) + ".json"]


def test_export_analysis_reuses_validated_closes(tmp_path, monkeypatch):
    from decimal import Decimal
    from quantpact import market
    from test_research import batch

    data = batch(tmp_path)
    dates = sorted(data["days"])
    code = next(iter(data["days"][dates[-1]]))
    source = data["days"][dates[-20]][code]
    source[0] = "11.023456"
    calls = []

    def decimal(value):
        if value is source[0]:
            calls.append(value)
        return Decimal(value)

    monkeypatch.setattr(market, "Decimal", decimal)
    market.analyze(data)
    assert len(calls) == 1


def test_ma20_matches_direct_sum_with_missing_member(tmp_path):
    from decimal import Decimal
    from quantpact import market
    from test_research import batch

    data = batch(tmp_path)
    days = data["days"]
    dates = sorted(days)
    del days[dates[2]]["000001.SZ"]
    for day in dates[-6:]:
        window = [d for d in dates if d <= day][-20:]
        eligible = [
            code for code in days[day] if len(window) == 20 and all(code in days[d] for d in window)
        ]
        above = sum(
            Decimal(days[day][c][0]) * 20 > sum(Decimal(days[d][c][0]) for d in window)
            for c in eligible
        )
        s = market.analyze(data, day)
        assert (s["eligible"], s["ma"]) == (len(eligible), above if eligible else None)
