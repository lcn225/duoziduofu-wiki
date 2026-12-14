# -*- coding: utf-8 -*-
"""Data 总表构建器 · 多子多福 wiki（A 方案，2026-12-13 定）

## 数据流

    data/<类型>/<名称>.json        ← 唯一事实源（协作者改这里、提 PR）
              │
              │ python tools/build_data_summary.py
              ├──────────────────► data/gen/*.csv              ← 入库产物，GitHub 点开即表格，供 PR 预览评审
              └──────────────────► data/gen/dzdf_Data汇总.xlsx  ← 本地查看产物（*.xlsx 已 gitignore）

CI 跑 `python tools/build_data_summary.py --check` 守卫：
data/*.json 改了而 data/gen/*.csv 没跟着重生成 → 判失败。

## 用法（在 3-维基/ 目录下）

    python tools/build_data_summary.py          # 重生成全部产物
    python tools/build_data_summary.py --check  # 只校验、不写文件（CI 与提交前自检）

## 铁律

1. 禁止手改 data/gen/ 下任何文件——那是从 JSON 派生的只读视图。
2. 新增或改字段后必须重跑本脚本，并把 data/gen/*.csv 一起提交，否则 CI 不过。
3. 分类按 JSON 的「种类/类型」字段细分；法器四类的 sheet 名用掌门路术语
   （植→灵植、阵→法阵、兵→兵器、物→灵材）。底层 data 六目录不动
   （信息框模块硬绑定，改目录等于改渲染链路）。
4. 纯标准库实现，不依赖 openpyxl。
"""
import collections
import csv
import glob
import html
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
WIKI = os.path.abspath(os.path.join(HERE, ".."))
DATA = os.path.join(WIKI, "data")
GEN = os.path.join(DATA, "gen")
XLSX = os.path.join(GEN, "dzdf_Data汇总.xlsx")

FOLDERS = ["人物", "势力", "地理", "功法", "法器", "设定"]

# 法器「种类」取值照云端《物事品阶》表 14 列（见 schema/法器.yaml）：
#   兵=兵器法器 / 物=杂器储具 / 材=材料 / 食=灵食 / 符 / 丹 / 阵 / 兽 / 植 / 鬼
# 这里只做「视图类名」的友好化，不改底层取值。物是杂器（玉佩、储物袋一类），不是灵材。
KIND_ALIAS = {
    "兵": "兵器", "物": "杂器", "材": "灵材", "食": "灵食", "符": "符箓",
    "丹": "丹药", "阵": "法阵", "兽": "灵兽", "植": "灵植", "鬼": "尸鬼",
}


def sheet_of(folder, obj):
    # 人物/势力/设定：整体一张，不再细分（设定字段统一，类型只作列值）
    if folder in ("人物", "势力", "设定"):
        return folder
    if folder in ("地理", "功法"):
        return obj.get("种类") or folder
    if folder == "法器":
        k = obj.get("种类") or "法器"
        return KIND_ALIAS.get(k, k)
    return folder


def collect():
    buckets = collections.OrderedDict()
    for folder in FOLDERS:
        for path in sorted(glob.glob(os.path.join(DATA, folder, "*.json"))):
            obj = json.load(open(path, encoding="utf-8"))
            name = os.path.splitext(os.path.basename(path))[0]
            buckets.setdefault(sheet_of(folder, obj), []).append((folder, name, obj))
    return buckets


def table_of(items):
    """返回 (字段并集, 行字典列表)。字段顺序稳定：id/名称 前置，其余按条目出现顺序。"""
    fields = ["id", "名称"]
    for _, _, obj in items:
        for k in obj:
            if k not in fields and k != "id":
                fields.append(k)
    rows = []
    for folder, name, obj in items:
        row = {"id": "%s/%s" % (folder, name)}
        for k, v in obj.items():
            if isinstance(v, list):
                v = "、".join(map(str, v))
            row[k] = v
        rows.append(row)
    return fields, rows


def render_csv(items):
    """纯文本（LF 换行，不含 BOM）。

    BOM 由写文件时的 encoding='utf-8-sig' 统一添加——这里若再加一次会变成
    双 BOM，读回时首个字段名被污染成 '\\ufeffid'。GitHub 网页与 Excel 都能
    正确识别 utf-8-sig 写入的 BOM。
    """
    fields, rows = table_of(items)
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(fields)
    for row in rows:
        w.writerow([row.get(k, "") for k in fields])
    return buf.getvalue()


def esc(s):
    return html.escape(str(s), quote=False)


def col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def write_xlsx(buckets):
    names = list(buckets.keys())
    with zipfile.ZipFile(XLSX, "w", zipfile.ZIP_DEFLATED) as z:
        ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
              '<Default Extension="xml" ContentType="application/xml"/>',
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
              '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
        for i in range(1, len(names) + 1):
            ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i)
        ct.append("</Types>")
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')

        wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
        for i, name in enumerate(names, 1):
            wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (esc(name), i, i))
        wb.append("</sheets></workbook>")
        z.writestr("xl/workbook.xml", "".join(wb))

        rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
        for i in range(1, len(names) + 1):
            rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (len(names) + 1))
        rels.append("</Relationships>")
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))

        z.writestr("xl/styles.xml", '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="10"/><name val="Calibri"/></font></fonts><fills count="1"><fill><patternFill patternType="none"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs></styleSheet>''')

        for i, name in enumerate(names, 1):
            fields, rows = table_of(buckets[name])
            xml = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                   '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
            xml.append('<row r="1">')
            for ci, key in enumerate(fields):
                xml.append('<c r="%s1" t="inlineStr" s="1"><is><t xml:space="preserve">%s</t></is></c>' % (col_letter(ci), esc(key)))
            xml.append("</row>")
            for ri, row in enumerate(rows, 2):
                xml.append('<row r="%d">' % ri)
                for ci, key in enumerate(fields):
                    if key not in row or row[key] in ("", None):
                        continue
                    xml.append('<c r="%s%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (col_letter(ci), ri, esc(row[key])))
                xml.append("</row>")
            xml.append("</sheetData></worksheet>")
            z.writestr("xl/worksheets/sheet%d.xml" % i, "".join(xml))


def check(buckets):
    expected = {"%s.csv" % name: render_csv(items) for name, items in buckets.items()}
    if not os.path.isdir(GEN):
        print("缺少 data/gen/ 目录。")
        print("修复：在 3-维基/ 下跑 python tools/build_data_summary.py，并把 data/gen/*.csv 一起提交。")
        return 1
    errors = []
    for fn, content in expected.items():
        path = os.path.join(GEN, fn)
        if not os.path.exists(path):
            errors.append("缺少 data/gen/%s" % fn)
            continue
        with open(path, encoding="utf-8-sig", newline="") as f:
            actual = f.read()
        if actual != content:
            errors.append("data/gen/%s 与 JSON 不一致" % fn)
    for fn in os.listdir(GEN):
        if fn.endswith(".csv") and fn not in expected:
            errors.append("data/gen/%s 已无对应数据（多余产物）" % fn)
    if errors:
        print("总表产物过期或缺失：")
        for e in errors:
            print("  - " + e)
        print("\n修复：在 3-维基/ 下跑 python tools/build_data_summary.py，并把 data/gen/*.csv 一起提交。")
        return 1
    print("--check 通过：%d 个 CSV 与 data/*.json 一致" % len(expected))
    return 0


def main():
    buckets = collect()
    if "--check" in sys.argv:
        return check(buckets)

    os.makedirs(GEN, exist_ok=True)
    for name, items in buckets.items():
        path = os.path.join(GEN, "%s.csv" % name)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(render_csv(items))
    # 清理已下架的旧 CSV（sheet 改名或合并后残留，别让旧表混进仓库）
    expected = {"%s.csv" % name for name in buckets}
    for fn in os.listdir(GEN):
        if fn.endswith(".csv") and fn not in expected:
            os.remove(os.path.join(GEN, fn))
            print("清理旧产物: %s" % fn)
    write_xlsx(buckets)
    print("生成 %d 个 CSV → %s/" % (len(buckets), GEN))
    print("生成 %s" % XLSX)
    print("%d 个 sheet / %d 条" % (len(buckets), sum(len(v) for v in buckets.values())))
    for name, items in buckets.items():
        print("  %s: %d 条" % (name, len(items)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
