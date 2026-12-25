"""Interactive, service-host-only model setup."""
import getpass
import os
import sqlite3
import sys

from model_config import DEFAULT_DB, FIELDS, PROFILE, load, save
from studio import NAMES, models


def choose_user():
    if DEFAULT_DB.exists():
        db = sqlite3.connect(DEFAULT_DB.as_uri()+"?mode=ro", uri=True)
        try:
            people = db.execute("SELECT id,name,email FROM users WHERE role != 'viewer'").fetchall()
        finally:
            db.close()
        for index, (_, name, email) in enumerate(people, 1):
            print(index, name, email)
        if people:
            choice = input("选择本人正式账号编号，勿绑定他人账号 > ").strip()
            if choice in map(str, range(1,len(people)+1)):
                return people[int(choice)-1][0]
    print("未选中账号。请先在 http://127.0.0.1:18780 注册正式账号。")
    return None


def main():
    if not sys.stdin.isatty():
        raise ValueError("请在本机交互终端运行")
    print("QWork · 本机模型配置\n密钥明文保存在个人文件中（权限 600），请保护好本机账号。\n", PROFILE)
    print("API 通道默认供可写成员使用，视频默认仅管理员。可先在后台管理中限制权限。")
    while True:
        values = load()
        options = list(FIELDS)
        for i,key in enumerate(options,1):
            label = "本地已保存" if "QWORK_"+key.upper()+"_"+FIELDS[key][0] in values else "未保存"
            print(i,NAMES[key],label)
        choice = input("选择通道编号，直接回车退出 > ").strip()
        if not choice:
            return
        if choice not in map(str,range(1,len(options)+1)):
            continue
        key = options[int(choice)-1]
        prefix = "QWORK_"+key.upper()+"_"
        if any(prefix+f in os.environ for f in FIELDS[key]):
            print("启动服务时设置的同名环境变量优先。")
        action = input("回车编辑，输入 DELETE 清除该通道的本地配置 > ").strip()
        if action == "DELETE":
            for field in FIELDS[key]:
                values.pop(prefix+field,None)
        elif action:
            continue
        else:
            if key in ("codex","claude"):
                actor = choose_user()
                if not actor:
                    continue
                values[prefix+"USER"] = actor
                if key=="claude":
                    values.pop(prefix+"PORT", None)
                    values.pop(prefix+"LOGIN", None)
                    values[prefix+"SSH"] = input("已验证主机指纹的 SSH 别名 > ").strip()
                    values[prefix+"MODE"] = "api" if input("输入 api 使用自动调用，回车使用 Mac 交互终端 > ").strip()=="api" else "terminal"
            else:
                token = getpass.getpass("按量 API Key（隐藏输入，回车保留已保存密钥） > ").strip()
                if token:
                    values[prefix+"KEY"] = token
                model = input("公开模型 ID（Seedance 必填，回车保留或使用默认，输入 - 重置） > ").strip()
                if model == "-":
                    values.pop(prefix+"MODEL",None)
                elif model:
                    values[prefix+"MODEL"] = model
                if key=="bailian":
                    workspace = input("北京业务空间 ID（回车保留，输入 - 使用默认） > ").strip()
                    if workspace:
                        values.pop(prefix+"BASE_URL",None)
                    if workspace == "-":
                        values.pop(prefix+"WORKSPACE",None)
                    elif workspace:
                        values[prefix+"WORKSPACE"] = workspace
            with models.using_config(values):
                result = models.describe(key)
            if not result["configured"]:
                print("未保存。",result["hint"])
                continue
        save(values)
        print("配置已更新。请刷新正式工作区，在 AI 工作室 → 可用模型中测试。")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt,EOFError):
        print("已取消")
    except (ValueError,OSError,sqlite3.Error) as exc:
        sys.exit(str(exc))
