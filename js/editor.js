/* ============================================================
   Pehoeji Koasu — Add / Edit Song PR Studio (editor.js)
   Dual-pane Sync Deck + 3-Layer Workbench (Sentence / Syllable / Word)
   ============================================================ */
(() => {
  const SONGS = window.PEHOEJI_SONGS || [];
  const REPO = window.PEHOEJI_REPO || 'PehoejiKesi/PehoejiKoasu';
  const TOKEN_RE = /[\p{L}\p{M}\p{N}]+/gu;

  const tr = (key, params) => (window.PehoejiI18n ? window.PehoejiI18n.t(key, params) : key);
  const bindText = (el, key, params) => {
    if (!el) return;
    if (window.PehoejiI18n) window.PehoejiI18n.bind(el, key, params);
    else el.textContent = tr(key, params);
  };
  const bindAttr = (el, attrType, key, params) => {
    if (!el) return;
    if (window.PehoejiI18n) window.PehoejiI18n.bindAttr(el, attrType, key, params);
    else {
      const attr = attrType === 'aria' ? 'aria-label' : attrType === 'title' ? 'title' : 'placeholder';
      el.setAttribute(attr, tr(key, params));
    }
  };
  const releaseI18n = (el) => {
    if (el && window.PehoejiI18n) window.PehoejiI18n.release(el);
  };

  // ============================================================
  // State
  // ============================================================
  let mode = 'edit'; // 'edit' | 'new'
  const EDITOR_LAYER_KEY = 'poj-editor-layer';
  const EDITOR_TAB_KEY = 'poj-editor-tab';
  function getStoredLayer() {
    try {
      const v = localStorage.getItem(EDITOR_LAYER_KEY);
      return v === 'word' || v === 'syllable' ? v : 'sentence';
    } catch (_) { return 'sentence'; }
  }
  function getStoredTab() {
    try { return localStorage.getItem(EDITOR_TAB_KEY) === 'bulk' ? 'bulk' : 'lines'; } catch (_) { return 'lines'; }
  }
  let timecodeLayer = getStoredLayer(); // 'sentence' | 'syllable' | 'word'
  let viewTab = timecodeLayer === 'sentence' ? getStoredTab() : 'lines'; // 'lines' | 'bulk'
  let metaExpanded = false;
  let activeRowIndex = 0;
  let lines = [{ start: 0, poj: '' }];

  let syllableLines = []; // [{ text, source?, syllables: [{ text, start, end, rests? }] }]
  let syllableHasFile = false;
  let syllableSource = 'edSyllableSourceSeeded';
  let syllableStatus = 'draft'; // 'draft' | 'reviewed'
  let activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };

  let wordLines = []; // [{ start, end, words: [{ text, start, end }] }]
  let wordHasFile = false;
  let wordSource = 'edWordSourceSeeded';
  let activeWordLoc = { lineIdx: 0, wordIdx: 0 };

  let songLoadVersion = 0;
  let originalSnapshot = null;
  let pickerHighlightedIdx = 0;
  let pickerFiltered = [];
  let ytAutoDebounce = null;
  let oembedSuggest = null;
  let oembedAbort = null;
  let deckOutOfView = false;

  // YouTube player state
  let ytApiReady = false;
  let player = null;
  let playerReady = false;
  let pendingVideoId = null;
  let loadedVideoId = '';
  let ccClearedVideoId = null;
  let pollTimer = null;
  let pollIntervalMs = 250;
  let isScrubbing = false;
  let detectedVideoDuration = 0;
  let lastPlayerError = null;
  let currentPlaybackRate = 1;

  // ============================================================
  // DOM Refs
  // ============================================================
  const $btnModeEdit = document.getElementById('btnModeEdit');
  const $btnModeNew = document.getElementById('btnModeNew');
  const $songPickerWrap = document.getElementById('edSongPickerWrap');
  const $btnOpenSongPicker = document.getElementById('btnOpenSongPicker');
  const $currentSongNum = document.getElementById('edCurrentSongNum');
  const $currentSongTitle = document.getElementById('edCurrentSongTitle');
  const $currentSongArtist = document.getElementById('edCurrentSongArtist');
  const $currentSongDur = document.getElementById('edCurrentSongDur');
  const $pickerHintBadge = document.getElementById('edPickerHintBadge');
  const $songSelect = document.getElementById('edSongSelect');
  const $linkOpenInPlayer = document.getElementById('linkOpenInPlayer');
  const $newModeBanner = document.getElementById('edNewModeBanner');
  const $newPathPreview = document.getElementById('edNewPathPreview');

  const $draftBadge = document.getElementById('edDraftBadge');
  const $btnJumpPublish = document.getElementById('btnJumpPublish');
  const $btnRevert = document.getElementById('btnEdRevert');
  const $btnClearDraft = document.getElementById('btnEdClearDraft');

  const $songPickerDialog = document.getElementById('songPickerDialog');
  const $songPickerSearch = document.getElementById('edSongPickerSearch');
  const $btnClearSongPickerSearch = document.getElementById('btnClearSongPickerSearch');
  const $songPickerCount = document.getElementById('edSongPickerCount');
  const $songPickerList = document.getElementById('edSongPickerList');

  const $syncDeck = document.getElementById('edSyncDeck');
  const $playerEmpty = document.getElementById('edPlayerEmpty');
  const $btnFocusYoutubeInput = document.getElementById('btnFocusYoutubeInput');
  const $playerFallback = document.getElementById('edPlayerFallback');
  const $playerFallbackMsg = document.getElementById('edPlayerFallbackMsg');
  const $playerFallbackLink = document.getElementById('edPlayerFallbackLink');
  const $videoTime = document.getElementById('edVideoTime');
  const $videoDuration = document.getElementById('edVideoDuration');
  const $seekSlider = document.getElementById('edSeekSlider');
  const $scrubberTicks = document.getElementById('edScrubberTicks');
  const $transportToolbar = document.getElementById('edTransportToolbar');
  const $btnPlayPause = document.getElementById('btnEdPlayPause');
  const $edIconPlay = document.getElementById('edIconPlay');
  const $edIconPause = document.getElementById('edIconPause');
  const $playLabel = document.getElementById('edPlayLabel');
  const $btnRewind3 = document.getElementById('btnEdRewind3');
  const $btnReplayCue = document.getElementById('btnEdReplayCue');
  const $speedButtons = Array.from(document.querySelectorAll('[data-ed-speed]'));

  const $liveNowBadge = document.getElementById('edLiveNowBadge');
  const $liveNowPoj = document.getElementById('edLiveNowPoj');
  const $stampTargetTag = document.getElementById('edStampTargetTag');
  const $stampTargetPoj = document.getElementById('edStampTargetPoj');
  const $btnStampActive = document.getElementById('btnEdStampActive');
  const $stampBtnLabel = document.getElementById('edStampBtnLabel');
  const $stampClock = document.getElementById('edStampClock');
  const $btnPrevCue = document.getElementById('btnEdPrevCue');
  const $btnNextCue = document.getElementById('btnEdNextCue');
  const $btnNudgeBack = document.getElementById('btnEdNudgeBack');
  const $btnNudgeFwd = document.getElementById('btnEdNudgeFwd');

  const $metaSummary = document.getElementById('edMetaSummary');
  const $btnToggleMeta = document.getElementById('btnToggleMeta');
  const $metaToggleLabel = document.getElementById('edMetaToggleLabel');
  const $metaBody = document.getElementById('edMetaBody');
  const $youtubeInput = document.getElementById('edYoutubeInput');
  const $btnLoadVideo = document.getElementById('btnEdLoadVideo');
  const $ytSuggestBar = document.getElementById('edYtSuggestBar');
  const $ytSuggestText = document.getElementById('edYtSuggestText');
  const $btnApplyYtSuggest = document.getElementById('btnApplyYtSuggest');
  const $titleInput = document.getElementById('edTitleInput');
  const $artistInput = document.getElementById('edArtistInput');
  const $artistChips = document.getElementById('edArtistChips');
  const $coverArtistsInput = document.getElementById('edCoverArtistsInput');
  const $coverArtistChips = document.getElementById('edCoverArtistChips');
  const $songIdInput = document.getElementById('edSongIdInput');
  const $durationInput = document.getElementById('edDurationInput');

  const $lyricStats = document.getElementById('edLyricStats');
  const $btnLayerSentence = document.getElementById('btnLayerSentence');
  const $btnLayerSyllable = document.getElementById('btnLayerSyllable');
  const $btnLayerWord = document.getElementById('btnLayerWord');
  const $sentenceLayer = document.getElementById('edSentenceLayer');
  const $syllableLayer = document.getElementById('edSyllableLayer');
  const $wordLayer = document.getElementById('edWordLayer');

  const $btnAddLine = document.getElementById('btnEdAddLine');
  const $btnAutoCap = document.getElementById('btnEdAutoCap');
  const $btnSortTime = document.getElementById('btnEdSortTime');
  const $btnShiftBack = document.getElementById('btnEdShiftBack');
  const $btnShiftFwd = document.getElementById('btnEdShiftFwd');
  const $btnTabLines = document.getElementById('btnTabLines');
  const $btnTabBulk = document.getElementById('btnTabBulk');
  const $linesList = document.getElementById('edLinesList');
  const $bulkPane = document.getElementById('edBulkPane');
  const $bulkTextarea = document.getElementById('edBulkTextarea');
  const $btnBulkApply = document.getElementById('btnEdBulkApply');

  const $btnSyllablePrev = document.getElementById('btnSyllablePrev');
  const $btnSyllableNext = document.getElementById('btnSyllableNext');
  const $btnSyllableSeedAuto = document.getElementById('btnSyllableSeedAuto');
  const $btnSyllableRestore = document.getElementById('btnSyllableRestore');
  const $btnSyllableStatusToggle = document.getElementById('btnSyllableStatusToggle');
  const $syllableSourceNote = document.getElementById('edSyllableSourceNote');
  const $syllableLinesList = document.getElementById('edSyllableLinesList');

  const $btnWordPrev = document.getElementById('btnWordPrev');
  const $btnWordNext = document.getElementById('btnWordNext');
  const $btnWordFromSyllables = document.getElementById('btnWordFromSyllables');
  const $btnWordSeedAuto = document.getElementById('btnWordSeedAuto');
  const $btnWordRestore = document.getElementById('btnWordRestore');
  const $wordSourceNote = document.getElementById('edWordSourceNote');
  const $wordLinesList = document.getElementById('edWordLinesList');

  const $publishCard = document.getElementById('edPublishCard');
  const $targetFileBadge = document.getElementById('edTargetFileBadge');
  const $readinessBadge = document.getElementById('edReadinessBadge');
  const $checklist = document.getElementById('edChecklist');
  const $statusBanner = document.getElementById('edStatusBanner');
  const $btnPrimaryPr = document.getElementById('btnPrimaryPr');
  const $primaryPrLabel = document.getElementById('edPrimaryPrLabel');
  const $btnCopyMd = document.getElementById('btnCopyMd');
  const $btnDownloadMd = document.getElementById('btnDownloadMd');
  const $btnSubmitIssue = document.getElementById('btnSubmitIssue');
  const $catalogBox = document.getElementById('edCatalogBox');
  const $syllableCatalogBox = document.getElementById('edSyllableCatalogBox');
  const $wordCatalogBox = document.getElementById('edWordCatalogBox');
  const $catalogSnippet = document.getElementById('edCatalogSnippet');
  const $btnCopyCatalog = document.getElementById('btnCopyCatalog');
  const $previewSummary = document.getElementById('edPreviewSummary');
  const $mdPreview = document.getElementById('edMdPreview');

  const $mobileDock = document.getElementById('edMobileDock');
  const $btnDockPlayPause = document.getElementById('btnDockPlayPause');
  const $edDockIconPlay = document.getElementById('edDockIconPlay');
  const $edDockIconPause = document.getElementById('edDockIconPause');
  const $edDockTime = document.getElementById('edDockTime');
  const $btnDockStamp = document.getElementById('btnDockStamp');
  const $btnDockNudgeBack = document.getElementById('btnDockNudgeBack');
  const $btnDockNudgeFwd = document.getElementById('btnDockNudgeFwd');
  const $btnDockTop = document.getElementById('btnDockTop');

  // ============================================================
  // Formatting, Normalization & Parsing Helpers
  // ============================================================
  function round2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
  }

  function round3(n) {
    return Math.round((Number(n) || 0) * 1000) / 1000;
  }

  function formatTime(sec) {
    const n = Math.max(0, Math.round(Number(sec) || 0));
    const m = Math.floor(n / 60);
    const s = n % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  }

  function parseTime(str) {
    const raw = String(str || '').trim();
    if (!raw) return null;
    if (/^\d+$/.test(raw)) {
      const secs = parseInt(raw, 10);
      return Number.isFinite(secs) ? secs : null;
    }
    const m = raw.match(/^(\d+):(\d{1,2})$/);
    if (!m) return null;
    const mins = parseInt(m[1], 10);
    const secs = parseInt(m[2], 10);
    if (secs >= 60) return null;
    return mins * 60 + secs;
  }

  function normalizeSearch(s) {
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

  function capitalizePojLine(line) {
    if (!line) return '';
    return line.replace(/(\p{L}\p{Mn}*)/u, (cluster) => {
      const nfd = cluster.normalize('NFD');
      return (nfd[0].toUpperCase() + nfd.slice(1)).normalize('NFC');
    });
  }

  function extractTokens(text) {
    return [...String(text || '').matchAll(TOKEN_RE)].map((m) => m[0].normalize('NFC'));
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

  function splitOriginalArtists(credit) {
    return [...new Set(
      String(credit || '')
        .split(/[,，、]|\s+[&+]\s+/)
        .map((name) => name.trim().normalize('NFC'))
        .filter(Boolean),
    )];
  }

  function parseCoverArtistsInput(raw) {
    return [...new Set(
      String(raw || '')
        .split(/[,，、]/)
        .map((name) => name.trim().normalize('NFC'))
        .filter(Boolean),
    )];
  }

  function renderParsedChips(container, names) {
    if (!container) return;
    container.replaceChildren();
    container.hidden = !names.length;
    names.forEach((name) => {
      const chip = document.createElement('span');
      chip.className = 'ed-parsed-chip';
      chip.textContent = name;
      container.appendChild(chip);
    });
  }

  function generateMarkdown() {
    const videoId = extractYouTubeId($youtubeInput.value);
    const title = $titleInput.value.trim();
    const artist = $artistInput.value.trim().normalize('NFC');
    const coverArtists = parseCoverArtistsInput($coverArtistsInput.value);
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

  function generateCatalogSnippet() {
    const videoId = extractYouTubeId($youtubeInput.value);
    const songId = $songIdInput.value;
    const title = $titleInput.value.trim().replace(/'/g, "\\'");
    const artist = $artistInput.value.trim().replace(/'/g, "\\'");
    const duration = Math.max(0, Math.round(Number($durationInput.value) || 0));
    return `  { id: '${songId}', videoId: '${videoId}', title: '${title}', artist: '${artist}', duration: ${duration} },`;
  }

  // ============================================================
  // Syllable & Word Timing Data Builders / Validators
  // ============================================================
  function hasSyllableLines(value) {
    return Array.isArray(value) && value.length > 0 && value.every((line) =>
      typeof line?.text === 'string' && Array.isArray(line.syllables)
      && line.syllables.every((unit) =>
        typeof unit?.text === 'string' && Number.isFinite(unit.start) && Number.isFinite(unit.end)
        && unit.start >= 0 && unit.end > unit.start));
  }

  function hasWordLines(value) {
    return Array.isArray(value) && value.length > 0 && value.every((line) =>
      Number.isFinite(line?.start) && Number.isFinite(line.end) && Array.isArray(line.words)
      && line.words.every((word) =>
        typeof word?.text === 'string' && Number.isFinite(word.start) && Number.isFinite(word.end)));
  }

  function enforceSyllableMonotonicity(list) {
    let prevEnd = 0;
    list.forEach((line) => {
      (line.syllables || []).forEach((unit) => {
        unit.start = round3(Math.max(prevEnd, unit.start));
        unit.end = round3(unit.end > unit.start ? unit.end : unit.start + 0.05);
        if (Array.isArray(unit.rests)) {
          let lastRest = unit.start;
          const validRests = [];
          for (const rest of unit.rests) {
            if (Number.isFinite(rest?.start) && Number.isFinite(rest.end)
              && lastRest < rest.start && rest.start < rest.end && rest.end < unit.end) {
              validRests.push({ start: round3(rest.start), end: round3(rest.end) });
              lastRest = rest.end;
            }
          }
          if (validRests.length) unit.rests = validRests;
          else delete unit.rests;
        }
        prevEnd = unit.end;
      });
    });
  }

  function buildEstimatedSyllableLine(cleanLine, nextLine, songDur, minStart) {
    const text = cleanLine.poj.trim();
    const tokens = extractTokens(text);
    const baseStart = Math.max(minStart, Number(cleanLine.start) || 0);
    const rawEnd = (nextLine && nextLine.start > baseStart)
      ? nextLine.start
      : Math.max(baseStart + 2.5, songDur || baseStart + 4.5);
    const totalTokens = Math.max(1, tokens.length);
    const span = Math.max(totalTokens * 0.2, Math.min(rawEnd - baseStart, Math.max(2.2, totalTokens * 0.45)));
    const step = span / totalTokens;

    let cursor = baseStart;
    const syllables = tokens.map((tok) => {
      const start = round3(cursor);
      const end = round3(Math.max(start + 0.08, cursor + step));
      cursor = end;
      return { text: tok, start, end };
    });
    return {
      text,
      source: 'estimated-from-sentences',
      syllables,
    };
  }

  function syncSyllableLinesWithSentences({ forceSeed = false } = {}) {
    const clean = lines.filter((l) => l.poj.trim());
    const songDur = Math.max(0, Number($durationInput.value) || 0);
    const existing = forceSeed ? [] : syllableLines;

    let prevEnd = 0;
    const synced = clean.map((l, idx) => {
      const text = l.poj.trim();
      const tokens = extractTokens(text);
      const cand = existing[idx];
      const candTokens = (cand && Array.isArray(cand.syllables))
        ? cand.syllables.map((s) => String(s.text || '').normalize('NFC'))
        : [];
      const matches = !forceSeed && tokens.length > 0 && candTokens.length === tokens.length
        && tokens.every((tok, k) => tok.normalize('NFC') === candTokens[k]);

      let nextLineObj;
      if (matches) {
        nextLineObj = {
          ...cand,
          text,
          syllables: cand.syllables.map((u, k) => ({
            ...u,
            text: tokens[k],
            start: round3(u.start),
            end: round3(u.end),
          })),
        };
      } else {
        nextLineObj = buildEstimatedSyllableLine(l, clean[idx + 1], songDur, prevEnd);
      }

      if (nextLineObj.syllables.length) {
        const last = nextLineObj.syllables[nextLineObj.syllables.length - 1];
        prevEnd = Math.max(prevEnd, last.end);
      }
      return nextLineObj;
    });

    enforceSyllableMonotonicity(synced);
    syllableLines = synced;
    if (forceSeed) {
      syllableSource = 'edSyllableSourceSeeded';
      syllableStatus = 'draft';
      activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };
    } else {
      clampActiveSyllableLoc();
    }
  }

  function clampActiveSyllableLoc() {
    if (!syllableLines.length) {
      activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };
      return;
    }
    const lineIdx = Math.max(0, Math.min(syllableLines.length - 1, activeSyllableLoc.lineIdx));
    const maxS = Math.max(0, (syllableLines[lineIdx]?.syllables?.length || 1) - 1);
    const sylIdx = Math.max(0, Math.min(maxS, activeSyllableLoc.sylIdx));
    activeSyllableLoc = { lineIdx, sylIdx };
  }

  function isSyllableTimingValid() {
    const clean = lines.filter((l) => l.poj.trim());
    if (!clean.length || syllableLines.length !== clean.length) return false;
    let previousEnd = 0;
    for (let i = 0; i < clean.length; i++) {
      const sylLine = syllableLines[i];
      const expectedText = capitalizePojLine(clean[i].poj.trim()).normalize('NFC');
      if (!sylLine || typeof sylLine.text !== 'string') return false;
      if (capitalizePojLine(sylLine.text).normalize('NFC') !== expectedText) return false;
      const expectedTokens = extractTokens(expectedText);
      const sourceTokens = extractTokens(sylLine.text);
      if (!expectedTokens.length || !Array.isArray(sylLine.syllables)
        || sylLine.syllables.length !== expectedTokens.length) return false;
      for (let j = 0; j < sylLine.syllables.length; j++) {
        const u = sylLine.syllables[j];
        if (!u || typeof u.text !== 'string'
          || u.text.normalize('NFC') !== sourceTokens[j]?.normalize('NFC')
          || !Number.isFinite(u.start) || !Number.isFinite(u.end)
          || u.start < previousEnd || u.end <= u.start) return false;
        previousEnd = u.end;
      }
    }
    return true;
  }

  function countSyllableTokens() {
    return syllableLines.reduce((sum, l) => sum + (l.syllables ? l.syllables.length : 0), 0);
  }

  function generateSyllableJson() {
    const songId = $songIdInput.value;
    const videoId = extractYouTubeId($youtubeInput.value);
    return `${JSON.stringify({
      songId,
      videoId,
      mode: 'syllable',
      status: syllableStatus,
      lines: syllableLines,
    }, null, 2)}\n`;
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
        const syl = Math.max(1, extractTokens(w).length);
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

  function syncWordLinesWithSentences() {
    const clean = lines.filter((l) => l.poj.trim());
    if (!clean.length) {
      wordLines = [];
      activeWordLoc = { lineIdx: 0, wordIdx: 0 };
      return;
    }
    if (!wordLines.length || wordLines.length !== clean.length) {
      seedWordLinesFromSentences();
      return;
    }
    const matchesAll = clean.every((l, idx) => {
      const rawWords = l.poj.trim().split(/\s+/).filter(Boolean);
      const wLine = wordLines[idx];
      return wLine && Array.isArray(wLine.words) && wLine.words.length === rawWords.length
        && rawWords.every((t, wi) => t.normalize('NFC') === String(wLine.words[wi]?.text || '').normalize('NFC'));
    });
    if (!matchesAll) {
      seedWordLinesFromSentences();
    } else {
      const lineIdx = Math.max(0, Math.min(wordLines.length - 1, activeWordLoc.lineIdx));
      const maxW = Math.max(0, (wordLines[lineIdx]?.words?.length || 1) - 1);
      activeWordLoc = { lineIdx, wordIdx: Math.max(0, Math.min(maxW, activeWordLoc.wordIdx)) };
    }
  }

  async function deriveWordLinesFromSyllables() {
    const songId = $songIdInput.value;
    const meta = SONGS.find((s) => s.id === songId);
    if (!syllableLines.length && meta?.syllableTiming) {
      try {
        const res = await fetch(`songs-syllables/${songId}.json`, { cache: 'no-cache' });
        if (res.ok) {
          const data = await res.json();
          if (data?.songId === songId && hasSyllableLines(data.lines)) {
            syllableLines = data.lines;
            syllableStatus = data.status === 'reviewed' ? 'reviewed' : 'draft';
          }
        }
      } catch (_) {}
    }
    syncSyllableLinesWithSentences();

    const clean = lines.filter((l) => l.poj.trim());
    wordLines = clean.map((l, idx) => {
      const syls = syllableLines[idx]?.syllables || [];
      const rawWords = l.poj.trim().split(/\s+/).filter(Boolean);
      let cursor = 0;
      const words = rawWords.map((text) => {
        const tokenCount = extractTokens(text).length;
        if (tokenCount > 0 && cursor + tokenCount <= syls.length) {
          const first = syls[cursor];
          const last = syls[cursor + tokenCount - 1];
          cursor += tokenCount;
          return { text, start: round2(first.start), end: round2(last.end) };
        }
        const fallbackStart = syls[Math.min(cursor, syls.length - 1)]?.start ?? l.start;
        return { text, start: round2(fallbackStart), end: round2(fallbackStart + 0.4) };
      });
      const lineStart = words.length ? words[0].start : round2(l.start);
      const lineEnd = words.length ? words[words.length - 1].end : round2(l.start + 1);
      return { start: lineStart, end: lineEnd, words };
    });
    wordSource = 'edWordSourceDraft';
    activeWordLoc = { lineIdx: 0, wordIdx: 0 };
    renderWordLinesEditor(false);
    saveDraft();
    refreshOutputs();
    showStatus(tr('edWordStatusDerived'));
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

    const prefix = 'poj-editor-draft:edit:';
    const videoId = extractYouTubeId(originalSnapshot?.youtube);
    for (const oldKey of Object.keys(localStorage)) {
      if (!oldKey.startsWith(prefix) || oldKey.startsWith(`${prefix}yt-`)) continue;
      const draft = localStorage.getItem(oldKey);
      let parsed;
      try { parsed = JSON.parse(draft); } catch (_) { continue; }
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
        syllableLines: syllableSource === 'edSyllableSourceDraft' ? syllableLines : [],
        syllableStatus,
        wordLines: wordSource === 'edWordSourceDraft' ? wordLines : [],
      };
      localStorage.setItem(draftKey(), JSON.stringify(payload));
      bindText($draftBadge, 'edDraftSaved');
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
      $songIdInput.value = mode === 'edit' ? originalSnapshot.songId : youtubeSongId(extractYouTubeId($youtubeInput.value));
      $durationInput.value = mode === 'edit' ? (originalSnapshot.duration || d.duration || '') : (d.duration || '');
      lines = Array.isArray(d.lines) && d.lines.length ? d.lines : [{ start: 0, poj: '' }];
      syllableLines = hasSyllableLines(d.syllableLines) ? d.syllableLines : [];
      syllableSource = syllableLines.length ? 'edSyllableSourceDraft' : 'edSyllableSourceSeeded';
      syllableStatus = d.syllableStatus === 'reviewed' ? 'reviewed' : 'draft';
      wordLines = hasWordLines(d.wordLines) ? d.wordLines : [];
      wordSource = wordLines.length ? 'edWordSourceDraft' : 'edWordSourceSeeded';
      bindText($draftBadge, 'edDraftRestored');
      return true;
    } catch (_) {
      return false;
    }
  }

  function clearDraft() {
    try { localStorage.removeItem(draftKey()); } catch (_) {}
    releaseI18n($draftBadge);
    $draftBadge.textContent = '';
  }

  // ============================================================
  // Status Banner, Metadata Summary & Validation
  // ============================================================
  function showStatus(msg, isError = false) {
    $statusBanner.textContent = msg;
    $statusBanner.classList.toggle('is-error', isError);
    $statusBanner.hidden = false;
  }

  function clearStatus() {
    $statusBanner.hidden = true;
  }

  function setMetaExpanded(expanded) {
    metaExpanded = Boolean(expanded);
    $btnToggleMeta.setAttribute('aria-expanded', String(metaExpanded));
    $metaBody.hidden = !metaExpanded;
    bindText($metaToggleLabel, metaExpanded ? 'edMetaCollapseToggle' : 'edMetaEditToggle');
  }

  function renderMetaSummary() {
    $metaSummary.replaceChildren();
    const title = $titleInput.value.trim();
    const artists = splitOriginalArtists($artistInput.value);
    const coverArtists = parseCoverArtistsInput($coverArtistsInput.value);
    const songId = $songIdInput.value.trim();
    const dur = Math.max(0, Math.round(Number($durationInput.value) || 0));

    if (!title && !artists.length && !songId) {
      const chip = document.createElement('span');
      chip.className = 'ed-meta-chip is-empty';
      chip.textContent = tr('edMetaEmptySummary');
      $metaSummary.appendChild(chip);
      return;
    }

    const items = [];
    if (title) items.push(title);
    artists.forEach((name) => items.push(name));
    if (coverArtists.length) items.push(tr('coverCredit', { names: coverArtists.join(', ') }));
    if (songId) items.push(songId);
    if (dur > 0) items.push(formatTime(dur));

    items.forEach((text) => {
      const chip = document.createElement('span');
      chip.className = 'ed-meta-chip';
      chip.textContent = text;
      $metaSummary.appendChild(chip);
    });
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
    const timedOk = linesOk && (cleanLines.length === 1 || cleanLines.some((l) => l.start > 0));

    let orderOk = true;
    let firstOutOfOrderIdx = -1;
    for (let i = 1; i < cleanLines.length; i++) {
      if (cleanLines[i].start < cleanLines[i - 1].start) {
        orderOk = false;
        firstOutOfOrderIdx = i;
        break;
      }
    }

    const syllableCount = countSyllableTokens();
    const syllableValid = timecodeLayer !== 'syllable' || (syllableCount > 0 && isSyllableTimingValid());
    const wordCount = countWordTokens();
    const wordValid = timecodeLayer !== 'word' || wordCount > 0;

    const ready = titleOk && videoOk && songIdOk && linesOk
      && (timecodeLayer === 'sentence' ? (timedOk && orderOk)
        : timecodeLayer === 'syllable' ? syllableValid : wordValid);

    return {
      titleOk,
      videoOk,
      songIdOk,
      duplicateSongId,
      linesOk,
      timedOk,
      orderOk,
      firstOutOfOrderIdx,
      syllableValid,
      wordValid,
      lineCount: cleanLines.length,
      syllableCount,
      wordCount,
      videoId,
      songId,
      ready,
    };
  }

  function focusFixForCheck(key) {
    if (key === 'title') {
      setMetaExpanded(true);
      const target = $titleInput.value.trim() ? $artistInput : $titleInput;
      target.focus();
      target.scrollIntoView({ block: 'center', behavior: 'smooth' });
    } else if (key === 'video' || key === 'songId') {
      setMetaExpanded(true);
      $youtubeInput.focus();
      $youtubeInput.scrollIntoView({ block: 'center', behavior: 'smooth' });
    } else if (key === 'lines' || key === 'timed') {
      setTimecodeLayer('sentence');
      if (viewTab === 'bulk') setViewTab('lines');
      const idx = Math.max(0, lines.findIndex((l) => !l.poj.trim() || l.start === 0));
      setActiveRow(idx, true);
      const input = $linesList.children[idx]?.querySelector('.ed-poj-input');
      if (input) input.focus();
    } else if (key === 'order') {
      setTimecodeLayer('sentence');
      if (viewTab === 'bulk') setViewTab('lines');
      const idx = Math.max(0, lines.findIndex((l, i) => i > 0 && l.poj.trim() && l.start < lines[i - 1].start));
      setActiveRow(idx, true);
      const ts = $linesList.children[idx]?.querySelector('.ed-ts-input');
      if (ts) {
        ts.focus();
        ts.select();
      }
    }
  }

  function updateContextHeader() {
    const songId = $songIdInput.value.trim();
    const title = $titleInput.value.trim();
    const artist = $artistInput.value.trim();
    const dur = Math.max(0, Math.round(Number($durationInput.value) || 0));

    if (mode === 'edit') {
      const idx = SONGS.findIndex((s) => s.id === $songSelect.value);
      const meta = SONGS[idx] || SONGS[0];
      $currentSongNum.textContent = idx >= 0 ? String(idx + 1) : '1';
      releaseI18n($currentSongTitle);
      $currentSongTitle.textContent = title || meta?.title || '';
      $currentSongArtist.textContent = artist || meta?.artist || '';
      $currentSongDur.textContent = formatTime(dur || meta?.duration || 0);
      bindText($pickerHintBadge, 'edPickerHint', { total: SONGS.length });
      if ($linkOpenInPlayer && meta) {
        $linkOpenInPlayer.href = `index.html?song=${encodeURIComponent(meta.id)}`;
      }
    } else {
      $newPathPreview.textContent = songId ? `songs/${songId}.md` : 'songs/yt-….md';
    }
  }

  function syncPlayerEmptyState() {
    const hasVid = Boolean(extractYouTubeId($youtubeInput.value));
    if ($playerEmpty) $playerEmpty.hidden = hasVid;
  }

  function applyDetectedDuration() {
    if (!player || !playerReady) return;
    const expectedVid = extractYouTubeId($youtubeInput.value);
    if (!expectedVid) return;
    try {
      const loadedVid = player.getVideoData?.()?.video_id;
      if (loadedVid && loadedVid !== expectedVid) return;
      const dur = Math.round(player.getDuration() || 0);
      if (dur > 0) {
        detectedVideoDuration = dur;
        const prevDur = Number($durationInput.value) || 0;
        if (mode === 'new' || prevDur === 0 || prevDur !== dur) {
          $durationInput.value = String(dur);
          refreshOutputs();
          if (readDraft() || (mode === 'new' && ($youtubeInput.value.trim() || $titleInput.value.trim() || $artistInput.value.trim()))) {
            saveDraft();
          }
        }
      }
    } catch (_) {}
  }

  function syncScrubberTicks() {
    if (!$scrubberTicks) return;
    $scrubberTicks.replaceChildren();
    const dur = Math.max(0, Number($durationInput.value) || detectedVideoDuration || 0);
    if (!dur) return;
    lines.forEach((l, i) => {
      if (!l.poj.trim() || l.start <= 0 || l.start >= dur) return;
      const tick = document.createElement('span');
      tick.className = `scrubber-tick${i === activeRowIndex ? ' is-active' : ''}`;
      tick.style.left = `${(l.start / dur) * 100}%`;
      $scrubberTicks.appendChild(tick);
    });
  }

  function syncSliderUI(now, duration) {
    if (!$seekSlider) return;
    const max = Math.max(1, Math.round(duration || detectedVideoDuration || Number($durationInput.value) || 100));
    const clamped = Math.max(0, Math.min(max, Number.isFinite(now) ? now : 0));
    const ready = Boolean(player && playerReady && extractYouTubeId($youtubeInput.value));
    $seekSlider.disabled = !ready;
    $seekSlider.min = '0';
    $seekSlider.max = String(max);
    if (!isScrubbing) $seekSlider.value = String(clamped);
    const val = isScrubbing ? Number($seekSlider.value) : clamped;
    $seekSlider.style.setProperty('--attr-min', '0');
    $seekSlider.style.setProperty('--attr-max', String(max));
    $seekSlider.style.setProperty('--control-value', String(val));
    $seekSlider.setAttribute('aria-valuetext', tr('seekValueText', { cur: formatTime(val), max: formatTime(max) }));
    $videoTime.textContent = formatTime(val);
    $videoDuration.textContent = formatTime(max);
    if ($edDockTime) $edDockTime.textContent = formatTime(val);
  }

  function syncStampUI(nowSec = getCurrentVideoFloat()) {
    const cleanLines = lines.filter((l) => l.poj.trim());

    if (timecodeLayer === 'syllable') {
      const line = syllableLines[activeSyllableLoc.lineIdx];
      const syl = line?.syllables?.[activeSyllableLoc.sylIdx];
      const total = line?.syllables?.length || 0;
      $stampTargetTag.textContent = syl
        ? tr('edMonitorTargetSyllable', { cur: activeSyllableLoc.sylIdx + 1, total })
        : tr('edMonitorTargetLine', { num: 1 });
      $stampTargetPoj.textContent = syl
        ? `${syl.text} (${Number(syl.start).toFixed(2)}s)`
        : (line?.text || tr('edRowPojPlaceholder'));
      $stampClock.textContent = `${nowSec.toFixed(2)}s`;
      bindText($stampBtnLabel, syl ? 'edStampTokenDynamic' : 'edWordStampBtn', { token: syl?.text || '' });
      if ($btnDockStamp) {
        $btnDockStamp.textContent = syl ? tr('edStampTokenDynamic', { token: syl.text }) : tr('edWordStampBtn');
      }
      $btnNudgeBack.textContent = '−0.05s';
      $btnNudgeFwd.textContent = '+0.05s';
      if ($btnDockNudgeBack) $btnDockNudgeBack.textContent = '−0.05s';
      if ($btnDockNudgeFwd) $btnDockNudgeFwd.textContent = '+0.05s';
    } else if (timecodeLayer === 'word') {
      const line = wordLines[activeWordLoc.lineIdx];
      const word = line?.words?.[activeWordLoc.wordIdx];
      const total = line?.words?.length || 0;
      $stampTargetTag.textContent = word
        ? tr('edMonitorTargetWord', { cur: activeWordLoc.wordIdx + 1, total })
        : tr('edMonitorTargetLine', { num: 1 });
      $stampTargetPoj.textContent = word
        ? `${word.text} (${Number(word.start).toFixed(2)}s)`
        : tr('edRowPojPlaceholder');
      $stampClock.textContent = `${nowSec.toFixed(2)}s`;
      bindText($stampBtnLabel, word ? 'edStampTokenDynamic' : 'edWordStampBtn', { token: word?.text || '' });
      if ($btnDockStamp) {
        $btnDockStamp.textContent = word ? tr('edStampTokenDynamic', { token: word.text }) : tr('edWordStampBtn');
      }
      $btnNudgeBack.textContent = '−0.1s';
      $btnNudgeFwd.textContent = '+0.1s';
      if ($btnDockNudgeBack) $btnDockNudgeBack.textContent = '−0.1s';
      if ($btnDockNudgeFwd) $btnDockNudgeFwd.textContent = '+0.1s';
    } else {
      const row = lines[activeRowIndex] || { start: 0, poj: '' };
      $stampTargetTag.textContent = tr('edMonitorTargetLine', { num: activeRowIndex + 1 });
      $stampTargetPoj.textContent = row.poj.trim() || tr('edRowPojPlaceholder');
      $stampClock.textContent = formatTime(Math.round(nowSec));
      bindText($stampBtnLabel, 'edStampLineDynamic', { num: activeRowIndex + 1 });
      if ($btnDockStamp) {
        $btnDockStamp.textContent = `${tr('edStampLineDynamic', { num: activeRowIndex + 1 })} · ${formatTime(Math.round(nowSec))}`;
      }
      $btnNudgeBack.textContent = '−1s';
      $btnNudgeFwd.textContent = '+1s';
      if ($btnDockNudgeBack) $btnDockNudgeBack.textContent = '−1s';
      if ($btnDockNudgeFwd) $btnDockNudgeFwd.textContent = '+1s';
    }

    // Stats pill
    if ($lyricStats) {
      if (timecodeLayer === 'syllable') {
        $lyricStats.textContent = tr('edStatsLinesSyllables', { lines: cleanLines.length, syllables: countSyllableTokens() });
      } else if (timecodeLayer === 'word') {
        $lyricStats.textContent = tr('edStatsLinesWords', { lines: cleanLines.length, words: countWordTokens() });
      } else {
        $lyricStats.textContent = tr('linesBadge', { count: cleanLines.length });
      }
    }
  }

  function syncLivePlaybackUI(now) {
    let playing = false;
    if (player && playerReady) {
      try { playing = player.getPlayerState() === 1; } catch (_) {}
    }

    if (timecodeLayer === 'sentence') {
      let playingRowIdx = -1;
      const hasAnyTimes = lines.some((l) => l.poj.trim() && l.start > 0);
      if (hasAnyTimes) {
        for (let i = 0; i < lines.length; i++) {
          if (!lines[i].poj.trim()) continue;
          if (lines[i].start <= now + 0.05) playingRowIdx = i;
        }
      }

      const rowEls = $linesList.children;
      for (let i = 0; i < rowEls.length; i++) {
        rowEls[i].classList.toggle('is-playing', i === playingRowIdx);
      }

      if (!hasAnyTimes || (!playing && now < 0.05)) {
        $liveNowBadge.textContent = tr('ready');
        $liveNowPoj.textContent = tr('edMonitorIdle');
        $liveNowPoj.classList.add('is-idle');
      } else if (playingRowIdx >= 0 && lines[playingRowIdx]) {
        $liveNowBadge.textContent = formatTime(lines[playingRowIdx].start);
        $liveNowPoj.textContent = lines[playingRowIdx].poj.trim();
        $liveNowPoj.classList.remove('is-idle');
      } else {
        const firstTimed = lines.find((l) => l.poj.trim());
        $liveNowBadge.textContent = formatTime(now);
        $liveNowPoj.textContent = tr('edMonitorIntro', { ts: formatTime(firstTimed?.start || 0) });
        $liveNowPoj.classList.add('is-idle');
      }
    } else if (timecodeLayer === 'syllable') {
      let playingLine = -1;
      let playingSyl = -1;
      for (let li = 0; li < syllableLines.length; li++) {
        const syls = syllableLines[li].syllables || [];
        for (let si = 0; si < syls.length; si++) {
          if (now >= syls[si].start && now <= syls[si].end) {
            playingLine = li;
            playingSyl = si;
          }
        }
      }

      const cards = $syllableLinesList.children;
      for (let li = 0; li < cards.length; li++) {
        cards[li].classList.toggle('is-playing', li === playingLine);
        const chips = cards[li].querySelectorAll('.ed-word-chip-btn');
        chips.forEach((chip, si) => {
          chip.classList.toggle('is-playing', li === playingLine && si === playingSyl);
        });
      }

      if (playingLine >= 0 && playingSyl >= 0) {
        const syl = syllableLines[playingLine].syllables[playingSyl];
        $liveNowBadge.textContent = `${syl.start.toFixed(2)}s`;
        $liveNowPoj.textContent = `${syllableLines[playingLine].text} · [${syl.text}]`;
        $liveNowPoj.classList.remove('is-idle');
      } else if (!playing && now < 0.05) {
        $liveNowBadge.textContent = tr('ready');
        $liveNowPoj.textContent = tr('edMonitorIdle');
        $liveNowPoj.classList.add('is-idle');
      } else {
        $liveNowBadge.textContent = `${now.toFixed(2)}s`;
        $liveNowPoj.textContent = tr('edMonitorIdle');
        $liveNowPoj.classList.add('is-idle');
      }
    } else {
      let playingLine = -1;
      let playingWord = -1;
      for (let li = 0; li < wordLines.length; li++) {
        const words = wordLines[li].words || [];
        for (let wi = 0; wi < words.length; wi++) {
          if (now >= words[wi].start && now <= words[wi].end) {
            playingLine = li;
            playingWord = wi;
          }
        }
      }

      const cards = $wordLinesList.children;
      for (let li = 0; li < cards.length; li++) {
        cards[li].classList.toggle('is-playing', li === playingLine);
        const chips = cards[li].querySelectorAll('.ed-word-chip-btn');
        chips.forEach((chip, wi) => {
          chip.classList.toggle('is-playing', li === playingLine && wi === playingWord);
        });
      }

      if (playingLine >= 0 && playingWord >= 0) {
        const w = wordLines[playingLine].words[playingWord];
        $liveNowBadge.textContent = `${w.start.toFixed(2)}s`;
        $liveNowPoj.textContent = w.text;
        $liveNowPoj.classList.remove('is-idle');
      } else {
        $liveNowBadge.textContent = playing ? `${now.toFixed(2)}s` : tr('ready');
        $liveNowPoj.textContent = tr('edMonitorIdle');
        $liveNowPoj.classList.add('is-idle');
      }
    }
  }

  function refreshOutputs() {
    const v = getValidation();
    $checklist.replaceChildren();

    const isSyllable = timecodeLayer === 'syllable';
    const isWord = timecodeLayer === 'word';

    const checks = [
      { key: 'title', ok: v.titleOk, text: tr(v.titleOk ? 'edCheckTitle' : 'edCheckTitleWarn') },
      { key: 'video', ok: v.videoOk, text: tr(v.videoOk ? 'edCheckVideo' : 'edCheckVideoWarn') },
      { key: 'songId', ok: v.songIdOk, text: tr(v.duplicateSongId ? 'edSongIdDuplicate' : v.songIdOk ? 'edCheckSongId' : 'edCheckVideoWarn') },
    ];

    if (isSyllable) {
      checks.push({
        key: 'lines',
        ok: v.syllableCount > 0 && v.syllableValid,
        text: v.syllableCount > 0
          ? tr('edSyllableCheckLines', { lines: syllableLines.length, syllables: v.syllableCount })
          : tr('edCheckLinesWarn'),
      });
    } else if (isWord) {
      checks.push({
        key: 'lines',
        ok: v.wordCount > 0,
        text: v.wordCount > 0
          ? tr('edWordCheckLines', { lines: wordLines.length, words: v.wordCount })
          : tr('edCheckLinesWarn'),
      });
    } else {
      checks.push({ key: 'lines', ok: v.linesOk, text: v.linesOk ? tr('edCheckLines', { count: v.lineCount }) : tr('edCheckLinesWarn') });
      checks.push({ key: 'timed', ok: v.timedOk, text: v.timedOk ? tr('edCheckTimed') : tr('edCheckTimedWarn') });
      checks.push({ key: 'order', ok: v.orderOk, text: v.orderOk ? tr('edCheckOrder') : tr('edCheckOrderWarn') });
    }

    const doneCount = checks.filter((c) => c.ok).length;
    const totalChecks = checks.length;
    const warnCount = totalChecks - doneCount;

    checks.forEach((c) => {
      const li = document.createElement('li');
      li.className = `ed-check-item ${c.ok ? 'is-ok' : 'is-warn'}`;
      if (c.ok) {
        li.textContent = c.text;
      } else {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ed-check-action';
        btn.textContent = c.text;
        btn.addEventListener('click', () => focusFixForCheck(c.key));
        li.appendChild(btn);
      }
      $checklist.appendChild(li);
    });

    // Update readiness pills
    const readyText = v.ready
      ? tr('edReadyBadge', { done: doneCount, total: totalChecks })
      : tr('edNeedsAttentionBadge', { count: warnCount });
    [$btnJumpPublish, $readinessBadge].forEach((el) => {
      if (!el) return;
      el.textContent = readyText;
      el.classList.toggle('is-ok', v.ready);
      el.classList.toggle('is-warn', !v.ready);
    });

    // File badge
    if ($targetFileBadge) {
      const idSlug = v.songId || 'yt-<id>';
      $targetFileBadge.textContent = isSyllable
        ? `songs-syllables/${idSlug}.json`
        : isWord
          ? `songs-words/${idSlug}.json`
          : `songs/${idSlug}.md`;
    }

    $btnCopyCatalog.disabled = !v.songIdOk;
    $btnDownloadMd.disabled = mode === 'new' && !v.songIdOk;
    $btnCopyMd.disabled = mode === 'new' && (isWord || isSyllable) && !v.songIdOk;

    if (isSyllable) {
      $mdPreview.textContent = generateSyllableJson();
      bindText($previewSummary, 'edSyllablePreviewSummary');
      $catalogBox.hidden = true;
      $wordCatalogBox.hidden = true;
      $syllableCatalogBox.hidden = syllableHasFile;
      bindText($primaryPrLabel, syllableHasFile ? 'edSyllablePrimaryEditPr' : 'edSyllablePrimaryNewPr');
      bindText($btnCopyMd, 'edWordCopyJson');
      bindText($btnDownloadMd, 'edWordDownloadJson');
      bindText($btnSyllableStatusToggle, syllableStatus === 'reviewed' ? 'edSyllableStatusReviewed' : 'edSyllableStatusDraft');
      $btnSyllableStatusToggle.setAttribute('aria-pressed', String(syllableStatus === 'reviewed'));
    } else if (isWord) {
      $mdPreview.textContent = generateWordJson();
      bindText($previewSummary, 'edWordPreviewSummary');
      $catalogBox.hidden = true;
      $syllableCatalogBox.hidden = true;
      $wordCatalogBox.hidden = wordHasFile;
      bindText($primaryPrLabel, wordHasFile ? 'edWordPrimaryEditPr' : 'edWordPrimaryNewPr');
      bindText($btnCopyMd, 'edWordCopyJson');
      bindText($btnDownloadMd, 'edWordDownloadJson');
    } else {
      $mdPreview.textContent = generateMarkdown();
      bindText($previewSummary, 'edMdPreviewSummary');
      $catalogBox.hidden = mode !== 'new';
      $syllableCatalogBox.hidden = true;
      $wordCatalogBox.hidden = true;
      if (mode === 'new') $catalogSnippet.textContent = generateCatalogSnippet();
      bindText($primaryPrLabel, mode === 'edit' ? 'edPrimaryEditPr' : 'edPrimaryNewPr');
      bindText($btnCopyMd, 'edCopyMd');
      bindText($btnDownloadMd, 'edDownloadMd');
    }

    renderParsedChips($artistChips, splitOriginalArtists($artistInput.value));
    renderParsedChips($coverArtistChips, parseCoverArtistsInput($coverArtistsInput.value));
    renderMetaSummary();
    updateContextHeader();
    syncPlayerEmptyState();
    syncScrubberTicks();
    syncSliderUI(getCurrentVideoFloat(), Number($durationInput.value) || detectedVideoDuration || 100);
    syncStampUI(getCurrentVideoFloat());
    syncLivePlaybackUI(getCurrentVideoFloat());
  }

  // ============================================================
  // Sentence Lines Editor
  // ============================================================
  function setActiveRow(idx, scroll = false) {
    if (!lines.length) return;
    activeRowIndex = Math.max(0, Math.min(lines.length - 1, idx));
    $linesList.querySelectorAll('.ed-line-row').forEach((row, i) => {
      row.classList.toggle('is-active', i === activeRowIndex);
    });
    syncScrubberTicks();
    syncStampUI(getCurrentVideoFloat());
    if (scroll) {
      const target = $linesList.children[activeRowIndex];
      if (target) {
        target.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    }
  }

  function renderLinesEditor() {
    $linesList.replaceChildren();
    if (!lines.length) lines = [{ start: 0, poj: '' }];
    if (activeRowIndex >= lines.length) activeRowIndex = lines.length - 1;

    let prevTimedStart = -1;
    lines.forEach((line, i) => {
      const isNonEmpty = Boolean(line.poj.trim());
      const outOfOrder = isNonEmpty && prevTimedStart >= 0 && line.start < prevTimedStart;
      if (isNonEmpty) prevTimedStart = line.start;

      const li = document.createElement('li');
      li.className = `ed-line-row${i === activeRowIndex ? ' is-active' : ''}${outOfOrder ? ' is-out-of-order' : ''}`;

      const num = document.createElement('span');
      num.className = 'ed-line-num';
      num.textContent = String(i + 1);

      const tsInput = document.createElement('input');
      tsInput.type = 'text';
      tsInput.className = 'ed-ts-input';
      tsInput.value = formatTime(line.start);
      tsInput.setAttribute('aria-label', `Line ${i + 1} timestamp`);
      if (outOfOrder) tsInput.title = tr('edRowOutOfOrderTitle');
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
        renderLinesEditor();
        refreshOutputs();
      });
      tsInput.addEventListener('keydown', (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
          e.preventDefault();
          const delta = e.key === 'ArrowUp' ? 1 : -1;
          lines[i].start = Math.max(0, (lines[i].start || 0) + delta);
          tsInput.value = formatTime(lines[i].start);
          saveDraft();
          refreshOutputs();
        } else if (e.key === 'ArrowUp' && i > 0) {
          e.preventDefault();
          $linesList.children[i - 1]?.querySelector('.ed-ts-input')?.focus();
        } else if (e.key === 'ArrowDown' && i < lines.length - 1) {
          e.preventDefault();
          $linesList.children[i + 1]?.querySelector('.ed-ts-input')?.focus();
        }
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
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === 'Enter') {
          e.preventDefault();
          lines.splice(i + 1, 0, { start: lines[i].start, poj: '' });
          activeRowIndex = i + 1;
          renderLinesEditor();
          saveDraft();
          refreshOutputs();
          const nextInput = $linesList.children[i + 1]?.querySelector('.ed-poj-input');
          if (nextInput) nextInput.focus();
        } else if (e.key === 'ArrowUp' && i > 0) {
          e.preventDefault();
          const prev = $linesList.children[i - 1]?.querySelector('.ed-poj-input');
          if (prev) prev.focus();
        } else if (e.key === 'ArrowDown' && i < lines.length - 1) {
          e.preventDefault();
          const next = $linesList.children[i + 1]?.querySelector('.ed-poj-input');
          if (next) next.focus();
        } else if (e.key === 'Backspace' && pojInput.value === '' && lines.length > 1) {
          e.preventDefault();
          lines.splice(i, 1);
          activeRowIndex = Math.max(0, i - 1);
          renderLinesEditor();
          saveDraft();
          refreshOutputs();
          const targetInput = $linesList.children[activeRowIndex]?.querySelector('.ed-poj-input');
          if (targetInput) {
            targetInput.focus();
            const len = targetInput.value.length;
            targetInput.setSelectionRange(len, len);
          }
        }
      });

      const actions = document.createElement('div');
      actions.className = 'ed-row-actions';

      const btnJump = document.createElement('button');
      btnJump.type = 'button';
      btnJump.className = 'ed-mini-btn';
      btnJump.textContent = '▶';
      btnJump.title = tr('edRowJumpTitle');
      btnJump.setAttribute('aria-label', tr('edRowJumpTitle'));
      btnJump.addEventListener('click', () => {
        setActiveRow(i);
        seekPlayer(lines[i].start, true);
      });

      const btnStamp = document.createElement('button');
      btnStamp.type = 'button';
      btnStamp.className = 'ed-mini-btn';
      btnStamp.textContent = '⏱';
      btnStamp.title = tr('edRowStampTitle');
      btnStamp.setAttribute('aria-label', tr('edRowStampTitle'));
      btnStamp.addEventListener('click', () => stampRow(i));

      const btnAdd = document.createElement('button');
      btnAdd.type = 'button';
      btnAdd.className = 'ed-mini-btn';
      btnAdd.textContent = '+';
      btnAdd.title = tr('edRowAddBelowTitle');
      btnAdd.setAttribute('aria-label', tr('edRowAddBelowTitle'));
      btnAdd.addEventListener('click', () => {
        lines.splice(i + 1, 0, { start: lines[i].start, poj: '' });
        activeRowIndex = i + 1;
        renderLinesEditor();
        saveDraft();
        refreshOutputs();
        $linesList.children[activeRowIndex]?.querySelector('.ed-poj-input')?.focus();
      });

      const btnDel = document.createElement('button');
      btnDel.type = 'button';
      btnDel.className = 'ed-mini-btn ed-mini-btn-danger';
      btnDel.textContent = '×';
      btnDel.title = tr('edRowDeleteTitle');
      btnDel.setAttribute('aria-label', tr('edRowDeleteTitle'));
      btnDel.addEventListener('click', () => {
        if (lines.length === 1) lines[0] = { start: 0, poj: '' };
        else lines.splice(i, 1);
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

  // ============================================================
  // Syllable Layer Editor (songs-syllables/<id>.json)
  // ============================================================
  function renderSyllableLinesEditor(scrollToActive = false) {
    $syllableLinesList.replaceChildren();
    syncSyllableLinesWithSentences();
    bindText($syllableSourceNote, syllableSource);
    $btnSyllableRestore.hidden = !syllableHasFile;

    syllableLines.forEach((line, liIdx) => {
      const li = document.createElement('li');
      li.className = 'ed-word-line-card';

      const head = document.createElement('div');
      head.className = 'ed-word-line-head';
      const firstStart = line.syllables?.[0]?.start ?? 0;
      const label = document.createElement('span');
      label.className = 'num';
      label.textContent = `#${liIdx + 1} · ${formatTime(firstStart)} · ${line.text}`;

      const jumpBtn = document.createElement('button');
      jumpBtn.type = 'button';
      jumpBtn.className = 'ed-mini-btn';
      jumpBtn.textContent = '▶';
      jumpBtn.title = tr('edRowJumpTitle');
      jumpBtn.setAttribute('aria-label', tr('edRowJumpTitle'));
      jumpBtn.addEventListener('click', () => {
        activeSyllableLoc = { lineIdx: liIdx, sylIdx: 0 };
        renderSyllableLinesEditor(false);
        seekPlayer(firstStart, true);
      });
      head.append(label, jumpBtn);

      const chips = document.createElement('div');
      chips.className = 'ed-word-chips-wrap';

      (line.syllables || []).forEach((s, siIdx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        const isActive = activeSyllableLoc.lineIdx === liIdx && activeSyllableLoc.sylIdx === siIdx;
        btn.className = `ed-word-chip-btn${isActive ? ' is-active' : ''}`;
        btn.lang = 'nan-Latn-pehoeji';

        const pojSpan = document.createElement('span');
        pojSpan.className = 'ed-word-chip-poj';
        pojSpan.textContent = s.text;

        const tsSpan = document.createElement('span');
        tsSpan.className = 'ed-word-chip-ts';
        tsSpan.textContent = `${Number(s.start).toFixed(2)}s`;

        btn.append(pojSpan, tsSpan);
        btn.addEventListener('click', () => {
          activeSyllableLoc = { lineIdx: liIdx, sylIdx: siIdx };
          renderSyllableLinesEditor(false);
          syncStampUI(getCurrentVideoFloat());
          seekPlayer(s.start, false);
        });
        chips.appendChild(btn);

        if (isActive && scrollToActive) {
          requestAnimationFrame(() => li.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
        }
      });

      li.append(head, chips);
      $syllableLinesList.appendChild(li);
    });
  }

  function stepActiveSyllable(delta) {
    if (!syllableLines.length) return;
    let { lineIdx, sylIdx } = activeSyllableLoc;
    sylIdx += delta;
    while (lineIdx < syllableLines.length && sylIdx >= (syllableLines[lineIdx].syllables || []).length) {
      sylIdx -= (syllableLines[lineIdx].syllables || []).length;
      lineIdx++;
    }
    while (lineIdx > 0 && sylIdx < 0) {
      lineIdx--;
      sylIdx += (syllableLines[lineIdx].syllables || []).length;
    }
    lineIdx = Math.max(0, Math.min(syllableLines.length - 1, lineIdx));
    const maxS = Math.max(0, ((syllableLines[lineIdx] && syllableLines[lineIdx].syllables) || []).length - 1);
    sylIdx = Math.max(0, Math.min(maxS, sylIdx));
    activeSyllableLoc = { lineIdx, sylIdx };
    renderSyllableLinesEditor(true);
    syncStampUI(getCurrentVideoFloat());
  }

  function findNeighborSyllable(lineIdx, sylIdx, dir) {
    let li = lineIdx;
    let si = sylIdx + dir;
    while (li >= 0 && li < syllableLines.length) {
      const arr = syllableLines[li].syllables || [];
      if (si >= 0 && si < arr.length) return arr[si];
      li += dir;
      if (li >= 0 && li < syllableLines.length) {
        const nextArr = syllableLines[li].syllables || [];
        si = dir > 0 ? 0 : nextArr.length - 1;
      }
    }
    return null;
  }

  function stampActiveSyllable() {
    if (!syllableLines.length) return;
    const { lineIdx, sylIdx } = activeSyllableLoc;
    const line = syllableLines[lineIdx];
    const cur = line?.syllables?.[sylIdx];
    if (!cur) return;

    const now = getCurrentVideoFloat();
    const prev = findNeighborSyllable(lineIdx, sylIdx, -1);
    const stampedStart = round3(prev ? Math.max(now, prev.start + 0.02) : now);
    if (prev && stampedStart > prev.start) {
      prev.end = stampedStart;
    }
    cur.start = stampedStart;
    if (cur.end <= cur.start) cur.end = round3(cur.start + 0.35);
    enforceSyllableMonotonicity(syllableLines);

    syllableSource = 'edSyllableSourceDraft';
    showStatus(tr('edSyllableStatusStamped', { syllable: cur.text, ts: cur.start.toFixed(2) }));
    stepActiveSyllable(1);
    saveDraft();
    refreshOutputs();
  }

  function nudgeActiveSyllable(deltaSec) {
    if (!syllableLines.length) return;
    const { lineIdx, sylIdx } = activeSyllableLoc;
    const cur = syllableLines[lineIdx]?.syllables?.[sylIdx];
    if (!cur) return;

    const prev = findNeighborSyllable(lineIdx, sylIdx, -1);
    const minAllowed = prev ? prev.start + 0.02 : 0;
    cur.start = round3(Math.max(minAllowed, cur.start + deltaSec));
    if (prev && prev.end > cur.start) prev.end = cur.start;
    if (cur.end <= cur.start) cur.end = round3(cur.start + 0.25);
    enforceSyllableMonotonicity(syllableLines);

    syllableSource = 'edSyllableSourceDraft';
    renderSyllableLinesEditor(false);
    seekPlayer(cur.start, false);
    saveDraft();
    refreshOutputs();
  }

  // ============================================================
  // Word Layer Editor (songs-words/<id>.json)
  // ============================================================
  function renderWordLinesEditor(scrollToActive = false) {
    $wordLinesList.replaceChildren();
    syncWordLinesWithSentences();
    bindText($wordSourceNote, wordSource);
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
      jumpBtn.setAttribute('aria-label', tr('edRowJumpTitle'));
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
          syncStampUI(getCurrentVideoFloat());
          seekPlayer(w.start, false);
        });
        chips.appendChild(btn);

        if (isActive && scrollToActive) {
          requestAnimationFrame(() => li.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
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
    syncStampUI(getCurrentVideoFloat());
  }

  function stampActiveWord() {
    if (!wordLines.length) return;
    const { lineIdx, wordIdx } = activeWordLoc;
    const line = wordLines[lineIdx];
    if (!line || !line.words || !line.words[wordIdx]) return;

    const now = round2(getCurrentVideoFloat());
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

  // ============================================================
  // Layer & View Switching
  // ============================================================
  async function setTimecodeLayer(layer, { restoreFile = false } = {}) {
    if ((layer === 'word' || layer === 'syllable') && viewTab === 'bulk') {
      setViewTab('lines');
    }
    timecodeLayer = layer === 'word' ? 'word' : layer === 'syllable' ? 'syllable' : 'sentence';
    try { localStorage.setItem(EDITOR_LAYER_KEY, timecodeLayer); } catch (_) {}
    $btnLayerSentence.setAttribute('aria-pressed', String(timecodeLayer === 'sentence'));
    $btnLayerSyllable.setAttribute('aria-pressed', String(timecodeLayer === 'syllable'));
    $btnLayerWord.setAttribute('aria-pressed', String(timecodeLayer === 'word'));
    $sentenceLayer.hidden = timecodeLayer !== 'sentence';
    $syllableLayer.hidden = timecodeLayer !== 'syllable';
    $wordLayer.hidden = timecodeLayer !== 'word';
    clearStatus();

    const songId = $songIdInput.value;
    const meta = SONGS.find((s) => s.id === songId);

    if (timecodeLayer === 'syllable') {
      syllableHasFile = Boolean(meta?.syllableTiming);
      if (syllableHasFile && (!syllableLines.length || restoreFile) && !(mode === 'edit' && $songSelect.value !== songId)) {
        const version = songLoadVersion;
        let data;
        try {
          const res = await fetch(`songs-syllables/${songId}.json`, { cache: 'no-cache' });
          if (res.ok) data = await res.json();
        } catch (_) {}
        if (version !== songLoadVersion || songId !== $songIdInput.value || timecodeLayer !== 'syllable') return;
        if ((restoreFile || !syllableLines.length) && data?.songId === songId
            && data.videoId === meta.videoId && hasSyllableLines(data.lines)) {
          syllableLines = data.lines;
          syllableStatus = data.status === 'reviewed' ? 'reviewed' : 'draft';
          syllableSource = syllableStatus === 'reviewed' ? 'edSyllableSourceFile' : 'edSyllableSourceEstimated';
          if (restoreFile) {
            activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };
            saveDraft();
          }
        } else if (restoreFile) {
          showStatus(tr('loadError'), true);
        }
      }
      renderSyllableLinesEditor(false);
    } else if (timecodeLayer === 'word') {
      wordHasFile = Boolean(meta?.wordTiming);
      if (wordHasFile && (!wordLines.length || restoreFile) && !(mode === 'edit' && $songSelect.value !== songId)) {
        const version = songLoadVersion;
        let data;
        try {
          const res = await fetch(`songs-words/${songId}.json`, { cache: 'no-cache' });
          if (res.ok) data = await res.json();
        } catch (_) {}
        if (version !== songLoadVersion || songId !== $songIdInput.value || timecodeLayer !== 'word') return;
        if ((restoreFile || !wordLines.length) && data?.songId === songId && data.videoId === meta.videoId
            && data.lines?.length === originalSnapshot?.lines.length && hasWordLines(data.lines)) {
          wordLines = data.lines;
          wordSource = data.status === 'draft' ? 'edWordSourceEstimated' : 'edWordSourceFile';
          if (restoreFile) {
            activeWordLoc = { lineIdx: 0, wordIdx: 0 };
            saveDraft();
          }
        } else if (restoreFile) {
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
    try { localStorage.setItem(EDITOR_TAB_KEY, viewTab); } catch (_) {}
    $btnTabLines.setAttribute('aria-pressed', String(tab === 'lines'));
    $btnTabBulk.setAttribute('aria-pressed', String(tab === 'bulk'));
    $linesList.hidden = tab !== 'lines';
    $bulkPane.hidden = tab !== 'bulk';
  }

  // ============================================================
  // Searchable Song Picker Dialog
  // ============================================================
  function filterSongsForPicker(query) {
    const raw = String(query || '').trim();
    if (!raw) return SONGS.map((song, idx) => ({ song, idx }));
    const qNorm = normalizeSearch(raw);
    const qPoj = kplQueryToPoj(qNorm);
    const rawLower = raw.toLowerCase();

    return SONGS
      .map((song, idx) => ({ song, idx }))
      .filter(({ song }) => {
        if (song.id.toLowerCase().includes(rawLower) || song.videoId.toLowerCase().includes(rawLower)) {
          return true;
        }
        const tNorm = normalizeSearch(song.title);
        const aNorm = normalizeSearch(song.artist);
        return (
          tNorm.includes(qNorm) || aNorm.includes(qNorm)
          || (qPoj && (tNorm.includes(qPoj) || aNorm.includes(qPoj)))
        );
      });
  }

  function renderSongPickerList() {
    if (!$songPickerList) return;
    const query = $songPickerSearch?.value || '';
    if ($btnClearSongPickerSearch) $btnClearSongPickerSearch.hidden = !query.trim();
    pickerFiltered = filterSongsForPicker(query);
    if (pickerHighlightedIdx >= pickerFiltered.length) pickerHighlightedIdx = 0;

    if ($songPickerCount) {
      $songPickerCount.textContent = pickerFiltered.length === SONGS.length
        ? tr('songsCount', { total: SONGS.length })
        : tr('songsCountFiltered', { shown: pickerFiltered.length, total: SONGS.length });
    }

    $songPickerList.replaceChildren();
    if (!pickerFiltered.length) {
      const li = document.createElement('li');
      li.className = 'song-empty';
      const p = document.createElement('p');
      p.textContent = tr('noSongsMatch');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = tr('clearSearch');
      btn.addEventListener('click', () => {
        $songPickerSearch.value = '';
        renderSongPickerList();
        $songPickerSearch.focus();
      });
      li.append(p, btn);
      $songPickerList.appendChild(li);
      return;
    }

    const activeId = $songSelect.value;
    const frag = document.createDocumentFragment();
    pickerFiltered.forEach(({ song, idx }, listPos) => {
      const li = document.createElement('li');
      li.className = 'song-item';

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `song-btn${listPos === pickerHighlightedIdx ? ' is-highlighted' : ''}`;
      if (song.id === activeId) btn.setAttribute('aria-current', 'true');

      const num = document.createElement('span');
      num.className = 'song-num';
      num.textContent = String(idx + 1);

      const title = document.createElement('span');
      title.className = 'song-name';
      title.textContent = song.title;

      const dur = document.createElement('span');
      dur.className = 'song-dur';
      dur.textContent = formatTime(song.duration);

      const artist = document.createElement('span');
      artist.className = 'song-artist';
      artist.textContent = song.artist;

      btn.append(num, title, dur, artist);
      btn.addEventListener('click', () => {
        loadExistingSong(song.id);
        window.PehoejiPrefs?.closeDialog('songPickerDialog');
      });
      li.appendChild(btn);
      frag.appendChild(li);
    });
    $songPickerList.appendChild(frag);
  }

  // ============================================================
  // YouTube Player Integration & oEmbed Suggestion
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

  function showPlayerFallback(code, videoId) {
    if (!$playerFallback) return;
    lastPlayerError = { code, videoId };
    let msgKey = 'ytErrOther';
    if (code === 2) msgKey = 'ytErr2';
    else if (code === 5) msgKey = 'ytErr5';
    else if (code === 100) msgKey = 'ytErr100';
    else if (code === 101 || code === 150) msgKey = 'ytErr101';
    else if (code === 153) msgKey = 'ytErr153';
    bindText($playerFallbackMsg, msgKey, { code });
    $playerFallbackLink.href = videoId
      ? `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`
      : 'https://www.youtube.com/';
    $playerFallback.hidden = false;
  }

  function clearPlayerFallback() {
    lastPlayerError = null;
    if ($playerFallback) $playerFallback.hidden = true;
  }

  function loadPreviewVideo(videoId) {
    syncPlayerEmptyState();
    clearPlayerFallback();
    if (!videoId) {
      loadedVideoId = '';
      pendingVideoId = null;
      detectedVideoDuration = 0;
      if (mode === 'new') $durationInput.value = '';
      syncSliderUI(0, Number($durationInput.value) || 100);
      return;
    }
    loadedVideoId = videoId;
    ccClearedVideoId = null;
    if (player && playerReady) {
      try {
        player.cueVideoById(videoId);
        disableYouTubeCaptions();
      } catch (_) {}
      return;
    }
    pendingVideoId = videoId;
    if (ytApiReady && !player) initPlayer(videoId);
  }

  async function fetchYouTubeSuggestion(videoId) {
    if (oembedAbort) oembedAbort.abort();
    oembedSuggest = null;
    $ytSuggestBar.hidden = true;
    if (!videoId || mode !== 'new') return;

    oembedAbort = new AbortController();
    const timer = window.setTimeout(() => oembedAbort?.abort(), 3000);
    try {
      const target = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`;
      const res = await fetch(`https://www.youtube.com/oembed?url=${encodeURIComponent(target)}&format=json`, {
        signal: oembedAbort.signal,
      });
      if (!res.ok) return;
      const data = await res.json();
      if (extractYouTubeId($youtubeInput.value) !== videoId || mode !== 'new') return;
      if (data?.title || data?.author_name) {
        oembedSuggest = { title: data.title || '', author: data.author_name || '' };
        $ytSuggestText.textContent = tr('edYtDetected', {
          title: oembedSuggest.title,
          author: oembedSuggest.author,
        });
        if (!$titleInput.value.trim() || !$artistInput.value.trim()) {
          $ytSuggestBar.hidden = false;
        }
      }
    } catch (_) {
    } finally {
      window.clearTimeout(timer);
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
          clearPlayerFallback();
          disableYouTubeCaptions();
          if (pendingVideoId) {
            const vid = pendingVideoId;
            pendingVideoId = null;
            try {
              const cur = player.getVideoData && player.getVideoData().video_id;
              if (cur !== vid) player.cueVideoById(vid);
            } catch (_) {}
          }
          startPoll(250);
          if (currentPlaybackRate !== 1 && typeof player.setPlaybackRate === 'function') {
            try { player.setPlaybackRate(currentPlaybackRate); } catch (_) {}
          }
          updatePlayLabel();
          applyDetectedDuration();
          syncSliderUI(0, Number($durationInput.value) || 100);
        },
        onApiChange: () => {
          const vid = extractYouTubeId($youtubeInput.value);
          if (ccClearedVideoId !== vid) disableYouTubeCaptions();
        },
        onError: (e) => {
          const vid = extractYouTubeId($youtubeInput.value);
          showPlayerFallback(e.data, vid);
        },
        onStateChange: (e) => {
          updatePlayLabel();
          const isPlaying = e.data === 1;
          startPoll(isPlaying ? 100 : 250);
          if ((e.data === 1 || e.data === 5) && currentPlaybackRate !== 1 && typeof player.setPlaybackRate === 'function') {
            try { player.setPlaybackRate(currentPlaybackRate); } catch (_) {}
          }
          const vid = extractYouTubeId($youtubeInput.value);
          if ((e.data === 1 || e.data === 3 || e.data === 5) && vid && ccClearedVideoId !== vid) {
            disableYouTubeCaptions();
            if (e.data === 1) {
              clearPlayerFallback();
              ccClearedVideoId = vid;
              window.setTimeout(disableYouTubeCaptions, 350);
            }
          }
          if (e.data === 1 || e.data === 5) {
            applyDetectedDuration();
          }
        },
      },
    });
  }

  function startPoll(intervalMs = 250) {
    if (pollTimer && pollIntervalMs === intervalMs) return;
    if (pollTimer) clearInterval(pollTimer);
    pollIntervalMs = intervalMs;
    pollTimer = window.setInterval(() => {
      if (!player || !playerReady) return;
      try {
        const now = Number(player.getCurrentTime()) || 0;
        applyDetectedDuration();
        syncSliderUI(now, Number($durationInput.value) || detectedVideoDuration || 100);
        syncStampUI(now);
        syncLivePlaybackUI(now);
      } catch (_) {}
    }, intervalMs);
  }

  function updatePlayLabel() {
    let playing = false;
    if (player && playerReady) {
      try { playing = player.getPlayerState() === 1; } catch (_) {}
    }
    const playKey = playing ? 'pause' : 'play';
    const ariaKey = playing ? 'pauseAria' : 'playAria';
    bindText($playLabel, playKey);
    if ($edIconPlay) $edIconPlay.hidden = playing;
    if ($edIconPause) $edIconPause.hidden = !playing;
    if ($edDockIconPlay) $edDockIconPlay.hidden = playing;
    if ($edDockIconPause) $edDockIconPause.hidden = !playing;
    bindAttr($btnPlayPause, 'aria', ariaKey);
    bindAttr($btnDockPlayPause, 'aria', ariaKey);
  }

  function seekPlayer(sec, play = false) {
    if (!player || !playerReady) return;
    try {
      const target = Math.max(0, sec);
      player.seekTo(target, true);
      if (play && player.getPlayerState() !== 1) player.playVideo();
      syncSliderUI(target, Number($durationInput.value) || detectedVideoDuration || 100);
      syncStampUI(target);
      syncLivePlaybackUI(target);
    } catch (_) {}
  }

  function getCurrentVideoFloat() {
    if (!player || !playerReady) return 0;
    try { return round3(Math.max(0, player.getCurrentTime() || 0)); } catch (_) { return 0; }
  }

  function getCurrentVideoSeconds() {
    return Math.round(getCurrentVideoFloat());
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

  function replayActiveCue() {
    if (timecodeLayer === 'syllable') {
      const s = syllableLines[activeSyllableLoc.lineIdx]?.syllables?.[activeSyllableLoc.sylIdx];
      if (s) seekPlayer(s.start, true);
    } else if (timecodeLayer === 'word') {
      const w = wordLines[activeWordLoc.lineIdx]?.words?.[activeWordLoc.wordIdx];
      if (w) seekPlayer(w.start, true);
    } else {
      const l = lines[activeRowIndex];
      if (l) seekPlayer(l.start, true);
    }
  }

  function stepActiveCue(delta) {
    if (timecodeLayer === 'syllable') {
      stepActiveSyllable(delta);
    } else if (timecodeLayer === 'word') {
      stepActiveWord(delta);
    } else {
      setActiveRow(activeRowIndex + delta, true);
    }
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
    $songSelect.replaceChildren();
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
    detectedVideoDuration = 0;
    oembedSuggest = null;
    $ytSuggestBar.hidden = true;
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
        syllableLines = [];
        syllableStatus = 'draft';
        syllableSource = 'edSyllableSourceSeeded';
        wordLines = [];
        wordSource = 'edWordSourceSeeded';
        releaseI18n($draftBadge);
        $draftBadge.textContent = '';
      }

      activeRowIndex = 0;
      activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };
      activeWordLoc = { lineIdx: 0, wordIdx: 0 };
      renderLinesEditor();
      if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
      if (timecodeLayer === 'syllable' || timecodeLayer === 'word') {
        await setTimecodeLayer(timecodeLayer);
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
    $newModeBanner.hidden = mode !== 'new';
    $youtubeInput.readOnly = mode === 'edit';
    $btnRevert.hidden = mode !== 'edit';
    setMetaExpanded(mode === 'new');
    clearStatus();

    if (mode === 'edit') {
      $songIdInput.value = '';
      oembedSuggest = null;
      $ytSuggestBar.hidden = true;
      refreshOutputs();
      const songId = targetSongId || $songSelect.value || (SONGS[0] && SONGS[0].id);
      loadExistingSong(songId);
    } else {
      songLoadVersion += 1;
      detectedVideoDuration = 0;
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
        syllableLines = [];
        syllableStatus = 'draft';
        syllableSource = 'edSyllableSourceSeeded';
        wordLines = [];
        wordSource = 'edWordSourceSeeded';
        releaseI18n($draftBadge);
        $draftBadge.textContent = '';
      }
      activeRowIndex = 0;
      activeSyllableLoc = { lineIdx: 0, sylIdx: 0 };
      activeWordLoc = { lineIdx: 0, wordIdx: 0 };
      renderLinesEditor();
      if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
      if (timecodeLayer === 'syllable' || timecodeLayer === 'word') {
        setTimecodeLayer(timecodeLayer);
      }
      const vid = extractYouTubeId($youtubeInput.value);
      $songIdInput.value = youtubeSongId(vid);
      refreshOutputs();
      loadPreviewVideo(vid);
      if (vid) fetchYouTubeSuggestion(vid);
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

  function handleInvalidSubmit(v) {
    showStatus(tr('edFixChecklistFirst'), true);
    if (!v.titleOk) focusFixForCheck('title');
    else if (!v.videoOk || !v.songIdOk) focusFixForCheck('video');
    else if (!v.linesOk || !v.timedOk) focusFixForCheck('lines');
    else if (!v.orderOk) focusFixForCheck('order');
  }

  $btnPrimaryPr.addEventListener('click', async () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const v = getValidation();
    if (!v.ready) {
      handleInvalidSubmit(v);
      return;
    }

    if (timecodeLayer === 'syllable') {
      const jsonStr = generateSyllableJson();
      await copyText(jsonStr);
      if (syllableHasFile) {
        const editUrl = `https://github.com/${REPO}/edit/main/songs-syllables/${encodeURIComponent(v.songId)}.json`;
        window.open(editUrl, '_blank', 'noopener,noreferrer');
        showStatus(tr('edSyllableStatusCopiedEdit'));
      } else {
        const commitMsg = `Add syllable timecodes for ${$titleInput.value.trim()} (${v.songId})`;
        const base = `https://github.com/${REPO}/new/main/songs-syllables?filename=${encodeURIComponent(`${v.songId}.json`)}&message=${encodeURIComponent(commitMsg)}`;
        const fullUrl = `${base}&value=${encodeURIComponent(jsonStr)}`;
        window.open(fullUrl.length <= 7500 ? fullUrl : base, '_blank', 'noopener,noreferrer');
        showStatus(tr('edSyllableStatusOpenedNew'));
      }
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
    if (timecodeLayer === 'syllable') {
      await copyText(generateSyllableJson());
      showStatus(tr('edSyllableStatusCopied'));
      return;
    }
    if (timecodeLayer === 'word') {
      await copyText(generateWordJson());
      showStatus(tr('edWordStatusCopied'));
      return;
    }
    await copyText(generateMarkdown());
    showStatus(tr('edStatusCopiedMd'));
  });

  $btnDownloadMd.addEventListener('click', () => {
    if (viewTab === 'bulk') setViewTab('lines');
    const songId = $songIdInput.value || 'taigi-song';
    const isJson = timecodeLayer === 'word' || timecodeLayer === 'syllable';
    const content = timecodeLayer === 'syllable'
      ? generateSyllableJson()
      : timecodeLayer === 'word'
        ? generateWordJson()
        : generateMarkdown();
    const mime = isJson ? 'application/json;charset=utf-8' : 'text/markdown;charset=utf-8';
    const ext = isJson ? 'json' : 'md';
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
      handleInvalidSubmit(v);
      return;
    }
    const titleStr = $titleInput.value.trim();
    let issueTitle;
    let body;
    if (timecodeLayer === 'syllable') {
      const jsonStr = generateSyllableJson().trim();
      issueTitle = `[Syllable Timecodes] ${titleStr} (${v.songId})`;
      body = [
        `### Syllable timecode data \`songs-syllables/${v.songId}.json\``,
        '',
        '```json',
        jsonStr,
        '```',
      ].join('\n');
    } else if (timecodeLayer === 'word') {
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
  // Toolbar Roving Tabindex Fallback (when native focusgroup is unsupported)
  // ============================================================
  function initTransportToolbarNavigation() {
    if (!$transportToolbar || ('focusGroup' in HTMLElement.prototype)) return;
    const items = Array.from($transportToolbar.querySelectorAll('button'));
    if (!items.length) return;

    items.forEach((btn, i) => {
      btn.tabIndex = i === 0 ? 0 : -1;
    });

    $transportToolbar.addEventListener('focusin', ({ target }) => {
      if (items.includes(target)) {
        items.forEach((btn) => { btn.tabIndex = btn === target ? 0 : -1; });
      }
    });

    $transportToolbar.addEventListener('keydown', (e) => {
      const idx = items.indexOf(document.activeElement);
      if (idx < 0) return;
      const rtl = getComputedStyle($transportToolbar).direction === 'rtl';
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

  // ============================================================
  // Event Listeners
  // ============================================================
  $btnModeEdit.addEventListener('click', () => setMode('edit'));
  $btnModeNew.addEventListener('click', () => setMode('new'));
  $songSelect.addEventListener('change', () => loadExistingSong($songSelect.value));

  $btnOpenSongPicker?.addEventListener('click', () => {
    pickerHighlightedIdx = Math.max(0, SONGS.findIndex((s) => s.id === $songSelect.value));
    if ($songPickerSearch) $songPickerSearch.value = '';
    renderSongPickerList();
    requestAnimationFrame(() => {
      updateMobileDockVisibility();
      if ($songPickerDialog?.open) $songPickerSearch?.focus();
      $songPickerList?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    });
  });

  $songPickerSearch?.addEventListener('input', () => {
    pickerHighlightedIdx = 0;
    renderSongPickerList();
  });

  $btnClearSongPickerSearch?.addEventListener('click', () => {
    $songPickerSearch.value = '';
    pickerHighlightedIdx = 0;
    renderSongPickerList();
    $songPickerSearch.focus();
  });

  $songPickerSearch?.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (!pickerFiltered.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      pickerHighlightedIdx = (pickerHighlightedIdx + 1) % pickerFiltered.length;
      renderSongPickerList();
      $songPickerList.children[pickerHighlightedIdx]?.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      pickerHighlightedIdx = (pickerHighlightedIdx - 1 + pickerFiltered.length) % pickerFiltered.length;
      renderSongPickerList();
      $songPickerList.children[pickerHighlightedIdx]?.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const chosen = pickerFiltered[pickerHighlightedIdx];
      if (chosen) {
        loadExistingSong(chosen.song.id);
        window.PehoejiPrefs?.closeDialog('songPickerDialog');
      }
    }
  });

  $btnToggleMeta?.addEventListener('click', () => setMetaExpanded(!metaExpanded));
  $btnJumpPublish?.addEventListener('click', () => {
    $publishCard?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  });

  $btnFocusYoutubeInput?.addEventListener('click', () => {
    setMetaExpanded(true);
    $youtubeInput.focus();
    $youtubeInput.scrollIntoView({ block: 'center', behavior: 'smooth' });
  });

  $btnLoadVideo.addEventListener('click', () => {
    const id = extractYouTubeId($youtubeInput.value);
    if (!id) {
      showStatus(tr('edInvalidYoutube'), true);
      return;
    }
    clearStatus();
    loadPreviewVideo(id);
    if (mode === 'new') fetchYouTubeSuggestion(id);
    saveDraft();
    refreshOutputs();
  });

  $youtubeInput.addEventListener('input', () => {
    const vid = extractYouTubeId($youtubeInput.value);
    if (mode === 'new') {
      $songIdInput.value = youtubeSongId(vid);
      if (vid !== loadedVideoId) {
        detectedVideoDuration = 0;
        $durationInput.value = '';
      }
    }
    saveDraft();
    refreshOutputs();

    if (mode === 'new') {
      if (ytAutoDebounce) clearTimeout(ytAutoDebounce);
      ytAutoDebounce = window.setTimeout(() => {
        const latestVid = extractYouTubeId($youtubeInput.value);
        if (latestVid && latestVid !== loadedVideoId) {
          loadPreviewVideo(latestVid);
          fetchYouTubeSuggestion(latestVid);
        } else if (!latestVid) {
          loadPreviewVideo('');
          $ytSuggestBar.hidden = true;
        }
      }, 350);
    }
  });

  $btnApplyYtSuggest?.addEventListener('click', () => {
    if (!oembedSuggest) return;
    if (!$titleInput.value.trim() && oembedSuggest.title) $titleInput.value = oembedSuggest.title;
    if (!$artistInput.value.trim() && oembedSuggest.author) $artistInput.value = oembedSuggest.author;
    $ytSuggestBar.hidden = true;
    saveDraft();
    refreshOutputs();
  });

  [$titleInput, $artistInput, $coverArtistsInput].forEach((input) => {
    input.addEventListener('input', () => {
      saveDraft();
      refreshOutputs();
    });
  });

  // Scrubber & Transport
  $seekSlider?.addEventListener('pointerdown', () => { isScrubbing = true; });
  $seekSlider?.addEventListener('pointerup', () => { isScrubbing = false; });
  $seekSlider?.addEventListener('input', () => {
    const val = Number($seekSlider.value) || 0;
    syncSliderUI(val, Number($seekSlider.max) || 100);
    syncLivePlaybackUI(val);
    syncStampUI(val);
  });
  $seekSlider?.addEventListener('change', () => {
    isScrubbing = false;
    seekPlayer(Number($seekSlider.value) || 0, false);
  });

  function togglePlayPause() {
    if (!player || !playerReady) return;
    try {
      if (player.getPlayerState() === 1) player.pauseVideo();
      else player.playVideo();
    } catch (_) {}
  }

  $btnPlayPause.addEventListener('click', togglePlayPause);
  $btnDockPlayPause?.addEventListener('click', togglePlayPause);

  $btnRewind3?.addEventListener('click', () => {
    seekPlayer(Math.max(0, getCurrentVideoFloat() - 3), false);
  });

  $btnReplayCue?.addEventListener('click', replayActiveCue);

  $speedButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const rate = Number(btn.dataset.edSpeed) || 1;
      currentPlaybackRate = rate;
      $speedButtons.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
      if (player && playerReady && typeof player.setPlaybackRate === 'function') {
        try { player.setPlaybackRate(rate); } catch (_) {}
      }
    });
  });

  function stampCurrentLayer() {
    if (timecodeLayer === 'syllable') stampActiveSyllable();
    else if (timecodeLayer === 'word') stampActiveWord();
    else stampRow(activeRowIndex);
  }

  function nudgeCurrentLayer(sign) {
    if (timecodeLayer === 'syllable') nudgeActiveSyllable(sign * 0.05);
    else if (timecodeLayer === 'word') nudgeActiveWord(sign * 0.1);
    else nudgeActive(sign * 1);
  }

  $btnStampActive.addEventListener('click', stampCurrentLayer);
  $btnDockStamp?.addEventListener('click', stampCurrentLayer);
  $btnNudgeBack.addEventListener('click', () => nudgeCurrentLayer(-1));
  $btnNudgeFwd.addEventListener('click', () => nudgeCurrentLayer(1));
  $btnDockNudgeBack?.addEventListener('click', () => nudgeCurrentLayer(-1));
  $btnDockNudgeFwd?.addEventListener('click', () => nudgeCurrentLayer(1));
  $btnPrevCue?.addEventListener('click', () => stepActiveCue(-1));
  $btnNextCue?.addEventListener('click', () => stepActiveCue(1));
  $btnDockTop?.addEventListener('click', () => {
    $syncDeck?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  });

  $btnLayerSentence.addEventListener('click', () => setTimecodeLayer('sentence'));
  $btnLayerSyllable.addEventListener('click', () => setTimecodeLayer('syllable'));
  $btnLayerWord.addEventListener('click', () => setTimecodeLayer('word'));

  $btnSyllablePrev?.addEventListener('click', () => stepActiveSyllable(-1));
  $btnSyllableNext?.addEventListener('click', () => stepActiveSyllable(1));
  $btnSyllableRestore?.addEventListener('click', () => setTimecodeLayer('syllable', { restoreFile: true }));
  $btnSyllableSeedAuto?.addEventListener('click', () => {
    syncSyllableLinesWithSentences({ forceSeed: true });
    syllableSource = 'edSyllableSourceDraft';
    renderSyllableLinesEditor(false);
    saveDraft();
    refreshOutputs();
  });
  $btnSyllableStatusToggle?.addEventListener('click', () => {
    syllableStatus = syllableStatus === 'reviewed' ? 'draft' : 'reviewed';
    syllableSource = 'edSyllableSourceDraft';
    saveDraft();
    refreshOutputs();
  });

  $btnWordPrev.addEventListener('click', () => stepActiveWord(-1));
  $btnWordNext.addEventListener('click', () => stepActiveWord(1));
  $btnWordFromSyllables?.addEventListener('click', deriveWordLinesFromSyllables);
  $btnWordRestore.addEventListener('click', () => setTimecodeLayer('word', { restoreFile: true }));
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

  function shiftAllTimestamps(delta) {
    if (viewTab === 'bulk') lines = parseBulkText($bulkTextarea.value);
    lines = lines.map((l) => (l.start > 0 ? { ...l, start: Math.max(1, l.start + delta) } : l));
    if (viewTab === 'bulk') $bulkTextarea.value = linesToBulkText(lines);
    else renderLinesEditor();
    saveDraft();
    refreshOutputs();
    showStatus(tr('edStatusShifted', { delta: delta > 0 ? `+${delta}` : String(delta) }));
  }

  $btnShiftBack?.addEventListener('click', () => shiftAllTimestamps(-1));
  $btnShiftFwd?.addEventListener('click', () => shiftAllTimestamps(1));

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
      oembedSuggest = null;
      $ytSuggestBar.hidden = true;
      lines = [{ start: 0, poj: '' }];
      syllableLines = [];
      syllableStatus = 'draft';
      wordLines = [];
      renderLinesEditor();
      if (timecodeLayer === 'syllable') renderSyllableLinesEditor(false);
      if (timecodeLayer === 'word') renderWordLinesEditor(false);
      if (viewTab === 'bulk') $bulkTextarea.value = '';
      loadPreviewVideo('');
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
      stampCurrentLayer();
    } else if (e.key === 'r' || e.key === 'R') {
      e.preventDefault();
      replayActiveCue();
    } else if (e.key === '[') {
      e.preventDefault();
      nudgeCurrentLayer(-1);
    } else if (e.key === ']') {
      e.preventDefault();
      nudgeCurrentLayer(1);
    } else if (e.key === ' ' && tag !== 'BUTTON' && tag !== 'A') {
      e.preventDefault();
      togglePlayPause();
    }
  });

  // Mobile quick-stamp bottom dock visibility when main sync deck scrolls above viewport
  function updateMobileDockVisibility() {
    if (!$mobileDock) return;
    const isNarrow = window.innerWidth < 980;
    const modalOpen = Boolean(document.querySelector('dialog[open]'));
    if (isNarrow && $syncDeck) {
      deckOutOfView = $syncDeck.getBoundingClientRect().bottom < 72;
    } else {
      deckOutOfView = false;
    }
    $mobileDock.hidden = !(isNarrow && deckOutOfView && !modalOpen);
  }

  function initMobileDockObserver() {
    if (!$syncDeck || !$mobileDock) return;
    if ('IntersectionObserver' in window) {
      const obs = new IntersectionObserver(() => {
        updateMobileDockVisibility();
      }, { threshold: 0 });
      obs.observe($syncDeck);
    }
    window.addEventListener('scroll', updateMobileDockVisibility, { passive: true });
    window.addEventListener('resize', updateMobileDockVisibility, { passive: true });
    document.addEventListener('toggle', updateMobileDockVisibility, true);
    document.addEventListener('close', updateMobileDockVisibility, true);
    if (typeof MutationObserver === 'function') {
      const dlgObs = new MutationObserver(updateMobileDockVisibility);
      document.querySelectorAll('dialog').forEach((dlg) => {
        dlgObs.observe(dlg, { attributes: true, attributeFilter: ['open'] });
      });
    }
  }

  if (window.PehoejiI18n) {
    window.PehoejiI18n.onChange(() => {
      renderLinesEditor();
      if (timecodeLayer === 'syllable') renderSyllableLinesEditor(false);
      if (timecodeLayer === 'word') renderWordLinesEditor(false);
      if ($songPickerDialog?.open) renderSongPickerList();
      if (lastPlayerError) showPlayerFallback(lastPlayerError.code, lastPlayerError.videoId);
      setMetaExpanded(metaExpanded);
      updatePlayLabel();
      refreshOutputs();
    });
  }

  // ============================================================
  // Boot
  // ============================================================
  function boot() {
    populateSongSelect();
    initTransportToolbarNavigation();
    initMobileDockObserver();
    setViewTab(viewTab);
    if (timecodeLayer === 'sentence') setTimecodeLayer('sentence');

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
