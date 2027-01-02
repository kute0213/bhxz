# 更新日志

> 历史版本已归档至 [CHANGELOG_ARCHIVE_2026-11-22.md](CHANGELOG_ARCHIVE_2026-11-22.md)。

## [Unreleased]

### 新增

* **统一加载页 + 无刷新切页骨架**（`static/templates/base.html`、`static/js/core/soft-nav.js`）：每次整页加载在 HTML 解析阶段就展示加载页（站点背景 + 斜切双面板 + 站点标识），真实等待 `window.load` 与 `document.fonts.ready`（最短 350ms、15 秒兜底）后向两侧展开淡出；不再依赖 localStorage 判断「首次访问」，也不再显示任何进度条。
* **加载页首屏零依赖**（`static/templates/base.html`）：加载页样式内联到 `<head>` 最前面（早于所有外部 CSS / 字体 / 脚本），标题与提示改用系统字体避免字体加载后重排抖动；站点背景图与站点图标以 `<link rel="preload" as="image" fetchpriority="high">` 最先获取；`base.css` 中重复的加载页样式已移除，只保留软导航顶部进度条。
* **无刷新切页**（`static/js/core/soft-nav.js`、`static/templates/base.html`）：拦截站内链接，`fetch` 新页面后只替换 `#page-content`、`#page-styles`、`#page-modals`、`#page-captcha`、`#page-extra-scripts`，同步标题 / 描述 / canonical / 导航激活态，并重新执行页面脚本；异常自动回退原生跳转，管理后台、SSE、直播、下载与退出登录仍走整页加载以保证稳定性。
* **写操作全面改为接口局部刷新**（`static/js/core/base.js`、`uploader.js`、`soft-nav.js`、`routes/public/files/`、`routes/admin/mod_intros/`、`routes/admin/guide_bans/`、`routes/bots/`、多个模板）：去掉所有 `location.reload()` 兜底——公开文件管理、模组介绍、指南编辑封禁、假人申请都新增 `GET /admin/api/...`、`GET /api/bots/applications` 列表接口，操作成功后重新拉取并重建 DOM（含空状态、计数、徽章）；通用 `admin-action` 删除 `data-action-reload` 整页刷新分支；`AjaxForm` 无跳转时改为调用页面刷新入口；写操作后的站内跳转统一走新暴露的 `window.softNavigate()`（指南保存、直播开始 / 结束、背景上传、账号申请、登录跳转等），不再整页重新加载。
* **下拉框挂载到 body**（`static/js/core/base.js`、`static/css/base.css`）：`.custom-select` 展开时移到 `body` 并使用 `fixed` 定位，随滚动 / 缩放重新定位，彻底修复卡片与弹窗内下拉被裁剪的问题。
* **音频上传支持 MP4**（`config.py`、`services/music/upload/`、`static/templates/music/upload.html`）：大喇叭音频允许上传 `.mp4`，ffmpeg 通过 `-map 0:a` 自动提取音轨并转码为 HLS 与唱片 MP3，原始视频文件在转码完成后删除。
* **群消息机器人通道**（`services/message_hub/`、`routes/api/bot_message/`、`core/db/schema.py`）：新增 `bot_messages` 队列表与单一入口 `GET/POST /api/bot/messages`，使用 `Authorization: Bearer <Token>`（兼容 `X-Bot-Token`）常量时间校验；`GET` 拉取后立即标记已发送，`POST` 为群消息回传官网的预留接口。
* **待审核内容自动推送**（`routes/guides/api/`、`routes/buildings/pages/`、`services/music/upload/`、`services/background_service/`）：指南、音频、公共建筑、背景图片进入待审核时，除原有邮件外会额外入队一条群消息；邮件与群消息互不影响，任一通道关闭都不影响另一条。
* **消息中心管理页**（`routes/admin/message_center/`、`static/templates/admin/message_center.html`）：独立的「管理中心 → 消息中心」页面，集中维护 Bot 开关 / Token（一键生成）/ 官网地址 / 群号 / 待审核推送 / 队列上限，并查看收发消息、删除或清空记录、发送测试消息验证链路。
* **AstrBot 4.30.x 插件**（`scripts/astrbot_plugin_bhxz_bridge/`）：配置官网地址、官网端口（默认 `127.0.0.1:5000`）、认证 Token、目标群号（或完整 `target_session`）与拉取间隔；定时拉取官网消息推送到群，可选把群消息回传官网，并提供 `/bhxz` 指令查看桥接状态。
* **消息中心配置项**（`config.py`）：新增「消息中心」分类，含 `BOT_MESSAGE_ENABLED`、`BOT_MESSAGE_TOKEN`、`BOT_SITE_URL`、`BOT_GROUP_ID`、`BOT_NOTIFY_PENDING`、`BOT_MESSAGE_QUEUE_LIMIT`，与其它配置一样支持后台在线修改并热生效。
* **假人坐标校验与纠正**（`services/bot_applications/`、`services/rcon/pos.py`、`config.py`）：审批生成后立即用 `/data get entity <假人> Pos` 读取真实坐标，偏差超过 1.5 格时执行一次 `BOT_TELEPORT_COMMAND`（默认 `/tp {name} {x} {y} {z}`）纠正，并把「已纠正 / 仍有偏差」写进审批结果与模块日志；坐标解析抽到 `services/rcon/pos.py` 由玩家坐标获取与假人校验共用。新增配置 `BOT_SPAWN_VERIFY`、`BOT_TELEPORT_COMMAND`，生成模板额外支持 `{bx}/{by}/{bz}` 整数块坐标。
* **假人文案双版**（`services/message_hub/protocol/`、`notify.py`、插件 `protocol.py`）：消息体新增可选 `markdown` 字段，官网同时下发纯文本与 Markdown 两版正文；插件按 `message_format`（`auto` / `markdown` / `text`）选择，`auto` 时仅对已知支持 Markdown 的平台（Telegram、Discord、Slack、Lark、钉钉、企业微信、KOOK 等）使用排版版，QQ 群等纯文本平台保持原样。
* **SEO 元信息补长**（`static/templates/site/server_status.html`、`music/index.html`、`site/docs.html`、`site/map.html`、`scripts/tests/test_seo.py`）：按 Bing 站长工具的报告，把服务器状态（157 字符）、大喇叭音频（159 字符）、文档中心（151 字符）三个页面的元描述扩写到 150–160 字符，覆盖数据指标、内容类型与使用场景；网页地图标题由 38 字符扩展到 52 字符（含站点后缀），补充「在线查看地形、生物群系与玩家公共建筑位置分布与灵感」。测试新增这三个页面与地图页的长度回归，防止后续回退。

### 变更

* **消息中心分层重构**（`services/message_hub/`）：从「几个平铺文件」重构为四层——`protocol/`（`constants` / `button` / `message`，纯数据无框架依赖）、`transport/`（`inbound.parse_inbound` 解析入站、`outbound.push` 入队、`outbound.collect` 长轮询）、`actions/`（注册表 `register`/`dispatch` + `review` 处理器 + `runner` 进程内调用业务视图）、`store.py`（DuckDB 队列）。`POST /api/bot/messages` 现在只做「鉴权 → 解析 → 分发 → 回复」，旧文件 `spec.py` / `actions.py` 被上述模块取代，对外导出的函数名保持不变。
* **动作与分类可扩展**（`services/message_hub/actions/`、`notify.py`）：新增群内动作只需 `@register('类型')` 写一个 `handler(payload, operator) -> (ok, text)`；新增待审核分类用 `register_category(category, label, switch=...)` 登记，分发与路由零改动。
* **统一消息协议 v2**（`services/message_hub/protocol/`、`routes/api/bot_message/`、`scripts/astrbot_plugin_bhxz_bridge/protocol.py`）：所有消息（拉取到的通知、上报后的回复）统一为 `{version:2, type, text, buttons[], meta}` 的 JSON 结构，发送端只解析这一种格式。按钮改为**双套**：`reply`（`command` 机器指令 + `action` 结构化动作）与 `url`（回退链接），发送端按「优先回复内容，回退链接」自动择优，官网无需按平台分别适配。`normalize()` 会把 v1 旧消息（`action:'url'|'command'`、业务字段在顶层）自动升级到 v2。
* **管理员判定上移到发送端**（`routes/api/bot_message/`、插件 `admin.py`）：插件用平台 `is_admin` 或 `admin_ids` 名单判定发言者身份，把 `is_admin` 随请求回传；官网只校验 Token 并**原样信任**该值，不再查库比对用户名，责任边界清晰。未提供时默认按普通用户处理。
* **动作执行层**（`services/message_hub/actions/`）：插件回传按钮的 `reply.action` 后，官网在进程内调用既有业务审核视图（复用 RCON、白名单、通知作者等全部副作用），`is_admin` 为假直接拒绝并回复「仅管理员可以执行该操作」，执行结果（成功提示或业务错误文本）通过统一 JSON 的 `message.text` 回传群里。
* **AstrBot 插件多文件重构**（`scripts/astrbot_plugin_bhxz_bridge/`）：从单文件拆为 `main.py`（指令 / 按钮回调 / 生命周期）/ `client.py`（HTTP 收发）/ `protocol.py`（JSON 解析与按钮择优）/ `native.py`（原生按钮映射）/ `admin.py`（管理员判定）/ `poller.py`（长轮询推送）六个模块，协议、按钮、身份判定均为纯 Python 可单测；新增 `/bhxz review <category> <id> <approve|reject>` 指令与 `supports_command` / `native_buttons` / `trust_platform_admin` / `admin_ids` / `upload_group_messages` 等配置项。
* **插件发送平台原生按钮**（插件 `native.py`、`main.py`）：把协议按钮转成 AstrBot 的 `ActionRow` + `Button`（回调动作携带指令与结构化 action），QQ 官方机器人等支持按钮的平台渲染为内联键盘，点击由 `@filter.button_action()` 直接回调执行；`fallback_text` 同时写入 `/bhxz review ...` 指令，OneBot v11 等不支持按钮的平台由 AstrBot 降级为可复制文本，组件缺失时回退纯文本。
* **消息中心弹窗统一**（`static/templates/admin/message_center.html`）：生成 Token、一键审核、删除单条、清空记录等确认框从浏览器原生 `confirm()` 改为站点统一的 `CustomModal.confirm()`，带从按钮展开的动画，风格与全站一致。
* **消息记录分段加载**（`static/templates/admin/message_center.html`、`routes/admin/message_center/`）：列表默认每次加载 20 条，底部「加载更多」按 `offset` 续拉，接口返回 `total` 并显示总数，加载完提示「已加载全部消息」。
* **一键同意 / 驳回**（`services/message_hub/review.py`、`routes/admin/message_center/`）：待审核通知在 payload 中带 `item_id`，列表接口按分类返回 `approve_url` / `reject_url`；后台卡片上直接点「同意 / 驳回」调用原有业务审核接口，成功后把该通知标记为 `resolved`，无需跳转页面。新增分类只需在 `REVIEW_ACTIONS` 补一行。
* **假人 / 游戏账号申请通知**（`services/bot_applications/`、`services/game_accounts/registration_service/`、`config.py`）：两类申请进入待审核时同时发送群消息与邮件提醒，新增 `pending_bot` / `pending_game_account` 分类及 `BOT_NOTIFY_BOT` / `BOT_NOTIFY_GAME_ACCOUNT` / `EMAIL_NOTIFY_BOT` / `EMAIL_NOTIFY_GAME_ACCOUNT` 四个独立开关。
* **待审核通知带同意 / 驳回按钮**（`services/message_hub/notify.py`）：通知消息的按钮同时带 `/bhxz review ...` 指令与 `/admin/messages` 链接，群里管理员回复指令即可审核，平台不支持指令时退化为点链接进后台。
* **管理页面布局与兼容性**（`admin/_layout.html`、`admin/message_center.html`）：后台统一容器支持子模板覆盖宽度（消息中心改用 `max-w-6xl`），主内容区加 `min-w-0` 防止长文本/表格撑破；消息卡片与配置项统一 `min-w-0` + `break-words`，按钮与徽标 `whitespace-nowrap`，修复窄屏下的穿模与错位。

* **消息中心改用独立 DuckDB**（`services/message_hub/store.py`、`core/db/schema.py`）：消息不再写入主站 SQLite，改为独立库 `uploads/db/message_hub.duckdb`（单连接 + 可重入锁）；旧库中的 `bot_messages` 会在首次启动时自动迁移并删除，主站建表语句同步移除该表。
* **消息随自动维护清理**（`services/cleanup_service/`、`config.py`）：`cleanup_all()` 新增消息清理，每 30 分钟按 `MESSAGE_RETENTION_DAYS`（默认 30 天，0 = 永久保留）删除历史消息。
* **邮件与群消息分开设置**（`config.py`、`services/mail/`、`services/message_hub/notify.py`）：新增 `EMAIL_NOTIFY_PENDING` 与 `BOT_NOTIFY_PENDING` 两条独立总开关，以及按类型独立开关 `EMAIL_NOTIFY_GUIDE` / `EMAIL_NOTIFY_MUSIC` / `EMAIL_NOTIFY_BUILDING`、`BOT_NOTIFY_GUIDE` / `BOT_NOTIFY_MUSIC` / `BOT_NOTIFY_BUILDING` / `BOT_NOTIFY_BACKGROUND`；邮件统一走 `notify_admins_pending()`，与群消息互不影响。
* **消息实时送达**（`routes/api/bot_message/`、`scripts/astrbot_plugin_bhxz_bridge/`）：`GET /api/bot/messages` 新增 `wait` 长轮询参数（0-25 秒），队列为空时才挂起，**一有新消息立即返回**；插件改为长轮询衔接，默认 `poll_interval` 由 30 秒降到 10 秒，不再人为等满轮询周期。

* **简化一键更新脚本**（`update.py`）：不再查询 commit SHA，始终直接下载分支最新归档，少一次网络请求也不会因 SHA 查询失败而降级；探测与下载请求统一带 `Cache-Control: no-cache` / `Pragma: no-cache`，尽量避免镜像 / CDN 返回缓存旧包。
* **一键更新不再降级回退**（`update.py`）：删除 `main` → `master` 的分支回退与「逐个镜像 × 逐个分支」续试，只用测速最快的镜像下载一次；测速或下载任一环节失败就完全重新执行整轮流程（重新测速 + 重新下载）。
* **一键更新改为无限重试**（`update.py`）：`UPDATE_ATTEMPTS` 默认 `None`（无限），每轮失败后按 `2s → 15s` 线性退避再整轮重来，`Ctrl+C` 可中止；`main(max_rounds=...)` 仍可显式限制轮数，便于测试。
* **一键更新支持 uv 安装依赖**（`update.py`）：新增 `_find_uv()` 与 `install_requirements()` 回退链（`uv pip install --python <当前解释器>` → `python -m pip` → `ensurepip` 自举），修复 `uv run` 环境下虚拟环境没有 pip 导致依赖只装一半并仅打印「警告」的问题；依赖失败会明确提示并返回非成功状态。
* **一键更新镜像源扩充与模块化**（`update.py`）：镜像统一收口到 `DIRECT_PROVIDERS` / `_PREFIX_PROXIES` / `_HOST_MIRRORS` 三类注册表，由 `build_mirrors()` 展开并去重，镜像数从 24 个扩到 30+；新增镜像只需追加一行。
* **一键更新只使用合法 ZIP 镜像**（`update.py`）：新增 `_usable()`，探测返回 HTML 错误页（非 `PK` 开头）的镜像直接剔除，避免像日志里那样挑到 `slink.ltd` 后下载到错误页并报「返回内容非 ZIP」；测速日志同时输出「有响应 N 个，合法 ZIP M 个」。
* **下载进度单位可读化**（`update.py`）：新增 `_fmt_size()`，进度显示从 `0KB/0KB` 改为 `B / KB / MB / GB` 自适应。

### 界面

* **导航栏动画精简**（`static/css/base.css`）：去掉回弹曲线、悬停位移、下拉缩放、渐变激活条与文字发光，统一为颜色 / 背景 160ms 过渡。
* **导航下拉悬停桥**（`static/css/base.css`）：在 `.desktop-nav-item::after` 与 `.desktop-nav-dropdown::before` 增加透明悬停区域，鼠标从导航栏斜向移动到下拉面板、经过中间 8px 间隙时下拉不会提前收起。
* **进度条彻底单色化**（`static/css/base.css`、`static/templates/site/server_status.html`）：移除进度条的渐变、外发光、扫光与不确定态渐变，统一为纯色或同色系单色渐变；服务器状态页 CPU 条改为蓝色系、内存条改为紫色系，不再使用绿→蓝、绿→紫这类多色渐变。
* **管理后台与浅色页面配色修正**（`static/css/base.css`）：补全 `bg-forest-*` 深色工具类到白色磨砂玻璃的映射，统一表格悬停、输入框、徽章与日志面板背景，消除浅色页面上的突兀深色块。

### 修复

* **假人创建总是显示「执行失败」**（`services/bot_applications/`）：Carpet 的 `/player <name> spawn at ...` 成功时没有文本应答（返回空串），旧逻辑把空串当作失败，于是「假人已经进服」但页面一直报错、记录仍停在待审核。现在只有连接层错误（以 `RCON ` 开头）或明确报错文案（`Unknown command` / `No entity was found` / `does not exist` 等）才算失败，空应答视为服务器已接受命令；失败时把服务器原话回显给管理员，便于定位。

* **群内「一键同意 / 驳回」报「审核执行失败」**（`services/message_hub/actions/runner.py`）：执行层原来用 `from app import app` 取应用实例。以 `python app.py` 启动时入口模块是 `__main__`，`sys.modules` 里没有 `app`，这句会把整个 `app.py` **重新执行一遍**——第二个 Flask 实例、第二套后台任务全部再初始化，其中重复打开 DuckDB 会因文件锁冲突直接抛错，群内审核因此只能返回「审核执行失败，请到后台处理」（还伴随 1 秒多延迟）。现在改为优先复用当前请求的应用上下文（`current_app`），其次在已加载模块里找现成实例，绝不触发二次导入；同时内部调用前清掉可能被缓存成 `None` 的 `g._current_user`，失败时回传具体异常类型与原因，并写入完整 traceback 到模块日志。
* **注册页「发送验证码」点击无反应**（`static/js/core/base.js`）：`CaptchaModal` 在模块作用域缓存了 `#captcha-modal` 及其子元素。从没有验证码弹窗的页面（如首页）软导航到注册页时，`CaptchaModal` 早已被降级成空函数；即便先有弹窗，`#page-captcha` 被替换后缓存的引用也全部失效。现在改为每次调用重新查询 DOM，并在 `show()` 时用 `dataset.captchaBound` 按需绑定事件，注册、找回密码等所有使用图形验证码的页面都恢复可用。
* **`#page-scripts` 内联脚本在软导航后不执行**（`static/js/core/soft-nav.js`）：`loadPageComponents()` 原来只处理 `script[src]`，而 `#page-scripts` 是常驻容器不会重建，内联脚本因此只在首次加载时执行。现在外部与内联脚本都会在每次切页后重新执行，避免后续新增页面组件静默失效。
* **Feature-Policy 与 Permissions-Policy 冲突告警**（`core/middleware.py`）：两个标头同时声明 `microphone` 时浏览器会提示「Values defined in Permissions-Policy header will be used」。现在只下发 `Permissions-Policy`（全站放行本域麦克风供直播录音），并主动移除可能存在的 `Feature-Policy`；删除不再使用的 `LIVE_MIC_FEATURE_POLICY` / `LIVE_MIC_PERMISSIONS_POLICY` 与 `_is_live_path()`，避免直播页与非直播页策略重复维护。
* **加载完成时闪一下**（`static/templates/base.html`、`static/css/base.css`）：根因有三处——加载页外层自带不透明底色，面板滑出后仍要等 760ms 才移除元素，形成「硬切」；站点背景图由 JS 异步加载，收起后才淡入；页面内容可能还在入场动画中。现在收起前先把 `.page-content` 置为最终可见状态、等待 `.site-background` 加上 `bg-loaded` 并立即切到不透明（最多等 2.5s），再滑出面板；同时 `.loader-done #site-loader` 的底色淡出为 `rgba(248,250,252,0)`，与面板滑出交叉过渡，不再闪白。
* **点击搜索框没有反应**（`static/js/core/soft-nav.js`）：`search.js` 通过 `#page-scripts` 加载，旧实现按 `src` 判断「已加载就跳过」，软导航后新页面的搜索框始终没有绑定展开 / 输入事件。现在 `#page-scripts` 与 `#page-extra-scripts` 中的页面组件在每次切页后都重新执行，仅跳过 `data-page-global="1"` 的基础设施脚本；组件注册的文档级监听由页面生命周期管理器在下次切页时清理。
* **切页后旧页面定时器 / 异步请求报错**（`static/js/core/page-lifecycle.js`、`static/js/core/soft-nav.js`、`static/templates/base.html`）：
  * 新增页面生命周期管理器：自动跟踪页面脚本创建的 `setTimeout / setInterval / requestAnimationFrame`、事件监听、`IntersectionObserver / MutationObserver / ResizeObserver`、`EventSource / WebSocket / Worker`、麦克风流与 `AudioContext`，切页前统一清理；旧页面回调按代次失效。
  * 包装 `fetch` 与 `Response.json/text`：切页后旧请求的 `.then / .catch` 不再执行，避免去操作已移除的 DOM。
  * 切页后 2 秒过渡窗口内拦截旧页面产生的 null 属性错误与 `AbortError`，作为兜底。
  * 修复 `EventSource` 静态常量在严格模式下赋值导致的初始化异常，生命周期管理器现在能可靠生效。
* **所有页面支持无刷新切页**（`static/js/core/soft-nav.js`、`core/middleware.py`）：管理后台、直播、日志 SSE 等页面不再整页加载，旧页面的监听器、轮询与长连接由生命周期管理器统一释放；`Permissions-Policy` 全站放行本域麦克风，软导航进入直播录音页也能正常取用麦克风。
* **无刷新切页后指南正文不显示**（`static/js/core/soft-nav.js`）：`importNode` / `innerHTML` 插入的 `<script>` 是惰性的，旧实现又只按 `src` 判断是否已存在，导致 `marked` / `DOMPurify` 等被误判为已加载而未真正执行，正文渲染报 `marked is not defined`。现在外部脚本一律重新创建并执行，按顺序加载依赖后再执行页面脚本。

* **操作后页面元素不自动刷新**（`static/js/core/base.js` 及各页面模板）：
  * 新增统一的 `window.registerPageRefresh(fn)` / `window.refreshPageData()` 机制，通用 `admin-action` 处理器在操作成功后自动调用页面注册的刷新函数。
  * 管理后台用户、指南、音频、背景、建筑、游戏账号、封禁、假人、直播、防火墙、IndexNow、广播、自动维护、系统设置等页面，操作完成后通过既有 API 重新拉取数据并同步列表、计数、徽章、空状态与统计卡片；日志页继续由 SSE 实时推送。
  * 修改用户名 / 上传或删除头像后，同步更新全站头部用户名与头像，无需刷新页面。
* **首页底部「加入我们」按钮**（`static/templates/index.html`）：恢复为两个并排的大按钮，统一高度与内边距，窄屏自动换行 / 纵向排列。

### 移除

* **服务器指南封面字段**（`core/db/schema.py`、`routes/admin/guides/`、`routes/guides/pages/`、`static/templates/admin/guide_form.html`）：删除 `cover_image` 字段及管理后台表单中的「封面图片 URL」输入项，创建 / 编辑 / 替换草稿不再写入封面。

### 文档

* **文档体系重构**：
  * 精简重写 `README.md`，收敛为项目总览、快速开始、目录结构、功能、配置、API 概览与架构。
  * 精简重写 `docs/DEVELOPMENT.md`，保留分层、编码、模板、测试、构建发布与易错点规范，删除过时与重复内容。
  * 新增 `docs/API.md`，逐接口记录方法、鉴权、请求字段、响应字段、错误码、限流 / CSRF 规则与所属路由文件。
  * 旧更新日志完整归档至 `docs/CHANGELOG_ARCHIVE_2026-11-22.md`，当前文件重置为增量记录。
