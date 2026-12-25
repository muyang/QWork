"""A private daily inbox. Only a deliberate handoff creates a shared record."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
import secrets
from uuid import uuid4
from zoneinfo import ZoneInfo

if __package__:
    from . import talents, studio, learning
    from .dispatch import context, encode, fingerprint
    from .common import Problem, now, text
else:
    import talents, studio, learning
    from dispatch import context, encode, fingerprint
    from common import Problem, now, text

MODES = ("A", "B", "C")
KINDS = ("self", "human", "meeting", "ai", "race")
RISK = re.compile(r"@|交给|发布|上线|付款|支付|客户|外发|删|发给|发送|邀请|合同|预算|转账|采购|密码|密钥|权限|部署|生产|机密|签约|"
                  r"\b(?:send|client|customer|delete|publish|deploy|invite|pay|password|secret|confidential|contract|transfer)\b", re.I)
CN = {"零":0,"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10,"十一":11,"十二":12}
CLOCK = re.compile(r"(上午|早上|下午|晚上|中午|凌晨)?\s*(?<!\d)([零一二两三四五六七八九十]{1,2}|\d{1,2})(?:[点时](半|\d{1,2}分?)?|[：:](\d{2}))")
STANDARDS = "交付可直接审阅的内部草稿，列出依据、未核实信息和下一步，不执行外部操作。"


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sec_settings(owner TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sec_items(
            id TEXT PRIMARY KEY, author TEXT NOT NULL, day TEXT NOT NULL, data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sec_inbox ON sec_items(author,day);
        CREATE TABLE IF NOT EXISTS sec_requests(
            author TEXT, nonce TEXT, payload TEXT, PRIMARY KEY(author,nonce));
        CREATE TABLE IF NOT EXISTS sec_main_plans(
            author TEXT, day TEXT, signature TEXT, brief TEXT, PRIMARY KEY(author,day,signature));
        CREATE TABLE IF NOT EXISTS sec_planning(
            author TEXT, day TEXT, signature TEXT, nonce TEXT, started TEXT, PRIMARY KEY(author,day,signature));
        CREATE TABLE IF NOT EXISTS sec_rooms(
            author TEXT, scope TEXT, project TEXT, room TEXT, PRIMARY KEY(author,scope,project));
    """)


def _read(db, owner, default):
    row = db.execute("SELECT data FROM sec_settings WHERE owner=?", (owner,)).fetchone()
    return json.loads(row[0]) if row else default


def settings(db, user):
    company = _read(db,"company",{"mode":"A","limit":6})
    personal = _read(db,user["id"],{"mode":"inherit","limit":6,"preference":""})
    mode = min(company["mode"], personal["mode"]) if personal["mode"] in MODES else company["mode"]
    return {"company":company,"personal":personal,"mode":mode,"limit":min(company["limit"],personal["limit"])}


def check_auto(db,user,job):
    """Recheck the company/individual ceiling when a queued job actually starts."""
    current = settings(db,user)
    today = datetime.now(_zone(user)).date().isoformat()
    if (job["autoDay"]!=today or current["mode"]=="A" or
            (job["lane"]=="live" and current["mode"]!="C") or
            sum(x.get("units",0) for x in _items(db,user["id"]) if x.get("autoDay")==today)>current["limit"]):
        raise Problem(409,"自动授权已过期或上限已收紧，请手动核对后重新派单")


def _settings(db, user, body):
    owner = user["id"]
    company = body.get("scope") == "company"
    if company and user["role"] not in studio.MANAGERS:
        raise Problem(403,"仅管理员可设置企业秘书权限")
    mode = body.get("mode")
    limit = body.get("limit")
    if mode not in MODES and (company or mode != "inherit"):
        raise Problem(400,"请选择授权等级")
    if type(limit) is not int or not 0 <= limit <= 60:
        raise Problem(400,"每日上限应为 0 至 60 次")
    value = {"mode":mode,"limit":limit}
    if company:
        owner = "company"
        db.execute("INSERT INTO activity(actor,message,created) VALUES(?,?,?)",
                   (user["id"],f"将企业秘书授权设为 {mode}，每人每日最多 {limit} 次自动分配", now()))
    else:
        value["preference"] = text(body.get("preference",""),"个人偏好",500,False)
    db.execute("INSERT OR REPLACE INTO sec_settings VALUES(?,?)",(owner,encode(value)))
    return value


def _date(value):
    try:
        return date.fromisoformat(text(value,"日期",10)).isoformat()
    except ValueError:
        raise Problem(400,"日期无效") from None


def _zone(user):
    return ZoneInfo(user.get("timezone","Asia/Shanghai"))


def _clock(line):
    match = CLOCK.search(line)
    if not match:
        return None
    period, hour, mins, digital = match.groups()
    hour = int(hour) if hour.isdigit() else CN.get(hour,99)
    minute = 30 if mins=="半" else int((mins or digital or "0").rstrip("分"))
    if period in ("下午","晚上") and hour < 12:
        hour += 12
    if period == "中午" and hour < 6:
        hour += 12
    if period == "凌晨" and hour == 12:
        hour = 0
    return hour*60+minute if hour<24 and minute<60 else None


def _time(minutes):
    return "%02d:%02d" % divmod(minutes,60)


def _items(db, uid):
    return [json.loads(r[0]) for r in db.execute("SELECT data FROM sec_items WHERE author=? ORDER BY rowid DESC",(uid,))]


def _signature(raw):
    return fingerprint(" ".join(raw.split()))


def _plans(db, uid, items):
    """Group a person's versions on read, including old briefs without planner metadata."""
    chosen={(r[0],r[1]):r[2] for r in db.execute(
        "SELECT day,signature,brief FROM sec_main_plans WHERE author=?",(uid,))}
    groups={}
    for it in reversed(items):
        if not it.get("brief") or it["status"]=="SKIPPED":
            continue
        key=it["day"],_signature(it["briefText"])
        group=groups.setdefault(key,{})
        group.setdefault(it["brief"],[]).append(it)
    result={}
    for key,batches in groups.items():
        versions=[]
        for bid,rows in batches.items():
            first=rows[0]
            source=first.get("planner","legacy")
            if source=="legacy":
                local=_team_plan(first["briefText"]) or []
                if [r["goal"] for r in rows]==[r["goal"] for r in local]:
                    source="legacy-local"
            versions.append(dict(brief=bid,planner=source,created=first["created"],
                                 started=sum(r["status"]!="DRAFT" for r in rows)))
        main=chosen.get(key)
        if main not in batches:
            main=next((v["brief"] for v in versions if v["started"]),versions[0]["brief"])
        result[key]=dict(day=key[0],text=batches[main][0]["briefText"],main=main,versions=versions)
    return result


def _active_items(db,uid,items,exclude_plan=None):
    mains={plan["main"] for k,plan in _plans(db,uid,items).items() if k!=exclude_plan}
    return [it for it in items if it["status"]!="DRAFT" or not it.get("brief") or it["brief"] in mains]


def _require_main(db,uid,item):
    if not item.get("brief"):
        return
    plan=_plans(db,uid,_items(db,uid))[(item["day"],_signature(item["briefText"]))]
    if plan["main"]!=item["brief"]:
        raise Problem(409,"这是备选方案，请先将它设为主方案再操作")


def _select_plan(db,uid,body):
    day=_date(body.get("day"))
    bid=text(body.get("brief"),"方案编号",32)
    for (date_key,signature),plan in _plans(db,uid,_items(db,uid)).items():
        if date_key!=day or not any(v["brief"]==bid for v in plan["versions"]):
            continue
        if plan["main"]!=body.get("previous"):
            raise Problem(409,"主方案已变更，请刷新后查看")
        db.execute("INSERT OR REPLACE INTO sec_main_plans VALUES (?,?,?,?)",(uid,day,signature,bid))
        return {"main":bid}
    raise Problem(404,"没有找到这份方案")


def state(db, user):
    uid=user["id"]
    items = _items(db,uid)
    meetings={m["id"]:m for m in _meetings(db)}
    for item in items:
        if item["kind"]=="meeting" and item.get("record") in meetings:
            # A teammate can reschedule a shared meeting after publication.
            event=meetings[item["record"]]
            local=datetime.fromisoformat(event["start"]).astimezone(_zone(user))
            item.update(day=local.date().isoformat(),time=local.strftime("%H:%M"),
                        goal=event["title"],duration=event["duration"],conflict=False)
        elif item["status"]=="DRAFT" and not item.get("conflict"):
            item["conflict"]=_meeting_conflict(user,item,meetings.values())
    today = datetime.now(_zone(user)).date().isoformat()
    return {**settings(db,user), "items":items, "today":today, "plans":list(_plans(db,uid,items).values()),
            "autoUsed":sum(it.get("units",0) for it in items if it.get("autoDay")==today)}


def _store(db,item):
    item["version"] = item.get("version",0)+1
    db.execute("""INSERT INTO sec_items VALUES(?,?,?,?) ON CONFLICT(id)
                  DO UPDATE SET data=excluded.data,day=excluded.day""",
               (item["id"],item["author"],item["day"],encode(item)))
    return item


def _meetings(db):
    return [json.loads(r[0]) for r in db.execute("SELECT data FROM records WHERE kind='meetings'")]


def _meeting_conflict(user,item,meetings):
    if not item["time"]:
        return False
    start=datetime.fromisoformat(item["day"]+"T"+item["time"]).replace(tzinfo=_zone(user))
    for event in meetings:
        other=datetime.fromisoformat(event["start"])
        if start < other + timedelta(minutes=event["duration"]) and other < start + timedelta(minutes=item["duration"]):
            return True
    return False


def _busy(app,db,user,day,exclude=None,exclude_plan=None):
    spans=[]
    for it in _active_items(db,user["id"],_items(db,user["id"]),exclude_plan):
        if (it["time"] and it["day"]==day and it["status"]!="SKIPPED" and it["id"]!=exclude
                and not (it["kind"]=="meeting" and it.get("record"))):
            start=_clock(it["time"])
            spans.append((start,start+it["duration"]))
    for event in app.store.records(db,"meetings"):
        local=datetime.fromisoformat(event["start"]).astimezone(_zone(user))
        origin=datetime.combine(date.fromisoformat(day),datetime.min.time(),tzinfo=_zone(user))
        start=int((local-origin).total_seconds()/60)
        if start<1440 and start+event["duration"]>0:
            spans.append((start,start+event["duration"]))
    return spans


def _conflict(app,db,user,item):
    if not item["time"]:
        return False
    start=_clock(item["time"])
    spans=_busy(app,db,user,item["day"],item["id"])
    return any(a<start+item["duration"] and b>start for a,b in spans)


def _split(raw):
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.、)）])\s*","",s).strip()
             for s in re.split(r"[\r\n；;。]+|[，,](?=(?:再|然后|接着|上午|下午|晚上|中午|\d{1,2}[:：点]))",raw)]
    return [{"goal":line} for line in lines if line]


# An explicit request for a team can be planned offline. Each assignment keeps
# the brief because separate dispatch jobs do not share their conversation.
_BRIEF_ROLES = (
    (r"市场|需求验证|竞品", "market", "市场需求验证",
     "按地区列出目标客群、购买场景、替代方案和反例。设计访谈与落地页意向测试，说明哪些结果能支持或否定需求。"),
    (r"定价|售价|价格|价位", "analyst", "定价区间实验",
     "按市场标明币种，设计低、中、高三档价格假设和随机分组。列出成本、运费、退货率等缺失输入，说明如何按购买意向和毛利筛选区间。"),
    (r"投放|广告|获客", "ads", "投放策略与止损条件",
     "给出受众、渠道、测试周期、预算分配比例和暂停条件。先单独测试创意，再固定素材测试价格。只做方案，不开广告或花费预算。"),
    (r"文案|创意|内容|素材", "copy", "广告内容与落地页",
     "按两种购买动机各写一组本地化广告标题、正文、画面建议和行动按钮，配套落地页首屏。标明需要核实的产品卖点。"),
    (r"转化|数据分析|归因|投放|漏斗", "data", "效果追踪与复盘",
     "定义曝光、点击、到站、留资和购买事件的分母与去重方法。给出按市场、素材和价格分组的复盘表及继续测试的判断条件。"),
)


def _team_plan(raw):
    if (len(raw)>600 or len(_split(raw))!=1 or _clock(raw) is not None
            or not re.search(r"招募|组建团队|组队",raw) or not re.search(r"智能体|agent|AI 团队",raw,re.I)
            or re.search(r"@|交给|我来|我自己|会议|开会",raw)):
        return None
    rows = [dict(kind="ai", template=key, goal=title,
                 acceptance=criteria+" 只用已提供的事实，未验证信息标为假设，不虚构实测结果。")
            for pattern,key,title,criteria in _BRIEF_ROLES if re.search(pattern,raw)]
    return rows if len(rows)>=2 else None


def _smart(app,user,raw,key):
    with app.store.connect() as db:
        app.studio._routes(db,user,{"scope":"private"},"single",{"lead":key})
    if key=="demo" or not app.jobs.acquire(blocking=False):
        raise Problem(409,"请选择可用的真实文本通道，或稍后再试")
    try:
        reply=studio.models.invoke(key, "你是私人秘书。只把用户的工作清单拆成至多 12 项，不发消息，不调用工具。"
            "仅返回 JSON 数组，每项含 goal（简明中文任务，不超过 160 字，保留原有时刻、@姓名及交给谁）、acceptance（验收条件）、"
            "kind（ai、self 或 meeting）、duration（分钟整数）。组队需求按专业分工拆为独立的 ai 任务，"
            "每项保留项目、目标市场与产品背景，不虚构已招募或已完成工作。不要为未指定时间的任务添加时刻。清单如下\n"+raw)
    except studio.models.ModelError as exc:
        raise Problem(502,str(exc)) from None
    finally:
        app.jobs.release()
    try:
        data=json.loads(re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$","",reply["text"].strip()))
        if isinstance(data,list) and 1<=len(data)<=12 and all(isinstance(x,dict) and
                isinstance(x.get("goal"),str) and 0<len(x["goal"].strip())<=160 for x in data):
            return data
    except (ValueError, RecursionError):
        pass
    return None


def _normalize(db,user,item,body,*,unresolved=False):
    goal = text(body.get("goal",item["goal"]),"任务",800)
    kind = body.get("kind",item["kind"])
    if kind not in KINDS:
        raise Problem(400,"任务类型无效")
    clock=text(body.get("time",item["time"]),"时间",5,kind not in ("ai","race"))
    if clock and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",clock):
        raise Problem(400,"时间格式不正确")
    duration=body.get("duration",item["duration"])
    if type(duration) is not int or not 5<=duration<=480:
        raise Problem(400,"请选择 5 至 480 分钟")
    member=text(body.get("member",item.get("member","")),"成员",64,False)
    provider=text(body.get("provider",item.get("provider","demo")),"通道",32)
    if provider not in ("demo","deepseek","bailian","codex","claude"):
        raise Problem(400,"无效执行通道")
    if kind=="human" and not unresolved and not db.execute("SELECT 1 FROM users WHERE id=? AND role!='viewer'",(member,)).fetchone():
        raise Problem(400,"请选择可写的团队成员")
    if kind in ("human","meeting") and len(goal)>160:
        raise Problem(400,"团队任务或会议标题最多 160 字，请先调整")
    team=kind in ("human","meeting")
    first,second="",""
    project=""
    if kind in ("ai","race"):
        first=text(body.get("talent",item.get("talent","")),"岗位",64,False)
        second=text(body.get("opponent",item.get("opponent","")),"对照岗位",64,False) if kind=="race" else ""
        if kind=="race" and (not first or not second or first==second):
            raise Problem(400,"赛马需要两名不同的在岗智能体")
        if first or second:
            staff={x["id"]:x for x in talents.state(db,user)["staff"]}
            for key in (first,second):
                if not key:
                    continue
                if key not in staff or staff[key]["status"]!="active":
                    raise Problem(409,"岗位已不可用，请重新选择")
                a=staff[key]
                if key==first:
                    team=a["scope"]=="team"
                    project=a["project"]
                if (a["scope"]=="team")!=team or a["project"]!=project:
                    raise Problem(400,"两位候选须归属相同、聘用项目一致")
                talents.resolve(db,user,key,a["scope"],project,"demo" if provider=="demo" else "live")
        if team and provider in studio.PERSONAL:
            raise Problem(403,"企业岗位不能使用个人执行器")
    day=_date(body.get("day",item["day"]))
    if clock:
        dt=datetime.fromisoformat(day+"T"+clock).replace(tzinfo=_zone(user))
        if dt.astimezone(timezone.utc).astimezone(_zone(user))!=dt:
            raise Problem(400,"该当地时刻不存在，请修改时间")
    preset=item.get("template") if item.get("brief") and kind=="ai" and not team else None
    item.update(day=day,time=clock,duration=duration,goal=goal,kind=kind,member=member if kind=="human" else "",
                provider=provider,talent=first,opponent=second,scope="team" if team else "private",project=project,
                template=preset or talents.recommend(goal)["id"], acceptance=text(body.get("acceptance",item.get("acceptance",STANDARDS)),"验收条件",800))
    return item


def _publish(app,db,user,item):
    # All writes are in the same transaction as the plan transition.
    if item["kind"]=="human" and not db.execute("SELECT 1 FROM users WHERE id=? AND role!='viewer'",(item["member"],)).fetchone():
        raise Problem(409,"请先调整计划，明确选择一名可接收任务的同事")
    key=uuid4().hex
    created=now()
    base=dict(id=key,title=item["goal"],created=created,updated=created,author=user["id"],project="")
    if item["kind"]=="meeting":
        start=datetime.fromisoformat(item["day"]+"T"+item["time"]).replace(tzinfo=_zone(user))
        base.update(start=start.isoformat(),duration=item["duration"],agenda=item["goal"],participants="全体成员",notes="",url="")
        kind="meetings"
    else:
        base.update(assignee=item["member"],status="todo",priority="normal",due=item["day"],description=item["acceptance"])
        kind="tasks"
    app.store.save(db,kind,base)
    app.store.log(db,user["id"],"秘书已安排团队"+("会议" if kind=="meetings" else "任务")+"「"+item["goal"]+"」")
    item.update(record=key,status="LINKED")


def _room(app,db,user,item):
    if item.get("direct"):
        if __package__:
            from . import direct_chat
        else:
            import direct_chat
        return direct_chat.room_for(app,db,user,item)
    args=(user["id"],item["scope"],item["project"])
    row=db.execute("SELECT room FROM sec_rooms WHERE author=? AND scope=? AND project=?",args).fetchone()
    if row:
        return app.studio._room(db,user,row[0])
    room=app.studio.create(db,user,{"title":"企业秘书 · 团队交付" if item["scope"]=="team" else "私人秘书 · 工作交付",
                                   "scope":item["scope"],"project":item["project"]})
    db.execute("INSERT INTO sec_rooms VALUES(?,?,?,?)", (*args,room["id"]))
    return room


def _act(app,db,user,item,allow_charge=False,automatic=False):
    if item["kind"]=="self":
        item["status"]="PLANNED"
    elif item["kind"] in ("meeting","human"):
        _publish(app,db,user,item)
    else:
        if item["provider"]!="demo" and not allow_charge:
            raise Problem(400,"请确认模型调用和费用")
        room=_room(app,db,user,item)
        lane="demo" if item["provider"]=="demo" else "live"
        ctx=context(learning.state(db,room["id"]+":"+lane),"")
        people=[item["talent"]]
        race=""
        if item["kind"]=="race":
            people.append(item["opponent"])
            secrets.SystemRandom().shuffle(people)
            race=uuid4().hex
        item.update(jobs=[],room=room["id"],status="LINKED")
        pref=settings(db,user)["personal"]["preference"] if item["scope"]=="private" else ""
        for person in people:
            goal=item["goal"]
            if item.get("briefText") and item["kind"]=="ai" and item["scope"]=="private" and item["briefText"] not in goal:
                goal+="\n项目需求："+item["briefText"]
            job=app.dispatch._create(db,user,room,{"goal":goal,"acceptance":item["acceptance"],
               "routes":{"lead":item["provider"]},"mode":"single","case":"office","confirm":allow_charge,
               "template":item["template"],"talent":person,"version":ctx["version"],"skills":ctx["skills"],
               "depends":item.get("depends",""),
               "requestId":uuid4().hex})
            app.dispatch._save(db,job,"QUEUED",race=race,root=race or job["root"],personalPreference=pref,
                               autoDay=item["day"] if automatic else "")
            item["jobs"].append(job["id"])
    item.update(approved=now(),automatic=automatic)


def _plan(app,db,user,body,parsed):
    day=_date(body.get("day"))
    team_plan=_team_plan(body["list"].strip())
    source=parsed or team_plan or _split(body["list"])
    brief=uuid4().hex if team_plan else ""
    signature=_signature(body["list"]) if brief else None
    planner=body["smart"] if parsed else ("fallback" if body.get("smart") else "local")
    if not 1<=len(source)<=12:
        raise Problem(400,"一次可安排 1 至 12 项工作，请按行拆分")
    mode=settings(db,user)
    busy=_busy(app,db,user,day,exclude_plan=(day,signature))
    existing={it["talent"] for it in _items(db,user["id"]) if brief and it.get("brief")
              and it["day"]==day and _signature(it["briefText"])==signature and it.get("talent")}
    hired=talents.state(db,user)["staff"]
    catalog=app.studio._catalog(db,user)
    provider=body.get("provider","demo")
    auto_live=mode["mode"]=="C" and body.get("allowAuto") is True and provider!="demo"
    today=datetime.now(_zone(user)).date().isoformat()
    remaining=mode["limit"]-sum(x.get("units",0) for x in _items(db,user["id"]) if x.get("autoDay")==today)
    rows=[]
    members=app.store.members(db)
    for source_item in source:
        line=text(source_item["goal"],"任务",800)
        explicit=_clock(line)
        matches=[m for m in members if "@"+m["name"] in line or "交给"+m["name"] in line]
        who=matches[0]["id"] if len(matches)==1 and matches[0]["role"]!="viewer" else ""
        kind=source_item.get("kind")
        if kind not in ("ai","self","meeting"):
            meeting=re.search(r"开会|会议|周会|例会|晨会|评审会|约见|会面|同步会|产品会|有个会|开个会|约个会",line)
            kind="meeting" if meeting and not re.search(r"纪要|议程|会议材料|会议记录|会后总结",line) else (
                "self" if re.search(r"我自己|我来|亲自|出差|乘车|机票|行程|航班|出发|取件|午餐|午休|复诊",line) else "ai")
        if (matches or re.search(r"(?<![\w.])@\S|交给",line)) and kind!="meeting":
            kind="human"
        duration=source_item.get("duration")
        if type(duration) is not int or not 5<=duration<=240:
            duration=30 if kind=="meeting" else 45
        acceptance=source_item.get("acceptance")
        if not isinstance(acceptance,str) or not 0<len(acceptance.strip())<=800:
            acceptance=STANDARDS
        item=dict(id=uuid4().hex,author=user["id"],day=day,goal=line,kind=kind,time="09:00",duration=duration,
                  acceptance=acceptance,created=now(),status="DRAFT",fixed=explicit is not None)
        template=source_item["template"] if team_plan and not parsed else talents.recommend(line)["id"]
        if brief:
            item.update(brief=brief,template=template,briefText=body["list"].strip(),planner=planner)
        # Rank eligible private employees with observed results. Simulations never influence live routing.
        stat="demoStats" if provider=="demo" else "stats"
        candidates=[p for p in hired if p["template"]==template and p["scope"]=="private" and p["term"]=="long" and p["status"]=="active"]
        if not candidates and existing:
            candidates=[p for p in hired if p["id"] in existing and p["template"]==template and p["scope"]=="private"
                        and p["term"]=="trial" and p["status"]=="active" and p["remaining"]>p["reserved"]]
        def merit(p):
            stats=p[stat]
            priority = provider!="demo" and p["assessment"]["certified"]
            quality = (stats["accepted"]+stats["won"]+1)/(stats["reviewed"]+stats["won"]+stats["lost"]+2)
            return (priority,quality)
        chosen=max(candidates,key=merit)["id"] if candidates and kind=="ai" else ""
        if explicit is not None:
            item["time"]=_time(explicit)
            item["conflict"]=any(a<explicit+duration and b>explicit for a,b in busy)
            busy.append((explicit,explicit+duration))
        _normalize(db,user,item,dict(talent=chosen,member=who,provider=provider),unresolved=not who)
        rows.append(item)
    for item in rows:
        if not item["fixed"] and item["kind"]=="ai":
            # AI is queued on approval. Its runtime is not a calendar reservation.
            item["time"]=""
        elif not item["fixed"]:
            length=item["duration"]
            start=9*60
            for a,b in sorted([*busy,(720,810)]):
                if start+length>a and start<b:
                    start=b
            if start+length>1440:
                item["time"]=""
            else:
                item.update(time=_time(start))
                busy.append((start,start+length))
        # Even at C, externally visible work and ambiguous model-generated plans need explicit review.
        safe=(not brief and (item["time"] or item["kind"]=="ai")
              and item["scope"]=="private" and not RISK.search(item["goal"]) and not item.get("conflict")
              and not body.get("smart") and day==today)
        is_ai=item["kind"]=="ai"
        can_auto=mode["mode"]!="A" and safe and (not is_ai or
            (remaining>0 and (provider=="demo" or auto_live) and catalog[provider]["enabled"]
             and catalog[provider]["allowed"] and catalog[provider]["configured"] and catalog[provider]["kind"] in ("text","demo")))
        if can_auto:
            db.execute("SAVEPOINT secretary_action")
            try:
                _act(app,db,user,item,allow_charge=auto_live,automatic=True)
            except Problem:
                db.execute("ROLLBACK TO secretary_action")
                item.update(status="DRAFT")
                item.pop("jobs",None)
                item.pop("room",None)
            else:
                if is_ai:
                    remaining-=1
                    item.update(units=1,autoDay=today)
            finally:
                db.execute("RELEASE secretary_action")
        _store(db,item)
    return {"items":rows, "fallback":bool(body.get("smart") and not parsed)}


def _recruit(db,user,body):
    """Hire only the outstanding private positions shown in the reviewed brief."""
    brief=text(body.get("brief"),"分工编号",32)
    day=_date(body.get("day"))
    rows=[it for it in _items(db,user["id"]) if it.get("brief")==brief and it["day"]==day and it["status"]=="DRAFT"
          and it["kind"]=="ai" and not it["talent"] and it["scope"]=="private"]
    if not rows or body.get("versions")!={it["id"]:it["version"] for it in rows}:
        raise Problem(409,"分工已变化，请刷新后再确认招募")
    _require_main(db,user["id"],rows[0])
    hires={}
    for item in rows:
        key=item["template"]
        if key not in hires:
            hires[key]=talents.request(db,user,"hire",dict(template=key,scope="private",term="trial"))["id"]
        item["talent"]=hires[key]
        _store(db,item)
    return {"count":len(hires)}


def _generate(app,user,body):
    uid=user["id"]
    raw=text(body.get("list"),"工作清单",6000)
    link=re.fullmatch(r"\[(https?://[^\n]+?)\]\(\1\)",raw)
    if link:
        raw=link[1]
        body={**body,"list":raw}
    if body.get("provider","demo") not in ("demo","deepseek","bailian","codex","claude"):
        raise Problem(400,"无效执行通道")
    day=_date(body.get("day"))
    nonce=text(body.get("requestId"),"清单编号",80)
    key=(uid,day,_signature(raw))
    grouped=bool(_team_plan(raw))
    with app.store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sec_requests WHERE author=? AND nonce=?",(uid,nonce)).fetchone():
            raise Problem(409,"该清单已经提交，请刷新查看")
        # A new browser request can repeat a paid prompt with a different nonce.
        # Require the exact latest version ID before generating an alternative.
        if grouped:
            plan=_plans(db,uid,_items(db,uid)).get(key[1:])
            if plan and body.get("newVersionOf")!=plan["versions"][-1]["brief"]:
                return {"existing":plan["main"],"items":[]}
            if not plan and body.get("newVersionOf"):
                raise Problem(409,"原方案已变化，请刷新后查看")
            db.execute("DELETE FROM sec_planning WHERE started<?",
                       ((datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat(),))
            if not db.execute("INSERT OR IGNORE INTO sec_planning VALUES(?,?,?,?,?)",(*key,nonce,now())).rowcount:
                raise Problem(409,"相同需求正在生成，请稍后刷新查看")
        if body.get("smart") and body.get("confirm") is not True:
            raise Problem(400,"请确认将清单发给所选模型，可能产生费用")
        db.execute("INSERT INTO sec_requests VALUES(?,?,?)",(uid,nonce,fingerprint(body)))
    try:
        parsed=_smart(app,user,raw,text(body["smart"],"规划模型",20)) if body.get("smart") else None
        with app.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return _plan(app,db,user,body,parsed)
    finally:
        if grouped:
            with app.store.connect() as db:
                db.execute("DELETE FROM sec_planning WHERE author=? AND day=? AND signature=? AND nonce=?",(*key,nonce))


def request(app,user,action,body):
    if user["role"]=="viewer":
        raise Problem(403,"只读成员不能修改秘书计划")
    uid=user["id"]
    if action=="plan":
        return _generate(app,user,body)
    with app.store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if action=="settings":
            return _settings(db,user,body)
        if action=="recruit":
            return _recruit(db,user,body)
        if action=="primary":
            return _select_plan(db,uid,body)
        if action=="draft":
            item={"id":uuid4().hex,"author":uid,"day":_date(body.get("day")),"status":"DRAFT","created":now(),
                  "kind":"self","goal":"","time":"" if body.get("kind") in ("ai","race") else "09:00","duration":45}
            _normalize(db,user,item,body)
            item["conflict"]=_conflict(app,db,user,item)
            return _store(db,item)
        key=text(body.get("id"),"计划编号",64)
        row=db.execute("SELECT data FROM sec_items WHERE author=? AND id=?",(uid,key)).fetchone()
        if not row:
            raise Problem(404,"没有找到该计划")
        item=json.loads(row[0])
        if type(body.get("version")) is not int or body.get("version")!=item["version"]:
            raise Problem(409,"计划已经变化，请刷新查看")
        if item["status"]=="DRAFT":
            _require_main(db,uid,item)
        if action=="finish" and item["status"]=="PLANNED":
            item.update(status="DONE",finished=now())
        elif item["status"]!="DRAFT":
            raise Problem(409,"该计划已处理")
        elif action=="skip":
            item.update(status="SKIPPED")
        elif action=="edit":
            if item.get("direct"):
                if __package__:
                    from . import direct_chat
                else:
                    import direct_chat
                direct_chat.edit(db,user,item,body)
            else:
                _normalize(db,user,item,body)
            item["conflict"]=_conflict(app,db,user,item)
        elif action=="approve":
            if not item["time"] and item["kind"] not in ("ai","race"):
                raise Problem(409,"此项还没有安排时间，请先选择日期和时段")
            if item["scope"]=="team" and body.get("share") is not True:
                raise Problem(400,"请确认在本公司内共享此项")
            if (item.get("conflict") or _meeting_conflict(user,item,_meetings(db))) and body.get("override") is not True:
                raise Problem(409,"该时段有冲突，请调整时间或明确保留")
            _act(app,db,user,item,body.get("confirm") is True)
        else:
            raise Problem(404,"未找到秘书操作")
        return _store(db,item)
