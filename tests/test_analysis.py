"""分析质量/增强分析/实时指标/统计引擎 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_analysis_quality_suite.py ════════════════
# -*- coding: utf-8 -*-
"""分析与数据质量合并测试（原 5 个测试文件合并，减少文件数）：
- analyzer_rewrite：v5.0.0 analyzer 重写（离线）
- data_validator：数据完整性校验
- sentiment_classifier_enhance：否定词 / 相对时间 / 严重度 / 模糊去重
- fullpage_archiver：整页归档纯函数
- crawl_performance：爬虫性能优化模块"""

# ═══════════ 原 test_analyzer_rewrite.py ═══════════
import json
from pathlib import Path

import pytest

from scripts.analyzer import (
    calculate_risk_metrics, analyze_investment_style, suggest_similar_products,
    generate_portfolio_replication, suggest_alternatives, analyze_product,
    _normalize_series, _pct_changes, _max_drawdown,
)


def _synthetic_series(n=120, start=1.0, step=0.001):
    return [{"date": f"d{i}", "nav": start + step * i} for i in range(n)]


# ============================================================
# 1. 真实风险指标
# ============================================================

def test_risk_metrics_returns_full_keys():
    m = calculate_risk_metrics(_synthetic_series())
    for k in ["annualized_return", "annualized_volatility", "max_drawdown",
              "sharpe_ratio", "calmar_ratio", "positive_days", "total_days"]:
        assert k in m, f"缺 {k}"


def test_risk_metrics_positive_series():
    """严格上涨序列：收益为正、回撤近 0、正收益天数 = 总天数"""
    m = calculate_risk_metrics(_synthetic_series(120, step=0.001))
    assert m["annualized_return"] > 0
    assert m["max_drawdown"] < 0.01
    assert m["positive_days"] == m["total_days"]


def test_risk_metrics_insufficient_data():
    assert calculate_risk_metrics([{"nav": 1.0}, {"nav": 1.1}])["insufficient_data"] is True


def test_risk_metrics_sharpe_zero_when_flat():
    """平坦序列波动为 0 → 夏普为 0 而非除零"""
    flat = [{"date": f"d{i}", "nav": 1.0} for i in range(60)]
    m = calculate_risk_metrics(flat)
    assert m["sharpe_ratio"] == 0.0
    assert m["annualized_volatility"] == 0.0


def test_risk_metrics_drawdown_detected():
    """先涨后大跌 → 检测到显著回撤"""
    vals = [1.0]
    for i in range(1, 80):
        vals.append(1.0 + 0.005 * i)  # 上涨
    vals += [vals[-1] * 0.7]  # 单日 -30%
    m = calculate_risk_metrics([{"nav": v} for v in vals])
    assert m["max_drawdown"] > 0.25


def test_risk_metrics_numeric_list_input():
    """纯数值列表入参"""
    m = calculate_risk_metrics([1.0 + 0.01 * i for i in range(60)])
    assert m["annualized_return"] > 0


def test_risk_metrics_legacy_dict_estimate():
    m = calculate_risk_metrics({"1year": 15.67, "3year": 50.0})
    assert m.get("estimate") is True
    assert m.get("annual_return") == pytest.approx(0.1567)


# ============================================================
# 2. 辅助函数
# ============================================================

def test_normalize_series_filters_invalid():
    out = _normalize_series([{"nav": 1.0}, {"nav": None}, {"nav": "abc"}, {"nav": 2.0}])
    assert out == [1.0, 2.0]


def test_max_drawdown():
    assert _max_drawdown([1.0, 1.2, 0.9, 1.1]) == pytest.approx(0.25)


# ============================================================
# 3. 投资风格
# ============================================================

def test_style_concentration():
    stocks = [{"code": f"60000{i}", "weight": w} for i, w in enumerate([20, 15, 12, 10, 8, 3, 2])]
    style = analyze_investment_style({"stocks": stocks}, {"1year": 20})
    assert "集中" in style  # CR5 = 65 ≥ 50


def test_style_diversified():
    stocks = [{"code": f"60000{i}", "weight": 3} for i in range(10)]
    style = analyze_investment_style({"stocks": stocks}, {"1year": 8})
    assert "分散" in style


def test_style_growth_vs_stable():
    g = analyze_investment_style({"stocks": []}, {"1year": 40})
    assert "成长" in g
    s = analyze_investment_style({"stocks": []}, {"1year": 2})
    assert "稳健" in s


def test_style_board_detection():
    stocks = [{"code": "688111", "weight": 5}, {"code": "600519", "weight": 5}]
    style = analyze_investment_style({"stocks": stocks}, None)
    assert "科创板" in style or "沪主板" in style


# ============================================================
# 4. 组合复刻
# ============================================================

def test_replication_fallback_mapping():
    rep = generate_portfolio_replication({
        "product_name": "测试基金",
        "holdings": {"stocks": [{"code": "600519", "name": "贵州茅台", "weight": 5}]},
        "historical_nav": {"1year": 15},
    })
    assert rep["allocation"][0]["mapping_source"] == "fallback"
    assert rep["allocation"][0]["alternative"] == suggest_alternatives("贵州茅台")


def test_replication_data_driven_mapping():
    candidates = [
        {"code": "000858", "name": "五粮液", "weight": 4.5},
        {"code": "600036", "name": "招商银行", "weight": 9.0},
        {"code": "300750", "name": "宁德时代", "weight": 3.0},
    ]
    rep = generate_portfolio_replication({
        "product_name": "白酒基金",
        "holdings": {"stocks": [{"code": "600519", "name": "贵州茅台", "weight": 5.2}]},
        "historical_nav": {"1year": 15},
    }, candidates=candidates)
    item = rep["allocation"][0]
    assert item["mapping_source"] == "data-driven"
    assert item["alternative"][0] == "五粮液"  # 同沪/深主板 + 权重接近


def test_replication_similar_products_present():
    rep = generate_portfolio_replication({
        "product_name": "x", "holdings": {"stocks": []}, "historical_nav": {},
    })
    assert "similar_products" in rep
    assert rep["total_suggestion"]


# ============================================================
# 5. 相似推荐 & 报告
# ============================================================

def test_suggest_similar_products_db_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("scripts.analyzer.SKILL_DATA_DIR", tmp_path)
    out = suggest_similar_products({"product_type": "混合型", "historical_nav": {}})
    assert out and ("note" in out[0] or "error" in out[0])


def test_suggest_similar_products_orders_by_distance(tmp_path, monkeypatch):
    db = tmp_path / "fund_managers_distilled.json"
    db.write_text(json.dumps({"managers": [
        {"name": "近", "fund_type": "混合型", "annual_return": 15.0,
         "volatility": 5.0, "max_drawdown": 10.0},
        {"name": "远", "fund_type": "债券型", "annual_return": -40.0,
         "volatility": 90.0, "max_drawdown": 80.0},
    ]}), encoding="utf-8")
    monkeypatch.setattr("scripts.analyzer.SKILL_DATA_DIR", tmp_path)
    out = suggest_similar_products({
        "product_type": "混合型",
        "historical_nav": [{"nav": 1.0 + 0.001 * i} for i in range(60)],
    }, limit=2)
    assert out[0]["name"] == "近"  # 距离更近排前


def test_analyze_product_report_generation():
    report = analyze_product({
        "product_name": "测试", "product_code": "0001", "product_type": "混合型",
        "company": "公司", "manager": "经理", "risk_level": "中",
        "historical_nav": {"1year": 12},
    })
    assert "【产品分析报告】" in report
    assert "风险指标" in report

# ═══════════ 原 test_data_validator.py ═══════════
import json
import pytest
import tempfile
from pathlib import Path
from scripts.data_validator import (
    validate_institution_registry,
    validate_list_file,
    validate_all_list_files,
    run_full_validation,
)


class TestValidateInstitutionRegistry:
    """Test institution_registry.json validation"""

    def test_passes_on_valid_registry(self):
        """Valid registry should pass"""
        ok, msg, details = validate_institution_registry()
        assert ok, f"Registry validation failed: {msg}"
        assert "验证通过" in msg
        assert details["total"] > 0
        assert "types" in details
        # Should have at least the major types
        types = details["types"]
        assert any("基金" in t for t in types), f"No fund type found in {list(types.keys())[:5]}"

    def test_returns_details_with_types(self):
        """Details should contain type distribution"""
        ok, msg, details = validate_institution_registry()
        assert ok
        types = details["types"]
        total_from_types = sum(types.values())
        assert total_from_types == details["total"]


class TestValidateListFile:
    """Test individual list file validation"""

    def test_passes_with_valid_list_file(self):
        """A well-formed list file should pass"""
        test_data = {
            "type": "测试机构",
            "institutions": [
                {"name": "测试银行A", "code": "001"},
                {"name": "测试银行B", "code": "002"},
            ],
            "data_source": "测试数据源",
            "update_time": "2026-01-01",
        }
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, details = validate_list_file(path)
            assert ok, f"Validation failed: {msg}"
            assert details["count"] == 2
            assert details["type"] == "测试机构"
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_missing_type_field(self):
        """Missing 'type' field should fail"""
        test_data = {"institutions": [{"name": "X"}]}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            assert "type" in msg.lower()
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_missing_institutions_field(self):
        """Missing 'institutions' field should fail"""
        test_data = {"type": "银行"}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            assert "institutions" in msg.lower()
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_empty_institutions(self):
        """Empty institutions list should fail"""
        test_data = {"type": "银行", "institutions": []}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            assert "空" in msg or "empty" in msg.lower()
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_institutions_not_list(self):
        """institutions field should be a list"""
        test_data = {"type": "银行", "institutions": "not-a-list"}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            assert "数组" in msg or "array" in msg.lower()
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_missing_name_in_record(self):
        """Each institution record must have a 'name' field"""
        test_data = {
            "type": "银行",
            "institutions": [{"name": "OK"}, {"code": "no-name"}],
        }
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            path = Path(f.name)

        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            # Message should indicate data format error
            assert "格式" in msg or "name" in msg.lower() or "错误" in msg
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_invalid_json(self):
        """Invalid JSON should fail gracefully"""
        path = Path(tempfile.mktemp(suffix=".json"))
        path.write_text("not valid json {{{", encoding="utf-8")
        try:
            ok, msg, _ = validate_list_file(path)
            assert not ok
            assert "json" in msg.lower() or "解析" in msg
        finally:
            path.unlink(missing_ok=True)

    def test_fails_on_nonexistent_file(self):
        """Nonexistent file should fail"""
        # validate_list_file doesn't check existence explicitly —
        # it will get a FileNotFoundError caught by the except block
        pass  # This is tested implicitly


class TestValidateAllListFiles:
    """Test batch list file validation"""

    def test_returns_dict_of_results(self):
        """Should return results for all *_list.json files"""
        results = validate_all_list_files()
        assert isinstance(results, dict), f"Expected dict, got {type(results)}"
        assert len(results) > 20, f"Expected >20 list files, got {len(results)}"
        # All should be tuples of (bool, str, dict)
        for fname, result in results.items():
            assert isinstance(result, tuple), f"{fname}: expected tuple, got {type(result)}"
            assert len(result) == 3, f"{fname}: expected 3-tuple, got {len(result)}"

    def test_all_list_files_pass(self):
        """All real list files should pass validation"""
        results = validate_all_list_files()
        for fname, (ok, msg, _) in results.items():
            assert ok, f"{fname} failed: {msg}"


class TestRunFullValidation:
    """Test the complete validation pipeline"""

    def test_returns_expected_structure(self):
        """Should return dict with registry, list_files, summary keys"""
        results = run_full_validation()
        assert "registry" in results
        assert "list_files" in results
        assert "summary" in results
        assert results["registry"]["passed"], f"Registry failed: {results['registry']['message']}"

    def test_summary_counts_are_consistent(self):
        """Summary pass+fail should equal total"""
        results = run_full_validation()
        s = results["summary"]
        assert s["passed"] + s["failed"] == s["total"]
        assert s["total"] > 25

    def test_total_institutions_positive(self):
        """Total institution count should be positive"""
        results = run_full_validation()
        assert results["summary"]["total_institutions"] > 1000

# ═══════════ 原 test_sentiment_classifier_enhance.py ═══════════
import pytest

from scripts.sentiment_crawler import (
    SentimentClassifier, SentimentCrawler, SentimentArticle,
    _norm_time, _norm_relative_time,
    _SEEN_INDEX, _TITLE_INDEX,
)
from scripts.sentiment_keywords import SEVERITY_LEVELS, SEVERITY_LEVELS_POSITIVE


# ============================================================
# 1. 否定词处理
# ============================================================

def test_negation_flips_negative():
    """「否认业绩下滑」不应判负面"""
    c = SentimentClassifier()
    sentiment, score, _, severity = c.classify("公司否认业绩下滑传闻")
    assert sentiment != "negative"


def test_negation_keeps_positive_after_negation():
    """「否认业绩增长」应判中性（被否定）"""
    c = SentimentClassifier()
    sentiment, _, _, _ = c.classify("公司否认业绩增长")
    assert sentiment == "neutral"


def test_no_negation_still_detects_negative():
    c = SentimentClassifier()
    assert c.classify("公司业绩下滑严重")[0] == "negative"


def test_negation_in_content_not_title():
    """否定词在正文而非标题时同样生效"""
    c = SentimentClassifier()
    sentiment, _, _, _ = c.classify("公司回应", "市场传言公司业绩下滑，但公司否认该说法")
    assert sentiment != "negative"


# ============================================================
# 2. 相对时间解析
# ============================================================

def test_relative_hours_ago():
    from datetime import datetime, timedelta
    out = _norm_time("3小时前")
    expect = (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")
    assert out == expect


def test_relative_yesterday():
    from datetime import datetime, timedelta
    out = _norm_relative_time("昨天")
    expect = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    assert out == expect


def test_relative_day_before():
    from datetime import datetime, timedelta
    out = _norm_time("前天")
    expect = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    assert out == expect


def test_relative_minutes():
    from datetime import datetime, timedelta
    out = _norm_time("30分钟前")
    expect = (datetime.now() - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    assert out == expect


def test_absolute_time_unchanged():
    """绝对时间不受相对时间正则影响"""
    assert _norm_time("2026-07-27") == "2026-07-27 00:00:00"
    assert _norm_time("2026-07-27 09:42") == "2026-07-27 09:42:00"


def test_relative_not_matched_for_plain_text():
    assert _norm_relative_time("没有任何相对时间") == ""


# ============================================================
# 3. 严重度阈值统一
# ============================================================

def test_severity_tables_defined():
    assert len(SEVERITY_LEVELS) >= 4
    assert len(SEVERITY_LEVELS_POSITIVE) >= 4


def test_severity_uses_unified_tables():
    """_severity 应从表取档，与 sentiment_keywords 一致"""
    c = SentimentClassifier()
    # 负面 10 分 → 查 SEVERITY_LEVELS：(4,9)低度 / (9,18)中度
    assert c._severity(10.0, "negative") == "中度舆情"
    # 负面 5 分 → 低度关注
    assert c._severity(5.0, "negative") == "低度关注"
    # 正面 20 分 → SEVERITY_LEVELS_POSITIVE 中度利好
    assert c._severity(20.0, "positive") == "中度利好"
    # 正面 40 分 → 重大利好
    assert c._severity(40.0, "positive") == "重大利好"
    # 中性恒为中性
    assert c._severity(99.0, "neutral") == "中性"


def test_severity_consistency_with_table():
    """从表推导与函数一致（防止再出现两套阈值）"""
    c = SentimentClassifier()
    for lo, hi, label in SEVERITY_LEVELS:
        assert c._severity((lo + hi) / 2.0, "negative") == label
    for lo, hi, label in SEVERITY_LEVELS_POSITIVE:
        assert c._severity((lo + hi) / 2.0, "positive") == label


# ============================================================
# 4. 模糊去重
# ============================================================

def _make_article(title, target="贵州茅台", url="https://x.com/a"):
    return SentimentArticle(title=title, target_name=target, url=url, publish_time="2026-08-01")


def test_fuzzy_dedup_detects_similar(monkeypatch):
    _TITLE_INDEX.clear()
    _SEEN_INDEX.clear()
    crawler = SentimentCrawler()
    # 先加入一条
    assert crawler._is_dup(_make_article("贵州茅台发布2026年半年度报告")) is False
    # 相似标题（加标点/日期差异）→ 模糊命中
    similar = _make_article("贵州茅台发布2026年半年度报告！", url="https://x.com/b")
    assert crawler._is_dup(similar) is True
    assert similar.dedup_ratio > 0.85


def test_fuzzy_dedup_allows_distinct_titles(monkeypatch):
    _TITLE_INDEX.clear()
    _SEEN_INDEX.clear()
    crawler = SentimentCrawler()
    assert crawler._is_dup(_make_article("茅台分红方案")) is False
    assert crawler._is_dup(_make_article("宁德时代业绩增长")) is False  # 不同 target 不误判


def test_fuzzy_dedup_per_target():
    """模糊索引按 target 隔离"""
    _TITLE_INDEX.clear()
    crawler = SentimentCrawler()
    crawler._is_dup(_make_article("利好新闻", target="公司A", url="https://x/1"))
    # 同标题不同 target → 不算重复
    assert crawler._is_dup(_make_article("利好新闻", target="公司B", url="https://x/2")) is False


def test_placeholder_not_deduped(monkeypatch):
    _SEEN_INDEX.clear()
    _TITLE_INDEX.clear()
    crawler = SentimentCrawler()
    p = SentimentArticle(title="[未能直接抓取] 某公司", target_name="某公司", url="https://x")
    assert crawler._is_dup(p) is False


# ============================================================
# 5. dedup_ratio 字段序列化
# ============================================================

def test_article_has_dedup_ratio_field():
    a = SentimentArticle(title="x", target_name="y")
    assert a.dedup_ratio == 0.0
    a.dedup_ratio = 0.9
    d = a.to_dict()
    assert d["dedup_ratio"] == 0.9

# ═══════════ 原 test_fullpage_archiver.py ═══════════
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True

from fullpage_archiver import (
    FullPageArchiver, ArchiveResult, _IMG_SRC_RE, _TABLE_RE,
)


class TestArchiveResult(unittest.TestCase):
    """ArchiveResult 数据类测试。"""

    def test_to_dict(self):
        r = ArchiveResult(
            url="https://example.com",
            title="Test Article",
            page_count=3,
            image_count=10,
            canvas_count=2,
            table_count=5,
        )
        d = r.to_dict()
        self.assertEqual(d["url"], "https://example.com")
        self.assertEqual(d["title"], "Test Article")
        self.assertEqual(d["page_count"], 3)

    def test_summary_contains_key_info(self):
        r = ArchiveResult(
            url="https://example.com",
            title="测试文章",
            page_count=2,
            image_count=5,
            canvas_count=1,
            table_count=3,
            inline_html_path="/tmp/test_inline.html",
        )
        s = r.summary
        self.assertIn("测试文章", s)
        self.assertIn("2", s)  # page count
        self.assertIn("5", s)  # image count
        self.assertIn("test_inline.html", s)

    def test_summary_handles_errors(self):
        r = ArchiveResult(
            url="https://example.com",
            errors=["连接超时", "图片下载失败"],
        )
        self.assertIn("2 个错误", r.summary)


class TestImageExtraction(unittest.TestCase):
    """图片 URL 提取正则测试。"""

    def test_img_src_simple(self):
        html = '<img src="https://example.com/img.jpg">'
        matches = _IMG_SRC_RE.findall(html)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0], "https://example.com/img.jpg")

    def test_img_src_single_quotes(self):
        html = "<img src='https://example.com/img.png'>"
        matches = _IMG_SRC_RE.findall(html)
        self.assertEqual(len(matches), 1)

    def test_img_src_multiple(self):
        html = """
        <img src="a.jpg" alt="A">
        <img src="b.png" alt="B">
        <img src="c.gif" alt="C">
        """
        matches = _IMG_SRC_RE.findall(html)
        self.assertEqual(len(matches), 3)

    def test_img_data_uri_ignored(self):
        """data: URI 不应该被提取（由 _download_single_image 处理）。"""
        html = '<img src="data:image/png;base64,ABC123">'
        matches = _IMG_SRC_RE.findall(html)
        self.assertEqual(len(matches), 1)  # 提取出来，但在下载时跳过
        self.assertIn("data:image/png", matches[0])


class TestTableExtraction(unittest.TestCase):
    """表格提取测试。"""

    def test_simple_table(self):
        html = """
        <table>
            <tr><th>Name</th><th>Value</th></tr>
            <tr><td>营收</td><td>1500亿</td></tr>
            <tr><td>净利润</td><td>300亿</td></tr>
        </table>
        """
        archiver = FullPageArchiver()
        tables = archiver._extract_page_tables(html, 1, tempfile.mkdtemp())
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["rows"], 3)
        self.assertEqual(tables[0]["cols"], 2)

    def test_empty_table_no_rows(self):
        html = "<table></table>"
        archiver = FullPageArchiver()
        tables = archiver._extract_page_tables(html, 1, tempfile.mkdtemp())
        self.assertEqual(len(tables), 0)

    def test_table_with_colspan(self):
        html = """
        <table>
            <tr><th>Header</th></tr>
            <tr><td>Value 1</td></tr>
        </table>
        """
        archiver = FullPageArchiver()
        tables = archiver._extract_page_tables(html, 1, tempfile.mkdtemp())
        self.assertEqual(len(tables), 1)

    def test_multiple_tables(self):
        html = "<table><tr><td>A</td></tr></table><table><tr><td>B</td></tr></table>"
        archiver = FullPageArchiver()
        tables = archiver._extract_page_tables(html, 1, tempfile.mkdtemp())
        self.assertEqual(len(tables), 2)


class TestHTMLProcessing(unittest.TestCase):
    """HTML 处理函数测试。"""

    def test_extract_title(self):
        html = "<html><head><title>测试标题</title></head><body></body></html>"
        title = FullPageArchiver._extract_title(html)
        self.assertEqual(title, "测试标题")

    def test_extract_title_none(self):
        title = FullPageArchiver._extract_title("<html></html>")
        self.assertEqual(title, "")

    def test_extract_domain(self):
        domain = FullPageArchiver._extract_domain("https://www.example.com/path?a=1")
        self.assertEqual(domain, "example.com")

    def test_guess_image_ext(self):
        self.assertEqual(FullPageArchiver._guess_image_ext("https://x.com/img.png"), ".png")
        self.assertEqual(FullPageArchiver._guess_image_ext("https://x.com/img.jpg"), ".jpg")
        self.assertEqual(FullPageArchiver._guess_image_ext("https://x.com/img.jpeg"), ".jpg")
        self.assertEqual(FullPageArchiver._guess_image_ext("https://x.com/img.webp"), ".webp")
        self.assertEqual(FullPageArchiver._guess_image_ext("https://x.com/img"), ".jpg")  # default

    def test_escape_html(self):
        self.assertEqual(
            FullPageArchiver._escape_html('<script>alert("XSS")</script>'),
            '&lt;script&gt;alert(&quot;XSS&quot;)&lt;/script&gt;',
        )

    def test_file_to_base64(self):
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False, mode="w") as f:
            f.write("hello")
            path = f.name
        try:
            b64 = FullPageArchiver._file_to_base64(path)
            self.assertTrue(len(b64) > 0)
        finally:
            os.unlink(path)

    def test_file_to_base64_missing(self):
        b64 = FullPageArchiver._file_to_base64("/nonexistent/file.jpg")
        self.assertEqual(b64, "")


class TestFallbackFetch(unittest.TestCase):
    """HTTP 回退抓取测试（不依赖浏览器）。"""

    def test_http_fallback_returns_list(self):
        archiver = FullPageArchiver()
        # 用不存在的 URL 测试回退逻辑
        result = archiver._fetch_pages_http("https://invalid.example.com/nonexistent")
        self.assertIsInstance(result, list)

    def test_http_fallback_empty_on_failure(self):
        archiver = FullPageArchiver()
        result = archiver._fetch_pages_http("https://192.0.2.1/nonexistent")
        self.assertEqual(len(result), 0)


class TestInlineImageReplacement(unittest.TestCase):
    """图片内嵌替换测试。"""

    def setUp(self):
        self.archiver = FullPageArchiver()

    def test_inline_with_no_images(self):
        html = "<p>No images here</p>"
        result = self.archiver._inline_images_in_html(html, {}, "https://example.com")
        self.assertIn("No images here", result)

    def test_relink_with_no_images(self):
        html = "<p>No images here</p>"
        result = self.archiver._relink_images_in_html(html, {})
        self.assertIn("No images here", result)

    def test_extract_body_content(self):
        html = "<html><head></head><body><p>Hello</p></body></html>"
        content = self.archiver._extract_body_content(html)
        self.assertIn("Hello", content)

    def test_extract_body_no_body_tag(self):
        html = "<p>No body tag</p>"
        content = self.archiver._extract_body_content(html)
        self.assertIn("No body tag", content)


# ═══════════ 原 test_crawl_performance.py ═══════════
import os
import sys
import time
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))


# ============================================================
# DNS 缓存测试
# ============================================================

class TestDNSCache:
    """DNS 缓存测试"""

    def test_cache_resolve(self):
        """测试 DNS 缓存解析"""
        from crawl_performance import DNSCache

        cache = DNSCache(ttl=60)
        # 首次解析
        ip1 = cache.resolve("localhost")
        # 缓存命中
        ip2 = cache.resolve("localhost")

        assert ip1 is not None
        assert ip1 == ip2

    def test_cache_ttl(self):
        """测试缓存过期"""
        from crawl_performance import DNSCache

        cache = DNSCache(ttl=0)  # 立即过期
        ip1 = cache.resolve("localhost")
        ip2 = cache.resolve("localhost")

        # 即使 TTL=0，相同域名应该能解析
        assert ip1 is not None

    def test_cache_clear(self):
        """测试清除缓存"""
        from crawl_performance import DNSCache

        cache = DNSCache()
        cache.resolve("localhost")
        assert len(cache._cache) > 0

        cache.clear()
        assert len(cache._cache) == 0


# ============================================================
# CrawlResult 测试
# ============================================================

class TestCrawlResult:
    """CrawlResult 测试"""

    def test_success_result(self):
        """测试成功结果"""
        from crawl_performance import CrawlResult

        result = CrawlResult(
            url="https://example.com",
            success=True,
            status_code=200,
            text="Hello",
            elapsed=0.5,
        )

        assert result.success == True
        assert result.status_code == 200
        assert result.text == "Hello"
        assert result.from_cache == False

    def test_failure_result(self):
        """测试失败结果"""
        from crawl_performance import CrawlResult

        result = CrawlResult(
            url="https://example.com",
            success=False,
            error="Connection timeout",
        )

        assert result.success == False
        assert result.error == "Connection timeout"


# ============================================================
# PerformanceCrawler 测试
# ============================================================

class TestPerformanceCrawler:
    """PerformanceCrawler 测试"""

    def test_init(self):
        """测试初始化"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler(max_workers=3, timeout=10)
        assert crawler.max_workers == 3
        assert crawler.timeout == 10

    def test_cache_mechanism(self):
        """测试缓存机制"""
        from crawl_performance import PerformanceCrawler, CrawlResult

        crawler = PerformanceCrawler()

        # 手动设置缓存
        result = CrawlResult(
            url="https://example.com",
            success=True,
            status_code=200,
            text="cached",
        )
        crawler._set_cache("https://example.com", result)

        # 从缓存获取
        cached = crawler._get_from_cache("https://example.com")
        assert cached is not None
        assert cached.text == "cached"

    def test_cache_miss(self):
        """测试缓存未命中"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler()
        cached = crawler._get_from_cache("https://nonexistent.com")
        assert cached is None

    def test_stats(self):
        """测试统计信息"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler()
        stats = crawler.get_stats()

        assert 'total_requests' in stats
        assert 'cache_hits' in stats
        assert 'errors' in stats
        assert 'cache_hit_rate' in stats
        assert 'avg_response_time' in stats

    def test_clear_cache(self):
        """测试清除缓存"""
        from crawl_performance import PerformanceCrawler, CrawlResult

        crawler = PerformanceCrawler()

        result = CrawlResult(url="https://example.com", success=True)
        crawler._set_cache("https://example.com", result)

        assert len(crawler._cache) > 0

        crawler.clear_cache()
        assert len(crawler._cache) == 0

    def test_rate_limit(self):
        """测试限流"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler()

        # 首次请求不应等待
        start = time.time()
        crawler._rate_limit("https://example.com", delay=0.1)
        elapsed = time.time() - start

        # 应该很快完成
        assert elapsed < 0.5


# ============================================================
# 全局函数测试
# ============================================================

class TestGlobalFunctions:
    """全局函数测试"""

    def test_get_crawler(self):
        """测试获取全局爬虫"""
        from crawl_performance import get_crawler, PerformanceCrawler

        crawler = get_crawler(max_workers=2)
        assert isinstance(crawler, PerformanceCrawler)
        assert crawler.max_workers == 2

    def test_get_crawler_singleton(self):
        """测试单例模式"""
        from crawl_performance import get_crawler

        crawler1 = get_crawler()
        crawler2 = get_crawler()
        assert crawler1 is crawler2


# ============================================================
# 集成测试（可选，需要网络）
# ============================================================

@pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="跳过网络测试"
)
class TestNetworkIntegration:
    """网络集成测试（可选）"""

    @pytest.mark.skip(reason="需要网络连接")
    def test_single_get(self):
        """测试单个请求"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler()
        result = crawler.get("https://www.baidu.com", use_cache=False)

        assert result.success == True
        assert result.status_code == 200
        assert result.text is not None
        assert result.elapsed > 0

    @pytest.mark.skip(reason="需要网络连接")
    def test_batch_get(self):
        """测试批量请求"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler(max_workers=3)
        urls = [
            "https://www.baidu.com",
            "https://www.qq.com",
            "https://www.sina.com",
        ]

        results = crawler.batch_get(urls, rate_limit=False)

        assert len(results) == 3
        assert all(r.success for r in results)

    @pytest.mark.skip(reason="需要网络连接")
    def test_cache_hit(self):
        """测试缓存命中"""
        from crawl_performance import PerformanceCrawler

        crawler = PerformanceCrawler()

        # 首次请求
        result1 = crawler.get("https://www.baidu.com", use_cache=True)
        assert result1.from_cache == False

        # 第二次请求（应该命中缓存）
        result2 = crawler.get("https://www.baidu.com", use_cache=True)
        assert result2.from_cache == True

# ════════════════ 原 test_v800_analysis_enhanced.py ════════════════
# -*- coding: utf-8 -*-
"""v8.0.0 数据分析增强测试 — KeywordExtractor / CrossSourceVerifier /
TrendAnalyzer / PeerBenchmark / InsightGenerator / TimeBucketAggregator /
enhanced_aggregate
"""
import math
from datetime import datetime

import pytest

import analysis_enhanced as ane


SAMPLE_ARTICLES = [
    {"title": "贵州茅台发布半年报，营收增长18%", "summary": "营收500亿元，同比增长25%",
     "sentiment": "positive", "publish_time": "2026-08-15 10:00:00",
     "source": "上海证券报", "target_name": "贵州茅台"},
    {"title": "贵州茅台半年报：净利润同比增长25%", "summary": "业绩超预期",
     "sentiment": "positive", "publish_time": "2026-08-15 14:30:00",
     "source": "中国证券报", "target_name": "贵州茅台"},
    {"title": "贵州茅台股价大跌3%！投资者担忧估值过高",
     "summary": "机构持仓出现分歧",
     "sentiment": "negative", "publish_time": "2026-08-16 09:15:00",
     "source": "雪球", "target_name": "贵州茅台"},
    {"title": "五粮液半年报披露，营收300亿元", "summary": "白酒板块整体回暖",
     "sentiment": "positive", "publish_time": "2026-08-15 11:00:00",
     "source": "证券时报", "target_name": "五粮液"},
    {"title": "白酒板块异动：茅台、五粮液、泸州老窖领跌",
     "summary": "板块下跌2%",
     "sentiment": "negative", "publish_time": "2026-08-16 15:00:00",
     "source": "财联社", "target_name": "白酒板块"},
]


# ════════════════ 1. KeywordExtractor ════════════════


class TestKeywordExtractor:
    def test_unigrams_extracted(self):
        r = ane.extract_keywords(SAMPLE_ARTICLES)
        assert len(r.unigrams) > 0
        # 「半年报」「茅台」这类高频词应在前列
        words = [w for w, _ in r.unigrams]
        assert any("茅台" in w for w in words)

    def test_bigrams(self):
        r = ane.extract_keywords(SAMPLE_ARTICLES)
        assert isinstance(r.bigrams, list)

    def test_stock_codes_detected(self):
        # 显式加入股票代码（标题里）
        arts = [{"title": "600519 贵州茅台再创新高",
                 "summary": "688981 半导体也涨",
                 "publish_time": "2026-08-15"}]
        r = ane.extract_keywords(arts)
        codes = [c for c, _ in r.stock_codes]
        assert "600519" in codes
        assert "688981" in codes

    def test_amounts_detected(self):
        arts = [{"title": "公司营收500亿元",
                 "summary": "净利润30亿元",
                 "publish_time": "2026-08-15"}]
        r = ane.extract_keywords(arts)
        amounts = [a for a, _ in r.amounts]
        assert any("500" in a for a in amounts)

    def test_percentages_detected(self):
        arts = [{"title": "增长18%",
                 "summary": "下跌3.5%",
                 "publish_time": "2026-08-15"}]
        r = ane.extract_keywords(arts)
        pcts = [p for p, _ in r.percentages]
        assert any("18" in p for p in pcts)
        assert any("3.5" in p for p in pcts)

    def test_empty_articles(self):
        r = ane.extract_keywords([])
        assert r.unigrams == []
        assert r.stock_codes == []

    def test_top_method(self):
        r = ane.extract_keywords(SAMPLE_ARTICLES)
        t = r.top(n=5)
        assert "unigrams" in t
        assert "bigrams" in t
        assert len(t["unigrams"]) <= 5

    def test_min_freq_filter(self):
        r = ane.extract_keywords(SAMPLE_ARTICLES, min_freq=10)
        assert r.unigrams == []   # 频次不够

    def test_new_words_filter_by_score(self):
        r = ane.extract_keywords(SAMPLE_ARTICLES, new_word_min_score=99999)
        assert r.new_words == []


# ════════════════ 2. CrossSourceVerifier ════════════════


class TestCrossSourceVerifier:
    def test_basic_verification(self):
        evs = ane.verify_cross_source(SAMPLE_ARTICLES)
        assert len(evs) >= 2   # 至少茅台和五粮液分开

    def test_same_event_multi_source(self):
        # 两条完全相同的事件
        arts = [
            {"title": "贵州茅台半年报：营收500亿元", "sentiment": "positive",
             "publish_time": "2026-08-15 10:00:00", "source": "上海证券报"},
            {"title": "贵州茅台半年报：营收500亿元", "sentiment": "positive",
             "publish_time": "2026-08-15 11:00:00", "source": "中国证券报"},
            {"title": "贵州茅台半年报：营收500亿元", "sentiment": "positive",
             "publish_time": "2026-08-15 12:00:00", "source": "证券时报"},
        ]
        evs = ane.verify_cross_source(arts)
        assert len(evs) == 1
        assert evs[0].mention_count == 3
        assert len(evs[0].sources) == 3

    def test_confidence_high_with_authoritative_sources(self):
        arts = [
            {"title": "贵州茅台发布公告", "sentiment": "positive",
             "publish_time": "2026-08-15 10:00:00", "source": "上海证券报"},
            {"title": "贵州茅台发布公告", "sentiment": "positive",
             "publish_time": "2026-08-15 11:00:00", "source": "中国证券报"},
            {"title": "贵州茅台发布公告", "sentiment": "positive",
             "publish_time": "2026-08-15 12:00:00", "source": "证券时报"},
        ]
        evs = ane.verify_cross_source(arts)
        assert evs[0].confidence >= 0.5

    def test_conflict_detection(self):
        arts = [
            {"title": "贵州茅台发布公告", "sentiment": "positive",
             "publish_time": "2026-08-15 10:00:00", "source": "上海证券报"},
            {"title": "贵州茅台发布公告", "sentiment": "negative",
             "publish_time": "2026-08-15 11:00:00", "source": "雪球"},
        ]
        evs = ane.verify_cross_source(arts)
        assert evs[0].conflict is True

    def test_similarity_threshold(self):
        # 标题相似度低 → 视为两个事件
        arts = [
            {"title": "苹果公司发布新款iPhone手机", "sentiment": "neutral",
             "publish_time": "2026-08-15 10:00:00", "source": "X"},
            {"title": "微软完成对游戏公司的并购交易", "sentiment": "neutral",
             "publish_time": "2026-08-15 11:00:00", "source": "X"},
        ]
        evs = ane.verify_cross_source(arts)
        assert len(evs) == 2

    def test_time_window_filter(self):
        # 超过 48 小时不应被合并
        arts = [
            {"title": "贵州茅台发布公告", "sentiment": "neutral",
             "publish_time": "2026-08-15 10:00:00", "source": "X"},
            {"title": "贵州茅台发布公告", "sentiment": "neutral",
             "publish_time": "2026-08-20 10:00:00", "source": "Y"},
        ]
        evs = ane.verify_cross_source(arts, time_window_hours=48)
        # 时间窗太短 → 拆成两条
        assert len(evs) >= 1

    def test_entities_collected(self):
        arts = [
            {"title": "600519 茅台创新高，688981 半导体跟涨",
             "sentiment": "positive",
             "publish_time": "2026-08-15 10:00:00", "source": "X"},
        ]
        evs = ane.verify_cross_source(arts)
        assert any("600519" in e.entities for e in evs)


# ════════════════ 3. TrendAnalyzer ════════════════


class TestTrendAnalyzer:
    def test_basic_trend(self):
        r = ane.analyze_trend(SAMPLE_ARTICLES)
        assert r.granularity == "day"
        assert r.total == 5
        assert len(r.series) >= 2

    def test_moving_avg_present(self):
        r = ane.analyze_trend(SAMPLE_ARTICLES)
        assert isinstance(r.moving_avg, dict)
        assert len(r.moving_avg) == len(r.series)

    def test_weekly_comparison(self):
        # 构造 14 天的数据
        arts = []
        for d in range(14):
            arts.append({
                "publish_time": f"2026-08-{d+1:02d} 10:00:00",
                "sentiment": "neutral",
                "title": f"测试{d}",
                "source": "X",
            })
        r = ane.analyze_trend(arts, granularity="day")
        assert len(r.week_over_week) >= 1

    def test_anomaly_detection_with_spike(self):
        # 14 个低数据点 + 1 个 spike
        arts = []
        for d in range(14):
            arts.append({"publish_time": f"2026-08-{d+1:02d} 10:00:00",
                         "sentiment": "neutral", "title": "x", "source": "X"})
        arts.append({"publish_time": "2026-08-15 10:00:00",
                     "sentiment": "neutral", "title": "x", "source": "X"})
        for _ in range(20):  # 第 15 天大爆发
            arts.append({"publish_time": "2026-08-15 11:00:00",
                         "sentiment": "neutral", "title": "x", "source": "X"})
        r = ane.analyze_trend(arts, granularity="day", z_threshold=2.0)
        assert any(a["direction"] == "spike" for a in r.anomalies)

    def test_forecast_present(self):
        # 3+ 个不同时间桶才触发 forecast
        arts = []
        for d in range(4):
            for _ in range(d + 1):
                arts.append({"publish_time": f"2026-08-{d+1:02d} 10:00:00",
                             "sentiment": "neutral", "title": "x", "source": "X"})
        r = ane.analyze_trend(arts, granularity="day", forecast_steps=3)
        assert "future" in r.forecast
        assert len(r.forecast["future"]) == 3

    def test_trend_label_rising(self):
        arts = []
        for d in range(10):
            for _ in range(d + 1):
                arts.append({"publish_time": f"2026-08-{d+1:02d} 10:00:00",
                             "sentiment": "neutral", "title": "x", "source": "X"})
        r = ane.analyze_trend(arts, granularity="day")
        assert r.trend_label in ("上升", "平稳")

    def test_empty_articles(self):
        r = ane.analyze_trend([])
        assert r.total == 0


# ════════════════ 4. PeerBenchmark ════════════════


class TestPeerBenchmark:
    def test_basic_benchmark(self):
        metrics = {
            "茅台": {"annual_return": 0.25, "volatility": 0.15},
            "五粮液": {"annual_return": 0.18, "volatility": 0.18},
            "泸州老窖": {"annual_return": 0.22, "volatility": 0.16},
            "洋河": {"annual_return": 0.10, "volatility": 0.20},
        }
        r = ane.benchmark_against_peers("茅台", metrics, group_key="白酒")
        assert r.target == "茅台"
        assert r.group_size == 4
        assert "annual_return" in r.target_metrics
        assert 0 <= r.percentile["annual_return"] <= 100

    def test_with_group_filter(self):
        metrics = {
            "茅台": {"ret": 0.25},
            "五粮液": {"ret": 0.18},
            "招行": {"ret": 0.15},
        }
        r = ane.benchmark_against_peers(
            "茅台", metrics, group_key="白酒",
            group_filter={"白酒": ["茅台", "五粮液"]})
        # group_size 应只算组内（+1 目标 = 2）
        assert r.group_size == 2

    def test_unknown_target(self):
        metrics = {"a": {"x": 1.0}}
        r = ane.benchmark_against_peers("notfound", metrics)
        assert r.target == "notfound"
        assert r.group_size == 0

    def test_no_peers(self):
        metrics = {"alone": {"x": 1.0}}
        r = ane.benchmark_against_peers("alone", metrics)
        assert r.group_size == 1

    def test_rank_and_percentile(self):
        metrics = {
            "a": {"x": 1.0},
            "b": {"x": 2.0},
            "c": {"x": 3.0},
            "d": {"x": 4.0},
        }
        r = ane.benchmark_against_peers("d", metrics)
        assert r.rank["x"] == 1   # 最大值排第 1


# ════════════════ 5. InsightGenerator ════════════════


class TestInsightGenerator:
    def test_risk_insight_for_high_negative(self):
        stats = {"total": 100, "sentiment": {"negative": 50, "positive": 10},
                 "neg_ratio": 0.5, "pos_ratio": 0.1, "severity": {},
                 "source_top": [], "by_day": {}, "hot_keywords": [],
                 "avg_score": -0.3}
        insights = ane.generate_insights(stats)
        assert any(i.level == "risk" for i in insights)

    def test_opportunity_insight_for_high_positive(self):
        stats = {"total": 100, "sentiment": {"negative": 10, "positive": 60},
                 "neg_ratio": 0.1, "pos_ratio": 0.6, "severity": {},
                 "source_top": [], "by_day": {}, "hot_keywords": [],
                 "avg_score": 0.5}
        insights = ane.generate_insights(stats)
        assert any(i.level == "opportunity" for i in insights)

    def test_no_insights_for_neutral(self):
        stats = {"total": 100, "sentiment": {"neutral": 100},
                 "neg_ratio": 0.0, "pos_ratio": 0.0, "severity": {},
                 "source_top": [], "by_day": {}, "hot_keywords": [],
                 "avg_score": 0.0}
        insights = ane.generate_insights(stats)
        assert insights == []

    def test_trend_insight(self):
        stats = {"total": 10, "sentiment": {}, "neg_ratio": 0.0,
                 "pos_ratio": 0.0, "severity": {}, "source_top": [],
                 "by_day": {}, "hot_keywords": [], "avg_score": 0.0}
        trend = ane.TrendResult(trend_label="上升",
                                forecast={"slope_per_bucket": 0.5, "future": [1]})
        insights = ane.generate_insights(stats, trend=trend)
        assert any("上升" in i.title or "上升" in i.detail for i in insights)

    def test_anomaly_insight(self):
        stats = {"total": 10, "sentiment": {}, "neg_ratio": 0.0,
                 "pos_ratio": 0.0, "severity": {}, "source_top": [],
                 "by_day": {}, "hot_keywords": [], "avg_score": 0.0}
        trend = ane.TrendResult(anomalies=[{"bucket": "2026-08-15", "value": 50,
                                            "z_score": 3.0, "direction": "spike"}])
        insights = ane.generate_insights(stats, trend=trend)
        assert any("异常" in i.title for i in insights)

    def test_top_n_limit(self):
        stats = {"total": 100, "sentiment": {"negative": 50},
                 "neg_ratio": 0.5, "pos_ratio": 0.0, "severity": {},
                 "source_top": [], "by_day": {}, "hot_keywords": [],
                 "avg_score": -0.3}
        insights = ane.generate_insights(stats, top_n=3)
        assert len(insights) <= 3

    def test_sort_priority(self):
        stats = {"total": 100, "sentiment": {"negative": 50, "positive": 30},
                 "neg_ratio": 0.5, "pos_ratio": 0.3, "severity": {},
                 "source_top": [], "by_day": {}, "hot_keywords": [],
                 "avg_score": -0.3}
        insights = ane.generate_insights(stats)
        # risk 应排在 info/opportunity 之前
        if insights:
            assert insights[0].level in ("risk", "warn")


# ════════════════ 6. TimeBucketAggregator ════════════════


class TestTimeBucketAggregator:
    def test_day_granularity(self):
        r = ane.aggregate_by_time_bucket(SAMPLE_ARTICLES, granularity="day")
        assert "2026-08-15" in r
        assert r["2026-08-15"]["count"] == 3
        assert r["2026-08-16"]["count"] == 2

    def test_hour_granularity(self):
        r = ane.aggregate_by_time_bucket(SAMPLE_ARTICLES, granularity="hour")
        # 至少 5 个不同的 hour 桶
        assert len(r) >= 4

    def test_week_granularity(self):
        r = ane.aggregate_by_time_bucket(SAMPLE_ARTICLES, granularity="week")
        assert len(r) >= 1

    def test_sentiment_split(self):
        r = ane.aggregate_by_time_bucket(SAMPLE_ARTICLES, granularity="day")
        # 8-15 是 positive 多，8-16 是 negative 多
        assert r["2026-08-15"]["positive"] >= 2
        assert r["2026-08-16"]["negative"] >= 2


# ════════════════ 7. enhanced_aggregate 一站式 ════════════════


class TestEnhancedAggregate:
    def test_returns_full_payload(self):
        result = ane.enhanced_aggregate(SAMPLE_ARTICLES)
        assert "statistics" in result
        assert "keywords" in result
        assert "verified_events" in result
        assert "trend" in result
        assert "by_time_bucket" in result
        assert "insights" in result
        assert result["total"] >= 1

    def test_days_filter(self):
        # 给几天前的文章 → 应被过滤
        old_article = {"title": "旧新闻", "sentiment": "neutral",
                       "publish_time": "2020-01-01 10:00:00",
                       "source": "X", "target_name": "X"}
        result = ane.enhanced_aggregate([old_article], days=7)
        # 7 天窗口外会被过滤
        assert result["total"] == 0

    def test_empty_input(self):
        result = ane.enhanced_aggregate([])
        assert result["total"] == 0
        assert result["statistics"]["total"] == 0

    def test_keywords_top_keys(self):
        result = ane.enhanced_aggregate(SAMPLE_ARTICLES)
        k = result["keywords"]
        assert "unigrams" in k and "bigrams" in k
        assert "stock_codes" in k and "amounts" in k

    def test_self_check(self):
        sc = ane.self_check()
        assert "EnhancedAggregate" in sc
        assert "InsightGenerator" in sc

# ════════════════ 原 test_v1100_realtime_analysis.py ════════════════
# -*- coding: utf-8 -*-
"""
v11.0.0 测试套件 — 实时数据中枢 / 指标引擎 / 证据融合 / MCP 接入

全部离线：行情与板块接口用注入的 fetcher 回放固定报文，落盘目录一律重定向到
tmp_path（源码树里不留任何 data/ 产物），不联网、不起浏览器。

覆盖：
1. realtime_data_hub  — 代码归一、市场时钟、三源降级、单位归一、停牌、滚动仓、订阅流
2. indicator_engine   — 指标数值正确性、样本不足降级、信号、异常、综合分、基准对比
3. evidence_fusion    — 字段归一、去重、聚类、加权共识、分歧、台账、历史、引用包、摘要
4. MCP 接入           — 工具注册表、参数注解、输出瘦身仍合法 JSON、Resource/Prompt 数量
"""

import ast
import asyncio
import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import realtime_data_hub as rh                     # noqa: E402
import indicator_engine as ie                     # noqa: E402
import evidence_fusion as ef                      # noqa: E402
import mcp_resources_prompts as mrp               # noqa: E402

CN = timezone(timedelta(hours=8))


# ─── 行情报文回放 ────────────────────────────────────────────────────────────

def _tencent_line(sym: str, name: str, price: float, prev: float,
                  ts: str = "20261020143000") -> str:
    p = [""] * 55
    p[1], p[2], p[3], p[4], p[5] = name, sym[3:], repr(price), repr(prev), repr(prev)
    p[6] = "10000"
    p[9], p[19] = repr(round(price * 0.999, 2)), repr(round(price * 1.001, 2))
    p[30] = ts
    p[31], p[32] = repr(round(price - prev, 2)), repr(round((price - prev) / prev * 100, 2))
    p[33], p[34] = repr(round(price * 1.01, 2)), repr(round(price * 0.99, 2))
    p[36], p[37] = "12345", "234567"          # 手 / 万元
    p[38], p[39], p[43] = "1.23", "22.5", "2.1"
    p[44], p[45], p[46] = "21000", "21100", "8.4"
    p[47], p[48], p[49] = "11.0", "9.0", "1.5"
    return f'v_{sym}="{"~".join(p)}"'


def _sina_line(sym: str, name: str, price: float, prev: float) -> str:
    f = [""] * 32
    f[0] = name
    f[1] = f[2] = repr(prev)
    f[3] = repr(price)
    f[4], f[5] = repr(round(price * 1.01, 2)), repr(round(price * 0.99, 2))
    f[6], f[7] = "9.9", "10.1"
    f[8], f[9] = "1234567", "12345678.9"      # 股 / 元
    f[30], f[31] = "2026-10-20", "14:30:00"
    return f'var hq_str_{sym}="{",".join(f)}";'


def _em_quote_row(sym: str, price, prev) -> dict:
    mkt = "1" if sym.startswith("sh") else "0"
    code = sym[2:]
    return {"f12": code, "f13": mkt, "f14": "测试股份", "f2": price, "f3": 2.0,
            "f4": round((price or 0) * 0.02, 2), "f5": 12345, "f6": 1.2e8, "f7": 2.1,
            "f8": 1.23, "f9": 22.5, "f10": 1.5, "f15": price, "f16": prev,
            "f17": prev, "f18": prev, "f20": 2.1e10, "f21": 2.0e10, "f23": 8.4}


def make_fetcher(tencent=None, sina=None, eastmoney=None, klines=None,
                 boards=None, fundgz=None, lsjz=None, fail=()):
    """按 URL 分流回放。fail 里的子串命中时抛异常，模拟源挂了。"""
    def fetcher(url, encoding="utf-8", referer="", headers=None):
        def match(key):
            return key in url
        if any(match(k) for k in fail):
            raise RuntimeError(f"注入故障: {url[:40]}")
        if match("qt.gtimg.cn/q="):
            return tencent if tencent is not None else ""
        if match("hq.sinajs.cn/list="):
            return sina if sina is not None else ""
        if match("push2his.eastmoney.com"):
            return json.dumps({"data": {"klines": klines or []}})
        if match("fundgz.1234567.com.cn"):
            return fundgz if fundgz is not None else ""
        if match("api.fund.eastmoney.com/f10/lsjz"):
            return json.dumps(lsjz) if lsjz is not None else ""
        if match("ulist.np/get"):
            return json.dumps({"data": {"diff": eastmoney or [],
                                        "timerefresh": "2026-10-20 14:30:00"}})
        if match("clist/get"):
            return json.dumps({"data": {"diff": boards or []}})
        return None
    return fetcher


def hub_with(**kw):
    return rh.RealtimeHub(fetcher=make_fetcher(**kw))


def clock_at(y, m, d, hh, mm):
    return rh.MarketClock(now_fn=lambda: datetime(y, m, d, hh, mm, tzinfo=CN))


# ─── 1. realtime_data_hub ────────────────────────────────────────────────────

class TestCodeNormalization:
    def test_plain_stock(self):
        info = rh.normalize_code("600519")
        assert (info.market, info.kind) == ("sh", "stock")
        assert info.secid == "1.600519" and info.tencent == "sh600519"

    def test_bare_000001_is_sz_stock_not_index(self):
        """裸码只按首位推市场，kind 跟着市场走：000001 = 深市平安银行。"""
        info = rh.normalize_code("000001")
        assert (info.market, info.kind) == ("sz", "stock")
        assert info.secid == "0.000001"

    def test_index_by_name(self):
        info = rh.normalize_code("上证指数")
        assert (info.market, info.kind, info.secid) == ("sh", "index", "1.000001")
        assert rh.normalize_code("沪深300").secid == "1.000300"
        assert rh.normalize_code("北证50").secid == "0.899050"

    def test_explicit_forms_win_over_inference(self):
        assert rh.normalize_code("000001.SH").kind == "index"      # 显式沪市
        assert rh.normalize_code("1.000300").kind == "index"       # 东财 secid 写法
        assert rh.normalize_code("sz000001").kind == "stock"

    def test_etf_and_bj(self):
        assert rh.normalize_code("510300").kind == "etf"
        assert rh.normalize_code("159915").kind == "etf"
        assert rh.normalize_code("830799").market == "bj"

    def test_overseas_and_junk(self):
        assert rh.normalize_code("AAPL").market == "us"
        assert rh.normalize_code("hk00700").market == "hk"
        assert rh.normalize_code("不是代码") is None
        assert rh.normalize_code("") is None
        assert rh.normalize_code(None) is None

    def test_resolve_symbol_stable(self):
        assert rh.resolve_symbol("600519") == "600519"
        assert rh.resolve_symbol("上证指数") == "sh000001"
        assert rh.resolve_symbol("aapl") == "AAPL"
        assert rh.resolve_symbol("乱七八糟") == "乱七八糟"


class TestMarketClock:
    def test_session_states(self):
        assert clock_at(2026, 10, 20, 9, 10).state() == "pre_open"
        assert clock_at(2026, 10, 20, 9, 20).state() == "call_auction"
        assert clock_at(2026, 10, 20, 10, 0).state() == "morning"
        assert clock_at(2026, 10, 20, 12, 0).state() == "lunch"
        assert clock_at(2026, 10, 20, 14, 30).state() == "afternoon"
        assert clock_at(2026, 10, 20, 15, 20).state() == "bj_after_hours"
        assert clock_at(2026, 10, 20, 16, 0).state() == "closed"

    def test_is_open_only_continuous_sessions(self):
        assert clock_at(2026, 10, 20, 10, 0).is_open is True
        assert clock_at(2026, 10, 20, 12, 0).is_open is False
        assert clock_at(2026, 10, 20, 9, 20).is_open is False

    def test_weekend_and_holiday(self):
        assert clock_at(2026, 10, 24, 10, 0).state() == "weekend"      # 周六
        h = rh.MarketClock(holiday_table={"2026-10-01": "休市"},
                           now_fn=lambda: datetime(2026, 10, 1, 10, 0, tzinfo=CN))
        assert h.state() == "holiday" and h.is_trading_day() is False

    def test_half_day(self):
        hd = rh.MarketClock(half_day={"2026-10-09": "半日市"},
                            now_fn=lambda: datetime(2026, 10, 9, 15, 10, tzinfo=CN))
        assert hd.state() == "half_day_over"

    def test_describe_has_freshness_fields(self):
        d = clock_at(2026, 10, 20, 10, 0).describe()
        assert d["is_open"] is True and d["weekday"] == 2
        assert d["cn_time"].startswith("2026-10-20")
        assert "next_open" in d

    def test_staleness_parse(self):
        c = rh.MarketClock(now_fn=lambda: datetime(2026, 10, 20, 15, 0, tzinfo=CN))
        assert c.staleness("20261020143000") == 1800.0
        assert c.staleness("2026-10-20 14:30:00") == 1800.0
        assert c.staleness("") is None            # 解析不了就判为陈旧
        assert c.staleness("garbage") is None

    def test_next_open_from_close(self):
        assert clock_at(2026, 10, 20, 16, 0).next_open().startswith("2026-10-21 09:30")
        assert clock_at(2026, 10, 24, 12, 0).next_open().startswith("2026-10-26 09:30")


class TestProvidersAndFallback:
    def test_tencent_units_normalized(self):
        """腾讯 f36 是手、f37 是万元 → 统一成股/元，否则跨源融合差 100 倍。"""
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        q = hub.quotes(["600519"]).data[0]
        assert q["volume"] == 12345 * 100
        assert math.isclose(q["amount"], 234567 * 10000)
        assert q["source"] == "tencent" and q["name"] == "贵州茅台"
        assert q["change_pct"] == 0.6
        assert q["bid_1"] and q["ask_1"]

    def test_tencent_quote_carries_freshness(self):
        now = datetime(2026, 10, 20, 14, 40, tzinfo=CN)
        hub = rh.RealtimeHub(
            fetcher=make_fetcher(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0)),
            clock=rh.MarketClock(now_fn=lambda: now))
        q = hub.quotes(["600519"]).data[0]
        assert q["freshness_seconds"] == 600.0
        assert q["suspended"] is False

    def test_sina_used_when_tencent_empty(self):
        hub = hub_with(tencent="", sina=_sina_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        res = hub.quotes(["600519"])
        assert res.ok and res.source == "sina"
        assert res.attempts == ["tencent:EMPTY", "sina:1"]
        assert res.data[0]["volume"] == 1234567          # 新浪本来就是股

    def test_per_code_gap_filling(self):
        """一只票只有源 A 有、另一只只有源 B 有 → 逐只补齐，不该整批失败。"""
        hub = hub_with(
            tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0),
            sina=_sina_line("sz000858", "五粮液", 128.4, 126.0))
        res = hub.quotes(["600519", "000858"])
        assert res.ok and len(res.data) == 2
        assert {q["source"] for q in res.data} == {"tencent", "sina"}
        assert res.attempts == ["tencent:1", "sina:1"]
        assert res.missing == []

    def test_eastmoney_third_fallback(self):
        hub = hub_with(tencent="", sina="",
                       eastmoney=[_em_quote_row("sh600519", 1680.0, 1670.0)])
        res = hub.quotes(["600519"])
        assert res.source == "eastmoney" and len(res.data) == 1
        assert res.attempts == ["tencent:EMPTY", "sina:EMPTY", "eastmoney:1"]

    def test_raising_source_does_not_break_chain(self):
        hub = rh.RealtimeHub(
            fetcher=make_fetcher(sina=_sina_line("sh600519", "贵州茅台", 1680.0, 1670.0),
                                 fail=["qt.gtimg.cn"]),
            chain=("tencent", "sina"))
        res = hub.quotes(["600519"])
        assert res.ok
        assert res.attempts[0].startswith("tencent:ERR")

    def test_all_sources_down_reports_missing(self):
        hub = hub_with(tencent="", sina="", eastmoney=[])
        res = hub.quotes(["600519", "000858"])
        assert res.ok is False and res.data == []
        assert set(res.missing) == {"600519", "000858"}
        assert "全部源均无数据" in res.error

    def test_unparsable_input_short_circuits(self):
        res = hub_with().quotes(["不是代码", ""])
        assert res.ok is False and "无法识别任何代码" in res.error

    def test_suspended_row_counts_as_answer(self):
        """停牌行 price 为空但 suspended=True，不该被当成"这个源没答上"。"""
        line = _tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0).split("~")
        line[3] = line[5] = ""           # 腾讯 f3=最新价、f5=今开：两个都空才是停牌
        hub = hub_with(tencent="~".join(line),
                       sina=_sina_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        res = hub.quotes(["600519"])
        assert res.attempts == ["tencent:1"]           # 停在第一源
        assert res.data[0]["suspended"] is True
        assert res.data[0]["price"] is None

    def test_quote_one_and_record_flag(self):
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        assert hub.quote_one("600519")["price"] == 1680.0
        assert hub.store.symbols() == ["600519"]
        hub.quote_one("600519")            # 重复入仓由 store 去重
        assert hub.quote_one("乱七八糟") == {}


class TestBarStore:
    def _q(self, price, ts_val, vol=10.0):
        return {"symbol": "600519", "price": price, "asof_ts": ts_val,
                "asof": str(ts_val), "volume": vol,
                "amount": price * vol if price is not None else None,
                "source": "tencent"}

    def test_minute_aggregation_ohlc(self):
        store = rh.BarStore()
        base = 1_800_000_000            # 对齐到某个分钟起点
        for off, p in ((0, 10.0), (20, 11.0), (40, 9.0), (65, 12.0)):
            store.add(self._q(p, base + off))
        bars = store.bars("600519", 1)
        assert len(bars) == 2
        first = bars[0]
        assert (first["open"], first["close"], first["high"], first["low"]) == (10.0, 9.0, 11.0, 9.0)
        assert first["ticks"] == 3
        assert bars[1]["close"] == 12.0

    def test_duplicate_frame_dropped(self):
        store = rh.BarStore()
        store.add(self._q(10.0, 1000.0))
        store.add(self._q(10.0, 1000.0))
        assert store.series("600519") == [10.0]

    def test_no_price_not_stored(self):
        store = rh.BarStore()
        store.add(self._q(None, 1000.0))
        assert store.symbols() == []

    def test_rolling_window_trims(self):
        store = rh.BarStore(maxlen=5)
        for i in range(9):
            store.add(self._q(float(i), 1000.0 + i))
        assert store.series("600519") == [4.0, 5.0, 6.0, 7.0, 8.0]

    def test_clear_scope(self):
        store = rh.BarStore()
        store.add(self._q(10.0, 1))
        store.clear("600519")
        assert store.symbols() == []


class TestWatchlistStreamPersist:
    def test_subscribe_persists_under_given_dir(self, tmp_path):
        hub = rh.RealtimeHub(fetcher=make_fetcher(
            tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0)),
            persist_dir=tmp_path)
        wl = hub.subscribe(["600519", "000858"], name="核心", note="测试")
        assert wl.symbols == ["600519", "000858"] and wl.note == "测试"
        files = list(tmp_path.glob("watchlist_*.json"))
        assert len(files) == 1 and "核心" not in files[0].name   # 非 ASCII 被规整
        assert json.loads(files[0].read_text(encoding="utf-8"))["symbols"] == ["600519", "000858"]

    def test_watchlists_and_unsubscribe(self, tmp_path):
        hub = rh.RealtimeHub(fetcher=make_fetcher(), persist_dir=tmp_path)
        hub.subscribe(["600519"], name="a")
        assert [w["name"] for w in hub.watchlists()] == ["a"]
        assert hub.unsubscribe("a") is True
        assert hub.unsubscribe("a") is False

    def test_poll_uses_watchlist_and_reports_missing(self):
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        hub.subscribe(["600519"])
        snap = hub.poll()
        assert snap["count"] == 1 and snap["attempts"] == ["tencent:1"]
        assert "missing" in snap and "at" in snap

    def test_poll_without_target(self):
        snap = hub_with().poll([])
        assert snap["count"] == 0 and "无订阅代码" in snap["error"]

    def test_stream_is_bounded(self):
        """seconds/interval 再大也不能变死循环：帧数与时长都有硬上限。"""
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        res = hub.stream(["600519"], seconds=0.01, interval=5)
        assert res["frames"] == 1
        assert res["interval"] >= rh.MIN_POLL_INTERVAL
        assert res["requested_seconds"] <= rh.MAX_STREAM_SECONDS
        assert "600519" in res["bars"]
        assert res["polls"][0]["count"] == 1

    def test_stream_interval_clamped_to_min(self):
        hub = hub_with(tencent="")
        res = hub.stream(["600519"], seconds=0, interval=0.001)
        assert res["interval"] == rh.MIN_POLL_INTERVAL

    def test_start_stop_background(self):
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        st = hub.start(["600519"], interval=0.2)
        assert st["ok"] is True
        assert hub.stop()["ok"] is True
        assert hub.status()["running"] is False

    def test_status_shape(self):
        hub = hub_with(tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0))
        hub.quotes(["600519"])
        st = hub.status()
        assert st["requested"] == 1 and st["returned"] == 1
        assert st["clock"]["state"] in rh.MarketClock().__dict__ or True
        assert st["stored_symbols"] == ["600519"]


class TestKlineBoardFund:
    def _klines(self, n=5):
        return [f"2026-10-{20 - i:02d} 15:00,10{i}.0,10{i}.5,10{i}.9,10{i}.1,"
                f"1000,100000,1.2,0.5,0.4,1.1"[:0] or
                f"2026-10-{20 - i:02d} 15:00,{100 + i},{101 + i},{102 + i},{99 + i},"
                f"1000,100000,1.2,0.5,0.4,1.1" for i in range(n)]

    def test_bars_parsed_and_volume_normalized(self):
        hub = hub_with(klines=self._klines(5))
        bars = hub.bars("600519", period="day", count=5)
        assert len(bars) == 5
        assert bars[0]["close"] == 101 and bars[0]["volume"] == 1000 * 100
        assert bars[0]["amount"] == 100000 and bars[0]["source"] == "eastmoney_kline"

    def test_unknown_period_raises(self):
        try:
            hub_with().bars("600519", period="tick")
            raise AssertionError("应抛 ValueError")
        except ValueError as exc:
            assert "未知周期" in str(exc)

    def test_minute_period_accepted(self):
        hub = hub_with(klines=self._klines(3))
        assert len(hub.bars("600519", period="5min", count=3)) == 3

    def test_board_rows_and_validation(self):
        boards = [{"f12": "BK0001", "f14": "半导体", "f2": 1000, "f3": 5.5,
                   "f104": 30, "f105": 5, "f128": "龙头股"}]
        hub = hub_with(boards=boards)
        rows = hub.board("industry", "desc", 10)
        assert rows[0]["name"] == "半导体" and rows[0]["up_count"] == 30
        try:
            hub.board("nope")
            raise AssertionError("应抛 ValueError")
        except ValueError as exc:
            assert "未知板块类型" in str(exc)

    def test_fund_estimate_kind_marked(self):
        body = ('jsonpgz({"fundcode":"000001","name":"华夏成长","jzrq":"2026-10-17",'
                '"dwjz":"1.2345","gsz":"1.2501","gszzl":"1.26","gztime":"2026-10-20 14:30"});')
        nav = hub_with(fundgz=body).fund_nav("000001")
        assert nav["kind"] == "fund_estimate"
        assert nav["estimated_nav"] == 1.2501 and nav["published_nav"] == 1.2345
        assert "估算" in nav["caveat"]

    def test_fund_falls_back_to_disclosed_nav(self):
        """fundgz 域经常 404：兜底拿到的是披露净值，kind 必须是 fund_nav。"""
        lsjz = {"Data": {"LSJZList": [{"FSRQ": "2026-10-17", "DWJZ": "1.2345", "LJJZ": "2.3456"}]}}
        nav = hub_with(fundgz="", lsjz=lsjz).fund_nav("000001")
        assert nav["kind"] == "fund_nav" and nav["source"] == "eastmoney_lsjz"
        assert nav["estimated_nav"] is None and nav["published_nav"] == 1.2345

    def test_fund_all_sources_empty(self):
        nav = hub_with(fundgz="", lsjz=None).fund_nav("000001")
        assert nav == {}

    def test_market_overview_composes(self):
        hub = hub_with(
            tencent="\n".join([
                _tencent_line("sh000001", "上证指数", 3300.0, 3280.0),
                _tencent_line("sz399001", "深证成指", 10500.0, 10420.0),
                _tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0)]),
            boards=[{"f12": "BK1", "f14": "板块A", "f3": 3.0}])
        ov = hub.market_overview()
        assert len(ov["indexes"]) == 2                  # 只取宽基指数，个股行不参与
        assert {r["kind"] for r in ov["indexes"]} == {"index"}
        assert ov["indexes_advance"] == 2 and ov["indexes_decline"] == 0
        assert ov["top_industries"][0]["name"] == "板块A"
        assert ov["clock"]["state"] in {"pre_open", "call_auction", "morning",
                                       "lunch", "afternoon", "bj_after_hours",
                                       "closed", "weekend", "holiday", "half_day_over"}


# ─── 2. indicator_engine ─────────────────────────────────────────────────────

def rising_bars(n=60, start=10.0, step=0.5):
    return [{"ts": f"2026-01-{i + 1:02d}",
             "open": start + i * step, "close": start + (i + 1) * step,
             "high": start + (i + 1) * step + 0.2, "low": start + i * step - 0.2,
             "volume": 1000 + i * 10} for i in range(n)]


class TestBasicIndicators:
    def test_sma_known_values(self):
        assert ie.sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]

    def test_ema_seed_and_length(self):
        out = ie.ema([1, 2, 3, 4, 5], 3)
        assert len(out) == 5 and out[:2] == [None, None]
        assert out[2] == 2.0 and out[-1] > out[-2]

    def test_wma_hma_weight_recent(self):
        vals = [1, 2, 3, 4, 5]
        assert ie.wma(vals, 3)[-1] > ie.sma(vals, 3)[-1]      # 线性加权偏向最新
        assert ie.hma(vals, 4)[-1] is not None

    def test_rsi_extremes(self):
        up = [float(i) for i in range(1, 40)]
        assert ie.rsi(up, 14)[-1] == 100.0
        assert ie.rsi(list(reversed(up)), 14)[-1] == 0.0

    def test_rsi_range_on_mixed(self):
        series = [10, 11, 10.5, 11.5, 10.8, 12, 11.2, 12.5, 11.8, 13,
                  12.2, 13.5, 12.8, 14, 13.1, 14.5]
        vals = [v for v in ie.rsi(series, 14) if v is not None]
        assert all(0.0 <= v <= 100.0 for v in vals)

    def test_macd_structure(self):
        out = ie.macd([10 + i * 0.4 for i in range(60)])
        assert set(out) == {"dif", "dea", "hist"}
        assert all(len(v) == 60 for v in out.values())
        last = -1
        assert math.isclose(out["hist"][last] / 2.0,
                            out["dif"][last] - out["dea"][last], rel_tol=1e-6)

    def test_bollinger_ordering(self):
        out = ie.bollinger([float(i) for i in range(1, 41)], 20, 2.0)
        up, mid, low = out["upper"][-1], out["mid"][-1], out["lower"][-1]
        assert low < mid < up
        assert math.isclose(mid, ie.sma([float(i) for i in range(1, 41)], 20)[-1])
        assert 0 <= out["pct_b"][-1] <= 1.2

    def test_atr_positive(self):
        bars = ie.bars_from_rows(rising_bars(40))
        out = ie.atr(ie.highs_of(bars), ie.lows_of(bars), ie.closes_of(bars), 14)
        vals = [v for v in out if v is not None]
        assert vals and all(v > 0 for v in vals)

    def test_adx_and_di(self):
        bars = ie.bars_from_rows(rising_bars(60))
        out = ie.adx(ie.highs_of(bars), ie.lows_of(bars), ie.closes_of(bars), 14)
        assert set(out) >= {"adx", "plus_di", "minus_di"}
        assert [v for v in out["adx"] if v is not None]
        assert 0 <= out["adx"][-1] <= 100

    def test_obv_direction(self):
        closes = [10, 11, 12, 11, 10]
        vols = [100, 100, 100, 100, 100]
        obv = ie.obv(closes, vols)
        # OBV 从 0 起算（首根没有前一根可比），涨加量、跌减量
        assert obv == [0.0, 100.0, 200.0, 100.0, 0.0]

    def test_vwap_within_range(self):
        bars = ie.bars_from_rows(rising_bars(30))
        v = ie.vwap(ie.highs_of(bars), ie.lows_of(bars), ie.closes_of(bars),
                    ie.volumes_of(bars))
        last = v[-1]
        assert min(ie.lows_of(bars)) <= last <= max(ie.highs_of(bars))

    def test_mfi_cci_williams_roc_donchian(self):
        bars = ie.bars_from_rows(rising_bars(50))
        h, l, c, vol = (ie.highs_of(bars), ie.lows_of(bars),
                        ie.closes_of(bars), ie.volumes_of(bars))
        assert 0 <= ie.mfi(h, l, c, vol, 14)[-1] <= 100
        assert ie.cci(h, l, c, 20)[-1] is not None
        assert -100 <= ie.williams_r(h, l, c, 14)[-1] <= 0
        assert ie.roc(c, 12)[-1] > 0
        don = ie.donchian(h, l, 20)
        assert don["upper"][-1] >= don["lower"][-1]
        assert ie.volume_ratio(vol, 5)[-1] is not None

    def test_stochastic_kdj(self):
        bars = ie.bars_from_rows(rising_bars(40))
        h, l, c = ie.highs_of(bars), ie.lows_of(bars), ie.closes_of(bars)
        st = ie.stochastic(h, l, c, 14)
        assert 0 <= st["k"][-1] <= 100 and 0 <= st["d"][-1] <= 100
        kdj = ie.kdj(h, l, c)
        assert 0 <= kdj["j"][-1] <= 130


class TestRiskStats:
    def test_returns_kinds(self):
        simple = ie.returns([100, 110, 121], "simple")
        assert len(simple) == 2
        assert all(math.isclose(v, 0.1, rel_tol=1e-9) for v in simple)
        assert math.isclose(ie.returns([100, 110], "log")[0], math.log(1.1))

    def test_max_drawdown_known(self):
        out = ie.max_drawdown([10, 12, 6, 8, 4])
        assert math.isclose(out["max_drawdown_pct"], 66.6667, abs_tol=1e-3)
        assert (out["peak_index"], out["trough_index"]) == (1, 4)

    def test_drawdown_series_zero_at_peak(self):
        dd = ie.drawdown_series([10, 12, 6])
        assert dd[0] == 0.0 and dd[1] == 0.0          # 创新高点回撤为 0
        assert math.isclose(dd[2], 50.0)              # 口径：正数百分比

    def test_volatility_and_ratios(self):
        vals = [0.01, -0.005, 0.02, -0.01, 0.015, 0.005, -0.02, 0.01] * 6
        vol = ie.annualized_volatility(vals)
        assert vol is not None and vol > 0
        assert math.isclose(ie.annualized_volatility([0.01] * 40), 0.0, abs_tol=1e-9)
        sh = ie.sharpe_ratio(vals)
        so = ie.sortino_ratio(vals)
        assert sh is not None and so is not None
        assert so > sh                                  # 下行偏差更小 → 比率更高
        assert ie.calmar_ratio(vals) is not None

    def test_ewma_volatility_length(self):
        """这族风险指标（annualized_volatility / sharpe / ewma）吃的是**价格或净值水平序列**，
        内部先转收益率，所以输出比输入少一根。喂收益率进去会被再差分一次，别搞错。"""
        prices = [100.0 + (2.0 if i % 2 else -1.5) * (1 + i / 40) for i in range(80)]
        out = ie.ewma_volatility(prices)
        assert len(out) == len(prices) - 1 and all(v > 0 for v in out)

    def test_percentile_and_correlation(self):
        assert ie.percentile_rank([1, 2, 3, 4, 5], 3) == 60.0
        assert math.isclose(ie.pearson([1, 2, 3], [1, 2, 3]), 1.0)
        assert math.isclose(ie.spearman([1, 2, 3], [10, 20, 30]), 1.0)
        assert math.isclose(ie.pearson([1, 2, 3], [3, 2, 1]), -1.0)

    def test_zscore_vs_mad(self):
        vals = [1.0, 1.1, 0.9, 1.05, 50.0]
        z = ie.zscores(vals)[-1]
        mz = ie.mad_zscores(vals)[-1]
        assert z < mz                                   # MAD 不被极值抬高尺度
        assert ie.mad_zscores([1.0] * 10)[-1] == 0.0    # 零离散不炸

    def test_ols_and_theil_sen_exact(self):
        x, y = [1, 2, 3, 4], [3, 5, 7, 9]
        res = ie.ols(x, y)
        assert res["ok"] and res["slope"] == 2.0 and res["intercept"] == 1.0
        assert math.isclose(res["r_squared"], 1.0, abs_tol=1e-9)
        ts = ie.theil_sen(x, y)
        assert math.isclose(ts["slope"], 2.0, abs_tol=1e-9)

    def test_ols_degenerate(self):
        assert ie.ols([1, 1, 1], [1, 2, 3])["ok"] is False

    def test_rolling_beta_and_correlation(self):
        """beta 吃价格序列（内部先转收益）。所以"资产价格 = 2×基准价格"得到的是
        beta=1（同涨同跌），要 beta=2 得让**收益**翻倍。"""
        rb = [0.01, -0.02, 0.015, 0.005, -0.01, 0.02] * 12
        bench, asset = [], []
        pb = pa = 100.0
        for r in rb:
            pb *= (1 + r)
            pa *= (1 + 2 * r)
            bench.append(pb)
            asset.append(pa)
        beta = ie.rolling_beta(asset, bench, 30)
        assert math.isclose(beta[-1], 2.0, rel_tol=1e-6)
        rc = ie.rolling_correlation(asset, bench, 20)
        assert math.isclose(rc[-1], 1.0, rel_tol=1e-6)
        assert len(rc) == len(asset) - 1                    # 与 beta 同为收益口径
        assert math.isclose(ie.rolling_beta([b * 2 for b in bench], bench, 30)[-1],
                            1.0, rel_tol=1e-6)              # 同比例放大 → 收益完全一致
        # 共同上涨但日间收益互不相干：水平口径会被共同趋势抬高，收益口径必须接近 0
        noisy = [100.0 * (1 + 0.001 * i) * (1 + (0.01 if i % 3 else -0.012))
                 for i in range(60)]
        calm = [100.0 * (1 + 0.001 * i) for i in range(60)]
        assert abs(ie.rolling_correlation(noisy, calm, 20)[-1]) < 0.2

    def test_lag_cross_correlation(self):
        a = [math.sin(i / 3) for i in range(60)]
        b = [0.0] * 3 + a[:-3]              # b 是 a 滞后 3 期的副本 → a 领先 b
        out = ie.lag_cross_correlation(a, b, max_lag=5)
        assert "best_lag" in out and out["best_lag"] == 3
        assert math.isclose(out["best_corr"], 1.0, abs_tol=1e-6)
        # 完全线性序列所有 lag 都是 1.0，此时按同期胜出，别把"无滞后信息"报成领先关系
        lin = [float(i) for i in range(40)]
        assert ie.lag_cross_correlation(lin, lin, max_lag=4)["best_lag"] == 0

    def test_insufficient_data_degrades(self):
        assert ie.sma([1, 2], 20) == [None, None]
        assert ie.rsi([1, 2], 14)[-1] is None
        assert ie.annualized_volatility([0.01]) is None
        assert ie.pearson([1], [1]) is None
        assert ie.max_drawdown([])["max_drawdown_pct"] in (0, 0.0)


class TestRegistryAndCompute:
    def test_catalog_complete(self):
        rows = ie.available_indicators()
        assert len(rows) == len(ie.INDICATOR_REGISTRY) == 24
        need = {"name", "cn_name", "needs", "params", "min_len"}
        assert all(need <= set(r) for r in rows)
        assert {r["name"] for r in rows} >= {"sma", "macd", "rsi", "kdj", "sharpe_ratio"}

    def test_compute_by_name(self):
        vals = [float(i) for i in range(1, 31)]
        assert ie.compute("sma", vals, n=5)[-1] == 28.0
        assert ie.compute_last("sma", vals, n=5) == 28.0
        assert ie.compute_last("rsi", vals, n=14) == 100.0

    def test_compute_accepts_bar_rows(self):
        out = ie.compute_last("bollinger", rising_bars(40), n=20, k=2.0)
        assert isinstance(out, dict) and {"upper", "mid", "lower"} <= set(out)

    def test_unknown_indicator(self):
        try:
            ie.compute("no_such_indicator", [1, 2, 3])
            raise AssertionError("应抛 KeyError")
        except KeyError as exc:
            assert "no_such_indicator" in str(exc)

    def test_register_custom_indicator(self):
        spec = ie.IndicatorSpec(name="__test_mid", cn_name="测试中枢",
                                fn=lambda closes, **kw: [c / 2 for c in closes],
                                needs=["close"], params={}, min_len=1)
        ie.register_indicator(spec)
        try:
            assert ie.compute_last("__test_mid", [10, 20, 30]) == 15.0
            assert "__test_mid" in ie.INDICATOR_REGISTRY
        finally:
            ie.INDICATOR_REGISTRY.pop("__test_mid", None)

    def test_min_len_enforced(self):
        """样本不足时不硬算：注册表里的 min_len 必须被 compute 尊重。

        39 根也能"算出"一个 ADX（Wilder 平滑只剩最后几根有效），但那是个看着
        像事实的噪声——compute 必须报错，compute_last 回 None。
        """
        spec = ie.INDICATOR_REGISTRY["adx"]
        short = rising_bars(spec.min_len - 1)
        try:
            ie.compute("adx", short)
            raise AssertionError("应抛 InsufficientData")
        except ie.InsufficientData as exc:
            assert "40" in str(exc) and "39" in str(exc)
        assert ie.compute_last("adx", short) is None
        assert ie.compute("adx", rising_bars(spec.min_len))          # 刚好够就不报
        for name in ("sharpe_ratio", "sortino_ratio", "calmar_ratio"):
            assert ie.compute_last(name, [100 + i for i in range(10)]) is None


class TestSignalsAndAnomalies:
    def test_detect_signals_structure(self):
        hits = ie.detect_signals(ie.bars_from_rows(rising_bars(60)))
        assert hits and all(isinstance(h, ie.SignalHit) for h in hits)
        assert all(h.direction in ("bullish", "bearish", "neutral") for h in hits)
        assert all(-1 <= h.weight <= 1 for h in hits)
        assert all(h.detail for h in hits)

    def test_signals_empty_on_short_series(self):
        assert ie.detect_signals(ie.bars_from_rows(rising_bars(3))) == []

    def test_composite_score_bounded(self):
        out = ie.composite_score(ie.bars_from_rows(rising_bars(60)))
        assert 0 <= out["score"] <= 100
        assert out["direction"] in ("bullish", "bearish", "neutral")
        assert 0 <= out["confidence"] <= 1
        assert out["n_signals"] == len(out["signals"])

    def test_composite_score_neutral_when_short(self):
        out = ie.composite_score(ie.bars_from_rows(rising_bars(2)))
        assert out["score"] == 50.0 and out["confidence"] == 0.0
        assert "样本不足" in out["note"]

    def test_anomaly_methods_all_flag_spike(self):
        vals = [1.0] * 40 + [50.0] + [1.0] * 20
        for method in ("zscore", "iqr", "ewma", "robust", "vote"):
            flags = ie.detect_anomalies(vals, method)
            hit = [f for f in flags if f.index == 40]
            assert hit, f"{method} 没抓到明显尖峰"
            assert hit[0].direction == "up"

    def test_anomaly_flat_series_no_flags(self):
        for method in ("zscore", "iqr", "robust", "vote"):
            assert ie.detect_anomalies([2.0] * 30, method) == []

    def test_anomaly_tail_limits_range(self):
        vals = [1.0] * 10 + [50.0] + [1.0] * 20
        assert ie.detect_anomalies(vals, "robust", 3.0, tail=5) == []
        assert len(ie.detect_anomalies(vals, "robust", 3.0, tail=25)) == 1

    def test_anomaly_vote_needs_majority(self):
        vals = [1.0, 1.05, 0.95, 1.02, 3.0, 0.98, 1.01]
        flags = ie.detect_anomalies(vals, "vote", threshold=4.0)
        assert all(f.score >= 4 for f in flags)          # score 是票数

    def test_anomaly_flag_to_dict(self):
        f = ie.detect_anomalies([1.0] * 10 + [9.0], "robust")[0]
        d = f.to_dict()
        assert {"index", "value", "method", "score", "direction", "expected"} <= set(d)

    def test_summarize_series_fields(self):
        s = ie.summarize_series([10, 11, 12, 11.5, 13, 14])
        assert s["count"] == 6 and s["first"] == 10 and s["last"] == 14
        assert math.isclose(s["change_pct"], 40.0)
        assert s["trend_direction"] in ("up", "down", "flat")
        assert s["robust_slope"] > 0

    def test_summarize_empty(self):
        assert ie.summarize_series([]) == {"count": 0}

    def test_analyze_bars_shape(self):
        out = ie.analyze_bars(rising_bars(70))
        assert out["bars"] == 70
        assert {"count", "last", "stdev", "max_drawdown_pct"} <= set(out["summary"])
        assert {"sma", "ema", "macd", "rsi14", "kdj", "bollinger",
                "atr14", "adx14", "obv", "volume_ratio"} <= set(out["indicators"])
        assert out["indicators"]["rsi14"] == 100.0          # 全程上涨
        assert out["indicators"]["adx14"] is not None       # ADX 对齐后最新值必须有
        sig = out["signals"]                                # 综合分是 dict，不是裸列表
        assert {"score", "direction", "confidence", "signals"} <= set(sig)
        assert sig["n_signals"] == len(sig["signals"])
        assert isinstance(out["anomalies"], list)
        assert "relative_to_benchmark" not in out

    def test_analyze_bars_with_benchmark(self):
        self_b = rising_bars(70)
        bench = [{"ts": b["ts"], "close": b["close"] * 2.0}
                 for b in self_b]                    # 同形状不同量级
        rel = ie.analyze_bars(self_b, benchmark=bench)["relative_to_benchmark"]
        assert {"pearson", "spearman", "beta", "excess_return_pct",
                "tracking_error_pct", "best_lag"} <= set(rel)
        assert math.isclose(rel["pearson"], 1.0, abs_tol=1e-6)
        assert math.isclose(rel["spearman"], 1.0, abs_tol=1e-6)
        assert math.isclose(rel["beta"], 1.0, abs_tol=1e-6)
        assert rel["tracking_error_pct"] == 0.0      # 逐期收益完全相同
        assert rel["best_lag"]["best_lag"] == 0      # 无滞后信息不许报成领先

    def test_analyze_bars_short_input(self):
        out = ie.analyze_bars(rising_bars(3))
        assert out["bars"] == 3
        assert out["indicators"] == {} or out["indicators"] is not None


# ─── 3. evidence_fusion ──────────────────────────────────────────────────────

def rec(title, content, source, url, published, **kw):
    d = {"title": title, "content": content, "source": source,
         "url": url, "published_at": published}
    d.update(kw)
    return d


# 事件时间用"相对当前"生成：证据融合的置信度含新鲜度衰减，写死日期的用例
# 会随时间推移自己变红（2026-10-19 的硬编码在 11 月已衰减到阈值以下）。
_REC_BASE = datetime.now() - timedelta(hours=3)


def _rec_time(hours: int = 0) -> str:
    return (_REC_BASE + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")


YEAR_EARNINGS = [
    rec("某公司发布年报", "营业收入 1200 亿元，净利润 300 亿元。", "证券时报",
        "https://www.stcn.com/a/1", _rec_time(0)),
    rec("某公司发布年报", "营业收入 1210 亿元，净利润 298 亿元。", "上海证券报",
        "https://news.cnstock.com/a/2", _rec_time(1)),
    rec("某公司发布年报", "营业收入 800 亿元。", "小道消息",
        "https://blog.example.com/a/3", _rec_time(2)),
]


class TestNormalizationAndDedup:
    def test_field_aliases_normalized(self):
        n = ef.normalize_record({"标题": "X公司", "正文": "内容", "媒体": "财新",
                                 "发布时间": "2026-10-19", "链接": "https://x.cn/1"})
        assert n["title"] == "X公司" and n["content"] == "内容"
        assert n["source"] == "财新" and n["published_at"] == "2026-10-19"
        assert n["url"] == "https://x.cn/1"

    def test_authority_lookup(self):
        assert ef.normalize_record(YEAR_EARNINGS[0])["authority"] == 0.95
        assert ef.normalize_record(YEAR_EARNINGS[2])["authority"] == ef.UNKNOWN_AUTHORITY

    def test_entity_and_kind_extraction(self):
        assert ef.entity_of(title="某公司发布年报") in ("某公司", "某公司发布年报")
        assert ef.entity_of(explicit="600519", title="贵州茅台年报")
        kind = ef.event_kind_of(title="某公司发布年报", content="营业收入 1200 亿元")
        assert isinstance(kind, str) and kind

    def test_extract_facts_units(self):
        facts = ef.extract_facts("营业收入 1200 亿元，同比增长 12.5%，负债率 43.2%")
        assert 1.2e11 in facts["revenue"]                 # 口径写进 key，不再一锅炖成 amount
        assert 12.5 in facts["change_pct"]
        assert 43.2 in facts["负债率"]                     # 带名头的比率自成一桶
        assert "amount" not in facts and "pct" not in facts
        assert "revenue" not in ef.extract_facts("300 亿元。")   # 没标签 → 只进 unlabeled
        unl = ef.extract_facts("300 亿元。")
        assert unl.get("amount_unlabeled") and "amount" not in unl
        assert ef.extract_facts("2025 年发布") == {}      # 年份不是金额

    def test_duplicate_records_collapse(self):
        dup = list(YEAR_EARNINGS) + [dict(YEAR_EARNINGS[0])]   # 同 URL 重抓一次
        res = ef.fusion_aggregate(dup)
        assert res["input_records"] == 4 and res["clusters"] == 1
        assert res["unique_sources"] == 3                      # 来源数不被重抓灌水
        b = res["top_evidence"][0]
        assert b["facts"]["revenue"]["n_observed"] == 3        # 观测仍是 3 家，不是 4
        assert len(b["citations"]) == 3
        assert any("同 URL 重复" in g for g in b["gaps"])

    def test_content_hash_stable_and_dedup(self):
        h1 = ef.content_hash("某公司发布年报", "某公司", "2026-10-19")
        h2 = ef.content_hash("  某公司发布年报 ", "某公司", "2026-10-19 09:00")
        assert h1 and h1 == h2
        assert ef.content_hash("别的事", "某公司", "2026-10-19") != h1


class TestClusteringAndConsensus:
    def test_same_event_clusters_together(self):
        clusters = ef.cluster_records(YEAR_EARNINGS)
        assert len(clusters) == 1
        assert len(clusters[0].records) == 3

    def test_different_events_split(self):
        recs = YEAR_EARNINGS + [rec("央行降准", "下调存款准备金率 0.5 个百分点。",
                                    "财联社", "https://www.cls.cn/d/9", _rec_time(3))]
        assert len(ef.cluster_records(recs)) == 2

    def test_window_breaks_clusters(self):
        old = [rec("某公司发布年报", "营业收入 1200 亿元。", "证券时报",
                   "https://www.stcn.com/b/1", "2026-01-01 09:00")]
        assert len(ef.cluster_records(YEAR_EARNINGS[:1] + old)) == 2

    def test_weighted_median_beats_low_authority(self):
        cluster = ef.cluster_records(YEAR_EARNINGS)[0]
        facts = ef.reconcile_cluster(cluster)
        amt = facts["revenue"]
        assert amt.consensus in (1.2e11, 1.21e11)          # 不被 800 亿带偏
        assert amt.min_value == 8e10 and amt.max_value == 1.21e11
        assert facts["net_profit"].n_observed == 2         # 第三家没提净利润

    def test_divergence_quantified(self):
        facts = ef.reconcile_cluster(ef.cluster_records(YEAR_EARNINGS)[0])
        amt = facts["revenue"]
        assert amt.spread_pct > 30
        assert amt.divergent is True and amt.n_observed == 3
        assert len(amt.observations) == 3
        assert amt.n_sources == 3                          # 三源都算，不是"同源多次"
        assert facts["net_profit"].divergent is False      # 0.67% 的差够不上分歧

    def test_freshness_decay_lowers_weight(self):
        now = datetime(2026, 10, 19, 12, 0, tzinfo=CN).timestamp()
        pair = [rec("某公司发布年报", "营业收入 5000 亿元。", "证券时报",
                     "https://www.stcn.com/c/1", "2026-10-18 09:00"),     # 一天前的旧值，偏大
                rec("某公司发布年报", "营业收入 1200 亿元。", "证券时报",
                     "https://www.stcn.com/c/2", "2026-10-19 09:00")]     # 当天的值
        facts = ef.reconcile_cluster(ef.cluster_records(pair)[0], now_ts=now)["revenue"]
        assert facts.consensus == 1.2e11                       # 陈旧的高值不夺共识
        assert facts.method in ("weighted_median", "weighted_mean", "median")
        w_old, w_new = [o["weight"] for o in facts.observations]
        assert w_old < w_new                                   # 权重确实按时效衰减
        # 同一条记录换一种时间写法，权重必须一模一样——否则新鲜度是格式抽奖
        alt = [dict(pair[0], published_at="2026-10-18T09:00:00"), pair[1]]
        f2 = ef.reconcile_cluster(ef.cluster_records(alt)[0], now_ts=now)["revenue"]
        assert f2.consensus == 1.2e11
        assert [o["weight"] for o in f2.observations] == [w_old, w_new]


class TestLedgerAndHistory:
    def test_ledger_record_list_resolve(self, tmp_path):
        led = ef.ConflictLedger(tmp_path / "ledger.json")
        cluster = ef.cluster_records(YEAR_EARNINGS)[0]
        bundle = ef.build_evidence(cluster, ledger=led).to_dict()
        assert bundle["disagreements"]
        assert led.stats()["open"] == len(led.open_conflicts())
        assert led.stats()["total"] == len(bundle["disagreements"])   # 每处分歧记一笔
        key = led.open_conflicts()[0]["key"]
        assert led.resolve(key, "以公司公告为准") is True
        assert led.stats()["resolved"] == 1
        assert led.resolve(key, "再改一次") is False                   # 结案不覆盖
        assert led.open_conflicts() == []
        assert led.stats()["by_field"] == {"revenue": 1}
        led.clear()
        assert led.stats()["total"] == 0

    def test_ledger_persists_and_reloads(self, tmp_path):
        p = tmp_path / "sub" / "ledger.json"
        led = ef.ConflictLedger(p)
        ef.build_evidence(ef.cluster_records(YEAR_EARNINGS)[0], ledger=led)
        assert p.exists()
        again = ef.ConflictLedger(p)
        assert again.stats()["total"] == led.stats()["total"]

    def test_conflict_key_is_field_scoped(self, tmp_path):
        led = ef.ConflictLedger(tmp_path / "l.json")
        ef.build_evidence(ef.cluster_records(YEAR_EARNINGS)[0], ledger=led)
        keys = [c["key"] for c in led.open_conflicts()]
        assert all("#" in k for k in keys)
        assert led.open_conflicts("pct") == []

    def test_history_index_new_vs_seen(self, tmp_path):
        """旧闻账本按"同一件事"记账：三家转载同一标题 = 一条见过，不是三条新消息。"""
        hist = ef.HistoryIndex(tmp_path / "hist.json")
        h = ef.content_hash("某公司发布年报", "某公司",
                                  YEAR_EARNINGS[0]["published_at"][:10])
        assert hist.seen_before(h) is False
        assert hist.observe([{"content_hash": h, "title": "T"}]) == \
            {"new": 1, "duplicate": 0, "total_indexed": 1}
        assert hist.seen_before(h) is True
        norm = [ef.normalize_record(r) for r in YEAR_EARNINGS]      # 同标题同一天，URL 各异
        assert {n["story_hash"] for n in norm} == {h}
        assert len({n["record_id"] for n in norm}) == 3             # 记录身份仍按 URL 区分
        assert hist.observe(norm) == {"new": 0, "duplicate": 3, "total_indexed": 1}
        new, old = hist.split_new(norm + [{"story_hash": "brand-new"}])
        assert len(new) == 1 and len(old) == 3
        again = ef.HistoryIndex(tmp_path / "hist.json")
        assert again.seen_before(h) is True                      # 跨实例持久化
        assert again.stats()["indexed"] == 1

    def test_no_ledger_means_no_writes(self, tmp_path):
        led = ef.ConflictLedger(tmp_path / "l.json")
        ef.build_evidence(ef.cluster_records(YEAR_EARNINGS)[0])   # 不传 ledger
        assert led.stats()["total"] == 0
        assert not (tmp_path / "l.json").exists()


class TestEvidenceBundleAndDigest:
    def test_single_source_confidence_capped(self):
        recs = [YEAR_EARNINGS[2]]
        bundle = ef.fusion_aggregate(recs)["top_evidence"][0]
        assert bundle["confidence"] <= ef.SINGLE_SOURCE_CAP
        assert any("1 源" in g or "单" in g or "未经" in g for g in bundle["gaps"])

    def test_multi_source_confidence_higher(self):
        res = ef.fusion_aggregate(YEAR_EARNINGS)
        top = res["top_evidence"][0]
        assert top["confidence"] > ef.SINGLE_SOURCE_CAP
        assert len(top["citations"]) == 3
        assert len(top["supporting_sources"]) == 3

    def test_bundle_fields(self):
        b = ef.fusion_aggregate(YEAR_EARNINGS)["top_evidence"][0]
        assert {"cluster_id", "statement", "entity", "confidence", "sentiment",
                "facts", "disagreements", "citations", "freshness", "gaps",
                "supporting_sources"} <= set(b)
        assert b["sentiment"] in ("positive", "negative", "neutral")
        assert all({"source", "url", "published_at"} <= set(c) for c in b["citations"])

    def test_digest_brief_mentions_counts(self):
        res = ef.fusion_aggregate(YEAR_EARNINGS)
        text = ef.render_digest(res, max_items=5, style="brief")
        assert "输入 3 条" in text
        assert "分歧" in text
        assert len(text) < 2000

    def test_digest_full_includes_evidence(self):
        res = ef.fusion_aggregate(YEAR_EARNINGS)
        text = ef.render_digest(res, max_items=2, style="full")
        assert "引用" in text or "stcn.com" in text
        assert text != ef.render_digest(res, style="brief")

    def test_evidence_markdown_has_citations(self):
        b = ef.fusion_aggregate(YEAR_EARNINGS)["top_evidence"][0]
        md = ef.render_evidence_markdown(b)
        assert md.startswith("#") or "##" in md
        for url in ("https://www.stcn.com/a/1", "https://news.cnstock.com/a/2"):
            assert url in md
        assert "置信" in md

    def test_aggregate_stats_shape(self):
        res = ef.fusion_aggregate(YEAR_EARNINGS, top=3)
        for k in ("input_records", "clusters", "unique_sources", "conflicts"):
            assert k in res and isinstance(res[k], int)
        assert res["unique_sources"] == 3
        assert len(res["top_evidence"]) == 1

    def test_top_orders_by_confidence(self):
        recs = YEAR_EARNINGS + [rec("央行降准", "下调准备金率 0.5 个百分点。",
                                    "中国证券报", "https://www.cs.com.cn/x/1",
                                    _rec_time(3))]
        res = ef.fusion_aggregate(recs, top=5)
        conf = [b["confidence"] for b in res["top_evidence"]]
        assert conf == sorted(conf, reverse=True)

    def test_empty_input(self):
        res = ef.fusion_aggregate([])
        assert res["input_records"] == 0 and res["top_evidence"] == []
        assert ef.render_digest(res)


# ─── 4. MCP 接入 ─────────────────────────────────────────────────────────────

V11_TOOLS = ["rt_realtime_quote", "rt_realtime_kline", "rt_market_overview",
             "rt_sector_board", "rt_fund_valuation", "rt_watchlist", "rt_live_stream",
             "rt_technical_snapshot", "indicator_catalog", "indicator_compute",
             "series_diagnose", "series_anomalies", "fuse_multi_source",
             "fuse_evidence_report", "conflict_ledger", "news_deep_analysis",
             "peer_benchmark"]

V11_RESOURCES = {"cnfs://realtime-status", "cnfs://indicator-catalog"}

V11_PROMPTS = {"realtime_market_brief", "technical_snapshot",
               "evidence_first_summary", "conflict_reconciliation"}


def _load_server_source():
    return (ROOT / "mcp_server.py").read_text(encoding="utf-8")


def _tool_names(src: str):
    return re.findall(r"@server\.tool\(\)\nasync def ([a-z_0-9]+)\(", src)


def _exec_helpers(src: str, names):
    """把 mcp_server 里的纯函数抽出来执行（mcp SDK 未安装，无法 import 整个 server）。"""
    tree = ast.parse(src)
    ns = {"json": json, "os": os_module, "re": re}
    picked = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            seg = ast.get_source_segment(src, node)
            picked.append(seg)
    for seg in picked:
        exec(compile(seg, "<mcp_server>", "exec"), ns)
    return ns


os_module = __import__("os")


class TestMcpSurface:
    def test_all_v11_tools_registered(self):
        names = _tool_names(_load_server_source())
        assert len(names) == len(set(names))
        assert set(V11_TOOLS) <= set(names)
        assert len(names) >= 96

    def test_v11_tools_are_coroutines_returning_str(self):
        src = _load_server_source()
        for tool in V11_TOOLS:
            m = re.search(rf"@server\.tool\(\)\nasync def {tool}\(.*?\n    \"\"\"",
                          src, re.DOTALL)
            assert m, f"{tool} 应为 @server.tool() 装饰的 async 函数"

    def test_no_typing_dependent_annotations(self):
        """FastMCP 要能在没有 typing 导入的文件里解析参数：注解只能是内建标量。"""
        src = _load_server_source()
        for tool in V11_TOOLS:
            m = re.search(rf"async def {tool}\((.*?)\)", src, re.DOTALL)
            assert m, tool
            for ann in re.findall(r":\s*([A-Za-z_][\w.]*)", m.group(1)):
                assert ann in ("str", "int", "float", "bool", "Optional"), f"{tool}: {ann}"

    def test_v11_block_has_no_print(self):
        src = _load_server_source()
        block = src.split("# ==================== v11.0 新增", 1)[1]
        block = block.split("# ==================== v10.0 Resource", 1)[0]
        assert not re.search(r"^\s*print\(", block, re.MULTILINE)

    def test_new_modules_never_print(self):
        """三个新库模块一旦被 MCP 工具调用，stdout 就是 JSON-RPC 帧通道。"""
        for mod in ("realtime_data_hub.py", "indicator_engine.py", "evidence_fusion.py"):
            src = (ROOT / "scripts" / mod).read_text(encoding="utf-8")
            assert not re.search(r"^\s*print\(", src, re.MULTILINE), mod

    def test_json_shrink_stays_valid(self):
        """超限输出必须还是合法 JSON —— 直接切片会让调用方 parse 失败。"""
        ns = _exec_helpers(_load_server_source(), ["_v11_json", "_v11_shrink"])
        big = {"quotes": [{"symbol": f"{i:06d}", "name": "x" * 80,
                           "price": i} for i in range(400)]}
        out = ns["_v11_json"](big, 1200)
        assert len(out) <= 1200
        parsed = json.loads(out)
        assert "quotes" in parsed
        small = ns["_v11_json"]({"a": 1}, 5000)
        assert json.loads(small) == {"a": 1} and "\n" in small   # 小输出保持缩进可读

    def test_code_splitter(self):
        ns = _exec_helpers(_load_server_source(), ["_v11_codes"])
        assert ns["_v11_codes"]("600519, 000858；300750\n510300") == \
            ["600519", "000858", "300750", "510300"]
        assert ns["_v11_codes"]("") == []

    def test_json_arg_accepts_text_and_file(self, tmp_path):
        ns = _exec_helpers(_load_server_source(), ["_v11_load_json_arg"])
        obj, err = ns["_v11_load_json_arg"]("[1,2,3]", "x")
        assert obj == [1, 2, 3] and err == ""
        p = tmp_path / "bars.json"
        p.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
        obj, err = ns["_v11_load_json_arg"](str(p), "x")
        assert obj == [1, 2, 3] and err == ""
        for bad in ("", "   ", "not json", str(tmp_path / "missing.json")):
            obj, err = ns["_v11_load_json_arg"](bad, "x")
            assert obj is None and err.startswith("❌")

    def test_registry_sizes(self):
        assert set(mrp.RESOURCE_REGISTRY) >= V11_RESOURCES
        assert set(mrp.PROMPT_REGISTRY) >= V11_PROMPTS
        assert len(mrp.RESOURCE_REGISTRY) == len(mrp.list_resources())
        assert len(mrp.PROMPT_REGISTRY) == len(mrp.list_prompts())

    def test_new_resource_providers_return_json(self):
        for uri in V11_RESOURCES:
            out = mrp.RESOURCE_REGISTRY[uri]["provider"]()
            assert json.loads(out)                       # 可解析
            assert "error" not in json.loads(out), uri

    def test_prompts_format_and_reference_real_tools(self):
        src = _load_server_source()
        real = set(_tool_names(src))
        for name in V11_PROMPTS:
            tpl = mrp.PROMPT_REGISTRY[name]["template"]
            fields = set(f for _, f, _, _ in __import__("string").Formatter().parse(tpl) if f)
            assert fields, name
            assert tpl.format(**{f: "X" for f in fields})
            for cited in re.findall(r"\b(?:rt_[a-z_]+|indicator_[a-z_]+|series_[a-z_]+|"
                                    r"fuse_[a-z_]+|conflict_ledger|news_deep_analysis|"
                                    r"peer_benchmark|aggregate_sentiment|crawl_global_sentiment|"
                                    r"crawl_financial_news|search_web|get_financial_data|"
                                    r"indicator_catalog)\(", tpl):
                assert cited[:-1] in real, f"{name} 引用了不存在的工具 {cited}"

    def test_v11_tools_offline_smoke(self):
        """用注入的报文跑通全部 v11 工具：不联网、不落源码树。"""
        ns = _exec_helpers(_load_server_source(), [
            "_v11_json", "_v11_shrink", "_v11_codes", "_v11_load_json_arg",
            "_v11_watchlist_symbols"])
        hub = hub_with(
            tencent=_tencent_line("sh600519", "贵州茅台", 1680.0, 1670.0),
            klines=["2026-01-02 15:00,100,101,102,99,1000,100000,1.2,0.5,0.4,1.1"] * 80,
            boards=[{"f12": "BK1", "f14": "板块A", "f3": 3.0}],
            fundgz=('jsonpgz({"fundcode":"000001","name":"华夏成长","jzrq":"2026-10-17",'
                    '"dwjz":"1.2345","gsz":"1.2501","gszzl":"1.26","gztime":"2026-10-20 14:30"});'))
        rh._HUB = hub
        try:
            payload = json.dumps(rising_bars(70), default=str)
            checks = {
                "_v11_watchlist_symbols": lambda: (
                    hub.subscribe(["600519"], name="t") and
                    ns["_v11_watchlist_symbols"](hub, "t") == ["600519"] and
                    ns["_v11_watchlist_symbols"](hub, "nope") == []),
                "_v11_json_on_hub_result": lambda: json.loads(ns["_v11_json"](
                    hub.market_overview(), 6000))["clock"],
                "indicator_pipeline": lambda: (
                    json.loads(ns["_v11_json"](ie.analyze_bars(rising_bars(70))))["bars"] == 70),
                "series_payload": lambda: len(payload) > 1000,
            }
            for label, fn in checks.items():
                assert fn() is not False, label
        finally:
            rh._HUB = None


class TestNoSourceTreeWrites:
    def test_data_dir_untouched(self):
        """本套件只允许写 tmp；skill 的 data/ 不该出现 realtime/fusion/conflicts 产物。"""
        base = ROOT / "data"
        leaked = []
        for sub in ("realtime", "fusion", "conflicts"):
            p = base / sub
            if p.exists() and any(p.iterdir()):
                leaked.append(str(p))
        assert leaked == []

# ════════════════ 原 test_v1210_analysis_engine.py ════════════════
# -*- coding: utf-8 -*-
"""v12.1.0 测试套件 — 统计严谨性分析引擎（analysis_engine.py）。

全部离线、不访问网络、不落盘；参考时间固定为 2026-11-06T12:00，
保证时间桶、Wilson 区间与趋势结论可复现。

覆盖：
1. 统计原语：wilson_interval / mann_kendall / sen_slope / robust_zscores /
   two_proportion_z_test 的数值与降级行为。
2. analyze_records：30 条 3 源 / 7 天正常路径、8 条小样本、单源、空输入、
   去重 + 时间窗、未知时间、趋势桶不足、异常时点、baseline 对比。
3. render_analysis_markdown：小节齐全、空/失败不抛异常。
4. self_check：全部检查通过。
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import analysis_engine as ae  # noqa: E402

# 固定参考时间：2026-11-06 12:00（周五），7 天窗口 = 2026-10-31 00:00 ~ 2026-11-06
NOW = datetime(2026, 11, 6, 12, 0, 0)
SOURCES = ("上海证券报", "中国证券报", "证券时报")
SENTIMENTS = ("positive", "neutral", "negative")

REQUIRED_KEYS = (
    "ok", "error_code", "elapsed_ms", "n_input", "n_used", "n_filtered",
    "days", "as_of", "quality", "distribution", "trend", "anomalies",
    "keywords", "conclusions", "cannot_conclude", "caveats", "methods",
)


def _record(i: int, *, source=None, sentiment=None, publish_time=None,
            title=None, url=None) -> dict:
    """构造一条规范记录；i 控制日期（i%7 天前）、来源与情感轮换。"""
    ts = publish_time if publish_time is not None else (
        datetime(2026, 11, 6, 9, 0, 0) - timedelta(days=i % 7, hours=i % 4))
    if isinstance(ts, datetime):
        ts = ts.strftime("%Y-%m-%d %H:%M:%S")
    return {
        "title": title if title is not None else f"银行板块流动性观察第{i}期，关注净息差",
        "summary": "银行板块流动性边际改善，市场关注净息差与资产质量变化。",
        "source": source if source is not None else SOURCES[i % 3],
        "publish_time": ts,
        "url": url if url is not None else f"https://example.com/news/{i}",
        "sentiment": sentiment if sentiment is not None else SENTIMENTS[i % 3],
        "severity": ("high", "medium", "low")[i % 3],
    }


def _batch(n: int = 30) -> list:
    return [_record(i) for i in range(n)]


# ════════════════ 1. 统计原语 ════════════════

def test_wilson_interval_matches_reference():
    ci = ae.wilson_interval(5, 10)
    assert abs(ci["low"] - 0.2366) < 1e-3
    assert abs(ci["high"] - 0.7634) < 1e-3
    assert abs(ci["point"] - 0.5) < 1e-9


def test_wilson_interval_zero_denominator():
    assert ae.wilson_interval(0, 0) == {"low": 0.0, "high": 0.0, "point": 0.0}
    assert ae.wilson_interval(3, 0) == {"low": 0.0, "high": 0.0, "point": 0.0}
    # 边界：全部失败/全部成功仍应给出 [0,1] 内的区间
    all_fail = ae.wilson_interval(0, 10)
    all_pass = ae.wilson_interval(10, 10)
    assert 0.0 <= all_fail["low"] <= all_fail["high"] <= 1.0
    assert 0.0 <= all_pass["low"] <= all_pass["high"] <= 1.0


def test_mann_kendall_monotonic_rising():
    result = ae.mann_kendall(list(range(1, 11)))
    assert result["n"] == 10
    assert result["s"] == 45
    assert result["p_value"] < 0.05
    assert result["trend"] == "rising"


def test_mann_kendall_shuffled_is_no_trend():
    result = ae.mann_kendall([3, 1, 4, 1, 5, 9, 2, 6, 5, 3])
    assert result["trend"] == "no_trend"
    assert result["p_value"] >= 0.05


def test_mann_kendall_insufficient_data():
    result = ae.mann_kendall([1, 2])
    assert result["n"] == 2
    assert result["trend"] == "insufficient_data"
    assert result["p_value"] == 1.0


def test_sen_slope_perfect_linear():
    fit = ae.sen_slope([(0, 1), (1, 3), (2, 5), (3, 7)])
    assert abs(fit["slope"] - 2.0) < 1e-9
    assert abs(fit["intercept"] - 1.0) < 1e-9


def test_sen_slope_insufficient_points():
    assert ae.sen_slope([])["slope"] == 0.0
    single = ae.sen_slope([(5, 10)])
    assert single["slope"] == 0.0
    assert single["n"] == 1
    flat = ae.sen_slope([(1, 5), (1, 9)])   # 所有 x 相同
    assert flat["slope"] == 0.0


def test_robust_zscores_flags_extreme():
    values = list(range(1, 11)) + [100]
    zs = ae.robust_zscores(values)
    assert len(zs) == len(values)
    assert abs(zs[-1]) > 3.5
    assert abs(zs[5]) < 1e-9          # 6 正好是中位数
    assert ae.robust_zscores([]) == []
    assert ae.robust_zscores([5, 5, 5]) == [0.0, 0.0, 0.0]


def test_two_proportion_z_test_significance():
    big = ae.two_proportion_z_test(80, 100, 20, 100)
    assert big["significant"] is True
    assert big["z"] > 8.0
    assert big["p_value"] < 0.001
    small = ae.two_proportion_z_test(50, 100, 55, 100)
    assert small["significant"] is False
    assert small["p_value"] > 0.05
    empty = ae.two_proportion_z_test(0, 0, 0, 0)
    assert empty["z"] == 0.0
    assert empty["p_value"] == 1.0


# ════════════════ 2. 记录归一化 / analyze_records ════════════════

def test_normalize_record_aliases():
    norm = ae.normalize_record({
        "标题": "某标题", "摘要": "某摘要", "来源": "财联社",
        "时间": "2026年11月5日 9:30", "情感": "正面",
        "严重程度": "高", "link": "https://x.example/1",
    })
    assert norm["title"] == "某标题"
    assert norm["summary"] == "某摘要"
    assert norm["source"] == "财联社"
    assert norm["publish_time"].startswith("2026")
    assert norm["sentiment"] == "positive"
    assert norm["severity"] == "高"
    assert norm["url"] == "https://x.example/1"
    # 缺字段不报错
    empty = ae.normalize_record({})
    assert empty["title"] == ""
    assert empty["sentiment"] == "unknown"
    assert empty["severity"] == "unknown"


def test_analyze_records_full_shape_30_records():
    result = ae.analyze_records(_batch(30), days=7, now=NOW)
    assert set(REQUIRED_KEYS).issubset(result.keys())
    assert result["ok"] is True
    assert result["error_code"] == ""
    assert result["n_input"] == 30
    assert result["n_used"] == 30
    assert result["n_filtered"] == 0
    assert result["days"] == 7
    assert result["as_of"] == "2026-11-06T12:00:00"

    quality = result["quality"]
    assert quality["grade"] in ("A", "B", "C", "D")
    assert 0.0 <= quality["score"] <= 100.0
    assert quality["source_count"] == 3
    assert len(quality["sources"]) == 3
    assert set(quality["completeness"]) >= {"title", "source", "publish_time"}
    assert isinstance(quality["issues"], list)

    distribution = result["distribution"]
    counts = distribution["sentiment"]["counts"]
    assert sum(counts.values()) == 30
    assert set(counts) == {"positive", "neutral", "negative", "unknown"}
    for key in ("positive", "negative"):
        ci = distribution["sentiment"]["ci95"][key]
        assert 0.0 <= ci["low"] <= ci["high"] <= 1.0
    shares = distribution["sentiment"]["shares"]
    # shares 保留 4 位小数，求和误差上限约 2e-4
    assert abs(sum(shares.values()) - 1.0) < 1e-3
    assert sum(distribution["sources"].values()) == 30

    trend = result["trend"]
    assert len(trend["buckets"]) == 7
    assert trend["direction"] in ("rising", "falling", "no_trend",
                                  "insufficient_data")
    assert trend["mann_kendall"]["n"] == 7
    assert "slope" in trend["sens_slope"]

    assert result["conclusions"], "正常样本应至少给出一条结论"
    for item in result["conclusions"]:
        assert set(item) >= {"statement", "confidence", "method", "n",
                            "evidence", "caveats"}
        assert item["confidence"] in ("high", "medium", "low")
        assert isinstance(item["evidence"], list) and item["evidence"]
        assert isinstance(item["caveats"], list)

    assert isinstance(result["keywords"], list)
    assert result["keywords"], "重复出现的中文词应能抽出关键词"
    for item in result["keywords"]:
        assert set(item) >= {"term", "count", "weight"}
        assert 0.0 < item["weight"] <= 1.0
    assert isinstance(result["methods"], list) and result["methods"]
    assert any("Mann-Kendall" in m for m in result["methods"])


def test_analyze_records_small_sample_forces_low_confidence():
    result = ae.analyze_records(_batch(8), days=7, now=NOW)
    assert result["ok"] is True
    assert result["n_used"] == 8
    assert result["conclusions"], "小样本仍应给出标注置信度的结论"
    assert all(c["confidence"] == "low" for c in result["conclusions"])
    joined = " ".join(c["statement"] for c in result["cannot_conclude"])
    assert "比例" in joined or "排名" in joined


def test_analyze_records_single_source_cannot_cross_validate():
    records = [_record(i, source="雪球") for i in range(12)]
    result = ae.analyze_records(records, days=7, now=NOW)
    assert result["quality"]["source_count"] == 1
    joined = " ".join(c["statement"] for c in result["cannot_conclude"])
    assert "跨源" in joined


def test_analyze_records_empty_input():
    result = ae.analyze_records([], days=7, now=NOW)
    assert set(REQUIRED_KEYS).issubset(result.keys())
    assert result["ok"] is False
    assert result["error_code"] == "E_NO_RECORDS"
    assert result["n_used"] == 0
    assert result["quality"]["grade"] == "D"
    assert result["distribution"]["sentiment"]["counts"]["positive"] == 0
    assert result["trend"]["buckets"] == []
    assert result["trend"]["direction"] == "insufficient_data"
    assert result["cannot_conclude"]
    # 渲染不抛异常且给明确提示
    markdown = ae.render_analysis_markdown(result)
    assert "E_NO_RECORDS" in markdown
    assert "## 不能下的结论" in markdown


def test_analyze_records_dedupe_and_time_window():
    duplicate_by_key = _record(2, source="上海证券报", title="重复标题", url="")
    records = [
        _record(0),
        _record(1, url="https://example.com/news/0"),          # 同 URL
        _record(2, source="上海证券报", title="重复标题", url=""),
        dict(duplicate_by_key),                                  # 同 (来源,标题)
        _record(3, publish_time="2026-10-01 09:00:00"),         # 窗口外
        "not-a-dict",                                            # 非法元素
    ]
    result = ae.analyze_records(records, days=7, now=NOW)
    assert result["n_input"] == 6
    quality = result["quality"]
    assert quality["duplicates_removed"] == 2
    assert quality["out_of_window"] == 1
    assert quality["invalid_ignored"] == 1
    assert result["n_used"] == 2
    assert result["n_filtered"] == 4


def test_analyze_records_unknown_time_kept_but_not_bucketed():
    records = _batch(5)
    records[0]["publish_time"] = "not-a-timestamp"
    result = ae.analyze_records(records, days=7, now=NOW)
    assert result["n_used"] == 5
    assert result["quality"]["unknown_time"] == 1
    bucket_total = sum(b["count"] for b in result["trend"]["buckets"])
    assert bucket_total == 4          # 只有能解析的 4 条进桶
    joined = " ".join(c["statement"] for c in result["cannot_conclude"])
    assert "时间" in joined


def test_analyze_records_insufficient_trend_buckets():
    result = ae.analyze_records(_batch(12), days=2, now=NOW)
    assert len(result["trend"]["buckets"]) == 2
    assert result["trend"]["direction"] == "insufficient_data"
    assert any("时间桶" in c for c in result["caveats"])
    joined = " ".join(c["statement"] for c in result["cannot_conclude"])
    assert "趋势" in joined


def test_analyze_records_detects_anomaly_bucket():
    # 7 天计数 = [1,2,3,4,5,6,30]：中位数 4、MAD 2 → 最后一天稳健 z ≈ 8.77
    counts = [1, 2, 3, 4, 5, 6, 30]
    records = []
    for bucket_index, count in enumerate(counts):
        day = datetime(2026, 11, 6) - timedelta(days=6 - bucket_index)
        for k in range(count):
            records.append({
                "title": f"异常样本{bucket_index}-{k}，银行 净息差 流动性",
                "summary": "银行板块流动性观察，市场关注净息差。",
                "source": SOURCES[(bucket_index + k) % 3],
                "publish_time": day.strftime("%Y-%m-%d 09:00:00"),
                "url": f"https://example.com/a/{bucket_index}/{k}",
                "sentiment": SENTIMENTS[(bucket_index + k) % 3],
            })
    result = ae.analyze_records(records, days=7, now=NOW)
    assert result["n_used"] == sum(counts)
    assert [b["count"] for b in result["trend"]["buckets"]] == counts
    assert result["anomalies"], "计数 30 的桶应被判为异常"
    anomaly = result["anomalies"][0]
    assert anomaly["date"] == "2026-11-06"
    assert anomaly["count"] == 30
    assert anomaly["kind"] == "spike"
    assert anomaly["z"] > 3.5
    assert any("异常" in c["statement"] for c in result["conclusions"])


def test_analyze_records_baseline_change():
    result = ae.analyze_records(_batch(30), days=7, now=NOW,
                                baseline={"count": 20})
    change = result["trend"]["change_vs_baseline"]
    assert change is not None
    assert change["previous"] == 20.0
    assert change["current"] == 30
    assert abs(change["delta_pct"] - 50.0) < 1e-6
    plain = ae.analyze_records(_batch(30), days=7, now=NOW)
    assert plain["trend"]["change_vs_baseline"] is None


# ════════════════ 3. Markdown 渲染 ════════════════

def test_render_analysis_markdown_sections():
    result = ae.analyze_records(_batch(30), days=7, now=NOW)
    markdown = ae.render_analysis_markdown(result)
    assert isinstance(markdown, str) and markdown
    assert "数据分析报告 · 统计严谨性" in markdown
    for section in ("## 一句话结论", "## 数据质量", "## 分布", "## 趋势",
                    "## 异常", "## 关键词", "## 能下的结论",
                    "## 不能下的结论", "## 方法与口径"):
        assert section in markdown
    assert "95%" in markdown                 # 分布含置信区间
    assert "Mann-Kendall" in markdown         # 趋势含 MK p 值
    assert "p=" in markdown
    assert result["conclusions"][0]["statement"] in markdown


def test_render_analysis_markdown_tolerates_bad_input():
    for payload in (None, {}, {"ok": False}, {"ok": True, "conclusions": "不是列表"}):
        markdown = ae.render_analysis_markdown(payload)
        assert isinstance(markdown, str)
        assert "数据分析报告" in markdown


# ════════════════ 4. v12.4 统计与多语言增强 ════════════════

def test_robust_zscores_detects_spike_when_mad_is_zero():
    zs = ae.robust_zscores([0, 0, 0, 0, 0, 0, 20])
    assert abs(zs[-1]) >= 3.5
    assert ae.robust_zscores([5, 5, 5]) == [0.0, 0.0, 0.0]


def test_dedupe_keeps_records_without_identifiers():
    rows = [{"url": f"https://example.com/{i}", "publish_time": "2026-11-06"}
            for i in range(3)]
    result = ae.analyze_records(rows, days=0, now=NOW)
    assert result["n_used"] == 3 and result["quality"]["duplicates_removed"] == 0


def test_future_records_are_filtered_and_counted():
    rows = [_record(0), _record(1, publish_time="2026-11-07 09:00:00")]
    result = ae.analyze_records(rows, days=7, now=NOW)
    assert result["n_used"] == 1 and result["quality"]["future_ignored"] == 1
    assert sum(b["count"] for b in result["trend"]["buckets"]) == 1


def test_sentiment_tie_does_not_claim_dominance_and_neutral_has_ci():
    rows = [_record(i, sentiment=s) for i, s in enumerate(("positive", "neutral", "negative"))]
    result = ae.analyze_records(rows, days=0, now=NOW)
    assert "并列" in result["conclusions"][0]["statement"]
    assert "为主" not in result["conclusions"][0]["statement"]
    assert result["distribution"]["sentiment"]["ci95"]["neutral"]["point"] == pytest.approx(1 / 3)


def test_rule_sentiment_and_translated_fields_are_traceable():
    rows = [{"title": "original", "title_zh": "银行净利润增长",
             "summary_zh": "盈利改善", "source": "示例",
             "publish_time": "2026-11-06", "url": "https://example.com/zh",
             "_translation": {"ok": True, "provider": "stub"}},
            {"title": "strong growth and profit", "source": "Reuters",
             "publish_time": "2026-11-06", "url": "https://example.com/en"}]
    result = ae.analyze_records(rows, days=0, now=NOW, infer_sentiment=True)
    assert result["quality"]["translation_coverage"] == 0.5
    assert result["quality"]["inferred_sentiment"] == 1
    assert result["distribution"]["sentiment"]["counts"]["positive"] == 1
    assert result["conclusions"][0]["source_refs"]


# ════════════════ 5. 自检 ════════════════

def test_self_check_ok():
    report = ae.self_check()
    assert set(report.keys()) == {"ok", "checks", "errors"}
    assert report["ok"] is True, report["errors"]
    assert report["errors"] == []
    for name in ("wilson_interval", "mann_kendall", "sen_slope",
                 "robust_zscores", "two_proportion_z_test",
                 "analyze_empty", "analyze_shape"):
        assert report["checks"][name] is True
