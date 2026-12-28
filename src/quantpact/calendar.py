"""Use explicit calendar evidence even on weekends and holidays."""
from datetime import date, timedelta

from .inputs import Inputs
from .reconcile import QualityError


def is_open(inputs: Inputs, day: date) -> bool:
    state = inputs.calendar.get(day)
    if state not in ("OPEN", "CLOSED"):
        raise QualityError("CALENDAR_MISSING")
    return state == "OPEN"


def require_open(inputs: Inputs, day: date) -> None:
    if not is_open(inputs, day):
        raise QualityError("CLOSED")


def previous_open(inputs: Inputs, day: date) -> date:
    while day > date.min:
        day -= timedelta(days=1)
        if is_open(inputs, day):
            return day
    raise QualityError("CALENDAR_MISSING")
