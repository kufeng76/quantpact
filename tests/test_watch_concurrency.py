from contextlib import nullcontext
from datetime import timedelta
import re
import time
from unittest.mock import patch
import httpx
import pytest
from fastapi.testclient import TestClient
from quantpact import quotes, update_health as health, watchlist as wl
from quantpact.update_state import progress
from r19_support import process, enter, release, emit
from test_watch_history import NOW, Feed, CODES


def collect(pause, root, spot, scheduled=True, fail=False):
    class Provider(Feed):
        paused = False

        def rows(self, api, params):
            if not self.paused:
                self.paused = True
                if spot == "daily":
                    pause()
                if spot == "retry":

                    def timed_out(request):
                        raise httpx.ReadTimeout("synthetic")

                    with wl.ProClient(
                        "synthetic",
                        transport=httpx.MockTransport(timed_out),
                        sleep=lambda _: pause(),
                        retries=1,
                        interval=0,
                    ) as mock:
                        try:
                            mock.rows("daily", params)
                        except wl.ProviderError:
                            pass
                if fail:
                    raise wl.ProviderError("synthetic")
            return super().rows(api, params)

    write = wl._write

    def persist(path, row):
        running = row["status"] == "running"
        if spot == "before" and not running:
            pause()
        saved = write(path, row)
        if spot == ("registered" if running else "after"):
            pause()
        return saved

    trail = {}
    token = progress.set(trail)
    try:
        provider = Provider()
        factory = wl.ProClient

        def create(*args, **kwargs):
            return factory(*args, **kwargs) if "transport" in kwargs else nullcontext(provider)

        with (
            patch.object(wl, "read_token", return_value="synthetic"),
            patch.object(wl, "ProClient", create),
            patch.object(wl, "_write", persist),
            patch.object(
                wl.stock_names, "refresh", lambda *_: pause() if spot == "directory" else None
            ),
        ):
            wl.update(root, now=NOW, scheduled=scheduled)
        return trail.get("skip")
    finally:
        progress.reset(token)


def page(root):
    client = TestClient(quotes.create_app(None, watch_root=root), base_url="http://127.0.0.1")
    client.headers["X-QuantPact"] = re.search(
        'name="watch-token" content="([^"]+)"', client.get("/").text
    )[1]
    return client


def test_edit_while_collecting(tmp_path):
    client = page(tmp_path)
    with process(collect) as (pipe, _):
        for i, spot in enumerate(["directory"] * 20 + ["daily"] * 60 + ["retry"] * 20):
            codes = CODES if i % 5 else [f"600{k:03}.SH" for k in range(100)]
            wl.save(tmp_path, codes, wl.read(tmp_path)["revision"], automatic=True)
            # Each case starts with no record and no previous slot.
            row = wl.read(tmp_path)
            wl._write(tmp_path, dict(row, record=None, status="pending", slot=None))
            entered = enter(pipe, tmp_path, spot, i % 2 == 0, i % 4 >= 2)
            health.reconcile(None, tmp_path)
            assert health.inspect_health(None, tmp_path, now=NOW)["watchlist"]["outcome"] == "busy"
            new = codes if i % 3 == 0 else ["600519.SH"]
            body = dict(codes=" ".join(new), automatic=False, revision=row["revision"])
            start = time.monotonic_ns()
            response = client.post("/api/watchlist", json=body)
            end = time.monotonic_ns()
            assert response.status_code == 200
            stored = wl.read(tmp_path)
            assert stored["codes"] == new and not stored["automatic"]
            assert stored["revision"] == response.json()["revision"] != row["revision"]
            assert stored["status"] != "running"
            path = tmp_path / "watch.json"
            raw = path.read_bytes()
            verified = time.monotonic_ns()
            go, reason = release(pipe)
            assert reason == "superseded" and raw == path.read_bytes()
            emit(
                "edit",
                i,
                spot=spot,
                entered=entered,
                start=start,
                end=end,
                verified=verified,
                go=go,
                status=response.status_code,
                stale=reason,
                scheduled=i % 2 == 0,
                failed=i % 4 >= 2,
            )


def test_aba_discards_success_and_error(tmp_path):
    with process(collect) as (pipe, _):
        for fail in [True, False]:
            wl.save(tmp_path, CODES, wl.read(tmp_path)["revision"])
            enter(pipe, tmp_path, "daily", False, fail)
            for codes, auto in [([], False), (CODES, True)]:
                wl.save(tmp_path, codes, wl.read(tmp_path)["revision"], automatic=auto)
            raw = (tmp_path / "watch.json").read_bytes()
            assert release(pipe)[1] == "superseded"
            assert raw == (tmp_path / "watch.json").read_bytes()


def test_two_collectors_one_fetch(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    with process(collect) as (pipe, _), ThreadPoolExecutor(2) as pool:
        for i in range(20):
            root = tmp_path / str(i)
            row = wl.save(root, CODES, "empty")
            enter(pipe, root, "daily", bool(i % 2))
            with patch.object(Feed, "rows", side_effect=AssertionError) as rows:
                wl.update(root, now=NOW, client=Feed(), scheduled=True)
                with pytest.raises(wl.LockBusy):
                    wl.update(root, now=NOW, client=Feed())
                rows.assert_not_called()
            release(pipe)
            assert wl.read(root)["status"] == "ok"
            web = page(root)
            jobs = [
                pool.submit(
                    web.post,
                    "/api/watchlist",
                    json=dict(revision=row["revision"], codes=c, automatic=True),
                )
                for c in CODES
            ]
            assert sorted(j.result().status_code for j in jobs) == [200, 409]
            emit("race", i, ok=True)


@pytest.mark.parametrize("spot", ["registered", "daily", "before", "after"])
def test_dead_owner_keeps_record(tmp_path, spot):
    for i in range(5):
        root = tmp_path / str(i)
        wl.save(root, CODES, "empty")
        old = wl.update(root, now=NOW - timedelta(days=1), client=Feed())
        with process(collect) as (pipe, child):
            enter(pipe, root, spot)
            child.kill()
            child.join()
        for _ in range(2):
            health.reconcile(None, root)
            row = wl.read(root)
            assert row["automatic"] and row["codes"] == CODES
            if spot == "after":
                assert row["status"] == "ok" and max(row["record"]["days"]) == str(NOW.date())
            else:
                assert row["status"] == "interrupted" and row["record"] == old["record"]
        emit(spot, i, ok=True)
