from pathlib import Path
import runpy
import pytest


@pytest.fixture
def gate():
    return runpy.run_path(str(Path(__file__).parents[1] / "tools/benchmark_r19.py"))


@pytest.mark.parametrize(
    "fault",
    [
        "missing_sample",
        "duplicate_run",
        "wrong_tree",
        "wrong_digest",
        "mixed_probe_mode",
        "invalid_duration",
        "first_request_failed",
        "archive_mismatch",
        "invalid_aggregate",
    ],
)
def test_bad_evidence(gate, fault):
    rows = [dict(index=i, wait=0.1, hold=42, archive=True, status=200) for i in range(30)]
    info = dict(source="a", commit="b", python="3.13.12", lock="c", machine="mac", path="p")
    locked = dict(info, mode="locks", digest="input", samples=rows)
    replay = dict(info, digest="input")
    if fault == "missing_sample":
        rows.pop()
    if fault == "duplicate_run":
        rows[-1]["index"] = 0
    if fault == "wrong_tree":
        locked["source"] = "z"
    if fault == "wrong_digest":
        locked["digest"] = "wrong"
    if fault == "mixed_probe_mode":
        locked["mode"] = "total"
    if fault == "invalid_duration":
        rows[0]["hold"] = float("nan")
    if fault == "first_request_failed":
        rows[0]["status"] = 409
    if fault == "archive_mismatch":
        rows[0]["archive"] = False
    with pytest.raises(ValueError):
        if fault == "invalid_aggregate":
            gate["times"](dict(ms=[1] * 20, p50=1, p95=2), 20)
        else:
            gate["locks"](locked, replay)


def test_concurrency_matches_tested_build(gate):
    info = {k: "version" for k in gate["META"]}
    gate["same_build"](dict(info), info)
    with pytest.raises(ValueError):
        gate["same_build"](dict(info, commit="different"), info)


def test_probe_never_reads_sibling_repository(gate, tmp_path, monkeypatch):
    from types import SimpleNamespace
    import subprocess

    monkeypatch.chdir(tmp_path)
    src = tmp_path / "src/quantpact"
    src.mkdir(parents=True)
    module = src / "market.py"
    module.touch()
    (tmp_path / "uv.lock").touch()
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(["git", "add", "src", "uv.lock"], check=True)
    subprocess.run(["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test",
                    "commit", "-qm", "fixture"], check=True)
    assert gate["metadata"](SimpleNamespace(__file__=module))["commit"]
