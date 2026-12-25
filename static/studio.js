'use strict';

let studioTab='rooms', studioRoom='', studioMode='single', studioIdentity='';
const roleTitle={researcher:'研究员',writer:'撰写人',lead:'统筹'};
const studioModes={single:'单模型',crew:'三智能体',note:'留言',manual:'手工交接',video:'文生视频'};
const companyAPI=m=>state.company?.isolated&&!state.studio.demo&&['deepseek','bailian','seedance'].includes(m.id);
const canSetPolicy=m=>state.studio.ownerDeepSeek?
 m.id==='deepseek'&&state.me.role==='owner'&&m.allowed:admin()&&(!companyAPI(m)||state.me.role==='owner');
const visibleStudioModels=()=>state.studio.models.filter(m=>!state.studio.ownerDeepSeek||['deepseek','demo'].includes(m.id));
const linkedDeepSeekGuide='本公司引用主工作区的 DeepSeek 配置，费用计入原账号。仅绑定的负责人本人可调用或启停，密钥和模型须在主工作区修改。';
function latestStudioTest(id){
 const last=state.studio.rooms.flatMap(r=>r.turns).filter(t=>t.probe&&t.author===state.me.id&&t.routes.lead===id).sort((a,b)=>b.created.localeCompare(a.created))[0];
 const outcome=last&&(last.status==='FAILED'?'失败':last.status==='RUNNING'?'执行中':last.status==='PENDING'?'待查询视频':last.matched||last.mode==='video'?'通过':'回复未匹配');
 return {last,outcome};
}
const accessLabels={owner:'仅公司负责人',team:'全体可写成员',admin:'负责人和管理员',personal:'仅绑定成员 · 私有会话'};
const studioModel=id=>state.studio.models.find(m=>m.id===id);
const studioTitle=id=>studioModel(id)?.name||'未指定';
const activeRoom=()=>state.studio.rooms.find(r=>r.id===studioRoom);
const studioDrafts=new Map();
const studioBusy=()=>Boolean($('#studio-composer')?.dataset?.dirty || document.activeElement?.closest?.('#studio-composer') || $('.studio-thread details[open]'));
function resetStudio(){studioDrafts.clear();studioRoom='';studioTab='rooms';studioMode='single';studioIdentity='';if(typeof resetDispatch==='function')resetDispatch();}
function rememberDraft(form){
 if(studioIdentity!==state?.me.id)return;
 const data=Object.fromEntries(new FormData(form)),id=form.dataset.id;
 const prev=studioDrafts.get(id);
 const history=form.elements.history?.checked??prev?.history??true;
 const doc=data.doc??prev?.doc??'';
 studioDrafts.set(id,{...data,history,doc});
 form.dataset.dirty='1';
}
function restoreDraft(form,draft){
 if(!form?.elements||!draft)return;
 form.dataset.dirty='1';
 for(const [k,v] of Object.entries(draft)){
  const control=form.elements.namedItem(k);
  if(!control)continue;
  if(k==='history')control.checked=v;
  else control.value=v;
 }
}
function studioBind(){
 if(!state||route!=='ai'||studioTab!=='rooms')return;
 const nav=$('.studio-list'),selected=$('.studio-list button[aria-current=true]');
 if(selected&&nav?.scrollWidth>nav?.clientWidth){
  nav.scrollLeft+=selected.getBoundingClientRect().left-nav.getBoundingClientRect().left-(nav.clientWidth-selected.offsetWidth)/2;
 }
 restoreDraft($('#studio-composer'),studioDrafts.get(studioRoom));
 composerHint();
 const list=$('.studio-thread');if(list)list.scrollTop=list.scrollHeight;
}
function studioSwitch(){shell();}
function aiPage(){
 const s=state.studio;
 if(studioIdentity!==state.me.id){resetStudio();studioIdentity=state.me.id;}
 if(state.company?.isolated&&studioTab==='runs')studioTab='rooms';
 const action=studioTab==='dispatch'&&writable()?btn('新建会话','studio-create','plus')+btn('新建调度任务','dq-new','play','primary'):
  studioTab==='rooms'&&writable()?btn('新建会话','studio-create','plus','primary'):
  studioTab==='runs'&&writable()?btn('创建审批任务','new-run','plus','primary'):btn('刷新状态','studio-refresh','refresh');
 const tabs=[['rooms','协作会话'],['models','可用模型'],...(!state.company?.isolated?[['runs','Quote 审批任务']]:[])];
 if(!s.offline&&s.rooms.every(r=>r.jobs)&&typeof dispatchPage==='function')tabs.splice(1,0,['dispatch','智能体调度']);
 const intro=studioTab==='dispatch'?'按会话分配任务、验收交付，把有效的检查方法留给下一次。':
  studioTab==='rooms'?'在同一个话题里切换模型、邀请队友接力，或保留个人草稿。':
  studioTab==='models'?'查看当前账号可用的模型，选择模型开始会话。':'全员可见的持久化任务，由 Quote 分解目标并在汇总前请求人工审批。';
 return head('AI 工作室',intro,(studioTab==='rooms'?terminalButton(studioModel('claude')):'')+action,'QWORK  /  AI STUDIO')+
  '<div class="studio-tabs" role="group" aria-label="工作室视图">'+tabs.map(([key,label])=>
   `<button data-action="studio-tab" data-value="${key}" aria-pressed="${key===studioTab}">${label}</button>`).join('')+
   `<small>${s.offline?'离线模拟':s.ownerDeepSeek?'DeepSeek · 仅负责人本人':state.company?.isolated&&s.demo?'独立公司 · 模拟与手工交接':s.demo?'演示空间 · 真实模型已关闭':'已配置 '+s.models.filter(m=>m.enabled&&m.configured&&m.id!=='demo').length+' 个真实通道'}</small></div>`+
  (studioTab==='dispatch'?dispatchPage()+footer():studioTab==='models'?availableModels()+footer():studioTab==='runs'?quoteRuns():roomsPage()+footer());
}
function adminPage(){
 if(studioIdentity!==state.me.id){resetStudio();studioIdentity=state.me.id;}
 if(!admin())return empty('仅负责人和管理员可进入后台管理');
 return head('后台管理',state.studio.ownerDeepSeek?'查看秘书自主权、模型状态与测试记录。':'配置模型接入、分配使用权限，并检查实际连接结果。',
  '<a class="btn" href="#team">团队成员 · '+state.members.length+'</a><a class="btn" href="#approvals">审批中心</a>'+
  btn('刷新状态','studio-refresh','refresh'),'QWORK  /  ADMIN')+(state.secretary?secretaryAdmin():'')+modelPage()+footer();
}

function sshFields(current){
 const choices=[...current.aliases.map(a=>[a,'别名 · '+a]),...(current.hosts||[]).map(h=>[h,h.replace(/^\[(.+)\]:(\d+)$/,'$1 · 端口 $2')])];
 const stale=current.ssh&&!choices.some(([v])=>v===current.ssh);
 return field({name:'mode',type:'select',label:'使用方式',options:[
  ['terminal','订阅交互 · 本人登录，支持 SSH 密码或验证码'],
  ['api','API 自动执行 · 免交互 SSH 和远端 Anthropic API Key']]},current.mode)+
  (choices.length?field({name:'ssh',label:'SSH 主机',full:true,required:true,type:'select',
    options:[['','请选择主机'],...choices]},current.ssh)+
    field({name:'login',label:'远端用户名',placeholder:'留空沿用 SSH 默认用户',full:true},current.login):
    '<p class="studio-wait">未找到主机。请在运行 QWork 的 Mac 上用 SSH 登录一次，核对并保存主机指纹，然后重新打开此窗口。</p>')+
    (stale?'<p class="studio-hint">原绑定不在当前列表中，请重新选择或解除绑定。</p>':'')+
    '<p class="studio-hint">主机来自本机 SSH 配置和已记录的主机指纹。订阅模式在 Mac 终端中运行，任务可手动交接。自动执行需独立 API 授权。</p>';
}

function apiFields(id,current){
 const {urls,workspace,base_url,presets,operation}=current;
 const selected=urls.find(([,url])=>url.replace('{workspace}',workspace)===base_url)?.[1]||urls[0][1];
 const initial=current.model||current.default;
 return `<div class="endpoint-editor">
   <div class="form-field">
    <label for="api-base">Base URL · 官方服务地址</label>
    <select id="api-base" name="base_url">${urls.map(([name,url])=>
      `<option value="${esc(url)}" ${url===selected?'selected':''}>${esc(name)} · ${esc(url)}</option>`).join('')}</select>
    ${id==='bailian'?'<label for="api-workspace">业务空间 ID</label><input name="workspace" id="api-workspace" maxlength="63" placeholder="填入对应地域的业务空间 ID" value="'+esc(workspace)+'">':''}
    <div class="api-preview"><strong>POST</strong> <code id="api-destination" data-path="${esc(operation)}"></code></div>
   </div>
   <div class="form-field"><label for="provider-key">API Key${current.saved?' · 已保存':' *'}</label>
    <input type="password" name="key" id="provider-key" maxlength="2048" autocomplete="new-password" spellcheck="false"
      ${current.saved?'':'required'} placeholder="${current.saved?'留空保留原密钥，输入新值替换':'粘贴该地址对应的按量 API Key'}">
   </div>
   <div class="form-field">
    <div class="model-picker-head"><label for="model-picker">模型 ID *</label>
    ${btn('获取模型列表','studio-discover','refresh','small')}</div>
    <input type="search" id="model-filter" aria-label="筛选模型 ID" placeholder="输入部分 ID 筛选下拉列表" autocomplete="off" spellcheck="false" hidden>
    <select id="model-picker" required>${modelOptions(presets,initial,[])}</select>
    <input name="model" id="custom-model" maxlength="128" aria-label="手动输入模型 ID" placeholder="${id==='seedance'?'模型或 ep- 接入点 ID':'手动输入模型 ID'}" spellcheck="false" hidden>
    <small id="catalog-notice" role="status">${catalogNote(id)}</small>
   </div>
   <p class="studio-hint">查询仅请求服务商目录，不生成内容。密钥以明文存入本机个人配置文件，仅文件所有者可读写，页面不会回显。</p>
 </div>`;
}

function catalogNote(id){
 return (id==='seedance'?'专属接入点可选「手动输入」。':'')+'预设不代表账号权限，可用当前密钥查询目录。';
}
function matchingIds(ids,query){
 const term=query.trim().toLowerCase();
 return term?ids.filter(id=>id.toLowerCase().includes(term)):ids;
}
function modelOptions(presets,selected,online,query=''){
 const visible=matchingIds(online,query);
 const defaults=matchingIds(presets,query).filter(id=>!online.includes(id));
 const group=(label,items)=>items.length?`<optgroup label="${label}">${items.map(id=>
  `<option value="${esc(id)}" ${id===selected?'selected':''}>${esc(id)}</option>`).join('')}</optgroup>`:'';
 const extra=selected&&!defaults.includes(selected)&&!visible.includes(selected)?[selected]:[];
 return '<option value="" disabled '+(!selected?'selected':'')+'>请选择模型</option>'+
  group('服务商目录',visible)+group('常用预设',defaults)+group('当前选择',extra)+
  '<option value="!custom">手动输入模型或接入点 ID…</option>';
}
function endpointData(form){
 const f=form.elements;
 const base=f.base_url.value, workspace=base.includes('{workspace}')?f.workspace.value.trim():'';
 return {base_url:base.replace('{workspace}',workspace),key:f.key.value.trim(),
  model:$('#model-picker',form).value==='!custom'?f.model.value.trim():$('#model-picker',form).value,
  ...(f.workspace?{workspace}:{})};
}
function bindEndpoint(form,current){
 const f=form.elements,picker=$('#model-picker',form),notice=$('#catalog-notice',form);
 const button=$('[data-action=studio-discover]',form),filter=$('#model-filter',form);
 let epoch=0,online=[],message='';
 function renderList(){
  const manual=picker.value==='!custom',selected=manual?'':picker.value;
  const query=filter.value.trim();
  picker.innerHTML=modelOptions(current.presets,selected,online,query);
  if(manual)picker.value='!custom';
  const ids=[...new Set([...online,...current.presets])];
  filter.hidden=ids.length<=4;
  const count=matchingIds(ids,query).length;
  notice.textContent=query?(count?`匹配 ${count} 项，请在下拉列表中选择。筛选不会修改当前选择。`:'没有匹配项，请调整关键词或手动输入。'):
    message||(online.length?`已获取 ${online.length} 个目录项`+(form.dataset.id==='bailian'?'（最多 100 项）':'')+
      (selected&&!online.includes(selected)?'，当前选择未在本次列表中，请核对。':'。实际调用权限以测试为准。'):catalogNote(form.dataset.id));
 }
 function update(){
  const ws=f.base_url.value.includes('{workspace}');
  if(f.workspace){
   f.workspace.hidden=!ws;f.workspace.required=ws;
   $('label[for=api-workspace]',form).hidden=!ws;
  }
  const preview=$('#api-destination',form);
  preview.textContent=f.base_url.value.replace('{workspace}',f.workspace?.value.trim()||'{业务空间 ID}')+preview.dataset.path;
  epoch++;
  online=[];message='';filter.value='';
  renderList();
 }
 function custom(){
  f.model.hidden=picker.value!=='!custom';f.model.required=!f.model.hidden;
  picker.required=true;
 }
 f.base_url.addEventListener('change',update);
 f.workspace?.addEventListener('input',update);
 f.key.addEventListener('input',update);
 filter.addEventListener('input',renderList);
 filter.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();picker.focus();}});
 picker.addEventListener('change',()=>{filter.value='';renderList();custom();if(!f.model.hidden)f.model.focus();});
 update();custom();
 button.addEventListener('click',async()=>{
  if(button.disabled||!f.key.reportValidity()||f.workspace&&!f.workspace.reportValidity())return;
  const rev=epoch;
  button.disabled=true;filter.value='';message='正在读取服务商目录…';renderList();
  try{
   const result=await post('admin/models/'+form.dataset.id,{action:'list',...endpointData(form)});
   if(epoch!==rev||!form.isConnected||!modal.open)return;
   online=result.models;message='';renderList();
  }catch(error){
   if(rev===epoch){online=[];filter.value='';message=error.message+' 仍可从预设选择。';renderList();}
  }finally{button.disabled=false;}
 });
}

function terminalButton(m){
 return m?.id==='claude'&&m.kind==='terminal'&&m.allowed&&m.enabled&&m.configured&&state.studio.canConfigure?
  btn('打开终端','studio-terminal','code','small primary'):'';
}

async function openTerminal(button){
 if(pending||button.disabled)return;
 button.disabled=true;
 const actor=state.me.id;
 try{
  const {login,ssh}=await api('admin/models/claude');
  if(state?.me.id!==actor||!ssh)return;
  const destination=(login?login+'@':'')+ssh;
  if(!window.confirm('打开本机 Terminal 并连接 '+destination+'？\n请只在终端中输入 SSH 密码或验证码。登录成功后将启动 Claude Code，不会自动发送会话内容。'))return;
  await post('admin/models/claude',{action:'terminal',confirm:true,target:ssh,login});
  toast('已请求打开 Mac 终端，请在终端完成登录');
 }finally{button.disabled=false;}
}

function availableModels(){
 const s=state.studio;
 const rows=visibleStudioModels().filter(m=>matching(m.name,m.model)).map(m=>{
  const manual=['manual','terminal'].includes(m.kind),testable=['text','video'].includes(m.kind)&&!s.offline&&!s.demo;
  const usable=writable()&&m.enabled&&m.allowed&&(manual||m.configured);
  const status=s.ownerDeepSeek&&m.id==='deepseek'&&!m.allowed?'仅负责人本人':!m.enabled?'已停用':!writable()?'只读':m.kind==='terminal'&&m.allowed?'订阅交互':manual&&m.allowed?'手工交接':!m.configured?'未配置':!m.allowed?'未授权':s.offline||m.kind==='demo'?'模拟':'可用';
  const mode=manual?'manual':m.kind==='video'?'video':'single';
  return `<article class="model-choice">
   <div><strong>${esc(m.name)}</strong> ${tag(status,usable?'green':'')}
   <small>${esc(m.model)} · ${esc(accessLabels[m.access])}</small></div>
   <div class="model-actions">
    ${terminalButton(m)}
    ${usable&&testable?btn('真实测试','studio-test','','small',`data-id="${m.id}"`):''}
    ${usable?btn(manual?'手工交接':mode==='video'?'新建视频会话':'新建私聊','studio-use','plus','small primary',`data-id="${m.id}" data-value="${mode}"`):''}
   </div></article>`;
 }).join('');
 return `<div class="model-guide">${s.offline||s.demo?'演示环境仅支持模拟。':s.ownerDeepSeek?linkedDeepSeekGuide:'选择模型开始私有会话。真实测试可能消耗额度。'} ${admin()?'<a href="#admin">前往后台管理 ↗</a>':''}</div>
 <section class="model-choices">${rows||empty('没有匹配的模型')}</section>`;
}

async function configureChannel(id){
 const m=studioModel(id),actor=state.me.id;
 const current=await api('admin/models/'+id);
 if(actor!==state?.me.id||!state.studio.canConfigure)return;
 const personal=m.personal,ssh=id==='claude';
 const fields=personal?
  `<p class="detail-description">绑定本人账号 · ${esc(state.me.email)}<br>仅你可以在私有会话使用此通道。</p>
   ${ssh?sshFields(current):
    '<p class="studio-hint">使用服务主机上已登录的 Codex CLI，调用会消耗该账号额度。</p>'}`:
  apiFields(id,current);
 openModal((companyAPI(m)?state.company.name+' · ':'')+m.name+' · 配置接入',`<form id="studio-config" data-id="${id}" autocomplete="off">
  ${fields}<p class="studio-hint">当前授权 · ${esc(accessLabels[m.access])} · ${m.enabled?'已启用':'已停用'}。保存后立即生效，测试需另行确认。</p>
  ${current.saved?btn(personal?'解除绑定':'清除配置','studio-clear','','small',`data-id="${id}"`):''}
  ${ssh&&!current.aliases.length&&!current.hosts?.length?'<div class="form-errors"></div>':studioActions(personal?'确认绑定':'保存配置')}</form>`);
 if(!personal)bindEndpoint($('#studio-config'),current);
}

function testBlocker(m,s){
 if(s.offline)return '离线文件仅支持模拟';
 if(s.demo)return '演示区已禁用真实调用';
 if(s.ownerDeepSeek&&m.id==='deepseek'){
  if(!m.allowed)return '仅绑定的负责人本人可测试';
  if(!m.enabled)return '本公司已停用，请在「管理权限」中启用';
  if(!m.configured)return '请在主工作区检查 DeepSeek 的配置与开关';
 }
 if(companyAPI(m)&&!m.allowed)return '当前授权范围为'+accessLabels[m.access];
 if(!m.enabled)return '通道已停用，请联系管理员启用';
 if(!writable())return '只读账号无法运行测试';
 if(!m.configured)return s.canConfigure?(m.personal?'请先绑定本人账号':'请先配置 API Key 和模型'):'请联系负责人配置通道';
 if(!m.allowed)return m.personal?'仅绑定成员本人可测试':'当前账号没有该通道的使用权限';
 return '';
}
function modelPage(){
 const s=state.studio;
 const guide=s.offline?'离线演示文件仅支持模拟。请启动 QWork，在正式工作区测试模型。':
  s.ownerDeepSeek?linkedDeepSeekGuide:state.company?.isolated?(s.demo?'此服务尚未启用独立 API 配置，可使用本地模拟与手工交接。':state.company.name+' · 独立配置，仅本公司使用。默认仅负责人可调用。Codex 与 Claude Code 支持手工交接。'):s.demo?'这是演示工作区。权限设置仅在演示区生效，真实测试需登录正式工作区。':
  s.canConfigure?'在「配置接入」选择地址和模型。API 通道可执行真实测试，Claude 订阅请使用「打开终端」。':
  '仅正式工作区负责人可在服务主机本地网页配置凭据。请联系负责人完成接入。';
 const link=s.demo&&!s.offline&&location.hostname==='127.0.0.1'&&location.port==='18781'?
  '<a href="http://127.0.0.1:18780/#ai" target="_blank" rel="noopener noreferrer">打开正式工作区 ↗</a>':'';
 return `<div class="model-guide">${esc(guide)} ${link}</div><div class="studio-models">${visibleStudioModels().filter(m=>matching(m.name,m.model,m.hint)).map(m=>{
  const testable=['text','video'].includes(m.kind),reason=testBlocker(m,s);
  const {last,outcome}=latestStudioTest(m.id);
  const badge=s.ownerDeepSeek&&m.id==='deepseek'&&!m.allowed?tag('未授权'):!m.enabled?tag('已停用'):m.kind==='terminal'&&m.allowed?tag('订阅交互','purple'):m.kind==='manual'?tag('手工交接','orange'):
   s.offline||s.demo||m.kind==='demo'?tag('模拟','purple'):!m.configured?tag('待配置','orange'):m.allowed?tag('已配置','green'):tag('未授权');
  return `<article class="studio-model">
    <header><span class="model-mark mark-${m.id}">${esc(({deepseek:'D',bailian:'千',codex:'>_',claude:'C',seedance:'S',tokenplan:'T',demo:'Q'})[m.id])}</span>
    <div><h2>${esc(m.name)}</h2><small>${esc(m.model)}</small></div>${badge}</header>
    <p>${esc(s.canConfigure&&testable&&!m.configured?({deepseek:'使用 DeepSeek 按量 API 进行对话和多智能体协作。',bailian:'选择百炼地域和业务空间，接入按量 API。',seedance:'通过火山方舟提交视频任务并查询结果。',codex:'绑定本机已登录的 Codex，仅供本人私用。',claude:'选择可信 SSH 主机，使用远端 Claude Code。'})[m.id]:m.hint)}</p><div class="studio-usage"><span>${esc(accessLabels[m.access])}</span>
    <span>${m.kind==='manual'?'本人操作':m.calls+' 次分配 · '+(m.tokens?m.tokens.toLocaleString()+' tokens':'无用量回报')}</span></div>
    ${last&&testable?`<button class="probe-history" data-action="studio-result" data-id="${esc(last.roomId)}">上次测试 · ${esc(ago(last.created))} · ${outcome}${last.elapsed!=null?' · '+esc(last.elapsed)+' 秒':''} ↗</button>`:''}
    <div class="model-actions">${s.canConfigure&&(testable||m.kind==='terminal')?btn('配置接入','studio-config','','small',`data-id="${m.id}"`):''}
    ${btn(canSetPolicy(m)?'管理权限':'接入说明','studio-policy','','small',`data-id="${m.id}"`)}
    ${terminalButton(m)}
    ${testable?btn('真实测试','studio-test','play','small primary',`data-id="${m.id}" ${reason?'disabled':''}`):''}</div>
    ${testable&&reason?`<small class="test-blocker">${esc(reason)}</small>`:''}</article>`;
 }).join('')||empty('没有匹配的通道','search')}</div>
 <p class="studio-hint">${s.offline?'演示设置仅影响当前浏览器，所有通道均为本地模拟。':'“已配置”仅表示本机配置齐全。实际连通性、模型权限与费用以服务商为准。'} 统计仅含当前可见会话，未回报的用量不计入合计。三智能体${s.offline?'由内置模板演示。':s.crew?'可选用 Quote 本地运行时。':'需设置 QWORK_QUOTE_PYTHON 指向 Python 3.11+。'}</p>`;
}
function policyModal(id){
 const m=studioModel(id);
 const tips={
  deepseek:state.studio.ownerDeepSeek?linkedDeepSeekGuide:'选择 DeepSeek 官方地址并填写 API Key，可从列表选择模型。',
  bailian:'请选择密钥对应的地域和 Base URL，业务空间专属地址需填写空间 ID。',
  seedance:'选择火山方舟服务地址，填写 API Key 并选择模型。仅发送本轮视频描述。提交会产生异步任务，完成后及时保存视频。',
  codex:'在运行 QWork 的系统账户中使用 codex login。设置 QWORK_CODEX_USER 为本人下方的成员 ID。仅绑定本人可在私聊调用，不读取本次 Codex 聊天记录。',
  claude:'在「配置接入」选择已登记的 SSH 主机，并按需填写远端用户名。订阅可从工作室打开 Mac 终端。自动执行需要免交互 SSH 和远端 ANTHROPIC_API_KEY。',
  tokenplan:'在已授权的交互工具中使用自己的席位。选择手工交接，复制任务，处理后再回填需要分享的内容。平台不保存订阅密钥。',
  demo:'固定模板，不会连接外部服务。三智能体模式由 Quote 实际调度模板角色，不能与付费模型混用。'
 };
 openModal(m.name+' · 接入与授权',`<p class="detail-description">${esc(state.studio.offline||state.company?.isolated&&m.personal?m.hint:tips[id])}</p>
 ${!state.studio.ownerDeepSeek&&!state.studio.offline&&!state.studio.demo&&['text','video'].includes(m.kind)?'<p class="studio-hint">负责人可在本机网页点击「配置接入」，获得授权后即可执行真实测试。</p>':''}
 ${m.personal?'<p class="studio-hint">我的成员 ID</p><p class="studio-id">'+esc(state.me.id)+'</p>':''}
 ${canSetPolicy(m)?`<form id="studio-settings" data-id="${id}"><div class="form-grid">
 ${state.studio.ownerDeepSeek?'<input type="hidden" name="access" value="owner">':field({name:'access',label:'授权范围',type:'select',options:Object.entries(accessLabels).filter(([k])=>m.personal?k==='personal':k!=='personal'&&(k!=='owner'||companyAPI(m)))},m.access)}
 ${field({name:'enabled',label:'通道开关',type:'select',options:[['true','启用'],['false','停用']]},String(m.enabled))}
 </div><p class="studio-hint">停用会阻止新请求，不会撤回已提交给模型的内容。${m.personal?' 手工交接由各成员在自己的工具完成。':''}</p>
 ${studioActions('保存权限')}</form>`:tag(accessLabels[m.access])}`);
}
function studioActions(label){return `<div class="form-errors" role="alert"></div><div class="form-actions">${btn('取消','close-modal')}<button class="btn primary" type="submit">${esc(label)}</button></div>`;}
function createRoomModal(){
 openModal('新建 AI 会话',`<form id="studio-new"><div class="form-grid">
 ${field({name:'title',label:'会话名称',full:true,required:true,placeholder:'例如 · 客服助理的首批验收标准'})}
 ${field({name:'scope',label:'谁能查看',type:'select',options:[['private','私有 · 仅自己'],['team','团队 · 全体成员']]},'private')}
 ${field({name:'project',label:'关联项目',type:'select',options:[['','不关联'],...state.projects.map(p=>[p.id,p.title])]})}
 </div><p class="studio-hint">可见范围创建后固定。项目仅作分类，不会自动读取项目资料。团队会话可由所有可写成员接力。</p>${studioActions('创建会话')}</form>`);
}
function roomsPage(){
 const rooms=state.studio.rooms.filter(r=>matching(r.title,...r.turns.flatMap(t=>[t.text,t.goal])));
 const room=rooms.find(r=>r.id===studioRoom)||rooms[0];studioRoom=room?.id||'';
 const nav=['team','private'].map(scope=>{
  const list=rooms.filter(r=>r.scope===scope);
  return `<section><h3>${scope==='team'?'团队共享':'我的私有'}<span>${list.length}</span></h3>
  ${list.map(r=>`<button data-action="studio-room" data-id="${r.id}" aria-current="${r.id===studioRoom}"><strong>${esc(r.title)}</strong><small>${r.turns.some(t=>t.status==='RUNNING')?'执行中':esc(memberName(r.author))+' · '+ago(r.updated)}</small></button>`).join('')||'<p>暂无会话</p>'}</section>`;
 }).join('');
 const panel=room?`<header class="studio-room-head"><div><strong>${esc(room.title)}</strong><small>${room.scope==='team'?'全体成员可见':'仅自己可见'}${room.project?' · '+esc(find('projects',room.project)?.title):''}</small></div>
 ${tag(room.scope==='team'?'团队共享':'私有',room.scope==='team'?'green':'purple')}
 <button type="button" class="icon-btn" data-action="studio-refresh" aria-label="刷新会话">${icon('refresh')}</button></header>
 <div class="studio-thread" aria-label="会话记录">${room.turns.map(t=>studioTurn(t)).join('')||`<div class="studio-empty">${icon('ai')}<h2>这次想一起解决什么？</h2><p>可以先记下一条想法，再选模型处理。只有本会话的上下文会被引用。</p></div>`}</div>
 ${!writable()?'<p class="studio-hint">只读身份可查看团队会话。</p>':room.turns.some(t=>t.status==='RUNNING')?'<div class="studio-wait">正在执行 · 等待结果期间无需重复提交</div>':studioComposer(room)}`:
 `<div class="studio-empty">${icon('ai')}<h2>${search?'没有匹配的会话':'从一个话题开始'}</h2><p>团队会话支持多人接力。私有会话仅自己可见，可单独分享结论。</p>${writable()?btn('新建会话','studio-create','plus','primary'):''}</div>`;
 return `<div class="studio-layout"><aside class="studio-list">${nav}</aside><section class="studio-conversation">${panel}</section></div>`;
}
function studioTurn(t){
 const lead=studioTitle(t.routes.lead), sim=state.studio.offline||t.routes.lead==='demo';
 const status={RUNNING:'执行中',HANDOFF:'待本人回填',PENDING:'视频生成中',FAILED:'执行失败'}[t.status];
 const usage=t.agents.reduce((sum,a)=>sum+(a.tokens||0),0);
 const label=t.mode==='note'?'留言':(t.mode==='crew'?'Quote · 三智能体':studioModes[t.mode])+' · '+lead;
 const handoff=t.status==='HANDOFF'&&t.author===state.me.id&&writable();
 const poll=t.status==='PENDING'&&(t.author===state.me.id||admin())&&writable();
 return `<article class="studio-turn">
 <header>${avatar(t.author)}<strong>${esc(memberName(t.author))}</strong><time>${stamp(t.created)}</time><small>${esc(label)}</small>${status?tag(status,t.status==='FAILED'?'red':'orange'):''}</header>
 <p>${esc(t.goal)}</p>
 ${t.mode!=='note'?`<div class="studio-reply"><div class="studio-source">${icon('ai')}${t.mode==='manual'?'手工交接':sim?'模拟执行':'模型执行'} · ${t.includeHistory?'带入近期会话':'不带入历史'}${t.docTitle?' · '+esc(t.docTitle):''}${usage?' · '+usage.toLocaleString()+' tokens':''}</div>
 ${t.mode==='crew'?`<div class="studio-agents">${Object.entries(roleTitle).map(([role,name])=>{
   const a=t.agents.find(x=>x.role===role);
   return `<details><summary>${name} · ${esc(studioTitle(t.routes[role]))}</summary><p>${esc(a?.text||'暂无产物')}</p></details>`;
 }).join('')}</div>`:''}
 ${t.probe&&t.elapsed!=null?`<p>${tag(t.status==='FAILED'?'测试失败':t.mode==='video'?(t.status==='DONE'?'视频生成成功':'已提交，请查询视频状态'):t.matched?'测试通过':'已收到回复，内容未匹配',t.status==='FAILED'?'red':t.matched||t.status==='DONE'&&t.mode==='video'?'green':'orange')} · ${t.mode==='video'?'提交':'响应'}耗时 ${esc(t.elapsed)} 秒</p>`:''}
 ${t.text?`<p>${esc(t.text)}</p>`:''}${t.error?`<p class="form-errors">${esc(t.error)}</p>`:''}
 ${t.job?`<small>任务 ${esc(t.job)}</small> `:''}
 ${t.url?externalLink(t.url,'打开视频 · 链接有时效','small'):''}
 ${handoff?btn('查看任务并回填','studio-complete','edit','small',`data-id="${t.id}"`):''}
 ${poll?btn('查询视频状态','studio-poll','refresh','small',`data-id="${t.id}"`):''}
 </div>`:''}
 ${writable()&&t.status==='DONE'&&(t.text||t.mode==='note')?`<button class="text-btn studio-share" data-action="studio-share" data-id="${t.id}">摘录到团队知识库 ${icon('arrow')}</button>`:''}</article>`;
}
function studioComposer(room){
 studioMode=studioDrafts.get(room.id)?.mode||'single';
 const modes=Object.entries(studioModes).filter(([k])=>!state.studio.ownerDeepSeek||!['manual','video'].includes(k));
 return `<form id="studio-composer" data-id="${room.id}" data-version="${room.updated}">
 <div class="studio-options"><select aria-label="协作方式" name="mode">${modes.map(([k,label])=>`<option value="${k}" ${k===studioMode?'selected':''}>${label}</option>`).join('')}</select>
 <div id="studio-routes">${routeInputs(room)}</div></div>
 <textarea name="goal" rows="2" maxlength="6000" required aria-label="本轮内容" placeholder="输入任务、补充背景或给团队留言…"></textarea>
 <div class="studio-send"><div id="studio-context">${contextInputs()}</div><button type="submit" class="btn primary">发送 ${icon('arrow')}</button></div>
 <div class="studio-feedback" role="alert"></div></form>`;
}
function routeInputs(room){
 const mode=studioMode;
 if(mode==='note')return '<small>只保存文字，不调用模型</small>';
 if(mode==='crew'&&!state.studio.crew)return '<small>需 Python 3.11+ · 请联系管理员</small>';
 const options=visibleStudioModels().filter(m=>m.enabled&&(mode==='manual'?((m.personal||m.kind==='manual')&&(m.access!=='admin'||admin())):
  (m.allowed&&m.configured&&(!m.personal||room.scope==='private')&&(mode==='video'?m.kind==='video':['text','demo'].includes(m.kind)))));
 if(!options.length)return '<button type="button" class="text-btn" data-action="studio-tab" data-value="models">暂无可用通道 · 查看模型</button>';
 const rows=mode==='crew'?Object.entries(roleTitle):[['lead','模型']];
 return rows.map(([role,title])=>{
  const preferred=mode==='manual'?'tokenplan':state.studio.offline?(role==='writer'?'bailian':'deepseek'):'demo';
  const selected=options.find(o=>o.id===preferred)?.id||options[0].id;
  return `<label>${mode==='crew'?title:''}<select name="${role}" aria-label="${title}">${options.map(m=>`<option value="${m.id}" ${m.id===selected?'selected':''}>${esc(m.name)}</option>`).join('')}</select></label>`;
 }).join('');
}
function contextInputs(){
 if(studioMode==='note')return '<span>留言可供本会话后续引用</span>';
 if(studioMode==='video')return '<span>只发送本轮描述 · 按任务计费</span>';
 return `<label title="最多 8 轮，每轮最多 600 字提问和 900 字结果"><input type="checkbox" name="history" checked> 带入近 8 轮</label><select name="doc" aria-label="引用团队文档"><option value="">不引用文档</option>${state.docs.map(d=>`<option value="${d.id}">${esc(d.title)}</option>`).join('')}</select>`;
}
function handoffModal(t){
 openModal('手工交接 · '+studioTitle(t.routes.lead),`<p class="studio-hint">核对下方内容，在本人授权的交互工具中处理。平台不会代为调用。回填结果沿用本会话的可见范围。</p>
 <form id="studio-return" data-id="${t.id}"><textarea readonly aria-label="待交接内容" id="studio-handoff" rows="6">${esc(t.handoff)}</textarea>${btn('复制任务','studio-copy','docs','small')} ${terminalButton(studioModel(t.routes.lead))}
 ${field({name:'text',type:'textarea',rows:5,label:'回填处理结果',required:true})}${studioActions('保存回填')}</form>`);
}
function shareModal(t){
 openModal('确认分享摘录',`<p class="studio-hint">仅下方标题和正文将写入团队知识库，全体成员可见。请先删去敏感信息。原会话保持原有权限。</p>
 <form id="studio-publish">${field({name:'title',label:'文档标题',required:true},'工作室摘录 · '+stamp(t.created))}
 ${field({name:'content',type:'textarea',label:'分享正文',required:true,rows:9},t.text||t.goal)}
 ${studioActions('发布到团队知识库')}</form>`);
}

function composerHint(){
 const form=$('#studio-composer');if(!form?.elements)return;
 const data=new FormData(form),lead=data.get('lead');
 const invalid=studioMode!=='note'&&(!lead||(studioMode==='crew'&&(!data.get('writer')||!data.get('researcher'))));
 const routes=Object.keys(roleTitle).map(k=>data.get(k)).filter(Boolean);
 const mixed=routes.includes('demo')&&routes.some(k=>k!=='demo');
 $('[type=submit]',form).disabled=invalid||mixed;
 $('.studio-feedback',form).textContent=mixed?'模拟不能与真实模型混用，请为三个角色选择同一类通道。':
  invalid?'请重新选择可用通道，或改用留言、手工交接。':
  studioMode==='note'?'':studioMode==='manual'?'本人在外部工具处理，回填结果沿用本会话权限。':
  state.studio.offline||lead==='demo'?'模拟执行 · 不调用真实模型，不计费。':
  '将把所选内容发给 '+[...new Set(routes.map(studioTitle))].join('、')+'，可能产生费用。'+(studioMode==='crew'?'统筹还会收到两份草稿。':'');
}

document.addEventListener('input',event=>{
 if(event.target.name==='goal'&&event.target.form?.id==='studio-composer')rememberDraft(event.target.form);
});
document.addEventListener('change',event=>{
 const form=event.target.closest('#studio-composer');if(!form)return;
 if(event.target.name==='mode'){
  const context=studioDrafts.get(form.dataset.id);
  studioMode=event.target.value;
  $('#studio-routes').innerHTML=routeInputs(activeRoom());
  $('#studio-context').innerHTML=contextInputs();
  if(context)restoreDraft(form,{doc:context.doc,history:context.history});
 }
 rememberDraft(form);
 composerHint();
});
document.addEventListener('click',async event=>{
 const button=event.target.closest('[data-action^="studio-"]');if(!button)return;
 const {action,id,value}=button.dataset;
 const turn=activeRoom()?.turns.find(t=>t.id===id);
 try{
  if(action==='studio-tab'){studioTab=value;search='';return studioSwitch();}
  if(action==='studio-result'){studioTab='rooms';studioRoom=id;search='';if(route==='admin')location.hash='ai';return studioSwitch();}
  if(action==='studio-room'){studioRoom=id;return studioSwitch();}
  if(action==='studio-create')return createRoomModal();
  if(action==='studio-use'){
   if(pending)return;
   pending=true;
   try{
    const actor=state.me.id;
    const room=await post('studio/rooms',{title:studioTitle(id)+' · '+studioModes[value],scope:'private'});
    if(actor!==state?.me.id)return;
    studioRoom=room.id;studioTab='rooms';search='';
    studioDrafts.set(room.id,{mode:value,lead:id});
    await refresh();
   }finally{pending=false;}
   return;
  }
  if(action==='studio-terminal')return await openTerminal(button);
  if(action==='studio-config')return await configureChannel(id);
  if(action==='studio-clear'){
   if(pending||!window.confirm('确认清除 '+studioTitle(id)+' 的本机配置？新任务将无法使用此通道。'))return;
   pending=true;button.disabled=true;
   try{
    await post('admin/models/'+id,{action:'clear'});
    modal.close();await refresh();toast('已清除本机配置');
   }catch(e){$('.form-errors',modal).textContent=e.message;}
   finally{pending=false;button.disabled=false;}
   return;
  }
  if(action==='studio-policy')return policyModal(id);
  if(action==='studio-test'){
   if(button.disabled||testBlocker(studioModel(id),state.studio))return;
   const actor=state.me.id,video=id==='seedance';
   if(pending||!window.confirm(studioTitle(id)+' · '+(video?'提交一个纸船短片生成任务，可能收取视频费用。':'发送一次固定的 QWORK_OK 测试，可能消耗额度。')+'\n结果保存在新的私有会话，不发送已有资料。确认继续？'))return;
   pending=true;button.disabled=true;
   try{
    const result=await post('studio/models/'+id+'/test',{confirm:true});
    if(state?.me.id!==actor)return;
    studioTab='rooms';studioRoom=result.roomId;search='';if(route==='admin')location.hash='ai';
    await refresh();
   }finally{pending=false;button.disabled=false;}
   return;
  }
  if(action==='studio-complete')return handoffModal(turn);
  if(action==='studio-share')return shareModal(turn);
  if(action==='studio-copy'){
   const area=$('#studio-handoff');area.select();
   try{await navigator.clipboard.writeText(area.value);toast('已复制任务');}
   catch{toast('已选中文本，请使用系统复制快捷键');}
   return;
  }
  if(action==='studio-poll'){
   button.disabled=true;
   const result=await post('studio/rooms/'+studioRoom+'/poll',{turn:id});
   toast(result.status==='PENDING'?'视频还在生成中':'视频状态已更新');
  }
  if(['studio-refresh','studio-poll'].includes(action))await refresh();
 }catch(e){toast(e.message);button.disabled=false;}
});

document.addEventListener('submit',async event=>{
 const form=event.target;if(!form.id?.startsWith('studio-'))return;
 event.preventDefault();if(pending)return;
 const formData=new FormData(form),data=Object.fromEntries(formData),id=form.dataset.id;
 const submit=$('[type=submit]',form),error=$('.form-errors',form)||$('.studio-feedback',form);
 let label='已保存';
 try{
  pending=true;submit.disabled=true;
  if(form.id==='studio-config'){
   await post('admin/models/'+id,{...(form.elements.base_url?endpointData(form):data),action:'save'});
   form.reset();label=data.mode==='terminal'?'已绑定，请点击「打开终端」登录':'配置已保存，可点击「真实测试」验证';
  }else if(form.id==='studio-new'){
   const room=await post('studio/rooms',data);studioRoom=room.id;search='';studioMode='single';
   label='已创建'+(room.scope==='team'?'团队':'私有')+'会话';
  }else if(form.id==='studio-settings'){
   await post('studio/models/'+id,{access:data.access,enabled:data.enabled==='true'});label='已更新模型权限';
  }else if(form.id==='studio-return'){
   await post('studio/rooms/'+studioRoom+'/complete',{turn:id,text:data.text});label='已回填结果';
  }else if(form.id==='studio-publish'){
   await post('docs',{title:data.title,content:data.content,category:'AI 工作室'});label='已保存到团队知识库';
  }else if(form.id==='studio-composer'){
   const routes={};for(const k of Object.keys(roleTitle))if(data[k])routes[k]=data[k];
   const doc=data.doc||'',version=form.dataset.version,actor=state.me.id;
   if(!state.studio.offline&&['single','crew','video'].includes(data.mode)&&data.lead!=='demo'){
    const targets=Object.entries(routes).map(([role,key])=>roleTitle[role]+' · '+studioTitle(key)).join('，');
    const scope=activeRoom().scope==='team'?'全体成员可见':'私有会话 · 所选服务将收到本轮内容';
    const notes=[formData.has('history')?'带入近 8 轮':'不带入历史',doc?'引用《'+find('docs',doc).title+'》':'不引用文档'];
    if(!window.confirm([scope,targets,notes.join('，'),data.mode==='crew'?'统筹会收到两份草稿。最多调用 3 次，可能产生费用。':'此次调用可能产生费用。','确认发送？'].join('\n')))return;
   }
   const turn=await post('studio/rooms/'+id,{version,mode:data.mode,goal:data.goal,doc,docVersion:find('docs',doc)?.updated,
    includeHistory:formData.has('history'),routes});
   if(actor!==state?.me.id)return;
   studioDrafts.delete(id);
   form.reset();
   await refresh();
   if(actor!==state?.me.id||studioRoom!==id||route!=='ai'||studioTab!=='rooms')return;
   if(turn.status==='HANDOFF'&&!modal.open)return handoffModal(turn);
   if(turn.status==='RUNNING')return toast('已开始执行');
   return;
  }
  modal.close();await refresh();toast(label);
 }catch(e){error.textContent=e.message;}
 finally{pending=false;submit.disabled=false;}
});
setInterval(async()=>{
 if(route!=='ai'||!state||state.studio.offline||studioTab!=='rooms'||modal.open||pending||pollBusy||studioBusy()||
   !activeRoom()?.turns.some(t=>t.status==='RUNNING'))return;
 pollBusy=true;
 try{await refresh();}catch{if(state)toast('暂时无法同步 AI 会话');}finally{pollBusy=false;}
},2500);


