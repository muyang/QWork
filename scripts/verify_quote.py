"""Optional integration check on a disposable PostgreSQL + loopback test doubles.

Requires Python 3.11+, pgserver, asyncpg, redis, fakeredis. No user database,
provider, Redis instance or Quote/.env is used.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import asyncpg
import fakeredis
import pgserver

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "QWork"))
sys.path.insert(0, str(ROOT / "Quote/engine"))
import server
from fake_llm_server import Handler
from quote_engine.team import PostgresTeamStore
from quote_engine.team_api import TeamApiHandler

LOCAL = ("127.0.0.1", 0)


@contextmanager
def listen(service):
    with service:
        service.daemon_threads = True
        thread = threading.Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            yield service.server_address[1]
        finally:
            service.shutdown()
            thread.join()


async def init(dsn):
    async with asyncpg.create_pool(dsn, min_size=1, max_size=2) as pool:
        for _ in range(2):
            await pool.execute((ROOT / "Quote/init.sql").read_text(encoding="utf8"))
        assert not await pool.fetchval("SELECT count(*) FROM tenant_tokens")
        print("Schema initialized twice on", await pool.fetchval("SHOW server_version"))


async def verify_db(dsn, team_id):
    async with asyncpg.create_pool(dsn, min_size=1, max_size=2) as pool:
        store = PostgresTeamStore(pool)
        deliveries = await store.list_deliveries(tenant_id="default")
        assert not await store.list_deliveries(tenant_id="other")
        assert not deliveries, "Workspace tasks must not reach the global Feishu outbox"
        approval = await store.get_approval(team_id)
        assert not await store.resolve_approval(approval.approval_id, "reject")
        assert (await store.get_team(team_id)).status == "DONE"
        spent = await pool.fetchval("SELECT sum(total_tokens) FROM llm_usage WHERE team_id=$1", team_id)
        budget = await store.get_budget(team_id)
        assert spent == budget.spent_tokens == 750, (spent, budget)
        assert budget.reserved_tokens == 0
        assert await pool.fetchval("SELECT count(*) FROM team_billing WHERE team_id=$1", team_id) == 1
        print("Spending, reservations, duplicate decision and workspace-only delivery verified.")


def run():
    if os.name != "posix" or os.geteuid() == 0:
        raise SystemExit("Run as a non-root POSIX user.")
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="qwpg-",dir="/tmp")))
        # Copy only Python source so that the temporary CLI cannot read Quote/.env.
        checkout = root / "Quote"
        engine = checkout / "engine"
        shutil.copytree(ROOT / "Quote/engine/quote_engine", engine / "quote_engine",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".env"))
        shutil.copyfile(ROOT / "Quote/engine/main.py", engine / "main.py")
        stack.enter_context(patch.object(server, "QUOTE", checkout))
        env = {k: os.environ[k] for k in ("PATH", "LANG", "HOME", "TMPDIR") if k in os.environ}
        env.update(PYTHONPATH=os.pathsep.join(str(Path(m.__file__).resolve().parents[1])
                   for m in (asyncpg, __import__("redis"))), NO_PROXY="*", LC_ALL="C")
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        pg = stack.enter_context(pgserver.get_server(root / "pgdata"))
        dsn = pg.get_uri()
        asyncio.run(init(dsn))
        cache = stack.enter_context(listen(fakeredis.TcpFakeServer(LOCAL)))
        mock = stack.enter_context(listen(ThreadingHTTPServer(LOCAL, Handler)))
        api = stack.enter_context(listen(ThreadingHTTPServer(LOCAL, TeamApiHandler)))
        stack.enter_context(patch.object(TeamApiHandler, "dsn", dsn))
        stack.enter_context(patch.object(TeamApiHandler, "token", "test-internal"))
        os.environ.update(POSTGRES_DSN=dsn, REDIS_URL=f"redis://127.0.0.1:{cache}/0",
                          LLM_BASE_URL=f"http://127.0.0.1:{mock}", LLM_API_KEY="local-fixture",
                          LLM_MODEL="fake-model", QWORK_QUOTE_API=f"http://127.0.0.1:{api}",
                          QWORK_ENABLE_QUOTE="1", QWORK_QUOTE_INTERNAL_TOKEN="test-internal")
        issued = subprocess.check_output([sys.executable, str(engine / "main.py"), "team", "token", "issue",
                                          "--tenant-id", "default", "--user-id", "u_demo"], timeout=30)
        os.environ["QWORK_QUOTE_TOKEN"] = json.loads(issued)["token"]
        app = server.App(root / "qwork.db")
        owner = {"id":"a", "role":"owner"}
        job = app.run(owner, {"goal":"Local integration check"})

        def wait(status):
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                item = app.state(owner)["runs"][0]
                if item["status"] != "RUNNING":
                    assert item["status"] == status, item
                    print("QWork status", status)
                    return item
                time.sleep(.1)
            raise TimeoutError(status)

        wait("AWAITING_APPROVAL")
        app.run(owner, {"decision":"approve"}, job["id"])
        completed = wait("DONE")
        assert "MOCK FINAL" in completed["result"]["final_preview"]
        synced = app.sync_run(owner, job["id"], {})
        assert synced["result"]["billing"] and len(synced["result"]["artifacts"]) == 4
        asyncio.run(verify_db(dsn, completed["team_id"]))
        print("PASS: QWork -> Quote CLI -> process workers -> approval -> Team API.")


if __name__ == "__main__":
    run()
