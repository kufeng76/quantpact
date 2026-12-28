"""Closed per-section sentence choices. A zero mask denotes a new, untouched study."""
import re

SCOPED = "{{read:scope:counterexamples}}"
ROLES = ("observation", "comparison", "context")
_PATTERN = re.compile(r"finding:study_plan_v(0|[1-9][0-9]{0,4})_(observation|comparison|context)")


def token(role, mask):
    if role not in ROLES or type(mask) is not int or not 0 <= mask < 65536:
        raise ValueError("受保护句版本无效")
    return f"finding:study_plan_v{mask}_{role}"


def masks(keys, *, complete=True):
    selected = {}
    for key in keys:
        if match := _PATTERN.fullmatch(key):
            mask, role = int(match[1]), match[2]
            if role in selected or token(role, mask) != key:
                raise ValueError("研究句版本冲突")
            selected[role] = mask
    if not selected:
        return None
    if complete and selected.keys() != set(ROLES):
        raise ValueError("缺少成套研究句版本")
    return {role: selected.get(role, 0) for role in ROLES}


def choices(article):
    return masks(m[0] for b in article.blocks for m in _PATTERN.finditer(b.text))
