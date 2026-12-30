"""Read-only market wakes, the existing job ledger and owner-only DSH admission."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

from quantpact.common import ZONE
from daily_support import _authorize, _published, _trusted


def _auto(base):
    settings = _authorize(base, "background", "local_research", "model_summary")
    from quantpact.daily_policy import Grant

    for entry in settings.read()["grants"]:
        grant = Grant.model_validate_json(json.dumps(entry))
        settings.set_grant(grant.model_copy(update={"expires_at": datetime.now(ZONE) + timedelta(days=14)}))
    settings.set_automatic("author", "host:chosen", "session-test")
    return settings


def test_coalesces_wake_manual_and_publication(tmp_path):
    from quantpact.daily_events import wake

    _auto(tmp_path)
    controller = _trusted(tmp_path)
    today = datetime.now(ZONE).replace(hour=16, minute=30)
    assert wake(controller, today)["state"] == "waiting"
    _published(tmp_path)
    published = today.replace(hour=17)
    event = wake(controller, published)
    manual = controller.open()
    assert event["job_id"] == manual["job_id"] == wake(_trusted(tmp_path), published)["job_id"]
    assert manual["budget"]["model_left"] == 3
    request = controller.prepare(manual["job_id"], 1)
    assert wake(controller, published)["state"] == "in_flight"
    assert controller.open()["budget"]["model_left"] == 2
    assert request["request_id"]

    delayed = tmp_path / "delayed"
    _auto(delayed)
    final = today.replace(hour=19)
    assert wake(_trusted(delayed), final)["notify"]
    assert not wake(_trusted(delayed), final)["notify"]
    _published(delayed)
    assert wake(_trusted(delayed), final)["job_id"] == _trusted(delayed).open()["job_id"]


def test_no_background_from_grant_or_forged_session(tmp_path, monkeypatch):
    from quantpact.daily_host import dispatch
    from quantpact.daily_policy import DailyPolicy
    from quantpact.daily_events import automatic_target

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    settings = _authorize(base, "background", "local_research", "model_summary")
    policy = DailyPolicy(base/"daily", "author", "host:chosen")

    def call(action, data):
        return dispatch(action, policy.root, policy.account_alias, policy.model, data)

    assert call("wake", {})["state"] == "off"
    assert not (policy.root / "jobs.sqlite3").exists()
    call("settings", dict(action="automatic", value={"session": "session-test", "model": "host:chosen"}))
    job = _trusted(base).open()
    target = dict(session="session-test", job_id=job["job_id"])
    assert automatic_target(policy, datetime.now(ZONE)) == "session-test"
    with pytest.raises(PermissionError):
        call("automatic_open", target | dict(session="session-other"))
    assert call("automatic_open", target)["stage"] == "copy"
    settings.revoke("background")
    with pytest.raises(PermissionError):
        call("automatic_prepare", target | dict(stage="copy", revision=1))
    assert _trusted(base).open()["budget"] == job["budget"]


@pytest.mark.parametrize("scenario", ["success", "offline", "wrong_model", "archived", "missing", "wrong_session"])
def test_installed_timer_reopens_only_the_authorized_session(tmp_path, scenario):
    from daily_support import COPY
    from tools.build_dsh_plugin import build_bundle

    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    settings = _auto(base)
    settings.set_automatic("author", "host:chosen", None)
    installed = build_bundle(tmp_path / "installed", "daily")
    # This fixture invokes the real dispatch function at the simulated Shanghai slot,
    # including before 16:30 on the test machine.
    runner = tmp_path / "host"
    runner.write_text(f"""#!{sys.executable}
from quantpact import daily_host
from quantpact.common import ZONE
from datetime import datetime
import json,sys
class Slot(datetime):
    @classmethod
    def now(cls, tz):
        return datetime.now(ZONE).replace(hour=19, minute=30).astimezone(tz)
daily_host.datetime = Slot
print(json.dumps(daily_host.dispatch(sys.argv[-1], daily_host.daily_root(), **json.load(sys.stdin))))
""")
    runner.chmod(0o700)
    script = """
        import assert from 'node:assert/strict';
        import { apply } from './index.js';
        const scenario = process.env.SCENARIO;
        let streamCount=0, initial, timer, close, service, hook, resolveCount=0;
        const route = {provider:'host',model:'chosen'};
        let live = route;
        const id='session-test';
        const agent = {id,session:{id},ctx:{},model:{current:()=>live}};
        const services = {
          agents:{get:()=>agent},
          agentPresets:{composedPreset:()=> 'quantpact-daily'},
          agentDefaultModel:{currentSelection:()=>route},
          workspaceRegistry:{archivedSessionIds:[]},
          llm:{isModelInCatalog:async()=>true, async prepareCall(config){
            assert.deepEqual(config,route);
            return {config, async *stream(request){
              assert.equal(request.messages.length,1);
              assert.equal(request.tools,undefined);
              streamCount++;
              if (scenario==='offline') throw Error();
              yield {type:'text-delta',text:process.env.COPY};
              yield {type:'finish',reason:{kind:'stop'}};
            }};
          }},
          sessionController:{async resolveAgent(key) {
            assert.equal(key,id);
            resolveCount++;
            if (scenario==='wrong_session') return {agent:{...agent,id:'other'}};
            if (scenario==='wrong_model') live={...route,model:'other'};
            if (scenario==='missing') return {error:'unavailable'};
            return {agent};
          }}
        };
        const ctx={effect(f){close=f()},provide(){},set(k,v){service=v},get:k=>services[k],on(k,f){hook=f}};
        // Drive both callbacks explicitly. A real startup timeout can race the
        // simulated opt-in when the Python bridge is busy on a loaded host.
        const {setInterval,setTimeout}=globalThis;
        globalThis.setInterval = f=>{timer=f};
        globalThis.setTimeout = f=>{initial=f};
        try {
          apply(ctx,{python:process.env.PYTHON,account:'author'});
        } finally {
          Object.assign(globalThis,{setInterval,setTimeout});
        }
        const owner = async (action,value,kind='owner')=>JSON.parse(await service.settings.call({
            ctx:{invocation:{peer:{principal:{kind}}}}
        }, JSON.stringify({action,value})));
        const bind={session:id,model:'host:chosen'};
        assert.ok((await owner('automatic',bind,'guest')).error);
        assert.ok((await owner('automatic',{...bind,session:'other'})).error);
        assert.ok((await owner('wake',{})).error);
        await Promise.all([initial(),timer()]);
        assert.equal(resolveCount,0);
        const scheduled = [{source:{kind:'schedule'},content:[{type:'text',text:'今天的稿子'}]}];
        await hook({agent,modelSelection:route,signal:new AbortController().signal},
                   async()=>({kind:'enter',messages:scheduled}));
        assert.equal(streamCount,0);
        assert.ok((await owner('automatic',bind)).saved);
        if(scenario==='archived') services.workspaceRegistry.archivedSessionIds=[id];
        const wait = t=>new Promise(resolve=>setTimeout(resolve,t));
        let inbox;
        for(let i=0;i<20;i++){
          await wait(100);
          inbox=await owner('inbox',id);
          if(['blocked','private_only'].includes(inbox.state) || inbox.reason?.includes('待打开会话')) break;
        }
        await Promise.all([timer(),timer()]);
        close();
        assert.equal(streamCount,['success','offline'].includes(scenario)?1:0);
        if(scenario==='archived') assert.equal(resolveCount,0);
        if(!streamCount) assert.match(inbox.reason,/待打开会话/);
        assert.equal(inbox.state,scenario==='success'?'private_only':scenario==='offline'?'blocked':'waiting');
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=installed,
                            capture_output=True, text=True, timeout=24, env=dict(PATH=os.environ["PATH"],
                            HOME=str(tmp_path), PYTHON=str(runner), COPY=json.dumps(COPY), SCENARIO=scenario))
    assert result.returncode == 0, result.stderr


def test_closed_days_need_contiguous_evidence_and_weekend_preference(tmp_path):
    from quantpact.daily_events import classify_event
    from quantpact.daily_policy import Preferences
    from quantpact.research_api import get_data_status

    settings = _auto(tmp_path)
    now = datetime.now(ZONE).replace(hour=18)
    friday = now - timedelta(days=(now.weekday() - 4) % 7)
    _published(tmp_path, offset=(friday.date()-now.date()).days)
    status = get_data_status(tmp_path/"market")
    policy = _trusted(tmp_path).policy
    saturday, sunday, monday = [friday + timedelta(days=d) for d in (1, 2, 3)]
    calendar = {saturday.date(): "CLOSED", sunday.date(): "CLOSED"}
    assert classify_event(status, {}, policy, saturday) == "DAY_UNAVAILABLE"
    assert classify_event(status, {sunday.date(): "CLOSED"}, policy, sunday) == "DAY_UNAVAILABLE"
    assert classify_event(status, calendar, policy, monday.replace(hour=8)) == "DAY_UNAVAILABLE"
    for time, edition in ((saturday, "weekly"), (sunday, "explain")):
        issue = classify_event(status, calendar, policy, time)
        assert (issue.issue_day, issue.edition, issue.as_of) == (str(time.date()), edition, str(friday.date()))
    calendar[monday.date()] = "CLOSED"
    holiday = classify_event(status, calendar, policy, monday)
    assert holiday.edition == "weekly" and holiday.as_of == str(friday.date())
    settings.set_preferences(Preferences(weekends=False))
    assert classify_event(status, calendar, policy, saturday) == "CLOSED_DISABLED"


def test_skipped_days_revision_cancel_and_disabled_switch(tmp_path):
    from quantpact.daily_events import wake
    from quantpact.market import publish

    settings = _auto(tmp_path)
    controller = _trusted(tmp_path)
    now = datetime.now(ZONE).replace(hour=20)
    _published(tmp_path, offset=-2)
    assert wake(controller, now)["state"] == "waiting"
    skipped = str((now-timedelta(days=2)).date())
    assert not controller.jobs.has_event(skipped, "expired")  # no pending issue on that observation date
    batch = _published(tmp_path)
    job = wake(controller, now)["job_id"]
    assert job == controller.open()["job_id"]
    controller.prepare(job, 1)
    next(iter(batch["days"][max(batch["days"])].values()))[0] = "11"
    publish(tmp_path/"market", batch)
    fresh = wake(controller, now)
    assert fresh["job_id"] != job and controller.jobs.view(job).state == "stale"
    assert controller.open()["budget"]["model_left"] == 2
    controller.cancel(fresh["job_id"], 1)
    assert wake(_trusted(tmp_path), now)["state"] == "cancelled"
    next(iter(batch["days"][max(batch["days"])].values()))[0] = "12"
    publish(tmp_path/"market", batch)
    assert "session" not in wake(_trusted(tmp_path), now)
    settings.pause(True)
    assert wake(_trusted(tmp_path), now)["state"] == "off"
    settings.pause(False)
    assert wake(_trusted(tmp_path, model="other"), now)["state"] == "off"
    settings.set_mode("rehearsal")
    settings.set_mode("live")
    assert wake(_trusted(tmp_path), now)["state"] == "off"


def test_previous_issue_before_market_opens_is_dated_and_read_only(tmp_path, monkeypatch):
    from daily_support import COPY
    from quantpact import daily_events, daily_mcp
    from quantpact.daily_jobs import JobError
    from quantpact.daily_host import settings, preview

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _auto(base)
    _published(base)
    controller = _trusted(base)
    job = controller.open()["job_id"]
    material = controller.prepare(job, 1)
    controller.submit(job, 1, "copy", material["request_id"], COPY)
    tomorrow = datetime.now(ZONE).replace(hour=8) + timedelta(days=1)

    class Tomorrow(datetime):
        @classmethod
        def now(cls, zone):
            return tomorrow.astimezone(zone)
    monkeypatch.setattr(daily_events, "datetime", Tomorrow)
    inbox = settings(base/"daily", "author", "host:chosen", dict(action="inbox", value="session-test"))
    assert inbox["job_id"] == job and "上期" in inbox["reason"]
    monkeypatch.setenv("QUANTPACT_DAILY_ACCOUNT", "author")
    reply = daily_mcp._dispatch(base/"market", "daily_open", {})
    assert reply["job_id"] == job and "上期" in reply["reason"]
    previous = preview(base/"daily", "author", dict(job_id=job, revision=1))
    assert not previous["editable"] and "上期" in previous["reason"]
    assert previous["issue_day"] == str(datetime.now(ZONE).date())
    _published(base, offset=1)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        preview(base/"daily", "author", dict(job_id=job, revision=1))


def test_unverified_market_status_and_calendar_never_infer_a_holiday(tmp_path):
    from quantpact.daily_events import wake
    from quantpact.local_io import _write_json

    _auto(tmp_path)
    controller = _trusted(tmp_path)
    now = datetime.now(ZONE).replace(hour=20)
    batch = _published(tmp_path)
    today = str(now.date())
    status = tmp_path / "market/status.json"
    good = dict(automatic=True, phase="published", target_day=today,
                latest=today, published_digest=batch["digest"])
    for change in (dict(phase="failed"), dict(phase="running", attempt_id="mock"), dict(latest="2000-01-01"),
                   dict(target_day="2000-01-01"), dict(published_digest="a"*64), dict(attempt_id="wrong"),
                   dict(target_day=None), dict(published_digest=None)):
        _write_json(status, good | change)
        assert wake(controller, now)["state"] == "waiting"
        assert "session" not in wake(controller, now)
    _write_json(status, good)
    _write_json(tmp_path/"daily/calendar.json", {today:"CLOSED"})
    assert "session" not in wake(controller, now)
    _write_json(tmp_path/"daily/calendar.json", {today:"OPEN"})
    before = {p:p.stat().st_mtime_ns for p in (tmp_path/"market").rglob("*")}
    assert "session" in wake(controller, now)
    assert before == {p:p.stat().st_mtime_ns for p in (tmp_path/"market").rglob("*")}
    from quantpact.market import publish
    status.unlink()
    publish(tmp_path/"market", batch | {"attempt_id": "collector-without-receipt"})
    assert "session" not in wake(controller, now)


def test_after_hours_notice_is_one_persistent_inbox_item(tmp_path, monkeypatch):
    from quantpact.daily_events import wake
    from quantpact.daily_host import settings

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _auto(base)
    now = datetime.now(ZONE).replace(hour=19, minute=30)
    for expected in (True, False):
        assert wake(_trusted(base), now)["notify"] == expected
        receipt = settings(base/"daily", "author", "host:chosen", dict(action="inbox", value="session-test"))
        assert receipt["late"] and "19:30" in receipt["reason"]
        other = settings(base/"daily", "author", "host:chosen", dict(action="inbox", value="session-other"))
        assert not other.get("late")
    _published(base)
    wake(_trusted(base), now)
    assert not settings(base/"daily", "author", "host:chosen", dict(action="inbox", value="session-test")).get("late")


def test_closed_weekday_waits_for_final_collector_receipt(tmp_path, monkeypatch):
    from daily_support import COPY
    from quantpact import daily_events, market_refresh, watchlist
    from quantpact.daily_jobs import JobError
    from quantpact.local_io import _write_json

    # A Monday holiday follows a closed weekend. Only the collector's envelope
    # changes between slots. The synthetic observations all end on Friday.
    today = datetime.now(ZONE)
    monday = today + timedelta(days=(-today.weekday()) % 7)
    friday = monday.date() - timedelta(days=3)
    _auto(tmp_path)
    batch = _published(tmp_path, offset=(friday - today.date()).days)
    calendar = {str(friday + timedelta(days=n)): "CLOSED" for n in (1, 2, 3)}
    _write_json(tmp_path/"daily/calendar.json", calendar)
    root = tmp_path/"market"
    _write_json(root/"status.json", {"automatic": True})
    controller = _trusted(tmp_path)
    current = monday.replace(hour=9, minute=0)

    class Monday(datetime):
        @classmethod
        def now(cls, tz):
            return current.astimezone(tz)

    monkeypatch.setattr(daily_events, "datetime", Monday)
    assert controller.precheck().as_of == str(friday)
    assert "session" not in daily_events.wake(controller, current)

    def collect(*args):
        # Verify that a running final slot also blocks admission.
        assert "session" not in daily_events.wake(controller, current)
        return {k: v for k, v in batch.items() if k not in {"digest", "source", "fetched"}}

    digests = set()
    for hour in (16, 17, 19):
        current = monday.replace(hour=hour, minute=30)
        assert "session" not in daily_events.wake(controller, current)
        state = market_refresh.run(root, current, current.date(), watchlist._slot(current), True, collect)
        assert state["phase"] == "published" and state["latest"] == str(friday)
        digests.add(state["published_digest"])
        if hour < 19:
            assert "session" not in daily_events.wake(controller, current)
            assert controller.jobs.current_issue(controller.precheck()) is None
    assert len(digests) == 3
    event = daily_events.wake(controller, current)
    assert event["session"] == "session-test"
    job = event["job_id"]
    assert controller.jobs.issue_for(job).batch_digest == state["published_digest"]
    assert controller.open()["job_id"] == job
    request = controller.prepare(job, 1)
    controller.submit(job, 1, "copy", request["request_id"], COPY)
    assert daily_events.wake(_trusted(tmp_path), current)["state"] == "private_only"
    assert controller.jobs.budget(job)["model_left"] == 2
    # An explicit late collection still changes the binding. No digest aliasing.
    market_refresh.run(root, current, current.date(), watchlist._slot(current), False, collect)
    with pytest.raises(JobError, match="BATCH_CHANGED"):
        controller.preview(job, 1)
    replacement = controller.open()
    assert replacement["job_id"] != job and replacement["budget"]["model_left"] == 2
    assert controller.jobs.view(job).state == "stale"


def test_offline_rollover_expires_pending_issue_days_not_cutoff(tmp_path):
    from quantpact.daily_events import wake

    _auto(tmp_path)
    now = datetime.now(ZONE).replace(hour=20)
    controller = _trusted(tmp_path)
    jobs = controller.jobs
    _published(tmp_path)
    today = controller.precheck()
    completed, forgotten, missing = [str(now.date()-timedelta(days=d)) for d in (3, 2, 1)]
    # Friday's successful issue and the weekend's unfinished recap share a cutoff.
    prior = today.model_copy(update=dict(issue_day=completed, as_of=completed))
    done = jobs.ensure_job(prior)
    jobs.advance(done.job_id, "waiting", 1, "private")
    jobs.record_event(completed, "missing")
    jobs.record_event(completed, "received")
    pending = jobs.ensure_job(prior.model_copy(update=dict(edition="weekly", issue_day=forgotten)))
    jobs.record_event(forgotten, "received")
    jobs.record_event(missing, "missing")
    event = wake(_trusted(tmp_path), now)
    assert event["day"] == today.issue_day and event["session"] == "session-test"
    assert not jobs.has_event(completed, "expired")
    assert jobs.has_event(forgotten, "expired")
    assert jobs.has_event(missing, "expired")
    assert not jobs.has_event(today.issue_day, "expired")
    assert not jobs.record_event(forgotten, "expired")
    assert jobs.view(pending.job_id) == pending
    assert wake(controller, now)["job_id"] == event["job_id"]


def test_first_render_failure_persists_until_manual_retry(tmp_path, monkeypatch):
    from daily_support import COPY
    from quantpact import daily_render
    from quantpact.daily_events import wake
    from quantpact.daily_host import live_step, preview

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _auto(base)
    _published(base)
    controller = _trusted(base)
    now = datetime.now(ZONE).replace(hour=20)
    event = wake(controller, now)
    job = event["job_id"]
    ref = dict(job_id=job, revision=1)
    target = ("author", "host:chosen")
    root = base/"daily"
    calls = []

    def no_space(*args, **kwargs):
        calls.append(True)
        raise OSError("PRIVATE_SENTINEL")

    with monkeypatch.context() as patch:
        patch.setattr(daily_render, "private_preview", no_space)
        controller.open()
        material = controller.prepare(job, 1)
        result = controller.submit(job, 1, "copy", material["request_id"], COPY)
        assert result["state"] == "blocked" and result["stage"] == "checking"
        for _ in range(3):
            assert "session" not in wake(_trusted(base), now)
            receipt = preview(root, target[0], ref, target[1])
            assert not receipt["pending"] and receipt["stage"] == "checking"
            assert "制图" in receipt["reason"] and "今天的稿子" in receipt["reason"]
            assert "PRIVATE_SENTINEL" not in str(receipt)
        # An old wake already in transit cannot consume the owner's explicit retry.
        live_step("automatic_open", root, *target, dict(job_id=job, session="session-test"))
        assert len(calls) == 1
        assert live_step("open", root, *target, {})["state"] == "blocked"
        assert len(calls) == 2
    recovered = live_step("open", root, *target, {})
    assert recovered["state"] == "private_only"
    assert recovered["budget"] == result["budget"]
    assert preview(root, target[0], ref)["reader"]["title"] == COPY["title"]


def test_exhausted_replacement_batch_stops_polling_and_wakes(tmp_path, monkeypatch):
    from quantpact.daily_events import wake
    from quantpact.daily_host import preview
    from quantpact.market import publish

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    batch = _published(base)
    _auto(base)
    controller = _trusted(base)
    job = controller.open()["job_id"]
    for n in range(3):
        lease = controller.jobs.claim(job, "composing", 1, f"attempt{n}", {}, model_stage="copy")
        controller.jobs.complete(lease, {})
    batch["days"][max(batch["days"])]["600001.SH"][2] = "1400000"
    publish(base / "market", batch)
    result = controller.open()
    assert result["job_id"] != job and result["state"] == "composing" and not result["next"]
    receipt = preview(base / "daily", "author", dict(job_id=result["job_id"], revision=1), "host:chosen")
    assert not receipt["pending"] and "额度" in receipt["reason"]
    for _ in range(2):
        event = wake(controller, datetime.now(ZONE).replace(hour=19, minute=31))
        assert "session" not in event and "额度" in event["reason"]
