"""屏幕上「文字 + 位置」的识别，用 macOS 自带 Vision 框架，离线、免费。

首次运行会用 clang 现场编译两个几十行的小工具到 bin/ 里：
  bin/ocr   <png>      -> 识别一张图里的所有文字，输出归一化坐标
  bin/front            -> 当前最前面的 App（名称 / bundle id）
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
TOOLS = BASE / "tools"
BIN = BASE / "bin"

_LIBS = [
    "-framework", "Foundation",
    "-framework", "Vision",
    "-framework", "ImageIO",
    "-framework", "CoreGraphics",
]
_FRONT_LIBS = ["-framework", "Foundation", "-framework", "AppKit"]

_built = {"done": False, "error": ""}


class OcrError(RuntimeError):
    pass


def _compile(src: Path, out: Path, libs: list[str]) -> None:
    clang = shutil.which("clang")
    if not clang:
        raise OcrError("找不到 clang，请先安装命令行工具：xcode-select --install")
    BIN.mkdir(parents=True, exist_ok=True)
    cmd = [clang, "-O2", "-fobjc-arc", *libs, "-o", str(out), str(src)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        raise OcrError("编译失败：\n" + (proc.stderr or "")[-600:])


def ensure_built() -> tuple[bool, str]:
    """确保两个小工具已编译。返回 (是否可用, 错误信息)。"""
    if _built["done"]:
        return (not _built["error"]), _built["error"]
    _built["done"] = True
    try:
        targets = [
            (TOOLS / "ocr.m", BIN / "ocr", _LIBS),
            (TOOLS / "front.m", BIN / "front", _FRONT_LIBS),
        ]
        for src, out, libs in targets:
            if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
                _compile(src, out, libs)
    except Exception as exc:  # noqa: BLE001
        _built["error"] = str(exc)
        return False, str(exc)
    return True, ""


def recognize(png_path: str | Path, min_conf: float = 0.25,
              timeout: float = 20.0) -> list[dict]:
    """返回 [{text, conf, x, y, w, h}]，坐标是 0~1 的归一化值（原点左上角）。"""
    ok, err = ensure_built()
    if not ok:
        raise OcrError(err)
    proc = subprocess.run(
        [str(BIN / "ocr"), str(png_path), "--min-conf", str(min_conf)],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise OcrError(proc.stderr.strip() or "文字识别失败")
    raw = proc.stdout.strip()
    if not raw:
        return []
    return json.loads(raw)


def front_app(timeout: float = 3.0) -> dict:
    ok, err = ensure_built()
    if not ok:
        raise OcrError(err)
    proc = subprocess.run([str(BIN / "front")], capture_output=True,
                          text=True, timeout=timeout)
    if proc.returncode != 0:
        return {}
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return {}
