/* ============================================================
   Pehoeji Koasu (Pe̍h-ōe-jī Koa-sû) — app.js
   YouTube IFrame Player + synced POJ/Hanji lyrics + ranked
   full-text search (POJ, ASCII, KPL-tolerant, Hanji) +
   tag filters + corpus word inspector
   ============================================================ */

const SONGS = window.PEHOEJI_SONGS || [];
const PLAYBACK_MODE_KEY = 'poj-playback-mode';
const PLAYBACK_SPEED_KEY = 'poj-playback-speed';
const YOUTUBE_CONTROLS_KEY = 'poj-youtube-controls';
const FOCUS_MODE_KEY = 'poj-focus-mode';
const LOOP_LINE_KEY = 'poj-loop-line';
const LYRIC_PREVIEW_LEAD_SECONDS = 0.5;
const LONG_LYRIC_WAIT_SECONDS = 10;
const LONG_WAIT_PREVIEW_LEAD_SECONDS = 3;
const KARAOKE_AUDIO_READ_AHEAD_SEC = 0.125;
const IS_LOCAL_DEV = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
const FETCH_CACHE_MODE = IS_LOCAL_DEV ? 'no-cache' : 'default';
const MAX_SYLLABLE_CACHE_ENTRIES = 40;
const SCORE_TITLE_MATCH = 260;

const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);
const trTag = (tag) => (window.PehoejiI18n ? window.PehoejiI18n.formatTag(tag) : tag);
const artistTagPrefix = 'artist:';

let lastInspectedWord = null;
let lastPlayerError = null;

// State
let player = null;
let playerReady = false;
let ytApiReady = false;
let pendingVideo = null; // { id, autoplay, resume? }
let currentSong = null;
let pendingSongLoad = null;
let playingVideoId = null;
let playbackMode = getStoredPlaybackMode();
let shuffleQueue = [];
let pollTimer = null;
let lastShownIndex = -1;
let loopLine = getStoredLoopLine();
let isScrubbing = false;
let pendingPlaybackRate = null;
let activeQuery = '';
let activeTag = '';
let searchIndex = {}; // song ID -> parsed song document
let corpusWords = new Map(); // lowercased word -> { word, count, songCount, norm }
let corpusLoaded = false;
let searchIndexReady = false;
let searchIndexUrgent = false;
let searchRefreshQueued = false;
let searchIndexRequest = null;
let corpusRequest = null;
const inFlightFetches = new Map(); // url -> { url, songId, kind, controller, promise }
const syllableTimingCache = new Map(); // songId -> raw JSON object | null (confirmed 404)

// DOM refs
const $songList = document.getElementById('songList');
const $catalogCount = document.getElementById('catalogCount');
const $songSearch = document.getElementById('songSearch');
const $btnClearSearch = document.getElementById('btnClearSearch');
const $filterBanner = document.getElementById('filterBanner');
const $filterBannerText = document.getElementById('filterBannerText');
const $btnResetFilters = document.getElementById('btnResetFilters');

const $songTitle = document.getElementById('songTitle');
const $songMeta = document.getElementById('songMeta');
const $lyrics = document.getElementById('lyrics');
const $lyricsScroll = document.getElementById('lyricsScroll');
const $timeElapsed = document.getElementById('timeElapsed');
const $timeDuration = document.getElementById('timeDuration');
const $seekSlider = document.getElementById('seekSlider');
const $scrubberTicks = document.getElementById('scrubberTicks');
const $nowLyricTime = document.getElementById('nowLyricTime');
const $nowLyricKaraokeWrap = document.getElementById('nowLyricKaraokeWrap');
const $karaokeDot = document.getElementById('karaokeDot');
const $nowLyricCurrent = document.getElementById('nowLyricCurrent');
const $nowLyricNextBox = document.getElementById('nowLyricNextBox');
const $nowLyricNext = document.getElementById('nowLyricNext');

let karaokeState = null;
let karaokeRaf = null;
let longWaitPreviewStart = null;
const playbackClock = window.PehoejiKaraokeMotion
  ? window.PehoejiKaraokeMotion.createPlaybackClock()
  : null;
const reducedMotionMql = window.matchMedia
  ? window.matchMedia('(prefers-reduced-motion: reduce)')
  : null;
let prefersReducedMotion = Boolean(reducedMotionMql?.matches);
reducedMotionMql?.addEventListener?.('change', (e) => {
  prefersReducedMotion = Boolean(e.matches);
});

const $controls = document.getElementById('controls');
const $btnPlayPause = document.getElementById('btnPlayPause');
const $btnNextSong = document.getElementById('btnNextSong');
const $iconPlay = document.getElementById('iconPlay');
const $iconPause = document.getElementById('iconPause');
const $playPauseLabel = document.getElementById('playPauseLabel');
const $btnPrev = document.getElementById('btnPrevLine');
const $btnReplay = document.getElementById('btnReplayLine');
const $btnNext = document.getElementById('btnNextLine');
const $btnLoop = document.getElementById('btnLoopLine');
const $btnPlaybackMode = document.getElementById('btnPlaybackMode');
const $linkAddEditSong = document.getElementById('linkAddEditSong');
const $btnSpeed = document.getElementById('btnSpeed');
const $speedLabel = document.getElementById('speedLabel');
const $youtubeControls = document.getElementById('youtubeControls');
const $mediaWrap = document.getElementById('mediaWrap');

const $playerFallback = document.getElementById('playerFallback');
const $playerFallbackMsg = document.getElementById('playerFallbackMsg');
const $playerFallbackLink = document.getElementById('playerFallbackLink');
const $autoplayNotice = document.getElementById('autoplayNotice');
const $btnAutoplayNow = document.getElementById('btnAutoplayNow');

const $wordInspector = document.getElementById('wordInspector');
const $inspectorWord = document.getElementById('inspectorWord');
const $inspectorStats = document.getElementById('inspectorStats');
const $btnFilterByWord = document.getElementById('btnFilterByWord');
const $linkWordWall = document.getElementById('linkWordWall');
const $btnCloseInspector = document.getElementById('btnCloseInspector');

const $catalogPanel = document.getElementById('catalogPanel');
const $btnMobileCatalog = document.getElementById('btnMobileCatalog');
const $btnCloseMobileCatalog = document.getElementById('btnCloseMobileCatalog');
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

function splitOriginalArtists(credit) {
  return String(credit || '').split(/[,，、]|\s+[&+]\s+/).map((name) => name.trim()).filter(Boolean);
}

function artistFromTag(tag) {
  return tag.startsWith(artistTagPrefix) ? tag.slice(artistTagPrefix.length) : '';
}

function searchSongs(query, tagFilter) {
  const qNorm = normalize(query);
  const qLoose = normalizeLoose(query);
  const qPoj = kplQueryToPoj(qNorm);
  const variants = [...new Set([qNorm, qLoose, qPoj].filter(Boolean))];
  const terms = qLoose ? qLoose.split(' ').filter(Boolean) : [];
  const results = [];
  const artistFilter = artistFromTag(tagFilter);

  for (let i = 0; i < SONGS.length; i++) {
    const meta = SONGS[i];
    const indexed = searchIndex[meta.id];
    if (tagFilter === 'cover' && !indexed?.coverArtists?.length) continue;
    if (artistFilter) {
      const originals = splitOriginalArtists(indexed?.front?.artist || meta.artist);
      if (!originals.includes(artistFilter) && !indexed?.coverArtists?.includes(artistFilter)) continue;
    }

    if (!variants.length) {
      results.push({ song: meta, score: SONGS.length - i, matchLine: null });
      continue;
    }

    const doc = indexed || {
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
      if (doc.titleNorm.includes(v)) score = Math.max(score, SCORE_TITLE_MATCH);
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
  url.searchParams.delete('timing');
  url.searchParams.delete('media');
  if (currentSong) url.searchParams.set('song', currentSong.id);
  else url.searchParams.delete('song');

  if (activeQuery.trim()) url.searchParams.set('q', activeQuery.trim());
  else url.searchParams.delete('q');

  if (activeTag) url.searchParams.set('tag', activeTag);
  else url.searchParams.delete('tag');

  window.history.replaceState(null, '', url.toString());
}

function updateSongDocumentMeta() {
  if (currentSong && window.PehoejiSongMeta) {
    window.PehoejiSongMeta.update(currentSong, tr('brandTitle'));
  }
}

// ============================================================
// Render Catalog
// ============================================================
function formatSongTitle(title) {
  return title.trim().replace(/^《(.+)》$/u, '$1');
}

function setSongTitle(title) {
  if (window.PehoejiI18n) window.PehoejiI18n.release($songTitle);
  $songTitle.textContent = formatSongTitle(title);
}

function renderCatalog(results) {
  const total = SONGS.length;
  const shown = results.length;

  $catalogCount.textContent = shown === total
    ? tr('songsCount', { total })
    : tr('songsCountFiltered', { shown, total });

  const hasFilter = Boolean(activeQuery.trim() || activeTag);
  if (hasFilter) {
    const parts = [];
    if (activeQuery.trim()) parts.push(`“${activeQuery.trim()}”`);
    if (activeTag) parts.push(artistFromTag(activeTag) || `#${trTag(activeTag)}`);
    $filterBannerText.textContent = tr('filteredBy', { parts: parts.join(' + '), shown });
    $filterBanner.hidden = false;
  } else {
    $filterBanner.hidden = true;
  }

  if (!shown) {
    const li = document.createElement('li');
    li.className = 'song-empty';
    const msg = document.createElement('p');
    if (hasFilter && !searchIndexReady) {
      msg.textContent = tr('loadingSongbook');
      li.appendChild(msg);
      $songList.replaceChildren(li);
      return;
    }
    msg.textContent = tr('noSongsMatch');
    const resetBtn = document.createElement('button');
    resetBtn.type = 'button';
    resetBtn.textContent = tr('showAllSongs', { total });
    resetBtn.addEventListener('click', resetFilters);
    li.appendChild(msg);
    li.appendChild(resetBtn);
    $songList.replaceChildren(li);
    return;
  }

  const frag = document.createDocumentFragment();
  results.forEach(({ song, matchLine }, idx) => {
    const li = document.createElement('li');
    li.className = 'song-item';

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'song-btn';
    btn.dataset.songId = song.id;
    btn.dataset.videoId = song.videoId;

    const isActive = currentSong && currentSong.id === song.id;
    if (isActive) btn.setAttribute('aria-current', 'true');

    const num = document.createElement('span');
    num.className = 'song-num';
    num.textContent = String(idx + 1);

    const name = document.createElement('span');
    name.className = 'song-name';
    name.textContent = formatSongTitle(song.title);

    const dur = document.createElement('span');
    dur.className = 'song-dur';
    dur.textContent = formatDuration(song.duration);

    const artist = document.createElement('span');
    artist.className = 'song-artist';
    artist.textContent = song.artist;

    btn.append(num, name, dur, artist);

    const coverArtists = searchIndex[song.id]?.coverArtists || [];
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

    li.appendChild(btn);
    frag.appendChild(li);
  });
  $songList.replaceChildren(frag);
}

let hoverPrefetchTimer = null;
let hoverPrefetchSongId = null;
let upcomingPrefetchHandle = null;
let upcomingPrefetchUsesIdle = false;

function canPrefetch() {
  const conn = navigator.connection;
  if (!conn) return true;
  if (conn.saveData) return false;
  return conn.effectiveType !== 'slow-2g' && conn.effectiveType !== '2g';
}

function prefetchSong(songId, { reason = 'hover' } = {}) {
  if (!songId || !canPrefetch()) return;
  if (pendingSongLoad?.songId === songId) return;
  if (currentSong?.id === songId && (!currentSong.syllableTimingAvailable || currentSong.syllableTiming)) return;
  const meta = SONGS.find((s) => s.id === songId);
  if (!meta) return;

  if (reason === 'hover') {
    abortInFlightByKind('prefetch', songId);
  }

  const cachedDoc = searchIndex[songId];
  if (!cachedDoc || cachedDoc.fetchFailed) {
    fetchSongText(songId, { kind: 'prefetch', priority: 'low' })
      .then((text) => {
        if (!searchIndex[songId]?.fromSource) indexSongText(meta, text, { fromSource: true });
      })
      .catch(() => {});
  }

  const wantSyllables = Boolean(meta.syllableTiming) && prefersSyllableMode();
  if (wantSyllables && !syllableTimingCache.has(songId)) {
    fetchSyllableTimingData(songId, { kind: 'prefetch', priority: 'low' }).catch(() => {});
  }
}

function scheduleUpcomingSongPrefetch() {
  if (upcomingPrefetchHandle !== null) {
    if (upcomingPrefetchUsesIdle && window.cancelIdleCallback) {
      window.cancelIdleCallback(upcomingPrefetchHandle);
    } else {
      clearTimeout(upcomingPrefetchHandle);
    }
    upcomingPrefetchHandle = null;
  }
  if (!currentSong || playbackMode === 'repeat' || !canPrefetch()) return;
  const run = () => {
    upcomingPrefetchHandle = null;
    const nextId = peekNextSongId({ preferShuffle: playbackMode === 'shuffle' });
    if (nextId) prefetchSong(nextId, { reason: 'upcoming' });
  };
  if (window.requestIdleCallback) {
    upcomingPrefetchUsesIdle = true;
    upcomingPrefetchHandle = window.requestIdleCallback(run, { timeout: 2500 });
  } else {
    upcomingPrefetchUsesIdle = false;
    upcomingPrefetchHandle = setTimeout(run, 1200);
  }
}

function scheduleIntentPrefetch(songId) {
  if (!songId || songId === hoverPrefetchSongId) return;
  clearTimeout(hoverPrefetchTimer);
  hoverPrefetchSongId = songId;
  hoverPrefetchTimer = setTimeout(() => {
    hoverPrefetchTimer = null;
    prefetchSong(songId, { reason: 'hover' });
  }, 65);
}

$songList.addEventListener('click', (e) => {
  const btn = e.target.closest('.song-btn');
  if (!btn) return;
  const songId = btn.dataset.songId;
  if (!songId) return;
  clearTimeout(hoverPrefetchTimer);
  hoverPrefetchTimer = null;
  loadSong(songId, { autoplay: true });
  collapseMobileCatalog();
});

$songList.addEventListener('pointerover', (e) => {
  if (e.pointerType === 'touch') return;
  const btn = e.target.closest('.song-btn');
  if (!btn || (e.relatedTarget && btn.contains(e.relatedTarget))) return;
  scheduleIntentPrefetch(btn.dataset.songId);
});

function cancelIntentPrefetch(songId) {
  if (hoverPrefetchSongId === songId) {
    clearTimeout(hoverPrefetchTimer);
    hoverPrefetchTimer = null;
    hoverPrefetchSongId = null;
  }
}

$songList.addEventListener('pointerout', (e) => {
  if (e.pointerType === 'touch') return;
  const btn = e.target.closest('.song-btn');
  if (!btn || (e.relatedTarget && btn.contains(e.relatedTarget))) return;
  cancelIntentPrefetch(btn.dataset.songId);
});

$songList.addEventListener('focusin', (e) => {
  const btn = e.target.closest('.song-btn');
  if (btn) scheduleIntentPrefetch(btn.dataset.songId);
});

$songList.addEventListener('focusout', (e) => {
  const btn = e.target.closest('.song-btn');
  if (!btn || (e.relatedTarget && btn.contains(e.relatedTarget))) return;
  cancelIntentPrefetch(btn.dataset.songId);
});

function applyFilters(announceUpdate = false) {
  const results = searchSongs(activeQuery, activeTag);
  renderCatalog(results);
  for (const button of $songMeta.querySelectorAll('.meta-tag')) {
    button.setAttribute('aria-pressed', String(button.dataset.tag === activeTag));
  }
  if ($btnClearSearch) $btnClearSearch.hidden = !activeQuery;
  if (announceUpdate && (results.length > 0 || searchIndexReady)) {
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
  applyFilters(true);
  updateUrlState();
}

// ============================================================
// Mobile Catalog Drawer Toggle
// ============================================================
// Keep in sync with the compact-layout media queries in css/style.css: narrow
// screens, plus phones held sideways (short, wide and touch-driven).
const COMPACT_LAYOUT_QUERY = '(max-width: 859px), (orientation: landscape) and (max-height: 500px) and (pointer: coarse)';

function isMobileLayout() {
  return window.matchMedia(COMPACT_LAYOUT_QUERY).matches;
}

function setMobileCatalogOpen(open) {
  $catalogPanel.setAttribute('data-mobile-collapsed', String(!open));
  $btnMobileCatalog.setAttribute('aria-expanded', String(open));
}

function collapseMobileCatalog() {
  if (isMobileLayout()) {
    if ($catalogPanel.contains(document.activeElement)) dismissMobileCatalog();
    else setMobileCatalogOpen(false);
  }
}

$btnMobileCatalog.addEventListener('click', () => {
  const collapsed = $catalogPanel.getAttribute('data-mobile-collapsed') === 'true';
  setMobileCatalogOpen(collapsed);
  if (collapsed) $btnCloseMobileCatalog.focus();
});

function dismissMobileCatalog() {
  setMobileCatalogOpen(false);
  $btnMobileCatalog.focus();
}

$btnCloseMobileCatalog.addEventListener('click', dismissMobileCatalog);
$catalogPanel.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape' || !isMobileLayout()) return;
  event.preventDefault();
  event.stopPropagation();
  dismissMobileCatalog();
});

function setSvgVisible(el, visible) {
  if (!el) return;
  if (visible) el.removeAttribute('hidden');
  else el.setAttribute('hidden', '');
}

function getStoredFocusMode() {
  try {
    return localStorage.getItem(FOCUS_MODE_KEY) === 'true';
  } catch (_) {
    return false;
  }
}

function getStoredLoopLine() {
  try {
    return localStorage.getItem(LOOP_LINE_KEY) === 'true';
  } catch (_) {
    return false;
  }
}

function setFocusMode(enabled, { persist = true, announceChange = true } = {}) {
  focusMode = Boolean(enabled);
  if (focusMode) {
    document.documentElement.setAttribute('data-focus-mode', 'true');
    setMobileCatalogOpen(false);
  } else {
    document.documentElement.removeAttribute('data-focus-mode');
    window.PehoejiFullscreen?.exit();
  }
  if (persist) {
    try { localStorage.setItem(FOCUS_MODE_KEY, String(focusMode)); } catch (_) {}
  }
  if ($btnFocusMode) $btnFocusMode.setAttribute('aria-pressed', String(focusMode));
  setSvgVisible($iconFocusEnter, !focusMode);
  setSvgVisible($iconFocusExit, focusMode);
  if ($focusModeLabel) {
    const focusKey = focusMode ? 'exitFit' : 'bestFit';
    if (window.PehoejiI18n) window.PehoejiI18n.bind($focusModeLabel, focusKey);
    else $focusModeLabel.textContent = tr(focusKey);
  }
  if (announceChange) {
    announce(focusMode ? tr('annFocusOn') : tr('annFocusOff'));
  }
}

setFocusMode(getStoredFocusMode(), { persist: false, announceChange: false });

// Use this for Focus mode changes the person makes (button, F, Escape), since
// browsers only allow full screen in answer to a tap or key press.
function toggleFocusModeByUser(enabled = !focusMode) {
  setFocusMode(enabled);
  if (focusMode && isMobileLayout()) window.PehoejiFullscreen?.enter();
}

window.PehoejiFullscreen?.onExternalExit(() => {
  if (focusMode) setFocusMode(false);
});

if ($btnFocusMode) {
  $btnFocusMode.addEventListener('click', () => toggleFocusModeByUser());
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

function createSongMetaTag(tag, label) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'meta-tag';
  btn.dataset.tag = tag;
  btn.textContent = label;
  btn.title = tr('filterByTagTitle', { tag: artistFromTag(tag) || label });
  btn.setAttribute('aria-pressed', String(activeTag === tag));
  btn.addEventListener('click', () => {
    activeTag = activeTag === tag ? '' : tag;
    activeQuery = '';
    $songSearch.value = '';
    if (focusMode) setFocusMode(false);
    queueCatalogRefreshOnIndexReady({ urgent: true });
    applyFilters(true);
    updateUrlState();
    if (isMobileLayout()) {
      setMobileCatalogOpen(true);
      ($filterBanner.hidden ? $btnCloseMobileCatalog : $btnResetFilters).focus();
    }
  });
  return btn;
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
    pojEl.appendChild(createKinsokuFragment(seg.poj, activeQuery));
    col.appendChild(pojEl);

    row.append(ts, col);
    row.addEventListener('click', () => {
      seekToLine(i, true);
    });

    li.appendChild(row);
    $lyrics.appendChild(li);
  });
}

function lookupCorpusWord(word) {
  const key = word.toLowerCase().normalize('NFC');
  return corpusWords.get(key) || corpusWords.get(`·${key}`);
}

function openWordInspector(word) {
  lastInspectedWord = word;
  const info = lookupCorpusWord(word);
  if (!corpusLoaded) {
    // Vocabulary is derived once indexing completes (or fetched on fallback); fill stats when ready.
    ensureCorpusVocabulary().then(() => {
      if (lastInspectedWord !== word || $wordInspector.hidden) return;
      const refreshed = lookupCorpusWord(word);
      if (refreshed) {
        $inspectorStats.textContent = tr('wordStats', { count: refreshed.count, songs: refreshed.songCount });
      }
    });
  }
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

function isControlDisabled(el) {
  return !el || el.disabled || el.getAttribute('aria-disabled') === 'true';
}

function setToolbarButtonDisabled(el, disabled) {
  if (!el) return;
  if (disabled) el.setAttribute('aria-disabled', 'true');
  else el.removeAttribute('aria-disabled');
}

function setControlsEnabled(enabled) {
  [$btnPlayPause, $btnPrev, $btnReplay, $btnNext, $btnLoop].forEach((b) => {
    setToolbarButtonDisabled(b, !enabled);
  });
  setToolbarButtonDisabled($btnNextSong, !enabled || SONGS.length <= 1);
  setToolbarButtonDisabled($btnSpeed, !enabled);
  if ($seekSlider) $seekSlider.disabled = !enabled;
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

function validateSyllableTiming(data, segments, songId, videoId) {
  if (data?.mode !== 'syllable' || (data.songId ?? data.slug) !== songId || data.videoId !== videoId
    || !Array.isArray(data.lines) || data.lines.length !== segments.length
    || (data.status !== 'reviewed' && data.status !== 'draft')) return null;

  let previousEnd = 0;
  const timing = data.lines.map((line, index) => {
    if (!line || typeof line.text !== 'string' || !Array.isArray(line.syllables)) return null;
    const text = segments[index].poj;
    if (capitalizePojLine(line.text).normalize('NFC') !== text.normalize('NFC')) return null;
    const tokenPattern = /[\p{L}\p{M}\p{N}]+/gu;
    const tokens = [...text.matchAll(tokenPattern)];
    const sourceTokens = [...line.text.matchAll(tokenPattern)];
    if (!tokens.length || tokens.length !== line.syllables.length) return null;
    let end = previousEnd;
    const syllables = line.syllables.map((unit, i) => {
      const [token] = tokens[i];
      if (typeof unit?.text !== 'string' || unit.text.normalize('NFC') !== sourceTokens[i]?.[0].normalize('NFC')
        || !Number.isFinite(unit.start) || !Number.isFinite(unit.end)
        || unit.start < end || unit.end <= unit.start) return null;
      if (unit.rests !== undefined) {
        if (!Array.isArray(unit.rests)) return null;
        let lastRest = unit.start;
        for (const rest of unit.rests) {
          if (!Number.isFinite(rest?.start) || !Number.isFinite(rest.end)
            || !(lastRest < rest.start && rest.start < rest.end && rest.end < unit.end)) return null;
          lastRest = rest.end;
        }
      }
      end = unit.end;
      return { ...unit, offset: tokens[i].index, text: token };
    });
    if (syllables.includes(null)) return null;
    previousEnd = end;
    return { start: syllables[0].start, end, source: typeof line.source === 'string' ? line.source : '', syllables };
  });
  if (data.status === 'reviewed' && timing.includes(null)) return null;
  return timing.some(Boolean) ? timing : null;
}

function prefersSyllableMode() {
  return (window.PehoejiPrefs?.getTimecodeMode() ?? 'syllable') === 'syllable';
}

function hasSyllableTiming() {
  return Boolean(currentSong?.syllableTiming);
}

function isKaraokeEnabled() {
  return hasSyllableTiming() && prefersSyllableMode();
}

function updateSourceBadge() {
  const canSelectSyllable = Boolean(
    currentSong?.syllableTiming || currentSong?.syllableTimingPending || currentSong?.syllableTimingAvailable
  );
  const effective = isKaraokeEnabled() ? 'syllable' : 'sentence';

  document.querySelectorAll('[data-timecode-mode-choice]').forEach((btn) => {
    const choice = btn.dataset.timecodeModeChoice;
    const inToolbar = Boolean($controls && $controls.contains(btn));
    btn.setAttribute('aria-pressed', String(choice === effective));
    if (choice === 'syllable') {
      if (inToolbar) setToolbarButtonDisabled(btn, !canSelectSyllable);
      else btn.disabled = !canSelectSyllable;
      btn.classList.toggle('is-unavailable', !canSelectSyllable);
      btn.title = canSelectSyllable ? '' : tr('tcSyllableUnavailableTitle');
    } else {
      if (inToolbar) setToolbarButtonDisabled(btn, false);
      else btn.disabled = false;
      btn.classList.remove('is-unavailable');
    }
  });

  if ($nowLyricKaraokeWrap) {
    $nowLyricKaraokeWrap.classList.toggle('is-intro-mode', effective !== 'syllable' || !karaokeState);
  }
  if (effective !== 'syllable') {
    hideKaraokeDot();
  }

}

function clearKaraokeSweep() {
  if (!karaokeState) return;
  karaokeState.syllables.forEach((unit) => {
    if (unit.lastFill !== '0%') {
      unit.el.style.setProperty('--karaoke-fill', '0%');
      unit.lastFill = '0%';
    }
  });
  karaokeState.connectors.forEach((connector) => {
    if (connector.filled) {
      connector.el.classList.remove('is-swept');
      connector.filled = false;
    }
  });
}

function hideKaraokeDot() {
  if ($karaokeDot) $karaokeDot.hidden = true;
  clearKaraokeSweep();
}

// Kinsoku (禁則処理): keep closing/trailing punctuation attached to the preceding
// word and opening punctuation attached to the following word so punctuation never
// starts a wrapped line or dangles at the end of a line.
const KINSOKU_NO_START_RE = /^[,.;:!?…‥—–~～·・)\]}”’»›、。，．；：！？）］｝」』】》〉〕〗〙〛]/;
const KINSOKU_NO_END_RE = /[(\[{“‘«‹（［｛「『【《〈〔〖〘〚]$/;

function segmentKinsokuGroups(text) {
  const groups = [];
  for (const match of text.matchAll(/\s+|\S+/g)) {
    const [tok] = match;
    const start = match.index;
    const end = start + tok.length;
    const isSpace = /^\s+$/.test(tok);
    if (!isSpace && groups.length >= 2 && groups[groups.length - 1].isSpace
      && !groups[groups.length - 2].isSpace
      && (KINSOKU_NO_START_RE.test(tok) || KINSOKU_NO_END_RE.test(groups[groups.length - 2].text))) {
      const space = groups.pop();
      const prev = groups[groups.length - 1];
      prev.text += space.text + tok;
      prev.end = end;
      prev.atomic = true;
    } else {
      groups.push({
        text: tok,
        start,
        end,
        isSpace,
        atomic: !isSpace && /[^\p{L}\p{M}\p{N}]/u.test(tok),
      });
    }
  }
  return groups;
}

function createKinsokuFragment(text, query = '') {
  const frag = document.createDocumentFragment();
  if (!text) return frag;
  for (const group of segmentKinsokuGroups(text)) {
    if (group.atomic) {
      const span = document.createElement('span');
      span.className = 'lyric-kinsoku';
      span.appendChild(createHighlightedFragment(group.text, query));
      frag.appendChild(span);
    } else {
      frag.appendChild(createHighlightedFragment(group.text, query));
    }
  }
  return frag;
}

function buildKaraokeSyllables(seg, index) {
  $nowLyricCurrent.replaceChildren();
  const line = isKaraokeEnabled() ? currentSong.syllableTiming[index] : null;
  const syllables = [];
  const connectors = [];
  let unitIndex = 0;

  function appendUntimedText(parent, text) {
    if (!text) return;
    if (!line || !/\p{P}/u.test(text)) {
      parent.appendChild(createHighlightedFragment(text, activeQuery));
      return;
    }

    for (const part of text.split(/(\p{P}+)/u)) {
      if (!part) continue;
      if (/^\p{P}/u.test(part)) {
        const punct = document.createElement('span');
        punct.className = 'karaoke-punct';
        punct.textContent = part;
        parent.appendChild(punct);
        connectors.push({ el: punct, afterIndex: syllables.length - 1, filled: false });
      } else {
        parent.appendChild(createHighlightedFragment(part, activeQuery));
      }
    }
  }

  for (const group of segmentKinsokuGroups(seg.poj)) {
    const parent = group.atomic ? document.createElement('span') : $nowLyricCurrent;
    let offset = group.start;

    while (line && line.syllables[unitIndex]?.offset < group.end) {
      const unit = line.syllables[unitIndex];
      appendUntimedText(parent, seg.poj.slice(offset, unit.offset));
      unitIndex += 1;
      const el = document.createElement('span');
      el.className = 'karaoke-syllable';
      el.appendChild(createHighlightedFragment(unit.text, activeQuery));
      parent.appendChild(el);
      syllables.push({ ...unit, el, lastFill: '0%' });
      offset = unit.offset + unit.text.length;
    }

    appendUntimedText(parent, seg.poj.slice(offset, group.end));
    if (group.atomic) {
      parent.className = 'now-lyric-token';
      $nowLyricCurrent.appendChild(parent);
    }
  }

  karaokeState = line ? { syllables, connectors, source: line.source || '', layout: null } : null;
  updateSourceBadge();
}

function invalidateKaraokeLayout() {
  if (karaokeState) karaokeState.layout = null;
}

function getPlaybackRateSafe() {
  if (player && playerReady) {
    try {
      const rate = player.getPlaybackRate?.();
      if (Number.isFinite(rate) && rate > 0) return rate;
    } catch (_) {}
  }
  const fallback = Number(currentPlaybackSpeed);
  return Number.isFinite(fallback) && fallback > 0 ? fallback : 1;
}

function samplePlaybackTime(rawSec, playing, perfMs = performance.now()) {
  if (!playbackClock) return rawSec;
  return playbackClock.sample({
    rawSec,
    playing,
    rate: getPlaybackRateSafe(),
    perfMs,
  });
}

function measureKaraokeLayout() {
  if (!karaokeState || !$nowLyricKaraokeWrap || !$karaokeDot) return null;
  const { syllables } = karaokeState;
  if (!syllables.length) return null;

  const wrapRect = $nowLyricKaraokeWrap.getBoundingClientRect();
  if (!wrapRect.width) {
    // A transient zero-width layout during resize must not interrupt the dot.
    return null;
  }

  const isCompact = wrapRect.width <= 480;
  const dotStyleHeight = parseFloat(getComputedStyle($karaokeDot).height);
  const dotSize = (Number.isFinite(dotStyleHeight) && dotStyleHeight > 0)
    ? dotStyleHeight
    : ($karaokeDot.offsetHeight || (isCompact ? 9 : 10));
  const clearance = isCompact ? 4 : 5;
  const desiredArc = isCompact ? 8 : 11;

  const firstStyle = getComputedStyle(syllables[0].el);
  const padTop = parseFloat(firstStyle.paddingTop) || 0;
  const padBottom = parseFloat(firstStyle.paddingBottom) || 0;

  // Batch all DOM layout reads in one pass before any style writes.
  const rects = syllables.map((s) => s.el.getBoundingClientRect());
  const rowBottoms = [];
  const rowIndices = new Array(syllables.length);
  let curRowIdx = 0;
  let curRowTop = rects[0].top + padTop;
  let curRowBottom = rects[0].bottom - padBottom;
  rowIndices[0] = 0;

  for (let i = 1; i < rects.length; i++) {
    const r = rects[i];
    const rTop = r.top + padTop;
    const rBottom = r.bottom - padBottom;
    const rHeight = Math.max(1, r.height - padTop - padBottom);
    const rowThreshold = Math.max(4, rHeight * 0.5);
    if (rTop - curRowTop > rowThreshold) {
      rowBottoms[curRowIdx] = curRowBottom;
      curRowIdx += 1;
      curRowTop = rTop;
      curRowBottom = rBottom;
    } else {
      curRowBottom = Math.max(curRowBottom, rBottom);
    }
    rowIndices[i] = curRowIdx;
  }
  rowBottoms[curRowIdx] = curRowBottom;

  const items = new Array(syllables.length);
  for (let i = 0; i < rects.length; i++) {
    const r = rects[i];
    const rTop = r.top + padTop;
    const rowIndex = rowIndices[i];
    const prevRowBottom = rowIndex > 0 ? rowBottoms[rowIndex - 1] : null;
    const restY = rTop - wrapRect.top - clearance;
    const ceilingY = prevRowBottom !== null ? (prevRowBottom - wrapRect.top + 4) : 2;
    const arcHeight = Math.min(desiredArc, Math.max(0, restY - dotSize - ceilingY));
    items[i] = {
      centerX: r.left - wrapRect.left + r.width / 2,
      restY,
      arcHeight,
      rowIndex,
    };
  }

  karaokeState.layout = { items, wrapWidth: wrapRect.width };
  return karaokeState.layout;
}

const KARAOKE_SWEEP_RATIO = 0.5;

function getKaraokeReadAheadSec(line) {
  const source = typeof line?.source === 'string' ? line.source : '';
  if (source.startsWith('screen-')) return 0;
  if (!source || source.startsWith('audio-')) return KARAOKE_AUDIO_READ_AHEAD_SEC;
  return 0;
}

function getSyllableSweepEnd(unit) {
  const activeEnd = unit.rests?.length ? Math.min(unit.end, unit.rests[0].start) : unit.end;
  const span = Math.max(0, activeEnd - unit.start);
  return unit.start + span * KARAOKE_SWEEP_RATIO;
}

function renderKaraokeAtTime(nowSec, isPlaying) {
  if (!karaokeState || !isKaraokeEnabled()) {
    hideKaraokeDot();
    return;
  }

  const { syllables, connectors } = karaokeState;
  const clockSec = isPlaying ? nowSec + getKaraokeReadAheadSec(karaokeState) : nowSec;
  // Keep the last started syllable selected during gaps in the line.
  const index = syllables.findLastIndex((unit) => unit.start <= clockSec);
  if (index < 0) {
    hideKaraokeDot();
    return;
  }

  // Measure layout ONCE per line/resize BEFORE writing any styles (zero per-frame reflow).
  const layout = karaokeState.layout || measureKaraokeLayout();

  const reducedMotion = prefersReducedMotion;
  for (let i = 0; i < syllables.length; i++) {
    const s = syllables[i];
    const sweepEnd = getSyllableSweepEnd(s);
    let fillPct = '0%';
    if (clockSec >= sweepEnd || (clockSec >= s.start && sweepEnd <= s.start)) {
      fillPct = '100%';
    } else if (clockSec >= s.start) {
      if (reducedMotion) {
        fillPct = '100%';
      } else {
        const p = Math.min(1, Math.max(0, (clockSec - s.start) / (sweepEnd - s.start)));
        fillPct = `${(p * 100).toFixed(1)}%`;
      }
    }
    if (s.lastFill !== fillPct) {
      s.el.style.setProperty('--karaoke-fill', fillPct);
      s.lastFill = fillPct;
    }
  }

  for (let i = 0; i < connectors.length; i++) {
    const connector = connectors[i];
    const shouldFill = connector.afterIndex < 0
      ? clockSec >= syllables[0].start
      : clockSec >= getSyllableSweepEnd(syllables[connector.afterIndex]) || connector.afterIndex < index;
    if (connector.filled !== shouldFill) {
      connector.el.classList.toggle('is-swept', shouldFill);
      connector.filled = shouldFill;
    }
  }

  if (!$karaokeDot || !$nowLyricKaraokeWrap || !layout) return;
  const pos = window.PehoejiKaraokeMotion
    ? window.PehoejiKaraokeMotion.computeKaraokeDotPosition({
      syllables,
      layoutItems: layout.items,
      index,
      clockSec,
      isPlaying,
      reducedMotion,
    })
    : { x: layout.items[index].centerX, y: layout.items[index].restY, resting: !isPlaying };
  if (!pos) return;

  $karaokeDot.hidden = false;
  $karaokeDot.classList.toggle('is-resting', Boolean(pos.resting));
  $karaokeDot.style.transform = `translate3d(${pos.x.toFixed(2)}px, ${pos.y.toFixed(2)}px, 0)`;
}

function stopKaraokeLoop() {
  if (karaokeRaf !== null) {
    cancelAnimationFrame(karaokeRaf);
    karaokeRaf = null;
  }
}

function syncLyricAtTime(now, playing, perfMs = performance.now()) {
  if (!currentSong) return;
  const karaoke = isKaraokeEnabled();
  if (playing && loopLine && lastShownIndex >= 0 && currentSong.hasTimedLyrics) {
    const seg = currentSong.segments[lastShownIndex];
    const timed = karaoke ? currentSong.syllableTiming[lastShownIndex] : null;
    const start = timed?.start ?? seg.start;
    const end = timed?.end ?? (seg.end === null ? null : seg.end - 0.15);
    if (end !== null && end > start && now >= end) {
      if (!playbackClock?.isSeekPending(perfMs)) {
        playbackClock?.notifySeek(start, perfMs);
        player.seekTo(start, true);
        renderKaraokeAtTime(start, true);
      }
      return;
    }
  }
  const canPreview = playing && !loopLine && currentSong.hasTimedLyrics;
  const index = findActive(now, playing);
  const nextIndex = index + 1;
  const nextSegmentStart = currentSong.segments[nextIndex]?.start;
  const nextStart = karaoke ? currentSong.syllableTiming[nextIndex]?.start ?? nextSegmentStart : nextSegmentStart;
  const secondsUntilNext = nextStart - now;
  if (longWaitPreviewStart !== nextStart) longWaitPreviewStart = null;
  // Remember long waits as the live countdown moves below the threshold.
  if (canPreview && secondsUntilNext > LONG_LYRIC_WAIT_SECONDS) longWaitPreviewStart = nextStart;
  const longWait = longWaitPreviewStart === nextStart;
  const previewLead = longWait ? LONG_WAIT_PREVIEW_LEAD_SECONDS : LYRIC_PREVIEW_LEAD_SECONDS;

  setActive(index, { scroll: playing });
  $nowLyricNextBox.classList.toggle('is-near-start',
    canPreview && secondsUntilNext > 0 && now >= nextStart - previewLead);
  if (karaoke) {
    renderKaraokeAtTime(now, playing);
  }
}

function startKaraokeLoop() {
  stopKaraokeLoop();
  if (!isKaraokeEnabled()) return;
  const tick = (perfMs) => {
    karaokeRaf = null;
    if (!player || !playerReady || !isKaraokeEnabled()) return;
    try {
      const rawNow = player.getCurrentTime();
      const playing = player.getPlayerState() === 1;
      if (Number.isFinite(rawNow)) {
        const now = samplePlaybackTime(rawNow, playing, perfMs);
        syncLyricAtTime(now, playing, perfMs);
      }
      if (playing) karaokeRaf = requestAnimationFrame(tick);
    } catch (_) {}
  };
  karaokeRaf = requestAnimationFrame(tick);
}

function updateNowLyricStage(index) {
  if (!$nowLyricCurrent) return;
  const next = currentSong?.segments[index + 1];
  if ($nowLyricNextBox) {
    if (next && $nowLyricNext.textContent !== next.poj) {
      $nowLyricNext.replaceChildren(createKinsokuFragment(next.poj));
    }
    $nowLyricNextBox.hidden = !next;
    $nowLyricNextBox.classList.remove('is-near-start');
  }

  if (!currentSong || !currentSong.segments.length) {
    karaokeState = null;
    updateSourceBadge();
    hideKaraokeDot();
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    $nowLyricTime.textContent = '0:00';
    if (window.PehoejiI18n) window.PehoejiI18n.bind($nowLyricCurrent, 'selectSongPrompt');
    else $nowLyricCurrent.textContent = tr('selectSongPrompt');
    $nowLyricCurrent.classList.add('is-intro');
    return;
  }

  const segs = currentSong.segments;
  if (index < 0) {
    karaokeState = null;
    updateSourceBadge();
    hideKaraokeDot();
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    const first = segs[0];
    const startStr = formatDuration(first.start);
    $nowLyricTime.textContent = startStr;
    if (window.PehoejiI18n) window.PehoejiI18n.bind($nowLyricCurrent, 'introText', { start: startStr });
    else $nowLyricCurrent.textContent = tr('introText', { start: startStr });
    $nowLyricCurrent.classList.add('is-intro');
    return;
  }

  const seg = segs[index];
  const start = isKaraokeEnabled() ? currentSong.syllableTiming[index]?.start ?? seg.start : seg.start;
  $nowLyricTime.textContent = formatDuration(start);
  $nowLyricCurrent.classList.remove('is-intro');
  if (window.PehoejiI18n) window.PehoejiI18n.release($nowLyricCurrent);
  buildKaraokeSyllables(seg, index);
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
  $autoplayNotice.hidden = true;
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

function getCurrentStageIndex(song = currentSong) {
  if (!song?.segments.length) return -1;
  if (lastShownIndex >= 0) return Math.min(lastShownIndex, song.segments.length - 1);
  return song.segments[0].start === 0 ? 0 : -1;
}

function resolveSongMetadata(meta, parsed) {
  return {
    title: formatSongTitle(parsed.front?.title || meta.title),
    artist: parsed.front?.artist || meta.artist,
    coverArtists: parsed.coverArtists || window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front?.coverArtists),
    videoId: parsed.front?.videoId || meta.videoId,
    duration: Number(parsed.front?.duration) || meta.duration,
    segments: parsed.segments.map((s) => ({ ...s })),
  };
}

function highlightCatalogActiveSong(songId, { scrollIntoView = true } = {}) {
  let activeCatalogBtn = null;
  $songList.querySelectorAll('.song-btn').forEach((btn) => {
    if (btn.dataset.songId === songId) {
      btn.setAttribute('aria-current', 'true');
      activeCatalogBtn = btn;
    } else {
      btn.removeAttribute('aria-current');
    }
  });
  if (scrollIntoView && activeCatalogBtn && !isMobileLayout()) {
    const listRect = $songList.getBoundingClientRect();
    const btnRect = activeCatalogBtn.getBoundingClientRect();
    if (btnRect.top < listRect.top || btnRect.bottom > listRect.bottom) {
      const target = $songList.scrollTop + (btnRect.top - listRect.top) - ($songList.clientHeight / 2) + (btnRect.height / 2);
      $songList.scrollTo({ top: Math.max(0, target), behavior: 'auto' });
    }
  }
}

function renderSongMeta({ artist, coverArtists = [], duration, lineCount = null }) {
  const tags = splitOriginalArtists(artist).map((name) =>
    createSongMetaTag(artistTagPrefix + name, coverArtists.length ? tr('originalCredit', { name }) : name)
  );
  for (const name of coverArtists) {
    tags.push(createSongMetaTag(artistTagPrefix + name, tr('coverCredit', { names: name })));
  }
  if (coverArtists.length) {
    tags.push(createSongMetaTag('cover', trTag('cover')));
  }
  const details = document.createElement('span');
  details.className = 'stage-meta-details';
  const durText = formatDuration(duration);
  details.textContent = lineCount === null
    ? durText
    : `${durText} · ${tr('linesBadge', { count: lineCount })}`;
  $songMeta.replaceChildren(...tags, details);
}

function renderPreliminarySongMeta(meta, coverArtists = []) {
  renderSongMeta({ artist: meta.artist, coverArtists, duration: meta.duration });
}

function renderCurrentSongMeta() {
  if (!currentSong) return;
  renderSongMeta({
    artist: currentSong.artist,
    coverArtists: currentSong.coverArtists,
    duration: currentSong.duration,
    lineCount: currentSong.segments.length,
  });
}

async function hydrateSongSyllables(song, { kind = 'active', priority } = {}) {
  if (!song || song.syllableTiming || !song.syllableTimingAvailable || song.syllableTimingPending) return;
  song.syllableTimingPending = true;
  if (currentSong === song) updateSourceBadge();

  try {
    const timingData = await fetchSyllableTimingData(song.id, { kind, priority });
    let validated = null;
    if (timingData) {
      try {
        validated = validateSyllableTiming(timingData, song.segments, song.id, song.videoId);
      } catch (_) {}
    }
    song.syllableTimingPending = false;
    song.syllableTiming = validated;
    song.syllableTimingAvailable = Boolean(validated);
    if (currentSong !== song) return;

    updateNowLyricStage(getCurrentStageIndex(song));
    refreshKaraokeStatic();
    if (validated && player && playerReady) {
      try {
        if (player.getPlayerState?.() === 1) startKaraokeLoop();
      } catch (_) {}
    }
    scheduleUpcomingSongPrefetch();
  } catch (_) {
    song.syllableTimingPending = false;
    if (currentSong === song) {
      updateSourceBadge();
      scheduleUpcomingSongPrefetch();
    }
  }
}

async function revalidateSongFromSource(meta, committedSong, previousRawText) {
  try {
    const freshText = await fetchSongText(meta.id, { kind: 'background', priority: 'low' });
    if (freshText === previousRawText) {
      if (searchIndex[meta.id]) searchIndex[meta.id].fromSource = true;
      return;
    }
    const updated = indexSongText(meta, freshText, { fromSource: true });
    if (corpusLoaded) rebuildCorpusWordsFromIndex();
    if (currentSong !== committedSong) return;

    const resolved = resolveSongMetadata(meta, updated);
    const { title, artist, coverArtists, videoId, duration, segments: liveSegs } = resolved;
    const prevVideoId = committedSong.videoId;

    committedSong.title = title;
    committedSong.artist = artist;
    committedSong.coverArtists = coverArtists;
    committedSong.duration = duration;
    committedSong.segments = liveSegs;
    committedSong.hasTimedLyrics = updated.hasTimedLyrics;

    if (videoId !== prevVideoId) {
      committedSong.videoId = videoId;
      loadVideo(videoId, false);
    }

    if (committedSong.syllableTimingAvailable) {
      const cachedSyl = getCachedSyllableTiming(meta.id, liveSegs, videoId);
      if (cachedSyl.hit) {
        committedSong.syllableTiming = cachedSyl.timing;
        committedSong.syllableTimingAvailable = Boolean(cachedSyl.timing);
      } else {
        committedSong.syllableTiming = null;
      }
    }

    setSongTitle(title);
    renderCurrentSongMeta();
    updateSongDocumentMeta();
    syncSliderUI(player && playerReady ? (player.getCurrentTime?.() || 0) : 0, duration);
    renderScrubberTicks(liveSegs, duration);
    renderLyrics(committedSong.segments);
    if (lastShownIndex >= liveSegs.length) {
      lastShownIndex = liveSegs.length - 1;
    }
    const activeIdx = getCurrentStageIndex(committedSong);
    if (activeIdx >= 0) highlightActiveRow(activeIdx, false);
    updateNowLyricStage(activeIdx);
    refreshKaraokeStatic();
  } catch (_) {}
}

async function loadSong(songId, { autoplay = false } = {}) {
  const meta = SONGS.find((s) => s.id === songId);
  if (!meta) return;
  const request = { songId };
  pendingSongLoad = request;

  abortInFlightByKind('active', songId);
  abortInFlightByKind('prefetch', songId);

  lastShownIndex = -1;
  longWaitPreviewStart = null;
  isScrubbing = false;
  $btnLoop.setAttribute('aria-pressed', String(loopLine));
  $wordInspector.hidden = true;
  lastInspectedWord = null;
  clearPlayerFallback();
  stopKaraokeLoop();
  playbackClock?.reset();
  $lyricsScroll.scrollTop = 0;

  const cachedDoc = searchIndex[songId];
  const hasCachedLyrics = Boolean(cachedDoc && !cachedDoc.fetchFailed && cachedDoc.segments.length > 0);
  const wantSyllables = Boolean(meta.syllableTiming) && prefersSyllableMode();

  const textPromise = hasCachedLyrics
    ? null
    : fetchSongText(songId, { kind: 'active', priority: 'high' });

  let earlyTimingFailed = false;
  if (wantSyllables && !syllableTimingCache.has(songId)) {
    fetchSyllableTimingData(songId, { kind: 'active' }).catch(() => {
      earlyTimingFailed = true;
      return null;
    });
  }

  // Stage 0: Optimistic title/meta/scrubber + synchronous video load inside user gesture
  const initialVideoId = (hasCachedLyrics && cachedDoc.front?.videoId) || meta.videoId;
  const initialDuration = (hasCachedLyrics && Number(cachedDoc.front?.duration)) || meta.duration;
  if (!hasCachedLyrics) {
    setSongTitle(meta.title);
    if ($linkAddEditSong) {
      $linkAddEditSong.href = `editor.html?song=${encodeURIComponent(songId)}`;
    }
    renderPreliminarySongMeta(meta);
    syncSliderUI(0, initialDuration);
    renderScrubberTicks([], initialDuration);
    highlightCatalogActiveSong(songId);
    $lyrics.innerHTML = `<li class="lyrics-placeholder" data-i18n="loadingLyrics">${tr('loadingLyrics')}</li>`;
  }
  loadVideo(initialVideoId, autoplay);

  try {
    // Stage 1: Commit lyrics immediately without waiting on syllable timing JSON
    let parsed;
    if (hasCachedLyrics) {
      parsed = cachedDoc;
    } else {
      try {
        parsed = indexSongText(meta, await textPromise, { fromSource: true });
      } catch (err) {
        if (pendingSongLoad !== request || err?.name === 'AbortError') return;
        // Offline or flaky network: fall back to the copy in the search bundle.
        parsed = searchIndex[songId];
        if (!parsed || parsed.fetchFailed || !parsed.segments.length) throw err;
      }
    }

    if (pendingSongLoad !== request) return;

    const { title, artist, coverArtists, videoId, duration, segments: liveSegs } = resolveSongMetadata(meta, parsed);
    const cachedSyl = meta.syllableTiming
      ? getCachedSyllableTiming(songId, liveSegs, videoId)
      : { hit: true, timing: null };

    const committedSong = {
      id: songId,
      videoId,
      title,
      artist,
      coverArtists,
      duration,
      segments: liveSegs,
      syllableTiming: cachedSyl.timing,
      syllableTimingPending: false,
      syllableTimingAvailable: meta.syllableTiming
        ? (cachedSyl.hit ? Boolean(cachedSyl.timing) : true)
        : false,
      hasTimedLyrics: parsed.hasTimedLyrics,
    };

    lastShownIndex = -1;
    longWaitPreviewStart = null;
    currentSong = committedSong;

    setSongTitle(title);
    if ($linkAddEditSong) {
      $linkAddEditSong.href = `editor.html?song=${encodeURIComponent(songId)}`;
    }
    renderCurrentSongMeta();
    updateSongDocumentMeta();

    syncSliderUI(0, duration);
    renderScrubberTicks(liveSegs, duration);
    setControlsEnabled(true);
    renderLyrics(committedSong.segments);
    updateNowLyricStage(getCurrentStageIndex(committedSong));
    highlightCatalogActiveSong(songId);

    if (videoId !== initialVideoId) {
      loadVideo(videoId, autoplay);
    }
    updateUrlState();
    announce(tr('annLoaded', { title }));

    // Stage 2: Non-blocking syllable upgrade, background source revalidation & upcoming prefetch
    if (wantSyllables && !cachedSyl.hit && !earlyTimingFailed) {
      hydrateSongSyllables(committedSong, { kind: 'active' });
    } else {
      scheduleUpcomingSongPrefetch();
    }

    if (hasCachedLyrics && !cachedDoc.fromSource) {
      revalidateSongFromSource(meta, committedSong, cachedDoc.rawText);
    }
  } catch (err) {
    if (pendingSongLoad !== request || err?.name === 'AbortError') return;
    console.error('Failed to load song:', err);
    $lyrics.innerHTML = `<li class="lyrics-placeholder" data-i18n="loadError">${tr('loadError')}</li>`;
  } finally {
    if (pendingSongLoad === request) pendingSongLoad = null;
  }
}

// ============================================================
// Lyric Sync, Seeking & Line Looping
// ============================================================
function findActive(now, playing = false) {
  if (!currentSong || !currentSong.segments.length) return -1;
  const segs = currentSong.segments;
  if (!currentSong.hasTimedLyrics) return 0;
  if (isKaraokeEnabled()) {
    const timing = currentSong.syllableTiming;
    for (let i = segs.length - 1; i >= 0; i--) {
      const lead = playing ? getKaraokeReadAheadSec(timing[i]) : 0;
      if (now + lead >= (timing[i]?.start ?? segs[i].start)) return i;
    }
    return -1;
  }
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
      const row = rows[index];
      const leadRow = rows[Math.max(0, index - 2)];
      const scrollRect = $lyricsScroll.getBoundingClientRect();
      const topInset = parseFloat(getComputedStyle($lyricsScroll).paddingTop);
      const rowRect = row.getBoundingClientRect();
      const leadTop = leadRow.getBoundingClientRect().top;
      // Keep up to two earlier lines above the current one, as space allows.
      const targetTop = Math.min(rowRect.top, Math.max(leadTop - topInset, rowRect.bottom - $lyricsScroll.clientHeight));
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      $lyricsScroll.scrollTo({
        top: Math.max(0, $lyricsScroll.scrollTop + targetTop - scrollRect.top),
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
}

function seekToLine(index, playAfterSeek = false) {
  if (!currentSong || !currentSong.segments.length) return;
  const clamped = Math.max(0, Math.min(currentSong.segments.length - 1, index));
  const seg = currentSong.segments[clamped];
  const start = isKaraokeEnabled() ? currentSong.syllableTiming[clamped]?.start ?? seg.start : seg.start;
  setActive(clamped);
  if (isKaraokeEnabled()) {
    renderKaraokeAtTime(start, false);
  }

  if (player && playerReady) {
    try {
      playbackClock?.notifySeek(start, performance.now());
      player.seekTo(start, true);
      if (playAfterSeek && player.getPlayerState() !== 1) {
        player.playVideo();
      }
      syncSliderUI(start, player.getDuration() || currentSong.duration);
    } catch (_) {}
  }
}

function startPoll() {
  stopPoll();
  pollTimer = window.setInterval(() => {
    if (!player || !playerReady || !currentSong) return;
    try {
      const rawNow = player.getCurrentTime();
      if (Number.isFinite(rawNow)) {
        const isPlaying = player.getPlayerState && player.getPlayerState() === 1;
        const perfMs = performance.now();
        const now = (isPlaying && isKaraokeEnabled())
          ? (playbackClock?.getDisplaySec() ?? rawNow)
          : samplePlaybackTime(rawNow, isPlaying, perfMs);
        syncSliderUI(now, player.getDuration() || currentSong.duration);
        if (!isPlaying || !isKaraokeEnabled()) syncLyricAtTime(now, isPlaying, perfMs);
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

function requestYouTubeApi() {
  if (document.getElementById('youtube-iframe-api')) return;
  const script = document.createElement('script');
  script.id = 'youtube-iframe-api';
  script.src = 'https://www.youtube.com/iframe_api';
  script.async = true;
  document.head.appendChild(script);
}

function disableYouTubeCaptions() {
  if (!player || !playerReady) return;
  try {
    // Check YouTube's active track, then clear it even when the browser remembers a prior choice.
    player.getOption('captions', 'track');
    player.setOption('captions', 'track', {});
  } catch (_) {}
}

function loadVideo(videoId, autoplay) {
  if (!videoId) return;
  pendingPlaybackRate = Number(currentPlaybackSpeed);
  playingVideoId = null;
  if (player && playerReady) {
    try {
      if (autoplay) player.loadVideoById(videoId);
      else player.cueVideoById(videoId);
      disableYouTubeCaptions();
    } catch (e) {
      console.error('YouTube loadVideo error:', e);
    }
    return;
  }

  pendingVideo = { id: videoId, autoplay };
  if (ytApiReady && !player) {
    initPlayer(videoId, autoplay);
  } else if (!ytApiReady) {
    requestYouTubeApi();
  }
}

function initPlayer(videoId, autoplay = false) {
  if (!window.YT || !window.YT.Player) {
    pendingVideo = { id: videoId, autoplay };
    return;
  }
  const playerVars = {
    autoplay: autoplay ? 1 : 0,
    cc_load_policy: 0,
    controls: $youtubeControls.checked ? 1 : 0,
    disablekb: $youtubeControls.checked ? 0 : 1,
    rel: 0,
    playsinline: 1,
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
      onPlaybackRateChange: (e) => {
        if (e.target === player && Number.isFinite(e.data)) {
          playbackClock?.setRate(e.data, performance.now());
        }
      },
      onApiChange: (e) => {
        if (e.target === player) disableYouTubeCaptions();
      },
      onAutoplayBlocked: (e) => {
        if (e.target !== player) return;
        updatePlayPauseText();
        $autoplayNotice.hidden = false;
      },
      onError: (e) => {
        if (e.target !== player) return;
        console.warn('YouTube player error code:', e && e.data);
        const vid = currentSong ? currentSong.videoId : videoId;
        showPlayerFallback(vid, e && e.data);
      },
    },
  });
}

function onPlayerReady(e) {
  if (e.target !== player) return;
  playerReady = true;
  disableYouTubeCaptions();
  if (pendingVideo) {
    const next = pendingVideo;
    pendingVideo = null;
    try {
      const currentVid = player.getVideoData && player.getVideoData().video_id;
      if (next.resume) {
        const { position, volume, muted, rate } = next.resume;
        player.setVolume(volume);
        if (muted) player.mute();
        else player.unMute();
        pendingPlaybackRate = rate;
        const video = { videoId: next.id, startSeconds: position };
        if (next.autoplay) player.loadVideoById(video);
        else player.cueVideoById(video);
        disableYouTubeCaptions();
      } else if (currentVid !== next.id) {
        if (next.autoplay) player.loadVideoById(next.id);
        else player.cueVideoById(next.id);
        disableYouTubeCaptions();
      } else if (next.autoplay) {
        player.playVideo();
      }
    } catch (_) {}
  }
  applyPlaybackSpeed(pendingPlaybackRate ?? undefined);
  updatePlayPauseText();
  startPoll();
}

function onPlayerStateChange(e) {
  if (e.target !== player) return;
  disableYouTubeCaptions();
  updatePlayPauseText();
  if (pendingPlaybackRate !== null && (e.data === 1 || e.data === 5)) {
    applyPlaybackSpeed(pendingPlaybackRate);
    pendingPlaybackRate = null;
  }
  if (e.data === 1) {
    playingVideoId = e.target.getVideoData?.()?.video_id || currentSong?.videoId;
    clearPlayerFallback();
    startPoll();
    startKaraokeLoop();
  } else {
    stopKaraokeLoop();
    if (e.data === 0 && currentSong && currentSong.segments.length) {
      playbackClock?.reset();
      setActive(currentSong.segments.length - 1);
      renderKaraokeAtTime(Infinity, false);
    } else if (player && playerReady) {
      try {
        const perfMs = performance.now();
        const rawNow = player.getCurrentTime() || 0;
        const now = samplePlaybackTime(rawNow, false, perfMs);
        syncLyricAtTime(now, false, perfMs);
      } catch (_) {}
    }
    if (e.data === 0) finishSong(e.target.getVideoData?.()?.video_id);
  }
}

function finishSong(endedVideoId) {
  if (pendingSongLoad || !currentSong || playingVideoId !== currentSong.videoId) return;
  if (endedVideoId && endedVideoId !== currentSong.videoId) return;
  playingVideoId = null;

  if (loopLine && currentSong.hasTimedLyrics && lastShownIndex >= 0) {
    seekToLine(lastShownIndex, true);
    return;
  }

  if (playbackMode === 'repeat') {
    restartCurrentSong();
  } else {
    const nextId = pickNextSongId({ preferShuffle: playbackMode === 'shuffle' });
    if (nextId) loadSong(nextId, { autoplay: true });
  }
}

function updatePlayPauseText() {
  let playing = false;
  if (player && playerReady) {
    try {
      playing = player.getPlayerState() === 1;
    } catch (_) {}
  }
  const playKey = playing ? 'pause' : 'play';
  const ariaKey = playing ? 'pauseAria' : 'playAria';
  if ($playPauseLabel) {
    if (window.PehoejiI18n) window.PehoejiI18n.bind($playPauseLabel, playKey);
    else $playPauseLabel.textContent = tr(playKey);
  }
  setSvgVisible($iconPlay, !playing);
  setSvgVisible($iconPause, playing);
  if (window.PehoejiI18n) window.PehoejiI18n.bindAttr($btnPlayPause, 'aria', ariaKey);
  else $btnPlayPause.setAttribute('aria-label', tr(ariaKey));
}

window.onYouTubeIframeAPIReady = function onYouTubeIframeAPIReady() {
  ytApiReady = true;
  const target = pendingVideo || (currentSong ? { id: currentSong.videoId, autoplay: false } : null);
  if (target && !player) {
    initPlayer(target.id, target.autoplay);
  }
};

function getNextSongPool() {
  const filtered = (activeQuery.trim() || activeTag)
    ? searchSongs(activeQuery, activeTag).map((r) => r.song)
    : SONGS;
  return filtered.length > 1 ? filtered : SONGS;
}

function ensureShuffleQueue(pool, currentId) {
  const poolIds = new Set(pool.map((song) => song.id));
  shuffleQueue = shuffleQueue.filter((id) => id !== currentId && poolIds.has(id));
  if (!shuffleQueue.length) {
    shuffleQueue = pool.map((song) => song.id).filter((id) => id !== currentId);
    for (let i = shuffleQueue.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [shuffleQueue[i], shuffleQueue[j]] = [shuffleQueue[j], shuffleQueue[i]];
    }
  }
}

function peekNextSongId({ preferShuffle = true } = {}) {
  if (playbackMode === 'repeat') return null;
  const pool = getNextSongPool();
  if (pool.length <= 1) return null;
  const currentId = currentSong?.id;

  if (preferShuffle && playbackMode === 'shuffle') {
    ensureShuffleQueue(pool, currentId);
    return shuffleQueue[0] || null;
  }

  const curIdx = pool.findIndex((song) => song.id === currentId);
  const nextIdx = curIdx >= 0 ? (curIdx + 1) % pool.length : 0;
  return pool[nextIdx]?.id || null;
}

function pickNextSongId({ preferShuffle = true } = {}) {
  const nextId = peekNextSongId({ preferShuffle });
  if (nextId && preferShuffle && playbackMode === 'shuffle' && shuffleQueue[0] === nextId) {
    shuffleQueue.shift();
  }
  return nextId;
}

function restartCurrentSong() {
  if (!currentSong) return;
  setActive(-1, { scroll: false });
  if (player && playerReady && playingVideoId === currentSong.videoId) {
    try {
      playbackClock?.notifySeek(0, performance.now());
      player.seekTo(0, true);
      player.playVideo();
      syncSliderUI(0, player.getDuration() || currentSong.duration);
      syncLyricAtTime(0, false);
      return;
    } catch (_) {}
  }
  syncSliderUI(0, currentSong.duration);
  loadVideo(currentSong.videoId, true);
}

function playNextSong() {
  if (isControlDisabled($btnNextSong)) return;
  if (playbackMode === 'repeat') {
    restartCurrentSong();
    return;
  }
  const nextId = pickNextSongId({ preferShuffle: true });
  if (nextId) loadSong(nextId, { autoplay: true });
}

// ============================================================
// Playback Preferences, Keyboard Shortcuts & Word Lookup
// ============================================================
$btnPlayPause.addEventListener('click', () => {
  if (isControlDisabled($btnPlayPause) || !player || !playerReady) return;
  try {
    if (player.getPlayerState() === 1) player.pauseVideo();
    else player.playVideo();
  } catch (_) {}
});

if ($btnNextSong) {
  $btnNextSong.addEventListener('click', playNextSong);
}

$btnAutoplayNow.addEventListener('click', () => {
  if (!player || !playerReady) return;
  try {
    // Run both calls directly in the click gesture so browsers can grant audio playback.
    player.unMute();
    player.playVideo();
  } catch (_) {}
});

$btnPrev.addEventListener('click', () => {
  if (isControlDisabled($btnPrev) || !currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekToLine(Math.max(0, cur - 1), false);
});

$btnReplay.addEventListener('click', () => {
  if (isControlDisabled($btnReplay) || !currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekToLine(cur, true);
});

$btnNext.addEventListener('click', () => {
  if (isControlDisabled($btnNext) || !currentSong) return;
  const cur = lastShownIndex < 0 ? -1 : lastShownIndex;
  seekToLine(Math.min(currentSong.segments.length - 1, cur + 1), false);
});

function setLoopLine(enabled, { persist = true, announceChange = true } = {}) {
  loopLine = Boolean(enabled);
  $btnLoop.setAttribute('aria-pressed', String(loopLine));
  if (persist) {
    try { localStorage.setItem(LOOP_LINE_KEY, String(loopLine)); } catch (_) {}
  }
  if (announceChange) {
    announce(loopLine ? tr('annLoopOn') : tr('annLoopOff'));
  }
}

setLoopLine(loopLine, { persist: false, announceChange: false });

$btnLoop.addEventListener('click', () => {
  if (isControlDisabled($btnLoop)) return;
  setLoopLine(!loopLine);
});

// Toolbar roving-tabindex fallback (only when native focusgroup is unsupported)
function initToolbarNavigation() {
  if (!$controls || ('focusGroup' in HTMLElement.prototype)) return;
  const items = Array.from($controls.querySelectorAll('button'));
  if (!items.length) return;

  items.forEach((btn, i) => {
    btn.tabIndex = i === 0 ? 0 : -1;
  });

  $controls.addEventListener('focusin', ({ target }) => {
    if (items.includes(target)) {
      items.forEach((btn) => {
        btn.tabIndex = btn === target ? 0 : -1;
      });
    }
  });

  $controls.addEventListener('keydown', (e) => {
    const idx = items.indexOf(document.activeElement);
    if (idx < 0) return;
    const rtl = getComputedStyle($controls).direction === 'rtl';
    let nextIdx = -1;
    if (e.key === 'ArrowRight') nextIdx = (idx + (rtl ? -1 : 1) + items.length) % items.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx + (rtl ? 1 : -1) + items.length) % items.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = items.length - 1;

    if (nextIdx >= 0) {
      e.preventDefault();
      items[nextIdx].focus();
    }
  });
}

// Progressive hint tooltips for toolbar buttons (only when interestfor + anchor positioning work)
const toolbarHints = [];

function normalizeHintText(str) {
  return String(str || '').replace(/\s+/g, ' ').trim().toLowerCase();
}

function syncToolbarHintAria(btn, tip) {
  const hintText = normalizeHintText(tip.textContent);
  const accName = normalizeHintText(btn.getAttribute('aria-label') || btn.textContent);
  if (!hintText || hintText === accName) {
    tip.removeAttribute('role');
    if (btn.getAttribute('aria-describedby') === tip.id) {
      btn.removeAttribute('aria-describedby');
    }
  } else {
    tip.setAttribute('role', 'tooltip');
    if (!btn.hasAttribute('aria-describedby')) {
      btn.setAttribute('aria-describedby', tip.id);
    }
  }
}

function initToolbarHints() {
  if (!$controls) return;
  if (!('interestForElement' in HTMLButtonElement.prototype) || !CSS.supports('position-area', 'block-end')) {
    return;
  }
  $controls.querySelectorAll('button[title]').forEach((btn, i) => {
    const tip = document.createElement('div');
    tip.id = `deck-tip-${i}`;
    tip.className = 'deck-hint';
    tip.setAttribute('popover', 'hint');
    tip.textContent = btn.getAttribute('title') || '';
    btn.setAttribute('interestfor', tip.id);
    btn.removeAttribute('title');
    syncToolbarHintAria(btn, tip);
    document.body.append(tip);
    toolbarHints.push({ btn, tip });
  });
}

function syncToolbarHints() {
  toolbarHints.forEach(({ btn, tip }) => {
    const titleKey = btn.dataset.i18nTitle;
    let params;
    try { params = btn.dataset.i18nParams ? JSON.parse(btn.dataset.i18nParams) : undefined; } catch (_) {}
    const text = titleKey ? tr(titleKey, params) : (btn.getAttribute('title') || tip.textContent);
    tip.textContent = text;
    btn.removeAttribute('title');
    syncToolbarHintAria(btn, tip);
  });
}

initToolbarNavigation();
initToolbarHints();

function getStoredPlaybackMode() {
  try {
    const mode = localStorage.getItem(PLAYBACK_MODE_KEY);
    if (mode === 'repeat' || mode === 'next') return mode;
  } catch (_) {}
  return 'shuffle';
}

const PLAYBACK_MODES = ['shuffle', 'next', 'repeat'];
const PLAYBACK_MODE_LABEL_KEYS = { shuffle: 'endModeShuffle', next: 'endModeNext', repeat: 'endModeRepeat' };

function updatePlaybackModeButtons() {
  if (!$btnPlaybackMode) return;
  $btnPlaybackMode.dataset.mode = playbackMode;
  $btnPlaybackMode.querySelectorAll('[data-mode-icon]').forEach((icon) => {
    setSvgVisible(icon, icon.dataset.modeIcon === playbackMode);
  });
  const key = PLAYBACK_MODE_LABEL_KEYS[playbackMode];
  if (window.PehoejiI18n) {
    window.PehoejiI18n.bindAttr($btnPlaybackMode, 'aria', key);
    window.PehoejiI18n.bindAttr($btnPlaybackMode, 'title', key);
  } else {
    $btnPlaybackMode.setAttribute('aria-label', tr(key));
    $btnPlaybackMode.title = tr(key);
  }
  if ($btnNextSong) {
    const repeat = playbackMode === 'repeat';
    const ariaKey = repeat ? 'restartSong' : 'nextSong';
    const titleKey = repeat ? 'restartSongTitle' : 'nextSongTitle';
    if (window.PehoejiI18n) {
      window.PehoejiI18n.bindAttr($btnNextSong, 'aria', ariaKey);
      window.PehoejiI18n.bindAttr($btnNextSong, 'title', titleKey);
    } else {
      $btnNextSong.setAttribute('aria-label', tr(ariaKey));
      $btnNextSong.title = tr(titleKey);
    }
  }
  syncToolbarHints();
}

function cyclePlaybackMode() {
  const idx = PLAYBACK_MODES.indexOf(playbackMode);
  playbackMode = PLAYBACK_MODES[(idx + 1) % PLAYBACK_MODES.length];
  updatePlaybackModeButtons();
  try { localStorage.setItem(PLAYBACK_MODE_KEY, playbackMode); } catch (_) {}
  announce(tr(PLAYBACK_MODE_LABEL_KEYS[playbackMode]));
  scheduleUpcomingSongPrefetch();
}

updatePlaybackModeButtons();
$btnPlaybackMode?.addEventListener('click', cyclePlaybackMode);

try {
  $youtubeControls.checked = localStorage.getItem(YOUTUBE_CONTROLS_KEY) === 'true';
} catch (_) {}

function rebuildPlayerForControls() {
  if (!player || !currentSong) return;

  const next = pendingVideo || { id: currentSong.videoId, autoplay: false };
  if (playerReady && player.getVideoData()?.video_id === next.id) {
    const state = player.getPlayerState();
    next.autoplay = state === 1 || (state === 3 && playingVideoId === next.id);
    next.resume = {
      position: player.getCurrentTime() || 0,
      volume: player.getVolume(),
      muted: player.isMuted(),
      rate: player.getPlaybackRate(),
    };
  }

  stopPoll();
  stopKaraokeLoop();
  playbackClock?.reset();
  const previousPlayer = player;
  player = null;
  playerReady = false;
  playingVideoId = null;
  previousPlayer.destroy();
  const mount = document.createElement('div');
  mount.id = 'player';
  $mediaWrap.replaceChildren(mount);
  pendingVideo = next;
  initPlayer(next.id);
}

$youtubeControls.addEventListener('change', () => {
  try { localStorage.setItem(YOUTUBE_CONTROLS_KEY, String($youtubeControls.checked)); } catch (_) {}
  rebuildPlayerForControls();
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
      const perfMs = performance.now();
      playbackClock?.notifySeek(val, perfMs);
      player.seekTo(val, true);
      syncLyricAtTime(val, player.getPlayerState?.() === 1, perfMs);
    } catch (_) {}
  }
});

const VALID_SPEEDS = ['0.75', '0.85', '1', '1.25'];
let currentPlaybackSpeed = (() => {
  try {
    const stored = localStorage.getItem(PLAYBACK_SPEED_KEY);
    if (VALID_SPEEDS.includes(stored)) return stored;
  } catch (_) {}
  return '1';
})();

function updateSpeedUI() {
  if ($speedLabel) $speedLabel.textContent = `${currentPlaybackSpeed}×`;
  if ($btnSpeed) {
    const params = { rate: currentPlaybackSpeed };
    if (window.PehoejiI18n) {
      window.PehoejiI18n.bindAttr($btnSpeed, 'aria', 'speedButton', params);
      window.PehoejiI18n.bindAttr($btnSpeed, 'title', 'speedButton', params);
    } else {
      $btnSpeed.setAttribute('aria-label', tr('speedButton', params));
      $btnSpeed.title = tr('speedButton', params);
    }
  }
  syncToolbarHints();
}

function applyPlaybackSpeed(rate = Number(currentPlaybackSpeed)) {
  if (!playerReady) return;
  try {
    player.setPlaybackRate(rate);
    playbackClock?.setRate(rate, performance.now());
  } catch (_) {}
}

updateSpeedUI();

$btnSpeed?.addEventListener('click', () => {
  if (isControlDisabled($btnSpeed)) return;
  const idx = VALID_SPEEDS.indexOf(currentPlaybackSpeed);
  const rate = VALID_SPEEDS[(idx + 1) % VALID_SPEEDS.length];
  currentPlaybackSpeed = rate;
  updateSpeedUI();
  try { localStorage.setItem(PLAYBACK_SPEED_KEY, rate); } catch (_) {}
  if (pendingPlaybackRate !== null) pendingPlaybackRate = Number(rate);
  applyPlaybackSpeed(Number(rate));
  announce(tr('annSpeed', { rate }));
});

// Cross-tab synchronization for playback & stage preferences
window.addEventListener('storage', (e) => {
  if (e.key === PLAYBACK_MODE_KEY) {
    playbackMode = getStoredPlaybackMode();
    updatePlaybackModeButtons();
  } else if (e.key === PLAYBACK_SPEED_KEY) {
    const stored = e.newValue;
    const nextSpeed = VALID_SPEEDS.includes(stored) ? stored : '1';
    if (nextSpeed !== currentPlaybackSpeed) {
      currentPlaybackSpeed = nextSpeed;
      updateSpeedUI();
      if (pendingPlaybackRate !== null) pendingPlaybackRate = Number(nextSpeed);
      applyPlaybackSpeed(Number(nextSpeed));
    }
  } else if (e.key === YOUTUBE_CONTROLS_KEY) {
    const nextChecked = e.newValue === 'true';
    if ($youtubeControls.checked !== nextChecked) {
      $youtubeControls.checked = nextChecked;
      rebuildPlayerForControls();
    }
  } else if (e.key === FOCUS_MODE_KEY) {
    setFocusMode(getStoredFocusMode(), { persist: false, announceChange: false });
  } else if (e.key === LOOP_LINE_KEY) {
    setLoopLine(getStoredLoopLine(), { persist: false, announceChange: false });
  }
});

// Keep bouncing karaoke dot aligned on resize, focus mode toggle, font load, or pref change
function refreshKaraokeStatic() {
  invalidateKaraokeLayout();
  if (player && playerReady) {
    try {
      const perfMs = performance.now();
      const playing = player.getPlayerState() === 1;
      const rawNow = player.getCurrentTime();
      if (Number.isFinite(rawNow)) {
        const now = (playing && karaokeRaf !== null)
          ? (playbackClock?.getDisplaySec() ?? rawNow)
          : samplePlaybackTime(rawNow, playing, perfMs);
        syncLyricAtTime(now, playing, perfMs);
      }
    } catch (_) {}
  }
}

function handleKaraokeLayoutInvalidated() {
  invalidateKaraokeLayout();
  // While the 60 fps RAF loop is running, let the next tick re-measure with the
  // smooth clock instead of injecting an out-of-band raw getCurrentTime() sample.
  if (karaokeRaf === null) {
    requestAnimationFrame(refreshKaraokeStatic);
  }
}

window.addEventListener('resize', handleKaraokeLayoutInvalidated);
if (window.ResizeObserver && $nowLyricKaraokeWrap) {
  new ResizeObserver(handleKaraokeLayoutInvalidated).observe($nowLyricKaraokeWrap);
}
if (window.MutationObserver) {
  new MutationObserver(handleKaraokeLayoutInvalidated).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-lyric-size', 'data-focus-mode'],
  });
}
if (document.fonts) {
  document.fonts.ready.then(handleKaraokeLayoutInvalidated).catch(() => {});
  document.fonts.addEventListener?.('loadingdone', handleKaraokeLayoutInvalidated);
}
window.addEventListener('poj:timecode-mode', () => {
  stopKaraokeLoop();
  if (prefersSyllableMode()
    && currentSong && !currentSong.syllableTiming
    && currentSong.syllableTimingAvailable && !currentSong.syllableTimingPending) {
    hydrateSongSyllables(currentSong, { kind: 'active' });
  }
  updateNowLyricStage(getCurrentStageIndex());
  refreshKaraokeStatic();
  try {
    if (player && playerReady && player.getPlayerState() === 1) startKaraokeLoop();
  } catch (_) {}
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

  const inToolbar = Boolean(e.target && e.target.closest && e.target.closest('[role="toolbar"]'));

  if (e.key === '/') {
    e.preventDefault();
    $songSearch.focus();
    $songSearch.select();
  } else if (e.key === ' ' && tag !== 'BUTTON' && tag !== 'A') {
    e.preventDefault();
    $btnPlayPause.click();
  } else if ((e.key === 'ArrowLeft' && !inToolbar) || e.key === '[') {
    e.preventDefault();
    $btnPrev.click();
  } else if ((e.key === 'ArrowRight' && !inToolbar) || e.key === ']') {
    e.preventDefault();
    $btnNext.click();
  } else if (e.key === 'n' || e.key === 'N') {
    e.preventDefault();
    playNextSong();
  } else if (e.key === 'r' || e.key === 'R') {
    e.preventDefault();
    $btnReplay.click();
  } else if (e.key === 'l' || e.key === 'L') {
    e.preventDefault();
    $btnLoop.click();
  } else if (e.key === 'f' || e.key === 'F') {
    e.preventDefault();
    toggleFocusModeByUser();
  } else if (e.key === 'Escape' && focusMode) {
    e.preventDefault();
    toggleFocusModeByUser(false);
  }
});

// Search input with IME-safe Enter handling
let searchDebounce = null;
$songSearch.addEventListener('focus', () => {
  queueCatalogRefreshOnIndexReady({ urgent: true });
});

$songSearch.addEventListener('input', (e) => {
  activeQuery = e.target.value;
  $btnClearSearch.hidden = !activeQuery;
  queueCatalogRefreshOnIndexReady({ urgent: true });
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
      loadSong(results[0].song.id, { autoplay: false });
      collapseMobileCatalog();
    } else if (!searchIndexReady && activeQuery.trim()) {
      const pendingQuery = activeQuery;
      ensureSearchIndex({ urgent: true }).then(() => {
        if (activeQuery !== pendingQuery) return;
        const readyResults = applyFilters(true);
        if (readyResults.length > 0) {
          loadSong(readyResults[0].song.id, { autoplay: false });
          collapseMobileCatalog();
        }
      });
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
// Cooperative Yielding, Fetch Coordinator & Bounded Caches
// ============================================================
function yieldToMain() {
  if ('scheduler' in window && typeof window.scheduler.yield === 'function') {
    return window.scheduler.yield();
  }
  return new Promise((resolve) => setTimeout(resolve, 0));
}

function abortInFlightByKind(kind, keepSongId = null) {
  for (const [url, entry] of inFlightFetches.entries()) {
    if (entry.kind === kind && entry.songId !== keepSongId) {
      inFlightFetches.delete(url);
      entry.controller.abort();
    }
  }
}

function fetchResource(url, { songId = null, as = 'text', allow404 = false, kind = 'active', priority } = {}) {
  const existing = inFlightFetches.get(url);
  if (existing && !existing.controller.signal.aborted) {
    if (kind === 'active' && existing.kind === 'prefetch') {
      existing.kind = 'active';
    }
    return existing.promise;
  }

  const controller = new AbortController();
  const opts = { cache: FETCH_CACHE_MODE, signal: controller.signal };
  if (priority) opts.priority = priority;

  const entry = { url, songId, kind, controller, promise: null };
  const promise = fetch(url, opts)
    .then(async (res) => {
      if (allow404 && res.status === 404) return null;
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return as === 'json' ? res.json() : res.text();
    })
    .finally(() => {
      if (inFlightFetches.get(url)?.controller === controller) {
        inFlightFetches.delete(url);
      }
    });

  entry.promise = promise;
  inFlightFetches.set(url, entry);
  return promise;
}

function setSyllableTimingCache(songId, rawData) {
  if (syllableTimingCache.has(songId)) syllableTimingCache.delete(songId);
  syllableTimingCache.set(songId, rawData);
  if (syllableTimingCache.size > MAX_SYLLABLE_CACHE_ENTRIES) {
    syllableTimingCache.delete(syllableTimingCache.keys().next().value);
  }
}

function getCachedSyllableTiming(songId, segments, videoId) {
  if (!syllableTimingCache.has(songId)) return { hit: false, timing: null };
  const rawData = syllableTimingCache.get(songId);
  setSyllableTimingCache(songId, rawData);
  if (!rawData) return { hit: true, timing: null };
  try {
    return { hit: true, timing: validateSyllableTiming(rawData, segments, songId, videoId) };
  } catch (_) {
    return { hit: true, timing: null };
  }
}

function fetchSyllableTimingData(songId, { kind = 'active', priority } = {}) {
  if (syllableTimingCache.has(songId)) {
    const rawData = syllableTimingCache.get(songId);
    setSyllableTimingCache(songId, rawData);
    return Promise.resolve(rawData);
  }
  return fetchResource(`songs-syllables/${songId}.json`, {
    songId,
    as: 'json',
    allow404: true,
    kind,
    priority,
  }).then((data) => {
    setSyllableTimingCache(songId, data);
    return data;
  });
}

function fetchSongText(songId, { kind = 'active', priority } = {}) {
  return fetchResource(`songs/${songId}.md`, { songId, as: 'text', kind, priority });
}

// ============================================================
// Initialization: Initial Song first; Search Index deferred
//
// Startup only needs the catalog (js/songs-catalog.js, already in memory) and
// the one song being opened. Everything else loads off the critical path:
//   - lyric search index: one bundle (data/songs-index.json) instead of one
//     request per song, parsed in short slices so playback stays responsive
//   - corpus vocabulary: derived directly from searchIndex (words.json fallback)
// ============================================================
const INDEX_SLICE_BG_MS = 12;
const INDEX_SLICE_URGENT_MS = 40;
const INDEX_FALLBACK_CONCURRENCY = 6;

function indexSongText(meta, text, { fromSource = false } = {}) {
  const parsed = parseSongMd(text);
  const title = parsed.front.title || meta.title;
  const artist = parsed.front.artist || meta.artist;
  const coverArtists = window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front.coverArtists);
  const entry = {
    ...parsed,
    rawText: text,
    fromSource,
    coverArtists,
    titleNorm: normalize(title),
    artistNorm: normalize([artist, ...coverArtists].join(' ')),
    tagsNorm: coverArtists.length ? 'cover' : '',
    pojNorm: normalize(parsed.pojText),
    pojLoose: normalizeLoose(parsed.pojText),
  };
  searchIndex[meta.id] = entry;
  return entry;
}

function indexSongUnavailable(meta) {
  searchIndex[meta.id] = {
    front: {},
    segments: [],
    fetchFailed: true,
    pojText: '',
    tokens: [],
    normTokens: [],
    hasTimedLyrics: false,
    titleNorm: normalize(meta.title),
    artistNorm: normalize(meta.artist),
    tagsNorm: '',
    pojNorm: '',
    pojLoose: '',
  };
}

// Matches scripts/build_words.py STRIP (ASCII punctuation + fullwidth quotes/brackets/dashes)
const CORPUS_STRIP_SET = new Set([...'!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~“”‘’「」『』（）—–…~']);

function stripCorpusToken(part) {
  let start = 0;
  let end = part.length;
  while (start < end && CORPUS_STRIP_SET.has(part[start])) start++;
  while (end > start && CORPUS_STRIP_SET.has(part[end - 1])) end--;
  return part.slice(start, end);
}

function rebuildCorpusWordsFromIndex() {
  const nextMap = new Map();
  let indexedCount = 0;
  for (const meta of SONGS) {
    const entry = searchIndex[meta.id];
    if (!entry || entry.fetchFailed) continue;
    indexedCount++;
    const seen = new Set();
    for (const seg of entry.segments) {
      if (!seg.poj) continue;
      for (const part of seg.poj.split(/\s+/)) {
        const tok = stripCorpusToken(part);
        if (!tok || /^[\d:\[\]]+$/.test(tok)) continue;
        const key = tok.toLowerCase().normalize('NFC');
        let rec = nextMap.get(key);
        if (!rec) {
          rec = { word: key, count: 0, songCount: 0 };
          nextMap.set(key, rec);
        }
        rec.count++;
        if (!seen.has(key)) {
          seen.add(key);
          rec.songCount++;
        }
      }
    }
  }
  corpusWords = nextMap;
  corpusLoaded = SONGS.length > 0 && indexedCount === SONGS.length;
}

async function buildSearchIndex({ urgent = false } = {}) {
  try {
    let bundle = {};
    try {
      const res = await fetch('data/songs-index.json', {
        cache: FETCH_CACHE_MODE,
        priority: (urgent || searchIndexUrgent) ? 'high' : 'low',
      });
      if (res.ok) bundle = (await res.json()).songs || {};
    } catch (_) {}

    const missing = [];
    let sliceStart = performance.now();
    for (const meta of SONGS) {
      // A song fetched directly by loadSong() is newer than the bundle copy.
      if (searchIndex[meta.id]?.fromSource) continue;
      if (typeof bundle[meta.id] !== 'string') {
        missing.push(meta);
        continue;
      }
      indexSongText(meta, bundle[meta.id]);
      const budget = searchIndexUrgent ? INDEX_SLICE_URGENT_MS : INDEX_SLICE_BG_MS;
      if (performance.now() - sliceStart >= budget) {
        await yieldToMain();
        sliceStart = performance.now();
      }
    }

    // Songs added after the bundle was built (or no bundle at all): fetch them one by one.
    let next = 0;
    const worker = async () => {
      while (next < missing.length) {
        const meta = missing[next++];
        try {
          let text;
          for (let attempt = 0; attempt < 2; attempt++) {
            try {
              text = await fetchSongText(meta.id, {
                kind: 'background',
                priority: searchIndexUrgent ? 'high' : 'low',
              });
              break;
            } catch (err) {
              if (err?.name !== 'AbortError' || attempt === 1) throw err;
            }
          }
          if (!searchIndex[meta.id]?.fromSource) indexSongText(meta, text, { fromSource: true });
        } catch (_) {
          if (!searchIndex[meta.id]) indexSongUnavailable(meta);
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(INDEX_FALLBACK_CONCURRENCY, missing.length) }, worker));
  } finally {
    rebuildCorpusWordsFromIndex();
    searchIndexReady = true;
  }
}

function ensureSearchIndex({ urgent = false } = {}) {
  if (urgent) searchIndexUrgent = true;
  if (!searchIndexRequest) searchIndexRequest = buildSearchIndex({ urgent });
  return searchIndexRequest;
}

function queueCatalogRefreshOnIndexReady({ urgent = false } = {}) {
  if (searchIndexReady) return;
  const req = ensureSearchIndex({ urgent });
  if (searchRefreshQueued) return;
  searchRefreshQueued = true;
  req.then(() => {
    searchRefreshQueued = false;
    refreshCatalog();
  });
}

async function loadCorpusVocabulary() {
  try {
    const data = await fetchResource('data/words.json', { as: 'json', kind: 'background', priority: 'low' });
    (data.words || []).forEach((w) => {
      corpusWords.set(w.word.toLowerCase().normalize('NFC'), w);
    });
    corpusLoaded = true;
  } catch (_) {
    corpusRequest = null;
  }
}

async function ensureCorpusVocabulary() {
  if (corpusLoaded) return;
  await ensureSearchIndex({ urgent: true });
  if (corpusLoaded) return;
  if (!corpusRequest) corpusRequest = loadCorpusVocabulary();
  await corpusRequest;
}

// Re-run the active search against a newly available index without moving the list.
function refreshCatalog() {
  const scrollTop = $songList.scrollTop;
  const activeEl = document.activeElement;
  const focusedSongId = (activeEl && $songList.contains(activeEl))
    ? activeEl.closest?.('.song-btn')?.dataset.songId
    : null;
  renderCatalog(searchSongs(activeQuery, activeTag));
  $songList.scrollTop = scrollTop;
  if (focusedSongId) {
    for (const btn of $songList.querySelectorAll('.song-btn')) {
      if (btn.dataset.songId === focusedSongId) {
        btn.focus({ preventScroll: true });
        break;
      }
    }
  }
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
  if (initialTag === 'cover' || artistFromTag(initialTag)) {
    activeTag = initialTag;
  }

  // Catalog titles come from songs-catalog.js, so the list is usable at once.
  renderCatalog(searchSongs(activeQuery, activeTag));

  // Pick initial song: explicit ?song=, title fast-path, search/tag match, or song #1.
  // Only a non-title search or tag link without ?song= waits for the lyric index;
  // otherwise the initial song + YouTube API load immediately with zero bundle contention.
  let targetSongId = SONGS[0].id;
  let waitedForIndex = false;
  if (initialSong && SONGS.some((s) => s.id === initialSong)) {
    targetSongId = initialSong;
  } else if (activeQuery.trim() || activeTag) {
    const prelim = !activeTag ? searchSongs(activeQuery, '') : [];
    if (prelim[0]?.score === SCORE_TITLE_MATCH) {
      targetSongId = prelim[0].song.id;
    } else {
      await ensureSearchIndex({ urgent: true });
      waitedForIndex = true;
      refreshCatalog();
      const results = searchSongs(activeQuery, activeTag);
      if (results.length > 0) targetSongId = results[0].song.id;
    }
  }

  await loadSong(targetSongId, { autoplay: true });

  // On mobile, collapse the catalog once a song is auto-loaded so player & lyrics are front-and-center
  if (isMobileLayout()) {
    setMobileCatalogOpen(false);
  }

  if (!waitedForIndex) {
    queueCatalogRefreshOnIndexReady({ urgent: Boolean(activeQuery.trim() || activeTag) });
  }

  // If arriving from Word Wall with ?q=<word>, open the word inspector if it's a corpus word
  if (initialQ) {
    await ensureCorpusVocabulary();
    if (activeQuery === initialQ && lookupCorpusWord(initialQ)) {
      openWordInspector(initialQ);
    }
  }
}

if (window.PehoejiI18n) {
  window.PehoejiI18n.onChange(() => {
    renderCatalog(searchSongs(activeQuery, activeTag));
    updatePlayPauseText();
    syncToolbarHints();
    if ($focusModeLabel) {
    const focusKey = focusMode ? 'exitFit' : 'bestFit';
    if (window.PehoejiI18n) window.PehoejiI18n.bind($focusModeLabel, focusKey);
    else $focusModeLabel.textContent = tr(focusKey);
  }
    if (currentSong) {
      renderCurrentSongMeta();
      updateSongDocumentMeta();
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
