import json
import pytest
from quantpact import participants as audit, reference

DAY = "2025-02-13"


def test_swap_preserves_counts_but_changes_members(tmp_path):
    first = reference.collect(tmp_path, rehearse=True)
    swapped = reference.collect(tmp_path, rehearse=True, swap_suspension=True)
    restored = reference.collect(tmp_path, rehearse=True)
    ref = audit.read_participants(audit.PARTICIPANTS)
    assert first.digest == restored.digest != swapped.digest
    counts = reference.check(first, True)
    assert counts == reference.check(swapped, True) == reference.check(restored, True)
    assert not audit.participant_conflicts(first, ref)
    assert audit.participant_conflicts(swapped, ref) == (DAY,)
    cases = json.loads(audit.PARTICIPANTS.with_name("mock20_checks.json").read_bytes())["cases"]
    assert {r["day"]: r["expected"] for r in cases} == {d: counts[d] for d in audit.DAYS}


def test_reference_is_independent_and_exact(tmp_path):
    path = tmp_path / "ref.json"
    raw = audit.PARTICIPANTS.read_bytes()
    data = json.loads(raw)
    ref = audit.read_participants(audit.PARTICIPANTS)
    assert list(ref.cases) == list(audit.DAYS)
    assert list(map(len, ref.cases.values())) == [18, 19, 19, 20, 20]
    assert "SH699000" in ref.cases[DAY] and "SH699004" not in ref.cases[DAY]
    assert "SZ099005" in ref.cases["2025-02-14"] and "SZ099003" in ref.cases["2025-02-19"]
    codes, excluded = data["codes"], data["excluded"]
    for update in (dict(pool="PILOT20"), dict(codes=codes[:-1]), dict(codes=codes+["SH699020"]),
                   dict(codes=codes[:-1]+codes[:1]), dict(codes=["BAD"]+codes[1:]),
                   dict(excluded={}), dict(excluded={**excluded, "2025-01-01":[]}),
                   dict(excluded={**excluded, DAY: ["SZ099003", "SH699000"]}),
                   dict(excluded={**excluded, DAY: ["SH699004"]*2}),
                   dict(excluded={**excluded, DAY: ["SH699098"]})):
        path.write_text(json.dumps({**data, **update}))
        with pytest.raises(ValueError):
            audit.read_participants(path)
    path.write_bytes(b'{"pool":"MOCK20",' + raw[1:])
    with pytest.raises(ValueError):
        audit.read_participants(path)
