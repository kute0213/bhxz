# 滨海小镇 · Minecraft 服务器社区网站

基于 **Flask + Waitress** 的 Minecraft 服务器社区门户，采用白色磨砂玻璃（White Frosted Glass）设计风格。提供用户系统、游戏账号申请、公共建筑、服务器指南、大喇叭音频、音频直播、假人申请、管理后台、服务器状态监控、全站背景图片与搜索引擎优化等能力。

## 文档索引

| 文档 | 说明 |
| --- | --- |
| 本文档 | 项目总览、快速开始、目录结构、功能、配置、架构 |
| [docs/API.md](docs/API.md) | **API 指南**：逐接口说明方法、鉴权、参数、响应、错误码、限流与实现文件 |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | 开发准则：分层规范、代码规范、易错点、测试、构建发布、文档规范 |
| [docs/mcsm-deploy.md](docs/mcsm-deploy.md) | MCSManager 面板部署指南（Windows / Linux） |
| [docs/SECURITY_REPORT.md](docs/SECURITY_REPORT.md) | 安全风险自评估报告（OWASP 逐项） |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | 更新日志（当前版本） |
| [docs/CHANGELOG_ARCHIVE_2026-11-22.md](docs/CHANGELOG_ARCHIVE_2026-11-22.md) | 历史更新日志归档 |

## 快速开始

### 环境要求

- Python 3.8+
- pip

### 安装与启动

```bash
pip install -r requirements.txt
python scripts/build/build_static.py   # 首次运行：下载图标库与字体到 static/lib
python app.py
```

默认 HTTP 模式，监听 `0.0.0.0:5000`。启动后会在 `uploads/db/site.db` 初始化数据库，并自动创建默认管理员。

### Windows 编码提示

中文 Windows 控制台默认 GBK，直接 `python app.py` 可能出现中文日志乱码或 `UnicodeEncodeError`。请先开启 UTF-8：

```bat
chcp 65001
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
python app.py
```

长期部署（尤其是 MCSM 等面板）请把上述变量写入启动脚本，详见 [docs/mcsm-deploy.md](docs/mcsm-deploy.md)。

### 默认管理员

| 用户名 | 密码 |
| --- | --- |
| `admin` | `admin1324` |

> 首次登录后请立即在「账户设置」修改默认密码。

## 静态资源与发布

### 构建第三方静态资源

```bash
python scripts/build/build_static.py
```

下载并本地化：Lucide Icons、Marked.js、JetBrains Mono、站酷庆科黄油体、站酷快乐体。字体按 `unicode-range` 分片，零外部 CDN 依赖；构建产物已随仓库提交。

### 重新编译 Tailwind

模板或 JS 中新增 / 修改 Tailwind 工具类后必须重新生成 `static/css/tailwind.css`：

```bash
cd scripts/build
npm install            # 仅首次
npx tailwindcss -c tailwind.config.js -i tailwind-source.css \
    -o ../../static/css/tailwind.css --minify
```

编译后同步 bump `static/templates/base.html` 中 `css/tailwind.css` 的 `v=` 版本号，避免缓存旧样式。

### 打包发布 zip

```bash
python scripts/build/package.py
```

输出 `release/bhxz-YYYYMMDD-HHMMSS.zip`（排除数据库、上传、备份、SSL、日志与第三方大文件）。`release/` 与 `*.zip` 已在 `.gitignore` 中。

### 一键更新

```bash
python update.py            # 直接更新（无确认，失败无限重试）
python update.py --quiet    # 不输出任何日志，仅保留退出码
```

纯下载覆盖：并发测速全部 GitHub 镜像，取最快的**合法 ZIP** 镜像下载分支最新归档（不再查询 commit SHA，返回 HTML 错误页的镜像在探测阶段就被剔除），解压覆盖代码并清理 GitHub 上已删除的文件，保留 `db/`、`uploads/`、`backups/`、`.env` 等运行期数据。

不做降级回退：不会因为失败就换其它镜像或回退 `master` 分支；测速或下载任一环节失败就**完全重新执行**整轮流程（重新测速 + 重新下载），默认**无限重试**（每轮退避 2s→15s，`Ctrl+C` 可中止）。若所有镜像速度都是 0 或返回非 ZIP，单轮内还会自动重测 3 次。探测与下载请求都带 `Cache-Control: no-cache`。

镜像源可扩展：`DIRECT_PROVIDERS`（官方直连）、`_PREFIX_PROXIES`（前缀代理）、`_HOST_MIRRORS`（主机替换）三类入口由 `build_mirrors()` 统一展开成模板，新增镜像只需追加一行。

依赖安装优先用 uv：`uv run python update.py` 或普通 venv 都适用，依次尝试 `uv pip install --python <当前解释器>` → `python -m pip` → `ensurepip` 自举，避免精简虚拟环境缺少 pip 时无法安装依赖。更新完成后需手动重启服务使新代码生效。

## 目录结构

```
/workspace
├── app.py / config.py / requirements.txt   # 入口、配置、依赖
├── core/                 # 基础设施层（不含业务逻辑）
│   ├── db/               #   数据库连接与 schema
│   ├── system/           #   应用初始化、日志
│   ├── shared/           #   雪花 ID、IP、验证码、限流、校验、调度器
│   ├── auth.py           #   认证装饰器、密码哈希
│   ├── csrf.py           #   CSRF 防护
│   ├── middleware.py     #   安全标头、攻击扫描、公开文件服务
│   ├── helpers.py        #   render_page / admin_page
│   ├── seo.py            #   结构化数据与 SEO 辅助
│   └── errors.py         #   精简错误页
├── services/             # 业务逻辑层（纯 Python，不依赖 Flask）
│   ├── backup/  buildings/  mail/  game_accounts/  game_server_ban/
│   ├── system_metrics/  music/  live/  rcon/  user/  bot_applications/
│   ├── background_service/  cleanup_service/  content_limits/
│   ├── firewall/         #   防火墙（DuckDB 引擎 + WSGI 门禁 + DDoS + API 限流）
│   ├── security/         #   攻击特征扫描
│   ├── settings_manager/  sitemap_cache/  indexnow/
│   ├── message_hub/      #   消息中心（Bot 消息队列 + 待审核推送）
├── routes/               # HTTP 路由层（Flask Blueprint）
│   ├── main/             #   主站（认证/设置/头像/音频）
│   ├── api/              #   公开 API（统计/验证码/邮箱/Bot 消息通道）
│   ├── admin/            #   管理后台（20+ 子模块，含 message_center/）
│   ├── buildings/ guides/ music/ live/ game_accounts/ bots/
│   ├── backgrounds/ docs/ public/ sitemap/ indexnow/ community/
├── static/               # 前端唯一目录：静态资源 + Jinja2 模板
│   ├── css/ js/ favicons/ lib/
│   └── templates/        #   base.html、页面模板、macros/ 通用宏
├── docs/                 # 项目文档
├── scripts/              # build/ 构建脚本、tests/ 测试、astrbot_plugin_bhxz_bridge/ 机器人插件
├── uploads/              # 运行期上传（guides/ backgrounds/ music/ live/ db/）
├── backups/              # 自动维护备份（默认 ../bhxz_backups，可配置）
└── ssl/                  # HTTPS 证书（可选）
```

## 功能特性

### 界面与交互

- **白色磨砂玻璃主题**：统一 `--glass-bg` / `--glass-blur` 变量与 `.glass-panel` / `.glass-surface`，深色背景下不发灰。
- **加载页**：每次整页加载都会在解析阶段先显示加载页（带站点背景、无进度条），样式内联在 `<head>` 最前、背景与图标用 `preload` 优先获取，不依赖任何外部 CSS / 字体，因此首屏零样式依赖、不会白屏。收起前先确保页面内容已可见且站点背景已就绪，再滑出面板并淡出加载页底色，避免「收起瞬间闪一下」；真实等待 `window.load` 与字体就绪，15 秒兜底。
- **无刷新切页**：所有站内页面链接通过 `soft-nav.js` 拉取并只替换内容、页面样式与页面脚本，导航和全局组件不重建；页面组件（如 `search.js`）每次切页都会重新执行以绑定新 DOM，异常时自动回退原生跳转。全局模块不缓存 `#page-content` / `#page-modals` / `#page-captcha` 内的 DOM（图形验证码弹窗每次调用重新查询并按需绑定），否则切页后会出现「按钮点了没反应」。
- **写操作零整页刷新**：所有增删改都走 JSON 接口，成功后由页面注册的 `window.registerPageRefresh()` 通过列表接口重新拉取并重建 DOM（含空状态、计数与徽章），不存在 `location.reload()` 兜底；写操作后的站内跳转统一调用 `window.softNavigate()`，保持导航与全局组件不重建。公开文件、模组介绍、指南封禁、假人申请等原先「无列表接口就整页刷新」的页面都已补齐 `GET /admin/api/...`、`/api/bots/applications` 列表接口。
- **页面生命周期隔离**：`page-lifecycle.js` 自动跟踪页面脚本创建的定时器、事件监听、Observer、SSE、WebSocket、Worker、麦克风流与 AudioContext，切页时统一释放；旧页面的异步回调与 fetch 响应按代次失效，不再出现操作已移除 DOM 的报错。
- **简洁导航动画**：移除回弹、缩放、发光与位移，仅保留颜色、背景和 160ms 过渡；导航项与下拉面板之间设有透明悬停桥，鼠标斜向划过间隙时下拉不会提前收起。
- **扁平进度条**：统一进度条去掉渐变、发光与扫光，仅保留纯色或同色系单色渐变（服务器状态 CPU / 内存条也按各自色相统一）。
- **管理后台配色统一**：深色卡片 / 输入框背景统一映射为白色磨砂玻璃，状态色使用深色语义色，避免浅色页面上的突兀深色块。
- **下拉框不再被遮挡**：`.custom-select` 展开时挂载到 `body` 并使用 `fixed` 定位，彻底避开卡片、弹窗的 `overflow` 裁剪。
- **自定义悬浮提示**：`title` / `data-tooltip` 统一替换为磨砂气泡，自动翻转与避让视口。
- **自研日历选择器**：`macros/calendar.html` 的 `calendar_field()`，按需引入 CSS/JS，不依赖原生 `date` / `datetime-local`。
- **弹窗滚动锁**：`base.js` 的 `syncModalScrollLock()` 统一锁定背景滚动，阻止滚轮穿透。
- **操作后自动刷新**：统一 `admin-action` 事件 + `window.refreshPageData()`，管理后台与用户操作完成后自动通过 API 重新拉取数据，同步列表、计数、徽章与统计卡片，无需手动刷新页面。
- **全站 SEO / GEO**：`meta robots`、description、canonical、OG / Twitter 卡片、JSON-LD、Bing 验证码、私有页 `noindex` 与 `X-Robots-Tag`。元描述统一控制在 **150–160 字符**（Bing 站长工具口径），标题（含 ` - 滨海小镇` 后缀）控制在 **50–60 字符**，`scripts/tests/test_seo.py` 会对重点页面做长度回归。
- **Sitemap 与 robots.txt**：只收录公开规范 URL，支持 ETag / 304；`Crawl-delay` 兼顾抓取与防火墙。
- **IndexNow 主动推送**：管理后台一键提交公开 URL，定时任务接入统一调度器，根目录提供 `/<key>.txt` 校验。

### 用户与账户

- 注册 / 登录 / 找回密码：群内验证码 + 邮箱验证码 + 图形验证码多重验证。
- 账户设置：修改用户名、密码、邮箱、头像，注销账号；**所有用户均可自行修改密码**。
- 邮箱唯一性约束；登录失败锁定与图形验证码升级。

### 内容与社区

- **公共建筑**：发布（审核）、搜索、标签、收藏、评论分页、举报。
- **服务器指南**：Markdown 编写、图片 / 视频资源上传与转码、草稿 / 审核 / 替换草稿、收藏、编辑封禁（不再提供封面字段）。
- **大喇叭音频**：上传（支持 `mp3 / wav / ogg / m4a / flac / mp4`，mp4 自动提取音轨转码）、HLS 播放、标签、收藏、公开审核。
- **音频直播**：循环播放与实时录音两种模式，HLS + MP3 + Opus 低延迟输出，支持麦克风设备 / 音量 / 降噪调整。
- **游戏账号**：注册申请与封禁申请（RCON 执行与到期自动解封）。
- **假人申请**：生成坐标 / 下线时间，审批后 RCON 生成，到期自动下线。生成指令执行后用 `/data get entity` 校验真实坐标，偏差超过 1.5 格自动执行一次传送纠正；Carpet 这类「成功但没有文本应答」的指令不再误报为执行失败。
- **背景图片**：上传审核、按屏幕比例自动挑选、全站背景开关。

### 管理后台

- 用户、权限、游戏账号、封禁、假人、建筑、指南、音频、直播、背景、指南封禁。
- **系统设置**：在线编辑、热更新，覆盖日志、自动维护、Sitemap、IndexNow、安全、防火墙、邮件、直播、分页、RCON、备案等分类。
- **防火墙**：IP / 账号封禁、白名单、可疑访问拦截、DDoS 防护、API 限流。
- **日志中心**：全局日志、严重错误日志、模块日志，SSE 实时推送与按来源过滤。
- **访问日志抓取**、**广播邮件**、**公开路径映射**、**模组介绍**、**自动维护备份**。
- **消息中心**：独立的邮件 / Bot 群消息收发管理页。消息存放在**独立 DuckDB 库** `uploads/db/message_hub.duckdb`（与主站 SQLite、防火墙库隔离），按 `MESSAGE_RETENTION_DAYS` 由自动维护定时清理。邮件与群消息是两条完全独立的通道，且指南 / 音频 / 建筑 / 背景 / 假人 / 游戏账号六类待审核内容各有单独开关。消息记录支持分段加载，待审核通知可直接「一键同意 / 驳回」并在处理后自动标记为已处理。
- **消息收发分层**：`services/message_hub/` 固定为四层——`protocol/`（消息体与按钮，纯数据）、`transport/`（入站解析 / 出站入队 / 长轮询）、`actions/`（动作注册表 + 进程内复用业务视图）、`store.py`（独立 DuckDB）。路由只做「鉴权 → 解析 → 分发 → 回复」，新增动作只要 `@register('类型')`，新增待审核分类只要 `register_category(...)`。
- **统一消息协议 v2**：所有消息（官网 → 群的通知、群 → 官网的回复）都是同一种 JSON：`{version:2, type, text, buttons[], meta}`。按钮同时提供两套——`reply`（`command` 机器指令 + `action` 结构化动作）与 `url`（回退链接），发送端按「优先回复内容，回退链接」自动择优，官网不需要为每个平台单独适配。
- **管理员判定在发送端**：插件用平台 `is_admin` 或 `admin_ids` 名单判断回复者身份，把 `is_admin` 随请求回传；官网只校验 Token 并信任该值，据此决定是否执行 `action`（如群内一键同意 / 驳回），并复用既有业务审核逻辑的全部副作用——执行时直接复用当前运行中的应用实例，不会重复初始化数据库或后台服务。AstrBot 插件通过 Token 认证的 `/api/bot/messages` 拉取并推送到群，支持长轮询（有新消息立即返回，不做无谓等待）。
- **原生按钮**：插件会把消息按钮转成 AstrBot 的 `ActionRow` + `Button`，QQ 官方机器人等支持的平台渲染为原生按钮，点击即回调执行；不支持按钮的平台（如 OneBot v11）自动降级为可复制的文字指令，再退化为链接。
- **文案双套**：官网对同一条消息同时下发纯文本与 Markdown 两个版本，插件按 `message_format`（`auto` / `markdown` / `text`）选择，`auto` 时已知支持 Markdown 的平台用排版版，QQ 群等纯文本平台用纯文本，不会出现裸露的 `**`。
- **统一弹窗**：管理后台（含消息中心）不再使用浏览器原生 `confirm / alert`，统一走 `CustomModal`，确认弹窗带从按钮展开的动画。

## 群消息机器人（AstrBot 插件）

`scripts/astrbot_plugin_bhxz_bridge/` 是 AstrBot 4.30.x 插件，负责把官网消息推送到群、把群里的管理员动作回传官网。插件为**多文件模块化**结构：

| 文件 | 职责 |
| --- | --- |
| `main.py` | 插件入口：注册指令 / 按钮回调、初始化客户端与轮询器 |
| `client.py` | 官网 HTTP 客户端（拉取 / 上报，Token 认证、长轮询） |
| `protocol.py` | 协议 v2 解析：消息归一、按钮「优先 reply、回退 url」、Markdown / 纯文本渲染、指令解析 |
| `native.py` | 原生按钮：`ActionRow` / `Button` 映射，不支持时回退文本 |
| `admin.py` | 管理员判定：平台 `is_admin` + `admin_ids` 名单 |
| `poller.py` | 后台长轮询任务，拉到大新消息立即推送 |

使用步骤：

1. 把插件文件夹放入 AstrBot 的 `data/plugins/` 并重载；
2. 后台「管理中心 → 消息中心」开启「启用 Bot 群消息」，点击 Token 旁的「生成」并保存；
3. 插件配置项：官网地址、官网端口（默认 `127.0.0.1:5000`）、认证 Token、目标群号（或完整 `target_session`）、拉取间隔、`admin_ids`、是否发送原生按钮、文案格式（`message_format`）等。

群里可以直接点「同意 / 驳回」原生按钮，或回复 `/bhxz review <category> <item_id> <approve|reject>`，身份判定都在插件侧完成。

详见 [插件说明](scripts/astrbot_plugin_bhxz_bridge/README.md)。

## 配置

所有可热更新配置集中在 `config.py` 的 `SETTINGS_REGISTRY`，登录后台「系统设置」即可修改，无需重启。主要分类：

| 分类 | 关键配置 |
| --- | --- |
| 日志 | `LOG_LEVEL`、`LOG_CONSOLE_ENABLED` |
| 自动维护 | `BACKUP_DIR`、`BACKUP_SCHEDULED_TIME`、`MAX_BACKUPS` |
| Sitemap | `SITE_URL`、`SITEMAP_DOMAINS`、`ROBOTS_POLICY`、`BING_SITE_VERIFICATION` |
| IndexNow | `INDEXNOW_ENABLED`、`INDEXNOW_KEY`、`INDEXNOW_AUTO_SUBMIT`、`INDEXNOW_SUBMIT_TIME` |
| 安全配置 | `SESSION_LIFETIME`、`MAX_LOGIN_ATTEMPTS`、`LOGIN_LOCKOUT_TIME` |
| IP 封禁 | `FIREWALL_WHITELIST`、`AUTO_BAN_*` |
| 内容注入 / 可疑访问 / DDoS / API 防火墙 | `CONTENT_INJECTION_*`、`SUSPICIOUS_BLOCK_*`、`DDOS_GUARD_*`、`API_RATE_LIMIT_*` |
| 邮件配置 | `EMAIL_ENABLED`、`SMTP_*`、`SMTP_SENDER_NAME` |
| 消息中心 | `BOT_MESSAGE_ENABLED`、`BOT_MESSAGE_TOKEN`、`BOT_NOTIFY_*`、`EMAIL_NOTIFY_*`、`MESSAGE_RETENTION_DAYS`、`BOT_MESSAGE_QUEUE_LIMIT` |
| 音频直播 | `LIVE_MAX_LOOP_PER_USER` |
| 列表分页 | `BUILDINGS_PER_PAGE`、`MUSIC_PER_PAGE`、`GUIDES_PER_PAGE` 等 |
| 指南资源 | `GUIDE_RESOURCE_MAX_MB` |
| 外部链接 | `MAP_URL`、`QQ_GROUP_URL` |
| 背景图片 / 网站图标 | `SHOW_BACKGROUND`、`BACKGROUND_IMAGE_SIZE`、`FAVICON_ICON` |
| 服务器配置 | `SERVER_HOST`、`SERVER_PORT`、`DEBUG_MODE`、`WAITRESS_THREADS` |
| RCON 配置 | `RCON_HOST`、`RCON_PORT`、`RCON_PASSWORD`、`MC_GAME_FOLDER` |
| 网站备案 | `SHOW_BEIAN`、`ICP_BEIAN`、`POLICE_BEIAN`、版权信息 |
| 内容审核 / 假人 | `MAX_PENDING_*`、`BOT_PENDING_LIMIT`、`BOT_SPAWN_COMMAND`、`BOT_KILL_COMMAND`、`BOT_SPAWN_VERIFY`、`BOT_TELEPORT_COMMAND` |

部分启动期参数仍可由环境变量覆盖（如 `SECRET_KEY`、`FFMPEG_THREADS`、`BACKUP_DIR`、防火墙默认值）。

## API 概览

完整接口文档见 [docs/API.md](docs/API.md)。核心约定：

- **认证**：Flask Session Cookie；`@login_required` / `@admin_required` 对 AJAX 返回 401/403 JSON。
- **CSRF**：`/api/*` 豁免；其余写请求需 `csrf_token` 或 `X-CSRF-Token`。
- **限流**：`/api/*` 与 AJAX 默认每 IP 60 次/分钟；PCM / Opus 上传使用独立配额。
- **响应**：统一 `{"success": bool, "message": ...}`，HTTP 状态码区分错误类型。

主要接口前缀：

| 前缀 | 说明 |
| --- | --- |
| `/api/stats`、`/api/server-status` | 站点统计与服务器状态 |
| `/api/captcha/*`、`/api/email/*` | 图形验证码、邮箱验证码 |
| `/api/settings/*` | 用户名、密码、邮箱、头像、注销 |
| `/api/music/*` | 大喇叭音频 |
| `/api/guides/*` | 服务器指南与资源 |
| `/api/buildings/*` | 公共建筑 |
| `/api/backgrounds/list` | 背景图片 |
| `/api/game-accounts/*` | 游戏账号申请与封禁 |
| `/api/bots/*` | 假人申请 |
| `/api/bot/messages` | 群机器人消息通道（Token 认证，`GET` 拉取 / `POST` 上报） |
| `/api/live/*` | 音频直播 |
| `/api/docs/*` | 站内文档 |
| `/admin/api/*` | 管理后台全部接口 |

## 架构

调用方向固定：

```
app.py ──→ routes/（HTTP 薄层）──→ services/（纯业务逻辑）──→ core/（基础设施）
```

| 层级 | 职责 | 禁止 |
| --- | --- | --- |
| `app.py` | Flask 实例、蓝图注册、WSGI 服务器 | 业务逻辑 |
| `routes/` | 请求解析、参数校验、Session、响应构造 | SQL、事务、业务逻辑 |
| `services/` | 纯业务逻辑，返回 `(success, data_or_error)` | 导入 Flask、操作 request/session |
| `core/` | 数据库连接、认证、中间件、日志、共享工具 | 业务逻辑、导入 services |

详细分层规范、模板规范、测试命令与易错点见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

## 安全与运维

- **安全标头**：统一 `after_request` 下发 `X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy` / `Permissions-Policy` / CSP / HSTS。功能权限只使用 `Permissions-Policy`（全站放行本域麦克风供直播录音），**不再同时下发旧版 `Feature-Policy`**，避免浏览器告警「Some features are specified in both Feature-Policy and Permissions-Policy」。
- **防火墙**：DuckDB 高性能引擎，WSGI 入口先于业务逻辑拦截；支持 DDoS、SQL 注入、XSS、路径穿越、命令注入、敏感文件探测、恶意 UA 检测与自动封禁。
- **API 限流**：按 IP 计数，超限返回 429；刷新页面自动重置。
- **自动维护**：每日定时备份 `/uploads/`（含 SQLite / DuckDB 一致快照），按保留数量清理旧备份与日志；每 30 分钟清理过期被驳回内容与消息中心历史消息（`MESSAGE_RETENTION_DAYS`）。
- **日志**：全局日志、严重错误日志（只保留最后一次）、模块独立日志；启动时自动清空。
- **部署**：Windows / Linux 面板部署见 [docs/mcsm-deploy.md](docs/mcsm-deploy.md)；安全评估见 [docs/SECURITY_REPORT.md](docs/SECURITY_REPORT.md)。

## 开发与测试

```bash
python -m compileall -q core services routes config.py
python -m pytest scripts/tests -q
```

提交前请按 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) 的分层规范 → 易错点 → 测试与构建流程自检，并同步更新相关文档。
