/* =====================================================================
   POS loader: animated shield, cart and arrow. Pair with posloader.css.

   Full-screen overlay (same API as before):
     PosLoader.show(message, subtext)   show the overlay
     PosLoader.hide()                   hide it (calls are counted, so nested use is safe)
     PosLoader.wrap(promise, message)   show while a promise runs, then hide
     PosLoader.markup()                 HTML string of the animated logo, for inline use

   Buttons:
     PosLoader.btn(button, promise)     little logo runs across the button until the promise settles
     PosLoader.watch(options)           automatic: POST/PUT/PATCH/DELETE requests show the logo in the
                                        clicked button; slower requests without a button show the overlay.
                                        options: { buttonDelay: 120, overlayDelay: 900 }   (0 = no overlay)
   Ordinary page navigation does not show the overlay. Non-GET form posts and explicit show() calls still do.
   Set data-loader="Message" to customize a form's loading message.
   Opt a button, link or form out with data-no-loader.
   Tune timing: PosLoader.config.minOverlay / minButton (milliseconds).
   ===================================================================== */
var PosLoader = (function () {
    'use strict';
    var uid = 0, overlay, stageHost, msgEl, subEl, count = 0, shownAt = 0, hideTimer = null, lastFocus = null;
    var config = {
        minOverlay: 1800,                                   // overlay stays at least this long once shown
        minButton: 700,                                     // button mark stays at least this long once shown
        refocus: '#scan, #barcode, [data-scan-input]',      // where focus returns for the cashier
        overlayWatchdog: 45000                              // an automatic overlay never stays longer than this
    };

    /* ---------------- animated logo (overlay and buttons) ---------------- */
    function markup() {
        var id = ++uid;
        return '<div class="pl-stage" aria-hidden="true"><svg class="pl-svg" viewBox="0 0 190 140" xmlns="http://www.w3.org/2000/svg">' +
            '<defs><linearGradient id="pl-silver-' + id + '" x1="0%" y1="100%" x2="100%" y2="0%">' +
            '<stop offset="0%" stop-color="#aeb6c4"/><stop offset="50%" stop-color="#f4f6fa"/><stop offset="100%" stop-color="#cbd2df"/></linearGradient>' +
            '<linearGradient id="pl-copper-' + id + '" x1="0%" y1="0%" x2="100%" y2="100%">' +
            '<stop offset="0%" stop-color="#e5ae86"/><stop offset="100%" stop-color="#b57146"/></linearGradient></defs>' +
            '<path class="pl-shield" d="M95 16c27 0 47 18 49 46l14-6-16 28c-6 24-24 38-47 43-23-5-41-19-47-43-4-20 6-48 26-61 7-5 14-7 21-7z"/>' +
            '<path class="pl-cart" style="stroke:url(#pl-copper-' + id + ')" d="M24 44h16l16 48h62l10-26H72"/>' +
            '<circle class="pl-wheel-left" cx="74" cy="103" r="8"/><circle class="pl-wheel-right" cx="109" cy="103" r="7"/>' +
            '<path class="pl-p-mark" style="stroke:url(#pl-silver-' + id + ')" d="M78 76V44h25c8 0 12 5 12 11s-4 11-12 11H78"/>' +
            '<path class="pl-arrow" style="fill:url(#pl-silver-' + id + ')" d="m42 118 44-44 12 12 40-42-14-8 38-12-10 38-10-10-44 46-12-12-34 36z"/>' +
            '<polygon class="pl-shine" points="136,22 139,31 148,34 139,37 136,46 133,37 124,34 133,31"/>' +
            '</svg></div>';
    }

    /* ---------------- overlay control ---------------- */
    function build() {
        if (overlay) return;
        overlay = document.createElement('div');
        overlay.className = 'pl-overlay';
        overlay.setAttribute('role', 'status');
        overlay.setAttribute('aria-live', 'polite');
        overlay.tabIndex = -1;
        overlay.innerHTML = '<div class="pl-box"><div class="pl-host"></div><p class="pl-msg"></p><p class="pl-sub" hidden></p><div class="pl-bar" aria-hidden="true"></div></div>';
        document.body.appendChild(overlay);
        stageHost = overlay.querySelector('.pl-host');
        msgEl = overlay.querySelector('.pl-msg');
        subEl = overlay.querySelector('.pl-sub');
    }

    // While the overlay is up, swallow keys before any page shortcut sees them (a double F9 cannot post a sale twice)
    document.addEventListener('keydown', function (e) {
        if (count > 0 && overlay && overlay.classList.contains('is-on')) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);

    function show(message, sub) {
        build();
        clearTimeout(hideTimer);
        count++;
        msgEl.textContent = message || 'Loading';
        subEl.textContent = sub || '';
        subEl.hidden = !sub;
        overlay.setAttribute('aria-label', msgEl.textContent);
        if (count === 1) {
            lastFocus = document.activeElement;
            shownAt = Date.now();
            stageHost.innerHTML = markup();
            overlay.classList.add('is-on');
            document.body.setAttribute('aria-busy', 'true');
            overlay.focus({ preventScroll: true });
        }
    }

    function hide(force) {
        if (!overlay) return;
        count = force ? 0 : Math.max(0, count - 1);
        if (count > 0) return;
        clearTimeout(hideTimer);
        var wait = force ? 0 : Math.max(0, config.minOverlay - (Date.now() - shownAt));
        hideTimer = setTimeout(function () {
            overlay.classList.remove('is-on');
            document.body.removeAttribute('aria-busy');
            setTimeout(function () { if (!count) stageHost.innerHTML = ''; }, 350);   // stop animating once hidden
            var target = (lastFocus && lastFocus !== document.body && document.contains(lastFocus)) ? lastFocus : document.querySelector(config.refocus);
            if (target && target.focus) target.focus({ preventScroll: true });
        }, wait);
    }

    function wrap(promise, message, sub) {
        show(message, sub);
        return Promise.resolve(promise).then(
            function (v) { hide(); return v; },
            function (e) { hide(); throw e; }
        );
    }

    function loadingLabel(el) {
        if (!el) return 'Loading';
        var label = el.getAttribute('aria-label') || el.getAttribute('data-loader') || '';
        if (!label && el.tagName === 'FORM') {
            var submitter = el.querySelector('button[type="submit"], input[type="submit"], button:not([type])');
            if (submitter) return loadingLabel(submitter);
        }
        if (!label && el.tagName !== 'FORM') label = el.innerText || el.value || '';
        label = String(label).replace(/\s+/g, ' ').trim();
        return label ? 'Loading ' + label : 'Loading';
    }

    /* ---------------- compact logo inside a busy button ---------------- */
    var MINI = '<svg viewBox="0 0 190 140" aria-hidden="true">' +
        '<path d="M95 16c27 0 47 18 49 46l14-6-16 28c-6 24-24 38-47 43-23-5-41-19-47-43-4-20 6-48 26-61 7-5 14-7 21-7z" fill="var(--pl-navy)" stroke="var(--pl-gold)" stroke-width="4"/>' +
        '<path d="M24 44h16l16 48h62l10-26H72" fill="none" stroke="var(--pl-copper)" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>' +
        '<circle cx="74" cy="103" r="8" fill="var(--pl-silver)" stroke="var(--pl-gold)" stroke-width="2"/><circle cx="109" cy="103" r="7" fill="var(--pl-gold)"/>' +
        '<path d="m42 118 44-44 12 12 40-42-14-8 38-12-10 38-10-10-44 46-12-12-34 36z" fill="var(--pl-silver)" stroke="var(--pl-navy)" stroke-width="3" stroke-linejoin="round"/></svg>';

    function mount(btn, st) {
        var cs = getComputedStyle(btn), size, w = btn.clientWidth, h = btn.clientHeight;
        st.pos = btn.style.position;
        if (cs.position === 'static') btn.style.position = 'relative';
        size = Math.max(12, Math.min(22, Math.round(h * 0.5)));
        btn.style.setProperty('--pc-s', size + 'px');
        btn.style.setProperty('--pc-run', Math.max(20, w - size - 12) + 'px');
        btn.style.setProperty('--pc-hop', Math.max(4, Math.min(14, h - size - 8)) + 'px');
        btn.style.setProperty('--pc-t', Math.max(.9, Math.min(2, w / 160)).toFixed(2) + 's');
        st.track = document.createElement('span');
        st.track.className = 'pc-track';
        st.track.setAttribute('aria-hidden', 'true');
        st.track.innerHTML = '<span class="pc-bx"><span class="pc-by"><span class="pc-bs" style="display:block">' + MINI + '</span></span></span>';
        btn.appendChild(st.track);
        btn.classList.add('pc-busy');
        btn.setAttribute('aria-busy', 'true');
    }
    function unmount(btn, st) {
        if (st.track && st.track.parentNode) st.track.parentNode.removeChild(st.track);
        btn.classList.remove('pc-busy');
        btn.removeAttribute('aria-busy');
        btn.style.position = st.pos || '';
        ['--pc-s', '--pc-run', '--pc-hop', '--pc-t'].forEach(function (p) { btn.style.removeProperty(p); });
        st.track = null;
    }
    // Returns a function that releases the busy state. Counted per button, so overlapping requests are safe.
    function start(btn) {
        if (btn.tagName === 'INPUT') return function () {};      // <input type=submit> cannot hold a mark; the overlay covers it
        var st = btn.__pc || (btn.__pc = { n: 0, t: 0 }), released = false;
        st.n++;
        if (st.n === 1) { st.t = Date.now(); mount(btn, st); }
        return function () {
            if (released) return; released = true;
            setTimeout(function () { if (--st.n === 0) unmount(btn, st); }, Math.max(0, config.minButton - (Date.now() - st.t)));
        };
    }
    function btnBusy(btn, promise) {
        var stop = start(btn);
        return Promise.resolve(promise).then(function (v) { stop(); return v; }, function (e) { stop(); throw e; });
    }

    // A busy button ignores further clicks and Enter presses, so nothing is posted twice
    var lastClick = { el: null, at: 0 };
    document.addEventListener('click', function (e) {
        var b = e.target.closest && e.target.closest('button, input[type=submit], input[type=button], [data-pc]');
        if (!b || b.hasAttribute('data-no-loader')) return;
        if (b.classList.contains('pc-busy')) { e.preventDefault(); e.stopImmediatePropagation(); return; }
        lastClick = { el: b, at: Date.now() };
    }, true);

    /* ---------------- automatic wiring around fetch ---------------- */
    function watch(opts) {
        if (window.__plWatch) return;
        window.__plWatch = true;
        opts = opts || {};
        var btnDelay = opts.buttonDelay == null ? 120 : opts.buttonDelay;
        var ovDelay = opts.overlayDelay == null ? 900 : opts.overlayDelay;
        var orig = window.fetch.bind(window);
        window.fetch = function (input, init) {
            var method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
            var t1 = null, t2 = null, wd = null, stopBtn = null, overlayed = false, btn = null;
            if (method !== 'GET' && method !== 'HEAD') {      // polling and page loads (GET) never trigger a loader
                if (lastClick.el && Date.now() - lastClick.at < 1200 && document.contains(lastClick.el)) btn = lastClick.el;
                if (btn) {
                    t1 = setTimeout(function () { stopBtn = start(btn); }, btnDelay);
                } else if (ovDelay > 0) {
                    t2 = setTimeout(function () {
                        overlayed = true; show('Processing request');
                        wd = setTimeout(function () { overlayed = false; hide(true); }, config.overlayWatchdog);
                    }, ovDelay);
                }
            }
            function done() {
                clearTimeout(t1); clearTimeout(t2); clearTimeout(wd);
                if (stopBtn) stopBtn();
                if (overlayed) hide();
            }
            var p = orig(input, init);
            p.then(done, done);
            return p;
        };
    }

    /* Show progress for form submissions that change data, not for ordinary GET navigation/searches. */
    document.addEventListener('submit', function (e) {
        var f = e.target, method;
        if (e.defaultPrevented || !f || !f.matches || !f.matches('form') || f.hasAttribute('data-no-loader')) return;
        method = (f.method || 'get').toLowerCase();
        if ((f.target && f.target !== '_self') || method === 'dialog' || (method === 'get' && !f.hasAttribute('data-loader'))) return;
        show(f.getAttribute('data-loader') || loadingLabel(e.submitter || f));
    });

    function releaseAll() {
        Array.prototype.forEach.call(document.querySelectorAll('.pc-busy'), function (b) {
            if (b.__pc) { b.__pc.n = 0; unmount(b, b.__pc); }
        });
    }
    window.addEventListener('pageshow', function (e) {
        if (e.persisted) { releaseAll(); hide(true); }
    });

    /* Start by itself on every page that includes this file */
    function auto() { watch(); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', auto); else auto();

    return { show: show, hide: hide, wrap: wrap, markup: markup, btn: btnBusy, watch: watch, config: config };
})();
