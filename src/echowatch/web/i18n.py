"""Bilingual UI strings (zh default, ?lang=en).

vertciti brand principle 5 - bilingual native: both languages come
from the same schema. Templates write the Chinese string and wrap it in
t(); the English twin lives here. A missing English entry falls back to
the Chinese text rather than to an empty label (tests guard coverage).
"""

from __future__ import annotations

LANGS = ("zh", "en")

EN: dict[str, str] = {
    # hardening round: error pages, settings, story cap, filters
    "键盘快捷键": "Keyboard shortcuts", "快捷键一览": "Show keyboard shortcuts", "指令面板": "Command palette",
    "输入以筛选": "Type to filter", "关闭": "Close", "前往": "Go to", "按 ? 查看键盘快捷键": "Press ? for keyboard shortcuts",
    "哈希链完整": "Hash chain intact", "哈希链断裂于": "Hash chain broken at", "链头": "Chain head",
    "每天把它记到本机以外（echowatch audit head），整条链被改写也能发现。": "Record it somewhere off this machine daily (echowatch audit head) so a rewrite of the whole chain is detectable too.",
    "审计明细只对管理员显示。": "Audit entries are shown to admins only.",
    "失败次数过多，已暂时锁定 15 分钟。忘记密码请联系管理员重置。": "Too many failed attempts: sign-in is locked for 15 minutes. Forgot your password? Ask an admin to reset it.",
    "出错了": "Something went wrong", "找不到这个页面": "Page not found",
    "链接可能有误，或这一页已经不存在。": "The link may be wrong, or this page no longer exists.",
    "页面出错了": "This page hit an error",
    "服务器处理这个请求时出错；数据没有变化。": "The server failed while handling this request; nothing was changed.",
    "数据库暂时不可用": "Database unavailable",
    "本机数据库打不开或已损坏；页面上不会显示任何猜测的数字。": "The local database cannot be opened or is damaged; no number on this page is guessed.",
    "请求编号": "Request id", "报告问题时附上它，日志里能找到这次请求。": "Quote it when reporting a problem; the logs carry it.",
    "回到态势页": "Back to the situation page",
    "改角色": "Change role", "停用后此人的会话和令牌立即失效。确定？": "Disabling ends this person's sessions and tokens at once. Continue?",
    # shell
    "态势": "Situation", "提及": "Mentions", "事件": "Events", "简报": "Briefs", "设置": "Settings",
    "开源舆情监听 · 自部署": "Open-source listening · self-hosted",
    "搜索提及": "Search mentions", "搜索": "Search",
    "导出态势单": "Export one-pager",
    "数据更新": "Data updated", "MCP 7 工具": "MCP · 7 tools",
    "跳到正文": "Skip to content",
    "演示": "Demo",
    # customer-ops P0: channels, test send, paging, time zone, briefs, demo
    "上一页": "Previous", "下一页": "Next", "分页": "Pagination", "第": "showing",
    "打开": "Open", "下载": "Download",
    "发送测试": "Send test", "已签名": "signed", "已配置": "configured",
    "推送地址": "Destination", "按地址自动识别": "Detect from destination",
    "签名密钥（飞书 / 钉钉，可选）": "Signing secret (Feishu / DingTalk, optional)",
    "邮件通道需要先设置 ECHOWATCH_SMTP_HOST 等环境变量，见配置文档。":
        "Email needs ECHOWATCH_SMTP_HOST and related variables first; see Configuration.",
    "保存后点规则旁的「发送测试」，立刻确认通道是否打通。":
        "After saving, press “Send test” next to the rule to confirm the channel works.",
    "打开「数据源」页的自动采集后，每轮采集完都会自动检查预警，不需要另配 cron。":
        "With auto-collect on (Sources page), alerts are checked after every round; no cron needed.",
    "测试已送达": "Test delivered", "测试失败": "Test failed",
    "邮件预警": "Email alerts", "未配置（设置 ECHOWATCH_SMTP_HOST 等）": "not configured (set ECHOWATCH_SMTP_HOST etc.)",
    "接入 LLM：在 .env 或环境变量里设置 ECHOWATCH_LLM_API_KEY（任何兼容 OpenAI 接口的服务），重启后生效。密钥只放在服务器上，不经过页面。":
        "To add an LLM, set ECHOWATCH_LLM_API_KEY (any OpenAI-compatible service) in .env or the environment and restart. Keys stay on the server and never pass through the page.",
    "显示时区": "Display time zone",
    "只影响页面上的时间显示；数据一律按 UTC 存储，导出和接口也用 UTC。":
        "Affects how times are shown only; data is stored in UTC, and exports and APIs use UTC.",
    "北京 / 上海 UTC+8": "Beijing / Shanghai UTC+8", "香港 UTC+8": "Hong Kong UTC+8",
    "台北 UTC+8": "Taipei UTC+8", "新加坡 UTC+8": "Singapore UTC+8", "东京 UTC+9": "Tokyo UTC+9",
    "还没有简报。在上面选好关键词和时间窗，点「生成简报」即可；MCP generate_brief 和 CLI echowatch brief 生成的也会出现在这里。":
        "No briefs yet. Pick a keyword and window above and press “Generate brief”; briefs made with MCP generate_brief or the CLI appear here too.",
    "公开演示": "Public demo", "沙盒演示": "Sandbox demo",
    "重置": "Reset", "演示导览": "Demo tour", "试运行 30 天": "Replay 30 days", "试运行": "Replay", "不推送、不记录": "nothing sent, nothing logged",
    "过去": "Over the past", "天每小时检查一次（共": "days, checked hourly (", "次），这条规则会推送": "checks), this rule would have sent",
    "次": "", "另有": "another", "次因 12 小时内已推过同级而合并": "merged because the same level went out within 12 hours",
    "次落在免打扰时段只记录。": "fell in quiet hours and would only be recorded.",
    "每天最高级别": "Highest level per day",
    "色块是每天的最高判定：灰＝数据不足，白＝平稳，黄＝关注，橙＝升温，红＝告急。每次检查只用当时已经发布的提及，不会“事后诸葛”。": "Each block is the day's highest verdict: grey = too little data, white = calm, yellow = watch, orange = elevated, red = alert. Every check only sees mentions published by then - no hindsight.",
    "会推送的时间": "Would send at",
    "过去 30 天这条规则一次都不会推送。想更敏感，可以把最低级别调低。": "Over the past 30 days this rule would not have sent anything. Lower its minimum level to make it more sensitive.",
    "我的视图": "My views", "删除视图": "Delete view", "给当前筛选起个名字": "Name these filters",
    "视图名称": "View name", "保存为视图": "Save as view",
    "返回提及列表": "Back to mentions", "找不到这条提及": "Mention not found",
    "它可能已被保留策略清理，或链接有误。": "It may have been removed by the retention policy, or the link is wrong.",
    "打开原文": "Open the original", "全文": "Full text",
    "来源只提供了标题，没有正文。": "The source provided a headline only, no body text.",
    "情感判断": "Sentiment",
    "词典基线估算：标题计两次，下面是起作用的词；前两个词里有否定词（如 not、never）时方向反转。": "Lexicon baseline estimate: the headline counts twice; below are the words that moved it. A negator (not, never) within the two words before flips the direction.",
    "被否定": "negated", "没有命中情感词，所以记为中性。": "No sentiment words matched, so it counts as neutral.",
    "命中的订阅": "Matching subscriptions", "不属于任何订阅。": "Matches no subscription.",
    "处置": "Triage", "处理记录": "History", "还没有人处理过这条。": "Nobody has acted on this one yet.",
    "或者搜演示站已有的话题": "Or search a topic the demo already holds",
    "正在网上搜索，约 15 秒…": "Searching the web, about 15 seconds...", "去网上现场搜": "Search the web now for",
    "查 Hacker News、Bluesky、Google 新闻近 30 天的公开内容，约 10–20 秒。": "Looks through the last 30 days of Hacker News, Bluesky and Google News; about 10-20 seconds.",
    "本访客还可搜": "Searches left for this visitor:", "次。": "",
    "现场搜索次数已用完（每位访客 3 次，同一网络每小时最多 6 次）。想不限次数，请自托管。": "No live searches left (3 per visitor, at most 6 per network per hour). Self-host for unlimited searches.",
    "没有找到": "Nothing found for",
    "搜索只查已经采集到的公开讨论，不会现场上网去搜。": "search looks through conversation already collected; it does not search the web live.",
    "演示站采集的话题是": "The demo collects these topics", "换一个这些话题里的词试试。": "try a word from one of them.",
    "想监测自己的名字或品牌：自托管后在「订阅」里加上它并采集，就能看到关于它的公开讨论。演示站关闭了对外采集，所以搜不到新词。": "To watch your own name or brand, self-host, add it under Subscriptions and collect; public conversation about it then shows up. The demo has collection switched off, so new words find nothing.",
    "如何自托管": "How to self-host", "想监测这个词：先在": "To watch this word, add it on the", "里加上它，再到": "page, then on", "点「立即采集」。": "press Collect now.",
    "这份数据只有你看得到，随便改；闲置 6 小时后清除。": "This copy is yours alone - change anything; it is cleared after 6 idle hours.",
    "没找到想要的？": "Not what you were looking for?",
    "试试搜": "Try a search", "或用顶部搜索框": "or use the search box at the top",
    "如：Claude": "e.g. Claude", "第一次来？这样用": "First time here? Start like this",
    "搜一个词": "Search a word", "试试": "try",
    "或用页面顶部的搜索框。先查已采集的公开讨论；查不到的词，结果页上可以点「去网上现场搜」（每位访客 3 次）。": "or use the search box at the top. It first looks through collected conversation; for a word that is not there, the results page offers Search the web now (3 per visitor).",
    "看要不要紧": "See whether it matters",
    "本页的大字判定（平稳 / 关注 / 升温 / 告急）回答“现在要不要处理”，下面是推动它的事件和触发的规则。": "the big verdict on this page (calm / watch / rising / alert) answers \"do we need to act now?\"; below it are the stories driving it and the rules that fired.",
    "处置提及": "Triage mentions", "在": "on the",
    "页给每一条点“待处理 / 已处理 / 已忽略”，像处理收件箱一样。": "page, mark each one to do / done / ignored, like an inbox.",
    "建自己的订阅": "Add your own subscription",
    "页填一个品牌名和它的常见写法，判定和提及会按它筛选数据。新名字先在提及页「去网上现场搜」一次，就有数据了；自托管后会定时自动采集。": "page, enter a brand name and its usual spellings; verdicts and mentions then filter by it. For a new name, run Search the web now once on the mentions page to get data; a self-hosted install collects on a schedule.",
    "这里的改动只有你看得到；随时点顶部黄条里的「重置」回到初始数据。": "Your changes are visible only to you; press Reset in the yellow bar at the top to start over at any time.",
    "演示数据快照（不显示服务器路径）": "demo data snapshot (server path not shown)", "只读，作者已匿名，数据为真实公开讨论": "read-only, authors pseudonymized, real public conversation",
    "自部署监测你的品牌": "Self-host it for your brand",
    # accounts: people, roles, API tokens
    "API 令牌": "API tokens", "成员与权限": "People & roles", "个账号": "accounts", "还没有账号": "No accounts yet",
    "三种角色：只读（查看与导出）、编辑（可改订阅、处置、规则、数据源）、管理员（另可管理成员、下载整库备份、清理数据）。":
        "Three roles: viewer (read and export), editor (change subscriptions, triage, rules, sources), admin (also manage people, download full backups, purge data).",
    "令牌只存哈希，丢了只能吊销重建；读写令牌的权限不会超过你自己的角色。":
        "Only a hash of each token is stored: a lost token can only be revoked and replaced. A write token never exceeds your own role.",
    "令牌属于具体的人：先在上面添加账号并用它登录，再来创建。":
        "Tokens belong to a person: add an account above and sign in with it first.",
    "共享密码": "Shared password", "创建令牌": "Create token", "初始密码（至少 10 位）": "Initial password (10+ characters)",
    "前缀": "Prefix", "只读": "Viewer", "管理员": "Admin", "读写": "Read & write", "吊销": "Revoke", "已吊销": "Revoked",
    "吊销后使用这个令牌的程序会立即失去访问。确定？": "Anything using this token loses access immediately. Revoke?",
    "姓名（可选）": "Name (optional)", "所有者": "Owner", "最近使用": "Last used", "最近登录": "Last sign-in",
    "新令牌只显示这一次，请立即复制保存：": "This token is shown only once. Copy it now:",
    "权限": "Scope", "正常": "Active", "添加": "Add", "添加成员": "Add a person", "角色": "Role", "退出": "Sign out",
    "邮箱": "Email", "邮箱或密码不正确。": "Wrong email or password.",
    "用你的账号登录；会话 12 小时有效。": "Sign in with your account; sessions last 12 hours.",
    "邮箱留空则使用共享密码（ECHOWATCH_PASSWORD）。": "Leave email empty to use the shared password (ECHOWATCH_PASSWORD).",
    "用法：请求头加 Authorization: Bearer <令牌>。接口文档见 /api/docs。":
        "Use it as the header Authorization: Bearer <token>. API reference: /api/docs.",
    "用途，如：值班 agent": "What uses it, e.g. on-call agent",
    "第一个账号自动成为管理员；创建后整个仪表盘开始要求登录。":
        "The first account is always an admin; once it exists, the whole dashboard requires sign-in.",
    "给脚本、agent 和集成用的个人令牌": "Personal tokens for scripts, agents and integrations",
    # API reference page
    "接口文档": "API reference", "认证": "Authentication", "个人 API 令牌": "Personal API tokens",
    "仪表盘能看到、能做的，脚本和 agent 都能通过 REST API 完成；数字与页面同一口径。":
        "Everything the dashboard shows and does is available to scripts and agents over REST, with the same numbers and calibers.",
    "在「设置 → API 令牌」创建令牌，然后放进请求头：": "Create a token under Settings → API tokens, then send it as a header:",
    "只读令牌只能调用 GET；读写令牌最多拥有其主人的角色。未开启账号的本机单用户安装无需令牌。":
        "Read tokens can only call GET; write tokens never exceed their owner's role. A local single-user install without accounts needs no token.",
    "约定": "Conventions", "时间一律为 ISO-8601 UTC。": "Times are ISO-8601 UTC.",
    '列表返回 {"data": [...], "page", "per_page", "total"}；每页最多': 'Lists return {"data": [...], "page", "per_page", "total"}; at most',
    '错误返回 {"error": {"code", "message"}} 与 4xx 状态码。': 'Errors return {"error": {"code", "message"}} with a 4xx status.',
    '提及用 item key 寻址："<来源>:<外部 id>"。': 'Mentions are addressed by item key: "<source>:<external id>".',
    "端点": "Endpoints", "个端点": "endpoints", "方法": "Method", "路径": "Path", "说明": "Description",
    "最低角色": "Minimum role",
    # status legend (brand honesty material)
    "实测": "Measured", "估算": "Estimated", "待接": "Pending",
    "实测：存储里的精确计数": "Measured: exact counts from the local store",
    "估算：词典情感 / 启发式聚类": "Estimated: lexicon sentiment / heuristic clustering",
    "待接：尚未接入的口径，显示为 —": "Pending: not wired yet, shown as —",
    "口径图例": "Caliber legend",
    # overview
    "怎么看这页": "How to read this page",
    "先看判定": "verdict first", "再看驱动事件": "then the stories driving it",
    "最后看口径（Zone 7，阈值全公开）": "then the caliber (Zone 7, every threshold printed)",
    "范围": "Scope", "全部关键词": "All keywords", "时间窗": "Window",
    "态势判定": "Verdict",
    "平稳": "Calm", "关注": "Watch", "升温": "Elevated", "告急": "Alert", "数据不足": "Insufficient data",
    "证据质量": "Evidence quality",
    "证据质量分＝证据有多硬（样本、来源、基线、新鲜度），不是事态有多严重。判定和证据质量是两码事。":
        "Evidence quality = how hard the evidence is (sample, sources, baseline, freshness), not how severe things are. The verdict and the evidence score are two different things.",
    "高": "high", "中": "medium", "低": "low",
    "判定依据": "Why this verdict",
    "核心指标": "Key numbers",
    "提及量": "Mentions", "负面占比": "Negative share", "活跃故事": "Active stories", "来源覆盖": "Sources",
    "较上一窗口": "vs previous window", "上一窗口无数据": "previous window empty",
    "多来源聚合的故事簇": "multi-mention story clusters",
    "个来源有数据": "sources with data",
    "声量与情感走势": "Volume & sentiment",
    "每日提及": "Daily mentions", "每日平均情感（−1 到 +1，无提及的日子断线，不插值）":
        "Daily mean sentiment (−1 to +1; days without mentions break the line, never interpolated)",
    "情感分布": "Sentiment split", "正面": "Positive", "中性": "Neutral", "负面": "Negative",
    "驱动故事": "Stories driving it", "按提及数排序的多来源故事簇": "Story clusters ranked by mentions",
    "条提及": "mentions", "首发": "first seen",
    "本窗口内没有 2 条以上的故事簇。": "No story cluster with 2+ mentions in this window.",
    "故事簇只看本窗口最新的": "Stories are drawn from the newest",
    "条提及，页面才能及时打开；判定和计数仍用全部提及。": "mentions in this window so the page opens in time; the verdict and counts still use every mention.",
    "来源 × 情感": "Source × sentiment", "来源": "Source", "占比": "Share", "均值": "Mean",
    "数据健康": "Data health", "最近入库": "Last stored", "窗口内": "In window", "累计": "Total",
    "状态": "Status", "新鲜": "Fresh", "偏旧": "Stale", "停滞": "Stalled",
    "小时前": "h ago", "天前": "d ago", "刚刚": "just now",
    "口径与假设": "Caliber & assumptions",
    "判定规则": "Verdict rules", "条件": "Condition", "结果": "Result",
    "证据质量分构成": "Evidence-quality breakdown", "项": "Part", "得分": "Score",
    "q_sample": "Sample size (50+ mentions = full)", "q_spread": "Source spread (3+ sources = full)",
    "q_baseline": "Comparable baseline (share of mentions from sources with history)",
    "q_backend": "Sentiment backend (lexicon baseline)",
    "q_fresh": "Freshness (newest mention ≤6h = full)",
    "情感由词典基线估算：仪表盘不为每次刷新逐条调用 LLM；LLM 判定见简报与 MCP，并单独标注。":
        "Sentiment here is the lexicon baseline estimate: the dashboard never fans out one LLM call per mention per refresh. LLM-scored sentiment lives in briefs and MCP, labeled as such.",
    "筛选辅助工具，不构成公关或投资建议。每个数字都可回溯到本机存储；未知显示为 —，绝不印 0。":
        "A screening aid, not PR or investment advice. Every number traces back to the local store; unknown shows as —, never 0.",
    "当前版本": "Current version",
    # mentions
    "全部": "All", "全部来源": "All sources", "按时间": "Newest",
    "条结果": "results", "没有匹配的提及。": "No matching mentions.",
    "原文": "Source link", "情感分": "Score",
    "全文检索（FTS5）": "Full-text search (FTS5)",
    # events
    "突增日": "Spike days", "当日提及": "Mentions that day", "基线": "Baseline", "倍数": "Ratio",
    "按日声量突增（与简报、MCP hot_events 同一口径）": "Daily volume spikes (same caliber as the brief and the MCP hot_events tool)",
    "故事簇": "Story clusters", "暂无突增日。": "No spike days.",
    "跨度": "Span",
    # briefs
    "已生成简报": "Generated briefs", "文件": "File", "格式": "Format", "大小": "Size", "生成时间": "Generated",
    "还没有简报文件。用 MCP generate_brief 或 CLI 生成后放入": "No brief files yet. Generate one via MCP generate_brief or the CLI and place it in",
    "页面原样打印即一页纸态势单。": "Print this page as-is for a one-page situation sheet.",
    # settings
    "数据源": "Data sources", "采集计划": "Collection schedule", "间隔": "Interval", "分钟": "min",
    "启用": "Enabled", "是": "yes", "否": "no", "上次运行": "Last run",
    "分析通道": "Analysis backend", "LLM 已配置": "LLM configured", "未配置（词典基线）": "Not configured (lexicon baseline)",
    "MCP 接入": "MCP access", "预警规则": "Alert rules", "可用指标": "Known metrics",
    "规则在代码/配置中定义，尚未持久化。": "Rules are defined in code/config; none persisted yet.",
    "存储": "Storage", "数据库": "Database", "条目": "Items", "时间范围": "Published range",
    # v2.1: subscriptions, triage, alerts, compare, AI answers, receipts
    "对比": "Compare", "声量份额": "Share of voice", "谁在被讨论，讨论得怎么样": "Who is being discussed, and how",
    "每个订阅同一时间窗、同一口径并排：声量份额、负面占比、判定。":
        "Every subscription side by side, same window, same caliber: share of voice, negative share, verdict.",
    "条提及同时命中多个订阅，在每个订阅里各计一次。": "mentions match more than one subscription and count once in each.",
    "并排": "Side by side", "订阅": "Subscriptions", "份额": "Share", "走势": "Trend",
    "还没有订阅。先建 2 个以上订阅（你和竞品），这里自动并排。":
        "No subscriptions yet. Create two or more (you and a competitor) and they line up here automatically.",
    "新建订阅": "New subscription", "距离": "To reach ", "需要同时满足": "needs both",
    "再多": "", "条可比提及": "more comparable mentions", "和": "and", "或": "or",
    "条负面提及": "more negative mentions", "处置收件箱": "Triage inbox", "待处理": "To do",
    "判定回执": "Verdict receipt",
    "同样的提及、窗口和阈值，在任何机器上都得到同一个回执；判定事后无法被改。":
        "Same mentions, window and thresholds give the same receipt on any machine; a verdict cannot be edited after the fact.",
    "口径版本": "Caliber version", "已静音": "Muted", "条（设置中管理）": "mentions (manage in Settings)",
    "日期": "Date", "标注这一天（如：发布会）": "Annotate this day (e.g. launch event)", "标注": "Annotate",
    "AI 答案": "AI answers",
    "模型回答，非事实。单独存储，不计入提及量、突增或预警。":
        "Model answers, not facts. Stored separately; never counted in mentions, spikes or alerts.",
    "AI 答案可见度": "AI answer visibility", "模型怎么介绍你": "How models describe you",
    "用固定问题定期询问模型，存成按天的快照：措辞固定，今天和下个月可以直接对比。":
        "Fixed questions, asked on a schedule, stored as daily snapshots: fixed wording makes today comparable with next month.",
    "认知差": "Perception gap", "模型回答的平均情感": "Mean sentiment of model answers",
    "真实提及（30d）": "real mentions (30d)",
    "认知差＝模型说法减去人们的说法。为正：模型比舆论更正面；为负：模型在放大负面。":
        "Perception gap = what models say minus what people say. Positive: models are kinder than the conversation; negative: models amplify the criticism.",
    "这个范围还没有对应的订阅或近 30 天提及，认知差显示为 —。":
        "No matching subscription or no mentions in 30 days for this scope, so the gap shows as —.",
    "历次快照": "Snapshots", "替代品排名": "Rank among alternatives", "未出现": "not listed",
    "最新回答": "Latest answers", "提到本品牌": "Mentions the brand",
    "还没有快照。运行下面的命令采集第一份：": "No snapshots yet. Run this to take the first one:",
    "未配置 LLM key：设置 ECHOWATCH_LLM_API_KEY 后运行下面的命令。没有 key 时不会编造回答。":
        "No LLM key configured: set ECHOWATCH_LLM_API_KEY, then run the command below. Without a key nothing is made up.",
    "固定问题": "Fixed questions", "预警": "Alerts", "值守板": "Watch board",
    "预警级别就是态势判定（关注 < 升温 < 告急），与首页同一套阈值、同一个事实源。":
        "An alert level is the situation verdict (watch < elevated < alert): same thresholds and single source of truth as the home page.",
    "当前级别": "Current levels", "各范围 24 小时判定": "24h verdict per scope", "立即检查并推送": "Check and send now",
    "全部提及": "All mentions", "推送规则": "Routing rules", "条规则": "rules", "最低级别": "Minimum level",
    "通道": "Channel", "免打扰": "Quiet hours", "停用": "disabled", "仅站内": "In-app only", "周末静音": "Weekend mute",
    "删除": "Delete", "还没有规则：下面新建一条，判定达到级别时推送摘要。":
        "No rules yet: add one and a digest is sent when the verdict reaches its level.",
    "新建规则": "New rule", "免打扰开始（时）": "Quiet from (hour)", "结束（时）": "until (hour)",
    "UTC 偏移": "UTC offset", "保存规则": "Save rule",
    "同一规则 12 小时内同级或更低级别只推一次；免打扰时段内只记录不推送。推送内容是摘要：级别、判定依据、前三个驱动故事和链接。":
        "A rule sends a level at most once per 12h unless it escalates; inside quiet hours it records without sending. The message is a digest: level, reasons, top three stories with links.",
    "推送日志": "Delivery log", "每次评估的结果和原因": "Every evaluation, its outcome and why", "时间": "Time",
    "级别": "Level", "详情": "Detail", "还没有评估记录。": "No evaluations yet.",
    "适合放进 cron，每 15 分钟一次。": "cron-friendly: run every 15 minutes.",
    "显示前": "showing first", "处置状态": "Triage status", "收件箱": "Inbox", "情感": "Sentiment", "筛选": "Filter",
    "导出 CSV": "Export CSV", "批量": "Bulk", "选择": "Select", "标签与备注": "Tags & note",
    "标签，逗号分隔": "tags, comma separated", "标签": "Tags", "备注": "Note", "保存": "Save",
    "静音作者": "Mute author", "静音": "Mute", "条": "",
    "静音对所有页面、预警和导出同时生效，不只是隐藏一个视图。":
        "Mutes apply to every page, alert and export at once, not just one view.",
    "作者": "Author", "词": "Term", "取消静音": "Unmute", "类型": "Type", "如：giveaway": "e.g. giveaway",
    "时间线标注": "Timeline annotations",
    "在态势页走势图下方添加标注（如发布会、事故），图上会出现编号旗标。":
        "Add annotations under the trend chart on the Situation page (launches, outages); numbered flags appear on the chart.",
    "阈值或公式变化时递增，不同版本的判定回执不可比。":
        "Bumped whenever a threshold or formula changes; receipts from different versions are not comparable.",
    "查询构建器": "Query builder", "你在盯什么": "What you are watching",
    "每个订阅是一个结构化查询：任一命中词、必须同时包含、排除词、来源。保存前先看近 7 天命中预览。":
        "Each subscription is a structured query: any-of terms, must-have terms, exclusions, sources. Preview the last 7 days of hits before saving.",
    "已有订阅": "Subscriptions", "名称": "Name", "查询": "Query", "编辑": "Edit",
    "删除这个订阅和它的预警规则？": "Delete this subscription and its alert rules?",
    "还没有订阅：在右边建第一个（例如你的品牌名，再建一个竞品）。":
        "No subscriptions yet: create the first one on the right (your brand, then a competitor).",
    "编辑订阅": "Edit subscription", "任一命中（逗号分隔）": "Any of (comma separated)",
    "必须同时包含": "Must also contain", "可留空": "optional", "排除词": "Exclude",
    "来源（不选＝全部）": "Sources (none = all)", "预览命中": "Preview hits", "近 7 天命中预览": "Last 7 days preview",
    "条命中": "hits", "排除词拦下": "blocked by exclusions", "没有命中：放宽一下任一命中词？": "No hits: loosen the any-of terms?",
    "未处理": "New", "已处理": "Done", "已忽略": "Ignored", "已送达": "Delivered", "送达失败": "Failed",
    "免打扰中": "Held (quiet)", "已合并": "Deduped", "未达级别": "Below level",
    "它是什么": "What it is", "批评与风险": "Criticism & risks", "推荐替代品": "Recommended alternatives",
    # v2.2: sources, scheduling, import, login, backup, audit, onboarding
    "关键词": "Keyword", "生成简报": "Generate brief", "开始使用": "Get started", "三步跑起来": "Up and running in three steps",
    "建一个订阅": "Create a subscription", "你的品牌名和常见写法；再建一个竞品用于对比。":
        "Your brand name and the ways people write it; add a competitor to compare against.",
    "采集": "Collect", "在来源页点「立即采集」，或打开自动采集。":
        "Click “Collect now” on the Data sources page, or switch on auto-collect.",
    "设预警": "Set an alert", "判定达到级别时推送到 Slack 或 webhook。":
        "Get a Slack or webhook message when the verdict reaches a level.",
    "也可以把其他工具导出的 CSV 直接导入（来源页），或让 agent 通过 MCP 接入。":
        "You can also import CSV exports from other tools (Data sources page), or connect an agent over MCP.",
    "登录": "Sign in", "密码": "Password", "密码不正确。": "Wrong password.",
    "密码由 ECHOWATCH_PASSWORD 设置；会话 12 小时有效。": "The password is set by ECHOWATCH_PASSWORD; sessions last 12 hours.",
    "未开启登录：设置 ECHOWATCH_PASSWORD 后重启即可要求登录。":
        "Sign-in is off: set ECHOWATCH_PASSWORD and restart to require it.",
    "立即采集快照": "Take a snapshot now", "未配置 LLM key": "No LLM key configured",
    "从哪里听，多久听一次": "Where we listen, and how often",
    "开关每个来源、立即采集、设置自动采集；每次采集都有记录。看不到的平台在下面写明，不假装全网覆盖。":
        "Switch sources on or off, collect now, schedule collection; every run is logged. Platforms we cannot see are listed below - no pretending to cover the whole web.",
    "立即采集": "Collect now", "个检索词": "search terms", "个已启用来源": "enabled sources",
    "还没有订阅，没有可采集的检索词。": "No subscriptions yet, so there is nothing to search for.",
    "采集在后台进行，通常 1–3 分钟；刷新下方采集记录查看结果。":
        "Collection runs in the background, usually 1–3 minutes; refresh the run log below for results.",
    "上次采集": "Last run", "自动采集": "Auto-collect",
    "开启自动采集，并在每轮采集后检查预警": "Collect automatically and check alerts after every round",
    "间隔（分钟，5–1440）": "Interval (minutes, 5–1440)", "数据保留天数（留空＝永久）": "Keep mentions for (days; empty = forever)",
    "内置调度随 echowatch serve 运行；也可以继续用 cron 调 echowatch collect，两者走同一条路径。":
        "The built-in schedule runs inside echowatch serve; cron with echowatch collect keeps working - both use the same path.",
    "个来源": "sources", "失败": "failed", "已启用": "On", "已停用": "Off",
    "新增来源只需在 configs/ 放一个 TOML 文件（RSS / JSON API / HTML 列表），见 configs/README.md。":
        "Add a source with one TOML file in configs/ (RSS / JSON API / HTML list) - see configs/README.md.",
    "采集记录": "Run log", "最近": "Latest", "检索词": "Term", "新增": "New", "成功": "OK",
    "还没有采集记录。": "No runs yet.", "导入 CSV": "Import CSV",
    "从 Brandwatch、Meltwater、Talkwalker、Brand24 或表格导出的 CSV 直接导入：按列名自动识别标题、链接、正文、作者、时间、来源。重复导入不会重复入库。":
        "Import CSV exports from Brandwatch, Meltwater, Talkwalker, Brand24 or a spreadsheet: title, link, text, author, date and source columns are recognized by name. Re-importing adds nothing twice.",
    "或粘贴 CSV": "Or paste CSV", "来源名（CSV 无来源列时使用）": "Source name (when the CSV has no source column)",
    "导入": "Import", "盲区声明": "Blind spots", "我们看不到的地方": "What we cannot see",
    "平台": "Platform", "原因": "Why",
    "判定只覆盖上表之外、已启用的来源。需要这些平台时，可以导入它们的官方导出 CSV。":
        "Verdicts cover enabled sources only, never the platforms above. For those, import their official CSV exports.",
    "备份与保留": "Backup & retention", "数据在你手里": "Your data, in your hands",
    "下载数据库备份": "Download a database backup",
    "一份一致的在线快照：提及和全部工作区数据（订阅、处置、规则、日志、AI 答案）都在这一个文件里。":
        "A consistent online snapshot: mentions and all workspace data (subscriptions, triage, rules, logs, AI answers) in one file.",
    "永久删除早于这个天数的提及？": "Permanently delete mentions older than this many days?", "天数": "Days",
    "立即清理更早的提及": "Delete older mentions now",
    "自动保留天数在「来源」页设置；当前": "Automatic retention is set on the Data sources page; currently", "永久": "forever",
    "访问控制": "Access control", "已开启登录": "Sign-in required", "未开启登录": "Sign-in off", "退出登录": "Sign out",
    "设置 ECHOWATCH_PASSWORD 后重启即可要求登录；否则请只绑定本机地址或放在认证代理之后。":
        "Set ECHOWATCH_PASSWORD and restart to require sign-in; otherwise bind to localhost or put it behind an authenticating proxy.",
    "操作审计": "Audit log", "谁在什么时候改了什么": "Who changed what, and when", "操作者": "Actor", "操作": "Action",
    "还没有操作记录。": "No actions recorded yet.",
    "AI 推荐份额": "AI recommendation share", "买家问模型推荐谁时，谁被点名": "When buyers ask a model for options, who gets named",
    "被推荐": "Named", "平均排名": "Mean rank", "份最新的「推荐替代品」回答": "latest “recommended alternatives” answers",
    "模型回答，非事实。": "Model answers, not facts.",
    "还没有 AI 答案快照。在 AI 答案页为每个订阅采集一次，这里就会出现模型推荐份额。":
        "No AI answer snapshots yet. Take one per subscription on the AI answers page and the recommendation share appears here.",
    "操作者区分仪表盘、CLI、MCP（agent）；备注和导入内容不会写入审计。":
        "Actors are dashboard, CLI and MCP (agents); notes and imported content are never copied into the log.",
}

#: Reason templates for Zone 1, keyed by views.decide() message keys.
REASONS = {
    "zh": {
        "r_small_sample": "窗口内只有 {n} 条提及，少于 {min} 条，不足以下判定。",
        "r_new_sources": "{names} 为新接入来源（{n} 条），没有历史基线，不计入声量倍数。",
        "r_no_baseline": "没有早于本窗口的历史，声量倍数无法计算（显示为 —）。",
        "r_alert": "声量为基线的 {ratio:.1f} 倍，且负面占比 {neg:.0%}：量与负面同时越线。",
        "r_ratio": "声量为基线的 {ratio:.1f} 倍（阈值 {th:.1f} 倍）。",
        "r_neg": "负面占比 {neg:.0%}（阈值 {th:.0%}）。",
        "r_calm": "声量 {ratio:.1f} 倍基线、负面占比 {neg:.0%}，均在关注线以下。",
        "r_calm_neg": "负面占比 {neg:.0%}，在关注线以下；声量没有可比的基线，不参与判定。",
    },
    "en": {
        "r_small_sample": "Only {n} mentions in the window, fewer than {min}: too few for a verdict.",
        "r_new_sources": "{names} are newly connected ({n} mentions) with no history, so they are left out of the volume ratio.",
        "r_no_baseline": "No history before this window, so the volume ratio cannot be computed (shown as —).",
        "r_alert": "Volume is {ratio:.1f}× baseline with {neg:.0%} negative: volume and negativity both over the line.",
        "r_ratio": "Volume is {ratio:.1f}× baseline (threshold {th:.1f}×).",
        "r_neg": "Negative share {neg:.0%} (threshold {th:.0%}).",
        "r_calm": "Volume {ratio:.1f}× baseline, {neg:.0%} negative: both under the watch line.",
        "r_calm_neg": "{neg:.0%} negative, under the watch line; volume has no baseline to compare with, so it does not count.",
    },
}

#: One-liner under the verdict word.
HEADLINES = {
    "zh": {
        "na": "样本不足，先不下结论。继续采集，或放宽时间窗。",
        "calm": "没有需要立刻处理的事。",
        "watch": "有一项指标越过关注线，值得今天看一眼。",
        "elevated": "讨论在升温，建议今天内查看驱动故事。",
        "alert": "声量和负面同时越线，建议立刻处理。",
    },
    "en": {
        "na": "Too little data for a call. Keep collecting or widen the window.",
        "calm": "Nothing needs action right now.",
        "watch": "One signal crossed the watch line; worth a look today.",
        "elevated": "The conversation is heating up; review the driving stories today.",
        "alert": "Volume and negativity are both over the line; act now.",
    },
}


#: Action result messages (?msg=...) - English in the URL, shown in the UI language.
FLASH_ZH = {
    "saved": "已保存", "deleted": "已删除", "muted": "已静音", "unmuted": "已取消静音",
    "annotated": "已添加标注", "removed": "已移除", "collection started": "已开始采集，稍后刷新查看",
    "snapshot started - refresh in a minute": "已开始提问，一分钟后刷新查看",
    "demo: read-only": "这是公开演示站，只能查看，不能修改。",
    "error: live search limit reached": "出错：现场搜索次数已用完（每位访客 3 次，同一网络每小时最多 6 次）。",
    "error: type a word to search": "出错：请先输入要搜索的词。",
    "view saved": "视图已保存，以后点上方的名字一键打开。",
    "error: a view needs a name": "出错：请给视图起个名字。",
    "error: nothing to save: pick a search or filter first": "出错：当前没有筛选条件，先搜索或选个筛选再保存。",
    "live search done, nothing new found": "现场搜索完成：这几个公开来源近 30 天里没有关于这个词的新内容。可以换个写法再试（比如加上公司名或英文名）。",
    "sandbox: not available here": "沙盒演示不开放这个操作（对外抓取、推送、用户管理等），请自托管后使用。",
    "sandbox: reset": "已重置为初始演示数据。",
    "revoked": "已吊销",
    "error: your role (viewer) cannot do this": "出错：只读角色不能执行这个操作，请联系管理员调整角色。",
    "error: your role (editor) cannot do this": "出错：这个操作只有管理员可以执行。",
    "error: a subscription with this name already exists": "出错：已有同名订阅",
    "error: add a subscription first": "出错：请先添加一个订阅",
    "error: choose a scope": "出错：请先选择范围",
    "error: paste CSV or choose a file": "出错：请粘贴 CSV 或选择文件",
    "error: set ECHOWATCH_LLM_API_KEY first - nothing is made up without one":
        "出错：请先设置 ECHOWATCH_LLM_API_KEY；没有 LLM 时不会编造任何回答",
}
FLASH_PREFIX_ZH = (
    ("error: test failed - ", "测试失败："), ("live search done, new mentions: ", "现场搜索完成，新增提及："), ("saved: ", "已保存："), ("test sent ", "测试已送达 "), ("checked ", "已检查 "),
    ("generated ", "已生成 "), ("imported ", "已导入 "), ("deleted ", "已删除 "), ("updated ", "已更新 "),
    ("error: ", "出错："),
)


def flash_text(msg: str, lang: str) -> str:
    """Translate an action result for display; unknown text passes through unchanged."""
    if not msg or norm_lang(lang) == "en":
        return msg
    if msg in FLASH_ZH:
        return FLASH_ZH[msg]
    for prefix, zh in FLASH_PREFIX_ZH:
        if msg.startswith(prefix):
            return zh + msg[len(prefix):]
    return msg


def norm_lang(lang: str | None) -> str:
    return lang if lang in LANGS else "zh"


def translator(lang: str):
    lang = norm_lang(lang)

    def t(text: str) -> str:
        return EN.get(text, text) if lang == "en" else text

    return t


def reason_text(key: str, params: dict, lang: str) -> str:
    return REASONS[norm_lang(lang)][key].format(**params)
