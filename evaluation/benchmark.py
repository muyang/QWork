"""在隔离工作区对照单模型与 Quote 三角色。默认仅验证调度，--live 最多调用 DeepSeek 12 次。"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from QWork.common import Problem, now
from QWork.server import App
from .cases import CASES, score


def _plan():
    if tuple(case["id"] for case in CASES) != ("growth", "outreach", "release"):
        raise ValueError("评测集已变化，请重新核对调用预算")
    for i, case in enumerate(CASES):
        for mode in (("crew", "single") if i % 2 else ("single", "crew")):
            yield case, mode


def _workspace(path, live):
    app = App(path)
    if live:
        from QWork import model_config
        profile = {k: v for k, v in model_config.load().items() if k.startswith("QWORK_DEEPSEEK_")}
        app.studio.profile = lambda: profile
    user = app.identity(app.login({
        "name": "Benchmark", "email": "benchmark@example.invalid", "password": secrets.token_urlsafe(24),
    }, setup=True))
    if not app.state(user)["studio"]["crew"]:
        raise Problem(503, "请用 Python 3.11+ 运行，或先设置 QWORK_QUOTE_PYTHON。")
    return app, user


def _execute(app, user, case, mode, provider):
    room = app.studio.request(user, ["rooms"], {"title": f"{case['title']} · {mode}", "scope": "private"})
    roles = ("researcher", "writer", "lead") if mode == "crew" else ("lead",)
    task = app.dispatch.request(user, [room["id"], "create"], {
        "mode": mode, "routes": dict.fromkeys(roles, provider), "case": case["id"],
        "goal": case["goal"], "acceptance": case["acceptance"], "confirm": True,
        "version": 0, "requestId": uuid4().hex,
    })
    app.dispatch.run_once()
    rooms = app.state(user)["studio"]["rooms"]
    current = next(r for r in rooms if r["id"] == room["id"] and r["scope"] == "private")
    job, = current["jobs"]
    if job["id"] != task["id"]:
        raise RuntimeError("评测任务不一致")
    result = {key: job.get(key) for key in ("id", "status", "models", "seconds", "text", "agents", "error")}
    complete = job["status"] == "REVIEW" and len(job["agents"]) == len(roles)
    tokens = [agent.get("tokens") for agent in job["agents"]]
    checked = score(case["id"], job["text"]) if complete else {}
    return {
        **result, "case": case["id"], "mode": mode, "complete": complete,
        "checks": checked, "passed": sum(checked.values()) if complete else None,
        "tokens": sum(tokens) if complete and None not in tokens else None,
    }


def _summary(results):
    summary = {}
    for mode in ("single", "crew"):
        rows = [r for r in results if r["mode"] == mode and r["complete"]]
        summary[mode] = {
            "completed": len(rows),
            "acceptedByChecks": sum(all(r["checks"].values()) for r in rows),
            "passed": sum(r["passed"] for r in rows),
            "checks": sum(len(r["checks"]) for r in rows),
            "tokens": sum(r["tokens"] for r in rows) if rows and all(r["tokens"] is not None for r in rows) else None,
            "seconds": round(sum(r["seconds"] for r in rows), 3),
        }
    return summary


def _save(out, report):
    report["summary"] = _summary(report["results"])
    report["updated"] = now()
    out.seek(0)
    json.dump(report, out, ensure_ascii=False, indent=2)
    out.write("\n")
    out.truncate()
    out.flush()


def benchmark(out, live):
    provider = "deepseek" if live else "demo"
    note = "单轮合成样本，仅供机械验收与人工复核" if live else "本地模拟仅验证调度，分数不代表模型质量"
    print(note, flush=True)
    report = {"started": now(), "provider": provider, "note": note, "cases": CASES,
              "complete": False, "results": []}
    _save(out, report)
    # The model adapters read environment variables before the saved profile.
    env = {k: v for k, v in os.environ.items() if not k.startswith("QWORK_")
           or k == "QWORK_QUOTE_PYTHON" or (live and k.startswith("QWORK_DEEPSEEK_"))}
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, env, clear=True):
        app, user = _workspace(Path(tmp) / "benchmark.db", live)
        for case, mode in _plan():
            print(f"{case['id']} · {mode}", end=" · ", flush=True)
            result = _execute(app, user, case, mode, provider)
            report["results"].append(result)
            _save(out, report)
            if not result["complete"]:
                print(result["error"] or result["status"], flush=True)
                return False
            detail = (f"{result['passed']}/{len(result['checks'])} · {result['tokens']} tokens"
                      if live else "调度完成")
            print(f"{detail} · {result['seconds']} s", flush=True)
    report["complete"] = True
    _save(out, report)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true", help="使用已配置的 DeepSeek，可能产生费用")
    parser.add_argument("--out", required=True, type=Path, help="报告路径，须为新文件")
    args = parser.parse_args()
    try:
        output = args.out.open("x", encoding="utf-8")
    except FileExistsError:
        parser.error("报告文件已存在，拒绝覆盖")
    with output:
        try:
            if not benchmark(output, args.live):
                raise SystemExit("评测提前停止，已保存部分结果，未重试。")
        except Problem as exc:
            raise SystemExit(f"评测停止，未重试。{exc.message}") from None
    print(f"报告已保存至 {args.out}")


if __name__ == "__main__":
    main()
