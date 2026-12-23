# -*- coding: utf-8 -*-
"金融机构名单扩充引擎 v7.0.0 (institution_expander.py)"
from __future__ import annotations
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
try:
  from .http_utils import http_get, http_post
  from .scrapable_registry import load_institution_lists, save_institution_list
except ImportError:
  from http_utils import http_get, http_post
  from scrapable_registry import load_institution_lists, save_institution_list
SKILL_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"
REGISTRY_FILE = DATA_DIR / "institution_registry.json"
CURATED_DIR = DATA_DIR / "curated"
REPORT_FILE = DATA_DIR / "expansion_report.json"
TODAY = datetime.now().strftime("%Y-%m-%d")
CATEGORY_MAP: Dict[str, Tuple[str, str, str]] = {
  "securities":          ("证券公司", "securities_list.json", "中国证券业协会公开名录"),
  "fund_company":        ("基金管理公司", "fund_company_list.json", "天天基金/公开资料"),
  "futures":             ("期货公司", "futures_list.json", "中国期货业协会公开名录"),
  "insurance":           ("保险公司", "insurance_list.json", "中国保险行业协会公开名录"),
  "finance_company":     ("企业集团财务公司", "finance_company_list.json", "公开资料整理"),
  "financial_lease":     ("金融租赁公司", "financial_lease_list.json", "公开资料整理"),
  "consumer_finance":    ("消费金融公司", "consumer_finance_list.json", "公开资料整理"),
  "auto_finance":        ("汽车金融公司", "auto_finance_list.json", "公开资料整理"),
  "trust":               ("信托公司", "trust_list.json", "公开资料整理"),
  "money_broker":        ("货币经纪公司", "money_broker_list.json", "公开资料整理"),
  "financial_holding":   ("金融控股公司", "financial_holding_list.json", "公开资料整理"),
  "wealth_management":   ("银行理财子公司", "wealth_management_list.json", "公开资料整理"),
  "city_commercial":     ("城市商业银行", "city_commercial_bank_list.json", "公开资料整理"),
  "rural_commercial":    ("农村商业银行", "rural_commercial_bank_list.json", "公开资料整理"),
  "fund_subsidiary":     ("基金子公司", "fund_subsidiary_list.json", "公开资料整理"),
  "private_bank":        ("民营银行", "private_bank_list.json", "公开资料整理"),
  "foreign_bank":        ("外资法人银行", "foreign_bank_list.json", "公开资料整理"),
  "amc":                 ("金融资产管理公司", "amc_list.json", "公开资料整理"),
  "village_bank":        ("村镇银行", "village_bank_list.json", "公开资料整理(代表性样本)"),
  "insurance_broker":    ("保险经纪公司", "insurance_broker_list.json", "公开资料整理"),
  "insurance_assessor":  ("保险公估公司", "insurance_assessor_list.json", "公开资料整理"),
  "securities_consulting": ("证券投资咨询机构", "securities_consulting_list.json", "公开资料整理"),
  "local_amc":           ("地方资产管理公司", "local_amc_list.json", "公开资料整理"),
  "payment":             ("支付机构", "payment_list.json", "央行支付牌照公开名录(代表性样本)"),
  "credit_rating":       ("信用评级机构", "credit_rating_list.json", "公开资料整理"),
  "credit_service":      ("征信与商查机构", "credit_service_list.json", "公开资料整理"),
  "mutual_insurance":    ("相互保险组织", "mutual_insurance_list.json", "公开资料整理"),
  "pension_mgmt":        ("养老金管理公司", "pension_mgmt_list.json", "公开资料整理"),
  "wm_subsidiary":       ("券商资管子公司", "wm_subsidiary_list.json", "公开资料整理"),
  "financial_infra":     ("金融基础设施机构", "financial_infra_list.json", "公开资料整理"),
  "internet_loan":       ("互联网小贷公司", "internet_loan_list.json", "公开资料整理"),
  "fund_sales":          ("第三方销售机构", "third_party_list.json", "证监会独立基金销售机构名录(代表性样本)"),
}
TARGET_TYPE_MAP: Dict[str, str] = {
  "fund_company": "基金管理公司",
  "securities": "证券公司",
  "commercial_bank": "城市商业银行",
  "insurance": "保险公司",
  "trust_company": "信托公司",
  "private_fund": "私募基金管理公司",
  "foreign_institution": "外资金融机构",
  "futures": "期货公司",
  "wealth_management": "银行理财子公司",
  "leasing_consumer_finance": "金融租赁公司",
}
TYPE_ALIASES: Dict[str, str] = {
  "third_party": "第三方销售机构",
  "wealth_management": "银行理财子公司",
  "fund_subsidiary": "基金子公司",
  "大型国有商业银行": "国有大型商业银行",
  "保险公司(集团)": "保险公司",
  "保险公司(财产)": "保险公司",
  "保险公司(人身)": "保险公司",
  "再保险公司(境内)": "再保险公司",
  # ──── v12.5: 旧视图细分标签 → registry 规范 43 类，避免反向吸收重复入库 ────
  "外资银行": "外资金融机构",
  "外资保险公司": "外资金融机构",
  "外资证券公司": "外资金融机构",
  "外资期货公司": "外资金融机构",
  "外资资产管理公司": "外资金融机构",
  "私募基金管理人": "私募基金管理公司",
  "城投公司": "城投机构",
}
_SUFFIX_RE = re.compile(
  r"(股份有限公司|有限责任公司|有限公司|责任公司|股份公司|集团）|集团\))"
)
def normalize_name(name: str) -> str:
  "名称规范化：去后缀/空白，全角括号→半角，用于跨源去重。"
  n = (name or "").strip()
  n = n.replace("（", "(").replace("）", ")").replace(" ", "")
  for _ in range(2):
    n = _SUFFIX_RE.sub("", n)
  return n
def load_registry() -> Dict[str, List]:
  """读列式紧凑 registry → {"cols": [...], "rows": [[...]], "raw": doc}"""
  doc = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
  return {"cols": doc["c"], "rows": doc["d"], "raw": doc}
def save_registry(cols: List[str], rows: List[List]) -> None:
  REGISTRY_FILE.write_text(
    json.dumps({"_f": "c", "c": cols, "d": rows}, ensure_ascii=False,
                   separators=(",", ":")),
    encoding="utf-8")
# ── 实时数据源 ─────────────────────────────────────────────────
def fetch_fund_companies_live() -> List[Dict[str, str]]:
  "天天基金基金公司目录页（fund.eastmoney.com/company/）。"
  try:
    resp = http_get("https://fund.eastmoney.com/company/", timeout=20)
    if resp is None:
      return []
    html = resp.text
    names = re.findall(
      r'<a[^>]+href="[^"]*jsconp[^"]*"[^>]*>([^<]{2,30})</a>', html)
    if not names:
      names = re.findall(
        r'<a[^>]+>([^<]{2,30}基金管理[^<]{0,20})</a>', html)
    seen, out = set(), []
    for n in names:
      name = n.strip()
      key = normalize_name(name)
      if name and key and key not in seen:
        seen.add(key)
        out.append({"name": name})
    return out
  except Exception as e:
    print(f"[expander] 基金公司实时拉取失败（将用精选数据兜底）: {e}",
              file=sys.stderr)
    return []
def fetch_futures_companies_live() -> List[Dict[str, str]]:
  "期货业协会会员名录 API（v7.0.0 API 挖掘所得，直连复用）："
  try:
    url = ("http://www.cfachina.org/orc-report/api/basic/companyBaseInfo")
    headers = {
      "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/133.0.0.0 Safari/537.36"),
      "Referer": "http://www.cfachina.org/",
      "Content-Type": "application/x-www-form-urlencoded",
    }
    resp = http_post(url, data="pageNo=1&pageSize=500&agencyName=&keyword=&flag=1",
                         headers=headers, timeout=20, rate_limit_delay=0.3)
    if resp is None:
      return []
    data = resp.json()
    if data.get("errcode") != 0:
      return []
    rows = (data.get("data") or {}).get("dataList") or []
    out = []
    for r in rows:
      name = (r.get("name") or "").strip()
      if name:
        out.append({"name": name})
    return out
  except Exception as e:
    print(f"[expander] 期货公司实时拉取失败（将用精选数据兜底）: {e}",
              file=sys.stderr)
    return []
LIVE_SOURCES = {"fund_company": fetch_fund_companies_live,
        "futures": fetch_futures_companies_live}
# ── 核心：合并逻辑 ─────────────────────────────────────────────
def load_curated(category: str) -> List[Dict[str, str]]:
  "读取精选名录：优先合并文件 curated.json（v7.4 起位于 data/ 根；"
  items = None
  for bundle_path in (DATA_DIR / "curated.json", CURATED_DIR / "curated.json"):
    if bundle_path.exists():
      try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        if isinstance(bundle, dict) and category in bundle:
          items = bundle[category]
          break
      except Exception as e:
        print(f"[expander] {bundle_path.name} 解析失败: {e}", file=sys.stderr)
  if items is None:
    path = CURATED_DIR / f"{category}.json"
    if not path.exists():
      return []
    try:
      items = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
      print(f"[expander] curated/{category}.json 解析失败: {e}", file=sys.stderr)
      return []
  out = []
  for i in items:
    if isinstance(i, str):
      out.append({"name": i})
    elif isinstance(i, dict) and i.get("name"):
      out.append(i)
  return out
def merge_category(reg_rows: List[List], cols: List[str],
                   category: str, items: List[Dict[str, str]],
                   type_name: str, data_source: str,
                   next_id: int, report: Dict[str, Dict],
                   dry_run: bool = False) -> Tuple[int, int]:
  "把 items 合并进 registry（按规范化名称+类型去重）。"
  i_name, i_code, i_type = cols.index("name"), cols.index("code"), cols.index("type")
  i_ds, i_ut, i_web, i_us = (cols.index("data_source"), cols.index("update_time"),
                               cols.index("website"), cols.index("url_source"))
  existing = {}
  for row in reg_rows:
    if row[i_type] == type_name:
      existing[normalize_name(row[i_name])] = row
  added = 0
  for it in items:
    key = normalize_name(it["name"])
    if not key or key in existing:
      continue
    website = (it.get("website") or "").strip()
    if website and not website.startswith("http"):
      website = "https://" + website
    row = [next_id, it["name"], it.get("code") or "", type_name,
               data_source, TODAY, website,
               "search_verified" if website else "curated"]
    reg_rows.append(row)
    existing[key] = row
    next_id += 1
    added += 1
  total = sum(1 for r in reg_rows if r[i_type] == type_name)
  report[category] = {"type": type_name, "added": added, "total": total,
            "source": data_source}
  return added, total
def sync_list_files(type_name: str, list_file: str, reg_rows: List[List],
          cols: List[str], data_source: str,
          dry_run: bool = False) -> int:
  "v12.5: 按 registry 现状重写类型视图，写入合并名单库 institution_lists.json（保持旧格式）。"
  i_name, i_code, i_type = cols.index("name"), cols.index("code"), cols.index("type")
  insts = [{"name": r[i_name], "code": r[i_code] or "", "type": r[i_type]}
             for r in reg_rows if r[i_type] == type_name]
  insts.sort(key=lambda x: x["name"])
  if not dry_run and insts:
    doc = {"type": type_name, "type_name": type_name,
               "count": len(insts), "data_source": data_source,
               "update_time": TODAY, "institutions": insts}
    save_institution_list(list_file, doc, data_dir=DATA_DIR)
  return len(insts)
def sync_sentiment_targets(counts_by_type: Dict[str, int],
                           dry_run: bool = False) -> int:
  "按扩充后数字更新 sentiment_targets.json 各类 count。"
  path = DATA_DIR / "sentiment_targets.json"
  doc = json.loads(path.read_text(encoding="utf-8"))
  updated = 0
  for key, type_name in TARGET_TYPE_MAP.items():
    if key in doc and type_name in counts_by_type:
      if doc[key].get("count") != counts_by_type[type_name]:
        doc[key]["count"] = counts_by_type[type_name]
        updated += 1
  if doc.get("_meta"):
    doc["_meta"]["updated_at"] = TODAY
    doc["_meta"]["version"] = "7.0.0"
  if not dry_run:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
            encoding="utf-8")
  return updated
def ingest_list_files(reg_rows: List[List], cols: List[str],
                      next_id: int, report: Dict[str, Dict],
                      dry_run: bool = False) -> Tuple[int, int]:
  "反向吸收：把合并名单库 institution_lists.json 各类型视图（历史积累的更全类型名单）"
  i_name, i_code, i_type = (cols.index("name"), cols.index("code"),
                              cols.index("type"))
  i_ds, i_ut, i_web, i_us = (cols.index("data_source"), cols.index("update_time"),
                               cols.index("website"), cols.index("url_source"))
  for row in reg_rows:
    t = row[i_type]
    if t in TYPE_ALIASES:
      row[i_type] = TYPE_ALIASES[t]
  seen_rows: Dict[Tuple[str, str], List] = {}
  keep_rows: List[List] = []
  for row in reg_rows:
    key = (row[i_type], normalize_name(row[i_name]))
    if key in seen_rows:
      prev = seen_rows[key]
      if not prev[i_web] and row[i_web]:
        prev[i_web], prev[i_us] = row[i_web], row[i_us]
    else:
      seen_rows[key] = row
      keep_rows.append(row)
  reg_rows[:] = keep_rows
  existing: Dict[Tuple[str, str], List] = seen_rows
  added = 0
  touched = 0
  for fname, doc in sorted(load_institution_lists(DATA_DIR).items()):
    if not isinstance(doc, dict):
      continue
    type_name = doc.get("type") or doc.get("type_name")
    data_source = doc.get("data_source", "公开信息/行业公开资料")
    insts = doc.get("institutions") or []
    if not type_name or not insts:
      continue
    type_name = TYPE_ALIASES.get(type_name, type_name)
    touched += 1
    for inst in insts:
      name = (inst.get("name") or "").strip()
      key = normalize_name(name)
      if not key or (type_name, key) in existing:
        continue
      row = [next_id, name, inst.get("code") or "", type_name,
                   data_source, TODAY, "", "list_file"]
      reg_rows.append(row)
      existing[(type_name, key)] = row
      next_id += 1
      added += 1
    stem = fname[:-5] if fname.endswith(".json") else fname
    report[f"ingest:{stem}"] = {"type": type_name, "added": added,
                                      "total": sum(
                                          1 for r in reg_rows if r[i_type] == type_name),
                                      "source": f"{fname} 反向吸收"}
  return added, touched
def run(dry_run: bool = False, only: str = "") -> Dict[str, Dict]:
  reg = load_registry()
  cols, rows = reg["cols"], reg["rows"]
  next_id = max(r[cols.index("id")] for r in rows) + 1
  report: Dict[str, Dict] = {}
  if not only:
    ingest_added, ingest_files = ingest_list_files(rows, cols, next_id,
                                                       report, dry_run)
    if ingest_added:
      print(f"  [ingest] 从 {ingest_files} 个 list 文件吸收 {ingest_added} 家")
      next_id += ingest_added
  for category, (type_name, list_file, data_source) in CATEGORY_MAP.items():
    if only and category != only:
      continue
    items = []
    if category in LIVE_SOURCES:
      items = LIVE_SOURCES[category]()
      if items:
        print(f"  [{category}] 实时源获取 {len(items)} 家")
    if not items:
      items = load_curated(category)
      if items:
        print(f"  [{category}] 精选数据 {len(items)} 家")
    if not items:
      continue
    added, total = merge_category(rows, cols, category, items, type_name,
                                      data_source, next_id, report, dry_run)
    next_id += added
    n_list = sync_list_files(type_name, list_file, rows, cols, data_source,
                                 dry_run)
    print(f"  [{category}] 新增 {added}，类型总数 {total}（list 文件 {n_list} 条）")
  counts_by_type: Dict[str, int] = {}
  i_type = cols.index("type")
  for r in rows:
    counts_by_type[r[i_type]] = counts_by_type.get(r[i_type], 0) + 1
  if not dry_run:
    save_registry(cols, rows)
    n_upd = sync_sentiment_targets(counts_by_type)
    print(f"sentiment_targets count 同步更新 {n_upd} 项")
    REPORT_FILE.write_text(json.dumps(
      {"_meta": {"version": "7.5.0", "date": TODAY,
                       "total_institutions": len(rows),
                       "total_types": len(counts_by_type)},
             "categories": report, "type_counts": counts_by_type},
      ensure_ascii=False, indent=1), encoding="utf-8")
  print(f"registry 总数 {len(rows)} 家 / {len(counts_by_type)} 类")
  return report
def report_only() -> Dict[str, int]:
  reg = load_registry()
  cols, rows = reg["cols"], reg["rows"]
  i_type = cols.index("type")
  counts: Dict[str, int] = {}
  for r in rows:
    counts[r[i_type]] = counts.get(r[i_type], 0) + 1
  for t in sorted(counts, key=counts.get, reverse=True):
    print(f"  {counts[t]:>5}  {t}")
  print(f"合计 {len(rows)} 家 / {len(counts)} 类")
  return counts
if __name__ == "__main__":
  ap = argparse.ArgumentParser(description="v7.0.0 机构名单扩充引擎")
  ap.add_argument("--dry-run", action="store_true", help="只统计不写文件")
  ap.add_argument("--report", action="store_true", help="只打印当前统计")
  ap.add_argument("--only", default="", help="只处理某类别（curated 文件名）")
  args = ap.parse_args()
  if args.report:
    report_only()
  else:
    run(dry_run=args.dry_run, only=args.only)
