"""Personal delivery threads. Each approved draft uses its existing private room."""
from __future__ import annotations

from datetime import datetime
import json
from uuid import uuid4

if __package__:
    from . import secretary, talents
    from .common import Problem, now, text
    from .dispatch import fingerprint
else:
    import secretary, talents
    from common import Problem, now, text
    from dispatch import fingerprint


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS direct_rooms(
            author TEXT NOT NULL REFERENCES users(id),
            talent TEXT NOT NULL, template TEXT NOT NULL,
            project TEXT NOT NULL, name TEXT NOT NULL,
            room TEXT UNIQUE NOT NULL REFERENCES ai_rooms(id),
            CHECK ((talent='') != (template='')),
            PRIMARY KEY(author,talent,template,project));
        CREATE TABLE IF NOT EXISTS direct_requests(
            author TEXT NOT NULL REFERENCES users(id), nonce TEXT NOT NULL,
            payload TEXT NOT NULL, item TEXT UNIQUE NOT NULL REFERENCES sec_items(id),
            PRIMARY KEY(author,nonce));
    """)


def state(db, user):
    """Keep historical mappings visible even if a contract has ended."""
    rooms=[]
    for row in db.execute("""
        SELECT d.room,d.talent,d.template,d.project,d.name,t.data AS employee,p.data AS projectData,
               (SELECT count(*) FROM ai_talent_jobs j
                WHERE j.talent=d.talent AND j.status='reserved') AS reserved
        FROM direct_rooms d
        JOIN ai_rooms r ON r.id=d.room AND r.author=d.author AND r.scope='private' AND r.project=d.project
        LEFT JOIN ai_talents t ON t.id=d.talent AND t.owner=d.author AND t.scope='private'
        LEFT JOIN records p ON p.id=d.project AND p.kind='projects'
        WHERE d.author=? ORDER BY r.updated DESC""", (user["id"],)):
        info={k:row[k] for k in ("room","talent","template","project","name")}
        available=user["role"]!="viewer"
        if row["project"]:
            available=available and bool(row["projectData"]) and json.loads(row["projectData"])["status"]!="done"
        if row["talent"]:
            employee=json.loads(row["employee"] or "{}")
            info["name"]=employee.get("name",row["name"])
            available=(available and employee.get("status")=="active"
                       and (employee["term"]!="project" or employee["project"]==row["project"])
                       and (employee["remaining"] is None or employee["remaining"]>row["reserved"]))
        rooms.append({**info,"available":available})
    return {"rooms":rooms}


def guard(db, room_id):
    """Ordinary room writes cannot introduce a second agent or skip approval."""
    if db.execute("SELECT 1 FROM direct_rooms WHERE room=?",(room_id,)).fetchone():
        raise Problem(403,"此会话专用于一对一交付，请在对应的私聊中提交草稿并确认派单")


def _check(db, user, item):
    """Recheck immutable destinations and accepted context on edit and approval."""
    row=db.execute("""SELECT 1 FROM direct_rooms d JOIN ai_rooms r ON r.id=d.room
                      WHERE d.author=? AND r.author=d.author AND r.scope='private'
                        AND d.talent=? AND d.template=? AND d.room=? AND d.project=?
                        AND r.project=d.project""",
                   (user["id"],item["talent"],item["template"],item["room"],item["project"])).fetchone()
    if (not row or item["author"]!=user["id"] or item["kind"]!="ai"
            or item["scope"]!="private" or not item.get("direct")):
        raise Problem(404,"没有找到这条私人交付")
    if item["project"]:
        talents._project(db,item["project"])
    lane="demo" if item["provider"]=="demo" else "live"
    if item["talent"]:
        talents.resolve(db,user,item["talent"],"private",item["project"],lane)
    else:
        talents.template(item["template"])
    if not item.get("depends"):
        return
    row=db.execute("""SELECT data FROM ai_jobs WHERE room=? AND id=? AND author=? AND status='ACCEPTED'""",
                   (item["room"],item["depends"],user["id"])).fetchone()
    job=json.loads(row[0]) if row else {}
    role=job.get("talent",{})
    if (job.get("lane")!=lane or not job.get("text") or role.get("id")!=item["talent"]
            or (not item["talent"] and role.get("template")!=item["template"])):
        raise Problem(409,"只能引用本次私聊中同一岗位、同一执行环境已验收的交付")


def room_for(app, db, user, item):
    _check(db,user,item)
    return app.studio._room(db,user,item["room"])


def edit(db, user, item, body):
    for key in ("kind","talent","template","scope","project","room"):
        if key in body and body[key]!=item[key]:
            raise Problem(400,"一对一交付已绑定岗位和项目。如需更换，请另建草稿")
    # Secretary normalization owns goal, date, price channel, and time validation.
    # In direct mode an explicit template / project takes priority over inference.
    project,template=item["project"],item["template"]
    secretary._normalize(db,user,item,body)
    item.update(project=project,template=template,
                depends=text(body.get("depends",item.get("depends","")),"引用交付",64,False))
    _check(db,user,item)


def _room(app, db, user, talent, template, project, name):
    args=(user["id"],talent,template,project)
    found=db.execute("""SELECT room FROM direct_rooms
                        WHERE author=? AND talent=? AND template=? AND project=?""",args).fetchone()
    if found:
        return found["room"]
    room=app.studio.create(db,user,{"title":"一对一 · "+name,"scope":"private","project":project})
    db.execute("INSERT INTO direct_rooms VALUES(?,?,?,?,?,?)",(*args,name,room["id"]))
    return room["id"]


def request(app, user, action, body):
    if action!="draft":
        raise Problem(404,"没有此交付操作")
    if user["role"]=="viewer":
        raise Problem(403,"只读成员无法派单")
    uid=user["id"]
    nonce=text(body.get("requestId"),"交付编号",80)
    payload=fingerprint(body)
    with app.store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM users WHERE id=? AND role=?",(uid,user["role"])).fetchone():
            raise Problem(403,"请使用本公司当前身份派单")
        existing=db.execute("""SELECT r.payload,i.data FROM direct_requests r
                               JOIN sec_items i ON r.item=i.id AND r.author=i.author
                               WHERE r.author=? AND r.nonce=?""",(uid,nonce)).fetchone()
        if existing:
            if existing["payload"]!=payload:
                raise Problem(409,"交付编号已使用，请刷新查看")
            return json.loads(existing["data"])
        talent=text(body.get("talent",""),"私人岗位",64,False)
        template=text(body.get("template",""),"岗位模板",50,False)
        project=text(body.get("project",""),"关联项目",100,False)
        if bool(talent)==bool(template):
            raise Problem(400,"请选择一位私人 AI 员工或一个岗位模板")
        if talent:
            employee=talents._profile(db,user,talent)
            if employee["scope"]!="private" or employee["owner"]!=uid:
                raise Problem(403,"一对一交付仅可选择本人的私人 AI 员工")
            project=project or employee["project"]
            name=employee["name"]
        else:
            name=talents.template(template)["title"]
        rid=_room(app,db,user,talent,template,project,name)
        item=dict(id=uuid4().hex,author=uid,created=now(),day=datetime.now(secretary._zone(user)).date().isoformat(),
                  direct=True,directName=name,scope="private",room=rid,talent=talent,template=template,
                  project=project,kind="ai",status="DRAFT",goal="",time="",duration=45)
        # Neither the company autonomy level nor a submitted confirm flag may
        # turn this request into a job. Approval belongs to secretary.request.
        edit(db,user,item,{**body,"project":project})
        app.studio._routes(db,user,{"scope":"private"},"single",{"lead":item["provider"]})
        item["conflict"]=secretary._conflict(app,db,user,item)
        secretary._store(db,item)
        db.execute("INSERT INTO direct_requests VALUES(?,?,?,?)",(uid,nonce,payload,item["id"]))
        db.execute("UPDATE ai_rooms SET updated=? WHERE id=?",(item["created"],rid))
        return item
