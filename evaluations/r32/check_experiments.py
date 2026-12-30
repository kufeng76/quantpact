"""Check the frozen questions, answer key and MCP evidence without running research code."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

BASE = Path(__file__).parent


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def check(path):
    commitments = (BASE / "experiments.md").read_text()
    sealed = {k: json.loads((BASE / f"blind_{k}.json").read_text()) for k in ("questions", "answers")}
    for item in [*sealed.values(), sealed]:
        assert digest(item) in commitments
    jobs = json.loads((BASE / "submissions.json").read_text())
    calls = json.loads(path.read_text())["calls"]
    assert [r["tool"] for r in calls] == ["get_data_status", "describe_dataset", "prepare_dataset"] + [
        "run_research", "verify_research"] * 5
    assert len({r["batch_digest"] for r in calls}) == 1
    assert calls[1]["sdk"] == "1" and calls[2]["observations"] == 20
    assert len(jobs) == 5
    triples = zip(sealed["questions"]["items"], jobs, sealed["answers"]["items"], strict=True)
    for i, (q, job, key) in enumerate(triples):
        assert q["question"] == job["question"] and q["methodology"] == job["methodology"]
        run, replay = calls[3+2*i:5+2*i]
        assert run["code_digest"] == sha256(job["code"].encode()).hexdigest()
        assert run["attempt"] == replay["attempt"] == 2*i+1
        assert replay["replay_attempt"] == replay["attempts"] == 2*i+2
        assert run["synthetic"] and replay["synthetic"] and not run["local_only"]
        assert run["result"] == replay["result"] and replay["status"] == "matched"
        assert replay["method_review"]["status"] == "review_required"
        assert replay["method_review"]["issues"] == []
        result = replay["result"]
        assert q["id"] == key["id"] and result["dates"] == key["dates"]
        assert result["metrics"].keys() == key["metrics"].keys()
        for k, expected in key["metrics"].items():
            actual = result["metrics"][k]
            assert type(actual) in (int, float)
            if isinstance(expected, str):
                assert abs(actual - float(Fraction(expected))) <= 1e-9
            else:
                assert actual == expected
        print(q["id"], "matched")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "experiment_receipts.json")
