"""Identical decimal presentation for charts, bound prose and accessibility text."""
from decimal import Decimal, ROUND_HALF_UP, localcontext

from .daily_types import Fact


def fact_number(fact: Fact, *, signed=False) -> str:
    """Plain text shared by prose, graphics and their alternatives. Escape at the HTML boundary."""
    if fact.status != "verified" or fact.value is None:
        raise ValueError("引用未核验")
    with localcontext() as ctx:
        ctx.prec = 160
        ctx.rounding = ROUND_HALF_UP
        value = Decimal(fact.value)
        number = f"{value:z.{fact.scale}f}"
        if value and not Decimal(number):
            step = Decimal(1).scaleb(-fact.scale)
            return ("<" if value > 0 else ">-") + format(step, "f")
        return "+"+number if signed and value > 0 else number


def fact_text(fact: Fact, *, signed=False) -> str:
    return fact_number(fact, signed=signed) + fact.unit
