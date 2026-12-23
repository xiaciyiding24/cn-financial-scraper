# -*- coding: utf-8 -*-
"mobile_web.py — v12.3.0 手机端网页爬取（核心零 pip 依赖，浏览器模拟可选）。"
from __future__ import annotations
import inspect
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse, urlencode, parse_qsl, urljoin
sys.dont_write_bytecode = True
VERSION = "12.4.0"
# ─── 设备档案 ──────────────────────────────────────────────────
def _iphone(ver="17_0", safari="17.0", model="iPhone"):
  return (f"Mozilla/5.0 ({model}; CPU {model} OS {ver} like Mac OS X) "
            f"AppleWebKit/605.1.15 (KHTML, like Gecko) Version/{safari} Mobile/15E148 Safari/604.1")
DEVICE_PROFILES: Dict[str, Dict[str, Any]] = {
  "iphone_14_pro": {
    "label": "iPhone 14 Pro / iOS 17 Safari", "platform": "iOS",
    "user_agent": _iphone(),
    "viewport": {"width": 393, "height": 852}, "screen": {"width": 393, "height": 852},
    "device_scale_factor": 3, "is_mobile": True, "has_touch": True,
    "sec_ch_ua_platform": '"iOS"', "sec_ch_ua_mobile": "?1",
  },
  "iphone_se": {
    "label": "iPhone SE / iOS 16 Safari", "platform": "iOS",
    "user_agent": _iphone("16_6", "16.6"),
    "viewport": {"width": 375, "height": 667}, "screen": {"width": 375, "height": 667},
    "device_scale_factor": 2, "is_mobile": True, "has_touch": True,
    "sec_ch_ua_platform": '"iOS"', "sec_ch_ua_mobile": "?1",
  },
  "pixel_7": {
    "label": "Pixel 7 / Android 14 Chrome", "platform": "Android",
    "user_agent": ("Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/133.0.0.0 Mobile Safari/537.36"),
    "viewport": {"width": 412, "height": 915}, "screen": {"width": 412, "height": 915},
    "device_scale_factor": 2.625, "is_mobile": True, "has_touch": True,
    "sec_ch_ua": '"Chromium";v="133", "Not(A:Brand";v="99", "Google Chrome";v="133"',
    "sec_ch_ua_platform": '"Android"', "sec_ch_ua_mobile": "?1",
  },
  "xiaomi_13": {
    "label": "Xiaomi 13 / Android 13 Chrome", "platform": "Android",
    "user_agent": ("Mozilla/5.0 (Linux; Android 13; Xiaomi 13) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"),
    "viewport": {"width": 393, "height": 851}, "screen": {"width": 393, "height": 851},
    "device_scale_factor": 3, "is_mobile": True, "has_touch": True,
    "sec_ch_ua": '"Chromium";v="131", "Not(A:Brand";v="99", "Google Chrome";v="131"',
    "sec_ch_ua_platform": '"Android"', "sec_ch_ua_mobile": "?1",
  },
  "ipad_pro": {
    "label": "iPad Pro / iPadOS 17 Safari", "platform": "iOS",
    "user_agent": ("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) "
                       "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
    "viewport": {"width": 1024, "height": 1366}, "screen": {"width": 1024, "height": 1366},
    "device_scale_factor": 2, "is_mobile": True, "has_touch": True,
    "sec_ch_ua_platform": '"iOS"', "sec_ch_ua_mobile": "?1",
  },
  "wechat_android": {
    "label": "微信内置浏览器 / Android", "platform": "Android",
    "user_agent": ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36 "
                       "MicroMessenger/8.0.47.2560(0x28002F35) WeChat/arm64 NetType/WIFI"),
    "viewport": {"width": 412, "height": 915}, "screen": {"width": 412, "height": 915},
    "device_scale_factor": 2.625, "is_mobile": True, "has_touch": True,
    "sec_ch_ua_platform": '"Android"', "sec_ch_ua_mobile": "?1",
  },
  "desktop_chrome": {
    "label": "桌面 Chrome 133（对照用）", "platform": "Windows",
    "user_agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"),
    "viewport": {"width": 1920, "height": 1080}, "screen": {"width": 1920, "height": 1080},
    "device_scale_factor": 1, "is_mobile": False, "has_touch": False,
    "sec_ch_ua": '"Chromium";v="133", "Not(A:Brand";v="99", "Google Chrome";v="133"',
    "sec_ch_ua_platform": '"Windows"', "sec_ch_ua_mobile": "?0",
  },
}
DEFAULT_DEVICE = "iphone_14_pro"
MOBILE_HOST_PREFIXES = ("m.", "wap.", "3g.", "h5.", "i.", "mobile.", "touch.")
MOBILE_PATH_PREFIXES = ("/m/", "/wap/", "/mobile/", "/h5/", "/touch/")
def list_devices() -> List[Dict[str, Any]]:
  "设备清单（名字 + 平台 + 视口 + 是否移动端），不回显完整 UA 之外的敏感信息。"
  return [{"name": k, "label": v["label"], "platform": v["platform"],
             "viewport": dict(v["viewport"]), "device_scale_factor": v["device_scale_factor"],
             "is_mobile": v["is_mobile"]} for k, v in DEVICE_PROFILES.items()]
def get_device(name: str = "") -> Dict[str, Any]:
  "取设备档案；未知名字回默认设备并列在 ``fallback_to`` 里，不静默假装成功。"
  key = (name or DEFAULT_DEVICE).strip().lower()
  if key in DEVICE_PROFILES:
    out = dict(DEVICE_PROFILES[key])
    out["name"] = key
    return out
  out = dict(DEVICE_PROFILES[DEFAULT_DEVICE])
  out["name"] = DEFAULT_DEVICE
  out["fallback_to"] = DEFAULT_DEVICE
  out["requested"] = key
  return out
def mobile_headers(device: Optional[Dict[str, Any]] = None, referer: str = "") -> Dict[str, str]:
  "移动端完整请求指纹头（`Sec-Ch-Ua-Mobile: ?1` 是旧版硬编码 `?0` 的缺口）。"
  d = device or get_device()
  h = {
    "User-Agent": d["user_agent"],
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
    "Sec-Ch-Ua-Mobile": d.get("sec_ch_ua_mobile", "?1"),
  }
  if d.get("sec_ch_ua"):
    h["Sec-Ch-Ua"] = d["sec_ch_ua"]
    h["Sec-Ch-Ua-Platform"] = d.get("sec_ch_ua_platform", '"Android"')
  if referer:
    h["Referer"] = referer
    h["Sec-Fetch-Site"] = "same-site"
  return h
def playwright_context_kwargs(device: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
  "给 ``browser.new_context(**kwargs)`` 的设备模拟参数（不是只换 UA）。"
  d = device or get_device()
  return {"viewport": dict(d["viewport"]), "screen": dict(d["screen"]),
      "device_scale_factor": d["device_scale_factor"],
      "is_mobile": d["is_mobile"], "has_touch": d["has_touch"],
      "user_agent": d["user_agent"], "locale": "zh-CN",
      "timezone_id": "Asia/Shanghai"}
# ─── 移动端 URL 变体 / 端点发现 ────────────────────────────────
def desktop_to_mobile_host(host: str) -> Optional[str]:
  "``www.example.com`` → ``m.example.com``；已在移动子域则返回 None。"
  host = (host or "").lower()
  if not host or host.startswith(MOBILE_HOST_PREFIXES):
    return None
  parts = host.split(".")
  if parts and parts[0] in ("www", "web", "pc"):
    parts[0] = "m"
  elif len(parts) >= 2:
    parts.insert(0, "m")
  else:
    return None
  return ".".join(parts)
def mobile_to_desktop_host(host: str) -> Optional[str]:
  for prefix in MOBILE_HOST_PREFIXES:
    if (host or "").lower().startswith(prefix):
      return "www." + host[len(prefix):]
  return None
def mobile_url_variants(url: str, include_amp: bool = True) -> List[str]:
  "按优先级生成候选移动端地址；原 URL 永远排第一，结果去重且保序。"
  p = urlparse(url or "")
  if not p.scheme or not p.netloc:
    return [url] if url else []
  out: List[str] = [url]
  host = p.netloc.lower()
  mob = desktop_to_mobile_host(host)
  if mob:
    out.append(urlunparse(p._replace(netloc=mob)))
    for prefix in ("wap.", "h5."):
      out.append(urlunparse(p._replace(netloc=prefix + host.lstrip("www."))))
  path = p.path or "/"
  if not path.startswith(MOBILE_PATH_PREFIXES):
    out.append(urlunparse(p._replace(path="/m" + path)))
    out.append(urlunparse(p._replace(path="/wap" + path)))
  if include_amp:
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    q["amp"] = "1"
    out.append(urlunparse(p._replace(query=urlencode(q))))
    if not path.endswith("/amp") and not path.endswith("/amp/"):
      out.append(urlunparse(p._replace(path=path.rstrip("/") + "/amp")))
  seen, uniq = set(), []
  for u in out:
    if u not in seen:
      seen.add(u)
      uniq.append(u)
  return uniq
def desktop_url_variants(url: str) -> List[str]:
  "移动端 URL 回转桌面对照地址（供 `compare_desktop_mobile` 用）。"
  p = urlparse(url or "")
  if not p.netloc:
    return [url] if url else []
  out = [url]
  d = mobile_to_desktop_host(p.netloc.lower())
  if d:
    out.append(urlunparse(p._replace(netloc=d)))
  for seg in MOBILE_PATH_PREFIXES:
    if p.path.startswith(seg):
      out.append(urlunparse(p._replace(path=p.path[len(seg) - 1:])))
      break
  return list(dict.fromkeys(out))
class _LinkScanner(HTMLParser):
  "只收 link/meta/base 与指向移动域的锚点，避免整页解析开销。"
  def __init__(self, base_url: str):
    super().__init__(convert_charrefs=True)
    self.base_url = base_url
    self.links: List[Dict[str, str]] = []
    self.canonical = ""
    self.amp = ""
    self.viewport = ""
    self.mobile_hosts: List[str] = []
  def handle_starttag(self, tag, attrs):
    a = {str(k).lower(): (v if isinstance(v, str) else "") for k, v in attrs}
    tag = tag.lower()
    if tag == "link":
      rel = (a.get("rel") or "").lower()
      href = urljoin(self.base_url, a.get("href") or "")
      if "canonical" in rel and href:
        self.canonical = href
      elif "amphtml" in rel and href:
        self.amp = href
      elif "alternate" in rel and href:
        self.links.append({"href": href, "media": a.get("media", ""),
                                   "type": a.get("type", ""), "rel": rel})
    elif tag == "meta" and (a.get("name") or "").lower() == "viewport":
      self.viewport = a.get("content", "")
    elif tag == "a" and a.get("href"):
      u = urljoin(self.base_url, a["href"])
      host = urlparse(u).netloc.lower()
      if host.startswith(MOBILE_HOST_PREFIXES) and u not in self.mobile_hosts:
        self.mobile_hosts.append(u)
  handle_startendtag = handle_starttag
def discover_mobile_endpoint(html: str, url: str = "") -> Dict[str, Any]:
  "从页面自身声明里找移动端点：`alternate` / `amphtml` / canonical / 移动域锚点。"
  s = _LinkScanner(url)
  try:
    s.feed(html or "")
    s.close()
  except Exception:
    pass
  candidates: List[str] = []
  declared: List[Dict[str, str]] = []
  for link in s.links:
    media = (link.get("media") or "").lower()
    if "max-width" in media or "handheld" in media or "mobile" in media:
      candidates.append(link["href"])
      declared.append({"href": link["href"], "media": link["media"],
                             "reason": "link rel=alternate 声明移动版"})
  if s.amp:
    candidates.append(s.amp)
    declared.append({"href": s.amp, "media": "", "reason": "link rel=amphtml"})
  if s.canonical and s.canonical != url:
    c = urlparse(s.canonical).netloc.lower()
    if c.startswith(MOBILE_HOST_PREFIXES):
      candidates.append(s.canonical)
      declared.append({"href": s.canonical, "media": "", "reason": "canonical 指向移动域"})
  for u in s.mobile_hosts[:5]:
    candidates.append(u)
    declared.append({"href": u, "media": "", "reason": "页内移动域锚点"})
  return {"declared": declared, "candidates": list(dict.fromkeys(candidates)),
      "canonical": s.canonical, "amp_url": s.amp, "viewport": s.viewport}
def is_mobile_markup(html: str) -> Dict[str, Any]:
  "判定\"拿到的到底是不是移动端页面\"，给证据而不是只看 UA。"
  text = html or ""
  s = _LinkScanner("")
  try:
    s.feed(text[:200000])
  except Exception:
    pass
  signals: List[str] = []
  if re.search(r'name=["\']viewport["\'][^>]*width\s*=\s*device-width', text, re.I):
    signals.append("viewport width=device-width")
  if re.search(r"⚡|amp-boilerplate|<html[^>]+amp", text, re.I):
    signals.append("AMP 标记")
  if re.search(r"(wap|mobile|m\.|touch|h5)[-_]?(page|version|layout|body|nav)", text, re.I):
    signals.append("移动版样式/结构类名")
  if re.search(r"/(wap|mobile|h5|m)/[^\"']*\.(css|js)", text, re.I):
    signals.append("移动端静态资源路径")
  if s.viewport and "initial-scale" in s.viewport:
    signals.append("viewport initial-scale")
  score = len(signals)
  return {"mobile": score >= 1, "confidence": "high" if score >= 3 else
      "medium" if score == 2 else "low" if score == 1 else "none",
      "score": score, "signals": signals,
      "app_wall": bool(re.search(r"(请|立即)?(下载|打开)\s*(APP|客户端)|请在手机(微信|浏览器)中打开",
                                       text, re.I))}
# ─── 抓取链 ────────────────────────────────────────────────────
Fetcher = Callable[..., Any]
def _normalize(resp: Any) -> Tuple[str, int, str]:
  "把 `StdlibResponse` / str / dict / 自定义桩统一成 (html, status, error)。"
  if resp is None:
    return "", 0, "E_FETCH_FAILED: 空响应"
  if isinstance(resp, str):
    return resp, 200, ""
  if isinstance(resp, (tuple, list)) and resp:
    return _normalize(resp[0])
  if isinstance(resp, dict):
    html = resp.get("html") or resp.get("text") or resp.get("content") or ""
    if isinstance(html, bytes):
      html = html.decode("utf-8", "replace")
    status = int(resp.get("status") or resp.get("status_code") or (200 if html else 0))
    return str(html), status, str(resp.get("error") or "")
  html = getattr(resp, "text", "") or ""
  if isinstance(html, bytes):
    html = html.decode("utf-8", "replace")
  status = int(getattr(resp, "status_code", 0) or 0)
  return str(html), status, ""
def _invoke_fetcher(fetcher: Fetcher, url: str, headers: Dict[str, str],
                    timeout: int, mobile: bool) -> Any:
  "按真实签名传参，避免把 fetcher 内部 TypeError 误当成参数不兼容而重复请求。"
  try:
    params = inspect.signature(fetcher).parameters
  except (TypeError, ValueError):
    return fetcher(url, headers, timeout, mobile)
  values = {"headers": headers, "timeout": timeout, "mobile": mobile}
  if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
    return fetcher(url, **values)
  if any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params.values()):
    return fetcher(url, headers, timeout, mobile)
  return fetcher(url, **{k: v for k, v in values.items() if k in params})
def _default_fetcher(url: str, headers: Dict[str, str], timeout: int = 20,
                     mobile: bool = True) -> Any:
  "默认走 `http_utils` 的移动端会话 + 完整重试链（可注入替换用于离线测试）。"
  try:
    import http_utils
  except ImportError:
    from scripts import http_utils
  session = http_utils.get_session(mobile=mobile, headers=dict(headers),
                                     rotate_ua=False, randomize_fingerprint=False,
                                     reuse=False)
  return http_utils.http_get(url, headers=headers, session=session, timeout=timeout,
                               use_cache=False, retries=2, detect_soft_block=True)
def response_metadata(resp: Any) -> Dict[str, str]:
  "提取最终 URL、Content-Type 与 Retry-After；缺失时给空串。"
  if isinstance(resp, dict):
    headers = resp.get("headers") or {}
    final_url = str(resp.get("final_url") or resp.get("url") or "")
  else:
    headers = getattr(resp, "headers", {}) or {}
    final_url = str(getattr(resp, "final_url", "") or getattr(resp, "url", "") or "")
  try:
    items = headers.items()
  except AttributeError:
    items = []
  lowered = {str(k).lower(): str(v) for k, v in items}
  return {"content_type": lowered.get("content-type", ""),
          "retry_after": lowered.get("retry-after", ""),
          "final_url": final_url}
def _retry_after_seconds(value: Any, default: float = 0.0) -> float:
  "Retry-After 支持秒数与 HTTP-date；异常时回落到指数退避。"
  text = str(value or "").strip()
  if not text:
    return default
  try:
    return max(0.0, float(text))
  except ValueError:
    try:
      dt = parsedate_to_datetime(text)
      return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
      return default
def validate_response(resp: Any, html: str, status: int, err: str,
                      min_text_len: int = 200,
                      max_response_bytes: int = 5_000_000) -> str:
  "统一响应校验：HTTP 状态、内容类型、大小、软拦截与薄内容。"
  if err:
    return err
  if status and status not in (200, 206):
    return f"E_HTTP_STATUS: {status}"
  meta = response_metadata(resp)
  ctype = meta["content_type"].split(";", 1)[0].strip().lower()
  allowed = ("text/html", "application/xhtml+xml", "application/xml", "text/plain")
  if ctype and ctype not in allowed:
    return f"E_CONTENT_TYPE: {ctype}"
  if max_response_bytes and len(html.encode("utf-8", "replace")) > max_response_bytes:
    return f"E_RESPONSE_TOO_LARGE: > {max_response_bytes} bytes"
  if not html.strip():
    return "E_EMPTY_RESPONSE"
  blocked = bool(re.search(r"(验证码|访问被拒|请开启JavaScript|Access Denied|403 Forbidden)",
                             html[:4000], re.I)) and len(html) < 30000
  if blocked:
    return "E_SOFT_BLOCK"
  if len(html.strip()) < min_text_len:
    return f"E_THIN_CONTENT: {len(html.strip())} < {min_text_len}"
  return ""
def _attempt(url: str, mode: str, fetcher: Fetcher, headers: Dict[str, str],
             timeout: int, device: str, min_text_len: int,
             mobile: bool = True, retries: int = 0,
             retry_backoff: float = 0.25,
             deadline: Optional[float] = None,
             max_response_bytes: int = 5_000_000) -> Dict[str, Any]:
  "单端点请求，支持有限重试；每次重试都留在 retry_trace。"
  history: List[Dict[str, Any]] = []
  html, status, err, resp = "", 0, "", None
  final = {"url": url, "mode": mode, "status": 0, "text_len": 0,
      "error": "E_DEADLINE", "device": device, "mobile": mobile, "ok": False,
      "content_type": "", "final_url": url, "retry_after": "",
      "retry_index": 0, "elapsed_ms": 0}
  tries = max(0, int(retries or 0)) + 1
  for retry_index in range(tries):
    if deadline is not None and time.monotonic() >= deadline:
      err = "E_DEADLINE"
      status = 0
      html = ""
      break
    call_timeout = max(1, int(timeout))
    if deadline is not None:
      call_timeout = max(1, min(call_timeout, int(deadline - time.monotonic())))
    started = time.monotonic()
    try:
      resp = _invoke_fetcher(fetcher, url, headers, call_timeout, mobile)
      html, status, err = _normalize(resp)
    except Exception as exc:
      resp = None
      html, status, err = "", 0, f"{type(exc).__name__}: {exc}"
    err = validate_response(resp, html, status, err, min_text_len, max_response_bytes)
    meta = response_metadata(resp)
    trace = {"url": url, "mode": mode, "status": status, "text_len": len(html),
        "error": err, "device": device, "mobile": mobile, "ok": not err,
        "content_type": meta["content_type"], "final_url": meta["final_url"] or url,
        "retry_after": meta["retry_after"], "retry_index": retry_index,
        "elapsed_ms": int((time.monotonic() - started) * 1000)}
    if not err or retry_index >= tries - 1:
      final = trace
      break
    if err.startswith(("E_CONTENT_TYPE", "E_RESPONSE_TOO_LARGE", "E_DEADLINE")):
      final = trace
      break
    history.append(trace)
    delay = _retry_after_seconds(meta["retry_after"],
                                  retry_backoff * (2 ** retry_index))
    if deadline is not None:
      delay = min(delay, max(0.0, deadline - time.monotonic()))
    if delay > 0:
      time.sleep(delay)
  else:
    final = trace
  final = dict(final)
  final["retry_trace"] = history
  final["_html"] = html
  return final
def fetch_mobile(url: str, device: str = DEFAULT_DEVICE,
                 fetcher: Optional[Fetcher] = None, try_variants: bool = True,
                 max_variants: int = 5, timeout: int = 20,
                 min_text_len: int = 200, allow_desktop: bool = False,
                 discover: bool = True, retries: int = 0,
                 retry_backoff: float = 0.25,
                 deadline_ms: Optional[float] = None,
                 max_response_bytes: int = 5_000_000) -> Dict[str, Any]:
  "手机端 HTTP 抓取：原 URL → 站点声明端点 → 确定性移动变体 →（可选）桌面兜底。"
  d = get_device(device)
  headers = mobile_headers(d)
  getter = fetcher or _default_fetcher
  deadline = None if deadline_ms is None else time.monotonic() + max(0.0, float(deadline_ms)) / 1000.0
  candidates: List[str] = [url]
  if try_variants:
    candidates += mobile_url_variants(url)[1:max_variants]
  attempts: List[Dict[str, Any]] = []
  winner: Optional[Dict[str, Any]] = None
  html = ""
  shell_html = ""
  seen: set = set()
  deadline_hit = False
  def _run(cands: List[str], mobile: bool = True,
             hdrs: Optional[Dict[str, str]] = None,
             check_seen: bool = True) -> bool:
    nonlocal winner, html, shell_html, deadline_hit
    for u in cands:
      if check_seen and u in seen:
        continue
      seen.add(u)
      if deadline is not None and time.monotonic() >= deadline:
        deadline_hit = True
        attempts.append({"url": u, "mode": "mobile_http" if mobile else "desktop_fallback",
            "status": 0, "text_len": 0, "ok": False, "error": "E_DEADLINE",
            "device": d["name"], "mobile": mobile, "elapsed_ms": 0})
        return False
      hh = hdrs or headers
      call_timeout = timeout
      if deadline is not None:
        call_timeout = max(1, min(int(timeout), int(deadline - time.monotonic())))
      attempt = _attempt(u, "mobile_http" if mobile else "desktop_fallback",
                               getter, hh, call_timeout, d["name"], min_text_len, mobile,
                               retries, retry_backoff, deadline, max_response_bytes)
      candidate_html = attempt.pop("_html", "")
      attempts.extend(attempt.pop("retry_trace", []))
      attempts.append(attempt)
      if u == url and candidate_html and not shell_html:
        shell_html = candidate_html
      if attempt.get("ok"):
        winner = attempt
        html = candidate_html
        return True
    return False
  if not _run([url]):
    if try_variants:
      if discover and shell_html:
        declared = discover_mobile_endpoint(shell_html, url)["candidates"]
        if not _run(declared[:3]):
          _run(candidates[1:])
      else:
        _run(candidates[1:])
  if winner is None and allow_desktop:
    _run([url], mobile=False, hdrs=mobile_headers(get_device("desktop_chrome")),
             check_seen=False)
  markup = is_mobile_markup(html)
  error = "" if winner else (attempts[-1].get("error") if attempts else "E_NO_URL")
  return {"ok": winner is not None, "url": url,
      "final_url": (winner or {}).get("final_url", (winner or {}).get("url", "")), "html": html,
      "text_len": len(html), "device": d["name"], "device_profile": d["label"],
      "mode": (winner or {}).get("mode", ""),
      "mobile_confirmed": markup["mobile"] and (winner or {}).get("mobile", False),
      "mobile_evidence": markup, "attempts": attempts,
      "variants_tried": len(seen), "endpoint": (discover_mobile_endpoint(html, url)
                                                      if html else {"declared": [], "candidates": []}),
      "error": error, "deadline_hit": deadline_hit,
      "elapsed_ms": sum(a.get("elapsed_ms", 0) for a in attempts)}
def _safe_retry(fetcher: Fetcher, url: str, headers: Dict[str, str], timeout: int,
        mobile: bool = True) -> Any:
  "兼容保留：安全再取一次正文；新链路已直接在 _attempt 中返回正文。"
  try:
    return _invoke_fetcher(fetcher, url, headers, timeout, mobile)
  except Exception:
    return None
def mobile_browser_fetch(url: str, device: str = DEFAULT_DEVICE,
                         timeout_ms: int = 30000, headless: bool = True,
                         scroll: bool = True) -> Dict[str, Any]:
  "Playwright 真·设备模拟（is_mobile / has_touch / DPR / viewport），缺依赖明确报错。"
  d = get_device(device)
  try:
    from playwright.sync_api import sync_playwright
  except ImportError:
    return {"ok": False, "url": url, "html": "", "mode": "mobile_browser",
        "device": d["name"], "error": "E_DEP_MISSING: pip install playwright && "
                "playwright install chromium", "attempts": []}
  try:
    with sync_playwright() as pw:
      browser = pw.chromium.launch(headless=headless)
      context = browser.new_context(**playwright_context_kwargs(d))
      page = context.new_page()
      page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
      if scroll:
        try:
          page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
          page.wait_for_timeout(400)
          page.evaluate("window.scrollTo(0, 0)")
        except Exception:
          pass
      html = page.content()
      final = page.url
      context.close()
      browser.close()
    markup = is_mobile_markup(html)
    return {"ok": bool(html), "url": url, "final_url": final, "html": html,
        "text_len": len(html), "mode": "mobile_browser", "device": d["name"],
        "mobile_confirmed": markup["mobile"], "mobile_evidence": markup,
        "attempts": [{"url": url, "mode": "mobile_browser", "status": 200,
                              "text_len": len(html), "ok": bool(html), "device": d["name"]}],
        "error": ""}
  except Exception as exc:
    return {"ok": False, "url": url, "html": "", "mode": "mobile_browser",
        "device": d["name"], "error": f"{type(exc).__name__}: {exc}", "attempts": []}
def mobile_fetch(url: str, device: str = DEFAULT_DEVICE, browser: bool = False,
                 fetcher: Optional[Fetcher] = None, **kwargs: Any) -> Dict[str, Any]:
  "统一入口：移动 HTTP 链 →（可选）移动浏览器设备模拟 → 标注来源。"
  res = fetch_mobile(url, device=device, fetcher=fetcher, **kwargs)
  if res["ok"] and res["mobile_confirmed"]:
    return res
  if browser:
    br = mobile_browser_fetch(url, device=device,
                                  timeout_ms=int(kwargs.get("timeout", 20)) * 1000)
    res["attempts"] += br.get("attempts", [])
    res["browser"] = {"ok": br["ok"], "error": br.get("error", ""),
                          "mode": "mobile_browser"}
    if br["ok"] and (not res["ok"] or (br["mobile_confirmed"] and not res["mobile_confirmed"])):
      for k in ("html", "text_len", "final_url", "mode", "mobile_confirmed",
                      "mobile_evidence", "error"):
        res[k] = br.get(k, res.get(k))
      res["ok"] = True
  return res
def crawl_mobile(urls: List[str], device: str = DEFAULT_DEVICE,
                 concurrency: int = 4, fetcher: Optional[Fetcher] = None,
                 dedupe: bool = True, **kwargs: Any) -> Dict[str, Any]:
  "批量手机端抓取：并发 + URL 归一化去重 + 成功/端点/移动确认率统计。"
  items = [u.strip() for u in (urls or []) if (u or "").strip()]
  if dedupe:
    seen, uniq = set(), []
    for u in items:
      p = urlparse(u)
      key = (p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"),
                   urlencode(sorted(parse_qsl(p.query))))
      if key not in seen:
        seen.add(key)
        uniq.append(u)
    items = uniq
  results: List[Optional[Dict[str, Any]]] = [None] * len(items)
  started = time.time()
  workers = max(1, min(int(concurrency or 1), 8))
  with ThreadPoolExecutor(max_workers=workers) as pool:
    futures = {pool.submit(fetch_mobile, u, device, fetcher, **kwargs): i
                   for i, u in enumerate(items)}
    for fut in as_completed(futures):
      i = futures[fut]
      try:
        results[i] = fut.result()
      except Exception as exc:
        results[i] = {"ok": False, "url": items[i], "html": "",
                              "error": f"{type(exc).__name__}: {exc}", "attempts": []}
  rows = [r for r in results if r is not None]
  by_device: Dict[str, int] = {}
  by_mode: Dict[str, int] = {}
  for r in rows:
    by_device[r.get("device", "")] = by_device.get(r.get("device", ""), 0) + 1
    by_mode[r.get("mode", "")] = by_mode.get(r.get("mode", ""), 0) + 1
  return {"results": rows,
      "stats": {"total": len(items), "ok": sum(1 for r in rows if r["ok"]),
                      "failed": sum(1 for r in rows if not r["ok"]),
                      "mobile_confirmed": sum(1 for r in rows if r.get("mobile_confirmed")),
                      "endpoint_switched": sum(1 for r in rows
                                               if r.get("final_url") and r["final_url"] != r["url"]),
                      "duplicates_dropped": len(urls or []) - len(items),
                      "by_device": by_device, "by_mode": by_mode,
                      "attempts": sum(len(r.get("attempts") or []) for r in rows),
                      "elapsed_ms": int((time.time() - started) * 1000)}}
def compare_desktop_mobile(url: str, fetcher: Optional[Fetcher] = None,
                           device: str = DEFAULT_DEVICE, timeout: int = 20) -> Dict[str, Any]:
  "同一 URL 桌面 / 移动双抓对比，回答\"移动版是不是更完整\"。"
  getter = fetcher or _default_fetcher
  d = get_device(device)
  dh = get_device("desktop_chrome")
  m = _attempt(url, "mobile_http", getter, mobile_headers(d), timeout, d["name"], 50, True)
  desk = _attempt(url, "desktop_http", getter, mobile_headers(dh), timeout, dh["name"], 50, False)
  mh = m.pop("_html", "")
  dhh = desk.pop("_html", "")
  return {"url": url, "mobile": {"ok": m.get("ok", False), "text_len": m["text_len"],
                                   "status": m["status"], "markup": is_mobile_markup(mh),
                                   "text_len_confirmed": len(mh)},
      "desktop": {"ok": desk.get("ok", False), "text_len": desk["text_len"],
            "status": desk["status"], "text_len_confirmed": len(dhh)},
      "length_delta": m["text_len"] - desk["text_len"],
      "longer_side": ("mobile" if m["text_len"] > desk["text_len"]
              else "desktop" if desk["text_len"] > m["text_len"] else "equal"),
      "note": "长度只作参考；以 is_mobile_markup 的信号与正文抽取结果判断真实可用性"}
def self_check() -> Dict[str, Any]:
  "离线自检：端点重写 / 指纹头 / 设备上下文 / 端点发现 / 降级链 / 批量。"
  url = "https://www.example.com/news/1.html?x=2"
  variants = mobile_url_variants(url)
  d = get_device("pixel_7")
  kw = playwright_context_kwargs(d)
  html = ('<html><head><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<link rel="alternate" media="only screen and (max-width: 640px)" '
            'href="https://m.example.com/news/1.html"><link rel="amphtml" href="/amp/1.html">'
            '</head><body><div class="wap-page">' + "正文" * 200 + "</div></body></html>")
  def stub(u, headers=None, timeout=None, mobile=True):
    if urlparse(u).netloc.startswith("m.") or "/amp" in u:
      return {"html": html, "status": 200}
    return {"html": "<html>请下载 APP</html>", "status": 200}
  r = fetch_mobile(url, device="pixel_7", fetcher=stub, min_text_len=200)
  batch = crawl_mobile([url, url, url + "&y=3"], device="iphone_14_pro",
                         fetcher=stub, concurrency=2, min_text_len=200)
  checks = {
    "device_count": len(DEVICE_PROFILES) >= 6,
    "mobile_header": mobile_headers(d)["Sec-Ch-Ua-Mobile"] == "?1",
    "context_is_mobile": kw["is_mobile"] and kw["has_touch"] and kw["device_scale_factor"] > 1,
    "host_variant": any(urlparse(u).netloc == "m.example.com" for u in variants),
    "path_variant": any(urlparse(u).path.startswith("/m/") for u in variants),
    "amp_variant": any("amp" in u for u in variants),
    "endpoint_discovery": len(discover_mobile_endpoint(html, url)["candidates"]) >= 2,
    "markup_detect": is_mobile_markup(html)["score"] >= 2,
    "app_wall": is_mobile_markup("<html>请下载 APP</html>")["app_wall"],
    "chain_switched": r["ok"] and r["final_url"] != url,
    "confirmed": r["mobile_confirmed"],
    "attempts": len(r["attempts"]) >= 2,
    "batch": batch["stats"]["ok"] >= 1 and batch["stats"]["total"] == 2
                 and batch["stats"]["duplicates_dropped"] == 1,
    "desktop_variants": len(desktop_url_variants("https://m.example.com/m/a")) >= 2,
  }
  return {"ok": all(checks.values()), "checks": checks,
      "devices": len(DEVICE_PROFILES), "variants": len(variants),
      "attempts": len(r["attempts"]), "version": VERSION}
if __name__ == "__main__":
  print(json.dumps(self_check(), ensure_ascii=False, indent=2))
