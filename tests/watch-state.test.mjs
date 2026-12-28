import test from 'node:test';
import assert from 'node:assert/strict';
import {canNavigate, canEdit} from '../src/quantpact/static/watch-state.mjs';
const idle={requestedRevision:"a", currentRevision:"a", saving:false, dialogOpen:false, dirty:false};
test("refresh keeps editing enabled",()=>{
  assert.ok(canEdit({refreshing:true, saving:false}));
  assert.ok(!canEdit({saving:true}));
});
test("old reply cannot navigate",()=>{
  assert.ok(!canNavigate({...idle,currentRevision:"b"}));
  assert.ok(canNavigate(idle));
});
test("poll respects dirty dialog",()=>{
  for (const field of ["dirty","dialogOpen","saving"]) assert.ok(!canNavigate({...idle,[field]:true}));
});
