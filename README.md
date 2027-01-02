# 陪练 Coach

macOS 上的「浮窗带练」：把软件操作拆成一步一步，浮窗贴在你正在用的软件旁边，
点一下就能在屏幕上指出该点哪里，卡住了还能带着上下文去问 AI。

**这个 README 只讲项目背景、定位和边界。写课规范不在 README——见下面的 skill。**

---

> **给 AI agent：动手前先加载 skill `coach-course-author`**
>
> 写课 / 改课 / 加字段之前，先用 `skill` 工具加载 **`coach-course-author`**。
> 教学法、方法论、编程课流程、「读代码」步、diff 高亮、scaffold 脚手架、字段格式、自查清单
> 全在它里面，读完一份就够；README 不重复这些内容。
>
> 还没装？在仓库根目录跑 `python3 tools/install_skill.py`（软链到 `~/.dsh/skills`）。
> 没有 skill 工具、或不在 DSH 里，就直接读
> [skills/coach-course-author/SKILL.md](skills/coach-course-author/SKILL.md)。

## 一、为什么做这个

看教程学软件时，反复遇到三件事：

1. **来回切窗口**：教程在浏览器，软件全屏在另一边，看一眼忘一半；
2. **找不到按钮**：教程写「点击新建」，可你的界面是中文的、或者按钮只有图标；
3. **不知道自己做到哪、错了为什么**：报错要复制去问 AI，还得先解释「我在学什么、刚才做过什么」。

陪练想解决的问题就三个字：**贴、指、记**。

- **贴**：浮窗置顶在屏幕边上，不挡操作区，能一键折成小条；
- **指**：截屏 + 离线 OCR，在你屏幕上圈出「点这里」，中英文界面都能认；
- **记**：每一步都算数，关掉再开接着学，还会告诉你完成到百分之多少。

卡住时，它把「在学什么、做到第几步、执行过哪些命令」压成一段背景，复制给任何大模型——
不用你现编。

---

## 二、它是什么 / 不是什么

| 是 | 不是 |
| --- | --- |
| macOS 桌面浮窗，贴边置顶，跟着你操作 | 不是视频课 / 文档站 / 网页版课程平台 |
| 课程 = `workspaces/` 下的 JSON 文件，加课不用改代码 | 不是自动点击器（不替你操作，只指路） |
| 离线 OCR 找屏幕上的文字，贴纸标位置 | 不是通用 AI 助手（AI 只回答当前课程的问题） |
| 可选接 DeepSeek 答疑，带截图和步骤上下文 | 不是课程生成器（生成在外部做，再把 JSON 放进来） |
| 本地记进度（`.progress.json`），关窗保存 | 跨平台？没有，只做 macOS；只认主屏 |

**内容定位**：一门课 = 一个能做完的小作品 + 尽可能完整的真实工作流。步数不设上限，
以干货为准（真实项目几十步很正常），但每一步都必须有实质内容，不做功能大全式的流水账。
不做功能大全，不做「点一下这里、点一下那里」的流水账。

---

## 三、给 AI agent 的硬规则（防止跑偏）

1. **先加载 skill** `coach-course-author`，按里面的流程和检查清单做；README 不承担写课规范。
2. **课程是数据**：内容只放 `workspaces/<模块>/*.json`，不许在 `app.py` 里 `if course.id == ...` 特判。
3. **改格式要向前兼容**：新字段必须可选、有默认值；同步改 `library.py`、schema、格式文档、校验器、模板
   （清单见 [AGENTS.md](AGENTS.md) 的 Recipe A）。
4. **只动该动的文件**：用户可能有多个课程仓库（软链进 `workspaces/`），改一门课不要顺手重写整个模块。
5. **写完必须验证**：`python3 tools/check_courses.py` 0 error + 真机点一遍；
   编程课的代码还要自己编译/运行过（`verification.md`）。

开发这个程序（不是写课）时，先读 [AGENTS.md](AGENTS.md)：架构、五条硬约束、Tk 的坑都在那里。

### 用户说「我想学 X」时，按这个来

看到「看一下 readme，我想学 Office / Unity / Excel…」这类话，就当作**要生成一套实操课**：

1. 加载 `coach-course-author`，按里面的阶段走；
2. **阶段 0~4 先停下来**：问 4 个问题（水平、界面语言、时间、要不要多方案）→ 调研 → 案例对标
   → 知识点地图 → 课程地图，把课程地图给用户挑；
3. 用户点头后**一门一门**写：大纲 → 文案 → JSON；不要一口气生成整套；
4. 落到 `workspaces/学习X/`（软链到独立仓库也行），`_workspace.json` 必须写 `category`；
5. 写完 `python3 tools/check_courses.py` 0 error，再让用户真机试第一步；
6. 编程类（Office 里的 VBA、IDEA、Spring）按 skill 的「写 → 读 → 跑」，每段代码自己跑过。

**不要**：一上来贴 10 门课的 JSON；不要改 `app.py` 硬编码课程；不要只给大纲不落盘；
不要把 README 当写课规范（规范在 skill 里）。

**课程表由 `plan.json` 驱动**：首页「今天学什么」和「课程表」页都读它。生成某阶段缺的课时，
按上面的单课流程写，课程放进对应 `workspaces/` 模块；`plan.json` 里那条 `{"todo": ...}` 带上
`into`（模块目录）和 `course`（课程 id）后，一旦课程文件存在就会自动变成可点击的课程。

陪练里还内置了「生成今天这节」按钮（`tools/gen_section.py`）：它把 skill 的规则压缩成提示词，
调 DeepSeek 现写本节 → 沙盒实测代码 → 校验结构 → 落盘。**教学法、字段格式的唯一权威来源
仍是 skill**，改 skill 规则时要同步更新该工具的 `SYSTEM_PROMPT`。

Office 这种套装软件，可以按子应用拆模块：`学习Word` / `学习Excel` / `学习PowerPoint`，
每个模块 5~8 门课，都用真实文档（简历、报价单、周报）当案例，而不是念菜单。

---

## 四、跑起来

**最省事**：双击桌面上的 **陪练** App（红底白字「陪」）。

其他方式：

```bash
cd coach
python3 app.py
# 或者双击目录里的 启动陪练.command
```

第一次运行会用系统自带 `clang` 编译几个小工具（`bin/ocr`、`bin/front`、`bin/hotkey`），约 3 秒。

**第一次启动会弹权限**（各点一次「允许」）：

- 「python3.12」访问「文稿」——课程在 `Documents` 里，必须允许；
- 「python3.12」访问「桌面」——为了读桌面的 `deepseek code` 里的 key；
- 点「指给我看」时还要 **屏幕录制**：系统设置 › 隐私与安全性 › 屏幕录制 → 勾上。

嫌权限烦就用 `启动陪练.command` 启动（走终端，终端一般已有权限）。

---

## 五、怎么用

| 操作 | 说明 |
| --- | --- |
| 导航 | 首页按大类分组 → 模块 → 课程，左上角 `‹` 逐级返回 |
| **对老师说** | 首页顶部输入条：说「随便给我上课」→ 老师按你的进度/画像推荐并带你开始；说「我想学 XXX」→ 先匹配已有课程，没有就现场生成（放进「随心学」，不打断主线大纲）；重复操作步骤会问「要不要跳过，快速进入下一步」 |
| **课程表** | 首页顶部的「今天学什么」卡片：按 `plan.json` 给你排好 9 个阶段（面向 10 年经验、冲刺架构岗/AI 岗：MQ/Redis/ES/binlog/Docker/大数据/AI Agent），点一下直接进下一门课；没写完的主题显示「复制指令」，粘给 DSH 就能生成那门课 |
| **心血来潮** | 首页底部的入口：突然想学什么，点它复制一段提示词，粘给 DSH 临时开课 |
| **随手记** `⌘N` | 标题栏 📝：随时记想学的东西/卡点。在课程里记一笔，AI 先**分析提案**：当场补课 +（如需要）建议把当前步之后的内容整体重写——弹窗问你要不要改（应用改动 / 只补课 / 仅记笔记），你批准才动课程；笔记也会进总笔记，影响之后生成的所有课 |
| **生成今天这节** | 课程表里还没写的课：首页卡片点一下，DeepSeek 现写本节（3~5 步），代码自动在沙盒里编译运行、真实输出写进课程，约 1~3 分钟后点「开始学习」；你的 AI 提问会自动记进 feedback，下一节生成时带着走 |
| 桌宠 | 标题栏和折叠条上的蓝色小鲸鱼：会眨眼、上下飘；点它折叠/展开，完成里程碑会蹦一下 |
| **指给我看** `⌘G` | 截屏 → OCR → 屏幕上贴「点这里」，浮窗里放大画红框 |
| **折叠** `—` / `⌃⌥⌘H` | 折成小条（带「下一步」，不展开也能往下走）；快捷键全局可用 |
| **搜索** `⌘F` / 🔍 | 按课程名、模块名、标签搜，回车打开第一条 |
| **问 AI** `⌘K` / `AI` | 自动带上当前步骤 + 截图，可连续追问 |
| **上下文** `⌘B` | 把「在学什么、做到哪、执行过什么」压成 Markdown 复制，粘给任何大模型 |
| **详解** | 点「详解 ▸」展开长文，再点一次收起；代码复制固定在窗口顶部 |
| **读写代码** | 正文里的文件名/路径点一下复制；`diff` 步骤是**改文件专属页**：目标文件、＋新增（绿）/－删除（红）/上下文，点「复制新增」只复制要加的行；改完点「🤖 检验我的修改」，AI 读你磁盘上的文件对照 diff 查漏、指出漏在哪 |
| **进度** | 每步自动记，重开接着学；列表显示完成百分比；走完出现「返回列表 / 下一课」 |
| **读屏工具** | 首页底部，列出当前屏幕认出的字，写 `find` 时照着抄 |

其它细节（图标按钮标位、步骤配图/GIF、`output`「应该看到」）在
[docs/课程格式.md](docs/课程格式.md)。

---

## 六、加课

一个模块 = `workspaces/` 下的一个文件夹；一门课 = 里面一个 `.json`；`_` 开头的文件是元数据。
加完课点首页「重新扫描」，不用重启。

```bash
python3 tools/new_workspace.py 学习Figma --emoji 🎨 --category "设计"
python3 tools/check_courses.py          # 校验全部课程
python3 tools/check_courses.py 某目录    # 校验刚生成的一批
```

- 新建模块**必须写 `category`**（首页按大类分组，没写会落进「未分类」），
  大类本身在 `workspaces/_categories.json` 登记；
- 字段表、`find`、配图、diff、scaffold、编程课怎么写：全部在
  [skills/coach-course-author/SKILL.md](skills/coach-course-author/SKILL.md)；
- 机器可读：[course.schema.json](docs/course.schema.json)、
  [workspace.schema.json](docs/workspace.schema.json)、
  [模板课程.json](docs/模板课程.json)、[课程生成提示词](docs/课程生成提示词.md)；
- 格式版本 `format_version: 2`，程序忽略不认识的字段，比程序新会拒绝加载。

---

## 七、AI 答疑怎么配

按顺序找 key，找到就用：

1. 环境变量 `DEEPSEEK_API_KEY`
2. `coach/config.json` 的 `{"api_key": "sk-..."}`（还可写 `"model"`、`"base_url"`）
3. 桌面 `deepseek code` 文件里 `sk-` 开头的那一行

默认 `deepseek-flash`（支持看图）。key 只本地读取，不写日志、不提交。

---

## 八、原理与已知限制

1. `screencapture` 截主屏（Retina 下 2 倍像素）；
2. `bin/ocr` 用 Apple Vision 识别文字，拿归一化坐标；
3. 用课程里的 `find` 做模糊匹配（忽略大小写/空格/装饰符号）；
4. 换算屏幕坐标：贴纸贴到目标旁边，浮窗里放大圈出来。

限制：

- 只认**看得见的文字**，纯图标按钮认不出（退回文字提示，或去问 AI）；
- 同名文字可能认错，放大图就是给你核对的；
- 全屏 App 会盖住浮窗，先 `⌃⌘F` 退出全屏；
- 只截主屏，多显示器副屏认不到；
- AI 看到的是**截图**，不是实时画面，每次问之前重新截。

---

## 九、目录

```
coach/
├── app.py                   # 浮窗：首页 / 课程列表 / 播放 / 折叠 / AI
├── core/                    # library / capture / ocr / locator / pointer / ai / progress / hotkey
├── tools/                   # ocr.m / front.m / hotkey.m、校验器、建模块、装 skill
├── workspaces/              # 课程内容（JSON）
├── docs/                    # 课程格式、schema、生成提示词、模板、agent 阶段文档
├── skills/coach-course-author/  # 写课 skill（SKILL.md + references）
├── scripts/smoke_ui.py      # UI 冒烟
├── tests/                   # 单元测试
└── AGENTS.md                # 改程序的开发指南
```

---

## 十、常见问题

**Q：课程文件放进去了但列表里没有？**
点首页「重新扫描」；还不行看「帮助」，或跑 `python3 tools/check_courses.py`。

**Q：点「指给我看」屏幕闪一下？**
故意让浮窗先隐身再截屏，不然会把自己截进去。

**Q：AI 说看不到我的软件？**
截图里没有那个窗口，把软件切到最前面再问。

**Q：挪动了项目文件夹，桌面图标点不开？**
改 `陪练.app/Contents/MacOS/launcher` 里第一行的 `COACH="..."` 路径。

**Q：能不能直接帮我点？**
没做。自己点才会形成肌肉记忆；自动点击还要辅助功能权限，风险更大。

---

## 十一、在别的 Mac 上跑 / 发布到 GitHub

### 环境

- macOS 12+；
- **Xcode Command Line Tools**（提供 `clang`，用来编译 `bin/ocr`、`bin/front`、`bin/hotkey`）：
  `xcode-select --install`；
- 一个带 tkinter 的 `python3`，先确认：`python3 -c "import tkinter"`。
  系统自带的不行就 `brew install python-tk`，或用 conda 装 `tk`。

### 跑起来

```bash
git clone <你的仓库地址> coach
cd coach
python3 app.py
# 或者双击 启动陪练.command
```

- `bin/` 没提交（架构相关），**首次运行会自动用 clang 编译**，约 3 秒；
- 第一次会弹「文稿 / 桌面 / 屏幕录制」权限，允许即可；
- 进度 `.progress.json`、`config.json` 都在本地生成，**不进仓库**。

### 仓库里没有的东西

- **桌面 `陪练.app`**：那是本机的壳（里面写死了路径），不在仓库里。
  用 `启动陪练.command` 或 `python3 app.py` 启动即可；想做个桌面图标，可以用 Automator 包一层。
- **外部课程仓库**：`workspaces/学习Unity3D` 这类是软链（指向各自独立的课程仓库），已被 `.gitignore` 排除。
  在别的机器上克隆对应仓库后，自己软链进来：

```bash
ln -s ../../unity3d-coach/courses workspaces/学习Unity3D
```

### 发布

仓库已经 `git init` 并配好 `.gitignore`（进度、缓存、`bin/`、`config.json`、外部软链都不会被提交）：

```bash
git add -A
git commit -m "陪练 Coach：macOS 浮窗带练"
git branch -M main
git remote add origin git@github.com:<你>/coach.git
git push -u origin main
```

开源前想加许可证，往仓库根目录放一个 `LICENSE`（MIT / Apache-2.0 都常见）。

## 十二、还能加什么

- 用 AI 直接生成一门课并落盘（现在要在别处生成再拷进来）
- 步骤做完自动校验（对比前后截图）
- 录一遍操作自动生成课程
- Windows 版
