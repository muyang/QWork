"""Account directory and isolated local companies for one QWork server.

Only the original database authenticates sessions. A second company has its own
database, local member IDs and roles. The account directory is never exposed in
company state. Invitations are local records, not outgoing email.
"""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
from pathlib import Path
from uuid import uuid4

if __package__:
    from .common import Problem, text
    from . import model_config
else:
    from common import Problem, text
    import model_config


MAIN = "main"
_DEFAULT_NAME = "AI 出海协作空间"
_lock = threading.RLock()


class _Directory:
    def __init__(self, root):
        self.apps = {}
        self.stopping = threading.Event()
        self.worker = None
        path = Path(root.store.path).resolve()
        self.folder = path.with_name(path.name + ".companies")
        with root.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS companies(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS company_members(
                    company TEXT NOT NULL REFERENCES companies(id),
                    account TEXT NOT NULL REFERENCES users(id),
                    member TEXT UNIQUE NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('owner','admin','member','viewer')),
                    accepted INTEGER NOT NULL CHECK(accepted IN (0,1)),
                    PRIMARY KEY(company,account));
                CREATE INDEX IF NOT EXISTS company_accounts ON company_members(account);
                CREATE TABLE IF NOT EXISTS company_deepseek_grants(
                    company TEXT PRIMARY KEY REFERENCES companies(id),
                    account TEXT NOT NULL REFERENCES users(id),
                    member TEXT NOT NULL REFERENCES company_members(member));
            """)
            db.execute("INSERT OR IGNORE INTO companies VALUES(?,?)", (MAIN, _DEFAULT_NAME))

    def app(self, root, cid, create=False):
        """Only call under _lock, after authorization against the directory."""
        if not re.fullmatch("[a-f0-9]{32}", cid):
            raise Problem(404, "未找到该公司")
        if cid in self.apps:
            return self.apps[cid]
        file = self.folder / (cid + ".db")
        if self.folder.is_symlink() or file.is_symlink():
            raise Problem(503, "公司数据库路径无效")
        if create:
            self.folder.mkdir(mode=0o700, exist_ok=True)
            file.touch(mode=0o600, exist_ok=False)
        elif not file.is_file():
            raise Problem(503, "无法打开公司数据库，请核对备份")
        child = type(root)(file)
        child.company_id = cid
        # Share only the concurrency ceiling. In particular do not copy the
        # root profile, credential file, SSH identity or login session state.
        child.jobs = child.studio.jobs = root.jobs
        child.studio.isolated = True
        if getattr(root, "profile_path", None) is not None:
            path = model_config.company_path(root.profile_path, cid)
            child.profile_path = path
            child.studio.profile = lambda: model_config.company_values(path)
            child.studio.company_apis = True
        with child.store.connect() as db:
            if create:
                db.executemany("INSERT INTO ai_settings(key,value) VALUES(?,?)",
                               [("company",cid), ("demo","isolated")])
            settings = dict(db.execute("SELECT key,value FROM ai_settings"))
            if settings.get("company") != cid or settings.get("demo") != "isolated":
                raise Problem(503, "公司数据库标识不匹配，已停止访问")
        if not create:
            with root.store.connect() as db:
                grant = db.execute("SELECT account,member FROM company_deepseek_grants WHERE company=?",
                                   (cid,)).fetchone()
            if bool(grant) != ("deepseek_owner" in settings) or (
                    grant and grant["member"] != settings["deepseek_owner"]):
                raise Problem(503, "公司授权记录不匹配，请核对主库和公司备份")
            if grant:
                _bind_deepseek(root, child, cid, grant["account"], grant["member"])
            self.apps[cid] = child
        return child

    def schedule(self):
        # The per-company queues share one worker and the root concurrency ceiling.
        while not self.stopping.is_set():
            with _lock:
                children = tuple(self.apps.values())
            busy = False
            for child in children:
                if self.stopping.is_set():
                    return
                try:
                    if child.dispatch.run_once():
                        busy = True
                except (sqlite3.Error, OSError):
                    logging.warning("独立公司任务队列暂不可用")
            if not busy:
                self.stopping.wait(1.5)


def _bind_deepseek(root, child, cid, account, member):
    """Bind identities, never a key. Recheck the host even for unattended jobs."""
    def granted_profile():
        if not child.studio.company_apis:
            return {}
        with root.store.connect() as db:
            allowed = db.execute("""
                SELECT 1 FROM company_deepseek_grants g
                JOIN company_members m ON m.company=g.company AND m.account=g.account AND m.member=g.member
                JOIN users u ON u.id=g.account
                WHERE g.company=? AND g.account=? AND g.member=? AND m.accepted=1
                  AND m.role='owner' AND u.role='owner'
                  AND NOT EXISTS (SELECT 1 FROM ai_policy WHERE id='deepseek' AND enabled=0)
                """, (cid, account, member)).fetchone()
            if not allowed or root.studio._demo(db):
                return {}
        values = root.studio.profile()
        fields = ("QWORK_DEEPSEEK_KEY", "QWORK_DEEPSEEK_MODEL", "QWORK_DEEPSEEK_BASE_URL")
        return {k:values[k] for k in fields if k in values}

    child.studio.linked_owner = member
    child.studio.profile = granted_profile


def _directory(root):
    with _lock:
        if not hasattr(root, "_companies"):
            root._companies = _Directory(root)
        return root._companies


def _missing():
    # An invite without acceptance has no effect on authorization. Do not
    # disclose whether the requested company exists to a non-member.
    raise Problem(404, "未加入该公司，请切回主工作区")


def resolve(root, actor, cid=MAIN):
    """Resolve one already authenticated account to a company-specific actor."""
    if cid == MAIN:
        return root, actor
    if not isinstance(cid, str) or not re.fullmatch("[a-f0-9]{32}", cid):
        _missing()
    directory = _directory(root)
    with root.store.connect() as db:
        if root.studio._demo(db):
            _missing()
        row = db.execute("""SELECT member,role FROM company_members
                            WHERE company=? AND account=? AND accepted=1""",
                         (cid, actor["id"])).fetchone()
        if not row:
            _missing()
    with _lock:
        app = directory.app(root, cid)
    with app.store.connect() as db:
        user = db.execute("""SELECT id,name,email,role,specialty,timezone FROM users
                             WHERE id=? AND role=?""", (row["member"],row["role"])).fetchone()
        if not user:
            _missing()
    return app, dict(user)


def state(root, actor, cid=MAIN):
    _directory(root)
    with root.store.connect() as db:
        db.execute("BEGIN")
        enabled = not root.studio._demo(db)
        main_name = db.execute("SELECT name FROM companies WHERE id=?", (MAIN,)).fetchone()[0]
        items = [{"id":MAIN, "name":main_name, "role":actor["role"]}]
        invitations = []
        if enabled:
            for row in db.execute("""SELECT c.id,c.name,m.role,m.accepted FROM companies c
                           JOIN company_members m ON c.id=m.company
                           WHERE m.account=? ORDER BY c.rowid""", (actor["id"],)):
                target = items if row["accepted"] else invitations
                target.append({"id":row["id"],"name":row["name"],"role":row["role"]})
        chosen = next((i for i in items if i["id"] == cid), None)
        if not chosen:
            _missing()
        return {**chosen, "items":items, "invitations":invitations,
                "enabled":enabled, "isolated":cid != MAIN}


def _join(db, child, actor, member, role):
    # Use the same transaction for the directory and the member projection.
    # The local login verifier cannot match any password. No actual email or
    # password hash is copied, even when the founding member owns both companies.
    db.execute("ATTACH DATABASE ? AS tenant", (child.store.path,))
    if db.execute("SELECT count(*) FROM tenant.users").fetchone()[0] >= 7:
        raise Problem(409, "该公司已达到 7 人上限")
    db.execute("""INSERT INTO tenant.users(id,name,email,role,specialty,timezone,salt,password)
                  VALUES (?,?,?,?,?,?,?,?)""",
               (member,actor["name"],member+"@company.invalid",role,"团队成员",
                actor["timezone"],"00"*16,"!disabled"))


def request(root, actor, cid, action, body):
    """Perform a directory mutation. The requesting account comes from the root session."""
    directory = _directory(root)
    _, user = resolve(root, actor, cid)
    uid = actor["id"]
    with _lock, root.store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if root.studio._demo(db):
            raise Problem(403, "公开演示环境不支持公司管理")
        if action in ("create","rename"):
            name = text(body.get("name"), "公司名称", 60)
            if not name.isprintable():
                raise Problem(400, "公司名称不可包含控制字符")
            if action == "rename":
                if user["role"] != "owner":
                    raise Problem(403, "仅公司负责人可修改公司名称")
                db.execute("UPDATE companies SET name=? WHERE id=?", (name,cid))
            else:
                link = body.get("useOwnerDeepSeek", False)
                if type(link) is not bool:
                    raise Problem(400, "请选择是否授权使用 DeepSeek")
                if link and (cid != MAIN or not getattr(root, "profile_path", None)
                             or actor["role"] != "owner" or not db.execute(
                                 "SELECT 1 FROM users WHERE id=? AND role='owner'", (uid,)).fetchone()):
                    raise Problem(403, "仅主工作区负责人可在正式版创建本人专用的 DeepSeek 授权")
                cid, member = uuid4().hex, uuid4().hex
                child = directory.app(root,cid,create=True)
                db.execute("INSERT INTO companies VALUES (?,?)", (cid,name))
                db.execute("INSERT INTO company_members VALUES (?,?,?,'owner',1)", (cid,uid,member))
                _join(db, child, actor, member, "owner")
                if link:
                    db.execute("INSERT INTO company_deepseek_grants VALUES (?,?,?)", (cid,uid,member))
                    db.execute("INSERT INTO tenant.ai_settings VALUES ('deepseek_owner',?)", (member,))
                    _bind_deepseek(root, child, cid, uid, member)
                db.commit()
                directory.apps[cid] = child
        elif action == "invite":
            if cid == MAIN:
                raise Problem(400, "请在主工作区的团队空间添加新账号")
            if user["role"] not in ("owner","admin"):
                raise Problem(403, "仅负责人和管理员可邀请成员")
            email = text(body.get("email"), "账号邮箱", 150).lower()
            role = body.get("role", "member")
            if role not in ("member","viewer","admin"):
                raise Problem(400, "请选择成员、只读成员或管理员")
            target = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if not target:
                raise Problem(404, "请邀请主工作区已有账号")
            if db.execute("SELECT 1 FROM company_members WHERE company=? AND account=?",
                          (cid,target["id"])).fetchone():
                raise Problem(409, "成员已加入或已有待处理邀请")
            db.execute("INSERT INTO company_members VALUES (?,?,?,?,0)",
                       (cid,target["id"],uuid4().hex,role))
        elif action in ("accept","decline"):
            cid = text(body.get("id"), "公司编号", 32)
            row = db.execute("""SELECT member,role FROM company_members
                                 WHERE company=? AND account=? AND accepted=0""", (cid,uid)).fetchone()
            if not row:
                raise Problem(404, "未找到待处理的邀请")
            if action == "accept":
                _join(db, directory.app(root,cid), actor, row["member"], row["role"])
                db.execute("UPDATE company_members SET accepted=1 WHERE company=? AND account=?", (cid,uid))
            else:
                db.execute("DELETE FROM company_members WHERE company=? AND account=?", (cid,uid))
        else:
            raise Problem(404, "公司管理接口不存在")
    return {"ok":True,"id":cid}


def start(root):
    """Called after the host has bound its port. Recover only registered companies."""
    directory = _directory(root)
    with _lock, root.store.connect() as db:
        if root.studio._demo(db) or (directory.worker and directory.worker.is_alive()):
            return
        for row in db.execute("SELECT id FROM companies WHERE id<>?",(MAIN,)):
            try:
                directory.app(root, row["id"])
            except (Problem, sqlite3.Error, OSError):
                logging.warning("独立公司数据库不可用，已跳过该队列")
        directory.stopping.clear()
        directory.worker = threading.Thread(target=directory.schedule,name="qwork-companies",daemon=True)
        directory.worker.start()


def stop(root):
    directory = getattr(root,"_companies",None)
    if directory and directory.worker:
        directory.stopping.set()
        directory.worker.join(timeout=2)
