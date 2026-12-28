"""Replay the R29 synthetic private previews without model access or a project install."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


FILE = Path(__file__).with_name("failures.json")
DIGEST = "aeb9100538b44e73f31b2ba7caf4e7d0afd60a0d22f0e66a89b75398f29efa13"
ROLES = ("observation", "comparison", "context")
FIELDS = {"title", "cover.title", "cover.subtitle", "alternative.0", "alternative.1", "summary",
          *(key for role in ROLES for key in
            (role, role+".heading", f"chart.{role}.title", f"chart.{role}.caption"))}
CODES = {"repeat", "scope", "direction", "causality", "unsupported", "counterexample", "stance"}


def require(valid):
    if not valid:
        raise ValueError("历史合成私稿或审稿定位不符")


def safe_text(text):
    require(re.fullmatch(r"[\u4e00-\u9fff，。、？；：（）“”0-9 .%\n-]+", text)
            and not re.search(r"[0-9]{5}|账号|账户|姓名|微信|电话|邮箱|手机|身份证|密码|密钥|凭证|地址|银行", text))
    return text


def sentences(fields):
    return {k: [m[0] for m in re.finditer(r"[^。！？；\n]+[。！？；]?", v) if m[0].strip()]
            for k, v in fields.items()}


def _locate(item, lines):
    key, n = item["block_id"], item["sentence"]
    require(key in lines and type(n) is int and n > 0)
    return key, n


def check_review(review, fields):
    lines = sentences(fields)
    issues, pairs = review["objections"], review["pairs"]
    if "missing" in review:
        require(not issues and not pairs and review["missing"] in {"timeout", "invalid", "absent"})
    else:
        require(issues)
    unlocated = []
    for i, issue in enumerate(issues, 1):
        key, n = _locate(issue, lines)
        require(issue["code"] in CODES)
        if n > len(lines[key]):
            unlocated.append(i)
    if pairs:
        repeats = [(i, o) for i, o in enumerate(issues, 1) if o["code"] == "repeat"]
        used = set()
        for pair, (i, issue) in zip(pairs, repeats, strict=True):
            a, b = _locate(issue, lines), _locate(pair, lines)
            require(type(pair["objection"]) is int and pair["objection"] == i)
            require(a != b and i not in unlocated and b[1] <= len(lines[b[0]]))
            require(not used.intersection((a, b)))
            used.update((a, b))
    return unlocated


def redraft(fields, review):
    """Apply all substitutions against the same revision, including sentence deletions."""
    changes = {}
    for issue, new in zip(review["objections"], review["edits"], strict=True):
        key, n = issue["block_id"], issue["sentence"]
        require(type(new) is str and (key, n) not in changes)
        changes[key, n] = safe_text(new) if new else ""
    result = {}
    for key, text in fields.items():
        parts = text.split("\n")
        n = 0
        for i, paragraph in enumerate(parts):
            original = sentences({key: paragraph})[key]
            require("".join(original) == paragraph)
            parts[i] = "".join(changes.pop((key, n+j), s) for j, s in enumerate(original, 1))
            n += len(original)
        result[key] = "\n".join(parts)
    require(not changes and result != fields)
    return result


def load(path=FILE):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == DIGEST)
    return json.loads(data)


def replay():
    for batch, cases in load().items():
        for case, row in cases.items():
            if "reason" in row:
                continue
            fields = row["fields"]
            for i, review in enumerate(row["reviews"], 1):
                require(fields.keys() == FIELDS and fields["title"] == fields["cover.title"])
                for text in fields.values():
                    safe_text(text)
                unlocated = check_review(review, fields)
                require(("edits" in review) == (i < len(row["reviews"])))
                revised = redraft(fields, review) if "edits" in review else None
                yield dict(batch=batch, case=case, recipe=row["recipe"], fields=fields,
                           unlocated=unlocated, **review)
                fields = revised


if __name__ == "__main__":
    totals = Counter()
    for batch, cases in load().items():
        counts = Counter(row.get("reason", "private") for row in cases.values())
        print(batch, len(cases), dict(counts))
        totals.update(counts)
    drafts = list(replay())
    print("已执行", totals.total(), "私稿", totals["private"], "送审版本", len(drafts),
          "异议", sum(len(d["objections"]) for d in drafts),
          "未定位", sum(len(d["unlocated"]) for d in drafts))
