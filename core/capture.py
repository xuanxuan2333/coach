"""屏幕截图 + 图片尺寸工具（只用 macOS 自带命令）。"""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path


class CaptureError(RuntimeError):
    pass


def _shot_tool() -> str:
    return shutil.which("screencapture") or "/usr/sbin/screencapture"


def grab(out_path: str | Path, region: tuple[int, int, int, int] | None = None,
         timeout: int = 20) -> Path:
    """截屏存成 PNG。

    region 用「点」为单位 (x, y, w, h)，和 Tk 的坐标系一致；
    Retina 屏上截出来的像素是宽高的 2 倍，后面用 png_size() 算比例。
    """
    out = Path(out_path)
    cmd = [_shot_tool(), "-x", "-t", "png"]
    if region:
        x, y, w, h = (int(round(v)) for v in region)
        cmd += ["-R", f"{x},{y},{w},{h}"]
    cmd.append(str(out))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise CaptureError("截屏超时（可能被系统权限弹窗挡住了）") from exc
    if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        raise CaptureError(f"截屏失败：{proc.stderr.strip() or '未知错误'}")
    return out


def png_size(path: str | Path) -> tuple[int, int]:
    """读 PNG 头拿像素宽高，比调 sips 快得多。"""
    with open(path, "rb") as fh:
        head = fh.read(26)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("不是 PNG 文件")
    width, height = struct.unpack(">II", head[16:24])
    return int(width), int(height)


def resize_png(src: str | Path, dst: str | Path, width: int | None = None,
               height: int | None = None) -> bool:
    """等比缩放到指定像素宽或高（sips，macOS 自带）。失败返回 False。"""
    sips = shutil.which("sips") or "/usr/bin/sips"
    flag = "--resampleWidth" if width else "--resampleHeight"
    value = width if width else height
    if not value:
        return False
    proc = subprocess.run(
        [sips, flag, str(int(value)), str(src), "--out", str(dst)],
        capture_output=True, text=True, timeout=20,
    )
    return proc.returncode == 0 and Path(dst).exists()


def frontmost_app(timeout: float = 3.0) -> dict:
    """当前最前面的 App（名字 / bundle id），失败返回空 dict。

    NSWorkspace 读前台应用不需要任何辅助功能权限。
    """
    from . import ocr as ocr_mod

    try:
        return ocr_mod.front_app(timeout=timeout)
    except Exception:
        return {}
