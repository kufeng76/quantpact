"""Exercise protected changes through the public model socket, re-review and score replay."""
import json
from copy import deepcopy

import pytest

from evaluations.r29 import quality
from quality_support import dispatch
from test_daily_study_flow import study_reply


@pytest.mark.parametrize("key,field,offset", [
    ("S1", "observation", None),
    ("V2", "chart.context.caption", 0),
    ("V1", "chart.context.caption", 0),
    ("M3", "chart.observation.caption", 1),
])
def test_protected_revision_against_the_bound_chart_and_experiment(workspace, key, field, offset):
    reads = []

    def reply(req):
        nonlocal offset
        result = study_reply(req)
        if req["stage"] != "critique":
            return result
        wire = json.loads(req["prompt"].splitlines()[-1])
        reads.append(wire)
        data = json.loads(result["text"])
        if len(reads) == 2:
            if offset is None:
                # The explicit gap window precedes the controlled experiment.
                offset, = (i for i, (_, text) in enumerate(wire["fields"][field]) if "只改末期" in text)
            target = wire["fields"][field][offset][0]
            data["objections"] = [dict(id=target, code="scope", basis="明确统计条件和分母。")]
        return result | dict(text=json.dumps(data))

    status, attempts = dispatch(reply, key)
    assert status == 0 and len(attempts) == 5
    assert [r["desk"] for r in reads] == ["facts","editor","facts","editor"]
    assert len({tuple(x["reviewed"]) for x in reads}) == 4
    first, second = reads[0], reads[2]
    assert first["copy_digest"] != second["copy_digest"]
    assert first["rendered"] == second["rendered"] and first["experiments"] == second["experiments"]
    fields = deepcopy(first["fields"])
    assert fields[field][offset] != second["fields"][field][offset]
    fields[field][offset] = second["fields"][field][offset]
    assert fields == second["fields"]
    folder = workspace/"normal"/key
    row = json.loads((folder/"result.json").read_text())
    assert row["protocol"] == 5
    quality.validate_redraft(folder, row)
    with pytest.raises(ValueError):
        quality.validate_redraft(folder, row | dict(protocol=4))
