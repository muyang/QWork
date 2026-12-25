"""The talent marketplace uses synthetic records and isolated SQLite files only."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import talents
from common import Problem


class TalentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "market.db"
        self.db = self.connect()
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE records (id TEXT PRIMARY KEY, kind TEXT, data TEXT)")
        talents.init(self.db)
        self.owner = {"id":"owner","role":"owner"}
        self.admin = {"id":"admin","role":"admin"}
        self.member = {"id":"member","role":"member"}
        self.viewer = {"id":"viewer","role":"viewer"}

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def post(self, action, actor=None, **data):
        return talents.request(self.db, actor or self.member, action, data)

    def staff(self, key, actor=None):
        return next(s for s in talents.state(self.db, actor or self.member)["staff"] if s["id"] == key)

    def denied(self, status, fn, *args, **kwargs):
        with self.assertRaises(Problem) as err:
            fn(*args, **kwargs)
        self.assertEqual(err.exception.status, status, err.exception.message)

    def reserve(self, key, job, lane="live", actor=None, scope="private", project=""):
        return talents.reserve(self.db, actor or self.member, key, scope, project, job, lane)

    def claim(self, key, job, lane="live", **kw):
        snap = self.reserve(key, job, lane, **kw)
        talents.consume(self.db, kw.get("actor",self.member), snap, job)
        return snap

    def test_catalog_and_local_candidate(self):
        items = talents.state(self.db, self.member)["templates"]
        self.assertGreaterEqual(len(items), 30)
        self.assertEqual(len(items),len({x["id"] for x in items}))
        self.assertTrue(all(x["instruction"] and x["skills"] for x in items))
        self.assertEqual(talents.recommend("海外市场研究")["id"],"market")
        self.assertEqual(talents.recommend("编写 SEO 关键词方案")["id"],"seo")
        self.assertEqual(talents.recommend("其他")["id"],"assistant")
        items[0]["skills"].clear()
        self.assertTrue(talents.template(items[0]["id"])["skills"])
        self.denied(404, self.post, "hire", template="fake")
        item = self.post("generate",goal="SEO / 视频分镜。private-example 12345")
        key = item["id"]
        self.assertNotIn("private-example", json.dumps(item))
        self.assertIn("SEO",item["skills"])
        self.assertIn("视频",item["skills"])
        self.assertEqual(item["status"],"candidate")
        self.assertEqual(item["stats"]["reviewed"],0)
        self.assertIsNone(item["stats"]["tokens"])
        self.denied(409,self.reserve,key,"task")
        self.post("revise", id=key, version=1, instruction="按地区列出分镜清单")
        activated = self.post("activate", id=key, term="trial")
        self.assertEqual(activated["remaining"],3)
        self.assertEqual(self.claim(key,"task")["instruction"],"按地区列出分镜清单")

    def test_private_team_and_permission_boundaries(self):
        p = self.post("create",name="solo-secret",title="Personal",instruction="drafts only")
        self.assertNotIn("solo-secret",json.dumps(talents.state(self.db,self.owner)))
        self.denied(404,self.post,"release",self.owner,id=p["id"])
        self.denied(404,self.reserve,p["id"],"a",actor=self.admin)
        self.denied(403,self.reserve,p["id"],"a",scope="team")
        self.denied(403,self.post,"hire",template="qa",scope="team")
        self.denied(403,self.post,"hire",self.viewer,template="qa")
        t = self.post("hire",self.admin,template="qa",scope="team")
        key = t["id"]
        self.assertEqual(self.staff(key,self.viewer)["title"],t["title"])
        self.denied(403,self.post,"revise",id=key,version=1,instruction="fake")
        self.denied(403,self.reserve,key,"b",scope="team",actor=self.viewer)
        self.denied(403,self.reserve,key,"b")
        self.claim(key,"b",scope="team")
        self.post("release",self.owner,id=key)
        self.denied(409,self.reserve,key,"c",scope="team")

    def test_project_contract_rechecked_at_claim(self):
        self.denied(400,self.post,"hire",template="cto",term="project")
        self.denied(404,self.post,"hire",template="cto",term="project",project="x")
        self.db.execute("""INSERT INTO records VALUES('x','projects','{"status":"active"}')""")
        key = self.post("hire",template="cto",term="project",project="x")["id"]
        self.denied(403,self.reserve,key,"a",project="y")
        snapshot = self.reserve(key,"a",project="x")
        self.db.execute("""UPDATE records SET data='{"status":"done"}'""")
        self.denied(409,talents.consume,self.db,self.member,snapshot,"a")
        self.denied(409,self.reserve,key,"b",project="x")

    def test_reserve_cancel_claim_and_renewal(self):
        key = self.post("hire",template="assistant",term="once")["id"]
        snapshot = self.reserve(key,"a")
        self.assertEqual(self.staff(key)["reserved"],1)
        self.denied(409,self.reserve,key,"b")
        talents.cancel(self.db,"a")
        self.denied(409,talents.consume,self.db,self.member,snapshot,"a")
        snapshot = self.reserve(key,"b")
        self.denied(403,talents.consume,self.db,self.owner,snapshot,"b")
        self.denied(403,talents.consume,self.db,self.member,{**snapshot,"version":2},"b")
        talents.consume(self.db,self.member,snapshot,"b")
        talents.cancel(self.db,"b")
        self.denied(409,talents.consume,self.db,self.member,snapshot,"b")
        self.assertEqual(self.staff(key)["remaining"],0)
        self.assertEqual(self.staff(key)["status"],"released")
        self.post("activate",id=key,term="trial")
        self.denied(409,self.post,"activate",id=key,term="trial")
        self.reserve(key,"c")
        self.reserve(key,"d")
        self.claim(key,"e")
        self.assertEqual(self.staff(key)["remaining"],2)
        self.denied(409,self.reserve,key,"over")

    def test_concurrent_one_shot_and_transaction_rollback(self):
        key = self.post("hire",template="qa",term="once")["id"]
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")
        self.claim(key,"rollback")
        self.db.rollback()
        self.assertEqual(self.staff(key)["remaining"],1)

        def attempt(job):
            db = self.connect()
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    talents.reserve(db,self.member,key,"private","",job)
                    return "ok"
            except Problem as exc:
                return exc.status
            finally:
                db.close()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt,("a","b")))
        self.assertCountEqual(results,["ok",409])
        self.assertEqual(self.staff(key)["reserved"],1)

    def test_release_and_rehire_invalidates_queued_snapshot(self):
        key = self.post("hire",template="pm")["id"]
        old = self.reserve(key,"a")
        self.post("release",id=key)
        self.post("activate",id=key,term="long")
        self.denied(409,talents.consume,self.db,self.member,old,"a")
        new = self.reserve(key,"b")
        self.assertNotEqual(old["contract"],new["contract"])

    def test_version_history_and_restore(self):
        original = self.post("hire",template="devops",term="once")
        key = original["id"]
        old = self.reserve(key,"old")
        self.post("revise",id=key,version=1,instruction="check time zone")
        self.denied(409,self.post,"revise",id=key,version=1,instruction="outdated")
        self.denied(400,self.post,"rollback",id=key,version=2,restore=True)
        self.denied(400,self.post,"rollback",id=key,version=2,restore=2)
        self.post("revise",id=key,version=2,instruction="check UTC")
        restored = self.post("rollback",id=key,version=3,restore=1)
        self.assertEqual(restored["instruction"],original["instruction"])
        self.assertEqual([h["version"] for h in restored["history"]],[4,3,2,1])
        self.assertEqual(restored["reserved"],0)
        self.denied(409,talents.consume,self.db,self.member,old,"old")
        self.assertEqual(self.claim(key,"fresh")["version"],4)

    def test_review_stats_adaptation_and_privacy(self):
        employee = self.post("hire",template="finance",stats={"accepted":999},scope="private")
        key = employee["id"]
        first = self.claim(key,"one")
        event = {"reason":"private-secret", "decision":"revise", "deviation":"standard","root":"one"}
        talents.record(self.db,"one",event,12)
        talents.record(self.db,"one",event,12)
        self.claim(key,"v2")
        talents.record(self.db,"v2",event,5)
        self.assertFalse(self.staff(key)["suggestion"])  # Same underlying task.
        self.claim(key,"second")
        talents.record(self.db,"second",{**event,"root":"second"},4)
        current = self.staff(key)
        self.assertEqual(current["stats"],{"reviewed":3,"accepted":0,"won":0,"lost":0,"tokens":21})
        self.assertEqual(current["experience"][0]["lesson"],"private-secret")
        self.assertNotIn("private-secret",json.dumps(talents.state(self.db,self.owner)))
        next_job = self.claim(key,"next")
        self.assertNotEqual(next_job["instruction"],first["instruction"])
        self.assertIn(current["suggestion"],next_job["instruction"])
        self.assertNotIn("private-secret",next_job["instruction"])
        demo = self.claim(key,"simulation","demo")
        self.assertEqual(demo["instruction"],first["instruction"])
        talents.record(self.db,"simulation",{"reason":"demo success","decision":"accept"})
        self.assertEqual(self.staff(key)["demoStats"]["accepted"],1)
        self.assertEqual(self.staff(key)["stats"]["accepted"],0)
        self.post("revise",id=key,version=1,instruction="check before delivery")
        self.assertFalse(self.staff(key)["suggestion"])
        self.assertEqual(self.staff(key)["stats"]["reviewed"],3)
        self.db.commit()
        newdb = self.connect()
        self.addCleanup(newdb.close)
        self.assertEqual(talents.state(newdb,self.member)["staff"][0],self.staff(key))

    def test_human_promotion_uses_independent_live_evidence_and_version(self):
        key=self.post("hire",self.owner,template="qa",scope="team")["id"]
        def review(job, root, lane="live"):
            self.claim(key,job,lane=lane,scope="team")
            talents.record(self.db,job,dict(reason="reviewed",decision="accept",root=root))
        review("mock","only-demo","demo")
        review("a","case-a")
        review("a-revised","case-a")
        review("b","case-b")
        data=dict(id=key,version=1,confirmed=True,reason="三次验收均有证据",sample=self.staff(key)["assessment"]["sample"])
        self.denied(409,self.post,"promote",self.owner,**data)
        review("c","case-c")
        self.denied(409,self.post,"promote",self.owner,**data)
        data.update(sample=self.staff(key)["assessment"]["sample"])
        self.denied(403,self.post,"promote",self.member,**data)
        self.denied(409,self.post,"promote",self.owner,**dict(data,confirmed=False))
        self.assertTrue(self.post("promote",self.admin,**data)["assessment"]["certified"])
        self.denied(409,self.post,"promote",self.admin,**data)
        self.assertFalse(self.post("withdraw",self.admin,**data)["assessment"]["certified"])
        self.post("promote",self.owner,**data)
        changed=self.post("revise",self.owner,id=key,version=1,instruction="新岗位要求")
        self.assertFalse(changed["assessment"]["certified"])
        self.assertEqual(changed["assessment"]["count"],0)
        self.assertEqual(len(changed["assessment"]["history"]),3)

    def test_race_verdict_separate_from_acceptance(self):
        keys = [self.post("hire",template=t)["id"] for t in ("backend","qa")]
        self.claim(keys[0],"a")
        self.claim(keys[1],"b")
        self.claim(keys[1],"c","demo")
        self.claim(keys[0],"d")
        self.reserve(keys[1],"e")
        self.denied(409,talents.race,self.db,"a","c")
        self.denied(409,talents.race,self.db,"a","d")
        self.denied(409,talents.race,self.db,"a","e")
        self.denied(409,talents.record,self.db,"e",{"decision":"accept","reason":"not consumed"})
        talents.race(self.db,"a","b")
        talents.race(self.db,"a","b")
        self.denied(409,talents.race,self.db,"b","a")
        self.denied(409,talents.race,self.db,"b","d")
        self.assertEqual(self.staff(keys[0])["stats"]["won"],1)
        self.assertEqual(self.staff(keys[1])["stats"]["lost"],1)
        self.assertEqual(self.staff(keys[0])["stats"]["reviewed"],0)
        self.assertEqual(self.staff(keys[0])["demoStats"]["won"],0)

    def test_dispatch_real_queue_stubbed_transport(self):
        from server import App
        import studio
        with patch.dict(os.environ, {"QWORK_DEEPSEEK_KEY":"test-stub"}, clear=True), \
             patch.object(studio.models, "invoke", return_value={"text":"draft", "tokens":11}) as model:
            app = App(self.path)
            with app.store.connect() as db:
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?)",
                           ("member","Person","p@example.invalid","member","Dev","UTC","-","-"))
            private = app.studio.request(self.member, ["rooms"], {"title":"private"})
            team = app.studio.request(self.member, ["rooms"], {"title":"team","scope":"team"})
            key = self.post("hire",template="qa",term="once")["id"]
            self.db.commit()
            body = {"mode":"single","routes":{"lead":"deepseek"},"talent":key,"requestId":uuid4().hex,
                    "version":0,"goal":"check the draft","acceptance":"short","confirm":True}
            def submit(room):
                return app.dispatch.request(self.member,[room["id"],"create"],body)
            self.denied(403,submit,team)
            old = submit(private)
            self.assertEqual(old["id"],submit(private)["id"])
            self.assertEqual(self.staff(key)["reserved"],1)
            self.post("revise",id=key,version=1,instruction="test-version-two")
            self.db.commit()
            self.assertFalse(app.dispatch.run_once())
            model.assert_not_called()
            body["requestId"] = uuid4().hex
            current = submit(private)
            self.assertTrue(app.dispatch.run_once())
            self.assertIn("test-version-two",model.call_args.args[1])
            self.assertEqual(self.staff(key)["remaining"],0)
            app.dispatch.request(self.member,[private["id"],"review"],
                                 {"job":current["id"],"decision":"accept","reason":"Approved"})
            self.assertEqual(self.staff(key)["stats"]["accepted"],1)
            self.assertEqual(self.staff(key)["stats"]["tokens"],11)


if __name__ == "__main__":
    unittest.main()
