'use strict';
const assert = require('node:assert/strict');
const {load, save, matchStars, importFollows, cfLevel, displayNote} = require('../static/preferences.js');
const roster=['杜瑜皓','蒋凌宇','许淇文'];
const original='蒋凌宇/杜瑜皓/许淇文';
assert.equal(displayNote(original,roster), '');
assert.equal(displayNote(original,roster,true), original);
assert.equal(displayNote('杜瑜皓/EvenImage+蒋凌宇/jiangly',roster), 'EvenImage+jiangly');
assert.equal(displayNote('Zheng_iii/chennie',['陈聂','郑岩泽']), 'Zheng_iii/chennie');
assert.equal(displayNote('<小羊肖恩>', ['杨潇']), '<小羊肖恩>');
assert.equal(displayNote('/原样备注/', ['杨潇']), '/原样备注/');
assert.equal(displayNote('甲乙丙+甲乙',['甲乙','甲乙丙']), '');
for (const [rating, expected] of [[null,'unrated'],[undefined,'unrated'],[0,'newbie'],[1199,'newbie'],[1200,'pupil'],[1399,'pupil'],[1400,'specialist'],[1600,'expert'],[1900,'candidate-master'],[2100,'master'],[2399,'master'],[2400,'grandmaster'],[2999,'grandmaster'],[3000,'legendary']]) assert.equal(cfLevel(rating), expected);
const values = new Map();
const storage = {getItem:k => values.get(k) ?? null, setItem:(k,v) => values.set(k,v)};
const old = {stars:['a','b','unmatched'], notes:{a:'原备注', b:'旧备注', unmatched:'不要迁移'}, groups:[{id:'old-g',name:'群友',teams:['a','b','unmatched']}], view:'local:old-g',queueOnly:true};
const saved = JSON.stringify(old);
storage.setItem('xcpc-v2:warmup', saved);
storage.setItem('xcpc-v2:formal', JSON.stringify({stars:['c'],notes:{b:'新备注'},groups:[{id:'new-g',name:'群友',teams:['c']}]}));
const station = {source:'formal', preference_sources:[{source:'warmup',team_map:{a:'new-a',b:'b'},public_group_map:{'public-old':'public-new'}}]};
let result = load(storage, station);
assert.deepEqual(result.stars, ['c','new-a','b']);
assert.deepEqual(result.notes, {'new-a':'原备注',b:'新备注'});
assert.deepEqual(result.groups, [{id:'new-g',name:'群友',teams:['c','new-a','b']}]);
assert.equal(result.view, 'local:new-g');
assert.equal(result.queueOnly, true);
assert.equal(storage.getItem('xcpc-v2:warmup'), saved);
// Intentional later removals must survive every poll/reload.
result.stars = []; result.notes = {}; result.groups = []; result.view = 'all'; result.queueOnly = false;
storage.setItem('xcpc-v2:formal', JSON.stringify(result));
assert.deepEqual(load(storage, station), result);
// A public default created again under a new ID still selects the restored group.
storage.setItem('xcpc-v2:warmup', JSON.stringify({...old,view:'pub:public-old'}));
values.delete('xcpc-v2:formal');
assert.equal(load(storage, station).view, 'pub:public-new');
// Other sources and corrupt storage must not leak/crash.
assert.deepEqual(load(storage, {source:'another'}).stars, []);
storage.setItem('xcpc-v2:formal', '{broken');
storage.setItem('xcpc-v2:warmup', JSON.stringify({stars:null,notes:null,groups:[null],view:'stars'}));
assert.deepEqual(load(storage, station).stars, []);
assert.deepEqual(load({getItem:()=>{throw Error('disabled');}}, station).groups, []);
// Waiting for an official roster must show the saved warmup without importing IDs.
const pendingValues = new Map([
  ['xcpc-v2:warmup', JSON.stringify(old)],
  ['xcpc-v2:formal', JSON.stringify({stars:['c'], notes:{b:'新备注'}})]
]);
const pendingStorage = {getItem:k=>pendingValues.get(k)??null,setItem:(k,v)=>pendingValues.set(k,v)};
const pendingBefore = [...pendingValues];
const preview = load(pendingStorage, {source:'formal',preference_preview:{source:'warmup'}});
assert.equal(preview.preview, true);
assert.deepEqual(preview.stars, old.stars);
assert.deepEqual(preview.groups, old.groups);
assert.deepEqual(preview.notes, old.notes);
assert.deepEqual([...pendingValues], pendingBefore);
// Editing the visible roster must persist before results exist, then migrate.
preview.stars = ['b'];
preview.notes.a = '等待数据时编辑的备注';
preview.groups.push({id:'new-pending-group',name:'新分组',teams:['a']});
const formalBefore = pendingStorage.getItem('xcpc-v2:formal');
// Even if the API has just published the formal roster, this edit uses its original source.
save(pendingStorage, station, preview);
const edited = JSON.parse(pendingStorage.getItem('xcpc-v2:warmup'));
assert.equal(edited.preview, undefined);
assert.equal(edited.previewSource, undefined);
assert.deepEqual(edited.stars, ['b']);
assert.equal(edited.notes.a, '等待数据时编辑的备注');
assert.equal(pendingStorage.getItem('xcpc-v2:formal'), formalBefore);
assert.deepEqual(load(pendingStorage, {source:'formal',preference_preview:{source:'warmup'}}).groups, preview.groups);
const published = load(pendingStorage, station);
assert.deepEqual(published.stars, ['c','b']);
assert.equal(published.notes['new-a'], '等待数据时编辑的备注');
assert.deepEqual(published.groups.find(g=>g.id==='new-pending-group').teams, ['new-a']);
assert.equal(published.preview, undefined);
assert.equal(pendingStorage.getItem('xcpc-v2:warmup'), JSON.stringify(edited));
published.stars = [];
save(pendingStorage, station, published);
assert.deepEqual(load(pendingStorage, station).stars, []);
const previousTeams = [
  {id:'a',name:'同名队',organization:'甲校'},
  {id:'b',name:'已关注',organization:'乙校'},
  {id:'c',name:'重名',organization:'丙校'},
  {id:'d',name:'重名',organization:'丁校'},
  {id:'e',name:'未参赛',organization:'戊校'}
];
const currentTeams = [
  {id:'new-a',name:'同名队',organization:'甲校'},
  {id:'new-b',name:'已关注',organization:'乙校'},
  {id:'new-c',name:'重名',organization:'丙校'},
  {id:'new-d',name:'重名',organization:'丁校'},
  {id:'other',name:'同名队 ',organization:'不同学校'}
];
let imported = matchStars(['a','b','c','e','missing','a'],previousTeams,currentTeams,['new-b']);
assert.deepEqual(imported.matches, []);
assert.equal(imported.ambiguous, 2);
assert.equal(imported.unmatched, 2);
assert.equal(imported.alreadyFollowed, 1);
currentTeams.pop();
imported = matchStars(['a','b','c','e','missing','a'],previousTeams,currentTeams,['new-b']);
assert.deepEqual(imported.matches.map(match => match.target.id), ['new-a']);
assert.equal(imported.ambiguous, 1);
// A complete unique roster follows a renamed team, while a reused name cannot
// carry a different team's follows or notes.
const renamedSource = [
  {id:'old',name:'旧队名',members:['甲','乙','丙']},
  {id:'reused',name:'相同队名',members:['丁','戊','己']}
];
const renamedTarget = [
  {id:'new',name:'新队名',members:['丙','甲','乙']},
  {id:'different',name:'相同队名',members:['庚','辛','壬']}
];
const renamed = matchStars(['old','reused'],renamedSource,renamedTarget);
assert.deepEqual(renamed.matches.map(m=>m.target.id),['new']);
assert.equal(renamed.unmatched,1);
assert.equal(matchStars(['old'],renamedSource,[...renamedTarget,{id:'duplicate',name:'另一个队',members:['乙','丙','甲']}]).ambiguous,1);
assert.equal(matchStars(['old'],renamedSource,renamedTarget,['new']).alreadyFollowed,1);
const oldPreferences = {stars:['old'],notes:{old:'个人备注'},groups:[{id:'same-id',name:'朋友',teams:['old','not-selected']}],view:'local:same-id'};
const currentPreferences = {stars:['keep'],notes:{keep:'当前备注'},groups:[{id:'same-id',name:'另一组',teams:['keep']}],view:'all'};
const untouched = JSON.stringify([currentPreferences,oldPreferences]);
const combined = importFollows(currentPreferences,oldPreferences,renamed.matches);
assert.deepEqual(combined.stars,['keep','new']);
assert.deepEqual(combined.notes,{keep:'当前备注',new:'个人备注'});
assert.deepEqual(combined.groups,[{id:'same-id',name:'另一组',teams:['keep']},{id:'import-same-id',name:'朋友',teams:['new']}]);
assert.equal(combined.view,'all');
assert.equal(JSON.stringify([currentPreferences,oldPreferences]),untouched);
combined.notes.new='本场已修改';
assert.equal(importFollows(combined,oldPreferences,renamed.matches).notes.new,'本场已修改');
assert.equal(importFollows(combined,oldPreferences,renamed.matches).groups.length,2);
console.log('Browser preference migration checks passed');
