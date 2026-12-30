# -*- coding: utf-8 -*-
"""v12.6.0 强爬引擎主题测试：robots/sitemap/前沿/增量/SPA嵌入/分页/HTTP 底座。
全程离线，使用注入的 fake_fetcher，不发真实网络请求。
"""
from __future__ import annotations

import gzip
import io
import json
import os

import pytest

from scripts import crawl_engine_v2 as eng
from scripts import http_utils


SITE = "https://fn-example.test"


def _make_fetcher(pages: dict, etag: str = '"v1"', status_map: dict | None = None):
  calls = []

  def fetch(url, headers=None, timeout=20, max_bytes=0):
    calls.append((url, dict(headers or {})))
    code = (status_map or {}).get(url, 200 if url in pages else 404)
    body = pages.get(url, "")
    hdrs = {"ETag": etag, "Content-Type": "text/html; charset=utf-8"}
    return {"status": code, "text": body, "headers": hdrs, "url": url}

  return fetch, calls


def test_normalize_url_and_key():
  u = "https://WWW.Example.com:443/a/b/?utm_source=x&b=2&a=1#frag"
  assert eng.normalize_url(u) == "https://www.example.com/a/b?a=1&b=2"
  assert eng.normalize_url("ftp://x.test/a") == ""
  assert eng.url_key(u) == eng.url_key("https://www.example.com/a/b?a=1&b=2")


def test_robots_policy_specificity_allow_and_delay():
  txt = (
    "User-agent: *\nDisallow: /private\nCrawl-delay: 2\n"
    "\nUser-agent: cn-financial-scraper\nAllow: /private/public\n"
    "Disallow: /tmp\nCrawl-delay: 0.5\nSitemap: https://x.test/sitemap.xml\n"
  )
  p = eng.RobotsPolicy(txt, agent="cn-financial-scraper")
  assert p.is_allowed("https://x.test/news/1") is True
  assert p.is_allowed("https://x.test/tmp/a") is False
  assert p.is_allowed("https://x.test/private/secret") is False
  assert p.is_allowed("https://x.test/private/public/doc") is True
  assert p.crawl_delay == 0.5
  assert p.sitemaps == ["https://x.test/sitemap.xml"]


def test_check_robots_fail_open():
  fetch, _ = _make_fetcher({})
  out = eng.check_robots(SITE + "/news/1", fetcher=fetch)
  assert out["ok"] is False and out["allowed"] is True


def test_discover_sitemap_index_gz_and_filters():
  sub = ("<sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
         "<sitemap><loc>https://fn-example.test/sitemap-a.xml.gz</loc></sitemap>"
         "</sitemapindex>")
  inner = gzip.compress((
    "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
    "<url><loc>https://fn-example.test/news/1</loc><lastmod>2026-12-20</lastmod></url>"
    "<url><loc>https://fn-example.test/news/old</loc><lastmod>2026-01-01</lastmod></url>"
    "<url><loc>https://fn-example.test/private/x</loc><lastmod>2026-12-21</lastmod></url>"
    "</urlset>").encode("utf-8"))
  robots = "User-agent: *\nSitemap: https://fn-example.test/sitemap.xml\n"
  pages = {SITE + "/robots.txt": robots, SITE + "/sitemap.xml": sub}
  # gzip 字节需按 fetcher 约定返回 bytes/str 都可
  fetch, calls = _make_fetcher(pages)
  original = fetch

  def fetcher(url, headers=None, timeout=15, max_bytes=0):
    if url.endswith("sitemap-a.xml.gz"):
      return {"status": 200, "text": inner, "headers": {}, "url": url}
    return original(url, headers, timeout, max_bytes)

  out = eng.discover_sitemap_urls(SITE, fetcher=fetcher, since="2026-12-01",
                                  exclude=[r"/private/"], max_urls=50)
  assert out["count"] == 1
  assert out["urls"][0]["url"] == SITE + "/news/1"
  assert any(u.endswith("sitemap-a.xml.gz") for u in out["sitemaps"])


def test_extract_embedded_json_all_formats():
  doc = (
    "<html><head><script type='application/ld+json'>"
    "{\"@type\":\"NewsArticle\",\"headline\":\"央行发布利率决议\"}</script></head>"
    "<body><script id='__NEXT_DATA__' type='application/json'>"
    "{\"props\":{\"pageProps\":{\"items\":[{\"title\":\"某公司年报\",\"url\":\"/r/1\"}]}}}"
    "</script><script>window.__INITIAL_STATE__={\"title\":\"盘中快讯\",\"code\":\"600519\"};</script></body></html>"
  )
  out = eng.extract_embedded_json(doc)
  assert out["counts"]["jsonld"] == 1 and out["counts"]["next_data"] == 1
  assert "__INITIAL_STATE__" in out["state"]
  titles = {r["title"] for r in out["records"]}
  assert "某公司年报" in titles and "盘中快讯" in titles


def test_incremental_store_and_budget(tmp_path):
  state = str(tmp_path / "state.json")
  st = eng.IncrementalStore(state)
  url = SITE + "/news/1"
  assert st.check(url) == "new"
  st.update(url, etag='"v1"', content_hash="abc", title="标题")
  st.save()
  st2 = eng.IncrementalStore(state)
  assert st2.check(url, etag='"v1"', content_hash="abc") == "unchanged"
  assert st2.check(url, etag='"v2"', content_hash="def") == "changed"
  assert st2.conditional_headers(url) == {"If-None-Match": '"v1"'}
  budget = eng.CrawlBudget(max_requests=1, max_bytes=1000, max_pages=5, deadline=30)
  assert budget.consume(100)[0] is True
  ok, reason = budget.consume(100)
  assert not ok and reason == "max_requests"


def test_crawl_frontier_robots_dedupe_and_depth(tmp_path):
  robots = "User-agent: *\nDisallow: /private\nCrawl-delay: 0.0\n"
  p1 = ("<html><head><title>公告一</title></head><body>"
        "<script id='__NEXT_DATA__' type='application/json'>{\"title\":\"嵌入标题\"}</script>"
        "<a href='/news/2'>下一页</a><a href='/private/secret'>禁止</a>"
        "<a href='https://other.test/x'>外站</a></body></html>")
  p2 = "<html><head><title>公告二</title></head><body><p>正文</p></body></html>"
  fetch, calls = _make_fetcher({SITE + "/robots.txt": robots,
                                SITE + "/news/1": p1,
                                SITE + "/news/2": p2})
  rep = eng.crawl_frontier([SITE + "/news/1"], max_pages=4, max_depth=1,
                           same_domain=True, respect_robots=True,
                           concurrency=2, per_domain_delay=0,
                           state_path=str(tmp_path / "s.json"), fetcher=fetch)
  urls = [p["url"] for p in rep["pages"]]
  assert rep["ok"] and len(urls) == 2
  assert SITE + "/news/2" in urls
  assert not any("/private/" in u for u in urls)
  assert not any("other.test" in u for u in urls)
  assert rep["pages"][0]["embedded"]["counts"]["next_data"] == 1
  assert calls[0][0].endswith("/robots.txt")


def test_crawl_frontier_deny_and_budget():
  p1 = "<html><title>一</title><a href='/news/2'>二</a><a href='/ad/1'>广告</a></html>"
  fetch, _ = _make_fetcher({SITE + "/news/1": p1, SITE + "/news/2": "<title>二</title>"})
  rep = eng.crawl_frontier([SITE + "/news/1"], max_pages=5, max_depth=1,
                           deny_patterns=[r"/ad/"], concurrency=1,
                           per_domain_delay=0, fetcher=fetch)
  assert [p["url"] for p in rep["pages"]] == [SITE + "/news/1", SITE + "/news/2"]
  rep2 = eng.crawl_frontier([SITE + "/news/1"], max_pages=1, max_depth=1,
                            per_domain_delay=0, fetcher=fetch)
  assert len(rep2["pages"]) == 1
  assert "强爬引擎报告" in eng.render_crawl_report_markdown(rep2)


def test_crawl_paginated_dedup_and_loop_stop():
  p1 = ("<html><title>列表1</title><body>"
        "<a href='/news/1'>某公司公告A</a><a href='/news/2'>某公司公告B</a>"
        "<a rel='next' href='/news/2'>下一页</a></body></html>")
  p2 = ("<html><title>列表2</title><body>"
        "<a href='/news/2'>某公司公告B</a><a href='/news/1'>某公司公告A</a>"
        "<a rel='next' href='/news/1'>下一页</a></body></html>")
  fetch, _ = _make_fetcher({SITE + "/news/1": p1, SITE + "/news/2": p2})
  out = eng.crawl_paginated(SITE + "/news/1", max_pages=5, fetcher=fetch)
  assert out["ok"] and len(out["pages"]) == 2
  assert len(out["items"]) == 2  # 去重同一 URL 条目


def test_incremental_fetch_304_and_change(tmp_path):
  state = str(tmp_path / "state.json")
  body = "<html><title>公告</title><body>内容</body></html>"
  fetch, calls = _make_fetcher({SITE + "/news/1": body})
  first = eng.incremental_fetch(SITE + "/news/1", state_path=state, fetcher=fetch)
  assert first["change"] == "new" and first["title"] == "公告"
  assert "If-None-Match" not in calls[-1][1]
  fetch304, calls304 = _make_fetcher({}, status_map={SITE + "/news/1": 304})
  second = eng.incremental_fetch(SITE + "/news/1", state_path=state, fetcher=fetch304)
  assert second["change"] == "not_modified" and second["text"] == ""
  assert calls304[-1][1].get("If-None-Match") == '"v1"'


def test_batch_crawl_strong_partial_failure(tmp_path):
  p1 = "<html><title>成功</title><body>内容</body></html>"
  fetch, _ = _make_fetcher({SITE + "/ok": p1})
  out = eng.batch_crawl_strong([SITE + "/ok", SITE + "/missing"],
                               concurrency=2, state_path=str(tmp_path / "s.json"),
                               fetcher=fetch)
  assert out["stats"]["total"] == 2
  assert out["stats"]["ok"] == 1 and out["stats"]["failed"] == 1
  bad = [r for r in out["results"] if not r["ok"]][0]
  assert bad["url"] == SITE + "/missing" and bad["error"]


def test_http_utils_max_bytes_retry_after_and_304_cache():
  s = http_utils.StdlibSession()
  assert s._read_limited(io.BytesIO(b"ab"), 2) == b"ab"
  with pytest.raises(ValueError):
    s._read_limited(io.BytesIO(b"abc"), 2)
  ra = http_utils._retry_after_seconds(
    http_utils.StdlibResponse("https://x", 429, {"Retry-After": "12"}, b""))
  assert ra == 12.0
  date_ra = http_utils._retry_after_seconds(
    http_utils.StdlibResponse("https://x", 429,
                              {"Retry-After": "Wed, 30 Dec 2026 17:00:00 GMT"}, b""))
  assert 0 <= date_ra <= 60.0
  # 304 不进响应缓存
  http_utils.clear_cache()
  resp304 = http_utils.StdlibResponse("https://x.test/notmod", 304, {}, b"")
  assert resp304.code == 304 and len(http_utils._response_cache) == 0


def test_engine_self_check():
  out = eng.self_check()
  assert out["ok"], out["checks"]
