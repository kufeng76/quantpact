"""Run a local, disposable writing trial. No production writes or provider routes."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def trial(source, folder):
    from quantpact import quotes, market
    from quantpact.local_io import _write_json
    from fastapi.responses import Response

    root = folder / "market"
    root.mkdir(parents=True, mode=0o700)
    _write_json(root / "latest.json", market.load(source))
    app = quotes.create_app(None, watch_root=folder / "watch", market_root=root)

    @app.middleware("http")
    async def allowed(request, next_handler):
        path = request.url.path
        if request.method == "GET" and (
            path.startswith("/static/") or path == "/" and not request.query_params.get("pool")
        ):
            return await next_handler(request)
        if request.method == "POST" and path in {
            "/api/market/" + p for p in ("restore", "save", "preview", "feature-options")
        }:
            return await next_handler(request)
        return Response("仅限隔离试写", 403)

    return app


def trial_source(version):
    expected = {"13": "lead_article", "14": "cross_article"}[version]
    folder = (
        Path(__file__).resolve().parents[1]
        / f".superpowers/sdd/2026-12-22-quantpact-round-{int(version) + 1}/start/src"
    )
    if (
        not (folder / f"quantpact/{expected}.py").is_file()
        or (folder / "quantpact/history_article.py").exists()
    ):
        raise SystemExit(f"第{version}轮快照缺失或版本不符")
    return folder


if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("version", choices=["13", "14"])
    version = p.parse_args().version
    sys.path.insert(0, str(trial_source(version)))
    from quantpact import market

    with TemporaryDirectory() as d:
        uvicorn.run(
            trial(market.ROOT.parent / "editorial-review-14", Path(d)),
            host="127.0.0.1",
            port=18900 + int(version),
            access_log=False,
        )
