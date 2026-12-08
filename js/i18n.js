/* ============================================================
   Pehoeji Koasu — i18n Runtime Engine
   Editable UI text lives in:
     - i18n/poj.js   (Pe̍h-ōe-jī / POJ)
     - i18n/zh-TW.js (中文 / Taiwan)
     - i18n/en.js    (English)
   ============================================================ */
(() => {
  const LANG_KEY = 'poj-lang';
  const SUPPORTED_LANGS = ['poj', 'zh-TW', 'en'];

  function getStrings() {
    return window.PEHOEJI_I18N || {};
  }

  function safeGet(key) {
    try { return localStorage.getItem(key); } catch (_) { return null; }
  }
  function safeSet(key, val) {
    try {
      if (val === null || val === undefined) localStorage.removeItem(key);
      else localStorage.setItem(key, val);
    } catch (_) {}
  }

  function resolveLangParam(raw) {
    if (!raw) return null;
    const v = String(raw).toLowerCase();
    if (v === 'poj' || v === 'nan' || v === 'taigi') return 'poj';
    if (v === 'en' || v.startsWith('en-')) return 'en';
    if (v === 'zh-tw' || v === 'zh-hant' || v === 'zh-hant-tw' || v === 'zh') return 'zh-TW';
    return null;
  }

  let currentLang = (() => {
    try {
      const fromUrl = resolveLangParam(new URLSearchParams(window.location.search).get('lang'));
      if (fromUrl) return fromUrl;
    } catch (_) {}
    const stored = resolveLangParam(safeGet(LANG_KEY));
    if (stored) return stored;
    return 'zh-TW';
  })();

  const listeners = new Set();

  function interpolate(template, params) {
    if (typeof template === 'function') return template(params);
    if (typeof template !== 'string') return template;
    return template.replace(/\{(\w+)\}/g, (_, k) => (params[k] !== undefined ? String(params[k]) : `{${k}}`));
  }

  function t(key, params = {}) {
    const all = getStrings();
    const dict = all[currentLang] || all['zh-TW'] || {};
    if (key === 'themeSystem') {
      const subKey = params.mode === 'dark' ? 'themeSystemDark' : 'themeSystemLight';
      return t(subKey, params);
    }
    if (dict[key] !== undefined) return interpolate(dict[key], params);
    const fb = (all.en && all.en[key] !== undefined) ? all.en[key] : (all['zh-TW'] && all['zh-TW'][key]);
    return fb !== undefined ? interpolate(fb, params) : key;
  }

  function formatTag(tag) {
    const all = getStrings();
    const dict = all[currentLang] || all['zh-TW'] || {};
    if (tag && tag.startsWith('original:')) {
      return (dict.originalPrefix || 'Original: ') + tag.slice('original:'.length);
    }
    return (dict.tags && dict.tags[tag]) || tag;
  }

  function applyStaticDom() {
    document.documentElement.lang =
      currentLang === 'poj' ? 'nan-Latn-pehoeji' :
      currentLang === 'zh-TW' ? 'zh-TW' : 'en';

    const pageTitleKey = document.body && document.body.dataset.pageTitle;
    if (pageTitleKey && !document.body.dataset.customTitle) {
      document.title = t(pageTitleKey);
    }

    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    document.querySelectorAll('[data-i18n-html]').forEach((el) => {
      el.innerHTML = t(el.dataset.i18nHtml);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder));
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      el.setAttribute('aria-label', t(el.dataset.i18nAria));
    });
    document.querySelectorAll('[data-i18n-title]').forEach((el) => {
      el.setAttribute('title', t(el.dataset.i18nTitle));
    });

    const langSelect = document.getElementById('langSelect');
    if (langSelect) {
      langSelect.value = currentLang;
      langSelect.title = t('langToggleTitle');
      langSelect.setAttribute('aria-label', t('langToggleTitle'));
    }

    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.dataset.langChoice === currentLang));
    });
  }

  function setLang(lang) {
    const resolved = resolveLangParam(lang);
    if (!resolved) return;
    currentLang = resolved;
    safeSet(LANG_KEY, resolved);
    applyStaticDom();
    listeners.forEach((fn) => {
      try { fn(currentLang); } catch (_) {}
    });
  }

  function onChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  window.PehoejiI18n = {
    getLang: () => currentLang,
    getSupportedLangs: () => [...SUPPORTED_LANGS],
    setLang,
    t,
    formatTag,
    applyStaticDom,
    onChange,
  };

  function init() {
    applyStaticDom();

    const langSelect = document.getElementById('langSelect');
    if (langSelect) {
      langSelect.addEventListener('change', () => setLang(langSelect.value));
    }

    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      btn.addEventListener('click', () => setLang(btn.dataset.langChoice));
    });

    window.addEventListener('storage', (e) => {
      if (e.key === LANG_KEY) {
        const stored = resolveLangParam(safeGet(LANG_KEY));
        if (stored) {
          currentLang = stored;
          applyStaticDom();
          listeners.forEach((fn) => { try { fn(currentLang); } catch (_) {} });
        }
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
