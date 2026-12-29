import io
import json
from zipfile import ZipFile

import pytest
from test_studio import saved, start

from quantpact import editorial_review as reviews, studio_store


def check(facts="verified"):
    return dict(facts=facts, fact_note="核对样本和图表")


def sheet(decision="accept"):
    return dict(
        decision=decision,
        marks={k: dict(points=m, reason="仅主编可见" + k) for k, m, _ in reviews.DIMENSIONS},
    )


class Desk:
    def __init__(self, root, invalid=False):
        self.client, self.call, self.seed = start(root)
        if invalid:
            self.seed["doc"]["blocks"].append(dict(kind="paragraph", text="手写88只"))
        self.args = saved(self.call, self.seed)
        self.preview()

    def preview(self):
        self.result = self.call("preview", **self.args).json()
        return self.result

    def post(self, name, payload, code=200):
        r = self.call(
            name,
            **self.args,
            review=self.result["review"],
            revision=self.result["desk"]["revision"],
            payload=payload,
        )
        assert r.status_code == code, r.text[:180]
        if code == 200:
            self.result.update(r.json())
        return r.json()

    def export(self, code):
        r = self.call("export", **self.args, review=self.result["review"], checks=[True] * 3)
        assert r.status_code == code, r.text[:120]
        return r.json()

    def change(self, action, code=200):
        r = self.call(
            "preference",
            revision=self.result["desk"]["revision"],
            payload=dict(action=action, target=self.result["desk"]["items"][0]["seq"]),
        )
        assert r.status_code == code, r.text[:120]
        if code == 200:
            self.preview()


@pytest.mark.parametrize(
    "decision,facts,clear",
    [
        ("revise", "verified", True),
        ("reject", "verified", True),
        ("accept", "failed", False),
        ("accept", "unverified", False),
    ],
)
def test_high_score_does_not_override_hard_checks(tmp_path, decision, facts, clear):
    d = Desk(tmp_path)
    assert d.result["desk"]["current"] is None
    d.post("facts", check(facts))
    state = d.post("assessment", sheet(decision))["desk"]
    assert state["current"]["clear"] == clear
    assert state["current"]["total"] == 100 and not state["current"]["meets"]
    assert state["blocked"]
    d.export(409)


def test_program_flags_persist_with_perfect_marks(tmp_path):
    d = Desk(tmp_path, True)
    d.post("facts", check())
    state = d.post("assessment", sheet())["desk"]
    assert state["current"]["pending"] and not state["current"]["clear"]
    assert state["blocked"]
    d.export(409)


@pytest.mark.parametrize("value", [-1, 16, 1.5, True, "15", None])
def test_marks_reject_outside_scale_and_wrong_types(value):
    data = sheet()
    data["marks"]["选题"]["points"] = value
    with pytest.raises(ValueError):
        reviews.score(data)


@pytest.mark.parametrize("bad", ["missing", "unknown", "blank", "total"])
def test_each_grade_requires_evidence(bad):
    data = sheet()
    if bad == "missing":
        del data["marks"]["语言"]
    if bad == "unknown":
        data["marks"]["超纲"] = dict(points=0, reason="说明")
    if bad == "blank":
        data["marks"]["图表"]["reason"] = "  "
    if bad == "total":
        data["total"] = 100
    with pytest.raises(ValueError):
        reviews.score(data)


def test_threshold_is_not_permission(tmp_path):
    d = Desk(tmp_path)
    d.post("facts", check())
    data = sheet()
    data["marks"]["选题"]["points"] = 0
    assert d.post("assessment", data)["desk"]["current"]["meets"]
    data["marks"]["语言"]["points"] = 9
    assert not d.post("assessment", data)["desk"]["current"]["meets"]


def test_private_records_and_rechecks_bound_to_one_revision(tmp_path):
    d = Desk(tmp_path)
    assert d.result["stage"] == "原生初稿"
    old = d.result["review"]
    d.post("assessment", sheet("revise"))
    d.post("feedback", dict(kind="edit", text="仅限此文的修改"))
    assert d.call("export", **d.args, review=old, checks=[True] * 3).status_code == 409
    doc = d.seed["doc"]
    doc["title"] = "同一批股票"
    doc["blocks"].append(dict(kind="paragraph", text="补充对照 {{amount.diff}}。"))
    r = d.call("save", doc=doc, **d.args).json()
    assert (
        d.call("assessment", **d.args, review=d.result["review"], revision=2, payload=sheet()).status_code
        == 409
    )
    d.args["version"] = r["version"]
    state = d.preview()["desk"]
    assert d.result["stage"] == "调整稿"
    assert state["current"] is None and state["blocked"] and len(state["records"]) == 1
    assert "amount.diff" in state["delta"]["added"]
    d.post("resolve", dict(action="resolve", target=2, result="已更新导语"))
    d.post("facts", check())
    state = d.post("assessment", sheet())["desk"]
    assert state["current"]["meets"] and state["items"][0]["closed_version"] == 2
    assert state["records"][0]["stage"] == "原生初稿"
    key = d.export(200)["archive"]

    def download(kind):
        return d.call("download", kind=kind, archive=key).content

    packet = download("zip")
    with ZipFile(io.BytesIO(packet)) as z:
        meta = json.loads(z.read("私人审校/引用依据.json"))
        assert len(meta["editorial_review"]["history"]) == 5
        assert "主编认可" in z.read("私人审校/完整审校稿.md").decode()
    for kind in ("rich", "reader", "html"):
        content = download(kind).decode()
        assert all(t not in content for t in ["仅主编可见", "仅限此文", "已更新导语", "主编认可"])
    assert "仅主编可见" not in d.call("library").text
    d.post("assessment", sheet("reject"))
    d.export(409)
    assert download("zip") == packet
    studio_store.verify(tmp_path)


@pytest.mark.parametrize("effect,key", [("title-question", "title"), ("theme-ink", "theme"), ("remind", "")])
def test_confirmation_and_revocation_only_affect_new_articles(tmp_path, effect, key):
    d = Desk(tmp_path)
    note = "先提出读者问题"

    def fresh():
        return d.call("open", new=True).json()

    d.post("feedback", dict(kind="candidate", text=note, effect=effect))
    assert note not in str(fresh())
    d.change("confirm")
    new = fresh()
    assert new["preferences"][0]["text"] == note
    if key:
        assert new["current"][key] == ("ink" if key == "theme" else new["titles"][1])
    else:
        assert new["current"] == new["doc"]
    assert d.call("open", **d.args).json()["current"] == d.seed["doc"]
    d.change("confirm", 422)
    d.change("revoke")
    assert fresh()["current"] == d.seed["doc"] and not fresh()["preferences"]
    d.change("confirm", 422)


def test_no_direct_promotion_and_no_stale_overwrite(tmp_path):
    d = Desk(tmp_path)
    args = dict(**d.args, review=d.result["review"], revision=0)
    for kind in ["confirmed", "question", "edit"]:
        d.post("feedback", dict(kind=kind, text="只作记录", effect="theme-ink"), 422)
    d.post("feedback", dict(kind="question", text="行业会改变差距吗？"))
    assert d.call("assessment", **args, payload=sheet()).status_code == 409
    d.change("confirm", 422)
    d.post("resolve", dict(action="confirm", target=1), 422)
    assert "行业" in d.call("preferences").text
    d.post("resolve", dict(action="resolve", target=1, result="分行业复算"))
    assert d.result["desk"]["items"][0]["status"] == "resolved"
    assert not d.call("open", new=True).json()["preferences"]


def test_corruption_detected_and_wrong_batch_refused(tmp_path):
    d = Desk(tmp_path)
    assert (
        d.call(
            "assessment", **d.args, review=d.result["review"], revision=0, digest="old", payload=sheet()
        ).status_code
        == 409
    )
    d.post("feedback", dict(kind="edit", text="私人提醒"))
    d.post("assessment", sheet())
    folder = tmp_path / "editorial-reviews"
    first = sorted(folder.iterdir())[0]
    assert not first.stat().st_mode & 0o077
    assert (
        d.client.post("/api/market/studio/preference", headers={"X-QuantPact": "wrong"}, json={}).status_code
        == 403
    )
    first.unlink()
    with pytest.raises(ValueError):
        studio_store.verify(tmp_path)


def test_separate_fact_check_can_block_a_saved_grade(tmp_path):
    d = Desk(tmp_path)
    first = d.post("assessment", sheet())["desk"]
    assert first["check"] is None and first["blocked"]
    verified = d.post("facts", check())["desk"]
    assert verified["current"]["meets"]
    assert not verified["blocked"]
    failed = d.post("facts", check("failed"))["desk"]
    assert failed["current"]["total"] == 100 and not failed["current"]["meets"]
    d.post("assessment", dict(sheet(), facts="verified"), 422)
    d.export(409)


def test_changed_illustration_requires_fresh_review(tmp_path, monkeypatch):
    from quantpact import story_art

    d = Desk(tmp_path)
    d.post("facts", check())
    d.post("assessment", sheet())
    original = story_art.cover
    monkeypatch.setattr(story_art, "cover", lambda *args: original(*args) + b"changed")
    changed = d.preview()["desk"]
    assert changed["current"] is None and changed["check"] is None and changed["blocked"]
    d.export(409)


def test_research_followup_preserves_origin_and_is_not_a_preference(tmp_path):
    d = Desk(tmp_path)
    d.post("feedback", dict(kind="question", text="换个窗口是否一致？"))
    state = d.call(
        "preference", revision=1, payload=dict(target=1, action="resolve", result="已比较新的窗口")
    ).json()
    assert not state["active"]
    assert state["items"][0]["id"] == d.args["id"]
    assert state["items"][0]["status"] == "resolved"
    assert "已比较新的窗口" in d.preview()["worksheet"]
    assert "已比较新的窗口" not in d.result["reader"]


def test_replacement_preference_restores_previous_default(tmp_path):
    d = Desk(tmp_path)

    def change(seq, action):
        r = d.call(
            "preference", revision=d.result["desk"]["revision"], payload=dict(target=seq, action=action)
        )
        assert r.status_code == 200
        d.preview()

    for seq, theme in ((1, "ink"), (3, "light")):
        d.post("feedback", dict(kind="candidate", text="图表样式", effect="theme-" + theme))
        change(seq, "confirm")
        assert d.call("open", new=True).json()["current"]["theme"] == theme
    change(3, "revoke")
    assert d.call("open", new=True).json()["current"]["theme"] == "ink"
    d.post("feedback", dict(kind="candidate", text="这篇的标题", effect="title-question"))
    change(6, "dismiss")
    assert len(d.call("open", new=True).json()["preferences"]) == 1


def test_worksheet_is_blank_until_signed_and_escapes_feedback(tmp_path):
    d = Desk(tmp_path)
    assert "尚未评分" in d.result["worksheet"] and "主编认可" not in d.result["worksheet"]
    assert "待核实" in d.result["worksheet"]
    d.post("feedback", dict(kind="edit", text="<b>需要复验</b>"))
    assert "<b>" not in d.result["worksheet"]
    assert "&lt;b&gt;" in d.result["worksheet"]
    assert "需要复验" not in d.result["reader"]
