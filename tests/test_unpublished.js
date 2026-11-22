'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const elements=new Map();
function element(id) {
  if(!elements.has(id))elements.set(id,{innerHTML:'',textContent:'',classList:{toggle(){}},
    closest(){return this;}});
  return elements.get(id);
}
const storage={getItem(){return null;}};
const context=vm.createContext({document:{getElementById:element},localStorage:storage,sessionStorage:storage,
  clearTimeout(){},Date});
const app=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
vm.runInContext(app.slice(0,app.indexOf("$('stationNavigation').onclick=")),context);
vm.runInContext('globalThis.state=S;renderVideo=()=>{};updateClock=()=>{};',context);
const station={id:'jingzhou',title:'CCPC 荆州',board_url:'https://rank.iccpc.cn/r/a2a73311-951a-498c-b5f1-2e6bcc81de36',
  start_time:1794704400,end_time:1794722400};
context.state.data={station,board:null,health:{awaiting_publication:true,error:'',listing:{is_warmup:false}}};
vm.runInContext('renderBanner();renderTable();',context);
assert.match(element('contestBanner').innerHTML,/正式赛数据待公布/);
assert.match(element('contestBanner').innerHTML,/11\/15.*09:00.*14:00/);
assert.match(element('tableWrap').innerHTML,/官方尚未发布榜单数据/);
assert.match(element('tableWrap').innerHTML,/发布后将自动同步/);
assert.doesNotMatch(element('tableWrap').innerHTML,/404|Not Found|配置榜单链接/);

context.state.data.health={awaiting_publication:false,error:'HTTP Error 404: Not Found'};
vm.runInContext('renderBanner();renderTable();',context);
assert.doesNotMatch(element('contestBanner').innerHTML,/正式赛数据待公布/);
assert.match(element('tableWrap').innerHTML,/404: Not Found/,'an unverified 404 must remain visible');

context.state.data.board={title:'荆州正式赛',state:'pending',start:station.start_time,end:station.end_time,
  freeze_at:station.start_time+14400,problems:[],frozen:false};
context.state.data.health={error:''};
vm.runInContext('renderBanner()',context);
assert.match(element('contestBanner').innerHTML,/荆州正式赛/);
assert.doesNotMatch(element('contestBanner').innerHTML,/数据待公布/);
console.log('Unpublished schedule, honest error handling and transition to published board passed');
