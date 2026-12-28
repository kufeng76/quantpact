"""Check the same installable directory that is loaded by DSH."""
import json
from pathlib import Path
import subprocess
import sys

import yaml

ROOT = Path(__file__).parents[1]


def test_bundle_paths_and_no_overwrite(tmp_path):
    target = tmp_path / "插件 with spaces"
    command = [sys.executable, str(ROOT / "tools/build_dsh_plugin.py"), str(target)]
    subprocess.run(command, cwd=tmp_path, check=True)
    manifest = json.loads((target / "package.json").read_text())
    patch = target / manifest["dsh"]["bundle"]["patch"]
    entries = yaml.safe_load(patch.read_text())[0]["insert"]
    assert len(entries) == 2
    mcp, skills = entries
    assert mcp["name"] == "@deepseek-ai/dsh-mcp-client"
    assert skills["name"] == "@deepseek-ai/dsh-skill-filesystem"
    cfg = mcp["config"]
    assert cfg["serverName"] == "quantpact" and cfg["transport"] == "stdio"
    assert cfg["failOnStartupError"] is False and "env" not in cfg
    assert Path(cfg["command"]).is_absolute() and cfg["args"] == ["mcp"]
    help_text = subprocess.check_output([cfg["command"], *cfg["args"], "--help"], text=True)
    assert "quantpact mcp" in help_text
    assert skills["config"]["includeDefaultRoots"] is False
    assert skills["config"]["customSkillDirs"] == [str(target / "skills")]
    assert (target / manifest["exports"]["./icon"]).is_file()
    for locale in ("zh", "en"):
        meta = json.loads((target / f"locale/{locale}.json").read_text())["meta"]
        assert meta["title"] and (target / meta["detail"]).is_file()
    original = patch.read_bytes()
    assert subprocess.run(command, cwd=tmp_path, capture_output=True).returncode != 0
    assert patch.read_bytes() == original


def test_bundled_skill_discoverable(tmp_path):
    target = tmp_path / "package"
    subprocess.run([sys.executable, str(ROOT / "tools/build_dsh_plugin.py"), str(target)], check=True)
    entries = yaml.safe_load((target / "cordis.patch.yml").read_text())[0]["insert"]
    directory, = entries[1]["config"]["customSkillDirs"]
    files = list(Path(directory).glob("*/SKILL.md"))
    assert {p.parent.name for p in files} == {
        "daily-review", "exploratory-research", "research-audit", "research-report"
    }
    for skill in files:
        _, metadata, body = skill.read_text().split("---", 2)
        info = yaml.safe_load(metadata)
        assert info["name"] == skill.parent.name
        assert info["description"] and body.strip()


def test_installed_dsh_profile(tmp_path):
    """Opt in with QUANTPACT_DSH_CLI. No hosted model, real account or live data."""
    import os
    import pytest

    cli = os.environ.get("QUANTPACT_DSH_CLI")
    if not cli:
        pytest.skip("set QUANTPACT_DSH_CLI to the installed DSH launcher")
    from tools.dsh_probe import exercise_profile

    exercise_profile(Path(cli), tmp_path)
