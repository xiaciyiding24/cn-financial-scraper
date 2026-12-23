# -*- coding: utf-8 -*-
"统计严谨性分析引擎（v12.1.0 新增）。"
from __future__ import annotations
import json
import math
import re
import statistics
import time
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
__all__ = [
  "WILSON_Z", "ANOMALY_Z", "MIN_TREND_BUCKETS", "METHODS",
  "wilson_interval", "mann_kendall", "sen_slope", "robust_zscores",
  "two_proportion_z_test", "detect_language", "infer_sentiment",
  "normalize_record", "analyze_records",
  "render_analysis_markdown", "self_check",
]
WILSON_Z = 1.96
ANOMALY_Z = 3.5
MIN_TREND_BUCKETS = 4
ALPHA = 0.05
METHODS: List[str] = [
  "去重：先按 URL，再按（来源，标题）完全相同；只删完全重复，不做模糊合并",
  "比例估计：Wilson 95% 置信区间（二项分布正态近似，分母为有效样本）",
  "趋势：Mann-Kendall 检验（结值校正，p<0.05 判显著）+ Sen 斜率（中位成对斜率）",
  "异常：稳健 z-score（0.6745×离差/MAD，|z|>=3.5 记为异常）",
  "两期比例对比：两比例 z 检验（合并方差，双侧 p 值）",
  "关键词：优先复用 analysis_enhanced.extract_keywords，不可用时降级为中文 bigram 词频",
  "情感推断：仅显式启用时使用中英文规则词典，记录命中词与否定反转，不替代人工标注",
]
_STOP_CHARS = set("的了在是我有和就不人都一上也很到说要去你他会着没看好自己这那把"
                  "它为与及或等被让此由于因所该并其之而但如则于")
_RE_ZH_RUN = re.compile(r"[\u4e00-\u9fff]+")
_RE_EN_WORD = re.compile(r"[A-Za-z]{2,}")
_SENTIMENT_ALIASES = {
  "positive": "positive", "pos": "positive", "p": "positive",
  "正面": "positive", "积极": "positive", "利好": "positive", "乐观": "positive",
  "negative": "negative", "neg": "negative", "n": "negative",
  "负面": "negative", "消极": "negative", "利空": "negative", "悲观": "negative",
  "neutral": "neutral", "neut": "neutral", "中性": "neutral", "中立": "neutral",
}
_POS_WORDS = {
  "growth", "grew", "rise", "rose", "rising", "gain", "gained", "improve",
  "improved", "strong", "beat", "beats", "exceed", "exceeded", "boost",
  "bullish", "upside", "profit", "profitable", "recover", "recovery",
  "增长", "上升", "上涨", "改善", "强劲", "利好", "乐观", "盈利", "扭亏",
  "超预期", "获批", "增持", "回购",
}
_NEG_WORDS = {
  "decline", "declined", "fall", "fell", "falling", "drop", "dropped",
  "loss", "losses", "weak", "miss", "missed", "below", "cut", "downgrade",
  "bearish", "downside", "risk", "lawsuit", "default", "bankruptcy",
  "下降", "下跌", "下滑", "减弱", "疲软", "利空", "悲观", "亏损", "违约",
  "处罚", "诉讼", "不及预期", "减持",
}
_NEGATIONS = {"not", "no", "never", "without", "hardly", "不", "未", "无", "没有", "并非", "难以"}
def detect_language(text: Any) -> str:
  "轻量语言识别：zh/en/ja/ko/ru/mixed/unknown；只作路由，不做语言鉴定。"
  value = str(text or "")
  cjk = len(re.findall(r"[\u4e00-\u9fff]", value))
  kana = len(re.findall(r"[\u3040-\u30ff]", value))
  hangul = len(re.findall(r"[\uac00-\ud7af]", value))
  cyrillic = len(re.findall(r"[\u0400-\u04ff]", value))
  latin = len(re.findall(r"[A-Za-z]", value))
  counts = {"zh": cjk + kana, "ko": hangul, "ru": cyrillic, "en": latin}
  if kana:
    counts["ja"] = kana
    counts["zh"] = cjk
  present = [(k, v) for k, v in counts.items() if v > 0]
  if not present:
    return "unknown"
  present.sort(key=lambda item: -item[1])
  top, second = present[0], (present[1] if len(present) > 1 else ("", 0))
  if second[1] / max(1, sum(v for _, v in present)) >= 0.2:
    return "mixed"
  return top[0]
def infer_sentiment(text: Any, lang: str = "auto") -> Dict[str, Any]:
  "显式启用的规则情感推断；返回命中词、分数与否定反转证据。"
  value = str(text or "").strip()
  language = detect_language(value) if lang in ("", "auto", None) else str(lang)
  if not value:
    return {"sentiment": "unknown", "score": 0, "confidence": "low",
            "method": "rule_based", "language": language, "evidence": []}
  tokens = re.findall(r"[A-Za-z]+|[\u4e00-\u9fff]+", value.lower())
  positive: List[str] = []
  negative: List[str] = []
  for index, token in enumerate(tokens):
    candidates = [token]
    if len(token) > 4:
      candidates += [token.rstrip("s"), token[:-2] if token.endswith("ed") else token,
                     token[:-3] if token.endswith("ing") else token]
    hit = next((w for w in candidates if w in _POS_WORDS or w in _NEG_WORDS), "")
    if not hit:
      continue
    negated = any(n in tokens[max(0, index - 3):index] for n in _NEGATIONS)
    target = negative if (hit in _NEG_WORDS) != negated else positive
    target.append(hit)
  score = len(positive) - len(negative)
  sentiment = "positive" if score > 0 else "negative" if score < 0 else "unknown"
  confidence = "medium" if abs(score) >= 2 else "low"
  return {"sentiment": sentiment, "score": score, "confidence": confidence,
          "method": "rule_based", "language": language,
          "evidence": [f"+{w}" for w in positive] + [f"-{w}" for w in negative]}
_infer_sentiment_rule = infer_sentiment
# ============================================================================
# ============================================================================
def _clamp_count(k: Any, n: Any) -> Tuple[int, int]:
  "把 (k, n) 收敛成非负整数，并保证 0 <= k <= n。"
  try:
    ni = int(n)
  except (TypeError, ValueError):
    ni = 0
  try:
    ki = int(k)
  except (TypeError, ValueError):
    ki = 0
  ni = max(0, ni)
  return max(0, min(ki, ni)), ni
def wilson_interval(k: Any, n: Any, z: float = WILSON_Z) -> Dict[str, float]:
  "Wilson 比例置信区间。"
  ki, ni = _clamp_count(k, n)
  if ni <= 0:
    return {"low": 0.0, "high": 0.0, "point": 0.0}
  try:
    zz = float(z)
  except (TypeError, ValueError):
    zz = WILSON_Z
  zz = abs(zz) or WILSON_Z
  p = ki / ni
  denom = 1.0 + zz * zz / ni
  center = (p + zz * zz / (2.0 * ni)) / denom
  margin = zz * math.sqrt(p * (1.0 - p) / ni + zz * zz / (4.0 * ni * ni)) / denom
  return {
    "low": round(max(0.0, center - margin), 6),
    "high": round(min(1.0, center + margin), 6),
    "point": round(p, 6),
  }
def mann_kendall(values: Sequence[Any]) -> Dict[str, Any]:
  "Mann-Kendall 单调趋势检验（结值校正，双侧正态近似）。"
  try:
    vals = [float(v) for v in values]
  except (TypeError, ValueError):
    vals = []
  n = len(vals)
  if n < 3:
    return {"n": n, "s": 0, "z": 0.0, "p_value": 1.0,
        "trend": "insufficient_data"}
  s = 0
  for i in range(n - 1):
    vi = vals[i]
    for j in range(i + 1, n):
      diff = vals[j] - vi
      if diff > 0:
        s += 1
      elif diff < 0:
        s -= 1
  tie_term = 0.0
  for _, count in Counter(vals).items():
    if count > 1:
      tie_term += count * (count - 1) * (2 * count + 5)
  var = (n * (n - 1) * (2 * n + 5) - tie_term) / 18.0
  if var <= 0:
    z = 0.0
  elif s > 0:
    z = (s - 1) / math.sqrt(var)
  elif s < 0:
    z = (s + 1) / math.sqrt(var)
  else:
    z = 0.0
  p_value = math.erfc(abs(z) / math.sqrt(2.0))
  if p_value < ALPHA and s > 0:
    trend = "rising"
  elif p_value < ALPHA and s < 0:
    trend = "falling"
  else:
    trend = "no_trend"
  return {
    "n": n,
    "s": s,
    "z": round(z, 6),
    "p_value": round(p_value, 6),
    "trend": trend,
  }
def sen_slope(points: Sequence[Sequence[Any]]) -> Dict[str, Any]:
  "Sen 斜率（中位成对斜率），对离群点稳健。"
  xs: List[float] = []
  ys: List[float] = []
  for item in points or []:
    try:
      x, y = item[0], item[1]
      xs.append(float(x))
      ys.append(float(y))
    except (TypeError, IndexError, ValueError):
      continue
  n = len(xs)
  if n == 0:
    return {"n": 0, "slope": 0.0, "intercept": 0.0}
  if n == 1:
    return {"n": 1, "slope": 0.0, "intercept": round(ys[0], 6)}
  slopes: List[float] = []
  for i in range(n - 1):
    for j in range(i + 1, n):
      dx = xs[j] - xs[i]
      if abs(dx) < 1e-12:
        continue
      slopes.append((ys[j] - ys[i]) / dx)
  if not slopes:
    return {"n": n, "slope": 0.0, "intercept": round(statistics.median(ys), 6)}
  slope = statistics.median(slopes)
  intercept = statistics.median(ys) - slope * statistics.median(xs)
  return {"n": n, "slope": round(slope, 6), "intercept": round(intercept, 6)}
def robust_zscores(values: Sequence[Any]) -> List[float]:
  "稳健 z-score：0.6745 × (x − median) / MAD。"
  vals: List[float] = []
  for v in values or []:
    try:
      vals.append(float(v))
    except (TypeError, ValueError):
      vals.append(0.0)
  n = len(vals)
  if n == 0:
    return []
  med = statistics.median(vals)
  mad = statistics.median([abs(v - med) for v in vals])
  if mad <= 1e-12:
    if max(vals) == min(vals):
      return [0.0] * n
    mean_ad = statistics.mean(abs(v - med) for v in vals)
    scale = mean_ad * 1.2533
    if scale <= 1e-12:
      scale = statistics.pstdev(vals)
    if scale <= 1e-12:
      return [0.0] * n
    return [round((v - med) / scale, 6) for v in vals]
  return [round(0.6745 * (v - med) / mad, 6) for v in vals]
def two_proportion_z_test(k1: Any, n1: Any, k2: Any, n2: Any) -> Dict[str, Any]:
  "两比例 z 检验（合并方差，双侧）。"
  a, na = _clamp_count(k1, n1)
  b, nb = _clamp_count(k2, n2)
  p1 = a / na if na else 0.0
  p2 = b / nb if nb else 0.0
  diff = p1 - p2
  if na <= 0 or nb <= 0:
    return {"z": 0.0, "p_value": 1.0, "diff": round(diff, 6),
        "significant": False}
  pooled = (a + b) / (na + nb)
  denom = math.sqrt(pooled * (1.0 - pooled) * (1.0 / na + 1.0 / nb))
  if denom <= 1e-12:
    return {"z": 0.0, "p_value": 1.0, "diff": round(diff, 6),
        "significant": False}
  z = diff / denom
  p_value = math.erfc(abs(z) / math.sqrt(2.0))
  return {
    "z": round(z, 6),
    "p_value": round(p_value, 6),
    "diff": round(diff, 6),
    "significant": bool(p_value < ALPHA),
  }
# ============================================================================
# ============================================================================
def _text_of(value: Any) -> str:
  "任意值 → 去首尾空白的字符串；None/容器类给空串。"
  if value is None:
    return ""
  if isinstance(value, str):
    return value.strip()
  if isinstance(value, (list, tuple, set, dict)):
    return ""
  if isinstance(value, bool):
    return ""
  return str(value).strip()
def _first_present(record: Dict[str, Any], names: Sequence[str]) -> Any:
  "按别名顺序取第一个非空字段。"
  for name in names:
    if name not in record:
      continue
    value = record.get(name)
    if value is None:
      continue
    if isinstance(value, str) and not value.strip():
      continue
    return value
  return None
def _canon_sentiment(value: Any) -> str:
  "情感标签归一：中英文别名 → positive/neutral/negative；缺失 → unknown。"
  text = _text_of(value).lower()
  if not text:
    return "unknown"
  return _SENTIMENT_ALIASES.get(text, "unknown")
def normalize_record(record: Dict[str, Any]) -> Dict[str, str]:
  "把各 scraper 的异构字段收敛成规范记录；优先使用中文译文字段并保留原文引用。"
  if not isinstance(record, dict):
    record = {}
  original_title = _text_of(_first_present(record, ("title", "标题", "headline", "name")))
  title = _text_of(_first_present(record, ("title_zh", "标题_zh", "title", "标题", "headline", "name")))
  summary = _text_of(_first_present(
    record, ("summary_zh", "摘要_zh", "summary", "摘要", "abstract", "description_zh", "description", "desc")))
  content = _text_of(_first_present(
    record, ("content_zh", "正文_zh", "content", "正文", "body", "text", "article")))
  source = _text_of(_first_present(
    record, ("source", "source_name", "来源", "media", "site", "channel")))
  ts_raw = _first_present(record, (
    "publish_time", "published_at", "pub_time", "published", "fetch_time",
    "time", "date", "datetime", "ts", "发布时间", "时间", "日期"))
  url = _text_of(_first_present(
    record, ("url", "link", "链接", "href", "web_url")))
  sentiment = _canon_sentiment(_first_present(
    record, ("sentiment", "sentiment_label", "情感", "情绪", "polarity", "tone")))
  severity = _text_of(_first_present(
    record, ("severity", "严重程度", "level", "importance", "risk_level")))
  translation = record.get("_translation") if isinstance(record.get("_translation"), dict) else {}
  translation_status = str(translation.get("status") or ("ok" if translation.get("ok") else ""))
  if not translation_status and any(k in record for k in ("title_zh", "summary_zh", "content_zh")):
    translation_status = "available"
  language = _text_of(record.get("language")) or detect_language(" ".join([title, summary, content]))
  return {
    "title": title,
    "original_title": original_title,
    "summary": summary,
    "content": content,
    "source": source,
    "publish_time": _text_of(ts_raw),
    "url": url,
    "sentiment": sentiment,
    "sentiment_method": _text_of(record.get("sentiment_method")) or ("provided" if sentiment != "unknown" else "unknown"),
    "severity": severity or "unknown",
    "language": language,
    "translation_status": translation_status,
    "translation_provider": _text_of(translation.get("provider")),
  }
def _parse_ts(value: Any) -> Optional[datetime]:
  "把各家时间串解析成 naive 本地 datetime；认不出返回 None。"
  if value is None or value == "":
    return None
  if isinstance(value, datetime):
    if value.tzinfo is not None:
      return value.astimezone().replace(tzinfo=None)
    return value
  if isinstance(value, date):
    return datetime(value.year, value.month, value.day)
  if isinstance(value, bool):
    return None
  if isinstance(value, (int, float)):
    try:
      return datetime.fromtimestamp(float(value))
    except (OverflowError, OSError, ValueError):
      return None
  text = str(value).strip()
  if not text:
    return None
  if re.fullmatch(r"\d{10,13}", text):
    try:
      seconds = float(text) / (1000.0 if len(text) > 10 else 1.0)
      return datetime.fromtimestamp(seconds)
    except (OverflowError, OSError, ValueError):
      return None
  cleaned = (text.replace("年", "-").replace("月", "-")
               .replace("日", " ").replace("T", " "))
  if cleaned.endswith("Z"):
    cleaned = cleaned[:-1] + "+00:00"
  cleaned = re.sub(r"\s+", " ", cleaned).strip()
  dt: Optional[datetime] = None
  try:
    dt = datetime.fromisoformat(cleaned)
  except ValueError:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
          "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
          "%Y%m%d"):
      try:
        dt = datetime.strptime(cleaned[:19], fmt)
        break
      except ValueError:
        continue
  if dt is None:
    m = re.search(
      r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"
            r"(?:[ T](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?", cleaned)
    if not m:
      return None
    try:
      dt = datetime(
        int(m.group(1)), int(m.group(2)), int(m.group(3)),
        int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0),
      )
    except ValueError:
      return None
  if dt.tzinfo is not None:
    dt = dt.astimezone().replace(tzinfo=None)
  return dt
def _coerce_now(now: Any) -> datetime:
  "now 参数归一：None→当前时间；datetime/date/时间戳/时间串均可。"
  if now is None:
    return datetime.now()
  if isinstance(now, datetime):
    return now if now.tzinfo is None else now.astimezone().replace(tzinfo=None)
  if isinstance(now, date):
    return datetime(now.year, now.month, now.day)
  if isinstance(now, bool):
    return datetime.now()
  if isinstance(now, (int, float)):
    try:
      return datetime.fromtimestamp(float(now))
    except (OverflowError, OSError, ValueError):
      return datetime.now()
  return _parse_ts(now) or datetime.now()
def _dedupe_records(records: Sequence[Dict[str, str]]) -> Tuple[List[Dict[str, str]], int]:
  "去重：先按 URL，再按（来源，标题）完全相同。返回 (保留列表, 删除数)。"
  kept: List[Dict[str, str]] = []
  seen_urls = set()
  seen_keys = set()
  removed = 0
  for rec in records:
    url = rec.get("url") or ""
    if url:
      if url in seen_urls:
        removed += 1
        continue
      seen_urls.add(url)
    key = (rec.get("source") or "", rec.get("title") or "")
    if key != ("", ""):
      if key in seen_keys:
        removed += 1
        continue
      seen_keys.add(key)
    kept.append(rec)
  return kept, removed
# ============================================================================
# ============================================================================
def _grade_of(score: float) -> str:
  if score >= 85.0:
    return "A"
  if score >= 70.0:
    return "B"
  if score >= 55.0:
    return "C"
  return "D"
def _build_buckets(parsed: Sequence[Optional[datetime]],
                   ref_now: datetime, days: int) -> List[Dict[str, Any]]:
  "按自然日分桶。"
  if days > 0:
    start = datetime(ref_now.year, ref_now.month, ref_now.day) - timedelta(days=days - 1)
    dates = [start.date() + timedelta(days=i) for i in range(days)]
    counts: Dict[date, int] = {d: 0 for d in dates}
    for ts in parsed:
      if ts is None:
        continue
      counts[ts.date()] = counts.get(ts.date(), 0) + 1
    return [{"date": d.isoformat(), "count": counts.get(d, 0)} for d in dates]
  counter: Counter = Counter()
  for ts in parsed:
    if ts is not None:
      counter[ts.date()] += 1
  return [{"date": d.isoformat(), "count": counter[d]} for d in sorted(counter)]
def _bigram_counter(articles: Sequence[Dict[str, str]]) -> Counter:
  "降级关键词：中文 bigram 词频（去掉单字停用字后滑窗）。"
  counter: Counter = Counter()
  en_counter: Counter = Counter()
  for art in articles:
    text = (art.get("title") or "") + " " + (art.get("summary") or "")
    for m in _RE_ZH_RUN.finditer(text):
      run = "".join(ch for ch in m.group(0) if ch not in _STOP_CHARS)
      for i in range(len(run) - 1):
        counter[run[i:i + 2]] += 1
    for word in _RE_EN_WORD.findall(text):
      en_counter[word.lower()] += 1
  if not counter:
    counter = en_counter
  return counter
def _extract_keywords(records: Sequence[Dict[str, str]], top_n: int = 15) -> List[Dict[str, Any]]:
  "关键词抽取：优先复用 analysis_enhanced.extract_keywords，失败降级 bigram。"
  n = len(records)
  if n == 0:
    return []
  articles = [{"title": r.get("title") or "",
                 "summary": r.get("summary") or r.get("content") or ""}
        for r in records]
  counter: Counter = Counter()
  used_advanced = False
  try:
    try:
      from analysis_enhanced import extract_keywords
    except ImportError:
      from scripts.analysis_enhanced import extract_keywords
    kw = extract_keywords(articles, min_freq=1, bigram_min_freq=1,
                              trigram_min_freq=2)
    for attr in ("unigrams", "bigrams", "trigrams"):
      for item in getattr(kw, attr, None) or []:
        try:
          term, count = item[0], item[1]
        except (TypeError, IndexError):
          continue
        if not term:
          continue
        try:
          count_int = int(count)
        except (TypeError, ValueError):
          continue
        if count_int > counter.get(term, 0):
          counter[term] = count_int
    used_advanced = True
  except Exception:
    used_advanced = False
  if not used_advanced or not counter:
    counter = _bigram_counter(articles)
  pairs = [(term, count) for term, count in counter.most_common(top_n) if count > 0]
  if not pairs:
    return []
  top_count = max(count for _, count in pairs) or 1
  return [{"term": term, "count": count,
             "weight": round(count / float(top_count), 4)}
      for term, count in pairs]
def _confidence(n: int, source_count: int, min_sample: int) -> str:
  "结论置信度分级：样本不足一律 low；high 需 3×样本且 3 源。"
  if n < min_sample:
    return "low"
  if source_count >= 3 and n >= 3 * min_sample:
    return "high"
  if source_count >= 2:
    return "medium"
  return "low"
def _baseline_previous(baseline: Any) -> Optional[float]:
  "从 baseline 里取\"上一期计数\"：数字或 dict（previous/count/total/n/n_used/value）。"
  if baseline is None or isinstance(baseline, bool):
    return None
  if isinstance(baseline, (int, float)):
    return float(baseline)
  if isinstance(baseline, dict):
    for key in ("previous", "count", "total", "n_used", "n", "value"):
      value = baseline.get(key)
      if isinstance(value, bool):
        continue
      if isinstance(value, (int, float)):
        return float(value)
  return None
def _change_vs_baseline(baseline: Any, current: int) -> Optional[Dict[str, Any]]:
  previous = _baseline_previous(baseline)
  if previous is None:
    return None
  delta_pct = None
  if previous > 0:
    delta_pct = round((current - previous) / previous * 100.0, 2)
  return {"previous": previous, "current": current, "delta_pct": delta_pct}
def _quality_view(used: Sequence[Dict[str, str]], n_input: int,
                  duplicates_removed: int, invalid_ignored: int,
                  out_of_window: int, unknown_time: int,
                  min_sample: int, days: int,
                  time_span_days: float, future_ignored: int = 0,
                  inferred_sentiment: int = 0) -> Dict[str, Any]:
  "数据质量评分（0-100）与级差 A-D。扣分项写进 issues，便于解释。"
  n = len(used)
  source_counter: Counter = Counter(
    (r.get("source") or "未知来源") for r in used)
  named_source_count = sum(1 for name in source_counter if name != "未知来源")
  sources = [{"name": name, "count": count}
               for name, count in source_counter.most_common()]
  def rate(predicate) -> float:
    if n == 0:
      return 0.0
    return round(sum(1 for r in used if predicate(r)) / float(n), 4)
  completeness = {
    "title": rate(lambda r: bool(r.get("title"))),
    "summary": rate(lambda r: bool(r.get("summary") or r.get("content"))),
    "source": rate(lambda r: bool(r.get("source"))),
    "publish_time": rate(lambda r: bool(r.get("publish_time"))),
    "url": rate(lambda r: bool(r.get("url"))),
    "sentiment": rate(lambda r: r.get("sentiment") != "unknown"),
  }
  issues: List[str] = []
  if invalid_ignored:
    issues.append(f"忽略了 {invalid_ignored} 条非字典记录")
  if duplicates_removed:
    issues.append(f"去重删除 {duplicates_removed} 条重复记录（URL / 来源+标题）")
  if out_of_window:
    issues.append(f"{out_of_window} 条记录早于时间窗，已过滤")
  if future_ignored:
    issues.append(f"{future_ignored} 条记录时间晚于分析时点，已过滤")
  if inferred_sentiment:
    issues.append(f"{inferred_sentiment} 条记录使用规则情感推断，需人工复核")
  if unknown_time:
    issues.append(f"{unknown_time} 条记录发布时间无法解析，未参与时间过滤与分桶")
  if n == 0:
    issues.append("时间窗内没有可用记录")
  if n and n < min_sample:
    issues.append(f"有效样本 n={n} < 最小样本 {min_sample}，置信区间偏宽")
  if n and named_source_count < 2:
    issues.append(f"具名来源仅 {named_source_count} 个，缺少跨源交叉验证")
  low_fields = [f for f, v in completeness.items() if v < 0.8]
  if n and low_fields:
    issues.append("字段完整度偏低：" + "、".join(
      f"{f}={completeness[f]:.0%}" for f in low_fields))
  score = 0.0
  deductions: List[Dict[str, Any]] = []
  if n:
    score = 100.0
    if n < min_sample:
      deductions.append({"reason": "sample", "points": 25.0})
    if named_source_count < 2:
      deductions.append({"reason": "source_diversity", "points": 15.0})
    mean_completeness = statistics.mean(completeness.values())
    completeness_deduction = round((1.0 - mean_completeness) * 40.0, 2)
    if completeness_deduction:
      deductions.append({"reason": "completeness", "points": completeness_deduction})
    if duplicates_removed:
      deductions.append({"reason": "duplicates", "points": round(min(15.0, 15.0 * duplicates_removed / max(1, n_input)), 2)})
    if unknown_time:
      deductions.append({"reason": "unknown_time", "points": round(min(10.0, 10.0 * unknown_time / max(1, n_input)), 2)})
    if days > 0 and n >= min_sample and time_span_days < days * 0.5:
      deductions.append({"reason": "time_representativeness", "points": 10.0})
      issues.append(
        f"记录仅覆盖 {time_span_days:.1f}/{days} 天，时间代表性不足")
    score -= sum(item["points"] for item in deductions)
  score = round(max(0.0, min(100.0, score)), 1)
  language_counts = Counter(r.get("language") or "unknown" for r in used)
  translated = sum(1 for r in used if r.get("translation_status") in ("ok", "available"))
  return {
    "score": score,
    "grade": _grade_of(score),
    "n": n,
    "unique": n,
    "duplicates_removed": int(duplicates_removed),
    "source_count": int(named_source_count),
    "sources": sources,
    "time_span_days": round(float(time_span_days), 2),
    "completeness": completeness,
    "issues": issues,
    "score_components": {"base": 100.0 if n else 0.0,
                         "deductions": deductions, "final": score},
    "language_counts": dict(language_counts),
    "translation_coverage": round(translated / n, 4) if n else 0.0,
    "inferred_sentiment": int(inferred_sentiment),
    "unknown_time": int(unknown_time),
    "invalid_ignored": int(invalid_ignored),
    "out_of_window": int(out_of_window),
    "future_ignored": int(future_ignored),
  }
def _build_conclusions(used: Sequence[Dict[str, str]],
                       distribution: Dict[str, Any],
                       trend: Dict[str, Any],
                       source_count: int, min_sample: int,
                       anomalies: Sequence[Dict[str, Any]],
                       parsed: Sequence[Optional[datetime]],
                       buckets: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
  "生成\"能下的结论\"，每条都带置信度、方法、样本量与证据/限制。"
  n = len(used)
  conclusions: List[Dict[str, Any]] = []
  if n == 0:
    return conclusions
  senti = distribution.get("sentiment", {})
  counts = senti.get("counts", {})
  ci95 = senti.get("ci95", {})
  marked = {k: int(counts.get(k, 0))
              for k in ("positive", "neutral", "negative")}
  marked_total = sum(marked.values())
  label = {"positive": "正面", "neutral": "中性", "negative": "负面"}
  if marked_total > 0:
    dominant = max(marked, key=lambda k: marked[k])
    leaders = [k for k, v in marked.items() if v == marked[dominant]]
    ci = ci95.get(dominant) or wilson_interval(marked[dominant], n)
    share = marked[dominant] / n
    if share > 0.5:
      statement = (f"样本情感以{label[dominant]}为主：{marked[dominant]}/{n}"
                   f"（{share:.1%}，95% CI {ci['low']:.1%}–{ci['high']:.1%}）")
    elif len(leaders) > 1:
      statement = ("样本情感分布并列：" + "、".join(
          f"{label[k]} {marked[k]}/{n}" for k in leaders)
          + f"；最高项 95% CI {ci['low']:.1%}–{ci['high']:.1%}，不构成主导结论")
    else:
      statement = (f"样本情感相对多数为{label[dominant]}：{marked[dominant]}/{n}"
                   f"（{share:.1%}，未超过 50%；95% CI {ci['low']:.1%}–{ci['high']:.1%}）")
    conclusions.append({
      "statement": statement,
      "kind": "share", "status": "supported",
      "confidence": _confidence(n, source_count, min_sample),
      "method": "Wilson 比例置信区间",
      "n": n,
      "metrics": {"estimate": round(share, 6), "low": ci["low"], "high": ci["high"]},
      "evidence": [
        f"{label[k]} {marked[k]} 条" for k in marked
      ] + [f"95% CI：{ci['low']:.1%}–{ci['high']:.1%}"],
      "caveats": [] if counts.get("unknown", 0) == 0 else [
        f"另有 {counts.get('unknown', 0)} 条情感未知，仍计入分母"],
    })
  mk = trend.get("mann_kendall") or {}
  slope_info = trend.get("sens_slope") or {}
  direction = trend.get("direction")
  bucket_n = len(buckets)
  if bucket_n >= MIN_TREND_BUCKETS and mk.get("n"):
    slope = float(slope_info.get("slope", 0.0) or 0.0)
    p_value = float(mk.get("p_value", 1.0) or 1.0)
    trend_word = {"rising": "上升", "falling": "下降"}.get(direction)
    tiny = abs(slope) < 0.01
    slope_text = f"{slope:+.4f}" if tiny else f"{slope:+.2f}"
    if trend_word and tiny:
      statement = (f"记录数在时间窗内呈{trend_word}的单调次序"
                         f"（Mann-Kendall S={mk.get('s')}，p={p_value:.4f}），"
                         f"但 Sen 中位斜率≈0（{slope_text} 条/桶），"
                         f"幅度不足以作线性外推")
    elif trend_word:
      statement = (f"记录数呈{trend_word}趋势"
                         f"（Mann-Kendall S={mk.get('s')}，p={p_value:.4f}；"
                         f"Sen 斜率 {slope_text} 条/桶）")
    else:
      statement = (f"未检测到显著单调趋势（Mann-Kendall p={p_value:.3f}，"
                         f"Sen 斜率 {slope_text} 条/桶），不能解读为上升或下降")
    base_confidence = _confidence(n, source_count, min_sample)
    if trend_word:
      confidence = base_confidence
      if not (p_value < 0.01 and bucket_n >= 7) and confidence == "high":
        confidence = "medium"
      if tiny and confidence == "high":
        confidence = "medium"
    else:
      confidence = "medium" if base_confidence != "low" else "low"
    conclusions.append({
      "statement": statement,
      "confidence": confidence,
      "method": "Mann-Kendall 趋势检验 + Sen 斜率",
      "n": n,
      "evidence": [
        f"Mann-Kendall S={mk.get('s')}，z={mk.get('z')}，p={p_value:.4f}",
        f"Sen 斜率 {slope:+.4f} 条/桶，截距 {slope_info.get('intercept')}",
        f"时间桶 {bucket_n} 个",
      ],
      "caveats": (["趋势只说明单调方向，不说明幅度与原因"]
            + (["Sen 斜率接近 0：显著的是单调次序，不是变化幅度"]
                           if tiny else [])),
    })
  if bucket_n >= 4:
    dates = [b.get("date") for b in buckets]
    index_by_date = {d: i for i, d in enumerate(dates)}
    mid = bucket_n // 2
    first_n = first_pos = second_n = second_pos = 0
    sentiments = [r.get("sentiment") for r in used]
    for i, ts in enumerate(parsed):
      if ts is None:
        continue
      idx = index_by_date.get(ts.date().isoformat())
      if idx is None:
        continue
      is_pos = sentiments[i] == "positive"
      if idx < mid:
        first_n += 1
        first_pos += 1 if is_pos else 0
      else:
        second_n += 1
        second_pos += 1 if is_pos else 0
    if first_n >= 5 and second_n >= 5:
      test = two_proportion_z_test(first_pos, first_n, second_pos, second_n)
      share1 = first_pos / first_n
      share2 = second_pos / second_n
      conclusions.append({
        "statement": (
          f"前半段正面比例 {share1:.1%}（{first_pos}/{first_n}）vs "
                    f"后半段 {share2:.1%}（{second_pos}/{second_n}），"
                    f"差异{'显著' if test['significant'] else '不显著'}"
                    f"（两比例 z 检验 z={test['z']:.2f}，p={test['p_value']:.3f}）"
        ),
        "confidence": _confidence(first_n + second_n, source_count, min_sample),
        "method": "两比例 z 检验",
        "n": first_n + second_n,
        "evidence": [
          f"正面比例差 {test['diff']:+.2%}",
          f"p={test['p_value']:.4f}（alpha=0.05）",
        ],
        "caveats": ["前后半段按时间桶等分，不是随机分组"],
      })
  if anomalies:
    conclusions.append({
      "statement": f"检测到 {len(anomalies)} 个异常时点（稳健 z >= {ANOMALY_Z}）",
      "confidence": _confidence(n, source_count, min_sample),
      "method": "稳健 z-score（MAD）",
      "n": n,
      "evidence": [
        f"{a.get('date')}：{a.get('count')} 条（z={a.get('z')}，{a.get('kind')}）"
        for a in anomalies[:3]
      ],
      "caveats": ["异常可能来自当日重大事件，也可能来自抓取时段偏差，需回原始来源核对"],
    })
  sample_urls = list(dict.fromkeys(r.get("url") for r in used if r.get("url")))[:10]
  for idx, claim in enumerate(conclusions):
    claim.setdefault("claim_id", f"claim:{idx + 1}")
    claim.setdefault("kind", "statistics")
    claim.setdefault("status", "supported")
    claim.setdefault("source_refs", sample_urls)
  return conclusions
def _build_cannot_conclude(n_used: int, source_count: int, bucket_n: int,
                           unknown_time: int,
                           min_sample: int) -> List[Dict[str, str]]:
  "生成\"不能下的结论\"，每条都说明具体原因，而不是笼统免责。"
  out: List[Dict[str, str]] = []
  if n_used < min_sample:
    out.append({
      "statement": "基于比例/排名的结论（如“某情感占主导”“某标的排第几”）",
      "reason": (f"有效样本 n={n_used} < 最小样本 {min_sample}，"
                       f"Wilson 区间过宽，排名差异无法与随机波动区分"),
    })
  if source_count < 2:
    out.append({
      "statement": "跨源一致性/交叉验证类结论",
      "reason": (f"有效具名来源仅 {source_count} 个，无法排除单一来源的"
                       f"选材、口径与利益相关性偏差"),
    })
  if bucket_n < MIN_TREND_BUCKETS:
    out.append({
      "statement": "趋势方向/拐点类结论",
      "reason": (f"时间桶仅 {bucket_n} 个（<{MIN_TREND_BUCKETS}），"
                       f"Mann-Kendall 检验功效不足"),
    })
  if unknown_time:
    out.append({
      "statement": "时间分布/峰值时点类结论",
      "reason": f"{unknown_time} 条记录发布时间无法解析，未参与时间过滤与分桶",
    })
  out.append({
    "statement": "因果关系结论（如“X 导致 Y”）",
    "reason": "本模块只做描述统计与单调趋势检验，未做因果识别（无对照/工具变量/自然实验）",
  })
  kinds = ("sample", "source", "trend", "time", "causality")
  for idx, item in enumerate(out):
    item["kind"] = kinds[idx] if idx < len(kinds) else "general"
    item["status"] = "insufficient"
    item["next_step"] = ("补充样本/来源/时间字段，或改用描述性清单" if idx < 4
                         else "补充因果识别设计后再分析")
  return out
def _build_caveats(n_used: int, duplicates_removed: int, out_of_window: int,
                   unknown_time: int, source_count: int, bucket_n: int,
                   future_ignored: int = 0, inferred_sentiment: int = 0) -> List[str]:
  caveats: List[str] = []
  if n_used == 0:
    caveats.append("没有可用记录，未执行任何统计推断。")
    return caveats
  caveats.append("样本为爬取快照，非概率抽样；比例与置信区间只描述本批次，不能外推为总体。")
  if duplicates_removed:
    caveats.append(f"去重删除 {duplicates_removed} 条完全重复记录（URL / 来源+标题）。")
  if out_of_window:
    caveats.append(f"{out_of_window} 条记录早于时间窗，已从统计中剔除。")
  if future_ignored:
    caveats.append(f"{future_ignored} 条记录时间晚于分析时点，已从统计中剔除。")
  if inferred_sentiment:
    caveats.append(f"{inferred_sentiment} 条记录使用规则情感推断；规则词典不能替代人工标注。")
  if unknown_time:
    caveats.append(f"{unknown_time} 条记录时间无法解析：保留在分布里，但不参与趋势分桶与过滤。")
  if source_count < 2:
    caveats.append("仅单一来源（或来源缺失），缺少跨源交叉验证。")
  if bucket_n < MIN_TREND_BUCKETS:
    caveats.append(f"时间桶仅 {bucket_n} 个，未达 {MIN_TREND_BUCKETS} 个，不做趋势方向判断。")
  caveats.append("Wilson 区间基于二项分布正态近似，极小样本时偏窄；趋势检验只说明单调性，不说明幅度。")
  return caveats
# ============================================================================
# ============================================================================
def _empty_result(ref_now: datetime, days: int, min_sample: int,
                  started: float) -> Dict[str, Any]:
  "空/无可用记录时也保持与正常结果完全一致的键形状。"
  empty_ci = wilson_interval(0, 0)
  return {
    "ok": False,
    "schema_version": "1.1",
    "error_code": "E_NO_RECORDS",
    "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
    "n_input": 0,
    "n_used": 0,
    "n_filtered": 0,
    "days": days,
    "as_of": ref_now.isoformat(timespec="seconds"),
    "quality": {
      "score": 0.0, "grade": "D", "n": 0, "unique": 0,
      "duplicates_removed": 0, "source_count": 0, "sources": [],
      "time_span_days": 0.0,
      "completeness": {"title": 0.0, "summary": 0.0, "source": 0.0,
                             "publish_time": 0.0, "url": 0.0, "sentiment": 0.0},
      "issues": ["时间窗内没有可用记录"],
      "score_components": {"base": 0.0, "deductions": [], "final": 0.0},
      "language_counts": {}, "translation_coverage": 0.0, "inferred_sentiment": 0,
      "unknown_time": 0, "invalid_ignored": 0, "out_of_window": 0, "future_ignored": 0,
    },
    "distribution": {
      "sentiment": {
        "counts": {"positive": 0, "neutral": 0, "negative": 0, "unknown": 0},
        "shares": {"positive": 0.0, "neutral": 0.0, "negative": 0.0, "unknown": 0.0},
        "ci95": {k: dict(empty_ci) for k in ("positive", "neutral", "negative", "unknown")},
        "method_counts": {"provided": 0, "inferred": 0, "unknown": 0},
      },
      "severity": {}, "sources": {}, "languages": {},
    },
    "trend": {
      "buckets": [], "direction": "insufficient_data",
      "mann_kendall": mann_kendall([]), "sens_slope": sen_slope([]),
      "change_vs_baseline": None,
    },
    "anomalies": [], "keywords": [], "conclusions": [],
    "cannot_conclude": [{
      "statement": "任何统计结论（比例、排名、趋势）",
      "reason": "没有可用记录（E_NO_RECORDS），无法做统计推断",
      "kind": "sample", "status": "insufficient", "next_step": "补充有效记录后再分析",
    }],
    "caveats": ["没有可用记录，未执行任何统计推断。"],
    "methods": list(METHODS),
  }
def analyze_records(records: Sequence[Dict[str, Any]], days: int = 7,
          now: Any = None, min_sample: int = 10,
          baseline: Any = None, infer_sentiment: bool = False) -> Dict[str, Any]:
  "把一批异构爬取记录收敛成固定结构的统计严谨性结果。"
  started = time.perf_counter()
  ref_now = _coerce_now(now)
  try:
    days_int = int(days)
  except (TypeError, ValueError):
    days_int = 7
  try:
    min_sample_int = max(1, int(min_sample))
  except (TypeError, ValueError):
    min_sample_int = 10
  raw: List[Any] = []
  if records is not None:
    try:
      raw = list(records)
    except TypeError:
      raw = []
  n_input = len(raw)
  if n_input == 0:
    return _empty_result(ref_now, days_int, min_sample_int, started)
  normalized: List[Dict[str, str]] = []
  invalid_ignored = 0
  for item in raw:
    if isinstance(item, dict):
      normalized.append(normalize_record(item))
    else:
      invalid_ignored += 1
  inferred_sentiment = 0
  if infer_sentiment:
    for rec in normalized:
      if rec.get("sentiment") != "unknown":
        continue
      guess = _infer_sentiment_rule(" ".join([rec.get("title", ""), rec.get("summary", ""), rec.get("content", "")]),
                              lang=rec.get("language") or "auto")
      if guess.get("sentiment") in ("positive", "negative", "neutral"):
        rec["sentiment"] = guess["sentiment"]
        rec["sentiment_method"] = "inferred"
        rec["sentiment_evidence"] = ",".join(guess.get("evidence") or [])
        inferred_sentiment += 1
  deduped, duplicates_removed = _dedupe_records(normalized)
  cutoff: Optional[datetime] = None
  if days_int > 0:
    cutoff = datetime(ref_now.year, ref_now.month, ref_now.day) - timedelta(
      days=days_int - 1)
  used: List[Dict[str, str]] = []
  parsed: List[Optional[datetime]] = []
  unknown_time = 0
  out_of_window = 0
  future_ignored = 0
  for rec in deduped:
    ts = _parse_ts(rec.get("publish_time"))
    if ts is None:
      unknown_time += 1
      used.append(rec)
      parsed.append(None)
      continue
    if cutoff is not None and ts < cutoff:
      out_of_window += 1
      continue
    if ts > ref_now:
      future_ignored += 1
      continue
    used.append(rec)
    parsed.append(ts)
  n_used = len(used)
  if n_used == 0:
    result = _empty_result(ref_now, days_int, min_sample_int, started)
    result.update({
      "ok": False,
      "error_code": "E_NO_RECORDS",
      "n_input": n_input,
      "n_used": 0,
      "n_filtered": n_input,
      "quality": {
        "score": 0.0, "grade": "D", "n": 0, "unique": 0,
        "duplicates_removed": duplicates_removed,
        "source_count": 0, "sources": [], "time_span_days": 0.0,
        "completeness": {"title": 0.0, "summary": 0.0, "source": 0.0,
                                 "publish_time": 0.0, "url": 0.0, "sentiment": 0.0},
        "issues": ["时间窗内没有可用记录"],
        "score_components": {"base": 0.0, "deductions": [], "final": 0.0},
        "language_counts": {}, "translation_coverage": 0.0, "inferred_sentiment": inferred_sentiment,
        "unknown_time": unknown_time,
        "invalid_ignored": invalid_ignored,
        "out_of_window": out_of_window,
        "future_ignored": future_ignored,
      },
      "caveats": ["时间窗内没有可用记录，未执行任何统计推断。"],
    })
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    return result
  senti_counts = {"positive": 0, "neutral": 0, "negative": 0, "unknown": 0}
  for rec in used:
    senti_counts[rec.get("sentiment") or "unknown"] += 1
  shares = {k: round(v / float(n_used), 4) for k, v in senti_counts.items()}
  method_counts = Counter(rec.get("sentiment_method") or "unknown" for rec in used)
  distribution = {
    "sentiment": {
      "counts": senti_counts,
      "shares": shares,
      "ci95": {k: wilson_interval(senti_counts[k], n_used)
               for k in ("positive", "neutral", "negative", "unknown")},
      "method_counts": {k: method_counts.get(k, 0) for k in ("provided", "inferred", "unknown")},
    },
    "severity": dict(Counter(
      (rec.get("severity") or "unknown") for rec in used).most_common()),
    "sources": dict(Counter(
      (rec.get("source") or "未知来源") for rec in used).most_common()),
    "languages": dict(Counter(rec.get("language") or "unknown" for rec in used).most_common()),
  }
  buckets = _build_buckets(parsed, ref_now, days_int)
  counts = [int(b["count"]) for b in buckets]
  mk = mann_kendall(counts)
  slope = sen_slope([(i, c) for i, c in enumerate(counts)])
  if len(buckets) < MIN_TREND_BUCKETS:
    direction = "insufficient_data"
  else:
    direction = mk["trend"]
  anomalies: List[Dict[str, Any]] = []
  if counts:
    zs = robust_zscores(counts)
    for i, (bucket, z) in enumerate(zip(buckets, zs)):
      if abs(z) >= ANOMALY_Z:
        anomalies.append({
          "date": bucket["date"],
          "count": counts[i],
          "z": round(z, 2),
          "kind": "spike" if z > 0 else "dip",
        })
  trend = {
    "buckets": buckets,
    "direction": direction,
    "mann_kendall": mk,
    "sens_slope": slope,
    "change_vs_baseline": _change_vs_baseline(baseline, n_used),
  }
  valid_times = [ts for ts in parsed if ts is not None]
  if valid_times:
    time_span_days = (max(valid_times) - min(valid_times)).total_seconds() / 86400.0
  else:
    time_span_days = 0.0
  quality = _quality_view(
    used, n_input, duplicates_removed, invalid_ignored, out_of_window,
    unknown_time, min_sample_int, days_int, time_span_days,
    future_ignored, inferred_sentiment)
  source_count = int(quality["source_count"])
  keywords = _extract_keywords(used)
  conclusions = _build_conclusions(
    used, distribution, trend, source_count, min_sample_int,
    anomalies, parsed, buckets)
  cannot_conclude = _build_cannot_conclude(
    n_used, source_count, len(buckets), unknown_time, min_sample_int)
  caveats = _build_caveats(
    n_used, duplicates_removed, out_of_window, unknown_time,
    source_count, len(buckets), future_ignored, inferred_sentiment)
  return {
    "ok": True,
    "schema_version": "1.1",
    "error_code": "",
    "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
    "n_input": n_input,
    "n_used": n_used,
    "n_filtered": n_input - n_used,
    "days": days_int,
    "as_of": ref_now.isoformat(timespec="seconds"),
    "quality": quality,
    "distribution": distribution,
    "trend": trend,
    "anomalies": anomalies,
    "keywords": keywords,
    "conclusions": conclusions,
    "cannot_conclude": cannot_conclude,
    "caveats": caveats,
    "methods": list(METHODS),
  }
# ============================================================================
# ============================================================================
def _fmt_pct(value: Any) -> str:
  try:
    return f"{float(value):.1%}"
  except (TypeError, ValueError):
    return "n/a"
def _fmt_num(value: Any, digits: int = 4) -> str:
  try:
    number = float(value)
  except (TypeError, ValueError):
    return "n/a"
  if math.isnan(number) or math.isinf(number):
    return "n/a"
  return f"{number:.{digits}f}"
def _fmt_ci(ci: Any) -> str:
  if not isinstance(ci, dict):
    return "n/a"
  return f"{_fmt_pct(ci.get('low'))}–{_fmt_pct(ci.get('high'))}"
def render_analysis_markdown(result: Any) -> str:
  "把 analyze_records 的结果渲染成 Markdown 报告（空/失败也不抛异常）。"
  lines: List[str] = ["# 数据分析报告 · 统计严谨性", ""]
  if not isinstance(result, dict):
    lines.append("> ⚠ 无法渲染：分析结果不是字典（预期 analyze_records 的返回值）。")
    return "\n".join(lines) + "\n"
  ok = bool(result.get("ok"))
  error_code = str(result.get("error_code") or "")
  if not ok:
    lines.append(f"> ⚠ 本次分析未完成：{error_code or '未知错误'}。"
                     f"以下保留可交付的结构性信息，但不应据此下结论。")
    lines.append("")
  lines.append(
    f"> 生成时间：{result.get('as_of') or '未知'}；时间窗：{result.get('days')} 天；"
        f"有效样本 {result.get('n_used', 0)}/{result.get('n_input', 0)} 条；"
        f"耗时 {result.get('elapsed_ms', 0)} ms"
  )
  lines.append("")
  lines.append("## 一句话结论")
  conclusions = result.get("conclusions")
  if isinstance(conclusions, list) and conclusions:
    first = conclusions[0] if isinstance(conclusions[0], dict) else {}
    lines.append(f"{first.get('statement') or '（结论缺少 statement 字段）'}"
                     f"（confidence={first.get('confidence', 'unknown')}）")
  elif not ok:
    lines.append(f"无法给出结论：{error_code or '分析未完成'}。")
  else:
    lines.append("无可用结论（样本不足或输入为空）。")
  lines.append("")
  lines.append("## 数据质量")
  quality = result.get("quality") if isinstance(result.get("quality"), dict) else {}
  lines.append(f"- 质量评分：{_fmt_num(quality.get('score'), 1)}/100"
                 f"（等级 {quality.get('grade', 'D')}）")
  lines.append(f"- 有效样本：{quality.get('n', 0)} 条（去重后独立记录 "
                 f"{quality.get('unique', 0)} 条，去重删除 "
                 f"{quality.get('duplicates_removed', 0)} 条）")
  lines.append(f"- 来源数：{quality.get('source_count', 0)}；时间跨度："
                 f"{_fmt_num(quality.get('time_span_days'), 2)} 天")
  completeness = quality.get("completeness")
  if isinstance(completeness, dict) and completeness:
    parts = [f"{field}={_fmt_pct(rate)}"
                 for field, rate in completeness.items()]
    lines.append("- 字段完整度：" + "、".join(parts))
  issues = quality.get("issues")
  if isinstance(issues, list) and issues:
    lines.append("- 已知问题：")
    for issue in issues:
      lines.append(f"  - {issue}")
  else:
    lines.append("- 已知问题：无")
  lines.append("")
  lines.append("## 分布（95% Wilson 置信区间）")
  distribution = result.get("distribution") if isinstance(result.get("distribution"), dict) else {}
  sentiment = distribution.get("sentiment") if isinstance(distribution.get("sentiment"), dict) else {}
  counts = sentiment.get("counts") if isinstance(sentiment.get("counts"), dict) else {}
  shares = sentiment.get("shares") if isinstance(sentiment.get("shares"), dict) else {}
  ci95 = sentiment.get("ci95") if isinstance(sentiment.get("ci95"), dict) else {}
  label = {"positive": "正面", "neutral": "中性", "negative": "负面", "unknown": "未知"}
  lines.append("| 情感 | 计数 | 占比 | 95% CI |")
  lines.append("| --- | ---: | ---: | --- |")
  for key in ("positive", "neutral", "negative", "unknown"):
    ci = ci95.get(key)
    lines.append(f"| {label[key]} | {counts.get(key, 0)} | "
                     f"{_fmt_pct(shares.get(key, 0.0))} | "
                     f"{_fmt_ci(ci) if ci else '—'} |")
  severity = distribution.get("severity")
  if isinstance(severity, dict) and severity:
    lines.append("")
    lines.append("严重程度：" + "、".join(
      f"{name}×{count}" for name, count in severity.items()))
  sources = distribution.get("sources")
  if isinstance(sources, dict) and sources:
    lines.append("")
    lines.append("来源分布：" + "、".join(
      f"{name}×{count}" for name, count in list(sources.items())[:10]))
  languages = distribution.get("languages")
  if isinstance(languages, dict) and languages:
    lines.append("- 语言分布：" + "、".join(f"{k}×{v}" for k, v in languages.items()))
  method_counts = sentiment.get("method_counts")
  if isinstance(method_counts, dict) and method_counts:
    lines.append("- 情感来源：" + "、".join(f"{k}={v}" for k, v in method_counts.items()))
  if quality.get("translation_coverage"):
    lines.append(f"- 翻译覆盖率：{_fmt_pct(quality.get('translation_coverage'))}")
  lines.append("")
  lines.append("## 趋势")
  trend = result.get("trend") if isinstance(result.get("trend"), dict) else {}
  mk = trend.get("mann_kendall") if isinstance(trend.get("mann_kendall"), dict) else {}
  slope = trend.get("sens_slope") if isinstance(trend.get("sens_slope"), dict) else {}
  direction_label = {
    "rising": "上升", "falling": "下降", "no_trend": "无显著单调趋势",
    "insufficient_data": "数据不足（不做趋势判断）",
  }.get(str(trend.get("direction")), str(trend.get("direction") or "未知"))
  lines.append(f"- 方向：{direction_label}")
  lines.append(f"- Mann-Kendall：S={mk.get('s', 'n/a')}，z={_fmt_num(mk.get('z'), 3)}，"
                 f"p={_fmt_num(mk.get('p_value'), 4)}（n={mk.get('n', 0)} 个时间桶）")
  lines.append(f"- Sen 斜率：{_fmt_num(slope.get('slope'), 4)} 条/桶，"
                 f"截距 {_fmt_num(slope.get('intercept'), 2)}")
  buckets = trend.get("buckets")
  if isinstance(buckets, list) and buckets:
    points = "、".join(f"{b.get('date')}={b.get('count')}"
                           for b in buckets if isinstance(b, dict))
    lines.append(f"- 时间桶（自然日零填充）：{points}")
  change = trend.get("change_vs_baseline")
  if isinstance(change, dict):
    delta = change.get("delta_pct")
    delta_text = f"{float(delta):+.1f}%" if isinstance(delta, (int, float)) else "n/a"
    lines.append(f"- 对比基线：上期 {change.get('previous')} → 本期 "
                     f"{change.get('current')}（{delta_text}）")
  else:
    lines.append("- 对比基线：未提供")
  lines.append("")
  lines.append("## 异常")
  anomalies = result.get("anomalies")
  if isinstance(anomalies, list) and anomalies:
    for item in anomalies:
      if not isinstance(item, dict):
        continue
      lines.append(f"- {item.get('date')}：{item.get('count')} 条"
                         f"（稳健 z={item.get('z')}，{item.get('kind')}）")
  else:
    lines.append("未检测到 |稳健 z| >= 3.5 的异常时点。")
  lines.append("")
  lines.append("## 关键词")
  keywords = result.get("keywords")
  if isinstance(keywords, list) and keywords:
    for item in keywords[:15]:
      if not isinstance(item, dict):
        continue
      lines.append(f"- {item.get('term')}（{item.get('count')} 次，"
                         f"权重 {_fmt_num(item.get('weight'), 4)}）")
  else:
    lines.append("无可用关键词（文本过短或全部为停用词）。")
  lines.append("")
  lines.append("## 能下的结论")
  if isinstance(conclusions, list) and conclusions:
    for idx, item in enumerate(conclusions, start=1):
      if not isinstance(item, dict):
        continue
      lines.append(f"{idx}. {item.get('statement')}"
                         f"（confidence={item.get('confidence', 'low')}，"
                         f"method={item.get('method', 'n/a')}，n={item.get('n', 'n/a')}）")
      evidence = item.get("evidence")
      if isinstance(evidence, list):
        for ev in evidence:
          lines.append(f"   - 证据：{ev}")
      refs = item.get("source_refs")
      if isinstance(refs, list) and refs:
        lines.append("   - 样本引用：" + "、".join(str(x) for x in refs[:5]))
      item_caveats = item.get("caveats")
      if isinstance(item_caveats, list):
        for caveat in item_caveats:
          lines.append(f"   - 限制：{caveat}")
  else:
    lines.append("无（样本不足或没有可验证的统计结论）。")
  lines.append("")
  lines.append("## 不能下的结论")
  cannot = result.get("cannot_conclude")
  if isinstance(cannot, list) and cannot:
    for item in cannot:
      if not isinstance(item, dict):
        continue
      lines.append(f"- {item.get('statement')} —— 原因：{item.get('reason')}")
      if item.get("next_step"):
        lines.append(f"  - 下一步：{item.get('next_step')}")
  else:
    lines.append("无。")
  lines.append("")
  lines.append("## 方法与口径")
  methods = result.get("methods")
  if isinstance(methods, list) and methods:
    for method in methods:
      lines.append(f"- {method}")
  else:
    lines.append(f"- {METHODS[0]}")
  caveats = result.get("caveats")
  if isinstance(caveats, list) and caveats:
    lines.append("")
    lines.append("补充限制：")
    for caveat in caveats:
      lines.append(f"- {caveat}")
  return "\n".join(lines) + "\n"
# ============================================================================
# ============================================================================
def _self_check_records() -> List[Dict[str, Any]]:
  "自检用固定样本：12 条、3 源、7 天内（不依赖网络与当前时间）。"
  base = datetime(2026, 11, 6, 9, 0, 0)
  sources = ("上海证券报", "中国证券报", "证券时报")
  sentiments = ("positive", "neutral", "negative")
  records: List[Dict[str, Any]] = []
  for i in range(12):
    ts = base - timedelta(days=i % 7, hours=i % 5)
    records.append({
      "title": f"银行板块流动性观察第{i}期，市场关注净息差",
      "summary": "银行板块流动性边际改善，市场关注净息差与资产质量变化。",
      "source": sources[i % 3],
      "publish_time": ts.strftime("%Y-%m-%d %H:%M:%S"),
      "url": f"https://example.com/news/{i}",
      "sentiment": sentiments[i % 3],
      "severity": ("high", "medium", "low")[i % 3],
    })
  return records
def self_check() -> Dict[str, Any]:
  "无网络自检：验证五个统计原语、空输入与形状约束。"
  checks: Dict[str, bool] = {}
  errors: List[str] = []
  def run(name: str, fn) -> None:
    try:
      passed = bool(fn())
    except Exception as exc:
      checks[name] = False
      errors.append(f"E_SELF_CHECK: {name} 抛异常 "
                          f"{type(exc).__name__}: {exc}")
      return
    checks[name] = passed
    if not passed:
      errors.append(f"E_SELF_CHECK: {name} 未通过")
  def _wilson() -> bool:
    mid = wilson_interval(5, 10)
    zero = wilson_interval(0, 0)
    return (abs(mid["low"] - 0.2366) < 2e-3
        and abs(mid["high"] - 0.7634) < 2e-3
        and abs(mid["point"] - 0.5) < 1e-9
        and zero["low"] == zero["high"] == zero["point"] == 0.0)
  def _mann_kendall() -> bool:
    rising = mann_kendall(list(range(1, 11)))
    short = mann_kendall([1, 2])
    return (rising["trend"] == "rising" and rising["p_value"] < 0.05
        and rising["n"] == 10
        and short["trend"] == "insufficient_data")
  def _sen_slope() -> bool:
    fit = sen_slope([(0, 1), (1, 3), (2, 5), (3, 7)])
    return (abs(fit["slope"] - 2.0) < 1e-6
        and abs(fit["intercept"] - 1.0) < 1e-6)
  def _robust() -> bool:
    zs = robust_zscores(list(range(1, 11)) + [100])
    flat = robust_zscores([5, 5, 5])
    sparse = robust_zscores([0, 0, 0, 0, 0, 0, 20])
    return (len(zs) == 11 and abs(zs[-1]) > 3.5 and abs(zs[5]) < 1e-9
        and flat == [0.0, 0.0, 0.0] and abs(sparse[-1]) >= 3.5)
  def _two_proportion() -> bool:
    big = two_proportion_z_test(80, 100, 20, 100)
    small = two_proportion_z_test(50, 100, 55, 100)
    empty = two_proportion_z_test(0, 0, 0, 0)
    return (big["significant"] and not small["significant"]
        and empty["p_value"] == 1.0 and empty["z"] == 0.0)
  def _empty() -> bool:
    result = analyze_records([])
    rendered = render_analysis_markdown(result)
    return (result["ok"] is False and result["error_code"] == "E_NO_RECORDS"
        and isinstance(rendered, str) and "统计严谨性" in rendered)
  def _shape() -> bool:
    result = analyze_records(_self_check_records(), days=7,
                                 now=datetime(2026, 11, 6, 12, 0, 0))
    if not result["ok"]:
      return False
    if result["quality"]["grade"] not in ("A", "B", "C", "D"):
      return False
    if not result["distribution"]["sentiment"]["ci95"].get("neutral"):
      return False
    if not result["conclusions"]:
      return False
    for item in result["conclusions"]:
      if not all(key in item for key in ("statement", "confidence",
                                               "method", "n", "evidence", "caveats",
                                               "claim_id", "kind", "status", "source_refs")):
        return False
    return len(result["trend"]["buckets"]) == 7
  def _future_and_inference() -> bool:
    records = [{"title": "strong growth and profit", "summary": "earnings beat expectations",
                "source": "Reuters", "publish_time": "2026-11-06 10:00:00",
                "url": "https://example.com/a"},
               {"title": "future", "publish_time": "2026-11-07 10:00:00",
                "source": "Reuters", "url": "https://example.com/b"}]
    result = analyze_records(records, days=7, now=datetime(2026, 11, 6, 12),
                             infer_sentiment=True)
    return (result["n_used"] == 1 and result["quality"]["future_ignored"] == 1
            and result["quality"]["inferred_sentiment"] == 1
            and result["distribution"]["sentiment"]["counts"]["positive"] == 1)
  def _translated_fields() -> bool:
    result = analyze_records([{"title": "original", "title_zh": "银行净利润增长",
        "summary_zh": "盈利改善", "source": "示例", "publish_time": "2026-11-06",
        "_translation": {"ok": True, "provider": "stub"}}], days=0,
        now=datetime(2026, 11, 6, 12))
    return (result["n_used"] == 1 and result["quality"]["language_counts"].get("zh") == 1
            and result["quality"]["translation_coverage"] == 1.0)
  run("wilson_interval", _wilson)
  run("mann_kendall", _mann_kendall)
  run("sen_slope", _sen_slope)
  run("robust_zscores", _robust)
  run("two_proportion_z_test", _two_proportion)
  run("analyze_empty", _empty)
  run("analyze_shape", _shape)
  run("future_and_inference", _future_and_inference)
  run("translated_fields", _translated_fields)
  return {
    "ok": all(checks.values()),
    "checks": checks,
    "errors": errors,
  }
if __name__ == "__main__":
  print(json.dumps(self_check(), ensure_ascii=False, indent=2))
