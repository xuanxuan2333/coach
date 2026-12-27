"""工作区（模块）× 课程 的读取与校验。

**课程内容 100% 来自文件，程序里没有任何一节课是写死的。**
加课 = 往 workspaces/<模块>/ 里放一个 .json，然后点首页「重新扫描」。

目录约定：

    workspaces/
      学习Unity3D/
        _workspace.json          {"name": "...", "emoji": "🧩", "desc": "...", "order": 1}
        01-从安装到第一个方块.json
        02-第一个脚本.json
      学习Blender/
        ...

一门课就是一个 .json 文件，格式见 docs/课程格式.md，
机器可读的 schema 在 docs/course.schema.json。
`_` 开头的文件会被当成元数据跳过。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = BASE / "workspaces"

DEFAULT_EMOJI = "📚"
FORMAT_VERSION = 2


class CourseError(ValueError):
    pass


@dataclass
class Resource:
    title: str
    url: str


@dataclass
class Media:
    type: str               # image | gif
    src: str                # 相对课程文件的路径
    caption: str = ""


@dataclass
class Step:
    title: str
    say: str
    tip: str = ""
    warn: str = ""          # 风险提示：会删东西 / 会花钱 / 不可撤销
    check: str = ""         # 完成判据：做完应该看到什么
    find: list[str] = field(default_factory=list)
    copy: str = ""
    scaffold: str = ""
    code: str = ""
    diff: bool = False        # code 按 diff 渲染：+ 新增 / - 删除
    file: str = ""            # diff/代码步要改的文件路径（定位 + AI 检验用）
    exercise: bool = False    # 练习步：先自己做，再看参考答案
    output: str = ""        # 执行命令后应该看到的输出，用来核对结果
    point: tuple[float, float] | None = None
    media: list[Media] = field(default_factory=list)
    stage: str = ""         # 进度感：第 2 幕 · 搭骨架
    detail: str = ""        # 长文详解，点「详解」弹窗看
    celebrate: str = ""     # 里程碑鼓励
    bulk: bool = False      # 重复操作步：可一键跳过，快速进入下一步
    bulk_tip: str = ""      # 说明这几步在做什么（跳过后用户心里有数）


@dataclass
class Course:
    id: str
    title: str
    subtitle: str
    level: str
    minutes: int
    intro: str
    pitch: str
    goals: list[str]
    prereq: list[str]
    resources: list[Resource]
    tags: list[str]
    language: str
    author: str
    updated_at: str
    format_version: int
    app_name: str
    app_match: list[str]
    steps: list[Step]
    path: Path
    workspace: "Workspace | None" = None

    @property
    def count(self) -> int:
        return len(self.steps)


@dataclass
class Workspace:
    id: str
    name: str
    emoji: str
    desc: str
    order: int
    path: Path
    category: str = ""
    courses: list[Course] = field(default_factory=list)


def _natural_key(name: str) -> list:
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


def _as_str(value, where: str, key: str, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        raise CourseError(f"{where} 的 {key} 必须是字符串")
    return str(value).strip()


def _as_str_list(value, where: str, key: str) -> list[str]:
    """接受 ["a","b"] 或单个字符串。"""
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if not isinstance(value, list):
        raise CourseError(f"{where} 的 {key} 必须是字符串数组")
    out = []
    for item in value:
        if isinstance(item, (dict, list)):
            raise CourseError(f"{where} 的 {key} 里只能是字符串")
        if str(item).strip():
            out.append(str(item).strip())
    return out


def _as_resources(value, where: str) -> list[Resource]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise CourseError(f"{where} 的 resources 必须是数组")
    out = []
    for item in value:
        if isinstance(item, str):
            out.append(Resource(title=item.strip(), url=""))
        elif isinstance(item, dict):
            title = str(item.get("title") or item.get("name") or "").strip()
            url = str(item.get("url") or item.get("link") or "").strip()
            if not (title or url):
                continue
            out.append(Resource(title=title or url, url=url))
        else:
            raise CourseError(f"{where} 的 resources 每一项要是字符串或 {{title, url}}")
    return out


MEDIA_EXT = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
             ".gif": "gif", ".apng": "gif"}


def _as_media(value, where: str) -> list[Media]:
    """支持三种写法：
       "media": [{"type":"image","src":"assets/a.png","caption":"..."}]
       "media": ["assets/a.png", "assets/b.gif"]
       "image": "assets/a.png" / "gif": "assets/a.gif"（简写，一个）
    """
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise CourseError(f"{where} 的 media 必须是数组")
    out: list[Media] = []
    for item in value:
        if isinstance(item, str):
            src = item.strip()
            if not src:
                continue
            kind = MEDIA_EXT.get(Path(src).suffix.lower(), "image")
            out.append(Media(type=kind, src=src))
        elif isinstance(item, dict):
            src = str(item.get("src") or item.get("path") or "").strip()
            if not src:
                raise CourseError(f"{where} 的 media 里有一项没有 src")
            kind = str(item.get("type") or "").strip() or MEDIA_EXT.get(
                Path(src).suffix.lower(), "image")
            if kind not in ("image", "gif"):
                raise CourseError(f"{where} 的 media type 只能是 image 或 gif")
            out.append(Media(type=kind, src=src,
                             caption=str(item.get("caption") or "").strip()))
        else:
            raise CourseError(f"{where} 的 media 里只能是字符串或对象")
    return out


def _as_bool(value, where: str, key: str) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(value, (int, float)):
        return bool(value)
    raise CourseError(f"{where} 的 {key} 必须是 true/false")


def parse_step(raw: dict, where: str) -> Step:
    if not isinstance(raw, dict):
        raise CourseError(f"{where} 不是一个对象")
    title = _as_str(raw.get("title"), where, "title")
    say = _as_str(raw.get("say") if "say" in raw else raw.get("text"), where, "say")
    if not title or not say:
        raise CourseError(f"{where} 缺少 title 或 say")

    point = raw.get("point")
    if point is not None:
        if not (isinstance(point, (list, tuple)) and len(point) == 2):
            raise CourseError(f"{where} 的 point 要写成 [x, y]")
        try:
            point = (float(point[0]), float(point[1]))
        except (TypeError, ValueError) as exc:
            raise CourseError(f"{where} 的 point 里必须是数字") from exc
        if not (0 <= point[0] <= 1 and 0 <= point[1] <= 1):
            raise CourseError(f"{where} 的 point 必须是 0~1 的比例，不是像素")

    for key in ("tip", "warn", "check", "copy", "scaffold", "code", "output",
                "stage", "detail", "celebrate"):
        if raw.get(key) is not None and not isinstance(raw.get(key), str):
            raise CourseError(f"{where} 的 {key} 必须是字符串")

    media = _as_media(raw.get("media"), where)
    for key, forced in (("image", "image"), ("gif", "gif")):
        shorthand = raw.get(key)
        if shorthand is not None:
            if not isinstance(shorthand, str):
                raise CourseError(f"{where} 的 {key} 必须是图片路径字符串")
            if shorthand.strip():
                media.append(Media(type=forced, src=shorthand.strip()))

    return Step(
        title=title,
        say=say,
        tip=_as_str(raw.get("tip"), where, "tip"),
        warn=_as_str(raw.get("warn"), where, "warn"),
        check=_as_str(raw.get("check"), where, "check"),
        find=_as_str_list(raw.get("find"), where, "find"),
        copy=_as_str(raw.get("copy"), where, "copy"),
        scaffold=_as_str(raw.get("scaffold"), where, "scaffold"),
        code=_as_str(raw.get("code"), where, "code"),
        file=_as_str(raw.get("file"), where, "file"),
        diff=_as_bool(raw.get("diff"), where, "diff"),
        exercise=_as_bool(raw.get("exercise"), where, "exercise"),
        bulk=_as_bool(raw.get("bulk"), where, "bulk"),
        bulk_tip=_as_str(raw.get("bulk_tip"), where, "bulk_tip"),
        output=_as_str(raw.get("output"), where, "output"),
        point=point,
        media=media,
        stage=_as_str(raw.get("stage"), where, "stage"),
        detail=_as_str(raw.get("detail"), where, "detail"),
        celebrate=_as_str(raw.get("celebrate"), where, "celebrate"),
    )


def parse_course(path: Path) -> Course:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise CourseError(f"JSON 格式错误：{exc}") from exc
    if not isinstance(data, dict):
        raise CourseError("课程文件顶层必须是一个对象")

    where = path.stem
    version = data.get("format_version", 1)
    try:
        version = int(version)
    except (TypeError, ValueError) as exc:
        raise CourseError("format_version 必须是整数") from exc
    if version > FORMAT_VERSION:
        raise CourseError(
            f"format_version={version} 比本程序支持的 {FORMAT_VERSION} 新，请先升级陪练")

    app = data.get("app") or {}
    if isinstance(app, str):
        app = {"name": app}
    if not isinstance(app, dict):
        raise CourseError("app 必须是对象")

    raw_steps = data.get("steps") or []
    if not isinstance(raw_steps, list) or not raw_steps:
        raise CourseError("steps 不能为空")

    steps = [parse_step(s, f"第 {i + 1} 步") for i, s in enumerate(raw_steps)]

    minutes = data.get("minutes") or 0
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        minutes = 0

    return Course(
        id=_as_str(data.get("id"), where, "id") or path.stem,
        title=_as_str(data.get("title"), where, "title") or path.stem,
        subtitle=_as_str(data.get("subtitle"), where, "subtitle") or f"{len(steps)} 步",
        level=_as_str(data.get("level"), where, "level"),
        minutes=minutes,
        intro=_as_str(data.get("intro"), where, "intro"),
        pitch=_as_str(data.get("pitch"), where, "pitch"),
        goals=_as_str_list(data.get("goals"), "课程", "goals"),
        prereq=_as_str_list(data.get("prereq"), "课程", "prereq"),
        resources=_as_resources(data.get("resources"), "课程"),
        tags=_as_str_list(data.get("tags"), "课程", "tags"),
        language=_as_str(data.get("language"), where, "language"),
        author=_as_str(data.get("author"), where, "author"),
        updated_at=_as_str(data.get("updated_at"), where, "updated_at"),
        format_version=version,
        app_name=_as_str(app.get("name"), "app", "name"),
        app_match=[x.lower() for x in _as_str_list(app.get("match"), "app", "match")],
        steps=steps,
        path=path,
    )


def load_workspace(directory: Path) -> tuple[Workspace, list[str]]:
    problems: list[str] = []
    meta: dict = {}
    meta_file = directory / "_workspace.json"
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            problems.append(f"{directory.name}/_workspace.json: {exc}")
            meta = {}
        if not isinstance(meta, dict):
            problems.append(f"{directory.name}/_workspace.json: 顶层必须是对象")
            meta = {}

    try:
        order = int(meta.get("order") or 999)
    except (TypeError, ValueError):
        problems.append(f"{directory.name}/_workspace.json: order 必须是整数")
        order = 999

    ws = Workspace(
        id=directory.name,
        name=str(meta.get("name") or directory.name),
        emoji=str(meta.get("emoji") or DEFAULT_EMOJI),
        desc=str(meta.get("desc") or ""),
        order=order,
        path=directory,
        category=str(meta.get("category") or "").strip(),
    )

    for path in sorted(directory.glob("*.json"), key=lambda p: _natural_key(p.name)):
        if path.name.startswith("_") or path.name.startswith("."):
            continue
        try:
            course = parse_course(path)
        except CourseError as exc:
            problems.append(f"{directory.name}/{path.name}: {exc}")
            continue
        course.workspace = ws
        ws.courses.append(course)

    ids = [c.id for c in ws.courses]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"{directory.name}: 课程 id 重复「{dup}」")
    return ws, problems


def load_all(directory: Path | None = None) -> tuple[list[Workspace], list[str]]:
    directory = directory or WORKSPACE_DIR
    workspaces: list[Workspace] = []
    problems: list[str] = []
    if not directory.exists():
        return workspaces, [f"找不到工作区目录：{directory}"]

    for sub in sorted(p for p in directory.iterdir() if p.is_dir() and not p.name.startswith(".")):
        ws, errs = load_workspace(sub)
        workspaces.append(ws)
        problems.extend(errs)
    workspaces.sort(key=lambda w: (w.order, _natural_key(w.name)))
    return workspaces, problems


CATEGORY_FILE = "_categories.json"
DEFAULT_CATEGORY = "未分类"
DEFAULT_CATEGORY_EMOJI = "📂"


def load_categories(directory: Path | None = None) -> dict[str, dict]:
    """workspaces/_categories.json：{"游戏引擎": {"emoji": "🎮", "order": 1}}，可选。"""
    path = (directory or WORKSPACE_DIR) / CATEGORY_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def group_by_category(workspaces: list[Workspace],
                      directory: Path | None = None) -> list[tuple[str, str, list[Workspace]]]:
    """返回 [(大类名, emoji, 模块列表)]，按 _categories.json 的 order 排。"""
    meta = load_categories(directory)
    buckets: dict[str, list[Workspace]] = {}
    for ws in workspaces:
        name = ws.category or DEFAULT_CATEGORY
        buckets.setdefault(name, []).append(ws)

    rows = []
    for name, items in buckets.items():
        info = meta.get(name) if isinstance(meta.get(name), dict) else {}
        order = info.get("order")
        if isinstance(order, bool) or not isinstance(order, int):
            # 没在 _categories.json 里登记的，排在登记过的后面
            order = 1000 + min(w.order for w in items)
        if name == DEFAULT_CATEGORY:
            order = 99999
        emoji = str(info.get("emoji") or DEFAULT_CATEGORY_EMOJI)
        rows.append((order, name, emoji, sorted(items, key=lambda w: (w.order, _natural_key(w.name)))))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [(name, emoji, items) for _, name, emoji, items in rows]


def search(workspaces: list[Workspace], query: str, limit: int = 40) -> list[tuple[Workspace, Course]]:
    """按课程名 / 模块名 / 标签搜索，课程名命中优先。"""
    q = (query or "").strip().lower()
    if not q:
        return []
    hits: list[tuple[float, int, str, Workspace, Course]] = []
    for ws in workspaces:
        for course in ws.courses:
            title = course.title.lower()
            hay = " ".join([title, ws.name.lower(), " ".join(course.tags).lower(),
                            course.subtitle.lower(), course.intro.lower()])
            if q not in hay:
                continue
            if title.startswith(q):
                rank = 0.0
            elif q in title:
                rank = 1.0
            elif q in ws.name.lower():
                rank = 2.0
            else:
                rank = 3.0
            hits.append((rank, ws.order, course.title, ws, course))
    hits.sort(key=lambda h: (h[0], h[1], _natural_key(h[2])))
    return [(ws, course) for *_, ws, course in hits[:limit]]
