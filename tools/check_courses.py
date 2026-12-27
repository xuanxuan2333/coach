#!/usr/bin/env python3
"""陪练 Coach 课程 JSON 校验器。

独立脚本，只依赖 Python 标准库，不 import 项目里的任何模块，
所以可以单独复制给批量生成课程的人 / AI 使用。

用法::

    python3 tools/check_courses.py                  # 校验默认的 workspaces/
    python3 tools/check_courses.py <目录或.json...>  # 校验指定目录/文件
    python3 tools/check_courses.py --json ...       # 机器可读输出

扫描规则与 core/library.py 一致：目录参数默认当作「工作区根目录」，
只扫一层子目录；子目录里 `.json` 是课程，`_` / `.` 开头的文件跳过；
`_workspace.json` 可以缺省（缺省时工作区名 = 目录名）。

为了方便「批量生成完马上校验」，如果传入的目录本身就放着课程 .json
（例如直接传 `workspaces/学习Unity3D/`），会把它当成单个工作区来校验。

退出码：有 error → 1；只有 warning 或全通过 → 0。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

BASE = Path(__file__).resolve().parent.parent
DEFAULT_DIR = BASE / "workspaces"

# 判断 find 里有没有中文（含扩展区）。英文/数字/符号都不算。
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
# 用来猜「尾逗号」这种最常见的 JSON 错误
TRAILING_COMMA = re.compile(r",\s*[}\]]")


# ---------------------------------------------------------------- 基础结构


@dataclass(frozen=True)
class Issue:
    """一条问题：where 定位到「工作区/文件名 第 N 步」，message 是中文说明。"""

    where: str
    message: str


@dataclass
class Report:
    """一次校验的全部结果。"""

    workspaces: int = 0
    courses: int = 0
    steps: int = 0
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    def error(self, where: str, message: str) -> None:
        self.errors.append(Issue(where, message))

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(Issue(where, message))

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class Target:
    """一个待校验的工作区目录。

    files 为 None 表示按目录扫描；否则只校验给定的这几个文件。
    """

    directory: Path
    files: set[Path] | None = None
    check_meta: bool = False
    label: str = ""


def _natural_key(name: str) -> list[Any]:
    """让 2-xx.json 排在 10-xx.json 前面，与 core/library.py 同款排序。"""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


def _kind(value: Any) -> str:
    """给报错用的中文类型名。"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "布尔值"
    if isinstance(value, dict):
        return "对象"
    if isinstance(value, list):
        return "数组"
    if isinstance(value, str):
        return "字符串"
    if isinstance(value, (int, float)):
        return "数字"
    return type(value).__name__


def _brief(value: Any, limit: int = 40) -> str:
    """把值压成一行短文本，避免报错里塞进整段课程。"""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


# ---------------------------------------------------------------- JSON 报错


_JSON_HINTS: tuple[tuple[str, str], ...] = (
    ("Expecting property name", "属性名必须用英文双引号包起来（常见原因：尾逗号、中文引号、单引号）"),
    ("Expecting ',' delimiter", "这里缺少逗号（或上一个值后面多了逗号）"),
    ("Expecting ':' delimiter", "属性名和值之间缺少冒号"),
    ("Expecting value", "这里缺少值（常见原因：尾逗号、中文引号、单引号）"),
    ("Unterminated string", "字符串没有闭合（可能少了一个引号，或用了中文引号）"),
    ("Invalid control character", "字符串里有没转义的换行或控制字符"),
    ("Invalid \\escape", "字符串里的反斜杠转义写错了（要写成 \\\\）"),
    ("Extra data", "JSON 结束后还有多余内容（可能多写了一个括号或逗号）"),
    ("Unexpected UTF-8 BOM", "文件开头有 BOM，请另存为「UTF-8 无 BOM」"),
)


def _describe_json_error(exc: json.JSONDecodeError, text: str) -> str:
    """把 json 模块的英文报错翻译成能直接照着改的中文。"""
    hint = f"无法解析：{exc.msg}"
    for needle, chinese in _JSON_HINTS:
        if needle.lower() in exc.msg.lower():
            hint = chinese
            break

    extras: list[str] = []
    if "“" in text or "”" in text:
        extras.append('文件里出现了中文引号 “ ”，JSON 只认英文双引号 "')
    if TRAILING_COMMA.search(text):
        extras.append("看起来有尾逗号，最后一项后面不能再加逗号")
    detail = f"；{'；'.join(extras)}" if extras else ""
    return f"JSON 格式错误（第 {exc.lineno} 行第 {exc.colno} 列）：{hint}{detail}"


def _read_json(path: Path, where: str, report: Report) -> tuple[Any, str] | None:
    """读文件并解析 JSON；失败时记 error 并返回 None。"""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        report.error(where, "文件不是 UTF-8 编码，请另存为 UTF-8（无 BOM）")
        return None
    except OSError as exc:
        report.error(where, f"读不了这个文件：{exc.strerror or exc}")
        return None

    try:
        return json.loads(text), text
    except json.JSONDecodeError as exc:
        report.error(where, _describe_json_error(exc, text))
        return None


# ---------------------------------------------------------------- 单步校验


def _check_step(raw: Any, where: str, report: Report, base_dir: Path | None = None) -> None:
    """校验一步。不中断，尽量一次把这一步的问题都列出来。"""
    if not isinstance(raw, dict):
        report.error(where, f"每一步必须是一个对象（现在是{_kind(raw)}）")
        return

    errors_before = len(report.errors)

    # title
    raw_title = raw.get("title")
    if raw_title is None:
        report.error(where, "缺少 title（每一步要有一个短标题）")
    elif not isinstance(raw_title, str):
        report.error(where, f"title 必须是字符串（现在是{_kind(raw_title)}）")
    elif not raw_title.strip():
        report.error(where, "title 不能是空字符串")

    # say（text 是兼容别名）
    raw_say = raw.get("say")
    raw_text = raw.get("text")
    for key, value in (("say", raw_say), ("text", raw_text)):
        if value is not None and not isinstance(value, str):
            report.error(where, f"{key} 必须是字符串（现在是{_kind(value)}）")
    say = raw_say if isinstance(raw_say, str) and raw_say.strip() else raw_text
    if not isinstance(say, str) or not say.strip():
        report.error(where, "缺少 say（这一步要做什么，用人话说清楚；text 可以作为别名）")

    # find：字符串也接受，但提示改成数组
    raw_find = raw.get("find")
    find: list[str] = []
    if raw_find is None:
        pass
    elif isinstance(raw_find, str):
        if raw_find.strip():
            anchor = raw_find.strip()
            report.warn(
                where,
                f'find 写成了字符串「{_brief(anchor)}」，建议改成数组：["{anchor}"]',
            )
            find = [anchor]
        else:
            report.warn(where, "find 是空字符串，等于没写")
    elif not isinstance(raw_find, list):
        report.error(where, f"find 必须是字符串数组（现在是{_kind(raw_find)}）")
    else:
        for index, item in enumerate(raw_find, 1):
            if not isinstance(item, str):
                report.error(where, f"find 第 {index} 项必须是字符串（现在是{_kind(item)}）")
            elif not item.strip():
                report.warn(where, f"find 第 {index} 项是空字符串，已忽略")
            else:
                find.append(item.strip())

    # point：兜底坐标，归一化 0~1
    raw_point = raw.get("point")
    point: tuple[float, float] | None = None
    if raw_point is not None:
        if not isinstance(raw_point, list):
            report.error(
                where,
                f"point 必须写成 [x, y] 两个 0~1 的数（现在是{_kind(raw_point)}）",
            )
        elif len(raw_point) != 2:
            report.error(
                where,
                f"point 必须写成 [x, y] 两个数（现在有 {len(raw_point)} 个值）",
            )
        else:
            values: list[float] = []
            for axis, value in zip(("x", "y"), raw_point):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    report.error(where, f"point 的 {axis} 必须是数字（现在是{_kind(value)}）")
                    values = []
                    break
                if not 0 <= value <= 1:
                    report.error(
                        where,
                        f"point 的 {axis} = {value:g} 超出 0~1（左上角是 0,0，右下角是 1,1；"
                        "这里填比例，不是像素）",
                    )
                    values = []
                    break
                values.append(float(value))
            if len(values) == 2:
                point = (values[0], values[1])

    # tip / warn / check / copy / code / output
    texts: dict[str, str] = {}
    for key in ("tip", "warn", "check", "copy", "code", "output",
                "stage", "detail", "celebrate", "scaffold"):
        value = raw.get(key)
        if value is None:
            texts[key] = ""
        elif isinstance(value, str):
            texts[key] = value.strip()
        else:
            texts[key] = ""
            report.error(where, f"{key} 必须是字符串（现在是{_kind(value)}）")

    # media：步骤配图 / 动图
    media_items: list[tuple[str, str]] = []
    raw_media = raw.get("media")
    if raw_media is not None:
        if isinstance(raw_media, str):
            report.warn(where, 'media 最好写成数组：[{"type": "image", "src": "assets/x.png"}]')
            raw_media = [raw_media]
        if not isinstance(raw_media, list):
            report.error(where, f"media 必须是数组（现在是{_kind(raw_media)}）")
        else:
            for index, item in enumerate(raw_media, 1):
                if isinstance(item, str):
                    if not item.strip():
                        report.warn(where, f"media 第 {index} 项是空字符串，已忽略")
                    else:
                        media_items.append(("", item.strip()))
                elif isinstance(item, dict):
                    src = str(item.get("src") or item.get("path") or "").strip()
                    kind = str(item.get("type") or "").strip()
                    if not src:
                        report.error(where, f"media 第 {index} 项缺少 src（图片路径）")
                    if kind and kind not in ("image", "gif"):
                        report.error(where, f"media 第 {index} 项的 type 只能是 image 或 gif")
                    caption = item.get("caption")
                    if caption is not None and not isinstance(caption, str):
                        report.error(where, f"media 第 {index} 项的 caption 必须是字符串")
                    if src:
                        media_items.append((kind, src))
                else:
                    report.error(where, f"media 第 {index} 项要是字符串或对象（现在是{_kind(item)}）")

    for key in ("image", "gif"):
        shorthand = raw.get(key)
        if shorthand is None:
            continue
        if not isinstance(shorthand, str):
            report.error(where, f"{key} 必须是图片路径字符串（现在是{_kind(shorthand)}）")
        elif shorthand.strip():
            media_items.append((key, shorthand.strip()))

    if base_dir is not None:
        for kind, src in media_items:
            if src.startswith(("http://", "https://")):
                report.warn(where, f"media 不支持网络地址，只能放本地文件：{_brief(src)}")
                continue
            target = (base_dir / src).resolve()
            if not target.exists():
                report.warn(where, f"media 文件不存在：{src}（相对于课程文件所在目录）")
            elif kind == "gif" and target.suffix.lower() != ".gif":
                report.warn(where, f"type 写的是 gif，但文件不是 .gif：{src}")

    diff = raw.get("diff")
    if diff is not None and not isinstance(diff, bool):
        report.warn(where, "diff 应该是 true/false；写成字符串会被当成 true")
    if diff and not texts.get("code", "").strip():
        report.warn(where, "diff 为 true 但没有 code")
    if diff and texts.get("code") and not any(
            line.startswith("+") for line in texts["code"].splitlines()):
        report.warn(where, "diff 为 true，但 code 里没有以 + 开头的新增行")

    if raw.get("exercise") is True:
        if not texts.get("detail"):
            report.warn(where, "练习步没有 detail（参考答案）：用户做完没法对照")
        if not texts.get("check"):
            report.warn(where, "练习步没有 check（验收标准）：用户不知道自己算不算做对")

    if raw.get("bulk") is True:
        if raw.get("exercise"):
            report.warn(where, "练习步不能标 bulk：重复操作可以跳过，练习必须自己做")
        if not str(raw.get("bulk_tip") or "").strip():
            report.warn(where, "bulk 步建议写 bulk_tip：一句话说明这几步在做什么")

    if raw.get("diff") is True and str(raw.get("code") or "").strip():
        code = str(raw.get("code") or "")
        if not str(raw.get("file") or "").strip():
            report.warn(where, "diff 步建议写 file：要改的文件路径（「检验我的修改」要靠它定位）")
        ctx = [ln for ln in code.splitlines()
               if ln.startswith(" ") and ln[1:].strip()]
        if not ctx:
            report.warn(where, "diff 建议带上下文行（空格开头）：学员才知道加在哪，AI 检验也靠它定位")

    if base_dir is not None and texts.get("scaffold"):
        target = (base_dir / texts["scaffold"]).resolve()
        if not target.exists():
            report.warn(where, f"scaffold 路径不存在：{texts['scaffold']}")
        elif not target.is_dir() and target.suffix not in (".sh", ".command"):
            report.warn(where, f"scaffold 要指向目录或 .sh / .command：{texts['scaffold']}")

    if texts["output"] and not (texts["copy"] or texts["code"]):
        report.warn(where, "写了 output 但没写 copy / code——没有命令可以对照，"
                           "「应该看到」可能让读者困惑")

    # warning：纯讲解步骤
    has_action = (
        bool(find)
        or point is not None
        or bool(texts["copy"])
        or bool(texts["code"])
    )
    if not has_action and len(report.errors) == errors_before:
        report.warn(
            where,
            "既没有 find，也没有 copy / code / point——纯讲解步骤可以接受，"
            "但「指给我看」不会指任何位置",
        )

    # 教学法：有代码却没有任何详解/注释提示时提一句
    if texts["code"] and not texts["detail"] and "#" not in texts["code"]:
        report.warn(where, "这段代码没有注释，也没有 detail 详解：代码要能当教材，建议加注释和逐行说明")

    # warning：find 里没有中文，中文版软件可能认不出
    if (
        find
        and len(report.errors) == errors_before
        and not any(CJK.search(anchor) for anchor in find)
    ):
        report.warn(
            where,
            f"find 里全是英文（{_brief(' / '.join(find))}），中文版软件可能认不出，"
            "建议中英各写一份",
        )


# ---------------------------------------------------------------- 单课 / 工作区


def _check_course(path: Path, label: str, report: Report) -> tuple[str, int] | None:
    """校验一门课。

    返回 (course_id, 步数)；有 error 时返回 None（与 core/library.py 一样，
    出错的课程不会被载入，所以也不计入通过数）。
    """
    where = f"{label}/{path.name}"
    parsed = _read_json(path, where, report)
    if parsed is None:
        return None
    data, _text = parsed

    if not isinstance(data, dict):
        report.error(where, f"课程文件顶层必须是一个对象（现在是{_kind(data)}）")
        return None

    errors_before = len(report.errors)

    # title 建议有；没有就用文件名，只给 warning
    raw_title = data.get("title")
    if raw_title is None or (isinstance(raw_title, str) and not raw_title.strip()):
        report.warn(where, f"缺少 title，界面上会用文件名「{path.stem}」代替")
    elif not isinstance(raw_title, str):
        report.warn(where, f"title 应该是字符串（现在是{_kind(raw_title)}），会被转成文字")

    # id 用作去重；缺省时退回文件名（与 core/library.py 一致）
    raw_id = data.get("id")
    if raw_id is None or (isinstance(raw_id, str) and not raw_id.strip()):
        course_id = path.stem
        report.warn(where, f"缺少 id，会用文件名「{path.stem}」代替；建议写一个稳定的英文 id")
    elif isinstance(raw_id, str):
        course_id = raw_id.strip()
    else:
        course_id = str(raw_id)
        report.warn(where, f"id 应该是字符串（现在是{_kind(raw_id)}），会被转成「{course_id}」")

    # app：允许字符串（兼容老格式），但推荐对象
    app = data.get("app")
    if isinstance(app, str):
        report.warn(
            where,
            'app 写成了字符串，建议写成 {"name": "软件名", "match": ["软件名"]}',
        )
    elif app is not None and not isinstance(app, dict):
        report.error(where, f"app 必须是对象（现在是{_kind(app)}）")
    elif isinstance(app, dict):
        match = app.get("match")
        if match is not None and not isinstance(match, list):
            report.error(where, f"app.match 必须是字符串数组（现在是{_kind(match)}）")
        elif isinstance(match, list):
            for index, item in enumerate(match, 1):
                if not isinstance(item, str):
                    report.error(
                        where,
                        f"app.match 第 {index} 项必须是字符串（现在是{_kind(item)}）",
                    )

    # 教学法：开场悬念 + 里程碑鼓励（只给建议，不阻断）
    if not str(data.get("pitch") or "").strip():
        report.warn(where, "没有 pitch（开场悬念）：建议用 2~4 句讲清这门课要做什么、做完什么样")

    # format_version：向前兼容用
    version = data.get("format_version", 1)
    if isinstance(version, bool) or not isinstance(version, int):
        report.error(where, f"format_version 必须是整数（现在是{_kind(version)}）")
    elif version < 1:
        report.error(where, "format_version 必须 ≥ 1")
    elif version > 2:
        report.error(where, f"format_version={version} 比本程序支持的 2 新，请先升级陪练")

    # 课程级元数据
    for key in ("subtitle", "level", "intro", "pitch", "language", "author", "updated_at"):
        value = data.get(key)
        if value is not None and not isinstance(value, str):
            report.error(where, f"{key} 必须是字符串（现在是{_kind(value)}）")

    minutes = data.get("minutes")
    if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, int)):
        report.warn(where, f"minutes 应该是整数（现在是{_kind(minutes)}）")

    for key in ("goals", "prereq", "tags"):
        value = data.get(key)
        if value is None:
            continue
        if isinstance(value, str):
            report.warn(where, f'{key} 最好写成数组：["{_brief(value)}"]')
        elif not isinstance(value, list):
            report.error(where, f"{key} 必须是字符串数组（现在是{_kind(value)}）")
        else:
            for index, item in enumerate(value, 1):
                if not isinstance(item, str):
                    report.error(where, f"{key} 第 {index} 项必须是字符串（现在是{_kind(item)}）")

    resources = data.get("resources")
    if resources is not None:
        if not isinstance(resources, list):
            report.error(where, f"resources 必须是数组（现在是{_kind(resources)}）")
        else:
            for index, item in enumerate(resources, 1):
                if isinstance(item, str):
                    continue
                if not isinstance(item, dict):
                    report.error(
                        where,
                        f"resources 第 {index} 项要是字符串或 {{title, url}}（现在是{_kind(item)}）",
                    )
                    continue
                title = str(item.get("title") or "").strip()
                url = item.get("url")
                if not title and not str(url or "").strip():
                    report.error(where, f"resources 第 {index} 项既没有 title 也没有 url")
                if url is not None and not isinstance(url, str):
                    report.error(where, f"resources 第 {index} 项的 url 必须是字符串")
                elif isinstance(url, str) and url and not url.startswith(("http://", "https://")):
                    report.warn(where, f"resources 第 {index} 项的 url 不是 http(s) 链接：{_brief(url)}")

    if not data.get("intro") and not data.get("goals"):
        report.warn(where, "没有 intro / goals，建议写清楚这节课学完能得到什么")

    # steps：非空数组
    raw_steps = data.get("steps")
    if raw_steps is None:
        report.error(where, "缺少 steps（必须是非空数组，至少写一块具体操作）")
        return None
    if not isinstance(raw_steps, list):
        report.error(where, f"steps 必须是数组（现在是{_kind(raw_steps)}）")
        return None
    if not raw_steps:
        report.error(where, "steps 不能为空（至少写一块具体操作）")
        return None

    for index, raw_step in enumerate(raw_steps, 1):
        _check_step(raw_step, f"{where} 第 {index} 步", report, base_dir=path.parent)

    # 编程课：代码步后面建议紧跟「读代码」步（一门课只提示一次，不逐条刷屏）
    code_steps = 0
    covered = 0
    for index, raw_step in enumerate(raw_steps):
        if not isinstance(raw_step, dict):
            continue
        code = raw_step.get("code")
        if not isinstance(code, str) or not code.strip():
            continue
        code_steps += 1
        detail = raw_step.get("detail")
        nxt = raw_steps[index + 1] if index + 1 < len(raw_steps) else None
        nxt_detail = nxt.get("detail") if isinstance(nxt, dict) else None
        nxt_title = str(nxt.get("title") or "") if isinstance(nxt, dict) else ""
        if (isinstance(detail, str) and detail.strip()) \
                or (isinstance(nxt_detail, str) and nxt_detail.strip()) \
                or "读代码" in nxt_title:
            covered += 1
    code_total = sum(
        1 for item in raw_steps
        if isinstance(item, dict) and str(item.get("code") or "").strip())
    has_output = any(
        isinstance(item, dict) and str(item.get("output") or "").strip()
        for item in raw_steps)
    if code_total >= 3 and not has_output:
        report.warn(
            where,
            "有代码但没有任何 output：建议实际编译/运行一遍，把真实输出写进 output"
            "（并在课程目录留 verification.md）",
        )

    for index, raw_step in enumerate(raw_steps, 1):
        if not isinstance(raw_step, dict):
            continue
        title = str(raw_step.get("title") or "")
        if "读代码" in title and not str(raw_step.get("detail") or "").strip():
            report.warn(
                f"{where} 第 {index} 步",
                "「读代码」步没有 detail：要讲逐行、API 用法、还能怎么用、什么时候用",
            )

    if code_steps and covered < code_steps:
        report.warn(
            where,
            f"{code_steps - covered} 个代码步没有「读代码」：建议每段代码后加一步，"
            "指关键行 + 逐行讲 + 提一个理解问题",
        )

    if len(report.errors) > errors_before:
        return None
    return course_id, len(raw_steps)


def _check_workspace_meta(directory: Path, report: Report, label: str = "") -> None:
    """校验可选的 _workspace.json。"""
    meta_path = directory / "_workspace.json"
    where = f"{label or directory.name}/_workspace.json"
    if not meta_path.exists():
        return
    if not meta_path.is_file():
        report.error(where, "这里应该是一个文件，不是文件夹")
        return

    parsed = _read_json(meta_path, where, report)
    if parsed is None:
        return
    meta, _text = parsed
    if not isinstance(meta, dict):
        report.error(where, f"顶层必须是一个对象（现在是{_kind(meta)}）")
        return

    # core/library.py 会 int(order)，所以这里非法会让程序直接报错
    raw_order = meta.get("order")
    if raw_order is not None and raw_order != "":
        try:
            int(raw_order)
        except (TypeError, ValueError):
            report.error(
                where,
                f"order 必须是整数（现在是{_kind(raw_order)}「{_brief(raw_order)}」），"
                "否则程序读取目录时会出错",
            )
        else:
            if not raw_order:
                report.warn(
                    where,
                    "order 写 0 会被当成「没填」（默认排到最后），建议从 1 开始编号",
                )


# ---------------------------------------------------------------- 路径收集


def _add_scan(targets: dict[Path, Target], directory: Path, label: str = "") -> None:
    """把一个目录登记为「按目录扫描」的工作区。"""
    name = label or directory.name
    target = targets.get(directory)
    if target is None:
        targets[directory] = Target(directory, None, True, name)
    else:
        target.files = None
        target.check_meta = True
        target.label = name


def _add_files(
    targets: dict[Path, Target],
    directory: Path,
    files: Iterable[Path],
    check_meta: bool,
) -> None:
    """把若干指定文件归到它的父目录（工作区）下。"""
    target = targets.get(directory)
    if target is None:
        targets[directory] = Target(directory, set(files), check_meta)
        return
    if target.files is None:  # 已经决定扫全目录，不用再单独加
        return
    target.files.update(files)
    target.check_meta = target.check_meta or check_meta


def _collect_targets(path_args: Sequence[str], report: Report) -> dict[Path, Target]:
    """把命令行里的目录/文件整理成「工作区 → 文件」的映射。"""
    targets: dict[Path, Target] = {}

    for raw in path_args:
        path = Path(raw).expanduser()
        if not path.exists():
            report.error(str(path), "找不到这个路径（检查一下路径拼写）")
            continue
        raw_name = path.name          # 软链名优先，报错时用户才看得懂
        path = path.resolve()

        if path.is_file():
            if path.suffix.lower() != ".json":
                report.error(str(path), f"不是 .json 文件（现在是「{path.suffix or '无后缀'}」）")
                continue
            if path.name == "_workspace.json":
                # 只校验元数据，把它所在目录当工作区
                _add_files(targets, path.parent, [], check_meta=True)
                continue
            if path.name.startswith("."):
                report.warn(
                    f"{path.parent.name}/{path.name}",
                    "文件名以 . 开头，自动扫描时会被跳过；这里按你指定的文件校验",
                )
            elif path.name.startswith("_"):
                report.warn(
                    f"{path.parent.name}/{path.name}",
                    "文件名以 _ 开头，自动扫描时会被跳过；这里按你指定的文件校验",
                )
            _add_files(targets, path.parent, [path], check_meta=False)
            continue

        if not path.is_dir():
            report.error(str(path), "既不是文件也不是目录")
            continue

        try:
            entries = list(path.iterdir())
        except OSError as exc:
            report.error(str(path), f"读不了这个目录：{exc.strerror or exc}")
            continue

        # 目录里直接有课程 json（例如直接传 workspaces/学习Unity3D/），
        # 或只有 _workspace.json（还没写课程的模块），就当成单个工作区。
        direct = [
            entry
            for entry in entries
            if entry.is_file()
            and entry.suffix == ".json"
            and not entry.name.startswith("_")
            and not entry.name.startswith(".")
        ]
        has_meta = (path / "_workspace.json").is_file()
        if direct or has_meta:
            _add_scan(targets, path, label=raw_name)
            continue

        subdirs = sorted(
            (
                entry
                for entry in entries
                if entry.is_dir() and not entry.name.startswith(".")
            ),
            key=lambda entry: _natural_key(entry.name),
        )
        if not subdirs:
            report.error(
                str(path),
                "这个目录里既没有课程 .json，也没有子目录（工作区根目录下应该是一层模块目录）",
            )
            continue
        for subdir in subdirs:
            _add_scan(targets, subdir, label=subdir.name)

    return targets


# ---------------------------------------------------------------- 主流程


def run(path_args: Sequence[str]) -> Report:
    """执行一次完整校验，返回 Report。"""
    report = Report()
    targets = _collect_targets(path_args, report)
    report.workspaces = len(targets)

    for target in targets.values():
        if target.check_meta:
            _check_workspace_meta(target.directory, report, target.label)

        if target.files is None:
            paths = sorted(
                target.directory.glob("*.json"),
                key=lambda item: _natural_key(item.name),
            )
            paths = [
                item
                for item in paths
                if item.is_file()
                and not item.name.startswith("_")
                and not item.name.startswith(".")
            ]
        else:
            paths = sorted(target.files, key=lambda item: _natural_key(item.name))

        seen: dict[str, str] = {}
        for path in paths:
            result = _check_course(path, target.label or target.directory.name, report)
            if result is None:
                continue
            course_id, step_count = result
            report.courses += 1
            report.steps += step_count

            # 课程 id 在同一工作区内唯一
            if course_id in seen:
                report.error(
                    f"{target.label or target.directory.name}/{path.name}",
                    f"课程 id「{course_id}」和 {seen[course_id]} 重复"
                    "（同一工作区内 id 必须唯一）",
                )
            else:
                seen[course_id] = path.name

    return report


def _display(path: Path) -> str:
    """能显示相对路径就显示相对的，输出短一点。"""
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _summary_line(report: Report) -> str:
    counts = f"{report.workspaces} 个工作区 / {report.courses} 门课 / {report.steps} 步"
    if report.errors:
        tail = f"{len(report.errors)} 个错误"
        if report.warnings:
            tail += f" / {len(report.warnings)} 个警告"
        return f"✗ {counts}，{tail}"
    if report.warnings:
        return f"✓ {counts}，没有错误（{len(report.warnings)} 个警告）"
    return f"✓ {counts}，没有错误"


def _print_human(report: Report, inputs: Sequence[str]) -> None:
    header = "、".join(inputs)
    print(f"校验 {header}（{report.workspaces} 个工作区）\n")

    if report.errors:
        print("错误：")
        for issue in report.errors:
            print(f"  ✗ {issue.where}：{issue.message}")

    if report.warnings:
        if report.errors:
            print()
        print("警告（不影响使用，可以不改）：")
        limit = 30
        for issue in report.warnings[:limit]:
            print(f"  ! {issue.where}：{issue.message}")
        if len(report.warnings) > limit:
            print(f"  … 还有 {len(report.warnings) - limit} 条警告，"
                  "用 --json 看完整列表")

    if report.errors or report.warnings:
        print()
    print(_summary_line(report))


def _print_json(report: Report) -> None:
    payload = {
        "ok": report.ok,
        "summary": {
            "workspaces": report.workspaces,
            "courses": report.courses,
            "steps": report.steps,
            "errors": len(report.errors),
            "warnings": len(report.warnings),
        },
        "errors": [
            {"where": issue.where, "message": issue.message}
            for issue in report.errors
        ],
        "warnings": [
            {"where": issue.where, "message": issue.message}
            for issue in report.warnings
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="校验陪练 Coach 的课程 JSON（工作区 → 课程 → 步骤）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "例子：\n"
            "  python3 tools/check_courses.py\n"
            "  python3 tools/check_courses.py workspaces/学习Unity3D\n"
            "  python3 tools/check_courses.py /tmp/new-courses/*.json --json\n"
            "\n"
            "退出码：0 = 没有错误（可以有 warning）；1 = 有 error。"
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="路径",
        help="要校验的目录或 .json 文件；不传时校验 workspaces/",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出机器可读的 JSON（不打印中文报告）",
    )
    args = parser.parse_args(argv)

    inputs = list(args.paths) or [str(DEFAULT_DIR)]
    if not args.paths and not DEFAULT_DIR.exists():
        print(f"找不到默认的 workspaces 目录：{DEFAULT_DIR}", file=sys.stderr)
        return 1

    report = run(inputs)

    if args.json:
        _print_json(report)
    else:
        shown = [str(path) for path in args.paths] if args.paths else [_display(DEFAULT_DIR)]
        _print_human(report, shown)

    return 0 if report.ok else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
