"""登录会话/金融翻译 — 合并主题套件（v12.5 瘦身：多文件 → 单文件，测试逻辑不变）。"""
from __future__ import annotations

# ════════════════ 原 test_v1200_login_session.py ════════════════
# -*- coding: utf-8 -*-
"""
v12.0.0 测试套件 — 登录态中枢 login_session

全部离线：档案目录用 set_profile_dir 改道到 tmp_path（源码树里不留任何会话材料），
探测函数用 monkeypatch 替换 http_utils.http_get，不联网、不起浏览器。

覆盖：
1. 四种导入形式  — JSON 数组 / storage_state / Netscape cookies.txt / 裸 Cookie 头
2. 档案生命周期  — 建、查、改、重命名、删；域后缀匹配；注入条数
3. 脱敏          — summary / list_profiles / login_status_report 一律不含 Cookie 值
4. 健康度        — fresh / expiring / expired / session_only
5. 错误码        — 与 pipeline_runner 同口径（code/reason/next_step 三件套）
6. check_login   — 过期短路、已登录、登录墙、网络失败、判不出
7. wait_for_manual_login — 缺 playwright 时的降级返回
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

import login_session as ls  # noqa: E402

SECRET = "sup3r-secret-token-value"


@pytest.fixture(autouse=True)
def isolated_dir(tmp_path, monkeypatch):
    """档案目录改道包外，跑完恢复。"""
    original = ls.PROFILE_DIR
    ls.set_profile_dir(str(tmp_path / "login_profiles"))
    yield
    ls.PROFILE_DIR = original


def _cookies(offset_days: float = 30):
    return [{"name": "session_token", "value": SECRET, "domain": ".eastmoney.com",
             "path": "/", "expires": int(time.time()) + int(offset_days * 86400),
             "httpOnly": True, "secure": True},
            {"name": "userid", "value": "9527", "domain": "eastmoney.com",
             "path": "/", "expires": int(time.time()) + int(offset_days * 86400)}]


# ─── 1) 四种导入形式 ────────────────────────────────────────────────────────

def test_add_profile_from_cookie_header():
    s = ls.add_profile("eastmoney", "quote.eastmoney.com",
                       cookie_text=f"Cookie: ut={SECRET}; uid=9527")
    assert s["kind"] == "cookie_header"
    assert s["cookie_count"] == 2
    assert SECRET not in json.dumps(s, ensure_ascii=False)


def test_add_profile_from_json_array_file(tmp_path):
    path = tmp_path / "ext.json"
    path.write_text(json.dumps(_cookies()), encoding="utf-8")
    s = ls.add_profile("em2", "eastmoney.com", cookie_file=str(path))
    assert s["kind"] == "cookie_json" and s["cookie_count"] == 2
    assert sorted(s["auth_cookies"]) == ["session_token", "userid"]


def test_add_profile_from_storage_state_dict():
    state = {"cookies": _cookies(), "origins": [
        {"origin": "https://eastmoney.com", "localStorage": []}]}
    s = ls.add_profile("em3", "eastmoney.com", cookies=state)
    assert s["kind"] == "storage_state"
    prof = ls.get_profile("em3")
    assert prof.origins and prof.host == "eastmoney.com"


def test_add_profile_from_netscape_txt(tmp_path):
    body = ("# Netscape HTTP Cookie File\n"
            ".eastmoney.com\tTRUE\t/\tTRUE\t1900000000\tut\t{}\n"
            "# comment line\n".format(SECRET))
    path = tmp_path / "cookies.txt"
    path.write_text(body, encoding="utf-8")
    s = ls.add_profile("em4", "eastmoney.com", cookie_file=str(path))
    assert s["kind"] == "cookies_txt"
    assert ls.cookie_header("quote.eastmoney.com", "em4").startswith("ut=")


def test_sniff_unknown_format_raises():
    with pytest.raises(ls.LoginError) as exc:
        ls.add_profile("bad", "x.com", cookie_text="这不是 cookie")
    assert exc.value.code == "E_COOKIE_UNKNOWN_FORMAT"
    assert exc.value.next_step


def test_sniff_bad_json_raises():
    with pytest.raises(ls.LoginError) as exc:
        ls.add_profile("bad2", "x.com", cookie_text='{"cookies": [')
    assert exc.value.code == "E_COOKIE_BAD_JSON"


def test_missing_cookie_sources_and_file():
    with pytest.raises(ls.LoginError) as exc:
        ls.add_profile("none", "x.com")
    assert exc.value.code == "E_PROFILE_NO_COOKIES"
    with pytest.raises(ls.LoginError) as exc2:
        ls.add_profile("nofile", "x.com", cookie_file="Z:/nope/cookies.txt")
    assert exc2.value.code == "E_COOKIE_FILE_MISSING"


def test_no_domain_and_empty_parse():
    with pytest.raises(ls.LoginError) as exc:
        ls.add_profile("d", "")
    assert exc.value.code == "E_PROFILE_NO_DOMAIN"
    with pytest.raises(ls.LoginError) as exc2:
        ls.add_profile("d2", "x.com", cookies=[{"value": "没有名字"}])
    assert exc2.value.code == "E_PROFILE_EMPTY_COOKIES"


# ─── 2) 档案生命周期与域匹配 ────────────────────────────────────────────────

def test_profile_name_sanitized_no_traversal():
    s = ls.add_profile("../../evil/name", "eastmoney.com", cookies=_cookies())
    assert s["name"] == "evil_name"
    prof = ls.get_profile("../../evil/name")
    assert prof.path.parent == ls.PROFILE_DIR
    assert ".." not in prof.path.name


def test_cookies_for_domain_suffix_and_header_shape():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    picked = ls.cookies_for("quote.eastmoney.com")
    assert {c["name"] for c in picked} == {"session_token", "userid"}
    assert ls.cookies_for("other.com") == []
    header = ls.cookie_header("eastmoney.com")
    assert "=" in header and header.count(";") == 1


def test_apply_to_session_injects_jar_and_header():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())

    class FakeJar:
        def __init__(self):
            self.seen = []

        def set_cookie(self, c):
            self.seen.append(c)

    class FakeSession:
        def __init__(self):
            self.cookies = FakeJar()
            self.headers = {}

    sess = FakeSession()
    n = ls.apply_to_session(sess, "https://quote.eastmoney.com/all")
    assert n == 2
    assert len(sess.cookies.seen) == 2
    assert SECRET in sess.headers["Cookie"]


def test_apply_to_session_no_match_returns_zero():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())

    class S:
        cookies = None
        headers = {}

    assert ls.apply_to_session(S(), "xueqiu.com") == 0


def test_update_rename_remove_flow():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    upd = ls.update_profile("eastmoney", notes="扫码来的", probe_url="https://x/")
    assert upd["notes"] == "扫码来的" and upd["probe_url"] == "https://x/"
    with pytest.raises(ls.LoginError) as exc:
        ls.update_profile("eastmoney", cookies=[1])
    assert exc.value.code == "E_PROFILE_FIELD_READONLY"
    renamed = ls.rename_profile("eastmoney", "em-main")
    assert renamed["name"] == "em-main"
    assert ls.get_profile("em-main").notes == "扫码来的"
    assert ls.remove_profile("em-main")["removed"] == "em-main"
    with pytest.raises(ls.LoginError) as exc2:
        ls.get_profile("em-main")
    assert exc2.value.code == "E_PROFILE_NOT_FOUND"


def test_list_profiles_domain_filter():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    ls.add_profile("xueqiu", "xueqiu.com",
                   cookies=[{"name": "xq_a_token", "value": SECRET,
                             "domain": ".xueqiu.com", "path": "/",
                             "expires": int(time.time()) + 86400 * 5}])
    assert len(ls.list_profiles()) == 2
    assert [p["name"] for p in ls.list_profiles("sub.eastmoney.com")] == ["eastmoney"]
    assert SECRET not in json.dumps(ls.list_profiles(), ensure_ascii=False)


# ─── 3) 健康度 ─────────────────────────────────────────────────────────────

def test_health_statuses():
    ls.add_profile("fresh", "a.com", cookies=_cookies(30))
    ls.add_profile("expiring", "b.com", cookies=_cookies(1))
    ls.add_profile("dead", "c.com", cookies=_cookies(-3))
    ls.add_profile("sess", "d.com", cookies=[{"name": "s", "value": "1",
                                             "domain": "d.com", "path": "/"}])
    got = {p["name"]: p["status"] for p in ls.list_profiles()}
    assert got == {"fresh": "fresh", "expiring": "expiring",
                   "dead": "expired", "sess": "session_only"}


def test_login_status_report_buckets():
    ls.add_profile("dead", "c.com", cookies=_cookies(-3))
    rep = ls.login_status_report()
    assert rep["total"] == 1
    assert rep["by_status"]["expired"] == ["dead"]
    assert "重新登录" in rep["next_step"]
    assert SECRET not in json.dumps(rep, ensure_ascii=False)


def test_storage_state_export_shape(tmp_path):
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    ss = ls.storage_state("eastmoney")
    assert set(ss) == {"cookies", "origins"}
    assert all("expires" in c for c in ss["cookies"])
    out = ls.write_storage_state("eastmoney", str(tmp_path / "sub" / "ss.json"))
    assert Path(out).is_file()
    assert json.loads(Path(out).read_text(encoding="utf-8"))["cookies"]


def test_browser_context_kwargs_and_reject():
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    kw = ls.browser_context_kwargs("eastmoney")
    assert kw["storage_state"]["cookies"]

    class Ctx:
        def add_cookies(self, payload):
            raise RuntimeError("domain mismatch")

    with pytest.raises(ls.LoginError) as exc:
        ls.apply_to_browser_context(Ctx(), "eastmoney")
    assert exc.value.code == "E_BROWSER_COOKIE_REJECT"


# ─── 4) check_login ────────────────────────────────────────────────────────

class _Resp:
    def __init__(self, text="", status=200):
        self.text = text
        self.status_code = status
        self.content = text.encode("utf-8")


def test_check_login_expired_short_circuits(monkeypatch):
    ls.add_profile("dead", "c.com", cookies=_cookies(-3))

    def _boom(*a, **k):
        raise AssertionError("过期档案不该发请求")

    import http_utils as hu
    monkeypatch.setattr(hu, "http_get", _boom)
    res = ls.check_login(name="dead")
    assert res["logged_in"] is False and res["verdict"] == "expired"
    assert "wait_for_manual_login" in res["next_step"]


def test_check_login_logged_in(monkeypatch):
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    import http_utils as hu
    seen = {}

    def fake_get(url, **kw):
        seen["url"] = url
        seen["session_headers"] = getattr(kw.get("session"), "headers", {})
        return _Resp("<html>个人中心 退出登录</html>")

    monkeypatch.setattr(hu, "http_get", fake_get)
    res = ls.check_login(name="eastmoney")
    assert res["logged_in"] is True and res["verdict"] == "logged_in"
    assert res["cookies_injected"] == 2
    assert SECRET in seen["session_headers"]["Cookie"]


def test_check_login_wall_and_403(monkeypatch):
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    import http_utils as hu
    monkeypatch.setattr(hu, "http_get",
                        lambda url, **kw: _Resp("<div>请先登录</div>"))
    res = ls.check_login(name="eastmoney")
    assert res["logged_in"] is False and res["verdict"] == "logged_out"
    assert res["evidence"]["login_wall_seen"] is True

    monkeypatch.setattr(hu, "http_get",
                        lambda url, **kw: _Resp("blocked", status=403))
    res2 = ls.check_login(name="eastmoney")
    assert res2["verdict"] == "http_403"
    assert "AntiBlockPipeline" in res2["next_step"]


def test_check_login_unknown_and_unreachable(monkeypatch):
    ls.add_profile("eastmoney", "eastmoney.com", cookies=_cookies())
    import http_utils as hu
    monkeypatch.setattr(hu, "http_get", lambda url, **kw: _Resp("<p>行情</p>"))
    res = ls.check_login(name="eastmoney")
    assert res["logged_in"] is None and res["verdict"] == "unknown"
    assert "success_markers" in res["next_step"]

    monkeypatch.setattr(hu, "http_get", lambda url, **kw: None)
    monkeypatch.setattr(hu, "get_diagnostic",
                        lambda code, url: {"title": "超时", "suggestion": "降低并发"})
    res2 = ls.check_login(name="eastmoney")
    assert res2["verdict"] == "unreachable" and res2["logged_in"] is None
    assert "降低并发" in res2["next_step"]


def test_check_login_without_target_raises():
    with pytest.raises(ls.LoginError) as exc:
        ls.check_login()
    assert exc.value.code == "E_CHECK_NO_TARGET"


# ─── 5) 人工登录降级与自检 ─────────────────────────────────────────────────

def test_wait_for_manual_login_without_playwright(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def _blocked(name, *a, **k):
        if name.startswith("playwright"):
            raise ImportError("no playwright")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _blocked)
    out = ls.wait_for_manual_login("x", "https://xueqiu.com/login")
    assert out["ok"] is False
    assert out["reason"] == "playwright_not_installed"
    assert "pip install playwright" in out["next_step"]


def test_self_check_ok():
    assert ls.self_check()["ok"] is True


def test_to_epoch_accepts_common_shapes():
    assert ls._to_epoch(1900000000) == 1900000000.0
    assert ls._to_epoch(1900000000000) == 1900000000.0
    assert ls._to_epoch("1900000000") == 1900000000.0
    assert ls._to_epoch("2026-10-01 12:00:00")
    assert ls._to_epoch("2026-10-01T12:00:00Z")
    assert ls._to_epoch("不是时间") is None
    assert ls._to_epoch(None) is None

# ════════════════ 原 test_v1240_translation.py ════════════════
# -*- coding: utf-8 -*-
"""v12.4.0 翻译契约测试：全离线，不访问真实网络。"""

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import translate_utils as tu  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_translation(monkeypatch):
    tu.clear_translation_cache()
    monkeypatch.delenv("TENCENTCLOUD_SECRETID", raising=False)
    monkeypatch.delenv("TENCENTCLOUD_SECRETKEY", raising=False)
    yield
    tu.clear_translation_cache()


def test_glossary_case_plural_boundaries_and_idempotence():
    text = "GDP, gdp and analysts expect basis points; the index and indices rose."
    marked = tu.translate_financial_terms(text)
    assert "GDP(国内生产总值)" in marked
    assert "gdp(国内生产总值)" in marked
    assert "analysts(分析师)" in marked
    assert "basis points(基点)" in marked
    assert "indices(指数)" in marked
    assert tu.translate_financial_terms(marked) == marked
    assert tu.translate_financial_terms(marked) == marked


@pytest.mark.parametrize("text", [
    "Long-term investors benefit.",
    "Short-term trading costs.",
    "The company announced a buy-back.",
    "A buy back plan was approved.",
])
def test_ambiguous_terms_do_not_mislabel(text):
    marked = tu.translate_financial_terms(text)
    assert "做多" not in marked
    assert "做空" not in marked
    assert "买入" not in marked


def test_longer_terms_win_and_word_boundaries_hold():
    marked = tu.translate_financial_terms("Federal Reserve federal reserves.")
    assert marked.startswith("Federal Reserve(美联储)")
    assert marked.count("(美联储)") == 2
    assert "federal reserves(美联储)" in marked
    assert "shareholders" in tu.translate_financial_terms("shareholders")
    assert "投资者" not in tu.translate_financial_terms("investor")  # 不猜未收录词


def test_language_detection_and_normalization():
    assert tu.detect_language("中文金融新闻") == "zh"
    assert tu.detect_language("The market and the economy") == "en"
    assert tu.detect_language("市場新聞です") == "ja"
    assert tu.detect_language("한국어 뉴스") == "ko"
    assert tu.detect_language("") == "unknown"
    assert tu.normalize_language("zh_CN") == "zh"
    assert tu.normalize_language("EN-us") == "en"
    assert tu.normalize_language("chinese") == "zh"
    assert tu.normalize_language("auto", allow_auto=True) == "auto"
    with pytest.raises(ValueError):
        tu.normalize_language("auto")
    with pytest.raises(ValueError):
        tu.normalize_language("not-a-language")


def test_none_and_terms_modes_are_explicit():
    none = tu.translate_text("GDP", mode="none")
    assert none["text"] == "GDP" and none["provider"] == "none"
    assert none["complete"] and none["terms"] == []
    terms = tu.translate_text("GDP", mode="terms")
    assert terms["text"] == "GDP(国内生产总值)"
    assert terms["provider"] == "glossary" and not terms["complete"]
    assert terms["terms"][0]["source"] == "GDP"
    assert not tu.translate_text("中文", mode="terms")["complete"]
    assert tu.translate_text("GDP", mode="terms")["text"] == "GDP(国内生产总值)"
    with pytest.raises(ValueError):
        tu.translate_text("GDP", mode="bad")


def test_injected_translator_priority_and_result_contract():
    calls = []

    def translator(text, source, target):
        calls.append((text, source, target))
        return "译文"

    item = tu.translate_text("GDP news", translator=translator,
                             extra_terms={"GDP": "临时国内生产总值"})
    assert calls == [("GDP news", "en", "zh")]
    assert item["text"] == "译文" and item["translation"] == "译文"
    assert item["provider"] == "translator" and item["complete"]
    assert item["cached"] is False and item["error_code"] == ""
    assert item["source_lang"] == "en" and item["target_lang"] == "zh"


def test_translator_callable_object_and_dict_result():
    class Translator:
        def translate(self, text, source_lang, target_lang):
            return {"text": f"{source_lang}>{target_lang}:{text}"}

    item = tu.translate_text("hello", translator=Translator())
    assert item["text"] == "en>zh:hello"


def test_auto_without_credentials_explicitly_degrades_to_glossary():
    item = tu.translate_text("GDP rose", mode="auto")
    assert item["provider"] == "glossary"
    assert item["error_code"] == "E_NO_CREDENTIALS"
    assert not item["complete"] and not item["cached"]
    assert item["text"] == "GDP(国内生产总值) rose"
    assert tu.translation_cache_info()["size"] == 0
    strict = tu.translate_text("GDP rose", mode="api", fallback=False)
    assert strict["text"] == "GDP rose" and strict["provider"] == "tencent"
    assert strict["error_code"] == "E_NO_CREDENTIALS" and not strict["complete"]


def test_api_failure_never_cached_and_secret_not_exposed(monkeypatch):
    monkeypatch.setenv("TENCENTCLOUD_SECRETID", "test-secret-id")
    monkeypatch.setenv("TENCENTCLOUD_SECRETKEY", "test-secret-key")
    calls = []

    def broken(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("test-secret-key must stay private")

    monkeypatch.setattr(tu._request, "urlopen", broken)
    first = tu.translate_text("GDP", mode="api")
    second = tu.translate_text("GDP", mode="api")
    assert len(calls) == 2
    assert first["provider"] == "glossary" and not first["complete"]
    assert first["error_code"] == "E_API_FAILED"
    assert "test-secret" not in repr(first)
    assert tu.translation_cache_info()["size"] == 0
    assert tu._try_api_translate("GDP") is None


def test_same_language_and_empty_text_do_not_call_translator():
    def unexpected(*args, **kwargs):
        raise AssertionError("must not be called")

    assert tu.translate_text("中文", translator=unexpected)["text"] == "中文"
    assert tu.translate_text("", translator=unexpected)["complete"]
    assert tu.translate_text("中文", target_lang="zh", mode="auto")["provider"] == "none"


def test_cache_hit_lru_ttl_and_inputs(monkeypatch):
    calls = []

    def translator(text, source, target):
        calls.append(text)
        return text + "-zh"

    first = tu.translate_text("GDP", translator=translator)
    second = tu.translate_text("GDP", translator=translator)
    assert not first["cached"] and second["cached"] and len(calls) == 1
    assert second is not first and second["terms"] is not first["terms"]
    info = tu.translation_cache_info()
    assert info["hits"] == 1 and info["misses"] == 1 and info["size"] == 1

    tu.translate_text("CPI", translator=translator)
    assert tu.translate_text("GDP", translator=translator)["cached"]
    assert tu.translate_text("PPI", translator=translator)["cached"] is False
    # 原文、语言或术语表不同不能串缓存。
    assert not tu.translate_text("GDP", target_lang="en", translator=translator)["cached"]
    assert not tu.translate_text("GDP", translator=translator,
                                 extra_terms={"GDP": "特别GDP"})["cached"]
    assert not tu.translate_text("GDP", mode="api", translator=translator,
                                 use_cache=False)["cached"]

    monkeypatch.setattr(tu, "_CACHE_MAXSIZE", 1)
    tu.clear_translation_cache()
    tu.translate_text("A", translator=translator)
    tu.translate_text("B", translator=translator)
    assert tu.translation_cache_info()["size"] == 1
    assert tu.translation_cache_info()["evictions"] == 1

    monkeypatch.setattr(tu, "_CACHE_TTL", -1)
    tu.translate_text("expired", translator=translator)
    assert tu.translation_cache_info()["expired"] == 1
    assert tu.translation_cache_info()["size"] == 0


def test_cache_key_distinguishes_injected_translator_instances():
    def one(text, source, target):
        return "one"

    def two(text, source, target):
        return "two"

    assert tu.translate_text("hello", translator=one)["text"] == "one"
    assert tu.translate_text("hello", translator=two)["text"] == "two"


def test_batch_order_and_worker_validation():
    def translator(text, source, target):
        return "译:" + text

    texts = ["first", "second", "third", "first"]
    out = tu.translate_batch(texts, translator=translator, workers=3)
    assert [item["text"] for item in out] == ["译:first", "译:second", "译:third", "译:first"]
    assert out[-1]["cached"]
    assert tu.translate_batch([]) == []
    with pytest.raises(ValueError):
        tu.translate_batch(["x"], workers=0)


def test_records_copy_fields_suffix_and_metadata():
    records = [{"title": "GDP", "summary": "", "content": "CPI report", "other": "keep"}]
    snapshot = copy.deepcopy(records)

    def translator(text, source, target):
        return "译:" + text

    out = tu.translate_records(records, translator=translator)
    assert records == snapshot and out is not records
    assert out[0]["title_zh"] == "译:GDP"
    assert out[0]["content_zh"] == "译:CPI report"
    assert "summary_zh" not in out[0]
    assert out[0]["other"] == "keep"
    assert out[0]["_translation"]["complete"]
    assert set(out[0]["_translation"]["fields"]) == {"title", "content"}
    en = tu.translate_records(records, target_lang="en", mode="none")
    assert en[0]["title_en"] == "GDP"
    assert en[0]["_translation"]["target_lang"] == "en"


def test_page_result_in_place_top_level_and_core():
    page = {"title": "GDP", "summary": "CPI", "content": "PPI",
            "meta_description": "Federal Reserve",
            "core": {"title": "GDP", "summary": "CPI", "content": "PPI"}}
    returned = tu.translate_page_result(page, mode="terms")
    assert returned is page
    assert page["title_zh"] == "GDP(国内生产总值)"
    assert page["meta_description_zh"] == "Federal Reserve(美联储)"
    assert page["core"]["title_zh"] == page["title_zh"]
    assert page["core"]["content_zh"] == "PPI(生产者物价指数)"
    assert set(page["_translation"]["fields"]) == {
        "title", "summary", "content", "meta_description", "core.title", "core.summary", "core.content"
    }
    assert page["_translation"]["provider"] == "glossary"
    none = tu.translate_page_result({"title": "GDP"}, mode="none")
    assert none["_translation"]["provider"] == "none"
    assert none["title_zh"] == "GDP"
    translated = tu.translate_page_result(
        {"title": "GDP"}, target_lang="en", mode="api",
        translator=lambda text, source, target: text.upper())
    assert translated["title_en"] == "GDP"
    assert translated["_translation"]["target_lang"] == "en"


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_tencent_success_and_wrapper(monkeypatch):
    monkeypatch.setenv("TENCENTCLOUD_SECRETID", "offline-id")
    monkeypatch.setenv("TENCENTCLOUD_SECRETKEY", "offline-key")
    seen = []

    def urlopen(req, timeout):
        seen.append((req, timeout))
        assert req.get_header("X-tc-action") == "TextTranslate"
        assert "Credential=offline-id/" in req.get_header("Authorization")
        assert "offline-key" not in req.get_header("Authorization")
        payload = json.loads(req.data.decode("utf-8"))
        assert payload == {"SourceText": "GDP", "Source": "en", "Target": "zh", "ProjectId": 0}
        return _FakeResponse({"Response": {"TargetText": "国内生产总值"}})

    monkeypatch.setattr(tu._request, "urlopen", urlopen)
    item = tu.translate_text("GDP", mode="api", timeout=3)
    assert item["text"] == "国内生产总值" and item["provider"] == "tencent"
    assert item["complete"] and item["error_code"] == ""
    assert seen[0][1] == 3
    assert tu.translate_text("GDP", mode="api")["cached"]
    assert tu._try_api_translate("GDP") == "国内生产总值"


def test_tencent_response_error_and_timeout(monkeypatch):
    monkeypatch.setenv("TENCENTCLOUD_SECRETID", "offline-id")
    monkeypatch.setenv("TENCENTCLOUD_SECRETKEY", "offline-key")
    monkeypatch.setattr(tu._request, "urlopen", lambda *a, **k: _FakeResponse({
        "Response": {"Error": {"Code": "InvalidParameter", "Message": "offline-key"}}
    }))
    item = tu.translate_text("GDP", mode="api")
    assert item["error_code"] == "E_API_ERROR" and item["api_error_code"] == "InvalidParameter"
    assert item["provider"] == "glossary" and not item["complete"]
    assert "offline-key" not in repr(item)
    assert tu._try_api_translate("GDP") is None

    def timeout(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(tu._request, "urlopen", timeout)
    timed = tu.translate_text("GDP", mode="api")
    assert timed["error_code"] == "E_TIMEOUT" and not timed["complete"]
    assert tu.translation_cache_info()["size"] == 0


def test_tencent_malformed_payload_is_failure(monkeypatch):
    monkeypatch.setenv("TENCENTCLOUD_SECRETID", "id")
    monkeypatch.setenv("TENCENTCLOUD_SECRETKEY", "key")
    monkeypatch.setattr(tu._request, "urlopen", lambda *a, **k: _FakeResponse({"Response": {}}))
    assert tu._try_api_translate("GDP") is None
    assert tu.translate_text("GDP", mode="api")["error_code"] == "E_API_FAILED"


def test_extra_terms_and_legacy_quick_translate(monkeypatch):
    marked = tu.translate_text("Widget rose", mode="terms",
                               extra_terms={"widget": "组件"})
    assert marked["text"] == "Widget(组件) rose"
    assert marked["terms"][0]["target"] == "组件"
    assert tu.quick_translate("GDP") == "GDP(国内生产总值)"
    assert tu.quick_translate("GDP", "none") == "GDP"
    monkeypatch.setattr(tu, "_try_api_translate", lambda *a, **k: None)
    assert tu.quick_translate("GDP", "api") == "GDP(国内生产总值)"


def test_self_check_offline():
    result = tu.self_check()
    assert result["ok"], result["failed"]
    assert all(item["ok"] for item in result["checks"])
    assert tu.translation_cache_info()["size"] == 0
