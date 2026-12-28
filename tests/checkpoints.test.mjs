import {test} from "node:test";
import assert from "node:assert/strict";
import {mayApply} from "../src/quantpact/static/checkpoints.mjs";
test("do not apply an older comparison to a modified editor",()=>{
  const start={topic:"history",revision:2,version:1};
  assert.equal(mayApply(start,{...start}),true);
  for(const patch of [{topic:"board"},{version:2},{revision:3}])
    assert.equal(mayApply(start,{...start,...patch}),false);
});

import {issueFields,saveAttempt} from "../src/quantpact/static/review.mjs";
test("ten lost receipts with explicit format, no write is replayed",async()=>{
  for(let version=0;version<10;version++){
    const edits=Object.fromEntries(issueFields.map(k=>[k,k==="notes"?"稿"+version:""]));
    const sent={format:"issue15",day:"2026-01-06",topic:"board",digest:"A",version,...edits};
    const calls=[];
    const result=await saveAttempt(sent,async action=>{
      calls.push(action);
      if(action==="save")throw new Error("lost");
      return {current:{...sent,version:version+1,issue15:true,edits}};
    },()=>true);
    assert.equal(result.version,version+1);
    assert.deepEqual(calls,["save","restore"]);
  }
});

import {dateSummary} from "../src/quantpact/static/health.mjs";
test("show actual route dates, including waiting and stale historical views",()=>{
  const day="2026-01-06";
  assert.equal(dateSummary({market:{actual_day:"2026-01-05",target_day:day},watchlist:{actual_day:day,target_day:day}}),
    "全市场仍截至 2026-01-05，自选已到 2026-01-06");
  assert.equal(dateSummary({market:{},watchlist:{}}),"全市场日期未知，自选日期未知");
});
