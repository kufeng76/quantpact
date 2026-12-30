"""Run identical R28 standard query projections in each registered working copy."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

DEV = Path(__file__).resolve().parents[2]
CONTROL = DEV.parent/"quantpact-control"


def git(path, *args):
    return subprocess.check_output(["git", *args], cwd=path, text=True).strip()


def snapshot(base, expected=None):
    heads = {repo: git(repo, "rev-parse", "HEAD") for repo in (DEV, CONTROL)}
    if heads[CONTROL] != base or expected is not None and heads != expected:
        raise ValueError("回归版本不匹配")
    if any(git(repo, "status", "--porcelain", "--untracked-files=all") for repo in heads):
        raise ValueError("回归副本存在未提交修改")
    return heads


def check_pair():
    origin = Path(git(DEV, "remote", "get-url", "origin"))
    folder = DEV.parent
    if not origin.is_absolute() or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", folder.name):
        raise ValueError("请在本机登记的开发副本中运行")
    record = origin / ".git/qp-copies" / (folder.name + ".json")
    if record.is_symlink() or not record.is_file():
        raise ValueError("找不到本轮开发登记")
    registration = json.loads(record.read_text())
    status = folder.stat()
    if registration["folder"] != [status.st_dev, status.st_ino]:
        raise ValueError("开发目录已改变")
    for repo in (DEV, CONTROL):
        status = repo.stat()
        if (registration["copies"][repo.name] != [status.st_dev, status.st_ino]
                or repo.resolve() != repo or (repo/"var").is_symlink()
                or not (repo/".venv/bin/python").is_file()):
            raise ValueError("未登记的副本或缺少独立环境")
    base = registration["base"]
    if not re.fullmatch("[a-f0-9]{40}", base) or git(CONTROL, "rev-parse", "HEAD") != base:
        raise ValueError("对照副本不匹配")
    git(DEV, "merge-base", "--is-ancestor", base, "HEAD")
    return base


def counts(text, suite):
    if suite == "pytest":
        if not text.strip():
            return 0, 0, 1
        fields = dict((k, int(v)) for v, k in re.findall(r"(\d+) (\w+)", text.strip().splitlines()[-1]))
        failures = sum(fields.get(k, 0) for k in ("failed", "error", "errors", "xpassed"))
        return fields.get("passed", 0), fields.get("skipped", 0)+fields.get("xfailed", 0), failures
    fields = {k: int(v) for k, v in re.findall(r"^# (\w+) (\d+)$", text, re.M)}
    return (fields.get("pass", 0), fields.get("skipped", 0)+fields.get("todo", 0),
            fields.get("fail", 0)+fields.get("cancelled", 0))


def differences(a, b, path=""):
    if type(a) is type(b) and isinstance(a, (dict, list)):
        if isinstance(a, list):
            a, b = dict(enumerate(a)), dict(enumerate(b))
        for key in sorted(a.keys() | b.keys()):
            child = (path + "/" + str(key)).lstrip("/")
            if key in a and key in b:
                yield from differences(a[key], b[key], child)
            else:
                yield child, a.get(key, "<missing>"), b.get(key, "<missing>")
    elif type(a) is not type(b) or a != b:
        yield path, a, b


CATALOG = """
import json
from pathlib import Path
from quantpact.mcp_tools import catalog
tools=[item.model_dump(mode='json') for item in catalog()]
skills=sorted(p.parent.name for p in Path('plugins/deepseek-harness/quantpact/skills').glob('*/SKILL.md')
              if p.parent.name != 'daily-article')
assert len(tools) == (12 if any(t["name"] == "plan_research" for t in tools) else 11) and len(skills) == 4
print(json.dumps(dict(tools=tools, skills=skills), sort_keys=True))
"""


def execute(repo, run_id, heads, comparator):
    out = repo/"var"/run_id
    out.mkdir(mode=0o700, parents=True)
    env = {key: os.environ[key] for key in ("UV_PYTHON_INSTALL_DIR", "UV_CACHE_DIR",
                                           "QUANTPACT_DSH_CLI", "QUANTPACT_TEST_IMAGE")}
    for key, name in (("HOME", "h"), ("TMPDIR", "t"), ("DSH_HOME", "d")):
        (out/name).mkdir(mode=0o700)
        env[key] = str(out/name)
    path = [p for p in os.get_exec_path() if ".venv" not in Path(p).parts]
    env.update(PATH=os.pathsep.join([str(repo/".venv/bin"), *path]), UV_OFFLINE="1",
               VIRTUAL_ENV=str(repo/".venv"), PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
               PYTHONNOUSERSITE="1", LANG="en_US.UTF-8")
    result = {"image": env["QUANTPACT_TEST_IMAGE"], "commands": {},
              "comparator_commit": heads[CONTROL], "comparator_sha256": hashlib.sha256(comparator).hexdigest()}

    def run(name, *args, stdin=None, suite=None):
        log = out/(name+".log")
        print(repo.name, name, flush=True)
        with log.open("xb") as output, (out/(name+".err")).open("xb") as errors:
            process = subprocess.run(args, cwd=repo, env=env, input=stdin, stdout=output, stderr=errors)
        item = {"exit": process.returncode, "ok": process.returncode == 0}
        if name == "status":
            item["ok"] &= not log.read_bytes()
        if name == "commit":
            item["ok"] &= log.read_text().strip() == heads[repo]
        if suite:
            passed, skipped, failed = counts(log.read_text(errors="replace"), suite)
            item.update(passed=passed, skipped=skipped, failed=failed)
            item["ok"] &= passed > 0 and not skipped and not failed
        if name in {"commit", "python", "node_version", "uv", "os"}:
            item["value"] = log.read_text().strip()
        print(item, flush=True)
        result["commands"][name] = item
        (out/"summary.json").write_text(json.dumps(result, indent=2))

    run("commit", "git", "rev-parse", "HEAD")
    run("status", "git", "status", "--porcelain")
    run("os", "uname", "-srm")
    run("python", "python", "--version")
    run("uv", "uv", "--version")
    run("node_version", "node", "--version")
    run("lock", "uv", "lock", "--check")
    run("dependencies", "uv", "pip", "check")
    run("freeze", "uv", "pip", "freeze")
    run("pytest", "python", "-m", "pytest", "-q", "tests", suite="pytest")
    run("node", "node", "--test", "--test-reporter=tap", *sorted((repo/"tests").glob("*.test.mjs")), suite="node")
    run("diff", "git", "diff", "--check")
    run("catalog", "python", "-c", CATALOG)
    run("projection", "python", "-", "candidate", stdin=comparator)
    run("workbench", "python", "-m", "tools.benchmark_research", "--warmup", "0", "--runs", "1",
        "--output", str(out/"workbench.json"))
    if repo == DEV:
        run("ui", "node", "--test", "--test-reporter=tap", *sorted((repo/"plugins/deepseek-harness/quantpact/ui").glob("*.test.mjs")),
            suite="node")
        run("build", "python", "tools/build_dsh_plugin.py", "--mode", "daily", str(out/"plugin"))
    return out, all(v["ok"] for v in result["commands"].values())


def compare(left, right):
    def records(root):
        return [json.loads(line) for line in (root/"projection.log").read_text().splitlines()]

    a, b = records(left), records(right)
    changes = list(differences(a, b))
    complete = all(len(rows) == len({r["day"] for r in rows}) == 24 and
                   len({r["batch"] for r in rows}) == 1 for rows in (a, b))
    catalogs = [p.joinpath("catalog.log").read_bytes() for p in (left, right)]
    result = dict(days=[len(a), len(b)], complete=complete, differences=len(changes),
                  catalog=bool(catalogs[0]) and catalogs[0] == catalogs[1],
                  projection_sha256=[hashlib.sha256((p/"projection.log").read_bytes()).hexdigest()
                                     for p in (left, right)])
    (right/"changes.json").write_text(json.dumps(changes, ensure_ascii=False))
    (right/"comparison.json").write_text(json.dumps(result, indent=2))
    print(result, flush=True)
    return complete and result["catalog"] and not changes


def main():
    base = check_pair()
    heads = snapshot(base)
    comparator = subprocess.check_output(["git", "show", base+":tools/compare_r28.py"], cwd=CONTROL)
    run_id = datetime.now(timezone.utc).strftime("comparison-%Y%m%dT%H%M%SZ")
    print("var/"+run_id, flush=True)
    left, baseline = execute(CONTROL, run_id, heads, comparator)
    snapshot(base, heads)
    right, candidate = execute(DEV, run_id, heads, comparator)
    consistent = compare(left, right)
    snapshot(base, heads)
    return int(not (consistent and baseline and candidate))


if __name__ == "__main__":
    sys.exit(main())
