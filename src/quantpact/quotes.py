"""Daily observations for a fixed sample or personal watchlist."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from .common import ZONE, checksum, verified_record
from .local_io import BASKET, HOME, _write_json, private_bytes, refresh_lock
from .providers.pro import ProviderError
from .quote_data import fetch, validate_cache
from .quote_data import normalize as normalize

QUOTES = HOME.parent / "daily-view"


def counts(rows):
    delta = [Decimal(close) - Decimal(ref) for _, close, ref in rows]
    return [len(rows), sum(v > 0 for v in delta), sum(v < 0 for v in delta), delta.count(0)]


def capture(client, root=QUOTES):
    now = datetime.now(ZONE)
    with refresh_lock(root):
        record = fetch(client, BASKET, now.date() - timedelta(days=1), now)
        _write_json(root / "quotes.json", dict(record, digest=checksum(record)))
        return record


def load(root=QUOTES):
    """Revalidate local daily data independently of scheduled updates."""
    try:
        path = root / "quotes.json"
        data = verified_record(private_bytes(path))
        start, end = date.fromisoformat(data["start"]), date.fromisoformat(data["end"])
        fetched = datetime.fromisoformat(data["fetched"])
        if not fetched.tzinfo or end >= datetime.now(ZONE).date():
            raise ValueError
        validate_cache(data, BASKET, start, end)
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        raise ProviderError("真实日线缓存缺失或未通过检查，请重新采集") from None


def create_app(record, *, watch_root=None, market_root=None):
    from pathlib import Path
    from secrets import token_urlsafe

    from fastapi import FastAPI, HTTPException, Request
    from fastapi.staticfiles import StaticFiles
    from fastapi.templating import Jinja2Templates
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    from . import stock_names
    from . import watchlist as wl
    from .schedule import AGENT

    base = Path(__file__).parent
    templates = Jinja2Templates(directory=base / "templates")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=base / "static"))
    sample = record
    token = token_urlsafe(32)
    app_version = token_urlsafe(12)
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}

    def authorize(request):
        origin = str(request.base_url).rstrip("/")
        if request.headers.get("x-quantpact") != token or request.headers.get("origin", origin) != origin:
            raise HTTPException(403, "页面已失效，请重新打开")

    from fastapi.responses import JSONResponse

    from . import update_health

    update_health.reconcile(market_root, watch_root)

    @app.post("/api/update/health")
    def health(request: Request):
        authorize(request)
        return JSONResponse(
            update_health.inspect_health(market_root, watch_root, now=datetime.now(ZONE)), headers=headers
        )

    def page_version(state):
        return checksum([state, app_version])

    if watch_root is not None:
        _mount_watchlist(app, watch_root, sample, authorize, page_version, headers)

    if market_root is not None:
        from .research import mount

        mount(app, market_root, templates, token, authorize, headers)

    @app.get("/")
    def view(request: Request, day: date | None = None, window: int = 20, pool: str | None = None):
        if pool is None and market_root is not None:
            return app.state.research(request, day)
        pool = pool or "watch"
        if window not in (5, 10, 20):
            raise HTTPException(422, "请选择 5、10 或 20 个日期")
        if pool not in ("watch", "sample"):
            raise HTTPException(422, "未知股票池")
        state = wl.read(watch_root) if watch_root is not None else None
        personal = bool(state and pool == "watch")
        record = state["record"] if personal else sample
        names = stock_names.load(watch_root) if state else stock_names.load()
        watch_names = {code: names[code] for code in state["codes"] if code in names} if state else {}
        context = dict(
            state=state,
            personal=personal,
            pool=pool,
            window=window,
            unified=market_root is not None,
            names=names,
            watch_names=watch_names,
            token=token,
            version=page_version(state),
            installed=AGENT.is_file(),
        )
        if record:
            context.update(_quote_details(record, day, window))
        return templates.TemplateResponse(request, "quotes.html", context, headers=headers)

    return app


def _mount_watchlist(app, watch_root, sample, authorize, page_version, headers):
    from fastapi import HTTPException, Request
    from fastapi.responses import JSONResponse

    from . import stock_names
    from . import watchlist as wl

    @app.get("/api/stock-names")
    def directory():
        return stock_names.load(watch_root)

    @app.get("/api/stock-directory")
    def stock_directory():
        return stock_names.directory(watch_root)

    @app.get("/api/watchlist/version")
    def version():
        return JSONResponse({"version": page_version(wl.read(watch_root))}, headers=headers)

    @app.post("/api/watchlist")
    def edit(request: Request, body: dict):
        authorize(request)
        try:
            if (
                not isinstance(body.get("revision"), str)
                or not isinstance(body.get("codes"), str)
                or len(body["codes"]) > 4096
                or not isinstance(body.get("automatic"), bool)
            ):
                raise HTTPException(422, "请核对名单与更新设置")
            state = wl.save(
                watch_root,
                wl.parse(body["codes"]),
                body["revision"],
                automatic=body["automatic"],
                sample=sample,
            )
            return dict(
                size=len(state["codes"]),
                revision=state["revision"],
                needs_refresh=bool(state["codes"] and not state["record"]),
            )
        except ProviderError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post("/api/watchlist/refresh")
    def refresh(request: Request, body: dict):
        authorize(request)
        try:
            if not isinstance(body.get("revision"), str):
                raise HTTPException(422, "请刷新页面")
            from time import monotonic

            from . import observations

            started = monotonic()
            state = wl.update(watch_root, revision=body["revision"])
            outcome = "superseded" if state["revision"] != body["revision"] else state["status"]
            observations.emit(
                "manual_watch",
                outcome if outcome in observations.RESULTS else "skipped",
                ms=round((monotonic() - started) * 1000),
                target_day=state.get("target_day"),
                actual_day=max(state["record"]["days"]) if state.get("record") else None,
            )
            if state["revision"] != body["revision"]:
                return JSONResponse(
                    {"code": "SUPERSEDED", "detail": "名单已修改，请核对新名单。"}, status_code=409
                )
            return dict(status=state["status"], missing_days=state.get("missing_days", []))
        except ProviderError as exc:
            raise HTTPException(409, str(exc)) from None


def _quote_details(record, day, window):
    from fastapi import HTTPException

    days = sorted(record["days"])
    summaries = {key: counts(values) for key, values in record["days"].items()}
    selected = day.isoformat() if day else days[-1]
    if selected not in summaries:
        raise HTTPException(404, "本批次没有该日数据")
    i = days.index(selected)
    history = [
        dict(day=d, counts=summaries[d], advance=summaries[d][1] * 100 / summaries[d][0])
        for d in days[max(0, i - window + 1) : i + 1]
    ]
    stocks = []
    for code, close, ref in record["days"][selected]:
        price, prior = Decimal(close), Decimal(ref)
        stocks.append((code, price, prior, (price - prior) * 100 / prior))
    return dict(
        days=days,
        day=selected,
        history=history,
        index=i,
        prior=summaries[days[i - 1]] if i else None,
        totals=summaries[selected],
        stocks=sorted(stocks, key=lambda row: -row[-1]),
        fetched=datetime.fromisoformat(record["fetched"]).astimezone(ZONE).strftime("%Y-%m-%d %H:%M"),
        stale=record["end"] < (datetime.now(ZONE).date() - timedelta(days=1)).isoformat(),
    )
