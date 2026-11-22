'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const preferences = require('../static/preferences.js');

function storageWithQuota(limit=Infinity) {
  const values = new Map(), removed = [];
  return {
    values, removed,
    get length() { return values.size; },
    key:i => [...values.keys()][i] ?? null,
    getItem:key => values.get(key) ?? null,
    removeItem(key) { removed.push(key); values.delete(key); },
    setItem(key, value) {
      const next = new Map(values); next.set(key, value);
      if ([...next].reduce((sum,[k,v]) => sum+k.length+v.length, 0) > limit) {
        const error = new Error('Storage is full'); error.name='QuotaExceededError'; throw error;
      }
      values.set(key, value);
    },
  };
}

// A full legacy cache must not prevent following, grouping or annotating a team.
const full = storageWithQuota(600);
full.setItem('xcpc-v2:old', JSON.stringify({stars:['keep'],notes:{keep:'保留'}}));
full.setItem('unrelated', 'keep');
full.setItem('xcpc-snapshot:legacy', 'x'.repeat(450));
const personal = {stars:['A01'],groups:[{id:'friends',name:'群友',teams:['A01']}],notes:{A01:'备注'}};
assert.throws(() => full.setItem('xcpc-v2:formal',JSON.stringify(personal)), {name:'QuotaExceededError'});
preferences.save(full, {source:'formal'}, personal);
assert.deepEqual(preferences.load(full, {source:'formal'}).stars, personal.stars);
assert.deepEqual(preferences.load(full, {source:'formal'}).groups, personal.groups);
assert.deepEqual(preferences.load(full, {source:'formal'}).notes, personal.notes);
assert.deepEqual(full.removed, ['xcpc-snapshot:legacy']);
assert.equal(full.getItem('unrelated'), 'keep');
assert.deepEqual(JSON.parse(full.getItem('xcpc-v2:old')).stars, ['keep']);

// Warmup inheritance also recovers from quota, including intentional later unfollows.
const migration = storageWithQuota(600);
migration.setItem('xcpc-v2:warmup',JSON.stringify({stars:['old']}));
migration.setItem('xcpc-snapshot:legacy','x'.repeat(460));
const station = {source:'formal',preference_sources:[{source:'warmup',team_map:{old:'new'}}]};
assert.deepEqual(preferences.load(migration,station).stars,['new']);
preferences.save(migration, station, {...preferences.load(migration,station),stars:[]});
assert.deepEqual(preferences.load(migration,station).stars,[]);
assert.deepEqual(JSON.parse(migration.getItem('xcpc-v2:warmup')).stars,['old']);

// Optional snapshots stay within a shared budget and evict the least recently saved.
const bounded = storageWithQuota();
bounded.setItem('xcpc-v2:formal',JSON.stringify(personal));
for (const sid of ['a','b','c']) {
  assert.equal(preferences.cacheSnapshot(bounded,sid,{board:{padding:'x'.repeat(400000)},station:{id:sid}}),true);
}
assert.equal(bounded.getItem('xcpc-snapshot:a'),null);
assert.ok(bounded.getItem('xcpc-snapshot:b'));
assert.ok(bounded.getItem('xcpc-snapshot:c'));
assert.equal(preferences.cacheSnapshot(bounded,'huge',{padding:'x'.repeat(1100000)}),false);
assert.equal(bounded.getItem('xcpc-snapshot:huge'),null);
assert.equal(bounded.getItem('xcpc-v2:formal'),JSON.stringify(personal));
assert.ok([...bounded.values].filter(([k])=>k.startsWith('xcpc-snapshot:')).reduce((sum,[k,v])=>sum+k.length+v.length,0)<=1024*1024);

// A device's actual quota may be below the cache budget; personal data still wins.
const tiny = storageWithQuota(350);
tiny.setItem('xcpc-v2:formal',JSON.stringify(personal));
assert.equal(preferences.cacheSnapshot(tiny,'new',{padding:'x'.repeat(250)}),false);
assert.equal(tiny.getItem('xcpc-v2:formal'),JSON.stringify(personal));
const denied = {getItem(){throw Error('blocked');},setItem(){const error=new Error('blocked');error.name='SecurityError';throw error;},removeItem(){throw Error('must not delete');}};
assert.equal(preferences.cacheSnapshot(denied,'new',{}),false);
assert.throws(()=>preferences.save(denied,{source:'formal'},personal),{name:'SecurityError'});

// Run the real refresh path: cache failure must neither show a user-save warning
// nor mark a successful HTTP response offline. Cached boards still work offline.
const app=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
const source=app.slice(0,app.indexOf("$('stationNavigation').onclick="));
function appContext(storage,blockedGetter=false) {
  const elements=new Map();
  const context={document:{getElementById(id){if(!elements.has(id))elements.set(id,{textContent:'',classList:{add(){}}});return elements.get(id);}},XCPCPreferences:preferences,sessionStorage:storage};
  if(blockedGetter)Object.defineProperty(context,'localStorage',{get(){throw Error('Access denied');}});
  else context.localStorage=storage;
  vm.createContext(context);vm.runInContext(source,context);
  vm.runInContext(`
    globalThis.state=S;globalThis.messages=[];
    toast=message=>messages.push(message);
    render=()=>{};drainQueue=()=>{};firstCfVisit=()=>{};
    S.active='formal';
  `,context);
  return context;
}
const data={station:{id:'formal',source:'formal',default_group:'all'},board:{events:[],teams:[]}};
(async()=>{
  const context=appContext(denied);context.payload=data;
  await vm.runInContext('api=async()=>payload;refresh()',context);
  assert.equal(context.state.online,true);
  assert.equal(context.state.data,data);
  assert.equal(context.messages.length,0);
  vm.runInContext('S.local.stars=["A01"];persist()',context);
  assert.equal(context.messages.length,1,'a failed explicit personal save must be reported');

  const blocked=appContext(denied,true);blocked.payload=data;
  await vm.runInContext('api=async()=>payload;refresh()',blocked);
  assert.equal(blocked.state.online,true,'denied storage getters must not break page startup');
  assert.equal(blocked.messages.length,0);

  const cachedStorage=storageWithQuota();preferences.cacheSnapshot(cachedStorage,'formal',data);
  const offline=appContext(cachedStorage);
  await vm.runInContext('api=async()=>{throw Error("offline");};refresh()',offline);
  assert.equal(offline.state.online,false);
  assert.equal(offline.state.data.station.id,'formal');
  assert.equal(offline.state.data.board.teams.length,0);
  console.log('Storage quota recovery, bounded caches, denied storage and offline refresh checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
