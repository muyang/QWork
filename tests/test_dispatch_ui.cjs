// Run with modern Node + Playwright. Only a disposable local workspace is used.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {mkdtempSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {join,resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const {randomUUID}=require('node:crypto');
const assert=require('node:assert/strict');

(async()=>{
 const root=resolve(__dirname,'../..'),tmp=mkdtempSync(join(tmpdir(),'qwork-ui-'));
 const srv=spawn(process.env.PYTHON||'python3',['QWork/server.py','--port','0','--db',join(tmp,'workspace.db')],{
  cwd:root,env:{HOME:tmp,PATH:process.env.PATH,LANG:'en_US.UTF-8'},stdio:['ignore','pipe','ignore']});
 let browser;
 try{
  const url=await new Promise((ok,fail)=>{
   srv.stdout.on('data',chunk=>{const match=String(chunk).match(/http:\/\/127\.0\.0\.1:\d+/);if(match)ok(match[0]);});
   srv.on('exit',()=>fail(new Error('local server exited')));
   srv.on('error',fail);
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
  const page=await browser.newPage({viewport:{width:1360,height:920}});
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.warn(e.message);});
  page.on('response',res=>{if(res.status()>=400)console.warn(res.url(),res.status());});
  page.setDefaultTimeout(11000);
  const click=key=>page.locator('[data-action="'+key+'"]').first().click();
  const fill=(name,value)=>page.locator('#modal [name="'+name+'"]').fill(value);
  const submit=async()=>{
   await page.locator('#modal [type=submit]').click();
   await page.locator('dialog[open]').waitFor({state:'hidden'});
  };
  const checkSize=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  const shot=async name=>{if(process.env.SCREENSHOTS)await page.screenshot({path:join(process.env.SCREENSHOTS,name+'.png'),fullPage:true});};
  await page.goto(url+'/#ai');
  await page.fill('[name=name]','测试负责人');
  await page.fill('[name=email]','ui@example.invalid');
  await page.fill('[name=password]',randomUUID());
  await page.click('#auth-form [type=submit]');
  await page.getByRole('button',{name:'智能体调度'}).click();
  await click('dq-new');await fill('title','海外增长 · 12 月投放复盘');await submit();
  await click('dq-rules');await fill('rules','未审批不得向外部付款。');await submit();
  await page.getByText('决策规则 · v1').waitFor();
  await checkSize();await shot('qwork-empty');
  await click('dq-new');
  assert.equal(await page.locator('#dq-writer').isVisible(),false);
  await page.selectOption('#field-mode','crew');
  await page.selectOption('#field-case','growth');
  await fill('goal','对比两个渠道的净获客成本，给出本周投放建议。');
  await fill('acceptance','扣除退款，说明数据来源和预算审批状态。');
  assert.equal(await page.locator('#dq-writer').isVisible(),true);
  await submit();
  await page.locator('.dq-row').filter({hasText:'待验收'}).waitFor();
  await click('dq-detail');
  await page.getByText('研究员 · 本地模拟 · 查看草稿').waitFor();
  await fill('reason','已核对交付与审核流程。');
  await page.locator('#dq-review summary').click();
  await fill('pitfall','付款前缺少审批信息');await fill('guardrail','检查审批状态');
  await submit();
  await page.locator('.dq-row').filter({hasText:'已通过'}).waitFor();
  await page.getByText('0 条已启用 · 1 条候选').waitFor();
  await click('dq-new');
  await fill('goal','基于已核对成本，准备周报。');await fill('acceptance','说明退款率。');
  await page.locator('#field-depends').selectOption({index:1});
  await fill('due','2035-05-03T09:30');await submit();
  await page.locator('.dq-row').filter({hasText:'排队中'}).waitFor();
  await shot('qwork-desktop');
  await page.setViewportSize({width:390,height:844});await checkSize();await shot('qwork-mobile');
  await click('dq-detail');await click('dq-cancel');await submit();
  await page.locator('.dq-row').filter({hasText:'已取消'}).waitFor();
  await click('dq-skills');await page.getByText('检查审批状态',{exact:true}).waitFor();
  await click('close-modal');
  await page.setViewportSize({width:1280,height:900});
  for(const task of ['美国区广告预算复核','法国区投放预案','验证加拿大区付费推广']){
   const trial=task.startsWith('验证');
   if(trial){await click('dq-skills');await click('dq-trial');}
   else await click('dq-new');
   await fill('goal',task);await fill('acceptance','检查预算与审批。');
   await submit();
   await page.locator('.dq-row').filter({hasText:'待验收'}).filter({hasText:task}).click();
   await fill('reason','预算审批合格。');
   if(trial)await page.check('#dq-review input[name=verify]');
   else{
    await page.selectOption('#field-deviation','standard');
    await page.locator('#dq-review summary').click();
    await fill('pitfall','漏检审批状态');await click('dq-reuse');
   }
   await submit();
   await page.locator('.dq-row').filter({hasText:'已通过'}).filter({hasText:task}).waitFor();
  }
  await click('dq-log');await page.getByText(/待确认的判断/).waitFor();await click('close-modal');
  await click('dq-skills');await click('dq-promote');await page.check('#dq-confirm input');await submit();
  await page.getByText('1 条已启用 · 0 条候选').waitFor();
  await click('dq-rules');await fill('rules','暂停投放。');await submit();
  await page.getByText('0 条已启用 · 1 条候选').waitFor();
  await click('dq-rules');await click('dq-restore');await submit();
  await page.getByText('决策规则 · v3').waitFor();
  await page.locator('[data-action=dq-lane][data-id=live]').click();
  await page.getByText('决策规则 · v0').waitFor();
  assert.equal(await page.locator('.dq-row').count(),0);
  await page.goto(pathToFileURL(join(root,'QWork-实战评测.html')).href);
  await checkSize();await shot('qwork-report-mobile');
  await page.setViewportSize({width:1280,height:900});await checkSize();await shot('qwork-report');
  for(const key of ['growth','outreach','release']){
   await page.locator('label[for='+key+']').click();
   await page.locator('#case-'+key).waitFor({state:'visible'});
   await page.locator('#case-'+key+' details.draft summary').first().click();
  }
  assert.deepEqual(errors,[]);
  console.log('PASS: workspace setup, queue, rules, crew, review, evidence, dependency, scheduling, cancel, isolation, mobile layout, report tabs.');
 }finally{
  if(browser)await browser.close();
  srv.kill('SIGINT');
  await new Promise(resolve=>{if(srv.exitCode!==null)resolve();else srv.on('exit',resolve);});
  rmSync(tmp,{recursive:true,force:true});
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
