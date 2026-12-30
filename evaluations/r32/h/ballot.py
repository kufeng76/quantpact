"""Private R32 ballot. Preserve R31.1 and its original records unchanged."""

import json
import math
import os
from pathlib import Path
import secrets
import sys

from evaluations.r31.ballot import SIDES, choice, integer, read, require, sha, text
from evaluations.r31.oracle import inspect
from quantpact import meeting_reader
from quantpact.common import checksum
from quantpact.editorial_review import Mark
from .cases import HERE, RUBRIC, digest, plan, sample

GATES = ("facts", "rights", "match", "trace")


def checks(draft, data, t, side):
    if "error" in draft:
        return dict(issues=["未生成"], checked=0)
    issues = []
    if draft["batch"] != checksum(data):
        issues.append("批次不匹配")
    if side == "base" or not t["plots"]:
        result = inspect(draft, data)
        result["issues"].extend(issues + result["other"])
        return result
    trace, doc = draft["trace"], draft["article"]
    plots = trace["plots"]
    if (
        trace["batch"] != draft["batch"]
        or trace["dates"] != sorted(data["days"])
        or trace["figures"] != checksum(plots)
        or not trace["question"]
        or not trace["counter"]
    ):
        issues.append("引用不完整")
    if [p["values"] for p in plots] != t["plots"] or draft["charts"] != len(t["slots"]):
        issues.append("图值与独立计算不一致")
    charts = [b["chart"] for b in doc["blocks"] if "chart" in b]
    if charts != [meeting_reader.chart_data(p) for p in plots] or draft["html"] != meeting_reader.page(
        meeting_reader.render(doc)
    ):
        issues.append("图文投影不符")
    if (
        t["day"] not in doc["day"]
        or "合成演练" not in doc["day"]
        or draft["claim"] not in doc["blocks"][0]["text"]
    ):
        issues.append("首段或口径异常")
    return dict(issues=issues, checked=sum(map(len, t["plots"])))


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2).encode()


def package(source, dest):
    spec = plan()
    require(spec == read(HERE / "plan.json"), "冻结约定不符")
    dest.mkdir(mode=0o700)
    folder = dest / "sealed"
    folder.mkdir(mode=0o700)
    (folder / "paired").mkdir(mode=0o700)
    book = dict(run=secrets.token_hex(12), rubric=spec["rubric"], dimensions=RUBRIC, cases={})
    key = dict(run=book["run"], protocol=digest(spec), cases={})
    for k, t in spec["cases"].items():
        data = sample(t["route"], t["rows"], k == "T19")
        require(t["input"] == digest(data), k + " 输入已变")
        task = {field: t[field] for field in ("task", "group", "answer", "slots")}
        task.update(data=data["days"], empty=[], articles={})
        entries = {}
        for label, side in zip("AB", SIDES if secrets.randbelow(2) else SIDES[::-1], strict=True):
            name = f"{k}-{side}.json"
            raw = (source / name).read_bytes()
            d = json.loads(raw)
            require((d["input"], d["source"]) == (t["input"], spec[side]), k + " 版本或输入不符")
            elapsed = d.get("seconds")
            require(
                type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0, k + " 耗时缺失"
            )
            if "error" in d:
                require("html" not in d and text(d, "error"), k + " 失败记录异常")
            else:
                require(text(d, "html") and elapsed <= spec["budget"] + 1, k + " 缺稿或超过时限")
            (folder / "paired" / name).write_bytes(raw)
            html = d.get("html", "")
            serial = secrets.token_hex(5)
            charts = d.get("charts", 0)
            task["articles"][label] = dict(id=serial, charts=charts, html=html)
            entries[label] = dict(
                id=serial,
                side=side,
                charts=charts,
                available=bool(html),
                sha=sha(raw),
                **checks(d, data, t, side),
            )
        book["cases"][k] = task
        key["cases"][k] = entries
    payload = json.dumps(book, ensure_ascii=False).replace("<", r"\u003c")
    page = (HERE / "review.html").read_text().replace("/*DATA*/", payload).encode()
    key["page"] = sha(page)
    (dest / "review.html").write_bytes(page)
    (folder / "key.json").write_bytes(encode(key))
    return sha(encode(key))


def verify(dest, anchor):
    folder = dest / "sealed"
    raw = (folder / "key.json").read_bytes()
    require(sha(raw) == anchor, "封存摘要不符")
    key = json.loads(raw)
    require(
        key["protocol"] == digest(plan()) and key["page"] == sha((dest / "review.html").read_bytes()),
        "约定或评审页已变",
    )
    for k, entries in key["cases"].items():
        for meta in entries.values():
            path = folder / "paired" / f"{k}-{meta['side']}.json"
            require(sha(path.read_bytes()) == meta["sha"], k + " 原稿已变")
    return key


def assess(row, label, meta, slots):
    p = label + "."
    hard = {field: choice(row, p + field, ("pass", "fail", "unknown")) for field in GATES}
    ok = all(v == "pass" for v in hard.values()) and not meta["issues"]
    answer = choice(row, p + "answer", ("yes", "no")) == "yes"
    lead = choice(row, p + "lead", ("yes", "no")) == "yes"
    phone = choice(row, p + "phone", ("yes", "no", "unknown"))
    marks = {}
    for i, (name, cap, _) in enumerate(RUBRIC):
        m = Mark(points=integer(row, p + f"m{i}", cap), reason=text(row, p + f"r{i}"))
        marks[name] = m.model_dump()
    total = sum(m["points"] for m in marks.values())
    picks = [integer(row, p + f"chart{i}", meta["charts"]) for i in range(len(slots))]
    chosen = [v for v in picks if v]
    require(len(chosen) == len(set(chosen)), "图位重复")
    return dict(
        id=meta["id"],
        hard=hard,
        issues=meta["issues"],
        verified=ok,
        answered=answer,
        lead=lead and answer,
        phone=phone,
        marks=marks,
        points=total,
        qualified=ok and answer and total >= 85,
        charts=picks,
        direct=len(chosen) if ok else 0,
        note=text(row, p + "note"),
    )


def tally(key, ballot):
    spec = plan()
    require(
        key["protocol"] == digest(spec)
        and ballot.get("run") == key["run"]
        and ballot.get("rubric") == spec["rubric"]
        and ballot.get("final") is True,
        "须提交本轮主编终卷",
    )
    require(set(key["cases"]) == set(ballot["rows"]) == set(spec["cases"]), "缺题或多题")
    results = {}
    for k, t in spec["cases"].items():
        entries = key["cases"][k]
        row = ballot["rows"][k]
        require(
            set(entries) == set("AB")
            and {v["side"] for v in entries.values()} == set(SIDES)
            and row["ids"] == {label: v["id"] for label, v in entries.items()},
            k + " 稿号不符",
        )
        why = text(row, "why")
        mode = choice(row, "mode", ("review", "single", "missing"))
        if mode == "missing":
            require(not row.get("winner"), k + " 缺测不可判胜")
            results[k] = dict(winner="missing", why=why)
            continue
        received = {label: v for label, v in entries.items() if v["available"]}
        if mode == "single":
            require(len(received) == 1 and not row.get("winner"), k + " 单稿不可判胜")
            winner = "missing"
        else:
            require(len(received) == 2, k + " 缺稿不可对读")
            pick = choice(row, "winner", ("A", "B", "tie"))
            winner = "tie" if pick == "tie" else entries[pick]["side"]
        result = dict(winner=winner, why=why)
        for label, meta in received.items():
            result[meta["side"]] = assess(row, label, meta, t["slots"])
        results[k] = result
    stats = {}
    for side in SIDES:
        rows = [v[side] for v in results.values() if side in v]
        stats[side] = {
            name: sum(v[name] for v in rows)
            for name in ("verified", "answered", "qualified", "lead", "direct")
        }
        stats[side].update(
            wins=sum(v["winner"] == side for v in results.values()),
            phone_checked=sum(v["phone"] != "unknown" for v in rows),
        )
    c = stats["candidate"]
    slots = sum(len(t["slots"]) for t in spec["cases"].values())
    gates = dict(
        quality=c["qualified"] >= 17,
        wins=c["wins"] >= 14,
        lead=c["lead"] >= 18,
        charts=100 * c["direct"] >= 85 * slots,
    )
    return dict(
        run=key["run"],
        rubric=spec["rubric"],
        total=len(results),
        slots=slots,
        stats=stats,
        gates=gates,
        ties=sum(v["winner"] == "tie" for v in results.values()),
        missing=sum(v["winner"] == "missing" for v in results.values()),
        cases=results,
    )


def finish(dest, anchor, final):
    key = verify(dest, anchor)
    raw = final.read_bytes()
    result = tally(key, json.loads(raw))
    with (dest / "sealed/result.json").open("xb") as f:
        f.write(
            encode(dict(anchor=anchor, submission_sha=sha(raw), submission=json.loads(raw), result=result))
        )


if __name__ == "__main__":
    os.umask(0o077)
    action, a, b, *args = sys.argv[1:]
    if action == "pack":
        print(package(Path(a), Path(b)))
    elif action == "tally":
        finish(Path(a), b, Path(args[0]))
    else:
        raise SystemExit("pack SOURCE DEST | tally DEST SHA256 FINAL")
