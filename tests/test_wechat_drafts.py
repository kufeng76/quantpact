"""Synthetic published issues, isolated accounts and exclusively offline transports."""
import json

import pytest

from quantpact.daily_approval import DailyApproval
from quantpact.daily_jobs import JobError
from approval_support import bind, confirm, grant_draft, owner
from daily_support import _trusted


def approved(controller, ref):
    offer = owner(controller, "review_draft", ref)["offer"]
    service = DailyApproval(controller)
    approval = confirm(controller, ref, offer)
    return approval, service._bundle(**ref)


def test_timeout_after_accept_never_duplicates(ready):
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    offer = owner(controller, "review_draft", ref)["offer"]
    approval = confirm(controller, ref, offer)
    bundle = DailyApproval(controller)._bundle(**ref)
    accepted = []

    class Lost(MockDrafts):
        def add(self, article):
            accepted.append(super().add(article))
            raise TimeoutError("SENSITIVE")

    for worker in (controller, _trusted(controller.policy.root.parent)):
        receipt = sync_draft(approval, bundle, Lost(DailyApproval(worker), "mock-demo"))
        assert receipt.state == "sync_unknown" and receipt.media_id is None
        assert "SENSITIVE" not in str(receipt)
        with pytest.raises((PermissionError, JobError)):
            confirm(worker, ref, offer)
        status = owner(worker, "review_draft", ref)
        assert status["stage"] == "sync_unknown" and "offer" not in status
    assert len(accepted) == 1


def test_failed_second_image_needs_new_approval_and_reuses_prior_assets(ready):
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    approval, bundle = approved(controller, ref)
    sent = []

    class Reject(MockDrafts):
        def upload(self, image, cover):
            sent.append(image)
            if len(sent) == 3:
                return "https://mmbiz.qpic.cn.bad.example.com/fake"
            return super().upload(image, cover)

    client = Reject(DailyApproval(controller), "mock-demo")
    assert sync_draft(approval, bundle, client).state == "blocked"
    assert sync_draft(approval, bundle, client).state == "blocked"
    assert len(sent) == 3 and "失败" in owner(controller, "review_draft", ref)["reason"]
    fresh, bundle = approved(controller, ref)
    receipt = sync_draft(fresh, bundle, client)
    assert receipt.state == "saved_draft" and receipt.media_id.startswith("mock-")
    assert receipt.account_alias == "author" and receipt.revision == 1
    assert len(sent) == 5 and sent[2] == sent[3] and len(set(sent)) == 4


def test_readback_preserves_id_and_never_rebuilds_after_process_restart(ready):
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    approval, bundle = approved(controller, ref)

    class Offline(MockDrafts):
        def get(self, media_id):
            raise TimeoutError

    receipt = sync_draft(approval, bundle, Offline(DailyApproval(controller), "mock-demo"))
    assert receipt.state == "sync_unknown" and receipt.media_id
    current = owner(controller, "review_draft", ref)
    assert current["recheck"] and receipt.media_id in current["reason"]
    restarted = _trusted(controller.policy.root.parent)
    result = owner(restarted, "recheck_draft", ref)
    assert result["state"] == "saved_draft"
    assert receipt.media_id in owner(restarted, "review_draft", ref)["reason"]
    with restarted.jobs._tx(write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM mock_drafts").fetchone()[0] == 1


@pytest.mark.parametrize("change", ["grant", "account", "image", "expiry"])
def test_recheck_before_every_effect(ready, change):
    from quantpact.daily_policy import OperatorSettings
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    approval, bundle = approved(controller, ref)
    root = controller.policy.root
    sent = []

    class Change(MockDrafts):
        def upload(self, image, cover):
            sent.append(cover)
            if change == "grant":
                OperatorSettings(root).revoke("public_text")
            if change == "account":
                bind(controller, "mock-other")
            if change == "image":
                (root / "editions" / bundle.content_hash / "reader/02.png").write_bytes(b"bad")
            if change == "expiry":
                with controller.jobs._tx() as db:
                    db.execute("UPDATE jobs SET sync_until=0")
            return super().upload(image, cover)

    result = sync_draft(approval, bundle, Change(DailyApproval(controller), "mock-demo"))
    assert sent == [True] and result.state != "saved_draft"


def test_one_concurrent_writer_and_no_forged_receipt(ready):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    approval, bundle = approved(controller, ref)
    writing, done = Event(), Event()

    class Slow(MockDrafts):
        def add(self, article):
            writing.set()
            assert done.wait(20)
            return super().add(article)

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(sync_draft, approval, bundle, Slow(DailyApproval(controller), "mock-demo"))
        try:
            assert writing.wait(20)
            with pytest.raises(JobError):
                controller.jobs.record_receipt(ref["job_id"], 1, bundle.content_hash, "fake", lambda *_: True)
            second = _trusted(controller.policy.root.parent)
            assert sync_draft(approval, bundle, MockDrafts(DailyApproval(second), "mock-demo")).state != "saved_draft"
        finally:
            done.set()
        assert first.result().state == "saved_draft"
    with controller.jobs._tx(write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM mock_drafts").fetchone()[0] == 1


def test_channel_limits_before_any_transfer(ready):
    from quantpact.wechat_drafts import prepare
    controller, ref = ready
    files = controller.preview(**ref)
    raw = json.loads(files["article.json"])
    for change in [dict(title="长"*33), dict(byline="甲"*17), dict(summary="甲"*121),
                   dict(title="{{unresolved}}"), dict(title="私人记录"), dict(title="file:///secret"),
                   dict(blocks=raw["blocks"]*6)]:
        with pytest.raises(ValueError):
            prepare(files | {"article.json": json.dumps(raw | change)}, False)
    with pytest.raises(ValueError):
        prepare(files | {"01.png":files["01.png"].ljust(1_000_000, b"x")}, False)


def test_readback_accepts_style_filter_only():
    from quantpact.wechat_drafts import audit
    article = dict(article_type="news", title="市场", author="甲", digest="摘要",
                   thumb_media_id="COVER", content='<p style="color:red">文字</p><img src="a"><img src="b">')
    filtered = '<p>文字</p><img src="a"><img src="b">'
    assert audit(article, {"news_item": [article | {"content": filtered}]})
    for field in article:
        with pytest.raises(ValueError):
            audit(article, {"news_item": [article | {field: "误"}]})
    for html in [filtered.replace("文字", "文字!"), filtered.replace('"a"', '"b"'),
                 filtered.replace('<img src="a">', '')+'<img src="a">', filtered+'<script></script>',
                 filtered.replace("<p>", '<p style="display:none">')]:
        with pytest.raises(ValueError):
            audit(article, {"news_item":[article | {"content":html}]})
    with pytest.raises(ValueError):
        audit(article, {"news_item":[article, article]})


@pytest.fixture
def official(ready, monkeypatch):
    from pathlib import Path
    from quantpact import model_settings
    from quantpact.local_io import _write_json
    seed = json.loads((Path(__file__).parent / "fixtures/r29/wechat.json").read_text())
    binding = seed["binding"]
    controller, ref = ready
    root = controller.policy.root
    _write_json(root / "wechat-draft.json", binding)
    assert not owner(controller, "review_draft", ref).get("offer")
    (root / "mock-draft.json").unlink()
    grant_draft(controller, binding["account_id"])

    class Vault:
        def get_password(self, service, key):
            assert service == "QuantPact.Daily.WeChat" and key == "author"
            return json.dumps(dict(appid=binding["account_id"], secret="SENSITIVE_SECRET"))

    monkeypatch.setattr(model_settings, "vault", Vault)
    return controller, ref, seed


@pytest.mark.parametrize("failure", [None, "expired", "quota", "rejected", "redirect", "mismatch", "changed", "echo", "malformed", "filtered",
                                    "cover_display", "crop"])
def test_official_transport_only_after_explicit_binding(official, failure, caplog):
    import httpx
    from quantpact.wechat_drafts import OfficialDrafts, sync_draft
    controller, ref, seed = official
    offer = owner(controller, "review_draft", ref)["offer"]
    assert offer["route"] == "wechat" and "实际上传" in offer["declarations"][-1]
    approval = confirm(controller, ref, offer)
    service = DailyApproval(controller)
    bundle = service._bundle(**ref)
    calls, posted = [], []

    def handler(request):
        path = request.url.path
        calls.append(path)
        assert request.method == "POST" and request.url.host == "api.weixin.qq.com"
        assert request.url.scheme == "https"
        if path == "/cgi-bin/stable_token":
            assert json.loads(request.content) == dict(grant_type="client_credential", force_refresh=False,
                appid="wx0123456789abcdef", secret="SENSITIVE_SECRET")
            if failure == "redirect":
                return httpx.Response(307, headers={"Location":"https://example.org/"})
            if failure == "changed":
                bind(controller)
            return httpx.Response(200, json=seed["token"])
        assert request.url.params["access_token"] == "SENSITIVE_TOKEN"
        if path == "/cgi-bin/material/add_material":
            assert request.url.params["type"] == "image" and b'name="media"' in request.content
            return httpx.Response(200, json=seed["expired" if failure == "expired" else "cover"])
        if path == "/cgi-bin/media/uploadimg":
            if failure == "rejected":
                return httpx.Response(200, json=seed["rejected"])
            return httpx.Response(200, json=dict(url=f"http://mmbiz.qpic.cn/img/{len(calls)}?a=1&b=2"))
        if path == "/cgi-bin/draft/add":
            article, = json.loads(request.content)["articles"]
            posted.append(article)
            if failure == "quota":
                return httpx.Response(200, json=seed["quota"])
            if failure == "echo":
                return httpx.Response(200, json={"media_id": "SENSITIVE_TOKEN"})
            if failure == "malformed":
                return httpx.Response(503, json={"errmsg": "SENSITIVE"})
            return httpx.Response(200, json=seed["draft"])
        assert path == "/cgi-bin/draft/get" and json.loads(request.content) == seed["draft"]
        item = posted[0].copy()
        if failure == "mismatch":
            item["digest"] = "不同"
        if failure == "cover_display":
            item["show_cover_pic"] = 1
        if failure == "crop":
            item["cover_info"] = dict(crop_percent_list=[dict(ratio="1_1", x1=".8", y1=".8", x2="1", y2="1")])
        if failure == "filtered":
            import re
            item["content"] = re.sub(r' style="[^"]*"', "", item["content"])
        return httpx.Response(200, json={"news_item": [item]})

    client = OfficialDrafts(service, approval.account_id, transport=httpx.MockTransport(handler))
    caplog.set_level("DEBUG")
    receipt = sync_draft(approval, bundle, client)
    assert "SENSITIVE" not in str(receipt) + caplog.text + str(owner(controller, "review_draft", ref))
    if failure in {"mismatch", "cover_display", "crop"}:
        assert receipt.state == "sync_unknown" and receipt.media_id == "REMOTE_DRAFT"
    elif failure in {"malformed", "echo"}:
        assert receipt.state == "sync_unknown" and not receipt.media_id
    elif failure == "filtered":
        assert receipt.state == "saved_draft" and "样式" in receipt.reason
    elif failure:
        assert receipt.state == "blocked"
        assert len(calls) == dict(expired=2, quota=6, rejected=3, redirect=1, changed=1)[failure]
    else:
        assert receipt.state == "saved_draft" and receipt.media_id == "REMOTE_DRAFT"
        article, = posted
        assert article["thumb_media_id"] == "PERMANENT_COVER" and article["article_type"] == "news"
        html = article["content"]
        assert html.count("<img ") == 3 and "8.00亿元" in html and "SENSITIVE" not in html
        assert all(x not in html for x in ("{{", "data:", "file:", "manifest", "PRIVATE_SENTINEL"))
        for i in (3,4,5):
            assert f'https://mmbiz.qpic.cn/img/{i}?a=1&amp;b=2' in html
        current = owner(controller, "review_draft", ref)
        assert "模拟" not in current["reason"] and "REMOTE_DRAFT" in current["reason"]


def test_local_secure_setup_only_interactive(ready, monkeypatch):
    import sys
    from quantpact import model_settings, wechat_drafts
    controller, ref = ready
    root = controller.policy.root
    (root / "mock-draft.json").unlink()
    secrets = {}

    class Vault:
        def set_password(self, service, account, value):
            secrets[(service, account)] = value

    monkeypatch.setattr(model_settings, "vault", Vault)
    with pytest.raises(PermissionError):
        wechat_drafts.configure(root)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["author", "wx0123456789abcdef", "wx0123456789abcdef"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr("getpass.getpass", lambda _: "SENSITIVE_SECRET")
    wechat_drafts.configure(root)
    binding = root / "wechat-draft.json"
    assert not binding.stat().st_mode & 0o077 and "SENSITIVE" not in binding.read_text()
    assert json.loads(secrets["QuantPact.Daily.WeChat", "author"]) == dict(
        appid="wx0123456789abcdef", secret="SENSITIVE_SECRET")
    assert "offer" not in owner(controller, "review_draft", ref)
    grant_draft(controller, "wx0123456789abcdef")
    assert owner(controller, "review_draft", ref)["offer"]["route"] == "wechat"


def test_real_approval_requires_explicit_boolean_and_matching_vault(official, monkeypatch):
    import httpx
    from quantpact import model_settings
    from quantpact.local_io import _write_json
    from quantpact.wechat_drafts import OfficialDrafts, sync_draft
    controller, ref, seed = official
    path = controller.policy.root / "wechat-draft.json"
    for value in [False, 1, "true"]:
        _write_json(path, seed["binding"] | dict(allow_draft_upload=value))
        assert "offer" not in owner(controller, "review_draft", ref)
    _write_json(path, seed["binding"])
    approval, bundle = approved(controller, ref)

    class Other:
        def get_password(self, service, account):
            return json.dumps({"appid":"wx0000000000000000", "secret":"SENSITIVE"})

    monkeypatch.setattr(model_settings, "vault", Other)
    client = OfficialDrafts(DailyApproval(controller), approval.account_id,
                            transport=httpx.MockTransport(lambda _: pytest.fail("wrong account")))
    assert sync_draft(approval, bundle, client).state == "blocked"


def test_restart_after_lost_response_is_read_only_even_for_model(ready):
    import subprocess
    import sys
    from quantpact.daily_mcp import _dispatch
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    controller, ref = ready
    approval, bundle = approved(controller, ref)

    class Lost(MockDrafts):
        def add(self, article):
            super().add(article)
            raise TimeoutError

    sync_draft(approval, bundle, Lost(DailyApproval(controller), "mock-demo"))
    for operation in ("deliver", "recheck"):
        subprocess.run([sys.executable, "-I", "-m", "quantpact.wechat_drafts", operation],
                       input=approval.model_dump_json(), text=True, check=True, timeout=15)
    with controller.jobs._tx(write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM mock_drafts").fetchone()[0] == 1
    assert controller.jobs.view(ref["job_id"]).state == "sync_unknown"
    model = _dispatch(controller.jobs.market_root, "daily_open", {})
    assert "模拟" in model["reason"] and "fence" in model and "mock-demo" not in str(model)


def test_clock_reversal_or_expiry_during_final_check_invalidates_lease(ready, monkeypatch):
    controller, ref = ready
    approval, _ = approved(controller, ref)
    service = DailyApproval(controller)
    for jump in [-5, 301]:
        with monkeypatch.context() as patch:
            read = service._require_grants

            def cross_clock(issue, read=read, jump=jump):
                read(issue)
                patch.setattr(service.jobs, "clock", lambda: approval.confirmed_at + jump)

            patch.setattr(service, "_require_grants", cross_clock)
            with pytest.raises(PermissionError):
                service.verify(approval, route="mock", account_id="mock-demo")


@pytest.mark.parametrize("change", ["revoke", "expiry", "rebind"])
def test_handoff_after_transport_preparation_never_sends_stale_request(official, change):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import httpx
    from quantpact.daily_policy import OperatorSettings
    from quantpact.local_io import _write_json
    from quantpact.wechat_drafts import OfficialDrafts, sync_draft
    controller, ref, seed = official
    approval, bundle = approved(controller, ref)
    service = DailyApproval(controller)
    prepared, resume = Event(), Event()
    requests = []

    class Barrier(httpx.MockTransport):
        def __enter__(self):
            if len(requests) == 5:
                prepared.set()
                assert resume.wait(15)
            return super().__enter__()

    def handler(request):
        requests.append(request.url.path)
        if len(requests) == 1:
            return httpx.Response(200, json=seed["token"])
        if len(requests) == 2:
            return httpx.Response(200, json=seed["cover"])
        return httpx.Response(200, json=dict(url=f"https://mmbiz.qpic.cn/{len(requests)}"))

    client = OfficialDrafts(service, approval.account_id, transport=Barrier(handler))
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(sync_draft, approval, bundle, client)
        try:
            assert prepared.wait(20)
            if change == "revoke":
                OperatorSettings(service.policy.root).revoke("account_draft")
            elif change == "rebind":
                _write_json(service.policy.root / "wechat-draft.json",
                            seed["binding"] | {"account_id":"wx0000000000000000"})
            else:
                service.jobs.clock = lambda: approval.confirmed_at + 310
        finally:
            resume.set()
        assert job.result().state != "saved_draft"
    assert requests == ["/cgi-bin/stable_token", "/cgi-bin/material/add_material"] + ["/cgi-bin/media/uploadimg"]*3


@pytest.mark.parametrize("result", ["sync_unknown", "saved_draft"])
def test_previous_draft_receipt_read_only_with_current_batch(ready, monkeypatch, result):
    from datetime import datetime, timedelta
    from quantpact import daily_events
    from quantpact.common import ZONE
    from quantpact.daily_host import preview
    from quantpact.wechat_drafts import MockDrafts, sync_draft
    from daily_support import _published
    controller, ref = ready
    approval, bundle = approved(controller, ref)

    class Draft(MockDrafts):
        def get(self, media_id):
            if result == "sync_unknown":
                raise TimeoutError
            return super().get(media_id)

    receipt = sync_draft(approval, bundle, Draft(DailyApproval(controller), "mock-demo"))
    assert receipt.state == result and receipt.media_id
    from quantpact.daily_policy import Grant, OperatorSettings
    tomorrow = datetime.now(ZONE).replace(hour=8) + timedelta(days=1)
    OperatorSettings(controller.policy.root).set_grant(Grant(
        action="local_research", account_alias="author", basis="本机历史预览测试",
        licensed=True, enabled=True, expires_at=tomorrow + timedelta(days=1)))

    class Tomorrow(datetime):
        @classmethod
        def now(cls, zone):
            return tomorrow.astimezone(zone)

    monkeypatch.setattr(daily_events, "datetime", Tomorrow)
    inbox = owner(controller, "inbox", "session-test")
    assert inbox["job_id"] == ref["job_id"] and "上期" in inbox["reason"]
    view = owner(controller, "review_draft", ref)
    assert view["stage"] == "history" and not view["editable"] and not view["pending"]
    assert not view.get("recheck") and "offer" not in view
    assert all(word in view["reason"] for word in ("上期", "模拟", "mock-demo", receipt.media_id,
                                                   "不会自动重试" if result == "sync_unknown" else "已存草稿箱"))
    with pytest.raises((PermissionError, JobError)):
        owner(controller, "recheck_draft", ref)
    root = controller.policy.root
    assert receipt.media_id not in str(preview(root, "author", ref))
    _published(root.parent, offset=1)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        owner(controller, "review_draft", ref)
    day = approval.issue.issue_day
    rows = owner(controller, "draft_history", None)["receipts"]
    assert rows == [dict(day=day, revision=1, account_alias="author", account_id="mock-demo",
                        route="mock", media_id=receipt.media_id, state=result)]
    assert receipt.media_id not in str(owner(controller, "inbox", "session-test"))
    with pytest.raises((PermissionError, JobError)):
        owner(controller, "recheck_draft", ref)
    with pytest.raises((PermissionError, JobError)):
        from quantpact.daily_host import settings
        settings(root, "other", None, dict(action="draft_history", value=None))


def test_handoff_holds_locks_until_sent_and_fences_tls_expiry(official):
    import httpx
    from quantpact.local_io import refresh_lock, LockBusy
    from quantpact.wechat_drafts import OfficialDrafts, sync_draft
    controller, ref, seed = official
    service = DailyApproval(controller)
    approval, bundle = approved(controller, ref)
    events = []

    def handler(request):
        trace = request.extensions["trace"]
        for path in (service.policy.root, service.jobs.market_root):
            with pytest.raises(LockBusy), refresh_lock(path):
                pass
        if request.url.path.endswith("stable_token"):
            trace("http11.send_request_headers.started", {})
            trace("http11.send_request_body.started", {})
            trace("http11.send_request_body.complete", {})
            with refresh_lock(service.policy.root), refresh_lock(service.jobs.market_root):
                events.append("sent")
            return httpx.Response(200, json=seed["token"])
        service.jobs.clock = lambda: approval.confirmed_at + 301
        events.append("tls")
        trace("http11.send_request_headers.started", {})
        events.append("expired request sent")
        return httpx.Response(200, json=seed["cover"])

    client = OfficialDrafts(service, approval.account_id, transport=httpx.MockTransport(handler))
    assert sync_draft(approval, bundle, client).state != "saved_draft"
    assert events == ["sent", "tls"]


def test_same_alias_requires_fresh_grant_after_route_or_id_change(ready):
    from quantpact.daily_host import settings
    from quantpact.daily_policy import OperatorSettings
    from quantpact.local_io import _write_json
    controller, ref = ready
    root = controller.policy.root
    offer = owner(controller, "review_draft", ref)["offer"]
    (root / "mock-draft.json").unlink()
    for appid in ("wx0123456789abcdef", "wx0123456789abcdee"):
        grant = next(g for g in OperatorSettings(root).read()["grants"] if g["action"] == "account_draft")
        _write_json(root / "wechat-draft.json",
                    dict(account_alias="author", account_id=appid, allow_draft_upload=True))
        with pytest.raises(PermissionError):
            confirm(controller, ref, offer)
        assert not owner(controller, "review_draft", ref).get("offer")
        assert settings(root, "author", "host:chosen", {"action": "read"})["draft_target"] == appid
        with pytest.raises(PermissionError):
            owner(controller, "grant", grant)
        owner(controller, "grant", grant | {"account_id": appid})
        offer = owner(controller, "review_draft", ref)["offer"]
        assert offer["account_id"] == appid
