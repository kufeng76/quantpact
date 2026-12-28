"""Pilot tests run offline with a separate, unmistakably synthetic stock universe."""
from dataclasses import replace
import pytest
from quantpact.providers.pro import ProviderError
from quantpact.local_io import BASKET, read_token
from quantpact.reference import check, collect


def test_basket_and_local_credentials(tmp_path, monkeypatch):
    assert len(set(BASKET)) == 20
    assert sum(s.endswith(".SH") for s in BASKET) == 10
    assert sum(s.endswith(".SZ") for s in BASKET) == 10
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    path = tmp_path / "no-token"
    with pytest.raises(ProviderError, match="凭据"):
        read_token(path)
    path.write_text("temporary-test-value\n")
    path.chmod(0o644)
    with pytest.raises(ProviderError, match="600"):
        read_token(path)
    path.chmod(0o600)
    assert read_token(path) == "temporary-test-value"


def test_missing_sessions_and_warmup(tmp_path):
    data = collect(tmp_path, rehearse=True)
    dates = sorted(d for d in data.calendar if data.calendar[d] == "OPEN")
    with pytest.raises(ProviderError):
        check(replace(data, calendar={d: data.calendar[d] for d in dates[-20:]}), True)
    sessions = data.sessions.copy()
    del sessions[next(iter(sessions))]
    with pytest.raises(ProviderError):
        check(replace(data, sessions=sessions), True)


def test_private_token_setup(tmp_path, monkeypatch, capsys):
    from io import StringIO
    from quantpact import local_io

    location = tmp_path / "private" / "token"
    stdin = StringIO()
    monkeypatch.setattr(local_io.sys, "stdin", stdin)
    with pytest.raises(ProviderError, match="终端"):
        local_io.configure_token(location)
    monkeypatch.setattr(stdin, "isatty", lambda: True)
    monkeypatch.setattr(local_io, "getpass", lambda _: "local-only-placeholder")
    local_io.configure_token(location)
    assert read_token(location) == "local-only-placeholder"
    assert (location.stat().st_mode & 0o777) == 0o600
    with pytest.raises(ProviderError, match="未覆盖"):
        local_io.configure_token(location)
    assert capsys.readouterr() == ("", "")


def test_interrupted_replace_preserves_previous_file(tmp_path):
    from quantpact.local_io import atomic_output

    target = tmp_path / "current"
    target.write_bytes(b"previous")
    with pytest.raises(OSError):
        with atomic_output(target) as stream:
            stream.write(b"partial")
            raise OSError("full")
    assert target.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [target]


def test_immutable_write_cannot_replace_a_version(tmp_path):
    from quantpact.local_io import create_immutable

    target = tmp_path / "version"
    create_immutable(target, b"original", prefix=".test-")
    with pytest.raises(FileExistsError):
        create_immutable(target, b"changed", prefix=".test-")
    assert target.read_bytes() == b"original"
    assert not target.stat().st_mode & 0o077
    assert list(tmp_path.iterdir()) == [target]
