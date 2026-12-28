import json
import os
import runpy
import subprocess
from pathlib import Path
from shutil import copytree

import pytest


@pytest.fixture
def offline_uv(tmp_path):
    """Resolve uv locations before isolating HOME, including for a plain uv run."""
    def directory(name):
        return subprocess.check_output(["uv", name, "dir"], text=True).strip()

    env = dict(PATH=os.environ["PATH"], UV_CACHE_DIR=directory("cache"),
               UV_PYTHON_INSTALL_DIR=directory("python"), UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never",
               LANG="en_US.UTF-8", PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    for name in ("HOME", "DSH_HOME", "TMPDIR"):
        (tmp_path / name).mkdir(mode=0o700)
        env[name] = str(tmp_path / name)
    return env


@pytest.fixture
def sample(tmp_path):
    return copytree(Path(__file__).parents[1] / "examples/synthetic", tmp_path / "input")


@pytest.fixture(autouse=True)
def isolate_llm_config(monkeypatch, tmp_path):
    # Test runs must never inherit an operator's opt-in to a paid endpoint.
    monkeypatch.delenv("QUANTPACT_LLM_CONFIG", raising=False)
    monkeypatch.setattr("quantpact.model_settings.SETTINGS", tmp_path / "models" / "settings.json")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    from quality_support import MODEL

    from evaluations.r29 import quality

    root = tmp_path / "code/quantpact-dev/round-29/quantpact"
    for key in ("HOME", "TMPDIR", "DSH_HOME"):
        folder = root / "var" / key
        folder.mkdir(parents=True)
        monkeypatch.setenv(key, str(folder))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")
    host = root / "var/q29e/host.json"
    host.parent.mkdir()
    host.write_text(json.dumps(dict(model=MODEL, version="0.3.0-rc.6")))
    monkeypatch.chdir(root)
    monkeypatch.setattr(quality, "ROOT", root)
    monkeypatch.setattr(quality, "head", lambda: "1" * 40)
    return root / "var/r29-eval/sample/host"


@pytest.fixture
def base(tmp_path, monkeypatch):
    from daily_support import authorized_market

    return authorized_market(tmp_path, monkeypatch)


@pytest.fixture
def ready(tmp_path, monkeypatch):
    from approval_support import ready_draft

    return ready_draft(tmp_path, monkeypatch)


@pytest.fixture(scope="module")
def corpus():
    return runpy.run_path(str(Path(__file__).resolve().parents[1] / "evaluations/r29/regression/corpus.py"))
