'use strict';

const $ = (s, el = document) => el.querySelector(s);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons = {
 home:'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
 projects:'M3 7h18v13H3ZM3 7V4h7l2 3', tasks:'M4 4h6v16H4ZM14 4h6v10h-6Z',
 ai:'m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5ZM20 2v4m-2-2h4',
 updates:'M5 3h14v18H5ZM8 8h8M8 12h8M8 16h5', docs:'M5 3h9l5 5v13H5ZM14 3v5h5M8 12h8M8 16h5',
 team:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M16 4a4 4 0 0 1 0 8M22 21v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
 approval:'M9 12l2 2 4-4M12 3l8 4v6c0 4-8 8-8 8s-8-4-8-8V7Z', search:'m21 21-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z',
 plus:'M12 5v14M5 12h14', arrow:'M5 12h14m-5-5 5 5-5 5', chevron:'m9 5 7 7-7 7', check:'m5 12 4 4L19 6',
 clock:'M12 8v4l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z', globe:'M2 12h20M12 2a18 18 0 0 1 0 20 18 18 0 0 1 0-20ZM22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
 bell:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4', logout:'M9 4H4v16h5M9 12h12m-4-4 4 4-4 4',
 help:'M9 9a3 3 0 1 1 5 2c-2 1-2 2-2 3M12 17h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z', close:'m6 6 12 12M6 18 18 6',
 money:'M12 2v20M17 5H9a4 4 0 0 0 0 8h6a4 4 0 0 1 0 8H6', link:'m10 13 4-4M8 16l-2 2a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0M16 8l2-2a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0',
 play:'m8 4 13 8-13 8Z', edit:'m16 3 5 5-12 12-6 1 1-6ZM14 5l5 5', refresh:'M20 8a8 8 0 1 0 0 8M20 3v5h-5'
};
const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name] || icons.docs}"/></svg>`;
Object.assign(icons,{admin:icons.approval,meetings:icons.team,whiteboard:icons.edit,code:icons.tasks,tools:icons.ai,data:icons.projects});
const pages = {home:'工作台', tasks:'任务看板', meetings:'远程会议', whiteboard:'共享白板', projects:'团队项目', code:'开发协作', tools:'AIGC 工具', ai:'AI 工作室', updates:'异步日报', docs:'知识库', data:'业务数据', team:'团队空间', approvals:'审批中心',admin:'后台管理'};
if(typeof secretaryPage==='function'){
 Object.assign(pages,{home:'今日工作',company:'虚拟公司',talents:'人才市场',overview:'团队总览',hub:'更多应用'});
 Object.assign(icons,{company:icons.team,talents:icons.search,overview:icons.data,hub:icons.projects});
}
const taskStatus = {todo:'待开始', progress:'进行中', review:'待评审', done:'已完成'};
const projectStatus = {planning:'规划中', active:'进行中', review:'待验收', done:'已交付'};
const runStatus = {RUNNING:'执行中', DONE:'已完成', AWAITING_APPROVAL:'等待人工审批', FAILED:'执行失败', INTERRUPTED:'需要检查与恢复'};
const roles = {owner:'负责人', admin:'管理员', member:'成员', viewer:'只读成员'};
const priorities = {high:'高优先级', normal:'普通', low:'低优先级'};
let state = null, route = location.hash.slice(1) || 'home', search = '', taskFilter = 'all', boardProject = '', approvalFilter = 'pending', setup = false, pending = false;
let lastRefresh = null, dragId = null, pollBusy = false;
const modal = $('#modal');
modal.addEventListener('close',()=>{const input=$('#provider-key',modal);if(input)input.value='';});
const admin = () => state && ['owner','admin'].includes(state.me.role);
const writable = () => state && state.me.role !== 'viewer';
const find = (kind, id) => state[kind].find(x => x.id === id);
const member = id => find('members', id);
const memberName = id => member(id)?.name || '未分配';
const projectName = id => find('projects', id)?.client || '团队内部';
const initials = name => (name || '?').slice(-2);
const avatar = id => {const i = state.members.findIndex(m => m.id === id); return `<span class="avatar c${Math.max(0,i)%6}" title="${esc(memberName(id))}">${esc(initials(memberName(id)))}</span>`;};
const tag = (label, color='') => `<span class="tag ${color}">${esc(label)}</span>`;
const btn = (label, action, glyph='', classes='', attrs='') => `<button type="button" class="btn ${classes}" data-action="${action}" ${attrs}>${glyph?icon(glyph):''}${esc(label)}</button>`;
const empty = (message, glyph='tasks') => `<div class="empty">${icon(glyph)}${esc(message)}</div>`;
const matching = (...values) => !search || values.some(v => String(v ?? '').toLowerCase().includes(search.toLowerCase()));
const localDay = () => new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const dayKey = () => { const p = new Intl.DateTimeFormat('en', {timeZone:'Asia/Shanghai', year:'numeric', month:'2-digit', day:'2-digit'}).formatToParts(new Date()); const f = t => p.find(v=>v.type===t).value; return `${f('year')}-${f('month')}-${f('day')}`; };
const dateLabel = value => { if (!value) return '未设截止'; const days = Math.round((Date.parse(value+'T00:00:00+08:00')-Date.parse(dayKey()+'T00:00:00+08:00'))/86400000); return days === 0 ? '今天截止' : days === 1 ? '明天截止' : days < 0 ? `逾期 ${-days} 天` : new Intl.DateTimeFormat('zh-CN',{month:'numeric',day:'numeric',timeZone:'Asia/Shanghai'}).format(new Date(value+'T12:00:00+08:00')); };
const stamp = value => new Intl.DateTimeFormat('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Shanghai'}).format(new Date(value));
const ago = value => { const m = Math.max(0, Math.floor((Date.now()-new Date(value))/60000));return m<1?'刚刚':m<60?`${m} 分钟前`:m<1440?`${Math.floor(m/60)} 小时前`:stamp(value); };
const dollars = n => '$'+Number(n || 0).toLocaleString('en-US',{maximumFractionDigits:0});
const progress = p => {const tasks = state.tasks.filter(t=>t.project===p.id);return tasks.length?Math.round(tasks.filter(t=>t.status==='done').length/tasks.length*100):0;};
const progressBar = p => `<div class="project-progress"><div class="progress-label"><span>任务进度</span><span>${progress(p)}%</span></div><progress class="progress-bar" value="${progress(p)}" max="100" aria-label="项目任务完成进度">${progress(p)}%</progress></div>`;

async function api(path, options={}) {
  const company=state?.company?.id||currentCompanyId();
  const response = await fetch('/api/'+path,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-QWork-Company':company,...(state?{'X-QWork-Member':state.me.id}:{}),...(options.headers||{})}});
  const data = await response.json();
  if (!response.ok) {
    if(response.status===401 && state){resetCompanyId(true);clearIdentity();auth();}
    throw Object.assign(new Error(data.error || '请求失败'),{status:response.status});
  }
  return data;
}
const post = (path, body, method='POST') => api(path,{method,body:JSON.stringify(body)});
function toast(message) {$('#toast').textContent=message;$('#toast').classList.add('visible');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('visible'),3500);}
let refreshSequence=0;
function clearIdentity(){
  refreshSequence++;if(typeof resetSecretary==='function')resetSecretary();state=null;resetStudio();search='';modal.close();modal.innerHTML='';
}
async function refresh(render=true) {
  const seq=++refreshSequence;
  let next;
  try{next=await api('state');}
  catch(error){
    if(seq===refreshSequence&&typeof currentCompanyId==='function'&&currentCompanyId()!=='main'&&[403,404].includes(error.status))return unavailableCompany();
    throw error;
  }
  if(seq!==refreshSequence)return;
  if(next.company&&typeof currentCompanyId==='function'&&next.company.id!==currentCompanyId())return unavailableCompany();
  if(state?.me?.id!==next.me.id||state?.company?.id!==next.company?.id)clearIdentity();
  state=next;lastRefresh=new Date();if(render)shell();
}
async function boot(){
 try{
  const linked=typeof linkedCompanyId==='function'?linkedCompanyId():null;
  if(linked==='')return unavailableCompany();
  const info=await api('bootstrap');setup=info.setup;
  if(setup)return linked?unavailableCompany():auth();
  try{await refresh();}catch(e){if(e.status===401||typeof linkedCompanyId!=='function')return auth();throw e;}
 }catch(e){$('#app').innerHTML=empty(e.message);}
}

const brand = () => '<div class="brand"><span class="brandmark">q</span>QWork</div>';
const orbit = () => `<div class="orbit-art" aria-hidden="true"><div class="orbit-center">${icon('globe')}</div><div class="orbit-card one">${icon('team')}小团队，大可能</div><div class="orbit-card two">${icon('ai')}Human × AI</div></div>`;
function auth() {
  $('#app').innerHTML=`<div class="auth-screen"><aside class="auth-aside">${brand()}<div class="eyebrow">BUILT FOR SMALL TEAMS. READY FOR THE WORLD.</div><h1>在不同的地方，<br>朝同一个方向。</h1><p>连接人、项目与 AI。<br>让每一次协作，都更靠近下一次交付。</p>${orbit()}</aside><main class="auth-main"><form class="auth-form" id="auth-form"><p class="eyebrow">YOUR TEAM'S NEXT CHAPTER</p><h2>${setup?'创建你的团队工作区':'欢迎回到 QWork'}</h2><p class="subtitle">${setup?'从你开始，把团队和工作聚在一起。':'登录工作区，继续一起交付。'}</p>${setup?field({name:'name',label:'你的姓名',required:true,placeholder:'例如：林舟'}):''}${field({name:'email',label:'工作邮箱',type:'email',required:true,placeholder:'you@company.com'})}${field({name:'password',label:setup?'设置密码（至少 10 位）':'密码',type:'password',required:true,minlength:setup?10:1})}<div class="form-errors" role="alert"></div><button type="submit" class="btn primary">${setup?'创建工作区':'进入工作区'}${icon('arrow')}</button><p class="hint">${setup?'你将成为工作区负责人，随后可添加最多 6 位成员。':'项目、知识和每个人的进展，都在这里。'}<br>Powered by Quote · 为 1–7 人团队而生</p></form></main></div>`;
}
function shell(){
  if(!Object.hasOwn(pages,route)||(route==='admin'&&!admin()))route='home';
  const approvals=state.approvals.filter(a=>a.status==='pending').length+state.runs.filter(r=>r.status==='AWAITING_APPROVAL').length;
  $('#app').innerHTML=`<div class="shell"><aside class="sidebar">${brand()}${state.secretary?secretaryNav():`<div class="workspace"><span>Q</span><div><strong>AI 出海协作空间</strong><small>${state.members.length} 位成员 · Team workspace</small></div></div><div class="nav-caption">WORKSPACE</div><nav class="nav">${Object.keys(pages).filter(k=>k!=='approvals'&&(k!=='admin'||admin())).map(k=>`<a href="#${k}" class="${k===route?'active':''}">${icon(k)}<span>${pages[k]}</span>${k==='ai'&&state.runs.some(r=>r.status==='RUNNING')?'<span class="count">运行中</span>':''}</a>`).join('')}</nav>`}<div class="side-divider"></div><div class="nav secondary"><a href="#approvals" class="${route==='approvals'?'active':''}">${icon('approval')}<span>审批中心</span>${approvals?`<span class="count">${approvals}</span>`:''}</a></div><div class="side-bottom"><div class="engine-side" ${state.secretary?'hidden':''}><strong><span class="dot ${state.quote.enabled?'green':''}"></span>Quote 审批${state.quote.enabled?'已启用':'待连接'}</strong><p>让 AI 接手执行，让团队专注交付。</p><button type="button" class="text-btn" data-action="engine-help">查看连接说明 ${icon('arrow')}</button></div><div class="nav"><button type="button" class="text-btn" data-action="help">${icon('help')} 工作区使用指南</button></div><div class="profile">${avatar(state.me.id)}<div><strong>${esc(state.me.name)}</strong><small>${roles[state.me.role]}${state.me.email==='demo@qwork.local'?' · 演示账户':''}</small></div><button class="icon-btn" data-action="logout" aria-label="退出登录">${icon('logout')}</button></div></div></aside><main class="main"><header class="topbar"><div class="breadcrumb"><span class="mobile-brand">QWork</span><span>工作空间 &nbsp; / &nbsp;</span> <strong>${pages[route]}</strong></div><div class="topbar-right"><label class="searchbox">${icon('search')}<input id="search" type="search" aria-label="搜索当前页面" placeholder="搜索当前页面…" value="${esc(search)}"><kbd>⌘ K</kbd></label><a class="icon-btn" href="#approvals" aria-label="打开审批中心">${icon('bell')}${approvals?'<i class="notice-dot"></i>':''}</a><button class="icon-btn" data-action="account" aria-label="我的账户">${avatar(state.me.id)}</button></div></header><div class="content" id="content">${page()}</div></main></div>`;
  bindBoard(); bindOffice(); studioBind();
  const nav=$('nav.nav'),selected=$('nav.nav a.active');
  if(selected&&nav?.scrollWidth>nav?.clientWidth)nav.scrollLeft=selected.offsetLeft-(nav.clientWidth-selected.offsetWidth)/2;
}
function page(){
 if(state.secretary){
  if(route==='home')return secretaryPage();
  if(route==='talents')return talentPage();
  if(route==='company')return companyPage();
  if(route==='overview')return homePage();
  if(route==='hub')return secretaryHub();
 }
 return ({home:homePage,admin:adminPage,projects:projectsPage,tasks:tasksPage,ai:aiPage,updates:updatesPage,docs:docsPage,team:teamPage,approvals:approvalsPage,meetings:meetingsPage,whiteboard:whiteboardPage,code:codePage,tools:toolsPage,data:dataPage}[route])();}
function head(title,subtitle,actions='',eyebrow='YOUR TEAM, IN SYNC'){return `<div class="page-head"><div><p class="eyebrow">${eyebrow}</p><h1>${esc(title)}</h1><p class="subtitle">${esc(subtitle)}</p></div><div class="head-actions">${actions}</div></div>`;}
function panel(title,body,link='',side=''){return `<section class="panel"><div class="panel-head"><h2>${title}</h2>${link?`<a class="text-btn" href="#${link}">查看全部 ${icon('chevron')}</a>`:side}</div>${body}</section>`;}
function footer(){return `<footer class="footer"><span>${icon('globe')}QWork · 小团队，连接大世界</span><span class="sync-note">${lastRefresh?`已同步 · ${new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false}).format(lastRefresh)}`:''} · 每 ${route==='whiteboard'?'3':'15'} 秒更新</span></footer>`;}
function taskRows(tasks){return tasks.length?tasks.map(t=>`<div class="task-row"><button class="check ${t.status==='done'?'done':''}" aria-label="${t.status==='done'?'重新打开':'完成'}任务：${esc(t.title)}" data-action="toggle-task" data-id="${t.id}" ${!writable()?'disabled':''}>${t.status==='done'?icon('check'):''}</button><button class="task-main" data-action="edit-task" data-id="${t.id}"><strong>${esc(t.title)}</strong><small>${esc(projectName(t.project))}</small></button>${tag(priorities[t.priority]||'普通',t.priority==='high'?'orange':'')}<span class="due ${t.due&&t.due<=dayKey()&&t.status!=='done'?'urgent':''}">${dateLabel(t.due)}</span>${avatar(t.assignee)}</div>`).join(''):empty('这里暂时没有任务，创建第一项工作吧。');}
function homePage(){
  const tasks=state.tasks.filter(t=>matching(t.title,projectName(t.project))), activeProjects=state.projects.filter(p=>p.status!=='done');
  const open=tasks.filter(t=>t.status!=='done'), mine=open.filter(t=>t.assignee===state.me.id), today=open.filter(t=>t.due&&t.due<=dayKey());
  const filtered=taskFilter==='mine'?mine:taskFilter==='today'?today:open;
  const pendingCount=state.approvals.filter(a=>a.status==='pending').length+state.runs.filter(r=>r.status==='AWAITING_APPROVAL').length;
  const dateText=new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long',timeZone:'Asia/Shanghai'}).format(new Date());
  const stats=[['进行中的项目',activeProjects.length,'个',`${state.projects.filter(p=>p.status==='done').length} 个项目已交付`,'projects'],['我的待办任务',mine.length,'项',`${mine.filter(t=>t.due&&t.due<=dayKey()).length} 项需要今天关注`,'tasks'],['等待团队审批',pendingCount,'项','让关键决定被认真对待','approval'],['今日团队会议',state.meetings.filter(m=>new Date(new Date(m.start).getTime()+8*3600000).toISOString().slice(0,10)===dayKey()).length,'场','会前看议程 · 会后留行动项','meetings']];
  return head(`你好，${state.me.name} ☀`,'把重要的事聚在一起，和团队保持同一个节奏。',writable()?btn('写日报','new-update','edit','secondary-action')+btn('创建任务','new-task','plus','primary'):'',dateText)+`<section class="hero"><div class="hero-copy"><p class="eyebrow">SMALL TEAM. GLOBAL IMPACT.</p><h2>在不同的地方，朝同一个方向。</h2><p>日常办公、远程讨论、开发与创作，在一个工作区保持同频。</p><button class="hero-link" data-action="go-projects">看看团队正在推进什么 ${icon('arrow')}</button></div>${orbit()}</section>${officeShortcuts()}<div class="stats">${stats.map(([label,value,unit,note,glyph])=>`<div class="stat"><div class="stat-top">${label}${icon(glyph)}</div><div class="stat-value">${value}<small>${unit}</small></div><div class="stat-note">${note}</div></div>`).join('')}</div><div class="dashboard-grid"><div>${homeMeetings()}${panel('接下来，专注这些 <span>'+open.length+'</span>',`<div class="segmented">${[['all','团队待办'],['mine','分配给我'],['today','今日关注']].map(([key,label])=>`<button data-action="task-tab" data-value="${key}" class="${taskFilter===key?'active':''}">${label}</button>`).join('')}</div>${taskRows(filtered.slice(0,5))}`,'tasks')}${panel('项目进行时 <span>'+activeProjects.length+'</span>',`<div class="project-list">${activeProjects.length?activeProjects.slice(0,3).map((p,i)=>`<div class="project-row"><span class="project-icon ${['','b','c'][i%3]}">${['◈','↗','⌘'][i%3]}</span><button class="task-main project-info" data-action="view-project" data-id="${p.id}"><strong>${esc(p.client||p.title)}</strong><small>${esc(p.service||'AI 服务')} · ${esc(p.market||'全球市场')}</small></button>${progressBar(p)}${avatar(p.owner)}</div>`).join(''):empty('从第一个团队项目开始。','projects')}</div>`,'projects')}${panel('团队动态',state.activity.length?state.activity.slice(0,3).map(a=>`<div class="activity-row"><span class="dot"></span><p><strong>${esc(memberName(a.actor))}</strong> ${esc(a.message)}</p><small>${ago(a.created)}</small></div>`).join(''):empty('创建项目、任务或日报后，动态会出现在这里。'))}</div><aside class="dashboard-aside">${panel('此刻，我们在一起',`<div class="team-list">${state.members.map(m=>teamRow(m)).join('')}</div><div class="timezone-note">${icon('globe')} 本地时间 · 异步协作，也能同频</div>`,'team')}${panel('团队的今日进展',state.updates.filter(u=>u.day===dayKey()).slice(0,3).map(u=>`<div class="update-card"><div class="update-author">${avatar(u.author)}<strong>${esc(memberName(u.author))}</strong><small>${ago(u.created)}</small></div><p>${esc(u.done)}</p>${u.blockers?`<p class="blocker">需要支持 · ${esc(u.blockers)}</p>`:''}</div>`).join('')||empty('今天还没有日报。用几句话，让团队知道你的进展。','updates'),'updates')}</aside></div>${footer()}`;
}
function teamRow(m){const time=new Intl.DateTimeFormat('zh-CN',{timeZone:m.timezone,hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date());const location=m.timezone.split('/').pop().replaceAll('_',' ');return `<div class="team-row">${avatar(m.id)}<div class="team-info"><strong>${esc(m.name)}</strong><small>${esc(m.specialty)}</small></div><div class="team-time">${time}<small>${esc(location)}</small></div></div>`;}
function projectsPage(){const projects=state.projects.filter(p=>matching(p.title,p.client,p.market,p.service));return head('团队的每件事，都有清晰的下一步','组织研发、增长、运营和客户服务，连接目标与日常工作。',writable()?btn('新建项目','new-project','plus','primary'):'','TEAM PROJECTS & GOALS')+`<div class="filterbar">${tag(`${projects.length} 个团队项目`)}${tag('金额统一以 USD 记录','purple')}</div><div class="cards">${projects.map((p,i)=>`<button class="project-card" data-action="view-project" data-id="${p.id}"><div class="card-top"><span class="project-icon ${['','b','c'][i%3]}">${['◈','↗','⌘'][i%3]}</span>${tag(projectStatus[p.status],p.status==='done'?'green':'purple')}</div><div><p>${esc(p.client||'团队内部')} · ${esc(p.market||'全球市场')}</p><h2>${esc(p.title)}</h2></div><p>${esc((p.description||'补充目标与验收标准，让团队更清楚如何交付。').slice(0,100))}</p>${progressBar(p)}<div class="card-meta"><span>${dollars(p.budget)} 项目预算</span>${avatar(p.owner)}<span>${dateLabel(p.due)}</span></div></button>`).join('')}</div>${!projects.length?empty('还没有项目。创建一个，把下一步工作组织起来。','projects'):''}${footer()}`;}
function tasksPage(){const tasks=state.tasks.filter(t=>(!boardProject||t.project===boardProject)&&matching(t.title,projectName(t.project),memberName(t.assignee)));return head('让工作向前一步','明确负责人、截止日期与验收标准。拖动卡片即可更新状态。',writable()?btn('新建任务','new-task','plus','primary'):'','PLAN · BUILD · REVIEW · SHIP')+`<div class="filterbar"><select id="board-project" aria-label="按项目筛选"><option value="">所有项目</option>${state.projects.map(p=>`<option value="${p.id}" ${p.id===boardProject?'selected':''}>${esc(p.client||p.title)}</option>`).join('')}</select>${tag(`${tasks.length} 项任务`)}${!writable()?'<span class="readonly">当前为只读模式</span>':''}</div><div class="board">${Object.entries(taskStatus).map(([key,label])=>`<section class="column" data-status="${key}" aria-label="${label}"><div class="column-head"><i class="dot ${key==='done'?'green':''}"></i>${label}<span>${tasks.filter(t=>t.status===key).length}</span>${writable()?`<button class="icon-btn" data-action="new-task" data-status="${key}" aria-label="添加${label}任务">${icon('plus')}</button>`:''}</div>${tasks.filter(t=>t.status===key).map(t=>`<article class="kanban-card" draggable="${writable()}" data-id="${t.id}"><div>${tag(priorities[t.priority],t.priority==='high'?'orange':t.priority==='low'?'':'purple')}</div><button class="task-main" data-action="edit-task" data-id="${t.id}"><h3>${esc(t.title)}</h3></button><p>${esc(projectName(t.project))}</p><div class="card-meta"><span class="due ${t.due&&t.due<=dayKey()&&t.status!=='done'?'urgent':''}">${dateLabel(t.due)}</span>${avatar(t.assignee)}</div></article>`).join('')}</section>`).join('')}</div>${footer()}`;}
function updatesPage(){const updates=state.updates.filter(u=>matching(u.done,u.next,u.blockers,memberName(u.author)));const today=state.updates.filter(u=>u.day===dayKey());return head('不必同时在线，也能彼此看见','记录进展、下一步和需要的支持，让信息跨过时区。',writable()?btn('写一份日报','new-update','plus','primary'):'','ASYNC, NOT ALONE')+`<div class="two-columns"><div>${updates.map(u=>`<article class="article"><div class="update-author">${avatar(u.author)}<strong>${esc(memberName(u.author))}</strong>${tag(u.day)}${u.author===state.me.id&&writable()?`<button class="text-btn" data-action="edit-update" data-id="${u.id}">编辑</button>`:''}</div><div class="article-label">✓ 已完成</div><p>${esc(u.done)}</p>${u.next?`<div class="article-label">↗ 接下来</div><p>${esc(u.next)}</p>`:''}${u.blockers?`<div class="article-label">需要团队支持</div><p class="blocker">${esc(u.blockers)}</p>`:''}</article>`).join('')||empty('用第一份日报开始，让队友了解你的进展。','updates')}</div><aside>${panel('今天，团队的节奏',`<div class="team-list">${state.members.map(m=>`<div class="team-row">${avatar(m.id)}<div class="team-info"><strong>${esc(m.name)}</strong><small>${esc(m.specialty)}</small></div>${tag(today.some(u=>u.author===m.id)?'已同步':'待同步',today.some(u=>u.author===m.id)?'green':'')}</div>`).join('')}</div>`)}<p class="hint">日报按北京时间归档。推荐各自下班前更新；远程协作的目标是信息透明。</p></aside></div>${footer()}`;}
function docsPage(){const docs=state.docs.filter(d=>matching(d.title,d.content,d.category));return head('把经验，变成团队的共同资产','沉淀 SOP、交付标准和项目上下文，让知识持续复用。',writable()?btn('新建文档','new-doc','plus','primary'):'','A SECOND BRAIN, FOR THE WHOLE TEAM')+`<div class="cards">${docs.map(d=>`<button class="doc-card" data-action="view-doc" data-id="${d.id}">${icon('docs')}<div>${tag(d.category||'团队知识','purple')}</div><h2>${esc(d.title)}</h2><p>${esc(d.content||'尚未填写正文')}</p><small>${esc(memberName(d.author))} · 更新于 ${stamp(d.updated||d.created)}</small></button>`).join('')}</div>${!docs.length?empty('创建第一份文档，留下值得复用的经验。','docs'):''}${footer()}`;}
function teamPage(){return head('小团队，一起做更大的事','每个人都有自己的时区，也都有清晰的责任。',admin()?btn(state.company?.isolated?'邀请成员':'添加成员',state.company?.isolated?'co-invite':'new-member','plus','primary',state.members.length>=7?'disabled':''):'','PEOPLE MAKE IT HAPPEN')+`<div class="filterbar">${tag(`${state.members.length} / 7 位成员`)}${tag('负责人 · 管理员 · 成员 · 只读','purple')}</div><div class="cards">${state.members.filter(m=>matching(m.name,m.specialty,m.email)).map(m=>`<article class="member-card">${avatar(m.id)}<h2>${esc(m.name)} ${m.id===state.me.id?tag('我','purple'):''}</h2><p>${esc(m.specialty)}</p>${tag(roles[m.role])}<div class="member-detail"><span>${esc(m.email)}</span></div><div class="member-detail"><span>${esc(m.timezone)}</span><span>${new Intl.DateTimeFormat('zh-CN',{timeZone:m.timezone,hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date())}</span></div><div class="member-detail"><span>未完成任务</span><strong>${state.tasks.filter(t=>t.assignee===m.id&&t.status!=='done').length} 项</strong></div></article>`).join('')}</div><p class="hint">本地时间来自成员设置的 IANA 时区。添加成员会创建真实登录账户；最多支持 7 位成员。</p>${footer()}`;}
function approvalsPage(){const list=state.approvals.filter(a=>(approvalFilter==='all'||a.status==='pending')&&matching(a.title,a.description));return head('重要的决定，一起把关','对外发布、额外预算和关键交付，在这里留下清晰的决定。',writable()?btn('发起审批','new-approval','plus','primary'):'','HUMAN JUDGMENT, BUILT IN')+`<div class="filterbar"><button class="pill ${approvalFilter==='pending'?'active':''}" data-action="approval-tab" data-value="pending">待处理</button><button class="pill ${approvalFilter==='all'?'active':''}" data-action="approval-tab" data-value="all">全部审批</button>${!admin()?'<span class="hint">由负责人或管理员处理审批</span>':''}</div>${state.runs.filter(r=>r.status==='AWAITING_APPROVAL').map(r=>`<article class="approval-card"><div class="card-top"><h2>Quote AI 执行审批</h2>${tag('等待人工审批','orange')}</div><p>${esc(r.result?.approval?.question||r.goal)}</p><div class="approval-bottom"><span>${esc(projectName(r.project))}</span><button class="btn small" data-action="view-run" data-id="${r.id}">查看执行与审批</button></div></article>`).join('')}${list.map(a=>`<article class="approval-card"><div class="card-top"><h2>${esc(a.title)}</h2>${tag(a.status==='pending'?'待审批':a.status==='approved'?'已通过':'已退回',a.status==='pending'?'orange':a.status==='approved'?'green':'red')}</div><p>${esc(a.description||'暂无补充说明')}</p><div class="approval-bottom"><span>${esc(memberName(a.author))} · ${esc(projectName(a.project))} · ${a.amount?dollars(a.amount):'无额外费用'}</span>${a.status==='pending'&&admin()?`<div class="head-actions">${btn('退回','decide-approval','','small danger',`data-id="${a.id}" data-value="rejected"`)}${btn('通过','decide-approval','check','small primary',`data-id="${a.id}" data-value="approved"`)}</div>`:a.reviewer?`<span>${esc(memberName(a.reviewer))} · ${stamp(a.reviewed)}</span>`:''}</div>${a.note?`<p class="hint">审批意见：${esc(a.note)}</p>`:''}</article>`).join('')}${!list.length&&!state.runs.some(r=>r.status==='AWAITING_APPROVAL')?empty('这里的决定都已处理。','approval'):''}${footer()}`;}
function quoteRuns(){const runs=state.runs.filter(r=>matching(r.goal,projectName(r.project),r.status));return `<div class="engine-banner">${icon('ai')}<div><h2>Quote · Lead + Specialist</h2><p>${state.quote.enabled?'已启用执行适配器。任务运行时会校验实际连接和模型配置。':'尚未启用持久化审批。协作会话和模型管理可独立使用。'}</p></div><button class="text-btn" data-action="engine-help">连接说明 ${icon('arrow')}</button></div>${runs.map(r=>`<article class="approval-card"><div class="card-top"><h2>${esc(r.goal.slice(0,100))}</h2>${tag(runStatus[r.status]||r.status,r.status==='DONE'?'green':r.status==='AWAITING_APPROVAL'?'orange':r.status==='FAILED'||r.status==='INTERRUPTED'?'red':'purple')}</div><p>${esc(projectName(r.project))} · ${esc(memberName(r.author))} · ${stamp(r.created)}</p>${r.error?`<div class="error-box">${esc(r.error)}</div>`:''}<div class="approval-bottom"><span class="mono">${esc(r.team_id||r.thread_id)}</span>${btn('查看详情','view-run','chevron','small',`data-id="${r.id}"`)}</div></article>`).join('')||empty('给 AI 一个明确的交付目标，从第一次执行开始。','ai')}<p class="hint">新执行默认开启人工审批，预算上限 50,000 tokens，最多 8 个任务。同时允许 2 个执行；模型费用由 Quote 自身预算与用量机制管理。</p>${footer()}`;}

function openModal(title,body){modal.innerHTML=`<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2><button class="icon-btn" data-action="close-modal" aria-label="关闭">${icon('close')}</button></div><div class="modal-body">${body}</div>`;if(!modal.open)modal.showModal();}
function field(f,value=''){
 const name=esc(f.name), attrs=`name="${name}" id="field-${name}" ${f.required?'required':''} ${f.minlength?`minlength="${f.minlength}"`:''} ${f.placeholder?`placeholder="${esc(f.placeholder)}"`:''}`;
 const input=f.type==='select'?`<select ${attrs}>${f.options.map(([v,label])=>`<option value="${esc(v)}" ${String(value)===String(v)?'selected':''}>${esc(label)}</option>`).join('')}</select>`:f.type==='textarea'?`<textarea ${attrs} rows="${f.rows||4}">${esc(value)}</textarea>`:`<input type="${f.type||'text'}" ${attrs} value="${esc(value)}" ${f.type==='number'?'min="0" max="100000000" step="0.01"':''} ${f.type==='password'?`autocomplete="${setup?'new-password':'current-password'}"`:''} ${!f.type?'maxlength="160"':''}>`;
 return `<div class="form-field ${f.full?'full':''}"><label for="field-${name}">${esc(f.label)}${f.required?' *':''}</label>${input}</div>`;
}
function form(kind, data={}){
 const projectOptions=[['','团队内部'],...state.projects.map(p=>[p.id,p.client||p.title])], memberOptions=[['','未分配'],...state.members.map(m=>[m.id,m.name+' · '+m.specialty])];
 const schemas={
  projects:[{name:'title',label:'项目名称',required:true,full:true},{name:'client',label:'关联业务 / 客户'},{name:'market',label:'目标市场',placeholder:'美国 · 北美'},{name:'service',label:'服务类型',placeholder:'AI 客服 / 自动化 / 增长'},{name:'status',label:'项目阶段',type:'select',options:Object.entries(projectStatus)},{name:'owner',label:'项目负责人',type:'select',options:memberOptions},{name:'due',label:'交付日期',type:'date'},{name:'budget',label:'项目预算（USD）',type:'number'},{name:'description',label:'项目目标与验收标准',type:'textarea',full:true}],
  tasks:[{name:'title',label:'任务名称',required:true,full:true},{name:'project',label:'所属项目',type:'select',options:projectOptions},{name:'assignee',label:'负责人',type:'select',options:memberOptions},{name:'status',label:'任务状态',type:'select',options:Object.entries(taskStatus)},{name:'priority',label:'优先级',type:'select',options:Object.entries(priorities)},{name:'due',label:'截止日期',type:'date'},{name:'description',label:'说明与验收标准',type:'textarea',full:true}],
  updates:[{name:'done',label:'今天完成了什么？',type:'textarea',required:true,full:true},{name:'next',label:'接下来准备做什么？',type:'textarea',full:true},{name:'blockers',label:'需要团队提供什么支持？',type:'textarea',full:true}],
  docs:[{name:'title',label:'文档标题',required:true,full:true},{name:'category',label:'分类',placeholder:'团队 SOP / 项目文档 / 方法论'},{name:'project',label:'关联项目',type:'select',options:projectOptions},{name:'content',label:'文档正文（支持保存 Markdown 原文）',type:'textarea',rows:12,full:true}],
  approvals:[{name:'title',label:'审批标题',required:true,full:true},{name:'project',label:'关联项目',type:'select',options:projectOptions},{name:'amount',label:'申请费用（USD，无费用填 0）',type:'number'},{name:'description',label:'审批内容与决策依据',type:'textarea',required:true,full:true}],
  members:[{name:'name',label:'成员姓名',required:true},{name:'email',label:'登录邮箱',type:'email',required:true},{name:'specialty',label:'职能',required:true,placeholder:'AI 工程 / 增长 / 客户成功'},{name:'role',label:'权限角色',type:'select',options:[['member','成员'],['admin','管理员'],['viewer','只读成员']]},{name:'timezone',label:'IANA 时区',required:true,placeholder:'Asia/Shanghai'},{name:'password',label:'初始登录密码（至少 10 位）',type:'password',required:true,minlength:10}],
  runs:[{name:'project',label:'关联项目',type:'select',options:projectOptions,full:true},{name:'goal',label:'交付目标与约束',type:'textarea',required:true,rows:7,full:true,placeholder:'例如：为美国电商客户整理 AI 客服方案，包含实施步骤、风险和验收标准。不要对外发布或发送消息。'}]
 };
 const names={projects:'项目',tasks:'任务',updates:'日报',docs:'文档',approvals:'审批申请',members:'团队成员',runs:'AI 任务'};
 const defaults={status:kind==='projects'?'planning':'todo',priority:'normal',budget:0,amount:0,timezone:'Asia/Shanghai',category:'团队知识'};
 if(!writable() && kind!=='members'){
   return openModal(data.title||names[kind],`<p class="detail-description">${esc(data.description||'只读成员可以查看内容。')}</p>${data.status?tag(taskStatus[data.status]||projectStatus[data.status]||data.status):''}`);
 }
 openModal(`${data.id?'编辑':'新建'}${names[kind]}`,`<form id="entity-form" data-kind="${kind}" data-id="${data.id||''}"><input type="hidden" name="_version" value="${esc(data.updated||'')}"><div class="form-grid">${schemas[kind].map(f=>field(f,data[f.name]??defaults[f.name]??'')).join('')}</div>${kind==='runs'?'<p class="hint">此任务及产物全员可见。提交后将真实调用 Quote，可能产生模型费用。执行使用 50,000 token 上限和人工审批门。</p>':''}${kind==='members'?'<p class="hint">创建后，请由你将登录地址与初始密码告知成员。系统不会自动发送邀请。</p>':''}<div class="form-errors" role="alert"></div><div class="form-actions">${btn('取消','close-modal')}<button class="btn primary" type="submit">${icon(kind==='runs'?'play':'check')}${kind==='runs'?'提交到 Quote':'保存'}</button></div></form>`);
}
function viewProject(id){const p=find('projects',id),tasks=state.tasks.filter(t=>t.project===id);if(!p)return;openModal(p.title,`<div class="detail-meta">${tag(p.client||'团队内部','purple')}${tag(p.market||'全球市场')}${tag(projectStatus[p.status],p.status==='done'?'green':'purple')}</div><p class="detail-description">${esc(p.description||'暂无项目说明')}</p><div class="detail-stat"><div><strong>${dollars(p.budget)}</strong>项目预算</div><div><strong>${tasks.length}</strong>关联任务</div><div><strong>${progress(p)}%</strong>已完成任务</div></div><p class="hint">负责人 ${esc(memberName(p.owner))} · ${dateLabel(p.due)}</p><div>${taskRows(tasks)}</div><div class="form-actions">${writable()?btn('编辑项目','edit-project','edit','',`data-id="${p.id}"`)+btn('添加任务','new-task','plus','primary',`data-project="${p.id}"`):''}</div>`);}
function viewDoc(id){const d=find('docs',id);if(!d)return;openModal(d.title,`<div class="detail-meta">${tag(d.category||'团队知识','purple')}<span class="hint">${esc(memberName(d.author))} · ${stamp(d.updated||d.created)}</span></div><div class="doc-content">${esc(d.content||'暂无正文')}</div><div class="form-actions">${btn('下载 Markdown','download-doc','docs','',`data-id="${d.id}"`)}${writable()?btn('编辑文档','edit-doc','edit','primary',`data-id="${d.id}"`):''}</div>`);}
function viewRun(id){const r=find('runs',id);if(!r)return;const result=r.result||{},tasks=result.tasks||[],artifacts=result.artifacts||[];openModal('Quote 执行详情',`<div class="detail-meta">${tag(runStatus[r.status]||r.status,r.status==='DONE'?'green':'purple')}${tag(projectName(r.project))}</div><p class="detail-description">${esc(r.goal)}</p><p class="hint mono">Thread: ${esc(r.thread_id)}${r.team_id?'<br>Team: '+esc(r.team_id):''}</p>${r.error?`<div class="error-box">${esc(r.error)}</div>`:''}${tasks.map(t=>`<div class="run-task"><span>${esc(t.title)}</span>${tag(t.status)}<span>${esc(t.assignee)}</span></div>`).join('')}${result.final_preview?`<pre class="run-result">${esc(result.final_preview)}</pre>`:''}${artifacts.map(a=>`<div class="result-artifact"><strong>${esc(a.name)} · ${esc(a.kind)} · ${Number(a.chars)||0} 字符</strong>${a.preview?`<pre>${esc(a.preview)}</pre>`:'<span class="hint">产物保存在 Quote，可通过控制台查看与下载。</span>'}</div>`).join('')}${result.billing?`<p class="hint">费用：${esc(result.billing.cost_micros/1000000)} ${esc(result.billing.currency)}</p>`:''}${r.status==='AWAITING_APPROVAL'?`<p class="detail-description">${esc(result.approval?.question||'Quote 请求人工审批，确认后将继续执行。')}</p>`:''}<div class="form-actions">${admin()&&r.status==='AWAITING_APPROVAL'?btn('拒绝执行','decide-run','','danger',`data-id="${r.id}" data-value="reject"`)+btn('批准并继续','decide-run','check','primary',`data-id="${r.id}" data-value="approve"`):''}${admin()&&r.status!=='RUNNING'?btn('同步 / 关联 Quote','sync-run','refresh','',`data-id="${r.id}"`):''}</div>`);}
function engineHelp(){openModal('连接 Quote 引擎',`<p class="detail-description">QWork 直接复用 ../Quote 的持久化任务、Lead + Specialist、审批和产物能力。执行适配器只允许服务端管理员启用。</p><ol class="help-list"><li>准备 Python 3.11+ 环境，并安装 Quote/engine。</li><li>启动 Quote 的 PostgreSQL 和 Redis，初始化 Quote/init.sql。</li><li>在 Quote/.env 配置 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL 与数据库连接。</li><li>设置 QWORK_QUOTE_PYTHON 为上述 Python 路径，并以 QWORK_ENABLE_QUOTE=1 启动 QWork。</li><li>如需同步产物预览与恢复状态，设置 QWORK_QUOTE_API、QWORK_QUOTE_TOKEN 和 QWORK_QUOTE_TENANT。启用内部令牌时还需 QWORK_QUOTE_INTERNAL_TOKEN。</li></ol><p class="hint">详细命令参见 QWork/README.md。凭据仅保存在服务端环境中。未配置时不会模拟执行成功。</p>`);}

document.addEventListener('click',async event=>{
 const target=event.target.closest('[data-action]');if(!target)return;
 const action=target.dataset.action,id=target.dataset.id,value=target.dataset.value;
 try{
  if(action==='close-modal')return modal.close();
  if(action==='account')return openModal('我的账户',`<p class="detail-description">${esc(state.me.name)} · ${roles[state.me.role]}</p><p class="studio-id">${esc(state.me.id)}</p><div class="form-actions">${state.company?.enabled?btn('我的公司','co-open','projects'):''}${btn(state.studio.offline?'切换演示身份':'退出登录','logout','logout')}</div>`);
  if(action==='logout'){await post('logout',{});if(typeof resetCompanyId==='function')resetCompanyId();clearIdentity();return auth();}
  if(action==='engine-help')return engineHelp();
  if(action==='help'&&state.secretary)return openModal('从一份清单开始',`<ol class="help-list">
  <li>在「今日工作」按行输入目标。「我来」代表个人行程，「@姓名」指定同事，「下午三点开会」预留团队时间。</li>
  <li>默认逐项确认，计划先保存在个人空间。点击任务核对可见范围、执行人和模型，确认后才会进入团队。</li>
  <li>在「人才市场」试用岗位，或自建智能体。聘用两个同归属、同项目的岗位后，可在首页安排同题赛马。</li>
  <li>在「虚拟公司」选择同事或 AI 员工，查看工作并派单。团队审批、项目、日报、白板和开发工具都在「更多应用」。</li>
  <li>工作汇报默认仅自己可见。整理为日报时只预填已共享的事项，保存后团队可见。</li>
  </ol><div class="form-actions"><a class="btn primary" href="#home" data-action="close-modal">打开今日工作</a></div>`);
  if(action==='help')return openModal('和团队一起使用 QWork',`<ol class="help-list"><li>在团队空间添加成员，分配角色与时区。</li><li>新建客户项目，明确目标、预算和交付日期。</li><li>在任务看板分配负责人，拖动卡片更新进度。</li><li>用异步日报同步已完成、下一步和阻塞。</li><li>把方法与交付标准保存在知识库。</li><li>对外发布与预算申请在审批中心留痕。</li><li>在 AI 工作室切换团队与私有会话，按角色选择模型。需要人工审批时使用独立的 Quote 审批任务。</li></ol><p class="hint">成员可创建和修改协作内容。仅负责人和管理员可以添加成员、处理审批。只读成员可查看团队共享内容。AI 私有会话仅创建人可见。</p>`);
  if(action==='go-projects'){location.hash='projects';return;}
  if(action==='task-tab'){taskFilter=value;return $('#content').innerHTML=page();}
  if(action==='approval-tab'){approvalFilter=value;return $('#content').innerHTML=page();}
  const formKinds={'new-project':'projects','new-task':'tasks','new-update':'updates','new-doc':'docs','new-approval':'approvals','new-member':'members','new-run':'runs'};
  if(formKinds[action])return form(formKinds[action],{...(target.dataset.status?{status:target.dataset.status}:{}),...(target.dataset.project?{project:target.dataset.project}:{}),...(action==='new-task'&&boardProject?{project:boardProject}:{})});
  const editKinds={'edit-project':'projects','edit-task':'tasks','edit-update':'updates','edit-doc':'docs'};
  if(editKinds[action])return form(editKinds[action],find(editKinds[action],id));
  if(action==='view-project')return viewProject(id);
  if(action==='view-doc')return viewDoc(id);
  if(action==='view-run')return viewRun(id);
  if(action==='toggle-task') {const task=find('tasks',id);await post('tasks/'+id,{status:task.status==='done'?'todo':'done',_version:task.updated},'PATCH');await refresh();return toast('任务状态已更新');}
  if(action==='download-doc'){const d=find('docs',id),a=document.createElement('a');a.href=URL.createObjectURL(new Blob([d.content||''],{type:'text/markdown;charset=utf-8'}));a.download=d.title.replace(/[/\\]/g,'_')+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);return;}
  if(action==='decide-approval'){const a=find('approvals',id);return openModal(value==='approved'?'通过审批':'退回审批',`<p class="detail-description">${esc(a.title)}${a.amount?' · '+dollars(a.amount):''}</p><form id="decision-form" data-id="${id}" data-value="${value}">${field({name:'note',label:'审批意见',type:'textarea'})}<div class="form-errors" role="alert"></div><div class="form-actions">${btn('取消','close-modal')}<button class="btn primary" type="submit">确认${value==='approved'?'通过':'退回'}</button></div></form>`);}
  if(action==='decide-run'){target.disabled=true;await post('runs/'+id+'/decide',{decision:value});await refresh();viewRun(id);return toast('审批决定已提交给 Quote');}
  if(action==='sync-run'){const r=find('runs',id);return openModal('同步 Quote 执行',`<p class="hint">请填写与此任务 thread_id 对应的 Quote team_id。同步将校验归属，再读取执行状态与产物。</p><p class="mono">${esc(r.thread_id)}</p><form id="sync-form" data-id="${id}">${field({name:'team_id',label:'Quote team_id',required:true},r.team_id||'')}<div class="form-errors" role="alert"></div><div class="form-actions">${btn('取消','close-modal')}<button class="btn primary" type="submit">同步执行</button></div></form>`);}
 }catch(error){toast(error.message);target.disabled=false;}
});
document.addEventListener('submit',async event=>{
 const formEl=event.target;if(!['auth-form','entity-form','decision-form','sync-form'].includes(formEl.id))return;event.preventDefault();if(pending)return;
 const errorEl=$('.form-errors',formEl),submit=$('[type=submit]',formEl);errorEl.textContent='';submit.disabled=true;pending=true;
 try{const data=Object.fromEntries(new FormData(formEl));
  if(formEl.id==='auth-form'){if(typeof resetCompanyId==='function')resetCompanyId(true);await post(setup?'setup':'login',data);setup=false;return await refresh();}
  if(formEl.id==='decision-form'){await post('approvals/'+formEl.dataset.id+'/decide',{decision:formEl.dataset.value,note:data.note});modal.close();await refresh();return toast('审批决定已保存');}
  if(formEl.id==='sync-form'){await post('runs/'+formEl.dataset.id+'/sync',data);await refresh();viewRun(formEl.dataset.id);return toast('已同步 Quote 状态');}
  const kind=formEl.dataset.kind,id=formEl.dataset.id;for(const key of ['budget','amount'])if(key in data)data[key]=Number(data[key]||0);
  await post(kind+(id?'/'+id:''),data,id?'PATCH':'POST');modal.close();await refresh();toast(kind==='runs'?'已提交到 Quote':'已保存到工作区');
 }catch(error){errorEl.textContent=error.message;}finally{pending=false;submit.disabled=false;}
});
document.addEventListener('input',event=>{if(event.target.id==='search'){search=event.target.value;$('#content').innerHTML=page();bindBoard();studioBind();}});
document.addEventListener('change',event=>{if(event.target.id==='board-project'){boardProject=event.target.value;$('#content').innerHTML=page();bindBoard();studioBind();}});
document.addEventListener('keydown',event=>{if((event.metaKey||event.ctrlKey)&&event.key==='k'){event.preventDefault();$('#search')?.focus();}});
window.addEventListener('hashchange',()=>{route=location.hash.slice(1)||'home';search='';modal.close();if(state)shell();});
modal.addEventListener('click',event=>{if(event.target===modal){const rect=modal.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)modal.close();}});
function bindBoard(){if(!writable())return;document.querySelectorAll('.kanban-card').forEach(card=>{card.addEventListener('dragstart',event=>{dragId=card.dataset.id;event.dataTransfer.setData('text/plain',dragId);event.dataTransfer.effectAllowed='move';});card.addEventListener('dragend',()=>{dragId=null;document.querySelectorAll('.column').forEach(c=>c.classList.remove('dragover'));});});document.querySelectorAll('.column').forEach(column=>{column.addEventListener('dragover',event=>{if(dragId){event.preventDefault();column.classList.add('dragover');}});column.addEventListener('dragleave',()=>column.classList.remove('dragover'));column.addEventListener('drop',async event=>{event.preventDefault();column.classList.remove('dragover');const id=dragId;dragId=null;if(!id||find('tasks',id)?.status===column.dataset.status)return;try{await post('tasks/'+id,{status:column.dataset.status,_version:find('tasks',id).updated},'PATCH');await refresh();toast('任务已移至'+taskStatus[column.dataset.status]);}catch(error){toast(error.message);}});});}
setInterval(async()=>{if(!state||pending||modal.open||dragId||(route==='home'&&state.secretary&&secretaryBusy())||route==='whiteboard'||(route==='ai'&&studioBusy())||document.activeElement?.id==='search'||pollBusy)return;pollBusy=true;try{await refresh();}catch(error){if(state)toast('暂时无法同步，已保留当前页面');}finally{pollBusy=false;}},15000);
boot();
