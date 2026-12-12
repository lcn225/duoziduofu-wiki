# 页面投稿规则

本文件规定「仓库 → 灰机」页面内容的写入方式。**Data 页不适用本规则**（Data 是权威、整页覆盖，见本文零节）。

## 前提

1. **页面以线上为准**。仓库里的 `pages/` 是**草稿与评审区**——既不是线上状态的副本，也不是线上应该长成的样子。社区在线上做的编辑是正常行为，不回滚、不覆盖。
   正文上线**只有人工粘贴一条路**：`page-compile` skill 产出可粘贴的 wikitext，人或站长贴上去。没有自动通道（原因见第五节）。所以 `pages/` 的价值在于「写稿、互审、留底」，不在于「部署」。
2. **infobox 由 Data 驱动**。`{{#invoke:信息框|item|人物|{{PAGENAME}}}}` 会随 Data 自动变，所以**数据变化不需要改页面**。本规则只管叙述文字（简介 / 性格与外貌 / 修行与功法 / 事迹）。
3. **永不静默覆盖**。除「新建」外，所有覆盖性写入必须带 `baserevid`，让 MediaWiki 自己挡住并发冲突。

## 零、写入通道（先读这条）

灰机官方技术指引（`reference/huiji/推土机架构README.md`）明确：**禁止 bot 直接访问 api.php**，推荐用「灰机 Wiki 数据更新器」（HuijiUpdater）做页面同步；直接请求 api.php 需向 staff 申请 authkey。

**2026-12-12 站长答复：页面初创可以用 updater 批量推送。** 这一句把能力边界定清楚了 ——

| 目标 | 通道 | 能力 | 状态 |
|---|---|---|---|
| 页面初创（线上不存在） | HuijiUpdater 批量 push | 整页新建 | ✅ 站长认可 |
| `Data:` 页 | HuijiUpdater | 整页同步，updater 按 manifest 里的 revid 自行挡并发冲突 | ✅ 官方推荐 |
| 已存在页面的更新（含段落级） | 无 | updater 只能整页，api.php 需 authkey | ⏸ 暂时搁置 |

两条结论：

1. **authkey 不再是本项目的前提。** 初创走 updater，Data 走 updater，两件事都不需要 authkey。段落级编辑这一项能力**暂时放弃**，本文第一节那四种形态里只保留「新建」一种在实际运行，其余三种留作日后 staff 认可以后的预案。
2. **「初创」必须严格判定。** updater 的 push 不区分新建与覆盖：工作区里存在的页面一律按整页上传。所以能不能推，取决于「工作区里有这个文件、而线上没有」——这个判定交给 `tools/stage_pages.py`，它对照 pull 下来的 manifest 分类，只放行线上不存在的页面。

> 另注：`信息框.lua` 用 `_id = "Data:" .. 类型 .. "/" .. 名称 .. ".json"` 精确查文档，所以 **Data 必须一实体一页**，不能按官方推荐的 tab 合并格式存放（除非改模块）。


## 一、四种形态（三种是预案）

**现行只有「新建」，走 updater。** 其余三种都必须 api.php，通道未认可，仅作预案写在这里——真要启用，先回去问 staff。

| 形态 | 通道 | 现时状态 |
|---|---|---|
| 新建 | updater push（工作区有文件 + 线上不存在） | ✅ 现行 |
| 段落追加 | api.php `section=N` + `appendtext` | ⏸ 预案 |
| 段落改写 | api.php `section=N` + `text`（该节全文） | ⏸ 预案 |
| 整页重写 | api.php `text`（全文） | ⏸ 预案，红线：必须人工确认 |

### 1. 新建（现行，走 updater，不碰 api.php）

1. 文件放进仓库对应目录（`templates/` / `modules/` / `forms/` / `data/` / `pages/`），并在 `tools/page-map.json` 里登记它的线上标题；
2. `python tools/stage_pages.py --dry-run` —— 确认它落在「新建」或「草稿区新增」一栏。落在「跳过」说明线上已有，不许推；
3. `python tools/stage_pages.py --stage --commands` —— 写进工作区并打印要敲的命令；
   默认**只写框架页**（模板/模块/表单/Data/首页/年表）。**正文条目页不写。**
4. 按打印的命令先 `push --dry-run` 预演，核对输出的标题，再去掉预演标志正式推。

> **草稿区这道闸（2026-12-12 起）**
> `pages/` 下 6 个实体子目录（人物/功法/势力/地理/概念/法器）的定位是**正文草稿与互审区**，
> 里面随时可能有没定稿的稿子。所以脚本对新出现的条目页默认拦下，只在「草稿区新增」一栏列出。
> 整批确认定稿后，才加 `--include-pages` 放行：
> ```
> python tools/stage_pages.py --stage --include-pages --commands
> ```
> `pages/` 根下的首页、大事年表是确定产物，不受这道闸影响。

「新建」的判据是工作区 manifest（由 pull 生成）。没有 manifest 时脚本拒绝写入 —— 宁可不传，也不能盲推。

> 下面 2–4 节是**预案**，保留原始设计，供日后 staff 认可 api.php 通道时启用。未获认可前不得执行。

### 2. 段落追加

先按**标题名**定位节号，不要硬编码数字——线上段落可能被社区增删过。

```
action=edit
title=<页面名>
section=<节号>
appendtext=<新增内容>
baserevid=<线上当前 revid>
summary=补充第<章>章事迹
```

节号规则：`0` 是首节（第一个标题之前的内容），此后每个 `==` / `===` 标题按出现顺序递增。`事迹` 下的 `练气期`、`筑基期` 是**独立小节**，要追加到某一境界的事迹，定位的是该小节而不是父节。

### 3. 段落改写

先取线上该节原文，替换目标句，再把整节提交：

```
action=edit
title=<页面名>
section=<节号>
text=<该节改后的完整内容，不含标题>
baserevid=<线上当前 revid>
summary=订正<具体内容>
```

### 4. 整页重写

```
action=edit
title=<页面名>
text=<全文>
baserevid=<线上当前 revid>
summary=<必须写清改了什么>
```

**前置要求**：先用 `action=compare` 对比 `pages/.state.json` 里记录的 revid 与线上当前 revid，确认社区改了什么，再决定是否整页重写。

## 二、红线：必须人工确认

出现下列任一情况，脚本**只输出待提交内容与差异，不自动写入**：

1. 整页重写（无论社区是否改过）。
2. `action=compare` 显示**社区改动落在本次要改的同一节**。
3. `editconflict` 重试一次后仍冲突。
4. 目标小节在线上已被改名或删除（结构变化）。
5. 编辑摘要为空，或只写「更新」这类无信息量的词。
6. 单次投稿涉及 3 个以上页面（批量投正文需人过目，避免机器人式刷页）。
7. 改动会让页面正文与 Data 明显矛盾（例如 Data 境界已变、正文仍写旧值），且未在摘要中说明。

## 三、基线同步：`pages/.state.json`

投稿前必须知道「社区改了什么」，否则无法判断会不会覆盖。做法是记录每页最后一次投稿的 revid：

```json
{
  "桂冈": { "revid": 1234, "timestamp": "2026-12-12T02:10:00Z", "summary": "补充第149章事迹" },
  "张谈": { "revid": 1198, "timestamp": "2026-12-11T13:40:00Z", "summary": "初稿" }
}
```

**投稿流程**（五步，顺序不可颠倒）：

1. **拉**：`action=query&prop=revisions&rvprop=content|ids|timestamp&rvslots=main` 取线上当前内容与 revid。
2. **比**：`action=compare&fromrev=<.state.json 里的 revid>&torev=<线上 revid>`，得到社区改动。
3. **改**：把本次改动打在**线上版本**上（不是仓库版本上）。
4. **推**：带 `baserevid=<线上 revid>` 提交；`editconflict` 则回第 1 步重试一次。
5. **回写**：成功后把线上新内容落回 `pages/`，并把新 revid 写进 `.state.json`。

`.state.json` 与 `pages/` 一起提交，二者必须同步——只有内容没有 revid，就没法做第 2 步。

## 四、账号与摘要

- **Data 页**：bot 账号，标记 bot（不进最近更改）。这是数据同步，社区不需要看。
- **页面正文**：**站长账号或人账号**，不标 bot。
  > 社区看到「机器人改了我写的段落」和看到「站长补充了第 150 章事迹」是完全不同的两件事。机器推数据是工具，机器写正文是冒犯。
- **编辑摘要**必须能独立读懂：写明**改了什么 + 依据哪章**。
  - 好：`补充第150章：桂冈受封幡将，附出处`
  - 差：`更新` / `同步` / `bot edit`
- 注意：走 updater 时，一次 push 只有一份登录态，没法按页切换账号。所以 Data 同步与框架页初创**分成两次 push**，各自用该用的账号。

## 五、CI 边界

- **GitHub Actions 不推送任何内容**，只做校验（`tools/stage_pages.py --dry-run` 查映射一致性 + Data 页 JSON 合法性）。
  理由：updater 的 push 依赖工作区、manifest revid 基线、登录态三样本地状态，CI 里没有；重建基线等于盲推。
- 推送一律在本地做，且**必须先 `--dry-run` 预演、看清将要新建的标题**，再正式推。
- `push --all` 这类全量推送永久废弃——它会用仓库旧版覆盖社区的所有编辑。
- 批量初创**只用于框架页**（模板 / 模块 / Form / Data）。条目页的首次创建仍优先靠**红链点击 + preload 模板**自然生长：几百个空页在 wiki 社区是负面行为，也会稀释「最近更新」。站长认可的是「能推」，不是「该拿它铺空页」。

## 六、改造状态（2026-12-12）

| 项 | 状态 |
|---|---|
| `tools/sysop_upload.py`（`action=edit` 全量写 19 页、无 baserevid、直连 api.php） | **已删除** |
| `tools/page-map.json` | 新增。仓库文件 → 线上标题的显式映射，标题不从文件名猜（`Ref_data.lua` 到底是 `模块:Ref/data` 还是 `模块:Ref_data`，猜不出来） |
| `tools/stage_pages.py` | 新增。渲染进 updater 工作区，按 manifest 分类为「新建 / Data 已存在 / 跳过」，只放行新建 |
| `.github/workflows/validate.yml`（原 `push.yml`） | 改为**只校验不推送**；同时移除了来路不明的 `@gjfleo/huijiwiki-tools` 依赖 |
| `pages/.state.json` | 仍缺。当前不影响——只推新建页，不涉及社区页面的基线比对 |
| 段落级投稿（第一、二节） | 保留为预案，通道未认可前**不实施** |
