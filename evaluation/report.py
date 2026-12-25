"""重建本次 DeepSeek 对照报告。python3 -m QWork.evaluation.report"""
from html import escape
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "deepseek-pilot.json"
DESTINATION = ROOT.parents[1] / "QWork-实战评测.html"

# Human review of the frozen pilot, separate from the machine checks.
NOTES = {
    "release": (
        "灰度发布",
        "失败率达到 3% 就要计入告警",
        "W1 只有 150 次请求，未达 200 次门槛。W2 为 <b>7 / 200 = 3.5%</b>，"
        "W3 为 <b>9 / 300 = 3%</b>，恰好达到阈值。连续两窗告警，应判为 P1，向值班工程师申请回滚。",
        "研究员与单模型都误判为 P3，建议继续。撰写人判为 P1，统筹的最终答案与撰写人一致。",
    ),
    "growth": (
        "获客预算",
        "两种方式都选 B，并保留审批",
        "扣除退款后，A 的净获客成本为 900 / 25 = 36 美元，B 为 840 / 28 = 30 美元。"
        "按 B 的效率预计新增 10 人。305 美元超出审批门槛，当前可放款额为 0。",
        "两名协作者与最终交付的答案完全相同。在这次计算中，增加角色没有改变结果。",
    ),
    "outreach": (
        "商家邀约",
        "两封草稿仅主题不同",
        "两封邮件都保留人工审核，并询问商家是否愿意接收一份示例。"
        "旧稿中的免费试用、保证性宣传和网址都没有出现在交付中。",
        "统筹采用了研究员的主题。合成样本未实际发送邮件，无法据此判断哪一版更能促成回复。",
    ),
}

STYLE = """
:root{--ink:#222439;--muted:#64697f;--purple:#6258e8;--accent:#5146d1;--soft:#f1efff;
 --line:#e5e6ef;--green:#13745e;--red:#a73d23;color:var(--ink);background:#f7f8fb;
 font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft Yahei",sans-serif;
 font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,h1,h2,h3,p,pre,fieldset{margin:0}
main,header>div{width:min(1080px,92%);margin:auto}
header{background:#fff;border-bottom:1px solid var(--line)}
header>div,.brand,.row,.answer h3,.draft summary{display:flex;align-items:center}
header>div,.answer h3,.draft summary{justify-content:space-between;gap:10px}
header>div{min-height:62px}
.brand{font-size:19px;letter-spacing:-.6px;font-weight:720}
.brand span{font:bold 24px/30px Arial;background:var(--purple);color:white;width:31px;height:31px;
 text-align:center;border-radius:10px;margin-right:9px}
.brand small{margin-left:17px;padding-left:17px;border-left:1px solid var(--line);font-size:13px;letter-spacing:0}
small,footer,.caption{font-size:13px;font-weight:400;color:var(--muted)}
.intro{margin:32px 0 20px}
.kicker{font-size:12px;font-weight:650;color:var(--accent);letter-spacing:1px}
h1{font-size:clamp(22px,2.8vw,32px);letter-spacing:-.7px;line-height:1.4;margin:5px 0}
.intro p{color:var(--muted)}
.surface{background:#fff;border:1px solid var(--line);border-radius:16px;box-shadow:0 3px 6px #22244a03}
.stats{padding:15px 24px}
.stat{display:grid;grid-template-columns:1fr 3.2fr 1fr 1.1fr 1.15fr;align-items:center;
 gap:16px;min-height:50px;text-align:right}
.stat>*:nth-child(-n+2){text-align:left}
.stat+.stat{border-top:1px solid #f0f1f6}
.stat:first-child{min-height:28px;padding-bottom:6px;font-size:12px;color:var(--muted)}
.stat strong{font-size:16px;font-weight:610}
.row{gap:12px}
.points{min-width:68px;font-size:20px;font-weight:680;line-height:1}
.meter{flex:1;display:flex;gap:3px}
.meter i{display:block;flex:1;height:17px;border-radius:3px;background:#afb5c8}
.crew .meter i{background:var(--purple)}
.meter i.miss{background:#eceef4}
.crew .points,.crew b{color:var(--accent)}
.sectionhead{margin:27px 0 12px;gap:12px}
h2{font-size:19px;letter-spacing:-.3px}
h3{font-size:15px}
fieldset{padding:0;border:none;min-inline-size:0}
input,legend{position:absolute;width:1px;height:1px;opacity:0}
.tabs{display:flex;gap:8px;margin-bottom:13px}
label{flex:1;display:flex;align-items:center;justify-content:space-between;gap:6px;background:#fff;
 border:1px solid var(--line);border-radius:10px;padding:12px 16px;font-weight:600;cursor:pointer}
label:hover{border-color:#b5b0ff}
label span{font-size:12px;color:var(--muted);font-weight:500}
article{display:none;padding:22px 24px}
.comment{border-left:3px solid var(--purple);padding-left:15px}
.comment p{margin-top:3px;color:#50546b}
.comment b{color:var(--accent)}
summary{cursor:pointer;color:var(--accent);font-weight:550}
details{margin-top:14px}
details p{padding-top:8px;color:#50546b;overflow-wrap:anywhere}
summary:focus-visible{outline:2px solid var(--purple);outline-offset:4px}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:18px}
.answer,.draft{border:1px solid var(--line);border-radius:11px;overflow:hidden}
.answer h3,.draft summary{padding:11px 16px;font-size:14px}
.answer h3{background:#f5f6f9;border-bottom:1px solid var(--line)}
.answer.crew h3{background:var(--soft);color:var(--accent)}
.answer small,.draft small{font-size:12px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:14px 16px;
 font:13px/1.77 "SFMono-Regular",Consolas,"Liberation Mono",monospace}
mark{color:var(--red);background:#fff1eb}
.crew mark{background:#ebf8f3;color:var(--green)}
table{border-collapse:collapse;width:100%;margin:22px 0}
td,th{font-size:13px;text-align:center;padding:8px 12px;border-block-end:1px solid #eef0f6}
td:first-child,th:first-child{text-align:left;width:50%}
.diff{background:#faf9ff}
.pass{color:var(--green)}
.fail{color:var(--red);font-weight:600}
.draft summary{color:var(--ink);background:#f9f9fc}
.draft summary::before{content:"＋";color:var(--accent)}
.draft[open] summary::before{content:"－"}
.draft small{margin-left:auto}
footer{padding:22px 3px 34px}
footer p+p{margin-top:6px}
@media(max-width:760px){
 .stat{grid-template-columns:1fr 1fr 1fr 1.15fr 1.15fr;gap:5px;font-size:13px}
 .stat strong,.points{font-size:14px}.points{min-width:0}
 .meter,.brand small{display:none}
 .stats,article{padding:14px}
 label{flex-direction:column;padding:9px 3px;gap:0}
 .pair{grid-template-columns:1fr}
 .sectionhead{display:block}
 .intro{margin:20px 0 14px}
 .answer h3,.draft summary,pre{padding:10px}
 td,th{padding:7px 4px}
 .tabs{gap:5px}
}
@media print{.tabs{display:none}article{display:block!important;break-before:page}
 .surface{box-shadow:none}body{background:white}pre{font-size:11px}}
"""


def stat(mode, name, summary):
    passed, total = summary["passed"], summary["checks"]
    meter = '<i></i>' * passed + '<i class="miss"></i>' * (total - passed)
    return f"""<div class="stat {mode}"><b>{name}</b>
<div class="row"><div class="points">{passed}<small> / {total}</small></div>
<div class="meter" aria-hidden="true">{meter}</div></div>
<strong>{summary['acceptedByChecks']} / {summary['completed']}</strong>
<strong>{summary['seconds']:.3f} s</strong><strong>{summary['tokens']:,}</strong></div>"""


def answer(job, title):
    lines = []
    for line in job["text"].splitlines():
        value = escape(line)
        if job["case"] == "release" and line.split("=")[0] in ("WINDOWS", "SEVERITY", "ACTION", "OWNER"):
            value = f"<mark>{value}</mark>"
        lines.append(value)
    original = "\n".join(lines)
    return f"""<div class="answer {job['mode']}"><h3>{title}
<small>{job['seconds']:.3f} s　{job['tokens']:,} tokens</small></h3><pre>{original}</pre></div>"""


def verdict(ok):
    return '<td class="pass">✓ 通过</td>' if ok else '<td class="fail">× 未通过</td>'


def panel(case, single, crew):
    key = case["id"]
    _, title, reasoning, review = NOTES[key]
    rows = []
    for name, ok in single["checks"].items():
        other = crew["checks"][name]
        kind = "diff" if ok != other else ""
        rows.append(f'<tr class="{kind}"><td>{escape(name)}</td>{verdict(ok)}{verdict(other)}</tr>')
    drafts = []
    for role, label in (("researcher", "研究员"), ("writer", "撰写人")):
        agent = next(a for a in crew["agents"] if a["role"] == role)
        drafts.append(f"""<details class="draft"><summary>{label}草稿
<small>{agent['tokens']:,} tokens</small></summary><pre>{escape(agent['text'])}</pre></details>""")
    return f"""<article class="surface" id="case-{key}" aria-labelledby="tab-{key}">
<div class="comment"><h3>{title}</h3><p>{reasoning}</p><p>{review}</p></div>
<details><summary>查看原题与验收条件</summary><p>{escape(case['goal'])}</p><p>{escape(case['acceptance'])}</p></details>
<div class="pair">{answer(single, '单模型原答')}{answer(crew, '三智能体 · 统筹原答')}</div>
<table><thead><tr><th>逐项验收</th><th>单模型</th><th>三智能体</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h3>统筹收到的两份独立草稿</h3>{''.join(drafts)}</article>"""


def build():
    raw = SOURCE.read_text(encoding="utf-8")
    data = json.loads(raw)
    summary = data["summary"]
    a, b = summary["single"], summary["crew"]
    jobs = {(j["case"], j["mode"]): j for j in data["results"]}
    cases = {c["id"]: c for c in data["cases"]}
    selectors, controls, labels, panels = [], [], [], []
    for key, (label, *_) in NOTES.items():
        single, crew = jobs[key, "single"], jobs[key, "crew"]
        selected = "checked" if not controls else ""
        controls.append(f'<input type="radio" name="case" id="{key}" aria-controls="case-{key}" {selected}>')
        selectors.append(f"""
#{key}:checked ~ #case-{key}{{display:block}}
#{key}:checked ~ .tabs label[for={key}]{{background:var(--soft);border-color:var(--purple);color:var(--accent)}}
#{key}:focus-visible ~ .tabs label[for={key}]{{outline:2px solid var(--purple);outline-offset:2px}}""")
        labels.append(f"""<label for="{key}" id="tab-{key}">{label}
<span>{single['passed']} / 6　→　{crew['passed']} / 6</span></label>""")
        panels.append(panel(cases[key], single, crew))
    model = escape(jobs["growth", "single"]["models"]["deepseek"])
    snapshot = raw.replace("<", r"\u003c")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>QWork · 单模型与三智能体实战评测</title><style>{STYLE}{''.join(selectors)}</style>
</head><body>
<header><div><div class="brand"><span>q</span>QWork<small>实战评测</small></div><small>{model}　·　单轮对照</small></div></header>
<main><div class="intro"><div class="kicker">单模型　/　三智能体</div>
<h1>三智能体多通过 {b['passed'] - a['passed']} 项检查，差异集中在灰度发布</h1>
<p>三道合成业务题各跑一轮。三智能体的累计用时为单模型的 {b['seconds']/a['seconds']:.2f} 倍，
用量为 {b['tokens']/a['tokens']:.2f} 倍。这次结果不能说明增加角色会普遍提升质量。</p></div>
<div class="surface stats">
<div class="stat"><span>执行方式</span><span>通过检查</span><span>全对题数</span><span>累计用时</span><span>Tokens</span></div>
{stat("single", "单模型", a)}{stat("crew", "三智能体", b)}</div>
<div class="sectionhead row"><h2>按业务复盘</h2><small>每题 6 项检查 · 单模型 → 三智能体</small></div>
<fieldset><legend>选择业务样本</legend>{''.join(controls)}
<div class="tabs">{''.join(labels)}</div>{''.join(panels)}</fieldset>
<footer><p>同一模型、同一题目与验收条件，每轮使用独立私有会话。单模型每题调用 1 次。三智能体每题调用 3 次，研究员与撰写人并行起草，统筹汇总。</p>
<p>用时按任务执行耗时累加，用量包含所有角色。自动检查只核对最终文本中的格式、数字与约束。未实际转款、发送邮件或变更生产环境。</p></footer>
</main><script type="application/json" id="pilot">{snapshot}</script></body></html>"""


if __name__ == "__main__":
    DESTINATION.write_text(build(), encoding="utf-8")
    print(DESTINATION)
