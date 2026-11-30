# EchoWatch

自部署的媒体与品牌监测系统，面向公关、风控和产品团队；同时提供给 AI agent 调用的程序接口（MCP）。

| | |
|---|---|
| 状态 | v1.0.0：首个公开发行版。已在真实数据上端到端验证；CI 覆盖 lint、类型检查、测试（Python 3.11–3.13）、Docker 构建、密钥扫描、CodeQL 和对比度门禁 |
| 部署 | 自部署：Docker 或 Python 3.11+，数据在一个 SQLite 文件里，不需要任何外部账号 |
| 在线演示 | [demo.vertciti.com](https://demo.vertciti.com)：可动手的沙盒，免登录；你的改动只有自己看得到，闲置后自动清空 |
| 接口 | Web 仪表盘 · 命令行 · JSON API（v1，Bearer 令牌）· MCP 服务 |
| 许可证 | MIT（[LICENSE](LICENSE)）· 第三方声明见 [NOTICE](NOTICE) |
| 语言 | [English](README.md) · 简体中文；仪表盘双语 |
| 联系 | 安全漏洞：[SECURITY.md](SECURITY.md) · 产品：[vertciti.com](https://vertciti.com) |

![EchoWatch 沙盒（demo.vertciti.com）：态势页、新手引导和沙盒提示条](https://vertciti.com/assets/site/screens/echowatch-sandbox.86a2fee9.png)

## 概览

EchoWatch 从 15 个无需 API key 的公开来源采集你设定的品牌和话题的提及，数据存在你自己机器上的一个 SQLite
文件里。打开页面先看到的是一个**判定**：平稳、关注、升温、告急，或者"数据不足"，而不是一张需要自己解读的图。
每个判定都能逐项追溯到它依据的输入。

- **结论先行，证据随后。** 每一页都先给判定，再解释原因。
- **数字有口径。** 每个数字都标明实测、估算或待接；未知显示为"—"，绝不显示成 0。证据质量和事态严重度分开打分。
- **可审计。** 每次判定附带一张可复现的回执（输入和阈值的 SHA-256 摘要）。
- **可供 agent 调用。** 7 个 MCP 工具覆盖检索、趋势、事件、简报、判定和处置收件箱，agent 不只能读，还能处置。

快速入口：[快速开始](#快速开始) · [能力一览](#能力一览) · [文档](docs/README.md) · [MCP](docs/mcp.md) · [更新日志](CHANGELOG.md)

## 能力一览

| 环节 | 能力 |
|---|---|
| **采集** | 15 个来源，都不需要 API key：Hacker News、Google News、GDELT、Reddit、Bluesky、Mastodon、Lemmy、Stack Overflow、arXiv、GitHub、RSS/Atom 等。新增 RSS、JSON API 或 HTML 列表类来源只需写一个 TOML 文件。内置自动调度，每个来源可单独开关，采集有记录，可导入其他工具导出的 CSV，并公开声明看不到的平台（盲区）。 |
| **存储** | 单个 SQLite 文件。入库按内容哈希去重（另有作者重复检查），相似度用于故事聚类；重复采集不会重复入库。支持 FTS5 全文检索。 |
| **理解** | 态势判定，附证据质量和距下一级别的差距；故事聚类；基于基线的突增检测，基线会排除新接入的来源；情感分析以词典为基线，可接入 LLM，并始终标注用的是哪一种；来源 × 情感交叉分析。 |
| **处置** | 处置收件箱（状态、标签、备注、批量操作）、全局静音、时间线标注、CSV 导出。 |
| **值守** | 用结构化查询构建器定义订阅：任一命中、必须包含、排除词、来源，并可实时预览近 7 天的命中结果。支持多订阅之间的声量份额对比。 |
| **治理** | 可选登录、操作审计（区分仪表盘 / CLI / agent）、数据保留策略、一键备份、安全响应头、CSRF 防护。 |
| **预警** | 预警级别直接取自态势判定。同级别 12 小时内合并，升级时立即推送。支持免打扰时段、周末静音、JSON 或 Slack webhook。日志里也会记下某次为什么没有推送。 |
| **AI 可见度** | 每天快照 LLM 对你的描述，一次可以问多个模型；记录你在它推荐的替代品里排第几，统计各品牌的 AI 推荐份额，并计算"认知差"：模型的说法和真实舆论之间的差距。 |
| **交付** | Web 仪表盘（中英双语、亮暗主题、适配手机、可打印成一页纸）、定期简报（Markdown 和带 SVG 图表的 HTML）、JSON API、MCP 服务。 |

## 快速开始

```bash
# Docker（仪表盘在 http://localhost:8321）
docker compose up -d
docker compose run --rm cli fetch --source hn --keyword "你的品牌"

# 或从源码安装（Python 3.11+）
git clone https://github.com/HUIIIM/echowatch && cd echowatch
pip install -e ".[web,mcp]"
echowatch fetch --source hn --keyword "your brand"
echowatch subs add --name "你的品牌" --any "your brand, yourbrand.com"
echowatch serve            # http://127.0.0.1:8321（默认中文，?lang=en 切英文）
```

下一步可以看：[上手指南](docs/zh/getting-started.md) · [用户手册](docs/zh/user-guide.md) ·
[运维](docs/operations.md)（定时任务、备份、升级）。

## Agent 接口（MCP）

```json
{ "mcpServers": { "echowatch": { "command": "echowatch-mcp" } } }
```

| 工具 | 作用 |
|---|---|
| `situation` | 给出某个订阅或关键词的判定，附理由、证据质量、距下一级的差距、主要故事和回执 |
| `search_mentions` | 对已存的提及做全文检索，结果带 `item_key` |
| `sentiment_trend` | 每日提及数和平均情感，并标注用的是哪种情感分析通道 |
| `hot_events` | 列出声量突增的日子 |
| `generate_brief` | 生成可以直接阅读的 Markdown 简报 |
| `list_subscriptions` | 列出运营者定义的结构化订阅 |
| `triage_mention` | 设置某条提及的处置状态、标签和备注 |

另有 5 个现成的提示词：日报、预警响应、竞品对标、周报、处置收件箱。远程 agent 可以通过带 token 认证的 HTTP 方式接入（`echowatch-mcp --http`）。完整参考：[docs/mcp.md](docs/mcp.md)。

## 文档

| | |
|---|---|
| [上手指南](docs/zh/getting-started.md) | 安装、第一次采集、第一个订阅、第一条预警 |
| [用户手册](docs/zh/user-guide.md) · [English](docs/user-guide.md) | 仪表盘逐页说明 |
| [概念与口径](docs/concepts.md) | 判定、证据质量、口径、基线、回执等术语 |
| [配置](docs/configuration.md) | 环境变量、数据库、LLM 通道、来源配置 |
| [CLI](docs/cli.md) · [MCP](docs/mcp.md) · [HTTP API](docs/http-api.md) | 各接口参考 |
| [架构](docs/architecture.md) | 模块划分、数据流、存储结构 |
| [运维](docs/operations.md) | 部署、调度、备份、升级、监控 |
| [常见问题](docs/faq.md) | |
| [市场调查](docs/research/market-analysis-2026-10-22.md) | 市场规模、价格分层、竞品，以及 EchoWatch 的优势在哪 |
| [设计说明](docs/design/design-dna-and-enterprise-gap-2026-10-21.md) | 设计 DNA、企业级缺口分析、原创设计 |

## 状态与边界

当前版本 `v1.0.0`，首个公开发行版（MIT 许可）。已在真实数据上端到端验证，有完整的自动化测试。CI 会跑代码检查、Python 3.11–3.13 三个版本的测试、Docker 镜像构建、密钥扫描和 CodeQL 扫描。LLM 通道已经通过一次手动触发的 CI 实测验证（[证据](docs/evidence/llm-live-proof-2026-10-14.md)）。没有配置 key 时，分析会退回词典基线，页面上会标明。

已知限制：
- 全文检索基于 SQLite FTS5，默认分词器只适合以空格分词的语言。要接中文来源，得先换专门的分词器。
- 已支持多用户：邮箱加密码登录，分只读、编辑、管理员三种角色；还没有内置单点登录（SSO），需要时请放在 SSO 代理后面（见 [安全](SECURITY.md)）。
- X、Instagram、TikTok、LinkedIn 没有免费的搜索 API，在盲区声明里列明。需要这些平台的数据时，可以导入它们的官方导出 CSV。
- Docker 镜像在 CI 里每次变更都会构建；打版本 tag 时才发布到 GHCR（目前还没有打过 tag，请用 `docker compose build` 本地构建）。

## 安全与贡献

安全控制：可选登录，角色分查看 / 编辑 / 管理员；仪表盘、命令行和 agent 的操作都写入审计日志；有数据保留策略、CSRF 防护和安全响应头。存下来的数据只在部署主机上；对外流量只有向你启用的来源发出的采集请求，以及你配置的 LLM 通道或 webhook。安全漏洞请私下报告，见 [SECURITY.md](SECURITY.md)。

欢迎提 Issue 和 PR，提交前请先读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全漏洞请私下报告，见 [SECURITY.md](SECURITY.md)。本项目遵守 [行为准则](CODE_OF_CONDUCT.md)。

## 许可

MIT 许可，见 [LICENSE](LICENSE)。第三方声明见 [NOTICE](NOTICE)。

---

由 vertciti 构建 —— N=1 个人 AI 基础设施。
