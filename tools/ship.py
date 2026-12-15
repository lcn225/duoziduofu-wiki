#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ship.py —— 「生成 → 质检 → 待推送」的一条命令。

以前是三段人肉接力：写完稿 → 记得跑 qc_pages.py → 记得加 --include-pages 才肯进工作区。
任何一步忘了，结果是要么脏稿被推上线，要么好稿卡在草稿区没人管。
本脚本把前两段合成一条命令，第三段（灌进 updater 工作区）交给
`stage_pages.py --from-pending`。

  写完 pages/ → python tools/ship.py → pending/<批次>/ → stage_pages --from-pending

它做的事：
  1. 按 manifest 基线，挑出「线上还没有」的文件（条目页 / Data / 框架页）；
  2. 对每一项跑 qc_pages 的 L0 规则，另加 Data 专门校验；
  3. 分级判定（见 GRADE），只有过关的写进 pending/；
  4. 落 _batch.json（含 sha256，供下游核对）与 _report.md（人读）。

分级：
  阻断  E1–E9（会烂在线上：类型对不上 Data、正文写章节号、裸写飞鹰纪年、分类不在体系里…）
        W3（实体页缺首行信息框，等于整页没数据）
  待确认 W1 否定式断言（等于宣称查遍全书）、W5 相对时间（必须换成飞鹰纪年）
        默认不进队列；作者确认无误后，用 --lenient 放行整批，
        或在 tools/qc_waivers.json 里给单页单码写豁免理由（可追溯、长期生效）。
  放行  W2 内链重复、W4 缺节、W6 需要扩展参数落后 —— 记录，不拦

用法：
    python tools/ship.py --dry-run      # 只看判定，不写 pending/
    python tools/ship.py               # 默认：过关的写进 pending/<时间戳>/
    python tools/ship.py --lenient     # W1/W5 也放行（报告里仍逐条列出）
    python tools/ship.py --fix         # 顺手修 W2 内链重复（保留首次出现）
    python tools/ship.py 人物 卫晋      # 只处理路径含这些片段的文件
    python tools/ship.py --list        # 列出已有批次及其状态

退出码：0 = 有内容入队或无事可做；1 = 有阻断项（需要人改稿）。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import qc_pages          # noqa: E402  L0 规则唯一实现处，本脚本只管分级与投递
import stage_pages       # noqa: E402  转义、基线、collect 的唯一实现处

WIKI = qc_pages.ROOT
PENDING = os.path.join(WIKI, "pending")
WAIVER_FILE = os.path.join(HERE, "qc_waivers.json")
PASS = "pass"
REVIEW = "review"
BLOCK = "block"


# ---------------------------------------------------------------- 判定

def load_waivers():
    """tools/qc_waivers.json：{"页面名": {"W1": "理由（谁、哪天上线的）"}}。"""
    if not os.path.isfile(WAIVER_FILE):
        return {}
    try:
        with io.open(WAIVER_FILE, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    except Exception as e:
        print("⚠ qc_waivers.json 解析失败（当作没有豁免）：%s" % e)
        return {}


def code_of(msg):
    return msg.split(" ", 1)[0]


def grade(errs, warns, name, waivers, lenient):
    """返回 (verdict, 生效的 errors, 生效的 warns, 被豁免的码)。

    豁免只对 W1/W5 开放 —— 这两条本质是「需要人判断」而非「机器能判错」。
    E* 与 W3 是硬错，一律不接受豁免。
    """
    waived = {c for c in (waivers.get(name) or {}) if c in ("W1", "W5")}
    errs = [e for e in errs if code_of(e) not in waived]
    warns = [w for w in warns if code_of(w) not in waived]
    codes = {code_of(x) for x in errs} | {code_of(x) for x in warns}

    if any(c.startswith("E") for c in codes) or "W3" in codes:
        return BLOCK, errs, warns, sorted(waived)
    if not lenient and codes & {"W1", "W5"}:
        return REVIEW, errs, warns, sorted(waived)
    return PASS, errs, warns, sorted(waived)


# ---------------------------------------------------------------- 自动修

LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


def drop_repeated_links(text, name):
    """W2：同页内链只留首次，后续 [[A|B]] → B、[[A]] → A。"""
    seen, n = set(), 0
    out, pos = [], 0
    for m in LINK.finditer(text):
        target, label = m.group(1).strip(), m.group(2)
        if target.startswith("Category:") or target == name:
            continue
        if target not in seen:
            seen.add(target)
            continue
        out.append(text[pos:m.start()])
        out.append((label if label else target).strip())
        pos = m.end()
        n += 1
    if not n:
        return text, 0
    out.append(text[pos:])
    return "".join(out), n


# 五类条目之外的辅助数据：不生成条目、不进信息框，但页面要靠它渲染，必须能上站。
#   连载 = 《专题:连载情况》的图表数据源（模块:连载图表 用 mw.loadData 读）。
# 加一个新目录前先确认：页面里确实有 invoke 在读它，否则只是给线上塞垃圾。
AUX_DATA_DIRS = ("连载",)


def check_data(path, rel):
    """Data JSON 的额外校验（qc_pages 只看页面，看不到 Data 自身的形状）。"""
    errs = []
    parts = rel.split("/")            # rel 形如「人物/卫晋.json」
    if len(parts) != 2:
        return ["E1 Data 路径层级异常：%s（应为 data/<类型>/<名称>.json）" % rel]
    gtype, fname = parts[0], parts[1]
    if gtype not in qc_pages.TYPES and gtype not in AUX_DATA_DIRS:
        errs.append("E1 Data 目录 `%s` 不属五类、也不在辅助数据白名单" % gtype)
    try:
        with io.open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as e:
        return ["E6 Data JSON 非法：%s" % str(e)[:60]]
    if not isinstance(obj, dict):
        errs.append("E6 Data 顶层不是对象")
    elif "名称" in obj and obj["名称"] != fname[:-5]:
        errs.append("E1 Data 名称 `%s` 与文件名 `%s` 不一致" % (obj["名称"], fname[:-5]))
    return errs


def check_framework(path):
    """模板 / 模块 / Form：只查机械错。W1/W2/W5 是正文字规，套在模板上全是误报。"""
    errs = []
    with open(path, "rb") as f:
        data = f.read()
    if data and not data.endswith(b"\n"):
        errs.append("E7 缺末尾换行")
    if path.endswith(".json"):
        try:
            json.loads(data.decode("utf-8"))
        except Exception as e:
            errs.append("E6 JSON 非法：%s" % str(e)[:60])
    return errs


def norm_bytes(path):
    with open(path, "rb") as f:
        return f.read().replace(b"\r\n", b"\n")


def new_candidates(only, with_cats=False):
    """线上还不存在的文件 + 内容确有变化的 Data。

    返回 (新建, Data, 跳过数, 基线条数, 同步时间, 被排除的分类页数)。
    分类页单独成批（它们是结构件，要跟 schema/分类体系.md 对齐后再建），
    默认不混进正文批次，否则一次入队几十个空分类会淹没真正的内容改动。
    """
    targets = stage_pages.collect()          # 顺带完成 page-map 一致性校验
    baseline, synced = stage_pages.load_baseline(stage_pages.DEFAULT_WS)
    if baseline is None:
        print("⚠ 工作区没有 .huiji/manifest.json，无法判定线上是否已有。")
        print("  先在 updater 里对 %s 执行一次 pull；否则宁可不动。"
              % stage_pages.SITE)
        raise SystemExit(1)

    fresh, data, skipped, cats = [], [], 0, 0
    for t in targets:
        if only and not any(x in t.src for x in only):
            continue
        if t.dst_name not in baseline:
            if t.src.startswith("pages/分类/") and not with_cats:
                cats += 1
                continue
            fresh.append(t)
        elif t.is_data:
            # Data 每批都在候选里没意义：跟工作区现文件比，一模一样就算没改动
            wsfile = os.path.join(stage_pages.DEFAULT_WS, "pages", t.dst_name)
            src = os.path.join(WIKI, t.src)
            if os.path.isfile(wsfile) and norm_bytes(src) == norm_bytes(wsfile):
                skipped += 1
            else:
                data.append(t)
        else:
            skipped += 1
    return fresh, data, skipped, len(baseline), synced, cats


def kind_of(t):
    if t.is_data:
        return "data"
    return "page" if t.src.startswith("pages/") else "framework"


# ---------------------------------------------------------------- 投递

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def report_md(batch, items, when, baseline_n, synced):
    L = ["# 批次 %s" % batch, "",
         "- 生成时间：%s" % when,
         "- 基线：%d 页（最近同步 %s）" % (baseline_n, synced or "未知"),
         "- 入队 %d / 待确认 %d / 阻断 %d" % (
             sum(1 for i in items if i["verdict"] == PASS),
             sum(1 for i in items if i["verdict"] == REVIEW),
             sum(1 for i in items if i["verdict"] == BLOCK)),
         "", "## 下一步", "",
         "```",
         "python tools/stage_pages.py --from-pending %s" % batch,
         "# 然后在 updater GUI 里 status → push --dry-run → push",
         "```", ""]

    def block(title, verdict):
        sel = [i for i in items if i["verdict"] == verdict]
        if not sel:
            return
        L.extend(["## %s（%d）" % (title, len(sel)), ""])
        for i in sel:
            L.append("### %s → `%s`" % (i["title"], i["dst_name"]))
            L.append("- 源：`%s`" % i["src"])
            for e in i["errors"]:
                L.append("- ✗ %s" % e)
            for w in i["warns"]:
                L.append("- ! %s" % w)
            for w in i["waived"]:
                L.append("- ✓ 已豁免 %s（见 qc_waivers.json）" % w)
            if i["fixed"]:
                L.append("- ⚙ 自动修：%s" % "；".join(i["fixed"]))
            L.append("")

    block("阻断 · 必须改稿", BLOCK)
    block("待确认 · W1/W5（确认无误用 --lenient 重跑）", REVIEW)
    block("通过 · 已入队", PASS)
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("filters", nargs="*", help="只处理路径含这些片段的文件")
    ap.add_argument("--dry-run", action="store_true", help="只判定，不写 pending/")
    ap.add_argument("--lenient", action="store_true", help="W1/W5 也放行（仍逐条列出）")
    ap.add_argument("--fix", action="store_true", help="自动修 W2 内链重复（写回源文件）")
    ap.add_argument("--batch", default="", help="批次名，默认时间戳")
    ap.add_argument("--list", action="store_true", help="列出已有批次")
    ap.add_argument("--done", default="", metavar="批次",
                    help="标记批次已推送（写 _pushed；之后可安全删除该目录）")
    ap.add_argument("--stage", action="store_true",
                    help="入队后直接灌进 updater 工作区（省掉再敲一条命令）")
    ap.add_argument("--with-categories", action="store_true",
                    help="连 pages/分类/ 下的新分类页一起处理（结构件，建议单独成批）")
    args = ap.parse_args()

    if args.done:
        d = os.path.join(PENDING, args.done)
        if not os.path.isfile(os.path.join(d, "_batch.json")):
            print("没有这个批次：%s" % args.done)
            return 2
        with io.open(os.path.join(d, "_pushed"), "w", encoding="utf-8") as f:
            f.write("%s\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        print("批次 %s 标记为已推送。确认线上无误后：rm -r pending/%s"
              % (args.done, args.done))
        return 0

    if args.list:
        if not os.path.isdir(PENDING):
            print("还没有批次。")
            return 0
        printed = False
        for b in sorted(os.listdir(PENDING)):
            d = os.path.join(PENDING, b)
            bf = os.path.join(d, "_batch.json")
            if not os.path.isfile(bf):
                continue
            with io.open(bf, encoding="utf-8") as f:
                meta = json.load(f)
            flags = []
            if os.path.isfile(os.path.join(d, "_staged")):
                flags.append("已灌工作区")
            if os.path.isfile(os.path.join(d, "_pushed")):
                flags.append("已推送")
            npass = sum(1 for i in meta.get("items", []) if i.get("verdict") == PASS)
            printed = True
            print("%-18s 通过 %2d / 共 %2d  %s%s" % (
                b, npass, len(meta.get("items", [])), meta.get("created", ""),
                "  [" + "、".join(flags) + "]" if flags else ""))
        if not printed:
            print("还没有批次。")
        return 0

    fresh, data, skipped, baseline_n, synced, cats = new_candidates(
        args.filters, args.with_categories)
    cands = [(t, kind_of(t)) for t in fresh] + [(t, "data") for t in data]

    print("基线：%d 页（最近同步 %s）" % (baseline_n, synced or "未知"))
    print("候选：新建 %d / Data 更新 %d（其余 %d 个线上已有，不动）"
          % (len(fresh), len(data), skipped))
    if cats:
        print("另：%d 个新分类页未纳入（结构件，需先对齐 schema/分类体系.md，"
              "确需一起建就加 --with-categories）" % cats)
    if not cands:
        print("\n没有需要处理的文件。")
        return 0

    all_cats, auto_cats = qc_pages.load_taxonomy()
    waivers = load_waivers()
    items, nfixed = [], 0

    for t, kind in cands:
        path = os.path.join(WIKI, t.src)
        rel = t.src.split("/", 1)[1]
        name = os.path.basename(path)[:-5]
        fixed = []

        if kind == "page" and args.fix:
            with io.open(path, encoding="utf-8") as f:
                text = f.read()
            text2, n = drop_repeated_links(text, name)
            if n and args.dry_run:
                fixed.append("W2 将去重内链 %d 处（去掉 --dry-run 才写回源文件）" % n)
            elif n:
                with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text2)
                fixed.append("W2 去重内链 %d 处" % n)
                nfixed += n

        if kind == "data":
            errs, warns = check_data(path, rel), []
        elif kind == "framework":
            errs, warns = check_framework(path), []
        else:
            errs, warns = qc_pages.check_page(path, rel, all_cats, auto_cats)
            if fixed:                      # 修完重判，报告才是修后的真实状态
                errs, warns = qc_pages.check_page(path, rel, all_cats, auto_cats)

        verdict, errs, warns, waived = grade(errs, warns, name, waivers, args.lenient)
        items.append({
            "src": t.src, "title": t.title, "dst_name": t.dst_name,
            "kind": kind, "verdict": verdict,
            "errors": errs, "warns": warns, "waived": waived,
            "fixed": fixed, "sha256": sha256_of(path),
        })

    for tag, sel in (("阻断", [i for i in items if i["verdict"] == BLOCK]),
                     ("待确认", [i for i in items if i["verdict"] == REVIEW]),
                     ("通过", [i for i in items if i["verdict"] == PASS])):
        if not sel:
            continue
        print("\n【%s】%d" % (tag, len(sel)))
        for i in sel:
            print("  %-14s %s" % (i["title"], i["src"]))
            for e in i["errors"]:
                print("     ✗", e)
            for w in i["warns"]:
                print("     !", w)
            for w in i["waived"]:
                print("     ✓ 豁免", w)
            for f in i["fixed"]:
                print("     ⚙", f)

    passed = [i for i in items if i["verdict"] == PASS]
    blocked = [i for i in items if i["verdict"] == BLOCK]
    review = [i for i in items if i["verdict"] == REVIEW]

    if args.dry_run:
        print("\n--dry-run：未写 pending/。通过 %d 项可入队。" % len(passed))
        return 1 if blocked else 0

    if not passed:
        print("\n没有可入队的项。")
        return 1 if blocked else 0

    batch = args.batch or time.strftime("%Y-%m-%d_%H%M")
    bdir = os.path.join(PENDING, batch)
    if os.path.isdir(bdir):
        shutil.rmtree(bdir)
    os.makedirs(bdir)
    for i in passed:
        src = os.path.join(WIKI, i["src"])
        stage_pages.stage_copy(src, os.path.join(bdir, i["dst_name"]))

    when = time.strftime("%Y-%m-%d %H:%M:%S")
    with io.open(os.path.join(bdir, "_batch.json"), "w", encoding="utf-8") as f:
        json.dump({"batch": batch, "created": when, "wiki": WIKI,
                   "baseline": baseline_n, "synced": synced, "items": items},
                  f, ensure_ascii=False, indent=2)
    with io.open(os.path.join(bdir, "_report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(batch, items, when, baseline_n, synced))

    print("\n入队 %d 项 → %s" % (len(passed), os.path.relpath(bdir, WIKI)))
    if nfixed:
        print("  ⚙ 自动修 W2 内链 %d 处" % nfixed)
    print("\n待确认 %d 项、阻断 %d 项未入队（见 _report.md 或加 --lenient 重跑）"
          % (len(review), len(blocked)))

    if args.stage:
        print("\n—— 直接灌入工作区 ——")
        rc = stage_pages.push_from_pending(stage_pages.DEFAULT_WS, batch)
        if rc:
            return rc
    else:
        print("\n下一步：python tools/stage_pages.py --from-pending %s" % batch)
        print("（想一条命令走到底：下次加 --stage）")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
