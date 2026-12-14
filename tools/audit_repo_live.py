#!/usr/bin/env python3
"""仓库 ↔ 线上 页面集合对账（L0，只读）。

回答一个问题：GitHub 仓库里的页面和灰机站上的页面，缺哪一边？
判据是**页面标题**，不是文件路径——Data 页带 .json 后缀、模块子页把 / 转义成 _1_，
标题才是唯一事实源（见 tools/page-map.json）。

仓库侧标题 = page-map.json 的值（仅限文件真实存在的条目）
          ∪ pages/ 下未登记 .wiki 的文件名（分类目录补 `分类:` 前缀）
线上侧标题 = 工作区 .huiji/manifest.json 的 title 字段

三段差集：
  两边都有  → 由 ship.py --stage 搬运，仓库是源
  只在仓库  → 未推上去（或按设计不上线，如 data/设定/ 的 Data）
  只在线    → 平台自带件、旧命名残留、或漏稿
只在线清单的解释与处置见 docs/live-only-pages.md，别每次重新推断。

用法：
    python tools/audit_repo_live.py
    python tools/audit_repo_live.py --manifest ../9-外部/updater_ws/.huiji/manifest.json
    python tools/audit_repo_live.py --list-only   # 只打印「只在线」明细
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import Counter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MANIFEST = os.path.join(
    os.path.dirname(REPO_ROOT), "9-外部", "updater_ws", ".huiji", "manifest.json"
)
SCAN_DIRS = ("pages", "templates", "modules", "data", "forms")
SKIP_NAMES = {"DEPLOY.md", ".gitkeep"}
SKIP_EXT = (".md", ".py", ".csv")


def page_title(entry):
    """page-map 的值可能是字符串，也可能是带 title 的对象（旧格式）。"""
    if entry is None:
        return None
    if isinstance(entry, str):
        return entry
    return entry.get("title")


def load_page_map(repo_root):
    path = os.path.join(repo_root, "tools", "page-map.json")
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def derive_title(rel_path):
    """未登记文件的标题推导，只覆盖 pages/ 下的 .wiki（主命名空间与分类）。"""
    parts = rel_path.split("/")
    name = os.path.basename(rel_path)[:-5]
    if len(parts) > 2 and parts[1] == "分类":
        return "分类:" + name
    return name


def repo_titles(repo_root, page_map):
    """返回 (标题→路径, 未登记文件列表)。

    未登记的文件不进 page-map 就没有线上标题，ship.py 会直接中止；
    这类文件不参与差集，但要单独报出来，否则会对账“看起来全对”而漏推。
    """
    titles = {}
    unregistered = []
    for top in SCAN_DIRS:
        base = os.path.join(repo_root, top)
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in files:
                rel = os.path.relpath(os.path.join(root, name), repo_root)
                rel = rel.replace("\\", "/")
                if rel.startswith("data/gen/") or name in SKIP_NAMES:
                    continue
                if name.endswith(SKIP_EXT):
                    continue
                title = page_title(page_map.get(rel))
                if not title and top == "pages" and name.endswith(".wiki"):
                    title = derive_title(rel)
                if title:
                    titles.setdefault(title, rel)
                elif not (top == "modules" and name.endswith(".json")):
                    unregistered.append(rel)
    return titles, unregistered


def load_live(manifest_path):
    with io.open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)
    files = manifest.get("files", manifest)
    return {v["title"]: v for v in files.values() if "title" in v}


def main(argv=None):
    parser = argparse.ArgumentParser(description="仓库 ↔ 线上 页面集合对账")
    parser.add_argument("--repo", default=REPO_ROOT, help="仓库根（默认脚本所在仓库）")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST, help="工作区 manifest.json 路径")
    parser.add_argument("--list-only", action="store_true", help="只打印「只在线」明细")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.manifest):
        sys.stderr.write(
            "找不到 manifest：%s\n"
            "工作区不在默认位置时用 --manifest 指定（工作区绝不可设在仓库内）。\n" % args.manifest
        )
        return 2

    page_map = load_page_map(args.repo)
    repo, unregistered = repo_titles(args.repo, page_map)
    live = load_live(args.manifest)

    both = sorted(set(repo) & set(live))
    repo_only = sorted(set(repo) - set(live))
    live_only = sorted(set(live) - set(repo))

    def bucket(titles):
        return Counter(t.split(":")[0] if ":" in t else "主" for t in titles)

    if not args.list_only:
        print("仓库标题 %d ｜ 线上页面 %d ｜ 两边都有 %d"
              % (len(repo), len(live), len(both)))
        print("只在仓库 %d  %s" % (len(repo_only), dict(bucket(repo_only))))
        print("只在线   %d  %s" % (len(live_only), dict(bucket(live_only))))
        print()
        print("只在仓库的明细（未推 / 按设计不上线）：")
        for title in repo_only:
            print("  %-40s %s" % (title, repo[title]))
        print()
        if unregistered:
            print("⚠ 未登记 page-map（ship.py 会中止，先登记再对账）：")
            for rel in sorted(unregistered):
                print("  %s" % rel)
            print()

    print("只在线明细（平台件 / 旧命名残留 / 漏稿，处置见 docs/live-only-pages.md）：")
    for title in live_only:
        print("  %-40s revid=%s" % (title, live[title].get("revid")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
