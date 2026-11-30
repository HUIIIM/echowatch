# 上手指南

[English](../getting-started.md) · 简体中文

从零开始，十分钟内跑起仪表盘，建好一个订阅和一条预警规则，并接上 agent。

## 1. 安装

**Docker**（服务器推荐）：

```bash
git clone https://github.com/HUIIIM/echowatch && cd echowatch
cp .env.example .env          # 可选：填 LLM key 等
docker compose up -d          # 仪表盘：http://localhost:8321
```

CLI 命令通过 `cli` 服务执行：`docker compose run --rm cli <命令>`。

**从源码**（Python 3.11+）：

```bash
git clone https://github.com/HUIIIM/echowatch && cd echowatch
python -m venv .venv && source .venv/bin/activate
pip install -e ".[web,mcp]"
echowatch version
```

可选依赖组：

| 组 | 用途 |
|---|---|
| `web` | 仪表盘 |
| `mcp` | agent 服务 |
| `render` | 渲染重度依赖 JS 的页面，需要本机装有 Chromium |
| `dev` | 测试与代码检查 |

## 2. 第一次采集

```bash
echowatch fetch --source hn --keyword "your brand"
echowatch fetch --source bluesky --keyword "your brand"
echowatch sources            # 列出全部可用来源（代码内置的和配置文件定义的）
echowatch stats
```

所有来源都不需要 API key。重复采集不会让同一条提及入库两次。

## 3. 定义你要盯的对象

```bash
echowatch subs add --name "Acme" --any "Acme, Acme AI, acme.com" --exclude "acme anvil"
echowatch subs add --name "Globex" --any "Globex"     # 竞品，用于声量份额对比
```

也可以在仪表盘的**订阅**页里建：保存前能先预览近 7 天的命中结果。

## 4. 打开仪表盘

```bash
echowatch serve              # http://127.0.0.1:8321（默认中文，?lang=en 切英文）
```

每一页的说明见[用户手册](user-guide.md)。建议从**态势**页开始看：先看判定，再看驱动它的故事，最后看 07 区里的具体规则。

## 5. 持续采集

在**数据源**页打开**自动采集**，选好间隔。`echowatch serve` 自带调度器，每一轮会：

1. 用每个订阅的关键词，采集所有已启用的来源；
2. 检查预警规则；
3. 按保留策略清理旧数据。

只要仪表盘在运行，就不需要另配 cron。如果想用 cron 或 systemd timer，或者不开仪表盘单独采集，见[运维 › 调度](../operations.md#scheduling)。

## 6. 设置预警

在**预警**页新建一条规则，填写范围、最低级别、推送地址和免打扰时段。推送地址可以是：

- 飞书、钉钉、企业微信或 Slack 机器人的 Webhook 地址；
- 任意 Webhook 地址；
- `mailto:你@example.com`（邮件）。

通道会按地址自动识别。保存后点规则旁的**发送测试**，确认消息能收到。

每次评估都会记在预警页的日志里，没有推送时也会写明原因。签名密钥、邮件服务器等细节见[配置 › 预警](../configuration.md#alerts)。

提示：先在**设置**页把显示时区改成北京时间（UTC+8），页面上的时间就都是本地时间了。

## 7. 接入 agent

```json
{ "mcpServers": { "echowatch": { "command": "echowatch-mcp" } } }
```

可以这样问 agent：*"Acme 今天的态势怎么样？是什么在驱动？"* 它会先调用 `situation`，再调用 `search_mentions`，还能用 `triage_mention` 把需要跟进的提及标为"待处理"。工具说明见 [MCP](../mcp.md)。

## 8. 可选：接入 LLM

设置 `ECHOWATCH_LLM_API_KEY` 即可接入 LLM。任何兼容 OpenAI 接口的服务都行，配置方法见[配置](../configuration.md)。接入后，简报和 MCP 会用 LLM 做情感分析，也可以采集 AI 答案快照：

```bash
echowatch ai-answers --scope "Acme"
```

不配 key 时，其余功能照常运行，情感分析走词典基线；AI 答案页则保持为空，绝不编造回答。
