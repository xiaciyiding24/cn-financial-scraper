# -*- coding: utf-8 -*-
"acquisition_pro.py — v12.3.0 爬取 / 下载 / 分析一体化强化（零 pip 依赖）。"
from __future__ import annotations
import hashlib
import inspect
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse, urlencode, parse_qsl
sys.dont_write_bytecode = True
VERSION = "12.4.0"
DEFAULT_MODE = "auto"
MODES = ("auto", "desktop", "mobile", "browser")
DEFAULT_MIN_TEXT = 200
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
def _import(name: str):
  "扁平模块名优先，与 `pipeline_runner._import_target` 同一约定。"
  import importlib
  try:
    return importlib.import_module(name)
  except ImportError:
    return importlib.import_module("scripts." + name)
def _normalize(resp: Any) -> Tuple[str, int, str]:
  "`StdlibResponse` / str / dict / 桩 → (html, status, error)。"
  if resp is None:
    return "", 0, "E_FETCH_FAILED: 空响应"
  if isinstance(resp, str):
    return resp, 200, ""
  if isinstance(resp, (list, tuple)) and resp:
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
  return str(html), int(getattr(resp, "status_code", 0) or 0), ""
def _default_fetcher(url: str, headers: Dict[str, str], timeout: int = 20,
                     mobile: bool = False) -> Any:
  try:
    import http_utils
  except ImportError:
    from scripts import http_utils
  session = http_utils.get_session(mobile=mobile, headers=dict(headers or {}),
                                     rotate_ua=False, randomize_fingerprint=False,
                                     reuse=False)
  return http_utils.http_get(url, headers=headers, session=session, timeout=timeout,
                               use_cache=False, retries=2, detect_soft_block=True)
def _call_fetcher(fetcher: Callable[..., Any], url: str, headers: Dict[str, str],
                  timeout: int, mobile: bool) -> Any:
  "按签名注入参数；不把函数内部 TypeError 当成可重试的参数错误。"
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
# ─── 1. 深度抓取降级链 ─────────────────────────────────────────
def deep_fetch(url: str, mode: str = DEFAULT_MODE, device: str = "",
               fetcher: Optional[Callable[..., Any]] = None,
               browser: bool = False, timeout: int = 20,
               min_text_len: int = DEFAULT_MIN_TEXT,
               try_variants: bool = True, deadline_ms: Optional[float] = None,
               retries: int = 0, retry_backoff: float = 0.25,
               max_response_bytes: int = 5_000_000) -> Dict[str, Any]:
  "桌面 / 移动 / 浏览器降级链，带响应校验、有限重试与统一截止时间。"
  started = time.monotonic()
  mode = (mode or DEFAULT_MODE).lower()
  if mode not in MODES:
    return {"ok": False, "url": url, "html": "", "mode_used": "",
        "attempts": [], "error": f"E_BAD_MODE: {mode} 不在 {MODES}",
        "error_code": "E_BAD_MODE", "deadline_hit": False}
  mw = _import("mobile_web")
  getter = fetcher or _default_fetcher
  deadline = None if deadline_ms is None else started + max(0.0, float(deadline_ms)) / 1000.0
  attempts: List[Dict[str, Any]] = []
  winner: Dict[str, Any] = {}
  deadline_hit = False
  def remaining_ms() -> Optional[float]:
    if deadline is None:
      return None
    return max(0.0, (deadline - time.monotonic()) * 1000.0)
  def http_step(target: str, mobile: bool, label: str) -> bool:
    nonlocal winner, deadline_hit
    prof = mw.get_device(device or mw.DEFAULT_DEVICE) if mobile else mw.get_device("desktop_chrome")
    headers = mw.mobile_headers(prof)
    tries = max(0, int(retries or 0)) + 1
    for retry_index in range(tries):
      if deadline is not None and time.monotonic() >= deadline:
        deadline_hit = True
        attempts.append({"url": target, "mode": label, "status": 0,
            "text_len": 0, "ok": False, "mobile": mobile, "device": prof["name"],
            "error": "E_DEADLINE", "retry_index": retry_index, "elapsed_ms": 0})
        return False
      call_timeout = max(1, int(timeout))
      if deadline is not None:
        call_timeout = max(1, min(call_timeout, int(deadline - time.monotonic())))
      attempt_started = time.monotonic()
      resp = None
      try:
        resp = _call_fetcher(getter, target, headers, call_timeout, mobile)
        html, status, err = _normalize(resp)
      except Exception as exc:
        html, status, err = "", 0, f"{type(exc).__name__}: {exc}"
      err = mw.validate_response(resp, html, status, err, min_text_len, max_response_bytes)
      meta = mw.response_metadata(resp)
      a = {"url": target, "mode": label, "status": status, "text_len": len(html),
             "ok": not err, "mobile": mobile, "device": prof["name"],
             "content_type": meta["content_type"], "final_url": meta["final_url"] or target,
             "error": err, "retry_index": retry_index,
             "elapsed_ms": int((time.monotonic() - attempt_started) * 1000)}
      attempts.append(a)
      if not err:
        winner = {"html": html, "final_url": a["final_url"], "mode_used": label,
                        "mobile_confirmed": mw.is_mobile_markup(html)["mobile"] and mobile,
                        "device": prof["name"]}
        return True
      if retry_index >= tries - 1 or err.startswith(("E_CONTENT_TYPE", "E_RESPONSE_TOO_LARGE", "E_DEADLINE")):
        return False
      delay = mw._retry_after_seconds(meta["retry_after"], retry_backoff * (2 ** retry_index))
      if deadline is not None:
        delay = min(delay, max(0.0, deadline - time.monotonic()))
      if delay > 0:
        time.sleep(delay)
    return False
  if mode in ("desktop", "auto"):
    http_step(url, False, "desktop_http")
  if not winner and mode in ("mobile", "auto"):
    left = remaining_ms()
    if left is not None and left <= 0:
      deadline_hit = True
      attempts.append({"url": url, "mode": "mobile_http", "status": 0,
          "text_len": 0, "ok": False, "error": "E_DEADLINE", "elapsed_ms": 0})
    else:
      mr = mw.fetch_mobile(url, device=device or mw.DEFAULT_DEVICE, fetcher=getter,
                               timeout=timeout, min_text_len=min_text_len,
                               try_variants=try_variants, retries=retries,
                               retry_backoff=retry_backoff, deadline_ms=left,
                               max_response_bytes=max_response_bytes)
      attempts.extend(mr.get("attempts", []))
      deadline_hit = deadline_hit or bool(mr.get("deadline_hit"))
      if mr.get("ok") and mr.get("html"):
        winner = {"html": mr["html"], "final_url": mr.get("final_url") or url,
                        "mode_used": "mobile_http", "mobile_confirmed": mr.get("mobile_confirmed", False),
                        "device": mr.get("device", "")}
  if not winner and mode in ("browser", "auto") and browser:
    left = remaining_ms()
    if left is not None and left <= 0:
      deadline_hit = True
      attempts.append({"url": url, "mode": "mobile_browser", "status": 0,
          "text_len": 0, "ok": False, "error": "E_DEADLINE", "elapsed_ms": 0})
    else:
      br = mw.mobile_browser_fetch(url, device=device or mw.DEFAULT_DEVICE,
                                       timeout_ms=int(min(timeout * 1000, left or timeout * 1000)))
      attempts.extend(br.get("attempts", []))
      attempts.append({"url": br.get("final_url") or url, "mode": "mobile_browser", "ok": br["ok"],
                           "error": br.get("error", ""), "text_len": br.get("text_len", 0),
                           "status": 200 if br["ok"] else 0,
                           "device": br.get("device", ""), "elapsed_ms": 0})
      if br.get("ok"):
        winner = {"html": br["html"], "final_url": br.get("final_url") or url,
                        "mode_used": "mobile_browser",
                        "mobile_confirmed": br.get("mobile_confirmed", False),
                        "device": br.get("device", "")}
  error = "" if winner else (attempts[-1].get("error") if attempts
                              else "E_FETCH_FAILED: 没有可执行的抓取方式")
  error_code = "" if winner else ("E_DEADLINE" if deadline_hit else
                                  "E_FETCH_FAILED" if not str(error).startswith("E_") else str(error).split(":", 1)[0])
  return {"ok": bool(winner), "url": url,
           "final_url": winner.get("final_url", ""), "html": winner.get("html", ""),
           "text_len": len(winner.get("html", "")), "mode_used": winner.get("mode_used", ""),
           "mobile_confirmed": winner.get("mobile_confirmed", False),
           "device": winner.get("device", ""), "attempts": attempts,
           "error": error, "error_code": error_code, "deadline_hit": deadline_hit,
           "elapsed_ms": int((time.monotonic() - started) * 1000)}
def crawl_page(url: str, mode: str = DEFAULT_MODE, device: str = "",
               extract: bool = True, include_core: bool = True,
               include_images: bool = True, image_limit: int = 100,
               include_html: bool = False, download_images: bool = False,
               save_dir: str = "", max_images: int = 20,
               fetcher: Optional[Callable[..., Any]] = None,
               image_fetcher: Optional[Callable[[str], Optional[bytes]]] = None,
               browser: bool = False, timeout: int = 20,
               min_text_len: int = DEFAULT_MIN_TEXT,
               try_variants: bool = True, translate_to: str = "",
               translation_mode: str = "auto",
               translator: Optional[Callable[..., Any]] = None,
               deadline_ms: Optional[float] = None, retries: int = 0,
               retry_backoff: float = 0.25,
               max_response_bytes: int = 5_000_000) -> Dict[str, Any]:
  "抓取单页并**把核心关键信息与图片信息一并结构化**，可顺手下载图片资产或翻译。"
  fetched = deep_fetch(url, mode=mode, device=device, fetcher=fetcher,
                         browser=browser, timeout=timeout,
                         min_text_len=min_text_len, try_variants=try_variants,
                         deadline_ms=deadline_ms, retries=retries,
                         retry_backoff=retry_backoff,
                         max_response_bytes=max_response_bytes)
  out: Dict[str, Any] = {k: v for k, v in fetched.items() if k != "html"}
  out["url"] = url
  if include_html:
    out["html"] = fetched.get("html", "")
  if not fetched["ok"]:
    out["core"] = {}
    out["images"] = {"count": 0, "images": [], "stats": {}}
    out["quality"] = {"score": 0, "grade": "D", "caveats": [fetched["error"]]}
    return out
  html = fetched["html"]
  if extract:
    pi = _import("page_intelligence")
    info = pi.extract_page_intelligence(html, fetched["final_url"] or url,
                      include_core=include_core,
                      include_images=include_images,
                      image_limit=image_limit)
    out["page_type"] = info.get("page_type", "")
    out["core"] = {k: v for k, v in (info.get("core") or {}).items()
                       if k not in ("text", "main_text", "meta_raw", "jsonld")}
    out["images"] = info.get("images") or {"count": 0, "images": [], "stats": {}}
    out["quality"] = info.get("quality") or {}
    out["content"] = (info.get("core") or {}).get("summary", "")
    out["title"] = (info.get("core") or {}).get("title", "")
    out["publish_time"] = (info.get("core") or {}).get("publish_time", "")
  else:
    out["page_type"], out["core"], out["images"], out["quality"] = "", {}, {}, {}
    out["content"] = re.sub(r"<[^>]+>", " ", html)[:2000]
  if download_images:
    pi = _import("page_intelligence")
    out["assets"] = pi.download_image_assets(
      html, fetched["final_url"] or url, save_dir=save_dir,
      max_images=max_images, fetcher=image_fetcher)
  if translate_to:
    tu = _import("translate_utils")
    if hasattr(tu, "translate_page_result"):
      out = tu.translate_page_result(out, mode=translation_mode,
                                      target_lang=translate_to, translator=translator)
    else:
      out["translation_error"] = "E_TRANSLATION_UNAVAILABLE"
  return out
def crawl_pages(urls: Sequence[str], mode: str = DEFAULT_MODE, device: str = "",
        workers: int = 4, dedupe: bool = True,
        early_stop_fail_rate: float = 0.9, early_stop_min_samples: int = 8,
        fetcher: Optional[Callable[..., Any]] = None,
        **kwargs: Any) -> Dict[str, Any]:
  "批量深度抓取：并发 ≤8、URL 归一化去重、全域失败时早停、分域/分模式统计。"
  items = [str(u).strip() for u in (urls or []) if str(u or "").strip()]
  dropped = 0
  if dedupe:
    seen, uniq = set(), []
    for u in items:
      p = urlparse(u)
      key = (p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"),
                   urlencode(sorted(parse_qsl(p.query))))
      if key not in seen:
        seen.add(key)
        uniq.append(u)
    dropped, items = len(items) - len(uniq), uniq
  results: List[Optional[Dict[str, Any]]] = [None] * len(items)
  started = time.time()
  pool_size = max(1, min(int(workers or 1), 8))
  stopped_early = False
  with ThreadPoolExecutor(max_workers=pool_size) as pool:
    futures = {pool.submit(crawl_page, u, mode, device, fetcher=fetcher, **kwargs): i
                   for i, u in enumerate(items)}
    done = 0
    for fut in as_completed(futures):
      i = futures[fut]
      try:
        results[i] = fut.result()
      except Exception as exc:
        results[i] = {"ok": False, "url": items[i], "error": f"{type(exc).__name__}: {exc}",
                              "attempts": [], "mode_used": "", "core": {},
                              "images": {"count": 0, "images": [], "stats": {}}}
      done += 1
      if (done >= early_stop_min_samples and not stopped_early
          and early_stop_fail_rate > 0):
        rows = [r for r in results if r is not None]
        if rows and sum(1 for r in rows if not r["ok"]) / len(rows) >= early_stop_fail_rate:
          stopped_early = True
          for f in futures:
            f.cancel()
  rows = [r for r in results if r is not None]
  skipped = len(items) - len(rows)
  by_mode = Counter(r.get("mode_used") or "failed" for r in rows)
  by_domain = Counter(urlparse(r.get("url", "")).netloc for r in rows)
  by_status = Counter("ok" if r.get("ok") else "failed" for r in rows)
  by_type = Counter(r.get("page_type") or "unknown" for r in rows if r.get("ok"))
  return {"results": rows,
      "stats": {"total": len(items), "done": len(rows), "skipped_early_stop": skipped,
                      "ok": by_status["ok"], "failed": by_status["failed"],
                      "success_rate": round(by_status["ok"] / len(rows), 3) if rows else 0.0,
                      "duplicates_dropped": dropped, "stopped_early": stopped_early,
                      "by_mode": dict(by_mode), "by_domain": dict(by_domain),
                      "by_status": dict(by_status), "by_page_type": dict(by_type),
                      "mobile_confirmed": sum(1 for r in rows if r.get("mobile_confirmed")),
                      "images_found": sum((r.get("images") or {}).get("count", 0) for r in rows),
                      "attempts": sum(len(r.get("attempts") or []) for r in rows),
                      "elapsed_ms": int((time.time() - started) * 1000)}}
def deep_crawl(url: str, **kwargs: Any) -> Dict[str, Any]:
  "`crawl_page` 的别名，便于按\"深度爬取\"语义调用。"
  return crawl_page(url, **kwargs)
# ─── 2. 资产下载（逐文件 sha256 清单 + 失败项可补下） ───────────
def _default_downloader(url: str, save_dir: str, filename: str,
            timeout: int = 60, resume: bool = True) -> Optional[str]:
  import http_utils
  return http_utils.download_file(url, save_dir=save_dir, filename=filename or None,
                  timeout=timeout, resume=resume, use_cache=False)
def _parse_asset(item: Any) -> Tuple[str, str]:
  if isinstance(item, str):
    if "|" in item:
      u, name = item.split("|", 1)
      return u.strip(), name.strip()
    return item.strip(), ""
  if isinstance(item, dict):
    return str(item.get("url") or "").strip(), str(item.get("name") or item.get("filename") or "").strip()
  return "", ""
def _invoke_downloader(grab: Callable[..., Any], url: str, save_dir: str,
                       filename: str, timeout: int, resume: bool) -> Any:
  "按下载器签名传位置参数，避免吞掉函数内部 TypeError。"
  try:
    params = list(inspect.signature(grab).parameters.values())
  except (TypeError, ValueError):
    return grab(url, save_dir, filename, timeout, resume)
  positional = [p for p in params if p.kind in (
      inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
  if any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params):
    return grab(url, save_dir, filename, timeout, resume)
  args = (url, save_dir, filename, timeout, resume)
  return grab(*args[:len(positional)])
def _hash_file(path: Path) -> Tuple[str, int]:
  "分块哈希，避免大文件整份读入内存。"
  digest = hashlib.sha256()
  size = 0
  with path.open("rb") as handle:
    while True:
      chunk = handle.read(1024 * 1024)
      if not chunk:
        break
      size += len(chunk)
      digest.update(chunk)
  return digest.hexdigest(), size
def download_assets(items: Sequence[Any], save_dir: str = "",
          concurrency: int = 4, downloader: Optional[Callable[..., Any]] = None,
          expect_sha256: Optional[Dict[str, str]] = None,
          min_bytes: int = 0, timeout: int = 60,
          resume: bool = True, write_manifest: bool = True) -> Dict[str, Any]:
  "批量下载图片/PDF 等资产，产出**逐文件 sha256 + 字节数 + 失败清单**。"
  dest = Path(save_dir) if save_dir else DATA_DIR / "downloads" / "assets"
  if write_manifest:
    dest.mkdir(parents=True, exist_ok=True)
  pairs = [_parse_asset(x) for x in (items or [])]
  pairs = [(u, n) for u, n in pairs if u]
  seen, uniq = set(), []
  for u, n in pairs:
    if u not in seen:
      seen.add(u)
      uniq.append((u, n))
  dropped = len(pairs) - len(uniq)
  grab = downloader or _default_downloader
  results: List[Optional[Dict[str, Any]]] = [None] * len(uniq)
  def one(i: int, u: str, name: str) -> Dict[str, Any]:
    started = time.time()
    try:
      path = _invoke_downloader(grab, u, str(dest), name, timeout, resume)
    except Exception as exc:
      return {"url": u, "ok": False, "reason": f"{type(exc).__name__}: {exc}"}
    if not path or not Path(path).is_file():
      return {"url": u, "ok": False, "reason": "E_DOWNLOAD_FAILED: 未落盘"}
    try:
      digest, size = _hash_file(Path(path))
    except OSError as exc:
      return {"url": u, "ok": False, "reason": f"E_HASH_FAILED: {exc}"}
    if min_bytes and size < min_bytes:
      return {"url": u, "ok": False, "reason": f"E_TOO_SMALL: {size} < {min_bytes}"}
    want = str((expect_sha256 or {}).get(u, "") or "").strip().lower()
    if want and want != digest:
      return {"url": u, "ok": False, "reason": "E_SHA_MISMATCH", "sha256": digest}
    return {"url": u, "ok": True, "name": Path(path).name, "path": str(path),
        "sha256": digest, "bytes": size,
        "elapsed_ms": int((time.time() - started) * 1000)}
  with ThreadPoolExecutor(max_workers=max(1, min(int(concurrency or 1), 8))) as pool:
    futures = {pool.submit(one, i, u, n): i for i, (u, n) in enumerate(uniq)}
    for fut in as_completed(futures):
      i = futures[fut]
      try:
        results[i] = fut.result()
      except Exception as exc:
        results[i] = {"url": uniq[i][0], "ok": False,
                              "reason": f"{type(exc).__name__}: {exc}"}
  rows = [r for r in results if r is not None]
  files = [r for r in rows if r["ok"]]
  failed = [r for r in rows if not r["ok"]]
  digests: Dict[str, str] = {}
  duplicates: List[Dict[str, str]] = []
  for f in files:
    if f["sha256"] in digests:
      duplicates.append({"url": f["url"], "duplicate_of": digests[f["sha256"]]})
    else:
      digests[f["sha256"]] = f["name"]
  manifest = {"schema_version": "1.0", "count": len(files),
        "files": [{k: v for k, v in f.items() if k != "path"} for f in files],
        "failed": failed, "duplicates": duplicates}
  if write_manifest:
    try:
      (dest / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
      pass
  return {"ok": bool(files) and not failed, "save_dir": str(dest),
      "files": files, "failed": failed, "manifest": manifest,
      "stats": {"total": len(uniq), "ok": len(files), "failed": len(failed),
                      "duplicates": len(duplicates), "duplicates_dropped": dropped,
                      "bytes": sum(f["bytes"] for f in files)}}
# ─── 3. 爬取结果集分析 ─────────────────────────────────────────
def _records_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
  out = []
  for r in records or []:
    if isinstance(r, dict):
      out.append(r)
  return out
def analyze_crawl_set(records: Sequence[Dict[str, Any]], min_sample: int = 10) -> Dict[str, Any]:
  "对一批 `crawl_page` 结果做汇总分析：事实共识、实体、图片、语言/翻译与统计趋势。"
  rows = _records_of(records)
  ok_rows = [r for r in rows if r.get("ok")]
  try:
    min_sample = max(1, int(min_sample))
  except (TypeError, ValueError):
    min_sample = 10
  domains = Counter(urlparse(r.get("url", "")).netloc for r in rows
                    if urlparse(r.get("url", "")).netloc)
  modes = Counter(r.get("mode_used") or "failed" for r in rows)
  types = Counter(r.get("page_type") or "unknown" for r in ok_rows)
  fields = ("title", "author", "publish_time", "summary", "canonical_url", "key_facts")
  fill: Dict[str, float] = {}
  for f in fields:
    hits = sum(1 for r in ok_rows if (r.get("core") or {}).get(f) or
                   (f == "title" and r.get("title")) or
                   (f == "publish_time" and r.get("publish_time")) or
                   (f == "summary" and r.get("content")))
    fill[f] = round(hits / len(ok_rows), 3) if ok_rows else 0.0
  facts: Counter = Counter()
  fact_meta: Dict[Tuple[str, str], Dict[str, Any]] = {}
  for page_index, r in enumerate(ok_rows):
    seen_in_page = set()
    domain = urlparse(r.get("url", "")).netloc
    for f in ((r.get("core") or {}).get("key_facts") or [])[:40]:
      if not isinstance(f, dict):
        continue
      key = (str(f.get("label", "") or "").strip(), str(f.get("value", "") or "").strip())
      if not all(key) or key in seen_in_page:
        continue
      seen_in_page.add(key)
      facts[key] += 1
      meta = fact_meta.setdefault(key, {"kind": f.get("kind", ""),
          "confidence": f.get("confidence", 0), "domains": set(), "urls": []})
      if domain:
        meta["domains"].add(domain)
      if r.get("url"):
        meta["urls"].append(str(r["url"]))
  top_facts = []
  for k, v in facts.most_common(30):
    meta = fact_meta[k]
    top_facts.append({"label": k[0], "value": k[1], "pages": v,
        "unique_domains": len(meta["domains"]), "source_urls": list(dict.fromkeys(meta["urls"]))[:10],
        "kind": meta["kind"], "confidence": meta["confidence"],
        "cross_page_confirmed": v >= 2,
        "cross_domain_confirmed": v >= 2 and len(meta["domains"]) >= 2})
  ent: Dict[str, Counter] = {k: Counter() for k in
                               ("stock_codes", "amounts", "percentages", "dates")}
  for r in ok_rows:
    e = (r.get("core") or {}).get("entities") or {}
    for k in ent:
      for v in (e.get(k) or []):
        ent[k][str(v)] += 1
  entities = {k: [{"value": v, "pages": c} for v, c in ent[k].most_common(20)]
        for k in ent}
  kinds: Counter = Counter()
  formats: Counter = Counter()
  img_total = lazy = missing_alt = captioned = 0
  heroes: List[Dict[str, str]] = []
  for r in ok_rows:
    imgs = r.get("images") or {}
    img_total += imgs.get("count", 0)
    st = imgs.get("stats") or {}
    for k, v in (st.get("by_kind") or {}).items():
      kinds[k] += v
    for k, v in (st.get("by_format") or {}).items():
      formats[k] += v
    lazy += st.get("lazy", 0)
    missing_alt += st.get("missing_alt", 0)
    captioned += st.get("captioned", 0)
    hero = (imgs.get("hero_image") or {}).get("url", "")
    if hero:
      heroes.append({"url": r.get("url", ""), "hero": hero})
  images = {"total": img_total, "per_page": round(img_total / len(ok_rows), 2) if ok_rows else 0,
              "by_kind": dict(kinds), "by_format": dict(formats),
              "chart_ratio": round(kinds.get("chart", 0) / img_total, 3) if img_total else 0.0,
              "lazy": lazy, "missing_alt": missing_alt, "captioned": captioned,
              "accessibility": round(1 - missing_alt / img_total, 3) if img_total else None,
              "hero_images": heroes[:20]}
  success_rate = len(ok_rows) / len(rows) if rows else 0.0
  avg_fill = sum(fill.values()) / len(fill) if fill else 0.0
  components = {"success_rate": round(40 * success_rate, 1),
                "field_fill": round(30 * avg_fill, 1),
                "sample": round(20 * min(1, len(ok_rows) / min_sample), 1),
                "source_diversity": round(10 * min(1, len(domains) / 3), 1)}
  score = round(sum(components.values()), 1)
  grade = "A" if score >= 80 else "B" if score >= 60 else "C" if score >= 40 else "D"
  cannot: List[str] = []
  cannot_struct: List[Dict[str, str]] = []
  if len(ok_rows) < min_sample:
    text = f"样本 {len(ok_rows)} < {min_sample}：不能给比例/排名/趋势类结论"
    cannot.append(text)
    cannot_struct.append({"kind": "sample", "statement": "比例/排名/趋势类结论", "reason": text})
  if len(domains) < 2:
    text = "单域名：不能给跨源一致性结论"
    cannot.append(text)
    cannot_struct.append({"kind": "source", "statement": "跨源一致性结论", "reason": text})
  if images["accessibility"] is None:
    text = "无图片样本：不能评价图片可访问性"
    cannot.append(text)
    cannot_struct.append({"kind": "images", "statement": "图片可访问性结论", "reason": text})
  languages: Counter = Counter()
  translation_ok = 0
  providers: Counter = Counter()
  flat_records: List[Dict[str, Any]] = []
  tu = _import("translate_utils")
  for r in ok_rows:
    core = r.get("core") or {}
    text = " ".join(str(core.get(k) or r.get(k) or "") for k in ("title", "summary"))
    lang = tu.detect_language(text) if hasattr(tu, "detect_language") else ("zh" if re.search(r"[\u4e00-\u9fff]", text) else "en")
    languages[lang] += 1
    tr = r.get("_translation") or core.get("_translation") or {}
    if tr.get("ok") or tr.get("complete") or tr.get("provider") not in (None, "", "none"):
      translation_ok += 1
      providers[str(tr.get("provider") or "unknown")] += 1
    flat_records.append({"title": core.get("title") or r.get("title") or "",
        "summary": core.get("summary") or r.get("content") or "",
        "content": core.get("content") or r.get("content") or "",
        "source": urlparse(r.get("url", "")).netloc or "unknown",
        "publish_time": core.get("publish_time") or r.get("publish_time") or "",
        "url": r.get("url") or "", "sentiment": r.get("sentiment") or core.get("sentiment") or "unknown"})
  text_analysis = None
  if flat_records:
    try:
      ae = _import("analysis_engine")
      text_analysis = ae.analyze_records(flat_records, days=0, min_sample=min_sample)
    except Exception:
      text_analysis = None
  cross = [f for f in top_facts if f["cross_page_confirmed"]]
  cross_domain = [f for f in top_facts if f["cross_domain_confirmed"]]
  conclusions: List[Dict[str, Any]] = []
  for f in cross_domain[:10]:
    conclusions.append({"claim_id": f"fact:{f['label']}:{f['value']}", "kind": "fact",
        "status": "supported", "statement": f"{f['label']}：{f['value']}",
        "confidence": "medium" if f["unique_domains"] >= 2 else "low",
        "method": "跨页标签+值精确匹配", "n": f["pages"],
        "evidence": f"{f['pages']} 页 / {f['unique_domains']} 个域名",
        "source_refs": f["source_urls"],
        "caveats": ["精确匹配只证明重复提及，不证明事实真实或口径一致"]})
  if text_analysis:
    for idx, claim in enumerate(text_analysis.get("conclusions") or []):
      if isinstance(claim, dict):
        item = dict(claim)
        item.setdefault("claim_id", f"text:{idx}")
        item.setdefault("kind", "text_statistics")
        item.setdefault("status", "supported")
        conclusions.append(item)
  insights: List[str] = []
  if success_rate < 0.6:
    insights.append(f"抓取成功率 {success_rate:.0%} 偏低，检查反爬状态或切 mode=mobile/browser")
  if kinds.get("chart", 0):
    insights.append(f"识别到 {kinds['chart']} 张图表型图片，适合进研报配图清单")
  if missing_alt and img_total:
    insights.append(f"{missing_alt}/{img_total} 张图片缺 alt，图片语义只能靠 URL 与类型词表推断")
  if cross:
    insights.append(f"{len(cross)} 条关键事实被 2 页以上重复提及，可作跨页共识候选")
  if cross_domain:
    insights.append(f"{len(cross_domain)} 条事实覆盖 2 个以上域名，可作跨域核对候选")
  if modes.get("mobile_http", 0):
    insights.append(f"{modes['mobile_http']} 页由手机端链命中，移动端正文可能比桌面更完整")
  if translation_ok:
    insights.append(f"{translation_ok}/{len(ok_rows)} 页带翻译结果；术语标注不等于完整译文")
  if not insights:
    insights.append("样本信息量有限，先看清单与字段填充率，暂不生成倾向性结论")
  return {"ok": bool(ok_rows), "schema_version": "1.1",
      "summary": {"total": len(rows), "ok": len(ok_rows),
            "failed": len(rows) - len(ok_rows),
            "success_rate": round(success_rate, 3),
            "unique_domains": len(domains), "unique_modes": len(modes)},
      "distribution": {"by_domain": dict(domains), "by_mode": dict(modes),
                             "by_page_type": dict(types), "by_language": dict(languages)},
      "core": {"field_fill_rate": fill, "avg_fill_rate": round(avg_fill, 3),
                     "top_facts": top_facts, "cross_page_facts": len(cross),
                     "cross_domain_facts": len(cross_domain)},
      "entities": entities, "images": images,
      "translation": {"ok": translation_ok, "coverage": round(translation_ok / len(ok_rows), 3) if ok_rows else 0.0,
                          "providers": dict(providers)},
      "text_analysis": text_analysis, "conclusions": conclusions,
      "quality": {"score": score, "grade": grade, "min_sample": min_sample,
            "score_components": components, "cannot_conclude": cannot,
            "cannot_conclude_struct": cannot_struct},
      "insights": insights, "version": VERSION}
def render_crawl_analysis_markdown(report: Dict[str, Any]) -> str:
  "容错渲染爬取结果集分析；缺字段时保留可读提示而不是抛异常。"
  report = report if isinstance(report, dict) else {}
  s = report.get("summary") if isinstance(report.get("summary"), dict) else {}
  q = report.get("quality") if isinstance(report.get("quality"), dict) else {}
  core = report.get("core") if isinstance(report.get("core"), dict) else {}
  entities = report.get("entities") if isinstance(report.get("entities"), dict) else {}
  images = report.get("images") if isinstance(report.get("images"), dict) else {}
  L = ["# 爬取结果集分析", "",
         f"- 页面 {s.get('total', 0)} 个（成功 {s.get('ok', 0)} / 失败 {s.get('failed', 0)}，"
         f"成功率 {float(s.get('success_rate', 0) or 0):.0%}）；域名 {s.get('unique_domains', 0)} 个",
         f"- 抽取质量：**{q.get('score', 0)}（{q.get('grade', 'D')}）**；最小结论样本 {q.get('min_sample', 10)}", "",
         "## 关键事实（跨页共识优先）"]
  facts = core.get("top_facts") if isinstance(core.get("top_facts"), list) else []
  for f in facts[:12]:
    if not isinstance(f, dict):
      continue
    mark = " ✅多页" if f.get("cross_page_confirmed") else ""
    if f.get("cross_domain_confirmed"):
      mark += " ✅跨域"
    L.append(f"- {f.get('label', '')}：{f.get('value', '')}（{f.get('pages', 0)} 页 / {f.get('kind', '')}）{mark}")
  if not facts:
    L.append("- （未发现可确认的关键事实）")
  L += ["", "## 实体与数字",
          f"- 股票代码 {len(entities.get('stock_codes') or [])} 个 / "
          f"金额 {len(entities.get('amounts') or [])} 个 / "
          f"百分比 {len(entities.get('percentages') or [])} 个 / "
          f"日期 {len(entities.get('dates') or [])} 个", "",
          "## 图片信息",
          f"- 共 {images.get('total', 0)} 张（{images.get('per_page', 0)} 张/页）；"
          f"图表占比 {float(images.get('chart_ratio', 0) or 0):.0%}；"
          f"懒加载 {images.get('lazy', 0)} / 缺 alt {images.get('missing_alt', 0)} / "
          f"带说明 {images.get('captioned', 0)}"]
  if images.get("by_kind"):
    L.append("- 类型：" + "、".join(f"{k} {v}" for k, v in images["by_kind"].items()))
  tr = report.get("translation") if isinstance(report.get("translation"), dict) else {}
  if tr:
    try:
      coverage = float(tr.get("coverage", 0) or 0)
    except (TypeError, ValueError):
      coverage = 0.0
    L += ["", "## 语言与翻译", f"- 翻译覆盖：{coverage:.0%}；provider：{tr.get('providers', {})}"]
  conclusions = report.get("conclusions") if isinstance(report.get("conclusions"), list) else []
  if conclusions:
    L += ["", "## 可支持结论"]
    for item in conclusions[:12]:
      if isinstance(item, dict):
        L.append(f"- {item.get('statement', '')}（{item.get('confidence', 'low')} / {item.get('method', 'n/a')}）")
  L += ["", "## 洞察"]
  L += [f"- {x}" for x in (report.get("insights") or [])]
  cannot = q.get("cannot_conclude") or []
  if cannot:
    L += ["", "## 不能下的结论"] + [f"- {x}" for x in cannot]
  return "\n".join(L)
def self_check() -> Dict[str, Any]:
  "离线自检：注入 fetcher / downloader，不联网、不写盘。"
  html = ('<html><head><title>某某基金 2026 年报</title><meta name="author" content="研究部">'
            '<meta property="article:published_time" content="2026-03-20">'
            '<meta name="viewport" content="width=device-width">'
            '<meta property="og:image" content="/hero.png"></head><body>'
            '<h1>某某基金 2026 年报</h1><p>营业收入 1200 亿元，同比增长 12.5%，'
            '净利润 380 亿元，股票代码 600519。</p>'
            '<figure><img src="/chart.png" alt="营收趋势图" width="800" height="400">'
            '<figcaption>营收趋势</figcaption></figure>'
            '<img data-src="/qr.png" alt="二维码" class="qrcode" loading="lazy">'
            '<img src="/logo.png" alt="站点 logo" class="logo" width="120" height="40">'
      + "<p>正文内容</p>" * 30 + "</body></html>")
  url = "https://www.example.com/report/1.html"
  def stub(u, headers=None, timeout=None, mobile=False):
    return {"html": html if "m.example.com" in u or "www.example.com" in u else "",
        "status": 200}
  png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + b"\x00" * 8 + b"\x00" * 96)
  one = crawl_page(url, mode="auto", fetcher=stub)
  pi = _import("page_intelligence")
  dl = pi.download_image_assets(html, url, fetcher=lambda u: png if u.endswith(".png") else None,
                                  write_files=False)
  many = crawl_pages([url, url, "https://m.example.com/report/2.html"],
                       fetcher=stub, workers=2, include_images=True)
  rep = analyze_crawl_set(many["results"])
  files = [{"url": "https://x/a.png", "name": "a.png"}]
  import tempfile
  with tempfile.TemporaryDirectory() as td:
    assets = download_assets(files, save_dir=td, write_manifest=False,
                                 downloader=lambda u, d, n, t, r: _touch(td, n, png))
    manifest_ok = assets["stats"]["ok"] == 1 and len(assets["files"][0]["sha256"]) == 64
  checks = {
    "fetch_chain": one["ok"] and bool(one["attempts"]),
    "core_facts": len((one.get("core") or {}).get("key_facts") or []) >= 3,
    "image_info": (one.get("images") or {}).get("count", 0) >= 3,
    "image_stats": bool((one.get("images") or {}).get("stats", {}).get("by_kind")),
    "assets_sha": all(len(f["sha256"]) == 64 for f in dl["files"]) and bool(dl["files"]),
    "batch_dedupe": many["stats"]["duplicates_dropped"] == 1,
    "batch_success": many["stats"]["ok"] >= 2,
    "analysis_grade": rep["quality"]["grade"] in "ABCD",
    "analysis_facts": len(rep["core"]["top_facts"]) >= 1,
    "analysis_images": rep["images"]["total"] >= 1,
    "honesty": bool(rep["quality"]["cannot_conclude"]),
    "download_manifest": manifest_ok,
    "markdown": "关键事实" in render_crawl_analysis_markdown(rep),
  }
  return {"ok": all(checks.values()), "checks": checks,
      "attempts": len(one["attempts"]), "pages": many["stats"]["total"],
      "facts": len(rep["core"]["top_facts"]), "version": VERSION}
def _touch(folder: str, name: str, data: bytes) -> str:
  p = Path(folder) / name
  p.write_bytes(data)
  return str(p)
if __name__ == "__main__":
  print(json.dumps(self_check(), ensure_ascii=False, indent=2))
