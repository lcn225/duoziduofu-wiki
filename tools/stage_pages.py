#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把仓库里的文件，按 HuijiUpdater 工作区规则渲染进 workdir/pages/。

本脚本【不联网、不写线上、不调 api.php】。它的职责只有一个：
把「仓库内容」翻译成「updater 认识的本地文件」，然后由 updater 自己的
status / push 去决定能不能推。

为什么要这样分层（2026-12-12 站长答复后的定案）：

  通道：页面初创 → HuijiUpdater 批量推送（站长认可，官方工具）
        页面更新 → 仍然没有认可通道，本脚本一律不碰

  所以本脚本从不「覆盖」。它只负责：
    1. 按 page-map.json 把仓库文件对到线上标题，算出本地文件名（转义照抄 updater）；
    2. 跟工作区里的文件比对 —— 工作区是 pull 下来的，有 = 线上已有；
    3. 把「新建」的放进去，把「已存在」的按类别分开报告。

  Data: 页是我们自己的数据（权威、整页覆盖），可以更新；
        其余页面若线上已有，一律跳过 —— 那些是社区的内容。

用法（在 wiki/ 目录下运行）：
    python tools/stage_pages.py --dry-run
        只打印映射结果与分类，不写任何文件。先跑这个。

    python tools/stage_pages.py --status
        在 --dry-run 基础上，报告基线（manifest）的同步时间与可信度。

    python tools/stage_pages.py --stage
        真正写入工作区 pages/（只写「新建」的；Data 加 --include-data 才写）。
        条目页（pages/<实体类>/）的标题就是文件名，自动推导，不必登记进 --
        批量建条目时只管往 pages/人物/ 丢文件，page-map.json 不用动。

        ⚠ 但「新建的条目页」默认【不写】，要加 --include-pages 才写。
          原因：pages/ 自 2026-12-12 起定位为「正文草稿与互审区」，里面可能
          躺着未定稿的稿子。不设这道闸，一次 --stage 就会把半成品当成新建页推上线。
          受保护的是 6 个实体子目录（见 DRAFT_DIRS）；pages/ 根下的首页、年表
          属确定产物，不受影响，照常可推。

    python tools/stage_pages.py --commands
        打印接下来该手敲的 updater 命令（含 --dry-run 预演那条）。

工作区默认 9-外部/updater_ws（不在任何仓库内，由 updater pull 生成基线）。
没有工作区就先在 updater 里对该站点 pull 一次 —— 脚本没有基线会拒绝 --stage。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))      # wiki/tools
WIKI = os.path.dirname(HERE)                           # wiki/
ROOT = os.path.dirname(WIKI)                           # 工作区根
DEFAULT_WS = os.path.join(ROOT, "9-外部", "updater_ws")
MAP_FILE = os.path.join(HERE, "page-map.json")

# pages/ 下这些子目录属于「正文草稿」，里面的新文件默认不进推送清单。
# pages/ 根下的首页、多子多福大事年表等聚合页是确定产物，不在此列。
DRAFT_DIRS = (
    "pages/人物",
    "pages/功法",
    "pages/势力",
    "pages/地理",
    "pages/概念",
    "pages/法器",
)

SITE = "duoziduofu"

# updater 的转义规则（见 帮助:灰机Wiki数据更新器/v3 的符号表）
ESCAPE = [
    ("\\", "_0_"),
    ("/", "_1_"),
    (":", "_2_"),
    ("*", "_3_"),
    ('"', "_4_"),
    ("?", "_5_"),
    ("<", "_6_"),
    (">", "_7_"),
]


def target_filename(title):
    """线上标题 → 工作区 pages/ 下的文件名（按实测规律，不照抄文档）。"""
    ns, sep, rest = title.partition(":")
    if not sep:                       # 主命名空间
        base, ext = title, ".wiki"
    elif ns == "模块":
        base, ext = rest, ".lua"      # 前缀去掉，扩 .lua
    elif ns == "Data":
        base, ext = rest, ""          # 前缀去掉，标题自带 .json
    else:                             # 模板 / 分类 / Form
        base, ext = title, ".wiki"    # 前缀保留
    for ch, code in ESCAPE:
        base = base.replace(ch, code)
    return base + ext


class Target(object):
    __slots__ = ("src", "title", "dst_name")

    def __init__(self, src, title):
        self.src = src
        self.title = title
        self.dst_name = target_filename(title)

    @property
    def is_data(self):
        return self.title.startswith("Data:")

    @property
    def is_draft(self):
        """是否属于正文草稿区（6 个实体子目录）。新文件默认不推。"""
        return any(self.src.startswith(d + "/") for d in DRAFT_DIRS)


def load_map():
    if not os.path.isfile(MAP_FILE):
        raise SystemExit("找不到映射表：%s" % MAP_FILE)
    with open(MAP_FILE, encoding="utf-8") as f:
        raw = json.load(f)
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def collect():
    """按映射表 + pages/ 自动推导产出 Target，并做校验。

    条目页（pages/**）的标题就是文件名，不存在歧义，因此不必登记 ——
    批量建条目时不用为每个新页手改 page-map.json。
    模板 / 模块 / Form / Data 的标题仍需显式登记（见 page-map.json 顶部说明）。
    """
    mapping = load_map()
    targets, seen, problems = [], {}, []

    for rel, title in sorted(mapping.items()):
        src = os.path.join(WIKI, rel.replace("/", os.sep))
        if not os.path.isfile(src):
            problems.append("映射表登记了但文件不存在：%s" % rel)
            continue
        t = Target(rel, title)
        if t.dst_name in seen:
            problems.append("落盘重名：%s 与 %s 都会写成 pages/%s"
                            % (seen[t.dst_name], title, t.dst_name))
            continue
        seen[t.dst_name] = title
        targets.append(t)

    # pages/ 下的条目页：标题 = 文件名，自动推导
    base = os.path.join(WIKI, "pages")
    for dirpath, _dirs, files in os.walk(base):
        for fn in sorted(files):
            if not fn.endswith(".wiki"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), WIKI).replace(os.sep, "/")
            if rel in mapping:            # 映射表里显式登记过的，以表为准
                continue
            if rel.startswith("pages/分类/"):
                # 分类页必须显式登记：文件名当标题会丢掉「分类:」前缀，
                # 撞上同名的主命名空间页面。2026-12-12 实测踩过（pages/分类/人物.wiki → 标题「人物」）。
                problems.append("分类页必须登记 page-map.json：%s" % rel)
                continue
            t = Target(rel, fn[:-5])
            if t.dst_name in seen:
                problems.append("落盘重名：%s 与 %s 都会写成 pages/%s"
                                % (seen[t.dst_name], t.title, t.dst_name))
                continue
            seen[t.dst_name] = t.title
            targets.append(t)

    # 模板 / 模块 / Form / Data 必须登记，漏一个就可能推错标题
    known = set(mapping)
    for d in ("templates", "modules", "forms"):
        p = os.path.join(WIKI, d)
        if not os.path.isdir(p):
            continue
        for fn in os.listdir(p):
            if fn.endswith((".wiki", ".lua")):
                rel = "%s/%s" % (d, fn)
                if rel not in known:
                    problems.append("未登记的文件：%s（请补进 page-map.json）" % rel)
    for dirpath, _dirs, files in os.walk(os.path.join(WIKI, "data")):
        for fn in files:
            if not fn.endswith(".json"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), WIKI).replace(os.sep, "/")
            if rel not in known:
                problems.append("未登记的文件：%s（请补进 page-map.json）" % rel)

    if problems:
        print("映射表与仓库不一致，中止：")
        for p in problems:
            print("  - " + p)
        raise SystemExit(2)
    return targets


def stage_copy(src, dst):
    """写入工作区，换行统一成 LF。

    仓库是 CRLF（git 在 Windows 上会转），线上是 LF。不归一的话，
    每次推送线上历史都会显示「整文件重写」——DEPLOY.md 第六节已记过这个坑。
    """
    with open(src, "rb") as f:
        data = f.read()
    data = data.replace(b"\r\n", b"\n")
    with open(dst, "wb") as f:
        f.write(data)


def load_baseline(ws):
    """读工作区 manifest，返回 (已存在文件名集合, 最近同步时间)。"""
    mf = os.path.join(ws, ".huiji", "manifest.json")
    if not os.path.isfile(mf):
        return None, None
    with open(mf, encoding="utf-8") as f:
        files = json.load(f).get("files", {})
    names, latest = set(), ""
    for path, meta in files.items():
        names.add(os.path.basename(path))
        ts = meta.get("synced_at") or ""
        if ts > latest:
            latest = ts
    return names, latest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default=DEFAULT_WS,
                    help="updater 工作区根目录（默认 %s）" % os.path.relpath(DEFAULT_WS, ROOT))
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件（默认行为）")
    ap.add_argument("--status", action="store_true", help="附报基线可信度")
    ap.add_argument("--stage", action="store_true", help="写入工作区 pages/")
    ap.add_argument("--include-data", action="store_true",
                    help="允许写已存在的 Data 页（Data 是我们自己的数据）")
    ap.add_argument("--include-pages", action="store_true",
                    help="允许写「新建的条目页」（pages/ 下 6 个实体子目录）。"
                         "默认不写 —— 那里是正文草稿区，可能含未定稿内容。"
                         "确认整批草稿都已定稿后再加此参数")
    ap.add_argument("--also", default="",
                    help="强制重推线上已存在的文件（写仓库相对路径，逗号分隔）。"
                         "用于我们自己建的模块/模板升级，如 modules/Ref_data.lua")
    ap.add_argument("--commands", action="store_true", help="打印后续 updater 命令")
    args = ap.parse_args()

    ws = os.path.abspath(args.workspace)
    baseline, synced = load_baseline(ws)
    targets = collect()

    new, draft, data_exists, skip = [], [], [], []
    for t in targets:
        if baseline is None or t.dst_name not in baseline:
            # 「线上没有」分两种：框架/聚合页可推，正文草稿默认拦下
            (draft if t.is_draft else new).append(t)
        elif t.is_data:
            data_exists.append(t)
        else:
            skip.append(t)

    print("工作区：%s" % ws)
    if baseline is None:
        print("⚠ 没有 .huiji/manifest.json —— 无法判断线上是否已有这些页面。")
        print("  请先在 updater 里对 %s 执行一次 pull，再回来跑本脚本。" % SITE)
    else:
        print("基线：%d 个页面（最近同步 %s）" % (len(baseline), synced or "未知"))
    if args.status and baseline is not None:
        print("--status：基线可用，「新建」一列即线上不存在，可以推。")

    print("\n仓库共 %d 个文件：新建 %d / 草稿区新增 %d / Data 已存在 %d / 其余已存在 %d"
          % (len(targets), len(new), len(draft), len(data_exists), len(skip)))

    def show(tag, items, note):
        if not items:
            return
        print("\n【%s】%s" % (tag, note))
        for t in items:
            print("  %-26s %s  ->  pages/%s" % (t.title, t.src, t.dst_name))

    show("新建", new, "线上不存在，可经 updater 推送")
    show("草稿区新增", draft,
         "pages/ 下的正文草稿，默认不推；整批定稿后加 --include-pages 才写")
    show("Data 已存在", data_exists,
         "线上已有；Data 是我们自己的数据，但需 --include-data 才写")
    show("跳过", skip, "线上已有，属社区内容，不覆盖")

    to_write = list(new)
    if args.include_pages:
        to_write += draft
    if args.include_data:
        to_write += data_exists

    if to_write:
        extra = []
        if args.include_pages and draft:
            extra.append("草稿区 %d" % len(draft))
        if args.include_data and data_exists:
            extra.append("Data 已存在 %d" % len(data_exists))
        print("\n待写合计 %d 个%s" % (len(to_write),
              "（含 %s）" % "、".join(extra) if extra else ""))

    # --also：强制重推我们自己建、线上已存在的文件（模块/模板升级）
    forced_srcs = [s.strip() for s in args.also.split(",") if s.strip()]
    if forced_srcs:
        by_src = {t.src: t for t in targets}
        missing = [s for s in forced_srcs if s not in by_src]
        if missing:
            print("\n--also 指定的文件不在仓库映射里，中止：")
            for s in missing:
                print("  - " + s)
            return 2
        forced = [by_src[s] for s in forced_srcs]
        to_write = forced + [t for t in to_write if t.src not in forced_srcs]
        print("\n【--also 强制重推】%s" % "、".join(t.title for t in forced))

    if args.stage:
        if not to_write:
            print("\n没有要写的文件。")
        elif baseline is None:
            print("\n拒绝 --stage：没有基线。宁可不传，也不能盲推。")
            return 1
        else:
            dst_dir = os.path.join(ws, "pages")
            os.makedirs(dst_dir, exist_ok=True)
            print("\n写入 %s：" % dst_dir)
            for t in to_write:
                stage_copy(os.path.join(WIKI, t.src),
                           os.path.join(dst_dir, t.dst_name))
                print("  [写入] %s" % t.dst_name)
            print("\n共写入 %d 个文件。" % len(to_write))

    if args.commands:
        print("\n接下来手动执行（先预演，看清标题再真推）：")
        print("  huiji-updater status --site %s --json" % SITE)
        if to_write:
            paths = ",".join("pages/" + t.dst_name for t in to_write)
            print("  huiji-updater push --site %s --path %s \\\n"
                  "      --message \"初创：模板/模块/Data 框架\" --dry-run" % (SITE, paths))
            print("  # 预演输出的标题对得上，再去掉 --dry-run 跑一次")
        else:
            print("  （本次没有可推文件）")

    return 0


if __name__ == "__main__":
    sys.exit(main())
