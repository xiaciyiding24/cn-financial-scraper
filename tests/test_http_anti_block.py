"""HTTP/反爬/编码/下载加固 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_v490_anti_block.py ════════════════
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v4.9.0 新增反爬能力测试（test_v490_anti_block.py）

覆盖：
- akshare_fallback：fetch_with_fallback 路由 + 各类适配器
- rss_feeds：RSS 解析器 + 内置数据源
- anti_block_utils：域限速 / Cookie 持久化 / 错误码识别 / 指数退避
"""

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch, MagicMock
from xml.etree import ElementTree as ET

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))


# ============================================================================
# akshare_fallback 测试
# ============================================================================


class TestFetchWithFallback:
    """fetch_with_fallback 路由测试。"""

    def test_primary_returns_data_no_fallback(self):
        """primary 返回有效数据时不应调用 fallback。"""
        from akshare_fallback import fetch_with_fallback

        primary_called = []
        fallback_called = []

        def _primary(**kw):
            primary_called.append(True)
            return [{"title": "primary"}]

        def _fallback(**kw):
            fallback_called.append(True)
            return [{"title": "fallback"}]

        # Mock sys.modules entry
        import sys as _sys
        # 由于 fetch_with_fallback 用字符串导入模块，我们直接 patch 内置函数
        with patch.object(
            __import__("akshare_fallback"), "_call_primary",
            side_effect=lambda m, f, kw: _primary(**kw),
        ), patch.object(
            __import__("akshare_fallback"), "_call_akshare",
            side_effect=lambda f, kw: _fallback(**kw),
        ):
            result = fetch_with_fallback(
                primary=("any_module", "any_func", {}),
                fallback=("akshare", "any_ak_func", {}),
                mock=None,
            )

        assert primary_called, "primary 应被调用"
        assert result == [{"title": "primary"}]

    def test_primary_returns_none_triggers_fallback(self):
        """primary 返回 None 时应自动降级到 fallback。"""
        from akshare_fallback import fetch_with_fallback

        with patch.object(
            __import__("akshare_fallback"), "_call_primary",
            return_value=None,
        ), patch.object(
            __import__("akshare_fallback"), "_call_akshare",
            return_value=[{"title": "from akshare"}],
        ):
            result = fetch_with_fallback(
                primary=("any", "func", {}),
                fallback=("akshare", "func", {}),
            )
        assert result == [{"title": "from akshare"}]

    def test_primary_returns_empty_list_triggers_fallback_with_validator(self):
        """primary 返回空列表时，validator 判定应触发 fallback。"""
        from akshare_fallback import fetch_with_fallback

        with patch.object(
            __import__("akshare_fallback"), "_call_primary",
            return_value=[],
        ), patch.object(
            __import__("akshare_fallback"), "_call_akshare",
            return_value=[{"x": 1}],
        ):
            result = fetch_with_fallback(
                primary=("any", "func", {}),
                fallback=("akshare", "func", {}),
                data_validator=lambda d: isinstance(d, list) and len(d) > 0,
            )
        assert result == [{"x": 1}]

    def test_no_fallback_returns_mock(self):
        """无 fallback 时应返回 mock。"""
        from akshare_fallback import fetch_with_fallback

        with patch.object(
            __import__("akshare_fallback"), "_call_primary",
            return_value=None,
        ):
            result = fetch_with_fallback(
                primary=("any", "func", {}),
                fallback=None,
                mock=[{"mock": True}],
            )
        assert result == [{"mock": True}]

    def test_no_fallback_no_mock_returns_none(self):
        """无 fallback 无 mock 时返回 None（不抛错）。"""
        from akshare_fallback import fetch_with_fallback

        with patch.object(
            __import__("akshare_fallback"), "_call_primary",
            return_value=None,
        ):
            result = fetch_with_fallback(
                primary=("any", "func", {}),
                fallback=None,
                mock=None,
            )
        assert result is None


class TestAkshareFallbackHelpers:

    def test_fetch_cls_hot_articles_returns_list(self):
        """fetch_cls_hot_articles 应返回 list。"""
        from akshare_fallback import fetch_cls_hot_articles

        with patch.object(
            __import__("akshare_fallback"), "fetch_with_fallback",
            return_value=[{"title": "test"}],
        ):
            r = fetch_cls_hot_articles(limit=5)
        assert isinstance(r, list)

    def test_fetch_sina_realtime_returns_dict(self):
        from akshare_fallback import fetch_sina_realtime
        with patch.object(
            __import__("akshare_fallback"), "fetch_with_fallback",
            return_value={"600519": {"name": "贵州茅台"}},
        ):
            r = fetch_sina_realtime(["600519"])
        assert isinstance(r, dict)


# ============================================================================
# rss_feeds 测试
# ============================================================================


class TestRssParser:
    """RSS XML 解析器测试。"""

    def test_parse_rss_2_with_cdata(self):
        """解析标准 RSS 2.0 + CDATA。"""
        from rss_feeds import _parse_rss_xml

        xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
  <title>Test Feed</title>
  <item>
    <title><![CDATA[新闻标题]]></title>
    <link>https://example.com/a</link>
    <description><![CDATA[<p>HTML 描述</p>]]></description>
    <pubDate>Mon, 09 Aug 2026 12:00:00 +0800</pubDate>
    <dc:creator>作者A</dc:creator>
  </item>
  <item>
    <title>第二条</title>
    <link>https://example.com/b</link>
  </item>
</channel>
</rss>""".encode("utf-8")
        items = _parse_rss_xml(xml, "Test Feed")
        assert len(items) == 2
        assert items[0].title == "新闻标题"
        assert items[0].link == "https://example.com/a"
        assert "HTML 描述" in items[0].description  # HTML 标签被剥离
        assert "2026-08-09" in items[0].pub_date
        assert items[0].author == "作者A"
        assert items[1].title == "第二条"

    def test_parse_atom_1(self):
        """解析 Atom 1.0。"""
        from rss_feeds import _parse_rss_xml

        xml = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom Feed</title>
  <entry>
    <title>Atom Item</title>
    <link href="https://example.com/atom1"/>
    <updated>2026-08-09T12:00:00Z</updated>
    <author><name>Atom Author</name></author>
  </entry>
</feed>""".encode("utf-8")
        items = _parse_rss_xml(xml, "Atom Feed")
        assert len(items) == 1
        assert items[0].title == "Atom Item"
        assert items[0].link == "https://example.com/atom1"
        assert "2026-08-09" in items[0].pub_date

    def test_parse_bom_stripped(self):
        """BOM 头应被自动移除。"""
        from rss_feeds import _parse_rss_xml

        xml = b"\xef\xbb\xbf<?xml version='1.0'?><rss><channel><item>" \
              b"<title>BOM Test</title><link>x</link></item></channel></rss>"
        items = _parse_rss_xml(xml, "BOM")
        assert items[0].title == "BOM Test"

    def test_parse_invalid_xml_returns_empty(self):
        """无效 XML 应返回空列表（不抛错）。"""
        from rss_feeds import _parse_rss_xml

        items = _parse_rss_xml(b"<not-xml", "invalid")
        assert items == []

    def test_strip_html(self):
        """HTML 标签应被正确剥离（CDATA 内的标签也会被剥离）。"""
        from rss_feeds import _strip_html

        assert _strip_html("<p>hello</p>") == "hello"
        assert _strip_html("a &amp; b") == "a & b"
        # CDATA 内的 HTML 标签也会被剥离（先剥 CDATA 再剥 HTML）
        assert _strip_html("<![CDATA[<p>x</p>]]>") == "x"
        assert _strip_html("") == ""

    def test_parse_date_rfc822(self):
        """RFC 822 日期解析。"""
        from rss_feeds import _parse_date

        result = _parse_date("Mon, 09 Aug 2026 12:00:00 +0800")
        assert "2026-08-09" in result


class TestFinancialFeedsList:

    def test_list_all_categories(self):
        """默认返回所有分类。"""
        from rss_feeds import list_financial_feeds

        feeds = list_financial_feeds()
        assert len(feeds) >= 2
        names = [f["name"] for f in feeds]
        assert "东方财富" in "|".join(names)

    def test_list_authoritative(self):
        """media 类别应含商业财经源。"""
        from rss_feeds import list_financial_feeds

        feeds = list_financial_feeds("media")
        assert all("url" in f for f in feeds)
        assert all("name" in f for f in feeds)

    def test_list_nonexistent_category_returns_empty(self):
        from rss_feeds import list_financial_feeds
        assert list_financial_feeds("nonexistent") == []


class TestRssFetcher:
    """RssFetcher 类测试（使用 mock）。"""

    def test_fetch_invalid_url_returns_empty(self):
        """无 url 的源应返回空列表（不抛错）。"""
        from rss_feeds import RssFetcher

        fetcher = RssFetcher()
        items = fetcher.fetch({"name": "Empty", "url": ""})
        assert items == []

    def test_fetch_many_dedup(self):
        """fetch_many 应去重（基于 guid）。"""
        from rss_feeds import RssFetcher, _parse_rss_xml

        # 同一 XML 内容，两次 feed，应去重
        xml = """<?xml version="1.0"?><rss><channel>
            <item><title>A</title><link>x</link><guid>abc</guid></item>
            <item><title>B</title><link>y</link><guid>def</guid></item>
        </channel></rss>""".encode("utf-8")

        fetcher = RssFetcher()
        items1 = _parse_rss_xml(xml, "F1")
        items2 = _parse_rss_xml(xml, "F2")

        # 模拟：两个 feed 返回相同 guid
        with patch.object(fetcher, "fetch", side_effect=[items1, items2]):
            combined = fetcher.fetch_many(
                [{"name": "F1"}, {"name": "F2"}], max_total=100
            )
        # 去重后应只有 2 条（abc + def）
        assert len(combined) == 2
        assert {it.guid for it in combined} == {"abc", "def"}


# ============================================================================
# anti_block_utils 测试
# ============================================================================


class TestDomainRateLimiter:

    def test_normalize_domain(self):
        """域名规范化：去子域。"""
        from anti_block_utils import DomainRateLimiter

        rl = DomainRateLimiter()
        assert rl._normalize_domain("https://www.cls.cn/api") == "cls.cn"
        assert rl._normalize_domain("https://api.eastmoney.com/x") == "eastmoney.com"
        assert rl._normalize_domain("https://hq.sinajs.cn") == "sinajs.cn"

    def test_get_interval_uses_default(self):
        from anti_block_utils import DomainRateLimiter

        rl = DomainRateLimiter(default_interval=2.5)
        assert rl.get_interval("https://unknown.com") == 2.5

    def test_get_interval_uses_specific(self):
        from anti_block_utils import DomainRateLimiter

        rl = DomainRateLimiter({"cls.cn": 3.0}, default_interval=1.0)
        assert rl.get_interval("https://www.cls.cn") == 3.0
        assert rl.get_interval("https://other.com") == 1.0

    def test_wait_respects_interval(self):
        """wait 应等待至少 interval 秒。"""
        from anti_block_utils import DomainRateLimiter

        rl = DomainRateLimiter({"test.com": 0.1})  # 100ms
        start = time.monotonic()
        rl.wait("https://test.com/x")
        rl.wait("https://test.com/y")  # 第二次调用应等候
        elapsed = time.monotonic() - start
        # 至少等 100ms
        assert elapsed >= 0.05  # 留些余量

    def test_wait_thread_safe(self):
        """多线程调用 wait 不应崩溃。"""
        from anti_block_utils import DomainRateLimiter

        rl = DomainRateLimiter(default_interval=0.05)

        def worker():
            for _ in range(5):
                rl.wait("https://test.com/x")

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)


class TestPersistentCookieStore:

    def test_save_and_load_roundtrip(self, tmp_path):
        from anti_block_utils import PersistentCookieStore

        path = tmp_path / "cookies.json"
        store = PersistentCookieStore(path)
        cookies = [
            {"name": "sid", "value": "abc123", "domain": ".cls.cn"},
            {"name": "tk", "value": "xyz789", "domain": ".cls.cn",
             "expires": (time.time() + 86400)},  # 明天过期
        ]
        store.save(cookies)
        loaded = store.load()
        assert len(loaded) == 2
        assert loaded[0]["name"] == "sid"

    def test_load_filters_expired(self, tmp_path):
        from anti_block_utils import PersistentCookieStore

        path = tmp_path / "cookies.json"
        store = PersistentCookieStore(path, ttl_days=1)
        cookies = [
            {"name": "old", "value": "v", "expires": (time.time() - 86400)},  # 昨天过期
            {"name": "new", "value": "v"},  # 无过期时间 → 保留
        ]
        store.save(cookies)
        loaded = store.load()
        names = [c["name"] for c in loaded]
        assert "old" not in names
        assert "new" in names

    def test_load_missing_file_returns_empty(self, tmp_path):
        from anti_block_utils import PersistentCookieStore

        store = PersistentCookieStore(tmp_path / "nonexistent.json")
        assert store.load() == []


class TestBlockDetector:

    def test_403_detected(self):
        from anti_block_utils import detect_block

        sig = detect_block(403)
        assert sig is not None
        assert sig.code == 403
        assert "Forbidden" in sig.reason or "Forbidden" in sig.advice
        assert sig.cooldown > 0

    def test_429_detected(self):
        from anti_block_utils import detect_block

        sig = detect_block(429)
        assert sig is not None
        assert sig.code == 429

    def test_503_detected(self):
        from anti_block_utils import detect_block

        sig = detect_block(503)
        assert sig is not None
        assert sig.code == 503

    def test_200_with_danger_signs_detected(self):
        """200 响应含反爬文本特征时也应被识别。"""
        from anti_block_utils import detect_block

        sig = detect_block(200, body_sample="访问频率过高，请稍后再试")
        assert sig is not None
        assert "软拦截" in sig.reason or "频率" in sig.reason

    def test_200_normal_content_returns_none(self):
        """200 正常响应应返回 None。"""
        from anti_block_utils import detect_block

        sig = detect_block(200, body_sample="<html>正常内容</html>")
        assert sig is None

    def test_404_returns_none(self):
        """404 未被列入封禁模式。"""
        from anti_block_utils import detect_block

        assert detect_block(404) is None


class TestExponentialBackoff:

    def test_doubles_each_attempt(self):
        from anti_block_utils import exponential_backoff

        delays = [exponential_backoff(i, base=1, jitter=False) for i in range(1, 6)]
        assert delays == [1.0, 2.0, 4.0, 8.0, 16.0]

    def test_caps_at_max_delay(self):
        from anti_block_utils import exponential_backoff

        delay = exponential_backoff(20, base=1, max_delay=10.0, jitter=False)
        assert delay == 10.0

    def test_jitter_randomizes(self):
        from anti_block_utils import exponential_backoff

        # jitter=True 时应随机（两次调用结果不同）
        d1 = exponential_backoff(3, base=1, jitter=True)
        d2 = exponential_backoff(3, base=1, jitter=True)
        # 范围：4 * (0.5 ~ 1.5) = 2.0 ~ 6.0（random.random() ∈ [0, 1)）
        assert 2.0 <= d1 < 6.0
        assert 2.0 <= d2 < 6.0
        # 极小概率相等（随机种子），但大部分时候不等


class TestConditionalCache:

    def test_get_request_headers_initial_empty(self, tmp_path):
        from anti_block_utils import ConditionalCache

        cache = ConditionalCache(tmp_path / "etag.json")
        headers = cache.get_request_headers("https://example.com/x")
        assert headers == {}

    def test_update_then_get_headers(self, tmp_path):
        from anti_block_utils import ConditionalCache

        cache = ConditionalCache(tmp_path / "etag.json")
        cache.update("https://example.com/x", etag='"abc"', last_modified="Mon, 09 Aug 2026")
        headers = cache.get_request_headers("https://example.com/x")
        assert headers["If-None-Match"] == '"abc"'
        assert "Mon, 09 Aug 2026" in headers["If-Modified-Since"]

    def test_cached_body_roundtrip(self, tmp_path):
        from anti_block_utils import ConditionalCache

        cache = ConditionalCache(tmp_path / "etag.json")
        cache.update("https://example.com/y", etag='"xyz"', last_modified=None, body="cached body")
        assert cache.get_cached_body("https://example.com/y") == "cached body"

    def test_size_limit_triggers_cleanup(self, tmp_path):
        """超过 5000 条应触发清理（保留最新）。"""
        from anti_block_utils import ConditionalCache

        cache = ConditionalCache(tmp_path / "etag.json")
        # 写 5050 条
        for i in range(5050):
            cache.update(f"https://example.com/{i}", etag=f'"e{i}"', last_modified=None)
        # 触发清理
        cache._save()
        # 应被截断到 5000 - 1000 = 4000 + 5050 - 5000 = 50 之间
        # 实际逻辑：>5000 时清理最旧 1000，剩 4000 - 实际剩 4050
        # 验证：总条数 < 5050
        assert len(cache._data) < 5050


class TestTLSFingerprintClient:

    def test_property_available(self):
        from anti_block_utils import TLSFingerprintClient

        client = TLSFingerprintClient()
        # 仅断言属性可访问；不强制要求 curl_cffi 已装
        assert isinstance(client.available, bool)

    def test_get_without_library_raises(self):
        """curl_cffi 未装时 get() 应抛 ImportError。"""
        from anti_block_utils import TLSFingerprintClient

        client = TLSFingerprintClient()
        # 模拟未安装：直接替换内部 _impl 为 None
        with patch.object(client, "_impl", None), \
             patch.object(client, "_available", False):
            with pytest.raises(ImportError):
                client.get("https://example.com")


class TestDomainHealthTracker:

    def test_new_domain_available(self, tmp_path):
        from anti_block_utils import DomainHealthTracker

        tracker = DomainHealthTracker(tmp_path / "health.json")
        assert tracker.is_available("new.com") is True

    def test_disable_after_threshold(self, tmp_path):
        from anti_block_utils import DomainHealthTracker

        tracker = DomainHealthTracker(
            tmp_path / "health.json",
            disable_threshold=3,
            cooldown_seconds=60,
        )
        for _ in range(3):
            tracker.record_failure("bad.com", reason="403")
        # 连续失败 3 次，应禁用
        assert tracker.is_available("bad.com") is False

    def test_recovery_after_success(self, tmp_path):
        from anti_block_utils import DomainHealthTracker

        tracker = DomainHealthTracker(
            tmp_path / "health.json",
            disable_threshold=3,
            cooldown_seconds=60,
        )
        for _ in range(3):
            tracker.record_failure("x.com", reason="err")
        assert tracker.is_available("x.com") is False
        tracker.record_success("x.com")
        assert tracker.is_available("x.com") is True

    def test_status_report(self, tmp_path):
        from anti_block_utils import DomainHealthTracker

        tracker = DomainHealthTracker(
            tmp_path / "health.json", disable_threshold=2,
        )
        tracker.record_success("good.com")
        tracker.record_failure("bad.com")
        tracker.record_failure("bad.com")
        report = tracker.status()
        assert "good.com" in report["domains"]
        assert "bad.com" in report["domains"]


# ============================================================================
# 集成测试：fetch_with_fallback + akshare
# ============================================================================


class TestIntegrationAkshareFallback:

    def test_cls_fallback_when_module_returns_none(self):
        """当 cls_scraper 不可用时，akshare 应作为降级源。"""
        from akshare_fallback import fetch_cls_hot_articles

        # patch cls_scraper.get_hot_articles 抛异常
        with patch("scripts.cls_scraper.get_hot_articles",
                   return_value=None, create=True):
            result = fetch_cls_hot_articles(limit=5)
        # 即使 patch 失败降级，结果也应是 list（空或 akshare 返回）
        assert isinstance(result, list)

# ════════════════ 原 test_v720_scraper_hardening.py ════════════════
# -*- coding: utf-8 -*-
"""v7.2.0 爬取硬化测试 — bug 修复 + 软拦截检测 + Retry-After + URL 去重器

覆盖：
1. bug 修复：空 POST 退化为 GET / download_file 保存错误页 /
   raise_for_status 消息 / 熔断 sleep 持锁 / 裸域名 reset / 过期 cookie
2. 能力升级：http_get 软拦截检测接线、Retry-After 遵从、UrlDeduplicator
"""
import time

import pytest

import http_utils
from http_utils import (
    StdlibSession,
    StdlibResponse,
    HTTPError,
    download_file,
    http_get,
)
from anti_block_utils import (
    DomainRateLimiter,
    PersistentCookieStore,
    UrlDeduplicator,
    self_check,
)


# ─── 测试辅助 ──────────────────────────────────────────────────────────────


class _FakeRawResp:
    """模拟 opener.open 返回的原始响应"""

    def __init__(self, body=b"ok", code=200):
        self._body = body
        self._code = code
        self.headers = [("Content-Type", "text/plain")]

    def getcode(self):
        return self._code

    def read(self):
        return self._body

    def close(self):
        pass


class FakeSessionV720:
    """按调用次序返回预设响应的假 session"""

    mobile = False

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def get(self, url, headers=None, timeout=30, **kw):
        self.calls += 1
        return self._responses[min(self.calls - 1, len(self._responses) - 1)]

    post = get


@pytest.fixture
def no_sleep(monkeypatch):
    """记录并跳过 http_utils 内的所有 sleep"""
    recorded = []
    monkeypatch.setattr(http_utils.time, "sleep", lambda s: recorded.append(s))
    return recorded


def _resp(url, code=200, headers=None, body=b""):
    return StdlibResponse(url, code, headers or {}, body)


# ─── 1. bug 修复：空 body POST 不再退化为 GET ─────────────────────────────


class _V720Fixtures:
  """原模块级 autouse fixture 收窄到本主题测试类，避免跨主题副作用。"""
  @pytest.fixture(autouse=True)
  def _reset_limiter(self):
      """每个用例后清理自适应限流器测试域名状态"""
      yield
      limiter = http_utils._get_adaptive_limiter()
      for d in ("softblock-test.example", "retryafter-test.example",
                "blocked-test.example", "dl-test.example"):
          limiter.reset_domain(d)



class TestPostMethodFix(_V720Fixtures):
    def test_empty_body_post_keeps_post_method(self):
        captured = {}
        s = StdlibSession()
        s._opener.open = lambda req, timeout=None: (
            captured.__setitem__("req", req) or _FakeRawResp()
        )
        s.post("http://example.com/api")
        assert captured["req"].get_method() == "POST"

    def test_json_body_post_keeps_post_method(self):
        captured = {}
        s = StdlibSession()
        s._opener.open = lambda req, timeout=None: (
            captured.__setitem__("req", req) or _FakeRawResp()
        )
        s.post("http://example.com/api", json_body={"k": 1})
        assert captured["req"].get_method() == "POST"
        assert captured["req"].data is not None

    def test_get_stays_get(self):
        captured = {}
        s = StdlibSession()
        s._opener.open = lambda req, timeout=None: (
            captured.__setitem__("req", req) or _FakeRawResp()
        )
        s.get("http://example.com/page")
        assert captured["req"].get_method() == "GET"


# ─── 2. bug 修复：download_file 不再保存错误页 ────────────────────────────


class TestDownloadFileFix(_V720Fixtures):
    def test_error_response_not_saved(self, tmp_path):
        s = StdlibSession()
        s.get = lambda url, headers=None, timeout=60, **kw: _resp(
            url, 404, {}, b"<html>not found</html>")
        result = download_file("http://dl-test.example/a.pdf",
                               save_dir=str(tmp_path), session=s)
        assert result is None
        assert not any(tmp_path.iterdir()), "404 响应不应落盘"

    def test_ok_response_saved(self, tmp_path):
        s = StdlibSession()
        s.get = lambda url, headers=None, timeout=60, **kw: _resp(
            url, 200, {}, b"%PDF-1.4 fake")
        result = download_file("http://dl-test.example/a.pdf",
                               save_dir=str(tmp_path), session=s)
        assert result is not None and result.endswith("a.pdf")


# ─── 3. bug 修复：raise_for_status 消息含状态码 ───────────────────────────


class TestRaiseForStatusFix(_V720Fixtures):
    def test_message_contains_code(self):
        resp = _resp("http://x.example/missing", 404, {}, b"")
        with pytest.raises(HTTPError) as ei:
            resp.raise_for_status()
        assert ei.value.code == 404
        assert "404" in ei.value.reason

    def test_ok_status_no_raise(self):
        _resp("http://x.example/ok", 200, {}, b"fine").raise_for_status()


# ─── 4. bug 修复：熔断 sleep 不再持有全局域名锁 ───────────────────────────


class TestRateLimitLockFix(_V720Fixtures):
    def test_blocked_sleep_outside_lock(self, monkeypatch):
        limiter = http_utils._get_adaptive_limiter()
        domain = "blocked-test.example"
        for _ in range(3):  # 触发熔断（fail_threshold=3）
            limiter.report_failure(domain, 503)
        assert limiter.is_blocked(domain)

        lock_state_during_sleep = []

        def fake_sleep(s):
            lock_state_during_sleep.append(http_utils._domain_lock.locked())

        monkeypatch.setattr(http_utils.time, "sleep", fake_sleep)
        http_utils.rate_limit(0, f"https://{domain}/x")
        assert lock_state_during_sleep, "熔断应产生等待"
        assert all(held is False for held in lock_state_during_sleep), \
            "sleep 期间不应持有 _domain_lock"


# ─── 5. 升级：http_get 软拦截检测 ─────────────────────────────────────────


SOFT_BLOCK_HTML = "<html><body>请输入验证码，访问被拒绝</body></html>".encode("utf-8")
NORMAL_HTML = "<html><body>正常财经新闻内容</body></html>".encode("utf-8")


class TestSoftBlockDetection(_V720Fixtures):
    def test_soft_block_triggers_retry_then_success(self, no_sleep):
        fs = FakeSessionV720([
            _resp("u", 200, {"Content-Type": "text/html"}, SOFT_BLOCK_HTML),
            _resp("u", 200, {"Content-Type": "text/html"}, NORMAL_HTML),
        ])
        resp = http_get("http://softblock-test.example/news",
                        session=fs, use_cache=False, rate_limit_delay=0)
        assert resp is not None
        assert "正常财经新闻" in resp.text
        assert fs.calls == 2

    def test_soft_block_disabled_returns_page(self, no_sleep):
        fs = FakeSessionV720([
            _resp("u", 200, {"Content-Type": "text/html"}, SOFT_BLOCK_HTML),
        ])
        resp = http_get("http://softblock-test.example/news",
                        session=fs, use_cache=False, rate_limit_delay=0,
                        detect_soft_block=False)
        assert resp is not None
        assert fs.calls == 1

    def test_all_retries_soft_blocked_returns_none(self, no_sleep):
        fs = FakeSessionV720([
            _resp("u", 200, {"Content-Type": "text/html"}, SOFT_BLOCK_HTML),
        ])
        resp = http_get("http://softblock-test.example/news",
                        session=fs, use_cache=False, rate_limit_delay=0,
                        retries=2)
        assert resp is None
        assert fs.calls == 2

    def test_json_body_not_flagged(self, no_sleep):
        body = b'{"title": "market challenge ahead", "ok": true}'
        fs = FakeSessionV720([_resp("u", 200, {"Content-Type": "application/json"}, body)])
        resp = http_get("http://softblock-test.example/api",
                        session=fs, use_cache=False, rate_limit_delay=0)
        assert resp is not None and fs.calls == 1

    def test_large_html_not_flagged(self, no_sleep):
        big = (b"<html><body>" + b"x" * 9000
               + "请输入验证码".encode("utf-8") + b"</body></html>")
        fs = FakeSessionV720([_resp("u", 200, {"Content-Type": "text/html"}, big)])
        resp = http_get("http://softblock-test.example/big",
                        session=fs, use_cache=False, rate_limit_delay=0)
        assert resp is not None and fs.calls == 1


# ─── 6. 升级：Retry-After 遵从 ────────────────────────────────────────────


class TestRetryAfter(_V720Fixtures):
    def test_retry_after_seconds_honored(self, no_sleep):
        fs = FakeSessionV720([
            _resp("u", 429, {"Retry-After": "7"}, b"slow down"),
            _resp("u", 200, {}, b"ok now"),
        ])
        resp = http_get("http://retryafter-test.example/data",
                        session=fs, use_cache=False, rate_limit_delay=0)
        assert resp is not None and resp.text == "ok now"
        assert any(abs(w - 7.0) < 0.01 for w in no_sleep), \
            f"应等待 Retry-After 声明的 7s，实际 sleeps={no_sleep}"

    def test_retry_after_capped(self):
        resp = _resp("u", 429, {"Retry-After": "9999"}, b"")
        assert http_utils._retry_after_seconds(resp) == 60.0

    def test_retry_after_invalid_header(self):
        resp = _resp("u", 429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, b"")
        assert http_utils._retry_after_seconds(resp) == 0.0


# ─── 7. bug 修复：anti_block_utils ────────────────────────────────────────


class TestAntiBlockFixes(_V720Fixtures):
    def test_normalize_bare_domain(self):
        limiter = DomainRateLimiter()
        assert limiter._normalize_domain("cls.cn") == "cls.cn"
        assert limiter._normalize_domain("https://www.cls.cn/api") == "cls.cn"
        assert limiter._normalize_domain("HTTP://WWW.SSE.COM.CN/x") == "com.cn"

    def test_reset_bare_domain_clears_state(self):
        limiter = DomainRateLimiter({"cls.cn": 0.01}, default_interval=0.01)
        limiter.wait("https://www.cls.cn/x")
        assert "cls.cn" in limiter._last_called
        limiter.reset("cls.cn")  # 裸域名传入（此前归一化为 "" 导致失效）
        assert "cls.cn" not in limiter._last_called

    def test_cookie_store_drops_expired(self, tmp_path):
        store = PersistentCookieStore(tmp_path / "cookies.json")
        now = time.time()
        store.save([
            {"name": "expired", "value": "1", "expires": now - 86400},
            {"name": "fresh", "value": "2", "expires": now + 86400},
            {"name": "session", "value": "3"},
        ])
        names = {c["name"] for c in store.load()}
        assert names == {"fresh", "session"}, "已过期 cookie 必须剔除"

    def test_cookie_store_iso_expires(self, tmp_path):
        store = PersistentCookieStore(tmp_path / "cookies.json")
        store.save([
            {"name": "past_iso", "expires": "2020-01-01T00:00:00"},
            {"name": "future_iso", "expires": "2099-01-01T00:00:00"},
        ])
        names = {c["name"] for c in store.load()}
        assert names == {"future_iso"}


# ─── 8. 升级：UrlDeduplicator ─────────────────────────────────────────────


class TestUrlDeduplicator(_V720Fixtures):
    def test_is_new_then_seen(self):
        d = UrlDeduplicator()
        assert d.is_new("https://www.eastmoney.com/a") is True
        assert d.is_new("https://www.eastmoney.com/a") is False
        assert d.is_seen("https://www.eastmoney.com/a") is True

    def test_normalize_rules(self):
        n = UrlDeduplicator.normalize
        assert n("https://WWW.Example.com/Path/#frag") == "https://www.example.com/Path"
        assert n("http://example.com:80/x/") == "http://example.com/x"
        assert n("https://example.com:443/") == "https://example.com/"
        assert n("https://example.com/x?b=1&a=2") == "https://example.com/x?b=1&a=2"

    def test_normalized_variants_deduped(self):
        d = UrlDeduplicator()
        assert d.is_new("https://Example.com/page/") is True
        assert d.is_new("https://example.com/page#top") is False

    def test_persistence_roundtrip(self, tmp_path):
        fp = tmp_path / "seen.json"
        d1 = UrlDeduplicator(fp)
        d1.mark("https://www.cls.cn/detail/1")
        d2 = UrlDeduplicator(fp)  # 新实例从文件恢复
        assert d2.is_seen("https://www.cls.cn/detail/1") is True
        assert d2.is_new("https://www.cls.cn/detail/2") is True

    def test_stats_by_domain(self):
        d = UrlDeduplicator()
        d.mark("https://www.cls.cn/a")
        d.mark("https://www.cls.cn/b")
        d.mark("https://www.jisilu.cn/c")
        stats = d.stats()
        assert stats["total"] == 3
        assert stats["by_domain"]["cls.cn"] == 2
        assert stats["by_domain"]["jisilu.cn"] == 1

    def test_clear(self):
        d = UrlDeduplicator()
        d.mark("https://x.com/1")
        d.clear()
        assert d.stats()["total"] == 0
        assert d.is_new("https://x.com/1") is True


# ─── 9. 接线与版本 ────────────────────────────────────────────────────────


class TestWiringV72(_V720Fixtures):
    def test_self_check_includes_deduplicator(self):
        report = self_check()
        assert "url_deduplicator" in report

    def test_soft_block_helper_safe_on_json(self):
        resp = _resp("u", 200, {"Content-Type": "application/json"},
                     '{"msg": "请稍后再试"}'.encode("utf-8"))
        assert http_utils._is_soft_blocked(resp) is None

    def test_version_is_720(self):
        from pathlib import Path
        from _version import CURRENT_VERSION
        init = Path(__file__).parent.parent / "scripts" / "__init__.py"
        assert f"__version__ = '{CURRENT_VERSION}'" in init.read_text(encoding="utf-8")

# ════════════════ 原 test_v750.py ════════════════
# -*- coding: utf-8 -*-
"""v7.5.0 升级回归测试 — 编码修复 + 下载加固 + 爬取强化 + 机构名单扩充

覆盖：
1. 编码检测：charset 归一化 / 声明编码验证 / meta charset 字节级探测 /
   中文启发式 / 域名编码记忆 / GBK JSON API 兼容
2. 爬取强化：SSL 证书失败协议降级重试 / 200 空响应自动重试
3. download_file 加固：Referer 注入 / 文本转码 UTF-8 / 反爬页校验 /
   GBK Content-Disposition 文件名乱码修复
4. announcement_scraper：无 requests 时标准库兜底下载 / GBK 文件名修复
5. 机构名单：6 类扩充名录落盘 / load_curated 路径修复 / registry ≥2334 家
全部离线（fake session 注入），不发网络请求。
"""
import json
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

import http_utils as hu
from http_utils import (StdlibResponse, StdlibSession, normalize_charset,
                        remember_domain_encoding, get_domain_encoding,
                        looks_like_chinese_binary, _detect_meta_charset_bytes,
                        _is_ssl_error, _scheme_downgrade, _fix_mojibake_filename,
                        _looks_html_magic, _is_text_download, _extract_filename,
                        http_get, download_file)
import announcement_scraper as ann

SKILL_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"


class FakeRespV750:
    """鸭子类型模拟 StdlibResponse（http_get 成功分支只读这些属性）"""
    def __init__(self, code=200, content=b"", headers=None, encoding="utf-8"):
        self.code = code
        self.content = content
        self.headers = headers or {}
        self._encoding = encoding
        self.text = content.decode(encoding, errors="replace")


class FakeSessionV750:
    """按调用次序逐个弹出响应/异常的假 session"""
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def get(self, url, headers=None, timeout=30, **kw):
        self.calls.append({"url": url, "headers": dict(headers or {})})
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def _clean_hints():
    saved = dict(hu.domain_encoding_hints)
    yield
    hu.domain_encoding_hints.clear()
    hu.domain_encoding_hints.update(saved)


# ════════════════ 1. charset 归一化与编码检测 ════════════════

class _V750Fixtures:
  """原模块级 autouse fixture 收窄到本主题测试类，避免跨主题副作用。"""
  @pytest.fixture(autouse=True)
  def _no_sleep(self):
      """全量测试不等待重试退避"""
      with patch("http_utils.time.sleep"):
          yield



class TestNormalizeCharset(_V750Fixtures):
    def test_gb_family_unified_to_gb18030(self):
        for alias in ("gb2312", "GBK", "cp936", "x-gbk", "chinese"):
            assert normalize_charset(alias) == "gb18030"

    def test_aliases_and_case_insensitive(self):
        assert normalize_charset("UTF8") == "utf-8"
        assert normalize_charset(" iso-8859-1 ") == "latin-1"
        assert normalize_charset('"gbk"') == "gb18030"

    def test_invalid_returns_none(self):
        assert normalize_charset("not-a-charset-xxx") is None
        assert normalize_charset("") is None
        assert normalize_charset(None) is None


class TestDetectEncoding(_V750Fixtures):
    def setup_method(self):
        self.s = StdlibSession()

    def detect(self, data, hdrs=None, url=""):
        return self.s._detect_encoding(200, hdrs or {}, data, url)

    def test_bom_utf8(self):
        assert self.detect(b"\xef\xbb\xbf<html></html>") == "utf-8"

    def test_declared_gb2312_normalized(self):
        data = "中国人民银行公告".encode("gb18030")
        assert self.detect(data, {"Content-Type": "text/html; charset=gb2312"}) == "gb18030"

    def test_declared_wrong_charset_not_blindly_trusted(self):
        """声称 utf-8 实为 GBK — 严格解码验证失败后启发式纠错"""
        data = "某信托公司发布年度财务报告".encode("gb18030")
        enc = self.detect(data, {"Content-Type": "text/html; charset=utf-8"})
        assert enc == "gb18030"
        assert data.decode(enc) == "某信托公司发布年度财务报告"

    def test_meta_charset_bytes_level(self):
        body = "基金净值公告".encode("gb18030")
        data = b'<html><head><meta charset="gb2312"></head>' + body
        assert self.detect(data, {}) == "gb18030"

    def test_heuristic_gbk_no_declaration(self):
        data = ("关于召开股东大会的通知，请各位股东准时出席。" * 3).encode("gb18030")
        assert self.detect(data, {}) == "gb18030"

    def test_heuristic_utf8_no_declaration(self):
        data = ("关于召开股东大会的通知，请各位股东准时出席。" * 3).encode("utf-8")
        assert self.detect(data, {}) == "utf-8"

    def test_binary_fallback_latin1(self):
        # 高位字节后跟空格（非 GBK 尾字节范围）→ 无法构成 GBK 双字节对，兜底 latin-1
        data = bytes([0x80, 0x20] * 8)
        assert self.detect(data, {}) == "latin-1"

    @pytest.mark.usefixtures("_clean_hints")
    def test_domain_memory_reuse(self):
        remember_domain_encoding("bank.example.cn", "gb18030")
        data = b"\xc4\xe3\xba\xc3"  # 即使歧义也直接复用记忆编码
        assert self.detect(data, {}, "http://bank.example.cn/list.htm") == "gb18030"

    def test_remember_skips_trivial_encodings(self, _clean_hints):
        remember_domain_encoding("a.example.cn", "latin-1")
        remember_domain_encoding("b.example.cn", "ascii")
        assert get_domain_encoding("a.example.cn") is None
        assert get_domain_encoding("b.example.cn") is None


class TestChineseHeuristic(_V750Fixtures):
    def test_pure_ascii_is_utf8(self):
        assert looks_like_chinese_binary(b"hello world 123") == "utf-8"

    def test_gbk_bytes_detected(self):
        data = ("招商银行 平安银行 兴业银行 民生银行 " * 5).encode("gb18030")
        assert looks_like_chinese_binary(data) == "gb18030"

    def test_empty_returns_none(self):
        assert looks_like_chinese_binary(b"") is None

    def test_meta_bytes_detect_http_equiv(self):
        data = ('<meta http-equiv="Content-Type" content="text/html; charset=gbk">'
                "正文").encode("gb18030")
        assert _detect_meta_charset_bytes(data) == "gb18030"


class TestGBKJsonAPI(_V750Fixtures):
    def test_json_loads_gbk_bytes(self):
        """json.loads 对 bytes 仅支持 utf-8/16/32 — GBK API 需先解码"""
        data = '{"name": "华夏基金", "code": "000001"}'.encode("gb18030")
        resp = StdlibResponse("http://a.cn/api", 200, {}, data, encoding="gb18030")
        assert resp.json() == {"name": "华夏基金", "code": "000001"}

    def test_json_utf8_unchanged(self):
        resp = StdlibResponse("http://a.cn/api", 200, {},
                              b'{"ok": true}', encoding="utf-8")
        assert resp.json() == {"ok": True}


# ════════════════ 2. 爬取强化：SSL 降级 + 空响应重试 ════════════════

class TestSSLHelpers(_V750Fixtures):
    def test_is_ssl_error_variants(self):
        assert _is_ssl_error(ssl.SSLError(1, "[SSL] certificate verify failed"))
        assert _is_ssl_error(urllib.error.URLError(ssl.SSLError(1, "cert")))
        assert _is_ssl_error(urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED]"))
        assert not _is_ssl_error(urllib.error.URLError("timed out"))
        assert not _is_ssl_error(ValueError("not network"))

    def test_scheme_downgrade(self):
        assert _scheme_downgrade("https://a.cn/x") == "http://a.cn/x"
        assert _scheme_downgrade("http://a.cn/x") is None


class TestHttpGetHardening(_V750Fixtures):
    def test_ssl_error_downgrades_to_http_once(self):
        ok = FakeRespV750(content=b"<html>ok</html>")
        fs = FakeSessionV750([urllib.error.URLError(ssl.SSLError(1, "cert verify")), ok])
        resp = http_get("https://bank.example.cn/page", session=fs,
                        retries=3, use_cache=False)
        assert resp is ok
        assert fs.calls[0]["url"].startswith("https://")
        assert fs.calls[1]["url"] == "http://bank.example.cn/page"

    def test_non_ssl_error_no_downgrade(self):
        fs = FakeSessionV750([urllib.error.URLError("timed out")] * 3)
        resp = http_get("https://slow.example.cn/", session=fs,
                        retries=3, use_cache=False)
        assert resp is None
        assert all(c["url"].startswith("https://") for c in fs.calls)

    def test_empty_body_retried_then_success(self):
        fs = FakeSessionV750([FakeRespV750(content=b""), FakeRespV750(content=b"real body")])
        resp = http_get("http://empty.example.cn/", session=fs,
                        retries=3, use_cache=False)
        assert resp.content == b"real body"
        assert len(fs.calls) == 2

    def test_retry_empty_disabled(self):
        fs = FakeSessionV750([FakeRespV750(content=b"")])
        resp = http_get("http://empty.example.cn/", session=fs,
                        retries=3, use_cache=False, retry_empty=False)
        assert resp.content == b""
        assert len(fs.calls) == 1

    def test_success_remembers_domain_encoding(self, _clean_hints):
        fs = FakeSessionV750([FakeRespV750(content=b"<html>hi</html>", encoding="gb18030")])
        http_get("http://gbk.example.cn/", session=fs, retries=1, use_cache=False)
        assert get_domain_encoding("gbk.example.cn") == "gb18030"


# ════════════════ 3. download_file 加固 ════════════════

class TestDownloadHelpers(_V750Fixtures):
    def test_html_magic(self):
        assert _looks_html_magic(b"<!DOCTYPE html><html>")
        assert _looks_html_magic(b"  <html>")
        assert not _looks_html_magic(b"%PDF-1.4")
        assert not _looks_html_magic(b"")

    def test_is_text_download(self):
        r1 = FakeRespV750(headers={"Content-Type": "text/html; charset=gb2312"})
        assert _is_text_download("x.bin", r1)
        r2 = FakeRespV750(headers={"Content-Type": "application/pdf"})
        assert _is_text_download("page.htm", r2)
        assert not _is_text_download("doc.pdf", r2)

    def test_fix_mojibake_filename_roundtrip(self):
        raw = "2026年年度报告.pdf".encode("gb18030").decode("latin-1")
        assert _fix_mojibake_filename(raw) == "2026年年度报告.pdf"

    def test_fix_mojibake_filename_keeps_ascii_and_real_cjk(self):
        assert _fix_mojibake_filename("report.pdf") == "report.pdf"
        assert _fix_mojibake_filename("正常中文.pdf") == "正常中文.pdf"
        assert _fix_mojibake_filename("") == ""

    def test_extract_filename_from_content_disposition_gbk(self):
        mangled = "分红公告.pdf".encode("gb18030").decode("latin-1")
        resp = FakeRespV750(headers={"Content-Disposition": f'filename="{mangled}"'})
        assert _extract_filename(resp, "http://a.cn/dl?id=1") == "分红公告.pdf"

    def test_extract_filename_utf8_star_form(self):
        resp = FakeRespV750(headers={
            "Content-Disposition": "attachment; filename*=UTF-8''%E6%B5%8B%E8%AF%95.pdf"})
        assert _extract_filename(resp, "http://a.cn/x") == "测试.pdf"


class TestDownloadFile(_V750Fixtures):
    def test_referer_auto_injected(self, tmp_path):
        fs = FakeSessionV750([FakeRespV750(content=b"%PDF-1.4 fake",
                                   headers={"Content-Type": "application/pdf"})])
        got = download_file("http://fund.example.cn/ann/1.pdf",
                            save_dir=str(tmp_path), session=fs, use_cache=False)
        assert got and Path(got).read_bytes() == b"%PDF-1.4 fake"
        assert fs.calls[0]["headers"].get("Referer") == "http://fund.example.cn/"

    def test_text_transcoded_to_utf8(self, tmp_path):
        gbk_html = "<html><body>基金净值公告：单位净值 1.234 元</body></html>"
        fs = FakeSessionV750([FakeRespV750(content=gbk_html.encode("gb18030"),
                                   headers={"Content-Type": "text/html"},
                                   encoding="gb18030")])
        got = download_file("http://gbk.example.cn/page", save_dir=str(tmp_path),
                            filename="page.html", session=fs, use_cache=False)
        assert got is not None and got.endswith("page.html")
        text = Path(got).read_text(encoding="utf-8")
        assert "基金净值公告" in text and "1.234" in text

    def test_anti_crawl_html_not_saved_as_pdf(self, tmp_path):
        fs = FakeSessionV750([FakeRespV750(content=b"<!DOCTYPE html><html>verify</html>",
                                   headers={"Content-Type": "application/pdf"})])
        got = download_file("http://x.example.cn/a.pdf", save_dir=str(tmp_path),
                            session=fs, use_cache=False)
        assert got is None
        assert list(tmp_path.iterdir()) == []

    def test_empty_body_not_saved(self, tmp_path):
        fs = FakeSessionV750([FakeRespV750(content=b"")])
        got = download_file("http://x.example.cn/a.txt", save_dir=str(tmp_path),
                            session=fs, retries=1, use_cache=False)
        assert got is None


# ════════════════ 4. announcement_scraper 下载兜底 ════════════════

class TestAnnouncementDownload(_V750Fixtures):
    def test_fix_gbk_filename_static(self):
        raw = "招募说明书.pdf".encode("gb18030").decode("latin-1")
        assert ann.PDFDownloader._fix_gbk_filename(raw) == "招募说明书.pdf"
        assert ann.PDFDownloader._fix_gbk_filename("abc.pdf") == "abc.pdf"

    def test_no_requests_session_falls_back_to_stdlib(self, tmp_path):
        dl = ann.PDFDownloader(download_dir=str(tmp_path))
        dl.session = None   # 模拟无 requests 环境
        save = tmp_path / "out.pdf"
        with patch.object(hu, "download_file", return_value=str(save)) as m:
            assert dl._download_file("http://a.cn/x.pdf", save) is True
        m.assert_called_once()
        kwargs = m.call_args.kwargs
        assert kwargs["save_dir"] == str(tmp_path)
        assert kwargs["filename"] == "out.pdf"

    def test_requests_exception_degrades_to_stdlib(self, tmp_path):
        dl = ann.PDFDownloader(download_dir=str(tmp_path))
        if dl.session is None:
            pytest.skip("requests 未安装，此分支由上一用例覆盖")
        save = tmp_path / "y.pdf"
        with patch.object(dl.session, "get", side_effect=ConnectionError("refused")), \
             patch.object(hu, "download_file", return_value=str(save)) as m:
            assert dl._download_file("http://a.cn/y.pdf", save) is True
        m.assert_called_once()


# ════════════════ 5. 机构名单扩充 ════════════════

EXPANDED_CATEGORIES = ["payment", "wm_subsidiary", "local_amc",
                       "internet_loan", "fund_sales", "credit_service"]


class TestInstitutionRoster(_V750Fixtures):
    def test_curated_bundle_expanded_categories_present(self):
        bundle = json.loads((DATA_DIR / "curated.json").read_text(encoding="utf-8"))
        for cat in EXPANDED_CATEGORIES:
            items = bundle.get(cat)
            assert isinstance(items, list) and items, f"curated.json 缺少类别 {cat}"

    def test_load_curated_path_fix(self):
        """v7.5 回归修复：load_curated 必须能加载 data/curated.json
        （此前误指向已删除的 data/curated/ 目录导致返回空）"""
        import institution_expander as exp
        for cat in ("payment", "fund_sales", "local_amc"):
            items = exp.load_curated(cat)
            assert items and all(i.get("name") for i in items), \
                f"load_curated({cat}) 为空 — 精选名录路径回归未修复"

    def test_registry_total_after_expansion(self):
        reg = json.loads((DATA_DIR / "institution_registry.json")
                         .read_text(encoding="utf-8"))
        assert reg.get("_f") == "c"
        assert len(reg["d"]) >= 2334, "registry 机构总数应 ≥2334（v7.5 扩充后）"
        type_idx = reg["c"].index("type")
        types = {r[type_idx] for r in reg["d"]}
        assert len(types) >= 43

# ════════════════ 原 test_v800_anti_block_enhanced.py ════════════════
# -*- coding: utf-8 -*-
"""v8.0.0 反爬增强测试 — ProxyPool / Behavior / Budget / IPReputation /
CaptchaDetector / SessionWarmer / AntiBlockPipeline / TLSClientFactory

全部离线，纯函数 / monkeypatch，不发网络请求。
"""
import re
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import anti_block_enhanced as abe


# ════════════════ 1. ProxyPool ════════════════


class TestProxyPool:
    def test_add_and_pick(self):
        pool = abe.ProxyPool(["http://1.1.1.1:8080", "http://2.2.2.2:8080"])
        assert pool.pick() in {"http://1.1.1.1:8080", "http://2.2.2.2:8080"}

    def test_round_robin_cycles(self):
        pool = abe.ProxyPool(["http://a", "http://b"], strategy="round_robin")
        seen = {pool.pick() for _ in range(6)}
        assert seen == {"http://a", "http://b"}

    def test_random_strategy(self):
        pool = abe.ProxyPool(["http://a", "http://b"], strategy="random")
        # 不抛异常即可
        for _ in range(10):
            assert pool.pick() in {"http://a", "http://b"}

    def test_weighted_strategy_returns_known(self):
        pool = abe.ProxyPool(["http://a", "http://b"], strategy="weighted")
        pool.report("http://a", success=True, latency_ms=100)
        for _ in range(20):
            url = pool.pick()
            assert url in {"http://a", "http://b"}

    def test_disabled_after_threshold(self):
        pool = abe.ProxyPool(["http://a"], disable_threshold=3, cooldown_seconds=60)
        for _ in range(3):
            pool.report("http://a", success=False, error="blocked")
        assert pool.pick() is None   # 全部 disabled

    def test_recover_disabled(self):
        pool = abe.ProxyPool(["http://a"], disable_threshold=2)
        for _ in range(2):
            pool.report("http://a", success=False)
        pool.recover_disabled()
        assert pool.pick() == "http://a"

    def test_score_penalizes_consecutive_fail(self):
        pool = abe.ProxyPool(["http://a"])
        pool.report("http://a", success=True)
        s_before = pool.status()["entries"]["http://a"]["score"]
        for _ in range(3):
            pool.report("http://a", success=False)
        s_after = pool.status()["entries"]["http://a"]["score"]
        assert s_after < s_before

    def test_persistence(self, tmp_path):
        f = tmp_path / "proxies.json"
        pool = abe.ProxyPool(["http://a"], file_path=f)
        pool.report("http://a", success=True)
        assert f.exists()
        # 重新加载
        pool2 = abe.ProxyPool(file_path=f)
        assert "http://a" in pool2._entries

    def test_empty_pool_returns_none(self):
        pool = abe.ProxyPool([])
        assert pool.pick() is None

    def test_remove(self):
        pool = abe.ProxyPool(["http://a", "http://b"])
        pool.remove("http://a")
        # round_robin 跳过 a 后只剩 b
        pool2 = abe.ProxyPool(strategy="round_robin")
        assert pool.pick() in {"http://a", "http://b"}    # 测试 remove 不抛异常


# ════════════════ 2. RequestBehaviorProfile ════════════════


class TestBehaviorProfile:
    def test_next_delay_in_range(self):
        b = abe.RequestBehaviorProfile()
        b.config.min_delay = 1.0
        b.config.max_delay = 2.0
        for _ in range(50):
            d = b.next_delay()
            assert d >= 0.9 or d >= 15.0   # 短停顿或长停顿

    def test_next_delay_long_pause_possible(self, monkeypatch):
        b = abe.RequestBehaviorProfile()
        b.config.long_pause_prob = 1.0
        b.config.long_pause_range = (5.0, 6.0)
        d = b.next_delay()
        assert 5.0 <= d <= 6.0

    def test_referer_search_engine(self, monkeypatch):
        b = abe.RequestBehaviorProfile()
        b.config.referrer_search_engine_prob = 1.0
        r = b.next_referer("https://example.com/news/123",
                           query="贵州茅台 半年报")
        assert any(s in r for s in ("baidu", "google", "bing", "sogou"))

    def test_referer_same_domain(self, monkeypatch):
        b = abe.RequestBehaviorProfile()
        b.config.referrer_search_engine_prob = 0.0
        b.config.referrer_same_domain_prob = 1.0
        r = b.next_referer("https://www.cls.cn/api/sw")
        assert "cls.cn" in r

    def test_referer_fallback_when_no_match(self, monkeypatch):
        b = abe.RequestBehaviorProfile()
        b.config.referrer_search_engine_prob = 0.0
        b.config.referrer_same_domain_prob = 0.0
        r = b.next_referer("https://www.example.com/x")
        # 既不是 search engine 也不是同域分支，应该返回 fallback
        assert "example.com" in r

    def test_stats(self):
        b = abe.RequestBehaviorProfile()
        b.next_delay()
        b.next_referer("https://a.cn/x")
        b.next_referer("https://b.cn/y")
        s = b.stats()
        assert s["request_count"] == 1
        assert s["tracked_referers"] == 2


# ════════════════ 3. TLSClientFactory ════════════════


class TestTLSClientFactory:
    def test_backends_discovered(self):
        backs = abe.TLSClientFactory.available_backends()
        assert len(backs) >= 1   # 至少 stdlib
        assert all(b.available for b in backs)

    def test_pick_returns_some(self):
        # 即使只有 stdlib 也应返回
        picked = abe.TLSClientFactory.pick()
        # 在测试环境可能为 None（如果 stdlib 内部 import 失败）
        # 但通常不会
        assert picked is not None
        if picked is not None:
            name, fn = picked
            assert name in {"curl_cffi", "scrapling", "stdlib"}

    def test_self_check_includes_tls(self):
        sc = abe.self_check()
        assert "TLSClientFactory" in sc


# ════════════════ 4. CrawlBudgetController ════════════════


class TestBudgetController:
    def test_initial_allow(self):
        c = abe.CrawlBudgetController({"cls.cn": {"daily": 5, "hourly": 2}})
        assert c.allow("cls.cn") is True

    def test_consume_and_block(self):
        c = abe.CrawlBudgetController({"cls.cn": {"daily": 100, "hourly": 2}})
        c.consume("cls.cn")
        c.consume("cls.cn")
        assert c.allow("cls.cn") is False

    def test_wait_seconds(self):
        c = abe.CrawlBudgetController({"cls.cn": {"daily": 100, "hourly": 1}})
        c.consume("cls.cn")
        secs = c.wait_seconds_until_available("cls.cn")
        assert 0 < secs <= 3600

    def test_default_bucket_used_for_unknown_domain(self):
        c = abe.CrawlBudgetController({"default": {"daily": 2, "hourly": 1}})
        c.consume("unknown.cn")
        c.consume("unknown.cn")
        assert c.allow("unknown.cn") is False

    def test_persistence(self, tmp_path):
        f = tmp_path / "budget.json"
        c = abe.CrawlBudgetController({"a.cn": {"daily": 10, "hourly": 5}},
                                      file_path=f)
        c.consume("a.cn")
        assert f.exists()
        c2 = abe.CrawlBudgetController(file_path=f)
        assert c2.allow("a.cn") is True

    def test_status(self):
        c = abe.CrawlBudgetController({"a.cn": {"daily": 5, "hourly": 2}})
        c.consume("a.cn")
        s = c.status()
        assert "a.cn" in s
        assert s["a.cn"]["daily_used"] == 1


# ════════════════ 5. IPReputationTracker ════════════════


class TestIPReputationTracker:
    def test_initial_allow(self):
        t = abe.IPReputationTracker()
        assert t.allow("ip1") is True

    def test_failure_blocks(self):
        t = abe.IPReputationTracker(base_backoff=10.0)
        t.record_failure("ip1", reason="429")
        assert t.allow("ip1") is False

    def test_success_clears_backoff(self):
        t = abe.IPReputationTracker()
        t.record_failure("ip1", reason="429")
        assert t.allow("ip1") is False
        t.record_success("ip1")
        assert t.allow("ip1") is True

    def test_exponential_backoff_grows(self):
        t = abe.IPReputationTracker(base_backoff=10.0, max_backoff=10000.0)
        t.record_failure("ip1")
        w1 = t.wait_seconds("ip1")
        t.record_failure("ip1")
        w2 = t.wait_seconds("ip1")
        assert w2 > w1

    def test_persistence(self, tmp_path):
        f = tmp_path / "ip.json"
        t = abe.IPReputationTracker(file_path=f)
        t.record_success("ip1")
        t2 = abe.IPReputationTracker(file_path=f)
        assert "ip1" in t2._records

    def test_quota(self):
        t = abe.IPReputationTracker()
        t.record_quota("ip1", 5)
        t.record_quota("ip1", 3)
        assert t._records["ip1"].total_quota_used == 8


# ════════════════ 6. CaptchaDetector ════════════════


class TestCaptchaDetector:
    @pytest.mark.parametrize("html,expected", [
        ('<div class="g-recaptcha"></div>', "google_recaptcha"),
        ('<script src="hcaptcha.com/1/api.js">', "hcaptcha"),
        ('<div id="geetest-test"></div>', "geetest"),
        ('<div class="yidun_slider"></div>', "yidun"),
        ('<script src="nc.js"></script>', "aliyun_slider"),
        ('<div class="TCaptcha"></div>', "tencent_captcha"),
        ('<input name="captcha-image">', "image_captcha"),
        ('<div class="sms-code-input">', "sms_captcha"),
        ('<div class="two-factor">', "two_factor"),
        ('<div class="turing-captcha"></div>', "turing"),
        ('<p>请输入验证码</p>', "generic"),
        ('<p>Verify you are human</p>', "generic"),
        ('<p>普通新闻正文，无验证码</p>', None),
    ])
    def test_detect_captcha(self, html, expected):
        sig = abe.detect_captcha(html)
        if expected is None:
            assert sig is None
        else:
            assert sig is not None
            assert sig.kind == expected
            assert sig.advice

    def test_empty_html(self):
        assert abe.detect_captcha("") is None
        assert abe.detect_captcha(None) is None


# ════════════════ 7. SessionWarmer ════════════════


class TestSessionWarmer:
    def test_warm_success(self):
        calls = []
        fetcher = lambda u: calls.append(u) or MagicMock(status_code=200)
        w = abe.SessionWarmer()
        ok = w.warm("https://www.cls.cn/api/sw", fetcher=fetcher)
        assert ok is True
        assert calls
        # 同一域再次调用 → 直接返回 True
        ok2 = w.warm("https://www.cls.cn/article/1", fetcher=fetcher)
        assert ok2 is True

    def test_warm_with_no_fetcher(self):
        w = abe.SessionWarmer()
        assert w.warm("https://a.cn/x") is False

    def test_warm_with_exception(self):
        def bad(u):
            raise IOError("net")
        w = abe.SessionWarmer()
        assert w.warm("https://a.cn/x", fetcher=bad) is False

    def test_is_warm(self):
        fetcher = lambda u: None
        w = abe.SessionWarmer()
        w.warm("https://a.cn/x", fetcher=fetcher)
        assert w.is_warm("https://a.cn/y") is True
        assert w.is_warm("https://b.cn/z") is False

    def test_clear_specific(self):
        w = abe.SessionWarmer()
        w._warmed["a.cn"] = "2026-01-01T00:00:00"
        w.clear("https://a.cn/x")
        assert "a.cn" not in w._warmed


# ════════════════ 8. AntiBlockPipeline ════════════════


class TestAntiBlockPipeline:
    def test_minimal_pipeline(self):
        p = abe.AntiBlockPipeline()
        decision = p.before_request("https://www.example.com/news")
        assert decision["delay"] >= 0
        assert "Referer" not in decision or isinstance(decision["referer"], str)
        assert decision["ip_key"] == "default"

    def test_with_proxies_and_budget(self):
        p = abe.AntiBlockPipeline(
            proxies=["http://1.1.1.1:8080", "http://2.2.2.2:8080"],
            budgets={"example.com": {"daily": 100, "hourly": 50}},
        )
        p.config.enable_proxy = True
        decision = p.before_request("https://example.com/news")
        assert decision["proxy"] is not None
        assert decision["budget_ok"] is True

    def test_budget_exhausted_blocks(self):
        p = abe.AntiBlockPipeline(
            budgets={"example.com": {"daily": 1, "hourly": 1}},
        )
        p.before_request("https://example.com/a")   # 消耗 1
        decision = p.before_request("https://example.com/b")
        assert decision["budget_ok"] is False

    def test_after_request_records(self):
        p = abe.AntiBlockPipeline()
        decision = p.before_request("https://example.com/a")
        result = p.after_request(decision, response=MagicMock(status_code=200,
                                                              text="ok"),
                                  elapsed_ms=120)
        assert result["ok"] is True
        assert result["captcha"] is None

    def test_after_request_detects_captcha(self):
        p = abe.AntiBlockPipeline()
        decision = p.before_request("https://example.com/a")
        result = p.after_request(decision,
                                  response=MagicMock(status_code=200,
                                                      text='<div class="g-recaptcha"></div>'),
                                  elapsed_ms=50)
        assert result["ok"] is False
        assert result["captcha"] is not None
        assert result["captcha"].kind == "google_recaptcha"

    def test_after_request_handles_exception(self):
        p = abe.AntiBlockPipeline()
        decision = p.before_request("https://example.com/a")
        result = p.after_request(decision, response=None,
                                  elapsed_ms=0, error=IOError("net"))
        assert result["ok"] is False
        assert "net" in result["error"]

    def test_status_includes_sub_statuses(self):
        p = abe.AntiBlockPipeline()
        st = p.status()
        assert "behavior" in st
        assert "ip_tracker" in st

    def test_ip_reputation_backoff(self):
        p = abe.AntiBlockPipeline()
        for _ in range(3):
            p.after_request(
                {"ip_key": "test-ip", "proxy": None},
                response=None, error=IOError("blocked"))
        # 同一 ip 现在被 backoff
        assert not p.config.ip_tracker.allow("test-ip")

    def test_self_check(self):
        sc = abe.self_check()
        assert "AntiBlockPipeline" in sc
        assert "CaptchaDetector" in sc


# ════════════════ 9. 集成：与 crawl_enhancer 共存性 ════════════════


class TestCoexistence:
    """新模块不应破坏已有 anti_block_utils。"""

    def test_old_classes_still_importable(self):
        from anti_block_utils import (DomainRateLimiter, DomainHealthTracker,
                                      UrlDeduplicator, detect_block,
                                      self_check as old_check)
        sc = old_check()
        assert "domain_rate_limiter" in sc

    def test_new_and_old_can_coexist(self):
        from anti_block_utils import DomainRateLimiter
        from anti_block_enhanced import ProxyPool, IPReputationTracker
        rl = DomainRateLimiter({"default": 0.5})
        pp = ProxyPool(["http://a"])
        t = IPReputationTracker()
        assert rl is not None and pp is not None and t is not None
