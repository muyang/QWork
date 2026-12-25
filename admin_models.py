"""Owner-only model settings for the local workspace."""
import os
import re
import threading
from pathlib import Path

if __package__:
    from . import model_config, claude_terminal
    from .common import Problem
    from .studio import models
else:
    import model_config, claude_terminal
    from common import Problem
    from studio import models

_lock = threading.Lock()
_queries = threading.BoundedSemaphore(2)


def aliases():
    # Never let a request choose an arbitrary SSH destination or command.
    try:
        lines = (Path.home()/".ssh/config").read_text(encoding="utf8").splitlines()
    except (OSError, UnicodeError):
        return []
    result = set()
    for line in lines:
        words = line.partition("#")[0].split()
        if words and words[0].lower() == "host":
            result.update(w for w in words[1:] if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", w))
    return sorted(result)


def known_hosts():
    try:
        lines = (Path.home()/".ssh/known_hosts").read_text(encoding="utf8").splitlines()
    except (OSError, UnicodeError):
        return {}
    result = {}
    for line in lines:
        words = line.split()
        if len(words) < 3 or words[0].startswith(("#","@","|")):
            continue
        for entry in words[0].split(","):
            explicit = re.fullmatch(r"\[([^]]+)\]:([1-9][0-9]{0,4})",entry)
            host, port = explicit.groups() if explicit else (entry,"22")
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",host) and int(port)<=65535:
                result[f"[{host}]:{port}"] = (host,port)
    return result


def available(handler, user, app):
    host = handler.headers.get("Host")
    server = handler.server
    return (user["role"] == "owner" and not app.studio.linked_owner and getattr(app, "profile_path", None) is not None
            and server.server_address[0] == handler.client_address[0] == "127.0.0.1"
            and host in {f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}"})


def request(handler, app, user, key, body):
    if not available(handler, user, app) or key not in model_config.FIELDS:
        raise Problem(403, "仅正式工作区负责人可在本机管理模型凭据")
    if app.studio.isolated and key not in model_config.COMPANY_APIS:
        raise Problem(403, "独立公司仅可配置公司 API")
    if handler.headers.get("X-QWork-Member") != user["id"]:
        raise Problem(403, "请刷新页面后重试")
    if handler.command == "POST" and handler.headers.get("Origin") != "http://" + handler.headers.get("Host"):
        raise Problem(403, "仅允许本机同源操作")
    operation = body.get("action") if handler.command == "POST" else None
    with app.store.connect() as db:
        if app.studio.simulation_only(db):
            raise Problem(403, "演示环境无法管理凭据")
        if operation in ("terminal", "list"):
            row = db.execute("SELECT enabled FROM ai_policy WHERE id=?", (key,)).fetchone()
            if row and not row[0]:
                raise Problem(403, "通道已停用，请先启用")
    try:
        if operation == "list":
            # Atomic reads. Avoid holding the settings lock across network I/O.
            if key not in ("deepseek", "seedance", "bailian"):
                raise Problem(400, "此通道没有 API 模型列表")
            if not _queries.acquire(blocking=False):
                raise Problem(429, "正在查询，请稍后再试")
            try:
                return edit(app.profile_path,user["id"],key,body,isolated=app.studio.isolated)
            finally:
                _queries.release()
        with _lock:
            return edit(app.profile_path, user["id"], key, body if handler.command == "POST" else None,
                        isolated=app.studio.isolated)
    except models.ModelError as exc:
        raise Problem(400, str(exc)) from None
    except (OSError, ValueError):
        raise Problem(400, "无法读写配置，请检查文件权限和输入格式")


def _target(values):
    host = values.get("QWORK_CLAUDE_SSH","")
    port = values.get("QWORK_CLAUDE_PORT","")
    return f"[{host}]:{port}" if port else host


def _registered(target):
    if target in aliases():
        return target, ""
    if target in (known := known_hosts()):
        return known[target]
    raise Problem(400, "请重新选择已登记的 SSH 主机")


def edit(path, actor, key, body, *, isolated=False):
    values = model_config.company_values(path) if isolated else model_config.load(path)
    prefix = "QWORK_" + key.upper() + "_"
    fields = model_config.FIELDS[key]
    if not isolated and any(prefix + f in os.environ for f in fields):
        raise Problem(409, "该通道由服务环境变量管理，请先移除环境变量再使用网页配置")
    if "USER" in fields and values.get(prefix+"USER") not in (None, actor):
        raise Problem(403, "此通道已绑定其他成员，请由服务主机维护")
    if body is None:
        options = models.api_options(key)
        if options:
            with models.using_config(values, isolated=isolated):
                options["base_url"] = models.base_url(key)
        if key == "claude":
            options.update(ssh=_target(values),login=values.get(prefix+"LOGIN",""),
                           mode=values.get(prefix+"MODE","api" if _target(values) else "terminal"),
                           hosts=sorted(known_hosts()),aliases=aliases())
        return {"saved": bool(values.get(prefix+fields[0])), "model": values.get(prefix+"MODEL",""),
                "workspace": values.get(prefix+"WORKSPACE",""), **options}
    if body.get("action") == "terminal":
        if (key != "claude" or values.get(prefix+"USER") != actor or values.get(prefix+"MODE") != "terminal"
                or body.get("confirm") is not True
                or not _target(values) or body != {"action":"terminal","confirm":True,
                "target":_target(values),"login":values.get(prefix+"LOGIN","")}):
            raise Problem(403, "请确认本人绑定的主机，配置有变动时请刷新")
        _registered(_target(values))
        with models.using_config(values, isolated=isolated):
            return claude_terminal.launch()
    if body == {"action":"clear"}:
        for field in fields:
            values.pop(prefix+field, None)
    else:
        expected = {f.lower() for f in fields if f not in ("USER", "PORT")}
        if key == "claude":
            body.setdefault("login","")
            body.setdefault("mode", values.get(prefix+"MODE","terminal"))
        if "BASE_URL" in fields:
            body.setdefault("base_url",values.get(prefix+"BASE_URL",""))
        if (body.get("action") not in ("save","list") or set(body) != expected | {"action"} or any(
                not isinstance(v,str) or len(v)>2048 for v in body.values())):
            raise Problem(400, "模型配置字段无效")
        if key == "claude":
            if body["mode"] not in ("api","terminal"):
                raise Problem(400, "请选择交互终端或自动执行")
            body["ssh"], body["port"] = _registered(body["ssh"].strip())
        for field in fields:
            name = prefix+field
            value = actor if field == "USER" else body[field.lower()].strip()
            if field == "KEY" and not value:
                if not values.get(name):
                    raise Problem(400, "请输入 API Key")
                continue
            if field == "LOGIN" and value and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}",value):
                raise Problem(400,"请填写远端用户名，不含 @、主机名或空格")
            if value:
                values[name] = value
            else:
                values.pop(name, None)
        with models.using_config(values, isolated=isolated):
            if body["action"] == "list":
                return {"models":models.list_models(key)}
            config = models.describe(key)
        if not config["configured"]:
            raise Problem(400, config["hint"])
    model_config.save(values,path)
    return {"ok":True}
