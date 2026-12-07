/* ============================================================
   Pehoeji Koasu — app.js
   YouTube IFrame Player + time-coded POJ lyric display
   + song tags + full-text fuzzy search + word tokens
   ============================================================ */

const SONGS = [
  { id: 'Jb3z-jMUdBk',  file: 'wu-zi-de-qing-pi',          title: '《無字的情批》',          artist: '黃乙玲 (COVER)',          tags: ['cover','original:黃乙玲','female','1980s','love'] },
  { id: 'Yab1kdVR8KE',  file: 'waves-wandering',          title: '《浪流連》',          artist: '茄子蛋 (COVER)',      tags: ['cover','group','1990s','folk'] },
  { id: 'DeDYZk992Lg',  file: 'song-of-life',              title: '《人生的歌》',          artist: '黃乙玲 ft. Bruce (COVER)',  tags: ['cover','original:黃乙玲','duet','1980s','life'] },
  { id: 'pFcTW7j1K0E',  file: 'rift',                      title: '《必巡》',              artist: '曾瑋中 (COVER)',             tags: ['cover','original:曾瑋中','female','1990s'] },
  { id: 'y1yEIgpq7GY',  file: 'sound-of-rainfall',         title: '《落雨聲》',            artist: '江蕙 (COVER)',                tags: ['cover','original:江蕙','female','1980s','taiwanese-ballad'] },
  { id: 'hsqdQa_fUzY',  file: 'ruthless',                  title: '《心狠手辣》',          artist: '江蕙 (COVER)',                tags: ['cover','original:江蕙','female','difficult-song'] },
  { id: 'z4HoPNWrmRY',  file: 'please-take-care',          title: '《請你保重》',          artist: '施文彬 + 秀蘭瑪雅 (COVER)',   tags: ['cover','duet','1990s'] },
  { id: 'lWpzoG_r9Xc',  file: 'no-reason-to-love',         title: '《愛你無條件》',        artist: '黃乙玲 (COVER)',              tags: ['cover','original:黃乙玲','female','love'] },
  { id: 'PaAQlKhJbH4',  file: 'express-love-letter',       title: '《愛情的限時批》',      artist: '伍佰 & 萬芳 (COVER)',         tags: ['cover','duet','rock','1990s'] },
  { id: 'FgsSsyIETTk',  file: 'grandmas-words',            title: '《阿嬤的話》',          artist: '蕭煌奇 (COVER)',              tags: ['cover','original:蕭煌奇','male','family'] },
  { id: 'YnpsrgZS4FQ',  file: 'dream-love-words',          title: '《夢中的情話》',        artist: '江蕙、阿杜 ft. Bruce (COVER)', tags: ['cover','duet','1990s'] },
  { id: 'N0_1iFy91bc',  file: 'you-chou',                  title: '《憂愁》',              artist: '小安 ft. Morris + 黃丞 (COVER)', tags: ['cover','male','1990s'] },
  { id: 'wCRJwwxFNNY',  file: 'love-hurts',                title: '《愛到才知痛》',        artist: '黃乙玲 (COVER)',              tags: ['cover','original:黃乙玲','female','heartbreak'] },
  { id: 'wv3010ZfMxI',  file: 'nothing-can-stop',          title: '《愛到無命不知驚》',    artist: '王識賢 (COVER)',              tags: ['cover','original:王識賢','male','1990s'] },
  { id: 'oGjSgb1c5fs',  file: 'chia-moe-nan-a',            title: '《查某囡仔》',          artist: '李千那 ft. Kris (COVER)',     tags: ['cover','female','jazz','1990s'] },
  { id: 'wQbA60qD7rA',  file: 'wu-mian',                   title: '《無眠》',              artist: '蘇打綠 (COVER)',              tags: ['cover','group','2000s','indie','mandarin-covered-in-poj'] },
  { id: '0vEbSYjqYmw',  file: 'rootless-sunflower',        title: '《無根的日頭花》',      artist: 'ninthchords (COVER)',         tags: ['cover','band','award-winning'] },
  { id: 'fSjAyvVu4A4',  file: 'ke-au',                     title: '《家後》',              artist: '江蕙 ft. 九粒 (COVER)',       tags: ['cover','original:江蕙','female','1990s'] },
  { id: 'gn270DyRon4',  file: 'come-back-to-me',           title: '《傷心酒店》',          artist: '江蕙 & 施文彬 (COVER)',       tags: ['cover','duet','1990s'] },
  { id: 'XaGs8W6MNpM',  file: 'little-umbrella',           title: '《一支小雨傘》',        artist: '阿卡貝拉 (COVER)',            tags: ['cover','acapella','group','1990s'] },
  { id: 'bguNfb1Owq4',  file: 'tearful-cha-cha',           title: '《含淚跳恰恰》',        artist: 'Jeannie Hsieh (COVER)',       tags: ['cover','original:謝金燕','female','dance','1990s'] },
];

let player = null;
let currentSong = null;
let segments = [];
let playerReady = false;
let pollTimer = null;
let lastShownIndex = -1;

let searchIndex = {};

const DIACRITIC_MAP = {
  'ā':'a','ē':'e','ī':'i','ō':'o','ū':'u',
  'á':'a','é':'e','í':'i','ó':'o','ú':'u',
  'à':'a','è':'e','ì':'i','ò':'o','ù':'u',
  'â':'a','ê':'e','î':'i','ô':'o','û':'u',
  'ǖ':'u','ǘ':'u','ǚ':'u','ǜ':'u',
  'ṵ':'u','ṳ':'u','o͘':'o','ⁿ':'n',
};
function normalize(s) {
  if (!s) return '';
  return String(s)
    .toLowerCase()
    .replace(/[āēīōūáéíóúàèìòùâêîôûǖǘǚǜṵṳo͘ⁿ]/g, m => DIACRITIC_MAP[m] || m)
    .replace(/[^a-z0-9\u4e00-\u9fff\u3000-\u303f\uff00-\uffef ]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}
const STRIP = ".,!?:;\"'“”‘’()[]{}……—–·";
function segmentPoJ(text) {
  if (!text) return [];
  return text.split(/\s+/).map(tok => {
    let t = tok.replace(new RegExp("^[\\" + STRIP.split("").join("\\") + "]+|[\\" + STRIP.split("").join("\\") + "]+$", "g"), "");
    return t;
  }).filter(tok => tok && !/^[\d:\[\]]+$/.test(tok));
}

function fuzzyScore(haystack, needle) {
  if (!needle) return 0;
  let hIdx = 0, matches = 0, consecutive = 0, maxConsecutive = 0;
  for (let nIdx = 0; nIdx < needle.length; nIdx++) {
    const ch = needle[nIdx];
    let found = false;
    while (hIdx < haystack.length) {
      if (haystack[hIdx] === ch) { matches++; consecutive++; maxConsecutive = Math.max(maxConsecutive, consecutive); hIdx++; found = true; break; }
      consecutive = 0; hIdx++;
    }
    if (!found) consecutive = 0;
  }
  const ratio = matches / needle.length;
  if (ratio < 0.5) return 0;
  return matches * 10 - (haystack.length - needle.length) * 0.5 + maxConsecutive * 2;
}

function searchSongs(query) {
  const n = normalize(query);
  const results = [];
  for (const [slug, doc] of Object.entries(searchIndex)) {
    let score = 0;
    if (n) {
      const haystack = normalize(`${doc.title} ${doc.artist} ${doc.tags.join(' ')} ${doc.pojText} ${doc.tokens.join(' ')}`);
      score = fuzzyScore(haystack, n);
    } else {
      score = 1;
    }
    if (score > 0) results.push({ slug, score });
  }
  results.sort((a, b) => b.score - a.score);
  return results;
}

const $songList = document.getElementById('songList');
const $songTitle = document.getElementById('songTitle');
const $lyrics = document.getElementById('lyrics');
const $controls = document.getElementById('controls');
const $btnPlayPause = document.getElementById('btnPlayPause');
const $btnPrev = document.getElementById('btnPrevLine');
const $btnNext = document.getElementById('btnNextLine');
const $btnReload = document.getElementById('btnReload');

function parseTime(str) {
  const m = String(str).trim().match(/^(\d+):(\d{2})$/);
  if (!m) return null;
  return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
}

function parseSongMd(text) {
  let front = {}, body = text;
  const fmMatch = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (fmMatch) {
    fmMatch[1].split('\n').forEach((line) => {
      const idx = line.indexOf(':');
      if (idx > 0) { front[line.slice(0, idx).trim()] = line.slice(idx + 1).trim(); }
    });
    body = text.slice(fmMatch[0].length);
  }
  const segs = [], pojLines = [];
  body.split(/\r?\n/).forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const tsMatch = line.match(/^\[([^\]]+)\]\s*(.*)$/);
    if (!tsMatch) return;
    const start = parseTime(tsMatch[1]);
    if (start === null) return;
    let content = tsMatch[2], hanji = null;
    const pipe = content.indexOf(' | ');
    if (pipe > 0) { hanji = content.slice(0, pipe).trim(); content = content.slice(pipe + 3).trim(); }
    segs.push({ start, end: null, poj: content, hanji });
    pojLines.push(content);
  });
  for (let i = 0; i < segs.length; i++) segs[i].end = segs[i + 1] ? segs[i + 1].start : null;
  const pojText = pojLines.join(' ');
  return { front, segments: segs, pojText, tokens: segmentPoJ(pojText) };
}

function renderSongButton(s, active) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'song-btn' + (active ? ' active' : '');
  btn.textContent = `${s.title} — ${s.artist}`;
  btn.dataset.file = s.file;
  btn.dataset.videoId = s.id;
  btn.dataset.title = s.title;
  btn.dataset.artist = s.artist;
  btn.addEventListener('click', () => loadSong(s.file));
  const tagWrap = document.createElement('div');
  tagWrap.className = 'song-tags';
  s.tags.forEach((t) => {
    const pill = document.createElement('span');
    pill.className = 'tag';
    pill.textContent = t;
    tagWrap.appendChild(pill);
  });
  btn.appendChild(tagWrap);
  return btn;
}

function buildPicker(slugs) {
  $songList.innerHTML = '';
  const list = slugs || Object.keys(searchIndex).map(s => s);
  const order = new Map(list.map((s, i) => [s, i]));
  const sorted = [...SONGS].filter(s => order.has(s.file)).sort((a, b) => order.get(a.file) - order.get(b.file));
  if (sorted.length === 0) {
    $songList.innerHTML = '<p class="hint">No songs match your search.</p>';
    return;
  }
  sorted.forEach((s) => {
    $songList.appendChild(renderSongButton(s, currentSong && currentSong.file === s.file));
  });
}

async function buildSearchIndex() {
  searchIndex = {};
  for (const s of SONGS) {
    try {
      const res = await fetch(`songs/${s.file}.md`);
      if (!res.ok) continue;
      const text = await res.text();
      const parsed = parseSongMd(text);
      searchIndex[s.file] = {
        title: parsed.front.title || s.title,
        artist: parsed.front.artist || s.artist,
        tags: s.tags,
        pojText: parsed.pojText,
        tokens: parsed.tokens,
      };
    } catch (e) {
      searchIndex[s.file] = { title: s.title, artist: s.artist, tags: s.tags, pojText: '', tokens: [] };
    }
  }
  buildPicker();
}

function runSearch(query) {
  const results = searchSongs(query);
  buildPicker(results.map(r => r.slug));
  [...$songList.querySelectorAll('.song-btn')].forEach((b) => {
    b.classList.toggle('active', b.dataset.file === (currentSong ? currentSong.file : ''));
  });
  const $input = document.getElementById('songSearch');
  if ($input) $input.value = query;
}

function setupSearch() {
  let input = document.getElementById('songSearch');
  if (!input) {
    input = document.createElement('input');
    input.id = 'songSearch';
    input.type = 'search';
    input.placeholder = 'Search title, artist, tags, or lyrics…';
    input.className = 'search-input';
    $songList.parentNode.insertBefore(input, $songList);
  }
  // honor ?q= URL param (e.g. from word wall)
  const params = new URLSearchParams(location.search);
  const q = params.get('q');
  if (q) {
    input.value = q;
    runSearch(q);
  }
  let t = null;
  input.addEventListener('input', (e) => {
    clearTimeout(t);
    t = setTimeout(() => runSearch(e.target.value), 120);
  });
}

async function loadSong(file) {
  $lyrics.innerHTML = '<p class="placeholder">Loading…</p>';
  $controls.setAttribute('aria-hidden', 'true');
  lastShownIndex = -1;
  try {
    const res = await fetch(`songs/${file}.md`);
    if (!res.ok) throw new Error('song not found');
    const text = await res.text();
    const parsed = parseSongMd(text);
    currentSong = { file, ...parsed.front, segments: parsed.segments };
    $songTitle.textContent = `${currentSong.title} — ${currentSong.artist}`;
    renderLyrics(currentSong.segments);
    const vid = currentSong.videoId || SONGS.find(s => s.file === file).id;
    if (player) player.loadVideoById(vid);
    else initPlayer(vid);
    $controls.setAttribute('aria-hidden', 'false');
    $btnPlayPause.textContent = '▶ Play';
    buildPicker();
  } catch (err) {
    console.error(err);
    $lyrics.innerHTML = '<p class="placeholder">Failed to load song.</p>';
  }
}

function renderLyrics(segs) {
  $lyrics.innerHTML = '';
  segs.forEach((seg, i) => {
    const div = document.createElement('div');
    div.className = 'lyric-line poj';
    div.dataset.index = i;
    div.textContent = seg.poj;
    if (seg.hanji) {
      const han = document.createElement('span');
      han.className = 'hanji';
      han.style.fontSize = '0.85em';
      han.style.color = 'var(--muted)';
      han.style.marginLeft = '8px';
      han.textContent = ' ' + seg.hanji;
      div.appendChild(han);
    }
    div.addEventListener('click', () => seekTo(seg.start));
    $lyrics.appendChild(div);
  });
}
function lyricEls() { return $lyrics.querySelectorAll('.lyric-line'); }

function setActive(index) {
  if (index === lastShownIndex) return;
  const els = lyricEls();
  els.forEach((el, i) => el.classList.toggle('active', i === index));
  if (els[index]) els[index].scrollIntoView({ behavior: 'smooth', block: 'center' });
  lastShownIndex = index;
}

function findActive(now) {
  for (let i = 0; i < segments.length; i++) {
    const s = segments[i];
    const end = s.end !== null ? s.end : Infinity;
    if (now >= s.start && now < end) return i;
  }
  return Math.max(0, segments.length - 1);
}

function startPoll() {
  stopPoll();
  pollTimer = setInterval(() => {
    if (!player || !playerReady || !currentSong) return;
    try {
      const idx = findActive(player.getCurrentTime());
      setActive(idx);
    } catch (e) {}
  }, 250);
}
function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

function seekTo(sec) {
  if (player && playerReady) {
    player.seekTo(sec, true);
    setActive(findActive(sec));
  }
}
$btnPlayPause.addEventListener('click', () => {
  if (!player || !playerReady) return;
  const st = player.getPlayerState();
  if (st === 1) player.pauseVideo(); else player.playVideo();
});
$btnPrev.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekTo(currentSong.segments[Math.max(0, cur - 1)].start);
});
$btnNext.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  seekTo(currentSong.segments[Math.min(currentSong.segments.length - 1, cur + 1)].start);
});
$btnReload.addEventListener('click', () => { if (currentSong) loadSong(currentSong.file); });

function onYouTubeIframeAPIReady() {
  initPlayer(currentSong ? (currentSong.videoId || SONGS[0].id) : SONGS[0].id);
}
function initPlayer(videoId) {
  player = new YT.Player('player', {
    width: '100%', height: '100%', videoId,
    playerVars: { autoplay: 0, modestbranding: 1, rel: 0, playsinline: 1, origin: window.location.origin },
    events: { onReady: onPlayerReady, onStateChange: onPlayerStateChange, onError: (e) => console.error('YouTube error', e) },
  });
}
function onPlayerReady() {
  playerReady = true;
  $controls.setAttribute('aria-hidden', 'false');
  if (currentSong) setActive(findActive(player.getCurrentTime()));
  startPoll(); updatePlayPauseText();
}
function onPlayerStateChange(e) {
  updatePlayPauseText();
  if (e.data === 1) startPoll();
  else if (e.data === 0) setActive(segments.length - 1);
}
function updatePlayPauseText() {
  if (!player) return;
  try { $btnPlayPause.textContent = (player.getPlayerState() === 1) ? '⏸ Pause' : '▶ Play'; } catch (e) {}
}

buildSearchIndex().then(setupSearch);

const tag = document.createElement('script');
tag.src = 'https://www.youtube.com/iframe_api';
const first = document.getElementsByTagName('script')[0];
first.parentNode.insertBefore(tag, first);
window.onYouTubeIframeAPIReady = onYouTubeIframeAPIReady;
