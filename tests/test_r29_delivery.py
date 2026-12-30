"""An offline installation drill. Only synthetic material enters the temporary HOME."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from daily_support import COPY


ROOT = Path(__file__).resolve().parents[1]
# GitHub r29. A fixed public commit also works in a tagless development copy.
PREVIOUS = "9a0b34d5ac80dea4eed714596e2e39882a8de24c"


def package(output):
    result = subprocess.run([sys.executable, "tools/package_r29.py", "--output", output],
                            cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return Path(result.stdout.strip())


# Run via the installed interpreter, outside of the repository and with no Python search path.
DRILL = """
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

import quantpact
from quantpact.daily_controller import local_controller, daily_root
from quantpact.daily_policy import Grant, OperatorSettings, DailyPolicy, Preferences, allowed_account

assert Path(quantpact.__file__).is_relative_to(sys.prefix)
phase, copy = sys.argv[1], json.load(sys.stdin)
owner = OperatorSettings(daily_root())
policy = DailyPolicy(daily_root(), "author", "test:offline")
now = datetime.now(timezone.utc)
prefs = Preferences(column="合成样刊栏目", theme="plain", weekends=False)
if phase == "first":
    owner.set_preferences(prefs)
else:
    state = owner.read()
    assert state["paused"] and state["mode"] == "rehearsal"
    assert not state["grants"] and state["automatic"] is None
    assert state["preferences"] == prefs.model_dump(mode="json")
    owner.pause(False)
    # Probe the revocation in the isolated profile. Read both versions in rehearsal only.
    owner.set_mode("live")
    assert not allowed_account(policy, "background", now)
    owner.set_mode("rehearsal")
service = local_controller()
job = service.open()["job_id"]
if phase == "first":
    step = service.prepare(job, 1)
    service.submit(job, 1, "copy", step["request_id"], copy)
elif phase == "upgrade":
    service.revise(job, 1, dict(op="title", text="并列边界怎么读"))
versions = []
for revision in range(1, 2 if phase == "first" else 3):
    files = service.preview(job, revision)
    assert {"article.html", "article.json", "cover.png", "01.png", "02.png", "03.png"} <= files.keys()
    versions.append({name:sha256(content).hexdigest() for name, content in files.items()})
print(json.dumps([job, versions]))
if phase == "first":
    owner.set_mode("live")
    owner.set_grant(Grant(action="background", account_alias="author", enabled=True,
                          licensed=True, basis="synthetic", expires_at=now+timedelta(hours=1)))
    assert allowed_account(policy, "background", now)
    owner.set_automatic("author","test:offline","temporary")
owner.pause(True)
owner.revoke("background")
owner.set_mode("rehearsal")
"""


R31 = "e0e19002df8d20efde8cd20041f2866aef211598"


@pytest.mark.parametrize("previous", [PREVIOUS, R31], ids=["r29", "r31"])
def test_upgrade_and_rollback_preserve_versions(tmp_path, offline_uv, previous, monkeypatch):
    candidate = package(tmp_path / "release")
    env = dict(offline_uv, CI="true", npm_config_offline="true", NO_UPDATE_NOTIFIER="1")

    def run(*args, cwd=tmp_path, stdin=None):
        result = subprocess.run(args, cwd=cwd, env=env, input=stdin, text=True, capture_output=True, timeout=90)
        assert result.returncode == 0, result.stderr
        return result.stdout

    old = tmp_path / "previous"
    if subprocess.run(["git", "cat-file", "-e", previous], cwd=ROOT, capture_output=True).returncode:
        pytest.skip("previous release missing, fetch full release history")
    archive = subprocess.check_output(["git", "archive", previous, "src", "plugins", "tools/build_dsh_plugin.py",
                                       "pyproject.toml", "uv.lock", "examples/daily", "LICENSE"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(old, filter="data")

    for directory in (old, candidate):
        run("uv", "sync", "--locked", "--no-dev", "--no-editable", "--extra", "mcp",
            "--python", sys.executable, cwd=directory)
        run("uv", "pip", "check", cwd=directory)
        run(directory / ".venv/bin/python", "-I", "tools/build_dsh_plugin.py",
            "--mode", "daily", directory / "plugin", cwd=directory)

    run(old / ".venv/bin/python", "-I", "tools/build_dsh_plugin.py",
        "--mode", "legacy", old / "research-plugin", cwd=old)
    pair = (candidate / ".venv/bin/python", "-I", candidate / "tools/dsh_pair.py", "--commit",
            candidate.name.removeprefix("quantpact-r29-"))
    run(*pair, "--prepare")
    run(*pair)
    patch = candidate / "research-plugin/cordis.patch.yml"
    assert "QuantPact 自主研究" in patch.read_text() and "quantpact-r28" in patch.read_text()

    versions = [run(d / ".venv/bin/python", "-I", "-c",
                    "from importlib.metadata import version; print(version('quantpact'))").strip()
                for d in (old, candidate)]
    if previous == PREVIOUS:
        assert versions[0] == "0.1.0b2.dev29" and versions[1] != versions[0]
    else:
        assert versions[0] == "0.1.0b2.dev31"
        assert not (old / "src/quantpact/research_memory.py").exists()
        assert (candidate / "src/quantpact/research_memory.py").exists()
    cli = os.getenv("QUANTPACT_DSH_CLI")
    results = []
    for phase, directory in (("first", old), ("upgrade", candidate), ("rollback", old), ("again", candidate)):
        python = directory / ".venv/bin/python"
        if cli:
            run(cli, "plugin", "--profile", "web", "add", directory / "research-plugin",
                directory / "plugin", "--offline")
            config = run(cli, "web", "--dump-config")
            assert config.count("- id: quantpact-daily-host") == config.count("serverName: qpdaily") == 1
            assert config.count("serverName: quantpact") == 1
            assert str(directory / "research-plugin/skills") in config
            assert str(python) in config
        results.append(json.loads(run(python, "-I", "-c", DRILL, phase, stdin=json.dumps(COPY))))
        if cli:
            run(cli, "plugin", "--profile", "web", "remove", "@local/quantpact", "@local/quantpact-daily")
            config = run(cli, "web", "--dump-config")
            assert "quantpact-daily-host" not in config and "serverName: quantpact" not in config
        assert not (tmp_path / "HOME/Library/LaunchAgents").exists()
        assert not (tmp_path / "HOME/.local/share/quantpact/market").exists()
    (job, first), upgraded, rolled_back, again = results
    assert upgraded == rolled_back == again and upgraded[0] == job
    assert first == upgraded[1][:1]
    assert first[0]["article.html"] != upgraded[1][1]["article.html"]
    if previous == R31:
        _check_memory(tmp_path, monkeypatch, env, run, old, candidate)
    # A valid daily plugin cannot hide an old research backend.
    stale = patch.read_text().replace(str(candidate / ".venv"), str(old / ".venv"))
    assert stale != patch.read_text()
    patch.write_text(stale)
    with pytest.raises(AssertionError, match="现有插件不匹配"):
        run(*pair, "--prepare")
    assert patch.read_text() == stale


def test_package_is_reproducible_and_has_no_runtime_state(tmp_path):
    first = package(tmp_path / "one")
    second = package(tmp_path / "two")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert first.parent == tmp_path / "one" and second.parent == tmp_path / "two"
    assert first.name == second.name == "quantpact-r29-" + commit
    assert first.joinpath("SHA256SUMS").read_bytes() == second.joinpath("SHA256SUMS").read_bytes()
    for directory in (first, second):
        files = {p.relative_to(directory).as_posix(): p for p in directory.rglob("*") if p.is_file()}
        sums = files.pop("SHA256SUMS").read_text().splitlines()
        assert sums == [sha256(path.read_bytes()).hexdigest() + "  " + name for name, path in sorted(files.items())]
        assert {"LICENSE", "pyproject.toml", "uv.lock", "src/quantpact/daily_host.py", "tools/build_dsh_plugin.py",
                "docs/daily-r29.md", "docs/delivery-r29.md",
                "plugins/deepseek-harness/quantpact/ui/host.ts", "examples/daily/bars.csv"} <= files.keys()
        assert set(p.split("/")[0] for p in files) <= {"src", "tools", "plugins", "examples", "pyproject.toml",
                                                       "uv.lock", "docs", "LICENSE"}
        tracked = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", commit], cwd=ROOT, text=True)
        assert files.keys() <= set(tracked.splitlines())
        assert {p for p in tracked.splitlines() if p.startswith("src/quantpact/")} <= files.keys()
        for name, path in files.items():
            assert not path.is_symlink() and not name.endswith((".sqlite3", ".db", ".plist", ".pyc"))
            assert path.name not in {"operator.json", "wechat-draft.json", "mock-draft.json", "calendar.json"}
            content = path.read_bytes()
            assert str(ROOT).encode() not in content and b"quantpact-dev/" not in content
        assert "__QUANTPACT_CLI__" in files["plugins/deepseek-harness/quantpact/cordis.patch.yml"].read_text()
    first.joinpath("uv.lock").write_text("changed")
    refused = subprocess.run([sys.executable, "tools/package_r29.py", "--output", first.parent],
                             cwd=ROOT, capture_output=True)
    assert refused.returncode != 0 and first.joinpath("uv.lock").read_text() == "changed"


def _check_memory(tmp_path, monkeypatch, env, run, old, candidate):
    from test_research_memory import TARGET, configure, grant, issue, memory

    base = tmp_path / "memory"
    base.mkdir(mode=0o700)
    daily = configure(base, monkeypatch)
    env["QUANTPACT_DAILY_ROOT"] = str(daily)
    env.update({"QUANTPACT_MEMORY_"+k.upper(): value for k, value in TARGET.items()})
    root = base / "market"
    _, item = issue(root, monkeypatch)
    ref = memory.approve(root, item, grant())
    check = """
from pathlib import Path
import json, sys
from quantpact import mcp_tools, daily_mcp
root = Path("memory/market")
ref = json.load(sys.stdin)
phase = sys.argv[1]
if phase == "old":
    assert "read_research_memory" not in mcp_tools.SCHEMAS
    assert "daily_research" not in daily_mcp._TOOLS and "daily_meeting" not in daily_mcp._TOOLS
else:
    from quantpact import research_memory as m
    view = daily_mcp._dispatch(root, "daily_meeting", {})
    if phase == "new":
        card = next(c for c in view["cards"] if c["key"] == "turn")
        draft = daily_mcp._dispatch(root, "daily_meeting", dict(action="写", stamp=view["stamp"],
                                    key="turn", layout=dict(claim=card["claims"][0])))
        assert draft["state"] == "写" and not draft["publishable"]
    else:
        assert view["state"] == "写" and view["version"] == 1 and not view["publishable"]
    if phase == "new":
        assert m.receive(root, m.Reference(**ref))["synthetic"]
        m.operate(root, m.Action(**ref, action="revoke", reason="撤销后降级"))
    else:
        assert m.library(root)[0]["status"] == "revoke"
        try:
            m.receive(root, m.Reference(**ref))
        except PermissionError:
            pass
        else:
            raise AssertionError("revoked result resurrected")
"""
    for directory, phase in ((old,"old"), (candidate,"new"), (old,"old"), (candidate,"again")):
        run(directory / ".venv/bin/python", "-I", "-c", check, phase, stdin=json.dumps(ref))
