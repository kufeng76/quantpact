import {test} from "node:test";
import assert from "node:assert/strict";
import {saveAttempt,sameSavedEdit,issueFields} from "../src/quantpact/static/review.mjs";

const fields=Object.fromEntries(issueFields.map(k=>[k,""]));
const sent={...fields,day:"2026-01-06",digest:"A",issue15:true,topic:"board",version:2};
const stored={day:sent.day,digest:"A",topic:"board",version:3,issue15:true,conflict:false,edits:fields};
function failure(code){throw Object.assign(new Error(),{code});}

test("retry only a confirmed lock miss and stop after three waits",async()=>{
  for(const [code,n,attempts] of [["MARKET_BUSY",2,3],["MARKET_BUSY",5,4],["DRAFT_CONFLICT",1,1],["BATCH_CHANGED",1,1]]){
    const delays=[];
    let tries=0;
    const save=()=>saveAttempt(sent,async()=>++tries<=n?failure(code):stored,()=>true,ms=>delays.push(ms));
    if(n<attempts) assert.equal((await save()).version,3);
    else await assert.rejects(save,{code});
    assert.equal(tries,attempts);
    assert.deepEqual(delays,[150,350,700].slice(0,tries-1));
  }
});
test("new edits cancel the old retry",async()=>{
  let calls=0, changed=false;
  const result=await saveAttempt(sent,async()=>{calls++;failure("MARKET_BUSY");},
    ()=>!changed,()=>{changed=true;});
  assert.equal(result,null);
  assert.equal(calls,1);
});
test("unknown save outcome is read back, never replayed",async()=>{
  const calls=[];
  const result=await saveAttempt(sent,async action=>{
    calls.push(action);
    if(action==="save") throw new TypeError("offline");
    return {current:stored};
  },()=>true);
  assert.deepEqual(calls,["save","restore"]);
  assert.equal(result.version,3);
  for(const changed of [{day:"tomorrow"},{topic:"volume"},{digest:"B"},{issue15:false},{feature:true},
    {version:4},{conflict:true},{edits:{...fields,title:"x"}},{edits:{}}]){
    assert.equal(sameSavedEdit(sent,{...stored,...changed}),false);
  }
  await assert.rejects(()=>saveAttempt(sent,async a=>a==="save"?failure("SAVE_UNCONFIRMED"):{current:null},()=>true),
    {code:"SAVE_UNCONFIRMED"});
});

test("a late conflict only confirms the earlier copy",async()=>{
  const {conflictNotice}=await import("../src/quantpact/static/review.mjs");
  let revision=1;
  let reject;
  const sentRevision=revision;
  const request=saveAttempt(sent,()=>new Promise((_,fail)=>{reject=fail;}),()=>true);
  revision++;
  reject(Object.assign(new Error("本次修改另存为冲突副本"),{code:"DRAFT_CONFLICT"}));
  const error=await request.catch(e=>e);
  assert.match(conflictNotice(error,sentRevision,revision),/当前输入尚未保存/);
  assert.equal(conflictNotice(error,1,1),error.message);
});

test("export uncertainty never claims an archive or retries",async()=>{
  const {exportNotice, retryDelay}=await import("../src/quantpact/static/review.mjs");
  assert.match(exportNotice(new Error("offline")),/核对.*归档/);
  assert.match(exportNotice({code:"BATCH_CHANGED",message:"换批"}),/换批/);
  assert.equal(retryDelay("SAVE_UNCONFIRMED",0),null);
});

test("a late export error leaves current review intact and alerts separately",async()=>{
  const {exportFeedback}=await import("../src/quantpact/static/review.mjs");
  const late=exportFeedback(new Error("offline"),1,2);
  assert.equal(late.invalidate,false);
  assert.match(late.message,/上次导出.*归档/);
  assert.equal(exportFeedback(new Error("offline"),2,2).invalidate,true);
});
