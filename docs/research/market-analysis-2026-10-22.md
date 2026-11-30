# EchoWatch 市场调查与优势最大化（2026-10-22）

- 范围：舆情监听 / 媒体监测 / 社交聆听全品类，加上两条新赛道：AI 答案可见度（GEO）和 agent / MCP 生态。
- 方法：公开网页检索（第三方测评、厂商帮助页、价格追踪站）；直接竞品逐个读一手材料（GitHub 仓库 README）；本机实跑验证。
- 标注规则：[公开资料] 表示第三方或厂商公开页，数字以厂商官网为准；[实证] 表示亲见代码或实跑；[推断] 表示判断。价格和融资数字在不同来源之间有出入，本文给区间，不给单点。

---

## 0. 结论（先看这里）

1. **赛道够大，结构已经分层。** 舆情监听市场 2026 年约 109–121 亿美元，年复合增长 11–17% [公开资料]。价格分三层：
   - 入门 SaaS：每月 29–599 美元
   - 中端：每月 800–5,000 美元
   - 企业：每年 2.5–5 万美元起，只报价
   
   开源自部署是空白最多的一层：能用的只有意大利个人项目 Radar（AGPL，2026 年发布）和中文的思通舆情（GPL-3）。
2. **两条新浪潮都和 EchoWatch 的定位正面契合。**
   - **MCP / agent 化**：Brand24、Meltwater、Hootsuite（Talkwalker）、Octolens 都在 2025–2026 年给自家数据接上了 MCP [公开资料]。但它们全是只读、托管、按席位收费。
   - **AI 答案可见度（GEO）**：Profound 2026 年 2 月估值约 10 亿美元，Peec AI 10 个月年经常性收入超过 400 万美元 [公开资料]。这是增长最快的子赛道，而且没有开源选项。
3. **EchoWatch 的真实优势**（这些都是"别人结构性做不到"的，不是"功能多"）：
   - 可以本地自部署、MIT 许可
   - 不配任何 key 也能完整运行
   - agent 可写的 MCP
   - 判定可审计（回执）
   - GEO 和舆情在同一个库里，可以算出"认知差"
4. **真实劣势：** 数据覆盖面。X、Instagram、TikTok、LinkedIn 都没有免费的读取 API。X 从 2026-02 起按读取量付费 [公开资料]，Reddit 商用需要签合同。这一点任何开源产品都一样，商业产品靠授权数据网络补上。我们的对策是：如实声明盲区，支持导入官方导出的 CSV，并补齐所有免费、可检索的来源。
5. **已经据此落地的最大化动作**（见 §6）：
   - 新增 6 个免 key 来源，全部用配置文件实现
   - 新增数据源页、内置自动调度、CSV 导入
   - 可选登录、操作审计、保留策略
   - MCP 支持 HTTP 传输（带 token 认证），并内置提示词库
   - AI 答案支持多模型，新增 AI 推荐份额
   - 盲区声明
   
   定位从"开源舆情工具"升级为：**能自部署、证据级可审计、agent 原生的舆情加 AI 可见度平台。**

---

## 1. 市场规模

| 机构 | 2026 年规模 | 增速 |
|---|---|---|
| Mordor Intelligence | 109.1 亿美元（2031 年 205.1 亿） | CAGR 11.2% |
| The Business Research Company | 121.5 亿美元（2030 年 226.1 亿） | CAGR 16.8–17.1% |
| Coherent Market Insights | 119.1 亿美元（2033 年 296.3 亿） | CAGR 13.9% |
| Grand View Research（Brand24 引用） | 2030 年 202 亿美元 | CAGR 14.3% |

[公开资料：Mordor via Barchart、GII 摘要、Brand24 统计页]。各家对"市场"的口径不同，有的按"社交媒体分析"统计。结论只取"百亿美元级、两位数增长"，不取单点。

## 2. 价格分层与买家痛点

| 层 | 代表 | 价格（第三方汇总） |
|---|---|---|
| 入门自助 | Awario、Mention、Brand24、Octolens | Awario 每月 29–399 美元；Brand24 每月 149–1,499 美元（年付约 199 起）；Octolens 每月 159 / 499 美元 |
| 中端 | Brandwatch、YouScan | Brandwatch 每月约 800 到 5,000 美元以上 |
| 企业 | Meltwater、Talkwalker（Lumen）、Sprinklr | Meltwater 每年约 2.5 万美元起；Vendr 统计的中位合同：Brandwatch 约 5 万、Meltwater 约 2.6 万、Talkwalker 约 1.3 万美元/年 |

[公开资料：Octolens 对比、AuthorityTech、eClincher、TrustRadius、Syncly 价格基准]。

从公开评价里归纳出的痛点 [公开资料 + 推断]：
- 价格高，而且企业版只给报价
- 噪音多、相关性差（Brand24 的 2026 年指南把"降噪"列为基本要素）
- 数字口径不透明
- 数据锁在别人平台上
- 社区里有 "AVE 等虚荣指标" 的批评

EchoWatch 对这些痛点逐一有答案：免费自部署；排除词加命中预览加静音来降噪；三色口径加回执保证口径透明；单个 SQLite 文件、可备份，数据在自己手里；不提供 AVE。

## 3. 竞品地图

### 3.1 商业套件（数据网络是护城河）

| 竞品 | 核心护城河 | MCP | GEO |
|---|---|---|---|
| Meltwater | 授权媒体与社交数据、Mira 助手 | 有，付费附加 [公开资料] | GenAI Lens [公开资料] |
| Brandwatch（Cision） | 消费者洞察、历史数据 | — | — |
| Talkwalker → Lumen（Hootsuite） | 全球社交、图像识别 | 有，2026 年起 Hootsuite 全面接 MCP [公开资料] | LLM 品牌追踪 [公开资料] |
| Brand24 | 性价比 | 有（mcp.brand24.com，OAuth；也上架了 ChatGPT App Store）[公开资料] | AI Visibility 附加项（2026 Q2）[公开资料] |
| Octolens | 面向开发者和开发者关系团队的监听 | 有，各套餐都含 [公开资料] | — |

### 3.2 开源 / 自部署（直接竞品）

| 项目 | 许可 | 技术栈 | 来源数 | MCP | 差异 |
|---|---|---|---|---|---|
| **Radar**（Scognamiglio1969/radar-intelligence）[实证：已读 README] | AGPL-3.0 | Next.js 16、Postgres / PGlite | 25 个连接器（15 个免费） | 有，HTTP，11 个只读工具加提示词库，需要 token | AI 查询构建器、多用户登录、PDF/PPT/Word/Excel 导出、维基编辑监控、评论、体育、EMV、欧盟 AI 法案披露。**没有** GEO，**没有**可写 MCP，**没有**判定回执 |
| 思通舆情（yuqing）[公开资料] | GPL-3.0 | Java | 中文源为主 | — | 面向中文政企，各模块的开源进度不一 |
| Socioboard 等 | GPL | — | — | — | 偏发布管理，不做监听 |

**判断**：Radar 是功能最全的开源对手，但两点决定了它进不了很多企业：AGPL 许可（企业法务通常禁止把 AGPL 代码嵌入或改造后内部分发），以及"AI 驱动一切"（需要 key、有花费）。EchoWatch 的 MIT 许可、零 key 运行、Python 单进程、可写 MCP、回执和 GEO 正好在它的盲区。

### 3.3 GEO / AI 可见度（新赛道）

| 工具 | 融资 | 价格（第三方） |
|---|---|---|
| Profound | 约 10 亿美元估值（2026-02 C 轮）[公开资料] | 入门 99 美元（只覆盖 ChatGPT）；399 美元（3 个引擎）；企业每月 2,000–5,000 美元以上 |
| Peec AI | 约 2,900 万美元，10 个月 ARR 超过 400 万美元 [公开资料] | 约每月 85 / 205 / 425 欧元 |
| Otterly | 自筹或未披露 | 每月 29 美元起 |

GEO 工具普遍不做舆情；舆情工具刚开始以附加项的形式补 GEO。**同一个库里同时有"人们怎么说"和"模型怎么说"，并能算出两者差距的产品，目前没找到。** 这是 EchoWatch 的"认知差"。

## 4. 数据接入现实（所有开源产品共同的天花板）

| 平台 | 2026 年状况 [公开资料] |
|---|---|
| X / Twitter | 2026-02 改为按量付费，每读一条约 0.005 美元，免费层取消；企业版每月约 4.2 万美元以上 |
| Reddit | 非商用免费（每分钟 100 次查询）；商用需要合同（说法不一：每年 1.2 万美元起，或每月 1.2 万美元），而且常被拒 |
| YouTube | 免费，但每天 1 万配额单位，一次搜索消耗 100 单位 |
| Instagram、TikTok、LinkedIn | 没有公开的帖子搜索 API |

对策（已落地）：
- 补齐全部免费、可检索的来源：新增 Google News、Mastodon、Lemmy、Stack Overflow、arXiv、GitHub Issues，合计 15 个来源
- 盲区声明页如实写出看不到的平台
- 付费平台通过导入官方导出的 CSV 接入

## 5. SWOT

| | |
|---|---|
| **优势 S** | MIT；本地优先、单个 SQLite 文件、零依赖核心；不配 key 也能完整运行；MCP 可写（处置），而且 stdio 和 HTTP 都支持；判定回执、三色口径和"未知印 —"构成的可审计性；舆情和 GEO 同库，并有认知差；结论先行的仪表盘；cron 友好的 CLI；中英双语 |
| **劣势 W** | 来源覆盖受制于免费 API；没有图像、音视频；情感默认用词典（精度有限，LLM 可选）；单实例 SQLite（单团队规模）；中文全文检索的分词器缺失；品牌知名度为零 |
| **机会 O** | agent / MCP 成为标准接口，企业需要"自己的数据加自己的 agent"；GEO 爆发而且没有开源选项；监管和数据主权（欧盟 AI 法案、数据驻留）推动自部署；入门 SaaS 涨价、X / Reddit API 收紧，推动开发者转向自托管 |
| **威胁 T** | 商业套件都在补 MCP 和 GEO（Brand24、Meltwater、Hootsuite）；Radar 功能多、迭代快；平台 API 进一步收紧；大模型厂商可能自带品牌监测 |

## 6. 优势最大化：已经落地的动作（本轮）

| 动作 | 对应 | 状态 |
|---|---|---|
| 新增 6 个免 key 来源（Google News、Mastodon、Lemmy、Stack Overflow、arXiv、GitHub Issues），全部用一个 TOML 文件实现、零代码 | 补齐覆盖劣势，展示"一个文件加一个来源" | ✅ 其中 5 个实跑采到真实数据 [实证]；GitHub Issues 被沙箱代理拦截，标注为"未实测" |
| 数据源页：开关、立即采集、内置自动调度、采集记录、盲区声明 | 和 Radar / SaaS 对齐，同时把诚实做成可见的设计 | ✅ |
| CSV 导入（自动识别 Brandwatch、Meltwater、Talkwalker、Brand24 等的列名） | 付费平台盲区的出口，也方便从 SaaS 迁移过来 | ✅ |
| 可选登录（`ECHOWATCH_PASSWORD`）、安全响应头、操作审计（区分仪表盘、CLI、MCP）、保留策略、一键备份 | 企业采购的基础门槛 | ✅ |
| MCP 支持 HTTP 传输（带 token 认证）、5 个内置提示词 | 让 Copilot Studio 和远程 agent 能接入；和 Radar 对齐，同时保留"可写"这个超越点 | ✅ 用官方客户端端到端实测 [实证] |
| AI 答案支持多模型（`--models`，可经 OpenRouter 等路由覆盖多个引擎）、AI 推荐份额 | 用开源方式把 GEO 做透：Profound 3 个引擎每月 399 美元 | ✅ |
| 预警推送里带 `next_calls`，agent 收到即可接着调用 | agent 原生 | ✅（v2.1） |

## 7. 定位与上市建议

- **一句话定位**："能自部署的舆情加 AI 可见度平台：证据可审计，你的 agent 能读也能处置。"（Self-hosted listening + AI-answer visibility. Auditable. Your agent can read it and act on it.）
- **首批用户**：重视数据主权的中小团队；开发者关系 / 开源项目团队（来源已覆盖 HN、Stack Overflow、GitHub、arXiv、Lemmy）；已经在用 Claude / Cursor / Copilot 的 AI 原生团队；需要私有部署的咨询公司和公关代理商。
- **渠道**：MCP 目录收录（mcpservers.org、MCP 官方注册表）；awesome-selfhosted；Hacker News 的 Show HN；在 Product Hunt 上做"开源 GEO 追踪器"切入。
- **许可**：保持 MIT，这是对 Radar（AGPL）的结构性优势。
- **商业化（可选）**：托管版、授权数据连接器（X 按量付费代理）、企业支持；核心保持 MIT。

## 8. 后续（下一轮，见 ROADMAP）

缺席告警（发布后零报道也报警）；导出 PDF / PPT（当前靠打印成 PDF）；多用户与角色；中文分词器；授权源连接器（X 按量付费、YouTube key）；方面级情感；评论平台（App Store、Google Places）；维基编辑监控（Radar 已有，成本低）。

---

### 来源

- 市场规模：[Barchart / Mordor](https://www.barchart.com/story/news/1011852/social-media-listening-market-to-reach-usd-20-51-billion-by-2031-as-predictive-insights-and-privacy-first-strategies-drive-growth) · [GII / TBRC](https://www.gii.tw/report/tbrc1983385-social-media-listening-global-market-report.html) · [GII / Coherent](https://www.giiresearch.com/report/coh2054330-social-media-listening-market-by-application-by.html) · [Brand24 统计](https://brand24.com/blog/social-listening-statistics/)
- 价格：[AuthorityTech（Brand24）](https://authoritytech.io/blog/brand24-alternatives-2026) · [eClincher（Meltwater 替代）](https://www.eclincher.com/articles/meltwater-alternatives-cost-effective-social-listening-in-2026) · [TrustRadius](https://www.trustradius.com/compare-products/awario-vs-brand24-vs-resolver) · [Syncly 价格基准](https://syncly.app/blog/social-listening-pricing-benchmarks-2026-what-brands-actually-pay-by-tier) · [Octolens 对比](https://octolens.com/brandwatch-vs-meltwater-vs-talkwalker) · [Octolens 首页](https://octolens.com/)
- MCP：[Brand24 帮助页](https://help.brand24.com/en/articles/13011375-brand24-mcp) · [PricingSaaS Brand24 2026Q2](https://pricingsaas.com/companies/brand24/diffs/2026Q2) · [Manifold：监听类 MCP](https://www.manifoldmcp.com/blog/best-social-listening-mcp-servers) · [Sociality：社媒 MCP](https://sociality.io/blog/best-social-media-mcp-servers/)
- GEO：[Otterly 价格对比](https://otterly.ai/alternatives/pricing/) · [citeme：Peec vs Profound](https://www.citeme.io/ressources/peec-ai-vs-profound-ai-which-ai-visibility-tool-is-best-in-2026) · [Surmado](https://www.surmado.com/blog/best-ai-visibility-tools-2026)
- 开源：[Radar（Product Hunt）](https://www.producthunt.com/products/github-439) · Radar 仓库 README（已直接阅读）· [思通舆情](https://gitee.com/Snortrom/yuqing)
- 平台 API：[X API 价格](https://postproxy.dev/blog/x-api-pricing-2026) · [Open Terms Archive：X](https://opentermsarchive.org/en/memos/x-replaces-its-dollar200-entry-level-api-plan-with-a-pay-per-use-model/) · [Reddit API 价格](https://www.techloy.com/reddit-api-pricing-in-2026-complete-guide-for-developers-and-businesses/) · [YouTube API 配额](https://www.blotato.com/blog/youtube-api-pricing) · [Octolens：社媒 API](https://octolens.com/blog/best-social-media-apis)
- 行业领导者：[Agility PR / G2 2026 夏季](https://www.agilitypr.com/?p=108860) · [Meltwater：媒体监测工具](https://www.meltwater.com/en/blog/media-monitoring-tools)
