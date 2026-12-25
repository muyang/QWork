'use strict';

// The session cookie identifies the account. This per-tab selection only names
// a company: the server resolves membership and role on every request.
const coStorageKey='qwork.company.v1';
function linkedCompanyId(){
 const ids=new URLSearchParams(location.search).getAll('company');
 if(!ids.length)return null;
 // A malformed or ambiguous link must not silently open a writable workspace.
 return ids.length===1&&/^[0-9a-f]{32}$/.test(ids[0])?ids[0]:'';
}
function currentCompanyId(){
 const linked=linkedCompanyId();
 if(linked!==null)return linked;
 try{
  const key=sessionStorage.getItem(coStorageKey);
  if(key&&/^[0-9a-f]{32}$/.test(key))return key;
 }catch{}
 return 'main';
}
function resetCompanyId(keepLink=false){
 try{sessionStorage.removeItem(coStorageKey);}catch{}
 if(keepLink)return;
 const url=new URL(location.href);
 if(url.searchParams.has('company')){
  url.searchParams.delete('company');
  history.replaceState(history.state,'',url);
 }
}
function unavailableCompany(){
 clearIdentity();
 $('#app').innerHTML=`<main class="loading"><section class="auth-form" id="co-unavailable">
  ${brand()}<h2>无法进入这家公司</h2>
  <p>请核对链接与账号。若尚未加入，请回到主工作区，在「我的公司」接受邀请。</p>
  ${btn('回到主工作区','co-main','arrow','primary')}
 </section></main>`;
}

(()=>{
 const errorBox='<div class="form-errors" role="alert"></div>';
 const companyAttr=id=>'data-id="'+esc(id)+'"';
 function enter(id){
  resetCompanyId();
  if(id!=='main'){
   if(!/^[0-9a-f]{32}$/.test(id))throw new Error('无效的公司编号');
   try{sessionStorage.setItem(coStorageKey,id);}catch{}
  }
  if(currentCompanyId()!==id)throw new Error('此浏览器阻止了标签页存储。请允许使用会话存储后再切换。');
  // Reload discards old drafts, board subscriptions and every company-specific cache.
  location.reload();
 }
 function companyRow(item,invitation){
  const active=item.id===state.company.id,attr=companyAttr(item.id);
  let actions;
  if(invitation){
   actions=btn('婉拒','co-decline','','small',attr)+btn('接受并进入','co-accept','check','small primary',attr);
  }else if(active){
   actions=tag('当前公司','green')+(item.role==='owner'?btn('改名','co-rename','edit','small'):'');
  }else{
   actions=btn('切换','co-switch','arrow','small',attr);
  }
  return `<article class="model-choice" data-company="${esc(item.id)}">
   <div><strong>${esc(item.name)}</strong>
   <small>${item.id==='main'?'主工作区':'独立公司'} · ${esc(roles[item.role])}</small></div>
   <div class="model-actions">${actions}</div></article>`;
 }
 function chooser(){
  const co=state.company;
  const link=location.origin+'/?company='+co.id+'#home';
  const incoming=co.invitations.map(i=>companyRow(i,true)).join('');
  openModal('我的公司',`<section class="dq-detail" id="co-list">
   ${incoming?`<h3>待处理邀请</h3><div class="model-choices">${incoming}</div><p>接受后，公司成员可以看到你的显示名、时区和公司内的角色。</p>`:''}
   <div class="model-picker-head"><h3>已加入 · ${co.items.length}</h3>${btn('新建公司','co-create','plus','small')}</div>
   <div class="model-choices">${co.items.map(i=>companyRow(i,false)).join('')}</div>
   <p>切换只影响当前标签页。请先保存草稿，切换后页面会重新载入。</p>
   ${co.isolated?`<div class="dq-note">独立公司的成员、资料和智能体单独保存。${state.studio.ownerDeepSeek?linkedDeepSeekGuide:'不继承主工作区凭据，负责人可在本机后台单独配置 API。'}</div>
    <div class="form-field"><label for="co-url">本公司直达链接 · 仅已加入的成员可访问</label>
     <input id="co-url" readonly value="${esc(link)}"></div>
    ${btn('复制直达链接','co-copy','link','small')}`:''}
   ${errorBox}
   <div class="form-actions">${btn('关闭','close-modal')}${admin()?
    btn(co.isolated?'邀请已有成员':'添加成员',co.isolated?'co-invite':'new-member','plus','primary',state.members.length>=7?'disabled':''):''}</div>
  </section>`);
 }
 function editor(action,id){
  const co=state.company;
  let title,fields,note,submit;
  if(action==='invite'){
   if(!co.isolated||!admin())return;
   title='邀请已有成员';
   fields=field({name:'email',type:'email',label:'主工作区的登录邮箱',required:true,placeholder:'person@example.com'})+
    field({name:'role',label:'在这家公司的权限',type:'select',options:['member','viewer','admin'].map(k=>[k,roles[k]])},'member');
   note='对方可在「我的公司」查看并接受邀请。仅在平台内通知，不发送邮件。';
   submit='发出邀请';
  }else if(action==='decline'){
   const invitation=co.invitations.find(i=>i.id===id);
   if(!invitation)return;
   title='婉拒公司邀请';
   fields='<p>'+esc(invitation.name)+' · '+esc(roles[invitation.role])+'</p>';
   note='婉拒后如果想加入，需要对方重新邀请。';
   submit='确认婉拒';
  }else{
   const create=action==='create';
   if(!create&&co.role!=='owner')return;
   title=create?'新建公司':'修改公司名称';
   fields=field({name:'name',label:'公司名称 · 最多 60 字',required:true,placeholder:'例如，远帆科技'},create?'':co.name);
   note=create?'你将作为负责人进入独立工作区。新公司从空白开始，可邀请主工作区已有成员。不继承主工作区凭据，负责人可在本机后台单独配置 API。':'所有成员都将看到新名称，原有资料和权限不变。';
   if(create&&co.canLinkDeepSeek){
    fields+='<label class="dq-check"><input type="checkbox" name="useOwnerDeepSeek">使用主工作区的 DeepSeek，仅限我本人</label>';
    note='新公司从你一人开始。勾选后，唯一的真实通道为 DeepSeek，费用计入原账号。仅你可启停，其他成员和管理员均无法调用。留空可在新公司单独配置 API。';
   }
   submit=create?'创建并进入':'保存名称';
  }
  openModal(title,`<form class="dq-detail" id="co-editor" data-op="${action}" data-id="${esc(id||'')}">
   ${action==='invite'?'<div class="dq-note">邀请加入 · '+esc(co.name)+'</div>':''}
   ${fields}<p>${note}</p>${errorBox}
   <div class="form-actions">${btn('返回','co-open')}<button type="submit" class="btn primary">${submit}</button></div>
  </form>`);
  const name=$('#co-editor [name=name]');
  if(name)name.maxLength=60;
  $('#co-editor input')?.focus();
 }
 async function save(action,data,button){
  if(pending)return;
  const actor=state.me.id, error=$('.form-errors',modal);
  pending=true;button.disabled=true;error.textContent='';
  try{
   const result=await post('companies/'+action,data);
   if(actor!==state?.me.id)return;
   if(action==='create'||action==='accept')return enter(result.id);
   await refresh();
   if(actor!==state?.me.id)return;
   if(button.isConnected&&modal.open)chooser();
   toast(({invite:'已发出站内邀请',rename:'已保存公司名称',decline:'已婉拒邀请'})[action]);
  }catch(e){
   if(error.isConnected&&modal.open)error.textContent=e.message;
   else if(state)toast(e.message);
  }finally{pending=false;button.disabled=false;}
 }
 document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action^="co-"]');
  if(button?.dataset.action==='co-main'){
   resetCompanyId();
   history.replaceState(null,'','/#home');
   return location.reload();
  }
  if(!button||pending||!state?.company?.enabled)return;
  const {action,id}=button.dataset;
  if(action==='co-open')return chooser();
  if(action==='co-copy'){
   const input=$('#co-url',modal);
   try{await navigator.clipboard.writeText(input.value);button.textContent='已复制直达链接';}
   catch{input.select();button.textContent='已选中链接，请手动复制';}
   return;
  }
  if(action==='co-switch'&&state.company.items.some(i=>i.id===id)){
   try{enter(id);}catch(e){$('.form-errors',modal).textContent=e.message;}
   return;
  }
  if(action==='co-accept')return save('accept',{id},button);
  if(['co-create','co-rename','co-invite','co-decline'].includes(action))editor(action.slice(3),id);
 });
 document.addEventListener('submit',event=>{
  const form=event.target;
  if(form.id!=='co-editor')return;
  event.preventDefault();
  const {op,id}=form.dataset;
  const data=op==='decline'?{id}:Object.fromEntries(new FormData(form));
  if(op==='create'&&data.useOwnerDeepSeek)data.useOwnerDeepSeek=true;
  return save(op,data,$('[type=submit]',form));
 });
})();
