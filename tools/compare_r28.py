"""Run from each repository with python - reference|candidate < tools/compare_r28.py."""

import json
from argparse import ArgumentParser
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from quantpact import followup, market
from tools.benchmark_research import build_batch, freeze


def reference(root, data, day):
    """R27 only. Keep this projection independent of the candidate module."""
    view = market.analyze(data, day)
    facts = view["facts"]
    flow = view["turnover"]
    dates = sorted(d for d in data["days"] if d <= day)[-20:]
    return {
        "overview": {k: view[k] for k in
                     ("n", "up", "down", "flat", "amount", "indices", "limits", "bins")},
        "amount": asdict(facts["amount." + day]),
        "breadth": {"ratio." + d: asdict(facts["ratio." + d]) for d in dates},
        "ma20": [view["ma"], view["eligible"]],
        "turnover": [flow["ready"], flow["reason"], flow.get("tails", []),
                     {key: asdict(facts[key]) for key in flow["keys"]}],
        "boards": view["boards"],
        "followups": [{k: v for k, v in item.items() if k not in ("origin", "current", "live")}
                      for item in followup.tracked(root, data, day)],
    }


def candidate(root, data, day):
    from quantpact import research_api

    def read(tool):
        reply = research_api.query(root, tool, as_of=day, batch_digest=data["digest"])
        if reply["as_of"] != day or reply["batch_digest"] != data["digest"]:
            raise ValueError("Incorrect research batch or cutoff")
        json.dumps(reply, allow_nan=False)
        return reply["result"]

    overview = read("get_market_overview")
    amount = overview.pop("facts")["amount." + day]
    breadth = read("analyze_breadth")
    flow = read("analyze_turnover")
    return {
        "overview": overview,
        "amount": amount,
        "breadth": breadth["facts"],
        "ma20": [breadth["ma"], breadth["eligible"]],
        "turnover": [flow["ready"], flow["reason"], flow["tails"], flow["facts"]],
        "boards": read("analyze_boards")["boards"],
        "followups": read("get_followup_results")["items"],
    }


def decimal_string(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(type(value).__name__)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["reference", "candidate"])
    mode = parser.parse_args().mode
    with TemporaryDirectory(dir="var") as folder:
        root = Path(folder)
        data = build_batch(root)
        freeze(root, data)
        dates = sorted(data["days"])
        if mode == "candidate":
            from quantpact import research_api

            status = research_api.get_data_status(root)
            if status["result"]["dates"] != dates or status["batch_digest"] != data["digest"]:
                raise ValueError("Incorrect published batch")
        project = reference if mode == "reference" else candidate
        for day in dates:
            row = dict(day=day, batch=data["digest"], **project(root, data, day))
            print(json.dumps(row, sort_keys=True, default=decimal_string, allow_nan=False))


if __name__ == "__main__":
    main()
