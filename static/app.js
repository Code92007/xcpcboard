'use strict';
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const read = (storage, key, fallback) => { try { return JSON.parse(storage.getItem(key)) ?? fallback; } catch { return fallback; } };
const browserStorage = name => { try { return globalThis[name]; } catch { return null; } };
const localStore=browserStorage('localStorage'), sessionStore=browserStorage('sessionStorage');
const save = (storage, key, value, quiet=false) => { try { return XCPCPreferences.write(storage,key,value); } catch { if(!quiet)toast('个人设置未能保存，请允许浏览器存储后重试'); return false; } };
const S = {stations:[], active:'', data:null, local:null, token:read(sessionStore,'xcpc-admin',''), query:'', view:'all', rankGroup:'official', showSeat:read(localStore,'xcpc-show-seat',true)!==false, showCf:read(localStore,'xcpc-show-cf',true)!==false, showGroups:read(localStore,'xcpc-show-team-groups',true)!==false, queue:[], seen:new Map(), backlog:[], paused:false, queueOnly:false, video:true, mediaSelected:{}, busy:false, source:'', online:true,queueInitialized:false,receivedAt:0};
let toastTimer, pollTimer, animationTimer, preferenceSignature, submissionHistory=null, cfRefreshTimer, cfRefreshUntil=0;
let stationOptionIndex=-1, stationOptionMatches=[], stationNavigationSignature='';
let cfVisitPending=false, cfFirstVisitDone=false;
const apiCache = new Map(); // Only the catalog and most recently requested board.
function toast(message) { $('toast').textContent=message; $('toast').classList.add('visible'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),3500); }
async function api(path, data, admin=false) {
  const headers = {};
  const cacheKey=!data&&!admin?(path==='/api/contests'?'catalog':/^\/api\/contests\/[a-z0-9-]+$/.test(path)?'board':''):'';
  const cached=apiCache.get(cacheKey);
  if(cached?.path===path&&cached.etag)headers['If-None-Match']=cached.etag;
  if (admin) headers.Authorization='Bearer '+S.token;
  if (data) headers['Content-Type']='application/json';
  const response = await fetch(path,{method:data?'PUT':'GET',headers,body:data?JSON.stringify(data):undefined,signal:AbortSignal.timeout(18000)});
  if(response.status===304&&cached?.path===path) {
    const health=cached.value.health;
    if(health) {
      const checked=Number(response.headers.get('X-XCPC-Last-Success'));
      const now=Number(response.headers.get('X-XCPC-Server-Time'));
      if(checked>0)health.last_success=checked;
      if(now>0){cached.value.server_time=now;health.age=Math.max(0,now-health.last_success);}
    }
    return cached.value;
  }
  const result = await response.json();
  if (!response.ok) { if(response.status===401) { S.token=''; try{sessionStore?.removeItem('xcpc-admin');}catch{} } throw Error(result.error || '请求失败'); }
  if(cacheKey)apiCache.set(cacheKey,{path,value:result,etag:response.headers.get('ETag')});
  return result;
}
function station() { return S.data?.station || S.stations.find(s=>s.id===S.active); }
function board() { return S.data?.board; }
function showNames() { return station()?.show_member_names===true; }
function roster() { return board()?.teams || station()?.preference_preview?.teams || []; }
function preferenceSource(s=station()) { return s?.preference_preview?.source || s?.source || S.source; }
function prefKey() { return 'xcpc-v2:'+preferenceSource(); }
function persist() {
  if(!S.local)return;
  S.local.view=S.view;S.local.rankGroup=S.rankGroup;S.local.queueOnly=S.queueOnly;
  try { XCPCPreferences.save(localStore,station(),S.local); }
  catch { toast('关注、分组或备注未能保存，请允许浏览器存储后重试'); }
}
function note(team) { return S.local?.notes?.[team.id] || station()?.notes?.[team.id] || ''; }
function displayNote(team) {
  const members=[...(team.members||[]),...(station()?.cf_bindings?.[team.id]||[]).map(b=>b.member)];
  return XCPCPreferences.displayNote(note(team),members,showNames());
}
function teamDetail(team) { return [team.id,team.name,...(showNames()?team.members||[]:[])].join(' · '); }
function stars() { return S.local?.stars || []; }
function rank(team) { return team.ranks[S.rankGroup] ?? null; }
function rankText(team) { if(board()?.state==='pending'&&!board().problems.length)return '—'; const n=rank(team); return n==null?'*':String(n); }
function rankBadge(team) {
  const medal=['all','official'].includes(S.rankGroup)&&team.groups.includes('official')&&!team.groups.includes('unofficial')&&['gold','silver','bronze'].includes(team.medal)?team.medal:'';
  const title=medal?{gold:'金牌区',silver:'银牌区',bronze:'铜牌区'}[medal]+' · 正式队伍第 '+team.ranks.official+' 名':'当前排名';
  return `<span class="rank-badge ${medal?'medal-'+medal:''}" title="${title}">${rankText(team)}</span>`;
}
function currentGroup() {
  if(S.view.startsWith('pub:')) return station()?.public_groups.find(g=>g.id===S.view.slice(4));
  if(S.view.startsWith('local:')) return S.local?.groups.find(g=>g.id===S.view.slice(6));
  return null;
}
function teamGroupsButton(team) {
  if(!S.showGroups)return '';
  const memberships=[...(station()?.public_groups||[]),...(S.local?.groups||[])].filter(g=>g.teams.includes(team.id));
  const detail=memberships.length?'已加入：'+memberships.map(g=>g.name).join('、'):'选择该队所属分组';
  return `<button class="team-groups-button ${memberships.length?'has-groups':''}" data-team-groups="${esc(team.id)}" aria-label="管理 ${esc(team.name)} 的分组" title="${esc(detail)}">分组${memberships.length?' '+memberships.length:' ＋'}</button>`;
}
function inView(team) { if(S.view==='all')return true; if(S.view==='stars')return stars().includes(team.id); return currentGroup()?.teams.includes(team.id) ?? false; }
function inRankGroup(team) { return S.rankGroup==='all' || team.groups.includes(S.rankGroup); }
function matches(team,query=S.query) { return [team.name,team.organization,team.id,team.location,displayNote(team),...(showNames()?team.members||[]:[]),...(station()?.cf_bindings?.[team.id]||[]).map(b=>b.handle)].join(' ').toLowerCase().includes(query.toLowerCase()); }
function minute(n) { return Number.isInteger(n)?String(n):Number(n).toFixed(2).replace(/0+$/,'').replace(/\.$/,''); }
function newId() { return 'g'+[...crypto.getRandomValues(new Uint8Array(8))].map(n=>n.toString(16).padStart(2,'0')).join(''); }
function clock(sec) { sec=Math.max(0,Math.floor(sec));return [Math.floor(sec/3600),Math.floor(sec%3600/60),sec%60].map(n=>String(n).padStart(2,'0')).join(':'); }
function date(sec) { return new Date(sec*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}); }
function timeOf(sec) { return new Date(sec*1000).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}); }
function safeColor(value) { return /^#[0-9a-f]{3,8}$/i.test(value)?value:'#edf1e6'; }

function watchCfSync() {
  clearTimeout(cfRefreshTimer);
  const pending=Object.values(station()?.cf_users||{}).some(user=>user.syncing);
  if(!pending){cfRefreshUntil=0;return;}
  if(!cfRefreshUntil)cfRefreshUntil=Date.now()+60000;
  if(!document.hidden&&Date.now()<cfRefreshUntil)cfRefreshTimer=setTimeout(refresh,2000);
}

async function firstCfVisit() {
  const key='xcpc-cf-first-visit-v1';
  if(cfFirstVisitDone||cfVisitPending||read(localStore,key,false))return;
  cfVisitPending=true;
  try {
    const response=await fetch('/api/codeforces/visit',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(8000)});
    if(!response.ok)return;
    const result=await response.json();cfFirstVisitDone=true;save(localStore,key,true,true);
    if(result.queued)await refresh();
  }catch{} // Scoreboard loading continues when offline.
  finally{cfVisitPending=false;}
}

function cfHeading() {
  return S.showCf?`<th class="cf-col"><div class="cf-columns cf-heading"><span>CF 账号${showNames()?'<small>队员</small>':''}</span><span>当前<small>rating</small></span><span>最高<small>rating</small></span></div></th>`:'';
}

function cfCell(team) {
  if(!S.showCf)return '';
  const bindings=station()?.cf_bindings?.[team.id]||[], users=station()?.cf_users||{};
  const entries=bindings.map(binding=>{
    const user=users[binding.handle.toLowerCase()]||{},handle=user.handle||binding.handle;
    const level=XCPCPreferences.cfLevel(user.rating);
    const label=level==='legendary'?`<span class="cf-first">${esc(handle.slice(0,1))}</span>${esc(handle.slice(1))}`:esc(handle);
    const rating=Number.isFinite(user.rating)?String(user.rating):user.syncing?'同步中…':user.error||(user.updated_at?'未评级':'待同步');
    const current=Number.isFinite(user.rating)?String(user.rating):'—',maximum=Number.isFinite(user.max_rating)?String(user.max_rating):'—';
    const detail=(showNames()?binding.member+' · ':'')+handle+' · 当前 '+rating+' · 最高 '+maximum+(user.syncing?' · 正在同步':user.stale&&user.updated_at?' · 缓存，等待更新':'')+(user.updated_at?' · 更新于 '+date(user.updated_at):'');
    const status=(user.syncing||user.stale)&&user.updated_at?'缓存更新中':!Number.isFinite(user.rating)&&!user.updated_at?rating:'';
    const subtitle=[showNames()?binding.member:'',status].filter(Boolean).join(' · ');
    return `<div class="cf-entry cf-columns" title="${esc(detail)}"><div class="cf-identity"><a class="cf-handle cf-${level}" href="https://codeforces.com/profile/${encodeURIComponent(handle)}" target="_blank" rel="noopener noreferrer">${label}</a>${subtitle?`<small>${esc(subtitle)}</small>`:''}</div><span class="cf-score cf-${level}" aria-label="当前 rating ${esc(current)}">${current}</span><span class="cf-score cf-${XCPCPreferences.cfLevel(user.max_rating)}" aria-label="最高 rating ${esc(maximum)}">${maximum}</span></div>`;
  }).join('');
  return `<td class="cf-cell">${entries||'<span class="cf-empty">—</span>'}${S.token&&roster().length?`<button class="cf-edit" data-cf="${esc(team.id)}" aria-label="绑定 ${esc(team.name)} 的 CF 账号">${bindings.length?'编辑':'＋ 绑定账号'}</button>`:''}</td>`;
}

function editCf(tid) {
  if(!S.token){login(()=>editCf(tid));return;}
  const team=roster().find(t=>t.id===tid);if(!team)return;
  const sid=S.active,source=preferenceSource(),bindings=station().cf_bindings?.[tid]||[];
  const memberNames=team.members||[];
  const row=(binding,i)=>{
    return `<div class="form-row cf-binding-row"><label class="field">对应队员${memberNames.length?`<select data-cf-member aria-label="账号 ${i+1} 对应队员"><option value="">选择队员</option>${memberNames.map(m=>`<option value="${esc(m)}" ${m===binding.member?'selected':''}>${esc(m)}</option>`).join('')}</select>`:`<input data-cf-member aria-label="账号 ${i+1} 对应队员" value="${esc(binding.member||'')}" maxlength="80" placeholder="队员姓名">`}</label><label class="field">CF 账号 ${i+1}<input data-cf-handle value="${esc(binding.handle||'')}" maxlength="24" placeholder="例如 tourist" autocomplete="off" autocapitalize="off" spellcheck="false"></label><button type="button" class="cf-remove" data-cf-remove="${i}" aria-label="移除账号 ${i+1}">移除</button></div>`;
  };
  const values=()=>[...$('cfForm').querySelectorAll('.cf-binding-row')].map(row=>({member:row.querySelector('[data-cf-member]').value.trim(),handle:row.querySelector('[data-cf-handle]').value.trim()}));
  const renderRows=rows=>{
    $('cfBindingRows').innerHTML=rows.map(row).join('');
    $('cfAddAccount').disabled=rows.length>=6;
  };
  openModal('绑定队员的 CF 账号','CODEFORCES',`<form id="cfForm" class="form-stack"><div class="help">${esc(team.name)} · ${esc(team.organization)}<br>每位队员最多两个账号，每队最多六个。同一队员的第二个号可点击「添加账号」绑定；保存后对所有访客可见。</div><div id="cfBindingRows" class="form-stack"></div><button type="button" id="cfAddAccount">＋ 添加账号</button><p class="help">绑定后立即同步，平时每天更新；每个账号单独显示当前和最高 rating，账号颜色按当前 rating 显示。</p><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button type="submit" class="primary">保存绑定</button></div></form>`);
  renderRows(Array.from({length:Math.max(3,bindings.length)},(_,i)=>bindings[i]||{}));
  $('cfAddAccount').onclick=()=>{const rows=values();if(rows.length<6)renderRows([...rows,{}]);};
  $('cfBindingRows').onclick=e=>{const button=e.target.closest('[data-cf-remove]');if(button){const rows=values();rows.splice(Number(button.dataset.cfRemove),1);renderRows(rows.length?rows:[{}]);}};
  $('cfForm').onsubmit=async e=>{
    e.preventDefault();const button=e.submitter;button.disabled=true;
    try {
      if(sid!==S.active||source!==preferenceSource())throw Error('榜单已切换，请重新打开绑定');
      const members=values().filter(b=>b.member||b.handle);
      await adminSave({source,cf_binding:{team:tid,members}},sid);cfRefreshUntil=Date.now()+60000;closeModal();renderTable();toast('CF 绑定已保存，正在同步账号信息');
    }catch(error){errorMessage(error);}finally{button.disabled=false;}
  };
}

async function refreshCatalog() {
  const result=await api('/api/contests'); S.stations=result.contests;
  if(!S.active || !S.stations.some(s=>s.id===S.active)) S.active=S.stations[0]?.id || '';
  renderStations();
}
const stationCategories=[
  {type:'regional',label:'区域赛',current:'stationTabs',past:'pastStations',tabs:'pastStationTabs',count:'regionalStationCount',pastCount:'pastStationCount',pastCurrent:'pastStationCurrent'},
  {type:'provincial',label:'省赛',current:'provincialStationTabs',past:'pastProvincialStations',tabs:'pastProvincialStationTabs',count:'provincialStationCount',pastCount:'pastProvincialStationCount',pastCurrent:'pastProvincialStationCurrent'}
];
function stationCategory(s) { return s.contest_type==='provincial'||(!s.contest_type&&s.board_url?.includes('/provincial-contest/'))?'provincial':'regional'; }
function renderStations() {
  const signature=JSON.stringify([S.active,S.stations.map(s=>[s.id,s.title,s.archived,s.start_time,stationCategory(s)])]);
  if(signature===stationNavigationSignature)return;
  stationNavigationSignature=signature;
  const tab=s=>`<button class="station-tab ${s.id===S.active?'active':''}" data-station="${esc(s.id)}" aria-current="${s.id===S.active?'page':'false'}"><span>${esc(s.title)}</span><small>${String(S.stations.indexOf(s)+1).padStart(2,'0')}</small></button>`;
  for(const category of stationCategories) {
    const rows=S.stations.filter(s=>stationCategory(s)===category.type),current=rows.filter(s=>!s.archived),past=rows.filter(s=>s.archived);
    $(category.count).textContent=rows.length;
    $(category.current).hidden=!current.length&&!!past.length;
    $(category.current).innerHTML=current.map(tab).join('')||`<span class="no-current-stations">暂未添加${category.label}</span>`;
    $(category.tabs).innerHTML=past.map(tab).join('');
    $(category.past).hidden=!past.length;
    $(category.pastCount).textContent=past.length;
    const activePast=past.find(s=>s.id===S.active);
    $(category.pastCurrent).textContent=activePast?'正在查看：'+activePast.title:'';
    $(category.past).classList.toggle('has-active-station',!!activePast);
  }
  if(!$('stationOptions').hidden)renderStationOptions();
}
function renderStationOptions() {
  const query=$('stationSearch').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches=S.stations.filter(s=>query.every(word=>`${s.title} ${s.id} ${stationCategory(s)==='provincial'?'省赛 provincial':'区域赛 regional'} ${s.start_time?date(s.start_time):''}`.toLowerCase().includes(word)));
  const sections=[false,true].flatMap(past=>stationCategories.map(category=>({label:category.label+' · '+(past?'往期赛事':'当前赛事'),rows:matches.filter(s=>stationCategory(s)===category.type&&!!s.archived===past)})));
  stationOptionMatches=sections.flatMap(section=>section.rows);
  stationOptionIndex=Math.min(stationOptionIndex,stationOptionMatches.length-1);
  if(stationOptionIndex<0&&stationOptionMatches.length)stationOptionIndex=0;
  const option=s=>{
    return `<button type="button" id="stationOption-${esc(s.id)}" class="station-option" role="option" tabindex="-1" aria-selected="false" data-station-option="${esc(s.id)}"><span>${esc(s.title)}<small>${s.start_time?esc(date(s.start_time))+' · ':''}${s.archived?'往期赛事':'当前赛事'}</small></span>${s.id===S.active?'<span class="station-option-current">正在查看</span>':''}</button>`;
  };
  $('stationOptions').innerHTML=sections.filter(section=>section.rows.length).map(section=>`<div class="station-option-group" role="presentation">${section.label}</div>${section.rows.map(option).join('')}`).join('')||'<div class="station-options-empty" role="presentation">没有匹配赛站，试试城市名称。</div>';
  highlightStationOption();
}
function highlightStationOption() {
  const selected=stationOptionMatches[stationOptionIndex];
  for(const option of $('stationOptions').querySelectorAll('[data-station-option]')) {
    const focused=option.dataset.stationOption===selected?.id;
    option.classList.toggle('focused',focused);option.setAttribute('aria-selected',String(focused));
  }
  if(selected)$('stationSearch').setAttribute('aria-activedescendant','stationOption-'+selected.id);
  else $('stationSearch').removeAttribute('aria-activedescendant');
}
function openStationJump() {
  $('stationOptions').hidden=false;$('stationSearch').setAttribute('aria-expanded','true');renderStationOptions();
}
function closeStationJump() {
  $('stationOptions').hidden=true;$('stationSearch').setAttribute('aria-expanded','false');
  $('stationSearch').removeAttribute('aria-activedescendant');$('stationSearch').value='';stationOptionIndex=-1;
}
function jumpToStation(sid) {
  const selected=S.stations.find(s=>s.id===sid);if(!selected)return;
  closeStationJump();
  if(sid!==S.active)switchStation(sid);
  const past=$(stationCategories.find(category=>category.type===stationCategory(selected)).past);
  const target=selected.archived&&!past.open?past.querySelector('summary'):
    [...$('stationNavigation').querySelectorAll('[data-station]')].find(button=>button.dataset.station===sid);
  target?.focus({preventScroll:true});
}
async function switchStation(sid) {
  S.active=sid; S.data=null; S.source=''; S.video=read(localStore,'xcpc-media-visibility',{})[sid]??true; S.query=''; $('search').value='';
  S.queue=[];S.seen.clear();S.backlog=[]; clearTimeout(animationTimer);
  history.replaceState(null,'','#'+sid); renderStations(); render(); await refresh();
}
async function refresh() {
  if(S.busy || !S.active)return;
  S.busy=true; const sid=S.active;
  try {
    const data=await api('/api/contests/'+sid);
    if(sid!==S.active)return;
    const unchanged=data===S.data;
    S.data=data; S.online=true;S.receivedAt=Date.now()/1000;
    const catalogIndex=S.stations.findIndex(s=>s.id===sid);if(catalogIndex>=0)S.stations[catalogIndex]=data.station;
    const source=data.station.source;
    const sourceChanged=source!==S.source, signature=JSON.stringify([source,data.station.preference_sources,data.station.preference_preview?.source]);
    if(sourceChanged || signature!==preferenceSignature) {
      S.source=source; S.local=XCPCPreferences.load(localStore,data.station);preferenceSignature=signature;
      S.view=S.local.view || (data.station.default_group!=='all'?'pub:'+data.station.default_group:'all');
      S.rankGroup=S.local.rankGroup || data.station.upstream_group || 'official';
      S.queueOnly=!!S.local.queueOnly;
      if(sourceChanged){S.queue=[];S.seen.clear();S.backlog=[];S.queueInitialized=false;}
    }
    if(S.view!=='all' && S.view!=='stars' && !currentGroup())S.view='all';
    if(data.board) {
      const events=data.board.events;
      if(!S.queueInitialized) { S.queue=events.slice(-80).reverse(); events.forEach(e=>S.seen.set(e.id,eventFingerprint(e)));S.queueInitialized=true; }
      else {
        for(const e of events) {
          if(S.seen.get(e.id)!==eventFingerprint(e)) { S.seen.set(e.id,eventFingerprint(e)); S.backlog=S.backlog.filter(x=>x.id!==e.id);S.backlog.push(e); }
        }
        // Bound a long-paused tab; the full latest standings remain available.
        if(S.backlog.length>800)S.backlog=S.backlog.slice(-800);
      }
      if(!unchanged)XCPCPreferences.cacheSnapshot(localStore,sid,data);
    }
    render();drainQueue();firstCfVisit();if(submissionHistory)loadSubmissions(submissionHistory);
  } catch(error) {
    if(sid!==S.active)return;
    S.online=false;
    if(!S.data) {
      const cached=read(localStore,'xcpc-snapshot:'+sid,null);
      if(cached) {
        S.data=cached;S.source=cached.station.source;S.local=XCPCPreferences.load(localStore,cached.station);
        S.view=S.local.view||'all';S.rankGroup=S.local.rankGroup||cached.station.upstream_group||'official';
        S.queue=cached.board?.events.slice(-80).reverse() || [];
      }
    }
    render(); $('syncTop').textContent='连接中断 · 使用缓存'; $('syncTop').classList.add('offline');
  } finally { S.busy=false;if(sid!==S.active)refresh(); }
}
function eventFingerprint(e) { return e.status+'|'+e.problem; }
function render() {renderStations();renderBanner();renderMedalPrediction();renderViews();renderTable();renderQueue();renderStatus();}
function videoOpen() { return S.video && !!station()?.media?.length; }
function toggleVideo() {
  if(!station()?.media?.length) {
    openModal('暂无直播或视频','LIVE / VIDEO','<p class="help">这个赛站还没有添加播放内容。管理员可添加 B 站直播间或视频；如需解封已结束的比赛，请点击赛程旁的「揭榜」。</p><div class="modal-actions"><button type="button" data-close>关闭</button><button type="button" data-action="settings">添加播放内容 ↗</button></div>');
    return;
  }
  S.video=!S.video;
  const visibility=read(localStore,'xcpc-media-visibility',{});
  visibility[S.active]=S.video;save(localStore,'xcpc-media-visibility',visibility);renderBanner();
}
function waitingForPublication() { return !board() && S.data?.health?.awaiting_publication===true; }
function waitingForFormal() {
  const s=station();
  return !board() && ((!!s?.board_url && !!s.warmup_board_url && s.board_url!==s.warmup_board_url)
    || (waitingForPublication() && S.data.health.listing?.is_warmup===false));
}
function renderBanner() {
  const b=board(),s=station();
  if(!s) { $('contestBanner').innerHTML='<div class="loading">正在连接赛站…</div>';return; }
  if(!b) {
    const schedule=waitingForPublication()&&s.start_time&&s.end_time?`<span>${date(s.start_time)}–${date(s.end_time)}（北京时间）</span>`:'';
    $('contestBanner').innerHTML=`<div><div class="contest-head"><h2>${esc(s.title)}</h2><span class="status-badge">${waitingForFormal()?'正式赛数据待公布':waitingForPublication()?'榜单数据待公布':s.board_url?'等待数据':'待公布榜单'}</span></div><div class="contest-meta">${schedule}<span>${waitingForPublication()?'官方尚未发布榜单，发布后自动同步。':waitingForFormal()?'比赛数据公布后会自动更新。':s.board_url?'首次拉取中，成功后会自动显示。':'正赛链接公布后，在「管理赛站」填入链接即可开始同步。'}</span></div></div><div class="contest-right"><button class="video-toggle" data-action="video">直播 / 视频</button><button class="video-toggle" data-action="settings">配置赛站 ↗</button></div>`;
  } else {
    const warmup=/warmup|热身/i.test(b.title+s.board_url);
    let status=b.state==='pending'?'尚未开始':b.state==='finished'?'比赛已结束':b.frozen?'已封榜':'比赛进行中';
    const freezeHours=((b.freeze_at-b.start)/3600).toFixed(2).replace(/\.?0+$/,'');
    $('contestBanner').innerHTML=`<div><div class="contest-head"><h2>${esc(b.title)}</h2><span class="status-badge ${b.frozen?'frozen':''}">${status}${b.frozen&&b.state==='finished'?' · 封榜保留':''}</span>${warmup?'<span class="status-badge warmup">热身赛预览</span>':''}</div><div class="contest-meta"><span>${date(b.start)}（北京时间）</span><span>赛程 ${minute((b.end-b.start)/3600)} 小时</span><span>${b.revealed?'已揭榜':`开赛 ${freezeHours}h 后封榜`}</span><span>${b.problems.length || b.problem_total?`${b.problem_total??b.problems.length} 道题目${b.problem_reveal?` · 已揭晓 ${b.problems.length} 题`:''}`:'题目待公布'}</span></div></div><div class="contest-right"><div class="contest-clock"><strong id="contestClock"></strong><small id="clockLabel"></small></div>${b.frozen&&b.state==='finished'?'<button class="video-toggle" data-action="reveal">揭榜</button>':''}<button class="video-toggle ${videoOpen()?'active':''}" data-action="video">${videoOpen()?'收起':'▹'} 直播 / 视频</button></div>`;
    updateClock();
  }
  $('sourceLink').href=s.board_url || 'https://board.xcpcio.com/';
  renderVideo();
}
function updateClock() {
  const b=board();if(!b || !$('contestClock'))return;
  const now=S.online?S.data.server_time+(Date.now()/1000-S.receivedAt):Date.now()/1000;
  let label='已进行',sec=Math.min(now,b.end)-b.start;
  if(now<b.start){label='距离开赛';sec=b.start-now;}
  else if(now>=b.end){label='完整赛程';sec=b.end-b.start;}
  $('contestClock').textContent=clock(sec);$('clockLabel').textContent=label;
}
function renderMedalPrediction() {
  const panel=$('medalPrediction'),b=board(),s=station();
  if(!panel)return;
  const p=globalThis.XCPCMedalPredictions?.[b?.source];
  if(!p||!b||p.station!==s?.id||p.start!==b.start) {
    panel.hidden=true;panel.replaceChildren();delete panel.dataset.prediction;return;
  }
  panel.hidden=false;
  const updates=p.updates||[],latest=updates[updates.length-1]||p;
  const results=p.results||[],actual=results[results.length-1];
  const archived=S.data.server_time>=b.end;
  const signature=JSON.stringify([b.source,latest.as_of,updates.length,archived,results]);
  if(panel.dataset.prediction===signature)return;
  const sameSource=panel.dataset.source===b.source;
  if(!sameSource)panel.open=false;
  panel.dataset.source=b.source;panel.dataset.prediction=signature;
  const names={gold:'金',silver:'银',bronze:'铜'};
  const stamp=sec=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(sec*1000));
  const conclusion=(lines,approximate=true)=>lines.map(line=>`${names[line.medal]} ${line.solved} 题 / ${approximate?'约 ':''}${line.penalty} 分`).join('；');
  const shown=actual||latest,time=new Date(shown.as_of*1000);
  const history=updates.map((update,index)=>`<section class="prediction-update"><h3>更新 ${index+1} · ${esc(update.title||'校准')}<time datetime="${new Date(update.as_of*1000).toISOString()}">${esc(stamp(update.as_of))}</time></h3><p class="prediction-basis">开赛约 ${update.elapsed_minutes} 分钟。${esc(update.basis)}</p><p class="prediction-basis">${esc(update.calibration)}</p><p class="prediction-change">更新结论：${esc(conclusion(update.lines))}。</p>${update.comparison?`<p class="prediction-basis">较上一版：${esc(update.comparison)}</p>`:''}<p class="prediction-basis">${esc(update.caveat)}</p></section>`).join('');
  const actualHistory=results.map((result,index)=>`<section class="prediction-update result-update"><h3>实际更新 ${index+1} · ${esc(result.title)}<time datetime="${new Date(result.as_of*1000).toISOString()}">${esc(stamp(result.as_of))}</time></h3><p class="prediction-basis">${esc(result.basis)}</p><p class="prediction-change">${result.status==='final'?'解榜结果':'当前已知线'}：${esc(conclusion(result.lines,false))}。</p><p class="prediction-basis">${esc(result.caveat)}</p></section>`).join('');
  const forecastDisclaimer=`GPT 预测 · 非官方。${actual?'以下保留赛中预测及历次依据。':'预测终榜正式队伍的获奖边界，罚时单位为分钟，同题数下仍需比较罚时。'+(archived?'这是比赛进行时留下的预测，实际结果请以官方终榜为准。':'这是固定时点的预测，页面刷新不会重新预测。')}`;
  const table=actual?`<p class="prediction-disclaimer">${esc(actual.basis)} ${esc(actual.caveat)} 罚时单位为分钟。</p><table class="prediction-table result-table"><thead><tr><th>奖牌线</th><th>${actual.status==='final'?'解榜实际':'滚榜中 · 当前已知'}</th><th>末次 GPT 预测</th></tr></thead><tbody>${actual.lines.map(line=>{const forecast=latest.lines.find(item=>item.medal===line.medal);return `<tr><th>${names[line.medal]}线</th><td><strong>${line.solved} 题 · ${line.penalty} 分</strong></td><td>${forecast?`${forecast.solved} 题 · 约 ${forecast.penalty} 分`:'—'}</td></tr>`;}).join('')}</tbody></table>`:`<table class="prediction-table"><thead><tr><th>奖牌线</th><th>主判断</th><th>题数参考范围</th><th>同题数罚时范围</th></tr></thead><tbody>${latest.lines.map(line=>`<tr><th>${names[line.medal]}线</th><td><strong>${line.solved} 题 · 约 ${line.penalty} 分</strong></td><td>${line.solved_range[0]}–${line.solved_range[1]} 题</td><td>${line.penalty_range[0]}–${line.penalty_range[1]} 分</td></tr>`).join('')}</tbody></table>`;
  const sources=[...new Map([...p.sources,...results.flatMap(result=>result.sources||[])].map(source=>[source.url,source])).values()];
  panel.innerHTML=`<summary><span class="prediction-label">${actual?'实际奖牌线':'GPT 预测'}<small>${actual?(actual.status==='final'?'已解榜':'滚榜中'):(archived?'赛中预测存档':'终榜奖牌线')}</small></span><span class="prediction-lines">${shown.lines.map(line=>`<span><b>${names[line.medal]}</b> ${line.solved} 题<span class="prediction-divider">/</span>${actual?'':'约 '}${line.penalty} 分</span>`).join('')}</span><span class="prediction-meta"><time datetime="${time.toISOString()}">${actual?'录入 ':''}${esc(stamp(shown.as_of))}</time><span class="prediction-expand">${actual?'实绩与预测记录':'依据与范围'}</span></span></summary><div class="prediction-body">${actual?table:''}<p class="prediction-disclaimer">${forecastDisclaimer}</p>${actual?'':table}<section class="prediction-original"><h3>初版依据<time datetime="${new Date(p.as_of*1000).toISOString()}">${esc(stamp(p.as_of))}</time></h3><p class="prediction-basis">截至北京时间 ${esc(stamp(p.as_of))}，开赛约 ${p.elapsed_minutes} 分钟。${esc(p.basis)}</p><p class="prediction-change">初版结论：${esc(conclusion(p.lines))}。</p><p class="prediction-basis">${esc(p.caveat)} 参考范围表示不确定性，并非统计置信区间；题数变化时，罚时也要重新估计。</p></section>${history}${actualHistory}<div class="prediction-sources">${sources.map(source=>`<a href="${esc(source.url)}" target="_blank" rel="noreferrer">${esc(source.label)} ↗</a>`).join('')}</div></div>`;
}
function renderVideo() {
  const s=station(),panel=$('videoPanel'),items=s?.media||[];
  panel.hidden=!S.video||!items.length;
  if(!S.video){panel.replaceChildren();delete panel.dataset.playlist;return;}
  if(!items.length){panel.innerHTML='<div class="empty"><h3>这个赛站还没有配置直播或视频</h3><p>管理员可在「管理赛站」添加多个 B 站直播间或视频。</p><button data-action="settings">添加播放内容 ↗</button></div>';return;}
  const signature=JSON.stringify([s.id,items]);
  if(panel.dataset.playlist===signature && panel.querySelector('iframe'))return;
  panel.dataset.playlist=signature;
  panel.innerHTML=`<div class="video-header"><div><span class="media-kind"></span><strong id="mediaTitle"></strong></div><a id="mediaOriginal" target="_blank" rel="noreferrer">在 B 站打开 ↗</a></div><div class="media-viewport"><div class="media-track">${items.map(()=>'<div class="media-slide"></div>').join('')}</div></div><div class="media-controls"><button type="button" data-media-step="-1" aria-label="上一个直播或视频">‹</button><div class="media-swipe" tabindex="0" role="group" aria-label="左右滑动切换直播或视频"><span id="mediaCount"></span><small>${items.length>1?'左右滑动切换节目':'直播与视频 · 按需播放'}</small></div><button type="button" data-media-step="1" aria-label="下一个直播或视频">›</button></div><div class="media-playlist" aria-label="播放列表">${items.map((item,i)=>`<button type="button" data-media-index="${i}" aria-pressed="false"><span>${item.type==='live'?'直播':'视频'}</span>${esc(item.title)}</button>`).join('')}</div>`;
  let start=null;
  const swipe=panel.querySelector('.media-swipe');
  swipe.onpointerdown=e=>{start={x:e.clientX,y:e.clientY};swipe.setPointerCapture(e.pointerId);};
  swipe.onpointerup=e=>{if(start&&Math.abs(e.clientX-start.x)>45&&Math.abs(e.clientX-start.x)>Math.abs(e.clientY-start.y))selectMedia(Number(panel.dataset.index)+(e.clientX<start.x?1:-1));start=null;};
  swipe.onpointercancel=()=>{start=null;};
  panel.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();selectMedia(Number(panel.dataset.index)+(e.key==='ArrowRight'?1:-1));}};
  const selected=items.findIndex(item=>item.id===S.mediaSelected[S.active]);
  selectMedia(selected<0?0:selected);
}
function selectMedia(index) {
  const panel=$('videoPanel'),items=station()?.media||[];
  if(!items.length)return;
  index=(index+items.length)%items.length;
  const item=items[index];
  S.mediaSelected[S.active]=item.id;panel.dataset.index=index;
  // Remove the old player before creating another so background audio stops.
  for(const frame of panel.querySelectorAll('iframe'))frame.remove();
  const frame=document.createElement('iframe');frame.title=item.title;frame.src=item.embed_url;
  frame.allow='autoplay; fullscreen; picture-in-picture; encrypted-media';frame.allowFullscreen=true;
  frame.referrerPolicy='strict-origin-when-cross-origin';
  const slides=panel.querySelectorAll('.media-slide');
  slides.forEach((slide,i)=>slide.setAttribute('aria-hidden',String(i!==index)));
  slides[index].append(frame);
  panel.querySelector('.media-track').style.transform=`translateX(-${index*100}%)`;
  $('mediaTitle').textContent=item.title;$('mediaOriginal').href=item.url;
  panel.querySelector('.media-kind').textContent=item.type==='live'?'BILIBILI LIVE':'BILIBILI VIDEO';
  $('mediaCount').textContent=String(index+1).padStart(2,'0')+' / '+String(items.length).padStart(2,'0');
  panel.querySelectorAll('[data-media-index]').forEach((button,i)=>{button.classList.toggle('active',i===index);button.setAttribute('aria-pressed',String(i===index));});
  panel.querySelectorAll('[data-media-step]').forEach(button=>{button.disabled=items.length<2;});
}
function renderStatus() {
  const h=S.data?.health;
  $('syncTop').classList.toggle('offline',!S.online||!!h?.stale);
  $('syncTop').textContent=!S.online?'连接中断 · 使用缓存':h?.stale?'上游异常 · 使用缓存':h?.awaiting_publication?'等待官方发布':h?.last_success?`${timeOf(h.last_success)} 已同步`:'等待首次同步';
  const notice=$('cacheNotice');
  notice.hidden=S.online&&!h?.stale&&!board()?.frozen;
  notice.textContent=!S.online?'当前无法连接服务器，正在展示此浏览器保存的最近榜单。连接恢复后自动同步。':h?.stale?`上游暂不可用，正在展示 ${date(h.last_success)} 的完整缓存；持续自动重试。` : board()?.frozen?'封榜保护中：封榜后的提交仅显示「封榜」，不会展示隐藏结果；缓存与提交队列继续更新。':'';
  $('manageButton').innerHTML=S.token?'赛站管理 <span>↗</span>':'管理赛站 <span>↗</span>';
}
function renderViews() {
  const s=station();
  const tabs=[['all','全部队伍'],['stars','我的关注 '+stars().length],...(s?.public_groups||[]).map(g=>['pub:'+g.id,`<span class="tag">公共</span>${esc(g.name)}`]),...(S.local?.groups||[]).map(g=>['local:'+g.id,esc(g.name)])];
  $('viewTabs').innerHTML=tabs.map(([id,name])=>{const tab=`<button data-view="${esc(id)}" class="${S.view===id?'active':''}">${name}</button>`;return id==='stars'?`<span class="follow-view">${tab}<button class="follow-picker" data-action="pick-stars" aria-label="勾选导入我的关注" title="批量勾选队伍或从已有分组添加">＋ 勾选导入</button></span>`:tab;}).join('');
  const groups=board()?.groups||{};
  const rankOptions=[['all','全部排名'],...Object.entries(groups)];
  for(const g of new Set((board()?.teams||[]).flatMap(t=>t.groups)))if(!rankOptions.some(([k])=>k===g))rankOptions.push([g,g]);
  if(!rankOptions.some(([id])=>id===S.rankGroup))S.rankGroup='all';
  $('rankGroup').innerHTML=rankOptions.map(([id,name])=>`<option value="${esc(id)}" ${S.rankGroup===id?'selected':''}>${esc(name)}</option>`).join('');
  $('queueOnlyView').checked=S.queueOnly;
}
function problemCell(p,team,label) {
  let content='·',title='尚无提交';
  if(p.state==='ac') {content=`<span>${p.wrong?'+'+p.wrong:'+'}</span><small>${p.minute} min</small>`;title=`${p.first?'首杀 · ':''}${p.wrong} 次失败，${p.minute} 分钟通过`;}
  else if(p.state==='pending'||p.state==='frozen') {
    content=`<span>? ${p.pending}</span><small>${p.wrong?'-'+p.wrong+' / ':''}${p.state==='frozen'?'封榜':'待判'}</small>${p.last_submit_second!=null?`<small class="problem-time">${Math.floor(p.last_submit_second/60)} min</small>`:''}`;
    title=`${p.wrong} 次失败，${p.pending} 次待揭晓${p.last_submit_second!=null?' · 最后提交 '+clock(p.last_submit_second)+'（开赛后）':''}`;
  } else if(p.state!=='none') {content=`<span>−${p.wrong}</span>`;title=`${p.wrong} 次失败`;}
  const classes=`problem ${p.state} ${p.first?'first':''}`;
  if(!p.history_key)return `<div class="${classes}" title="${esc(title)}">${content}</div>`;
  return `<button type="button" class="${classes}" data-history="${esc(p.history_key)}" data-history-team="${esc(team.id)}" title="${esc(title)} · 点击查看提交历史" aria-label="${esc(team.name+' · '+label+' · 提交历史')}">${content}</button>`;
}
function renderTable() {
  watchCfSync();
  const b=board(),s=station(),wrap=$('tableWrap');
  const manyProblems=!!(b && b.problems.length>=10 && !b.problem_reveal?.hidden);
  wrap.classList.toggle('many-problems',manyProblems);
  wrap.closest('.workspace').classList.toggle('many-problems',manyProblems);
  $('showSeat').checked=S.showSeat;
  $('showCf').checked=S.showCf;
  $('showGroups').checked=S.showGroups;
  if(!b) {
    if(s?.preference_preview) {
      const teams=s.preference_preview.teams,rows=teams.filter(t=>inView(t)&&matches(t));
      $('teamCount').textContent=rows.length+' / '+teams.length;
      $('viewInfo').textContent=(S.view==='all'?'全部队伍':S.view==='stars'?'我的关注':currentGroup()?.name||'')+' · 等待正式赛数据';
      wrap.innerHTML=`<table><thead><tr><th class="star-col"></th><th class="note-col">群友备注</th>${S.showSeat?'<th class="seat-col">座位号</th>':''}<th class="team-col">队伍 / 学校</th>${cfHeading()}</tr></thead><tbody>${rows.map(t=>`<tr data-team="${esc(t.id)}" class="${stars().includes(t.id)?'followed':''}"><td class="star-cell"><button class="star ${stars().includes(t.id)?'on':''}" data-star="${esc(t.id)}" title="${stars().includes(t.id)?'取消关注':'加入我的关注'}" aria-label="${stars().includes(t.id)?'取消关注':'关注'} ${esc(t.name)}">${stars().includes(t.id)?'★':'☆'}</button></td><td class="note-cell"><button class="note-button ${displayNote(t)?'':'blank'}" data-note="${esc(t.id)}" title="编辑群友备注">${displayNote(t)?esc(displayNote(t)):note(t)?'姓名已隐藏':'＋ 添加备注'}</button></td>${S.showSeat?`<td class="seat-cell">${esc(t.location)}</td>`:''}<td class="team-cell"><div class="team-name">${esc(t.name)}</div><div class="team-meta"><div class="organization">${esc(t.organization)}</div>${teamGroupsButton(t)}</div></td>${cfCell(t)}</tr>`).join('')||`<tr><td colspan="${3+Number(S.showSeat)+Number(S.showCf)}"><div class="empty">没有找到匹配队伍</div></td></tr>`}</tbody></table>`;
      return;
    }
    $('teamCount').textContent='—';
    $('viewInfo').textContent='公开排名始终基于所选原榜组';
    wrap.innerHTML=`<div class="empty"><h3>${waitingForFormal()?'等待正式赛榜单':waitingForPublication()?'榜单数据待公布':s?.board_url?'榜单准备中':'等待赛站的第一声键响'}</h3><p>${waitingForPublication()?'官方尚未发布榜单数据，发布后将自动同步，无需修改榜单链接。':waitingForFormal()?'官方尚未提供可用的正式赛数据，发布后将自动同步并恢复热身赛关注与备注。':s?.board_url?'后台正在拉取数据，上游恢复后将自动加载。':'这里已为比赛留好位置。填入正式榜单后，队伍和提交会自动到场。'}</p>${S.data?.health?.error&&!waitingForFormal()&&!waitingForPublication()?`<p>${esc(S.data.health.error)}</p>`:''}${waitingForPublication()?'':'<button data-action="settings">配置榜单链接 ↗</button>'}</div>`;return;
  }
  const eligible=b.teams.filter(inRankGroup),rows=eligible.filter(t=>inView(t)&&matches(t));
  $('teamCount').textContent=rows.length+' / '+eligible.length;
  $('viewInfo').textContent=`${S.view==='all'?'全部队伍':S.view==='stars'?'我的关注':currentGroup()?.name || ''} · 排名基于${$('rankGroup').selectedOptions[0]?.textContent || '原榜'} · 罚时单位：分钟`;
  const hidden=!!b.problem_reveal?.hidden;
  const revealHint=hidden?` · 满 ${b.problem_reveal.threshold} 队通过后揭晓题号；右侧未揭晓题目仅在队内排列`:'';
  $('viewInfo').textContent+=revealHint;
  wrap.innerHTML=`<table><thead><tr><th class="star-col"></th><th class="rank-col">排名</th><th class="note-col">群友备注</th>${S.showSeat?'<th class="seat-col">座位号</th>':''}<th class="team-col">队伍 / 学校</th>${cfHeading()}<th class="solved-col">AC</th><th class="penalty-col">罚时</th>${b.problems.map(p=>`<th><span class="prob-label" style="background:${safeColor(p.color)}">${esc(p.label)}</span><small>${eligible.filter(t=>t.problems[b.problems.indexOf(p)].state==='ac').length} AC</small></th>`).join('')}${hidden?'<th class="hidden-heading">未揭晓题目<small>队内排列 · 无题号</small></th>':''}</tr></thead><tbody>${rows.map(t=>`<tr data-team="${esc(t.id)}" class="${stars().includes(t.id)?'followed':''}"><td class="star-cell"><button class="star ${stars().includes(t.id)?'on':''}" data-star="${esc(t.id)}" title="${stars().includes(t.id)?'取消关注':'加入我的关注'}" aria-label="${stars().includes(t.id)?'取消关注':'关注'} ${esc(t.name)}">${stars().includes(t.id)?'★':'☆'}</button></td><td class="rank">${rankBadge(t)}</td><td class="note-cell"><button class="note-button ${displayNote(t)?'':'blank'}" data-note="${esc(t.id)}" title="编辑群友备注">${displayNote(t)?esc(displayNote(t)):note(t)?'姓名已隐藏':'＋ 添加备注'}</button></td>${S.showSeat?`<td class="seat-cell">${esc(t.location || '—')}</td>`:''}<td class="team-cell" title="${esc(teamDetail(t))}"><div class="team-name">${esc(t.name)}${t.groups.includes('unofficial')?'<span class="unofficial">打星</span>':''}</div><div class="team-meta"><div class="organization">${esc(t.organization || t.location || t.id)}</div>${teamGroupsButton(t)}</div></td>${cfCell(t)}<td class="solved">${t.solved}</td><td class="penalty">${minute(t.penalty)}</td>${t.problems.map((p,i)=>`<td class="prob-cell">${problemCell(p,t,b.problems[i].label)}</td>`).join('')}${hidden?`<td class="hidden-cell"><div class="hidden-problems">${(t.hidden_problems||[]).map(p=>problemCell(p,t,'未揭晓题目')).join('')||'<span class="help">尚无提交</span>'}</div></td>`:''}</tr>`).join('') || `<tr><td colspan="${6+Number(S.showSeat)+Number(S.showCf)+b.problems.length+Number(hidden)}"><div class="empty"><h3>${S.query?'没有找到匹配队伍':S.view==='stars'?'还没有关注的队伍':'这个分组还没有队伍'}</h3><p>${S.query?'试试队名、学校或群友备注。':S.view==='stars'?'批量勾选队伍，或从已有分组添加到我的关注。':'在全部队伍中点 ☆，或使用「关注分组」挑选队伍。'}</p>${S.view==='stars'?'<button class="primary" data-action="pick-stars">勾选导入队伍</button>':''}</div></td></tr>`}</tbody></table>`;
}
function statusClass(status) {return status==='AC'?'ac':['FROZEN','PENDING'].includes(status)?'pending':['WA','RE','TLE','MLE','OLE','RJ','JE'].includes(status)?'wa':'neutral';}
function renderQueue(animated=false,newId='') {
  const b=board(),container=$('queue');
  if(!b){container.innerHTML='<div class="empty">等待比赛数据</div>';$('queueTotal').textContent='—';$('queueHint').textContent='最近提交 · 新提交会依次入队';return;}
  const teamMap=new Map(b.teams.map(t=>[t.id,t]));
  const latest=new Map(b.events.map(e=>[e.id,e]));
  const events=S.queue.map(e=>latest.get(e.id)||e).filter(e=>{const t=teamMap.get(e.team_id);return t&&inRankGroup(t)&&(!S.queueOnly||inView(t));}).slice(0,80);
  const oldNodes=new Map([...container.querySelectorAll('[data-event]')].map(n=>[n.dataset.event,n]));
  const positions=animated?new Map([...oldNodes].map(([id,n])=>[id,n.getBoundingClientRect().top])):new Map();
  const nodes=events.map(e=>{
    const t=teamMap.get(e.team_id),n=oldNodes.get(e.id)||document.createElement('div');n.className='queue-row';n.dataset.event=e.id;
    n.innerHTML=`<span class="q-rank">${rankBadge(t)}</span><div class="q-team"><strong title="${esc(t.name)}">${displayNote(t)?`<span class="q-note">${esc(displayNote(t))}</span>`:''}${esc(t.name)}</strong><small title="${esc(t.organization)}">${esc(t.organization || t.id)} · ${t.solved} AC · ${clock(e.second)}</small></div><span class="q-problem" title="${e.problem==='?'?'题号尚未揭晓':'题目 '+esc(e.problem)}">${esc(e.problem)}</span><span class="q-status ${statusClass(e.status)}" title="${esc(e.status)}">${e.status==='FROZEN'?'封榜':e.status==='PENDING'?'待判':esc(e.status)}</span>`;
    return n;
  });
  container.replaceChildren(...nodes);
  if(!nodes.length)container.innerHTML='<div class="empty">当前分组暂无公开提交</div>';
  if(animated&&!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    for(const n of nodes) {
      if(n.dataset.event===newId) {n.animate([{opacity:0,transform:'translateY(-15px)',background:'#e5f2dc'},{opacity:1,transform:'translateY(0)',background:'#f1f8e9'},{background:'transparent'}],{duration:950,easing:'ease-out'});}
      else if(positions.has(n.dataset.event)) { const dy=positions.get(n.dataset.event)-n.getBoundingClientRect().top;if(dy)n.animate([{transform:`translateY(${dy}px)`},{transform:'translateY(0)'}],{duration:420,easing:'cubic-bezier(.2,.7,.2,1)'}); }
    }
  }
  $('queueTotal').textContent=b.total_runs.toLocaleString()+' 次提交';
  $('queueHint').textContent=S.paused?`动画已暂停${S.backlog.length?' · '+S.backlog.length+' 条等待入队':''}`:S.backlog.length?`${S.backlog.length} 条正在依次入队`:'最近提交 · 新提交会依次入队';
  $('queuePause').textContent=S.paused?'▷':'Ⅱ';$('queuePause').setAttribute('aria-label',S.paused?'恢复队列动画':'暂停队列动画');
}
function drainQueue() {
  clearTimeout(animationTimer);
  if(S.paused||!S.backlog.length)return;
  const event=S.backlog.shift();S.queue=S.queue.filter(e=>e.id!==event.id);S.queue.unshift(event);S.queue=S.queue.slice(0,800);
  renderQueue(true,event.id);animationTimer=setTimeout(drainQueue,S.backlog.length>50?180:650);
}
function openModal(title,eyebrow,html) { submissionHistory=null;$('modal').classList.remove('submission-modal');$('modalBody').onclick=null;$('modalTitle').textContent=title;$('modalEyebrow').textContent=eyebrow;$('modalBody').innerHTML=html;if(!$('modal').open)$('modal').showModal(); }
function closeModal() { $('modal').close(); }
const verdictNames={AC:'Accepted',WA:'Wrong Answer',TLE:'Time Limit Exceeded',MLE:'Memory Limit Exceeded',OLE:'Output Limit Exceeded',RE:'Runtime Error',CE:'Compilation Error',PE:'Presentation Error',RJ:'Rejected',JE:'Judgement Failed',FROZEN:'封榜 · Frozen',PENDING:'待判 · Pending'};
async function showSubmissions(teamId,historyKey) {
  const team=board()?.teams.find(t=>t.id===teamId);if(!team)return;
  const index=team.problems.findIndex(p=>p.history_key===historyKey),label=index<0?'未揭晓题目':board().problems[index].label;
  openModal(team.name+' - '+label,'SUBMISSION HISTORY','<div class="loading" role="status">正在读取提交历史…</div>');
  $('modal').classList.add('submission-modal');
  const context={sid:S.active,source:S.source,teamId,historyKey,page:0,data:null,busy:false};submissionHistory=context;
  $('modalBody').onclick=e=>{
    if(e.target.closest('[data-history-refresh]'))loadSubmissions(context);
    const page=e.target.closest('[data-history-page]');if(page&&context.data){context.page=Number(page.dataset.historyPage);renderSubmissions(context);}
  };
  await loadSubmissions(context);
}
async function loadSubmissions(context) {
  if(context.busy||submissionHistory!==context)return;
  context.busy=true;
  const refreshButton=$('modalBody').querySelector('[data-history-refresh]');if(refreshButton)refreshButton.disabled=true;
  try {
    const query=new URLSearchParams({source:context.source,team:context.teamId,problem:context.historyKey});
    const data=await api(`/api/contests/${encodeURIComponent(context.sid)}/submissions?${query}`);
    if(submissionHistory!==context||!$('modal').open)return;
    if(S.active!==context.sid||S.source!==context.source)throw Error('榜单已切换，请重新打开提交历史');
    context.data=data;renderSubmissions(context);
  } catch(error) {
    if(submissionHistory===context&&$('modal').open)$('modalBody').innerHTML=`<div class="empty"><p>${esc(error.message)}</p><button data-history-refresh>重新加载</button></div>`;
  } finally {context.busy=false;if(submissionHistory===context){const button=$('modalBody').querySelector('[data-history-refresh]');if(button)button.disabled=false;}}
}
function renderSubmissions(context) {
  const d=context.data,pageSize=10,pages=Math.max(1,Math.ceil(d.submissions.length/pageSize));
  context.page=Math.max(0,Math.min(context.page,pages-1));
  const offset=context.page*pageSize,rows=d.submissions.slice(offset,offset+pageSize),label=d.problem.label==='?'?'未揭晓题目':d.problem.label;
  $('modalTitle').textContent=d.team.name+' - '+label;
  $('modalBody').innerHTML=`<div class="history-summary"><div><strong>${esc(d.team.organization||d.team.id)}</strong><span>共 ${d.total} 次提交 · 按提交时间倒序</span></div><button data-history-refresh>刷新记录</button></div>${d.frozen?'<div class="history-notice">封榜后的记录仅显示封榜状态，结果将在揭榜后显示。</div>':''}<div class="history-table-wrap"><table class="history-table"><thead><tr><th>题目</th><th>学校</th><th>队伍</th><th>状态</th><th>语言</th><th>提交时间</th></tr></thead><tbody>${rows.map(e=>`<tr><td><span class="prob-label" style="background:${safeColor(d.problem.color)}">${esc(d.problem.label)}</span></td><td>${esc(d.team.organization||'—')}</td><td>${esc(d.team.name)}</td><td><span class="history-verdict ${statusClass(e.status)}">${esc(verdictNames[e.status]||e.status)}</span></td><td>${esc(e.language||'—')}</td><td class="history-time" title="北京时间 ${esc(new Date((d.start+e.second)*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}))}">${clock(e.second)}</td></tr>`).join('')||'<tr><td colspan="6"><div class="empty">这道题尚无提交</div></td></tr>'}</tbody></table></div><div class="history-footer"><span>${d.total?`${offset+1}–${Math.min(offset+pageSize,d.total)} / ${d.total} 条`:'0 条提交'}<small>提交时间为开赛后时长（时:分:秒）</small></span><div class="history-pages"><button data-history-page="${context.page-1}" ${context.page===0?'disabled':''} aria-label="上一页提交">‹</button><span>${context.page+1} / ${pages}</span><button data-history-page="${context.page+1}" ${context.page===pages-1?'disabled':''} aria-label="下一页提交">›</button></div></div>`;
}
function errorMessage(error) { const field=$('formError');if(field)field.textContent=error.message;else toast(error.message); }
async function adminSave(data,sid=S.active) {
  const result=await api('/api/admin/contests/'+sid,data,true);
  if(sid===S.active && S.data) S.data.station=result;
  await refreshCatalog();return result;
}
function revealBoard(sid=S.active,source=S.source) {
  if(sid!==S.active || source!==S.source){toast('榜单已切换，请重新打开揭榜');return;}
  if(!S.token){login(()=>revealBoard(sid,source));return;}
  openModal('揭榜','FINAL RESULTS',`<p class="help">显示「${esc(board()?.title || station().title)}」上游已公开的赛后结果，对所有访客生效。请在官方结果公布后操作。</p><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button type="button" class="primary" id="confirmReveal">揭榜，显示最终结果</button></div>`);
  $('confirmReveal').onclick=async e=>{
    const button=e.currentTarget;button.disabled=true;
    try {
      if(sid!==S.active || source!==S.source)throw Error('榜单已切换，请重新打开揭榜');
      await adminSave({source,reveal:true},sid);await refresh();closeModal();toast('已揭榜，正在展示上游已公开的结果');
    } catch(error){errorMessage(error);} finally{button.disabled=false;}
  };
}
function login(after=settings) {
  if(S.token){after();return;}
  openModal('进入赛站管理','ADMIN ACCESS',`<form id="loginForm" class="form-stack"><div class="help">使用服务器上的管理密钥，配置所有访客可见的榜单、直播或视频、公共分组和备注。</div><label class="field">管理密钥<input type="password" id="adminToken" autocomplete="current-password" required autofocus></label><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button class="primary" type="submit">进入管理</button></div></form>`);
  $('loginForm').onsubmit=async e=>{e.preventDefault();S.token=$('adminToken').value.trim();try{await api('/api/admin/session',null,true);save(sessionStore,'xcpc-admin',S.token);after();renderStatus();renderTable();}catch(error){errorMessage(error);}};
}
function settings(newStation=false) {
  if(!S.token){login(()=>settings(newStation));return;}
  const s=newStation?{id:'',title:'',board_url:'',room:'',freeze_after:4,reveal:false}:station();
  openModal(newStation?'添加一个新赛站':'赛站设置','CONTEST SETTINGS',`<form id="settingsForm" class="form-stack"><div class="form-row">${newStation?'<label class="field">赛站 ID<input id="settingId" placeholder="例如 hangzhou-2027" pattern="[a-z0-9][a-z0-9-]{0,39}" required></label>':''}<label class="field">赛站名称<input id="settingTitle" value="${esc(s.title)}" required maxlength="80" placeholder="例如 ICPC 杭州"></label></div><label class="field">赛事分类<select id="settingContestType"><option value="auto" ${(s.contest_type_mode||'auto')==='auto'?'selected':''}>自动：根据榜单链接分类</option><option value="regional" ${s.contest_type_mode==='regional'?'selected':''}>区域赛</option><option value="provincial" ${s.contest_type_mode==='provincial'?'selected':''}>省赛</option></select><small>区域赛和省赛分别列出，顶部搜索可查找全部赛事。</small></label><label class="field">榜单链接（XCPCIO / CCPC）<input type="url" id="settingUrl" value="${esc(s.board_url)}" placeholder="https://board.xcpcio.com/icpc/51st/xian?group=official"><small>支持 board.xcpcio.com 和 rank.iccpc.cn/r/…；可随时替换链接。同一赛事从热身赛切到正式赛时，核对队伍后自动继承分组、备注和个人关注。留空表示等待公布。</small></label><div class="field"><div class="group-heading"><h3>直播 / 视频播放列表</h3><button type="button" id="addMedia">＋ 添加内容</button></div><div id="mediaEditor"></div><small>选填，最多 20 项。支持直播间号、BV/av 号或 B 站完整链接；视频分 P 可用 ?p=2。访客可左右切换并自行打开或收起。</small></div><label class="field">开赛后几小时封榜<input type="number" id="settingFreeze" value="${s.freeze_after}" min="0" max="24" step="0.25" required><small>默认 4 小时；若原榜更早封榜，则跟随原榜。封榜后仍刷新公开提交。</small></label><label class="field">赛站展示<select id="settingArchive"><option value="auto" ${(s.archive_mode||'auto')==='auto'?'selected':''}>自动：比赛结束后收入往期赛事</option><option value="current" ${s.archive_mode==='current'?'selected':''}>保留在当前赛事</option><option value="past" ${s.archive_mode==='past'?'selected':''}>收入往期赛事</option></select><small>各组内按开赛时间从近到远排列。正赛链接待发布时，可先将热身赛保留在当前赛事。</small></label><label class="check-field"><input type="checkbox" id="settingShowNames" ${s.show_member_names===true?'checked':''}><span>公开显示队员姓名<br><span class="help">默认关闭。开启后所有访客可看到 CF 绑定姓名、队伍悬浮名单，以及备注中的姓名；关闭后保留账号、rating 和群昵称，管理员编辑时仍可核对原始姓名。</span></span></label><label class="check-field"><input type="checkbox" id="settingReveal" ${s.reveal?'checked':''}><span>手动解封：显示上游已公开的最终结果<br><span class="help">官方滚榜完成后再开启；无法获取上游没有公开的数据。切换到另一榜单会重新启用封榜保护。</span></span></label><div id="formError" class="form-error"></div><div class="modal-actions">${!newStation?'<button type="button" id="addStation" class="left">＋ 新增赛站</button>':''}<button type="button" id="adminLogout">退出管理</button><button class="primary" type="submit">保存设置</button></div></form>`);
  renderMediaEditor(s.media||[]);
  $('addMedia').onclick=()=>{const draft=readMediaEditor();if(draft.length>=20){toast('每站最多 20 项');return;}draft.push({title:'',url:''});renderMediaEditor(draft);$('mediaEditor').lastElementChild.querySelector('[data-media-url]').focus();};
  $('mediaEditor').onclick=e=>{const button=e.target.closest('[data-media-edit]');if(!button)return;const draft=readMediaEditor(),index=Number(button.dataset.index);if(button.dataset.mediaEdit==='delete')draft.splice(index,1);else{const next=index+Number(button.dataset.mediaEdit);[draft[index],draft[next]]=[draft[next],draft[index]];}renderMediaEditor(draft);};
  if($('addStation'))$('addStation').onclick=()=>settings(true);
  $('adminLogout').onclick=()=>{S.token='';try{sessionStore?.removeItem('xcpc-admin');}catch{}closeModal();renderStatus();toast('已退出管理');};
  $('settingsForm').onsubmit=async e=>{
    e.preventDefault();const button=e.submitter;button.disabled=true;
    try {const sid=newStation?$('settingId').value.trim():S.active;await adminSave({title:$('settingTitle').value,board_url:$('settingUrl').value,contest_type:$('settingContestType').value,archive_mode:$('settingArchive').value,media:readMediaEditor(),freeze_after:Number($('settingFreeze').value),reveal:$('settingReveal').checked,show_member_names:$('settingShowNames').checked},sid);closeModal();toast('已保存，后台开始同步数据');if(sid!==S.active)await switchStation(sid);else await refresh();}
    catch(error){errorMessage(error);}finally{button.disabled=false;}
  };
}
function readMediaEditor() {
  return [...$('mediaEditor').querySelectorAll('.media-edit-row')].map(row=>({title:row.querySelector('[data-media-title]').value,url:row.querySelector('[data-media-url]').value}));
}
function renderMediaEditor(items) {
  $('mediaEditor').innerHTML=items.map((item,i)=>`<div class="media-edit-row"><div class="media-edit-fields"><input data-media-title aria-label="节目 ${i+1} 名称" maxlength="100" placeholder="节目名称（可选）" value="${esc(item.title)}"><input data-media-url aria-label="节目 ${i+1} 链接" placeholder="直播间号 / BV号 / B站链接" value="${esc(item.url)}" required></div><div class="media-edit-actions"><button type="button" data-media-edit="-1" data-index="${i}" ${i===0?'disabled':''} aria-label="上移节目 ${i+1}">↑</button><button type="button" data-media-edit="1" data-index="${i}" ${i===items.length-1?'disabled':''} aria-label="下移节目 ${i+1}">↓</button><button type="button" data-media-edit="delete" data-index="${i}" aria-label="删除节目 ${i+1}">×</button></div></div>`).join('')||'<p class="help">尚未添加播放内容。</p>';
}
function editNote(tid) {
  const team=roster().find(t=>t.id===tid);if(!team)return;
  const sid=S.active,source=preferenceSource();
  openModal('给群友留个名字','TEAM NOTE',`<form id="noteForm" class="form-stack"><div class="help">${esc(team.organization)} · ${esc(team.name)} · ${esc(team.id)}</div><label class="field">群员名称 / 备注<input id="noteValue" maxlength="100" value="${esc(S.token?note(team):displayNote(team))}" placeholder="例如 小明 / 群昵称" autofocus></label><label class="field">生效范围<select id="noteScope"><option value="local">仅当前浏览器</option>${S.token?'<option value="public">公共备注（所有访客）</option>':''}</select></label><div class="help">个人备注优先显示；清空个人备注后恢复公共备注。</div><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button class="primary" type="submit">保存备注</button></div></form>`);
  if(S.token && !S.local.notes[tid])$('noteScope').value='public';
  $('noteForm').onsubmit=async e=>{e.preventDefault();try{if(S.active!==sid||preferenceSource()!==source)throw Error('榜单已切换，请重新打开备注');const value=$('noteValue').value.trim();if($('noteScope').value==='public'){const notes={...station().notes};if(value)notes[tid]=value;else delete notes[tid];await adminSave({source,notes},sid);delete S.local.notes[tid];}else{if(value)S.local.notes[tid]=value;else delete S.local.notes[tid];}persist();closeModal();renderTable();renderQueue();toast('备注已保存');}catch(error){errorMessage(error);}};
}
function editTeamGroups(tid, draft=null) {
  const team=roster().find(t=>t.id===tid);if(!team||!S.local)return;
  const sid=S.active,source=preferenceSource();
  if(draft&&(draft.sid!==sid||draft.source!==source)){toast('榜单已切换，请重新打开队伍分组');return;}
  const local=S.local.groups||[],pub=station().public_groups||[];
  const initial={local:new Set(local.filter(g=>g.teams.includes(tid)).map(g=>g.id)),public:new Set(pub.filter(g=>g.teams.includes(tid)).map(g=>g.id))};
  const selected={local:new Set(initial.local),public:new Set(initial.public)};
  if(draft){for(const id of draft.add)if(local.some(g=>g.id===id))selected.local.add(id);for(const id of draft.remove)selected.local.delete(id);}
  const changes=scope=>({add:[...selected[scope]].filter(id=>!initial[scope].has(id)),remove:[...initial[scope]].filter(id=>!selected[scope].has(id))});
  const item=(group,scope)=>`<label class="pick-row team-membership-row"><input type="checkbox" data-team-membership="${esc(group.id)}" data-scope="${scope}" ${selected[scope].has(group.id)?'checked':''} ${scope==='public'&&!S.token?'disabled':''}><span>${esc(group.name)}<small>${group.teams.length} 支队伍</small></span></label>`;
  openModal('管理队伍分组','TEAM GROUPS',`<form id="teamGroupsForm" class="form-stack"><div class="team-membership-summary"><strong>${esc(team.name)}</strong><span>${esc(team.organization)} · ${esc(team.id)}</span></div><p class="help">可同时选择多个分组，取消勾选可移出分组。点击保存后生效。</p><section><div class="group-heading"><h3>个人分组 · 当前浏览器</h3></div><div class="team-membership-list">${local.map(g=>item(g,'local')).join('')||'<p class="help">还没有个人分组，可在榜单上方的「关注分组」中创建。</p>'}</div></section><section><div class="group-heading"><h3>公共分组 · 所有访客</h3>${!S.token?'<button type="button" id="teamGroupsLogin">管理员登录</button>':''}</div>${!S.token?'<p class="help">登录管理员后可修改公共分组。</p>':''}<div class="team-membership-list">${pub.map(g=>item(g,'public')).join('')||'<p class="help">还没有公共分组。</p>'}</div></section><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button type="submit" class="primary">保存分组</button></div></form>`);
  $('teamGroupsForm').onchange=e=>{
    const input=e.target,scope=input.dataset.scope,id=input.dataset.teamMembership;
    if(!id||!selected[scope]||(scope==='public'&&!S.token))return;
    input.checked?selected[scope].add(id):selected[scope].delete(id);
  };
  if($('teamGroupsLogin'))$('teamGroupsLogin').onclick=()=>{
    const pending={sid,source,...changes('local')};
    login(()=>editTeamGroups(tid,pending));
  };
  $('teamGroupsForm').onsubmit=async e=>{
    e.preventDefault();const button=e.submitter;button.disabled=true;
    let publicSaved=false;
    try {
      if(S.active!==sid||preferenceSource()!==source)throw Error('榜单已切换，请重新打开队伍分组');
      const personal=changes('local'),shared=changes('public');
      const validateLocal=()=>{if([...personal.add,...personal.remove].some(id=>!S.local.groups.some(g=>g.id===id)))throw Error('个人分组已变更，请重新打开队伍分组');};
      validateLocal();
      if(shared.add.length||shared.remove.length){
        if(!S.token)throw Error('请先登录管理员再修改公共分组');
        await adminSave({source,team_groups:{team:tid,...shared}},sid);publicSaved=true;
      }
      if(personal.add.length||personal.remove.length){
        if(S.active!==sid||preferenceSource()!==source)throw Error('榜单已切换，请重新打开队伍分组');
        validateLocal();
        const groups=S.local.groups.map(g=>personal.remove.includes(g.id)?{...g,teams:g.teams.filter(t=>t!==tid)}:personal.add.includes(g.id)&&!g.teams.includes(tid)?{...g,teams:[...g.teams,tid]}:g);
        const next={...S.local,groups,view:S.view,rankGroup:S.rankGroup,queueOnly:S.queueOnly};
        XCPCPreferences.save(localStore,station(),next);S.local=next;
      }
      closeModal();renderViews();renderTable();renderQueue();toast('队伍分组已保存');
    }catch(error){errorMessage(new Error((publicSaved?'公共分组已保存；':'')+error.message));}finally{button.disabled=false;}
  };
}
function groups() {
  if(!roster().length||!S.local){toast('名单加载后可创建关注分组');return;}
  const pub=station().public_groups||[],local=S.local.groups||[];
  const item=(g,scope)=>`<div class="group-item"><strong>${esc(g.name)}</strong><small>${g.teams.length} 支队伍${scope==='public'&&station().default_group===g.id?' · 公共默认':''}</small><button data-group-edit="${esc(g.id)}" data-scope="${scope}">编辑</button><button data-group-delete="${esc(g.id)}" data-scope="${scope}" class="danger">删除</button></div>`;
  openModal('把熟悉的队伍聚在一起','FOLLOW YOUR TEAMS',`<div class="help">个人分组只保存在当前浏览器；公共分组由管理员维护，所有访客都能选择。</div><div class="group-heading"><h3>我的分组 · 当前浏览器</h3><button data-group-add="local">＋ 新建分组</button></div><div class="group-list">${local.map(g=>item(g,'local')).join('')||'<p class="help">还没有个人分组。也可以直接在榜单点 ☆ 使用「我的关注」。</p>'}</div><div class="group-heading"><h3>公共视图 · 所有人可见</h3><button data-group-add="public">${S.token?'＋ 新建公共分组':'管理员登录'}</button></div><div class="group-list">${pub.map(g=>`<div class="group-item"><strong>${esc(g.name)}</strong><small>${g.teams.length} 支队伍${station().default_group===g.id?' · 默认视图':''}</small><button data-group-view="${esc(g.id)}">查看</button>${S.token?`<button data-group-edit="${esc(g.id)}" data-scope="public">编辑</button><button data-group-delete="${esc(g.id)}" data-scope="public" class="danger">删除</button>`:''}</div>`).join('')||'<p class="help">暂时没有公共分组。</p>'}</div>${S.token?'<div class="modal-actions"><button id="importPublic">导入往期公共分组与备注</button><button id="resetPublicDefault">恢复全部队伍为公共默认视图</button></div>':''}`);
  $('modalBody').onclick=async e=>{
    const el=e.target.closest('button');if(!el)return;
    if(el.dataset.groupAdd){if(el.dataset.groupAdd==='public'&&!S.token){login(()=>editGroup('public'));return;}editGroup(el.dataset.groupAdd);}
    if(el.dataset.groupEdit)editGroup(el.dataset.scope,el.dataset.groupEdit);
    if(el.dataset.groupView){S.view='pub:'+el.dataset.groupView;persist();closeModal();renderViews();renderTable();renderQueue();}
    if(el.dataset.groupDelete)deleteGroup(el.dataset.scope,el.dataset.groupDelete);
    if(el.id==='importPublic')importPublic();
    if(el.id==='resetPublicDefault'){try{await adminSave({source:preferenceSource(),default_group:'all'});groups();toast('公共默认视图已恢复为全部队伍');}catch(error){toast(error.message);}}
  };
}
function importPublic() {
  if(!S.token){login(importPublic);return;}
  if(!roster().length)return;
  const sid=S.active,source=preferenceSource();
  const sources=S.stations.filter(s=>s.id!==sid&&s.public_groups?.length);
  const past=sources.filter(s=>s.archived), names=[...new Set(sources.flatMap(s=>s.public_groups.map(g=>g.name)))];
  if(!sources.length){toast('其他赛站还没有公共分组');return;}
  openModal('导入公共分组与备注','IMPORT PUBLIC GROUPS',`<form id="publicImportForm" class="form-stack"><label class="field">来源赛事<select id="publicImportSource">${past.length?'<option value="past">所有往期赛事 · 优先使用较新的备注</option>':''}${sources.map(s=>`<option value="${esc(s.id)}">${esc(s.title)}</option>`).join('')}</select></label><div class="field">导入分组<div class="import-group-options">${names.map((n,i)=>`<label class="check-field"><input type="checkbox" name="import-group" value="${esc(n)}" ${['群友','赛博大战'].includes(n)||names.length===1?'checked':''}>${esc(n)}</label>`).join('')}</div></div><p class="help">按唯一的同名同校队伍或完整队员名单匹配；已有分组会合并，现有备注和 CF 绑定优先保留。重名或名单不符的队伍跳过。</p><div id="publicImportPreview" class="import-preview" aria-live="polite"></div><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button type="submit" id="applyPublicImport" class="primary" disabled>确认导入</button></div></form>`);
  let sequence=0,request=null;
  const preview=async()=>{
    const form=$('publicImportForm'),seq=++sequence;
    const selected=$('publicImportSource').value==='past'?past:sources.filter(s=>s.id===$('publicImportSource').value);
    const groups=[...form.querySelectorAll('[name="import-group"]:checked')].map(n=>n.value);
    request=null;$('applyPublicImport').disabled=true;$('formError').textContent='';
    if(!groups.length){$('publicImportPreview').textContent='请选择至少一个分组';return;}
    const draft={source,sources:selected.map(s=>({id:s.id,source:preferenceSource(s)})),groups};
    $('publicImportPreview').textContent='正在匹配名单…';
    try {
      const result=await api('/api/admin/contests/'+sid+'/import',draft,true);
      if(seq!==sequence||$('publicImportForm')!==form)return;
      const plan=result.plan,r=plan.report,unique=new Set(r.matches.map(m=>m.id));request=draft;
      $('publicImportPreview').innerHTML=`<p><strong>匹配 ${unique.size} 支队伍 · 新增 ${r.notes_added} 条备注 · ${r.bindings_added} 个 CF 绑定</strong></p><p class="help">未匹配 ${r.unmatched} 条 · 重名待核对 ${r.ambiguous} 条 · 保留已有备注 ${r.conflicts.length} 条</p><div class="import-match-list">${r.matches.map(m=>`<div><strong>${esc(m.name)}</strong><small>${esc(m.source)} · ${esc(m.previous_name)}${m.note?' · '+esc(m.note):''}</small></div>`).join('')||'<p class="help">没有匹配队伍，将只创建所选的空分组。</p>'}</div>`;
      $('applyPublicImport').disabled=false;
    }catch(error){if(seq===sequence&&$('publicImportForm')===form){$('publicImportPreview').textContent='';errorMessage(error);}}
  };
  $('publicImportForm').onchange=preview;
  $('publicImportForm').onsubmit=async e=>{
    e.preventDefault();if(!request)return;
    const button=$('applyPublicImport');button.disabled=true;
    try {
      if(sid!==S.active||source!==preferenceSource())throw Error('榜单已切换，请重新预览导入');
      const result=await api('/api/admin/contests/'+sid+'/import',{...request,apply:true},true);
      if(sid===S.active&&S.data)S.data.station=result.station;
      await refreshCatalog();closeModal();render();toast('公共分组、备注和已核实的 CF 绑定已导入');
    }catch(error){errorMessage(error);}finally{button.disabled=false;}
  };
  preview();
}
function importStars() {
  if(!roster().length || !S.local){toast('名单加载后可导入关注');return;}
  const seen=new Set([preferenceSource()]);
  const sources=S.stations.filter(s=>{
    if(!s.board_url || seen.has(preferenceSource(s)))return false;
    seen.add(preferenceSource(s));return true;
  }).filter(s=>XCPCPreferences.load(localStore,s).stars.length);
  if(!sources.length){
    openModal('导入关注','MY TEAMS','<div class="empty">当前浏览器还没有其他赛站的个人关注。</div><div class="modal-actions"><button type="button" data-close>关闭</button></div>');
    return;
  }
  const targetId=S.active,targetSource=preferenceSource();
  openModal('导入关注','MY TEAMS',`<form id="importForm"><label class="field">来源赛站<select id="importSource">${sources.map(s=>`<option value="${esc(s.id)}">${esc(s.title)}</option>`).join('')}</select></label><p class="help" id="importStatus" role="status"></p><div class="group-picker" id="importPreview"></div><div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" data-close>取消</button><button type="submit" class="primary" id="importSave" disabled>导入关注</button></div></form>`);
  let matches=[],selected=new Set(),requestId=0,sourcePreferences=null;
  const valid=()=>S.active===targetId && preferenceSource()===targetSource && $('modal').open && !!$('importSource');
  const update=()=>{$('importSave').disabled=!selected.size;$('importSave').textContent=`导入 ${selected.size} 支队伍`;};
  const loadSource=async()=>{
    const sid=$('importSource').value,source=sources.find(s=>s.id===sid),request=++requestId;
    matches=[];sourcePreferences=null;selected.clear();update();
    $('importStatus').textContent='正在读取来源榜单…';$('importPreview').replaceChildren();$('formError').textContent='';
    try {
      let data;
      try {data=await api('/api/contests/'+sid);}
      catch(error){data=read(localStore,'xcpc-snapshot:'+sid,null);if(!data)throw error;}
      if(!valid() || request!==requestId)return;
      const sourceTeams=data.board?.teams||data.station?.preference_preview?.teams;
      if(!sourceTeams || preferenceSource(data.station)!==preferenceSource(source))throw Error('来源赛站的名单暂不可用');
      const saved=XCPCPreferences.load(localStore,data.station);
      sourcePreferences=saved;
      const result=XCPCPreferences.matchStars(saved.stars,sourceTeams,roster(),stars());
      matches=result.matches;selected=new Set(matches.map(match=>match.target.id));
      const counts=[`可导入 ${matches.length} 支`,result.alreadyFollowed?`已关注 ${result.alreadyFollowed} 支`:'',result.ambiguous?`重名跳过 ${result.ambiguous} 支`:'',result.unmatched?`未匹配 ${result.unmatched} 支`:''].filter(Boolean);
      $('importStatus').textContent=counts.join(' · ');
      $('importPreview').innerHTML=matches.map(({source,target})=>`<label class="pick-row"><input type="checkbox" data-import="${esc(target.id)}" checked><span>${esc(target.name)}<small>原：${esc(source.organization||'未知学校')} · 本场：${esc(target.organization||'未知学校')}</small></span></label>`).join('')||'<div class="empty">没有可导入的队伍</div>';
      update();
    } catch(error) {
      if(!valid() || request!==requestId)return;
      $('importStatus').textContent='';$('importPreview').innerHTML='<div class="empty">无法读取来源榜单</div>';
      $('formError').textContent=error.message;
    }
  };
  $('importSource').onchange=loadSource;
  $('importPreview').onchange=e=>{const id=e.target.dataset.import;if(!id)return;e.target.checked?selected.add(id):selected.delete(id);update();};
  $('importForm').onsubmit=e=>{
    e.preventDefault();if(!valid() || !selected.size)return;
    S.local=XCPCPreferences.importFollows(S.local,sourcePreferences,matches.filter(match=>selected.has(match.target.id)));S.view='stars';persist();closeModal();
    renderViews();renderTable();renderQueue();toast(`已导入 ${selected.size} 支队伍`);
  };
  loadSource();
}
function editGroup(scope,id='') {
  if(!roster().length || !S.local){toast('请等待名单加载后再选择队伍');return;}
  const personal=scope==='stars',sid=S.active,source=preferenceSource(),teams=roster();
  if(scope==='public'&&!S.token){login(()=>editGroup(scope,id));return;}
  $('modalBody').onclick=null;
  const list=scope==='public'?station().public_groups:S.local.groups;
  const original=list.find(g=>g.id===id),selected=new Set(original?.teams || stars());
  const sources=[{name:'我的关注',teams:stars()},...(station().public_groups||[]).map(g=>({...g,name:'公共 · '+g.name})),...S.local.groups.map(g=>({...g,name:'个人 · '+g.name}))].filter(g=>g.teams.length);
  let pickerView='all',visibleTeams=[];
  openModal(personal?'选择我的关注':original?'编辑关注分组':'新建关注分组',scope==='public'?'PUBLIC VIEW':'BROWSER ONLY',`<form id="groupForm">${personal?'<p class="help">勾选要关注的队伍，保存后可在「我的关注」查看。</p>':`<label class="field">分组名称<input id="groupName" value="${esc(original?.name||'')}" maxlength="60" placeholder="例如 群友 / 大连理工 / 老队友" required></label>`}<div class="group-heading"><h3>选择队伍</h3><span class="choice-count" id="choiceCount" aria-live="polite"></span></div>${sources.length?`<select class="picker-source" id="pickerSource" aria-label="从已有分组添加队伍"><option value="">从已有分组添加队伍…</option>${sources.map((g,i)=>`<option value="${i}">${esc(g.name)}（${g.teams.length} 队）</option>`).join('')}</select>`:''}<div class="picker-toolbar"><div class="picker-filters" role="group" aria-label="筛选可选队伍"><button type="button" data-pick-view="all">全部队伍</button>${!personal?'<button type="button" data-pick-view="stars">仅看我的关注</button>':''}<button type="button" data-pick-view="selected">仅看已选</button><button type="button" data-pick-view="unselected">仅看未选</button></div><div class="picker-actions"><button type="button" id="selectShown">全选当前列表</button><button type="button" id="clearPicked">一键全不选</button></div></div><input class="picker-search" id="pickerSearch" placeholder="搜索学校、队伍、备注…" aria-label="搜索可选队伍"><div class="group-picker" id="groupPicker"></div>${scope==='public'?`<label class="check-field" style="margin-top:14px"><input type="checkbox" id="groupDefault" ${station().default_group===id?'checked':''}>设为公共默认视图（新访客首次打开时显示）</label>`:''}<div id="formError" class="form-error"></div><div class="modal-actions"><button type="button" id="cancelGroup">${personal?'取消':'返回'}</button><button class="primary" type="submit">${personal?'保存关注':'保存分组'}</button></div></form>`);
  const updateChoice=()=>{
    $('choiceCount').textContent='已选 '+selected.size+' 支队伍';
    $('clearPicked').disabled=!selected.size;
    $('selectShown').disabled=!visibleTeams.some(t=>!selected.has(t.id));
    $('groupForm').querySelectorAll('[data-pick-view]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.pickView===pickerView)));
  };
  const picker=()=>{
    const q=$('pickerSearch').value;
    const rows=teams.filter(t=>matches(t,q)&&(pickerView==='all'||(pickerView==='stars'?stars().includes(t.id):selected.has(t.id)===(pickerView==='selected'))));
    visibleTeams=rows;updateChoice();
    const empty=q?'没有匹配队伍，试试其他队名、学校或备注。':pickerView==='stars'?'还没有关注的队伍，可先在「我的关注」勾选导入。':pickerView==='selected'?'还没有已选队伍，可切换「全部队伍」添加。':pickerView==='unselected'?'所有队伍都已选中。':'暂无可选队伍。';
    $('groupPicker').innerHTML=rows.map(t=>`<label class="pick-row"><input type="checkbox" data-pick="${esc(t.id)}" ${selected.has(t.id)?'checked':''}><span>${esc(displayNote(t)?displayNote(t)+' · ':'')}${esc(t.name)}<small>${esc(t.organization)} · ${esc(t.id)}</small></span><b>${t.solved==null?'—':t.solved+' AC'}</b></label>`).join('')||`<div class="empty">${empty}</div>`;
  };
  picker();$('pickerSearch').oninput=()=>{picker();$('groupPicker').scrollTop=0;};
  $('groupForm').querySelector('.picker-filters').onclick=e=>{const button=e.target.closest('[data-pick-view]');if(!button)return;pickerView=button.dataset.pickView;picker();$('groupPicker').scrollTop=0;};
  $('selectShown').onclick=()=>{for(const team of visibleTeams)selected.add(team.id);picker();};
  $('clearPicked').onclick=()=>{selected.clear();pickerView='all';$('pickerSearch').value='';picker();$('groupPicker').scrollTop=0;};
  if($('pickerSource'))$('pickerSource').onchange=e=>{if(e.target.value==='')return;const source=sources[Number(e.target.value)];for(const tid of source.teams)selected.add(tid);e.target.value='';pickerView='selected';$('pickerSearch').value='';picker();$('groupPicker').scrollTop=0;};
  $('groupPicker').onchange=e=>{const id=e.target.dataset.pick;if(!id)return;e.target.checked?selected.add(id):selected.delete(id);if(pickerView==='all')updateChoice();else{const top=$('groupPicker').scrollTop;picker();$('groupPicker').scrollTop=top;}};
  $('cancelGroup').onclick=personal?closeModal:groups;
  $('groupForm').onsubmit=async e=>{
    e.preventDefault();try{if(S.active!==sid || preferenceSource()!==source)throw Error('榜单已切换，请重新打开选择队伍');if(personal){S.local.stars=[...selected];S.view='stars';persist();closeModal();renderViews();renderTable();renderQueue();toast('关注已保存');return;}const g={id:id||newId(),name:$('groupName').value.trim(),teams:[...selected]};if(!g.name)throw Error('请填写分组名称');const next=list.filter(x=>x.id!==g.id).concat(g);if(scope==='public'){let def=$('groupDefault').checked?g.id:station().default_group===g.id?'all':station().default_group;await adminSave({source,public_groups:next,default_group:def},sid);S.view='pub:'+g.id;}else{S.local.groups=next;S.view='local:'+g.id;}persist();closeModal();renderViews();renderTable();renderQueue();toast('分组已保存');}catch(error){errorMessage(error);}
  };
}
function deleteGroup(scope,id) {
  const sid=S.active,source=preferenceSource();
  const list=scope==='public'?station().public_groups:S.local.groups,g=list.find(x=>x.id===id);if(!g)return;
  $('modalBody').onclick=null;
  openModal('删除分组','REMOVE GROUP',`<p class="help">删除「${esc(g.name)}」${scope==='public'?'将对所有访客生效':''}。队伍和备注会保留。</p><div class="modal-actions"><button id="cancelDelete">取消</button><button id="confirmDelete" class="danger">删除分组</button></div>`);
  $('cancelDelete').onclick=groups;$('confirmDelete').onclick=async()=>{try{if(S.active!==sid||preferenceSource()!==source)throw Error('榜单已切换，请重新打开分组');if(scope==='public')await adminSave({source,public_groups:list.filter(x=>x.id!==id)},sid);else S.local.groups=list.filter(x=>x.id!==id);if(S.view===(scope==='public'?'pub:':'local:')+id)S.view='all';persist();groups();renderViews();renderTable();renderQueue();}catch(error){toast(error.message);}};
}
$('stationNavigation').onclick=e=>{const b=e.target.closest('[data-station]');if(b&&b.dataset.station!==S.active){closeStationJump();switchStation(b.dataset.station);}};
$('stationSearch').onfocus=openStationJump;
$('stationSearch').onclick=()=>{if($('stationOptions').hidden)openStationJump();};
$('stationSearch').oninput=()=>{stationOptionIndex=-1;openStationJump();};
$('stationSearch').onkeydown=e=>{
  if(e.isComposing)return;
  if(e.key==='Escape'){e.preventDefault();closeStationJump();return;}
  if(e.key==='Tab'){closeStationJump();return;}
  if(e.key==='ArrowDown'||e.key==='ArrowUp') {
    e.preventDefault();
    if($('stationOptions').hidden){openStationJump();return;}
    const count=stationOptionMatches.length;if(!count)return;
    stationOptionIndex=(stationOptionIndex+(e.key==='ArrowDown'?1:-1)+count)%count;highlightStationOption();
    document.getElementById('stationOption-'+stationOptionMatches[stationOptionIndex].id)?.scrollIntoView({block:'nearest'});
  }
  if(e.key==='Enter') {e.preventDefault();const selected=stationOptionMatches[stationOptionIndex];if(!$('stationOptions').hidden&&selected)jumpToStation(selected.id);}
};
$('stationOptions').onmousedown=e=>e.preventDefault();
$('stationOptions').onclick=e=>{const option=e.target.closest('[data-station-option]');if(option)jumpToStation(option.dataset.stationOption);};
$('stationJump').addEventListener('focusout',e=>{if(!$('stationJump').contains(e.relatedTarget))closeStationJump();});
$('viewTabs').onclick=e=>{const b=e.target.closest('[data-view]');if(!b)return;S.view=b.dataset.view;persist();renderViews();renderTable();renderQueue();};
$('search').oninput=e=>{S.query=e.target.value.trim();renderTable();};
$('rankGroup').onchange=e=>{S.rankGroup=e.target.value;persist();renderTable();renderQueue();};
$('showSeat').onchange=e=>{S.showSeat=e.target.checked;save(localStore,'xcpc-show-seat',S.showSeat);renderTable();};
$('showCf').onchange=e=>{S.showCf=e.target.checked;save(localStore,'xcpc-show-cf',S.showCf);renderTable();};
$('showGroups').onchange=e=>{S.showGroups=e.target.checked;save(localStore,'xcpc-show-team-groups',S.showGroups);renderTable();};
$('queueOnlyView').onchange=e=>{S.queueOnly=e.target.checked;persist();renderQueue();};
$('queuePause').onclick=()=>{S.paused=!S.paused;renderQueue();if(!S.paused)drainQueue();};
$('manageButton').onclick=()=>login();$('groupButton').onclick=groups;$('followButton').onclick=()=>editGroup('stars');$('importButton').onclick=importStars;
$('refreshButton').onclick=async()=>{await refresh();toast('已读取服务器最新缓存');};
$('closeModal').onclick=closeModal;
$('modal').onclick=e=>{if(e.target===$('modal')){const r=$('modal').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeModal();}};
$('modal').addEventListener('close',()=>{$('modalBody').onclick=null;submissionHistory=null;$('modal').classList.remove('submission-modal');});
document.addEventListener('click',e=>{
  if(!$('stationJump').contains(e.target))closeStationJump();
  if(e.target.closest('[data-close]'))closeModal();
  const action=e.target.closest('[data-action]')?.dataset.action;
  if(action==='settings')login();
  if(action==='pick-stars')editGroup('stars');
  if(action==='video')toggleVideo();
  if(action==='reveal')revealBoard();
  const media=e.target.closest('[data-media-index]');if(media)selectMedia(Number(media.dataset.mediaIndex));
  const step=e.target.closest('[data-media-step]');if(step)selectMedia(Number($('videoPanel').dataset.index)+Number(step.dataset.mediaStep));
  const star=e.target.closest('[data-star]');
  if(star&&S.local){const id=star.dataset.star;S.local.stars=stars().includes(id)?stars().filter(x=>x!==id):[...stars(),id];persist();renderViews();renderTable();if(S.queueOnly)renderQueue();}
  const n=e.target.closest('[data-note]');if(n)editNote(n.dataset.note);
  const membership=e.target.closest('[data-team-groups]');if(membership)editTeamGroups(membership.dataset.teamGroups);
  const cf=e.target.closest('[data-cf]');if(cf)editCf(cf.dataset.cf);
  const cell=e.target.closest('[data-history]');if(cell)showSubmissions(cell.dataset.historyTeam,cell.dataset.history);
});
document.addEventListener('keydown',e=>{if(e.key==='/'&&!$('modal').open&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)){e.preventDefault();$('search').focus();}});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
window.addEventListener('online',refresh);
window.addEventListener('storage',e=>{if(e.key===prefKey()){S.local=XCPCPreferences.load(localStore,station());render();}});
async function boot() {
  try { S.active=decodeURIComponent(location.hash.slice(1));await refreshCatalog();S.video=read(localStore,'xcpc-media-visibility',{})[S.active]??true;await refresh(); }
  catch(error) { $('contestBanner').innerHTML='<div class="empty">服务暂不可用，稍后将自动重试。</div>'; }
  pollTimer=setInterval(async()=>{if(document.hidden)return;try{await refreshCatalog();}catch{}await refresh();},15000);
  setInterval(updateClock,1000);
}
boot();
