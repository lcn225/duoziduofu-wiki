# 帮助:推土机架构/README（灰机官方技术指引）

- 来源：https://www.huijiwiki.com/p/26199
- revid：42454 · 抓取时间：2026-12-11T23:43:57+08:00
- 用途：灰机官方给 AI 读的技术规范，说明站点平台能力与推荐方案。**改动模块/前端/数据层前先读本文。**

---

这是一个提供给AI阅读的技术指引，方便AI能够更好的理解灰机wiki相关游戏数据项目应该遵循的一般性规范。

## 用途

当你在使用AI时，例如网页对话/本地harness，将本页面的 url `https://www.huijiwiki.com/p/26199` 直接喂给你的AI，告诉他请先阅读本文档来了解灰机wiki的特点和推荐的方案

## 概述

* 灰机基于 MediaWiki 搭建，版本为 [[special:version]]
* 灰机的托管站点使用独立的二级域名如 xxx.huijiwiki.com
* 灰机使用较为严格的网络请求策略，禁止 bot 直接访问 api.php，不能保证自动化脚本的每一次请求都被正确响应。推荐使用 [[帮助:灰机Wiki数据更新器]] 进行页面同步拉取到本地/更新，直接请求 api.php 需要向 staff 进行申请，获得 authkey 后才能正常通信

## 重要扩展

灰机安装了以下重要扩展

* [[帮助:模块|Lua]]，推荐使用 Lua 的 Module 而不是 wikitext 的 Template
* [[帮助:零件|Gadget]]，推荐使用 gadget:xxx.js / gadget:xxx.css 来管理单独开发的代码而不是都塞到 common.css / common.js 里，并通过 Gadget definition 来构建 bundle 方便打包移植，也可以直接在 templatemanager.huijiwiki.com 使用其他用户共享的代码模块

## 前端相关

* 灰机使用通用的 user 页面，去除了 MediaWiki 的 user page 以及挂在 user page 下的 sandbox / JavaScript / CSS 页面
* 灰机的 JavaScript 版本支持到 **ES4**，ES5/ES6 代码在被 MediaWiki 压缩后无法生效，需要进行转换才可以使用（Mustache 模板提供的 html 页面不受影响）

灰机支持以下功能

* [[帮助:Tailwind CSS参考|Tailwind]]
* [[帮助:使用CSS变量|CSS变量]]，预设样式 [[帮助:在CSS中使用主题色彩]]
* [[帮助:Mustache模板|mustache]]，通过 html 页面可以插入复杂的 js 和 css 以及前端控件，绕过大部分的 MediaWiki 限制
* [[帮助:数学公式|MathJax3]]
* [[帮助:Mermaid|Mermaid]]
* [[帮助:在灰机使用Less|Less]] 语法
* [[templatemanager:template:Fa|Fontawesome模板]]
* [[帮助:字体|预制中英文字体]]
* [[帮助:折叠|基于 JavaScript 的内容折叠]]

## 数据存储相关

灰机支持独有的 [[帮助:MongoDB支持|MongoDB]] 数据库，不推荐使用 Semantic MediaWiki，无法使用 Cargo / Bundle。灰机 Db 扩展允许用户通过将 tab / tabx / json 格式页面更新到 Data 命名空间，数据可以进入 MongoDB，通过 Lua 模块中提供的 `mw.huiji.db.find`、`mw.huiji.db.findOne`、`mw.huiji.db.aggregate` 进行真正的数据库查询/聚合

* 建议本地清理数据，整理成 500KB 以内的 json 文件（数量不限）
* 通过 [[帮助:灰机Wiki数据更新器]] 将 json 文件同步到网页，**每个页面是一个 _id**。tab/tabx 格式每行一个 _id
* 推荐通过 lua 模块进行查询、聚合
  * 可以使用 [[帮助:搜索器与检索工具]]、[[帮助:SMongo]] 等简单的轮子加速开发
  * 由于 MediaWiki 的性能限制，`mw.huiji.db.find` 和 `mw.huiji.db.aggregate` 等属于**高开销函数**（与其他高开销函数共享单页面 **100 次**的使用限制），因此推荐使用 [[templatemanager:Manifest:鼠标提示框]] 进行鼠标悬浮窗异步加载（懒加载）
  * 在 JavaScript 中亦可以使用函数查询灰机 Db
  * 由于 MediaWiki 的 lua 有 **50MB 的内存限制**，因此推荐使用数据查询中的 `projection` 进行优化，或者使用 `mw.loadData()` 避免数据重复加载

[[分类:顶层帮助文档]]
