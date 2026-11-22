'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const preferences = require('../static/preferences.js');

// Run the real editor handlers with no scores, using only the cached roster.
const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id, {
    value:'', checked:false, innerHTML:'', dataset:{},
    querySelector:selector => element(id+selector), querySelectorAll:() => [],
    classList:{add(){},remove(){},toggle(){}}, setAttribute(){},
  });
  return elements.get(id);
};
const values = new Map();
const storage = {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
const context = vm.createContext({
  document:{getElementById:element}, localStorage:storage, sessionStorage:storage,
  crypto:webcrypto, XCPCPreferences:preferences, setTimeout:()=>0,clearTimeout(){},
});
const app = fs.readFileSync(require.resolve('../static/app.js'),'utf8');
vm.runInContext(app.slice(0, app.indexOf("$('stationNavigation').onclick=")), context);
vm.runInContext(`
  globalThis.state=S; globalThis.requests=[]; globalThis.lastError='';
  openModal=(title,subtitle,body)=>{globalThis.dialog={title,subtitle,body};};
  closeModal=()=>{};renderViews=()=>{};renderTable=()=>{};renderQueue=()=>{};
  toast=message=>{globalThis.lastToast=message;};
  errorMessage=error=>{globalThis.lastError=error.message;};
  adminSave=async(data,sid)=>{requests.push({data,sid});const {source,...fields}=data;Object.assign(S.data.station,fields);};
`, context);
const run = script => vm.runInContext(script,context);
const station = {
  id:'leshan',source:'formal',notes:{A:'保留备注'},default_group:'all',
  public_groups:[{id:'friends',name:'群友',teams:['A']}],cf_bindings:{A:[{member:'甲',handle:'first'}]},
  preference_preview:{source:'warmup',teams:[
    {id:'A',name:'甲队',organization:'甲校',members:['甲','乙']},
    {id:'B',name:'乙队',organization:'乙校',members:['丙','丁']},
  ]},
};
storage.setItem('xcpc-v2:warmup',JSON.stringify({stars:['A'],notes:{A:'个人备注'},groups:[]}));
Object.assign(context.state,{active:'leshan',source:'formal',data:{station,board:null},
  local:preferences.load(storage,station),view:'all',rankGroup:'all',token:'test-token'});

(async()=>{
  run('groups()');
  assert.match(context.dialog.body,/新建分组/);
  assert.equal(context.lastToast,undefined);
  run("editGroup('local')");
  assert.match(element('groupPicker').innerHTML,/甲队/);
  assert.match(element('groupPicker').innerHTML,/乙队/);
  assert.doesNotMatch(element('groupPicker').innerHTML,/undefined AC/);
  element('groupName').value='个人测试组';
  element('groupPicker').onchange({target:{dataset:{pick:'B'},checked:true}});
  await element('groupForm').onsubmit({preventDefault(){}});
  let saved=JSON.parse(storage.getItem('xcpc-v2:warmup'));
  assert.deepEqual(saved.groups[0].teams,['A','B']);
  assert.equal(saved.groups[0].name,'个人测试组');
  assert.deepEqual(saved.stars,['A']);
  assert.equal(saved.notes.A,'个人备注');
  assert.equal(storage.getItem('xcpc-v2:formal'),null);
  context.state.local=preferences.load(storage,station);
  run("editGroup('stars')");
  element('clearPicked').onclick();
  element('groupPicker').onchange({target:{dataset:{pick:'B'},checked:true}});
  await element('groupForm').onsubmit({preventDefault(){}});
  saved=JSON.parse(storage.getItem('xcpc-v2:warmup'));
  assert.deepEqual(saved.stars,['B']);
  assert.equal(saved.groups[0].name,'个人测试组');

  run("editGroup('public')");
  element('groupName').value='公共测试组';
  await element('groupForm').onsubmit({preventDefault(){}});
  const request=JSON.parse(JSON.stringify(context.requests[0]));
  assert.equal(request.sid,'leshan');
  assert.equal(request.data.source,'warmup');
  assert.deepEqual(request.data.public_groups[0],{id:'friends',name:'群友',teams:['A']});
  assert.deepEqual(request.data.public_groups[1].teams,['B']);
  assert.equal(station.cf_bindings.A[0].handle,'first');

  run("editCf('A')");
  assert.match(element('cfBindingRows').innerHTML,/first/);
  assert.match(element('cfBindingRows').innerHTML,/甲/);
  run("editNote('A')");
  element('noteScope').value='local';element('noteValue').value='新增个人备注';
  await element('noteForm').onsubmit({preventDefault(){}});
  assert.equal(JSON.parse(storage.getItem('xcpc-v2:warmup')).notes.A,'新增个人备注');

  // Start at a team and change several memberships in one save.
  context.state.local.groups=[
    {id:'local-one',name:'个人一组',teams:['A','B']},
    {id:'local-two',name:'个人二组',teams:['B']},
    {id:'local-three',name:'个人三组',teams:[]},
  ];
  station.public_groups=[
    {id:'public-one',name:'公共一组',teams:['A','B']},
    {id:'public-two',name:'公共二组',teams:['B']},
    {id:'public-three',name:'公共三组',teams:[]},
  ];
  const beforeStars=[...context.state.local.stars],beforeNotes={...context.state.local.notes};
  const changeMembership=(scope,id,checked)=>element('teamGroupsForm').onchange({target:{dataset:{scope,teamMembership:id},checked}});
  run("editTeamGroups('A')");
  assert.match(context.dialog.body,/公共二组/);
  assert.match(context.dialog.body,/个人三组/);
  assert.match(run("teamGroupsButton(roster()[0])"),/分组 2/);
  changeMembership('local','local-one',false);
  changeMembership('local','local-two',true);
  changeMembership('local','local-three',true);
  changeMembership('public','public-one',false);
  changeMembership('public','public-two',true);
  changeMembership('public','public-three',true);
  // A group changed elsewhere while the dialog was open is not part of this edit.
  context.state.local.groups.push({id:'local-new',name:'刚创建的分组',teams:['A','B']});
  await element('teamGroupsForm').onsubmit({preventDefault(){},submitter:{}});
  const membershipRequest=JSON.parse(JSON.stringify(context.requests.at(-1)));
  assert.deepEqual(membershipRequest.data,{source:'warmup',team_groups:{team:'A',
    add:['public-two','public-three'],remove:['public-one']}});
  saved=JSON.parse(storage.getItem('xcpc-v2:warmup'));
  assert.deepEqual(saved.groups.map(g=>g.teams),[['B'],['B','A'],['A'],['A','B']]);
  assert.deepEqual(saved.stars,beforeStars);
  assert.deepEqual(saved.notes,beforeNotes);
  assert.equal(station.cf_bindings.A[0].handle,'first');
  assert.equal(storage.getItem('xcpc-v2:formal'),null);

  // A failed public save must leave the local selections uncommitted.
  run("editTeamGroups('A')");
  changeMembership('local','local-one',true);
  changeMembership('public','public-two',true);
  const beforeFailure=storage.getItem('xcpc-v2:warmup');
  run("adminSave=async()=>{throw Error('保存失败');}");
  await element('teamGroupsForm').onsubmit({preventDefault(){},submitter:{}});
  assert.match(context.lastError,/保存失败/);
  assert.equal(storage.getItem('xcpc-v2:warmup'),beforeFailure);

  // Visitors can edit their own memberships while public memberships stay read-only.
  context.state.token='';
  run("editTeamGroups('A')");
  assert.match(context.dialog.body,/data-scope="public"[^>]*disabled/);
  assert.match(context.dialog.body,/管理员登录/);
  changeMembership('public','public-two',true); // An artificial event must not enable a public write.
  changeMembership('local','local-one',true);
  await element('teamGroupsForm').onsubmit({preventDefault(){},submitter:{}});
  assert.deepEqual(JSON.parse(storage.getItem('xcpc-v2:warmup')).groups[0].teams,['B','A']);

  run("editGroup('local')");
  const before=storage.getItem('xcpc-v2:warmup');
  station.preference_preview=null; // Formal data arrived while the editor was open.
  element('groupName').value='过期的编辑';
  await element('groupForm').onsubmit({preventDefault(){}});
  assert.match(context.lastError,/榜单已切换/);
  assert.equal(storage.getItem('xcpc-v2:warmup'),before);
  assert.equal(storage.getItem('xcpc-v2:formal'),null);
  console.log('Roster editors and team membership: multiple groups, persistence, permissions, failures and stale-source checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
