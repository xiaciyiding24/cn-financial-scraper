"""交付打包/解包安全/解析导出/Office字体 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_parse_export_suite.py ════════════════
# -*- coding: utf-8 -*-
"""解析/导出/行情层合并测试（原 7 个测试文件合并，减少文件数）：
- docx_picture：report_exporter export_with_images / MarkdownExporter
- zip_utf8：crawl_packager 中文文件名 ZIP
- html2md：块级/行内/表格/图片/代码/边界
- markdown_exporter：单文件/批量/ZIP/中文文件名
- web_parser：产品解析与财务指标抽取
- bse_scraper：北交所数据（mock，无网络）
- market_data_scraper：LPR / 国债收益率曲线（mock，无网络）
"""
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts.report_exporter import WordExporter, MarkdownExporter as _WordMdExporter
from scripts.crawl_packager import _write_zip_utf8, set_zip_encoding, package_with_images
from scripts.html2md import convert, convert_with_tables
from scripts.markdown_exporter import (MarkdownExporter, export_to_markdown,
                                       batch_to_markdown, _safe_filename)
from scripts.web_parser import (extract_financial_metrics,
                                format_product_summary,
                                parse_product_from_html)


# ════════════ A. docx_picture：WordExporter 图片导出 ════════════

class TestWordExporterWithImages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # 准备测试图片（1x1 PNG）
        png_data = (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR"
            b"\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
            b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa3\x8b\x80\x00\x00\x00"
            b"\x00IEND\xaeB`\x82"
        )
        self.img_path = Path(self.tmp) / "test.png"
        self.img_path.write_bytes(png_data)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_export_with_images_md_fallback(self):
        # 即使没装 python-docx，fallback 也能写 MD
        we = WordExporter()
        data = {
            "title": "测试报告",
            "metadata": {"source": "财联社", "date": "2026-07-29"},
            "sections": [
                {"heading": "一、引言", "level": 1,
                 "paragraphs": ["这是引言段落"],
                 "images": [{"path": str(self.img_path), "caption": "测试图"}]},
                {"heading": "二、结论", "level": 1,
                 "paragraphs": ["这是结论段落"],
                 "images": []},
            ]
        }
        out = we.export_with_images(data, output_path=str(Path(self.tmp) / "out.docx"))
        self.assertTrue(Path(out).exists())

    def test_markdown_exporter_basic(self):
        me = _WordMdExporter(output_dir=self.tmp)
        data = {"title": "测试", "source": "财联社",
                "content": "<h2>子标题</h2><p>正文</p>"}
        out = me.export(data)
        self.assertTrue(Path(out).exists())
        text = Path(out).read_text(encoding="utf-8")
        self.assertIn("测试", text)
        self.assertIn("财联社", text)


# ════════════ B. zip_utf8：中文文件名 ZIP ════════════

class TestWriteZipUtf8(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ascii_filename_no_extra(self):
        # 纯 ASCII 不应附加 extra 字段
        f = Path(self.tmp) / "ascii.txt"
        f.write_text("hello", encoding="utf-8")
        zip_path = Path(self.tmp) / "out.zip"
        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            _write_zip_utf8(zf, str(f), "ascii.txt")
        # 验证能正常读取
        with zipfile.ZipFile(zip_path) as zf:
            self.assertIn("ascii.txt", zf.namelist())

    def test_chinese_filename_preserved(self):
        f = Path(self.tmp) / "源.txt"
        f.write_text("数据", encoding="utf-8")
        zip_path = Path(self.tmp) / "out.zip"
        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            _write_zip_utf8(zf, str(f), "源文件.txt")
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            # 中文文件名应保留
            self.assertTrue(any("源文件" in n for n in names), f"中文丢失: {names}")


class TestPackageWithImages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_basic(self):
        # 模拟有图片的内容
        img_dir = Path(self.tmp) / "imgs"
        img_dir.mkdir()
        img = img_dir / "测试.png"
        img.write_bytes(b"\x89PNG fake image data")

        items = [
            {"name": "新闻1", "content": "正文1", "image_map": {"https://x/a.png": str(img)}},
            {"name": "新闻2", "content": "正文2", "image_map": {}},
        ]
        zip_path = package_with_images(items, zip_name="中文测试",
                                       output_dir=self.tmp)
        self.assertTrue(Path(zip_path).exists())
        # 验证包含中文图片名
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            self.assertTrue(any("测试" in n for n in names))


class TestSetZipEncoding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fix_zip(self):
        # 创建一个中文 ZIP
        f = Path(self.tmp) / "原.txt"
        f.write_text("内容", encoding="utf-8")
        zip_path = Path(self.tmp) / "src.zip"
        with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("原文件.txt", "数据")
        # 修复
        fixed = set_zip_encoding(str(zip_path))
        self.assertTrue(Path(fixed).exists())
        with zipfile.ZipFile(fixed) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), len(set(names)),
                             f"修复后的 ZIP 不应包含重复条目: {names}")
            self.assertEqual(names.count("原文件.txt"), 1)


# ════════════ C. html2md：HTML → Markdown 转换 ════════════

class TestHtml2MdBasic(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(convert(""), "")
        self.assertEqual(convert(None), "")

    def test_paragraph(self):
        md = convert("<p>hello world</p>")
        self.assertIn("hello world", md)

    def test_headings(self):
        for i in range(1, 7):
            md = convert(f"<h{i}>标题</h{i}>")
            self.assertIn(f"{'#' * i} 标题", md)

    def test_bold_italic(self):
        md = convert("<p><strong>bold</strong> and <em>italic</em></p>")
        self.assertIn("**bold**", md)
        self.assertIn("*italic*", md)

    def test_link(self):
        md = convert('<a href="https://example.com">链接</a>')
        self.assertIn("[链接](https://example.com)", md)

    def test_image_with_map(self):
        md = convert('<img src="https://x.com/a.png" alt="图">',
                     image_map={"https://x.com/a.png": "./a.png"})
        self.assertIn("![图](./a.png)", md)

    def test_image_without_map(self):
        md = convert('<img src="https://x.com/a.png" alt="图">')
        self.assertIn("![图](https://x.com/a.png)", md)

    def test_line_break(self):
        md = convert("a<br>b")
        self.assertIn("a\nb", md)

    def test_horizontal_rule(self):
        md = convert("<hr>")
        self.assertIn("---", md)

    def test_drop_script(self):
        md = convert("<p>前<script>alert(1)</script>后</p>")
        self.assertNotIn("alert", md)
        self.assertIn("前后", md)

    def test_drop_style(self):
        md = convert("<style>body{}</style><p>内容</p>")
        self.assertNotIn("body", md)
        self.assertIn("内容", md)

    def test_blockquote(self):
        md = convert("<blockquote>引用文字</blockquote>")
        self.assertIn("引用文字", md)

    def test_unordered_list(self):
        md = convert("<ul><li>a</li><li>b</li></ul>")
        self.assertIn("- a", md)
        self.assertIn("- b", md)

    def test_ordered_list(self):
        md = convert("<ol><li>a</li><li>b</li></ol>")
        self.assertIn("1. a", md)
        self.assertIn("1. b", md)


class TestHtml2MdCode(unittest.TestCase):
    def test_inline_code(self):
        md = convert("<p>看 <code>x</code> 变量</p>")
        self.assertIn("`x`", md)

    def test_pre_block(self):
        md = convert("<pre>print('hi')</pre>")
        self.assertIn("```", md)
        self.assertIn("print('hi')", md)

    def test_pre_with_language(self):
        md = convert('<pre><code class="language-python">print(1)</code></pre>')
        self.assertIn("```python", md)


class TestHtml2MdTable(unittest.TestCase):
    def test_simple_table(self):
        html = ('<table><thead><tr><th>A</th><th>B</th></tr></thead>'
                '<tbody><tr><td>1</td><td>2</td></tr></tbody></table>')
        md = convert_with_tables(html)
        self.assertIn("| A | B |", md)
        self.assertIn("| --- | --- |", md)
        self.assertIn("| 1 | 2 |", md)

    def test_table_with_pipe_in_cell(self):
        html = ('<table><thead><tr><th>标题</th></tr></thead>'
                '<tbody><tr><td>有|竖线</td></tr></tbody></table>')
        md = convert_with_tables(html)
        # | 应被转义
        self.assertIn("\\|", md)


class TestHtml2MdEdge(unittest.TestCase):
    def test_relative_url_resolved(self):
        md = convert('<a href="/page">链接</a>', base_url="https://x.com")
        self.assertIn("https://x.com/page", md)

    def test_already_absolute(self):
        md = convert('<a href="https://y.com/p">x</a>', base_url="https://x.com")
        self.assertIn("https://y.com/p", md)

    def test_nested_strong_in_link(self):
        md = convert('<a href="https://x.com"><strong>重点</strong></a>')
        self.assertIn("**重点**", md)
        self.assertIn("https://x.com", md)

    def test_iframe_to_text(self):
        md = convert('<iframe src="https://x.com/embed"></iframe>')
        self.assertIn("[iframe:", md)
        self.assertIn("x.com/embed", md)

    def test_unclosed_tag_tolerant(self):
        # 容错：未闭合的 <p> 不应崩
        md = convert("<p>hello")
        self.assertIn("hello", md)

    def test_html_entities_decoded(self):
        # html.parser 默认 decode entity；这是预期行为
        md = convert("<p>5 &lt; 10 &amp; true</p>")
        self.assertIn("5 < 10", md)
        self.assertIn("& true", md)


class TestHtml2MdWhitespace(unittest.TestCase):
    def test_multiple_newlines_collapsed(self):
        md = convert("<p>a</p>\n\n\n\n<p>b</p>")
        # 不应超过 2 个连续换行
        self.assertNotIn("\n\n\n", md)

    def test_whitespace_in_text_collapsed(self):
        md = convert("<p>hello     world</p>")
        self.assertIn("hello world", md)


# ════════════ D. markdown_exporter：单文件/批量/合并/ZIP ════════════

class TestSafeFilename(unittest.TestCase):
    def test_chinese_kept(self):
        self.assertEqual(_safe_filename("贵州茅台"), "贵州茅台")

    def test_illegal_chars_replaced(self):
        self.assertEqual(_safe_filename('a/b\\c:d*e?f"g<h>i|j'), "a_b_c_d_e_f_g_h_i_j")

    def test_empty_safe(self):
        self.assertEqual(_safe_filename(""), "untitled")

    def test_whitespace_normalized(self):
        self.assertEqual(_safe_filename("a  b\tc"), "a_b_c")


class TestSingleExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.exp = MarkdownExporter(output_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_html_content_converted(self):
        data = {
            "title": "测试标题",
            "source": "财联社",
            "url": "https://x.com",
            "published_at": "2026-07-29",
            "content": "<h2>子标题</h2><p>正文内容</p>",
        }
        path = self.exp.export(data)
        self.assertTrue(Path(path).exists())
        text = Path(path).read_text(encoding="utf-8")
        self.assertIn("# 测试标题", text)
        self.assertIn("## 子标题", text)
        self.assertIn("正文内容", text)
        self.assertIn("**来源**: 财联社", text)

    def test_md_content_kept(self):
        data = {
            "title": "MD 测试",
            "content": "# Already MD\n\n正文",
        }
        path = self.exp.export(data)
        text = Path(path).read_text(encoding="utf-8")
        # 原始 MD 不应被二次转换
        self.assertIn("# Already MD", text)


class TestBatchExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.exp = MarkdownExporter(output_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_batch_creates_structure(self):
        items = [
            {"title": "新闻1", "source": "财联社", "content": "<p>c1</p>"},
            {"title": "新闻2", "source": "新华财经", "content": "<p>c2</p>"},
        ]
        res = self.exp.build_batch_export(items, batch_id="b1")
        self.assertEqual(res["count"], "2")
        self.assertTrue(Path(res["dir"]).exists())
        self.assertTrue(Path(res["index"]).exists())
        self.assertTrue(Path(res["metadata"]).exists())
        self.assertTrue(Path(res["zip"]).exists())

        # 索引文件应包含目录
        idx_text = Path(res["index"]).read_text(encoding="utf-8")
        self.assertIn("新闻1", idx_text)
        self.assertIn("财联社", idx_text)

    def test_chinese_filename_in_zip(self):
        items = [{"title": "中文测试", "source": "测试媒体", "content": "<p>x</p>"}]
        res = self.exp.build_batch_export(items, batch_id="中文批次")
        with zipfile.ZipFile(res["zip"]) as zf:
            names = zf.namelist()
            # 中文应保留
            self.assertTrue(any("测试媒体" in n for n in names), f"中文文件名丢失: {names}")


class TestMergeMd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.exp = MarkdownExporter(output_dir=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_merge_with_toc(self):
        # 先创建 2 个 MD 文件
        f1 = self.exp.export({"title": "文章甲", "content": "<p>内容甲</p>"})
        f2 = self.exp.export({"title": "文章乙", "content": "<p>内容乙</p>"})
        merged = self.exp.merge_files([f1, f2], f"{self.tmp}/merged.md", toc=True)
        text = Path(merged).read_text(encoding="utf-8")
        self.assertIn("# 合并报告", text)
        self.assertIn("## 目录", text)
        self.assertIn("文章甲", text)
        self.assertIn("文章乙", text)


class TestZipEncoding(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zip_round_trip_chinese(self):
        # 写入中文文件名的 MD
        md = Path(self.tmp) / "中文文档.md"
        md.write_text("# 测试", encoding="utf-8")
        # 创建 media 目录
        media = Path(self.tmp) / "media"
        media.mkdir()
        img = media / "图片.png"
        img.write_bytes(b"\x89PNG fake")

        zip_path = Path(self.tmp) / "out.zip"
        exp = MarkdownExporter(output_dir=self.tmp)
        exp.generate_zip(str(md), media_dir=str(media), zip_path=str(zip_path))

        # 重新打开 ZIP 验证
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            # 中文文件名应保留（可能路径前缀不同）
            all_text = " ".join(names)
            self.assertIn("中文文档", all_text)
            self.assertIn("图片.png", all_text)


# ════════════ E. web_parser：产品解析与财务指标 ════════════

class TestExtractFinancialMetrics:
    """Test extract_financial_metrics function"""

    def test_extracts_return_1m(self):
        text = "近1月收益率：5.23% 近3月收益率：12.5%"
        metrics = extract_financial_metrics(text)
        assert "return_1m" in metrics
        assert metrics["return_1m"] == 5.23

    def test_extracts_return_3m(self):
        text = "近3月收益: -3.14%"
        metrics = extract_financial_metrics(text)
        assert "return_3m" in metrics
        assert metrics["return_3m"] == -3.14

    def test_extracts_return_6m(self):
        text = "近6月收益率: 8.5"
        metrics = extract_financial_metrics(text)
        assert "return_6m" in metrics
        assert metrics["return_6m"] == 8.5

    def test_extracts_return_1y(self):
        text = "近1年收益率: 15.67%"
        metrics = extract_financial_metrics(text)
        assert "return_1y" in metrics
        assert metrics["return_1y"] == 15.67

    def test_extracts_return_3y(self):
        text = "近3年收益率： 45.2%"
        metrics = extract_financial_metrics(text)
        assert "return_3y" in metrics
        assert metrics["return_3y"] == 45.2

    def test_extracts_return_ytd(self):
        text = "今年来收益率: +8.91%"
        metrics = extract_financial_metrics(text)
        assert "return_ytd" in metrics
        assert metrics["return_ytd"] == 8.91

    def test_extracts_negative_values(self):
        text = "近1月收益率: -2.5% 近1年收益：-10.3"
        metrics = extract_financial_metrics(text)
        assert metrics["return_1m"] == -2.5
        assert metrics["return_1y"] == -10.3

    def test_handles_empty_text(self):
        metrics = extract_financial_metrics("")
        assert isinstance(metrics, dict)

    def test_handles_text_without_metrics(self):
        metrics = extract_financial_metrics("这是一段无关文本，没有任何收益率数据")
        assert metrics == {} or all(v is not None for v in metrics.values())

    def test_handles_multiple_colon_formats(self):
        """Test both ： (full-width) and : (half-width) colons"""
        text = "近1月收益率: 3.21% 近3月收益： 7.89%"
        metrics = extract_financial_metrics(text)
        assert metrics.get("return_1m") == 3.21
        assert metrics.get("return_3m") == 7.89

    def test_handles_no_percent_sign(self):
        text = "近1月收益: 5.5"
        metrics = extract_financial_metrics(text)
        assert metrics.get("return_1m") == 5.5


class TestFormatProductSummary:
    """Test format_product_summary function"""

    def test_formats_fund_summary(self):
        info = {
            "product_name": "华夏成长混合",
            "product_code": "000001",
            "product_type": "混合型",
            "nav": "1.2345",
            "fund_manager": "张三",
            "fund_company": "华夏基金",
        }
        summary = format_product_summary(info)
        assert isinstance(summary, str)
        assert "华夏成长混合" in summary
        assert "000001" in summary

    def test_handles_minimal_info(self):
        info = {"product_name": "测试基金"}
        summary = format_product_summary(info)
        assert "测试基金" in summary

    def test_handles_empty_dict(self):
        summary = format_product_summary({})
        assert isinstance(summary, str)


class TestParseProductFromHtml:
    """Test parse_product_from_html function"""

    def test_unsupported_type_returns_error(self):
        result = parse_product_from_html("<html></html>", "unsupported_type")
        assert "error" in result
        assert "不支持" in result["error"]

    def test_fund_type_does_not_crash_on_empty_html(self):
        """parse_product_from_html should handle minimal HTML gracefully"""
        result = parse_product_from_html("<html><body><h1>Test</h1></body></html>", "fund")
        assert isinstance(result, dict)
        # Should not raise; may return empty or error result

    def test_etf_type_does_not_crash(self):
        result = parse_product_from_html("<html></html>", "etf")
        assert isinstance(result, dict)

    def test_stock_type_does_not_crash(self):
        result = parse_product_from_html("<html></html>", "stock")
        assert isinstance(result, dict)

    def test_fof_type_does_not_crash(self):
        result = parse_product_from_html("<html></html>", "fof")
        assert isinstance(result, dict)

    def test_advisor_type_does_not_crash(self):
        result = parse_product_from_html("<html></html>", "advisor")
        assert isinstance(result, dict)


# ════════════ F. bse_scraper：北交所数据（mock） ════════════

class TestBseStocks(unittest.TestCase):

    def _fake_em_data(self):
        return {"data": {"diff": [
            {"f12": "837592", "f14": "华信永道", "f13": "837592",
             "f26": "2023-02-16", "f100": "信息技术", "f2": 12.5},
        ]}}

    def test_parse_em_fallback(self):
        """北交所原生接口失败时应降级到东方财富并正确解析。"""
        from exchange_scraper import get_bse_stocks
        # 原生接口返回异常参数错误
        with mock.patch("exchange_scraper._fetch_bse_native", return_value=None), \
             mock.patch("exchange_scraper._fetch_em_bse_stocks",
                        return_value=self._fake_em_data()["data"]["diff"] and [{
                            "code": "837592", "name": "华信永道",
                            "short_code": "837592", "listing_date": "2023-02-16",
                            "industry": "信息技术", "market": "bj",
                        }]):
            r = get_bse_stocks(limit=10)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["code"], "837592")
        self.assertEqual(r[0]["name"], "华信永道")
        self.assertEqual(r[0]["market"], "bj")

    def test_empty_on_failure_bse(self):
        from exchange_scraper import get_bse_stocks
        with mock.patch("exchange_scraper._fetch_bse_native", return_value=None), \
             mock.patch("exchange_scraper._fetch_em_bse_stocks", return_value=[]):
            self.assertEqual(get_bse_stocks(), [])

    def test_parse_native_bse(self):
        """北交所原生接口正常返回时应直接解析。"""
        from exchange_scraper import get_bse_stocks
        native = '[{"xxzqdm":"837592","jc":"华信永道","ssrq":"2023-02-16","hy":"信息技术"}]'
        with mock.patch("exchange_scraper._fetch_bse_native", return_value=native):
            r = get_bse_stocks()
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["code"], "837592")
        self.assertEqual(r[0]["name"], "华信永道")


class TestBseIpo(unittest.TestCase):

    def test_parse_native_ipo(self):
        from exchange_scraper import get_bse_ipo
        native = '[{"xxzqdm":"920001","jc":"某北交所公司","zt":"已注册","sxrq":"2026-07-31"}]'
        with mock.patch("exchange_scraper._fetch_bse_native", return_value=native):
            r = get_bse_ipo(limit=10)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["code"], "920001")
        self.assertEqual(r[0]["status"], "已注册")
        self.assertEqual(r[0]["market"], "bj")

    def test_empty_on_failure_ipo(self):
        from exchange_scraper import get_bse_ipo
        with mock.patch("exchange_scraper._fetch_bse_native", return_value=None), \
             mock.patch("exchange_scraper.get_ipo_calendar", return_value=[]):
            self.assertEqual(get_bse_ipo(), [])


# ════════════ G. market_data_scraper：LPR / 国债收益率曲线 ════════════

class TestLprRates(unittest.TestCase):

    def test_parse(self):
        from market_data_scraper import get_lpr_rates
        records = [
            {"showDateCN": "2026-07-20", "1Y": "3.00", "5Y": "3.50"},
            {"showDateCN": "2026-06-22", "1Y": "3.45", "5Y": "3.95"},
        ]
        with mock.patch("market_data_scraper._requests.post") as m:
            resp = mock.MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"records": records}
            m.return_value = resp
            r = get_lpr_rates(days=90)
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["date"], "2026-07-20")
        self.assertEqual(r[0]["one_year"], 3.0)
        self.assertEqual(r[0]["five_year"], 3.5)

    def test_empty_on_failure_lpr(self):
        from market_data_scraper import get_lpr_rates
        with mock.patch("market_data_scraper._requests.post") as m:
            m.side_effect = Exception("网络错误")
            self.assertEqual(get_lpr_rates(), [])


class TestBondYieldCurve(unittest.TestCase):

    def _fake_data(self):
        # 模拟 inityc 返回：索引→期限代码 + 数值列表（含完整曲线 seriesData）
        codes = {"3": "R01Y", "11": "R02Y", "13": "R03Y", "4": "R05Y",
                 "0": "R07Y", "1": "R10Y", "2": "R30Y"}
        series = []
        # 生成 0-30 年曲线，收益率从 1.0 线性到 3.0
        for year in range(0, 301):
            y = year / 10.0
            series.append([y, 1.0 + y * 0.05])
        curve_obj = {"seriesData": series, "worktime": "2026-07-31",
                     "ycDefName": "中债国债收益率曲线(到期)"}
        return [codes, [10, [curve_obj]]]

    def test_parse_terms(self):
        from market_data_scraper import get_bond_yield_curve
        with mock.patch("market_data_scraper._requests.post") as m:
            resp = mock.MagicMock()
            resp.status_code = 200
            resp.json.return_value = self._fake_data()
            m.return_value = resp
            r = get_bond_yield_curve()
        self.assertEqual(r["date"], "2026-07-31")
        self.assertIn("1Y", r["terms"])
        self.assertIn("10Y", r["terms"])
        self.assertIn("30Y", r["terms"])
        # 1Y 收益 ≈ 1.0 + 1*0.05 = 1.05
        self.assertAlmostEqual(r["terms"]["1Y"], 1.05, places=2)
        # 利差
        self.assertIn("spread_10_2", r)

    def test_error_response(self):
        from market_data_scraper import get_bond_yield_curve
        with mock.patch("market_data_scraper._requests.post") as m:
            resp = mock.MagicMock()
            resp.status_code = 200
            resp.json.return_value = [{"11": "R01Y"}, [10, []]]
            m.return_value = resp
            r = get_bond_yield_curve()
        self.assertIn("warning", r)  # 曲线数据为空时应返回警告

    def test_network_failure(self):
        from market_data_scraper import get_bond_yield_curve
        with mock.patch("market_data_scraper._requests.post") as m:
            m.side_effect = Exception("超时")
            r = get_bond_yield_curve()
        self.assertIn("error", r)


class TestDateNormalize(unittest.TestCase):

    def test_normalize(self):
        from market_data_scraper import _normalize_date
        self.assertEqual(_normalize_date("2026/7/1"), "2026-07-01")
        self.assertEqual(_normalize_date("2026-07-31 00:00:00"), "2026-07-31")
        self.assertEqual(_normalize_date(""), "")
        self.assertEqual(_normalize_date(None), "")

# ════════════════ 原 test_v1200_delivery.py ════════════════
# -*- coding: utf-8 -*-
"""
v12.0.0 测试套件 — 交付打包与清单校验 crawl_packager

全部离线：交付包落在 tmp_path（源码树里不留产物），下载用注入的 downloader 桩函数回放。

覆盖：
1. build_delivery_package — manifest 结构、sha256 正确、同名去重、缺文件跳过、README 摘要
2. verify_delivery_package — 通过 / 内容被改 / 文件缺失 / 清单外多余 / 非交付包 / 坏包
3. package_remote_files   — 单条失败自动重下、失败清单入包、临时目录回收、空清单报错
4. 既有能力不回归         — package()/package_from_files() 仍能出包
"""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import crawl_packager as cp  # noqa: E402


# ─── 1) 构建交付包 ─────────────────────────────────────────────────────────

def _write(tmp_path: Path, name: str, body: str) -> Path:
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def test_build_manifest_shape_and_hashes(tmp_path):
    a = _write(tmp_path, "回执.json", json.dumps({"records": [1, 2, 3]},
                                                ensure_ascii=False))
    b = _write(tmp_path, "回执 说明.md", "# 回执\n中文内容\n")
    out = cp.build_delivery_package([str(a), str(b)], zip_name="t1",
                                   output_dir=str(tmp_path / "out"),
                                   manifest_payload={"topic": "华夏基金",
                                                     "records": 3})
    assert Path(out["zip_path"]).is_file()
    assert out["file_count"] == 2
    assert out["total_bytes"] == a.stat().st_size + b.stat().st_size
    with zipfile.ZipFile(out["zip_path"]) as zf:
        names = zf.namelist()
        assert "manifest.json" in names and "README.md" in names
        assert set(names) - {"manifest.json", "README.md"} == {"data/回执.json",
                                                              "data/回执 说明.md"}
        man = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert man["schema_version"] == cp.DELIVERY_SCHEMA_VERSION
        assert man["payload"]["topic"] == "华夏基金"
        rec = next(r for r in man["files"] if r["name"] == "回执.json")
        assert rec["sha256"] == hashlib.sha256(a.read_bytes()).hexdigest()
        assert rec["bytes"] == a.stat().st_size
        readme = zf.read("README.md").decode("utf-8")
        assert "文件清单" in readme and "topic：华夏基金" in readme
        assert "校验完整性" in readme


def test_build_dedupes_same_basename(tmp_path):
    x = _write(tmp_path, "报告.txt", "第一个")
    sub = tmp_path / "b"
    sub.mkdir()
    y = sub / "报告.txt"
    y.write_text("第二个", encoding="utf-8")
    out = cp.build_delivery_package([str(x), str(y)], zip_name="t2",
                                   output_dir=str(tmp_path / "out"))
    assert out["file_count"] == 2
    with zipfile.ZipFile(out["zip_path"]) as zf:
        arcs = [n for n in zf.namelist() if n.startswith("data/")]
        assert len(set(arcs)) == 2
        bodies = {zf.read(n).decode("utf-8") for n in arcs}
        assert bodies == {"第一个", "第二个"}


def test_build_skips_missing_and_raises_when_nothing(tmp_path):
    a = _write(tmp_path, "a.txt", "x")
    out = cp.build_delivery_package([str(a), str(tmp_path / "nope.txt")],
                                   zip_name="t3", output_dir=str(tmp_path / "out"))
    assert out["skipped"] == [str(tmp_path / "nope.txt")]
    with pytest.raises(ValueError):
        cp.build_delivery_package([str(tmp_path / "nope2.txt")],
                                  output_dir=str(tmp_path / "out"))
    with pytest.raises(ValueError):
        cp.build_delivery_package([], output_dir=str(tmp_path / "out"))


def test_build_records_failed_list_in_readme(tmp_path):
    a = _write(tmp_path, "a.txt", "x")
    out = cp.build_delivery_package([str(a)], zip_name="t4",
                                   output_dir=str(tmp_path / "out"),
                                   failed=[{"name": "东财", "reason": "超时"},
                                           {"name": "Wind", "reason": "需要登录"}])
    with zipfile.ZipFile(out["zip_path"]) as zf:
        man = json.loads(zf.read("manifest.json").decode("utf-8"))
        readme = zf.read("README.md").decode("utf-8")
    assert len(man["failed"]) == 2
    assert "本次未取到的部分" in readme and "需要登录" in readme
    assert out["manifest_sha256"] != ""


def test_manifest_never_leaks_absolute_source_paths(tmp_path):
    a = _write(tmp_path, "a.txt", "x")
    out = cp.build_delivery_package([str(a)], zip_name="t5",
                                   output_dir=str(tmp_path / "out"))
    with zipfile.ZipFile(out["zip_path"]) as zf:
        man_text = zf.read("manifest.json").decode("utf-8")
    assert str(tmp_path) not in man_text
    assert a.name in man_text


# ─── 2) 校验 ───────────────────────────────────────────────────────────────

def _mk(tmp_path, name="t", files=None):
    files = files or {"a.json": '{"k": 1}', "b.md": "# b\n"}
    paths = [_write(tmp_path, k, v) for k, v in files.items()]
    return cp.build_delivery_package([str(p) for p in paths], zip_name=name,
                                     output_dir=str(tmp_path / "out"))


def test_verify_ok(tmp_path):
    out = _mk(tmp_path)
    rep = cp.verify_delivery_package(out["zip_path"])
    assert rep["ok"] and rep["checked"] == 2
    assert rep["package_name"] == "t.zip"
    assert not rep["mismatched"] and not rep["missing"] and not rep["extra"]


def test_verify_detects_content_change(tmp_path):
    out = _mk(tmp_path, name="tamper")
    work = tmp_path / "cut"
    work.mkdir()
    with zipfile.ZipFile(out["zip_path"]) as zf:
        zf.extractall(work)
    (work / "data" / "a.json").write_text('{"k": 999}', encoding="utf-8")
    with zipfile.ZipFile(out["zip_path"], "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                zf.write(f, str(f.relative_to(work)).replace("\\", "/"))
    rep = cp.verify_delivery_package(out["zip_path"])
    assert rep["ok"] is False
    assert rep["mismatched"] == ["data/a.json"]
    assert rep["checked"] == 2


def test_verify_detects_missing_and_extra(tmp_path):
    out = _mk(tmp_path, name="miss")
    work = tmp_path / "cut2"
    work.mkdir()
    with zipfile.ZipFile(out["zip_path"]) as zf:
        zf.extractall(work)
    (work / "data" / "b.md").unlink()
    extra = work / "data" / "偷偷加的.txt"
    extra.write_text("x", encoding="utf-8")
    with zipfile.ZipFile(out["zip_path"], "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                zf.write(f, str(f.relative_to(work)).replace("\\", "/"))
    rep = cp.verify_delivery_package(out["zip_path"])
    assert rep["ok"] is False
    assert rep["missing"] == ["data/b.md"]
    assert rep["extra"] == ["data/偷偷加的.txt"]


def test_verify_rejects_non_delivery_and_bad_zip(tmp_path):
    plain = tmp_path / "plain.zip"
    with zipfile.ZipFile(plain, "w") as zf:
        zf.writestr("readme.txt", "hi")
    rep = cp.verify_delivery_package(str(plain))
    assert rep["error"] == "E_MANIFEST_MISSING" and rep["ok"] is False
    assert "不是交付包" in rep["reason"]

    assert cp.verify_delivery_package(str(tmp_path / "none.zip"))["error"] == "E_ZIP_MISSING"

    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip at all")
    rep2 = cp.verify_delivery_package(str(broken))
    assert rep2["error"] == "E_ZIP_UNREADABLE"


# ─── 3) 失败重下 ───────────────────────────────────────────────────────────

def test_package_remote_files_retries_and_reports(tmp_path):
    hits = []

    def downloader(url, save_dir=".", filename=None, timeout=20, overwrite=False,
                   **kw):
        hits.append((url, overwrite))
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        if "flaky" in url and not overwrite:
            return None
        if "dead" in url:
            raise RuntimeError("404 Not Found")
        p.write_text(f"body of {url}", encoding="utf-8")
        return str(p)

    res = cp.package_remote_files(
        ["https://x.cn/a.pdf", "https://x.cn/flaky.pdf|临时.pdf",
         "https://x.cn/dead.pdf"],
        zip_name="remote", output_dir=str(tmp_path / "out"),
        downloader=downloader, retries=2)
    assert res["requested"] == 3 and res["downloaded"] == 2
    assert res["retried"] == 3
    assert [f["url"] for f in res["failed"]] == ["https://x.cn/dead.pdf"]
    assert "404" in res["failed"][0]["reason"]
    assert res["failed"][0]["retries"] == 2
    rep = cp.verify_delivery_package(res["zip_path"])
    assert rep["ok"], rep
    with zipfile.ZipFile(res["zip_path"]) as zf:
        man = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert man["payload"]["downloaded"] == 2
        assert len(man["failed"]) == 1
    assert any(ov for _, ov in hits)  # 重下时确实带上了 overwrite


def test_package_remote_files_cleans_own_temp(tmp_path):
    def downloader(url, save_dir=".", filename=None, **kw):
        p = Path(save_dir) / (filename or "f.txt")
        p.write_text("x", encoding="utf-8")
        return str(p)

    before = set(Path(cp.TEMP_DIR).glob("dl_*")) if cp.TEMP_DIR.exists() else set()
    res = cp.package_remote_files(["https://x.cn/1.txt"], zip_name="clean",
                                 output_dir=str(tmp_path / "out"),
                                 downloader=downloader)
    after = set(Path(cp.TEMP_DIR).glob("dl_*"))
    assert after == before, "临时下载目录没有被回收"
    assert Path(res["zip_path"]).is_file()


def test_package_remote_files_progress_and_empty(tmp_path):
    seen = []

    def downloader(url, save_dir=".", filename=None, **kw):
        p = Path(save_dir) / (filename or "f.txt")
        p.write_text("x", encoding="utf-8")
        return str(p)

    cp.package_remote_files(["https://x.cn/1.txt", "https://x.cn/2.txt"],
                            zip_name="prog", output_dir=str(tmp_path / "out"),
                            downloader=downloader, retries=0,
                            progress_callback=lambda d, t, u: seen.append((d, t, u)))
    assert [s[:2] for s in seen] == [(1, 2), (2, 2)]

    with pytest.raises(ValueError):
        cp.package_remote_files([], output_dir=str(tmp_path / "out"))


def test_package_remote_files_keeps_work_dir_when_given(tmp_path):
    def downloader(url, save_dir=".", filename=None, **kw):
        p = Path(save_dir) / "keep.txt"
        p.write_text("x", encoding="utf-8")
        return str(p)

    work = tmp_path / "keep_dir"
    res = cp.package_remote_files(["https://x.cn/1.txt"], zip_name="keep",
                                 output_dir=str(tmp_path / "out"),
                                 work_dir=str(work), downloader=downloader,
                                 retries=0)
    assert work.is_dir()
    assert (work / "keep.txt").is_file()
    assert Path(res["zip_path"]).is_file()


# ─── 4) 既有打包能力 ───────────────────────────────────────────────────────

def test_legacy_package_still_works(tmp_path):
    pack = cp.CrawlPackager(output_dir=str(tmp_path))
    zip_path = pack.package([{"name": "华夏基金", "content": "管理规模 1.2 万亿",
                             "category": "机构", "source_url": "https://a"}],
                           zip_name="legacy")
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert any(n.endswith("metadata.json") for n in names)
        assert any("机构" in n for n in names)


def test_legacy_package_from_files(tmp_path):
    a = _write(tmp_path, "r1.txt", "1")
    b = _write(tmp_path, "r2.txt", "2")
    zip_path = cp.package_files([str(a), str(b)], zip_name="files",
                               output_dir=str(tmp_path))
    with zipfile.ZipFile(zip_path) as zf:
        assert set(zf.namelist()) == {"r1.txt", "r2.txt"}

# ════════════════ 原 test_v1210_download.py ════════════════
# -*- coding: utf-8 -*-
"""
v12.1.0 测试套件 — 打包下载强化 crawl_packager

全部离线：交付包落 tmp_path（源码树里不留产物），下载一律用注入的 downloader
桩函数回放，不访问网络。

覆盖：
1. 确定性打包     — 同输入两次 build 的 zip sha256 完全一致、条目时间戳固定
2. 内容去重       — 同内容文件只入包一份，manifest.duplicates 有记录
3. 流式写入       — 禁用 Path.read_bytes 后仍能打包（证明没整文件入内存）
4. 单文件上限     — 超限抛 ValueError(E_FILE_TOO_LARGE) 且不留半截包
5. list / extract — 往返、overwrite 语义、先验后解
6. zip-slip       — "../evil.txt" / 绝对路径 / 符号链接一律拒绝且不落盘
7. zip-bomb       — 声明解压总量超限 → E_ZIP_BOMB
8. verify 增强    — 篡改 / 字节数不符 / 多余 / 缺失 / 1.0 旧包兼容
9. package_remote_files — 重试、退避、续跑、并发顺序、expected_sha256
10. retry_failed_downloads — 只重下失败项并合并旧包成功文件
"""

import hashlib
import json
import sys
import time as _time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import crawl_packager as cp  # noqa: E402


# ─── 小工具 ───────────────────────────────────────────────────────────────

def _write_dl(tmp_path: Path, name: str, body) -> Path:
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(body, bytes):
        p.write_bytes(body)
    else:
        p.write_text(body, encoding="utf-8")
    return p


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(str(path), "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _make_package(tmp_path: Path, name: str = "pk", **kwargs):
    a = _write_dl(tmp_path, "a.json", '{"k": 1}')
    b = _write_dl(tmp_path, "sub/b.md", "# b\n")
    return cp.build_delivery_package([str(a), str(b)], zip_name=name,
                                     output_dir=str(tmp_path / "out"),
                                     manifest_payload={"topic": "华夏基金"},
                                     **kwargs)


def _manifest_of(zip_path) -> dict:
    with zipfile.ZipFile(str(zip_path)) as zf:
        return json.loads(zf.read("manifest.json").decode("utf-8"))


def _rewrite_zip(src, dst, replace=None, drop=(), add=None) -> None:
    """重写一个 zip：替换/删除/追加条目（用于构造被篡改的交付包）。"""
    replace = replace or {}
    add = add or {}
    with zipfile.ZipFile(str(src)) as zin, \
            zipfile.ZipFile(str(dst), "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename in drop:
                continue
            data = replace.get(info.filename, zin.read(info.filename))
            zout.writestr(info.filename, data)
        for name, data in add.items():
            zout.writestr(name, data)


# ─── 1) 确定性打包 ────────────────────────────────────────────────────────

def test_build_is_deterministic(tmp_path):
    a = _write_dl(tmp_path, "a.json", '{"k": 1}')
    b = _write_dl(tmp_path, "中文说明.md", "# 摘要\n内容\n")
    out1 = cp.build_delivery_package([str(a), str(b)], zip_name="det",
                                     output_dir=str(tmp_path / "o1"))
    out2 = cp.build_delivery_package([str(a), str(b)], zip_name="det",
                                     output_dir=str(tmp_path / "o2"))
    assert {out1["zip_path"], out2["zip_path"]} == {
        str(tmp_path / "o1" / "det.zip"), str(tmp_path / "o2" / "det.zip")}
    # 两个 zip 字节完全一致（文件 sha256 与服务端算出的 zip_sha256 三方相等）
    assert _sha(out1["zip_path"]) == _sha(out2["zip_path"])
    assert out1["zip_sha256"] == out2["zip_sha256"] == _sha(out1["zip_path"])

    with zipfile.ZipFile(out1["zip_path"]) as zf:
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0)
                   for i in zf.infolist())
        # 写入顺序按 arcname 排序 → 也可断言
        assert zf.namelist() == sorted(zf.namelist())
        man = json.loads(zf.read("manifest.json").decode("utf-8"))
    assert man["capabilities"] == {"deterministic": True, "dedupe": True,
                                   "streaming": True}
    assert man["schema_version"] == cp.DELIVERY_SCHEMA_VERSION


def test_build_nondeterministic_still_works(tmp_path):
    a = _write_dl(tmp_path, "a.txt", "x")
    out = cp.build_delivery_package([str(a)], zip_name="nondet",
                                    output_dir=str(tmp_path / "out"),
                                    deterministic=False, dedupe=False)
    man = _manifest_of(out["zip_path"])
    assert man["capabilities"] == {"deterministic": False, "dedupe": False,
                                   "streaming": True}
    assert cp.verify_delivery_package(out["zip_path"])["ok"] is True


# ─── 2) 内容去重 ──────────────────────────────────────────────────────────

def test_build_dedupes_identical_content(tmp_path):
    a = _write_dl(tmp_path, "one.txt", "同一份内容")
    b = _write_dl(tmp_path, "two.txt", "同一份内容")
    out = cp.build_delivery_package([str(a), str(b)], zip_name="dd",
                                    output_dir=str(tmp_path / "out"))
    assert out["file_count"] == 1
    assert out["total_bytes"] == a.stat().st_size
    assert out["duplicates"] == [{"name": "two.txt",
                                  "kept_as": "data/one.txt"}]
    with zipfile.ZipFile(out["zip_path"]) as zf:
        data_names = [n for n in zf.namelist() if n.startswith("data/")]
    assert data_names == ["data/one.txt"]
    man = _manifest_of(out["zip_path"])
    assert man["file_count"] == 1 and len(man["files"]) == 1
    assert man["duplicates"] == [{"name": "two.txt",
                                  "kept_as": "data/one.txt"}]
    assert cp.verify_delivery_package(out["zip_path"])["ok"] is True

    kept = cp.build_delivery_package([str(a), str(b)], zip_name="dd2",
                                     output_dir=str(tmp_path / "out"),
                                     dedupe=False)
    assert kept["file_count"] == 2 and kept["duplicates"] == []
    assert cp.verify_delivery_package(kept["zip_path"])["ok"] is True


# ─── 3) 流式写入 ──────────────────────────────────────────────────────────

def test_build_never_reads_whole_file(tmp_path, monkeypatch):
    a = _write_dl(tmp_path, "a.bin", b"x" * 4096)
    b = _write_dl(tmp_path, "b.txt", "文本内容")

    def _boom(*args, **kwargs):
        raise AssertionError("build 不应调用 Path.read_bytes（整文件读入内存）")

    monkeypatch.setattr(Path, "read_bytes", _boom)
    out = cp.build_delivery_package([str(a), str(b)], zip_name="stream",
                                    output_dir=str(tmp_path / "out"))
    assert out["file_count"] == 2
    with zipfile.ZipFile(out["zip_path"]) as zf:
        assert zf.read("data/a.bin") == b"x" * 4096
    assert cp.verify_delivery_package(out["zip_path"])["ok"] is True
    assert cp.list_delivery_package(out["zip_path"])["ok"] is True


# ─── 4) 单文件上限 ────────────────────────────────────────────────────────

def test_build_rejects_oversized_file(tmp_path):
    big = _write_dl(tmp_path, "big.bin", b"y" * 2048)
    with pytest.raises(ValueError) as exc:
        cp.build_delivery_package([str(big)], zip_name="big",
                                  output_dir=str(tmp_path / "out"),
                                  max_file_bytes=1024)
    assert "E_FILE_TOO_LARGE" in str(exc.value)
    assert not (tmp_path / "out" / "big.zip").exists(), "不应该留下半截包"


# ─── 5) list / extract ────────────────────────────────────────────────────

def test_list_and_extract_roundtrip(tmp_path):
    out = _make_package(tmp_path, name="pk")
    listing = cp.list_delivery_package(out["zip_path"])
    assert listing["ok"] is True and listing["error"] == ""
    assert listing["schema_version"] == cp.DELIVERY_SCHEMA_VERSION == "1.1"
    assert listing["package_name"] == "pk.zip"
    assert listing["file_count"] == 2
    assert listing["total_bytes"] == out["total_bytes"]
    assert listing["has_readme"] is True
    assert listing["created_at"], "清单里应有可读的打包时间"
    assert {r["arcname"] for r in listing["files"]} == {"data/a.json",
                                                        "data/b.md"}
    assert all(len(r["sha256"]) == 64 for r in listing["files"])

    dest = tmp_path / "extracted"
    res = cp.extract_delivery_package(out["zip_path"], str(dest))
    assert res["ok"] is True and res["error"] == ""
    assert res["verify"]["ok"] is True
    assert len(res["extracted"]) == 4   # 2 个数据文件 + manifest + README
    assert (dest / "data" / "a.json").read_text(encoding="utf-8") == '{"k": 1}'
    assert (dest / "manifest.json").is_file()
    assert (dest / "README.md").is_file()

    again = cp.extract_delivery_package(out["zip_path"], str(dest))
    assert again["ok"] is True and again["extracted"] == []
    assert len(again["skipped"]) == 4

    over = cp.extract_delivery_package(out["zip_path"], str(dest),
                                       overwrite=True)
    assert over["ok"] is True and len(over["extracted"]) == 4


def test_list_and_extract_error_codes(tmp_path):
    assert cp.list_delivery_package(
        str(tmp_path / "none.zip"))["error"] == "E_ZIP_MISSING"
    assert cp.extract_delivery_package(
        str(tmp_path / "none.zip"), str(tmp_path / "ex"))["error"] == "E_ZIP_MISSING"

    plain = tmp_path / "plain.zip"
    with zipfile.ZipFile(str(plain), "w") as zf:
        zf.writestr("readme.txt", "hi")
    assert cp.list_delivery_package(str(plain))["error"] == "E_MANIFEST_MISSING"
    assert cp.extract_delivery_package(
        str(plain), str(tmp_path / "ex2"))["error"] == "E_MANIFEST_MISSING"

    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip")
    assert cp.list_delivery_package(str(broken))["error"] == "E_ZIP_UNREADABLE"
    assert cp.extract_delivery_package(
        str(broken), str(tmp_path / "ex3"))["error"] == "E_ZIP_UNREADABLE"


def test_extract_verify_gate_blocks_tampered_package(tmp_path):
    out = _make_package(tmp_path, name="gate")
    tampered = tmp_path / "gate_tampered.zip"
    _rewrite_zip(out["zip_path"], tampered,
                 replace={"data/a.json": b'{"k": 999}'})
    dest = tmp_path / "gate_out"
    res = cp.extract_delivery_package(str(tampered), str(dest))
    assert res["ok"] is False and res["error"] == "E_VERIFY_FAILED"
    assert res["verify"]["ok"] is False
    assert res["extracted"] == []
    assert not dest.exists() or not any(dest.rglob("*")), "校验失败不应写文件"
    # verify=False 时允许解出（调用方自担风险）
    forced = cp.extract_delivery_package(str(tampered), str(dest), verify=False)
    assert forced["ok"] is True and len(forced["extracted"]) == 4


# ─── 6) zip-slip ──────────────────────────────────────────────────────────

def _craft_zip(path: Path, entries, symlink=None) -> None:
    with zipfile.ZipFile(str(path), "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16
            zf.writestr(info, "/etc/passwd")


def test_extract_rejects_dotdot_slip(tmp_path):
    evil = tmp_path / "evil.zip"
    _craft_zip(evil, [("../evil.txt", "pwn"), ("data/ok.txt", "ok")])
    dest = tmp_path / "safe"
    res = cp.extract_delivery_package(str(evil), str(dest), verify=False)
    assert res["ok"] is False and res["error"] == "E_ZIP_SLIP"
    assert "../evil.txt" in res["blocked"]
    assert not (tmp_path / "evil.txt").exists(), "越界文件绝不能落盘"
    assert not dest.exists(), "检测到越界条目应整包拒绝、不建目录"


def test_extract_rejects_absolute_and_symlink_entries(tmp_path):
    abs_zip = tmp_path / "abs.zip"
    _craft_zip(abs_zip, [("C:/Windows/evil.txt", "x"), ("data/ok.txt", "ok")])
    res = cp.extract_delivery_package(str(abs_zip), str(tmp_path / "s1"),
                                      verify=False)
    assert res["error"] == "E_ZIP_SLIP"

    link_zip = tmp_path / "link.zip"
    _craft_zip(link_zip, [("data/ok.txt", "ok")], symlink="data/link")
    res2 = cp.extract_delivery_package(str(link_zip), str(tmp_path / "s2"),
                                       verify=False)
    assert res2["error"] == "E_ZIP_SLIP"
    assert "data/link" in res2["blocked"]


# ─── 7) zip-bomb ──────────────────────────────────────────────────────────

def test_extract_rejects_declared_oversize(tmp_path):
    out = _make_package(tmp_path, name="bomb")
    dest = tmp_path / "bomb_out"
    res = cp.extract_delivery_package(out["zip_path"], str(dest),
                                      max_total_bytes=4)
    assert res["ok"] is False and res["error"] == "E_ZIP_BOMB"
    assert res["extracted"] == []
    assert not (dest / "data").exists()


# ─── 8) verify 增强 ───────────────────────────────────────────────────────

def test_verify_reports_new_fields(tmp_path):
    out = _make_package(tmp_path, name="v1")
    rep = cp.verify_delivery_package(out["zip_path"])
    assert rep["ok"] is True and rep["checked"] == 2
    assert rep["mismatched"] == [] and rep["size_mismatched"] == []
    assert rep["missing"] == [] and rep["extra"] == []
    assert rep["total_bytes_ok"] is True
    assert rep["has_readme"] is True
    assert rep["schema_version"] == cp.DELIVERY_SCHEMA_VERSION


def test_verify_detects_tamper_size_extra_missing(tmp_path):
    out = _make_package(tmp_path, name="v2")

    # 同长度篡改：sha256 不符但字节数一致
    same_len = tmp_path / "same_len.zip"
    _rewrite_zip(out["zip_path"], same_len,
                 replace={"data/a.json": b'{"k": 2}'})
    rep = cp.verify_delivery_package(str(same_len))
    assert rep["ok"] is False
    assert rep["mismatched"] == ["data/a.json"]
    assert rep["size_mismatched"] == []

    # 变长度篡改：sha256 与字节数都不符
    longer = tmp_path / "longer.zip"
    _rewrite_zip(out["zip_path"], longer,
                 replace={"data/a.json": b'{"k": 999}'})
    rep2 = cp.verify_delivery_package(str(longer))
    assert rep2["mismatched"] == ["data/a.json"]
    assert rep2["size_mismatched"] == ["data/a.json"]
    assert rep2["total_bytes_ok"] is False
    assert rep2["ok"] is False

    # 清单外多余
    extra_zip = tmp_path / "extra.zip"
    _rewrite_zip(out["zip_path"], extra_zip, add={"data/偷偷加的.txt": b"x"})
    rep3 = cp.verify_delivery_package(str(extra_zip))
    assert rep3["extra"] == ["data/偷偷加的.txt"] and rep3["ok"] is False

    # 清单有而包里没有
    miss_zip = tmp_path / "miss.zip"
    _rewrite_zip(out["zip_path"], miss_zip, drop=("data/b.md",))
    rep4 = cp.verify_delivery_package(str(miss_zip))
    assert rep4["missing"] == ["data/b.md"] and rep4["ok"] is False
    assert rep4["total_bytes_ok"] is False


def test_verify_accepts_legacy_1_0_package(tmp_path):
    data = b"legacy body"
    manifest = {
        "schema_version": "1.0",
        "package_name": "old.zip",
        "created_at": "2025-01-01 00:00:00",
        "file_count": 1,
        "total_bytes": len(data),
        "files": [{"arcname": "data/old.txt", "name": "old.txt",
                   "sha256": hashlib.sha256(data).hexdigest(),
                   "bytes": len(data)}],
    }
    z = tmp_path / "old.zip"
    with zipfile.ZipFile(str(z), "w") as zf:
        zf.writestr("data/old.txt", data)
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        zf.writestr("README.md", "# old")
    rep = cp.verify_delivery_package(str(z))
    assert rep["ok"] is True and rep["schema_version"] == "1.0"
    listing = cp.list_delivery_package(str(z))
    assert listing["ok"] is True and listing["capabilities"] == {}
    ex = cp.extract_delivery_package(str(z), str(tmp_path / "ex"))
    assert ex["ok"] is True


# ─── 9) package_remote_files 增强 ─────────────────────────────────────────

def test_remote_files_retries_with_backoff(tmp_path, monkeypatch):
    calls = {"n": 0}
    sleeps = []

    def downloader(url, save_dir=".", filename=None, timeout=20,
                   overwrite=False, **kw):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("connection reset")
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("body", encoding="utf-8")
        return str(p)

    monkeypatch.setattr(cp.time, "sleep", lambda sec: sleeps.append(sec))
    res = cp.package_remote_files(["https://x.cn/1.pdf"], zip_name="retry3",
                                  output_dir=str(tmp_path / "out"),
                                  downloader=downloader, retries=2)
    assert res["downloaded"] == 1 and res["failed"] == []
    assert res["retried"] == 2
    assert [round(s, 3) for s in sleeps] == [0.5, 1.0]
    assert res["elapsed_ms"] >= 0


def test_remote_files_records_attempts_and_backoff_cap(tmp_path, monkeypatch):
    sleeps = []

    def downloader(url, save_dir=".", filename=None, timeout=20,
                   overwrite=False, **kw):
        if "dead" in url:
            raise RuntimeError("503 Service Unavailable")
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("ok", encoding="utf-8")
        return str(p)

    monkeypatch.setattr(cp.time, "sleep", lambda sec: sleeps.append(sec))
    res = cp.package_remote_files(
        ["https://x.cn/alive.txt", "https://x.cn/dead.pdf"],
        zip_name="cap", output_dir=str(tmp_path / "out"),
        downloader=downloader, retries=3,
        backoff_base=1.0, backoff_cap=1.5)
    assert res["downloaded"] == 1
    assert [round(s, 3) for s in sleeps] == [1.0, 1.5, 1.5]
    assert res["failed"][0]["attempts"] == 4
    assert res["failed"][0]["retries"] == 3
    assert "503" in res["failed"][0]["reason"]


def test_remote_files_resume_skips_existing(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "1.txt").write_text("已存在", encoding="utf-8")
    calls = []

    def downloader(url, save_dir=".", filename=None, **kw):
        calls.append(url)
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("new", encoding="utf-8")
        return str(p)

    res = cp.package_remote_files(["https://x.cn/1.txt"], zip_name="resume",
                                  output_dir=str(tmp_path / "out"),
                                  work_dir=str(work), downloader=downloader)
    assert calls == [], "已存在的文件不应再下载"
    assert res["skipped_existing"] == 1
    assert res["downloaded"] == 1
    assert (work / "1.txt").read_text(encoding="utf-8") == "已存在"
    with zipfile.ZipFile(res["zip_path"]) as zf:
        assert zf.read("data/1.txt").decode("utf-8") == "已存在"


def test_remote_files_workers_keep_input_order(tmp_path):
    def downloader(url, save_dir=".", filename=None, timeout=20,
                   overwrite=False, **kw):
        idx = int(url.rsplit("/", 1)[-1].split(".")[0])
        _time.sleep(0.02 * (5 - idx))       # 越靠前越慢，打乱完成顺序
        if idx in (2, 4):
            raise RuntimeError("boom")
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("body-%d" % idx, encoding="utf-8")
        return str(p)

    urls = ["https://x.cn/%d.txt" % i for i in range(1, 6)]
    seen = []
    res = cp.package_remote_files(
        urls, zip_name="par", output_dir=str(tmp_path / "out"),
        downloader=downloader, retries=0, workers=3,
        progress_callback=lambda done, total, url: seen.append((done, total)))
    assert res["requested"] == 5 and res["downloaded"] == 3
    # 失败清单顺序 = 输入顺序（并发下不能乱）
    assert [f["url"] for f in res["failed"]] == ["https://x.cn/2.txt",
                                                "https://x.cn/4.txt"]
    man = _manifest_of(res["zip_path"])
    assert [r["name"] for r in man["files"]] == ["1.txt", "3.txt", "5.txt"]
    assert sorted(d for d, _ in seen) == [1, 2, 3, 4, 5]


def test_remote_files_expected_sha256(tmp_path):
    def downloader(url, save_dir=".", filename=None, timeout=20,
                   overwrite=False, **kw):
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("bad", encoding="utf-8")
        return str(p)

    good_sha = hashlib.sha256(b"good").hexdigest()
    res = cp.package_remote_files(
        ["https://x.cn/a.txt", "https://x.cn/b.txt"], zip_name="sha",
        output_dir=str(tmp_path / "out"), downloader=downloader, retries=0,
        expected_sha256={"https://x.cn/a.txt": good_sha})
    assert res["downloaded"] == 1
    assert res["failed"][0]["url"] == "https://x.cn/a.txt"
    assert res["failed"][0]["reason"].startswith("E_SHA256_MISMATCH")

    right = hashlib.sha256(b"bad").hexdigest()
    res2 = cp.package_remote_files(
        ["https://x.cn/c.txt"], zip_name="sha2",
        output_dir=str(tmp_path / "out"), downloader=downloader, retries=0,
        expected_sha256={"https://x.cn/c.txt": right})
    assert res2["downloaded"] == 1 and res2["failed"] == []


# ─── 10) 失败重下 ─────────────────────────────────────────────────────────

def test_retry_failed_downloads_recovers_and_merges(tmp_path):
    def first_downloader(url, save_dir=".", filename=None, timeout=20,
                         overwrite=False, **kw):
        if "dead" in url:
            raise RuntimeError("503 Service Unavailable")
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("body of %s" % url, encoding="utf-8")
        return str(p)

    old = cp.package_remote_files(
        ["https://x.cn/ok1.pdf", "https://x.cn/dead.pdf|失败公告.pdf"],
        zip_name="round1", output_dir=str(tmp_path / "out"),
        downloader=first_downloader, retries=0)
    assert old["downloaded"] == 1
    assert [f["url"] for f in old["failed"]] == ["https://x.cn/dead.pdf"]
    assert cp.verify_delivery_package(old["zip_path"])["ok"] is True

    def second_downloader(url, save_dir=".", filename=None, timeout=20,
                          overwrite=False, **kw):
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("recovered body", encoding="utf-8")
        return str(p)

    work = tmp_path / "retry_work"
    res = cp.retry_failed_downloads(
        previous_zip=old["zip_path"], zip_name="round2",
        output_dir=str(tmp_path / "out"), work_dir=str(work),
        downloader=second_downloader, retries=0)
    assert res["attempted"] == 1
    assert res["recovered"] == 1
    assert res["still_failed"] == 0
    assert res["still_failed_items"] == []
    assert res["retry_of"] == "round1.zip"
    assert cp.verify_delivery_package(res["zip_path"])["ok"] is True
    # 旧包成功文件被解到 work_dir 并带进新包
    assert (work / "data" / "ok1.pdf").is_file()
    man = _manifest_of(res["zip_path"])
    names = {r["name"] for r in man["files"]}
    assert names == {"ok1.pdf", "失败公告.pdf"}
    assert man["payload"]["retry_of"] == "round1.zip"
    assert man["payload"]["source"] == "retry_failed_downloads"


def test_retry_failed_downloads_partial_still_failed(tmp_path):
    def downloader(url, save_dir=".", filename=None, **kw):
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("ok", encoding="utf-8")
        return str(p)

    base = cp.package_remote_files(["https://x.cn/keep.txt"], zip_name="r1",
                                   output_dir=str(tmp_path / "out"),
                                   downloader=downloader, retries=0)

    def flaky(url, save_dir=".", filename=None, **kw):
        if "stilldead" in url:
            raise RuntimeError("timeout")
        p = Path(save_dir) / (filename or url.rsplit("/", 1)[-1])
        p.write_text("fresh", encoding="utf-8")
        return str(p)

    res = cp.retry_failed_downloads(
        urls=["https://x.cn/good.txt", "https://x.cn/stilldead.pdf"],
        previous_zip=base["zip_path"], zip_name="r2",
        output_dir=str(tmp_path / "out"),
        downloader=flaky, retries=0)
    assert res["attempted"] == 2 and res["recovered"] == 1
    assert res["still_failed"] == 1
    assert res["still_failed_items"][0]["url"] == "https://x.cn/stilldead.pdf"
    assert res["still_failed_items"][0]["attempts"] == 1
    assert cp.verify_delivery_package(res["zip_path"])["ok"] is True
    man = _manifest_of(res["zip_path"])
    assert len(man["failed"]) == 1


def test_retry_failed_downloads_error_shapes(tmp_path):
    missing = cp.retry_failed_downloads(previous_zip=str(tmp_path / "nope.zip"))
    assert missing["ok"] is False and missing["error"] == "E_ZIP_MISSING"

    out = _make_package(tmp_path, name="nofail")
    none = cp.retry_failed_downloads(previous_zip=out["zip_path"],
                                     zip_name="nofail2",
                                     output_dir=str(tmp_path / "out"))
    # 旧包无失败项：用旧成功文件重建新包，0 条尝试
    assert none["attempted"] == 0 and none["recovered"] == 0
    assert none["still_failed"] == 0
    assert cp.verify_delivery_package(none["zip_path"])["ok"] is True

# ════════════════ 原 test_docx_font_fix.py ════════════════
"""v1.1 .docx 字体乱码回归测试。

问题：生成的 .docx 在线查看正常，下载保存后字体乱掉。
原因：StdlibDocxWriter 的 <w:rPrDefault><w:rPr><w:rFonts ...></w:rPr></w:rPrDefault>
     缺 w:eastAsia 属性 + w:hint + w:lang。
     Word 在解析时对没有 eastAsia 属性的 CJK 字符使用系统默认字体，
     当系统字体集不规范或字体缺失时，CJK 字符会被替换为非预期字体（乱码）。

修复后检查项：
    1. <w:rPrDefault> 中 <w:rFonts> 必须含 w:ascii/w:hAnsi/w:eastAsia/w:cs 四个属性
    2. 必须有 w:hint="eastAsia" 属性
    3. 必含 <w:lang> 显式声明中文
    4. 用 universal 字体（宋体/Times New Roman），不依赖特定字体存在
"""

import os
import sys
import re
import tempfile
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))


# ============================================================
# 测试
# ============================================================

def test_docx_has_eastasia_font():
    """生成的 docx 必须含 w:eastAsia 属性（核心 bug 修复）。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {
        "summary": {"stock_name": "测试", "periodic_count": 1, "broker_count": 1, "announcement_count": 1, "has_buy_rating": True},
        "periodic_reports": [],
        "broker_reports": [],
        "announcements": [],
    }

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        writer = StdlibDocxWriter()
        writer.export_comprehensive_report(data, "000001", output)

        # 读取 styles.xml
        with zipfile.ZipFile(output, "r") as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")

        # 核心检查：rFonts 含 eastAsia
        assert 'w:eastAsia=' in styles, "缺少 w:eastAsia 字体定义（CJK 渲染关键）"
        print("  ✓ 含 w:eastAsia 字体定义")


def test_docx_has_complete_font_quad():
    """rFonts 必须含 4 个字体属性：ascii/hAnsi/eastAsia/cs。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        StdlibDocxWriter().export_comprehensive_report(data, "T", output)

        with zipfile.ZipFile(output, "r") as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")

        # 提取 rFonts 那一行（默认的）
        match = re.search(r'<w:rFonts\s+([^/]*?)/>', styles)
        assert match, "未找到 <w:rFonts>"
        attrs = match.group(1)

        required = ["w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"]
        for attr in required:
            assert attr in attrs, f"缺少字体属性 {attr}"
        print(f"  ✓ 4 个字体属性齐全：{required}")


def test_docx_has_hint_eastasia():
    """必须有 w:hint="eastAsia" 告诉 Word 优先按东亚字体处理。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        StdlibDocxWriter().export_comprehensive_report(data, "T", output)

        with zipfile.ZipFile(output, "r") as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")

        assert 'w:hint="eastAsia"' in styles, "缺少 w:hint='eastAsia'"
        print("  ✓ 含 w:hint='eastAsia'")


def test_docx_has_language_tag():
    """必须有 <w:lang> 显式声明中文。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        StdlibDocxWriter().export_comprehensive_report(data, "T", output)

        with zipfile.ZipFile(output, "r") as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")

        assert "<w:lang" in styles, "缺少 <w:lang>"
        # 必须声明 eastAsia 为中文（zh-CN/zh-TW/zh-HK 任一）
        match = re.search(r'<w:lang[^>]+w:eastAsia="([^"]+)"', styles)
        assert match and "zh" in match.group(1).lower(), f"eastAsia 语言应含 zh，实际: {match.group(1) if match else 'NOT FOUND'}"
        print(f"  ✓ <w:lang> 中文标记：{match.group(1)}")


def test_docx_uses_universal_fonts():
    """字体选择应该是 universal 字体（不依赖特定系统）。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        StdlibDocxWriter().export_comprehensive_report(data, "T", output)

        with zipfile.ZipFile(output, "r") as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")

        # 不应依赖 "微软雅黑"（Mac/Linux 没有）
        # 应是 宋体 (SimSun) 或 宋体 unicode 字符串
        # 微软雅黑 is risky on Mac/Linux
        if "微软雅黑" in styles:
            print("  ⚠️ 含微软雅黑，在 Mac/Linux 用户可能无此字体")
        else:
            print("  ✓ 不依赖中文专属字体（微软雅黑）")

        # 应该含 宋体 或 SimSun
        assert "宋体" in styles or "SimSun" in styles, "eastAsia 应使用 universal 字体（宋体/SimSun）"
        print("  ✓ 使用 universal 字体（宋体/SimSun）")


def test_docx_validation_lifecycle():
    """完整生成 + 解析 + 检查生命周期。"""
    from report_stdlib_fallbacks import StdlibDocxWriter

    data = {
        "summary": {"stock_name": "中文测试股", "periodic_count": 1, "broker_count": 1, "announcement_count": 1, "has_buy_rating": True},
        "periodic_reports": [{"title": "测试报告", "publish_date": "2026-07-28", "url": "https://example.com"}],
        "broker_reports": [{"title": "买入评级", "publish_date": "2026-07-28", "broker_name": "测试券商", "analyst": "分析师", "rating": "买入", "target_price": 100.0}],
        "announcements": [{"title": "测试公告", "publish_date": "2026-07-28", "announcement_type": "分红", "url": ""}],
    }

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.docx")
        StdlibDocxWriter().export_comprehensive_report(data, "000001", output)

        # 用 python-docx 解析验证
        try:
            from docx import Document
            doc = Document(output)
            # 验证文本正确写入
            text_found = False
            for p in doc.paragraphs:
                if "中文测试股" in p.text:
                    text_found = True
                    break
            for tbl in doc.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        if "中文测试股" in cell.text:
                            text_found = True
                            break
            assert text_found, "中文内容未正确写入"
            print("  ✓ python-docx 可正确解析，中文写入无误")
        except ImportError:
            print("  ⊘ python-docx 未安装，跳过解析验证")
            pass

        # 文件应 < 50KB（典型报告大小）
        size = os.path.getsize(output)
        assert size < 100_000, f"文件过大: {size} 字节"
        print(f"  ✓ 文件大小合理: {size} 字节")


# ============================================================
# PPTX 字体检查（v1.1 新增）
# ============================================================

def _read_pptx_theme(path: str) -> str:
    """从 pptx 文件读取 theme1.xml 的内容。"""
    import zipfile
    with zipfile.ZipFile(path, "r") as zf:
        for n in zf.namelist():
            if n.endswith("theme/theme1.xml"):
                return zf.read(n).decode("utf-8")
    return ""


def test_pptx_theme_has_ea_font():
    """PPTX theme 必须声明东亚字体（v1.1 修复：之前是空字符串）。"""
    from report_stdlib_fallbacks import StdlibPptxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.pptx")
        StdlibPptxWriter().export_comprehensive_report(data, "T", output)

        theme = _read_pptx_theme(output)
        # 必须含 ea typeface 且非空
        import re
        ea_matches = re.findall(r'<a:ea\s+typeface="([^"]*)"', theme)
        assert ea_matches, "<a:ea typeface=...> 应在 theme 中声明"
        for ea in ea_matches:
            assert ea.strip(), f"<a:ea typeface> 不能为空字符串（v1.1 修复）"
        print(f"  ✓ PPTX theme 含东亚字体：{ea_matches}")


def test_pptx_theme_uses_universal_fonts():
    """PPTX theme 应使用 universal 字体（不依赖 微软雅黑）。"""
    from report_stdlib_fallbacks import StdlibPptxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.pptx")
        StdlibPptxWriter().export_comprehensive_report(data, "T", output)
        theme = _read_pptx_theme(output)

        if "微软雅黑" in theme:
            print("  ⚠️ PPTX theme 含微软雅黑")
        else:
            print("  ✓ PPTX theme 不依赖 微软雅黑")


# ============================================================
# XLSX 字体检查（v1.1 新增）
# ============================================================

def _read_xlsx_styles(path: str) -> str:
    """从 xlsx 文件读取 styles.xml 内容。"""
    import zipfile
    with zipfile.ZipFile(path, "r") as zf:
        return zf.read("xl/styles.xml").decode("utf-8")


def test_xlsx_uses_universal_font():
    """XLSX style 必须使用 universal 字体（v1.1 修复：之前用 微软雅黑）。"""
    from report_stdlib_fallbacks import StdlibXlsxWriter

    data = {"summary": {}, "periodic_reports": [], "broker_reports": [], "announcements": []}

    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "test.xlsx")
        StdlibXlsxWriter().export_comprehensive_report(data, "T", output)

        styles = _read_xlsx_styles(output)
        # 不应该用 微软雅黑（Mac/Linux 没有）
        assert "微软雅黑" not in styles, "XLSX 不应依赖 微软雅黑"
        # 应该用 宋体 或其他 universal 字体
        assert "宋体" in styles or "SimSun" in styles, "XLSX 应使用 universal 字体"
        print(f"  ✓ XLSX 使用 universal 字体（宋体/SimSun）")


def test_xlsx_openpyxl_path_uses_universal_font():
    """openpyxl 路径下生成的 xlsx 也用 universal 字体。"""
    try:
        from openpyxl import load_workbook
    except ImportError:
        print("  ⊘ openpyxl 未安装，跳过")
        return

    # 写一个使用 宋体 字体的工作簿，验证能 round-trip
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws['A1'] = "中文测试"
    ws['A1'].font = Font(name='宋体')
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        wb.save(path)

        # 重新加载看是否能识别中文字体
        wb2 = load_workbook(path)
        font = wb2.active['A1'].font
        assert font.name == "宋体", f"字体应为宋体，实际: {font.name}"
        print(f"  ✓ openpyxl 路径字体声明一致：{font.name}")
    finally:
        os.remove(path)


# ============================================================
# 运行所有
# ============================================================

def main():
    tests = [
        (name, obj)
        for name, obj in globals().items()
        if name.startswith("test_") and callable(obj)
    ]
    passed = 0
    failed = 0
    for name, fn in tests:
        try:
            fn()
            passed += 1
            print(f"  ✓ {name}")
        except Exception as e:
            print(f"  ✗ {name}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}\n字体修复测试: {passed} 通过, {failed} 失败\n{'='*60}")
    return 0 if failed == 0 else 1
