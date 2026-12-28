import os
from pathlib import Path
import subprocess
import sys

TOOL = Path(__file__).resolve().parents[1] / "tools/local_snapshot.py"


def test_private_snapshot(tmp_path):
    def invoke(*args, ok=True):
        result = subprocess.run(
            [sys.executable, str(TOOL), *args], env={**os.environ, "HOME": str(tmp_path)},
            capture_output=True, text=True,
        )
        assert (result.returncode == 0) == ok, result.stderr
        return Path(result.stdout.rsplit(" ", 1)[0])

    data = tmp_path / ".local/share/quantpact"
    doc = data / "market/drafts/a.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("original")
    (data / "market/.refresh.lock").touch()
    backup = invoke("backup")
    stamp = backup.name
    assert invoke("verify", stamp) == backup
    doc.write_text("later")
    restored = invoke("restore", stamp) / "data/market"
    assert (restored / "drafts/a.md").read_text() == "original"
    assert (restored / "drafts/a.md").stat().st_mode & 0o777 == 0o600
    assert not (restored / ".refresh.lock").exists()
    assert doc.read_text() == "later"
    (backup / "data/market/drafts/a.md").write_text("damaged")
    invoke("restore", stamp, ok=False)
    invoke("verify", "../", ok=False)
    (data / "market/link.json").symlink_to(doc)
    invoke("backup", ok=False)


def test_frozen_result_round_trip(tmp_path):
    from quantpact import market, followup
    from test_research import batch

    def call(*args, ok=True):
        proc=subprocess.run([sys.executable,str(TOOL),*args],env=dict(os.environ,HOME=str(tmp_path)),
                            capture_output=True,text=True)
        assert (proc.returncode==0)==ok,proc.stderr
        return Path(proc.stdout.rsplit(" ",1)[0])

    root=tmp_path/'.local/share/quantpact/market'
    root.mkdir(parents=True,mode=0o700)
    data=batch(root)
    q=followup.pin_question(root,data,sorted(data['days'])[-2],'continuation')
    data.pop('digest')
    market.publish(root,data)
    path=root/'followups'/(q+'.result')
    assert path.exists()
    (root/'collector').mkdir(mode=0o700)
    (root/'collector/.refresh.lock').touch()
    backup=call('backup')
    call('verify',backup.name)
    restored=call('restore',backup.name)/'data/market'
    assert (restored/'followups'/path.name).read_bytes()==path.read_bytes()
    assert not (restored/'collector/.refresh.lock').exists()
    for bad in [root/path.name,path.with_name('bad.result'),root/'followups'/('0'*64+'.result')]:
        bad.write_bytes(path.read_bytes())
        call('backup',ok=False)
        bad.unlink()
    path.write_text('{}')
    call('backup',ok=False)


def test_watch_interrupted_temporary_file(tmp_path):
    import runpy
    import subprocess
    import sys
    import pytest
    from pathlib import Path
    from quantpact.local_io import refresh_lock
    inventory=runpy.run_path(str(Path(__file__).parents[1]/"tools/local_snapshot.py"))["inventory"]
    folder=tmp_path/"watchlist"
    folder.mkdir(mode=0o700)
    (folder/"watch.json").write_bytes(b"{}")
    proc=subprocess.Popen([sys.executable,"-c","import time;time.sleep(20)"])
    path=folder/f".qp-write-{proc.pid}-abcdefgh"
    path.write_bytes(b"{")
    path.chmod(0o600)
    try:
        with pytest.raises(ValueError):
            inventory(tmp_path)
    finally:
        proc.kill()
        proc.wait()
    with refresh_lock(folder), pytest.raises(ValueError):
        inventory(tmp_path)
    assert list(inventory(tmp_path))==["watchlist/watch.json"]
    path.chmod(0o644)
    with pytest.raises(ValueError):
        inventory(tmp_path)
    path.rename(folder/".qp-write-unrecognized")
    with pytest.raises(ValueError):
        inventory(tmp_path)


def test_separate_installations_only_excluded_from_live_root(tmp_path, monkeypatch):
    import runpy

    import pytest

    monkeypatch.setenv("HOME", str(tmp_path))
    module = runpy.run_path(str(TOOL))
    live, inventory = module["DATA"], module["inventory"]
    (live / "market").mkdir(parents=True)
    (live / "market/day.json").write_text("{}")
    for name in ("daily", "releases", "plugins", "acceptance", "trials"):
        (live / name).mkdir()
        (live / name / "external.db").touch()
    target = tmp_path / "copy"
    assert list(inventory(live, target)) == ["market/day.json"]
    assert list(inventory(target)) == ["market/day.json"]
    assert not (target / "daily").exists()
    (target / "daily").mkdir()
    with pytest.raises(ValueError):
        inventory(target)
    (live / "unknown").mkdir()
    with pytest.raises(ValueError):
        inventory(live)
    (live / "unknown").rmdir()
    (live / "daily").rename(tmp_path / "external")
    (live / "daily").symlink_to(tmp_path / "external")
    with pytest.raises(ValueError):
        inventory(live)
