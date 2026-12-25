'use strict';

const secModes={A:'逐项审批',B:'日常协助',C:'限额自主'};
const secKinds={ai:'AI 起草',self:'个人行程',human:'交给同事',meeting:'团队会议',race:'双人赛马'};
const secLabels={DRAFT:'待确认',PLANNED:'已安排',QUEUED:'排队中',RUNNING:'执行中',REVIEW:'待验收',ACCEPTED:'已通过',DONE:'已完成',SKIPPED:'已跳过',LINKED:'已安排',CONTEST:'待评选',DECIDED:'已评选'};
const secAction=(label,op,id='',cls='small',glyph='')=>btn(label,'sec-'+op,glyph,cls,`data-id="${esc(id)}"`);
const secMember=id=>state.members.find(m=>m.id===id);
function secPerson(id){
 const p=secMember(id);
 if(!p)return '请选择一名同事';
 return state.members.filter(m=>m.name===p.name).length>1?p.name+' · '+p.specialty+' · '+(p.email.endsWith('@company.invalid')?p.id.slice(0,6):p.email):p.name;
}
const secStaff=id=>state.talents.staff.find(t=>t.id===id);
const secItem=id=>state.secretary.items.find(i=>i.id===id);
const secRoom=id=>state.studio.rooms.find(r=>r.id===id);
const secJob=id=>state.studio.rooms.flatMap(r=>r.jobs).find(j=>j.id===id);
const secTag=status=>tag(secLabels[status]||dispatchStatus[status]||status,
 ['DRAFT','REVIEW','CONTEST','BLOCKED','FAILED','REVISION','INTERRUPTED'].includes(status)?'orange':['ACCEPTED','DONE','DECIDED'].includes(status)?'green':'purple');
let secDay='',secFilter='all',secDraft='',secProvider='demo',secPlanner='',secGrant=false;
const secPreviews=new Map();
function resetSecretary(){secDay='';secFilter='all';secDraft='';secProvider='demo';secPlanner='';secGrant=false;secPreviews.clear();}
function secretaryBusy(){return Boolean(secDraft||secGrant||$('#sec-plan [name=confirm]')?.checked||document.activeElement?.closest('#sec-plan,.sec-datebar'));}
function secNavLink(k,label){
 return `<a href="#${k}" class="${route===k?'active':''}">${icon(k)}<span>${esc(label||pages[k])}</span></a>`;
}
function secretaryNav(){
 const co=state.company;
 const first=['home','tasks','meetings','ai'],second=['company','talents','docs','hub'];
 if(admin())second.push('admin');
 return `<button type="button" class="workspace sec-switch" ${co?.enabled?'data-action="co-open"':'disabled'}>
 <span>${esc(co?.name?.slice(0,1)||'Q')}</span><div><strong>${esc(co?.name||'团队空间')}</strong>
 <small>${co?.invitations?.length?co.invitations.length+' 份邀请待处理':state.members.length+' 人 · '+state.talents.staff.filter(p=>p.status==='active').length+' 位 AI 在岗'}</small></div>${co?.enabled?icon('chevron'):''}</button>
 <div class="nav-caption">我的工作</div><nav class="nav sec-nav">${first.map(k=>secNavLink(k)).join('')}
 <div class="nav-caption">公司与资源</div>${second.map(k=>secNavLink(k)).join('')}</nav>`;
}
function secretaryHub(){
 return head('更多应用','直接与同事协作，也可以让秘书协调日程和交付。',secAction('企业秘书','enterprise','','primary','team'))+
 '<div class="sec-hub">'+['overview','projects','team','updates','whiteboard','data','code','tools','docs','approvals','ai','meetings'].map(k=>secNavLink(k)).join('')+'</div>'+footer();
}
function secModels(scope='private',demo=true){
 return visibleStudioModels().filter(m=>m.enabled&&m.allowed&&m.configured&&((demo&&m.kind==='demo')||m.kind==='text')&&(scope==='private'||!m.personal)).map(m=>[m.id,m.id==='demo'?'本地模拟':m.name+' · '+m.model]);
}
function secActive(){
 return state.talents.staff.filter(t=>t.status==='active'&&(t.remaining==null||t.remaining>t.reserved)&&(!t.project||state.projects.some(p=>p.id===t.project&&p.status!=='done')));
}
function secJobs(it){return (it.jobs||[]).map(secJob).filter(Boolean);}
function secStatus(it){
 if(it.status!=='LINKED')return it.status;
 const jobs=secJobs(it);
 if(jobs.length===2){
  if(jobs[0].judged)return 'DECIDED';
  if(jobs.every(j=>['ACCEPTED','REVIEW','REJECTED','REVISION'].includes(j.status)))return 'CONTEST';
  return jobs.find(j=>!['REVIEW','ACCEPTED'].includes(j.status))?.status||'LINKED';
 }
 if(jobs.length)return jobs[0].status;
 if(it.kind==='human')return find('tasks',it.record)?.status==='done'?'DONE':'LINKED';
 if(it.kind==='meeting')return find('meetings',it.record)?.notes?'DONE':'LINKED';
 return it.status;
}
function secResponsible(it){
 if(it.kind==='self')return '我自己';
 if(it.kind==='human')return secPerson(it.member);
 if(it.kind==='meeting')return '会议中心';
 if(it.kind==='race')return '两名候选人';
 return secJob(it.jobs?.[0])?.talent?.name||secStaff(it.talent)?.name||state.talents.templates.find(t=>t.id===it.template)?.title||'秘书';
}
function secDate(){return secDay||state.secretary.today;}
const secAsync=it=>!it.time&&['ai','race'].includes(it.kind);
const secUnscheduled=it=>!it.time&&!secAsync(it);
function secDayRows(){
 return state.secretary.items.filter(it=>it.day===secDate()&&it.status!=='SKIPPED').reverse().sort((a,b)=>a.time.localeCompare(b.time));
}
function secPlans(){return (state.secretary.plans||[]).filter(p=>p.day===secDate());}
function secPlanFor(id){return secPlans().find(p=>p.versions.some(v=>v.brief===id));}
function secVersionRows(id){return secDayRows().filter(i=>i.brief===id);}
function secItems(){
 const mains=new Set(secPlans().map(p=>p.main));
 return secDayRows().filter(it=>!it.brief||it.status!=='DRAFT'||mains.has(it.brief));
}
function secVersionTitle(plan,version){
 const source=({local:'本地排程',fallback:'本地回退',legacy:'历史记录', 'legacy-local':'与本地模板一致'})[version.planner]||studioTitle(version.planner);
 return '方案 '+(plan.versions.indexOf(version)+1)+' · '+source+' · '+secTimeFor(version.created);
}
function secPickVersion(brief){
 const plan=secPlanFor(brief);if(!plan)return;
 secPreviews.set(plan.main,brief);
 secFilter='all';search='';modal.close();shell();
 document.getElementById('sec-plan-'+plan.main)?.scrollIntoView({block:'nearest'});
}
function secDuplicate(raw){
 const key=s=>s.trim().replace(/^\[(https?:\/\/[^\n]+?)\]\(\1\)$/,'$1').replace(/\s+/g,' ');
 return raw&&secPlans().find(p=>key(p.text)===key(raw));
}
function secRepeatNotice(){
 const plan=secDuplicate(secDraft);
 return plan?`<div class="sec-repeat"><span>今天已有 ${plan.versions.length} 份同需求方案</span>
  ${secAction('查看已有','show-main',plan.main,'small primary')}
  ${secAction('另生成一版','another',plan.main)}</div>`:'';
}
function secUpdateRepeat(){
 const form=$('#sec-plan');if(!form)return;
 const found=!!secDuplicate(secDraft);
 $('#sec-repeat',form).innerHTML=secRepeatNotice();
 $('.sec-controls [type=submit]',form).hidden=found;
 const check=form.elements.confirm;
 if(check)check.required=!found;
}
function secPlanCard(plan,filtered){
 const initial=plan.main,preview=secPreviews.get(initial),multi=plan.versions.length>1;
 const selected=plan.versions.some(v=>v.brief===preview)?preview:initial,active=selected===initial;
 const rows=secVersionRows(selected),vacancies=secVacancies(selected);
 const count=new Set(vacancies.map(x=>x.template)).size;
 const extra=filtered.filter(i=>i.brief!==selected&&i.status!=='DRAFT');
 const selectedRows=rows.filter(i=>filtered.includes(i)||(!active&&i.status==='DRAFT'&&secFilter==='all'));
 const badges=plan.versions.map(version=>{
  const group=secVersionRows(version.brief),positions=new Set(group.filter(i=>['ai','race'].includes(i.kind)).flatMap(i=>[i.talent||i.template,i.opponent].filter(Boolean)));
  const summary=`${group.length} 项 · ${positions.size} 个岗位 · ${version.started} 项已安排`;
  const label=`${secVersionTitle(plan,version)}${version.brief===initial&&multi?' · 主方案':''}`;
  return multi?`<button type="button" data-action="sec-preview" data-id="${version.brief}" aria-pressed="${selected===version.brief}">${esc(label)}<small>${summary}</small></button>`:`<small>${esc(label)} · ${summary}</small>`;
 }).join('');
 return `<div class="sec-brief" id="sec-plan-${initial}"><header><strong>项目分工 · ${multi?plan.versions.length+' 份方案':rows.length+' 项'}</strong>
   ${!active&&writable()?secAction('设为主方案','primary',selected,'small primary'):count&&writable()?secAction('招募 '+count+' 个岗位','recruit',selected,'small primary','plus'):''}</header>
   <p>${esc(plan.text)}</p><div class="sec-versions">${badges}</div>
   <small>${multi?(active?'同一需求只处理主方案的草稿。点击其他方案可预览。':'正在预览备选，设为主方案后可处理草稿。已安排的任务和岗位保留。'):'可用模板直接派单，也可招募后积累岗位履历。'}</small></div>
   ${extra.length?`<div class="sec-retained">其他方案中已安排 · ${extra.length} 项</div>${extra.map(it=>secRow(it)).join('')}<div class="sec-retained">${active?'主方案':'备选方案'}</div>`:''}
   ${selectedRows.map(it=>secRow(it,!active&&it.status==='DRAFT')).join('')}`;
}
function secWorklist(rows){
 const groups=new Map(),out=[];
 for(const it of rows){
  const plan=it.brief&&secPlanFor(it.brief);
  if(!plan){out.push(it);continue;}
  if(!groups.has(plan)){groups.set(plan,[]);out.push(plan);}
  groups.get(plan).push(it);
 }
 return out.map(entry=>groups.has(entry)?secPlanCard(entry,groups.get(entry)):secRow(entry)).join('');
}
function secVacancies(brief){
 return secItems().filter(it=>it.brief===brief&&it.status==='DRAFT'&&it.kind==='ai'&&!it.talent&&it.scope==='private');
}
function secRecruit(brief){
 const rows=secVacancies(brief),roles=[...new Set(rows.map(secResponsible))];
 if(!rows.length)return;
 openModal('确认招募',`<form id="sec-recruit" data-id="${brief}" class="dq-detail">
 <p>${esc(rows[0].briefText)}</p>
 ${roles.map(name=>`<div class="sec-member"><strong>${esc(name)}</strong><small>私人 · 试用 3 次</small></div>`).join('')}
 <div class="dq-note">招募后将关联 ${rows.length} 项草稿。此次操作不调用模型，派单仍需逐项批准。模拟与真实执行都会消耗试用次数。</div>
 ${studioActions('确认招募 '+roles.length+' 个岗位')}</form>`);
 $('#sec-recruit').dataset.versions=JSON.stringify(Object.fromEntries(rows.map(it=>[it.id,it.version])));
}
function secRow(it,preview=false){
 const status=secStatus(it),draft=status==='DRAFT';
 const person=secStaff(it.talent),chat=!preview&&it.brief&&person?.scope==='private'&&person.status==='active'&&writable();
 const channel=it.kind==='ai'||it.kind==='race'?' · '+(it.provider==='demo'?'模拟':studioTitle(it.provider)):'';
 const direct=draft&&!it.brief&&!secUnscheduled(it)&&it.scope==='private'&&!it.conflict&&it.provider==='demo'&&it.kind!=='race';
 return `<article class="sec-row"><time>${esc(it.time|| (secAsync(it)?'异步':'待排期'))}${secAsync(it)?'':`<small>${it.duration} 分</small>`}</time>
 <button class="sec-subject" data-action="${preview?'sec-preview-detail':'sec-detail'}" data-id="${it.id}"><strong>${esc(it.goal)}</strong>
 <small>${esc(secKinds[it.kind]+' · '+secResponsible(it)+(it.brief&&it.kind==='ai'?(it.talent?'（已关联）':'（模板）'):'')+channel)}${it.automatic?' · 自动':''}${it.scope==='team'?(draft?' · 批准后共享':' · 团队可见'):''}${it.conflict?' · 时间冲突':''}</small></button>
 <div class="sec-end">${preview?tag('备选草稿'):secTag(status)}${chat?btn('私聊','chat-direct','','small',`data-id="${esc(it.talent)}"`):''}${preview?secAction('预览','preview-detail',it.id):direct?secAction('批准','approve',it.id,'small primary'):status==='PLANNED'?secAction('完成','finish',it.id):
 secAction(secUnscheduled(it)?'安排时间':draft?'核对':status==='CONTEST'?'评选':status==='REVIEW'?'验收':'查看','detail',it.id)}</div></article>`;
}
function secDateFor(start){return new Intl.DateTimeFormat('sv-SE',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:state.me.timezone}).format(new Date(start));}
function secTimeFor(start){return new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:state.me.timezone}).format(new Date(start));}
function secDayMeetings(){return state.meetings.filter(m=>secDateFor(m.start)===secDate()).sort((a,b)=>Date.parse(a.start)-Date.parse(b.start));}
function soloSummary(){
 if(!state.company?.isolated||state.members.length!==1)return '';
 const ready=secModels('private',false),hired=state.talents.staff.filter(p=>p.status==='active').length;
 const history=state.talents.staff.reduce((sum,t)=>sum+t.stats.reviewed,0);
 let title=ready.length?'已配置 '+ready.length+' 个文本通道':'接入第一个文本模型';
 let detail=ready.length?'查看模型与测试记录':'当前仅本地规划与模拟，配置后可真实执行';
 if(state.studio.ownerDeepSeek){
  const model=studioModel('deepseek'),{outcome}=latestStudioTest('deepseek');
  title='DeepSeek · 仅负责人本人';
  detail=!model?.allowed?'当前账号未获授权':!model.enabled?'本公司已停用 · 管理权限':!model.configured?'主工作区未配置或已停用':
   '配置就绪 · '+(outcome?'上次测试'+outcome:'本公司尚未实测');
 }
 return `<section class="sec-solo"><header><h3>${esc(state.company.name)}</h3>${secAction('管理','company')}</header>
 <p>1 位负责人 · ${hired} 位 AI 在岗 · ${history} 次真实岗位验收</p>
 <a class="sec-link" href="#admin"><small>${esc(title)}</small>${esc(detail)} ↗</a>
 <a class="sec-link" href="#talents"><small>${hired?'管理 AI 员工':'按需招募'}</small>查看 ${state.talents.templates.length} 个岗位与考核记录 ↗</a>
 </section>`;
}
function secSide(){
 const tasks=state.tasks.filter(t=>t.assignee===state.me.id&&t.status!=='done').sort((a,b)=>(a.due||'9999').localeCompare(b.due||'9999'));
 const m=secDayMeetings(),s=state.secretary;
 const seen=new Set();
 const reviews=state.studio.rooms.flatMap(r=>(r.scope==='private'||admin())?r.jobs.filter(j=>j.status==='REVIEW'):[]).filter(j=>{
  if(!j.race||j.judged)return true;
  if(seen.has(j.race))return false;
  seen.add(j.race);return true;
 });
 const approvals=admin()?state.approvals.filter(a=>a.status==='pending'):[];
 const rows=(list,render,emptyText)=>list.length?list.slice(0,4).map(render).join(''):`<p class="sec-quiet">${emptyText}</p>`;
 return `<aside class="sec-side">${soloSummary()}${typeof chatInvites==='function'?chatInvites():''}
 <section><header><h3>需要我决定</h3>${tag(reviews.length+approvals.length+' 项','orange')}</header>
 ${rows([...reviews,...approvals],x=>x.goal?`<button class="sec-link" data-action="${x.race&&!x.judged?'sec-compare':'sec-job'}" data-id="${x.id}"><small>${x.race&&!x.judged?'赛马评审':'交付验收'}</small>${esc(x.goal.slice(0,58))}</button>`:`<a class="sec-link" href="#approvals"><small>团队审批</small>${esc(x.title)}</a>`,'暂时没有待验收的交付或审批。')}
 </section>
 <section><header><h3>我的协作任务 · ${tasks.length}</h3><a href="#tasks">看板 ↗</a></header>
 ${rows(tasks,t=>`<button class="sec-link" data-action="edit-task" data-id="${t.id}"><small>${esc(dateLabel(t.due))}</small>${esc(t.title)}</button>`,'收到同事的任务后，会显示在这里。')}
 </section>
 <section><header><h3>团队日程 · ${m.length}</h3><a href="#meetings">会议中心 ↗</a></header>
 ${rows(m,x=>`<button class="sec-link" data-action="discussion-open" data-id="${x.id}"><small>${secTimeFor(x.start)}</small>${esc(x.title)}</button>`,'这一天还没有团队会议。')}</section>
 ${state.company?.isolated&&state.members.length===1?'':`<section><header><h3>企业秘书</h3>${secAction('查看','enterprise')}</header><p>汇总团队项目、待办和公开交付。个人清单与私人对话保持私密。</p></section>`}
 </aside>`;
}
function secretaryPage(){
 const s=state.secretary,day=secDate(),items=secItems();
 const draft=items.filter(i=>i.status==='DRAFT').length,complete=items.filter(i=>['ACCEPTED','DONE'].includes(secStatus(i))).length;
 const shown=items.filter(i=>matching(i.goal,i.briefText,i.acceptance,secResponsible(i))&&(secFilter==='all'||(secFilter==='draft'?i.status==='DRAFT':['DONE','ACCEPTED'].includes(secStatus(i)))));
 const options=secModels(),live=options.filter(([k])=>k!=='demo');
 if(!options.some(([k])=>k==='demo'))options.unshift(['demo','仅规划 · 模拟已停用']);
 if(!options.some(([id])=>id===secProvider)){secProvider='demo';secGrant=false;}
 if(!live.some(([id])=>id===secPlanner))secPlanner='';
 const cap=s.mode==='A'?'每项工作由你批准':s.mode==='B'?'自动安排低风险私人行程和本地模拟':'可限额执行已授权的私人任务';
 return `<div class="sec-page">
 <div class="sec-top"><div><div class="sec-datebar"><input type="date" id="sec-day" aria-label="工作日期" value="${day}"><small>${esc(state.me.timezone)}</small>${day!==s.today?secAction('今天','today'):''}</div>
 <h1>${day===s.today?'今天':'这一天'}，我们做什么？</h1></div>
 <div class="sec-actions">${writable()?secAction('秘书设置','pref','','','edit'):''}${secAction('工作汇报','report','','','docs')}</div></div>
 <div class="sec-grid"><div class="sec-left">
 ${writable()?`<form id="sec-plan" class="sec-composer">
 <header><span class="sec-star">${icon('ai')}</span><div><strong>私人秘书</strong><small>${esc(secModes[s.mode])} · ${cap}</small></div>
 ${secAction('试填示例','example')}</header>
 ${typeof chatHomeBar==='function'?chatHomeBar():''}
 <textarea name="list" required maxlength="6000" rows="4" aria-label="每日清单" placeholder="把想做的事交给我，每行一件。&#10;例如，调研美国 AI 客服市场，下午 3 点开产品会。">${esc(secDraft)}</textarea>
 <div class="sec-controls"><label>规划<select name="smart" aria-label="清单规划方式">${dqOpt(Object.fromEntries([['','本地排程'],...live]),secPlanner)}</select></label>
 <label>执行<select name="provider" aria-label="默认执行模型">${dqOpt(Object.fromEntries(options),secProvider)}</select></label>
 <button type="submit" class="btn primary" ${secDuplicate(secDraft)?'hidden':''}>生成计划 ${icon('arrow')}</button></div>
 <div id="sec-repeat">${secRepeatNotice()}</div>
 <div id="sec-permits">${secPermissions()}</div><div class="form-errors" role="alert"></div></form>`:''}
 <section class="sec-list"><header><h2>工作计划</h2><div class="sec-filters">${[['all','全部',items.length],['draft','待确认',draft],['done','已完成',complete]].map(([k,label,count])=>`<button data-action="sec-filter" data-id="${k}" aria-pressed="${k===secFilter}">${label} ${count}</button>`).join('')}</div></header>
 ${shown.some(secUnscheduled)?'<p class="sec-wait" role="status">当天空档不足，待排期事项已保存。可另选日期或缩短时长，无需重新生成。</p>':''}
 ${secWorklist(shown)||`<div class="sec-blank">${icon('clock')}<strong>${items.length?'没有匹配的安排':'还没有工作计划'}</strong><p>${items.length?'切换筛选或调整关键词。':'输入清单后，秘书会预留固定会议，并为其他工作寻找空档。'}</p></div>`}
 ${writable()?`<footer>${secAction('手动安排','new','','small','plus')}${secAction('安排赛马','race','','small','team')}<a href="#talents">招募智能体 ↗</a></footer>`:''}</section></div>${secSide()}</div></div>${footer()}`;
}
function secretaryAdmin(){
 const s=state.secretary;
 return `<section class="sec-admin"><div><strong>秘书自主权 · ${s.company.mode} ${secModes[s.company.mode]}</strong><p>企业上限 · 每人每天最多自动分配 ${s.company.limit} 次。个人设置可进一步收紧。</p></div>${secAction('设置自主权','policy','','','edit')}</section>`;
}
function secPermissions(){
 return (secPlanner?`<label class="dq-check"><input type="checkbox" name="confirm" required>只发送本次清单给 ${esc(studioTitle(secPlanner))}，调用一次，可能计费。拆解结果逐项核对。</label>`:'')+
 (state.secretary.mode==='C'&&!secPlanner&&secProvider!=='demo'?`<label class="dq-check"><input type="checkbox" name="allowAuto" ${secGrant?'checked':''}>本次授权自动调用 ${esc(studioTitle(secProvider))} 处理低风险私人草稿，可能计费。今日剩余 ${Math.max(0,state.secretary.limit-state.secretary.autoUsed)} 次。</label>`:'');
}
function secPreferences(company){
 const s=state.secretary,p=company?s.company:s.personal;
 const opts=[...(!company?[['inherit','跟随企业设置']]:[]),['A','A · 逐项审批（默认）'],['B','B · 日常协助'],['C','C · 限额自主']];
 openModal(company?'企业秘书自主权':'私人秘书设置',`<form id="sec-settings" data-scope="${company?'company':'private'}">
 <div class="dq-note">A 逐项确认。B 可自动安排当日低风险私人行程与模拟任务。C 另可在本次清单获授权后，限额自动提交真实私人草稿。共享、会议和高风险事项一律待你确认。<br>企业上限 ${s.company.mode} · 个人当前生效 ${s.mode}</div>
 ${field({name:'mode',label:company?'公司允许的最高自主权':'我的秘书自主权',type:'select',options:opts},p.mode)}
 ${field({name:'limit',type:'number',label:'每人每日自动分配上限 · 0–60 次，含模拟'},p.limit)}
 ${company?'':field({name:'preference',label:'我的工作偏好 · 只带入私人 AI 派单',type:'textarea',rows:3,placeholder:'例如，先给一句结论，数字要写清来源。'},p.preference)}
 <p class="studio-hint">按公司与个人较低上限生效。今天已自动分配 ${s.autoUsed} 次。手动审批和模型规划独立计次。</p>
 ${studioActions('保存设置')}</form>`);
}
function secReport(enterprise){
 const sec=state.secretary;
 if(enterprise){
  const team=state.studio.rooms.filter(r=>r.scope==='team').flatMap(r=>r.jobs);
  const rows=state.members.map(m=>{
   const tasks=state.tasks.filter(t=>t.assignee===m.id);
   return `<article class="sec-member">${avatar(m.id)}<div><strong>${esc(m.name)}</strong><small>已完成 ${tasks.filter(t=>t.status==='done').length} · 待办 ${tasks.filter(t=>t.status!=='done').length}</small></div>
    ${writable()&&m.role!=='viewer'?secAction('安排任务','assign',m.id):''}</article>`;
  }).join('');
  return openModal('企业秘书 · 协作简报',`<div class="dq-detail"><div class="dq-note">仅统计本公司共享记录。进行中的项目 ${state.projects.filter(p=>p.status!=='done').length} 个，待验收的团队 AI 交付 ${team.filter(j=>j.status==='REVIEW').length} 项。</div>
  ${rows}<h3>需要协调</h3>${state.tasks.filter(t=>t.status!=='done'&&(!t.assignee||t.due&&t.due<sec.today)).map(t=>`<button class="sec-link" data-action="edit-task" data-id="${t.id}">${esc(t.title)} · ${esc(memberName(t.assignee))}</button>`).join('')||'<p>没有未分配或逾期的团队任务。</p>'}
  <div class="form-actions">${btn('关闭','close-modal')}${writable()?btn('安排会议','new-meeting','team','primary'):''}</div></div>`);
 }
 const items=secItems(),jobs=items.flatMap(secJobs),usage=jobs.flatMap(j=>j.agents).filter(a=>Number.isInteger(a.tokens));
 const intro=`${secDate()} · ${state.me.name} 的工作汇报`;
 const groups=[['已完成',['DONE','ACCEPTED']],['待决定',['DRAFT','REVIEW','CONTEST','REVISION']],['需跟进',['FAILED','BLOCKED','INTERRUPTED','REJECTED','CANCELLED']],['其他安排',['PLANNED','RUNNING','LINKED','QUEUED','DECIDED']]];
 const report=groups.map(([label,keys])=>{
  const rows=items.filter(i=>keys.includes(secStatus(i))).map(i=>'- '+i.goal+' · '+secResponsible(i)+' · '+(secLabels[secStatus(i)]||dispatchStatus[secStatus(i)]));
  return label+'（'+rows.length+'）\n'+(rows.join('\n')||'暂无');
 }).join('\n\n');
 const use=usage.length?usage.reduce((n,a)=>n+a.tokens,0).toLocaleString()+' tokens（仅含已回报）':'无用量回报';
 openModal('私人秘书 · 工作汇报',`<div class="dq-detail"><p>按所选日期的个人计划自动汇总，只有你可见。包含 ${jobs.length} 项 AI 派单，${use}。</p><pre>${esc(intro+'\n\n'+report)}</pre>
 <div class="form-actions">${btn('关闭','close-modal')}${writable()?secAction('整理为团队日报','publish','','primary','edit'):''}</div></div>`);
}
function secretaryAssign(memberId){secEdit({kind:'human',member:memberId});}
function secretaryDelegate(talentId){secEdit({kind:'ai',talent:talentId});}
function secEdit(it={}){
 const staff=secActive(),people=staff.map(t=>[t.id,(t.scope==='team'?'企业 · ':'私人 · ')+t.name+' · v'+t.version]);
 const kind=it.kind||'self';
 const choices=[['','请选择接收任务的同事'],...state.members.filter(m=>m.role!=='viewer').map(m=>[m.id,secPerson(m.id)])];
 openModal(it.id?'调整计划':'安排工作',`<form id="sec-edit" data-id="${it.id||''}">
 ${it.briefText?'<div class="dq-note">项目需求 · '+esc(it.briefText)+'<br>改为团队或其他类型时将移除项目背景。</div>':''}
 <div class="form-grid">
 ${field({name:'goal',label:'任务或会议主题',type:'textarea',rows:3,required:true,full:true},it.goal)}
 ${field({name:'kind',type:'select',options:Object.entries(secKinds),label:'安排方式'},kind)}
 ${field({name:'day',type:'date',label:'工作日期',required:true},it.day||secDate())}
 ${field({name:'time',type:'time',label:'计划时间 · '+state.me.timezone},it.time??(['ai','race'].includes(kind)?'':'09:00'))}
 ${field({name:'duration',type:'number',label:'预计分钟数',required:true},it.duration||45)}
 ${field({name:'member',type:'select',label:'负责人',required:true,full:true,options:choices},it.member)}
 ${field({name:'talent',type:'select',label:'执行岗位',full:true,options:[['','秘书自动匹配岗位模板'],...people]},it.talent)}
 ${field({name:'opponent',type:'select',label:'同题对照岗位',full:true,options:[['','请选择另一位在岗员工'],...people]},it.opponent)}
 ${field({name:'provider',type:'select',label:'执行模型',required:true,full:true,options:secModels()},it.provider||secProvider)}
 ${field({name:'acceptance',type:'textarea',rows:2,full:true,required:true,label:'交付要求'},it.acceptance||'提交可审阅的成果、依据和下一步，标明待核实信息。')}
 </div><div class="dq-note" id="sec-info"></div>${studioActions('保存待确认计划')}</form>`);
 const f=$('#sec-edit');
 function update(){
  const type=f.elements.kind.value,ai=['race','ai'].includes(type);
  f.elements.time.required=!ai;
  for(const [key,show] of Object.entries({talent:ai,member:type==='human',provider:ai,opponent:type==='race',acceptance:ai||type==='human'})){
   const el=f.elements[key];el.closest('.form-field').hidden=!show;el.disabled=!show;
  }
  const team=type==='meeting'||type==='human'||ai&&secStaff(f.elements.talent.value)?.scope==='team';
  const lead=secStaff(f.elements.talent.value);
  f.elements.talent.required=type==='race';
  if(it.direct)f.elements.kind.disabled=f.elements.talent.disabled=true;
  f.elements.opponent.required=type==='race';
  for(const option of f.elements.opponent.options){
   const p=secStaff(option.value);
   option.disabled=!!(p&&lead&&(p.id===lead.id||p.scope!==lead.scope||p.project!==lead.project));
   if(option.disabled&&option.selected)f.elements.opponent.value='';
  }
  for(const option of f.elements.provider.options){
   option.disabled=!!(team&&state.studio.models.find(m=>m.id===option.value)?.personal);
   if(option.disabled&&option.selected)f.elements.provider.value='';
  }
  $('#sec-info').textContent=(it.direct?'一对一交付 · '+(it.directName||secResponsible(it))+'。':'')+(team?'批准后全公司可见。':'仅自己可见。')+(ai?'时间留空可异步处理。批准后立即排队，填写时间仅供日程参考。':'')+(type==='race'?'两个岗位使用同一通道，各执行一次。需要两位同归属、同项目的在岗员工。':'');
 }
 if(!it.id&&!it.time&&!['ai','race'].includes(kind)){
  const periods=secItems().filter(i=>i.time).map(i=>[i.time,i.duration]).concat(secDayMeetings().map(m=>[secTimeFor(m.start),m.duration]),[['12:00',90]]);
  let t=9*60;
  for(const [slot,duration] of periods.sort(([a],[b])=>a.localeCompare(b))){
   const [hour,minute]=slot.split(':').map(Number),start=hour*60+minute;
   if(t+45>start&&t<start+duration)t=start+duration;
  }
  if(t+45<=1440)f.elements.time.value=String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');
 }
 f.addEventListener('change',update);update();
}
function secOpenJob(j){
 if(!j)return toast('未找到任务，请刷新。');
 studioIdentity=state.me.id;studioRoom=j.room;dqLane=j.lane;
 dqDetail(j,secRoom(j.room));
}
function secCompare(jobs){
 if(jobs.length!==2)return toast('未找到两份对照任务，请刷新后重试。');
 const can=dqManage(secRoom(jobs[0].room)),judged=jobs[0].judged;
 const ready=jobs.every(j=>['REVIEW','ACCEPTED','REJECTED','REVISION'].includes(j.status));
 const opts=jobs.flatMap((j,i)=>['REVIEW','ACCEPTED'].includes(j.status)&&!j.mismatch?.length?[[j.id,'方案 '+(i?'B':'A')]]:[]);
 openModal('同题赛马 · '+(judged?'已评选':'对照评审'),`<div class="dq-detail">
 <p>${esc(jobs[0].goal)}</p><div class="dq-note">统一验收条件 · ${esc(jobs[0].acceptance)}<br>同一模型，顺序随机。赛马记胜负，交付需分别验收。${jobs[0].lane==='demo'?'本地模拟仅演练流程。':''}</div>
 ${jobs.map((j,i)=>`<h3>方案 ${i?'B':'A'} ${secTag(j.status)} ${judged?esc(j.talent.name)+(judged.winner===j.id?' · 胜出':''):''}</h3><pre>${esc(j.text||j.error||'尚未产出')}</pre><small>${dqToken(j)} · ${j.seconds??'–'} 秒</small>${secAction('查看任务与验收','job',j.id)}`).join('')}
 ${judged?'<p>评选依据 · '+esc(judged.reason)+'</p>':can&&ready&&opts.length?`<form id="sec-judge" data-a="${jobs[0].id}" data-b="${jobs[1].id}">
 ${field({name:'winner',label:'优胜方案',type:'select',required:true,options:[['','选出一份方案'],...opts]})}
 ${field({name:'reason',label:'评选理由',type:'textarea',rows:2,required:true})}${studioActions('记录胜负')}</form>`:'<p>两份交付就绪后，由本人或团队管理员评选。失败任务不计胜负。</p>'}</div>`);
}
function secDetail(it){
 if(secUnscheduled(it)||it.kind==='human'&&!it.member&&it.status==='DRAFT')return secEdit(it);
 if(it.status==='DRAFT'){
  const paid=['ai','race'].includes(it.kind)&&it.provider!=='demo',count=it.kind==='race'?2:1;
  const names=[it.talent,it.opponent].filter(Boolean).map(id=>secStaff(id)?.name).join(' / ');
  return openModal('确认安排',`<form id="sec-approve" data-id="${it.id}" class="dq-detail">
  <p>${esc(it.day+' '+(it.time||'异步')+' · '+secKinds[it.kind]+' · '+(names||secResponsible(it)))}</p><pre>${esc(it.goal)}</pre>
  ${it.briefText?'<p>项目需求 · '+esc(it.briefText)+'</p>':''}
  ${it.depends?'<p>本次派单将带入已验收的前序交付，最多 6000 字。</p>':''}
  ${['ai','race','human'].includes(it.kind)?'<p>验收条件 · '+esc(it.acceptance)+'</p>':''}
  ${['ai','race'].includes(it.kind)?'<div class="dq-note">批准后立即入队 · '+esc(studioTitle(it.provider))+' · '+count+' 次分配。计划时间仅用于日程。'+(it.scope==='private'&&state.secretary.personal.preference?'将带入私人偏好。':'')+'</div>':''}
  ${it.scope==='team'?'<label class="dq-check"><input type="checkbox" name="share" required>确认安排到团队空间，所有公司成员可见。</label>':''}
  ${it.conflict?'<label class="dq-check"><input type="checkbox" name="override" required>此时段有冲突，仍保留安排。</label>':''}
  ${paid?'<label class="dq-check"><input type="checkbox" name="confirm" required>确认提交给所选模型，可能产生费用。</label>':''}
  <div class="form-errors" role="alert"></div><div class="form-actions">${secAction('跳过','skip',it.id)}${secAction('调整','edit',it.id)}<button type="submit" class="btn primary">批准安排</button></div></form>`);
 }
 if(it.kind==='race')return secCompare(secJobs(it));
 if(it.kind==='ai')return secOpenJob(secJobs(it)[0]);
 if(it.kind==='human')return form('tasks',find('tasks',it.record));
 if(it.kind==='meeting')return discussionOpen(it.record);
 openModal('私人行程',`<div class="dq-detail"><h3>${esc(it.goal)}</h3><p>${it.day} ${it.time} · ${it.duration} 分钟</p>${it.status==='PLANNED'?secAction('标记完成','finish',it.id,'primary'):secTag(it.status)}</div>`);
}
async function secSave(action,body,f){
 if(pending)return;
 const submit=f?.querySelector('[type=submit]'),error=f?.querySelector('.form-errors');
 pending=true;if(submit)submit.disabled=true;
 try{
  const actor=state.me.id,reply=await post('secretary/'+action,body);
  if(state?.me.id!==actor)return;
  if(action==='plan'){secDraft='';secGrant=false;secFilter='all';secPlanner='';search='';}
  if(['draft','edit'].includes(action)){secDay=reply.day;secFilter='all';}
  modal.close();await refresh();
  if(!state||state.me.id!==actor)return;
  if(action==='plan'&&reply.existing){secPickVersion(reply.existing);return toast('已打开已有方案，本次未调用模型');}
  if(action==='plan'&&body.newVersionOf&&reply.items[0]?.brief){
   secPickVersion(reply.items[0].brief);
   return toast(reply.fallback?'模型回复格式不符，本地拆解已存为备选。':'已生成备选方案，主方案仍保留。');
  }
  if(action==='primary'){secPickVersion(reply.main);return toast('已切换主方案，已安排事项保留');}
  if(action==='draft'){if(route!=='home')location.hash='home';}
  toast(reply.fallback?'模型回复格式不符，已按本地规则规划，请逐项确认。':({plan:'已生成 '+reply.items?.length+' 项计划',recruit:'已招募 '+reply.count+' 个岗位，等待批准派单',approve:'已批准',skip:'已跳过',finish:'已完成',draft:'已放入今日工作，等待确认',edit:'计划已调整',settings:'已更新秘书设置'})[action]);
 }catch(e){if(action==='plan'&&f&&e.status&&e.status<500&&e.status!==409)f.dataset.request='';if(error?.isConnected)error.textContent=e.message;else toast(e.message);}
 finally{pending=false;if(submit)submit.disabled=false;}
}
document.addEventListener('input',e=>{
 if(e.target.closest('#sec-plan')&&e.target.name==='list'){
  secDraft=e.target.value;e.target.form.dataset.request='';
  if(secGrant||$('#sec-plan [name=confirm]')?.checked){secGrant=false;$('#sec-permits').innerHTML=secPermissions();}
  secUpdateRepeat();
 }
});
document.addEventListener('change',e=>{
 const el=e.target;
 if(el.id==='sec-day'&&el.value){secGrant=false;secDay=el.value;secFilter='all';return shell();}
 if(el.closest('#sec-plan')){
  el.form.dataset.request='';
  if(el.name==='smart'){secPlanner=el.value;secGrant=false;$('#sec-permits').innerHTML=secPermissions();}
  if(el.name==='provider'){secProvider=el.value;secGrant=false;$('#sec-permits').innerHTML=secPermissions();}
  if(el.name==='allowAuto')secGrant=el.checked;
  secUpdateRepeat();
 }
});
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-action^="sec-"]');if(!b||pending||!state)return;
 const {action,id}=b.dataset,it=secItem(id);
 switch(action.slice(4)){
  case 'example':$('#sec-plan').dataset.request='';secGrant=false;$('#sec-permits').innerHTML=secPermissions();secDraft='调研美国 AI 客服市场\n下午三点开产品会议\n准备英文客户介绍';$('#sec-plan textarea').value=secDraft;secUpdateRepeat();$('#sec-plan textarea').focus();break;
  case 'today':secGrant=false;secDay='';secFilter='all';return shell();
  case 'filter':secFilter=id;secPreviews.clear();return shell();
  case 'company':return document.querySelector('.sec-switch')?.click();
  case 'recruit':return secRecruit(id);
  case 'preview':return secPickVersion(id);
  case 'preview-detail':return openModal('备选草稿',`<div class="dq-detail"><p>${esc(secResponsible(it))} · ${esc(it.goal)}</p><pre>${esc(it.acceptance)}</pre><small>切换为主方案后可核对并批准。</small></div>`);
  case 'primary':{
   const plan=secPlanFor(id);if(!plan)return;
   return secSave('primary',{brief:id,previous:plan.main,day:plan.day});
  }
  case 'show-main':secDraft='';secPlanner='';secGrant=false;return secPickVersion(id);
  case 'another':{
   const form=$('#sec-plan'),plan=secDuplicate(form.elements.list.value);
   if(!plan||plan.main!==id)return;
   const last=plan.versions[plan.versions.length-1].brief;
   if(form.elements.confirm&&!form.elements.confirm.checked){
    form.elements.confirm.required=true;form.reportValidity();return;
   }
   form.dataset.alternative=last;
   form.requestSubmit();delete form.dataset.alternative;
   return;
  }
  case 'pref':return secPreferences(false);
  case 'policy':return secPreferences(true);
  case 'report':return secReport(false);
  case 'enterprise':return secReport(true);
  case 'publish':{
   const selected=secItems().filter(x=>x.scope==='team'&&x.status==='LINKED');
   const rows=done=>selected.filter(x=>['ACCEPTED','DONE'].includes(secStatus(x))===done).map(i=>i.goal).join('\n');
   form('updates',{done:rows(true),next:rows(false)});
   $('#entity-form').insertAdjacentHTML('afterbegin','<div class="dq-note">只预填团队事项，保存后全员可见。请核对并补充。</div>');return;
  }
  case 'new':return secEdit();
  case 'race':{
   const active=secActive();
   const first=active.find(a=>active.some(b=>a.id!==b.id&&a.scope===b.scope&&a.project===b.project));
   if(!first)return openModal('准备两位候选人','<p class="detail-description">赛马需要两名同属个人或企业、聘用项目一致且有剩余次数的在岗智能体。可先试用两个岗位，再用同一题目对照考核。</p><div class="form-actions"><a href="#talents" data-action="tv-market" class="btn primary">去人才市场招募</a></div>');
   const second=active.find(b=>first.id!==b.id&&first.scope===b.scope&&first.project===b.project);
   return secEdit({kind:'race',talent:first.id,opponent:second.id});
  }
  case 'edit':return secEdit(it);
  case 'assign':return secretaryAssign(id);
  case 'detail':return secDetail(it);
  case 'compare':{
   const j=secJob(id);
   if(j?.race)return secCompare(secRoom(j.room).jobs.filter(other=>other.race===j.race).reverse());
   return;
  }
  case 'job':return secOpenJob(secJob(id));
  case 'skip':case 'finish':case 'approve':return secSave(action.slice(4),{id,version:it.version});
 }
});
document.addEventListener('submit',async e=>{
 const f=e.target;if(!f.id?.startsWith('sec-'))return;
 e.preventDefault();if(pending)return;
 const data=Object.fromEntries(new FormData(f)),id=f.dataset.id;
 if(f.id==='sec-plan'){
  const duplicate=secDuplicate(data.list);
  if(duplicate&&!f.dataset.alternative){
   secDraft='';secPlanner='';secGrant=false;
   return secPickVersion(duplicate.main);
  }
  f.dataset.request||=dqRequestId();
  const requestId=f.dataset.request;
  return secSave('plan',{...data,day:secDate(),requestId,newVersionOf:f.dataset.alternative,confirm:!!data.confirm,allowAuto:!!data.allowAuto},f);
 }
 if(f.id==='sec-edit')return secSave(id?'edit':'draft',{...data,id,version:secItem(id)?.version,duration:Number(data.duration)},f);
 if(f.id==='sec-recruit')return secSave('recruit',{brief:id,day:secDate(),versions:JSON.parse(f.dataset.versions)},f);
 if(f.id==='sec-approve')return secSave('approve',{id,version:secItem(id).version,share:!!data.share,override:!!data.override,confirm:!!data.confirm},f);
 if(f.id==='sec-settings')return secSave('settings',{...data,scope:f.dataset.scope,limit:Number(data.limit)},f);
 if(f.id==='sec-judge'){
  pending=true;
  try{
   const j=secJob(data.winner);
   await post('dispatch/'+j.room+'/judge',{...data,loser:f.dataset.a===j.id?f.dataset.b:f.dataset.a});
   modal.close();await refresh();toast('胜负已记录，请分别验收交付。');
  }catch(ex){$('.form-errors',f).textContent=ex.message;}finally{pending=false;}
 }
});
setInterval(async()=>{
 if(!state||route!=='home'||pending||pollBusy||modal.open||secretaryBusy()||!state.secretary||document.activeElement?.id==='search')return;
 if(!state.studio.rooms.some(r=>r.jobs.some(j=>['RUNNING','QUEUED'].includes(j.status))))return;
 pollBusy=true;try{await refresh();}catch{}finally{pollBusy=false;}
},3000);
