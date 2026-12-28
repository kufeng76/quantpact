"""Author action in the isolated owner window. No account service is contacted."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from approval_support import bind, confirm, grant_draft, owner
from daily_support import _trusted

from quantpact.daily_host import preview
from quantpact.daily_jobs import JobError
from quantpact.daily_mcp import _dispatch
from quantpact.research_api import ResearchError


def test_model_text_cannot_approve(ready):
    from quantpact.daily_approval import DailyApproval
    controller, ref = ready
    job = ref["job_id"]
    digest = controller._required(job, 1, "edition")["bundle"]["content_hash"]
    for event in ("同意", {"isTrusted": True}, "0"*64):
        with pytest.raises((ValueError, PermissionError, JobError)):
            DailyApproval(controller).confirm(event, "author", job, 1, digest)
    with pytest.raises(JobError, match="APPROVAL_REQUIRED"):
        controller.jobs.begin_sync(job, 1, digest, lambda *_: True)
    assert "offer" not in preview(controller.policy.root, "author", ref)
    view = owner(controller, "review_draft", ref)
    offer = view["offer"]
    assert offer["content_hash"] == digest and offer["account_id"] == "mock-demo"
    assert view["stage"] == "ready" and len(view["images"]) == 4
    market = controller.jobs.market_root
    for name in ("daily_confirm", "confirm_draft", "daily_submit", "daily_view", "daily_edit"):
        with pytest.raises((ResearchError, ValueError)):
            _dispatch(market, name, ref | offer)
    for name, args in (("daily_open", {}), ("daily_view", ref)):
        reply = _dispatch(market, name, args)
        for value in (offer["view_event"], digest, "author", "mock-demo", "PRIVATE_SENTINEL"):
            assert value not in str(reply)
    with pytest.raises(ValueError):
        owner(controller, "confirm_draft", ref | offer | {"isTrusted": True})
    assert controller.jobs.view(job).state == "ready"


def test_only_one_confirmation_even_across_windows(ready):
    from quantpact.daily_approval import DailyApproval
    from quantpact.local_io import LockBusy
    controller, ref = ready
    offers = [owner(controller, "review_draft", ref)["offer"] for _ in range(2)]
    assert offers[0]["view_event"] != offers[1]["view_event"]

    def attempt(offer):
        try:
            return confirm(controller, ref, offer)
        except (PermissionError, JobError, LockBusy):
            return None

    with ThreadPoolExecutor(2) as pool:
        approval, = filter(None, pool.map(attempt, offers))
    assert approval.route == "mock" and approval.account_id == "mock-demo"
    assert controller.jobs.view(ref["job_id"]).state == "syncing"
    for offer in offers:
        assert attempt(offer) is None
    restart = _trusted(controller.policy.root.parent)
    service = DailyApproval(restart)
    assert service.pending(**ref) == approval
    assert service.verify(approval, route="mock", account_id="mock-demo").content_hash == approval.content_hash
    for route, account in [("wechat", "mock-demo"), ("mock", "mock-other")]:
        with pytest.raises(PermissionError):
            service.verify(approval, route=route, account_id=account)
    changed = approval.model_copy(update={"route": "wechat"})
    with pytest.raises(PermissionError):
        service.verify(changed, route="wechat", account_id="mock-demo")
    picture = controller.policy.root / "editions" / approval.content_hash / "reader" / "02.png"
    picture.write_bytes(picture.read_bytes() + b"!")
    with pytest.raises((ValueError, PermissionError)):
        service.verify(approval, route="mock", account_id="mock-demo")


def test_bind_account_revision_and_revocation_even_if_restored(ready):
    from quantpact.daily_policy import Grant, OperatorSettings
    controller, ref = ready
    root = controller.policy.root
    account = root / "mock-draft.json"
    account.unlink()
    assert not owner(controller, "review_draft", ref).get("offer")
    bind(controller, "wx0000000000000000")
    assert not owner(controller, "review_draft", ref).get("offer")
    bind(controller)
    offer = owner(controller, "review_draft", ref)["offer"]
    for wrong in (dict(account_alias="other"), dict(content_hash="a"*64)):
        with pytest.raises((PermissionError, JobError)):
            confirm(controller, ref, offer | wrong)
    bind(controller, "mock-other")
    with pytest.raises(PermissionError):
        confirm(controller, ref, offer)
    assert "offer" not in owner(controller, "review_draft", ref)
    grant_draft(controller, "mock-other")
    offer = owner(controller, "review_draft", ref)["offer"]
    settings = OperatorSettings(root)
    grant = next(g for g in settings.read()["grants"] if g["action"] == "account_draft")
    settings.revoke("account_draft")
    assert not owner(controller, "review_draft", ref).get("offer")
    settings.set_grant(Grant.model_validate_json(json.dumps(grant)))
    with pytest.raises(PermissionError):
        confirm(controller, ref, offer)
    offer = owner(controller, "review_draft", ref)["offer"]
    controller.revise(ref["job_id"], 1, dict(op="title", text="并列边界怎么读"))
    with pytest.raises((PermissionError, JobError)):
        confirm(controller, ref, offer)
    assert "offer" not in owner(controller, "review_draft", ref)
    assert "offer" not in owner(controller, "review_draft", ref | {"revision": 2})


def test_old_preview_expiry_replaced_batch_or_changed_cover(ready, monkeypatch):
    from quantpact.market import load, publish
    controller, ref = ready
    offer = owner(controller, "review_draft", ref)["offer"]
    with monkeypatch.context() as patch:
        original = controller.jobs.clock()
        patch.setattr(controller.jobs, "clock", lambda: original + 3600)
        with pytest.raises(PermissionError):
            confirm(controller, ref, offer)
    cover = controller.policy.root / "editions" / offer["content_hash"] / "reader" / "cover.png"
    original = cover.read_bytes()
    cover.write_bytes(original + b"tampered")
    with pytest.raises(ValueError):
        confirm(controller, ref, offer)
    cover.write_bytes(original)
    market = controller.jobs.market_root
    batch = load(market)
    next(iter(batch["days"][max(batch["days"])].values()))[0] = "11"
    verified_preview = controller.preview

    def replace_after_verification(*args):
        files = verified_preview(*args)
        publish(market, batch)
        return files

    monkeypatch.setattr(controller, "preview", replace_after_verification)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        confirm(controller, ref, offer)
    assert controller.jobs.view(ref["job_id"]).state == "ready"


def test_installed_owner_only_preview_and_receipt(ready, tmp_path):
    import os
    import subprocess
    import sys

    from tools.build_dsh_plugin import build_bundle

    controller, ref = ready
    installed = build_bundle(tmp_path / "daily", "daily")
    result = subprocess.run(["node", "--input-type=module", "-e", """
        import { apply } from './index.js';
        import assert from 'node:assert/strict';
        let service;
        const ctx = {provide(){}, set(k, v){service=v}, on(){}, get(){}};
        apply(ctx, {account:'author', python:process.env.PYTHON});
        const ref = {job_id:process.env.JOB, revision:1};
        const send = async (action, value, kind='owner') => JSON.parse(await service.settings.call({
            ctx:{invocation:{peer:{principal:{kind}}}}
        }, JSON.stringify({action, value})));
        assert.ok((await send('review_draft', ref, 'guest')).error);
        const view = await send('review_draft', ref);
        assert.ok(view.offer && view.reader && view.images, view.error);
        const {view_event, account_alias, content_hash} = view.offer;
        const value = {...ref, view_event, account_alias, content_hash};
        assert.ok((await send('confirm_draft', value, 'guest')).error);
        assert.ok((await send('confirm_draft', {...value,view_event:"同意"})).error);
        assert.deepEqual(await send('confirm_draft', value), {saved:true,state:'syncing',route:'mock'});
        assert.ok((await send('confirm_draft', value)).error);
        let current;
        for(let i=0;i<20;i++){
            current = await send('review_draft', ref);
            if(current.stage === 'saved_draft') break;
            await new Promise(resolve=>setTimeout(resolve,250));
        }
        assert.equal(current.stage, 'saved_draft');
        assert.ok(!current.offer && current.reader && current.reason.includes('模拟'));
    """], cwd=installed, capture_output=True, text=True, timeout=30,
        env={"HOME": str(tmp_path), "PATH": os.environ["PATH"], "PYTHON": sys.executable, "JOB": ref["job_id"],
             "TMPDIR": os.environ["TMPDIR"], "QUANTPACT_DAILY_ROOT": str(controller.policy.root)})
    assert not result.returncode, result.stderr
    assert controller.jobs.view(ref["job_id"]).state == "saved_draft"


def test_paused_replaced_disclosure_or_regranted_rights_require_new_confirmation(ready, monkeypatch):
    from quantpact import daily_approval
    from quantpact.daily_policy import Grant, OperatorSettings

    controller, ref = ready
    settings = OperatorSettings(controller.policy.root)
    offer = owner(controller, "review_draft", ref)["offer"]
    with monkeypatch.context() as patch:
        patch.setattr(daily_approval, "_DECLARATIONS", ("fake",))
        with pytest.raises(PermissionError):
            confirm(controller, ref, offer)
    settings.pause(True)
    with pytest.raises(PermissionError):
        owner(controller, "review_draft", ref)
    settings.pause(False)
    with pytest.raises(PermissionError):
        confirm(controller, ref, offer)
    offer = owner(controller, "review_draft", ref)["offer"]
    approval = confirm(controller, ref, offer)
    grant = next(g for g in settings.read()["grants"] if g["action"] == "account_draft")
    settings.revoke("account_draft")
    settings.set_grant(Grant.model_validate_json(json.dumps(grant)))
    with pytest.raises(PermissionError):
        daily_approval.DailyApproval(controller).verify(approval, route="mock", account_id="mock-demo")


def test_reopen_after_paused_job_and_restored_revision(ready):
    controller, ref = ready
    job = ref["job_id"]
    offer = owner(controller, "review_draft", ref)["offer"]
    controller.jobs.advance(job, "ready", 1, "pause")
    assert not owner(controller, "review_draft", ref).get("offer")
    controller.jobs.advance(job, "paused", 1, "resume")
    with pytest.raises(PermissionError):
        confirm(controller, ref, offer)
    offer = owner(controller, "review_draft", ref)["offer"]
    with pytest.raises((ValueError, JobError)):
        controller.revise(job, 1, dict(op="title", text="<button>同意</button>"))
    assert controller.revise(job, 1, dict(op="title", text="换个角度看并列")).revision == 2
    assert controller.revise(job, 2, dict(op="restore", revision=1)).state == "private_only"
    assert not owner(controller, "review_draft", ref | {"revision": 3}).get("offer")
    with pytest.raises((PermissionError, JobError)):
        confirm(controller, ref, offer)


@pytest.mark.parametrize("operation", ["confirm", "verify"])
def test_account_permission_expires_during_last_check(ready, monkeypatch, operation):
    from datetime import datetime, timedelta, timezone

    from quantpact import daily_approval
    from quantpact.daily_policy import Grant, OperatorSettings

    controller, ref = ready
    deadline = datetime.now(timezone.utc) + timedelta(minutes=3)
    OperatorSettings(controller.policy.root).set_grant(Grant(
        action="account_draft", account_alias="author", account_id="mock-demo", basis="测试", enabled=True, licensed=True,
        expires_at=deadline))
    offer = owner(controller, "review_draft", ref)["offer"]

    class Clock:
        now_at = deadline - timedelta(seconds=1)

        @classmethod
        def now(cls, zone):
            return cls.now_at.astimezone(zone)

    monkeypatch.setattr(daily_approval, "datetime", Clock)
    if operation == "confirm":
        preview_before = controller.preview
        check = controller.precheck

        def cross_deadline():
            issue = check()
            Clock.now_at = deadline
            return issue

        def render(*args):
            files = preview_before(*args)
            monkeypatch.setattr(controller, "precheck", cross_deadline)
            return files

        monkeypatch.setattr(controller, "preview", render)
        with pytest.raises(PermissionError):
            confirm(controller, ref, offer)
        assert controller.jobs.view(ref["job_id"]).state == "ready"
    else:
        approval = confirm(controller, ref, offer)
        service = daily_approval.DailyApproval(controller)
        read_pending = service.pending

        def pending(*args):
            result = read_pending(*args)
            Clock.now_at = deadline
            return result

        monkeypatch.setattr(service, "pending", pending)
        with pytest.raises(PermissionError):
            service.verify(approval, route="mock", account_id="mock-demo")
    assert Clock.now_at == deadline


def test_manual_owner_reopen_recovers_expired_sync_without_resending(ready):
    from quantpact.daily_policy import OperatorSettings
    controller, ref = ready
    root = controller.policy.root
    assert OperatorSettings(root).read()["automatic"] is None
    offer = owner(controller, "review_draft", ref)["offer"]
    approval = confirm(controller, ref, offer)
    with controller.jobs._tx() as db:
        db.execute("UPDATE jobs SET sync_until=0 WHERE id=?", (ref["job_id"],))
    restart = _trusted(root.parent)
    assert preview(root, "author", ref)["stage"] == "syncing"
    assert restart.jobs.view(ref["job_id"]).state == "syncing"
    for _ in range(2):
        result = owner(restart, "review_draft", ref)
        assert result["stage"] == "sync_unknown" and "待核对" in result["reason"]
        assert "offer" not in result
    assert restart.jobs.view(ref["job_id"]).state == "sync_unknown"
    with restart.jobs._tx(write=False) as db:
        records = db.execute("SELECT approval FROM draft_intents WHERE job=?", (ref["job_id"],)).fetchall()
        assert [json.loads(row["approval"])["intent_id"] for row in records] == [approval.intent_id]
