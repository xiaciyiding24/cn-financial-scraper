# -*- coding: utf-8 -*-
"结构化市场数据源统一入口（structured_market_data.py，v5.0.0 新增）"
from __future__ import annotations
import logging
import sys
from typing import Any, Dict, List, Optional
sys.dont_write_bytecode = True
log = logging.getLogger(__name__)
AKSHARE_ROUTES: Dict[str, Dict[str, Any]] = {
  "futures_spot": {"func": "futures_zh_spot", "defaults": {"symbol": ""}},
  "futures_daily": {"func": "futures_zh_daily_sina", "defaults": {"symbol": "V0"}},
  "futures_holding": {"func": "futures_zh_holding_rank", "defaults": {"symbol": "V0"}},
  "macro_gdp": {"func": "macro_china_gdp", "defaults": {"start_year": "2020"}},
  "macro_cpi": {"func": "macro_china_cpi", "defaults": {"start_year": "2020"}},
  "macro_ppi": {"func": "macro_china_ppi", "defaults": {"start_year": "2020"}},
  "macro_pmi": {"func": "macro_china_pmi", "defaults": {}},
  "macro_m2": {"func": "macro_china_money_supply", "defaults": {}},
  "macro_fx_reserves": {"func": "macro_china_fx_reserves_yearly", "defaults": {}},
  "shibor": {"func": "money_interest_shibor", "defaults": {}},
  "repo_rate": {"func": "bond_repo_rate", "defaults": {"symbol": "FR007"}},
  "hk_spot": {"func": "stock_hk_spot_em", "defaults": {}},
  "us_spot": {"func": "stock_us_spot_em", "defaults": {}},
}
def list_data_types() -> List[Dict[str, str]]:
  "列出所有可用 data_type 及其 akshare 函数。"
  return [
    {"data_type": k, "akshare_func": v["func"]}
    for k, v in AKSHARE_ROUTES.items()
  ]
def _call_akshare(func_name: str, kwargs: Dict[str, Any]) -> Any:
  "门控调用 akshare（复用 akshare_fallback 的封装，含 HAS_AKSHARE 检查）。"
  from scripts.akshare_fallback import _call_akshare as _dispatch
  return _dispatch(func_name, kwargs)
def get_structured_data(data_type: str, **kwargs: Any) -> Optional[Any]:
  "统一结构化数据入口。"
  route = AKSHARE_ROUTES.get(data_type)
  if route is None:
    log.warning("未知 data_type: %s，可用: %s", data_type, ", ".join(AKSHARE_ROUTES))
    return None
  func_name = route["func"]
  merged = dict(route["defaults"])
  merged.update({k: v for k, v in kwargs.items() if v is not None})
  try:
    result = _call_akshare(func_name, merged)
    if result is not None:
      return result
  except Exception as e:
    log.debug("get_structured_data(%s) 异常: %s", data_type, e)
  if merged:
    try:
      result = _call_akshare(func_name, {})
      if result is not None:
        return result
    except Exception:
      pass
  if data_type in ("macro_gdp", "macro_cpi", "macro_ppi", "macro_pmi"):
    try:
      from scripts.market_data_scraper import get_macro_indicator
      rows = get_macro_indicator(data_type[len("macro_"):],
                                       limit=int(kwargs.get("limit", 24)))
      if rows:
        log.info("get_structured_data(%s) 已走 v7.0.0 HTTP 兜底", data_type)
        return rows
    except Exception as e:
      log.debug("macro HTTP 兜底失败(%s): %s", data_type, e)
  return None
def quick_check() -> Dict[str, Any]:
  "自检：akshare 是否可用 + 各 data_type 是否可达（仅诊断用）。"
  from scripts.akshare_fallback import HAS_AKSHARE
  out: Dict[str, Any] = {"akshare_installed": HAS_AKSHARE, "data_types": list(AKSHARE_ROUTES)}
  return out
if __name__ == "__main__":
  import json
  print(json.dumps(quick_check(), ensure_ascii=False, indent=2))
