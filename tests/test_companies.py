"""Multi-company coverage using local temporary SQLite stores and synthetic accounts."""
import json
import os
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import companies
import studio
from server import App, Problem


class CompanyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "shared.db"
        env = patch.dict(os.environ, {"QWORK_DEEPSEEK_KEY": "test-deepseek-only",
                                      "QWORK_ENABLE_QUOTE":"1",
                                      "QWORK_QUOTE_API":"https://example.invalid"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        blocked = patch.object(studio.models, "invoke", side_effect=AssertionError("unexpected model"))
        self.invoke = blocked.start()
        self.addCleanup(blocked.stop)
        self.root = App(self.path)
        self.token = self.root.login({"name":"Host", "email":"owner@example.invalid",
                                      "password":uuid4().hex}, setup=True)
        self.owner = self.root.identity(self.token)
        with self.root.store.connect() as db:
            self.member = self.root.add_member(db, {"name":"Peer","email":"peer@example.invalid",
                                                    "password":uuid4().hex,"specialty":"root-role-only"})
            self.observer = self.root.add_member(db, {"name":"Guest","email":"guest@example.invalid",
                                                      "role":"viewer","password":uuid4().hex})

    def post(self, actor, action, cid="main", **body):
        return companies.request(self.root, actor, cid, action, body)

    def create(self, actor=None, name="Second"):
        return self.post(actor or self.member, "create", name=name)["id"]

    def denied(self, status, fn, *args, **kwargs):
        with self.assertRaises(Problem) as err:
            fn(*args, **kwargs)
        self.assertEqual(err.exception.status, status, err.exception.message)

    def test_main_unchanged_child_has_own_roles_ids_and_private_store(self):
        main, original = companies.resolve(self.root, self.member, "main")
        self.assertIs(main, self.root)
        self.assertEqual(original, self.member)
        self.post(self.owner,"rename",name="My first company")
        self.denied(403, self.post,self.member,"rename",name="Wrong role")
        self.root.mutate(self.owner,"docs",{"title":"Main-only draft","content":"Never copy"})
        cid = self.create()
        app, user = companies.resolve(self.root, self.member, cid)
        self.assertIsNot(app,self.root)
        self.assertNotEqual(user["id"],self.member["id"])
        self.assertEqual(user["role"], "owner")
        self.assertEqual(self.member["role"], "member")
        self.post(self.member, "rename", cid, name="Product team")
        items = companies.state(self.root,self.member,cid)["items"]
        self.assertEqual([i["name"] for i in items],["My first company","Product team"])
        self.assertEqual(len(companies.state(self.root,self.owner)["items"]),1)
        doc = app.mutate(user,"docs",{"title":"Company-only draft","content":"Private to company"})
        self.assertNotIn("Company-only draft", json.dumps(self.root.state(self.member)))
        self.denied(404, self.root.mutate,self.owner,"docs",{},doc["id"])
        payload = json.dumps(app.state(user))
        for sentinel in ("Main-only draft", "root-role-only", self.member["id"], self.member["email"],
                         self.owner["id"], self.owner["email"], "test-deepseek-only"):
            self.assertNotIn(sentinel, payload)
        with self.root.store.connect() as db, app.store.connect() as secondary:
            self.assertNotEqual(db.execute("SELECT password FROM users WHERE id=?", (self.member["id"],)).fetchone()[0],
                                secondary.execute("SELECT password FROM users").fetchone()[0])
        self.denied(401,app.identity,self.token)
        self.denied(401,app.login,{"email":user["email"], "password":uuid4().hex})

    def test_invitation_does_not_grant_access_until_accepted(self):
        cid = self.create()
        self.denied(404, companies.resolve,self.root,self.owner,cid)
        self.denied(404, self.post,self.member,"invite",cid,email="unknown@example.invalid")
        self.denied(400, self.post,self.member,"invite",cid,email=self.owner["email"],role="owner")
        self.post(self.member,"invite",cid,email=self.owner["email"],role="viewer")
        self.assertFalse(companies.state(self.root,self.observer)["invitations"])
        self.assertEqual(companies.state(self.root,self.owner)["invitations"],
                         [{"id":cid,"name":"Second","role":"viewer"}])
        self.denied(409, self.post,self.member,"invite",cid,email=self.owner["email"])
        self.denied(404, companies.resolve,self.root,self.owner,cid)
        self.denied(404, self.post,self.observer,"accept",id=cid)
        self.post(self.owner,"decline",id=cid)
        self.denied(404,self.post,self.owner,"accept",id=cid)
        self.post(self.member,"invite",cid,email=self.owner["email"],role="viewer")
        self.post(self.owner,"accept",id=cid,role="owner")
        self.assertFalse(companies.state(self.root,self.owner)["invitations"])
        app, viewer = companies.resolve(self.root,self.owner,cid)
        self.assertEqual(viewer["role"],"viewer")
        self.denied(403,self.post,self.owner,"invite",cid,email=self.observer["email"])
        self.denied(403,self.post,self.owner,"rename",cid,name="Role jump")
        self.denied(403,app.mutate,viewer,"docs",{"title":"Bad write"})
        self.assertEqual(self.root.identity(self.token)["role"],"owner")

    def test_concurrent_acceptance_creates_exactly_one_local_member(self):
        cid = self.create()
        self.post(self.member,"invite",cid,email=self.owner["email"])
        def accept(_):
            try:
                return self.post(self.owner,"accept",id=cid)["ok"]
            except Problem as error:
                self.assertEqual(error.status,404)
                return False
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sum(pool.map(accept, range(3))),1)
        app, peer = companies.resolve(self.root,self.owner,cid)
        _, manager = companies.resolve(self.root,self.member,cid)
        app.studio.request(manager,["rooms"],{"title":"Company private room"})
        app.studio.request(manager,["rooms"],{"title":"Company shared room", "scope":"team"})
        shared = app.state(peer)
        self.assertEqual(len(shared["members"]),2)
        self.assertEqual([r["title"] for r in shared["studio"]["rooms"]],["Company shared room"])
        self.assertNotIn("Company shared room",json.dumps(self.root.state(self.owner)))

    def test_invalid_or_stale_company_routes_fail_closed(self):
        for key in ("", "MAIN","../../workspace",uuid4().hex,"0"*33,None):
            self.denied(404,companies.resolve,self.root,self.owner,key)
        cid = self.create()
        child, user = companies.resolve(self.root,self.member,cid)
        with child.store.connect() as db:
            db.execute("UPDATE users SET role='viewer' WHERE id=?", (user["id"],))
        self.denied(404,companies.resolve,self.root,self.member,cid)
        with child.store.connect() as db:
            db.execute("DELETE FROM ai_settings WHERE key='company'")
        self.denied(503,companies.resolve,App(self.path),self.member,cid)

    def test_restart_preserves_membership_and_runs_queued_simulation(self):
        cid = self.create()
        app, user = companies.resolve(self.root,self.member,cid)
        room = app.studio.request(user,["rooms"],{"title":"Private work"})
        app.dispatch.request(user,[room["id"],"create"],{"mode":"single","routes":{"lead":"demo"},
             "goal":"demo-work","acceptance":"internal only","version":0,"requestId":uuid4().hex})
        reopened = App(self.path)
        self.addCleanup(companies.stop,reopened)
        companies.start(reopened)
        companies.start(reopened)
        child, current = companies.resolve(reopened,self.member,cid)
        self.assertEqual(current, user)
        self.assertEqual(companies.state(reopened,self.member,cid)["id"], cid)
        self.assertIs(child.studio.jobs,reopened.jobs)
        deadline = time.monotonic()+5
        while time.monotonic() < deadline:
            task = child.state(current)["studio"]["rooms"][0]["jobs"][0]
            if task["status"] == "REVIEW":
                break
            time.sleep(.05)
        self.assertEqual(task["status"], "REVIEW")
        self.assertIn("demo-work",task["text"])
        self.invoke.assert_not_called()

    def test_no_inherited_quote_paid_channels_or_cli_even_for_company_owner(self):
        cid = self.create()
        app, user = companies.resolve(self.root,self.member,cid)
        self.root.studio.profile = lambda: {"QWORK_DEEPSEEK_KEY":"DO-NOT-INHERIT"}
        self.assertEqual(app.studio.profile(),{})
        with patch.dict(os.environ, {"QWORK_CODEX_USER":user["id"], "QWORK_CODEX_BIN":sys.executable}):
            view = app.state(user)
            self.assertFalse(view["quote"]["enabled"])
            self.assertFalse(view["quote"]["api"])
            self.assertTrue(companies.state(self.root,self.member,cid)["isolated"])
            self.denied(403,app.run,user,{"goal":"blocked"})
            self.denied(403,app.sync_run,user,"missing",{})
            for model in view["studio"]["models"]:
                if model["kind"] in ("text","video"):
                    self.assertFalse(model["configured"])
            room = app.studio.request(user,["rooms"],{"title":"Policy"})
            for key in ("codex", "deepseek"):
                self.denied(403,app.studio.request,user,["models",key,"test"],{"confirm":True})
                self.denied(503,app.dispatch.request,user,[room["id"],"create"],{
                    "mode":"single","routes":{"lead":key},"goal":"blocked","acceptance":"blocked",
                    "version":0,"confirm":True,"requestId":uuid4().hex})
            self.invoke.assert_not_called()
        with self.root.store.connect() as db:
            db.execute("INSERT INTO ai_settings VALUES ('demo','1')")
        self.assertFalse(companies.state(self.root,self.member)["enabled"])
        self.denied(403,self.create)
        self.denied(404,companies.resolve,self.root,self.member,cid)

    def test_profile_scope_survives_restart_and_crew_cannot_inherit_host_secrets(self):
        import model_config
        self.root.profile_path=self.path.with_name("profiles")/"main.json"
        cid=self.create()
        app, owner=companies.resolve(self.root,self.member,cid)
        model_config.save({"QWORK_DEEPSEEK_KEY":"individual","QWORK_BAILIAN_KEY":"other-channel",
                           "QWORK_CODEX_USER":owner["id"]},app.profile_path)
        self.post(self.member,"invite",cid,email=self.owner["email"],role="admin")
        self.post(self.owner,"accept",id=cid)
        _, admin=companies.resolve(self.root,self.owner,cid)
        self.denied(403,app.studio.request,admin,["models","deepseek"],{"access":"team","enabled":True})
        self.denied(403,app.studio.request,admin,["models","deepseek","test"],{"confirm":True})
        self.denied(403,app.studio.request,owner,["models","codex","test"],{"confirm":True})
        reopened=App(self.path)
        reopened.profile_path=self.root.profile_path
        app, owner=companies.resolve(reopened,self.member,cid)
        self.assertNotIn("QWORK_CODEX_USER",app.studio.profile())
        room=app.studio.request(owner,["rooms"],{"title":"Test"})
        payload=dict(mode="crew",routes=dict.fromkeys(studio.ROLES,"deepseek"),requestId=uuid4().hex,
                     confirm=True,version=0,goal="synthetic",acceptance="draft")
        app.dispatch.request(owner,[room["id"],"create"],payload)
        with patch.dict(os.environ,{"QWORK_DEEPSEEK_BASE_URL":"https://example.invalid","QWORK_DEEPSEEK_MODEL":"host",
              "QWORK_CODEX_USER":"host","SSH_AUTH_SOCK":"private"}),patch.object(studio.subprocess,"run") as proc:
            proc.return_value.returncode=0
            proc.return_value.stdout=json.dumps(dict(status="DONE",text="draft",agents=[]))
            self.assertTrue(app.dispatch.run_once())
            env=proc.call_args.kwargs["env"]
            self.assertEqual({k:v for k,v in env.items() if k.startswith("QWORK_")},{"QWORK_DEEPSEEK_KEY":"individual"})
            self.assertNotIn("SSH_AUTH_SOCK",env)
        self.assertFalse(studio.models.isolated())
        with patch.object(app.studio,"profile",side_effect=OSError):
            state=app.state(owner)
            self.assertFalse(any(m["configured"] for m in state["studio"]["models"] if m["kind"]=="text"))

    def test_owner_link_is_narrow_revalidated_and_survives_restart(self):
        import secretary
        args = dict(name="Solo",useOwnerDeepSeek=True)
        self.denied(403,self.post,self.owner,"create",**args)
        self.root.profile_path = self.path.with_name("profile.json")
        values = {"QWORK_DEEPSEEK_KEY":"source-secret","QWORK_DEEPSEEK_MODEL":"source-model",
                  "QWORK_BAILIAN_KEY":"never","QWORK_CODEX_USER":"never"}
        self.root.studio.profile = lambda: values
        self.denied(403,self.post,self.member,"create",**args)
        cid = self.post(self.owner,"create",**args)["id"]
        self.denied(403,self.post,self.owner,"create",cid,**args)
        neighbour,_ = companies.resolve(self.root,self.owner,self.create(self.owner))
        self.assertFalse(neighbour.studio.profile())
        app,owner = companies.resolve(self.root,self.owner,cid)
        self.assertFalse(app.profile_path.exists())
        self.assertEqual(set(app.studio.profile()),{"QWORK_DEEPSEEK_KEY","QWORK_DEEPSEEK_MODEL"})
        state = app.state(owner)
        self.assertTrue(state["studio"]["ownerDeepSeek"])
        self.assertNotIn("source-secret",json.dumps(state))
        self.assertEqual([m["id"] for m in state["studio"]["models"] if m["allowed"] and m["enabled"]],
                         ["deepseek","demo"])
        self.post(self.owner,"invite",cid,email=self.member["email"],role="admin")
        self.post(self.member,"accept",id=cid)
        _,admin = companies.resolve(self.root,self.member,cid)
        self.assertNotIn("source-model",json.dumps(app.state(admin)))
        room = app.studio.request(owner,["rooms"],{"title":"Group","scope":"team"})
        dispatch = [room["id"],"create"]
        payload = dict(mode="single",routes={"lead":"deepseek"},requestId=uuid4().hex,
                       confirm=True,version=0,goal="synthetic",acceptance="draft")
        for actor in (admin,{**admin,"role":"owner"}):
            self.denied(403,app.studio.request,actor,["models","deepseek","test"],{"confirm":True})
            self.denied(403,app.studio.request,actor,["models","deepseek"],dict(enabled=True,access="owner"))
            self.denied(403,app.dispatch.request,actor,dispatch,payload)
            with app.studio.configuration():
                self.denied(403,secretary._smart,app,actor,"synthetic","deepseek")
        for key in ("bailian","codex","claude","seedance"):
            self.denied(403,app.studio.request,owner,["models",key,"test"],{"confirm":True})
        self.denied(403,app.studio.request,owner,["models","deepseek"],dict(enabled=True,access="team"))
        self.denied(403,app.studio.request,owner,["models","bailian"],dict(enabled=True,access="owner"))
        app.dispatch.request(owner,dispatch,payload)
        self.invoke.assert_not_called()
        reopened = App(self.path)
        reopened.profile_path = self.root.profile_path
        reopened.studio.profile = self.root.studio.profile
        app,owner = companies.resolve(reopened,self.owner,cid)
        def synthetic(key,prompt):
            self.assertTrue(studio.models.isolated())
            self.assertEqual(studio.models._setting(key,"KEY"),"source-secret")
            self.assertFalse(studio.models._setting("bailian","KEY"))
            return {"text":"QWORK_OK","tokens":1}
        self.invoke.side_effect = synthetic
        self.assertTrue(app.dispatch.run_once())
        self.assertEqual(app.state(owner)["studio"]["rooms"][0]["jobs"][0]["status"],"REVIEW")
        def queue():
            app.dispatch.request(owner,dispatch,dict(payload,requestId=uuid4().hex))
        queue()
        reopened.studio.request(self.owner,["models","deepseek"],dict(enabled=False,access="team"))
        self.assertFalse(app.dispatch.run_once())
        self.assertFalse(app.studio.profile())
        reopened.studio.request(self.owner,["models","deepseek"],dict(enabled=True,access="team"))
        queue()
        app.studio.request(owner,["models","deepseek"],dict(enabled=False,access="owner"))
        self.assertFalse(app.dispatch.run_once())
        app.studio.request(owner,["models","deepseek"],dict(enabled=True,access="owner"))
        queue()
        values.pop("QWORK_DEEPSEEK_KEY")
        self.assertFalse(app.dispatch.run_once())
        jobs = app.state(owner)["studio"]["rooms"][0]["jobs"]
        self.assertEqual(sum(j["status"]=="BLOCKED" for j in jobs),3)
        values["QWORK_DEEPSEEK_KEY"]="source-secret"
        with patch("studio.threading.Thread") as worker:
            app.studio.request(owner,["models","deepseek","test"],dict(confirm=True))
        with reopened.store.connect() as db:
            db.execute("UPDATE company_members SET accepted=0 WHERE company=?", (cid,))
        spec=worker.call_args.kwargs
        spec["target"](*spec["args"])
        self.assertFalse(app.studio.profile())
        self.assertEqual(self.invoke.call_count,1)
        self.assertFalse(app.profile_path.exists())


if __name__ == "__main__":
    unittest.main()
