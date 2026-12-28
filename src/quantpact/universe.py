"""Reconstruct membership without consulting prices, factors or received totals."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json

from .calendar import require_open
from .inputs import Inputs
from .reconcile import QualityError


@dataclass(frozen=True)
class Universe:
    members: frozenset[str]
    trading: frozenset[str]
    version: str


def trades(inputs: Inputs, day: date, symbol: str) -> bool:
    state = inputs.sessions.get((day, symbol))
    if state not in ("TRADE", "INTRADAY", "SUSPENDED"):
        raise QualityError("SESSION_MISSING")
    return state != "SUSPENDED"


def universe(inputs: Inputs, day: date, pool_id: str) -> Universe:
    require_open(inputs, day)
    active = {}
    for (pool, symbol, start), end in inputs.members.items():
        if pool != pool_id or not start <= day < end:
            continue
        if symbol in active:
            raise QualityError("MEMBER_OVERLAP")
        if symbol not in inputs.listings:
            raise QualityError("LISTING_MISSING")
        listed, delisted = inputs.listings[symbol]
        if listed <= day and (delisted is None or day < delisted):
            # Do not let a later exit change a historical version.
            active[symbol] = max(listed, start).isoformat()
    if not active:
        raise QualityError("MEMBERS_MISSING")
    version = sha256(json.dumps([pool_id, active], sort_keys=True).encode()).hexdigest()
    trading = frozenset(s for s in active if trades(inputs, day, s))
    return Universe(frozenset(active), trading, version)


def expected(inputs: Inputs, day: date, pool_id: str) -> frozenset[str]:
    return universe(inputs, day, pool_id).trading
