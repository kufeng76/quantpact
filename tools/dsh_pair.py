"""Prepare or verify both local DSH bundles from one installed QuantPact source release."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

import yaml

BUNDLES = {"@local/quantpact": ("research-plugin", "legacy"), "@local/quantpact-daily": ("plugin", "daily")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_runtime(root):
    """Check the release the operator already authenticated, including the installed code."""
    require(root / ".venv" == Path(sys.prefix), "请使用目标发行目录的 .venv/bin/python")
    expected = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    require(version("quantpact") == expected, "安装版本与发行包不一致")
    import quantpact

    installed = Path(quantpact.__file__).resolve().parent
    require(installed.is_relative_to(root / ".venv"), "需要独立的非编辑安装")
    manifest = {}
    for line in (root / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split("  ", 1)
        path = root / name
        require(path.resolve().is_relative_to(root) and not path.is_symlink(), "发行文件位置异常")
        require(sha256(path.read_bytes()).hexdigest() == checksum, "发行文件已变动 " + name)
        manifest[name] = checksum
        if name.startswith("src/quantpact/"):
            actual = installed / name.removeprefix("src/quantpact/")
            require(sha256(actual.read_bytes()).hexdigest() == checksum, "已安装代码不匹配 " + name)
    require(
        {"tools/build_dsh_plugin.py", "pyproject.toml", "uv.lock", "src/quantpact/mcp_server.py"}
        <= manifest.keys(),
        "发行清单不完整",
    )
    return expected


def render(root, path, mode, account):
    cmd = [sys.executable, "-I", root / "tools/build_dsh_plugin.py", "--mode", mode, path]
    if mode == "daily" or (root / "src/quantpact/research_memory.py").is_file():
        cmd.extend(["--daily-account", account])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    if mode == "legacy":
        # R31 shipped the historical display strings. Keep preset IDs and tool policies intact.
        patch = path / "cordis.patch.yml"
        content = yaml.safe_load(patch.read_text())
        preset = content[0]["insert"][2]["config"]
        if preset["name"] == "QuantPact R28 验收":
            preset["name"] = "QuantPact 自主研究"
        persona = preset["plugins"][0]["config"]
        persona["prefix"] = persona["prefix"].replace(
            "QuantPact R28 正式验收助手", "QuantPact 自主研究助手", 1
        )
        patch.write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False))


def contents(folder):
    require(folder.is_dir() and not folder.is_symlink(), "插件不存在或使用了目录链接")
    files = {}
    for item in folder.rglob("*"):
        require(not item.is_symlink(), "插件内不允许链接")
        if item.is_file():
            data = item.read_bytes()
            if item.name == "cordis.patch.yml":
                # Only the research skill folder depends on the rendering location.
                doc = yaml.safe_load(data)
                if len(doc[0]["insert"]) == 3:
                    skills = doc[0]["insert"][1]["config"]
                    require(skills["customSkillDirs"] == [str(folder / "skills")], "研究技能目录不匹配")
                    skills["customSkillDirs"] = []
                data = json.dumps(doc, sort_keys=True).encode()
            files[item.relative_to(folder)] = sha256(data).hexdigest()
    return files


def verify_profile(profile):
    settings = json.loads((profile / "package.json").read_text())
    for name, (directory, _) in BUNDLES.items():
        link = profile / "node_modules" / name
        target = Path(sys.prefix).parent / directory
        require(
            settings["dependencies"].get(name) == "link:" + str(target)
            and link.is_symlink()
            and link.resolve(strict=True) == target
            and settings["dsh"]["profile"]["bundles"].count(name) == 1,
            "注册不一致 " + name,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="目标发行包的完整 Git 提交号")
    parser.add_argument("--prepare", action="store_true", help="只构建缺少的插件，不注册、不替换已有目录")
    parser.add_argument("--profile", type=Path, help="已注册的桌面 profile 目录")
    parser.add_argument("--daily-account", default="author", help="沿用既有日稿账号别名")
    args = parser.parse_args()
    root = Path(sys.prefix).parent
    require(
        re.fullmatch("[0-9a-f]{40}", args.commit) and root.name == "quantpact-r29-" + args.commit,
        "目标提交与发行目录不一致",
    )
    release = check_runtime(root)
    targets = []
    with TemporaryDirectory() as staging:
        for name, (directory, mode) in BUNDLES.items():
            target = root / directory
            reference = Path(staging).resolve() / directory
            render(root, reference, mode, args.daily_account)
            expected = contents(reference)
            if target.exists() or target.is_symlink():
                require(contents(target) == expected, "现有插件不匹配 " + name)
            else:
                require(args.prepare, "插件缺失 " + name)
                targets.append((target, mode, expected))
        for target, mode, expected in targets:
            render(root, target, mode, args.daily_account)
            require(contents(target) == expected, "重新构建结果不一致")
    if args.profile:
        verify_profile(args.profile)
    print(f"QuantPact {release} · {root.name} · 两个插件均与发行包一致")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from None
