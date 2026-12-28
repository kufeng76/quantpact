import test from 'node:test';
import assert from 'node:assert/strict';
import {issueFields,featureFields,copyAuthor,canRefresh,resetReview,allowExport} from '../src/quantpact/static/review.mjs';
test('independent history scope and stale proof',()=>{
 assert.deepEqual(issueFields,[...featureFields,'band']);
 assert.equal(copyAuthor({notes:'{{history.low.net}}'}).notes,'[需重新引用]');
 assert.equal(canRefresh(1,2,false),false);
 const checks=[1,2,3].map(()=>({checked:true}));
 resetReview(checks);
 assert.equal(allowExport('old',false,checks),false);
});
