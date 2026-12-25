"""Room-scoped, append-only decisions. The caller authorizes and owns the transaction.

Only a human can promote a guardrail. Credits describe reviewed actions and have
no effect on routing, tool permissions, or which rules enter a prompt.
"""
import json
import unicodedata
from uuid import uuid4

if __package__:
    from .common import Problem, now, text
else:
    from common import Problem, now, text


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS ai_learning (
        seq INTEGER PRIMARY KEY, room TEXT NOT NULL, kind TEXT NOT NULL,
        ref TEXT NOT NULL, data TEXT NOT NULL, UNIQUE(room,kind,ref))""")
    db.execute("CREATE INDEX IF NOT EXISTS ai_learning_room ON ai_learning(room,seq)")


def _append(db, room_id, kind, ref, record):
    db.execute("INSERT INTO ai_learning(room,kind,ref,data) VALUES(?,?,?,?)",
               (room_id, kind, ref, json.dumps(record, ensure_ascii=False)))


def _key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _record_credit(credits, recovery, event):
    for role, delta in event["delta"].items():
        credits[role] += delta
        if delta < 0:
            recovery[role] = {"id": event.get("recoveryId", "R-" + event["job"][:8]), "status": "pending",
                              "root": event["root"], "passed": [], "progress": 0, "required": 2}
            continue
        path = recovery.get(role)
        if not path or path["status"] == "recovered" or event["root"] == path["root"]:
            continue
        if event["decision"] == "accept":
            if event["root"] not in path["passed"]:
                path["passed"].append(event["root"])
        elif event["deviation"] not in ("preference", "direction"):
            path["passed"].clear()
        path["progress"] = len(path["passed"])
        if path["progress"] >= path["required"]:
            path["status"] = "recovered"


def state(db, room_id):
    """Fold immutable events in insertion order. Role and skill scores stay local."""
    history, events, actions = [], [], []
    patterns, recovery = {}, {}
    credits = dict.fromkeys(("lead", "writer", "researcher"), 0)
    for row in db.execute("SELECT kind,data FROM ai_learning WHERE room=? ORDER BY seq", (room_id,)):
        entry = json.loads(row["data"])
        if row["kind"] == "rule":
            history.append(entry)
            # Restoring an old rule set is itself a change and cannot reactivate a skill.
            for item in patterns.values():
                if item["status"] == "active":
                    item["status"] = "candidate"
                    actions.append({"id": item["id"], "action": "pause", "by": entry["by"],
                                    "at": entry["at"], "version": entry["version"]})
        elif row["kind"] == "skill":
            actions.append(entry)
            patterns[entry["id"]]["status"] = "active" if entry["action"] == "promote" else "retired"
        else:
            events.append(entry)
            _record_credit(credits, recovery, entry)
            if entry["verify"]:
                patterns[entry["verify"]].update(verified=True, verifyJob=entry["job"])
            if entry["pattern"]:
                item = patterns.setdefault(entry["pattern"], {
                    "id": entry["pattern"], "guardrail": entry["guardrail"], "pitfall": entry["pitfall"],
                    "acceptance": entry["acceptance"], "count": 0, "jobs": [], "roots": [],
                    "status": "candidate", "verified": False, "verifyJob": ""})
                if item["status"] == "candidate" and entry["root"] not in item["roots"]:
                    item["jobs"].append(entry["job"])
                    item["roots"].append(entry["root"])
                    item["count"] += 1

    latest = history[-1] if history else {"rules": [], "version": 0}
    return {"version": latest["version"], "rules": latest["rules"], "history": history[::-1],
            "events": events[::-1], "patterns": list(reversed(patterns.values())),
            "skillHistory": actions[::-1], "credits": credits, "recovery": recovery}


def _check_version(current, body):
    version = body.get("version")
    if type(version) is not int or version != current["version"]:
        raise Problem(409, "决策规则已更新，请刷新后确认")


def save_rules(db, room_id, user_id, body):
    current = state(db, room_id)
    _check_version(current, body)
    lines = body.get("rules")
    if not isinstance(lines, list) or len(lines) > 10:
        raise Problem(400, "决策规则应为最多 10 条的列表")
    rules = [text(line, "每条规则", 200) for line in lines]
    if len(set(rules)) != len(rules):
        raise Problem(400, "请合并重复的决策规则")
    if rules == current["rules"]:
        raise Problem(400, "规则没有变化")
    record = {"version": current["version"] + 1, "rules": rules, "by": user_id, "at": now()}
    _append(db, room_id, "rule", str(record["version"]), record)
    return record


def _find_pattern(current, key):
    pattern = next((p for p in current["patterns"] if p["id"] == key), None)
    if not pattern:
        raise Problem(404, "未找到该会话的技能")
    return pattern


def review(db, room_id, user_id, job, body):
    if job.get("status") != "REVIEW":
        raise Problem(409, "仅待验收任务可提交决策")
    current = state(db, room_id)
    if any(e["job"] == job["id"] for e in current["events"]):
        raise Problem(409, "该任务已验收")
    decision, deviation = body.get("decision"), body.get("deviation", "none")
    if decision not in ("accept", "revise", "reject") or deviation not in (
            "none", "preference", "standard", "direction"):
        raise Problem(400, "请选择有效的验收结论和偏差类型")
    roles = tuple(job["routes"])
    fault, correction = body.get("fault", ""), body.get("correction", "")
    if any(role not in ("", *roles) for role in (fault, correction)) or (fault and fault == correction):
        raise Problem(400, "首错与纠正必须选本次参与的不同岗位，无法归因可留空")
    reason = text(body.get("reason"), "验收依据", 500)
    pitfall = text(body.get("pitfall", ""), "问题或风险", 300, False)
    guardrail = text(body.get("guardrail", ""), "检查条件", 300, False)
    if bool(pitfall) != bool(guardrail):
        raise Problem(400, "请成对填写问题或风险与下次检查条件")
    root, trial = job.get("root") or job["id"], job.get("trial", "")
    verify = text(body.get("verify", ""), "验证技能", 100, False)
    if verify:
        if verify != trial or decision != "accept":
            raise Problem(400, "仅通过验收且明确试用该候选的任务可以验证")
        item = _find_pattern(current, verify)
        if item["status"] != "candidate" or item["verified"] or item["count"] < 3:
            raise Problem(409, "需选择有至少 3 次独立反思、尚未验证的候选")
        if any(e["root"] == root for e in current["events"]):
            raise Problem(409, "请使用独立的新任务验证，改稿不能作为新证据")
    # Keep trial feedback in the audit log, outside the discovery sample.
    pattern = ""
    if guardrail and not trial:
        match = next((p for p in current["patterns"] if _key(p["guardrail"]) == _key(guardrail)), None)
        pattern = match["id"] if match else uuid4().hex

    delta = {r: (2 if r == "lead" else 1) if decision == "accept" else 0 for r in roles}
    recovery_id = recovery = ""
    if fault and deviation not in ("preference", "direction"):
        delta[fault] = -1
        recovery_id = f"R-{job['id'][:8]}"
        recovery = f"{recovery_id} 该岗位再连续通过 2 个独立任务后结束观察，原任务改稿不计。"
    if correction:
        delta[correction] += 1
    entry = {"job": job["id"], "root": root, "case": job.get("case", ""), "by": user_id, "at": now(),
             "version": current["version"], "taskVersion": job.get("context", {}).get("version"),
             "decision": decision, "reason": reason, "deviation": deviation,
             "fault": fault, "correction": correction, "pitfall": pitfall, "guardrail": guardrail,
             "pattern": pattern, "trial": trial, "verify": verify, "acceptance": job["acceptance"],
             "delta": delta, "recovery": recovery, "recoveryId": recovery_id}
    _append(db, room_id, "review", job["id"], entry)
    return entry


def skill(db, room_id, user_id, body):
    current = state(db, room_id)
    _check_version(current, body)
    item = _find_pattern(current, text(body.get("id"), "技能", 100))
    action = body.get("action")
    if action not in ("promote", "retire") or body.get("confirmed") is not True:
        raise Problem(400, "请确认验收条件、规则冲突和技能操作")
    if item["status"] == "retired":
        raise Problem(409, "该技能已停用")
    if action == "promote" and (item["status"] != "candidate" or item["count"] < 3
                                or not item["verified"] or not item["acceptance"].strip()):
        raise Problem(409, "需要 3 次独立反思、另一次试用验证和明确验收条件才能晋升候选")
    record = {"id": item["id"], "action": action, "by": user_id, "at": now(), "version": current["version"]}
    _append(db, room_id, "skill", uuid4().hex, record)
    return {**item, "status": "active" if action == "promote" else "retired"}
