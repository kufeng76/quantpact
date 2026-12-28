"""Bind a verified data snapshot to a tagged, self-contained local Git bundle."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import local_snapshot as snap
from recovery_drill import STANDALONE, check_code, manifest, require


def backup(repo: Path, tag: str, stamp: str) -> Path:
    match = re.fullmatch(r"baseline/[0-9]{4}-[0-9]{2}-[0-9]{2}-(r[0-9]+)", tag)
    require(match and re.fullmatch(snap.STAMP, stamp))
    dest = snap.STORE / ("code-" + match[1])
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    snap.run("verify", stamp)
    for other in snap.STORE.glob("code-r*/BASELINE.txt"):
        require(not other.is_symlink() and not other.parent.is_symlink())
        require(not re.search(r"^snapshot\s+" + stamp + r"(?:\s|$)", other.read_text(), re.M),
                "snapshot_already_bound")

    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()

    ref = "refs/tags/" + tag
    commit = git("rev-parse", ref + "^{commit}")
    tree = git("rev-parse", commit + "^{tree}")
    with TemporaryDirectory(dir=snap.STORE) as tmp:
        stage = Path(tmp) / "code"
        stage.mkdir(mode=0o700)
        git("bundle", "create", str(stage / "quantpact.bundle"), ref)
        # Hash the exact bytes in Git, including the final newline.
        lock_hash = sha256(subprocess.check_output(["git", "-C", repo, "show", commit + ":uv.lock"])).hexdigest()
        (stage / "BASELINE.txt").write_text(
            f"{STANDALONE} | {tag}\nquantpact {commit} {tree}\n"
            f"lock-quantpact {lock_hash}\nsnapshot {stamp}\n"
        )
        (stage / "SHA256SUMS").write_text("".join(
            f"{value}  ./{name}\n" for name, value in sorted(manifest(stage).items())
        ))
        check_code(stage, stamp, Path(tmp))
        stage.rename(dest)
    return dest


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("stamp")
    args = parser.parse_args()
    print(backup(Path(__file__).resolve().parents[1], args.tag, args.stamp))
