#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 sysop 账号经 MediaWiki API 把本地框架文件批量上传到多子多福 wiki。

用法（在 wiki/ 目录下运行）：
    python tools/sysop_upload.py --dry-run                    # 只检查文件，不联网
    python tools/sysop_upload.py --cookie-file Temp/cookie.txt # 【推荐】从文件读 Cookie
    python tools/sysop_upload.py                              # 直接 API 登录（可能被 CF 403 拦截）
    python tools/sysop_upload.py --only modules               # 只传某一类

【取 Cookie】Chrome/Edge 登录目标站 → F12 → Network → 勾选「停用缓存」→ 刷新 →
点页面自身请求 → Headers → Request Headers → 复制 Cookie 整行，粘贴到 Temp/cookie.txt 保存。
★ 不要在命令行直接写 Cookie：里面全是分号，PowerShell 会当命令分隔符截断。用 --cookie-file。
★ Cookie 必须取自目标站（duoziduofu.huijiwiki.com），www.huijiwiki.com 的无效。
Cookie 属敏感信息，别发给别人、别提交 git（Temp/ 已被 .gitignore 忽略）。
上传顺序按依赖关系排列；重复执行是安全的（内容相同返回 NoChange 视为成功）。
"""
import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://duoziduofu.huijiwiki.com/api.php"
HERE = os.path.dirname(os.path.abspath(__file__))          # wiki/tools
WIKI = os.path.dirname(HERE)                               # wiki/
ROOT = os.path.dirname(WIKI)                               # 工作区根目录

# (本地相对路径, 线上页面标题, 类别)
PAGES = [
    ("modules/数据函数.lua",             "Module:数据函数",   "modules"),
    ("modules/Ref.lua",                  "Module:Ref",        "modules"),
    ("modules/Ref_data.lua",             "Module:Ref/data",   "modules"),
    ("modules/信息框.lua",               "Module:信息框",     "modules"),
    ("modules/数据表.lua",               "Module:数据表",     "modules"),
    ("modules/搜索器.lua",               "Module:搜索器",     "modules"),
    ("modules/列表.lua",                 "Module:列表",       "modules"),
    ("../templates/模板_人物信息框.wiki", "Template:人物信息框", "templates"),
    ("../templates/模板_势力信息框.wiki", "Template:势力信息框", "templates"),
    ("../templates/模板_Ref.wiki",        "Template:Ref",      "templates"),
    # 人物条目页的新建预加载骨架；源在 wiki 仓库内（其他模板源在工作区根目录）
    ("templates/模板_人物页面_preload.wiki", "Template:人物页面/preload", "templates"),
    # 首页表单编辑链路：页头模板 + 分类框 + 表单定义 + 首页本体（源均在 wiki 仓库内）
    ("templates/模板_首页页头.wiki",      "Template:首页页头",  "templates"),
    ("templates/模板_首页分类框.wiki",    "Template:首页分类框", "templates"),
    ("forms/表单_首页.wiki",              "Form:首页",          "forms"),
    ("../Data/人物/张谈.json",            "Data:人物/张谈.json", "data"),
    ("../Data/人物/桂冈.json",            "Data:人物/桂冈.json", "data"),
    ("../pages/张谈.wiki",                "张谈",              "pages"),
    ("../pages/桂冈.wiki",                "桂冈",              "pages"),
    ("pages/首页.wiki",                   "首页",              "pages"),
]


def api(opener, params, post=False):
    params = dict(params)
    params["format"] = "json"
    if post:
        req = urllib.request.Request(
            API, data=urllib.parse.urlencode(params).encode("utf-8"))
    else:
        req = urllib.request.Request(
            API + "?" + urllib.parse.urlencode(params))
    try:
        with opener.open(req, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise RuntimeError(
                "HTTP 403：被 Cloudflare 人机验证拦截。请在浏览器登录该站并过验证后，"
                "用 --cookie 传入完整 Cookie 头（见脚本顶部说明）。") from exc
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只检查文件，不联网")
    ap.add_argument("--only", choices=["modules", "templates", "forms", "data", "pages"],
                    help="只上传某一类")
    ap.add_argument("--cookie", help="完整 Cookie 请求头（分号多，PowerShell 下勿用，改用 --cookie-file）")
    ap.add_argument("--cookie-file", help="存有完整 Cookie 请求头的文本文件（推荐，避免 shell 分号截断）")
    ap.add_argument("--authkey", help="灰机授权 key，作为 X-authkey 请求头")
    ap.add_argument("--ua", default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    help="User-Agent，需与取 Cookie 的浏览器一致")
    args = ap.parse_args()

    targets = [(os.path.normpath(os.path.join(WIKI, rel)), title, kind)
               for rel, title, kind in PAGES
               if not args.only or kind == args.only]

    missing = []
    print("计划上传 %d 个页面：" % len(targets))
    for path, title, kind in targets:
        ok = os.path.isfile(path)
        print("  [%s] %-24s <- %s (%d bytes)" %
              ("OK" if ok else "缺失", title,
               os.path.relpath(path, ROOT),
               os.path.getsize(path) if ok else 0))
        if not ok:
            missing.append(path)
    if missing:
        print("\n有 %d 个文件缺失，中止。" % len(missing))
        return 1
    if args.dry_run:
        print("\n--dry-run：未联网、未写入。")
        return 0

    cookie_header = args.cookie
    if args.cookie_file:
        with open(args.cookie_file, encoding="utf-8") as f:
            cookie_header = f.read().strip()
        if cookie_header.lower().startswith("cookie:"):
            cookie_header = cookie_header.split(":", 1)[1].strip()
        print("已从 %s 读取 Cookie（%d 字符）" %
              (args.cookie_file, len(cookie_header)))
        if "cf_clearance" not in cookie_header or "huiji_session" not in cookie_header:
            print("⚠ Cookie 缺少 cf_clearance 或 huiji_session，Cloudflare/登录验证可能失败。")
            print("  请确认：从目标站 duoziduofu.huijiwiki.com 取的、含完整会话的完整 Cookie 行。")

    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [("User-Agent", args.ua)]
    if args.authkey:
        opener.addheaders.append(("X-authkey", args.authkey))
    if cookie_header:
        # 浏览器已过 Cloudflare 验证并登录，直接用它的会话，跳过 API 登录。
        opener.addheaders.append(("Cookie", cookie_header))
        print("使用浏览器会话（不再走 API 登录、不再需要用户名密码）。")
    else:
        user = os.environ.get("HUIJI_USERNAME") or input("管理员用户名: ").strip()
        pwd = os.environ.get("HUIJI_PASSWORD") or getpass.getpass("密码: ")
        if not user or not pwd:
            print("缺少凭据，中止。")
            return 1
        try:
            token = api(opener, {"action": "query", "meta": "tokens",
                                 "type": "login"})["query"]["tokens"]["logintoken"]
            res = api(opener, {"action": "login", "lgname": user,
                               "lgpassword": pwd, "lgtoken": token}, post=True)
            if res.get("login", {}).get("result") != "Success":
                print("登录失败：", res.get("login", {}).get("reason", res))
                return 1
        except Exception as exc:
            print("登录阶段出错：%s" % exc)
            print("提示：若是 403，说明被 Cloudflare 拦截，请改用 --cookie。")
            return 1
        print("已以 %s 登录。\n" % user)

    try:
        csrf = api(opener, {"action": "query", "meta": "tokens",
                            "type": "csrf"})["query"]["tokens"]["csrftoken"]
    except Exception as exc:
        print("取 csrf token 出错：%s" % exc)
        return 1

    ok_count = 0
    for path, title, kind in targets:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        try:
            res = api(opener, {
                "action": "edit", "title": title, "text": text,
                "token": csrf, "bot": "1",
                "summary": "sysop 部署 %s（%s）" % (title, kind),
            }, post=True)
            if "error" in res:
                print("  [失败] %-24s %s" % (title, res["error"].get("info")))
                continue
            result = res["edit"]["result"]
            print("  [%s] %s" % (result, title))
            if result in ("Success", "NoChange"):
                ok_count += 1
        except Exception as exc:
            print("  [失败] %-24s %s" % (title, exc))

    print("\n完成：%d/%d 个页面成功。" % (ok_count, len(targets)))
    return 0 if ok_count == len(targets) else 2


if __name__ == "__main__":
    sys.exit(main())
