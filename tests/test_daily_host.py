"""The installed DSH service and its private Python adapter. No DSH profile needed."""
import base64
import json
import os
import subprocess
import sys

import pytest

from daily_support import COPY
from tools.build_dsh_plugin import build_bundle


def test_installed_host_owner_reads_only_verified_version(tmp_path):
    from quantpact.daily_controller import local_controller

    root = tmp_path / "daily"
    service = local_controller(root=root)
    job = service.open()["job_id"]
    request = service.prepare(job, 1)
    service.submit(job, 1, "copy", request["request_id"], COPY)
    installed = build_bundle(tmp_path / "daily plugin", "daily")
    result = subprocess.run(["node", "--input-type=module", "-e", """
        import { apply } from './index.js';
        import assert from 'node:assert/strict';
        let service;
        const ctx = {provide(){}, set(k, v){service=v}, on(){}, get(){}};
        apply(ctx, {account:'author',python:process.env.PYTHON});
        const ref = {job_id:process.env.JOB, revision:1};
        const send = async (method, input, principal='owner') => JSON.parse(await service[method].call({
            ctx:{invocation:{peer:{principal:{kind:principal}}}}
        }, JSON.stringify(input)));
        assert.ok((await send('settings',{action:'read'},'guest')).error);
        assert.ok((await send('preview',ref,'guest')).error);
        assert.ok((await send('preview',{...ref,path:'should not appear'})).error);
        assert.ok((await send('preview',{...ref,revision:2})).error);
        assert.ok((await send('settings',{action:'prepare',...ref})).error);
        assert.ok((await send('settings',{action:'grant',value:{}})).error);
        assert.equal((await send('settings',{action:'read'})).settings.mode, 'rehearsal');
        const reader = await send('preview',ref);
        assert.ok(reader.reader, JSON.stringify(reader));
        assert.ok(!(await send('settings',{action:'pause',value:true})).error);
        assert.ok((await send('preview',ref)).error);
        console.log(JSON.stringify(reader));
    """], cwd=installed, capture_output=True, text=True, timeout=30,
        env={**os.environ, "PYTHON": sys.executable, "JOB": job, "QUANTPACT_DAILY_ROOT": str(root)})
    assert not result.returncode, result.stderr
    data = json.loads(result.stdout)
    assert data["reader"]["title"] == COPY["title"]
    assert data["reader"]["blocks"][0]["paragraphs"][0] == COPY["lead"]
    assert set(data["images"]) == {"cover.png", "01.png", "02.png", "03.png"}
    for png in data["images"].values():
        assert base64.b64decode(png, validate=True).startswith(b"\x89PNG")
    assert str(tmp_path) not in result.stdout


@pytest.mark.parametrize("scenario", [
    "duplicate_objections", "duplicate_final", "duplicate_slot", "duplicate_edits",
    "ok", "repair", "manual", "repair_denied", "cancel_open", "cancel_writer", "network", "invalid", "repair_submit", "objection", "review_error",
])
def test_live_owner_prompt_binds_fresh_model_calls_and_isolates_editor(tmp_path, scenario, monkeypatch):
    from daily_support import _authorize, _published
    from quantpact.daily_article import READER_ACTIONS
    from quantpact.daily_controller import local_controller

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    base = home / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    settings = _authorize(base, "local_research", "model_summary", "model_copy", *READER_ACTIONS)
    if scenario in {"manual", "repair_denied"}:
        settings.revoke("model_copy")
    installed = build_bundle(tmp_path / "plugin", "daily")
    # A fake host drives the actual registered waterfall and captures each adapter dispatch.
    result = subprocess.run(["node", "--input-type=module", "-e", """
        import { apply } from './index.js';
        import assert from 'node:assert/strict';
        let listener, preset='quantpact-daily', count=0, done;
        const finish = new Promise(resolve=>done=resolve);
        const route = {provider:'host',model:'chosen'};
        const agent = {ctx:{}, model:{current:()=>route}};
        const scenario = process.env.TEST_CASE;
        const controller = new AbortController();
        const llm = {
          isModelInCatalog: async()=>true,
          async prepareCall(config) {
            assert.deepEqual(config, route);
            if (scenario === "cancel_open" || (scenario === "cancel_writer" && count > 0)) process.exit(9);
            return {config, async *stream(request) {
              const {provider,model,messages,tools} = request;
              assert.equal(provider,'host');
              assert.equal(model,'chosen');
              assert.equal(tools,undefined);
              assert.equal(messages.length,1);
              const prompt = messages[0].content[0].text;
              assert.ok(!prompt.includes('PRIVATE_SENTINEL'));
              let reply;
              if (++count===1) {
                assert.ok(!prompt.includes('8.00亿元') && !prompt.includes('合成演练'));
                assert.ok(prompt.includes("并列") && prompt.includes("净额"));
                assert.ok(!prompt.includes('copy_digest'));
                assert.ok(prompt.includes("每段两到三句") && prompt.includes("误读"));
                assert.ok(prompt.includes("一千二百至一千八百字") && !prompt.includes("每段四到五句"));
                assert.ok(prompt.includes("日行情表") && prompt.includes("交易动机"));
                if (scenario === "cancel_writer") {
                  controller.abort();
                  assert.ok(request.signal.aborted);
                  done();
                }
                if (scenario === "network") {done(); throw Error("/local/PRIVATE_SENTINEL");}
                if (scenario === "invalid") {
                  done();
                  yield {type:"text-delta",text:"PRIVATE_SENTINEL"};
                  yield {type:"finish",reason:{kind:"stop"}};
                  return;
                }
                reply = JSON.parse(process.env.COPY);
                if (scenario.startsWith("repair")) reply.title = "UNSAFE-DO-NOT-ECHO";
                if (scenario === "manual" || scenario === "repair_denied") done();
              } else if (scenario==="repair_submit" && count===2) {
                reply = {changes:{lead:"PRIVATE_SENTINEL"}};
                done();
              } else if (scenario==="repair" && count===2) {
                assert.ok(!prompt.includes("UNSAFE-DO-NOT-ECHO") && !prompt.includes('8.00亿元'));
                assert.deepEqual(Object.keys(JSON.parse(prompt.split('\\n').at(-1)).changes), ["title"]);
                assert.ok(prompt.includes("changes") && !prompt.includes("提交全部字段"));
                // This title exceeds the schema limit before the content checks run.
                assert.ok(prompt.includes("按空位填写单行文字") && prompt.includes("最多十六字"));
                reply = {changes:{title:JSON.parse(process.env.COPY).title}};
              } else {
                const edited = scenario.startsWith("duplicate_") && count===3;
                assert.equal(count,scenario==="repair" || edited ? 3 : 2);
                assert.ok(prompt.includes('historical_net') && prompt.includes('重叠'));
                const instructions = prompt.slice(0, prompt.lastIndexOf('\\n'));
                for (const text of ["copy_digest", "64", "逐字符", "reviewed", "blocks", "字符串数组",
                                    "objections", "对象数组", "block_id", "fields", "sentence", "正整数",
                                    "code", "causality", "counterexample", "stance", "direction", "scope",
                                    "repeat", "unsupported"]) assert.ok(instructions.includes(text), text);
                assert.ok(!instructions.includes("[]"));
                const material = JSON.parse(prompt.split('\\n').at(-1));
                assert.ok(material.fields.title && material.plots.context.length===1);
                assert.ok(prompt.includes('8.00亿元') && prompt.includes('28.57%'));
                const facts = material.facts.tables.flatMap(t => t.rows.map(row => ({
                  ...t.shared, ...Object.fromEntries(t.columns.map((key,i)=>[key,row[i]]))
                })));
                assert.equal(facts.find(f=>f.id==="removed_one").value, "2");
                assert.equal(material.series_count.context,1);
                if (scenario==="review_error") {done(); throw Error("PRIVATE_SENTINEL");}
                reply = {copy_digest:material.copy_digest,reviewed:material.blocks,objections:[]};
                if (scenario==="objection") reply.objections.push({block_id:"title",code:"scope",sentence:1});
                if (scenario.startsWith("duplicate_")) {
                  reply.objections.push({block_id:"observation",code:"unsupported",sentence:1});
                  if (scenario==="duplicate_objections" || edited) {
                    reply = JSON.stringify(reply).slice(0,-1) + ',"object\\\\u0069ons":[]}';
                  } else {
                    const {slot, quote} = material.editable.observation[0];
                    reply.edits = [{slot, quote, replacement:"总额看得出各自的差异吗？"}];
                    if (scenario==="duplicate_final") {
                      // Identical field names in separate objects are valid.
                      const other = material.editable.context[0];
                      reply.objections.push({block_id:"context",code:"repeat",sentence:other.sentence});
                      reply.edits.push({slot:other.slot, quote:other.quote, replacement:""});
                    } else if (scenario==="duplicate_slot") {
                      reply = JSON.stringify(reply).replace('"slot":', '"slo\\\\u0074":"wrong","slot":');
                    } else if (scenario==="duplicate_edits") {
                      reply = JSON.stringify(reply).replace('"edits":', '"edits":[],"edits":');
                    }
                  }
                }
                if (scenario!=="duplicate_final" || edited) done();
              }
              yield {type:'text-delta',index:0,text:typeof reply==="string" ? reply : JSON.stringify(reply)};
              yield {type:'finish',reason:{kind:'stop'}};
            }};
          },
        };
        const services = {agentPresets:{composedPreset:()=>preset}, llm,
                          agentDefaultModel:{currentSelection:()=>route}};
        apply({provide(){},set(){}, get:k=>services[k], on(k,fn){if(k==='agent/pre-step')listener=fn}},
              {account:'author', python:process.env.PYTHON});
        const send = (source, modelSelection=route) => {
          const messages = [{source,content:[{type:'text',text:'今天的稿子'}]}];
          return listener({agent, modelSelection, messages, signal:controller.signal},async()=>({kind:'enter',messages}));
        };
        const owner = {kind:'user',rpcId:'caller'};
        await send({kind:'model'});
        await send({...owner,principal:{kind:'guest'}});
        await send({kind:'user'});
        preset='other';
        await send(owner);
        preset='quantpact-daily';
        await send(owner,{...route,model:'wrong'});
        assert.equal(count,0);
        const opening = send(owner);
        if (scenario === "cancel_open") {setTimeout(()=>controller.abort(), 10); done();}
        assert.equal((await opening).kind,'enter');
        const timer = setTimeout(()=>{throw Error("did not complete")},12000);
        await finish;
        clearTimeout(timer);
    """], cwd=installed, capture_output=True, text=True, timeout=25,
        env={"PATH": os.environ["PATH"], "HOME": str(home), "PYTHON": sys.executable,
             "TEST_CASE": scenario, "COPY": json.dumps(COPY)})
    assert not result.returncode, result.stderr
    current = local_controller(root=base/"daily", account_alias="author",
                               model="host:chosen", market_root=base/"market")
    from quantpact.daily_host import preview
    view = current.open()
    ref = dict(job_id=view["job_id"], revision=1)
    first = preview(base/"daily", "author", ref)
    if scenario in {"cancel_open", "cancel_writer"}:
        assert current.jobs.pending(view["job_id"]) is None
        assert view["budget"]["model_left"] == (3 if scenario == "cancel_open" else 2)
        if scenario == "cancel_writer":
            assert "停止" in first["reason"] and not first["pending"]
        return
    if scenario.startswith("duplicate_"):
        rev = 2 if scenario == "duplicate_final" else 1
        assert view["state"] == "private_only" and view["revision"] == rev
        assert current._required(view["job_id"], rev, "critique")["failure"] == "invalid"
        assert view["budget"]["repairs_left"] == 3-rev
        return
    if scenario in {"network", "invalid", "repair_submit", "review_error", "objection"}:
        assert current.jobs.pending(view["job_id"]) is None
        assert current.open() == view
        receipt = preview(base / "daily", "author", ref | {"revision": view["revision"]}, "host:chosen")
        assert receipt["budget"] == view["budget"] and not receipt["pending"]
        assert "PRIVATE_SENTINEL" not in str(receipt)
        if scenario in {"review_error", "objection"}:
            assert view["state"] == "private_only" and receipt["reader"]["title"] == COPY["title"]
            if scenario == "objection":
                assert any("标题" in row and "第 1 句" in row and "分母" in row for row in receipt["notes"])
            else:
                assert "网络" in receipt["reason"]
        else:
            assert view["state"] == "blocked" and "reader" not in receipt
            label = {"invalid":"格式", "network":"网络", "repair_submit":"提交"}[scenario]
            assert label in receipt["reason"] and "不会自动重发" in receipt["reason"]
            assert receipt["stage"] == ("repair" if scenario == "repair_submit" else "copy")
            assert receipt["budget"]["model_left"] == 2
        return
    if scenario.startswith("repair"):
        assert first.get("next_revision") == 2 and "reader" not in first
        expected = preview(base/"daily", "author", ref | {"revision": 2})
        if scenario == "repair_denied":
            assert not expected["pending"] and "许可" in expected["reason"]
            assert view["budget"]["repairs_left"] == 2
            return
        assert expected["reader"]["title"] == COPY["title"]
        assert view["budget"]["repairs_left"] == 1
    elif scenario == "manual":
        assert view["state"] == "private_only" and "人工" in first["reason"]
        assert view["budget"]["model_left"] == 2
        assert first["reader"]["title"] == COPY["title"]
        return
    assert view["state"] == "ready"


def test_settings_target_bound_to_current_host_only(tmp_path):
    from quantpact.daily_host import dispatch

    grant = dict(action="model_summary", account_alias="author", model="host:chosen", enabled=True, licensed=True,
                 basis="指明用途", expires_at="2030-01-01T01:01:01+00:00")
    for account, model in (("other", "host:chosen"), ("author", None), ("author", "host:other")):
        with pytest.raises(PermissionError):
            dispatch("settings", tmp_path, account, model, dict(action="grant", value=grant))
    assert not (tmp_path / "operator.json").exists()
    result = dispatch("settings", tmp_path, "author", "host:chosen", dict(action="grant", value=grant))
    assert result == {"saved": True}


def test_preview_cannot_settle_or_advance_any_job(tmp_path, monkeypatch):
    from quantpact.daily_controller import local_controller
    from quantpact.daily_host import preview
    from quantpact.daily_jobs import DailyJobs

    writer = local_controller(root=tmp_path)
    job = writer.open()["job_id"]
    request = writer.prepare(job, 1)
    writer.submit(job, 1, "copy", request["request_id"], COPY)

    original = DailyJobs._tx

    def read_only(store, **kw):
        assert not kw.get("write", True), "preview must not open any write transaction"
        return original(store, **kw)

    monkeypatch.setattr(DailyJobs, "_tx", read_only)
    assert preview(tmp_path, "author", dict(job_id=job, revision=1))["reader"]["title"] == COPY["title"]


def test_failure_receipt_matches_one_request_and_fences_late_success(tmp_path):
    from daily_support import _authorize, _published, _trusted
    from quantpact.daily_jobs import JobError

    _published(tmp_path)
    _authorize(tmp_path, "local_research", "model_summary")
    controller = _trusted(tmp_path)
    job = controller.open()["job_id"]
    request = controller.prepare(job, 1)
    req = request["request_id"]
    for actual, token in ((_trusted(tmp_path, "other:model"), req), (controller, "wrong")):
        with pytest.raises(JobError, match="REQUEST_CHANGED"):
            actual.fail_dispatch(job, 1, "copy", token, "timeout")
    with pytest.raises(PermissionError):
        controller.fail_dispatch(job, 1, "copy", req, "PRIVATE_SENTINEL")
    assert controller.jobs.pending(job)["model_stage"] == "copy"
    result = controller.fail_dispatch(job, 1, "copy", req, "timeout")
    assert result["state"] == "blocked"
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        controller.submit(job, 1, "copy", req, COPY)
    with pytest.raises(JobError, match="REQUEST_CHANGED"):
        controller.fail_dispatch(job, 1, "copy", req, "network")
    assert controller.open() == result and result["budget"]["model_left"] == 2


def test_owner_cancel_current_checks_batch_and_version(tmp_path, monkeypatch):
    from daily_support import _authorize, _published, _trusted
    from quantpact.daily_host import settings

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary")
    controller = _trusted(base)
    job = controller.open()["job_id"]
    controller.prepare(job, 1)

    def operator(**data):
        return settings(base/"daily", "author", "host:chosen", data)

    ref = operator(action="read")["current"]
    assert ref == {"job_id": job, "revision": 1}
    for bad in ({"job_id":"a"*32}, {"revision":2}):
        with pytest.raises(PermissionError):
            operator(action="cancel", value=ref | bad)
    assert operator(action="cancel", value=ref) == {"saved": True}
    assert controller.open()["state"] == "cancelled"
    assert controller.jobs.budget(job)["model_left"] == 2
    assert operator(action="read")["current"] is None


@pytest.mark.parametrize("race", ["busy", "adapter_error"])
def test_two_owner_sessions_wait_for_one_dispatch(tmp_path, monkeypatch, race):
    from daily_support import _authorize, _published, _trusted

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    base = home / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary")
    controller = _trusted(base)
    job = controller.open()["job_id"]
    installed = build_bundle(tmp_path / "plugin", "daily")
    result = subprocess.run(["node", "--input-type=module", "-e", """
        import assert from 'node:assert/strict';
        import children from 'node:child_process';
        import {syncBuiltinESMExports} from 'node:module';
        const gate = () => {
          let resolve;
          const ready = new Promise(fn => resolve = fn);
          return {ready, resolve};
        };
        const both = gate(), writing = gate(), loser = gate(), finish = gate(), submitted = gate();
        // Observe the real bridge callbacks. Keep the writer in flight until
        // the second call has settled and both clients have queued a poll.
        const execute = children.execFile;
        let prepares = 0, streams = 0, adapters = 0, second;
        children.execFile = (file, args, options, callback) => execute(file,args,options,(err,out,stderr)=>{
          callback(err,out,stderr);
          if (args.at(-1)==="prepare" && ++prepares===2) {
            second = JSON.parse(out);
            setImmediate(loser.resolve);
          }
          if (args.at(-1)==="submit") submitted.resolve();
        });
        syncBuiltinESMExports();
        const {apply} = await import('./index.js');
        const route = {provider:'host',model:'chosen'};
        const llm = {async prepareCall(config) {
          const order = ++adapters;
          if (order===2) both.resolve();
          await both.ready;
          if (order===2) {
            await writing.ready;
            if (process.env.RACE==='adapter_error') {
              setImmediate(loser.resolve);
              throw Error("PRIVATE_SENTINEL");
            }
          }
          return {config, async *stream() {
            streams++;
            writing.resolve();
            await finish.ready;
            yield {type:'text-delta',index:0,text:process.env.COPY};
            yield {type:'finish',reason:{kind:'stop'}};
          }};
        }};
        let listener, service;
        const services = {llm, agentPresets:{composedPreset:()=>"quantpact-daily"},
                          agentDefaultModel:{currentSelection:()=>route}};
        apply({provide(){},set(k,v){service=v},get:k=>services[k],on(k,fn){listener=fn}},
              {account:'author',python:process.env.PYTHON});
        const send = async rpcId => {
          const agent = {ctx:{},model:{current:()=>route}};
          const messages = [{source:{kind:"user",rpcId},content:[{type:"text",text:"今天的稿子"}]}];
          await listener({agent,modelSelection:route,signal:new AbortController().signal},
            async()=>({kind:"enter",messages}));
        };
        const deadline = setTimeout(()=>{throw Error("incomplete concurrent dispatch")},15000);
        await Promise.all([send("a"),send("b")]);
        await loser.ready;
        const owner = {ctx:{invocation:{peer:{principal:{kind:"owner"}}}}};
        const code = JSON.stringify({job_id:process.env.JOB,revision:1});
        const read = async input => ({ok:true,value:await service.preview.call(owner,input)});
        const active = JSON.parse((await read(code)).value);
        assert.equal(active.pending,true,JSON.stringify(active));
        assert.equal(active.in_flight,true);
        assert.equal(streams,1);
        if (process.env.RACE==="busy") assert.deepEqual(second,{next:"daily_status"});
        // Mount the installed reader twice and drive only its scheduled refresh.
        let client, reader;
        const timers = [], output = [];
        globalThis.window = {__ModuleLoader__:{load(def){client=def}},
          setTimeout(fn){timers.push(fn); if(timers.length===2) queued.resolve();}};
        const queued = gate(), complete = gate();
        await import('./client.js');
        const react = {createElement:(type,props,...children)=>({type,children}),
          useEffect:fn=>fn(),useState:()=>[null,value=>{
            output.push(JSON.stringify(value)); if(output.length===4) complete.resolve();
          }]};
        const slots = {inject(k,fn){fn()},register(opt,component){if(opt.key==='quantpact-daily') reader=component}};
        const scope = {slots,remote:{$mount:async()=>{},quantpactDaily:{preview:read}},inject(k,fn){fn(scope)}};
        await client.factory(()=>react).apply(scope);
        reader({code}); reader({code});
        await queued.ready;
        finish.resolve();
        await submitted.ready;
        for(const tick of timers.splice(0)) tick();
        await complete.ready;
        for(const body of output.slice(-2)) assert.ok(body.includes(JSON.parse(process.env.COPY).title));
        assert.equal(streams,1);
        clearTimeout(deadline);
    """], cwd=installed, capture_output=True, text=True, timeout=25,
        env={"PATH": os.environ["PATH"], "HOME": str(home), "PYTHON": sys.executable, "JOB": job,
             "COPY": json.dumps(COPY), "RACE": race})
    assert not result.returncode, result.stderr
    assert controller.open()["state"] == "private_only"
    assert controller.jobs.budget(job)["model_left"] == 2


def test_live_repair_prompt_tracks_latest_error_at_same_slot(tmp_path, monkeypatch):
    from quantpact.daily_host import dispatch
    from quantpact.daily_jobs import JobError
    from daily_support import _authorize, _published

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    _authorize(base, "local_research", "model_summary", "model_copy")

    def host(operation, **data):
        return dispatch(operation, base / "daily", "author", "host:chosen", data)

    job = host("open")["job_id"]
    step = dict(job_id=job, revision=1, stage="copy")
    first = host("prepare", **step)
    bad = dict(COPY, comparison=[COPY["comparison"][0], "私有原句剔除三只。保留两只。", COPY["comparison"][2]])
    host("submit", **step, request_id=first["request_id"], payload=bad)
    step.update(stage="repair", revision=2)
    repair = host("prepare", **step)
    for wrong in ({"comparison": {"2": "越界"}}, {"changes": {"comparison": {"1": "越界"}}}):
        with pytest.raises(JobError, match="PATCH_DENIED"):
            host("submit", **step, request_id=repair["request_id"], payload=wrong)
    changed = {"changes": {"comparison": {"2": "私有改句股价走强。"}}}
    host("submit", **step, request_id=repair["request_id"], payload=changed)
    step.update(revision=3)
    number, direction = repair["prompt"], host("prepare", **step)["prompt"]
    assert number != direction
    for prompt in (number, direction):
        assert json.loads(prompt.splitlines()[-1]) == {"changes": {"comparison": {"2": ""}}}
        assert "最外层只有 changes" in prompt and "段号" in prompt
        assert "三段" not in prompt
        assert all(s not in prompt for s in ("私有原句", "私有改句", "PRIVATE_SENTINEL", "8.00亿元"))
    assert number.count("用选样条件代替数量") == 1 and "用选样条件代替数量" not in direction
    assert "写比较对象和基准" in direction and "写比较对象和基准" not in number


@pytest.mark.parametrize("action", ["revoke", "grant", "pause", "mode", "expiry", "automatic_grant"])
def test_held_dispatch_is_fenced_by_authorization(tmp_path, action, monkeypatch):
    from test_daily_events import _auto
    from daily_support import _published

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".local/share/quantpact"
    base.mkdir(parents=True)
    _published(base)
    settings = _auto(base)
    grants = {g["action"]: g for g in settings.read()["grants"]}
    installed = build_bundle(tmp_path / "plugin", "daily")
    # The timer's wake normally depends on the Shanghai slot. Only simulate admission,
    # then exercise real automatic_open/prepare and the same settings bridge.
    from daily_support import _trusted
    job = _trusted(base).open()["job_id"]
    result = subprocess.run(["node", "--input-type=module", "-e", """
        import assert from 'node:assert/strict';
        import children from 'node:child_process';
        import {syncBuiltinESMExports} from 'node:module';
        const action = process.env.ACTION, automatic=action==='automatic_grant';
        const execute = children.execFile;
        let release, ready, service, hook, timer, close, streams=0;
        const prepared = new Promise(resolve=>ready=resolve);
        children.execFile = (file,args,options,cb)=>execute(file,args,options,(err,out,stderr)=>{
          if (args.at(-1)==="wake") return cb(null,JSON.stringify({session:"session-test",job_id:process.env.JOB}));
          if (!args.at(-1).endsWith("prepare")) return cb(err,out,stderr);
          const material=JSON.parse(out);
          assert.ok(material.prompt);
          release=()=>cb(err,out,stderr);
          ready(material);
        });
        syncBuiltinESMExports();
        const {apply}=await import('./index.js');
        const route={provider:"host",model:"chosen"};
        const agent={id:"session-test",session:{id:"session-test"},ctx:{},model:{current:()=>route}};
        const services={agentPresets:{composedPreset:()=>"quantpact-daily"},
          agents:{get:()=>agent},workspaceRegistry:{archivedSessionIds:[]},
          sessionController:{resolveAgent:async()=>({agent})},agentDefaultModel:{currentSelection:()=>route},
          llm:{isModelInCatalog:async()=>true,prepareCall:async config=>({config,
            async *stream(){ streams++; throw Error(); }})}};
        const interval=globalThis.setInterval, timeout=globalThis.setTimeout;
        // Only this test drives the wake, regardless of host startup latency.
        globalThis.setInterval=f=>{timer=f};
        globalThis.setTimeout=()=>undefined;
        apply({effect(f){close=f()},provide(){},set(k,v){service=v},get:k=>services[k],on(k,f){hook=f}},
              {account:"author",python:process.env.PYTHON});
        globalThis.setInterval=interval;
        globalThis.setTimeout=timeout;
        if (automatic) void timer();
        else await hook({agent,modelSelection:route,signal:new AbortController().signal},async()=>({
          kind:"enter",messages:[{source:{kind:"user",rpcId:"1"},content:[{type:"text",text:"今天的稿子"}]}]}));
        const material=await prepared;
        const grant=JSON.parse(process.env.GRANT);
        if (action==="expiry") Date.now=()=>Date.parse(grant.expires_at)+1;
        else {
          const value={revoke:"model_summary",pause:true,mode:"rehearsal"}[action]??{...grant,licensed:false};
          const reply=await service.settings.call({ctx:{invocation:{peer:{principal:{kind:"owner"}}}}},
            JSON.stringify({action:automatic?"grant":action,value}));
          assert.ok(JSON.parse(reply).saved);
        }
        release();
        await new Promise(resolve=>setImmediate(resolve));
        close();
        assert.equal(streams,0);
        assert.ok(material.expires_ms<=Date.parse(grant.expires_at));
    """], cwd=installed, capture_output=True, text=True, timeout=20,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "PYTHON": sys.executable, "JOB": job,
             "ACTION": action, "GRANT": json.dumps(grants["model_summary"])})
    assert not result.returncode, result.stderr
