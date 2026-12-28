"""Normalize the request only. Persisted R12–R16 drafts keep their original flags."""

FORMATS = dict(feature="feature14", lead="lead13", series="series12", issue15="issue15")


def resolve_format(body: dict) -> str:
    if any(type(body.get(k, False)) is not bool for k in FORMATS):
        raise ValueError("稿件开关必须是布尔值")
    active = [v for k, v in FORMATS.items() if body.get(k)]
    legacy = active[0] if active else "base"
    selected = body.get("format", legacy)
    if (
        selected not in ("base", *FORMATS.values())
        or "issue15" in active
        and len(active) > 1
        or any(k in body for k in FORMATS)
        and selected != legacy
    ):
        raise ValueError("稿件格式无效或与旧开关冲突")
    return selected


def adapt_request(body: dict) -> dict:
    selected = resolve_format(body)
    return dict(body, format=selected, **{k: selected == v for k, v in FORMATS.items()})
