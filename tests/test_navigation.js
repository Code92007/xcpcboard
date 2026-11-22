'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const elements=new Map();
function element(id) {
  if(!elements.has(id))elements.set(id,{
    innerHTML:'',textContent:'',value:'',hidden:true,open:false,dataset:{},
    classList:{toggle(){}},setAttribute(){},removeAttribute(){},querySelectorAll(){return [];},
    querySelector(){return {focus(){elements.set('focused',id);}};}
  });
  return elements.get(id);
}
const storage={getItem(){return null;}};
const context=vm.createContext({document:{getElementById:element},localStorage:storage,sessionStorage:storage});
const app=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
vm.runInContext(app.slice(0,app.indexOf("$('stationNavigation').onclick=")),context);
vm.runInContext('globalThis.state=S;switchStation=sid=>{S.active=sid;renderStations();};',context);
context.state.stations=[
  {id:'xian',title:'ICPC 西安',contest_type:'regional',archived:false},
  {id:'liaoning',title:'辽宁省赛 · 热身赛',contest_type:'provincial',archived:false},
  {id:'nanjing',title:'ICPC 南京',contest_type:'regional',archived:true},
  {id:'liaoning-2025',title:'辽宁省赛 2025 <旧榜>',contest_type:'provincial',archived:true}
];
context.state.active='liaoning';
vm.runInContext('renderStations()',context);
assert.match(element('stationTabs').innerHTML,/西安/);
assert.doesNotMatch(element('stationTabs').innerHTML,/辽宁/);
assert.match(element('provincialStationTabs').innerHTML,/辽宁省赛/);
assert.match(element('pastStationTabs').innerHTML,/南京/);
assert.match(element('pastProvincialStationTabs').innerHTML,/&lt;旧榜&gt;/);
assert.equal(element('provincialStationCount').textContent,2);
element('pastProvincialStations').open=true;
context.state.active='nanjing';vm.runInContext('renderStations()',context);
assert.equal(element('pastProvincialStations').open,true,'refresh keeps expanded provincial history');
for(const [query,ids] of [
  ['', ['xian','liaoning','nanjing','liaoning-2025']],
  ['省赛',['liaoning','liaoning-2025']],
  ['区域赛',['xian','nanjing']],
  ['liaoning 2025',['liaoning-2025']],
  ['南京',['nanjing']],
  ['not-a-contest',[]]
]) {
  element('stationSearch').value=query;vm.runInContext('renderStationOptions()',context);
  assert.deepEqual(Array.from(vm.runInContext('stationOptionMatches.map(s=>s.id)',context)),ids);
  const rendered=[...element('stationOptions').innerHTML.matchAll(/data-station-option="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(rendered,ids,'keyboard order must match visual search order');
}
element('pastProvincialStations').open=false;
vm.runInContext("jumpToStation('liaoning-2025')",context);
assert.equal(elements.get('focused'),'pastProvincialStations','search jumps to correct collapsed category');
assert.match(element('pastProvincialStationCurrent').textContent,/正在查看/);
context.state.stations[1].contest_type='regional';
vm.runInContext('renderStations()',context);
assert.match(element('stationTabs').innerHTML,/辽宁省赛/,'category change invalidates navigation cache');
console.log('Separate lists, shared search, keyboard order, archived category focus, escaping and refresh state passed');
