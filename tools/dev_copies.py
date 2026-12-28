"""Manage isolated QuantPact development rounds on this machine."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MAIN = Path(__file__).resolve().parents[1]
ROOT = Path.home() / "code" / "quantpact-dev"
REGISTRY = MAIN / ".git" / "qp-copies"
SOURCES = {"quantpact": MAIN, "quantpact-control": MAIN}
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
HOOK = """#!/bin/sh
# QuantPact development rounds
[ "$1" = 0 ] || exit 0
exec python3 tools/dev_copies.py clean
"""


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).rstrip("\n")


def identity(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"不是独立目录 {path}")
    stat = path.stat()
    return [stat.st_dev, stat.st_ino]


def install():
    hook = Path(git(MAIN, "rev-parse", "--path-format=absolute", "--git-path", "hooks/post-merge"))
    if hook != MAIN / ".git/hooks/post-merge" or hook.is_symlink():
        raise ValueError("检测到自定义 hooks 路径，未更改")
    if hook.exists():
        if hook.read_text() != HOOK:
            raise ValueError("已有其他 post-merge 钩子，未更改")
    else:
        with hook.open("x") as stream:
            stream.write(HOOK)
    hook.chmod(0o700)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)


def create(name):
    if not NAME.fullmatch(name):
        raise ValueError("轮次名仅允许小写字母、数字、下划线和连字符，须以字母或数字开头")
    install()
    identity(ROOT)
    REGISTRY.mkdir(mode=0o700, exist_ok=True)
    record = REGISTRY / f"{name}.json"
    folder = ROOT / name
    if record.exists() or folder.exists() or folder.is_symlink():
        raise ValueError("该轮次已登记或目录已存在")
    branch = git(MAIN, "symbolic-ref", "HEAD")
    base = git(MAIN, "rev-parse", "HEAD")
    with tempfile.TemporaryDirectory(dir=ROOT) as staging:
        for key, source in SOURCES.items():
            dest = Path(staging) / key
            git(MAIN, "clone", "-q", "--no-local", "--single-branch", "--no-tags", str(source), str(dest))
            if key == "quantpact":
                git(dest, "switch", "-qc", f"codex/{name}", base)
            elif key == "quantpact-control":
                git(dest, "switch", "-q", "--detach", base)
        Path(staging).rename(folder)
    state = {
        "branch": branch, "base": base, "folder": identity(folder),
        "copies": {key: identity(folder / key) for key in SOURCES},
    }
    with record.open("x") as stream:
        json.dump(state, stream)
    print(folder)


def merged(repo, sha):
    return subprocess.run(
        ["git", "-C", repo, "merge-base", "--is-ancestor", sha, "HEAD"],
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def safe_copy(repo, source):
    identity(repo / ".git")
    if git(repo, "rev-parse", "--show-toplevel") != str(repo):
        return False
    if git(repo, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        return False
    if git(repo, "worktree", "list", "--porcelain").count("worktree ") != 1:
        return False
    if any((repo / ".git" / item).exists() for item in (
        "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer",
    )):
        return False
    ignored = git(repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z")
    for name in ignored.split("\0"):
        path = Path(name)
        if name and path.parts[0] not in {
            ".venv", ".pytest_cache", ".ruff_cache", ".superpowers", "var", "dist",
        } and "__pycache__" not in path.parts and path.name != ".DS_Store":
            return False
    commits = set(git(repo, "for-each-ref", "--format=%(objectname)").splitlines())
    commits.add(git(repo, "rev-parse", "HEAD"))
    return all(merged(source, sha) for sha in commits)


def clean():
    branch = git(MAIN, "rev-parse", "--symbolic-full-name", "HEAD")
    for record in sorted(REGISTRY.glob("*.json")):
        if record.is_symlink() or not NAME.fullmatch(record.stem):
            continue
        folder = ROOT / record.stem
        try:
            state = json.loads(record.read_text())
            if branch != state["branch"]:
                continue
            identity(ROOT)
            sources = SOURCES
            # Only the transition from pre-R25 registrations may include a third repo.
            if set(state["copies"]) == set(SOURCES) | {"datumpact"}:
                legacy = MAIN.parent / "datumpact"
                identity(legacy)
                identity(legacy / ".git")
                sources = {**SOURCES, "datumpact": legacy}
            if set(state["copies"]) != set(sources):
                raise ValueError("登记的仓库集合不匹配")
            if (identity(folder) != state["folder"]
                    or set(p.name for p in folder.iterdir()) - {".DS_Store"} != set(sources)
                    or any(identity(folder / k) != state["copies"][k] for k in sources)):
                raise ValueError("目录已变动")
            candidate = folder / "quantpact"
            tip = git(candidate, "rev-parse", "HEAD")
            if tip == state["base"] or not merged(candidate, state["base"]) or not merged(MAIN, tip):
                continue
            if not all(safe_copy(folder / key, source) for key, source in sources.items()):
                raise ValueError("有未合入的内容、未完成的操作或非临时文件")
            shutil.rmtree(folder)
            record.unlink()
            print(f"已清理 {folder}")
        except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as exc:
            print(f"未清理 {folder}，{exc}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create").add_argument("name")
    commands.add_parser("clean")
    commands.add_parser("install")
    args = parser.parse_args()
    # Hooks export the calling repository's index and object paths to subprocesses.
    for key in git(MAIN, "rev-parse", "--local-env-vars").splitlines():
        os.environ.pop(key, None)
    if git(MAIN, "rev-parse", "--show-toplevel") != str(MAIN):
        raise ValueError("必须从主仓库运行")
    if args.command == "create":
        create(args.name)
    elif args.command == "install":
        install()
    else:
        clean()


if __name__ == "__main__":
    main()
