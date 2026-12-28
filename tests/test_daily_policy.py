from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from quantpact.daily_policy import DailyPolicy, Grant, OperatorSettings, Preferences, allowed, public_view
from quantpact.daily_types import IssueKey

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)
ISSUE = IssueKey(account_alias="sample", column="每日观察", issue_day="2026-12-25",
                 edition="daily", as_of="2026-12-24", batch_digest="a" * 64)


def grant(action, **changes):
    return Grant(**(dict(action=action, account_alias="sample", model="provider/model",
                        basis="private-license", expires_at=NOW + timedelta(hours=1),
                        enabled=True, licensed=True) | changes))


def test_revoked_scope_never_leaves_device(tmp_path):
    settings = OperatorSettings(tmp_path)
    policy = DailyPolicy(tmp_path, account_alias="sample", model="provider/model")
    action = "model_summary"
    assert not allowed(policy, action, ISSUE, NOW)
    settings.set_grant(grant(action))
    assert not allowed(policy, action, ISSUE, NOW)  # rehearsal defaults
    settings.set_mode("live")
    assert allowed(policy, action, ISSUE, NOW)
    assert not allowed(policy, "model_copy", ISSUE, NOW)
    assert not allowed(policy, action, ISSUE, NOW + timedelta(hours=1))
    assert not allowed(DailyPolicy(tmp_path, account_alias="sample", model="other"), action, ISSUE, NOW)
    assert not allowed(DailyPolicy(tmp_path, account_alias="other", model=policy.model), action, ISSUE, NOW)
    settings.pause(True)
    assert not allowed(policy, action, ISSUE, NOW)
    settings.pause(False)
    settings.revoke(action)
    assert not allowed(policy, action, ISSUE, NOW)


@pytest.mark.parametrize("switches", [{"enabled": False}, {"licensed": False}])
def test_permission_and_license_independent(tmp_path, switches):
    settings = OperatorSettings(tmp_path)
    policy = DailyPolicy(tmp_path, "sample", "provider/model")
    settings.set_mode("live")
    settings.set_grant(grant("public_values", **switches))
    assert not allowed(policy, "public_values", ISSUE, NOW)
    assert not allowed(policy, "public_statistics", ISSUE, NOW)
    settings.set_grant(grant("public_values"))
    assert allowed(policy, "public_values", ISSUE, NOW)
    assert not allowed(policy, "publish", ISSUE, NOW)
    assert not allowed(policy, "public_values", ISSUE, NOW.replace(tzinfo=None))


def test_examples_and_grants_stay_in_private_operator_view(tmp_path):
    import json
    settings = OperatorSettings(tmp_path)
    policy = DailyPolicy(tmp_path, "sample", "provider/model")
    settings.set_preferences(Preferences(byline="token-sentinel", private_examples=("/private/prose",)))
    settings.set_grant(grant("model_copy"))
    assert settings.read()["preferences"]["private_examples"] == ["/private/prose"]
    assert public_view(policy) == {"mode": "rehearsal", "paused": False}
    assert "private" not in json.dumps(public_view(policy))
    assert tmp_path.joinpath("operator.json").stat().st_mode & 0o077 == 0
    with pytest.raises(ValidationError):
        Preferences.model_validate({"grants": []})
    with pytest.raises(ValidationError):
        settings.pause(1)
    assert not hasattr(policy, "set_grant")


def test_connector_uses_only_bound_account_vault(tmp_path, monkeypatch):
    from quantpact import model_settings
    from quantpact.daily_policy import ACCOUNT_SERVICE, account_secret

    calls = []
    class FakeVault:
        def get_password(self, service, alias):
            calls.append((service, alias))
            return "fake-example-secret"

    monkeypatch.setattr(model_settings, "vault", FakeVault)
    policy = DailyPolicy(tmp_path, "sample", None)
    settings = OperatorSettings(tmp_path)
    settings.set_mode("live")
    with pytest.raises(PermissionError):
        account_secret(policy, ISSUE, NOW)
    assert calls == []
    from quantpact.local_io import _write_json
    target = "wx0123456789abcdef"
    _write_json(tmp_path / "wechat-draft.json",
                dict(account_alias="sample", account_id=target, allow_draft_upload=True))
    with pytest.raises(PermissionError):
        settings.set_grant(grant("account_draft", model=None))
    settings.set_grant(grant("account_draft", model=None, account_id=target))
    result = account_secret(policy, ISSUE, NOW)
    assert calls == [(ACCOUNT_SERVICE, "sample")]
    assert result.get_secret_value() == "fake-example-secret"
    assert "fake-example-secret" not in str(result)
    settings.revoke("account_draft")
    with pytest.raises(PermissionError):
        account_secret(policy, ISSUE, NOW)
    assert len(calls) == 1


def test_strict_issue_and_fact_contracts():
    from quantpact.daily_types import Fact, JobView

    for bad in ({"issue_day": "2026-02-30"}, {"as_of": "2026-12-26"}, {"batch_digest": "abcd"}, {"job_id": "x"}):
        with pytest.raises(ValidationError):
            IssueKey.model_validate(ISSUE.model_dump() | bad)
    fact = dict(id="ratio", value="0.125", unit="比例", scale=3, scope="共同样本",
                as_of=ISSUE.as_of, source="local", status="verified", numerator="1", denominator="8")
    assert Fact(**fact).value == "0.125"
    for bad in ({"value": .125}, {"denominator": "0"}, {"numerator": None}, {"value": None}):
        with pytest.raises(ValidationError):
            Fact(**(fact | bad))
    with pytest.raises(ValidationError):
        JobView(job_id="abc", revision=True, progress=0, state="waiting")


def test_corrupt_or_unsafe_permission_record_denies(tmp_path):
    settings = OperatorSettings(tmp_path)
    policy = DailyPolicy(tmp_path, "sample", None)
    settings.set_mode("live")
    settings.set_grant(grant("local_research", model=None))
    record = tmp_path / "operator.json"
    record.chmod(0o644)
    assert not allowed(policy, "local_research", ISSUE, NOW)
    record.chmod(0o600)
    record.write_text("invalid")
    assert not allowed(policy, "local_research", ISSUE, NOW)


@pytest.mark.parametrize("damage", ["missing_target", "duplicate_action", "private_field", "read_error"])
def test_invalid_settings_fail_closed_without_echo(tmp_path, monkeypatch, damage):
    import json
    from quantpact import daily_policy

    action = "model_summary"
    settings = OperatorSettings(tmp_path)
    settings.set_mode("live")
    settings.set_grant(grant(action))
    record = tmp_path / "operator.json"
    data = settings.read()
    model = "provider/model"
    if damage == "missing_target":
        del data["grants"][0]["model"]
        model = None
    elif damage == "duplicate_action":
        data["grants"].append(data["grants"][0] | {"enabled": False})
    elif damage == "private_field":
        data["/private/example-path"] = "synthetic-token-sentinel"
    else:
        def denied(path):
            raise PermissionError("synthetic private path: " + str(path))
        monkeypatch.setattr(daily_policy, "private_bytes", denied)
    record.write_text(json.dumps(data))
    policy = DailyPolicy(tmp_path, "sample", model)
    assert not allowed(policy, action, ISSUE, NOW)
    assert public_view(policy) == {"mode": "rehearsal", "paused": True}


def test_dispatch_uses_first_expiring_required_grant_only(tmp_path):
    from quantpact.daily_policy import dispatch_deadline
    settings = OperatorSettings(tmp_path)
    settings.set_mode("live")
    policy = DailyPolicy(tmp_path, "sample", "provider/model")
    for n, action in enumerate(("background", "model_copy", "local_research", "model_summary"), 1):
        settings.set_grant(grant(action, expires_at=NOW + timedelta(minutes=n)))
    settings.set_automatic("sample", "provider/model", "daily")
    for stage, session, minutes in [("copy", None, 3), ("repair", None, 2), ("critique", None, 2),
                                    ("copy", "daily", 1), ("critique", "daily", 1)]:
        expected = NOW + timedelta(minutes=minutes)
        assert dispatch_deadline(policy, stage, NOW, session=session) == int(expected.timestamp() * 1000)
        with pytest.raises(PermissionError):
            dispatch_deadline(policy, stage, expected, session=session)
    with pytest.raises(PermissionError):
        dispatch_deadline(policy, "copy", NOW, session="other")


def test_legacy_alias_grant_cannot_authorize_a_new_account(tmp_path):
    from quantpact.local_io import _write_json
    settings = OperatorSettings(tmp_path)
    settings.set_mode("live")
    settings.set_grant(grant("local_research", model=None))
    policy = DailyPolicy(tmp_path, "sample", None)
    old = settings.read()
    alias_only = grant("account_draft", model=None).model_dump(mode="json", exclude={"account_id"})
    _write_json(tmp_path / "operator.json", old | {"grants": [*old["grants"], alias_only]})
    _write_json(tmp_path / "mock-draft.json", dict(account_alias="sample", account_id="mock-demo"))
    assert not allowed(policy, "account_draft", ISSUE, NOW)
    assert allowed(policy, "local_research", ISSUE, NOW)
