# source/ 目录说明(维护向导)

本目录是流水线的"状态与人工输入区"。数据按语言分目录:`source/<lang>/` 内每语言一套译文案卷(`zh_cn` = 简体中文默认目录,`ja` = 日本語);与语言无关的共享文件(官方快照、许可扫描、作者下架名单等)留在 `source/` 根目录。`<lang>` 即各脚本的 `--lang` 参数(默认 `zh_cn`)。

## 人工维护(汉化团队用)

### `source/<lang>/glossary.json` —— 术语表(每语言一份)

AI 翻译必须遵守的术语对照,分两节:

- `terms`: 地点/概念/设施等,要求**直接译为该语言**
  ```json
  { "Quantum Moon": "量子卫星", "Warp Core": "跃迁核心" }
  ```
- `characters`: 角色名,要求**首次出现用「原名(译名)」格式**,同段后续只用译名
  ```json
  { "Hornfels": "霍恩费斯", "Solanum": "所莱内姆" }
  ```

**更新方式**: 直接改文件并推送。流水线会自动: 值变更的词条对已有译文做零成本替换; 新增词条只重译原文含该词的字段。无需手动触发。ja 等语言的值须**人工取证后填充**,不得凭 AI 猜测(见下文「多语言」)。

### `source/<lang>/human_translations.json` —— 人工翻译覆盖(每语言一份)

格式 `{ "uniqueName": { "字段": "译文" } }`,优先级高于 AI:

```json
{ "xen.NewHorizons": { "name": "新地平线" } }
```

**更新方式**: 新增/修改后推送即可 —— 自动覆盖已缓存的 AI 译文(机器永不覆盖人工)。

### `source/readme_denylist.json` —— 作者下架名单(根目录,全部语言共享)

数组,列入的 uniqueName 其 README 不会被翻译(尊重作者意愿):

```json
["Some.AuthorMod"]
```

### `source/license_overrides.json` —— 许可人工裁决(根目录,全部语言共享)

格式 `{"uniqueName": "SPDX标识"}`,**优先级高于自动扫描**。用于修正 GitHub 无法识别但经人工确认的许可(`NOASSERTION`),或确认开放许可后开启对应翻译:

```json
{ "picalines.OuterScout": "MIT" }
```

**更新方式**: 修改后推送即生效——流水线每次同步都会重新合并本表(随翻译缓存一同提交)。

### `source/mod_facts.json` —— 已核实的游戏内语言和安装要求

按模组 `uniqueName` 保存。中文支持必须有 `languageSource`（作者发布说明或官方模组档案），安装要求使用对应版本的作者 `manifest.json`（`manifestSource`）。只有 `version` 与当前发布版本一致才会显示；旧记录不会被当成新版本的事实。站内简介的翻译不会自动记为游戏内支持中文。DLC 分类只反映上游标签，未标记不代表确认不需要。

## 自动生成(勿手改)

按语言目录 `source/<lang>/`,由对应脚本带 `--lang` 生成:

| 文件 | 内容 | 何时重写 |
|---|---|---|
| `<lang>/pending.json` | 待翻译清单(增量) | 每次同步 |
| `<lang>/translations.json` | MOD 元数据译文缓存(en/zh/at) | 每次翻译 |
| `<lang>/readmes.json` | README 译文缓存(sha/zh/at) | README 内容变化时 |
| `<lang>/releases_cache.json` | 版本发布说明缓存 | 版本抓取时 |
| `<lang>/last_glossary.json` | 上次生效的术语表快照(变更检测用) | 每次成功翻译后 |

另有一组**人工策展**文件(每语言一份,勿由脚本生成;`build.py` 与站点只读取,缺失时按默认渲染):

| 文件 | 内容 |
|---|---|
| `<lang>/jams.json` | Jam 届次人工补充(名称覆盖、官方页链接、评语等) |
| `<lang>/jam_content.json` | Jam 页面届次介绍文案(规则与说明) |

参赛名单和名次只在 `en/jam_content.json` 维护：`members` 按模组 ID 列出作品，`results` 的每一项是一组同名次的模组 ID。中文和日文只维护本地化介绍，构建时合并官方名单；英文档案同时用作数据加载失败时的回退。

根目录共享(语言无关,由 CI 生成):

| 文件 | 内容 | 何时重写 |
|---|---|---|
| `official.json` | 官方数据库快照 | 每次同步 |
| `license_cache.json` | 各 mod 仓库许可扫描结果(`scripts/licenses.py` 查 GitHub API;`license_overrides.json` 人工裁决优先) | 每次同步(增量补新 mod);`workflow_dispatch` 勾选 `scan_licenses_full` 可全量重扫检测许可变更 |

## 多语言

- **目录代码与显示语言映射**: `zh_cn` ↔ 简体中文(默认)、`ja` ↔ 日本語。站点侧 zh_cn 数据在根 `data/`,其余语言在 `data/<lang>/`;ja 数据缺失/未翻译时回退官方英文原文,不空白。
- **新增语言**: ① 建 `source/<code>/` 目录,种子与 zh_cn 同构(空表即可;`pending.json` 不用手建,`sync.py --lang <code>` 自动生成;`jams.json`/`jam_content.json` 属人工策展,见上表,复制 zh_cn 后改);② 填该语言术语词典 `<code>/glossary.json`(空词典 = 全部交给 AI 直译);③ 译文映射表 `<code>/translations.json` 由流水线自动生成,人工精校走 `<code>/human_translations.json`;④ 代码侧登记 `scripts/build.py` 的 `LANGS`(现 `["zh_cn","ja","en"]`)与站点侧 `site/js/i18n.js`(词典、语言切换器选项与 `LANG_DIR` 映射)各一处——漏掉则 `dist` 不产出新语言目录或切换器不可选;⑤ 在 CI 的 workflow_dispatch 选该 `lang` 试跑验证。
- **ja 术语取证要求**: 日本語术语词典必须**人工从游戏官方日文版逐条取证后填充**,官方日文译名常与字面翻译不同,勿凭 AI/机翻猜测(如 Nomai → ノマイ)。取证辅助: `python scripts/ja_glossary_todo.py` 依据 zh_cn 术语表生成 `source/ja/glossary_todo.md` 清单并标记已填进度,填完重跑刷新。

## 许可说明

- `DATA-LICENSE` — 数据产物(MIT, 上游同为 MIT)
- `GLOSSARY-LICENSE` — 术语表(事实性对照, 无独立版权主张)

## 相关链接

- 全流程说明与玩家用法: 仓库根目录 [README](../README.md)
- 本地调试命令(默认 zh_cn;其它语言加 `--lang <code>`): `python scripts/sync.py` → `translate.py` → `readmes.py` → `build.py`,示例:
  `python scripts/sync.py --lang ja && python scripts/translate.py --lang ja --limit 20`
