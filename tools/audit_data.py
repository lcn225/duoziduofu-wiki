#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data 层对账：拿原文反向扫 data/，抓「页面质检看不见」的遗漏。

为什么需要这个：qc_pages.py 只查页面文本是否自洽（节序、内链、分类），
它看不见「某个实体压根没有 data」，也看不见「data 字段停在旧章」。
本工具补的正是这一段：原文 → data 的反向差集。

用法:
    python tools/audit_data.py                 # 全量（自动找原文）
    python tools/audit_data.py --source <txt>  # 指定原文
    python tools/audit_data.py --internal      # 只查 data 内部一致性（公开仓 / CI 可跑，无原文也行）
    python tools/audit_data.py --json out.json # 同时导出机器可读结果

退出码 0 = 无必修项；1 = 有 D1/D2/D5 硬项。D3/D4 只提示，不改变退出码。

检查项:
    D1 实体漏建    原文【】专名（本书标注专名的固定格式）在 data/ 下无对应条目
    D2 章节落后    D2a 页面到了、data 字段没回填；D2b 页面整页停在旧章（要补写）
    D3 地名漏建    原文「X庄/X渡/X镇…」出现达阈值、data 无对应条目
    D4 写法变体    两个专名高度相似，疑似同一实体的不同写法，需人工归一
    D5 内部一致性  名称≠文件名、范畴缺失、章节字段格式、境界取值域越界
"""
import argparse
import collections
import difflib
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 3-维基/
DATA = os.path.join(ROOT, "data")

# 境界取值域（全书仅三层；炼体系单轴）。见项目记忆「境界只有三层」。
REALM_OK = re.compile(r"^(练气[一二三四五六七八九十]+层|练气圆满|练气后期|练气中期|练气初期|"
                      r"筑基(初期|中期|后期|圆满)?|金丹(初期|中期|后期|圆满)?|"
                      r"炼体[一二三四五六七八九十]+层.*|凡(人|俗).*|无灵根|未知|)$")
# 原文只说「练气修士」这类不落层数的表述：不越界，但要提示补明
REALM_VAGUE = ("练气修士", "筑基修士", "修士", "练气", "筑基")
# 带「范畴」字段的五类实体；设定类用「类型」，不走这套
ENTITY_CATS = ("人物", "势力", "地理", "法器", "功法")

# 地名后缀：只用来发现「有名字但没建」的地块
PLACE_SUF = ("乡", "村", "庄", "镇", "坊", "关", "驿", "泉", "渡", "寨", "沟", "岭", "铺", "坪")
# 切词时出现在地名前缀里的功能字，去掉才不至于把「在长岭乡」当地名
BAD_HEAD = set("在到去的和自小大老是那这往从回进出过为了与对将被把及或又有无不能会个着得地都也就还只我你他她它给送开离趟要整共各本己其且而并")
# 含量词或动词的切词结果不是地名
BAD_INNER = re.compile(r"(个|位|名|些|座|处|条|将|附近|冲关|过关|野岭)")
CHAPTER_RE = re.compile(r"^\s*第(\d+)章")
BRACKET_RE = re.compile(r"【([^】]{1,20})】")


# 条目目录白名单。data/ 下还可能有 gen/（派生视图）、连载/（统计数据源）等非条目目录，
# 递归扫描会把「连载数据.json」当成一个没有名称字段的条目，报出假的 D5 硬项。
ENTRY_DIRS = ("人物", "势力", "地理", "法器", "功法", "设定")


def load_data():
    """→ {条目名: {范畴, 文件路径, json}}"""
    out = {}
    for cat in ENTRY_DIRS:
        root = os.path.join(DATA, cat)
        if not os.path.isdir(root):
            continue
        files = os.listdir(root)
        for f in files:
            if not f.endswith(".json"):
                continue
            p = os.path.join(root, f)
            try:
                j = json.load(open(p, encoding="utf-8"))
            except Exception as e:  # noqa: BLE001
                print("  ! 解析失败 %s: %s" % (p, e))
                continue
            out[os.path.splitext(f)[0]] = {"cat": cat, "path": p, "json": j}
    return out


def load_source(path):
    """→ {章号: [行…]}, 总行数"""
    chapters = collections.defaultdict(list)
    chap = 0
    total = 0
    for ln in open(path, encoding="utf-8", errors="ignore"):
        total += 1
        m = CHAPTER_RE.match(ln)
        if m:
            chap = int(m.group(1))
            continue
        if chap:
            chapters[chap].append(ln)
    return chapters, total


def find_source(explicit=None):
    if explicit:
        return explicit if os.path.exists(explicit) else None
    cands = glob.glob(os.path.join(ROOT, "..", "1-存档", "archive", "*.txt"))
    if not cands:
        return None
    return max(cands, key=os.path.getsize)


def chapters_of(name, chapters):
    return sorted(c for c, lines in chapters.items() if any(name in x for x in lines))


def chapter_num(s):
    m = re.search(r"(\d+)", str(s or ""))
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------- D5 内部一致性
def check_internal(data):
    """→ (硬项, 软项) 两个列表，元素为 (条目名, 说明)"""
    hard, soft = [], []
    for name, it in sorted(data.items()):
        j = it["json"]
        if j.get("名称") != name:
            hard.append((name, "名称字段「%s」与文件名不一致" % j.get("名称")))
        if it["cat"] in ENTITY_CATS and not j.get("范畴"):
            hard.append((name, "缺『范畴』字段，页面首行类型无从对应"))
        # 出处章节允许单章字符串，也允许章节列表
        for k in ("登场章节", "最后出场章节"):
            v = j.get(k)
            if v and not re.match(r"^第\d+章", str(v).strip()):
                hard.append((name, "%s 不是『第N章』格式：%s" % (k, v)))
        if it["cat"] in ENTITY_CATS and j.get("出处章节") is not None:
            v = j.get("出处章节")
            vals = v if isinstance(v, list) else [v]
            if any(not str(x).strip() for x in vals):
                hard.append((name, "出处章节 存在空值"))
        realm = str(j.get("境界") or "").strip()
        if realm and it["cat"] == "人物":
            if REALM_OK.match(realm):
                pass
            elif realm in REALM_VAGUE:
                soft.append((name, "境界只写『%s』，层数未明" % realm))
            else:
                hard.append((name, "境界『%s』越出取值域（全书只有练气/筑基/金丹 + 炼体轴）" % realm))
    return hard, soft


def alias_index(data):
    """原文专名 → 已建条目。data 的任何字段里出现过【全名】就算已覆盖。

    本项目的条目名常取原文简称（如「风磨铜镶青金石重盾」），而【】里是全名
    （「饕餮纹风磨铜镶青金石玉盾」），只按文件名比对会把已建条目误报成漏建。
    """
    idx = collections.defaultdict(list)
    for name, it in data.items():
        txt = json.dumps(it["json"], ensure_ascii=False)
        for m in BRACKET_RE.finditer(txt):
            a = m.group(1).strip()
            if a and a != name and name not in idx[a]:
                idx[a].append(name)
    return idx


# ---------------------------------------------------------------- D1 实体漏建
def check_entities(data, chapters, min_freq, alias=None):
    cnt = collections.Counter()
    where = collections.defaultdict(set)
    for c, lines in chapters.items():
        for ln in lines:
            for m in BRACKET_RE.finditer(ln):
                s = m.group(1).strip()
                cnt[s] += 1
                where[s].add(c)
    missing, aliased = [], []
    for k, v in cnt.most_common():
        if v < min_freq:
            break
        if k in data:
            continue
        owners = alias.get(k, [])
        # 只有「名字本身就是同一物的异写」才算已建；被人物的备注顺带提到不算
        same = [o for o in owners
                if difflib.SequenceMatcher(None, k, o).ratio() >= 0.7
                or k in o or o in k]
        if same:
            aliased.append((k, v, same))
            continue
        missing.append((k, v, sorted(where[k])[:6], owners))
    return missing, len(cnt), aliased


# ---------------------------------------------------------------- D2 章节落后
def page_max_chapter(cat, name):
    """页面正文引用的最大章号（{{Ref}} 与 {{Quote}} 署名位）。页面不存在返回 0。"""
    p = os.path.join(ROOT, "pages", cat, name + ".wiki")
    if not os.path.exists(p):
        return None
    t = open(p, encoding="utf-8", errors="ignore").read()
    mx = 0
    for m in re.finditer(r"\{\{Ref\|c+\|(\d+)\}\}", t):
        mx = max(mx, int(m.group(1)))
    for m in re.finditer(r"\{\{Quote\|[^}]*?第(\d+)章", t):
        mx = max(mx, int(m.group(1)))
    return mx


def check_chapters(data, chapters):
    """→ (字段未回填, 正文落后) 两列表。

    区分两种病灶，处置完全不同：
      · 字段未回填：页面已引到新章，data 的最后出场章节没改
      · 正文落后  ：页面本身只写到旧章，data 跟着旧章（不是改字段能解决的，要补写）
    """
    stale, behind = [], []
    for name, it in sorted(data.items()):
        j = it["json"]
        cs = chapters_of(name, chapters)
        if not cs:
            continue
        recorded = chapter_num(j.get("最后出场章节"))
        actual = cs[-1]
        pmax = page_max_chapter(it["cat"], name)
        if recorded and recorded < actual:
            if pmax is not None and pmax >= actual:
                stale.append((name, recorded, actual))          # 页面到了、字段没跟
            else:
                behind.append((name, recorded, pmax or 0, actual))  # 页面也没到
    return stale, behind


# ---------------------------------------------------------------- D3 地名漏建
def check_places(data, chapters, min_freq):
    """地名候选：剔除「已建地名被切出前缀」（如『家长岭乡』含『长岭乡』）与量词/动词碎片。"""
    known = [n for n, it in data.items() if it["cat"] == "地理"]
    cnt = collections.Counter()
    ch = collections.defaultdict(set)
    for c, lines in chapters.items():
        for ln in lines:
            for suf in PLACE_SUF:
                for m in re.finditer(r"[\u4e00-\u9fa5]{1,3}" + suf, ln):
                    s = m.group(0)
                    if len(s) < 3 or s[0] in BAD_HEAD or s in data:
                        continue
                    if BAD_INNER.search(s) or s[-1] == s[-2]:
                        continue
                    if any(len(k) >= 3 and k in s for k in known):   # 已建地名被裹进碎片（『家长岭乡』『快子村乡』）；2 字地名不滤，免得误杀『三王庄』
                        continue
                    cnt[s] += 1
                    ch[s].add(c)
    return [(k, v, sorted(ch[k])[:5]) for k, v in cnt.most_common() if v >= min_freq]


# ---------------------------------------------------------------- D4 写法变体
def check_variants(data, chapters, min_freq):
    names = set()
    cnt = collections.Counter()
    for c, lines in chapters.items():
        for ln in lines:
            for m in BRACKET_RE.finditer(ln):
                s = m.group(1).strip()
                cnt[s] += 1
                names.add(s)
    names.update(data)
    pool = sorted(n for n in names if cnt.get(n, 0) >= min_freq or n in data)
    pairs = []
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if abs(len(a) - len(b)) > 3:
                continue
            r = difflib.SequenceMatcher(None, a, b).ratio()
            if r >= 0.75 and a not in b and b not in a:
                pairs.append((a, b, round(r, 2)))
    pairs.sort(key=lambda x: -x[2])
    return pairs[:40]


# ---------------------------------------------------------------- D6 名实错位（提示）
def check_naming(data):
    """本命之物不该混进「法器」字段；本命里点名的器物若已建条目，应在条目里标注它是本命。"""
    soft = []
    for name, it in sorted(data.items()):
        if it["cat"] != "人物":
            continue
        j = it["json"]
        ming = str(j.get("本命") or "")
        fa = str(j.get("法器") or "")
        if not ming or not fa:
            continue
        body = re.sub(r"^双本命[:：]|^本命[:：]", "", ming)
        for seg in re.split(r"[、，,／/＋+]", body):
            seg = re.sub(r"（[^）]*）|\([^)]*\)", "", seg).strip()
            if len(seg) >= 3 and seg in fa:
                soft.append((name, "『%s』既是本命之物又列在法器字段里——本命不是法器，二选一" % seg))
    return soft


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", help="原文 txt 路径")
    ap.add_argument("--internal", action="store_true", help="只查 data 内部一致性")
    ap.add_argument("--min-freq", type=int, default=2, help="专名/地名最少出现次数（默认 2）")
    ap.add_argument("--json", help="导出结果到该路径")
    args = ap.parse_args()

    data = load_data()
    print("data 条目：%d 个（%s）" % (
        len(data), ", ".join("%s %d" % (c, sum(1 for v in data.values() if v["cat"] == c))
                             for c in ("人物", "势力", "地理", "法器", "功法", "设定") if
                             any(v["cat"] == c for v in data.values()))))

    d5_hard, d5_soft = check_internal(data)
    report = {"internal_hard": d5_hard, "internal_soft": d5_soft,
              "naming": check_naming(data)}

    if args.internal:
        src = None
    else:
        src = find_source(args.source)
        if not src:
            print("\n[!] 找不到原文（公开仓不含 1-存档），跳过 D1–D4，只做 D5。")
            print("    本机指定路径：--source ../1-存档/archive/多子多福：开创仙朝1-153.txt")

    if src:
        chapters, total = load_source(src)
        print("原文：%s（%d 行，%d 章）" % (os.path.basename(src), total, len(chapters)))
        report["entities"] = check_entities(data, chapters, args.min_freq, alias_index(data))
        report["stale"] = check_chapters(data, chapters)
        report["places"] = check_places(data, chapters, max(3, args.min_freq))
        report["variants"] = check_variants(data, chapters, args.min_freq)

    print("\n===== D5 内部一致性（硬项）=====")
    if d5_hard:
        for n, msg in d5_hard:
            print("  %-12s %s" % (n, msg))
    else:
        print("  无")
    if d5_soft:
        print("  -- 提示 --")
        for n, msg in d5_soft:
            print("  %-12s %s" % (n, msg))

    if src:
        miss, total_names, aliased = report["entities"]
        var_names = set()
        for a, b, _r in report["variants"]:
            var_names.add(a)
            var_names.add(b)
        print("\n===== D1 实体漏建（原文【】专名 %d 个，未建 %d 个，硬项待判）=====" % (total_names, len(miss)))
        if miss:
            for k, v, chs, owners in miss[:60]:
                flag = " ≈" if k in var_names else ""
                tail = "  [仅见于 %s]" % "／".join(owners) if owners else ""
                print("  %-24s %3d 次  章 %s%s%s" % (k, v, ",".join(map(str, chs)), flag, tail))
            print("  → 逐条判：主线实体建 data；泛类（丹方/符箓/词条）与仅一句带过的留红链，判断结果写进 docs/entry-backlog.md。")
            print("    「≈」= 与其他专名高度相似，先看 D4 决定归并还是分立。")
        else:
            print("  无")

        if aliased:
            print("  -- 已建、但用简称作条目名（不算漏建）--")
            for k, v, own in aliased:
                print("  %-24s %3d 次 → 同物异名，已并入「%s」" % (k, v, "／".join(own)))

        print("\n===== D2a 章节字段未回填（硬项）=====")
        stale, behind = report["stale"]
        if stale:
            for n, rec, act in stale:
                print("  %-12s data 记 第%d章 → 原文到 第%d章（页面已到，改字段即可）" % (n, rec, act))
        else:
            print("  无")

        print("\n===== D2b 正文落后原文（硬项，要补写不是改字段）=====")
        if behind:
            for n, rec, pmax, act in behind:
                print("  %-12s data 第%d章 / 页面 第%d章 / 原文到 第%d章（落后 %d 章）"
                      % (n, rec, pmax, act, act - pmax))
            print("  → 这类是页面整页停在旧章，先补正文、再回填字段。")
        else:
            print("  无")

        print("\n===== D3 地名漏建（提示）=====")
        if report["places"]:
            for k, v, chs in report["places"][:40]:
                print("  %-12s %3d 次  章 %s" % (k, v, ",".join(map(str, chs))))
        else:
            print("  无")

        print("\n===== D4 写法变体（提示）=====")
        if report["variants"]:
            for a, b, r in report["variants"][:20]:
                print("  %-24s ≈ %-24s 相似度 %.2f" % (a, b, r))
            print("  → 同一实体归一到一个条目名，其余作跳转或裸写。**同名不同物不能并**：桂冈的器本命是「暗金镶青金石玉牌」（两寸许玉饰），洪晃照它定制后赐他的实战大盾是「风磨铜镶青金石玉盾」，只差一字，分属两处。\n")


        else:
            print("  无")

    if report["naming"]:
        print("\n===== D6 名实错位（提示）=====")
        for n, msg in report["naming"]:
            print("  %-12s %s" % (n, msg))

    if args.json:
        json.dump(report, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("\n已导出：%s" % args.json)

    hard = bool(d5_hard) or bool(src and (report["entities"][0] or report["stale"]))
    print("\n结论：%s" % ("有硬项需处理" if hard else "无硬项（提示项仍需人工过一遍）"))
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
