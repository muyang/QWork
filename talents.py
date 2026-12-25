"""Workspace-local AI staff and hiring ledger.

Caller owns the transaction (BEGIN IMMEDIATE for writes). Only Dispatch can
reserve work or record outcomes. Neither a profile nor a template grants access
to a model, a tool, another room or an external account.
"""
from __future__ import annotations

import json
import re
from uuid import uuid4

if __package__:
    from .common import Problem, now, text
else:
    from common import Problem, now, text


# id, department, job title, visible skills / matching terms, deliverable
_ROLES = (
    ("strategy", "战略管理", "战略顾问", "战略 定位 商业模式 竞争壁垒", "列出目标与约束，比较两条可行路径，给出关键假设、验证成本和放弃条件。"),
    ("analyst", "战略管理", "商业分析师", "商业分析 单位经济 收入预测 定价 商业计划", "拆解收入和成本，展示数据口径与计算，区分已知量和假设，给出敏感性分析。"),
    ("pm", "产品中心", "产品经理", "产品 需求 产品经理 PRD 用户故事 路线图", "写出目标用户、关键场景、范围边界、优先级及可复现的验收标准。"),
    ("research", "产品中心", "用户研究员", "用户研究 访谈 调研问卷 可用性测试", "围绕目标拟定非诱导性问题，说明样本与偏差，区分观察、解释和待验证的推断。"),
    ("designer", "设计中心", "品牌设计师", "视觉 品牌 海报 标识 配色 logo", "提供视觉方向、版式层级、色彩与字体建议，以及便于设计执行的尺寸和素材清单。"),
    ("ux", "设计中心", "交互设计师", "交互 UI UX 界面 原型 设计稿", "按用户操作顺序说明页面布局、状态转换、异常恢复和键盘可用性检查。"),
    ("cto", "研发中心", "技术负责人", "CTO 技术方案 技术选型 技术路线 研发管理", "对照资源和交付期限评估技术方案，标出依赖、里程碑、维护成本和决策条件。"),
    ("architect", "研发中心", "系统架构师", "架构 系统设计 数据库 扩容 架构师", "给出系统边界、数据流、关键接口和故障处置，列出增量迁移与回滚步骤。"),
    ("frontend", "研发中心", "前端工程师", "前端 React Vue CSS HTML 浏览器", "给出组件及交互实现草案，覆盖加载、空态、错误、移动端和可访问性验证。"),
    ("backend", "研发中心", "后端工程师", "后端 API 接口 Python Rust 服务端", "明确输入输出、权限、并发和错误路径，给出最小实现与对应测试用例。"),
    ("fullstack", "研发中心", "全栈工程师", "全栈 开发 编程 实现功能 代码 修复", "串联前后端与数据层，给出最小改动、测试和回滚路径。未实测的结果须注明。"),
    ("devops", "研发中心", "运维工程师", "运维 DevOps 部署 灰度 告警 故障 回滚 上线", "逐项核对告警阈值和影响范围，提出升级、暂停与恢复条件。只提交操作建议。"),
    ("qa", "质量保障", "测试工程师", "测试 回归 验收 边界 QA", "把需求转成有前置条件、输入、操作与预期结果的用例，覆盖失败路径和边界。"),
    ("reviewer", "质量保障", "代码审查员", "代码审查 代码评审 review 缺陷", "按影响排序，列出问题证据、触发条件、修复和回归测试建议，区分事实与推测。"),
    ("ai", "AI 研发", "AI 工程师", "模型 RAG 检索 提示词 推理", "列清任务、数据边界、检索与推理方案，给出效果基准、延迟、成本及降级方案。"),
    ("agents", "AI 研发", "智能体工程师", "智能体 Agent 多智能体 调度 编排", "拆分智能体职责和输入输出，约束调用预算、失败重试、人工审批与停止条件。"),
    ("eval", "AI 研发", "模型评测专家", "评测 赛马 盲测 模型对比 基准测试", "预先确定可比条件、样本和评分方法，列出失败案例和适用边界，避免样本泄漏。"),
    ("data", "数据分析", "数据分析师", "数据分析 数据 SQL 指标 报表 漏斗", "先核对字段与时间窗口，说明分母和缺失值，列出公式、异常与可验证的结论。"),
    ("market", "海外增长", "市场研究员", "市场 市场调研 竞品 市场研究 出海", "分层梳理目标市场、竞品与需求，标注信息来源和未验证假设，提出小规模验证。"),
    ("seo", "海外增长", "SEO 专家", "SEO 搜索 关键词 自然流量", "按搜索意图整理关键词与页面映射，列出内容优先级及排名或转化验证办法。"),
    ("ads", "海外增长", "广告投放专家", "广告 投放 获客 CAC ROI 预算分配", "核对退款和归因口径，比较净获客成本，注明预算、审批限制和停止投放条件。"),
    ("social", "海外增长", "社媒运营", "社媒 社交媒体 TikTok LinkedIn 社区", "按渠道、受众和时区制定内容节奏，交付样稿、互动计划及反馈指标。"),
    ("copy", "内容创意", "营销文案", "文案 推广 标题 介绍 营销", "只使用已核准的产品事实，起草适合目标受众的标题、卖点和具体行动邀请。"),
    ("editor", "内容创意", "英文编辑", "英文 英语 翻译 校对 本地化 英文邮件", "保持事实和专有名词一致，按目标地区习惯润色英文，标明有歧义的承诺和术语。"),
    ("video", "内容创意", "视频导演", "视频 分镜 脚本 配音 短片 AIGC", "按时长列出镜头、画面、动作、旁白与素材需求。交付可执行的分镜脚本。"),
    ("sales", "商务销售", "客户开发顾问", "销售 商机 线索 邀约 开发信 商务", "明确客户痛点、资格判断与下一步行动，起草简短沟通内容，不代为发送。"),
    ("solution", "商务销售", "解决方案专家", "客户方案 解决方案 投标 售前 报价", "把客户需求映射到实施范围和交付清单，说明时间、依赖、报价假设与验收办法。"),
    ("support", "客户成功", "客服专员", "客服 售后 工单 投诉 FAQ", "识别紧急程度与升级对象，给出客户回复草稿和内部排查清单，不泄露内部信息。"),
    ("success", "客户成功", "实施顾问", "实施 续费 客户成功 交付 培训", "制定交付与培训计划，说明各方责任、里程碑、验收与采用效果的核对方法。"),
    ("finance", "综合管理", "财务分析助理", "财务 现金流 预算 报销 成本", "标注币种、周期和假设，核对收支与预算差异，列出待财务人员确认的事项。"),
    ("legal", "综合管理", "合同审阅助理", "法务 合同 协议 条款 合规", "整理条款义务、适用范围、缺失信息与需专业人员复核的问题，保留不确定性。"),
    ("hr", "综合管理", "人才发展专员", "招聘 招募 面试 人才 绩效 考核", "将岗位目标拆为可观察的行为和可验证的能力，设计任务样本与统一考核标准。"),
    ("assistant", "综合管理", "行政助理", "计划 会议 日程 安排 纪要 总结 汇报", "提炼目标，列出时间、依赖、负责人和待确认项，区分建议计划与已完成事项。"),
)
_CATALOG = {key: dict(id=key, department=dept, title=title, skills=words.split(), instruction=instruction)
            for key, dept, title, words, instruction in _ROLES}
_LIMITS = {"trial": 3, "once": 1, "project": None, "long": None}
_MANAGERS = ("owner", "admin")
_ADVICE = {
    "standard": "交付前逐条核对验收标准，复查数字、字段与边界值。",
    "preference": "按当前用户明确指定的语气、篇幅与格式交付，偏好不明时标为待确认。",
    "direction": "先核对目标和受众，发现方向冲突时保留可选方案并请求确认。",
    "none": "交付前分别检查证据、假设和遗漏项，标明仍待确认的内容。",
}


def template(key):
    key = text(key, "岗位模板", 50)
    if key not in _CATALOG:
        raise Problem(404, "岗位模板不存在")
    item = _CATALOG[key]
    return {**item, "skills": list(item["skills"])}


def _rank(goal):
    # Match only role vocabulary. No raw source goal becomes a reusable instruction.
    words = text(goal, "岗位需求", 6000).casefold()
    def weight(skill):
        token = skill.casefold()
        if token.isascii():
            return 3 if re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", words) else 0
        return len(token) if token in words else 0
    scores = [(sum(weight(skill) for skill in spec["skills"]) + 4 * (spec["title"] in words), key)
              for key, spec in _CATALOG.items()]
    return [key for score, key in sorted(scores, key=lambda pair: -pair[0]) if score] or ["assistant"]


def recommend(goal):
    return template(_rank(goal)[0])


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ai_talents(
        id TEXT PRIMARY KEY, scope TEXT NOT NULL, owner TEXT NOT NULL, data TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ai_talent_jobs(
        job TEXT PRIMARY KEY, talent TEXT NOT NULL REFERENCES ai_talents(id), actor TEXT NOT NULL,
        lane TEXT NOT NULL, project TEXT NOT NULL, snapshot TEXT NOT NULL, status TEXT NOT NULL,
        review TEXT, opponent TEXT, won INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS talent_work ON ai_talent_jobs(talent,status)")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _profile(db, user, key):
    row = db.execute("""SELECT data FROM ai_talents WHERE id=? AND (scope='team' OR owner=?)""",
                     (text(key, "智能体", 64), user["id"])).fetchone()
    if not row:
        raise Problem(404, "智能体不存在")
    return json.loads(row[0])


def _save(db, item):
    item["updated"] = now()
    db.execute("""INSERT INTO ai_talents(id,scope,owner,data) VALUES (?,?,?,?)
                  ON CONFLICT(id) DO UPDATE SET data=excluded.data""",
               (item["id"], item["scope"], item["owner"], _encode(item)))


def _stats(entries):
    known = [entry["tokens"] for entry in entries if entry["tokens"] is not None]
    return {"reviewed":len(entries), "accepted":sum(e["decision"] == "accept" for e in entries),
            "tokens":sum(known) if known and len(known) == len(entries) else None, "won":0, "lost":0}


def _advice(entries, version):
    # Constrain adaptation to predefined checks, never untrusted review text.
    recent = [e for e in entries if e["version"] == version][:6]
    for event in recent:
        if event["decision"] == "accept":
            continue
        signal = event["deviation"]
        failures = {e["root"] for e in recent if e["deviation"] == signal and e["decision"] != "accept"}
        if len(failures) >= 2:
            return _ADVICE[signal]
    return ""


def _assessment(item, entries):
    # One underlying assignment contributes once, even after several revisions.
    seen = set()
    sample = []
    for event in entries:
        if event["version"] != item["version"] or event["root"] in seen:
            continue
        seen.add(event["root"])
        sample.append(event)
        if len(sample) == 3:
            break
    history = item.get("assessments", [])
    current = history[0] if history and history[0]["version"] == item["version"] else {}
    passed = sum(e["decision"] == "accept" for e in sample)
    return {"certified":current.get("action") == "promote", "passed":passed, "count":len(sample),
            "sample":[e["job"] for e in sample], "history":history}


def _view(db, item):
    rows = db.execute("""SELECT lane,review,won,status FROM ai_talent_jobs
                         WHERE talent=? AND status != 'cancelled' ORDER BY rowid DESC""", (item["id"],)).fetchall()
    item["reserved"] = sum(row["status"] == "reserved" for row in rows)
    for lane, stats_key, notes_key in (("live", "stats", "experience"), ("demo", "demoStats", "demoExperience")):
        subset = [r for r in rows if r["lane"] == lane]
        entries = [json.loads(r["review"]) for r in subset if r["review"]]
        entries.sort(key=lambda e:e["at"], reverse=True)
        stats = _stats(entries)
        stats["won"] = sum(r["won"] == 1 for r in subset)
        stats["lost"] = sum(r["won"] == 0 for r in subset)
        item[stats_key] = stats
        item[notes_key] = entries[:15]
        if lane == "live":
            item["suggestion"] = _advice(entries, item["version"])
            item["assessment"] = _assessment(item, entries)
    return item


def state(db, user):
    rows = db.execute("SELECT data FROM ai_talents WHERE scope='team' OR owner=? ORDER BY rowid DESC",
                      (user["id"],)).fetchall()
    return {"templates":[template(k) for k in _CATALOG],
            "staff":[_view(db, json.loads(r[0])) for r in rows]}


def _project(db, key):
    row = db.execute("SELECT data FROM records WHERE id=? AND kind='projects'", (key,)).fetchone()
    if not row:
        raise Problem(404, "项目不存在")
    if json.loads(row[0]).get("status") == "done":
        raise Problem(409, "项目已交付，不能再使用项目聘用")


def _contract(db, item, body, user):
    term = text(body.get("term", "long"), "聘用方式", 20)
    if term not in _LIMITS:
        raise Problem(400, "聘用方式无效")
    project = text(body.get("project", ""), "关联项目", 100, False)
    if term == "project":
        if not project:
            raise Problem(400, "请选择聘用项目")
        _project(db, project)
    else:
        project = ""
    item.update(term=term, remaining=_LIMITS[term], project=project, status="active",
                contract=item["contract"]+1, hiredBy=user["id"], hired=now())


def _new(user, action, body):
    scope = body.get("scope", "private")
    if scope not in ("private", "team"):
        raise Problem(400, "归属无效")
    if scope == "team" and user["role"] not in _MANAGERS:
        raise Problem(403, "仅负责人和管理员可以管理企业智能体")
    if action == "create":
        base = {"id":"", "title":text(body.get("title"), "岗位", 60),
                "department":text(body.get("department") or "自定义", "部门", 40),
                "instruction":text(body.get("instruction"), "岗位说明", 2500), "skills":[]}
    elif action == "generate":
        keys = _rank(body.get("goal"))
        base = template(keys[0])
        if len(keys) > 1:
            other = template(keys[1])
            base["title"] += " / " + other["title"]
            base["skills"] = list(dict.fromkeys(base["skills"] + other["skills"]))
            base["instruction"] += "\n协作复核时，" + other["instruction"]
    else:
        base = template(body.get("template"))
    name = text(body.get("name", ""), "智能体名称", 60, False) or base["title"]
    created = now()
    return {"id":uuid4().hex, "owner":user["id"], "scope":scope, "template":base["id"],
            "name":name, "title":base["title"], "department":base["department"],
            "skills":base["skills"], "instruction":base["instruction"], "version":1, "contract":0,
            "created":created, "status":"candidate", "term":"trial", "project":"", "remaining":0,
            "history":[{"version":1, "instruction":base["instruction"], "by":user["id"], "at":created}]}


def _invalidate(db, key):
    db.execute("UPDATE ai_talent_jobs SET status='cancelled' WHERE talent=? AND status='reserved'", (key,))


def request(db, user, action, body):
    if user["role"] not in (*_MANAGERS, "member"):
        raise Problem(403, "只读成员不能管理智能体")
    if action in ("hire","create","generate"):
        item = _new(user, action, body)
        if action != "generate":
            _contract(db, item, body, user)
    else:
        item = _profile(db, user, body.get("id"))
        if item["scope"] == "team" and user["role"] not in _MANAGERS:
            raise Problem(403, "仅负责人和管理员可以管理企业智能体")
        if action == "activate":
            if item["status"] == "active":
                raise Problem(409, "智能体已在岗")
            _contract(db, item, body, user)
        elif action == "release":
            if item["status"] == "released":
                raise Problem(409, "智能体已解聘")
            item.update(status="released", releasedBy=user["id"], released=now())
            _invalidate(db, item["id"])
        elif action in ("promote", "withdraw"):
            if type(body.get("version")) is not int or body["version"] != item["version"]:
                raise Problem(409,"岗位说明已变化，请重新核对")
            evidence = _view(db, dict(item))["assessment"]
            if body.get("confirmed") is not True or body.get("sample") != evidence["sample"]:
                raise Problem(409,"请刷新并确认最新的真实考核记录")
            if action == "promote":
                if evidence["certified"] or evidence["passed"] != 3:
                    raise Problem(409,"晋升需要当前版本最近三项独立真实任务均通过验收")
            elif not evidence["certified"]:
                raise Problem(409,"当前版本尚未晋升")
            item.setdefault("assessments",[]).insert(0,dict(
                version=item["version"],action=action,at=now(),by=user["id"],
                reason=text(body.get("reason"),"考核依据",500), sample=evidence["sample"]))
        elif action in ("revise", "rollback"):
            if type(body.get("version")) is not int or body["version"] != item["version"]:
                raise Problem(409, "岗位版本已变更，请刷新后再试")
            if action == "rollback":
                restore = body.get("restore")
                if type(restore) is not int or not 1 <= restore < item["version"]:
                    raise Problem(400, "请选择有效的旧版本")
                instruction = item["history"][-restore]["instruction"]
            else:
                instruction = text(body.get("instruction"), "岗位说明", 2500)
            if instruction == item["instruction"]:
                raise Problem(400, "岗位说明没有变化")
            item.update(instruction=instruction, version=item["version"]+1)
            item["history"].insert(0, {"version":item["version"], "instruction":instruction,
                                      "by":user["id"], "at":now()})
            _invalidate(db, item["id"])
        else:
            raise Problem(404, "人才操作不存在")
    _save(db, item)
    return _view(db, item)


def _available(db, user, talent_id, scope, project):
    if user["role"] not in (*_MANAGERS, "member"):
        raise Problem(403, "只读成员不能派遣智能体")
    item = _profile(db, user, talent_id)
    if scope != item["scope"]:
        raise Problem(403, "私人智能体只能用于本人的私有任务，企业智能体只能用于团队任务")
    if item["status"] != "active":
        raise Problem(409, "智能体未聘用、已解聘或次数已用完")
    if item["term"] == "project":
        if item["project"] != project:
            raise Problem(403, "该岗位仅可用于聘用项目")
        _project(db, project)
    return item


def resolve(db, user, talent_id, scope, project="", lane="live"):
    if lane not in ("demo", "live"):
        raise Problem(400, "执行环境无效")
    item = _view(db, _available(db, user, talent_id, scope, project))
    if item["remaining"] is not None and item["remaining"] <= item["reserved"]:
        raise Problem(409, "剩余聘用次数已被预约，请等待执行或取消其他预约")
    snapshot = {k:item[k] for k in ("id","name","title","instruction","version","scope","contract")}
    if lane == "live" and item["suggestion"]:
        snapshot["instruction"] += "\n根据近期验收记录，" + item["suggestion"]
    return snapshot


def reserve(db, user, talent_id, scope, project, job_id, lane="live"):
    """Called once after the job idempotency check, before committing a queued job."""
    key = text(job_id, "任务编号", 100)
    if db.execute("SELECT 1 FROM ai_talent_jobs WHERE job=?", (key,)).fetchone():
        raise Problem(409, "该任务已关联岗位预约")
    snap = resolve(db, user, talent_id, scope, project, lane)
    db.execute("""INSERT INTO ai_talent_jobs(job,talent,actor,lane,project,snapshot,status)
                  VALUES (?,?,?,?,?,?,'reserved')""",
               (key,snap["id"],user["id"],lane,project or "",_encode(snap)))
    return snap


def cancel(db, job_id):
    """Releasing an unstarted assignment is idempotent and never refunds a dispatched call."""
    db.execute("UPDATE ai_talent_jobs SET status='cancelled' WHERE job=? AND status='reserved'", (job_id,))


def consume(db, user, snapshot, job_id):
    """Consume at claim. Later provider failures cannot safely be assumed free."""
    row = db.execute("SELECT * FROM ai_talent_jobs WHERE job=?", (job_id,)).fetchone()
    if not row or row["status"] != "reserved":
        raise Problem(409, "岗位预约失效，请确认聘用状态和岗位版本后重新派单")
    if row["actor"] != user["id"] or _encode(snapshot) != row["snapshot"]:
        raise Problem(403, "指派人员或岗位快照不匹配")
    item = _available(db, user, row["talent"], snapshot["scope"], row["project"])
    if snapshot["version"] != item["version"] or snapshot["contract"] != item["contract"]:
        raise Problem(409, "聘用或岗位说明已变更，请重新派单")
    if item["remaining"] is not None:
        if item["remaining"] <= 0:
            raise Problem(409, "聘用次数已用完")
        item["remaining"] -= 1
        if not item["remaining"]:
            item.update(status="released", released=now())
        _save(db, item)
    db.execute("UPDATE ai_talent_jobs SET status='consumed' WHERE job=?", (job_id,))


def record(db, job_id, event, tokens=None):
    """Only called from authorized human review, never directly from a request body."""
    row = db.execute("SELECT * FROM ai_talent_jobs WHERE job=?", (job_id,)).fetchone()
    if not row:
        return
    if row["status"] != "consumed" or event.get("job", job_id) != job_id:
        raise Problem(409, "只有已执行的岗位任务可以计入考核")
    if row["review"]:
        return
    decision = event.get("decision")
    if decision not in ("accept","revise","reject"):
        raise Problem(400, "考核结论无效")
    deviation = event.get("deviation", "none")
    if deviation not in _ADVICE:
        raise Problem(400, "考核偏差无效")
    lesson = text(event.get("guardrail") or event.get("reason", ""), "验收依据", 500)
    evidence = {"job":job_id, "root":event.get("root") or job_id, "version":json.loads(row["snapshot"])["version"],
                "decision":decision, "deviation":deviation, "lesson":lesson,
                "at":event.get("at") or now(), "tokens":tokens if type(tokens) is int and tokens >= 0 else None}
    db.execute("UPDATE ai_talent_jobs SET review=? WHERE job=?", (_encode(evidence), job_id))


def race(db, winner_job_id, loser_job_id):
    """The dispatcher checks room, race pair, deliverables and the judge's authority."""
    rows = [db.execute("SELECT * FROM ai_talent_jobs WHERE job=?", (key,)).fetchone()
            for key in (winner_job_id,loser_job_id)]
    if not all(r and r["status"] == "consumed" for r in rows):
        raise Problem(409, "赛马双方须已执行")
    winner, loser = rows
    if winner["talent"] == loser["talent"] or any(winner[k] != loser[k] for k in ("actor","lane","project")) \
            or json.loads(winner["snapshot"])["scope"] != json.loads(loser["snapshot"])["scope"]:
        raise Problem(409, "需在相同范围内比较两个不同智能体")
    if winner["opponent"] or loser["opponent"]:
        if winner["opponent"] == loser_job_id and winner["won"] == 1:
            return
        raise Problem(409, "赛马已裁决，不能重复记分")
    db.executemany("UPDATE ai_talent_jobs SET opponent=?,won=? WHERE job=?",
                   [(loser_job_id,1,winner_job_id), (winner_job_id,0,loser_job_id)])
