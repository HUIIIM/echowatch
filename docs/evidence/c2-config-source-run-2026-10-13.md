# C2 配置式采集器定义 — 零代码加源实证（2026-10-13）

CEO 裁决：Spider-flow 拖拽编排 UI 不做，改以**配置式采集器定义**等价实现——
用户不写代码、只写一份 TOML 配置即可新增采集源。本文件是该等价实现的实证记录。

## 交付物

- 格式定稿：`configs/README.md`（字段表、[fields] 取值路径语义、校验错误清单）
- 加载器：`listen_mvp/collectors/from_config.py`（tomllib 零新依赖；校验 →
  `ConfigError` 精确报错；三种类型 rss / json_api / html_list 均真实可跑）
- 模板库：`configs/templates/rss.toml`、`json_api.toml`（HN Algolia 形态）、
  `gdelt.toml`（GDELT DOC API 形态）
- CLI 集成：`fetch --source <name>` 先查代码源、再查 configs/ 目录；
  新增 `sources` 子命令列出代码源＋配置源（含 type/cadence/文件路径）

## 零代码加源实证

只新增一份配置文件 `configs/techcrunch.toml`（TechCrunch 公开 RSS，
WordPress 形态），**未写任何 Python**，经 CLI 走完抓取→去重→入库→回读：

| 步骤 | 命令 | 结果 |
|---|---|---|
| 源发现 | `python -m listen_mvp.cli sources` | `hn kind=code` 与 `techcrunch kind=config type=rss cadence_minutes=60` 并存 |
| 抓取 1 | `fetch --source techcrunch --keyword "AI"` | fetched=7 after_dedupe=7 inserted=7 skipped_dup=0 db_total=57 |
| 抓取 2（幂等） | 同上 | fetched=7 inserted=0 **skipped_dup=7** db_total=57 |
| 回读 | `list --source techcrunch --limit 5` | 7 条中前 5 条正常回读（见下方样本） |

过滤口径：feed 当前共 20 条；URL 无 `{keyword}` 占位符，按规格走客户端
整词匹配（title+text，大小写不敏感），关键词 "AI" 命中 7 条。
db_total=57 = 原 HN 实证 50 条 + 本次 7 条，两源同库共存。

入库样本（作者与发布时间均从 feed 的 dc:creator / pubDate 正确解析）：

1. "Cerebras CEO says we're nearing a future where everyone has a personal AI
   assistant at home" — Sarah Perez, 2026-10-13 23:05:34 UTC,
   https://techcrunch.com/2026/10/13/cerebras-ceo-says-were-nearing-a-future-where-everyone-has-a-personal-ai-assistant-at-home/
2. "Cerebras CEO pushes back on AI doomsday warnings" — Sarah Perez,
   2026-10-13 22:36:59 UTC,
   https://techcrunch.com/2026/10/13/cerebras-ceo-pushes-back-on-ai-doomsday-warnings/
3. "Flox Intelligence is building AI to keep wildlife away from trains,
   airports, and roads" — Ram Iyer, 2026-10-13 18:30:00 UTC,
   https://techcrunch.com/2026/10/13/flox-intelligence-is-building-ai-to-keep-wildlife-away-from-trains-airports-and-roads/

## 测试

`tests/test_config_loader.py`（本机无 pytest，用文件内 runner 直跑）：**8/8 通过**

- 合法 rss 配置加载（含 [fields] 默认补齐）
- 合法 json_api 配置加载并实例化为 BaseCollector
- 模板库 3 个模板全部通过校验
- 坏配置 1 — 缺必填字段（url_template / name）：报 `missing required field '...'`
- 坏配置 2 — 未知 type：报 `unknown type 'xml' (expected one of: ...)`
- 坏配置 3 — 坏 url_template（不支持的占位符 `{query}` / 无 scheme）：
  分别报 `unsupported placeholder` 与 `does not produce a valid http(s) URL`
- 两个文件同名：报 `duplicate source name`
- 时间解析五格式（epoch 秒/毫秒、ISO 8601、RFC 822、GDELT `%Y%m%dT%H%M%SZ`）全过

全部新/改文件（from_config.py、cli.py、collectors/__init__.py、
test_config_loader.py）已逐个 `ast.parse` 校验通过。

## 如实标注

- html_list 为骨架级实现（抓 `<a>` 链接、标题=锚文本、上限 100 条），
  够对位"指向索引页收集链接"，逐站抽取规则仍属代码采集器职责。
- 模板库中的 gdelt.toml 只通过了加载校验，本次未实际调用 GDELT API 跑数
  （实证源选的是 TechCrunch RSS）；json_api 的真实跑数已由 HN 代码源在
  第一轮证明同形态可用，配置版 json_api 待后续轮次单独跑一次实证。
- 出网走环境代理（http_proxy/https_proxy，urllib 自动识别），本次未改代理配置。
