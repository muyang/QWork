'use strict';
// Jobs share a room's visibility, never its unreviewed conversation history.
const dispatchStatus={QUEUED:'排队中',RUNNING:'执行中',REVIEW:'待验收',ACCEPTED:'已通过',REVISION:'待修订',REJECTED:'已否决',CANCELLED:'已取消',INTERRUPTED:'已中断',BLOCKED:'已阻塞',FAILED:'执行失败'};
const dispatchCase={general:'通用任务',growth:'获客决策',outreach:'海外营销',release:'发布与值班',office:'日常办公'};
const dispatchDecision={accept:'通过',revise:'退回修订',reject:'否决'};
const dispatchBias={none:'无偏差',preference:'个人偏好',standard:'质量标准',direction:'方向选择'};
const dispatchLane={demo:'本地模拟',live:'真实执行'};
let dqLane='demo',dqFilter='all';
function resetDispatch(){dqLane='demo';dqFilter='all';}
const dqManage=r=>writable()&&(r.scope==='private'||admin());
const dqModels=(room,lane)=>state.studio.models.filter(m=>m.configured&&m.allowed&&m.enabled&&
 (lane==='demo'?m.id==='demo':m.kind==='text')&&(!m.personal||room.scope==='private'));
const dqLabel=j=>dispatchCase[j.case]||j.case;
const dqSummary=j=>j.goal.replace(/\s+/g,' ').slice(0,60);
const dqToken=j=>j.agents.length&&j.agents.every(a=>Number.isInteger(a.tokens))?
 j.agents.reduce((n,a)=>n+a.tokens,0).toLocaleString()+' tokens':'未回报用量';
const dqOpt=(options,val)=>Object.entries(options).map(([id,label])=>`<option value="${esc(id)}" ${id===val?'selected':''}>${esc(label)}</option>`).join('');
const dqTags=j=>tag(dispatchStatus[j.status],({ACCEPTED:'green',REVIEW:'orange',RUNNING:'purple',BLOCKED:'orange',FAILED:'orange'})[j.status]||'');
const dqScope=r=>r.scope==='private'?'仅自己可见':'团队全员可见';
const dqRequest=(r,action,data)=>post('dispatch/'+r.id+'/'+action,data);
const dqWhen=j=>j.status==='QUEUED'&&Date.parse(j.due)>Date.now()?'最早 '+stamp(j.due):stamp(j.created);
const dqRoutes=j=>j.mode==='crew'?'并行 · '+studioTitle(j.routes.researcher)+'（研究） + '+studioTitle(j.routes.writer)+'（撰写） → '+studioTitle(j.routes.lead)+'（统筹）':'统筹 · '+studioTitle(j.routes.lead);
const dqRequestId=()=>crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
const dqRules=mem=>mem.rules.length?'<ol>'+mem.rules.map(v=>'<li>'+esc(v)+'</li>').join('')+'</ol>':'<p>尚未设置规则</p>';
function dispatchPage(){
 const rooms=state.studio.rooms;
 const room=activeRoom()||rooms[0];studioRoom=room?.id||'';
 if(!room)return `<section class="dq-panel studio-empty">${icon('ai')}<h2>先建一个会话，作为任务的工作空间</h2>
 <p>个人试用可以选私有会话。团队会话中的任务和复盘对全员可见。</p>${writable()?btn('新建会话','studio-create','plus','primary'):''}</section>`;
 if(state.studio.demo)dqLane='demo';
 const jobs=room.jobs.filter(j=>j.lane===dqLane),mem=room.memory[dqLane],all=rooms.flatMap(r=>r.jobs);
 const reviews=all.filter(j=>j.status==='REVIEW'&&j.lane===dqLane);
 const counts={all:jobs.length,active:jobs.filter(j=>['RUNNING','QUEUED'].includes(j.status)).length,
  REVIEW:jobs.filter(j=>j.status==='REVIEW').length,ACCEPTED:jobs.filter(j=>j.status==='ACCEPTED').length};
 const visible=jobs.filter(j=>(dqFilter==='all'||(dqFilter==='active'?['QUEUED','RUNNING'].includes(j.status):j.status===dqFilter))&&matching(j.goal,j.acceptance,dqLabel(j)));
 const pendingElsewhere=reviews.find(j=>j.room!==room.id);
 const tabs={all:'全部',active:'执行队列',REVIEW:'待验收',ACCEPTED:'已通过'};
 const links=rooms.map(r=>{const n=r.jobs.filter(j=>j.lane===dqLane&&j.status==='REVIEW').length;return `<option value="${r.id}" ${room.id===r.id?'selected':''}>${esc((r.scope==='private'?'私有':'团队')+' · '+r.title+(n?'  ('+n+' 待验收)':''))}</option>`;}).join('');
 return `<section class="dq-tools"><select id="dq-room" aria-label="调度会话">${links}</select>
 <span>${dqScope(room)}</span>
 <div class="dq-mode">${Object.entries(dispatchLane).filter(([k])=>k==='demo'||!state.studio.demo).map(([k,v])=>{
  const n=all.filter(j=>j.lane===k&&j.status==='REVIEW').length;
  return `<button aria-pressed="${k===dqLane}" data-action="dq-lane" data-id="${k}">${v}${n?' · '+n+' 待验收':''}</button>`;}).join('')}</div>
 ${btn('刷新','studio-refresh','refresh','small')}</section>
 <div class="dq-layout"><main class="dq-panel"><div class="dq-strip">${Object.entries(tabs).map(([k,v])=>`<button data-action="dq-filter" data-id="${k}" aria-pressed="${dqFilter===k}">${v} <b>${counts[k]}</b></button>`).join('')}</div>
 ${visible.map(j=>`<button class="dq-row" data-action="dq-detail" data-id="${j.id}">
 <span class="dq-dot">${icon(j.mode==='crew'?'team':'ai')}</span><span class="dq-main"><strong>${esc(dqSummary(j))}</strong>
 <small>${esc(dqLabel(j))} · ${studioModes[j.mode]} · ${esc(memberName(j.author))} · ${dqWhen(j)}${j.priority==='high'?' · 高优先级':''}</small>
 ${j.error?`<small class="dq-issue">${esc(j.error)}</small>`:j.mismatch?.length||Object.keys(j.conflicts||{}).length?`<small class="dq-issue">${j.mismatch?.length?'独立校验未通过':'存在字段分歧'}</small>`:j.depends?'<small>前序 · '+esc(dqSummary(jobs.find(p=>p.id===j.depends)).slice(0,28))+'</small>':''}</span>${dqTags(j)}${icon('chevron')}</button>`).join('')||
 (jobs.length?empty('没有符合条件的任务','search'):`<div class="dq-empty">${icon('ai')}<h2>交付第一件任务</h2><p>简单任务交给单模型。需要交叉核对时，启用三智能体。</p>
 <div class="dq-flow"><span>研究员<br>撰写人</span>${icon('arrow')}<span>统筹汇总</span>${icon('arrow')}<span>人工验收</span></div>
 ${writable()?btn('新建调度任务','dq-new','plus','primary'):''}</div>`)}
 <div class="dq-foot">${dqLane==='demo'?'固定模板仅演练流程，模拟记录与真实记录隔离。':'仅生成内部草稿，任何对外操作需另行处理。'}
 ${pendingElsewhere?btn('其他会话有待验收任务 ↗','dq-other','','small',`data-id="${pendingElsewhere.room}"`):''}</div></main>
 <aside class="dq-aside"><section class="dq-panel"><header><h3>决策规则 · v${mem.version}</h3>${btn(dqManage(room)?'编辑':'历史','dq-rules','','small')}</header>
 ${mem.rules.length?dqRules(mem):'<p>记录你会在什么情况下叫停任务或要求复核。最多 10 条。</p>'}
 </section><section class="dq-panel"><header><h3>经验与技能</h3>${btn('复盘','dq-skills','','small')}</header>
 <p>${mem.patterns.filter(p=>p.status==='active').length} 条已启用 · ${mem.patterns.filter(p=>p.status==='candidate').length} 条候选</p>
 <p>3 次独立复盘 → 新任务试用 → 人工确认</p></section>
 <section class="dq-panel"><header><h3>岗位积分</h3>${btn('验收记录','dq-log','','small')}</header>
 ${Object.entries(roleTitle).map(([key,v])=>`<div class="dq-credit">${v}<small>${mem.recovery[key]?.status==='pending'?'恢复观察 '+mem.recovery[key].progress+'/2':''}</small><b>${mem.credits[key]}</b></div>`).join('')}<p>仅供复盘，不改变调用权限。</p>
 </section></aside></div>`;
}

function dqNew(previous,trial=''){
 const r=activeRoom();if(!r)return createRoomModal();
 const mem=r.memory[dqLane],models=dqModels(r,dqLane);
 if(!models.length)return openModal('当前没有可用通道','<p class="detail-description">请检查当前账号权限和模型配置。个人执行器只在私有会话中使用。也可切换到本地模拟演练。</p><div class="form-actions">'+btn('知道了','close-modal')+'</div>');
 const choices=Object.fromEntries(models.map(m=>[m.id,m.name+' · '+m.model]));
 const candidates=mem.patterns.filter(p=>p.status==='candidate'&&p.count>=3&&!p.verified);
 const parents=r.jobs.filter(j=>j.lane===dqLane&&['QUEUED','RUNNING','REVIEW','ACCEPTED'].includes(j.status));
 const deps=[['','无前序任务'],...parents.map(j=>[j.id,dispatchStatus[j.status]+' · '+dqSummary(j)])];
 const modes=[['single','单模型 · 1 次分配'],...(state.studio.crew?[['crew','三智能体 · 3 次分配']]:[])];
 const roles=Object.entries(roleTitle).map(([key,title])=>`<div class="form-field" data-role="${key}"><label for="dq-${key}">${title}</label><select name="${key}" id="dq-${key}">${dqOpt(choices,previous?.routes[key])}</select></div>`).join('');
 const suggestions=Object.entries(dispatchCase);
 const hires=secActive().filter(t=>t.scope===r.scope&&(!t.project||t.project===r.project));
 const jobs=[['','常规执行，不使用聘用次数'],...hires.map(t=>[t.id,t.name+' · v'+t.version+(t.remaining==null?'':' · 剩余 '+(t.remaining-t.reserved)+' 次')])];
 openModal(previous?'修订后重新派单':'新建调度任务',`<form id="dq-create" data-request="${dqRequestId()}" data-source="${previous?.id||''}">
 <div class="dq-note">${esc(r.title)} · ${dqScope(r)} · ${dispatchLane[dqLane]}<br>带入任务、验收条件、规则、所选岗位与前序。不会读取聊天历史。</div>
 ${previous?.review?'<p class="dq-warn">上次验收 · '+esc(previous.review.reason)+'。请在任务中写明需要的修改。</p>':''}
 <div class="form-grid">${field({name:'case',label:'业务场景',type:'select',options:suggestions},previous?.case||'general')}
 ${field({name:'mode',label:'协作方式',type:'select',options:modes},previous?.mode||'single')}
 ${hires.length?field({name:'talent',label:'执行岗位 · 每项调度消耗一次聘用次数，含模拟',type:'select',full:true,options:jobs},previous?.talent?.id):''}
 ${previous?.talent&&!hires.some(t=>t.id===previous.talent.id)?'<p class="dq-warn">原岗位当前不可选，请核对新的执行方式。</p>':''}
 ${field({name:'goal',label:'任务与必要材料',type:'textarea',rows:4,full:true,required:true,placeholder:'例如，根据两组投放数据计算净获客成本，推荐渠道并列出假设。'},previous?.goal)}
 ${field({name:'acceptance',label:'验收条件',type:'textarea',rows:2,full:true,required:true,placeholder:'例如，扣除退款，列出公式。未获审批不得建议付款。'},previous?.acceptance)}
 ${roles}
 ${field({name:'priority',label:'优先级',type:'select',options:Object.entries(priorities)},previous?.priority||'normal')}
 ${field({name:'due',type:'datetime-local',label:'最早开始 · 本机时间，可留空',full:true})}
 ${field({name:'depends',label:'前序通过后执行 · 带入前 6000 字',type:'select',full:true,options:deps},previous?.depends)}
 ${!previous&&candidates.length?field({name:'trial',label:'试用候选检查条件',type:'select',full:true,options:[['','不试用'],...candidates.map(p=>[p.id,p.guardrail])]},trial):''}
 </div><details class="dq-more" ${Object.keys(previous?.expected||{}).length?'open':''}><summary>独立校验 · 可选，预期值不发送给模型</summary>
 ${field({name:'expected',type:'textarea',label:'每行一个英文字段=预期值，最多 12 行',rows:3,placeholder:'SEVERITY=P1\nOWNER=ENGINEER'},Object.entries(previous?.expected||{}).map(([k,v])=>k+'='+v).join('\n'))}
 <p>请在验收条件里要求结果按行输出 KEY=值。缺失、重复或不一致会阻止通过。团队成员仍能看到预期值。</p></details>
 <details class="dq-more"><summary>本次带入 · 规则 v${mem.version} 和 ${mem.patterns.filter(p=>p.status==='active').length} 条技能</summary>
 ${dqRules(mem)}${mem.patterns.filter(p=>p.status==='active').map(p=>'<p>'+esc(p.guardrail)+'</p>').join('')}</details>
 ${dqLane==='live'?'<label class="dq-check"><input type="checkbox" name="confirm" required>我确认将以上材料交给所选通道，可能产生费用。等待期间服务重启后仍会执行。</label>':'<p class="studio-hint">仅运行本地模板，不联网，不计费。</p>'}
 ${studioActions('加入队列')}</form>`);
 const form=$('#dq-create');
 function setMode(){
  for(const el of form.querySelectorAll('[data-role]'))el.hidden=el.dataset.role!=='lead'&&form.elements.mode.value!=='crew';
 }
 form.elements.mode.addEventListener('change',setMode);setMode();
}

function dqReview(j,r){
 const roles=[['','不归因'],...Object.keys(j.routes).map(k=>[k,roleTitle[k]])];
 const options=Object.entries(dispatchDecision).filter(([k])=>k!=='accept'||!j.mismatch?.length);
 const trial=r.memory[j.lane].patterns.find(p=>p.id===j.trial&&p.status==='candidate'&&!p.verified);
 return `<form id="dq-review" data-id="${j.id}"><h3>验收决定</h3><div class="form-grid">
 ${field({name:'decision',type:'select',label:'结论',options})}
 ${field({name:'deviation',type:'select',label:'偏差',options:Object.entries(dispatchBias)})}
 ${field({name:'reason',type:'textarea',rows:2,label:'判断依据',required:true,full:true,placeholder:'写明符合或遗漏了哪一项要求，最多 500 字。'})}
 </div>
 ${j.needsCheck?'<label class="dq-check"><input type="checkbox" name="checked">通过前，我已核对上方的字段分歧。</label>':''}
 ${trial&&j.context.version===r.memory[j.lane].version?'<label class="dq-check"><input type="checkbox" name="verify">此次试用有效，计为独立验证。仅通过时勾选。</label>':''}
 <details class="dq-more"><summary>记录经验与贡献 · 可选</summary>
 <div class="form-grid">
 ${field({name:'fault',type:'select',label:'首次引入错误',options:roles})}
 ${field({name:'correction',type:'select',label:'发现并纠正',options:roles})}
 ${field({name:'pitfall',type:'textarea',rows:2,label:'问题或潜在风险 · 最多 300 字',full:true})}
 ${field({name:'guardrail',type:'textarea',rows:2,label:'下次检查条件 · 相同文本累计证据',full:true})}
 </div><p>风险和检查条件请成对填写。偏好与方向变化不扣分。首错与纠正需归属不同岗位。</p>
 ${r.memory[j.lane].patterns.filter(p=>p.status==='candidate').slice(0,5).map(p=>btn('沿用 · '+p.guardrail.slice(0,34),'dq-reuse','','small',`data-id="${p.id}"`)).join('')}
 </details>${studioActions('提交验收')}</form>`;
}
const dqCredit=e=>Object.entries(e.delta).map(([k,v])=>roleTitle[k]+' '+(v>0?'+':'')+v).join(' · ');
function dqEvent(e){
 return `<article class="dq-entry"><strong>${dispatchDecision[e.decision]} · ${dispatchBias[e.deviation]}</strong>
 <small>${esc(memberName(e.by))} · ${stamp(e.at)}</small>
 <p>${esc(e.reason)}</p><p>${dqCredit(e)}${e.fault?' · 首错 '+roleTitle[e.fault]:''}${e.correction?' · 纠正 '+roleTitle[e.correction]:''}</p>
 ${e.pitfall?'<p>风险 · '+esc(e.pitfall)+'<br>下次检查 · '+esc(e.guardrail)+'</p>':''}
 ${e.verify?'<p>已验证试用技能</p>':''}${e.recovery?'<p>'+esc(e.recovery)+'</p>':''}</article>`;
}
function dqDetail(j,r){
 const can=dqManage(r),conflicts=Object.entries(j.conflicts||{}),checks=Object.entries(j.expected||{});
 const result=j.text?'<h3>最终交付</h3><pre>'+esc(j.text)+'</pre>':'';
 const parent=r.jobs.find(v=>v.id===j.depends),source=r.jobs.find(v=>v.id===j.revision);
 openModal('调度任务 · '+dqLabel(j),`<div class="dq-detail">
 <div class="detail-meta">${dqTags(j)} ${tag(dispatchLane[j.lane])} ${esc(memberName(j.author))} · ${stamp(j.created)}</div>
 ${j.race?btn(j.judged?'查看赛马结果':'对照评审','sec-compare','','small',`data-id="${j.id}"`):''}
 ${j.talent?'<p>执行岗位 · '+esc(j.talent.name)+' · v'+j.talent.version+'</p>':''}
 ${j.personalPreference?'<details class="dq-more"><summary>本次私人偏好</summary><p>'+esc(j.personalPreference)+'</p></details>':''}
 <h3>任务与材料</h3><pre>${esc(j.goal)}</pre><h3>验收条件</h3><p>${esc(j.acceptance)}</p>
 <small>${esc(dqRoutes(j))} · ${esc(Object.values(j.models).join('、'))}</small>
 <small>${priorities[j.priority]} · 最早 ${stamp(j.due)}${j.seconds!=null?' · '+j.seconds+' 秒 · '+dqToken(j):''}</small>
 ${parent?btn('查看前序 · '+dqSummary(parent).slice(0,22),'dq-detail','','small',`data-id="${parent.id}"`):''}
 ${source?btn('查看修订来源','dq-detail','','small',`data-id="${source.id}"`):''}
 <details class="dq-more"><summary>规则快照 v${j.context.version} · ${j.context.skills.length} 条已启用技能</summary>${dqRules(j.context)}
 ${j.context.skills.map(v=>'<p>'+esc(v)+'</p>').join('')}
 ${j.context.experiment?'<p>试用 · '+esc(j.context.experiment)+'</p>':''}</details>
 ${j.error?'<p class="dq-warn">'+esc(j.error)+'</p>':''}
 ${result}
 ${checks.length?`<div class="dq-note">独立校验 · ${result?j.mismatch?.length?'未通过':'已通过':'等待输出'}${checks.map(([k,v])=>'<div>'+esc(k)+'='+esc(v)+(j.mismatch?.includes(k)?' · 不匹配':'')+'</div>').join('')}</div>`:''}
 ${conflicts.length?`<div class="dq-warn">${j.needsCheck?'请核对关键字段分歧':'其他草稿差异 · 仅供参考'}${conflicts.map(([k,v])=>'<p>'+esc(k)+' · '+Object.entries(v).map(([role,val])=>roleTitle[role]+' '+esc(val)).join(' / ')+'</p>').join('')}</div>`:''}
 ${j.agents.filter(a=>a.role!=='lead').map(a=>`<details class="dq-more"><summary>${roleTitle[a.role]} · ${esc(studioTitle(a.provider))} · 查看草稿</summary><pre>${esc(a.text)}</pre></details>`).join('')}
 ${j.review?dqEvent(j.review):''}
 ${j.status==='REVIEW'?(can?dqReview(j,r):'<p>等待负责人或管理员验收。</p>'):''}
 ${j.status==='QUEUED'&&(can||j.author===state.me.id)?btn('取消排队','dq-cancel','','danger',`data-id="${j.id}"`):''}
 ${writable()&&['REVISION','BLOCKED','CANCELLED','INTERRUPTED','FAILED'].includes(j.status)?btn('核对并重新派单','dq-revise','edit','primary',`data-id="${j.id}"`):''}
 ${writable()&&j.status==='ACCEPTED'?btn('摘录到团队知识库','dq-share','docs','',`data-id="${j.id}"`):''}
 </div>`);
}
function dqRulesModal(r,m){
 const can=dqManage(r);
 openModal('决策规则 · '+dispatchLane[dqLane],`<div class="dq-detail"><p>${dqScope(r)} · 当前版本 v${m.version}。改版会暂停已启用技能，旧版本排队任务将被阻止。已发出的任务不受影响。</p>
 ${can?`<form id="dq-rules-form" data-version="${m.version}">
 ${field({name:'rules',label:'每行一条 · 最多 10 条，每条 200 字',type:'textarea',rows:6,placeholder:'预算超过 250 美元时先申请审批。\n没有可核对来源的数字须标为假设。'},m.rules.join('\n'))}
 ${studioActions('保存新版本')}</form>`:dqRules(m)}
 <h3>版本记录</h3>${m.history.map(h=>`<article class="dq-entry"><small>v${h.version} · ${esc(memberName(h.by))} · ${stamp(h.at)}</small>${dqRules(h)}${can&&m.version!==h.version?btn('载入旧版供编辑','dq-restore','','small',`data-id="${h.version}"`):''}</article>`).join('')||'<p>暂无历史版本</p>'}</div>`);
}
function dqSkills(r,m){
 const actions={pause:'规则变更，暂停',promote:'启用',retire:'停用'};
 openModal('经验与技能 · '+dispatchLane[dqLane],`<section class="dq-detail">
 <p>在验收里写下风险和下次检查条件。相同条件累计 3 个独立任务后，在新任务上试用。明确验证通过后，负责人可确认启用。</p>
 ${m.patterns.map(p=>`<article class="dq-entry">
 ${tag(({active:'已启用',candidate:'候选',retired:'已停用'})[p.status],p.status==='active'?'green':'purple')}
 <b>${p.count} 次独立复盘 · ${p.verified?'已验证':'尚未验证'}</b><p>${esc(p.guardrail)}</p>
 <small>风险 · ${esc(p.pitfall)}</small><small>初次验收条件 · ${esc(p.acceptance)}</small>
 <details class="dq-more"><summary>查看证据与试用记录</summary>
 ${[...p.jobs,p.verifyJob].filter(Boolean).map(id=>btn((id===p.verifyJob?'试用 · ':'复盘 · ')+dqSummary(r.jobs.find(j=>j.id===id)).slice(0,28),'dq-detail','','small',`data-id="${id}"`)).join('')}</details>
 ${m.skillHistory.filter(h=>h.id===p.id).map(h=>'<small>'+actions[h.action]+' · v'+h.version+' · '+esc(memberName(h.by))+' · '+stamp(h.at)+'</small>').join('')}
 ${p.status==='candidate'&&p.count>=3&&!p.verified&&writable()?btn('在新任务试用','dq-trial','','small primary',`data-id="${p.id}"`):''}
 ${dqManage(r)&&p.status==='candidate'&&p.verified?btn('确认启用','dq-promote','','small primary',`data-id="${p.id}"`):''}
 ${dqManage(r)&&p.status!=='retired'?btn('停用','dq-retire','','small',`data-id="${p.id}"`):''}
 </article>`).join('')||empty('尚无复盘记录')}</section>`);
}

function dqSignals(m){
 const recent=m.events.filter(e=>e.taskVersion===m.version).slice(0,30);
 const groups=new Map();
 for(const e of recent){
  const key=[e.case,e.deviation,e.by].join('/');
  if(!groups.has(key))groups.set(key,[]);
  groups.get(key).push(e);
 }
 const notices=[];
 for(const events of groups.values()){
  const e=events[0];
  if(e.deviation==='none'||new Set(events.map(v=>v.root)).size<2)continue;
  const results=new Set(events.map(v=>v.decision));
  notices.push(`<article class="dq-entry"><b>${esc(memberName(e.by))} · ${esc(dispatchCase[e.case]||e.case)} · ${dispatchBias[e.deviation]}</b>
   <p>${results.size>1?'同类判断出现不同结论，请确认适用条件。':'多次出现相同偏差，请核对是否需要调整规则或验收标准。'}</p>
   ${events.slice(0,3).map(v=>'<small>'+dispatchDecision[v.decision]+' · '+esc(v.reason)+'</small>').join('')}</article>`);
 }
 return notices.length?'<h3>待确认的判断 · 当前规则版本最近 30 条</h3>'+notices.join('')+'<p>按验收人、场景和偏差归组，不自动修改规则。</p>':'';
}

document.addEventListener('change',e=>{
 if(e.target.id!=='dq-room')return;
 studioRoom=e.target.value;dqFilter='all';search='';studioSwitch();
});
document.addEventListener('click',async e=>{
 const button=e.target.closest('[data-action^="dq-"]');
 if(!button||pending)return;
 const {action,id}=button.dataset,r=activeRoom(),m=r?.memory[dqLane],j=r?.jobs.find(j=>j.id===id);
 try{
  if(action==='dq-lane'){dqLane=id;dqFilter='all';search='';return studioSwitch();}
  if(action==='dq-filter'){dqFilter=id;return studioSwitch();}
  if(action==='dq-other'){studioRoom=id;dqFilter='REVIEW';search='';return studioSwitch();}
  if(action==='dq-new')return dqNew();
  if(action==='dq-revise')return dqNew(j);
  if(action==='dq-detail')return dqDetail(j,r);
  if(action==='dq-share')return shareModal(j);
  if(action==='dq-rules')return dqRulesModal(r,m);
  if(action==='dq-restore'){$('#field-rules').value=m.history.find(h=>String(h.version)===id).rules.join('\n');return $('#field-rules').focus();}
  if(action==='dq-skills')return dqSkills(r,m);
  if(action==='dq-trial')return dqNew(null,id);
  if(action==='dq-reuse'){$('#field-guardrail').value=m.patterns.find(p=>p.id===id).guardrail;return;}
  if(action==='dq-log')return openModal('验收记录 · '+dispatchLane[dqLane],`<div class="dq-detail">${dqSignals(m)}<h3>逐项复盘</h3><p>通过时统筹 +2，协作岗位 +1。首错改记 −1，纠正额外 +1。方向和偏好偏差不扣分。积分只供观察。</p>${m.events.map(v=>dqEvent(v)+btn('查看交付与验收标准','dq-detail','','small',`data-id="${v.job}"`)).join('')||empty('尚无验收记录')}</div>`);
  if(['dq-promote','dq-retire','dq-cancel'].includes(action)){
   const p=m.patterns.find(p=>p.id===id),cancel=action==='dq-cancel',promote=action==='dq-promote';
   return openModal(cancel?'取消排队':promote?'核对并启用技能':'确认停用技能',`<form class="dq-detail" id="dq-confirm" data-action-name="${action}" data-id="${id}">
   <p>${esc(cancel?j.goal:p.guardrail)}</p>
   ${promote?'<p>验收条件 · '+esc(p.acceptance)+'</p>'+dqRules(m)+'<label class="dq-check"><input type="checkbox" required>我已核对试用结果，确认该条件和当前规则一致。</label>':''}
   ${!cancel&&!promote?'<p>停用后不会再次注入。引用旧技能的排队任务会被阻止。</p>':''}
   ${studioActions(cancel?'确认取消':promote?'启用技能':'停用技能')}</form>`);
  }
 }catch(err){toast(err.message);}
});
document.addEventListener('submit',async e=>{
 const f=e.target;if(!f.id?.startsWith('dq-'))return;
 e.preventDefault();if(pending)return;
 const r=activeRoom(),m=r.memory[dqLane],data=Object.fromEntries(new FormData(f)),id=f.dataset.id;
 const submit=$('[type=submit]',f),err=$('.form-errors',f);
 pending=true;submit.disabled=true;err.textContent='';
 try{
  if(f.id==='dq-create'){
   const {lead,writer,researcher,mode,due,confirm,...rest}=data;
   const routes=mode==='crew'?{lead,writer,researcher}:{lead};
   const skills=m.patterns.filter(p=>p.status==='active').sort((a,b)=>a.id.localeCompare(b.id)).map(p=>p.guardrail);
   await dqRequest(r,'create',{...rest,mode,routes,requestId:f.dataset.request,version:m.version,skills,revision:f.dataset.source,
    confirm:!!confirm,due:due?new Date(due).toISOString():''});
   dqFilter='all';search='';
  }else if(f.id==='dq-review'){
   const job=r.jobs.find(j=>j.id===id);
   await dqRequest(r,'review',{...data,job:id,checked:!!data.checked,verify:data.verify?job.trial:''});
  }else if(f.id==='dq-rules-form'){
   await dqRequest(r,'rules',{lane:dqLane,version:Number(f.dataset.version),rules:data.rules.split('\n').map(v=>v.trim()).filter(Boolean)});
  }else if(f.id==='dq-confirm'){
   const act=f.dataset.actionName;
   if(act==='dq-cancel')await dqRequest(r,'cancel',{job:id});
   else await dqRequest(r,'skill',{id,version:m.version,lane:dqLane,action:act==='dq-promote'?'promote':'retire',confirmed:true});
  }
  modal.close();await refresh();toast(f.id==='dq-create'?'任务已加入队列':'已保存');
 }catch(ex){err.textContent=ex.message;}finally{pending=false;submit.disabled=false;}
});
setInterval(async()=>{
 if(route!=='ai'||!state||studioTab!=='dispatch'||modal.open||pending||pollBusy||document.activeElement?.matches('#dq-room,#search'))return;
 if(!state.studio.rooms.some(r=>r.jobs?.some(j=>['RUNNING','QUEUED'].includes(j.status))))return;
 pollBusy=true;try{await refresh();}catch{if(state)toast('调度同步失败，请手动刷新');}finally{pollBusy=false;}
},3000);
