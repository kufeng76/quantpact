import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from tools import build_dsh_plugin as builder


def test_rebuild_from_clean_source(tmp_path):
    for name in ("安装 A", "安装 B"):
        target = tmp_path / name
        result = subprocess.run(
            [sys.executable, builder.__file__, target, "--mode", "legacy"],
            cwd=tmp_path, capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        manifest = json.loads((target / "package.json").read_text())
        assert (target / manifest["exports"]["./icon"]).is_file()
        patch = target / manifest["dsh"]["bundle"]["patch"]
        mcp, skills, preset = yaml.safe_load(patch.read_text())[0]["insert"]
        cfg = mcp["config"]
        assert cfg["command"] == str(Path(sys.executable).with_name("quantpact"))
        assert "quantpact mcp" in subprocess.check_output(
            [cfg["command"], *cfg["args"], "--help"], text=True
        )
        assert set(cfg["env"]) == {"PATH", "QUANTPACT_MEMORY_HOST", "QUANTPACT_MEMORY_ACCOUNT", "QUANTPACT_MEMORY_MODEL"}
        assert skills["config"]["customSkillDirs"] == [str(target / "skills")]
        assert {p.parent.name for p in (target / "skills").glob("*/SKILL.md")} == {
            "daily-review", "exploratory-research", "research-audit", "research-report"
        }
        assert preset["config"]["id"] == "quantpact-r28"
        persona, skill_tool = preset["config"]["plugins"]
        assert persona["config"]["includeRuntimeContext"] is False
        assert "开始验收" in persona["config"]["prefix"]
        assert skill_tool["name"] == "@deepseek-ai/dsh-tool-skill"
        for path in target.rglob("*"):
            if path.is_file():
                content = path.read_text()
                if path == patch:
                    content = json.dumps(yaml.safe_load(content), ensure_ascii=False)
                content = content.replace(cfg["command"], "").replace(str(target), "")
                assert "/Users/" not in content
                assert "quantpact-dev/" not in content
        original = patch.read_bytes()
        with pytest.raises(FileExistsError):
            builder.build_bundle(target, "legacy")
        assert patch.read_bytes() == original


def test_daily_separate_preset_and_compiled_clients(tmp_path):
    target = builder.build_bundle(tmp_path / "daily", "daily")
    manifest = json.loads((target / "package.json").read_text())
    assert manifest["name"] != "@local/quantpact"
    preset, service = yaml.safe_load((target / manifest["dsh"]["bundle"]["patch"]).read_text())[0]["insert"]
    assert service["name"] == manifest["name"] == "@local/quantpact-daily"
    assert preset["config"]["id"] == "quantpact-daily"
    parts = {entry["id"]: entry["config"] for entry in preset["config"]["plugins"]}
    assert set(parts) == {"persona", "optional-working-directory-context", "tool-registry-native", "quantpact-mcp"}
    assert parts["optional-working-directory-context"]["required"] is False
    assert parts["persona"]["includeRuntimeContext"] is False
    assert "今天的稿子" in parts["persona"]["prefix"]
    assert "quantpact-daily" in parts["persona"]["prefix"]
    assert "historical_net" in parts["persona"]["prefix"]
    assert set(parts["tool-registry-native"]["allow"]) == {
        f"mcp__qpdaily__daily_{suffix}" for suffix in "open status evidence submit view edit cancel research meeting".split()
    }
    entry = parts["quantpact-mcp"]
    assert entry["serverName"] == "qpdaily" and entry["args"] == ["mcp", "--daily"]
    assert entry["toolCallTimeoutMs"] == 90000
    assert "--daily" in subprocess.check_output([entry["command"], "mcp", "--help"], text=True)
    assert [skill.parent.name for skill in (target / "skills").glob("*/SKILL.md")] == ["daily-article"]
    assert manifest["dsh"]["client"]["platform"] == "web"
    for key in (".", "./client", "./typert"):
        subprocess.run(["node", "--check", target / manifest["exports"][key]], check=True)
    browser = (target / "client.js").read_text()
    assert "conversation.chat.markdown.fence" in browser and "settings.section" in browser
    assert "/Users/" not in browser and "node:child_process" not in browser
    assert "innerHTML" not in browser and "dangerouslySetInnerHTML" not in browser
    assert "QUANTPACT_DAILY_ROOT" not in browser
    assert "daily-article" not in (target / "index.js").read_text()


def test_reject_unknown_mode(tmp_path):
    with pytest.raises(ValueError):
        builder.build_bundle(tmp_path / "typo", "daliy")
    assert not (tmp_path / "typo").exists()


def test_daily_bundle_metadata_and_alias(tmp_path):
    target = tmp_path / "installed"
    command = [sys.executable, builder.__file__, target, "--mode", "daily", "--daily-account"]
    for alias in ("synthetic", "../invalid"):
        assert subprocess.run([*command, alias], capture_output=True).returncode
        assert not target.exists()
    subprocess.run([*command, "sample"], check=True)
    preset, host = yaml.safe_load((target / "cordis.patch.yml").read_text())[0]["insert"]
    assert host["config"]["account"] == "sample"
    assert host["config"]["python"] == sys.executable
    assert preset["config"]["plugins"][-1]["config"]["env"]["QUANTPACT_DAILY_ACCOUNT"] == "sample"
    for locale in ("zh", "zh-CN", "en"):
        meta = json.loads((target / "locale" / (locale + ".json")).read_text())["meta"]
        assert "每日图文" in meta["title"] or "Daily" in meta["title"]
        assert "今天的稿子" in (target / meta["detail"]).read_text()


def test_pair_rejects_partial_duplicate_and_mixed_registrations(tmp_path, monkeypatch):
    from tools import dsh_pair

    monkeypatch.setattr(sys, "prefix", str(tmp_path / ".venv"))
    profile = tmp_path / "desktop"
    names = list(dsh_pair.BUNDLES)
    deps = {}
    for name, (folder, _) in dsh_pair.BUNDLES.items():
        target = tmp_path / folder
        target.mkdir()
        link = profile / "node_modules" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)
        deps[name] = "link:" + str(target)

    def write(bundles):
        settings = dict(dependencies=deps, dsh=dict(profile=dict(bundles=bundles)))
        (profile / "package.json").write_text(json.dumps(settings))

    write(names)
    dsh_pair.verify_profile(profile)
    for bundles in (names[:1], names + names[:1]):
        write(bundles)
        with pytest.raises(ValueError, match="注册不一致"):
            dsh_pair.verify_profile(profile)
    write(names)
    link = profile / "node_modules" / names[0]
    link.unlink()
    link.symlink_to(tmp_path / "plugin", target_is_directory=True)
    with pytest.raises(ValueError, match="注册不一致"):
        dsh_pair.verify_profile(profile)
