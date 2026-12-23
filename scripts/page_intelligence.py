# -*- coding: utf-8 -*-
"page_intelligence.py — v12.3.0 页面核心关键信息 + 图片信息抽取（零 pip 依赖）。"
from __future__ import annotations
import base64
import hashlib
import html as html_mod
import json
import os
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
sys.dont_write_bytecode = True
VERSION = "12.3.0"
# ─── 常量与词表 ────────────────────────────────────────────────
META_FIELD_MAP = {
  "description": "description", "og:description": "description",
  "twitter:description": "description",
  "keywords": "keywords", "article:tag": "keywords", "news_keywords": "keywords",
  "author": "author", "og:site_name": "site_name", "application-name": "site_name",
  "article:published_time": "publish_time", "datepublished": "publish_time",
  "date": "publish_time", "pubdate": "publish_time", "weibo:article:create_at": "publish_time",
  "article:modified_time": "modified_time", "datemodified": "modified_time",
  "last-modified": "modified_time",
  "og:title": "title", "twitter:title": "title",
  "og:url": "canonical_url", "twitter:url": "canonical_url",
  "og:image": "og_image", "twitter:image": "og_image", "twitter:image:src": "og_image",
  "og:type": "content_type", "og:locale": "language", "language": "language",
  "og:image:alt": "og_image_alt", "twitter:image:alt": "og_image_alt",
}
FIN_FACT_LABELS = (
  "营业收入", "营收", "净利润", "归母净利润", "扣非净利润", "总资产", "净资产",
  "每股收益", "roe", "净资产收益率", "毛利率", "净利率", "资产负债率",
  "同比增长", "同比", "环比", "增长率", "成交额", "成交量", "市值", "估值",
  "收盘价", "涨跌幅", "净值", "增长率", "规模", "发行规模", "票面利率",
  "注册资本", "法定代表人", "成立日期", "备案日期", "评级", "主体评级",
  "罚款", "罚没", "处罚金额", "涉案金额", "不良率", "拨备覆盖率",
)
IMAGE_KIND_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
  ("qrcode", ("qrcode", "qr_code", "qr-code", "二维码", "erweima", "weixin-code")),
  ("chart", ("chart", "graph", "kline", "k-line", "candle", "趋势图", "走势图",
               "图表", "figure", "plot", "echart", "chart-img", "净值图", "pie")),
  ("logo", ("logo", "brand", "站点标志", "徽标")),
  ("ad", ("ad-", "/ad/", "advert", "banner", "广告", "guanggao", "sponsor")),
  ("avatar", ("avatar", "headpic", "user-icon", "头像", "touxiang")),
  ("icon", ("icon", "ico-", "symbol", "图标")),
  ("qrcode", ("erweima",)),
  ("photo", ("photo", "picture", "image", "img-", "照片", "配图", "news-pic")),
)
_IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|gif|webp|bmp|svg|avif|ico|tiff?)(?:[?#]|$)", re.I)
_LAZY_ATTRS = ("data-src", "data-original", "data-lazy-src", "data-lazy", "data-url",
               "data-img", "data-echo", "data-original-src", "data-ks-lazyload")
_NUMBER_RE = re.compile(
  r"(?<![\w])(?:[+-]?\d[\d,]*(?:\.\d+)?)\s*(?:%|％|亿元|亿|万元|万|元|亿美元|万元/股|"
    r"个百分点|bp|bps|倍|手|股|家|次)(?![\w])")
_CODE_RE = re.compile(r"(?<!\d)(?:sh|sz|bj)?[0-9]{6}(?!\d)", re.I)
_DATE_RE = re.compile(r"(?:20\d{2}[-/年.]\d{1,2}[-/月.]\d{1,2}|\d{1,2}月\d{1,2}日)")
_DROP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form"}
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3}
_MAX_TEXT = 12000
def _clean(text: str, limit: int = 300) -> str:
  return re.sub(r"\s+", " ", html_mod.unescape(text or "")).strip()[:limit]
def _abs(url: str, base: str) -> str:
  url = (url or "").strip()
  if not url:
    return ""
  if url.startswith("//"):
    scheme = urlparse(base).scheme or "https"
    return f"{scheme}:{url}"
  try:
    return urljoin(base, url)
  except ValueError:
    return url
def _host(url: str) -> str:
  try:
    return urlparse(url).netloc.lower()
  except ValueError:
    return ""
# ─── HTML 结构扫描 ─────────────────────────────────────────────
class _PageScanner(HTMLParser):
  "一次遍历同时收元信息、文本、标题层级、图片、链接、表格与 JSON-LD。"
  def __init__(self, base_url: str = ""):
    super().__init__(convert_charrefs=True)
    self.base_url = base_url
    self.meta: Dict[str, str] = {}
    self.meta_raw: Dict[str, str] = {}
    self.links: List[Dict[str, str]] = []
    self.headings: List[Dict[str, Any]] = []
    self.paragraphs: List[str] = []
    self.images: List[Dict[str, Any]] = []
    self.backgrounds: List[Dict[str, Any]] = []
    self.jsonld_raw: List[str] = []
    self.times: List[str] = []
    self.table_count = 0
    self.svg_count = 0
    self.canvas_count = 0
    self._text: List[str] = []
    self._stack: List[str] = []
    self._cur_tag = ""
    self._cur_attrs: Dict[str, str] = {}
    self._cur_parts: List[str] = []
    self._in_jsonld = False
    self._json_buf: List[str] = []
    self._in_figure = 0
    self._figure_caption: List[str] = []
    self._in_picture = False
    self._picture_sources: List[Dict[str, str]] = []
    self._a_stack: List[Dict[str, str]] = []
    self._style_buf: List[str] = []
    self._in_style = False
    self._base_href = ""
    self._title_buf: List[str] = []
    self._in_title = False
    # -- 小工具 -------------------------------------------------
  def _attrs(self, attrs) -> Dict[str, str]:
    return {str(k).lower(): (v if isinstance(v, str) else "") for k, v in attrs}
  def _depth(self) -> int:
    return len(self._stack)
    # -- 标签 ---------------------------------------------------
  def handle_starttag(self, tag, attrs):
    tag = tag.lower()
    a = self._attrs(attrs)
    self._stack.append(tag)
    self._cur_tag, self._cur_attrs = tag, a
    if tag == "base" and a.get("href"):
      self._base_href = _abs(a["href"], self.base_url)
    elif tag == "title":
      self._in_title = True
    elif tag == "meta":
      key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
      content = _clean(a.get("content") or "", 600)
      if key and content:
        self.meta_raw[key] = content
        field = META_FIELD_MAP.get(key)
        if field and (field not in self.meta or key.startswith("og:")):
          self.meta[field] = content
      if "viewport" in key:
        self.meta["viewport"] = content
      if key in ("charset",):
        self.meta["charset"] = _clean(a.get("charset") or "", 40)
    elif tag == "link":
      rel = (a.get("rel") or "").lower()
      href = _abs(a.get("href") or "", self._base_href or self.base_url)
      if not href:
        return
      if "canonical" in rel:
        self.meta["canonical_url"] = href
      elif "amphtml" in rel:
        self.meta["amp_url"] = href
      elif "alternate" in rel:
        self.links.append({"rel": "alternate", "href": href,
                                   "media": a.get("media", ""), "type": a.get("type", "")})
      elif "icon" in rel:
        self.images.append(self._image_record(href, raw=href, context="icon",
                                                      kind="icon"))
    elif tag == "a":
      self._a_stack.append({"href": a.get("href") or "", "text": ""})
    elif tag in _HEADING_TAGS:
      self._cur_parts = []
    elif tag == "p" or tag == "li":
      self._cur_parts = []
    elif tag == "time" and a.get("datetime"):
      self.times.append(_clean(a["datetime"], 80))
    elif tag == "table":
      self.table_count += 1
    elif tag == "svg":
      self.svg_count += 1
    elif tag == "canvas":
      self.canvas_count += 1
    elif tag == "figure":
      self._in_figure += 1
      self._figure_caption = []
    elif tag == "figcaption" and self._in_figure:
      self._cur_parts = []
    elif tag == "picture":
      self._in_picture = True
      self._picture_sources = []
    elif tag == "source" and self._in_picture:
      self._picture_sources.append({"srcset": a.get("srcset", ""),
                                          "media": a.get("media", ""),
                                          "type": a.get("type", "")})
    elif tag == "img":
      self._scan_img(a)
    elif tag in ("video", "audio") and a.get("poster"):
      raw = a["poster"]
      self.images.append(self._image_record(_abs(raw, self.base_url), raw=raw,
                                                  context="poster", alt=a.get("alt", ""),
                                                  kind="photo"))
    elif tag == "script" and "ld+json" in (a.get("type") or "").lower():
      self._in_jsonld = True
      self._json_buf = []
    elif tag == "style":
      self._in_style = True
      self._style_buf = []
    style = a.get("style") or ""
    if "url(" in style.lower() and tag not in ("img", "source"):
      for raw in re.findall(r"url\(\s*['\"]?([^)'\"]+)", style, re.I):
        self._scan_background(raw, "inline_style", tag)
  def handle_startendtag(self, tag, attrs):
    self.handle_starttag(tag, attrs)
    self.handle_endtag(tag)
  def handle_data(self, data):
    if self._in_jsonld:
      self._json_buf.append(data)
      return
    if self._in_style:
      self._style_buf.append(data)
    if self._in_title:
      self._title_buf.append(data)
    text = re.sub(r"\s+", " ", data or "")
    if not text.strip():
      return
    if self._cur_tag in _HEADING_TAGS or self._cur_tag in ("p", "li"):
      self._cur_parts.append(text)
    if self._cur_tag == "figcaption" and self._in_figure:
      self._figure_caption.append(text)
    if self._a_stack:
      self._a_stack[-1]["text"] += text
    if self._cur_tag not in _DROP_TAGS and len(" ".join(self._text)) < _MAX_TEXT:
      self._text.append(text)
  def handle_endtag(self, tag):
    tag = tag.lower()
    if tag == "title":
      self._in_title = False
    elif tag in _HEADING_TAGS:
      text = _clean("".join(self._cur_parts), 300)
      if text:
        self.headings.append({"level": _HEADING_TAGS[tag], "text": text})
      self._cur_parts = []
    elif tag in ("p", "li"):
      text = _clean("".join(self._cur_parts), 1000)
      if text and len(text) >= 12:
        self.paragraphs.append(text)
      self._cur_parts = []
    elif tag == "figcaption" and self._in_figure:
      self._cur_parts = []
    elif tag == "figure" and self._in_figure:
      caption = _clean(" ".join(self._figure_caption), 300)
      if caption:
        for item in reversed(self.images):
          if item.get("context") == "figure":
            item.setdefault("caption", "")
            if not item["caption"]:
              item["caption"] = caption
            break
      self._in_figure = max(0, self._in_figure - 1)
      self._figure_caption = []
    elif tag == "picture":
      self._in_picture = False
    elif tag == "a" and self._a_stack:
      a = self._a_stack.pop()
      href = _abs(a["href"], self._base_href or self.base_url)
      text = _clean(a["text"], 160)
      if href and text:
        self.links.append({"rel": "anchor", "href": href, "text": text})
    elif tag == "script" and self._in_jsonld:
      self.jsonld_raw.append("".join(self._json_buf))
      self._in_jsonld = False
      self._json_buf = []
    elif tag == "style" and self._in_style:
      for raw in re.findall(r"url\(\s*['\"]?([^)'\"]+)", "".join(self._style_buf), re.I):
        self._scan_background(raw, "stylesheet", "style")
      self._in_style = False
      self._style_buf = []
    if self._stack:
      if tag in self._stack:
        while self._stack and self._stack.pop() != tag:
          pass
    self._cur_tag = ""
    # -- 图片 ---------------------------------------------------
  def _image_record(self, url: str, raw: str = "", context: str = "img",
                      alt: str = "", kind: str = "") -> Dict[str, Any]:
    is_data = url.lower().startswith("data:")
    rec: Dict[str, Any] = {
      "url": url, "raw_url": raw or url, "context": context,
      "alt": _clean(alt, 300), "title": _clean(self._cur_attrs.get("title", ""), 200),
      "width": _to_px(self._cur_attrs.get("width")),
      "height": _to_px(self._cur_attrs.get("height")),
      "srcset": _parse_srcset(self._cur_attrs.get("srcset", ""),
                  self._base_href or self.base_url),
      "sizes": _clean(self._cur_attrs.get("sizes", ""), 200),
      "loading": (_clean(self._cur_attrs.get("loading", ""), 30).lower()
            or ("lazy" if any(self._cur_attrs.get(k) for k in _LAZY_ATTRS) else "")),
      "kind": kind or classify_image_kind(url, alt, self._cur_attrs),
      "is_data_uri": is_data,
      "is_lazy": bool(any(self._cur_attrs.get(k) for k in _LAZY_ATTRS)
              or self._cur_attrs.get("loading", "").lower() == "lazy"),
      "caption": "", "link": "", "format": "",
      "extension": _image_ext(url), "priority": 0,
    }
    if self._a_stack and self._a_stack[-1].get("href"):
      rec["link"] = _abs(self._a_stack[-1]["href"], self._base_href or self.base_url)
    if self._in_figure:
      rec["context"] = "figure"
    if self._in_picture:
      rec["context"] = "picture"
      rec["sources"] = [dict(s) for s in self._picture_sources]
    if is_data:
      rec["data_uri_bytes"] = _data_uri_size(url)
      rec["format"] = _data_uri_format(url) or rec["extension"]
    else:
      rec["format"] = rec["extension"] or guess_image_format(url)
    rec["priority"] = _image_priority(rec)
    return rec
  def _scan_img(self, a: Dict[str, str]):
    raw = a.get("src") or ""
    lazy = ""
    for k in _LAZY_ATTRS:
      if a.get(k):
        lazy = a[k]
        break
    chosen = raw or lazy
    if not chosen and a.get("srcset"):
      cand = _parse_srcset(a["srcset"], self._base_href or self.base_url)
      chosen = cand[0]["url"] if cand else ""
    if not chosen:
      return
    url = _abs(chosen, self._base_href or self.base_url) if not chosen.startswith("data:") else chosen
    rec = self._image_record(url, raw=chosen, context="img", alt=a.get("alt", ""))
    if lazy and lazy != raw:
      rec["lazy_url"] = _abs(lazy, self._base_href or self.base_url)
    self.images.append(rec)
  def _scan_background(self, raw: str, context: str, tag: str):
    raw = raw.strip()
    if not raw or raw.lower().startswith("data:image/svg"):
      return
    url = raw if raw.lower().startswith("data:") else _abs(raw, self._base_href or self.base_url)
    rec = self._image_record(url, raw=raw, context=context, kind="background")
    rec["tag"] = tag
    self.backgrounds.append(rec)
    self.images.append(rec)
def _to_px(value: Any) -> Optional[int]:
  m = re.match(r"\s*(\d+)", str(value or ""))
  return int(m.group(1)) if m else None
def _image_ext(url: str) -> str:
  if url.lower().startswith("data:"):
    return ""
  m = _IMAGE_EXT_RE.search(urlparse(url).path + ("?" + urlparse(url).query if urlparse(url).query else ""))
  if not m:
    m = _IMAGE_EXT_RE.search(url)
  ext = (m.group(1).lower() if m else "")
  return {"jpg": "jpeg", "jpeg": "jpeg", "tif": "tiff"}.get(ext, ext)
def guess_image_format(url: str) -> str:
  "从 URL 猜格式；猜不到返回 ``unknown``（不把猜的值当事实）。"
  return "unknown"
def _parse_srcset(value: str, base: str) -> List[Dict[str, Any]]:
  out: List[Dict[str, Any]] = []
  for part in (value or "").split(","):
    part = part.strip()
    if not part:
      continue
    bits = part.split()
    url = bits[0]
    descriptor = bits[1] if len(bits) > 1 else ""
    out.append({"url": url if url.lower().startswith("data:") else _abs(url, base),
          "descriptor": descriptor})
    if len(out) >= 12:
      break
  return out
def _data_uri_format(url: str) -> str:
  m = re.match(r"data:image/([\w+-]+);", url or "", re.I)
  return (m.group(1).lower().replace("jpeg", "jpeg") if m else "")
def _data_uri_size(url: str) -> int:
  m = re.match(r"data:[^,]*,([A-Za-z0-9+/=._-]+)$", url or "", re.S)
  if not m or ";base64" not in (url or "").lower():
    return 0
  try:
    return len(base64.b64decode(m.group(1), validate=False))
  except (ValueError, TypeError):
    return 0
def classify_image_kind(url: str = "", alt: str = "", attrs: Optional[Dict[str, str]] = None) -> str:
  "按 URL / alt / class / id 词表判图片类型；判不出一律 ``unknown``，不硬猜。"
  a = attrs or {}
  blob = " ".join(str(x or "") for x in
          (url, alt, a.get("class", ""), a.get("id", ""), a.get("title", ""))).lower()
  for kind, words in IMAGE_KIND_RULES:
    if any(w in blob for w in words):
      return kind
  return "unknown"
def _image_priority(rec: Dict[str, Any]) -> int:
  "给\"哪张是主图\"打分：OG/首屏/图表/有 alt 且非懒加载的更靠前。"
  score = 0
  if rec.get("kind") == "chart":
    score += 40
  if rec.get("kind") in ("logo", "icon", "ad", "qrcode"):
    score -= 35
  if rec.get("alt"):
    score += 10
  if rec.get("caption"):
    score += 20
  if rec.get("context") == "figure":
    score += 15
  if rec.get("width") and rec["width"] >= 400:
    score += 15
  if rec.get("height") and rec["height"] >= 300:
    score += 10
  if rec.get("is_lazy"):
    score -= 10
  if rec.get("context") in ("inline_style", "stylesheet", "icon"):
    score -= 20
  if rec.get("is_data_uri"):
    score -= 5
  return score
# ─── 图片二进制格式 / 尺寸嗅探 ─────────────────────────────────
def sniff_image_meta(data: bytes) -> Dict[str, Any]:
  "只读字节头拿图片真实格式与固有尺寸（不解码像素、不需要 Pillow）。"
  out: Dict[str, Any] = {"bytes": len(data or b""),
                           "sha256": hashlib.sha256(data or b"").hexdigest(),
                           "format": "unknown", "intrinsic_width": None,
                           "intrinsic_height": None}
  b = data or b""
  if len(b) < 8:
    return out
  if b.startswith(b"\x89PNG\r\n\x1a\n") and len(b) >= 24:
    out["format"] = "png"
    out["intrinsic_width"], out["intrinsic_height"] = struct.unpack(">II", b[16:24])
  elif b.startswith(b"GIF87a") or b.startswith(b"GIF89a"):
    out["format"] = "gif"
    if len(b) >= 10:
      out["intrinsic_width"], out["intrinsic_height"] = struct.unpack("<HH", b[6:10])
  elif b.startswith(b"\xff\xd8\xff"):
    out["format"] = "jpeg"
    i, n = 2, len(b)
    while i + 9 < n:
      if b[i] != 0xFF:
        i += 1
        continue
      marker = b[i + 1]
      if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
        i += 2
        continue
      seglen = struct.unpack(">H", b[i + 2:i + 4])[0]
      if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
        out["intrinsic_height"], out["intrinsic_width"] = struct.unpack(">HH", b[i + 5:i + 9])
        break
      i += 2 + seglen if seglen else i + 2
  elif b.startswith(b"RIFF") and b[8:12] == b"WEBP":
    out["format"] = "webp"
    chunk = b[12:16]
    if chunk == b"VP8X" and len(b) >= 30:
      out["intrinsic_width"] = int.from_bytes(b[24:27], "little") + 1
      out["intrinsic_height"] = int.from_bytes(b[27:30], "little") + 1
    elif chunk == b"VP8L" and len(b) >= 25:
      bits = int.from_bytes(b[21:25], "little")
      out["intrinsic_width"] = (bits & 0x3FFF) + 1
      out["intrinsic_height"] = ((bits >> 14) & 0x3FFF) + 1
    elif chunk == b"VP8 " and len(b) >= 30 and b[23:26] == b"\x9d\x01\x2a":
      out["intrinsic_width"] = int.from_bytes(b[26:28], "little") & 0x3FFF
      out["intrinsic_height"] = int.from_bytes(b[28:30], "little") & 0x3FFF
  elif b.startswith(b"BM") and len(b) >= 26:
    out["format"] = "bmp"
    w, h = struct.unpack("<ii", b[18:26])
    out["intrinsic_width"], out["intrinsic_height"] = abs(w), abs(h)
  elif b[:5].lower() in (b"<svg ", b"<?xml") or b.lstrip()[:4] == b"<svg":
    out["format"] = "svg"
    head = b[:2048].decode("utf-8", "replace")
    m = re.search(r'viewBox=["\']\s*[\d.]+\s+[\d.]+\s+([\d.]+)\s+([\d.]+)', head)
    if m:
      out["intrinsic_width"], out["intrinsic_height"] = int(float(m.group(1))), int(float(m.group(2)))
  return out
# ─── 核心关键信息 ──────────────────────────────────────────────
def _parse_jsonld(raw_blocks: List[str]) -> List[Dict[str, Any]]:
  out: List[Dict[str, Any]] = []
  for raw in raw_blocks:
    try:
      obj = json.loads(raw)
    except (ValueError, TypeError):
      continue
    for node in (obj if isinstance(obj, list) else [obj]):
      if isinstance(node, dict):
        out.append(node)
      if isinstance(node, dict) and isinstance(node.get("@graph"), list):
        out.extend(x for x in node["@graph"] if isinstance(x, dict))
  return out[:20]
def _jsonld_field(nodes: List[Dict[str, Any]], *keys: str) -> str:
  for node in nodes:
    for k in keys:
      v = node.get(k)
      if isinstance(v, str) and v.strip():
        return _clean(v, 300)
      if isinstance(v, dict):
        for sk in ("name", "url", "@id"):
          if isinstance(v.get(sk), str) and v[sk].strip():
            return _clean(v[sk], 300)
      if isinstance(v, list) and v and isinstance(v[0], str):
        return _clean(v[0], 300)
  return ""
def _summary(paragraphs: List[str], description: str, max_len: int = 320) -> str:
  if description:
    return _clean(description, max_len)
  for p in paragraphs:
    if len(p) >= 40 and (_NUMBER_RE.search(p) or len(p) >= 80):
      return _clean(p, max_len)
  return _clean(" ".join(paragraphs[:2]), max_len)
def _key_facts(kv: Dict[str, str], numbers: List[Dict[str, Any]],
               meta: Dict[str, str], headings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
  facts: List[Dict[str, Any]] = []
  for label, value in (kv or {}).items():
    if not value or len(label) > 40:
      continue
    is_fin = any(w in label.lower() for w in FIN_FACT_LABELS)
    if is_fin or _NUMBER_RE.search(value) or len(value) <= 30:
      facts.append({"label": label, "value": _clean(value, 200),
                          "confidence": 0.9 if is_fin else 0.6,
                          "source": "kv_block", "kind": "financial" if is_fin else "attribute"})
  for field, label in (("author", "作者"), ("publish_time", "发布时间"),
                         ("site_name", "站点"), ("modified_time", "更新时间")):
    if meta.get(field):
      facts.append({"label": label, "value": meta[field], "confidence": 0.85,
                          "source": "meta", "kind": "metadata"})
  for n in numbers[:12]:
    ctx = n.get("context") or ""
    if not ctx:
      continue
    facts.append({"label": _clean(ctx, 40), "value": n.get("value", ""),
                      "confidence": 0.55, "source": "text_number", "kind": "numeric"})
  seen, out = set(), []
  for f in facts:
    key = (f["label"], f["value"])
    if key in seen or not f["value"]:
      continue
    seen.add(key)
    out.append(f)
  out.sort(key=lambda x: -x["confidence"])
  return out[:40]
def extract_core_info(html: str, url: str = "", max_facts: int = 40) -> Dict[str, Any]:
  "抽取\"这页到底在讲什么\"：元信息 / 正文 / 关键事实 / 实体 / 结构信号。"
  scanner = _PageScanner(url)
  try:
    scanner.feed(html or "")
    scanner.close()
  except Exception:
    pass
  s = scanner
  jsonld = _parse_jsonld(s.jsonld_raw)
  meta = dict(s.meta)
  if not meta.get("title") and s._title_buf:
    meta["title"] = _clean(" ".join(s._title_buf), 300)
  for field, keys in (("title", ("headline", "name")),
            ("author", ("author", "creator")),
            ("publish_time", ("datePublished", "dateCreated", "uploadDate")),
            ("modified_time", ("dateModified",)),
            ("description", ("description", "abstract")),
            ("site_name", ("publisher", "sourceOrganization"))):
    if not meta.get(field):
      val = _jsonld_field(jsonld, *keys)
      if val:
        meta[field] = val
  if not meta.get("publish_time") and s.times:
    meta["publish_time"] = s.times[0]
  if not meta.get("canonical_url"):
    meta["canonical_url"] = url
  if not meta.get("language"):
    meta["language"] = ""
  text = _clean(" ".join(s._text), _MAX_TEXT)
  main_text = _clean(" ".join(s.paragraphs), 6000)
  numbers = [{"value": m.group(0), "context": _clean(text[max(0, m.start() - 22):m.start()], 40)}
               for m in list(_NUMBER_RE.finditer(main_text or text))[:100]]
  kv: Dict[str, str] = {}
  tables: List[Dict[str, Any]] = []
  try:
    import web_recognizer as wr
    kv = wr.extract_kv_blocks(html or "")
    tables = wr.extract_tables(html or "", max_tables=5)
  except Exception:
    pass
  facts = _key_facts(kv, numbers, meta, s.headings)
  breadcrumb = [x["text"] for x in s.links
                  if x.get("rel") == "anchor" and "crumb" in x.get("href", "").lower()][:10]
  core = {
    "title": meta.get("title", ""),
    "site_name": meta.get("site_name", "") or _host(url),
    "description": meta.get("description", ""),
    "keywords": [x.strip() for x in re.split(r"[,，;；]", meta.get("keywords", "")) if x.strip()][:20],
    "author": meta.get("author", ""),
    "publish_time": meta.get("publish_time", ""),
    "modified_time": meta.get("modified_time", ""),
    "canonical_url": meta.get("canonical_url", ""),
    "amp_url": meta.get("amp_url", ""),
    "language": meta.get("language", ""),
    "content_type": meta.get("content_type", ""),
    "viewport": meta.get("viewport", ""),
    "summary": _summary(s.paragraphs, meta.get("description", "")),
    "main_text": main_text,
    "text": text,
    "headings": s.headings[:30],
    "breadcrumb": breadcrumb,
    "meta": meta,
    "meta_raw": dict(list(s.meta_raw.items())[:60]),
    "jsonld": jsonld[:10],
    "jsonld_types": [str(x.get("@type", "")) for x in jsonld[:10] if x.get("@type")],
    "key_facts": facts[:max_facts],
    "entities": {
      "stock_codes": sorted(set(_CODE_RE.findall(text)))[:30],
      "amounts": [n["value"] for n in numbers if re.search(r"元|亿|万", n["value"])][:30],
      "percentages": [n["value"] for n in numbers if "%" in n["value"] or "％" in n["value"]][:30],
      "dates": sorted(set(_DATE_RE.findall(text)))[:30],
    },
    "numbers": numbers[:60],
    "kv": dict(list(kv.items())[:100]),
    "tables": tables,
    "table_count": s.table_count,
    "links": [x for x in s.links if x.get("rel") == "anchor"][:60],
    "link_count": sum(1 for x in s.links if x.get("rel") == "anchor"),
    "alternate_links": [x for x in s.links if x.get("rel") == "alternate"][:10],
    "svg_count": s.svg_count,
    "canvas_count": s.canvas_count,
  }
  core["completeness"] = _completeness(core)
  core["missing_fields"] = [k for k, v in core["completeness"].items() if not v]
  return core
def _completeness(core: Dict[str, Any]) -> Dict[str, bool]:
  keys = ("title", "author", "publish_time", "description", "canonical_url",
      "main_text", "key_facts")
  return {k: bool(core.get(k)) for k in keys}
# ─── 图片信息 ──────────────────────────────────────────────────
def extract_image_info(html: str, url: str = "", limit: int = 200) -> Dict[str, Any]:
  "抽取页面全部图像信息（含 srcset / 懒加载 / CSS 背景 / data URI / SVG / Canvas）。"
  scanner = _PageScanner(url)
  try:
    scanner.feed(html or "")
    scanner.close()
  except Exception:
    pass
  s = scanner
  images = s.images[:max(1, min(limit, 500))]
  seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
  for img in images:
    key = (img["url"], img.get("alt", ""))
    if key not in seen or img["priority"] > seen[key]["priority"]:
      seen[key] = img
  deduped = sorted(seen.values(), key=lambda x: -x["priority"])[:max(1, min(limit, 500))]
  for i, img in enumerate(deduped, 1):
    img["index"] = i
    img["same_domain"] = _host(img["url"]) == _host(url) if url and not img.get("is_data_uri") else False
  kinds: Dict[str, int] = {}
  formats: Dict[str, int] = {}
  contexts: Dict[str, int] = {}
  for img in deduped:
    kinds[img["kind"]] = kinds.get(img["kind"], 0) + 1
    formats[img.get("format") or "unknown"] = formats.get(img.get("format") or "unknown", 0) + 1
    contexts[img["context"]] = contexts.get(img["context"], 0) + 1
  og = s.meta.get("og_image", "")
  hero = next((x for x in deduped if og and x["url"] == _abs(og, url)), None)
  if hero is None:
    hero = deduped[0] if deduped else None
  warnings: List[str] = []
  if not deduped:
    warnings.append("页面未发现任何图片资源（可能是纯文本页或 JS 动态注入）")
  missing_alt = [x["index"] for x in deduped
                   if not x.get("alt") and x.get("context") == "img"]
  if missing_alt:
    warnings.append(f"{len(missing_alt)} 张 <img> 缺 alt，无法据此判定图片语义")
  if s.svg_count or s.canvas_count:
    warnings.append(f"内联 SVG {s.svg_count} 个 / Canvas {s.canvas_count} 个："
                        "图表内容不在图片清单里，需要浏览器渲染才能取到")
  return {
    "url": url, "images": deduped,
    "count": len(deduped),
    "before_dedupe": len(images),
    "hero_image": hero or {},
    "open_graph_image": _abs(og, url) if og else "",
    "stats": {
      "by_kind": kinds, "by_format": formats, "by_context": contexts,
      "lazy": sum(1 for x in deduped if x.get("is_lazy")),
      "srcset": sum(1 for x in deduped if x.get("srcset")),
      "sources": sum(len(x.get("sources") or []) for x in deduped),
      "data_uri": sum(1 for x in deduped if x.get("is_data_uri")),
      "css_background": sum(1 for x in deduped if x.get("context") in ("inline_style", "stylesheet")),
      "missing_alt": len(missing_alt),
      "inline_svg": s.svg_count, "canvas": s.canvas_count,
      "captioned": sum(1 for x in deduped if x.get("caption")),
      "linked": sum(1 for x in deduped if x.get("link")),
    },
    "warnings": warnings,
  }
def extract_page_intelligence(html: str, url: str = "", include_core: bool = True,
                              include_images: bool = True,
                              image_limit: int = 200) -> Dict[str, Any]:
  "一次拿齐核心关键信息 + 图片信息（两遍扫描，互不干扰，均可单独关闭）。"
  out: Dict[str, Any] = {"url": url, "version": VERSION, "ok": True,
                           "html_chars": len(html or "")}
  if include_core:
    core = extract_core_info(html, url)
    out["core"] = core
    out["page_type"] = _page_type(core, html)
  if include_images:
    out["images"] = extract_image_info(html, url, limit=image_limit)
  out["quality"] = _intelligence_quality(out)
  return out
def _page_type(core: Dict[str, Any], html: str) -> str:
  if core.get("table_count", 0) >= 2 or len(core.get("tables") or []) >= 2:
    return "data"
  if core.get("jsonld_types") and any("Article" in t or "News" in t for t in core["jsonld_types"]):
    return "article"
  if core.get("link_count", 0) > 25 and len(core.get("main_text") or "") < 400:
    return "list"
  if core.get("main_text") and len(core["main_text"]) > 300:
    return "article"
  return "home"
def _intelligence_quality(info: Dict[str, Any]) -> Dict[str, Any]:
  "给抽取结果自己打分，避免\"抽到一堆空字段还说成功\"。"
  core = info.get("core") or {}
  imgs = info.get("images") or {}
  filled = sum(1 for v in (core.get("completeness") or {}).values() if v)
  total = max(1, len(core.get("completeness") or {}))
  score = round(100 * (0.6 * filled / total
                         + 0.2 * min(1, len(core.get("key_facts") or []) / 8)
                         + 0.2 * min(1, imgs.get("count", 0) / 5)), 1)
  grade = "A" if score >= 80 else "B" if score >= 60 else "C" if score >= 40 else "D"
  return {"score": score, "grade": grade, "core_fill_rate": round(filled / total, 3),
      "core_fields": total, "image_count": imgs.get("count", 0),
      "caveats": (["核心字段填充率低，别把摘要当全文结论"] if filled / total < 0.5 else [])
                       + (imgs.get("warnings") or [])[:2]}
# ─── 图片资产下载 ──────────────────────────────────────────────
def _safe_image_name(img: Dict[str, Any], index: int) -> str:
  ext = img.get("format") or "img"
  if ext in ("jpeg", "png", "gif", "webp", "bmp", "svg", "avif", "ico"):
    suffix = "." + ("jpg" if ext == "jpeg" else ext)
  else:
    suffix = ".bin"
  stem = re.sub(r"[^A-Za-z0-9_-]", "_", Path(urlparse(img.get("url") or "").path).stem)[:40]
  return f"{index:03d}_{stem or 'image'}{suffix}"
def _default_fetcher(url: str, timeout: int = 20) -> Optional[bytes]:
  try:
    import http_utils
    resp = http_utils.http_get(url, timeout=timeout, use_cache=False, retries=2)
    return resp.content if resp is not None else None
  except Exception:
    return None
def download_image_assets(html: str, url: str = "", save_dir: str = "",
                          max_images: int = 30, min_bytes: int = 64,
                          fetcher: Optional[Callable[[str], Optional[bytes]]] = None,
                          write_files: bool = True,
                          kinds: str = "") -> Dict[str, Any]:
  "把图片清单真正下载下来，逐文件给 sha256 / 字节数 / 固有尺寸 / 格式。"
  inventory = extract_image_info(html, url, limit=max_images * 3)
  picked = [x for x in inventory["images"] if not x.get("is_data_uri")]
  if kinds:
    allow = {k.strip().lower() for k in re.split(r"[,，\s]+", kinds) if k.strip()}
    picked = [x for x in picked if x.get("kind") in allow]
  picked = picked[:max(1, min(max_images, 200))]
  dest = Path(save_dir) if save_dir else Path(__file__).resolve().parent.parent / "data" / "downloads" / "images"
  if write_files:
    dest.mkdir(parents=True, exist_ok=True)
  getter = fetcher or _default_fetcher
  files: List[Dict[str, Any]] = []
  failed: List[Dict[str, Any]] = []
  seen_hash: set = set()
  for img in picked:
    try:
      data = getter(img["url"])
    except Exception as exc:
      data = None
      reason = f"{type(exc).__name__}: {exc}"
    else:
      reason = ""
    if data is None:
      failed.append({"url": img["url"], "reason": reason or "fetcher 返回 None"})
      continue
    meta = sniff_image_meta(data)
    if len(data) < min_bytes:
      failed.append({"url": img["url"], "reason": f"E_TOO_SMALL: {len(data)} < {min_bytes} bytes"})
      continue
    if meta["format"] == "unknown" and (img.get("width") or 0) == 0:
      failed.append({"url": img["url"], "reason": "E_NOT_IMAGE: 无法识别图片格式"})
      continue
    row = {"url": img["url"], "kind": img["kind"], "alt": img.get("alt", ""),
               "name": _safe_image_name(img, len(files) + 1),
               "bytes": meta["bytes"], "sha256": meta["sha256"],
               "format": meta["format"], "intrinsic_width": meta["intrinsic_width"],
               "intrinsic_height": meta["intrinsic_height"],
               "declared_width": img.get("width"), "declared_height": img.get("height"),
               "dimension_mismatch": bool(
                   img.get("width") and meta["intrinsic_width"]
                   and abs(img["width"] - meta["intrinsic_width"]) > 2),
               "duplicate_of": "", "path": ""}
    if row["sha256"] in seen_hash:
      row["duplicate_of"] = next((f["name"] for f in files
                    if f["sha256"] == row["sha256"]), "")
    seen_hash.add(row["sha256"])
    if write_files and not row["duplicate_of"]:
      try:
        (dest / row["name"]).write_bytes(data)
        row["path"] = str(dest / row["name"])
      except OSError as exc:
        failed.append({"url": img["url"], "reason": f"E_WRITE: {exc}"})
        continue
    files.append(row)
  manifest = {"schema_version": "1.0", "source_url": url,
        "count": len(files), "failed": failed,
        "files": [{k: v for k, v in f.items() if k != "path"} for f in files]}
  if write_files:
    try:
      (dest / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
      pass
  return {"ok": bool(files), "save_dir": str(dest), "files": files, "failed": failed,
      "manifest": manifest,
      "stats": {"found": inventory["count"], "attempted": len(picked),
                      "ok": len(files), "failed": len(failed),
                      "duplicates": sum(1 for f in files if f["duplicate_of"]),
                      "bytes": sum(f["bytes"] for f in files),
                      "by_format": _count_by(files, "format"),
                      "by_kind": _count_by(files, "kind")}}
def _count_by(rows: List[Dict[str, Any]], key: str) -> Dict[str, int]:
  out: Dict[str, int] = {}
  for r in rows:
    out[r.get(key) or "unknown"] = out.get(r.get(key) or "unknown", 0) + 1
  return out
# ─── 渲染与自检 ────────────────────────────────────────────────
def render_intelligence_markdown(info: Dict[str, Any], max_images: int = 12) -> str:
  core = info.get("core") or {}
  imgs = info.get("images") or {}
  q = info.get("quality") or {}
  L = [f"# 页面情报 · {core.get('title') or info.get('url') or '(无标题)'}", "",
         f"- URL：{info.get('url', '')}",
         f"- 页面类型：{info.get('page_type', 'unknown')}；抽取质量：{q.get('score', 0)}（{q.get('grade', 'D')}）",
         f"- 站点：{core.get('site_name', '')}；作者：{core.get('author') or '未标注'}；"
         f"发布时间：{core.get('publish_time') or '未标注'}", "",
         "## 摘要", core.get("summary") or "（未取到摘要）", "", "## 核心关键事实"]
  for f in (core.get("key_facts") or [])[:15]:
    L.append(f"- {f['label']}：{f['value']}（{f['kind']}，置信 {f['confidence']}）")
  if not core.get("key_facts"):
    L.append("- （未发现可确认的关键事实）")
  L += ["", "## 结构化信号",
          f"- 表格 {core.get('table_count', 0)} 个；链接 {core.get('link_count', 0)} 条；"
          f"JSON-LD {len(core.get('jsonld') or [])} 个；内联 SVG {core.get('svg_count', 0)} 个",
          f"- 实体：股票代码 {len(core.get('entities', {}).get('stock_codes') or [])} 个 / "
          f"金额 {len(core.get('entities', {}).get('amounts') or [])} 个 / "
          f"百分比 {len(core.get('entities', {}).get('percentages') or [])} 个", "",
          "## 图片信息",
          f"- 共 {imgs.get('count', 0)} 张（去重前 {imgs.get('before_dedupe', 0)}）；"
          f"主图：{(imgs.get('hero_image') or {}).get('url', '无')}"]
  st = imgs.get("stats") or {}
  if st.get("by_kind"):
    L.append("- 类型分布：" + "、".join(f"{k} {v}" for k, v in st["by_kind"].items()))
  L.append(f"- 懒加载 {st.get('lazy', 0)} / srcset {st.get('srcset', 0)} / "
             f"data URI {st.get('data_uri', 0)} / CSS 背景 {st.get('css_background', 0)} / "
             f"缺 alt {st.get('missing_alt', 0)}")
  for img in (imgs.get("images") or [])[:max_images]:
    dims = (f"{img.get('intrinsic_width') or img.get('width') or '?'}×"
                f"{img.get('intrinsic_height') or img.get('height') or '?'}")
    L.append(f"- [{img.get('index')}] {img.get('kind')} / {img.get('format')} / {dims} "
                 f"— {img.get('alt') or '(无 alt)'} — {img.get('url', '')[:160]}")
  for w in (imgs.get("warnings") or []) + (q.get("caveats") or []):
    L.append(f"- ⚠️ {w}")
  return "\n".join(L)
def self_check() -> Dict[str, Any]:
  "离线自检：内置 HTML 覆盖核心信息、srcset、懒加载、背景图、data URI。"
  sample = """<html><head><title>某某银行 2026 半年报</title>
<meta property="og:title" content="某某银行 2026 半年报"><meta name="author" content="研究部">
<meta property="article:published_time" content="2026-08-28"><meta property="og:image" content="/hero.png">
<link rel="canonical" href="https://e.example.com/report/1.html"><link rel="amphtml" href="/amp/1.html">
<style>.b{background-image:url('/bg.png')}</style>
<script type="application/ld+json">{"@type":"NewsArticle","headline":"半年报发布"}</script>
</head><body><h1>某某银行 2026 半年报</h1>
<p>营业收入 1200 亿元，同比增长 12.5%，净利润 380 亿元。股票代码 600519。</p>
<figure><img src="/chart.png" alt="营收趋势图" width="800" height="400"
 srcset="/chart.png 1x, /chart@2x.png 2x"><figcaption>近三年营收趋势</figcaption></figure>
<img data-src="/lazy.png" alt="二维码" class="qrcode" loading="lazy">
<picture><source srcset="/m.webp" media="(max-width: 640px)"><img src="/p.png" alt="配图"></picture>
<div style="background-image:url('/inline.jpg')"></div>
<img src="data:image/png;base64,iVBORw0KGgo=" alt="点">
<table><tr><td>净利润</td><td>380 亿元</td></tr></table><svg></svg><canvas></canvas>
</body></html>"""
  info = extract_page_intelligence(sample, "https://e.example.com/report/1.html")
  core, imgs = info["core"], info["images"]
  png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
           + struct.pack(">II", 640, 480) + b"\x00" * 96)
  sniff = sniff_image_meta(png)
  dl = download_image_assets(sample, "https://e.example.com/report/1.html",
                               fetcher=lambda u: png if u.endswith((".png", ".webp", ".jpg")) else None,
                               write_files=False)
  checks = {
    "title": "半年报" in core["title"],
    "author_and_time": bool(core["author"] and core["publish_time"]),
    "key_facts": len(core["key_facts"]) >= 3,
    "jsonld": any("NewsArticle" in t for t in core["jsonld_types"]),
    "images": imgs["count"] >= 5,
    "srcset": imgs["stats"]["srcset"] >= 1,
    "lazy": imgs["stats"]["lazy"] >= 1,
    "background": imgs["stats"]["css_background"] >= 1,
    "data_uri": imgs["stats"]["data_uri"] >= 1,
    "chart_kind": "chart" in imgs["stats"]["by_kind"],
    "png_sniff": sniff["format"] == "png" and sniff["intrinsic_width"] == 640,
    "download_sha": all(len(f["sha256"]) == 64 for f in dl["files"]) and bool(dl["files"]),
    "markdown": "核心关键事实" in render_intelligence_markdown(info),
  }
  return {"ok": all(checks.values()), "checks": checks,
      "image_count": imgs["count"], "fact_count": len(core["key_facts"]),
      "downloaded": dl["stats"]["ok"], "version": VERSION}
if __name__ == "__main__":
  print(json.dumps(self_check(), ensure_ascii=False, indent=2))
