// 滨海小镇 - 基础脚本
// 功能：图标初始化、密码强度、移动端菜单、页面过渡、附件上传、弹窗、Toast、验证码、代码复制等

// 安全初始化 lucide 图标
function initLucideIcons() {
    if (typeof lucide !== 'undefined' && lucide.createIcons) {
        try { lucide.createIcons(); } catch (_) {}
    }
}
initLucideIcons();
// 兜底：若图标库因网络/缓存原因晚于本脚本执行，DOM 就绪后再补一次
document.addEventListener('DOMContentLoaded', initLucideIcons);

// 直播 URL 模板替换：模板以 id=0 生成（如 /api/live/0/status、/live/rec/0），
// 统一在这里替换，避免各页面各写一份 replace 逻辑（末尾无斜杠时替换失败会跳到 /0）。
window.channelUrl = function (tpl, id) {
    return String(tpl).replace(/\/0(\/|$)/, '/' + id + '$1');
};

// 页面数据统一刷新入口：
// 业务页面通过 window.registerPageRefresh(fn) 注册「重新拉取接口并刷新 DOM」的函数；
// 通用 admin-action 处理器在操作成功后会自动调用，页面无需手动刷新。
window.registerPageRefresh = function (fn) {
    if (typeof fn === 'function') window.__pageRefresh = fn;
};
window.refreshPageData = function (detail) {
    if (typeof window.__pageRefresh !== 'function') return false;
    try {
        window.__pageRefresh(detail || {});
        return true;
    } catch (err) {
        console.error('[refreshPageData]', err);
        return false;
    }
};

// 同步全站头部的用户名 / 头像（修改用户名、上传或删除头像后调用）
window.updateHeaderUser = function (data) {
    data = data || {};
    if (data.username) {
        document.querySelectorAll('[data-header-username]').forEach(function (el) {
            el.textContent = data.username;
        });
        document.querySelectorAll('[data-header-avatar]').forEach(function (el) {
            if (el.tagName !== 'IMG') el.textContent = data.username.slice(0, 1);
        });
    }
    if (!Object.prototype.hasOwnProperty.call(data, 'avatar_url')) return;
    var url = data.avatar_url || '';
    document.querySelectorAll('[data-header-avatar]').forEach(function (slot) {
        var base = slot.getAttribute('data-avatar-base') || '';
        var text = slot.getAttribute('data-avatar-text') || '';
        var el;
        if (url) {
            el = document.createElement('img');
            el.src = url + (url.indexOf('?') >= 0 ? '&' : '?') + 't=' + Date.now();
            el.alt = (data.username || '用户') + '的头像';
            el.className = base + ' object-cover border border-gold-400/30';
        } else {
            el = document.createElement('div');
            el.textContent = (data.username || '?').slice(0, 1);
            el.className = base + (text ? ' ' + text : '') + ' bg-gold-400/20 flex items-center justify-center font-bold text-gold-400';
        }
        el.setAttribute('data-header-avatar', '');
        el.setAttribute('data-avatar-base', base);
        if (text) el.setAttribute('data-avatar-text', text);
        slot.replaceWith(el);
    });
};

// 密码策略：与 core/shared/validation.validate_password_strength 规则保持一致
// 规则：长度 8-30 位；必须同时包含大写字母、小写字母、数字、特殊字符；拒绝常见弱密码
var PasswordPolicy = (function() {
    var MIN_LENGTH = 8;
    var MAX_LENGTH = 30;
    // 常见弱密码（仅用于前端即时提示，完整弱密码库以后端为准）
    var WEAK_PASSWORDS = {
        'password': 1, 'password1': 1, 'password123': 1, 'passw0rd': 1,
        'admin': 1, 'admin123': 1, 'admin1234': 1, 'adminadmin': 1,
        'root1234': 1, 'rootroot': 1, 'manager': 1, 'guest123': 1,
        'test1234': 1, 'testtest': 1, 'temp1234': 1, 'default': 1,
        'iloveyou': 1, 'sunshine': 1, 'princess': 1, 'dragon': 1,
        'monkey': 1, 'football': 1, 'baseball': 1, 'welcome': 1,
        'master': 1, 'shadow': 1, 'killer': 1, 'superman': 1, 'batman': 1,
        'qwerty123': 1, 'qwertyuiop': 1, '1q2w3e4r': 1, '1qaz2wsx': 1,
        'qwe123': 1, 'qweasd': 1, 'a1b2c3d4': 1, 'abcd1234': 1,
        'password!': 1, 'p@ssw0rd': 1, 'minecraft': 1, 'minecraft123': 1
    };

    // 连续递增/递减序列（如 abcdefg、1234567）
    function isSequential(s) {
        if (s.length < 4) return false;
        var asc = true, desc = true;
        for (var i = 1; i < s.length; i++) {
            var diff = s.charCodeAt(i) - s.charCodeAt(i - 1);
            if (diff !== 1) asc = false;
            if (diff !== -1) desc = false;
            if (!asc && !desc) return false;
        }
        return /^[A-Za-z0-9]+$/.test(s);
    }

    function isWeak(password) {
        var s = (password || '').trim().toLowerCase();
        if (!s) return false;
        if (Object.prototype.hasOwnProperty.call(WEAK_PASSWORDS, s)) return true;
        if (s.length >= 4) {
            var first = s.charAt(0), allSame = true;
            for (var i = 1; i < s.length; i++) {
                if (s.charAt(i) !== first) { allSame = false; break; }
            }
            if (allSame) return true;
        }
        return isSequential(s);
    }

    // 返回 { valid, missing: [...], level, empty }
    function validate(password) {
        var pw = password || '';
        if (!pw) {
            return { valid: false, empty: true, level: 0, missing: ['请输入密码'] };
        }
        var missing = [];
        if (pw.length < MIN_LENGTH) missing.push('至少 ' + MIN_LENGTH + ' 位');
        if (pw.length > MAX_LENGTH) missing.push('不超过 ' + MAX_LENGTH + ' 位');
        if (!/[A-Z]/.test(pw)) missing.push('大写字母');
        if (!/[a-z]/.test(pw)) missing.push('小写字母');
        if (!/\d/.test(pw)) missing.push('数字');
        if (!/[^A-Za-z0-9]/.test(pw)) missing.push('特殊字符');
        if (isWeak(pw)) missing.push('不要使用常见弱密码');

        var hasMixedCase = /[a-z]/.test(pw) && /[A-Z]/.test(pw);
        var hasNumber = /\d/.test(pw);
        var hasSymbol = /[^A-Za-z0-9]/.test(pw);
        var level = 1;
        if (pw.length >= MIN_LENGTH && hasMixedCase) {
            level = 2;
            if (hasNumber || hasSymbol) level = 3;
            if (pw.length >= 12 && hasNumber && hasSymbol && hasMixedCase) level = 4;
        }

        return { valid: missing.length === 0, empty: false, level: level, missing: missing };
    }

    return { MIN_LENGTH: MIN_LENGTH, MAX_LENGTH: MAX_LENGTH, validate: validate, isWeak: isWeak };
})();

// 密码强度展示：输入时实时检测，并列出尚未满足的规则
(function initPasswordStrengthIndicators() {
    document.querySelectorAll('input[data-password-strength]').forEach(function(input) {
        if (input.dataset.strengthInitialized === 'true') return;
        input.dataset.strengthInitialized = 'true';

        var indicator = document.createElement('div');
        indicator.className = 'password-strength';
        indicator.dataset.level = '0';
        indicator.setAttribute('aria-live', 'polite');
        indicator.innerHTML =
            '<div class="password-strength-bars" aria-hidden="true">' +
                '<span class="password-strength-bar"></span>'.repeat(4) +
            '</div>' +
            '<div class="password-strength-meta">' +
                '<span class="password-strength-label">密码强度：未输入</span>' +
                '<span class="password-strength-hint">至少 8 位，含大小写字母、数字和特殊字符</span>' +
            '</div>';
        input.insertAdjacentElement('afterend', indicator);

        var label = indicator.querySelector('.password-strength-label');
        var hint = indicator.querySelector('.password-strength-hint');

        function updateStrength() {
            var result = PasswordPolicy.validate(input.value || '');
            input.setCustomValidity(result.valid || result.empty ? '' : result.missing.join('、'));
            if (result.empty) {
                indicator.dataset.level = '0';
                label.textContent = '密码强度：未输入';
                hint.textContent = '至少 8 位，含大小写字母、数字和特殊字符';
                return;
            }

            var labels = ['', '弱', '一般', '中等', '强'];
            indicator.dataset.level = String(result.level);
            label.textContent = '密码强度：' + labels[result.level];
            hint.textContent = result.valid
                ? (result.level < 4 ? '密码符合要求，可再增强强度' : '密码强度良好')
                : '还需：' + result.missing.join('、');
        }

        input.addEventListener('input', updateStrength);
        updateStrength();
    });
})();

// 确认密码实时一致性检测：data-password-confirm="选择器"
(function initPasswordConfirmChecks() {
    document.querySelectorAll('input[data-password-confirm]').forEach(function(confirmInput) {
        if (confirmInput.dataset.confirmInitialized === 'true') return;
        confirmInput.dataset.confirmInitialized = 'true';

        var target = document.querySelector(confirmInput.getAttribute('data-password-confirm'));
        if (!target) return;

        var hint = document.createElement('p');
        hint.className = 'mt-2 text-xs min-h-[1rem] text-cream/50';
        hint.setAttribute('aria-live', 'polite');
        confirmInput.insertAdjacentElement('afterend', hint);

        function updateMatch() {
            var value = confirmInput.value || '';
            if (!value) {
                hint.textContent = '';
                hint.className = 'mt-2 text-xs min-h-[1rem] text-cream/50';
                confirmInput.setCustomValidity('');
                return;
            }
            if (value === (target.value || '')) {
                hint.textContent = '两次输入的密码一致';
                hint.className = 'mt-2 text-xs min-h-[1rem] text-green-400';
                confirmInput.setCustomValidity('');
            } else {
                hint.textContent = '两次输入的密码不一致';
                hint.className = 'mt-2 text-xs min-h-[1rem] text-red-400';
                confirmInput.setCustomValidity('两次输入的密码不一致');
            }
        }

        confirmInput.addEventListener('input', updateMatch);
        target.addEventListener('input', updateMatch);
        updateMatch();
    });
})();

// 移动端菜单控制：打开/关闭侧边菜单，ESC 键关闭
var mobileMenuBtn = document.getElementById('mobile-menu-btn');
var mobileCloseBtn = document.getElementById('mobile-close-btn');
var mobileMenu = document.getElementById('mobile-menu');
var mobileOverlay = document.getElementById('mobile-overlay');

function openMobileMenu() {
    mobileMenu.classList.add('active');
    mobileOverlay.classList.add('active');
    if (mobileMenuBtn) mobileMenuBtn.setAttribute('aria-expanded', 'true');
    document.body.style.overflow = 'hidden';
}

function closeMobileMenu() {
    mobileMenu.classList.remove('active');
    mobileOverlay.classList.remove('active');
    if (mobileMenuBtn) mobileMenuBtn.setAttribute('aria-expanded', 'false');
    document.body.style.overflow = '';
}

if (mobileMenuBtn) {
    mobileMenuBtn.addEventListener('click', openMobileMenu);
}
if (mobileCloseBtn) {
    mobileCloseBtn.addEventListener('click', closeMobileMenu);
}
if (mobileOverlay) {
    mobileOverlay.addEventListener('click', closeMobileMenu);
}

// 点击移动菜单中的链接后关闭菜单
document.querySelectorAll('#mobile-menu a').forEach(function (link) {
    link.addEventListener('click', closeMobileMenu);
});

// ESC 键关闭菜单
document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
        closeMobileMenu();
    }
});

// 页面加载/跳转过渡动画：捕获站内链接点击，添加离场动画后跳转
(function () {
    try {
        var pageContent = document.querySelector('main.page-content');

    // 页面加载完成时触发入场动画
    function triggerEnter() {
        if (pageContent) {
            requestAnimationFrame(function () {
                pageContent.classList.add('page-ready');
            });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', triggerEnter);
    } else {
        triggerEnter();
    }

    // 站内跳转统一交给 soft-nav.js 处理（无刷新切页）；
    // 若该脚本不可用，浏览器按原生方式整页跳转。

    // 浏览器前进/后退可能直接恢复离场时的页面快照，必须先清理离场状态。
    window.addEventListener('pageshow', function (e) {
        document.body.classList.remove('page-leaving');
        if (pageContent) {
            pageContent.classList.remove('page-ready');
            requestAnimationFrame(function () {
                pageContent.classList.add('page-ready');
            });
        }
    });
} catch (e) {
    console.error('页面过渡动画初始化失败:', e);
    // 捕获异常后直接显示页面
    var pc = document.querySelector('main.page-content');
    if (pc) {
        pc.style.opacity = '1';
        pc.style.transform = 'translateY(0)';
        pc.classList.add('page-ready');
    }
}
})();

// 附件上传进度条：监听 multipart/form-data 表单提交，显示上传进度
(function initUploadProgress() {
    document.addEventListener('submit', function (e) {
        var form = e.target;
        if (!form || !form.enctype || form.enctype.toLowerCase() !== 'multipart/form-data') return;
        if (form.dataset.uploadManaged === 'true') return;

        var fileInputs = form.querySelectorAll('input[type="file"]');
        var hasFiles = false;
        fileInputs.forEach(function (input) {
            if (input.files && input.files.length > 0) hasFiles = true;
        });
        if (!hasFiles) return;

        // 找到或创建进度条
        var wrapper = form.querySelector('.upload-progress-wrapper');
        if (!wrapper) {
            wrapper = document.createElement('div');
            wrapper.className = 'upload-progress-wrapper';
            wrapper.innerHTML = '<div class="progress-track md"><div class="progress-fill purple"></div></div><div class="upload-progress-text"><span class="upload-percent">0%</span><span class="upload-status">上传中...</span></div>';
            var submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
            if (submitBtn && submitBtn.parentElement) {
                submitBtn.parentElement.insertBefore(wrapper, submitBtn.nextSibling);
            } else {
                form.appendChild(wrapper);
            }
        }
        var fill = wrapper.querySelector('.progress-fill');
        var percentEl = wrapper.querySelector('.upload-percent');
        var statusEl = wrapper.querySelector('.upload-status');
        var submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');

        wrapper.classList.add('active');
        fill.style.width = '0%';
        percentEl.textContent = '0%';
        statusEl.textContent = '上传中...';
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.style.opacity = '0.6';
        }

        e.preventDefault();
        e.stopPropagation();

        var formData = new FormData(form);
        var xhr = new XMLHttpRequest();

        xhr.upload.addEventListener('progress', function (ev) {
            if (ev.lengthComputable) {
                var pct = Math.round((ev.loaded / ev.total) * 100);
                fill.style.width = pct + '%';
                percentEl.textContent = pct + '%';
                if (pct >= 100) {
                    statusEl.textContent = '处理中...';
                }
            }
        });

        xhr.addEventListener('load', function () {
            fill.style.width = '100%';
            percentEl.textContent = '100%';
            statusEl.textContent = '完成';
            // 延迟后跟随重定向（走软导航，避免整页重新加载）
            setTimeout(function () {
                var target = xhr.getResponseHeader('X-Redirect');
                if (!target) return;
                if (window.softNavigate) window.softNavigate(target);
                else window.location.href = target;
            }, 300);
        });

        xhr.addEventListener('error', function () {
            statusEl.textContent = '上传失败';
            fill.className = 'progress-fill red';
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.style.opacity = '';
            }
            setTimeout(function () {
                wrapper.classList.remove('active');
                fill.className = 'progress-fill purple';
            }, 2000);
        });

        xhr.addEventListener('abort', function () {
            statusEl.textContent = '已取消';
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.style.opacity = '';
            }
        });

        xhr.open(form.method.toUpperCase(), form.action, true);
        xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
        xhr.send(formData);
    }, true);
})();

// 统一弹窗滚动锁
// 任何 .modal-overlay.open / .modal-overlay.active（CustomModal 与页面级弹窗）
// 出现时锁定 html/body 滚动，避免鼠标滚轮穿透滚动背后的页面。
// 页面级弹窗可能通过 class 或内联 style 切换显示，故同时监听 class 与 style。
var syncModalScrollLock = (function () {
    var scheduled = false;

    function sync() {
        var hasOpen = !!document.querySelector('.modal-overlay.open, .modal-overlay.active');
        document.documentElement.classList.toggle('modal-open', hasOpen);
        document.body.classList.toggle('modal-open', hasOpen);
    }

    function schedule() {
        if (scheduled) return;
        scheduled = true;
        requestAnimationFrame(function () {
            scheduled = false;
            sync();
        });
    }

    if (document.body) {
        new MutationObserver(schedule).observe(document.body, {
            subtree: true,
            childList: true,
            attributes: true,
            attributeFilter: ['class', 'style'],
        });
    }

    // 滚轮兜底：弹窗打开时，遮罩空白区域的滚轮事件直接拦截；
    // 弹窗内容区自身可滚动时允许滚动，overscroll-behavior: contain 负责阻止滚动链。
    document.addEventListener('wheel', function (e) {
        if (!document.body.classList.contains('modal-open')) return;
        var target = e.target;
        if (target && target.closest && target.closest('.modal-box')) return;
        e.preventDefault();
    }, { passive: false });

    document.addEventListener('DOMContentLoaded', sync);
    if (document.readyState !== 'loading') sync();

    window.syncModalScrollLock = sync;
    return sync;
})();

// 自定义弹窗系统（alert / confirm / prompt 模式）
var CustomModal = (function () {
    var modal = document.getElementById('custom-modal');
    var modalBox = document.getElementById('modal-box');
    var modalIcon = document.getElementById('modal-icon');
    var modalTitle = document.getElementById('modal-title');
    var modalBody = document.getElementById('modal-body');
    var modalFooter = document.getElementById('modal-footer');
    var modalInputWrap = document.getElementById('modal-input-wrap');
    var modalInput = document.getElementById('modal-input');
    var cancelBtn = document.getElementById('modal-cancel-btn');
    var confirmBtn = document.getElementById('modal-confirm-btn');

    var currentCallback = null;
    var currentTrigger = null;
    var triggerRect = null;
    var pendingResolve = null;
    var currentShowInput = false;

    // options 简写：直接传字符串作为标题（如 confirm('...', '确认清空')）
    function normalizeOptions(options) {
        if (typeof options === 'string') {
            return { title: options };
        }
        return options || {};
    }

    function setIcon(type) {
        var iconMap = {
            'warning': 'alert-triangle',
            'info': 'info',
            'success': 'check-circle',
            'error': 'x-circle',
            'question': 'help-circle'
        };
        var iconName = iconMap[type] || 'info';
        modalIcon.className = 'modal-icon ' + type;
        modalIcon.innerHTML = '<i data-lucide="' + iconName + '" class="w-5 h-5"></i>';
        if (typeof lucide !== 'undefined' && lucide.createIcons) {
            try { lucide.createIcons({ root: modalIcon }); } catch (_) {}
        }
    }

    function open(options) {
        options = options || {};
        var title = options.title || '提示';
        var content = options.content || '';
        var type = options.type || 'info';
        var showCancel = options.showCancel !== false;
        var confirmText = options.confirmText || '确定';
        var cancelText = options.cancelText || '取消';
        var callback = options.callback || null;
        var trigger = options.trigger || null;
        var showInput = !!options.showInput;
        var inputValue = options.inputValue != null ? String(options.inputValue) : '';
        var placeholder = options.placeholder || '';

        currentCallback = callback;
        currentTrigger = trigger;
        currentShowInput = showInput;

        modalTitle.textContent = title;
        modalBody.textContent = content;
        setIcon(type);

        confirmBtn.textContent = confirmText;
        cancelBtn.textContent = cancelText;
        cancelBtn.style.display = showCancel ? '' : 'none';

        // prompt 模式：显示输入框并预填默认值
        if (modalInputWrap && modalInput) {
            modalInputWrap.style.display = showInput ? '' : 'none';
            modalInput.value = inputValue;
            modalInput.placeholder = placeholder;
        }

        var promise = new Promise(function (resolve) {
            pendingResolve = resolve;
        });

        // 从触发按钮位置放大到中间
        if (trigger) {
            var rect = trigger.getBoundingClientRect();
            triggerRect = rect;
            var vw = window.innerWidth;
            var vh = window.innerHeight;
            var btnCx = rect.left + rect.width / 2;
            var btnCy = rect.top + rect.height / 2;
            var vpCx = vw / 2;
            var vpCy = vh / 2;

            // 计算偏移：从按钮中心到视口中心
            var dx = btnCx - vpCx;
            var dy = btnCy - vpCy;

            // 计算起始缩放：按钮尺寸相对于弹窗尺寸
            var modalW = 440;
            var modalH = 240;
            var scaleX = rect.width / modalW;
            var scaleY = rect.height / modalH;
            var startScale = Math.min(Math.max(scaleX, scaleY, 0.08), 0.35);

            // 重置过渡，设置起始位置
            modalBox.style.transition = 'none';
            modalBox.style.transform = 'translate(' + dx + 'px, ' + dy + 'px) scale(' + startScale + ')';
            modalBox.style.opacity = '0';

            // 显示弹窗
            modal.offsetHeight;
            modal.classList.add('active');
            syncModalScrollLock();

            // 下一帧启用过渡，动画到中心
            requestAnimationFrame(function () {
                modalBox.style.transition = '';
                modalBox.style.transform = 'translate(0, 0) scale(1)';
                modalBox.style.opacity = '1';
            });
        } else {
            // 无触发器：简单淡入
            modalBox.style.transition = 'none';
            modalBox.style.transform = 'scale(0.92)';
            modalBox.style.opacity = '0';

            modal.offsetHeight;
            modal.classList.add('active');
            syncModalScrollLock();

            requestAnimationFrame(function () {
                modalBox.style.transition = '';
                modalBox.style.transform = 'scale(1)';
                modalBox.style.opacity = '1';
            });
        }

        // prompt 模式：弹窗打开后聚焦输入框
        if (showInput && modalInput) {
            setTimeout(function () {
                modalInput.focus();
                modalInput.select();
            }, 120);
        }

        return promise;
    }

    function close(result) {
        // 反向动画：回到触发位置
        if (triggerRect) {
            var vw = window.innerWidth;
            var vh = window.innerHeight;
            var btnCx = triggerRect.left + triggerRect.width / 2;
            var btnCy = triggerRect.top + triggerRect.height / 2;
            var vpCx = vw / 2;
            var vpCy = vh / 2;
            var dx = btnCx - vpCx;
            var dy = btnCy - vpCy;
            var modalW = 440;
            var modalH = 240;
            var scaleX = triggerRect.width / modalW;
            var scaleY = triggerRect.height / modalH;
            var endScale = Math.min(Math.max(scaleX, scaleY, 0.08), 0.35);

            modalBox.style.transition = '';
            modalBox.style.transform = 'translate(' + dx + 'px, ' + dy + 'px) scale(' + endScale + ')';
            modalBox.style.opacity = '0';
        } else {
            modalBox.style.transform = 'scale(0.92)';
            modalBox.style.opacity = '0';
        }

        setTimeout(function () {
            modal.classList.remove('active');
            syncModalScrollLock();

            // prompt 模式：确认返回输入值，取消/关闭返回 null
            var value = result;
            if (currentShowInput) {
                value = result ? (modalInput ? modalInput.value : '') : null;
            }

            if (currentCallback) {
                currentCallback(value);
                currentCallback = null;
            }
            if (pendingResolve) {
                pendingResolve(value);
                pendingResolve = null;
            }
            currentTrigger = null;
            triggerRect = null;
            currentShowInput = false;

            // 等遮罩淡出（0.3s）结束后再清理内联样式。
            // 若立即清理，弹窗卡片会先回到 opacity:1 / scale(1)，
            // 在遮罩尚未消失时「闪现」出一个重影后再关闭。
            setTimeout(function () {
                if (modal.classList.contains('active')) return; // 期间又被重新打开则不清
                modalBox.style.transform = '';
                modalBox.style.opacity = '';
                modalBox.style.transition = '';
            }, 320);
        }, 400);
    }

    if (confirmBtn) {
        confirmBtn.addEventListener('click', function () {
            close(true);
        });
    }
    if (cancelBtn) {
        cancelBtn.addEventListener('click', function () {
            close(false);
        });
    }

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && modal && modal.classList.contains('active')) {
            close(false);
        }
        if (e.key === 'Enter' && modal && modal.classList.contains('active')) {
            close(true);
        }
    });

    // 点击遮罩关闭
    if (modal) {
        modal.addEventListener('click', function (e) {
            if (e.target === modal) {
                close(false);
            }
        });
    }

    return {
        open: open,
        close: close,
        alert: function (message, options) {
            options = normalizeOptions(options);
            return open({
                title: options.title || '提示',
                content: message,
                type: options.type || 'info',
                showCancel: false,
                confirmText: options.confirmText || '确定',
                trigger: options.trigger || null,
                callback: options.callback || null
            });
        },
        confirm: function (message, options) {
            options = normalizeOptions(options);
            return open({
                title: options.title || '确认',
                content: message,
                type: options.type || 'warning',
                showCancel: true,
                confirmText: options.confirmText || '确定',
                cancelText: options.cancelText || '取消',
                trigger: options.trigger || null,
                callback: options.callback || null
            });
        },
        prompt: function (message, options) {
            options = normalizeOptions(options);
            return open({
                title: options.title || '输入',
                content: message,
                type: options.type || 'info',
                showCancel: true,
                confirmText: options.confirmText || '确定',
                cancelText: options.cancelText || '取消',
                showInput: true,
                inputValue: options.defaultValue != null ? options.defaultValue : '',
                placeholder: options.placeholder || '',
                trigger: options.trigger || null,
                callback: options.callback || null
            });
        }
    };
})();

// Toast 轻提示系统（成功/错误/警告/信息）
// 全站唯一模板：结构固定为 <div.toast> <i> + <span.toast-text>，
// 入场 / 退场动画由 base.css 的 toast-in / toast-out 关键帧驱动，
// 不依赖 transition 时序，任何时机创建都能完整播放动画。
var Toast = (function () {
    var container = document.getElementById('toast-container');
    var ICON_MAP = {
        'success': 'check-circle',
        'error': 'x-circle',
        'warning': 'alert-triangle',
        'info': 'info'
    };
    var LEAVE_FALLBACK = 500;   /* 退场动画结束的兜底移除时间 */

    function show(message, type, duration) {
        if (!container) return null;
        type = ICON_MAP[type] ? type : 'info';
        duration = typeof duration === 'number' ? duration : 3000;

        var toast = document.createElement('div');
        toast.className = 'toast ' + type;
        toast.setAttribute('role', 'status');
        toast.setAttribute('aria-live', 'polite');

        var icon = document.createElement('i');
        icon.className = 'w-5 h-5';
        icon.setAttribute('data-lucide', ICON_MAP[type]);

        var text = document.createElement('span');
        text.className = 'toast-text';
        text.textContent = message == null ? '' : String(message);

        toast.appendChild(icon);
        toast.appendChild(text);
        container.appendChild(toast);

        if (typeof lucide !== 'undefined' && lucide.createIcons) {
            try { lucide.createIcons({ root: toast }); } catch (_) {}
        }

        var leaveTimer = null;
        var timer = null;
        var leaving = false;

        function remove() {
            clearTimeout(timer);
            clearTimeout(leaveTimer);
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }

        function dismiss() {
            if (leaving) return;
            leaving = true;
            clearTimeout(timer);
            toast.classList.add('is-leaving');
            toast.addEventListener('animationend', function (e) {
                if (e.animationName === 'toast-out') remove();
            });
            leaveTimer = setTimeout(remove, LEAVE_FALLBACK);
        }

        timer = setTimeout(dismiss, duration);
        toast.dismiss = dismiss;
        return toast;
    }

    return {
        show: show,
        success: function (msg, duration) { return show(msg, 'success', duration); },
        error: function (msg, duration) { return show(msg, 'error', duration); },
        warning: function (msg, duration) { return show(msg, 'warning', duration); },
        info: function (msg, duration) { return show(msg, 'info', duration); }
    };
})();

// 退出登录确认
(function initLogoutConfirm() {
    document.querySelectorAll('a[data-logout-confirm]').forEach(function (link) {
        link.addEventListener('click', function (e) {
            e.preventDefault();
            // 阻止全站页面跳转动画提前访问 logout，必须等待用户明确确认。
            e.stopPropagation();

            CustomModal.confirm('退出后需要重新登录，是否确认退出？', {
                title: '退出登录',
                type: 'question',
                confirmText: '确认',
                cancelText: '取消',
                trigger: link,
                callback: function (confirmed) {
                    if (confirmed) {
                        window.location.href = link.href;
                    }
                }
            });
        });
    });
})();

(function initCustomConfirm() {
    function processForm(form) {
        var onsubmit = form.getAttribute('onsubmit');
        if (!onsubmit || onsubmit.indexOf('confirm(') === -1) return;

        var match = onsubmit.match(/confirm\(['"](.+?)['"]\)/);
        var message = match ? match[1] : '确定要执行此操作吗？';

        form.removeAttribute('onsubmit');

        form.addEventListener('submit', function (e) {
            e.preventDefault();
            e.stopPropagation();

            var submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');

            CustomModal.confirm(message, {
                trigger: submitBtn,
                callback: function (result) {
                    if (result) {
                        form.submit();
                    }
                }
            });
        }, true);
    }

    function processLink(link) {
        var onclick = link.getAttribute('onclick');
        if (!onclick || onclick.indexOf('confirm(') === -1) return;

        var match = onclick.match(/confirm\(['"](.+?)['"]\)/);
        var message = match ? match[1] : '确定要执行此操作吗？';

        link.removeAttribute('onclick');

        link.addEventListener('click', function (e) {
            e.preventDefault();
            e.stopPropagation();

            CustomModal.confirm(message, {
                trigger: link,
                callback: function (result) {
                    if (!result) return;
                    if (window.softNavigate) window.softNavigate(link.href);
                    else window.location.href = link.href;
                }
            });
        }, true);
    }

    function scan(root) {
        if (root.matches && root.matches('form[onsubmit*="confirm("]')) processForm(root);
        if (root.matches && root.matches('a[onclick*="confirm("]')) processLink(root);
        root.querySelectorAll && root.querySelectorAll('form[onsubmit*="confirm("]').forEach(processForm);
        root.querySelectorAll && root.querySelectorAll('a[onclick*="confirm("]').forEach(processLink);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () {
            scan(document.body);
        });
    } else {
        scan(document.body);
    }

    var observer = new MutationObserver(function (mutations) {
        mutations.forEach(function (m) {
            m.addedNodes.forEach(function (node) {
                if (node.nodeType === 1) scan(node);
            });
        });
    });

    if (document.body) {
        observer.observe(document.body, { childList: true, subtree: true });
    }
})();

// 图形验证码弹窗
// 注意：无刷新切页会整体替换 #page-captcha 的 DOM，因此这里不能缓存元素引用。
// 旧实现把 #captcha-modal 的引用缓存到模块作用域，首次进入的页面若没有验证码弹窗
// （如首页），CaptchaModal 会被降级成空函数；若先有弹窗，切页后引用又全部失效，
// 结果都是「点击发送验证码没有反应」。现在每次调用都重新查询 DOM。
var CaptchaModal = (function () {
    var captchaCallback = null;
    var captchaRequestId = 0;

    function el(id) {
        return document.getElementById(id);
    }

    function loadModalCaptcha() {
        var captchaImg = el('modal-captcha-img');
        if (!captchaImg) return;
        var captchaIdInput = el('modal-captcha-id');
        var previousId = captchaIdInput ? captchaIdInput.value : '';
        var currentRequestId = ++captchaRequestId;
        if (captchaIdInput) captchaIdInput.value = '';
        captchaImg.alt = '验证码加载中';
        var url = '/api/captcha/generate' + (previousId ? '?previous_id=' + encodeURIComponent(previousId) : '');
        fetch(url, { cache: 'no-store' })
            .then(function(res) { return res.json(); })
            .then(function(data) {
                if (currentRequestId !== captchaRequestId) return;
                var img = el('modal-captcha-img');
                if (!img) return;
                var idInput = el('modal-captcha-id');
                if (data.success && data.image && data.captcha_id) {
                    img.src = data.image;
                    img.alt = '四位图形验证码，点击可刷新';
                    if (idInput) idInput.value = data.captcha_id || '';
                } else {
                    img.alt = '验证码加载失败，点击重试';
                }
            })
            .catch(function(err) {
                if (currentRequestId !== captchaRequestId) return;
                var img = el('modal-captcha-img');
                if (img) img.alt = '验证码加载失败，点击重试';
                console.error('加载验证码失败:', err);
            });
    }

    function verify() {
        var codeInput = el('modal-captcha-input');
        var idInput = el('modal-captcha-id');
        if (!codeInput || !idInput) return;

        var code = codeInput.value.trim();
        if (code.length !== 4) {
            if (typeof Toast !== 'undefined' && Toast.warning) Toast.warning('请输入完整的 4 位验证码');
            codeInput.focus();
            return;
        }
        var captchaId = idInput.value;
        if (!captchaId) {
            if (typeof Toast !== 'undefined' && Toast.warning) Toast.warning('验证码正在加载，请稍候');
            return;
        }

        var submitBtn = el('modal-captcha-submit');
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.textContent = '验证中...';
        }

        fetch('/api/captcha/verify', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                captcha_id: captchaId,
                captcha: code
            })
        })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (data.success) {
                if (typeof captchaCallback === 'function') {
                    captchaCallback(captchaId, code);
                }
                hide();
            } else {
                if (typeof Toast !== 'undefined' && Toast.error) Toast.error(data.message || '验证码错误');
                var input = el('modal-captcha-input');
                if (input) input.value = '';
                loadModalCaptcha();
                if (input) input.focus();
            }
        })
        .catch(function() {
            if (typeof Toast !== 'undefined' && Toast.error) Toast.error('网络错误，请重试');
        })
        .finally(function() {
            var btn = el('modal-captcha-submit');
            if (btn) {
                btn.disabled = false;
                btn.textContent = '验证';
            }
        });
    }

    function hide() {
        captchaCallback = null;
        if (typeof closeModal === 'function') closeModal('captcha-modal');
    }

    function refreshCaptcha() {
        var input = el('modal-captcha-input');
        if (input) input.value = '';
        loadModalCaptcha();
    }

    // 每次 show 时按需绑定：切页后 #page-captcha 是新节点，需要重新绑定；
    // 用 dataset 标记避免同一节点重复绑定。
    function bind() {
        var submit = el('modal-captcha-submit');
        var input = el('modal-captcha-input');
        var refresh = el('modal-captcha-refresh');
        var img = el('modal-captcha-img');
        var close = el('modal-captcha-close');
        var modal = el('captcha-modal');

        if (submit && submit.dataset.captchaBound !== '1') {
            submit.dataset.captchaBound = '1';
            submit.addEventListener('click', verify);
        }
        if (input && input.dataset.captchaBound !== '1') {
            input.dataset.captchaBound = '1';
            input.addEventListener('keydown', function(e) {
                if (e.key === 'Enter') verify();
            });
        }
        if (refresh && refresh.dataset.captchaBound !== '1') {
            refresh.dataset.captchaBound = '1';
            refresh.addEventListener('click', refreshCaptcha);
        }
        if (img && img.dataset.captchaBound !== '1') {
            img.dataset.captchaBound = '1';
            img.addEventListener('click', refreshCaptcha);
        }
        if (close && close.dataset.captchaBound !== '1') {
            close.dataset.captchaBound = '1';
            close.addEventListener('click', hide);
        }
        if (modal && modal.dataset.captchaBound !== '1') {
            modal.dataset.captchaBound = '1';
            modal.addEventListener('click', function(e) {
                if (e.target === modal) hide();
            });
        }
    }

    function show(hint, callback) {
        var modal = el('captcha-modal');
        if (!modal) return;
        bind();

        var hintEl = el('captcha-modal-hint');
        var inputEl = el('modal-captcha-input');
        if (hintEl) hintEl.textContent = hint || '请完成图形验证码';
        if (inputEl) inputEl.value = '';
        captchaCallback = callback;

        if (typeof openModal === 'function') openModal('captcha-modal');
        loadModalCaptcha();
        setTimeout(function() {
            var input = el('modal-captcha-input');
            if (input) input.focus();
        }, 150);
    }

    return { show: show, hide: hide };
})();

window.__showCaptchaModal = CaptchaModal.show;
window.__hideCaptchaModal = CaptchaModal.hide;

// 代码一键复制：为 <pre><code> 块添加复制按钮，支持 clipboard API 和 fallback
var CodeBlocks = (function () {
    // 为所有 <pre><code> 块添加复制按钮
    function enhance(root) {
        if (!root) root = document;
        var blocks = root.querySelectorAll('pre code');
        blocks.forEach(function (codeEl) {
            var pre = codeEl.parentElement;
            if (!pre || pre.tagName !== 'PRE') return;
            // 已处理过则跳过
            if (pre.querySelector('.code-copy-btn')) return;

            // 设置相对定位
            pre.style.position = 'relative';

            // 创建复制按钮
            var btn = document.createElement('button');
            btn.className = 'code-copy-btn';
            btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> 复制';
            btn.setAttribute('aria-label', '复制代码');
            pre.appendChild(btn);

            btn.addEventListener('click', function (e) {
                e.stopPropagation();
                var text = codeEl.textContent || '';
                // 去掉末尾多余的换行
                text = text.replace(/\n$/, '');
                navigator.clipboard.writeText(text).then(function () {
                    var orig = btn.innerHTML;
                    btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg> 已复制';
                    btn.classList.add('copied');
                    setTimeout(function () {
                        btn.innerHTML = orig;
                        btn.classList.remove('copied');
                    }, 2000);
                }).catch(function () {
                    // clipboard 失败时 fallback
                    var ta = document.createElement('textarea');
                    ta.value = text;
                    ta.style.position = 'fixed';
                    ta.style.left = '-9999px';
                    document.body.appendChild(ta);
                    ta.select();
                    try {
                        document.execCommand('copy');
                        var orig = btn.innerHTML;
                        btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg> 已复制';
                        btn.classList.add('copied');
                        setTimeout(function () {
                            btn.innerHTML = orig;
                            btn.classList.remove('copied');
                        }, 2000);
                    } catch (err) {
                        btn.innerHTML = '复制失败';
                    }
                    document.body.removeChild(ta);
                });
            });
        });
    }

    // 自动增强：监听 DOM 变化（用于动态加载的内容）
    var observer = null;
    function startObserver() {
        if (observer) return;
        observer = new MutationObserver(function (mutations) {
            mutations.forEach(function (m) {
                m.addedNodes.forEach(function (node) {
                    if (node.nodeType === 1) {
                        // 如果新节点包含 <pre><code>
                        if (node.querySelector && node.querySelector('pre code')) {
                            enhance(node);
                        }
                    }
                });
            });
        });
        if (document.body) {
            observer.observe(document.body, { childList: true, subtree: true });
        }
    }

    // DOMContentLoaded 时增强一次
    function init() {
        enhance(document.body);
        startObserver();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    return { enhance: enhance };
})();

// 复制音频时长（秒）
document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('.copy-duration-btn') : null;
    if (!btn) return;
    var seconds = btn.getAttribute('data-seconds') || '';
    if (!seconds) return;

    function done(ok) {
        if (typeof Toast !== 'undefined') {
            if (ok) Toast.success('时长已复制：' + seconds + ' 秒');
            else Toast.error('复制失败，请手动复制');
        }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(seconds).then(function () { done(true); }, function () { done(false); });
    } else {
        var ta = document.createElement('textarea');
        ta.value = seconds;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        try { done(document.execCommand('copy')); } catch (_) { done(false); }
        document.body.removeChild(ta);
    }
});

// 大喇叭音频收藏
(function () {
    function updateFavoriteBtn(btn, isFav) {
        btn.setAttribute('data-state', isFav ? '1' : '0');
        btn.setAttribute('title', isFav ? '取消收藏' : '收藏');
        var text = btn.querySelector('.fav-text');
        if (text) text.textContent = isFav ? '已收藏' : '收藏';
        var icon = btn.querySelector('[data-lucide="heart"]');
        if (icon) {
            if (isFav) icon.classList.add('fill-amber-400');
            else icon.classList.remove('fill-amber-400');
        }
        btn.classList.toggle('border-amber-400/50', isFav);
        btn.classList.toggle('text-amber-300', isFav);
        btn.classList.toggle('border-cream/20', !isFav);
        btn.classList.toggle('text-cream/70', !isFav);
    }

    document.addEventListener('click', function (e) {
        var btn = e.target && e.target.closest ? e.target.closest('.favorite-btn') : null;
        if (!btn) return;
        var musicId = btn.getAttribute('data-id');
        if (!musicId) return;

        if (btn.getAttribute('data-requires-login') === '1') {
            if (typeof Toast !== 'undefined') Toast.warning('请先登录后再收藏');
            setTimeout(function () {
                var next = '/login?next=' + encodeURIComponent(location.pathname + location.search);
                if (window.softNavigate) window.softNavigate(next);
                else window.location.href = next;
            }, 800);
            return;
        }

        btn.disabled = true;
        fetch('/music/' + encodeURIComponent(musicId) + '/favorite', {
            method: 'POST',
            headers: { 'Accept': 'application/json' }
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            btn.disabled = false;
            if (!data || !data.success) {
                if (typeof Toast !== 'undefined') Toast.error((data && data.message) || '操作失败');
                return;
            }
            updateFavoriteBtn(btn, data.is_favorited);
            if (typeof Toast !== 'undefined') Toast.success(data.message);
            // 「我的收藏」页取消收藏时，淡出移除该卡片；无收藏时刷新显示空状态
            if (!data.is_favorited && /\/music\/my\/favorites/.test(location.pathname)) {
                var card = btn.closest('.music-card');
                if (card) {
                    card.style.transition = 'opacity .3s';
                    card.style.opacity = '0';
                    setTimeout(function () {
                        card.remove();
                        var list = document.getElementById('fav-list');
                        var empty = document.getElementById('fav-empty');
                        var hasAny = !!document.querySelector('.music-card');
                        if (list) list.classList.toggle('hidden', !hasAny);
                        if (empty) {
                            empty.classList.toggle('hidden', hasAny);
                            if (typeof lucide !== 'undefined' && lucide.createIcons) {
                                try { lucide.createIcons(); } catch (_) {}
                            }
                        } else if (!hasAny && typeof window.refreshPageData === 'function') {
                            // 没有内建空状态容器时交给页面注册的接口刷新
                            window.refreshPageData();
                        }
                    }, 300);
                }
            }
        })
        .catch(function () {
            btn.disabled = false;
            if (typeof Toast !== 'undefined') Toast.error('网络异常，操作失败');
        });
    });
})();

// 管理中心无刷新操作（通用）
// 用法：给任意按钮/链接加 .admin-action，并设置以下 data-* 属性：
//   data-action-url      请求地址（必填）
//   data-action-method   请求方法，默认 POST
//   data-action-confirm  执行前确认提示（可选）
//   data-action-success  成功提示（可选，默认使用后端返回的 message）
//   data-action-payload  请求体（JSON 字符串，可选；不填则发送空请求）
//   data-action-remove   成功后移除的元素选择器（从按钮向上查找，可选，如 "tr"）
//   data-action-reload   成功后是否刷新页面（"1" 刷新，默认 0）
// 成功后会在 document 派发 admin:action 事件，detail = {el, data, url, method}，
// 页面可监听该事件做局部 DOM 更新（无需刷新页面）。
(function initAdminActions() {
    function parseError(res, data) {
        if (res.status === 429) return (data && data.message) || '操作过于频繁，请稍后重试';
        if (res.status === 403) return (data && data.message) || '没有权限执行该操作';
        return (data && data.message) || ('操作失败（' + res.status + '）');
    }

    function run(el) {
        var url = el.getAttribute('data-action-url');
        if (!url) return;

        var method = (el.getAttribute('data-action-method') || 'POST').toUpperCase();
        var payload = el.getAttribute('data-action-payload');
        var removeSel = el.getAttribute('data-action-remove');
        var successMsg = el.getAttribute('data-action-success');

        var opts = {
            method: method,
            headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
        };
        // 统一以 JSON 提交：既满足「API 使用 JSON 格式」，也使请求免于表单 CSRF 校验
        // （application/json 的跨域 POST 无法由简单表单伪造）。
        if (method !== 'GET' && method !== 'HEAD') {
            opts.headers['Content-Type'] = 'application/json';
            opts.body = payload || '{}';
        }

        el.disabled = true;
        el.classList.add('is-loading');

        fetch(url, opts)
            .then(function (res) {
                return res.json().catch(function () { return {}; }).then(function (data) {
                    return { res: res, data: data };
                });
            })
            .then(function (r) {
                var data = r.data || {};
                if (!r.res.ok || data.success === false) {
                    if (typeof Toast !== 'undefined') Toast.error(parseError(r.res, data));
                    return;
                }
                if (typeof Toast !== 'undefined') Toast.success(data.message || successMsg || '操作成功');

                if (removeSel) {
                    var node = el.closest(removeSel);
                    if (node) {
                        node.style.transition = 'opacity .25s ease';
                        node.style.opacity = '0';
                        setTimeout(function () { node.remove(); }, 250);
                    }
                }
                document.dispatchEvent(new CustomEvent('admin:action', {
                    detail: { el: el, data: data, url: url, method: method }
                }));
                // 页面注册的统一刷新入口：操作成功后自动通过接口重新拉取数据并刷新页面元素
                if (typeof window.refreshPageData === 'function' && !el.hasAttribute('data-action-no-refresh')) {
                    window.refreshPageData({ el: el, data: data, url: url, method: method });
                }
            })
            .catch(function () {
                if (typeof Toast !== 'undefined') Toast.error('网络异常，操作失败');
            })
            .finally(function () {
                el.disabled = false;
                el.classList.remove('is-loading');
            });
    }

    document.addEventListener('click', function (e) {
        var el = e.target && e.target.closest ? e.target.closest('.admin-action') : null;
        if (!el || el.disabled) return;
        e.preventDefault();
        e.stopPropagation();

        var confirmMsg = el.getAttribute('data-action-confirm');
        if (confirmMsg) {
            CustomModal.confirm(confirmMsg, {
                trigger: el,
                callback: function (ok) { if (ok) run(el); }
            });
        } else {
            run(el);
        }
    });
})();

/* ============================================================
   统一标签列表输入框（TagInput）
   配合 macros/forms.html 的 tags_field 宏使用：
       <div class="tag-input" data-tag-input data-max-tags="10" data-max-len="12">
           <div class="tag-input-list" data-tag-list></div>
           <div class="tag-input-row">
               <input class="input-field tag-input-entry" data-tag-entry>
               <button type="button" class="btn-secondary tag-input-add" data-tag-add>添加</button>
           </div>
           <input type="hidden" name="tags" data-tag-value value="">
       </div>
   交互：输入一项后回车 / 点「添加」→ 新增；标签可点叉删除；
   隐藏 input 始终同步为「逗号分隔」字符串，兼容原有表单提交与后端解析。
   ============================================================ */
var TagInput = (function () {
    function parse(value) {
        return (value || '').split(',').map(function (t) { return t.trim(); }).filter(Boolean);
    }

    function refreshIcons(scope) {
        if (typeof lucide !== 'undefined' && lucide.createIcons) {
            try { lucide.createIcons(scope ? { root: scope } : undefined); } catch (_) {}
        }
    }

    function create(root) {
        var list = root.querySelector('[data-tag-list]');
        var entry = root.querySelector('[data-tag-entry]');
        var addBtn = root.querySelector('[data-tag-add]');
        var hidden = root.querySelector('[data-tag-value]');
        var maxTags = parseInt(root.getAttribute('data-max-tags'), 10) || 0;
        var maxLen = parseInt(root.getAttribute('data-max-len'), 10) || 0;
        var tags = [];

        function syncHidden() {
            if (hidden) hidden.value = tags.join(',');
        }

        function render() {
            if (!list) return;
            list.innerHTML = '';
            tags.forEach(function (tag, idx) {
                var pill = document.createElement('span');
                pill.className = 'tag-pill';
                var label = document.createElement('span');
                label.className = 'tag-pill-label';
                label.textContent = tag;
                var rm = document.createElement('button');
                rm.type = 'button';
                rm.className = 'tag-pill-remove';
                rm.setAttribute('data-tag-remove', String(idx));
                rm.setAttribute('aria-label', '删除标签 ' + tag);
                rm.innerHTML = '<i data-lucide="x"></i>';
                pill.appendChild(label);
                pill.appendChild(rm);
                list.appendChild(pill);
            });
            refreshIcons(list);
        }

        function add() {
            if (!entry || !entry.value) return;
            // 支持一次输入/粘贴多个（逗号、顿号、分号分隔）
            var parts = entry.value.split(/[,，、;；]+/);
            var added = false;
            parts.forEach(function (part) {
                var t = (part || '').trim();
                if (!t) return;
                if (maxLen && t.length > maxLen) t = t.slice(0, maxLen);
                if (tags.indexOf(t) !== -1) return;
                if (maxTags && tags.length >= maxTags) {
                    if (typeof Toast !== 'undefined') Toast.warning('最多添加 ' + maxTags + ' 个标签');
                    return;
                }
                tags.push(t);
                added = true;
            });
            entry.value = '';
            if (added) { render(); syncHidden(); }
        }

        function remove(idx) {
            if (idx < 0 || idx >= tags.length) return;
            tags.splice(idx, 1);
            render(); syncHidden();
        }

        function setValue(value) {
            tags = parse(value);
            if (maxTags && tags.length > maxTags) tags = tags.slice(0, maxTags);
            render(); syncHidden();
        }

        function getValue() { return tags.join(','); }

        if (entry) {
            entry.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ',' || e.key === '，') {
                    e.preventDefault();
                    add();
                }
            });
            entry.addEventListener('paste', function (e) {
                var text = e.clipboardData && e.clipboardData.getData('text');
                if (text && /[,，、;；]/.test(text)) {
                    e.preventDefault();
                    entry.value = (entry.value || '') + text;
                    add();
                }
            });
        }
        if (addBtn) addBtn.addEventListener('click', add);
        if (list) {
            list.addEventListener('click', function (e) {
                var btn = e.target && e.target.closest ? e.target.closest('[data-tag-remove]') : null;
                if (!btn) return;
                remove(parseInt(btn.getAttribute('data-tag-remove'), 10));
            });
        }
        // 表单 reset 后按初始值恢复可视化标签
        var form = root.closest('form');
        if (form) {
            form.addEventListener('reset', function () {
                setTimeout(function () {
                    setValue(hidden ? (hidden.getAttribute('value') || '') : '');
                }, 0);
            });
        }

        var api = { setValue: setValue, getValue: getValue, add: add, remove: remove, root: root };
        root.__tagInput = api;
        setValue(hidden ? hidden.value : '');
        return api;
    }

    function initAll(scope) {
        (scope || document).querySelectorAll('[data-tag-input]').forEach(function (root) {
            if (!root.__tagInput) create(root);
        });
    }

    function get(el) {
        if (!el) return null;
        var root = (el.hasAttribute && el.hasAttribute('data-tag-input'))
            ? el
            : (el.closest ? el.closest('[data-tag-input]') : null);
        if (!root) return null;
        return root.__tagInput || create(root);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { initAll(document); });
    } else {
        initAll(document);
    }

    return { initAll: initAll, get: get, parse: parse };
})();

// 大喇叭音频标签编辑（统一走全局「编辑标签」弹窗 + TagInput 标签输入框）
(function () {
    function renderTags(container, tags) {
        container.innerHTML = '';
        if (!tags) return;
        tags.split(',').forEach(function (tag) {
            tag = (tag || '').trim();
            if (!tag) return;
            var span = document.createElement('span');
            span.className = 'inline-block px-2 py-0.5 rounded-full text-xs bg-gold-400/10 text-gold-300/90 border border-gold-400/20 mr-1 mb-1';
            span.textContent = '#' + tag;
            container.appendChild(span);
        });
    }

    function saveTags(btn, musicId, next) {
        btn.disabled = true;
        var body = new URLSearchParams();
        body.append('tags', (next || '').trim());
        fetch('/music/' + encodeURIComponent(musicId) + '/tags', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json' },
            body: body.toString()
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            btn.disabled = false;
            if (!data || !data.success) {
                if (typeof Toast !== 'undefined') Toast.error((data && data.message) || '保存失败');
                return;
            }
            if (typeof closeModal === 'function') closeModal('tag-edit-modal');
            var wrap = btn.closest('.music-card') || btn.closest('tr');
            // 更新该行「编辑标签」按钮缓存的标签值，供下次打开弹窗回填
            document.querySelectorAll('.edit-tags-btn[data-id="' + musicId + '"]').forEach(function (b) {
                b.setAttribute('data-tags', (next || '').trim());
            });
            if (wrap) {
                var container = wrap.querySelector('.tags-display');
                if (container) renderTags(container, next);
            }
            if (typeof Toast !== 'undefined') Toast.success(data.message || '标签已保存');
        })
        .catch(function () {
            btn.disabled = false;
            if (typeof Toast !== 'undefined') Toast.error('网络异常，保存失败');
        });
    }

    document.addEventListener('click', function (e) {
        var btn = e.target && e.target.closest ? e.target.closest('.edit-tags-btn') : null;
        if (!btn) return;
        var musicId = btn.getAttribute('data-id');
        if (!musicId) return;
        var modal = document.getElementById('tag-edit-modal');
        if (!modal || typeof TagInput === 'undefined') return;
        var saveBtn = modal.querySelector('[data-tag-save]');
        var inst = TagInput.get(modal.querySelector('[data-tag-input]'));
        if (!saveBtn || !inst) return;
        inst.setValue(btn.getAttribute('data-tags') || '');
        saveBtn.onclick = function () { saveTags(saveBtn, musicId, inst.getValue()); };
        if (typeof openModal === 'function') openModal('tag-edit-modal');
    });
})();

/* ============================================================
   自定义开关 (.switch) —— 点击/键盘切换，hidden input 存值
   ============================================================ */
document.addEventListener('click', function (e) {
    var sw = e.target.closest('[data-switch]');
    if (!sw) return;
    toggleSwitch(sw);
});
document.addEventListener('keydown', function (e) {
    if (e.code !== 'Space' && e.code !== 'Enter') return;
    var sw = document.activeElement && document.activeElement.closest('[data-switch]');
    if (!sw) return;
    e.preventDefault();
    toggleSwitch(sw);
});
function toggleSwitch(sw) {
    var on = sw.classList.toggle('is-on');
    sw.setAttribute('aria-checked', on ? 'true' : 'false');
    var hidden = sw.querySelector('input[type="hidden"]');
    if (hidden) hidden.value = on ? '1' : '0';
    sw.dispatchEvent(new CustomEvent('change', { bubbles: true }));
}

/* ============================================================
   自定义下拉 (.custom-select) —— 点击展开 + 键盘导航
   ============================================================ */
document.addEventListener('click', function (e) {
    var trigger = e.target.closest('[data-custom-select] [data-trigger]');
    if (trigger) {
        var cs = trigger.closest('[data-custom-select]');
        document.querySelectorAll('[data-custom-select].is-open').forEach(function (el) {
            if (el !== cs) closeSelect(el);
        });
        openSelect(cs);
        return;
    }
    if (!e.target.closest('[data-custom-select]') && !e.target.closest('.custom-select-dropdown')) {
        document.querySelectorAll('[data-custom-select].is-open').forEach(closeSelect);
    }
});
document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
        document.querySelectorAll('[data-custom-select].is-open').forEach(closeSelect);
    }
});
// 页面滚动 / 窗口缩放时重新定位已展开的下拉，避免 fixed 面板脱离触发器
function repositionOpenSelects() {
    document.querySelectorAll('[data-custom-select].is-open').forEach(function (cs) {
        var trigger = cs.querySelector('[data-trigger]');
        if (!trigger) return;
        var rect = trigger.getBoundingClientRect();
        if (rect.bottom < 0 || rect.top > window.innerHeight) {
            closeSelect(cs);
            return;
        }
        positionSelect(cs);
    });
}
window.addEventListener('scroll', repositionOpenSelects, true);
window.addEventListener('resize', repositionOpenSelects);
// 抬升下拉所在卡片：.pixel-card / .intro-card 的 contain 与 content-visibility
// 会创建层叠上下文并裁剪溢出内容，若不抬升，展开的下拉会被相邻卡片压住 / 截断
function toggleSelectCard(cs, open) {
    var card = cs.closest('.pixel-card, .intro-card');
    if (!card) return;
    card.classList.toggle('select-open', !!open);
}
function positionSelect(cs) {
    var trigger = cs.querySelector('[data-trigger]');
    var dropdown = cs.__dropdown;
    if (!trigger || !dropdown) return;
    var rect = trigger.getBoundingClientRect();
    var width = rect.width;
    var height = Math.min(dropdown.scrollHeight || 0, 260);
    var left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));
    var top = rect.bottom + 6;
    // 下方空间不足且上方更宽裕时向上展开
    if (top + height + 8 > window.innerHeight && rect.top - height - 6 > 8) {
        top = rect.top - height - 6;
    }
    dropdown.style.width = width + 'px';
    dropdown.style.left = left + 'px';
    dropdown.style.top = top + 'px';
    dropdown.style.maxHeight = '260px';
}
function openSelect(cs) {
    if (cs.classList.contains('is-open')) {
        closeSelect(cs);
        return;
    }
    var dropdown = cs.querySelector('.custom-select-dropdown');
    if (!dropdown) return;
    // 挂载到 body：避免被 .pixel-card / .modal-body 的 overflow / contain / transform 裁剪
    cs.__dropdown = dropdown;
    dropdown.classList.add('is-portaled');
    document.body.appendChild(dropdown);
    dropdown.__select = cs;
    positionSelect(cs);
    void dropdown.offsetWidth;
    cs.classList.add('is-open');
    dropdown.classList.add('is-open');
    toggleSelectCard(cs, true);
    var trigger = cs.querySelector('[data-trigger]');
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    // 选中当前值对应的 option
    var hidden = cs.querySelector('input[type="hidden"]');
    var current = hidden ? hidden.value : '';
    var opts = dropdown.querySelectorAll('.custom-select-option');
    opts.forEach(function (o) { o.classList.remove('is-hover'); });
    opts.forEach(function (o) {
        if (o.getAttribute('data-value') === current) {
            o.classList.add('is-hover');
            o.scrollIntoView({ block: 'nearest' });
        }
    });
}
function closeSelect(cs) {
    var dropdown = cs.__dropdown;
    if (dropdown) {
        dropdown.classList.remove('is-open', 'is-portaled');
        dropdown.style.width = '';
        dropdown.style.left = '';
        dropdown.style.top = '';
        dropdown.style.maxHeight = '';
        cs.appendChild(dropdown);
        cs.__dropdown = null;
    }
    cs.classList.remove('is-open');
    toggleSelectCard(cs, false);
    var trigger = cs.querySelector('[data-trigger]');
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
}
document.addEventListener('click', function (e) {
    var opt = e.target.closest('.custom-select-option');
    if (!opt) return;
    var dropdown = opt.closest('.custom-select-dropdown');
    var cs = (dropdown && dropdown.__select) || opt.closest('[data-custom-select]');
    if (!cs) return;
    // 清空之前的选中标记
    cs.querySelectorAll('.custom-select-option.is-selected').forEach(function (o) {
        o.classList.remove('is-selected');
    });
    opt.classList.add('is-selected');
    // 更新 label
    var label = cs.querySelector('.custom-select-label');
    if (label) label.textContent = opt.textContent.trim();
    // 更新 hidden input
    var hidden = cs.querySelector('input[type="hidden"]');
    var value = opt.getAttribute('data-value');
    if (hidden) {
        var prev = hidden.value;
        hidden.value = value;
        if (prev !== value) {
            hidden.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }
    closeSelect(cs);
});

/* ============================================================
   分段列表「滚动到底部自动加载」
   任何带 [data-autoload-more] 的「加载更多」按钮，进入视口即自动点击一次
   （按钮隐藏 / 禁用时不会触发；加载后新内容把按钮推离视口，
   再次滚动到底会继续加载，因此始终只自动加载一次后面的内容）
   ============================================================ */
(function initAutoLoadMore() {
    if (typeof IntersectionObserver === 'undefined') return;

    function clickIfReady(btn) {
        if (!btn || btn.disabled) return;
        if (btn.classList.contains('hidden') || btn.offsetParent === null) return;
        var now = Date.now();
        // 600ms 内不重复自动触发，避免加载时布局抖动导致的连点
        if (btn.__autoloadTs && now - btn.__autoloadTs < 600) return;
        btn.__autoloadTs = now;
        btn.click();
    }

    var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (entry.isIntersecting) clickIfReady(entry.target);
        });
    }, { rootMargin: '150px 0px' });

    function observeOne(btn) {
        if (!btn || btn.dataset.autoloadReady === '1') return;
        btn.dataset.autoloadReady = '1';
        observer.observe(btn);
    }

    function observe(root) {
        if (!root) return;
        if (root.matches && root.matches('[data-autoload-more]')) observeOne(root);
        if (root.querySelectorAll) root.querySelectorAll('[data-autoload-more]').forEach(observeOne);
    }

    function start() {
        observe(document.body || document);
        var mo = new MutationObserver(function (mutations) {
            mutations.forEach(function (m) {
                m.addedNodes.forEach(function (node) {
                    if (node.nodeType === 1) observe(node);
                });
            });
        });
        if (document.body) mo.observe(document.body, { childList: true, subtree: true });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', start);
    } else {
        start();
    }
})();

/* ============================================================
   全站自定义悬浮提示
   用磨砂玻璃提示替代浏览器原生 title 气泡：
   - 悬停 180ms 后显示，元素上方居中，空间不足自动翻到下方；
   - 自动避让视口左右边界，只过渡 opacity / transform，滚动与点击即隐藏；
   - 兼容 [title] 与 [data-tooltip]，可编辑区域内保留原生行为（避免标题被编辑器保存时丢失）。
   ============================================================ */
(function initSiteTooltip() {
    if (!document.body) return;

    var SHOW_DELAY = 180;
    var GAP = 8;
    var EDGE = 10;
    var SELECTOR = '[title], [data-tooltip]';

    var tip = null;
    var current = null;
    var visible = false;
    var showTimer = null;
    var titleEl = null;
    var savedTitle = null;

    function ensureTip() {
        if (tip) return tip;
        tip = document.createElement('div');
        tip.className = 'site-tooltip';
        tip.setAttribute('role', 'tooltip');
        document.body.appendChild(tip);
        return tip;
    }

    function inEditable(el) {
        return !!(el.closest && el.closest('[contenteditable="true"], [contenteditable=""], textarea'));
    }

    function textOf(el) {
        var text = el.getAttribute('data-tooltip');
        if (text === null) text = el.getAttribute('title');
        return (text || '').trim();
    }

    function absorbTitle(el) {
        if (el === titleEl || !el.hasAttribute('title')) return;
        restoreTitle();
        savedTitle = el.getAttribute('title');
        titleEl = el;
        el.removeAttribute('title');
    }

    function restoreTitle() {
        if (titleEl && savedTitle !== null) {
            titleEl.setAttribute('title', savedTitle);
        }
        titleEl = null;
        savedTitle = null;
    }

    function place(el) {
        var rect = el.getBoundingClientRect();
        var tw = tip.offsetWidth;
        var th = tip.offsetHeight;
        var top = rect.top - th - GAP;
        var below = false;

        if (top < EDGE) {
            top = rect.bottom + GAP;
            below = true;
        }
        if (top + th > window.innerHeight - EDGE) {
            top = Math.max(EDGE, window.innerHeight - th - EDGE);
        }

        var left = rect.left + rect.width / 2 - tw / 2;
        left = Math.max(EDGE, Math.min(left, window.innerWidth - tw - EDGE));

        tip.style.left = Math.round(left) + 'px';
        tip.style.top = Math.round(top) + 'px';
        tip.style.transformOrigin = below ? 'center top' : 'center bottom';
    }

    function show(el, text) {
        ensureTip();
        tip.textContent = text;
        tip.classList.remove('is-visible');
        place(el);
        visible = true;
        requestAnimationFrame(function () {
            if (current === el && visible) tip.classList.add('is-visible');
        });
    }

    function hide() {
        if (showTimer) {
            clearTimeout(showTimer);
            showTimer = null;
        }
        restoreTitle();
        current = null;
        visible = false;
        if (tip) tip.classList.remove('is-visible');
    }

    function schedule(el) {
        var text = textOf(el);
        if (!text) return;
        if (current && current !== el) hide();
        if (current === el) return;
        current = el;
        absorbTitle(el);
        showTimer = setTimeout(function () {
            showTimer = null;
            if (current === el && el.isConnected) show(el, text);
        }, SHOW_DELAY);
    }

    function resolve(node) {
        var el = node && node.closest ? node.closest(SELECTOR) : null;
        if (!el || el.closest('.site-tooltip') || inEditable(el)) return null;
        return el;
    }

    document.addEventListener('mouseover', function (e) {
        var el = resolve(e.target);
        if (!el || el === current) return;
        schedule(el);
    }, true);

    document.addEventListener('mouseout', function (e) {
        if (!current) return;
        var to = e.relatedTarget;
        if (to && current.contains(to)) return;
        hide();
    }, true);

    document.addEventListener('focusin', function (e) {
        var el = resolve(e.target);
        if (el) schedule(el);
    }, true);

    document.addEventListener('focusout', function () {
        hide();
    }, true);

    document.addEventListener('scroll', hide, true);
    document.addEventListener('click', hide, true);
    window.addEventListener('resize', hide);
    window.addEventListener('blur', hide);
})();
