"""Tiny synthetic counterexamples for editorial review, independent of scored cases."""
from collections import defaultdict
from fractions import Fraction
from itertools import product, takewhile
import re

from quantpact.daily_check import recheck
from quantpact.daily_evidence import bind
from quantpact.daily_recipes import compute
from test_daily_recipes import batch, study, topic


DATES = [f"2025-01-{day:02}" for day in range(1, 21)]
A, B, C, D = (f"60000{i}.SH" for i in range(4))


def evidence(recipe, days):
    issue, data = batch(days)
    selected = topic(recipe)
    proof = bind(issue, selected, compute(issue, selected, data), recheck(issue, selected, data))
    cases = next(c.detail for c in proof.checks if c.id == "counterexamples")
    return {f.id: f for f in proof.facts}, cases


def ratio(fact):
    return int(fact.numerator), int(fact.denominator)


def test_common_membership_removal_and_addition():
    left, right = DATES[:2]
    for a, b, out, x, y, new in product((0, 1), repeat=6):
        days = {
            left: {A: [10, 10-a, 1], B: [10, 10-b, 1], C: [10, 10-out, 1]},
            right: {A: [10+x, 10, 2], B: [10+y, 10, 2], D: [10+new, 10, 2]},
        }
        facts, _ = evidence("volume_breadth", days)
        assert facts["entered"].value == facts["exited"].value == "1"
        prior = ratio(facts[f"up_share_{left}"])
        kept = ratio(facts["common_prior_share"])
        current = ratio(facts["common_up_share"])
        full = ratio(facts["up_share"])
        assert (prior, kept) == ((a+b+out, 3), (a+b, 2))
        assert (current, full) == ((x+y, 2), (x+y+new, 3))
        if not out:
            assert (Fraction(*kept) > Fraction(*prior)) == (prior[0] > 0)
        if new:
            assert (Fraction(*full) > Fraction(*current)) == (current[0] < current[1])


def test_empty_intersection_has_no_share():
    days = {DATES[0]: {A: [10, 10, 1]}, DATES[1]: {B: [10, 10, 2]}}
    facts = study("volume_breadth", days, expected="missing")
    assert facts["common_count"]["value"] == "0"
    assert {"common_up_share", "common_prior_share"}.isdisjoint(facts)


def test_eligible_and_up_overlap_bounds():
    universe = (A, B, C)
    n = len(universe)
    groups = [{c for c, flag in zip(universe, flags) if flag} for flags in product((0, 1), repeat=n)]
    overlaps = defaultdict(set)
    for eligible, up in product(groups, repeat=2):
        # D keeps earlier days nonempty when no current name has a full history.
        history = eligible or {D}
        days = {d: {c: [11, 11, 1] for c in history} for d in DATES[:-2]}
        days[DATES[-2]] = {c: [9 if c in up else 10, 11, 1] for c in history}
        days[DATES[-1]] = {c: [10, 9 if c in up else 10, 1] for c in universe}
        if eligible:
            recipe = "indicator_explainer" if len(eligible) < n else "ma20_breadth"
            facts, _ = evidence(recipe, days)
            assert ratio(facts["coverage"]) == (len(eligible), n)
            assert ratio(facts["up_share"]) == (len(up), n)
            assert ratio(facts["ma_share"]) == (0, len(eligible))
        else:
            study("ma20_breadth", days, expected="missing")
        overlaps[len(eligible), len(up)].add(len(eligible & up))
    for (e, u), counts in overlaps.items():
        assert counts == set(range(max(0, e+u-n), min(e, u)+1))
        assert (len(counts) == 1) == (e in (0, n) or u in (0, n))


def streak_evidence(flags):
    days = {}
    price = 10
    for i, flag in enumerate(flags):
        days[DATES[i]] = {A: [11+i, 10+i, 1], B: [price+flag, price, 1]}
        price += flag
    return evidence("breadth_streak", days)


def test_frequency_streak_and_followup_dates():
    runs = defaultdict(set)
    dates = DATES[:6]
    for flags in product((0, 1), repeat=len(dates)):
        facts, cases = streak_evidence(flags)
        frequencies = ratio(facts["first_half_share"]), ratio(facts["last_half_share"])
        assert frequencies == ((sum(flags[:3]), 3), (sum(flags[3:]), 3))
        length = sum(takewhile(bool, reversed(flags)))
        assert int(facts["streak"].value) == length
        assert facts["streak"].comparison == (dates[-length] if length else None)
        runs[frequencies].add(length)

        daily = {f.as_of: ratio(f) for f in facts.values() if f.id.startswith("up_share")}
        assert daily == {d: (1+flag, 2) for d, flag in zip(dates, flags)}
        pairs = [(a, b) for a, b in zip(dates, dates[1:]) if daily[a] == (2, 2)]
        failed = [a for a, b in pairs if daily[b] == (1, 2)]
        assert int(facts["events"].value) == sum(flags)
        assert int(facts["observed"].value) == len(pairs)
        assert re.findall(r"\d{4}-\d{2}-\d{2}", cases) == [dates[0], dates[-1], *failed]
    assert runs[(2, 3), (2, 3)] == {0, 1, 2}


def test_final_trigger_without_followup():
    facts, cases = streak_evidence((0, 0, 1))
    assert facts["events"].value == "1"
    assert facts["observed"].value == "0"
    assert "rebound_share" not in facts
    assert "未发现" in cases
