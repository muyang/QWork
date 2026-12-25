"""Local credential profiles. Company files live outside application databases."""
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent / ".data/workspace.db"
PROFILE = Path.home()/".config"/"qwork"/(hashlib.sha256(str(DEFAULT_DB).encode()).hexdigest()[:20]+".json")
FIELDS = {"codex": ("USER",), "claude": ("USER","SSH","LOGIN","PORT","MODE"), "deepseek": ("KEY","MODEL","BASE_URL"),
          "bailian": ("KEY","MODEL","BASE_URL","WORKSPACE"), "seedance": ("KEY","MODEL","BASE_URL")}
ALLOWED = {f"QWORK_{key.upper()}_{field}" for key, fields in FIELDS.items() for field in fields}
COMPANY_APIS = ("deepseek", "bailian", "seedance")


def company_path(root_profile, cid):
    if len(cid) != 32 or any(ch not in "0123456789abcdef" for ch in cid):
        raise ValueError("公司编号无效")
    return root_profile.with_name(root_profile.stem + ".company-" + cid + ".json")


def company_values(path):
    values = load(path)
    return {k:v for k,v in values.items() if k.split("_")[1].lower() in COMPANY_APIS}


def check(path, directory=False):
    info = path.lstat()
    if (info.st_uid != os.getuid() or info.st_mode & 0o077 or
            not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)):
        raise PermissionError("请检查本机模型配置的所有者和权限，目录应为 700，文件应为 600。")


def validate(values):
    if not isinstance(values, dict) or not values.keys() <= ALLOWED or any(
            not isinstance(v, str) or not v.isprintable() for v in values.values()):
        raise ValueError("本机模型配置格式错误")
    return values


def load(path=PROFILE):
    try:
        check(path.parent, True)
        check(path)
        return validate(json.loads(path.read_text(encoding="utf8")))
    except FileNotFoundError:
        return {}


def save(values, path=PROFILE):
    validate(values)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(path.parent, True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf8") as fp:
        try:
            json.dump(values, fp)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(fp.name, path)
        finally:
            Path(fp.name).unlink(missing_ok=True)
