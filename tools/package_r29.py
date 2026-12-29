"""Export a portable, local R29 source candidate from the committed Git tree."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import shutil
import subprocess
import tarfile


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "plugins/deepseek-harness/quantpact/"
FILES = {
    "LICENSE", "pyproject.toml", "uv.lock", "tools/build_dsh_plugin.py", "tools/dsh_pair.py",
    "docs/dsh-pair.md", "docs/daily-r29.md", "docs/delivery-r29.md",
    "src/quantpact/schema.sql", "src/quantpact/fixtures/mock20_checks.json",
    "src/quantpact/fixtures/mock20_participants.json",
    *(f"examples/daily/{name}.csv" for name in ("bars", "calendar", "factors", "listings", "manifest",
                                                "members", "sessions")),
    *(PLUGIN + name for name in ("cordis.patch.yml", "package.json", "icon.svg", "daily/DETAIL.md",
                                 "docs/DETAIL.md", "locale/en.json", "locale/zh.json", "locale/zh-CN.json")),
    *(PLUGIN + f"skills/{name}/SKILL.md" for name in ("daily-article", "daily-review", "exploratory-research",
                                                    "research-audit", "research-report")),
    *(PLUGIN + f"ui/{name}.ts" for name in ("approve", "article", "client", "host", "settings", "typert")),
}
CODE = re.compile(r"src/quantpact/(?:(?:providers/)?\w+\.py|templates/[\w-]+\.html|static/[\w-]+\.(?:m?js|css|svg))")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(output: Path) -> Path:
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    paths = FILES | {name for name in git("ls-tree", "-r", "--name-only", commit, "src").decode().splitlines()
                     if CODE.fullmatch(name)}
    source = git("archive", "--format=tar", commit, "--", *sorted(paths))
    target = output / ("quantpact-r29-" + commit)
    target.mkdir(parents=True, mode=0o700)
    try:
        sums = {}
        with tarfile.open(fileobj=BytesIO(source)) as archive:
            for item in archive:
                if item.isdir():
                    continue
                if item.name not in paths or not item.isfile() or item.name in sums:
                    raise ValueError("源文件类型或路径异常")
                data = archive.extractfile(item).read()
                dest = target / item.name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(data)
                sums[item.name] = sha256(data).hexdigest()
        if sums.keys() != paths:
            raise ValueError("归档文件不完整")
        (target / "SHA256SUMS").write_text("".join(f"{sums[p]}  {p}\n" for p in sorted(sums)), encoding="utf-8")
    except Exception:
        shutil.rmtree(target)
        raise
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从 HEAD 生成本机源码候选包，忽略未提交内容。")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as error:
        parser.error(str(error))
