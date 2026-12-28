"""Point-in-time breadth counts. A bad trend window cannot invalidate today's prices."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext

from .calendar import is_open
from .inputs import Inputs
from .reconcile import QualityError, reconcile
from .universe import Universe, trades, universe


@dataclass(frozen=True)
class Flags:
    directions: dict[str, str]
    trends: dict[str, bool | None] | None
    trend_error: str | None = None

    @property
    def counts(self) -> dict[str, int]:
        values = list(self.directions.values())
        result = dict(traded_count=len(values), up_count=values.count("UP"),
                      down_count=values.count("DOWN"), flat_count=values.count("FLAT"))
        if self.trends is not None:
            result["ma20_eligible_count"] = sum(v is not None for v in self.trends.values())
            result["above_ma20_count"] = sum(v is True for v in self.trends.values())
        return result


def direction(bar: tuple[Decimal, Decimal]) -> str:
    close, reference = bar
    return "UP" if close > reference else "DOWN" if close < reference else "FLAT"


@dataclass(frozen=True)
class Adjusted:
    value: Decimal
    scale: int
    digits: int


def adjusted(close: Decimal, factor: Decimal) -> Adjusted:
    # Each product must be exact even if it exceeds the default Decimal precision.
    scale = -close.as_tuple().exponent - factor.as_tuple().exponent
    digits = close.adjusted() + factor.adjusted() + 2
    with localcontext() as ctx:
        ctx.prec = digits + scale
        return Adjusted(close * factor, scale, digits)


def above_average(window: list[Adjusted]) -> bool:
    with localcontext() as ctx:
        ctx.prec = max(x.digits for x in window) + max(x.scale for x in window) + 2
        return 20 * window[0].value > sum(x.value for x in window)


class DailyEngine:
    """Index one capture. Cache verified days only within this calculation or publication."""

    def __init__(self, inputs: Inputs, pool: str):
        self.inputs = inputs
        self.pool = pool
        self.verified: dict[date, Universe] = {}
        self.windows: dict[str, tuple[date, list[Adjusted]]] = {}
        self.symbols = defaultdict(list)
        first_entry = {}
        for p, symbol, start in inputs.members:
            if p == pool:
                first_entry[symbol] = min(first_entry.get(symbol, start), start)
        for d, symbol in inputs.bars:
            # An independently documented pre-entry quote can warm up the window
            # but must not contribute to that day's pool total.
            if d < first_entry.get(symbol, d) and inputs.sessions.get((d, symbol)) in ("TRADE", "INTRADAY"):
                continue
            self.symbols[d].append(symbol)

    def verify(self, day: date) -> Universe:
        if day in self.verified:
            return self.verified[day]
        scope = universe(self.inputs, day, self.pool)
        batch = self.inputs.manifest.get((day, self.pool))
        if batch is None:
            raise QualityError("MANIFEST_MISSING")
        if batch[0] != "READY":
            raise QualityError("NOT_READY")
        if batch[1] != len(scope.trading):
            raise QualityError("MANIFEST_CONFLICT")
        reconcile(scope.trading, self.symbols[day])
        self.verified[day] = scope
        return scope

    def _trend(self, day: date, symbol: str) -> bool | None:
        inputs = self.inputs
        listed, _ = inputs.listings[symbol]
        window = []
        previous = self.windows.get(symbol)
        d = day
        while d >= listed:
            # Walk every intervening calendar date. Reuse a verified suffix only
            # when we reach its exact end date, never across an unchecked gap.
            if previous and d == previous[0]:
                window.extend(previous[1][:20 - len(window)])
                break
            if is_open(inputs, d):
                # A prior day may have different constituents, even for a stock
                # still in the pool. Verify its own full batch before using it.
                self.verify(d)
                if trades(inputs, d, symbol):
                    key = d, symbol
                    if key not in inputs.bars:
                        raise QualityError("HISTORY_MISSING")
                    if key not in inputs.factors:
                        raise QualityError("FACTOR_MISSING")
                    window.append(adjusted(inputs.bars[key][0], inputs.factors[key]))
                    if len(window) == 20:
                        break
                elif (d, symbol) in inputs.bars:
                    raise QualityError("SUSPENSION_CONFLICT")
            if d == listed:
                break
            d -= timedelta(days=1)
        self.windows[symbol] = day, window
        return above_average(window) if len(window) == 20 else None

    def compute(self, day: date) -> Flags:
        scope = self.verify(day)
        directions = {s: direction(self.inputs.bars[day, s]) for s in sorted(scope.trading)}
        try:
            trends = {s: self._trend(day, s) for s in directions}
            reconcile(scope.trading, list(trends))
        except QualityError as error:
            reason = {"MISSING_SYMBOL": "HISTORY_MISSING", "MANIFEST_MISSING": "HISTORY_NOT_READY",
                      "NOT_READY": "HISTORY_NOT_READY"}.get(error.code, error.code)
            return Flags(directions, None, reason)
        return Flags(directions, trends)


def compute(inputs: Inputs, day: date, pool_id: str) -> Flags:
    return DailyEngine(inputs, pool_id).compute(day)
