'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const app=fs.readFileSync(require.resolve('../static/app.js'),'utf8');
const requests=[],responses=[];
const storage={getItem(){return null;}};
const context=vm.createContext({document:{getElementById(){return {};}},localStorage:storage,sessionStorage:storage,
  AbortSignal,fetch:async(path,options)=>{requests.push({path,...options});return responses.shift();}});
vm.runInContext(app.slice(0,app.indexOf("$('stationNavigation').onclick=")),context);
function response(status,value,headers={}) {
  return {status,ok:status===200,headers:{get:name=>headers[name]??null},
    json:async()=>{assert.notEqual(status,304,'304 has no JSON body');return value;}};
}
const call=script=>vm.runInContext(script,context);
(async()=>{
  const board={station:{id:'one'},board:{teams:[]},health:{last_success:100},server_time:100};
  responses.push(response(200,board,{ETag:'W/"one"'}));
  assert.equal(await call("api('/api/contests/one')"),board);
  responses.push(response(304,null,{'X-XCPC-Last-Success':'120','X-XCPC-Server-Time':'123'}));
  assert.equal(await call("api('/api/contests/one')"),board);
  assert.equal(requests[1].headers['If-None-Match'],'W/"one"');
  assert.equal(board.health.last_success,120);
  assert.equal(board.health.age,3);
  assert.equal(board.server_time,123);

  const catalog={contests:[]};responses.push(response(200,catalog,{ETag:'W/"catalog"'}));
  await call("api('/api/contests')");
  responses.push(response(304));assert.equal(await call("api('/api/contests')"),catalog);
  assert.equal(requests.at(-1).headers['If-None-Match'],'W/"catalog"');

  // Switching to another source must not reuse a validator for the old source.
  responses.push(response(200,{station:{id:'two'}},{ETag:'W/"two"'}));
  await call("api('/api/contests/two')");
  assert.equal(requests.at(-1).headers['If-None-Match'],undefined);
  responses.push(response(200,board,{ETag:'W/"one"'}));await call("api('/api/contests/one')");
  assert.equal(requests.at(-1).headers['If-None-Match'],undefined);
  assert.equal(call('apiCache.size'),2,'only one board and the catalog stay in memory');

  responses.push(response(200,{}));await call("api('/api/admin/contests/one',{title:'edited'},true)");
  assert.equal(requests.at(-1).method,'PUT');
  assert.equal(requests.at(-1).headers['If-None-Match'],undefined);
  responses.push(response(200,{submissions:[]}));await call("api('/api/contests/one/submissions?team=A')");
  assert.equal(requests.at(-1).headers['If-None-Match'],undefined);
  console.log('Conditional API reuse, fresh clock metadata, source switching and bounded memory checks passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
