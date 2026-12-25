"""Build an offline HTML demo from the real UI and an isolated synthetic fixture.

No running workspace, .env, tokens or real user data are read or embedded.
Run from the repository root: python3 QWork/scripts/build_standalone.py
"""
import argparse
import json
import sys
import tempfile
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import App, seed_demo


def replace_between(source, start, end, replacement):
    before, found, remainder = source.partition(start)
    if not found or end not in remainder:
        raise RuntimeError("Standalone build target not found: " + start)
    return before + replacement + end + remainder.split(end, 1)[1]


def build(output):
    with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {}, clear=True):
        app = App(Path(temp) / "demo.db")
        seed_demo(app)
        with app.store.connect() as db:
            owner = app.store.members(db)[0]
            seed = app.state(owner)
            for name in ("talents","secretary","discussions","direct"):
                seed.pop(name, None)
            seed.pop("studio", None)  # Standalone identities and policy use synthetic data only.
            seed["strokes"] = {b["id"]:app.board(owner,b["id"])["strokes"] for b in seed["boards"]}
    seed["quote"] = {"enabled": True, "api": False, "description":"离线演示模拟"}
    seed["development"] = {"repository":"Quote（演示示例）", "branch":"demo/workspace", "changed_files":0,
                           "commits":[{"hash":"demo001", "subject":"示例：团队协作工作区与 Quote 执行适配器", "author":"QWork 演示团队", "date":owner.get("created",seed["projects"][0]["created"])}]}
    # Include a pending example for a complete AI review walkthrough.
    run_id = "demo_ai_workflow"
    seed["runs"] = [{"id":run_id,"goal":"【演示】整理本周研发与增长任务，输出团队行动计划", "project":seed["projects"][0]["id"], "author":owner["id"], "created":seed["projects"][0]["created"], "updated":seed["projects"][0]["created"], "status":"AWAITING_APPROVAL", "thread_id":"demo_thread_workflow", "team_id":"demo_team_workflow", "demo":True,
                     "result":{"status":"AWAITING_APPROVAL","approval":{"status":"PENDING","question":"【离线模拟】方案草稿已完成，请负责人审核后继续生成演示行动计划。"},"tasks":[{"task_id":"demo_research","title":"研究目标与约束（演示）","status":"DONE","assignee":"researcher"},{"task_id":"demo_write","title":"整理方案草稿（演示）","status":"DONE","assignee":"writer"},{"task_id":"demo_lead","title":"人工审批后汇总（演示）","status":"PENDING","assignee":"lead"}],"artifacts":[{"artifact_id":"demo_draft","name":"团队行动草稿 · 示例","kind":"text/markdown","chars":70,"preview":"【离线演示模板，非模型生成】\n1. 明确本周目标与验收标准\n2. 分配研发和增长任务\n3. 同步阻塞并安排评审"}]}}]
    static = ROOT / "static"
    studio = (static / "studio.js").read_text()
    office = (static / "office.js").read_text().replace('crypto.randomUUID()', 'demoId()')
    office = office.replace('笔画共享保存，每 3 秒同步。','笔画保存在此浏览器，支持画笔、矩形和文字演示。')
    office = office.replace('已同步 · ', '本地已保存 · ')
    office = office.replace('本地 Quote 仓库…', '演示仓库示例…').replace('本地 ${esc(data.repository)} 仓库', '${esc(data.repository)} 仓库')
    office = office.replace('只读查看分支、工作区变更数量与最近提交；不执行推送、合并或重置。','离线示例数据，用于展示分支与提交记录布局，不读取本机 Git 仓库。')
    app_js = (static / "app.js").read_text()
    app_js = replace_between(app_js, 'async function api(', 'const post =', 'async function api(path, options={}) { return standalone.api(path, options); }\n')
    app_js = replace_between(app_js, 'function auth() {', 'function shell(){', 'function auth() { standaloneChooseMember(); }\n')
    app_js = replace_between(app_js, 'function footer(){', 'function taskRows(', 'function footer(){return `<footer class="footer"><span>QWork · 独立 HTML 演示</span><span>${standalone.persistent?"本地保存 · 无需服务端":"仅当前打开期间有效"}</span></footer>`;}\n')
    app_js = replace_between(app_js, 'function engineHelp(){', "document.addEventListener('click'", 'function engineHelp(){openModal("独立 HTML 演示",`<p class="detail-description">这是完全离线的界面与交互演示。AI 任务由内置模板模拟分解、审批和产物，未连接真实模型、Quote 服务或数据库，也不会产生 API 费用。</p><p class="hint">真实多人协作与 AI 执行请使用 QWork 服务端版本。</p>`);}\n\n')
    app_js = app_js.replace('bindBoard(); bindOffice();','bindBoard(); bindOffice(); standaloneDecorate();')
    app_js = app_js.replace("Quote 审批${state.quote.enabled?'已启用':'待连接'}", '独立演示 · 离线模式')
    app_js = app_js.replace("state.quote.enabled?'已启用执行适配器。任务运行时会校验实际连接和模型配置。':'尚未启用持久化审批。协作会话和模型管理可独立使用。'", "'离线模拟流程 · 模板演示任务分解、人工审批和产物，不会调用模型或产生费用。'")
    app_js = app_js.replace('同步 / 关联 Quote','离线演示说明').replace("if(action==='sync-run'){", "if(action==='sync-run'){return engineHelp();} if(action==='unused-sync-run'){")
    app_js = app_js.replace('提交后将真实调用 Quote，可能产生模型费用。执行使用 50,000 token 上限和人工审批门。','此操作使用离线模板模拟任务与人工审批，不调用模型或产生费用。')
    app_js = app_js.replace('新执行默认开启人工审批，预算上限 50,000 tokens，最多 8 个任务。同时允许 2 个执行；模型费用由 Quote 自身预算与用量机制管理。','所有 AI 执行均为离线模拟。提交目标后可演示任务拆解、人工审批与产物预览，不调用真实模型。')
    app_js = app_js.replace('新执行默认开启人工审批，预算上限 50,000 tokens，最多 8 个任务。同时允许 2 个执行；模型费用由 Quote 自身预算与配额机制管理。','所有 AI 执行均为离线模拟，不调用模型或产生费用。')
    app_js = app_js.replace('提交到 Quote','开始模拟流程').replace('审批决定已提交给 Quote','模拟审批决定已保存').replace('已提交到 Quote','已创建模拟任务')
    app_js = app_js.replace('创建后，请由你将登录地址与初始密码告知成员。系统不会自动发送邀请。','此处添加演示身份，不创建真实账户，也不保存密码。')
    app_js = app_js.replace(",{name:'password',label:'初始登录密码（至少 10 位）',type:'password',required:true,minlength:10}", '')
    app_js = '\n'.join(line for line in app_js.splitlines() if not line.startswith('setInterval(async()=>'))
    # Keep initialization as the last statement after all scripts have been inlined.
    if not app_js.rstrip().endswith('boot();'):
        raise RuntimeError('UI boot location changed')
    app_js = app_js.rstrip()[:-len('boot();')]
    adapter = (static / "standalone.js").read_text()
    css = (static / "style.css").read_text() + '''\n.demo-notice{display:flex;align-items:center;gap:12px;justify-content:space-between;border:1px solid #e5dff6;border-radius:7px;background:#f1edfb;padding:9px 12px;margin-bottom:22px;font-size:10px;color:#8e80b6}.demo-notice>span:first-child{font-weight:650;white-space:nowrap}.demo-notice button{border:0;color:#7664b0;background:transparent;font-size:10px;white-space:nowrap}.demo-actions{display:flex;gap:10px;flex-wrap:wrap}.demo-welcome{padding:50px 30px;max-width:740px;margin:0 auto}.demo-welcome .brand{padding-left:0}.demo-welcome h1{font-size:25px}.demo-member-list{display:grid;grid-template-columns:repeat(2,1fr);gap:15px;margin-top:30px}.demo-member-list .btn{padding:18px;flex-direction:column;align-items:flex-start}.demo-member-list small{color:#9b98ad;font-size:10px}.demo-notice>span:nth-child(2){flex:1}@media(max-width:650px){.demo-notice{gap:7px;font-size:9px;flex-wrap:wrap}.demo-notice>span:nth-child(2){order:3;flex-basis:100%;font-size:8px}.demo-notice button{margin-left:auto}.demo-member-list{grid-template-columns:1fr}}\n'''
    seed_json = json.dumps(seed, ensure_ascii=False).replace('<', '\\u003c')
    script = 'const STANDALONE_SEED = '+seed_json+';\n'+adapter+'\n'+office+'\n'+studio+'\n'+app_js+'\nboot();\n'
    # Prevent source text from accidentally terminating its HTML container.
    script = script.replace('</script', '<\\/script')
    html = (static / "index.html").read_text()
    html = html.replace('<title>QWork · 一起，把工作交付给世界</title>', '<title>QWork · 独立离线演示</title>')
    html = html.replace('<link rel="stylesheet" href="/style.css">', '<style>'+css+'</style>')
    html = html.replace('  <script src="/office.js" defer></script>\n', '').replace('  <script src="/app.js" defer></script>\n','')
    html = html.replace('  <script src="/studio.js" defer></script>\n', '')
    html = html.replace('  <script src="/dispatch.js" defer></script>\n', '')
    for name in ("secretary", "discussion", "companies", "talent", "chat"):
        html = html.replace(f'  <script src="/{name}.js" defer></script>\n', '')
        html = html.replace(f'  <link rel="stylesheet" href="/{name}.css">\n', '')
    html = html.replace('<head>' , '<head>\n  <meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob:; connect-src \'none\'; base-uri \'none\'; form-action \'none\'">')
    html = html.replace('</body>', '<noscript>此演示需要启用 JavaScript。</noscript>\n<script>'+script+'</script>\n</body>')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding='utf-8')
    print(str(output))
    print('Size: '+str(output.stat().st_size)+' bytes; CSS, JS and synthetic data embedded; no network dependency.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT.parent / 'QWork-Demo.html')
    args = parser.parse_args()
    build(args.output.resolve())
