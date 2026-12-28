"""Bound the impact of a disputed trading day without exposing symbols."""
from datetime import date, timedelta

from .calendar import is_open
from .indicators import DailyEngine
from .inputs import Inputs
from .participants import DAYS, ParticipantReference
from .reconcile import QualityError
from .universe import trades


def _reaches(engine: DailyEngine, symbol: str, target: date, source: date) -> bool:
    """An omission matters too. Count bars strictly AFTER the disputed day."""
    inputs = engine.inputs
    listed, _ = inputs.listings[symbol]
    day, count = target, 0
    while day > source and day >= listed:
        if is_open(inputs, day):
            engine.verify(day)
            key = day, symbol
            if trades(inputs, day, symbol):
                if key not in inputs.bars or key not in inputs.factors:
                    raise QualityError("HISTORY_MISSING")
                count += 1
                if count == 20:
                    return False
            elif key in inputs.bars:
                raise QualityError("SUSPENSION_CONFLICT")
        day -= timedelta(days=1)
    return True


def trend_dependencies(inputs: Inputs, reference: ParticipantReference,
                       days: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    engine = DailyEngine(inputs, "MOCK20")
    disputed = {}
    for source in DAYS:
        actual = engine.verify(date.fromisoformat(source)).trading
        difference = actual ^ reference.cases[source]
        if difference:
            disputed[source] = difference
    pairs = []
    for day in sorted(set(days)):
        target = date.fromisoformat(day)
        trading = engine.verify(target).trading
        for source, symbols in disputed.items():
            if source >= day:
                continue
            # Validate every affected history, even when one already suffices to block.
            affected = [_reaches(engine, symbol, target, date.fromisoformat(source))
                        for symbol in trading & symbols]
            if any(affected):
                pairs.append((day, source))
    return tuple(pairs)


def factor_in_window(data: Inputs, key: tuple[date, str], end: date) -> bool:
    """Use the last twenty effective bars, including intraday pauses but not suspensions."""
    day, symbol = key
    days = sorted(d for d, s in data.bars if s == symbol and d <= end
                  and data.calendar.get(d) == "OPEN" and trades(data, d, symbol))
    return len(days) >= 20 and days[-1] == end and day in days[-20:]
