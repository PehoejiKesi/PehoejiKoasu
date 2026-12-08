/* ============================================================
   Pehoeji Koasu — i18n (Traditional Chinese zh-Hant & English)
   ============================================================ */
(() => {
  const LANG_KEY = 'poj-lang';

  const STRINGS = {
    'zh-Hant': {
      // Brand & Navigation
      brandSubSongs: '白話字台語歌詞',
      brandSubWords: '白話字字彙',
      pageTitleSongs: 'Pe̍h-ōe-jī Koa-sû — 台語白話字歌詞',
      pageTitleWords: '字詞牆 — Pe̍h-ōe-jī Koa-sû 台語白話字字彙',
      skipToPlayer: '跳至歌曲播放器',
      skipToWordWall: '跳至白話字字詞牆',
      primaryNavAria: '主導覽',
      navSongs: '歌曲',
      navWords: '字詞牆',
      navWordsShort: '字詞',
      navAddSong: '新增歌曲',
      navDisplay: '顯示',
      navDisplayAria: '顯示設定',
      langToggleTitle: '切換介面語言（繁體中文 / English）',
      langToggleLabel: 'EN',

      // Songbook rail
      songbookTitle: '歌單',
      mobileSongbookDefault: '歌單 (21)',
      tagBarAria: '依標籤篩選歌曲',
      closeSongbook: '關閉歌單',
      songsCount: ({ total }) => `${total} 首歌`,
      songsCountFiltered: ({ shown, total }) => `${shown} / ${total} 首`,
      searchLabel: '以歌名、歌手、標籤或白話字歌詞搜尋歌曲',
      searchPlaceholder: '搜尋歌名、歌手或白話字歌詞…',
      clearSearch: '清除搜尋',
      clearFilter: '清除篩選',
      filteredBy: ({ parts, shown }) => `篩選：${parts}（${shown} 首）`,
      noSongsMatch: '沒有符合條件的歌曲。',
      showAllSongs: ({ total }) => `顯示全部 ${total} 首歌`,
      filterByTagTitle: ({ tag }) => `篩選標籤：${tag}`,
      linesBadge: ({ count }) => `${count} 句`,

      // Stage & Player
      loadingSongbook: '載入歌單中…',
      loadingLyrics: '載入歌詞中…',
      noLyricsYet: '此歌曲尚無歌詞。',
      loadError: '無法載入此歌曲，請重新整理或選擇其他歌曲。',
      bestFit: '全螢幕',
      exitFit: '離開',
      bestFitTitle: '最佳全螢幕學習模式 (F)',
      reloadSong: '重新載入歌曲',
      seekLabel: '拖曳影片播放進度',
      seekValueText: ({ cur, max }) => `${cur} / ${max}`,
      play: '播放',
      pause: '暫停',
      playAria: '播放影片',
      pauseAria: '暫停影片',
      playPauseTitle: '播放／暫停 (空白鍵)',
      prevLine: '上一句',
      prevLineTitle: '上一句 (←)',
      nextLine: '下一句',
      nextLineTitle: '下一句 (→)',
      replayLine: '重播',
      replayAria: '重播本句',
      replayTitle: '重播本句 (R)',
      loopLine: '循環',
      loopAria: '循環本句',
      loopTitle: '循環本句 (L)',
      speedAria: '播放速度',
      sync: '對時',
      syncAria: '字幕對時工具',
      syncTitle: '對照影片字幕檢查或調整時間碼',
      fallbackDefault: '內嵌 YouTube 播放器無法於此載入影片。',
      openOnYoutube: '前往 YouTube 觀看',

      // Now Lyric Spotlight
      nextTag: '下一句',
      ready: '準備就緒',
      noLyrics: '無歌詞',
      selectSongPrompt: '請選擇一首歌曲以檢視白話字歌詞。',
      introPos: ({ total }) => `前奏 · 共 ${total} 句`,
      introText: ({ start }) => `前奏中，第一句於 ${start} 開始`,
      linePos: ({ cur, total }) => `第 ${cur} / ${total} 句`,

      // Sync Panel
      syncPanelTitle: '字幕對時工具',
      syncDefaultHint: '看著影片字幕，在當前句開始時按 T（或點擊「標記時間」）。',
      stampLine: '標記時間 (T)',
      copyMarkdown: '複製歌詞時間碼',
      resetTiming: '還原',
      stampedMsg: ({ idx, ts, next }) => `已標記第 ${idx} 句為 ${ts}，準備標記第 ${next} 句。`,
      nudgedMsg: ({ idx, ts }) => `已將第 ${idx} 句調整為 ${ts}。`,
      copiedMsg: ({ count, file }) => `已複製 ${count} 句時間碼歌詞（songs/${file}.md）。`,
      clipboardFail: '無法存取剪貼簿，已輸出至瀏覽器主控台。',
      restoredMsg: '已還原為原始時間碼。',

      // Lyrics & Word Inspector
      lyricsHeading: 'Pe̍h-ōe-jī 白話字歌詞',
      lyricsStatusTimed: ({ count }) => `共 ${count} 句同步白話字歌詞 — 點擊任一句跳轉`,
      lyricsStatusReading: ({ count }) => `共 ${count} 句白話字歌詞（閱讀順序 — 可用對時工具標記時間）`,
      jumpToLine: ({ ts, poj }) => `跳至 ${ts}：${poj}`,
      lineVocabLabel: '本句字詞',
      wordStats: ({ count, songs }) => ` — 共出現 ${count} 次，收錄於 ${songs} 首歌`,
      wordStatsFallback: ' — 白話字詞彙',
      filterSongsWithWord: '篩選含此字的歌曲',
      viewOnWordWall: '在字詞牆檢視',
      closeInspector: '關閉字詞資訊',

      // Fallback errors
      ytErr2: '無效的 YouTube 影片代碼。',
      ytErr5: '此瀏覽器的 HTML5 播放器發生錯誤。',
      ytErr100: '此 YouTube 影片已被移除或設為私人。',
      ytErr101: '影片擁有者不允許嵌入式播放。',
      ytErr153: 'YouTube 拒絕此本地位址的嵌入來源，請改用 localhost 或直接前往 YouTube 觀看。',
      ytErrOther: ({ code }) => `YouTube 播放器回報錯誤代碼 ${code}。`,

      // Word Wall page
      wordWallTitle: 'Pe̍h-ōe-jī 白話字字詞牆',
      wordWallLead: '收錄歌單中所有台語白話字詞彙。篩選時可不打聲調符號（例如 ',
      wordWallLeadEnd: '），點擊任一字詞即可開啟包含該字的歌曲。',
      statUnique: '不重複白話字詞',
      statSongs: '台語歌曲',
      statTokens: '總詞次',
      topWordsHeading: '最常出現的字詞',
      wordSearchLabel: '篩選白話字詞彙',
      wordSearchPlaceholder: '篩選白話字詞（例：tioh、ho、sim）…',
      clearWordFilter: '清除字詞篩選',
      lexiconControlsAria: '篩選與排序字詞',
      tierBarAria: '依出現頻率篩選',
      tierAll: '全部',
      tierCore: '核心 (10+)',
      tierCommon: '常見 (3–9)',
      tierRare: '罕見 (1–2)',
      sortLabel: '排序',
      sortFreq: '出現次數最多',
      sortSongs: '跨曲數最多',
      sortAlpha: '字母順序 A–Z',
      loadingVocab: '載入字詞資料中…',
      failedVocab: '無法載入字詞資料，請重新整理再試。',
      wordResultCount: ({ shown, total }) => `顯示 ${shown} / ${total} 個字詞`,
      wordResultHint: '點擊任一字詞開啟相關歌曲',
      noWordsMatch: '沒有符合篩選條件的白話字詞。',
      resetFilters: '重設篩選',
      songCountUnit: ({ n }) => `${n} 首歌`,

      // Dialogs & Footer
      displayTitle: '顯示設定',
      closeDisplay: '關閉顯示設定',
      prefLang: '介面語言',
      prefLangHint: '選擇網站介面顯示語言（歌詞一律維持純白話字）。',
      prefAppearance: '外觀主題',
      prefAppearanceHint: '預設跟隨裝置深淺色，或為本站固定淺色／深色模式。',
      themeSystem: ({ mode }) => `自動（${mode === 'dark' ? '深色' : '淺色'}）`,
      themeLight: '淺色',
      themeDark: '深色',
      prefSize: '歌詞字體大小',
      sizeSm: '精巧',
      sizeMd: '標準',
      sizeLg: '大字',
      prefAutoScroll: '自動捲動至當前句',
      prefAutoScrollHint: '播放時將正在唱的歌詞保持在畫面中央。',
      prefSyncMode: '字幕對時工具',
      prefSyncModeHint: '在播放器下方顯示時間碼標記與微調工具，供校對歌詞時間使用。',
      closeSyncPanel: '關閉字幕對時工具',

      guideTitle: '如何新增台語歌曲',
      closeGuide: '關閉說明',
      guideIntroHtml: '<span class="poj">Pe̍h-ōe-jī Koa-sû</span> 為靜態網站，所有歌曲皆以 Markdown 檔案存放於 <code>songs/</code> 資料夾。',
      guideStep1: '在 <code>songs/&lt;slug&gt;.md</code> 建立檔案，填入 YAML 標頭（<code>videoId</code>、<code>title</code>、<code>artist</code>、<code>duration</code>）與 <code>[M:SS] POJ</code> 歌詞。',
      guideStep2: '在 <code>js/app.js</code> 的 <code>SONGS</code> 陣列中登記該首歌曲。',
      guideStep3: '執行 <code>python3 scripts/build_words.py</code> 更新字詞牆索引（<code>data/words.json</code>）。',
      guideStep4: '提交並推送到 <code>main</code> 分支，GitHub Pages 會自動發布更新。',
      guideViewSource: '檢視完整 ADD_SONG.md 文件',

      footerSongbook: '歌單',
      footerWordWall: '字詞牆',
      footerAddSong: '如何新增歌曲',
      footerNotice: '僅供台語 <span class="poj">Pe̍h-ōe-jī</span>（白話字／POJ）教學與學習使用。所有歌曲版權歸原創作者及演唱者所有，YouTube 影片依 YouTube 服務條款嵌入播放。',

      // Announcements
      annLoaded: ({ title }) => `已載入 ${title}`,
      annFiltered: ({ shown, total }) => `顯示 ${shown} / ${total} 首歌曲`,
      annLoopOn: '已開啟單句循環',
      annLoopOff: '已關閉單句循環',
      annSpeed: ({ rate }) => `播放速度 ${rate} 倍`,
      annSyncOn: '已開啟字幕對時工具',
      annSyncOff: '已關閉字幕對時工具',
      annFocusOn: '已進入最佳全螢幕模式',
      annFocusOff: '已離開全螢幕模式',
      annCopied: '已複製時間碼歌詞至剪貼簿',

      // Tag labels
      tags: {
        '': '全部',
        '1980s': '1980年代',
        '1990s': '1990年代',
        '2000s': '2000年代',
        duet: '對唱',
        female: '女聲',
        male: '男聲',
        group: '團體',
        love: '情歌',
        family: '親情',
        ballad: '抒情',
        rock: '搖滾',
        folk: '民謠',
        jazz: '爵士',
        indie: '獨立',
        acapella: '人聲合唱',
        dance: '舞曲',
        life: '人生',
      },
      originalPrefix: '原唱：',
    },

    en: {
      brandSubSongs: 'Taigi POJ Song Lyrics',
      brandSubWords: 'POJ Vocabulary',
      pageTitleSongs: 'Pe̍h-ōe-jī Koa-sû — Taigi POJ Song Lyrics',
      pageTitleWords: 'Word Wall — Pe̍h-ōe-jī Koa-sû Vocabulary',
      skipToPlayer: 'Skip to song player',
      skipToWordWall: 'Skip to Word Wall',
      primaryNavAria: 'Primary',
      navSongs: 'Songs',
      navWords: 'Word Wall',
      navWordsShort: 'Words',
      navAddSong: 'Add a Song',
      navDisplay: 'Display',
      navDisplayAria: 'Display settings',
      langToggleTitle: 'Switch interface language (Traditional Chinese / English)',
      langToggleLabel: '繁體',

      songbookTitle: 'Songbook',
      mobileSongbookDefault: 'Songbook (21)',
      tagBarAria: 'Filter songs by tag',
      closeSongbook: 'Close songbook',
      songsCount: ({ total }) => `${total} songs`,
      songsCountFiltered: ({ shown, total }) => `${shown} of ${total}`,
      searchLabel: 'Search songs by title, artist, tag, or POJ lyrics',
      searchPlaceholder: 'Search title, artist, or POJ lyrics…',
      clearSearch: 'Clear search',
      clearFilter: 'Clear filter',
      filteredBy: ({ parts, shown }) => `Filtered by ${parts} (${shown} ${shown === 1 ? 'song' : 'songs'})`,
      noSongsMatch: 'No songs match your filter.',
      showAllSongs: ({ total }) => `Show all ${total} songs`,
      filterByTagTitle: ({ tag }) => `Filter songbook by ${tag}`,
      linesBadge: ({ count }) => `${count} lines`,

      loadingSongbook: 'Loading songbook…',
      loadingLyrics: 'Loading lyrics…',
      noLyricsYet: 'No lyrics available for this song yet.',
      loadError: 'Could not load this song file. Try reloading or choosing another song.',
      bestFit: 'Best fit',
      exitFit: 'Exit fit',
      bestFitTitle: 'Full-screen best-fit learning mode (F)',
      reloadSong: 'Reload current song',
      seekLabel: 'Seek video position',
      seekValueText: ({ cur, max }) => `${cur} of ${max}`,
      play: 'Play',
      pause: 'Pause',
      playAria: 'Play video',
      pauseAria: 'Pause video',
      playPauseTitle: 'Play / Pause (Space)',
      prevLine: 'Previous line',
      prevLineTitle: 'Previous line (←)',
      nextLine: 'Next line',
      nextLineTitle: 'Next line (→)',
      replayLine: 'Replay',
      replayAria: 'Replay current line',
      replayTitle: 'Replay current line (R)',
      loopLine: 'Loop',
      loopAria: 'Loop current line',
      loopTitle: 'Loop current line (L)',
      speedAria: 'Playback speed',
      sync: 'Sync',
      syncAria: 'Sync timecodes',
      syncTitle: 'Check and adjust line timecodes against on-screen subtitles',
      fallbackDefault: 'The embedded YouTube player could not load this video here.',
      openOnYoutube: 'Open video on YouTube',

      nextTag: 'Next',
      ready: 'Ready',
      noLyrics: 'No lyrics',
      selectSongPrompt: 'Select a song to view Pe̍h-ōe-jī lyrics.',
      introPos: ({ total }) => `Intro · ${total} lines`,
      introText: ({ start }) => `Instrumental intro — first line at ${start}`,
      linePos: ({ cur, total }) => `Line ${cur} of ${total}`,

      syncPanelTitle: 'Timecode sync',
      syncDefaultHint: 'Watch the on-screen subtitle and press T (or Stamp) when the active line begins.',
      stampLine: 'Stamp line (T)',
      copyMarkdown: 'Copy Markdown',
      resetTiming: 'Reset',
      stampedMsg: ({ idx, ts, next }) => `Stamped line ${idx} at ${ts}. Ready for line ${next}.`,
      nudgedMsg: ({ idx, ts }) => `Line ${idx} adjusted to ${ts}.`,
      copiedMsg: ({ count, file }) => `Copied ${count} timed lines for songs/${file}.md.`,
      clipboardFail: 'Clipboard unavailable — output logged to console.',
      restoredMsg: 'Restored original timestamps.',

      lyricsHeading: 'Pe̍h-ōe-jī Lyrics',
      lyricsStatusTimed: ({ count }) => `${count} synced POJ lines — select any line to jump`,
      lyricsStatusReading: ({ count }) => `${count} POJ lines (reading order — use Sync to stamp timestamps)`,
      jumpToLine: ({ ts, poj }) => `Jump to ${ts}: ${poj}`,
      lineVocabLabel: 'Line vocabulary',
      wordStats: ({ count, songs }) => ` — ${count} uses across ${songs} ${songs === 1 ? 'song' : 'songs'}`,
      wordStatsFallback: ' — Pe̍h-ōe-jī vocabulary token',
      filterSongsWithWord: 'Filter songs with word',
      viewOnWordWall: 'View on Word Wall',
      closeInspector: 'Close word inspector',

      ytErr2: 'Invalid video ID.',
      ytErr5: 'HTML5 player error in this browser.',
      ytErr100: 'This YouTube video was removed or marked private.',
      ytErr101: 'Embedding is restricted by the video owner.',
      ytErr153: 'YouTube rejected the embed origin on this local address. Try opening via localhost or directly on YouTube.',
      ytErrOther: ({ code }) => `YouTube player reported error ${code}.`,

      wordWallTitle: 'Pe̍h-ōe-jī Word Wall',
      wordWallLead: 'Every vocabulary token extracted from the Taigi songbook. Type with or without tone marks (e.g. ',
      wordWallLeadEnd: ') and select any word to hear it in context.',
      statUnique: 'Unique POJ words',
      statSongs: 'Taigi songs',
      statTokens: 'Total lyric tokens',
      topWordsHeading: 'Most frequent words',
      wordSearchLabel: 'Filter Pe̍h-ōe-jī words',
      wordSearchPlaceholder: 'Filter POJ words (e.g. tioh, ho, sim)…',
      clearWordFilter: 'Clear word filter',
      lexiconControlsAria: 'Filter and sort vocabulary',
      tierBarAria: 'Filter by frequency tier',
      tierAll: 'All',
      tierCore: 'Core (10+)',
      tierCommon: 'Common (3–9)',
      tierRare: 'Rare (1–2)',
      sortLabel: 'Sort',
      sortFreq: 'Most frequent',
      sortSongs: 'Most songs',
      sortAlpha: 'A–Z',
      loadingVocab: 'Loading vocabulary…',
      failedVocab: 'Failed to load vocabulary data. Reload to try again.',
      wordResultCount: ({ shown, total }) => `Showing ${shown} of ${total} words`,
      wordResultHint: 'Select any word to open matching songs',
      noWordsMatch: 'No Pe̍h-ōe-jī words match your filter.',
      resetFilters: 'Reset filters',
      songCountUnit: ({ n }) => `${n} ${n === 1 ? 'song' : 'songs'}`,

      displayTitle: 'Display preferences',
      closeDisplay: 'Close display preferences',
      prefLang: 'Interface language',
      prefLangHint: 'Choose UI language (song lyrics always remain pure Pe̍h-ōe-jī).',
      prefAppearance: 'Appearance',
      prefAppearanceHint: 'Follows your device theme by default, or pin light or dark for this site.',
      themeSystem: ({ mode }) => `System (${mode})`,
      themeLight: 'Light',
      themeDark: 'Dark',
      prefSize: 'Lyric text size',
      sizeSm: 'Compact',
      sizeMd: 'Standard',
      sizeLg: 'Large',
      prefAutoScroll: 'Auto-scroll active line',
      prefAutoScrollHint: 'Keep the current lyric centered while playing.',
      prefSyncMode: 'Timecode sync tool',
      prefSyncModeHint: 'Show the lyric timestamp editor below the video to check or adjust timing.',
      closeSyncPanel: 'Close timecode sync tool',

      guideTitle: 'How to add a Taigi song',
      closeGuide: 'Close guide',
      guideIntroHtml: '<span class="poj">Pe̍h-ōe-jī Koa-sû</span> is a static site powered by Markdown song files in <code>songs/</code>.',
      guideStep1: 'Create <code>songs/&lt;slug&gt;.md</code> with YAML front matter (<code>videoId</code>, <code>title</code>, <code>artist</code>, <code>duration</code>) and <code>[M:SS] POJ</code> lyric lines.',
      guideStep2: 'Register the song entry in <code>js/app.js</code> under <code>SONGS</code>.',
      guideStep3: 'Run <code>python3 scripts/build_words.py</code> to refresh the Word Wall index (<code>data/words.json</code>).',
      guideStep4: 'Commit and push to <code>main</code> — GitHub Pages publishes automatically.',
      guideViewSource: 'View full ADD_SONG.md source',

      footerSongbook: 'Songbook',
      footerWordWall: 'Word Wall',
      footerAddSong: 'How to add a song',
      footerNotice: 'Educational use only for learning Taigi <span class="poj">Pe̍h-ōe-jī</span> (POJ) Roman Orthography. All song rights belong to their original creators and performers. YouTube videos are embedded under YouTube\'s Terms of Service.',

      annLoaded: ({ title }) => `Loaded ${title}`,
      annFiltered: ({ shown, total }) => `Showing ${shown} of ${total} songs`,
      annLoopOn: 'Line loop enabled',
      annLoopOff: 'Line loop disabled',
      annSpeed: ({ rate }) => `Playback speed ${rate}x`,
      annSyncOn: 'Timecode sync editor opened',
      annSyncOff: 'Timecode sync editor closed',
      annFocusOn: 'Entered best-fit full screen mode',
      annFocusOff: 'Exited best-fit mode',
      annCopied: 'Copied timed lyrics to clipboard',

      tags: {
        '': 'All',
        '1980s': '1980s',
        '1990s': '1990s',
        '2000s': '2000s',
        duet: 'Duet',
        female: 'Female',
        male: 'Male',
        group: 'Group',
        love: 'Love',
        family: 'Family',
        ballad: 'Ballad',
        rock: 'Rock',
        folk: 'Folk',
        jazz: 'Jazz',
        indie: 'Indie',
        acapella: 'Acapella',
        dance: 'Dance',
        life: 'Life',
      },
      originalPrefix: 'Original: ',
    },
  };

  function safeGet(key) {
    try { return localStorage.getItem(key); } catch (_) { return null; }
  }
  function safeSet(key, val) {
    try {
      if (val === null || val === undefined) localStorage.removeItem(key);
      else localStorage.setItem(key, val);
    } catch (_) {}
  }

  let currentLang = (() => {
    try {
      const urlLang = new URLSearchParams(window.location.search).get('lang');
      if (urlLang === 'en') return 'en';
      if (urlLang === 'zh-Hant' || urlLang === 'zh' || urlLang === 'zh-TW') return 'zh-Hant';
    } catch (_) {}
    const stored = safeGet(LANG_KEY);
    if (stored === 'zh-Hant' || stored === 'en') return stored;
    return 'zh-Hant';
  })();

  const listeners = new Set();

  function t(key, params = {}) {
    const dict = STRINGS[currentLang] || STRINGS['zh-Hant'];
    const val = dict[key];
    if (typeof val === 'function') return val(params);
    if (val !== undefined) return val;
    const fallback = STRINGS.en[key];
    if (typeof fallback === 'function') return fallback(params);
    return fallback !== undefined ? fallback : key;
  }

  function formatTag(tag) {
    const dict = STRINGS[currentLang] || STRINGS['zh-Hant'];
    if (tag && tag.startsWith('original:')) {
      return dict.originalPrefix + tag.slice('original:'.length);
    }
    return (dict.tags && dict.tags[tag]) || tag;
  }

  function applyStaticDom() {
    document.documentElement.lang = currentLang === 'zh-Hant' ? 'zh-Hant-TW' : 'en';

    const pageTitleKey = document.body && document.body.dataset.pageTitle;
    if (pageTitleKey && !document.body.dataset.customTitle) {
      document.title = t(pageTitleKey);
    }

    document.querySelectorAll('[data-i18n]').forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    document.querySelectorAll('[data-i18n-html]').forEach((el) => {
      el.innerHTML = t(el.dataset.i18nHtml);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder));
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((el) => {
      el.setAttribute('aria-label', t(el.dataset.i18nAria));
    });
    document.querySelectorAll('[data-i18n-title]').forEach((el) => {
      el.setAttribute('title', t(el.dataset.i18nTitle));
    });

    const toggleBtn = document.getElementById('btnLangToggle');
    if (toggleBtn) {
      toggleBtn.textContent = t('langToggleLabel');
      toggleBtn.title = t('langToggleTitle');
      toggleBtn.setAttribute('aria-label', t('langToggleTitle'));
    }

    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(btn.dataset.langChoice === currentLang));
    });
  }

  function setLang(lang) {
    if (lang !== 'zh-Hant' && lang !== 'en') return;
    currentLang = lang;
    safeSet(LANG_KEY, lang);
    applyStaticDom();
    listeners.forEach((fn) => {
      try { fn(currentLang); } catch (_) {}
    });
  }

  function toggleLang() {
    setLang(currentLang === 'zh-Hant' ? 'en' : 'zh-Hant');
  }

  function onChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  window.PehoejiI18n = {
    getLang: () => currentLang,
    setLang,
    toggleLang,
    t,
    formatTag,
    applyStaticDom,
    onChange,
  };

  function init() {
    applyStaticDom();

    const toggleBtn = document.getElementById('btnLangToggle');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', toggleLang);
    }

    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      btn.addEventListener('click', () => setLang(btn.dataset.langChoice));
    });

    window.addEventListener('storage', (e) => {
      if (e.key === LANG_KEY) {
        const stored = safeGet(LANG_KEY);
        if (stored === 'zh-Hant' || stored === 'en') {
          currentLang = stored;
          applyStaticDom();
          listeners.forEach((fn) => { try { fn(currentLang); } catch (_) {} });
        }
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
