"""Real meeting queues on disposable databases. Provider calls are always mocked."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import App, Problem
import discussion
import studio
import talents


class MeetingChat(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        env=patch.dict(os.environ,{"QWORK_DEEPSEEK_KEY":"synthetic"},clear=True)
        env.start()
        self.addCleanup(env.stop)
        provider=patch.object(studio.models,"invoke",return_value={"text":"发言","tokens":5})
        self.invoke=provider.start()
        self.addCleanup(provider.stop)
        self.app=App(self.path)
        with self.app.store.connect() as db:
            for name in ("owner","member","peer","viewer"):
                role="member" if name=="peer" else name
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?)",
                    (name,name,name+"@example.invalid",role,"test","UTC","-","-"))
                setattr(self,name,dict(id=name,role=role,timezone="UTC"))
        self.meeting=self.app.mutate(self.owner,"meetings",
            dict(title="北美市场定价",start="2027-01-13T14:00:00+08:00",agenda="讨论广告效果"))
        self.key=self.meeting["id"]

    def thread(self,actor=None):
        with self.app.store.connect() as db:
            return discussion.state(db,actor or self.owner).get(self.key,{})

    def send(self,action="chat",actor=None,**data):
        body=dict(id=self.key,version=self.thread().get("version",0),meetingVersion=self.meeting["updated"],
                  text="如何做定价测试？",mode="mention",mentions=[],requestId=uuid4().hex)
        return discussion.request(self.app,actor or self.owner,action,{**body,**data})

    def denied(self,status,*args,**kwargs):
        with self.assertRaises(Problem) as exc:
            self.send(*args,**kwargs)
        self.assertEqual(exc.exception.status,status,exc.exception.message)

    def job(self,index=0):
        t=self.thread()
        with self.app.store.connect() as db:
            return self.app.dispatch._job(db,t["room"],t["rounds"][-1]["speakers"][index]["job"])

    def hire(self,scope):
        with self.app.store.connect() as db:
            return talents.request(db,self.owner,"hire",
                dict(template="analyst",name="secret-" + scope,scope=scope,term="trial"))

    def test_human_mention_authority_and_mode_switch(self):
        self.denied(403,actor=self.viewer)
        self.denied(400,mentions=[dict(kind="member",id="viewer")])
        self.assertFalse(self.thread())
        t=self.send(mentions=[dict(kind="member",id="member",name="forged")],author="member")
        self.assertEqual(t["pending"],["member"])
        self.assertEqual(t["messages"][0]["author"],"owner")
        self.assertEqual(t["messages"][0]["mentions"][0]["name"],"member")
        self.assertFalse(t["rounds"])
        self.denied(403,actor=self.peer)
        self.denied(403,"comment",actor=self.peer)
        self.denied(403,"mode",actor=self.member,mode="free")
        self.denied(403,actor=self.member,mode="free")
        self.denied(403,actor=self.member,mentions=[dict(kind="template",id="ads")])
        self.denied(403,actor=self.member,mentions=[dict(kind="member",id="peer")])
        self.denied(403,"discuss",actor=self.member)
        t=self.send(actor=self.member)
        self.assertEqual(t["host"],"owner")
        self.assertFalse(t["pending"])
        self.denied(403,actor=self.member)
        switched=self.send("mode",mode="free")
        self.assertEqual(switched["room"],t["room"])
        self.assertFalse(switched["rounds"])
        self.send("comment",actor=self.peer)
        self.assertFalse(self.app.dispatch.run_once())
        self.invoke.assert_not_called()

    def test_private_template_proxy_and_team_consumption(self):
        private=self.hire("private")
        team=self.hire("team")
        with self.app.store.connect() as db:
            private=talents.request(db,self.owner,"revise",
                dict(id=private["id"],version=1,instruction="private-secret-instructions"))
        mentions=[dict(kind="talent",id=private["id"]),dict(kind="talent",id=team["id"])]
        self.denied(400,mentions=mentions)
        self.denied(404,mentions=mentions,actor=self.member,shareTemplate=True)
        thread=self.send(mentions=mentions,shareTemplate=True)
        self.assertEqual(len(thread["rounds"][0]["speakers"]),2)
        self.assertEqual(thread["messages"][0]["mentions"][0]["kind"],"template")
        self.assertEqual(self.job()["talent"]["id"],"")
        self.assertEqual(self.job(1)["talent"]["id"],team["id"])
        self.assertTrue(self.app.dispatch.run_once())
        self.assertTrue(self.app.dispatch.run_once())
        self.assertIn("回应",self.job(1)["text"])
        state=json.dumps(self.app.state(self.peer),ensure_ascii=False)
        for value in (private["id"],private["name"],private["instruction"]):
            self.assertNotIn(value,state)
        staff={t["scope"]:t for t in self.app.state(self.owner)["talents"]["staff"]}
        self.assertEqual(staff["private"]["remaining"],3)
        self.assertEqual(staff["team"]["remaining"],2)
        self.invoke.assert_not_called()

    def test_free_mode_serial_cap_predecessor_context_and_fees(self):
        key=uuid4().hex
        self.denied(400,mode="free",provider="deepseek")
        self.denied(400,mode="free",mentions=[dict(kind="template",id="market")])
        self.denied(400,mentions=[dict(kind="template",id=k) for k in ["pm","market","data","ads"]])
        self.assertFalse(self.thread())
        t=self.send(mode="free",provider="deepseek",confirm=True,requestId=key)
        self.denied(409,mode="free",requestId=key)
        self.denied(409,mode="free")
        self.assertEqual(len(set(s["name"] for s in t["rounds"][0]["speakers"])),3)
        self.assertEqual(len(t["messages"]),1)
        def answer(k,prompt):
            self.assertEqual(k,"deepseek")
            self.assertFalse(self.app.dispatch.run_once(),"later speaker must wait")
            return {"text":"speaker-token-"+str(self.invoke.call_count),"tokens":2}
        self.invoke.side_effect=answer
        for i in range(3):
            self.assertTrue(self.app.dispatch.run_once())
            self.assertEqual(self.job(i)["status"],"DONE")
            prompt=self.invoke.call_args.args[1]
            for j in range(i):
                self.assertIn("speaker-token-"+str(j+1),prompt)
        self.assertFalse(self.app.dispatch.run_once())
        self.assertEqual(self.invoke.call_count,3)
        self.assertEqual(len(self.app.state(self.owner)["studio"]["rooms"]),1)
        t=self.send("discuss")
        self.assertEqual(t["room"],t["jobs"][-1]["room"])
        with self.app.store.connect() as db:
            memo=self.app.dispatch._job(db,t["room"],t["jobs"][-1]["job"])
            self.assertIn("speaker-token-3",memo["goal"])

    def test_stop_and_permission_revocation(self):
        args=dict(mode="free",provider="deepseek",confirm=True)
        t=self.send(**args)
        batch=t["rounds"][0]
        self.denied(403,"stop",actor=self.peer,round=batch["id"])
        self.assertTrue(self.app.dispatch.run_once())
        self.send("stop",round=batch["id"])
        self.assertEqual([self.job(i)["status"] for i in range(3)],["DONE","CANCELLED","CANCELLED"])
        self.send(**args)
        self.app.studio.request(self.owner,["models","deepseek"],dict(enabled=False,access="team"))
        self.assertFalse(self.app.dispatch.run_once())
        self.assertEqual([self.job(i)["status"] for i in range(3)],["BLOCKED"]*3)
        self.invoke.assert_called_once()

    def test_restart_preserves_queued_and_never_replays_interrupted_calls(self):
        args=dict(mode="free",provider="deepseek",confirm=True)
        t=self.send(**args)
        self.app=App(self.path)
        self.assertTrue(self.app.dispatch.run_once())
        self.assertEqual(self.app.dispatch._claim()[0]["id"],self.job(1)["id"])
        self.app=App(self.path)
        self.assertFalse(self.app.dispatch.run_once())
        self.assertEqual([self.job(i)["status"] for i in range(3)],["DONE","INTERRUPTED","BLOCKED"])
        self.assertEqual(self.thread()["room"],t["room"])
        self.invoke.assert_called_once()

    def test_legacy_memos_keep_original_references_and_share_one_room(self):
        refs=[]
        for title in ("First","Second"):
            room=self.app.studio.request(self.owner,["rooms"],dict(title=title,scope="team"))
            refs.append(dict(job=uuid4().hex,by="owner",room=room["id"]))
        old=dict(messages=[dict(author="member",text="original statement",at="previous")],
                 jobs=refs,votes={"peer":"yes"},version=4)
        with self.app.store.connect() as db:
            db.execute("INSERT INTO meeting_forum VALUES(?,?)",(self.key,json.dumps(old)))
        self.assertEqual(self.thread()["room"],refs[0]["room"])
        updated=self.send(mentions=[dict(kind="template",id="market")])
        self.assertEqual(updated["jobs"],refs)
        self.assertEqual(updated["votes"],old["votes"])
        self.assertIn("original statement",self.job()["goal"])
        self.assertTrue(self.app.dispatch.run_once())
        for _ in range(2):
            thread=self.send("discuss")
            self.assertEqual(thread["jobs"][-1]["room"],refs[0]["room"])
        self.assertEqual(len(self.app.state(self.owner)["studio"]["rooms"]),2)
        self.invoke.assert_not_called()

    def test_generic_dispatch_cannot_create_misleading_speech_but_can_revise_a_memo(self):
        thread=self.send("discuss")
        room=thread["room"]
        path=[room,"create"]
        memo=thread["jobs"][0]["job"]
        payload=dict(mode="single",goal="修订会议记录",acceptance="写明分歧",
                     requestId=uuid4().hex,version=0,routes={"lead":"demo"})
        with self.app.store.connect() as db:
            self.assertTrue(discussion.is_meeting_room(db,room))
        with self.assertRaises(Problem):
            self.app.dispatch.request(self.owner,path,payload)
        self.app.dispatch.request(self.owner,[room,"cancel"],dict(job=memo))
        revision=self.app.dispatch.request(self.owner,path,{**payload,"revision":memo})
        self.assertEqual(self.thread()["jobs"][-1]["job"],revision["id"])
        self.app.dispatch.request(self.owner,[room,"cancel"],dict(job=revision["id"]))
        thread=self.send(mode="free")
        self.send("stop",round=thread["rounds"][0]["id"])
        with self.assertRaises(Problem):
            self.app.dispatch.request(self.owner,path,{**payload,"requestId":uuid4().hex,
                                                      "revision":self.job()["id"]})

    def test_full_length_question_cannot_overflow_history_limits(self):
        for _ in range(6):
            self.send("comment",text='"'*1120)
        self.send(text="?"*1200,mentions=[dict(kind="template",id="pm")])
        self.assertIn("?"*1200,self.job()["goal"])
        self.assertTrue(self.app.dispatch.run_once())


if __name__=="__main__":
    unittest.main()
