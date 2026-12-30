import test from 'node:test';
import assert from 'node:assert/strict';
import {parseFence, renderArticle} from './article.ts';

const job = {job_id:'b'.repeat(32), revision:1};
test('a fence identifies one version and cannot carry instructions', () => {
  assert.deepEqual(parseFence(JSON.stringify(job)), job);
  for (const code of ['hello', '{"job_id":"x"}', JSON.stringify({...job, path:'test'}),
    JSON.stringify({...job, revision:true}), JSON.stringify({...job,revision:0}), ' '.repeat(2000),
    JSON.stringify(job).replace('1}', '1,"revision":2}')]) assert.equal(parseFence(code), null);
});

test('all paragraphs and pictures become text and PNG nodes only', () => {
  const h = (type, props, ...children) => ({type,props,children});
  const blocks = [1,2,3].map(i => ({
    heading:'标题'+i, paragraphs:['第一段','第二段'+i],
    figures:[{file:'0'+i+'.png', title:'图'+i, alt:'图说'+i, caption:'说明'+i}]
  }));
  const reader = {title:'<script>bad()</script>', notice:'合成演练', byline:'作者', summary:'摘要',
    cover_alt:'封面', blocks, footer:'资料来源'};
  const images = Object.fromEntries(['cover.png','01.png','02.png','03.png'].map(k=>[k,'iVBORw0KGgo=']));
  const data = {...job, reader, images, reason:'待核对'};
  const result = renderArticle(h, data);
  const flat = [];
  const visit = x => {
    if (Array.isArray(x)) return x.forEach(visit);
    flat.push(x);
    if (x?.children) visit(x.children);
  };
  visit(result);
  for(const item of [reader.title,reader.footer,'第二段3','说明3','待核对']) assert.ok(flat.includes(item));
  const pics = flat.filter(x=>x?.type==='img');
  assert.deepEqual(pics.map(item=>item.props.alt),['封面','图说1','图说2','图说3']);
  assert.ok(pics.every(item=>item.props.src==='data:image/png;base64,iVBORw0KGgo='));
  assert.ok(flat.every(x=> !x?.props?.dangerouslySetInnerHTML));
  images['02.png']='https://invalid.example/graphic';
  assert.throws(()=>renderArticle(h, data));
});

test('the cover opens at reading width, Escape and close return to the article', () => {
  const h = (type, props, ...children) => ({type,props,children});
  const view = renderArticle(h, {revision:1, synthetic:true, reason:'合成演练，禁止上传。待人工核对',
    reader:{blocks:[], cover_alt:'封面', title:'核对净额', notice:'合成演练，非真实行情，禁止上传 · 不构成投资建议'},
    images:{'cover.png':'iVBORw0KGgo='}});
  assert.equal(JSON.stringify(view).match(/合成演练/g).length,1);
  assert.ok(JSON.stringify(view).includes('人工核对'));
  const trigger = view.children.find(x=>x?.type==='button');
  assert.match(trigger.props['aria-label'], /放大.*封面/);
  const nodes = [];
  const doc = {body:{append(){}}, createElement(type){
    const element = {type,style:{},append(){},setAttribute(){},showModal(){this.open=true},
      close(){this.open=false;this.onclose()}, remove(){this.removed=true}};
    nodes.push(element);
    return element;
  }};
  const open = () => trigger.props.onClick({currentTarget:{ownerDocument:doc},stopPropagation(){}});
  open();
  const dialog = nodes.find(x=>x.type==='dialog');
  assert.equal(dialog.open,true);
  const picture = nodes.find(x=>x.type==='img');
  assert.equal(picture.alt,'封面');
  assert.match(picture.style.cssText, /object-fit:contain/);
  const toggle = nodes.find(x=>x.type==='button' && x.textContent.includes('原图'));
  toggle.onclick();
  assert.match(picture.style.cssText, /width:auto/);
  assert.ok(toggle.textContent.includes('适应'));
  toggle.onclick();
  assert.match(picture.style.cssText, /object-fit:contain/);
  assert.equal(picture.src,'data:image/png;base64,iVBORw0KGgo=');
  nodes.find(x=>x.type==='button' && x.textContent.includes('关闭')).onclick();
  assert.equal(dialog.removed,true);
  nodes.length=0;
  open();
  const next = nodes.find(x=>x.type==='dialog');
  next.onkeydown({key:'Escape',preventDefault(){}});
  assert.equal(next.removed,true);
});

test('only review may span three leases on the same revision', async () => {
  const {waitForStage, renderReceipt} = await import('./article.ts');
  const elapsed = waitForStage();
  for (const [revision,stage] of [[1,'copy'],[2,'repair'],[3,'repair'],[3,'critique']]) {
    const polls = stage==='critique'?440:110;
    for (let i=1; i<polls; i++) assert.equal(elapsed({revision,stage}),false);
    assert.equal(elapsed({revision,stage}),true);
  }
  assert.equal(elapsed({revision:4,stage:'critique'}),false);
  const h = (type,props,...children)=>({type,props,children});
  const status = renderReceipt(h, {...job,stage:'repair',budget:{model_left:2,repairs_left:1},
    notes:['标题 · 第 1 句 · 核对分母']});
  for(const label of ['定向返修','写作与终审剩余 2 个名额','事实复核、修订裁定与超时恢复另计','返修剩余 1','核对分母']) assert.ok(JSON.stringify(status).includes(label));
});

test("only trusted clicks send scoped edits, historical editions navigate explicitly", async () => {
  const {renderEditor} = await import("./article.ts");
  const h = (type,props,...children) => ({type,props,children});
  const view = {...job, revision:5, current_revision:5, editable:true, previous:[3,1], changes:[{field:"lead",before:"原开头",after:"新开头"},{field:"comparison",paragraph:2,before:"过去",after:"后来"}],
    budget:{model_left:1}, style:"plain", topics:[{rank:2,question:"备选"}], prose:{lead:"原开头"},
    week:{week:"2026-W52",ratings:{},issues:[],seconds:0}};
  const actions = [];
  function buttons(data) {
    const result = [];
    function visit(node) {
      if (node?.type === "button") result.push(node);
      if (node?.children) node.children.flat(Infinity).forEach(visit);
    }
    visit(renderEditor(h,data,rev=>actions.push(rev),(key,value)=>actions.push([key,value])));
    return result;
  }
  const click = (item, isTrusted=true) => item.props.onClick({nativeEvent:{isTrusted}, stopPropagation(){}});
  const text = JSON.stringify(renderEditor(h,view,()=>{},()=>{}).children[0]);
  assert.ok(text.includes("开头") && text.includes("对照第 2 段") && text.includes("新开头"));
  assert.ok(!text.includes("主证据"));
  const column = {...view, prose:{...view.prose, title:"主标题", cover_line:"图上短题",comparison:["甲","乙"]}};
  const editor = JSON.stringify(renderEditor(h,column,()=>{},()=>{}));
  assert.ok(editor.includes("封面标题") && editor.includes("对照 · 第 2 段"));
  assert.ok(!editor.includes("标题与封面") && !editor.includes("对照 · 第 3 段"));
  assert.ok(JSON.stringify(renderEditor(h,view,()=>{},()=>{})).includes("标题与封面"));
  const controls = buttons(view);
  const restore = controls.find(e=>e.children.join("").includes("恢复上版"));
  click(restore,false);
  assert.deepEqual(actions,[]);
  click(restore);
  assert.deepEqual(actions,[["revise",{patch:{op:"restore",revision:3},review:false}]]);
  const old = buttons({...view, editable:false, revision:1, previous:[]});
  assert.ok(!old.some(e=>/保存|采用|恢复上版/.test(e.children.join(""))));
  click(old.find(e=>e.children.join("").includes("当前版")));
  assert.equal(actions.at(-1),5);
});

test("rating time begins on first reader display of each version", async () => {
  const {readingTimer} = await import("./article.ts");
  const elapsed = readingTimer();
  assert.equal(elapsed({...job,pending:true}, 0),0);
  assert.equal(elapsed({...job,reader:{}}, 30000),0);
  assert.equal(elapsed({...job,reader:{}}, 35500),5);
  assert.equal(elapsed({...job,revision:2,pending:true},40000),0);
  assert.equal(elapsed({...job,revision:2,reader:{}},62000),0);
  assert.equal(elapsed({...job,revision:2,reader:{}},64000),2);
  assert.equal(elapsed({...job,reader:{}},65000),0);
});

test('a chat snapshot never promises a still-pending approval after the dialog changes', async()=>{
  const {readerSnapshot, renderReceipt} = await import('./article.ts');
  const h = (type,props,...children)=>({type,props,children});
  const ready = {...job,stage:'ready',images:{'cover.png':'iVBORw0KGgo='},synthetic:false,notes:[],
    budget:{model_left:1,repairs_left:2},reason:'待作者确认',reader:{cover_alt:'封面',blocks:[],title:'文章'}};
  const snapshot = readerSnapshot(ready);
  const body = JSON.stringify([renderArticle(h,snapshot),renderReceipt(h,snapshot)]);
  for(const hint of ['快照','查看日稿','刷新版本']) assert.ok(body.includes(hint),hint);
  assert.ok(!body.includes('待作者确认'));
  assert.match(JSON.stringify(renderReceipt(h,ready)),/待作者确认/);
  const pending = {...ready,stage:'copy'};
  assert.equal(readerSnapshot(pending),pending);
});

test("last-call topic switch needs explicit private-only consent and alternatives are visible", async()=>{
  const {renderEditor} = await import("./article.ts");
  const h = (type,props,...children)=>({type,props,children});
  const actions=[];
  const ui=renderEditor(h,{...job, previous:[], editable:true, budget:{model_left:1},
    topics:[{rank:2,question:"另一题"}], prose:{alternatives:["候选甲","候选乙"]},
    week:{ratings:{},issues:{}}},()=>{},(...args)=>actions.push(args));
  const nodes=[];
  const walk=n=>{nodes.push(n); n?.children?.forEach(walk)};
  walk(ui);
  for(const word of ["候选甲","候选乙","独立审校","私人","恢复"]) assert.ok(JSON.stringify(ui).includes(word),word);
  const choose=nodes.find(n=>n?.type==="button" && n.children.join("").includes("另一题"));
  const consent=nodes.find(n=>n?.props?.["aria-label"]==="接受仅供私人查看");
  const click=()=>choose.props.onClick({nativeEvent:{isTrusted:true},stopPropagation(){}});
  click();
  assert.deepEqual(actions,[]);
  consent.props.ref.current={checked:true};
  click();
  assert.deepEqual(actions,[["revise",{patch:{op:"topic",rank:2,accept_private:true},review:false}]]);
});

function settingsRoot() {
  class Element {
    constructor(tag){this.tag=tag; this.children=[]}
    setAttribute(name,value){this[name]=value}
    append(...items){this.children.push(...items)}
    replaceChildren(...items){this.children=items}
    all(){return [this,...this.children.flatMap(child=>child.all())]}
  }
  const root=new Element("root");
  root.ownerDocument={createElement:tag=>new Element(tag),createTextNode:textContent=>Object.assign(new Element("text"),{textContent})};
  return root;
}

test("settings distinguish no text, no content and completed streams without exposing payloads", async()=>{
  const {mountSettings}=await import("./settings.ts");
  const root=settingsRoot();
  const call={stage:"critique",status:"timeout",prepared_ms:5,request_ms:105,
    first_event_ms:120,first_text_ms:180,first_content_ms:null,last_text_ms:200,finish_ms:null,
    end_ms:240000,output_chars:2,text:"PRIVATE_SENTINEL"};
  const state={mode:"live",paused:false,preferences:{banned_words:[],private_examples:[]},grants:[],
    timings:[{...call,status:"refused"},{...call,status:"empty_timeout"},call,{...call,stage:"copy",status:"ok",first_content_ms:1105,last_text_ms:2200,
      finish_ms:2600,end_ms:2700,output_chars:980}]};
  await mountSettings(root,{account:"author",read:async()=>state});
  const rows=root.all().find(x=>x.tag==="details" && x.children[0].textContent==="最近模型耗时");
  const info=rows.all().map(x=>x.textContent).join(" ");
  for(const message of ["写作","审稿","超时","无回复超时","模型拒绝","未收到正文","等待正文 1.00 秒","发出前其他处理 0.10 秒","980 字符","本次启动"])
    assert.ok(info.includes(message),message);
  assert.ok(info.indexOf("写作")<info.indexOf("审稿"));
  assert.ok(!/PRIVATE_SENTINEL|undefined|NaN/.test(info));
  assert.equal(rows.all().filter(x=>x.tag==="button").length,0);
});

test("settings require the displayed destination and show only read-only draft receipts", async()=>{
  const {mountSettings}=await import("./settings.ts");
  const root=settingsRoot();
  const target="wx0123456789abcdef";
  let saved, calls=0;
  await mountSettings(root,{account:"author",read:async()=>({mode:"live",paused:false,draft_target:target,
    preferences:{banned_words:[],private_examples:[]},grants:[{action:"account_draft",account_alias:"author",
      account_id:"mock-old",enabled:true,licensed:true,basis:"old",expires_at:"2030-01-01T00:00:00Z"}]}),
    setGrant:async grant=>{saved=grant},
    history:async()=>{calls++;return [{day:"2026-01-02",revision:3,route:"mock",account_alias:"author",
      account_id:"mock-old",media_id:"mock-123",state:"sync_unknown"}]}});
  const group=label=>root.all().find(x=>x.tag==="details" && x.children[0].textContent===label);
  assert.ok(root.all().some(x=>x.textContent?.includes("每日市场观察")));
  const draft=group("写入指定公众号草稿箱").all();
  assert.ok(draft.some(x=>x.textContent?.includes(target)));
  const [enabled,licensed,basis,expiry]=draft.filter(x=>x.tag==="input");
  assert.ok(!enabled.checked && !licensed.checked && !basis.value && !expiry.value);
  enabled.checked=licensed.checked=true;
  basis.value="new"; expiry.value="2030-01-01T20:00";
  await draft.find(x=>x.textContent==="保存此用途").onclick({isTrusted:true});
  assert.equal(saved.account_id,target);
  const history=group("草稿回执记录");
  const show=history.all().find(x=>x.tag==="button");
  await show.onclick({isTrusted:false});
  assert.equal(calls,0);
  await show.onclick({isTrusted:true});
  assert.equal(calls,1);
  assert.equal(history.all().filter(x=>x.tag==="button").length,1);
  const text=history.all().map(x=>x.textContent).join("");
  for(const word of ["模拟","未上传","2026-01-02","mock-old","mock-123","待核对"]) assert.ok(text.includes(word));
});

test("meeting sends a selected claim only after owner interaction, then shows a sandboxed draft",async()=>{
  const {mountSettings}=await import("./settings.ts");
  const root=settingsRoot(), requests=[];
  const view={day:"2026-06-26",synthetic:true,stamp:"first",cards:[{key:"ma",genre:"严肃研究",question:"均线？",
    finding:"一涨一平",claims:["一涨一平"],suggest:"写",charts:2}],history:[]};
  const create=root.ownerDocument.createElement;
  root.ownerDocument.createElement=tag=>Object.assign(create(tag),{style:{}});
  await mountSettings(root,{account:"author",model:"host:test",read:async()=>({mode:"rehearsal",
      paused:false,preferences:{banned_words:[],private_examples:[]},grants:[]}),
    meeting:async args=>{
      requests.push(args);
      return requests.length===1?view:{...view,version:1,claim:"一涨一平",state:"写",html:"<article>审校稿</article>"};
    }});
  const click=(text,isTrusted=true)=>root.all().find(x=>x.tag==="button"&&x.textContent===text).onclick({isTrusted});
  await click("核对本期选题",false);
  assert.equal(requests.length,0);
  await click("核对本期选题");
  for(const field of root.all().filter(x=>x.tag==="select")) field.value=field.children[0].textContent;
  await click("写成待审稿");
  assert.deepEqual(requests[1],{action:"写",stamp:"first",key:"ma",
    layout:{claim:"一涨一平",lead:"直说",tone:"认真",length:"短稿",charts:1,form:"条形图"}});
  const frame=root.all().find(x=>x.tag==="iframe");
  assert.equal(frame.sandbox,"");
  assert.ok(frame.srcdoc.includes("审校稿"));
  assert.ok(!root.all().some(x=>x.textContent==="主编确认本版"));
});
