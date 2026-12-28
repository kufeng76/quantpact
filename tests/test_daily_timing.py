"""Drive the installed host with a deterministic stream, lease and monotonic clock."""
import os
import subprocess
import sys

from tools.build_dsh_plugin import build_bundle


def test_owner_stream_timings_are_bounded_private_and_do_not_change_dispatch(tmp_path):
    from quantpact.daily_policy import OperatorSettings

    installed = build_bundle(tmp_path / "plugin", "daily")
    OperatorSettings(tmp_path).pause(False)
    result = subprocess.run(["node", "--input-type=module", "-e", r"""
        import assert from "node:assert/strict";
        import children from "node:child_process";
        import {syncBuiltinESMExports} from "node:module";
        import {apply} from "./index.js";

        let now, stop, deadline, stream, settled, service, listener;
        performance.now = () => now;
        AbortSignal.timeout = () => (deadline = new AbortController()).signal;
        const execute = children.execFile;
        children.execFile = (file,args,opts,callback) => {
          const op = args.at(-1);
          if (op === "settings") return execute(file,args,opts,callback);
          return {stdin:{on(){}, end(input) {
            const {data} = JSON.parse(input);
            let view = {};
            if (op === "open") view = {next:"host_critique",stage:"critique",job_id:"private",revision:1};
            if (op === "prepare") {
              now = 1030;
              view = {prompt:"PRIVATE_PROMPT",stage:"critique",request_id:"PRIVATE_ID",expires_ms:Date.now()+240000};
            }
            if (op === "submit" || op === "failed") settled.resolve(data.failure ?? op);
            callback(null,JSON.stringify(view));
          }}};
        };
        syncBuiltinESMExports();

        const route = {provider:"host",model:"chosen"};
        const services = {agentDefaultModel:{currentSelection:()=>route},
          agentPresets:{composedPreset:()=>"quantpact-daily"},
          llm:{async prepareCall(config){now=1010; return {config,stream};}}};
        apply({provide(){},set(k,v){service=v},get:k=>services[k],on(k,f){listener=f}},
          {account:"author",python:process.env.PYTHON});
        const read = async (kind="owner",method="settings",data={action:"read"}) =>
          JSON.parse(await service[method].call({ctx:{invocation:{peer:{principal:{kind}}}}},JSON.stringify(data)));
        async function run(events, outcome) {
          now = 1000;
          stream = events;
          stop = new AbortController();
          settled = Promise.withResolvers();
          const messages = [{source:{kind:"user",rpcId:"private"},content:[{type:"text",text:"今天的稿子"}]}];
          await listener({agent:{ctx:{},model:{current:()=>route}},signal:stop.signal,modelSelection:route},
            async()=>({kind:"enter",messages}));
          assert.equal(await settled.promise,outcome);
        }

        await run(async function*() {
          now=1040; yield {type:"reasoning-delta",text:"PRIVATE_REASONING"};
          now=1050; yield {type:"text-delta",text:""};
          now=1060; yield {type:"text-delta",text:" \n"};
          now=1080; yield {type:"text-delta",text:'{"稿":"\uD83D'};
          now=1090; yield {type:"text-delta",text:'\uDE00"}'};
          now=1095; yield {type:"text-delta",text:""};
          now=1100; yield {type:"finish",reason:{kind:"stop"}};
          now=1120;
        }, "submit");
        const snapshot = await read();
        assert.ok(snapshot.settings,JSON.stringify(snapshot));
        assert.deepEqual(snapshot.settings.timings, [{
          stage:"critique",status:"ok",prepared_ms:10,request_ms:30,first_event_ms:40,
          first_text_ms:60,first_content_ms:80,last_text_ms:90,finish_ms:100,end_ms:120,output_chars:11
        }]);
        const guest = await read("guest");
        assert.ok(guest.error);
        assert.ok(!JSON.stringify(guest).includes("timings"));
        assert.equal((await read("owner","settings",{action:"read",extra:true})).settings?.timings,undefined);
        assert.equal((await read("owner","preview")).timings,undefined);

        await run(async function*(){now=241000; deadline.abort(); throw Error("private");}, "timeout");
        await run(async function*(){
          now=1100; yield {type:"text-delta",text:" \t"};
          now=241000; deadline.abort(); throw Error("private");
        }, "timeout");
        await run(async function*(){stop.abort(); throw Error("PRIVATE");}, "stopped");
        await run(async function*(){throw Error("/home/PRIVATE");}, "network");
        await run(async function*(){yield {type:"finish",reason:{kind:"PRIVATE"}};}, "network");
        await run(async function*(){
          yield {type:"text-delta",text:"PRIVATE"};
          yield {type:"finish",reason:{kind:"stop"}};
        }, "invalid");
        const rows = (await read()).settings?.timings;
        assert.deepEqual(rows.map(t=>t.status),["ok","timeout","timeout","stopped","network","network","invalid"]);
        assert.deepEqual(rows[1],{stage:"critique",status:"timeout",prepared_ms:10,request_ms:30,
          first_event_ms:null,first_text_ms:null,first_content_ms:null,last_text_ms:null,
          finish_ms:null,end_ms:240000,output_chars:0});
        assert.deepEqual(rows[2],{...rows[1],first_event_ms:100,first_text_ms:100,last_text_ms:100,output_chars:2});
        assert.equal(rows[5].finish_ms,30);
        assert.ok(!JSON.stringify(rows).includes("PRIVATE"));
        await run(async function*(){}, "network");
        await run(async function*(){
          now=1060; yield {type:"text-delta",text:"{}"};
          now=1070; yield {type:"finish",reason:{kind:"stop"}};
          now=241000; deadline.abort();
        }, "timeout");
        for (let i=0; i<7; i++) await run(async function*(){throw {code:"CONTENT_REFUSED"};}, "refused");
        const recent = (await read()).settings.timings;
        assert.deepEqual(recent.map(t=>t.status),
          ["timeout","timeout","stopped","network","network","invalid","network","timeout",
           "refused","refused","refused","refused","refused","refused","refused"]);
        assert.deepEqual(recent.at(-9),{...rows[1],status:"network",end_ms:30});
        assert.deepEqual(recent.at(-8),{...rows[1],first_event_ms:60,first_text_ms:60,
          first_content_ms:60,last_text_ms:60,finish_ms:70,output_chars:2});

        async function* complete() {
          now=1040; yield {type:"text-delta",text:"{}"};
          now=1050; yield {type:"finish",reason:{kind:"stop"}};
          now=1060;
        }
        // Even a backwards jump hidden by millisecond rounding invalidates this sample.
        for (const [at,bad] of [[1050,1039.9],[1060,1049],[1000,"1000"],[1000,NaN],
                              [1010,Infinity],[1030,NaN],[1040,Infinity],[1060,NaN]]) {
          performance.now = () => now === at ? bad : now;
          await run(complete, "submit");
        }
        performance.now = () => {throw Error("PRIVATE_CLOCK");};
        await run(complete, "submit");
        await run(async function*(){throw Error();}, "network");
        assert.deepEqual((await read()).settings.timings,recent);
    """], cwd=installed, capture_output=True, text=True, timeout=20,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), "PYTHON": sys.executable,
             "QUANTPACT_DAILY_ROOT": str(tmp_path)})
    assert not result.returncode, result.stderr
