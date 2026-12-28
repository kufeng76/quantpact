from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import pytest
from test_research_drafts import setup
from quantpact import update_health

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import recovery_drill as drill
import local_snapshot as snap


def test_missing_mount_never_falls_back(tmp_path):
    path = tmp_path / "missing"
    for target in [path, tmp_path]:
        with pytest.raises(ValueError):
            drill.identify(target)
    assert not path.exists()
    path.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        drill.identify(path)


@pytest.mark.parametrize(
    "change",
    [
        {"Encrypted": False},
        {"Encrypted": None},
        {"Internal": True},
        {"VolumeUUID": ""},
        {"APFSPhysicalStores": []},
    ],
)
def test_reject_unverified_disk(tmp_path, change, monkeypatch):
    info = dict(
        Encrypted=True,
        VolumeUUID="v",
        Internal=False,
        MountPoint=str(tmp_path),
        APFSPhysicalStores=[dict(APFSPhysicalStore="disk9s1")],
    )
    monkeypatch.setattr(drill.os.path, "ismount", lambda p: True)
    monkeypatch.setattr(
        drill,
        "disk",
        lambda p: dict(info, **change, ParentWholeDisk="disk9", VirtualOrPhysical="Physical"),
    )
    with pytest.raises(ValueError):
        drill.identify(tmp_path)


def package(store, stamp, repos):
    root = store / "code-r16"
    root.mkdir()
    lines = ["test | baseline/2026-12-23-r16 | simulation", "snapshot " + stamp]
    for name, repo in repos.items():

        def git(*args, repo=repo):
            return subprocess.check_output(["git", "-C", str(repo), *args]).decode().strip()

        tag = "refs/tags/baseline/2026-12-23-r16"
        git("bundle", "create", str(root / (name + ".bundle")), tag)
        lines.append(
            name
            + " "
            + git("rev-parse", tag + "^{commit}")
            + " "
            + git("rev-parse", tag + "^{tree}")
        )
    (root / "BASELINE.txt").write_text("\n".join(lines))
    sums = "".join(
        sha256(p.read_bytes()).hexdigest() + "  ./" + p.name + "\n" for p in root.iterdir()
    )
    (root / "SHA256SUMS").write_text(sums)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for k, name in [("STORE", "backups"), ("DATA", "live")]:
        monkeypatch.setattr(snap, k, tmp_path / name)
    root = snap.DATA / "market"
    root.mkdir(mode=0o700, parents=True)
    setup(root)
    stamp = snap.run("backup")[0].name
    assert all(not p.stat().st_mode & 0o077 for p in (snap.STORE/stamp).rglob("*"))
    # A single local fixture can stand in for both repositories.
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.check_call(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                *args,
            ],
            stdout=subprocess.DEVNULL,
        )

    git("init", "-q")
    (repo / "uv.lock").write_text("test")
    git("add", "uv.lock")
    git("commit", "-qm", "sample")
    git("tag", "baseline/2026-12-23-r16")
    package(snap.STORE, stamp, dict(quantpact=repo, datumpact=repo))
    volume = tmp_path / "volume"
    volume.mkdir()
    monkeypatch.setattr(drill, "identify", lambda p: "sim")
    return stamp, volume


def test_interrupted_copy_keeps_last_good(fixture, tmp_path, monkeypatch):
    stamp, volume = fixture
    drill.run("copy", stamp, volume)
    now = datetime.now(timezone.utc)
    before = update_health.backup_health(now)
    assert before["status"] == "verified" and before["online"] == "unknown"
    assert update_health.backup_health(now + timedelta(days=2))["stale"]
    with pytest.raises(ValueError):
        drill.run("copy", stamp, volume)
    other = tmp_path / "new"
    other.mkdir()
    ids = iter(["a", "b", "c"])
    monkeypatch.setattr(drill, "identify", lambda p: next(ids))
    with pytest.raises(ValueError):
        drill.run("copy", stamp, other)
    assert not list(other.iterdir())
    after = update_health.backup_health(now)
    assert after["verified_at"] == before["verified_at"] and after["status"] == "failed"
    assert str(tmp_path) not in json.dumps(after)


def test_restore_never_touches_live(fixture, tmp_path):
    stamp, volume = fixture
    original = snap.inventory(snap.DATA)
    drill.run("copy", stamp, volume)
    dest = tmp_path / "restored"
    drill.run("restore-check", stamp, volume, dest)
    assert snap.inventory(dest / "data") == snap.inventory(snap.DATA) == original
    for bad in (dest, snap.DATA, snap.DATA / "sub"):
        with pytest.raises(ValueError):
            drill.run("restore-check", stamp, volume, bad)
    for file in ("sha256.json", "quantpact.bundle", "BASELINE.txt", "recovery.json"):
        path = next(volume.rglob(file))
        data = path.read_bytes()
        path.write_bytes(b"{}")
        with pytest.raises(ValueError):
            drill.run("restore-check", stamp, volume, tmp_path / "bad")
        assert not (tmp_path / "bad").exists()
        path.write_bytes(data)


def test_no_room(fixture, monkeypatch):
    stamp, volume = fixture
    from types import SimpleNamespace

    monkeypatch.setattr(drill.shutil, "disk_usage", lambda p: SimpleNamespace(free=0))
    with pytest.raises(ValueError, match="no_space"):
        drill.run("copy", stamp, volume)
    assert not list(volume.iterdir())


def test_shared_store(monkeypatch, tmp_path):
    monkeypatch.setattr(drill.os.path, "ismount", lambda p: True)
    monkeypatch.setattr(
        drill,
        "disk",
        lambda p: dict(
            Encrypted=True,
            VolumeUUID="v",
            Internal=False,
            MountPoint=str(tmp_path),
            APFSPhysicalStores=[dict(APFSPhysicalStore="disk9s1")],
            ParentWholeDisk="disk9",
            VirtualOrPhysical="Physical",
        ),
    )
    with pytest.raises(ValueError, match="same_disk"):
        drill.identify(tmp_path)


def test_local_snapshot_age_and_no_path(fixture, tmp_path):
    now = datetime.now(timezone.utc)
    row = update_health.inspect_health(None, None, now=now)["local_backup"]
    assert row["status"] == "verified" and not row["stale"]
    assert str(tmp_path) not in json.dumps(row)
    assert update_health.inspect_health(None, None, now=now + timedelta(days=2))["local_backup"][
        "stale"
    ]


def test_missing_market_cannot_be_certified(fixture):
    stamp, volume = fixture
    folder = snap.STORE / stamp
    (folder / "data/market/latest.json").unlink()
    (folder / "data/market/other.json").write_text("{}")
    (folder / "sha256.json").write_text(json.dumps(snap.inventory(folder / "data")))
    with pytest.raises(ValueError):
        drill.run("copy", stamp, volume)
    assert not list(volume.iterdir())
    assert update_health.backup_health(datetime.now(timezone.utc))["status"] == "failed"


def test_copy_fails_midstream(fixture, monkeypatch, tmp_path):
    stamp, volume = fixture
    drill.run("copy", stamp, volume)
    now = datetime.now(timezone.utc)
    prior = update_health.backup_health(now)
    protected = drill.manifest(volume)
    second = tmp_path / "another"
    second.mkdir()

    def interrupted(src, dst, **kwargs):
        dst.mkdir()
        (dst / "partial").write_text("incomplete")
        raise OSError("device gone")

    monkeypatch.setattr(drill.shutil, "copytree", interrupted)
    with pytest.raises(OSError):
        drill.run("copy", stamp, second)
    assert not list(second.iterdir()) and drill.manifest(volume) == protected
    assert update_health.backup_health(now)["verified_at"] == prior["verified_at"]


def test_single_repository_backup_restores_and_refuses_replacement(fixture, tmp_path):
    from code_snapshot import backup
    stamp, volume = fixture
    repo = tmp_path / "repo"
    tag = "baseline/2026-12-24-r25"
    subprocess.run(["git", "-C", repo, "tag", tag], check=True)
    # Make a new, separately identified data snapshot for the single-repo code.
    stamp = snap.run("backup")[0].name
    code = backup(repo, tag, stamp)
    assert code == snap.STORE / "code-r25"
    assert set(p.name for p in code.glob("*.bundle")) == {"quantpact.bundle"}
    protected = drill.manifest(code)
    with pytest.raises(FileExistsError):
        backup(repo, tag, stamp)
    assert drill.manifest(code) == protected
    drill.run("copy", stamp, volume)
    dest = tmp_path / "single"
    drill.run("restore-check", stamp, volume, dest)
    assert (dest / "quantpact/uv.lock").read_bytes() == (repo / "uv.lock").read_bytes()
    assert not (dest / "datumpact").exists()
    assert snap.inventory(dest / "data") == snap.inventory(snap.DATA)


def test_legacy_cannot_silently_drop_second_bundle(fixture):
    stamp, volume = fixture
    code = snap.STORE / "code-r16"
    (code / "datumpact.bundle").unlink()
    sums = code / "SHA256SUMS"
    sums.write_text("".join(row for row in sums.read_text().splitlines(True) if "datumpact" not in row))
    with pytest.raises(ValueError):
        drill.run("copy", stamp, volume)
