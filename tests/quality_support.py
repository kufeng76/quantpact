"""Offline host harness shared by evaluation, review and repair tests."""

import json
import socket
from concurrent.futures import ThreadPoolExecutor

MODEL = "deepseek-account:deepseek-flash"
COMMON = ["--run", "sample", "--model", MODEL]


def dispatch(reply, *ids, args=COMMON):
    from evaluations.r29 import quality

    requests = []
    reader, writer = socket.socketpair()

    def respond():
        with writer, writer.makefile("rb") as stream:
            while True:
                try:
                    line = stream.readline()
                except ConnectionResetError:
                    # On Linux, closing with an unread late reply reports reset instead of EOF.
                    return
                if not line:
                    return
                request = json.loads(line)
                requests.append(request)
                response = reply(request)
                if isinstance(response, bytes):
                    writer.sendall(response)
                    return
                writer.sendall(json.dumps(response).encode() + b"\n")

    flags = [item for key in ids for item in ("--id", key)]
    with ThreadPoolExecutor() as pool:
        future = pool.submit(respond)
        with reader:
            status = quality.main([*args, "--dispatch-fd", str(reader.fileno()), *flags])
        future.result(timeout=2)
    return status, requests


def scripted(request):
    from evaluations.r29 import run

    payload = run.script(request["stage"], request["prompt"], "volume_breadth")
    return dict(model=MODEL, id=request["id"], text=json.dumps(payload), usage=dict(input=11, output=42))
