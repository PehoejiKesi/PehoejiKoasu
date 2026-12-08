/* ============================================================
   Pehoeji Koasu (Pe̍h-ōe-jī Koa-sû) — app.js
   YouTube IFrame Player + synced POJ/Hanji lyrics + ranked
   full-text search (POJ, ASCII, KPL-tolerant, Hanji) +
   tag filters + corpus word inspector
   ============================================================ */

const SONGS = window.PEHOEJI_SONGS || [];
const PLAYBACK_MODE_KEY = 'poj-playback-mode';

const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);
const trTag = (tag) => (window.PehoejiI18n ? window.PehoejiI18n.formatTag(tag) : tag);
const artistTagPrefix = 'artist:';

let lastInspectedWord = null;
let lastPlayerError = null;

// State
let player = null;
let localDraftVideo = null;
let playerReady = false;
let ytApiReady = false;
let pendingVideo = null; // { id, autoplay }
let currentSong = null;
let pendingSongLoad = null;
let playingVideoId = null;
let playbackMode = getStoredPlaybackMode();
let shuffleQueue = [];
let pollTimer = null;
let lastShownIndex = -1;
let activeQuery = '';
let activeTag = '';
let searchIndex = {}; // song ID -> parsed song document
let corpusWords = new Map(); // lowercased word -> { word, count, songCount, norm }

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
const $nowLyricTime = document.getElementById('nowLyricTime');
const $timingSourceBadge = document.getElementById('timingSourceBadge');
const $nowLyricKaraokeWrap = document.getElementById('nowLyricKaraokeWrap');
const $karaokeDot = document.getElementById('karaokeDot');
const $nowLyricCurrent = document.getElementById('nowLyricCurrent');
const $nowLyricNextBox = document.getElementById('nowLyricNextBox');
const $nowLyricNext = document.getElementById('nowLyricNext');

const previewOptions = new URLSearchParams(location.search);
const previewDraftTiming = previewOptions.get('timing') === 'draft';
const previewLocalMedia = previewDraftTiming && previewOptions.get('media') === 'local'
  && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
let karaokeState = null;
let karaokeRaf = null;

const $btnShuffleSongs = document.getElementById('btnShuffleSongs');
const $btnRepeatSong = document.getElementById('btnRepeatSong');
const $linkAddEditSong = document.getElementById('linkAddEditSong');
const $mediaWrap = document.getElementById('mediaWrap');

const $playerFallback = document.getElementById('playerFallback');
const $playerFallbackMsg = document.getElementById('playerFallbackMsg');
const $playerFallbackLink = document.getElementById('playerFallbackLink');

const $wordInspector = document.getElementById('wordInspector');
const $inspectorWord = document.getElementById('inspectorWord');
const $inspectorStats = document.getElementById('inspectorStats');
const $btnFilterByWord = document.getElementById('btnFilterByWord');
const $linkWordWall = document.getElementById('linkWordWall');
const $btnCloseInspector = document.getElementById('btnCloseInspector');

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

function splitOriginalArtists(credit) {
  return credit.split(/、|\s+[&+]\s+/).map((name) => name.trim()).filter(Boolean);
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
  if (currentSong) url.searchParams.set('song', currentSong.id);
  else url.searchParams.delete('song');

  if (activeQuery.trim()) url.searchParams.set('q', activeQuery.trim());
  else url.searchParams.delete('q');

  if (activeTag) url.searchParams.set('tag', activeTag);
  else url.searchParams.delete('tag');

  window.history.replaceState(null, '', url.toString());
}

// ============================================================
// Render Catalog
// ============================================================
function formatSongTitle(title) {
  return title.trim().replace(/^《(.+)》$/u, '$1');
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

    btn.addEventListener('click', () => {
      loadSong(song.id, { autoplay: true });
      collapseMobileCatalog();
    });

    li.appendChild(btn);
    $songList.appendChild(li);
  });
}

function applyFilters(announceUpdate = false) {
  const results = searchSongs(activeQuery, activeTag);
  renderCatalog(results);
  for (const button of $songMeta.querySelectorAll('.meta-tag')) {
    button.setAttribute('aria-pressed', String(button.dataset.tag === activeTag));
  }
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

function validateSyllableTiming(data, segments, songId, videoId) {
  if (data?.mode !== 'syllable' || (data.songId ?? data.slug) !== songId || data.videoId !== videoId
    || !Array.isArray(data.lines) || data.lines.length !== segments.length
    || (data.status !== 'reviewed' && !(previewDraftTiming && data.status === 'draft'))) return null;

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
      end = unit.end;
      return { ...unit, offset: tokens[i].index, text: token };
    });
    if (syllables.includes(null)) return null;
    previousEnd = end;
    return { start: syllables[0].start, end, syllables };
  });
  if (data.status === 'reviewed' && timing.includes(null)) return null;
  return timing.some(Boolean) ? timing : null;
}

function hasSyllableTiming() {
  return Boolean(currentSong?.syllableTiming);
}

function isKaraokeEnabled() {
  return hasSyllableTiming() && (window.PehoejiPrefs?.getTimecodeMode() ?? 'syllable') === 'syllable';
}

function updateSourceBadge() {
  const hasTiming = hasSyllableTiming();
  const effective = isKaraokeEnabled() ? 'syllable' : 'sentence';

  document.querySelectorAll('[data-timecode-mode-choice]').forEach((btn) => {
    const choice = btn.dataset.timecodeModeChoice;
    btn.setAttribute('aria-pressed', String(choice === effective));
    if (choice === 'syllable') {
      btn.disabled = !hasTiming;
      btn.classList.toggle('is-unavailable', !hasTiming);
      btn.title = hasTiming ? '' : tr('tcSyllableUnavailableTitle');
    } else {
      btn.disabled = false;
      btn.classList.remove('is-unavailable');
    }
  });

  if ($nowLyricKaraokeWrap) {
    $nowLyricKaraokeWrap.classList.toggle('is-intro-mode', effective !== 'syllable' || !karaokeState);
  }
  if (effective !== 'syllable') {
    hideKaraokeDot();
  }

  if (!$timingSourceBadge) return;
  if (!currentSong || !currentSong.segments.length) {
    $timingSourceBadge.hidden = true;
    return;
  }
  if (effective === 'syllable' && karaokeState) {
    $timingSourceBadge.textContent = tr(currentSong.timingStatus === 'draft' ? 'tcSyllableDraft' : 'tcSourceSyllable');
    $timingSourceBadge.hidden = false;
  } else {
    $timingSourceBadge.hidden = true;
  }
}

function hideKaraokeDot() {
  if ($karaokeDot) $karaokeDot.hidden = true;
}

function buildKaraokeSyllables(seg, index) {
  $nowLyricCurrent.replaceChildren();
  const line = isKaraokeEnabled() ? currentSong.syllableTiming[index] : null;
  const syllables = [];
  const punctuation = [];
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
        const el = document.createElement('span');
        el.className = 'karaoke-punctuation';
        el.textContent = part;
        parent.appendChild(el);
        // Use the preceding syllable, or the first syllable for leading punctuation.
        const end = line.syllables[Math.max(0, unitIndex - 1)].end;
        punctuation.push({ el, end });
      } else {
        parent.appendChild(createHighlightedFragment(part, activeQuery));
      }
    }
  }

  for (const match of seg.poj.matchAll(/\s+|\S+/g)) {
    const [text] = match;
    const hyphenated = text.includes('-');
    const parent = hyphenated ? document.createElement('span') : $nowLyricCurrent;
    const end = match.index + text.length;
    let offset = match.index;

    while (line && line.syllables[unitIndex]?.offset < end) {
      const unit = line.syllables[unitIndex];
      appendUntimedText(parent, seg.poj.slice(offset, unit.offset));
      unitIndex += 1;
      const el = document.createElement('span');
      el.className = 'karaoke-syllable';
      el.appendChild(createHighlightedFragment(unit.text, activeQuery));
      parent.appendChild(el);
      syllables.push({ ...unit, el });
      offset = unit.offset + unit.text.length;
    }

    appendUntimedText(parent, seg.poj.slice(offset, end));
    if (hyphenated) {
      parent.className = 'now-lyric-hyphenated';
      $nowLyricCurrent.appendChild(parent);
    }
  }

  karaokeState = line ? { syllables, punctuation } : null;
  updateSourceBadge();
}

function renderKaraokeAtTime(nowSec, isPlaying) {
  if (!karaokeState || !isKaraokeEnabled()) {
    hideKaraokeDot();
    return;
  }

  const { syllables, punctuation } = karaokeState;
  const index = syllables.findIndex((unit) => unit.start <= nowSec && nowSec < unit.end);
  syllables.forEach((unit, i) => {
    unit.el.classList.toggle('is-singing', i === index);
    unit.el.classList.toggle('is-sung', unit.end <= nowSec);
  });
  punctuation.forEach(({ el, end }) => el.classList.toggle('is-sung', end <= nowSec));
  if (index < 0) {
    hideKaraokeDot();
    return;
  }

  if (!$karaokeDot || !$nowLyricKaraokeWrap) return;
  const wrapRect = $nowLyricKaraokeWrap.getBoundingClientRect();
  if (!wrapRect.width) {
    hideKaraokeDot();
    return;
  }

  const unit = syllables[index];
  const curRect = unit.el.getBoundingClientRect();
  const nextUnit = syllables[index + 1];
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const isCompact = window.innerWidth < 860;
  const dotOffset = isCompact ? 10 : 12;
  const arcHeight = isCompact ? 9 : 12;
  let x = curRect.left - wrapRect.left + curRect.width / 2;
  let y = curRect.top - wrapRect.top - dotOffset;

  if (isPlaying && !reducedMotion) {
    const progress = (nowSec - unit.start) / (unit.end - unit.start);
    const nextRect = nextUnit?.el.getBoundingClientRect();
    const sameRow = nextRect?.top === curRect.top;
    if (sameRow && nextUnit.start === unit.end) {
      const nextX = nextRect.left - wrapRect.left + nextRect.width / 2;
      x += (nextX - x) * progress;
    }
    y -= Math.sin(Math.PI * progress) * arcHeight * (sameRow ? 1 : 0.65);
  }

  $karaokeDot.hidden = false;
  $karaokeDot.classList.toggle('is-resting', !isPlaying);
  $karaokeDot.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
}

function stopKaraokeLoop() {
  if (karaokeRaf !== null) {
    cancelAnimationFrame(karaokeRaf);
    karaokeRaf = null;
  }
}

function syncLyricAtTime(now, playing) {
  if (!currentSong) return;
  setActive(findActive(now), { scroll: playing });
  if (isKaraokeEnabled()) {
    renderKaraokeAtTime(now, playing);
  }
}

function startKaraokeLoop() {
  stopKaraokeLoop();
  if (!isKaraokeEnabled()) return;
  const tick = () => {
    karaokeRaf = null;
    if (!player || !playerReady || !isKaraokeEnabled()) return;
    try {
      const now = player.getCurrentTime();
      const playing = player.getPlayerState() === 1;
      if (Number.isFinite(now)) syncLyricAtTime(now, playing);
      if (playing) karaokeRaf = requestAnimationFrame(tick);
    } catch (_) {}
  };
  karaokeRaf = requestAnimationFrame(tick);
}

function updateNowLyricStage(index) {
  if (!$nowLyricCurrent) return;
  const next = currentSong?.segments[index + 1];
  if ($nowLyricNextBox) {
    if (next && $nowLyricNext.textContent !== next.poj) $nowLyricNext.textContent = next.poj;
    $nowLyricNextBox.hidden = !next;
  }

  if (!currentSong || !currentSong.segments.length) {
    karaokeState = null;
    updateSourceBadge();
    hideKaraokeDot();
    if ($nowLyricKaraokeWrap) $nowLyricKaraokeWrap.classList.add('is-intro-mode');
    $nowLyricTime.textContent = '0:00';
    $nowLyricCurrent.textContent = tr('selectSongPrompt');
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
    $nowLyricTime.textContent = formatDuration(first.start);
    $nowLyricCurrent.textContent = tr('introText', { start: formatDuration(first.start) });
    $nowLyricCurrent.classList.add('is-intro');
    return;
  }

  const seg = segs[index];
  const start = isKaraokeEnabled() ? currentSong.syllableTiming[index]?.start ?? seg.start : seg.start;
  $nowLyricTime.textContent = formatDuration(start);
  $nowLyricCurrent.classList.remove('is-intro');
  buildKaraokeSyllables(seg, index);
  if (!karaokeState) hideKaraokeDot();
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
  const { artist, coverArtists } = currentSong;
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
  const duration = formatDuration(currentSong.duration);
  const lineCount = tr('linesBadge', { count: currentSong.segments.length });
  details.textContent = `${duration} · ${lineCount}`;
  $songMeta.replaceChildren(...tags, details);
}

async function loadSong(songId, { autoplay = false } = {}) {
  const meta = SONGS.find((s) => s.id === songId);
  if (!meta) return;
  const request = {};
  pendingSongLoad = request;

  lastShownIndex = -1;
  $wordInspector.hidden = true;
  lastInspectedWord = null;
  clearPlayerFallback();

  $lyrics.innerHTML = `<li class="lyrics-placeholder">${tr('loadingLyrics')}</li>`;
  $lyricsScroll.scrollTop = 0;

  try {
    let parsed;
    if (searchIndex[songId] && !searchIndex[songId].fetchFailed && searchIndex[songId].segments.length > 0) {
      parsed = searchIndex[songId];
    } else {
      const res = await fetch(`songs/${songId}.md`, { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      parsed = parseSongMd(text);
    }

    const title = formatSongTitle(parsed.front?.title || meta.title);
    const artist = parsed.front?.artist || meta.artist;
    const coverArtists = parsed.coverArtists || window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front?.coverArtists);
    const videoId = parsed.front?.videoId || meta.videoId;
    const duration = Number(parsed.front?.duration) || meta.duration;

    const liveSegs = parsed.segments.map((s) => ({ ...s }));

    let syllableTiming = null;
    let timingStatus = null;
    if (meta.syllableTiming || (previewDraftTiming && meta.syllableDraft)) {
      try {
        const timingResponse = await fetch(`songs-syllables/${songId}.json`, { cache: 'no-cache' });
        if (timingResponse.ok) {
          const data = await timingResponse.json();
          syllableTiming = validateSyllableTiming(data, liveSegs, songId, videoId);
          timingStatus = data.status;
        }
      } catch (_) {}
    }

    if (pendingSongLoad !== request) return;
    lastShownIndex = -1;
    currentSong = {
      id: songId,
      videoId,
      title,
      artist,
      coverArtists,
      duration,
      segments: liveSegs,
      syllableTiming,
      timingStatus,
      localDraftMedia: previewLocalMedia && Boolean(meta.syllableDraft),
      hasTimedLyrics: parsed.hasTimedLyrics,
    };

    $songTitle.textContent = title;
    $mobileCurrentSong.textContent = title;
    if ($linkAddEditSong) {
      $linkAddEditSong.href = `editor.html?song=${encodeURIComponent(songId)}`;
    }
    renderCurrentSongMeta();

    renderLyrics(currentSong.segments);
    updateNowLyricStage(liveSegs.length && liveSegs[0].start === 0 ? 0 : -1);

    // Update active state in catalog without resetting active search/tag filter
    let activeCatalogBtn = null;
    $songList.querySelectorAll('.song-btn').forEach((btn) => {
      if (btn.dataset.songId === songId) {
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
  if (isKaraokeEnabled()) {
    const timing = currentSong.syllableTiming;
    for (let i = segs.length - 1; i >= 0; i--) {
      if (now >= (timing[i]?.start ?? segs[i].start)) return i;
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

  if (shouldScroll && index >= 0 && rows[index] && document.activeElement !== $linkAddEditSong) {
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
      player.seekTo(start, true);
      if (playAfterSeek && player.getPlayerState() !== 1) {
        player.playVideo();
      }
    } catch (_) {}
  }
}

function startPoll() {
  stopPoll();
  pollTimer = window.setInterval(() => {
    if (!player || !playerReady || !currentSong) return;
    try {
      const now = player.getCurrentTime();
      if (Number.isFinite(now)) {
        const isPlaying = player.getPlayerState && player.getPlayerState() === 1;
        if (!isPlaying || !isKaraokeEnabled()) syncLyricAtTime(now, isPlaying);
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

function clearMediaPlayer() {
  stopPoll();
  stopKaraokeLoop();
  const previousPlayer = player;
  player = null;
  playerReady = false;
  localDraftVideo = null;
  previousPlayer?.destroy();
  const mount = document.createElement('div');
  mount.id = 'player';
  $mediaWrap.replaceChildren(mount);
}

function loadLocalDraftVideo(videoId, autoplay) {
  if (localDraftVideo && player.getVideoData().video_id === videoId) {
    player.seekTo(0);
    if (autoplay) player.playVideo();
    else player.pauseVideo();
    return;
  }

  clearMediaPlayer();
  pendingVideo = null;
  const video = document.createElement('video');
  video.id = 'player';
  video.width = 640;
  video.height = 360;
  video.preload = 'metadata';
  video.playsInline = true;
  video.controls = true;
  video.setAttribute('aria-label', currentSong.title);
  localDraftVideo = video;

  let state = 5;
  const adapter = {
    getCurrentTime: () => video.currentTime,
    getPlayerState: () => state,
    getVideoData: () => ({ video_id: videoId }),
    seekTo: (time) => { video.currentTime = time; },
    playVideo: () => video.play().catch(() => announce(tr('annAutoplayBlocked'))),
    pauseVideo: () => video.pause(),
    destroy: () => {
      video.pause();
      video.removeAttribute('src');
      video.load();
    },
  };

  for (const [event, nextState] of [['playing', 1], ['pause', 2], ['waiting', 3], ['ended', 0]]) {
    video.addEventListener(event, () => {
      if (player !== adapter || (event === 'pause' && video.ended)) return;
      state = nextState;
      onPlayerStateChange({ target: adapter, data: state });
    });
  }
  video.addEventListener('loadedmetadata', () => {
    if (player !== adapter) return;
    onPlayerReady({ target: adapter });
    if (autoplay) adapter.playVideo();
  }, { once: true });
  video.addEventListener('seeked', () => {
    if (player === adapter && video.paused) refreshKaraokeStatic();
  });
  video.addEventListener('error', () => {
    if (player === adapter) showPlayerFallback(videoId, 5);
  });

  player = adapter;
  $mediaWrap.replaceChildren(video);
  video.src = `draft-media/${encodeURIComponent(videoId)}.mp4`;
}

function requestYouTubeApi() {
  if (document.getElementById('youtube-iframe-api')) return;
  const script = document.createElement('script');
  script.id = 'youtube-iframe-api';
  script.src = 'https://www.youtube.com/iframe_api';
  script.async = true;
  document.head.appendChild(script);
}

function loadVideo(videoId, autoplay) {
  if (!videoId) return;
  playingVideoId = null;
  if (currentSong?.localDraftMedia) {
    loadLocalDraftVideo(videoId, autoplay);
    return;
  }
  if (localDraftVideo) clearMediaPlayer();
  if (player && playerReady) {
    try {
      if (autoplay) player.loadVideoById(videoId);
      else player.cueVideoById(videoId);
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
    controls: 1,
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
      onAutoplayBlocked: (e) => {
        if (e.target !== player) return;
        announce(tr('annAutoplayBlocked'));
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
  startPoll();
}

function onPlayerStateChange(e) {
  if (e.target !== player) return;
  if (e.data === 1) {
    playingVideoId = e.target.getVideoData?.()?.video_id || currentSong?.videoId;
    clearPlayerFallback();
    startPoll();
    startKaraokeLoop();
  } else {
    stopKaraokeLoop();
    if (e.data === 0 && currentSong && currentSong.segments.length) {
      setActive(currentSong.segments.length - 1);
      renderKaraokeAtTime(Infinity, false);
    } else if (player && playerReady) {
      try {
        syncLyricAtTime(player.getCurrentTime() || 0, false);
      } catch (_) {}
    }
    if (e.data === 0) finishSong(e.target.getVideoData?.()?.video_id);
  }
}

function finishSong(endedVideoId) {
  if (pendingSongLoad || !currentSong || playingVideoId !== currentSong.videoId) return;
  if (endedVideoId && endedVideoId !== currentSong.videoId) return;
  playingVideoId = null;

  if (playbackMode === 'repeat') {
    setActive(-1, { scroll: false });
    loadVideo(currentSong.videoId, true);
  } else if (playbackMode === 'shuffle' && SONGS.length > 1) {
    const currentId = currentSong.id;
    shuffleQueue = shuffleQueue.filter((file) => file !== currentId);
    if (!shuffleQueue.length) {
      shuffleQueue = SONGS.map((song) => song.id).filter((file) => file !== currentId);
    }
    const index = Math.floor(Math.random() * shuffleQueue.length);
    const [nextFile] = shuffleQueue.splice(index, 1);
    loadSong(nextFile, { autoplay: true });
  }
}

window.onYouTubeIframeAPIReady = function onYouTubeIframeAPIReady() {
  ytApiReady = true;
  const target = pendingVideo || (currentSong ? { id: currentSong.videoId, autoplay: false } : null);
  if (target && !player) {
    initPlayer(target.id, target.autoplay);
  }
};

// ============================================================
// Playback Preferences, Keyboard Shortcuts & Word Lookup
// ============================================================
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

// Keep bouncing karaoke dot aligned on resize, focus mode toggle, or pref change
function refreshKaraokeStatic() {
  if (player && playerReady) {
    try {
      const now = player.getCurrentTime();
      if (Number.isFinite(now)) syncLyricAtTime(now, player.getPlayerState() === 1);
    } catch (_) {}
  }
}

window.addEventListener('resize', () => requestAnimationFrame(refreshKaraokeStatic));
window.addEventListener('poj:timecode-mode', () => {
  stopKaraokeLoop();
  updateNowLyricStage(lastShownIndex);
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

  if (e.key === '/') {
    e.preventDefault();
    $songSearch.focus();
    $songSearch.select();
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
      loadSong(results[0].song.id, { autoplay: false });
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
      const res = await fetch(`songs/${s.id}.md`, { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      const parsed = parseSongMd(text);
      const title = parsed.front.title || s.title;
      const artist = parsed.front.artist || s.artist;
      const coverArtists = window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front.coverArtists);
      searchIndex[s.id] = {
        ...parsed,
        coverArtists,
        titleNorm: normalize(title),
        artistNorm: normalize([artist, ...coverArtists].join(' ')),
        tagsNorm: coverArtists.length ? 'cover' : '',
        pojNorm: normalize(parsed.pojText),
        pojLoose: normalizeLoose(parsed.pojText),
      };
    } catch (_) {
      searchIndex[s.id] = {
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
  if (initialTag === 'cover' || artistFromTag(initialTag)) {
    activeTag = initialTag;
  }

  // Render initial catalog immediately while markdown files index in parallel
  renderCatalog(SONGS.map((song, i) => ({ song, score: SONGS.length - i, matchLine: null })));

  await Promise.all([buildSearchIndex(), loadCorpusVocabulary()]);

  const results = applyFilters(false);

  // Pick initial song: explicit ?song=, or top matching search result, or featured song #1
  let targetSongId = null;
  if (initialSong && SONGS.some((s) => s.id === initialSong)) {
    targetSongId = initialSong;
  } else if (results.length > 0) {
    targetSongId = results[0].song.id;
  } else {
    targetSongId = SONGS[0].id;
  }

  await loadSong(targetSongId, { autoplay: false });

  // If arriving from Word Wall with ?q=<word>, open the word inspector if it's a corpus word
  if (initialQ && corpusWords.has(initialQ.toLowerCase().normalize('NFC'))) {
    openWordInspector(initialQ);
  }

  // On mobile, collapse the catalog once a song is auto-loaded so player & lyrics are front-and-center
  if (isMobileLayout()) {
    setMobileCatalogOpen(false);
  }
}

if (window.PehoejiI18n) {
  window.PehoejiI18n.onChange(() => {
    renderCatalog(searchSongs(activeQuery, activeTag));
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
