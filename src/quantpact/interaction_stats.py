"""Measure completed requests outside business locks. Browser reports are untrusted."""

from functools import wraps
from time import monotonic
import json
from fastapi import HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from . import observations as stats
from .local_io import LockBusy


def elapsed(start):
    return round((monotonic() - start) * 1000)


def measured(kind):
    def wrap(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            start = monotonic()
            result = "failed"
            protection = None
            try:
                reply = fn(*args, **kwargs)
                if isinstance(reply, dict):
                    protection = reply.get("protection")
                if getattr(reply, "status_code", 200) == 409:
                    result = {
                        "MARKET_BUSY": "busy",
                        "DRAFT_CONFLICT": "conflict",
                        "SAVE_UNCONFIRMED": "unconfirmed",
                        "EXPORT_UNCONFIRMED": "unconfirmed",
                    }.get(json.loads(reply.body).get("code"), "failed")
                else:
                    result = "ok"
                return reply
            except LockBusy:
                result = "busy"
                raise
            except HTTPException as exc:
                if exc.status_code == 409:
                    result = "unconfirmed" if "未确认" in str(exc.detail) else "expired"
                raise
            finally:
                stats.interaction(kind, result, elapsed(start), protection)

        return run

    return wrap


def question(fn):
    @wraps(fn)
    async def wrapped(body):
        key = body.get("preset")
        kind = ("boards" if key == "boards" else "preset") if key else "text"
        start = monotonic()
        result = "failed"
        try:
            response = await fn(body)
            result = "ok"
            return response
        except HTTPException as exc:
            if exc.status_code == 422:
                kind = "invalid"
                result = "invalid"
            raise
        finally:
            await run_in_threadpool(stats.emit, kind, result, ms=elapsed(start))

    return wrapped


def mount(app, authorize):
    @app.post("/api/market/observations")
    async def accept(request: Request):
        authorize(request)
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 2048:
                raise HTTPException(413)
            raw.extend(part)
        try:
            row = json.loads(raw)
            if (
                not isinstance(row, dict)
                or set(row) != {"kind", "status", "ms"}
                or row["kind"]
                not in (
                    "browser_save",
                    "browser_first",
                    "browser_preview",
                    "browser_export",
                )
                or row["status"]
                not in (
                    "confirmed",
                    "unconfirmed",
                    "canceled",
                    "failed",
                    "first",
                    "retry",
                )
                or type(row["ms"]) is not int
                or row["ms"] not in stats.LIMITS
            ):
                raise ValueError
        except (ValueError, RecursionError, TypeError):
            raise HTTPException(422, "无效的统计字段") from None
        await run_in_threadpool(stats.emit, row["kind"], row["status"], ms=row["ms"])
        return Response(status_code=204)
