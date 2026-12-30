"""Collect first attempts, never repairing or substituting a failed draft."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def meeting():
    import PIL
    import quantpact

    if Path(quantpact.__file__).resolve().parent != Path.cwd() / "src/quantpact":
        raise RuntimeError("checkout mismatch")
    if sys.version.split()[0] != "3.13.12" or PIL.__version__ != "12.3.0":
        raise RuntimeError("runtime mismatch")
    sys.path.insert(0, str(Path.cwd()))
    from evaluations.r32.meeting import client_for

    data, key, layout = json.load(sys.stdin)
    post = client_for(Path.home() / "market", data)
    initial = post()
    card = next(c for c in initial["cards"] if c["key"] == key)
    result = post(
        stamp=initial["stamp"], action="写", key=key, layout=dict(claim=card["claims"][0], **layout)
    )
    if not result["synthetic"] or result["publishable"] or result["state"] != "写":
        raise RuntimeError("未生成隔离合成稿")
    trace = result["trace"]
    print(
        json.dumps(
            dict(
                batch=trace["batch"],
                trace=trace,
                article=result["article"],
                html=result["html"],
                charts=len(trace["plots"]),
                claim=result["claim"],
            )
        )
    )


def run(out, control, *, recheck=False):
    from evaluations.r31.replay import git
    from .cases import HERE, digest, plan, sample

    spec = plan()
    if spec != json.loads((HERE / "plan.json").read_text()):
        raise ValueError("冻结约定不符")
    repos = dict(base=control, candidate=HERE.parents[2])
    if recheck:
        spec["candidate"] = git(repos["candidate"], "rev-parse", "HEAD")
    legacy = HERE.parents[1] / "r31/replay.py"
    for side, repo in repos.items():
        paths = ["src", "uv.lock", "pyproject.toml"]
        git(repo, "diff", "--exit-code", spec[side], "--", *paths)
        if git(repo, "status", "--porcelain", "--", *paths):
            raise ValueError("工作区不干净")
        (repo / "var").mkdir(exist_ok=True)
    out.mkdir(mode=0o700)
    for key, t in spec["cases"].items():
        data = sample(t["route"], t["rows"], key == "T19")
        if digest(data) != t["input"] or max(data["days"]) != t["day"]:
            raise ValueError(key)
        for side, repo in repos.items():
            script, args = legacy, [data, t["topic"]]
            if side == "candidate" and t["plots"]:
                layout = dict(charts=len(t["slots"]), **{k: t[k] for k in ("tone", "lead", "length")})
                script, args = Path(__file__).resolve(), [data, t["route"], layout]
            with TemporaryDirectory(dir=repo / "var") as home:
                env = dict(
                    HOME=home,
                    TMPDIR=home,
                    PATH="/usr/bin:/bin",
                    PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
                    QUANTPACT_MEETING_REHEARSAL="1",
                )
                start = time.monotonic()
                try:
                    proc = subprocess.run(
                        [repo / ".venv/bin/python", "-I", script, "worker"],
                        cwd=repo,
                        env=env,
                        input=json.dumps(args),
                        text=True,
                        capture_output=True,
                        timeout=spec["budget"],
                    )
                    result = (
                        json.loads(proc.stdout)
                        if not proc.returncode
                        else dict(error=proc.stderr or f"exit {proc.returncode}")
                    )
                except (subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
                    result = dict(error=str(exc))
                result.update(seconds=round(time.monotonic() - start, 3), source=spec[side], input=t["input"])
                with (out / f"{key}-{side}.json").open("x") as f:
                    json.dump(result, f, ensure_ascii=False)
                print(key, side, "失败" if "error" in result else "已留存", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        meeting()
    else:
        os.umask(0o077)
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument("out", type=Path)
        parser.add_argument("control", type=Path)
        parser.add_argument("--recheck", action="store_true", help="按已提交的新候选复跑，不得替代冻结首轮")
        args = parser.parse_args()
        run(args.out.resolve(), args.control.resolve(), recheck=args.recheck)
