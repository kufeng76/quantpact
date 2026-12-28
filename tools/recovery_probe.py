"""Loopback-only check against disposable state, never the live app."""

import json
from pathlib import Path
import socket
import sys
from threading import Thread
import time
import httpx
import uvicorn
from quantpact import quotes, market, drafts, followup, checkpoints, watchlist


def probe(data):
    root = data / "market"
    from quantpact import studio_store
    studio_store.verify(root)
    batch = market.load(root)
    if not batch or market.analyze(batch)["day"] != max(batch["days"]):
        raise ValueError
    followup.frozen_manifest(root, batch)
    watchlist.read(data / "watchlist")
    for point in (root/"checkpoints").glob("*/*.json"):
        checkpoints.read_checkpoint(root,point.stem)
    for path in (root / "drafts").glob("*/*.json"):
        row = drafts.read(path)
        if drafts.edits({**row, **row["edits"]}) != row["edits"]:
            raise ValueError
    for path in (root / "revisions").glob("*.json"):
        previous = json.loads(path.read_bytes())
        market.analyze(previous)
    for archive in (root / "editions").glob("*.json"):
        json.loads(archive.read_bytes())
    app = quotes.create_app(None, watch_root=data / "watchlist", market_root=root)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                time.sleep(0.01)
            with httpx.Client(
                base_url="http://127.0.0.1:" + str(sock.getsockname()[1]),
                trust_env=False,
                timeout=30,
            ) as client:
                html = client.get("/").raise_for_status().text
                if batch["digest"] not in html:
                    raise ValueError
                client.get("/?pool=watch").raise_for_status()
        finally:
            server.should_exit = True
            thread.join(10)


if __name__ == "__main__":
    probe(Path(sys.argv[1]))
