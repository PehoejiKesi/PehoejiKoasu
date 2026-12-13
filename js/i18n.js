/* ============================================================
   Pehoeji Koasu — Pre-Paint Zero-Flash i18n Engine
   Loaded in <head> right after locale dictionaries:
     - i18n/zh-TW.js (中文 / Taiwan — default)
     - i18n/en.js    (English — fallback baseline)
     - i18n/poj.js   (Pe̍h-ōe-jī / POJ)

   Translates <html lang>, <title>, and streaming <body> nodes
   in parser microtasks strictly before First Paint, then
   disconnects the parse observer on DOMContentLoaded.
   ============================================================ */
(() => {
  const LANG_KEY = 'poj-lang';
  const DEFAULT_LANG = 'zh-TW';
  const SUPPORTED_LANGS = ['zh-TW', 'en', 'poj'];
  const HTML_LANG_MAP = {
    'zh-TW': 'zh-TW',
    en: 'en',
    poj: 'nan-Latn-pehoeji',
  };

  const I18N_SELECTOR = [
    '[data-i18n]',
    '[data-i18n-init]',
    '[data-i18n-html]',
    '[data-i18n-placeholder]',
    '[data-i18n-aria]',
    '[data-i18n-title]',
    '[data-theme-label]',
    '#langSelect',
    '[data-lang-select]',
    '[data-lang-choice]',
    'body[data-page-title]',
  ].join(',');

  const darkMql = typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-color-scheme: dark)')
    : null;

  // Tracks canonical serialized innerHTML per element so streaming mutations
  // never re-trigger observer writes when HTML serialization normalizes markup.
  const appliedHtml = new WeakMap();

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
    const v = String(raw).trim().toLowerCase();
    if (v === 'poj' || v === 'nan' || v === 'taigi' || v === 'nan-latn-pehoeji') return 'poj';
    if (v === 'en' || v.startsWith('en-')) return 'en';
    if (v === 'zh-tw' || v === 'zh-hant' || v === 'zh-hant-tw' || v === 'zh') return 'zh-TW';
    return null;
  }

  function resolveActiveLang() {
    try {
      const fromUrl = resolveLangParam(new URLSearchParams(window.location.search).get('lang'));
      if (fromUrl) return fromUrl;
    } catch (_) {}
    const stored = resolveLangParam(safeGet(LANG_KEY));
    return stored || DEFAULT_LANG;
  }

  let currentLang = resolveActiveLang();
  const listeners = new Set();

  function interpolate(template, params) {
    if (typeof template === 'function') return template(params);
    if (typeof template !== 'string') return template;
    if (!params) return template;
    return template.replace(/\{(\w+)\}/g, (_, k) => (params[k] !== undefined ? String(params[k]) : `{${k}}`));
  }

  function t(key, params = {}) {
    const all = getStrings();
    const dict = all[currentLang] || all.en || {};
    if (key === 'themeSystem') {
      const subKey = params.mode === 'dark' ? 'themeSystemDark' : 'themeSystemLight';
      return t(subKey, params);
    }
    if (dict[key] !== undefined) return interpolate(dict[key], params);
    const fallback = all.en && all.en[key] !== undefined ? all.en[key] : key;
    return interpolate(fallback, params);
  }

  function formatTag(tag) {
    const all = getStrings();
    const dict = all[currentLang] || all.en || {};
    return (dict.tags && dict.tags[tag]) || tag;
  }

  function parseParams(el) {
    const raw = el.dataset && el.dataset.i18nParams;
    if (!raw) return undefined;
    try { return JSON.parse(raw); } catch (_) { return undefined; }
  }

  function applyRootLang() {
    const root = document.documentElement;
    if (!root) return;
    const htmlLang = HTML_LANG_MAP[currentLang] || 'en';
    if (root.lang !== htmlLang) root.lang = htmlLang;
    if (root.dataset.uiLang !== currentLang) root.dataset.uiLang = currentLang;
  }

  function syncLangSelect(selectEl) {
    const opts = selectEl.options;
    for (let i = 0; i < opts.length; i += 1) {
      const opt = opts[i];
      const match = opt.value === currentLang;
      if (opt.selected !== match) opt.selected = match;
      if (opt.defaultSelected !== match) opt.defaultSelected = match;
    }
    if (selectEl.value !== currentLang) selectEl.value = currentLang;
    if (!selectEl.labels || !selectEl.labels.length) {
      const label = t('langToggleTitle');
      if (selectEl.getAttribute('title') !== label) selectEl.setAttribute('title', label);
      if (selectEl.getAttribute('aria-label') !== label) selectEl.setAttribute('aria-label', label);
    }
  }

  function translateElement(el) {
    if (!el || el.nodeType !== 1) return;
    const ds = el.dataset;
    if (!ds) return;

    if (el.tagName === 'OPTION') {
      const parent = el.parentElement;
      if (parent && (parent.id === 'langSelect' || 'langSelect' in parent.dataset)) {
        syncLangSelect(parent);
      }
      if (!ds.i18n) return;
    }

    const params = parseParams(el);

    if (ds.i18n) {
      const val = t(ds.i18n, params);
      if (el.tagName === 'TITLE') {
        if (document.title !== val) document.title = val;
      } else if (el.textContent !== val) {
        el.textContent = val;
      }
    } else if (ds.i18nInit) {
      const val = t(ds.i18nInit, params);
      if (el.textContent !== val) el.textContent = val;
    }

    if (ds.i18nHtml) {
      const val = t(ds.i18nHtml, params);
      const prev = appliedHtml.get(el);
      if (!prev || prev.raw !== val || el.innerHTML !== prev.serialized) {
        el.innerHTML = val;
        appliedHtml.set(el, { raw: val, serialized: el.innerHTML });
      }
    }

    if (ds.i18nPlaceholder) {
      const val = t(ds.i18nPlaceholder, params);
      if (el.getAttribute('placeholder') !== val) el.setAttribute('placeholder', val);
    }

    if (ds.i18nAria) {
      const val = t(ds.i18nAria, params);
      if (el.getAttribute('aria-label') !== val) el.setAttribute('aria-label', val);
    }

    if (ds.i18nTitle) {
      const val = t(ds.i18nTitle, params);
      if (el.getAttribute('title') !== val) el.setAttribute('title', val);
    }

    if ('themeLabel' in ds) {
      const sysMode = darkMql && darkMql.matches ? 'dark' : 'light';
      const val = t('themeSystem', { mode: sysMode });
      if (el.textContent !== val) el.textContent = val;
    }

    if (el.id === 'langSelect' || 'langSelect' in ds) {
      syncLangSelect(el);
    }

    if ('langChoice' in ds) {
      const pressed = String(ds.langChoice === currentLang);
      if (el.getAttribute('aria-pressed') !== pressed) {
        el.setAttribute('aria-pressed', pressed);
      }
    }

    if (el.tagName === 'BODY' && ds.pageTitle && !document.querySelector('title[data-i18n]')) {
      const val = t(ds.pageTitle, params);
      if (document.title !== val) document.title = val;
    }
  }

  function translateTree(root = document.documentElement) {
    if (!root || root.nodeType !== 1) return;
    translateElement(root);
    if (!root.firstElementChild) return;
    const matches = root.querySelectorAll(I18N_SELECTOR);
    for (let i = 0; i < matches.length; i += 1) {
      translateElement(matches[i]);
    }
  }

  function applyStaticDom() {
    applyRootLang();
    translateTree(document.documentElement);
  }

  function bind(el, key, params) {
    if (!el || el.nodeType !== 1) return;
    delete el.dataset.i18nInit;
    el.dataset.i18n = key;
    if (params && Object.keys(params).length > 0) {
      el.dataset.i18nParams = JSON.stringify(params);
    } else {
      delete el.dataset.i18nParams;
    }
    translateElement(el);
  }

  function bindAttr(el, attrType, key, params) {
    if (!el || el.nodeType !== 1) return;
    const prop = attrType === 'aria'
      ? 'i18nAria'
      : attrType === 'title'
        ? 'i18nTitle'
        : attrType === 'placeholder'
          ? 'i18nPlaceholder'
          : null;
    if (!prop) return;
    el.dataset[prop] = key;
    if (params && Object.keys(params).length > 0) {
      el.dataset.i18nParams = JSON.stringify(params);
    }
    translateElement(el);
  }

  function release(el) {
    if (!el || el.nodeType !== 1 || !el.dataset) return;
    delete el.dataset.i18nInit;
    delete el.dataset.i18n;
    delete el.dataset.i18nParams;
  }

  function notifyListeners() {
    listeners.forEach((fn) => {
      try { fn(currentLang); } catch (_) {}
    });
  }

  function setLang(lang) {
    const resolved = resolveLangParam(lang);
    if (!resolved) return;
    const changed = resolved !== currentLang;
    currentLang = resolved;
    safeSet(LANG_KEY, resolved);

    // Keep ?lang= URL query in sync if present so refreshing preserves the choice
    try {
      const url = new URL(window.location.href);
      if (url.searchParams.has('lang') && url.searchParams.get('lang') !== resolved) {
        url.searchParams.set('lang', resolved);
        window.history.replaceState(window.history.state, '', url);
      }
    } catch (_) {}

    applyStaticDom();
    if (changed) notifyListeners();
  }

  function onChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  // 1. Apply <html lang>, data-ui-lang, and <head> <title> immediately in <head>
  applyStaticDom();

  // 2. Stream-translate <body> nodes in parser microtasks strictly before First Paint
  if (document.readyState === 'loading' && typeof MutationObserver === 'function') {
    let parseObserver = new MutationObserver((mutations) => {
      for (let i = 0; i < mutations.length; i += 1) {
        const m = mutations[i];
        if (m.type !== 'childList') continue;

        const target = m.target;
        if (target && target.nodeType === 1) {
          translateElement(target);
          if (target.closest) {
            const container = target.closest('[data-i18n], [data-i18n-init], [data-i18n-html]');
            if (container && container !== target) translateElement(container);
          }
        }

        const added = m.addedNodes;
        for (let j = 0; j < added.length; j += 1) {
          const node = added[j];
          if (node.nodeType === 1) {
            translateTree(node);
          } else if (node.nodeType === 3 && node.parentElement) {
            translateElement(node.parentElement);
            if (node.parentElement.closest) {
              const container = node.parentElement.closest('[data-i18n], [data-i18n-init], [data-i18n-html]');
              if (container && container !== node.parentElement) translateElement(container);
            }
          }
        }
      }
    });

    parseObserver.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });

    document.addEventListener('DOMContentLoaded', () => {
      if (parseObserver) {
        parseObserver.disconnect();
        parseObserver = null;
      }
      applyStaticDom();
    }, { once: true });
  }

  // 3. Delegated event listeners (active immediately without waiting for DOMContentLoaded)
  document.addEventListener('change', (e) => {
    const target = e.target;
    if (target && target.nodeType === 1 && (target.id === 'langSelect' || 'langSelect' in target.dataset)) {
      setLang(target.value);
    }
  });

  document.addEventListener('click', (e) => {
    const target = e.target;
    if (!target || typeof target.closest !== 'function') return;
    const btn = target.closest('[data-lang-choice]');
    if (btn) setLang(btn.dataset.langChoice);
  });

  // 4. Cross-tab & bfcache synchronization
  window.addEventListener('storage', (e) => {
    if (e.key === LANG_KEY) {
      const next = resolveActiveLang();
      if (next !== currentLang) {
        currentLang = next;
        applyStaticDom();
        notifyListeners();
      }
    }
  });

  window.addEventListener('pageshow', () => {
    const next = resolveActiveLang();
    if (next !== currentLang) {
      currentLang = next;
      applyStaticDom();
      notifyListeners();
    }
  });

  if (darkMql && typeof darkMql.addEventListener === 'function') {
    darkMql.addEventListener('change', () => {
      document.querySelectorAll('[data-theme-label]').forEach(translateElement);
    });
  }

  window.PehoejiI18n = {
    getLang: () => currentLang,
    getSupportedLangs: () => [...SUPPORTED_LANGS],
    setLang,
    t,
    formatTag,
    applyStaticDom,
    translateTree,
    bind,
    bindAttr,
    release,
    onChange,
  };
})();
