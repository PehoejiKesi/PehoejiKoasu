/* ============================================================
   Pehoeji Koasu — app.js
   YouTube IFrame Player + time-coded POJ lyric display
   ============================================================ */

// All 21 songs from the playlist PLca1AlwOy10o-paLGvYApojmyLtusmPCw
// Each song lives in songs/<file>.md  (format: see ADD_SONG.md)
const SONGS = [
  { id: 'Jb3z-jMUdBk',  title: '《無字的情批》',          artist: '黃乙玲 (COVER)',          file: 'wu-zi-de-qing-pi' },
  { id: 'Yab1kdVR8KE',  title: '《人海孤鴻》',          artist: 'Eggplant Egg (COVER)',      file: 'waves-wandering' },
  { id: 'DeDYZk992Lg',  title: '《人生的歌》',          artist: '黃乙玲 ft. Bruce (COVER)',  file: 'song-of-life' },
  { id: 'pFcTW7j1K0E',  title: '《必巡》',              artist: '曾瑋中 (COVER)',             file: 'rift' },
  { id: 'y1yEIgpq7GY',  title: '《落雨聲》',            artist: '江蕙 (COVER)',                file: 'sound-of-rainfall' },
  { id: 'hsqdQa_fUzY',  title: '《心狠手辣》',          artist: '江蕙 (COVER)',                file: 'ruthless' },
  { id: 'z4HoPNWrmRY',  title: '《請你保重》',          artist: '施文彬 + 秀蘭瑪雅 (COVER)',   file: 'please-take-care' },
  { id: 'lWpzoG_r9Xc',  title: '《愛你無條件》',        artist: '黃乙玲 (COVER)',              file: 'no-reason-to-love' },
  { id: 'PaAQlKhJbH4',  title: '《愛情的限時批》',      artist: '伍佰 & 萬芳 (COVER)',         file: 'express-love-letter' },
  { id: 'FgsSsyIETTk',  title: '《阿嬤的話》',          artist: '蕭煌奇 (COVER)',              file: 'grandmas-words' },
  { id: 'YnpsrgZS4FQ',  title: '《夢中的情話》',        artist: '江蕙、阿杜 ft. Bruce (COVER)', file: 'dream-love-words' },
  { id: 'N0_1iFy91bc',  title: '《憂愁》',              artist: '小安 ft. Morris + 黃丞 (COVER)', file: 'you-chou' },
  { id: 'wCRJwwxFNNY',  title: '《愛到才知痛》',        artist: '黃乙玲 (COVER)',              file: 'love-hurts' },
  { id: 'wv3010ZfMxI',  title: '《愛到無命不知驚》',    artist: '王識賢 (COVER)',              file: 'nothing-can-stop' },
  { id: 'oGjSgb1c5fs',  title: '《查某囡仔》',          artist: '李千那 ft. Kris (COVER)',     file: 'chia-moe-nan-á' },
  { id: 'wQbA60qD7rA',  title: '《無眠》',              artist: '蘇打綠 (COVER)',              file: 'wu-mian' },
  { id: '0vEbSYjqYmw',  title: '《無根的日頭花》',      artist: 'ninthchords (COVER)',         file: 'rootless-sunflower' },
  { id: 'fSjAyvVu4A4',  title: '《家後》',              artist: '江蕙 ft. 九粒 (COVER)',       file: 'ke-au' },
  { id: 'gn270DyRon4',  title: '《傷心酒店》',          artist: '江蕙 & 施文彬 (COVER)',       file: 'come-back-to-me' },
  { id: 'XaGs8W6MNpM',  title: '《一支小雨傘》',        artist: '阿卡貝拉 (COVER)',            file: 'little-umbrella' },
  { id: 'bguNfb1Owq4',  title: '《含淚跳恰恰》',        artist: 'Jeannie Hsieh (COVER)',       file: 'tearful-cha-cha' },
];

// --- state ---
let player = null;
let currentSong = null;
let segments = [];       // { start, end, poj, hanji }
let playerReady = false;
let pollTimer = null;
let lastShownIndex = -1;

// --- DOM ---
const $songList = document.getElementById('songList');
const $songTitle = document.getElementById('songTitle');
const $lyrics = document.getElementById('lyrics');
const $controls = document.getElementById('controls');
const $btnPlayPause = document.getElementById('btnPlayPause');
const $btnPrev = document.getElementById('btnPrevLine');
const $btnNext = document.getElementById('btnNextLine');
const $btnReload = document.getElementById('btnReload');

// --- build song picker ---
function buildPicker() {
  $songList.innerHTML = '';
  SONGS.forEach((s) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'song-btn';
    btn.textContent = `${s.title} — ${s.artist}`;
    btn.dataset.file = s.file;
    btn.dataset.videoId = s.id;
    btn.dataset.title = s.title;
    btn.dataset.artist = s.artist;
    btn.addEventListener('click', () => loadSong(s.file));
    $songList.appendChild(btn);
  });
}

// --- parse timestamp [M:SS] or [MM:SS] ---
function parseTime(str) {
  str = String(str).trim();
  const m = str.match(/^(\d+):(\d{2})$/);
  if (!m) return null;
  return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
}

// --- parse markdown song file ---
function parseSongMd(text) {
  let front = {};
  let body = text;
  const fmMatch = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (fmMatch) {
    const fm = fmMatch[1];
    fm.split('\n').forEach((line) => {
      const idx = line.indexOf(':');
      if (idx > 0) {
        const key = line.slice(0, idx).trim();
        const val = line.slice(idx + 1).trim();
        front[key] = val;
      }
    });
    body = text.slice(fmMatch[0].length);
  }

  const lines = body.split(/\r?\n/);
  const segs = [];
  lines.forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const tsMatch = line.match(/^\[([^\]]+)\]\s*(.*)$/);
    if (!tsMatch) return;
    const start = parseTime(tsMatch[1]);
    if (start === null) return;
    let content = tsMatch[2];
    let hanji = null;
    const pipe = content.indexOf(' | ');
    if (pipe > 0) {
      hanji = content.slice(0, pipe).trim();
      content = content.slice(pipe + 3).trim();
    }
    segs.push({ start, end: null, poj: content, hanji });
  });
  // set end = next start (or song end)
  for (let i = 0; i < segs.length; i++) {
    segs[i].end = segs[i + 1] ? segs[i + 1].start : null;
  }
  return { front, segments: segs };
}

// --- load a song ---
async function loadSong(file) {
  // reset UI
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

    // (re)init youtube player
    if (player) {
      player.loadVideoById(currentSong.videoId ? currentSong.videoId : SONGS.find(s => s.file === file).id);
    } else {
      initPlayer(currentSong.videoId || SONGS.find(s => s.file === file).id);
    }

    $controls.setAttribute('aria-hidden', 'false');
    $btnPlayPause.textContent = '▶ Play';
  } catch (err) {
    console.error(err);
    $lyrics.innerHTML = '<p class="placeholder">Failed to load song. Check the file path.</p>';
  }
}

// --- render lyric lines ---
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
  if (els[index]) {
    els[index].scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  lastShownIndex = index;
}

// --- find active segment by current time ---
function findActive(now) {
  for (let i = 0; i < segments.length; i++) {
    const s = segments[i];
    const end = s.end !== null ? s.end : Infinity;
    if (now >= s.start && now < end) return i;
  }
  // past the last line -> stay on last
  return segments.length - 1;
}

// --- poll player time ---
function startPoll() {
  stopPoll();
  pollTimer = setInterval(() => {
    if (!player || !playerReady || !currentSong) return;
    try {
      const now = player.getCurrentTime();
      const idx = findActive(now);
      setActive(idx);
    } catch (e) { /* player not ready yet */ }
  }, 250);
}
function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

// --- controls ---
function seekTo(sec) {
  if (player && playerReady) {
    player.seekTo(sec, true);
    setActive(findActive(sec));
  }
}
$btnPlayPause.addEventListener('click', () => {
  if (!player || !playerReady) return;
  const st = player.getPlayerState();
  // YT states: -1 unstarted, 0 ended, 1 playing, 2 paused, 3 buffering, 5 cued
  if (st === 1) player.pauseVideo();
  else player.playVideo();
});
$btnPrev.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  const target = Math.max(0, cur - 1);
  seekTo(currentSong.segments[target].start);
});
$btnNext.addEventListener('click', () => {
  if (!currentSong) return;
  const cur = lastShownIndex < 0 ? 0 : lastShownIndex;
  const target = Math.min(currentSong.segments.length - 1, cur + 1);
  seekTo(currentSong.segments[target].start);
});
$btnReload.addEventListener('click', () => {
  if (currentSong) loadSong(currentSong.file);
});

// --- YouTube IFrame API ---
function onYouTubeIframeAPIReady() {
  initPlayer(currentSong ? currentSong.videoId : SONGS[0].id);
}
function initPlayer(videoId) {
  player = new YT.Player('player', {
    width: '100%',
    height: '100%',
    videoId: videoId,
    playerVars: {
      autoplay: 0,
      modestbranding: 1,
      rel: 0,
      playsinline: 1,
      origin: window.location.origin,
    },
    events: {
      onReady: onPlayerReady,
      onStateChange: onPlayerStateChange,
      onError: (e) => console.error('YouTube player error', e),
    },
  });
}
function onPlayerReady() {
  playerReady = true;
  $controls.setAttribute('aria-hidden', 'false');
  if (currentSong) {
    // sync to current time if we re-initialized
    const now = player.getCurrentTime();
    setActive(findActive(now));
  }
  startPoll();
  updatePlayPauseText();
}
function onPlayerStateChange(e) {
  updatePlayPauseText();
  if (e.data === 1) { // playing
    startPoll();
  } else if (e.data === 2) { // paused
    // keep showing current line; poll can continue lightly
  } else if (e.data === 0) { // ended
    setActive(segments.length - 1);
  }
}
function updatePlayPauseText() {
  if (!player) return;
  try {
    const st = player.getPlayerState();
    $btnPlayPause.textContent = (st === 1) ? '⏸ Pause' : '▶ Play';
  } catch (e) {}
}

// kick off
buildPicker();
loadSong(SONGS[0].file);

// load the IFrame API script
const tag = document.createElement('script');
tag.src = 'https://www.youtube.com/iframe_api';
const first = document.getElementsByTagName('script')[0];
first.parentNode.insertBefore(tag, first);

window.onYouTubeIframeAPIReady = onYouTubeIframeAPIReady;
