/* ============================================================
   Pehoeji Koasu — Add / Edit Song PR Studio (editor.js)
   Standalone contributor workflow separate from listening/display mode
   ============================================================ */
(() => {
  const SONGS = window.PEHOEJI_SONGS || [];
  const REPO = window.PEHOEJI_REPO || 'PehoejiKesi/PehoejiKoasu';

  const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);

  // State
  let mode = 'edit'; // 'edit' | 'new'
  let timecodeLayer = 'sentence'; // 'sentence' | 'word'
  let viewTab = 'lines'; // 'lines' | 'bulk'
  let activeRowIndex = 0;
  let lines = [{ start: 0, poj: '' }];
  let wordLines = []; // [{ start, end, words: [{ text, start, end }] }]
  let wordHasFile = false;
  let wordSource = 'edWordSourceSeeded';
  let songLoadVersion = 0;
  let activeWordLoc = { lineIdx: 0, wordIdx: 0 };
  let originalSnapshot = null;

  // YouTube player state
  let ytApiReady = false;
  let player = null;
  let playerReady = false;
  let pendingVideoId = null;
  let ccClearedVideoId = null;
  let pollTimer = null;

  // DOM refs
  const $btnModeEdit = document.getElementById('btnModeEdit');
  const $btnModeNew = document.getElementById('btnModeNew');
  const $songPickerWrap = document.getElementById('edSongPickerWrap');
  const $songSelect = document.getElementById('edSongSelect');
  const $youtubeInput = document.getElementById('edYoutubeInput');
  const $btnLoadVideo = document.getElementById('btnEdLoadVideo');
  const $titleInput = document.getElementById('edTitleInput');
  const $artistInput = document.getElementById('edArtistInput');
  const $coverArtistsInput = document.getElementById('edCoverArtistsInput');
  const $songIdInput = document.getElementById('edSongIdInput');
  const $durationInput = document.getElementById('edDurationInput');
  const $draftBadge = document.getElementById('edDraftBadge');

  const $videoTime = document.getElementById('edVideoTime');
  const $btnPlayPause = document.getElementById('btnEdPlayPause');
  const $playLabel = document.getElementById('edPlayLabel');
  const $btnStampActive = document.getElementById('btnEdStampActive');
  const $btnNudgeBack = document.getElementById('btnEdNudgeBack');
  const $btnNudgeFwd = document.getElementById('btnEdNudgeFwd');

  const $btnLayerSentence = document.getElementById('btnLayerSentence');
  const $btnLayerWord = document.getElementById('btnLayerWord');
  const $sentenceLayer = document.getElementById('edSentenceLayer');
  const $wordLayer = document.getElementById('edWordLayer');
  const $btnWordPrev = document.getElementById('btnWordPrev');
  const $btnWordNext = document.getElementById('btnWordNext');
  const $btnWordSeedAuto = document.getElementById('btnWordSeedAuto');
  const $wordSourceNote = document.getElementById('edWordSourceNote');
  const $btnWordRestore = document.getElementById('btnWordRestore');
  const $wordLinesList = document.getElementById('edWordLinesList');

  const $btnTabLines = document.getElementById('btnTabLines');
  const $btnTabBulk = document.getElementById('btnTabBulk');
  const $linesList = document.getElementById('edLinesList');
  const $bulkPane = document.getElementById('edBulkPane');
  const $bulkTextarea = document.getElementById('edBulkTextarea');
  const $btnBulkApply = document.getElementById('btnEdBulkApply');

  const $btnAddLine = document.getElementById('btnEdAddLine');
  const $btnAutoCap = document.getElementById('btnEdAutoCap');
  const $btnSortTime = document.getElementById('btnEdSortTime');
  const $btnRevert = document.getElementById('btnEdRevert');
  const $btnClearDraft = document.getElementById('btnEdClearDraft');

  const $checklist = document.getElementById('edChecklist');
  const $statusBanner = document.getElementById('edStatusBanner');
  const $btnPrimaryPr = document.getElementById('btnPrimaryPr');
  const $btnCopyMd = document.getElementById('btnCopyMd');
  const $btnDownloadMd = document.getElementById('btnDownloadMd');
  const $btnSubmitIssue = document.getElementById('btnSubmitIssue');
  const $catalogBox = document.getElementById('edCatalogBox');
  const $wordCatalogBox = document.getElementById('edWordCatalogBox');
  const $catalogSnippet = document.getElementById('edCatalogSnippet');
  const $btnCopyCatalog = document.getElementById('btnCopyCatalog');
  const $previewSummary = document.getElementById('edPreviewSummary');
  const $mdPreview = document.getElementById('edMdPreview');

  // ============================================================
  // Formatting & Parsing Helpers
  // ============================================================
  function formatTime(sec) {
    const n = Math.max(0, Math.round(Number(sec) || 0));
    const m = Math.floor(n / 60);
    const s = n % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  }

  function parseTime(str) {
    const m = String(str || '').trim().match(/^(\d+):(\d{1,2})$/);
    if (!m) return null;
    const mins = parseInt(m[1], 10);
    const secs = parseInt(m[2], 10);
    if (secs >= 60) return null;
    return mins * 60 + secs;
  }

  function extractYouTubeId(raw) {
    const val = String(raw || '').trim();
    if (!val) return '';
    if (/^[A-Za-z0-9_-]{11}$/.test(val)) return val;
    try {
      const url = new URL(val.includes('://') ? val : `https://${val}`);
      if (!['http:', 'https:'].includes(url.protocol)) return '';
      const [, page, pathId] = url.pathname.split('/');
      let id = '';
      if (url.hostname === 'youtu.be') {
        id = page;
      } else if (/(^|\.)youtube\.com$/.test(url.hostname)) {
        if (page === 'watch') id = url.searchParams.get('v');
        else if (['embed', 'shorts', 'live', 'v'].includes(page)) id = pathId;
      } else if (/(^|\.)youtube-nocookie\.com$/.test(url.hostname) && page === 'embed') {
        id = pathId;
      }
      return /^[A-Za-z0-9_-]{11}$/.test(id ?? '') ? id : '';
    } catch (_) {}
    return '';
  }

  function youtubeSongId(videoId) {
    return videoId ? `yt-${videoId}` : '';
  }

  function updateNewSongId() {
    $songIdInput.value = youtubeSongId(extractYouTubeId($youtubeInput.value));
    refreshOutputs();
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

    const parsedLines = [];
    body.split(/\r?\n/).forEach((raw) => {
      const trimmed = raw.trim();
      if (!trimmed) return;
      const m = trimmed.match(/^\[([^\]]+)\]\s*(.*)$/);
      if (!m) return;
      const sec = parseTime(m[1]);
      if (sec === null) return;
      const rest = m[2];
      const pipe = rest.indexOf(' | ');
      const poj = (pipe > 0 ? rest.slice(0, pipe) : rest).trim();
      parsedLines.push({ start: sec, poj });
    });

    return { front, lines: parsedLines };
  }

  function parseBulkText(text) {
    const out = [];
    String(text || '').split(/\r?\n/).forEach((raw) => {
      const trimmed = raw.trim();
      if (!trimmed) return;
      if (trimmed.startsWith('#') || trimmed === '---') return;
      const m = trimmed.match(/^\[([^\]]+)\]\s*(.*)$/);
      if (m) {
        const sec = parseTime(m[1]);
        const poj = m[2].trim();
        if (poj) out.push({ start: sec !== null ? sec : 0, poj });
      } else {
        out.push({ start: 0, poj: trimmed });
      }
    });
    return out.length ? out : [{ start: 0, poj: '' }];
  }

  function linesToBulkText(arr) {
    return arr
      .filter((l) => l.poj.trim() || arr.length === 1)
      .map((l) => `[${formatTime(l.start)}] ${l.poj.trim()}`)
      .join('\n');
  }

  function generateMarkdown() {
    const videoId = extractYouTubeId($youtubeInput.value);
    const title = $titleInput.value.trim();
    const artist = $artistInput.value.trim();
    const coverArtists = [...new Set($coverArtistsInput.value.split(/[,，]/).map((name) => name.trim().normalize('NFC')).filter(Boolean))];
    const duration = Math.max(0, Math.round(Number($durationInput.value) || 0));
    const cleanLines = lines.filter((l) => l.poj.trim());
    const hasTimes = cleanLines.some((l) => l.start > 0);
    const status = hasTimes ? 'done' : 'timestamps-needed';

    const lyricBody = cleanLines
      .map((l) => `[${formatTime(l.start)}] ${l.poj.trim()}`)
      .join('\n');

    return [
      '---',
      `videoId: ${videoId}`,
      `title: ${title}`,
      `artist: ${artist}`,
      ...(coverArtists.length ? [`coverArtists: ${JSON.stringify(coverArtists)}`] : []),
      `duration: ${duration}`,
      `status: ${status}`,
      '---',
      '',
      `# ${title}`,
      `Artist: ${artist}`,
      ...(coverArtists.length ? [`Cover singers: ${coverArtists.join(', ')}`] : []),
      `Video ID: ${videoId}`,
      '',
      '## Lyrics (POJ / Pe̍h-ōe-jī)',
      '',
      lyricBody,
      '',
    ].join('\n');
  }

  function round2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
  }

  function seedWordLinesFromSentences() {
    wordSource = 'edWordSourceSeeded';
    const clean = lines.filter((l) => l.poj.trim());
    const songDur = Math.max(0, Number($durationInput.value) || 0);
    wordLines = clean.map((l, idx) => {
      const next = clean[idx + 1];
      const rawEnd = (next && next.start > l.start)
        ? next.start
        : Math.max(l.start + 3, songDur || l.start + 5);
      const rawWords = l.poj.trim().split(/\s+/).filter(Boolean);
      const weights = rawWords.map((w) => {
        const syl = Math.max(1, w.replace(/^[^A-Za-zÀ-ỹ]+|[^A-Za-zÀ-ỹⁿ]+$/g, '').split('-').filter(Boolean).length);
        const pause = /[,，、.;；!?！？]$/.test(w) ? 0.35 : 0;
        return syl + pause;
      });
      const totalW = weights.reduce((a, b) => a + b, 0) || 1;
      const singDur = Math.max(0.8, Math.min(rawEnd - l.start, Math.max(2.6, totalW * 0.72)));
      let cursor = l.start;
      const words = rawWords.map((text, wi) => {
        const dur = (weights[wi] / totalW) * singDur;
        const start = round2(cursor);
        const end = round2(cursor + dur);
        cursor += dur;
        return { text, start, end };
      });
      return {
        start: round2(l.start),
        end: round2(rawEnd),
        words,
      };
    });
    activeWordLoc = { lineIdx: 0, wordIdx: 0 };
  }

  function generateWordJson() {
    const songId = $songIdInput.value;
    const videoId = extractYouTubeId($youtubeInput.value);
    return `${JSON.stringify({
      songId,
      videoId,
      mode: 'word',
      lines: wordLines,
    }, null, 2)}\n`;
  }

  function countWordTokens() {
    return wordLines.reduce((sum, l) => sum + (l.words ? l.words.length : 0), 0);
  }

  function generateCatalogSnippet() {
    const videoId = extractYouTubeId($youtubeInput.value);
    const songId = $songIdInput.value;
    const title = $titleInput.value.trim().replace(/'/g, "\\'");
    const artist = $artistInput.value.trim().replace(/'/g, "\\'");
    const duration = Math.max(0, Math.round(Number($durationInput.value) || 0));
    return `  { id: '${songId}', videoId: '${videoId}', title: '${title}', artist: '${artist}', duration: ${duration} },`;
  }

  // ============================================================
  // Draft Persistence (localStorage)
  // ============================================================
  function draftKey() {
    const songId = mode === 'edit' ? ($songSelect.value || 'unknown') : 'new-song';
    return `poj-editor-draft:${mode}:${songId}`;
  }

  function readDraft() {
    const key = draftKey();
    const saved = localStorage.getItem(key);
    if (saved || mode !== 'edit') return saved;

    // Older edit drafts used the old filename or hash in the key.
    const prefix = 'poj-editor-draft:edit:';
    const videoId = extractYouTubeId(originalSnapshot.youtube);
    for (const oldKey of Object.keys(localStorage)) {
      if (!oldKey.startsWith(prefix) || oldKey.startsWith(prefix + 'yt-')) continue;
      const draft = localStorage.getItem(oldKey);
      let parsed;
      try {
        parsed = JSON.parse(draft);
      } catch (_) {
        continue;
      }
      if (extractYouTubeId(parsed?.youtube) !== videoId) continue;
      localStorage.setItem(key, draft);
      localStorage.removeItem(oldKey);
      return draft;
    }
    return null;
  }

  function saveDraft() {
    try {
      const payload = {
        youtube: $youtubeInput.value,
        title: $titleInput.value,
        artist: $artistInput.value,
        coverArtists: $coverArtistsInput.value,
        duration: $durationInput.value,
        lines,
        wordLines: wordSource === 'edWordSourceDraft' ? wordLines : [],
      };
      localStorage.setItem(draftKey(), JSON.stringify(payload));
      $draftBadge.textContent = tr('edDraftSaved');
    } catch (_) {}
  }

  function loadDraft() {
    try {
      const raw = readDraft();
      if (!raw) return false;
      const d = JSON.parse(raw);
      $youtubeInput.value = mode === 'edit' ? originalSnapshot.youtube : (d.youtube || '');
      $titleInput.value = d.title || '';
      $artistInput.value = d.artist || '';
      $coverArtistsInput.value = d.coverArtists ?? originalSnapshot?.coverArtists ?? '';
      $songIdInput.value = mode === 'edit' ? originalSnapshot.songId : '';
      $durationInput.value = d.duration || '';
      lines = Array.isArray(d.lines) && d.lines.length ? d.lines : [{ start: 0, poj: '' }];
      wordLines = hasWordLines(d.wordLines) ? d.wordLines : [];
      wordSource = wordLines.length ? 'edWordSourceDraft' : 'edWordSourceSeeded';
      $draftBadge.textContent = tr('edDraftRestored');
      return true;
    } catch (_) {
      return false;
    }
  }

  function clearDraft() {
    try { localStorage.removeItem(draftKey()); } catch (_) {}
    $draftBadge.textContent = '';
  }

  // ============================================================
  // Status Banner & Validation
  // ============================================================
  function showStatus(msg, isError = false) {
    $statusBanner.textContent = msg;
    $statusBanner.classList.toggle('is-error', isError);
    $statusBanner.hidden = false;
  }

  function clearStatus() {
    $statusBanner.hidden = true;
  }

  function getValidation() {
    const titleOk = Boolean($titleInput.value.trim() && $artistInput.value.trim());
    const videoId = extractYouTubeId($youtubeInput.value);
    const videoOk = /^[A-Za-z0-9_-]{11}$/.test(videoId);
    const songId = $songIdInput.value;
    const duplicateSongId = mode === 'new' && SONGS.some((song) => song.id === songId);
    const songIdOk = videoOk && songId === youtubeSongId(videoId) && !duplicateSongId;
    const cleanLines = lines.filter((l) => l.poj.trim());
    const linesOk = cleanLines.length > 0;
    // Require real per-sentence timecodes (at least progressing timestamps when >1 line)
    const timedOk = linesOk && (cleanLines.length === 1 || cleanLines.some((l) => l.start > 0));

    let orderOk = true;
    for (let i = 1; i < cleanLines.length; i++) {
      if (cleanLines[i].start < cleanLines[i - 1].start) {
        orderOk = false;
        break;
      }
    }

    return {
      titleOk,
      videoOk,
      songIdOk,
      duplicateSongId,
      linesOk,
      timedOk,
      orderOk,
      lineCount: cleanLines.length,
      videoId,
      songId,
      ready: titleOk && videoOk && songIdOk && linesOk && timedOk && orderOk,
    };
  }

  function refreshOutputs() {
    const v = getValidation();
    $checklist.innerHTML = '';

    const isWord = timecodeLayer === 'word';
    const wordTotal = countWordTokens();

    const checks = [
      { ok: v.titleOk, text: tr('edCheckTitle') },
      { ok: v.videoOk, text: tr('edCheckVideo') },
      { ok: v.songIdOk, text: tr(v.duplicateSongId ? 'edSongIdDuplicate' : 'edCheckSongId') },
      isWord
        ? { ok: wordTotal > 0, text: tr('edWordCheckLines', { lines: wordLines.length, words: wordTotal }) }
        : { ok: v.linesOk, text: tr('edCheckLines', { count: v.lineCount }) },
    ];
    $btnCopyCatalog.disabled = !v.songIdOk;
    $btnDownloadMd.disabled = mode === 'new' && !v.songIdOk;
    $btnCopyMd.disabled = mode === 'new' && isWord && !v.songIdOk;
    if (!isWord) {
      checks.push({ ok: v.timedOk, text: v.timedOk ? tr('edCheckTimed') : tr('edCheckTimedWarn') });
      checks.push({ ok: v.orderOk, text: v.orderOk ? tr('edCheckOrder') : tr('edCheckOrderWarn') });
    }

    checks.forEach((c) => {
      const li = document.createElement('li');
      li.className = `ed-check-item ${c.ok ? 'is-ok' : 'is-warn'}`;
      li.textContent = c.text;
      $checklist.appendChild(li);
    });

    if (isWord) {
      $mdPreview.textContent = generateWordJson();
      $previewSummary.textContent = tr('edWordPreviewSummary');
      $catalogBox.hidden = true;
      $wordCatalogBox.hidden = wordHasFile;
      $btnPrimaryPr.textContent = wordHasFile ? tr('edWordPrimaryEditPr') : tr('edWordPrimaryNewPr');
      $btnCopyMd.textContent = tr('edWordCopyJson');
      $btnDownloadMd.textContent = tr('edWordDownloadJson');
      $btnStampActive.textContent = tr('edWordStampBtn');
      $btnNudgeBack.textContent = '−0.1s';
      $btnNudgeFwd.textContent = '+0.1s';
    } else {
      $mdPreview.textContent = generateMarkdown();
      $previewSummary.textContent = tr('edMdPreviewSummary');
      $catalogBox.hidden = mode !== 'new';
      $wordCatalogBox.hidden = true;
      if (mode === 'new') {
        $catalogSnippet.textContent = generateCatalogSnippet();
      }
      $btnPrimaryPr.textContent = mode === 'edit' ? tr('edPrimaryEditPr') : tr('edPrimaryNewPr');
      $btnCopyMd.textContent = tr('edCopyMd');
      $btnDownloadMd.textContent = tr('edDownloadMd');
      $btnStampActive.textContent = tr('edStampBtn');
      $btnNudgeBack.textContent = '−1s';
      $btnNudgeFwd.textContent = '+1s';
    }
  }

  // ============================================================
  // Render Lines Editor
  // ============================================================
  function setActiveRow(idx, scroll = false) {
    if (!lines.length) return;
    activeRowIndex = Math.max(0, Math.min(lines.length - 1, idx));
    $linesList.querySelectorAll('.ed-line-row').forEach((row, i) => {
      row.classList.toggle('is-active', i === activeRowIndex);
    });
    if (scroll) {
      const target = $linesList.children[activeRowIndex];
      if (target) {
        const listTop = $linesList.getBoundingClientRect().top;
        const rowTop = target.getBoundingClientRect().top;
        const nextTop = $linesList.scrollTop + (rowTop - listTop) - ($linesList.clientHeight / 2) + (target.clientHeight / 2);
        $linesList.scrollTo({ top: Math.max(0, nextTop), behavior: 'smooth' });
      }
    }
  }

  function renderLinesEditor() {
    $linesList.innerHTML = '';
    if (!lines.length) lines = [{ start: 0, poj: '' }];
    if (activeRowIndex >= lines.length) activeRowIndex = lines.length - 1;

    lines.forEach((line, i) => {
      const li = document.createElement('li');
      li.className = `ed-line-row${i === activeRowIndex ? ' is-active' : ''}`;

      const num = document.createElement('span');
      num.className = 'ed-line-num';
      num.textContent = String(i + 1);

      const tsInput = document.createElement('input');
      tsInput.type = 'text';
      tsInput.className = 'ed-ts-input';
      tsInput.value = formatTime(line.start);
      tsInput.setAttribute('aria-label', `Line ${i + 1} timestamp`);
      tsInput.addEventListener('focus', () => setActiveRow(i));
      tsInput.addEventListener('change', () => {
        const parsed = parseTime(tsInput.value);
        if (parsed !== null) {
          lines[i].start = parsed;
          tsInput.value = formatTime(parsed);
        } else {
          tsInput.value = formatTime(lines[i].start);
        }
        saveDraft();
        refreshOutputs();
      });

      const pojInput = document.createElement('input');
      pojInput.type = 'text';
      pojInput.className = 'ed-poj-input';
      pojInput.lang = 'nan-Latn-pehoeji';
      pojInput.spellcheck = false;
      pojInput.value = line.poj;
      pojInput.placeholder = tr('edRowPojPlaceholder');
      pojInput.addEventListener('focus', () => setActiveRow(i));
      pojInput.addEventListener('input', () => {
        lines[i].poj = pojInput.value;
        saveDraft();
        refreshOutputs();
      });
      pojInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) {
          e.preventDefault();
          lines.splice(i + 1, 0, { start: lines[i].start, poj: '' });
          activeRowIndex = i + 1;
          renderLinesEditor();
          saveDraft();
          refreshOutputs();
          const nextInput = $linesList.children[i + 1]?.querySelector('.ed-poj-input');
          if (nextInput) nextInput.focus();
        }
      });

      const actions = document.createElement('div');
      actions.className = 'ed-row-actions';

      const btnJump = document.createElement('button');
      btnJump.type = 'button';
      btnJump.className = 'ed-mini-btn';
      btnJump.textContent = '▶';
      btnJump.title = tr('edRowJumpTitle');
      btnJump.addEventListener('click', () => {
        setActiveRow(i);
        seekPlayer(lines[i].start, true);
      });

      const btnStamp = document.createElement('button');
      btnStamp.type = 'button';
      btnStamp.className = 'ed-mini-btn';
      btnStamp.textContent = '⏱';
      btnStamp.title = tr('edRowStampTitle');
      btnStamp.addEventListener('click', () => {
        stampRow(i);
      });

      const btnAdd = document.createElement('button');
      btnAdd.type = 'button';
      btnAdd.className = 'ed-mini-btn';
      btnAdd.textContent = '+';
      btnAdd.title = tr('edRowAddBelowTitle');
      btnAdd.addEventListener('click', () => {
        lines.splice(i + 1, 0, { start: lines[i].start, poj: '' });
        activeRowIndex = i + 1;
        renderLinesEditor();
        saveDraft();
        refreshOutputs();
      });

      const btnDel = document.createElement('button');
      btnDel.type = 'button';
      btnDel.className = 'ed-mini-btn ed-mini-btn-danger';
      btnDel.textContent = '×';
      btnDel.title = tr('edRowDeleteTitle');
      btnDel.addEventListener('click', () => {
        if (lines.length === 1) {
          lines[0] = { start: 0, poj: '' };
        } else {
          lines.splice(i, 1);
        }
        activeRowIndex = Math.min(activeRowIndex, lines.length - 1);
        renderLinesEditor();
        saveDraft();
        refreshOutputs();
      });

      actions.append(btnJump, btnStamp, btnAdd, btnDel);
      li.append(num, tsInput, pojInput, actions);
      $linesList.appendChild(li);
    });
  }

  function renderWordLinesEditor(scrollToActive = false) {
    $wordLinesList.innerHTML = '';
    if (!wordLines.length) seedWordLinesFromSentences();
    const note = tr(wordSource);
    if ($wordSourceNote.textContent !== note) $wordSourceNote.textContent = note;
    $btnWordRestore.hidden = !wordHasFile;

    wordLines.forEach((line, liIdx) => {
      const li = document.createElement('li');
      li.className = 'ed-word-line-card';

      const head = document.createElement('div');
      head.className = 'ed-word-line-head';
      const label = document.createElement('span');
      label.className = 'num';
      label.textContent = `#${liIdx + 1} · ${formatTime(line.start)}`;
      const jumpBtn = document.createElement('button');
      jumpBtn.type = 'button';
      jumpBtn.className = 'ed-mini-btn';
      jumpBtn.textContent = '▶';
      jumpBtn.title = tr('edRowJumpTitle');
      jumpBtn.addEventListener('click', () => {
        activeWordLoc = { lineIdx: liIdx, wordIdx: 0 };
        renderWordLinesEditor(false);
        seekPlayer(line.start, true);
      });
      head.append(label, jumpBtn);

      const chips = document.createElement('div');
      chips.className = 'ed-word-chips-wrap';

      (line.words || []).forEach((w, wiIdx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        const isActive = activeWordLoc.lineIdx === liIdx && activeWordLoc.wordIdx === wiIdx;
        btn.className = `ed-word-chip-btn${isActive ? ' is-active' : ''}`;
        btn.lang = 'nan-Latn-pehoeji';

        const pojSpan = document.createElement('span');
        pojSpan.className = 'ed-word-chip-poj';
        pojSpan.textContent = w.text;

        const tsSpan = document.createElement('span');
        tsSpan.className = 'ed-word-chip-ts';
        tsSpan.textContent = `${Number(w.start).toFixed(2)}s`;

        btn.append(pojSpan, tsSpan);
        btn.addEventListener('click', () => {
          activeWordLoc = { lineIdx: liIdx, wordIdx: wiIdx };
          renderWordLinesEditor(false);
          seekPlayer(w.start, false);
        });
        chips.appendChild(btn);

        if (isActive && scrollToActive) {
          requestAnimationFrame(() => {
            const listTop = $wordLinesList.getBoundingClientRect().top;
            const cardTop = li.getBoundingClientRect().top;
            const nextTop = $wordLinesList.scrollTop + (cardTop - listTop) - ($wordLinesList.clientHeight / 2) + (li.clientHeight / 2);
            $wordLinesList.scrollTo({ top: Math.max(0, nextTop), behavior: 'smooth' });
          });
        }
      });

      li.append(head, chips);
      $wordLinesList.appendChild(li);
    });
  }

  function stepActiveWord(delta) {
    if (!wordLines.length) return;
    let { lineIdx, wordIdx } = activeWordLoc;
    wordIdx += delta;
    while (lineIdx < wordLines.length && wordIdx >= (wordLines[lineIdx].words || []).length) {
      wordIdx -= (wordLines[lineIdx].words || []).length;
      lineIdx++;
    }
    while (lineIdx > 0 && wordIdx < 0) {
      lineIdx--;
      wordIdx += (wordLines[lineIdx].words || []).length;
    }
    lineIdx = Math.max(0, Math.min(wordLines.length - 1, lineIdx));
    const maxW = Math.max(0, ((wordLines[lineIdx] && wordLines[lineIdx].words) || []).length - 1);
    wordIdx = Math.max(0, Math.min(maxW, wordIdx));
    activeWordLoc = { lineIdx, wordIdx };
    renderWordLinesEditor(true);
  }

  function stampActiveWord() {
    if (!wordLines.length) return;
    const { lineIdx, wordIdx } = activeWordLoc;
    const line = wordLines[lineIdx];
    if (!line || !line.words || !line.words[wordIdx]) return;

    let now = 0;
    if (player && playerReady) {
      try { now = round2(Math.max(0, player.getCurrentTime() || 0)); } catch (_) {}
    }

    const curWord = line.words[wordIdx];
    const prevWord = wordIdx > 0 ? line.words[wordIdx - 1] : null;
    curWord.start = now;
    if (curWord.end <= now) curWord.end = round2(now + 0.45);
    if (wordIdx === 0) line.start = now;
    if (prevWord && now > prevWord.start) prevWord.end = now;
    wordSource = 'edWordSourceDraft';

    showStatus(tr('edWordStatusStamped', { word: curWord.text, ts: now.toFixed(2) }));
    stepActiveWord(1);
    saveDraft();
    refreshOutputs();
  }

  function nudgeActiveWord(deltaSec) {
    if (!wordLines.length) return;
    const { lineIdx, wordIdx } = activeWordLoc;
    const line = wordLines[lineIdx];
    if (!line || !line.words || !line.words[wordIdx]) return;
    const w = line.words[wordIdx];
    w.start = round2(Math.max(0, w.start + deltaSec));
    if (w.end <= w.start) w.end = round2(w.start + 0.35);
    if (wordIdx === 0) line.start = w.start;
    wordSource = 'edWordSourceDraft';
    renderWordLinesEditor(false);
    seekPlayer(w.start, false);
    saveDraft();
    refreshOutputs();
  }

  function hasWordLines(value) {
    return Array.isArray(value) && value.length > 0 && value.every((line) =>
      Number.isFinite(line?.start) && Number.isFinite(line.end) && Array.isArray(line.words)
      && line.words.every((word) =>
        typeof word?.text === 'string' && Number.isFinite(word.start) && Number.isFinite(word.end)),
    );
  }

  async function setTimecodeLayer(layer, { restoreWordFile = false } = {}) {
    if (layer === 'word' && viewTab === 'bulk') {
      setViewTab('lines');
    }
    timecodeLayer = layer === 'word' ? 'word' : 'sentence';
    $btnLayerSentence.setAttribute('aria-pressed', String(timecodeLayer === 'sentence'));
    $btnLayerWord.setAttribute('aria-pressed', String(timecodeLayer === 'word'));
    $sentenceLayer.hidden = timecodeLayer !== 'sentence';
    $wordLayer.hidden = timecodeLayer !== 'word';
    clearStatus();

    if (timecodeLayer === 'word') {
      const songId = $songIdInput.value;
      if (mode === 'edit' && $songSelect.value !== songId) return;
      const meta = SONGS.find((s) => s.id === songId);
      wordHasFile = Boolean(meta?.wordTiming);

      if (wordHasFile && (!wordLines.length || restoreWordFile)) {
        const version = songLoadVersion;
        let data;
        try {
          const res = await fetch(`songs-words/${songId}.json`, { cache: 'no-cache' });
          if (res.ok) data = await res.json();
        } catch (_) {}
        if (version !== songLoadVersion || songId !== $songIdInput.value || timecodeLayer !== 'word') return;
        if ((restoreWordFile || !wordLines.length) && data?.songId === songId && data.videoId === meta.videoId
            && data.lines?.length === originalSnapshot?.lines.length && hasWordLines(data.lines)) {
          wordLines = data.lines;
          wordSource = data.status === 'draft' ? 'edWordSourceEstimated' : 'edWordSourceFile';
          if (restoreWordFile) {
            activeWordLoc = { lineIdx: 0, wordIdx: 0 };
            saveDraft();
          }
        } else if (restoreWordFile) {
          showStatus(tr('loadError'), true);
        }
      }
      renderWordLinesEditor(false);
    }
    refreshOutputs();
  }

  function setViewTab(tab) {
    if (tab === 'bulk' && viewTab === 'lines') {
      $bulkTextarea.value = linesToBulkText(lines);
    } else if (tab === 'lines' && viewTab === 'bulk') {
      lines = parseBulkText($bulkTextarea.value);
      renderLinesEditor();
      saveDraft();
      refreshOutputs();
    }
    viewTab = tab;
    $btnTabLines.setAttribute('aria-pressed', String(tab === 'lines'));
    $btnTabBulk.setAttribute('aria-pressed', String(tab === 'bulk'));
    $linesList.hidden = tab !== 'lines';
    $bulkPane.hidden = tab !== 'bulk';
  }

  // ============================================================
  // YouTube Player Integration (CC auto-disabled)
  // ============================================================
  function getEmbedOrigin() {
    const { protocol, hostname, origin } = window.location;
    if (protocol !== 'http:' && protocol !== 'https:') return undefined;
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

  function loadPreviewVideo(videoId) {
    if (!videoId) return;
    ccClearedVideoId = null;
    if (player && playerReady) {
      try {
        player.cueVideoById(videoId);
        disableYouTubeCaptions();
      } catch (_) {}
      return;
    }
    pendingVideoId = videoId;
    if (ytApiReady && !player) {
      initPlayer(videoId);
    }
  }

  function initPlayer(videoId) {
    if (!window.YT || !window.YT.Player) {
      pendingVideoId = videoId;
      return;
    }
    const playerVars = {
      autoplay: 0,
      rel: 0,
      playsinline: 1,
      cc_load_policy: 0,
      iv_load_policy: 3,
    };
    const origin = getEmbedOrigin();
    if (origin) playerVars.origin = origin;

    player = new window.YT.Player('edPlayer', {
      width: '100%',
      height: '100%',
      videoId,
      playerVars,
      events: {
        onReady: () => {
          playerReady = true;
          disableYouTubeCaptions();
          if (pendingVideoId) {
            const vid = pendingVideoId;
            pendingVideoId = null;
            try {
              const cur = player.getVideoData && player.getVideoData().video_id;
              if (cur !== vid) player.cueVideoById(vid);
            } catch (_) {}
          }
          startPoll();
          updatePlayLabel();
        },
        onApiChange: () => {
          const vid = extractYouTubeId($youtubeInput.value);
          if (ccClearedVideoId !== vid) disableYouTubeCaptions();
        },
        onStateChange: (e) => {
          updatePlayLabel();
          const vid = extractYouTubeId($youtubeInput.value);
          if ((e.data === 1 || e.data === 3 || e.data === 5) && vid && ccClearedVideoId !== vid) {
            disableYouTubeCaptions();
            if (e.data === 1) {
              ccClearedVideoId = vid;
              window.setTimeout(disableYouTubeCaptions, 350);
            }
          }
          if (e.data === 1 || e.data === 5) {
            try {
              const dur = Math.round(player.getDuration() || 0);
              if (dur > 0 && (!$durationInput.value || Number($durationInput.value) === 0)) {
                $durationInput.value = String(dur);
                refreshOutputs();
              }
            } catch (_) {}
          }
        },
      },
    });
  }

  function startPoll() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = window.setInterval(() => {
      if (!player || !playerReady) return;
      try {
        const now = player.getCurrentTime();
        if (Number.isFinite(now)) {
          $videoTime.textContent = formatTime(now);
        }
        const dur = Math.round(player.getDuration() || 0);
        if (dur > 0 && (!$durationInput.value || Number($durationInput.value) === 0)) {
          $durationInput.value = String(dur);
          refreshOutputs();
        }
      } catch (_) {}
    }, 250);
  }

  function updatePlayLabel() {
    let playing = false;
    if (player && playerReady) {
      try { playing = player.getPlayerState() === 1; } catch (_) {}
    }
    $playLabel.textContent = playing ? tr('pause') : tr('play');
  }

  function seekPlayer(sec, play = false) {
    if (!player || !playerReady) return;
    try {
      player.seekTo(Math.max(0, sec), true);
      if (play && player.getPlayerState() !== 1) player.playVideo();
    } catch (_) {}
  }

  function getCurrentVideoSeconds() {
    if (!player || !playerReady) return 0;
    try {
      return Math.max(0, Math.round(player.getCurrentTime() || 0));
    } catch (_) {
      return 0;
    }
  }

  function stampRow(idx) {
    if (!lines.length) return;
    const target = Math.max(0, Math.min(lines.length - 1, idx));
    const now = getCurrentVideoSeconds();
    lines[target].start = now;
    const next = Math.min(lines.length - 1, target + 1);
    activeRowIndex = next;
    renderLinesEditor();
    setActiveRow(next, true);
    saveDraft();
    refreshOutputs();
    showStatus(tr('edStatusStamped', { idx: target + 1, ts: formatTime(now) }));
  }

  function nudgeActive(delta) {
    if (!lines.length) return;
    const updated = Math.max(0, (lines[activeRowIndex].start || 0) + delta);
    lines[activeRowIndex].start = updated;
    renderLinesEditor();
    setActiveRow(activeRowIndex, false);
    seekPlayer(updated, false);
    saveDraft();
    refreshOutputs();
  }

  window.onYouTubeIframeAPIReady = () => {
    ytApiReady = true;
    const vid = pendingVideoId || extractYouTubeId($youtubeInput.value);
    if (vid && !player) initPlayer(vid);
  };

  // ============================================================
  // Mode & Song Loading
  // ============================================================
  function populateSongSelect() {
    $songSelect.innerHTML = '';
    SONGS.forEach((s, idx) => {
      const opt = document.createElement('option');
      opt.value = s.id;
      opt.textContent = `${idx + 1}. ${s.title} — ${s.artist}`;
      $songSelect.appendChild(opt);
    });
  }

  async function loadExistingSong(songId, { ignoreDraft = false } = {}) {
    const meta = SONGS.find((s) => s.id === songId) || SONGS[0];
    if (!meta) return;
    const version = ++songLoadVersion;
    $songSelect.value = meta.id;
    clearStatus();

    try {
      const res = await fetch(`songs/${meta.id}.md`, { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      if (version !== songLoadVersion) return;
      const parsed = parseSongMd(text);
      const url = new URL(window.location.href);
      url.searchParams.delete('mode');
      url.searchParams.set('song', meta.id);
      window.history.replaceState(null, '', url);

      originalSnapshot = {
        youtube: parsed.front.videoId || meta.videoId,
        title: parsed.front.title || meta.title,
        artist: parsed.front.artist || meta.artist,
        coverArtists: window.PEHOEJI_PARSE_COVER_ARTISTS(parsed.front.coverArtists).join(', '),
        songId: meta.id,
        duration: String(parsed.front.duration || meta.duration || ''),
        lines: parsed.lines.length ? parsed.lines : [{ start: 0, poj: '' }],
      };

      const restored = !ignoreDraft && loadDraft();
      if (!restored) {
        $youtubeInput.value = originalSnapshot.youtube;
        $titleInput.value = originalSnapshot.title;
        $artistInput.value = originalSnapshot.artist;
        $coverArtistsInput.value = originalSnapshot.coverArtists;
        $songIdInput.value = originalSnapshot.songId;
        $durationInput.value = originalSnapshot.duration;
        lines = originalSnapshot.lines.map((l) => ({ ...l }));
        wordLines = [];
        $draftBadge.textContent = '';
      }

      activeRowIndex = 0;
      activeWordLoc = { lineIdx: 0, wordIdx: 0 };
      renderLinesEditor();
      if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
      if (timecodeLayer === 'word') {
        await setTimecodeLayer('word');
      } else {
        refreshOutputs();
      }
      if (version !== songLoadVersion) return;
      loadPreviewVideo(extractYouTubeId($youtubeInput.value));
    } catch (err) {
      console.error(err);
      if (version === songLoadVersion) showStatus(tr('loadError'), true);
    }
  }

  function setMode(nextMode, { targetSongId = null } = {}) {
    mode = nextMode === 'new' ? 'new' : 'edit';
    $btnModeEdit.setAttribute('aria-pressed', String(mode === 'edit'));
    $btnModeNew.setAttribute('aria-pressed', String(mode === 'new'));
    $songPickerWrap.hidden = mode !== 'edit';
    $youtubeInput.readOnly = mode === 'edit';
    $btnRevert.hidden = mode !== 'edit';
    clearStatus();

    if (mode === 'edit') {
      $songIdInput.value = '';
      refreshOutputs();
      const songId = targetSongId || $songSelect.value || (SONGS[0] && SONGS[0].id);
      loadExistingSong(songId);
    } else {
      songLoadVersion += 1;
      const url = new URL(window.location.href);
      url.searchParams.delete('song');
      url.searchParams.set('mode', 'new');
      window.history.replaceState(null, '', url);
      originalSnapshot = null;
      const restored = loadDraft();
      if (!restored) {
        $youtubeInput.value = '';
        $titleInput.value = '';
        $artistInput.value = '';
        $coverArtistsInput.value = '';
        $songIdInput.value = '';
        $durationInput.value = '';
        lines = [{ start: 0, poj: '' }];
        wordLines = [];
        $draftBadge.textContent = '';
      }
      activeRowIndex = 0;
      activeWordLoc = { lineIdx: 0, wordIdx: 0 };
      renderLinesEditor();
      if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
      if (timecodeLayer === 'word') {
        setTimecodeLayer('word');
      }
      updateNewSongId();
      const vid = extractYouTubeId($youtubeInput.value);
      if (vid) loadPreviewVideo(vid);
    }
  }

  // ============================================================
  // GitHub PR / Download / Issue Actions
  // ============================================================
  async function copyText(str) {
    try {
      await navigator.clipboard.writeText(str);
      return true;
    } catch (_) {
      return false;
    }
  }

  $btnPrimaryPr.addEventListener('click', async () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const v = getValidation();
    if (!v.ready) {
      showStatus(tr('edFixChecklistFirst'), true);
      return;
    }

    if (timecodeLayer === 'word') {
      const jsonStr = generateWordJson();
      await copyText(jsonStr);
      if (wordHasFile) {
        const editUrl = `https://github.com/${REPO}/edit/main/songs-words/${encodeURIComponent(v.songId)}.json`;
        window.open(editUrl, '_blank', 'noopener,noreferrer');
        showStatus(tr('edWordStatusCopiedEdit'));
      } else {
        const commitMsg = `Add word timecodes for ${$titleInput.value.trim()} (${v.songId})`;
        const base = `https://github.com/${REPO}/new/main/songs-words?filename=${encodeURIComponent(`${v.songId}.json`)}&message=${encodeURIComponent(commitMsg)}`;
        const fullUrl = `${base}&value=${encodeURIComponent(jsonStr)}`;
        window.open(fullUrl.length <= 7500 ? fullUrl : base, '_blank', 'noopener,noreferrer');
        showStatus(tr('edWordStatusOpenedNew'));
      }
      return;
    }

    const md = generateMarkdown();
    await copyText(md);

    if (mode === 'edit') {
      const editUrl = `https://github.com/${REPO}/edit/main/songs/${encodeURIComponent(v.songId)}.md`;
      window.open(editUrl, '_blank', 'noopener,noreferrer');
      showStatus(tr('edStatusCopiedEdit'));
    } else {
      const commitMsg = tr('edCommitMsgNew', { title: $titleInput.value.trim(), songId: v.songId });
      const base = `https://github.com/${REPO}/new/main/songs?filename=${encodeURIComponent(`${v.songId}.md`)}&message=${encodeURIComponent(commitMsg)}`;
      const fullUrl = `${base}&value=${encodeURIComponent(md)}`;
      window.open(fullUrl.length <= 7500 ? fullUrl : base, '_blank', 'noopener,noreferrer');
      showStatus(tr('edStatusOpenedNew'));
    }
  });

  $btnCopyMd.addEventListener('click', async () => {
    if (viewTab === 'bulk') setViewTab('lines');
    if (timecodeLayer === 'word') {
      await copyText(generateWordJson());
      showStatus(tr('edWordStatusCopied'));
      return;
    }
    const md = generateMarkdown();
    await copyText(md);
    showStatus(tr('edStatusCopiedMd'));
  });

  $btnDownloadMd.addEventListener('click', () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const songId = $songIdInput.value || 'taigi-song';
    const isWord = timecodeLayer === 'word';
    const content = isWord ? generateWordJson() : generateMarkdown();
    const mime = isWord ? 'application/json;charset=utf-8' : 'text/markdown;charset=utf-8';
    const ext = isWord ? 'json' : 'md';
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${songId}.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  $btnSubmitIssue.addEventListener('click', async () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const v = getValidation();
    if (!v.ready) {
      showStatus(tr('edFixChecklistFirst'), true);
      return;
    }
    const titleStr = $titleInput.value.trim();
    let issueTitle;
    let body;
    if (timecodeLayer === 'word') {
      const jsonStr = generateWordJson().trim();
      issueTitle = `[Word Timecodes] ${titleStr} (${v.songId})`;
      body = [
        `### Word timecode data \`songs-words/${v.songId}.json\``,
        '',
        '```json',
        jsonStr,
        '```',
      ].join('\n');
    } else {
      const md = generateMarkdown();
      issueTitle = mode === 'edit'
        ? `[Edit Song] ${titleStr} (${v.songId})`
        : `[New Song] ${titleStr} (${v.songId})`;
      const parts = [
        mode === 'edit' ? `### Update \`songs/${v.songId}.md\`` : `### New song \`songs/${v.songId}.md\``,
        '',
      ];
      if (mode === 'new') {
        parts.push('#### `js/songs-catalog.js` entry', '```js', generateCatalogSnippet(), '```', '');
      }
      parts.push('#### Markdown file', '```markdown', md.trim(), '```');
      body = parts.join('\n');
    }
    await copyText(body);

    const issueUrl = `https://github.com/${REPO}/issues/new?title=${encodeURIComponent(issueTitle)}&body=${encodeURIComponent(body.length <= 5500 ? body : '(File content copied to your clipboard — please paste here!)')}`;
    window.open(issueUrl, '_blank', 'noopener,noreferrer');
  });

  $btnCopyCatalog.addEventListener('click', async () => {
    await copyText(generateCatalogSnippet());
    showStatus(tr('edStatusCopiedCatalog'));
  });

  // ============================================================
  // Event Listeners
  // ============================================================
  $btnModeEdit.addEventListener('click', () => setMode('edit'));
  $btnModeNew.addEventListener('click', () => setMode('new'));
  $songSelect.addEventListener('change', () => loadExistingSong($songSelect.value));

  $btnLoadVideo.addEventListener('click', () => {
    const id = extractYouTubeId($youtubeInput.value);
    if (!id) {
      showStatus(tr('edInvalidYoutube'), true);
      return;
    }
    clearStatus();
    loadPreviewVideo(id);
    saveDraft();
    refreshOutputs();
  });

  $youtubeInput.addEventListener('input', () => {
    if (mode === 'new') updateNewSongId();
    else refreshOutputs();
    saveDraft();
  });

  [$titleInput, $artistInput, $coverArtistsInput, $durationInput].forEach((input) => {
    input.addEventListener('input', () => {
      saveDraft();
      refreshOutputs();
    });
  });

  $btnPlayPause.addEventListener('click', () => {
    if (!player || !playerReady) return;
    try {
      if (player.getPlayerState() === 1) player.pauseVideo();
      else player.playVideo();
    } catch (_) {}
  });

  $btnStampActive.addEventListener('click', () => {
    if (timecodeLayer === 'word') stampActiveWord();
    else stampRow(activeRowIndex);
  });
  $btnNudgeBack.addEventListener('click', () => {
    if (timecodeLayer === 'word') nudgeActiveWord(-0.1);
    else nudgeActive(-1);
  });
  $btnNudgeFwd.addEventListener('click', () => {
    if (timecodeLayer === 'word') nudgeActiveWord(0.1);
    else nudgeActive(1);
  });

  $btnLayerSentence.addEventListener('click', () => setTimecodeLayer('sentence'));
  $btnLayerWord.addEventListener('click', () => setTimecodeLayer('word'));
  $btnWordPrev.addEventListener('click', () => stepActiveWord(-1));
  $btnWordNext.addEventListener('click', () => stepActiveWord(1));
  $btnWordRestore.addEventListener('click', () => setTimecodeLayer('word', { restoreWordFile: true }));
  $btnWordSeedAuto.addEventListener('click', () => {
    seedWordLinesFromSentences();
    wordSource = 'edWordSourceDraft';
    renderWordLinesEditor(false);
    saveDraft();
    refreshOutputs();
  });

  $btnTabLines.addEventListener('click', () => setViewTab('lines'));
  $btnTabBulk.addEventListener('click', () => setViewTab('bulk'));
  $btnBulkApply.addEventListener('click', () => setViewTab('lines'));

  $btnAddLine.addEventListener('click', () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const lastStart = lines.length ? lines[lines.length - 1].start : 0;
    lines.push({ start: lastStart, poj: '' });
    activeRowIndex = lines.length - 1;
    renderLinesEditor();
    setActiveRow(activeRowIndex, true);
    saveDraft();
    refreshOutputs();
    const lastInput = $linesList.children[activeRowIndex]?.querySelector('.ed-poj-input');
    if (lastInput) lastInput.focus();
  });

  $btnAutoCap.addEventListener('click', () => {
    if (viewTab === 'bulk') lines = parseBulkText($bulkTextarea.value);
    lines = lines.map((l) => ({ ...l, poj: capitalizePojLine(l.poj.trim()) }));
    if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
    else renderLinesEditor();
    saveDraft();
    refreshOutputs();
    showStatus(tr('edStatusCapped'));
  });

  $btnSortTime.addEventListener('click', () => {
    if (viewTab === 'bulk') lines = parseBulkText($bulkTextarea.value);
    lines.sort((a, b) => a.start - b.start);
    if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
    else renderLinesEditor();
    saveDraft();
    refreshOutputs();
    showStatus(tr('edStatusSorted'));
  });

  $btnRevert.addEventListener('click', () => {
    if (mode !== 'edit' || !originalSnapshot) return;
    clearDraft();
    loadExistingSong($songSelect.value, { ignoreDraft: true }).then(() => {
      showStatus(tr('edStatusReverted'));
    });
  });

  $btnClearDraft.addEventListener('click', () => {
    clearDraft();
    if (mode === 'edit') {
      loadExistingSong($songSelect.value, { ignoreDraft: true });
    } else {
      $youtubeInput.value = '';
      $titleInput.value = '';
      $artistInput.value = '';
      $coverArtistsInput.value = '';
      $songIdInput.value = '';
      $durationInput.value = '';
      lines = [{ start: 0, poj: '' }];
      wordLines = [];
      renderLinesEditor();
      if (timecodeLayer === 'word') renderWordLinesEditor(false);
      if (viewTab === 'bulk') $bulkTextarea.value = '';
      refreshOutputs();
    }
    showStatus(tr('edStatusCleared'));
  });

  document.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target.isContentEditable) return;
    if (document.querySelector('dialog[open]')) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    if (e.key === 't' || e.key === 'T') {
      e.preventDefault();
      if (timecodeLayer === 'word') stampActiveWord();
      else stampRow(activeRowIndex);
    } else if (e.key === ' ' && tag !== 'BUTTON' && tag !== 'A') {
      e.preventDefault();
      $btnPlayPause.click();
    }
  });

  if (window.PehoejiI18n) {
    window.PehoejiI18n.onChange(() => {
      renderLinesEditor();
      if (timecodeLayer === 'word') {
        renderWordLinesEditor(false);
      }
      updatePlayLabel();
      refreshOutputs();
    });
  }

  // ============================================================
  // Boot
  // ============================================================
  function boot() {
    populateSongSelect();
    const params = new URLSearchParams(window.location.search);
    const paramMode = params.get('mode');
    const paramSong = params.get('song');

    if (paramMode === 'new') {
      setMode('new');
    } else if (paramSong && SONGS.some((s) => s.id === paramSong)) {
      setMode('edit', { targetSongId: paramSong });
    } else {
      setMode('edit');
    }

    const ytScript = document.createElement('script');
    ytScript.src = 'https://www.youtube.com/iframe_api';
    ytScript.async = true;
    document.head.appendChild(ytScript);
  }

  boot();
})();
