"""浏览器/净化审查/宏与URL补全 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""

# ════════════════ 原 test_browser_suite.py ════════════════
# -*- coding: utf-8 -*-
"""浏览器层合并测试（原 4 个测试文件合并，减少文件数）：
- browser_paginate：增强方法 + PageOperator 扩展（纯函数，无 IO）
- browser_fixes：v4.7 类人爬取加固（STEALTH_JS / humanlike_fetch / 资源泄漏）
- browser_enhancements：v5.0 广告拦截 / proxy / 重试 / 单例（离线 mock）
- humanlike：类人操作方法挂载与向后兼容（不依赖 Playwright）
完整 E2E 测试请在 playwright 环境运行。
"""
import inspect
import unittest

import pytest

# 注意：scripts/ 同时在 sys.path 上，`scripts.browser_scraper` 与 `browser_scraper`
# 会各自加载一份模块。本文件统一以 scripts 副本为唯一来源（别名回旧名），
# 否则 monkeypatch 补丁可能打不到被测函数/类所在的模块。
import scripts.browser_scraper as bs_mod
browser_scraper = bs_mod
from scripts.browser_scraper import (
    BrowserScraper,
    _strip_dynamic_markers, _guess_image_ext,
    _should_block_url, _get_browser_scraper, release_browser,
    AD_BLOCK_DOMAINS,
)


# ════════════ A. browser_paginate：增强方法 + PageOperator ════════════

class TestStripDynamic(unittest.TestCase):
    def test_strips_scripts(self):
        html = "<div>x<script>alert(1)</script></div>"
        out = _strip_dynamic_markers(html)
        self.assertNotIn("alert", out)

    def test_strips_timestamp_10_13(self):
        html = "<p>Published at 1700000000</p>"
        out = _strip_dynamic_markers(html)
        self.assertNotIn("1700000000", out)
        self.assertIn("TS", out)

    def test_strips_iso_datetime(self):
        html = "<p>2026-07-29T10:00:00</p>"
        out = _strip_dynamic_markers(html)
        self.assertNotIn("2026-07-29T10:00:00", out)

    def test_keeps_normal_content(self):
        html = "<p>Static content 123</p>"
        out = _strip_dynamic_markers(html)
        self.assertIn("Static content", out)


class TestGuessImageExt(unittest.TestCase):
    def test_jpg(self):
        self.assertEqual(_guess_image_ext("https://x.com/a.jpg"), ".jpg")

    def test_jpeg(self):
        self.assertEqual(_guess_image_ext("https://x.com/a.jpeg"), ".jpg")

    def test_png(self):
        self.assertEqual(_guess_image_ext("https://x.com/path/b.png"), ".png")

    def test_webp(self):
        self.assertEqual(_guess_image_ext("https://x.com/x.webp?v=1"), ".webp")

    def test_default(self):
        self.assertEqual(_guess_image_ext("https://x.com/noext"), ".jpg")


class TestBrowserMethodsExist(unittest.TestCase):
    """检查所有新方法都已挂载到 BrowserScraper 类。"""

    def test_all_methods_mounted(self):
        for name in ("paginate", "extract_links", "follow_links",
                     "download_images", "capture_canvas", "fetch_full_article"):
            with self.subTest(method=name):
                self.assertTrue(hasattr(BrowserScraper, name),
                                f"BrowserScraper.{name} 未挂载")


class TestPageOperatorMethodsExist(unittest.TestCase):
    """检查 PageOperator 已扩展三个方法。"""

    def test_all_methods_exist(self):
        from scripts.web_parser import PageOperator
        for name in ("paginate", "extract_all_links", "follow_links"):
            with self.subTest(method=name):
                self.assertTrue(hasattr(PageOperator, name),
                                f"PageOperator.{name} 未实现")


# ════════════ B. browser_fixes：v4.7 类人爬取加固 ════════════

class TestStealthJsContent(unittest.TestCase):
    """STEALTH_JS 应覆盖主要反检测指纹。"""

    @classmethod
    def setUpClass(cls):
        cls.js = browser_scraper.STEALTH_JS

    def test_webdriver_hidden(self):
        self.assertIn("navigator", self.js)
        self.assertIn("webdriver", self.js)

    def test_plugins_spoof(self):
        self.assertIn("PluginArray", self.js)
        self.assertIn("namedItem", self.js)

    def test_languages_platform(self):
        self.assertIn("languages", self.js)
        self.assertIn("platform", self.js)

    def test_hardware_fingerprints(self):
        self.assertIn("hardwareConcurrency", self.js)
        self.assertIn("deviceMemory", self.js)

    def test_permissions_api(self):
        self.assertIn("permissions.query", self.js)

    def test_chrome_runtime(self):
        self.assertIn("chrome.runtime", self.js)

    def test_webgl_spoof(self):
        self.assertIn("37445", self.js)  # UNMASKED_VENDOR_WEBGL
        self.assertIn("37446", self.js)  # UNMASKED_RENDERER_WEBGL

    def test_window_outer(self):
        self.assertIn("outerWidth", self.js)
        self.assertIn("outerHeight", self.js)

    def test_phantom_cleanup(self):
        self.assertIn("callPhantom", self.js)

    def test_min_fingerprint_count(self):
        """覆盖至少 10 个指纹项。"""
        markers = ["webdriver", "PluginArray", "languages", "platform",
                   "hardwareConcurrency", "deviceMemory", "permissions.query",
                   "chrome.runtime", "37445", "outerWidth", "connection.rtt",
                   "callPhantom"]
        hits = sum(1 for m in markers if m in self.js)
        self.assertGreaterEqual(hits, 10, f"STEALTH_JS 指纹覆盖不足: {hits}/12")


class TestHumanlikeFetchSignature(unittest.TestCase):
    """humanlike_fetch 应支持新参数。"""

    def test_new_params(self):
        sig = inspect.signature(browser_scraper.BrowserScraper.humanlike_fetch)
        for param in ("mouse_simulation", "input_selector", "input_text"):
            self.assertIn(param, sig.parameters, f"缺少参数 {param}")
        self.assertEqual(sig.parameters["mouse_simulation"].default, True)

    def test_body_uses_mouse_and_type(self):
        """humanlike_fetch 方法体应调用 _human_mouse_move 与 _human_type。"""
        src = inspect.getsource(browser_scraper.BrowserScraper.humanlike_fetch)
        self.assertIn("_human_mouse_move", src)
        self.assertIn("_human_type", src)

    def test_finally_closes_page(self):
        src = inspect.getsource(browser_scraper.BrowserScraper.humanlike_fetch)
        self.assertIn("finally", src)
        self.assertIn("page.close", src)


class TestResourceLeakFixes(unittest.TestCase):
    """fetch/extract_text 等应使用 try/finally 关闭 page。"""

    def _src_of(self, func_name):
        cls = browser_scraper.BrowserScraper
        return inspect.getsource(getattr(cls, func_name))

    def test_fetch_has_finally(self):
        src = self._src_of("fetch")
        self.assertIn("finally", src)
        self.assertIn("page.close", src)

    def test_extract_text_has_finally(self):
        src = self._src_of("extract_text")
        self.assertIn("finally", src)
        self.assertIn("page.close", src)

    def test_extract_multiple_has_finally(self):
        src = self._src_of("extract_multiple")
        self.assertIn("finally", src)

    def test_extract_table_has_finally(self):
        src = self._src_of("extract_table")
        self.assertIn("finally", src)


class TestFetchRetry(unittest.TestCase):
    """fetch 应支持 retries 参数。"""

    def test_retries_param(self):
        sig = inspect.signature(browser_scraper.BrowserScraper.fetch)
        self.assertIn("retries", sig.parameters)
        self.assertEqual(sig.parameters["retries"].default, 2)


# ════════════ C. browser_enhancements：v5.0 广告拦截/代理/重试/单例 ════════════

def test_should_block_ad_image():
    assert _should_block_url("https://ad.doubleclick.net/banner.jpg", "image") is True


def test_should_block_baidu_track():
    assert _should_block_url("https://hm.baidu.com/hm.js?x=1", "script") is False  # script 不拦
    assert _should_block_url("https://hm.baidu.com/hm.js?x=1", "image") is True


def test_should_block_not_block_regular():
    assert _should_block_url("https://eastmoney.com/pic.png", "image") is False
    assert _should_block_url("https://example.com/article.html", "document") is False


def test_should_block_small_resources_kept():
    # 非 image/media/font 类型（脚本/样式）不拦截，避免破坏页面
    assert _should_block_url("https://doubleclick.net/x.js", "script") is False
    assert _should_block_url("https://doubleclick.net/x.css", "stylesheet") is False


def test_ad_block_domains_nonempty():
    assert len(AD_BLOCK_DOMAINS) >= 8


def test_resolve_proxy_string():
    assert BrowserScraper._resolve_proxy("http://127.0.0.1:8080") == {"server": "http://127.0.0.1:8080"}


def test_resolve_proxy_socks():
    assert BrowserScraper._resolve_proxy("socks5://1.2.3.4:1080") == {"server": "socks5://1.2.3.4:1080"}


def test_resolve_proxy_dict():
    assert BrowserScraper._resolve_proxy({"server": "http://x", "username": "u"}) == \
        {"server": "http://x", "username": "u"}


def test_init_accepts_new_params():
    if not bs_mod.PLAYWRIGHT_AVAILABLE:
        pytest.skip("Playwright 不可用")
    bs = BrowserScraper(headless=True, proxy="http://127.0.0.1:8080", ad_block=False, channel="chromium")
    assert bs.proxy == "http://127.0.0.1:8080"
    assert bs.ad_block is False
    assert bs.channel == "chromium"


def test_init_default_params():
    if not bs_mod.PLAYWRIGHT_AVAILABLE:
        pytest.skip("Playwright 不可用")
    bs = BrowserScraper(headless=True)
    assert bs.proxy is None
    assert bs.ad_block is True
    assert bs.channel == "chromium"


def test_extract_many_empty():
    bs = object.__new__(BrowserScraper)
    bs.timeout_ms = 30000
    assert bs.extract_many([]) == []


def test_extract_many_playwright_missing(monkeypatch):
    monkeypatch.setattr(bs_mod, "PLAYWRIGHT_AVAILABLE", False)
    bs = object.__new__(BrowserScraper)
    bs.timeout_ms = 30000
    out = bs.extract_many(["https://a.com/1", "https://b.com/2"])
    assert out == [("https://a.com/1", None), ("https://b.com/2", None)]


def test_with_retry_success():
    if not bs_mod.PLAYWRIGHT_AVAILABLE:
        pytest.skip("Playwright 不可用")
    bs = BrowserScraper(headless=True)
    assert bs._with_retry(lambda: 42, retries=2) == 42


def test_with_retry_failure(monkeypatch):
    if not bs_mod.PLAYWRIGHT_AVAILABLE:
        pytest.skip("Playwright 不可用")
    monkeypatch.setattr(bs_mod.time, "sleep", lambda *a, **k: None)
    bs = BrowserScraper(headless=True)

    def _boom():
        raise ValueError("x")

    assert bs._with_retry(_boom, retries=1) is None


def test_singleton_none_when_unavailable(monkeypatch):
    monkeypatch.setattr(bs_mod, "PLAYWRIGHT_AVAILABLE", False)
    assert _get_browser_scraper(headless=True) is None


def test_release_browser_safe():
    release_browser()  # 不应抛异常


def test_singleton_idempotent_release(monkeypatch):
    """连续 release 幂等"""
    release_browser()
    release_browser()


def test_is_soft_blocked_detects_captcha():
    from scripts.sentiment_crawler import SentimentCrawler
    c = SentimentCrawler()
    html = "<html><body>访问频率过高，请稍后再试，请输入验证码</body></html>"
    assert c._is_soft_blocked(html) is True


def test_is_soft_blocked_false_for_normal():
    from scripts.sentiment_crawler import SentimentCrawler
    c = SentimentCrawler()
    assert c._is_soft_blocked("<html>正常新闻内容</html>") is False


def test_is_soft_blocked_empty():
    from scripts.sentiment_crawler import SentimentCrawler
    c = SentimentCrawler()
    assert c._is_soft_blocked("") is False


# ════════════ D. humanlike：类人操作方法挂载与兼容 ════════════

class TestHumanlikeMethodsExist(unittest.TestCase):
    """验证类人操作方法已挂载到 BrowserScraper 类。"""

    @classmethod
    def setUpClass(cls):
        cls.methods = [m for m in dir(BrowserScraper) if not m.startswith("__")]

    def test_human_mouse_move_exists(self):
        self.assertIn("_human_mouse_move", self.methods)

    def test_human_type_exists(self):
        self.assertIn("_human_type", self.methods)

    def test_human_dwell_exists(self):
        self.assertIn("_human_dwell", self.methods)

    def test_random_scroll_exists(self):
        self.assertIn("_random_scroll", self.methods)

    def test_random_viewport_exists(self):
        self.assertIn("_random_viewport", self.methods)

    def test_humanlike_fetch_exists(self):
        self.assertIn("humanlike_fetch", self.methods)

    def test_legacy_methods_still_present(self):
        """确保重构后原有方法仍然存在。"""
        legacy = ["fetch", "extract_text", "screenshot", "paginate",
                   "extract_links", "follow_links", "download_images",
                   "capture_canvas", "fetch_full_article", "smart_fetch"]
        for m in legacy:
            self.assertIn(m, self.methods, f"Missing legacy method: {m}")


class TestHumanlikeDesign(unittest.TestCase):
    """测试类人操作设计的合理性（参数验证等）。"""

    def test_humanlike_fetch_accepts_all_params(self):
        """验证 humanlike_fetch 接受预期参数。"""
        sig = inspect.signature(BrowserScraper.humanlike_fetch)
        params = list(sig.parameters.keys())
        self.assertIn("url", params)
        self.assertIn("scroll", params)
        self.assertIn("dwell", params)
        self.assertIn("random_viewport", params)

    def test_no_new_dependencies(self):
        """验证类人操作不引入新依赖（全部基于标准库 + Playwright）。"""
        from pathlib import Path as _Path
        source = _Path(browser_scraper.__file__).read_text(encoding="utf-8")
        # 确认不使用 AI/ML 库
        self.assertNotIn("import torch", source)
        self.assertNotIn("import tensorflow", source)
        self.assertNotIn("import opencv", source)
        self.assertNotIn("import cv2", source)
        self.assertNotIn("from PIL", source)
        self.assertNotIn("import selenium", source)


class TestBackwardCompatibility(unittest.TestCase):
    """确保增强后向后兼容。"""

    def test_original_fetch_still_works(self):
        """原始 fetch 方法签名不变。"""
        sig = inspect.signature(BrowserScraper.fetch)
        params = list(sig.parameters.keys())
        self.assertIn("url", params)
        # 仍支持 wait_until, wait_selector, scroll, dismiss_cookies
        self.assertIn("wait_until", params)
        self.assertIn("scroll", params)
        self.assertIn("dismiss_cookies", params)

    def test_extract_text_unchanged(self):
        """extract_text 方法签名不变。"""
        sig = inspect.signature(BrowserScraper.extract_text)
        params = list(sig.parameters.keys())
        self.assertIn("url", params)
        self.assertIn("selector", params)

# ════════════════ 原 test_v600_sanitization.py ════════════════
# -*- coding: utf-8 -*-
"""v6.0.0 模块测试：脱敏回归 / 解析智能 / 浏览器新行为 / HTML·PDF 导出 / zip 增强。

全部离线 mock，无网络请求。
"""
import sys
import json
import shutil
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent

# 官方媒体 / 政府实体（脱敏后应全项目零命中）
FORBIDDEN_TERMS = [
    "gov.cn", "人民日报", "新华社", "央视财经", "参考消息", "光明日报",
    "新华网财经", "中国新闻网财经",
]
GOV_ENTITY_TERMS = ["国家金融监督管理总局", "中国人民银行", "中国证券监督管理委员会"]


class TestSanitization(unittest.TestCase):
    """脱敏回归：代码与数据文件零残留。"""

    def _scan(self, patterns, files):
        hits = []
        for p in files:
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for pat in patterns:
                if pat in text:
                    hits.append((p.name, pat))
        return hits

    def test_no_forbidden_terms_in_py(self):
        py_files = [p for p in (SKILL_DIR / "scripts").rglob("*.py")]
        hits = self._scan(FORBIDDEN_TERMS, py_files)
        self.assertEqual([], hits, f"scripts/ 存在禁止词: {hits}")

    def test_no_forbidden_terms_in_json(self):
        json_files = list((SKILL_DIR / "data").glob("*.json"))
        hits = self._scan(FORBIDDEN_TERMS, json_files)
        self.assertEqual([], hits, f"data/ 存在禁止词: {hits}")

    def test_no_gov_entity_in_registry(self):
        reg = json.loads((SKILL_DIR / "data" / "institution_registry.json")
                         .read_text(encoding="utf-8"))
        src = json.dumps(reg, ensure_ascii=False)
        for term in GOV_ENTITY_TERMS:
            self.assertNotIn(term, src, f"机构注册表含 {term}")

    def test_sources_no_official_media(self):
        ss = json.loads((SKILL_DIR / "data" / "sentiment_sources.json")
                        .read_text(encoding="utf-8"))
        names = {s.get("name", "") for cat in ss
                 if isinstance(ss[cat], list)
                 for s in ss[cat] if isinstance(s, dict)}
        forbidden = {"人民日报", "新华社", "央视财经", "经济日报", "参考消息",
                     "新华网财经", "中国新闻网财经", "光明日报经济", "中国财经报",
                     "中国证券报", "上海证券报", "证券时报", "证券日报", "金融时报"}
        self.assertEqual(set(), names & forbidden,
                         f"媒体源仍含官媒: {names & forbidden}")

    def test_targets_no_government(self):
        tg = json.loads((SKILL_DIR / "data" / "sentiment_targets.json")
                        .read_text(encoding="utf-8"))
        self.assertNotIn("local_government", tg, "目标库仍含 local_government")

    def test_regulatory_scraper_no_gov(self):
        src = (SKILL_DIR / "scripts" / "regulatory_scraper.py").read_text(encoding="utf-8")
        self.assertNotIn("gov.cn", src)
        self.assertNotIn("cbirc.gov.cn", src)
        self.assertNotIn("nfra.gov.cn", src)

    def test_meta_version_is_700(self):
        ss = json.loads((SKILL_DIR / "data" / "sentiment_sources.json")
                        .read_text(encoding="utf-8"))
        self.assertEqual("7.0.0", ss["_meta"]["version"])
        tg = json.loads((SKILL_DIR / "data" / "sentiment_targets.json")
                        .read_text(encoding="utf-8"))
        self.assertEqual("7.0.0", tg["_meta"]["version"])


class TestParsingSmart(unittest.TestCase):
    """解析智能：正文抽取 / JSON-LD 文章类型。"""

    def test_extract_main_content(self):
        from scripts.web_parser import extract_main_content
        html = (
            "<html><head><title>测试标题</title></head><body>"
            "<nav>导航菜单</nav>"
            "<article><p>这是正文第一段，包含足够长度的金融分析内容，用于测试正文抽取算法，"
            "涵盖了市场走势、公司基本面与行业竞争格局等多个维度。"
            "<a href='http://x'>链接</a></p>"
            "<p>这是正文第二段，继续讨论投资策略与风险管理建议。</p></article>"
            "<footer>版权信息</footer></body></html>"
        )
        r = extract_main_content(html)
        self.assertIn("这是正文第一段", r["content"])
        self.assertIn("投资策略", r["content"])
        self.assertEqual("测试标题", r["title"])
        self.assertGreater(r["text_len"], 60)

    def test_extract_article_from_jsonld(self):
        from scripts.web_parser import extract_product_from_jsonld
        ld = [{
            "@type": "NewsArticle",
            "headline": "某公司发布半年报",
            "datePublished": "2026-08-01T10:00:00+08:00",
            "author": {"name": "分析师甲"},
            "image": {"url": "https://img.example.com/a.png"},
            "articleBody": "正文内容……",
        }]
        r = extract_product_from_jsonld(ld)
        self.assertEqual("某公司发布半年报", r.get("article_title"))
        self.assertEqual("分析师甲", r.get("article_author"))
        self.assertEqual("2026-08-01T10:00:00", r.get("article_date"))

    def test_selector_cache_confidence_decay(self):
        """连续失败 ≥3 次的缓存选择器应被淘汰。"""
        from scripts.web_parser import AdaptiveSelectorMatcher

        class FakePage:
            """按选择器名返回结果：good 命中，其他为空。"""

            def __init__(self, good_sel):
                self.good_sel = good_sel

            def css_first(self, sel):
                if sel == self.good_sel:
                    return object()
                return None

        class AllFailPage:
            def css_first(self, sel):
                return None

        # 场景 1：bad 选择器持续失败 → 计数累积，flush 时淘汰
        m = AdaptiveSelectorMatcher("decaytest.example",
                                    {"title": ["bad1", "bad2", "good"]})
        fail_page = AllFailPage()
        for _ in range(3):
            m.css_first(fail_page, "title")
        self.assertEqual(3, m._failures["title"].get("bad1", 0))
        self.assertEqual(3, m._failures["title"].get("bad2", 0))

        cache_file = SKILL_DIR / "data" / "selector_cache" / "decaytest_example.json"
        if cache_file.exists():
            cache_file.unlink()
        try:
            # 无任何成功 → 不写缓存（避免缓存污染）
            m.flush()
            self.assertFalse(cache_file.exists(),
                             "全部失败时不应写入缓存")

            # 场景 2：good 成功 + bad 已失败 ≥3 → flush 仅保留 good
            m2 = AdaptiveSelectorMatcher("decaytest.example",
                                         {"title": ["bad1", "bad2", "good"]})
            ok_page = FakePage(good_sel="good")
            for _ in range(3):
                m2.css_first(ok_page, "title")
                m2.css_first(fail_page, "title")  # 坏选择器继续失败
            self.assertEqual("good", m2._successful["title"])
            m2.flush()
            self.assertTrue(cache_file.exists())
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            sels = data.get("selectors", {}).get("title", [])
            self.assertNotIn("bad1", sels)
            self.assertNotIn("bad2", sels)
            self.assertIn("good", sels)
        finally:
            if cache_file.exists():
                cache_file.unlink()


class TestBrowserV600(unittest.TestCase):
    """浏览器 v6.0.0 新行为（离线断言，无需 Playwright）。"""

    def test_scroll_modes_defined(self):
        from scripts.browser_scraper import BrowserScraper, PLAYWRIGHT_AVAILABLE
        self.assertTrue(hasattr(BrowserScraper, "SCROLL_MODES"))
        self.assertEqual(
            {"fast_browse", "slow_read", "segmented", "rewind"},
            set(BrowserScraper.SCROLL_MODES))

    def test_captcha_signs_defined(self):
        from scripts.browser_scraper import BrowserScraper
        signs = BrowserScraper.CAPTCHA_TEXT_SIGNS
        self.assertIn("人机验证", signs)
        self.assertIn("captcha", signs)

    def test_humanlike_fetch_new_params(self):
        import inspect
        from scripts.browser_scraper import BrowserScraper
        sig = inspect.signature(BrowserScraper.humanlike_fetch)
        for p in ["think_time", "hover", "tab_switch", "captcha_handoff", "include_iframes"]:
            self.assertIn(p, sig.parameters, f"humanlike_fetch 缺参数 {p}")

    def test_fetch_new_params(self):
        import inspect
        from scripts.browser_scraper import BrowserScraper
        sig = inspect.signature(BrowserScraper.fetch)
        for p in ["captcha_handoff", "include_iframes"]:
            self.assertIn(p, sig.parameters, f"fetch 缺参数 {p}")

    def test_detect_captcha_with_mock_page(self):
        """验证码检测应截图并返回命中特征（mock page，真实尺寸截图）。"""
        from scripts.browser_scraper import BrowserScraper
        bs = BrowserScraper.__new__(BrowserScraper)

        class FakePage:
            def text_content(self, sel):
                return "请输入验证码完成安全验证，请稍后再试"

            def screenshot(self, path):
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                # 真实截图 ≥100B（v7.0.0 起空截图会被清理，模拟真实尺寸）
                Path(path).write_bytes(b"f" * 150)

        shot_dir = SKILL_DIR / "data" / "screenshots"
        try:
            cap = bs._detect_captcha(FakePage(), url="https://www.example.com/x")
            self.assertIsNotNone(cap)
            self.assertIn(cap["captcha"], BrowserScraper.CAPTCHA_TEXT_SIGNS)
            self.assertTrue(cap["screenshot"])
            self.assertGreater(Path(cap["screenshot"]).stat().st_size, 100)
        finally:
            shutil.rmtree(shot_dir, ignore_errors=True)   # 不留测试产物

    def test_storage_state_paths(self):
        from scripts.browser_scraper import BROWSER_STATE_FILE
        self.assertTrue(str(BROWSER_STATE_FILE).endswith("state.json"))
        self.assertIn("browser_state", str(BROWSER_STATE_FILE))


class TestHtmlExporter(unittest.TestCase):
    """HtmlExporter：网页版报告渲染与落盘。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sample_data(self):
        class Broker:
            rating = "买入"
            title = "深度研究报告"
            publish_date = "2026-08-01"
            broker_name = "某券商"
            analyst = "分析师甲"
            target_price = 12.5
            url = "https://www.example.com/research"

        class Announcement:
            title = "2026年半年度报告"
            publish_date = "2026-08-10"
            announcement_type = "定期报告"
            url = "https://www.example.com/ann"

        return {
            "summary": {"stock_name": "示例股份", "periodic_count": 2,
                        "broker_count": 1, "announcement_count": 1,
                        "has_buy_rating": True},
            "periodic_reports": [],
            "broker_reports": [Broker()],
            "announcements": [Announcement()],
        }

    def test_render_html_contains_sections(self):
        from scripts.report_exporter import HtmlExporter
        html = HtmlExporter().render_html(self._sample_data(), "600000")
        self.assertIn("示例股份", html)
        self.assertIn("报告概览", html)
        self.assertIn("券商研报", html)
        self.assertIn("评级分布", html)
        self.assertIn("某券商", html)
        self.assertIn("https://www.example.com/ann", html)
        self.assertIn("<style>", html)

    def test_export_writes_file(self):
        from scripts.report_exporter import HtmlExporter
        out = str(Path(self.tmp) / "test_report.html")
        path = HtmlExporter().export_comprehensive_report(self._sample_data(), "600000", out)
        self.assertTrue(Path(path).exists())
        self.assertIn("<!DOCTYPE html>", Path(path).read_text(encoding="utf-8"))


class TestPdfExporterFallback(unittest.TestCase):
    """PDFExporter：无 Playwright 时 fallback 返回 HTML 路径（不崩溃）。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fallback_returns_html_path(self):
        from scripts.report_exporter import PDFExporter
        ex = PDFExporter()
        out = str(Path(self.tmp) / "r.pdf")
        data = {
            "summary": {"stock_name": "测试"},
            "periodic_reports": [], "broker_reports": [], "announcements": [],
        }
        result = ex.export_comprehensive_report(data, "T0001", out)
        # 环境无 Playwright 时返回 HTML；有 Playwright 但渲染失败也返回 HTML
        self.assertTrue(result.endswith(".html") or result.endswith(".pdf"))
        if result.endswith(".html"):
            self.assertTrue(Path(result).exists())


class TestCrawlPackagerV600(unittest.TestCase):
    """zip v6.0.0：进度回调 / 增量去重 / metadata hashes。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_progress_callback(self):
        from scripts.crawl_packager import CrawlPackager
        items = [{"name": "A", "content": "内容A", "category": "银行"},
                 {"name": "B", "content": "内容B", "category": "基金"}]
        calls = []
        packager = CrawlPackager(output_dir=self.tmp)
        path = packager.package(
            items, zip_name="prog_test",
            progress_callback=lambda d, t, n: calls.append((d, t, n)))
        self.assertTrue(Path(path).exists())
        self.assertEqual(2, len(calls))
        self.assertEqual((2, 2), (calls[-1][0], calls[-1][1]))

    def test_metadata_has_hashes(self):
        from scripts.crawl_packager import CrawlPackager
        items = [{"name": "A", "content": "唯一内容XYZ", "category": "银行"}]
        packager = CrawlPackager(output_dir=self.tmp)
        path = packager.package(items, zip_name="hash_test")
        import zipfile
        with zipfile.ZipFile(path) as zf:
            meta = json.loads(zf.read("metadata.json").decode("utf-8"))
        self.assertIn("item_hashes", meta)
        self.assertEqual(1, len(meta["item_hashes"]))
        self.assertIn("hash", meta["item_hashes"][0])
        self.assertEqual(32, len(meta["item_hashes"][0]["hash"]))

    def test_incremental_skips_duplicates(self):
        from scripts.crawl_packager import CrawlPackager
        items = [{"name": "A", "content": "相同内容", "category": "银行"},
                 {"name": "B", "content": "相同内容", "category": "基金"},
                 {"name": "C", "content": "新内容", "category": "基金"}]
        packager = CrawlPackager(output_dir=self.tmp)
        first = packager.package(items[:2], zip_name="inc_first")
        # 增量：C 是新内容，A/B 应被跳过
        path, skipped = packager.package_incremental(
            items, previous_zip=first, zip_name="inc_second")
        self.assertEqual(2, skipped)
        self.assertTrue(Path(path).exists())
        import zipfile
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
        self.assertTrue(any("新内容" in "" and "C" in n for n in names)
                        or any("C" in n for n in names))

    def test_failed_items_written(self):
        """package_batch_crawl 失败项应写入包内 failed.json（mock 爬取器）。"""
        from scripts.crawl_packager import CrawlPackager
        import sys

        class FakeCrawler:
            def crawl_by_names(self, inst_list):
                return [{"name": "好机构", "content": "正常内容", "success": True},
                        {"name": "坏机构", "content": "", "success": False}]

        sys.modules["batch_institution_crawler"] = type(
            "M", (), {"BatchInstitutionCrawler": lambda *a, **k: FakeCrawler()})()
        try:
            packager = CrawlPackager(output_dir=self.tmp)
            path = packager.package_batch_crawl(names="好机构,坏机构", zip_name="fail_test")
        finally:
            sys.modules.pop("batch_institution_crawler", None)
        self.assertTrue(Path(path).exists())
        import zipfile
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
        self.assertTrue(any("failed" in n for n in names),
                        f"包内应含失败清单, 实际: {names}")

# ════════════════ 原 test_v700_enhancements.py ════════════════
# -*- coding: utf-8 -*-
"""v7.0.0 模块测试：网页操作深度增强 / API 挖掘 / 名单扩充 / 官网补全 / 宏观接口。

全部离线 mock（不依赖 Playwright 浏览器实例与真实网络），Playwright 未装
或不可用时相关用例自动跳过。
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

SKILL_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"


# ═══════════════ 一、browser_pro 纯逻辑（离线可测） ═══════════════

class TestBrowserProCore(unittest.TestCase):
    """宏参数替换 / 分页识别 / API 注册表去重。"""

    def test_substitute_recursive(self):
        from scripts.browser_pro import _substitute
        sub = _substitute({"a": "{{x}}", "b": ["{{x}}", "k{{y}}"], "c": 1},
                          {"x": 42, "y": "v"})
        self.assertEqual(sub["a"], 42)
        self.assertEqual(sub["b"][0], 42)
        self.assertEqual(sub["b"][1], "kv")
        self.assertEqual(sub["c"], 1)
        # 未知变量保持原样
        self.assertEqual(_substitute("{{z}}", {}), "{{z}}")

    def test_detect_pagination(self):
        from scripts.browser_pro import _detect_pagination
        entries = [
            {"url": "https://a.com/api?pn=1&size=20", "ts": 1},
            {"url": "https://a.com/api?pn=2&size=20", "ts": 2},
            {"url": "https://a.com/api?pn=3&size=20", "ts": 3},
        ]
        pg = _detect_pagination(entries)
        self.assertEqual(len(pg), 1)
        self.assertEqual(pg[0]["pagination_param"], "pn")
        self.assertEqual(pg[0]["step"], 1)

    def test_detect_pagination_non_numeric_ignored(self):
        from scripts.browser_pro import _detect_pagination
        entries = [
            {"url": "https://a.com/api?k=aa&x=1", "ts": 1},
            {"url": "https://a.com/api?k=bb&x=2", "ts": 2},
        ]
        self.assertEqual(_detect_pagination(entries), [])

    def test_api_registry_dedup_and_search(self):
        from scripts.browser_pro import ApiRegistry
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "api_registry.json"
            reg = ApiRegistry(path)
            ep = {"url": "https://a.com/api?pn=1", "method": "GET",
                  "sample_response": "{}", "discovered_at": "now"}
            self.assertTrue(reg.add(dict(ep)))
            self.assertFalse(reg.add(dict(ep)))          # 同端点去重
            self.assertTrue(reg.add({**ep, "url": "https://b.com/x?y=1"}))
            reg.save()
            reg2 = ApiRegistry(path)                      # 重读持久化
            self.assertEqual(len(reg2.search()), 2)
            self.assertEqual(len(reg2.search(domain="a.com")), 1)
            self.assertEqual(reg2._doc["endpoints"][0]["hit_count"], 2)

    def test_truncate(self):
        from scripts.browser_pro import _truncate
        s = _truncate({"k": "x" * 5000})
        self.assertLess(len(s), 2100)
        self.assertTrue(s.endswith("…[截断]"))


class TestMacroPlayer(unittest.TestCase):
    """宏回放离线部分：加载/保存/列表 + 缺失浏览器时优雅报错。"""

    def test_macro_io(self):
        from scripts.browser_pro import MacroPlayer
        with tempfile.TemporaryDirectory() as td:
            macro = {"name": "demo", "steps": [{"action": "goto", "url": "{{u}}"}]}
            path = MacroPlayer.save_macro(macro, "demo_macro")
            loaded = MacroPlayer.load_macro(path.name)
            self.assertEqual(loaded["name"], "demo")
            self.assertEqual(path.name, "demo_macro.json")

    def test_play_unknown_action_errors(self):
        # 真实 BrowserScraper（不开页面不联网）：未知动作应报错。
        # Playwright 是第三层可选依赖，没装时这条没有可验证对象，必须 skip。
        from scripts.browser_scraper import BrowserScraper, PLAYWRIGHT_AVAILABLE
        from scripts.browser_pro import MacroPlayer
        if not PLAYWRIGHT_AVAILABLE:
            self.skipTest("Playwright 未安装，跳过需要真实浏览器的宏回放用例")
        with BrowserScraper(headless=True) as bs:
            result = MacroPlayer(scraper=bs).play(
                {"steps": [{"action": "no_such_action"}]})
        self.assertFalse(result["ok"])
        self.assertIn("未知宏动作", result["error"])


class TestUrlCompleter(unittest.TestCase):
    """官网补全的候选过滤（聚合域/gov.cn 绝不入库）。"""

    def test_domain_ok(self):
        from scripts.url_completer import _domain_ok
        self.assertTrue(_domain_ok("https://www.icbc.com.cn/"))
        self.assertTrue(_domain_ok("https://yafco.com/about/"))
        self.assertFalse(_domain_ok("https://www.baidu.com/s?wd=x"))
        self.assertFalse(_domain_ok("https://gs.nfra.gov.cn/"))     # 脱敏红线
        self.assertFalse(_domain_ok("https://www.tianyancha.com/company/x"))
        self.assertFalse(_domain_ok("https://www.eastmoney.com/"))

    def test_normalize(self):
        from scripts.url_completer import _normalize
        self.assertEqual(_normalize("http://www.abc.com/"), "https://www.abc.com")
        self.assertEqual(_normalize("www.abc.com"), "https://www.abc.com")

    def test_is_homepage(self):
        from scripts.url_completer import _is_homepage
        self.assertTrue(_is_homepage("https://a.com/"))
        self.assertTrue(_is_homepage("https://a.com/index.html"))
        self.assertFalse(_is_homepage("https://a.com/about"))

    def test_is_acceptable_url(self):
        from scripts.url_completer import _is_acceptable_url
        self.assertTrue(_is_acceptable_url("https://a.com/"))
        self.assertTrue(_is_acceptable_url("https://a.com/cn/"))
        self.assertFalse(_is_acceptable_url("https://a.com/article/12345"))
        self.assertFalse(_is_acceptable_url("https://a.com/newsDetail_forward_1"))
        self.assertFalse(_is_acceptable_url("https://a.com/p/abc123"))
        self.assertFalse(_is_acceptable_url("https://a.com/x/y/z"))   # 深路径


# ═══════════════ 二、名单扩充（离线，用小样本 curated 目录） ═══════════════

class TestInstitutionExpander(unittest.TestCase):
    """normalize / 合并去重 / 类型名单重写 / 舆情计数同步。"""

    def test_normalize_name(self):
        from scripts.institution_expander import normalize_name
        self.assertEqual(normalize_name("易方达基金管理有限公司"), "易方达基金管理")
        self.assertEqual(normalize_name("中信证券股份有限公司"), "中信证券")
        self.assertEqual(normalize_name("中国（上海）自贸区银行"), "中国(上海)自贸区银行")

    def _build_registry(self, tmp):
        rows = [
            [1, "华夏基金", "HX", "基金管理公司", "公开信息", "2026-01-01", "", "curated"],
            [2, "中信证券", "CITIC", "证券公司", "公开信息", "2026-01-01", "", "curated"],
        ]
        doc = {"_f": "c", "c": ["id", "name", "code", "type", "data_source",
                                "update_time", "website", "url_source"], "d": rows}
        reg = Path(tmp) / "institution_registry.json"
        reg.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return reg

    def test_merge_dedup_and_sync(self):
        import scripts.institution_expander as exp
        orig = {k: getattr(exp, k) for k in
                ("LIVE_SOURCES", "DATA_DIR", "REGISTRY_FILE", "CURATED_DIR", "REPORT_FILE")}
        exp.LIVE_SOURCES = {}                     # 测试不联网，禁用 live 源
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                exp.DATA_DIR = tmp
                exp.REGISTRY_FILE = self._build_registry(tmp)
                exp.CURATED_DIR = tmp / "curated"
                exp.CURATED_DIR.mkdir()
                # 报告也必须落在临时目录，否则夹具数据会覆盖源码包里的真实报告
                exp.REPORT_FILE = tmp / "expansion_report.json"
                (exp.CURATED_DIR / "fund_company.json").write_text(
                    json.dumps(["华夏基金", "易方达基金", "广发基金"]),
                    encoding="utf-8")
                (exp.CURATED_DIR / "private_bank.json").write_text(
                    json.dumps(["微众银行", "网商银行"]), encoding="utf-8")
                targets = {"fund_company": {"label": "基金管理公司", "count": 1,
                                            "source_registry": "x"},
                           "_meta": {"version": "6.0.0", "updated_at": ""}}
                (tmp / "sentiment_targets.json").write_text(
                    json.dumps(targets, ensure_ascii=False), encoding="utf-8")
                report = exp.run(dry_run=False)
                self.assertEqual(report["fund_company"]["added"], 2)   # 华夏去重
                self.assertEqual(report["fund_company"]["total"], 3)
                self.assertEqual(report["private_bank"]["total"], 2)
                doc = json.loads(exp.REGISTRY_FILE.read_text(encoding="utf-8"))
                self.assertEqual(len(doc["d"]), 6)   # 2 旧 + 2 基金 + 2 民营
                # v12.5: 类型视图写入合并名单库 institution_lists.json（临时目录内）
                merged = json.loads((tmp / "institution_lists.json")
                                    .read_text(encoding="utf-8"))
                lst = merged["lists"]["fund_company_list.json"]
                self.assertEqual(lst["count"], 3)
                t2 = json.loads((tmp / "sentiment_targets.json")
                                .read_text(encoding="utf-8"))
                self.assertEqual(t2["fund_company"]["count"], 3)
                self.assertEqual(t2["_meta"]["version"], "7.0.0")
                self.assertTrue(exp.REPORT_FILE.exists(), "扩充报告应写入临时目录")
        finally:
            for k, v in orig.items():
                setattr(exp, k, v)


# ═══════════════ 三、爬取增强：gzip 自动解压 / 宏观指标 ═══════════════

class TestHttpUtilsDecompress(unittest.TestCase):
    """v7.0.0 gzip/deflate 响应自动解压。"""

    def _gzip_bytes(self, text: str):
        import gzip
        return gzip.compress(text.encode("utf-8"))

    def test_gzip_via_header(self):
        from scripts.http_utils import StdlibResponse
        data = self._gzip_bytes('{"ok": true}')
        resp = StdlibResponse("https://a.com", 200, {"Content-Encoding": "gzip"},
                              data)
        self.assertEqual(resp.json(), {"ok": True})

    def test_gzip_via_magic_bytes(self):
        from scripts.http_utils import StdlibResponse
        data = self._gzip_bytes('{"magic": 1}')
        resp = StdlibResponse("https://a.com", 200, {}, data)   # 无头也解
        self.assertEqual(resp.json(), {"magic": 1})

    def test_plain_passthrough(self):
        from scripts.http_utils import StdlibResponse
        resp = StdlibResponse("https://a.com", 200, {}, b'{"plain": 1}')
        self.assertEqual(resp.json(), {"plain": 1})

    def test_corrupt_gzip_falls_back(self):
        from scripts.http_utils import StdlibResponse
        resp = StdlibResponse("https://a.com", 200, {"Content-Encoding": "gzip"},
                              b"\x1f\x8b not real gzip")
        self.assertIsInstance(resp.content, bytes)


class TestMacroIndicators(unittest.TestCase):
    """宏观指标映射（离线：字段映射 + 入口分派，不真发请求）。"""

    def test_macro_reports_registry(self):
        from scripts.market_data_scraper import MACRO_REPORTS
        for ind in ("cpi", "ppi", "pmi", "gdp", "m2"):
            self.assertIn(ind, MACRO_REPORTS)

    def test_unknown_indicator_returns_empty(self):
        from scripts.market_data_scraper import get_macro_indicator
        self.assertEqual(get_macro_indicator("nope"), [])

    def test_get_market_data_dispatch(self):
        from scripts.market_data_scraper import get_market_data
        # 未知类型返回 error dict（不抛异常）
        r = get_market_data("macro_xyz")
        self.assertIsInstance(r, dict)
        self.assertIn("error", r)


# ═══════════════ 四、脱敏回归：v7 新增文件零 gov.cn/官媒 ═══════════════

class TestV700Sanitization(unittest.TestCase):
    """v7.0.0 新增数据/代码文件不含 gov.cn 域名与官媒词。"""

    FORBIDDEN = ["gov.cn", "人民日报", "新华社", "央视财经", "光明日报",
                 "中国新闻网", "新华网", "参考消息"]

    def test_curated_data_clean(self):
        curated = DATA_DIR / "curated"
        if not curated.exists():
            self.skipTest("curated 目录不存在")
        for f in curated.glob("*.json"):
            text = f.read_text(encoding="utf-8")
            for term in self.FORBIDDEN:
                self.assertNotIn(term, text, f"{f.name} 含 {term}")

    def test_new_scripts_clean(self):
        for name in ("browser_pro.py", "institution_expander.py",
                     "url_completer.py"):
            text = (SKILL_DIR / "scripts" / name).read_text(encoding="utf-8")
            for term in self.FORBIDDEN:
                self.assertNotIn(term, text, f"{name} 含 {term}")

    def test_listed_companies_markets(self):
        f = DATA_DIR / "listed_companies.json"
        if not f.exists():
            self.skipTest("listed_companies.json 未生成")
        doc = json.loads(f.read_text(encoding="utf-8"))
        self.assertGreater(doc["meta"]["total_count"], 4000)
        self.assertIn("BJ", doc["meta"]["markets"])
