import {test} from "node:test";
import assert from "node:assert/strict";
import {resetReview,allowExport} from "../src/quantpact/static/review.mjs";
test("a recovered or edited draft requires three new approvals",()=>{
 const boxes=[{checked:true},{checked:true},{checked:true}];
 assert.equal(allowExport("proof",false,boxes),true);
 assert.equal(allowExport("proof",true,boxes),false);
 resetReview(boxes);
 assert.ok(boxes.every(x=>!x.checked));
 assert.equal(allowExport("proof",false,boxes),false);
});
import {draftTopic} from "../src/quantpact/static/review.mjs";
test("reload selected valid topic and reject unavailable ones",()=>{
  assert.equal(draftTopic("?topic=breadth",["board","breadth"]),"breadth");
  assert.equal(draftTopic("?topic=other",["board"]),"board");
  assert.equal(draftTopic("?topic=board",[]),undefined);
});
import {singleWriter,canRefresh} from "../src/quantpact/static/review.mjs";
test("concurrent save requests share a single drain and edits block reload",async()=>{
  const writes=[];
  let revision=1, saved=0, finish;
  const flush=singleWriter(async()=>{
    while(saved!==revision){
      const r=revision;
      writes.push([r,saved]);
      if(r===1) await new Promise(resolve=>{finish=resolve;});
      saved=r;
    }
    return true;
  });
  const first=flush();
  revision=2;
  const second=flush();
  finish();
  assert.deepEqual(await Promise.all([first,second]),[true,true]);
  assert.deepEqual(writes,[[1,0],[2,1]]);
  assert.equal(canRefresh(1,2,false),false);
  assert.equal(canRefresh(1,1,true),false);
  assert.equal(canRefresh(1,1,false),true);
});
