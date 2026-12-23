# 更新日志

> 历史版本已归档至 [CHANGELOG_ARCHIVE_2026-11-22.md](CHANGELOG_ARCHIVE_2026-11-22.md)。

## [Unreleased]

### 新增

* **首次加载开场动画**（`static/templates/base.html`、`static/css/base.css`、`static/js/core/soft-nav.js`）：首次访问（本地无缓存记录）或首次登录时展示斜切双面板加载页，`window.load` 后向两侧展开并淡出；24 小时内再次访问不重复展示，`prefers-reduced-motion` 下自动简化。
* **无刷新切页**（`static/js/core/soft-nav.js`、`static/templates/base.html`）：拦截站内链接，`fetch` 新页面后只替换 `#page-content`、`#page-styles`、`#page-modals`、`#page-captcha`、`#page-extra-scripts`，同步标题 / 描述 / canonical / 导航激活态，并重新执行页面脚本；异常自动回退原生跳转，管理后台、SSE、直播、下载与退出登录仍走整页加载以保证稳定性。
* **下拉框挂载到 body**（`static/js/core/base.js`、`static/css/base.css`）：`.custom-select` 展开时移到 `body` 并使用 `fixed` 定位，随滚动 / 缩放重新定位，彻底修复卡片与弹窗内下拉被裁剪的问题。
* **音频上传支持 MP4**（`config.py`、`services/music/upload/`、`static/templates/music/upload.html`）：大喇叭音频允许上传 `.mp4`，ffmpeg 通过 `-map 0:a` 自动提取音轨并转码为 HLS 与唱片 MP3，原始视频文件在转码完成后删除。

### 界面

* **导航栏动画精简**（`static/css/base.css`）：去掉回弹曲线、悬停位移、下拉缩放、渐变激活条与文字发光，统一为颜色 / 背景 160ms 过渡。
* **进度条扁平化**（`static/css/base.css`）：移除进度条的渐变、外发光、扫光与不确定态渐变，统一为纯色填充。
* **管理后台与浅色页面配色修正**（`static/css/base.css`）：补全 `bg-forest-*` 深色工具类到白色磨砂玻璃的映射，统一表格悬停、输入框、徽章与日志面板背景，消除浅色页面上的突兀深色块。

### 修复

* **切页后旧页面定时器 / 异步请求报错**（`static/js/core/page-lifecycle.js`、`static/js/core/soft-nav.js`、`static/templates/base.html`）：
  * 新增页面生命周期管理器：自动跟踪页面脚本创建的 `setTimeout / setInterval / requestAnimationFrame`、事件监听、`IntersectionObserver / MutationObserver / ResizeObserver`、`EventSource / WebSocket / Worker`、麦克风流与 `AudioContext`，切页前统一清理；旧页面回调按代次失效。
  * 包装 `fetch` 与 `Response.json/text`：切页后旧请求的 `.then / .catch` 不再执行，避免去操作已移除的 DOM。
  * 切页后 2 秒过渡窗口内拦截旧页面产生的 null 属性错误与 `AbortError`，作为兜底。
  * 修复 `EventSource` 静态常量在严格模式下赋值导致的初始化异常，生命周期管理器现在能可靠生效。
* **所有页面支持无刷新切页**（`static/js/core/soft-nav.js`、`core/middleware.py`）：管理后台、直播、日志 SSE 等页面不再整页加载，旧页面的监听器、轮询与长连接由生命周期管理器统一释放；`Permissions-Policy` 全站放行本域麦克风，软导航进入直播录音页也能正常取用麦克风。
* **无刷新切页后指南正文不显示**（`static/js/core/soft-nav.js`）：`importNode` / `innerHTML` 插入的 `<script>` 是惰性的，但加载器只按 `src` 判断是否已存在，导致 `marked` / `DOMPurify` 等被误判为已加载而未真正执行，正文渲染报 `marked is not defined`。现在为惰性脚本标记 `data-softnav-inert`，只复用真正执行过的脚本，再按顺序重新加载依赖后执行页面脚本。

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
