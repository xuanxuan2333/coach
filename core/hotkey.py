"""全局快捷键：⌃⌥⌘H 折叠/展开浮窗。

`tools/hotkey.m` 用 Carbon 的 RegisterEventHotKey 注册全局热键（不需要辅助功能权限），
按下时给陪练进程发 SIGUSR1；Python 端收到信号只置一个 flag，
由 `_poll()` 在主线程里真正切换，避免在信号处理里碰 Tk。

编译失败（没有 Xcode 命令行工具）就返回 None，App 照常能用，只是没有快捷键。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SOURCE = BASE / "tools" / "hotkey.m"
BINARY = BASE / "bin" / "hotkey"


def ensure_built() -> Path | None:
    """编译（或复用）bin/hotkey，失败返回 None。"""
    if not SOURCE.exists():
        return None
    try:
        if BINARY.exists() and BINARY.stat().st_mtime >= SOURCE.stat().st_mtime:
            return BINARY
    except OSError:
        pass
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["clang", "-O2", "-o", str(BINARY), str(SOURCE), "-framework", "Carbon"],
            check=True, capture_output=True, timeout=90)
    except (OSError, subprocess.SubprocessError):
        return None
    return BINARY


def start(pid: int) -> subprocess.Popen | None:
    """启动热键监听进程；它常驻，直到陪练退出时被 terminate。"""
    binary = ensure_built()
    if binary is None:
        return None
    try:
        return subprocess.Popen(
            [str(binary), str(pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None
