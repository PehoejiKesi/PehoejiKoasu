/* ============================================================
   Pehoeji Koasu — PWA Registration, Update Banner & Install UI
   ============================================================ */
(() => {
  let deferredInstallPrompt = null;
  let waitingWorker = null;
  let reloadingForUpdate = false;

  function tr(key, fallback) {
    if (window.PehoejiI18n && typeof window.PehoejiI18n.t === 'function') {
      const val = window.PehoejiI18n.t(key);
      if (val && val !== key) return val;
    }
    return fallback;
  }

  function isStandalone() {
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      window.navigator.standalone === true
    );
  }

  function updateInstallUI() {
    const sections = document.querySelectorAll('[data-pwa-install-section]');
    const show = Boolean(deferredInstallPrompt) && !isStandalone();
    sections.forEach((el) => {
      el.hidden = !show;
    });
  }

  async function triggerInstall() {
    if (!deferredInstallPrompt) return;
    const promptEvent = deferredInstallPrompt;
    deferredInstallPrompt = null;
    updateInstallUI();
    try {
      await promptEvent.prompt();
      await promptEvent.userChoice;
    } catch (_) {}
  }

  function showUpdateBanner(worker) {
    waitingWorker = worker;
    let banner = document.getElementById('pwaUpdateBanner');
    if (!banner) {
      banner = document.createElement('div');
      banner.id = 'pwaUpdateBanner';
      banner.className = 'pwa-update-banner';
      banner.setAttribute('role', 'status');
      banner.setAttribute('aria-live', 'polite');

      const msg = document.createElement('span');
      msg.className = 'pwa-update-msg';
      msg.dataset.i18n = 'pwaUpdateAvailable';
      msg.textContent = tr('pwaUpdateAvailable', 'A new version is ready.');

      const actions = document.createElement('div');
      actions.className = 'pwa-update-actions';

      const reloadBtn = document.createElement('button');
      reloadBtn.type = 'button';
      reloadBtn.className = 'pwa-update-btn';
      reloadBtn.dataset.i18n = 'pwaReloadNow';
      reloadBtn.textContent = tr('pwaReloadNow', 'Reload');
      reloadBtn.addEventListener('click', () => {
        if (waitingWorker) {
          reloadingForUpdate = true;
          waitingWorker.postMessage({ type: 'SKIP_WAITING' });
        } else {
          window.location.reload();
        }
      });

      const dismissBtn = document.createElement('button');
      dismissBtn.type = 'button';
      dismissBtn.className = 'pwa-update-dismiss';
      dismissBtn.setAttribute('aria-label', tr('pwaDismissUpdate', 'Dismiss update notice'));
      dismissBtn.dataset.i18nAria = 'pwaDismissUpdate';
      dismissBtn.textContent = '×';
      dismissBtn.addEventListener('click', () => {
        banner.hidden = true;
      });

      actions.append(reloadBtn, dismissBtn);
      banner.append(msg, actions);
      document.body.appendChild(banner);
    }
    banner.hidden = false;
  }

  function wireInstallButtons() {
    document.querySelectorAll('[data-pwa-install-btn]').forEach((btn) => {
      btn.addEventListener('click', triggerInstall);
    });
    updateInstallUI();
  }

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    updateInstallUI();
  });

  window.addEventListener('appinstalled', () => {
    deferredInstallPrompt = null;
    updateInstallUI();
  });

  function registerServiceWorker() {
    if (!('serviceWorker' in navigator)) return;
    if (window.location.protocol !== 'https:' && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
      return;
    }

    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (reloadingForUpdate) {
        reloadingForUpdate = false;
        window.location.reload();
      }
    });

    window.addEventListener('load', () => {
      navigator.serviceWorker.register('./sw.js', { scope: './' })
        .then((reg) => {
          if (reg.waiting && navigator.serviceWorker.controller) {
            showUpdateBanner(reg.waiting);
          }
          reg.addEventListener('updatefound', () => {
            const next = reg.installing;
            if (!next) return;
            next.addEventListener('statechange', () => {
              if (next.state === 'installed' && navigator.serviceWorker.controller) {
                showUpdateBanner(next);
              }
            });
          });
        })
        .catch(() => {});
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', wireInstallButtons);
  } else {
    wireInstallButtons();
  }
  registerServiceWorker();
})();
