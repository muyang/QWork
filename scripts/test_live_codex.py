"""Explicit live check with an isolated QWork database and a fixed probe."""
import argparse
from http.client import HTTPConnection
import json
import os
import secrets
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import App, Handler


def probe():
    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1",0), Handler) as http:
        path = Path(tmp)/"check.db"
        http.app = App(path)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        cookie = ""

        def request(route, payload=None):
            nonlocal cookie
            conn = HTTPConnection(*http.server_address, timeout=20)
            try:
                conn.request("GET" if payload is None else "POST", "/api/"+route,
                             None if payload is None else json.dumps(payload),
                             {"Cookie":cookie, "Content-Type":"application/json"})
                res = conn.getresponse()
                data = json.loads(res.read())
                if res.status >= 400:
                    raise RuntimeError(data["error"])
                if res.getheader("Set-Cookie"):
                    cookie = res.getheader("Set-Cookie").split(";")[0]
                return data
            finally:
                conn.close()

        try:
            creds = {"name":"Probe","email":"probe@example.invalid","password":secrets.token_urlsafe(24)}
            request("setup",creds)
            request("logout",{})
            request("login",creds)
            actor = request("state")["me"]
            with patch.dict(os.environ, QWORK_CODEX_USER=actor["id"]):
                ticket = request("studio/models/codex/test", {"confirm":True})
                deadline = time.monotonic()+215
                while time.monotonic()<deadline:
                    room = request("state")["studio"]["rooms"][0]
                    turn = room["turns"][0]
                    if turn["status"] != "RUNNING":
                        break
                    time.sleep(3)
                if room["scope"]!="private" or turn["id"]!=ticket["id"] or not turn.get("matched"):
                    raise RuntimeError(turn.get("error", "No exact reply"))
                reopened = App(path)
                if reopened.state(actor)["studio"]["rooms"][0]["turns"][0]["text"]!="QWORK_OK":
                    raise RuntimeError("Result persistence failed")
                if reopened.state({"id":"other","role":"admin"})["studio"]["rooms"]:
                    raise RuntimeError("Isolation failed")
                print("PASS · login → private Codex probe → QWORK_OK → reopen → isolation", turn["elapsed"], "s")
        finally:
            http.shutdown()
            worker.join()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="Uses the signed-in account quota")
    if parser.parse_args().live:
        probe()
    else:
        parser.print_help()
