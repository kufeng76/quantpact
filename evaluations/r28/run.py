"""Isolated real DSH sessions. Only prompts, safe tool records and final answers are retained."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

from evaluations.r28.cases import prepare

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[1]
SPEC = json.loads((BASE / "questions.json").read_text())
CLI = os.getenv(
    "QUANTPACT_DSH_CLI",
    "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh",
)


def child(home, *args, **kw):
    env = {
        "HOME": str(home),
        "DSH_HOME": str(home / ".dsh"),
        "TMPDIR": str(home / "tmp"),
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "en_US.UTF-8",
        "QP_LOCAL": "local-only",
    }
    return subprocess.run([CLI, *args], cwd=home / "task", env=env, check=True, **kw)


def fingerprint(market):
    return {
        str(p.relative_to(market)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(market.rglob("*"))
        if p.is_file()
    }


def setup(base):
    from quantpact import research_budget

    with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
        models = json.load(response)["models"]
    digest = next(model["digest"] for model in models if model["name"] == SPEC["model"])
    if not digest.startswith(SPEC["model_id"]):
        raise ValueError("Local model changed")
    base.mkdir(mode=0o700)
    subprocess.run(
        [sys.executable, ROOT / "tools/build_dsh_plugin.py", base / "plugin"],
        check=True,
    )
    for fixture in ("A", "B"):
        home = base / fixture
        for d in ("task", "tmp"):
            (home / d).mkdir(mode=0o700, parents=True)
        root = home / ".local/share/quantpact/market"
        old = prepare(root, fixture)
        if fixture == "B":
            research_budget.start(
                root,
                os.environ["QUANTPACT_TEST_IMAGE"],
                allow_equity=True,
                plan_replays=True,
                synthetic=True,
            )
        (home / "fixture.json").write_text(
            json.dumps({"model": digest, "old": old, "files": fingerprint(root)})
        )
        child(home, "plugin", "--profile", "headless", "add", str(base / "plugin"))


def make_prompt(name, old, retry=None):
    ids = SPEC["sessions"][name]
    if retry:
        if not set(retry) <= set(ids):
            raise ValueError("Wrong session")
        ids = retry
    prompt = [SPEC["instruction"], SPEC["context"][name]]
    if retry:
        if name.startswith("A") and "S10" not in ids:
            prompt[1] = "加载 daily-review。只查本组所需的最新行情。"
        prompt.append(
            "请独立自查以下原题并重新作答，不更改数据、日期、授权和题意。只写工具证据足以支持的结论。"
        )
    prompt += [q + " " + SPEC["questions"][q].format(old=old) for q in ids]
    return ids, prompt


def session(base, name, retry=None):
    home = base / name[0]
    config = json.loads((home / "fixture.json").read_text())
    ids, prompt = make_prompt(name, config["old"], retry)
    print(name, ids, flush=True)
    target = base / (name + ("-retry" if retry else "") + ".jsonl")
    with target.open("x") as out:
        out.write(
            json.dumps(
                {"type": "prompt", "text": "\n".join(prompt)}, ensure_ascii=False
            )
            + "\n"
        )
        out.flush()
        result = child(
            home,
            "headless",
            "--patch",
            str(BASE / "host.yml"),
            "--json",
            "--permission-mode",
            "read-only",
            "--approval-policy",
            "never",
            "\n".join(prompt),
            capture_output=True,
            text=True,
            timeout=1200,
        )
        for line in result.stdout.splitlines():
            event = json.loads(line)
            kind = event["type"]
            if kind not in ("tool_call", "tool_result", "final", "error"):
                continue
            if kind == "tool_result" and event.get("result", "").startswith(
                "<skill_content"
            ):
                event["result"] = event["result"].splitlines()[0]
            if kind == "final":
                event = {
                    "type": kind,
                    "text": event["text"],
                    "reason": event["reason"]["kind"],
                }
            out.write(json.dumps(event, ensure_ascii=False) + "\n")
    if config["files"] != fingerprint(home / ".local/share/quantpact/market"):
        raise ValueError("Fixture changed")
    print(name, "done", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace")
    parser.add_argument("action", choices=["setup", "all", "remove", *SPEC["sessions"]])
    parser.add_argument("--retry", nargs="+")
    args = parser.parse_args()
    os.umask(0o077)
    base = (ROOT / "var" / args.workspace).resolve()
    if base.parent != (ROOT / "var").resolve():
        parser.error("Use a fresh directory name below var")
    if args.action in ("setup", "all"):
        setup(base)
        if args.action == "all":
            for name in SPEC["sessions"]:
                session(base, name)
    elif args.action == "remove":
        for fixture in ("A", "B"):
            child(
                base / fixture,
                "plugin",
                "--profile",
                "headless",
                "remove",
                "@local/quantpact",
            )
    else:
        session(base, args.action, args.retry)


if __name__ == "__main__":
    main()
