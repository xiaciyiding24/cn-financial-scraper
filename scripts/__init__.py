# -*- coding: utf-8 -*-
"cn-financial-scraper"
import sys as _sys
_sys.dont_write_bytecode = True
from .scraper import FinancialPageScraper, scrape_financial_product, save_to_cache
from .web_parser import (
  PageOperator, WebOperation,
  FundParser, ETFParser, StockParser, FOFParser, AdvisorPortfolioParser,
  parse_financial_product, parse_product_from_html, format_product_summary
)
from .institution_scraper import (
  InstitutionLoader, InstitutionScraper, UniversalScraper,
  list_all_institutions, search_institution, get_institution_summary
)
from .institution_updater import (
  InstitutionUpdater, QuarterlyUpdater
)
from .announcement_scraper import (
  Announcement, PageStructure, PageStructureScanner,
  AnnouncementSearcher, PDFDownloader, AnnouncementManager
)
from .document_parser import (
  parse_document, parse_pdf, parse_docx, parse_xlsx, parse_txt,
  extract_financial_numbers, extract_key_info
)
from .document_analyzer import (
  DocumentAnalyzer, classify_document, extract_metadata,
  extract_financial_indicators, extract_risk_factors, extract_glossary
)
from .analyzer import (
  calculate_risk_metrics, analyze_investment_style,
  analyze_product, generate_portfolio_replication, suggest_alternatives,
  nav_trend_analysis,
)
from .company_report_scraper import (
  CompanyReport, EastMoneyReportAPI, ReportDownloader,
  CompanyReportManager, get_stock_financial_report
)
from .news_scraper import (
  NewsArticle, EastMoneyNewsAPI, NewsAggregator, NewsDownloader,
  format_news_report
)
from .visualization_reporter import (
  ASCIIChart, ReportFormatter, ASCIIReportExporter,
  generate_analysis_report
)
from .realtime_monitor import (
  PageSnapshot, ChangeEvent,
  RealtimePageMonitor, AnnouncementMonitor, MarketNewsMonitor
)
from .full_institution_crawler import (
  FullInstitutionCrawler
)
from .adaptive_parser_v2 import (
  AdaptivePageParser,
  parse_institutions, parse_products, parse_page
)
from .scrapable_registry import (
  ScrapableRegistry,
  load_institution_lists, load_institution_list, save_institution_list,
)
from .name_scraper import (
  InstitutionNameScraper, AntiCrawlFetcher,
  scrape_institution, scrape_institution_by_name, scrape_institution_by_url,
  format_scraping_result,
  FOREIGN_INSTITUTION_TRANSLATIONS, is_foreign_institution
)
from .research_report_scraper import (
  BrokerReport, BrokerReportStats,
  EastMoneyBrokerReportAPI, BrokerReportDownloader, BrokerReportManager
)
from .comprehensive_report_scraper import (
  ReportSummary, ComprehensiveDownloader, ComprehensiveReportManager
)
from .report_indexer import (
  ReportIndex, ScanProgress, StockIndexDatabase, StockIndexer
)
from .report_exporter import (
  ExportedReport, DataOrganizer, AnalysisEngine,
  PPTExporter, WordExporter, ExcelExporter, PDFExporter, ComprehensiveExporter
)
from .batch_institution_crawler import BatchInstitutionCrawler, StockBatchCrawler
from .data_validator import run_full_validation, validate_institution_registry, validate_all_list_files
from .sina_scraper import get_realtime_quote, get_stock_brief
from .cls_scraper import get_telegraph, get_hot_articles, search_articles
from .jisilu_scraper import get_convertible_bonds, get_bond_detail, search_bonds
from .wallstreetcn_scraper import get_live_news, get_articles
from .exchange_scraper import get_ipo_calendar, get_listed_companies, search_announcements
from .enhanced_parser import (
  MultiFormatParser, PPTXParser, HTMLParser, MarkdownParser, CSVParser,
  parse_file_enhanced, parse_pptx, parse_html, parse_markdown, extract_tables_from_html
)
from .content_compressor import (
  ContentCompressor, CompressConfig, CompressResult,
  compress_content, compress_multiple
)
from .crawl_scheduler import (
  CrawlScheduler, ScheduledTask, TaskFrequency, TaskStatus, TaskAction,
  get_scheduler, create_scheduled_task, list_all_tasks
)
from .crawl_packager import (
  CrawlPackager, PackagedItem, PackageResult,
  batch_crawl_and_package, package_crawl_results, package_files
)
from .report_templates import (
  ReportTemplate, get_template, list_templates as list_report_templates,
  render_template, get_template_outline, TEMPLATES
)
from .financial_writer import (
  FinancialWriter, ChartBuilder, ChartConfig, WriterConfig,
  generate_report, generate_report_from_raw, create_chart
)
from .research_report_generator import (
  ResearchReportGenerator, ReportConfig, ReportResult, ReportTheme, OutputFormat,
  generate_research_report, quick_report
)
from .overseas_scraper import (
  OverseasInstitutionLoader, OverseasScraper,
  OverseasInstitution,
  CATEGORY_LABELS,
)
from .translate_utils import (
  FINANCE_DICT, translate_financial_terms, quick_translate,
  detect_language, normalize_language, translate_text, translate_batch,
  translate_records, translate_page_result, clear_translation_cache,
  translation_cache_info,
)
from .browser_scraper import (
  BrowserScraper,
  browser_fetch, browser_screenshot, smart_fallback,
)
from .sentiment_crawler import (
  SentimentArticle, SentimentSnapshot, SentimentClassifier,
  SentimentSourceLoader, SentimentTargetLoader, SentimentCrawler,
  crawl_sentiment,
  list_sentiment_targets, list_sentiment_sources,
  add_custom_sentiment_target,
)
from .sentiment_exporter import (
  to_dialog, to_excel, to_word, to_json, to_csv,
  export as export_sentiment,
)
from .sentiment_keywords import (
  POSITIVE_KEYWORDS, NEGATIVE_KEYWORDS, NEUTRAL_KEYWORDS,
  SEVERITY_LEVELS, INDUSTRY_BUZZWORDS, RISK_PATTERNS,
)
from .sentiment_chat import (
  SentimentChatParser, chat_handle, show_help,
  SENTIMENT_HELP,
)
from .fullpage_archiver import (
  FullPageArchiver, ArchiveResult, quick_archive,
)
from .search_engine import (
  MultiEngineSearch, quick_search, search_and_fetch,
)
from .crawl_backtester import (
  CrawlBacktester, BacktestResult, quick_backtest,
  batch_summary, filter_by_recommendation,
)
from .eastmoney_scraper import (
  EastMoneyScraper,
  get_eastmoney_data,
)
from .eastmoney_scraper import (
  get_margin_trading,
  get_block_trades,
  get_etf_fund_flow,
  get_dragon_tiger_seats,
  get_shareholder_changes,
)
from .cninfo_scraper import (
  CninfoScraper,
  search_cninfo_announcements,
)
from .regulatory_scraper import (
  RegulatoryScraper,
  get_regulatory_updates,
  get_monetary_policy,
)
from .regulatory_scraper import (
  download_policy_document,
  analyze_policy_document,
  search_policy_documents,
  crawl_policy_documents,
)
from .exchange_scraper import (
  get_bse_stocks,
  get_bse_ipo,
)
from .market_data_scraper import (
  get_lpr_rates,
  get_bond_yield_curve,
  get_market_data,
)
from .data_comparator import (
  backtest_series,
  compare_series,
  compare_and_backtest,
  format_comparison_report,
)
from .akshare_fallback import (
  fetch_with_fallback,
  fetch_cls_hot_articles,
  fetch_sina_realtime,
  fetch_jisilu_convertible_bonds,
  fetch_wallstreetcn_live,
  HAS_AKSHARE,
)
from .rss_feeds import (
  RssItem,
  RssFetcher,
  FINANCIAL_RSS_FEEDS,
  list_financial_feeds,
)
from .anti_block_utils import (
  DomainRateLimiter,
  PersistentCookieStore,
  BlockSignal,
  detect_block,
  ConditionalCache,
  exponential_backoff,
  TLSFingerprintClient,
  DomainHealth,
  DomainHealthTracker,
  UrlDeduplicator,
)
from .structured_market_data import (
  get_structured_data,
  list_data_types,
  AKSHARE_ROUTES,
)
# ── v7.0.0 网页操作深度增强 + 名单扩充 ──────────────────────────
from .browser_pro import (
  discover_api, play_macro, record_macro, async_batch_fetch,
  ApiRegistry, MacroPlayer, AsyncBrowserPool,
)
from .institution_expander import (
  normalize_name, run as expand_institution_list, report_only,
)
from .url_completer import UrlCompleter
from .stock_list_updater import StockListUpdater
from .market_data_scraper import get_macro_indicator
# ── v7.1.0 定期报告分析解读 ────────────────────────────────────
from .report_interpreter import (
  ReportInterpreter, interpret_data, interpret_stock,
  interpret_stock_report, fetch_periods, normalize_period, RULES,
)
# ── v7.3.0 爬取增强 + 内容识别 + 汇总分析 + 语音交互 ──────────
from .crawl_enhancer import (
  SmartFetcher, FetchResult, batch_smart_crawl, classify_response,
  AdaptiveCrawlPolicy,
)
from .web_recognizer import (
  extract_tables, extract_kv_blocks, extract_article_items,
  extract_numbers_with_context, detect_pagination, recognize_page_type,
  smart_extract,
)
from .data_aggregator import (
  dedupe_articles, sentiment_statistics, cross_section_summary,
  aggregate_snapshots, build_institution_brief,
  export_markdown, export_json,
)
from .voice_interface import (
  VoiceChat, speak, listen_once, stt_available, summarize_for_speech,
  handle_knowledge_command,
)
# ── v7.7.0 下载优化（断点续传/校验/并发批量） ──────────────
from .http_utils import batch_download, file_sha256
from .knowledge_sync import (
  KnowledgeBaseError, KnowledgeNote,
  summarize_to_notes, load_kb_config, save_kb_config,
  KnowledgeAdapter, LocalKnowledgeAdapter, ObsidianAdapter,
  ImaAdapter, DifyAdapter, ADAPTERS, get_adapter,
  sync_to_knowledge_base, extract_facts, verify_against_knowledge_base,
)
# ── v10.0.0 升级三轨：爬取调度 / 网页操作 / MCP 数据获取 ──────────
from .crawler_dispatcher import (
  ScrapeStatus, ScrapeResult, BaseScraper, ExternalScraperAdapter,
  ScraperRegistry, get_default_registry, register,
  SourceHealthRecord, HealthTracker,
  IncrementalIndex, IncrementalFetcher,
  ResumeTask, ResumeState, ResumeManager,
  DispatchStrategy, DispatchConfig, CrawlerDispatcher,
  register_default_scrapers, quick_dispatch,
  quick_report as dispatch_report,
)
from .web_operations_enhanced import (
  ShadowPierceConfig, ShadowDOMPiercer,
  IframeChain, IframeNavigator,
  CookieAction, COOKIE_BANNER_KEYWORDS, CookieBannerPattern,
  DEFAULT_COOKIE_PATTERNS, CookieBannerHandler,
  CaptchaType, CaptchaDetection, CaptchaRecognizer,
  StdlibCaptchaRecognizer, DdddocrCaptchaRecognizer,
  TesseractCaptchaRecognizer, CaptchaPipeline,
  BehaviorConfig, BezierMouse, HumanBehaviorSimulator,
  WSMessage, WebSocketRecorder,
)
from .mcp_data_expansion import (
  CacheEntry, QueryCache, get_default_cache,
  TushareAdapter, AlphaVantageAdapter,
  CoinGeckoAdapter, ExchangeRateAdapter,
  ExpansionAdapterSet, register_expansion_adapters,
)
from .mcp_resources_prompts import (
  RESOURCE_REGISTRY, PROMPT_REGISTRY,
  resource_media_sources, resource_institutions, resource_query_types,
  resource_report_templates, resource_cache_index,
  resource_data_source_health, resource_anti_block_status, resource_crawl_state,
  resource_realtime_status, resource_indicator_catalog,
  register_resources_and_prompts, list_resources, list_prompts,
)
# ── v11.0.0 升级三轨：实时数据 / 指标引擎 / 证据融合 ──────────
from .realtime_data_hub import (
  CodeInfo, normalize_code, resolve_symbol, KNOWN_INDEXES,
  MarketClock, parse_quote_timestamp,
  FetchResult as RealtimeFetchResult,
  TencentQuoteProvider, SinaQuoteProvider, EastmoneyQuoteProvider,
  EastmoneyKlineProvider, FundEstimateProvider, EastmoneyBoardProvider,
  BarStore, Watchlist, RealtimeHub, get_hub,
)
from .indicator_engine import (
  bars_from_rows, closes_of, IndicatorSpec, INDICATOR_REGISTRY,
  compute, compute_last, available_indicators, register_indicator,
  summarize_series, AnomalyFlag, detect_anomalies, InsufficientData,
  SignalHit, detect_signals, composite_score, analyze_bars,
)
from .evidence_fusion import (
  normalize_record, content_hash,
  extract_facts as fusion_extract_facts, entity_of, event_kind_of,
  EventCluster, cluster_records, ReconciledFact, reconcile_cluster,
  Conflict, ConflictLedger, HistoryIndex, EvidenceBundle, build_evidence,
  fusion_aggregate, render_evidence_markdown, render_digest, DEFAULT_AUTHORITY,
)
from .analysis_enhanced import (
  enhanced_aggregate, benchmark_against_peers, PeerBenchmarkResult,
)
# ── v12.1.0 三线强化：数据获取 / 统计严谨性分析 / 打包下载 ──────────
from .analysis_engine import (
  analyze_records, render_analysis_markdown,
  wilson_interval, mann_kendall, sen_slope, robust_zscores,
  two_proportion_z_test, detect_language as detect_text_language,
  infer_sentiment,
)
from .crawl_packager import (
  build_delivery_package, verify_delivery_package, package_remote_files,
  list_delivery_package, extract_delivery_package, retry_failed_downloads,
)
# ── v12.2.0：stdio 静默护栏 + 离线运行时自审计 ─────────────────────
from .stdio_guard import quiet_call, self_check as stdio_guard_self_check
from .runtime_audit import (
  audit as runtime_audit, self_check as runtime_self_check,
  quick_check as runtime_quick_check, render_markdown as render_audit_markdown,
)
from .page_intelligence import (
  extract_page_intelligence, extract_core_info, extract_image_info,
  download_image_assets, sniff_image_meta, classify_image_kind,
  render_intelligence_markdown,
)
from .mobile_web import (
  DEVICE_PROFILES, list_devices as list_mobile_devices, get_device as get_mobile_device,
  mobile_headers, playwright_context_kwargs, mobile_url_variants, desktop_url_variants,
  discover_mobile_endpoint, is_mobile_markup, fetch_mobile, mobile_fetch,
  mobile_browser_fetch, crawl_mobile as crawl_mobile_pages,
  compare_desktop_mobile,
)
from .acquisition_pro import (
  crawl_page, deep_crawl, crawl_pages, deep_fetch, download_assets,
  analyze_crawl_set, render_crawl_analysis_markdown,
)
# ── v12.6.0 强爬引擎：robots/sitemap/前沿/增量/SPA嵌入/分页 ─────────
from .crawl_engine_v2 import (
  normalize_url, url_key, RobotsPolicy, check_robots,
  discover_sitemap_urls, extract_embedded_json,
  IncrementalStore, CrawlBudget, crawl_frontier, crawl_paginated,
  incremental_fetch, batch_crawl_strong, render_crawl_report_markdown,
  self_check as crawl_engine_self_check,
)
__all__ = [
  'FinancialPageScraper',
  'scrape_financial_product',
  'save_to_cache',
  'PageOperator',
  'WebOperation',
  'FundParser',
  'ETFParser',
  'StockParser',
  'FOFParser',
  'AdvisorPortfolioParser',
  'parse_financial_product',
  'parse_product_from_html',
  'format_product_summary',
  'InstitutionLoader',
  'InstitutionScraper',
  'UniversalScraper',
  'list_all_institutions',
  'search_institution',
  'get_institution_summary',
  'InstitutionUpdater',
  'QuarterlyUpdater',
  'Announcement',
  'PageStructure',
  'PageStructureScanner',
  'AnnouncementSearcher',
  'PDFDownloader',
  'AnnouncementManager',
  'parse_document',
  'parse_pdf',
  'parse_docx',
  'parse_xlsx',
  'parse_txt',
  'extract_financial_numbers',
  'extract_key_info',
  'DocumentAnalyzer',
  'classify_document',
  'extract_metadata',
  'extract_financial_indicators',
  'extract_risk_factors',
  'extract_glossary',
  'calculate_risk_metrics',
  'analyze_investment_style',
  'analyze_product',
  'generate_portfolio_replication',
  'suggest_alternatives',
  'nav_trend_analysis',
  'CompanyReport',
  'EastMoneyReportAPI',
  'ReportDownloader',
  'CompanyReportManager',
  'get_stock_financial_report',
  'NewsArticle',
  'EastMoneyNewsAPI',
  'NewsAggregator',
  'NewsDownloader',
  'format_news_report',
  'ASCIIChart',
  'ReportFormatter',
  'ASCIIReportExporter',
  'generate_analysis_report',
  'PageSnapshot',
  'ChangeEvent',
  'RealtimePageMonitor',
  'AnnouncementMonitor',
  'MarketNewsMonitor',
  'InstitutionNameScraper',
  'AntiCrawlFetcher',
  'scrape_institution',
  'scrape_institution_by_name',
  'scrape_institution_by_url',
  'format_scraping_result',
  'FOREIGN_INSTITUTION_TRANSLATIONS',
  'is_foreign_institution',
  'ScrapableRegistry',
  'load_institution_lists', 'load_institution_list', 'save_institution_list',
  'BrokerReport',
  'BrokerReportStats',
  'EastMoneyBrokerReportAPI',
  'BrokerReportDownloader',
  'BrokerReportManager',
  'ReportSummary',
  'ComprehensiveDownloader',
  'ComprehensiveReportManager',
  'ReportIndex',
  'ScanProgress',
  'StockIndexDatabase',
  'StockIndexer',
  'ExportedReport',
  'DataOrganizer',
  'AnalysisEngine',
  'PPTExporter',
  'WordExporter',
  'ExcelExporter',
  'PDFExporter',
  'ComprehensiveExporter',
  'BatchInstitutionCrawler',
  'StockBatchCrawler',
  'run_full_validation',
  'validate_institution_registry',
  'validate_all_list_files',
  'get_realtime_quote',
  'get_stock_brief',
  'get_telegraph',
  'get_hot_articles',
  'search_articles',
  'get_convertible_bonds',
  'get_bond_detail',
  'search_bonds',
  'get_live_news',
  'get_articles',
  'get_ipo_calendar',
  'get_listed_companies',
  'MultiFormatParser', 'PPTXParser', 'HTMLParser', 'MarkdownParser', 'CSVParser',
  'parse_file_enhanced', 'parse_pptx', 'parse_html', 'parse_markdown', 'extract_tables_from_html',
  'ContentCompressor', 'CompressConfig', 'CompressResult',
  'compress_content', 'compress_multiple',
  'CrawlScheduler', 'ScheduledTask', 'TaskFrequency', 'TaskStatus', 'TaskAction',
  'get_scheduler', 'create_scheduled_task', 'list_all_tasks',
  'CrawlPackager', 'PackagedItem', 'PackageResult',
  'batch_crawl_and_package', 'package_crawl_results', 'package_files',
  'ReportTemplate', 'get_template', 'list_report_templates',
  'render_template', 'get_template_outline', 'TEMPLATES',
  'FinancialWriter', 'ChartBuilder', 'ChartConfig', 'WriterConfig',
  'generate_report', 'generate_report_from_raw', 'create_chart',
  'ResearchReportGenerator', 'ReportConfig', 'ReportResult', 'ReportTheme', 'OutputFormat',
  'generate_research_report', 'quick_report',
  'OverseasInstitutionLoader', 'OverseasScraper', 'OverseasInstitution',
  'CATEGORY_LABELS',
  'FINANCE_DICT', 'translate_financial_terms', 'quick_translate',
  'detect_language', 'normalize_language', 'translate_text', 'translate_batch',
  'translate_records', 'translate_page_result', 'clear_translation_cache',
  'translation_cache_info',
  'BrowserScraper',
  'browser_fetch', 'browser_screenshot', 'smart_fallback',
  'SentimentArticle', 'SentimentSnapshot', 'SentimentClassifier',
  'SentimentSourceLoader', 'SentimentTargetLoader', 'SentimentCrawler',
  'crawl_sentiment',
  'list_sentiment_targets', 'list_sentiment_sources',
  'add_custom_sentiment_target',
  'to_dialog', 'to_excel', 'to_word', 'to_json', 'to_csv',
  'export_sentiment',
  'POSITIVE_KEYWORDS', 'NEGATIVE_KEYWORDS', 'NEUTRAL_KEYWORDS',
  'SEVERITY_LEVELS', 'INDUSTRY_BUZZWORDS', 'RISK_PATTERNS',
  'SentimentChatParser', 'chat_handle', 'show_help', 'SENTIMENT_HELP',
  'EastMoneyScraper', 'get_eastmoney_data',
  'CninfoScraper', 'search_cninfo_announcements',
  'RegulatoryScraper', 'get_regulatory_updates', 'get_monetary_policy',
  'FullPageArchiver', 'ArchiveResult', 'quick_archive',
  'MultiEngineSearch', 'quick_search', 'search_and_fetch',
  'CrawlBacktester', 'BacktestResult', 'quick_backtest',
  'batch_summary', 'filter_by_recommendation',
  'get_margin_trading', 'get_block_trades', 'get_etf_fund_flow',
  'get_dragon_tiger_seats', 'get_shareholder_changes',
  'get_bse_stocks', 'get_bse_ipo',
  'get_lpr_rates', 'get_bond_yield_curve', 'get_market_data',
  'download_policy_document', 'analyze_policy_document',
  'search_policy_documents', 'crawl_policy_documents',
  'backtest_series', 'compare_series', 'compare_and_backtest',
  'format_comparison_report',
  'fetch_with_fallback',
  'fetch_cls_hot_articles', 'fetch_sina_realtime',
  'fetch_jisilu_convertible_bonds', 'fetch_wallstreetcn_live',
  'HAS_AKSHARE',
  'RssItem', 'RssFetcher', 'FINANCIAL_RSS_FEEDS', 'list_financial_feeds',
  'DomainRateLimiter', 'PersistentCookieStore', 'BlockSignal',
  'detect_block', 'ConditionalCache', 'exponential_backoff',
  'TLSFingerprintClient', 'DomainHealth', 'DomainHealthTracker',
  'get_structured_data', 'list_data_types', 'AKSHARE_ROUTES',
  'discover_api', 'play_macro', 'record_macro', 'async_batch_fetch',
  'ApiRegistry', 'MacroPlayer', 'AsyncBrowserPool',
  'normalize_name', 'expand_institution_list', 'report_only',
  'UrlCompleter', 'StockListUpdater', 'get_macro_indicator',
  'ReportInterpreter', 'interpret_data', 'interpret_stock',
  'interpret_stock_report', 'fetch_periods', 'normalize_period', 'RULES',
  'UrlDeduplicator',
  'SmartFetcher', 'FetchResult', 'batch_smart_crawl', 'classify_response',
  'extract_tables', 'extract_kv_blocks', 'extract_article_items',
  'extract_numbers_with_context', 'detect_pagination', 'recognize_page_type',
  'smart_extract',
  'dedupe_articles', 'sentiment_statistics', 'cross_section_summary',
  'aggregate_snapshots', 'build_institution_brief',
  'export_markdown', 'export_json',
  'VoiceChat', 'speak', 'listen_once', 'stt_available', 'summarize_for_speech',
  'KnowledgeBaseError', 'KnowledgeNote',
  'summarize_to_notes', 'load_kb_config', 'save_kb_config',
  'KnowledgeAdapter', 'LocalKnowledgeAdapter', 'ObsidianAdapter',
  'ImaAdapter', 'DifyAdapter', 'ADAPTERS', 'get_adapter',
  'sync_to_knowledge_base', 'extract_facts', 'verify_against_knowledge_base',
  'AdaptiveCrawlPolicy', 'handle_knowledge_command',
  'batch_download', 'file_sha256',
    # ── v10.0.0 升级三轨：爬取调度 / 网页操作 / MCP 数据获取 ──────────
  'ScrapeStatus', 'ScrapeResult', 'BaseScraper', 'ExternalScraperAdapter',
  'ScraperRegistry', 'HealthTracker', 'IncrementalIndex', 'IncrementalFetcher',
  'ResumeTask', 'ResumeState', 'ResumeManager',
  'DispatchStrategy', 'DispatchConfig', 'CrawlerDispatcher',
  'register_default_scrapers', 'quick_dispatch', 'dispatch_report',
  'ShadowPierceConfig', 'ShadowDOMPiercer',
  'IframeChain', 'IframeNavigator',
  'CookieAction', 'CookieBannerPattern', 'CookieBannerHandler',
  'CaptchaType', 'CaptchaRecognizer',
  'StdlibCaptchaRecognizer', 'DdddocrCaptchaRecognizer',
  'TesseractCaptchaRecognizer', 'CaptchaPipeline',
  'BehaviorConfig', 'BezierMouse', 'HumanBehaviorSimulator',
  'WSMessage', 'WebSocketRecorder',
  'CacheEntry', 'QueryCache', 'get_default_cache',
  'TushareAdapter', 'AlphaVantageAdapter',
  'CoinGeckoAdapter', 'ExchangeRateAdapter',
  'ExpansionAdapterSet', 'register_expansion_adapters',
  'RESOURCE_REGISTRY', 'PROMPT_REGISTRY',
  'register_resources_and_prompts', 'list_resources', 'list_prompts',
    # ── v11.0.0 升级三轨：实时数据 / 指标引擎 / 证据融合 ──────────
  'CodeInfo', 'normalize_code', 'resolve_symbol', 'KNOWN_INDEXES',
  'MarketClock', 'RealtimeFetchResult', 'parse_quote_timestamp',
  'TencentQuoteProvider', 'SinaQuoteProvider', 'EastmoneyQuoteProvider',
  'EastmoneyKlineProvider', 'FundEstimateProvider', 'EastmoneyBoardProvider',
  'BarStore', 'Watchlist', 'RealtimeHub', 'get_hub',
  'bars_from_rows', 'closes_of', 'IndicatorSpec', 'INDICATOR_REGISTRY',
  'compute', 'compute_last', 'available_indicators', 'register_indicator',
  'summarize_series', 'AnomalyFlag', 'detect_anomalies', 'InsufficientData',
  'SignalHit', 'detect_signals', 'composite_score', 'analyze_bars',
  'normalize_record', 'content_hash', 'fusion_extract_facts', 'entity_of',
  'event_kind_of', 'EventCluster', 'cluster_records', 'ReconciledFact',
  'reconcile_cluster', 'Conflict', 'ConflictLedger', 'HistoryIndex',
  'EvidenceBundle', 'build_evidence', 'fusion_aggregate',
  'render_evidence_markdown', 'render_digest', 'DEFAULT_AUTHORITY',
  'enhanced_aggregate', 'benchmark_against_peers', 'PeerBenchmarkResult',
    # ── v12.1.0 三线强化：统计严谨性分析 + 打包下载 ──────────────────
  'analyze_records', 'render_analysis_markdown', 'wilson_interval',
  'mann_kendall', 'sen_slope', 'robust_zscores', 'two_proportion_z_test',
  'detect_text_language', 'infer_sentiment',
  'build_delivery_package', 'verify_delivery_package', 'package_remote_files',
  'list_delivery_package', 'extract_delivery_package', 'retry_failed_downloads',
    # ── v12.2.0 stdio 护栏 / 离线自审计 ───────────────────────────
  'quiet_call', 'stdio_guard_self_check', 'runtime_audit',
  'runtime_self_check', 'runtime_quick_check', 'render_audit_markdown',
    # ── v12.3.0 页面情报 / 手机端 / 爬取下载分析一体化 ─────────────
  'extract_page_intelligence', 'extract_core_info', 'extract_image_info',
  'download_image_assets', 'sniff_image_meta', 'classify_image_kind',
  'render_intelligence_markdown',
  'DEVICE_PROFILES', 'list_mobile_devices', 'get_mobile_device', 'mobile_headers',
  'playwright_context_kwargs', 'mobile_url_variants', 'desktop_url_variants',
  'discover_mobile_endpoint', 'is_mobile_markup', 'fetch_mobile', 'mobile_fetch',
  'mobile_browser_fetch', 'crawl_mobile_pages', 'compare_desktop_mobile',
  'crawl_page', 'deep_crawl', 'crawl_pages', 'deep_fetch', 'download_assets',
  'analyze_crawl_set', 'render_crawl_analysis_markdown',
    # ── v12.6.0 强爬引擎 ──────────────────────────────────────
  'normalize_url', 'url_key', 'RobotsPolicy', 'check_robots',
  'discover_sitemap_urls', 'extract_embedded_json',
  'IncrementalStore', 'CrawlBudget', 'crawl_frontier', 'crawl_paginated',
  'incremental_fetch', 'batch_crawl_strong', 'render_crawl_report_markdown',
  'crawl_engine_self_check',
]
__version__ = '12.6.0'
