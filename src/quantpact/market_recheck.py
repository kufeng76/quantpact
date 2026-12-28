"""Optional checks of reused observation days, within one market update."""

from datetime import date
from decimal import Decimal

from .common import checksum
from .providers.pro import ProviderError


def select_dates(reused: set[str], audit: dict, limit: int = 4) -> list[str]:
    return sorted(reused, key=lambda d: (audit.get(d, {}).get("last_attempt") or "", d))[:limit]


def canonical(value):
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError
    if not number:
        return "0"
    # No normalize() here: it rounds to the active Decimal context.
    sign, digits, exponent = number.as_tuple()
    mantissa = "".join(map(str, digits))
    trimmed = mantissa.rstrip("0")
    return ("-" if sign else "") + trimmed + "e" + str(exponent + len(digits) - len(trimmed))


def day_digest(rows: dict) -> str:
    return checksum({k: [canonical(x) for x in row] for k, row in rows.items()})


def keep_format(old, rows):
    if old and rows != old and day_digest(old) == day_digest(rows):
        return old
    return rows


def capture_audit(days, reused, previous):
    prior = (previous or {}).get("day_audit", {})
    audit = {}
    for day, rows in days.items():
        info = prior.get(day, {}) if day in reused else {}
        audit[day] = dict(
            source="reused" if day in reused else "daily",
            last_attempt=info.get("last_attempt"),
            last_verified=info.get("last_verified"),
            outcome=info.get("outcome", "unknown"),
            content_digest=info.get("content_digest") or day_digest(rows),
        )
    return audit


def audit_capture(client, data, now, *, recheck):
    from .market_rules import daily_rows

    audit = data["day_audit"]
    stamp = now.isoformat()
    reused = set()
    for day, info in audit.items():
        if info["source"] == "daily":
            info.update(last_attempt=stamp, last_verified=stamp, outcome="verified")
        else:
            reused.add(day)
    if not recheck:
        return
    for day in select_dates(reused, audit):
        if getattr(client, "recheck_allowed", None) and not client.recheck_allowed():
            break
        info = audit[day]
        info.update(last_attempt=stamp, outcome="incomplete")
        try:
            rows = daily_rows(client.daily_page(day), date.fromisoformat(day), data["reference"])
            digest = day_digest(rows)
        except (ProviderError, ValueError, ArithmeticError, TypeError, KeyError):
            continue
        if digest != info["content_digest"]:
            data["days"][day] = rows
        info.update(
            content_digest=digest, source="rechecked", last_verified=stamp, outcome="verified"
        )
