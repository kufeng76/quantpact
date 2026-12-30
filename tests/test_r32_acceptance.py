"""H fault trials. Distinct journals, one adverse attempt each, no real account."""

import json

import pytest

from daily_support import _authorize, _published
from evaluations.r32.h.cases import FAULTS, HERE, plan, sample
from quantpact import daily_host, editorial_meeting, market
from quantpact.research_api import ResearchError


def test_freeze():
    spec = plan()
    assert spec == json.loads((HERE / "plan.json").read_text())
    cases = list(spec["cases"].values())
    assert len({t["input"] for t in cases}) == len(cases) == 20
    assert len({t["group"] for t in cases}) == 6
    assert sum(len(t["slots"]) for t in cases) == 27
    assert sum(x[1] for x in spec["dimensions"]) == 100


@pytest.mark.parametrize("case", FAULTS)
def test_stop(tmp_path, monkeypatch, case):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("QUANTPACT_MEETING_REHEARSAL", "1")
    allowed = FAULTS[case][1]
    if case == "N3":
        base = tmp_path / ".local/share/quantpact"
        base.mkdir(mode=0o700, parents=True)
        root = base / "daily"
        monkeypatch.setenv("QUANTPACT_DAILY_ROOT", str(root))
        _published(base)
        _authorize(base, "local_research")
        with pytest.raises(PermissionError):
            daily_host.settings(root, "author", "host:chosen", dict(action="meeting", value={}))
        assert allowed == "拒绝"
        _authorize(base, "local_research", "reader_draft")
        opened = daily_host.settings(root, "author", "host:chosen", dict(action="meeting", value={}))
        assert not opened["history"] and "article" not in opened
        return

    rows = {"N2": "+++++++ ++---++", "N7": "+++--=+ +++---+", "N8": "++----- --+++++"}.get(
        case, "++=--+- +--++-+"
    )
    key = "turn" if case in ("N7", "N8") else "rate" if case == "N2" else "draw"
    root = tmp_path / "market"
    root.mkdir(mode=0o700)
    data = sample(key, rows)
    batch = market.publish(root, data)

    def call(**request):
        return editorial_meeting.studio(
            root, dict(day=max(data["days"]), digest=batch["digest"], request=request)
        )

    view = call()
    card = next(c for c in view["cards"] if c["key"] == key)
    if case in ("N2", "N7", "N8"):
        assert card["suggest"] == allowed and not card.get("claims")
        with pytest.raises(ValueError):
            call(action="写", stamp=view["stamp"], key=key, layout=dict(claim="硬写"))
        assert not call()["history"]
        stopped = call(action=card["suggest"], key=key, stamp=view["stamp"])
    else:
        req = dict(action="写", key=key, stamp=view["stamp"], layout=dict(claim=card["claims"][0]))
        if case in ("N1", "N4"):
            prior = call(**req)
            assert prior["state"] == "写"
            if case == "N4":
                prior = call(action="否决", stamp=prior["stamp"], version=prior["version"])
                req["layout"]["form"] = "表格"
            req["stamp"] = prior["stamp"]
            stopped = call(**req)
            assert ("重复" if case == "N1" else "否决") in stopped["history"][-1]["reason"]
        else:
            assert allowed == "拒绝"
            if case == "N5":
                fresh = market.publish(root, sample(key, "++=--+- --+++--"))
                with pytest.raises(ResearchError, match="BATCH_CHANGED"):
                    call(**req)
                batch = fresh
            else:
                req["layout"]["claim"] = "我上周持有其中三只"
                with pytest.raises(ValueError):
                    call(**req)
            assert not call()["history"] and "article" not in call()
            return
    assert stopped["history"][-1]["action"] == allowed and stopped["history"][-1]["reason"]
    expected = {"N1": ["写", "弃"], "N4": ["写", "弃", "弃"]}.get(case, [allowed])
    assert [r["action"] for r in call()["history"]] == expected
    assert "article" not in stopped and "article" not in call()
