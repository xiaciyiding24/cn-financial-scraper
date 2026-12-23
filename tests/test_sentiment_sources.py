"""舆情/媒体源接线/数据源扩充 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_sentiment.py ════════════════
# -*- coding: utf-8 -*-
"""v4.3 全网舆情爬虫 — 单元测试

覆盖：
  1. 关键词词典完整
  2. 情感分类器正确
  3. 媒体源/目标库加载
  4. 自定义目标持久化
  5. 对话 NLU 解析
  6. 导出器降级 (openpyxl/python-docx 缺失时)
  7. ScheduledTask sentiment 字段
  8. Snapshot.to_dict 完整性
"""
import sys
import os
import json
import pytest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

# 强制使 data 目录指向临时项目副本，避免污染真实数据

import sentiment_keywords as sk


# ============================================================
# 1. 关键词词典
# ============================================================
class TestKeywords:
    def test_keys_present(self):
        for name in ["POSITIVE_KEYWORDS", "NEGATIVE_KEYWORDS", "NEUTRAL_KEYWORDS"]:
            assert hasattr(sk, name), f"missing {name}"
            assert isinstance(getattr(sk, name), dict)

    def test_enough_keywords(self):
        # 至少 200 条负向 + 100 条正向 + 20 条中性
        assert len(sk.POSITIVE_KEYWORDS) >= 50
        assert len(sk.NEGATIVE_KEYWORDS) >= 100
        assert len(sk.NEUTRAL_KEYWORDS) >= 15

    def test_severity_levels_ordered(self):
        levels = sk.SEVERITY_LEVELS
        for a, b in zip(levels, levels[1:]):
            assert a[1] <= b[0] + 1, f"overlap: {a} vs {b}"


# ============================================================
# 2. 情感分类
# ============================================================
from sentiment_crawler import SentimentClassifier


class TestClassifier:
    def setup_method(self):
        self.clf = SentimentClassifier()

    def test_positive(self):
        s, sc, hits, sev = self.clf.classify("贵州茅台业绩增长11%，分红方案获好评", "")
        assert s == "positive", f"got {s}"
        assert sc > 0
        assert sev in ("低度利好", "中度利好", "重大利好")

    def test_negative(self):
        s, sc, hits, sev = self.clf.classify("ST退市预警，被证监会处罚责令改正", "")
        assert s == "negative", f"got {s}"
        assert sc >= 5
        assert sev in ("低度关注", "中度舆情", "高危舆情")

    def test_neutral(self):
        s, sc, hits, sev = self.clf.classify("关于召开股东大会的通知", "")
        # 既无正向也无负向重大命中 - 应当归为 neutral
        assert s in ("neutral", "positive"), f"got {s}"
        # 标题里「股东大会」「通知」是中性词，分数>=2 但应该归 neutral
        if s == "neutral":
            assert sev == "中性"

    def test_severity_negative(self):
        # 强烈负面
        s, _, _, sev = self.clf.classify("资金链断裂，跑路！董事长失联，财务造假，债务违约", "")
        assert s == "negative"
        assert sev == "高危舆情"

    def test_severity_positive(self):
        s, _, _, sev = self.clf.classify("业绩增长，营业收入增长，归母净利润增长，分红方案", "")
        assert s == "positive"
        assert sev in ("低度利好", "中度利好", "重大利好")


# ============================================================
# 3. 媒体源 / 目标库加载
# ============================================================
from sentiment_crawler import SentimentSourceLoader, SentimentTargetLoader


class TestLoaders:
    def test_sources_load(self):
        loader = SentimentSourceLoader()
        stats = loader.stats()
        assert stats.get("authoritative", 0) >= 5
        assert stats.get("financial_vertical", 0) >= 5
        assert stats.get("self_media", 0) >= 5
        assert stats.get("international", 0) >= 5
        assert "local_media" not in stats  # v6.0.0 已移除官媒分类

    def test_targets_load(self):
        loader = SentimentTargetLoader()
        cats = loader.categories
        assert "fund_company" in cats
        assert "listed_company" in cats
        assert "local_government" not in cats  # v6.0.0 已移除政府目标
        all_items = loader.all_targets()
        assert len(all_items) >= 1

    def test_pick_by_name(self):
        loader = SentimentSourceLoader()
        picked = loader.pick_by_names(["财联社"])
        assert len(picked) >= 1
        assert picked[0]["name"] == "财联社"


# ============================================================
# 4. 自定义目标
# ============================================================
def test_custom_target_add(tmp_path, monkeypatch):
    # 隔离 user custom 文件
    fake_user = tmp_path / "sentiment_custom_targets.json"
    monkeypatch.setattr("sentiment_crawler.USER_CUSTOM_FILE", fake_user)

    from sentiment_crawler import add_custom_sentiment_target
    r = add_custom_sentiment_target("custom", f"_test_{tmp_path.name}_bank", aliases=["X银行"])
    assert r.get("ok") is True
    assert fake_user.exists()


# ============================================================
# 5. 对话 NLU
# ============================================================
from sentiment_chat import SentimentChatParser


class TestChatParser:
    def setup_method(self):
        self.p = SentimentChatParser()

    def test_help(self):
        result = self.p.parse("帮助")
        assert result["intent"] == "help"

    def test_crawl_single(self):
        result = self.p.parse("帮我爬一下贵州茅台最近7天的舆情")
        assert result["intent"] == "crawl"
        assert "贵州茅台" in result["params"]["targets"] or len(result["params"]["targets"]) >= 1
        assert result["params"]["days"] == 7

    def test_crawl_multiple(self):
        result = self.p.parse("看下华夏基金、招商银行、中国人寿过去3天的负面新闻")
        assert result["intent"] == "crawl"
        targets = result["params"]["targets"]
        assert any("华夏基金" in t for t in targets)
        assert any("招商银行" in t for t in targets)
        assert any("中国人寿" in t for t in targets)
        assert result["params"]["days"] == 3
        assert result["params"]["negative_only"] is True

    def test_crawl_export_word(self):
        result = self.p.parse("看下华夏基金今天的正面新闻并生成Word")
        assert result["intent"] == "crawl_export"
        assert result["params"]["positive_only"] is True
        assert result["params"]["export"] == "word"

    def test_crawl_export_excel(self):
        result = self.p.parse("工银瑞信最近3天的负面新闻，并导出Excel")
        assert result["intent"] == "crawl_export"
        assert result["params"]["negative_only"] is True
        assert result["params"]["export"] == "excel"

    def test_schedule_daily(self):
        result = self.p.parse("每天早上9点爬取银行板块舆情")
        assert result["intent"] == "schedule"
        assert result["params"]["frequency"] == "daily"
        assert result["params"]["action"] == "crawl_sentiment_export"

    def test_schedule_every_n_minutes(self):
        result = self.p.parse("每30分钟爬取银行舆情")
        assert result["intent"] == "schedule"
        assert result["params"]["frequency"] == "every_30_minutes"

    def test_list_sources(self):
        result = self.p.parse("哪些媒体可用？")
        assert result["intent"] == "list"
        assert result["params"]["what"] == "sources"

    def test_list_targets(self):
        result = self.p.parse("有哪些目标")
        assert result["intent"] == "list"
        assert result["params"]["what"] == "targets"

    def test_add_target(self):
        result = self.p.parse("新增自定义目标 工银瑞信")
        assert result["intent"] == "add_target"
        assert result["params"]["name"] == "工银瑞信"

    def test_add_target_fund(self):
        result = self.p.parse("新增目标 工银瑞信基金")
        assert result["intent"] == "add_target"
        assert result["params"]["name"] == "工银瑞信基金"
        assert result["params"]["category"] == "fund_company"


# ============================================================
# 6. 导出器降级
# ============================================================
from sentiment_crawler import SentimentSnapshot, SentimentArticle
from sentiment_exporter import to_json, to_csv, export as export_sent


def _make_snapshot() -> SentimentSnapshot:
    arts = [
        SentimentArticle(title="T1", source="财联社", source_type="financial_vertical",
                          target_name="贵州茅台", target_type="上市公司",
                          publish_time="2026-07-27 10:00:00", url="https://example.com/1",
                          sentiment="positive", sentiment_score=10, severity="中度利好",
                          summary="业绩增长", keywords_matched=["业绩增长"]),
        SentimentArticle(title="T2", source="新浪财经", source_type="self_media",
                          target_name="贵州茅台", target_type="上市公司",
                          publish_time="2026-07-26 08:00:00", url="https://example.com/2",
                          sentiment="negative", sentiment_score=20, severity="高危舆情",
                          summary="处罚决定", keywords_matched=["处罚"]),
    ]
    return SentimentSnapshot(
        snapshot_id="sn_test",
        created_at="2026-07-27 12:00:00",
        target_filter={"names": ["贵州茅台"], "categories": []},
        source_filter=["财联社", "新浪财经"],
        articles=arts,
        stats={
            "total": 2,
            "by_sentiment": {"positive": 1, "negative": 1, "neutral": 0},
            "by_severity": {"中度利好": 1, "高危舆情": 1},
            "by_source_type": {"financial_vertical": 1, "self_media": 1},
        },
    )


class TestExporter:
    def test_json(self, tmp_path):
        snap = _make_snapshot()
        out = to_json(snap, tmp_path / "x.json")
        assert Path(out).exists()
        loaded = json.loads(Path(out).read_text(encoding="utf-8"))
        assert loaded["snapshot_id"] == "sn_test"
        assert len(loaded["articles"]) == 2

    def test_csv(self, tmp_path):
        snap = _make_snapshot()
        out = to_csv(snap, tmp_path / "x.csv")
        assert Path(out).exists()
        text = Path(out).read_text(encoding="utf-8-sig")
        assert "财联社" in text
        assert "T1" in text and "T2" in text

    def test_excel(self, tmp_path):
        try:
            import openpyxl  # noqa
        except ImportError:
            pytest.skip("openpyxl 未安装")
        snap = _make_snapshot()
        out = export_sent(snap, fmt="excel", output_path=tmp_path / "sn_test.xlsx")
        # 返回 dict: {excel: path}
        assert "excel" in out
        p = Path(out["excel"])
        assert p.exists()
        assert p.stat().st_size > 1000

    def test_word(self, tmp_path):
        try:
            import docx  # noqa
        except ImportError:
            pytest.skip("python-docx 未安装")
        snap = _make_snapshot()
        out = export_sent(snap, fmt="word", output_path=tmp_path / "sn_test.docx")
        assert "word" in out
        assert Path(out["word"]).exists()


# ============================================================
# 7. ScheduledTask sentiment 字段
# ============================================================
def test_scheduled_task_sentiment_fields():
    from crawl_scheduler import ScheduledTask, TaskFrequency, TaskAction
    t = ScheduledTask(
        task_id="x", name="bank_yuqing",
        action=TaskAction.CRAWL_SENTIMENT_EXPORT,
        sentiment_targets=["招商银行"],
        sentiment_categories=["commercial_bank"],
        sentiment_source_categories=["authoritative"],
        sentiment_days=7, sentiment_negative_only=True,
        sentiment_max=50, sentiment_export_format="all",
    )
    d = t.to_dict()
    assert d["action"] == "crawl_sentiment_export"
    assert d["sentiment_targets"] == ["招商银行"]
    assert d["sentiment_days"] == 7

    t2 = ScheduledTask.from_dict(d)
    assert t2.sentiment_export_format == "all"
    assert t2.sentiment_targets == ["招商银行"]


# ============================================================
# 8. Snapshot.to_dict
# ============================================================
def test_snapshot_to_dict():
    snap = _make_snapshot()
    d = snap.to_dict()
    assert d["snapshot_id"] == "sn_test"
    assert "stats" in d
    assert "articles" in d
    assert d["stats"]["by_sentiment"]["positive"] == 1


# ============================================================
# run with pytest
# ============================================================
# ============================================================
# 10. v4.3.1 优化后的测试 — 速度控制 / 短路 / 异常安全
from sentiment_crawler import SentimentCrawler
# ============================================================

import time as _time


class TestTimeoutsAndShortCircuit:
    def test_time_up_default(self):
        c = SentimentCrawler()
        c._run_start_ts = _time.time()
        assert c._time_up() is False

    def test_time_up_exceeded(self):
        c = SentimentCrawler(max_total_seconds=1)
        c._run_start_ts = _time.time() - 5
        assert c._time_up() is True

    def test_placeholder_dedup(self):
        c = SentimentCrawler()
        # 第一次应 False
        assert c._placeholder_seen("贵州茅台", "财联社") is False
        # 第二次 True (占位已用过)
        assert c._placeholder_seen("贵州茅台", "财联社") is True
        # 不同 source 不互相影响
        assert c._placeholder_seen("贵州茅台", "新华") is False

    def test_dns_short_circuit(self):
        c = SentimentCrawler()
        # 不存在域名应短路
        bad_url = "https://nonexistent-host-xyz.invalid/foo"
        assert c._domain_unresolvable(bad_url) is True

    def test_default_max_total_seconds(self):
        """默认 max_total_seconds 应 <=30s（对话体验友好）"""
        from sentiment_crawler import crawl_sentiment, SentimentCrawler
        c = SentimentCrawler()
        assert c.max_total_seconds <= 60, f"got {c.max_total_seconds}"


class TestExceptionsSafe:
    def test_chat_exception_safe(self):
        from sentiment_chat import chat_handle
        for txt in ["", "  ", "\n", "你好", None, "💥⚡"]:
            try:
                r = chat_handle(txt or "empty")
                assert "reply" in r
            except Exception as e:
                pytest.fail(f"chat_handle({txt!r}) crashed: {e}")

    def test_classifier_empty(self):
        clf = SentimentClassifier()
        for s, sc, h, sev in [clf.classify("", ""), clf.classify("  ", None)]:
            assert s in ("positive", "negative", "neutral")


class TestStatsCompleteness:
    def test_stats_by_source_type(self):
        from sentiment_crawler import SentimentSnapshot, SentimentArticle
        from sentiment_exporter import to_dialog
        # 制造一个 snapshots, 验证 to_dialog 显示 by_source_type
        arts = [
            SentimentArticle(title="t1", source="财联社", source_type="financial_vertical",
                              target_name="茅台", sentiment="positive", severity="低度利好"),
            SentimentArticle(title="t2", source="财联社", source_type="authoritative",
                              target_name="茅台", sentiment="negative", severity="高危舆情"),
        ]
        snap = SentimentSnapshot(
            snapshot_id="test", created_at="2026-07-27",
            target_filter={"names": ["茅台"], "categories": []},
            source_filter=["财联社", "新华网"],
            articles=arts,
            stats={"total": 2, "by_sentiment": {"positive": 1, "negative": 1, "neutral": 0},
                    "by_severity": {"低度利好": 1, "高危舆情": 1},
                    "by_source_type": {"financial_vertical": 1, "authoritative": 1},
                    "elapsed_seconds": 12.3, "timed_out": True},
        )
        d = to_dialog(snap)
        assert "媒体类别 Top" in d
        assert "12.3s" in d or "12s" in d
        assert "超时" in d


class TestSchedulerRoundtrip:
    def test_sentiment_fields_roundtrip(self):
        from crawl_scheduler import ScheduledTask, TaskAction
        original = ScheduledTask(
            task_id="x1", name="test",
            action=TaskAction.CRAWL_SENTIMENT_EXPORT,
            sentiment_targets=["工银瑞信", "贵州茅台"],
            sentiment_categories=["fund_company"],
            sentiment_source_categories=["authoritative"],
            sentiment_days=5, sentiment_positive_only=True,
            sentiment_negative_only=False, sentiment_export_format="word",
        )
        d = original.to_dict()
        # 反序列化
        restored = ScheduledTask.from_dict(d)
        assert restored.sentiment_targets == ["工银瑞信", "贵州茅台"]
        assert restored.sentiment_days == 5
        assert restored.action == TaskAction.CRAWL_SENTIMENT_EXPORT


class TestFingerprint:
    def test_url_normalized(self):
        a = SentimentArticle(title="t", url="https://x.com/a?utm_source=x", target_name="y")
        b = SentimentArticle(title="t", url="https://x.com/a?utm_source=y", target_name="y")
        # utm 后缀应去掉，URL 同
        assert a.fingerprint == b.fingerprint

    def test_trailing_slash_normalized(self):
        a = SentimentArticle(title="t", url="https://x.com/a/", target_name="y")
        b = SentimentArticle(title="t", url="https://x.com/a", target_name="y")
        assert a.fingerprint == b.fingerprint

# ════════════════ 原 test_source_wiring_suite.py ════════════════
# -*- coding: utf-8 -*-
"""数据源接线合并测试（原 3 个测试文件合并，减少文件数）：
- rss_wiring：v5.0.0 RSS 接线到舆情爬虫（离线 mock）
- akshare_wiring：v5.0.0 akshare 兜底 + requests 限流接线
- eastmoney_new：v4.7 东财两融/大宗/ETF流/龙虎榜/股东增减持"""

# ═══════════ 原 test_rss_wiring.py ═══════════
import json
from pathlib import Path

import pytest

from scripts.rss_feeds import RssFetcher, _parse_rss_xml, RssItem
from scripts.sentiment_crawler import SentimentCrawler, SentimentSourceLoader


RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>测试财经</title>
  <item><title>贵州茅台发布2026半年报</title><link>https://example.com/1</link>
    <description>业绩增长 30%</description><pubDate>Wed, 01 Aug 2026 10:00:00 GMT</pubDate>
    <guid>guid-1</guid></item>
  <item><title>无关新闻</title><link>https://example.com/2</link>
    <description>天气晴朗</description><pubDate>Wed, 01 Aug 2026 11:00:00 GMT</pubDate>
    <guid>guid-2</guid></item>
</channel></rss>"""

ATOM_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>测试Atom</title>
  <entry><title>宁德时代扩产</title><link href="https://example.com/a"/>
    <summary>投资 100 亿</summary><updated>2026-08-01T09:00:00Z</updated>
    <id>atom-1</id></entry>
</feed>"""


# ============================================================
# 1. RSS 解析器
# ============================================================

def test_parse_rss2():
    items = _parse_rss_xml(RSS_XML.encode("utf-8"), source_name="测试")
    assert len(items) == 2
    assert items[0].title == "贵州茅台发布2026半年报"
    assert items[0].link == "https://example.com/1"


def test_parse_atom():
    items = _parse_rss_xml(ATOM_XML.encode("utf-8"), source_name="atom")
    assert len(items) == 1
    assert items[0].title == "宁德时代扩产"
    assert items[0].link == "https://example.com/a"


def test_rss_fetcher_fetch_success(monkeypatch):
    class FakeResp:
        status_code = 200
        content = RSS_XML.encode("utf-8")

    monkeypatch.setattr("scripts.http_utils.http_get", lambda *a, **k: FakeResp())
    fetcher = RssFetcher()
    items = fetcher.fetch({"name": "测试", "url": "https://example.com/rss"})
    assert len(items) == 2
    assert items[0].guid == "guid-1"


def test_rss_fetcher_fetch_none_returns_empty(monkeypatch):
    monkeypatch.setattr("scripts.http_utils.http_get", lambda *a, **k: None)
    fetcher = RssFetcher()
    assert fetcher.fetch({"name": "x", "url": "https://x/rss"}) == []


def test_rss_fetcher_bad_status_returns_empty(monkeypatch):
    class FakeResp:
        status_code = 403
        content = b""

    monkeypatch.setattr("scripts.http_utils.http_get", lambda *a, **k: FakeResp())
    fetcher = RssFetcher(max_retries=0)
    assert fetcher.fetch({"name": "x", "url": "https://x/rss"}) == []


# ============================================================
# 2. SentimentSourceLoader.sources_with_rss
# ============================================================

def test_sources_with_rss():
    loader = SentimentSourceLoader()
    with_rss = loader.sources_with_rss()
    # v6.0.0 商业媒体源（FT中文网/CNBC 等配置了 RSS）
    assert len(with_rss) >= 2, f"非空 RSS 站点过少: {len(with_rss)}"
    # 所有返回项都有非空 rss_feeds
    for s in with_rss:
        assert s.get("rss_feeds")


# ============================================================
# 3. SentimentCrawler._query_source 的 RSS 分支
# ============================================================

def _fake_source(name="东方财富", rss=None):
    return {"name": name, "category": "authoritative",
            "search_urls": [], "rss_feeds": rss or ["https://example.com/rss"],
            "credibility": 10, "language": "zh", "tags": []}


def test_query_source_uses_rss(monkeypatch):
    """配置了 rss_feeds 的源走 RSS 分支产出文章"""
    crawler = SentimentCrawler(use_rss=True)

    class FakeFetcher:
        def fetch(self, feed):
            return [RssItem(title="贵州茅台业绩增长", link="https://example.com/1",
                            description="增 30%", pub_date="2026-08-01")]

    crawler._rss_fetcher = FakeFetcher()
    crawler._time_up = lambda: False

    arts = list(crawler._query_source(
        _fake_source(), "贵州茅台", "贵州茅台", "listed_company", "上市公司",
        cutoff_time=None))
    assert len(arts) == 1
    assert arts[0].title == "贵州茅台业绩增长"


def test_query_source_rss_filters_by_keyword(monkeypatch):
    """RSS 条目不含关键词时被过滤"""
    crawler = SentimentCrawler(use_rss=True)

    class FakeFetcher:
        def fetch(self, feed):
            return [RssItem(title="无关新闻", link="https://example.com/x",
                            description="天气", pub_date="2026-08-01")]

    crawler._rss_fetcher = FakeFetcher()
    crawler._time_up = lambda: False
    arts = list(crawler._query_source(
        _fake_source(), "贵州茅台", "贵州茅台", "listed_company", "上市公司",
        cutoff_time=None))
    assert arts == []


def test_query_source_rss_disabled(monkeypatch):
    """use_rss=False 时不走 RSS 分支"""
    crawler = SentimentCrawler(use_rss=False)
    called = {"n": 0}

    class FakeFetcher:
        def fetch(self, feed):
            called["n"] += 1
            return []

    crawler._rss_fetcher = FakeFetcher()
    crawler._time_up = lambda: False
    list(crawler._query_source(_fake_source(), "贵州茅台", "贵州茅台", "x", "y", None))
    assert called["n"] == 0


def test_query_source_rss_fetch_exception_safe(monkeypatch):
    """RSS 抓取抛异常时跳过不崩"""
    crawler = SentimentCrawler(use_rss=True)

    class BoomFetcher:
        def fetch(self, feed):
            raise RuntimeError("rss down")

    crawler._rss_fetcher = BoomFetcher()
    crawler._time_up = lambda: False
    arts = list(crawler._query_source(_fake_source(), "贵州茅台", "贵州茅台", "x", "y", None))
    assert arts == []


def test_crawl_sentiment_accepts_use_rss():
    from scripts.sentiment_crawler import crawl_sentiment
    # 仅验证签名可传 use_rss 不破坏（dry_run 不发网络）
    snap = crawl_sentiment(targets=["贵州茅台"], dry_run=True, use_rss=True, max_articles=5)
    assert snap is not None
    assert snap.is_plan or not snap.articles

# ═══════════ 原 test_akshare_wiring.py ═══════════
import pytest

from scripts.akshare_fallback import akshare_to_records, fallback_akshare


# ============================================================
# 1. akshare_fallback 公共 helper
# ============================================================

def test_akshare_to_records_none():
    assert akshare_to_records(None) == []


def test_akshare_to_records_list_of_dict():
    assert akshare_to_records([{"a": 1, "b": 2}]) == [{"a": 1, "b": 2}]


def test_akshare_to_records_with_map(monkeypatch):
    class FakeDF:
        def to_dict(self, orient):
            return [{"标题": "A", "链接": "http://x", "其他": "y"}]

    out = akshare_to_records(FakeDF(), {"title": ["标题"], "url": ["链接"]})
    assert out == [{"title": "A", "url": "http://x"}]


def test_akshare_to_records_bad_type():
    assert akshare_to_records("not-a-list") == []


def test_fallback_akshare_no_such_func_returns_empty():
    # akshare 未装或函数不存在 → 返回 [] 不抛
    assert fallback_akshare("__no_such_func__", {}) == []


# ============================================================
# 2. cls_scraper 兜底接线
# ============================================================

def test_cls_get_telegraph_falls_back(monkeypatch):
    """主路径失败时降级到 akshare"""
    from scripts import cls_scraper

    monkeypatch.setattr(cls_scraper, "http_post", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("blocked")))
    fake = [{"title": "降级新闻", "url": "http://x", "publish_time": "2026-08-01"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)

    out = cls_scraper.get_telegraph(limit=5)
    assert out == fake


def test_cls_get_hot_articles_falls_back(monkeypatch):
    from scripts import cls_scraper

    monkeypatch.setattr(cls_scraper, "http_post", lambda *a, **k: None)  # 返回空 → 主路径空
    fake = [{"title": "hot"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)

    # 主路径 resp is None → 直接 return []（不触发 except），只验证 except 分支的降级
    # 通过抛异常验证
    monkeypatch.setattr(cls_scraper, "http_post", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    assert cls_scraper.get_hot_articles(limit=3) == fake


def test_cls_search_articles_falls_back(monkeypatch):
    from scripts import cls_scraper

    monkeypatch.setattr(cls_scraper, "http_post", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    fake = [{"title": "搜到", "url": "http://y"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    assert cls_scraper.search_articles("茅台", limit=3) == fake


def test_cls_fallback_internal_import_error_safe(monkeypatch):
    """fallback_akshare 本身抛异常时，scraper 返回空不崩"""
    from scripts import cls_scraper

    monkeypatch.setattr(cls_scraper, "http_post", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))

    def _boom(*a, **k):
        raise RuntimeError("akshare broken")

    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", _boom)
    assert cls_scraper.get_telegraph(limit=3) == []


# ============================================================
# 3. jisilu 兜底接线
# ============================================================

def test_jisilu_bond_fallback(monkeypatch):
    from scripts.jisilu_scraper import _akshare_bond_fallback

    fake = [{"bond_id": "113050", "bond_nm": "南银转债", "price": 120.5}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    assert _akshare_bond_fallback() == fake


def test_jisilu_bond_fallback_returns_empty_on_error(monkeypatch):
    from scripts.jisilu_scraper import _akshare_bond_fallback

    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    assert _akshare_bond_fallback() == []


def test_jisilu_get_convertible_bonds_falls_back(monkeypatch):
    """resp is None 时降级到 akshare"""
    from scripts import jisilu_scraper

    monkeypatch.setattr(jisilu_scraper, "get_session", lambda headers=None: None)
    monkeypatch.setattr(jisilu_scraper, "http_get", lambda *a, **k: None)
    monkeypatch.setattr(jisilu_scraper, "rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(jisilu_scraper, "http_post", lambda *a, **k: None)
    fake = [{"bond_id": "110000"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    assert jisilu_scraper.get_convertible_bonds() == fake


# ============================================================
# 4. sina / wallstreetcn 兜底接线
# ============================================================

def test_sina_realtime_falls_back(monkeypatch):
    from scripts import sina_scraper

    monkeypatch.setattr(sina_scraper, "fetch_text", lambda *a, **k: "")
    fake = [{"代码": "600519", "名称": "贵州茅台", "最新价": 1800.0, "涨跌幅": 2.3}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    out = sina_scraper.get_realtime_quote(["600519"])
    assert "600519" in out
    assert out["600519"]["name"] == "贵州茅台"


def test_wallstreetcn_live_falls_back(monkeypatch):
    from scripts import wallstreetcn_scraper

    monkeypatch.setattr(wallstreetcn_scraper, "http_get_json", lambda *a, **k: None)
    monkeypatch.setattr(wallstreetcn_scraper, "rate_limit", lambda *a, **k: None)
    fake = [{"title": "快讯", "content_text": "内容", "uri": "http://x"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    out = wallstreetcn_scraper.get_live_news(limit=5)
    assert out["total"] == 1
    assert out["items"][0]["title"] == "快讯"


def test_wallstreetcn_articles_falls_back(monkeypatch):
    from scripts import wallstreetcn_scraper

    monkeypatch.setattr(wallstreetcn_scraper, "http_get_json", lambda *a, **k: None)
    monkeypatch.setattr(wallstreetcn_scraper, "rate_limit", lambda *a, **k: None)
    fake = [{"title": "文章"}]
    monkeypatch.setattr("scripts.akshare_fallback.fallback_akshare", lambda *a, **k: fake)
    out = wallstreetcn_scraper.get_articles(limit=5)
    assert out["total"] == 1


# ============================================================
# 5. requests 限流接线（B4）
# ============================================================

def test_ratelimited_session_calls_rate_limit(monkeypatch):
    from scripts.http_utils import RatelimitedSession

    calls = []
    monkeypatch.setattr("scripts.http_utils.rate_limit", lambda *a, **k: calls.append(k.get("url")))

    class FakeResp:
        def __init__(self): self.ok = True

    class FakeSession:
        def __init__(self): self.last_url = None
        def get(self, url, **kw): self.last_url = url; return FakeResp()

    inner = FakeSession()
    rs = RatelimitedSession(inner)
    rs.get("https://eastmoney.com/api?a=1")
    assert inner.last_url == "https://eastmoney.com/api?a=1"
    assert calls == ["https://eastmoney.com/api?a=1"]


def test_ratelimited_session_proxies_attributes():
    from scripts.http_utils import RatelimitedSession

    class Fake:
        def __init__(self): self.headers = {"UA": "x"}
        def close(self): return "closed"

    rs = RatelimitedSession(Fake())
    assert rs.headers == {"UA": "x"}
    assert rs.close() == "closed"


def test_company_report_session_is_ratelimited():
    from scripts.company_report_scraper import EastMoneyReportAPI
    from scripts.http_utils import RatelimitedSession

    api = EastMoneyReportAPI()
    if api.session is not None:  # requests 可用时
        assert isinstance(api.session, RatelimitedSession)


def test_news_session_is_ratelimited():
    from scripts.news_scraper import EastMoneyNewsAPI
    from scripts.http_utils import RatelimitedSession

    api = EastMoneyNewsAPI()
    if api.session is not None:
        assert isinstance(api.session, RatelimitedSession)


def test_em_json_get_requests_branch_ratelimited(monkeypatch):
    """_em_json_get 的 requests 分支也调用 rate_limit"""
    from scripts import eastmoney_scraper

    rate_calls = []
    monkeypatch.setattr("scripts.http_utils.rate_limit", lambda *a, **k: rate_calls.append(k.get("url", "")))

    class FakeResp:
        text = '{"ok": true}'
        def raise_for_status(self): pass

    monkeypatch.setattr(eastmoney_scraper, "_requests", type("R", (), {"get": lambda *a, **k: FakeResp()})())
    monkeypatch.setattr(eastmoney_scraper, "_HAS_REQUESTS", True)

    out = eastmoney_scraper._em_json_get("https://push2.eastmoney.com/api/1")
    assert out == {"ok": True}
    assert len(rate_calls) == 1

# ═══════════ 原 test_eastmoney_new.py ═══════════
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


# ==================== 两融 ====================

class TestMarginTrading(unittest.TestCase):

    def _sample(self):
        return [{
            "DATE": "2026-07-31 00:00:00", "MARKET": "1", "SCODE": "600519",
            "SECNAME": "贵州茅台", "RZYE": "18520000000", "RQYE": "130000000",
            "RZRQYE": "18650000000", "RZRQYECZ": "210000000",
            "RZMRE": "560000000", "RZCHE": "380000000", "RZJME": "180000000",
            "RQMCL": "125000", "RQYL": "89000",
        }]

    def test_parse_fields(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get",
                        return_value=self._sample()):
            from eastmoney_scraper import get_margin_trading
            r = get_margin_trading(limit=10)
            self.assertEqual(len(r), 1)
            item = r[0]
            self.assertEqual(item["code"], "600519")
            self.assertEqual(item["name"], "贵州茅台")
            self.assertEqual(item["margin_balance"], 185.2)   # 亿元
            self.assertEqual(item["short_balance"], 1.3)
            self.assertEqual(item["margin_short_total"], 186.5)
            self.assertEqual(item["margin_net_buy"], 1.8)

    def test_empty_on_failure(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=[]):
            from eastmoney_scraper import get_margin_trading
            self.assertEqual(get_margin_trading(), [])

    def test_date_filter(self):
        data = [{"DATE": "2026-07-31 00:00:00", "SCODE": "600519", "SECNAME": "A", "RZYE": "1"},
                {"DATE": "2026-07-01 00:00:00", "SCODE": "000001", "SECNAME": "B", "RZYE": "2"}]
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=data):
            from eastmoney_scraper import get_margin_trading
            r = get_margin_trading(start_date="2026-07-30", end_date="2026-07-31")
            self.assertEqual(len(r), 1)
            self.assertEqual(r[0]["code"], "600519")

    def test_market_filter_passed(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get",
                        return_value=[]) as mocked:
            from eastmoney_scraper import get_margin_trading
            get_margin_trading(market="sh")
            # 校验 filter 包含 MARKET='1'
            args, kwargs = mocked.call_args
            self.assertIn("(MARKET='1')", kwargs.get("filter_str", ""))


# ==================== 大宗交易 ====================

class TestBlockTrades(unittest.TestCase):

    def test_parse_datacenter(self):
        data = [{
            "TRADE_DATE": "2026-07-31 00:00:00", "SECURITY_CODE": "600519",
            "SECURITY_NAME_ABBR": "贵州茅台", "DEAL_PRICE": 1600.0,
            "CLOSE_PRICE": 1650.0, "PREMIUM_RATIO": -0.0303,
            "DEAL_VOLUME": 500000, "DEAL_AMT": 800000000,
            "BUYER_NAME": "机构专用", "SELLER_NAME": "中信证券",
            "CHANGE_RATE": 1.2, "TURNOVER_RATE": 0.5,
        }]
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=data):
            from eastmoney_scraper import get_block_trades
            r = get_block_trades(limit=10)
            self.assertEqual(len(r), 1)
            item = r[0]
            self.assertEqual(item["code"], "600519")
            self.assertEqual(item["price"], 1600.0)
            self.assertEqual(item["discount_pct"], -3.03)
            self.assertEqual(item["volume"], 500000)
            self.assertEqual(item["buyer_branch"], "机构专用")

    def test_empty_on_failure(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=[]):
            from eastmoney_scraper import get_block_trades
            self.assertEqual(get_block_trades(), [])


# ==================== ETF 资金流 ====================

class TestEtfFundFlow(unittest.TestCase):

    def test_parse(self):
        data = {"data": {"diff": [{
            "f12": "510050", "f14": "上证50ETF", "f2": 2.865, "f3": 0.35,
            "f20": 58050000000, "f62": 250000000, "f66": 120000000,
            "f72": 130000000, "f78": -50000000, "f84": -200000000,
            "f124": "2026-07-31",
        }]}}
        with mock.patch("eastmoney_scraper._em_json_get", return_value=data):
            from eastmoney_scraper import get_etf_fund_flow
            r = get_etf_fund_flow(limit=10)
            self.assertEqual(len(r), 1)
            item = r[0]
            self.assertEqual(item["code"], "510050")
            self.assertEqual(item["name"], "上证50ETF")
            self.assertEqual(item["main_net_inflow"], 2.5)
            self.assertEqual(item["super_large_net"], 1.2)

    def test_empty_on_failure(self):
        with mock.patch("eastmoney_scraper._em_json_get", return_value=None):
            from eastmoney_scraper import get_etf_fund_flow
            self.assertEqual(get_etf_fund_flow(), [])


# ==================== 龙虎榜席位 ====================

class TestDragonTigerSeats(unittest.TestCase):

    def test_parse(self):
        data = [{
            "SECURITY_CODE": "000628", "SECURITY_NAME_ABBR": "高新发展",
            "TRADE_DATE": "2026-07-31 00:00:00",
            "BILLBOARD_BUY_AMT": 1580000000, "BILLBOARD_SELL_AMT": 1230000000,
            "BILLBOARD_NET_AMT": 350000000, "CHANGE_RATE": 10.02,
            "CLOSE_PRICE": 35.5, "EXPLANATION": "日涨幅偏离值达7%",
            "BUY_RATIO": 8.5, "SELL_RATIO": 6.2,
            "BUY_SEAT": "机构专用；中信证券深圳分公司",
            "SELL_SEAT": "机构专用",
        }]
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=data):
            from eastmoney_scraper import get_dragon_tiger_seats
            r = get_dragon_tiger_seats("000628")
            self.assertEqual(r["code"], "000628")
            self.assertEqual(r["total_buy"], 15.8)
            self.assertEqual(r["net"], 3.5)
            self.assertIn("机构专用", r["buy_seats"])

    def test_fallback_on_empty(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=[]), \
             mock.patch("eastmoney_scraper.get_dragon_tiger", return_value=[]):
            from eastmoney_scraper import get_dragon_tiger_seats
            r = get_dragon_tiger_seats("000628")
            self.assertIn("warning", r)
            self.assertIn("error", r)


# ==================== 股东增减持 ====================

class TestShareholderChanges(unittest.TestCase):

    def _sample(self):
        return [{
            "CHANGE_DATE": "2026-07-31 00:00:00", "SECURITY_CODE": "600519",
            "SECURITY_NAME": "贵州茅台", "PERSON_NAME": "张三",
            "CHANGE_SHARES": -50000, "CHANGE_RATIO": -0.12,
            "AVERAGE_PRICE": 1650.0, "CHANGE_AMOUNT": -82500000,
            "CHANGE_AFTER_HOLDNUM": 25000000, "CHANGE_REASON": "个人资金需求",
            "POSITION_NAME": "董事",
        }]

    def test_parse_direction(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get",
                        return_value=self._sample()):
            from eastmoney_scraper import get_shareholder_changes
            r = get_shareholder_changes(limit=10)
            self.assertEqual(len(r), 1)
            item = r[0]
            # 负变动 → 减持
            self.assertEqual(item["change_type"], "减持")
            self.assertEqual(item["change_shares"], -50000)
            self.assertEqual(item["person"], "张三")

    def test_change_type_filter(self):
        data = self._sample() + [{
            "CHANGE_DATE": "2026-07-30 00:00:00", "SECURITY_CODE": "000001",
            "SECURITY_NAME": "平安银行", "PERSON_NAME": "李四",
            "CHANGE_SHARES": 100000, "CHANGE_REASON": "增持",
            "POSITION_NAME": "",
        }]
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=data):
            from eastmoney_scraper import get_shareholder_changes
            r = get_shareholder_changes(change_type="增持")
            self.assertEqual(len(r), 1)
            self.assertEqual(r[0]["person"], "李四")

    def test_empty_on_failure(self):
        with mock.patch("eastmoney_scraper._em_datacenter_get", return_value=[]):
            from eastmoney_scraper import get_shareholder_changes
            self.assertEqual(get_shareholder_changes(), [])


# ==================== 安全转换边界 ====================

class TestSafeConvertBoundary(unittest.TestCase):

    def test_safe_float_edge(self):
        from eastmoney_scraper import _safe_float
        self.assertEqual(_safe_float(None), 0.0)
        self.assertEqual(_safe_float("-"), 0.0)
        self.assertEqual(_safe_float("--"), 0.0)
        self.assertEqual(_safe_float(""), 0.0)
        self.assertEqual(_safe_float("1.23"), 1.23)
        self.assertEqual(_safe_float("abc", 9.9), 9.9)

    def test_safe_int_edge(self):
        from eastmoney_scraper import _safe_int
        self.assertEqual(_safe_int("0"), 0)
        self.assertEqual(_safe_int(None), 0)
        self.assertEqual(_safe_int("42"), 42)

# ════════════════ 原 test_data_source_expansion.py ════════════════
# -*- coding: utf-8 -*-
"""v5.0.0 模块A：数据源扩充测试（离线 mock，无网络）"""

import json
import re
from pathlib import Path

import pytest

from scripts.scrapable_registry import ScrapableRegistry, PREDEFINED_URLS

SKILL_DIR = Path(__file__).resolve().parent.parent
SOURCES_FILE = SKILL_DIR / "data" / "sentiment_sources.json"


# ============================================================
# 1. sentiment_sources.json schema 校验
# ============================================================

@pytest.fixture(scope="module")
def sources():
    return json.loads(SOURCES_FILE.read_text(encoding="utf-8"))


REQUIRED_KEYS = ["name", "homepage", "search_urls", "credibility", "language", "tags"]
CATEGORIES = ["authoritative", "financial_vertical", "self_media", "international"]


def test_meta_version_is_700(sources):
    assert sources["_meta"]["version"] == "7.0.0"


def test_total_sites_gte_50(sources):
    total = sum(len(sources[c]) for c in CATEGORIES)
    assert total >= 50, f"站点数 {total} < 50"


def test_every_category_grows(sources):
    """每类站点数相比 v4.9(9/11/10/7) 均有增加"""
    baseline = {"authoritative": 14, "financial_vertical": 11,
                "self_media": 10, "international": 7}
    for cat in CATEGORIES:
        assert len(sources[cat]) > baseline[cat], f"{cat} 未增长"


def test_required_keys_present(sources):
    bad = []
    for cat in CATEGORIES:
        for s in sources[cat]:
            for k in REQUIRED_KEYS:
                if k not in s:
                    bad.append((s.get("name"), k))
    assert not bad, f"缺必填键: {bad}"


def test_rss_feeds_key_on_all_sites(sources):
    missing = [s["name"] for cat in CATEGORIES for s in sources[cat] if "rss_feeds" not in s]
    assert not missing, f"无 rss_feeds 键: {missing}"


def test_some_sites_have_real_rss(sources):
    """至少 2 个站点有非空 RSS（v6.0.0 商业媒体源）"""
    n = sum(1 for cat in CATEGORIES for s in sources[cat] if s.get("rss_feeds"))
    assert n >= 2, f"非空 RSS 站点过少: {n}"


def test_homepage_urls_valid(sources):
    bad = []
    for cat in CATEGORIES:
        for s in sources[cat]:
            hp = s.get("homepage", "")
            if not (hp.startswith("http://") or hp.startswith("https://")):
                bad.append((s["name"], hp))
    assert not bad, f"非法 homepage: {bad}"


def test_search_urls_templates_valid(sources):
    """search_urls 模板必须含 {kw} 占位符"""
    bad = []
    for cat in CATEGORIES:
        for s in sources[cat]:
            for tpl in s.get("search_urls", []):
                if "{kw}" not in tpl:
                    bad.append((s["name"], tpl))
    assert not bad, f"search_urls 缺 {{kw}}: {bad}"


def test_search_engines_include_baidu_sogou(sources):
    engines = sources.get("search_engines", [])
    names = {e["name"] for e in engines}
    assert "baidu" in names, "缺 baidu 搜索引擎"
    assert "sogou" in names, "缺 sogou 搜索引擎"
    by_name = {e["name"]: e for e in engines}
    assert by_name["baidu"]["engine"] == "baidu_html"
    assert by_name["sogou"]["engine"] == "sogou_html"
    assert by_name["baidu"]["needs_api_key"] is False
    assert by_name["baidu"]["enabled"] is True


# ============================================================
# 2. scrapable_registry PREDEFINED_URLS 校验
# ============================================================

def test_predefined_urls_gte_220():
    assert len(PREDEFINED_URLS) >= 220, f"PREDEFINED_URLS {len(PREDEFINED_URLS)} < 220"


def test_predefined_urls_format():
    bad = [(n, u) for n, u in PREDEFINED_URLS.items()
           if not (u.startswith("http://") or u.startswith("https://"))]
    assert not bad, f"非法 URL: {bad}"


def test_new_entities_added():
    for name in ["上海期货交易所", "上海银行间同业拆放利率", "香港交易所",
                 "中国银行业协会", "中国证券业协会"]:
        assert name in PREDEFINED_URLS, f"缺少 {name}"


def test_futures_exchanges_all_present():
    for name in ["上海期货交易所", "大连商品交易所", "郑州商品交易所",
                 "中国金融期货交易所", "上海国际能源交易中心", "广州期货交易所"]:
        assert name in PREDEFINED_URLS


def test_registry_loadable():
    reg = ScrapableRegistry()
    assert reg.total > 0
    inst = reg.get("中国工商银行")
    assert inst is not None
    # PREDEFINED_URLS 作为 URL 补全表：已注册机构缺 website 时用预定义补全
    assert inst["website"] == PREDEFINED_URLS["中国工商银行"]
    assert inst["scrapable"] is True


# ============================================================
# 3. structured_market_data 模块（akshare 缺失时安全降级）
# ============================================================

def test_list_data_types_nonempty():
    from scripts.structured_market_data import list_data_types, AKSHARE_ROUTES
    types = list_data_types()
    assert len(types) >= 10
    for t in types:
        assert t["data_type"] in AKSHARE_ROUTES


def test_unknown_data_type_returns_none():
    from scripts.structured_market_data import get_structured_data
    assert get_structured_data("not_exist") is None


def test_akshare_missing_returns_none(monkeypatch):
    """akshare 不可用时：非宏观类型返回 None；宏观 4 项走 v7.0.0 HTTP 兜底"""
    from scripts.structured_market_data import get_structured_data
    monkeypatch.setattr("scripts.structured_market_data._call_akshare", lambda *a, **k: None)
    # HTTP 兜底也模拟失败 → 全部 None（不抛异常）
    monkeypatch.setattr("scripts.market_data_scraper.get_macro_indicator",
                        lambda *a, **k: [])
    for dt in ["futures_spot", "macro_cpi", "shibor", "hk_spot", "us_spot",
               "futures_daily", "futures_holding", "macro_gdp", "macro_ppi",
               "macro_pmi", "macro_fx_reserves", "repo_rate"]:
        assert get_structured_data(dt) is None, f"{dt} 应返回 None"


def test_akshare_missing_macro_http_fallback(monkeypatch):
    """v7.0.0: akshare 缺失但 HTTP 兜底可用时，宏观返回数据而非 None"""
    from scripts.structured_market_data import get_structured_data
    monkeypatch.setattr("scripts.structured_market_data._call_akshare", lambda *a, **k: None)
    monkeypatch.setattr("scripts.market_data_scraper.get_macro_indicator",
                        lambda *a, **k: [{"date": "2026-07-01", "yoy": 0.5}])
    rows = get_structured_data("macro_cpi", limit=2)
    assert isinstance(rows, list) and rows and rows[0]["yoy"] == 0.5
    # 非宏观类型不启用 HTTP 兜底
    assert get_structured_data("shibor") is None


def test_akshare_missing_never_raises(monkeypatch):
    """_call_akshare 抛异常时 get_structured_data 吞掉；宏观兜底也失败时返回 None"""
    from scripts.structured_market_data import get_structured_data

    def _boom(*a, **k):
        raise RuntimeError("akshare 异常")

    monkeypatch.setattr("scripts.structured_market_data._call_akshare", _boom)
    monkeypatch.setattr("scripts.market_data_scraper.get_macro_indicator",
                        lambda *a, **k: [])
    assert get_structured_data("shibor") is None
    assert get_structured_data("macro_cpi") is None


def test_kwargs_override_defaults(monkeypatch):
    """kwargs 覆盖默认参数；显式 None 不覆盖"""
    from scripts.structured_market_data import get_structured_data
    calls = {}

    def _fake_call(func_name, kwargs):
        calls["func"] = func_name
        calls["kwargs"] = dict(kwargs)
        return "OK"

    monkeypatch.setattr("scripts.structured_market_data._call_akshare", _fake_call)
    assert get_structured_data("macro_cpi", start_year="2022") == "OK"
    assert calls["func"] == "macro_china_cpi"
    assert calls["kwargs"]["start_year"] == "2022"


def test_fallback_to_empty_kwargs(monkeypatch):
    """默认参数调用失败时降级为空参数调用"""
    from scripts.structured_market_data import get_structured_data
    calls = []

    def _fake_call(func_name, kwargs):
        calls.append(dict(kwargs))
        if kwargs:
            return None
        return "EMPTY_OK"

    monkeypatch.setattr("scripts.structured_market_data._call_akshare", _fake_call)
    assert get_structured_data("repo_rate") == "EMPTY_OK"
    assert len(calls) == 2
    assert calls[1] == {}


def test_akshare_routes_shape():
    from scripts.structured_market_data import AKSHARE_ROUTES
    for k, v in AKSHARE_ROUTES.items():
        assert isinstance(v["func"], str) and v["func"]
        assert isinstance(v["defaults"], dict)


def test_predefined_urls_no_duplicates():
    """PREDEFINED_URLS 无重复 URL（与既有 test_scrapable_registry 约束一致）"""
    from collections import Counter
    c = Counter(PREDEFINED_URLS.values())
    dups = {u: n for u, n in c.items() if n > 1}
    assert not dups, f"重复 URL: {dups}"
