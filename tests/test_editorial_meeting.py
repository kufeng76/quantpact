"""Public F regressions. No human content verdict is inferred from an exercise."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path

import pytest

from daily_support import _authorize, _published
from evaluations.r31.scenarios import sample
from evaluations.r32.fixtures import fixture
from evaluations.r32.meeting import SCENES, client_for, samples
from quantpact import daily_host, daily_mcp, editorial_meeting as desk, market, meeting_facts
from quantpact.common import checksum
from quantpact.daily_policy import OperatorSettings
from quantpact.research_api import ResearchError


@pytest.fixture(autouse=True)
def synthetic(monkeypatch):
    monkeypatch.setenv("QUANTPACT_MEETING_REHEARSAL", "1")


def choose(view, key):
    return next(c for c in view["cards"] if c["key"] == key)


def write(view, key, index=0, **fields):
    claim = choose(view, key)["claims"][index]
    return dict(action="写", stamp=view["stamp"], key=key, layout=dict(claim=claim, **fields))


def submit(view, action, **extra):
    return dict(action=action, stamp=view["stamp"], version=view["version"], **extra)


PEER = dict(isolation="独立会话",writer="演练主笔", reviewer="演练复核", basis="PRIVATE 独立复查逐股交集和反例", independent=True)


def test_reproduce_review_copy(tmp_path):
    actual = samples(tmp_path)
    assert actual == (Path(__file__).parents[1]/"evaluations/r32/meeting.html").read_text()
    assert actual.count("<article>") == 4 and "没有真的抽签" in actual
    assert all(word not in actual for word in ("PRIVATE", "SHA256", "K1", "M2", "A01", "D01", "600001", "参考编号"))


@pytest.mark.parametrize("scene,values,lead,conclusion", [
    (0,[1,1,0],"1 只平盘","均线比"), (1,[2,1,2],"换了 2 只","老面孔"),
    (2,[20,0,0,40,20,20],"20 只一次都没涨","不同的名字"), (3,[36,36],"平均能中 36 只","一只也没多猜中"),
])
def test_original_question_and_chart(tmp_path, scene, values, lead, conclusion):
    name, key, opts, _ = SCENES[scene]
    post = client_for(tmp_path/"market", fixture(name) if name.endswith("01") else sample(name))
    view = post(**write(post(),key,**opts))
    doc = view["article"]
    assert ["均线","名单","五期","抽签"][scene] in doc["title"]
    assert lead in doc["blocks"][0]["text"] and conclusion in doc["blocks"][-2]["text"]
    assert next(b["chart"]["values"] for b in doc["blocks"] if "chart" in b) == values
    assert ("竞争对手分析" in view["html"]) == (scene == 3)
    assert view["state"] == "写" and not view["publishable"]


def simulate(tmp_path, data):
    day = max(data["days"])
    def post(**req):
        return desk.run(tmp_path, req, dict(data,digest=checksum(data)), day,
                        generation=0, guard=lambda:0, channel="test", synthetic=True)
    return post


def matrix(hit):
    return dict(days={"2026-01-05":{str(i):["11" if i<600 else "9","10","0"] for i in range(1000)},
                      "2026-01-06":{str(i):["11" if (i<hit or 600<=i<1200-hit) else "9","10","0"] for i in range(1000)}})


def test_public_control_and_real_correction(tmp_path):
    data = matrix(360)
    post = simulate(tmp_path,data)
    start = post()
    with pytest.raises(ValueError):
        post(**write(start,"rate",lead="纠错"))
    a = post(**write(start,"rate"))
    assert "没看出差别" in a["html"] and "相差 0 个百分点" in a["html"]
    assert a["article"]["blocks"][1]["chart"]["values"] == [60,60]
    data.update(matrix(420))
    with pytest.raises(PermissionError):
        post(**submit(a,"复核",review=PEER))
    assert "article" not in post()
    b = post(**write(post(),"rate",lead="纠错"))
    assert "更正" in b["html"] and "相差 25 个百分点" in b["html"] and b["trace"]["corrected"]==1
    assert "现已撤回" in b["html"] and "没看出差别" in b["trace"]["previous_finding"]
    assert b["article"]["blocks"][2]["chart"]["values"] == [70,45]
    data["days"].pop("2026-01-05")
    gap = post()
    assert choose(gap,"rate")["suggest"] == "追" and not any(c["suggest"]=="写" for c in gap["cards"])
    with pytest.raises(ValueError):
        post(**dict(write(start,"rate"),stamp=gap["stamp"]))
    back = post(stamp=gap["stamp"],key="rate",action="追")
    assert "article" not in back and "交叉证据" in back["history"][-1]["reason"]


def test_review_restore_dedup_and_veto(tmp_path):
    post = simulate(tmp_path, fixture("D01"))
    v = post(**write(post(),"draw"))
    with pytest.raises(PermissionError):
        post(**submit(v,"终审"))
    with pytest.raises(PermissionError):
        post(**submit(v,"复核",review=dict(PEER,writer=" 演练复核")))
    for key, i, fields in [("draw",1,{}),("draw",1,dict(form="表格")),("rate",0,{}), (None,0,{})]:
        review = post(**submit(v,"复核",review=PEER))
        assert review["review"] == PEER
        done = post(**submit(review,"终审"))
        assert done["state"] == "终审" and "PRIVATE" not in done["html"]
        v = post(**(write(done,key,i,**fields) if key else dict(action="恢复",version=1,stamp=done["stamp"])))
        assert v["state"] == "写" and v["version"] > done["version"]
        with pytest.raises(PermissionError):
            post(**submit(review,"终审"))
    dropped = post(**write(v,"draw"))
    assert dropped["history"][-1]["action"] == "弃" and "重复" in dropped["history"][-1]["reason"]
    again = post(action="恢复",version=1,stamp=dropped["stamp"])
    veto = post(**submit(again,"否决"))
    assert "article" not in veto
    with pytest.raises(PermissionError):
        post(action="恢复",version=1,stamp=veto["stamp"])
    assert choose(veto,"draw")["suggest"] == "弃" and not choose(veto,"draw")["claims"]
    with pytest.raises(PermissionError):
        post(action="恢复",version=4,stamp=veto["stamp"])
    alternate = post(**dict(write(v,"draw",1,form="表格"),stamp=veto["stamp"]))
    assert "article" not in alternate and "否决" in alternate["history"][-1]["reason"]
    assert "article" not in post(**dict(write(v,"draw"),stamp=alternate["stamp"]))
    max(tmp_path.glob("*.json")).unlink()
    with pytest.raises(PermissionError):
        post()


def test_quiet_unknown_private_and_unverified(tmp_path):
    data = fixture("D01")
    data["days"]["2026-06-02"] = deepcopy(data["days"]["2026-06-01"])
    post = simulate(tmp_path,data)
    v = post()
    assert "article" not in v and choose(v,"turn")["suggest"] == "存"
    for i in range(2):
        v = post(action="存",key="turn",stamp=v["stamp"])
        assert "变化" in v["history"][-1]["reason"] and len(v["history"][-1]["related"]) == i
    for q in ["私人盈亏 PRIVATE", "风格切换了吗"]:
        v = post(action="追",question=q,gap="缺本人核实记录或分组口径",stamp=v["stamp"])
        assert "article" not in v and v["history"][-1]["question"] == q
    data.update(fixture("D01"))
    with pytest.raises(ValueError):
        post(action="写",key="draw",stamp=post()["stamp"],layout=dict(claim="我持仓 PRIVATE"))
    assert "PRIVATE" not in post(**write(post(),"draw"))["html"]


def test_excluded_and_recount(tmp_path, monkeypatch):
    data = sample("K1")
    days = data["days"]
    assert meeting_facts.count(days,max(days))["ma"]["missing"] == 1
    assert "ma" not in meeting_facts.count(days, sorted(days)[-2])
    monkeypatch.setattr(meeting_facts,"rising",lambda r:set())
    with pytest.raises(ValueError, match="复核"):
        simulate(tmp_path,data)()


def test_archived_story_only_with_live_grant(tmp_path,monkeypatch):
    pytest.importorskip("mcp")
    from test_research_memory import configure, confirm, grant, issue, memory, owner, PRIVATE
    configure(tmp_path, monkeypatch)
    root = tmp_path/"market"
    _, item = issue(root,monkeypatch,rolling=True)
    data = market.load(root)
    data["days"].pop("2026-11-18")
    data["days"]["2026-12-23"] = deepcopy(data["days"]["2026-12-22"])
    data["day_audit"] = market.capture_audit(data["days"],set(data["day_audit"]),data)
    saved = market.publish(root,dict(data,fetched="2026-12-23T16:15"))
    ref = memory.approve(root,item,grant(use="historical"))

    def post(**request):
        return desk.studio(root,dict(day="2026-12-23",digest=saved["digest"],request=request))
    assert not any(c["suggest"] == "写" for c in post()["cards"])
    approved = confirm(root,ref)
    v = post()
    key = v["cards"][0]["key"]
    assert key.startswith("history-")
    written = post(**write(v,key))
    assert all(t in written["html"] for t in ("历史专题","2026-12-22","6 段"))
    assert written["trace"]["reference"]["version"] == ref["version"]
    assert "成果第 " in written["html"]
    assert PRIVATE not in json.dumps(written,ensure_ascii=False) and ref["ref"] not in written["html"]
    owner(root,approved,"revoke",reason="停止引用")
    assert "article" not in post()
    with pytest.raises(PermissionError):
        post(**submit(written,"复核",review=PEER))


def test_daily_host_and_agent_separation(tmp_path,monkeypatch):
    pytest.importorskip("mcp")
    daily = tmp_path/"daily"
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT",str(daily))
    def model(**args):
        return asyncio.run(daily_mcp.call(tmp_path/"absent","daily_meeting",args))
    def host(**args):
        return daily_host.dispatch("settings",daily,"author","host:chosen",dict(action="meeting",value=args))
    first = model().structuredContent
    article = model(**write(first,"turn")).structuredContent
    assert article["synthetic"] and "html" not in article and "article" in article
    assert model(**submit(article,"终审")).isError and model(target="owner").isError
    assert not host()["history"]
    written = host(**write(host(),"turn"))
    assert "合成演练" in written["html"] and not (daily/"jobs.sqlite3").exists()
    OperatorSettings(daily).pause(True)
    assert model().isError
    with pytest.raises(PermissionError):
        host()
    assert not (tmp_path/"absent").exists()


def test_daily_live_rights_and_generation(tmp_path,monkeypatch):
    pytest.importorskip("mcp")
    from quantpact import daily_meeting
    monkeypatch.setenv("HOME",str(tmp_path))
    base = tmp_path/".local/share/quantpact"
    base.mkdir(parents=True,mode=0o700)
    root = base/"daily"
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT",str(root))
    _published(base)
    saved = market.publish(base/"market",fixture("D01"))
    from types import SimpleNamespace
    monkeypatch.setattr(daily_meeting,"published_issue",lambda *_:SimpleNamespace(
        as_of="2026-06-02",issue_day="2026-06-02",batch_digest=saved["digest"]))
    def call(account="author", **req):
        return daily_host.settings(root,account,"host:chosen",dict(action="meeting",value=req))
    _authorize(base,"local_research")
    with pytest.raises(PermissionError):
        call()
    settings = _authorize(base,"local_research","reader_draft")
    view = call()
    assert not view["synthetic"]
    assert asyncio.run(daily_mcp.call(base/"market","daily_meeting",{})).isError
    with pytest.raises(PermissionError):
        call("other")
    with pytest.raises(PermissionError):
        call(**write(view,"rate"))
    wrote = call(**write(call(),"rate"))
    settings.revoke("reader_draft")
    with pytest.raises((PermissionError, ResearchError)):
        call()
    _authorize(base,"local_research","reader_draft")
    assert "article" not in call()
    with pytest.raises(PermissionError):
        call(**submit(wrote,"复核",review=PEER))


@pytest.mark.parametrize("variable",["QUANTPACT_MEMORY_ACCOUNT","QUANTPACT_DAILY_ACCOUNT"])
def test_round_trip_recipient_invalidates_review_and_isolates_questions(tmp_path,monkeypatch,variable):
    post = client_for(tmp_path/"market",sample("K1"))
    monkeypatch.setenv("QUANTPACT_MEMORY_ACCOUNT","author")
    note = post(action="追",question="PRIVATE",gap="PRIVATE",stamp=post()["stamp"])
    v = post(**write(note,"ma"))
    done = post(**submit(post(**submit(v,"复核",review=PEER)),"终审"))
    assert done["state"] == "终审"
    monkeypatch.setenv(variable,"other")
    assert post()["history"] == []
    monkeypatch.setenv(variable,"author")
    assert "article" not in post()
    assert not any(h["restorable"] for h in post()["history"])

    root = tmp_path/"daily"
    monkeypatch.setenv("QUANTPACT_DAILY_ROOT",str(root))
    def host(alias,**args):
        return daily_host.settings(root,alias,"host:chosen",dict(action="meeting",value=args))
    a = host("a",**write(host("a"),"turn"))
    assert a["state"] == "写" and host("b")["history"] == []
    assert "article" not in host("a")


@pytest.mark.parametrize("price",["10","12"])
def test_draw_can_be_deterministic(tmp_path,price):
    data = fixture("D01")
    for row in data["days"]["2026-06-02"].values():
        row[0] = "8" if price=="10" else price
    post = simulate(tmp_path,data)
    html = post(**write(post(),"draw"))["html"]
    assert "同一个数" in html and "也可能低于平均数" not in html


def test_wrong_chart_cannot_pass_recomputed_aggregates(tmp_path,monkeypatch):
    post = simulate(tmp_path,fixture("D01"))
    draft = post(**write(post(),"draw"))
    deck = desk.meeting_copy.deck
    def changed(*args):
        cards = deck(*args)
        next(c for c in cards if c["key"] == "draw")["figures"][0]["values"][1] = 35
        return cards
    monkeypatch.setattr(desk.meeting_copy,"deck",changed)
    with pytest.raises(ValueError,match="图位"):
        post(**submit(draft,"复核",review=PEER))
