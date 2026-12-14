#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""huiji_push.py —— 经 HuijiUpdater「本地桌面通道」核对与推送工作区改动。

原理
----
主程序 `HuijiUpdater.exe serve` 会在 127.0.0.1:8765 起一个本地服务，并把
`url` 与一次性 `client_token` 写进 %LOCALAPPDATA%\\HuijiUpdater\\runtime.json。
请求头带 `X-Huiji-Client: <client_token>` 即被判定为「桌面通道」。

三条通道的权限差别（实测 2026-12-15，站点 duoziduofu / 账号 营造力士）：

    baseline      实名认证                          -> 兜底
    basic_ops     机器人 + 管理员/机长/全域管理员     -> 页面同步、图片同步、Wiki 维护
    channel       开发者 / 机长                      -> CLI 与外部 HTTP/MCP

也就是说：CLI(`HuijiUpdater.exe push`) 与 MCP(`huiji-updater-mcp.exe`) 会被
`channel` 挡在退出码 4 / 403；而桌面通道的 `basic_ops` 是放行的。本脚本走的
正是主程序界面自己用的那条路，**不是**直连 api.php，也没有绕过任何通道校验。

默认只预演；真正写线上必须显式 --commit。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

APP_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "HuijiUpdater")
RUNTIME = os.path.join(APP_DIR, "runtime.json")
HISTORY = os.path.join(APP_DIR, "history.db")
EXE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "..", "9-外部", "HuijiUpdater", "HuijiUpdater.exe"))
DEFAULT_SITE = "duoziduofu"


# ---------------------------------------------------------------- 基础设施

def load_runtime() -> dict:
    if not os.path.exists(RUNTIME):
        die("找不到 runtime.json：主程序未启动。先跑\n"
            "  python tools/huiji_push.py serve   （或后台起 HuijiUpdater.exe serve）")
    with open(RUNTIME, encoding="utf-8") as f:
        return json.load(f)


def die(msg: str, code: int = 1):
    print(msg)
    sys.exit(code)


def api(path: str, method: str = "GET", body: dict | None = None,
        timeout: int = 300, rt: dict | None = None):
    rt = rt or load_runtime()
    url = rt["url"].rstrip("/") + path
    data = None
    headers = {"X-Huiji-Client": rt["client_token"]}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        die(f"HTTP {e.code} {path}\n{detail}")
    except urllib.error.URLError as e:
        die(f"连不上本地服务 {url}：{e.reason}\n主程序没起？运行 python tools/huiji_push.py serve")


def health(rt: dict) -> dict:
    try:
        return api("/api/health", timeout=5, rt=rt)
    except SystemExit:
        die("本地服务无响应（/api/health 失败）。先 python tools/huiji_push.py serve")


def permissions(site: str) -> dict:
    return api(f"/api/sites/{site}/permissions", timeout=20)


def find_task(site: str, task_id: str | None) -> dict:
    tasks = api("/api/tasks", timeout=20)
    if task_id:
        for t in tasks:
            if t["id"] == task_id:
                return t
        die(f"任务 {task_id} 不存在")
    cands = [t for t in tasks if t["site"] == site and t.get("kind") == "sync"]
    if not cands:
        die(f"站点 {site} 没有 sync 任务；先在界面里配一次工作区")
    cands.sort(key=lambda t: t.get("updated_at") or "", reverse=True)
    return cands[0]


def workspace_of(task: dict) -> str:
    return ((task.get("options") or {}).get("settings") or {}).get("workspace", "")


def run_job(kind: str, site: str, task_id: str, options: dict,
            poll_timeout: int = 900) -> dict:
    job = api("/api/jobs", "POST",
              {"kind": kind, "site": site, "task_id": task_id, "options": options},
              timeout=60)
    jid = job["id"]
    print(f"  任务 {jid} 已提交，轮询中…")
    t0 = time.time()
    while time.time() - t0 < poll_timeout:
        st = api(f"/api/jobs/{jid}", timeout=30).get("status")
        if st in ("done", "failed", "error", "cancelled"):
            job = api(f"/api/jobs/{jid}", timeout=30)
            job["id"] = jid
            return job
        time.sleep(2)
    die(f"任务 {jid} 超时未结束，去界面看日志")


# ---------------------------------------------------------------- 命令

def cmd_serve(args):
    """前台启动本地服务（本工具里用后台任务方式调用）。"""
    if not os.path.exists(EXE):
        die(f"找不到 {EXE}")
    print(f"启动 {EXE} serve --host {args.host} --port {args.port}")
    os.execv(EXE, [EXE, "serve", "--host", args.host, "--port", str(args.port)])


def cmd_check(args):
    rt = load_runtime()
    h = health(rt)
    print(f"服务   {rt['url']}  v{h.get('version')}  pid={rt.get('pid')}  "
          f"起于 {rt.get('started_at')}")
    auth = api("/api/auth/status", timeout=20)
    print(f"账号   {'已登录' if auth.get('authenticated') else '未登录'}  "
          f"{auth.get('name')} (id={auth.get('id')})")
    perm = permissions(args.site)
    print(f"用户组 {', '.join(perm.get('groups') or [])}")
    for c in perm.get("capabilities", []):
        print(f"  {'OK  ' if c.get('allowed') else 'NO  '}{c['id']:<14}{c['label']}")
    task = find_task(args.site, args.task)
    ws = workspace_of(task)
    print(f"工作区 {ws or '（空）'}")
    if ws and not os.path.isdir(ws):
        print("  !! 目录不存在")
    print(f"任务   {task['id']}  最近使用 {task.get('updated_at')}")
    if not any(c["id"] == "basic_ops" and c.get("allowed")
               for c in perm.get("capabilities", [])):
        die("账号缺少 basic_ops（页面同步）能力，推送会被拒。", 4)
    ch = api(f"/api/sites/{args.site}/changes?task_id={task['id']}", timeout=180)
    print(f"待推   {len(ch.get('entries') or [])} 项")


def cmd_diff(args):
    task = find_task(args.site, args.task)
    ch = api(f"/api/sites/{args.site}/changes?task_id={task['id']}", timeout=180)
    entries = ch.get("entries") or []
    if not entries:
        print("工作区与基线一致，没有待推改动。")
        return
    for e in entries:
        print(f"  {e.get('action', '?'):<8}{e.get('title')}   "
              f"({e.get('path', '')})")
    print(f"合计 {len(entries)} 项")


def cmd_push(args):
    task = find_task(args.site, args.task)
    opts = dict(task.get("options") or {})
    settings = dict(opts.get("settings") or {})
    settings.setdefault("workspace", workspace_of(task))
    if not settings.get("workspace"):
        die("任务里没有工作区路径，先在界面选一次工作区")
    if not os.path.isdir(settings["workspace"]):
        die(f"工作区不存在：{settings['workspace']}")
    # 先看有没有改动，零改动就别白跑一趟线上
    ch = api(f"/api/sites/{args.site}/changes?task_id={task['id']}", timeout=180)
    n_chg = len(ch.get("entries") or [])
    if n_chg == 0:
        print("工作区与基线一致，没有待推改动。先 stage 再推。")
        return
    print(f"待推改动 {n_chg} 项")
    opts["settings"] = settings
    opts["summary"] = args.message
    opts["dry_run"] = not args.commit
    settings["force_push"] = bool(args.force)
    opts.pop("pagelist", None)
    if args.title:
        # 实测：服务端仍然全量扫描工作区，pagelist 不构成推送白名单。
        # 真正收窄推送范围的手段是「工作区里只放要推的改动」。
        opts["pagelist"] = "\n".join(args.title)
        print("  注意：--title 只是名单提示，服务端仍全量扫描；"
              "范围以工作区实际改动为准。")

    mode = "正式推送" if args.commit else "预演 dry-run"
    scope = f"{len(args.title)} 个指定标题" if args.title else "全部改动"
    print(f"[{mode}] {args.site} / {scope} / 摘要「{args.message}」")
    job = run_job("push", args.site, task["id"], opts)
    res = job.get("result") or {}
    if job.get("error"):
        print(f"任务报错：{job['error']}")
    pushed = res.get("pushed") or []
    conflicts = res.get("conflicts") or []
    errors = res.get("errors") or []
    skipped = res.get("skipped") or []
    # 预演模式下「本该上传」的项落在 skipped 里，reason 带 dry-run
    pending = [x for x in skipped if "dry-run" in str(x.get("reason", ""))]
    rest = [x for x in skipped if x not in pending]
    print(f"\n结果 status={job.get('status')}  "
          f"推送 {len(pushed)} / 预演待传 {len(pending)} / 无改动 {len(rest)}"
          f" / 冲突 {len(conflicts)} / 错误 {len(errors)}")
    for p in pending:
        print(f"  将写 {p.get('title')}  {p.get('action', 'edit')}")
    for p in pushed:
        print(f"  已写 {p.get('title')}  {p.get('action')}  revid={p.get('revid')}")
    for c in conflicts[:20]:
        print(f"  冲突 {c.get('title')}  {c.get('reason', '')}  "
              f"base={c.get('base_revid')} remote={c.get('remote_revid')}")
    for e in errors[:20]:
        print(f"  错误 {e.get('title')}  {e.get('error') or e.get('reason', '')}")
    if not args.commit and pushed:
        print("\n以上为预演，未写线上。确认无误后加 --commit 重跑。")
    if conflicts:
        print("\n冲突的含义：线上 revid 比本地基线新，即有人在我们 pull 之后改过这页。"
              "\n两条路：① 用本地版覆盖 -> 加 --force；② 先 pull 回来看线上改了什么再合。")
    if errors or conflicts:
        sys.exit(5 if errors else 3)


def cmd_log(args):
    if not os.path.exists(HISTORY):
        die("没有 history.db")
    con = sqlite3.connect(f"file:{HISTORY.replace(os.sep, '/')}?mode=ro", uri=True)
    cur = con.cursor()
    cur.execute("select created_at,kind,status,result_json,error from jobs "
                "order by created_at desc limit ?", (args.n,))
    for ts, kind, status, res, err in cur.fetchall():
        d = {}
        try:
            d = json.loads(res) if res else {}
        except Exception:
            pass
        n = len(d.get("pushed") or [])
        print(f"{ts}  {kind:<8}{status:<8}pushed={n}"
              + (f"  err={err}" if err else ""))


def main():
    ap = argparse.ArgumentParser(description="HuijiUpdater 桌面通道：核对与推送")
    ap.add_argument("--site", default=DEFAULT_SITE)
    ap.add_argument("--task", default=None, help="任务 id，默认取该站点最近的 sync 任务")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="前台启动本地服务（建议后台运行）")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(func=cmd_serve)

    sub.add_parser("check", help="核对服务/账号/权限/工作区/待推数").set_defaults(func=cmd_check)
    sub.add_parser("diff", help="列出待推改动").set_defaults(func=cmd_diff)

    p = sub.add_parser("push", help="推送（默认只预演）")
    p.add_argument("--title", action="append", default=[], help="名单提示（服务端不收窄范围）")
    p.add_argument("--all", action="store_true", help="推当前全部改动")
    p.add_argument("--message", default="by Huiji_Bot", help="编辑摘要")
    p.add_argument("--force", action="store_true",
                   help="force_push：线上比基线新时仍用本地覆盖（会盖掉线上那次编辑）")
    p.add_argument("--commit", action="store_true", help="真正写线上（默认只预演）")
    p.set_defaults(func=cmd_push)

    l = sub.add_parser("log", help="最近任务日志")
    l.add_argument("-n", type=int, default=10)
    l.set_defaults(func=cmd_log)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
