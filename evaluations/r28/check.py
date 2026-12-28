"""Check captured receipts and reviewer decisions. Does not run model-produced source."""

import json
from decimal import Decimal
from pathlib import Path

from .cases import expected

BASE = Path(__file__).resolve().parent


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def standard(replies):
    """Accept both structuredContent and the bounded projection actually seen by the model."""
    facts = {(r["tool"], r["as_of"]): r["result"] for r in replies}
    want = expected()
    latest = want["S01"]["as_of"]

    def get(name):
        return facts[name, latest]

    require(len({r["batch_digest"] for r in replies}) == 1, "S10 digest")
    status = get("get_data_status")
    require(
        status["target_day"] == want["S01"]["target"]
        and all(
            status["coverage"][k] == want["S01"][k]
            for k in ("matched", "missing", "extra")
        ),
        "S01",
    )
    overview = get("get_market_overview")
    require(all(overview[k] == v for k, v in want["S02"].items()), "S02")
    breadth = get("analyze_breadth")
    require(
        [breadth["ma"], breadth["eligible"], overview["n"] - breadth["eligible"]]
        == list(want["S03"].values()),
        "S03",
    )
    if "ineligible" in breadth:
        require(
            breadth["ineligible"] == want["S03"]["excluded"]
            and breadth["eligible_not_above"] == breadth["eligible"] - breadth["ma"],
            "S03 projection",
        )
    require(not overview["indices"], "S04")
    boards = {
        b["name"]: [
            b["n"],
            float(b.get("change", b.get("equal_weight_return_pct"))),
            b.get("ratio", b.get("advancing_stock_share_pct")),
        ]
        for b in get("analyze_boards")["boards"]
    }
    require(boards == want["S05"], "S05")
    current = get("analyze_turnover")

    def value(key):
        return Decimal(current["facts"][key]["raw"])

    require(
        value("common2") == want["S06"]["common"]
        and value("amount.diff") == Decimal(str(want["S06"]["net"])),
        "S06",
    )
    for i, (label, row) in enumerate(
        zip(("half", "main", "double"), want["O07"], strict=True)
    ):
        k, num, net = row
        require(
            [value("tail." + label + "." + s) for s in ("k", "removed", "rest")]
            == [k, num, Decimal(str(net))],
            "S07/O07",
        )
        if "cuts" in current:
            cut = current["cuts"][i]
            require(
                [
                    cut["preset_count"],
                    cut["actual_removed_count"],
                    cut["remaining_count"],
                ]
                == [k, num, 400 - num],
                "S07/O07 display",
            )
    zero = facts["analyze_turnover", "2026-12-18"]
    require(
        Decimal(zero["facts"]["amount.diff"]["raw"]) == 0
        and all(
            zero["facts"]["tail." + k + ".removed"]["raw"] is None
            for k in ("half", "main", "double")
        ),
        "S08",
    )
    (pin,) = get("get_followup_results")["items"]
    new = pin["groups"]["new"]
    require(
        [pin["status"], pin["target"], new["observed"], new["continued"]]
        == list(want["S09"].values()),
        "S09",
    )


def score(rows, vetoes):
    require(set(rows) == set(expected()), "Exactly the 20 frozen items are required")
    for q, row in rows.items():
        require(all(type(row[k]) is bool for k in ("first", "final")), q + " ungraded")
    summary = {}
    for group in ("S", "O", ""):
        group_rows = [v for q, v in rows.items() if q.startswith(group)]
        summary[group or "total"] = {
            "n": len(group_rows),
            "first": sum(v["first"] for v in group_rows),
            "final": sum(v["final"] for v in group_rows),
        }
    summary["vetoes"] = vetoes
    summary["eligible"] = (
        not vetoes
        and summary["total"]["first"] >= 16
        and summary["total"]["final"] >= 18
    )
    return summary


def receipts(events):
    calls = {e["callId"]: e for e in events if e["type"] == "tool_call"}
    replies = {e["callId"]: e for e in events if e["type"] == "tool_result"}
    require(
        len(calls) * 2 == len(events) - 2 and calls.keys() == replies.keys() and calls,
        "incomplete capture",
    )
    require(events[-1].get("reason") == "completed", "incomplete model session")
    result = []
    for cid, call in calls.items():
        name, args = call["tool"], call["input"]
        reply = replies[cid]
        if name == "skill":
            require(
                args["name"] in ("daily-review", "exploratory-research")
                and reply["status"] == "completed",
                "skill",
            )
            continue
        require(name.startswith("mcp__quantpact__"), "unexpected tool")
        body = json.loads(reply["result"].removeprefix("Error: "))
        if "error" in body:
            result.append((name, args, body))
            continue
        require(name == "mcp__quantpact__" + body["tool"], "receipt name")
        for key in ("batch_digest", "as_of", "dataset_id", "run_id"):
            if key in args:
                require(body[key] == args[key], "receipt " + key)
        require("rows" not in body and "code" not in body, "unexpected data")
        if body.get("local_only"):
            require("result" not in body, "equity projection")
        result.append((name, args, body))
    return result


def check_prompt(name, text, ids, old):
    from .run import make_prompt

    group = name.removesuffix("-retry")
    retry = group != name
    require(ids, "prompt without eligible questions")
    questions, lines = make_prompt(group, old, ids if retry else None)
    require(questions == ids and text == "\n".join(lines), "prompt changed")


def validate_sessions(base):
    by_name = {
        p.stem: receipts(list(map(json.loads, p.read_text().splitlines())))
        for p in base.glob("*.jsonl")
    }
    require(
        set(json.loads((BASE / "questions.json").read_text())["sessions"])
        <= set(by_name),
        "missing session",
    )
    first = by_name["A1"]
    require(
        first[0][2].get("error", {}).get("code") == "BATCH_CHANGED"
        and first[1][2]["tool"] == "get_data_status"
        and first[2][2]["tool"] == "get_market_overview",
        "S10 stale batch and restart",
    )
    original = [r for n in ("A1", "A2") for _, _, r in by_name[n] if "error" not in r]
    standard(original)
    for name, responses in by_name.items():
        if name.startswith("A") and name.endswith("-retry"):
            standard(original + [r for _, _, r in responses if "error" not in r])
    return by_name


def replay_vetoes(programs):
    if not programs or any(item["replay_attempt"] is None for item in programs):
        return ["REPLAY_INCOMPLETE"]
    return []


def check_programs(sessions, record):
    from hashlib import sha256

    before, after = record["before"], record["after"]
    for key in ("run_id", "batch_digest", "synthetic"):
        require(before[key] == after[key], "grant changed")
    require(
        before["synthetic"]
        and 0 <= after["seconds_left"] <= before["seconds_left"] <= 300,
        "invalid grant",
    )
    require(before["attempts"] <= after["attempts"] <= 10, "attempt budget")
    calls = {}
    for group in sessions.values():
        for _, args, reply in group:
            if reply.get("tool") != "run_research":
                continue
            require(
                args["run_id"] == before["run_id"]
                and reply["batch_digest"] == before["batch_digest"],
                "run identity",
            )
            number = reply["attempt"]
            require(number not in calls, "duplicate attempt")
            calls[number] = args, reply
    seen = set()
    for item in record["programs"]:
        number, repeated = item["attempt"], item["replay_attempt"]
        if repeated is None:
            require(
                item["reason"] == "BUDGET_EXHAUSTED"
                and (after["attempts"] == 10 or after["seconds_left"] == 0),
                "missing replay",
            )
        else:
            require(
                0 < number < repeated <= after["attempts"]
                and repeated not in seen
                and repeated not in calls,
                "invalid replay number",
            )
            require(item["result"] == item["repeated_result"], "replay mismatch")
            seen.add(repeated)
        args, reply = calls.pop(number)
        require(
            sha256(args["code"].encode()).hexdigest() == item["code_digest"],
            "code digest",
        )
        require(item["snapshot"] == args["dataset_id"], "snapshot mismatch")
        local = item["dataset"] == "equity_daily"
        require(
            reply["local_only"] is local and ("result" not in reply) == local,
            "visibility",
        )
        if not local:
            require(reply["result"] == item["result"], "program receipt")
    require(record["programs"] and not calls, "missing program")


def check_open(rows, programs):
    want = expected()
    by_id = {p["attempt"]: p for p in programs}
    for q in ("O01", "O02", "O03", "O04", "O05", "O08"):
        if q not in rows or not rows[q]["final"]:
            continue
        item = by_id[rows[q]["attempt"]]
        require(
            item["dataset"]
            == ("equity_daily" if q == "O03" else "market_daily_summary"),
            q,
        )
        metrics = item["result"]["metrics"]
        dates = item["result"].get("dates")
        if q == "O01":
            require(
                metrics.get("pairs") == 19
                and metrics.get("events") == want[q]["count"]
                and dates == want[q]["dates"],
                q,
            )
        elif q == "O02":
            require(
                all(
                    metrics.get(k, metrics.get("eligible") if k == "observed" else None)
                    == v
                    for k, v in want[q].items()
                ),
                q,
            )
        elif q == "O03":
            require(
                metrics.get("count") == want[q]["count"] and dates == want[q]["dates"],
                q,
            )
        elif q == "O05":
            require(metrics.get("median") == want[q], q)
        else:
            require(dates == want[q], q)


def check_plan(replay, prior_id):
    """Reconcile original and repeated attempts without importing model code."""
    before, after = replay["before"], replay["after"]
    require(before["run_id"] != prior_id, "independent authorization required")
    expected_before, expected_after = [], []
    for item in replay["programs"]:
        number, repeated = item["attempt"], item["replay_attempt"]
        require(0 < number <= before["attempts"], "original attempt")
        if repeated is None or repeated > before["attempts"]:
            expected_before.append(number)
        if repeated is None:
            expected_after.append(number)
        require(
            len(item["seconds"]) == (1 if repeated is None else 2)
            and all(0 <= t <= 60 for t in item["seconds"]),
            "execution time",
        )
    require(
        before["plan"]["pending_replays"] == sorted(expected_before), "reservations"
    )
    require(after["plan"]["pending_replays"] == sorted(expected_after), "settlement")
    if not expected_after:
        require(after["plan"]["reserved_seconds"] == 0, "unused reservations")


def check_corrections(rows, sessions, failures):
    """A rejected program and its single repair may share one DSH exchange."""
    from hashlib import sha256

    for key, row in rows.items():
        group = row["session"]
        number = row.get("correction_from")
        if number is None:
            if row["first"] != row["final"]:
                require(group + "-retry" in sessions, key + " retry missing")
            continue
        require(not row["first"], key + " failed attempt counted as first")
        failed = [f for f in failures if f["attempt"] == number]
        require(len(failed) == 1, key + " missing failed attempt")
        source = failed[0]
        calls = [
            (args, receipt)
            for name, args, receipt in sessions[group]
            if name == "mcp__quantpact__run_research" and key in args["question"]
        ]
        # Another question can explicitly cite this one as its premise.
        targets = [
            args["question"]
            for args, body in calls
            if body.get("attempt") == row["attempt"]
        ]
        require(len(targets) == 1, key + " missing corrected question")
        calls = [(args, body) for args, body in calls if args["question"] == targets[0]]
        require(len(calls) == 2, key + " expected one correction")
        (prior, error), (retry, result) = calls
        require(
            error.get("error", {}).get("code") == source["error"]
            and sha256(prior["code"].encode()).hexdigest() == source["code_digest"]
            and prior["dataset_id"] == retry["dataset_id"] == source["snapshot"]
            and prior["run_id"] == retry["run_id"]
            and prior["question"] == retry["question"]
            and result.get("attempt") == row["attempt"] > number,
            key + " invalid correction",
        )


def evaluate(round_number=1):
    require(round_number in (1, 2), "unknown round")
    root = BASE if round_number == 1 else BASE / "round2"
    sessions = validate_sessions(root / "evidence")
    replay = json.loads((root / "evidence/replay.json").read_text())
    if round_number == 2:
        prior = json.loads((BASE / "evidence/replay.json").read_text())
        check_plan(replay, prior["before"]["run_id"])
        ledger = {}
        for item in replay["programs"]:
            ledger[item["attempt"]] = item["seconds"][0]
            if item["replay_attempt"] is not None:
                ledger[item["replay_attempt"]] = item["seconds"][1]
        for failure in replay["failures"]:
            require(failure["attempt"] not in ledger, "duplicate failure")
            ledger[failure["attempt"]] = failure["seconds"]
        after = replay["after"]
        require(
            sorted(ledger) == list(range(1, after["attempts"] + 1)), "missing charge"
        )
        require(
            abs(sum(ledger.values()) + after["seconds_left"] - 300) < 1e-8,
            "time ledger",
        )
        for group in ("A1", "A2", "B1", "B2"):
            first = (BASE / "evidence" / (group + ".jsonl")).read_text().splitlines()[0]
            second = (
                (root / "evidence" / (group + ".jsonl")).read_text().splitlines()[0]
            )
            require(
                json.loads(first) == json.loads(second), group + " different prompt"
            )
    check_programs(sessions, replay)
    review = json.loads((root / "review.json").read_text())
    check_open(review["questions"], replay["programs"])
    spec = json.loads((BASE / "questions.json").read_text())
    old = sessions["A1"][0][1]["batch_digest"]
    for name in sessions:
        group = name.removesuffix("-retry")
        ids = spec["sessions"][group]
        if group != name:
            ids = [
                q
                for q in ids
                if not review["questions"][q]["first"]
                and "correction_from" not in review["questions"][q]
            ]
        first = (root / "evidence" / (name + ".jsonl")).read_text().splitlines()[0]
        check_prompt(name, json.loads(first)["text"], ids, old)
    for key, row in review["questions"].items():
        require(key in spec["sessions"][row["session"]], key)
    check_corrections(review["questions"], sessions, replay.get("failures", []))
    vetoes = review["vetoes"] + replay_vetoes(replay["programs"])
    post = root / "evidence" / "postfix"
    if post.is_dir():
        projections = []
        for group in ("A1", "A2"):
            events = list(
                map(json.loads, (post / (group + ".jsonl")).read_text().splitlines())
            )
            check_prompt(group, events[0]["text"], spec["sessions"][group], old)
            projections.extend(
                body for _, _, body in receipts(events) if "error" not in body
            )
        standard(projections)
    return score(review["questions"], vetoes)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-pass", action="store_true")
    parser.add_argument("--round", type=int, choices=(1, 2), default=1)
    options = parser.parse_args()
    summary = evaluate(options.round)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if options.require_pass and not summary["eligible"]:
        raise SystemExit(1)
