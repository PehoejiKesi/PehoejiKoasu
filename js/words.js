/* ============================================================
   Pehoeji Koasu — Word Wall (words.js)
   Diacritic-free & POJ-exact filtering, sorting, frequency tiers
   ============================================================ */
(() => {
  const $grid = document.getElementById('wordGrid');
  const $resultCount = document.getElementById('wordResultCount');
  const $statUnique = document.getElementById('statUnique');
  const $statSongs = document.getElementById('statSongs');
  const $statTokens = document.getElementById('statTokens');
  const $topChartBars = document.getElementById('topChartBars');
  const $search = document.getElementById('wordSearch');
  const $clearBtn = document.getElementById('btnClearWordSearch');
  const $tierBar = document.getElementById('tierBar');
  const $sort = document.getElementById('wordSort');

  let allWords = [];
  let currentTier = 'all';
  let currentSort = 'freq';
  let currentQuery = '';

  const numFmt = new Intl.NumberFormat();
  const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);

  function normalize(s) {
    if (!s) return '';
    return String(s)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[ⁿᴺ]/g, 'n')
      .toLowerCase()
      .trim();
  }

  function kplQueryToPoj(normStr) {
    if (!normStr) return '';
    return normStr
      .replace(/^tsh/, 'chh')
      .replace(/^ts/, 'ch')
      .replace(/oo/g, 'o')
      .replace(/nn$/g, 'n')
      .replace(/ua/g, 'oa')
      .replace(/ue/g, 'oe')
      .replace(/ing$/g, 'eng')
      .replace(/ik$/g, 'ek');
  }

  function renderTopChart(words) {
    $topChartBars.innerHTML = '';
    const top = words.slice(0, 6);
    if (!top.length) return;
    const max = top[0].count || 1;
    top.forEach((w) => {
      const a = document.createElement('a');
      a.className = 'bar-row';
      a.href = `index.html?q=${encodeURIComponent(w.word)}`;

      const label = document.createElement('span');
      label.className = 'bar-word';
      label.lang = 'nan-Latn-pehoeji';
      label.textContent = w.word;

      const track = document.createElement('span');
      track.className = 'bar-track';
      const fill = document.createElement('span');
      fill.className = 'bar-fill';
      fill.style.width = `${Math.max(8, Math.round((w.count / max) * 100))}%`;
      track.appendChild(fill);

      const count = document.createElement('span');
      count.className = 'bar-count';
      count.textContent = numFmt.format(w.count);

      a.append(label, track, count);
      $topChartBars.appendChild(a);
    });
  }

  function getFilteredWords() {
    const qRaw = currentQuery.trim().toLowerCase().normalize('NFC');
    const qNorm = normalize(currentQuery);
    const qPoj = kplQueryToPoj(qNorm);

    const filtered = allWords.filter((w) => {
      if (currentTier === 'core' && w.count < 10) return false;
      if (currentTier === 'common' && (w.count < 3 || w.count > 9)) return false;
      if (currentTier === 'rare' && w.count > 2) return false;

      if (!qNorm) return true;
      const wNorm = w.norm || normalize(w.word);
      const wLower = w.word.toLowerCase().normalize('NFC');
      return (
        wLower.includes(qRaw) ||
        wNorm.includes(qNorm) ||
        (qPoj && wNorm.includes(qPoj))
      );
    });

    if (currentSort === 'songs') {
      filtered.sort((a, b) => (b.songCount || 0) - (a.songCount || 0) || b.count - a.count || a.word.localeCompare(b.word));
    } else if (currentSort === 'alpha') {
      filtered.sort((a, b) => (a.norm || a.word).localeCompare(b.norm || b.word) || a.word.localeCompare(b.word));
    } else {
      filtered.sort((a, b) => b.count - a.count || a.word.localeCompare(b.word));
    }

    return filtered;
  }

  function renderGrid() {
    const list = getFilteredWords();
    $grid.innerHTML = '';
    $resultCount.textContent = tr('wordResultCount', {
      shown: numFmt.format(list.length),
      total: numFmt.format(allWords.length),
    });

    if (!list.length) {
      const li = document.createElement('li');
      li.className = 'song-empty';
      li.style.gridColumn = '1 / -1';
      const p = document.createElement('p');
      p.textContent = tr('noWordsMatch');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = tr('resetFilters');
      btn.addEventListener('click', () => {
        currentQuery = '';
        currentTier = 'all';
        $search.value = '';
        $clearBtn.hidden = true;
        $tierBar.querySelectorAll('[data-tier]').forEach((b) => {
          b.setAttribute('aria-pressed', String(b.dataset.tier === 'all'));
        });
        renderGrid();
      });
      li.append(p, btn);
      $grid.appendChild(li);
      return;
    }

    const frag = document.createDocumentFragment();
    list.forEach((w) => {
      const li = document.createElement('li');
      li.className = 'word-card-item';

      const tierClass = w.count >= 10 ? 'tier-core' : w.count >= 3 ? 'tier-common' : 'tier-rare';
      const a = document.createElement('a');
      a.href = `index.html?q=${encodeURIComponent(w.word)}`;
      a.className = `word-pill ${tierClass}`;

      const top = document.createElement('span');
      top.className = 'word-pill-top';

      const wordSpan = document.createElement('span');
      wordSpan.className = 'word';
      wordSpan.lang = 'nan-Latn-pehoeji';
      wordSpan.textContent = w.word;

      const countSpan = document.createElement('span');
      countSpan.className = 'count';
      countSpan.textContent = `${w.count}×`;

      top.append(wordSpan, countSpan);

      const meta = document.createElement('span');
      meta.className = 'word-pill-meta';
      const sc = w.songCount || 1;
      meta.textContent = tr('songCountUnit', { n: sc });

      a.append(top, meta);
      li.appendChild(a);

      // ChhoeTaigi dictionary lookup (opens in a new tab)
      const chhoe = document.createElement('a');
      chhoe.target = '_blank';
      chhoe.rel = 'noopener noreferrer';
      chhoe.className = 'word-chhoe';
      chhoe.href = `https://chhoe.taigi.info/s?s=${encodeURIComponent(w.word)}&f=e&lmjf=pu&lmj=${encodeURIComponent(w.word)}`;
      chhoe.setAttribute('aria-label', tr('chhoeTaigi', { word: w.word }));
      chhoe.title = tr('chhoeTaigi', { word: w.word });
      chhoe.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h5v5M22 19l-7-7 7-7"/></svg><span>ChhoeTaigi</span>';
      li.appendChild(chhoe);
      frag.appendChild(li);
    });
    $grid.appendChild(frag);
  }

  // Events
  let debounce = null;
  $search.addEventListener('input', (e) => {
    currentQuery = e.target.value;
    $clearBtn.hidden = !currentQuery;
    clearTimeout(debounce);
    debounce = setTimeout(renderGrid, 100);
  });

  $search.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (e.isComposing || e.keyCode === 229) return;
      clearTimeout(debounce);
      renderGrid();
    } else if (e.key === 'Escape' && currentQuery) {
      e.preventDefault();
      currentQuery = '';
      $search.value = '';
      $clearBtn.hidden = true;
      renderGrid();
    }
  });

  $clearBtn.addEventListener('click', () => {
    currentQuery = '';
    $search.value = '';
    $clearBtn.hidden = true;
    renderGrid();
    $search.focus();
  });

  $tierBar.querySelectorAll('[data-tier]').forEach((btn) => {
    btn.addEventListener('click', () => {
      currentTier = btn.dataset.tier;
      $tierBar.querySelectorAll('[data-tier]').forEach((b) => {
        b.setAttribute('aria-pressed', String(b === btn));
      });
      renderGrid();
    });
  });

  $sort.addEventListener('change', (e) => {
    currentSort = e.target.value;
    renderGrid();
  });

  // Boot
  const params = new URLSearchParams(window.location.search);
  const initialQ = params.get('q') || '';
  if (initialQ) {
    currentQuery = initialQ;
    $search.value = initialQ;
    $clearBtn.hidden = false;
  }

  fetch('data/words.json', { cache: 'no-cache' })
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((data) => {
      allWords = data.words || [];
      $statUnique.textContent = numFmt.format(data.uniqueWords || allWords.length);
      $statSongs.textContent = numFmt.format(data.songs || 0);
      $statTokens.textContent = numFmt.format(data.totalTokens || 0);
      renderTopChart(allWords);
      renderGrid();
    })
    .catch((err) => {
      console.error('Failed to load words.json:', err);
      $resultCount.textContent = tr('failedVocab');
    });

  if (window.PehoejiI18n) {
    window.PehoejiI18n.onChange(() => {
      if (allWords.length) renderGrid();
    });
  }
})();
