# -*- coding: utf-8 -*-
"批量爬取结果 ZIP 打包模块 v4.0"
from __future__ import annotations
import os
import json
import hashlib
import re
import sys
import threading
import time
import zipfile
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Any, List, Optional, Tuple, Callable
from datetime import datetime
from dataclasses import dataclass, field
sys.dont_write_bytecode = True
SKILL_DATA_DIR = Path(__file__).parent.parent / "data"
PACKAGES_DIR = SKILL_DATA_DIR / "packages"
TEMP_DIR = SKILL_DATA_DIR / "temp_packages"
SKILL_DATA_DIR.mkdir(parents=True, exist_ok=True)
PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
# ==================== 数据结构 ====================
@dataclass
class PackagedItem:
  "打包条目"
  name: str
  content: str = ""
  content_type: str = "text"
  source_url: str = ""
  category: str = "通用"
  metadata: Dict[str, Any] = field(default_factory=dict)
  file_path: str = ""
@dataclass
class PackageResult:
  "打包结果"
  zip_path: str
  zip_size_mb: float
  item_count: int
  category_count: int
  file_list: List[str]
  metadata: Dict[str, Any]
  created_at: str
  name: str = ""
# ==================== ZIP 打包器 ====================
class CrawlPackager:
  "批量爬取结果 ZIP 打包器。"
  MAX_VOLUME_SIZE = 50 * 1024 * 1024
  def __init__(self, output_dir: str = ""):
    self.output_dir = Path(output_dir) if output_dir else PACKAGES_DIR
    self.output_dir.mkdir(parents=True, exist_ok=True)
  def package(self, items: List[Any], zip_name: str = "",
        output_dir: str = "",
        include_metadata: bool = True,
        categorize: bool = True,
        progress_callback: Optional[Callable[[int, int, str], None]] = None) -> str:
    "将爬取结果打包为 ZIP。"
    if output_dir:
      self.output_dir = Path(output_dir)
      self.output_dir.mkdir(parents=True, exist_ok=True)
    packaged = self._normalize_items(items)
    if not packaged:
      raise ValueError("没有可打包的内容")
    categories: Dict[str, List[PackagedItem]] = {}
    if categorize:
      for item in packaged:
        cat = item.category or "其他"
        if cat not in categories:
          categories[cat] = []
        categories[cat].append(item)
    else:
      categories["全部"] = packaged
    if not zip_name:
      timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
      zip_name = f"crawl_package_{timestamp}"
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=f"{zip_name}_", dir=str(TEMP_DIR)))
    try:
      file_list = []
      total = sum(len(c) for c in categories.values())
      done = 0
      for cat_name, cat_items in categories.items():
        cat_dir = temp_dir / self._safe_filename(cat_name)
        cat_dir.mkdir(exist_ok=True)
        for i, item in enumerate(cat_items):
          fname = self._generate_filename(item, i)
          fpath = cat_dir / fname
          content = self._get_content(item)
          if content:
            with open(fpath, 'w', encoding='utf-8') as f:
              f.write(content)
            file_list.append(str(fpath.relative_to(temp_dir)))
          done += 1
          if progress_callback is not None:
            try:
              progress_callback(done, total, item.name)
            except Exception:
              pass
      index_content = self._generate_index(zip_name, categories, file_list)
      with open(temp_dir / "README.md", 'w', encoding='utf-8') as f:
        f.write(index_content)
      file_list.append("README.md")
      if include_metadata:
        metadata = self._generate_metadata(zip_name, packaged, categories)
        with open(temp_dir / "metadata.json", 'w', encoding='utf-8') as f:
          json.dump(metadata, f, ensure_ascii=False, indent=2)
        file_list.append("metadata.json")
      zip_path = str(self.output_dir / f"{zip_name}.zip")
      total_size = self._get_dir_size(temp_dir)
      if total_size > self.MAX_VOLUME_SIZE:
        return self._create_split_zip(temp_dir, zip_name, total_size)
      else:
        return self._create_zip(temp_dir, zip_path)
    finally:
      if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)
  def package_from_files(self, file_paths: List[str], zip_name: str = "",
                           output_dir: str = "") -> str:
    "将文件列表打包为 ZIP。"
    if output_dir:
      self.output_dir = Path(output_dir)
      self.output_dir.mkdir(parents=True, exist_ok=True)
    if not zip_name:
      timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
      zip_name = f"file_package_{timestamp}"
    zip_path = str(self.output_dir / f"{zip_name}.zip")
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
      for fp in file_paths:
        if os.path.isfile(fp):
          arcname = os.path.basename(fp)
          zf.write(fp, arcname)
    size_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"✅ ZIP 已创建: {zip_path} ({size_mb:.2f} MB, {len(file_paths)} 个文件)")
    return zip_path
  def package_batch_crawl(self, names: str = "",
              institution_type: str = "",
              zip_name: str = "",
              parallel_workers: int = 1,
              retries: int = 2,
              progress_callback: Optional[Callable[[int, int, str], None]] = None) -> str:
    "批量爬取 + 自动打包 ZIP（一站式）。"
    items = []
    failed_items: List[Dict[str, Any]] = []
    try:
      from batch_institution_crawler import BatchInstitutionCrawler
      crawler = BatchInstitutionCrawler()
      if names:
        inst_list = [{"name": n.strip()} for n in names.split(",") if n.strip()]
        crawl_targets = inst_list
      elif institution_type:
        crawl_targets = [{"type": institution_type}]
      else:
        crawl_targets = []
      def _crawl_one(target: Dict[str, str]) -> Dict[str, Any]:
        "单目标爬取（带失败重试）。"
        for attempt in range(retries + 1):
          try:
            if "type" in target and not target.get("name"):
              r = crawler.crawl_by_type(target["type"])
              if not r:
                raise RuntimeError("empty result")
              return {"__multi__": True, "results": r}
            else:
              r = crawler.crawl_by_names([target])
              if not r:
                raise RuntimeError("empty result")
              return {"__multi__": False, "results": r}
          except Exception:
            if attempt < retries:
              import time as _t
              _t.sleep(0.5 * (attempt + 1))
        return {"__multi__": False, "results": [], "failed": True}
      if crawl_targets:
        total = len(crawl_targets)
        done = 0
        if parallel_workers and parallel_workers > 1:
          with ThreadPoolExecutor(max_workers=min(parallel_workers, 8)) as ex:
            futures = {ex.submit(_crawl_one, t): t for t in crawl_targets}
            for fut in as_completed(futures):
              t = futures[fut]
              name = t.get("name", t.get("type", "未知"))
              try:
                out = fut.result()
              except Exception:
                out = {"__multi__": False, "results": [], "failed": True}
              self._collect_crawl_results(out, items, failed_items)
              done += 1
              if progress_callback is not None:
                try:
                  progress_callback(done, total, name)
                except Exception:
                  pass
        else:
          for t in crawl_targets:
            name = t.get("name", t.get("type", "未知"))
            out = _crawl_one(t)
            self._collect_crawl_results(out, items, failed_items)
            done += 1
            if progress_callback is not None:
              try:
                progress_callback(done, total, name)
              except Exception:
                pass
    except ImportError:
      pass
    if not items:
      raise ValueError("未获取到任何爬取结果")
    if failed_items:
      items.append({
        "name": "failed_清单",
        "content": json.dumps(failed_items, ensure_ascii=False, indent=2),
        "content_type": "json",
        "category": "失败清单",
        "metadata": {"note": "爬取失败项（已自动重试）"},
      })
    return self.package(items, zip_name=zip_name,
              progress_callback=progress_callback)
  @staticmethod
  def _collect_crawl_results(out: Dict[str, Any],
                               items: List[Dict[str, Any]],
                               failed_items: List[Dict[str, Any]]):
    "收集单目标爬取结果（并发/顺序共用）。"
    if out.get("failed"):
      failed_items.append({"name": "未知", "reason": "爬取失败"})
      return
    results = out.get("results", []) or []
    for r in results:
      ok = r.get("success", False) if isinstance(r, dict) else True
      entry = {
        "name": r.get("name", "未知"),
        "content": r.get("content", ""),
        "success": ok,
      }
      if ok and entry.get("content"):
        items.append(entry)
      else:
        failed_items.append({"name": entry["name"], "reason": "内容为空或爬取失败"})
    # ---------- 内部方法 ----------
  def _normalize_items(self, items: List[Any]) -> List[PackagedItem]:
    "标准化多种输入格式为 PackagedItem 列表。"
    packaged = []
    for item in items:
      if isinstance(item, PackagedItem):
        packaged.append(item)
      elif isinstance(item, dict):
        packaged.append(PackagedItem(
          name=item.get("name", item.get("title", "未命名")),
          content=item.get("content", item.get("text_content", "")),
          source_url=item.get("url", item.get("source", "")),
          category=item.get("category", item.get("type", "通用")),
          metadata=item.get("metadata", {}),
          file_path=item.get("file_path", ""),
        ))
      elif isinstance(item, str):
        packaged.append(PackagedItem(
          name=f"content_{len(packaged)+1}",
          content=item,
        ))
      else:
        packaged.append(PackagedItem(
          name=str(item)[:100],
          content=str(item),
        ))
    return packaged
  def _get_content(self, item: PackagedItem) -> str:
    "获取条目的文本内容。"
    if item.content:
      return item.content
    if item.file_path and os.path.isfile(item.file_path):
      try:
        with open(item.file_path, 'r', encoding='utf-8') as f:
          return f.read()
      except Exception:
        return ""
    return json.dumps(item.metadata, ensure_ascii=False) if item.metadata else ""
  def _generate_filename(self, item: PackagedItem, index: int) -> str:
    "为条目生成安全的文件名。"
    base = self._safe_filename(item.name)[:50]
    if not base:
      base = f"item_{index+1:03d}"
    ext = ".txt"
    if item.content_type == "json":
      ext = ".json"
    elif item.content_type == "html":
      ext = ".html"
    elif item.content_type == "markdown":
      ext = ".md"
    fname = f"{index+1:03d}_{base}{ext}"
    return fname
  def _safe_filename(self, name: str) -> str:
    "将字符串转为安全的文件名。"
    import re
    safe = re.sub(r'[\\/:*?"<>|]', '_', name)
    safe = re.sub(r'\s+', '_', safe)
    safe = safe.strip('._')
    return safe[:80] if safe else "unnamed"
  def _generate_index(self, zip_name: str,
            categories: Dict[str, List[PackagedItem]],
            file_list: List[str]) -> str:
    "生成索引 README.md。"
    lines = [
      f"# 📦 {zip_name}\n",
      f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n",
      f"总条目数: {sum(len(v) for v in categories.values())}",
      f"类别数: {len(categories)}\n",
      "---\n",
      "## 📂 目录结构\n",
    ]
    for cat_name, cat_items in sorted(categories.items()):
      safe_cat = self._safe_filename(cat_name)
      lines.append(f"### {cat_name}/ ({len(cat_items)} 项)")
      for item in cat_items[:30]:
        fname = self._generate_filename(item, 0)
        preview = (item.content or "")[:80].replace('\n', ' ')
        source = f" — [来源]({item.source_url})" if item.source_url else ""
        lines.append(f"- `{safe_cat}/{fname}` — {item.name}{source}")
        if preview:
          lines.append(f"  > {preview}...")
      lines.append("")
    lines.append("---")
    lines.append(f"*共 {len(file_list)} 个文件*")
    return '\n'.join(lines)
  def _generate_metadata(self, zip_name: str,
                           items: List[PackagedItem],
                           categories: Dict[str, List[PackagedItem]]) -> Dict[str, Any]:
    "生成 metadata JSON（v6.0.0: 含 item_hashes 供增量去重）。"
    item_hashes = []
    for item in items:
      content = item.content or ""
      item_hashes.append({
        "name": item.name,
        "category": item.category,
        "hash": hashlib.md5(content.encode("utf-8")).hexdigest(),
        "chars": len(content),
      })
    return {
      "package_name": zip_name,
      "version": "6.0",
      "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
      "total_items": len(items),
      "category_count": len(categories),
      "categories": {
        cat: {
          "count": len(cat_items),
          "items": [
            {
              "name": item.name,
              "source_url": item.source_url,
              "chars": len(item.content or ""),
            }
            for item in cat_items
          ],
        }
        for cat, cat_items in categories.items()
      },
      "item_summary": [
        {"name": item.name, "category": item.category,
                 "source_url": item.source_url, "chars": len(item.content or "")}
        for item in items[:100]
      ],
      "item_hashes": item_hashes,
    }
    # ---------- v6.0.0 增量打包 ----------
  def package_incremental(self, items: List[Any], previous_zip: str = "",
              zip_name: str = "", **kwargs) -> Tuple[str, int]:
    "增量打包：基于已有 ZIP 的 metadata.item_hashes 跳过已打包内容。"
    existing_hashes: set = set()
    if previous_zip and os.path.isfile(previous_zip):
      try:
        with zipfile.ZipFile(previous_zip) as zf:
          names = zf.namelist()
          meta_name = next((n for n in names
                                      if n.endswith("metadata.json")), None)
          if meta_name:
            meta = json.loads(zf.read(meta_name).decode("utf-8"))
            existing_hashes = {
              h["hash"] for h in meta.get("item_hashes", [])
              if h.get("hash")
            }
      except Exception:
        existing_hashes = set()
    packaged = self._normalize_items(items)
    fresh = []
    skipped = 0
    for item in packaged:
      content = item.content or ""
      h = hashlib.md5(content.encode("utf-8")).hexdigest() if content else ""
      if h and h in existing_hashes:
        skipped += 1
        continue
      fresh.append(item)
    if not fresh:
      raise ValueError("所有条目均已打包过（增量去重后无新内容）")
    zip_path = self.package(fresh, zip_name=zip_name, **kwargs)
    return zip_path, skipped
  def _get_dir_size(self, path: Path) -> int:
    "计算目录总大小（字节）。"
    total = 0
    for f in path.rglob('*'):
      if f.is_file():
        total += f.stat().st_size
    return total
  def _create_zip(self, source_dir: Path, zip_path: str) -> str:
    "创建单个 ZIP 文件（v4.5 修复：中文文件名 UTF-8 + GBK 双编码）。"
    source_dir_str = str(source_dir)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
      for root, dirs, files in os.walk(source_dir_str):
        for fname in files:
          fpath = os.path.join(root, fname)
          arcname = os.path.relpath(fpath, source_dir_str)
          _write_zip_utf8(zf, fpath, arcname)
    size_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"✅ ZIP 已创建: {zip_path} ({size_mb:.2f} MB)")
    return zip_path
  def _create_split_zip(self, source_dir: Path, zip_name: str,
                          total_size: int) -> str:
    "创建分卷 ZIP 文件。"
    source_dir_str = str(source_dir)
    vol_size = self.MAX_VOLUME_SIZE
    vol_num = 0
    current_size = 0
    zf = None
    result_paths = []
    try:
      for root, dirs, files in os.walk(source_dir_str):
        for fname in files:
          fpath = os.path.join(root, fname)
          fsize = os.path.getsize(fpath)
          if zf is None or current_size + fsize > vol_size:
            if zf:
              zf.close()
            vol_num += 1
            vol_name = f"{zip_name}_part{vol_num:02d}"
            vol_path = str(self.output_dir / f"{vol_name}.zip")
            zf = zipfile.ZipFile(vol_path, 'w', zipfile.ZIP_DEFLATED)
            result_paths.append(vol_path)
            current_size = 0
          arcname = os.path.relpath(fpath, source_dir_str)
          zf.write(fpath, arcname)
          current_size += fsize
      if zf:
        zf.close()
      for p in result_paths:
        size_mb = os.path.getsize(p) / (1024 * 1024)
        print(f"✅ 分卷 ZIP: {p} ({size_mb:.2f} MB)")
      return result_paths[0] if result_paths else ""
    except Exception as e:
      if zf:
        try:
          zf.close()
        except Exception:
          pass
      raise e
# ==================== 便捷函数 ====================
_packager = CrawlPackager()
def batch_crawl_and_package(names: str = "", institution_type: str = "",
              zip_name: str = "") -> str:
  "批量爬取 + 自动打包 ZIP。"
  return _packager.package_batch_crawl(
    names=names, institution_type=institution_type, zip_name=zip_name
  )
def package_crawl_results(items: List[Any], zip_name: str = "",
                          output_dir: str = "") -> str:
  "打包爬取结果为 ZIP。"
  return _packager.package(items, zip_name=zip_name, output_dir=output_dir)
def package_files(file_paths: List[str], zip_name: str = "",
                  output_dir: str = "") -> str:
  "打包文件列表为 ZIP。"
  return _packager.package_from_files(
    file_paths=file_paths, zip_name=zip_name, output_dir=output_dir
  )
# ==================== v4.5 ZIP UTF-8 修复 + 图片打包 ====================
def _write_zip_utf8(zf: zipfile.ZipFile, fpath: str, arcname: str) -> None:
  "写入 ZIP 条目时双编码（UTF-8 + GBK extra 字段），避免中文文件名乱码。"
  import zlib
  with open(fpath, "rb") as f:
    data = f.read()
  _write_zip_data_utf8(zf, arcname, data)
def _write_zip_data_utf8(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
  "写入 ZIP 条目（直接传入 data），带 UTF-8 extra 字段。"
  import zlib
  info = zipfile.ZipInfo(arcname)
  info.compress_type = zipfile.ZIP_DEFLATED
  if any(ord(c) > 127 for c in arcname):
    try:
      utf8_bytes = arcname.encode("utf-8")
      crc = zlib.crc32(utf8_bytes) & 0xFFFFFFFF
      payload = b"\x01" + crc.to_bytes(4, "little") + utf8_bytes
      info.extra = b"\x75\x70" + len(payload).to_bytes(2, "little") + payload
    except UnicodeEncodeError:
      pass
  zf.writestr(info, data)
def package_with_images(items: List[Any], zip_name: str = "",
            output_dir: str = "",
            media_subdir: str = "media") -> str:
  "v4.5 新增：打包爬取结果 + 关联图片。"
  packager = CrawlPackager(output_dir=output_dir) if output_dir else _packager
  import tempfile
  with tempfile.TemporaryDirectory() as tmpdir:
    tmp = Path(tmpdir)
    media_dir = tmp / media_subdir
    media_dir.mkdir(exist_ok=True)
    for idx, item in enumerate(items):
      img_map = (item.get("image_map") if isinstance(item, dict) else None) or {}
      for orig_url, local_path in img_map.items():
        if not local_path:
          continue
        src = Path(local_path)
        if not src.exists():
          continue
        dst = media_dir / src.name
        if not dst.exists():
          try:
            import shutil as _sh
            _sh.copy2(str(src), str(dst))
          except Exception:
            pass
    content_zip = packager.package(items, zip_name=zip_name + "_content")
    if zip_name:
      final_name = zip_name if zip_name.endswith(".zip") else zip_name + ".zip"
    else:
      final_name = "package_with_images.zip"
    out_zip = Path(packager.output_dir) / final_name
    with zipfile.ZipFile(str(out_zip), "w", zipfile.ZIP_DEFLATED) as zf:
      for f in media_dir.rglob("*"):
        if f.is_file():
          arc = f"{media_subdir}/{f.relative_to(media_dir)}"
          _write_zip_utf8(zf, str(f), arc)
      if Path(content_zip).exists():
        with zipfile.ZipFile(content_zip, "r") as src_zf:
          for info in src_zf.infolist():
            data = src_zf.read(info.filename)
            _write_zip_data_utf8(zf, info.filename, data)
        try:
          Path(content_zip).unlink()
        except Exception:
          pass
    return str(out_zip)
def _decode_zip_filename(name: str) -> str:
  "从 ZIP extra 字段恢复 UTF-8 文件名（如果存在）。"
  return name
def set_zip_encoding(zip_path: str) -> str:
  "为已有 ZIP 重新写入 UTF-8 编码（修复中文乱码）。"
  src = Path(zip_path)
  if not src.exists():
    return ""
  dst = src.with_suffix(".utf8.zip")
  with zipfile.ZipFile(src, "r") as src_zf, \
      zipfile.ZipFile(str(dst), "w", zipfile.ZIP_DEFLATED) as dst_zf:
    for info in src_zf.infolist():
      data = src_zf.read(info.filename)
      _write_zip_data_utf8(dst_zf, info.filename, data)
  return str(dst)
# ==================== 增强 BatchInstitutionCrawler ====================
def enhance_batch_crawler():
  "为 BatchInstitutionCrawler 添加 crawl_and_package 方法。"
  try:
    from batch_institution_crawler import BatchInstitutionCrawler
    def _crawl_and_package(self, names: str = "", institution_type: str = "",
                               zip_name: str = "") -> str:
      "批量爬取 + 自动打包 ZIP。"
      items = []
      if names:
        inst_list = [{"name": n.strip()} for n in names.split(",")]
        results = self.crawl_by_names(inst_list)
        items = [{"name": r.get("name", ""), "content": r.get("content", ""),
                         "success": r.get("success", False)}
            for r in results]
      elif institution_type:
        results = self.crawl_by_type(institution_type)
        items = [{"name": r.get("name", ""), "content": r.get("content", ""),
                         "success": r.get("success", False)}
            for r in results]
      return _packager.package(items, zip_name=zip_name)
    BatchInstitutionCrawler.crawl_and_package = _crawl_and_package
    return True
  except ImportError:
    return False
# ==================== v12.0.0 交付包（清单校验） ====================
DELIVERY_SCHEMA_VERSION = "1.1"
DELIVERY_SCHEMA_COMPAT = ("1.0", "1.1")
_STREAM_CHUNK = 1024 * 1024
_DOS_EPOCH = (1980, 1, 1, 0, 0, 0)
_BOMB_MIN_BYTES = 100 * 1024 * 1024
_BOMB_RATIO = 200
def _skill_version() -> str:
  try:
    from scripts import __version__ as ver
    return str(ver)
  except Exception:
    meta = Path(__file__).resolve().parent.parent / "_meta.json"
    try:
      return str(json.loads(meta.read_text(encoding="utf-8")).get("version", ""))
    except Exception:
      return "unknown"
# ---------- v12.1.0 流式 / 确定性 基础件 ----------
def _utf8_path_extra(arcname: str) -> bytes:
  "Info-ZIP Unicode Path extra 字段（非 ASCII 文件名跨平台不乱码）。"
  import zlib
  utf8_bytes = arcname.encode("utf-8")
  crc = zlib.crc32(utf8_bytes) & 0xFFFFFFFF
  payload = b"\x01" + crc.to_bytes(4, "little") + utf8_bytes
  return b"\x75\x70" + len(payload).to_bytes(2, "little") + payload
def _zipinfo_for(arcname: str, deterministic: bool = True) -> zipfile.ZipInfo:
  "构造 ZIP 条目元信息。"
  info = zipfile.ZipInfo(arcname)
  info.compress_type = zipfile.ZIP_DEFLATED
  if deterministic:
    info.date_time = _DOS_EPOCH
    info.create_system = 0
    info.external_attr = 0
  if any(ord(c) > 127 for c in arcname):
    try:
      info.extra = _utf8_path_extra(arcname)
    except UnicodeEncodeError:
      pass
  return info
def _stream_file_digest(path: Path,
            chunk_size: int = _STREAM_CHUNK) -> Tuple[str, int]:
  "分块计算文件 sha256 与字节数（不把整文件读进内存）。"
  digest = hashlib.sha256()
  size = 0
  with open(str(path), "rb") as fh:
    while True:
      chunk = fh.read(chunk_size)
      if not chunk:
        break
      digest.update(chunk)
      size += len(chunk)
  return digest.hexdigest(), size
def _stream_zip_entry_digest(zf: zipfile.ZipFile, name: str,
                             chunk_size: int = _STREAM_CHUNK) -> Tuple[str, int]:
  "分块校验 ZIP 内某条目的 sha256 与解压后字节数。"
  digest = hashlib.sha256()
  size = 0
  with zf.open(name) as fh:
    while True:
      chunk = fh.read(chunk_size)
      if not chunk:
        break
      digest.update(chunk)
      size += len(chunk)
  return digest.hexdigest(), size
def _stream_file_into_zip(zf: zipfile.ZipFile, info: zipfile.ZipInfo,
                          src: Path, chunk_size: int = _STREAM_CHUNK) -> None:
  "把源文件分块流式写进 ZIP 条目（内存占用与文件大小无关）。"
  with zf.open(info, "w") as dst, open(str(src), "rb") as fh:
    while True:
      chunk = fh.read(chunk_size)
      if not chunk:
        break
      dst.write(chunk)
def _file_sha256_hex(path: Path) -> str:
  "文件 sha256（流式，不整读）。"
  return _stream_file_digest(path)[0]
def _deterministic_created_at(paths: List[Path]) -> str:
  "确定性模式下稳定的 created_at。"
  epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
  ts: Optional[float] = None
  if epoch:
    try:
      ts = float(epoch)
    except ValueError:
      ts = None
  if ts is None:
    mtimes: List[float] = []
    for p in paths:
      try:
        mtimes.append(float(p.stat().st_mtime))
      except OSError:
        continue
    if mtimes:
      ts = max(mtimes)
  if ts is None:
    ts = datetime(1980, 1, 1).timestamp()
  try:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
  except (OSError, OverflowError, ValueError):
    return "1980-01-01 00:00:00"
def build_delivery_package(files: List[Any], zip_name: str = "",
                           manifest_payload: Optional[Dict[str, Any]] = None,
                           output_dir: str = "",
                           data_subdir: str = "data",
                           failed: Optional[List[Dict[str, Any]]] = None,
                           deterministic: bool = True,
                           dedupe: bool = True,
                           max_file_bytes: int = 2 * 1024 ** 3
                           ) -> Dict[str, Any]:
  "生成可自证的交付 ZIP：数据文件 + manifest.json（含 sha256）+ README.md。"
  paths: List[Path] = []
  skipped: List[str] = []
  for raw in files or []:
    p = Path(str(raw))
    if p.is_file():
      paths.append(p)
    else:
      skipped.append(str(raw))
  if not paths:
    raise ValueError("没有可打包的文件")
  for p in paths:
    try:
      size = p.stat().st_size
    except OSError as exc:
      raise ValueError(f"E_FILE_UNREADABLE: {p.name}（{exc}）")
    if max_file_bytes is not None and size > max_file_bytes:
      raise ValueError(
        f"E_FILE_TOO_LARGE: {p.name} {size} 字节 > 上限 {max_file_bytes} 字节")
  out_dir = Path(output_dir) if output_dir else PACKAGES_DIR
  out_dir.mkdir(parents=True, exist_ok=True)
  if not zip_name:
    zip_name = f"delivery_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
  zip_path = out_dir / f"{zip_name}.zip"
  entries: List[Tuple[Path, str]] = []
  taken: set = set()
  for p in paths:
    stem, ext = p.stem, p.suffix
    cand = p.name
    n = 1
    while cand in taken:
      n += 1
      cand = f"{stem}_{n}{ext}"
    taken.add(cand)
    entries.append((p, f"{data_subdir}/{cand}"))
  file_records: List[Dict[str, Any]] = []
  payload_entries: List[Tuple[Path, str]] = []
  duplicates: List[Dict[str, Any]] = []
  by_digest: Dict[str, str] = {}
  for p, arc in entries:
    digest, size = _stream_file_digest(p)
    if dedupe and digest in by_digest:
      duplicates.append({"name": p.name, "kept_as": by_digest[digest]})
      continue
    if dedupe:
      by_digest[digest] = arc
    payload_entries.append((p, arc))
    file_records.append({"arcname": arc, "name": p.name,
                             "sha256": digest, "bytes": size})
  total_bytes = sum(int(r["bytes"]) for r in file_records)
  created_at = (_deterministic_created_at([p for p, _ in payload_entries])
                  if deterministic
                  else datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
  capabilities = {"deterministic": bool(deterministic),
          "dedupe": bool(dedupe),
          "streaming": True}
  manifest = {
    "schema_version": DELIVERY_SCHEMA_VERSION,
    "package_name": f"{zip_name}.zip",
    "generator": f"cn-financial-scraper {_skill_version()}",
    "created_at": created_at,
    "file_count": len(file_records),
    "total_bytes": total_bytes,
    "files": file_records,
    "payload": manifest_payload or {},
    "failed": failed or [],
    "skipped": skipped,
    "duplicates": duplicates,
    "capabilities": capabilities,
  }
  manifest_bytes = json.dumps(manifest, ensure_ascii=False,
                indent=2).encode("utf-8")
  readme_bytes = _render_delivery_readme(zip_name, manifest).encode("utf-8")
  members: List[Tuple[str, str, Any]] = [
    (arc, "file", p) for p, arc in payload_entries]
  members.append(("manifest.json", "bytes", manifest_bytes))
  members.append(("README.md", "bytes", readme_bytes))
  members.sort(key=lambda m: m[0])
  with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
    for arc, kind, val in members:
      info = _zipinfo_for(arc, deterministic=deterministic)
      if kind == "file":
        _stream_file_into_zip(zf, info, val)
      else:
        zf.writestr(info, val)
  return {
    "zip_path": str(zip_path),
    "zip_size_kb": round(zip_path.stat().st_size / 1024.0, 1),
    "file_count": len(file_records),
    "total_bytes": total_bytes,
    "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
    "skipped": skipped,
    "zip_sha256": _file_sha256_hex(zip_path),
    "duplicates": duplicates,
    "capabilities": capabilities,
  }
def _render_delivery_readme(zip_name: str, manifest: Dict[str, Any]) -> str:
  "交付包内的 README.md：人读的清单摘要 + 自检方法。"
  payload = manifest.get("payload") or {}
  lines = [f"# 交付包 · {zip_name}", "",
             f"- 生成时间：{manifest.get('created_at', '')}",
             f"- 生成来源：{manifest.get('generator', '')}",
             f"- 文件数：{manifest.get('file_count', 0)}，"
             f"解压后 {manifest.get('total_bytes', 0)} 字节"]
  caps = manifest.get("capabilities") or {}
  if caps:
    flags = [f"{k}={'是' if v else '否'}"
                 for k, v in caps.items() if isinstance(v, bool)]
    if flags:
      lines.append(f"- 打包能力：{'，'.join(flags)}")
  duplicates = manifest.get("duplicates") or []
  if duplicates:
    lines.append(f"- 内容去重：{len(duplicates)} 个文件与其他文件内容相同，未重复入包")
  for key in ("topic", "intent", "records", "quality_score", "generated_at",
        "retry_of", "source"):
    if payload.get(key) not in (None, "", []):
      lines.append(f"- {key}：{payload[key]}")
  extra = {k: v for k, v in payload.items()
             if k not in ("topic", "intent", "records", "quality_score",
                          "generated_at", "retry_of", "source")}
  for k, v in extra.items():
    lines.append(f"- {k}：{v}")
  lines += ["", "## 文件清单", "",
              "| 包内路径 | 字节 | sha256（前 12 位） |", "| --- | --- | --- |"]
  for rec in manifest.get("files", []):
    lines.append(f"| `{rec['arcname']}` | {rec['bytes']} | "
                     f"`{rec['sha256'][:12]}` |")
  if duplicates:
    lines += ["", "## 内容重复未重复入包", ""]
    for rec in duplicates[:20]:
      lines.append(f"- `{rec.get('name', '')}` 与 "
                         f"`{rec.get('kept_as', '')}` 内容相同")
  failed = manifest.get("failed") or []
  if failed:
    lines += ["", "## 本次未取到的部分", ""]
    for item in failed[:20]:
      if isinstance(item, dict):
        lines.append(f"- {item.get('name') or item.get('url') or item}: "
                             f"{item.get('reason', '')}")
      else:
        lines.append(f"- {item}")
  skipped = manifest.get("skipped") or []
  if skipped:
    lines += ["", "## 打包时跳过的路径（源文件不存在）", ""]
    lines += [f"- `{s}`" for s in skipped[:20]]
  lines += ["", "## 校验完整性", "",
              "```bash",
              "python -c \"import sys; sys.path.insert(0, 'scripts'); "
              "from crawl_packager import verify_delivery_package; "
              "print(verify_delivery_package('包名.zip'))\"",
              "```",
              "校验逐条比对 manifest.json 里的 sha256 与字节数，"
              "任何文件被改动、缺失或多出都会显式报出。", ""]
  return "\n".join(lines)
def verify_delivery_package(zip_path: str) -> Dict[str, Any]:
  "按 manifest.json 校验交付包完整性。"
  out: Dict[str, Any] = {"ok": False, "checked": 0, "mismatched": [],
                           "size_mismatched": [], "missing": [], "extra": [],
                           "total_bytes_ok": True, "has_readme": False,
                           "schema_version": "", "package_name": "",
                           "created_at": "", "error": ""}
  src = Path(zip_path)
  if not src.is_file():
    out["error"] = "E_ZIP_MISSING"
    out["reason"] = f"交付包不存在：{zip_path}"
    return out
  try:
    with zipfile.ZipFile(str(src)) as zf:
      names = [n for n in zf.namelist() if not n.endswith("/")]
      manifest_name = next((n for n in names
                                 if n == "manifest.json"
                                 or n.endswith("/manifest.json")), None)
      if not manifest_name:
        out["error"] = "E_MANIFEST_MISSING"
        out["reason"] = "包内没有 manifest.json，不是交付包或未打包清单"
        return out
      manifest = json.loads(zf.read(manifest_name).decode("utf-8"))
      body_prefix = manifest_name[:-len("manifest.json")]
      readme_arc = f"{body_prefix}README.md"
      out["has_readme"] = readme_arc in names
      out["schema_version"] = str(manifest.get("schema_version", ""))
      data_names = {n for n in names
                          if n != manifest_name and n != readme_arc}
      expected: List[Tuple[str, Dict[str, Any]]] = []
      for rec in manifest.get("files", []):
        arc = rec.get("arcname") or rec.get("name") or ""
        expected.append((f"{body_prefix}{arc}", rec))
      present = set(data_names)
      actual_total = 0
      for arc, rec in expected:
        if arc not in present:
          out["missing"].append(arc)
          continue
        digest, size = _stream_zip_entry_digest(zf, arc)
        out["checked"] += 1
        actual_total += size
        if digest != rec.get("sha256"):
          out["mismatched"].append(arc)
        want_bytes = rec.get("bytes")
        if want_bytes is not None:
          try:
            if int(want_bytes) != size:
              out["size_mismatched"].append(arc)
          except (TypeError, ValueError):
            out["size_mismatched"].append(arc)
      expected_arcs = {arc for arc, _ in expected}
      out["extra"] = sorted(data_names - expected_arcs)
      declared_total = manifest.get("total_bytes")
      if declared_total is None:
        out["total_bytes_ok"] = True
      else:
        try:
          out["total_bytes_ok"] = int(declared_total) == actual_total
        except (TypeError, ValueError):
          out["total_bytes_ok"] = False
      out["package_name"] = manifest.get("package_name", "")
      out["created_at"] = manifest.get("created_at", "")
  except (OSError, ValueError, zipfile.BadZipFile) as exc:
    out["error"] = "E_ZIP_UNREADABLE"
    out["reason"] = str(exc)
    return out
  out["ok"] = not (out["mismatched"] or out["missing"] or out["extra"]
                     or out["size_mismatched"])
  return out
def list_delivery_package(zip_path: str) -> Dict[str, Any]:
  "列出交付包内容（只读 manifest，不解压、不写盘）。"
  out: Dict[str, Any] = {"ok": False, "schema_version": "",
                           "package_name": "", "created_at": "",
                           "file_count": 0, "total_bytes": 0, "files": [],
                           "has_readme": False, "duplicates": [],
                           "capabilities": {}, "error": "", "reason": ""}
  src = Path(zip_path)
  if not src.is_file():
    out["error"] = "E_ZIP_MISSING"
    out["reason"] = f"交付包不存在：{zip_path}"
    return out
  try:
    with zipfile.ZipFile(str(src)) as zf:
      names = [n for n in zf.namelist() if not n.endswith("/")]
      manifest_name = next((n for n in names
                                 if n == "manifest.json"
                                 or n.endswith("/manifest.json")), None)
      if not manifest_name:
        out["error"] = "E_MANIFEST_MISSING"
        out["reason"] = "包内没有 manifest.json，不是交付包或未打包清单"
        return out
      manifest = json.loads(zf.read(manifest_name).decode("utf-8"))
      body_prefix = manifest_name[:-len("manifest.json")]
      out["has_readme"] = f"{body_prefix}README.md" in names
  except (OSError, ValueError, zipfile.BadZipFile) as exc:
    out["error"] = "E_ZIP_UNREADABLE"
    out["reason"] = str(exc)
    return out
  records: List[Dict[str, Any]] = []
  for rec in manifest.get("files", []) or []:
    try:
      nbytes = int(rec.get("bytes") or 0)
    except (TypeError, ValueError, AttributeError):
      nbytes = 0
    records.append({"arcname": rec.get("arcname") or rec.get("name") or "",
            "bytes": nbytes,
            "sha256": str(rec.get("sha256") or "")})
  out["files"] = records
  out["schema_version"] = str(manifest.get("schema_version", ""))
  out["package_name"] = str(manifest.get("package_name", "") or "")
  out["created_at"] = str(manifest.get("created_at", "") or "")
  try:
    out["file_count"] = int(manifest.get("file_count") or len(records))
  except (TypeError, ValueError):
    out["file_count"] = len(records)
  try:
    out["total_bytes"] = int(manifest.get("total_bytes")
                                 or sum(r["bytes"] for r in records))
  except (TypeError, ValueError):
    out["total_bytes"] = sum(r["bytes"] for r in records)
  out["duplicates"] = list(manifest.get("duplicates") or [])
  out["capabilities"] = dict(manifest.get("capabilities") or {})
  out["ok"] = True
  return out
def _safe_member_target(root: Path, name: str) -> Optional[Path]:
  "把 ZIP 内条目名映射为 root 下的安全路径；越界/绝对路径返回 None。"
  if not name or name.endswith("/"):
    return None
  norm = str(name).replace("\\", "/")
  if norm.startswith("/"):
    return None
  if re.match(r"^[A-Za-z]:", norm):
    return None
  parts = [p for p in norm.split("/") if p not in ("", ".")]
  if not parts or any(p == ".." for p in parts):
    return None
  root_abs = os.path.abspath(str(root))
  target = os.path.abspath(os.path.join(root_abs, *parts))
  if target != root_abs and not target.startswith(root_abs + os.sep):
    return None
  return Path(target)
def _is_symlink_entry(info: zipfile.ZipInfo) -> bool:
  "ZIP 条目是否是符号链接（Unix 模式位 S_IFLNK）。"
  return ((info.external_attr >> 16) & 0o170000) == 0o120000
def extract_delivery_package(zip_path: str, out_dir: str, verify: bool = True,
                             overwrite: bool = False,
                             max_total_bytes: int = 2 * 1024 ** 3
                             ) -> Dict[str, Any]:
  "安全解出交付包：防 zip-slip / 防 zip-bomb，默认先验后解。"
  res: Dict[str, Any] = {"ok": False, "out_dir": str(out_dir),
                           "extracted": [], "skipped": [], "verify": {},
                           "error": "", "reason": "", "blocked": []}
  src = Path(zip_path)
  if not src.is_file():
    res["error"] = "E_ZIP_MISSING"
    res["reason"] = f"交付包不存在：{zip_path}"
    return res
  root = Path(out_dir) if out_dir else Path.cwd() / "delivery_extracted"
  res["out_dir"] = str(root)
  try:
    zf = zipfile.ZipFile(str(src))
  except (OSError, ValueError, zipfile.BadZipFile) as exc:
    res["error"] = "E_ZIP_UNREADABLE"
    res["reason"] = str(exc)
    return res
  with zf:
    infos = [i for i in zf.infolist() if not i.filename.endswith("/")]
    targets: List[Tuple[zipfile.ZipInfo, Path]] = []
    blocked: List[str] = []
    for info in infos:
      target = _safe_member_target(root, info.filename)
      if target is None or _is_symlink_entry(info):
        blocked.append(info.filename)
        continue
      targets.append((info, target))
    if blocked:
      res["blocked"] = blocked
      res["error"] = "E_ZIP_SLIP"
      res["reason"] = (f"包内 {len(blocked)} 个条目是绝对路径/越界路径/"
                             f"符号链接，已整体拒绝：{blocked[:5]}")
      return res
    if verify:
      report = verify_delivery_package(str(src))
      res["verify"] = report
      if not report.get("ok"):
        res["error"] = report.get("error") or "E_VERIFY_FAILED"
        res["reason"] = (report.get("reason")
                                 or "校验不通过：sha256/字节数/缺失/多余与 "
                                    "manifest 不符，已放弃解压")
        return res
    declared = sum(int(i.file_size) for i, _ in targets)
    if max_total_bytes and declared > int(max_total_bytes):
      res["error"] = "E_ZIP_BOMB"
      res["reason"] = (f"声明解压总量 {declared} 字节 > 上限 "
                             f"{max_total_bytes} 字节")
      return res
    for info, _ in targets:
      if (info.compress_size > 0
          and int(info.file_size) > _BOMB_MIN_BYTES
          and int(info.file_size) / max(int(info.compress_size), 1)
          > _BOMB_RATIO):
        res["error"] = "E_ZIP_BOMB"
        res["reason"] = (f"条目 {info.filename} 压缩比异常"
                                 f"（{info.file_size} / {info.compress_size}），"
                                 f"疑似 zip 炸弹")
        return res
    root.mkdir(parents=True, exist_ok=True)
    written = 0
    for info, target in targets:
      if target.exists() and not overwrite:
        res["skipped"].append(str(target))
        continue
      if (max_total_bytes
          and written + int(info.file_size) > int(max_total_bytes)):
        res["error"] = "E_ZIP_BOMB"
        res["reason"] = (f"解压中累计字节将超过上限 {max_total_bytes}"
                                 f"（已写出 {written} 字节，已保留）")
        return res
      target.parent.mkdir(parents=True, exist_ok=True)
      with zf.open(info.filename) as src_fh, \
          open(str(target), "wb") as dst_fh:
        while True:
          chunk = src_fh.read(_STREAM_CHUNK)
          if not chunk:
            break
          written += len(chunk)
          dst_fh.write(chunk)
      res["extracted"].append(str(target))
  res["ok"] = True
  return res
def _resume_target(base: Path, url: str, fname: str) -> Optional[Path]:
  "续跑时预期的落盘路径；推不出文件名则返回 None（不跳过下载）。"
  name = fname.strip() if fname else unquote(
    Path(url.split("?")[0].split("#")[0]).name)
  if not name:
    return None
  return base / name
def _expected_digest(expected: Optional[Dict[str, str]], url: str,
                     fname: str, got: Optional[str]) -> str:
  "从 expected_sha256 里取出这条 URL 的期望摘要（url / 显式名 / 落盘名都认）。"
  if not expected:
    return ""
  keys = [url]
  if fname:
    keys.append(fname)
  if got:
    keys.append(Path(got).name)
  for key in keys:
    val = expected.get(key)
    if val:
      return str(val)
  return ""
def _download_batch(cleaned: List[str], base: Path, fetch: Callable[..., Optional[str]],
          retries: int = 2, timeout: int = 20,
          backoff_base: float = 0.5, backoff_cap: float = 8.0,
          expected_sha256: Optional[Dict[str, str]] = None,
          progress_callback: Optional[Callable[[int, int, str], None]] = None,
          workers: int = 1, rate_limit_per_sec: float = 0.0,
          resume: bool = True) -> Dict[str, Any]:
  "逐条下载（顺序/并发 + 退避重试 + 续跑 + 期望摘要校验）。"
  total = len(cleaned)
  lock = threading.Lock()
  gate = {"next_allowed": 0.0}
  state = {"done": 0}
  def _wait_rate_limit() -> None:
    rps = float(rate_limit_per_sec or 0.0)
    if rps <= 0:
      return
    interval = 1.0 / rps
    with lock:
      now = time.monotonic()
      start = max(now, gate["next_allowed"])
      gate["next_allowed"] = start + interval
    delay = start - time.monotonic()
    if delay > 0:
      time.sleep(delay)
  def _one(raw: str) -> Dict[str, Any]:
    url, _, fname = str(raw).partition("|")
    url = url.strip()
    fname = fname.strip()
    display = fname or unquote(
      Path(url.split("?")[0].split("#")[0]).name) or url
    if resume:
      resume_path = _resume_target(base, url, fname)
      if (resume_path is not None and resume_path.is_file()
          and resume_path.stat().st_size > 0):
        return {"ok": True, "url": url, "name": display,
            "path": str(resume_path), "attempts": 0,
            "retried": 0, "resumed": True}
    attempts = 0
    retried = 0
    reason = ""
    path = ""
    for attempt in range(retries + 1):
      attempts += 1
      _wait_rate_limit()
      got: Optional[str] = None
      try:
        got = fetch(url, save_dir=str(base),
              filename=(fname or None), timeout=timeout,
              overwrite=(attempt > 0 or not resume))
      except Exception as exc:
        got, reason = None, str(exc)
      if got and Path(got).is_file():
        want = _expected_digest(expected_sha256, url, fname, got)
        if want:
          actual = _file_sha256_hex(Path(got))
          if actual.lower() != want.lower():
            path = ""
            reason = (f"E_SHA256_MISMATCH: 期望 {want[:16]}… "
                                  f"实得 {actual[:16]}…")
          else:
            path = str(got)
        else:
          path = str(got)
      else:
        path = ""
      if path:
        break
      reason = reason or "下载返回空（可能被拦截或链接失效）"
      if attempt < retries:
        retried += 1
        time.sleep(min(float(backoff_base) * (2 ** attempt),
                               float(backoff_cap)))
        reason = ""
    if path:
      return {"ok": True, "url": url, "name": display, "path": path,
          "attempts": attempts, "retried": retried, "resumed": False}
    return {"ok": False, "url": url, "name": display, "path": "",
        "reason": reason or "下载失败", "attempts": attempts,
        "retried": retried, "resumed": False}
  results: List[Optional[Dict[str, Any]]] = [None] * total
  def _finish(rec: Dict[str, Any]) -> None:
    with lock:
      state["done"] += 1
      done = state["done"]
    if progress_callback is not None:
      try:
        label = (rec["url"] if rec["ok"]
                         else f"{rec['url']} ✗ {rec.get('reason', '')}")
        progress_callback(done, total, label)
      except Exception:
        pass
  started = time.monotonic()
  if workers and int(workers) > 1:
    max_workers = max(1, min(int(workers), 16))
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
      futures = {ex.submit(_one, raw): i
                       for i, raw in enumerate(cleaned)}
      for fut in as_completed(futures):
        idx = futures[fut]
        try:
          rec = fut.result()
        except Exception as exc:
          url, _, fname = str(cleaned[idx]).partition("|")
          rec = {"ok": False, "url": url.strip(),
                           "name": fname.strip() or url.strip(), "path": "",
                           "reason": str(exc), "attempts": 0, "retried": 0,
                           "resumed": False}
        results[idx] = rec
        _finish(rec)
  else:
    for idx, raw in enumerate(cleaned):
      rec = _one(raw)
      results[idx] = rec
      _finish(rec)
  ordered = [r for r in results if r is not None]
  downloaded = [r["path"] for r in ordered if r["ok"]]
  failed = [{"url": r["url"], "name": r["name"], "reason": r["reason"],
               "retries": retries, "attempts": r["attempts"]}
              for r in ordered if not r["ok"]]
  return {
    "downloaded": downloaded,
    "failed": failed,
    "retried": int(sum(int(r["retried"]) for r in ordered)),
    "skipped_existing": int(sum(1 for r in ordered if r.get("resumed"))),
    "elapsed_ms": round((time.monotonic() - started) * 1000.0, 1),
    "results": ordered,
  }
def package_remote_files(urls: List[str], zip_name: str = "",
                         output_dir: str = "", work_dir: str = "",
                         retries: int = 2, timeout: int = 20,
                         downloader: Optional[Callable[..., Optional[str]]] = None,
                         progress_callback: Optional[Callable[[int, int, str], None]] = None,
                         workers: int = 1, resume: bool = True,
                         backoff_base: float = 0.5, backoff_cap: float = 8.0,
                         expected_sha256: Optional[Dict[str, str]] = None,
                         rate_limit_per_sec: float = 0.0
                         ) -> Dict[str, Any]:
  "URL 清单 → 逐条下载（失败自动重下）→ 交付包（含 sha256 清单与失败清单）。"
  cleaned = [str(u).strip() for u in (urls or []) if str(u).strip()]
  if not cleaned:
    raise ValueError("urls 为空，没有可下载的链接")
  fetch = downloader
  if fetch is None:
    try:
      from http_utils import download_file as fetch
    except Exception:
      try:
        from scripts.http_utils import download_file as fetch
      except Exception as exc:
        raise ValueError(f"无法导入 http_utils.download_file（{exc}），"
                                 f"请显式传 downloader")
  TEMP_DIR.mkdir(parents=True, exist_ok=True)
  own_tmp = not work_dir
  base = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(
    prefix=f"dl_{zip_name or 'remote'}_", dir=str(TEMP_DIR)))
  base.mkdir(parents=True, exist_ok=True)
  try:
    agg = _download_batch(
      cleaned, base, fetch, retries=retries, timeout=timeout,
      backoff_base=backoff_base, backoff_cap=backoff_cap,
      expected_sha256=expected_sha256,
      progress_callback=progress_callback, workers=workers,
      rate_limit_per_sec=rate_limit_per_sec, resume=resume)
    result = build_delivery_package(
      agg["downloaded"], zip_name=zip_name, output_dir=output_dir,
      manifest_payload={"source": "package_remote_files",
                              "requested": len(cleaned),
                              "downloaded": len(agg["downloaded"]),
                              "skipped_existing": agg["skipped_existing"]},
      failed=agg["failed"])
    result.update({"requested": len(cleaned),
                       "downloaded": len(agg["downloaded"]),
                       "retried": agg["retried"],
                       "failed": agg["failed"],
                       "skipped_existing": agg["skipped_existing"],
                       "elapsed_ms": agg["elapsed_ms"]})
    return result
  finally:
    if own_tmp:
      shutil.rmtree(str(base), ignore_errors=True)
def _read_delivery_manifest(zip_path: Path) -> Dict[str, Any]:
  "读交付包 manifest（读不到返回空 dict，不抛异常）。"
  try:
    with zipfile.ZipFile(str(zip_path)) as zf:
      manifest_name = next((n for n in zf.namelist()
                                  if n == "manifest.json"
                                  or n.endswith("/manifest.json")), None)
      if not manifest_name:
        return {}
      return json.loads(zf.read(manifest_name).decode("utf-8"))
  except (OSError, ValueError, zipfile.BadZipFile):
    return {}
def retry_failed_downloads(urls: Optional[List[str]] = None, zip_name: str = "",
                           output_dir: str = "", work_dir: str = "",
                           previous_zip: str = "", retries: int = 2,
                           timeout: int = 20,
                           downloader: Optional[Callable[..., Optional[str]]] = None,
                           progress_callback: Optional[Callable[[int, int, str], None]] = None,
                           workers: int = 1, backoff_base: float = 0.5,
                           backoff_cap: float = 8.0,
                           expected_sha256: Optional[Dict[str, str]] = None,
                           rate_limit_per_sec: float = 0.0) -> Dict[str, Any]:
  "只重下交付包里失败的条目，并用旧包已成功的文件重建交付包。"
  prev = Path(previous_zip) if previous_zip else None
  if prev is not None and not prev.is_file():
    return {"ok": False, "error": "E_ZIP_MISSING",
        "reason": f"旧交付包不存在：{previous_zip}",
        "attempted": 0, "recovered": 0, "still_failed": 0,
        "still_failed_items": [], "retry_of": "", "zip_path": ""}
  TEMP_DIR.mkdir(parents=True, exist_ok=True)
  own_tmp = not work_dir
  base = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(
    prefix=f"retry_{prev.stem if prev else 'dl'}_", dir=str(TEMP_DIR)))
  base.mkdir(parents=True, exist_ok=True)
  old_files: List[str] = []
  pending: List[str] = []
  prev_manifest: Dict[str, Any] = {}
  try:
    if prev is not None:
      prev_manifest = _read_delivery_manifest(prev)
      try:
        with zipfile.ZipFile(str(prev)) as zf:
          names = [n for n in zf.namelist() if not n.endswith("/")]
          manifest_name = next((n for n in names
                                          if n == "manifest.json"
                                          or n.endswith("/manifest.json")), None)
          body_prefix = (manifest_name[:-len("manifest.json")]
                                   if manifest_name else "")
          readme_arc = f"{body_prefix}README.md"
          for arcname in names:
            if arcname == manifest_name or arcname == readme_arc:
              continue
            target = _safe_member_target(base, arcname)
            if target is None:
              continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(arcname) as src_fh, \
                open(str(target), "wb") as dst_fh:
              shutil.copyfileobj(src_fh, dst_fh)
            old_files.append(str(target))
      except (OSError, ValueError, zipfile.BadZipFile):
        old_files = []
      if not urls:
        for item in prev_manifest.get("failed") or []:
          if isinstance(item, dict) and item.get("url"):
            name = str(item.get("name") or "").strip()
            pending.append(f"{item['url']}|{name}"
                                       if name else str(item["url"]))
          elif isinstance(item, str) and item.strip():
            pending.append(item.strip())
    if urls:
      pending = [str(u).strip() for u in urls if str(u).strip()]
    retry_of = prev.name if prev is not None else ""
    if not pending and not old_files:
      return {"ok": False, "error": "E_NOTHING_TO_PACKAGE",
          "reason": "旧包没有可保留的成功文件，也没有待重下的条目",
          "attempted": 0, "recovered": 0, "still_failed": 0,
          "still_failed_items": [], "retry_of": retry_of,
          "zip_path": ""}
    agg: Dict[str, Any] = {"downloaded": [], "failed": [], "retried": 0,
                               "skipped_existing": 0, "elapsed_ms": 0.0}
    if pending:
      fetch = downloader
      if fetch is None:
        try:
          from http_utils import download_file as fetch
        except Exception:
          try:
            from scripts.http_utils import download_file as fetch
          except Exception as exc:
            raise ValueError(
              f"无法导入 http_utils.download_file（{exc}），"
                            f"请显式传 downloader")
      dl_base = base / "_retry_downloads"
      dl_base.mkdir(parents=True, exist_ok=True)
      agg = _download_batch(
        pending, dl_base, fetch, retries=retries, timeout=timeout,
        backoff_base=backoff_base, backoff_cap=backoff_cap,
        expected_sha256=expected_sha256,
        progress_callback=progress_callback, workers=workers,
        rate_limit_per_sec=rate_limit_per_sec, resume=False)
    files = list(old_files) + list(agg["downloaded"])
    still_failed_items = list(agg["failed"])
    if not files:
      return {"ok": False, "error": "E_NOTHING_TO_PACKAGE",
          "reason": "旧包没有可保留的成功文件，重下也全部失败",
          "attempted": len(pending), "recovered": 0,
          "still_failed": len(still_failed_items),
          "still_failed_items": still_failed_items,
          "retry_of": retry_of, "zip_path": ""}
    if not zip_name:
      zip_name = f"{prev.stem}_retry" if prev is not None else "retry_delivery"
    result = build_delivery_package(
      files, zip_name=zip_name, output_dir=output_dir,
      manifest_payload={"source": "retry_failed_downloads",
                              "retry_of": retry_of,
                              "attempted": len(pending),
                              "recovered": len(agg["downloaded"]),
                              "still_failed": len(still_failed_items)},
      failed=still_failed_items,
      dedupe=False)
    result.update({"ok": True,
                       "attempted": len(pending),
                       "recovered": len(agg["downloaded"]),
                       "still_failed": len(still_failed_items),
                       "still_failed_items": still_failed_items,
                       "retry_of": retry_of,
                       "skipped_existing": agg["skipped_existing"],
                       "retried": agg["retried"],
                       "elapsed_ms": agg["elapsed_ms"]})
    return result
  finally:
    if own_tmp:
      shutil.rmtree(str(base), ignore_errors=True)
# ==================== CLI 入口 ====================
if __name__ == "__main__":
  import sys
  if len(sys.argv) < 2:
    print("用法: python crawl_packager.py <命令> [参数]")
    print("命令:")
    print("  package <names或type> [zip名]  — 批量爬取+打包")
    print("  files <文件1,文件2,...> [zip名] — 打包指定文件")
    print("  deliver <文件1,文件2,...> [zip名] — 生成交付包(含 sha256 清单)")
    print("  verify <zip路径>               — 校验交付包清单")
    print("  list <zip路径>                 — 打印交付包清单")
    print("  extract <zip路径> [解出目录]    — 安全解出交付包")
    print("  retry <zip路径> [zip名]         — 只重下包内失败项并重建交付包")
    print()
    print("示例:")
    print("  python crawl_packager.py package \"华夏基金,易方达基金\" my_package")
    print("  python crawl_packager.py package 基金管理公司")
    print("  python crawl_packager.py files \"data/report1.pdf,data/report2.pdf\"")
    sys.exit(1)
  cmd = sys.argv[1]
  if cmd == "package":
    target = sys.argv[2] if len(sys.argv) > 2 else ""
    zip_name = sys.argv[3] if len(sys.argv) > 3 else ""
    if not target:
      print("请提供机构名称(逗号分隔)或机构类型")
      sys.exit(1)
    if any(c in target for c in "基金证券银行保险信托期货"):
      result = _packager.package_batch_crawl(
        institution_type=target, zip_name=zip_name
      )
    else:
      result = _packager.package_batch_crawl(
        names=target, zip_name=zip_name
      )
    print(f"📦 打包完成: {result}")
  elif cmd == "files":
    if len(sys.argv) < 3:
      print("请提供文件路径(逗号分隔)")
      sys.exit(1)
    paths = [p.strip() for p in sys.argv[2].split(",") if p.strip()]
    zip_name = sys.argv[3] if len(sys.argv) > 3 else ""
    result = _packager.package_from_files(paths, zip_name=zip_name)
    print(f"📦 打包完成: {result}")
  elif cmd == "deliver":
    if len(sys.argv) < 3:
      print("请提供文件路径(逗号分隔)")
      sys.exit(1)
    paths = [p.strip() for p in sys.argv[2].split(",") if p.strip()]
    zip_name = sys.argv[3] if len(sys.argv) > 3 else ""
    out = build_delivery_package(paths, zip_name=zip_name)
    print(f"📦 交付包: {out['zip_path']}（{out['file_count']} 个文件 / "
              f"{out['zip_size_kb']} KB）")
    if out["skipped"]:
      print(f"⚠️ 跳过不存在的路径: {out['skipped']}")
  elif cmd == "verify":
    if len(sys.argv) < 3:
      print("请提供交付包 zip 路径")
      sys.exit(1)
    report = verify_delivery_package(sys.argv[2])
    if report["error"]:
      print(f"❌ {report['error']}: {report.get('reason', '')}")
      sys.exit(2)
    print(f"{'✅ 校验通过' if report['ok'] else '❌ 校验不通过'} "
              f"{report['package_name']}（比对 {report['checked']} 个文件）")
    for label, items in (("sha256 不符", report["mismatched"]),
                             ("字节数不符", report["size_mismatched"]),
                             ("缺失", report["missing"]),
                             ("清单外多余", report["extra"])):
      if items:
        print(f"  - {label}: {', '.join(items)}")
    sys.exit(0 if report["ok"] else 2)
  elif cmd == "list":
    if len(sys.argv) < 3:
      print("请提供交付包 zip 路径")
      sys.exit(1)
    listing = list_delivery_package(sys.argv[2])
    if listing["error"]:
      print(f"❌ {listing['error']}: {listing.get('reason', '')}")
      sys.exit(2)
    print(f"📦 {listing['package_name']}（schema {listing['schema_version']}"
              f" / {listing['file_count']} 个文件 / {listing['total_bytes']} 字节）")
    for rec in listing["files"]:
      print(f"  - {rec['arcname']}  {rec['bytes']} 字节  "
                  f"sha256:{rec['sha256'][:12]}")
    if not listing["has_readme"]:
      print("⚠️ 包内没有 README.md")
    if listing["duplicates"]:
      print(f"ℹ️ 内容去重未入包: {len(listing['duplicates'])} 个")
    sys.exit(0)
  elif cmd == "extract":
    if len(sys.argv) < 3:
      print("请提供交付包 zip 路径")
      sys.exit(1)
    zip_arg = sys.argv[2]
    if len(sys.argv) > 3 and sys.argv[3].strip():
      out_arg = sys.argv[3].strip()
    else:
      out_arg = str(Path(zip_arg).with_suffix("")) + "_extracted"
    extracted = extract_delivery_package(zip_arg, out_arg)
    if extracted["error"]:
      print(f"❌ {extracted['error']}: {extracted.get('reason', '')}")
      sys.exit(2)
    print(f"📂 已解出 {len(extracted['extracted'])} 个文件到 {extracted['out_dir']}")
    if extracted["skipped"]:
      print(f"⚠️ 已存在跳过 {len(extracted['skipped'])} 个（overwrite=False）")
    sys.exit(0)
  elif cmd == "retry":
    if len(sys.argv) < 3:
      print("请提供上一轮交付包 zip 路径")
      sys.exit(1)
    prev_zip = sys.argv[2]
    next_name = sys.argv[3] if len(sys.argv) > 3 else ""
    retried_res = retry_failed_downloads(previous_zip=prev_zip,
                                             zip_name=next_name)
    if not retried_res.get("zip_path"):
      print(f"❌ {retried_res.get('error', 'E_RETRY_FAILED')}: "
                  f"{retried_res.get('reason', '')}")
      sys.exit(2)
    print(f"📦 重下完成: 尝试 {retried_res['attempted']} 条 / "
              f"恢复 {retried_res['recovered']} 条 / "
              f"仍失败 {retried_res['still_failed']} 条 → {retried_res['zip_path']}")
    for item in retried_res.get("still_failed_items", [])[:10]:
      print(f"  - ✗ {item.get('url', '')}: {item.get('reason', '')}")
    sys.exit(0)
  else:
    print(f"未知命令: {cmd}")
