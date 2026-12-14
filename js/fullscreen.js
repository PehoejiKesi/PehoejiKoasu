/* ============================================================
   Pehoeji Koasu — Browser Fullscreen Lifecycle Helper
   ============================================================ */
(() => {
  let owned = false;
  const exitListeners = new Set();

  function getFullscreenElement() {
    return document.fullscreenElement || document.webkitFullscreenElement || null;
  }

  function enter() {
    const root = document.documentElement;
    const request = root.requestFullscreen || root.webkitRequestFullscreen;
    if (!request || getFullscreenElement()) return;
    try {
      const result = request.call(root, { navigationUI: 'hide' });
      owned = true;
      if (result && typeof result.catch === 'function') {
        result.catch(() => { owned = false; });
      }
    } catch (_) {
      owned = false;
    }
  }

  function exit() {
    if (!owned) return;
    owned = false;
    if (!getFullscreenElement()) return;
    const exitFn = document.exitFullscreen || document.webkitExitFullscreen;
    if (!exitFn) return;
    try {
      const result = exitFn.call(document);
      if (result && typeof result.catch === 'function') result.catch(() => {});
    } catch (_) {}
  }

  function onExternalExit(fn) {
    if (typeof fn === 'function') exitListeners.add(fn);
  }

  function onFullscreenChange() {
    if (!getFullscreenElement() && owned) {
      owned = false;
      exitListeners.forEach((fn) => fn());
    }
  }

  document.addEventListener('fullscreenchange', onFullscreenChange);
  document.addEventListener('webkitfullscreenchange', onFullscreenChange);

  window.PehoejiFullscreen = {
    enter,
    exit,
    onExternalExit,
  };
})();
