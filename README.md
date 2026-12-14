# Gemini 生图小项目

> 多供应商（Google Gemini / OpenAI / 硅基流动 / 智谱 / 火山引擎方舟 · 豆包 Seedream）本地生图控制台 + 命令行工具。
> 只依赖 Python 标准库（Python 3.8+，3.13 实测），无需 `pip install` 任何第三方包。

## 下载与安装（Windows）

1. 在本仓库的 Releases 页面下载最新安装包 `gemini-image-gen-v1.0.0.zip`（安装包内已包含本 README）；
2. 解压到任意目录；
3. 双击 `install.bat`：自动安装到 `%USERPROFILE%\gemini-image-gen`，并创建桌面 / 开始菜单的「Gemini 生图控制台」快捷方式；
4. 双击快捷方式（或安装目录下的 `start-panel.bat`）启动控制台：左侧选供应商 → 粘贴 API Key 点「保存密钥」→ 选模型 / 比例 / 提示词 → 出图。

不想"安装"也可以直接用：解压后双击 `start-panel.bat`，就在解压目录里启动控制台（需要已安装 Python 3.8+ 并加入 PATH）。

```powershell
# 安装脚本（PowerShell）支持参数
.\install.ps1                        # 默认装到 %USERPROFILE%\gemini-image-gen
.\install.ps1 -Dest D:\tools\gi      # 指定安装目录
.\install.ps1 -NoDesktopShortcut     # 不建桌面快捷方式
.\install.ps1 -NoStartMenuShortcut   # 不建开始菜单快捷方式
```

重复运行 `install.bat` 即可升级：程序文件会被更新，已有的 `.env`、`config.json`、出图记录都不会被覆盖。

### 手动配置 API Key

也可以不经网页，直接复制 `.env.example` 为 `.env` 填写：

```
GEMINI_API_KEY=...
OPENAI_API_KEY=...
SILICONFLOW_API_KEY=...
ZHIPU_API_KEY=...
ARK_API_KEY=...
```

用哪家填哪家即可；`.env` 已被 `.gitignore` 忽略，不会被提交。

---

## 功能说明

用 Gemini API（Generative Language API）生成图片，只依赖 Python 标准库，无需安装任何第三方包。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `panel.py` | **生图控制台**（本地网页）：切换供应商/模型、保存密钥、出图、随机 COS 抓拍 |
| `panel.html` | 控制台前端页面（由 `panel.py` 提供） |
| `providers.py` | 多供应商适配层：`gemini` 原生协议 + `images`（OpenAI 兼容）协议 + `ark`（火山引擎方舟）协议 |
| `providers.json` | 供应商与模型清单（接口地址、密钥变量名、模型、比例映射），可自行增删 |
| `config.json` | 控制台当前选中的供应商 / 模型 / 比例 / 数量 |
| `generate_image.py` | 主脚本：调用生图模型并保存图片 |
| `random_cosplay.py` | 随机 COS 抓拍：五池抽样、9:16、自动记录历史 |
| `character_search.py` | 角色官方服饰检索：角色池 → 本地缓存 → Gemini + `google_search` 联网 |
| `character_cache.json` | 池外角色的官方服饰缓存（角色名 → 描述 / 检索词 / 来源站点 / 时间） |
| `gallery.py` | 扫描 `output/` 下所有图片，连同提示词汇总成一个 `gallery.html` |
| `prompt_index.json` | 每张图的提示词记录（文件名 → 提示词 / 模型 / 比例），出图时自动写入 |
| `probe_models.py` | 探测当前 API Key 可用的生图模型 |
| `.env.example` | `.env` 模板（安装后首次启动会自动生成空 `.env`） |
| `install.ps1` / `install.bat` | Windows 安装脚本：复制程序、建快捷方式，保留已有密钥与数据 |
| `start-panel.bat` | 双击启动控制台 |
| `.env` | 保存各家 API Key（`GEMINI_API_KEY`、`OPENAI_API_KEY`、`SILICONFLOW_API_KEY`、`ZHIPU_API_KEY`、`ARK_API_KEY` 等），不要提交到仓库 |
| `output/` | 生成的图片 + 汇总页 `gallery.html` |
| `last_output.txt` | 最近一次生成的文件路径 |

## 生图控制台（多供应商切换）

一个本地网页，把「选供应商 → 选模型 → 填提示词 → 出图 → 看汇总页」串起来，仍然零第三方依赖：

```powershell
cd "$env:USERPROFILE\gemini-image-gen"
python panel.py            # 启动并自动打开 http://127.0.0.1:8765
python panel.py --no-open  # 只启动服务
python panel.py --port 9000
```

> ⚠️ 必须通过 `python panel.py` 启动后用终端打印的地址（默认 `http://127.0.0.1:8765/`）访问。
> 直接双击 `panel.html` 是 `file://` 打开，`/api/*` 接口请求不到，页面会一直停在「加载中」。

界面能力：

- **左侧供应商列表**：Google Gemini / OpenAI / 硅基流动 / 智谱 / 火山引擎 方舟 Ark，点一下就切；<kbd>绿色圆点</kbd> 表示该家密钥已配置。
- **模型下拉框**：每个供应商的模型写在 `providers.json` 的 `models` 里，切换后自动记住（存进 `config.json`）。
- **密钥管理**：粘贴 Key 点「保存密钥」，只写进本机 `.env` 对应的变量名，页面只显示 `sk-abc…1234` 这样的掩码，明文不会发给浏览器。
- **测试连接**：调用各家 `GET /models` 验证密钥，并列出可用的生图模型。
- **提示词出图**：选宽高比、数量（1–4），点「生成图片」；可选负面提示词（点「填入默认负面词」套用内置 18 项）；每张图保存后自动写 `prompt_index.json` 并重建 `gallery.html`。
- **随机 COS 抓拍**：直接复用 `random_cosplay.py` 的五池抽样与模板，可加附加提示词、可指定任意角色（不局限于角色池）；池外角色默认联网检索官方服饰（可预览、可手动修正、可关闭），勾「只抽签不出图」可先看组合。
- **最近图片 / 汇总页链接**：页面底部展示最新 12 张，右上角直接打开 `gallery.html`。

新增供应商只需编辑 `providers.json`，不用改代码：

```json
{
  "id": "myvendor",
  "name": "我的供应商",
  "protocol": "images",
  "base_url": "https://example.com/v1",
  "key_env": "MYVENDOR_API_KEY",
  "aspect_sizes": {"1:1": "1024x1024", "9:16": "1024x1536"},
  "models": [
    {"id": "my-model-1", "label": "显示名", "note": "备注", "sizes": {"9:16": "768x1344"}}
  ]
}
```

- `protocol`：
  - `gemini` —— Google 原生 `v1beta/models/{model}:generateContent`，宽高比走 `imageConfig`；
  - `images` —— OpenAI 兼容的 `POST /images/generations`，请求体 `{model, prompt, size}`，同时支持返回 `b64_json` 或 `url`（硅基流动、智谱都走这个）；
  - `ark` —— 火山引擎方舟 `POST /api/v3/images/generations`（豆包 Seedream），Bearer 鉴权，默认注入 `watermark: false` 与 `response_format: "b64_json"`（可在 `body_extra` 里覆盖），`base_url` 留空时默认 `https://ark.cn-beijing.volces.com/api/v3`。
- `aspect_sizes` 是供应商级默认的「宽高比 → size」，模型的 `sizes` 可覆盖；`body_extra` 可追加任意请求字段（如 DALL·E 3 的 `response_format`，或方舟模型想打开水印写 `{"watermark": true}`）。

### 火山引擎方舟 Ark（豆包 Seedream）

1. 去方舟控制台「API Key 管理」创建长效 API Key，在面板里选中「火山引擎 方舟 Ark」粘贴保存（写入 `.env` 的 `ARK_API_KEY`），或手动加到 `.env`：`ARK_API_KEY=...`；
2. 去方舟控制台「开通管理」把要用的模型开通（例如 `doubao-seedream-5-5-261028`），没开通会报 `ModelNotOpen`，面板会提示去开通；
3. 点「测试连接」会调用官方 `GET /api/v3/models` 验证 Key；出图走 `POST /api/v3/images/generations`，响应取 `data[].b64_json`（也可把 `response_format` 改成 `url`，此时下载 `data[].url`，链接 24 小时过期）；
4. 内置模型：`doubao-seedream-5-5-261028`、`doubao-seedream-5-0-pro-260628`、`doubao-seedream-5-0-flash-260915`、`doubao-seedream-4-0-260415`；宽高比按 2K 档像素值传 `size`：1:1 `2048x2048`、9:16 `1584x2816`、16:9 `2816x1584`、3:4 `1776x2368`、4:3 `2368x1776`（均在官方总像素与宽高比范围内）；
5. 常见报错会自动补中文提示：`ModelNotOpen`（未开通）、`InvalidEndpointOrModel`（模型 ID 不对）、`AuthenticationError`（Key 无效）、`AccountOverdue`（欠费）、`RateLimitExceeded`（限流）、`SensitiveContent`（内容审核）。

安全边界：服务只监听 `127.0.0.1`，POST 会校验 `Origin` 必须是本机页面（防别的网站偷偷调你的 Key），静态文件限定在 `output/` 目录内。


## 快速开始

1. 确认 `.env` 中有 `GEMINI_API_KEY=...`
2. 运行：

```powershell
cd "$env:USERPROFILE\gemini-image-gen"
python generate_image.py "一只戴着宇航头盔的橘猫，坐在月球表面，写实摄影风格"
```

生成结果保存到 `output/image-时间戳.jpg`，并打印文件路径。

## 常用参数

> 示例里的 `reference.jpg`、`poster_prompt.txt` 换成你自己的参考图和提示词文件即可。

```powershell
# 指定宽高比
python generate_image.py --aspect 16:9 "赛博朋克城市夜景，霓虹灯，雨夜"

# 指定模型（质量优先）
python generate_image.py --model gemini-3-pro-image "产品级香水广告图，极简背景"

# 指定输出路径
python generate_image.py --out output/cat.png "一只穿西装的猫"

# 参考图生图（保留人物五官）
python generate_image.py --image reference.jpg --aspect 2:3 "海报描述……"

# 长提示词写入文件后读取
python generate_image.py --image reference.jpg --aspect 2:3 --prompt-file poster_prompt.txt --model gemini-3.1-flash-image
```

## 随机 COS 抓拍（9:16）

`random_cosplay.py` 内置【角色池 / 场景池 / 事件池 / 构图池 / 表情池】，每张图独立随机抽取，
并用 `cosplay_history.json` 记录历史，保证组合不重复、尽量避免连续同角色同场景。

```powershell
# 生成 1 张
python random_cosplay.py

# 连续生成 5 张（每张独立随机）
python random_cosplay.py --count 5

# 只看抽签结果，不调用 API
python random_cosplay.py --count 3 --dry-run

# 固定随机种子（可复现某次抽签）
python random_cosplay.py --seed 42

# 指定角色（不受角色池限制）
python random_cosplay.py --character 甘雨

# 指定角色 + 附加提示词
python random_cosplay.py --character "甘雨（原神）" --extra "雨夜街头"

# 关闭官方服饰联网检索（池外角色退回通用服饰句）
python random_cosplay.py --character 甘雨 --no-search

# 忽略 character_cache.json，重新联网检索官方服饰
python random_cosplay.py --character 甘雨 --refresh-character
```

输出保存为 `output/cosplay-时间戳.jpg`，抽签明细写入 `cosplay_history.json`。
画质要求写在脚本的 `TEMPLATE` 里（iPhone 抓拍、城市自然光、轻微动态模糊），改提示词直接改 `TEMPLATE` 即可。

**指定角色与官方服饰**：面板「随机 COS 抓拍」卡片里的「指定角色」输入框（或 CLI `--character 甘雨`）可以跳出默认角色池，
直接 COS 任意角色；场景 / 事件 / 构图 / 表情仍然随机，`FACE_PREMISE`、`BODY_PREMISE` 与负面词照旧生效，
历史记录里也按你填的名字保存。角色行不再只是一句 `(the exact character from their original work)`，而是整段官方造型描述：

1. **角色池内**（10 个角色）：直接使用 `CHARACTERS` 里校准好的英文描述（发型发饰、剪裁分层、主副配色位置、纹样滚边、
   手套袜靴、标志性配饰），按官方默认常服写，**不联网**；
2. **池外角色**：默认调用 `character_search.py`，用 Gemini 文本模型 + `google_search` 工具检索该角色的官方默认服饰，
   压成一段 ≤120 词的英文视觉描述注入提示词；整批图只查一次，结果写入 `character_cache.json`，同一角色下次直接命中缓存；
3. **检索失败也不阻塞出图**：没网 / 没 key / 模型报错时 `desc` 为空，退回通用服饰句，并在面板与命令行打印 `warning`。

面板上另有「查询服饰」「重新查询（忽略缓存）」两个按钮：可以先预览检索结果、手动修正描述再出图（预览框里的内容会原样作为角色行）；
`☑ 联网检索角色官方服饰` 默认勾选，取消后池外角色直接走通用句。CLI 用 `--no-search` 关闭联网、`--refresh-character` 忽略缓存重查。
检索来源（角色池 / 本地缓存 / 联网检索 / 兜底）、实际使用的检索模型与参考站点都会显示在面板和命令行里，
历史记录同时保存 `char_source` 与 `char_desc`。

**官方服饰约束**：`TEMPLATE` 里的 `Costume (outranks styling and pose)` 段（常量 `COSTUME_PREMISE`）要求严格还原原作官方默认服装——
服装类型、剪裁与分层、领口袖型、主副配色位置、纹样刺绣滚边、发饰、手套、袜裤、鞋靴、标志性配饰全部一致，
只允许把二次元设计翻译成真实面料 / 缝线 / 金属件 / 假发质感，不允许改色、简化、合并、缺件或换成日常便服。
`NEGATIVE_PROMPT` 之外另有 `COSTUME_NEGATIVE`，用同一句 `Avoid / strictly exclude:` 追加
`generic or improvised costume / altered colour scheme / missing signature accessories` 等服饰偏差项。

**每张随机 COS 图都带固定的人物前提**：`FACE_PREMISE`（五官精致、化妆得体、皮肤光滑无瑕疵）
和 `BODY_PREMISE`（23 岁东亚美女、匀称柔和的沙漏比例：E 杯自然重量感、腰肢纤细、臀腿顺滑饱满），
分别写在 `TEMPLATE` 的 `Face` / `Figure` 两行里，CLI 和面板（`panel.py`）共用同一个 `build_prompt()`，
所以两条通道出的图都生效。同一段还固定声明：曲线只通过服装呈现、始终保持着装，任何性化只停留在
角色穿着层面，不涉及或夸张五官。要调整措辞只改 `FACE_PREMISE` / `BODY_PREMISE` 一处即可。

**每张随机 COS 图默认带 18 项负面提示词**：`random_cosplay.py` 的 `NEGATIVE_PROMPT` 常量覆盖
文字 / 字体排印 / 标志 / 水印、过度 HDR / CG 感 / 插画风、塑料皮肤 / 过度磨皮 / 不自然油光、
均匀反射光 / 人工面部照明、过度锐化 / 不自然饱和度 / 过度镜头光晕、错误人体结构 / 畸形手指 / 服装变形。
Gemini、OpenAI 兼容协议与火山方舟协议都没有独立的 `negative_prompt` 字段，所以 `TEMPLATE` 末尾统一以
`Avoid / strictly exclude: …` 的自然语言排除句追加（`NEGATIVE_LINE`），一次修改对 CLI 和面板同时生效。

面板「提示词出图」卡片另有可选的负面提示词输入框：**默认留空**（出海报、插画等需要文字或二次元风格的场景不会被误伤），
点「填入默认负面词」可套用同一份 18 项清单；填写后 `panel.py` 用 `compose_prompt()` 以同样的
`Avoid / strictly exclude:` 句式拼到提示词末尾，并原样写进 `prompt_index.json` / `gallery.html`。


## 图片汇总页（gallery.html）

`gallery.py` 会扫描 `output/` 目录里**所有**图片（`cosplay-*`、`poster-*`、`image-*` 都算，之后新生成、手动拷进来的也算），
按文件内容哈希去重（同一张图存了多个名字只显示一次），按修改时间倒序，
统一写进一个 `output/gallery.html`：标签区分「COS 抓拍 / 海报 / 生成图」，COS 图还会带上抽签组合说明。

每张卡片下面都有可展开的「提示词」：点开能看这张图当时用的完整提示词，带模型 / 宽高比标签，
右上角「复制」按钮可一键复制。提示词来源有两处——

- `prompt_index.json`：`generate_image.py` / `random_cosplay.py` 每保存一张图就自动写入（文件名 → 提示词、模型、比例、时间）；
- `cosplay_history.json`：随机 COS 的历史记录里也存了完整提示词。

```powershell
# 手动重建汇总页（扫描含之后新生成的全部图片）
python gallery.py

# 重建并在浏览器打开
python gallery.py --open

# 常驻监控：output 里出现新图就自动重建，页面每 6 秒自动刷新（Ctrl+C 退出）
python gallery.py --watch --open
```

`generate_image.py` 和 `random_cosplay.py` 每保存一张图都会自动重建汇总页，
所以你只管出图，最后双击 `output\gallery.html` 就能看到全部结果；
批量跑图时也可以另开一个窗口跑 `python gallery.py --watch`，页面会自己刷新。

> 本功能上线前生成的旧图会显示「还没有记录提示词」；想补录可以直接编辑 `prompt_index.json`，或在 `cosplay_history.json` 对应记录里加 `"prompt"` 字段，再跑一次 `python gallery.py`。

## 可用模型（当前 Key 实测）

- `gemini-3.1-flash-image`：默认首选，速度快
- `gemini-3-pro-image`：质量最高，适合精细画面
- `gemini-3.1-flash-lite-image`：轻量低成本
- `gemini-2.5-flash-image`：上一代，兜底用
- `gemini-3.1-flash-image-preview` / `gemini-3-pro-image-preview`：预览版

也可以在 `.env` 里设置 `GEMINI_IMAGE_MODEL=gemini-3-pro-image` 固定默认模型。

## 宽高比

`--aspect` 支持常见比例：`1:1`、`2:3`、`3:2`、`3:4`、`4:3`、`4:5`、`5:4`、`9:16`、`16:9`、`21:9`（以 API 实际支持为准）。

脚本会依次尝试「带 imageConfig → 不带配置 → 带 responseModalities」三种请求体，兼容不同模型版本。

## 注意事项

- 不要把 `.env` 提交到公开仓库（`.gitignore` 已忽略）；Key 只保存在本机 `.env`，如怀疑泄露请到对应控制台重新生成。
- 生图会产生 API 费用并有速率限制；遇到 `429` 请稍后重试。
- 如果提示 `finishReason=SAFETY` 或没有返回图片，说明提示词触发了安全策略，换个描述再试。
- 想让日志中文不乱码，运行前可设置：`$env:PYTHONIOENCODING='utf-8'`。
