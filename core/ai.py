"""DeepSeek 答疑接口：找 key、带截图、问问题。

key 的找法（按优先级）：
  1. 环境变量 DEEPSEEK_API_KEY
  2. coach/config.json 里的 {"api_key": "..."}
  3. 桌面上的 "deepseek code" 文件里形如 sk-xxx 的那一行
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CONFIG = BASE / "config.json"
DESKTOP_KEY_FILE = Path.home() / "Desktop" / "deepseek code"

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"

SYSTEM_PROMPT = (
    "你是「陪练」浮窗里的实操教练，用户正跟着课程在电脑上操作软件（Unity、IDEA、Blender 等）。"
    "回答要求：\n"
    "1. 结合「课程路线 / 之前做过的步骤」判断卡点：先猜最可能的原因，再给排查动作，"
    "不要让他重做已经做过的步骤；\n"
    "2. 先给最短的可执行步骤，一次最多 3 步，每步说清楚点哪里 / 按什么键；\n"
    "3. 按钮名中英双语，例如「新建项目（New Project）」；\n"
    "4. 如果截图和用户描述对不上，先说你在图里看到了什么，再给建议；\n"
    "5. 信息不够就先问一个最小的澄清问题，别猜；\n"
    "6. 200 字以内，不要客套话。"
)


class AIError(RuntimeError):
    pass


def _config() -> dict:
    if not CONFIG.exists():
        return {}
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def api_key() -> str:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    key = str(_config().get("api_key") or "").strip()
    if key:
        return key
    if DESKTOP_KEY_FILE.exists():
        try:
            for line in DESKTOP_KEY_FILE.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("sk-") and len(line) > 20:
                    return line
        except OSError:
            pass
    raise AIError("没找到 DeepSeek API key：可以在 coach/config.json 里写 api_key，"
                  "或者放到环境变量 DEEPSEEK_API_KEY")


def model_name() -> str:
    return str(_config().get("model") or DEFAULT_MODEL)


def to_data_uri(png_path: Path, max_width: int = 1280) -> str:
    """压到合适大小再 base64，省流量也更快。"""
    small = Path(png_path).with_name("ai-" + Path(png_path).stem + ".png")
    sips = shutil.which("sips") or "/usr/bin/sips"
    try:
        subprocess.run([sips, "--resampleWidth", str(max_width), str(png_path),
                        "--out", str(small)], capture_output=True, timeout=20)
    except Exception:  # noqa: BLE001
        small = Path(png_path)
    data = (small if small.exists() else Path(png_path)).read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode()


def ask(messages: list[dict], image: str | None = None, timeout: float = 120,
        max_tokens: int = 1200) -> str:
    """messages: [{"role": "...", "content": "..."}]，最后一条是用户问题。

    image: to_data_uri() 的结果；有图就拼到用户那条消息里。
    """
    key = api_key()
    model = model_name()
    base = str(_config().get("base_url") or DEFAULT_BASE_URL).rstrip("/")

    payload_messages = [dict(m) for m in messages]
    if image:
        last = payload_messages[-1]
        payload_messages[-1] = {
            "role": last["role"],
            "content": [
                {"type": "text", "text": last["content"]},
                {"type": "image_url", "image_url": {"url": image}},
            ],
        }

    body = {
        "model": model,
        "messages": payload_messages,
        "max_tokens": max_tokens,
        "temperature": 0.3,
        "reasoning_effort": "low",
    }

    def call(data: dict) -> dict:
        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=json.dumps(data).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:300]
            raise AIError(f"接口返回 {exc.code}：{detail}") from exc
        except urllib.error.URLError as exc:
            raise AIError(f"网络不通：{exc.reason}") from exc
        except TimeoutError as exc:
            raise AIError("超时了，稍后再试") from exc

    try:
        data = call(body)
    except AIError as exc:
        # 有些部署不支持 reasoning_effort，去掉再试一次
        if "reasoning_effort" in str(exc) or "400" in str(exc):
            body.pop("reasoning_effort", None)
            data = call(body)
        else:
            raise

    choices = data.get("choices") or []
    if not choices:
        raise AIError(f"没拿到回答：{str(data)[:200]}")
    content = (choices[0].get("message") or {}).get("content") or ""
    return content.strip() or "（模型这次没给出内容，换个问法试试）"
