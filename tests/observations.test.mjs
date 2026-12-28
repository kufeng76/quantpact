import test from 'node:test';
import assert from 'node:assert/strict';
import {observation, saveAttempt} from '../src/quantpact/static/review.mjs';
import {summarizeDays} from '../src/quantpact/static/health.mjs';
test('test_retry_is_one_save', async()=>{
 let requests=0, retries=0;
 const resp=await saveAttempt({},async()=>{
   if(++requests<3)throw Object.assign(new Error(),{code:"MARKET_BUSY"});
   return {version:1};
 },()=>true,async()=>retries++);
 assert.deepEqual([requests,retries,resp.version],[3,2,1]);
 assert.deepEqual(observation('browser_save','confirmed',705),{kind:'browser_save',status:'confirmed',ms:800});
});
test('test_lost_export_ack',()=>{
 const value=observation("browser_export","unconfirmed",11);
 assert.equal(value.ms,25);
 assert.equal(value.status,'unconfirmed');
 assert.match(summarizeDays({state:"disabled",days:[]},false).join(" "),/未开启/);
 assert.doesNotMatch(summarizeDays({state:"ok",days:[{events:{save:{count:2,results:{ok:2}}}}]},true).join(" "),/草稿/);
});

test('copy is not a startup proof',async()=>{
 const {protectionLines}=await import('../src/quantpact/static/health.mjs');
 assert.match(protectionLines({restore:'copied',coverage:'changed'}).join(' '),/未验证启动/);
 assert.match(protectionLines({restore:'failed',coverage:'same'}).join(' '),/启动验证失败/);
 assert.doesNotMatch(protectionLines({}).join(' '),/已验证启动/);
});
