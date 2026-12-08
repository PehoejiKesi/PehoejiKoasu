/* ============================================================
   Pehoeji Koasu (Pe̍h-ōe-jī Koa-sû) — app.js
   YouTube IFrame Player + synced POJ/Hanji lyrics + ranked
   full-text search (POJ, ASCII, KPL-tolerant, Hanji) +
   tag filters + line looping + corpus word inspector
   ============================================================ */

const SONGS = window.PEHOEJI_SONGS || [];
const PLAYBACK_MODE_KEY = 'poj-playback-mode';
const PLAYBACK_SPEED_KEY = 'poj-playback-speed';

const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);
const trTag = (tag) => (window.PehoejiI18n ? window.PehoejiI18n.formatTag(tag) : tag);

let lastInspectedWord = null;
let lastPlayerError = null;
let ccClearedVideoId = null;

// State
let player = null;
let playerReady = false;
let ytApiReady = false;
let pendingVideo = null; // { id, autoplay }
let currentSong = null;
let pendingSongLoad = null;
let playingVideoId = null;
let playbackMode = getStoredPlaybackMode();
let playbackSpeedPending = true;
let shuffleQueue = [];
let pollTimer = null;
let lastShownIndex = -1;
let loopLine = false;
let isScrubbing = false;
let activeQuery = '';
let activeTag = '';
let searchIndex = {}; // slug -> parsed song document
let corpusWords = new Map(); // lowercased word -> { word, count, songCount, norm }

// DOM refs
const $songList = document.getElementById('songList');
const $catalogCount = document.getElementById('catalogCount');
const $songSearch = document.getElementById('songSearch');
const $btnClearSearch = document.getElementById('btnClearSearch');
const $tagBar = document.getElementById('tagBar');
const $filterBanner = document.getElementById('filterBanner');
const $filterBannerText = document.getElementById('filterBannerText');
const $btnResetFilters = document.getElementById('btnResetFilters');

const $songTitle = document.getElementById('songTitle');
const $songMeta = document.getElementById('songMeta');
const $songTags = document.getElementById('songTags');
const $lyrics = document.getElementById('lyrics');
const $lyricsStatus = document.getElementById('lyricsStatus');
const $timeElapsed = document.getElementById('timeElapsed');
const $timeDuration = document.getElementById('timeDuration');
const $seekSlider = document.getElementById('seekSlider');
const $scrubberTicks = document.getElementById('scrubberTicks');

const $nowLyricTime = document.getElementById('nowLyricTime');
const $nowLyricSourceBadge = document.getElementById('nowLyricSourceBadge');
const $nowLyricPos = document.getElementById('nowLyricPos');
const $nowLyricKaraokeWrap = document.getElementById('nowLyricKaraokeWrap');
const $karaokeDot = document.getElementById('karaokeDot');
const $nowLyricCurrent = document.getElementById('nowLyricCurrent');
const $nowLyricNextBox = document.getElementById('nowLyricNextBox');
const $nowLyricNext = document.getElementById('nowLyricNext');

let karaokeState = null; // { segIndex, start, singEnd, words: [{ start, end, el }] }
let karaokeRaf = null;
let lastClockSec = 0;
let lastClockPerf = 0;
let lastPlaybackRate = 1;

const $btnPlayPause = document.getElementById('btnPlayPause');
const $iconPlay = document.getElementById('iconPlay');
const $iconPause = document.getElementById('iconPause');
const $playPauseLabel = document.getElementById('playPauseLabel');
const $btnPrev = document.getElementById('btnPrevLine');
const $btnReplay = document.getElementById('btnReplayLine');
const $btnNext = document.getElementById('btnNextLine');
const $btnLoop = document.getElementById('btnLoopLine');
const $btnShuffleSongs = document.getElementById('btnShuffleSongs');
const $btnRepeatSong = document.getElementById('btnRepeatSong');
const $btnReload = document.getElementById('btnReload');
const $btnEditSong = document.getElementById('btnEditSong');
const $playbackSpeed = document.getElementById('playbackSpeed');

const $playerFallback = document.getElementById('playerFallback');
const $playerFallbackMsg = document.getElementById('playerFallbackMsg');
const $playerFallbackLink = document.getElementById('playerFallbackLink');

const $wordInspector = document.getElementById('wordInspector');
const $inspectorWord = document.getElementById('inspectorWord');
const $inspectorStats = document.getElementById('inspectorStats');
const $btnFilterByWord = document.getElementById('btnFilterByWord');
const $linkWordWall = document.getElementById('linkWordWall');
const $btnCloseInspector = document.getElementById('btnCloseInspector');
const $lineWordsBar = document.getElementById('lineWordsBar');
const $lineWordsList = document.getElementById('lineWordsList');

const $catalogPanel = document.getElementById('catalogPanel');
const $btnMobileCatalog = document.getElementById('btnMobileCatalog');
const $btnCloseMobileCatalog = document.getElementById('btnCloseMobileCatalog');
const $mobileCurrentSong = document.getElementById('mobileCurrentSong');
const $btnFocusMode = document.getElementById('btnFocusMode');
const $iconFocusEnter = document.getElementById('iconFocusEnter');
const $iconFocusExit = document.getElementById('iconFocusExit');
const $focusModeLabel = document.getElementById('focusModeLabel');
const $liveAnnouncer = document.getElementById('liveAnnouncer');
let focusMode = false;

// ============================================================
// Unicode POJ Normalization & Search Helpers
// ============================================================
function normalize(s) {
  if (!s) return '';
  return String(s)
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[ⁿᴺ]/g, 'n')
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff\u3400-\u4dbf\- ]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function normalizeLoose(s) {
  return normalize(s).replace(/-/g, ' ').replace(/\s+/g, ' ').trim();
}

// Allow users typing KPL spellings (ts, tsh, oo, nn, ua, ue, ing, ik) to match POJ
function kplQueryToPoj(normStr) {
  if (!normStr) return '';
  return normStr
    .replace(/\btsh/g, 'chh')
    .replace(/\bts/g, 'ch')
    .replace(/oo/g, 'o')
    .replace(/nn\b/g, 'n')
    .replace(/ua/g, 'oa')
    .replace(/ue/g, 'oe')
    .replace(/ing\b/g, 'eng')
    .replace(/ik\b/g, 'ek');
}

const STRIP_RE = /^[\s.,!?:;"'“”‘’「」『』()\[\]{}……—–·~]+|[\s.,!?:;"'“”‘’「」『』()\[\]{}……—–·~]+$/g;

function segmentPoJ(text) {
  if (!text) return [];
  return text
    .split(/\s+/)
    .map((tok) => tok.replace(STRIP_RE, '').normalize('NFC'))
    .filter((tok) => tok && !/^[\d:\[\]]+$/.test(tok));
}

function formatDuration(sec) {
  if (typeof sec !== 'number' || !Number.isFinite(sec) || sec < 0) return '0:00';
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

function parseTime(str) {
  const m = String(str).trim().match(/^(\d+):(\d{2})$/);
  if (!m) return null;
  return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
}

function capitalizePojLine(line) {
  if (!line) return '';
  return line.replace(/(\p{L}\p{Mn}*)/u, (cluster) => {
    const nfd = cluster.normalize('NFD');
    return (nfd[0].toUpperCase() + nfd.slice(1)).normalize('NFC');
  });
}

function parseSongMd(text) {
  const front = {};
  let body = text;
  const fmMatch = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (fmMatch) {
    fmMatch[1].split(/\r?\n/).forEach((line) => {
      const idx = line.indexOf(':');
      if (idx > 0) {
        front[line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
      }
    });
    body = text.slice(fmMatch[0].length);
  }

  const segs = [];
  const pojLines = [];

  body.split(/\r?\n/).forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const tsMatch = line.match(/^\[([^\]]+)\]\s*(.*)$/);
    if (!tsMatch) return;
    const start = parseTime(tsMatch[1]);
    if (start === null) return;

    const rest = tsMatch[2];
    const pipe = rest.indexOf(' | ');
    const poj = capitalizePojLine((pipe > 0 ? rest.slice(0, pipe) : rest).trim());

    segs.push({ start, end: null, poj });
    pojLines.push(poj);
  });

  // Compute end timestamps (next strictly greater start time)
  for (let i = 0; i < segs.length; i++) {
    let nextEnd = null;
    for (let j = i + 1; j < segs.length; j++) {
      if (segs[j].start > segs[i].start) {
        nextEnd = segs[j].start;
        break;
      }
    }
    segs[i].end = nextEnd;
  }

  const pojText = pojLines.join(' ');
  const tokens = segmentPoJ(pojText);
  const normTokens = tokens.map((t) => normalize(t));
  const hasTimedLyrics = segs.some((s) => s.start > 0);

  return {
    front,
    segments: segs,
    pojText,
    tokens,
    normTokens,
    hasTimedLyrics,
  };
}

function announce(msg) {
  if (!$liveAnnouncer) return;
  $liveAnnouncer.textContent = '';
  requestAnimationFrame(() => {
    $liveAnnouncer.textContent = msg;
  });
}

// ============================================================
// Ranked Search (POJ, ASCII, KPL-tolerant, Hanji, Tags)
// ============================================================
function subsequenceScore(haystack, needle) {
  if (!needle || !haystack || needle.length < 2) return 0;
  let h = 0;
  let matched = 0;
  let streak = 0;
  let bestStreak = 0;
  for (let n = 0; n < needle.length; n++) {
    const ch = needle[n];
    let found = false;
    while (h < haystack.length) {
      if (haystack[h] === ch) {
        matched++;
        streak++;
        if (streak > bestStreak) bestStreak = streak;
        h++;
        found = true;
        break;
      }
      streak = 0;
      h++;
    }
    if (!found) break;
  }
  if (matched < needle.length) return 0;
  return 20 + bestStreak * 4;
}

function searchSongs(query, tagFilter) {
  const qNorm = normalize(query);
  const qLoose = normalizeLoose(query);
  const qPoj = kplQueryToPoj(qNorm);
  const variants = [...new Set([qNorm, qLoose, qPoj].filter(Boolean))];
  const terms = qLoose ? qLoose.split(' ').filter(Boolean) : [];
  const results = [];

  for (let i = 0; i < SONGS.length; i++) {
    const meta = SONGS[i];
    if (tagFilter === 'cover' && !searchIndex[meta.file]?.coverArtists?.length) continue;

    if (!variants.length) {
      results.push({ song: meta, score: SONGS.length - i, matchLine: null });
      continue;
    }

    const doc = searchIndex[meta.file] || {
      titleNorm: normalize(meta.title),
      artistNorm: normalize(meta.artist),
      tagsNorm: '',
      pojNorm: '',
      pojLoose: '',
      normTokens: [],
      segments: [],
    };

    let score = 0;
    let matchLine = null;

    for (const v of variants) {
      if (doc.titleNorm.includes(v)) score = Math.max(score, 260);
      if (doc.artistNorm.includes(v)) score = Math.max(score, 200);
      if (doc.tagsNorm.includes(v)) score = Math.max(score, 170);

      // Exact POJ token count (critical for Word Wall ?q=<word> clicks)
      let exactCount = 0;
      for (const tok of doc.normTokens) {
        if (tok === v) exactCount++;
      }
      if (exactCount > 0) {
        score = Math.max(score, 150 + Math.min(exactCount, 20) * 4);
      }

      if (doc.pojNorm.includes(v) || doc.pojLoose.includes(v)) {
        score = Math.max(score, 120);
      }
    }

    // Multi-word query across combined fields
    if (score === 0 && terms.length > 1) {
      const combined = `${doc.titleNorm} ${doc.artistNorm} ${doc.tagsNorm} ${doc.pojLoose}`;
      const allFound = terms.every((t) => combined.includes(t) || combined.includes(kplQueryToPoj(t)));
      if (allFound) score = 100;
    }

    // Gentle fuzzy fallback on title + artist + tags only
    if (score === 0 && qNorm.length >= 2) {
      const shortMeta = `${doc.titleNorm} ${doc.artistNorm} ${doc.tagsNorm}`;
      const fz = subsequenceScore(shortMeta, qNorm);
      if (fz > 0) score = fz;
    }

    if (score > 0) {
      // Find first lyric line matching the query to show as a preview snippet
      if (doc.segments && doc.segments.length) {
        for (const seg of doc.segments) {
          const linePoj = normalize(seg.poj);
          const lineLoose = normalizeLoose(seg.poj);
          if (variants.some((v) => linePoj.includes(v) || lineLoose.includes(v))) {
            matchLine = seg.poj;
            break;
          }
        }
      }
      results.push({ song: meta, score, matchLine });
    }
  }

  if (variants.length) {
    results.sort((a, b) => b.score - a.score);
  }
  return results;
}

// ============================================================
// URL State Sync
// ============================================================
function updateUrlState() {
  const url = new URL(window.location.href);
  if (currentSong) url.searchParams.set('song', currentSong.file);
  else url.searchParams.delete('song');

  if (activeQuery.trim()) url.searchParams.set('q', activeQuery.trim());
  else url.searchParams.delete('q');

  if (activeTag) url.searchParams.set('tag', activeTag);
  else url.searchParams.delete('tag');

  window.history.replaceState(null, '', url.toString());
}

// ============================================================
// Render Catalog & Tag Chips
// ============================================================
function renderTagBar() {
  const tagIds = ['', 'cover'];
  const buttons = document.createDocumentFragment();
  tagIds.forEach((id) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'tag-chip';
    btn.textContent = trTag(id);
    btn.setAttribute('aria-pressed', String(activeTag === id));
    btn.addEventListener('click', () => {
      activeTag = activeTag === id ? '' : id;
      renderTagBar();
      $tagBar.querySelector('[aria-pressed="true"]').focus();
      applyFilters();
      updateUrlState();
    });
    buttons.appendChild(btn);
  });
  $tagBar.replaceChildren(buttons);
}

function renderCatalog(results) {
  $songList.innerHTML = '';
  const total = SONGS.length;
  const shown = results.length;

  $catalogCount.textContent = shown === total
    ? tr('songsCount', { total })
    : tr('songsCountFiltered', { shown, total });

  const hasFilter = Boolean(activeQuery.trim() || activeTag);
  if (hasFilter) {
    const parts = [];
    if (activeQuery.trim()) parts.push(`“${activeQuery.trim()}”`);
    if (activeTag) parts.push(`#${trTag(activeTag)}`);
    $filterBannerText.textContent = tr('filteredBy', { parts: parts.join(' + '), shown });
    $filterBanner.hidden = false;
  } else {
    $filterBanner.hidden = true;
  }

  if (!shown) {
    const li = document.createElement('li');
    li.className = 'song-empty';
    const msg = document.createElement('p');
    msg.textContent = tr('noSongsMatch');
    const resetBtn = document.createElement('button');
    resetBtn.type = 'button';
    resetBtn.textContent = tr('showAllSongs', { total });
    resetBtn.addEventListener('click', resetFilters);
    li.appendChild(msg);
    li.appendChild(resetBtn);
    $songList.appendChild(li);
    return;
  }

  results.forEach(({ song, matchLine }, idx) => {
    const li = document.createElement('li');
    li.className = 'song-item';

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'song-btn';
    btn.dataset.file = song.file;
    btn.dataset.videoId = song.id;

    const isActive = currentSong && currentSong.file === song.file;
    if (isActive) btn.setAttribute('aria-current', 'true');

    const num = document.createElement('span');
    num.className = 'song-num';
    num.textContent = String(idx + 1);

    const name = document.createElement('span');
    name.className = 'song-name';
    name.textContent = song.title;

    const dur = document.createElement('span');
    dur.className = 'song-dur';
    dur.textContent = formatDuration(song.duration);

    const artist = document.createElement('span');
    artist.className = 'song-artist';
    artist.textContent = song.artist;

    btn.append(num, name, dur, artist);

    const coverArtists = searchIndex[song.file]?.coverArtists || [];
    if (coverArtists.length) {
      const credit = document.createElement('span');
      credit.className = 'song-artist song-cover-credit';
      credit.textContent = tr('coverCredit', { names: coverArtists.join(', ') });
      btn.appendChild(credit);
    }

    if (matchLine && activeQuery.trim()) {
      const snip = document.createElement('span');
      snip.className = 'song-match-snippet';
      snip.lang = 'nan-Latn-pehoeji';
      snip.textContent = matchLine;
      btn.appendChild(snip);
    }

    btn.addEventListener('click', () => {
      loadSong(song.file, { autoplay: true });
      collapseMobileCatalog();
    });

    li.appendChild(btn);
    $songList.appendChild(li);
  });
}

function applyFilters(announceUpdate = false) {
  const results = searchSongs(activeQuery, activeTag);
  renderCatalog(results);
  if ($btnClearSearch) $btnClearSearch.hidden = !activeQuery;
  if (announceUpdate) {
    announce(tr('annFiltered', { shown: results.length, total: SONGS.length }));
  }
  // Re-highlight search terms in currently loaded song lyrics
  if (currentSong) {
    renderLyrics(currentSong.segments);
    if (lastShownIndex >= 0) highlightActiveRow(lastShownIndex, false);
  }
  return results;
}

function resetFilters() {
  activeQuery = '';
  activeTag = '';
  if ($songSearch) $songSearch.value = '';
  renderTagBar();
  applyFilters(true);
  updateUrlState();
}

// ============================================================
// Mobile Catalog Drawer Toggle
// ============================================================
function isMobileLayout() {
  return window.matchMedia('(max-width: 859px)').matches;
}

function setMobileCatalogOpen(open) {
  $catalogPanel.setAttribute('data-mobile-collapsed', String(!open));
  $btnMobileCatalog.setAttribute('aria-expanded', String(open));
}

function collapseMobileCatalog() {
  if (isMobileLayout()) {
    setMobileCatalogOpen(false);
  }
}

$btnMobileCatalog.addEventListener('click', () => {
  const collapsed = $catalogPanel.getAttribute('data-mobile-collapsed') === 'true';
  setMobileCatalogOpen(collapsed);
});

if ($btnCloseMobileCatalog) {
  $btnCloseMobileCatalog.addEventListener('click', () => setMobileCatalogOpen(false));
}

function setSvgVisible(el, visible) {
  if (!el) return;
  if (visible) el.removeAttribute('hidden');
  else el.setAttribute('hidden', '');
}

function setFocusMode(enabled) {
  focusMode = Boolean(enabled);
  if (focusMode) {
    document.documentElement.setAttribute('data-focus-mode', 'true');
    setMobileCatalogOpen(false);
  } else {
    document.documentElement.removeAttribute('data-focus-mode');
  }
  if ($btnFocusMode) $btnFocusMode.setAttribute('aria-pressed', String(focusMode));
  setSvgVisible($iconFocusEnter, !focusMode);
  setSvgVisible($iconFocusExit, focusMode);
  if ($focusModeLabel) $focusModeLabel.textContent = focusMode ? tr('exitFit') : tr('bestFit');
  announce(focusMode ? tr('annFocusOn') : tr('annFocusOff'));
}

if ($btnFocusMode) {
  $btnFocusMode.addEventListener('click', () => setFocusMode(!focusMode));
}

// ============================================================
// Load & Render Song + Lyrics
// ============================================================
function createHighlightedFragment(text, query) {
  const frag = document.createDocumentFragment();
  if (!query || !query.trim() || !text) {
    frag.appendChild(document.createTextNode(text || ''));
    return frag;
  }

  const qNorm = normalize(query);
  const qPoj = kplQueryToPoj(qNorm);
  const targets = [...new Set([qNorm, qPoj].filter(Boolean))];
  if (!targets.length) {
    frag.appendChild(document.createTextNode(text));
    return frag;
  }

  // Split by whitespace while preserving separators so POJ words highlight cleanly
  const parts = text.split(/(\s+)/);
  parts.forEach((part) => {
    if (!part || /^\s+$/.test(part)) {
      frag.appendChild(document.createTextNode(part));
      return;
    }
    const pNorm = normalize(part);
    const hit = targets.some((t) => pNorm === t || (t.length >= 2 && pNorm.includes(t)));
    if (hit) {
      const mark = document.createElement('mark');
      mark.className = 'search-hit';
      mark.textContent = part;
      frag.appendChild(mark);
    } else {
      frag.appendChild(document.createTextNode(part));
    }
  });
  return frag;
}

function renderSongTags(isCover) {
  $songTags.replaceChildren();
  if (!isCover) return;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'meta-tag';
  const label = trTag('cover');
  btn.textContent = label;
  btn.title = tr('filterByTagTitle', { tag: label });
  btn.addEventListener('click', () => {
    activeTag = 'cover';
    activeQuery = '';
    $songSearch.value = '';
    renderTagBar();
    applyFilters(true);
    updateUrlState();
    if (isMobileLayout()) setMobileCatalogOpen(true);
  });
  $songTags.appendChild(btn);
}

function renderLyrics(segs) {
  $lyrics.innerHTML = '';
  if (!segs || !segs.length) {
    const li = document.createElement('li');
    li.className = 'lyrics-placeholder';
    li.textContent = tr('noLyricsYet');
    $lyrics.appendChild(li);
    return;
  }

  segs.forEach((seg, i) => {
    const li = document.createElement('li');
    li.className = 'lyric-item';

    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'lyric-row';
    row.dataset.index = String(i);
    row.setAttribute('aria-label', tr('jumpToLine', { ts: formatDuration(seg.start), poj: seg.poj }));

    const ts = document.createElement('span');
    ts.className = 'lyric-ts';
    ts.textContent = formatDuration(seg.start);

    const col = document.createElement('span');
    col.className = 'lyric-text-col';

    const pojEl = document.createElement('span');
    pojEl.className = 'lyric-poj';
    pojEl.lang = 'nan-Latn-pehoeji';
    pojEl.appendChild(createHighlightedFragment(seg.poj, activeQuery));
    col.appendChild(pojEl);

    row.append(ts, col);
    row.addEventListener('click', () => {
      seekToLine(i, true);
    });

    li.appendChild(row);
    $lyrics.appendChild(li);
  });
}

function renderLineWordsBar(lineIndex) {
  if (!$lineWordsBar || !$lineWordsList) return;
  if (!currentSong || !currentSong.segments.length) {
    $lineWordsBar.hidden = true;
    return;
  }
  const idx = lineIndex >= 0 ? lineIndex : 0;
  const seg = currentSong.segments[idx];
  if (!seg) {
    $lineWordsBar.hidden = true;
    return;
  }
  const uniqueTokens = [...new Set(segmentPoJ(seg.poj).map((t) => t.toLowerCase()))];
  if (!uniqueTokens.length) {
    $lineWordsBar.hidden = true;
    return;
  }
  $lineWordsList.innerHTML = '';
  uniqueTokens.forEach((tok) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'line-word-chip';
    btn.lang = 'nan-Latn-pehoeji';
    btn.textContent = tok;
    btn.addEventListener('click', () => openWordInspector(tok));
    $lineWordsList.appendChild(btn);
  });
  $lineWordsBar.hidden = false;
}

function openWordInspector(word) {
  lastInspectedWord = word;
  const key = word.toLowerCase().normalize('NFC');
  const info = corpusWords.get(key);
  $inspectorWord.textContent = word;
  if (info) {
    $inspectorStats.textContent = tr('wordStats', { count: info.count, songs: info.songCount });
  } else {
    $inspectorStats.textContent = tr('wordStatsFallback');
  }
  $btnFilterByWord.onclick = () => {
    activeQuery = word;
    activeTag = '';
    $songSearch.value = word;
    renderTagBar();
    applyFilters(true);
    updateUrlState();
    $wordInspector.hidden = true;
    lastInspectedWord = null;
  };
  $linkWordWall.href = `words.html?q=${encodeURIComponent(word)}`;
  $wordInspector.hidden = false;
}

$btnCloseInspector.addEventListener('click', () => {
  $wordInspector.hidden = true;
  lastInspectedWord = null;
});

function setControlsEnabled(enabled) {
  [$btnPlayPause, $btnPrev, $btnReplay, $btnNext, $btnLoop, $seekSlider, $playbackSpeed].forEach((b) => {
    if (b) b.disabled = !enabled;
  });
}

function syncSliderUI(now, duration) {
  if (!$seekSlider) return;
  const max = Math.max(1, Math.round(duration || 100));
  const clamped = Math.max(0, Math.min(max, Number.isFinite(now) ? now : 0));
  $seekSlider.min = '0';
  $seekSlider.max = String(max);
  if (!isScrubbing) {
    $seekSlider.value = String(clamped);
  }
  $seekSlider.style.setProperty('--attr-min', '0');
  $seekSlider.style.setProperty('--attr-max', String(max));
  $seekSlider.style.setProperty('--control-value', String(isScrubbing ? Number($seekSlider.value) : clamped));
  $seekSlider.setAttribute('aria-valuetext', tr('seekValueText', { cur: formatDuration(clamped), max: formatDuration(max) }));
  if ($timeElapsed) $timeElapsed.textContent = formatDuration(isScrubbing ? Number($seekSlider.value) : clamped);
  if ($timeDuration) $timeDuration.textContent = formatDuration(max);
}

function renderScrubberTicks(segs, duration) {
  if (!$scrubberTicks) return;
  $scrubberTicks.innerHTML = '';
  if (!segs || !segs.length || !duration) return;
  segs.forEach((seg) => {
    if (seg.start <= 0 || seg.start >= duration) return;
    const tick = document.createElement('span');
    tick.className = 'scrubber-tick';
    tick.style.left = `${(seg.start / duration) * 100}%`;
    $scrubberTicks.appendChild(tick);
  });
}

function hasSongWordData() {
  return Boolean(
    currentSong
    && currentSong.wordData
    && Array.isArray(currentSong.wordData.lines)
    && currentSong.wordData.lines.length > 0
  );
}

function getPreferredTimecodeMode() {
  return window.PehoejiPrefs ? window.PehoejiPrefs.getTimecodeMode() : 'word';
}

// Effective mode: default per-word when data exists, auto-fallback to sentence mode when no per-word data
function isKaraokeEnabled() {
  return getPreferredTimecodeMode() === 'word' && hasSongWordData();
}

function updateSourceBadge() {
  const hasWord = hasSongWordData();
  const preferred = getPreferredTimecodeMode();
  const effective = (preferred === 'word' && hasWord) ? 'word' : 'sentence';

  // Sync both the inline spotlight mini-switch and Display dialog toggle;
  // gray out & disable per-word option when the current song lacks word timecodes
  document.querySelectorAll('[data-timecode-mode-choice]').forEach((btn) => {
    const choice = btn.dataset.timecodeModeChoice;
    btn.setAttribute('aria-pressed', String(choice === effective));
    if (choice === 'word') {
      btn.disabled = !hasWord;
      btn.classList.toggle('is-unavailable', !hasWord);
      btn.title = hasWord ? '' : tr('tcWordUnavailableTitle');
    } else {
      btn.disabled = false;
      btn.classList.remove('is-unavailable');
    }
  });

  if ($nowLyricKaraokeWrap) {
    $nowLyricKaraokeWrap.classList.toggle('is-intro-mode', effective !== 'word' || !karaokeState);
  }
  if (effective !== 'word') {
    hideKaraokeDot();
  }

  if (!$nowLyricSourceBadge) return;
  if (!currentSong || !currentSong.segments.length) {
    $nowLyricSourceBadge.hidden = true;
    return;
  }
  if (effective === 'word') {
    $nowLyricSourceBadge.textContent = tr('tcSourceExact');
    $nowLyricSourceBadge.classList.add('is-exact');
    $nowLyricSourceBadge.hidden = false;
  } else {
    $nowLyricSourceBadge.hidden = true;
  }
}

function hideKaraokeDot() {
  if ($karaokeDot) $karaokeDot.hidden = true;
}

function clearKaraokeClasses() {
  if (!karaokeState) return;
  karaokeState.words.forEach((w) => {
    w.el.classList.remove('is-sung', 'is-singing');
  });
}

function buildKaraokeWords(seg, segIndex) {
  $nowLyricCurrent.innerHTML = '';
  const wordLine = currentSong && currentSong.wordData && Array.isArray(currentSong.wordData.lines)
    ? currentSong.wordData.lines[segIndex]
    : null;

  // Use exact word timecode data from songs-words/<slug>.json when available
  if (wordLine && Array.isArray(wordLine.words) && wordLine.words.length) {
    const words = [];
    wordLine.words.forEach((w, idx) => {
      if (idx > 0) $nowLyricCurrent.appendChild(document.createTextNode(' '));
      const span = document.createElement('span');
      span.className = 'karaoke-word';
      span.appendChild(createHighlightedFragment(w.text, activeQuery));
      $nowLyricCurrent.appendChild(span);
      words.push({
        el: span,
        start: Number(w.start) || seg.start,
        end: Number(w.end) || ((Number(w.start) || seg.start) + 0.4),
      });
    });
    const lastWord = words[words.length - 1];
    karaokeState = {
      segIndex,
      source: 'exact',
      start: words[0].start,
      singEnd: lastWord ? lastWord.end : seg.start + 1,
      words,
    };
    updateSourceBadge();
    return;
  }

  // No per-word timecode data: render pure sentence mode cleanly (auto-fallback)
  karaokeState = null;
  $nowLyricCurrent.appendChild(createHighlightedFragment(seg.poj, activeQuery));
  updateSourceBadge();
}

function renderKaraokeAtTime(nowSec, isPlaying) {
  const enabled = isKaraokeEnabled();
  if ($nowLyricKaraokeWrap) {
    $nowLyricKaraokeWrap.classList.toggle('is-intro-mode', !karaokeState || !enabled);
  }
  if (!karaokeState || !karaokeState.words.length || !enabled) {
    clearKaraokeClasses();
    hideKaraokeDot();
    return;
  }

  const { words, start, singEnd } = karaokeState;
  let wIdx = 0;
  let progress = 0;
  let finished = false;

  if (nowSec >= singEnd) {
    wIdx = words.length - 1;
    progress = 1;
    finished = true;
  } else if (nowSec > start) {
    for (let i = 0; i < words.length; i++) {
      if (nowSec <= words[i].end || i === words.length - 1) {
        wIdx = i;
        const spanDur = Math.max(0.05, words[i].end - words[i].start);
        progress = Math.max(0, Math.min(1, (nowSec - words[i].start) / spanDur));
        break;
      }
    }
  }

  for (let i = 0; i < words.length; i++) {
    const el = words[i].el;
    if (finished) {
      el.classList.add('is-sung');
      el.classList.remove('is-singing');
    } else if (i < wIdx) {
      el.classList.add('is-sung');
      el.classList.remove('is-singing');
    } else if (i === wIdx) {
      el.classList.remove('is-sung');
      el.classList.add('is-singing');
    } else {
      el.classList.remove('is-sung', 'is-singing');
    }
  }

  if (!$karaokeDot || !$nowLyricKaraokeWrap) return;
  const wrapRect = $nowLyricKaraokeWrap.getBoundingClientRect();
  if (!wrapRect.width) {
    hideKaraokeDot();
    return;
  }

  const curRect = words[wIdx].el.getBoundingClientRect();
  const nextWord = words[wIdx + 1];
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const isCompact = window.innerWidth < 860;
  const dotOffset = isCompact ? 10 : 12;
  const arcHeight = reducedMotion ? 0 : (isCompact ? 9 : 12);

  const curX = (curRect.left - wrapRect.left) + (curRect.width / 2);
  const curY = (curRect.top - wrapRect.top) - dotOffset;

  let x = curX;
  let y = curY;
  let sx = 1;
  let sy = 1;

  if (isPlaying && !finished) {
    if (nextWord) {
      const nextRect = nextWord.el.getBoundingClientRect();
      const nextX = (nextRect.left - wrapRect.left) + (nextRect.width / 2);
      const nextY = (nextRect.top - wrapRect.top) - dotOffset;
      x = curX + (nextX - curX) * progress;
      y = curY + (nextY - curY) * progress - Math.sin(Math.PI * progress) * arcHeight;
    } else {
      y = curY - Math.sin(Math.PI * Math.min(1, progress * 1.35)) * (arcHeight * 0.65);
    }
    if (!reducedMotion && progress < 0.14) {
      sx = 1.15;
      sy = 0.86;
    }
  }

  $karaokeDot.hidden = false;
  $karaokeDot.classList.toggle('is-resting', finished || !isPlaying);
  $karaokeDot.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) scale(${sx}, ${sy})`;
}

function stopKaraokeLoop() {
  if (karaokeRaf !== null) {
    cancelAnimationFrame(karaokeRaf);
    karaokeRaf = null;
  }
}

function startKaraokeLoop() {
  stopKaraokeLoop();
  const tick = () => {
    if (!player || !playerReady || !currentSong) {
      karaokeRaf = null;
      return;
    }
    let playing = false;
    try {
      playing = player.getPlayerState() === 1;
      const ytNow = player.getCurrentTime();
      if (Number.isFinite(ytNow)) {
        const nowPerf = performance.now();
        // Smooth sub-frame interpolation between YouTube clock ticks
        if (Math.abs(ytNow - lastClockSec) > 0.001) {
          lastClockSec = ytNow;
          lastClockPerf = nowPerf;
        }
        const elapsed = Math.min(0.35, (nowPerf - lastClockPerf) / 1000);
        const smoothNow = playing ? lastClockSec + elapsed * lastPlaybackRate : ytNow;
        renderKaraokeAtTime(smoothNow, playing);
      }
    } catch (_) {}

    if (playing) {
      karaokeRaf = requestAnimationFrame(tick);
    } else {
      karaokeRaf = null;
    }
  };
  karaokeRaf = requestAnimationFrame(tick);
}

function updateNowLyricStage(index) {
  if (!$nowLyricCurrent) return;
  if (!currentSong || !currentSong.segments.length) {
    karaokeState = null;
    updateSourceBadge();
    hideKaraokeDot();
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    $nowLyricTime.textContent = '0:00';
    $nowLyricPos.textContent = tr('noLyrics');
    $nowLyricCurrent.textContent = tr('selectSongPrompt');
    $nowLyricCurrent.classList.add('is-intro');
    if ($nowLyricNextBox) $nowLyricNextBox.hidden = true;
    return;
  }

  const segs = currentSong.segments;
  if (index < 0) {
    karaokeState = null;
    updateSourceBadge();
    hideKaraokeDot();
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    const first = segs[0];
    $nowLyricTime.textContent = formatDuration(first.start);
    $nowLyricPos.textContent = tr('introPos', { total: segs.length });
    $nowLyricCurrent.textContent = tr('introText', { start: formatDuration(first.start) });
    $nowLyricCurrent.classList.add('is-intro');
    $nowLyricNext.textContent = first.poj;
    if ($nowLyricNextBox) $nowLyricNextBox.hidden = false;
    return;
  }

  const seg = segs[index];
  const nextSeg = segs[index + 1];
  $nowLyricTime.textContent = formatDuration(seg.start);
  $nowLyricPos.textContent = tr('linePos', { cur: index + 1, total: segs.length });
  $nowLyricCurrent.classList.remove('is-intro');
  buildKaraokeWords(seg, index);

  if (isKaraokeEnabled() && karaokeState) {
    let nowSec = seg.start;
    let isPlaying = false;
    if (player && playerReady) {
      try {
        const t = player.getCurrentTime();
        if (Number.isFinite(t) && t >= seg.start) nowSec = t;
        isPlaying = player.getPlayerState() === 1;
      } catch (_) {}
    }
    requestAnimationFrame(() => renderKaraokeAtTime(nowSec, isPlaying));
  } else {
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    hideKaraokeDot();
  }

  if (nextSeg) {
    $nowLyricNext.textContent = nextSeg.poj;
    if ($nowLyricNextBox) $nowLyricNextBox.hidden = false;
  } else if ($nowLyricNextBox) {
    $nowLyricNextBox.hidden = true;
  }
}

function recomputeSegmentEnds(segs) {
  for (let i = 0; i < segs.length; i++) {
    let nextEnd = null;
    for (let j = i + 1; j < segs.length; j++) {
      if (segs[j].start > segs[i].start) {
        nextEnd = segs[j].start;
        break;
      }
    }
    segs[i].end = nextEnd;
  }
}

function clearPlayerFallback() {
  $playerFallback.hidden = true;
  lastPlayerError = null;
}

function showPlayerFallback(videoId, code) {
  lastPlayerError = { videoId, code };
  const reasonMap = {
    2: tr('ytErr2'),
    5: tr('ytErr5'),
    100: tr('ytErr100'),
    101: tr('ytErr101'),
    150: tr('ytErr101'),
    153: tr('ytErr153'),
  };
  const detail = reasonMap[code] || tr('ytErrOther', { code });
  $playerFallbackMsg.textContent = detail;
  $playerFallbackLink.href = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`;
  $playerFallback.hidden = false;
}

function renderCurrentSongMeta() {
  if (!currentSong) return;
  $songMeta.innerHTML = '';
  const artistEl = document.createElement('span');
  artistEl.textContent = currentSong.artist;
  $songMeta.appendChild(artistEl);
  if (currentSong.coverArtists.length) {
    artistEl.textContent = tr('originalCredit', { name: currentSong.artist });
    const credit = document.createElement('span');
    credit.textContent = tr('coverCredit', { names: currentSong.coverArtists.join(', ') });
    $songMeta.appendChild(credit);
  }
  const durBadge = document.createElement('span');
  durBadge.className = 'stage-meta-badge';
  durBadge.textContent = formatDuration(currentSong.duration);
  const linesBadge = document.createElement('span');
  linesBadge.className = 'stage-meta-badge';
  linesBadge.textContent = tr('linesBadge', { count: currentSong.segments.length });
  $songMeta.append(durBadge, linesBadge);
  renderSongTags(currentSong.coverArtists.length > 0);

  if (currentSong.hasTimedLyrics) {
    $lyricsStatus.textContent = tr('lyricsStatusTimed', { count: currentSong.segments.length });
  } else {
    $lyricsStatus.textContent = tr('lyricsStatusReading', { count: currentSong.segments.length });
  }
}

async function loadSong(file, { autoplay = false } = {}) {
  const meta = SONGS.find((s) => s.file === file);
  if (!meta) return;
  const request = {};
  pendingSongLoad = request;

  lastShownIndex = -1;
  loopLine = false;
  $btnLoop.setAttribute('aria-pressed', 'false');
  $wordInspector.hidden = true;
  lastInspectedWord = null;
  clearPlayerFallback();

  $lyrics.innerHTML = `<li class="lyrics-placeholder">${tr('loadingLyrics')}</li>`;

  try {
    let parsed;
    if (searchIndex[file] && !searchIndex[file].fetchFailed && searchIndex[file].segments.length > 0) {
      parsed = searchIndex[file];
    } else {
      const res = await fetch(`songs/${file}.md`, { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      parsed = parseSongMd(text);
    }

    const title = parsed.front?.title || meta.title;
    const artist = parsed.front?.artist || meta.artist;
    const coverArtists = parsed.coverArtists || window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front?.coverArtists);
    const videoId = parsed.front?.videoId || meta.id;
    const duration = Number(parsed.front?.duration) || meta.duration;

    const liveSegs = parsed.segments.map((s) => ({ ...s }));

    // Load separate word-level timecode JSON if declared on catalog entry
    let wordData = null;
    if (meta.wordTiming) {
      try {
        const wRes = await fetch(`songs-words/${file}.json`, { cache: 'no-cache' });
        if (wRes.ok) wordData = await wRes.json();
      } catch (_) {}
    }

    if (pendingSongLoad !== request) return;
    currentSong = {
      file,
      id: videoId,
      title,
      artist,
      coverArtists,
      duration,
      segments: liveSegs,
      wordData,
      hasTimedLyrics: parsed.hasTimedLyrics,
    };

    $songTitle.textContent = title;
    $mobileCurrentSong.textContent = title;
    if ($btnEditSong) {
      $btnEditSong.href = `editor.html?song=${encodeURIComponent(file)}`;
    }
    renderCurrentSongMeta();

    syncSliderUI(0, duration);
    renderScrubberTicks(liveSegs, duration);
    renderLyrics(currentSong.segments);
    renderLineWordsBar(0);
    updateNowLyricStage(liveSegs.length && liveSegs[0].start === 0 ? 0 : -1);
    setControlsEnabled(true);

    // Update active state in catalog without resetting active search/tag filter
    let activeCatalogBtn = null;
    $songList.querySelectorAll('.song-btn').forEach((btn) => {
      if (btn.dataset.file === file) {
        btn.setAttribute('aria-current', 'true');
        activeCatalogBtn = btn;
      } else {
        btn.removeAttribute('aria-current');
      }
    });
    if (activeCatalogBtn && !isMobileLayout()) {
      const listRect = $songList.getBoundingClientRect();
      const btnRect = activeCatalogBtn.getBoundingClientRect();
      if (btnRect.top < listRect.top || btnRect.bottom > listRect.bottom) {
        const target = $songList.scrollTop + (btnRect.top - listRect.top) - ($songList.clientHeight / 2) + (btnRect.height / 2);
        $songList.scrollTo({ top: Math.max(0, target), behavior: 'auto' });
      }
    }

    loadVideo(videoId, autoplay);
    updateUrlState();
    announce(tr('annLoaded', { title }));
  } catch (err) {
    if (pendingSongLoad !== request) return;
    console.error('Failed to load song:', err);
    $lyrics.innerHTML = `<li class="lyrics-placeholder">${tr('loadError')}</li>`;
  } finally {
    if (pendingSongLoad === request) pendingSongLoad = null;
  }
}

// ============================================================
// Lyric Sync, Seeking & Line Looping
// ============================================================
function findActive(now) {
  if (!currentSong || !currentSong.segments.length) return -1;
  const segs = currentSong.segments;
  if (!currentSong.hasTimedLyrics) return 0;
  if (now < segs[0].start) return -1;

  for (let i = 0; i < segs.length; i++) {
    const seg = segs[i];
    const end = seg.end !== null ? seg.end : Infinity;
    if (now >= seg.start && now < end) return i;
  }
  return segs.length - 1;
}

function highlightActiveRow(index, shouldScroll = true) {
  const rows = $lyrics.querySelectorAll('.lyric-row');
  const nextIdx = index + 1;
  rows.forEach((el, i) => {
    const active = i === index;
    const isNext = i === nextIdx && nextIdx >= 0;
    el.classList.toggle('active', active);
    el.classList.toggle('is-next', isNext);
    if (active) el.setAttribute('aria-current', 'location');
    else el.removeAttribute('aria-current');
  });

  if (shouldScroll && index >= 0 && rows[index]) {
    const allowScroll = window.PehoejiPrefs ? window.PehoejiPrefs.getAutoScroll() : true;
    if (allowScroll) {
      // Scroll ONLY inside the lyrics container so the outer page never jumps
      const row = rows[index];
      const containerTop = $lyrics.getBoundingClientRect().top;
      const rowTop = row.getBoundingClientRect().top;
      const targetScrollTop =
        $lyrics.scrollTop + (rowTop - containerTop) - ($lyrics.clientHeight / 2) + (row.clientHeight / 2);
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      $lyrics.scrollTo({
        top: Math.max(0, targetScrollTop),
        behavior: reduced ? 'auto' : 'smooth',
      });
    }
  }
}

function setActive(index, { scroll = true } = {}) {
  if (index === lastShownIndex) return;
  lastShownIndex = index;
  highlightActiveRow(index, scroll);
  updateNowLyricStage(index);
  if (index >= 0) renderLineWordsBar(index);
}

function seekToLine(index, playAfterSeek = false) {
  if (!currentSong || !currentSong.segments.length) return;
  const clamped = Math.max(0, Math.min(currentSong.segments.length - 1, index));
  const seg = currentSong.segments[clamped];
  setActive(clamped);

  if (player && playerReady) {
    try {
      player.seekTo(seg.start, true);
      if (playAfterSeek && player.getPlayerState() !== 1) {
        player.playVideo();
      }
      const dur = player.getDuration() || currentSong.duration;
      syncSliderUI(seg.start, dur);
    } catch (_) {}
  }
}

function startPoll() {
  stopPoll();
  pollTimer = window.setInterval(() => {
    if (!player || !playerReady || !currentSong) return;
    try {
      const now = player.getCurrentTime();
      const dur = player.getDuration() || currentSong.duration;
      if (Number.isFinite(now)) {
        syncSliderUI(now, dur);

        // Line loop check
        if (loopLine && lastShownIndex >= 0 && currentSong.hasTimedLyrics) {
          const seg = currentSong.segments[lastShownIndex];
          if (seg && seg.end !== null && seg.end > seg.start && now >= seg.end - 0.15) {
            player.seekTo(seg.start, true);
            return;
          }
        }

        const isPlaying = player.getPlayerState && player.getPlayerState() === 1;
        const idx = findActive(now);
        setActive(idx, { scroll: isPlaying });
      }
    } catch (_) {}
  }, 200);
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

// ============================================================
// YouTube IFrame Player Integration
// ============================================================
function getEmbedOrigin() {
  const { protocol, hostname, origin } = window.location;
  if (protocol !== 'http:' && protocol !== 'https:') return undefined;
  // Numeric loopback 127.0.0.1 triggers YouTube error 153 when passed as origin
  if (/^\d+\.\d+\.\d+\.\d+$/.test(hostname)) return undefined;
  return origin;
}

function disableYouTubeCaptions() {
  if (!player || !playerReady) return;
  try {
    if (typeof player.setOption === 'function') {
      player.setOption('captions', 'track', {});
      player.setOption('cc', 'track', {});
    }
    if (typeof player.unloadModule === 'function') {
      player.unloadModule('captions');
      player.unloadModule('cc');
    }
  } catch (_) {}
}

function loadVideo(videoId, autoplay) {
  if (!videoId) return;
  playbackSpeedPending = true;
  playingVideoId = null;
  ccClearedVideoId = null;
  if (player && playerReady) {
    try {
      if (autoplay) player.loadVideoById(videoId);
      else player.cueVideoById(videoId);
      disableYouTubeCaptions();
      updatePlayPauseText();
    } catch (e) {
      console.error('YouTube loadVideo error:', e);
    }
    return;
  }

  pendingVideo = { id: videoId, autoplay };
  if (ytApiReady && !player) {
    initPlayer(videoId, autoplay);
  }
}

function initPlayer(videoId, autoplay = false) {
  if (!window.YT || !window.YT.Player) {
    pendingVideo = { id: videoId, autoplay };
    return;
  }
  const playerVars = {
    autoplay: autoplay ? 1 : 0,
    rel: 0,
    playsinline: 1,
    cc_load_policy: 0,
    iv_load_policy: 3,
  };
  const embedOrigin = getEmbedOrigin();
  if (embedOrigin) playerVars.origin = embedOrigin;

  player = new window.YT.Player('player', {
    width: '100%',
    height: '100%',
    videoId,
    playerVars,
    events: {
      onReady: onPlayerReady,
      onStateChange: onPlayerStateChange,
      onPlaybackRateChange: (e) => { lastPlaybackRate = e.data; },
      onAutoplayBlocked: () => {
        updatePlayPauseText();
        announce(tr('annAutoplayBlocked'));
      },
      onApiChange: () => {
        const vid = currentSong ? currentSong.id : videoId;
        if (ccClearedVideoId !== vid) {
          disableYouTubeCaptions();
        }
      },
      onError: (e) => {
        console.warn('YouTube player error code:', e && e.data);
        const vid = currentSong ? currentSong.id : videoId;
        showPlayerFallback(vid, e && e.data);
      },
    },
  });
}

function onPlayerReady() {
  playerReady = true;
  disableYouTubeCaptions();
  if (pendingVideo) {
    const next = pendingVideo;
    pendingVideo = null;
    try {
      const currentVid = player.getVideoData && player.getVideoData().video_id;
      if (currentVid !== next.id) {
        if (next.autoplay) player.loadVideoById(next.id);
        else player.cueVideoById(next.id);
      } else if (next.autoplay) {
        player.playVideo();
      }
    } catch (_) {}
  }
  applyPlaybackSpeed();
  startPoll();
  updatePlayPauseText();
}

function onPlayerStateChange(e) {
  updatePlayPauseText();
  if (playbackSpeedPending && (e.data === 1 || e.data === 5)) {
    playbackSpeedPending = false;
    applyPlaybackSpeed();
  }
  if (e.data === 1 || e.data === 3 || e.data === 5) {
    const vid = currentSong ? currentSong.id : null;
    if (vid && ccClearedVideoId !== vid) {
      disableYouTubeCaptions();
      if (e.data === 1) {
        ccClearedVideoId = vid;
        // Re-clear briefly after playback begins in case YT attaches CC asynchronously
        window.setTimeout(disableYouTubeCaptions, 350);
      }
    }
  }
  if (e.data === 1) {
    playingVideoId = e.target.getVideoData?.()?.video_id || currentSong?.id;
    clearPlayerFallback();
    startPoll();
    startKaraokeLoop();
  } else {
    stopKaraokeLoop();
    if (e.data === 0 && currentSong && currentSong.segments.length) {
      setActive(currentSong.segments.length - 1);
    }
    if (player && playerReady) {
      try {
        renderKaraokeAtTime(player.getCurrentTime() || 0, false);
      } catch (_) {}
    }
    if (e.data === 0) finishSong(e.target.getVideoData?.()?.video_id);
  }
}

function finishSong(endedVideoId) {
  if (pendingSongLoad || !currentSong || playingVideoId !== currentSong.id) return;
  if (endedVideoId && endedVideoId !== currentSong.id) return;
  playingVideoId = null;

  if (loopLine && currentSong.hasTimedLyrics && lastShownIndex >= 0) {
    seekToLine(lastShownIndex, true);
    return;
  }

  if (playbackMode === 'repeat') {
    setActive(-1, { scroll: false });
    syncSliderUI(0, currentSong.duration);
    loadVideo(currentSong.id, true);
  } else if (playbackMode === 'shuffle' && SONGS.length > 1) {
    const currentFile = currentSong.file;
    shuffleQueue = shuffleQueue.filter((file) => file !== currentFile);
    if (!shuffleQueue.length) {
      shuffleQueue = SONGS.map((song) => song.file).filter((file) => file !== currentFile);
    }
    const index = Math.floor(Math.random() * shuffleQueue.length);
    const [nextFile] = shuffleQueue.splice(index, 1);
    loadSong(nextFile, { autoplay: true });
  }
}

function updatePlayPauseText() {
  let playing = false;
  if (player && playerReady) {
    try {
      playing = player.getPlayerState() === 1;
    } catch (_) {}
  }
  if ($playPauseLabel) $playPauseLabel.textContent = playing ? tr('pause') : tr('play');
  setSvgVisible($iconPlay, !playing);
  setSvgVisible($iconPause, playing);
  $btnPlayPause.setAttribute('aria-label', playing ? tr('pauseAria') : tr('playAria'));
}

window.onYouTubeIframeAPIReady = function onYouTubeIframeAPIReady() {
  ytApiReady = true;
  const target = pendingVideo || (currentSong ? { id: currentSong.id, autoplay: false } : null);
  if (target && !player) {
    initPlayer(target.id, target.autoplay);
  }
};

// ============================================================
// Transport, Keyboard Shortcuts & Word Lookup Controls
// ============================================================
$btnPlayPause.addEventListener('click', () => {
  if (!player || !playerReady) return;
  try {
    if (player.getPlayerState() === 1) player.pauseVideo();
    else player.playVideo();
  } catch (_) {}
});

$btnPrev.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekToLine(Math.max(0, cur - 1), false);
});

$btnReplay.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekToLine(cur, true);
});

$btnNext.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? -1 : lastShownIndex;
  seekToLine(Math.min(currentSong.segments.length - 1, cur + 1), false);
});

$btnLoop.addEventListener('click', () => {
  loopLine = !loopLine;
  $btnLoop.setAttribute('aria-pressed', String(loopLine));
  announce(loopLine ? tr('annLoopOn') : tr('annLoopOff'));
});

function getStoredPlaybackMode() {
  try {
    const mode = localStorage.getItem(PLAYBACK_MODE_KEY);
    if (mode === 'repeat' || mode === 'off') return mode;
  } catch (_) {}
  return 'shuffle';
}

function updatePlaybackModeButtons() {
  $btnShuffleSongs.setAttribute('aria-pressed', String(playbackMode === 'shuffle'));
  $btnRepeatSong.setAttribute('aria-pressed', String(playbackMode === 'repeat'));
}

function togglePlaybackMode(mode) {
  playbackMode = playbackMode === mode ? 'off' : mode;
  updatePlaybackModeButtons();
  try { localStorage.setItem(PLAYBACK_MODE_KEY, playbackMode); } catch (_) {}
}

updatePlaybackModeButtons();
$btnShuffleSongs.addEventListener('click', () => togglePlaybackMode('shuffle'));
$btnRepeatSong.addEventListener('click', () => togglePlaybackMode('repeat'));

$btnReload.addEventListener('click', () => {
  if (currentSong) loadSong(currentSong.file, { autoplay: false });
});

// Scrubber range input events
$seekSlider.addEventListener('input', () => {
  isScrubbing = true;
  const val = Number($seekSlider.value);
  const max = Number($seekSlider.max) || (currentSong ? currentSong.duration : 100);
  syncSliderUI(val, max);
});

$seekSlider.addEventListener('change', () => {
  const val = Number($seekSlider.value);
  isScrubbing = false;
  if (player && playerReady) {
    try {
      player.seekTo(val, true);
      setActive(findActive(val), { scroll: true });
    } catch (_) {}
  }
});

function applyPlaybackSpeed() {
  if (!playerReady) return;
  try { player.setPlaybackRate(Number($playbackSpeed.value)); } catch (_) {}
}

try {
  const storedSpeed = localStorage.getItem(PLAYBACK_SPEED_KEY);
  if (Array.from($playbackSpeed.options).some((option) => option.value === storedSpeed)) {
    $playbackSpeed.value = storedSpeed;
  }
} catch (_) {}

$playbackSpeed.addEventListener('change', () => {
  const rate = $playbackSpeed.value;
  try { localStorage.setItem(PLAYBACK_SPEED_KEY, rate); } catch (_) {}
  applyPlaybackSpeed();
  announce(tr('annSpeed', { rate }));
});

// Keep bouncing karaoke dot aligned on resize, focus mode toggle, or pref change
function refreshKaraokeStatic() {
  if (!karaokeState) return;
  let nowSec = karaokeState.start;
  let playing = false;
  if (player && playerReady) {
    try {
      const t = player.getCurrentTime();
      if (Number.isFinite(t)) nowSec = t;
      playing = player.getPlayerState() === 1;
    } catch (_) {}
  }
  renderKaraokeAtTime(nowSec, playing);
}

window.addEventListener('resize', () => requestAnimationFrame(refreshKaraokeStatic));
window.addEventListener('poj:timecode-mode', () => {
  updateSourceBadge();
  if (isKaraokeEnabled() && player && playerReady) {
    try {
      if (player.getPlayerState() === 1) startKaraokeLoop();
    } catch (_) {}
  } else {
    stopKaraokeLoop();
  }
  requestAnimationFrame(refreshKaraokeStatic);
});

// Double-click or Alt-click on any lyric line inspects the clicked POJ word
$lyrics.addEventListener('dblclick', (e) => {
  const row = e.target.closest('.lyric-row');
  if (!row) return;
  const sel = window.getSelection && window.getSelection().toString().trim();
  if (sel) {
    const cleaned = sel.replace(STRIP_RE, '');
    if (cleaned) openWordInspector(cleaned);
  }
});

// Global keyboard shortcuts (never hijack inputs, textareas, or open dialogs)
document.addEventListener('keydown', (e) => {
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target.isContentEditable) {
    return;
  }
  if (document.querySelector('dialog[open]')) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;

  if (e.key === '/') {
    e.preventDefault();
    $songSearch.focus();
    $songSearch.select();
  } else if (e.key === ' ' && tag !== 'BUTTON' && tag !== 'A') {
    e.preventDefault();
    $btnPlayPause.click();
  } else if (e.key === 'ArrowLeft' || e.key === '[') {
    e.preventDefault();
    $btnPrev.click();
  } else if (e.key === 'ArrowRight' || e.key === ']') {
    e.preventDefault();
    $btnNext.click();
  } else if (e.key === 'r' || e.key === 'R') {
    e.preventDefault();
    $btnReplay.click();
  } else if (e.key === 'l' || e.key === 'L') {
    e.preventDefault();
    $btnLoop.click();
  } else if (e.key === 'f' || e.key === 'F') {
    e.preventDefault();
    setFocusMode(!focusMode);
  } else if (e.key === 'Escape' && focusMode) {
    e.preventDefault();
    setFocusMode(false);
  }
});

// Search input with IME-safe Enter handling
let searchDebounce = null;
$songSearch.addEventListener('input', (e) => {
  activeQuery = e.target.value;
  $btnClearSearch.hidden = !activeQuery;
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => {
    applyFilters(true);
    updateUrlState();
  }, 120);
});

$songSearch.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    // IME-safe check (standard isComposing + Safari keyCode 229 fallback)
    if (e.isComposing || e.keyCode === 229) return;
    clearTimeout(searchDebounce);
    const results = applyFilters(true);
    updateUrlState();
    if (results.length > 0) {
      loadSong(results[0].song.file, { autoplay: false });
      collapseMobileCatalog();
    }
  } else if (e.key === 'Escape' && activeQuery) {
    e.preventDefault();
    activeQuery = '';
    $songSearch.value = '';
    applyFilters(true);
    updateUrlState();
  }
});

$btnClearSearch.addEventListener('click', () => {
  activeQuery = '';
  $songSearch.value = '';
  applyFilters(true);
  updateUrlState();
  $songSearch.focus();
});

$btnResetFilters.addEventListener('click', resetFilters);

// ============================================================
// Initialization: Index Songs + Corpus Vocabulary + Initial Song
// ============================================================
async function buildSearchIndex() {
  const fetches = SONGS.map(async (s) => {
    try {
      const res = await fetch(`songs/${s.file}.md`, { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      const parsed = parseSongMd(text);
      const title = parsed.front.title || s.title;
      const artist = parsed.front.artist || s.artist;
      const coverArtists = window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front.coverArtists);
      searchIndex[s.file] = {
        ...parsed,
        coverArtists,
        titleNorm: normalize(title),
        artistNorm: normalize([artist, ...coverArtists].join(' ')),
        tagsNorm: coverArtists.length ? 'cover' : '',
        pojNorm: normalize(parsed.pojText),
        pojLoose: normalizeLoose(parsed.pojText),
      };
    } catch (_) {
      searchIndex[s.file] = {
        front: {},
        segments: [],
        fetchFailed: true,
        pojText: '',
        tokens: [],
        normTokens: [],
        hasTimedLyrics: false,
        titleNorm: normalize(s.title),
        artistNorm: normalize(s.artist),
        tagsNorm: '',
        pojNorm: '',
        pojLoose: '',
      };
    }
  });
  await Promise.all(fetches);
}

async function loadCorpusVocabulary() {
  try {
    const res = await fetch('data/words.json', { cache: 'no-cache' });
    if (!res.ok) return;
    const data = await res.json();
    (data.words || []).forEach((w) => {
      corpusWords.set(w.word.toLowerCase().normalize('NFC'), w);
    });
  } catch (_) {}
}

async function boot() {
  const params = new URLSearchParams(window.location.search);
  const initialQ = params.get('q') || '';
  const initialTag = params.get('tag') || '';
  const initialSong = params.get('song') || '';

  if (initialQ) {
    activeQuery = initialQ;
    $songSearch.value = initialQ;
    $btnClearSearch.hidden = false;
  }
  if (initialTag === 'cover') {
    activeTag = initialTag;
  }

  renderTagBar();
  // Render initial catalog immediately while markdown files index in parallel
  renderCatalog(SONGS.map((song, i) => ({ song, score: SONGS.length - i, matchLine: null })));

  await Promise.all([buildSearchIndex(), loadCorpusVocabulary()]);

  const results = applyFilters(false);

  // Pick initial song: explicit ?song=, or top matching search result, or featured song #1
  let targetSlug = null;
  if (initialSong && SONGS.some((s) => s.file === initialSong)) {
    targetSlug = initialSong;
  } else if (results.length > 0) {
    targetSlug = results[0].song.file;
  } else {
    targetSlug = SONGS[0].file;
  }

  await loadSong(targetSlug, { autoplay: false });

  // If arriving from Word Wall with ?q=<word>, open the word inspector if it's a corpus word
  if (initialQ && corpusWords.has(initialQ.toLowerCase().normalize('NFC'))) {
    openWordInspector(initialQ);
  }

  // On mobile, collapse the catalog once a song is auto-loaded so player & lyrics are front-and-center
  if (isMobileLayout()) {
    setMobileCatalogOpen(false);
  }

  // Load YouTube IFrame API asynchronously
  const ytScript = document.createElement('script');
  ytScript.src = 'https://www.youtube.com/iframe_api';
  ytScript.async = true;
  document.head.appendChild(ytScript);
}

if (window.PehoejiI18n) {
  window.PehoejiI18n.onChange(() => {
    renderTagBar();
    renderCatalog(searchSongs(activeQuery, activeTag));
    updatePlayPauseText();
    if ($focusModeLabel) $focusModeLabel.textContent = focusMode ? tr('exitFit') : tr('bestFit');
    if (currentSong) {
      renderCurrentSongMeta();
      renderLyrics(currentSong.segments);
      if (lastShownIndex >= 0) highlightActiveRow(lastShownIndex, false);
      updateNowLyricStage(lastShownIndex >= 0 ? lastShownIndex : (currentSong.segments.length && currentSong.segments[0].start === 0 ? 0 : -1));
    }
    if (lastInspectedWord && !$wordInspector.hidden) {
      openWordInspector(lastInspectedWord);
    }
    if (lastPlayerError && !$playerFallback.hidden) {
      showPlayerFallback(lastPlayerError.videoId, lastPlayerError.code);
    }
  });
}

boot();
