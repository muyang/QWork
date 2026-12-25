"""Real queue, SQLite and local Quote simulation. All paid calls are mocked."""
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
import dispatch
import studio
from server import App, Problem


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "dispatch.db"
        env = patch.dict(os.environ, {"QWORK_DEEPSEEK_KEY": "fake-test-secret",
                                      "QWORK_DEEPSEEK_MODEL": "test-model",
                                      "QWORK_QUOTE_PYTHON": sys.executable,
                                      "QWORK_CODEX_USER": "member",
                                      "QWORK_CODEX_BIN": sys.executable}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        mock = patch.object(studio.models, "invoke", return_value={"text": "approved material", "tokens": 7})
        self.invoke = mock.start()
        self.addCleanup(mock.stop)
        self.open_app()
        with self.app.store.connect() as db:
            for uid in ("owner", "admin", "member", "viewer", "peer"):
                role = "member" if uid == "peer" else uid
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?)",
                           (uid, uid, uid+"@example.invalid", role, "test", "UTC", "-", "-"))
                setattr(self, uid, {"id":uid, "role":role})
        self.room = self.new_room("private")
        self.team = self.new_room("team")

    def open_app(self):
        self.app = App(self.path)
        self.queue = self.app.dispatch

    def new_room(self, scope):
        return self.app.studio.request(self.member, ["rooms"], {"title":scope, "scope":scope})["id"]

    def state(self, room=None, actor=None):
        return next(r for r in self.app.state(actor or self.member)["studio"]["rooms"]
                    if r["id"] == (room or self.room))

    def read(self, job):
        with self.app.store.connect() as db:
            return self.queue._job(db, job["room"], job["id"])

    def post(self, endpoint, *, room=None, actor=None, **data):
        return self.queue.request(actor or self.member, [room or self.room, endpoint], data)

    def create(self, *, key="demo", mode="single", **data):
        roles = studio.ROLES if mode == "crew" else ("lead",)
        body = {"requestId":uuid4().hex, "goal":"draft", "acceptance":"short answer",
                "mode":mode, "routes":dict.fromkeys(roles, key), "confirm":True, "version":0}
        return self.post("create", **{**body, **data})

    def review(self, job, decision="accept", **data):
        return self.post("review", room=job["room"], job=job["id"], decision=decision,
                         reason="checked result", **data)

    def denied(self, status, fn, *args, **kwargs):
        with self.assertRaises(Problem) as exc:
            fn(*args, **kwargs)
        self.assertEqual(exc.exception.status, status, exc.exception.message)

    def test_private_data_and_identifiers_never_cross_rooms_even_for_owner(self):
        self.post("rules", lane="live", version=0, rules=["private-rule"])
        task = self.create(key="deepseek", version=1, goal="private-goal")
        self.assertTrue(self.queue.run_once())
        self.review(task, pitfall="private-error", guardrail="private-check")
        for actor in (self.owner, self.admin, self.peer):
            state = self.app.state(actor)
            encoded = json.dumps(state)
            for value in (self.room, task["id"], "private-", "approved material", "fake-test-secret"):
                self.assertNotIn(value, encoded)
            model = next(m for m in state["studio"]["models"] if m["id"] == "deepseek")
            self.assertEqual((model["tokens"], model["calls"]), (0,0))
            self.denied(404, self.review, task, actor=actor)
        self.denied(404, self.create, room=self.team, key="deepseek", depends=task["id"])
        self.denied(404, self.post, "cancel", room=self.team, job=task["id"])
        self.assertNotIn("fake-test-secret", json.dumps(self.app.state(self.member)))
        self.assertEqual(self.state()["turns"], [])

    def test_shared_policy_readonly_management_and_cancellation(self):
        self.denied(403, self.create, room=self.team, actor=self.viewer)
        self.denied(403, self.create, room=self.team, key="codex")
        self.denied(403, self.post, "rules", room=self.team, version=0, lane="demo", rules=["x"])
        task = self.create(room=self.team)
        self.denied(403, self.post, "cancel", room=self.team, actor=self.peer, job=task["id"])
        self.assertTrue(self.queue.run_once())
        self.denied(409, self.post, "cancel", room=self.team, job=task["id"])
        for actor in (self.member, self.peer, self.viewer):
            self.denied(403, self.review, task, actor=actor)
        self.review(task, actor=self.admin)
        self.denied(409, self.review, task, actor=self.owner)
        visible = self.state(self.team, self.viewer)
        self.assertEqual(visible["jobs"][0]["status"], "ACCEPTED")
        self.assertEqual(visible["memory"]["demo"]["events"][0]["by"], "admin")
        cancelled = self.create(room=self.team)
        self.post("cancel", room=self.team, actor=self.owner, job=cancelled["id"])
        self.assertEqual(self.read(cancelled)["status"], "CANCELLED")

    def test_lanes_never_mix_and_live_requires_explicit_confirmation(self):
        for confirm in (False, None, 1, "true"):
            self.denied(400, self.create, key="deepseek", confirm=confirm)
        self.denied(400, self.create, mode="crew",
                    routes={"researcher":"demo","writer":"deepseek","lead":"demo"})
        self.denied(400, self.create, key="tokenplan")
        self.post("rules", version=0, lane="demo", rules=["demo-only"])
        task = self.create(version=1, confirm=False)
        self.denied(409, self.create, key="deepseek", depends=task["id"])
        self.assertTrue(self.queue.run_once())
        self.review(task, "revise", pitfall="example", guardrail="demo-check")
        self.denied(409, self.create, key="deepseek", revision=task["id"])
        self.create(key="deepseek")
        self.assertTrue(self.queue.run_once())
        self.invoke.assert_called_once()
        self.assertNotIn("demo-only", self.invoke.call_args.args[1])
        self.assertNotIn("demo-check", self.invoke.call_args.args[1])
        memory = self.state()["memory"]
        self.assertEqual(len(memory["demo"]["events"]), 1)
        self.assertEqual(memory["live"]["events"], [])
        with self.app.store.connect() as db:
            db.execute("INSERT INTO ai_settings VALUES ('demo','1')")
        self.denied(503, self.create, key="deepseek")

    def test_priority_fifo_and_due_time_in_utc(self):
        self.denied(400, self.create, due="2040-02-01T12:00")
        self.denied(400, self.create, priority="urgent")
        with patch.object(dispatch, "now", return_value="2040-02-01T03:00:00+00:00"):
            later = self.create(priority="high", due="2040-02-01T12:00:00+08:00")
            self.assertEqual(later["due"], "2040-02-01T04:00:00+00:00")
            low = self.create(priority="low")
            normal = [self.create() for _ in range(2)]
            high = self.create(priority="high")
            for job in (high, *normal, low):
                self.assertEqual(self.read(job)["status"], "QUEUED")
                self.assertTrue(self.queue.run_once())
                self.assertEqual(self.read(job)["status"], "REVIEW")
            self.assertFalse(self.queue.run_once())
        with patch.object(dispatch, "now", return_value=later["due"]):
            self.assertTrue(self.queue.run_once())
            self.assertEqual(self.read(later)["status"], "REVIEW")
        self.invoke.assert_not_called()

    def test_accepted_parent_only_and_waiting_does_not_block_unrelated_work(self):
        parent = self.create(key="deepseek", goal="parent-only")
        child = self.create(key="deepseek", depends=parent["id"], priority="high")
        other = self.create(key="deepseek", priority="low")
        self.assertTrue(self.queue.run_once())
        self.assertEqual(self.read(parent)["status"], "REVIEW")
        self.invoke.return_value = {"text":"unrelated-output", "tokens":3}
        self.assertTrue(self.queue.run_once())
        self.assertEqual(self.read(other)["status"], "REVIEW")
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(child)["status"], "QUEUED")
        self.review(parent)
        self.assertTrue(self.queue.run_once())
        prompt = self.invoke.call_args.args[1]
        self.assertIn("approved material", prompt)
        self.assertNotIn("parent-only", prompt)
        self.assertNotIn("unrelated-output", prompt)
        self.assertEqual(self.invoke.call_count, 3)

    def test_rejection_revision_and_cancellation_block_downstream(self):
        for action in ("reject", "revise", "cancel"):
            parent = self.create()
            child = self.create(depends=parent["id"])
            if action == "cancel":
                self.post("cancel", job=parent["id"])
            else:
                self.assertTrue(self.queue.run_once())
                self.review(parent, action)
            self.assertFalse(self.queue.run_once())
            self.assertEqual(self.read(child)["status"], "BLOCKED")
            self.denied(409, self.create, depends=parent["id"])
        self.invoke.assert_not_called()

    def test_recheck_role_channel_destination_and_rules_before_call(self):
        first = self.create(key="deepseek")
        with patch.dict(os.environ, QWORK_DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"):
            self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(first)["status"], "BLOCKED")
        role_change = self.create(key="deepseek", room=self.team, actor=self.peer)
        with self.app.store.connect() as db:
            db.execute("UPDATE users SET role='viewer' WHERE id='peer'")
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(role_change)["status"], "BLOCKED")
        old_rules = self.create(key="deepseek")
        self.post("rules", version=0, lane="live", rules=["now mandatory"])
        self.denied(409, self.create, key="deepseek", version=0)
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(old_rules)["status"], "BLOCKED")
        disabled = self.create(key="deepseek", version=1)
        self.app.studio.request(self.owner, ["models", "deepseek"], {"enabled":False, "access":"team"})
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(disabled)["status"], "BLOCKED")
        self.invoke.assert_not_called()

    def test_concurrent_create_claim_and_review_are_at_most_once(self):
        request_id = uuid4().hex
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = list(pool.map(lambda _: self.create(key="deepseek", requestId=request_id), range(4)))
            self.assertEqual(len({t["id"] for t in tasks}), 1)
            self.denied(409, self.create, key="deepseek", requestId=request_id, goal="changed")
            self.denied(409, self.create, key="deepseek", room=self.team, requestId=request_id)
            self.assertEqual(sum(pool.map(lambda _: self.queue.run_once(), range(4))), 1)
            self.invoke.assert_called_once()
            self.assertEqual(self.create(key="deepseek", requestId=request_id)["status"], "REVIEW")

            def review(_):
                try:
                    return self.review(tasks[0])["status"]
                except Problem as exc:
                    return exc.status

            self.assertCountEqual(pool.map(review, range(2)), ["ACCEPTED",409])
        memory = self.state()["memory"]["live"]
        self.assertEqual(len(memory["events"]), 1)
        self.assertEqual(memory["credits"]["lead"], 2)

    def test_queue_shares_studio_slots_and_releases_on_failure(self):
        task = self.create(key="deepseek")
        child = self.create(key="deepseek", depends=task["id"])
        self.assertTrue(self.app.jobs.acquire(False))
        self.assertTrue(self.app.jobs.acquire(False))
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(task)["status"], "QUEUED")
        self.app.jobs.release()
        self.invoke.side_effect = RuntimeError("never expose this exception")
        self.assertTrue(self.queue.run_once())
        failed = self.read(task)
        self.assertEqual(failed["status"], "FAILED")
        self.assertNotIn("never expose", failed["error"])
        self.assertFalse(self.queue.run_once())
        self.assertEqual(self.read(child)["status"], "BLOCKED")
        self.invoke.assert_called_once()
        self.assertTrue(self.app.jobs.acquire(False))
        self.app.jobs.release()
        self.app.jobs.release()

    def test_restart_preserves_queued_work_without_replaying_running_jobs(self):
        interrupted = self.create(key="deepseek")
        waiting = self.create(key="deepseek")
        self.assertEqual(self.queue._claim()[0]["id"], interrupted["id"])
        self.open_app()
        self.assertEqual(self.read(interrupted)["status"], "INTERRUPTED")
        self.assertTrue(self.queue.run_once())
        self.assertEqual(self.read(waiting)["status"], "REVIEW")
        self.assertFalse(self.queue.run_once())
        self.invoke.assert_called_once()
        retry = self.create(key="deepseek", revision=interrupted["id"])
        self.assertEqual(retry["root"], interrupted["id"])
        self.assertNotEqual(retry["id"], interrupted["id"])

    def test_independent_checks_fail_closed_and_answer_is_not_in_prompt(self):
        self.assertEqual(dispatch.inspect_delivery(
            [{"role":"lead", "text":"STATUS=PASS"}], {"STATUS":"PASS"}, "STATUS=FAIL")["mismatch"], ["STATUS"])
        for bad in ("answer=ok\nanswer=other", "invalid-field=ok", "missing", "abc="):
            self.denied(400, self.create, expected=bad)
        self.invoke.return_value = {"text":"answer=unique-sentinel\nanswer=unique-sentinel", "tokens":6}
        task = self.create(key="deepseek", expected="answer=unique-sentinel\ncount=3")
        self.assertTrue(self.queue.run_once())
        self.assertNotIn("unique-sentinel", self.invoke.call_args.args[1])
        self.assertCountEqual(self.read(task)["mismatch"], ["answer", "count"])
        self.denied(409, self.review, task, checked=True)
        self.assertEqual(self.review(task, "revise")["status"], "REVISION")

    def test_conflicting_crew_answers_require_human_acknowledgment(self):
        job = self.create(key="deepseek", mode="crew", expected="total=42")
        agents = [{"provider":"deepseek","role":role,"text":"total＝"+value,"tokens":5}
                  for role,value in zip(studio.ROLES, ("43","42","42"))]
        with patch.object(studio, "run_crew", return_value={
                "status":"DONE","text":"total＝42","agents":agents}):
            self.assertTrue(self.queue.run_once())
        result = self.read(job)
        self.assertEqual(result["mismatch"], [])
        self.assertEqual(result["conflicts"]["total"]["researcher"], "43")
        self.denied(409, self.review, job)
        self.review(job, checked=True, fault="researcher", correction="lead", deviation="standard")
        self.assertEqual(self.read(job)["review"]["delta"], {"researcher":-1,"writer":1,"lead":3})
        model = next(m for m in self.app.state(self.member)["studio"]["models"] if m["id"]=="deepseek")
        self.assertEqual((model["calls"],model["tokens"]), (3,15))

    @unittest.skipUnless(sys.version_info >= (3,11), "Local Quote runtime requires Python 3.11+")
    def test_real_quote_crew_with_only_local_templates(self):
        task = self.create(mode="crew")
        self.assertTrue(self.queue.run_once())
        result = self.read(task)
        self.assertEqual(result["status"], "REVIEW", result.get("error"))
        self.assertCountEqual([a["role"] for a in result["agents"]], studio.ROLES)
        self.assertTrue(all(a["provider"] == "demo" for a in result["agents"]))
        self.assertIn("本地模拟", result["text"])
        self.invoke.assert_not_called()

    def test_skill_needs_three_independent_jobs_then_explicit_trial_and_promotion(self):
        guardrail = "guardrail-sentinel"
        self.post("rules", version=0, lane="live", rules=["rule-sentinel"])
        for i in range(3):
            task = self.create(key="deepseek", version=1, goal="sample-" + str(i))
            self.assertTrue(self.queue.run_once())
            prompt = self.invoke.call_args.args[1]
            self.assertIn("rule-sentinel", prompt)
            self.assertNotIn(guardrail, prompt)
            self.review(task, pitfall="source absent", guardrail=guardrail)
        pattern = self.state()["memory"]["live"]["patterns"][0]
        self.assertEqual(pattern["count"], 3)
        action = {"id":pattern["id"],"action":"promote","confirmed":True,"version":1,"lane":"live"}
        self.denied(409, self.post, "skill", **action)
        trial = self.create(key="deepseek", version=1, trial=pattern["id"], goal="new scenario")
        self.assertTrue(self.queue.run_once())
        self.assertIn(guardrail, self.invoke.call_args.args[1])
        self.review(trial, verify=pattern["id"])
        self.post("skill", **action)
        self.denied(409, self.create, key="deepseek", version=1)
        self.create(key="deepseek", version=1, skills=[guardrail])
        self.assertTrue(self.queue.run_once())
        self.assertIn(guardrail, self.invoke.call_args.args[1])
        self.post("rules", lane="live", version=1, rules=["revised rule"])
        self.create(key="deepseek", version=2)
        self.assertTrue(self.queue.run_once())
        prompt = self.invoke.call_args.args[1]
        self.assertNotIn(guardrail, prompt)
        self.assertIn("revised rule", prompt)

    def test_changed_rules_block_stale_trial_verification(self):
        for i in range(3):
            job = self.create(goal=f"case {i}")
            self.assertTrue(self.queue.run_once())
            self.review(job, pitfall="missing consent",guardrail="confirm consent")
        trial = self.state()["memory"]["demo"]["patterns"][0]["id"]
        job = self.create(goal="transfer", trial=trial)
        self.assertTrue(self.queue.run_once())
        self.post("rules", version=0,lane="demo",rules=["Require two signers"])
        self.denied(409, self.review, job, verify=trial)
        self.assertEqual(self.review(job)["status"],"ACCEPTED")
        self.assertFalse(self.state()["memory"]["demo"]["patterns"][0]["verified"])


if __name__ == "__main__":
    unittest.main()
