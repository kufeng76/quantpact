from datetime import date, datetime, timedelta
import pytest
from quantpact import watchlist as wl, quote_data
from quantpact.common import ZONE

NOW = datetime(2026, 1, 6, 16, 30, tzinfo=ZONE)
GAP = "2025-12-29"
CODES = ["000001.SZ", "600000.SH"]


class Feed:
    live = True

    def __init__(self, omit=(), price=11):
        self.omit = omit
        self.price = price

    def rows(self, api, params):
        code = params["ts_code"]
        end = date.fromisoformat(params["end_date"])
        return [
            dict(ts_code=code, trade_date=d.strftime("%Y%m%d"), close=self.price, pre_close=10)
            for i in range(45)
            if (d := end - timedelta(days=i)).weekday() < 5
            and d.isoformat() not in self.omit
            and (code, d.isoformat()) not in self.omit
        ]


@pytest.fixture
def watch_case(tmp_path):
    wl.save(tmp_path, CODES, "empty")

    def refresh(omit=(), offset=0, price=11):
        wl.update(tmp_path, client=Feed(omit, price), now=NOW + timedelta(days=offset))
        return wl.read(tmp_path)

    return refresh


@pytest.mark.parametrize(
    "omit,offset",
    [
        ({GAP}, 0),
        ({GAP, "2025-12-26"}, 0),
        ({GAP}, 1),
        ({"2026-01-06"}, 1),
        ({GAP, "2026-01-08"}, 2),
        ({(CODES[0], GAP)}, 0),
        ({"2026-01-06"}, 0),
    ],
)
def test_whole_day_missing_keeps_record(watch_case, omit, offset):
    before = watch_case()
    assert len(before["record"]["days"]) == 32
    after = watch_case(omit, offset)
    assert after["status"] == "failed"
    assert after["record"] == before["record"]
    assert after["last_success_at"] == before["last_success_at"]
    assert watch_case(offset=offset)["status"] == "ok"


def test_overlap():
    a = dict(start="01", end="04", days={"01", "02", "03", "04"})
    b = dict(start="02", end="05", days={"03", "05"})
    assert quote_data.missing_observations(a, b) == ("02", "04")
    assert quote_data.missing_observations(None, b) == ()
    assert quote_data.missing_observations(a, dict(b, start="05")) == ()


def test_roll_and_correct(watch_case):
    old = watch_case()["record"]
    updated = watch_case(offset=8, price=12)
    assert updated["status"] == "ok"
    assert min(old["days"]) < min(updated["record"]["days"])
    assert updated["record"]["days"][GAP] != old["days"][GAP]


def test_gap_even_when_current(watch_case, tmp_path):
    from quantpact import update_result as ur, update_health as health

    watch_case()
    output = ur.run_updates(now=NOW, manual_watch=True, watch_root=tmp_path, client=Feed({GAP}))
    assert output["watchlist"].reason == "history_gap" and ur.exit_code(output) == 1
    view = health.inspect_health(None, tmp_path, now=NOW)["watchlist"]
    assert view["reason"] == "history_gap" and view["outcome"] == "failed"
    assert view["actual_day"] == "2026-01-06"
    assert wl.read(tmp_path)["missing_days"] == [GAP]


def test_gap_survives_restart_and_skip(watch_case, tmp_path):
    from quantpact import update_health as health

    watch_case()
    watch_case({GAP})
    health.reconcile(None, tmp_path)
    assert wl.update(tmp_path, scheduled=True, client=Feed(), now=NOW)["missing_days"] == [GAP]
    assert watch_case({(CODES[0], GAP)})["missing_days"] == [GAP]
    row = wl.read(tmp_path)
    wl._write(tmp_path, dict(row, missing_days=["2026-01-09"]))
    with pytest.raises(ValueError):
        wl.read(tmp_path)


def test_recovery_clears_gap(watch_case, tmp_path):
    watch_case()
    assert GAP in watch_case({GAP})["message"]
    assert not watch_case().get("missing_days")
    watch_case({GAP})
    assert not wl.save(tmp_path, [], wl.read(tmp_path)["revision"]).get("missing_days")


def test_gap_not_copied_from_an_unrelated_pool(watch_case, tmp_path):
    watch_case()
    old = watch_case({GAP})
    new = ["600519.SH"]
    sample = quote_data.fetch(Feed({GAP}), new, NOW.date(), NOW)
    wl.save(tmp_path, new, old["revision"], sample=sample)
    restored = wl.read(tmp_path)
    assert restored["record"] == sample and not restored.get("missing_days")


def test_repaired_gap_while_waiting_for_new_day(watch_case):
    old = watch_case()
    watch_case({GAP})
    waiting = watch_case({"2026-01-07"}, offset=1)
    assert waiting["status"] == "waiting" and waiting["record"] == old["record"]
    assert not waiting.get("missing_days")
