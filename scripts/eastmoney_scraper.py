# -*- coding: utf-8 -*-
"东方财富数据爬虫 v1.0"
import json
import re
import logging
import time
from typing import Dict, List, Optional, Any
# ── 优先使用 requests，不可用时回退到 http_utils ────────────────────────────
try:
  import requests as _requests
  _HAS_REQUESTS = True
except ImportError:
  _HAS_REQUESTS = False
  try:
    from .http_utils import http_get, http_get_json, rate_limit, get_session
  except ImportError:
    from http_utils import http_get, http_get_json, rate_limit, get_session
log = logging.getLogger(__name__)
# ==================== 常量 ====================
EASTMONEY_PUSH_API = "https://push2.eastmoney.com/api/qt"
EASTMONEY_FUND_API = "https://api.fund.eastmoney.com/f10"
EASTMONEY_DATA_URL = "https://data.eastmoney.com"
EASTMONEY_DATACENTER_API = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
BLOCKTRADE_PAGE_URL = "https://data.eastmoney.com/dzjy/dzjy_mrmxa.aspx"
EM_HEADERS = {
  "User-Agent": (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
  ),
  "Accept": "application/json, text/plain, */*",
  "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
  "Accept-Encoding": "gzip, deflate",
  "Connection": "keep-alive",
}
EM_REFERERS = {
  "fund": "https://fund.eastmoney.com/",
  "stock": "https://quote.eastmoney.com/",
  "data": "https://data.eastmoney.com/",
  "default": "https://www.eastmoney.com/",
}
STOCK_QUOTE_FIELDS = ",".join([
  "f2",
  "f3",
  "f4",
  "f5",
  "f6",
  "f7",
  "f8",
  "f9",
  "f10",
  "f11",
  "f12",
  "f14",
  "f15",
  "f16",
  "f17",
  "f18",
  "f20",
  "f21",
  "f22",
  "f23",
  "f24",
  "f25",
  "f26",
  "f37",
  "f38",
  "f39",
  "f40",
  "f41",
  "f43",
  "f45",
  "f46",
  "f47",
  "f48",
  "f49",
  "f50",
  "f51",
  "f52",
  "f57",
  "f58",
  "f60",
  "f100",
  "f115",
  "f116",
  "f117",
  "f162",
  "f167",
  "f168",
  "f169",
  "f170",
  "f171",
  "f269",
  "f270",
])
RANK_FIELDS = ",".join([
  "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10",
  "f12", "f14", "f15", "f16", "f17", "f18", "f20", "f21",
  "f23", "f37", "f62", "f124", "f184",
])
DRAGON_TIGER_FIELDS = ",".join([
  "f12",
  "f14",
  "f2",
  "f3",
  "f62",
  "f184",
  "f66",
  "f69",
  "f72",
  "f75",
  "f78",
  "f81",
  "f84",
  "f87",
  "f124",
  "f3",
])
# ==================== 工具函数 ====================
def _safe_float(val, default=0.0):
  "安全转换为浮点数，处理 None 和 \"-\" 等非数字值"
  if val is None:
    return default
  if isinstance(val, str) and val.strip() in ("-", "--", "", "—"):
    return default
  try:
    return float(val)
  except (ValueError, TypeError):
    return default
def _safe_int(val, default=0):
  "安全转换为整数"
  if val is None:
    return default
  if isinstance(val, str) and val.strip() in ("-", "--", "", "—"):
    return default
  try:
    return int(val)
  except (ValueError, TypeError):
    return default
def _safe_str(val, default=""):
  "安全转换为字符串"
  if val is None:
    return default
  return str(val)
def _strip_jsonp(text: str) -> str:
  "剥离 JSONP 回调包装，提取纯 JSON 字符串。"
  if not text:
    return text
  text = text.strip()
  m = re.match(r'^\s*[\w$.]+\s*\(\s*(\{.*\})\s*\)\s*;?\s*$', text, re.DOTALL)
  if m:
    return m.group(1)
  m = re.match(r'^\s*[\w$.]+\s*\(\s*(\[.*\])\s*\)\s*;?\s*$', text, re.DOTALL)
  if m:
    return m.group(1)
  return text
def _to_secid(stock_code: str) -> str:
  "将 A 股代码转换为东方财富 secid 格式。"
  code = str(stock_code).strip().replace(" ", "")
  if "." in code:
    return code
  first = code[0] if code else ""
  if first == "6":
    return f"1.{code}"
  elif first == "5":
    return f"1.{code}"
  elif first == "9":
    return f"1.{code}"
  elif first == "4":
    return f"0.{code}"
  elif first == "8":
    return f"0.{code}"
  else:
    return f"0.{code}"
# ==================== 底层请求封装 ====================
def _em_json_get(url: str,
                 params: Optional[Dict[str, str]] = None,
                 referer: str = "",
                 timeout: int = 20,
                 raw_text: bool = False) -> Optional[Dict]:
  "东方财富通用 JSON GET 请求。"
  ref_url = EM_REFERERS.get(referer, referer) if referer else EM_REFERERS["default"]
  if not ref_url.startswith("http"):
    ref_url = EM_REFERERS.get("default")
  headers = {
    **EM_HEADERS,
    "Referer": ref_url,
  }
  if _HAS_REQUESTS:
    try:
      from .http_utils import rate_limit
    except ImportError:
      from http_utils import rate_limit
    try:
      rate_limit(url=url)
    except Exception:
      pass
    try:
      resp = _requests.get(url, params=params, headers=headers,
                timeout=timeout)
      resp.raise_for_status()
      text = resp.text
    except Exception as e:
      log.error(f"东方财富 API 请求失败: {url[:100]} — {e}")
      return None
  else:
    try:
      from .http_utils import http_get, rate_limit
    except ImportError:
      from http_utils import http_get, rate_limit
    rate_limit(url=url)
    resp = http_get(url, headers=headers, timeout=timeout)
    if resp is None:
      log.error(f"东方财富 API 请求失败: {url[:100]}")
      return None
    text = resp.text
  if raw_text:
    return {"_raw": text}
  try:
    return json.loads(text)
  except json.JSONDecodeError:
    pass
  cleaned = _strip_jsonp(text)
  try:
    return json.loads(cleaned)
  except json.JSONDecodeError:
    log.warning(f"东方财富 API JSON 解析失败: {text[:200]}")
    return None
# ==================== 基金净值 ====================
def get_fund_nav(fund_code: str, limit: int = 30) -> List[Dict]:
  "获取基金历史净值（单位净值 & 累计净值）。"
  url = f"{EASTMONEY_FUND_API}/lsjz"
  params = {
    "fundCode": str(fund_code).zfill(6),
    "pageIndex": "1",
    "pageSize": str(min(limit, 100)),
    "startDate": "",
    "endDate": "",
  }
  data = _em_json_get(url, params=params, referer="fund")
  if data is None:
    return []
  records = []
  try:
    data_block = data.get("Data", {})
    lsjz_list = data_block.get("LSJZList", []) if isinstance(data_block, dict) else []
    for item in lsjz_list:
      records.append({
        "date": _safe_str(item.get("FSRQ", ""), ""),
        "nav": _safe_float(item.get("DWJZ", ""), 0.0),
        "acc_nav": _safe_float(item.get("LJJZ", ""), 0.0),
        "daily_return": _safe_float(item.get("JZZZL", ""), 0.0),
        "subscribe_status": _safe_str(item.get("SGBZ", ""), ""),
        "redeem_status": _safe_str(item.get("SHBZ", ""), ""),
        "dividend": _safe_str(item.get("FHFCBZ", ""), ""),
      })
  except Exception as e:
    log.error(f"解析基金净值数据失败: {e}")
    return []
  log.info(f"获取基金 {fund_code} 最近 {len(records)} 条净值记录")
  return records
# ==================== 股票实时行情 ====================
def get_stock_quote(stock_code: str) -> Dict:
  "获取股票实时行情。"
  stock_code = str(stock_code).strip()
  if stock_code.lower().startswith("sh"):
    stock_code = "1." + stock_code[2:]
  elif stock_code.lower().startswith("sz"):
    stock_code = "0." + stock_code[2:]
  elif stock_code.lower().startswith("bj"):
    stock_code = "0." + stock_code[2:]
  secid = _to_secid(stock_code)
  url = f"{EASTMONEY_PUSH_API}/stock/get"
  params = {
    "secid": secid,
    "fields": STOCK_QUOTE_FIELDS,
  }
  data = _em_json_get(url, params=params, referer="stock")
  if data is None:
    return {"error": "请求失败", "code": stock_code}
  try:
    item = data.get("data", {}) if isinstance(data, dict) else {}
    if not item:
      return {"error": "股票不存在或无数据", "code": stock_code}
    return {
      "code": _safe_str(item.get("f57", item.get("f12", ""))),
      "name": _safe_str(item.get("f58", item.get("f14", ""))),
      "price": _safe_float(item.get("f2", 0)),
      "change": _safe_float(item.get("f4", 0)),
      "change_pct": _safe_float(item.get("f3", 0)),
      "open": _safe_float(item.get("f17", 0)),
      "high": _safe_float(item.get("f15", 0)),
      "low": _safe_float(item.get("f16", 0)),
      "pre_close": _safe_float(item.get("f18", 0)),
      "volume": _safe_int(item.get("f5", 0)),
      "amount": round(_safe_float(item.get("f6", 0)) / 1e8, 2),
      "turnover": _safe_float(item.get("f168", item.get("f8", 0))),
      "pe": _safe_float(item.get("f162", item.get("f9", 0))),
      "pb": _safe_float(item.get("f167", item.get("f23", 0))),
      "total_mv": round(_safe_float(item.get("f20", 0)) / 1e8, 2),
      "circ_mv": round(_safe_float(item.get("f21", 0)) / 1e8, 2),
      "amplitude": _safe_float(item.get("f7", 0)),
      "volume_ratio": _safe_float(item.get("f50", item.get("f10", 0))),
      "limit_up": _safe_float(item.get("f47", item.get("f51", 0))),
      "limit_down": _safe_float(item.get("f48", item.get("f52", 0))),
      "industry": _safe_str(item.get("f100", "")),
      "update_time": str(item.get("f124", "")),
    }
  except Exception as e:
    log.error(f"解析股票行情数据失败: {e}")
    return {"error": f"解析失败: {e}", "code": stock_code}
# ==================== 热门股票排行 ====================
def get_hot_stocks(rank_type: str = "volume", limit: int = 20) -> List[Dict]:
  "获取热门股票排行。"
  rank_config = {
    "volume":   {"fid": "f5",  "po": "1", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
    "rise":     {"fid": "f3",  "po": "1", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
    "fall":     {"fid": "f3",  "po": "0", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
    "amount":   {"fid": "f6",  "po": "1", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
    "turnover": {"fid": "f8",  "po": "1", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
    "speed":    {"fid": "f22", "po": "1", "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"},
  }
  cfg = rank_config.get(rank_type, rank_config["volume"])
  url = f"{EASTMONEY_PUSH_API}/clist/get"
  params = {
    "pn": "1",
    "pz": str(min(limit, 100)),
    "po": cfg["po"],
    "np": "1",
    "fltt": "2",
    "invt": "2",
    "fid": cfg["fid"],
    "fs": cfg["fs"],
    "fields": RANK_FIELDS,
  }
  data = _em_json_get(url, params=params, referer="stock")
  if data is None:
    return []
  results = []
  try:
    items = data.get("data", {}).get("diff", []) if isinstance(data, dict) else []
    if not items and isinstance(data.get("data"), list):
      items = data["data"]
    for idx, item in enumerate(items, 1):
      results.append({
        "code": _safe_str(item.get("f12", "")),
        "name": _safe_str(item.get("f14", "")),
        "price": _safe_float(item.get("f2", 0)),
        "change_pct": _safe_float(item.get("f3", 0)),
        "change": _safe_float(item.get("f4", 0)),
        "volume": _safe_int(item.get("f5", 0)),
        "amount": round(_safe_float(item.get("f6", 0)) / 1e8, 2),
        "turnover": _safe_float(item.get("f8", 0)),
        "pe": _safe_float(item.get("f9", 0)),
        "total_mv": round(_safe_float(item.get("f20", 0)) / 1e8, 2),
        "rank": idx,
      })
  except Exception as e:
    log.error(f"解析热门股票排行失败: {e}")
    return []
  log.info(f"获取 {rank_type} 热门排行 {len(results)} 条")
  return results
# ==================== 北向资金流向 ====================
def get_northbound_flow(market_type: str = "hsgt", days: int = 30) -> List[Dict]:
  "获取沪深港通（北向）资金流向。"
  market_map = {
    "hsgt":  "1",
    "north": "1",
    "south": "3",
    "hgt":   "1",
    "sgt":   "3",
  }
  market_id = market_map.get(market_type, "1")
  url = f"{EASTMONEY_PUSH_API}/kamt.kline/get"
  params = {
    "fields1": "f1,f2,f3,f4,f5,f6",
    "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
    "klt": "101",
    "lmt": str(min(days, 365)),
    "da": "1",
    "marketType": market_id,
  }
  data = _em_json_get(url, params=params, referer="data")
  if data is None:
    return []
  results = []
  try:
    klines = data.get("data", {}).get("klines", []) if isinstance(data, dict) else []
    if not klines:
      return []
    for line in klines:
      parts = str(line).split(",")
      if len(parts) < 4:
        continue
      date_str = parts[0].strip()
      balance = _safe_float(parts[1] if len(parts) > 1 else 0)
      buy = _safe_float(parts[3] if len(parts) > 3 else 0)
      sell = _safe_float(parts[4] if len(parts) > 4 else 0)
      if len(parts) > 5:
        net = _safe_float(parts[5])
      else:
        net = buy - sell
      net_yi = round(abs(buy) + abs(sell), 2)
      if abs(buy) > 100000 or abs(sell) > 100000:
        net_yi = round((abs(buy) + abs(sell)) / 100000000, 2)
        net = round(net / 100000000, 2)
        balance = round(balance / 100000000, 2)
        buy = round(buy / 100000000, 2)
        sell = round(sell / 100000000, 2)
      results.append({
        "date": date_str,
        "net_inflow": net,
        "balance": balance,
        "buy_amount": buy,
        "sell_amount": sell,
        "trade_amount": net_yi,
      })
  except Exception as e:
    log.error(f"解析北向资金数据失败: {e}")
    return []
  log.info(f"获取 {market_type} 北向资金最近 {len(results)} 个交易日数据")
  return results
# ==================== 龙虎榜 ====================
def get_dragon_tiger(date: str = "") -> List[Dict]:
  "获取龙虎榜数据。"
  url = f"{EASTMONEY_PUSH_API}/clist/get"
  params = {
    "pn": "1",
    "pz": "50",
    "po": "0",
    "np": "1",
    "fltt": "2",
    "invt": "2",
    "fid": "f62",
    "fs": "m:0+t:6+t:80+t:2+t:23",
    "fields": DRAGON_TIGER_FIELDS,
  }
  data = _em_json_get(url, params=params, referer="data")
  if data is None:
    return []
  results = []
  try:
    items = data.get("data", {}).get("diff", []) if isinstance(data, dict) else []
    for item in items:
      results.append({
        "code": _safe_str(item.get("f12", "")),
        "name": _safe_str(item.get("f14", "")),
        "price": _safe_float(item.get("f2", 0)),
        "change_pct": _safe_float(item.get("f3", 0)),
        "turnover": _safe_float(item.get("f8", 0)),
        "net_inflow": round(_safe_float(item.get("f62", 0)) / 1e8, 2),
        "net_inflow_pct": _safe_float(item.get("f184", 0)),
        "super_large_net": round(_safe_float(item.get("f66", 0)) / 1e8, 2),
        "large_net": round(_safe_float(item.get("f72", 0)) / 1e8, 2),
        "medium_net": round(_safe_float(item.get("f78", 0)) / 1e8, 2),
        "small_net": round(_safe_float(item.get("f84", 0)) / 1e8, 2),
      })
  except Exception as e:
    log.error(f"解析龙虎榜数据失败: {e}")
    return []
  log.info(f"获取龙虎榜 {len(results)} 条记录")
  return results
# ==================== 板块资金流向 ====================
def get_sector_flow(sector_code: str = "BK0477", days: int = 5) -> List[Dict]:
  "获取板块资金流向。"
  url = f"{EASTMONEY_PUSH_API}/slist/get"
  params = {
    "spt": "1",
    "np": "1",
    "fltt": "2",
    "invt": "2",
    "fs": f"m:90+t:2+f:!50,{(sector_code)}",
    "fields": "f12,f14,f2,f3,f62,f66,f69,f72,f75,f78,f81,f84,f87,f109,f110,f124",
  }
  data = _em_json_get(url, params=params, referer="data")
  if data is None:
    return []
  results = []
  try:
    items = data.get("data", {}).get("diff", []) if isinstance(data, dict) else []
    for item in items[:days]:
      results.append({
        "sector_code": _safe_str(item.get("f12", "")),
        "sector_name": _safe_str(item.get("f14", "")),
        "price": _safe_float(item.get("f2", 0)),
        "change_pct": _safe_float(item.get("f3", 0)),
        "main_net_inflow": round(_safe_float(item.get("f62", 0)) / 1e8, 2),
        "super_large_net": round(_safe_float(item.get("f66", 0)) / 1e8, 2),
        "super_large_pct": _safe_float(item.get("f69", 0)),
        "large_net": round(_safe_float(item.get("f72", 0)) / 1e8, 2),
        "large_pct": _safe_float(item.get("f75", 0)),
        "medium_net": round(_safe_float(item.get("f78", 0)) / 1e8, 2),
        "medium_pct": _safe_float(item.get("f81", 0)),
        "small_net": round(_safe_float(item.get("f84", 0)) / 1e8, 2),
        "small_pct": _safe_float(item.get("f87", 0)),
        "update_time": _safe_str(item.get("f124", "")),
      })
  except Exception as e:
    log.error(f"解析板块资金流向失败: {e}")
    return []
  log.info(f"获取板块 {sector_code} 资金流向 {len(results)} 条记录")
  return results
# ==================== 获取所有行业板块资金流向 ====================
def get_all_sector_flows(limit: int = 20) -> List[Dict]:
  "获取所有行业板块的资金流向排名。"
  url = f"{EASTMONEY_PUSH_API}/clist/get"
  params = {
    "pn": "1",
    "pz": str(min(limit, 100)),
    "po": "0",
    "np": "1",
    "fltt": "2",
    "invt": "2",
    "fid": "f62",
    "fs": "m:90+t:2",
    "fields": "f12,f14,f2,f3,f62,f66,f69,f72,f75,f78,f81,f84,f87,f109,f110,f124",
  }
  data = _em_json_get(url, params=params, referer="data")
  if data is None:
    return []
  results = []
  try:
    items = data.get("data", {}).get("diff", []) if isinstance(data, dict) else []
    for item in items:
      results.append({
        "sector_code": _safe_str(item.get("f12", "")),
        "sector_name": _safe_str(item.get("f14", "")),
        "change_pct": _safe_float(item.get("f3", 0)),
        "main_net_inflow": round(_safe_float(item.get("f62", 0)) / 1e8, 2),
        "super_large_net": round(_safe_float(item.get("f66", 0)) / 1e8, 2),
        "large_net": round(_safe_float(item.get("f72", 0)) / 1e8, 2),
        "medium_net": round(_safe_float(item.get("f78", 0)) / 1e8, 2),
        "small_net": round(_safe_float(item.get("f84", 0)) / 1e8, 2),
      })
  except Exception as e:
    log.error(f"解析行业板块资金流向失败: {e}")
    return []
  log.info(f"获取行业板块资金流向 {len(results)} 条记录")
  return results
# ==================== 数据中心 API（v4.7 新增） ====================
def _em_datacenter_get(report_name: str,
                       page_size: int = 50,
                       filter_str: str = "",
                       sort_columns: str = "",
                       sort_types: str = "-1") -> List[Dict]:
  "东方财富数据中心通用请求。"
  params = {
    "reportName": report_name,
    "columns": "ALL",
    "pageNumber": "1",
    "pageSize": str(min(max(page_size, 1), 200)),
    "source": "WEB",
    "client": "WEB",
  }
  if filter_str:
    params["filter"] = filter_str
  if sort_columns:
    params["sortColumns"] = sort_columns
    params["sortTypes"] = sort_types
  data = _em_json_get(EASTMONEY_DATACENTER_API, params=params, referer="data")
  if not isinstance(data, dict) or not data.get("result"):
    return []
  res = data["result"]
  if not isinstance(res, dict):
    return []
  items = res.get("data") or []
  return items if isinstance(items, list) else []
def _build_date_filter(field: str, start_date: str, end_date: str) -> str:
  "拼接数据中心 filter 日期条件，如 (TRADE_DATE>='2026-01-01')(TRADE_DATE<='2026-01-31')。"
  conds = []
  if start_date:
    conds.append(f"{field}>='{start_date}'")
  if end_date:
    conds.append(f"{field}<='{end_date}'")
  return "".join(f"({c})" for c in conds)
def _filter_by_date(records: List[Dict], date_key: str,
          start_date: str, end_date: str) -> List[Dict]:
  "按日期字段严格过滤记录（数据已抓取后本地再过滤一遍，确保时间窗准确）。"
  if not start_date and not end_date:
    return records
  out = []
  for r in records:
    d = str(r.get(date_key, ""))[:10]
    if start_date and d < start_date:
      continue
    if end_date and d > end_date:
      continue
    out.append(r)
  return out
def get_margin_trading(market: str = "all", limit: int = 50,
                       start_date: str = "", end_date: str = "") -> List[Dict]:
  "获取融资融券（两融）余额数据。"
  filter_map = {
    "sz": "(MARKET='2')",
    "sh": "(MARKET='1')",
    "bj": "(MARKET='0')",
  }
  f = filter_map.get(str(market).lower(), "")
  date_f = _build_date_filter("DATE", start_date, end_date)
  f += date_f
  items = _em_datacenter_get("RPTA_WEB_RZRQ_GGMX", page_size=limit,
                               filter_str=f or "", sort_columns="DATE", sort_types="-1")
  results = []
  for it in items:
    results.append({
      "date": _safe_str(it.get("DATE", "")),
      "code": _safe_str(it.get("SCODE", "")),
      "name": _safe_str(it.get("SECNAME", "")),
      "margin_balance": round(_safe_float(it.get("RZYE", 0)) / 1e8, 2),
      "short_balance": round(_safe_float(it.get("RQYE", 0)) / 1e8, 2),
      "margin_short_total": round(_safe_float(it.get("RZRQYE", 0)) / 1e8, 2),
      "balance_change": round(_safe_float(it.get("RZRQYECZ", 0)) / 1e8, 2),
      "margin_buy": round(_safe_float(it.get("RZMRE", 0)) / 1e8, 2),
      "margin_repay": round(_safe_float(it.get("RZCHE", 0)) / 1e8, 2),
      "margin_net_buy": round(_safe_float(it.get("RZJME", 0)) / 1e8, 2),
      "short_sell_volume": _safe_float(it.get("RQMCL", 0)),
      "short_remaining": _safe_float(it.get("RQYL", 0)),
      "market": _safe_str(it.get("MARKET", "")),
    })
  results = _filter_by_date(results, "date", start_date, end_date)
  log.info(f"获取两融数据 {len(results)} 条")
  return results
def get_block_trades(stock_code: str = "", start_date: str = "",
                     end_date: str = "", limit: int = 50) -> List[Dict]:
  "获取大宗交易数据（每日明细）。"
  f = ""
  if stock_code:
    f += f"(SECURITY_CODE='{str(stock_code).strip()}')"
  f += _build_date_filter("TRADE_DATE", start_date, end_date)
  items = _em_datacenter_get("RPT_DATA_BLOCKTRADE", page_size=limit,
                               filter_str=f or "", sort_columns="TRADE_DATE", sort_types="-1")
  if items:
    results = []
    for it in items:
      price = _safe_float(it.get("DEAL_PRICE", 0))
      close = _safe_float(it.get("CLOSE_PRICE", 0))
      premium = _safe_float(it.get("PREMIUM_RATIO", 0))
      results.append({
        "date": _safe_str(it.get("TRADE_DATE", ""))[:10],
        "code": _safe_str(it.get("SECURITY_CODE", "")),
        "name": _safe_str(it.get("SECURITY_NAME_ABBR", "")),
        "change_pct": _safe_float(it.get("CHANGE_RATE", 0)),
        "close_price": close,
        "price": price,
        "discount_pct": round(premium * 100, 2) if premium else 0.0,
        "volume": _safe_float(it.get("DEAL_VOLUME", 0)),
        "amount": _safe_float(it.get("DEAL_AMT", 0)),
        "buyer_branch": _safe_str(it.get("BUYER_NAME", "")),
        "seller_branch": _safe_str(it.get("SELLER_NAME", "")),
        "turnover_rate": _safe_float(it.get("TURNOVER_RATE", 0)),
      })
    results = _filter_by_date(results, "date", start_date, end_date)
    log.info(f"获取大宗交易 {len(results)} 条（datacenter）")
    return results
  params = {}
  if stock_code:
    params["scode"] = str(stock_code).strip()
  if start_date:
    params["sdate"] = start_date
  if end_date:
    params["edate"] = end_date
  url = BLOCKTRADE_PAGE_URL
  headers = {
    **EM_HEADERS,
    "Referer": "https://data.eastmoney.com/dzjy/",
  }
  text = ""
  if _HAS_REQUESTS:
    try:
      resp = _requests.get(url, params=params, headers=headers, timeout=20)
      resp.raise_for_status()
      text = resp.text
    except Exception as e:
      log.error(f"大宗交易页面请求失败: {e}")
      return []
  else:
    try:
      from .http_utils import http_get, rate_limit
    except ImportError:
      from http_utils import http_get, rate_limit
    rate_limit(url=url)
    import urllib.parse
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    resp = http_get(full, headers=headers, timeout=20)
    if resp is None:
      return []
    text = resp.text
  rows = _parse_html_table_rows(text)
  results = []
  for row in rows:
    if len(row) < 10:
      continue
    date = row[1].strip() if len(row) > 1 else ""
    code = row[2].strip() if len(row) > 2 else ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
      continue
    if not re.match(r"^\d{6}$", code):
      continue
    if stock_code and code != str(stock_code).strip():
      continue
    results.append({
      "date": date,
      "code": code,
      "name": row[3].strip() if len(row) > 3 else "",
      "change_pct": _safe_float(row[5]) if len(row) > 5 else 0.0,
      "close_price": _safe_float(row[6]) if len(row) > 6 else 0.0,
      "price": _safe_float(row[7]) if len(row) > 7 else 0.0,
      "discount_pct": _safe_float(row[8]) if len(row) > 8 else 0.0,
      "volume": _safe_float(row[9]) * 10000 if len(row) > 9 else 0.0,
      "amount": _safe_float(row[10]) * 10000 if len(row) > 10 else 0.0,
      "buyer_branch": row[12].strip() if len(row) > 12 else "",
      "seller_branch": row[13].strip() if len(row) > 13 else "",
      "turnover_rate": 0.0,
    })
    if len(results) >= limit:
      break
  results = _filter_by_date(results, "date", start_date, end_date)
  log.info(f"获取大宗交易 {len(results)} 条（ASPX 降级）")
  return results
def _parse_html_table_rows(html: str) -> List[List[str]]:
  "从 HTML 中提取表格行（每行一个单元格字符串列表）。"
  if not html:
    return []
  try:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("table tr"):
      cells = [td.get_text(strip=True) for td in tr.select("th,td")]
      if cells and any(c for c in cells):
        rows.append(cells)
    return rows
  except ImportError:
    pass
  import re as _re
  rows = []
  for tr in _re.findall(r"<tr[^>]*>(.*?)</tr>", html, _re.DOTALL):
    cells = [_re.sub(r"<[^>]+>", "", td).strip()
                 for td in _re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, _re.DOTALL)]
    if cells and any(c for c in cells):
      rows.append(cells)
  return rows
def get_etf_fund_flow(sort_by: str = "net_inflow", limit: int = 50) -> List[Dict]:
  "获取 ETF 资金流向（主力/超大单/大单净流入排行）。"
  url = f"{EASTMONEY_PUSH_API}/clist/get"
  fid = "f62" if sort_by != "change_pct" else "f3"
  po = "1" if fid == "f3" else "0"
  params = {
    "pn": "1",
    "pz": str(min(limit, 100)),
    "po": po,
    "np": "1",
    "fltt": "2",
    "invt": "2",
    "fid": fid,
    "fs": "b:MK0021",
    "fields": "f12,f14,f2,f3,f20,f62,f66,f69,f72,f75,f78,f81,f84,f87,f124",
  }
  data = _em_json_get(url, params=params, referer="data")
  if data is None:
    return []
  results = []
  try:
    items = data.get("data", {}).get("diff", []) if isinstance(data, dict) else []
    for item in items:
      results.append({
        "code": _safe_str(item.get("f12", "")),
        "name": _safe_str(item.get("f14", "")),
        "price": _safe_float(item.get("f2", 0)),
        "change_pct": _safe_float(item.get("f3", 0)),
        "total_mv": round(_safe_float(item.get("f20", 0)) / 1e8, 2),
        "main_net_inflow": round(_safe_float(item.get("f62", 0)) / 1e8, 2),
        "super_large_net": round(_safe_float(item.get("f66", 0)) / 1e8, 2),
        "large_net": round(_safe_float(item.get("f72", 0)) / 1e8, 2),
        "medium_net": round(_safe_float(item.get("f78", 0)) / 1e8, 2),
        "small_net": round(_safe_float(item.get("f84", 0)) / 1e8, 2),
        "update_time": _safe_str(item.get("f124", "")),
      })
  except Exception as e:
    log.error(f"解析 ETF 资金流失败: {e}")
    return []
  log.info(f"获取 ETF 资金流 {len(results)} 条")
  return results
def get_dragon_tiger_seats(stock_code: str, date: str = "") -> Dict:
  "获取龙虎榜席位详情（买卖营业部）。"
  code = str(stock_code).strip()
  if not code:
    return {"error": "股票代码不能为空", "warning": "未提供股票代码"}
  f = f"(SECURITY_CODE='{code}')"
  if date:
    f += f"(TRADE_DATE='{date}')"
  items = _em_datacenter_get("RPT_DAILYBILLBOARD_DETAILSNEW", page_size=20,
                               filter_str=f, sort_columns="TRADE_DATE", sort_types="-1")
  if not items:
    base = get_dragon_tiger()
    for b in base:
      if b.get("code") == code:
        b["warning"] = "席位详情获取失败，已降级返回基础行情"
        return b
    return {"error": "未找到龙虎榜记录", "code": code, "warning": "未找到上榜记录"}
  it = items[0]
  return {
    "code": _safe_str(it.get("SECURITY_CODE", code)),
    "name": _safe_str(it.get("SECURITY_NAME_ABBR", "")),
    "date": _safe_str(it.get("TRADE_DATE", "")),
    "total_buy": round(_safe_float(it.get("BILLBOARD_BUY_AMT", 0)) / 1e8, 2),
    "total_sell": round(_safe_float(it.get("BILLBOARD_SELL_AMT", 0)) / 1e8, 2),
    "net": round(_safe_float(it.get("BILLBOARD_NET_AMT", 0)) / 1e8, 2),
    "change_pct": _safe_float(it.get("CHANGE_RATE", 0)),
    "close_price": _safe_float(it.get("CLOSE_PRICE", 0)),
    "turnover": _safe_float(it.get("TURNOVERRATE", 0)),
    "reason": _safe_str(it.get("EXPLANATION", "")),
    "buy_ratio": _safe_float(it.get("BUY_RATIO", 0)),
    "sell_ratio": _safe_float(it.get("SELL_RATIO", 0)),
    "buy_seats": _split_seats(_safe_str(it.get("BUY_SEAT", ""))),
    "sell_seats": _split_seats(_safe_str(it.get("SELL_SEAT", ""))),
  }
def _split_seats(seat_str: str) -> List[str]:
  "拆分龙虎榜席位字符串（以分号/顿号分隔）。"
  if not seat_str:
    return []
  for sep in ("；", ";"):
    if sep in seat_str:
      return [s.strip() for s in seat_str.split(sep) if s.strip()]
  return [seat_str.strip()] if seat_str.strip() else []
def get_shareholder_changes(stock_code: str = "", change_type: str = "all",
              start_date: str = "", end_date: str = "",
              limit: int = 50) -> List[Dict]:
  "获取股东/高管增减持数据。"
  f = ""
  if stock_code:
    f += f"(SECURITY_CODE='{str(stock_code).strip()}')"
  f += _build_date_filter("CHANGE_DATE", start_date, end_date)
  items = _em_datacenter_get("RPT_EXECUTIVE_HOLD_DETAILS", page_size=limit,
                               filter_str=f or "", sort_columns="CHANGE_DATE", sort_types="-1")
  results = []
  for it in items:
    shares = _safe_float(it.get("CHANGE_SHARES", 0))
    direction = "增持" if shares >= 0 else "减持"
    if change_type in ("增持", "减持") and direction != change_type:
      continue
    results.append({
      "date": _safe_str(it.get("CHANGE_DATE", "")),
      "code": _safe_str(it.get("SECURITY_CODE", "")),
      "name": _safe_str(it.get("SECURITY_NAME", "")),
      "person": _safe_str(it.get("PERSON_NAME", "")),
      "change_type": direction,
      "change_shares": shares,
      "change_ratio": _safe_float(it.get("CHANGE_RATIO", 0)),
      "avg_price": _safe_float(it.get("AVERAGE_PRICE", 0)),
      "change_amount": _safe_float(it.get("CHANGE_AMOUNT", 0)),
      "after_holding": _safe_float(it.get("CHANGE_AFTER_HOLDNUM", 0)),
      "reason": _safe_str(it.get("CHANGE_REASON", "")),
      "position": _safe_str(it.get("POSITION_NAME", "")),
    })
  results = _filter_by_date(results, "date", start_date, end_date)
  log.info(f"获取股东增减持 {len(results)} 条")
  return results
# ==================== Class Wrapper ====================
class EastMoneyScraper:
  "东方财富数据爬虫 v1.0"
  def __init__(self):
    self.base_url = EASTMONEY_PUSH_API
  def get_fund_nav(self, fund_code: str, limit: int = 30) -> List[Dict]:
    "获取基金历史净值"
    return get_fund_nav(fund_code, limit)
  def get_stock_quote(self, stock_code: str) -> Dict:
    "获取股票实时行情"
    return get_stock_quote(stock_code)
  def get_hot_stocks(self, rank_type: str = "volume", limit: int = 20) -> List[Dict]:
    "获取热门股票排行"
    return get_hot_stocks(rank_type, limit)
  def get_northbound_flow(self, market_type: str = "hsgt", days: int = 30) -> List[Dict]:
    "获取沪深港通北向资金流向"
    return get_northbound_flow(market_type, days)
  def get_dragon_tiger(self, date: str = "") -> List[Dict]:
    "获取龙虎榜数据"
    return get_dragon_tiger(date)
  def get_sector_flow(self, sector_code: str = "BK0477", days: int = 5) -> List[Dict]:
    "获取板块资金流向"
    return get_sector_flow(sector_code, days)
  def get_all_sector_flows(self, limit: int = 20) -> List[Dict]:
    "获取所有行业板块资金流向"
    return get_all_sector_flows(limit)
  def get_margin_trading(self, market: str = "all", limit: int = 50,
                           start_date: str = "", end_date: str = "") -> List[Dict]:
    "获取两融数据"
    return get_margin_trading(market, limit, start_date, end_date)
  def get_block_trades(self, stock_code: str = "", start_date: str = "",
                         end_date: str = "", limit: int = 50) -> List[Dict]:
    "获取大宗交易"
    return get_block_trades(stock_code, start_date, end_date, limit)
  def get_etf_fund_flow(self, sort_by: str = "net_inflow", limit: int = 50) -> List[Dict]:
    "获取 ETF 资金流向"
    return get_etf_fund_flow(sort_by, limit)
  def get_dragon_tiger_seats(self, stock_code: str, date: str = "") -> Dict:
    "获取龙虎榜席位详情"
    return get_dragon_tiger_seats(stock_code, date)
  def get_shareholder_changes(self, stock_code: str = "", change_type: str = "all",
                start_date: str = "", end_date: str = "",
                limit: int = 50) -> List[Dict]:
    "获取股东增减持"
    return get_shareholder_changes(stock_code, change_type, start_date, end_date, limit)
# ==================== 便捷入口 ====================
def get_eastmoney_data(data_type: str, **kwargs) -> List[Dict]:
  "东方财富数据统一便捷入口。"
  dispatcher = {
    "fund_nav": lambda: get_fund_nav(
      fund_code=kwargs.get("fund_code", ""),
      limit=kwargs.get("limit", 30),
    ),
    "stock_quote": lambda: [get_stock_quote(
      stock_code=kwargs.get("stock_code", ""),
    )],
    "hot_stocks": lambda: get_hot_stocks(
      rank_type=kwargs.get("rank_type", "volume"),
      limit=kwargs.get("limit", 20),
    ),
    "northbound_flow": lambda: get_northbound_flow(
      market_type=kwargs.get("market_type", "hsgt"),
      days=kwargs.get("days", 30),
    ),
    "dragon_tiger": lambda: get_dragon_tiger(
      date=kwargs.get("date", ""),
    ),
    "sector_flow": lambda: get_sector_flow(
      sector_code=kwargs.get("sector_code", "BK0477"),
      days=kwargs.get("days", 5),
    ),
    "all_sector_flows": lambda: get_all_sector_flows(
      limit=kwargs.get("limit", 20),
    ),
    "margin_trading": lambda: get_margin_trading(
      market=kwargs.get("market", "all"),
      limit=kwargs.get("limit", 50),
      start_date=kwargs.get("start_date", ""),
      end_date=kwargs.get("end_date", ""),
    ),
    "block_trades": lambda: get_block_trades(
      stock_code=kwargs.get("stock_code", ""),
      start_date=kwargs.get("start_date", ""),
      end_date=kwargs.get("end_date", ""),
      limit=kwargs.get("limit", 50),
    ),
    "etf_fund_flow": lambda: get_etf_fund_flow(
      sort_by=kwargs.get("sort_by", "net_inflow"),
      limit=kwargs.get("limit", 50),
    ),
    "dragon_tiger_seats": lambda: [get_dragon_tiger_seats(
      stock_code=kwargs.get("stock_code", ""),
      date=kwargs.get("date", ""),
    )],
    "shareholder_changes": lambda: get_shareholder_changes(
      stock_code=kwargs.get("stock_code", ""),
      change_type=kwargs.get("change_type", "all"),
      start_date=kwargs.get("start_date", ""),
      end_date=kwargs.get("end_date", ""),
      limit=kwargs.get("limit", 50),
    ),
  }
  handler = dispatcher.get(data_type)
  if handler is None:
    log.error(f"不支持的数据类型: {data_type}，可选: {list(dispatcher.keys())}")
    return [{"error": f"不支持的数据类型: {data_type}"}]
  try:
    return handler()
  except Exception as e:
    log.error(f"get_eastmoney_data({data_type}) 执行失败: {e}")
    return [{"error": str(e)}]
# ==================== CLI 测试入口 ====================
if __name__ == "__main__":
  import sys
  print("=" * 60)
  print("东方财富数据爬虫 v1.0 — 功能测试")
  print("=" * 60)
  cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
  if cmd in ("fund", "all"):
    print("\n[测试1] 获取基金净值 — 华夏成长混合(000001)")
    fund_data = get_fund_nav("000001", limit=5)
    print(f"获取到 {len(fund_data)} 条记录")
    for i, item in enumerate(fund_data[:3], 1):
      print(f"  {i}. {item.get('date', '?')} "
                  f"单位净值={item.get('nav', '?')} "
                  f"日涨跌={item.get('daily_return', '?')}%")
  if cmd in ("stock", "all"):
    print("\n[测试2] 获取股票实时行情")
    for code in ["600519", "000001"]:
      quote = get_stock_quote(code)
      if "error" not in quote:
        sign = "+" if quote.get("change_pct", 0) >= 0 else ""
        print(f"  {quote.get('name', code)} "
                      f"最新价={quote.get('price', '?')} "
                      f"涨跌幅={sign}{quote.get('change_pct', '?')}%")
      else:
        print(f"  {code}: {quote.get('error')}")
  if cmd in ("hot", "all"):
    print("\n[测试3] 获取涨幅榜 Top 10")
    hot = get_hot_stocks(rank_type="rise", limit=10)
    for i, item in enumerate(hot[:5], 1):
      print(f"  {i}. {item.get('name', '?')} "
                  f"涨跌幅={item.get('change_pct', '?')}% "
                  f"成交额={item.get('amount', '?')}亿")
  if cmd in ("flow", "all"):
    print("\n[测试4] 获取北向资金流向（近5日）")
    flow = get_northbound_flow(days=5)
    for i, item in enumerate(flow[:5], 1):
      direction = "流入" if item.get("net_inflow", 0) >= 0 else "流出"
      print(f"  {i}. {item.get('date', '?')} "
                  f"净{direction}={abs(item.get('net_inflow', 0)):.2f}亿 "
                  f"成交额={item.get('trade_amount', 0):.2f}亿")
  if cmd in ("dragon", "all"):
    print("\n[测试5] 获取龙虎榜 Top 10")
    dragon = get_dragon_tiger()
    for i, item in enumerate(dragon[:10], 1):
      sign = "+" if item.get("change_pct", 0) >= 0 else ""
      print(f"  {i}. {item.get('name', '?')} "
                  f"涨跌幅={sign}{item.get('change_pct', '?')}% "
                  f"主力净流入={item.get('net_inflow', '?')}亿")
  if cmd in ("sector", "all"):
    print("\n[测试6] 获取行业板块资金流向 Top 5")
    sector_flows = get_all_sector_flows(limit=5)
    for i, item in enumerate(sector_flows, 1):
      direction = "流入" if item.get("main_net_inflow", 0) >= 0 else "流出"
      print(f"  {i}. {item.get('sector_name', '?')} "
                  f"涨跌幅={item.get('change_pct', '?')}% "
                  f"主力{direction}={abs(item.get('main_net_inflow', 0)):.2f}亿")
  if cmd in ("convenience", "all"):
    print("\n[测试7] 便捷入口 get_eastmoney_data()")
    data = get_eastmoney_data("hot_stocks", rank_type="volume", limit=5)
    for i, item in enumerate(data, 1):
      print(f"  {i}. {item.get('name', '?')} 成交量={item.get('volume', '?')}")
  print("\n" + "=" * 60)
  print("测试完成")
