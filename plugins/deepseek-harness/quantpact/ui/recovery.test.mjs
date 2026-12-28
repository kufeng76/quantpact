import test from "node:test";
import assert from "node:assert/strict";
import children from "node:child_process";
import fs from "node:fs";
import {syncBuiltinESMExports} from "node:module";
import {apply} from "./host.ts";

const route = {provider:"deepseek-account",model:"deepseek-flash"};
const review = {next:"host_critique",stage:"critique",job_id:"local",revision:3};

async function exercise(t, scenario, view=review) {
  let listener, service, deadline, model=route, ino=1;
  const stop = new AbortController();
  const sent=[],prepared=[],streamed=[];
  t.mock.method(fs,"statSync",()=>({dev:1,ino,ctimeNs:1}));
  t.mock.method(AbortSignal,"timeout",()=>(deadline=new AbortController()).signal);
  t.mock.method(children,"execFile",(file,args,config,cb)=>({stdin:{on(){},end(input){
    const {data}=JSON.parse(input), op=args.at(-1);
    sent.push({op,...data});
    let result={};
    if(op==="open") result=view;
    if(op==="prepare") result={stage:view.stage,prompt:"private",request_id:scenario==="stale"?"lease1":"lease"+prepared.length,expires_ms:Date.now()+300000};
    if(op==="failed") {
      // Even a spurious continuation cannot override a refusal, a partial reply or a route change.
      result=scenario==="wrongJob"?{...review,job_id:"other"}:scenario==="wrongVersion"?{...review,revision:5}:review;
      if(scenario==="switched") model={...route,model:"other"};
      if(scenario==="settings") ino++;
      if(scenario==="closed") result={next:"daily_status",state:"private_only"};
    }
    if(op==="settings") result={settings:{}};
    cb(null,JSON.stringify(result));
  }}}));
  syncBuiltinESMExports();
  const services={agentDefaultModel:{currentSelection:()=>model},agentPresets:{composedPreset:()=>"quantpact-daily"},
    llm:{async prepareCall(config) {
      prepared.push(config);
      if (scenario==="prepareSettings" && prepared.length===2) {
        await Promise.resolve();
        ino++;
      }
      return {config:scenario==="lostEffort"?route:config,async *stream(req){
        streamed.push(req);
        if((streamed.length>1 && scenario!=="twice") || streamed.length>2){
          yield {type:"text-delta",text:"{}"};yield {type:"finish",reason:{kind:"stop"}};return;
        }
        yield {type:"reasoning-delta",text:"private"};
        if(scenario==="network") throw Error();
        if(scenario==="refusal") throw Object.assign(Error(),{code:"CONTENT_REFUSED"});
        if(scenario==="decline") {yield {type:"finish",reason:{kind:"content-refused"}};return;}
        if(scenario==="partial") yield {type:"text-delta",text:" "};
        if(scenario==="finish") yield {type:"finish",reason:{kind:"stop"}};
        if(scenario==="cancel") stop.abort();
        deadline.abort(new DOMException("Timed out","TimeoutError"));
        if(scenario==="racedError") throw Error();
        if(scenario==="racedRefusal") throw {code:"CONTENT_REFUSED"};
        if(scenario==="late") yield {type:"text-delta",text:"{"};
        if(scenario==="lateFinish") yield {type:"finish",reason:{kind:"stop"}};
        throw req.signal.reason;
      }};
    }}};
  apply({provide(){},set(k,v){service=v},get:k=>services[k],on(k,f){listener=f}}, {account:"fake",python:"unused"});
  const messages=[{source:{kind:"user",rpcId:"test"},content:[{type:"text",text:"今天的稿子"}]}];
  await listener({agent:{ctx:{},model:{current:()=>model}},signal:stop.signal,modelSelection:route},async()=>({kind:"enter",messages}));
  await new Promise(resolve=>setImmediate(resolve));
  const {settings:{timings}}=JSON.parse(await service.settings.call({ctx:{invocation:{peer:{principal:{kind:"owner"}}}}},'{"action":"read"}'));
  t.mock.restoreAll();
  syncBuiltinESMExports();
  return {prepared,streamed,sent,timings};
}

test("only the configured review uses low effort, with a fresh lease after an empty timeout",async t=>{
  const {prepared,streamed,sent,timings}=await exercise(t,"empty");
  const low={...route,reasoningEffort:"low"};
  assert.deepEqual(prepared,[low,low]);
  assert.deepEqual(streamed.map(r=>r.reasoningEffort),["low","low"]);
  assert.notEqual(streamed[0].signal,streamed[1].signal);
  assert.deepEqual(sent.map(r=>r.op),["open","prepare","failed","prepare","submit","settings"]);
  assert.deepEqual(sent.filter(r=>r.request_id).map(r=>r.request_id),["lease1","lease2"]);
  assert.deepEqual(timings.map(x=>x.status),["empty_timeout","ok"]);
  assert.ok(!JSON.stringify(timings).includes("private"));
  const lost=await exercise(t,"lostEffort");
  assert.deepEqual(lost.sent.map(r=>r.op),["open","manual","settings"]);
  const copy=await exercise(t,"empty",{...review,next:"daily_evidence",stage:"copy"});
  assert.deepEqual(copy.prepared,[route]);
  assert.equal(copy.sent.find(r=>r.op==="failed").failure,"timeout");
});

test("a failed or incomplete stream never silently gets another opinion",async t=>{
  for(const [scenario,failure] of Object.entries({partial:"timeout",late:"timeout",finish:"timeout",lateFinish:"timeout",
    cancel:"stopped",refusal:"refused",decline:"refused",network:"network",closed:"empty_timeout",
    stale:"empty_timeout",racedError:"timeout",racedRefusal:"refused",wrongJob:"empty_timeout",wrongVersion:"empty_timeout",switched:"empty_timeout",settings:"empty_timeout",prepareSettings:"empty_timeout"})){
    const r=await exercise(t,scenario);
    assert.equal(r.streamed.length,1,scenario);
    assert.equal(r.sent.find(v=>v.op==="failed")?.failure,failure,scenario);
    assert.deepEqual(r.timings.map(v=>v.status),[failure],scenario);
  }
  const repeated=await exercise(t,"twice");
  assert.equal(repeated.streamed.length,2);
  assert.deepEqual(repeated.sent.filter(v=>v.op==="failed").map(v=>v.failure),["empty_timeout","timeout"]);
});
