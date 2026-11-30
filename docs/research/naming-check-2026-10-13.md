# 开源舆情监听工具核名核查 — Earshot / Murmur / EchoWatch

- 日期：2026-10-13（EDT）
- 项目定位：开源舆情/社媒监听系统，GitHub 引流项目，tagline "The open-source listening system your AI agent can call"
- 核查范围：GitHub（HUIIIM 名下 + 全站同名）、npm、PyPI、商标粗筛（公开 web + USPTO 记录镜像站 TrademarkElite/Furm）、品类内撞名
- 方法说明：全部只读实查。GitHub 用官方 API（`gh.py`）；npm/PyPI 用官方 registry JSON 接口；商标**未做 USPTO TESS 律师级全量检索**，仅公开 web 粗筛（含 USPTO 记录镜像），结论级别为"粗筛"，正式发布前建议再做一轮专业检索。
- 数据时点：2026-10-13 当日实测。

---

## 一、对比表（三名 × 五项）

| 检查项 | Earshot | Murmur | EchoWatch |
|---|---|---|---|
| 1a. GitHub `HUIIIM/<name>` | ✅ 可用（404） | ✅ 可用（404） | ✅ 可用（404） |
| 1b. GitHub 全站同名 | ⚠️ 强撞名：`pykeio/earshot` 214★ 活跃（语音活动检测，2026-08 仍在 push）；`EnvelopSound/Earshot` 73★（音频流转码，2026-10 仍活跃）；`wiringai/mod_earshot` 61★（AI 语音 agent）；`earshot in:name` 共 203 个仓库 | ❌ 严重撞名：`murmur in:name` 共 **2,783** 个仓库；MurmurHash 家族（murmur3 多个高星仓）占据开发者心智；`Kieirra/murmure` 1,107★ 活跃（语音转文字） | ✅ 基本干净：`echowatch in:name` 仅 20 个仓库，全部 ≤1★（含 1 个 OSINT 爱好者仓 `PacificZenA/EchoWatch` 1★、若干学生/练手项目），无任何有影响力的同名项目 |
| 2. npm（小写名） | ✅ 未占用（404） | ❌ 已占用：`murmur` = Murmur3 哈希库，2013 年发布、v0.0.2、近月下载约 188 次（老旧但名被占） | ✅ 未占用（404） |
| 3. PyPI | ❌ 已占用且活跃：`earshot` v1.2.2 = "Ridiculously fast & accurate voice activity detection"（语音活动检测），与 GitHub `pykeio/earshot` 同一项目，2026-08-19 刚发新版，处于上升期 | ❌ 已占用：`Murmur` = murmur 哈希库，v0.1.3，最后发布 2009 年（僵尸占名，但 PyPI 规则下名字就是被占） | ✅ 未占用（404） |
| 4. 商标粗筛（US） | ⚠️ 有历史、无活标（粗筛结论）：Evzdrop, Inc. 的 EARSHOT 注册（Reg. 4565398，社媒/实时反馈软件，Class 9）已于 2021 年 DEAD 且不可恢复；Auril AI, LLC 的 EARSHOT 申请（Serial 98567315，Class 42 SaaS）2025-03-31 已放弃；2002 年音乐录音标已注销。注意：Evzdrop 当年做的就是"社媒实时反馈/监听"类软件——同名曾在本品类真实使用过 | ⚠️ 有活标 + 强在先使用：MURMUR 有一份**现行注册**（MDApproved LLC，Reg. 6875112，2022 年注册，医疗专业人士论坛/通信服务类）；另有 Murmur Co.（SaaS 公司，持有自身商标组合）；历史上 Rex Technologies、Sony Music 等多份 MURMUR 申请（多已废弃）。更重要的是普通法层面：开源语音软件 **Mumble 的服务端就叫 Murmur**，在开发者社区是压倒性在先使用 | ✅ 粗筛未见 ECHOWATCH 的 USPTO 记录（本轮 web 粗筛未查到同名注册/申请）。残留观察项：名字含 ECHO——Amazon 的 ECHO 商标组合维权积极（曾异议 ECHOSKY 并胜诉），屬长期观察项而非当前阻碍；另有印度 dropship 杂牌 "EchoWatch Pro" 智能手表（消费电子、异类、低显著性） |
| 5. 品类内撞名（Harken / OpenMagpie / Radar / SignalScout / Obsei / Awario / Brand24） | 无音形混淆。仅语义层：Earshot 与 Harken 同为"听"概念词，且都偏古风——同台出现时定位叙事略近，但不构成名称混淆 | 与名单内项目无音形混淆；真正的混淆源在品类外（Mumble/MurmurHash） | 无直接混淆。仅后缀层：`Watch` 是本品类通用后缀（品类头部 Brandwatch 亦用之），EchoWatch 与 Brandwatch 前缀不同（Echo vs Brand），混淆风险低；且"Watch=监听"是品类共识词，反而降低教育成本 |

---

## 二、逐名判语

### Earshot — 品牌感最好，通道被占一半
- 优点：词义精准（"within earshot" = 在听力所及范围内，与监听定位严丝合缝）；短、好记、有画面感；npm 可用；US 商标粗筛未见活标。
- 硬伤：**PyPI 被活跃项目占死**——`pykeio/earshot`（GitHub 214★ + PyPI 同名包）做的是语音活动检测，2026 年还在密集发版。若本项目日后发 Python 包，`pip install earshot` 装到的是别人家的库；GitHub 搜索 "earshot" 第一屏也全是音频/AI 语音项目，SEO 与发现性要跟一个同领域上升期项目正面抢。
- 判语：**能用作 GitHub 仓库名，但包名通道残缺 + 同领域撞名，属"带伤可用"。**

### Murmur — 三线全堵，不行
- npm 被占（哈希库）、PyPI 被占（2009 年僵尸包）、GitHub 2,783 个同名仓库、MurmurHash 占据词义、Mumble 服务端本名 Murmur、有现行 US 注册商标（通信服务类）、还有 Murmur Co. 在营 SaaS 公司。
- 语义也不对：murmur = 低语/杂音，是监听要**过滤掉**的东西，不是产品要卖的"听清信号"。
- 判语：**不行，排除。**

### EchoWatch — 通道全通，撞名最轻
- HUIIIM 名下可用；npm、PyPI 双通道**均未占用**，三名中唯一全通。
- GitHub 同名仅 20 个 ≤1★ 小仓，无一构成品牌威胁；商标粗筛未见同名记录。
- 品牌感：Echo（互联网的回声）+ Watch（持续监听）——直白对应定位，开发者一秒懂；不如 Earshot 文学化，但更"工具感"、更适合做 agent 可调用的基础设施叙事。
- 残留风险（非阻碍）：① ECHO 前缀的长期商标观察（Amazon ECHO 组合）；② GitHub 上有个位 star 的同名 OSINT/应急广播监听小项目，属爱好者级别，先发优势在我们（只要做出声量即反超）；③ 名字略长（9 字母）、略通用，品牌独特性靠产品与视觉补。
- 判语：**行，推荐。**

---

## 三、推荐

**推荐名：EchoWatch**

理由（按权重）：
1. **可用性满格**：GitHub（HUIIIM）/ npm / PyPI 三个关键通道全部空置，三名中唯一——后续无论先发 npm 包还是 PyPI 包都不用改名、不用加后缀。
2. **撞名风险最低**：无活跃同名软件项目、无同名商标粗筛记录、无品类内音形混淆；Earshot 的 PyPI/GitHub 音频撞名与 Murmur 的全线堵塞都比它重一个量级。
3. **品牌感合格且贴定位**："互联网的回声 + 持续注视"，与 tagline "The open-source listening system your AI agent can call" 直接呼应；`Watch` 是监听品类的共识词根（Brandwatch/Awario 一系），新用户零教育成本。

备选说明：若董事长更偏爱 Earshot 的品牌质感，GitHub 仓库名层面可用，但须接受两个代价——Python 包名须另起变体（如 `earshot-py` 类后缀），且长期与 `pykeio/earshot` 在搜索结果里同台竞争。不推荐为首选。

后续建议（不在本轮执行范围）：
1. 正式公开前做一轮 USPTO TESS 专业检索（本轮为公开 web 粗筛）；
2. 定名后第一时间占位：建 `HUIIIM/EchoWatch` 仓、npm/PyPI 占位包（防抢注）——此为执行动作，等立项指令；
3. ECHO 前缀列入季度商标观察清单即可，无需现在处理。
