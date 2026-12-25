"""Private planning, company handoffs and trials. No paid provider is contacted."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import secretary
import discussion
import studio
import talents
from server import App, Problem, seed_demo, seed_company_demo


class SecretaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, {"HOME":tmp.name,
            "QWORK_DEEPSEEK_KEY":"offline-example", "QWORK_DEEPSEEK_MODEL":"test",
            "QWORK_QUOTE_PYTHON":sys.executable}, clear=True))
        self.invoke = self.enterContext(patch.object(studio.models, "invoke",
            return_value={"text":"合成任务的输出","tokens":12}))
        self.app = App(Path(tmp.name) / "workspace.db")
        auth = self.app.login(dict(name="小云", email="owner@example.invalid", password=uuid4().hex), setup=True)
        self.owner = self.app.identity(auth)
        with self.app.store.connect() as db:
            self.peer = self.app.add_member(db, dict(name="晓峰", email="peer@example.invalid", password=uuid4().hex))
        self.day = self.app.state(self.owner)["secretary"]["today"]
        self.queue = self.app.dispatch

    def op(self, action, actor=None, **data):
        return secretary.request(self.app, actor or self.owner, action, data)

    def plan(self, lines, **kw):
        return self.op("plan", **dict(dict(requestId=uuid4().hex, day=self.day, list=lines), **kw))["items"]

    def approve(self, item, **kw):
        return self.op("approve", id=item["id"], version=item["version"], **kw)

    def denied(self, status, fn, *args, **kw):
        with self.assertRaises(Problem) as caught:
            fn(*args, **kw)
        self.assertEqual(caught.exception.status, status, caught.exception.message)

    def hire(self, template, scope="private", term="trial"):
        with self.app.store.connect() as db:
            return talents.request(db, self.owner, "hire", dict(template=template, scope=scope, term=term))["id"]

    def job(self, key):
        return next(j for r in self.app.state(self.owner)["studio"]["rooms"] for j in r["jobs"] if j["id"]==key)

    def review(self, key):
        j=self.job(key)
        return self.queue.request(self.owner,[j["room"],"review"],
            dict(job=key,decision="accept",reason="已核对交付",checked=True))

    def test_worklist_private_until_individual_approval(self):
        rows = self.plan("整理内部访谈记录\n09:00 开会\n下午三点我来复诊\n@晓峰 整理数据")
        self.assertEqual([r["kind"] for r in rows],["ai","meeting","self","human"])
        self.assertEqual([r["time"] for r in rows],["","09:00","15:00","09:30"])
        self.assertEqual({r["status"] for r in rows},{"DRAFT"})
        self.assertNotIn("复诊",json.dumps(self.app.state(self.peer), ensure_ascii=False))
        self.denied(404,self.approve,rows[0],actor=self.peer)
        self.denied(400,self.approve,rows[3])
        self.assertFalse(self.app.state(self.peer)["tasks"])
        self.approve(rows[3],share=True)
        self.denied(409,self.approve,rows[3],share=True)
        t = self.app.state(self.peer)["tasks"]
        self.assertEqual([v["assignee"] for v in t],[self.peer["id"]])
        done=self.approve(rows[2])
        self.assertEqual(self.op("finish",id=done["id"],version=done["version"])["status"],"DONE")
        self.assertFalse(self.invoke.called)

    def test_edit_conflict_and_concurrent_approval(self):
        self.plan("上午九点半开会")
        item=self.op("draft", day=self.day, time="09:40", goal="模拟草稿", kind="ai")
        self.assertTrue(item["conflict"])
        self.denied(409,self.approve,item)
        changed=self.op("edit",id=item["id"],version=1,time="12:30")
        self.assertFalse(changed["conflict"])
        def approve_once(_):
            try:
                return self.approve(changed)["status"]
            except Problem as e:
                return e.status
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(approve_once,range(2)),["LINKED",409])
        self.assertEqual(len(self.app.state(self.owner)["studio"]["rooms"][0]["jobs"]),1)

    def test_autonomy_risk_budget_and_revocation(self):
        self.denied(403,self.op,"settings",actor=self.peer,scope="company",mode="C",limit=30)
        self.op("settings",scope="company",mode="B",limit=1)
        self.op("settings",scope="private",mode="C",limit=10)
        rows=self.plan("我来排练\n拟定提纲\n写初稿\n付款给客户\n下午三点有个会\n@晓峰 改文案")
        self.assertEqual([r["status"] for r in rows],["PLANNED","LINKED"]+["DRAFT"]*4)
        self.assertEqual(self.app.state(self.owner)["secretary"]["mode"],"B")
        self.op("settings",scope="private",mode="A",limit=4)
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.job(rows[1]["jobs"][0])["status"],"BLOCKED")
        self.invoke.assert_not_called()

    def test_live_authority_and_preference_are_scoped(self):
        self.op("settings",scope="company",mode="C",limit=1)
        self.op("settings",scope="private",mode="inherit",limit=4,preference="仅我可见的偏好")
        first=self.plan("整理文档",provider="deepseek")[0]
        self.assertEqual(first["status"],"DRAFT")
        self.denied(400,self.approve,first)
        rows=self.plan("客户付款\n归档建议\n整理报告",provider="deepseek",allowAuto=True)
        self.assertEqual([r["status"] for r in rows],["DRAFT","LINKED","DRAFT"])
        self.assertTrue(self.queue.run_once())
        self.assertIn("仅我可见的偏好", self.invoke.call_args.args[1])
        employee=self.hire("frontend","team")
        draft=self.op("draft",kind="ai",goal="共享报告",day=self.day,time="18:00",talent=employee,provider="deepseek")
        self.denied(400,self.approve,draft,confirm=True)
        self.approve(draft,confirm=True,share=True)
        self.assertTrue(self.queue.run_once())
        self.assertNotIn("仅我可见的偏好", self.invoke.call_args.args[1])
        visible=json.dumps(self.app.state(self.peer),ensure_ascii=False)
        self.assertIn("共享报告",visible)
        self.assertNotIn("仅我可见",visible)
        self.assertNotIn("归档建议",visible)

    def test_demo_has_a_runnable_pair_and_no_real_providers(self):
        self.denied(403,seed_company_demo,self.app)
        with tempfile.TemporaryDirectory() as path:
            app=App(Path(path)/"demo.db")
            seed_demo(app)
            seed_company_demo(app)
            with app.store.connect() as db:
                user=app.store.members(db)[0]
            state=app.state(user)
            self.assertEqual(len(state["talents"]["staff"]),2)
            self.assertFalse(any(m["configured"] for m in state["studio"]["models"] if m["kind"]=="text"))
            race=next(i for i in state["secretary"]["items"] if i["kind"]=="race")
            result=secretary.request(app,user,"approve",dict(id=race["id"],version=1,share=True))
            self.assertEqual(len(result["jobs"]),2)

    def test_paid_planner_confirmation_and_replay(self):
        self.op("settings",scope="company",mode="C",limit=10)
        self.denied(400,self.plan,"准备工作",smart="deepseek")
        self.invoke.assert_not_called()
        key=uuid4().hex
        self.invoke.return_value={"text":'[{"goal":"整理会议材料","kind":"ai"}]'}
        args=dict(requestId=key,smart="deepseek",provider="deepseek",confirm=True,allowAuto=True)
        row=self.plan("准备工作",**args)[0]
        self.assertEqual((row["goal"],row["status"]),("整理会议材料","DRAFT"))
        self.denied(409,self.plan,"准备工作",**args)
        self.invoke.assert_called_once()
        self.invoke.return_value={"text":"not-json"}
        fallback=self.op("plan",day=self.day,requestId=uuid4().hex,smart="deepseek",confirm=True,list="产品提案")
        self.assertTrue(fallback["fallback"])
        self.assertEqual(fallback["items"][0]["status"],"DRAFT")

    def test_long_smart_plan_preserves_every_draft_without_retrying_model(self):
        self.op("settings",scope="company",mode="C",limit=12)
        brief="https://www.miowl.com/是数字艺术画框的项目平台，目前想测试北美需求市场与价格设置区间，帮我招募相关Agent组建团队，并策划投放策略与内容"
        parsed=[dict(goal=goal,kind="ai",duration=180) for goal in
                ("市场需求","访谈","定价实验","渠道策略","英文文案","数据分析")]
        parsed.extend(dict(goal="我来审核"+str(i),kind="self",duration=240) for i in range(5))
        parsed.append(dict(goal="上午九点开会",kind="meeting",duration=30))
        self.invoke.return_value={"text":json.dumps(parsed)}
        args=dict(smart="deepseek",provider="deepseek",confirm=True,requestId=uuid4().hex)
        rows=self.plan(brief,**args)
        self.assertEqual([r["time"] for r in rows],[""]*6+["13:30","17:30","","","","09:00"])
        self.assertTrue(all(r["status"]=="DRAFT" for r in rows))
        self.assertEqual(len(self.app.state(self.owner)["secretary"]["items"]),12)
        self.assertFalse(self.app.state(self.peer)["secretary"]["items"])
        self.denied(409,self.plan,brief,**args)
        self.invoke.assert_called_once()
        self.denied(409,self.approve,rows[8],override=True)
        revised=self.op("edit",id=rows[8]["id"],version=1,time="10:15",duration=30)
        self.assertEqual(self.approve(revised)["status"],"PLANNED")
        self.assertEqual(self.plan("我来回顾")[0]["time"],"09:30")
        self.assertFalse(self.queue.run_once())

    def test_local_team_brief_recruitment_atomic_private_and_optional(self):
        self.op("settings",scope="company",mode="C",limit=12)
        brief="https://www.miowl.com/是数字艺术画框的项目平台，目前想测试北美需求市场与价格设置区间，帮我招募相关Agent组建团队，并策划投放策略与内容"
        rows=self.plan(f"[{brief}]({brief})",provider="deepseek",allowAuto=True)
        self.assertEqual([x["template"] for x in rows],["market","analyst","ads","copy","data"])
        self.assertTrue(all(not x["time"] and x["briefText"]==brief and x["status"]=="DRAFT" for x in rows))
        self.assertFalse(self.app.state(self.owner)["talents"]["staff"])
        args=dict(day=self.day,brief=rows[0]["brief"],versions={x["id"]:x["version"] for x in rows})
        self.denied(409,self.op,"recruit",actor=self.peer,**args)
        self.denied(409,self.op,"recruit",**{**args,"versions":{}})
        self.assertEqual(self.op("recruit",**args)["count"],5)
        self.denied(409,self.op,"recruit",**args)
        state=self.app.state(self.owner)
        self.assertFalse(state["studio"]["rooms"])
        self.assertEqual(len(state["talents"]["staff"]),5)
        self.assertFalse(self.app.state(self.peer)["talents"]["staff"])
        self.invoke.assert_not_called()
        row=state["secretary"]["items"][0]
        self.denied(400,self.approve,row)
        job=self.job(self.approve(row,confirm=True)["jobs"][0])
        self.assertEqual(job["talent"]["id"],row["talent"])
        self.assertIn(brief,job["goal"])

    def test_full_day_no_auto_approval_until_rescheduled(self):
        self.op("draft",day=self.day,kind="self",goal="出差",time="09:00",duration=480)
        self.op("draft",day=self.day,kind="self",goal="行程",time="17:00",duration=420)
        self.op("settings",scope="company",mode="B",limit=6)
        rows=self.plan("我来复盘\n开会\n制作提纲\n10:00 写文案")
        self.assertEqual([(x["time"],x["status"]) for x in rows],
                         [("","DRAFT"),("","DRAFT"),("","LINKED"),("10:00","DRAFT")])
        self.assertTrue(rows[3]["conflict"])
        self.denied(409,self.approve,rows[1],share=True,override=True)
        self.assertFalse(self.app.state(self.owner)["meetings"])
        self.assertEqual(len(self.app.state(self.owner)["secretary"]["items"]),6)

    def test_shared_meeting_voting_crew_review_and_adoption(self):
        key=self.approve(self.plan("下午三点开会")[0],share=True)["record"]
        meeting=self.app.state(self.peer)["meetings"][0]
        def post(action,actor=None,**args):
            return discussion.request(self.app,actor or self.owner,action,dict(id=key,meetingVersion=meeting["updated"],**args))
        post("comment",self.peer,text="优先验证真实需求")
        thread=post("vote",self.peer,vote="wait")
        self.assertEqual(thread["votes"][self.peer["id"]],"wait")
        self.denied(409,post,"discuss",version=0)
        job=post("discuss",version=thread["version"])["jobs"][0]["job"]
        self.assertIn("优先验证真实需求",self.job(job)["goal"])
        self.assertTrue(self.queue.run_once())
        self.assertEqual(len(self.job(job)["agents"]),3)
        self.denied(409,post,"minutes",job=job)
        self.review(job)
        self.denied(403,post,"minutes",self.peer,job=job)
        post("minutes",job=job)
        self.assertIn(self.job(job)["text"],self.app.state(self.peer)["meetings"][0]["notes"])
        self.denied(409,post,"minutes",job=job)
        self.invoke.assert_not_called()

    def test_race_fair_pair_separate_from_review(self):
        left,right=self.hire("frontend","team"),self.hire("market","team")
        draft=self.op("draft",actor=self.peer,day=self.day,kind="race",goal="落地页提案",talent=left,opponent=right)
        item=self.approve(draft,actor=self.peer,share=True)
        a,b=item["jobs"]
        judge=[item["room"],"judge"]
        verdict=dict(winner=a,loser=b,reason="逻辑更清晰")
        self.denied(409,self.queue.request,self.owner,judge,verdict)
        self.assertTrue(self.queue.run_once())
        self.assertTrue(self.queue.run_once())
        self.denied(403,self.queue.request,self.peer,judge,verdict)
        self.denied(409,self.queue.request,self.owner,judge,dict(verdict,loser=a))
        self.queue.request(self.owner,judge,verdict)
        self.denied(409,self.queue.request,self.owner,judge,verdict)
        self.assertEqual(self.job(a)["status"],"REVIEW")
        self.assertEqual(self.job(a)["goal"],self.job(b)["goal"])
        self.review(a)
        staff=self.app.state(self.owner)["talents"]["staff"]
        self.assertEqual(sum(i["demoStats"]["won"] for i in staff),1)
        self.assertEqual(sum(i["stats"]["won"] for i in staff),0)
        self.assertEqual([i["remaining"] for i in staff],[2,2])

    def test_unknown_and_ambiguous_mentions_never_auto_execute(self):
        self.op("settings",scope="company",mode="C",limit=10)
        with self.app.store.connect() as db:
            self.app.add_member(db, dict(name="晓峰", email="duplicate@example.invalid", password=uuid4().hex))
        rows=self.plan("@晓峰 整理数据\n@陌生同事 准备材料\n草拟会议纪要",provider="deepseek",allowAuto=True)
        self.assertEqual([r["kind"] for r in rows],["human","human","ai"])
        for row in rows[:2]:
            self.assertFalse(row["member"])
            self.denied(409,self.approve,row,share=True)
        fixed=self.op("edit",id=rows[0]["id"],version=1,member=self.peer["id"])
        self.approve(fixed,share=True)
        self.assertEqual(self.app.state(self.peer)["tasks"][0]["assignee"],self.peer["id"])

    def test_new_and_rescheduled_meetings_refresh_the_inbox(self):
        own=self.plan("10:00 我来准备报告")[0]
        event=self.approve(self.plan("10:00 开会",actor=self.peer)[0],actor=self.peer,share=True)
        self.denied(409,self.approve,own)
        self.assertTrue(self.app.state(self.owner)["secretary"]["items"][0]["conflict"])
        meeting=self.app.state(self.owner)["meetings"][0]
        self.app.mutate(self.owner,"meetings",dict(title="改期讨论",start=self.day+"T11:00:00+08:00",
            _version=meeting["updated"]),event["record"])
        view=self.app.state(self.peer)["secretary"]["items"][0]
        self.assertEqual((view["goal"],view["time"]),("改期讨论","11:00"))
        self.approve(own)

    def test_cancel_frees_hire_and_cross_scope_rejected(self):
        left,right=self.hire("frontend",term="once"),self.hire("market","team")
        self.denied(400,self.op,"draft",day=self.day,goal="分析",kind="race",talent=left,opponent=right)
        item=self.approve(self.op("draft",day=self.day,goal="分析",kind="ai",talent=left))
        self.queue.request(self.owner,[item["room"],"cancel"],{"job":item["jobs"][0]})
        staff=next(i for i in self.app.state(self.owner)["talents"]["staff"] if i["id"]==left)
        self.assertEqual((staff["remaining"],staff["reserved"]),(1,0))


if __name__=="__main__":
    unittest.main()
