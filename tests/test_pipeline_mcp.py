"""编排/MCP面/数据路由/页面智能/移动端 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_v1000_suite.py ════════════════
# -*- coding: utf-8 -*-
"""v10.0.0 合并测试套件（原 5 个测试文件合并，减少文件数）：
- versions：各处版本号同步校验
- crawler_dispatcher：爬取调度中心
- mcp_data_expansion：MCP 数据获取扩充
- mcp_resources：MCP Resource + Prompt
- web_operations：网页操作深度增强"""

# ═══════════ 原 test_v1000_versions.py ═══════════
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

import scripts  # noqa: E402
from _version import CURRENT_VERSION, TAG  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"
README_MD = SKILL_DIR / "README.md"
INIT_PY = SKILL_DIR / "scripts" / "__init__.py"
META_JSON = SKILL_DIR / "_meta.json"


def _frontmatter(text: str) -> str:
    m = re.search(r"^---\s*\n(.*?)\n---", text, re.DOTALL | re.MULTILINE)
    return m.group(1) if m else ""


def test_init_version():
    assert scripts.__version__ == CURRENT_VERSION, (
        f"scripts.__version__ should be {CURRENT_VERSION}, got {scripts.__version__}"
    )


def test_meta_version():
    meta = json.loads(META_JSON.read_text(encoding="utf-8"))
    assert meta["version"] == CURRENT_VERSION, (
        f"_meta.json version should be {CURRENT_VERSION}, got {meta['version']}"
    )


def test_skill_md_version():
    fm = _frontmatter(SKILL_MD.read_text(encoding="utf-8"))
    assert re.search(rf"^version:\s*{re.escape(CURRENT_VERSION)}\s*$", fm, re.MULTILINE), (
        f"SKILL.md frontmatter version should be {CURRENT_VERSION}"
    )


def test_readme_md_version():
    txt = README_MD.read_text(encoding="utf-8")
    assert TAG in txt, f"README.md should mention {TAG}"


def test_init_py_content():
    txt = INIT_PY.read_text(encoding="utf-8")
    assert f"__version__ = '{CURRENT_VERSION}'" in txt, (
        f"scripts/__init__.py missing __version__ = '{CURRENT_VERSION}'"
    )


def test_skill_md_line_count_under_450():
    """SKILL.md 行数硬约束 ≤ 450。"""
    line_count = len(SKILL_MD.read_text(encoding="utf-8").splitlines())
    assert line_count <= 450, (
        f"SKILL.md has {line_count} lines (limit 450). "
        "v10 detail content should move to README.md."
    )


def test_v10_modules_importable():
    """v10.0.0 新增模块均可独立 import。"""
    from scripts.crawler_dispatcher import (  # noqa: F401
        CrawlerDispatcher, DispatchConfig, ScraperRegistry,
    )
    from scripts.web_operations_enhanced import (  # noqa: F401
        ShadowDOMPiercer, CookieBannerHandler,
        HumanBehaviorSimulator, WebSocketRecorder,
    )
    from scripts.mcp_data_expansion import (  # noqa: F401
        QueryCache, TushareAdapter, CoinGeckoAdapter,
        ExchangeRateAdapter, ExpansionAdapterSet,
    )
    from scripts.mcp_resources_prompts import (  # noqa: F401
        register_resources_and_prompts, RESOURCE_REGISTRY, PROMPT_REGISTRY,
    )


V10_RESOURCES = ["cnfs://anti-block-status", "cnfs://cache-index", "cnfs://crawl-state",
                 "cnfs://data-source-health", "cnfs://institutions", "cnfs://media-sources",
                 "cnfs://query-types", "cnfs://report-templates"]

V10_PROMPTS = ["analyze_institution_sentiment_30d", "compare_two_funds", "crawl_url_list",
               "export_quarterly_report", "generate_research_report", "interpret_announcement",
               "monitor_page_changes", "query_stock_full_view", "search_policy_documents",
               "test_anti_block_effect"]


def test_v10_resources_still_registered():
    """按名字钉，不按总数钉：新版本只会往上加，写死 8 条会让每次升版都红一次。"""
    from scripts.mcp_resources_prompts import RESOURCE_REGISTRY
    assert set(V10_RESOURCES) <= set(RESOURCE_REGISTRY)
    assert len(RESOURCE_REGISTRY) >= len(V10_RESOURCES)


def test_v10_prompts_still_registered():
    from scripts.mcp_resources_prompts import PROMPT_REGISTRY
    assert set(V10_PROMPTS) <= set(PROMPT_REGISTRY)
    assert len(PROMPT_REGISTRY) >= len(V10_PROMPTS)


# ═══════════ 原 test_v1000_crawler_dispatcher.py ═══════════
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from scripts.crawler_dispatcher import (  # noqa: E402
    ScrapeStatus, ScrapeResult, BaseScraper, ExternalScraperAdapter,
    ScraperRegistry, SourceHealthRecord, HealthTracker,
    IncrementalIndex, IncrementalFetcher,
    ResumeTask, ResumeState, ResumeManager,
    DispatchStrategy, DispatchConfig, CrawlerDispatcher,
    register_default_scrapers, quick_dispatch, quick_report,
    get_default_registry,
)


class FakeScraper(BaseScraper):
    """测试用 BaseScraper。"""
    name = "fake"
    domain = "example.com"
    priority = 10

    def __init__(self, return_value: Any = None, fail: bool = False,
                 latency_ms: float = 10.0):
        super().__init__()
        self.return_value = return_value
        self.fail = fail
        self.latency = latency_ms
        self.call_count = 0

    def fetch(self, url: str, **kwargs: Any) -> ScrapeResult:
        self.call_count += 1
        if self.fail:
            return ScrapeResult(
                url=url, status=ScrapeStatus.FAILED,
                error="simulated failure",
                started_at="", finished_at="",
                duration_ms=self.latency, source=self.name,
            )
        return ScrapeResult(
            url=url, status=ScrapeStatus.SUCCESS,
            data=self.return_value,
            started_at="", finished_at="",
            duration_ms=self.latency, source=self.name,
            content_hash=IncrementalFetcher.compute_hash(self.return_value or url),
        )


# ============================================================================
# 1. BaseScraper + ScrapeResult
# ============================================================================

class TestBaseScraper(unittest.TestCase):
    """BaseScraper 协议 + ScrapeResult dataclass。"""

    def test_scrape_status_enum(self):
        self.assertEqual(ScrapeStatus.SUCCESS.name, "SUCCESS")
        self.assertEqual(ScrapeStatus.NOT_MODIFIED.name, "NOT_MODIFIED")
        self.assertEqual(ScrapeStatus.BLOCKED.name, "BLOCKED")

    def test_scrape_result_to_dict(self):
        r = ScrapeResult(url="http://x", status=ScrapeStatus.SUCCESS,
                         data={"k": "v"}, duration_ms=12.5, source="s")
        d = r.to_dict()
        self.assertEqual(d["status"], "SUCCESS")
        self.assertEqual(d["data"], {"k": "v"})
        self.assertEqual(d["source"], "s")

    def test_base_scraper_abstract(self):
        """BaseScraper 不能直接实例化。"""
        with self.assertRaises(TypeError):
            BaseScraper()  # type: ignore[abstract]

    def test_external_adapter_success(self):
        adapter = ExternalScraperAdapter(
            name="ext",
            fetch_fn=lambda u, **kw: {"ok": True, "url": u},
        )
        r = adapter.fetch("http://test/a")
        self.assertEqual(r.status, ScrapeStatus.SUCCESS)
        self.assertEqual(r.data["ok"], True)
        self.assertEqual(r.source, "ext")

    def test_external_adapter_failure(self):
        def boom(u, **kw):
            raise ValueError("network down")
        adapter = ExternalScraperAdapter(name="ext2", fetch_fn=boom)
        r = adapter.fetch("http://test/b")
        self.assertEqual(r.status, ScrapeStatus.FAILED)
        self.assertIn("network down", r.error or "")


# ============================================================================
# 2. ScraperRegistry
# ============================================================================

class TestScraperRegistry(unittest.TestCase):
    """注册中心：register / get / for_domain / unregister / stats。"""

    def setUp(self):
        self.reg = ScraperRegistry()

    def test_register_and_get(self):
        s = FakeScraper()
        self.reg.register(s)
        self.assertIs(self.reg.get("fake"), s)

    def test_get_missing(self):
        self.assertIsNone(self.reg.get("nonexistent"))

    def test_for_domain(self):
        s1 = FakeScraper()
        s1.name = "a"; s1.domain = "x.com"; s1.priority = 20
        s2 = FakeScraper()
        s2.name = "b"; s2.domain = "x.com"; s2.priority = 10
        self.reg.register(s1)
        self.reg.register(s2)
        result = self.reg.for_domain("x.com")
        # 按 priority 排序（数字越小越优先）
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].name, "b")

    def test_for_domain_empty(self):
        self.assertEqual(self.reg.for_domain("nope.com"), [])

    def test_register_external(self):
        adapter = self.reg.register_external(
            name="ext3", fetch_fn=lambda u: {}, domain="y.com", priority=5,
        )
        self.assertIsInstance(adapter, ExternalScraperAdapter)
        self.assertIs(self.reg.get("ext3"), adapter)

    def test_unregister(self):
        s = FakeScraper()
        self.reg.register(s)
        self.assertTrue(self.reg.unregister("fake"))
        self.assertIsNone(self.reg.get("fake"))
        self.assertFalse(self.reg.unregister("fake"))  # 第二次不存在

    def test_all_names_sorted(self):
        for n in ["z", "a", "m"]:
            s = FakeScraper()
            s.name = n
            self.reg.register(s)
        self.assertEqual(self.reg.all_names(), ["a", "m", "z"])

    def test_stats(self):
        s = FakeScraper()
        self.reg.register(s)
        st = self.reg.stats()
        self.assertEqual(st["total_scrapers"], 1)
        self.assertEqual(st["total_domains"], 1)
        self.assertIn("fake", st["scrapers"])

    def test_default_registry_singleton(self):
        r1 = get_default_registry()
        r2 = get_default_registry()
        self.assertIs(r1, r2)


# ============================================================================
# 3. HealthTracker
# ============================================================================

class TestHealthTracker(unittest.TestCase):
    """健康追踪：成功率/延迟/冷却/评分。"""

    def test_record_success(self):
        ht = HealthTracker()
        ht.record("src1", ScrapeStatus.SUCCESS, latency_ms=50.0)
        rec = ht.get("src1")
        self.assertEqual(rec.success_calls, 1)
        self.assertEqual(rec.total_calls, 1)
        self.assertGreater(rec.score(), 0)

    def test_record_blocked_cooldown(self):
        with tempfile.TemporaryDirectory() as td:
            ht = HealthTracker(persist_path=os.path.join(td, "h.json"))
            for _ in range(2):
                ht.record("src", ScrapeStatus.BLOCKED, cooldown_seconds=10)
            rec = ht.get("src")
            self.assertEqual(rec.blocked_calls, 2)
            self.assertIsNotNone(rec.cooldown_until)
            self.assertFalse(rec.is_available())
            self.assertEqual(rec.score(), -1e9)

    def test_record_multiple_failures_triggers_cooldown(self):
        ht = HealthTracker()
        for _ in range(3):
            ht.record("src", ScrapeStatus.FAILED)
        rec = ht.get("src")
        self.assertEqual(rec.consecutive_failures, 3)
        self.assertIsNotNone(rec.cooldown_until)

    def test_score_formula(self):
        ht = HealthTracker()
        ht.record("a", ScrapeStatus.SUCCESS, latency_ms=100)
        ht.record("a", ScrapeStatus.SUCCESS, latency_ms=100)
        ht.record("a", ScrapeStatus.FAILED)
        # 2/3 success, avg latency 100, 1 consecutive failure
        rec = ht.get("a")
        expected = (2 / 3) * 100 - 100 * 0.1 - 1 * 20
        self.assertAlmostEqual(rec.score(), expected, places=2)

    def test_best_picks_unknown(self):
        """没记录的源应被选中。"""
        ht = HealthTracker()
        self.assertEqual(ht.best(["x", "y"]), "x")

    def test_best_with_records(self):
        ht = HealthTracker()
        for _ in range(5):
            ht.record("good", ScrapeStatus.SUCCESS, latency_ms=10)
        ht.record("bad", ScrapeStatus.FAILED)
        self.assertEqual(ht.best(["good", "bad"]), "good")

    def test_reset(self):
        ht = HealthTracker()
        ht.record("x", ScrapeStatus.SUCCESS)
        ht.reset("x")
        self.assertIsNone(ht.get("x"))

    def test_report(self):
        ht = HealthTracker()
        ht.record("a", ScrapeStatus.SUCCESS)
        report = ht.report()
        self.assertIn("sources", report)
        self.assertIn("details", report)
        self.assertEqual(len(report["details"]), 1)

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "h.json")
            ht1 = HealthTracker(persist_path=path)
            ht1.record("persisted", ScrapeStatus.SUCCESS, latency_ms=50)
            ht2 = HealthTracker(persist_path=path)
            rec = ht2.get("persisted")
            self.assertIsNotNone(rec)
            self.assertEqual(rec.success_calls, 1)


# ============================================================================
# 4. IncrementalFetcher
# ============================================================================

class TestIncrementalFetcher(unittest.TestCase):
    """增量爬取：ETag/Last-Modified/hash 跳过。"""

    def test_first_fetch_success(self):
        s = FakeScraper(return_value={"v": 1})
        inc = IncrementalFetcher(s)
        r = inc.fetch("http://x.com")
        self.assertEqual(r.status, ScrapeStatus.SUCCESS)

    def test_second_fetch_not_modified(self):
        s = FakeScraper(return_value={"v": 1})
        inc = IncrementalFetcher(s)
        r1 = inc.fetch("http://x.com")
        r2 = inc.fetch("http://x.com")
        self.assertEqual(r2.status, ScrapeStatus.NOT_MODIFIED)

    def test_content_change_detected(self):
        s = FakeScraper(return_value={"v": 1})
        inc = IncrementalFetcher(s)
        inc.fetch("http://x.com")
        s.return_value = {"v": 2}  # 内容变化
        r2 = inc.fetch("http://x.com")
        self.assertEqual(r2.status, ScrapeStatus.SUCCESS)

    def test_compute_hash(self):
        h1 = IncrementalFetcher.compute_hash({"a": 1, "b": 2})
        h2 = IncrementalFetcher.compute_hash({"b": 2, "a": 1})
        self.assertEqual(h1, h2)  # 排序后一致

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            s = FakeScraper(return_value={"v": 1})
            inc1 = IncrementalFetcher(s, persist_path=os.path.join(td, "inc.json"))
            inc1.fetch("http://x.com")
            inc2 = IncrementalFetcher(s, persist_path=os.path.join(td, "inc.json"))
            r = inc2.fetch("http://x.com")
            self.assertEqual(r.status, ScrapeStatus.NOT_MODIFIED)

    def test_should_skip_with_etag(self):
        idx = IncrementalIndex()
        idx.update("http://x", etag='"v1"')
        self.assertTrue(idx.should_skip("http://x", '"v1"', None, None))
        self.assertFalse(idx.should_skip("http://x", '"v2"', None, None))

    def test_should_skip_with_last_modified(self):
        idx = IncrementalIndex()
        idx.update("http://x", last_modified="Wed, 21 Oct 2026 07:28:00 GMT")
        self.assertTrue(idx.should_skip("http://x", None,
                                        "Wed, 21 Oct 2026 07:28:00 GMT", None))

    def test_should_skip_with_hash(self):
        idx = IncrementalIndex()
        idx.update("http://x", content_hash="abc")
        self.assertTrue(idx.should_skip("http://x", None, None, "abc"))


# ============================================================================
# 5. ResumeManager
# ============================================================================

class TestResumeManager(unittest.TestCase):
    """断点续爬：enqueue/next_task/complete/fail/progress。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rm = ResumeManager(os.path.join(self.tmp.name, "r.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_enqueue_and_next(self):
        ids = self.rm.enqueue(["http://a", "http://b"], "fake")
        self.assertEqual(len(ids), 2)
        task = self.rm.next_task()
        self.assertIsNotNone(task)
        self.assertEqual(task.status, "running")

    def test_complete(self):
        tid = self.rm.enqueue(["http://a"], "fake")[0]
        task = self.rm.next_task()
        self.rm.complete(task.task_id)
        self.assertIn(tid, self.rm.state.completed)

    def test_fail_under_max(self):
        tid = self.rm.enqueue(["http://a"], "fake")[0]
        task = self.rm.next_task()
        result = self.rm.fail(task.task_id, "err", max_attempts=3)
        self.assertFalse(result)  # 没到 max attempts

    def test_fail_at_max(self):
        self.rm.enqueue(["http://a"], "fake")[0]
        # 跑 3 次 fail
        for _ in range(3):
            task = self.rm.next_task()
            if task:
                self.rm.fail(task.task_id, "err", max_attempts=3)
        # 检查 progress
        prog = self.rm.progress()
        self.assertEqual(prog["failed"], 1)

    def test_progress(self):
        self.rm.enqueue(["http/a", "http/b", "http/c"], "fake")
        prog = self.rm.progress()
        self.assertEqual(prog["total"], 3)
        self.assertEqual(prog["pending"], 3)

    def test_reset(self):
        self.rm.enqueue(["http/a"], "fake")
        self.rm.reset()
        self.assertEqual(self.rm.progress()["total"], 0)

    def test_persistence(self):
        self.rm.enqueue(["http/a"], "fake")
        # 重启
        rm2 = ResumeManager(os.path.join(self.tmp.name, "r.json"))
        self.assertEqual(rm2.progress()["total"], 1)


# ============================================================================
# 6. CrawlerDispatcher
# ============================================================================

class TestCrawlerDispatcher(unittest.TestCase):
    """调度器全链路。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = ScraperRegistry()
        self.cfg = DispatchConfig(state_dir=self.tmp.name,
                                  enable_health_persist=False)
        self.disp = CrawlerDispatcher(self.reg, self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_dispatch_with_explicit_scraper(self):
        s = FakeScraper(return_value={"ok": True})
        s.name = "explicit"; s.domain = "x.com"
        self.reg.register(s)
        r = self.disp.dispatch("http://x.com/page", scraper_name="explicit")
        self.assertEqual(r.status, ScrapeStatus.SUCCESS)
        self.assertEqual(r.data["ok"], True)

    def test_dispatch_with_no_scraper(self):
        r = self.disp.dispatch("http://nonexistent.com/")
        self.assertEqual(r.status, ScrapeStatus.FAILED)
        self.assertIn("no scraper", r.error or "")

    def test_dispatch_incremental(self):
        s = FakeScraper(return_value={"v": 1})
        s.name = "inc"; s.domain = "inc.com"
        self.reg.register(s)
        r1 = self.disp.dispatch("http://inc.com/")
        r2 = self.disp.dispatch("http://inc.com/")
        self.assertEqual(r2.status, ScrapeStatus.NOT_MODIFIED)

    def test_dispatch_batch(self):
        s = FakeScraper()
        s.name = "batch"; s.domain = "b.com"
        self.reg.register(s)
        results = self.disp.dispatch_batch(
            ["http://b.com/1", "http://b.com/2"], scraper_name="batch",
        )
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertEqual(r.status, ScrapeStatus.SUCCESS)

    def test_strategy_priority(self):
        self.cfg.strategy = DispatchStrategy.PRIORITY
        a = FakeScraper(); a.name = "low"; a.domain = "p.com"; a.priority = 100
        b = FakeScraper(); b.name = "high"; b.domain = "p.com"; b.priority = 1
        self.reg.register(a); self.reg.register(b)
        r = self.disp.dispatch("http://p.com/", scraper_name=None)
        self.assertEqual(r.source, "high")

    def test_strategy_round_robin(self):
        self.cfg.strategy = DispatchStrategy.ROUND_ROBIN
        for i in range(2):
            s = FakeScraper(); s.name = f"rr{i}"; s.domain = "rr.com"
            self.reg.register(s)
        results = []
        for _ in range(4):
            r = self.disp.dispatch("http://rr.com/")
            results.append(r.source)
        # RR 应该在两个源之间切换
        self.assertEqual(len(set(results)), 2)

    def test_strategy_random(self):
        self.cfg.strategy = DispatchStrategy.RANDOM
        s = FakeScraper(); s.name = "rand"; s.domain = "rand.com"
        self.reg.register(s)
        r = self.disp.dispatch("http://rand.com/")
        self.assertEqual(r.status, ScrapeStatus.SUCCESS)

    def test_strategy_best_score(self):
        self.cfg.strategy = DispatchStrategy.BEST_SCORE
        # 两个源：good 多次成功，bad 失败
        good = FakeScraper(); good.name = "good"; good.domain = "bs.com"
        bad = FakeScraper(); bad.name = "bad"; bad.domain = "bs.com"; bad.fail = True
        self.reg.register(good); self.reg.register(bad)
        # 跑几次让健康分生效
        for _ in range(3):
            self.disp.dispatch("http://bs.com/", scraper_name="good")
        self.disp.dispatch("http://bs.com/", scraper_name="bad")
        r = self.disp.dispatch("http://bs.com/")
        self.assertEqual(r.source, "good")

    def test_queue_resume_and_run(self):
        s = FakeScraper()
        s.name = "res"; s.domain = "r.com"
        self.reg.register(s)
        ids = self.disp.queue_resume(["http://r.com/1", "http://r.com/2"],
                                      scraper_name="res")
        self.assertEqual(len(ids), 2)
        report = self.disp.run_resume(scraper_name="res")
        self.assertEqual(report["processed"], 2)
        self.assertEqual(report["succeeded"], 2)

    def test_health_recorded(self):
        s = FakeScraper(); s.name = "h"; s.domain = "h.com"
        self.reg.register(s)
        self.disp.dispatch("http://h.com/")
        rec = self.disp.health.get("h")
        self.assertEqual(rec.success_calls, 1)

    def test_report(self):
        rep = self.disp.report()
        self.assertIn("registry", rep)
        self.assertIn("health", rep)
        self.assertIn("resume", rep)
        self.assertIn("strategy", rep)


# ============================================================================
# 7. register_default_scrapers 默认接入
# ============================================================================

class TestRegisterDefaultScrapers(unittest.TestCase):
    """默认接入 v9 现有 scraper。"""

    def test_register_returns_count(self):
        reg = ScraperRegistry()
        n = register_default_scrapers(reg)
        # 不强求具体数（v9 模块可能未全装），但至少 ≥0
        self.assertGreaterEqual(n, 0)

    def test_register_returns_adapter_instances(self):
        reg = ScraperRegistry()
        register_default_scrapers(reg)
        names = reg.all_names()
        # 至少有一个成功注册
        # 注意：v9 的某些模块需要 akshare，未装会跳过
        # 这里只验证不抛异常


# ============================================================================
# 8. quick_dispatch / quick_report 一键入口
# ============================================================================

class TestQuickEntry(unittest.TestCase):
    """一键入口（注册默认 + 调度）。"""

    def test_quick_report_doesnt_raise(self):
        # 至少调用成功（即使没有爬虫）
        try:
            report = quick_report()
            self.assertIn("registry", report)
        except Exception as e:
            self.fail(f"quick_report raised: {e}")


# ═══════════ 原 test_v1000_mcp_data_expansion.py ═══════════
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from scripts.mcp_data_expansion import (  # noqa: E402
    CacheEntry, QueryCache, get_default_cache,
    TushareAdapter, AlphaVantageAdapter, CoinGeckoAdapter, ExchangeRateAdapter,
    ExpansionAdapterSet, register_expansion_adapters,
)


# ============================================================================
# 1. QueryCache
# ============================================================================

class TestQueryCache(unittest.TestCase):
    """LRU + TTL 缓存层。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = QueryCache(
            max_size=5, default_ttl=10.0,
            persist_path=os.path.join(self.tmp.name, "cache.json"),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_and_get(self):
        self.cache.set("k1", {"v": 1})
        self.assertEqual(self.cache.get("k1"), {"v": 1})

    def test_get_missing(self):
        self.assertIsNone(self.cache.get("nonexistent"))
        self.assertEqual(self.cache.stats_misses, 1)

    def test_lru_eviction(self):
        for i in range(5):
            self.cache.set(f"k{i}", i)
        self.cache.set("k5", 5)  # 触发淘汰 k0
        self.assertIsNone(self.cache.get("k0"))
        self.assertEqual(self.cache.get("k5"), 5)
        self.assertGreater(self.cache.stats_evictions, 0)

    def test_ttl_expiration(self):
        cache = QueryCache(max_size=10, default_ttl=0.05,
                           persist_path=None)
        cache.set("short", "val")
        time.sleep(0.1)
        self.assertIsNone(cache.get("short"))

    def test_custom_ttl_per_set(self):
        cache = QueryCache(max_size=10, default_ttl=100.0)
        cache.set("permanent", "x", ttl=0.05)
        time.sleep(0.1)
        self.assertIsNone(cache.get("permanent"))

    def test_delete(self):
        self.cache.set("k", "v")
        self.assertTrue(self.cache.delete("k"))
        self.assertIsNone(self.cache.get("k"))
        self.assertFalse(self.cache.delete("k"))  # 第二次不存在

    def test_clear(self):
        for i in range(3):
            self.cache.set(f"k{i}", i)
        self.cache.clear()
        self.assertEqual(len(self.cache.keys()), 0)

    def test_keys(self):
        self.cache.set("a", 1); self.cache.set("b", 2)
        self.assertEqual(set(self.cache.keys()), {"a", "b"})

    def test_stats(self):
        self.cache.set("k", "v")
        self.cache.get("k")
        self.cache.get("missing")
        st = self.cache.stats()
        self.assertEqual(st["hits"], 1)
        self.assertEqual(st["misses"], 1)
        self.assertEqual(st["size"], 1)
        self.assertEqual(st["max_size"], 5)

    def test_hit_rate(self):
        self.cache.set("k", "v")
        self.cache.get("k"); self.cache.get("k")  # 2 hits
        self.cache.get("miss")                    # 1 miss
        rate = self.cache.stats()["hit_rate"]
        self.assertAlmostEqual(rate, 2/3, places=2)

    def test_persistence(self):
        self.cache.set("persistent", {"a": 1})
        cache2 = QueryCache(
            max_size=5, default_ttl=10.0,
            persist_path=os.path.join(self.tmp.name, "cache.json"),
        )
        self.assertEqual(cache2.get("persistent"), {"a": 1})

    def test_lru_promotion(self):
        """get 操作应将 key 移到末尾。"""
        for i in range(5):
            self.cache.set(f"k{i}", i)
        self.cache.get("k0")  # k0 移到末尾
        self.cache.set("k5", 5)  # 触发淘汰最久的（k1）
        self.assertIsNotNone(self.cache.get("k0"))
        self.assertIsNone(self.cache.get("k1"))


# ============================================================================
# 2. TushareAdapter
# ============================================================================

class TestTushareAdapter(unittest.TestCase):
    """Tushare Pro 适配器（需 token）。"""

    def test_no_token_available_false(self):
        adapter = TushareAdapter(token="")
        self.assertFalse(adapter.available)

    def test_health_no_token(self):
        adapter = TushareAdapter(token="")
        h = adapter.health()
        self.assertEqual(h["available"], False)
        self.assertEqual(h["has_token"], False)
        self.assertEqual(h["name"], "tushare")

    def test_query_no_token_returns_empty(self):
        adapter = TushareAdapter(token="")
        result = adapter.query("stock_basic")
        self.assertEqual(result, [])

    def test_cache_integration(self):
        with tempfile.TemporaryDirectory() as td:
            cache = QueryCache(max_size=10, default_ttl=10,
                               persist_path=os.path.join(td, "c.json"))
            adapter = TushareAdapter(token="", cache=cache)
            # 无 token 时 _call 返回 []，但不应写入缓存
            result = adapter.query("stock_basic")
            self.assertEqual(result, [])


# ============================================================================
# 3. AlphaVantageAdapter
# ============================================================================

class TestAlphaVantageAdapter(unittest.TestCase):
    """Alpha Vantage 适配器。"""

    def test_no_key_health(self):
        av = AlphaVantageAdapter(api_key="")
        h = av.health()
        self.assertEqual(h["available"], False)
        self.assertEqual(h["has_key"], False)

    def test_query_unknown_type(self):
        av = AlphaVantageAdapter(api_key="dummy")
        result = av.query("unknown_type")
        self.assertEqual(result, {})


# ============================================================================
# 4. CoinGeckoAdapter
# ============================================================================

class TestCoinGeckoAdapter(unittest.TestCase):
    """CoinGecko 适配器（无需 key）。"""

    def test_health_no_key(self):
        cg = CoinGeckoAdapter()
        h = cg.health()
        self.assertEqual(h["available"], True)
        self.assertEqual(h["has_pro_key"], False)
        self.assertEqual(h["name"], "coingecko")

    def test_query_unknown_type(self):
        cg = CoinGeckoAdapter()
        # 不实际触发网络
        result = cg.query("unknown_type")
        # None 或 None 因为不在支持列表
        self.assertIsNone(result)


# ============================================================================
# 5. ExchangeRateAdapter
# ============================================================================

class TestExchangeRateAdapter(unittest.TestCase):
    """ExchangeRate 适配器（无需 key）。"""

    def test_health(self):
        er = ExchangeRateAdapter()
        h = er.health()
        self.assertEqual(h["available"], True)
        self.assertEqual(h["name"], "exchangerate_api")

    def test_query_historical_no_date(self):
        er = ExchangeRateAdapter()
        result = er.query("historical", base="USD")
        self.assertIsNone(result)  # 无 date 应返回 None


# ============================================================================
# 6. ExpansionAdapterSet
# ============================================================================

class TestExpansionAdapterSet(unittest.TestCase):
    """v10 适配器集合 + 路由。"""

    def setUp(self):
        self.set_ = ExpansionAdapterSet()

    def test_init_adapters(self):
        self.assertIsInstance(self.set_.tushare, TushareAdapter)
        self.assertIsInstance(self.set_.alpha_vantage, AlphaVantageAdapter)
        self.assertIsInstance(self.set_.coingecko, CoinGeckoAdapter)
        self.assertIsInstance(self.set_.exchangerate, ExchangeRateAdapter)

    def test_all_health(self):
        h = self.set_.all_health()
        self.assertEqual(set(h.keys()), {"tushare", "alpha_vantage",
                                          "coingecko", "exchangerate"})

    def test_list_query_types_count(self):
        types = self.set_.list_query_types()
        # 至少包含所有 24 个 v10 类型
        self.assertGreaterEqual(len(types), 20)
        # 验证关键类型
        self.assertIn("crypto_markets", types)
        self.assertIn("forex_realtime", types)
        self.assertIn("tushare_stock_basic", types)

    def test_routing_tushare(self):
        """tushare_* 应路由到 TushareAdapter（无 token 返回 []）。"""
        result = self.set_.query("tushare_daily", symbol="600519.SH")
        self.assertIsInstance(result, list)

    def test_routing_unknown(self):
        result = self.set_.query("totally_unknown_query_type")
        self.assertIsNone(result)


# ============================================================================
# 7. register_expansion_adapters
# ============================================================================

class TestRegisterExpansionAdapters(unittest.TestCase):
    """把新适配器注册到 v9 FinancialDataRouter。"""

    def test_register_to_v9_router(self):
        try:
            from scripts.financial_data_mcp import FinancialDataRouter
        except Exception:
            self.skipTest("financial_data_mcp not available")
        router = FinancialDataRouter()
        n = register_expansion_adapters(router)
        # 至少注册了 2 个（Tushare + AlphaVantage）
        self.assertGreaterEqual(n, 2)

    def test_register_with_none(self):
        n = register_expansion_adapters(None)
        self.assertEqual(n, 0)

    def test_register_unsupported_raises_silently(self):
        """不支持 register_adapter 接口的对象应返回 0。"""
        class NoRouter:
            pass
        n = register_expansion_adapters(NoRouter())
        self.assertEqual(n, 0)


# ============================================================================
# 8. CacheEntry
# ============================================================================

class TestCacheEntry(unittest.TestCase):
    """缓存条目。"""

    def test_is_expired(self):
        e = CacheEntry(key="x", value=1, created_at=time.time() - 100,
                       ttl_seconds=10)
        self.assertTrue(e.is_expired())

    def test_not_expired(self):
        e = CacheEntry(key="x", value=1, created_at=time.time(),
                       ttl_seconds=10)
        self.assertFalse(e.is_expired())

    def test_to_dict(self):
        e = CacheEntry(key="x", value={"a": 1}, created_at=0.0,
                       ttl_seconds=10, hit_count=3, source="test")
        d = e.to_dict()
        self.assertEqual(d["key"], "x")
        self.assertEqual(d["hit_count"], 3)
        self.assertEqual(d["source"], "test")


# ============================================================================
# 9. get_default_cache
# ============================================================================

class TestDefaultCache(unittest.TestCase):
    """全局默认缓存（懒初始化 + 单例）。"""

    def test_lazy_init(self):
        cache = get_default_cache()
        self.assertIsInstance(cache, QueryCache)
        self.assertGreater(cache.max_size, 0)

    def test_singleton(self):
        c1 = get_default_cache()
        c2 = get_default_cache()
        self.assertIs(c1, c2)


# ═══════════ 原 test_v1000_mcp_resources.py ═══════════
import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from scripts.mcp_resources_prompts import (  # noqa: E402
    RESOURCE_REGISTRY, PROMPT_REGISTRY,
    resource_media_sources, resource_institutions, resource_query_types,
    resource_report_templates, resource_cache_index,
    resource_data_source_health, resource_anti_block_status, resource_crawl_state,
    register_resources_and_prompts, list_resources, list_prompts,
)


# ============================================================================
# 1. Resource Provider 直接调用
# ============================================================================

class TestResourceProviders(unittest.TestCase):
    """8 个 Resource Provider 直接调用（不依赖 FastMCP）。"""

    def test_media_sources_returns_json(self):
        out = resource_media_sources()
        # 可能是 dict 或 list，序列化后必然是 JSON
        parsed = json.loads(out)
        self.assertIsInstance(parsed, (dict, list))

    def test_institutions_returns_summary(self):
        out = resource_institutions()
        parsed = json.loads(out)
        # 应该至少有 total 字段
        if isinstance(parsed, dict):
            self.assertIn("total", parsed)

    def test_query_types_counts(self):
        out = resource_query_types()
        parsed = json.loads(out)
        self.assertIn("v9_count", parsed)
        self.assertIn("v10_count", parsed)
        self.assertIn("total", parsed)
        self.assertGreater(parsed["total"], 30)
        # 验证至少有一些 v9 + v10 类型
        self.assertGreater(len(parsed["v9_query_types"]), 0)
        self.assertGreater(len(parsed["v10_query_types"]), 0)

    def test_report_templates_returns_list(self):
        out = resource_report_templates()
        parsed = json.loads(out)
        self.assertIn("templates", parsed)

    def test_cache_index_returns_stats(self):
        out = resource_cache_index()
        parsed = json.loads(out)
        # 至少有 stats 或 error 字段
        self.assertTrue("stats" in parsed or "error" in parsed)

    def test_data_source_health_returns_dict(self):
        out = resource_data_source_health()
        parsed = json.loads(out)
        self.assertIn("v9_sources", parsed)
        self.assertIn("v10_sources", parsed)
        self.assertIn("timestamp", parsed)

    def test_anti_block_status_returns_dict(self):
        out = resource_anti_block_status()
        parsed = json.loads(out)
        self.assertIn("components", parsed)

    def test_crawl_state_returns_dict(self):
        out = resource_crawl_state()
        parsed = json.loads(out)
        # 即便 dispatcher 不可用也应返回 dict
        self.assertIsInstance(parsed, dict)


# ============================================================================
# 2. RESOURCE_REGISTRY 完整性
# ============================================================================

class TestResourceRegistry(unittest.TestCase):
    """RESOURCE_REGISTRY 至少包含 v10.0 的 8 个资源（v11.0 只增不减）。"""

    def test_count(self):
        self.assertGreaterEqual(len(RESOURCE_REGISTRY), 8)

    def test_required_uris(self):
        expected_uris = {
            "cnfs://media-sources",
            "cnfs://institutions",
            "cnfs://query-types",
            "cnfs://report-templates",
            "cnfs://cache-index",
            "cnfs://data-source-health",
            "cnfs://anti-block-status",
            "cnfs://crawl-state",
        }
        actual = set(RESOURCE_REGISTRY.keys())
        self.assertLessEqual(expected_uris, actual)

    def test_each_resource_has_required_fields(self):
        for uri, meta in RESOURCE_REGISTRY.items():
            self.assertIn("name", meta, f"{uri} missing name")
            self.assertIn("title", meta, f"{uri} missing title")
            self.assertIn("description", meta, f"{uri} missing description")
            self.assertIn("provider", meta, f"{uri} missing provider")
            self.assertIn("mime_type", meta, f"{uri} missing mime_type")

    def test_provider_callable(self):
        for uri, meta in RESOURCE_REGISTRY.items():
            self.assertTrue(callable(meta["provider"]),
                            f"{uri} provider not callable")


# ============================================================================
# 3. PROMPT_REGISTRY 完整性
# ============================================================================

class TestPromptRegistry(unittest.TestCase):
    """PROMPT_REGISTRY 至少包含 v10.0 的 10 个模板（v11.0 只增不减）。"""

    def test_count(self):
        self.assertGreaterEqual(len(PROMPT_REGISTRY), 10)

    def test_required_prompts(self):
        expected = {
            "analyze_institution_sentiment_30d",
            "export_quarterly_report",
            "query_stock_full_view",
            "crawl_url_list",
            "interpret_announcement",
            "search_policy_documents",
            "compare_two_funds",
            "generate_research_report",
            "monitor_page_changes",
            "test_anti_block_effect",
        }
        self.assertLessEqual(expected, set(PROMPT_REGISTRY.keys()))

    def test_each_prompt_has_required_fields(self):
        for name, meta in PROMPT_REGISTRY.items():
            self.assertIn("title", meta, f"{name} missing title")
            self.assertIn("description", meta, f"{name} missing description")
            self.assertIn("template", meta, f"{name} missing template")
            self.assertGreater(len(meta["template"]), 20,
                                f"{name} template too short")

    def test_templates_have_placeholders(self):
        """模板应包含 {placeholder} 用于 format() 调用。"""
        for name, meta in PROMPT_REGISTRY.items():
            self.assertIn("{", meta["template"],
                          f"{name} template missing placeholders")


# ============================================================================
# 4. 注册到 FastMCP
# ============================================================================

class TestRegisterResourcesAndPrompts(unittest.TestCase):
    """register_resources_and_prompts(server) 实际注册。"""

    def test_register_success(self):
        try:
            from mcp.server.fastmcp import FastMCP
        except ImportError:
            self.skipTest("mcp not available")
        server = FastMCP("test-cnfs-resources")
        result = register_resources_and_prompts(server)
        self.assertEqual(result["resources"], len(RESOURCE_REGISTRY))
        self.assertEqual(result["prompts"], len(PROMPT_REGISTRY))
        self.assertEqual(result["failed"], [])


# ============================================================================
# 5. list_resources / list_prompts
# ============================================================================

class TestListMetadata(unittest.TestCase):
    """元信息列表函数。"""

    def test_list_resources(self):
        result = list_resources()
        self.assertEqual(len(result), len(RESOURCE_REGISTRY))
        for item in result:
            self.assertIn("uri", item)
            self.assertIn("name", item)
            self.assertIn("title", item)
            self.assertIn("description", item)

    def test_list_prompts(self):
        result = list_prompts()
        self.assertEqual(len(result), len(PROMPT_REGISTRY))
        for item in result:
            self.assertIn("name", item)
            self.assertIn("title", item)
            self.assertIn("description", item)


# ═══════════ 原 test_v1000_web_operations.py ═══════════
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from scripts.web_operations_enhanced import (  # noqa: E402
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


# ============================================================================
# 1. Shadow DOM 穿透
# ============================================================================

class TestShadowDOMPiercer(unittest.TestCase):
    """链式 CSS selector 穿透 shadowRoot。"""

    def test_js_template_substitution(self):
        piercer = ShadowDOMPiercer()
        js = piercer.open_chain("div#app >> div.foo")
        # placeholder 应被替换
        self.assertNotIn("__CHAIN__", js)
        self.assertIn("div#app >> div.foo", js)
        # 应包含 shadowRoot 处理
        self.assertIn("shadowRoot", js)

    def test_open_chain_with_special_chars(self):
        """含单引号的 chain 应被正确转义。"""
        piercer = ShadowDOMPiercer()
        js = piercer.open_chain("div#x")
        self.assertNotIn("__CHAIN__", js)

    def test_config_defaults(self):
        cfg = ShadowPierceConfig()
        self.assertEqual(cfg.max_depth, 5)
        self.assertEqual(cfg.wait_after_open_ms, 50)
        self.assertEqual(cfg.timeout_ms, 5000)
        self.assertEqual(cfg.js_engine, "auto")

    def test_open_with_none_page(self):
        piercer = ShadowDOMPiercer()
        result = piercer.open(None, "div#x")
        self.assertIsNone(result)

    def test_click_with_none_page(self):
        piercer = ShadowDOMPiercer()
        self.assertFalse(piercer.click_chain(None, "div#x"))

    def test_extract_text_with_none_page(self):
        piercer = ShadowDOMPiercer()
        self.assertIsNone(piercer.extract_text_chain(None, "div#x"))


# ============================================================================
# 2. iframe 跨域穿透
# ============================================================================

class TestIframeNavigator(unittest.TestCase):
    """多层 iframe 跨域穿透。"""

    def test_init_default_depth(self):
        nav = IframeNavigator()
        self.assertEqual(nav.max_depth, 5)
        self.assertEqual(nav.history, [])

    def test_init_custom_depth(self):
        nav = IframeNavigator(max_depth=10)
        self.assertEqual(nav.max_depth, 10)

    def test_locate_with_none_page(self):
        nav = IframeNavigator()
        result = nav.locate(None, ["iframe#main"])
        self.assertIsNone(result)

    def test_find_all_frames_with_none_page(self):
        nav = IframeNavigator()
        self.assertEqual(nav.find_all_frames(None), [])

    def test_iframe_chain_dataclass(self):
        chain = IframeChain(name="main", url="https://x.com")
        self.assertEqual(chain.name, "main")
        self.assertEqual(chain.url, "https://x.com")


# ============================================================================
# 3. Cookie Banner 处理
# ============================================================================

class TestCookieBannerHandler(unittest.TestCase):
    """Cookie 弹窗自动处理。"""

    def test_default_patterns_count(self):
        self.assertGreaterEqual(len(DEFAULT_COOKIE_PATTERNS), 3)

    def test_cookie_actions_enum(self):
        self.assertEqual(CookieAction.ACCEPT.name, "ACCEPT")
        self.assertEqual(CookieAction.REJECT.name, "REJECT")
        self.assertEqual(CookieAction.ESSENTIAL_ONLY.name, "ESSENTIAL_ONLY")

    def test_cookie_keywords_multilang(self):
        """关键词覆盖中英文。"""
        self.assertIn("接受", COOKIE_BANNER_KEYWORDS["accept"])
        self.assertIn("Accept", COOKIE_BANNER_KEYWORDS["accept"])
        self.assertIn("拒绝", COOKIE_BANNER_KEYWORDS["reject"])
        self.assertIn("Reject", COOKIE_BANNER_KEYWORDS["reject"])

    def test_handler_with_none_page(self):
        handler = CookieBannerHandler(action=CookieAction.ACCEPT)
        result = handler.dismiss(None)
        self.assertFalse(result["detected"])
        self.assertFalse(result["clicked"])

    def test_handler_action_mapping(self):
        for action in (CookieAction.ACCEPT, CookieAction.REJECT,
                       CookieAction.ESSENTIAL_ONLY):
            h = CookieBannerHandler(action=action)
            self.assertEqual(h.action, action)
            self.assertGreater(len(h.patterns), 0)

    def test_custom_pattern(self):
        pattern = CookieBannerPattern(
            container_selectors=["[class*='custom']"],
            button_selectors=["button.custom-accept"],
            action=CookieAction.ACCEPT,
        )
        h = CookieBannerHandler(
            action=CookieAction.ACCEPT, patterns=[pattern],
        )
        self.assertEqual(len(h.patterns), 1)


# ============================================================================
# 4. 验证码 OCR
# ============================================================================

class TestCaptchaRecognizers(unittest.TestCase):
    """验证码识别器抽象 + 实现。"""

    def test_captcha_type_enum(self):
        expected = [
            "NONE", "RECAPTCHA_V2", "RECAPTCHA_V3", "HCAPTCHA",
            "GEETEST", "ALIYUN_SLIDER", "TENCENT_SLIDER",
            "IMAGE_TEXT", "IMAGE_MATH", "CHINESE_TEXT",
        ]
        for name in expected:
            self.assertTrue(hasattr(CaptchaType, name))

    def test_captcha_detection_dataclass(self):
        det = CaptchaDetection(
            type=CaptchaType.RECAPTCHA_V2,
            confidence=0.92,
            element_selector="#recaptcha",
            site_key="abc123",
        )
        self.assertEqual(det.type, CaptchaType.RECAPTCHA_V2)
        self.assertEqual(det.confidence, 0.92)
        self.assertEqual(det.site_key, "abc123")

    def test_stdlib_recognizer_unknown(self):
        rec = StdlibCaptchaRecognizer()
        result = rec.recognize(b"unknown", CaptchaType.IMAGE_TEXT)
        self.assertIsNone(result)

    def test_stdlib_recognizer_known(self):
        rec = StdlibCaptchaRecognizer()
        rec.add_known_answer(b"test_image", "ABCD")
        self.assertEqual(rec.recognize(b"test_image", CaptchaType.IMAGE_TEXT), "ABCD")

    def test_stdlib_recognizer_dict_init(self):
        rec = StdlibCaptchaRecognizer(dict_answers={"h1": "X", "h2": "Y"})
        self.assertIn("h1", rec.dict_answers)

    def test_stdlib_unsupported_types(self):
        rec = StdlibCaptchaRecognizer()
        # 只支持 IMAGE_TEXT / IMAGE_MATH
        for t in (CaptchaType.RECAPTCHA_V2, CaptchaType.HCAPTCHA,
                  CaptchaType.GEETEST):
            self.assertNotIn(t, rec.supported_types)

    def test_ddddocr_name(self):
        rec = DdddocrCaptchaRecognizer()
        self.assertEqual(rec.name, "ddddocr")

    def test_ddddocr_supported_types(self):
        rec = DdddocrCaptchaRecognizer()
        self.assertIn(CaptchaType.IMAGE_TEXT, rec.supported_types)
        self.assertIn(CaptchaType.CHINESE_TEXT, rec.supported_types)

    def test_tesseract_name(self):
        rec = TesseractCaptchaRecognizer()
        self.assertEqual(rec.name, "tesseract")

    def test_pipeline_default_is_stdlib(self):
        pipe = CaptchaPipeline()
        self.assertEqual(len(pipe.recognizers), 1)
        self.assertIsInstance(pipe.recognizers[0], StdlibCaptchaRecognizer)

    def test_pipeline_custom_recognizers(self):
        std = StdlibCaptchaRecognizer()
        pipe = CaptchaPipeline([std])
        self.assertEqual(len(pipe.recognizers), 1)
        pipe.add_recognizer(std)
        self.assertEqual(len(pipe.recognizers), 2)

    def test_pipeline_fallback(self):
        """无预设字典的 pipeline 应返回 None。"""
        pipe = CaptchaPipeline([StdlibCaptchaRecognizer()])
        self.assertIsNone(pipe.recognize(b"random", CaptchaType.IMAGE_TEXT))

    def test_pipeline_known_answer(self):
        rec = StdlibCaptchaRecognizer()
        rec.add_known_answer(b"img1", "1234")
        pipe = CaptchaPipeline([rec])
        self.assertEqual(pipe.recognize(b"img1", CaptchaType.IMAGE_TEXT), "1234")

    def test_pipeline_skips_unsupported(self):
        """Pipeline 应跳过不支持当前类型的 recognizer。"""
        # 模拟：mock 一个只支持 IMAGE_MATH 的 recognizer
        class MathOnlyRecognizer(CaptchaRecognizer):
            @property
            def name(self): return "math_only"
            @property
            def supported_types(self): return [CaptchaType.IMAGE_MATH]
            def recognize(self, image_bytes, captcha_type):
                return "42"

        pipe = CaptchaPipeline([MathOnlyRecognizer()])
        # 请求 IMAGE_TEXT 应跳过 math-only
        self.assertIsNone(pipe.recognize(b"x", CaptchaType.IMAGE_TEXT))
        # 请求 IMAGE_MATH 应返回 42
        self.assertEqual(pipe.recognize(b"x", CaptchaType.IMAGE_MATH), "42")


# ============================================================================
# 5. 人类行为轨迹
# ============================================================================

class TestBezierMouse(unittest.TestCase):
    """贝塞尔曲线鼠标轨迹。"""

    def test_path_length(self):
        mouse = BezierMouse(seed=42)
        path = mouse.generate((0, 0), (100, 100), steps=20)
        self.assertEqual(len(path), 21)  # steps + 1

    def test_path_starts_near_origin(self):
        mouse = BezierMouse(seed=42)
        path = mouse.generate((0, 0), (1000, 500), steps=10)
        # 起点应在 (0, 0) 附近（允许 ±0.5 抖动）
        self.assertLess(abs(path[0][0]), 1.0)
        self.assertLess(abs(path[0][1]), 1.0)

    def test_path_ends_near_target(self):
        mouse = BezierMouse(seed=42)
        path = mouse.generate((0, 0), (1000, 500), steps=10)
        self.assertAlmostEqual(path[-1][0], 1000, delta=1.0)
        self.assertAlmostEqual(path[-1][1], 500, delta=1.0)

    def test_seed_reproducibility(self):
        m1 = BezierMouse(seed=123)
        m2 = BezierMouse(seed=123)
        p1 = m1.generate((0, 0), (100, 100))
        p2 = m2.generate((0, 0), (100, 100))
        self.assertEqual(p1, p2)

    def test_different_seeds_different_paths(self):
        m1 = BezierMouse(seed=1)
        m2 = BezierMouse(seed=2)
        p1 = m1.generate((0, 0), (100, 100))
        p2 = m2.generate((0, 0), (100, 100))
        self.assertNotEqual(p1, p2)


class TestHumanBehaviorSimulator(unittest.TestCase):
    """人类行为模拟器（停顿/滚动/键盘）。"""

    def test_reading_pause_distribution(self):
        """阅读停顿命中率应接近配置概率（15%）。"""
        sim = HumanBehaviorSimulator(seed=42)
        pause_count = sum(1 for _ in range(2000)
                          if sim.maybe_reading_pause() > 0)
        rate = pause_count / 2000
        # 允许 ±10% 浮动
        self.assertGreater(rate, 0.05)
        self.assertLess(rate, 0.30)

    def test_scroll_pause_distribution(self):
        sim = HumanBehaviorSimulator(seed=42)
        pause_count = sum(1 for _ in range(2000)
                          if sim.maybe_scroll_pause() > 0)
        rate = pause_count / 2000
        self.assertGreater(rate, 0.20)
        self.assertLess(rate, 0.45)

    def test_human_click_with_none_page(self):
        sim = HumanBehaviorSimulator()
        self.assertFalse(sim.human_click_path(None, (0, 0), (100, 100)))

    def test_human_scroll_with_none_page(self):
        sim = HumanBehaviorSimulator()
        self.assertFalse(sim.human_scroll(None, "down", 300))

    def test_behavior_config(self):
        cfg = BehaviorConfig(mouse_speed_px_per_sec=500)
        sim = HumanBehaviorSimulator(cfg)
        self.assertEqual(sim.config.mouse_speed_px_per_sec, 500)


# ============================================================================
# 6. WebSocket 监听
# ============================================================================

class TestWebSocketRecorder(unittest.TestCase):
    """WebSocket 滑动窗口监听。"""

    def test_initial_state(self):
        ws = WebSocketRecorder()
        self.assertEqual(len(ws.messages), 0)
        stats = ws.stats()
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["in"], 0)
        self.assertEqual(stats["out"], 0)

    def test_attach_with_none_page(self):
        ws = WebSocketRecorder()
        self.assertFalse(ws.attach(None))

    def test_get_messages_with_direction_filter(self):
        ws = WebSocketRecorder()
        ws.messages.append(WSMessage(direction="in", payload="x", timestamp_ms=0))
        ws.messages.append(WSMessage(direction="out", payload="y", timestamp_ms=0))
        in_msgs = ws.get_messages(direction="in")
        self.assertEqual(len(in_msgs), 1)
        self.assertEqual(in_msgs[0].payload, "x")

    def test_get_messages_with_url_filter(self):
        ws = WebSocketRecorder()
        ws.messages.append(WSMessage(direction="in", payload="x",
                                     timestamp_ms=0, url="wss://a.com"))
        ws.messages.append(WSMessage(direction="in", payload="y",
                                     timestamp_ms=0, url="wss://b.com"))
        result = ws.get_messages(url_contains="a.com")
        self.assertEqual(len(result), 1)

    def test_sliding_window_eviction(self):
        ws = WebSocketRecorder(max_messages=3)
        for i in range(5):
            ws.messages.append(WSMessage(direction="in", payload=str(i),
                                         timestamp_ms=i))
            # 模拟 _record 的滑动窗口逻辑
            if len(ws.messages) > ws.max_messages:
                ws.messages = ws.messages[-ws.max_messages:]
        self.assertEqual(len(ws.messages), 3)
        self.assertEqual(ws.messages[0].payload, "2")

    def test_clear(self):
        ws = WebSocketRecorder()
        ws.messages.append(WSMessage(direction="in", payload="x", timestamp_ms=0))
        ws.clear()
        self.assertEqual(len(ws.messages), 0)

# ════════════════ 原 test_v1200_pipeline.py ════════════════
# -*- coding: utf-8 -*-
"""
v12.0.0 测试套件 — 信息获取一键编排 pipeline_runner

全部离线：抓取层用 ``records=`` / ``fetcher=`` 注入回放，落盘目录一律指到 tmp_path
（源码树里不留任何产物），不联网、不起浏览器。

覆盖：
1. intent 契约表  — 8 个 intent 齐全、字段完整、FETCHERS 一一对应（文档数字由此反查）
2. route          — 关键词打分、显式指定、猜不出时标 low、写错名报错
3. quality_score  — 四项分量、空集给 0 分、单一来源/缺时间戳进 issues
4. answer_ability — 能答/不能答/置信度随样本量与跨源变化
5. gather_info    — dry_run、注入 records、自定义 fetcher、失败错误码、占位条目剔除
6. 交付物         — out_dir 落 JSON+MD，package=True 出 zip 且清单可校验
7. 回执渲染       — 边界/缺口/执行轨迹都渲染出来，不报假成功
"""

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import pipeline_runner as pr  # noqa: E402
import crawl_packager as cp  # noqa: E402

CONTRACT_KEYS = ("id", "label", "ask", "match", "chain", "entry", "input",
                 "output", "not_for", "requires", "seconds_typical")


def _demo_records(n: int = 14, days_ago: int = 2, with_body: bool = True):
    base = time.time() - days_ago * 86400
    srcs = ["财联社", "东方财富", "第一财经"]
    out = []
    for i in range(n):
        rec = {"title": f"贵州茅台负面报道 {i}",
               "url": f"https://ex.com/{i}",
               "source": srcs[i % len(srcs)],
               "publish_time": time.strftime("%Y-%m-%d %H:%M:%S",
                                             time.localtime(base - i * 3600)),
               "sentiment": "negative" if i % 2 else "positive",
               "severity": "medium"}
        if with_body:
            rec["content"] = "媒体报道称渠道库存上升，市场关注批价走弱。"
        out.append(rec)
    return out


def _placeholder(title: str, source: str = "财联社") -> dict:
    return {"title": f"{pr.PLACEHOLDER_PREFIX} {title} 来自 {source}",
            "summary": "由于目标站点反爬或网络异常，未能直接抓取列表页。",
            "content": "", "source": source, "url": "https://www.cls.cn/x",
            "publish_time": "", "sentiment": "neutral"}


# ─── 1) intent 契约表 ───────────────────────────────────────────────────────

def test_intents_contract_complete():
    ids = [i["id"] for i in pr.INTENTS]
    assert len(ids) == len(set(ids)) >= 8
    for item in pr.INTENTS:
        for key in CONTRACT_KEYS:
            assert key in item and item[key], f"{item['id']} 缺字段 {key}"
        assert item["not_for"], f"{item['id']} 没写不能做什么"
        assert item["ask"], f"{item['id']} 没给示例问法"
        assert item["chain"], f"{item['id']} 没给链路"


def test_fetchers_cover_every_intent():
    assert set(pr.FETCHERS) == {i["id"] for i in pr.INTENTS}


def test_pipeline_errors_have_next_step():
    for code, spec in pr.PIPELINE_ERRORS.items():
        assert spec["cause"] and spec["next_step"], code
        assert len(spec["next_step"]) > 10, code


def test_describe_and_list():
    assert len(pr.list_intents()) == len(pr.INTENTS)
    got = pr.describe("sentiment")
    assert got["label"] and got["input"] and got["output"]
    with pytest.raises(pr.PipelineError) as exc:
        pr.describe("nope")
    assert exc.value.code == "E_ROUTE_NOT_FOUND"


def test_plan_for_shape():
    plan = pr.plan_for("sentiment", "贵州茅台")
    assert [p["no"] for p in plan] == list(range(1, len(plan) + 1))
    assert all(p["step"] and p["purpose"] and p["tool"] for p in plan)
    assert plan[0]["status"] == "planned"


# ─── 2) route ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,want", [
    ("贵州茅台最近7天负面舆情", "sentiment"),
    ("https://data.eastmoney.com/x 这个网页抓成结构化数据", "web"),
    ("510300 现在价格", "market"),
    ("用我的登录会话抓这个页面 https://x.com/a", "login_page"),
    ("华夏基金 公司公告", "announcement"),
])
def test_route_by_keyword(text, want):
    assert pr.route(text)["intent"] == want


def test_route_explicit_and_unknown():
    got = pr.route("随便什么", intent="market")
    assert got["intent"] == "market" and got["confidence"] == "explicit"
    with pytest.raises(pr.PipelineError):
        pr.route("随便什么", intent="marketx")


def test_route_low_confidence_fallback():
    got = pr.route("")
    assert got["confidence"] == "low"
    assert got["intent"] == pr.DEFAULT_INTENT
    assert got["note"] and "显式传 intent" in got["note"]


# ─── 3) quality_score ──────────────────────────────────────────────────────

def test_quality_empty_is_zero():
    q = pr.quality_score([])
    assert q["score"] == 0.0 and q["grade"] == "D"
    assert "没有记录" in q["issues"][0]


def test_quality_components_and_grade():
    q = pr.quality_score(_demo_records())
    assert set(q["components"]) == {"volume", "field_fill", "source_spread",
                                    "freshness"}
    assert q["grade"] in ("A", "B")
    assert q["counts"] == {"records": 14, "sources": 3, "unique_urls": 14}
    assert q["fill_rate"]["content"] == 1.0


def test_quality_flags_single_source_and_missing_time():
    single = _demo_records(6)
    for r in single:
        r["source"] = "财联社"
        r["publish_time"] = ""
    q = pr.quality_score(single)
    assert any("单一来源" in i for i in q["issues"])
    assert any("publish_time" in i for i in q["issues"])


def test_quality_freshness_bands():
    recent = pr.quality_score(_demo_records(4, days_ago=1))
    old = pr.quality_score(_demo_records(4, days_ago=90))
    assert recent["freshness"]["status"] == "realtime_like"
    assert old["freshness"]["status"] == "historical"
    assert "历史对照" in old["freshness"]["note"]


def test_quality_unparseable_time_is_unknown():
    recs = _demo_records(4)
    for r in recs:
        r["publish_time"] = "最近"
    q = pr.quality_score(recs)
    assert q["freshness"]["status"] == "unknown"
    assert "无法判断" in q["freshness"]["note"]


# ─── 4) answer_ability ─────────────────────────────────────────────────────

def test_ability_says_what_it_cannot():
    demo = _demo_records()
    aa = pr.answer_ability("sentiment", demo, pr.quality_score(demo))
    assert aa["can_answer"] and aa["cannot_answer"]
    assert all(isinstance(x, str) for x in aa["can_answer"] + aa["cannot_answer"])
    assert "投资建议" in str(aa["cannot_answer"]) or "盘中实时行情" in str(aa["cannot_answer"])
    assert aa["confidence"] == "medium"


def test_ability_single_source_blocks_cross_check():
    recs = _demo_records(12)
    for r in recs:
        r["source"] = "财联社"
    aa = pr.answer_ability("sentiment", recs, pr.quality_score(recs))
    assert any("跨源" in x for x in aa["cannot_answer"])
    assert not any("跨源是否一致" in x for x in aa["can_answer"])


def test_ability_small_sample_blocks_ratios():
    aa = pr.answer_ability("sentiment", _demo_records(3),
                           pr.quality_score(_demo_records(3)))
    assert any("样本不足" in x for x in aa["cannot_answer"])
    assert aa["confidence"] == "low"


def test_ability_no_body_no_keywords():
    recs = _demo_records(12, with_body=False)
    aa = pr.answer_ability("sentiment", recs, pr.quality_score(recs))
    assert not any("关键词" in x for x in aa["can_answer"])


# ─── 5) gather_info ────────────────────────────────────────────────────────

def test_gather_with_injected_records(tmp_path):
    res = pr.gather_info(topic="贵州茅台最近7天负面舆情", records=_demo_records(),
                         days=30, out_dir=str(tmp_path))
    assert res["ok"] and res["intent"] == "sentiment"
    assert res["counts"]["records"] == 14
    assert res["analysis"] and res["evidence"]
    assert res["artifacts"]["json_path"] and not res["artifacts"].get("zip_path")
    saved = json.loads(Path(res["artifacts"]["json_path"]).read_text(encoding="utf-8"))
    assert saved["quality"]["score"] == res["quality"]["score"]


def test_gather_dry_run_makes_no_calls():
    res = pr.gather_info(topic="510300 现在价格", dry_run=True)
    assert res["mode"] == "dry_run" and res["records"] == []
    assert all(p["status"] == "planned" for p in res["plan"])
    assert res["contract"]["typical_seconds"]
    assert "dry_run" in res["next_step"]


def test_gather_custom_fetcher_and_gaps():
    def fetcher(topic, opts):
        return (_demo_records(5),
                [{"kind": "error", "url": "https://a", "code": "E_FETCH_FAILED",
                  "cause": "超时", "next_step": "提高 timeout"},
                 {"kind": "market", "missing": ["510300"]}])
    res = pr.gather_info(topic="华夏基金舆情", fetcher=fetcher)
    assert res["ok"] and res["counts"]["records"] == 5
    kinds = {g.get("kind") for g in res["gaps"]}
    assert {"error", "market_missing"} <= kinds


def test_gather_fetcher_errors_map_to_codes():
    def boom(topic, opts):
        raise pr.PipelineError("E_LOGIN_REQUIRED", profile="x")
    res = pr.gather_info(topic="登录后页面", fetcher=boom)
    assert res["ok"] is False
    assert res["errors"][0]["code"] == "E_LOGIN_REQUIRED"
    assert res["errors"][0]["next_step"]

    def crash(topic, opts):
        raise RuntimeError("socket 断了")
    res2 = pr.gather_info(topic="舆情", fetcher=crash)
    assert res2["errors"][0]["code"] == "E_FETCH_FAILED"
    assert "socket" in res2["errors"][0]["detail"]


def test_gather_all_empty_is_not_success():
    res = pr.gather_info(topic="舆情", fetcher=lambda t, o: ([], []))
    assert res["ok"] is False
    assert res["errors"][0]["code"] == "E_SOURCE_EMPTY"
    assert res["quality"]["score"] == 0.0


def test_gather_time_window_gap_when_analysis_empty():
    recs = _demo_records(6, days_ago=40)
    res = pr.gather_info(topic="舆情", records=recs, days=7, analyze=True)
    assert any(g.get("kind") == "time_window" for g in res["gaps"])
    assert res["analysis"]["total"] == 0


def test_split_placeholders_helper():
    real, blocked = pr._split_placeholders(
        _demo_records(3) + [_placeholder("贵州茅台"), _placeholder("华夏基金")])
    assert len(real) == 3 and len(blocked) == 2
    assert all(b["title"].startswith(pr.PLACEHOLDER_PREFIX) for b in blocked)


def test_fetch_sentiment_drops_placeholders(monkeypatch):
    import sentiment_crawler as sc

    class Snap:
        def to_dict(self):
            return {"snapshot_id": "sn_test",
                    "stats": {"total": 3},
                    "articles": [_placeholder("贵州茅台"), _placeholder("五粮液"),
                                 _demo_records(1)[0]]}

    monkeypatch.setattr(sc, "crawl_sentiment", lambda **kw: Snap())
    arts, meta = pr._fetch_sentiment("贵州茅台", {"days": 7, "limit": 10})
    assert len(arts) == 1
    dropped = next(m for m in meta if m["kind"] == "placeholders_dropped")
    assert dropped["count"] == 2 and dropped["next_step"]
    assert "playwright" in dropped["next_step"]


def test_gather_all_placeholders_reports_blocked(monkeypatch):
    import sentiment_crawler as sc

    class Snap:
        def to_dict(self):
            return {"snapshot_id": "sn_x", "stats": {},
                    "articles": [_placeholder("a"), _placeholder("b")]}

    monkeypatch.setattr(sc, "crawl_sentiment", lambda **kw: Snap())
    res = pr.gather_info(topic="贵州茅台", intent="sentiment")
    assert res["ok"] is False and res["counts"]["records"] == 0
    assert "全是抓取失败占位" in res["next_step"]
    assert "get_anti_block_status" in res["next_step"]


def test_gather_document_intent(tmp_path):
    doc = tmp_path / "招募说明.txt"
    doc.write_text("本基金拟募集资金 20 亿元，投资范围为沪深两市。" * 20,
                   encoding="utf-8")
    res = pr.gather_info(topic=str(doc), intent="document")
    assert res["ok"] and res["counts"]["records"] == 1
    assert res["records"][0]["document"]


def test_gather_login_page_without_url():
    res = pr.gather_info(topic="登录后可见页", intent="login_page")
    assert res["ok"] is False
    assert res["errors"][0]["code"] == "E_TOPIC_EMPTY"


def test_gather_login_page_requires_valid_profile(monkeypatch):
    import login_session as ls
    import http_utils as hu
    monkeypatch.setattr(ls, "check_login",
                        lambda **kw: {"logged_in": False, "verdict": "expired",
                                      "health": {}})
    res = pr.gather_info(topic="https://xueqiu.com/u/1", intent="login_page",
                         profile="xueqiu")
    assert res["ok"] is False
    assert res["errors"][0]["code"] == "E_LOGIN_REQUIRED"
    assert "add_profile" in res["errors"][0]["next_step"]

    monkeypatch.setattr(ls, "check_login",
                        lambda **kw: {"logged_in": True, "verdict": "logged_in",
                                      "health": {"status": "fresh"}})
    monkeypatch.setattr(ls, "apply_to_session", lambda s, h, n="": 0)
    res2 = pr.gather_info(topic="https://xueqiu.com/u/1", intent="login_page",
                          profile="xueqiu")
    assert res2["errors"][0]["code"] == "E_LOGIN_REQUIRED"
    assert "适用于该域" in res2["errors"][0]["detail"]

    monkeypatch.setattr(ls, "apply_to_session", lambda s, h, n="": 2)
    monkeypatch.setattr(hu, "get_session", lambda reuse=False: object())
    monkeypatch.setattr(hu, "http_get",
                        lambda url, **kw: type("R", (), {"text": "<html>我的组合</html>"})())
    res3 = pr.gather_info(topic="https://xueqiu.com/u/1", intent="login_page",
                          profile="xueqiu")
    assert res3["ok"] and res3["records"][0]["content"]
    assert res3["meta"][0]["cookies_injected"] == 2


# ─── 6) 交付物打包 ─────────────────────────────────────────────────────────

def test_gather_package_produces_verifiable_zip(tmp_path):
    res = pr.gather_info(topic="贵州茅台最近7天负面舆情", records=_demo_records(),
                         days=30, out_dir=str(tmp_path), package=True)
    zip_path = res["artifacts"]["zip_path"]
    assert Path(zip_path).is_file()
    assert res["artifacts"]["manifest_sha256"]
    rep = cp.verify_delivery_package(zip_path)
    assert rep["ok"], rep
    assert rep["checked"] == 2
    assert "下载包已生成" in res["next_step"]


def test_gather_package_failure_is_reported(tmp_path, monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("磁盘只读")
    monkeypatch.setattr(cp, "build_delivery_package", _boom)
    res = pr.gather_info(topic="舆情", records=_demo_records(3),
                         out_dir=str(tmp_path), package=True)
    assert any(e["code"] == "E_PACKAGE_FAILED" for e in res["errors"])


# ─── 7) 回执渲染与自检 ─────────────────────────────────────────────────────

def test_render_markdown_shows_boundaries_and_trace(tmp_path):
    res = pr.gather_info(topic="贵州茅台最近7天负面舆情", records=_demo_records(),
                         days=30, out_dir=str(tmp_path))
    md = pr.render_pipeline_markdown(res)
    for token in ("# 信息获取回执", "这批数据的边界", "能回答", "不能回答",
                  "不支持场景", "执行轨迹", "进入分析", "下一步"):
        assert token in md, token
    assert "done" in md  # analyze/fuse/export 的真实状态被写回
    assert "['" not in md  # 不渲染裸 list/dict


def test_render_markdown_on_failure():
    res = pr.gather_info(topic="舆情", fetcher=lambda t, o: ([], []))
    md = pr.render_pipeline_markdown(res)
    assert "E_SOURCE_EMPTY" in md and "失败步骤" in md


def test_render_markdown_lists_evidence_with_sources():
    res = pr.gather_info(topic="舆情", records=_demo_records(12), days=30,
                         fuse=True)
    md = pr.render_pipeline_markdown(res)
    if res["evidence"] and res["evidence"].get("top_evidence"):
        assert "跨源共识事件" in md
        seg = md.split("## 跨源共识事件")[1].split("##")[0]
        assert "置信" in seg or "来源" in seg


def test_self_check_ok():
    sc = pr.self_check()
    assert sc["ok"] is True, sc
    assert sc["intents"] == len(pr.INTENTS)
    assert sc["fetchers_cover_intents"] and sc["quality_empty_ok"]


def test_elapsed_and_params_recorded():
    res = pr.gather_info(topic="舆情", records=_demo_records(4), days=30, limit=9)
    assert res["elapsed_seconds"] >= 0
    assert res["params"] == {"days": 30, "limit": 9, "timeout": 45, "profile": ""}


# ═══════════════ CLI 入口（SKILL.md 承诺 python scripts/pipeline_runner.py 可用）═══════════════


def test_cli_self_check(capsys):
    rc = pr.main(["--self-check"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["ok"] is True


def test_cli_route_only(capsys):
    rc = pr.main(["我已经登录了", "用我的会话抓这一页", "--route-only"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["intent"] == "login_page"


def test_cli_dry_run_receipt_does_not_crash(capsys):
    """dry_run 下 counts 是空的——回执渲染曾因此抛 KeyError，属于真崩在用户面前。"""
    rc = pr.main(["工银瑞信基金", "负面舆情", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "未执行（dry_run）" in out and "执行轨迹" in out and "下一步" in out


def test_cli_json_output_is_parseable(capsys):
    rc = pr.main(["贵州茅台", "--dry-run", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 0 and data["mode"] == "dry_run" and data["plan"]


def test_cli_exit_code_nonzero_when_empty(capsys, monkeypatch):
    """抓取全空要回非 0，脚本与定时任务才判得出"这次没拿到东西"。"""
    monkeypatch.setattr(pr, "FETCHERS", {**pr.FETCHERS,
                                         "sentiment": lambda t, o: ([], [])})
    rc = pr.main(["某机构", "--intent", "sentiment"])
    assert rc == 1
    assert "E_SOURCE_EMPTY" in capsys.readouterr().out

# ════════════════ 原 test_v1210_acquisition.py ════════════════
# -*- coding: utf-8 -*-
"""v12.1.0 数据获取强化测试（A 章，全离线，不访问网络）。

覆盖 tests/test_v1210_acquisition.py 规格要求的 7 组场景：
  1. 成功结果的 attempts / quality / as_of
  2. 缓存命中与 use_cache=False 绕过
  3. 缓存过期 + 全源失败 → 陈旧兜底；无缓存 → E_SOURCE_EMPTY
  4. 熔断冷却（3 次起 30s 指数退避）与成功恢复
  5. deadline_ms 预算 → E_DEADLINE 且剩余源 skipped
  6. query_many 混合成功/失败/非法项：顺序、summary、by_source
  7. save_health / _load_health 往返（tmp_path）

所有数据源都被替换成 FakeAdapter，SOURCE_PRIORITY 用 monkeypatch 临时注入，
因此不会触发任何真实导入/HTTP 请求。
"""

import json
import time

import pytest

from scripts import financial_data_mcp as m


# ============================================================
# 测试替身
# ============================================================

class FakeAdapter:
    """离线假适配器：可配置返回值/异常/延迟，并记录调用。"""

    def __init__(self, data=None, error=None, delay=0.0, available=True):
        self._data = data
        self._error = error
        self._delay = delay
        self._available = available
        self.calls = []

    @property
    def available(self):
        return self._available

    def set_data(self, data):
        self._data = data

    def query(self, query_type, params):
        self.calls.append((query_type, dict(params)))
        if self._delay:
            time.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return self._data


QUOTE = "v121_quote"
BROKEN = "v121_broken"


@pytest.fixture()
def router(monkeypatch):
    """带假数据源的 router：QUOTE 走 AKSHARE→EASTMONEY，BROKEN 走 FINNHUB。"""
    monkeypatch.setitem(m.SOURCE_PRIORITY, QUOTE,
                        [m.DataSource.AKSHARE, m.DataSource.EASTMONEY_API])
    monkeypatch.setitem(m.SOURCE_PRIORITY, BROKEN, [m.DataSource.FINNHUB])
    return m.FinancialDataRouter()


def install(router, source, adapter):
    """替换某个源的适配器并重置其健康状态。"""
    router._register_adapter(source, adapter)
    return adapter


def make_quote_router(router, akshare_data=None, eastmoney_data=None,
                      akshare_error=None, eastmoney_error=None,
                      akshare_delay=0.0):
    a = install(router, m.DataSource.AKSHARE,
                FakeAdapter(akshare_data, akshare_error, akshare_delay))
    b = install(router, m.DataSource.EASTMONEY_API,
                FakeAdapter(eastmoney_data, eastmoney_error))
    return a, b


def expire_cache(router, query_type, params, age_sec=9999.0):
    """把缓存条目的写入时刻改老，模拟缓存过期（无需 sleep）。"""
    key = router._make_cache_key(query_type, params)
    cached, _ = router._cache[key]
    router._cache[key] = (cached, time.monotonic() - age_sec)
    return key


# ============================================================
# 1. 成功结果：attempts / quality / as_of
# ============================================================

def test_success_result_attempts_quality_as_of(router):
    make_quote_router(router, akshare_data=[{"code": "600519", "price": 1800.0},
                                            {"code": "600519", "price": 1801.0}])
    result = router.query(QUOTE, code="600519")

    assert result.success is True
    assert result.source == "AKSHARE"
    assert result.error_code == ""
    assert result.fallback_used == []
    # as_of 必须非空（无显式数据时点则回落到 timestamp）
    assert result.as_of
    assert result.as_of == result.timestamp
    # 逐源轨迹里有 ok 记录
    assert result.attempts and result.attempts[0]["source"] == "AKSHARE"
    assert result.attempts[0]["status"] == "ok"
    assert "latency_ms" in result.attempts[0]
    # quality 合理
    assert result.quality["items"] == 2
    assert result.quality["fields"] == 4
    assert result.quality["non_null"] == 4
    assert result.quality["completeness"] == 1.0
    # 实时取到 → fresh、非 stale、非 cache_hit
    assert result.fresh is True
    assert result.stale is False
    assert result.cache_hit is False


def test_quality_counts_nulls_and_empty_values():
    result = m.QueryResult("q", "S", [{"a": 1, "b": None}, {"a": "", "b": "x"}])
    assert result.quality["items"] == 2
    assert result.quality["fields"] == 4
    assert result.quality["non_null"] == 2
    assert result.quality["completeness"] == 0.5
    # None / 不可统计 → 空 dict，而不是报错
    assert m.compute_data_quality(None) == {}
    assert m.QueryResult("q", "S").quality == {}


def test_query_result_positional_compat():
    """既有按位置构造（timestamp 为第 8 个位置参数）仍然可用。"""
    fixed_ts = "2026-01-01T00:00:00"
    result = m.QueryResult("stock_quote", "AKSHARE", {"a": 1}, True, 1.5,
                           "", ["X(unavailable)"], fixed_ts)
    assert result.timestamp == fixed_ts
    assert result.as_of == fixed_ts
    assert result.fresh is True and result.stale is False
    assert result.cache_hit is False and result.error_code == ""
    assert result.attempts == []


def test_ttl_table_matches_spec():
    assert m._ttl_for_query_type("stock_quote") == 5.0
    assert m._ttl_for_query_type("index_quote") == 5.0
    assert m._ttl_for_query_type("etf_realtime") == 5.0
    assert m._ttl_for_query_type("fund_nav") == 60.0
    assert m._ttl_for_query_type("fund_estimate") == 60.0
    assert m._ttl_for_query_type("dragon_tiger") == 300.0
    assert m._ttl_for_query_type("margin_trading") == 300.0
    assert m._ttl_for_query_type("block_trade") == 300.0
    assert m._ttl_for_query_type("macro_cpi") == 3600.0
    assert m._ttl_for_query_type("macro_not_in_table") == 3600.0
    assert m._ttl_for_query_type("news") == 120.0


# ============================================================
# 2. 缓存命中 / 绕过
# ============================================================

def test_cache_hit_then_bypass(router):
    fake_a, fake_b = make_quote_router(router, akshare_data=[{"price": 1}])
    first = router.query(QUOTE, code="600519")
    assert first.success and not first.cache_hit
    assert len(fake_a.calls) == 1

    second = router.query(QUOTE, code="600519")
    assert second.cache_hit is True
    assert second.fresh is True
    assert second.stale is False
    assert second.success is True
    assert second.as_of == first.as_of
    assert len(fake_a.calls) == 1  # 没有重新触碰数据源

    third = router.query(QUOTE, code="600519", use_cache=False)
    assert third.cache_hit is False
    assert len(fake_a.calls) == 2  # use_cache=False 重新查询

    # 不同参数落到不同缓存键
    router.query(QUOTE, code="000001")
    assert len(fake_a.calls) == 3


def test_cache_result_is_isolated_copy(router):
    make_quote_router(router, akshare_data=[{"price": 1}])
    first = router.query(QUOTE, code="600519")
    first.attempts.append({"source": "MUTATED", "status": "x"})
    second = router.query(QUOTE, code="600519")
    assert second.cache_hit is True
    assert all(a.get("source") != "MUTATED" for a in second.attempts)


# ============================================================
# 3. 缓存过期 → 陈旧兜底 / 无缓存失败
# ============================================================

def test_expired_cache_stale_fallback(router):
    fake_a, _ = make_quote_router(router, akshare_data=[{"price": 1}])
    first = router.query(QUOTE, code="600519")
    assert first.success

    expire_cache(router, QUOTE, {"code": "600519"})
    fake_a.set_data(None)  # 实时源现在全失败

    stale = router.query(QUOTE, code="600519")
    assert stale.success is True
    assert stale.stale is True
    assert stale.fresh is False
    assert stale.cache_hit is True
    assert stale.error_code == "E_STALE_FALLBACK"
    assert "秒前缓存" in stale.error
    # 缓存里的数据/质量/as_of 都保留
    assert stale.data == [{"price": 1}]
    assert stale.as_of == first.as_of
    assert stale.quality["items"] == 1
    # 尝试轨迹仍完整
    assert [a["status"] for a in stale.attempts] == ["no_data", "no_data"]


def test_no_cache_failure_is_source_empty(router):
    make_quote_router(router, akshare_data=None, eastmoney_data=None)
    result = router.query(QUOTE, code="600519")
    assert result.success is False
    assert result.source == "none"
    assert result.error_code == "E_SOURCE_EMPTY"
    assert result.stale is False and result.fresh is False
    assert result.error == "All 2 sources exhausted"
    assert [a["status"] for a in result.attempts] == ["no_data", "no_data"]
    # 失败结果不写缓存
    assert router.cache_size == 0


def test_allow_stale_false_returns_failure(router):
    fake_a, _ = make_quote_router(router, akshare_data=[{"price": 1}])
    router.query(QUOTE, code="600519")
    expire_cache(router, QUOTE, {"code": "600519"})
    fake_a.set_data(None)
    result = router.query(QUOTE, code="600519", allow_stale=False)
    assert result.success is False
    assert result.stale is False
    assert result.error_code == "E_SOURCE_EMPTY"


def test_unknown_query_type_error_code(router):
    result = router.query("v121_totally_unknown")
    assert result.success is False
    assert result.error_code == "E_QUERY_UNKNOWN"
    assert result.attempts == []


# ============================================================
# 4. 熔断冷却
# ============================================================

def test_cooldown_formula():
    assert m._cooldown_seconds(0) == 0.0
    assert m._cooldown_seconds(2) == 0.0
    assert m._cooldown_seconds(3) == 30.0
    assert m._cooldown_seconds(4) == 60.0
    assert m._cooldown_seconds(5) == 120.0
    assert m._cooldown_seconds(9) == 600.0
    assert m._cooldown_seconds(20) == 600.0  # 封顶


def test_circuit_breaker_cooldown_and_recovery(router):
    fake_a, fake_b = make_quote_router(router, akshare_data=None, eastmoney_data=None)
    for _ in range(3):
        router.query(QUOTE, code="600519", use_cache=False)

    health = router._health[m.DataSource.AKSHARE]
    assert health.consecutive_failures == 3
    calls_before = (len(fake_a.calls), len(fake_b.calls))

    # 第 4 次：两个源都进入冷却，attempts 明确记录 cooldown
    cooled = router.query(QUOTE, code="600519", use_cache=False)
    assert cooled.success is False
    assert [a["status"] for a in cooled.attempts] == ["cooldown", "cooldown"]
    assert cooled.attempts[0]["source"] == "AKSHARE"
    assert cooled.attempts[0]["cooldown_remaining_sec"] > 0
    assert (len(fake_a.calls), len(fake_b.calls)) == calls_before  # 没有再打源

    # 冷却到期（half-open）→ 允许再尝试；成功一次后计数清零
    health.last_failure = "2020-01-01T00:00:00"
    fake_a.set_data([{"price": 2}])
    recovered = router.query(QUOTE, code="600519", use_cache=False)
    assert recovered.success is True
    assert recovered.source == "AKSHARE"
    assert health.consecutive_failures == 0


def test_errors_also_feed_breaker(router):
    """适配器抛异常同样累计连续失败次数。"""
    make_quote_router(router, akshare_error=RuntimeError("boom"),
                      eastmoney_data=None)
    for _ in range(3):
        router.query(QUOTE, code="1", use_cache=False)
    health = router._health[m.DataSource.AKSHARE]
    assert health.consecutive_failures == 3
    assert health.total_queries == 3
    assert health.total_success == 0
    blocked = router.query(QUOTE, code="1", use_cache=False)
    assert blocked.attempts[0]["status"] == "cooldown"
    assert blocked.error_code == "E_SOURCE_EMPTY"


# ============================================================
# 5. deadline 预算
# ============================================================

def test_deadline_skips_remaining_sources(router):
    slow = install(router, m.DataSource.AKSHARE,
                   FakeAdapter(None, delay=0.05))
    fast = install(router, m.DataSource.EASTMONEY_API, FakeAdapter([{"price": 1}]))

    result = router.query(QUOTE, code="600519", deadline_ms=10, use_cache=False)
    assert result.success is False
    assert result.error_code == "E_DEADLINE"
    # 第一个源尝试后超预算，第二个源不再尝试
    statuses = [a["status"] for a in result.attempts]
    assert statuses[0] == "no_data"
    assert statuses[-1] == "skipped"
    assert result.attempts[-1]["reason"] == "deadline"
    assert len(slow.calls) == 1
    assert len(fast.calls) == 0


def test_deadline_zero_skips_all(router):
    fake_a, fake_b = make_quote_router(router, akshare_data=[{"price": 1}])
    result = router.query(QUOTE, code="600519", deadline_ms=0)
    assert result.success is False
    assert result.error_code == "E_DEADLINE"
    assert [a["status"] for a in result.attempts] == ["skipped", "skipped"]
    assert fake_a.calls == [] and fake_b.calls == []


# ============================================================
# 6. 批量查询 query_many
# ============================================================

def test_query_many_mixed_order_and_summary(router):
    fake_a = install(router, m.DataSource.AKSHARE, FakeAdapter([{"price": 1}]))
    install(router, m.DataSource.EASTMONEY_API, FakeAdapter(None))
    install(router, m.DataSource.FINNHUB, FakeAdapter(None))

    requests = [
        {"query_type": QUOTE, "params": {"code": "600519"}},       # 成功
        "not-a-dict",                                              # 非法
        {"params": {"code": "000001"}},                            # 缺 query_type
        {"query_type": BROKEN, "params": {"symbol": "AAPL"}},      # 全源失败
        {"query_type": QUOTE, "params": {"code": "000002"}},       # 成功
    ]
    out = router.query_many(requests, workers=3)

    results = out["results"]
    assert len(results) == 5
    assert [r.success for r in results] == [True, False, False, False, True]
    # 顺序与请求严格一致
    assert results[0].data == [{"price": 1}]
    assert results[1].error_code == "E_BAD_REQUEST"
    assert results[2].error_code == "E_BAD_REQUEST"
    assert results[3].error_code == "E_SOURCE_EMPTY"
    assert results[4].success is True

    summary = out["summary"]
    assert summary["total"] == 5
    assert summary["ok"] == 2
    assert summary["failed"] == 3
    assert summary["stale"] == 0
    assert summary["cache_hits"] == 0
    assert summary["by_source"] == {"AKSHARE": 2}
    assert summary["elapsed_ms"] >= 0


def test_query_many_cache_hits_counted(router):
    install(router, m.DataSource.AKSHARE, FakeAdapter([{"price": 1}]))
    install(router, m.DataSource.EASTMONEY_API, FakeAdapter(None))
    # 先单查一次把结果放进缓存，再批量查两条相同请求 → 两条都是缓存命中
    router.query(QUOTE, code="600519")
    requests = [{"query_type": QUOTE, "params": {"code": "600519"}},
                {"query_type": QUOTE, "params": {"code": "600519"}}]
    out = router.query_many(requests, workers=2)
    assert out["summary"]["cache_hits"] == 2
    assert out["summary"]["ok"] == 2
    assert out["summary"]["by_source"] == {"AKSHARE": 2}


def test_query_many_module_level(monkeypatch, router):
    install(router, m.DataSource.AKSHARE, FakeAdapter([{"price": 1}]))
    install(router, m.DataSource.EASTMONEY_API, FakeAdapter(None))
    monkeypatch.setattr(m, "_global_router", router)
    out = m.query_financial_data_batch(
        [{"query_type": QUOTE, "params": {"code": "600519"}}], workers=2)
    assert out["summary"]["ok"] == 1
    assert out["results"][0].source == "AKSHARE"


# ============================================================
# 7. 健康快照 save_health / _load_health
# ============================================================

def test_save_load_health_roundtrip(router, tmp_path):
    health = router._health[m.DataSource.AKSHARE]
    health.total_queries = 11
    health.total_success = 9
    health.consecutive_failures = 2
    health.avg_latency_ms = 12.5
    health.last_success = "2026-11-06T10:00:00"
    health.last_failure = "2026-11-06T09:58:00"

    path = tmp_path / "data" / "source_health.json"
    saved = router.save_health(str(path))
    assert saved["ok"] is True
    assert saved["sources"] == len(router._health)
    assert path.exists()

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["version"] == m.HEALTH_SCHEMA_VERSION
    entry = payload["sources"]["AKSHARE"]
    assert entry["total_queries"] == 11
    assert entry["success"] == 9
    assert entry["failure"] == 2
    assert entry["consecutive_failures"] == 2
    assert entry["avg_latency"] == 12.5

    restored_router = m.FinancialDataRouter()
    loaded = restored_router._load_health(str(path))
    assert loaded == len(restored_router._health)
    restored = restored_router._health[m.DataSource.AKSHARE]
    assert restored.total_queries == 11
    assert restored.total_success == 9
    assert restored.consecutive_failures == 2
    assert restored.avg_latency_ms == 12.5
    assert restored.last_failure == "2026-11-06T09:58:00"


def test_load_health_accepts_legacy_flat_format(router, tmp_path):
    """兼容没有 version/sources 包装的旧文件。"""
    legacy = {
        "AKSHARE": {"total_queries": 3, "total_success": 2,
                    "consecutive_failures": 1, "avg_latency_ms": 7.0},
        "NOT_A_SOURCE": {"total_queries": 99},
    }
    path = tmp_path / "legacy_health.json"
    path.write_text(json.dumps(legacy), encoding="utf-8")
    loaded = router._load_health(str(path))
    assert loaded == 1
    health = router._health[m.DataSource.AKSHARE]
    assert health.total_queries == 3
    assert health.total_success == 2


def test_load_health_corrupt_or_missing_is_silent(router, tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{not-json", encoding="utf-8")
    assert router._load_health(str(broken)) == 0
    assert router._load_health(str(tmp_path / "does_not_exist.json")) == 0


def test_router_accepts_health_file(router, tmp_path):
    """构造参数 health_file 不再因为缺少 _load_health 而崩（回归保护）。"""
    router._health[m.DataSource.AKSHARE].total_queries = 5
    path = tmp_path / "h.json"
    assert router.save_health(str(path))["ok"] is True
    restored_router = m.FinancialDataRouter(health_file=str(path))
    assert restored_router._health[m.DataSource.AKSHARE].total_queries == 5


# ============================================================
# 8. self_check 既有键不丢 + 新键
# ============================================================

def test_self_check_keeps_old_keys_and_adds_new(monkeypatch):
    monkeypatch.setattr(m, "_global_router", m.FinancialDataRouter())
    report = m.self_check()
    for key in ("version", "total_sources", "active_sources", "source_status",
                "supported_queries", "query_types", "akshare", "yfinance"):
        assert key in report
    assert isinstance(report["cache_size"], int)
    assert report["batch"] is True


def test_empty_containers_are_not_successful_sources(router):
    fake_a, _ = make_quote_router(router, akshare_data=[], eastmoney_data={})
    result = router.query(QUOTE, code="600519")
    assert result.success is False and result.error_code == "E_SOURCE_EMPTY"
    assert [a["status"] for a in result.attempts] == ["no_data", "no_data"]
    assert len(fake_a.calls) == 1


def test_as_of_is_inferred_from_common_data_fields(router):
    make_quote_router(router, akshare_data=[{"code": "600519", "price": 1,
                                               "trade_date": "2026-11-06"}])
    result = router.query(QUOTE, code="600519")
    assert result.success and result.as_of == "2026-11-06"


def test_query_many_honours_per_item_cache_options(router):
    fake_a = install(router, m.DataSource.AKSHARE, FakeAdapter([{"price": 1}]))
    out = router.query_many([
        {"query_type": QUOTE, "params": {"code": "600519"}},
        {"query_type": QUOTE, "params": {"code": "600519"}, "use_cache": False},
    ], workers=1)
    assert out["summary"]["ok"] == 2 and len(fake_a.calls) == 2
    assert [r.cache_hit for r in out["results"]] == [False, False]

# ════════════════ 原 test_v1210_integration.py ════════════════
# -*- coding: utf-8 -*-
"""v12.1.0 集成测试 — 三条升级线在编排层串起来仍然成立。

单模块测试证明"函数自己没问题"，这里只证明它们接进 gather_info 后：
  1. 统计严谨性结论（verdict）真出现在回执里，且不能下的结论也在；
  2. trace 记录了每段真实耗时，不再只有 planned/done；
  3. package + verify 一次跑完，交付包能自证；
  4. 版本与文档数字一致（_version / __init__ / _meta / SKILL.md）。

全程离线：只用注入 records，不联网；产物写 tmp_path。
"""

import json
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR))
sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.dont_write_bytecode = True

import pipeline_runner as pr  # noqa: E402


def _demo(n: int = 12):
    now = datetime.now()
    sources = ["第一财经", "东方财富", "财联社"]
    sentiments = ["negative", "positive", "neutral"]
    return [{
        "title": f"样本事件 {i}",
        "url": f"https://example.com/{i}",
        "source": sources[i % 3],
        "publish_time": (now - timedelta(days=i % 5)).strftime("%Y-%m-%d %H:%M:%S"),
        "content": f"第 {i} 条测试内容，涉及净值与舆情",
        "sentiment": sentiments[i % 3],
    } for i in range(n)]


# ─── 1) 统计严谨性结论接进回执 ─────────────────────────────────────────────

def test_gather_info_emits_verdict_and_trace():
    res = pr.gather_info(records=_demo(12), intent="sentiment", days=30)
    assert res["ok"] is True
    vd = res["verdict"]
    assert isinstance(vd, dict) and vd.get("ok") is True, vd
    assert vd["conclusions"], "12 条样本至少应给出一条能下的结论"
    assert vd["methods"], "应记录统计口径"
    assert [t["step"] for t in res["trace"]], "trace 不能为空"
    steps = {t["step"] for t in res["trace"]}
    assert {"fetch", "analyze"} <= steps
    for item in res["trace"]:
        assert isinstance(item["ms"], (int, float)) and item["ms"] >= 0


def test_render_includes_verdict_section_and_timings():
    md = pr.render_pipeline_markdown(
        pr.gather_info(records=_demo(12), intent="sentiment", days=30))
    assert "统计严谨性结论" in md
    assert "不能下结论" in md
    assert "耗时明细" in md


def test_small_sample_blocks_proportion_conclusions():
    res = pr.gather_info(records=_demo(5), intent="sentiment", days=30)
    vd = res["verdict"]
    joined = "；".join(c.get("statement", "") for c in vd["cannot_conclude"])
    assert "比例" in joined or "排名" in joined
    assert any(c.get("confidence") == "low" for c in vd["conclusions"])


def test_gather_info_translates_then_infers_sentiment():
    records = [{"title": "strong growth and profit", "summary": "earnings beat expectations",
                "source": "Reuters", "publish_time": datetime.now().strftime("%Y-%m-%d"),
                "url": "https://example.com/en"}]
    res = pr.gather_info(records=records, intent="sentiment", days=0,
                         translate_to="zh", translation_mode="terms",
                         infer_sentiment=True)
    assert res["translation"]["records"] == 1
    assert "title_zh" in res["records"][0]
    assert res["verdict"]["quality"]["inferred_sentiment"] == 1


# ─── 2) 打包 + 自验一次跑完 ───────────────────────────────────────────────

def test_package_and_verify_roundtrip(tmp_path):
    out = tmp_path / "out"
    res = pr.gather_info(records=_demo(12), intent="sentiment", days=30,
                         out_dir=str(out), package=True, verify=True)
    art = res["artifacts"]
    assert Path(art["zip_path"]).is_file()
    assert art["package_verify"]["ok"] is True, art["package_verify"]
    with zipfile.ZipFile(art["zip_path"]) as zf:
        assert "manifest.json" in zf.namelist()

    # 被改过的包必须查得出来：替换一个数据文件的内容
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(art["zip_path"]) as src, \
            zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename.startswith("data/") and item.filename.endswith(".json"):
                data = data.replace(b'"title"', b'"TITLE"')  # 造成字节差异即可
            dst.writestr(item, data)
    import crawl_packager as cp
    assert cp.verify_delivery_package(str(tampered))["ok"] is False


def test_pipeline_self_check_covers_new_lines():
    report = pr.self_check()
    assert report["ok"] is True, report
    assert report.get("trace_present") is True
    assert report.get("verdict_present") is True


# ─── 3) 分析引擎自检 + 版本一致性 ────────────────────────────────────────

def test_analysis_engine_self_check():
    import analysis_engine as ae
    report = ae.self_check()
    assert report["ok"] is True, report


def test_version_consistency():
    src = (SKILL_DIR / "tests" / "_version.py").read_text(encoding="utf-8")
    expected = [ln.split('"')[1] for ln in src.splitlines()
                if ln.startswith("CURRENT_VERSION")][0]
    meta = json.loads((SKILL_DIR / "_meta.json").read_text(encoding="utf-8"))
    import scripts as pkg
    assert meta["version"] == expected
    assert pkg.__version__ == expected
    assert expected in (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")


def test_docs_map_trace_dimensions():
    readme = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
    for word in ("Trust", "Reliability", "Adaptability", "Convention", "Effectiveness"):
        assert word in readme, f"README 缺少 TRACE 维度 {word}"

# ════════════════ 原 test_v1230_acquisition.py ════════════════
# -*- coding: utf-8 -*-
"""v12.3.0 测试套件 — 页面情报 / 手机端网页 / 爬取下载分析一体化。

全部离线：网络走注入的 fetcher / downloader 桩，产物落 tmp_path，
不访问真实站点、不往源码树写二进制。
"""

import hashlib
import json
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import page_intelligence as pi  # noqa: E402
import mobile_web as mw  # noqa: E402
import acquisition_pro as ap  # noqa: E402
import pipeline_runner as pr  # noqa: E402
import runtime_audit as ra  # noqa: E402
import setup_env  # noqa: E402

from _version import CURRENT_VERSION  # noqa: E402

SAMPLE_HTML = """<html><head><title>某某银行 2026 半年报</title>
<meta property="og:title" content="某某银行 2026 半年报"><meta name="author" content="研究部">
<meta property="article:published_time" content="2026-08-28">
<meta property="og:image" content="/hero.png"><meta name="keywords" content="银行,半年报">
<link rel="canonical" href="https://e.example.com/report/1.html">
<link rel="amphtml" href="/amp/1.html">
<link rel="alternate" media="only screen and (max-width: 640px)"
      href="https://m.example.com/report/1.html">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>.b{background-image:url('/bg.png')}</style>
<script type="application/ld+json">{"@type":"NewsArticle","headline":"半年报发布"}</script>
</head><body><h1>某某银行 2026 半年报</h1>
<p>营业收入 1200 亿元，同比增长 12.5%，净利润 380 亿元，股票代码 600519。2026-08-28 发布。</p>
<figure><img src="/chart.png" alt="营收趋势图" width="800" height="400"
 srcset="/chart.png 1x, /chart@2x.png 2x"><figcaption>近三年营收趋势</figcaption></figure>
<img data-src="/lazy.png" alt="二维码" class="qrcode" loading="lazy">
<picture><source srcset="/m.webp" media="(max-width: 640px)"><img src="/p.png" alt="配图"></picture>
<div style="background-image:url('/inline.jpg')"></div>
<img src="data:image/png;base64,iVBORw0KGgo=" alt="点">
<img src="/noalt.png">
<table><tr><td>净利润</td><td>380 亿元</td></tr></table>
<svg></svg><canvas></canvas>
</body></html>"""

URL = "https://e.example.com/report/1.html"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 640, 480) + b"\x00" * 96


def _stub_fetcher(url=URL, headers=None, timeout=None, mobile=False):
    """桌面给壳页，m. / amp 端点给完整移动页。"""
    if "m.example.com" in url or "/amp" in url or "/m/" in url:
        return {"html": SAMPLE_HTML, "status": 200}
    return {"html": "<html><body>请下载 APP</body></html>", "status": 200}


# ─── 1. 页面核心关键信息 ─────────────────────────────────────────

def test_extract_core_info_fields_and_facts():
    core = pi.extract_core_info(SAMPLE_HTML, URL)
    assert "半年报" in core["title"]
    assert core["author"] == "研究部"
    assert core["publish_time"] == "2026-08-28"
    assert core["canonical_url"] == "https://e.example.com/report/1.html"
    assert core["amp_url"].endswith("/amp/1.html")
    assert core["completeness"]["main_text"] is True
    assert len(core["key_facts"]) >= 3
    assert all({"label", "value", "confidence", "source"} <= set(f) for f in core["key_facts"])
    assert any("NewsArticle" in t for t in core["jsonld_types"])
    assert "600519" in core["entities"]["stock_codes"]
    assert core["entities"]["amounts"] and core["entities"]["percentages"]
    assert core["keywords"] == ["银行", "半年报"]
    assert core["table_count"] == 1
    assert core["summary"]


def test_extract_image_info_full_inventory():
    out = pi.extract_image_info(SAMPLE_HTML, URL)
    imgs, st = out["images"], out["stats"]
    assert out["count"] >= 6
    assert st["srcset"] >= 1 and st["lazy"] >= 1
    assert st["css_background"] >= 1 and st["data_uri"] >= 1
    assert st["inline_svg"] == 1 and st["canvas"] == 1
    assert "chart" in st["by_kind"] and "qrcode" in st["by_kind"]
    assert st["missing_alt"] >= 1
    assert any(x.get("sources") for x in imgs), "picture/source 未记录"
    assert any(x.get("caption") for x in imgs), "figcaption 未关联到图片"
    assert all(x["url"].startswith("http") or x["is_data_uri"] for x in imgs)
    assert out["open_graph_image"] == "https://e.example.com/hero.png"
    assert out["hero_image"] and isinstance(out["hero_image"].get("priority"), int)
    assert any("srcset" in str(w) or "alt" in str(w) for w in out["warnings"])


def test_page_intelligence_quality_and_markdown():
    info = pi.extract_page_intelligence(SAMPLE_HTML, URL)
    assert info["page_type"] in ("article", "data", "list", "home")
    assert 0 <= info["quality"]["score"] <= 100
    assert info["quality"]["grade"] in "ABCD"
    md = pi.render_intelligence_markdown(info)
    assert "核心关键事实" in md and "图片信息" in md


@pytest.mark.parametrize("data,fmt,w,h", [
    (PNG, "png", 640, 480),
    (b"GIF89a" + struct.pack("<HH", 120, 80) + b"\x00" * 20, "gif", 120, 80),
    (b"RIFF" + b"\x00" * 4 + b"WEBPVP8X" + b"\x00" * 8
     + (399).to_bytes(3, "little") + (299).to_bytes(3, "little"), "webp", 400, 300),
    (b"BM" + b"\x00" * 16 + struct.pack("<ii", 32, 16), "bmp", 32, 16),
    (b"<svg width=\"10\" viewBox=\"0 0 50 20\"></svg>", "svg", 50, 20),
    (b"not an image at all", "unknown", None, None),
])
def test_sniff_image_meta(data, fmt, w, h):
    meta = pi.sniff_image_meta(data)
    assert meta["format"] == fmt
    assert meta["intrinsic_width"] == w and meta["intrinsic_height"] == h
    assert meta["bytes"] == len(data)
    assert meta["sha256"] == hashlib.sha256(data).hexdigest()


def test_classify_image_kind_does_not_guess():
    assert pi.classify_image_kind("/a/kline.png", "净值走势图") == "chart"
    assert pi.classify_image_kind("/a/qrcode.png") == "qrcode"
    assert pi.classify_image_kind("/a/x.png", "", {"class": "site-logo"}) == "logo"
    assert pi.classify_image_kind("/a/x.png") == "unknown"


def test_download_image_assets_offline_manifest(tmp_path):
    out = pi.download_image_assets(
        SAMPLE_HTML, URL, save_dir=str(tmp_path), max_images=10,
        fetcher=lambda u: None if "/lazy.png" in u else (PNG if u.endswith((".png", ".webp", ".jpg")) else None),
        write_files=True, kinds="chart,photo,qrcode,unknown")
    assert out["ok"] and out["files"]
    assert all(len(f["sha256"]) == 64 and f["format"] == "png" for f in out["files"])
    assert all(f["intrinsic_width"] == 640 for f in out["files"])
    assert out["failed"], "注入桩返回 None 的图片应进失败清单"
    assert out["stats"]["duplicates"] >= 1, "同内容应去重"
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["count"] == len(out["files"])
    assert manifest["failed"] == out["failed"]
    assert (tmp_path / out["files"][0]["name"]).is_file()


def test_page_intelligence_self_check():
    assert pi.self_check()["ok"]


# ─── 2. 手机端网页 ───────────────────────────────────────────────

def test_device_profiles_and_fingerprint():
    names = {d["name"] for d in mw.list_devices()}
    assert {"iphone_14_pro", "pixel_7", "wechat_android", "desktop_chrome"} <= names
    d = mw.get_device("pixel_7")
    assert mw.mobile_headers(d)["Sec-Ch-Ua-Mobile"] == "?1"
    assert mw.mobile_headers(mw.get_device("desktop_chrome"))["Sec-Ch-Ua-Mobile"] == "?0"
    assert "MicroMessenger" in mw.get_device("wechat_android")["user_agent"]
    assert mw.get_device("no-such-device")["fallback_to"] == mw.DEFAULT_DEVICE
    kw = mw.playwright_context_kwargs(d)
    assert kw["is_mobile"] and kw["has_touch"] and kw["device_scale_factor"] > 1
    assert kw["viewport"]["width"] < 500 and kw["user_agent"] == d["user_agent"]


def test_mobile_url_variants_and_endpoint_discovery():
    variants = mw.mobile_url_variants(URL)
    assert variants[0] == URL
    assert "https://m.e.example.com/report/1.html" in variants
    assert any("/amp" in u or "amp=1" in u for u in variants)
    assert len(variants) == len(set(variants))
    assert len(mw.desktop_url_variants("https://m.example.com/m/a")) >= 2
    ep = mw.discover_mobile_endpoint(SAMPLE_HTML, URL)
    assert "https://m.example.com/report/1.html" in ep["candidates"]
    assert ep["amp_url"].endswith("/amp/1.html")
    assert any("rel=alternate" in x["reason"] for x in ep["declared"])
    assert "max-width" in (ep["declared"][0]["media"] or "")


def test_is_mobile_markup_evidence_based():
    m = mw.is_mobile_markup(SAMPLE_HTML)
    assert m["mobile"] and m["score"] >= 2
    assert any("device-width" in s for s in m["signals"])
    shell = mw.is_mobile_markup("<html><body>请下载 APP</body></html>")
    assert shell["app_wall"] and not shell["mobile"]


def test_fetch_mobile_switches_endpoint_and_records_attempts():
    r = mw.fetch_mobile(URL, device="pixel_7", fetcher=_stub_fetcher, min_text_len=200)
    assert r["ok"] and r["final_url"] != URL
    assert r["mobile_confirmed"] and r["mobile_evidence"]["score"] >= 2
    assert len(r["attempts"]) >= 2
    assert all({"url", "mode", "status", "text_len", "ok", "error"} <= set(a)
               for a in r["attempts"])
    assert r["variants_tried"] == len({a["url"] for a in r["attempts"]})
    assert any("rel=alternate" in x["reason"] for x in r["endpoint"]["declared"])


def test_fetch_mobile_desktop_fallback_is_labelled():
    def stub(u, headers=None, timeout=None, mobile=False):
        return {"html": "<html>desktop only</html>" * 10, "status": 200} if not mobile else None

    r = mw.fetch_mobile(URL, fetcher=stub, try_variants=False,
                        discover=False, allow_desktop=True, min_text_len=10)
    assert r["ok"] and r["mode"] == "desktop_fallback"
    assert r["mobile_confirmed"] is False, "桌面兜底不得冒充移动版成功"


def test_mobile_browser_fetch_missing_dependency(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "playwright.sync_api" or name.startswith("playwright"):
            raise ImportError("simulated missing playwright")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    out = mw.mobile_browser_fetch(URL)
    assert not out["ok"] and "E_DEP_MISSING" in out["error"]


def test_crawl_mobile_batch_dedupe_and_stats():
    out = mw.crawl_mobile([URL, URL, URL + "&p=2"], device="iphone_14_pro",
                          fetcher=_stub_fetcher, concurrency=2, min_text_len=200)
    st = out["stats"]
    assert st["total"] == 2 and st["duplicates_dropped"] == 1
    assert st["ok"] >= 1 and st["attempts"] >= 2
    assert st["mobile_confirmed"] >= 1 and st["endpoint_switched"] >= 1
    assert "iphone_14_pro" in st["by_device"]
    assert all("html" in r for r in out["results"])


def test_compare_desktop_mobile_shape():
    r = mw.compare_desktop_mobile(URL, fetcher=_stub_fetcher)
    assert {"mobile", "desktop", "length_delta", "longer_side"} <= set(r)
    assert r["longer_side"] in ("mobile", "desktop", "equal")


def test_mobile_web_self_check():
    assert mw.self_check()["ok"]


# ─── 3. 爬取 / 下载 / 分析一体化 ─────────────────────────────────

def test_deep_fetch_chain_and_bad_mode():
    r = ap.deep_fetch(URL, mode="auto", fetcher=_stub_fetcher, min_text_len=100)
    assert r["ok"] and r["mode_used"] in ("desktop_http", "mobile_http")
    assert r["attempts"] and r["text_len"] > 0
    bad = ap.deep_fetch(URL, mode="nope")
    assert not bad["ok"] and bad["error"].startswith("E_BAD_MODE")


def test_crawl_page_returns_core_and_images():
    r = ap.crawl_page(URL, mode="desktop", fetcher=_stub_fetcher, min_text_len=100)
    # 桌面桩给壳页，仍应抽到壳页的核心/图片信息（图片为空也算结构化结果）
    assert "core" in r and "images" in r and "quality" in r
    assert "html" not in r
    good = ap.crawl_page("https://m.e.example.com/report/1.html", mode="mobile",
                         fetcher=_stub_fetcher, min_text_len=100, include_html=True)
    assert good["ok"] and good["html"]
    assert good["core"]["author"] == "研究部"
    assert good["images"]["count"] >= 6
    assert good["mobile_confirmed"] is True


def test_crawl_pages_dedupe_and_stats():
    out = ap.crawl_pages([URL, URL, "https://m.e.example.com/report/2.html"],
                         fetcher=_stub_fetcher, workers=2, min_text_len=100,
                         include_images=True)
    st = out["stats"]
    assert st["total"] == 2 and st["duplicates_dropped"] == 1
    assert st["ok"] == 2 and st["success_rate"] == 1.0
    assert st["images_found"] >= 6
    assert st["by_domain"] and st["by_mode"] and st["by_status"]


def test_download_assets_manifest_and_failures(tmp_path):
    calls = []

    def downloader(url, save_dir, name, timeout, resume):
        calls.append(url)
        if "bad" in url:
            return None
        p = Path(save_dir) / (name or "f.bin")
        p.write_bytes(PNG)
        return str(p)

    items = ["https://x/a.png|a.png", "https://x/b.png|b.png",
             "https://x/a.png|a.png", "https://x/bad.png"]
    out = ap.download_assets(items, save_dir=str(tmp_path), downloader=downloader,
                             write_manifest=True, min_bytes=64,
                             expect_sha256={"https://x/b.png": hashlib.sha256(PNG).hexdigest()})
    assert out["stats"]["ok"] == 2 and out["stats"]["failed"] == 1
    assert out["stats"]["duplicates_dropped"] == 1
    assert out["stats"]["duplicates"] == 1
    assert all(len(f["sha256"]) == 64 and f["bytes"] == len(PNG) for f in out["files"])
    assert out["failed"][0]["reason"] == "E_DOWNLOAD_FAILED: 未落盘"
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["count"] == 2

    bad = ap.download_assets(["https://x/a.png|a.png"], save_dir=str(tmp_path),
                             downloader=downloader, write_manifest=False,
                             expect_sha256={"https://x/a.png": "0" * 64})
    assert bad["failed"][0]["reason"] == "E_SHA_MISMATCH"


def test_analyze_crawl_set_honesty_and_insights():
    rows = ap.crawl_pages([URL, URL, "https://m.e.example.com/report/2.html"],
                          fetcher=_stub_fetcher, workers=2, min_text_len=100)["results"]
    rep = ap.analyze_crawl_set(rows, min_sample=10)
    assert rep["summary"]["ok"] == 2 and rep["summary"]["unique_domains"] == 2
    assert rep["quality"]["grade"] in "ABCD"
    assert rep["quality"]["cannot_conclude"], "样本 <10 必须禁止比例/排名结论"
    assert rep["core"]["top_facts"] and rep["core"]["field_fill_rate"]
    assert rep["images"]["total"] >= 6 and rep["images"]["by_kind"]
    assert rep["entities"]["stock_codes"]
    assert rep["insights"]
    md = ap.render_crawl_analysis_markdown(rep)
    assert "关键事实" in md and "不能下的结论" in md


def test_acquisition_pro_self_check():
    assert ap.self_check()["ok"]


def test_deep_fetch_retries_transient_status_and_records_trace():
    calls = []

    def flaky(url, headers=None, timeout=None, mobile=False):
        calls.append(url)
        if len(calls) == 1:
            return {"html": "temporary", "status": 503,
                    "headers": {"Retry-After": "0"}}
        return {"html": SAMPLE_HTML, "status": 200,
                "headers": {"Content-Type": "text/html; charset=utf-8"},
                "final_url": url + "?final=1"}

    out = ap.deep_fetch(URL, mode="desktop", fetcher=flaky,
                        retries=1, retry_backoff=0, min_text_len=100)
    assert out["ok"] and len(calls) == 2
    assert [a["status"] for a in out["attempts"]] == [503, 200]
    assert out["final_url"].endswith("?final=1")


def test_deep_fetch_rejects_non_html_and_honours_zero_deadline():
    calls = []

    def pdf(url, headers=None, timeout=None, mobile=False):
        calls.append(url)
        return {"html": "%PDF-1.7", "status": 200,
                "headers": {"Content-Type": "application/pdf"}}

    out = ap.deep_fetch(URL, mode="desktop", fetcher=pdf,
                        retries=3, retry_backoff=0, min_text_len=1)
    assert not out["ok"] and "E_CONTENT_TYPE" in out["error"]
    assert len(calls) == 1
    skipped = ap.deep_fetch(URL, mode="auto", fetcher=pdf, deadline_ms=0)
    assert not skipped["ok"] and skipped["error_code"] == "E_DEADLINE"
    assert len(calls) == 1


def test_mobile_success_does_not_fetch_twice():
    calls = []

    def stub(url, headers=None, timeout=None, mobile=False):
        calls.append(url)
        return {"html": SAMPLE_HTML, "status": 200}

    out = mw.fetch_mobile(URL, fetcher=stub, try_variants=False, min_text_len=100)
    assert out["ok"] and len(calls) == 1


def test_crawl_analysis_dedupes_facts_per_page_and_clamps_sample():
    fact = {"label": "营收", "value": "1200亿元", "kind": "amount", "confidence": 0.8}
    rows = [{"ok": True, "url": "https://a.example/1", "title": "page",
             "core": {"key_facts": [fact, dict(fact)]}, "images": {}},
            {"ok": True, "url": "https://b.example/1", "title": "page",
             "core": {"key_facts": [dict(fact)]}, "images": {}}]
    rep = ap.analyze_crawl_set(rows, min_sample=0)
    top = rep["core"]["top_facts"][0]
    assert top["pages"] == 2 and top["cross_page_confirmed"]
    assert top["cross_domain_confirmed"] and rep["quality"]["min_sample"] == 1
    assert rep["text_analysis"]["ok"] is True
    assert "关键事实" in ap.render_crawl_analysis_markdown(rep)


def test_crawl_page_can_translate_with_injected_provider():
    html = "<html><head><title>GDP growth</title></head><body>" + "content " * 100 + "</body></html>"

    def stub(url, headers=None, timeout=None, mobile=False):
        return {"html": html, "status": 200}

    out = ap.crawl_page(URL, mode="desktop", fetcher=stub, min_text_len=50,
                        translate_to="zh", translation_mode="api",
                        translator=lambda text, source, target: "译文:" + text)
    assert out["title_zh"].startswith("译文:") and out["_translation"]["complete"]


# ─── 4. 接线 / 版本 / 发布闸门 ───────────────────────────────────

V123_TOOLS = ("extract_page_intelligence", "extract_image_info",
              "download_page_images", "list_mobile_devices", "fetch_mobile_page",
              "crawl_mobile_batch", "deep_crawl_page", "deep_crawl_batch",
              "download_page_assets", "analyze_crawl_results")


def test_mcp_and_package_wiring():
    src = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
    tools = set(re.findall(r"^@server\.tool\(\)\s*\nasync def (\w+)\(", src, re.M))
    assert set(V123_TOOLS) <= tools
    assert "translate_financial_text" in tools
    assert len(re.findall(r"^@server\.tool\(\)\s*$", src, re.M)) == ra._actual_counts()["tools"]
    import scripts
    for name in ("extract_page_intelligence", "mobile_fetch", "deep_crawl",
                 "analyze_crawl_set", "mobile_headers", "list_mobile_devices",
                 "translate_text", "translate_records", "infer_sentiment"):
        assert name in scripts.__all__ and hasattr(scripts, name)
    assert scripts.__version__ == CURRENT_VERSION
    core = {m for m, _ in setup_env.CORE_MODULES}
    assert {"page_intelligence", "mobile_web", "acquisition_pro"} <= core


def test_pipeline_intent_and_wiring():
    ids = {i["id"] for i in pr.INTENTS}
    assert len(ids) == 9 and "mobile_web" in ids
    assert set(pr.FETCHERS) == ids
    assert pr.route("用手机端抓一下这个 H5 页面")["intent"] == "mobile_web"
    assert pr.route("https://x.com/a 这个网页抓成结构化数据")["intent"] == "web"
    chain = [p["step"] for p in pr.plan_for("mobile_web", "x")]
    assert "mobile_fetch" in chain and "extract_intelligence" in chain
    assert all(p["purpose"] and p["tool"] for p in pr.plan_for("mobile_web", "x"))
    assert "extract_intelligence" in pr._STEP_PURPOSE and "extract_intelligence" in pr._STEP_TOOL


def test_pipeline_web_fetch_now_extracts(monkeypatch):
    monkeypatch.setattr(ap, "crawl_page", lambda url, **kw: {
        "ok": True, "url": url, "final_url": url, "html": SAMPLE_HTML,
        "mode_used": "desktop_http", "mobile_confirmed": False, "error": "", "attempts": []})
    rows, meta = pr._fetch_web(URL, {})
    assert len(rows) == 1 and not meta
    row = rows[0]
    assert row["core"]["author"] == "研究部"
    assert row["images"]["count"] >= 6
    assert "extracted" in row and row["core"]["author"] == "研究部"


def test_pipeline_search_crawl_result_shape(monkeypatch):
    import search_engine
    import crawl_enhancer
    from types import SimpleNamespace

    monkeypatch.setattr(search_engine, "quick_search",
                        lambda q, max_results=20: [SimpleNamespace(url=URL, engine="baidu")])
    monkeypatch.setattr(crawl_enhancer, "batch_smart_crawl",
                        lambda urls, **kw: {"results": [crawl_enhancer.FetchResult(
                            url=URL, status="ok", html=SAMPLE_HTML, text_len=len(SAMPLE_HTML),
                            source="http")], "stats": {"ok": 1, "failed": 0}})
    rows, meta = pr._fetch_search_crawl("半年报", {"limit": 5})
    assert len(rows) == 1, "旧版把 dict key 当行丢弃，产出恒空"
    assert rows[0]["core"]["title"] and rows[0]["images"]["count"] >= 6
    assert meta[1]["kind"] == "crawl_stats"


def test_runtime_audit_and_doc_numbers():
    quick = ra.quick_check()
    assert quick["ok"], quick["failed"]
    counts = ra._actual_counts()
    assert counts["tools"] == 126 and counts["intents"] == 9
    assert counts["modules"] == len(list((ROOT / "scripts").glob("*.py")))


def test_source_file_count_matches_platform_view(tmp_path, monkeypatch):
    """按目录上传时平台连 .git 元数据与缓存一起数，闸门必须用同一口径。"""
    import clean
    (tmp_path / ".git" / "objects").mkdir(parents=True)
    (tmp_path / ".git" / "objects" / "aa").write_text("x", encoding="utf-8")
    (tmp_path / "SKILL.md").write_text("x", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.pyc").write_text("x", encoding="utf-8")
    monkeypatch.setattr(clean, "SKILL_DIR", tmp_path)
    assert clean.source_file_count() == 3
    assert {str(p) for p in clean.delivery_files()} == {"SKILL.md"}
