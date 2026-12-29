"""Package anonymous offline ballots; only tally explicitly finalized human responses."""

from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
from statistics import median
import sys

from quantpact.editorial_review import DIMENSIONS, RUBRIC, Mark
from .oracle import inspect
from .scenarios import HERE, digest, plan, sample

# Preserve the frozen file; B2 changes from two to six advances, all four in Shenzhen.
ERRATA = {
    "B2": "沪主板 1 只，上涨面 100%。深主板从 1 只升到 5 只，净增 4 只，沪主板净增 0 只。冻结答案的 3 只已勘误。"
}
SIDES = ("base", "candidate")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(source, dest):
    protocol = plan()
    require(
        protocol == read(HERE / "plan.json") and protocol["rubric"] == RUBRIC, "请复核冻结题目、输入和量表"
    )
    run = secrets.token_hex(12)
    blind = dict(run=run, rubric=RUBRIC, dimensions=DIMENSIONS, cases={})
    secret = dict(run=run, rubric=RUBRIC, cases={}, protocol=digest(protocol))
    report = {}
    for key, task in protocol["cases"].items():
        data = sample(key)
        public = {k: task[k] for k in ("task", "group", "focus", "slots")}
        public.update(
            answer=ERRATA.get(key, task["answer"]), data=data["days"], empty=data["empty"], articles={}
        )
        hidden = {}
        report[key] = {}
        for label, side in zip("AB", SIDES if secrets.randbelow(2) else SIDES[::-1], strict=True):
            path = source / f"{key}-{side}.json"
            raw = path.read_bytes()
            draft = json.loads(raw)
            require(
                (draft["source"], draft["input"]) == (protocol[side], task["input"]),
                key + " 输入或版本不匹配",
            )
            checks = inspect(draft, data)
            html = draft.get("html", "")
            charts = draft.get("charts", 0)
            serial = secrets.token_hex(5)
            public["articles"][label] = dict(id=serial, html=html, charts=charts)
            hidden[label] = dict(
                side=side,
                id=serial,
                charts=charts,
                available=bool(html),
                issues=checks["issues"],
                sha256=sha(raw),
            )
            report[key][side] = dict(
                **checks,
                charts=charts,
                seconds=draft["seconds"],
                batch=draft.get("batch"),
                html=sha(html.encode()) if html else None,
            )
        batches = {x["batch"] for x in report[key].values() if x["batch"]}
        require(len(batches) <= 1, key + " 批次不匹配")
        blind["cases"][key] = public
        secret["cases"][key] = hidden

    dest.mkdir(mode=0o700)
    private = dest / "sealed"
    private.mkdir(mode=0o700)
    payload = json.dumps(blind, ensure_ascii=False).replace("<", r"\u003c")
    page = (HERE / "review.html").read_text().replace("/*DATA*/", payload).encode()
    secret["page"] = sha(page)
    (private / "paired").mkdir(mode=0o700)
    for case, entries in secret["cases"].items():
        for meta in entries.values():
            name = f"{case}-{meta['side']}.json"
            raw = (source / name).read_bytes()
            require(sha(raw) == meta["sha256"], case + " 原稿已变更")
            (private / "paired" / name).write_bytes(raw)
    (dest / "review.html").write_bytes(page)
    (private / "key.json").write_text(json.dumps(secret, ensure_ascii=False, indent=2))
    (private / "checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    for side in SIDES:
        rows = [item[side] for item in report.values()]
        print(
            side,
            "generated",
            sum(bool(r["html"]) for r in rows),
            "charts",
            sum(r["charts"] for r in rows),
            "checked",
            sum(r["checked"] for r in rows),
            "other",
            sum(len(r["other"]) for r in rows),
            "flagged",
            sum(bool(r["issues"]) for r in rows),
            "median seconds",
            median(r["seconds"] for r in rows),
        )


def text(row, name):
    v = row.get(name)
    require(isinstance(v, str) and v.strip(), "请填写 " + name)
    return v.strip()


def choice(row, name, options):
    value = text(row, name)
    require(value in options, "无效选项 " + name)
    return value


def integer(row, name, limit):
    v = text(row, name)
    require(re.fullmatch(r"[0-9]{1,3}", v) and int(v) <= limit, "数值超出范围 " + name)
    return int(v)


def assess(row, label, article, slots):
    prefix = label + "."
    facts = choice(row, prefix + "facts", ["pass", "fail", "unknown"])
    answer = choice(row, prefix + "answer", ["yes", "no"])
    lead = choice(row, prefix + "lead", ["yes", "no"])
    marks = {
        name: dict(points=integer(row, prefix + f"m{i}", limit), reason=text(row, prefix + f"r{i}"))
        for i, (name, limit, _) in enumerate(DIMENSIONS)
    }
    total = sum(Mark.model_validate(mark).points for mark in marks.values())
    charts = [integer(row, prefix + f"chart{i}", article["charts"]) for i in range(len(slots))]
    direct = [c for c in charts if c]
    require(len(set(direct)) == len(direct), "同图不可重复采用")
    verified = facts == "pass" and not article["issues"]
    return dict(
        points=total,
        marks=marks,
        note=text(row, prefix + "note"),
        chart_choices=charts,
        id=article["id"],
        issues=article["issues"],
        verified=verified,
        facts=facts,
        answered=answer == "yes",
        qualified=verified and answer == "yes" and total >= 85,
        lead=answer == "yes" and lead == "yes",
        direct=len(direct),
    )


def tally(secret, ballot):
    protocol = plan()
    cases = protocol["cases"]
    require(
        secret["protocol"] == digest(protocol)
        and secret["rubric"] == RUBRIC
        and ballot.get("rubric") == RUBRIC
        and ballot.get("run") == secret["run"]
        and ballot.get("final") is True,
        "不是本轮完成的主编评审",
    )
    require(set(cases) == set(secret["cases"]) == set(ballot["rows"]), "请保留全部题目")
    results = {}
    times = {s: [] for s in SIDES}
    for key, task in cases.items():
        row = ballot["rows"][key]
        articles = secret["cases"][key]
        require(
            set(articles) == set("AB")
            and {v["side"] for v in articles.values()} == set(SIDES)
            and row.get("ids") == {k: v["id"] for k, v in articles.items()},
            key + " 稿件不匹配",
        )
        why = text(row, "why")
        mode = choice(row, "mode", ["review", "missing"])
        if mode == "missing":
            require(row.get("winner") in (None, "", "missing"), key + " 缺测不能判胜")
            results[key] = dict(winner="missing", why=why, unpaired=why)
            continue
        require(all(v["available"] for v in articles.values()), key + " 缺稿不能判胜")
        pick = choice(row, "winner", ["A", "B", "tie"])
        outcome = dict(winner=articles[pick]["side"] if pick != "tie" else "tie", why=why)
        for label, v in articles.items():
            outcome[v["side"]] = assess(row, label, v, task["slots"])
        if choice(row, "timed", ["yes", "no"]) == "yes":
            outcome["target"] = text(row, "target")
            for label, v in articles.items():
                minutes = text(row, label + ".minutes")
                require(re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,2})?", minutes), key + " 编辑分钟无效")
                times[v["side"]].append(Decimal(minutes))
                outcome[v["side"]]["minutes"] = float(minutes)
        else:
            outcome["unpaired"] = text(row, "untimed")
        results[key] = outcome

    stats = {}
    for side in SIDES:
        included = [r[side] for r in results.values() if side in r]
        stats[side] = {
            name: sum(r[name] for r in included)
            for name in ("verified", "answered", "qualified", "lead", "direct")
        }
        stats[side]["wins"] = sum(r["winner"] == side for r in results.values())
        stats[side]["median_minutes"] = float(median(times[side])) if times[side] else None
    base = median(times["base"]) if times["base"] else None
    c = stats["candidate"]
    pairs = len(times["base"])
    reduction = (base - median(times["candidate"])) / base if base else None
    slots = sum(len(t["slots"]) for t in cases.values())
    gates = dict(
        facts=c["verified"] == len(cases),
        quality=c["qualified"] >= 17,
        wins=c["wins"] >= 14,
        lead=c["lead"] >= 18,
        charts=c["direct"] * 100 >= 85 * slots,
        time=None if reduction is None else reduction >= Decimal("0.30"),
    )
    return dict(
        run=secret["run"],
        rubric=RUBRIC,
        total=len(cases),
        slots=slots,
        missing=sum(r["winner"] == "missing" for r in results.values()),
        ties=sum(r["winner"] == "tie" for r in results.values()),
        pairs=pairs,
        unpaired=len(cases) - pairs,
        reduction=float(reduction) if reduction is not None else None,
        stats=stats,
        gates=gates,
        cases=results,
    )


if __name__ == "__main__":
    os.umask(0o077)
    action, first, second = sys.argv[1:]
    if action == "pack":
        package(Path(first), Path(second))
    elif action == "tally":
        dest = Path(first)
        key = read(dest / "sealed/key.json")
        require(key["page"] == sha((dest / "review.html").read_bytes()), "评审页已变更")
        for case, entries in key["cases"].items():
            for meta in entries.values():
                raw = dest / "sealed" / "paired" / f"{case}-{meta['side']}.json"
                require(sha(raw.read_bytes()) == meta["sha256"], case + " 原稿已变更")
        result = tally(key, read(Path(second)))
        with (dest / "sealed/result.json").open("x") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    else:
        raise SystemExit("pack SOURCE DEST | tally DEST FINAL_JSON")
