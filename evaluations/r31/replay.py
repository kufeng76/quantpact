"""Run the same isolated, offline workbench request against two checkout environments."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def worker():
    import PIL
    import quantpact
    from quantpact import market, publication, research_context, studio, studio_document

    if Path(quantpact.__file__).resolve().parent != Path.cwd() / "src/quantpact":
        raise RuntimeError("checkout mismatch")
    if sys.version.split()[0] != "3.13.12" or PIL.__version__ != "12.3.0":
        raise RuntimeError("runtime mismatch")
    payload, topic = json.load(sys.stdin)
    root = Path.home() / "sample"
    root.mkdir(mode=0o700)
    batch = market.publish(root, payload)
    day = max(payload["days"])
    summary, item = research_context.context(
        root, dict(day=day, digest=batch["digest"], topic=topic, format="issue15")
    )
    seed = studio_document.basis(summary, item, {})
    proof = studio_document.render(seed["doc"], seed, day)
    images = studio.images_for(proof["doc"])
    html = publication.html(proof["doc"], images)
    print(
        json.dumps(
            dict(
                batch=batch["digest"],
                html=html,
                pending=proof["pending"],
                warning=seed["warning"],
                refs=proof["used"],
                audit=proof["audit"],
                charts=len(images),
            ),
            default=str,
        )
    )


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def run(output, control):
    from .scenarios import HERE, digest, plan, sample

    protocol = json.loads((HERE / "plan.json").read_text())
    if protocol != plan():
        raise ValueError("输入或验收约定与冻结文件不一致")
    candidate = HERE.parents[1]
    repos = {"base": control, "candidate": candidate}
    for side, repo in repos.items():
        (repo / "var").mkdir(exist_ok=True)
        git(repo, "diff", "--exit-code", protocol[side], "--", "src", "pyproject.toml", "uv.lock")
        if git(repo, "status", "--porcelain", "--", "src", "pyproject.toml", "uv.lock"):
            raise ValueError("源码工作区不干净")
        if hashlib.sha256((repo / "uv.lock").read_bytes()).hexdigest() != (
            "3e31b8352ef6d803f318207406097763ee38c146997333ac7c6b7240bb39fda5"
        ):
            raise ValueError("锁文件不匹配")
    output.mkdir(mode=0o700)
    for key, task in protocol["cases"].items():
        data = sample(key)
        if digest(data) != task["input"]:
            raise ValueError(key)
        for side, repo in repos.items():
            with tempfile.TemporaryDirectory(dir=repo / "var") as work:
                env = dict(
                    HOME=work,
                    TMPDIR=work,
                    PATH="/usr/bin:/bin",
                    PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
                )
                start = time.monotonic()
                try:
                    proc = subprocess.run(
                        [repo / ".venv/bin/python", "-I", Path(__file__).resolve(), "worker"],
                        cwd=repo,
                        env=env,
                        text=True,
                        timeout=protocol["budget"],
                        capture_output=True,
                        input=json.dumps([data, task["topic"]]),
                    )
                    if proc.returncode:
                        result = dict(error=proc.stderr.strip().splitlines()[-1][:300])
                    else:
                        result = json.loads(proc.stdout)
                except subprocess.TimeoutExpired:
                    result = dict(error="超过单稿时限")
                result.update(
                    seconds=round(time.monotonic() - start, 3), source=protocol[side], input=task["input"]
                )
                (output / f"{key}-{side}.json").write_text(json.dumps(result, ensure_ascii=False))
                print(key, side, result.get("error") or result["pending"] or "OK", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        worker()
    else:
        os.umask(0o077)
        run(*[Path(p).resolve() for p in sys.argv[1:]])
