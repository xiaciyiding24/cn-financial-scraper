# -*- coding: utf-8 -*-
"crawl_engine_v2.py — v12.6.0 强爬引擎（零 pip 依赖，支持注入 fetcher 离线自测）。"
from __future__ import annotations
import gzip
import hashlib
import html as _html
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
try:
  from http_utils import DEFAULT_HEADERS, http_get, report_request_result
except ImportError:
  try:
    from scripts.http_utils import DEFAULT_HEADERS, http_get, report_request_result
  except ImportError:
    DEFAULT_HEADERS, http_get, report_request_result = {}, None, None
try:
  from web_recognizer import detect_pagination, extract_article_items, smart_extract, strip_tags
except ImportError:
  try:
    from scripts.web_recognizer import (detect_pagination, extract_article_items,
                                        smart_extract, strip_tags)
  except ImportError:
    detect_pagination = extract_article_items = smart_extract = strip_tags = None
SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STATE_PATH = SKILL_DIR / "data" / "crawl_state" / "state.json"
TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                   "utm_content", "spm", "from", "isappinstalled", "_hsenc",
                   "_hsmi", "fbclid", "gclid", "ref_src"}
BINARY_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
               ".zip", ".rar", ".7z", ".jpg", ".jpeg", ".png", ".gif",
               ".webp", ".svg", ".ico", ".mp3", ".mp4", ".css", ".js",
               ".woff", ".woff2", ".ttf", ".exe", ".dmg"}
DEFAULT_RELEVANCE = ("公告", "年报", "半年报", "季报", "财报", "研报", "舆情",
                     "新闻", "基金", "股票", "银行", "券商", "保险", "利率",
                     "宏观", "行情", "监管", "披露", "report", "finance", "news")
# ─── 通用工具 ────────────────────────────────────────────────────────────────
def _sha256(text: str) -> str:
  return hashlib.sha256((text or "").encode("utf-8", errors="replace")).hexdigest()
def _header_ci(headers: Dict[str, Any], name: str) -> str:
  if not headers:
    return ""
  low = name.lower()
  for k, v in headers.items():
    if str(k).lower() == low:
      return str(v or "")
  return ""
def normalize_url(url: str, strip_tracking: bool = True) -> str:
  "规范化 URL：去 fragment/跟踪参数、参数排序、默认端口、统一尾斜杠。"
  try:
    p = urlparse(url.strip())
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
      return ""
    host = p.hostname or ""
    if p.username:
      host = f"{p.username}@{host}"
    port = p.port
    if port and not ((p.scheme.lower() == "http" and port == 80)
                     or (p.scheme.lower() == "https" and port == 443)):
      host = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if len(path) > 1:
      path = path.rstrip("/")
    pairs = parse_qsl(p.query, keep_blank_values=True)
    if strip_tracking:
      pairs = [(k, v) for k, v in pairs if k.lower() not in TRACKING_PARAMS]
    pairs.sort()
    return urlunparse((p.scheme.lower(), host.lower(), path, "", urlencode(pairs), ""))
  except Exception:
    return ""
def url_key(url: str) -> str:
  return _sha256(normalize_url(url))[:16]
def _domain_of(url: str) -> str:
  try:
    return (urlparse(url).hostname or "").lower()
  except Exception:
    return ""
def _same_site(url: str, domain: str) -> bool:
  d = _domain_of(url)
  return bool(d) and (d == domain or d.endswith("." + domain))
def _regexes(patterns: Sequence[str]) -> List[Any]:
  out = []
  for p in patterns or ():
    try:
      out.append(re.compile(p, re.IGNORECASE))
    except re.error:
      continue
  return out
def _match_any(url: str, compiled: Sequence[Any]) -> bool:
  return any(r.search(url) for r in compiled)
def _parse_http_date(raw: str) -> float:
  "解析 Retry-After / Last-Modified 的 HTTP-date，失败返回 0。"
  if not raw:
    return 0.0
  try:
    dt = parsedate_to_datetime(raw)
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()
  except Exception:
    return 0.0
def default_fetcher(url: str, headers: Optional[Dict[str, str]] = None,
                    timeout: int = 20, max_bytes: int = 0) -> Dict[str, Any]:
  "默认网络 fetcher：复用 http_utils.http_get（重试/限流/软拦截检测）。"
  if http_get is None:
    return {"status": 0, "text": "", "headers": {}, "url": url,
            "error": "http_utils 不可用"}
  try:
    resp = http_get(url, headers={**DEFAULT_HEADERS, **(headers or {})},
                    timeout=timeout, max_bytes=max_bytes)
  except TypeError:
    resp = http_get(url, headers={**DEFAULT_HEADERS, **(headers or {})},
                    timeout=timeout)
  if resp is None:
    return {"status": 0, "text": "", "headers": {}, "url": url,
            "error": "request_failed"}
  return {"status": int(getattr(resp, "code", 0)),
          "text": getattr(resp, "text", ""),
          "headers": dict(getattr(resp, "headers", {}) or {}),
          "url": getattr(resp, "url", url),
          "encoding": getattr(resp, "_encoding", "")}
def _call_fetcher(fetcher: Optional[Callable], url: str,
                  headers: Optional[Dict[str, str]], timeout: int,
                  max_bytes: int = 0) -> Dict[str, Any]:
  fn = fetcher or default_fetcher
  try:
    out = fn(url, headers=headers, timeout=timeout, max_bytes=max_bytes)
  except TypeError:
    out = fn(url, headers=headers, timeout=timeout)
  if isinstance(out, dict):
    body = out.get("text")
    if body is None:
      body = out.get("content", "")
    return {"status": int(out.get("status", out.get("status_code", 0))),
            "text": body if isinstance(body, (str, bytes)) else str(body),
            "headers": dict(out.get("headers", {}) or {}),
            "url": str(out.get("url") or url),
            "error": out.get("error", "")}
  return {"status": int(getattr(out, "status_code", getattr(out, "code", 0))),
          "text": str(getattr(out, "text", "")),
          "headers": dict(getattr(out, "headers", {}) or {}),
          "url": str(getattr(out, "url", url)), "error": ""}
def _decode_body(text: str, headers: Dict[str, Any], url: str) -> str:
  "注入的 fetcher 可能给 bytes；按响应头/UTF-8/GB18030 解码。"
  if isinstance(text, bytes):
    if text[:2] == b"\x1f\x8b":
      try:
        text = gzip.decompress(text)
      except Exception:
        return ""
    ct = _header_ci(headers, "Content-Type")
    m = re.search(r"charset=([^\s;]+)", ct, re.IGNORECASE)
    enc = (m.group(1).lower() if m else "") or "utf-8"
    for cand in (enc, "utf-8", "gb18030"):
      try:
        return text.decode(cand)
      except (UnicodeDecodeError, LookupError):
        continue
    return text.decode("utf-8", errors="replace")
  return str(text or "")
# ─── 1. robots.txt ───────────────────────────────────────────────────────────
class RobotsPolicy:
  "轻量 robots.txt 解析：用户代理最长匹配、Allow 优先、Crawl-delay、Sitemap。"
  def __init__(self, text: str = "", agent: str = "cn-financial-scraper"):
    self.agent = (agent or "*").lower()
    self.groups: List[Dict[str, Any]] = []
    self.sitemaps: List[str] = []
    self._parse(text or "")
  def _parse(self, text: str):
    blocks: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    active_agents: List[str] = []
    for raw in text.splitlines():
      line = raw.split("#", 1)[0].strip()
      if not line or ":" not in line:
        if current is None:
          continue
        active_agents = []
        continue
      key, val = [x.strip() for x in line.split(":", 1)]
      k = key.lower()
      if k == "user-agent":
        if active_agents and current is not None:
          blocks.append(current)
          current = None
          active_agents = []
        if current is None:
          current = {"agents": [], "allow": [], "disallow": [], "delay": 0.0}
        current["agents"].append(val.lower())
        active_agents.append(val.lower())
      elif current is None:
        continue
      elif k == "allow" and val:
        current["allow"].append(val)
      elif k == "disallow":
        if val:
          current["disallow"].append(val)
      elif k == "crawl-delay":
        try:
          current["delay"] = max(float(val), 0.0)
        except ValueError:
          pass
      elif k == "sitemap" and val:
        self.sitemaps.append(val)
    if current is not None:
      blocks.append(current)
    self.groups = blocks
  def _selected(self) -> List[Dict[str, Any]]:
    "按 agent 匹配精度分组：精确/前缀最长 > 通配符 *。"
    scored = []
    for g in self.groups:
      best = 0
      for a in g.get("agents", []):
        if a == "*":
          best = max(best, 0)
        elif self.agent.startswith(a) or a.startswith(self.agent) or a in self.agent:
          best = max(best, len(a))
      if best > 0 or "*" in g.get("agents", []):
        scored.append((best, g))
    if not scored:
      return []
    top = max(s for s, _ in scored)
    return [g for s, g in scored if s == top]
  @staticmethod
  def _rule_matches(pattern: str, path: str) -> bool:
    regex = "^" + re.escape(pattern).replace(r"\*", ".*")
    if pattern.endswith("$"):
      regex = regex[:-2] + "$"
    else:
      regex += ".*"
    return re.match(regex, path, re.IGNORECASE) is not None
  def is_allowed(self, url: str) -> bool:
    norm = normalize_url(url, strip_tracking=False) or url
    try:
      p = urlparse(norm)
      path = (p.path or "/") + (("?" + p.query) if p.query else "")
    except Exception:
      return True
    selected = self._selected()
    if not selected:
      return True
    rules: List[Tuple[int, str]] = []
    for g in selected:
      for pat in g.get("disallow", []):
        if self._rule_matches(pat, path):
          rules.append((len(pat), "disallow"))
      for pat in g.get("allow", []):
        if self._rule_matches(pat, path):
          rules.append((len(pat), "allow"))
    if not rules:
      return True
    rules.sort(key=lambda x: (-x[0], 0 if x[1] == "allow" else 1))
    return rules[0][1] == "allow"
  @property
  def crawl_delay(self) -> float:
    delays = [float(g.get("delay", 0)) for g in self._selected() if g.get("delay")]
    return max(delays) if delays else 0.0
def check_robots(url: str, agent: str = "cn-financial-scraper",
                 fetcher: Optional[Callable] = None,
                 timeout: int = 10) -> Dict[str, Any]:
  "读取并解析站点 robots.txt；失败时 fail-open（allowed=True）并给出原因。"
  try:
    p = urlparse(url)
    robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
  except Exception:
    return {"ok": False, "allowed": True, "reason": "invalid_url", "url": url}
  res = _call_fetcher(fetcher, robots_url, None, timeout)
  if res["status"] >= 400 or not res["text"]:
    return {"ok": False, "allowed": True, "url": robots_url,
            "status": res["status"], "reason": "robots_unavailable"}
  policy = RobotsPolicy(res["text"], agent=agent)
  return {"ok": True, "allowed": policy.is_allowed(url), "url": robots_url,
          "status": res["status"], "crawl_delay": policy.crawl_delay,
          "sitemaps": policy.sitemaps, "agent": agent}
# ─── 2. sitemap 发现 ─────────────────────────────────────────────────────────
def _localname(tag: str) -> str:
  return tag.rsplit("}", 1)[-1].lower()
def _parse_sitemap_xml(text: str, url: str = "") -> Tuple[List[str], List[Dict[str, str]]]:
  "返回 (子 sitemap 列表, urlset 条目列表)，兼容 namespace 与 .gz 内容。"
  import xml.etree.ElementTree as ET
  raw = text.encode("latin-1") if isinstance(text, str) else text
  if raw[:2] == b"\x1f\x8b":
    try:
      text = gzip.decompress(raw).decode("utf-8", errors="replace")
    except Exception:
      return [], []
  try:
    root = ET.fromstring(text)
  except ET.ParseError:
    return [], []
  tag = _localname(root.tag)
  if tag == "sitemapindex":
    subs = []
    for node in root:
      if _localname(node.tag) != "sitemap":
        continue
      for child in node:
        if _localname(child.tag) == "loc" and (child.text or "").strip():
          subs.append(child.text.strip())
    return subs, []
  if tag != "urlset":
    return [], []
  urls = []
  for node in root:
    if _localname(node.tag) != "url":
      continue
    entry: Dict[str, str] = {}
    for child in node:
      key = _localname(child.tag)
      if key in ("loc", "lastmod", "changefreq", "priority"):
        entry[key] = (child.text or "").strip()
    if entry.get("loc"):
      urls.append(entry)
  return [], urls
def discover_sitemap_urls(site_url: str, max_urls: int = 500,
                          include: Sequence[str] = (),
                          exclude: Sequence[str] = (),
                          since: str = "",
                          fetcher: Optional[Callable] = None,
                          timeout: int = 15,
                          respect_robots: bool = False,
                          agent: str = "cn-financial-scraper") -> Dict[str, Any]:
  "从 robots.txt Sitemap 指令 + 常见路径自动发现 URL，支持 sitemapindex/.gz/日期过滤。"
  try:
    p = urlparse(site_url)
    base = f"{p.scheme}://{p.netloc}"
  except Exception:
    return {"ok": False, "site": site_url, "urls": [], "count": 0,
            "sitemaps": [], "errors": ["invalid_site_url"]}
  inc, exc = _regexes(include), _regexes(exclude)
  seen_sm: set = set()
  candidates: List[str] = []
  robots_sitemaps: List[str] = []
  errors: List[str] = []
  if respect_robots:
    rb = check_robots(base, agent=agent, fetcher=fetcher, timeout=timeout)
    robots_sitemaps = rb.get("sitemaps") or []
    candidates.extend(robots_sitemaps)
  else:
    rb = _call_fetcher(fetcher, base + "/robots.txt", None, timeout)
    if rb["status"] < 400 and rb["text"]:
      robots_sitemaps = RobotsPolicy(rb["text"], agent=agent).sitemaps
      candidates.extend(robots_sitemaps)
  candidates += [base + x for x in ("/sitemap.xml", "/sitemap_index.xml",
                                    "/sitemap.xml.gz", "/sitemap/news.xml")]
  out: Dict[str, str] = {}
  visited_sm: List[str] = []
  queue: List[Tuple[str, int]] = [(u, 0) for u in candidates]
  truncated = False
  while queue and len(out) < max_urls:
    sm_url, depth = queue.pop(0)
    if sm_url in seen_sm or depth > 2:
      continue
    seen_sm.add(sm_url)
    res = _call_fetcher(fetcher, sm_url, None, timeout)
    body = _decode_body(res["text"], res["headers"], sm_url)
    if res["status"] >= 400 or not body:
      errors.append(f"{sm_url}: HTTP {res['status']}")
      continue
    subs, entries = _parse_sitemap_xml(body, sm_url)
    visited_sm.append(sm_url)
    for sub in subs:
      if sub not in seen_sm:
        queue.append((sub, depth + 1))
    for e in entries:
      u = normalize_url(e.get("loc", ""))
      if not u or (inc and not _match_any(u, inc)) or (exc and _match_any(u, exc)):
        continue
      lm = (e.get("lastmod") or "")[:10]
      if since and lm and lm < since[:10]:
        continue
      if since and not lm:
        continue
      out[u] = json.dumps(e, ensure_ascii=False, sort_keys=True)
      if len(out) >= max_urls:
        truncated = True
        break
  urls = [{"url": u, **json.loads(v)} for u, v in out.items()]
  return {"ok": bool(urls), "site": base, "urls": urls, "count": len(urls),
          "sitemaps": visited_sm, "robots_sitemaps": robots_sitemaps,
          "truncated": truncated, "errors": errors[:20]}
# ─── 3. SPA / 嵌入式结构化数据 ────────────────────────────────────────────────
_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)
_ASSIGN_RE = re.compile(
  r"(?:window\.)?(__[A-Z0-9_]+__)\s*=\s*(?=\{|\[)", re.IGNORECASE)
def _safe_json(text: str) -> Any:
  try:
    return json.loads(text)
  except Exception:
    return None
def _collect_records(node: Any, max_records: int = 100,
                     depth: int = 0, seen: Optional[set] = None) -> List[Dict[str, Any]]:
  "从任意嵌套 JSON 中抽取类文章/行情/产品记录，避免全量回传噪声。"
  seen = seen if seen is not None else set()
  out: List[Dict[str, Any]] = []
  if depth > 8 or len(out) >= max_records:
    return out
  if isinstance(node, (str, int, float, bool)) or node is None:
    return out
  if id(node) in seen:
    return out
  seen.add(id(node))
  if isinstance(node, dict):
    lower = {str(k).lower(): v for k, v in node.items()}
    title = next((lower[k] for k in ("title", "headline", "name", "subject")
                  if isinstance(lower.get(k), str) and lower[k].strip()), "")
    extra = [k for k in ("url", "link", "summary", "description", "content",
                         "pubdate", "publishdate", "publishtime", "date", "time",
                         "price", "nav", "code", "symbol", "author", "source")
             if lower.get(k) not in (None, "", [], {})]
    if title and (len(extra) >= 1):
      rec: Dict[str, Any] = {"title": title[:300]}
      for k in extra:
        val = lower[k]
        rec[k] = (val[:1000] if isinstance(val, str) else val) if isinstance(val, (str, int, float)) else str(val)[:300]
      out.append(rec)
    for v in node.values():
      if len(out) >= max_records:
        break
      out.extend(_collect_records(v, max_records - len(out), depth + 1, seen))
  elif isinstance(node, list):
    for v in node:
      if len(out) >= max_records:
        break
      out.extend(_collect_records(v, max_records - len(out), depth + 1, seen))
  return out
def extract_embedded_json(html: str, max_script_bytes: int = 2_000_000) -> Dict[str, Any]:
  "离线抽取 JSON-LD / __NEXT_DATA__ / __NUXT__ / __INITIAL_STATE__ / JSON script。"
  text = str(html or "")
  out: Dict[str, Any] = {"jsonld": [], "next_data": None, "state": {},
                         "json_scripts": [], "records": [], "counts": {}}
  if not text:
    return out
  decoder = json.JSONDecoder()
  for attrs, body in _SCRIPT_RE.findall(text):
    if len(body) > max_script_bytes:
      continue
    attrs_l = attrs.lower()
    body_s = body.strip()
    if "ld+json" in attrs_l:
      val = _safe_json(body_s)
      if val is not None:
        out["jsonld"].append(val)
      continue
    if "__next_data__" in attrs_l:
      out["next_data"] = _safe_json(body_s)
      continue
    if "application/json" in attrs_l or "importmap" in attrs_l:
      val = _safe_json(body_s)
      if val is not None:
        out["json_scripts"].append(val)
  for m in _ASSIGN_RE.finditer(text):
    name = m.group(1)
    if len(out["state"]) >= 12:
      break
    start = m.end()
    try:
      val, _ = decoder.raw_decode(text[start:start + max_script_bytes])
    except (ValueError, json.JSONDecodeError):
      continue
    if name == "__NEXT_DATA__":
      out["next_data"] = val
    else:
      out["state"][name] = val
  for root in ([out["next_data"]] if out["next_data"] is not None else []) \
      + list(out["state"].values()) + out["jsonld"] + out["json_scripts"]:
    out["records"].extend(_collect_records(root, max_records=120))
  dedup, keys = [], set()
  for rec in out["records"]:
    key = (rec.get("title", ""), rec.get("url", rec.get("link", "")))
    if key not in keys:
      keys.add(key)
      dedup.append(rec)
  out["records"] = dedup[:120]
  out["counts"] = {"jsonld": len(out["jsonld"]),
                   "next_data": int(out["next_data"] is not None),
                   "state": len(out["state"]),
                   "json_scripts": len(out["json_scripts"]),
                   "records": len(out["records"])}
  return out
# ─── 4. 增量状态库与预算 ──────────────────────────────────────────────────────
class IncrementalStore:
  "保存 ETag / Last-Modified / 内容 sha256，支持条件请求与变更判定。"
  def __init__(self, state_path: str = "", max_entries: int = 5000):
    env = os.environ.get("CNFS_CRAWL_STATE", "")
    self.path = Path(state_path or env or DEFAULT_STATE_PATH)
    self.max_entries = max(100, int(max_entries))
    self.entries: Dict[str, Dict[str, Any]] = {}
    self._lock = threading.RLock()
    self._loaded = False
  def load(self) -> Dict[str, Dict[str, Any]]:
    with self._lock:
      if not self._loaded:
        try:
          if self.path.is_file():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("entries"), dict):
              self.entries = data["entries"]
        except Exception:
          self.entries = {}
        self._loaded = True
      return self.entries
  def get(self, url: str) -> Dict[str, Any]:
    return self.load().get(url_key(url), {})
  def conditional_headers(self, url: str) -> Dict[str, str]:
    e = self.get(url)
    h: Dict[str, str] = {}
    if e.get("etag"):
      h["If-None-Match"] = str(e["etag"])
    if e.get("last_modified"):
      h["If-Modified-Since"] = str(e["last_modified"])
    return h
  def check(self, url: str, etag: str = "", last_modified: str = "",
            content_hash: str = "") -> str:
    e = self.get(url)
    if not e:
      return "new"
    if etag and e.get("etag") and etag == e["etag"]:
      return "unchanged"
    if last_modified and e.get("last_modified") and last_modified == e["last_modified"]:
      return "unchanged"
    if content_hash:
      return "unchanged" if content_hash == e.get("content_hash") else "changed"
    if etag or last_modified:
      return "changed"
    return "unknown"
  def update(self, url: str, etag: str = "", last_modified: str = "",
             content_hash: str = "", title: str = "", status: int = 0):
    with self._lock:
      self.load()
      key = url_key(url)
      prev = self.entries.get(key, {})
      self.entries[key] = {
        "url": normalize_url(url) or url,
        "etag": etag or prev.get("etag", ""),
        "last_modified": last_modified or prev.get("last_modified", ""),
        "content_hash": content_hash if content_hash else prev.get("content_hash", ""),
        "title": title[:200] if title else prev.get("title", ""),
        "status": status or prev.get("status", 0),
        "fetched_at": int(time.time()),
      }
      if len(self.entries) > self.max_entries:
        oldest = sorted(self.entries.items(), key=lambda kv: kv[1].get("fetched_at", 0))
        for k, _ in oldest[:len(self.entries) - self.max_entries]:
          self.entries.pop(k, None)
  def save(self) -> str:
    with self._lock:
      self.load()
      self.path.parent.mkdir(parents=True, exist_ok=True)
      tmp = self.path.with_suffix(".tmp")
      tmp.write_text(json.dumps({"version": 1, "updated_at": int(time.time()),
                                 "entries": self.entries},
                                ensure_ascii=False, indent=1), encoding="utf-8")
      os.replace(tmp, self.path)
      return str(self.path)
class CrawlBudget:
  "请求数 / 字节数 / 页数 / 截止时间的统一预算护栏（线程安全）。"
  def __init__(self, max_requests: int = 100, max_bytes: int = 20_000_000,
               max_pages: int = 50, deadline: float = 120.0):
    self.max_requests = max(1, int(max_requests))
    self.max_bytes = max(1, int(max_bytes))
    self.max_pages = max(1, int(max_pages))
    self.deadline = max(1.0, float(deadline))
    self.start = time.monotonic()
    self.requests = 0
    self.bytes = 0
    self.pages = 0
    self._lock = threading.Lock()
  def consume(self, size: int = 0, page: bool = False) -> Tuple[bool, str]:
    with self._lock:
      if self.requests >= self.max_requests:
        return False, "max_requests"
      if time.monotonic() - self.start >= self.deadline:
        return False, "deadline"
      if page and self.pages >= self.max_pages:
        return False, "max_pages"
      if self.bytes + max(0, size) > self.max_bytes:
        return False, "max_bytes"
      self.requests += 1
      self.bytes += max(0, size)
      if page:
        self.pages += 1
      return True, ""
  def status(self) -> Dict[str, Any]:
    return {"requests": self.requests, "max_requests": self.max_requests,
            "bytes": self.bytes, "max_bytes": self.max_bytes,
            "pages": self.pages, "max_pages": self.max_pages,
            "elapsed": round(time.monotonic() - self.start, 2),
            "deadline": self.deadline}
# ─── 5. 页面解析辅助 ──────────────────────────────────────────────────────────
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\s*>", re.IGNORECASE | re.DOTALL)
_LINK_RE = re.compile(r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
_NEXT_RE = re.compile(r"<a\b[^>]*rel\s*=\s*['\"]?next['\"]?[^>]*href\s*=\s*['\"]([^'\"]+)['\"]"
                      r"|<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*rel\s*=\s*['\"]?next['\"]?",
                      re.IGNORECASE)
_CN_NEXT_RE = re.compile(r"<a\b[^>]*>[^<]*(?:下一页|下页|next)[^<]*</a>", re.IGNORECASE)
def _extract_title(text: str) -> str:
  m = _TITLE_RE.search(text or "")
  return _html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:300] if m else ""
def _plain_text(text: str) -> str:
  if strip_tags is not None:
    try:
      return re.sub(r"\s+", " ", strip_tags(text)).strip()
    except Exception:
      pass
  cleaned = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>", " ", text or "")
  return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", cleaned))).strip()
def _extract_links(text: str, base_url: str) -> List[str]:
  links = []
  for raw in _LINK_RE.findall(text or ""):
    href = _html.unescape(raw).strip()
    if not href or href.startswith(("javascript:", "mailto:", "tel:", "#", "data:")):
      continue
    links.append(urljoin(base_url, href))
  return links
def _link_score(url: str, keywords: Sequence[str]) -> int:
  if not keywords:
    return 0
  low = url.lower()
  return sum(1 for kw in keywords if kw.lower() in low)
# ─── 6. BFS 前沿爬取 ──────────────────────────────────────────────────────────
def crawl_frontier(start_urls: Sequence[str],
                   max_pages: int = 20,
                   max_depth: int = 2,
                   same_domain: bool = True,
                   allow_patterns: Sequence[str] = (),
                   deny_patterns: Sequence[str] = (),
                   respect_robots: bool = False,
                   concurrency: int = 4,
                   per_domain_delay: float = 0.5,
                   timeout: int = 20,
                   max_bytes: int = 2_000_000,
                   max_text_chars: int = 8000,
                   include_html: bool = False,
                   extract: bool = True,
                   embedded: bool = True,
                   change_detection: bool = True,
                   state_path: str = "",
                   store: Optional[IncrementalStore] = None,
                   budget: Optional[CrawlBudget] = None,
                   fetcher: Optional[Callable] = None,
                   relevance_keywords: Sequence[str] = (),
                   headers: Optional[Dict[str, str]] = None,
                   allow_binary: bool = False,
                   agent: str = "cn-financial-scraper") -> Dict[str, Any]:
  "有边界的多页爬取：BFS 前沿 + 去重 + 增量变更检测 + 结构化提取。"
  t0 = time.monotonic()
  seeds = []
  for u in start_urls or ():
    n = normalize_url(u)
    if n and n not in seeds:
      seeds.append(n)
  budget = budget or CrawlBudget(max_requests=max_pages * 3,
                                 max_pages=max_pages,
                                 max_bytes=max(max_pages, 1) * max_bytes,
                                 deadline=max(30.0, max_pages * 6))
  store = store or (IncrementalStore(state_path) if change_detection else None)
  inc, exc = _regexes(allow_patterns), _regexes(deny_patterns)
  kws = list(relevance_keywords) if relevance_keywords else list(DEFAULT_RELEVANCE)
  robots_cache: Dict[str, RobotsPolicy] = {}
  robots_lock = threading.Lock()
  slot_lock = threading.Lock()
  domain_slots: Dict[str, float] = {}
  seen_urls: set = set(seeds)
  seen_hashes: Dict[str, str] = {}
  pages: List[Dict[str, Any]] = []
  errors: List[Dict[str, Any]] = []
  stats = {"requested": 0, "ok": 0, "failed": 0, "not_modified": 0,
           "unchanged": 0, "changed": 0, "new": 0, "duplicates": 0,
           "skipped": 0, "bytes": 0, "pages_by_depth": {}}
  frontier: List[Tuple[str, int]] = [(u, 0) for u in seeds]
  raw_fetcher = fetcher or default_fetcher
  def _robots_for(url: str) -> RobotsPolicy:
    d = _domain_of(url)
    with robots_lock:
      if d not in robots_cache:
        try:
          p = urlparse(url)
          rb_url = f"{p.scheme}://{p.netloc}/robots.txt"
          res = _call_fetcher(raw_fetcher, rb_url, None, timeout)
          body = _decode_body(res["text"], res["headers"], rb_url) if res["status"] < 400 else ""
          robots_cache[d] = RobotsPolicy(body, agent=agent)
        except Exception:
          robots_cache[d] = RobotsPolicy("", agent=agent)
      return robots_cache[d]
  def _polite_wait(domain: str, url: str = ""):
    delay = max(per_domain_delay, 0.0)
    if respect_robots and url:
      delay = max(delay, _robots_for(url).crawl_delay)
    if delay <= 0:
      return
    with slot_lock:
      now = time.monotonic()
      wait = max(0.0, domain_slots.get(domain, 0.0) - now)
      domain_slots[domain] = max(now, domain_slots.get(domain, 0.0)) + delay
    if wait > 0:
      time.sleep(wait)
  def _fetch_one(url: str, depth: int) -> Tuple[Optional[Dict[str, Any]], List[Tuple[str, int]], Optional[Dict[str, Any]]]:
    domain = _domain_of(url)
    if respect_robots and not _robots_for(url).is_allowed(url):
      stats["skipped"] += 1
      return None, [], {"url": url, "reason": "robots_disallowed"}
    ok_budget, reason = budget.consume(page=True)
    if not ok_budget:
      stats["skipped"] += 1
      return None, [], {"url": url, "reason": "budget:" + reason}
    _polite_wait(domain, url)
    h = dict(headers or {})
    if store is not None:
      h.update(store.conditional_headers(url))
    res = _call_fetcher(fetcher, url, h, timeout, max_bytes)
    status = res["status"]
    text = _decode_body(res["text"], res["headers"], res["url"])
    size = len(text.encode("utf-8", errors="replace"))
    stats["requested"] += 1
    stats["bytes"] += size
    if report_request_result is not None and status >= 400:
      try:
        report_request_result(url, False, status)
      except Exception:
        pass
    if status == 304:
      stats["not_modified"] += 1
      if store is not None:
        store.update(url, status=304)
      return ({"url": url, "final_url": res["url"], "status": 304, "ok": True,
               "title": store.get(url).get("title", "") if store else "",
               "text": "", "content_hash": store.get(url).get("content_hash", "") if store else "",
               "change": "not_modified", "etag": "", "last_modified": "",
               "depth": depth, "links": [], "extract": {}, "embedded": {},
               "error": ""}, [], None)
    if status >= 400 or not text.strip():
      stats["failed"] += 1
      return None, [], {"url": url, "status": status,
                        "reason": res.get("error") or ("empty_body" if not text.strip() else f"http_{status}")}
    etag = _header_ci(res["headers"], "ETag")
    lm = _header_ci(res["headers"], "Last-Modified")
    digest = _sha256(text)
    change = store.check(url, etag, lm, digest) if store is not None else "unknown"
    dup_of = seen_hashes.get(digest)
    if dup_of:
      stats["duplicates"] += 1
      change = "duplicate"
    else:
      seen_hashes[digest] = url
    stats["ok"] += 1
    stats[change] = stats.get(change, 0) + 1
    title = _extract_title(text)
    plain = _plain_text(text)
    rec: Dict[str, Any] = {
      "url": url, "final_url": res["url"], "status": status, "ok": True,
      "title": title, "text": plain[:max_text_chars], "content_hash": digest,
      "change": change, "duplicate_of": dup_of or "",
      "etag": etag, "last_modified": lm, "depth": depth,
      "links": [], "extract": {}, "embedded": {}, "error": "",
    }
    if include_html:
      rec["html"] = text[:max_bytes]
    if extract and smart_extract is not None:
      try:
        rec["extract"] = smart_extract(text, url=res["url"])
      except Exception:
        pass
    if embedded:
      rec["embedded"] = extract_embedded_json(text)
      if not title and rec["embedded"]["records"]:
        rec["title"] = str(rec["embedded"]["records"][0].get("title", ""))[:300]
    if store is not None:
      store.update(url, etag=etag, last_modified=lm,
                   content_hash=digest, title=title, status=status)
    next_links: List[Tuple[str, int]] = []
    if depth < max_depth:
      for link in _extract_links(text, res["url"]):
        u = normalize_url(link)
        if not u or u in seen_urls:
          continue
        if not allow_binary and urlparse(u).path.lower().endswith(tuple(BINARY_EXTS)):
          continue
        if same_domain and not _same_site(u, domain):
          continue
        if (inc and not _match_any(u, inc)) or (exc and _match_any(u, exc)):
          continue
        if respect_robots and not _robots_for(u).is_allowed(u):
          continue
        seen_urls.add(u)
        next_links.append((u, _link_score(u, kws)))
      next_links.sort(key=lambda x: -x[1])
      next_links = [(u, depth + 1) for u, _ in next_links[:max_pages * 2]]
    return rec, next_links, None
  while frontier and len(pages) < max_pages and budget.requests < budget.max_requests \
      and budget.bytes < budget.max_bytes and (time.monotonic() - t0) < budget.deadline:
    batch = frontier[:max(1, min(concurrency * 3, max_pages - len(pages)))]
    frontier = frontier[len(batch):]
    workers = max(1, min(int(concurrency), 8, len(batch)))
    batch_records: List[Tuple[int, Dict[str, Any]]] = []
    discovered: List[Tuple[str, int]] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
      futs = {pool.submit(_fetch_one, u, d): (i, u, d)
              for i, (u, d) in enumerate(batch)}
      for fut in as_completed(futs):
        i, u, d = futs[fut]
        try:
          rec, links, err = fut.result()
        except Exception as exc:
          rec, links, err = None, [], {"url": u, "reason": f"{type(exc).__name__}: {exc}"}
        if rec is not None:
          batch_records.append((i, rec))
        if err is not None:
          errors.append(err)
        discovered.extend(links)
    for _, rec in sorted(batch_records, key=lambda x: x[0]):
      pages.append(rec)
      stats["pages_by_depth"][str(rec["depth"])] = stats["pages_by_depth"].get(str(rec["depth"]), 0) + 1
    frontier.extend(discovered)
  if store is not None and store.entries:
    try:
      store.save()
    except Exception:
      pass
  return {
    "ok": bool(pages), "start_urls": seeds,
    "pages": pages, "stats": stats, "errors": errors[:50],
    "budget": budget.status(),
    "elapsed": round(time.monotonic() - t0, 2),
    "robots": {d: {"crawl_delay": r.crawl_delay,
                   "disallow_rules": sum(len(g.get("disallow", [])) for g in r.groups),
                   "allow_rules": sum(len(g.get("allow", [])) for g in r.groups)}
               for d, r in robots_cache.items()},
  }
# ─── 7. 分页自动翻页 ──────────────────────────────────────────────────────────
def _detect_next_urls(text: str, base_url: str) -> List[str]:
  out: List[str] = []
  for m in _NEXT_RE.findall(text or ""):
    for g in (m if isinstance(m, tuple) else (m,)):
      if g:
        u = normalize_url(urljoin(base_url, _html.unescape(g)))
        if u:
          out.append(u)
  if not out:
    for m in _CN_NEXT_RE.finditer(text or ""):
      href = re.search(r"href\s*=\s*['\"]([^'\"]+)['\"]", m.group(0), re.IGNORECASE)
      if href:
        u = normalize_url(urljoin(base_url, _html.unescape(href.group(1))))
        if u:
          out.append(u)
  if not out and detect_pagination is not None:
    try:
      pg = detect_pagination(text, base_url=base_url) or {}
      for item in (pg.get("pages") or [])[:3]:
        u = normalize_url(item if isinstance(item, str) else (item.get("url") or ""))
        if u:
          out.append(u)
    except Exception:
      pass
  dedup, seen = [], set()
  for u in out:
    if u not in seen and u != normalize_url(base_url):
      seen.add(u)
      dedup.append(u)
  return dedup
def crawl_paginated(start_url: str, max_pages: int = 5,
                    fetcher: Optional[Callable] = None,
                    timeout: int = 20, max_bytes: int = 2_000_000,
                    dedup_items: bool = True,
                    headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
  "自动识别分页并逐页采集，文章条目按链接/标题去重，空页或重复页早停。"
  first = normalize_url(start_url)
  if not first:
    return {"ok": False, "start_url": start_url, "pages": [], "items": [],
            "errors": [{"url": start_url, "reason": "invalid_url"}]}
  visited, hashes, pages, items, errors = set(), set(), [], [], []
  queue = [first]
  while queue and len(pages) < max(1, max_pages):
    url = queue.pop(0)
    if url in visited:
      continue
    visited.add(url)
    res = _call_fetcher(fetcher, url, headers, timeout, max_bytes)
    text = _decode_body(res["text"], res["headers"], res["url"])
    if res["status"] >= 400 or not text.strip():
      errors.append({"url": url, "status": res["status"],
                     "reason": res.get("error") or "empty_page"})
      continue
    digest = _sha256(text)
    if digest in hashes:
      break
    hashes.add(digest)
    title = _extract_title(text)
    page_items: List[Dict[str, Any]] = []
    if extract_article_items is not None:
      try:
        page_items = extract_article_items(text, base_url=res["url"]) or []
      except Exception:
        page_items = []
    if not page_items and smart_extract is not None:
      try:
        ex = smart_extract(text, url=res["url"])
        page_items = (ex.get("articles") or ex.get("items") or [])
      except Exception:
        page_items = []
    if not page_items:
      emb = extract_embedded_json(text)
      page_items = emb.get("records") or []
    for it in page_items:
      if isinstance(it, str):
        it = {"title": it, "url": urljoin(res["url"], it)}
      if not isinstance(it, dict):
        continue
      if not it.get("url"):
        it["url"] = res["url"]
      items.append({**it, "page_url": url})
    pages.append({"url": url, "final_url": res["url"], "status": res["status"],
                  "title": title, "content_hash": digest,
                  "items": len(page_items)})
    for nxt in _detect_next_urls(text, res["url"]):
      if nxt not in visited and nxt not in queue:
        queue.append(nxt)
  if dedup_items:
    dedup, seen = [], set()
    for it in items:
      key = it.get("url") or (it.get("title", ""), it.get("summary", "")[:80])
      if key not in seen:
        seen.add(key)
        dedup.append(it)
    items = dedup
  return {"ok": bool(pages), "start_url": first, "pages": pages,
          "items": items, "stats": {"pages": len(pages), "items": len(items),
                                    "errors": len(errors)},
          "errors": errors[:20]}
# ─── 8. 单页增量 + 强批量 ─────────────────────────────────────────────────────
def incremental_fetch(url: str, state_path: str = "",
                      store: Optional[IncrementalStore] = None,
                      fetcher: Optional[Callable] = None,
                      timeout: int = 20, max_bytes: int = 2_000_000,
                      max_text_chars: int = 8000,
                      headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
  "条件请求 + sha256 变更检测：返回 new/changed/unchanged/not_modified。"
  norm = normalize_url(url)
  if not norm:
    return {"ok": False, "url": url, "error": "invalid_url", "change": "new"}
  store = store or IncrementalStore(state_path)
  h = dict(headers or {})
  h.update(store.conditional_headers(norm))
  res = _call_fetcher(fetcher, norm, h, timeout, max_bytes)
  status = res["status"]
  if status == 304:
    store.update(norm, status=304)
    store.save()
    return {"ok": True, "url": norm, "status": 304, "change": "not_modified",
            "content_hash": store.get(norm).get("content_hash", ""),
            "title": store.get(norm).get("title", ""), "text": "",
            "etag": "", "last_modified": "", "text_truncated": False, "error": ""}
  text = _decode_body(res["text"], res["headers"], res["url"])
  if status >= 400 or not text.strip():
    return {"ok": False, "url": norm, "status": status, "change": "unknown",
            "content_hash": "", "title": "", "text": "",
            "error": res.get("error") or f"http_{status}"}
  etag = _header_ci(res["headers"], "ETag")
  lm = _header_ci(res["headers"], "Last-Modified")
  digest = _sha256(text)
  change = store.check(norm, etag, lm, digest)
  title = _extract_title(text)
  store.update(norm, etag=etag, last_modified=lm,
               content_hash=digest, title=title, status=status)
  store.save()
  plain = _plain_text(text)
  return {"ok": True, "url": norm, "final_url": res["url"], "status": status,
          "change": change, "content_hash": digest, "title": title,
          "text": plain[:max_text_chars], "text_truncated": len(plain) > max_text_chars,
          "etag": etag, "last_modified": lm,
          "embedded": extract_embedded_json(text), "error": ""}
def batch_crawl_strong(urls: Sequence[str], concurrency: int = 4,
                       state_path: str = "", **kwargs: Any) -> Dict[str, Any]:
  "强批量抓取：共享前沿引擎（max_depth=0）与增量状态，单条失败不中断整批。"
  clean = [u for u in (normalize_url(x) for x in (urls or ())) if u]
  if not clean:
    return {"ok": False, "results": [], "stats": {"total": 0, "ok": 0, "failed": 0}}
  kwargs.pop("max_depth", None)
  kwargs.pop("max_pages", None)
  report = crawl_frontier(clean, max_depth=0, max_pages=len(clean),
                          concurrency=concurrency, state_path=state_path,
                          **kwargs)
  by_url = {p["url"]: p for p in report["pages"]}
  results = []
  for u in clean:
    p = by_url.get(u)
    if p:
      results.append(p)
    else:
      err = next((e for e in report["errors"] if e.get("url") == u), None)
      results.append({"url": u, "ok": False, "status": err.get("status", 0) if err else 0,
                      "title": "", "text": "", "content_hash": "",
                      "change": "unknown", "error": (err or {}).get("reason", "failed")})
  s = report["stats"]
  return {"ok": s["ok"] > 0, "results": results,
          "stats": {"total": len(clean), "ok": s["ok"], "failed": len(clean) - s["ok"],
                    "not_modified": s["not_modified"], "bytes": s["bytes"],
                    "elapsed": report["elapsed"]},
          "errors": report["errors"]}
def render_crawl_report_markdown(report: Dict[str, Any]) -> str:
  "把 crawl_frontier / batch_crawl_strong 报告渲染成可核对的 Markdown。"
  if not isinstance(report, dict):
    return ""
  stats = report.get("stats") or {}
  lines = ["# 强爬引擎报告", "",
           f"- 结论：{'✅ 有有效页面' if report.get('ok') else '❌ 无有效页面'}",
           f"- 统计：{json.dumps(stats, ensure_ascii=False)}", ""]
  pages = report.get("pages") or report.get("results") or []
  if pages:
    lines += ["| 状态 | 变更 | 标题 | URL | sha256 |", "|---|---|---|---|---|"]
    for p in pages:
      title = str(p.get("title") or "").replace("|", "\\|")[:60]
      lines.append(f"| {p.get('status', 0)} | {p.get('change', '')} | {title} | "
                   f"{p.get('url', '')} | {str(p.get('content_hash', ''))[:12]} |")
  errs = report.get("errors") or []
  if errs:
    lines += ["", "## 失败与跳过", ""]
    for e in errs[:20]:
      lines.append(f"- {e.get('url', '')}: {e.get('reason', e.get('error', ''))}")
  lines += ["", "> 仅列出真实抓取成功的内容；无占位条目。"]
  return "\n".join(lines)
# ─── 9. 离线自检 ──────────────────────────────────────────────────────────────
def self_check() -> Dict[str, Any]:
  "全离线自检：robots / sitemap / 嵌入 JSON / 增量 / 前沿 / 分页 / 预算。"
  site = "https://example-finance.test"
  pages = {
    f"{site}/robots.txt": "User-agent: *\nDisallow: /private\nCrawl-delay: 0.1\n"
                          f"Sitemap: {site}/sitemap.xml\n",
    f"{site}/sitemap.xml": "<urlset><url><loc>" + site + "/news/1</loc>"
      "<lastmod>2026-12-20</lastmod></url></urlset>",
    f"{site}/news/1": "<title>公告一</title><script id='__NEXT_DATA__' type='application/json'>"
      "{\"props\":{\"items\":[{\"title\":\"某公司年报\",\"url\":\"/r/1\"}]}}</script>"
      "<a href='/news/2?utm_source=x#top'>下一页</a><a href='/private/secret'>私有</a><p>正文</p>",
    f"{site}/news/2": "<title>公告二</title><a rel='next' href='/news/1'>下一页</a><p>正文二</p>",
    f"{site}/private/secret": "<title>禁止</title>",
  }
  calls: List[str] = []
  def fake_fetcher(url, headers=None, timeout=20, max_bytes=0):
    calls.append(url)
    if url.endswith("/sitemap.xml.gz"):
      return {"status": 404, "text": "", "headers": {}}
    body = pages.get(url)
    if body is None:
      return {"status": 404, "text": "", "headers": {}}
    return {"status": 200, "text": body,
            "headers": {"ETag": '"v1"', "Content-Type": "text/html; charset=utf-8"},
            "url": url}
  rb = check_robots(site + "/news/1", fetcher=fake_fetcher)
  sm = discover_sitemap_urls(site, fetcher=fake_fetcher, since="2026-12-10")
  emb = extract_embedded_json(pages[site + "/news/1"])
  import tempfile
  with tempfile.TemporaryDirectory(prefix="cnfs_engine_check_") as td:
    state = os.path.join(td, "state.json")
    st = IncrementalStore(state)
    init_change = st.check(site + "/news/1", etag='"v1"')
    st.update(site + "/news/1", etag='"v1"', content_hash=_sha256(pages[site + "/news/1"]))
    st.save()
    inc = incremental_fetch(site + "/news/1", state_path=state, fetcher=fake_fetcher)
    frontier = crawl_frontier([site + "/news/1"], max_pages=3, max_depth=1,
                              same_domain=True, respect_robots=True,
                              concurrency=2, per_domain_delay=0,
                              state_path=state, fetcher=fake_fetcher)
  pg = crawl_paginated(site + "/news/1", max_pages=3, fetcher=fake_fetcher)
  budget = CrawlBudget(max_requests=1, max_bytes=10_000_000, max_pages=5, deadline=30)
  consumed, _ = budget.consume(100)
  blocked, reason = budget.consume(100)
  checks = {
    "robots": rb.get("ok") and rb.get("crawl_delay") == 0.1,
    "sitemap": sm["count"] == 1 and sm["urls"][0]["url"].endswith("/news/1"),
    "embedded_json": emb["counts"]["next_data"] == 1 and len(emb["records"]) >= 1,
    "incremental": init_change == "new" and inc["ok"]
                   and inc["change"] in ("unchanged", "changed"),
    "frontier": frontier["ok"] and len(frontier["pages"]) >= 2
                and not any("/private/" in p["url"] for p in frontier["pages"]),
    "pagination": pg["ok"] and len(pg["pages"]) >= 2,
    "budget": consumed and not blocked and reason == "max_requests",
  }
  return {"ok": all(checks.values()), "checks": checks,
          "calls": len(calls), "frontier_pages": len(frontier["pages"]),
          "pagination_pages": len(pg["pages"])}
