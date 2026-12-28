"""Build from the sdist, install only the resulting wheel, and run away from the checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def test_clean_install_from_sdist(tmp_path):
    env = {k: os.environ[k] for k in ("PATH", "UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR") if k in os.environ}
    home = tmp_path / "home"
    home.mkdir()
    venv = tmp_path / "clean"
    env.update(HOME=str(home), UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", UV_PROJECT_ENVIRONMENT=str(venv))

    def run(*cmd, cwd=tmp_path):
        return subprocess.check_output(cmd, text=True, cwd=cwd, env=env, timeout=120)

    # uv's default two-step build makes the wheel from the freshly built sdist.
    run("uv", "build", "--python", sys.executable, "--out-dir", tmp_path, cwd=ROOT)
    archive, = tmp_path.glob("*.tar.gz")
    wheel, = tmp_path.glob("*.whl")
    files = run("git", "ls-files", "src/quantpact", "examples/daily", cwd=ROOT).splitlines()
    with tarfile.open(archive) as source:
        names = {entry.name.split("/", 1)[1] for entry in source if entry.isfile()}
        names.discard(".gitignore")  # Hatchling may include the VCS ignore rules.
        assert names == set(files) | {"PKG-INFO", "pyproject.toml", "uv.lock", "LICENSE", "README.md", "README.en.md"}
        assert not any(entry.issym() or entry.islnk() for entry in source)
    with ZipFile(wheel) as package:
        expected = {f.removeprefix("src/").replace("examples/", "quantpact/assets/"): ROOT / f for f in files}
        assert {n for n in package.namelist() if ".dist-info/" not in n} == expected.keys()
        for name, path in expected.items():
            assert package.read(name) == path.read_bytes(), name
        license_file, = [n for n in package.namelist() if n.endswith("/licenses/LICENSE")]
        assert package.read(license_file) == (ROOT / "LICENSE").read_bytes()

    run("uv", "sync", "--locked", "--python", sys.executable, "--no-dev", "--no-install-project", cwd=ROOT)
    python = venv / "bin/python"
    run("uv", "pip", "install", "--python", python, "--no-deps", wheel)
    run("uv", "pip", "check", "--python", python)
    cli = venv / "bin/quantpact"
    assert "quotes" in run(cli, "--help")
    day = ("daily", "--day", "2026-12-16")
    bundled = json.loads(run(cli, *day))
    assert bundled["counts"]["up_count"] == 2
    assert bundled == json.loads(run(cli, *day, "--root", ROOT / "examples/daily"))
