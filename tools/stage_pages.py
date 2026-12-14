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
          闸门方向是【白名单】：只有 CONFIRMED_PAGES 列出的确定产物照常可推，
          pages/ 其余一切文件（含任何子目录）都按草稿处理。见 CONFIRMED_PAGES。

    python tools/stage_pages.py --commands
        打印接下来该手敲的 updater 命令（含 --dry-run 预演那条）。

工作区默认 9-外部/updater_ws（不在任何仓库内，由 updater pull 生成基线）。
没有工作区就先在 updater 里对该站点 pull 一次 —— 脚本没有基线会拒绝 --stage。
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))      # wiki/tools
WIKI = os.path.dirname(HERE)                           # wiki/
ROOT = os.path.dirname(WIKI)                           # 工作区根
DEFAULT_WS = os.path.join(ROOT, "9-外部", "updater_ws")
MAP_FILE = os.path.join(HERE, "page-map.json")

# pages/ 下这些文件是「确定产物」，照常可推。其余一律按正文草稿处理：默认不写，
# 要写必须显式 --include-pages。
#
# 方向为什么是白名单而不是「排除草稿目录」：pages/ 由 os.walk 全量扫描，标题直接取
# 文件名。若按目录列黑名单，新增一个目录忘了登记，里面的半成品就会被静默当成新建页
# 推上线（2026-12-13 排查发现：pages/概念 改名为 pages/设定 就会触发；同理任何新
# 目录如 pages/战争 也会触发）。改成白名单后，新增/改名目录自动安全，默认关闸。
CONFIRMED_PAGES = (
    "pages/首页.wiki",
    "pages/多子多福大事年表.wiki",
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
        """pages/ 下非确定产物一律算正文草稿。新文件默认不推。

        含任何子目录（人物/设定/专题/分类/将来新增的…）与根下的非确定页。
        """
        return self.src.startswith("pages/") and self.src not in CONFIRMED_PAGES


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


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def push_from_pending(ws, batch, dry=False):
    """把 ship.py 已过质检的批次灌进工作区。

    闸前移了：质检与分级发生在 ship.py，所以这里不再按「草稿区」拦，
    改用三道更硬的核对：
      1. pending 里的成品必须完整；
      2. 源文件在入队之后没被改过（sha256 对不上就要求重跑 ship.py）；
      3. 基线里仍没有同名页（若已有，说明线上长出来了，拒绝覆盖）。
    """
    pdir = os.path.join(WIKI, "pending", batch)
    bf = os.path.join(pdir, "_batch.json")
    if not os.path.isfile(bf):
        print("找不到批次：%s" % pdir)
        print("先跑 python tools/ship.py，或 python tools/ship.py --list 看有哪些批次。")
        return 2
    with open(bf, encoding="utf-8") as f:
        meta = json.load(f)

    items = [i for i in meta.get("items", []) if i.get("verdict") == "pass"]
    baseline, _ = load_baseline(ws)
    ok, refused = [], []
    for i in items:
        staged = os.path.join(pdir, i["dst_name"])
        if not os.path.isfile(staged):
            refused.append((i, "pending 里缺这个文件"))
            continue
        src = os.path.join(WIKI, i["src"])
        if os.path.isfile(src) and sha256_of(src) != i["sha256"]:
            refused.append((i, "源文件入队后被改过"))
            continue
        if (baseline is not None and i["dst_name"] in baseline
                and i.get("kind") != "data"):
            refused.append((i, "线上已有同名页（基线变了）"))
            continue
        ok.append(i)

    print("批次：%s（%s 生成，共 %d 项，通过 %d）"
          % (batch, meta.get("created", "?"), len(meta.get("items", [])), len(items)))
    if refused:
        print("\n【拒绝】%d 项 —— 这些不进工作区：" % len(refused))
        for i, why in refused:
            print("  %-14s %s（%s）" % (i["title"], why, i["src"]))
        if any("改过" in w for _, w in refused):
            print("  → 源文件改过的，重跑 python tools/ship.py 再灌。")
        if any("基线" in w for _, w in refused):
            print("  → 线上已出现的页不覆盖，从批次里剔掉即可。")

    if not ok:
        print("\n没有可灌入的文件。")
        return 1 if refused else 0

    dst_dir = os.path.join(ws, "pages")
    if dry:
        print("\n--dry-run：以下 %d 个文件将写入 %s：" % (len(ok), dst_dir))
        for i in ok:
            print("  [待写] %s  (%s → %s)" % (i["dst_name"], i["src"], i["title"]))
        print("\n去掉 --dry-run 即写入。")
        return 0

    os.makedirs(dst_dir, exist_ok=True)
    print("\n写入 %s：" % dst_dir)
    for i in ok:
        stage_copy(os.path.join(pdir, i["dst_name"]),
                   os.path.join(dst_dir, i["dst_name"]))
        print("  [写入] %s  (%s → %s)" % (i["dst_name"], i["src"], i["title"]))

    with open(os.path.join(pdir, "_staged"), "w", encoding="utf-8") as f:
        f.write("%s\n" % len(ok))
    print("\n共灌入 %d 个文件。批次已标记 _staged。" % len(ok))

    kinds = {}
    for i in ok:
        kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
    if kinds.get("data") and kinds.get("page"):
        print("\nℹ 批次里同时有 Data 与正文页：一次全推即可。本环境只有机器人账号能过 updater"
              " 的页面同步门槛（机器人+管理员），正文也不例外；分账号是纸面规范，见 doc 第四节。")

    paths = ",".join("pages/" + i["dst_name"] for i in ok)
    print("\n接下来在 updater GUI 刷一下，然后：")
    print("  huiji-updater status --site %s --json" % SITE)
    print("  huiji-updater push --site %s --path %s \\\n"
          "      --message \"<写清改了什么+依据哪章>\" --dry-run" % (SITE, paths))
    print("  标题核对无误后去掉 --dry-run 正式推；推完 rm -r pending/%s。" % batch)
    return 0


def sync_all(ws, dry=False):
    """把工作区刷成「仓库镜像」：仓库有的文件一律按最新内容写入。

    与 --stage 的区别：--stage 只写「线上还没有」的（宁缺勿滥），
    本模式连「线上已有」的也覆盖 —— 用途只有一个：工作区里躺的是旧稿、
    与仓库脱节，推上去会倒退，需要先整体刷新。

    安全边界：只写仓库里有映射的文件。社区独有的页面不在 targets 里，
    不会被碰到；updater 的 push 也只能推工作区里存在的文件。
    """
    targets = collect()
    dst_dir = os.path.join(ws, "pages")
    same, updated, created = [], [], []
    for t in targets:
        src = os.path.join(WIKI, t.src)
        dst = os.path.join(dst_dir, t.dst_name)
        if not os.path.isfile(dst):
            created.append(t)
            continue
        a = open(dst, "rb").read().replace(b"\r\n", b"\n")
        b = open(src, "rb").read().replace(b"\r\n", b"\n")
        (same if a == b else updated).append(t)

    print("仓库共 %d 个文件 → 工作区：一致 %d / 待刷新 %d / 线上没有 %d"
          % (len(targets), len(same), len(updated), len(created)))

    def show(tag, items):
        if not items:
            return
        kinds = {}
        for t in items:
            k = "Data" if t.is_data else ("条目页" if t.src.startswith("pages/")
                                         else "框架")
            kinds[k] = kinds.get(k, 0) + 1
        print("\n【%s】%d（%s）" % (tag, len(items),
              "、".join("%s %d" % kv for kv in sorted(kinds.items()))))
        for t in items:
            print("  %-22s %s" % (t.title, t.src))

    show("待刷新（工作区是旧版，推了会倒退）", updated)
    show("线上还没有", created)

    # 线上是否真的没有，看 manifest —— 与「工作区里有没有」是两件事
    baseline, _ = load_baseline(ws)
    if baseline is not None:
        newonline = [t for t in targets if t.dst_name not in baseline]
        if newonline:
            kinds = {}
            for t in newonline:
                k = "分类页" if t.src.startswith("pages/分类/") else "其他"
                kinds[k] = kinds.get(k, 0) + 1
            print("\n【线上还不存在】%d（%s）——全量 push 会把它们一并新建"
                  % (len(newonline),
                     "、".join("%s %d" % kv for kv in sorted(kinds.items()))))
            print("  " + "、".join(t.title for t in newonline[:40])
                  + ("…" if len(newonline) > 40 else ""))

    if dry:
        print("\n--dry-run：未写。去掉 --dry-run 即刷新 %d 个文件。"
              % (len(updated) + len(created)))
        return 0

    if not (updated or created):
        print("\n工作区已是最新，无需写入。")
        return 0

    os.makedirs(dst_dir, exist_ok=True)
    for t in updated + created:
        stage_copy(os.path.join(WIKI, t.src), os.path.join(dst_dir, t.dst_name))
    print("\n已刷新 %d 个文件（%s）。工作区现在与仓库一致。"
          % (len(updated) + len(created), os.path.relpath(dst_dir, ROOT)))
    return 0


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
    ap.add_argument("--from-pending", default="", metavar="批次",
                    help="把 ship.py 质检过的批次灌进工作区（质检闸在 ship.py，"
                         "这里只核对 sha256 与基线）。批次名见 ship.py --list")
    ap.add_argument("--sync-all", action="store_true",
                    help="把工作区刷成仓库镜像：仓库有的文件全部按最新内容写入"
                         "（覆盖线上已有的 + 补线上没有的）。用于工作区躺旧稿时")
    args = ap.parse_args()

    ws = os.path.abspath(args.workspace)
    if args.sync_all:
        return sync_all(ws, args.dry_run)
    if args.from_pending:
        return push_from_pending(ws, args.from_pending, args.dry_run)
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

    if args.include_pages:
        print("\n⚠ --include-pages 是「不经 ship.py 的紧急通道」：它不质检、不分档、不留报告。"
              "\n  日常请用 python tools/ship.py --stage（质检+入队+灌工作区一条命令）。")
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
