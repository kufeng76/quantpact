"""Exercise the actual post-merge hook without touching the user's repositories."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def run(repo, *args):
    return subprocess.run(
        [sys.executable, "tools/dev_copies.py", *args], cwd=repo, capture_output=True, text=True,
    )


def commit(repo, name):
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-qm", name)


@pytest.fixture
def main(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(key, raising=False)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
    main = tmp_path / "github" / "quantpact"
    main.mkdir(parents=True)
    git(main, "init", "-q", "-b", "local-development")
    (main / ".gitignore").write_text(".venv/\nvar/\n.env*\n")
    git(main, "add", ".gitignore")
    commit(main, "base")
    (main / "tools").mkdir()
    shutil.copy(Path(__file__).parents[1] / "tools/dev_copies.py", main / "tools")
    git(main, "add", "tools")
    git(main, "commit", "-qm", "tool")
    return main


def create(main, name="r21"):
    result = run(main, "create", name)
    assert result.returncode == 0, result.stderr
    folder = Path.home() / "code" / "quantpact-dev" / name
    assert {p.name for p in folder.iterdir()} == {"quantpact", "quantpact-control"}
    return folder


def merge(main, folder):
    git(main, "fetch", "-q", str(folder / "quantpact"), "HEAD")
    git(main, "merge", "--ff-only", "FETCH_HEAD")


def test_merge_cleans_only_accepted_round(main):
    folder = create(main)
    pending = create(main, "r22")
    unrelated = folder.parent / "unregistered"
    unrelated.mkdir()
    for repo in folder.iterdir():
        (repo / "var").mkdir()
        (repo / "var" / "evidence").write_text("temporary")
        (repo / ".venv").mkdir()
        (repo / ".venv" / "python").symlink_to(sys.executable)
    commit(folder / "quantpact", "feature")
    merge(main, folder)
    assert (main / "feature").is_file()
    assert not folder.exists()
    assert not (main / ".git/qp-copies/r21.json").exists()
    assert pending.is_dir() and unrelated.is_dir()
    assert not (main.parent / "datumpact").exists()


@pytest.mark.parametrize("kind", [
    "dirty", "untracked", "private", "branch", "extra-dir", "symlink", "other-branch", "stash",
])
def test_keep_unfinished_or_changed_round(main, kind):
    folder = create(main)
    candidate, control = folder / "quantpact", folder / "quantpact-control"
    commit(candidate, "feature")
    if kind == "dirty":
        (candidate / "base").write_text("edited")
    elif kind == "untracked":
        (control / "notes").write_text("notes")
    elif kind == "private":
        (candidate / ".env.local").write_text("private")
    elif kind == "stash":
        (candidate / "base").write_text("draft")
        git(candidate, "stash", "push", "-q")
    elif kind == "branch":
        git(candidate, "switch", "-qc", "unfinished")
        commit(candidate, "pending")
        git(candidate, "switch", "-q", "codex/r21")
    elif kind == "extra-dir":
        (folder / "extra").mkdir()
    elif kind == "symlink":
        control.rename(folder.parent / "elsewhere")
        control.symlink_to(main, target_is_directory=True)
    elif kind == "other-branch":
        git(main, "switch", "-qc", "review")
    merge(main, folder)
    assert (candidate / "feature").exists()
    assert (main / "base").exists()
    if kind == "dirty":
        git(candidate, "restore", "base")
        run(main, "clean").check_returncode()
        assert not folder.exists()


def test_reject_unsafe_names_and_existing_hooks(main):
    assert run(main, "create", "../escape").returncode
    hook = main / ".git/hooks/post-merge"
    hook.write_text("#!/bin/sh\nexit 0\n")
    assert run(main, "create", "r21").returncode
    assert hook.read_text() == "#!/bin/sh\nexit 0\n"


def test_failed_creation_and_duplicate_name(main):
    assert run(main, "create", ".").returncode
    folder = create(main)
    assert run(main, "create", "r21").returncode
    assert (folder / "quantpact/base").exists()


@pytest.mark.parametrize("pending", [False, True])
def test_transition_checks_third_registered_repo(main, pending):
    folder = create(main)
    legacy = main.parent / "datumpact"
    git(main, "clone", "-q", "--no-local", str(main), str(legacy))
    dep = folder / "datumpact"
    git(main, "clone", "-q", "--no-local", str(legacy), str(dep))
    record = main / ".git/qp-copies/r21.json"
    state = json.loads(record.read_text())
    state["copies"]["datumpact"] = [dep.stat().st_dev, dep.stat().st_ino]
    record.write_text(json.dumps(state))
    if pending:
        commit(dep, "pending")
    commit(folder / "quantpact", "accepted")
    merge(main, folder)
    assert legacy.is_dir()
    assert folder.exists() == record.exists() == pending


def test_missing_registered_control_keeps_round(main):
    folder = create(main)
    (folder / "quantpact-control").rename(folder.parent / "saved")
    commit(folder / "quantpact", "accepted")
    merge(main, folder)
    assert folder.is_dir()


def test_failed_clone_leaves_no_registration(main, monkeypatch):
    # A failed clone must never leave a partial round or a registration.
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "https")
    assert run(main, "create", "blocked").returncode
    assert not (main / ".git/qp-copies/blocked.json").exists()
    assert not list((Path.home() / "code/quantpact-dev").iterdir())


def test_comparison_uses_registration_for_the_current_round(main, monkeypatch):
    from evaluations.r29 import regression

    folder = create(main, "oss-next")
    dev, control = folder / "quantpact", folder / "quantpact-control"
    for copy in (dev, control):
        (copy / ".venv/bin").mkdir(parents=True)
        (copy / ".venv/bin/python").symlink_to(sys.executable)
    monkeypatch.setattr(regression, "DEV", dev)
    monkeypatch.setattr(regression, "CONTROL", control)
    commit(dev, "candidate")
    base = regression.check_pair()
    assert base == git(main, "rev-parse", "HEAD")
    assert regression.snapshot(base)[control] == base
    commit(control, "moved")
    with pytest.raises(ValueError, match="对照副本不匹配"):
        regression.check_pair()
