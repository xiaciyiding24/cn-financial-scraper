# -*- coding: utf-8 -*-
"akshare 数据源适配器（akshare_fallback.py，v4.9.0 新增）"
from __future__ import annotations
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
log = logging.getLogger(__name__)
def _has_akshare() -> bool:
  try:
    import akshare
    return True
  except ImportError:
    return False
HAS_AKSHARE = _has_akshare()
def _call_primary(module_path: str, func_name: str, kwargs: Dict[str, Any]) -> Any:
  "尝试调用原爬虫模块。"
  import importlib
  try:
    if module_path.startswith("scripts."):
      mod = importlib.import_module(module_path)
    else:
      try:
        mod = importlib.import_module(f"scripts.{module_path}")
      except ImportError:
        mod = importlib.import_module(module_path)
    func = getattr(mod, func_name)
    return func(**kwargs)
  except Exception as e:
    log.debug(f"primary 调用失败 {module_path}.{func_name}: {e}")
    return None
def _call_akshare(func_name: str, kwargs: Optional[Dict[str, Any]] = None) -> Any:
  "调用 akshare 函数。"
  if not HAS_AKSHARE:
    log.debug("akshare 未安装，跳过 fallback")
    return None
  kwargs = kwargs or {}
  try:
    import akshare as ak
    func = getattr(ak, func_name)
    return func(**kwargs)
  except Exception as e:
    log.debug(f"akshare.{func_name} 调用失败: {e}")
    return None
def fetch_with_fallback(primary: Tuple[str, str, Dict[str, Any]],
                         fallback: Optional[Tuple[str, str, Dict[str, Any]]] = None,
                         mock: Optional[List[Dict[str, Any]]] = None,
                         data_validator: Optional[Callable[[Any], bool]] = None) -> Any:
  "统一数据源路由：primary → fallback → mock。"
  module_path, func_name, kwargs = primary
  primary_result = _call_primary(module_path, func_name, kwargs)
  if data_validator:
    try:
      if data_validator(primary_result):
        return primary_result
    except Exception as e:
      log.debug(f"data_validator 异常: {e}")
  elif primary_result is not None:
    return primary_result
  if fallback is not None:
    ftype, fname, fkwargs = fallback
    if ftype == "akshare":
      fallback_result = _call_akshare(fname, fkwargs)
    elif ftype == "module":
      fallback_result = _call_primary(fname.split(".")[0], fname.split(".")[1], fkwargs)
    else:
      log.warning(f"未知 fallback 类型: {ftype}")
      fallback_result = None
    if fallback_result is not None:
      log.info(f"fallback 成功: {ftype}.{fname}")
      return fallback_result
  if mock is not None:
    log.info("返回 mock 数据")
    return mock
  return None
# ============================================================================
# ============================================================================
def akshare_to_records(result: Any, record_map: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, Any]]:
  "把 akshare 返回结果（DataFrame/list）归一化为 list[dict]，并按字段映射重命名。"
  if result is None:
    return []
  if hasattr(result, "to_dict"):
    try:
      result = result.to_dict("records")
    except Exception:
      return []
  if not isinstance(result, list):
    return []
  if not record_map:
    return [dict(r) for r in result if isinstance(r, dict)]
  out = []
  for row in result:
    if not isinstance(row, dict):
      continue
    rec = {}
    for key, sources in record_map.items():
      rec[key] = next((row[s] for s in sources if s in row), "")
    out.append(rec)
  return out
def fallback_akshare(func_name: str,
                     kwargs: Optional[Dict[str, Any]] = None,
                     record_map: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, Any]]:
  "站点 scraper 的兜底入口：直接调用 akshare 函数并归一化为 list[dict]。"
  result = _call_akshare(func_name, kwargs or {})
  return akshare_to_records(result, record_map)
# ============================================================================
# ============================================================================
def fetch_cls_hot_articles(limit: int = 10):
  "财联社热门文章（primary: cls_scraper → fallback: akshare → mock）。"
  from scripts.cls_scraper import get_hot_articles as _primary
  def _validate(data):
    return isinstance(data, list) and len(data) > 0
  return fetch_with_fallback(
    primary=("cls_scraper", "get_hot_articles", {"limit": limit}),
    fallback=("akshare", "news_economic_cls", {"limit": limit}),
    mock=[],
    data_validator=_validate,
  )
def fetch_sina_realtime(stock_codes: List[str]):
  "新浪实时行情（primary: sina_scraper → fallback: akshare → mock）。"
  from scripts.sina_scraper import get_realtime_quote as _primary
  def _validate(data):
    return isinstance(data, dict) and len(data) > 0
  return fetch_with_fallback(
    primary=("sina_scraper", "get_realtime_quote", {"stock_codes": stock_codes}),
    fallback=("akshare", "stock_zh_a_spot", {}),
    mock={},
    data_validator=_validate,
  )
def fetch_jisilu_convertible_bonds(page: int = 1, page_size: int = 50):
  "集思录可转债列表（primary → fallback akshare → mock）。"
  from scripts.jisilu_scraper import get_convertible_bonds as _primary
  def _validate(data):
    return isinstance(data, list) and len(data) > 0
  return fetch_with_fallback(
    primary=("jisilu_scraper", "get_convertible_bonds",
                 {"page": page, "page_size": page_size}),
    fallback=("akshare", "bond_zh_hs_cov", {}),
    mock=[],
    data_validator=_validate,
  )
def fetch_wallstreetcn_live():
  "华尔街见闻直播（primary → fallback akshare → mock）。"
  from scripts.wallstreetcn_scraper import get_live_news as _primary
  def _validate(data):
    return isinstance(data, list) and len(data) > 0
  return fetch_with_fallback(
    primary=("wallstreetcn_scraper", "get_live_news", {}),
    fallback=("akshare", "news_economic_baidu", {}),
    mock=[],
    data_validator=_validate,
  )
# ============================================================================
# ============================================================================
def self_check() -> Dict[str, Any]:
  "返回数据源健康度自检报告。"
  return {
    "akshare_installed": HAS_AKSHARE,
    "primary_modules": [
      "cls_scraper", "sina_scraper", "jisilu_scraper",
      "wallstreetcn_scraper", "eastmoney_scraper", "cninfo_scraper",
    ],
    "fallback_strategy": "akshare (zero-token, free, A股最全)",
  }
if __name__ == "__main__":
  import json
  print(json.dumps(self_check(), ensure_ascii=False, indent=2))
  if HAS_AKSHARE:
    print("\n✅ akshare 已安装，可作为 fallback 数据源")
  else:
    print("\n⚠️ akshare 未安装，建议 `pip install akshare` 以启用 fallback")
    print("   pip install akshare --upgrade  # ≥1.12.0")
