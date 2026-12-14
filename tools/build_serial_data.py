#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""连载数据构建器 · 从起点存档台账派生 data/连载/连载数据.json

## 数据流

    1-存档/archive/catalog.csv          ← manage.py ingest/snapshot 写入的唯一台账
              │
              │ python tools/build_serial_data.py
              ▼
    data/连载/连载数据.json             ← 连载情况页的唯一事实源

台账的「首发时间」「章节字数」来自起点官方移动版目录页（见 manage.py
parse_mobile_catalog），本脚本只做派生，不新增任何事实。

## 何时跑

* 手动：在 3-维基/ 下 `python tools/build_serial_data.py`
* 自动：1-存档/manage.py 每次 ingest 写完 catalog.csv 后调本脚本（失败只警告，
  不阻断存档）。这样「更新原作文本时顺手更新 data」，页面数字不会落后于存档。

## 铁律

1. 不许手改 data/连载/连载数据.json——它是 catalog.csv 的派生视图。
2. 页面（pages/专题/连载情况.wiki）里出现的每个数字都应能在本文件里查到。
3. 纯标准库实现，不依赖 openpyxl。
"""
import collections
import json
import os
import re
import statistics as st
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
WIKI = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(WIKI, ".."))
CATALOG = os.path.join(ROOT, "1-存档", "archive", "catalog.csv")
OUT = os.path.join(WIKI, "data", "连载", "连载数据.json")

WEEKDAY = "一二三四五六日"
BJT = timezone(timedelta(hours=8))


def bucket(hour):
    if hour < 6:
        return "凌晨"
    if hour < 12:
        return "上午"
    if hour < 18:
        return "中午"
    return "晚间"


def wordband(wc):
    if wc < 2500:
        return "2500以下"
    if wc < 3000:
        return "2500-3000"
    if wc < 3500:
        return "3000-3500"
    if wc < 4000:
        return "3500-4000"
    return "4000以上"


def load_chapters():
    import csv
    rows = []
    with open(CATALOG, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            m = re.match(r"第(\d+)章", r["title"])
            if not m or r.get("status") != "active":
                continue
            dt = datetime.strptime(r["site_published_at"], "%Y-%m-%d %H:%M:%S")
            rows.append({
                "章": int(m.group(1)),
                "标题": r["title"][m.end():].strip(),
                "首发时间": r["site_published_at"],
                "星期": WEEKDAY[dt.weekday()],
                "发布时刻": dt.strftime("%H:%M"),
                "时段": bucket(dt.hour),
                "字数": int(r["site_word_count"]),
                "字符数": int(r["character_count"]),
                "_dt": dt,
            })
    rows.sort(key=lambda r: r["_dt"])
    return rows


def build():
    ch = load_chapters()
    if not ch:
        raise SystemExit("台账无 active 正文章，拒绝生成空数据")

    for r in ch:
        del r["_dt"]

    def dt(r):
        return datetime.strptime(r["首发时间"], "%Y-%m-%d %H:%M:%S")

    n = len(ch)
    words = [r["字数"] for r in ch]
    byday = collections.defaultdict(list)
    for r in ch:
        byday[dt(r).date()].append(r)

    # 时段分布（章数 + 字数双口径）
    slot_c = collections.Counter()
    slot_w = collections.Counter()
    for r in ch:
        slot_c[r["时段"]] += 1
        slot_w[r["时段"]] += r["字数"]
    slot = {
        k: {"章数": slot_c[k],
            "章数占比": round(slot_c[k] / n * 100, 1),
            "字数": slot_w[k],
            "字数占比": round(slot_w[k] / sum(words) * 100, 1)}
        for k in ("凌晨", "上午", "中午", "晚间")
    }

    hour_c = collections.Counter(dt(r).hour for r in ch)

    # 星期对比
    wd_c = collections.Counter()
    wd_w = collections.Counter()
    wd_hour = collections.defaultdict(list)
    for r in ch:
        w = r["星期"]
        wd_c[w] += 1
        wd_w[w] += r["字数"]
        wd_hour[w].append(dt(r).hour + dt(r).minute / 60)
    wd_slot = collections.defaultdict(collections.Counter)
    wd_band = collections.defaultdict(collections.Counter)
    for r in ch:
        wd_slot[r["星期"]][r["时段"]] += 1
        wd_band[r["星期"]][wordband(r["字数"])] += 1
    weekday = {}
    for w in WEEKDAY:
        days = [d for d in byday if WEEKDAY[d.weekday()] == w]
        dayset = sum(1 for r in ch if r["星期"] == w)
        single = sum(1 for d in days if len(byday[d]) == 1)
        weekday[w] = {
            "章数": dayset,
            "章数占比": round(dayset / n * 100, 1),
            "总字数": wd_w[w],
            "章均字数": round(st.mean([r["字数"] for r in ch if r["星期"] == w])),
            "平均发布钟点": round(st.mean(wd_hour[w]), 2),
            "单更日": single,
            "多更日": len(days) - single,
            "时段": {k: wd_slot[w][k] for k in ("凌晨", "上午", "中午", "晚间")},
            "字数段": {k: wd_band[w][k] for k in ("2500以下", "2500-3000", "3000-3500", "3500-4000", "4000以上")},
        }

    # 章际间隔
    gaps = []
    for a, b in zip(ch, ch[1:]):
        gaps.append((dt(b) - dt(a)).total_seconds() / 3600)
    gap_band = collections.Counter()
    for g in gaps:
        gap_band["12小时以内" if g < 12 else "12-24小时" if g < 24 else
                 "24-36小时" if g < 36 else "36-48小时" if g < 48 else "48小时以上"] += 1
    top_gaps = sorted(
        [((dt(b) - dt(a)).total_seconds() / 3600, a, b) for a, b in zip(ch, ch[1:])],
        key=lambda x: -x[0])[:10]

    # 字数分布
    band_c = collections.Counter(wordband(w) for w in words)
    q = st.quantiles(words, n=4)
    ascending = sorted(ch, key=lambda r: r["字数"])
    descending = sorted(ch, key=lambda r: -r["字数"])

    # 月度
    bymonth = collections.defaultdict(list)
    for r in ch:
        bymonth[dt(r).strftime("%Y-%m")].append(r)
    monthly = {}
    for m, v in sorted(bymonth.items()):
        monthly[m] = {
            "章数": len(v),
            "总字数": sum(r["字数"] for r in v),
            "章均字数": round(st.mean(r["字数"] for r in v)),
            "更新日": len(set(dt(r).date() for r in v)),
            "多更日": sum(1 for d, rs in byday.items()
                       if d.strftime("%Y-%m") == m and len(rs) >= 2),
            "平均发布钟点": round(st.mean(dt(r).hour + dt(r).minute / 60 for r in v), 2),
        }

    # 连更（自然日）
    days = sorted(byday)
    streaks = []
    cur = [days[0]]
    for d in days[1:]:
        if (d - cur[-1]).days == 1:
            cur.append(d)
        else:
            streaks.append(cur)
            cur = [d]
    streaks.append(cur)
    streak_data = []
    for s in sorted(streaks, key=lambda x: -len(x)):
        rs = [r for d in s for r in byday[d]]
        streak_data.append({
            "天": len(s),
            "起": s[0].isoformat(),
            "止": s[-1].isoformat(),
            "章数": len(rs),
            "字数": sum(r["字数"] for r in rs),
        })

    # 多更日
    multi_band = collections.Counter(len(v) for v in byday.values())
    multi_days = collections.defaultdict(list)
    for d, v in sorted(byday.items()):
        if len(v) >= 2:
            multi_days[len(v)].append({
                "日期": d.isoformat(),
                "章": [r["章"] for r in v],
                "字数": sum(r["字数"] for r in v),
            })
    multi_wd = collections.Counter(WEEKDAY[d.weekday()] for d, v in byday.items() if len(v) >= 2)

    data = {
        "_说明": "起点连载统计的唯一事实源；从 1-存档/archive/catalog.csv 派生，由 tools/build_serial_data.py 生成。禁止手改。",
        "meta": {
            "数据来源": "起点官方移动版章节目录（首发时间、章节字数）",
            "生成时间": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
            "统计截止": ch[-1]["首发时间"],
            "正文章数": n,
            "非正文条目": ["上架感言（2026-10-16 07:58:19，不计入章数与字数）"],
            "区间起": ch[0]["首发时间"],
            "区间止": ch[-1]["首发时间"],
            "跨度天数": (dt(ch[-1]).date() - dt(ch[0]).date()).days + 1,
            "有更新日": len(byday),
            "无更新日": [d.isoformat() for d in _date_range(days[0], days[-1]) if d not in byday],
            "累计字数": sum(words),
            "章均字数": round(st.mean(words)),
            "章均字数中位": round(st.median(words)),
            "字数四分位": [round(x) for x in q],
            "字数标准差": round(st.pstdev(words)),
        },
        "chapters": ch,
        "stats": {
            "时段": slot,
            "小时": {str(k): hour_c[k] for k in range(24) if hour_c[k]},
            "星期": weekday,
            "间隔": {
                "次数": len(gaps),
                "中位小时": round(st.median(gaps), 1),
                "平均小时": round(st.mean(gaps), 1),
                "最短小时": round(min(gaps), 1),
                "最长小时": round(max(gaps), 1),
                "分布": {k: gap_band[k] for k in ("12小时以内", "12-24小时", "24-36小时", "36-48小时", "48小时以上") if gap_band[k]},
                "24小时内次数": sum(1 for g in gaps if g < 24),
                "最长TOP10": [{"小时": round(g, 1), "前章": a["章"], "后章": b["章"],
                            "前时间": a["首发时间"], "后时间": b["首发时间"]} for g, a, b in top_gaps],
            },
            "字数": {
                "分布": {k: band_c[k] for k in ("2500以下", "2500-3000", "3000-3500", "3500-4000", "4000以上")},
                "最长10章": [{"章": r["章"], "标题": r["标题"], "字数": r["字数"],
                           "日期": r["首发时间"][:10], "星期": r["星期"], "时刻": r["发布时刻"]} for r in descending[:10]],
                "最短10章": [{"章": r["章"], "标题": r["标题"], "字数": r["字数"],
                           "日期": r["首发时间"][:10], "星期": r["星期"], "时刻": r["发布时刻"]} for r in ascending[:10]],
            },
            "月度": monthly,
            "连更": streak_data,
            "多更": {
                "日数分布": {str(k): multi_band[k] for k in sorted(multi_band)},
                "记录": {str(k): multi_days[k] for k in sorted(multi_days)},
                "星期分布": {w: multi_wd[w] for w in WEEKDAY},
                "多更章均字": round(st.mean(r["字数"] for v in byday.values() if len(v) >= 2 for r in v)),
                "单更章均字": round(st.mean(r["字数"] for v in byday.values() if len(v) == 1 for r in v)),
                "日字数": {
                    "平均": round(st.mean(sum(r["字数"] for r in v) for v in byday.values())),
                    "中位": round(st.median(sum(r["字数"] for r in v) for v in byday.values())),
                    "最低": min((sum(r["字数"] for r in v), d.isoformat()) for d, v in byday.items()),
                    "最高": max((sum(r["字数"] for r in v), d.isoformat()) for d, v in byday.items()),
                },
            },
        },
    }
    return data


def _date_range(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def main():
    data = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已生成 %s" % os.path.relpath(OUT, ROOT))
    print("  %d 章 / %d 字 / 截至 %s" % (
        data["meta"]["正文章数"], data["meta"]["累计字数"], data["meta"]["统计截止"]))


if __name__ == "__main__":
    main()
