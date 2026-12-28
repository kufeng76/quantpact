import {test} from 'node:test';
import assert from 'node:assert/strict';
import {featureFields,resetReview,allowExport} from '../src/quantpact/static/review.mjs';
test('group and cut belong to reviewed edits',()=>{
  for(const key of ["cut","group","title","order"]) assert.ok(featureFields.includes(key));
  const checks=[1,2,3].map(()=>({checked:true}));
  resetReview(checks);
  assert.equal(allowExport("old",false,checks),false);
});
