'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const panel = {hidden:true,open:false,dataset:{},innerHTML:'',replaceChildren(){this.innerHTML='';}};
const storage = {getItem(){return null;}};
const context = vm.createContext({document:{getElementById:()=>panel},localStorage:storage,sessionStorage:storage});
vm.runInContext(fs.readFileSync(require.resolve('../static/medal-predictions.js'),'utf8'),context);
const app = fs.readFileSync(require.resolve('../static/app.js'),'utf8');
vm.runInContext(app.slice(0,app.indexOf("$('stationNavigation').onclick=")),context);
vm.runInContext('globalThis.state=S;',context);
const entries = Object.entries(context.XCPCMedalPredictions);
assert.equal(entries.length,4);
assert.deepEqual(entries.map(([,p])=>p.station).sort(),['jingzhou','leshan','nanjing','shenyang']);
const actualResults=new Map(entries.map(([source,p])=>[source,p.results]));
for(const [,p] of entries)delete p.results;
for(const [source,p] of entries) {
  const latest=p.updates?.[p.updates.length-1]||p;
  context.state.data={station:{id:p.station},board:{source,start:p.start,end:p.start+18000},server_time:latest.as_of};
  vm.runInContext('renderMedalPrediction()',context);
  assert.equal(panel.hidden,false);
  assert.match(panel.innerHTML,/GPT 预测 · 非官方/);
  assert.match(panel.innerHTML,/固定时点的预测/);
  assert.ok(panel.innerHTML.includes(p.basis),'the original rationale must remain visible');
  for(const update of p.updates||[]) {
    assert.ok(panel.innerHTML.indexOf(update.basis)>panel.innerHTML.indexOf(p.basis));
    assert.ok(panel.innerHTML.includes(update.comparison));
  }
  assert.ok(panel.innerHTML.includes(`约 ${latest.lines[0].penalty} 分`));
  assert.equal(panel.open,false);
  panel.open=true;
  context.state.data.server_time+=15;
  vm.runInContext('renderMedalPrediction()',context);
  assert.equal(panel.open,true,'polling must preserve expanded details');
  context.state.data.board.start+=31536000;
  vm.runInContext('renderMedalPrediction()',context);
  assert.equal(panel.hidden,true,'a reused URL in a different year must not show this forecast');
}
context.state.data={station:{id:'warmup'},board:{source:'another-board',start:entries[0][1].start},server_time:0};
vm.runInContext('renderMedalPrediction()',context);
assert.equal(panel.hidden,true);
assert.equal(panel.innerHTML,'');
const [source,p]=entries[0];
const initialBasis=p.basis,firstUpdate=p.updates[0],priorUpdates=p.updates.slice();
const addedTime=priorUpdates[priorUpdates.length-1].as_of+60;
p.updates.push({...firstUpdate,id:'test-additional',title:'追加校准',basis:'新增依据 <script>bad()</script>',as_of:addedTime});
context.state.data={station:{id:p.station},board:{source,start:p.start,end:p.start+18000},server_time:addedTime};
vm.runInContext('renderMedalPrediction()',context);
assert.equal(p.basis,initialBasis);
assert.ok(panel.innerHTML.indexOf(firstUpdate.basis)>panel.innerHTML.indexOf(initialBasis));
assert.ok(panel.innerHTML.indexOf('新增依据 &lt;script&gt;')>panel.innerHTML.indexOf(firstUpdate.basis));
assert.doesNotMatch(panel.innerHTML,/<script>bad/);
for(let index=1;index<priorUpdates.length;index++) {
  assert.ok(panel.innerHTML.indexOf(priorUpdates[index].basis)>panel.innerHTML.indexOf(priorUpdates[index-1].basis));
}
assert.ok(panel.innerHTML.includes(`更新 ${priorUpdates.length+1}`));
p.updates.pop();
context.state.data={station:{id:p.station},board:{source,start:p.start,end:p.start+18000},server_time:p.start+18001};
vm.runInContext('renderMedalPrediction()',context);
assert.match(panel.innerHTML,/赛中预测存档/);
assert.match(panel.innerHTML,/官方终榜/);
for(const [source,p] of entries) {
  p.results=actualResults.get(source);
  if(!p.results?.length)continue;
  const actual=p.results[p.results.length-1];
  context.state.data={station:{id:p.station},board:{source,start:p.start,end:p.start+18000},server_time:actual.as_of};
  vm.runInContext('renderMedalPrediction()',context);
  const summary=panel.innerHTML.split('</summary>')[0];
  assert.match(summary,/实际奖牌线/);
  assert.doesNotMatch(summary,/GPT 预测|约 /);
  assert.ok(summary.includes(`${actual.lines[0].penalty} 分`));
  assert.match(summary,actual.status==='final'?/已解榜/:/滚榜中/);
  assert.ok(panel.innerHTML.includes(actual.basis));
  assert.match(panel.innerHTML,/末次 GPT 预测/);
  assert.match(panel.innerHTML,/GPT 预测 · 非官方。以下保留赛中预测及历次依据/);
  assert.ok(panel.innerHTML.indexOf(actual.basis,panel.innerHTML.indexOf('实际更新'))>panel.innerHTML.indexOf((p.updates?.[p.updates.length-1]||p).basis),'actual rationale follows earlier calibration');
  for(const update of p.updates)assert.ok(panel.innerHTML.includes(update.basis));
  panel.open=true;
  vm.runInContext('renderMedalPrediction()',context);
  assert.equal(panel.open,true,'result polling preserves expanded history');
  const second={...actual,id:'result-test',title:'后续核对',basis:'后续 <script>bad()</script>',as_of:actual.as_of+60};
  p.results.push(second);
  vm.runInContext('renderMedalPrediction()',context);
  assert.match(panel.innerHTML,/实际更新 2/);
  assert.match(panel.innerHTML,/后续 &lt;script&gt;/);
  assert.doesNotMatch(panel.innerHTML,/<script>bad/);
  assert.ok(panel.innerHTML.includes(actual.basis),'previous actual record is retained');
  p.results.pop();
}
console.log('Forecast history, result precedence, final/rolling labels, exact scores, appended results, escaping and polling passed');
