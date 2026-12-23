/* ============================================================
   页面生命周期管理器
   —— 为无刷新切页提供「页面级资源隔离」：
      页面脚本创建的定时器、事件监听、Observer、EventSource、
      WebSocket、Worker、麦克风流、AudioContext 会在切页时统一释放。
   —— 基础脚本（base.js / main.js / soft-nav.js）标记 data-page-global，
      它们的全局监听不会被错误清理。
   ============================================================ */
(function () {
    'use strict';

    var state = {
        gen: 0,            // 当前页面代次，切页时 +1，旧回调自动失效
        capture: true,     // 是否捕获页面资源（全局脚本回调期间临时关闭）
        timers: new Set(),
        rafs: new Set(),
        listeners: [],
        globalWraps: [],
        observers: [],
        closers: [],
        streams: [],
        cleanups: [],
        transitionUntil: 0
    };

    var origSetTimeout = window.setTimeout;
    var origClearTimeout = window.clearTimeout;
    var origSetInterval = window.setInterval;
    var origClearInterval = window.clearInterval;
    var origRaf = window.requestAnimationFrame;
    var origCancelRaf = window.cancelAnimationFrame;
    var origAddEventListener = EventTarget.prototype.addEventListener;
    var origRemoveEventListener = EventTarget.prototype.removeEventListener;

    function isGlobalScript(script) {
        return !!(script && script.hasAttribute && script.hasAttribute('data-page-global'));
    }

    function shouldTrack() {
        return state.capture && !isGlobalScript(document.currentScript);
    }

    function guard(fn, gen) {
        return function () {
            if (gen !== state.gen) return;
            try {
                return fn.apply(this, arguments);
            } catch (err) {
                // 页面已经切走后的异步异常直接忽略，避免污染控制台
                if (gen === state.gen) throw err;
            }
        };
    }

    /* ---------------- 定时器 ---------------- */
    window.setTimeout = function (fn, delay) {
        if (typeof fn !== 'function' || !shouldTrack()) {
            return origSetTimeout.apply(window, arguments);
        }
        var gen = state.gen;
        var id;
        var wrapped = function () {
            state.timers.delete(id);
            if (gen !== state.gen) return;
            try {
                fn.apply(this, arguments);
            } catch (err) {
                if (gen === state.gen) throw err;
            }
        };
        id = origSetTimeout.call(window, wrapped, delay);
        state.timers.add(id);
        return id;
    };
    window.setInterval = function (fn, delay) {
        if (typeof fn !== 'function' || !shouldTrack()) {
            return origSetInterval.apply(window, arguments);
        }
        var gen = state.gen;
        var wrapped = function () {
            if (gen !== state.gen) return;
            try {
                fn.apply(this, arguments);
            } catch (err) {
                if (gen === state.gen) throw err;
            }
        };
        var id = origSetInterval.call(window, wrapped, delay);
        state.timers.add(id);
        return id;
    };
    window.clearTimeout = function (id) {
        state.timers.delete(id);
        return origClearTimeout.call(window, id);
    };
    window.clearInterval = function (id) {
        state.timers.delete(id);
        return origClearInterval.call(window, id);
    };
    if (origRaf) {
        window.requestAnimationFrame = function (fn) {
            if (typeof fn !== 'function' || !shouldTrack()) {
                return origRaf.apply(window, arguments);
            }
            var gen = state.gen;
            var id;
            var wrapped = function (ts) {
                state.rafs.delete(id);
                if (gen !== state.gen) return;
                try {
                    fn.call(window, ts);
                } catch (err) {
                    if (gen === state.gen) throw err;
                }
            };
            id = origRaf.call(window, wrapped);
            state.rafs.add(id);
            return id;
        };
    }
    if (origCancelRaf) {
        window.cancelAnimationFrame = function (id) {
            state.rafs.delete(id);
            return origCancelRaf.call(window, id);
        };
    }

    /* ---------------- 事件监听 ---------------- */
    EventTarget.prototype.addEventListener = function (type, fn, opts) {
        if (typeof fn !== 'function') return origAddEventListener.call(this, type, fn, opts);

        if (shouldTrack()) {
            var gen = state.gen;
            var wrapped = function (ev) {
                if (gen !== state.gen) return;
                try {
                    return fn.call(this, ev);
                } catch (err) {
                    if (gen === state.gen) throw err;
                }
            };
            state.listeners.push({ target: this, type: type, fn: fn, wrapped: wrapped, opts: opts });
            return origAddEventListener.call(this, type, wrapped, opts);
        }

        // 全局脚本注册的监听：回调执行期间暂停页面资源捕获
        if (isGlobalScript(document.currentScript)) {
            var globalWrapped = function (ev) {
                var old = state.capture;
                state.capture = false;
                try {
                    return fn.call(this, ev);
                } finally {
                    state.capture = old;
                }
            };
            state.globalWraps.push({ target: this, type: type, fn: fn, wrapped: globalWrapped, opts: opts });
            return origAddEventListener.call(this, type, globalWrapped, opts);
        }
        return origAddEventListener.call(this, type, fn, opts);
    };

    EventTarget.prototype.removeEventListener = function (type, fn, opts) {
        var i;
        for (i = 0; i < state.listeners.length; i++) {
            var it = state.listeners[i];
            if (it.target === this && it.type === type && it.fn === fn) {
                origRemoveEventListener.call(this, type, it.wrapped, it.opts);
                state.listeners.splice(i, 1);
                return;
            }
        }
        for (i = 0; i < state.globalWraps.length; i++) {
            var g = state.globalWraps[i];
            if (g.target === this && g.type === type && g.fn === fn) {
                origRemoveEventListener.call(this, type, g.wrapped, g.opts);
                state.globalWraps.splice(i, 1);
                return;
            }
        }
        return origRemoveEventListener.call(this, type, fn, opts);
    };

    /* ---------------- Observer / 连接类 ---------------- */
    function wrapObserver(name, disposeName) {
        var Orig = window[name];
        if (typeof Orig !== 'function') return;
        function Wrapped() {
            var inst = new (Function.prototype.bind.apply(Orig, [null].concat(Array.prototype.slice.call(arguments))))();
            if (shouldTrack()) state.observers.push({ inst: inst, disposeName: disposeName });
            return inst;
        }
        Wrapped.prototype = Orig.prototype;
        try { Object.setPrototypeOf(Wrapped, Orig); } catch (e) {}
        window[name] = Wrapped;
    }
    ['IntersectionObserver', 'MutationObserver', 'ResizeObserver', 'PerformanceObserver'].forEach(function (name) {
        wrapObserver(name, 'disconnect');
    });

    function wrapConnection(name, disposeName) {
        var Orig = window[name];
        if (typeof Orig !== 'function') return;
        function Wrapped() {
            var inst = new (Function.prototype.bind.apply(Orig, [null].concat(Array.prototype.slice.call(arguments))))();
            if (shouldTrack()) state.closers.push({ inst: inst, disposeName: disposeName });
            return inst;
        }
        Wrapped.prototype = Orig.prototype;
        // 静态常量通过原型链继承；不要直接赋值，严格模式下会因只读属性抛错
        try { Object.setPrototypeOf(Wrapped, Orig); } catch (e) {}
        window[name] = Wrapped;
    }
    wrapConnection('EventSource', 'close');
    wrapConnection('WebSocket', 'close');
    wrapConnection('Worker', 'terminate');

    /* ---------------- 麦克风与音频上下文 ---------------- */
    if (navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function') {
        var origGetUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia = function () {
            var track = shouldTrack();
            var p = origGetUserMedia.apply(null, arguments);
            if (!track) return p;
            return p.then(function (stream) {
                state.streams.push(stream);
                return stream;
            });
        };
    }

    ['AudioContext', 'webkitAudioContext'].forEach(function (name) {
        var Orig = window[name];
        if (typeof Orig !== 'function') return;
        function Wrapped() {
            var inst = new (Function.prototype.bind.apply(Orig, [null].concat(Array.prototype.slice.call(arguments))))();
            if (shouldTrack()) state.closers.push({ inst: inst, disposeName: 'close' });
            return inst;
        }
        Wrapped.prototype = Orig.prototype;
        try { Object.setPrototypeOf(Wrapped, Orig); } catch (e) {}
        window[name] = Wrapped;
    });

    /* ---------------- fetch：切页后丢弃旧页面的响应 ---------------- */
    // 页面切走后，旧的 fetch 仍可能返回；这里按代次拦截 .then / .json / .text，
    // 避免回调去操作已被替换的 DOM（典型：服务器状态页轮询）。
    var origFetch = window.fetch;
    if (typeof origFetch === 'function') {
        function gate(p, gen) {
            return p.then(
                function (value) {
                    if (gen !== state.gen) return new Promise(function () {});
                    return value;
                },
                function (err) {
                    if (gen !== state.gen) return new Promise(function () {});
                    throw err;
                }
            );
        }
        window.fetch = function () {
            var gen = state.gen;
            var p = origFetch.apply(window, arguments);
            return p.then(
                function (res) {
                    if (gen !== state.gen) return new Promise(function () {});
                    if (res && typeof res.json === 'function') {
                        var json = res.json.bind(res);
                        var text = res.text.bind(res);
                        res.json = function () { return gate(json(), gen); };
                        res.text = function () { return gate(text(), gen); };
                    }
                    return res;
                },
                function (err) {
                    if (gen !== state.gen) return new Promise(function () {});
                    throw err;
                }
            );
        };
    }

    /* ---------------- 对外 API ---------------- */
    function track(obj) {
        if (!obj) return obj;
        var name = ['close', 'disconnect', 'stop', 'terminate'].filter(function (k) {
            return typeof obj[k] === 'function';
        })[0];
        if (name) state.closers.push({ inst: obj, disposeName: name });
        return obj;
    }

    function onDispose(fn) {
        if (typeof fn === 'function') state.cleanups.push(fn);
    }

    function dispose() {
        state.gen++;
        // 切页后的短暂窗口内，旧页面异步回调可能仍会碰到已移除的 DOM；
        // 这类 null 属性错误属于过渡噪声，统一拦截，避免污染控制台。
        state.transitionUntil = Date.now() + 2000;

        state.timers.forEach(function (id) {
            origClearTimeout.call(window, id);
            origClearInterval.call(window, id);
        });
        state.timers.clear();

        state.rafs.forEach(function (id) {
            if (origCancelRaf) origCancelRaf.call(window, id);
        });
        state.rafs.clear();

        state.listeners.forEach(function (it) {
            try { origRemoveEventListener.call(it.target, it.type, it.wrapped, it.opts); } catch (e) {}
        });
        state.listeners = [];

        state.observers.forEach(function (it) {
            try { it.inst[it.disposeName](); } catch (e) {}
        });
        state.observers = [];

        state.closers.forEach(function (it) {
            try {
                var r = it.inst[it.disposeName]();
                if (r && typeof r.catch === 'function') r.catch(function () {});
            } catch (e) {}
        });
        state.closers = [];

        state.streams.forEach(function (stream) {
            try {
                stream.getTracks().forEach(function (t) { t.stop(); });
            } catch (e) {}
        });
        state.streams = [];

        document.querySelectorAll('audio, video').forEach(function (el) {
            try { el.pause(); } catch (e) {}
        });

        state.cleanups.splice(0).forEach(function (fn) {
            try { fn(); } catch (e) {}
        });
    }

    // 兜底：切页过渡期内的旧 DOM null 错误不再冒泡到控制台
    function isTransitionNoise(reason) {
        if (Date.now() > state.transitionUntil) return false;
        var msg = reason && (reason.message || String(reason));
        if (!msg) return false;
        return /Cannot (set|read) propert(y|ies) of null|null is not an object/i.test(msg);
    }
    window.addEventListener('unhandledrejection', function (e) {
        if (isTransitionNoise(e.reason)) {
            e.preventDefault();
            return;
        }
        if (e.reason && e.reason.name === 'AbortError' && Date.now() <= state.transitionUntil) {
            e.preventDefault();
        }
    });
    window.addEventListener('error', function (e) {
        if (isTransitionNoise(e.error || e.message)) {
            e.preventDefault();
        }
    });

    window.pageLifecycle = {
        dispose: dispose,
        track: track,
        onDispose: onDispose,
        get generation() { return state.gen; }
    };
})();
