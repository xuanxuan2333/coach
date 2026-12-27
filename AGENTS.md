# AGENTS.md · 给开发者和 AI agent 的项目指南

> 你在改一个 macOS 桌面小工具：置顶浮窗 + 离线 OCR 指路 + DeepSeek 答疑。
> 课程内容全部来自 `workspaces/` 里的 JSON，**代码里没有写死任何一节课**。
> 先读这一页，再动手。

---

## 0. 30 秒上手

```bash
cd coach
python3 app.py                      # 启动（需要带 tkinter 的 python3）
python3 -m unittest discover -s tests   # 单元测试（不弹窗，毫秒级）
python3 tools/check_courses.py      # 校验所有课程文件
python3 scripts/smoke_ui.py         # UI 冒烟：把所有课程每一步渲染一遍（会弹窗几秒）
```

技术栈：**Python 3.9+ 标准库 + Tkinter**，加两个用系统 `clang` 编译的 Objective-C 小工具
（`bin/ocr` 文字识别、`bin/front` 前台 App）。没有 pip 依赖，没有网络依赖（AI 除外）。

主要文件：

| 文件 | 行数 | 职责 |
| --- | --- | --- |
| `app.py` | ~1900 | 全部界面与交互：首页/课程列表/播放/折叠/媒体/AI/读屏/标位置 |
| `core/library.py` | ~310 | 课程与模块的数据模型、JSON 解析 |
| `core/progress.py` | ~100 | 学习进度读写（`.progress.json`） |
| `core/locator.py` | ~120 | 文字锚点模糊匹配 |
| `core/capture.py` | ~80 | 截屏、PNG 尺寸、sips 缩放 |
| `core/ocr.py` | ~95 | 编译并调用 `bin/ocr`、`bin/front` |
| `core/pointer.py` | ~125 | 屏幕上的「点这里」红贴纸 |
| `core/plan.py` | ~55 | 课程表（`plan.json`）：阶段/条目/目标/每日分钟数 |
| `core/notes.py` | ~40 | 学员随手记（`notes.md`，gitignored）：写/读 |
| `core/ai.py` | ~140 | DeepSeek key 查找、带图请求 |
| `tools/check_courses.py` | ~750 | 课程文件批量校验（独立，不 import 项目代码） |
| `tools/gen_section.py` | ~330 | 「生成今天这节」：DeepSeek 写本节 → 沙盒实测代码 → 校验 → 落盘 |

---

## 1. 五条硬约束（违反就会出 bug）

### 1.1 Tk 只在一个线程里碰

Tk 不是线程安全的。**任何 `widget.*`、`root.*`、`variable.set()` 都必须在主线程**。

后台线程只做 IO/计算，结果通过 `self.q.put((kind, gen, payload))` 送回，
主线程的 `_poll()`（每 60ms）消费。现有三个后台线程：`_work`（截屏+识别）、
`_reader_work`（读屏）、`_ai_worker`（HTTP）。加新线程时照抄这个模式。

截屏这类「先隐藏窗口、再拍照、再恢复」的动作必须在主线程做（见 `_grab_for_ai`），
不能用后台线程反过来调 Tk。

### 1.2 截图前必须把浮窗藏起来

否则会把自己截进去，OCR 认到自己面板上的字。标准写法：

```python
alpha = float(self.root.attributes("-alpha"))
self.root.attributes("-alpha", 0.02)
self.pointer.hide()
self.root.update(); time.sleep(0.2)     # 让窗口管理器真的重绘
capture.grab(path, region=(0, 0, sw, sh))
# finally 里一定要恢复
self.root.attributes("-alpha", alpha or 1.0)
```

漏了恢复，用户会觉得程序「消失了」。

### 1.3 坐标系有三套，换算只在一处

- OCR 返回**归一化坐标** 0~1，原点左上角；
- Tk 用**点（point）**，`winfo_screenwidth()` 是点；
- 截图 PNG 是像素，Retina 下 `scale = png宽 / 屏幕宽`（通常是 2）。

换算只在 `locator.locate()` 和 `CoachApp._work()` 里做，别在别处重新发明。
`screencapture -R` 也吃**点**，不是像素。

### 1.4 置顶有顺序

macOS 上无边框窗口如果先设 `-topmost` 再显示，会躲在别的 App 后面。正确顺序：

```python
top.deiconify()
top.update_idletasks()          # 先让 NSWindow 建出来
top.attributes("-topmost", True)
```

`root` 也一样：`_collapse()` 里 `overrideredirect(True)` 之后要重新设 topmost。

### 1.5 课程内容不许进代码

所有课程来自 `workspaces/<模块>/<课程>.json`。加字段可以，但：
- 新字段必须**可选**，缺省要有合理值（老文件不能挂）；
- 要同步改 5 个地方（见 §6 Recipe A）；
- 不要为了某节课写 `if course.id == "xxx"` 这种特判。

---

## 2. 目录地图

```
coach/
├── app.py                    # UI 与交互（下面 §4 有函数索引）
├── plan.json                 # 课程表：目标 + 每日分钟 + 阶段清单（{ws,course} 或 {todo} 占位）
├── notes.md                  # 学员随手记（个人数据，不提交；生成课程时参考）
├── 启动陪练.command           # 终端启动（继承终端的 TCC 权限）
├── core/
│   ├── library.py            # Workspace / Course / Step dataclass + 解析
│   ├── progress.py           # 学习进度（.progress.json，纯标准库）
│   ├── locator.py            # norm() / clean() / score() / locate()
│   ├── capture.py            # grab() / png_size() / resize_png()
│   ├── ocr.py                # ensure_built() / recognize() / front_app()
│   ├── hotkey.py             # 编译并启动全局快捷键（SIGUSR1 通知）
│   ├── pet.py                # 桌宠：图片 / Canvas 小鲸鱼、眨眼、飘动
│   ├── pointer.py            # 红贴纸 Toplevel
│   └── ai.py                 # api_key() / to_data_uri() / ask()
├── tools/
│   ├── ocr.m / front.m       # Objective-C 源码（编译产物在 bin/）
│   ├── hotkey.m              # 全局快捷键 ⌃⌥⌘H（Carbon，编译产物 bin/hotkey）
│   ├── check_courses.py      # 独立校验器
│   ├── gen_section.py        # 「生成今天这节」（--mock 离线测试）
│   ├── new_workspace.py      # 建模块目录
│   ├── install_skill.py      # 装 skill 到 ~/.dsh/skills
│   ├── mkicon.m              # 生成 App 图标
│   └── mkdemo.m              # 生成示例配图 / GIF
├── workspaces/               # 课程内容（数据）
│   └── _categories.json      # 大类定义（可选）
│       <模块>/feedback/<课程id>.md     # 学员提问自动记录，生成下一节时带着走
│       <模块>/<课程id>.map.md          # 课程地图（已学小节 + 待生成）
│       <模块>/verification-<课程id>.md # 生成时代码实测记录
├── docs/                     # 课程格式、schema、生成提示词、模板
│   └── agent/                # 给 agent 的 10 份阶段文档（skill references 的源）
├── skills/coach-course-author/  # DSH skill：SKILL.md（自包含总纲）+ references 软链
├── scripts/smoke_ui.py       # UI 冒烟
├── tests/test_core.py        # 单元测试
└── .cache/                   # 临时截图（启动时清 1 小时前的）
```

桌面上的 `陪练.app` 只是壳：`Contents/MacOS/launcher` 里写死了项目路径，
改目录位置要一起改（README 有说明）。

---

## 3. 数据流

### 3.1 启动

```
Tk() → CoachApp.__init__
  ├─ library.load_all()          # 扫 workspaces/，坏文件进 self.problems
  ├─ _build_shell()              # pin 住 header / body / 折叠条
  ├─ _build_home/_courses/_player
  ├─ show_home()
  └─ _poll() 每 60ms 消费队列
```

`show_home`（大类）/ `show_spaces`（类里的模块）/ `show_courses` / `show_player` 是四个状态，
`self.view` 记当前，`self.current_category` 记从哪个大类进来的；`go_back()` 逐级返回。
`_current()` 返回 `(workspace, course, step)`，别的视图返回 None。

### 3.2 「指给我看」

```
locate_now() 主线程：busy=True, 记 alpha, 设 0.02, 170ms 后开线程
  └─ _work() 线程：capture.grab → ocr.recognize → locator.locate
        → 再截一张目标附近 380x200 的放大图 → sips 缩到 2*PREVIEW_W
        → q.put(("done", gen, payload))
  └─ _poll() 主线程：恢复 alpha → _apply()
        → _show_preview()（这时候才把截图区 pack 出来）
        → pointer.show()（贴纸）
```

`gen` 是代次号：用户连点两次时，旧结果直接丢弃（`if gen != self._gen: continue`）。

### 3.3 标位置（图标按钮）

```
mark_position() 主线程：隐藏窗口 → 截整屏 → 恢复 → 全屏 Toplevel 铺这张图
  └─ 用户拖框 → 松手 → _apply_marked(cx, cy)
        ├─ step.point = (cx/sw, cy/sh)      # 内存里立刻生效
        ├─ _persist_point()                 # 直接改课程 JSON（写回 point）
        └─ pointer.show()                   # 立刻贴一张「点这里」
```

注意：这是**唯一会写课程文件的地方**，写之前先 `json.loads` 原文件、只改 `steps[i]["point"]`，
再整体 dump（`ensure_ascii=False, indent=2`）。文件不可写时只改内存，并在状态栏说明。

### 3.4 步骤媒体（图片 / GIF）

`render_step()` → `_show_media()`：
- 路径相对课程文件（`(course.path.parent / m.src)`），文件不存在就画一行提示；
- GIF 只取首帧（`format="gif -index 0"`）显示，配 GIF 角标；点一下用系统预览播放（Tk 解不了增量帧）；
- 切步骤 / 离开播放页时 `_hide_media()` 清空画布和引用；
- 出「指给我看」的截图时会先 `_hide_media()`，因为面板高度有限（媒体 + 截图 + 卡片会超 724px）。

### 3.5 问 AI

```
_ai_send() 主线程
  ├─ 拼上下文：_ai_context() = 模块/课程/第几步/say/tip/find/code/output
  ├─ 要截图就 _grab_for_ai()（隐藏浮窗和 AI 窗，主线程）
  ├─ 历史 + 新消息塞进 self._ai_history
  └─ 线程：ai.to_data_uri() → ai.ask() → q.put(("ai", ...))
  └─ _poll：_ai_finish() 渲染 Markdown 里的 `代码`
```

key 查找顺序：`DEEPSEEK_API_KEY` → `coach/config.json` → 桌面 `deepseek code` 文件。
**永远不要把 key 打进日志、异常信息或提交里。**

### 3.6 「生成今天这节」（AI 现写课程）

```
_plan_gen() 主线程：检查 key → _gen_busy=True → 卡片显示「生成中…」
  └─ _gen_worker() 线程：subprocess 跑 tools/gen_section.py --todo ... --into ... --course ...
  └─ q.put(("gen_section", 0, payload))
  └─ _poll：_gen_finish() → reload_library()（重扫课程）→ 首页状态栏报结果
```

`gen_section.py` 内部：读课程地图（`<course>.map.md`）+ 学员反馈（`feedback/<course>.md`）
和全局笔记（`notes.md`）
→ DeepSeek 生成本节 steps → 每个代码步在 `.gen-sandbox` 里编译/运行，真实输出写进 `output`
→ `library.parse_course` 校验 → 落盘 + 写 `verification-<course>.md` + 更新课程地图。
`--mock` 离线跑内置样例（测试用）。**教学法规则的权威来源是 skill `coach-course-author`，
改 skill 时同步更新该工具的 `SYSTEM_PROMPT`；学员画像（10 年经验、跳过基础）也写在里面。**

`--propose --at N --note "..."` 是「现场提案」模式（不落盘）：AI 分析笔记，返回当场补课
`patch`（2~4 步，插到第 N 步之后）+ 可选的 `proposal`（把当前步之后所有剩余步骤整体换成
`new_tail`，含 summary/reason/rest_map 供学员决策）。App 端 `_propose_finish` 有提案时弹
`_proposal_dialog`（应用改动 / 只补课 / 仅记笔记），用户批准后把方案写进
`.cache/apply-plan.json`，再调 `--apply --plan` 落盘；`_apply_finish` 补完 reload 后
**留在原课程原步骤**。patch 和 new_tail 的代码都会沙盒实测，合并结果必须过
`library.parse_course` 才写文件。

---

## 4. 代码地图（按主题找函数）

| 想改什么 | 看哪里 |
| --- | --- |
| 颜色/字号/尺寸 | `app.py` 顶部常量 + `_fonts()` |
| 按钮样式 | `_btn()` |
| 首页大类 / 类里的模块 | `_build_home` / `_fill_home` / `_build_spaces` / `_fill_spaces` |
| 课程表（plan.json / 今日卡片 / 心血来潮） | `core/plan.py` / `show_plan` / `_fill_plan` / `_plan_card` / `_plan_next` / `_plan_todo_count` / `_plan_copy_todo` / `_whim` |
| 生成今天这节 / 学员反馈记录 | `_plan_gen` / `_gen_worker` / `_gen_finish` / `_note_feedback` / `tools/gen_section.py` |
| 随手记（📝 / ⌘N，记一笔 → 提案 → 你批准才改课） | `open_notes` / `core/notes.py` / `_note_feedback` / `_start_patch` / `_patch_worker` / `_propose_finish` / `_proposal_dialog` / `_launch_apply` / `_apply_worker` / `_apply_finish` |
| 对老师说（自然语言入口：随便上课 / 想学 X） | `_teacher_send` / `_classify_teacher_input` / `_offer_course` / `_offer_generate` / `_generate_topic` / `_gen_todo_item` |
| 问老师引导（不知道学什么） | `_ask_teacher` / `_teacher_context` / `_teacher_worker` / `_teacher_dialog` |
| 学员画像（喜好/兴趣/短板） | `core/profile.py` / `_note_preference` |
| 重复操作跳过（bulk） | `core/library.py`（bulk/bulk_tip）/ `_bulk_run` / `_render_bulk` / `_skip_bulk` |
| diff 改文件页 + AI 检验 | `_render_extra`（diff 分支）/ `_diff_file` / `_diff_snippet` / `_check_edit` / `_check_worker` / `_check_edit_finish` |
| 搜索 | `open_search` / `_search_update` / `_search_open` |
| 课程列表 / 课程详情 | `_fill_courses` / `show_course_info` |
| 播放页布局 | `_build_player` |
| 课程结束页（返回列表 / 下一课） | `_build_finished` / `show_finished` / `_finish_next` |
| 一步的渲染（含 check/warn/celebrate） | `render_step` / `_render_extra` |
| 详解弹窗（点一次开、再点收起） | `_show_detail` / `_detail_is_open` / `_close_detail` |
| 正文复制（行内代码 / 文件名） | `_rich` / `_copy_click` / `_render_files` / `_file_candidates` |
| 详解里的正文 + 代码块（顶部固定复制栏） | `_split_detail` / `_render_detail_blocks` |
| AI 回答里的代码复制 | `_ai_append` / `_ai_copy` |
| 开场悬念 / 进度幕 / 详解弹窗 | `render_step`（pitch/stage）/ `_show_detail` / `_render_prose` |
| 窗口高度自适应 | `_content_height` / `_fit_window` / `_refit` |
| 折叠 / 小条上的下一步 | `_collapse` / `_expand` / `_update_pill` / `_pill_next` |
| 全局快捷键 ⌃⌥⌘H | `toggle_collapse` / `_on_hotkey_signal` / `core/hotkey.py` |
| 桌宠（眨眼 / 飘动 / 点击折叠） | `core/pet.py` / `_pet_cheer` / `pet_head` / `pet_pill` |
| 步骤配图 / 动图 | `_show_media` / `_render_media` / `_media_shift` / `_open_media` |
| 图标按钮标位置 | `mark_position` / `_show_marker` / `_apply_marked` / `_persist_point` |
| 定位 | `locate_now` / `_work` / `_apply` |
| 截图区显隐 | `_hide_preview` / `_show_preview` |
| 学习进度 / 百分比 | `core/progress.py` / `show_player` / `_remember` / `_on_close` / `_course_percent` |
| 给 AI 的上下文 | `build_context_markdown` / `show_context`（⌘B） |
| 命令输出「应该看到」 | `_render_extra` / `output_text` / `_refit` |
| 读屏 | `show_reader` / `_show_read_window` |
| AI 面板 | `open_ai` / `_ai_send` / `_ai_worker` / `_ai_append` |
| 帮助 | `show_help`（顺便列出坏文件） |

---

## 5. 课程文件（作者视角）

完整字段表在 [`docs/课程格式.md`](docs/课程格式.md)，机器 schema 在
[`docs/course.schema.json`](docs/course.schema.json)。这里只记和代码相关的约束：

- `format_version` 当前是 **2**，缺省按 1 处理；比 2 大会拒绝加载（`library.CourseError`）；
- 未知字段**忽略**（向前兼容），所以加字段不会炸老版本；
- `find` 是 OCR 锚点，不是说明文字；中文课程必须中英各写一份；
- `point` 是 0~1 比例，不是像素；
- `output` 可选，命令执行后应该看到的输出，显示在「应该看到」区域；
- `pitch`（开场悬念）、`stage`（第几幕）、`detail`（长文详解）、`celebrate`（里程碑鼓励）
  是教学法字段，写课规范见 `docs/agent/教学法.md`；
- `bulk`（重复操作步：连续同类操作可一键跳过，练习步/读代码步不能标）+
  `bulk_tip`（一句话说明这几步在做什么，跳过后学员心里有数）；
- `file`（代码/diff 步要改的文件路径：「检验我的修改」靠它定位磁盘文件）+
  diff 的 `code` 必须带上下文行（空格开头），AI 检验靠上下文行定位改动附近；
- 同一模块内 `id` 不能重复；
- `_` 开头的文件跳过（`_workspace.json` 是元数据）。

改格式时**先想清楚老文件怎么办**：新增字段一律可选 + 在解析里给默认值。

---

## 6. 常见开发任务（Recipe）

### A. 给课程加一个字段 `difficulty`

要同步 6 处，缺一处就会出现「文件里写了但界面不显示 / 校验器不认」：

1. `core/library.py`：dataclass 加字段 + `parse_course`/`parse_step` 里解析（给默认值）；
2. `docs/course.schema.json`：`properties` 里加定义；
3. `docs/课程格式.md`：字段表加一行；
4. `docs/模板课程.json`：加示例；
5. `tools/check_courses.py`：`_check_course`/`_check_step` 加类型校验；
6. `app.py`：想在哪显示就改对应渲染函数（比如 `_fill_courses` 的 meta 或 `show_course_info`）。

改完跑：`check_courses.py` + 单测 + `smoke_ui.py`。

### B. 加一个视图（比如「搜索课程」）

1. `_build_search()` 建一个 `self.search` Frame，挂到 `self.body` 下（参考 `_build_courses`）；
2. `_set_body()` 的 `for f in (...)` 列表里加上它；
3. `show_search()` 里设置 header（`title_lbl` / `sub_lbl` / 返回按钮 / AI 按钮）；
4. `go_back()` 里加一层状态；
5. 高度不用管：`_content_height()` 用 `main.winfo_reqheight()` 自动算。

### C. 加一个 AI 能力（比如「用 AI 生成一门课」）

1. `core/ai.py` 加函数，复用 `ask()`（它已经处理 key/重试/错误）；
2. `app.py` 开一个 Toplevel（参考 `open_ai`），输入 → 主线程准备上下文 → 线程请求 → `q.put(("ai_gen", ...))`；
3. `_poll()` 里加分支；
4. **落盘前必须** `library.parse_course()` 校验一遍，再写文件，然后 `reload_library()`；
5. 生成失败要能在界面上看到原因，不要静默。

### D. 加一个系统级小工具（像 OCR）

1. `tools/xxx.m` 写 ObjC，命令行输出 JSON；
2. `core/ocr.py` 的 `ensure_built()` 里加一条编译项（产物放 `bin/`）；
3. 调用方用 `subprocess.run(..., timeout=...)`，失败要能降级（不能卡死主流程）；
4. 跑一次 `python3 -c "from core import ocr; print(ocr.ensure_built())"` 验证从零编译。

### E. 改视觉

常量在 `app.py` 顶部：`PANEL_W / PILL_W / PREVIEW_W / PREVIEW_H`。
改预览尺寸时，`_work()` 里放大截图的区域 `rw, rh = 380, 200` 要按比例跟着改，
否则红框会对偏（映射在 `_show_preview` 里用真实图片尺寸算，但比例不一致会变形）。

---

## 7. 测试与验证

| 命令 | 覆盖什么 | 耗时 |
| --- | --- | --- |
| `python3 -m unittest discover -s tests` | 匹配算法、课程解析、key 查找 | <1s |
| `python3 tools/check_courses.py` | 所有课程文件的结构 | <1s |
| `python3 scripts/smoke_ui.py` | 每个视图、每一步渲染、折叠、AI 面板；不写进度 | 几秒（弹窗） |
| 真机 | 「指给我看」准不准、AI 答得对不对 | 手动 |

改 UI 后至少要跑 smoke；它会把每个模块的每门课每一步都渲染一遍，
窗口高度不在 160~724 之间、正文宽度异常都会报出来。

**没有自动化覆盖的部分**：真实屏幕的 OCR 命中率、TCC 权限、AI 回答质量。
这些只能真机点一遍（`scripts/` 下没有 driver，需要的话照 `smoke_ui.py` 写一个）。

---

## 8. 调试手册

- 桌面 App 启动日志：`/tmp/coach-launch.log`（`launchd` 下没有终端输出）。
- 临时文件：`coach/.cache/`，`shot-N.png` 是整屏、`zoom-N.png` 是目标附近、`ai-shot.png` 是给 AI 的。
- 「指给我看」不准：先点首页「读屏工具」，看 OCR 到底认出了什么字，再改课程的 `find`。
- 窗口不见了：多半是某次截屏后 alpha 没恢复，检查 `_restore_alpha()` 的调用路径。
- 折叠后尺寸不对：`root.minsize()` 会限制，改 `_collapse` 时注意。
- Tk 报 `TclError: bad window path name`：窗口被销毁后还在调，用 `winfo_exists` 包一下（参考 `_ai_alive`）。

---

## 9. 已知坑（都是踩过的）

1. **中文换行**：Tk 的 `wrap="word"` 把整段连续中文当一个「词」，会出现第一行只剩两三个字、后面整段挤下一行。正文和代码块统一用 `wrap="char"`。
2. **文本行高计算**：`Text.count("1.0", "end-1c", "displaylines")` 会少算一行；要用 `"end"`，并且把 `"update"` 作为普通字符串参数传（tkinter 会自动加 `-`，别手写 `"-update"`）。
3. **窗口高度**：不要手算 padding，用 `main.winfo_reqheight()`；widget 没显示时 `winfo_reqheight` 是准的，但 Text 的 displaylines 不准，所以 `render_step` 后要 `after(50, _refit)` 再量一次。
4. **overrideredirect**：折叠时切成无边框会丢标题栏，展开时要切回来并重设 topmost；同时 `geometry` 要跟着改，否则内容被裁。展开后 Canvas 的内层 frame 可能还是宽度 1，窗口看起来是空的，要等点击才画——`_scroll_area` 里绑了 `<Map>` 重新同步宽度，`_expand` 里再 `_redraw_card()` + `_refit_after_expand()`。
5. **pack 顺序**：`footer` / `status` 用 `side="bottom"` 先 pack，再 pack 上面的内容，否则底部会被挤出去。
5.1 **Text 不写 `width` 会请求 80 字符宽**：如果它和一个按钮横向并排，按钮会被挤成 1px（AI 面板的发送键就这么消失过）。并排的 Text 一律写 `width=1`，靠 `expand=True` 撑开。
6. **macOS TCC**：从桌面 `.app` 启动时，权限弹窗挂在 `python3.12` 名下（文稿/桌面/屏幕录制），和从终端启动是两套授权。
7. **`screencapture -R`** 的单位是点，Retina 下出来是 2 倍像素。
8. **全屏 App** 会盖住置顶浮窗（macOS 的窗口层级限制），文档里已说明，不要试图 hack。
9. **多显示器**只截主屏（`region=(0,0,sw,sh)`），副屏上的窗口认不到。
10. **`tkpopup` 菜单**：点击外部不会自动收起，要用 `tk_popup` 并在 `finally` 里 `grab_release`。
10.1 **销毁前取消 after**：`destroy()` 前先把 `after info` 里的任务全 cancel 掉（见 `_on_close`），否则退出时 Tk 会打一串 `invalid command name ..._poll`。
11. **Tk 图片是 1 像素 = 1 点**：Retina 上必然被系统放大 2 倍，缩略图会有点糊。所以媒体区只当缩略图，点击用 `open` 交给系统预览看原图；不要试图在 Tk 里做高清渲染。
12. **GIF 不要自己播**：Tk 的 GIF 解码器处理不了「增量帧」（`-index N` 只含变化区域），逐帧播会丢背景和文字。现在只取 `-index 0` 显示首帧 + GIF 角标，点击用 `open` 交给系统预览播。
13. **全局快捷键**有两个坑：① Carbon 的 `RegisterEventHotKey` 必须配 `RunApplicationEventLoop()`，用 `CFRunLoopRun()` 收不到事件（这个坑踩过）；② 只发 SIGUSR1，信号处理里只置 `_hotkey_flag`，Tk 操作放在 `_poll()`；`bin/hotkey` 是常驻子进程，退出前 `terminate()`，它自己也有 5 秒看门狗（陪练没了就退出）。
14. **面板高度 724px 上限**：卡片 + 媒体 + 截图 + 底栏同时出现会超高，所以出截图时要先收起媒体；`smoke_ui.py` 里加了「请求高度 > 窗口高度」的检查来兜底。

---

## 10. 版本与兼容策略

- 课程格式版本 `format_version`，当前 2。
- 新增字段：必须可选、有默认值、schema 里标 `"description"` 说明；
- 删除/改名：先保留解析（兼容旧值），文档标注 deprecated，至少跨一个大版本；
- 读不进来的文件不会被静默吞掉：`library.load_all()` 返回 `problems`，首页「帮助」里逐条显示；
- 不要改目录约定（`workspaces/<模块>/*.json`），用户可能已经有一堆生成好的文件。

---

## 11. 代码风格

- **只用标准库**。引入第三方库要先问（这会毁掉「双击就能跑」）。
- 中文注释、中文界面文案；标识符用英文。
- 关键函数写类型标注；复杂分支写一句「为什么」而不是「做了什么」。
- UI 文案尽量短，一条提示控制在一行到两行。
- 错误信息要能定位：带上「哪个模块/哪门课/第几步/哪个字段」。
- 不要在 UI 线程做网络/大文件 IO。

---

## 12. 现状与路线图

已经有的：大类→模块→课程导航、全局搜索（⌘F）、置顶浮窗、折叠成小条（带「下一步」）、按需显示截图、
教学法字段（pitch 开场 / stage 幕次 / detail 详解弹窗 / celebrate 鼓励）、
离线 OCR 指路、图标按钮手动标位并写回课程、步骤配图 / GIF、读屏工具、
DeepSeek 带图答疑、课程 JSON 格式 + schema + 校验器 + 生成提示词、
学习进度（`.progress.json`，含完成百分比、关窗保存、下次续学）、步骤 `output`「应该看到」区域、
一键生成「给 AI 的上下文」（⌘B，复制到剪贴板）、
课程表（`plan.json` 驱动的「今天学什么」卡片 + 课程表页 + todo 占位一键复制生成指令 +
「心血来潮」临时开课提示词）、
「生成今天这节」（AI 现写本节 3~5 步 → 沙盒实测代码 → 校验 → 落盘；学员 AI 提问自动记进
feedback，下一节生成时带着走）、
「随手记 + 现场提案」（📝/⌘N 记笔记；AI 分析后给出当场补课 + 可选的重构提案——把当前步之后的
内容整体重写，弹窗让学员选「应用改动 / 只补课 / 仅记笔记」，批准才落盘，补完留在原位置）、
「对老师说」自然语言入口（「随便给我上课」→ 问老师按画像/进度推荐；「我想学 X」→ 匹配已有课
或现场生成进「随心学」）、学员画像（`core/profile.py`：喜欢/不喜欢/兴趣/短板，所有生成都参考）、
重复操作跳过（`bulk`/`bulk_tip`：连续重复步骤一键跳过，快速进入下一步）、
AI 排查带课程历史（路线图 + 做过的步骤代码 + 本课提问 + 画像，配截图）、
diff 改文件页 + 「检验我的修改」（目标文件/上下文/增删高亮；改完点按钮，AI 读磁盘文件对照 diff
查漏、指出漏在哪）。

还没做的（欢迎接手）：

- 在 App 里自由输入主题生成任意课程（现在只覆盖课程表 todo 和「对老师说/心血来潮」；生成前的立项四问还没在 App 里做）；
- 步骤完成校验（点完「下一步」自动截图对比，判断有没有做成）；
- 录屏 → OCR → 自动生成课程；
- 多显示器 / Windows 支持；
- 课程内分组（同一模块里按「入门 / UI / 进阶」再分一层）；
- 课程表的时间轴（按日期排每日任务、倒排 2 月面试）。
