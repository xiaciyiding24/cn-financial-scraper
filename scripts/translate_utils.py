# -*- coding: utf-8 -*-
"翻译工具模块 v12.4.0 (translate_utils.py)"
from __future__ import annotations
import copy
import hashlib
import hmac
import inspect
import json
import os
import re
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional, List, Tuple
from urllib import request as _request
VERSION = "12.4.0"
# ── 金融术语词典（英→中；条数随词表演进，不写死宣传数字）────────────────────
FINANCE_DICT: Dict[str, str] = {
  "Federal Reserve": "美联储",
  "European Central Bank": "欧洲央行",
  "Bank of England": "英格兰银行",
  "monetary policy": "货币政策",
  "quantitative easing": "量化宽松",
  "quantitative tightening": "量化紧缩",
  "interest rate": "利率",
  "federal funds rate": "联邦基金利率",
  "inflation": "通货膨胀",
  "deflation": "通货紧缩",
  "CPI": "消费者物价指数",
  "PPI": "生产者物价指数",
  "GDP": "国内生产总值",
  "PMI": "采购经理人指数",
  "non-farm payrolls": "非农就业数据",
  "unemployment rate": "失业率",
  "balance sheet": "资产负债表",
  "fiscal policy": "财政政策",
  "debt ceiling": "债务上限",
  "yield curve": "收益率曲线",
  "basis point": "基点",
  "bps": "基点",
  "basis points": "基点",
  "bull market": "牛市",
  "bear market": "熊市",
  "correction": "回调",
  "sell-off": "抛售",
  "volatility": "波动率",
  "liquidity": "流动性",
  "market cap": "市值",
  "market capitalization": "市值",
  "P/E ratio": "市盈率",
  "price-to-earnings": "市盈率",
  "P/B ratio": "市净率",
  "EV/EBITDA": "企业价值倍数",
  "dividend yield": "股息率",
  "earnings per share": "每股收益",
  "EPS": "每股收益",
  "return on equity": "净资产收益率",
  "ROE": "净资产收益率",
  "ROA": "总资产收益率",
  "ROIC": "投入资本回报率",
  "free cash flow": "自由现金流",
  "FCF": "自由现金流",
  "EBITDA": "息税折旧摊销前利润",
  "revenue": "营收",
  "net income": "净利润",
  "gross margin": "毛利率",
  "operating margin": "营业利润率",
  "net margin": "净利率",
  "debt-to-equity": "负债权益比",
  "current ratio": "流动比率",
  "quick ratio": "速动比率",
  "equity": "股票/权益",
  "fixed income": "固定收益",
  "treasury bond": "国债",
  "corporate bond": "公司债",
  "high yield bond": "高收益债",
  "investment grade": "投资级",
  "junk bond": "垃圾债",
  "sovereign debt": "主权债务",
  "mortgage-backed security": "抵押贷款支持证券",
  "MBS": "抵押贷款支持证券",
  "asset-backed security": "资产支持证券",
  "ABS": "资产支持证券",
  "collateralized loan obligation": "担保贷款凭证",
  "CLO": "担保贷款凭证",
  "derivative": "衍生品",
  "futures": "期货",
  "options": "期权",
  "swap": "互换",
  "credit default swap": "信用违约互换",
  "CDS": "信用违约互换",
  "ETF": "交易所交易基金",
  "REIT": "房地产投资信托",
  "private equity": "私募股权",
  "venture capital": "风险投资",
  "hedge fund": "对冲基金",
  "mutual fund": "共同基金",
  "pension fund": "养老基金",
  "sovereign wealth fund": "主权财富基金",
  "tier 1 capital": "一级资本",
  "CET1": "核心一级资本",
  "capital adequacy ratio": "资本充足率",
  "non-performing loan": "不良贷款",
  "NPL": "不良贷款",
  "loan loss provision": "贷款损失拨备",
  "net interest margin": "净息差",
  "NIM": "净息差",
  "deposit": "存款",
  "loan": "贷款",
  "mortgage": "按揭贷款",
  "credit risk": "信用风险",
  "market risk": "市场风险",
  "operational risk": "操作风险",
  "stress test": "压力测试",
  "Basel III": "巴塞尔协议III",
  "long": "做多",
  "short": "做空",
  "hedge": "对冲",
  "arbitrage": "套利",
  "alpha": "阿尔法(超额收益)",
  "beta": "贝塔(系统性风险)",
  "Sharpe ratio": "夏普比率",
  "Sortino ratio": "索提诺比率",
  "maximum drawdown": "最大回撤",
  "value at risk": "风险价值",
  "VaR": "风险价值",
  "stop loss": "止损",
  "take profit": "止盈",
  "momentum": "动量",
  "mean reversion": "均值回归",
  "factor investing": "因子投资",
  "risk parity": "风险平价",
  "Chair": "主席",
  "CEO": "首席执行官",
  "CFO": "首席财务官",
  "CIO": "首席投资官",
  "portfolio manager": "投资组合经理",
  "analyst": "分析师",
  "trader": "交易员",
  "board of directors": "董事会",
  "shareholder": "股东",
  "stakeholder": "利益相关方",
  "regulator": "监管机构",
  "rating agency": "评级机构",
  "custodian": "托管行",
  "prime broker": "主经纪商",
  "annual report": "年报",
  "quarterly report": "季报",
  "10-K": "10-K年报",
  "10-Q": "10-Q季报",
  "8-K": "8-K重大事项公告",
  "earnings call": "业绩电话会",
  "guidance": "业绩指引",
  "outlook": "展望",
  "risk factors": "风险因素",
  "MD&A": "管理层讨论与分析",
  "proxy statement": "股东委托书",
  "prospectus": "招股说明书",
  "filing": "申报文件",
  "disclosure": "信息披露",
  "rally": "上涨/反弹",
  "plunge": "暴跌",
  "surge": "飙升",
  "tumble": "大跌",
  "rebound": "反弹/回升",
  "outperform": "跑赢(大盘)",
  "underperform": "跑输(大盘)",
  "downgrade": "下调评级",
  "upgrade": "上调评级",
  "overweight": "超配",
  "underweight": "低配",
  "neutral": "中性",
  "buy": "买入",
  "sell": "卖出",
  "hold": "持有",
  "target price": "目标价",
  "consensus estimate": "一致预期",
  "beat": "好于预期/超出",
  "miss": "不及预期/低于",
  "in line": "符合预期",
  "restructuring": "重组",
  "layoff": "裁员",
  "acquisition": "收购",
  "merger": "合并",
  "IPO": "首次公开发行",
  "SPAC": "特殊目的收购公司",
  "buyback": "回购",
  "stock split": "股票分拆",
  "spin-off": "分拆上市",
  "bankruptcy": "破产",
  "default": "违约",
  "bailout": "救助/纾困",
  "stimulus": "刺激措施",
  "sanction": "制裁",
  "tariff": "关税",
  "trade war": "贸易战",
  "supply chain": "供应链",
  "geopolitical risk": "地缘政治风险",
  "black swan": "黑天鹅",
  "tail risk": "尾部风险",
  "contagion": "传染/蔓延",
  "S&P 500": "标普500指数",
  "Nasdaq": "纳斯达克",
  "Nasdaq Composite": "纳斯达克综合指数",
  "Dow Jones": "道琼斯指数",
  "Dow Jones Industrial Average": "道琼斯工业平均指数",
  "FTSE 100": "富时100指数",
  "Nikkei 225": "日经225指数",
  "Hang Seng Index": "恒生指数",
  "Shanghai Composite Index": "上证综指",
  "CSI 300": "沪深300指数",
  "index": "指数",
  "indices": "指数",
  "Fed": "美联储",
  "ECB": "欧洲央行",
  "IMF": "国际货币基金组织",
  "World Bank": "世界银行",
  "SEC": "美国证券交易委员会",
  "stock exchange": "证券交易所",
}
# ── 术语索引：小写映射 + 常见词形，查找不做线性扫描 ──────────────
_LANGUAGE_ALIASES = {
  "zh": "zh", "zh-cn": "zh", "zh-tw": "zh", "cn": "zh", "chinese": "zh",
  "中文": "zh", "en": "en", "en-us": "en", "en-gb": "en", "english": "en",
  "ja": "ja", "japanese": "ja", "ko": "ko", "korean": "ko",
  "fr": "fr", "french": "fr", "de": "de", "german": "de",
  "es": "es", "spanish": "es", "ru": "ru", "russian": "ru",
}
_PROTECTED_TERMS = ("long-term", "long term", "short-term", "short term",
                    "buy-back", "buy back")
_CACHE_TTL = 3600.0
_CACHE_MAXSIZE = 256
_cache = OrderedDict()
_cache_lock = threading.RLock()
_cache_stats = {"hits": 0, "misses": 0, "expired": 0, "evictions": 0}
def _plural(word: str) -> str:
  word = word.lower()
  if word == "index":
    return "indices"
  if re.search(r"[^aeiou]y$", word):
    return word[:-1] + "ies"
  if re.search(r"(?:s|x|z|ch|sh)$", word):
    return word + "es"
  return word + "s"
def _build_term_index(extra_terms=None) -> Dict[str, str]:
  index = {term.lower(): zh for term, zh in FINANCE_DICT.items()}
  for term, zh in FINANCE_DICT.items():
    parts = term.lower().split()
    plural = " ".join(parts[:-1] + [_plural(parts[-1])])
    index.setdefault(plural, zh)
  for term, zh in (extra_terms or {}).items():
    if isinstance(term, str) and term.strip() and isinstance(zh, str) and zh:
      index[term.strip().lower()] = zh
  return index
def _compile_terms(extra_terms=None):
  index = _build_term_index(extra_terms)
  terms = sorted(set(index) | set(_PROTECTED_TERMS), key=len, reverse=True)
  pattern = r"(?<![a-z0-9_])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![a-z0-9_])"
  return index, re.compile(pattern, re.IGNORECASE)
_TERM_INDEX, _FINANCE_RE = _compile_terms()
def _term_matches(text: str, extra_terms=None) -> List[dict]:
  index, regex = (_TERM_INDEX, _FINANCE_RE) if not extra_terms else _compile_terms(extra_terms)
  matches = []
  for match in regex.finditer(text):
    term = match.group(0)
    lower = term.lower()
    if lower in _PROTECTED_TERMS or lower not in index:
      continue
    if re.match(r"\s*\([^()]*[\u4e00-\u9fff][^()]*\)", text[match.end():]):
      continue
    matches.append({"source": term, "target": index[lower],
                    "start": match.start(), "end": match.end()})
  return matches
def _annotate_terms(text: str, extra_terms=None) -> Tuple[str, List[dict]]:
  matches = _term_matches(text, extra_terms)
  if not matches:
    return text, []
  pieces, cursor = [], 0
  for item in matches:
    pieces.extend((text[cursor:item["start"]],
                   f'{item["source"]}({item["target"]})'))
    cursor = item["end"]
  pieces.append(text[cursor:])
  return "".join(pieces), matches
def translate_financial_terms(text: str) -> str:
  "用内置金融术语词典替换英文术语为中文标注；重复调用不会重复标注。"
  return _annotate_terms(text)[0]
def detect_language(text: str) -> str:
  "轻量离线语言检测，返回 zh/en/ja/ko/fr/de/es/ru/unknown。"
  if not isinstance(text, str) or not text.strip():
    return "unknown"
  scripts = {
    "zh": len(re.findall(r"[\u4e00-\u9fff]", text)),
    "ja": len(re.findall(r"[\u3040-\u30ff]", text)),
    "ko": len(re.findall(r"[\uac00-\ud7af]", text)),
  }
  if scripts["ja"] >= 1:
    return "ja"
  if scripts["ko"] >= 1:
    return "ko"
  script = max(scripts, key=scripts.get)
  if scripts[script] >= 2:
    return script
  if re.search(r"[а-яё]", text, re.I):
    return "ru"
  latin = re.findall(r"[A-Za-zÀ-ÿ]+", text.lower())
  if not latin:
    return "unknown"
  stopwords = {
    "en": {"the", "and", "is", "are", "of", "to", "in", "on", "for", "with"},
    "fr": {"le", "la", "les", "des", "et", "est", "de", "du"},
    "de": {"der", "die", "das", "und", "ist", "den", "von", "mit"},
    "es": {"el", "la", "los", "las", "de", "y", "es", "en"},
  }
  scores = {lang: sum(word in words for word in latin)
            for lang, words in stopwords.items()}
  best = max(scores, key=scores.get)
  if scores[best]:
    return best
  return "en"
def normalize_language(lang: str, allow_auto: bool = False) -> str:
  "规范化语言代码；auto 仅在 allow_auto=True 时保留。"
  if lang is None:
    if allow_auto:
      return "auto"
    raise ValueError("language is required")
  value = str(lang).strip().lower().replace("_", "-")
  if value == "auto":
    if allow_auto:
      return "auto"
    raise ValueError("auto language must be resolved first")
  if value not in _LANGUAGE_ALIASES:
    raise ValueError(f"unsupported language: {value}")
  return _LANGUAGE_ALIASES[value]
class _TranslationError(Exception):
  def __init__(self, code: str, api_code: str = ""):
    super().__init__(code)
    self.code = code
    self.api_code = api_code
def _tencent_translate(text: str, source: str, target: str, timeout: float = 10) -> str:
  secret_id = os.environ.get("TENCENTCLOUD_SECRETID")
  secret_key = os.environ.get("TENCENTCLOUD_SECRETKEY")
  if not (secret_id and secret_key):
    raise _TranslationError("E_NO_CREDENTIALS")
  service, host, action = "tmt", "tmt.tencentcloudapi.com", "TextTranslate"
  version, region = "2018-03-21", "ap-guangzhou"
  timestamp = int(time.time())
  date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))
  payload = json.dumps({"SourceText": text, "Source": source,
                        "Target": target, "ProjectId": 0})
  signed_headers = "content-type;host"
  canonical_headers = f"content-type:application/json; charset=utf-8\nhost:{host}\n"
  hashed_payload = hashlib.sha256(payload.encode("utf-8")).hexdigest()
  canonical_request = ("POST\n/\n\n" + canonical_headers + signed_headers
                       + "\n" + hashed_payload)
  credential_scope = f"{date}/{service}/tc3_request"
  string_to_sign = ("TC3-HMAC-SHA256\n" + str(timestamp) + "\n"
                    + credential_scope + "\n"
                    + hashlib.sha256(canonical_request.encode("utf-8")).hexdigest())
  def _sign(key, msg):
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()
  secret_date = _sign(("TC3" + secret_key).encode("utf-8"), date)
  secret_service = _sign(secret_date, service)
  secret_signing = _sign(secret_service, "tc3_request")
  signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"),
                       hashlib.sha256).hexdigest()
  authorization = (f"TC3-HMAC-SHA256 Credential={secret_id}/{credential_scope}, "
                   f"SignedHeaders={signed_headers}, Signature={signature}")
  req = _request.Request(f"https://{host}", data=payload.encode("utf-8"))
  for key, value in {
    "Authorization": authorization, "Content-Type": "application/json; charset=utf-8",
    "Host": host, "X-TC-Action": action, "X-TC-Version": version,
    "X-TC-Timestamp": str(timestamp), "X-TC-Region": region,
  }.items():
    req.add_header(key, value)
  try:
    with _request.urlopen(req, timeout=timeout) as resp:
      data = json.loads(resp.read().decode("utf-8"))
  except (TimeoutError, OSError) as exc:
    code = "E_TIMEOUT" if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower() else "E_NETWORK"
    raise _TranslationError(code) from None
  except Exception:
    raise _TranslationError("E_API_FAILED") from None
  response = data.get("Response") if isinstance(data, dict) else None
  if isinstance(response, dict) and "Error" in response:
    error = response.get("Error") or {}
    api_code = str(error.get("Code", "")) if isinstance(error, dict) else ""
    api_code = re.sub(r"[^A-Za-z0-9_.-]", "", api_code)[:80]
    raise _TranslationError("E_API_ERROR", api_code)
  if not isinstance(response, dict) or not isinstance(response.get("TargetText"), str):
    raise _TranslationError("E_API_FAILED")
  return response["TargetText"]
def _try_api_translate(text: str, source: str = "en", target: str = "zh") -> Optional[str]:
  "兼容包装：尝试腾讯云 TMT，任何失败均返回 None，不暴露异常或密钥。"
  try:
    return _tencent_translate(text, normalize_language(source),
                              normalize_language(target), timeout=10)
  except (ValueError, _TranslationError):
    return None
def _injected_translate(translator, text: str, source: str, target: str) -> str:
  func = getattr(translator, "translate", translator)
  if not callable(func):
    raise _TranslationError("E_TRANSLATOR_INVALID")
  try:
    params = inspect.signature(func).parameters
  except (TypeError, ValueError):
    params = None
  try:
    if params is None:
      value = func(text, source=source, target=target)
    elif any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
      value = func(text, source=source, target=target)
    else:
      kwargs = {}
      if "source" in params and "target" in params:
        kwargs = {"source": source, "target": target}
      elif "source_lang" in params and "target_lang" in params:
        kwargs = {"source_lang": source, "target_lang": target}
      value = func(text, **kwargs)
  except Exception:
    raise _TranslationError("E_TRANSLATOR_FAILED") from None
  if isinstance(value, dict):
    value = value.get("text", value.get("translation", value.get("target_text")))
  if not isinstance(value, str):
    raise _TranslationError("E_TRANSLATOR_FAILED")
  return value
def _cache_key(provider, source, target, text, extra_terms, translator=None):
  terms = {str(k).lower(): str(v) for k, v in (extra_terms or {}).items()}
  identity = id(translator) if provider == "translator" else None
  raw = json.dumps([provider, source, target, text, terms, identity],
                   ensure_ascii=False, sort_keys=True)
  return hashlib.sha256(raw.encode("utf-8")).hexdigest()
def _prune_cache(now=None):
  now = time.monotonic() if now is None else now
  expired = [key for key, (expires, _) in _cache.items() if expires <= now]
  for key in expired:
    _cache.pop(key, None)
  _cache_stats["expired"] += len(expired)
  while len(_cache) > _CACHE_MAXSIZE:
    _cache.popitem(last=False)
    _cache_stats["evictions"] += 1
def clear_translation_cache() -> None:
  "清空进程内翻译缓存及统计。"
  with _cache_lock:
    _cache.clear()
    for key in _cache_stats:
      _cache_stats[key] = 0
def translation_cache_info() -> dict:
  "返回安全的缓存统计，不包含原文或密钥。"
  with _cache_lock:
    _prune_cache()
    return {"size": len(_cache), "maxsize": _CACHE_MAXSIZE,
            "ttl": _CACHE_TTL, **_cache_stats}
def _result(text, source_lang, target_lang, mode, provider, translated,
            complete, cached=False, error_code="", terms=None, api_code=""):
  return {
    "text": translated, "translation": translated, "source_text": text,
    "source_lang": source_lang, "target_lang": target_lang,
    "detected_language": detect_language(text), "mode": mode,
    "provider": provider, "complete": complete, "cached": cached,
    "error_code": error_code, "terms": terms or [], "api_error_code": api_code,
    "ok": complete,
  }
def translate_text(text: str, source_lang: str = "auto", target_lang: str = "zh",
                   mode: str = "auto", translator=None, extra_terms=None,
                   use_cache: bool = True, timeout: float = 10,
                   fallback: bool = True) -> dict:
  "翻译单段文本；terms 只做术语标注，auto 才优先使用注入翻译器或腾讯 TMT。"
  modes = {"none", "terms", "api", "auto"}
  if mode not in modes:
    raise ValueError(f"unsupported translation mode: {mode}")
  source = normalize_language(source_lang, allow_auto=True)
  target = normalize_language(target_lang)
  detected = detect_language(text)
  source = detected if source == "auto" else source
  if source == "unknown":
    source = "en"
  if not isinstance(text, str):
    return _result(str(text), source, target, mode, "none", str(text), False,
                   error_code="E_BAD_TEXT")
  if mode == "none":
    return _result(text, source, target, mode, "none", text, True)
  if mode == "terms":
    if target != "zh":
      return _result(text, source, target, mode, "glossary", text, False,
                     error_code="E_TERMS_TARGET_ZH")
    translated, terms = _annotate_terms(text, extra_terms)
    return _result(text, source, target, mode, "glossary", translated, False,
                   terms=terms)
  if not text.strip() or source == target:
    return _result(text, source, target, mode, "none", text, True)
  provider = "translator" if translator is not None else "tencent"
  cache_key = _cache_key(provider, source, target, text, extra_terms, translator)
  if use_cache:
    with _cache_lock:
      _prune_cache()
      entry = _cache.get(cache_key)
      if entry is not None:
        _cache.move_to_end(cache_key)
        _cache_stats["hits"] += 1
        result = copy.deepcopy(entry[1])
        result["cached"] = True
        return result
      _cache_stats["misses"] += 1
  try:
    if translator is not None:
      translated = _injected_translate(translator, text, source, target)
    else:
      if not (os.environ.get("TENCENTCLOUD_SECRETID")
              and os.environ.get("TENCENTCLOUD_SECRETKEY")):
        raise _TranslationError("E_NO_CREDENTIALS")
      translated = _tencent_translate(text, source, target, timeout=timeout)
    result = _result(text, source, target, mode, provider, translated, True)
  except _TranslationError as exc:
    api_code = exc.api_code
    if fallback:
      translated, terms = _annotate_terms(text, extra_terms)
      result = _result(text, source, target, mode, "glossary", translated, False,
                       error_code=exc.code, terms=terms, api_code=api_code)
    else:
      result = _result(text, source, target, mode, provider, text, False,
                       error_code=exc.code, api_code=api_code)
  except Exception:
    code = "E_TRANSLATOR_FAILED" if translator is not None else "E_API_FAILED"
    if fallback:
      translated, terms = _annotate_terms(text, extra_terms)
      result = _result(text, source, target, mode, "glossary", translated, False,
                       error_code=code, terms=terms)
    else:
      result = _result(text, source, target, mode, provider, text, False, error_code=code)
  if use_cache and result["complete"] and result["provider"] in {"translator", "tencent"}:
    with _cache_lock:
      _prune_cache()
      _cache[cache_key] = (time.monotonic() + _CACHE_TTL, copy.deepcopy(result))
      _cache.move_to_end(cache_key)
      while len(_cache) > _CACHE_MAXSIZE:
        _cache.popitem(last=False)
        _cache_stats["evictions"] += 1
  return result
def translate_batch(texts, source_lang: str = "auto", target_lang: str = "zh",
                    mode: str = "auto", translator=None, extra_terms=None,
                    use_cache: bool = True, timeout: float = 10,
                    fallback: bool = True, workers: int = 4) -> List[dict]:
  "并发翻译并保持输入顺序；线程数至少为 1。"
  if not isinstance(workers, int) or workers < 1:
    raise ValueError("workers must be a positive integer")
  values = list(texts)
  if not values:
    return []
  def _one(text):
    return translate_text(text, source_lang=source_lang, target_lang=target_lang,
                          mode=mode, translator=translator, extra_terms=extra_terms,
                          use_cache=use_cache, timeout=timeout, fallback=fallback)
  if workers == 1:
    return [_one(text) for text in values]
  with ThreadPoolExecutor(max_workers=workers) as pool:
    return list(pool.map(_one, values))
def translate_records(records, target_lang: str = "zh",
                      fields: Tuple[str, ...] = ("title", "summary", "content"),
                      mode: str = "auto", translator=None, extra_terms=None,
                      use_cache: bool = True) -> List[dict]:
  "返回记录副本并添加目标语言字段与 _translation 元数据，不原地修改输入。"
  target = normalize_language(target_lang)
  suffix = "zh" if target == "zh" else target
  output = copy.deepcopy(list(records))
  jobs, locations = [], []
  for row_index, row in enumerate(output):
    for field in fields:
      value = row.get(field)
      if isinstance(value, str) and value.strip():
        locations.append((row_index, field))
        jobs.append(value)
  translations = translate_batch(jobs, target_lang=target, mode=mode,
                                 translator=translator, extra_terms=extra_terms,
                                 use_cache=use_cache) if jobs else []
  metadata = [dict() for _ in output]
  for (row_index, field), item in zip(locations, translations):
    output[row_index][f"{field}_{suffix}"] = item["text"]
    meta = {key: value for key, value in item.items() if key != "source_text"}
    metadata[row_index][field] = meta
  for row, fields_meta in zip(output, metadata):
    row["_translation"] = {
      "target_lang": target, "mode": mode, "fields": fields_meta,
      "provider": (next(iter(fields_meta.values()))["provider"]
                   if fields_meta and len({m["provider"] for m in fields_meta.values()}) == 1
                   else ("mixed" if fields_meta else "none")),
      "complete": all(m["complete"] for m in fields_meta.values()),
      "error_code": next((m["error_code"] for m in fields_meta.values()
                          if m["error_code"]), ""),
    }
  return output
def quick_translate(text: str, mode: str = "terms") -> str:
  "兼容快速入口；api/auto 失败时明确使用术语标注。"
  if mode == "none":
    return text
  if mode == "terms":
    return translate_financial_terms(text)
  if mode in {"api", "auto"}:
    return translate_text(text, mode=mode)["text"]
  raise ValueError(f"unsupported translation mode: {mode}")
def _translation_meta(item):
  return {key: value for key, value in item.items() if key != "source_text"}
def translate_page_result(result: dict, mode: str = "terms", target_lang: str = "zh",
                          translator=None, extra_terms=None, use_cache: bool = True,
                          timeout: float = 10, fallback: bool = True) -> dict:
  "原地翻译顶层 title/summary/content/meta_description 及 core 同名字段。"
  if not isinstance(result, dict):
    raise TypeError("result must be a dict")
  if mode not in {"none", "terms", "api", "auto"}:
    raise ValueError(f"unsupported translation mode: {mode}")
  target = normalize_language(target_lang)
  suffix = "zh" if target == "zh" else target
  jobs, locations = [], []
  groups = [(result, ("title", "summary", "content", "meta_description"), "")]
  if isinstance(result.get("core"), dict):
    groups.append((result["core"], ("title", "summary", "content"), "core."))
  for container, fields, prefix in groups:
    for field in fields:
      value = container.get(field)
      if isinstance(value, str) and value.strip():
        locations.append((container, field, prefix + field))
        jobs.append(value)
  translations = (translate_batch(jobs, target_lang=target, mode=mode,
                                  translator=translator, extra_terms=extra_terms,
                                  use_cache=use_cache, timeout=timeout, fallback=fallback)
                  if jobs else [])
  fields_meta = {}
  for (container, field, label), item in zip(locations, translations):
    container[f"{field}_{suffix}"] = item["text"]
    fields_meta[label] = _translation_meta(item)
  providers = {meta["provider"] for meta in fields_meta.values()}
  result["_translation"] = {
    "mode": mode, "target_lang": target, "fields": fields_meta,
    "provider": next(iter(providers)) if len(providers) == 1 else ("mixed" if providers else "none"),
    "complete": all(meta["complete"] for meta in fields_meta.values()),
    "error_code": next((meta["error_code"] for meta in fields_meta.values()
                        if meta["error_code"]), ""),
  }
  return result
def self_check() -> dict:
  "离线自检术语边界、幂等、缓存与注入翻译器，不访问网络。"
  checks = []
  def _check(name, func):
    try:
      func()
      checks.append({"name": name, "ok": True})
    except Exception as exc:
      checks.append({"name": name, "ok": False, "error": type(exc).__name__})
  def _terms():
    marked = translate_financial_terms("GDP grew; analysts expect basis points.")
    assert "GDP(国内生产总值)" in marked and "analysts(分析师)" in marked
    assert translate_financial_terms(marked) == marked
  def _boundaries():
    marked = translate_financial_terms("Long-term short-term buy-back GDP.")
    assert "做多" not in marked and "做空" not in marked and "买入" not in marked
    assert "GDP(国内生产总值)" in marked
  def _languages():
    assert detect_language("中文文本") == "zh"
    assert detect_language("The market and the economy") == "en"
    assert normalize_language("zh_CN") == "zh"
    assert normalize_language("auto", allow_auto=True) == "auto"
  def _translation():
    clear_translation_cache()
    calls = []
    def translator(text, source, target):
      calls.append((source, target))
      return "译文"
    first = translate_text("hello", translator=translator)
    second = translate_text("hello", translator=translator)
    assert first["complete"] and first["provider"] == "translator"
    assert not first["cached"] and second["cached"] and len(calls) == 1
    assert translation_cache_info()["hits"] == 1
  def _failure():
    def broken(text, source, target):
      raise RuntimeError("secret must not leak")
    item = translate_text("GDP", translator=broken, mode="auto")
    assert not item["complete"] and item["provider"] == "glossary"
    assert item["error_code"] and "secret" not in repr(item)
  for name, func in (("terms", _terms), ("boundaries", _boundaries),
                     ("languages", _languages), ("translation_cache", _translation),
                     ("failure_fallback", _failure)):
    _check(name, func)
  clear_translation_cache()
  failed = [item["name"] for item in checks if not item["ok"]]
  return {"ok": not failed, "checks": checks, "failed": failed}
if __name__ == "__main__":
  sample = (
    "The Federal Reserve raised interest rates by 25 basis points. "
    "The S&P 500 rallied on strong GDP growth. "
    "Analysts expect Q2 earnings to beat consensus estimates."
  )
  print("原文:", sample)
  print()
  print("术语标注:", translate_financial_terms(sample))
