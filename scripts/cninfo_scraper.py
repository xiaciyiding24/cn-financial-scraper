# -*- coding: utf-8 -*-
"巨潮资讯网（cninfo.com.cn）公告爬虫 v1.0"
from __future__ import annotations
import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
try:
  from .http_utils import http_post, http_get, download_file
except ImportError:
  from http_utils import http_post, http_get, download_file
log = logging.getLogger(__name__)
# ── 常量 ──────────────────────────────────────────────────────────────────────
CNINFO_BASE = "http://www.cninfo.com.cn"
CNINFO_ANNOUNCEMENT_API = f"{CNINFO_BASE}/new/hisAnnouncement/query"
CNINFO_DOWNLOAD_API = f"{CNINFO_BASE}/new/announcement/download"
DEFAULT_HEADERS = {
  "User-Agent": (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
  ),
  "X-Requested-With": "XMLHttpRequest",
  "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
  "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
  "Origin": "http://www.cninfo.com.cn",
}
MARKET_CODE = {
  "主板": "p",
  "创业板": "gem",
  "科创板": "kcb",
  "北交所": "bj",
}
ANNOUNCEMENT_CATEGORIES = {
  "category_ndbg_szsh": "年报",
  "category_bndbg_szsh": "半年报",
  "category_yjdbg_szsh": "一季度报告",
  "category_sjdbg_szsh": "三季度报告",
  "category_rcjy_szsh": "日常经营",
  "category_zcjy_szsh": "资产交易",
  "category_gqbd_szsh": "股权变动",
  "category_gdqz_szsh": "股东减持",
  "category_gdzc_szsh": "股东增持",
  "category_hg_szsh": "回购",
  "category_dshgg_szsh": "董事会公告",
  "category_jshgg_szsh": "监事会公告",
  "category_gddh_szsh": "股东大会",
}
SKILL_DATA_DIR = Path(__file__).parent.parent / "data"
DEFAULT_DOWNLOAD_DIR = SKILL_DATA_DIR / "cninfo_pdfs"
# ── 辅助函数 ──────────────────────────────────────────────────────────────────
def _validate_date(date_str: str) -> bool:
  "验证日期格式是否为 yyyy-MM-dd"
  if not date_str:
    return True
  try:
    datetime.strptime(date_str, "%Y-%m-%d")
    return True
  except ValueError:
    return False
def _safe_get(resp_dict: Dict, *keys: str, default=""):
  "安全获取嵌套字典值，任一键不存在返回 default"
  for key in keys:
    if isinstance(resp_dict, dict):
      resp_dict = resp_dict.get(key, {})
    else:
      return default
  return resp_dict if resp_dict != {} else default
def _format_announcement(raw: Dict) -> Dict:
  "将巨潮资讯原始公告条目转换为统一字典格式"
  return {
    "announcementId": raw.get("announcementId", ""),
    "secCode": raw.get("secCode", ""),
    "secName": raw.get("secName", ""),
    "title": raw.get("announcementTitle", ""),
    "publishDate": _format_timestamp(raw.get("announcementTime", 0)),
    "announcementType": raw.get("adjunctType", ""),
    "adjunctUrl": raw.get("adjunctUrl", ""),
    "adjunctSize": raw.get("adjunctSize", 0),
    "batchNum": raw.get("batchNum", ""),
    "storageTime": raw.get("storageTime", ""),
  }
def _format_timestamp(ts_millis: int) -> str:
  "将巨潮资讯的时间戳（毫秒）转换为 yyyy-MM-dd 字符串"
  if not ts_millis:
    return ""
  try:
    return datetime.fromtimestamp(ts_millis / 1000).strftime("%Y-%m-%d")
  except (ValueError, OSError):
    return ""
# ── 主类 ──────────────────────────────────────────────────────────────────────
class CninfoScraper:
  "巨潮资讯网公告爬虫"
  def __init__(self, timeout: int = 30):
    "初始化爬虫"
    self._timeout = timeout
    self._download_dir = DEFAULT_DOWNLOAD_DIR
    self._download_dir.mkdir(parents=True, exist_ok=True)
    # ── 公开 API ──────────────────────────────────────────────────────────────
  def search_announcements(
    self,
    keyword: str = "",
    stock_code: str = "",
    start_date: str = "",
    end_date: str = "",
    page: int = 1,
    page_size: int = 30,
    market: str = "szse",
  ) -> Dict:
    "按条件搜索公告"
    if not any([keyword, stock_code, start_date, end_date]):
      log.warning("巨潮资讯搜索：未提供任何查询条件")
      return {"total": 0, "page": 1, "pageSize": page_size, "hasMore": False, "announcements": []}
    if start_date and not _validate_date(start_date):
      log.warning(f"巨潮资讯搜索：起始日期格式错误 {start_date}，期望 yyyy-MM-dd")
      return {"total": 0, "page": 1, "pageSize": page_size, "hasMore": False, "announcements": []}
    if end_date and not _validate_date(end_date):
      log.warning(f"巨潮资讯搜索：截止日期格式错误 {end_date}，期望 yyyy-MM-dd")
      return {"total": 0, "page": 1, "pageSize": page_size, "hasMore": False, "announcements": []}
    page_size = max(1, min(page_size, 30))
    page = max(1, page)
    se_date = ""
    if start_date and end_date:
      se_date = f"{start_date}~{end_date}"
    elif start_date:
      se_date = f"{start_date}~"
    elif end_date:
      se_date = f"~{end_date}"
    stock_code = stock_code.strip().replace(".SH", "").replace(".SZ", "").replace(" ", "") if stock_code else ""
    column_map = {
      "szse": "szse",
      "sse": "sse",
      "bjse": "bjse",
      "a": "sse",
    }
    column = column_map.get(str(market).lower(), "szse")
    stock_param = ""
    if stock_code:
      zcode = stock_code.zfill(6)
      org_prefix = {"szse": "gssz", "sse": "gssh", "bjse": "gsbj"}.get(column)
      if org_prefix and len(stock_code) == 6 and stock_code.isdigit():
        stock_param = f"{stock_code},orgId,{org_prefix}{zcode}"
      else:
        stock_param = stock_code
    form_data = {
      "pageNum": page,
      "pageSize": page_size,
      "column": column,
      "tabName": "fulltext",
      "plate": "",
      "stock": stock_param,
      "searchkey": keyword,
      "secid": "",
      "category": "",
      "trade": "",
      "seDate": se_date,
    }
    try:
      encoded_data = "&".join(
        f"{k}={_url_encode(v)}" for k, v in form_data.items()
      )
      resp = http_post(
        CNINFO_ANNOUNCEMENT_API,
        data=encoded_data.encode("utf-8"),
        headers=DEFAULT_HEADERS,
        timeout=self._timeout,
      )
      if resp is None:
        log.warning("巨潮资讯搜索请求失败：无响应")
        return {"total": 0, "page": page, "pageSize": page_size, "hasMore": False, "announcements": []}
      raw_text = resp.text.strip() if hasattr(resp, "text") else ""
      if not raw_text:
        raw_bytes = resp if isinstance(resp, bytes) else resp.content if hasattr(resp, "content") else b""
        if isinstance(raw_bytes, bytes):
          raw_text = raw_bytes.decode("utf-8", errors="ignore")
      data = _parse_cninfo_response(raw_text)
      total = data.get("totalRecordNum", 0)
      announcements_raw = data.get("announcements") or []
      if isinstance(total, str):
        try:
          total = int(total)
        except (ValueError, TypeError):
          total = 0
      has_more = bool(total > page * page_size)
      items = [_format_announcement(item) for item in announcements_raw]
      return {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "hasMore": has_more,
        "announcements": items,
      }
    except Exception as e:
      log.error(f"巨潮资讯搜索异常: {e}")
      return {"total": 0, "page": page, "pageSize": page_size, "hasMore": False, "announcements": []}
  def get_stock_announcements(
    self,
    stock_code: str,
    limit: int = 20,
  ) -> List[Dict]:
    "获取指定股票的近期公告"
    if not stock_code or not stock_code.strip():
      log.warning("get_stock_announcements: 股票代码为空")
      return []
    stock_code = stock_code.strip().replace(" ", "")
    all_items: List[Dict] = []
    page = 1
    max_pages = 10
    try:
      while len(all_items) < limit and page <= max_pages:
        result = self.search_announcements(
          stock_code=stock_code,
          page=page,
          page_size=min(30, limit),
        )
        items = result.get("announcements", [])
        if not items:
          break
        all_items.extend(items)
        if not result.get("hasMore"):
          break
        page += 1
        time.sleep(1.0)
      return all_items[:limit]
    except Exception as e:
      log.error(f"获取股票 {stock_code} 公告失败: {e}")
      return all_items
  def get_latest_announcements(
    self,
    market: str = "",
    limit: int = 30,
  ) -> List[Dict]:
    "获取巨潮资讯全市场或指定板块的最新公告"
    all_items: List[Dict] = []
    page = 1
    plate_code = MARKET_CODE.get(market, "")
    try:
      while len(all_items) < limit and page <= 5:
        result = self.search_announcements(page=page, page_size=30)
        items = result.get("announcements", [])
        if not items:
          break
        if plate_code:
          filtered = []
          for item in items:
            code = item.get("secCode", "")
            if _match_plate(code, market):
              filtered.append(item)
          items = filtered
        all_items.extend(items)
        if not result.get("hasMore") or len(items) < 30:
          break
        page += 1
        time.sleep(1.0)
      return all_items[:limit]
    except Exception as e:
      log.error(f"获取最新公告失败: {e}")
      return all_items
  def download_pdf(
    self,
    announcement_id: str,
    output_dir: str = "",
  ) -> Optional[str]:
    "下载公告 PDF 附件"
    if not announcement_id:
      log.warning("download_pdf: announcement_id 为空")
      return None
    output_path = Path(output_dir) if output_dir else self._download_dir
    output_path.mkdir(parents=True, exist_ok=True)
    local_file = output_path / f"{announcement_id}.pdf"
    if local_file.exists() and local_file.stat().st_size > 0:
      log.info(f"PDF 已存在，跳过下载: {local_file}")
      return str(local_file)
    download_url = f"{CNINFO_DOWNLOAD_API}?announceId={announcement_id}"
    try:
      resp = http_get(download_url, headers=DEFAULT_HEADERS, timeout=60)
      if resp is None:
        log.warning(f"PDF 下载请求失败: {announcement_id}")
        return None
      content_type = ""
      if hasattr(resp, "headers"):
        content_type = resp.headers.get("Content-Type", resp.headers.get("content-type", ""))
      content = resp if isinstance(resp, bytes) else resp.content if hasattr(resp, "content") else b""
      if not isinstance(content, bytes):
        log.warning(f"PDF 响应非二进制数据: {announcement_id}")
        return None
      if content and not content.startswith(b"%PDF"):
        text_sample = content[:200].decode("utf-8", errors="ignore")
        if text_sample.strip().startswith("{") or text_sample.strip().startswith("<html"):
          log.warning(f"PDF 下载可能失败（非 PDF 内容）: {announcement_id}, 前200字符: {text_sample[:100]}")
          return None
      with open(local_file, "wb") as f:
        f.write(content)
      log.info(f"PDF 下载成功: {local_file} ({len(content)} bytes)")
      return str(local_file)
    except Exception as e:
      log.error(f"PDF 下载异常 {announcement_id}: {e}")
      if local_file.exists():
        try:
          local_file.unlink()
        except OSError:
          pass
      return None
# ── 内部辅助 ──────────────────────────────────────────────────────────────────
def _url_encode(value) -> str:
  "对表单参数值进行 URL 编码（不使用标准库以避免引号转义差异）"
  import urllib.parse
  return urllib.parse.quote(str(value), safe="")
def _parse_cninfo_response(raw_text: str) -> Dict:
  "解析巨潮资讯 API 响应"
  if not raw_text:
    return {}
  text = raw_text.strip()
  import re
  m = re.search(r'(\{.*\}|\[.*\])', text, re.DOTALL)
  if m:
    text = m.group(1)
  while text.startswith("(") and text.endswith(")"):
    text = text[1:-1].strip()
  try:
    return json.loads(text)
  except json.JSONDecodeError:
    log.debug(f"巨潮响应 JSON 解析失败，原始内容前 200 字符: {text[:200]}")
    return {}
def _match_plate(sec_code: str, market: str) -> bool:
  "判断股票代码是否属于指定板块"
  if not sec_code or len(sec_code) < 6:
    return False
  code = sec_code[:6]
  if market == "创业板":
    return code.startswith("300") or code.startswith("301")
  elif market == "科创板":
    return code.startswith("688")
  elif market == "北交所":
    return code.startswith(("83", "87", "88"))
  elif market == "主板":
    shenzhen_main = code.startswith(("000", "001", "002", "003", "004", "005"))
    shanghai_main = code.startswith(("600", "601", "602", "603", "604", "605"))
    return shenzhen_main or shanghai_main
  return True
# ── 便捷函数 ──────────────────────────────────────────────────────────────────
def search_cninfo_announcements(
  keyword: str,
  limit: int = 20,
) -> List[Dict]:
  "快速搜索巨潮资讯公告（便捷函数）"
  if not keyword or not keyword.strip():
    return []
  scraper = CninfoScraper()
  all_items: List[Dict] = []
  page = 1
  try:
    while len(all_items) < limit and page <= 20:
      result = scraper.search_announcements(
        keyword=keyword.strip(),
        page=page,
        page_size=min(30, limit),
      )
      items = result.get("announcements", [])
      if not items:
        break
      all_items.extend(items)
      if not result.get("hasMore"):
        break
      page += 1
      time.sleep(0.8)
    return all_items[:limit]
  except Exception as e:
    log.error(f"便捷函数搜索公告失败: {e}")
    return all_items
# ── 演示入口 ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
  """演示巨潮资讯公告爬虫的各项功能"""
  import sys
  logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
  )
  print("=" * 70)
  print("  巨潮资讯（cninfo.com.cn）公告爬虫 — 功能演示")
  print("  数据源: 巨潮资讯（法定信息披露平台）")
  print("=" * 70)
  scraper = CninfoScraper()
  print("\n[1] 按关键词搜索: '年报' (前5条)")
  result = scraper.search_announcements(keyword="年报", page_size=5)
  print(f"  总共 {result['total']} 条，当前页 {result['page']}，还有更多: {result['hasMore']}")
  for i, ann in enumerate(result["announcements"][:5], 1):
    print(f"  {i}. [{ann['secCode']} {ann['secName']}] {ann['title'][:60]}")
    print(f"     日期: {ann['publishDate']} | 附件: {ann['adjunctSize']}KB")
  print("\n[2] 获取指定股票公告: 600519 (贵州茅台) 最近5条")
  items = scraper.get_stock_announcements("600519", limit=5)
  for i, ann in enumerate(items, 1):
    print(f"  {i}. {ann['title'][:60]}")
    print(f"     日期: {ann['publishDate']} | ID: {ann['announcementId']}")
  print("\n[3] 便捷函数搜索: '回购' (前3条)")
  results = search_cninfo_announcements("回购", limit=3)
  for i, r in enumerate(results, 1):
    print(f"  {i}. [{r['secCode']}] {r['title'][:50]} ({r['publishDate']})")
  if result["announcements"]:
    first_id = result["announcements"][0].get("announcementId")
    if first_id:
      print(f"\n[4] 下载公告 PDF: {first_id}")
      pdf_path = scraper.download_pdf(first_id)
      if pdf_path:
        print(f"  下载成功: {pdf_path}")
      else:
        print("  下载失败（可能附件不存在或需内网访问）")
  print("\n" + "=" * 70)
  print("  演示完成")
  print("=" * 70)
