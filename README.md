# 多子多福 wiki 工作区

《多子多福：开创仙朝》的灰机 wiki 内容工程仓库。与"修真门派掌门路维基"是同一团队的兄弟站。

## 定位

- **本仓库是单一事实源**。协作者通过 Fork/PR 贡献内容，不直接编辑线上 wiki。
- **更新统一走站长机器人**：PR merged → GitHub Actions → `huiji-updater push` → 灰机 wiki。
- 内容链路：**原文 → 表格（结构化数据）→ wiki 页**。

## 目录结构

```
schema/      字段规范（人物/势力/地理/设定），硬约束来源
templates/   条目页 wikitext 骨架，段落顺序固定
data/        Data 页 JSON（人物/势力/地理/设定），协作者产出增量 diff
pages/       条目页 wikitext（人物/势力/地理/设定）
modules/     灰机模块源码（数据函数/信息框/数据表/搜索器/Ref）+ Ref/data，部署见 DEPLOY.md
reference/   掌门路 wiki 的原始数据表与模板说明（字段/结构参照，不参与部署）
.claude/skills/wiki-compile/  编译 Skill：读增量→填字段→产出 diff
.github/workflows/  PR merged 自动推送的 workflow
```

原文、云端快照、孕期查询工具等敏感/无关内容**不在本仓库**，保留在工作区外层。
每位协作者各自持有原文；本仓库只有 Skill，没有专用 agent——靠统一规范保证产出风格一致。

## 范式来源

schema 字段与条目模板参照掌门路 wiki 的实际数据文件（工作区 `zml/` 目录）：
- `data/zml_huiji_dataV7_人物.csv` 等 4 张表 → 字段名对齐依据
- `掌门路wiki模板.txt` / `掌门路wiki数据结构.txt` / `齐妆示例.txt` → 模板调用与段落结构依据
- 关键信息：infobox 用 `{{#invoke:信息框|item|人物|{{PAGENAME}}}}` 由 Data 自动驱动；出处用 `{{Ref|c|章号}}`。

## 铁律

1. 出处只写章节（如"第142章"），不写行号。
2. 只收原文明确有据的内容，不臆造。
3. 品阶只写原文明确标注的；"二阶"多为计价单位，不是品阶。
4. 关系图用灰机 Chart 模板，不手画。
5. 字段名对齐掌门路 Excel 表头，infobox 由 Data 自动驱动，条目页不手填字段。

## 起步顺序

先做"人物"一条线跑通闭环（Data diff → PR → bot 推送 → 页面渲染），再做势力，最后世界观。

## 协作

见 [CONTRIBUTING.md](CONTRIBUTING.md)。
