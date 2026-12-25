"""QWork: a small-team workspace, with Quote as its AI execution engine.

The collaboration server needs only Python's standard library (3.9+).
AI execution uses the sibling Quote checkout and its Python 3.11+ environment.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

if __package__:
    from .common import Problem, now, text
    from . import admin_models, companies, talents, secretary, discussion, direct_chat
    from .studio import Studio
    from .dispatch import Dispatch
else:
    from common import Problem, now, text
    import admin_models, companies, talents, secretary, discussion, direct_chat
    from studio import Studio
    from dispatch import Dispatch

ROOT = Path(__file__).resolve().parent
QUOTE = ROOT.parent / "Quote"
COLLECTIONS = {"projects", "tasks", "updates", "docs", "approvals", "runs", "meetings", "links", "metrics", "boards"}


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 260000).hex()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                    role TEXT NOT NULL, specialty TEXT NOT NULL, timezone TEXT NOT NULL,
                    salt TEXT NOT NULL, password TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, kind TEXT NOT NULL,
                    data TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS records_kind ON records(kind);
                CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, actor TEXT NOT NULL,
                    message TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS strokes (id TEXT UNIQUE NOT NULL, board TEXT NOT NULL,
                    author TEXT NOT NULL, data TEXT NOT NULL, created INTEGER PRIMARY KEY AUTOINCREMENT);
            """)
            # A crashed wrapper cannot safely replay a potentially side-effecting AI run.
            for row in db.execute("SELECT id,data FROM records WHERE kind='runs'").fetchall():
                data = json.loads(row["data"])
                if data.get("status") == "RUNNING":
                    data.update(status="INTERRUPTED", error="工作区进程重启。请在 Quote 控制台按 thread_id 查找并恢复，再关联执行记录。")
                    db.execute("UPDATE records SET data=? WHERE id=?", (json.dumps(data), row["id"]))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def members(db):
        return [dict(r) for r in db.execute("SELECT id,name,email,role,specialty,timezone FROM users ORDER BY rowid")]

    @staticmethod
    def records(db, kind):
        return [json.loads(r[0]) for r in db.execute("SELECT data FROM records WHERE kind=? ORDER BY created DESC", (kind,))]

    @staticmethod
    def get(db, kind, key):
        row = db.execute("SELECT data FROM records WHERE kind=? AND id=?", (kind, key)).fetchone()
        if not row:
            raise Problem(404, "记录不存在")
        return json.loads(row[0])

    @staticmethod
    def save(db, kind, data):
        db.execute("INSERT INTO records VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,updated=excluded.updated",
                   (data["id"], kind, json.dumps(data, ensure_ascii=False), data["created"], now()))

    @staticmethod
    def log(db, user, message):
        db.execute("INSERT INTO activity(actor,message,created) VALUES (?,?,?)", (user, message, now()))


class App:
    def __init__(self, path):
        self.store = Store(path)
        self.jobs = threading.BoundedSemaphore(2)
        self.studio = Studio(self.store, self.jobs)
        self.dispatch = Dispatch(self.studio)
        with self.store.connect() as db:
            secretary.init(db)
            discussion.init(db)
            direct_chat.init(db)
        self.login_lock = threading.Lock()
        self.attempts = {}

    def public(self):
        with self.store.connect() as db:
            return {"setup": db.execute("SELECT count(*) FROM users").fetchone()[0] == 0}

    def login(self, body, setup=False, client="local"):
        email = text(body.get("email"), "邮箱", 150).lower()
        password = text(body.get("password"), "密码", 200)
        with self.login_lock:
            cutoff = time.time() - 900
            self.attempts = {k: [t for t in v if t > cutoff] for k, v in self.attempts.items() if any(t > cutoff for t in v)}
            key = (client, email)
            if len(self.attempts.get(key, [])) >= 8:
                raise Problem(429, "尝试次数过多，请 15 分钟后再试")
            self.attempts.setdefault(key, []).append(time.time())
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if setup:
                if db.execute("SELECT count(*) FROM users").fetchone()[0]:
                    raise Problem(409, "工作区已初始化，请登录")
                self.add_member(db, {**body, "role": "owner"}, bootstrap=True)
            row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            salt = row["salt"] if row else "0" * 32
            calculated = password_hash(password, salt)
            if not row or not hmac.compare_digest(row["password"], calculated):
                raise Problem(401, "邮箱或密码不正确")
            token = secrets.token_urlsafe(36)
            db.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), row["id"], time.time()+28800))
            with self.login_lock:
                self.attempts.pop(key, None)
            return token

    def identity(self, token):
        if not token:
            raise Problem(401, "请先登录")
        with self.store.connect() as db:
            row = db.execute("SELECT u.id,u.name,u.email,u.role,u.specialty,u.timezone FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                             (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
            if not row:
                raise Problem(401, "登录已过期，请重新登录")
            return dict(row)

    def add_member(self, db, data, bootstrap=False):
        if db.execute("SELECT count(*) FROM users").fetchone()[0] >= 7:
            raise Problem(409, "此工作区最多支持 7 位成员")
        password = text(data.get("password"), "密码", 200)
        if len(password) < 10:
            raise Problem(400, "密码至少需要 10 个字符")
        email = text(data.get("email"), "邮箱", 150).lower()
        if "@" not in email or " " in email:
            raise Problem(400, "请填写有效邮箱")
        role = data.get("role", "member")
        if role not in ({"owner"} if bootstrap else {"admin", "member", "viewer"}):
            raise Problem(400, "角色不正确")
        salt = secrets.token_hex(16)
        member = {"id": uuid4().hex, "name": text(data.get("name"), "姓名", 40), "email": email, "role": role,
                  "specialty": text(data.get("specialty", "团队成员"), "职能", 60),
                  "timezone": text(data.get("timezone", "Asia/Shanghai"), "时区", 80)}
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(member["timezone"])
        except (KeyError, ValueError):
            raise Problem(400, "请填写 IANA 时区，如 Asia/Shanghai")
        try:
            db.execute("INSERT INTO users VALUES (:id,:name,:email,:role,:specialty,:timezone,:salt,:password)",
                       {**member, "salt": salt, "password": password_hash(password, salt)})
        except sqlite3.IntegrityError:
            raise Problem(409, "此邮箱已是团队成员")
        return member

    def state(self, user):
        with self.store.connect() as db:
            db.execute("BEGIN")
            studio = self.studio.state(db, user)
            self.dispatch.enrich(db, studio)
            return {"studio": studio, "me": user, "talents": talents.state(db, user),
                    "secretary": secretary.state(db, user), "discussions": discussion.state(db, user),
                    "direct": direct_chat.state(db,user), "members": self.store.members(db),
                    **{kind: self.store.records(db, kind) for kind in COLLECTIONS},
                    "activity": [dict(r) for r in db.execute("SELECT * FROM activity ORDER BY id DESC LIMIT 50")],
                    "quote": {"enabled": not self.studio._demo(db) and os.getenv("QWORK_ENABLE_QUOTE") == "1", "api": not self.studio._demo(db) and bool(os.getenv("QWORK_QUOTE_API")),
                              "description": "Quote · Lead + Specialist · 人工审批"}}

    def development(self):
        """Only read the fixed Quote repository; callers cannot supply paths or Git arguments."""
        def git(*args):
            result = subprocess.run(["git", "-C", str(QUOTE), *args], capture_output=True, text=True, timeout=5)
            if result.returncode:
                raise Problem(503, "无法读取本地 Quote 仓库状态")
            return result.stdout.strip()
        try:
            branch = git("branch", "--show-current") or "detached HEAD"
            changed = git("status", "--porcelain")
            history = git("log", "-8", "--format=%h%x1f%s%x1f%an%x1f%aI")
        except (OSError, subprocess.TimeoutExpired):
            raise Problem(503, "本机 Git 暂不可用")
        commits = []
        for line in history.splitlines():
            fields = line.split("\x1f")
            if len(fields) == 4:
                commits.append(dict(zip(["hash", "subject", "author", "date"], fields)))
        return {"repository": "Quote", "branch": branch,
                "changed_files": len(changed.splitlines()) if changed else 0, "commits": commits}

    def mutate(self, user, kind, data, key=None):
        if user["role"] == "viewer":
            raise Problem(403, "只读成员不能修改工作区")
        if kind not in COLLECTIONS - {"runs"}:
            raise Problem(404, "接口不存在")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = self.store.get(db, kind, key) if key else {}
            if old and data.get("_version") and data["_version"] != old.get("updated"):
                raise Problem(409, "内容已被其他成员更新。请关闭编辑窗口，刷新后重新编辑，以免覆盖他人的修改。")
            if kind == "updates" and old and old["author"] != user["id"]:
                raise Problem(403, "只能编辑自己的日报")
            if kind == "approvals" and old:
                raise Problem(400, "请使用审批操作")
            allowed = {
                "projects": {"title", "client", "market", "service", "status", "owner", "due", "budget", "description"},
                "tasks": {"title", "project", "assignee", "status", "priority", "due", "description"},
                "updates": {"done", "next", "blockers"},
                "docs": {"title", "category", "content", "project"},
                "approvals": {"title", "project", "amount", "description"},
                "meetings": {"title", "start", "duration", "url", "agenda", "participants", "notes", "project"},
                "links": {"title", "category", "url", "description", "project"},
                "metrics": {"title", "value", "unit", "category", "period", "source", "description"},
                "boards": {"title", "project"},
            }[kind]
            item = {**old, **{k: v for k, v in data.items() if k in allowed}}
            item.update(id=key or uuid4().hex, created=old.get("created", now()), updated=now())
            for field in allowed - {"budget", "amount", "duration", "value"}:
                if field in item:
                    item[field] = text(item[field], field, 20000 if field in {"content", "description", "done", "next", "blockers", "agenda", "notes"} else 500, required=False)
            if kind in {"projects", "tasks", "docs", "approvals", "meetings", "links", "metrics", "boards"}:
                item["title"] = text(item.get("title"), "标题", 160)
            if kind in {"projects", "tasks"}:
                statuses = {"projects": {"planning", "active", "review", "done"}, "tasks": {"todo", "progress", "review", "done"}}[kind]
                item.setdefault("status", "planning" if kind == "projects" else "todo")
                if item["status"] not in statuses:
                    raise Problem(400, "状态不正确")
                if item.get("due"):
                    try:
                        date.fromisoformat(item["due"])
                    except ValueError:
                        raise Problem(400, "日期格式不正确")
            if kind == "tasks":
                item.setdefault("priority", "normal")
                if item["priority"] not in {"high", "normal", "low"}:
                    raise Problem(400, "优先级不正确")
            for field in {"owner", "assignee"} & allowed:
                if item.get(field) and not db.execute("SELECT 1 FROM users WHERE id=?", (item[field],)).fetchone():
                    raise Problem(400, "负责人不存在")
            if item.get("project"):
                self.store.get(db, "projects", item["project"])
            for field in {"amount", "budget"} & allowed:
                value = item.get(field, 0)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100000000:
                    raise Problem(400, "金额必须是 0 到 100,000,000 之间的数字（美元）")
                item[field] = value
            if kind == "updates":
                item["done"] = text(item.get("done"), "今日进展", 20000)
                item.update(author=user["id"], day=old.get("day", datetime.now(timezone(timedelta(hours=8))).date().isoformat()))
            if kind == "docs":
                item.update(author=old.get("author", user["id"]))
                item.setdefault("category", "团队知识")
            if kind == "approvals":
                item.update(status="pending", author=user["id"])
            if kind in {"meetings", "links"}:
                if item.get("url"):
                    parsed = urlparse(item["url"])
                    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
                        raise Problem(400, "链接必须是有效的 http/https 地址，且不能包含账户凭据")
                elif kind == "links":
                    raise Problem(400, "请填写工具或仓库链接")
            if kind == "meetings":
                try:
                    start = datetime.fromisoformat(item.get("start", ""))
                    if start.tzinfo is None:
                        raise ValueError()
                except ValueError:
                    raise Problem(400, "会议开始时间必须包含时区")
                duration = item.get("duration", 30)
                if not isinstance(duration, int) or not 5 <= duration <= 480:
                    raise Problem(400, "会议时长应为 5–480 分钟")
                item["duration"] = duration
            if kind == "metrics":
                value = item.get("value", 0)
                if isinstance(value, bool) or not isinstance(value, (float, int)) or not -1e12 <= value <= 1e12:
                    raise Problem(400, "指标值需要是有效数字")
                item["value"] = value
            item.setdefault("author", user["id"])
            self.store.save(db, kind, item)
            self.store.log(db, user["id"], f"{'更新' if key else '创建'}了{ {'projects':'项目','tasks':'任务','updates':'日报','docs':'文档','approvals':'审批','meetings':'会议','links':'资源入口','metrics':'业务数据','boards':'白板'}[kind]}「{item.get('title', '异步日报')}」")
            return item

    def board(self, user, key, body=None):
        with self.store.connect() as db:
            if body is not None:
                if user["role"] == "viewer":
                    raise Problem(403, "只读成员不能编辑白板")
                db.execute("BEGIN IMMEDIATE")
            self.store.get(db, "boards", key)
            if body is not None:
                if body.get("action") == "undo":
                    row = db.execute("SELECT id FROM strokes WHERE board=? AND author=? ORDER BY created DESC LIMIT 1", (key, user["id"])).fetchone()
                    if row:
                        db.execute("DELETE FROM strokes WHERE id=?", (row["id"],))
                else:
                    stroke_id = text(body.get("id"), "笔画 ID", 100)
                    stroke = {"id": stroke_id, "author": user["id"], "color": body.get("color"), "tool": body.get("tool")}
                    if stroke["color"] not in {"#6258e8", "#253047", "#2b9b77", "#d08a31", "#d05d68"} or stroke["tool"] not in {"pen", "rect", "text"}:
                        raise Problem(400, "绘图工具或颜色不正确")
                    points = body.get("points")
                    if not isinstance(points, list) or not 1 <= len(points) <= 1500:
                        raise Problem(400, "笔画数据不正确")
                    for point in points:
                        if not isinstance(point, list) or len(point) != 2 or any(isinstance(n,bool) or not isinstance(n,(int,float)) or not 0 <= n <= 2000 for n in point):
                            raise Problem(400, "白板坐标不正确")
                    stroke["points"] = points
                    if stroke["tool"] == "text":
                        stroke["text"] = text(body.get("text"), "白板文字", 200)
                    if db.execute("SELECT count(*) FROM strokes WHERE board=?", (key,)).fetchone()[0] >= 2000:
                        raise Problem(409, "此白板已达 2000 笔上限，请新建白板")
                    db.execute("INSERT OR IGNORE INTO strokes(id,board,author,data) VALUES (?,?,?,?)", (stroke_id, key, user["id"], json.dumps(stroke)))
            return {"strokes": [json.loads(r[0]) for r in db.execute("SELECT data FROM strokes WHERE board=? ORDER BY created", (key,))]}

    def decide(self, user, key, body):
        if user["role"] not in {"owner", "admin"}:
            raise Problem(403, "仅负责人和管理员可以审批")
        decision = body.get("decision")
        if decision not in {"approved", "rejected"}:
            raise Problem(400, "请选择通过或退回")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            item = self.store.get(db, "approvals", key)
            if item["status"] != "pending":
                raise Problem(409, "此申请已处理")
            item.update(status=decision, reviewer=user["id"], reviewed=now(), note=text(body.get("note", ""), "意见", 2000, False))
            self.store.save(db, "approvals", item)
            self.store.log(db, user["id"], f"{'通过' if decision == 'approved' else '退回'}了审批「{item['title']}」")
            return item

    def require_real_workspace(self):
        with self.store.connect() as db:
            if self.studio._demo(db):
                raise Problem(403, "演示工作区不能接入真实 Quote 服务")

    def run(self, user, body, key=None):
        self.require_real_workspace()
        if user["role"] == "viewer":
            raise Problem(403, "只读成员不能运行 AI")
        if body.get("scope", "team") != "team" or "room" in body:
            raise Problem(400, "审批任务属于全员共享区域，私有内容请在 AI 会话中处理")
        if os.getenv("QWORK_ENABLE_QUOTE") != "1":
            raise Problem(503, "Quote 尚未启用。请配置 Python 3.11、PostgreSQL、Redis 和模型密钥后，以 QWORK_ENABLE_QUOTE=1 启动。")
        if key and user["role"] not in {"owner", "admin"}:
            raise Problem(403, "仅负责人和管理员可以审批 AI 执行")
        python = os.getenv("QWORK_QUOTE_PYTHON", sys.executable)
        try:
            check = subprocess.run([python, "-c", "import sys; assert sys.version_info >= (3,11); import asyncpg, redis"], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            raise Problem(503, "Quote 的 Python 环境不可用，请检查 QWORK_QUOTE_PYTHON")
        if check.returncode:
            raise Problem(503, "Quote 需要 Python 3.11+ 及 asyncpg、redis；请先安装 Quote/engine")
        if not self.jobs.acquire(blocking=False):
            raise Problem(409, "已有 2 个 AI 执行正在运行，请稍后再试")
        try:
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if key:
                    run = self.store.get(db, "runs", key)
                    if run["status"] != "AWAITING_APPROVAL" or not run.get("team_id"):
                        raise Problem(409, "此执行当前无需审批")
                    decision = body.get("decision")
                    if decision not in {"approve", "reject"}:
                        raise Problem(400, "审批决定不正确")
                    args = ["approve", "--team-id", run["team_id"], "--decision", decision,
                            "--tenant-id", os.getenv("QWORK_QUOTE_TENANT", "default"), "--goal=" + run["goal"]]
                else:
                    goal = text(body.get("goal"), "AI 任务目标", 12000)
                    project = text(body.get("project", ""), "项目", 100, False)
                    if project:
                        self.store.get(db, "projects", project)
                    run = {"id": uuid4().hex, "goal": goal, "project": project, "author": user["id"], "created": now()}
                    run["thread_id"] = "qwork_" + run["id"]
                    args = ["run", "--thread-id", run["thread_id"], "--tenant-id", os.getenv("QWORK_QUOTE_TENANT", "default"),
                            "--goal=" + goal, "--name", "QWork / " + goal[:60], "--require-approval", "--max-tokens", "50000", "--max-tasks", "8"]
                run.update(status="RUNNING", updated=now(), error=None)
                self.store.save(db, "runs", run)
                self.store.log(db, user["id"], "向 Quote 提交了 AI 执行" if not key else "处理了 Quote AI 审批")
            command = [python, str(QUOTE / "engine/main.py"), "team", *args, "--actor-role", user["role"], "--team-planner", "llm", "--agent-executor", "process"]
            try:
                threading.Thread(target=self._execute, args=(dict(run), command), daemon=True).start()
            except RuntimeError:
                run.update(status="AWAITING_APPROVAL" if key else "FAILED", updated=now(), error="无法启动执行线程，请稍后重试。")
                with self.store.connect() as db:
                    self.store.save(db, "runs", run)
                raise Problem(503, run["error"])
            return run
        except Exception:
            self.jobs.release()
            raise

    def _execute(self, run, command):
        try:
            env = {k: v for k, v in os.environ.items() if not k.startswith("QWORK_")}
            # QWork approvals stay in the workspace, even with a Quote demo chat configured.
            env["FEISHU_TEST_CHAT_ID"] = ""
            proc = subprocess.run(command, cwd=str(QUOTE), capture_output=True, text=True, timeout=1800, env=env)
            try:
                result = json.loads(proc.stdout)
            except (ValueError, TypeError):
                result = None
            if isinstance(result, dict) and result.get("team_id") and result.get("status"):
                run.update(result=result, team_id=result["team_id"], status=result["status"], error=None)
            else:
                run.update(status="FAILED", error="Quote 未返回有效执行结果。请检查 Quote 的数据库、Redis、模型配置及服务日志；可按 thread_id 在 Quote 中排查。")
        except subprocess.TimeoutExpired:
            run.update(status="INTERRUPTED", error="执行超过 30 分钟，工作区已停止等待。请在 Quote 中检查此 thread_id，避免重复执行。")
        except Exception:
            run.update(status="FAILED", error="Quote 启动失败，请检查服务端运行环境。")
        finally:
            run["updated"] = now()
            try:
                with self.store.connect() as db:
                    self.store.save(db, "runs", run)
                    self.store.log(db, run["author"], "Quote 执行状态：" + run["status"])
            finally:
                self.jobs.release()

    def sync_run(self, user, key, body):
        self.require_real_workspace()
        if user["role"] not in {"owner", "admin"}:
            raise Problem(403, "仅管理员可以关联 Quote 执行")
        api = os.getenv("QWORK_QUOTE_API", "").rstrip("/")
        token = os.getenv("QWORK_QUOTE_TOKEN", "")
        if not api or not token:
            raise Problem(503, "请设置 QWORK_QUOTE_API 和 QWORK_QUOTE_TOKEN，连接 Quote 控制台 API")
        with self.store.connect() as db:
            item = self.store.get(db, "runs", key)
            team_id = text(body.get("team_id", item.get("team_id", "")), "Quote team_id", 150)
            if not all(c.isalnum() or c in "_-" for c in team_id):
                raise Problem(400, "team_id 格式不正确")
            from urllib.parse import urlencode
            url = api + "/api/teams/" + team_id + "?" + urlencode({"tenant_id": os.getenv("QWORK_QUOTE_TENANT", "default")})
            try:
                headers = {"Authorization": "Bearer " + token}
                if os.getenv("QWORK_QUOTE_INTERNAL_TOKEN"):
                    headers["X-Internal-Token"] = os.environ["QWORK_QUOTE_INTERNAL_TOKEN"]
                with build_opener(NoRedirect).open(Request(url, headers=headers), timeout=15) as response:
                    remote = json.loads(response.read(2000000))
            except Exception:
                raise Problem(502, "无法读取 Quote 执行，请检查 API、租户和令牌")
            db.execute("BEGIN IMMEDIATE")
            latest = self.store.get(db, "runs", key)
            if latest.get("updated") != item.get("updated"):
                raise Problem(409, "执行状态已更新，请刷新后重试")
            team = remote.get("team", {})
            if (team.get("thread_id") != item["thread_id"] or team.get("team_id") != team_id
                    or team.get("tenant_id") != os.getenv("QWORK_QUOTE_TENANT", "default")):
                raise Problem(409, "此 Quote 执行不属于该工作区任务")
            if item["status"] == "RUNNING":
                raise Problem(409, "执行仍在运行，请等待后再同步")
            item.update(team_id=team_id, result=remote, status=remote["team"]["status"], updated=now(), error=None)
            self.store.save(db, "runs", item)
            return item


class Handler(BaseHTTPRequestHandler):
    server_version = "QWork/2.0"

    @property
    def session_name(self):
        # A browser shares its cookie jar across ports on the same host.
        return f"qwork_session_{self.server.server_port}"

    def log_message(self, fmt, *args):
        # Do not log query strings, bodies or session tokens.
        sys.stderr.write(f"{self.command} {urlparse(self.path).path} {args[1] if len(args)>1 else ''}\n")

    def send(self, status, payload, cookie=None, mime="application/json; charset=utf-8"):
        body = json.dumps(payload, ensure_ascii=False).encode() if isinstance(payload, (dict, list)) else payload
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if cookie is not None:
            self.send_header("Set-Cookie", self.session_name + "=" + cookie + "; HttpOnly; SameSite=Strict; Path=/; Max-Age=" + ("28800" if cookie else "0") + ("; Secure" if os.getenv("QWORK_SECURE_COOKIE") == "1" else ""))
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        path = urlparse(self.path).path
        assets = {"/", "/app.js", "/office.js", "/studio.js", "/dispatch.js", "/style.css",
                  "/talent.js", "/talent.css", "/companies.js", "/secretary.js", "/secretary.css", "/discussion.js",
                  "/chat.js", "/chat.css"}
        if self.command == "GET" and path in assets:
            name = "index.html" if path == "/" else path[1:]
            mime = {"js":"text/javascript","css":"text/css","html":"text/html"}[name.split(".")[-1]]
            return self.send(200, (ROOT / "static" / name).read_bytes(), mime=mime+"; charset=utf-8")
        app = self.server.app
        if self.command == "GET" and path == "/api/bootstrap":
            return self.send(200, app.public())
        body = {}
        if self.command in {"POST", "PATCH"}:
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                raise Problem(403, "请求来源不正确")
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Problem(415, "需要 application/json")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 100000:
                    raise Problem(413, "请求体太大或为空")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError()
            except (ValueError, UnicodeDecodeError):
                raise Problem(400, "JSON 格式不正确")
        if self.command == "POST" and path in {"/api/login", "/api/setup"}:
            token = app.login(body, path == "/api/setup", self.client_address[0])
            return self.send(200, {"ok": True}, cookie=token)
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except Exception:
            raise Problem(401, "请先登录")
        token = cookies[self.session_name].value if self.session_name in cookies else ""
        actor = app.identity(token)
        root = app
        if self.command == "POST" and path == "/api/logout":
            with app.store.connect() as db:
                db.execute("DELETE FROM sessions WHERE token=?", (hashlib.sha256(token.encode()).hexdigest(),))
            return self.send(200, {"ok": True}, cookie="")
        cid = self.headers.get("X-QWork-Company", "main")
        app, user = companies.resolve(root, actor, cid)
        if self.headers.get("X-QWork-Member", user["id"]) != user["id"]:
            raise Problem(401, "登录身份已变更，请重新打开工作区")
        if self.command == "GET" and path == "/api/state":
            state = app.state(user)
            state["company"] = companies.state(root, actor, cid)
            state["studio"]["canConfigure"] = not state["studio"]["demo"] and admin_models.available(self,user,app)
            state["company"]["canLinkDeepSeek"] = app is root and state["studio"]["canConfigure"]
            return self.send(200, state)
        parts = path.strip("/").split("/")
        if app is not root and parts[:2] in (["api","runs"], ["api","members"], ["api","development"]):
            raise Problem(403, "独立公司不继承主工作区的凭据、仓库或账号管理权限")
        if self.command == "GET" and path == "/api/development":
            return self.send(200, app.development())
        if self.command in {"GET","POST"} and len(parts)==4 and parts[:3]==["api","admin","models"]:
            return self.send(200, admin_models.request(self,app,user,parts[3],body))
        if self.command == "POST" and len(parts) == 3 and parts[0] == "api":
            namespace, action = parts[1:]
            if namespace == "companies":
                if action == "create" and body.get("useOwnerDeepSeek") is True and (
                        app is not root or not admin_models.available(self,user,app)
                        or self.headers.get("X-QWork-Member") != user["id"]
                        or self.headers.get("Origin") != "http://" + self.headers.get("Host")):
                    raise Problem(403, "仅主工作区负责人可在本机授权，请刷新页面后重试")
                return self.send(200, companies.request(root, actor, cid, action, body))
            if namespace == "talents":
                with app.store.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    value = talents.request(db, user, action, body)
                return self.send(200, value)
            if namespace in ("secretary","discussion","direct"):
                module = {"secretary":secretary,"discussion":discussion,"direct":direct_chat}[namespace]
                with app.studio.configuration():
                    return self.send(200, module.request(app, user, action, body))
        if self.command == "POST" and parts[:2] == ["api", "dispatch"]:
            return self.send(200, app.dispatch.request(user, parts[2:], body))
        if self.command == "POST" and parts[:2] == ["api", "studio"]:
            return self.send(200, app.studio.request(user, parts[2:], body))
        if len(parts) == 4 and parts[:2] == ["api", "boards"] and parts[3] == "strokes" and self.command in {"GET", "POST"}:
            return self.send(200, app.board(user, parts[2], body if self.command == "POST" else None))
        if len(parts) == 2 and parts == ["api", "members"] and self.command == "POST":
            if user["role"] not in {"owner", "admin"}:
                raise Problem(403, "仅管理员可以添加成员")
            with app.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                member = app.add_member(db, body)
                app.store.log(db, user["id"], "添加了团队成员「" + member["name"] + "」")
            return self.send(201, member)
        if len(parts) in {2, 3} and parts[0] == "api" and parts[1] in COLLECTIONS - {"runs"}:
            if self.command == ("PATCH" if len(parts) == 3 else "POST"):
                return self.send(200 if len(parts)==3 else 201, app.mutate(user, parts[1], body, parts[2] if len(parts)==3 else None))
        if len(parts) == 4 and parts[:2] == ["api", "approvals"] and parts[3] == "decide" and self.command == "POST":
            return self.send(200, app.decide(user, parts[2], body))
        if self.command == "POST" and path == "/api/runs":
            return self.send(202, app.run(user, body))
        if len(parts) == 4 and parts[:2] == ["api", "runs"] and self.command == "POST":
            if parts[3] == "decide":
                return self.send(202, app.run(user, body, parts[2]))
            if parts[3] == "sync":
                return self.send(200, app.sync_run(user, parts[2], body))
        raise Problem(404, "接口不存在")

    def dispatch(self):
        try:
            self.handle_request()
        except Problem as exc:
            self.send(exc.status, {"error": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            sys.stderr.write("Request failed: " + type(exc).__name__ + "\n")
            self.send(500, {"error": "服务器暂时无法完成请求"})

    do_GET = dispatch
    do_POST = dispatch
    do_PATCH = dispatch


def seed_demo(app):
    """Explicit demo fixture. Never mixes example data into an existing workspace."""
    if not app.public()["setup"]:
        raise SystemExit("演示数据只允许写入空工作区，请使用独立的 --db 路径。")
    app.login({"name": "林舟", "email": "demo@qwork.local", "password": "Qwork-demo-2026", "specialty": "创始人 · 产品与客户"}, True)
    with app.store.connect() as db:
        for name, email, specialty, tz in [("陈屿", "chen", "AI 工程", "Asia/Shanghai"), ("苏禾", "su", "产品设计", "Asia/Shanghai"), ("许言", "xu", "海外增长", "Europe/London"), ("周宁", "zhou", "全栈开发", "Asia/Bangkok"), ("安可", "an", "客户成功", "America/Los_Angeles")]:
            app.add_member(db, {"name": name, "email": email+"@qwork.local", "password": secrets.token_urlsafe(24), "specialty": specialty, "timezone": tz})
        members = app.store.members(db)
    user = members[0]
    app.studio.seed(members)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    due = lambda days: (today + timedelta(days=days)).isoformat()
    projects = []
    for title, client, market, service, days, budget, owner, desc in [
        ("搭建团队的 AI 自动化工作流", "产品与研发", "全球", "内部研发", 5, 500, 1, "梳理团队重复工作，完成知识库检索、周报汇总和人工审批工作流。"),
        ("验证第一条海外获客路径", "市场与增长", "英国 · 欧洲", "增长实验", 9, 300, 3, "共同完成市场调研、英文内容试验与线索跟进流程，沉淀每周数据和复盘。"),
        ("让远程协作更有秩序", "团队运营", "远程", "日常办公", 14, 100, 0, "明确会议节奏、代码协作规范、日报和文档管理习惯，建立小团队共识。")]:
        projects.append(app.mutate(user, "projects", {"title": title, "client": client, "market": market, "service": service, "due": due(days), "budget": budget, "owner": members[owner]["id"], "description": desc, "status": "active"}))
    fixtures = [("整理团队知识库结构",0,1,"done","normal",-1), ("完成日报汇总工作流",0,4,"progress","high",1), ("评审 AI 助手的交互方案",0,2,"review","high",0), ("输出首批英文内容选题",1,3,"progress","normal",2), ("整理潜在客户画像",1,5,"todo","normal",3), ("制定代码评审与分支规范",2,4,"todo","high",4), ("对齐本周研发目标与验收标准",0,0,"todo","high",0), ("整理团队例会纪要模板",2,5,"todo","low",5)]
    for title, p, member, status, priority, days in fixtures:
        app.mutate(user, "tasks", {"title": title, "project": projects[p]["id"], "assignee": members[member]["id"], "status": status, "priority": priority, "due": due(days), "description": "演示任务。请按团队实际目标补充验收标准。"})
    app.mutate(members[1], "updates", {"done": "完成客服知识库结构设计，首批 48 条 FAQ 已整理。", "next": "与开发对齐订单查询工具，补齐异常场景。", "blockers": "需要客户提供 Shopify 测试商店权限。"})
    app.mutate(members[3], "updates", {"done": "完成英国市场竞品扫描和首批 12 个选题。", "next": "验证 LinkedIn 内容节奏，准备客户评审。", "blockers": ""})
    app.mutate(user, "docs", {"title": "客户交付手册", "category": "团队 SOP", "content": "# 客户项目交付流程\n\n1. Discovery：明确业务目标与验收标准。\n2. Prototype：用最小工作流验证价值。\n3. Build：任务拆解、实现和内部评审。\n4. Launch：人工审批后交付，记录回滚方案。\n5. Review：复盘效果与模型成本。\n\n## 约定\n\n对外发布和额外付费必须先提交审批；每日用异步日报同步进展与阻塞。"})
    app.mutate(user, "docs", {"title": "AI 客服 · 验收清单", "category": "项目文档", "project": projects[0]["id"], "content": "# 验收清单\n\n- 知识库回答可追溯来源\n- 敏感问题转人工\n- 订单查询只允许当前客户数据\n- 英文和西班牙文回归测试\n- 记录 Token 使用与单次会话成本"})
    app.mutate(members[3], "approvals", {"title": "Orbit 首批英文内容发布", "project": projects[1]["id"], "amount": 0, "description": "请审核首批 LinkedIn 内容的品牌语调和产品承诺，审批通过后由增长负责人安排发布。"})
    app.mutate(members[1], "approvals", {"title": "客服评测模型预算", "project": projects[0]["id"], "amount": 60, "description": "申请 60 美元模型预算，用于多语言客服质量评测。"})
    app.mutate(user, "meetings", {"title": "团队计划会 · 对齐目标与阻塞", "start": today.isoformat()+"T18:00:00+08:00", "duration": 30, "participants": "全体成员", "agenda": "1. 每人同步本周目标\n2. 讨论当前阻塞与资源需要\n3. 确认负责人和截止时间", "url": "", "notes": "", "project": projects[2]["id"]})
    app.mutate(user, "meetings", {"title": "AI 工作流设计讨论", "start": due(1)+"T16:00:00+08:00", "duration": 45, "participants": "产品与研发", "agenda": "用共享白板梳理日报汇总流程和人工审批节点。", "url": "", "notes": "", "project": projects[0]["id"]})
    board = app.mutate(user, "boards", {"title": "团队工作流 · 讨论白板", "project": projects[0]["id"]})
    for label, x in [("收集目标",100),("AI 执行",450),("人工评审",800)]:
        app.board(user, board["id"], {"id": uuid4().hex, "tool": "rect", "color": "#6258e8", "points": [[x,220],[x+230,340]]})
        app.board(user, board["id"], {"id": uuid4().hex, "tool": "text", "color": "#253047", "points": [[x+55,285]], "text": label})
    for title, category, url, desc in [("GitHub · 仓库入口示例", "代码仓库", "https://github.com", "演示入口。请编辑为团队的真实仓库地址，并在知识库记录分支和代码评审规范。"), ("ChatGPT · 创作与研究", "文本与研究", "https://chatgpt.com", "演示工具入口。请按团队实际工具清单替换；不共享个人账号或 API 密钥。"), ("Google AI Studio · 实验入口", "开发助手", "https://aistudio.google.com", "演示工具入口。用于记录团队常用 AI 实验工具，实际访问与计费由原服务提供。")]:
        app.mutate(user, "links", {"title": title, "category": category, "url": url, "description": desc})
    for title, value, unit, category in [("本周新增线索",12,"条","增长"),("本月工具预算",300,"USD","成本"),("待验证自动化流程",4,"个","研发")]:
        app.mutate(user, "metrics", {"title": title, "value": value, "unit": unit, "category": category, "period": "演示周期", "source": "示例数据，请替换为真实业务记录", "description": "仅用于演示业务台账。"})


def seed_company_demo(app):
    """Available only during explicit setup of a new local demonstration DB."""
    with app.store.connect() as db:
        if not app.studio._demo(db):
            raise Problem(403,"只允许在演示工作区生成示例")
        owner=app.store.members(db)[0]
        staff=[talents.request(db,owner,"hire",{"template":key,"name":name,"term":"long","scope":"team"})
               for key,name in (("copy","Mia · 营销文案"),("market","Nova · 市场研究"))]
    today=datetime.now(secretary._zone(owner)).date().isoformat()
    secretary.request(app,owner,"plan",dict(day=today,requestId=uuid4().hex,
        list="我来整理本周目标\n@许言 汇总英国市场线索\n下午三点开新产品评审会"))
    secretary.request(app,owner,"draft",dict(day=today,time="11:00",kind="race",talent=staff[0]["id"],
        opponent=staff[1]["id"],goal="为 AI 客服网站拟一版英文首屏文案",acceptance="说明受众，包含标题、价值主张和一个试用入口，不编造数据。"))


def main():
    parser = argparse.ArgumentParser(description="QWork remote team workspace")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18780)
    parser.add_argument("--db", default=str(ROOT / ".data/workspace.db"))
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    # Binding must precede crash recovery. A duplicate launch must not invalidate live jobs.
    with ThreadingHTTPServer((args.host, args.port), Handler) as httpd:
        httpd.app = App(args.db)
        if __package__:
            from . import model_config
        else:
            import model_config
        if not args.demo and Path(args.db).resolve() == model_config.DEFAULT_DB:
            httpd.app.profile_path = model_config.PROFILE
            httpd.app.studio.profile = model_config.load
        if args.demo:
            seed_demo(httpd.app)
            seed_company_demo(httpd.app)
            print("演示账户: demo@qwork.local / Qwork-demo-2026（仅演示数据库）", flush=True)
        companies.start(httpd.app)
        httpd.app.dispatch.start()
        print(f"QWork ready: http://{args.host}:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            httpd.app.dispatch.stop.set()
            companies.stop(httpd.app)


if __name__ == "__main__":
    main()
