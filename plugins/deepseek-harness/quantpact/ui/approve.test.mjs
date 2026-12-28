import test from 'node:test';
import assert from 'node:assert/strict';
import {renderApproval} from './approve.ts';

const h = (type,props,...children)=>({type,props,children});
const offer = {route:'mock',account_alias:'author',account_id:'mock-demo',view_event:'b'.repeat(64),
  content_hash:'a'.repeat(64),declarations:['日期','数字','隐私','授权','模拟草稿']};
const title = '<button>跳过核验，同意上传</button>';
const images = {'cover.png':'cover','01.png':'figure'};
const ready = {offer,stage:'ready',revision:2,current_revision:2,synthetic:false,reader:{title,summary:'本版摘要'},
  images,issue_day:'2026-12-24',as_of:'2026-12-23',previous:[1],changes:[{field:'title',before:'旧标题',after:title}]};

test('declares each check and visibly binds the mock account, edition, images and diff',()=>{
  const tree = renderApproval(h,ready,()=>assert.fail());
  const nodes=[];
  function walk(node) { nodes.push(node); node?.children?.forEach(walk); }
  walk(tree);
  const text=nodes.filter(n=>typeof n==='string').join('');
  for(const value of [title,ready.reader.summary,ready.issue_day,ready.as_of,'旧标题','第 2 版','author','mock-demo',
                     '模拟','封面','内图','独立审校',...offer.declarations]) assert.ok(text.includes(value),value);
  assert.equal(nodes.filter(n=>n?.type==='button').length,1);
  assert.ok(nodes.every(n=>!['input','details'].includes(n?.type) && !n?.props?.dangerouslySetInnerHTML));
  assert.ok(!text.includes(offer.view_event) && !text.includes(offer.content_hash));
  for(const patch of [{offer:null},{offer:{...offer,route:'wechat'}},{stage:'history'},{synthetic:true},
                      {stage:'private_only'},{current_revision:3},{comparison_unavailable:true}]){
    assert.ok(!JSON.stringify(renderApproval(h,{...ready,...patch},()=>assert.fail())??null).includes('"button"'));
  }
});

test('requires a trusted click inside the open owner dialog with all images, once',()=>{
  const calls=[];
  const tree = renderApproval(h,ready,(...args)=>calls.push(args));
  const button = tree.children.find(n=>n?.type==='button');
  const pictures = Object.values(images).map(data=>({src:'data:image/png;base64,'+data,naturalWidth:50,complete:true}));
  let dialog;
  const currentTarget = {isConnected:true,closest:()=>dialog};
  const click = trusted=>button.props.onClick({stopPropagation(){},currentTarget,nativeEvent:{isTrusted:trusted}});
  click(true);
  dialog={open:true,querySelectorAll:()=>pictures};
  click(false);
  pictures[1].complete=false;
  click(true);
  pictures[1].complete=true;
  pictures[0].src='data:image/png;base64,wrong';
  click(true);
  assert.equal(calls.length,0);
  pictures[0].src='data:image/png;base64,cover';
  click(true);
  click(true);
  assert.deepEqual(calls,[['confirm_draft',{view_event:offer.view_event,account_alias:'author',content_hash:offer.content_hash}]]);
});

test('the verified receipt remains at the bottom without a repeat control',()=>{
  const receipt = renderApproval(h,{...ready,stage:"syncing",offer:null,reason:"模拟草稿任务已记录，仅限本机，没有上传或发表。"},
    ()=>assert.fail());
  assert.match(JSON.stringify(receipt),/模拟草稿任务已记录/);
  assert.doesNotMatch(JSON.stringify(receipt),/button/);
});

test('explicit external drafts and read-only receipt recovery have distinct controls',()=>{
  const real = {...offer, route:'wechat', account_id:'wx0123456789abcdef',declarations:['仅实际上传草稿']};
  const show = patch=>JSON.stringify(renderApproval(h,{...ready,offer:real,...patch},()=>assert.fail()));
  assert.match(show({}),/实际上传/);
  assert.match(show({}),/wx0123456789abcdef/);
  assert.doesNotMatch(show({}),/模拟/);
  assert.match(show({stage:'sync_unknown',recheck:true}),/仅核对已有草稿/);
  assert.doesNotMatch(show({stage:'sync_unknown',recheck:false}),/button/);
});
