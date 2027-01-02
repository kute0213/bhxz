/* ============================================================
   无刷新切页（Soft Navigation）+ 首次加载开场动画
   —— 只替换 #page-content / 页面弹窗 / 页面脚本，导航与全局组件不重建。
   —— 任何异常都会回退为浏览器原生整页跳转。
   ============================================================ */
(function () {
    'use strict';

    /* ---------------- 开场加载动画 ---------------- */
    function initSiteLoader() {
        var el = document.getElementById('site-loader');
        if (!el) return;

        var started = Date.now();
        var finished = false;

        function finish() {
            if (finished) return;
            finished = true;
            if (typeof window.hideSiteLoader === 'function') {
                window.hideSiteLoader();
            } else {
                el.parentNode && el.parentNode.removeChild(el);
            }
        }

        function schedule() {
            setTimeout(finish, Math.max(0, 350 - (Date.now() - started)));
        }

        var loadDone = document.readyState === 'complete'
            ? Promise.resolve()
            : new Promise(function (resolve) {
                window.addEventListener('load', resolve, { once: true });
            });
        var fontsDone = (document.fonts && document.fonts.ready) ? document.fonts.ready : Promise.resolve();

        Promise.all([loadDone, fontsDone]).then(schedule);
        setTimeout(finish, 15000);
    }

    /* ---------------- 工具 ---------------- */
    var bar = document.getElementById('soft-nav-bar');
    var navigating = false;

    function setBar(state) {
        if (!bar) return;
        bar.classList.remove('is-loading', 'is-done');
        if (state === 'loading') bar.classList.add('is-loading');
        if (state === 'done') {
            bar.classList.add('is-done');
            setTimeout(function () { bar.classList.remove('is-done'); }, 360);
        }
    }

    function isSameOrigin(url) {
        return url.origin === location.origin;
    }

    // 只排除确实不能软导航的地址：退出登录、JSON 接口、后台下载、流媒体与站点图标；
    // 其它页面（含管理后台、直播、SSE）都由页面生命周期管理器负责清理旧资源。
    var BLOCKED_PATH = /^\/(?:logout(?:\/|$)|api(?:\/|$)|admin\/api(?:\/|$)|live\/stream(?:\/|$)|favicon(?:\/|$))/;
    var FILE_EXT = /\.(?:pdf|zip|rar|7z|gz|tar|mp3|mp4|m4a|wav|ogg|webp|png|jpe?g|gif|svg|ico|xml|txt|json|m3u8|ts|opus|webmanifest|woff2?|ttf|otf)$/i;

    function canSoftNavigate(link, url) {
        if (!isSameOrigin(url)) return false;
        if (link.target && link.target !== '_self') return false;
        if (link.hasAttribute('download')) return false;
        if (link.getAttribute('data-softnav') === 'off') return false;
        if (BLOCKED_PATH.test(url.pathname)) return false;
        if (FILE_EXT.test(url.pathname)) return false;
        if (url.hash && url.pathname === location.pathname && url.search === location.search) return false;
        return true;
    }

    function collectScripts(doc) {
        var list = [];
        ['#page-content', '#page-modals', '#page-captcha', '#page-extra-scripts'].forEach(function (sel) {
            var box = doc.querySelector(sel);
            if (!box) return;
            box.querySelectorAll('script').forEach(function (s) { list.push(s); });
        });
        return list;
    }

    function isJsScript(node) {
        var type = (node.getAttribute('type') || '').toLowerCase();
        return !type || type === 'text/javascript' || type === 'application/javascript' || type === 'module';
    }

    function loadStyleLinks(doc) {
        var existing = Array.prototype.map.call(document.querySelectorAll('link[rel="stylesheet"]'), function (l) { return l.href; });
        var tasks = [];
        doc.querySelectorAll('link[rel="stylesheet"][href]').forEach(function (link) {
            var href = new URL(link.getAttribute('href'), location.href).href;
            if (existing.indexOf(href) >= 0) return;
            tasks.push(new Promise(function (resolve) {
                var el = document.createElement('link');
                el.rel = 'stylesheet';
                el.href = href;
                el.onload = resolve;
                el.onerror = resolve;
                document.head.appendChild(el);
            }));
        });
        return Promise.all(tasks);
    }

    // 基础设施脚本只加载一次；页面组件每次切页都重新执行，
    // 因为 search.js 等组件需要在新的 DOM 上重新绑定事件。
    var GLOBAL_ASSET = /\/js\/(?:core\/(?:base|page-lifecycle|soft-nav)\.js|pages\/main\.js)(?:\?|$)/;

    function isGlobalAsset(src) {
        return GLOBAL_ASSET.test(src);
    }

    function loadScript(src) {
        return new Promise(function (resolve) {
            var el = document.createElement('script');
            el.src = src;
            el.async = false;
            el.setAttribute('data-softnav-loaded', '1');
            el.onload = resolve;
            el.onerror = resolve;
            document.body.appendChild(el);
        });
    }

    function loadPageComponents(doc) {
        // #page-scripts 是常驻容器（切页时不重建），因此其中的脚本必须在每次
        // 软导航后显式重新执行；内联脚本同样处理，避免未来页面组件静默失效。
        var box = doc.getElementById('page-scripts');
        if (!box) return Promise.resolve();
        var scripts = Array.prototype.slice.call(box.querySelectorAll('script'));
        return scripts.reduce(function (p, s) {
            return p.then(function () {
                var src = s.getAttribute('src');
                if (!src) {
                    var code = s.textContent;
                    if (code && code.trim()) {
                        try {
                            runInline(code, s.getAttribute('type'));
                        } catch (e) {
                            console.error('[soft-nav] 页面内联脚本执行失败', e);
                        }
                    }
                    return;
                }
                var abs = new URL(src, location.href).href;
                if (isGlobalAsset(abs)) return;
                return loadScript(abs);
            });
        }, Promise.resolve());
    }

    function runInline(code, type) {
        var el = document.createElement('script');
        if (type) el.type = type;
        el.textContent = code;
        document.body.appendChild(el);
        el.remove();
    }

    function executeScripts(doc) {
        var nodes = collectScripts(doc).filter(isJsScript);
        var origAdd = document.addEventListener;
        // 页面上一次注册的刷新函数不应带到新页面
        window.__pageRefresh = null;

        // 软导航后 document 已是加载完成状态，DOMContentLoaded 不会再次触发；
        // 这里临时接管注册，让页面脚本的 DOMContentLoaded 回调立即执行。
        document.addEventListener = function (type, fn, opts) {
            if (type === 'DOMContentLoaded' && typeof fn === 'function') {
                setTimeout(function () {
                    try { fn.call(document, new Event('DOMContentLoaded')); } catch (e) { console.error(e); }
                }, 0);
                return;
            }
            return origAdd.call(document, type, fn, opts);
        };

        function step(i) {
            if (i >= nodes.length) {
                document.addEventListener = origAdd;
                return Promise.resolve();
            }
            var node = nodes[i];
            var src = node.getAttribute('src');
            if (src) {
                var abs = new URL(src, location.href).href;
                if (isGlobalAsset(abs)) return step(i + 1);
                return loadScript(abs).then(function () { return step(i + 1); });
            }
            var code = node.textContent;
            if (code && code.trim()) {
                try { runInline(code, node.getAttribute('type')); } catch (e) { console.error('[soft-nav] 页面脚本执行失败', e); }
            }
            return step(i + 1);
        }

        return step(0).catch(function (err) {
            document.addEventListener = origAdd;
            console.error('[soft-nav] 脚本执行失败', err);
        });
    }

    function updateMeta(doc, url) {
        if (doc.title) document.title = doc.title;
        var desc = doc.querySelector('meta[name="description"]');
        var curDesc = document.querySelector('meta[name="description"]');
        if (desc && curDesc) curDesc.setAttribute('content', desc.getAttribute('content') || '');

        var canonical = doc.querySelector('link[rel="canonical"]');
        var curCanonical = document.querySelector('link[rel="canonical"]');
        if (canonical) {
            if (!curCanonical) {
                curCanonical = document.createElement('link');
                curCanonical.rel = 'canonical';
                document.head.appendChild(curCanonical);
            }
            curCanonical.href = canonical.href;
        } else if (curCanonical) {
            curCanonical.remove();
        }

        var ogUrl = document.querySelector('meta[property="og:url"]');
        if (ogUrl) ogUrl.setAttribute('content', url);
    }

    function updateNav(doc) {
        var activeMap = {};
        doc.querySelectorAll('nav a[href]').forEach(function (a) {
            activeMap[new URL(a.href, location.href).pathname] = a.classList.contains('active');
        });
        document.querySelectorAll('nav a[href]').forEach(function (a) {
            var path = new URL(a.href, location.href).pathname;
            if (Object.prototype.hasOwnProperty.call(activeMap, path)) {
                a.classList.toggle('active', !!activeMap[path]);
            }
        });
    }

    function closeTransientUi() {
        if (typeof window.closeMobileMenu === 'function') {
            try { window.closeMobileMenu(); } catch (e) {}
        }
        document.querySelectorAll('.custom-select.is-open').forEach(function (el) {
            if (typeof window.closeSelect === 'function') {
                window.closeSelect(el);
                return;
            }
            el.classList.remove('is-open');
            var t = el.querySelector('[data-trigger]');
            if (t) t.setAttribute('aria-expanded', 'false');
        });
        document.body.classList.remove('modal-open');
    }

    function reinitPage() {
        if (typeof window.initScrollAnimations === 'function') {
            try { window.initScrollAnimations(); } catch (e) {}
        }
        if (typeof window.initSmoothScroll === 'function') {
            try { window.initSmoothScroll(); } catch (e) {}
        }
        if (typeof window.initStaggerReveal === 'function') {
            try { window.initStaggerReveal(); } catch (e) {}
        }
        if (typeof window.initTextReveal === 'function') {
            try { window.initTextReveal(); } catch (e) {}
        }
        if (typeof window.initParallax === 'function') {
            try { window.initParallax(); } catch (e) {}
        }
        if (window.lucide && typeof window.lucide.createIcons === 'function') {
            try { window.lucide.createIcons(); } catch (e) {}
        }
    }

    function swapContainers(doc) {
        var newMain = doc.getElementById('page-content');
        var curMain = document.getElementById('page-content');
        if (!newMain || !curMain) return false;
        var imported = document.importNode(newMain, true);
        curMain.replaceWith(imported);

        ['page-styles', 'page-modals', 'page-captcha'].forEach(function (id) {
            var next = doc.getElementById(id);
            var cur = document.getElementById(id);
            if (!next || !cur) return;
            cur.innerHTML = next.innerHTML;
        });
        return true;
    }

    function navigate(url, push, hash) {
        if (navigating) return;
        navigating = true;
        // 先释放旧页面创建的所有页面级资源：定时器、监听、轮询、SSE、麦克风等
        if (window.pageLifecycle && typeof window.pageLifecycle.dispose === 'function') {
            window.pageLifecycle.dispose();
        }
        setBar('loading');

        fetch(url, {
            method: 'GET',
            credentials: 'same-origin',
            headers: { 'Accept': 'text/html', 'X-Soft-Nav': '1' }
        })
        .then(function (res) {
            if (!res.ok) throw new Error('HTTP ' + res.status);
            var ct = res.headers.get('content-type') || '';
            if (ct.indexOf('text/html') < 0) throw new Error('非 HTML 响应');
            return res.text().then(function (html) { return { html: html, finalUrl: res.url || url }; });
        })
        .then(function (payload) {
            var doc = new DOMParser().parseFromString(payload.html, 'text/html');
            if (!doc.getElementById('page-content')) throw new Error('缺少内容容器');
            return loadStyleLinks(doc)
                .then(function () {
                    if (!swapContainers(doc)) throw new Error('容器替换失败');
                    return loadPageComponents(doc);
                })
                .then(function () {
                    return executeScripts(doc).then(function () {
                        updateMeta(doc, payload.finalUrl);
                        updateNav(doc);
                        closeTransientUi();
                        reinitPage();
                        if (push) history.pushState({ softNav: true }, '', payload.finalUrl);
                        if (hash) {
                            var target = document.getElementById(hash.replace(/^#/, ''));
                            if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            else window.scrollTo(0, 0);
                        } else {
                            window.scrollTo(0, 0);
                        }
                        setBar('done');
                    });
                });
        })
        .catch(function (err) {
            console.warn('[soft-nav] 回退整页跳转：', err && err.message);
            window.location.href = url;
        })
        .finally(function () {
            navigating = false;
        });
    }

    /* ---------------- 事件绑定 ---------------- */
    document.addEventListener('click', function (e) {
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        var link = e.target.closest('a[href]');
        if (!link) return;
        var href = link.getAttribute('href');
        if (!href || href.charAt(0) === '#') return;

        var url;
        try { url = new URL(link.href, location.href); } catch (err) { return; }
        if (!canSoftNavigate(link, url)) return;

        if (url.pathname === location.pathname && url.search === location.search) {
            e.preventDefault();
            window.scrollTo({ top: 0, behavior: 'smooth' });
            return;
        }

        e.preventDefault();
        navigate(url.href, true, url.hash);
    });

    /**
     * 供页面脚本调用的软导航入口：写操作成功后跳转内部页面时用它，
     * 不要用 location.href（会整页重新加载）。
     */
    window.softNavigate = function (url, options) {
        if (!url) return false;
        var target;
        try { target = new URL(url, location.href); } catch (err) { return false; }
        var sameOrigin = target.origin === location.origin;
        var isHtml = /^\/(?!api\/|admin\/api\/|live\/stream|sitemap\.xml|robots\.txt|uploads\/).*/.test(target.pathname);
        if (!sameOrigin || !isHtml) {
            window.location.href = target.href;
            return false;
        }
        if (target.pathname === location.pathname && target.search === location.search) {
            window.scrollTo({ top: 0, behavior: 'smooth' });
            return true;
        }
        navigate(target.href, !(options && options.replace), target.hash);
        return true;
    };

    window.addEventListener('popstate', function () {
        navigate(location.href, false, location.hash);
    });

    // 首次完整加载也写入 state，保证后续后退使用软导航
    try { history.replaceState({ softNav: true }, '', location.href); } catch (e) {}

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initSiteLoader);
    } else {
        initSiteLoader();
    }
})();
