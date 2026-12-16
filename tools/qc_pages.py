#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L0 机检：提交前跑一遍，挡住「静默错」类问题。

用法:
    python tools/qc_pages.py            # 全量
    python tools/qc_pages.py 人物 卫晋   # 只查某几页（目录名或页名片段）

退出码 0 = 无 error（warning 不算），1 = 有 error。

检查项:
  E1 首行 invoke 的类型参数与 data/ 目录同名，且 Data 文件存在
  E2 正文出现「第X章」（{{Ref}} 与 {{Quote}} 署名位之外）
  E3 有 {{Ref|c|N}} 却缺 ==出处== 或 {{Reflist}}
  E4 手写分类不在 schema/分类体系.md 里，或手写了 Ａ/Ｂ 类（模块会自动生成）
  E5 节序与 preload 不符（缺必备节 / 顺序颠倒 / 用已废节名）
  E6 Data JSON 解析失败
  E7 文件缺末尾换行
  E8 手写分类没放在文件末尾
  E9 正文裸写「飞鹰X年／飞鹰前X年」（应写 {{Year|X}}／{{Year|-X}}；年表章节标题与文档样例除外）
  E10 正文用 Markdown 星号加粗 **x**（灰机不渲染，应写 '''x'''；nowiki/引文/注释行豁免）
  W1 否定式断言（原文未…／无事迹／仅见…）：这类句子等于宣称查遍全书，必须人工确认
  W2 同页内链重复（只做首次出现）
  W3 五个实体目录下的页面缺首行信息框（设定/专题/战争/分类/首页/年表不受此限）
  W4 缺 preload 必备节（史实不足允许暂缺，仅留痕）
  W5 以「现在」为锚点的相对时间（如今／目前／X年前）：必须换成飞鹰纪年
  W6 {{需要扩展|N}} 的参数小于页面实际引用的最大章号（参数没跟上补写进度）
  W7 Data「最后出场章节」早于页面已引章号（补正文没回填字段，信息框会渲染过时值）
  W8 正文具名实体首现无内链（仅 --w8 开启；品质层诊断，不进阻断判定；断链本期不做）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TYPES = ("人物", "势力", "地理", "法器", "功法")

# preload 的必备节序（扩展节允许插在其母节之后，不在此列）
PRELOAD = {
    "人物": ["简介", "性格与外貌", "修行与功法", "事迹", "出处"],
    "势力": ["简介", "位置", "成员", "事迹", "出处"],
    "地理": ["简介", "位置", "格局", "势力", "事迹", "出处"],
    "法器": ["简介", "出场", "出处"],
    "功法": ["简介", "出处"],
}
RETIRED_HEADS = {"沿革", "组织架构", "地理"}  # 「地理」作节名已拆为 位置+格局

MAINT_CATS = {"需要扩展", "正在施工", "需要帮助", "有脚本错误的页面",
              "含有受损文件链接的页面", "消歧义页", "模板", "模板文件",
              "帮助", "维基管理", "配图"}

NEGATIVE = re.compile(r"原文未|未作任何|未正面描写|未涉及|未写其|未标|"
                      r"无事迹|无其他记载|仅见于|此外无|待后续补|均未")

# 以「现在」为锚点的相对时间（skill 硬禁：一律换算成飞鹰纪年）
RELATIVE = re.compile(r"如今|目前|眼下|现有|(?<!顿)时下|"
                      r"(?:[一二三四五六七八九十两]|\d+)年多?前")

# 裸写飞鹰纪年（模板 {{Year}} 会生成「飞鹰N年」并链到年表，故正文不得裸写）
# 匹配：飞鹰1年 / 飞鹰前4年 / 飞鹰 2 年（允许数字与汉字数字、允许空白）
BARE_YEAR = re.compile(
    r"飞鹰\s*(前\s*)?([0-9０-９一二三四五六七八九十百零〇两]+)\s*年"
)
YEAR_HEADING = re.compile(r"^={2,}\s*飞鹰\s*(?:前\s*)?[0-9０-９一二三四五六七八九十百零〇两]+\s*年\s*={2,}\s*$")
CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def cn_year(raw):
    """把年份参数里的汉字数字转成阿拉伯数字；已是数字则原样返回。"""
    s = raw.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if s.isdigit():
        return str(int(s))
    if s in CN_NUM:
        return str(CN_NUM[s])
    total, unit, digit = 0, 1, 0
    for ch in s:
        if ch in CN_NUM:
            digit = CN_NUM[ch]
        elif ch == "十":
            total += (digit or 1) * 10
            digit, unit = 0, 1
        elif ch == "百":
            total += (digit or 1) * 100
            digit, unit = 0, 1
        else:
            return s
    return str(total + digit)


def bare_year_arg(m):
    n = cn_year(m.group(2))
    return ("-%s" % n) if m.group(1) else n


def load_taxonomy():
    """从 schema/分类体系.md 解析出：全部分类名、Ａ/Ｂ 类名字。"""
    p = os.path.join(ROOT, "schema", "分类体系.md")
    text = io.open(p, encoding="utf-8").read()
    all_names, auto_names = set(), set()

    for line in text.split("\n"):
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        way = cells[2]
        names = set()
        for m in re.finditer(r"`([^`]+)`", cells[0]):
            for part in re.split(r"／|/", m.group(1)):
                part = part.strip()
                if not part or "{" in part or "|" in part or "…" in part:
                    continue
                names.add(part)
        all_names |= names
        if way in ("Ａ", "Ｂ"):
            auto_names |= names

    # 表里用省略号概括的枚举，补全
    all_names |= {"练气%s层" % i for i in ("一", "二", "三", "四", "五",
                                          "六", "七", "八", "九", "十")}
    all_names |= {"筑基初期", "筑基中期", "筑基后期"}
    return all_names, auto_names


def split_heads(text):
    return [m.strip() for m in re.findall(r"^==\s*([^=].*?)\s*==\s*$", text, re.M)]


def handwritten_cats(text):
    return [(m.start(), m.group(1).strip())
            for m in re.finditer(r"^\[\[Category:([^\]|]+)\]\]\s*$", text, re.M)]


# ---------------------------------------------------------------- W8 品质层诊断
# 只由 --w8 开启；ship.py 不传 entities，故 W8 不进阻断判定。

def load_entities():
    """具名实体 = 五类条目页名 + data/ 五类条目名。

    设定页（功法/法器/灵根/本命/丹药/妖兽/劫修…）是概念泛称，正文里当普通名词用，
    不是具名实体，故一律不收——否则全站会刷出上百条假阳性。
    物事是分类上位类，其下植物/兽类/书籍等条目都在 data/法器 等五类目录里，已被覆盖。
    """
    ents = set()
    pm = os.path.join(ROOT, "tools", "page-map.json")
    if os.path.isfile(pm):
        for rel, title in json.load(io.open(pm, encoding="utf-8")).items():
            if rel.startswith(("pages/人物/", "pages/势力/", "pages/地理/",
                               "pages/功法/", "pages/法器/")) and ":" not in title:
                ents.add(title.strip())
    for gtype in TYPES:
        d = os.path.join(ROOT, "data", gtype)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.endswith(".json"):
                ents.add(fn[:-5])
    return ents


def _mask_keep_len(text, spans):
    out = list(text)
    for a, b in spans:
        for i in range(a, b):
            if out[i] != "\n":
                out[i] = " "
    return "".join(out)


def w8_body(text):
    """抹掉非正文区域（保留长度与换行，便于定位内链是否覆盖命中点）。"""
    spans = []
    # 模板调用（含嵌套）
    stack, i = [], 0
    while i < len(text) - 1:
        if text[i:i + 2] == "{{":
            stack.append(i)
            i += 2
        elif text[i:i + 2] == "}}" and stack:
            s = stack.pop()
            if not stack:
                spans.append((s, i + 2))
            i += 2
        else:
            i += 1
    for s in stack:
        spans.append((s, len(text)))
    # 表格 / nowiki / HTML 注释 / 标题行（节名里的泛称不算正文实体）
    for pat in (r"\{\|.*?\|\}", r"<nowiki>.*?</nowiki>", r"<!--.*?-->",
                r"^={2,}.*?={2,}\s*$"):
        spans += [m.span() for m in re.finditer(pat, text, re.S | re.I | re.M)]
    return _mask_keep_len(text, spans)


def w8_heading(text, pos):
    cur = ""
    for m in re.finditer(r"^={2,}\s*([^=].*?)\s*={2,}\s*$", text, re.M):
        if m.start() >= pos:
            break
        cur = m.group(1).strip()
    return cur or "开头"


def check_w8(text, rel, name, entities):
    """逐页列出正文首现未加内链的具名实体；每实体每页最多一条。"""
    top = rel.split("/")[0]
    if top not in TYPES and top != "设定":
        return None
    if rel.startswith(("分类/", "专题/")) or rel in ("首页.wiki", "多子多福wiki编辑指南.wiki"):
        return None
    body = w8_body(text)
    links = [m.span() for m in re.finditer(r"\[\[[^\]]+\]\]", text)]
    found, claimed = [], []
    for ent in sorted(entities, key=len, reverse=True):
        if len(ent) < 2 or ent == name:
            continue
        m = re.search(re.escape(ent), body)
        if not m:
            continue
        a, b = m.span()
        if any(x <= a < y for x, y in links):
            continue          # 首次出现已在内链里
        if any(x < b and a < y for x, y in claimed):
            continue          # 落在更长实体的命中区间内（如 桂冈／桂冈府）
        head = w8_heading(text, a)
        if ent == head:
            continue          # 节标题已声明主题，节内再提不算缺链
        claimed.append((a, b))
        found.append("%s／%s" % (head, ent))
    return found


def check_page(path, rel, all_cats, auto_cats, entities=None):
    errs, warns = [], []
    text = io.open(path, encoding="utf-8").read()
    name = os.path.basename(path)[:-5]

    # 分类页、年表等非实体页只做通用检查
    first = text.split("\n", 1)[0].strip()
    m = re.match(r"\{\{#invoke:信息框\|item\|([^|}]+)\|", first)

    if m:
        gtype = m.group(1).strip()
        if gtype not in TYPES:
            errs.append("E1 首行类型 `%s` 不在五类内（设定页/专题页不该调信息框）" % gtype)
        elif gtype != rel.split("/")[-2]:
            errs.append("E1 类型 `%s` 与目录 `%s` 不一致" % (gtype, rel.split("/")[-2]))
        else:
            dp = os.path.join(ROOT, "data", gtype, name + ".json")
            if not os.path.exists(dp):
                errs.append("E1 Data 缺失：data/%s/%s.json" % (gtype, name))
            else:
                try:
                    json.load(io.open(dp, encoding="utf-8"))
                except Exception as e:
                    errs.append("E6 Data JSON 非法：%s" % str(e)[:60])

        heads = split_heads(text)
        need = PRELOAD.get(gtype)
        if need:
            idx = []
            for h in need:
                if h in heads:
                    idx.append(heads.index(h))
                elif h not in ("简介", "出处"):
                    # 史实不足以支撑该节时允许暂缺，但要留痕（宁缺勿凑）
                    warns.append("W4 缺节「%s」（史实不足可暂缺，勿写空节）" % h)
            if idx != sorted(idx):
                errs.append("E5 节序错：%s" % " / ".join(heads))
        for h in heads:
            if h in RETIRED_HEADS:
                errs.append("E5 用了已废节名「%s」" % h)
    elif rel.split("/")[0] in TYPES:
        warns.append("W3 缺少首行 {{#invoke:信息框|item|…}}（实体页信息框必须由 Data 驱动）")

    # W6 「需要扩展」参数是否跟上实际引章
    mx = 0
    for cm in re.finditer(r"\{\{Ref\|c+\|(\d+)\}\}", text):
        mx = max(mx, int(cm.group(1)))
    for cm in re.finditer(r"\{\{Quote\|[^}]*?第(\d+)章", text):
        mx = max(mx, int(cm.group(1)))
    em = re.search(r"\{\{需要扩展\|(\d+)\}\}", text)
    if em and mx > int(em.group(1)):
        warns.append("W6 {{需要扩展|%s}} 落后于已引章号（最大 %d）" % (em.group(1), mx))

    # W7 Data「最后出场章节」是否落后于页面已引章号（正文补了新章、字段没跟着改）
    if m and mx:
        dp2 = os.path.join(ROOT, "data", rel.split("/")[-2], name + ".json")
        if os.path.exists(dp2):
            try:
                dj = json.load(io.open(dp2, encoding="utf-8"))
                cm = re.search(r"(\d+)", str(dj.get("最后出场章节") or ""))
                if cm and int(cm.group(1)) < mx:
                    warns.append("W7 Data 最后出场章节=第%s章，页面已引至第%d章（字段疑未回填）"
                                 % (cm.group(1), mx))
            except Exception:
                pass

    # E2 正文章节号（排除 {{Ref}} 所在行）
    for i, line in enumerate(text.split("\n"), 1):
        if "{{Ref" in line or "{{Quote" in line:
            continue  # 章号只许活在 {{Ref}} 与 {{Quote}} 的署名位
        if re.search(r"第[0-9一二三四五六七八九十]+章", line):
            errs.append("E2 正文含章节号 L%d：%s" % (i, line.strip()[:40]))

    # E9 裸写飞鹰纪年（年表标题是模板链接的锚点，必须裸写；文档里的 nowiki 也不改）
    for i, line in enumerate(text.split("\n"), 1):
        if not BARE_YEAR.search(line):
            continue
        if rel == "多子多福大事年表.wiki" and YEAR_HEADING.match(line.strip()):
            continue
        if "<nowiki>" in line or "{{Quote" in line:
            continue
        for bm in BARE_YEAR.finditer(line):
            errs.append("E9 裸写飞鹰纪年 L%d：%s（应写 {{Year|%s}}）"
                        % (i, bm.group(0), bare_year_arg(bm)))

    # E10 Markdown 星号加粗：灰机不渲染 **x**，必须写 '''x'''
    # 用等长掩码排除 nowiki / HTML 注释 / 模板里的 nowiki 示例；行号保留
    md_spans = [m.span() for m in re.finditer(
        r"<nowiki>.*?</nowiki>|<!--.*?-->", text, re.S | re.I)]
    md_src = _mask_keep_len(text, md_spans)
    for i, line in enumerate(md_src.split("\n"), 1):
        if "{{Quote" in line:  # 引文内原文措辞，不改
            continue
        for bm in re.finditer(r"\*\*(.+?)\*\*", line):
            errs.append("E10 Markdown 加粗 L%d：%s（应写 '''%s'''）"
                        % (i, bm.group(0), bm.group(1)))

    # E3 出处节
    if "{{Ref|c|" in text or "{{Ref|cc|" in text:
        if not re.search(r"==\s*出处\s*==", text):
            errs.append("E3 有 {{Ref}} 却缺「==出处==」")
        elif "reflist" not in text.lower():
            errs.append("E3 缺 {{Reflist}}")

    # E4 / E8 分类（分类页本身就是 [[Category:父]]，不受这两条约束）
    cats = [] if rel.startswith("分类/") else handwritten_cats(text)
    for pos, c in cats:
        if c in MAINT_CATS:
            continue
        if c in auto_cats:
            errs.append("E4 手写了 Ａ/Ｂ 类「%s」（模块自动生成）" % c)
        elif c not in all_cats:
            errs.append("E4 分类「%s」不在 schema/分类体系.md" % c)
    if cats:
        tail = text[max(p for p, _ in cats):]
        if tail.strip().replace("\n", "") and not all(
                re.fullmatch(r"\[\[Category:[^\]]+\]\]", l.strip())
                for l in tail.strip().split("\n") if l.strip()):
            errs.append("E8 分类行之后还有其他内容")

    # E7 末尾换行（一级分类页允许空内容）
    if text and not text.endswith("\n"):
        errs.append("E7 缺末尾换行")

    # W1 否定式断言
    for i, line in enumerate(text.split("\n"), 1):
        if NEGATIVE.search(line):
            warns.append("W1 否定断言 L%d：%s" % (i, line.strip()[:40]))

    # W5 相对时间（{{Quote}} 内是原文引文，不改）
    for i, line in enumerate(text.split("\n"), 1):
        if "{{Quote" in line:
            continue
        if RELATIVE.search(line):
            warns.append("W5 相对时间 L%d：%s" % (i, line.strip()[:40]))

    # W2 内链重复
    seen = {}
    for lm in re.finditer(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]", text):
        t = lm.group(1).strip()
        if t.startswith("Category:") or t == name:
            continue
        seen[t] = seen.get(t, 0) + 1
    dup = {k: v for k, v in seen.items() if v > 1}
    if dup:
        warns.append("W2 内链重复：%s" % "、".join("%s×%d" % (k, v) for k, v in dup.items()))

    # W8 品质层诊断：只由 --w8 开启，warning 不阻断
    if entities is not None:
        w8 = check_w8(text, rel, name, entities)
        if w8:
            warns.append("W8 首现无内链 %d 处：%s" % (len(w8), "；".join(w8)))

    return errs, warns


def main():
    args = sys.argv[1:]
    w8_mode = "--w8" in args
    args = [a for a in args if a != "--w8"]
    filters = args
    all_cats, auto_cats = load_taxonomy()
    entities = load_entities() if w8_mode else None
    nerr = nwarn = npage = 0

    for root, _, files in os.walk(os.path.join(ROOT, "pages")):
        for f in sorted(files):
            if not f.endswith(".wiki"):
                continue
            path = os.path.join(root, f)
            rel = os.path.relpath(path, os.path.join(ROOT, "pages")).replace("\\", "/")
            if filters and not any(x in rel for x in filters):
                continue
            npage += 1
            errs, warns = check_page(path, rel, all_cats, auto_cats, entities)
            if errs or warns:
                print("\n%s" % rel)
                for e in errs:
                    print("  ✗", e)
                for w in warns:
                    print("  !", w)
            nerr += len(errs)
            nwarn += len(warns)

    print("\n—— 共查 %d 页：%d 个 error，%d 个 warning ——" % (npage, nerr, nwarn))
    if nerr:
        print("error 必须清零再提交；warning 逐条人工确认。")
    return 1 if nerr else 0


if __name__ == "__main__":
    sys.exit(main())
