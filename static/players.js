'use strict';
const PlayerList = (()=>{
  const medals=(player,merge=false)=>[0,1,2].map(i=>{
    const official=player.summary?.official?.[i]??null,star=player.summary?.star?.[i]??null;
    return merge?(official===null&&star===null?null:(official??0)+(star??0)):official;
  });
  function compare(a,b,sort='medals',merge=false,direction=-1){
    const values=p=>sort==='medals'?medals(p,merge):[sort==='regional_best'?(p.regional_best?.rank??null):(p[sort]??null)];
    if(sort==='name')return a.name.localeCompare(b.name,'zh-CN')*(direction===-1?1:-1)||a.id.localeCompare(b.id);
    const av=values(a),bv=values(b);
    if(av.every(n=>n===null)!==bv.every(n=>n===null))return av.every(n=>n===null)?1:-1;
    for(let i=0;i<av.length;i++){const d=(av[i]??0)-(bv[i]??0);if(d)return d*direction*(sort==='regional_best'?-1:1);}
    return a.name.localeCompare(b.name,'zh-CN')||a.id.localeCompare(b.id);
  }
  function filter(players,{q='',school='',sort='medals',merge=false,direction=-1}={}){
    const words=q.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    return players.filter(p=>(!school||p.school===school)&&words.every(w=>[p.name,p.school,...(p.aliases||[]),...(p.handles||[]),...(p.accounts||[]).map(a=>a.handle||'')].join(' ').toLocaleLowerCase().includes(w))).sort((a,b)=>compare(a,b,sort,merge,direction));
  }
  return {medals,compare,filter};
})();
if(typeof module!=='undefined')module.exports=PlayerList;
if(typeof document!=='undefined')(()=>{
const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const get=(key,fallback)=>{try{return JSON.parse(localStorage.getItem(key))??fallback;}catch{return fallback;}};
let token='';try{token=JSON.parse(sessionStorage.getItem('xcpc-admin'))||'';}catch{}
const state={players:[],admin:false,q:'',school:'',sort:get('xcpc-players-sort','medals'),merge:get('xcpc-players-merge',false),showTeam:get('xcpc-players-show-team',true),showStar:get('xcpc-players-show-star',false),direction:-1};
let toastTimer,request=0;
const selectedPlayers=new Map();
const modal=$('playerModal');
function toast(message){$('toast').textContent=message;$('toast').classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),3500);}
function store(key,value){try{localStorage.setItem(key,JSON.stringify(value));}catch{}}
async function api(path,data,admin=false){
 const headers={};if(data)headers['Content-Type']='application/json';if(admin)headers.Authorization='Bearer '+token;
 const response=await fetch(path,{method:data?'PUT':'GET',headers,body:data?JSON.stringify(data):undefined,signal:AbortSignal.timeout(18000)}),result=await response.json();
 if(!response.ok){if(response.status===401){token='';state.admin=false;try{sessionStorage.removeItem('xcpc-admin');}catch{}}throw Error(result.error||'请求失败');}return result;
}
function open(title,body){$('playerModalTitle').textContent=title;$('playerModalBody').innerHTML=body;if(!modal.open)modal.showModal();}
function close(){modal.close();}
$('closePlayerModal').onclick=close;modal.onclick=e=>{if(e.target===modal)close();const button=e.target.closest('[data-close-player]');if(button)close();};
function failure(error){const el=$('playerFormError');if(el)el.textContent=error.message;else toast(error.message);}
function level(rating){return XCPCPreferences.cfLevel(rating);}
function handleLabel(handle,rating){return level(rating)==='legendary'?`<span class="cf-first">${esc(handle.slice(0,1))}</span>${esc(handle.slice(1))}`:esc(handle);}
function regionalHtml(best){if(!Number.isInteger(best?.rank)||best.rank<=0)return '—';const label=['冠军','亚军','季军'][best.rank-1]||`第 ${best.rank} 名`,contest=(best.contest||'').replace(/第\s*\d+\s*届\s*/g,'').replace(/国际大学生程序设计竞赛|中国大学生程序设计竞赛|亚洲区域赛/g,'').trim(),source=[best.date?.slice(0,4),contest].filter(Boolean).join(' ');return `<strong>${label}</strong><small title="${esc(best.contest)}">${esc(source)}</small>`;}
function medalHtml(counts,source){return `<div class="player-medals">${['gold','silver','bronze'].map((m,i)=>`<span class="${counts[i]===null?'unknown':m}">${['金','银','铜'][i]} ${counts[i]??'—'}</span>`).join('')}</div>${counts.some(n=>n===null)?'<small>待补齐</small>':source==='board'?'<small>本站已核对</small>':''}`;}
function render(){
 const rows=PlayerList.filter(state.players.filter(p=>p.handles?.length),state);
 $('playerSelectHeading').hidden=!state.admin;
 $('selectAllPlayers').checked=!!rows.length&&rows.every(p=>selectedPlayers.has(p.id));
 $('selectAllPlayers').indeterminate=rows.some(p=>selectedPlayers.has(p.id))&&!$('selectAllPlayers').checked;
 $('deleteSelectedPlayers').disabled=!selectedPlayers.size;
 $('playerSelectionCount').textContent=selectedPlayers.size?`已选择 ${selectedPlayers.size} 位选手`:'从赛站选择已绑定账号的选手，或搜索名单补充账号';
 $('playerTotal').textContent=state.players.filter(p=>p.handles?.length&&!p.archived).length.toLocaleString();$('playerCount').textContent=`显示 ${rows.length.toLocaleString()} 位选手`;
 $('adminTools').hidden=!state.admin;$('editHeading').hidden=!state.admin;$('teamHeading').hidden=!state.showTeam;$('starHeading').hidden=state.merge||!state.showStar;$('showStarStats').disabled=state.merge;
 $('regionalHeading').textContent='区域赛最佳'+(state.sort==='regional_best'?(state.direction===-1?' ↑':' ↓'):'');
 $('medalHeading').textContent=(state.merge?'战绩（含打星）':'正式参赛战绩')+(state.sort==='medals'?(state.direction===-1?' ↓':' ↑'):'');
 $('playerViewNote').textContent=(state.merge?'正式与打星合并展示，并计入奖牌排序。':(state.showStar?'打星战绩单独展示，不计入正式奖牌排序。':'打星战绩已隐藏，可勾选「显示打星战绩」查看。'))+' 奖牌按金、银、铜依次比较；未补齐项仅按已知部分排序。';
 $('managePlayers').textContent=state.admin?'补充 CF 账号 ↗':'补充 CF 账号 ↗';
 $('playerRows').innerHTML=rows.map((p,i)=>{
  const user=p.accounts?.[0]||{},handle=user.handle||p.handles?.[0],summary=p.summary||{},cpc=summary.cpc_id;
  const current=Number.isFinite(user.rating)?user.rating:'—',maximum=Number.isFinite(user.max_rating)?user.max_rating:'—';
  const status=user.syncing?'同步中':user.error||(user.updated_at?(user.stale?'缓存待更新':''):'待同步');
  return `<tr>${state.admin?`<td class="player-select-col"><input type="checkbox" data-select-player="${esc(p.id)}" aria-label="选择 ${esc(p.name)}" ${selectedPlayers.has(p.id)?'checked':''}></td>`:''}<td class="player-index">${i+1}</td><td class="player-name-cell"><a class="player-name" href="${cpc?'https://cpcfinder.com/student/'+encodeURIComponent(cpc):'https://cpcfinder.com/student?'+new URLSearchParams({name:p.name,school:p.school})}" target="_blank" rel="noopener noreferrer">${esc(p.name)} ↗</a>${!cpc?'<small>待关联 CPC Finder</small>':''}${p.archived?'<small class="player-archive-label">已归档</small>':!p.published?'<small class="player-archive-label">未公开</small>':''}</td><td class="player-school">${esc(p.school)||'—'}</td>${state.showTeam?`<td class="player-team">${esc(p.representative_team?.name)||'—'}</td>`:''}<td class="player-regional">${regionalHtml(p.regional_best)}</td><td>${medalHtml(PlayerList.medals(p,state.merge),summary.official_source)}${state.merge&&(summary.star||[null,null,null]).some(n=>n===null)?'<small>打星待补齐</small>':''}</td>${!state.merge&&state.showStar?`<td>${medalHtml(summary.star||[null,null,null],summary.star_source)}${summary.star_source==='cpcfinder-estimated'&&summary.star_pending?`<small>${summary.star_pending} 场待核对</small>`:''}</td>`:''}<td>${handle?`<a class="player-handle cf-${level(user.rating)}" href="https://codeforces.com/profile/${encodeURIComponent(handle)}" target="_blank" rel="noopener noreferrer">${handleLabel(handle,user.rating)}</a>${status?`<small>${esc(status)}</small>`:''}`:'<span class="cf-empty">待补充</span>'}</td><td class="player-rating cf-${level(user.rating)}">${current}</td><td class="player-rating cf-${level(user.max_rating)}">${maximum}</td>${state.admin?`<td class="player-row-actions"><button class="player-row-edit" data-edit-player="${esc(p.id)}">编辑</button><button class="player-row-edit danger" data-delete-player="${esc(p.id)}">删除</button></td>`:''}</tr>`;
 }).join('')||`<tr><td colspan="12" class="player-empty">${state.players.length?'没有匹配的选手，试试姓名、学校或 CF 账号。':'还没有已关联 CF 账号的选手，可通过上方入口补充账号。'}</td></tr>`;
}
async function load(){
 const seq=++request;
 try{const result=await api(state.admin?'/api/admin/players':'/api/players',null,state.admin);if(seq!==request)return;state.players=result.players;
  for(const id of selectedPlayers.keys())if(!state.admin||!state.players.some(p=>p.id===id))selectedPlayers.delete(id);
  const school=state.school;$('playerSchool').innerHTML='<option value="">全部学校 / 机构</option>'+result.schools.map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('');$('playerSchool').value=school;
  $('playerError').hidden=true;render();
 }catch(error){$('playerError').hidden=false;$('playerError').textContent='读取名人堂失败：'+error.message;const button=document.createElement('button');button.textContent='重试';button.onclick=load;$('playerError').append(button);}
}
function login(after){
 open('维护名人堂',`<form id="playerLogin" class="form-stack"><p class="player-editor-help">使用现有的赛站管理密钥，维护选手资料、奖牌汇总和 CF 账号。</p><label class="field">管理密钥<input id="playerToken" type="password" autocomplete="current-password" required></label><div id="playerFormError" class="player-modal-error" role="alert"></div><div class="modal-actions"><button type="button" data-close-player>取消</button><button type="submit" class="primary">进入管理</button></div></form>`);
 $('playerLogin').onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;token=$('playerToken').value.trim();try{await api('/api/admin/session',null,true);try{sessionStorage.setItem('xcpc-admin',JSON.stringify(token));}catch{}state.admin=true;close();await load();if(after)after();}catch(error){failure(error);}finally{button.disabled=false;}};
}
async function editPlayer(id='',candidate=null){
 if(!state.admin){login(()=>editPlayer(id,candidate));return;}
 let p;try{p=id?await api('/api/admin/players/'+id,null,true):{name:candidate?.member||'',school:candidate?.school||'',handles:candidate?.handles?.length===1?candidate.handles:[],aliases:[],appearances:candidate?[candidate]:[],summary:{official:[null,null,null],star:[null,null,null]},published:true};}catch(error){toast(error.message);return;}
 if(candidate?.bound_candidate){
  p.handles=p.handles?.length?p.handles:(candidate.handles.length===1?[candidate.handles[0]]:[]);
  p.appearances=[...new Map([...(p.appearances||[]),...candidate.appearances].map(a=>[a.id,a])).values()];
 }
 const summary=p.summary||{},linked=new Map((p.appearances||[]).map(a=>[a.id,a]));
 const knownAccounts=candidate?.bound_candidate?candidate.accounts||[]:[];
 const accountChoices=knownAccounts.length>1?`<label class="field">选择赛站已绑定账号<select id="knownPlayerHandle"><option value="">请选择一个用于名人堂的账号</option>${knownAccounts.map(a=>`<option value="${esc(a.configured_handle)}">${esc(a.handle||a.configured_handle)} · 当前 ${a.rating??'—'} / 最高 ${a.max_rating??'—'}</option>`).join('')}</select></label>`:'';
 const counters=scope=>`<div class="player-summary-editor"><strong>${scope==='official'?'正式参赛':'打星参赛'}</strong>${['金牌','银牌','铜牌'].map((m,i)=>`<label class="field">${m}<input data-medal-scope="${scope}" data-medal-index="${i}" type="number" min="0" max="1000" step="1" value="${summary[scope]?.[i]??''}" placeholder="待补齐" aria-label="${scope==='official'?'正式':'打星'}${m}数量"></label>`).join('')}</div>`;
 open(id?'维护选手资料':'从本站榜单建立档案',`<form id="playerEditor" class="form-stack"><div class="form-row"><label class="field">姓名<input id="editName" value="${esc(p.name)}" maxlength="80" required></label><label class="field">学校 / 机构<input id="editSchool" value="${esc(p.school)}" maxlength="120"></label></div>${accountChoices}<label class="field">Codeforces 账号<input id="editHandle" ${candidate?.bound_candidate?'required':''} value="${esc(p.handles?.[0]||'')}" maxlength="24" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="只关联一个账号；留空表示待补充"></label><label class="field">CPC Finder 选手链接或 ID<input id="editCpc" value="${esc(summary.cpc_id||'')}" placeholder="https://cpcfinder.com/student/…" autocomplete="off"><small>可留空。保存姓名、学校和 CF 账号后会自动匹配 CPC Finder，并补齐战绩；有同名歧义时保留待关联。</small></label><div><button type="button" id="syncCpcSummary">读取 CPC Finder 汇总</button><span id="cpcSummaryStatus" class="help"></span></div>${counters('official')}${counters('star')}<p class="player-editor-help">空白表示尚未核对，填 0 表示已核对为零。打星按正式奖牌边界自动折算；人工填写的修正值会保留。</p><details><summary class="player-editor-help">关联本站参赛名单（用于核对身份） · <span id="linkedCount">${linked.size}</span> 条</summary><div class="player-reference-tools"><input id="candidateQuery" value="${esc(p.name)}" placeholder="姓名、学校或队伍"><button type="button" id="searchCandidates">查找本站名单</button></div><div id="candidateStatus" class="help"></div><div id="candidateRows" class="player-reference-list"></div></details><label class="check-field"><input id="editPublished" type="checkbox" ${p.published?'checked':''}>公开展示该选手资料</label>${id?`<label class="check-field"><input id="editArchived" type="checkbox" ${p.archived?'checked':''}>归档（从公开列表隐藏，可恢复）</label>`:''}<div id="playerFormError" class="player-modal-error" role="alert"></div><div class="modal-actions"><button type="button" data-close-player>取消</button><button type="submit" class="primary">保存资料</button></div></form>`);
 if(knownAccounts.length>1)$('knownPlayerHandle').onchange=e=>{$('editHandle').value=e.target.value;};
 let candidates=[...linked.values()],summaryRead=null;
 function renderCandidates(){
  $('linkedCount').textContent=linked.size;
  $('candidateRows').innerHTML=candidates.map(a=>`<label class="player-reference-row"><input type="checkbox" data-appearance="${esc(a.id)}" ${linked.has(a.id)?'checked':''} ${a.player_id&&a.player_id!==id?'disabled':''}><span>${esc(a.member)} · ${esc(a.school)}<small>${esc(a.title)} · ${esc(a.team_name)}${a.player_id&&a.player_id!==id?' · 已关联其他档案':''}</small></span></label>`).join('')||'<p class="player-editor-help" style="padding:12px">请输入姓名查找本站参赛名单，同名选手请逐条核对。</p>';
 }
 renderCandidates();$('candidateRows').onchange=e=>{const oid=e.target.dataset.appearance;if(!oid)return;const a=candidates.find(a=>a.id===oid);if(e.target.checked)linked.set(oid,a);else linked.delete(oid);$('linkedCount').textContent=linked.size;};
 $('searchCandidates').onclick=async()=>{try{const r=await api('/api/admin/player-candidates?q='+encodeURIComponent($('candidateQuery').value),null,true);candidates=[...linked.values(),...r.candidates.filter(a=>!linked.has(a.id))];$('candidateStatus').textContent=`匹配 ${r.total} 条名单${r.total>500?'，仅显示前 500 条，请缩小搜索范围':''}。`;renderCandidates();}catch(error){failure(error);}};
 $('syncCpcSummary').onclick=async()=>{const button=$('syncCpcSummary');button.disabled=true;try{const value=$('editCpc').value.trim();const r=await api('/api/admin/players',{action:'cpc_summary',id:p.id,name:$('editName').value,school:$('editSchool').value,cpc_id:value},true);summaryRead=r;for(const scope of ['official','star'])if(r[scope])for(let i=0;i<3;i++)document.querySelector(`[data-medal-scope="${scope}"][data-medal-index="${i}"]`).value=r[scope][i]??'';$('editCpc').value=r.cpc_id;$('cpcSummaryStatus').textContent=' 已读取；点击保存后生效。';}catch(error){failure(error);}finally{button.disabled=false;}};
 $('playerEditor').onsubmit=async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{
  const values=scope=>[0,1,2].map(i=>{const v=document.querySelector(`[data-medal-scope="${scope}"][data-medal-index="${i}"]`).value;return v===''?null:Number(v);});
  let cpc=$('editCpc').value.trim();if(cpc.startsWith('https://cpcfinder.com/student/'))cpc=new URL(cpc).pathname.split('/')[2];
  const nextSummary={...summary,cpc_id:cpc,official:values('official'),star:values('star')};
  for(const scope of ['official','star'])if(JSON.stringify(nextSummary[scope])!==JSON.stringify(summary[scope]))nextSummary[scope+'_source']=summaryRead&&JSON.stringify(nextSummary[scope])===JSON.stringify(summaryRead[scope])?'cpcfinder':'manual';
  if(summaryRead)nextSummary.cpc_updated_at=summaryRead.cpc_updated_at;
  await api('/api/admin/players',{id:p.id,version:p.version,name:$('editName').value,school:$('editSchool').value,handles:$('editHandle').value.trim()?[$('editHandle').value.trim()]:[],aliases:p.aliases||[],bio:p.bio||'',appearance_ids:[...linked.keys()],summary:nextSummary,published:$('editPublished').checked,archived:!!$('editArchived')?.checked},true);close();await load();toast('资料已保存，CPC Finder 战绩与 CF 评级将自动补齐');setTimeout(load,4000);
 }catch(error){failure(error);}finally{button.disabled=false;}};
}
async function chooseBoundPlayer(){
 if(!state.admin){login(chooseBoundPlayer);return;}
 open('从赛站已绑定账号中选择',`<form id="boundPlayerSearch" class="form-stack"><p class="player-editor-help">列出当前各赛站已绑定 CF、尚未进入名人堂的选手。选择后核对资料并保存，同一账号的多场参赛记录会一起关联。</p><div class="player-reference-tools"><input id="boundPlayerQuery" aria-label="搜索已绑定账号的选手" placeholder="姓名、学校、队伍或 CF 账号"><button type="submit">搜索</button></div><div id="boundPlayerCount" class="help" role="status">正在读取…</div><div id="playerFormError" class="player-modal-error" role="alert"></div><div id="boundPlayerRows" class="player-reference-list player-bound-list"></div><div class="modal-actions"><button type="button" data-close-player>取消</button></div></form>`);
 let sequence=0;
 async function search(){
  const seq=++sequence;
  try{
   const r=await api('/api/admin/player-candidates?bound_unlisted=1&q='+encodeURIComponent($('boundPlayerQuery').value),null,true);
   if(seq!==sequence||!$('boundPlayerRows'))return;
   $('playerFormError').textContent='';$('boundPlayerCount').textContent=`${r.total} 位可添加选手${r.total>500?'，显示前 500 位，请缩小搜索范围':''}`;
   $('boundPlayerRows').innerHTML=r.candidates.map((a,i)=>`<button type="button" class="player-reference-row player-bound-row" data-bound-player="${i}"><span><strong>${esc(a.member)} · ${esc(a.school)}</strong><small>${esc(a.title)} · ${esc(a.team_name)} · ${a.appearances.length} 条参赛记录${a.player_id?' · 已有待补充档案':''}</small>${a.accounts.map(user=>`<small class="player-bound-account"><span class="cf-${level(user.rating)}">${handleLabel(user.handle||user.configured_handle,user.rating)}</span><span>当前 <b class="cf-${level(user.rating)}">${user.rating??'—'}</b> · 最高 <b class="cf-${level(user.max_rating)}">${user.max_rating??'—'}</b></span></small>`).join('')}</span><span class="player-bound-choose">选择 ↗</span></button>`).join('')||'<p class="player-editor-help player-picker-empty">暂无匹配的待添加选手。</p>';
   $('boundPlayerRows').onclick=event=>{const button=event.target.closest('[data-bound-player]');if(button){sequence++;const candidate=r.candidates[Number(button.dataset.boundPlayer)];editPlayer(candidate.player_id||'',candidate);}};
  }catch(error){if(seq===sequence)failure(error);}
 }
 $('boundPlayerSearch').onsubmit=e=>{e.preventDefault();search();};
 await search();
}
function deletePlayers(ids){
 const records=ids.map(id=>state.players.find(p=>p.id===id)).filter(Boolean);
 if(!records.length)return;
 open(`删除 ${records.length} 位选手`, `<form id="deletePlayersForm" class="form-stack"><p class="player-editor-help">选手将从名人堂移出，资料可在「已删除选手」中恢复，赛站账号绑定和 Rating 会保留。</p><div class="player-reference-list">${records.map(p=>`<div class="player-reference-row"><span>${esc(p.name)} · ${esc(p.school)}<small>${esc(p.handles.join(' / '))}</small></span></div>`).join('')}</div><div id="playerFormError" class="player-modal-error" role="alert"></div><div class="modal-actions"><button type="button" data-close-player>取消</button><button type="submit" class="danger">确认删除</button></div></form>`);
 $('deletePlayersForm').onsubmit=async e=>{e.preventDefault();e.submitter.disabled=true;try{
  await api('/api/admin/players',{action:'archive',archived:true,players:records.map(p=>({id:p.id,version:selectedPlayers.get(p.id)??p.version}))},true);
  for(const p of records)selectedPlayers.delete(p.id);close();await load();toast(`已删除 ${records.length} 位选手，可在已删除选手中恢复`);
 }catch(error){failure(error);}finally{e.submitter.disabled=false;}};
}
async function showRemovedPlayers(){
 open('已删除选手', '<p class="player-editor-help">恢复后重新进入名人堂，原有账号、资料和参赛关联会保留。</p><div id="playerFormError" class="player-modal-error" role="alert"></div><div id="removedPlayerRows" class="player-reference-list">正在读取…</div>');
 try{
  const r=await api('/api/admin/players?archived=1',null,true);
  $('removedPlayerRows').innerHTML=r.players.map((p,i)=>`<div class="player-reference-row player-bound-row"><span>${esc(p.name)} · ${esc(p.school)}<small>${esc(p.handles.join(' / '))}</small></span><button type="button" data-restore-player="${i}">恢复</button></div>`).join('')||'<p class="player-editor-help player-picker-empty">暂无已删除选手。</p>';
  $('removedPlayerRows').onclick=async e=>{const button=e.target.closest('[data-restore-player]');if(!button)return;button.disabled=true;try{const p=r.players[Number(button.dataset.restorePlayer)];await api('/api/admin/players',{action:'archive',archived:false,players:[{id:p.id,version:p.version}]},true);await load();await showRemovedPlayers();toast('选手已恢复');}catch(error){failure(error);button.disabled=false;}};
 }catch(error){failure(error);}
}
function importPlayer(){
 open('搜索选手并补充 CF 账号',`<form id="findPlayer" class="form-stack"><label class="field">搜索本站参赛选手<input id="newCandidateQuery" placeholder="姓名、学校 / 机构、Codeforces 账号" required></label><button class="primary" type="submit">查找名单</button><div id="playerFormError" class="player-modal-error" role="alert"></div><div id="newCandidates" class="player-reference-list"></div></form>`);
 $('findPlayer').onsubmit=async e=>{e.preventDefault();try{const r=await api('/api/admin/player-candidates?q='+encodeURIComponent($('newCandidateQuery').value),null,true);$('newCandidates').innerHTML=r.candidates.map((a,i)=>`<button type="button" class="player-reference-row" data-import-candidate="${i}"><span>${esc(a.member)} · ${esc(a.school)}<small>${esc(a.title)} · ${esc(a.team_name)}${a.player_id?' · 已建档':''}</small></span></button>`).join('')||'<p class="help">没有匹配名单。</p>';$('newCandidates').onclick=event=>{const button=event.target.closest('[data-import-candidate]');if(!button)return;const a=r.candidates[Number(button.dataset.importCandidate)];editPlayer(a.player_id||'',a);};}catch(error){failure(error);}};
}
$('managePlayers').onclick=()=>state.admin?importPlayer():login();$('newPlayer').onclick=importPlayer;
$('selectBoundPlayers').onclick=chooseBoundPlayer;$('removedPlayers').onclick=showRemovedPlayers;
$('deleteSelectedPlayers').onclick=()=>deletePlayers([...selectedPlayers.keys()]);
$('selectAllPlayers').onchange=e=>{for(const p of PlayerList.filter(state.players,state)){if(e.target.checked)selectedPlayers.set(p.id,p.version);else selectedPlayers.delete(p.id);}render();};
$('playerRows').onchange=e=>{const id=e.target.dataset.selectPlayer;if(!id)return;const p=state.players.find(p=>p.id===id);if(e.target.checked&&p)selectedPlayers.set(id,p.version);else selectedPlayers.delete(id);render();};
$('logoutPlayers').onclick=()=>{token='';state.admin=false;try{sessionStorage.removeItem('xcpc-admin');}catch{}load();};
$('playerRows').onclick=e=>{const button=e.target.closest('[data-edit-player]');if(button)editPlayer(button.dataset.editPlayer);const remove=e.target.closest('[data-delete-player]');if(remove)deletePlayers([remove.dataset.deletePlayer]);};
$('playerSearch').oninput=e=>{state.q=e.target.value;render();};$('playerSchool').onchange=e=>{state.school=e.target.value;render();};
$('playerSort').value=state.sort;$('playerSort').onchange=e=>{state.sort=e.target.value;state.direction=-1;store('xcpc-players-sort',state.sort);render();};
$('showTeamName').checked=state.showTeam;$('showTeamName').onchange=e=>{state.showTeam=e.target.checked;store('xcpc-players-show-team',state.showTeam);render();};
$('showStarStats').checked=state.showStar;$('showStarStats').onchange=e=>{state.showStar=e.target.checked;store('xcpc-players-show-star',state.showStar);render();};
$('mergeStar').checked=state.merge;$('mergeStar').onchange=e=>{state.merge=e.target.checked;store('xcpc-players-merge',state.merge);render();};
for(const button of document.querySelectorAll('[data-sort]'))button.onclick=()=>{state.direction=state.sort===button.dataset.sort?-state.direction:-1;state.sort=button.dataset.sort;$('playerSort').value=state.sort;store('xcpc-players-sort',state.sort);render();};
(async()=>{if(token){try{await api('/api/admin/session',null,true);state.admin=true;}catch{}}await load();
 const key='xcpc-cf-first-visit-v1';if(!get(key,false)){try{const response=await fetch('/api/codeforces/visit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(8000)});if(response.ok){const result=await response.json();store(key,true);if(result.queued)setTimeout(load,4000);}}catch{}}
})();
setInterval(()=>{if(!document.hidden&&!modal.open)load();},60000);
})();
