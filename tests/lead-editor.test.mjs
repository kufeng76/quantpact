import {test} from "node:test";
import assert from "node:assert/strict";
import {leadFields,resetReview,allowExport} from "../src/quantpact/static/review.mjs";
test("evidence and article mode survive editing and require review",()=>{
  assert(leadFields.includes("angle") && leadFields.includes("mode"));
  const boxes=[1,2,3].map(()=>({checked:true}));
  resetReview(boxes);
  assert(!allowExport("stale",false,boxes));
});
