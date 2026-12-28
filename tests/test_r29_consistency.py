import json

import pytest
from evaluations.r29 import consistency as experiment


def test_fixed_input_comparison_excludes_missing_responses_and_checks_identity():
    work = experiment.inputs()
    class Script:
        def complete(self, step, call):
            wire = json.loads(step["prompt"].splitlines()[-1])
            return dict(reviewed=wire["reviewed"],objections=[dict(id=1001,code="scope")])
    rows = [experiment.read(Script(), c, d, i, *work[c,d]) for i,c,d in experiment.ORDER]
    assert all(r["exact"] and r["decision"] for r in experiment.summarize(rows))
    rows[4]["issues"][0]["code"] = "unsupported"
    rows[5]["issues"] = []
    del rows[6]["issues"]
    a,b,c,d = experiment.summarize(rows)
    assert not a["exact"] and a["decision"] and a["common_positions"] == 1 and a["common"] == 0
    assert not b["decision"] and not c["comparable"] and d["exact"]
    rows[7]["prompt_hash"] = "bad"
    for wrong in (rows,rows[:-1],list(reversed(rows))):
        with pytest.raises(ValueError):
            experiment.summarize(wrong)
