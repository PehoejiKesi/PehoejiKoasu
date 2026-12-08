/* ============================================================
   Pehoeji Koasu — Shared Song Catalog & Tag Metadata
   Loaded by both index.html (Songbook) and editor.html (Add / Edit PR Studio)
   ============================================================ */
window.PEHOEJI_REPO = 'PehoejiKesi/PehoejiKoasu';

window.PEHOEJI_PARSE_COVER_ARTISTS = (value) => {
  if (!value) return [];
  try {
    const names = JSON.parse(value);
    if (!Array.isArray(names)) return [];
    return [...new Set(names.filter((name) => typeof name === 'string').map((name) => name.trim().normalize('NFC')).filter(Boolean))];
  } catch (_) {
    return [];
  }
};

window.PEHOEJI_SONGS = [
  { id: 'Jb3z-jMUdBk', file: 'wu-zi-de-qing-pi',    title: '無字的情批',         artist: '黃乙玲',                 duration: 260, wordTiming: true },
  { id: 'Yab1kdVR8KE', file: 'waves-wandering',     title: '《浪流連》',         artist: '茄子蛋',                 duration: 258, wordTiming: true },
  { id: 'DeDYZk992Lg', file: 'song-of-life',        title: '《人生的歌》',       artist: '黃乙玲',       duration: 275, wordTiming: true },
  { id: 'pFcTW7j1K0E', file: 'rift',                title: '《必巡》',           artist: '曾瑋中',                 duration: 265, wordTiming: true },
  { id: 'y1yEIgpq7GY', file: 'sound-of-rainfall',   title: '《落雨聲》',         artist: '江蕙',                   duration: 294, wordTiming: true },
  { id: 'hsqdQa_fUzY', file: 'ruthless',            title: '《心狠手辣》',       artist: '江蕙',                   duration: 300, wordTiming: true },
  { id: 'z4HoPNWrmRY', file: 'please-take-care',    title: '《請你保重》',       artist: '施文彬 + 秀蘭瑪雅',      duration: 296, wordTiming: true },
  { id: 'lWpzoG_r9Xc', file: 'no-reason-to-love',   title: '《愛你無條件》',     artist: '黃乙玲',                 duration: 276, wordTiming: true },
  { id: 'PaAQlKhJbH4', file: 'express-love-letter', title: '《愛情的限時批》',   artist: '伍佰 & 萬芳',            duration: 231, wordTiming: true },
  { id: 'FgsSsyIETTk', file: 'grandmas-words',      title: '《阿嬤的話》',       artist: '蕭煌奇',                 duration: 287, wordTiming: true },
  { id: 'YnpsrgZS4FQ', file: 'dream-love-words',    title: '《夢中的情話》',     artist: '江蕙、阿杜',   duration: 289, wordTiming: true },
  { id: 'N0_1iFy91bc', file: 'you-chou',            title: '《憂愁》',           artist: '小安', duration: 242, wordTiming: true },
  { id: 'wCRJwwxFNNY', file: 'love-hurts',          title: '《愛到才知痛》',     artist: '黃乙玲',                 duration: 261, wordTiming: true },
  { id: 'wv3010ZfMxI', file: 'nothing-can-stop',    title: '《愛到無命不知驚》', artist: '王識賢',                 duration: 224, wordTiming: true },
  { id: 'oGjSgb1c5fs', file: 'chia-moe-nan-a',      title: '《查某囡仔》',       artist: '李千那',        duration: 305, wordTiming: true },
  { id: 'wQbA60qD7rA', file: 'wu-mian',             title: '《無眠》',           artist: '蘇打綠',                 duration: 228, wordTiming: true },
  { id: '0vEbSYjqYmw', file: 'rootless-sunflower',  title: '《無根的日頭花》',   artist: '蘇明淵',            duration: 288, wordTiming: true },
  { id: 'fSjAyvVu4A4', file: 'ke-au',               title: '《家後》',           artist: '江蕙',          duration: 251, wordTiming: true },
  { id: 'gn270DyRon4', file: 'come-back-to-me',     title: '《傷心酒店》',       artist: '江蕙 & 施文彬',          duration: 246, wordTiming: true },
  { id: 'XaGs8W6MNpM', file: 'little-umbrella',     title: '《一支小雨傘》',     artist: '洪榮宏',               duration: 163, wordTiming: true },
  { id: 'bguNfb1Owq4', file: 'tearful-cha-cha',     title: '《含淚跳恰恰》',     artist: 'Jeannie Hsieh',          duration: 179, wordTiming: true },
];
