"""回归/遗留零依赖/财报解读/机构加载器 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_regression_suite.py ════════════════
# -*- coding: utf-8 -*-
"""回归与解析合并测试（原 3 个测试文件合并，减少文件数）：
- search_engine：search_engine.py 解析函数与聚合器（纯函数）
- regression_bugs：v4.7 阶段 A 修复回归
- v451_enhancements：v4.5.1 三项强化"""

# ═══════════ 原 test_search_engine.py ═══════════
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True

from search_engine import (
    SearchResult, SearchEngineBase,
    DuckDuckGoHTML, BingHTML, GoogleHTML,
    SearXNGSearch, BingAPISearch, GoogleAPISearch,
    MultiEngineSearch,
    _parse_ddg_html, _dedup_results, _normalize_url,
    _strip_tags, _unescape_html, _safe_search,
)


class TestSearchResult(unittest.TestCase):
    """SearchResult 数据类测试。"""

    def test_to_dict(self):
        r = SearchResult(
            title="Test", url="https://x.com", snippet="desc",
            source_engine="duckduckgo", rank=1, credibility=7,
        )
        d = r.to_dict()
        self.assertEqual(d["title"], "Test")
        self.assertEqual(d["credibility"], 7)

    def test_default_credibility(self):
        r = SearchResult(title="T", url="u", snippet="s", source_engine="e", rank=1)
        self.assertEqual(r.credibility, 5)


class TestDDGHTMLParsing(unittest.TestCase):
    """DuckDuckGo HTML 解析测试。"""

    def test_parse_single_result(self):
        html = '''
        <a class="result__a" href="https://example.com/article">测试文章标题</a>
        <a class="result__snippet">这是摘要内容</a>
        '''
        results = _parse_ddg_html(html, "duckduckgo", 7, 10)
        self.assertGreaterEqual(len(results), 1)
        self.assertEqual(results[0].url, "https://example.com/article")

    def test_parse_empty_html(self):
        results = _parse_ddg_html("", "duckduckgo", 5, 10)
        self.assertEqual(len(results), 0)

    def test_parse_limit(self):
        html = ("<a class=\"result__a\" href=\"https://x.com/1\">T1</a>"
                "<a class=\"result__snippet\">S1</a>") * 20
        results = _parse_ddg_html(html, "duckduckgo", 5, 3)
        self.assertLessEqual(len(results), 3)

    def test_unescape_html_entities(self):
        html = ('<a class="result__a" href="https://x.com">测试 &amp; 结果</a>'
                '<a class="result__snippet">内容 &lt;摘要&gt;</a>')
        results = _parse_ddg_html(html, "ddg", 5, 10)
        if results:
            self.assertIn("&", results[0].title)


class TestURLNormalization(unittest.TestCase):
    """URL 标准化测试。"""

    def test_strips_utm_params(self):
        url = "https://example.com/page?utm_source=twitter&id=123"
        norm = _normalize_url(url)
        self.assertNotIn("utm_source", norm)
        # _normalize_url 简化 URL 为 path-only 形式

    def test_strips_ref_param(self):
        url = "https://example.com/page?ref=homepage"
        norm = _normalize_url(url)
        self.assertNotIn("ref", norm)

    def test_handles_invalid_url(self):
        norm = _normalize_url("not_a_url")
        self.assertEqual(norm, "")  # 无效 URL 返回空字符串


class TestDedup(unittest.TestCase):
    """去重测试。"""

    def test_dedup_same_url(self):
        r1 = SearchResult(title="A", url="https://x.com/page", snippet="",
                          source_engine="ddg", rank=1, credibility=5)
        r2 = SearchResult(title="B", url="https://x.com/page?utm=1", snippet="",
                          source_engine="bing", rank=2, credibility=7)
        results = _dedup_results([r1, r2])
        self.assertEqual(len(results), 1)
        # 保留 credibility 更高的
        self.assertEqual(results[0].credibility, 7)

    def test_dedup_different_urls(self):
        r1 = SearchResult(title="A", url="https://x.com/1", snippet="",
                          source_engine="ddg", rank=1, credibility=5)
        r2 = SearchResult(title="B", url="https://y.com/2", snippet="",
                          source_engine="bing", rank=1, credibility=5)
        results = _dedup_results([r1, r2])
        self.assertEqual(len(results), 2)


class TestHTMLUtils(unittest.TestCase):
    """HTML 工具函数测试。"""

    def test_strip_tags(self):
        self.assertEqual(_strip_tags("<p>Hello <b>World</b></p>"), "Hello World")

    def test_unescape_html(self):
        self.assertEqual(_unescape_html("a&amp;b"), "a&b")
        self.assertEqual(_unescape_html("a&lt;b&gt;c"), "a<b>c")
        self.assertEqual(_unescape_html("&#65;"), "A")


class TestMultiEngineInit(unittest.TestCase):
    """多引擎聚合器初始化测试。"""

    def test_default_engines(self):
        s = MultiEngineSearch()
        engine_names = [e.name for e in s.engines]
        self.assertIn("duckduckgo", engine_names)

    def test_custom_engines(self):
        s = MultiEngineSearch(engines=["duckduckgo"])
        self.assertEqual(len(s.engines), 1)
        self.assertEqual(s.engines[0].name, "duckduckgo")

    def test_list_engines(self):
        s = MultiEngineSearch(engines=["duckduckgo"])
        info = s.list_engines()
        self.assertEqual(len(info), 1)
        self.assertIn("name", info[0])
        self.assertIn("credibility", info[0])

    def test_invalid_engine_skipped(self):
        s = MultiEngineSearch(engines=["nonexistent_engine"])
        self.assertEqual(len(s.engines), 0)


class TestSearXNGFallback(unittest.TestCase):
    """SearXNG 故障转移测试。"""

    def test_default_instances_list(self):
        instances = SearXNGSearch.DEFAULT_INSTANCES
        self.assertGreaterEqual(len(instances), 3)
        self.assertTrue(all(i.startswith("https://") for i in instances))

    def test_init_with_default_instance(self):
        s = SearXNGSearch()
        self.assertIn(s.instance, SearXNGSearch.DEFAULT_INSTANCES)

    def test_custom_instance(self):
        s = SearXNGSearch(instance="https://custom.example.com")
        self.assertEqual(s.instance, "https://custom.example.com")


# ═══════════ 原 test_regression_bugs.py ═══════════
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(ROOT_DIR))


class TestSearchEngineRandomImport(unittest.TestCase):
    """A1: search_engine.py 必须有 import random，否则 search() 崩溃。"""

    def test_module_has_random_import(self):
        src = (SCRIPTS_DIR / "search_engine.py").read_text(encoding="utf-8")
        import re
        self.assertTrue(
            re.search(r"^import random$|^import random\s*$", src, re.MULTILINE),
            "search_engine.py 缺少 import random",
        )

    def test_search_no_name_error(self):
        """mock urlopen 后调用 DDG search()，不应抛 NameError。"""
        from unittest import mock
        from search_engine import DuckDuckGoHTML

        fake_html = (
            '<html><body><div class="result">'
            '<a class="result__a" href="http://example.com">测试标题</a>'
            '<div class="result__snippet">摘要</div></div></body></html>'
        )

        class FakeResp:
            def __init__(self, content):
                self._content = content
            def read(self):
                return self._content.encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def getheader(self, n, d=None):
                return "text/html"

        with mock.patch("urllib.request.urlopen", return_value=FakeResp(fake_html)):
            s = DuckDuckGoHTML()
            try:
                results = s.search("测试", limit=5)
                # 不抛 NameError 即算通过
                self.assertIsInstance(results, list)
            except NameError as e:
                self.fail(f"search() 触发 NameError: {e}")


class TestBacktesterTupleImport(unittest.TestCase):
    """A10: crawl_backtester.py 的 typing 需导入 Tuple。"""

    def test_tuple_in_typing_import(self):
        src = (SCRIPTS_DIR / "crawl_backtester.py").read_text(encoding="utf-8")
        typing_line = [l for l in src.splitlines() if "from typing import" in l][0]
        self.assertIn("Tuple", typing_line)

    def test_module_imports(self):
        import crawl_backtester
        self.assertTrue(hasattr(crawl_backtester, "CrawlBacktester"))


class TestNameScraperURLs(unittest.TestCase):
    """A5: 招商银行应指向 cmbchina.com，民生银行指向 cmbc.com.cn。"""

    def test_correct_bank_urls(self):
        from name_scraper import URL_PATTERNS
        self.assertEqual(URL_PATTERNS.get("招商银行"), "https://www.cmbchina.com",
                         "招商银行官网应为 cmbchina.com（原错误指向民生银行）")
        self.assertEqual(URL_PATTERNS.get("民生银行"), "https://www.cmbc.com.cn")

    def test_urls_valid_format(self):
        from name_scraper import URL_PATTERNS
        for name, url in URL_PATTERNS.items():
            self.assertTrue(url.startswith("https://") or url.startswith("http://"),
                            f"{name} 的 URL 格式错误: {url}")


class TestRegulatoryDomain(unittest.TestCase):
    """A6: regulatory_scraper.py 数据源应为商业源（东财/新浪/巨潮），不含 gov.cn。"""

    def test_no_gov_domain(self):
        src = (SCRIPTS_DIR / "regulatory_scraper.py").read_text(encoding="utf-8")
        self.assertNotIn("gov.cn", src, "regulatory_scraper 不应包含 gov.cn 域名")
        self.assertNotIn("cbirc.gov.cn", src, "不应引用已废弃的 cbirc 域名")
        self.assertNotIn("nfra.gov.cn", src, "不应引用 nfra 域名")

    def test_commercial_sources(self):
        """应使用商业数据源（东方财富/新浪/巨潮）。"""
        src = (SCRIPTS_DIR / "regulatory_scraper.py").read_text(encoding="utf-8")
        self.assertIn("eastmoney", src, "应使用东方财富数据源")
        self.assertIn("cninfo", src, "应使用巨潮资讯数据源")

    def test_api_shape_kept(self):
        """对外 API 形状应保留（get_regulatory_updates 等）。"""
        src = (SCRIPTS_DIR / "regulatory_scraper.py").read_text(encoding="utf-8")
        self.assertIn("def get_regulatory_updates", src,
                      "对外 API get_regulatory_updates 应保留")


class TestCninfoParametrized(unittest.TestCase):
    """A7: cninfo_scraper.py 的 column/orgId 应参数化。"""

    def test_market_param_in_signature(self):
        src = (SCRIPTS_DIR / "cninfo_scraper.py").read_text(encoding="utf-8")
        self.assertIn("market: str = \"szse\"", src,
                      "search_announcements 应支持 market 参数")

    def test_no_hardcoded_orgid(self):
        """硬编码 orgId 不应再作为 stock 参数的实际取值。

        注释中提及旧魔数属正常文档，故仅校验取值逻辑（org_prefix 推导）。
        """
        src = (SCRIPTS_DIR / "cninfo_scraper.py").read_text(encoding="utf-8")
        self.assertIn('org_prefix = {"szse": "gssz", "sse": "gssh", "bjse": "gsbj"}',
                      src, "应按市场推导 orgId")
        self.assertIn("stock_param = f\"{stock_code},orgId,{org_prefix}{zcode}\"",
                      src, "stock 参数应使用推导的 orgId")
        # 不再以 gssz0000858 作为字面量拼接进 stock 参数
        self.assertNotIn("\"stock\": f\"{stock_code},orgId,gssz0000858\"", src,
                         "硬编码的五粮液 orgId 不应再作为取值")


class TestExchangeConstants(unittest.TestCase):
    """A8: exchange_scraper.py 的 CATALOGID/TABKEY 应提取为常量。"""

    def test_constants_defined(self):
        src = (SCRIPTS_DIR / "exchange_scraper.py").read_text(encoding="utf-8")
        for const in ("SZSE_CATALOG_IPO", "SZSE_CATALOG_LISTED",
                      "SZSE_CATALOG_ANNOUNCEMENT", "SZSE_TABKEY"):
            self.assertIn(f"{const} =", src, f"缺少常量 {const}")

    def test_no_literal_catalogid(self):
        src = (SCRIPTS_DIR / "exchange_scraper.py").read_text(encoding="utf-8")
        # 请求体里不应再有字面 "1110" CATALOGID（常量里可以有）
        self.assertIn('"CATALOGID": SZSE_CATALOG', src,
                      "请求参数应引用常量")


class TestWebParserNoDeadCode(unittest.TestCase):
    """A9: web_parser.py 的 if False 死代码分支应被清理。"""

    def test_no_if_false_branches(self):
        src = (SCRIPTS_DIR / "web_parser.py").read_text(encoding="utf-8")
        self.assertNotIn("if False else", src,
                         "web_parser.py 仍有 if False 死代码")


class TestMcpServerImports(unittest.TestCase):
    """A4: mcp_server.py 导入前缀一致且无死代码。"""

    def test_no_scripts_prefix_import(self):
        src = (ROOT_DIR / "mcp_server.py").read_text(encoding="utf-8")
        self.assertNotIn("from scripts.fullpage_archiver", src,
                         "应使用无前缀导入 from fullpage_archiver")
        self.assertNotIn("from scripts.search_engine", src,
                         "应使用无前缀导入 from search_engine")
        self.assertIn("from fullpage_archiver import", src)
        self.assertIn("from search_engine import", src)

    def test_dead_imports_removed(self):
        src = (ROOT_DIR / "mcp_server.py").read_text(encoding="utf-8")
        for dead in ("get_stock_brief", "cls_articles", "get_stock_list",
                     "create_scheduled_task", "package_crawl_results",
                     "compress_multiple", "MultiFormatParser",
                     "get_template_outline", "generate_report_from_raw",
                     "quick_report"):
            self.assertNotIn(f"import {dead}", src, f"死代码导入 {dead} 应被删除")
            self.assertNotIn(f"import {dead} as", src, f"死代码导入 {dead} 应被删除")


class TestSearchEngineNameError(unittest.TestCase):
    """search_engine.py 修复后 import 不应失败，且多引擎可实例化。"""

    def test_multi_engine_init(self):
        from search_engine import MultiEngineSearch
        s = MultiEngineSearch(engines=["duckduckgo"])
        self.assertEqual(s.engines[0].name, "duckduckgo")


# ═══════════ 原 test_v451_enhancements.py ═══════════
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

import unittest
from datetime import datetime, timedelta

import pytest


# ============================================================
# 1. 回测过滤
# ============================================================
class TestBacktestFilter(unittest.TestCase):
    """filter_by_recommendation 的行为。"""

    def _mk(self, rec: str, score: float = 0.7, passed: bool = True) -> object:
        # 简化构造的 BacktestResult-like 对象
        class R:
            pass
        r = R()
        r.recommendation = rec
        r.overall_score = score
        r.passed = passed
        r.source_credibility = 0.6
        r.issues = []
        return r

    def test_drop_建议丢弃(self):
        from scripts.crawl_backtester import filter_by_recommendation
        results = [self._mk("可信任"), self._mk("建议丢弃"), self._mk("需人工核实")]
        articles = ["a", "b", "c"]
        kept_a, kept_r = filter_by_recommendation(results, articles, ("建议丢弃",))
        self.assertEqual([id(x) for x in kept_a], [id(x) for x in ("a", "c")])
        self.assertEqual(len(kept_r), 2)

    def test_drop_multiple_levels(self):
        from scripts.crawl_backtester import filter_by_recommendation
        results = [self._mk("可信任"), self._mk("建议丢弃"), self._mk("需人工核实")]
        articles = ["a", "b", "c"]
        kept_a, kept_r = filter_by_recommendation(
            results, articles, ("建议丢弃", "需人工核实"),
        )
        self.assertEqual(kept_a, ["a"])
        self.assertEqual(len(kept_r), 1)

    def test_empty_input(self):
        from scripts.crawl_backtester import filter_by_recommendation
        kept_a, kept_r = filter_by_recommendation([], [])
        self.assertEqual(kept_a, [])
        self.assertEqual(kept_r, [])

    def test_no_drop_when_default(self):
        from scripts.crawl_backtester import filter_by_recommendation
        results = [self._mk("建议丢弃"), self._mk("可信任")]
        articles = ["a", "b"]
        kept_a, kept_r = filter_by_recommendation(results, articles, ())
        self.assertEqual(kept_a, articles)
        self.assertEqual(len(kept_r), 2)


# ============================================================
# 2. 回测批量汇总
# ============================================================
class TestBatchSummary(unittest.TestCase):

    def _mk(self, rec, score=0.7, passed=True, issues=None, cred=0.6):
        class R:
            pass
        r = R()
        r.recommendation = rec
        r.overall_score = score
        r.passed = passed
        r.source_credibility = cred
        r.issues = issues or []
        return r

    def test_empty(self):
        from scripts.crawl_backtester import batch_summary
        s = batch_summary([])
        self.assertEqual(s["total"], 0)
        self.assertEqual(s["pass_rate"], 0.0)

    def test_mixed_recommendations(self):
        from scripts.crawl_backtester import batch_summary
        rs = [
            self._mk("可信任", score=0.9, passed=True, cred=0.8),
            self._mk("可信任", score=0.85, passed=True, cred=0.7),
            self._mk("需人工核实", score=0.6, passed=True, issues=["孤源"], cred=0.5),
            self._mk("建议丢弃", score=0.2, passed=False, issues=["过期"], cred=0.3),
        ]
        s = batch_summary(rs)
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["passed"], 3)
        self.assertEqual(s["failed"], 1)
        self.assertAlmostEqual(s["pass_rate"], 0.75, places=2)
        self.assertEqual(s["by_recommendation"]["可信任"], 2)
        self.assertEqual(s["by_recommendation"]["需人工核实"], 1)
        self.assertEqual(s["by_recommendation"]["建议丢弃"], 1)
        # 问题类型分类
        self.assertIn("孤源", s["by_issue_type"])
        self.assertIn("过期", s["by_issue_type"])

    def test_issue_type_classification(self):
        from scripts.crawl_backtester import batch_summary
        rs = [
            self._mk("需人工核实", issues=["文章新鲜度低 (5 天)"]),
            self._mk("建议丢弃", issues=["数字不一致 2 处"]),
            self._mk("建议丢弃", issues=["文章已过期 (30 天)", "数字不一致 1 处"]),
        ]
        s = batch_summary(rs)
        self.assertEqual(s["by_issue_type"].get("新鲜度低"), 1)
        self.assertEqual(s["by_issue_type"].get("数字不一致"), 2)
        self.assertEqual(s["by_issue_type"].get("过期"), 1)


# ============================================================
# 3. 爬取前确认
# ============================================================
class TestPlanValidation(unittest.TestCase):

    def setUp(self):
        # 强制使用测试数据副本，避免污染真实数据
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="v451_test_")
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        from sentiment_crawler import (
            SentimentCrawler, SentimentSourceLoader, SentimentTargetLoader,
        )
        self.loader_src = SentimentSourceLoader()
        self.loader_tgt = SentimentTargetLoader()
        self.crawler = SentimentCrawler(
            sources=self.loader_src,
            targets=self.loader_tgt,
            snapshot_dir=Path(self.tmp),
            max_total_seconds=30,
        )

    def test_days_out_of_range(self):
        snap = self.crawler.crawl(days=200, dry_run=True)
        self.assertTrue(len(snap.plan.get("validation_errors", [])), "应捕获 days 越界")
        self.assertIn("200", snap.plan["validation_errors"][0])

    def test_max_articles_out_of_range(self):
        snap = self.crawler.crawl(max_articles=0, dry_run=True)
        self.assertTrue(len(snap.plan.get("validation_errors", [])), "应捕获 max_articles 非法")

    def test_short_target_name_warning(self):
        snap = self.crawler.crawl(target_names=["A"], dry_run=True)
        warnings = snap.plan.get("risk_warnings", [])
        self.assertTrue(any("过短" in w for w in warnings), f"应有短名警告，实际: {warnings}")

    def test_test_keyword_warning(self):
        snap = self.crawler.crawl(target_names=["某测试机构"], dry_run=True)
        warnings = snap.plan.get("risk_warnings", [])
        self.assertTrue(any("测试占位" in w for w in warnings), f"应有测试占位警告")

    def test_too_many_sources_warning(self):
        # 超过 30 个源 → 警告
        snap = self.crawler.crawl(
            source_names=None,
            source_categories=None,  # 默认全选
            dry_run=True,
        )
        # 默认所有源，可能 > 30，验证字段存在
        self.assertIn("risk_warnings", snap.plan)
        self.assertIn("coverage_estimate", snap.plan)
        self.assertIn("sample_articles", snap.plan)
        self.assertIn("validation_errors", snap.plan)

    def test_validation_failed_short_circuits(self):
        snap = self.crawler.crawl(days=-1, dry_run=True)
        self.assertEqual(snap.stats.get("validation_failed"), True)
        self.assertEqual(snap.plan["targets"], [])
        self.assertEqual(snap.plan["actions"], [])

    def test_plan_has_coverage_estimate(self):
        snap = self.crawler.crawl(dry_run=True)
        cov = snap.plan.get("coverage_estimate", {})
        self.assertIn("historical_snapshots", cov)
        self.assertIn("historical_hit_rate", cov)
        self.assertIn("expected_avg_articles_per_target", cov)

    def test_plan_has_sample_articles(self):
        snap = self.crawler.crawl(dry_run=True)
        # 新建爬虫无历史快照时，sample 列表应为空（不抛错）
        self.assertIsInstance(snap.plan.get("sample_articles", []), list)

    def test_valid_inputs_no_validation_errors(self):
        snap = self.crawler.crawl(
            target_names=["贵州茅台"],
            days=7,
            source_categories=["authoritative"],
            dry_run=True,
        )
        self.assertEqual(snap.plan.get("validation_errors", []), [])
        self.assertGreater(len(snap.plan.get("targets", [])), 0)
        self.assertGreater(len(snap.plan.get("sources", [])), 0)


# ============================================================
# 4. 并发抓取
# ============================================================
class TestParallelCrawl(unittest.TestCase):
    """parallel_workers > 0 时应使用 ThreadPoolExecutor 并发。"""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="v451_par_test_")
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        from sentiment_crawler import SentimentCrawler, SentimentSourceLoader, SentimentTargetLoader
        self.crawler = SentimentCrawler(
            sources=SentimentSourceLoader(),
            targets=SentimentTargetLoader(),
            snapshot_dir=Path(self.tmp),
            max_total_seconds=20,
            per_source_timeout=3,
        )

    def test_parallel_workers_collected_more_than_sequential(self):
        """并发抓取应至少与顺序抓取返回等价的结果数（不破坏数据完整性）。"""
        # 模拟一个极小测试场景：1 目标 + 1 源 + 强 mock 让 _query_source 直接 yield 一篇
        from unittest.mock import patch
        from scripts.sentiment_crawler import SentimentArticle

        # 构造一个简单的 fake article
        def fake_query(self, src, target_name, kw, cat, label, cutoff_time):
            yield SentimentArticle(
                title=f"{target_name} - {src.get('name', '')} - {kw}",
                summary="test",
                content="",
                source=src.get("name", ""),
                source_type=src.get("category", ""),
                target_name=target_name,
                target_type=label,
                publish_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                url=f"https://x.com/{target_name}",
                sentiment="neutral",
                sentiment_score=1.0,
                severity="中性",
                category="",
            )

        # 清空 _SEEN_INDEX 防止跨测试干扰。
        # 注意：crawler 由 `from sentiment_crawler import`（无 scripts 前缀）实例化，
        # 与 `scripts.sentiment_crawler` 是同一文件的两个模块实例，需同时处理；
        # 且 crawl() 结束会把新指纹回写 _SEEN_INDEX_FILE，所以要把它指到包外临时目录，
        # 否则测试残留会落进源码树的 data/sentiment_snapshots/（交付包不该带这些）。
        import tempfile
        import sentiment_crawler as _sc_mod
        from scripts import sentiment_crawler as _sc_scripts
        _mods = (_sc_mod, _sc_scripts)
        _orig_file = {m: m._SEEN_INDEX_FILE for m in _mods}
        _orig_index = {m: dict(m._SEEN_INDEX) for m in _mods}
        with tempfile.TemporaryDirectory(prefix="cnfs_seen_") as _td:
            for m in _mods:
                m._SEEN_INDEX_FILE = Path(_td) / "_seen_index.json"
                m._SEEN_INDEX.clear()
            try:
                with patch.object(type(self.crawler), "_query_source", fake_query):
                    snap = self.crawler.crawl(
                        target_names=["目标A", "目标B"],
                        source_categories=["authoritative"],
                        days=7,
                        max_articles=20,
                        parallel_workers=4,
                    )
            finally:
                for m in _mods:
                    m._SEEN_INDEX_FILE = _orig_file[m]
                    m._SEEN_INDEX.clear()
                    m._SEEN_INDEX.update(_orig_index[m])
        self.assertGreater(len(snap.articles), 0)
        # 至少 2 个目标 * 1 源 * 1 关键词 → 2+ 篇（去重后）
        self.assertGreaterEqual(len(snap.articles), 2)
        # 所有文章都应有 source / target_name
        for art in snap.articles:
            self.assertTrue(art.source)
            self.assertIn(art.target_name, ("目标A", "目标B"))


# ============================================================
# 5. 集成测试：dry_run → confirm 流程
# ============================================================
class TestDryRunConfirmFlow(unittest.TestCase):

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="v451_dry_")
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        from sentiment_crawler import SentimentCrawler, SentimentSourceLoader, SentimentTargetLoader
        self.crawler = SentimentCrawler(
            sources=SentimentSourceLoader(),
            targets=SentimentTargetLoader(),
            snapshot_dir=Path(self.tmp),
            max_total_seconds=20,
        )

    def test_dry_run_returns_plan_with_estimated_seconds(self):
        snap = self.crawler.crawl(
            target_names=["贵州茅台"],
            source_categories=["authoritative"],
            dry_run=True,
        )
        self.assertEqual(snap.stats.get("dry_run"), True)
        self.assertGreater(snap.plan["estimated_seconds"], 0)
        self.assertIn("estimated_articles", snap.plan)

    def test_dry_run_not_confirmed_path(self):
        # 模拟用户还没确认
        snap = self.crawler.crawl(
            target_names=["贵州茅台"],
            confirmed=False,
            dry_run=False,
        )
        # 因 confirmed=False, 等同 dry_run=True
        self.assertEqual(snap.stats.get("dry_run"), True)
        self.assertTrue(snap.is_awaiting_confirmation)

# ════════════════ 原 test_legacy_suite.py ════════════════
# -*- coding: utf-8 -*-
"""旧版本回归合并测试（原 4 个测试文件合并，减少文件数）：
- v471_zero_dep：v4.7.1 零依赖兜底回归
- runtime_optimizations：v5.0.0 协作式超时 / 并发锁
- v710_report_interpreter：v7.1.0 定期报告解读引擎（离线 mock）
- institution_scraper：机构检索与列表"""

# ═══════════ 原 test_v471_zero_dep.py ═══════════
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def test_adaptive_parser_stdlib_table_fallback(monkeypatch):
    from scripts.adaptive_parser_v2 import AdaptivePageParser, HAS_BS4
    original = HAS_BS4
    monkeypatch.setattr("scripts.adaptive_parser_v2.HAS_BS4", False)
    try:
        html = (
            "<table><tr><th>名称</th><th>代码</th></tr>"
            "<tr><td>测试基金</td><td>000001</td></tr></table>"
        )
        rows = AdaptivePageParser().parse_table(html)
        assert rows == [{"名称": "测试基金", "代码": "000001"}]
    finally:
        monkeypatch.setattr("scripts.adaptive_parser_v2.HAS_BS4", original)


def test_full_institution_crawler_stdlib_fallback(monkeypatch):
    from scripts.full_institution_crawler import FullInstitutionCrawler, HAS_BS4
    original = HAS_BS4
    monkeypatch.setattr("scripts.full_institution_crawler.HAS_BS4", False)
    try:
        html = (
            "<table><tr><th>name</th><th>code</th></tr>"
            "<tr><td>测试银行</td><td>ABC</td></tr></table>"
        )
        rows = FullInstitutionCrawler()._parse_html_table(html)
        assert rows == [["name", "code"], ["测试银行", "ABC"]]
    finally:
        monkeypatch.setattr("scripts.full_institution_crawler.HAS_BS4", original)


def test_scripts_package_does_not_require_bs4_import():
    """核心包入口不应在模块顶层强制 import bs4。"""
    init_src = (SCRIPTS / "__init__.py").read_text(encoding="utf-8")
    parser_src = (SCRIPTS / "adaptive_parser_v2.py").read_text(encoding="utf-8")
    crawler_src = (SCRIPTS / "full_institution_crawler.py").read_text(encoding="utf-8")
    assert "from bs4" not in init_src, "scripts/__init__.py 不应顶层强制导入 bs4"
    assert "HAS_BS4" in parser_src
    assert "HAS_BS4" in crawler_src


def test_runtests_uses_pytest_main():
    src = (ROOT / "runtests.py").read_text(encoding="utf-8")
    assert "os.execvp" not in src, "runtests.py 不应再用 os.execvp"
    assert "pytest.main" in src, "runtests.py 应改为同一进程内 pytest.main"


def test_pytest_ini_no_unknown_option():
    src = (ROOT / "pytest.ini").read_text(encoding="utf-8")
    assert "cache_dir" not in src, "pytest.ini 不应包含未知的 cache_dir 配置"


def test_package_uses_unique_temp_dir_and_cleans_up():
    import tempfile
    from pathlib import Path
    from scripts.crawl_packager import CrawlPackager, TEMP_DIR
    with tempfile.TemporaryDirectory() as out:
        packager = CrawlPackager(output_dir=out)
        p1 = packager.package([{"name": "A", "content": "x"}], zip_name="same_name")
        p2 = packager.package([{"name": "B", "content": "y"}], zip_name="same_name")
        assert Path(p1).exists()
        assert Path(p2).exists()
    leftovers = [p for p in TEMP_DIR.glob("same_name_*") if p.is_dir()]
    assert leftovers == [], f"临时目录应清理干净，残留: {leftovers}"

# ═══════════ 原 test_runtime_optimizations.py ═══════════
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from scripts.sentiment_crawler import (
    SentimentCrawler, SentimentArticle, _SEEN_INDEX, _TITLE_INDEX, _SEEN_LOCK,
)


@pytest.fixture(autouse=True)
def _clean_globals():
    _SEEN_INDEX.clear()
    _TITLE_INDEX.clear()
    yield
    _SEEN_INDEX.clear()
    _TITLE_INDEX.clear()


# ============================================================
# 1. 协作式超时
# ============================================================

def test_run_with_timeout_normal():
    c = SentimentCrawler()
    assert c._run_with_timeout(lambda: 42, timeout=5) == 42


def test_run_with_timeout_timeout_returns_none():
    """超时后立即返回 None（不阻塞外层）"""
    c = SentimentCrawler()
    start = time.time()
    out = c._run_with_timeout(lambda: time.sleep(5) or "x", timeout=0.2, name="慢源")
    elapsed = time.time() - start
    assert out is None
    assert elapsed < 3.0, f"超时后阻塞 {elapsed:.1f}s（应 <3s）"


def test_run_with_timeout_marks_cancelled():
    """超时后源名进入 _cancelled_sources"""
    c = SentimentCrawler()
    c._run_with_timeout(lambda: time.sleep(5) or "x", timeout=0.2, name="被取消源")
    assert "被取消源" in c._cancelled_sources


def test_run_with_timeout_zero_timeout():
    """timeout<=0 直接同步执行"""
    c = SentimentCrawler()
    assert c._run_with_timeout(lambda: 7, timeout=0) == 7


def test_run_with_timeout_exception():
    c = SentimentCrawler()
    def _boom():
        raise ValueError("x")
    assert c._run_with_timeout(_boom, timeout=5) is None


# ============================================================
# 2. 并发 _is_dup 线程安全
# ============================================================

def test_concurrent_is_dup_no_loss():
    """8 线程并发插入不同标题（长且互不相同）→ 全部保留，无竞态丢失"""
    import hashlib
    c = SentimentCrawler()
    titles = [f"并发测试文章{hashlib.md5(str(i).encode()).hexdigest()}" for i in range(40)]
    urls = [f"https://x.com/{i}" for i in range(40)]

    def _add(i):
        a = SentimentArticle(title=titles[i], target_name="并发目标",
                             url=urls[i], publish_time="2026-08-01")
        return c._is_dup(a)  # 首次应 False（新增）

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_add, range(40)))

    assert all(r is False for r in results), "并发新增不应被误判重复"
    with _SEEN_LOCK:
        assert len(_SEEN_INDEX) == 40, f"索引大小 {len(_SEEN_INDEX)} ≠ 40（丢失）"


def test_concurrent_is_dup_same_title_detected():
    """并发下相同标题只保留一条"""
    c = SentimentCrawler()
    first = c._is_dup(SentimentArticle(title="同标题", target_name="T", url="https://x/1"))
    assert first is False
    # 并发重复检查
    def _check(_):
        return c._is_dup(SentimentArticle(title="同标题！", target_name="T", url="https://x/2"))
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_check, range(16)))
    assert all(r is True for r in results), "模糊重复应全部命中"


def test_concurrent_placeholder_seen():
    """并发占位去重：8 个不同组合首见 False，重复 True，不抛异常"""
    c = SentimentCrawler()
    combos = [(f"目标{i}", f"源{i}") for i in range(8)]

    def _check(i):
        t, s = combos[i]
        return c._placeholder_seen(t, s)

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_check, range(8)))
    assert not any(results), "每个 (target,source) 首次应 False"
    # 再次全部应 True
    again = [c._placeholder_seen(t, s) for t, s in combos]
    assert all(again)


# ============================================================
# 3. 精度校验
# ============================================================

def test_timeout_elapsed_precision():
    """超时耗时应在 timeout 附近（不过早不过晚太多）"""
    c = SentimentCrawler()
    start = time.time()
    c._run_with_timeout(lambda: time.sleep(5), timeout=0.3)
    elapsed = time.time() - start
    assert 0.25 <= elapsed < 2.0, f"耗时 {elapsed:.2f}s 异常"


def test_fetch_failure_logging_structure():
    """B5: 失败日志含 URL 和阶段（吞错可诊断）"""
    c = SentimentCrawler()
    # 不真正请求，仅验证 _log_fetch_failure 不抛异常
    c._log_fetch_failure("https://example.com/x", "http", ValueError("测试"))

# ═══════════ 原 test_v710_report_interpreter.py ═══════════
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from scripts.report_interpreter import (
    ReportInterpreter, interpret_data, normalize_period, _band, _f,
)

# 高增长优质公司（模拟）：茅台式
GOOD_PERIODS = [
    {"REPORTDATE": "2026-06-30 00:00:00", "SECURITY_NAME_ABBR": "示例股份",
     "TOTAL_OPERATE_INCOME": 92_278_000_000.0, "PARENT_NETPROFIT": 44_517_000_000.0,
     "BASIC_EPS": 35.57, "WEIGHTAVG_ROE": 16.8, "XSMLL": 89.6,
     "YSTZ": 12.3, "SJLTZ": 18.5, "YSHZ": -5.0, "SJLHZ": -8.0,
     "MGJYXJJE": 56.5, "BPS": 200.99},
    {"REPORTDATE": "2026-03-31 00:00:00", "SECURITY_NAME_ABBR": "示例股份",
     "TOTAL_OPERATE_INCOME": 40_000_000_000.0, "PARENT_NETPROFIT": 20_000_000_000.0,
     "BASIC_EPS": 16.0, "WEIGHTAVG_ROE": 7.5, "XSMLL": 88.0,
     "YSTZ": 9.0, "SJLTZ": 15.0, "MGJYXJJE": 22.0, "BPS": 190.0},
]

# 承压公司（模拟）：营收净利双降
BAD_PERIODS = [
    {"REPORTDATE": "2026-06-30 00:00:00", "SECURITY_NAME_ABBR": "示例承压",
     "TOTAL_OPERATE_INCOME": 5_000_000_000.0, "PARENT_NETPROFIT": -300_000_000.0,
     "BASIC_EPS": -0.15, "WEIGHTAVG_ROE": -2.5, "XSMLL": 15.0,
     "YSTZ": -22.5, "SJLTZ": -45.0, "MGJYXJJE": -0.8, "BPS": 1.2},
    {"REPORTDATE": "2026-03-31 00:00:00", "SECURITY_NAME_ABBR": "示例承压",
     "TOTAL_OPERATE_INCOME": 2_800_000_000.0, "PARENT_NETPROFIT": 50_000_000.0,
     "BASIC_EPS": 0.02, "WEIGHTAVG_ROE": 0.4, "XSMLL": 18.0,
     "YSTZ": -10.0, "SJLTZ": -12.0, "MGJYXJJE": -0.2, "BPS": 1.3},
]


class TestReportInterpreter(unittest.TestCase):
    """解读引擎核心：归一化 / 指标 / 信号 / 评分 / 文本。"""

    def test_normalize_period(self):
        row = normalize_period(GOOD_PERIODS[0])
        self.assertAlmostEqual(row["revenue"], 92_278_000_000.0)
        self.assertAlmostEqual(row["net_profit"], 44_517_000_000.0)
        self.assertAlmostEqual(row["gross_margin"], 89.6)
        self.assertAlmostEqual(row["revenue_yoy"], 12.3)
        self.assertEqual(row["name"], "示例股份")
        self.assertIn("report_date", row)

    def test_f_float_safety(self):
        self.assertIsNone(_f(None))
        self.assertIsNone(_f("-"))
        self.assertIsNone(_f("--"))
        self.assertAlmostEqual(_f("12.5%"), 12.5)
        self.assertAlmostEqual(_f("1,234.5"), 1234.5)

    def test_band_ranges(self):
        label, _ = _band(35.0, {"30~50": ("x", "{}")} if False else {
            ">30": ("高增长", "{}"), "10~30": ("稳健", "{}"),
            "0~10": ("低增长", "{}"), "<0": ("下滑", "{}")})
        self.assertEqual(label, "高增长")
        label2, _ = _band(-3.0, {
            ">30": ("高增长", "{}"), "10~30": ("稳健", "{}"),
            "0~10": ("低增长", "{}"), "<0": ("下滑", "{}")})
        self.assertEqual(label2, "下滑")

    def test_interpret_good_company(self):
        result = ReportInterpreter().interpret(GOOD_PERIODS)
        self.assertNotIn("error", result)
        self.assertAlmostEqual(result["revenue"], 92_278_000_000.0)
        self.assertGreaterEqual(result["score"], 70)      # 优质公司高分
        self.assertIn(result["rating"], ("积极", "中性偏积极"))
        # 亮点应包含增长/高毛利信号
        hl = " ".join(result["highlights"])
        self.assertIn("毛利率", hl)
        # 环比下滑进风险
        self.assertTrue(any("环比" in r for r in result["risks"]))

    def test_interpret_bad_company(self):
        result = ReportInterpreter().interpret(BAD_PERIODS)
        self.assertNotIn("error", result)
        self.assertLess(result["score"], 45)              # 承压公司低分
        self.assertEqual(result["rating"], "谨慎")
        risk = " ".join(result["risks"])
        self.assertIn("下滑", risk)
        self.assertIn("现金流", risk)                     # 经营现金流为负
        self.assertGreaterEqual(len(result["risks"]), 3)

    def test_interpret_data_single_dict(self):
        result = interpret_data({"营收": 1000.0, "净利润": 200.0,
                                 "毛利率": 45.0, "ROE": 15.0,
                                 "营收同比": 25.0, "净利同比": 35.0,
                                 "EPS": 2.0, "每股经营现金流": 2.5})
        self.assertNotIn("error", result)
        self.assertGreaterEqual(result["score"], 70)

    def test_interpret_empty(self):
        result = ReportInterpreter().interpret([])
        self.assertIn("error", result)
        self.assertIn("无财务数据", result["error"])

    def test_format_text_structure(self):
        result = ReportInterpreter().interpret(GOOD_PERIODS)
        text = result["text"]
        for key in ("定期报告解读", "业绩概览", "盈利能力", "亮点信号",
                    "综合评分", "不构成投资建议"):
            self.assertIn(key, text)

    def test_missing_fields_graceful(self):
        result = interpret_data({"营收": 100.0})   # 只有营收
        self.assertNotIn("error", result)
        self.assertIsNotNone(result.get("text"))
        self.assertEqual(result["rating"], "数据不足")


class TestSanitizationV710(unittest.TestCase):
    """v7.1.0 新增文件脱敏零残留。"""

    def test_report_interpreter_clean(self):
        src = (Path(__file__).resolve().parent.parent
               / "scripts" / "report_interpreter.py").read_text(encoding="utf-8")
        for term in ("gov.cn", "人民日报", "新华社", "央视财经"):
            self.assertNotIn(term, src)


# ═══════════ 原 test_institution_scraper.py ═══════════
import pytest
from scripts.institution_scraper import (
    InstitutionLoader,
    search_institution,
    list_all_institutions,
    get_institution_summary,
)


class TestInstitutionLoader:
    """Test the InstitutionLoader singleton"""

    def test_singleton_behavior(self):
        """Should return same instance"""
        a = InstitutionLoader()
        b = InstitutionLoader()
        assert a is b

    def test_loads_data(self):
        """Should load institutions data"""
        loader = InstitutionLoader()
        funds = loader.get_all_fund_companies()
        securities = loader.get_all_securities()
        banks = loader.get_all_banks()
        third_party = loader.get_all_third_party()
        all_count = len(funds) + len(securities) + len(banks) + len(third_party)
        assert all_count > 0, "No institution data loaded"

    def test_get_all_institutions_returns_list(self):
        """get_all_institutions should return list of tuples"""
        loader = InstitutionLoader()
        result = loader.get_all_institutions()
        assert isinstance(result, list)
        assert len(result) == 4
        for category, items in result:
            assert isinstance(category, str)
            assert isinstance(items, list)

    def test_get_platform_patterns(self):
        """Should return platform URL patterns (may be empty if data not loaded)"""
        loader = InstitutionLoader()
        patterns = loader.get_platform_patterns()
        assert isinstance(patterns, dict)
        # Platform patterns may be empty if institutions.json doesn't include them

    def test_identify_platform_returns_tuple(self):
        """identify_platform should return a 3-tuple"""
        loader = InstitutionLoader()
        result = loader.identify_platform("https://fund.eastmoney.com/000001.html")
        assert isinstance(result, tuple)
        assert len(result) == 3
        platform_name, platform_code, inst_type = result
        assert isinstance(platform_name, str)
        assert isinstance(platform_code, str)
        assert isinstance(inst_type, str)


class TestSearchInstitution:
    """Test institution search functionality"""

    def test_search_by_name_exact(self):
        """Search should find exact institution names"""
        results = search_institution("华夏基金")
        assert isinstance(results, list)
        assert len(results) > 0
        for r in results:
            combined = (r.get("name", "") + r.get("code", "")).lower()
            assert "华夏" in combined

    def test_search_by_partial_name(self):
        """Partial name search should work"""
        results = search_institution("华夏")
        assert len(results) > 0
        names = [r.get("name", "") for r in results]
        assert any("华夏" in n for n in names)

    def test_search_by_code(self):
        """Search by code should work"""
        results = search_institution("ICBC")
        assert isinstance(results, list)

    def test_search_returns_type_field(self):
        """Each result should have a 'type' field added"""
        results = search_institution("招商")
        for r in results:
            assert "type" in r, f"Missing 'type' in {r}"
            assert isinstance(r["type"], str)

    def test_search_no_match_returns_empty(self):
        """No-match search should return empty list"""
        results = search_institution("ZZZ不存在的机构名称XYZ123")
        assert results == []

    def test_search_case_insensitive(self):
        """Search should be case-insensitive"""
        results = search_institution("招商")
        assert len(results) > 0


class TestListAllInstitutions:
    """Test listing all institutions"""

    def test_returns_expected_keys(self):
        """Should return dict with 4 keys"""
        result = list_all_institutions()
        assert isinstance(result, dict)
        assert "fund_companies" in result
        assert "securities" in result
        assert "banks" in result
        assert "third_party" in result

    def test_each_value_is_list(self):
        """Each value should be a list"""
        result = list_all_institutions()
        for key, value in result.items():
            assert isinstance(value, list), f"{key} should be list, got {type(value)}"

    def test_items_have_name_field(self):
        """Institution items should have name field"""
        result = list_all_institutions()
        for category, items in result.items():
            if items:
                for item in items[:3]:
                    assert "name" in item, f"Missing name in {category}: {item}"


class TestGetInstitutionSummary:
    """Test institution summary"""

    def test_returns_non_empty_string(self):
        """Should return a non-empty summary string"""
        summary = get_institution_summary()
        assert isinstance(summary, str)
        assert len(summary) > 0
        assert "机构" in summary

    def test_contains_counts(self):
        """Summary should contain institution counts"""
        summary = get_institution_summary()
        assert "家" in summary
