# cn-financial-scraper v12.6.0

<a id="top"></a>

![封面：金融数据 一站式爬取 — China Financial Scraper & Analytics](assets/cover.png)

> **中文** · 中国金融机构数据爬取：2334 家机构 / 43 大类名录、60+ 商业财经媒体源舆情、A 股公告研报与 36 种统一查询，134 个 MCP 工具，核心零 pip 依赖、免 Key。
>
> **English** · China financial-institution scraper: 2334 institutions across 43 categories, 60+ media sources, A-share filings and 36 unified query types, 134 MCP tools, zero-pip core, no API key.

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [中文能力地图](#capability-map-zh) · [English capability map](#capability-map-en) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/cn-financial-scraper/releases/latest/download/cn-financial-scraper.zip) · [All 29 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**配图与描述对应 / Images ↔ descriptions**

| 内容 | 配图 |
|---|---|
| 双语封面（版本与关键数字） | [`assets/cover.png`](assets/cover.png) |
| 中文说明 · 中文能力地图 | [`assets/overview-zh.png`](assets/overview-zh.png) |
| English description · English capability map | [`assets/overview-en.png`](assets/overview-en.png) |

---

## 🆕 v12.6.0 强爬引擎（robots/sitemap + 前沿爬取 + 增量 + SPA 内嵌 + 分页）

> 新增 `scripts/crawl_engine_v2.py` 与 8 个 MCP 工具，核心零 pip 依赖；所有爬取的失败、跳过、预算耗尽逐条写明原因，不产出占位内容。

- **站点发现与合规**：`check_robots` 解析 `User-agent` 最长匹配 / `Allow` 优先 / `Crawl-delay` / `Sitemap`；`discover_sitemap_urls` 支持 `sitemapindex`/`.gz`/`lastmod` 过滤；`crawl_frontier(respect_robots=True)` 遵守 `Disallow` 与 `Crawl-delay`。
- **前沿爬取**：BFS 按深度与相关度排序，同域限制、`allow/deny_patterns`、sha256 去重、按域礼貌延迟、`CrawlBudget`（请求/字节/页数/截止时间），每页自动做 `smart_extract` 与嵌入 JSON 提取。
- **增量检测**：`IncrementalStore` 原子落盘 ETag/Last-Modified/sha256；`incremental_fetch` 与 `batch_crawl_strong` 判定 `new`/`changed`/`unchanged`/`not_modified`，304 不伪造正文。
- **SPA 兜底与分页**：`extract_embedded_json` 解析 JSON-LD、`__NEXT_DATA__`、`__NUXT__`、`__INITIAL_STATE__`、`application/json`；`crawl_paginated` 识别 `detect_pagination`/`rel=next`/「下一页」，去重早停。
- **HTTP 加固**：`Retry-After` 支持 HTTP-date、`max_bytes` 响应限幅防 OOM、304/非 2xx 不污染缓存。
- **MCP 新增 8 工具**：`check_robots_txt`、`discover_sitemap_urls`、`extract_embedded_json`、`crawl_frontier`、`crawl_paginated`、`incremental_crawl`、`batch_crawl_strong`、`crawl_engine_self_check`（总数 134）。

```python
from scripts.crawl_engine_v2 import discover_sitemap_urls, crawl_frontier, self_check
print(self_check())                                       # 全离线自检
urls = discover_sitemap_urls("https://www.cninfo.com.cn", since="2026-12-01")
report = crawl_frontier(urls["urls"][:5], max_pages=10, max_depth=1, respect_robots=True)
```

---

## 🆕 v12.5.0 瘦身与加固（名单合并 + 测试合并 + 缺陷修复）

> 43 类分类型名单合并为单文件 `data/institution_lists.json` · 34 个版本测试合并为 12 个主题套件 · 修复 `crawl_all` 死代码、注册表写回格式等缺陷 · 交付闸排除运行时产物 · 自审计新增名单库一致性检查。

- **数据瘦身**：43 个分类型 `*_list.json` 合并为 `data/institution_lists.json`（键=原文件名、值=原文档，旧类型标签与 `region`/`name_en` 全部保留）；新增 `load_institution_lists / load_institution_list / save_institution_list`（可传 `data_dir`，缺合并库时自动回退散列文件），`data_validator`、`institution_expander`、`full_institution_crawler` 与文档生成器全部改走合并库；唯一真值仍是 `institution_registry.json`。
- **测试瘦身**：34 个按版本命名的测试文件合并为 12 个主题套件（原模块级 autouse fixture 收窄到本主题类，用例与断言与合并前一致；用例数以 `python runtests.py` 输出为准）。
- **缺陷修复**：`full_institution_crawler.crawl_all()` 的银行拆分改为按 `type` 字段拆分；`ScrapableRegistry.save()` 统一写回列式 `_f/c/d/m`（与校验口径一致）；`get_statistics()` 在列式格式下补齐 `by_type`；`is_scrapable()` 计入 registry 已登记 website；`add_url()` 不再因缺 `_meta` 抛 KeyError；无年份「X月X日」显式补年份（消除 Python 3.13+ 弃用警告）。
- **兼容性加固**：`runtime_audit.py` 去除 f-string 表达式内反斜杠（Python 3.9–3.11 可正常导入）；MCP 回执渲染容忍工具输出缩略占位对象（长列表被缩略后不再抛 `TypeError` / `KeyError`）；`clean.py` 识别 git 检出元数据与 `assets/` 文档配图；MCP stdio 测试脚手架保留解释器版本参数（`py -3.11` 不再退化到默认解释器）。
- **交付闸**：`clean.py` 把 `data/knowledge_sync_log.json`、`data/batch_*.json` 等运行时产物列入排除清单；`runtime_audit` 新增 `institution_lists` 一致性检查。

---

<a id="quickstart"></a>
## ⚡ 快速上手 · 30-second quickstart

**让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/cn-financial-scraper 。阅读 SKILL.md 后，用 cn-financial-scraper 查一下当前银行板块行情和最新公告，并导出成可校验的交付包。

**Install with your agent** — send this repo URL to a `SKILL.md`-compatible agent and say:

> Install this skill: https://github.com/xiaciyiding24/cn-financial-scraper . Read SKILL.md and use cn-financial-scraper to fetch the latest banking-sector quotes and announcements, then build a sha256-verifiable delivery package.

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/cn-financial-scraper/releases/latest/download/cn-financial-scraper.zip) [![All_29_Skills](https://img.shields.io/badge/All_29_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/cn-financial-scraper/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

**手动安装 / Manual install**：

```bash
git clone https://github.com/xiaciyiding24/cn-financial-scraper.git
cd cn-financial-scraper

# 核心层零 pip 依赖：安装后即可对话式跑舆情 / 机构查询 / 统一查询
python setup_env.py --check
python run_sentiment.py "贵州茅台最近7天的舆情"
```

**环境 / Requires**：Python 3.9+ · 核心层零 pip 依赖（标准库即可运行舆情、机构查询、HTTP 爬取、统一查询、MCP 编排）· 推荐层 `beautifulsoup4 / lxml / python-docx / openpyxl`（解析与导出）· 全功能层含 `playwright`、`akshare`、`mcp>=1.0.0,<2` 等（见 `requirements.txt`，可用 `python setup_env.py --recommended` / `--full` 安装）· 数据源免费无 Key · 仅用于合法合规的数据获取。

---

<a id="capability-map-zh"></a>
## 中文说明

![金融数据一站式爬取能力地图（中文）：数据源、采集与解析、分析与证据、编排与交付、接口与工程](assets/overview-zh.png)

> 上图与本节中文描述一一对应：**2334 家机构 / 43 大类**、**60+ 商业财经媒体源**、**36 种统一查询**、**24 指标引擎**、**9 类意图**、**134 个 MCP 工具 + 10 Resource + 14 Prompt**、**12 个主题测试套件**。

## API 速查（各版本新增入口，按模块）

| 模块 | 关键入口 | 作用 |
|---|---|---|
| `scrapable_registry` | `ScrapableRegistry` · `load_institution_lists` · `load_institution_list` · `save_institution_list` | 机构注册表 + 合并名单库（v12.5） |
| `pipeline_runner` | `gather_info` · `list_info_intents` · `render_pipeline_markdown` · `render_info_receipt` · `PIPELINE_ERRORS` | v12.0 编排：路由 → 抓取 → 去占位 → 质量分 → 能力边界 → 回执 → 打包 |
| `crawl_packager` | `build_delivery_package` · `verify_delivery_package` · `list_delivery_package` · `extract_delivery_package` · `retry_failed_downloads` · `package_remote_files` | v12.0/12.1 sha256 交付包（流式、确定性、可只重下失败项） |
| `login_session` | `add_profile` · `check_login` · `apply_to_session` · `write_storage_state` · `wait_for_manual_login` | v12.0 登录态接管（Cookie 值永不回显，`CNFS_LOGIN_DIR` 可改道包外） |
| `financial_data_mcp` | `query` · `query_many` · `list_data_sources` | v12.1 36 种查询统一入口 + 自动降级 + 缓存/陈旧兜底 |
| `analysis_engine` | `analyze_records` · `render_analysis_markdown` · `wilson_interval` · `mann_kendall` · `sen_slope` · `robust_zscores` · `two_proportion_z_test` | v12.1 统计严谨性分析（`cannot_conclude` 明说撑不起什么结论） |
| `translate_utils` | `translate_text` · `translate_batch` · `translate_records` · `detect_language` · `clear_translation_cache` · `translation_cache_info` | v12.4 金融翻译：`none/terms/api/auto`、术语表、TTL/LRU 缓存、腾讯 TMT |
| `acquisition_pro` | `deep_fetch` · `crawl_page` · `crawl_pages` · `download_assets` · `analyze_crawl_set` | v12.3 抓 → 抽 → 下载 → 分析一体化（`retries` / `deadline_ms` / 分块 sha256） |
| `page_intelligence` | `extract_page_intelligence` · `extract_core_info` · `extract_image_info` · `download_image_assets` · `sniff_image_meta` · `classify_image_kind` | v12.3 核心关键信息 + 图片清单（零依赖 HTMLParser + 字节嗅探） |
| `mobile_web` | `fetch_mobile` · `mobile_browser_fetch` · `crawl_mobile` · `compare_desktop_mobile` · `list_devices` | v12.3 手机端 WAP/H5/AMP（设备模拟需 Playwright） |
| `realtime_data_hub` | `get_hub` · `normalize_code` · `resolve_symbol` · `MarketClock` · `BarStore` · `Watchlist` | v11 实时数据中枢（腾讯 → 新浪 → 东财降级） |
| `indicator_engine` | `compute` · `compute_last` · `available_indicators` · `detect_signals` · `detect_anomalies` · `analyze_bars` | v11 24 指标 + 信号/异常 |
| `evidence_fusion` | `build_evidence` · `cluster_records` · `ConflictLedger` · `render_evidence_markdown` · `render_digest` | v11 多源证据融合与冲突台账 |
| `anti_block_enhanced` | `AntiBlockPipeline` · `ProxyPool` · `TLSClientFactory` · `BudgetController` · `IPReputationTracker` · `detect_captcha` · `SessionWarmer` | v8 反爬深度增强 |
| `analysis_enhanced` | `enhanced_aggregate` · `extract_keywords` · `verify_cross_source` · `analyze_trend` · `benchmark_against_peers` · `generate_insights` | v8 分析深度增强 |
| `crawler_dispatcher` | `CrawlerDispatcher` · `HealthTracker` · `IncrementalFetcher` · `ResumeManager` · `quick_dispatch` | v10 爬取调度 / 健康追踪 / 断点续爬 |
| `web_operations_enhanced` | `ShadowDOMPiercer` · `IframeNavigator` · `CookieBannerHandler` · `CaptchaPipeline` · `HumanBehaviorSimulator` · `WebSocketRecorder` | v10 网页操作增强 |
| `mcp_data_expansion` | `QueryCache` · `TushareAdapter` · `AlphaVantageAdapter` · `CoinGeckoAdapter` · `ExchangeRateAdapter` | v10 数据源扩展 + 缓存 |
| `knowledge_sync` | `summarize_to_notes` · `sync_to_knowledge_base` · `verify_against_knowledge_base` · `get_adapter` | v7.7 知识库同步（本地 / Obsidian / ima / Dify） |
| `http_utils` | `http_get` · `download_file` · `batch_download` · `file_sha256` | v7.7 下载加固（断点续传 / 校验 / 并发批量） |
| `report_interpreter` | `interpret_stock_report` · `interpret_data` · `normalize_period` | v7.1 定期报告解读（纯规则、零依赖） |
| `stdio_guard` / `runtime_audit` | `quiet_call` · `audit` · `quick_check` · `render_markdown` | v12.2 stdio 静默护栏 + 离线自审计 |

### 编排错误码（`PIPELINE_ERRORS`，9 个，每个带 `cause` + `next_step`）

`E_TOPIC_EMPTY`、`E_SOURCE_EMPTY`、`E_SOURCE_TIMEOUT`、`E_FETCH_FAILED`、`E_ROUTE_NOT_FOUND`、
`E_DEP_MISSING`、`E_SAMPLE_TOO_SMALL`、`E_PACKAGE_FAILED`、`E_LOGIN_REQUIRED`。
时间窗过滤后没样本不算错误，走 `gaps`（kind=`time_window`）；统计严谨性段在 `E_NO_RECORDS` 时仍渲染 `cannot_conclude`。

### 交付包 / 登录线 / 交付闸错误码

`E_FILE_TOO_LARGE`（超 `max_file_bytes`）、`E_ZIP_UNREADABLE`、`E_ZIP_SLIP`（路径逃逸）、`E_ZIP_BOMB`、
`E_STALE_FALLBACK`（实时源全挂返回旧缓存并标 `stale`）、`E_GIT_METADATA` / `E_FILE_TYPE` / `E_BINARY` /
`E_SOURCE_LIMIT`（交付闸）。

---

## 变更日志（v4.0 → v12.5）

| 版本 | 一行能力 | 常用入口 |
|---|---|---|
| v12.5 | 43 类名单合并单文件 · 34 测试并 12 套件 · crawl_all/注册表写回等缺陷修复 · 交付闸排除运行时产物 | `load_institution_lists()` · `runtime_audit.audit()` |
| v12.4 | 数据校验/重试/截止时间 · 金融翻译（术语/API/批量/缓存）· 多语言可解释分析 | `translate_text()` · `deep_fetch()` |
| v12.3 | 页面核心信息 + 图片信息 · 手机端 WAP/H5/AMP · 爬取下载分析一体化 | `extract_page_intelligence()` · `fetch_mobile()` |
| v12.2 | stdio 并发护栏 · 离线自审计 · 版本链/依赖/交付闸加固 · 文档生成器现场反查 | `runtime_audit.audit()` · `stdio_guard.quiet_call` |
| v12.1 | 数据获取缓存/陈旧兜底/批量 · 统计严谨性分析 · 流式确定性打包与失败重下 | `query_many()` · `analyze_records()` |
| v12.0 | 信息获取编排 · 交付包自证 · 登录态接管 · 三条诚实性保证 | `gather_info()` · `build_delivery_package()` |
| v11.0 | 实时数据中枢 · 24 指标引擎 · 多源证据融合 | `get_hub()` · `compute()` · `build_evidence()` |
| v10.0 | 爬取调度 / 网页操作增强 / MCP 数据源扩展三轨 | `quick_dispatch()` · `CaptchaPipeline` |
| v8.0 | 反爬深度增强 · 数据分析深度增强 | `AntiBlockPipeline` · `enhanced_aggregate()` |
| v7.7 | 知识库同步 · 下载加固 · 语音知识路由 · 风险指标扩展 | `sync_to_knowledge_base()` · `batch_download()` |
| v7.6 | 知识库总结同步与反向校对（本地/Obsidian/ima/Dify） | `python run_knowledge.py` |
| v7.5 | 编码嗅探 / SSL 降级 / 下载加固 / 公告名录扩充 | `normalize_charset()` |
| v7.3 | 智能多级爬取 · 网页内容识别 · 汇总分析 · 语音交互 | `batch_smart_crawl()` · `smart_extract()` |
| v7.2 | http_utils / anti_block_utils 加固（软封禁、Retry-After、URL 去重） | `UrlDeduplicator` |
| v7.1 | 定期报告分析解读（纯规则引擎） | `interpret_stock_report()` |
| v7.0 | 网页操作深度增强 · 机构名单扩充引擎 | `discover_api()` · `expand_institution_list()` |
| v6.0 | 净化审查 · 智能解析 · 浏览器 v6 · HTML/PDF 导出 | `python clean.py --types` |
| v5.0 | 媒体源扩充（60+）· 结构化数据 · 真实风险指标 | `get_structured_data()` · `analyze_risk_metrics()` |
| v4.9 | 数据源被封兜底（akshare）· 域名健康 · 条件缓存 | `fetch_with_fallback()` |
| v4.7 | 8 类数据 + 对比回测 | `compare_and_backtest()` |
| v4.3 | 全网舆情爬虫（对话式） | `python run_sentiment.py` |
| v4.2 | 浏览器自动化 | `browser_fetch()` |
| v4.1 | 海外机构 + 术语翻译 | `is_foreign_institution()` |
| v4.0 | 定时 / 打包 / 压缩 / 报告 | `create_scheduled_task()` · `batch_crawl_and_package()` |

### 变更与不兼容（v12.0 → v12.5，只列会影响旧调用方的）

| 变更 | 影响 | 替代 |
|---|---|---|
| v12.5 分类名单改读 `institution_lists.json` | 直接 `open("data/xxx_list.json")` 的脚本会找不到文件 | 用 `load_institution_list("xxx_list.json")`（缺合并库时自动回退散列文件） |
| v12.5 `ScrapableRegistry.save()` 写回列式格式 | 手工解析旧 dict 格式的脚本需适配 | 读用 `ScrapableRegistry()`，两种格式都认 |
| v12.3 MCP 工具 115 → 125、意图 8 → 9 | 只增不减；硬编码 `115`/`8 类意图` 的脚本需更新 | 用 `runtime_audit._actual_counts()` 现场反查 |
| v12.3 `web` / `search_crawl` 编排开始产出抽取结果 | 依赖"这两条链返回空"的旧断言需调整 | 看 `records[].core` / `records[].images` |
| v12.3 `gather_info(intent="mobile_web")` 新意图 | 问法含"手机端/wap/h5"会优先路由到它 | 显式 `intent="web"` 走桌面链 |
| v12.3 设备模拟依赖 Playwright | 未装只报 `E_DEP_MISSING`，HTTP 移动链仍可用 | `pip install playwright && playwright install chromium` |
| v12.2 `python clean.py` 不再执行清理 | 依赖"无参数即清理"的发布脚本需显式加 `--full` | `python clean.py --full` |
| v12.2 `capability_self_check` 多返回 `runtime_audit`，不通过时 `ok=false` | 只断言 `ok=true` 的脚本在版本/文档漂移时会收到 false | 按 `runtime_audit.failed` 修复（这是有意的诚实性约束） |
| v12.2 `setup_env.py` 拒绝未知参数、不再用 `--trusted-host` | 拼错的参数直接报错；自签证书镜像需自行配置 CA | 用 `--check` 先自检 |
| v12.1 交付包 `manifest.schema_version` 升到 1.1 | 旧 1.0 包仍可 `verify` | 需要包清单用 `list_delivery_package` |
| v12.1 打包默认确定性 + 去重 | 同一批文件打出的 zip 字节与旧版不同 | 需要旧行为传 `deterministic=False, dedupe=False` |
| v12.0 占位条目不再计入成功记录 | 以前全被拦的站点也返回 `ok=True` + B 级质量分，现在直接 `E_SOURCE_EMPTY` | 看 `meta.placeholders_dropped`，换 intent 或放宽 `days` |
| v12.0 `plan` 每步状态改为真实执行值 | 依赖旧 `done`/`planned` 字符串的脚本需调整 | 用 `startswith("done")` 或直接看 `result["ok"]` |
| v12.0 统计概览改中文字段并跳过空值 | 解析回执文本的脚本字段名变了 | 取结构化返回值，不要解析 Markdown |

### 评测口径（TRACE 五维，可自证不靠自夸）

| 维度 | 本技能怎么落地 | 自证入口 |
|---|---|---|
| **Trust 可信** | 交付包逐文件 sha256；解包默认先验后解并拒绝路径逃逸；Cookie 值永不回显 | `verify_package` / `extract_package` / `check_login_status` |
| **Reliability 可靠** | 实时源全挂返回旧缓存并标 `stale`；连续失败指数退避；批量单条失败不中断；下载失败可只重下失败项 | `query()` / `query_many()` / `retry_failed_downloads()` |
| **Adaptability 适用** | 9 类意图各带 not_for；分析用 `cannot_conclude` 明说这批数据撑不起什么结论 | `list_info_intents()` / `analyze_dataset()` |
| **Convention 规范** | 错误码统一 `E_*`；新能力只增不改；发布闸反查文档数字与代码一致 | `python runtests.py` / `clean.py --check` |
| **Effectiveness 有效** | 一次 `gather_info(package=True, verify=True)` 产出回执 + 分析 + 可校验交付包 | `gather_info` 的 `trace` / `verdict` / `artifacts.package_verify` |

---

## 安装（三层依赖，按需选择）

```bash
python setup_env.py                # 核心层（零 pip 依赖，舆情/HTTP 可用）
python setup_env.py --recommended  # 推荐层 + bs4/lxml/docx/openpyxl（解析+导出）
python setup_env.py --full         # 全功能 + scrapling/playwright/mcp/akshare
```

| 你想做什么 | 需要的依赖层级 | 安装命令 |
|---|---|---|
| 舆情监控、机构查询、HTTP 爬取、行情数据 | 核心层 | `python setup_env.py` |
| PDF/Word/Excel 解析、报告导出 | 推荐层 | `python setup_env.py --recommended` |
| 动态页面爬取、浏览器自动化、类人操作 | Playwright | `pip install playwright && playwright install chromium` |
| 期货/宏观/Shibor/港股美股结构化数据 | akshare | `pip install akshare` |
| 全部功能 | 全功能 | `python setup_env.py --full` |

### 安装验证

```bash
python setup_env.py --check                      # 只自检不安装
python -c "from scripts import search_institution; print('安装成功！')"
python scripts/runtime_audit.py                  # 版本链/文档数字/依赖/交付配额/名单库一致性
```

## MCP 工具

通过 MCP 协议暴露 **134 个工具 + 10 Resource + 14 Prompt**，可直接在 Claude Code 中调用
（下表为常用入口，完整清单见 `python generate_skill_doc.py --print-stats` 或 `mcp_server.py`）：

| 工具 | 功能 |
|------|------|
| 🆕 `list_info_intents` | v12.0 列出 9 类意图与路由结论（可传 keyword 反查问法） |
| 🆕 `gather_info` | v12.0 一键信息获取编排（路由→抓取→去占位→质量分→回执→打包） |
| 🆕 `render_info_receipt` | v12.0 渲染 Markdown 回执（来源/质量分/能答什么/缺口/下一步） |
| 🆕 `package_delivery` | v12.0 生成逐文件 sha256 的交付包 |
| 🆕 `verify_package` | v12.0 复验交付包（mismatched / missing / extra） |
| 🆕 `package_remote_files` | v12.0 批量链接下载并打包（失败项进 `manifest.failed`） |
| 🆕 `add_login_profile` | v12.0 导入 Cookie 建档（对外只给条数与名称，值永不回显） |
| 🆕 `list_login_profiles` | v12.0 列出登录档案 |
| 🆕 `update_login_profile` | v12.0 更新登录档案 |
| 🆕 `remove_login_profile` | v12.0 删除登录档案 |
| 🆕 `check_login_status` | v12.0 探测登录态健康度（证据不足返回 `unknown` + HTTP 诊断） |
| 🆕 `export_login_storage_state` | v12.0 导出 storage_state 到包外 |
| 🆕 `wait_for_login` | v12.0 扫码接管（需 Playwright） |
| 🆕 `capability_self_check` | v12.0 能力自检（含 `runtime_audit`） |
| 🆕 `query_financial_batch` | v12.1 批量取数（逐条 `as_of`/`fresh`/`stale`/`cache_hit`/`attempts`） |
| 🆕 `analyze_dataset` | v12.1 统计严谨性分析（Wilson 区间 / Mann-Kendall / `cannot_conclude`） |
| 🆕 `list_package` | v12.1 不解压看包清单 |
| 🆕 `extract_package` | v12.1 先验后解（拒绝路径逃逸与超限） |
| 🆕 `retry_failed_downloads` | v12.1 只重下失败项 |
| 🆕 `translate_financial_text` | v12.4 金融文本翻译/术语标注，返回 provider、完整度与缓存信息 |
| 🆕 `extract_page_intelligence` | v12.3 页面核心关键信息 + 图片信息抽取 |
| 🆕 `extract_image_info` | v12.3 图片清单与类型/格式/缺 alt 统计 |
| 🆕 `download_page_images` | v12.3 图片资产下载 + 逐文件 sha256/格式/固有尺寸 |
| 🆕 `list_mobile_devices` | v12.3 手机设备档案清单 |
| 🆕 `fetch_mobile_page` | v12.3 手机端网页抓取（端点变体 + 设备模拟） |
| 🆕 `crawl_mobile_batch` | v12.3 批量手机端爬取 |
| 🆕 `deep_crawl_page` | v12.3 单页深度爬取（抓→抽→可选下载） |
| 🆕 `deep_crawl_batch` | v12.3 批量深度爬取 + 统计 |
| 🆕 `download_page_assets` | v12.3 批量资产下载 + sha256 清单 |
| 🆕 `analyze_crawl_results` | v12.3 爬取结果集分析（共识事实/实体/图片/质量分） |
| `query_institution` | 查询机构名单（按类型/关键词） |
| `smart_crawl_batch` | 智能批量爬取（API→HTTP→浏览器降级 + 去重 + 成功率统计） |
| `recognize_webpage` | 网页内容识别（表格/键值/条目/分页/数字/页面类型） |
| `aggregate_sentiment` | 舆情快照汇总分析（去重/统计/截面，可导出 Markdown） |
| `discover_api` | 网络拦截挖掘页面背后 JSON 接口（含分页规律） |
| `play_macro` | 回放网页操作宏（{{参数}} 替换） |
| `browser_upload` | 文件上传（选择器+提交） |
| `browser_download` | 文件下载落盘到 data/downloads/ |
| `async_batch_fetch` | 异步并发批量抓取（多标签页池） |
| `expand_institutions` | 机构名单扩充（live + 精选 + 合并名单库三路合并） |
| `complete_institution_urls` | 机构官网批量补全（断点续跑） |
| `update_stock_list` | A股全量名单更新（双源容灾） |
| `interpret_financial_report` | 定期报告分析解读（业绩/盈利/现金流/亮点/风险/评分评级） |
| `scrape_webpage` | 爬取指定 URL |
| `scrape_institution` | 按机构名爬取官网 |
| `parse_financial_product` | 解析基金/ETF/股票/债券页面 |
| `crawl_financial_news` | 最新金融新闻 |
| `search_announcements` | 搜索公告 |
| `download_announcement` | 下载公告 PDF |
| `query_broker_reports` | 券商研报查询 |
| `get_company_reports` | 上市公司综合报告 |
| `parse_document` | PDF/Word/Excel 解析 |
| `export_stock_report` | 导出 PPT/PDF/Word/Excel |
| `batch_crawl_institutions` | 批量爬取机构 |
| `search_report_index` | 全量报告索引搜索 |
| `analyze_document` | 深度分析金融文档 |
| `organize_documents` | 批量整理文档目录 |
| `compare_documents` | 多文档并排对比 |
| `get_stock_realtime` | A 股实时行情 |
| `get_fund_nav_history` | 基金历史净值 |
| `crawl_cls_telegraph` | 财联社 7x24 电报 |
| `get_convertible_bond_data` | 可转债数据 |
| `schedule_crawl_task` | 创建定期自动爬取任务（v4.3 扩展支持 `crawl_sentiment` / `crawl_sentiment_export`） |
| `list_scheduled_tasks` | 查看所有定时任务及状态 |
| `cancel_scheduled_task` | 取消/暂停/恢复定时任务 |
| `batch_crawl_and_package` | 批量爬取 + 自动打包 ZIP |
| `compress_crawl_results` | 分析压缩爬取结果为 2-3 页摘要 |
| `parse_file_enhanced` | 增强文件解析（PPT/HTML/Markdown） |
| `analyze_file_deep` | 深度文件分析（主题/财务/风险） |
| `generate_research_report` | 生成图文并茂的研究报告 |
| `export_research_report` | 导出报告为 Word/PPT/HTML/PDF |
| `quick_crawl_summary` | 一键快速爬取 + 压缩摘要 |
| `crawl_global_sentiment` | v4.3 一键全网舆情爬取（单/多机构 + 多媒体 + 情感筛选） |
| `export_sentiment_report` | v4.3 导出舆情快照为 Word/Excel/CSV/JSON |
| `list_sentiment_targets` | v4.3 查看 12 大类目标机构库 |
| `list_sentiment_sources` | v4.3 查看媒体源（4 类商业财经媒体） |
| `add_sentiment_target` | v4.3 新增自定义舆情目标 |
| `analyze_risk_metrics` | v5.0 真实风险指标分析（年化/波动/回撤/夏普/卡玛） |
| `analyze_product` | v5.0 产品综合分析（风格/组合复刻/相似推荐） |
| `analyze_portfolio_replication` | v5.0 组合复刻分析 |
| `get_structured_data` | v5.0 结构化市场数据（期货/宏观/Shibor/港股美股） |

## 项目结构

### 核心模块（必装）

```
cn-financial-scraper/
├── SKILL.md                      # Skill 完整说明（含 FAQ 和场景演示）
├── README.md                     # 中英文说明 + 能力地图 + API 速查 + 变更日志
├── assets/                       # README 配图：cover.png / overview-zh.png / overview-en.png
├── TROUBLESHOOTING.md            # 故障排查（9 章 / 错误码速查）
├── SECURITY.md                   # 安全审计与数据源合规
├── setup_env.py                  # 一键安装脚本（--check 只自检）
├── mcp_server.py                 # MCP 服务器（134 个工具 + 10 Resource + 14 Prompt）
├── clean.py                      # 交付闸（默认只读体检）
├── requirements.txt              # Python 依赖
├── _meta.json                    # 元数据
│
├── scripts/                      # 核心脚本
│   ├── __init__.py              # 包初始化与统一导出
│   ├── http_utils.py            # HTTP 公共基础设施（限流/重试/缓存）
│   ├── scraper.py               # 基础爬虫（三级降级+自动重试）
│   ├── web_parser.py            # 网页解析（基金/ETF/FOF/股票）
│   ├── institution_scraper.py   # 机构爬虫
│   ├── announcement_scraper.py  # 公告爬取
│   ├── scrapable_registry.py    # 注册表 + 合并名单库加载器
│   ├── data_validator.py        # 数据完整性验证
│   ├── runtime_audit.py         # 离线自审计
│   └── stdio_guard.py           # stdio 静默护栏
│
├── tests/                        # 12 个主题套件（开发副本，不进上传包）
│
└── data/                         # 数据文件
    ├── institution_registry.json # 2334 家机构注册表（43 大类，唯一真值）
    ├── institution_lists.json    # 43 个分类型名单视图合并库（v12.5）
    ├── curated.json              # 精选名录合并文件
    ├── sentiment_sources.json    # 60+ 商业财经媒体源
    ├── sentiment_targets.json    # 舆情目标库
    └── validation_rules.json     # 校验规则
```

### 扩展模块（按需使用）

```
scripts/
├── research_report_scraper.py    # 券商研报（评级/分析师/目标价）
├── comprehensive_report_scraper.py # 综合报告统一入口
├── company_report_scraper.py     # 上市公司年报/半年报/季报
├── news_scraper.py               # 新闻爬取（东方财富/同花顺）
├── document_parser.py            # 文档解析（PDF/Word/Excel）
├── document_analyzer.py          # 文档分析整理（深度分析+批量整理+对比）
├── report_exporter.py            # 报告导出（PPT/PDF/Word/Excel）
├── batch_institution_crawler.py  # 批量爬取（并发+断点续爬）
├── report_indexer.py             # 全量报告索引（SQLite+断点续扫）
├── analyzer.py                   # 产品分析（风险指标+投资风格）
├── visualization_reporter.py     # 可视化报告（ASCII图表）
├── realtime_monitor.py           # 实时监控（动态页面检测）
├── full_institution_crawler.py   # 全量爬虫（从监管机构获取）
├── institution_updater.py        # 季度自动更新
├── institution_expander.py       # 名单扩充引擎（live/精选/合并库三路）
│
# v4.0 新增模块
├── crawl_scheduler.py            # 定期自动爬取调度引擎
├── crawl_packager.py             # 批量爬取结果 ZIP 打包 + sha256 交付包
├── content_compressor.py         # 内容智能压缩（2-3页精华摘要）
├── enhanced_parser.py            # 增强文件解析（PPT/HTML/Markdown/CSV）
├── financial_writer.py           # 金融分析写作引擎 + ChartBuilder
├── report_templates.py           # 6套金融报告模板库
├── research_report_generator.py  # 研究报告全流程生成器
├── sentiment_chat.py             # 对话式舆情 NLU 入口
├── sentiment_crawler.py          # 全网舆情爬虫（60+ 商业财经媒体源）
├── sentiment_exporter.py         # 舆情报告导出
├── search_engine.py              # 百度/搜狗/DDG 多引擎搜索
├── structured_market_data.py     # 结构化市场数据（期货/宏观/Shibor）
├── browser_scraper.py            # 浏览器类人爬取
├── akshare_fallback.py           # akshare 兜底适配器
│
# v7.3.0 新增模块
├── crawl_enhancer.py             # 智能多级爬取（API→HTTP→浏览器降级链 + 批量统计）
├── web_recognizer.py             # 网页内容识别（表格/键值/条目/分页/数字）
├── data_aggregator.py            # 数据分析汇总（快照聚合/去重/截面/导出）
├── voice_interface.py            # 语音交互（Windows SAPI 零依赖，可选 vosk）
│
# v12.3.0 页面情报 / 手机端 / 爬取下载分析一体化
├── page_intelligence.py          # 核心关键信息 + 图片信息（零依赖 HTMLParser + 字节嗅探）
├── mobile_web.py                 # 手机端设备/端点/降级链（设备模拟需 Playwright）
└── acquisition_pro.py            # 深度抓取 → 资产下载 → 结果集分析
```

### 模块功能速查

| 需求 | 使用模块 | 示例 |
|------|----------|------|
| 查询机构名单 | `institution_scraper.py` | `search_institution("华夏基金")` |
| 解析基金/股票 | `web_parser.py` | `parse_financial_product(url, "fund")` |
| 下载公告 | `announcement_scraper.py` | `AnnouncementManager().search("贵州茅台")` |
| 查询研报 | `research_report_scraper.py` | `BrokerReportManager().query("600519")` |
| 批量爬取 | `batch_institution_crawler.py` | `BatchInstitutionCrawler().crawl_by_type("基金")` |
| 生成报告 | `report_exporter.py` | `ReportExporter().export_to_ppt(data)` |
| 文档分析 | `document_analyzer.py` | `DocumentAnalyzer().analyze("report.pdf")` |
| 数据验证 | `data_validator.py` | `python scripts/data_validator.py` |
| 定期自动爬取 | `crawl_scheduler.py` | `create_scheduled_task("每日新闻", "daily")` |
| 批量打包ZIP | `crawl_packager.py` | `batch_crawl_and_package(names="华夏基金")` |
| 内容压缩摘要 | `content_compressor.py` | `compress_content(source, focus="财务")` |
| 增强文件解析 | `enhanced_parser.py` | `parse_file_enhanced("slides.pptx")` |
| 金融写作 | `financial_writer.py` | `generate_report(data, template_id="stock_research")` |
| 报告模板 | `report_templates.py` | `render_template("fund_evaluation", data)` |
| 研究报告生成 | `research_report_generator.py` | `generate_research_report("600519", "stock_research")` |
| 读分类名单 | `scrapable_registry.py` | `load_institution_list("securities_list.json")` |

## 全量金融机构名单（2334 家 / 43 大类）

| 视图键（`institution_lists.json`） | 机构类别 | 数量 |
|------|------|------|
| （`institution_registry.json`） | 统一注册表（含 URL，唯一真值） | 2334 家 |
| `state_owned_bank_list` | 国有大型商业银行 | 6 家 |
| `joint_stock_bank_list` | 股份制商业银行 | 12 家 |
| `policy_bank_list` | 政策性银行 | 3 家 |
| `city_commercial_bank_list` | 城市商业银行 | 154 家 |
| `rural_commercial_bank_list` | 农村商业银行 | 158 家 |
| `private_bank_list` | 民营银行 | 19 家 |
| `foreign_bank_list` | 外资法人银行 | 41 家 |
| `fund_company_list` | 基金管理公司 | 167 家 |
| `securities_list` | 证券公司 | 131 家 |
| `insurance_list` | 保险公司 | 181 家 |
| `trust_company_list` | 信托公司 | 65 家 |
| `private_fund_list` | 私募基金管理公司 | 64 家 |
| `foreign_institution_list` | 外资金融机构 | 60 家 |
| `futures_list` | 期货公司 | 181 家 |
| `futures_risk_mgmt_list` | 期货风险管理子公司 | 94 家 |
| `finance_company_list` | 企业集团财务公司 | 201 家 |
| `insurance_asset_list` | 保险资产管理公司 | 34 家 |
| `consumer_finance_list` | 消费金融公司 | 40 家 |
| `financing_guarantee_list` | 融资担保公司 | 30 家 |
| `financial_lease_list` | 金融租赁公司 | 94 家 |
| `auto_finance_list` | 汽车金融公司 | 41 家 |
| `wealth_management_list` | 银行理财子公司 | 33 家 |
| `fund_subsidiary_list` | 基金子公司 | 41 家 |
| `financial_holding_list` | 金融控股公司 | 63 家 |
| `third_party_list` | 第三方销售机构 | 49 家 |
| `reinsurance_list` | 再保险公司 | 10 家 |
| `money_broker_list` | 货币经纪公司 | 6 家 |
| `aic_list` | 金融资产投资公司(AIC) | 5 家 |
| `amc_list` | 金融资产管理公司 | 5 家 |
| `village_bank_list` | 村镇银行 | 60 家 |
| `insurance_broker_list` | 保险经纪公司 | 48 家 |
| `insurance_assessor_list` | 保险公估公司 | 36 家 |
| `city_investment_list` | 城投机构 | 100 家 |
| `local_amc_list` | 地方资产管理公司 | 22 家 |
| `payment_list` | 支付机构 | 24 家 |
| `credit_rating_list` | 信用评级机构 | 11 家 |
| `credit_service_list` | 征信与商查机构 | 6 家 |
| `mutual_insurance_list` | 相互保险组织 | 4 家 |
| `pension_mgmt_list` | 养老金管理公司 | 8 家 |
| `wm_subsidiary_list` | 券商资管子公司 | 12 家 |
| `financial_infra_list` | 金融基础设施机构 | 7 家 |
| `internet_loan_list` | 互联网小贷公司 | 7 家 |
| `securities_consulting_list` | 证券投资咨询机构 | 1 家 |

> 口径说明：上表数量 = 统一注册表 `institution_registry.json` 按类型去重后的实际条数；
> 合并名单库里的历史视图可能带更细的旧标签（如外资银行/私募基金管理人）或宣称值（如私募 2 万家在册），
> 反向吸收时由 `institution_expander.TYPE_ALIASES` 归一到规范 43 类。
> 扩充引擎 `scripts/institution_expander.py` 支持 live 名录直连（基金/期货）、
> curated 精选数据（`data/curated.json`）与合并名单库反向吸收三路合并去重。

```bash
python -m scripts.scrapable_registry stat            # 统计
python -m scripts.scrapable_registry list 基金管理公司  # 按类列出
python -m scripts.scrapable_registry search 华夏       # 关键词搜索
```

## 🆕 v4.3 全网舆情爬虫 — 实战场景

### 场景 A — 单机构 + 单一情感（对话式）

> "帮我爬一下贵州茅台最近7天的舆情"

```python
from scripts import chat_handle
print(chat_handle("帮我爬一下贵州茅台最近7天的舆情")["reply"])
```

对话式触发后，引擎自动完成：
1. 抽取目标：贵州茅台（listed_company）
2. 媒体默认：authoritative + financial_vertical
3. 时间窗：7 天
4. 情感：负面优先（用户用了"舆情" 一词）
5. 输出：对话提示 + data/sentiment_snapshots/<id>.json

### 场景 B — 多机构 + 负面新闻 + 多格式导出

> "看下华夏基金、招商银行、中国人寿过去3天的负面新闻，并导出 Excel/Word"

```python
from scripts import crawl_sentiment, export_sentiment
snap = crawl_sentiment(
    targets=["华夏基金", "招商银行", "中国人寿"],
    days=3, negative_only=True,
    source_categories=["authoritative", "financial_vertical"],
)
outputs = export_sentiment(snap, fmt="all")
for k, v in outputs.items():
    print(k, v)
```

### 场景 C — 定时任务

> "每天早上 9 点爬一下银行的舆情并导出全部格式"

```python
schedule_crawl_task(
    name="每日银行舆情",
    frequency="daily",
    action="crawl_sentiment_export",
    sentiment_categories=["commercial_bank"],
    sentiment_source_categories=["authoritative", "financial_vertical"],
    sentiment_negative_only=True,
    sentiment_export_format="all",
)
```

### 场景 D — 类别查看 / 自定义目标

```python
from scripts import list_sentiment_targets, add_custom_sentiment_target
print(list_sentiment_targets())
add_custom_sentiment_target("custom", "恒生电子")
```

### CLI 调试

```bash
python -m scripts.sentiment_crawler --stats
python -m scripts.sentiment_crawler --list-sources
python -m scripts.sentiment_crawler --list-targets
python -m scripts.sentiment_crawler --categories fund_company,listed_company \
    --source-categories authoritative,financial_vertical --days 7 --negative-only --max 30
```

### 严重度阈值

| 严重度（正面） | 阈值（情感分数） |
|----------------|------------------|
| 低度利好 | 6 – 14 |
| 中度利好 | 15 – 29 |
| 重大利好 | ≥ 30 |

| 严重度（负面） | 阈值 |
|----------------|------|
| 低度关注 | 6 – 11 |
| 中度舆情 | 12 – 24 |
| 高危舆情 | ≥ 25 |

## 能力边界

| 类别 | 说明 |
|------|------|
| ✅ **完全支持** | 机构名单查询、基金/ETF/FOF/股票产品解析、A股公告搜索下载、券商研报、新闻资讯、舆情监控、批量爬取（断点续爬）、文档解析（PDF/Word/Excel/PPT/HTML）、报告导出（Word/PPT/Excel）、风险指标分析、结构化市场数据（期货/宏观/Shibor） |
| ❌ **不支持** | 未建立登录档案且需登录的页面、付费墙内容（如 Wind 终端数据）、实时 WebSocket 推送、原生 APP 内嵌接口、验证码自动破解、托管账号密码（v12.0 起用户自备 Cookie/扫码接管后可抓登录页；v12.3 起手机端 WAP/H5/AMP 网页已支持） |
| ⚠️ **部分支持** | 动态渲染页面（需 Playwright，用 `mode="realtime"`）、反爬极严的网站（如某些银行官网，成功率 30-50%）、大批量爬取（需控并发 ≤5 + 断点续爬）、海外网站（需代理，部分有地域限制）、图片语义（仅靠 alt/URL/类型词表，不做 OCR；设备模拟需 Playwright） |

**预期成功率**：天天基金 95%+ / 东方财富 90%+ / 同花顺 85%+ / 基金公司官网 70-90% / 银行官网 30-50% / 反爬严格的网站 20-40%。

> 💡 **提示**：如果你的目标网站反爬严格，建议先用 `mode="realtime"` 走浏览器，配合 proxy 和低频率（≥3 秒/请求）。

## 数据验证

```bash
# 验证数据完整性（注册表 + 合并名单库 43 个类型视图）
python scripts/data_validator.py

# 验证结果示例（条数以实际输出为准）
# ✓ institution_registry.json: 验证通过，共 2334 家机构
# ✓ 机构名单文件: 43 个类型视图全部通过
# 📈 汇总: 全部通过
```

## ❓ 常见问题（FAQ）

> 📘 更多故障排查见 [TROUBLESHOOTING.md](TROUBLESHOOTING.md)（9 个章节 / 30+ 个解法 / 错误码速查表）
> 🔒 安全审计与漏洞披露见 [SECURITY.md](SECURITY.md)

### 🔥 高频问题

| 问题 | 解决方案 |
|------|----------|
| 舆情爬取返回空 | 1）检查目标名称（`list_sentiment_targets`）；2）扩大时间范围（`days=7`）；3）增加媒体源类别 |
| 结构化数据返回 None | 需安装 akshare：`pip install akshare`，未装时自动返回 None 不报错 |
| 动态页面爬不到内容 | 默认 `mode="static"` 只走 HTTP，SPA 页面需 `mode="realtime"`（需 Playwright） |
| 银行官网成功率低 | 银行反爬严格（30-50%），建议：浏览器模式 + proxy + 低频率（≥3秒/请求） |
| pip 安装很慢 | 国内镜像：`pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt` |
| `ModuleNotFoundError: playwright` | `pip install playwright && playwright install chromium` |
| 找不到 `data/xxx_list.json` | v12.5 起分类名单合并进 `data/institution_lists.json`，用 `load_institution_list("xxx_list.json")` 读 |

### 安装问题

| 问题 | 解决方案 |
|------|----------|
| playwright 安装失败 | 运行 `playwright install --with-deps chromium`，或设置镜像 `set PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright` |
| 模块找不到 | 运行 `pip install -r requirements.txt` |
| 多 Python 环境冲突 | 详见 [TROUBLESHOOTING.md §1.4](TROUBLESHOOTING.md#14-不同-python-解释器混乱) |

### 爬取问题

| 问题 | 解决方案 |
|------|----------|
| 返回空数据 | 使用动态渲染：`mode="realtime"` |
| 频繁超时 | 增加超时时间：`timeout=60` |
| 验证码拦截 | 降低爬取频率，稍后重试；或接入第三方打码服务 |
| IP 被封 403 | 暂停 5-10 分钟 + 切换代理 + 降频（详见 [TROUBLESHOOTING.md §3.1](TROUBLESHOOTING.md#31-ip-被封--一直-403)） |
| 中文乱码 | 用 `decode_response()` 自动嗅探编码（详见 [TROUBLESHOOTING.md §4.1](TROUBLESHOOTING.md#41-中文乱码--unicodedecodeerror)） |

## 支持的数据源

| 类型 | 平台 |
|------|------|
| 实时行情 | 新浪财经 (hq.sinajs.cn) |
| 快讯电报 | 财联社 (cls.cn) |
| 深度分析 | 华尔街见闻 (wallstreetcn.com) |
| 可转债 | 集思录 (jisilu.cn) |
| 官方公告 | 上交所/深交所 (sse.com.cn/szse.cn) |
| 基金 | 天天基金、东方财富、各基金公司官网 |
| ETF | 各大交易所、天天基金 |
| 公告 | 天天基金、巨潮资讯 |
| 研报 | 东方财富研报中心 |
| 新闻 | 东方财富、同花顺、财联社 |
| 行情 | 雪球 (xueqiu.com) |
| 组合 | 且慢、蛋卷基金、雪球 |
| 宏观 | CPI/PPI/PMI/GDP/M2 零依赖 HTTP 直连（东财 datacenter）+ akshare 兜底 |


## 测试与自检

```bash
python runtests.py                 # 12 个主题测试套件（1,519 例）
python scripts/runtime_audit.py    # 离线自审计：版本链 / 文档数字 / 依赖 / 交付配额 / 名单库一致性
python clean.py --check            # 交付体检（只读）
python clean.py --zip              # 按白名单出技能包 ZIP（产物落在包外）
```

> 在 git 检出（`git clone`）中，`.git/` 与 `LICENSE`、`.gitignore`、`.gitattributes` 属于仓库元数据，`clean.py` 的检出模式会自动豁免它们；`assets/` 下的 README 配图不计入上传白名单。

<a id="english"></a>
## English

![China Financial Scraper & Analytics capability map (English): data sources, collection & parsing, analysis & evidence, orchestration & delivery, interfaces & engineering](assets/overview-en.png)

> The image above matches this English description one-to-one: **2334 institutions across 43 categories**, **60+ business and financial media sources**, **36 unified query types**, a **24-indicator engine**, **9 intents**, **134 MCP tools + 10 resources + 14 prompts**, and **12 topic-based test suites**.

<a id="capability-map-en"></a>
### What it is

**China Financial Scraper & Analytics** is a comprehensive toolkit for collecting, parsing, analysing and packaging financial data from mainland China. It ships a curated registry of 2334 financial institutions in 43 categories, a sentiment crawler over 60+ business and financial media sources, A-share announcements, broker research and periodic reports, 36 unified market-data query types with automatic fallback and caching, a real-time data hub, a 24-indicator technical engine, multi-source evidence fusion, one-call orchestration, sha256-verifiable delivery packages and login-profile handoff with redacted cookies. Everything is exposed as a 134-tool MCP server, a Python API and a CLI. The core needs zero pip installs and no API key.

### Who it is for

- **Analysts and researchers** who need institution directories, market quotes, announcements, research reports or technical indicators without stitching together several scrapers.
- **Risk, compliance and PR teams** who monitor sentiment and negative news across institutions and media sources and want a verifiable record of what was collected.
- **Agent builders** who want a structured MCP tool surface (134 tools, 10 resources, 14 prompts) with explicit capability boundaries, error codes and receipts.
- **Data engineers** who need deterministic, resumable batch collection with per-file sha256 manifests and failed-item retry.

### Core capabilities

- **Institution registry and lists.** 2334 institutions across 43 categories in `data/institution_registry.json` (single source of truth), with 43 category views merged into `data/institution_lists.json` since v12.5. Loaders: `load_institution_lists()`, `load_institution_list(filename)`, `save_institution_list(...)`.
- **Sentiment crawler.** Conversational and programmatic crawling over 60+ business/financial media sources, with severity thresholds, target categories, custom targets and export to Word / Excel / CSV / JSON.
- **Filings, announcements and research.** A-share announcements, broker research reports, periodic reports and report interpretation.
- **Unified market data.** 36 query types via `financial_data_mcp.query` / `query_many` with automatic source fallback, caching, stale fallback and batch results carrying `as_of`, `fresh`, `stale`, `cache_hit` and `attempts`.
- **Real-time hub and indicators.** Real-time quote hub (Tencent → Sina → Eastmoney failover), a 24-indicator engine with signal and anomaly detection, and multi-source evidence fusion with a conflict ledger.
- **Orchestration.** `gather_info()` routes 9 intents through route → fetch → placeholder removal → quality score → analysis → evidence fusion → receipt → packaging, with real step statuses, explicit `cannot_conclude` boundaries and actionable `E_*` error codes.
- **Delivery packages and login profiles.** Deterministic ZIP packages with per-file sha256 manifests, verified before extraction (zip-slip / zip-bomb guards), failed-item retry, and login-profile handoff that never echoes cookie values.
- **Page intelligence and mobile web.** Core page facts, image inventory and asset download, WAP/H5/AMP mobile fetching, and deep crawl → extract → download → analyse pipelines.
- **Translation and statistical rigour.** Financial text translation with term tables and caching; Wilson intervals, Mann-Kendall and Sen slope with explicit `cannot_conclude` statements when the sample cannot support a claim.
- **Offline self-audit.** `runtime_audit.py` cross-checks version chain, documentation counts, dependency manifest, delivery quota, stdio purity, residue, seed targets and institution-list consistency.

### Quick start

```bash
git clone https://github.com/xiaciyiding24/cn-financial-scraper.git
cd cn-financial-scraper

python setup_env.py --check          # self-check only
python setup_env.py --recommended    # core + parsing/export extras (optional)

# Conversational sentiment crawler
python run_sentiment.py
python run_sentiment.py "贵州茅台最近7天的舆情"

# Offline self-audit and delivery gate
python scripts/runtime_audit.py
python clean.py --check
```

```python
# Python API: parse a fund page, query unified data, run orchestration
from scripts import parse_financial_product
from scripts.financial_data_mcp import query
from scripts.pipeline_runner import gather_info

print(parse_financial_product("https://fund.eastmoney.com/000001.html", "fund")["product_name"])
print(query("fund_nav", code="000001")["records"][:1])
print(gather_info("贵州茅台最近7天的负面舆情", dry_run=True)["plan"])
```

### Installation

| Layer | What you get | Command |
|---|---|---|
| Core (zero pip) | Sentiment crawler, institution queries, HTTP crawling, unified queries, MCP orchestration | `python setup_env.py` |
| Recommended | HTML parsing (bs4/lxml), Word/Excel export | `python setup_env.py --recommended` |
| Browser | Dynamic pages, browser automation, mobile device emulation | `pip install playwright && playwright install chromium` |
| Structured data | Futures, macro, Shibor, HK/US market data | `pip install akshare` |
| Full | Everything in `requirements.txt` (includes `mcp>=1.0.0,<2`) | `python setup_env.py --full` |

Verify with `python setup_env.py --check`, `python scripts/runtime_audit.py` and `python runtests.py`.

### MCP server (134 tools + 10 resources + 14 prompts)

Run `python mcp_server.py` (stdio) or `python generate_skill_doc.py --print-stats` to inspect the live catalog. Key tool groups:

- **Orchestration:** `list_info_intents`, `gather_info`, `render_info_receipt`, `capability_self_check`
- **Delivery:** `package_delivery`, `verify_package`, `package_remote_files`, `list_package`, `extract_package`, `retry_failed_downloads`
- **Login profiles:** `add_login_profile`, `list_login_profiles`, `update_login_profile`, `remove_login_profile`, `check_login_status`, `export_login_storage_state`, `wait_for_login`
- **Unified data and analysis:** `query_financial_batch`, `analyze_dataset`, `translate_financial_text`, `extract_page_intelligence`, `extract_image_info`, `download_page_images`, `list_mobile_devices`, `fetch_mobile_page`, `crawl_mobile_batch`, `deep_crawl_page`, `deep_crawl_batch`, `download_page_assets`, `analyze_crawl_results`
- **Classic tools:** `query_institution`, `smart_crawl_batch`, `recognize_webpage`, `aggregate_sentiment`, `crawl_global_sentiment`, `export_sentiment_report`, `search_announcements`, `download_announcement`, `query_broker_reports`, `interpret_financial_report`, `analyze_risk_metrics`, `get_structured_data` and more — see the tool table in the Chinese section above.

The server requires the optional `mcp>=1.0.0,<2` package (FastMCP API); without it the CLI and Python API still work.

### Data sources

| Type | Platform |
|---|---|
| Real-time quotes | Sina Finance (hq.sinajs.cn) |
| Flash news | CLS (cls.cn) |
| In-depth analysis | WallstreetCN (wallstreetcn.com) |
| Convertible bonds | Jisilu (jisilu.cn) |
| Official filings | SSE / SZSE (sse.com.cn / szse.cn) |
| Funds / ETFs | Eastmoney, TianTianFund, fund company sites |
| Announcements | Eastmoney, CNINFO |
| Research reports | Eastmoney research center |
| News / sentiment | Eastmoney, Tonghuashun, CLS, 60+ media sources |
| Quotes / portfolios | Xueqiu, Danjuan, Qieman |
| Macro | CPI/PPI/PMI/GDP/M2 via Eastmoney datacenter + akshare fallback |

### Capability boundaries

- **Fully supported:** institution registry queries, fund/ETF/FOF/stock page parsing, A-share announcement search and download, broker research, news and sentiment monitoring, resumable batch crawling, document parsing (PDF/Word/Excel/PPT/HTML), report export (Word/PPT/Excel), risk metrics, structured market data (futures/macro/Shibor).
- **Not supported:** pages that require login without a user-provided profile, paywalled content (e.g. Wind terminal data), real-time WebSocket streams, native app embedded APIs, automatic CAPTCHA breaking, or storing account passwords. Since v12.0 users can supply their own cookie or scan a login QR code to capture authenticated pages.
- **Partially supported:** JavaScript-rendered pages (Playwright, `mode="realtime"`), heavily anti-scraped sites (some bank sites succeed 30–50% of the time), very large crawls (keep concurrency ≤5 and use resumable crawling), overseas sites (proxy may be required), image semantics (alt/URL/type heuristics only, no OCR).

Typical success rates: TianTianFund 95%+, Eastmoney 90%+, Tonghuashun 85%+, fund company sites 70–90%, bank sites 30–50%, heavily protected sites 20–40%.

### TRACE evaluation

| Dimension | How this skill delivers | Self-check entry |
|---|---|---|
| **Trust** | Per-file sha256 manifests; verify-before-extract with zip-slip rejection; cookie values never echoed | `verify_package` / `extract_package` / `check_login_status` |
| **Reliability** | Stale-cache fallback when live sources fail; exponential backoff; per-item failure isolation; failed-only retry | `query()` / `query_many()` / `retry_failed_downloads()` |
| **Adaptability** | 9 intents each declare `not_for`; analysis states `cannot_conclude` when the sample cannot support a claim | `list_info_intents()` / `analyze_dataset()` |
| **Convention** | Unified `E_*` error codes; additive-only changes; release gate cross-checks doc numbers against code | `python runtests.py` / `clean.py --check` |
| **Effectiveness** | One `gather_info(package=True, verify=True)` call produces receipt + analysis + verifiable package | `trace` / `verdict` / `artifacts.package_verify` |

### Tests and self-audit

- `python runtests.py` runs 12 topic-based suites (1,519 collected cases).
- `python scripts/runtime_audit.py` performs an offline audit: version chain, documentation counts, dependency manifest, delivery quota, stdio purity, residue, seed targets and institution-list consistency.
- `python clean.py --check` is the read-only delivery gate; `python clean.py --zip` builds the whitelisted skill ZIP outside the package directory.

### License

MIT License © 2026 xiaciyiding24. See [LICENSE](LICENSE).

---

## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md`、`TROUBLESHOOTING.md` 与 `SECURITY.md`；核验输入、来源、假设与输出，再用于实际决策。仅用于合法合规的数据获取；涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md`, `TROUBLESHOOTING.md` and `SECURITY.md` first. Verify inputs, sources, assumptions and outputs before acting. Use this toolkit only for lawful and compliant data access. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
