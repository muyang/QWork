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
 // Emulate a default installation in a disposable home, with synthetic credentials
 // and an offline response for the UI's explicit connection test.
 const fixture=`
import sys
from pathlib import Path
sys.path.insert(0,'QWork')
import server, model_config, studio
model_config.DEFAULT_DB = Path(sys.argv[sys.argv.index('--db')+1]).resolve()
assert model_config.PROFILE.resolve().is_relative_to(model_config.DEFAULT_DB.parent)
model_config.save({'QWORK_DEEPSEEK_KEY':'synthetic-only','QWORK_DEEPSEEK_MODEL':'synthetic-model'})
def offline(key,host,path,body):
    assert key=='deepseek' and body['model']=='synthetic-model' and studio.models.isolated()
    return {'choices':[{'message':{'content':'QWORK_OK'}}]}
studio.models._request=offline
server.main()`;
 const srv=spawn(process.env.PYTHON||'python3',['-c',fixture,'--port','0','--db',join(tmp,'workspace.db')],{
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

  const go=route=>page.goto(url+'/#'+route);
  const close=()=>page.locator('#modal [data-action="close-modal"]').first().click();
  const row=goal=>page.locator('.sec-row').filter({hasText:goal});
  const detail=goal=>row(goal).locator('.sec-subject').click();
  const ready=goal=>row(goal).filter({hasText:'待验收'}).waitFor();
  await go('home');
  await page.fill('[name=name]','测试负责人');
  await page.fill('[name=email]','ui@example.invalid');
  const ownerPassword=randomUUID();
  await page.fill('[name=password]',ownerPassword);
  await page.click('#auth-form [type=submit]');
  await page.fill('#sec-plan textarea','调研美国 AI 客服市场\n下午三点开产品会议\n我来整理投放数据');
  await page.click('#sec-plan [type=submit]');
  await row('调研美国').waitFor();
  await checkSize();
  assert.equal(await page.locator('.sec-row').count(),3);
  await row('调研美国').locator('[data-action=sec-approve]').click();
  await ready('调研美国');
  await detail('调研美国');
  await fill('reason','已检查模拟交付物。');await submit();
  await row('调研美国').filter({hasText:'已通过'}).waitFor();
  await detail('产品会议');
  await page.check('#sec-approve [name=share]');await submit();
  await detail('产品会议');
  await fill('text','优先验证客服自动分流');await page.click('#disc-comment [type=submit]');
  await page.locator('.sec-history').getByText('优先验证客服自动分流').waitFor();
  await click('discussion-vote');
  await page.locator('[data-action=discussion-vote].primary').waitFor();
  await close();
  await page.locator('#toast.visible').waitFor({state:'hidden'});
  await shot('qwork-secretary');
  await click('sec-report');await click('sec-publish');
  assert.equal(await page.inputValue('#modal [name=next]'),'下午三点开产品会议');
  assert.equal(await page.inputValue('#modal [name=done]'),'');
  await close();
  const peerEmail='peer@example.invalid',peerPassword=randomUUID();
  await click('co-open');await click('new-member');
  await fill('name','小陈');await fill('email',peerEmail);
  await fill('specialty','海外增长');await fill('password',peerPassword);await submit();
  await go('home');
  await page.fill('#sec-plan textarea','@小陈 确认投放数据');await page.click('#sec-plan [type=submit]');
  await detail('@小陈');
  await page.check('#sec-approve [name=share]');await submit();
  const peer=await browser.newPage({viewport:{width:1280,height:850}});
  peer.setDefaultTimeout(10000);peer.on('pageerror',e=>errors.push(e.message));
  await peer.goto(url+'/#home');await peer.fill('[name=email]',peerEmail);
  await peer.fill('[name=password]',peerPassword);await peer.click('#auth-form [type=submit]');
  await peer.locator('.sec-side').getByText(/确认投放数据/).waitFor();
  assert.equal(await peer.locator('.sec-row').count(),0);
  assert.equal(await peer.getByText(/调研美国/).count(),0);
  await peer.click('[data-action=discussion-open]');
  await peer.locator('.sec-history').getByText('优先验证客服自动分流').waitFor();
  await peer.click('[data-vote=no]');
  await peer.locator('[data-vote=no].primary').waitFor();
  await peer.keyboard.press('Escape');
  await detail('产品会议');await click('discussion-refresh');
  await page.getByText(/小陈 · 反对/).waitFor();
  await page.click('#disc-ai [type=submit]');
  await page.locator('#discussion [data-action=sec-job]').waitFor();
  await close();
  await go('talents');
  await page.waitForSelector('[data-action=tv-hire][data-id=frontend]');
  await checkSize();
  await page.click('[data-action=tv-hire][data-id=frontend]');
  await page.click('#tv-form [type=submit]');
  await page.locator('#modal [data-action=tv-send]').click();
  await fill('goal','评审首页可访问性');
  await fill('time','11:30');await submit();
  await row('评审首页').waitFor();
  await go('talents');await page.click('[data-action=tv-tab][data-id=catalog]');
  await page.click('[data-action=tv-hire][data-id=market]');
  await page.click('#tv-form [type=submit]');
  await page.locator('#modal [data-action=tv-send]').waitFor();
  await close();await go('home');
  await click('sec-race');await fill('goal','两版产品文案');await submit();
  await detail('两版产品文案');await submit();
  await row('两版产品文案').filter({hasText:'待评选'}).waitFor();
  await detail('两版产品文案');
  await page.selectOption('#sec-judge [name=winner]',{index:1});
  await fill('reason','措辞简明');await submit();
  await row('两版产品文案').filter({hasText:'已评选'}).waitFor();
  await go('company');
  await page.locator('.tv-seat').first().waitFor();
  await checkSize();await page.locator('#toast.visible').waitFor({state:'hidden'});
  await shot('qwork-company');
  await page.click('[data-action=tv-view][data-id=list]');
  await checkSize();
  await go('home');
  await click('co-open');await click('co-create');await fill('name','远帆工作室');
  await page.click('#co-editor [type=submit]');
  await page.locator('.sec-switch').filter({hasText:'远帆工作室'}).waitFor();
  assert.equal(await page.locator('.sec-row').count(),0);
  await click('co-open');
  const direct=await page.inputValue('#co-url');
  assert.match(new URL(direct).search,/^\?company=[a-f0-9]{32}$/);
  assert.equal(new URL(direct).origin,url);
  assert.equal(new URL(direct).hash,'#home');
  // An authenticated non-member must see a deliberate choice, never the main inbox.
  await peer.goto(direct);
  await peer.waitForSelector('#co-unavailable');
  assert.equal(await peer.locator('#sec-plan').count(),0);
  await peer.click('[data-action=co-main]');
  await peer.locator('.sec-side').getByText(/确认投放数据/).waitFor();
  assert.equal(new URL(peer.url()).search,'');
  await click('co-invite');await fill('email',peerEmail);
  await page.click('#co-editor [type=submit]');await page.waitForSelector('#co-list');
  await peer.reload();await peer.click('[data-action=co-open]');
  await peer.click('[data-action=co-accept]');
  await peer.locator('.sec-switch').filter({hasText:'远帆工作室'}).waitFor();
  assert.equal(await peer.locator('.sec-side').getByText(/确认投放数据/).count(),0);
  await peer.close();
  await close();
  await click('logout');await page.waitForSelector('#auth-form');
  await page.goto(direct);
  await page.fill('[name=email]','ui@example.invalid');
  await page.fill('[name=password]',ownerPassword);
  await page.click('#auth-form [type=submit]');
  const inCompany=page.locator('.sec-switch').filter({hasText:'远帆工作室'});
  await inCompany.waitFor();
  assert.equal(await page.locator('.sec-row').count(),0);
  await page.reload();await inCompany.waitFor();
  await click('co-open');await click('co-switch');await row('评审首页').waitFor();
  assert.equal(new URL(page.url()).search,'');
  await page.goto(url+'/?company=invalid#home');
  await page.waitForSelector('#co-unavailable');
  assert.equal(await page.locator('#sec-plan').count(),0);
  await page.goto(direct);await inCompany.waitFor();
  await click('logout');await page.waitForSelector('#auth-form');
  assert.equal(new URL(page.url()).search,'');
  await page.fill('[name=email]','ui@example.invalid');
  await page.fill('[name=password]',ownerPassword);await page.click('#auth-form [type=submit]');
  await row('评审首页').waitFor();
  await go('admin');await click('sec-policy');
  await page.selectOption('#sec-settings [name=mode]','B');await submit();
  await go('home');
  await page.locator('.sec-composer').filter({hasText:'日常协助'}).waitFor();
  await page.locator('#toast.visible').waitFor({state:'hidden'});
  await click('co-open');await click('co-create');await fill('name','测试公司 · solo');
  const linkChoice=page.locator('#co-editor [name=useOwnerDeepSeek]');
  assert.equal(await linkChoice.isChecked(),false);
  await linkChoice.check();await page.click('#co-editor [type=submit]');
  await page.locator('.sec-solo').filter({hasText:'尚未实测'}).waitFor();
  await page.locator('.sec-composer').filter({hasText:'逐项审批'}).waitFor();
  assert.equal(await page.inputValue('#sec-plan [name=provider]'),'demo');
  assert.equal(await page.inputValue('#sec-plan [name=smart]'),'');
  assert.equal(await page.locator('#sec-plan [name=provider] option').count(),2);
  await checkSize();await shot('qwork-solo');
  await page.click('.sec-solo a[href="#admin"]');
  const probe=page.locator('[data-action=studio-test][data-id=deepseek]');
  await probe.waitFor();assert.equal(await page.locator('.studio-model').count(),2);
  assert.equal(await page.locator('[data-action=studio-config]').count(),0);
  const toggle=async enabled=>{
   await page.click('[data-action=studio-policy][data-id=deepseek]');
   assert.equal(await page.locator('#studio-settings select[name=access]').count(),0);
   await page.selectOption('#studio-settings [name=enabled]',String(enabled));await submit();
   await page.waitForSelector('[data-action=studio-test][data-id=deepseek]:'+(enabled?'enabled':'disabled'));
  };
  await toggle(false);await page.reload();
  await page.waitForSelector('[data-action=studio-test][data-id=deepseek]:disabled');
  await toggle(true);await checkSize();await shot('qwork-solo-admin');
  page.once('dialog',dialog=>dialog.accept());
  await probe.click();await page.waitForURL('**/#ai');
  await page.getByText('QWORK_OK',{exact:true}).first().waitFor();
  await go('home');await page.locator('.sec-solo').filter({hasText:'上次测试通过'}).waitFor();
  const brief='https://www.miowl.com/是数字艺术画框的项目平台，目前想测试北美需求市场与价格设置区间，帮我招募相关Agent组建团队，并策划投放策略与内容';
  await page.fill('#sec-plan textarea',brief);
  await page.selectOption('#sec-plan [name=provider]','deepseek');
  await page.click('#sec-plan [type=submit]');
  await page.locator('.sec-brief').filter({hasText:brief}).waitFor();
  assert.equal(await page.locator('.sec-row time').filter({hasText:'异步'}).count(),5);
  await checkSize();await shot('qwork-team-brief');
  await click('sec-recruit');await page.locator('#sec-recruit').waitFor();
  assert.equal(await page.locator('#sec-recruit .sec-member').count(),5);
  await submit();await page.locator('.sec-solo').filter({hasText:'5 位 AI 在岗'}).waitFor();
  await page.reload();await row('定价区间实验').filter({hasText:'商业分析师（已关联）'}).waitFor();
  assert.equal(await page.locator('[data-action=sec-recruit]').count(),0);
  await detail('投放策略与止损条件');
  assert.ok(await page.locator('#sec-approve [name=confirm]').isVisible());
  await close();
  await click('sec-new');assert.equal(await page.inputValue('#sec-edit [name=time]'),'09:00');await close();
  await page.setViewportSize({width:390,height:844});
  for(const [route,sel] of [['home','.sec-page'],['company','[data-action=tv-view]'],['talents','[data-action=tv-tab]'],['hub','.page-head']]){
   await go(route);await page.locator(sel).first().waitFor();
   console.log('layout',route);
   await checkSize();
   if(route==='home')await shot('qwork-secretary-mobile');
  }
  assert.deepEqual(errors,[]);
  console.log('PASS: secretary, report privacy, dispatch review, two logins, meeting, votes, crew, hiring, delegation, race, office, company invitation and switching, policy, mobile.');
 }finally{
  if(browser)await browser.close();
  srv.kill('SIGINT');
  await new Promise(resolve=>{if(srv.exitCode!==null)resolve();else srv.on('exit',resolve);});
  rmSync(tmp,{recursive:true,force:true});
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
