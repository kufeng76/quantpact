"""Invalid workspace files must fail through the same interfaces as a bad digest."""

import pytest

from quantpact import market_refresh, market_revisions, market_store, watch_refresh, watchlist
from quantpact.local_io import refresh_lock
from quantpact.providers.pro import ProviderError


@pytest.mark.parametrize("payload", ["null", "0", '"text"', "true", "[]", "{}"])
def test_invalid_market_snapshot(tmp_path, payload):
    path = tmp_path / "latest.json"
    path.write_text(payload)
    path.chmod(0o600)
    with pytest.raises(ProviderError, match="完整性"):
        market_store.load_verified(tmp_path)
    digest = "0" * 64
    path.rename(tmp_path / f"{digest}.json")
    with pytest.raises(ValueError, match="修订摘要"):
        market_revisions.read_evidence(tmp_path, digest)


@pytest.mark.parametrize("collector", [market_refresh, watch_refresh])
def test_collector_rejects_redirected_lock_directory(tmp_path, collector):
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    (tmp_path / "collector").symlink_to(other)
    with pytest.raises(ProviderError), collector.collection_lock(tmp_path):
        pytest.fail("acquired another workspace's lock")
    assert not list(other.iterdir())


def test_lock_rejects_redirected_file(tmp_path):
    other = tmp_path / "other"
    (tmp_path / ".refresh.lock").symlink_to(other)
    with pytest.raises(ProviderError), refresh_lock(tmp_path):
        pytest.fail("acquired another workspace's lock")
    assert not other.exists()


def test_broken_watch_link_is_not_an_empty_list(tmp_path):
    path = tmp_path / "watch.json"
    path.symlink_to(tmp_path / "missing")
    with pytest.raises(ProviderError):
        watchlist.save(tmp_path, ["600519"], "empty")
    assert path.is_symlink()
