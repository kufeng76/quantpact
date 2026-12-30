"""Local Docker transport. No workspace mounts, remote daemon or host execution."""
import asyncio
from contextlib import suppress
import json
import re
import shutil
import uuid

from .research_api import ResearchError

DOCKER = shutil.which("docker")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
NAME = re.compile(r"qp-r28-[0-9a-f]{32}")
LIMIT = 8192
METRICS = frozenset("""
    n events observed rises falls flat up down first last min max mean median total
    change value pairs missing increased decreased unchanged eligible excluded
    ratio count std correlation slope p_value lower upper
""".split())


def _unique(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError
    return result


def checked_output(body, dates):
    try:
        if len(body) > LIMIT:
            raise ValueError
        obj = json.loads(body.decode("utf8"), object_pairs_hook=_unique)
        if type(obj) is not dict or set(obj) - {"metrics", "dates"}:
            raise ValueError
        values, days = obj["metrics"], obj.get("dates", [])
        if not isinstance(values, dict) or not values or not values.keys() <= METRICS:
            raise ValueError
        if any(type(v) not in (int, float) or not abs(v) <= 10**15 for v in values.values()):
            raise ValueError
        if not isinstance(days, list) or len(set(days)) != len(days) or not set(days) <= set(dates):
            raise ValueError
        return obj
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ResearchError("OUTPUT_REJECTED") from None


async def _read(stream):
    body = bytearray()
    while chunk := await stream.read(LIMIT + 1):
        body.extend(chunk)
        if len(body) > LIMIT:
            raise ResearchError("OUTPUT_REJECTED")
    return bytes(body)


async def _cli(*args, payload=None):
    if not DOCKER:
        raise ResearchError("RUNNER_UNAVAILABLE")
    try:
        proc = await asyncio.create_subprocess_exec(
            DOCKER, "--host=unix:///var/run/docker.sock", *args,
            env={"HOME": "/nonexistent", "PATH": "/usr/bin:/bin"},
            stdin=asyncio.subprocess.PIPE if payload else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=LIMIT,
        )
    except OSError:
        raise ResearchError("RUNNER_UNAVAILABLE") from None

    async def feed():
        if payload:
            with suppress(BrokenPipeError, ConnectionResetError):
                proc.stdin.write(payload)
                await proc.stdin.drain()
                proc.stdin.close()

    jobs = [asyncio.create_task(c) for c in (feed(), _read(proc.stdout), _read(proc.stderr))]
    try:
        _, out, err = await asyncio.gather(*jobs)
        return await proc.wait(), out, err
    finally:
        for task in jobs:
            task.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()


async def cleanup(name):
    """Only reclaim containers with both our generated name and matching label."""
    if not NAME.fullmatch(name):
        raise ResearchError("CLEANUP_FAILED")
    try:
        async with asyncio.timeout(8):
            status, ids, _ = await _cli("ps", "-aq", "--no-trunc", "--filter", "name=^/"+name+"$",
                                        "--filter", "label=quantpact.research="+name)
            if not status and not ids.strip():
                return
            if not status and re.fullmatch(rb"[a-f0-9]{64}", ids.strip()):
                status, _, _ = await _cli("rm", "-f", ids.strip().decode())
                if not status:
                    return
    except (TimeoutError, ResearchError):
        pass
    raise ResearchError("CLEANUP_FAILED")


async def image_environment(image):
    if not IMAGE.fullmatch(image):
        raise ResearchError("RUNNER_UNAVAILABLE")
    status, out, _ = await _cli("image", "inspect", "--format", "{{json .Config.Labels}}", image)
    if status:
        raise ResearchError("RUNNER_UNAVAILABLE")
    try:
        labels = json.loads(out)
        if labels["quantpact.seed"] != "28":
            raise ValueError
        libraries = dict(item.split("==") for item in labels["quantpact.libraries"].split(","))
        runtime = dict(seed=28, libraries=libraries, python="3.13")
        if "quantpact.sdk" in labels:
            runtime["sdk"] = labels["quantpact.sdk"]
        return runtime
    except (KeyError, TypeError, ValueError):
        raise ResearchError("ENVIRONMENT_UNAVAILABLE") from None


async def execute(image, snapshot, code, limit_seconds, *, name=None, environment=None):
    body = await _isolated(image, snapshot["rows"], code, limit_seconds, name=name, environment=environment)
    return checked_output(body, snapshot["manifest"]["dates"])


async def _isolated(image, rows, code, limit_seconds, *, name=None, environment=None):
    """Private transport. Callers must use their own closed output contract."""
    name = name or "qp-r28-" + uuid.uuid4().hex
    if not IMAGE.fullmatch(image) or not NAME.fullmatch(name) or not DOCKER:
        raise ResearchError("RUNNER_UNAVAILABLE")
    if not 0 < limit_seconds <= 60:
        raise ResearchError("BUDGET_EXHAUSTED")
    payload = json.dumps(dict(rows=rows, code=code), separators=(",", ":")).encode()
    created = False
    try:
        async with asyncio.timeout(limit_seconds):
            runtime = await image_environment(image)
            if environment is not None:
                environment.update(runtime)
            status, _, _ = await _cli(
                "create", "-i", "--pull=never", "--name", name, "--label", "quantpact.research="+name,
                "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--pids-limit=64", "--cpus=2", "--memory=2g", "--memory-swap=2g", "--ipc=none",
                "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
                "--user=65534:65534", "--log-driver=none", image,
            )
            if status:
                raise ResearchError("RUNNER_UNAVAILABLE")
            created = True
            status, body, err = await _cli("start", "-ai", name, payload=payload)
            if status == 31:
                raise ResearchError("PROGRAM_FAILED")
            if status == 32 or err:
                raise ResearchError("OUTPUT_REJECTED")
            if status:
                raise ResearchError("PROGRAM_FAILED")
            return body
    except asyncio.CancelledError:
        created = True  # create may already have reached the daemon
        raise
    except TimeoutError:
        created = True
        raise ResearchError("TIME_LIMIT") from None
    finally:
        if created:
            await asyncio.shield(cleanup(name))
