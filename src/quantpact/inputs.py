"""Strict offline capture. The digest covers the exact bytes that were parsed."""

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path


@dataclass(frozen=True)
class Inputs:
    members: dict[tuple[str, str, date], date]
    listings: dict[str, tuple[date, date | None]]
    calendar: dict[date, str]
    sessions: dict[tuple[date, str], str]
    bars: dict[tuple[date, str], tuple[Decimal, Decimal]]
    factors: dict[tuple[date, str], Decimal]
    manifest: dict[tuple[date, str], tuple[str, int, str]]
    digest: str


def day(raw):
    value = date.fromisoformat(raw)
    if value.isoformat() != raw:
        raise ValueError
    return value


def code(raw):
    if not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", raw):
        raise ValueError
    return raw


def positive(raw):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError
    value = Decimal(raw)
    if value <= 0:
        raise ValueError
    return value


def state(raw, allowed):
    if raw not in allowed:
        raise ValueError
    return raw


def member(pool, symbol, start, end):
    start, end = day(start), day(end)
    if start >= end:
        raise ValueError
    return (code(pool), code(symbol), start), end


def listing(symbol, listed, delisted):
    start = day(listed)
    end = day(delisted) if delisted else None
    if end is not None and end <= start:
        raise ValueError
    return code(symbol), (start, end)


def batch(d, pool, status, count, revision):
    if not re.fullmatch(r"[0-9]+", count) or int(count) >= 2**63 or not revision.strip():
        raise ValueError
    return (day(d), code(pool)), (state(status, ("READY", "LOADING")), int(count), revision)


SCHEMAS = {
    "listings": ("symbol,listed,delisted", listing),
    "members": ("pool_id,symbol,start,end", member),
    "calendar": ("day,state", lambda d, s: (day(d), state(s, ("OPEN", "CLOSED")))),
    "sessions": (
        "day,symbol,state",
        lambda d, sym, s: ((day(d), code(sym)), state(s, ("TRADE", "INTRADAY", "SUSPENDED"))),
    ),
    "bars": (
        "day,symbol,close,pre_close",
        lambda d, sym, c, p: ((day(d), code(sym)), (positive(c), positive(p))),
    ),
    "factors": ("day,symbol,factor", lambda d, sym, f: ((day(d), code(sym)), positive(f))),
    "manifest": ("day,pool_id,state,expected_rows,revision", batch),
}


def load_inputs(root: Path) -> Inputs:
    digest = hashlib.sha256()
    tables = {}
    for name, (header, parse) in SCHEMAS.items():
        path = root / f"{name}.csv"
        raw = path.read_bytes()
        digest.update(name.encode() + hashlib.sha256(raw).digest())
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        table = tables[name] = {}
        columns = header.split(",")
        try:
            if next(reader, None) != columns:
                raise ValueError
            for row in reader:
                if len(row) != len(columns):
                    raise ValueError
                key, value = parse(*row)
                if key in table:
                    raise ValueError
                table[key] = value
        except (csv.Error, ValueError):
            raise ValueError(f"{path.name}:{reader.line_num} 字段不合法或键重复") from None
    return Inputs(**tables, digest=digest.hexdigest())
