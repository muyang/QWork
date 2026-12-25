import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import App, Problem, seed_demo


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.db"
        self.app = App(self.path)
        self.token = self.app.login({"name": "Owner", "email": "owner@example.com", "password": "test-password-123"}, setup=True)
        self.owner = self.app.identity(self.token)

    def expect_problem(self, status, fn, *args, **kwargs):
        with self.assertRaises(Problem) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.status, status)

    def add_user(self, role="member", email="member@example.com"):
        with self.app.store.connect() as db:
            return self.app.add_member(db, {"name": "Teammate", "email": email, "password": "test-password-456", "role": role})

    def test_bootstrap_cannot_be_repeated(self):
        self.assertFalse(self.app.public()["setup"])
        self.expect_problem(409, self.app.login, {"name":"Bad", "email":"bad@example.com", "password":"test-password-123"}, setup=True)

    def test_authentication_and_expiry(self):
        self.expect_problem(401, self.app.identity, "invalid")
        self.expect_problem(401, self.app.login, {"email":"owner@example.com", "password":"wrong"})
        with self.app.store.connect() as db:
            db.execute("UPDATE sessions SET expires=0")
        self.expect_problem(401, self.app.identity, self.token)

    def test_credentials_do_not_leak_into_state(self):
        state = self.app.state(self.owner)
        self.assertNotIn("password", json.dumps(state))
        self.assertNotIn("salt", json.dumps(state))
        self.assertEqual(state["projects"], [])

    def test_task_persistence_and_valid_relations(self):
        project = self.app.mutate(self.owner, "projects", {"title":"Internal project", "budget":200})
        task = self.app.mutate(self.owner, "tasks", {"title":"Build it", "project":project["id"], "assignee":self.owner["id"]})
        self.app.mutate(self.owner, "tasks", {"status":"done"}, task["id"])
        reopened = App(self.path)
        self.assertEqual(reopened.state(self.owner)["tasks"][0]["status"], "done")
        self.expect_problem(404, self.app.mutate, self.owner, "tasks", {"title":"Bad", "project":"missing"})
        self.expect_problem(400, self.app.mutate, self.owner, "tasks", {"title":"Bad", "assignee":"missing"})

    def test_invalid_mutations_are_atomic(self):
        self.expect_problem(400, self.app.mutate, self.owner, "projects", {"title":"Bad", "budget":float("nan")})
        self.expect_problem(400, self.app.mutate, self.owner, "tasks", {"title":"Bad", "due":"not-a-date"})
        self.expect_problem(400, self.app.mutate, self.owner, "tasks", {"title":"Bad", "status":"invented"})
        self.assertEqual(self.app.state(self.owner)["projects"], [])
        self.assertEqual(self.app.state(self.owner)["tasks"], [])

    def test_stale_edits_do_not_overwrite_teammates(self):
        doc = self.app.mutate(self.owner, "docs", {"title":"Shared doc", "content":"first"})
        self.app.mutate(self.owner, "docs", {"content":"teammate edit", "_version":doc["updated"]}, doc["id"])
        self.expect_problem(409, self.app.mutate, self.owner, "docs", {"content":"stale overwrite", "_version":doc["updated"]}, doc["id"])
        self.assertEqual(self.app.state(self.owner)["docs"][0]["content"], "teammate edit")

    def test_viewer_is_readonly(self):
        viewer = self.add_user("viewer")
        for kind in ["tasks", "docs", "meetings", "metrics", "boards"]:
            self.expect_problem(403, self.app.mutate, viewer, kind, {"title":"Denied"})

    def test_only_admin_can_decide_and_decision_is_once(self):
        member = self.add_user()
        request = self.app.mutate(member, "approvals", {"title":"Model budget", "amount":20})
        self.expect_problem(403, self.app.decide, member, request["id"], {"decision":"approved"})
        result = self.app.decide(self.owner, request["id"], {"decision":"approved", "note":"ok"})
        self.assertEqual(result["reviewer"], self.owner["id"])
        self.expect_problem(409, self.app.decide, self.owner, request["id"], {"decision":"rejected"})
        self.expect_problem(400, self.app.mutate, self.owner, "approvals", {"status":"pending"}, request["id"])

    def test_other_member_cannot_edit_daily_update(self):
        member = self.add_user()
        update = self.app.mutate(member, "updates", {"done":"Completed task"})
        self.expect_problem(403, self.app.mutate, self.owner, "updates", {"done":"overwrite"}, update["id"])

    def test_member_limit_and_role_validation(self):
        self.expect_problem(400, self.add_user, "owner")
        for i in range(6):
            self.add_user(email=f"member{i}@example.com")
        self.expect_problem(409, self.add_user, email="eighth@example.com")
        self.assertEqual(len(self.app.state(self.owner)["members"]), 7)

    def test_meeting_time_and_url_validation(self):
        data = {"title":"Planning", "start":"2026-11-09T16:00:00+08:00", "duration":30, "url":"https://meet.example.com/room"}
        meeting = self.app.mutate(self.owner, "meetings", data)
        self.assertEqual(meeting["duration"], 30)
        self.expect_problem(400, self.app.mutate, self.owner, "meetings", {**data, "start":"2026-11-09T16:00:00"})
        self.expect_problem(400, self.app.mutate, self.owner, "meetings", {**data, "url":"javascript:alert(1)"})
        self.expect_problem(400, self.app.mutate, self.owner, "links", {"title":"Bad", "url":"https://secret:password@example.com"})

    def test_business_data_rejects_nonfinite_values(self):
        for value in [float("nan"), float("inf"), True, "123"]:
            self.expect_problem(400, self.app.mutate, self.owner, "metrics", {"title":"Metric", "value":value})
        metric = self.app.mutate(self.owner, "metrics", {"title":"Revenue", "value":123.5, "period":"2026-11", "unit":"USD"})
        self.assertEqual(metric["value"], 123.5)

    def test_whiteboard_merges_concurrent_writes_and_deduplicates(self):
        member = self.add_user()
        board = self.app.mutate(self.owner, "boards", {"title":"Planning board"})
        errors = []
        def write(user, key):
            try:
                self.app.board(user, board["id"], {"id":key, "tool":"pen", "color":"#6258e8", "points":[[10,20],[40,50]]})
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=write, args=(user,key)) for user,key in [(self.owner,"one"),(member,"two"),(self.owner,"one")]]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.app.board(self.owner, board["id"])["strokes"]), 2)
        result = self.app.board(self.owner, board["id"], {"action":"undo"})
        self.assertEqual(len(result["strokes"]), 1)
        self.assertEqual(result["strokes"][0]["author"], member["id"])
        viewer = {**member, "role":"viewer"}
        self.expect_problem(403, self.app.board, viewer, board["id"], {"action":"undo"})

    def test_whiteboard_rejects_script_and_bad_coordinates(self):
        board = self.app.mutate(self.owner, "boards", {"title":"Board"})
        self.expect_problem(400, self.app.board, self.owner, board["id"], {"id":"bad", "tool":"pen", "color":"url(javascript:x)", "points":[[1,1]]})
        self.expect_problem(400, self.app.board, self.owner, board["id"], {"id":"bad", "tool":"pen", "color":"#6258e8", "points":[[float("nan"),1]]})

    def test_quote_is_explicitly_disabled_by_default(self):
        with patch.dict(os.environ, {"QWORK_ENABLE_QUOTE":"0"}):
            self.expect_problem(503, self.app.run, self.owner, {"goal":"Research"})
        self.assertEqual(self.app.state(self.owner)["runs"], [])

    def test_development_reads_only_fixed_repository(self):
        outputs = [SimpleNamespace(returncode=0,stdout="main\n"), SimpleNamespace(returncode=0,stdout=" M engine/file.py\n"), SimpleNamespace(returncode=0,stdout="abc123\x1fInitial work\x1fTeam\x1f2026-11-08T08:00:00Z\n")]
        with patch("server.subprocess.run", side_effect=outputs) as run:
            data = self.app.development()
            self.assertEqual(data["branch"], "main")
            self.assertEqual(data["changed_files"], 1)
            self.assertEqual(data["commits"][0]["hash"], "abc123")
            for call in run.call_args_list:
                self.assertEqual(call.args[0][:2], ["git", "-C"])
                self.assertTrue(call.args[0][2].endswith("/Quote"))
                self.assertNotIn("shell", call.kwargs)

    def test_quote_command_uses_real_engine_and_approval_gate(self):
        with patch.dict(os.environ, {"QWORK_ENABLE_QUOTE":"1"}), patch("server.subprocess.run", return_value=SimpleNamespace(returncode=0)), patch("server.threading.Thread") as worker:
            run = self.app.run(self.owner, {"goal":"Research an internal workflow"})
            command = worker.call_args.kwargs["args"][1]
            self.assertEqual(command[2:4], ["team","run"])
            self.assertIn("--require-approval", command)
            self.assertIn("llm", command)
            self.assertIn("process", command)
            self.assertIn("50000", command)
            self.assertEqual(run["status"], "RUNNING")
            self.assertTrue(run["thread_id"].startswith("qwork_"))
            self.app.jobs.release()

    def test_demo_is_opt_in_and_cannot_replace_workspace(self):
        self.expect_problem(400, self.app.mutate, self.owner, "projects", {"title":""})
        with self.assertRaises(SystemExit):
            seed_demo(self.app)
        demo = App(Path(self.temp.name)/"demo.db")
        seed_demo(demo)
        token = demo.login({"email":"demo@qwork.local", "password":"Qwork-demo-2026"})
        state = demo.state(demo.identity(token))
        self.assertEqual(len(state["members"]),6)
        self.assertTrue(state["meetings"] and state["boards"] and state["links"] and state["metrics"])


if __name__ == "__main__":
    unittest.main()
