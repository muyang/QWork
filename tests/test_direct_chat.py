"""Private delivery threads. All data and model replies are synthetic."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import direct_chat
import secretary
import studio
import talents
from server import App, Problem


class DirectChatTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"local.db"
        sandbox=patch.dict(os.environ,{"QWORK_DEEPSEEK_KEY":"offline-key","QWORK_DEEPSEEK_MODEL":"mock-model"},clear=True)
        sandbox.start()
        self.addCleanup(sandbox.stop)
        fake=patch.object(studio.models,"invoke",return_value={"text":"reviewed-material","tokens":4})
        self.invoke=fake.start()
        self.addCleanup(fake.stop)
        self.app=App(self.path)
        with self.app.store.connect() as db:
            for role in ("owner","member","viewer"):
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?)",
                           (role,role,role+"@example.invalid",role,"test","UTC","-","-"))
                setattr(self,role,{"id":role,"role":role,"timezone":"UTC"})
        self.project=self.app.mutate(self.member,"projects",{"title":"Research","status":"active"})["id"]

    def hire(self, **opts):
        with self.app.store.connect() as db:
            return talents.request(db, self.member, "hire",dict(template="market",name="Private-market-role",**opts))["id"]

    def draft(self, actor=None, **opts):
        data={"requestId":uuid4().hex,"goal":"private-market-brief",**opts}
        return direct_chat.request(self.app,actor or self.member,"draft",data)

    def change(self, item, action="approve", actor=None, **opts):
        return secretary.request(self.app,actor or self.member,action,
                                 {"id":item["id"],"version":item["version"],**opts})

    def denied(self, code, fn, *args, **kwargs):
        with self.assertRaises(Problem) as caught:
            fn(*args,**kwargs)
        self.assertEqual(caught.exception.status,code,caught.exception.message)

    def test_draft_replay_and_approved_delivery_in_same_private_room(self):
        employee=self.hire(term="trial")
        secretary.request(self.app,self.owner,"settings",dict(scope="company",mode="C",limit=6))
        opts=dict(talent=employee,provider="deepseek",project=self.project,requestId=uuid4().hex,confirm=True)
        with ThreadPoolExecutor(3) as pool:
            items=list(pool.map(lambda _:self.draft(**opts),range(3)))
        item=items[0]
        self.assertEqual(len({it["id"] for it in items}),1)
        self.assertEqual(item["status"],"DRAFT")
        self.assertEqual(item["directName"],"Private-market-role")
        self.assertFalse(self.app.dispatch.run_once())
        self.invoke.assert_not_called()
        self.denied(409,self.draft,goal="changed",**opts)
        state=self.app.state(self.member)
        self.assertEqual(len(state["secretary"]["items"]),1)
        self.assertEqual(len(state["direct"]["rooms"]),1)
        self.assertEqual(state["talents"]["staff"][0]["reserved"],0)
        self.denied(400,self.change,item)
        updated=self.change(item,"edit",goal="updated-private-brief")
        self.assertEqual(updated["project"],self.project)
        linked=self.change(updated,confirm=True)
        self.assertEqual(linked["room"],item["room"])
        self.assertEqual(self.draft(**opts)["status"],"LINKED")
        self.denied(409,self.change,updated,confirm=True)
        self.app=App(self.path)
        self.assertTrue(self.app.dispatch.run_once())
        self.assertEqual(self.invoke.call_count,1)
        seen=self.app.state(self.member)
        room=seen["studio"]["rooms"][0]
        self.assertEqual((room["project"],room["scope"],room["jobs"][0]["status"]),
                         (self.project,"private","REVIEW"))
        self.assertEqual(room["jobs"][0]["talent"]["id"],employee)
        self.assertEqual(seen["talents"]["staff"][0]["remaining"],2)
        self.assertEqual(self.draft(talent=employee,project=self.project)["room"],item["room"])
        self.assertNotEqual(self.draft(talent=employee)["room"],item["room"])
        for secret in ("updated-private-brief","Private-market-role",item["room"],employee):
            self.assertNotIn(secret,json.dumps(self.app.state(self.owner)))

    def test_template_context_is_opt_in_and_only_accepted_in_scope(self):
        item=self.draft(template="copy",provider="deepseek")
        changed=self.change(item,"edit",goal="custom question")
        linked=self.change(changed,confirm=True)
        self.assertTrue(self.app.dispatch.run_once())
        room=linked["room"]
        job=linked["jobs"][0]
        context=dict(template="copy",provider="deepseek",depends=job)
        self.denied(409,self.draft,**context)
        self.app.dispatch.request(self.member,[room,"review"],dict(job=job,decision="accept",reason="confirmed"))
        self.denied(409,self.draft,**{**context,"provider":"demo"})
        self.denied(409,self.draft,**{**context,"template":"ads"})
        self.denied(409,self.draft,project=self.project,**context)
        self.denied(409,self.draft,actor=self.owner,**context)
        self.assertFalse(self.app.state(self.owner)["direct"]["rooms"])
        self.assertEqual(len(self.app.state(self.member)["direct"]["rooms"]),1)
        self.change(self.draft(**context),confirm=True)
        self.assertTrue(self.app.dispatch.run_once())
        self.assertIn("reviewed-material",self.invoke.call_args.args[1])
        self.assertIn("营销文案",self.invoke.call_args.args[1])
        self.change(self.draft(template="copy",provider="deepseek"),confirm=True)
        self.assertTrue(self.app.dispatch.run_once())
        self.assertNotIn("reviewed-material",self.invoke.call_args.args[1])

    def test_target_binding_and_contract_rechecked_without_exposing_private_rooms(self):
        with self.app.store.connect() as db:
            team=talents.request(db,self.owner,"hire",dict(template="ads",scope="team"))["id"]
        employee=self.hire(term="project",project=self.project)
        self.denied(403,self.draft,actor=self.viewer,template="copy")
        self.denied(404,self.draft,actor=self.owner,talent=employee)
        self.denied(403,self.draft,talent=team)
        self.denied(400,self.draft,talent=employee,template="ads")
        self.denied(404,self.draft,template="absent")
        self.denied(404,self.draft,template="ads",project="absent")
        self.denied(400,self.draft,template="ads",scope="team")
        self.assertFalse(self.app.state(self.member)["studio"]["rooms"])
        item=self.draft(talent=employee,project="")
        self.assertEqual(item["project"],self.project)
        self.denied(404,self.change,item,actor=self.owner)
        for change in (dict(talent=team),dict(scope="team"),dict(kind="meeting"),
                       dict(room=uuid4().hex),dict(template="market"),dict(project="")):
            self.denied(400,self.change,item,"edit",**change)
        self.app.mutate(self.member,"projects",{"status":"done"},self.project)
        self.denied(409,self.change,item)
        mapping=self.app.state(self.member)["direct"]["rooms"][0]
        self.assertFalse(mapping["available"])
        self.assertEqual(mapping["room"],item["room"])
        self.assertFalse(self.app.state(self.owner)["direct"]["rooms"])
        foreign=App(self.path.with_name("different-company.db"))
        self.denied(403,direct_chat.request,foreign,self.member,"draft",
                    dict(template="ads",requestId="foreign-request",goal="test"))
        self.invoke.assert_not_called()

    def test_direct_room_rejects_generic_dispatch_and_unapproved_studio_writes(self):
        item=self.draft(template="market",confirm=True,automatic=True,author=self.owner["id"],
                        jobs=["fake-job"],routes={"lead":"deepseek"},briefText="injected")
        self.assertEqual(item["author"],self.member["id"])
        self.assertEqual(item["provider"],"demo")
        self.assertFalse({"jobs","automatic","briefText","routes"} & item.keys())
        room=self.app.state(self.member)["studio"]["rooms"][0]
        regular=self.app.studio.request(self.member,["rooms"],{"title":"other"})
        args=dict(mode="single",routes={"lead":"demo"},goal="different assignment",acceptance="ok",
                  requestId=uuid4().hex,version=0,template="ads")
        self.denied(403,self.app.dispatch.request,self.member,[room["id"],"create"],args)
        self.denied(403,self.app.studio.request,self.member,["rooms",room["id"]],
                    dict(mode="note",goal="unrelated",version=room["updated"]))
        self.denied(404,self.app.dispatch.request,self.owner,[room["id"],"create"],args)
        self.assertEqual(self.app.dispatch.request(self.member,[regular["id"],"create"],args)["status"],"QUEUED")
        approved=self.change(item)
        self.assertEqual(approved["room"],room["id"])
        self.app.dispatch.request(self.member,[room["id"],"cancel"],dict(job=approved["jobs"][0]))
        after=next(r for r in self.app.state(self.member)["studio"]["rooms"] if r["id"]==room["id"])
        self.assertFalse(after["turns"])
        self.assertEqual([j["status"] for j in after["jobs"]],["CANCELLED"])
        self.invoke.assert_not_called()

    def test_historical_delivery_survives_renamed_and_released_role(self):
        employee=self.hire(term="trial")
        item=self.draft(talent=employee)
        with self.app.store.connect() as db:
            profile=talents._profile(db,self.member,employee)
            profile["name"]="Updated-name"
            talents._save(db,profile)
        self.assertEqual(self.app.state(self.member)["direct"]["rooms"][0]["name"],"Updated-name")
        self.assertEqual(self.draft(talent=employee)["room"],item["room"])
        with self.app.store.connect() as db:
            talents.request(db,self.member,"release",dict(id=employee))
        self.denied(409,self.change,item)
        self.denied(409,self.draft,talent=employee)
        state=self.app.state(self.member)
        self.assertFalse(state["direct"]["rooms"][0]["available"])
        self.assertEqual(len(state["secretary"]["items"]),2)
        self.assertEqual(state["secretary"]["items"][-1]["directName"],"Private-market-role")


if __name__=="__main__":
    unittest.main()
