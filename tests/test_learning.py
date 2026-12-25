"""Integration tests for the learning ledger, without a model or shared workspace."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import learning
from common import Problem


class LearningTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "audit.sqlite"
        self.room = "one:demo"
        self.db = self.connect()
        self.db.execute("BEGIN IMMEDIATE")
        learning.init(self.db)

    def connect(self):
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        return db

    def state(self, room=None):
        return learning.state(self.db, room or self.room)

    def expect(self, code, function, *args, **kwargs):
        before = self.state()
        with self.assertRaises(Problem) as err:
            function(*args, **kwargs)
        self.assertEqual(err.exception.status, code)
        self.assertEqual(self.state(), before)

    def review(self, job_id, *, trial="", root="", team=False, status="REVIEW", **updates):
        roles = ("lead", "researcher", "writer") if team else ("lead",)
        job = {"id": job_id, "root": root or job_id, "acceptance": "必须列明数据来源",
               "routes": dict.fromkeys(roles, "demo"), "case": "research", "status": status, "trial": trial}
        body = {"decision": "accept", "reason": "逐项复核", **updates}
        return learning.review(self.db, self.room, "a", job, body)

    def reflect(self, key, **updates):
        return self.review(key, **{"pitfall": "指标口径不一致", "guardrail": "确认 CAC 来源", **updates})

    def skill(self, key, **updates):
        return learning.skill(self.db, self.room, "b", {"id": key, "confirmed": True,
                              "version": self.state()["version"], "action": "promote", **updates})

    def rules(self, version, lines):
        return learning.save_rules(self.db, self.room, "a", {"version": version, "rules": lines})

    def test_persistence_reopen_rollback_and_scope(self):
        self.rules(0, [" 仅内部使用 "])
        self.reflect("j1")
        self.assertTrue(self.db.in_transaction)
        stored = self.state()
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        self.rules(1, ["变更"])
        self.reflect("j2")
        self.db.rollback()
        self.assertEqual(learning.state(self.connect(), self.room), stored)
        self.assertEqual(stored["rules"], ["仅内部使用"])
        for room in ("one:live", "two:demo"):
            self.assertEqual(self.state(room)["version"], 0)
            self.assertFalse(self.state(room)["patterns"])
            self.assertFalse(self.state(room)["events"])
            self.expect(404, learning.skill, self.db, room, "a",
                        {"version": 0, "id": stored["patterns"][0]["id"], "confirmed": True, "action": "retire"})

    def test_rule_validation_versions_and_restore(self):
        for lines in (["x"] * 11, ["x", " x "], ["t" * 201], [" "], "a", {}, [False], []):
            self.expect(400, self.rules, 0, lines)
        first = self.rules(0, ["审批后发送"])
        self.assertEqual(first["version"], 1)
        for stale in (0, False, True, 1.0, "1", None):
            self.expect(409, self.rules, stale, ["过期编辑"])
        self.rules(1, [])
        self.rules(2, first["rules"])
        s = self.state()
        self.assertEqual(s["version"], 3)
        self.assertEqual(s["rules"], first["rules"])
        self.assertEqual([x["version"] for x in s["history"]], [3, 2, 1])
        self.assertEqual(s["history"][-1], first)

    def test_review_only_once_and_no_client_supplied_rewards(self):
        self.expect(409, self.review, "a", status="RUNNING")
        for bad in ({"decision": ["accept"]}, {"deviation": "good"}, {"reason": ""},
                    {"pitfall": "只有风险"}, {"guardrail": "只有条件"}, {"pitfall": "a"*301, "guardrail": "b"},
                    {"fault": "writer"}, {"correction": "writer"}, {"fault": "lead", "correction": "lead"}):
            self.expect(400, self.review, "a", **bad)
        event = self.review("a", team=True, by="forged", delta={"lead": 1000}, acceptance="伪造")
        self.assertEqual(event["by"], "a")
        self.assertEqual(event["delta"], {"lead": 2, "researcher": 1, "writer": 1})
        self.assertEqual(event["acceptance"], "必须列明数据来源")
        self.expect(409, self.review, "a")
        self.assertEqual(self.state()["events"], [event])

    def test_first_error_credit_and_recovery_only_for_participating_roles(self):
        event = self.review("e1", decision="revise", deviation="standard", team=True,
                            fault="writer", correction="researcher")
        self.assertEqual(event["delta"], {"lead": 0, "writer": -1, "researcher": 1})
        self.assertIn("R-e1", event["recovery"])
        self.review("e2", root="e1", team=True)
        self.review("e3")
        self.assertEqual(self.state()["recovery"]["writer"]["progress"], 0)
        self.review("e4", team=True)
        self.review("e5", team=True, root="e4")
        self.assertEqual(self.state()["recovery"]["writer"]["progress"], 1)
        self.review("e6", decision="reject", deviation="standard", team=True)
        self.assertEqual(self.state()["recovery"]["writer"]["progress"], 0)
        self.review("e7", team=True)
        self.review("e8", team=True)
        self.assertEqual(self.state()["recovery"]["writer"]["status"], "recovered")
        self.assertEqual(self.state()["credits"], {"lead": 12, "writer": 4, "researcher": 6})

    def test_preference_or_direction_does_not_penalize_or_change_rules(self):
        for i, deviation in enumerate(("preference", "direction", "preference")):
            event = self.reflect(str(i), decision="reject", deviation=deviation, fault="lead")
            self.assertEqual(event["delta"], {"lead": 0})
        self.assertEqual(self.state()["recovery"], {})
        self.assertEqual(self.state()["rules"], [])
        self.assertEqual(self.state()["patterns"][0]["status"], "candidate")

    def test_promotion_requires_repetition_transfer_confirmation_and_current_rules(self):
        first = self.reflect("one", decision="revise", deviation="standard")
        key = first["pattern"]
        self.reflect("one-revised", root="one", guardrail="确认  ｃａｃ 来源")
        self.reflect("two", guardrail="确认 CAC  来源")
        self.assertEqual(self.state()["patterns"][0]["count"], 2)
        self.expect(409, self.review, "early", trial=key, verify=key)
        self.expect(409, self.skill, key)
        self.reflect("three", guardrail="确认 cac 来源")
        self.expect(409, self.skill, key)
        self.expect(409, self.review, "three-revised", root="three", trial=key, verify=key)
        self.expect(400, self.review, "blind", verify=key)
        self.expect(400, self.review, "rejected", trial=key, verify=key, decision="reject")
        self.reflect("failed", trial=key, decision="revise")
        self.reflect("four", trial=key, verify=key)
        self.expect(409, self.review, "five", trial=key, verify=key)
        self.expect(400, self.skill, key, confirmed=1)
        self.expect(400, self.skill, key, action="force")
        promoted = self.skill(key)
        self.assertEqual(promoted["status"], "active")
        self.assertEqual(promoted["jobs"], ["one", "two", "three"])
        self.assertTrue(promoted["verified"])
        self.assertEqual(promoted["verifyJob"], "four")
        self.expect(409, self.skill, key)
        self.rules(0, ["变更统计口径"])
        self.assertEqual(self.state()["patterns"][0]["status"], "candidate")
        self.expect(409, self.skill, key, version=0)
        self.skill(key)
        self.skill(key, action="retire")
        self.expect(409, self.skill, key)
        self.reflect("six")
        self.assertEqual(self.state()["patterns"][0]["status"], "retired")
        self.assertEqual([a["action"] for a in self.state()["skillHistory"]],
                         ["retire", "promote", "pause", "promote"])


if __name__ == "__main__":
    unittest.main()
