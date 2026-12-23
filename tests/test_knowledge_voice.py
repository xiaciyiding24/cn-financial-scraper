"""名录/智能爬取/知识库/语音/自适应优化 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""

# ════════════════ 原 test_v730.py ════════════════
# -*- coding: utf-8 -*-
"""v7.3.0 升级回归测试 — 名单完善 + 爬取增强 + 内容识别 + 汇总分析 + 语音交互

覆盖：
1. 机构名单：11 类新增精选名录落盘、CATEGORY_MAP 接线、registry ≥2300 家/43 类
2. crawl_enhancer：classify_response / SmartFetcher 三级降级 / batch 统计与去重
3. web_recognizer：表格/KV/文章条目/分页/数字抽取/页面类型判别
4. data_aggregator：去重/统计/截面/快照聚合/机构简报/Markdown 导出
5. voice_interface：播报文本压缩 / VoiceChat 假回调闭环
全部离线（fake 注入），不发网络请求。
"""
import importlib.util
import json
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent


def _load_scripts_package():
    """以显式路径加载真实 scripts 包，避免工作区多 scripts 目录造成命名空间包冲突。"""
    init_py = SKILL_DIR / "scripts" / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        "scripts", init_py, submodule_search_locations=[str(SKILL_DIR / "scripts")])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

from crawl_enhancer import (SmartFetcher, FetchResult, batch_smart_crawl,
                            classify_response, STATUS_OK, STATUS_EMPTY,
                            STATUS_SOFT_BLOCKED, STATUS_ERROR)
from web_recognizer import (extract_tables, extract_kv_blocks,
                            extract_article_items, extract_numbers_with_context,
                            detect_pagination, recognize_page_type,
                            smart_extract, strip_tags)
from data_aggregator import (normalize_title, title_similarity, dedupe_articles,
                             sentiment_statistics, cross_section_summary,
                             aggregate_snapshots, build_institution_brief,
                             export_markdown, export_json)
from voice_interface import VoiceChat, summarize_for_speech

DATA_DIR = SKILL_DIR / "data"
CURATED_BUNDLE = DATA_DIR / "curated.json"

# ════════════════════════ 1. 机构名单完善 ════════════════════════

NEW_CURATED = ["securities_consulting", "local_amc", "payment", "credit_rating",
               "credit_service", "mutual_insurance", "pension_mgmt",
               "wm_subsidiary", "financial_infra", "internet_loan", "fund_sales"]


def test_new_curated_files_exist_and_valid():
    """11 个新增精选名录均在合并文件 curated.json 中且为合法非空字符串数组。"""
    assert CURATED_BUNDLE.exists(), "缺少精选名录合并文件 curated.json"
    bundle = json.loads(CURATED_BUNDLE.read_text(encoding="utf-8"))
    assert isinstance(bundle, dict) and bundle, "curated.json 非法"
    for name in NEW_CURATED:
        items = bundle.get(name)
        assert isinstance(items, list) and items, f"curated.json 缺少类别 {name}"
        for it in items:
            assert isinstance(it, str) and it.strip(), f"{name} 含非法条目"


def test_category_map_covers_new_curated():
    """扩充引擎 CATEGORY_MAP 已接线全部新增名录。"""
    from institution_expander import CATEGORY_MAP
    for name in NEW_CURATED:
        assert name in CATEGORY_MAP, f"CATEGORY_MAP 缺少 {name}"
        type_name, list_file, source = CATEGORY_MAP[name]
        assert type_name and list_file and source


def test_registry_expanded():
    """registry 总数 ≥2300 家 / ≥43 类，且含全部新增类型。"""
    doc = json.loads((DATA_DIR / "institution_registry.json").read_text(encoding="utf-8"))
    cols, rows = doc["c"], doc["d"]
    i_type = cols.index("type")
    types = {r[i_type] for r in rows}
    assert len(rows) >= 2300, f"registry 仅 {len(rows)} 家"
    assert len(types) >= 43, f"registry 仅 {len(types)} 类"
    for t in ("地方资产管理公司", "支付机构", "信用评级机构", "征信与商查机构",
              "相互保险组织", "养老金管理公司", "券商资管子公司",
              "金融基础设施机构", "互联网小贷公司", "证券投资咨询机构"):
        assert t in types, f"registry 缺少类型 {t}"


def test_new_list_files_synced():
    """v12.5: 新增类型视图已同步进合并名单库 institution_lists.json 且 count 一致。"""
    from institution_expander import CATEGORY_MAP
    from scrapable_registry import load_institution_lists
    lists = load_institution_lists(DATA_DIR)
    for name in NEW_CURATED:
        _, list_file, _ = CATEGORY_MAP[name]
        doc = lists.get(list_file)
        assert isinstance(doc, dict), f"合并名单库缺少 {list_file}"
        assert doc["count"] == len(doc["institutions"])


# ════════════════════════ 2. 爬取增强 ════════════════════════════

class _FakeResp:
    def __init__(self, text):
        self.text = text


def test_classify_response_categories():
    long_html = "<html>" + "正文内容。" * 100 + "</html>"
    assert classify_response(long_html) == STATUS_OK
    assert classify_response(None) == STATUS_ERROR
    assert classify_response("   ") == STATUS_EMPTY
    assert classify_response("请完成人机验证") == STATUS_SOFT_BLOCKED
    assert classify_response('{"a": 1}') == STATUS_OK      # JSON 短响应有效
    assert classify_response("x" * 50) == STATUS_EMPTY      # 过短非 JSON


def _fetcher_factory(pages: dict, api=None, browser_pages=None):
    """构造注入 fake 依赖的 SmartFetcher。"""
    def fake_http(url, timeout=20):
        body = pages.get(url)
        return _FakeResp(body) if body is not None else None

    calls = {"browser": []}

    def fake_browser(url):
        calls["browser"].append(url)
        return (browser_pages or {}).get(url)

    return SmartFetcher(http_fetcher=fake_http,
                        browser_fetcher=fake_browser,
                        api_lookup=lambda u: api), calls


def test_smart_fetcher_http_ok():
    page = "https://a.com/news"
    html = "<html>" + "新闻内容。" * 100 + "</html>"
    f, calls = _fetcher_factory({page: html})
    r = f.fetch(page)
    assert r.ok and r.source == "http" and r.text_len == len(html)
    assert calls["browser"] == []


def test_smart_fetcher_browser_fallback():
    page = "https://a.com/blocked"
    blocked = "请完成人机验证"
    good = "<html>" + "真实内容。" * 100 + "</html>"
    f, calls = _fetcher_factory({page: blocked}, browser_pages={page: good})
    r = f.fetch(page)
    assert r.ok and r.source == "browser"
    assert calls["browser"] == [page]


def test_smart_fetcher_api_priority():
    page = "https://a.com/spa"
    api_url = "https://a.com/api/list?page=1"
    f, calls = _fetcher_factory({page: "壳页面"},
                                api={"url": api_url},
                                browser_pages={page: None})
    # api 直连返回有效 JSON
    f.http_fetcher_orig = f.http_fetcher

    def fake_http(url, timeout=20):
        if url == api_url:
            return _FakeResp('{"list": [1, 2, 3]}')
        return _FakeResp("壳页面")
    f.http_fetcher = fake_http
    r = f.fetch(page)
    assert r.ok and r.source == "api"
    assert r.extra.get("api_url") == api_url


def test_smart_fetcher_all_fail():
    f, _ = _fetcher_factory({})
    r = f.fetch("https://a.com/none")
    assert not r.ok and r.status in (STATUS_ERROR, STATUS_EMPTY)


def test_batch_smart_crawl_stats(tmp_path):
    ok_page = "https://a.com/1"
    html = "<html>" + "内容。" * 100 + "</html>"
    f, _ = _fetcher_factory({ok_page: html})

    def fake_work(url, timeout=20):
        if url == ok_page:
            return _FakeResp(html)
        return None
    f.http_fetcher = fake_work

    dedup_file = str(tmp_path / "seen.json")
    out = batch_smart_crawl(
        [ok_page, "https://a.com/bad", ok_page],   # 第 3 个为重复
        concurrency=2, dedup_file=dedup_file, fetcher=f)
    stats = out["stats"]
    assert stats["total"] == 3
    assert stats["skipped_dup"] == 1
    assert stats["fetched"] == 2
    assert stats["ok"] == 1
    assert stats["success_rate"] == 0.5
    assert stats["by_status"].get(STATUS_OK) == 1
    assert "a.com" in stats["by_domain"]
    # 去重文件已持久化
    assert Path(dedup_file).exists()


# ════════════════════════ 3. 网页内容识别 ════════════════════════

LIST_HTML = """
<html><body>
<ul>
<li><a href="/news/1001.html">央行宣布下调存款准备金率</a>
    <span class="time">2026-08-20 09:30</span></li>
<li><a href="/news/1002.html">多家银行下调存款利率引发关注</a>
    <span>2026-08-19</span></li>
<li><a href="/news/1003.html">基金发行市场回暖迹象明显</a><span>昨天</span></li>
<li><a href="/news/1004.html">券商资管新规征求意见稿发布</a></li>
<li><a href="/news/1005.html">保险资金入市规模持续扩大</a></li>
<li><a href="/news/1006.html">信托行业转型方向逐渐清晰</a></li>
<li><a href="javascript:void(0)">登录</a></li>
<li><a href="/about">关于我们</a></li>
</ul>
<a href="/news?page=2">下一页</a>
<a href="/news?page=5">5</a>
</body></html>
"""

DATA_HTML = """
<html><body>
<div class="fund_info">最新净值: 1.2345　日增长率: +0.85%　基金规模: 120.5亿元</div>
<dl><dt>成立日期</dt><dd>2015-03-01</dd><dt>基金经理</dt><dd>张三</dd></dl>
<table><tr><th>年度</th><th>收益率</th></tr>
<tr><td>2024</td><td>12.5%</td></tr>
<tr><td>2025</td><td>-3.2%</td></tr></table>
</body></html>
"""

ARTICLE_HTML = "<html><body>" + (
    "<p>贵州茅台2026年上半年实现营业收入819.3亿元，同比增长17.8%。"
    "净利润416.96亿元，同比增长15.2%。公司表示将继续加大市场投入。</p>"
    * 6) + "</body></html>"


def test_strip_tags():
    assert strip_tags("<p>hello <b>world</b></p>") == "hello world"
    assert strip_tags("<script>a=1</script>x") == "x"


def test_extract_tables():
    tables = extract_tables(DATA_HTML)
    assert len(tables) == 1
    t = tables[0]
    assert t["headers"] == ["年度", "收益率"]
    assert t["n_rows"] == 2 and t["n_cols"] == 2
    assert t["rows"][0] == ["2024", "12.5%"]


def test_extract_kv_blocks():
    kv = extract_kv_blocks(DATA_HTML)
    assert kv.get("成立日期") == "2015-03-01"
    assert kv.get("基金经理") == "张三"
    assert kv.get("最新净值") == "1.2345"
    assert kv.get("基金规模") == "120.5亿元"


def test_extract_article_items():
    items = extract_article_items(LIST_HTML, base_url="https://news.example.com")
    titles = [i["title"] for i in items]
    assert "央行宣布下调存款准备金率" in titles
    assert "登录" not in titles          # javascript 链接过滤
    assert "关于我们" not in titles       # 过短标题过滤
    first = items[0]
    assert first["url"].startswith("https://news.example.com/news/")
    dated = [i for i in items if i.get("date")]
    assert any(d["date"].startswith("2026-08-20") for d in dated)


def test_detect_pagination():
    pag = detect_pagination(LIST_HTML, base_url="https://news.example.com")
    assert pag["has_page_param"] is True
    assert pag["max_page"] == 5
    assert pag["next_url"] and "page=2" in pag["next_url"]


def test_extract_numbers_with_context():
    nums = extract_numbers_with_context(ARTICLE_HTML)
    raws = [n["raw"] for n in nums]
    assert any("819.3" in r and "亿" in r for r in raws)
    assert any("17.8" in r and "%" in r for r in raws)
    for n in nums:
        assert n["context"]


def test_recognize_page_type():
    assert recognize_page_type(LIST_HTML, "https://news.example.com/news") == "list"
    assert recognize_page_type(DATA_HTML, "https://fund.example.com/fund/123") == "data"
    assert recognize_page_type(ARTICLE_HTML, "https://x.com/a/1.html") == "article"
    assert recognize_page_type("", "") == "unknown"


def test_smart_extract_list_page():
    out = smart_extract(LIST_HTML, url="https://news.example.com/news")
    assert out["page_type"] == "list"
    assert len(out["articles"]) >= 5
    assert out["pagination"]["max_page"] == 5


def test_smart_extract_data_page():
    out = smart_extract(DATA_HTML, url="https://fund.example.com/fund/1")
    assert out["page_type"] == "data"
    assert out["tables"] and out["kv"]


# ════════════════════════ 4. 数据分析汇总 ════════════════════════

def _mk_articles():
    return [
        {"title": "招商银行因违规被处罚", "target_name": "招商银行",
         "source": "财联社", "sentiment": "negative", "sentiment_score": -20.0,
         "severity": "中度舆情", "publish_time": "2026-08-20 10:00:00",
         "keywords_matched": ["处罚", "违规"]},
        {"title": "招商银行因违规被处罚（转发）", "target_name": "招商银行",
         "source": "新浪财经", "sentiment": "negative", "sentiment_score": -18.0,
         "severity": "中度舆情", "publish_time": "2026-08-20 11:00:00",
         "keywords_matched": ["处罚"]},
        {"title": "招商银行业绩稳健获机构增持", "target_name": "招商银行",
         "source": "财联社", "sentiment": "positive", "sentiment_score": 15.0,
         "severity": "低度利好", "publish_time": "2026-08-21 09:00:00",
         "keywords_matched": ["增持"]},
        {"title": "华夏基金新发产品受热捧", "target_name": "华夏基金",
         "source": "东方财富", "sentiment": "positive", "sentiment_score": 10.0,
         "severity": "低度利好", "publish_time": "2026-08-21 12:00:00",
         "keywords_matched": ["新发"]},
    ]


def test_title_similarity_and_dedupe():
    assert normalize_title("招商银行 因违规被处罚！") == "招商银行因违规被处罚"
    assert title_similarity("招商银行因违规被处罚",
                            "招商银行因违规被处罚（转发）") > 0.85
    assert title_similarity("完全不同的标题", "招商银行因违规被处罚") < 0.3
    kept = dedupe_articles(_mk_articles())
    assert len(kept) == 3     # 转发条目被去掉


def test_sentiment_statistics():
    st = sentiment_statistics(dedupe_articles(_mk_articles()))
    assert st["total"] == 3
    assert st["sentiment"]["negative"] == 1
    assert st["sentiment"]["positive"] == 2
    assert st["by_day"]["2026-08-21"] == 2
    assert ("处罚", 1) in st["hot_keywords"]   # 转发条目已去重
    assert st["neg_ratio"] == pytest.approx(1 / 3, abs=0.01)


def test_cross_section_summary():
    rows = cross_section_summary(dedupe_articles(_mk_articles()))
    cmb = next(r for r in rows if r["target_name"] == "招商银行")
    assert cmb["count"] == 2 and cmb["negative"] == 1
    # 负面占比高的排前面
    assert rows[0]["target_name"] == "招商银行"


def test_aggregate_snapshots(tmp_path):
    snap = {"snapshot_id": "s1", "created_at": "2026-08-22",
            "articles": _mk_articles()}
    (tmp_path / "snap1.json").write_text(
        json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    agg = aggregate_snapshots(tmp_path)
    assert agg["snapshot_count"] == 1
    assert agg["raw_count"] == 4
    assert agg["dedup_count"] == 3
    assert agg["dedup_removed"] == 1
    assert agg["by_target"] and agg["statistics"]["total"] == 3


def test_build_institution_brief(tmp_path):
    snap = {"snapshot_id": "s1", "created_at": "2026-08-22",
            "articles": _mk_articles()}
    (tmp_path / "snap1.json").write_text(
        json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    brief = build_institution_brief("招商银行", snapshot_dir=tmp_path)
    assert brief["name"] == "招商银行"
    assert brief["sentiment"] and brief["sentiment"]["total"] == 2
    assert brief["recent_titles"]


def test_export_markdown_and_json(tmp_path):
    agg = aggregate_snapshots.__wrapped__ if hasattr(
        aggregate_snapshots, "__wrapped__") else None
    snap_dir = tmp_path / "snaps"
    snap_dir.mkdir()
    (snap_dir / "s.json").write_text(
        json.dumps({"snapshot_id": "s", "articles": _mk_articles()},
                   ensure_ascii=False), encoding="utf-8")
    agg = aggregate_snapshots(snap_dir)
    md_path = tmp_path / "report.md"
    md = export_markdown(agg, md_path)
    assert md_path.exists()
    assert "# 金融数据爬取汇总报告" in md
    assert "情感分布" in md and "目标机构截面" in md
    assert "招商银行" in md
    json_path = export_json(agg, tmp_path / "agg.json")
    assert json.loads(json_path.read_text(encoding="utf-8"))["dedup_count"] == 3


# ════════════════════════ 5. 语音交互 ════════════════════════════

def test_summarize_for_speech_strips_markdown():
    reply = "## 爬取结果\n**共 32 条**\n- 负面 5 条，详见：https://x.com/a"
    out = summarize_for_speech(reply)
    assert "http" not in out
    assert "#" not in out and "**" not in out
    assert "共32条" in out or "共 32 条" in out   # 中文播报文本会去空白


def test_summarize_for_speech_truncates():
    reply = "。".join(f"第{i}条舆情内容比较长" for i in range(60))
    out = summarize_for_speech(reply, max_chars=100)
    assert len(out) <= 120
    assert out.endswith("（更多内容见终端输出）")


def test_summarize_for_speech_empty():
    assert summarize_for_speech("") == ""


def test_voice_chat_handle_text():
    spoken = []
    vc = VoiceChat(
        listen=lambda timeout=8: None,
        speak_fn=lambda t: spoken.append(t) or True,
        chat=lambda t: {"reply": f"已处理: {t}"},
        tts=True)
    reply = vc.handle_text("爬取贵州茅台最近7天的舆情")
    assert "已处理" in reply
    assert vc.history[-1]["user"] == "爬取贵州茅台最近7天的舆情"
    assert spoken, "TTS 未被调用"


def test_voice_chat_no_tts():
    vc = VoiceChat(chat=lambda t: {"reply": "ok"}, tts=False)
    assert vc.handle_text("你好") == "ok"


def test_voice_chat_run_with_fake_listen(monkeypatch):
    """max_turns 限制下，假 STT 输入能驱动完整循环。"""
    inputs = iter(["爬一下舆情", "退出"])
    spoken = []
    vc = VoiceChat(
        listen=lambda timeout=8: next(inputs, None),
        speak_fn=lambda t: spoken.append(t) or True,
        chat=lambda t: {"reply": f"回复: {t}"},
        tts=True)
    monkeypatch.setattr("voice_interface.stt_available", lambda: True)
    vc.run(max_turns=1)
    assert len(vc.history) == 1
    assert spoken


def test_voice_chat_default_engine():
    """chat=None 时自动降级内置对话引擎（sentiment_chat），返回非空回复。"""
    vc = VoiceChat(chat=None, tts=False)
    reply = vc.handle_text("你好")
    assert reply, "默认对话引擎未返回回复"


# ════════════════════════ 6. 版本一致性 ══════════════════════════

def test_init_version_is_730():
    from _version import CURRENT_VERSION
    scripts = _load_scripts_package()
    assert scripts.__version__ == CURRENT_VERSION


def test_new_modules_importable_from_package():
    scripts = _load_scripts_package()
    for name in ("batch_smart_crawl", "smart_extract", "aggregate_snapshots",
                 "VoiceChat", "speak", "extract_tables"):
        assert hasattr(scripts, name), f"scripts 缺少导出 {name}"

# ════════════════ 原 test_v760_knowledge.py ════════════════
# -*- coding: utf-8 -*-
"""v7.6.0 升级回归测试 — 知识库总结同步与校对

覆盖：
1. 按需总结：overall / target / negative 三种需求模式 + 自定义需求写入
2. 适配器：Local（幂等/检索）/ Obsidian（vault 落盘）/
   IMA（凭证校验/创建笔记/关联知识库/检索）/ Dify（定位库/新增/更新/检索）
3. 同步引擎：推送统计 + 同步日志落盘 + 单篇失败不阻断
4. 校对：数字事实抽取 + verified / conflict / no_match 判定
5. CLI：run_knowledge.py（--search / --output 预览，输出隔离到临时目录）
全部离线（FakeSessionV760 注入 / 模块属性 monkeypatch），不发网络请求、
不写真实项目目录。
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import knowledge_sync as ks
from knowledge_sync import (KnowledgeNote, summarize_to_notes,
                            LocalKnowledgeAdapter, ObsidianAdapter,
                            ImaAdapter, DifyAdapter, get_adapter,
                            sync_to_knowledge_base, extract_facts,
                            verify_against_knowledge_base,
                            load_kb_config, save_kb_config,
                            KnowledgeBaseError)

SKILL_DIR = Path(__file__).resolve().parent.parent


# ──────────────── 通用假对象 ────────────────

class FakeRespV760:
    def __init__(self, payload, code=200):
        self.code = code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)
        self.content = self.text.encode("utf-8")
        self.headers = {}

    def json(self):
        return self._payload


class FakeSessionV760:
    """按调用次序弹出响应的假 session（兼容 http_get/http_post）。"""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def _pop(self, url, record):
        self.calls.append(record)
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url, headers=None, timeout=30, **kw):
        return self._pop(url, {"method": "GET", "url": url,
                               "headers": dict(headers or {})})

    def post(self, url, data=None, json_body=None, headers=None,
             timeout=30, **kw):
        return self._pop(url, {"method": "POST", "url": url,
                               "json": json_body,
                               "headers": dict(headers or {})})


def make_agg():
    """构造一个聚合结果（3 条文章，1 负面）。"""
    arts = [
        {"title": "招商银行因违规被处罚", "source": "东财",
         "sentiment": "negative", "severity": "重大",
         "sentiment_score": -0.8, "publish_time": "2026-08-20 10:00:00",
         "url": "https://a.cn/1", "target_name": "招商银行",
         "keywords_matched": ["处罚"], "content": "营收 100.5 亿元"},
        {"title": "招商银行发布中报业绩", "source": "新浪",
         "sentiment": "positive", "severity": "中性",
         "sentiment_score": 0.6, "publish_time": "2026-08-21 09:00:00",
         "url": "https://a.cn/2", "target_name": "招商银行",
         "keywords_matched": ["业绩"], "content": ""},
        {"title": "贵州茅台获机构调研", "source": "财联社",
         "sentiment": "neutral", "severity": "中性",
         "sentiment_score": 0.0, "publish_time": "2026-08-22 11:00:00",
         "url": "https://a.cn/3", "target_name": "贵州茅台",
         "keywords_matched": [], "content": ""},
    ]
    return {"generated_at": "2026-09-01 10:00:00", "snapshot_count": 2,
            "raw_count": 3, "dedup_count": 3, "dedup_removed": 0,
            "statistics": {"total": 3,
                           "sentiment": {"negative": 1, "positive": 1,
                                         "neutral": 1},
                           "severity": {"重大": 1, "中性": 2},
                           "source_top": [["东财", 1]],
                           "by_day": {"2026-08-20": 1},
                           "hot_keywords": [["处罚", 1]],
                           "avg_score": -0.067, "neg_ratio": 0.333,
                           "pos_ratio": 0.333},
            "by_target": [], "by_source": [], "articles": arts}


# ════════════════ 1. 按需总结 ════════════════

class _V760Fixtures:
  """原模块级 autouse fixture 收窄到本主题测试类，避免跨主题副作用。"""
  @pytest.fixture(autouse=True)
  def _no_sleep(self):
      with patch("http_utils.time.sleep"):
          yield

  @pytest.fixture(autouse=True)
  def _isolate(self, monkeypatch, tmp_path):
      """同步日志/配置全部指向临时目录，且清空知识库相关环境变量。"""
      monkeypatch.setattr(ks, "SYNC_LOG", tmp_path / "_sync_log.json")
      monkeypatch.setattr(ks, "load_kb_config", lambda path=None: {})
      monkeypatch.setattr(ks, "_ima_credentials",
                          lambda: {"client_id": "", "api_key": ""})
      for ev in ("IMA_OPENAPI_CLIENTID", "IMA_OPENAPI_APIKEY",
                 "IMA_KNOWLEDGE_BASE_ID", "DIFY_API_KEY", "DIFY_BASE_URL",
                 "DIFY_DATASET_ID", "OBSIDIAN_VAULT_PATH"):
          monkeypatch.delenv(ev, raising=False)



class TestSummarize(_V760Fixtures):
    def test_overall_contains_requirement(self):
        notes = summarize_to_notes(make_agg(), mode="overall",
                                   requirement="重点看处罚类事件")
        assert len(notes) == 1
        n = notes[0]
        assert "总体汇总" in n.title
        assert "重点看处罚类事件" in n.content
        assert "招商银行因违规被处罚" in n.content
        fm = n.to_frontmatter_markdown()
        assert fm.startswith("---") and "tags:" in fm

    def test_target_mode_filters(self):
        notes = summarize_to_notes(make_agg(), mode="target", target="招商银行")
        assert len(notes) == 1
        assert "招商银行" in notes[0].title
        assert "贵州茅台" not in notes[0].content
        assert "负面 1 条" in notes[0].content

    def test_target_requires_name(self):
        with pytest.raises(ValueError):
            summarize_to_notes(make_agg(), mode="target", target="")

    def test_negative_mode_sorted_by_severity(self):
        agg = make_agg()
        agg["articles"].append(
            {"title": "轻度负面事件", "source": "x", "sentiment": "negative",
             "severity": "一般", "sentiment_score": -0.2,
             "publish_time": "2026-08-23 10:00:00", "target_name": ""})
        notes = summarize_to_notes(agg, mode="negative")
        assert len(notes) == 1
        body = notes[0].content
        # 更严重（分数更低）的条目排在前面
        assert body.index("招商银行因违规被处罚") < body.index("轻度负面事件")
        assert "风险" in notes[0].tags

    def test_empty_returns_no_notes(self):
        empty = make_agg()
        empty["articles"] = []
        assert summarize_to_notes(empty) == []


# ════════════════ 2. Local / Obsidian 适配器 ════════════════

def _note(title="招商银行舆情总结 20260901", content="营收 100.5 亿元"):
    return KnowledgeNote(title=title, content=content, tags=["测试"],
                         category="机构舆情")


class TestLocalAdapter(_V760Fixtures):
    def test_push_and_index(self, tmp_path):
        ad = LocalKnowledgeAdapter(tmp_path / "kb")
        r = ad.push(_note())
        assert r["status"] == "pushed" and Path(r["path"]).exists()
        text = Path(r["path"]).read_text(encoding="utf-8")
        assert "营收 100.5 亿元" in text and text.startswith("---")
        idx = json.loads((tmp_path / "kb" / "_index.json")
                         .read_text(encoding="utf-8"))
        assert len(idx["entries"]) == 1

    def test_idempotent_by_digest(self, tmp_path):
        ad = LocalKnowledgeAdapter(tmp_path / "kb")
        ad.push(_note())
        r2 = ad.push(_note())
        assert r2["status"] == "skipped"

    def test_name_collision_gets_suffix(self, tmp_path):
        ad = LocalKnowledgeAdapter(tmp_path / "kb")
        ad.push(_note(content="版本一"))
        r2 = ad.push(_note(content="版本二"))   # 同标题不同内容
        assert r2["status"] == "pushed"
        assert r2["path"].endswith("_1.md")

    def test_search_hits_keyword(self, tmp_path):
        ad = LocalKnowledgeAdapter(tmp_path / "kb")
        ad.push(_note())
        ad.push(_note(title="贵州茅台调研纪要", content="机构调研"))
        hits = ad.search("招商银行 处罚")
        assert hits and "招商银行" in hits[0]["title"]


class TestObsidianAdapter(_V760Fixtures):
    def test_writes_into_vault(self, tmp_path):
        vault = tmp_path / "vault"
        vault.mkdir()
        ad = ObsidianAdapter(vault_path=vault)
        assert ad.available()
        r = ad.push(_note())
        assert r["status"] == "pushed"
        files = list(vault.rglob("*.md"))
        assert len(files) == 1 and files[0].name != "_index.json"

    def test_unavailable_without_vault(self, tmp_path):
        ad = ObsidianAdapter(vault_path=tmp_path / "not-exists")
        assert not ad.available()


# ════════════════ 3. IMA 适配器 ════════════════

class TestImaAdapter(_V760Fixtures):
    def test_requires_credentials(self):
        ad = ImaAdapter()
        assert not ad.available()
        with pytest.raises(KnowledgeBaseError):
            ad.push(_note())

    def test_push_creates_note_and_links(self):
        fs = FakeSessionV760([FakeRespV760({"code": 0, "data": {"note_id": "n1"}}),
                          FakeRespV760({"code": 0})])
        ad = ImaAdapter(client_id="cid", api_key="key",
                        knowledge_base_id="kb1", session=fs)
        r = ad.push(_note())
        assert r["note_id"] == "n1" and r.get("linked") is True
        # 第一步创建笔记，第二步关联知识库
        assert fs.calls[0]["url"].endswith("/openapi/note/v1/import_doc")
        assert fs.calls[0]["json"]["content_format"] == 1
        assert fs.calls[1]["url"].endswith("/openapi/wiki/v1/add_knowledge")
        assert fs.calls[1]["json"]["media_type"] == 11
        assert fs.calls[0]["headers"]["ima-openapi-clientid"] == "cid"

    def test_push_without_kb_id_skips_link(self):
        fs = FakeSessionV760([FakeRespV760({"code": 0, "data": {"note_id": "n2"}})])
        ad = ImaAdapter(client_id="cid", api_key="key", session=fs)
        r = ad.push(_note())
        assert r["note_id"] == "n2" and "linked" not in r
        assert len(fs.calls) == 1

    def test_api_error_raises(self):
        fs = FakeSessionV760([FakeRespV760({"code": 1001, "msg": "auth fail"})])
        ad = ImaAdapter(client_id="cid", api_key="bad", session=fs)
        with pytest.raises(KnowledgeBaseError):
            ad.push(_note())

    def test_search_parses_items(self):
        fs = FakeSessionV760([FakeRespV760({"code": 0, "data": {"items": [
            {"title": "招商银行处罚通报", "content": "罚款 300 万元"}]}})])
        ad = ImaAdapter(client_id="cid", api_key="key",
                        knowledge_base_id="kb1", session=fs)
        hits = ad.search("招商银行", limit=5)
        assert hits[0]["title"] == "招商银行处罚通报"
        assert fs.calls[0]["json"]["knowledge_base_id"] == "kb1"


# ════════════════ 4. Dify 适配器 ════════════════

class TestDifyAdapter(_V760Fixtures):
    def test_requires_key(self):
        ad = DifyAdapter()
        assert not ad.available()
        with pytest.raises(KnowledgeBaseError):
            ad.push(_note())

    def test_push_new_document(self):
        fs = FakeSessionV760([
            FakeRespV760({"data": [{"id": "ds1", "name": "cn-financial-scraper"}]}),
            FakeRespV760({"data": []}),                       # 无同名文档
            FakeRespV760({"document": {"id": "doc1"}}),       # create-by-text
        ])
        ad = DifyAdapter(api_key="dk", session=fs)
        r = ad.push(_note())
        assert r["status"] == "pushed" and r["dataset_id"] == "ds1"
        assert fs.calls[2]["url"].endswith("/document/create-by-text")
        assert fs.calls[2]["headers"]["Authorization"] == "Bearer dk"
        assert fs.calls[2]["json"]["doc_language"] == "Chinese"

    def test_push_updates_existing_document(self):
        fs = FakeSessionV760([
            FakeRespV760({"data": [{"id": "ds1", "name": "cn-financial-scraper"}]}),
            FakeRespV760({"data": [{"id": "doc9", "name": _note().title}]}),
            FakeRespV760({"document": {"id": "doc9"}}),       # update-by-text
        ])
        ad = DifyAdapter(api_key="dk", session=fs)
        r = ad.push(_note())
        assert r["status"] == "updated"
        assert "/documents/doc9/update-by-text" in fs.calls[2]["url"]

    def test_creates_dataset_when_absent(self):
        fs = FakeSessionV760([
            FakeRespV760({"data": []}),                       # 列表为空
            FakeRespV760({"id": "ds-new"}),                   # 创建知识库
            FakeRespV760({"data": []}),                       # 无同名文档
            FakeRespV760({"document": {"id": "d1"}}),
        ])
        ad = DifyAdapter(api_key="dk", session=fs)
        r = ad.push(_note())
        assert r["dataset_id"] == "ds-new"
        assert fs.calls[1]["url"].endswith("/v1/datasets")

    def test_search_parses_records(self):
        fs = FakeSessionV760([
            FakeRespV760({"data": [{"id": "ds1", "name": "cn-financial-scraper"}]}),
            FakeRespV760({"records": [{"segment": {
                "content": "营收 100.5 亿元",
                "document": {"name": "汇总笔记"}}, "score": 0.9}]}),
        ])
        ad = DifyAdapter(api_key="dk", session=fs)
        hits = ad.search("招商银行 营收")
        assert hits[0]["snippet"] == "营收 100.5 亿元"
        assert "/retrieve" in fs.calls[1]["url"]


# ════════════════ 5. 同步引擎 ════════════════

class TestSync(_V760Fixtures):
    def test_sync_local_and_log(self, tmp_path):
        ad = LocalKnowledgeAdapter(tmp_path / "kb")
        res = sync_to_knowledge_base(agg=make_agg(), adapter=ad)
        assert res["pushed"] == 1 and not res["failed"]
        log = json.loads(ks.SYNC_LOG.read_text(encoding="utf-8"))
        assert log[-1]["target"] == "local" and log[-1]["pushed"] == 1

    def test_empty_data_short_circuits(self, tmp_path):
        empty = make_agg()
        empty["articles"] = []
        res = sync_to_knowledge_base(agg=empty,
                                     adapter=LocalKnowledgeAdapter(tmp_path))
        assert res["pushed"] == 0 and "快照为空" in res["message"]

    def test_single_note_failure_does_not_block(self, tmp_path):
        class Boom(LocalKnowledgeAdapter):
            def push(self, note):
                raise KnowledgeBaseError("模拟远端故障")
        agg = make_agg()
        res = sync_to_knowledge_base(agg=agg, mode="overall",
                                     adapter=Boom(tmp_path / "kb"))
        assert res["pushed"] == 0 and len(res["failed"]) == 1
        assert "模拟远端故障" in res["failed"][0]["error"]

    def test_get_adapter_unknown_name(self):
        with pytest.raises(KnowledgeBaseError):
            get_adapter("notion")

    def test_config_save_load(self, tmp_path):
        p = tmp_path / "cfg.json"
        save_kb_config({"target": "obsidian"}, p)
        assert load_kb_config(p)["target"] == "obsidian"


# ════════════════ 6. 知识库校对 ════════════════

class TestVerify(_V760Fixtures):
    def test_extract_facts(self):
        facts = extract_facts("2026 中报营收 100.5 亿元，因违规被罚款 300 万元")
        labels = {f["label"] for f in facts}
        assert "营收" in labels and "罚款" in labels
        rev = [f for f in facts if f["label"] == "营收"][0]
        assert rev["value"] == "100.5"

    def test_verified_conflict_and_no_match(self, tmp_path):
        kb = LocalKnowledgeAdapter(tmp_path / "kb")
        kb.push(KnowledgeNote(title="招商银行因违规被处罚",
                              content="营收 100.5 亿元", category="机构舆情"))

        class Searcher(LocalKnowledgeAdapter):
            """返回知识库全文作为检索片段（模拟远端检索）。"""
            def search(self, query, limit=5):
                idx = self._load_index()
                out = []
                for e in idx["entries"]:
                    p = Path(e["path"])
                    out.append({"title": e["title"],
                                "snippet": p.read_text(encoding="utf-8")})
                return out[:limit]

        items = [
            {"title": "招商银行因违规被处罚", "content": "营收 100.5 亿元"},
            {"title": "平安银行无关新闻", "content": ""},
        ]
        report = verify_against_knowledge_base(items, adapter=Searcher(tmp_path / "kb"))
        assert report["verified"] == 1 and report["no_match"] == 1
        assert not [r for r in report["results"] if r["status"] == "conflict"]

    def test_number_conflict_detected(self, tmp_path):
        kb = LocalKnowledgeAdapter(tmp_path / "kb")
        kb.push(KnowledgeNote(title="招商银行因违规被处罚",
                              content="营收 999.0 亿元", category="机构舆情"))

        class Searcher(LocalKnowledgeAdapter):
            def search(self, query, limit=5):
                idx = self._load_index()
                return [{"title": e["title"],
                         "snippet": Path(e["path"]).read_text(encoding="utf-8")}
                        for e in idx["entries"][:limit]]

        # 注意：库中条目正文的“营收 999.0”与爬取的“营收 100.5”冲突
        items = [{"title": "招商银行因违规被处罚", "content": "营收 100.5 亿元"}]
        report = verify_against_knowledge_base(items, adapter=Searcher(tmp_path / "kb"))
        r = report["results"][0]
        assert r["status"] == "conflict"
        assert r["conflicts"][0]["label"] == "营收"
        assert r["conflicts"][0]["crawled"] == "100.5"
        assert r["conflicts"][0]["knowledge"] == ["999.0"]


# ════════════════ 7. CLI ════════════════

class TestCLI(_V760Fixtures):
    def test_cli_search_with_patched_adapter(self, capsys):
        class FakeAdapter:
            name = "fake"
            def search(self, query, limit=5):
                return [{"title": "命中条目", "snippet": query}]
        import run_knowledge
        with patch.object(ks, "get_adapter", lambda name=None, **kw: FakeAdapter()):
            rc = run_knowledge.main(["--search", "招商银行", "--target", "local"])
        assert rc == 0
        assert "命中条目" in capsys.readouterr().out

    def test_cli_preview_output_isolated(self, tmp_path, capsys):
        """--output 必须落到调用方指定目录，不污染真实项目。"""
        snap_dir = tmp_path / "snaps"
        snap_dir.mkdir()
        (snap_dir / "s1.json").write_text(json.dumps({
            "articles": [{"title": "测试文章", "source": "src",
                          "sentiment": "positive", "severity": "中性",
                          "publish_time": "2026-08-30 10:00:00",
                          "sentiment_score": 0.5, "url": "https://x.cn",
                          "target_name": "测试机构"}]},
            ensure_ascii=False), encoding="utf-8")
        out = tmp_path / "preview.md"
        # 直接调用 summarize（依赖 aggregate_snapshots 真实目录）→ 注入临时快照目录后 patch 返回值
        orig = ks.aggregate_snapshots
        agg = orig(snapshot_dir=snap_dir)
        with patch.object(ks, "aggregate_snapshots",
                          lambda snapshot_dir=None, days=0: agg):
            import run_knowledge
            rc = run_knowledge.main(["--mode", "overall", "--output", str(out)])
        assert rc == 0
        assert out.exists() and "总体汇总" in out.read_text(encoding="utf-8")
        assert not (SKILL_DIR / "preview.md").exists()

    def test_cli_verify(self, tmp_path, capsys):
        kb = LocalKnowledgeAdapter(tmp_path / "kb")
        kb.push(KnowledgeNote(title="测试文章", content="无数字", category="x"))
        items_file = tmp_path / "items.json"
        items_file.write_text(json.dumps(
            [{"title": "测试文章", "content": ""}], ensure_ascii=False),
            encoding="utf-8")
        with patch.object(ks, "get_adapter",
                          lambda name=None, **kw: LocalKnowledgeAdapter(tmp_path / "kb")):
            import run_knowledge
            rc = run_knowledge.main(["--verify", str(items_file),
                                     "--target", "local"])
        assert rc == 0
        report = json.loads(capsys.readouterr().out)
        assert report["verified"] == 1


# ════════════════ 8. 版本同步 ════════════════

class TestVersionV760(_V760Fixtures):
    def test_skill_version_bumped(self):
        from _version import CURRENT_VERSION
        import scripts
        assert scripts.__version__ == CURRENT_VERSION
        meta = json.loads((SKILL_DIR / "_meta.json").read_text(encoding="utf-8"))
        assert meta["version"] == CURRENT_VERSION

# ════════════════ 原 test_v770_optimizations.py ════════════════
# -*- coding: utf-8 -*-
"""v7.7.0 升级回归测试 — 四模块全面优化

覆盖：
1. 信息爬取：AdaptiveCrawlPolicy（早停/恢复解除/并发降级/全域沦陷）
   + batch_smart_crawl 自适应分批（早停跳过剩余/去重/统计）
2. 语音交互：知识库语音指令路由（总结/负面/机构名/检索/校对/帮助）
   + TTS 数字归一化
3. 下载：已存在跳过 / 断点续传（Range 206）/ 200 全量回落 /
   sha256 校验 / min_bytes 拒收 / batch_download 并发统计
4. 分析：Sortino/胜率/极值扩展指标 / 指标缓存命中 /
   nav_trend_analysis 趋势四档

全部离线（FakeSessionV770 / 纯函数 / monkeypatch），不发网络请求、
不写真实项目目录。
"""
import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest

import analyzer as az
import crawl_enhancer as ce
import http_utils as hu
import voice_interface as vi


# ──────────────── 通用假对象 ────────────────

class FakeRespV770:
    """鸭子类型模拟 StdlibResponse（download_file 成功分支读取的属性）。"""

    def __init__(self, code=200, content=b"", headers=None, encoding="utf-8"):
        self.code = code
        self.content = content
        self.headers = headers or {}
        self._encoding = encoding
        self.text = content.decode(encoding, errors="replace")


class FakeSessionV770:
    """按调用次序逐个弹出响应/异常的假 session。"""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def get(self, url, headers=None, timeout=30, **kw):
        self.calls.append({"url": url, "headers": dict(headers or {})})
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _nav_series(n, base=1.0, step=0.002):
    """单调上行净值序列（dict 形态）。"""
    return [{"date": f"2026-01-{(i % 28) + 1:02d}",
             "nav": base * (1 + step * i)} for i in range(n)]


# ════════════════ 1. 爬取自适应策略 ════════════════

class TestAdaptiveCrawlPolicy:
    def _fail(self, url="http://x.cn/a"):
        return ce.FetchResult(url=url, status=ce.STATUS_ERROR, error="blocked")

    def _ok(self, url="http://x.cn/a"):
        return ce.FetchResult(url=url, status=ce.STATUS_OK, html="ok", text_len=2)

    def test_early_stop_when_all_failed(self):
        p = ce.AdaptiveCrawlPolicy(min_samples=3)
        for _ in range(3):
            p.record(self._fail(), set())
        assert p.should_stop() is True
        assert p.snapshot()["stop_reason"] == "all_failed"

    def test_no_early_stop_below_min_samples(self):
        p = ce.AdaptiveCrawlPolicy(min_samples=8)
        for _ in range(5):
            p.record(self._fail(), set())
        assert p.should_stop() is False

    def test_success_clears_early_stop(self):
        p = ce.AdaptiveCrawlPolicy(min_samples=2)
        p.record(self._fail(), set())
        p.record(self._fail(), set())
        assert p.should_stop() is True
        p.record(self._ok(), set())
        assert p.should_stop() is False
        assert p.snapshot()["early_stopped"] is False

    def test_consecutive_fail_triggers_downgrade(self):
        p = ce.AdaptiveCrawlPolicy(downgrade_after=3)
        for _ in range(3):
            p.record(self._fail(), set())
        assert p.should_downgrade() is True
        assert p.snapshot()["downgrades"] == 1
        assert p.should_downgrade() is False      # 计数已清零

    def test_degraded_concurrency_floor(self):
        assert ce.AdaptiveCrawlPolicy.degraded_concurrency(4) == 2
        assert ce.AdaptiveCrawlPolicy.degraded_concurrency(1) == 1

    def test_all_domains_disabled_stops(self):
        p = ce.AdaptiveCrawlPolicy()

        class DeadHealth:
            def is_available(self, d):
                return False

        assert p.should_stop(DeadHealth(), {"a.cn", "b.cn"}) is True
        assert p.snapshot()["stop_reason"] == "domains_disabled"


class FakeFetcher:
    """按 URL 标记决定成败的注入抓取器。"""

    def __init__(self):
        self.fetched = []

    def fetch(self, url, use_api=True, use_browser=False):
        self.fetched.append(url)
        if "#ok" in url:
            return ce.FetchResult(url=url, status=ce.STATUS_OK,
                                  html="x" * 300, text_len=300, source="http")
        return ce.FetchResult(url=url, status=ce.STATUS_ERROR, error="blocked")


class TestBatchSmartCrawlV77:
    def test_stats_and_adaptive_snapshot(self):
        urls = ["http://a1.cn/#ok", "http://a2.cn/#ok",
                "http://a3.cn/#ok", "http://a4.cn/fail"]
        out = ce.batch_smart_crawl(urls, concurrency=2,
                                   rate_map={"default": 0.0},
                                   fetcher=FakeFetcher())
        st = out["stats"]
        assert st["ok"] == 3 and st["total"] == 4
        assert st["success_rate"] == 0.75
        assert st["elapsed"] >= 0 and st["avg_elapsed"] >= 0
        assert st["adaptive"]["early_stopped"] is False

    def test_early_stop_skips_remaining(self):
        urls = [f"http://d{i}.cn/fail" for i in range(30)]
        out = ce.batch_smart_crawl(urls, concurrency=2,
                                   rate_map={"default": 0.0},
                                   fetcher=FakeFetcher(),
                                   early_stop_min_samples=4)
        st = out["stats"]
        assert st["fetched"] < 30
        assert st["skipped_stopped"] > 0
        assert st["adaptive"]["early_stopped"] is True

    def test_dedup_skips_repeated_url(self, tmp_path):
        dedup = tmp_path / "seen.json"
        urls = ["http://dup.cn/a#ok", "http://dup.cn/a#ok",
                "http://dup.cn/b#ok"]
        out = ce.batch_smart_crawl(urls, concurrency=1,
                                   rate_map={"default": 0.0},
                                   dedup_file=str(dedup),
                                   fetcher=FakeFetcher())
        assert out["stats"]["skipped_dup"] == 1
        assert out["stats"]["fetched"] == 2


# ════════════════ 2. 语音知识库指令 ════════════════

class TestVoiceKnowledgeRouting:
    def test_non_kb_text_returns_none(self):
        assert vi.handle_knowledge_command("爬一下贵州茅台最近7天的舆情") is None
        assert vi.handle_knowledge_command("") is None

    def test_sync_overall_command(self):
        with patch.object(vi, "_kb_cmd_sync",
                          side_effect=lambda t, m, n: f"{t}|{m}|{n}") as m:
            assert vi.handle_knowledge_command("总结到知识库") == "None|overall|"
            m.assert_called_once()

    def test_sync_negative_into_dify(self):
        with patch.object(vi, "_kb_cmd_sync",
                          side_effect=lambda t, m, n: f"{t}|{m}|{n}"):
            assert vi.handle_knowledge_command("负面总结进dify") == "dify|negative|"

    def test_sync_target_name_extracted(self):
        with patch.object(vi, "_kb_cmd_sync",
                          side_effect=lambda t, m, n: f"{t}|{m}|{n}"):
            assert vi.handle_knowledge_command(
                "总结贵州茅台到知识库") == "None|target|贵州茅台"

    def test_sync_ima_target(self):
        with patch.object(vi, "_kb_cmd_sync",
                          side_effect=lambda t, m, n: f"{t}|{m}|{n}"):
            assert vi.handle_knowledge_command("同步到 ima") == "ima|overall|"

    def test_search_keyword_extracted(self):
        with patch.object(vi, "_kb_cmd_search",
                          side_effect=lambda k: f"SEARCH:{k}"):
            assert vi.handle_knowledge_command(
                "查一下知识库里的招商银行") == "SEARCH:招商银行"

    def test_search_without_keyword_falls_through(self):
        assert vi.handle_knowledge_command("查一下知识库") is None

    def test_verify_command(self):
        with patch.object(vi, "_kb_cmd_verify", return_value="VERIFY"):
            assert vi.handle_knowledge_command("用知识库校对") == "VERIFY"
            assert vi.handle_knowledge_command("和知识库比对一下") == "VERIFY"

    def test_handle_text_routes_help(self):
        vc = vi.VoiceChat(tts=False, chat=lambda t: {"reply": "CHAT"})
        assert vc.handle_text("命令") == vi.VOICE_HELP
        assert vc.handle_text("帮助") == vi.VOICE_HELP

    def test_handle_text_routes_kb_before_chat(self):
        vc = vi.VoiceChat(tts=False, chat=lambda t: {"reply": "CHAT"})
        with patch.object(vi, "_kb_cmd_verify", return_value="VERIFY"):
            assert vc.handle_text("用知识库校对") == "VERIFY"
        assert vc.handle_text("茅台舆情") == "CHAT"

    def test_tts_number_normalization(self):
        assert vi._normalize_numbers_for_tts("涨幅82.5%，新增+5家") == \
            "涨幅百分之82.5，新增5家"

    def test_summarize_for_speech_strips_markdown_url(self):
        reply = "**要点**：详情见 https://example.com/x 的内容"
        out = vi.summarize_for_speech(reply)
        assert "https" not in out and "**" not in out

    def test_kb_cmd_sync_no_data_message(self):
        class FakeKs:
            @staticmethod
            def sync_to_knowledge_base(**kw):
                return {"target": "local", "pushed": 0, "skipped": 0,
                        "failed": [], "message": "无可总结的数据（快照为空）"}
        with patch.object(vi, "_kb_import", return_value=FakeKs):
            assert "快照为空" in vi._kb_cmd_sync(None, "overall", "")

    def test_kb_cmd_verify_empty_snapshots(self):
        class FakeKs:
            @staticmethod
            def aggregate_snapshots():
                return {"articles": []}
        with patch.object(vi, "_kb_import", return_value=FakeKs):
            assert "快照为空" in vi._kb_cmd_verify()


# ════════════════ 3. 下载优化 ════════════════

class TestDownloadV77:
    PDF_HEADERS = {"Content-Type": "application/pdf"}

    def test_skip_existing_without_http_call(self, tmp_path):
        (tmp_path / "a.pdf").write_bytes(b"%PDF-old")
        fs = FakeSessionV770([])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs)
        assert got == str(tmp_path / "a.pdf")
        assert fs.calls == []                      # 未发任何请求

    def test_overwrite_forces_redownload(self, tmp_path):
        (tmp_path / "a.pdf").write_bytes(b"%PDF-old")
        fs = FakeSessionV770([FakeRespV770(content=b"%PDF-new", headers=self.PDF_HEADERS)])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs, overwrite=True)
        assert got and Path(got).read_bytes() == b"%PDF-new"

    def test_resume_range_206_appends(self, tmp_path):
        (tmp_path / "a.pdf.part").write_bytes(b"head")
        fs = FakeSessionV770([FakeRespV770(code=206, content=b"tail",
                                   headers=self.PDF_HEADERS)])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs)
        assert got and Path(got).read_bytes() == b"headtail"
        assert not (tmp_path / "a.pdf.part").exists()
        assert fs.calls[0]["headers"]["Range"] == "bytes=4-"

    def test_resume_unsupported_falls_back_full(self, tmp_path):
        (tmp_path / "a.pdf.part").write_bytes(b"head")
        fs = FakeSessionV770([FakeRespV770(code=200, content=b"%PDF-full",
                                   headers=self.PDF_HEADERS)])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs)
        assert got and Path(got).read_bytes() == b"%PDF-full"

    def test_no_part_file_no_range_header(self, tmp_path):
        fs = FakeSessionV770([FakeRespV770(content=b"%PDF-1.4", headers=self.PDF_HEADERS)])
        hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                         filename="a.pdf", session=fs)
        assert "Range" not in fs.calls[0]["headers"]

    def test_sha256_mismatch_rejects_and_cleans(self, tmp_path):
        fs = FakeSessionV770([FakeRespV770(content=b"abc", headers=self.PDF_HEADERS)])
        wrong = hashlib.sha256(b"xyz").hexdigest()
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs,
                               expect_sha256=wrong)
        assert got is None
        assert not (tmp_path / "a.pdf").exists()

    def test_sha256_match_passes(self, tmp_path):
        body = b"%PDF-1.4 good"
        fs = FakeSessionV770([FakeRespV770(content=body, headers=self.PDF_HEADERS)])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs,
                               expect_sha256=hashlib.sha256(body).hexdigest())
        assert got is not None

    def test_min_bytes_rejects_too_small(self, tmp_path):
        fs = FakeSessionV770([FakeRespV770(content=b"%PDF", headers=self.PDF_HEADERS)])
        got = hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                               filename="a.pdf", session=fs, min_bytes=100)
        assert got is None

    def test_atomic_write_leaves_no_part_on_success(self, tmp_path):
        fs = FakeSessionV770([FakeRespV770(content=b"%PDF-1.4", headers=self.PDF_HEADERS)])
        hu.download_file("http://a.cn/x.pdf", save_dir=str(tmp_path),
                         filename="a.pdf", session=fs)
        assert list(tmp_path.glob("*.part")) == []

    def test_file_sha256_helper(self, tmp_path):
        p = tmp_path / "x.bin"
        p.write_bytes(b"hello")
        assert hu.file_sha256(str(p)) == hashlib.sha256(b"hello").hexdigest()


class TestBatchDownload:
    def test_batch_ok_and_failed(self, tmp_path):
        fs = FakeSessionV770([
            FakeRespV770(content=b"%PDF-1", headers={"Content-Type": "application/pdf"}),
            ConnectionError("refused"),
        ])
        out = hu.batch_download(["http://bd1.cn/x.pdf", "http://bd2.cn/y.pdf"],
                                save_dir=str(tmp_path), concurrency=2,
                                session=fs)
        assert out["total"] == 2
        assert out["ok"] == 1
        assert out["failed"] == ["http://bd2.cn/y.pdf"]
        ok_path = out["files"]["http://bd1.cn/x.pdf"]
        assert Path(ok_path).read_bytes() == b"%PDF-1"

    def test_batch_empty(self, tmp_path):
        out = hu.batch_download([], save_dir=str(tmp_path))
        assert out == {"total": 0, "ok": 0, "failed": [], "files": {},
                       "elapsed": out["elapsed"]}


# ════════════════ 4. 分析优化 ════════════════

class TestRiskMetricsV77:
    def test_extended_metrics_present(self):
        m = az.calculate_risk_metrics(_nav_series(120))
        for key in ("sortino_ratio", "win_rate", "best_day", "worst_day",
                    "sharpe_ratio", "calmar_ratio"):
            assert key in m, f"缺少指标 {key}"
        assert 0.0 < m["win_rate"] <= 1.0
        assert m["best_day"] >= m["worst_day"]

    def test_sortino_not_below_sharpe_for_uptrend(self):
        # 带回调的震荡上行（存在下行波动，下行偏差 ≥ 总体波动的下限成立）
        series = [{"date": f"d{i}", "nav": 1.0 + 0.002 * i
                   - (0.006 if i % 7 == 0 else 0.0)} for i in range(120)]
        m = az.calculate_risk_metrics(series)
        assert m["sortino_ratio"] >= m["sharpe_ratio"] - 0.01

    def test_metrics_cache_hit(self):
        series = _nav_series(80, step=0.001)
        az.calculate_risk_metrics(series)          # 预热入缓存
        with patch.object(az, "_pct_changes",
                          wraps=az._pct_changes) as spy:
            m2 = az.calculate_risk_metrics(list(series))
        assert spy.call_count == 0                 # 命中缓存，未重算
        assert "annualized_return" in m2

    def test_cache_does_not_share_across_rf(self):
        series = _nav_series(60, step=0.003)
        m1 = az.calculate_risk_metrics(series, risk_free_rate=0.02)
        m2 = az.calculate_risk_metrics(series, risk_free_rate=0.05)
        assert m1["sharpe_ratio"] != m2["sharpe_ratio"]

    def test_legacy_dict_path_still_estimate(self):
        m = az.calculate_risk_metrics({"1year": 15.67})
        assert m.get("estimate") is True


class TestNavTrendAnalysis:
    def test_uptrend_label(self):
        t = az.nav_trend_analysis(_nav_series(120, step=0.002))
        assert t["trend"] in ("强上行", "缓步上行")
        assert t["annualized_slope"] > 0
        assert t["at_high"] is True and t["off_peak"] == 0.0

    def test_downtrend_label(self):
        down = [{"date": f"d{i}", "nav": 1.0 - 0.004 * i} for i in range(120)]
        t = az.nav_trend_analysis(down)
        assert t["trend"] == "下行"
        assert t["off_peak"] > 0.05

    def test_window_returns(self):
        t = az.nav_trend_analysis(_nav_series(120, step=0.002))
        assert "return_20d" in t and "return_60d" in t
        assert t["return_20d"] > 0

    def test_vol_ratio_recent(self):
        t = az.nav_trend_analysis(_nav_series(120))
        assert "vol_ratio_recent20" in t

    def test_insufficient_data(self):
        t = az.nav_trend_analysis(_nav_series(5))
        assert t == {"insufficient_data": True, "points": 5}

    def test_report_includes_trend_section(self):
        product = {
            "product_name": "测试成长", "product_code": "000001",
            "historical_nav": _nav_series(120, step=0.002),
            "holdings": {},
        }
        report = az.analyze_product(product)
        assert "趋势（v7.7）" in report
        assert "索提诺比率" in report


# ════════════════ 5. 版本一致性 ════════════════

class TestVersionV770:
    def test_package_version_770(self):
        from _version import CURRENT_VERSION
        import scripts
        assert scripts.__version__ == CURRENT_VERSION

    def test_new_exports(self):
        import scripts
        for name in ("nav_trend_analysis", "AdaptiveCrawlPolicy",
                     "handle_knowledge_command", "batch_download",
                     "file_sha256"):
            assert name in scripts.__all__, f"__all__ 缺少 {name}"
            assert hasattr(scripts, name)
