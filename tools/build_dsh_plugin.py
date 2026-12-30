"""Materialize an installation-specific DSH bundle, never modifying a user profile."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml


SOURCE = Path(__file__).resolve().parents[1] / "plugins/deepseek-harness/quantpact"


def build_bundle(destination: Path, mode: str) -> Path:
    """Build the recovered desktop preset or the isolated daily bundle."""
    if mode not in ("legacy", "daily"):
        raise ValueError("请选择 legacy 或 daily")
    return _build(destination, mode)


def _compile(target: Path):
    # rc.5's web module loader consumes a single factory, without npm imports.
    def compile_ts(name):
        result = subprocess.run([
            "node", "--input-type=module", "-e",
            "import {stripTypeScriptTypes} from 'node:module';"
            "import {readFileSync} from 'node:fs';"
            "process.stdout.write(stripTypeScriptTypes(readFileSync(0, 'utf8')));",
        ], input=(SOURCE / "ui" / (name + ".ts")).read_text(), text=True, capture_output=True)
        if result.returncode:
            raise ValueError(f"无法编译 {name}.ts，请检查源码并使用支持 stripTypeScriptTypes 的 Node")
        return result.stdout

    (target / "index.js").write_text(compile_ts("host"))
    wire = compile_ts("typert")
    (target / "typert.js").write_text(wire)
    scripts = [wire, compile_ts("settings"), compile_ts("article"), compile_ts("approve"), compile_ts("client")]
    browser = "\n".join(re.sub(r"^export ", "", script, flags=re.M) for script in scripts)
    (target / "client.js").write_text(";(() => {\n" + browser + "\n})();\n")


def _build(destination: Path, mode: str | None, account: str = "author") -> Path:
    target = destination.resolve()
    if target.exists() or destination.is_symlink():
        raise FileExistsError(f"目标已存在：{target}")
    if target.is_relative_to(SOURCE):
        raise ValueError("请在模板目录以外指定一个尚不存在的目录")
    executable = Path(sys.executable).with_name("quantpact")
    if not executable.is_file():
        raise ValueError("请使用已安装 QuantPact 的虚拟环境运行")
    patch = SOURCE / "cordis.patch.yml"
    config = yaml.safe_load(patch.read_text(encoding="utf-8"))
    daily = config.pop()
    mcp, skills, preset = config[0]["insert"]
    mcp["config"]["command"] = str(executable)
    skills["config"]["customSkillDirs"] = [str(target / "skills")]
    manifest = json.loads((SOURCE / "package.json").read_text())
    if mode is not None:
        # Stdio supports only explicitly released synthetic notes. It cannot attest a live route.
        mcp["config"]["env"].update(QUANTPACT_MEMORY_HOST="dsh", QUANTPACT_MEMORY_MODEL="rehearsal",
                                    QUANTPACT_MEMORY_ACCOUNT=account)
    if mode is None:
        # Preserve the original command's two entries and inherited environment.
        config[0]["insert"].remove(preset)
        del mcp["config"]["env"]
    elif mode == "daily":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", account) or account == "synthetic":
            raise ValueError("请使用独立的本机账号别名")
        config = [daily]
        preset, host = daily["insert"]
        plugins = preset["config"]["plugins"]
        guide = (SOURCE / "skills/daily-article/SKILL.md").read_text().split("---", 2)[2]
        plugins[0]["config"]["prefix"] += guide.partition("### 控制器指定完整结构时")[0]
        mcp["config"].update(serverName="qpdaily", args=["mcp", "--daily"])
        mcp["config"]["env"]["QUANTPACT_DAILY_ACCOUNT"] = account
        plugins.append(mcp)
        host["config"] = dict(python=sys.executable, account=account)
        manifest["name"] = host["name"]
        manifest["exports"].update({".": "./index.js", "./client": "./client.js", "./typert": "./typert.js"})
        manifest["files"].extend(["index.js", "client.js", "typert.js"])
        manifest["dsh"]["client"] = dict(platform="web", immediately=True,
                                          inject=["@deepseek-ai/dsh-client-ui-conversation"])

    target.mkdir(parents=True, mode=0o700)
    try:
        (target / "package.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        shutil.copyfile(SOURCE / "icon.svg", target / "icon.svg")
        for folder, pattern in (("skills", "*/SKILL.md"), ("docs", "*.md"), ("locale", "*.json")):
            for path in (SOURCE / folder).glob(pattern):
                if folder == "skills" and (path.parent.name == "daily-article") != (mode == "daily"):
                    continue
                dest = target / path.relative_to(SOURCE)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if mode == "daily" and folder == "locale":
                    title, description = (
                        ("Daily articles", "Open a daily session and ask for 今天的稿子. Synthetic by default.")
                        if path.stem == "en" else ("每日图文", "新建每日图文会话，发送「今天的稿子」。默认合成演练。")
                    )
                    meta = dict(title="QuantPact · " + title, description=description, detail="docs/DETAIL.md")
                    dest.write_text(json.dumps(dict(meta=meta), ensure_ascii=False) + "\n")
                elif mode == "daily" and folder == "docs":
                    shutil.copyfile(SOURCE / "daily" / "DETAIL.md", dest)
                else:
                    shutil.copyfile(path, dest)
        (target / patch.name).write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
        if mode == "daily":
            _compile(target)
    except (OSError, ValueError):
        shutil.rmtree(target)
        raise
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="用于本机安装的新目录，安装后请保留")
    parser.add_argument("--mode", choices=("legacy", "daily"), help="重建 R28 桌面预设或构建独立日常模式")
    parser.add_argument("--daily-account", help="本机账号别名，仅用于每日图文，默认 author")
    args = parser.parse_args()
    if args.daily_account is not None and args.mode != "daily":
        parser.error("账号别名只用于每日图文")
    try:
        target = _build(args.destination, args.mode, args.daily_account if args.daily_account is not None else "author")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(target)


if __name__ == "__main__":
    main()
