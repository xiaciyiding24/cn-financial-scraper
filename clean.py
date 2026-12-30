# -*- coding: utf-8 -*-
"clean.py — 交付前清理与打包闸门"
import sys
sys.dont_write_bytecode = True
import argparse
import ast
import io
import json
import re
import shutil
import tokenize
import zipfile
from pathlib import Path
SKILL_DIR = Path(__file__).resolve().parent
# ── 交付配额 ─────────────────────────────────────────────
FILE_LIMIT = 200
SIZE_LIMIT = 10 * 1024 * 1024
SIZE_WARN = 3 * 1024 * 1024
MAX_DEPTH = 2
RUNTIME_DIRS = [
  "data/exports", "data/reports", "data/generated_reports", "data/charts",
  "data/packages", "data/archives", "data/scheduler_logs",
  "data/sentiment_exports", "data/sentiment_snapshots",
  "data/backtest_conflicts", "data/overseas_cache", "data/scrape_cache",
  "data/browser_cache", "data/browser_state", "data/screenshots",
  "data/downloads", "data/selector_cache", "data/temp_packages",
  "data/fusion", "data/conflicts", "data/realtime", "data/crawl_state",
  "data/login_profiles",
]
RUNTIME_FILES = [
  "data/listed_companies.json",
  "data/expansion_report.json",
]
RUNTIME_GLOBS = [
  "data/knowledge_sync_log.json",
  "data/api_registry.json",
  "data/batch_*.json",
  "data/crawl_state.json",
]
DEV_ONLY = {"tests", "runtests.py", "pytest.ini"}
BINARY_EXTS = {
  ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".docx", ".xlsx",
  ".pptx", ".exe", ".bin", ".onnx", ".pyc", ".pyo", ".pyd", ".7z", ".rar",
}
JUNK_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".DS_Store"}
VCS_NAMES = {".git", ".hg", ".svn"}
REPO_ASSET_DIR = "assets"
REPO_ASSET_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
REPO_META_NAMES = {"LICENSE", "LICENCE", "COPYING", "NOTICE",
                   ".gitignore", ".gitattributes", ".gitmodules"}
PLATFORM_ALLOWED_EXTS = {".py", ".md", ".json", ".txt", ".ini", ".yaml", ".yml"}
PLATFORM_BANNED_NAMES = {"LICENSE", "LICENCE", "COPYING", "NOTICE"}
PLATFORM_BANNED_PREFIXES = (".git",)
COMPACT_DOCSTRING_MAX = 200
_COMPACT_KEEP_DECORATORS = {"tool", "resource", "prompt"}
_TEXT_EXTS = PLATFORM_ALLOWED_EXTS
#: 分节横幅注释（# ===== 标题 ===== / # ─── 标题 ───）保留：被文档与测试用作分段锚点
_BANNER_RE = re.compile(r"(?:={4,}|─{4,}|━{4,}|-{6,})")
def is_git_checkout() -> bool:
  "技能目录本身是 git 工作树（.git 目录 + HEAD）时，仓库元数据不参与上传体检。"
  git = SKILL_DIR / ".git"
  return git.is_dir() and (git / "HEAD").is_file()
def _is_repo_asset(rel_parts: tuple) -> bool:
  "assets/ 下的图片是 README 配图：允许留在源码树，不进上传白名单。"
  return (len(rel_parts) == 2 and rel_parts[0] == REPO_ASSET_DIR
          and Path(rel_parts[1]).suffix.lower() in REPO_ASSET_EXTS)
def _is_repo_meta(rel_parts: tuple) -> bool:
  "git 检出里的 .git/ 与根级 LICENSE/.gitignore 等：只在检出模式豁免。"
  if not is_git_checkout():
    return False
  return rel_parts[0] == ".git" or (len(rel_parts) == 1 and rel_parts[0] in REPO_META_NAMES)
def _scan_binary() -> list:
  hits = []
  for f in SKILL_DIR.rglob("*"):
    if f.is_file() and f.suffix.lower() in BINARY_EXTS:
      if _is_repo_asset(f.relative_to(SKILL_DIR).parts):
        continue
      hits.append(f)
  return hits
def _scan_pycache() -> list:
  return [d for d in SKILL_DIR.rglob("__pycache__") if d.is_dir()]
def _scan_pytest_cache() -> list:
  return [d for d in SKILL_DIR.rglob(".pytest_cache") if d.is_dir()]
def _scan_deep_dirs() -> list:
  "超过 根/二级目录/文件 深度的目录（相对 parts > MAX_DEPTH）。"
  hits = []
  for d in SKILL_DIR.rglob("*"):
    if d.is_dir() and len(d.relative_to(SKILL_DIR).parts) > MAX_DEPTH:
      hits.append(d)
  hits.sort(key=lambda p: len(p.relative_to(SKILL_DIR).parts), reverse=True)
  top = []
  seen = []
  for d in hits:
    if not any(d.is_relative_to(s) for s in seen):
      top.append(d)
      seen.append(d)
  return top
def _package_size() -> int:
  return sum(f.stat().st_size for f in SKILL_DIR.rglob("*") if f.is_file())
def source_file_count() -> int:
  "按目录上传时平台实际会计入的全部文件数（含 .git 元数据、tests/ 开发副本、缓存）。"
  return sum(1 for f in SKILL_DIR.rglob("*") if f.is_file())
def upload_source_file_count() -> int:
  "交付体检口径的整目录文件数：git 检出时不计 .git 内部对象与仓库元文件。"
  if not is_git_checkout():
    return source_file_count()
  return sum(1 for f in SKILL_DIR.rglob("*")
             if f.is_file() and f.relative_to(SKILL_DIR).parts[0] != ".git")
def _compact_data_json() -> int:
  "紧凑化 data/*.json（去掉缩进空格），语义不变，仅省交付体积。"
  saved = 0
  for p in sorted((SKILL_DIR / "data").glob("*.json")):
    try:
      raw = p.read_bytes()
      obj = json.loads(raw)
      compact = json.dumps(obj, ensure_ascii=False,
                                 separators=(",", ":")).encode("utf-8")
    except (OSError, ValueError):
      continue
    if len(compact) < len(raw):
      p.write_bytes(compact)
      saved += len(raw) - len(compact)
  return saved
# ── 源码/文本压缩（v12.4：不改变运行行为，只减体积） ─────────
def _is_api_decorated(decorators) -> bool:
  for dec in decorators or []:
    fn = dec.func if isinstance(dec, ast.Call) else dec
    if isinstance(fn, ast.Attribute) and fn.attr in _COMPACT_KEEP_DECORATORS:
      return True
    if isinstance(fn, ast.Name) and fn.id in _COMPACT_KEEP_DECORATORS:
      return True
  return False
def _docstring_first_line(text: str) -> str:
  for line in (text or "").splitlines():
    line = line.strip()
    if line:
      return line[:COMPACT_DOCSTRING_MAX]
  return ""
def _summarize_docstrings(source: str) -> str:
  "模块/类/普通函数文档字符串 → 首行摘要；MCP 工具等注册函数保留全文。"
  tree = ast.parse(source)
  lines = source.encode("utf-8").splitlines(keepends=True)
  spans = []
  for node in ast.walk(tree):
    if not isinstance(node, (ast.Module, ast.ClassDef,
                                 ast.FunctionDef, ast.AsyncFunctionDef)):
      continue
    body = getattr(node, "body", None)
    if not (isinstance(body, list) and body):
      continue
    first = body[0]
    if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)):
      continue
    if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and _is_api_decorated(node.decorator_list)):
      continue
    ds = first.value.value
    keep = json.dumps(_docstring_first_line(ds), ensure_ascii=False)
    sl, sc, el, ec = first.lineno, first.col_offset, first.end_lineno, first.end_col_offset
    if not (sl and el):
      continue
    span_len = sum(len(lines[i]) for i in range(sl - 1, el)) - sc - (len(lines[el - 1]) - ec)
    if len(keep.encode("utf-8")) >= span_len:
      continue
    spans.append((sl, sc, el, ec, keep.encode("utf-8")))
  for sl, sc, el, ec, literal in sorted(spans, key=lambda x: (x[0], x[1]), reverse=True):
    sline, eline = lines[sl - 1], lines[el - 1]
    if sl == el:
      lines[sl - 1] = sline[:sc] + literal + sline[ec:]
    else:
      lines[sl - 1:el] = [sline[:sc] + literal + eline[ec:]]
  return b"".join(lines).decode("utf-8")
def _strip_comments_and_blanks(source: str):
  "去掉普通 # 注释与纯空行；保留编码行与分节横幅注释。返回 (新源码, 是否安全)。"
  try:
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
  except (tokenize.TokenError, IndentationError):
    return source, False
  raw_lines = source.splitlines(keepends=True)
  cuts = {}
  for tok in tokens:
    if tok.type != tokenize.COMMENT:
      continue
    row, col = tok.start
    line = raw_lines[row - 1] if row <= len(raw_lines) else ""
    own_line = not line[:col].strip()
    if own_line and (_BANNER_RE.search(tok.string)
                         or line.lstrip().startswith(("#!", "# -*- coding"))):
      continue
    cuts.setdefault(row, col)
  out = []
  for no, line in enumerate(raw_lines, 1):
    if no in cuts:
      col = cuts[no]
      body = line[:col].rstrip(" \t")
      ending = "\n" if line.endswith("\n") else ""
      line = body + ending
    if not line.strip():
      continue
    out.append(line)
  return "".join(out), True
def _protected_string_lines(tree) -> set:
  "多行字符串（含 f-string/bytes）内部的行号：缩进与空白不可动。"
  protected = set()
  for node in ast.walk(tree):
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
      end = getattr(node, "end_lineno", None)
      if end and end > node.lineno:
        protected.update(range(node.lineno + 1, end + 1))
    elif isinstance(node, ast.JoinedStr):
      end = getattr(node, "end_lineno", None)
      if end and end > node.lineno:
        protected.update(range(node.lineno + 1, end + 1))
  return protected
def _shrink_indent(source: str) -> str:
  "4 空格缩进压成 2 空格（多行字符串内部保持原样；已是 2 空格则跳过保证幂等）。"
  protected = _protected_string_lines(ast.parse(source))
  lines = source.splitlines(keepends=True)
  leads = []
  for no, line in enumerate(lines, 1):
    if no in protected or line.lstrip().startswith("#"):
      continue
    lead = len(line) - len(line.lstrip(" "))
    if lead:
      leads.append(lead)
  if not leads or min(leads) != 4:
    return source
  out = []
  for no, line in enumerate(lines, 1):
    if no not in protected and line.lstrip().startswith("#"):
      out.append(line)
      continue
    if no not in protected:
      stripped = line.lstrip(" ")
      lead = len(line) - len(stripped)
      if lead and lead % 4 == 0:
        line = " " * (lead // 2) + stripped
    out.append(line)
  return "".join(out)
def compact_source(source: str) -> str:
  "压缩单个 Python 源文件：去普通注释/空行、文档字符串留首行、缩进 4→2、统一 LF。"
  if source.startswith("\ufeff"):
    source = source.lstrip("\ufeff")
  source = source.replace("\r\n", "\n").replace("\r", "\n")
  ast.parse(source)
  compacted = _summarize_docstrings(source)
  compacted, ok = _strip_comments_and_blanks(compacted)
  if ok:
    try:
      compacted = _shrink_indent(compacted)
    except SyntaxError:
      pass
  if not compacted.endswith("\n"):
    compacted += "\n"
  ast.parse(compacted)
  return compacted
def compact_delivery_text_files(write: bool = False) -> dict:
  "压缩交付白名单里的文本文件（.py 代码压缩 + 统一 LF/去 BOM）。"
  report = {"files": 0, "changed": 0, "bytes_before": 0, "bytes_after": 0,
              "saved": 0, "skipped": []}
  for rel in delivery_files():
    if rel.suffix.lower() not in _TEXT_EXTS:
      continue
    path = SKILL_DIR / rel
    try:
      raw = path.read_bytes()
    except OSError as exc:
      report["skipped"].append((str(rel), str(exc)))
      continue
    report["files"] += 1
    before = len(raw)
    report["bytes_before"] += before
    try:
      if rel.suffix.lower() == ".py":
        new_text = compact_source(raw.decode("utf-8"))
      else:
        new_text = (raw.decode("utf-8-sig")
              .replace("\r\n", "\n").replace("\r", "\n"))
      new_raw = new_text.encode("utf-8")
    except Exception as exc:
      report["skipped"].append((str(rel), f"{type(exc).__name__}: {exc}"))
      report["bytes_after"] += before
      continue
    if len(new_raw) < before:
      if write:
        path.write_bytes(new_raw)
      report["changed"] += 1
      report["bytes_after"] += len(new_raw)
      report["saved"] += before - len(new_raw)
    else:
      report["bytes_after"] += before
  return report
# ── 交付白名单与体检 ──────────────────────────────────────
def _banned_reason(path: Path) -> str:
  "平台文件类型判定的唯一真值；返回空字符串表示允许。"
  parts = path.relative_to(SKILL_DIR).parts if path.is_relative_to(SKILL_DIR) else path.parts
  if _is_repo_meta(parts) or _is_repo_asset(parts):
    return ""
  if any(part.startswith(PLATFORM_BANNED_PREFIXES) for part in parts):
    return "市场拒收 .git 类条目（VCS 元数据/指针）"
  if path.name in PLATFORM_BANNED_NAMES:
    return f"市场不允许的文件类型：{path.name}（无扩展名根级元文件）"
  if path.is_file():
    ext = path.suffix.lower()
    if ext not in PLATFORM_ALLOWED_EXTS:
      if ext in BINARY_EXTS:
        return f"二进制/禁止扩展名 {ext or '(无扩展名)'}"
      return f"扩展名 {ext or '(无扩展名)'} 不在允许集合 {sorted(PLATFORM_ALLOWED_EXTS)}"
  return ""
def banned_file_entries() -> list:
  "返回 [(相对路径, 禁止原因)]，覆盖技能目录内所有不允许类型的文件/目录。"
  out = []
  checkout = is_git_checkout()
  for f in sorted(SKILL_DIR.rglob("*")):
    rel = f.relative_to(SKILL_DIR)
    if checkout and rel.parts[0] == ".git":
      continue
    reason = _banned_reason(f)
    if reason:
      out.append((str(rel).replace("\\", "/"), reason))
  return out
def _runtime_paths() -> list:
  out = [SKILL_DIR / rel for rel in RUNTIME_DIRS]
  out += [SKILL_DIR / rel for rel in RUNTIME_FILES]
  for pat in RUNTIME_GLOBS:
    out += sorted(SKILL_DIR.glob(pat))
  return out
def delivery_files() -> list:
  "返回应进入技能上传包的相对路径（排序稳定，供 --check 与 --zip 共用）。"
  runtime = _runtime_paths()
  picked = []
  for f in sorted(SKILL_DIR.rglob("*")):
    if not f.is_file():
      continue
    rel = f.relative_to(SKILL_DIR)
    parts = rel.parts
    if parts[0] in DEV_ONLY:
      continue
    if any(part in VCS_NAMES for part in parts):
      continue
    if any(part in JUNK_NAMES for part in parts):
      continue
    if _banned_reason(f):
      continue
    if f.suffix.lower() in BINARY_EXTS:
      continue
    if any(f == r or f.is_relative_to(r) for r in runtime):
      continue
    if len(parts) > MAX_DEPTH:
      continue
    picked.append(rel)
  return picked
def _meta() -> dict:
  try:
    return json.loads((SKILL_DIR / "_meta.json").read_text(encoding="utf-8"))
  except (OSError, ValueError):
    return {}
def check(verbose: bool = True) -> dict:
  "交付体检：文件数/体积/SKILL.md 位置/登录档案残留，返回可判定的结论字典。"
  files = delivery_files()
  total = sum((SKILL_DIR / f).stat().st_size for f in files)
  source_files = upload_source_file_count()
  problems = []
  if not any(str(f).replace("\\", "/") == "SKILL.md" for f in files):
    problems.append("E_SKILL_MD_MISSING：交付白名单里没有根级 SKILL.md，市场会判『正文缺失』")
  if len(files) > FILE_LIMIT:
    problems.append(f"E_FILE_LIMIT：{len(files)} 个文件 > {FILE_LIMIT}，超出即被截断")
  if source_files > FILE_LIMIT:
    problems.append(
      f"E_SOURCE_LIMIT：整目录 {source_files} 个文件 > {FILE_LIMIT}"
            "（按目录上传时 tests/ 开发副本与缓存也都计入；"
            "移出开发副本或改用 clean.py --zip 白名单包）"
    )
  git_entries = [] if is_git_checkout() else [
           str(f.relative_to(SKILL_DIR)) for f in SKILL_DIR.rglob("*")
           if f.name == ".git" or f.name.startswith(".git")]
  if git_entries:
    problems.append(
      f"E_GIT_METADATA：市场拒收 .git 类文件/目录，技能目录内不得存在：{git_entries[:3]}"
            "（git 元数据放到包外，或用 clean.py --zip 的白名单包）"
    )
  banned = banned_file_entries()
  if banned:
    problems.append(
      f"E_FILE_TYPE：技能目录含市场不允许的文件类型 {len(banned)} 项：{banned[:5]}"
            "（移出上传目录，或改用 clean.py --zip 白名单包；规则见 python clean.py --types）"
    )
  if total > SIZE_LIMIT:
    problems.append(f"E_SIZE：解压后 {total} 字节 > {SIZE_LIMIT}")
  leaked = [str(f) for f in files if "login_profiles" in str(f)]
  if leaked:
    problems.append(f"E_LOGIN_LEAK：登录档案（含真实 Cookie）不得进包：{leaked[:3]}")
  binary = [str(f) for f in files if f.suffix.lower() in BINARY_EXTS]
  if binary:
    problems.append(f"E_BINARY：包内含二进制文件 {binary[:3]}")
  report = {
    "ok": not problems,
    "files": len(files),
    "file_limit": FILE_LIMIT,
    "source_files": source_files,
    "bytes": total,
    "size_limit": SIZE_LIMIT,
    "size_warn": SIZE_WARN,
    "skill_md": any(str(f).replace("\\", "/") == "SKILL.md" for f in files),
    "problems": problems,
    "banned_types": banned,
    "skipped_dev": sorted(str(x) for x in DEV_ONLY),
  }
  if verbose:
    print(f"交付白名单：{report['files']} 个文件 / 限额 {FILE_LIMIT}"
              f"（{'✅' if report['files'] <= FILE_LIMIT else '⚠️ 超限'}）")
    print(f"整目录文件数：{source_files} 个（平台实际口径：含 tests/、缓存；目录内不得有 .git / LICENSE 等不允许类型条目）"
              f" {'✅' if source_files <= FILE_LIMIT else '❌ 超限'}")
    warn = "" if total <= SIZE_WARN else (
      f"（超出严线 {SIZE_WARN}，差 {total - SIZE_WARN} 字节；"
            f"按解压后口径的上传通道会拒，本包仍按 10 MB 判定为可交付）"
    )
    print(f"交付体积：{total} 字节 / 限额 {SIZE_LIMIT}{warn}")
    print(f"SKILL.md 在根目录：{'✅' if report['skill_md'] else '❌'}")
    print(f"开发副本不入包：{', '.join(report['skipped_dev'])}")
    for p in problems:
      print(f"  ❌ {p}")
    if not problems:
      print("  ✅ 交付体检通过")
  return report
def make_zip(zip_name: str = "") -> dict:
  "按白名单打包，zip 落在技能目录**之外**（避免把包塞进自己），打完再回验一次配额。"
  meta = _meta()
  slug = meta.get("slug") or SKILL_DIR.name.replace("_", "-")
  version = meta.get("version") or "0.0.0"
  name = zip_name or f"{slug}-v{version}.zip"
  if not name.endswith(".zip"):
    name += ".zip"
  out = (SKILL_DIR.parent / name).resolve()
  report = check(verbose=False)
  if not report["ok"]:
    print("❌ 交付体检未通过，先修复再打包：")
    for p in report["problems"]:
      print(f"  - {p}")
    return {"ok": False, "problems": report["problems"]}
  files = delivery_files()
  with zipfile.ZipFile(str(out), "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for rel in files:
      zf.write(str(SKILL_DIR / rel), str(rel).replace("\\", "/"))
  with zipfile.ZipFile(str(out)) as zf:
    names = [n for n in zf.namelist() if not n.endswith("/")]
    unzipped = sum(info.file_size for info in zf.infolist())
  verified = {
    "ok": ("SKILL.md" in names and len(names) <= FILE_LIMIT and unzipped <= SIZE_LIMIT),
    "zip": str(out),
    "entries": len(names),
    "uncompressed_bytes": unzipped,
    "zip_bytes": out.stat().st_size,
    "skill_md_at_root": "SKILL.md" in names,
    "problems": report["problems"],
  }
  print(f"📦 {verified['zip']}")
  print(f"   {verified['entries']} 个条目 / 解压 {verified['uncompressed_bytes']} 字节"
          f" / 压缩包 {verified['zip_bytes']} 字节")
  print(f"   SKILL.md 在根目录：{'✅' if verified['skill_md_at_root'] else '❌'}")
  print(f"   结论：{'✅ 可上传' if verified['ok'] else '❌ 仍不合规'}")
  return verified
def dry_run():
  print("== 二进制文件 ==")
  for f in _scan_binary():
    print(f"  {f.relative_to(SKILL_DIR)} ({f.stat().st_size} B)")
  print("== __pycache__ 目录 ==")
  for d in _scan_pycache():
    print(f"  {d.relative_to(SKILL_DIR)}/")
  print("== .pytest_cache 目录 ==")
  for d in _scan_pytest_cache():
    print(f"  {d.relative_to(SKILL_DIR)}/")
  print("== 违规嵌套目录（超过 根/二级目录/文件，上传会被拒）==")
  for d in _scan_deep_dirs():
    print(f"  {d.relative_to(SKILL_DIR)}/")
  size = _package_size()
  flag = "⚠️ 超限！" if size > SIZE_LIMIT else "✅"
  print(f"== 源目录总大小 == {size} 字节 / 限制 {SIZE_LIMIT} {flag}")
  print("== 交付体检 ==")
  check(verbose=True)
def full():
  n = 0
  for f in _scan_binary():
    try:
      f.unlink()
      n += 1
    except OSError:
      pass
  for d in _scan_pycache() + _scan_pytest_cache():
    try:
      shutil.rmtree(d, ignore_errors=True)
      n += 1
    except OSError:
      pass
  for rel in RUNTIME_DIRS:
    d = SKILL_DIR / rel
    if d.exists() and d.is_dir():
      try:
        shutil.rmtree(d, ignore_errors=True)
        n += 1
      except OSError:
        pass
  for rel in RUNTIME_FILES:
    f = SKILL_DIR / rel
    if f.exists() and f.is_file():
      try:
        f.unlink()
        n += 1
      except OSError:
        pass
  for pat in RUNTIME_GLOBS:
    for f in SKILL_DIR.glob(pat):
      if f.is_file():
        try:
          f.unlink()
          n += 1
        except OSError:
          pass
  for d in _scan_deep_dirs():
    shutil.rmtree(d, ignore_errors=True)
    n += 1
  saved = _compact_data_json()
  print(f"清理完成：{n} 项；data/*.json 紧凑化节省 {saved} 字节")
  dry_run()
def binary_only():
  n = 0
  for f in _scan_binary():
    try:
      f.unlink()
      n += 1
    except OSError:
      pass
  print(f"删除二进制文件 {n} 个")
def print_type_rules() -> int:
  "只读打印平台文件类型规则与当前违规条目；有违规退出码 1。"
  print("允许扩展名：" + ", ".join(sorted(PLATFORM_ALLOWED_EXTS)))
  print("明确禁止的文件名：" + ", ".join(sorted(PLATFORM_BANNED_NAMES)))
  print("禁止的名字前缀：" + ", ".join(PLATFORM_BANNED_PREFIXES))
  print("二进制/禁止扩展名（BINARY_EXTS）：" + ", ".join(sorted(BINARY_EXTS)))
  print("本地额外排除：DEV_ONLY=" + str(sorted(DEV_ONLY))
        + "、JUNK_NAMES=" + str(sorted(JUNK_NAMES))
        + "、运行时产物 RUNTIME_DIRS/RUNTIME_FILES/RUNTIME_GLOBS、超过两级嵌套")
  banned = banned_file_entries()
  if banned:
    print(f"当前不允许类型条目 {len(banned)} 项：")
    for rel, why in banned[:20]:
      print(f"  ❌ {rel} — {why}")
    print("处置：移出技能上传目录（保存到包外），或改用 python clean.py --zip 白名单包")
    return 1
  print("✅ 技能目录内没有不允许类型条目")
  return 0
def main(argv: list | None = None) -> int:
  "v12.2.0：抽成可测函数；无参数默认只读体检，删除必须显式 --full。"
  ap = argparse.ArgumentParser(description="交付前清理、体检与打包")
  ap.add_argument("--dry-run", action="store_true", help="只列出不删除")
  ap.add_argument("--full", action="store_true", help="显式真删（不可逆）")
  ap.add_argument("--binary", action="store_true", help="只删二进制文件")
  ap.add_argument("--compact", action="store_true",
          help="压缩交付文本（去注释/文档字符串留首行/缩进4→2/统一LF），不删文件")
  ap.add_argument("--check", action="store_true", help="只跑交付体检（退出码 0/1）")
  ap.add_argument("--types", action="store_true",
          help="只读打印允许/禁止的文件类型规则与当前违规条目（退出码 0/1）")
  ap.add_argument("--zip", nargs="?", const="", default=None, metavar="NAME",
          help="按白名单打包到技能目录之外，可指定文件名")
  args = ap.parse_args(argv)
  if args.types:
    return print_type_rules()
  if args.check:
    return 0 if check()["ok"] else 1
  if args.zip is not None:
    return 0 if make_zip(args.zip)["ok"] else 1
  if args.dry_run:
    dry_run()
    return 0
  if args.binary:
    binary_only()
    return 0
  if args.compact:
    report = compact_delivery_text_files(write=True)
    print(f"文本压缩完成：{report['changed']}/{report['files']} 个文件变更，"
              f"节省 {report['saved']} 字节（{report['bytes_before']} → {report['bytes_after']}）")
    for name, why in report["skipped"][:5]:
      print(f"  ⚠️ {name} 未压缩：{why}")
    return 0 if check(verbose=True)["ok"] else 1
  if args.full:
    full()
    return 0
  report = check(verbose=True)
  print("（默认只读体检，未删除任何文件；需要真删请显式加 --full）")
  return 0 if report["ok"] else 1
if __name__ == "__main__":
  if hasattr(sys.stdout, "reconfigure"):
    try:
      sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
      pass
  sys.exit(main())
