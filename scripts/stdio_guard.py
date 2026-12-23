# -*- coding: utf-8 -*-
"stdio_guard.py — MCP stdio 通道的静默调用护栏（v12.2.0，零 pip 依赖）。"
from __future__ import annotations
import builtins
import io
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Iterable
_LOCK = threading.RLock()
_MISSING = object()
_SCRIPTS_DIR = Path(__file__).resolve().parent
_BUILTIN_PRINT = builtins.print
def _skill_module_globals() -> list:
  "已加载、且文件位于本 skill scripts/ 目录下的模块的 globals 列表。"
  out = []
  for mod in list(sys.modules.values()):
    filename = getattr(mod, "__file__", None)
    if not filename:
      continue
    try:
      if Path(filename).resolve().parent != _SCRIPTS_DIR:
        continue
    except (OSError, ValueError):
      continue
    namespace = getattr(mod, "__dict__", None)
    if isinstance(namespace, dict):
      out.append(namespace)
  return out
def _targets(func: Callable, extra_modules: Iterable[Any] | None = None) -> list:
  "收集需要临时替换 print 的命名空间（按 id 去重）。"
  found: list = []
  seen: set[int] = set()
  def add(namespace: Any) -> None:
    if isinstance(namespace, dict) and id(namespace) not in seen:
      seen.add(id(namespace))
      found.append(namespace)
  add(getattr(func, "__globals__", None))
  for mod in extra_modules or ():
    add(getattr(mod, "__dict__", None) if not isinstance(mod, dict) else mod)
  for namespace in _skill_module_globals():
    add(namespace)
  return found
def quiet_call(func: Callable[..., Any], *args: Any,
               quiet_sink: io.StringIO | None = None,
               extra_modules: Iterable[Any] | None = None,
               **kwargs: Any) -> Any:
  "调用 ``func``，把它（及本 skill 模块）产生的 print 收进 stderr。"
  stream: Any = quiet_sink if quiet_sink is not None else io.StringIO()
  def _quiet_print(*p_args: Any, **p_kwargs: Any) -> None:
    p_kwargs.pop("file", None)
    _BUILTIN_PRINT(*p_args, file=stream, **p_kwargs)
  with _LOCK:
    namespaces = _targets(func, extra_modules)
    saved = [(ns, ns.get("print", _MISSING)) for ns in namespaces]
    for ns in namespaces:
      ns["print"] = _quiet_print
    try:
      return func(*args, **kwargs)
    finally:
      for ns, old in saved:
        if old is _MISSING:
          ns.pop("print", None)
        else:
          ns["print"] = old
      if quiet_sink is None:
        text = stream.getvalue()
        if text.strip():
          _BUILTIN_PRINT(f"[cnfs:quiet] {text.rstrip()}", file=sys.stderr)
def self_check() -> dict:
  "离线自检：证明静默调用既不漏内容、也不动全局 stdout。"
  buf = io.StringIO()
  def noisy(value: int) -> int:
    print(f"line-{value}")
    return value
  before = sys.stdout
  value = quiet_call(noisy, 7, quiet_sink=buf)
  captured = buf.getvalue()
  return {
    "ok": value == 7 and "line-7" in captured and sys.stdout is before,
    "stdout_object_untouched": sys.stdout is before,
    "captured": captured.strip(),
    "mode": "module-local print injection (no sys.stdout reassignment)",
  }
