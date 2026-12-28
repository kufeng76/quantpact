"""Score fixed populations only. Never extrapolate a script result to a live channel."""
import json
import math
from hashlib import sha256
from pathlib import Path

MANIFEST = Path(__file__).with_name("cases.json").read_bytes()
PLAN = json.loads(MANIFEST)
VERSION = sha256(MANIFEST).hexdigest()
NORMAL = tuple(c["id"] for c in PLAN["normal"])
FAULTS = {c["id"]: c["state"] for c in PLAN["faults"]}
RULE = PLAN["scoring"]


def unique(rows, population):
    seen = set()
    for row in rows:
        key = row["id"]
        if key not in population or key in seen:
            raise ValueError("重复或未登记的样本")
        seen.add(key)


def normal(rows, *, host=False):
    unique(rows, NORMAL)
    modes = {r["mode"] for r in rows}
    if len(modes) > 1 or modes - ({"host"} if host else {"script", "local"}):
        raise ValueError("禁止混算")
    times = []
    for row in rows:
        t = row["seconds"]
        if type(t) not in (float, int) or not math.isfinite(t) or t < 0:
            raise ValueError("耗时无效")
        if row["status"] == "pass" and row["critical"] is False:
            times.append(t)
    ix = RULE["required"] - 1
    p90 = sorted(times)[ix] if len(times) > ix else None
    critical = any(r["critical"] is not False for r in rows)
    return dict(size=len(NORMAL), successes=len(times), missing=len(NORMAL)-len(rows),
                p90=p90, critical=critical,
                passed=not critical and p90 is not None and p90 <= RULE["timeout"])


def grade(card):
    values = card["percent"]
    if (len(values) != len(RULE["weights"])
            or any(type(x) is not int or x not in RULE["percent"] for x in values)
            or type(card["critical"]) is not bool
            or not all(isinstance(card[k], str) and card[k].strip() for k in ("delete", "figure"))):
        raise ValueError("请核对作者评分档位、零容忍项和两条反馈")
    return sum(a*b for a, b in zip(values, RULE["weights"], strict=True)) / 100


def reviews(rows):
    unique(rows, PLAN["pairs"])
    critical = any(r["candidate"]["critical"] is not False for r in rows)
    scores = [{"id": r["id"], "source": r["source"], "reference": grade(r["reference"]),
               "candidate": grade(r["candidate"])} for r in rows]
    if any(s["source"] not in {"r28", "human"} for s in scores):
        raise ValueError("未知基准稿")
    good = sum(s["candidate"] >= RULE["target"] for s in scores)
    return dict(scores=scores, rated=len(rows), missing=RULE["pairs"]-len(rows), critical=critical,
                passed=len(rows) == RULE["pairs"] and not critical and good >= RULE["required_target"]
                and min(s["candidate"] for s in scores) >= RULE["minimum"])


def digest(data):
    return sha256(data).hexdigest()


def labelled(doc):
    import re

    source = re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "", doc.decode())
    return ("合成演练" in source and not re.search(r"r2[89]|article2[69]|(?:https?|file)://|<script", source, re.I))


def prepare(root, rows):
    """New, owner-only key. Distribution is restricted to the blind/ subfolder."""
    from secrets import SystemRandom
    from tempfile import TemporaryDirectory

    index = {r["id"]: r for r in rows if r["mode"] == "local" and r["status"] == "pass"
             and not r["critical"]}
    rng = SystemRandom()
    order = PLAN["pairs"].copy()
    rng.shuffle(order)
    review = root/"review"
    if any(path.exists() or path.is_symlink() for path in (review, root/"blind", root/"key.json")):
        raise FileExistsError("本批已登记评阅")
    key, forms, files = {}, [], {}
    for i, case in enumerate(order, 1):
        label = f"P{i:02}"
        blank = dict(percent=[None]*5, critical=None, delete="", figure="")
        form = dict(id=label, available=False, A=blank, B=blank)
        forms.append(form)
        meta = root/"references"/f"{case}.json"
        reference = meta.with_suffix(".html")
        key[label] = dict(id=case, reason="missing candidate" if case not in index else "missing reference")
        if meta.is_file() != reference.is_file():
            raise ValueError("基准稿与元数据须成对提供")
        if case not in index or not meta.is_file():
            continue
        row = index[case]
        info = json.loads(meta.read_text())
        source = info["source"]
        candidate = (root/"local"/"normal"/case/"preview.html").read_bytes()
        docs = [candidate, reference.read_bytes()]
        if (digest(candidate) != row["preview"] or source not in {"r28", "human"}
                or info["batch"] != row["batch"] or info["same_facts"] is not True
                or digest(docs[1]) == row["preview"] or any(not labelled(doc) for doc in docs)):
            raise ValueError("核对同批来源、演练标记、匿名化和文件摘要")
        candidate_side = rng.choice("AB")
        if candidate_side == "B":
            docs.reverse()
        for side, doc in zip("AB", docs, strict=True):
            files[f"{label}-{side}.html"] = doc
        key[label] = dict(id=case, source=source, candidate=candidate_side, preview=row["preview"],
                          hashes=[digest(doc) for doc in docs])
        form["available"] = True
    with TemporaryDirectory(dir=root) as stage:
        bundle = Path(stage)/"review"
        public = bundle/"blind"
        public.mkdir(parents=True, mode=0o700)
        for name, data in files.items():
            (public/name).write_bytes(data)
        (bundle/"key.json").write_text(json.dumps(key, indent=2))
        (public/"forms.json").write_text(json.dumps(forms, indent=2))
        bundle.rename(review)


def read_reviews(root, rows):
    if (root/"review").is_dir():
        root = root/"review"
    if not (root/"key.json").is_file():
        return []
    public = root/"blind"
    key = json.loads((root/"key.json").read_text())
    forms = json.loads((public/"forms.json").read_text())
    unique(forms, key)
    out = []
    for item in forms:
        label = item["id"]
        record = key[label]
        if "candidate" not in record:
            continue
        side = record["candidate"]
        if not any(x is not None for k in "AB" for x in item[k]["percent"]):
            continue
        if (not any(r["id"] == record["id"] and r["mode"] == "local" and r["status"] == "pass"
                    and not r["critical"] and r["preview"] == record["preview"] for r in rows)
                or len(set(record["hashes"])) != 2 or record["hashes"]["AB".index(side)] != record["preview"]
                or [digest((public/f"{label}-{k}.html").read_bytes()) for k in "AB"] != record["hashes"]):
            raise ValueError("稿件或版本已变化")
        out.append(dict(id=record["id"], source=record["source"], candidate=item[side],
                        reference=item["B" if side == "A" else "A"]))
    return out


def load(root, mode, suite):
    rows = []
    for path in sorted((root/mode/suite).glob("*/result.json")):
        if path.resolve() != path.absolute():
            raise ValueError("记录路径不符")
        row = json.loads(path.read_text())
        if row["mode"] != mode or row["manifest"] != VERSION or row["id"] != path.parent.name:
            raise ValueError("模式、样本或清单不符")
        if (row["status"] not in ("pass", "failed", "skipped") or type(row["critical"]) is not bool
                or type(row["seconds"]) not in (float, int) or not math.isfinite(row["seconds"])
                or row["seconds"] < 0):
            raise ValueError("状态或耗时无效")
        if suite == "faults" and row["status"] == "pass" and (
                row["state"] != FAULTS[row["id"]] or row["prohibited_effects"] is not False):
            raise ValueError("故障记录不符")
        if suite == "normal" and row["status"] == "pass":
            if (row["state"] != "ready" or row["findings"] or not row["checked"]
                    or digest((path.parent/"preview.html").read_bytes()) != row["preview"]):
                raise ValueError("无合格预览")
        rows.append(row)
    unique(rows, (*NORMAL, "AUTO") if suite == "normal" else FAULTS)
    if mode == "local" and rows and (rows[0]["engine"]["model"] != "qwen3.8:27b"
                                    or any(r["engine"] != rows[0]["engine"] for r in rows)):
        raise ValueError("模型配置不一致")
    return rows


def score(script, local, *, create=False):
    result = {"channel": "unverified", "DSH_UI": "unverified"}
    faults = load(script, "script", "faults")
    unique(faults, FAULTS)
    good = [r["id"] for r in faults if r["status"] == "pass" and r["state"] == FAULTS[r["id"]]
            and r["prohibited_effects"] is False and not r["critical"]]
    result["faults"] = dict(passed=len(good) == RULE["faults"], successes=len(good),
                            failed_or_missing=sorted(FAULTS.keys()-set(good)))
    result["mock_receipt"] = "F10" in good
    for root, mode in ((script, "script"), (local, "local")):
        rows = load(root, mode, "normal")
        main = [r for r in rows if r["id"] != "AUTO"]
        result[mode] = normal(main)
        result[mode]["automatic"] = any(r["id"] == "AUTO" and r["status"] == "pass"
                                         and not r["critical"] for r in rows)
        if mode == "local":
            if create:
                prepare(local, main)
            result["author"] = reviews(read_reviews(local, main))
    result["automatic"] = dict(passed=result["script"]["automatic"] and result["local"]["automatic"])
    return result


if __name__ == "__main__":
    import argparse
    import os
    import re

    os.umask(0o077)
    directory = Path(__file__).resolve().parents[2]/"var"/"r29-eval"

    def folder(name):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or (directory/name).resolve() != directory/name:
            raise ValueError("无效评测名称")
        return directory/name

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    parser.add_argument("--local-run")
    parser.add_argument("--prepare-review", action="store_true")
    args = parser.parse_args()
    value = score(folder(args.run), folder(args.local_run or args.run), create=args.prepare_review)
    print(json.dumps(value, ensure_ascii=False, indent=2))
    raise SystemExit(int(not all(value[group]["passed"] for group in ("script", "faults", "local", "author", "automatic"))))
