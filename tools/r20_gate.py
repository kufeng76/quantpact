"""Strict paired measurements, no discarded requests."""

from pathlib import Path
import json
import math
import statistics
import argparse
import sys

GROUPS = ("ordinary", "frozen", "revision")
KEYS = ("boards", "invalid", "board", "topics")


def require(ok):
    if not ok:
        raise ValueError("Invalid R20 evidence")


def stats(rows):
    require(len(rows) == 55)
    for i, (n, x) in enumerate(rows):
        require(n == i and type(x) in (int, float) and math.isfinite(x) and x > 0)
    times = sorted(x for _, x in rows[5:])
    return [statistics.median(times), times[47]]


def pair(a, b):
    for k in (
        "run",
        "workload",
        "iteration",
        "order",
        "inputs",
        "mode",
        "digests",
        "tool",
        "python",
        "machine",
        "lock",
        "probe",
    ):
        require(k in a and a[k] == b.get(k))
    require(a["python"] == "3.13.12" and a["mode"] == "unprobed")
    require(set(a["samples"]) == set(b["samples"]) == set(KEYS))
    out = {}
    for k in KEYS:
        x, y = stats(a["samples"][k]), stats(b["samples"][k])
        out[k] = (y[0] / x[0], y[1] / x[1], y[1])
    return out


def passed(key, rows):
    require(len(rows) == 3)
    p, q, t = map(statistics.median, zip(*rows))
    if key in ("boards", "invalid"):
        return (
            q <= 0.7
            and max(y for _, y, _ in rows) <= 1
            and (key != "invalid" or t <= 100)
        )
    return p <= 1.05 and q <= 1.10


def verify_ask(folder):
    groups = {}
    versions = {}
    run = None
    for group in GROUPS:
        values = {k: [] for k in KEYS}
        for i, order in enumerate(("AB", "BA", "AB")):
            a, b = [
                json.loads((folder / f"{group}-{i}-{side}.json").read_bytes())
                for side in "AB"
            ]
            if run is None:
                run = a["run"]
            for side, row in zip("AB", (a, b)):
                require(
                    row["run"] == run
                    and row["side"] == side
                    and row["workload"] == group
                    and row["iteration"] == i
                    and row["order"] == order
                )
                meta = [
                    row[k]
                    for k in (
                        "commit",
                        "source",
                        "path",
                        "python",
                        "executable",
                        "lock",
                        "machine",
                        "tool",
                        "probe",
                    )
                ]
                require(versions.setdefault(side, meta) == meta)
                require(
                    set(row["digests"]) == set(KEYS)
                    and all(len(v) == 64 for v in row["digests"].values())
                )
            for k, v in pair(a, b).items():
                values[k].append(v)
        groups[group] = {
            k: dict(ratios=rows, passed=passed(k, rows)) for k, rows in values.items()
        }
    require(
        versions["A"][0] == "1885f4055a9df28b66ed36a94d2ca91e830f5855"
    )
    return dict(
        run=run,
        versions=versions,
        groups=groups,
        passed=all(v["passed"] for g in groups.values() for v in g.values()),
    )


def identities(original, candidate):
    require(
        len(set(original)) == len(original) and len(set(candidate)) == len(candidate)
    )
    require(set(original) <= set(candidate))


def adopt(before, after):
    for values in (before, after):
        for n in ("20", "100", "500"):
            require(
                len(values[n]) == 3
                and all(0 < t and math.isfinite(t) for t in values[n])
            )
    return all(
        statistics.median(after[n])
        <= statistics.median(before[n]) * (0.75 if n == "500" else 1.10)
        for n in ("20", "100", "500")
    )


def decision(groups):
    require(set(groups) == {f"G{i}" for i in range(1, 9)})
    return "pass" if all(row["passed"] is True for row in groups.values()) else "fail"


def recovery_checks(recover, faults, extra, source):
    require(set(recover) == {"healthy", "gap", "crash", "large"})
    for row in recover.values():
        require(
            row["restore"] == "started"
            and row["coverage"] == "same"
            and row["unchanged"] is True
            and row["receipt_updated"] is True
            and row["r19"] is True
            and row["files"] > row["versions"] > 0
            and row["sources"] > 0
            and row["bytes"] > 0
            and row["restore_seconds"] > 0
            and row["coverage_seconds"] >= 0
        )
    require(recover["large"]["versions"] >= 500)
    require(faults["meta"]["source"] == source)
    outcomes = {
        "freeze": "started",
        "evidence": "started",
        "interrupted": "copied",
        "source": "unknown",
        "full": "failed",
        "receipt": "unknown",
        "coverage": "unknown",
    }
    for name, expected in outcomes.items():
        item = faults[name]
        require(
            item["ok"] is True and item["files"] > 0 and item["restore"] == expected
        )
    for n in (20, 100, 500):
        row = extra[str(n)]
        require(
            row["stale"] == 409 and row["version"] == n + 3 and row["reexport"] is True
        )
    records = extra["sources"]
    require(len(records) == 6)
    previous = 0
    for i in range(3):
        first, second = records[2 * i : 2 * i + 2]
        require(first["count"] == second["count"] == i + 2)
        require(previous < first["bytes"] == second["bytes"])
        require(all(math.isfinite(r["ms"]) and r["ms"] > 0 for r in (first, second)))
        previous = first["bytes"]


def joint(folder):
    from xml.etree import ElementTree as ET
    import re
    import hashlib
    import benchmark_r19 as prior
    import benchmark_versions as scale

    def read(name):
        return json.loads((folder / name).read_bytes())

    def text(name):
        return (folder / name).read_text()

    qa = verify_ask(folder / "ask")
    groups = {"G2": qa}
    versions = qa["versions"]
    for side in "AB":
        require(
            versions[side][7]
            == hashlib.sha256(
                Path(__file__).with_name("benchmark_r20.py").read_bytes()
            ).hexdigest()
        )
    from quantpact import research_questions

    matched = 0
    for name in GROUPS:
        x, y = [read(f"matrix/{name}-{side}.json") for side in "AB"]
        for row, side in zip((x, y), "AB"):
            require(
                row["workload"] == name
                and row["side"] == side
                and row["source"] == versions[side][1]
                and row["tool"] == versions[side][7]
                and row["commit"] == versions[side][0]
                and row["lock"] == versions[side][5]
                and row["path"] == versions[side][2]
                and row["executable"] == versions[side][4]
            )
        require(
            x["inputs"] == y["inputs"]
            and x["matrix"] == y["matrix"]
            and len(x["matrix"]) == 221
        )
        answers = x["matrix"]
        dates = {
            k.split("/")[0] for k in answers if re.match(r"^\d{4}-\d{2}-\d{2}/", k)
        }
        require(len(dates) == 5 and len(set(research_questions.SUPPORTED)) == 25)
        for day in dates:
            require(
                all(
                    answers[f"{day}/{key}"][0] == 200
                    for key in research_questions.SUPPORTED
                )
            )
        require(all(re.fullmatch("[0-9a-f]{64}", v[1]) for v in answers.values()))
        require(all(f"text/{i}/{j}" in answers for i in range(10) for j in range(4)))
        require(all(f"error/{i}/{j}" in answers for i in range(6) for j in range(6)))
        require(
            all(
                f"{fmt}/{key}" in answers
                for fmt in ("issue15", "feature14", "lead13", "series12", "base")
                for key in KEYS
            )
        )
        matched += len(answers)
    groups["G1"] = dict(passed=True, responses=matched)
    suite = folder / "suite"
    cases = [
        t for f in suite.glob("part*.xml") for t in ET.parse(f).findall(".//testcase")
    ]
    require(
        len(cases) > 715
        and not any(
            t.find(k) is not None
            for t in cases
            for k in ("error", "failure", "skipped")
        )
    )
    require(f"{len(cases)} passed without skips" in text("suite.log"))
    require(text("suite/head").strip() == versions["B"][0])
    graph = read("suite/imports.json")
    node = text("suite/node.log")
    passed_node = int(re.search(r"pass (\d+)\b", node)[1])
    require(
        passed_node >= 24
        and re.search(r"fail 0\b", node)
        and re.search(r"skipped 0\b", node)
    )

    def python_ids(path):
        return [
            s.strip()
            for s in text(path).splitlines()
            if s.startswith("tests/") and "::" in s
        ]

    base = python_ids("base-python.log")
    current = python_ids("suite/collected.log")
    actual = [
        case.attrib["classname"].replace(".", "/") + ".py::" + case.attrib["name"]
        for case in cases
    ]
    identities(base, current)
    identities(current, actual)
    require(len(base) == 715 and len(current) == len(actual))

    def node_ids(log):
        return re.findall(r"^ok [0-9]+ - (.+)$", log, re.M)

    old_ids = node_ids(text("base-node.log"))
    new_ids = node_ids(node)
    require(len(old_ids) == 21 and len(new_ids) == passed_node)
    identities(old_ids, new_ids)
    groups["G8"] = dict(
        passed=not graph["groups"] and not graph["mutual_pairs"],
        python=len(cases),
        node=passed_node,
        modules=graph["modules"],
    )
    for key in (
        "test_invalid_preset_skips_analysis",
        "test_precedence_matrix",
        "test_boards_exact_reply_without_full_analysis",
        "test_history_and_ties",
        "test_same_day_republish",
        "test_wrong_digest_and_missing_identity",
        "test_writer_during_final_inventory_cannot_invalidate_confirmation",
        "test_explicit_unconfirmed_export",
        "test_subset_does_not_restore_original_gap",
        "test_restore_never_crosses_batch",
        "test_every_version_reachable",
        "test_five_formats_sources",
        "test_scheduled_ten_days",
        "test_market_delay_is_not_watch_fetch_time",
        "test_history_outcomes_and_recheck",
        "test_two_processes",
        "test_lost_export_ack",
        "test_retry_is_one_save",
        "test_disable_and_unsafe",
        "test_disk_full_and_invalid",
        "test_daily_rollover_and_faults",
        "test_client_never_supplies_server_events",
        "test_restore_receipt_is_bound_to_manifest",
    ):
        require(any(t.attrib["name"] == key for t in cases))
    days = read("days.json")
    require(days["meta"]["source"] == versions["B"][1])
    ledger = days["report"]
    require(ledger["state"] == "ok")
    dates = set()
    for day in ledger["days"]:
        m = day["events"]["market"]
        if day["day"] in days["dates"]:
            w = day["events"]["watchlist"]
            require(m["results"] == {"ok": 2, "skipped": 1} and m["delay_ms"] == 24000)
            require(m["slots"] == {"1630": 1, "1730": 1, "1930": 1})
            require(w["queue_ms"] == 360000 and w["ms"] == 9000 and w["gap_ms"] == 0)
            require(m["published_days"] == [day["day"]])
            dates.add(day["day"])
    require(len(dates) == ledger["new_days"] == 10 and sorted(dates) == days["dates"])
    groups["G3"] = dict(passed=True, simulated_days=len(dates))
    cost = read("cost.json")
    require(cost["source"] == versions["B"][1])
    cost = {
        k: prior.times(cost[k], 100)["p95"] for k in ("enabled", "disabled", "health")
    }
    groups["G4"] = dict(
        passed=cost["enabled"] - cost["disabled"] <= 5 and cost["health"] <= 100, **cost
    )
    recover = read("recovery.json")
    recovery_checks(recover, read("faults.json"), read("extra.json"), versions["B"][1])
    for name, sizes_expected in (
        ("editor", range(10)),
        ("scalebrowser", (20, 100, 500)),
    ):
        lines = [
            row.split()
            for row in text(f"browser/{name}.log").splitlines()
            if not row.startswith("max ")
        ]
        require([int(item[0]) for item in lines] == list(sizes_expected))
        require(all(prior.positive(float(item[1])) for item in lines))
    sizes = scale.decision(folder / "versions")
    require(read("versions/decision.json") == json.loads(json.dumps(sizes)))
    for i in range(3):
        require(read(f"versions/{i}.json")["meta"]["source"] == versions["B"][1])
    # Experiments are admissible only against their own unmodified control.
    comparison = {}
    original = read("experiment-base/decision.json")
    for name in ("experiment-base", "experiment-one", "experiment-two", "versions"):
        calculated = scale.decision(folder / name)
        require(read(name + "/decision.json") == json.loads(json.dumps(calculated)))
        require(len({text(f"{name}/{i}.json") for i in range(3)}) == 3)
        if name.startswith("experiment-"):
            keys = [k for k in original if original[k]["trigger"]]
            require(keys)
            trial = read(name + "/decision.json")
            comparison[name] = {
                k: adopt(original[k]["p95"], trial[k]["p95"]) and trial[k]["passed"]
                for k in keys
            }
    # Retention is permitted only with unchanged R19 implementation.
    control = read("retention.json")
    require(
        control["baseline"]
        == control["candidate"]
        == hashlib.sha256(
            (
                Path(__file__).resolve().parents[1] / "src/quantpact/checkpoints.py"
            ).read_bytes()
        ).hexdigest()
    )
    groups["G5"] = dict(
        strategy="retain",
        comparison=comparison,
        passed=all(v["passed"] for v in sizes.values()),
        matrix=sizes,
        recovery=recover,
    )
    a, b = [read(f"replay-{tag}/metrics.json") for tag in ("r19", "r20")]
    for row, side in zip((a, b), "AB"):
        require(
            row["source"] == versions[side][1]
            and row["commit"] == versions[side][0]
            and row["lock"] == versions[side][5]
            and row["runs"] == 100
            and row["warmup"] == 5
        )
    failures = []
    concurrent = prior.concurrency(folder / "concurrency", failures, b)
    times = {}
    for name in prior.GROUPS:
        require(a[name]["digest"] == b[name]["digest"])
        runs = []
        for tag, run in zip(("r19", "r20"), (a, b)):
            row = read(f"locks-{tag}/{name}.json")
            require(
                row["group"] == name
                and row["probe"]
                == hashlib.sha256(Path(prior.__file__).read_bytes()).hexdigest()
            )
            values = prior.locks(row, dict(run, digest=run[name]["digest"]))
            for key in ("home", "preview", "export", "save"):
                values[key] = prior.times(run[name][key], 100 if key == "save" else 20)
            runs.append(values)
        times[name] = runs
        old, new = runs
        if new["hold"]["p95"] > min(200, old["hold"]["p95"] * 1.10):
            failures.append(name + "/lock")
    groups["G6"] = dict(passed=not failures, failed=failures, summary=concurrent)
    issues = []
    for name, (old, new) in times.items():
        for key in ("home", "save", "preview", "export"):
            p, q = old[key]["p50"] * 1.05, old[key]["p95"] * 1.10
            if key == "save":
                p, q = 65, min(q, 100)
            if key == "home" and name != "revision":
                q = min(q, 750)
            if new[key]["p50"] > p or new[key]["p95"] > q:
                issues.append(name + "/" + key)
    before, after = [read(f"replay-{tag}/cases.json") for tag in ("r19", "r20")]
    require(len(before) == 80 and before == after)
    watch = text("browser/watch.log").splitlines()
    require(
        set(watch)
        == {
            f"{w} {scenario} pass"
            for w in (320, 768, 1440)
            for scenario in (
                "manual",
                "background",
                "poll",
                "conflict",
                "late",
                "empty",
            )
        }
    )
    require(
        set(text("browser/ui.log").splitlines())
        == {
            f"{w} {topic} passed"
            for w in (320, 768, 1440)
            for topic in (
                "board",
                "volume",
                "history",
                "breadth",
                "conflict, stale, copy, recheck",
            )
        }
    )
    require(
        text("browser/diag.log").splitlines()
        == [f"{w} diagnostics passed" for w in (320, 768, 1440)]
    )
    require(len(watch) == 18 and all(line.endswith("pass") for line in watch))
    require(
        text("browser/ui.log").count("passed") == 15
        and len(list((folder / "browser").glob("ui-*.png"))) == 12
    )
    require(
        text("browser/order.log").splitlines()
        == [k + " passed" for k in ("save", "commit", "replace", "lost")]
    )
    require(
        "busy, busy, success" in text("browser/recovery.log")
        and "late conflict" in text("browser/late.log")
    )
    browser = sorted(read("browser/browser-times.json"))
    require(len(browser) == 40 and all(prior.positive(t) for t in browser))
    groups["G7"] = dict(
        passed=not issues and browser[37] <= 800,
        failed=issues,
        browser95=browser[37],
        times=times,
    )
    return groups


def verify(folder: Path) -> dict:
    require_files = folder / "ask"
    if not require_files.is_dir():
        raise ValueError
    groups = joint(folder)
    return dict(groups=groups, decision=decision(groups))


if __name__ == "__main__":
    from xml.etree.ElementTree import ParseError

    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["ask", "verify"])
    p.add_argument("--runs", type=Path, required=True)
    args = p.parse_args()
    try:
        result = verify_ask(args.runs) if args.action == "ask" else verify(args.runs)
        print(json.dumps(result))
        sys.exit(0 if result.get("passed", result.get("decision") == "pass") else 1)
    except (
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
        OverflowError,
        RecursionError,
        ParseError,
    ):
        sys.exit(2)
