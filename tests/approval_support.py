"""Owner actions for tests with a locally bound mock draft destination."""

from quantpact.daily_host import settings
from quantpact.local_io import _write_json


def grant_draft(controller, account_id):
    from datetime import datetime, timedelta, timezone

    owner(
        controller,
        "grant",
        dict(
            action="account_draft",
            account_alias="author",
            account_id=account_id,
            basis="已核对本机测试账号",
            enabled=True,
            licensed=True,
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        ),
    )


def bind(controller, account_id="mock-demo"):
    _write_json(
        controller.policy.root / "mock-draft.json", {"account_alias": "author", "account_id": account_id}
    )


def owner(controller, action, value):
    return settings(controller.policy.root, "author", "host:chosen", dict(action=action, value=value))


def confirm(controller, ref, offer):
    from quantpact.daily_approval import DailyApproval

    return DailyApproval(controller).confirm(
        offer["view_event"], offer["account_alias"], **ref, content_hash=offer["content_hash"]
    )


def ready_draft(tmp_path, monkeypatch):
    from daily_support import _trusted, authorized_market, write

    monkeypatch.setenv("QUANTPACT_DAILY_ACCOUNT", "author")
    controller = _trusted(authorized_market(tmp_path, monkeypatch))
    job = controller.open()["job_id"]
    write(controller, job, 1, review=True)
    step = controller.prepare(job, 1, critique=True)
    material = step["material"]
    reply = dict(copy_digest=material["copy_digest"], reviewed=material["blocks"], objections=[])
    assert controller.submit(job, 1, "critique", step["request_id"], reply, isolated=True)["state"] == "ready"
    bind(controller)
    grant_draft(controller, "mock-demo")
    return controller, dict(job_id=job, revision=1)
