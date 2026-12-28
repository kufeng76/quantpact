import {test} from "node:test";
import assert from "node:assert/strict";
import {copyAuthor,canRefresh} from "../src/quantpact/static/review.mjs";
test("explicit copies cannot silently bind old numbers or notes to a new batch",()=>{
 const old={notes:"看 {{net}}",order:"check",rationale:"私密",extra:"delta",title:"旧标题"};
 assert.deepEqual(copyAuthor(old),{notes:"看 [需重新引用]",title:"旧标题",intro:"",ending:""});
 assert.equal(canRefresh(3,4,false),false);
});
