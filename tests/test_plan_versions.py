"""Exercise multiple planning passes using temporary companies and synthetic responses."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import secretary
from server import App, Problem


class PlanVersionTests(unittest.TestCase):
    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory())
        self.path=Path(folder)/"plans.db"
        self.app=App(self.path)
        self.owner=self.app.identity(self.app.login(
            dict(name="Planner",email="planner@example.invalid",password=uuid4().hex), setup=True))
        with self.app.store.connect() as db:
            self.peer=self.app.add_member(db,dict(name="Peer",email="other@example.invalid",password=uuid4().hex))
        self.day=self.app.state(self.owner)["secretary"]["today"]
        self.brief="测试北美市场与定价区间，招募相关 Agent 组建团队，策划投放策略与内容"
        self.smart=self.enterContext(patch.object(secretary,"_smart",return_value=[
            dict(kind="ai",goal="市场研究"),dict(kind="meeting",goal="分享研究结论"),
            dict(kind="self",goal="我来整理资料")]))

    def post(self,action,actor=None,**kw):
        return secretary.request(self.app,actor or self.owner,action,kw)

    def generate(self,**kw):
        args=dict(list=self.brief,day=self.day,requestId=uuid4().hex)
        return self.post("plan",**{**args,**kw})

    def denied(self,code,action,**kw):
        with self.assertRaises(Problem) as caught:
            self.post(action,**kw)
        self.assertEqual(caught.exception.status,code)

    def test_versions_keep_previous_assignments_and_lock_alternate_drafts(self):
        first=self.generate()["items"]
        one=first[0]["brief"]
        self.post("recruit",brief=one,day=self.day,versions={i["id"]:i["version"] for i in first})
        approved=self.post("approve",id=first[0]["id"],version=2)
        original=self.app.state(self.owner)["secretary"]
        self.assertEqual(self.generate(list=self.brief.replace(" ","   "),smart="deepseek",confirm=True)["existing"],one)
        self.smart.assert_not_called()
        alternative=self.generate(newVersionOf=one,smart="deepseek",confirm=True)["items"]
        two=alternative[0]["brief"]
        self.assertTrue(all(i["brief"]==two for i in alternative))
        self.assertEqual(approved["talent"],alternative[0]["talent"])
        self.assertEqual(self.generate(newVersionOf=one,smart="deepseek",confirm=True)["existing"],one)
        self.smart.assert_called_once()
        state=self.app.state(self.owner)["secretary"]
        self.assertEqual(len(state["items"]),8)
        self.assertEqual(state["plans"][0]["main"],one)
        self.assertEqual([v["planner"] for v in state["plans"][0]["versions"]],["local","deepseek"])
        self.assertEqual(self.app.state(self.peer)["secretary"]["plans"],[])
        self.denied(404,"primary",actor=self.peer,day=self.day,brief=two,previous=one)
        self.denied(409,"approve",id=alternative[0]["id"],version=1)
        self.denied(409,"edit",id=alternative[1]["id"],version=1)
        self.post("primary",day=self.day,brief=two,previous=one)
        self.denied(409,"primary",day=self.day,brief=two,previous=one)
        self.denied(409,"approve",id=first[1]["id"],version=2)
        self.app=App(self.path)
        updated=self.app.state(self.owner)
        self.assertEqual(updated["secretary"]["plans"][0]["main"],two)
        self.assertEqual(len(updated["talents"]["staff"]),5)
        self.assertEqual(updated["secretary"]["items"][-5:],original["items"])
        self.assertEqual(updated["studio"]["rooms"][0]["jobs"][0]["id"],approved["jobs"][0])
        published=self.post("approve",id=alternative[1]["id"],version=1,share=True)
        self.assertTrue(published["record"])
        self.assertNotIn(self.brief,json.dumps(self.app.state(self.peer),ensure_ascii=False))

    def test_legacy_plans_group_read_only_non_project_items_remain_separate(self):
        first=self.generate()["items"]
        one=first[0]["brief"]
        second=self.generate(newVersionOf=one,smart="deepseek",confirm=True)["items"]
        two=second[0]["brief"]
        self.post("primary",brief=two,previous=one,day=self.day)
        self.post("approve",id=second[0]["id"],version=1)
        with self.app.store.connect() as db:
            db.execute("DELETE FROM sec_main_plans")
            for row in db.execute("SELECT data FROM sec_items").fetchall():
                item=json.loads(row[0])
                item.pop("planner")
                if item["kind"]!="ai":
                    item.pop("brief")
                    item.pop("briefText")
                db.execute("UPDATE sec_items SET data=? WHERE id=?",(json.dumps(item),item["id"]))
            before=list(map(tuple,db.execute("SELECT * FROM sec_items")))
        result=self.app.state(self.owner)["secretary"]
        self.assertEqual(result["plans"][0]["main"],two)
        self.assertEqual([v["planner"] for v in result["plans"][0]["versions"]],["legacy-local","legacy"])
        self.assertEqual(len([i for i in result["items"] if not i.get("brief")]),2)
        self.denied(409,"recruit",brief=one,day=self.day,versions={x["id"]:1 for x in first})
        with self.app.store.connect() as db:
            self.assertEqual(list(map(tuple,db.execute("SELECT * FROM sec_items"))),before)

    def test_same_brief_during_planning_cannot_trigger_a_second_paid_call(self):
        def invoke(*args):
            with self.assertRaises(Problem) as caught:
                self.generate(smart="deepseek",confirm=True)
            self.assertEqual(caught.exception.status,409)
            return [dict(kind="ai",goal="定价实验")]
        self.smart.side_effect=invoke
        self.generate(smart="deepseek",confirm=True)
        self.smart.assert_called_once()
        self.assertEqual(len(self.generate(day="2031-02-28")["items"]),5)
        self.assertEqual(len(self.generate(actor=self.peer)["items"]),5)
