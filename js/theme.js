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

  function applyTheme(choice) {
    if (metaScheme) {
      metaScheme.content = (choice === 'light' || choice === 'dark') ? choice : 'light dark';
    }
    const sysMode = darkMql.matches ? 'dark' : 'light';
    const systemLabel = window.PehoejiI18n
      ? window.PehoejiI18n.t('themeSystem', { mode: sysMode })
      : `System (${sysMode})`;
    document.querySelectorAll('[data-theme-choice]').forEach((btn) => {
      const val = btn.dataset.themeChoice;
      btn.setAttribute('aria-pressed', String(val === choice));
      if (val === 'system') {
        btn.textContent = systemLabel;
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

  // Wire native <dialog> helpers (click backdrop to dismiss)
  function wireDialog(triggerId, dialogId) {
    const dialog = document.getElementById(dialogId);
    if (!dialog) return;
    document.querySelectorAll(`[data-open-dialog="${dialogId}"]`).forEach((btn) => {
      btn.addEventListener('click', () => {
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
      });
    });
    if (triggerId) {
      const btn = document.getElementById(triggerId);
      if (btn) {
        btn.addEventListener('click', () => {
          if (typeof dialog.showModal === 'function') dialog.showModal();
          else dialog.setAttribute('open', '');
        });
      }
    }
    dialog.querySelectorAll('[data-close-dialog]').forEach((closeBtn) => {
      closeBtn.addEventListener('click', () => dialog.close());
    });
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) dialog.close();
    });
  }

  // Expose minimal API for app.js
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
      btn.addEventListener('click', () => setTimecodeMode(btn.dataset.timecodeModeChoice));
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
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
