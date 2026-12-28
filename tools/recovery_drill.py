"""Offline external backup. No mounting, password handling, installation or scheduling."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import local_snapshot as snap

LEGACY_REPOS = ("quantpact", "datumpact")
STANDALONE = "QuantPact standalone v1"
REQUIRED = {"quantpact.bundle", "BASELINE.txt"}


def require(condition, code="invalid_package"):
    if not condition:
        raise ValueError(code)


def disk(path):
    if isinstance(path, Path) and not os.path.ismount(path):
        # diskutil accepts a device or mount point, not arbitrary home folders.
        path = (
            subprocess.check_output(["/bin/df", "-P", str(path)], text=True, timeout=15)
            .splitlines()[-1]
            .split()[0]
        )
        require(re.fullmatch("/dev/disk[0-9]+(?:s[0-9]+)*", path), "unknown_disk")
    return plistlib.loads(
        subprocess.check_output(
            ["/usr/sbin/diskutil", "info", "-plist", str(path)],
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    )


def physical(info):
    ids = set()
    stores = info.get("APFSPhysicalStores")
    require(stores, "unknown_disk")
    for store in stores:
        part = disk(store["APFSPhysicalStore"])
        device = part.get("ParentWholeDisk")
        require(device, "unknown_disk")
        if disk(device).get("VirtualOrPhysical") != "Physical":
            devices = plistlib.loads(
                subprocess.check_output(
                    ["/usr/sbin/diskutil", "list", "-plist", "physical"], timeout=15
                )
            )
            require(device in devices["WholeDisks"], "unknown_disk")
        ids.add(device)
    return frozenset(ids)


def identify(volume):
    require(
        volume.is_absolute()
        and volume == volume.resolve()
        and os.path.ismount(volume)
        and volume.is_dir()
        and volume != Path("/"),
        "missing_mount",
    )
    info = disk(volume)
    require(
        info.get("MountPoint") == str(volume)
        and info.get("Internal") is False
        and info.get("VolumeUUID"),
        "unknown_disk",
    )
    require(
        info.get("Encrypted") is True
        or info.get("FileVault") is True
        or info.get("EncryptionThisVolumeProper") is True,
        "encryption_unverified",
    )
    stores = physical(info)
    for source in (snap.DATA, snap.STORE):
        base = source.resolve()
        while not base.exists():
            base = base.parent
        require(stores.isdisjoint(physical(disk(base))), "same_disk")
    return info["VolumeUUID"], stores, volume.stat().st_dev


def digest(path):
    require(path.is_file() and not path.is_symlink())
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def manifest(root):
    require(root.is_dir() and not root.is_symlink())
    result = {}
    for path in root.rglob("*"):
        require(not path.is_symlink())
        if not path.is_dir():
            result[path.relative_to(root).as_posix()] = digest(path)
    return result


def metadata(code, stamp):
    files = manifest(code)
    require(REQUIRED <= files.keys() and "SHA256SUMS" in files)
    files.pop("SHA256SUMS")
    entries = {}
    for line in (code / "SHA256SUMS").read_text().splitlines():
        value, name = line.split(maxsplit=1)
        name = name.removeprefix("./")
        require(name not in entries)
        entries[name] = value
    require(entries == files)
    text = (code / "BASELINE.txt").read_text()
    require(re.search(r"^snapshot\s+" + stamp + r"(?:\s|$)", text, re.M))
    tag = text.splitlines()[0].split("|")[1].strip()
    require(re.fullmatch("baseline/[0-9-]+-r[0-9]+", tag))
    # Legacy bundles must remain complete even if a file and its checksum disappear.
    standalone = text.splitlines()[0].split("|")[0].strip() == STANDALONE
    repos = ("quantpact",) if standalone else LEGACY_REPOS
    require({k for k in files if k.endswith(".bundle")} == {f"{name}.bundle" for name in repos})
    if standalone:
        require(not re.search(r"^datumpact\s", text, re.M))
    return text, tag, repos


def check_code(code, stamp, dest):
    text, tag, repos = metadata(code, stamp)
    versions = {}
    for repo in repos:
        match = re.findall("^" + repo + r"\s+([0-9a-f]{40})\s+([0-9a-f]{40})\s*$", text, re.M)
        require(len(match) == 1)
        commit, tree = match[0]
        folder = dest / repo

        def git(*args):
            return (
                subprocess.check_output(
                    ["git", "-c", "core.hooksPath=/dev/null", *args],
                    env={
                        "PATH": os.environ["PATH"],
                        "HOME": str(dest),
                        "GIT_CONFIG_NOSYSTEM": "1",
                        "GIT_CONFIG_GLOBAL": "/dev/null",
                        "GIT_ALLOW_PROTOCOL": "file",
                        "GIT_TERMINAL_PROMPT": "0",
                    },
                    cwd=dest,
                    stderr=subprocess.DEVNULL,
                    timeout=120,
                )
                .strip()
                .decode()
            )

        git("clone", "-q", "--no-checkout", "--", str(code / (repo + ".bundle")), str(folder))
        git("-C", str(folder), "fsck", "--full")
        require(git("-C", str(folder), "rev-parse", "refs/tags/" + tag + "^{commit}") == commit)
        require(git("-C", str(folder), "rev-parse", commit + "^{tree}") == tree)
        git("-C", str(folder), "checkout", "--detach", commit)
        versions[repo] = dict(commit=commit, tree=tree, lock=digest(folder / "uv.lock"))
    if repos == ("quantpact",):
        require(re.findall(r"^lock-quantpact[ \t]+([0-9a-f]{64})$", text, re.M)
                == [versions["quantpact"]["lock"]])
    return versions


def verify_data(folder):
    expected = json.loads((folder / "sha256.json").read_bytes())
    require(snap.inventory(folder / "data") == expected)
    return expected


def summary(path, versions):
    files = manifest(path)
    files.pop("recovery.json", None)
    return dict(files=files, versions=versions)


def probe_copy(stage, work):
    require((stage / "data/market/latest.json").is_file(), "missing_market")
    home = work / "home"
    home.mkdir(mode=0o700)
    # Only run installed, trusted code. Never execute scripts from removable media.
    shutil.copytree(stage / "data/market", home / "market")
    if (stage / "data/watchlist").exists():
        shutil.copytree(stage / "data/watchlist", home / "watchlist")
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).with_name("recovery_probe.py").resolve()),
            str(home),
        ],
        cwd=home,
        env=dict(HOME=str(home), PATH=os.environ["PATH"], QUANTPACT_OFFLINE="1"),
        capture_output=True,
        timeout=300,
        check=True,
    )


def copy_out(stamp, volume, identity):
    source, _ = snap.run("verify", stamp)
    codes = [
        p
        for p in snap.STORE.glob("code-r*")
        if not p.is_symlink()
        and re.fullmatch("code-r[0-9]+", p.name)
        and (p / "BASELINE.txt").is_file()
        and not (p / "BASELINE.txt").is_symlink()
        and re.search(r"^snapshot\s+" + stamp + r"(?:\s|$)", (p / "BASELINE.txt").read_text(), re.M)
    ]
    require(len(codes) == 1, "missing_code")
    code = codes[0]
    metadata(code, stamp)
    dest = volume / ("quantpact-" + stamp)
    require(not dest.exists() and not dest.is_symlink(), "already_exists")
    require(
        not (set(manifest(source)) - {"sha256.json"} - {"data/" + p for p in verify_data(source)})
    )
    size = sum(p.stat().st_size for src in (source, code) for p in src.rglob("*") if p.is_file())
    require(shutil.disk_usage(volume).free > size + 1048576, "no_space")
    require(identify(volume) == identity, "disk_changed")
    with TemporaryDirectory(dir=volume, prefix=".qp-") as tmp, TemporaryDirectory() as work:
        stage = Path(tmp) / "pending"
        shutil.copytree(source, stage, symlinks=True)
        shutil.copytree(code, stage / "code", symlinks=True)
        manifest(stage)
        require(verify_data(stage) == verify_data(source))
        versions = check_code(stage / "code", stamp, Path(work))
        probe_copy(stage, Path(work))
        result = summary(stage, versions)
        (stage / "recovery.json").write_text(json.dumps(result, sort_keys=True))
        require(identify(volume) == identity, "disk_changed")
        require(not dest.exists() and not dest.is_symlink(), "already_exists")
        stage.rename(dest)
        require(
            summary(dest, versions) == result
            and json.loads((dest / "recovery.json").read_bytes()) == result
        )
        require(identify(volume) == identity, "disk_changed")
    return result, size


def restore(stamp, volume, identity, dest):
    require(
        dest
        and dest.is_absolute()
        and dest == dest.resolve()
        and not dest.exists()
        and dest.parent.is_dir(),
        "unsafe_destination",
    )
    for path in (snap.DATA, snap.STORE, volume):
        require(not dest.is_relative_to(path.resolve()), "unsafe_destination")
    src = volume / ("quantpact-" + stamp)
    files = manifest(src)
    require("recovery.json" in files)
    result = json.loads((src / "recovery.json").read_bytes())
    require(isinstance(result, dict) and isinstance(result.get("versions"), dict))
    require(summary(src, result["versions"]) == result)
    expected = verify_data(src)
    size = sum((src / name).stat().st_size for name in files)
    require(shutil.disk_usage(dest.parent).free > size + 1048576, "no_space")
    with TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        stage = work / "restored"
        shutil.copytree(src, stage, symlinks=True)
        require(manifest(stage) == files and verify_data(stage) == expected)
        require(check_code(stage / "code", stamp, stage) == result["versions"])
        probe_copy(stage, work)
        require(verify_data(stage) == expected)
        require(identify(volume) == identity, "disk_changed")
        require(not dest.exists() and not dest.is_symlink(), "unsafe_destination")
        stage.rename(dest)
    return result, size


def run(action, stamp, volume, destination=None):
    start = time.monotonic()
    state = Path.home() / ".local/state/quantpact"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = state / "backup.json"
    require(
        not state.is_symlink() and not receipt.is_symlink() and not state.stat().st_mode & 0o077
    )
    last = json.loads(receipt.read_bytes()) if receipt.exists() else {}
    record = dict(last, status="failed", reason="invalid_package")
    try:
        require(re.fullmatch(snap.STAMP, stamp))
        identity = identify(volume)
        # A held descriptor pins the mounted filesystem through normal unmounts.
        fd = os.open(volume, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            require(
                os.fstat(fd).st_dev == volume.stat().st_dev and identify(volume) == identity,
                "disk_changed",
            )
            if action == "copy":
                result, size = copy_out(stamp, volume, identity)
            else:
                require(action == "restore-check")
                result, size = restore(stamp, volume, identity, destination)
        finally:
            os.close(fd)
        now = datetime.now(timezone.utc)
        record = dict(
            status="verified",
            reason=action,
            verified_at=now.isoformat(),
            snapshot_at=datetime.strptime(stamp, "%Y%m%dT%H%M%S%fZ")
            .replace(tzinfo=timezone.utc)
            .isoformat(),
            files=len(result["files"]),
            size=size,
        )
    except ValueError as exc:
        if str(exc) in CODES:
            record["reason"] = str(exc)
        raise
    finally:
        record["seconds"] = round(time.monotonic() - start, 3)
        with TemporaryDirectory(dir=state) as tmp:
            path = Path(tmp) / "receipt"
            path.write_text(json.dumps(record))
            path.chmod(0o600)
            path.replace(receipt)
    return record


CODES = {
    "unknown_disk",
    "missing_mount",
    "encryption_unverified",
    "same_disk",
    "disk_changed",
    "missing_market",
    "missing_code",
    "already_exists",
    "no_space",
    "unsafe_destination",
}

if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["copy", "restore-check"])
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--volume", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.action, args.snapshot, args.volume, args.destination)))
    except Exception as exc:
        sys.exit(str(exc) if str(exc) in CODES else "invalid_package_or_io_error")
