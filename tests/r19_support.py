"""Deterministic interprocess barriers. Only synthetic timings leave the test directory."""

from contextlib import contextmanager
from multiprocessing import get_context
import json
import os
from pathlib import Path
import time


from functools import cache
import runpy


@cache
def build():
    from quantpact import market

    tools = Path(__file__).resolve().parents[1] / "tools"
    return runpy.run_path(str(tools / "benchmark_r19.py"))["metadata"](market)


def emit(name, index, **record):
    if folder := os.getenv("R19_EVIDENCE"):
        dest = Path(folder)
        dest.mkdir(parents=True, exist_ok=True)
        with (dest / f"{name}-{index}.json").open("x") as stream:
            json.dump(
                dict(
                    name=name, index=index, build=build(), run_id=os.environ["R19_RUN_ID"], **record
                ),
                stream,
            )


def receive(pipe):
    assert pipe.poll(30), "barrier timeout"
    return pipe.recv()


def worker(pipe, operation):
    def pause():
        pipe.send("entered")
        assert receive(pipe) == "continue"

    while (request := pipe.recv()) is not None:
        pipe.send(operation(pause, *request))


@contextmanager
def process(operation):
    ctx = get_context("spawn")
    pipe, other = ctx.Pipe()
    child = ctx.Process(target=worker, args=(other, operation))
    child.start()
    other.close()
    try:
        yield pipe, child
        if child.is_alive():
            pipe.send(None)
            child.join(10)
            assert child.exitcode == 0
    finally:
        if child.is_alive():
            child.kill()
        child.join()
        pipe.close()


def enter(pipe, *args):
    pipe.send(args)
    assert receive(pipe) == "entered"
    return time.monotonic_ns()


def release(pipe):
    stamp = time.monotonic_ns()
    pipe.send("continue")
    return stamp, receive(pipe)
