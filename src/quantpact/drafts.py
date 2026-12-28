"""Private working copies. Save under the same lock as market replacement."""

import json
import re
import uuid
from datetime import datetime

from .local_io import _write_json
from .draft_format import adapt_request,resolve_format
from .common import ZONE, checksum

LIMITS = {"title": 80, "intro": 600, "notes": 3000, "ending": 600, "order": 10, "extra": 96}


def edits(body):
    body = adapt_request(body)
    limits = LIMITS | ({"mode":8,"rationale":300} if body.get("series") is True else {})
    if body.get("lead") is True:
        limits=limits|{"angle":10,"mode":8,"rationale":300}
    if body.get("issue15") is True:
        if any(body.get(k) for k in ("feature","lead","series")) or body.get("band","") not in ("","low","mid","high"):
            raise ValueError("请检查稿件版本与观察组")
        limits=limits|{"band":4}
    if body.get("feature") is True or body.get("issue15") is True:
        limits=limits|{"mode":8,"angle":10,"rationale":300,"cut":8,"group":10}
        if body.get("cut","") not in ("","half","main","double") or body.get("group","") not in ("","new","held","lost","neither"):
            raise ValueError("观察组或档位错误")
    values = {k: body.get(k, "") for k in limits}
    if (
        any(not isinstance(v, str) or len(v) > limits[k] or "\x00" in v for k, v in values.items())
        or len(values["title"].splitlines()) > 1
        or values.get("angle","") not in ("","other")
        or values.get("mode","") not in ("", "brief", "deep")
        or values["order"] not in ("", "check")
    ):
        raise ValueError("请检查标题、段落顺序与正文长度")
    return values


def working_copy(root, body):
    # Use a digest for every path component derived from a request.
    folder = root / "drafts" / checksum([body["day"], body["topic"]])
    selected = resolve_format(body)
    slot = [body["digest"]] + ([] if selected=="base" else [selected])
    path = folder / (checksum(slot) + ".json")
    if folder.parent.is_symlink() or folder.is_symlink() or path.is_symlink():
        raise ValueError("草稿目录无效")
    return path


def read(path):
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("草稿权限异常")
    return json.loads(path.read_bytes())


def restore(root, body):
    path = working_copy(root, body)
    current = read(path) if path.exists() else None
    others = sorted(
        (p for p in path.parent.glob("*.json") if p != path),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return dict(current=current, history=[read(p) for p in others[:10]])


def version(body):
    number = body.get("version", 0)
    if type(number) is not int or number < 0:
        raise ValueError("无效草稿版本")
    return number


def verify(root, body, values):
    path = working_copy(root, body)
    stored = read(path) if path.exists() else None
    if stored:
        return stored["version"] == version(body) and stored["edits"] == values
    return version(body) == 0


def save(root, body, values):
    body = adapt_request(body)
    path = working_copy(root, body)
    path.parent.parent.mkdir(exist_ok=True, mode=0o700)
    path.parent.mkdir(exist_ok=True, mode=0o700)
    if any(p.stat().st_mode & 0o077 for p in (path.parent, path.parent.parent)):
        raise ValueError("草稿目录权限异常")
    prior = read(path)["version"] if path.exists() else 0
    conflict = version(body) != prior
    if conflict:
        path = path.with_name("conflict-" + uuid.uuid4().hex + ".json")
    record = dict(
        issue15=body.get("issue15") is True,
        feature=body.get("feature") is True,
        lead=body.get("lead") is True,
        series=body.get("series") is True,
        digest=body["digest"],
        day=body["day"],
        topic=body["topic"],
        version=version(body) + 1,
        edits=values,
        conflict=conflict,
        saved=datetime.now(ZONE).isoformat(timespec="seconds"),
    )
    _write_json(path, record)
    return record


def author_text(values, story, facts):
    """Only explicit fact tokens interpolate. Escape user Markdown separately."""
    pending = []
    used = []

    def render(match):
        key = match[1]
        if key not in story["keys"] or key not in facts or facts[key].reason:
            raise ValueError("引用数据不可用，请重新选择依据")
        used.append(key)
        return facts[key].display

    result = {}
    for key in ("title", "intro", "notes", "ending"):
        text = values.get(key, "").strip()
        tokens = r"\{\{([^{}]+)\}\}"
        plain = re.sub(tokens, "", text)
        if "{" in plain or "}" in plain:
            raise ValueError("请检查引用标记")
        if "[需重新引用]" in plain or re.search(
            r"\d|百分之|[零〇一二两三四五六七八九十百千万亿数壹贰叁肆伍陆柒捌玖拾佰仟]+"
            r"(?:点[零一二三四五六七八九]+)?(?:多|余|来|几)?(?:只|倍|成|元|个百分点|家|%|％|万|亿|个基点|点)",
            re.sub(r"\s+", "", plain),
        ):
            pending.append(dict(title="标题", intro="导语", notes="观察", ending="结尾")[key])

        # Do not escape fact keys. Treat typed syntax as literal punctuation.
        def escape(t):
            return t.translate(str.maketrans("\\<>[]()#|*_\x60!~&", "＼＜＞［］（）＃｜＊＿｀！～＆"))

        result[key] = "".join(
            render(m) if m[1] else escape(m[0]) for m in re.finditer(tokens + r"|[^{}]+", text)
        )
    return result, pending, used


def validate_rows(data: dict) -> None:
    """Validate the input once per verified batch, never cache the mutable rows."""
    from decimal import Decimal

    if (not isinstance(data.get("industries"), dict) or not isinstance(data.get("indices"), dict)
            or not isinstance(data.get("reference"), list) or not isinstance(data.get("empty"), list)
            or not isinstance(data.get("fetched"), str) or "limits" not in data
            or (data["limits"] is not None and not isinstance(data["limits"], dict))):
        raise ValueError
    for rows in data["days"].values():
        if not isinstance(rows, dict) or not rows:
            raise ValueError
        for row in rows.values():
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError
            if any(type(value) not in (str, int) for value in row):
                raise ValueError
            price, ref, amount = map(Decimal, row)
            if not (price.is_finite() and ref.is_finite() and price > 0 and ref > 0
                    and abs(price.adjusted()) <= 50 and abs(ref.adjusted()) <= 50
                    and 0 <= amount < 10**13):
                raise ValueError


def eligible_topics(data: dict, day: str, *, issue15: bool) -> frozenset[str]:
    from .market_rules import board

    days = data["days"]
    dates = sorted(d for d in days if d <= day)[-7:]
    rows = days[day]
    topics = set()
    if len({board(c) for c in rows}) >= 2:
        topics.add("board")
    if len(dates) >= 2 and not rows.keys().isdisjoint(days[dates[-2]]):
        topics.update(("breadth", "volume"))
        if issue15 and len(dates) == 7 and any(
            all(c in days[d] for d in dates[:-1]) for c in rows
        ):
            topics.add("history")
    return frozenset(topics)
