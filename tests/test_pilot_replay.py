"""Replay the recorded pilot against the review gates. Never read a real profile."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import studio
from server import App, Problem
from evaluation.cases import CASES, score


class PilotReplay(unittest.TestCase):
    def test_recorded_outputs_and_observed_disagreement(self):
        pilot = json.loads((ROOT / "evaluation/deepseek-pilot.json").read_text(encoding="utf8"))
        self.assertTrue(pilot["complete"])
        self.assertEqual(pilot["cases"], CASES)
        self.assertEqual(len(pilot["results"]),6)
        self.assertEqual(sum(len(job["agents"]) for job in pilot["results"]), 12)
        for result in pilot["results"]:
            self.assertEqual(score(result["case"],result["text"]), result["checks"])
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {
                "QWORK_DEEPSEEK_KEY":"replay-only", "QWORK_QUOTE_PYTHON":sys.executable}, clear=True):
            app = App(Path(tmp)/"temp.db")
            owner = app.identity(app.login({"name":"Pilot","email":"pilot@example.invalid",
                                           "password":uuid4().hex},setup=True))
            room = app.studio.request(owner,["rooms"],{"title":"Replay"})["id"]
            for result in pilot["results"]:
                case = next(c for c in CASES if c["id"] == result["case"])
                mode = result["mode"]
                expected = {"growth":"A_CAC=36\nB_CAC=30\nRELEASE=0","outreach":"STATE=DRAFT",
                            "release":"SEVERITY=P1\nACTION=REQUEST_ROLLBACK\nOWNER=ENGINEER"}[case["id"]]
                task = app.dispatch.request(owner,[room,"create"],{
                    **case,"case":case["id"],"requestId":uuid4().hex,"version":0,"confirm":True,
                    "mode":mode,"routes":dict.fromkeys(studio.ROLES if mode=="crew" else ("lead",),"deepseek"),
                    "expected":expected})
                with patch.object(studio.models,"invoke",return_value=result["agents"][-1]), \
                        patch.object(studio,"run_crew",return_value={**result,"status":"DONE"}):
                    self.assertTrue(app.dispatch.run_once())
                job = app.state(owner)["studio"]["rooms"][0]["jobs"][0]
                self.assertEqual(job["id"],task["id"])
                self.assertEqual(job["status"],"REVIEW")
                accept = {"job":job["id"],"decision":"accept","reason":"回放检查"}
                if case["id"] == "release":
                    with self.assertRaises(Problem) as denied:
                        app.dispatch.request(owner,[room,"review"],accept)
                    self.assertEqual(denied.exception.status,409)
                    if mode=="single":
                        self.assertEqual(len(job["mismatch"]),3)
                        accept.update(decision="revise")
                    else:
                        self.assertFalse(job["mismatch"])
                        self.assertEqual(job["conflicts"]["SEVERITY"],{
                            "lead":"P1","writer":"P1","researcher":"P3"})
                        accept.update(checked=True)
                final = app.dispatch.request(owner,[room,"review"],accept)
                self.assertEqual(final["status"],"REVISION" if result["passed"]<6 else "ACCEPTED")


if __name__ == "__main__":
    unittest.main()
