# 协作规范

## 怎么贡献

1. Fork 本仓库，从 `master` 建分支。
2. 按 `.claude/skills/wiki-compile/SKILL.md` 的流程编译增量。
3. 提交 PR，说明改了哪些条目、依据哪些章节。
4. 站长 review 合并后，Actions 自动推送到灰机 wiki。

## 改格式/表头

`schema/` 和 `templates/` 是硬约束，改它们会影响所有条目。
修改时 PR 里要说明影响范围，并确认灰机线上对应的 infobox 模板参数名已同步（字段名必须与线上模板参数对齐，否则数据渲染不出来）。

## 风格收敛

风格靠 PR diff 迭代：审稿人反复修改的地方，整理成规则写进 `SKILL.md` 的"风格约定"或 schema 注释，逐步固化。不指望一次 prompt 调到位。

## 权限与凭据

- bot 凭据（authkey、账号密码）只放 GitHub Secrets，不进仓库、不写页面。
- 灰机禁止 bot 直接打 api.php；推送走 HuijiUpdater CLI，请求头带 `X-authkey` 过 CDN。

## 检查清单（提交前）

- [ ] 出处只有章节，无行号
- [ ] 字段与 schema 一致
- [ ] 品阶原文有据
- [ ] 无臆造内容
- [ ] 关系图用模板未手画
