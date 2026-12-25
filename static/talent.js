'use strict';

// Occupancy is derived only from visible assignments. No invented availability,
// ratings or private room lookups. This script can load before the shared shell.
const talentViews=(()=>{
 const terms={trial:'试用 · 3 次',once:'单次',project:'项目聘用',long:'长期聘用'};
 const ownership={private:'个人专属',team:'企业共享'};
 const outcomes={accept:'通过',revise:'退回修订',reject:'否决'};
 const palette=['#635ad9','#248b83','#497fc6','#c47248','#9f57a3','#68689e'];
 const ui={who:'',department:'',tab:'catalog',scope:'',view:'office',floor:0};
 const identity=()=>JSON.stringify([state?.me.id,state?.company?.id]);
 function syncIdentity(){
  if(ui.who!==identity())Object.assign(ui,{who:identity(),department:'',tab:'catalog',scope:'',view:'office',floor:0});
 }
 const staff=()=>state.talents?.staff||[];
 const catalog=()=>state.talents?.templates||[];
 const resource=(list,id)=>list.find(p=>p.id===id);
 const mayManage=p=>writable()&&(p.scope==='private'?p.owner===state.me.id:admin());
 const canDeploy=p=>p.status==='active'&&(p.remaining==null||p.remaining>p.reserved)&&
  (p.term!=='project'||state.projects.some(t=>t.id===p.project&&t.status!=='done'));
 const attr=id=>'data-id="'+esc(id)+'"';
 const short=(str,count=46)=>str.length>count?str.slice(0,count)+'…':str;
 const projects=()=>state.projects.filter(p=>p.status!=='done');
 const talentLink=label=>'<a class="btn primary" href="#talents" data-action="tv-market">'+icon('plus')+label+'</a>';
 const select=(key,title,values,current)=>`<select aria-label="${title}" data-tv-select="${key}">${values.map(([k,v])=>
  `<option value="${esc(k)}" ${k===current?'selected':''}>${esc(v)}</option>`).join('')}</select>`;
 function hash(s){return Array.from(s).reduce((n,c)=>(n*31+c.codePointAt(0))%65536,0);}
 function robot(p){
  const n=hash(p.template||p.id),fill=palette[hash(p.department)%palette.length];
  const face=n%3===0?'<path d="M18 25q2-4 4 0m4 0q2-4 4 0" stroke="#fff" stroke-width="2" fill="none" stroke-linecap="round"/>':
   '<rect x="18" y="21" width="3" height="6" rx="1.5" fill="white"/><rect x="27" y="21" width="3" height="6" rx="1.5" fill="white"/>';
  return `<svg class="tv-bot" viewBox="0 0 48 48" aria-hidden="true">
   <rect width="48" height="48" rx="15" fill="${fill}" fill-opacity=".11"/>
   <path d="M12 48q0-13 12-13t12 13" fill="${fill}"/><path d="M20 37l4 6 4-6" fill="white"/>
   <path d="M24 14V8" stroke="${fill}" stroke-width="2"/><circle cx="24" cy="8" r="2.6" fill="${fill}"/>
   <rect x="6" y="21" width="36" height="9" rx="3" fill="${fill}"/>
   <rect x="10" y="13" width="28" height="23" rx="${8+n%4}" fill="white" stroke="${fill}" stroke-width="1.4"/>
   <rect x="13" y="17" width="22" height="14" rx="${4+n%4}" fill="${fill}"/>${face}
   <path d="M22 33h4" stroke="${fill}" stroke-width="1.5" stroke-linecap="round"/></svg>`;
 }
 const byNewest=(a,b)=>b.created.localeCompare(a.created);
 function jobGroups(){
  const jobs=new Map();
  for(const room of state.studio.rooms)for(const j of room.jobs||[]){
   if(!j.talent?.id)continue;
   if(!jobs.has(j.talent.id))jobs.set(j.talent.id,[]);
   jobs.get(j.talent.id).push(j);
  }
  for(const list of jobs.values())list.sort(byNewest);
  return jobs;
 }
 const isOpen=j=>['RUNNING','QUEUED','REVIEW'].includes(j.status);
 function projectLabel(p){
  const project=resource(state.projects,p.project);
  return project?.title+(project?.status==='done'?' · 已交付':'');
 }
 function contract(p){
  if(p.status==='candidate')return '待确认岗位';
  if(p.status==='released')return p.remaining===0?'次数已用完':'已结束聘用';
  if(p.term==='project')return '项目 · '+projectLabel(p);
  if(p.remaining==null)return terms[p.term];
  return (p.term==='once'?'单次':'试用')+' · 可派 '+(p.remaining-p.reserved)+' 次'+(p.reserved?' · 预约 '+p.reserved+' 次':'');
 }
 function workStatus(items,human){
  const states=human?[['progress','进行中','green'],['review','待评审','amber'],['todo','待开始','blue']]:
   [['RUNNING','执行中','green'],['REVIEW','待验收','amber'],['QUEUED','已排队','blue']];
  for(const [key,title,color] of states){
   const tasks=items.filter(t=>t.status===key);
   if(tasks.length)return {text:title+' '+tasks.length,tone:color,focus:tasks[0]};
  }
  return {text:'暂无任务',tone:'gray'};
 }
 const badge=s=>`<span class="tv-status tv-${s.tone}"><i></i>${esc(s.text)}</span>`;
 function metric(p){
  return p.stats?.reviewed?`真实验收 ${p.stats.accepted}/${p.stats.reviewed} 通过`:'暂无真实验收';
 }
 function caption(p){
  return `<div class="tv-person">${robot(p)}<div><strong>${esc(p.name||p.title)}</strong>
   <small>${esc(p.department)}${p.name&&p.name!==p.title?' · '+esc(p.title):''}</small></div></div>`;
 }
 function actions(p){
  const params=attr(p.id);
  if(p.status==='active')return writable()&&canDeploy(p)?btn('交给秘书派单','tv-send','arrow','small primary',params):'';
  if(!mayManage(p))return '';
  return btn(p.status==='candidate'?'确认聘用':'续聘','tv-activate','plus','small primary',params);
 }
 function marketCard(p,isBase,jobs){
  const params=attr(p.id),baseCount=isBase&&staff().filter(v=>v.template===p.id&&v.status==='active').length;
  const brief=isBase?`<div class="tv-chips">${p.skills.slice(0,4).map(s=>`<span>${esc(s)}</span>`).join('')}</div>`:
   `<small class="tv-meta">${esc(ownership[p.scope])} · ${esc(contract(p))} · v${p.version}${p.assessment.certified?' · 优先推荐':''}</small>`;
  return `<article class="tv-card"><div class="tv-line">${caption(p)}
   ${isBase?(baseCount?tag('在岗 '+baseCount,'purple'):''):badge(workStatus(jobs,false))}</div>
   <p class="tv-copy">${esc(p.instruction)}</p>${brief}
   <div class="tv-card-foot">${isBase?btn('岗位说明','tv-base','','small',params):
    btn('履历与考核','tv-profile','','small',params)}
   ${isBase?(writable()?btn('招募','tv-hire','plus','small primary',params):''):actions(p)}</div></article>`;
 }
 function market(){
  syncIdentity();
  if(!state.talents)return head('人才市场','请在本地服务版使用人才市场。');
  const all=staff(),templates=catalog(),jobs=jobGroups(),isBase=ui.tab==='catalog';
  const tabs={catalog:'岗位库',active:'在岗',candidate:'候选',released:'已结束'};
  const rows=isBase?templates:all.filter(p=>p.status===ui.tab);
  const depts=Array.from(new Set(rows.map(p=>p.department)));
  if(!depts.includes(ui.department))ui.department='';
  const filtered=rows.filter(p=>(isBase||!ui.scope||p.scope===ui.scope)&&(!ui.department||p.department===ui.department)&&
   matching(p.title,p.department,p.name,p.instruction,...p.skills));
  const menu=writable()?btn('自建岗位','tv-create','plus')+btn('按需求生成候选','tv-generate','ai','primary'):'';
  const labels={catalog:'选择岗位模板，试用或长期聘用。招募本身不会调用模型。',candidate:'先核对岗位说明，再决定是否聘用。',active:'选择一名智能体派单，或查看任务、验收记录和岗位版本。',released:'已结束的聘用仍会保留履历，可以按需续聘。'};
  return `<div class="tv-page">${head('人才市场',labels[ui.tab],menu,'QWORK  /  TALENT')}
   <div class="tv-bar"><div class="tv-tabs" role="group" aria-label="人才范围">
   ${Object.entries(tabs).map(([id,label])=>`<button data-action="tv-tab" ${attr(id)} aria-pressed="${id===ui.tab}">${label}
    <span>${id==='catalog'?templates.length:all.filter(p=>p.status===id).length}</span></button>`).join('')}</div>
   <div class="tv-filters">${isBase?'':select('scope','人才归属',[['','全部归属'],...Object.entries(ownership)],ui.scope)}
   ${select('department','筛选部门',[['','全部部门'],...depts.map(d=>[d,d])],ui.department)}</div></div>
   ${filtered.length?`<div class="tv-grid">${filtered.map(p=>marketCard(p,isBase,jobs.get(p.id)||[])).join('')}</div>`:
    `<div class="tv-blank">${empty(rows.length?'未匹配到人才，请调整筛选或搜索词。':'这里还没有人才。','team')}
    ${rows.length?btn('清除筛选','tv-clear'):btn('浏览岗位库','tv-tab','arrow','',attr('catalog'))}</div>`}
   </div>${footer()}`;
 }
 function staffJobs(p,groups=jobGroups()){
  return groups.get(p.id)||[];
 }
 function personDetail(person){
  const tasks=state.tasks.filter(t=>t.assignee===person.id&&t.status!=='done');
  const time=new Intl.DateTimeFormat('zh-CN',{timeZone:person.timezone,hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date());
  openModal(person.name,`<section class="tv-profile"><div class="tv-person">${avatar(person.id)}<div><strong>${esc(person.specialty)} · ${roles[person.role]}</strong>
  <small>本地时间 ${time} · ${esc(person.timezone)}</small></div></div>
  <h3>看板任务 · ${tasks.length}</h3>
  ${tasks.map(t=>`<button class="tv-item" data-action="edit-task" ${attr(t.id)}><span>${esc(t.title)}</span>
  <small>${taskStatus[t.status]} · ${esc(dateLabel(t.due))}</small></button>`).join('')||'<p>暂无未完成的看板任务。</p>'}
  <div class="form-actions">${btn('关闭','close-modal')}${writable()&&person.role!=='viewer'?btn('安排任务','tv-assign','arrow','primary',attr(person.id)):''}</div></section>`);
 }
 function evaluations(p,stats,notes,label){
  if(!stats?.reviewed&&!stats?.won&&!stats?.lost)return '<p>'+label+' · 暂无记录</p>';
  const usage=stats.tokens==null?'用量不完整':stats.tokens.toLocaleString()+' tokens';
  return `<div class="tv-scores"><div><b>${stats.accepted} / ${stats.reviewed}</b><small>${label}通过</small></div>
   <div><b>${stats.won} 胜 ${stats.lost} 负</b><small>赛马记录</small></div>
   <div><b>${usage}</b><small>已验收任务用量</small></div></div>
   ${notes.map(e=>`<div class="tv-history"><small>${stamp(e.at)} · v${e.version} · ${outcomes[e.decision]}</small><p>${esc(e.lesson)}</p></div>`).join('')}`;
 }
 function career(p,manage){
  const a=p.assessment;
  if(!a||p.status==='candidate')return '';
  const label=a.certified?'撤销优先推荐':'晋升为优先推荐',op=a.certified?'tv-withdraw':'tv-promote';
  return `<h3>岗位晋升 · v${p.version} ${a.certified?tag('优先推荐','green'):''}</h3>
   <p>最近 ${a.count} 项独立真实任务中，${a.passed} 项通过。连续 3 项通过后可由人批准晋升。模拟、重复修订和赛马名次不计入。</p>
   ${manage?btn(label,op,'','small',attr(p.id)+(a.certified||a.passed===3?'':' disabled')):''}
   ${a.history.length?'<details><summary>晋升和撤销记录</summary>'+a.history.map(h=>'<p>v'+h.version+' · '+stamp(h.at)+' · '+esc(memberName(h.by))+' · '+(h.action==='promote'?'晋升':'撤销')+'<br>'+esc(h.reason)+'</p>').join('')+'</details>':''}`;
 }
 function profile(p){
  if(!p)return;
  const jobs=staffJobs(p),params=attr(p.id),manage=mayManage(p);
  openModal('人才履历',`<section class="tv-profile">
   <div class="tv-line">${caption(p)}${badge(workStatus(jobs,false))}</div>
   <p>${ownership[p.scope]} · ${esc(contract(p))} · ${esc(memberName(p.owner))} 创建</p>
   <div class="tv-quick">${actions(p)}
   ${manage?btn('调整岗位','tv-revise','edit','small',params):''}
   ${manage&&p.status!=='released'?btn(p.status==='candidate'?'放弃候选':'结束聘用','tv-release','','small danger',params):''}</div>
   <h3>岗位说明 · v${p.version}</h3><p>${esc(p.instruction)}</p>
   ${p.suggestion?'<div class="tv-note">根据真实验收自动追加的检查<br>'+esc(p.suggestion)+'</div>':''}
   ${p.history.length>1?`<details><summary>查看旧版岗位说明</summary>${p.history.filter(h=>h.version!==p.version).map(h=>
    `<article class="tv-history"><small>v${h.version} · ${stamp(h.at)} · ${esc(memberName(h.by))}</small><p>${esc(h.instruction)}</p>
    ${manage&&h.instruction!==p.instruction?btn('恢复此版','tv-rollback','','small',params+' data-version="'+h.version+'"'):''}</article>`).join('')}</details>`:''}
   ${career(p,manage)}<h3>任务与考核</h3>
   ${jobs.filter(isOpen).map(j=>`<button class="tv-item" data-action="sec-job" ${attr(j.id)}><span>${esc(short(j.goal))}</span><small>${j.lane==='demo'?'模拟':'真实'} · ${({RUNNING:'执行中',QUEUED:'排队中',REVIEW:'待验收'})[j.status]}</small></button>`).join('')}
   ${evaluations(p,p.stats,p.experience,'真实验收')}
   <details><summary>本地模拟记录</summary>${evaluations(p,p.demoStats,p.demoExperience,'模拟验收')}</details>
   </section>`);
 }
 const scopeField=()=>field({name:'scope',label:'归属与可见范围',type:'select',options:admin()?Object.entries(ownership):[['private','个人专属']]},'private');
 const contractFields=()=>field({name:'term',label:'聘用方式',type:'select',options:Object.entries(terms).filter(([k])=>k!=='project'||projects().length)},'trial')+
  `<div class="tv-project form-field full" hidden><label for="tv-project">聘用项目</label><select name="project" id="tv-project" disabled>
  <option value="">请选择项目</option>${projects().map(p=>`<option value="${p.id}">${esc(p.title)}</option>`).join('')}</select></div>`;
 const notice='<p class="tv-note">个人专属仅用于自己的私有任务。企业共享在团队任务中使用，履历对全员可见。单次和试用按任务开始执行扣次，含模拟。模型费用按实际调用另计。</p>';
 const actionsForm=label=>`<div class="form-errors" role="alert"></div><div class="form-actions">${btn('取消','close-modal')}<button type="submit" class="btn primary">${esc(label)}</button></div>`;
 function talentForm(action,p,version){
  const base=action==='hire',create=action==='create',suggest=action==='generate';
  const textArea=instruction=>field({name:'instruction',label:'岗位说明 · 工作方法、验收条件和边界',type:'textarea',rows:5,required:true,full:true},instruction||'');
  const changeAlert=p?.reserved?`<div class="tv-warn">还有 ${p.reserved} 项预约。变更会令尚未执行的预约失效，需重新派单。</div>`:'';
  let body='',submit='',title='';
  if(base||create||action==='activate'){
   title=base?'招募 · '+p.title:create?'自建岗位':(p.status==='candidate'?'确认聘用':'续聘')+' · '+p.name;
   body=(create?'':caption(p)+'<p>'+esc(p.instruction)+'</p>')+'<div class="form-grid">'+
    (action==='activate'?'':field({name:'name',label:'智能体名称',required:create,placeholder:p?.title||'例如，Mia'})+scopeField())+
    (create?field({name:'title',label:'岗位名称',required:true})+field({name:'department',label:'部门',placeholder:'自定义'})+textArea():'')+
    contractFields()+'</div>'+notice;
   submit='确认聘用';
  }else if(suggest){
   title='按需求生成候选';submit='生成候选';
   body=field({name:'goal',label:'希望解决什么问题？',type:'textarea',rows:4,required:true,placeholder:'例如，研究海外市场，起草英文客户开发信。'})+
    scopeField()+'<p class="tv-note">根据关键词匹配并组合本地岗位模板。生成后可调整岗位说明，确认聘用前不会参与任务。</p>';
  }else if(action==='promote'||action==='withdraw'){
   title=action==='promote'?'晋升为优先推荐':'撤销优先推荐';submit='确认'+title;
   body=caption(p)+'<p>仅对当前版本生效。秘书匹配同类私人长期岗位时，真实执行优先考虑已晋升岗位。权限、费用上限和聘用次数保持不变。</p>'+
    field({name:'reason',label:'考核依据',type:'textarea',required:true,rows:3})+
    '<label class="dq-check"><input type="checkbox" name="confirmed" required>已核对当前岗位版本与验收记录</label>';
  }else if(action==='revise'){
   title='调整岗位 · '+p.name;submit='保存为新版本';
   body=textArea(p.instruction)+changeAlert+'<p>仅更新岗位工作方法，不能改变权限或模型配置。原版本会留存。</p>';
  }else if(action==='rollback'){
   const old=p.history.find(h=>h.version===version);
   title='恢复岗位说明 · v'+version;submit='恢复为新版本';body='<p>'+esc(old.instruction)+'</p>'+changeAlert;
  }else if(action==='release'){
   title=p.status==='candidate'?'放弃候选':'结束聘用';submit='确认'+title;
   body='<p>「'+esc(p.name)+'」将移至已结束列表，保留履历。之后可以再次聘用。</p>'+changeAlert;
  }else return;
  openModal(title,`<form id="tv-form" class="tv-profile" data-op="${action}" data-id="${esc(p?.id||'')}" data-version="${p?.version||0}" data-restore="${version||0}">${body}${actionsForm(submit)}</form>`);
 }

 // Projection uses two floor axes, with height measured vertically. The eight
 // stations lie around a shared meeting table, rendered from back to front.
 function block(x,y,w,d,h,colors){
  const a=x+w-d,b=y+(w+d)/2;
  return `<path fill="${colors[0]}" d="M${x} ${y-h}l${w} ${w/2} -${d} ${d/2} -${w} -${w/2}Z"/>
   <path fill="${colors[1]}" d="M${a} ${b-h}l-${w} -${w/2}v${h}l${w} ${w/2}Z"/>
   <path fill="${colors[2]}" d="M${a} ${b-h}l${d} -${d/2}v${h}l-${d} ${d/2}Z"/>`;
 }
 const deskColors=['#fffbf1','#e3d1c1','#cbb8b1'],white=['#fff','#e6e8f4','#c4c9e2'];
 function plant(x,y,size=1){
  return `<g transform="translate(${x} ${y}) scale(${size})"><ellipse rx="23" ry="9" fill="#9596ba" opacity=".24"/>
   <path d="M-15 -20L-11 0Q0 8 11 0L15 -20" fill="#ffefda"/>
   <ellipse cy="-20" rx="15" ry="6" fill="#e5ccbf"/>
   <path d="M-2-20Q-30-23-23-50Q-2-42-2-20" fill="#4bae93"/>
   <path d="M0-20Q-15-48 3-64Q18-37 0-20" fill="#2c897e"/>
   <path d="M2-20Q2-50 24-46Q22-21 2-20" fill="#70c7a0"/></g>`;
 }
 function workstation(row,x,y){
  const books=block(-26,0,14,9,3,['#d9daff','#a9abef','#817ad4']);
  if(!row)return `<g transform="translate(${x} ${y+9})">
    ${block(-8,-18,56,40,16,['#e3e5f9','#b3badb','#929ac4'])}
    ${block(-47,3,60,11,34,['#c1c8ee','#a2aad4','#8c94bd'])}
    ${block(-3,-17,52,35,5,['#f5f4ff','#d9d9f0','#c7cbe7'])}
    ${block(-9,-20,14,36,17,['#c9cef2','#a2aad4','#929ac4'])}
    ${block(37,3,12,36,17,['#c9cef2','#a2aad4','#929ac4'])}
   </g>`;
  const p=row.person,n=hash(p.id),tone=palette[n%palette.length];
  const statusColor={green:'#209570',blue:'#597acf',amber:'#c78131',gray:'#9ba0b4'}[row.status.tone];
  const role=row.human?'human':'profile';
  const face=row.human?`<rect x="-16" y="-62" width="32" height="37" rx="14" fill="${n%2?'#f4c5a6':'#d69877'}"/>
    <path d="M-17-41q-9-27 15-28q24-4 19 27l-12-13q-9 9-22 8Z" fill="#3b3e61"/>
    <circle cx="-6" cy="-42" r="1.6" fill="#242938"/><circle cx="7" cy="-42" r="1.6" fill="#242938"/>
    <path d="M-2-34q3 3 7 0" fill="none" stroke="#985f56" stroke-width="1.6" stroke-linecap="round"/>`:
    `<path d="M0-56v-11" stroke="${tone}" stroke-width="3"/><circle cy="-68" r="3.5" fill="${tone}"/>
    <rect x="-20" y="-59" width="40" height="33" rx="12" fill="#fff" stroke="${tone}" stroke-width="1.6"/>
    <rect x="-15" y="-53" width="30" height="20" rx="9" fill="${tone}"/>
    <path stroke="white" stroke-width="4" stroke-linecap="round" d="M-6-45v4M6-45v4"/>`;
  const subtitle=p.name.length>7?p.name.slice(0,6)+'…':p.name;
  return `<g class="tv-seat" transform="translate(${x} ${y})" role="button" tabindex="0" data-action="tv-${role}" ${attr(p.id)}
    aria-label="查看${esc(p.name)}，${esc(row.status.text)}"><title>${esc(p.name+' · '+row.title+' · '+row.status.text)}</title>
    <ellipse cy="23" rx="66" ry="26" fill="#9097c0" opacity=".24"/>
    <g transform="translate(-12 3)">
     <rect x="-26" y="-33" width="46" height="48" rx="14" fill="#5a6289"/>
     <path d="M-22 12v-20q0-20 22-20t22 20v20" fill="${tone}"/>${face}
    </g>
    ${block(36,11,8,6,22,['#d5d8ea','#afb4ce','#7f88ab'])}
    ${block(-44,22,8,6,22,['#d5d8ea','#afb4ce','#7f88ab'])}
    ${block(1,43,8,6,22,['#d5d8ea','#afb4ce','#7f88ab'])}
    ${block(0,-11,55,52,6,deskColors)}
    ${books}
    ${block(0,6,22,13,3,['#fff','#dddcea','#a6aac2'])}
    <path fill="#858cb5" d="M8-28l36 18v25L8-3Z"/>
    <path fill="#4e5578" d="M7-25l35 17v24L7-1Z"/>
    <circle cx="25" cy="-4" r="3" fill="#eaeaff"/>
    <rect class="tv-bubble" x="-59" y="49" width="118" height="28" rx="14" fill="white" stroke="#daddf0"/>
    <circle cx="-45" cy="63" r="4.5" fill="${statusColor}"/>
    <text x="5" y="68" text-anchor="middle" fill="#333655" font-weight="600" font-size="14">${esc(subtitle)}</text>
   </g>`;
 }
 function scene(rows){
  const seats=[[430,145],[289,215],[571,215],[148,285],[712,285],[289,355],[571,355],[430,425]];
  const tiles=[];
  for(let i=1;i<9;i++){
   const dx=i*46;
   tiles.push(`<path d="M${430-dx} ${78+dx/2}l414 207M${430+dx} ${78+dx/2}l-414 207"/>`);
  }
  const table=`<g transform="translate(430 286)">
   <ellipse cy="7" rx="85" ry="44" fill="#d3d6f1"/>
   <ellipse cy="8" rx="57" ry="31" fill="#b3b8e0"/>
   <rect x="-16" y="-19" width="32" height="37" rx="12" fill="#9099bd"/>
   <ellipse cy="-9" rx="63" ry="34" fill="#cdcfe7"/>
   <ellipse cy="-16" rx="63" ry="34" fill="white"/>
   ${block(-22,-19,17,12,3,['#8b8de4','#a9abef','#817ad4'])}
   ${plant(17,-18,.44)}
  </g>`;
  const occupied=rows.length;
  const furniture=seats.map(([x,y],i)=>rows[i]?workstation(rows[i],x,y):
   ([3,4,7].includes(i)?plant(x,y+9,1.24):i===6&&occupied<4?plant(x,y+8,.84):workstation(null,x,y)));
  furniture.splice(4,0,table);
  return `<svg class="tv-office" viewBox="0 0 860 542" role="group" aria-label="办公室工位，选择成员查看工作进度">
    <defs><linearGradient id="tv-sky" x1="0" y1="0" x2="0" y2="1">
     <stop stop-color="#9ec8f3"/><stop offset="1" stop-color="#d8f5ff"/></linearGradient>
     <linearGradient id="tv-floor" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fbfcff"/><stop offset="1" stop-color="#e2e4f7"/></linearGradient></defs>
    <path d="M15 303L430 95 845 303 430 525Z" fill="#a6aed3" opacity=".2"/>
    ${block(430,93,414,414,15,['url(#tv-floor)','#c8cbea','#adb2d9'])}
    <g fill="none" stroke="#c1c6e7" stroke-width="1" opacity=".45">${tiles.join('')}</g>
    <path d="M16 285V219L430 12v66Z" fill="#d6dcf6"/>
    <path d="M430 12L844 219v66L430 78Z" fill="#bec8f0"/>
    <path d="M16 219L430 12 844 219" stroke="#fff" stroke-width="7" stroke-linejoin="round" fill="none"/>
    <g transform="matrix(1 -.5 0 1 31 219)">
      ${[0,85,170,255].map(x=>`<g transform="translate(${x} 0)"><rect width="74" height="51" fill="url(#tv-sky)" stroke="#fff" stroke-width="4"/>
       <path d="M3 49V31h15v7h9V21h13v11h12v10h18v7Z" fill="#a3c4eb"/>
       <path d="M37 0v51M0 16h74" stroke="#fff" stroke-width="3"/></g>`).join('')}
    </g>
    <g transform="matrix(1 .5 0 1 484 52)">
     <rect width="39" height="39" rx="10" fill="#6258da"/><text x="10" y="28" fill="#fff" font-size="28" font-weight="700">q</text>
     <text x="51" y="28" fill="#434773" font-size="24" font-weight="700">QWork</text>
     <rect x="213" y="1" width="91" height="43" rx="4" fill="#fff"/>
     <path d="M224 33l17-17 21 8 29-15" fill="none" stroke="#7d83df" stroke-width="4"/>
    </g>
    ${plant(46,283,.88)}${plant(810,280,.88)}
    ${furniture.join('')}</svg>`;
 }
 function rosterRow(row){
  const p=row.person,focus=row.status.focus;
  const note=focus?(row.human?focus.title:(focus.lane==='demo'?'模拟 · ':'')+focus.goal):(row.human?p.specialty:contract(p));
  return `<button class="tv-row" data-action="tv-${row.human?'human':'profile'}" ${attr(p.id)}>
   ${row.human?avatar(p.id):robot(p)}<span class="tv-who"><b>${esc(p.name)}</b><small>${esc(row.title)}</small></span>
   <span class="tv-focus">${esc(note)}${!row.human?'<small>'+esc(metric(p))+'</small>':''}</span>
   ${badge(row.status)}${icon('chevron')}</button>`;
 }
 function company(){
  syncIdentity();
  const people=state.members,jobs=jobGroups();
  const humans=people.map(p=>({person:p,human:true,title:'真人 · '+roles[p.role],
   status:workStatus(state.tasks.filter(t=>t.assignee===p.id),true)}));
  const agents=staff().filter(p=>p.status==='active'||staffJobs(p,jobs).some(isOpen)).map(p=>({
   person:p,title:ownership[p.scope]+' · '+p.title,status:workStatus(staffJobs(p,jobs),false)}));
  const rows=[...humans,...agents].filter(r=>matching(r.person.name,r.title,r.person.specialty,r.person.department,r.status.focus?.goal,r.status.focus?.title));
  const live=rows.filter(p=>p.status.tone==='green').length,pages=Math.ceil(rows.length/8);
  ui.floor=Math.max(0,Math.min(ui.floor,pages-1));
  const floor=rows.slice(ui.floor*8,ui.floor*8+8),office=ui.view==='office';
  const tools=(writable()?btn('企业秘书','sec-enterprise','ai'):'')+(state.talents&&writable()?talentLink('招募人才'):'');
  const views=[['office','虚拟办公室','projects'],['list','团队列表','tasks']];
  const switcher=`<div class="tv-switch">${views.map(([key,title,glyph])=>`<button data-action="tv-view" ${attr(key)} aria-pressed="${key===ui.view}">${icon(glyph)}${title}</button>`).join('')}</div>`;
  const pager=pages>1?`<div class="tv-pager">${btn('上一层','tv-prev','','small',ui.floor?'':'disabled')}${ui.floor+1} / ${pages}
    ${btn('下一层','tv-next','','small',ui.floor===pages-1?'disabled':'')}</div>`:'';
  return `<div class="tv-page">${head('虚拟公司','选择同事安排工作，或打开 AI 员工履历查看交付和考核。',tools,'QWORK  /  COMPANY')}
    <div class="tv-bar"><div class="tv-headcount"><b>${humans.length}</b> 位真人<span></span><b>${agents.length}</b> 位 AI 员工<span></span>
    <b>${live}</b> 位有进行中任务</div>${switcher}</div>
    ${!rows.length?empty('没有匹配的成员','search'):office?`<div class="tv-room">
     <section class="tv-scene"><div class="tv-scene-head"><b>${esc(state.company?.name||'团队办公区')}</b>${pager}</div>
      ${scene(floor)}<div class="tv-legend">${[['green','进行中'],['amber','待验收 / 评审'],['blue','排队 / 待开始'],['gray','暂无任务']].map(([tone,text])=>badge({tone,text})).join('')}</div>
     </section>
     <section class="tv-roster tv-compact"><h2>本层成员 · ${floor.length}</h2>${floor.map(rosterRow).join('')}</section>
    </div>`:`<section class="tv-roster">${rows.map(rosterRow).join('')}</section>`}
    <p class="tv-foot">当前可见范围内，真人状态取自任务看板，AI 状态取自调度任务。次数用完且仍待验收的智能体会保留到验收结束。</p></div>${footer()}`;
 }
 function redraw(){if(route==='company'||route==='talents')$('#content').innerHTML=page();}
 document.addEventListener('change',e=>{
  const el=e.target;
  if(el.dataset.tvSelect){
   ui[el.dataset.tvSelect]=el.value;redraw();
  }else if(el.form?.id==='tv-form'&&el.name==='term'){
   const select=el.form.elements.project,enabled=el.value==='project';
   select.disabled=!enabled;select.required=enabled;select.closest('.tv-project').hidden=!enabled;
  }
 });
 document.addEventListener('click',e=>{
  const button=e.target.closest('[data-action^=tv-]');if(!button||pending)return;
  const {action,id,version}=button.dataset,key=action.slice(3);
  if(key==='market'){ui.tab='catalog';ui.department='';ui.scope='';return;}
  if(key==='tab'||key==='clear'){
   if(key==='tab')ui.tab=id;
   ui.department='';ui.scope='';search='';return shell();
  }
  if(key==='view'){ui.view=id;return redraw();}
  if(key==='prev'||key==='next'){ui.floor+=key==='prev'?-1:1;return redraw();}
  if(key==='human')return personDetail(member(id));
  if(key==='assign'){modal.close();return secretaryAssign(id);}
  const p=resource(key==='hire'||key==='base'?catalog():staff(),id);
  if(key==='profile')return profile(p);
  if(key==='send'){modal.close();return secretaryDelegate(id);}
  if(key==='base'){
   return openModal('岗位说明',`<section class="tv-profile">${caption(p)}<p>${esc(p.instruction)}</p>
    <div class="tv-chips">${p.skills.map(v=>'<span>'+esc(v)+'</span>').join('')}</div>
    <div class="form-actions">${btn('关闭','close-modal')}${writable()?btn('招募','tv-hire','plus','primary',attr(id)):''}</div></section>`);
  }
  talentForm(key,p,Number(version));
 });
 document.addEventListener('submit',async e=>{
  const form=e.target;if(form.id!=='tv-form')return;
  e.preventDefault();if(pending)return;
  const {op,id,version,restore}=form.dataset,actor=identity(),data=Object.fromEntries(new FormData(form));
  const submit=$('[type=submit]',form),error=$('.form-errors',form);
  if(op==='hire')data.template=id;
  else if(id)data.id=id;
  if(['revise','rollback'].includes(op))data.version=Number(version);
  if(['promote','withdraw'].includes(op)){
   data.version=Number(version);data.sample=resource(staff(),id).assessment.sample;data.confirmed=!!data.confirmed;
  }
  if(op==='rollback')data.restore=Number(restore);
  pending=true;submit.disabled=true;error.textContent='';
  try{
   const result=await post('talents/'+op,data);
   if(actor!==identity())return;
   if(['hire','activate','generate','create'].includes(op)){
    ui.tab=result.status;ui.department='';ui.scope='';search='';
   }
   modal.close();await refresh();
   if(actor!==identity())return;
   if(op!=='release'&&(route==='company'||route==='talents'))profile(resource(staff(),result.id));
   toast(({promote:'该版本已晋升',withdraw:'已撤销优先推荐',generate:'候选岗位已生成',release:'已移至已结束列表',revise:'岗位说明已更新',rollback:'旧版说明已恢复'})[op]||'聘用成功');
  }catch(ex){if(modal.open)error.textContent=ex.message;else toast(ex.message);}
  finally{pending=false;submit.disabled=false;}
 });
 document.addEventListener('keydown',e=>{
  if((e.key==='Enter'||e.key===' ')&&e.target.matches('.tv-seat')){e.preventDefault();e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));}
 });
 return {market,company};
})();
function talentPage(){return talentViews.market();}
function companyPage(){return talentViews.company();}
