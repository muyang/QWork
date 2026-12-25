'use strict';
function discussionOpen(id){
 const meeting=find('meetings',id);
 if(!meeting)return toast('请刷新会议列表。');
 const thread=state.discussions[id]||{votes:{},messages:[],jobs:[],version:0};
 const ballot={yes:'支持',no:'反对',wait:'需讨论'};
 const choices=secModels('team');
 const requireFee=!choices.some(([k])=>k==='demo');
 const history=thread.jobs.map(ref=>{
  const j=secJob(ref.job);if(!j)return '';
  return `<div class="sec-member"><div>${secTag(j.status)} · ${esc(studioTitle(j.routes.lead))}<small>${esc(memberName(ref.by))} · ${stamp(j.created)}</small></div>
  ${secAction('查看与验收','job',j.id)}
  ${ref.adopted?tag('已写入纪要','green'):j.status==='ACCEPTED'&&admin()?btn('追加到纪要','discussion-minutes','','small',`data-id="${id}" data-job="${j.id}"`):''}</div>`;
 }).join('');
 openModal('会议讨论 · '+meeting.title,`<section id="discussion" class="dq-detail" data-id="${id}" data-version="${thread.version}" data-meeting="${esc(meeting.updated)}">
 <div class="dq-note">${secDateFor(meeting.start)} ${secTimeFor(meeting.start)} · ${esc(state.me.timezone)} · 公司全员可见<br>${esc(meeting.agenda||'可在会议中心补充议程')}</div>
 ${meeting.notes?'<h3>纪要</h3><pre>'+esc(meeting.notes)+'</pre>':''}
 <h3>真人表决</h3><p>${Object.entries(ballot).map(([k,label])=>btn(label+' '+Object.values(thread.votes).filter(v=>v===k).length,'discussion-vote','',thread.votes[state.me.id]===k?'small primary':'small',`data-vote="${k}" ${writable()?'':'disabled'}`)).join(' ')}</p>
 <p>${Object.entries(thread.votes).map(([uid,v])=>esc(memberName(uid))+' · '+ballot[v]).join('　')}</p>
 <h3>异步发言 · ${thread.messages.length}</h3><div class="sec-history">${thread.messages.map(m=>`<article><small>${esc(memberName(m.author))} · ${stamp(m.at)}</small><p>${esc(m.text)}</p></article>`).join('')||'<p>还没有发言。</p>'}</div>
 ${writable()?`<form id="disc-comment">${field({name:'text',type:'textarea',label:'我的意见',rows:2,required:true})}<button type="submit" class="btn small primary">提交发言</button></form>`:''}
 <h3>AI 讨论与纪要</h3>${history}
 ${writable()&&state.studio.crew&&choices.length?`<form id="disc-ai"><p>研究员与撰写人独立提案，统筹汇总。发送议题、议程前 1200 字、最近 6 条发言各前 450 字和表决结果。</p>
 ${field({name:'provider',type:'select',label:'全程使用同一模型 · 共 3 次分配',options:choices},'demo')}
 <label class="dq-check" ${requireFee?'':'hidden'}><input type="checkbox" name="confirm" ${requireFee?'required':''}>确认发送会议材料并承担可能产生的费用</label>
 <button type="submit" class="btn small primary">召集 AI 讨论</button></form>`:''}
 <div class="form-errors" role="alert"></div>
 <div class="form-actions">${btn('刷新讨论','discussion-refresh','refresh','small')}${writable()?btn('从纪要创建任务','discussion-task','plus','small'):''}</div></section>`);
 const el=$('.sec-history',modal);el.scrollTop=el.scrollHeight;
}
async function discussionPost(action,data){
 const wrap=$('#discussion',modal);if(!wrap||pending)return;
 const {id,version,meeting}=wrap.dataset;pending=true;
 const draft=$('#disc-comment textarea',wrap)?.value||'';
 const actor=state.me.id;
 try{
  if(action!=='refresh')await post('discussion/'+action,{id,version:Number(version),meetingVersion:meeting,...data});
  await refresh();
  if(state?.me.id!==actor||!wrap.isConnected||!modal.open)return;
  discussionOpen(id);
  if(action!=='comment'&&draft)$('#disc-comment textarea',modal).value=draft;
  if(action==='discuss')toast('已派单，稍后刷新讨论查看结果。');
 }catch(ex){$('.form-errors',wrap).textContent=ex.message;}finally{pending=false;}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-action^="discussion-"]');if(!b)return;
 const {id,action,vote,job}=b.dataset;
 if(action==='discussion-open')return discussionOpen(id);
 if(action==='discussion-task'){
  const m=find('meetings',$('#discussion').dataset.id);
  return form('tasks',{title:m.title,description:m.notes||m.agenda||'',project:m.project||''});
 }
 if(action==='discussion-vote')return discussionPost('vote',{vote});
 if(action==='discussion-minutes')return discussionPost('minutes',{job});
 if(action==='discussion-refresh')return discussionPost('refresh',{});
});
document.addEventListener('change',e=>{
 if(!e.target.matches('#disc-ai select'))return;
 const f=e.target.form,paid=e.target.value!=='demo';
 f.elements.confirm.checked=false;f.elements.confirm.required=paid;f.elements.confirm.closest('label').hidden=!paid;
});
document.addEventListener('submit',e=>{
 const f=e.target;if(!['disc-ai','disc-comment'].includes(f.id))return;e.preventDefault();
 if(f.id==='disc-comment')return discussionPost('comment',{text:f.elements.text.value});
 return discussionPost('discuss',{provider:f.elements.provider.value,confirm:f.elements.confirm.checked});
});
