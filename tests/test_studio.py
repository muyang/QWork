"""Real SQLite and authorization, with all provider calls isolated."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import studio
from server import App, Problem


class InlineWorker:
    def __init__(self, *, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "workspace.db"
        self.app = App(self.path)
        self.send = self.app.studio.request
        self.owner = {"id":"a", "role":"owner"}
        self.member = {"id":"b", "role":"member"}
        self.viewer = {"id":"c", "role":"viewer"}
        env = patch.dict(os.environ, {"QWORK_DEEPSEEK_KEY":"fake-secret",
                          "QWORK_SEEDANCE_MODEL":"video", "QWORK_SEEDANCE_KEY":"example",
                          "QWORK_CODEX_USER":"b", "QWORK_CLAUDE_USER":"b",
                          "QWORK_CLAUDE_SSH":"trusted-host"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name in ("invoke", "video_status"):
            mock = patch.object(studio.models, name, side_effect=AssertionError("unexpected call"))
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def reject(self, status, fn, *args):
        with self.assertRaises(Problem) as err:
            fn(*args)
        self.assertEqual(err.exception.status, status)

    def create(self, **kw):
        return self.send(self.member, ["rooms"], {"title":"topic", **kw})

    def current(self, room, actor=None):
        items = self.app.state(actor or self.member)["studio"]["rooms"]
        return next(r for r in items if r["id"] == room["id"])

    def post(self, room, actor=None, mode="note", key="tokenplan", **kw):
        body = {"version":self.current(room)["updated"], "mode":mode, "goal":"task", "routes":{"lead":key}, **kw}
        return self.send(actor or self.member, ["rooms",room["id"]], body)

    def model(self, actor, key):
        return next(m for m in self.app.state(actor)["studio"]["models"] if m["id"]==key)

    def test_private_excludes_activity_stats_content_and_direct_access_even_for_owner(self):
        room = self.create(title="secret-title")
        self.assertEqual(room["scope"], "private")
        self.invoke.side_effect = None
        self.invoke.return_value = {"text":"secret-reply", "tokens":31}
        with patch("studio.threading.Thread", InlineWorker):
            self.post(room, mode="single", key="deepseek", goal="secret-context")
        self.assertEqual(self.model(self.member,"deepseek")["tokens"],31)
        self.assertNotIn("fake-secret", json.dumps(self.app.state(self.member)))
        for actor in (self.owner,self.viewer):
            serialized = json.dumps(self.app.state(actor))
            self.assertNotIn("secret-",serialized)
            self.assertNotIn(room["id"],serialized)
            self.assertEqual(self.model(actor,"deepseek")["calls"],0)
            self.assertEqual(self.model(actor,"deepseek")["tokens"],0)
        for suffix in ([],["poll"],["complete"]):
            self.reject(404,self.send,self.owner,["rooms",room["id"]]+suffix,{})
        self.video_status.assert_not_called()

    def test_private_excerpt_is_an_independent_team_copy(self):
        room = self.create(title="sensitive")
        self.post(room, goal="sensitive memo")
        self.app.mutate(self.member, "docs", {"title":"摘录","content":"public excerpt","category":"AI 工作室"})
        other = json.dumps(self.app.state(self.owner))
        self.assertIn("public excerpt", other)
        self.assertNotIn("sensitive",other)
        self.assertNotIn(room["id"], other)

    def test_shared_handoff_is_bounded_versioned_and_only_author_can_complete(self):
        self.post(self.create(),goal="private-sentinel")
        room = self.create(scope="team")
        doc = self.app.mutate(self.owner,"docs",{"title":"checklist","content":"doc-sentinel"})
        for i in range(9):
            self.post(room,self.owner,goal=f"note-{i}")
        with self.assertRaises(Problem) as error:
            self.post(room,mode="manual",doc=doc["id"],docVersion="stale")
        self.assertEqual(error.exception.status,409)
        result = self.post(room,mode="manual",doc=doc["id"],docVersion=doc["updated"])
        payload = result["handoff"]
        self.assertIn("doc-sentinel",payload)
        self.assertIn("note-1",payload)
        self.assertIn("note-8",payload)
        self.assertNotIn("note-0",payload)
        self.assertNotIn("private-sentinel",payload)
        self.assertEqual(len(self.current(room,self.viewer)["turns"]),10)
        target = ["rooms", room["id"], "complete"]
        body = {"turn":result["id"],"text":"reviewed"}
        self.reject(403,self.send,self.owner,target,body)
        self.assertNotIn("handoff",self.send(self.member,target,body))
        self.reject(409,self.send,self.member,target,body)
        self.assertIn("reviewed", self.post(room,self.owner,mode="manual")["handoff"])
        isolated = self.post(room,mode="manual",includeHistory=False)
        self.assertEqual(isolated["handoff"], "【本轮任务】\ntask")
        self.invoke.assert_not_called()

    def test_viewer_and_policy_permissions(self):
        room = self.create(scope="team")
        self.reject(403,self.send,self.viewer,["rooms"],{"title":"x"})
        self.reject(403,self.post,room,self.viewer)
        policy = ["models","deepseek"]
        cfg = {"enabled":True,"access":"admin"}
        self.reject(403,self.send,self.member,policy,cfg)
        self.send(self.owner,policy,cfg)
        self.reject(403,self.post,room,self.member,"single","deepseek")
        self.send(self.owner,policy,{"enabled":False,"access":"team"})
        self.reject(403,self.post,room,self.owner,"single","deepseek")
        self.send(self.owner,["models","tokenplan"],cfg)
        self.reject(403,self.post,room,self.member,"manual")
        self.reject(400,self.post,room,self.owner,"single","tokenplan")
        self.reject(400,self.post,room,self.owner,"manual","demo")
        self.reject(400,self.post,room,self.owner,"single","seedance")
        self.invoke.assert_not_called()

    def test_personal_cli_is_private_and_bound_even_for_crew(self):
        private = self.create()
        team = self.create(scope="team")
        other = self.send(self.owner,["rooms"],{"title":"owner"})
        self.invoke.side_effect = None
        self.invoke.return_value = {"text":"answer","tokens":None}
        with patch.object(studio.models,"_binary",return_value="/path/tool"), patch("studio.threading.Thread",InlineWorker):
            for key in studio.PERSONAL:
                self.reject(400,self.send,self.owner,["models",key],{"enabled":True,"access":"team"})
                self.reject(403,self.post,team,self.member,"single",key)
                self.reject(403,self.send,self.owner,["rooms",other["id"]],
                            {"version":other["updated"],"mode":"single","routes":{"lead":key},"goal":"test"})
                self.reject(403,self.send,self.member,["rooms",team["id"]],
                            {"version":team["updated"],"mode":"crew","routes":{"writer":key,"researcher":"deepseek","lead":"deepseek"}})
                self.post(private,mode="single",key=key)
                self.assertEqual(self.current(private)["turns"][-1]["text"],"answer")
        self.assertEqual(self.invoke.call_count,2)

    def test_concurrent_notes_have_one_winner(self):
        room = self.create(scope="team")
        def try_note(actor):
            try:
                self.send(actor,["rooms",room["id"]],{"version":room["updated"],"mode":"note","goal":"hello"})
                return 200
            except Problem as e:
                return e.status
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(try_note,(self.member,self.owner))),[200,409])
        self.assertEqual(len(self.current(room)["turns"]),1)

    def test_video_only_sends_prompt_and_polls_authorized_stored_job(self):
        room = self.create(scope="team")
        self.post(room,goal="history-sentinel")
        self.reject(403,self.post,room,self.member,"video","seedance")
        self.invoke.side_effect = None
        self.invoke.return_value = {"job":"local-job"}
        with patch("studio.threading.Thread", InlineWorker):
            turn = self.post(room,self.owner,mode="video",key="seedance",goal="landscape",doc="discard",includeHistory=True)
        self.invoke.assert_called_once_with("seedance","landscape")
        target = ["rooms",room["id"],"poll"]
        data = {"turn":turn["id"],"job":"forged"}
        self.reject(403,self.send,self.member,target,data)
        self.reject(404,self.send,self.owner,["rooms",self.create(scope="team")["id"],"poll"],data)
        self.video_status.side_effect = None
        self.video_status.return_value = {"status":"DONE","url":"https://example.org/signature"}
        self.assertEqual(self.send(self.owner,target,data)["status"],"DONE")
        self.video_status.assert_called_once_with("local-job")
        self.reject(409,self.send,self.owner,target,data)
        payload = self.post(room, mode="manual")["handoff"]
        self.assertNotIn("signature",payload)
        self.assertNotIn("landscape",payload)

    def test_restart_releases_interrupted_work_without_retry(self):
        rooms=[self.create() for _ in range(3)]
        with patch("studio.threading.Thread"):
            for r in rooms[:2]:
                self.post(r,mode="single",key="deepseek")
            self.reject(409,self.post,rooms[0])
            self.reject(409,self.post,rooms[-1],self.member,"single","deepseek")
        self.app=App(self.path)
        self.assertEqual(self.current(rooms[0])["turns"][0]["status"],"FAILED")
        self.assertFalse(self.current(rooms[-1])["turns"])
        self.invoke.assert_not_called()

    def test_worker_errors_do_not_leak_secrets_or_lose_slots(self):
        room=self.create()
        with patch("studio.threading.Thread",side_effect=RuntimeError("sensitive")):
            self.reject(503,self.post,room,self.member,"single","deepseek")
        self.invoke.side_effect = RuntimeError("sensitive")
        with patch("studio.threading.Thread",InlineWorker):
            self.post(room,mode="single",key="deepseek")
        self.assertTrue(all(t["status"]=="FAILED" for t in self.current(room)["turns"]))
        self.assertNotIn("sensitive",json.dumps(self.app.state(self.member)))
        self.assertTrue(self.app.jobs.acquire(False))
        self.assertTrue(self.app.jobs.acquire(False))

    def test_crew_only_transfers_selected_credentials_to_child(self):
        routes={"lead":"deepseek","writer":"deepseek","researcher":"deepseek"}
        with patch.dict(os.environ,{"QWORK_QUOTE_PYTHON":sys.executable,"QWORK_QUOTE_TOKEN":"ignored",
                         "QWORK_DEEPSEEK_OTHER":"unneeded","LLM_API_KEY":"ignored"}), \
             patch("studio.subprocess.run",return_value=SimpleNamespace(returncode=0, stdout='{"status":"DONE"}')) as run:
            studio.run_crew(routes,"private-sentinel","id")
        cmd = run.call_args.args[0]
        kw = run.call_args.kwargs
        self.assertNotIn("private-sentinel",str(cmd))
        self.assertIn("private-sentinel",kw["input"])
        self.assertEqual(kw["env"]["QWORK_DEEPSEEK_KEY"],"fake-secret")
        self.assertNotIn("ignored",str(kw["env"]))
        self.assertNotIn("QWORK_SEEDANCE_KEY",kw["env"])
        self.assertNotIn("QWORK_DEEPSEEK_OTHER",kw["env"])

    def test_demo_and_public_approval_boundary(self):
        room=self.create()
        self.reject(400,self.app.run,self.owner,{"scope":"private","goal":"secret"})
        self.reject(400,self.app.run,self.owner,{"room":room["id"],"goal":"secret"})
        with self.app.store.connect() as db:
            db.execute("INSERT INTO ai_settings VALUES ('demo','1')")
        self.assertFalse(self.model(self.owner,"deepseek")["configured"])
        self.reject(503,self.post,room,self.member,"single","deepseek")
        self.reject(403,self.app.run,self.owner,{"goal":"demo"})
        self.invoke.assert_not_called()

    def test_private_probe_has_fixed_payload_and_inherits_local_profile(self):
        path = ["models","bailian","test"]
        self.reject(400,self.send,self.member,path,{})
        self.reject(403,self.send,self.viewer,path,{"confirm":True})
        self.reject(403,self.send,self.owner,["models","tokenplan","test"],{"confirm":True})
        profile = {"QWORK_BAILIAN_KEY":"local-only"}
        self.app.studio.profile = lambda: profile
        def reply(key,prompt):
            self.assertEqual(studio.models._setting(key,"KEY"), "local-only")
            return {"text":"QWORK_OK","tokens":3}
        self.invoke.side_effect = reply
        with patch("studio.threading.Thread", InlineWorker):
            ticket = self.send(self.member,path,{"confirm":True,"goal":"ignored","doc":"private","scope":"team"})
        self.invoke.assert_called_once_with("bailian",studio.TEST_TEXT)
        result = self.app.state(self.member)["studio"]
        self.assertNotIn("local-only",json.dumps(result))
        room = result["rooms"][0]
        self.assertEqual(room["id"],ticket["roomId"])
        self.assertTrue(room["turns"][0]["matched"])
        self.assertEqual(self.app.state(self.owner)["studio"]["rooms"],[])
        self.assertFalse(studio.models.settings())
        profile.clear()
        self.assertFalse(self.model(self.member,"bailian")["configured"])

    def test_duplicate_probe_and_demo_blocked(self):
        path = ["models","deepseek","test"]
        with patch("studio.threading.Thread"):
            self.send(self.member,path,{"confirm":True})
            self.reject(409,self.send,self.member,path,{"confirm":True})
        with self.app.store.connect() as db:
            db.execute("INSERT INTO ai_settings VALUES ('demo','1')")
        self.reject(403,self.send,self.owner,path,{"confirm":True})
        self.invoke.assert_not_called()

    def test_video_probe_requires_privilege_and_waits_for_result(self):
        path = ["models","seedance","test"]
        self.reject(403,self.send,self.member,path,{"confirm":True})
        self.invoke.side_effect = None
        self.invoke.return_value = {"job":"task-1"}
        with patch("studio.threading.Thread", InlineWorker):
            self.send(self.owner,path,{"confirm":True})
        self.invoke.assert_called_once_with("seedance",studio.TEST_VIDEO)
        self.assertEqual(self.app.state(self.owner)["studio"]["rooms"][0]["turns"][0]["status"],"PENDING")

    def test_local_config_permissions_and_whitelist(self):
        import model_config
        path = self.path.parent/"configuration"/"models.json"
        config = {"QWORK_CLAUDE_SSH":"example"}
        model_config.save(config,path)
        self.assertEqual(model_config.load(path),config)
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError):
            model_config.save({"QWORK_CODEX_BIN":"unexpected"},path)
        path.chmod(0o644)
        with self.assertRaises(PermissionError):
            model_config.load(path)

    def test_claude_subscription_is_manual_only(self):
        with patch.dict(os.environ,QWORK_CLAUDE_MODE="terminal"):
            room = self.create()
            self.assertEqual(self.model(self.member,"claude")["kind"],"terminal")
            self.reject(400,self.send,self.member,["models","claude","test"],{"confirm":True})
            self.reject(400,self.post,room,self.member,"single","claude")
            self.reject(400,self.send,self.member,["rooms",room["id"]],
                        {"version":room["updated"],"mode":"crew","goal":"test",
                         "routes":{"writer":"claude","researcher":"deepseek","lead":"deepseek"}})
            self.post(room,self.member,"manual","claude")
            self.assertEqual(self.current(room)["turns"][-1]["status"],"HANDOFF")
            self.invoke.assert_not_called()
