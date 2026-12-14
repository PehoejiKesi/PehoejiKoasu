/* ============================================================
   Pehoeji Koasu — Shared Preferences, Theme & Dialog Controller
   ============================================================ */
(() => {
  const THEME_KEY = 'color-scheme';
  const SIZE_KEY = 'poj-lyric-size';
  const AUTOSCROLL_KEY = 'poj-autoscroll';
  const TIMECODE_MODE_KEY = 'poj-timecode-mode';

  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  const darkMql = window.matchMedia('(prefers-color-scheme: dark)');

  function safeGet(key) {
    try { return localStorage.getItem(key); } catch (_) { return null; }
  }
  function safeSet(key, value) {
    try {
      if (value === null || value === undefined) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch (_) {}
  }

  function getStoredTheme() {
    const val = safeGet(THEME_KEY);
    return (val === 'light' || val === 'dark') ? val : 'system';
  }

  const LIGHT_THEME_COLOR = '#ff7e9d';
  const DARK_THEME_COLOR = '#1a141e';

  function syncThemeColorMeta(choice) {
    const metas = document.querySelectorAll('meta[name="theme-color"]');
    if (!metas.length) return;
    if (choice === 'light' || choice === 'dark') {
      const color = choice === 'dark' ? DARK_THEME_COLOR : LIGHT_THEME_COLOR;
      metas.forEach((m) => { m.content = color; });
    } else {
      metas.forEach((m) => {
        const media = m.getAttribute('media') || '';
        m.content = media.includes('dark') ? DARK_THEME_COLOR : LIGHT_THEME_COLOR;
      });
    }
  }

  function applyTheme(choice) {
    if (metaScheme) {
      metaScheme.content = (choice === 'light' || choice === 'dark') ? choice : 'light dark';
    }
    syncThemeColorMeta(choice);
    const sysMode = darkMql.matches ? 'dark' : 'light';
    const systemLabel = window.PehoejiI18n
      ? window.PehoejiI18n.t('themeSystem', { mode: sysMode })
      : `System (${sysMode})`;
    document.querySelectorAll('[data-theme-choice]').forEach((btn) => {
      const val = btn.dataset.themeChoice;
      btn.setAttribute('aria-pressed', String(val === choice));
      if (val === 'system') {
        const labelEl = btn.querySelector('[data-theme-label]') || btn;
        labelEl.textContent = systemLabel;
      }
    });

    const themeSelect = document.getElementById('prefTheme');
    if (themeSelect) {
      themeSelect.value = choice;
      themeSelect.querySelector('option[value="system"]').textContent = systemLabel;
    }
  }

  function setTheme(choice) {
    if (choice === 'light' || choice === 'dark') safeSet(THEME_KEY, choice);
    else safeSet(THEME_KEY, null);
    applyTheme(choice);
  }

  function getLyricSize() {
    const val = safeGet(SIZE_KEY);
    return (val === 'sm' || val === 'md' || val === 'lg') ? val : 'md';
  }

  function applyLyricSize(size) {
    if (size === 'md') document.documentElement.removeAttribute('data-lyric-size');
    else document.documentElement.setAttribute('data-lyric-size', size);
    document.querySelectorAll('[data-lyric-size-choice]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.dataset.lyricSizeChoice === size));
    });
  }

  function setLyricSize(size) {
    safeSet(SIZE_KEY, size);
    applyLyricSize(size);
  }

  function getAutoScroll() {
    const val = safeGet(AUTOSCROLL_KEY);
    return val === null ? true : val === 'true';
  }

  function applyAutoScroll(enabled) {
    const cb = document.getElementById('prefAutoScroll');
    if (cb) cb.checked = enabled;
  }

  function setAutoScroll(enabled) {
    safeSet(AUTOSCROLL_KEY, String(Boolean(enabled)));
    applyAutoScroll(Boolean(enabled));
  }

  function getTimecodeMode() {
    const val = safeGet(TIMECODE_MODE_KEY);
    return val === 'sentence' ? 'sentence' : 'syllable';
  }

  function applyTimecodeMode(mode) {
    const resolved = mode === 'sentence' ? 'sentence' : 'syllable';
    document.querySelectorAll('[data-timecode-mode-choice]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.dataset.timecodeModeChoice === resolved));
    });
    window.dispatchEvent(new CustomEvent('poj:timecode-mode', { detail: resolved }));
  }

  function setTimecodeMode(mode) {
    const resolved = mode === 'sentence' ? 'sentence' : 'syllable';
    safeSet(TIMECODE_MODE_KEY, resolved);
    applyTimecodeMode(resolved);
  }

  // Top-layer exit transition support probe (handles Firefox discrete display quirk)
  let supportsDisplayTransition;
  function canTransitionDisplay() {
    if (supportsDisplayTransition !== undefined) return supportsDisplayTransition;
    if (!window.CSS?.supports?.('transition-behavior', 'allow-discrete') || !document.body) {
      return false;
    }
    const probe = document.createElement('div');
    probe.style.cssText = 'transition: display 1s allow-discrete !important; display: block;';
    document.body.appendChild(probe);
    getComputedStyle(probe).display;
    probe.style.display = 'none';
    supportsDisplayTransition = getComputedStyle(probe).display === 'block';
    probe.remove();
    return supportsDisplayTransition;
  }

  function supportsTopLayerExit() {
    return Boolean(window.CSS?.supports?.('overlay', 'auto') && canTransitionDisplay());
  }

  async function closeDialogAnimated(dialog) {
    if (!dialog || !dialog.open) return;
    if (!supportsTopLayerExit()) {
      dialog.setAttribute('data-closing', '');
      const animations = typeof dialog.getAnimations === 'function'
        ? dialog.getAnimations({ subtree: true })
        : [];
      if (animations.length > 0) {
        await Promise.race([
          Promise.allSettled(animations.map((a) => a.finished)),
          new Promise((r) => setTimeout(r, 400)),
        ]);
      }
      if (!dialog.hasAttribute('data-closing')) return;
      dialog.removeAttribute('data-closing');
    }
    dialog.close();
  }

  function isPointerOutsideDialog(e, dialog) {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  }

  // Wire native <dialog> helpers (with closedby="any" and exit animation fallbacks)
  function wireDialog(triggerId, dialogId) {
    const dialog = document.getElementById(dialogId);
    if (!dialog) return;

    const openDialog = () => {
      dialog.removeAttribute('data-closing');
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    };

    document.querySelectorAll(`[data-open-dialog="${dialogId}"]`).forEach((btn) => {
      btn.addEventListener('click', openDialog);
    });
    if (triggerId) {
      const btn = document.getElementById(triggerId);
      if (btn) btn.addEventListener('click', openDialog);
    }
    dialog.querySelectorAll('[data-close-dialog]').forEach((closeBtn) => {
      closeBtn.addEventListener('click', () => closeDialogAnimated(dialog));
    });

    // Route Esc / cancel through animated close when native top-layer exit isn't supported
    dialog.addEventListener('cancel', (e) => {
      if (!supportsTopLayerExit()) {
        e.preventDefault();
        closeDialogAnimated(dialog);
      }
    });

    // Fallback for browsers without native <dialog closedby="any">
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      let pressedOutside = false;
      dialog.addEventListener('pointerdown', (e) => {
        pressedOutside = isPointerOutsideDialog(e, dialog);
      });
      dialog.addEventListener('pointerup', (e) => {
        if (pressedOutside && isPointerOutsideDialog(e, dialog)) {
          closeDialogAnimated(dialog);
        }
        pressedOutside = false;
      });
    }
  }

  // Expose minimal API for app.js & editor.js
  window.PehoejiPrefs = {
    getAutoScroll,
    setAutoScroll,
    getTimecodeMode,
    setTimecodeMode,
    getKaraokeBounce: () => getTimecodeMode() === 'syllable',
    getLyricSize,
    setLyricSize,
    getStoredTheme,
    setTheme,
    closeDialog: (el) => closeDialogAnimated(typeof el === 'string' ? document.getElementById(el) : el),
  };

  function init() {
    applyTheme(getStoredTheme());
    applyLyricSize(getLyricSize());
    applyAutoScroll(getAutoScroll());
    applyTimecodeMode(getTimecodeMode());

    document.querySelectorAll('[data-theme-choice]').forEach((btn) => {
      btn.addEventListener('click', () => setTheme(btn.dataset.themeChoice));
    });

    const themeSelect = document.getElementById('prefTheme');
    themeSelect?.addEventListener('change', () => setTheme(themeSelect.value));

    document.querySelectorAll('[data-lyric-size-choice]').forEach((btn) => {
      btn.addEventListener('click', () => setLyricSize(btn.dataset.lyricSizeChoice));
    });

    const autoScrollCb = document.getElementById('prefAutoScroll');
    if (autoScrollCb) {
      autoScrollCb.addEventListener('change', (e) => setAutoScroll(e.target.checked));
    }

    document.querySelectorAll('[data-timecode-mode-choice]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled || btn.getAttribute('aria-disabled') === 'true') return;
        setTimecodeMode(btn.dataset.timecodeModeChoice);
      });
    });

    // Keep system indicator current without ever erasing a user's stored override
    darkMql.addEventListener('change', () => applyTheme(getStoredTheme()));

    if (window.PehoejiI18n) {
      window.PehoejiI18n.onChange(() => applyTheme(getStoredTheme()));
    }

    // Cross-tab synchronization
    window.addEventListener('storage', (e) => {
      if (e.key === THEME_KEY) applyTheme(getStoredTheme());
      if (e.key === SIZE_KEY) applyLyricSize(getLyricSize());
      if (e.key === AUTOSCROLL_KEY) applyAutoScroll(getAutoScroll());
      if (e.key === TIMECODE_MODE_KEY) applyTimecodeMode(getTimecodeMode());
    });

    wireDialog('btnOpenDisplay', 'displayDialog');
    wireDialog('btnOpenGuide', 'guideDialog');
    wireDialog(null, 'playbackDialog');
    wireDialog(null, 'songPickerDialog');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
