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
  { id: 'yt-oGjSgb1c5fs', videoId: 'oGjSgb1c5fs', title: '《查某囡仔》',         artist: '李千那',        duration: 305, wordTiming: true, syllableTiming: true, published: '2026-08-30' },
  { id: 'yt-Yab1kdVR8KE', videoId: 'Yab1kdVR8KE', title: '《浪流連》',         artist: '茄子蛋',                 duration: 258, wordTiming: true, syllableTiming: true, published: '2026-04-05' },
  { id: 'yt-wv3010ZfMxI', videoId: 'wv3010ZfMxI', title: '《愛到無命不知驚》', artist: '王識賢',                 duration: 224, wordTiming: true, syllableTiming: true, published: '2025-05-14' },
  { id: 'yt-z4HoPNWrmRY', videoId: 'z4HoPNWrmRY', title: '《請你保重》',       artist: '施文彬 + 秀蘭瑪雅',      duration: 296, wordTiming: true, syllableTiming: true, published: '2024-12-18' },
  { id: 'yt-hsqdQa_fUzY', videoId: 'hsqdQa_fUzY', title: '《心狠手辣》',       artist: '江蕙',                   duration: 300, wordTiming: true, syllableTiming: true, published: '2024-10-09' },
  { id: 'yt-lWpzoG_r9Xc', videoId: 'lWpzoG_r9Xc', title: '《愛你無條件》',     artist: '黃乙玲',                 duration: 276, wordTiming: true, syllableTiming: true, published: '2024-08-03' },
  { id: 'yt-PaAQlKhJbH4', videoId: 'PaAQlKhJbH4', title: '《愛情的限時批》',   artist: '伍佰 & 萬芳',            duration: 231, wordTiming: true, syllableTiming: true, published: '2024-04-03' },
  { id: 'yt-pFcTW7j1K0E', videoId: 'pFcTW7j1K0E', title: '《必巡》',           artist: '曾瑋中',                 duration: 265, wordTiming: true, syllableTiming: true, published: '2024-03-02' },
  { id: 'yt-FgsSsyIETTk', videoId: 'FgsSsyIETTk', title: '《阿嬤的話》',       artist: '蕭煌奇',                 duration: 287, wordTiming: true, syllableTiming: true, published: '2023-12-27' },
  { id: 'yt-YnpsrgZS4FQ', videoId: 'YnpsrgZS4FQ', title: '《夢中的情話》',     artist: '江蕙、阿杜',   duration: 289, wordTiming: true, syllableTiming: true, published: '2023-10-18' },
  { id: 'yt-y1yEIgpq7GY', videoId: 'y1yEIgpq7GY', title: '《落雨聲》',         artist: '江蕙',                   duration: 294, wordTiming: true, syllableTiming: true, published: '2023-07-11' },
  { id: 'yt-wCRJwwxFNNY', videoId: 'wCRJwwxFNNY', title: '《愛到才知痛》',     artist: '黃乙玲',                 duration: 261, wordTiming: true, syllableTiming: true, published: '2023-05-27' },
  { id: 'yt-wQbA60qD7rA', videoId: 'wQbA60qD7rA', title: '《無眠》',           artist: '蘇打綠',                 duration: 228, wordTiming: true, syllableTiming: true, published: '2023-04-30' },
  { id: 'yt-fSjAyvVu4A4', videoId: 'fSjAyvVu4A4', title: '《家後》',           artist: '江蕙',          duration: 251, wordTiming: true, syllableTiming: true, published: '2023-02-23' },
  { id: 'yt-Jb3z-jMUdBk', videoId: 'Jb3z-jMUdBk', title: '無字的情批',         artist: '黃乙玲',                 duration: 260, wordTiming: true, syllableTiming: true, published: '2022-09-25' },
  { id: 'yt-0vEbSYjqYmw', videoId: '0vEbSYjqYmw', title: '《無根的日頭花》',   artist: '蘇明淵',            duration: 288, wordTiming: true, syllableTiming: true, published: '2022-08-13' },
  { id: 'yt-bguNfb1Owq4', videoId: 'bguNfb1Owq4', title: '《含淚跳恰恰》',     artist: 'Jeannie Hsieh',          duration: 179, wordTiming: true, syllableTiming: true, published: '2022-08-03' },
  { id: 'yt-gn270DyRon4', videoId: 'gn270DyRon4', title: '《傷心酒店》',       artist: '江蕙 & 施文彬',          duration: 246, wordTiming: true, syllableTiming: true, published: '2022-06-22' },
  { id: 'yt-PJJhHihvDpo', videoId: 'PJJhHihvDpo', title: '《閣愛妳一擺》',     artist: '茄子蛋',                 duration: 308, wordTiming: true, syllableTiming: true, published: '2021-12-10' },
  { id: 'yt-N0_1iFy91bc', videoId: 'N0_1iFy91bc', title: '《憂愁》',           artist: '小安', duration: 242, wordTiming: true, syllableTiming: true, published: '2021-09-26' },
  { id: 'yt-DeDYZk992Lg', videoId: 'DeDYZk992Lg', title: '《人生的歌》',       artist: '黃乙玲',       duration: 275, wordTiming: true, syllableTiming: true, published: '2021-09-15' },
  { id: 'yt-XaGs8W6MNpM', videoId: 'XaGs8W6MNpM', title: '《一支小雨傘》',     artist: '洪榮宏',               duration: 163, wordTiming: true, syllableTiming: true, published: '2021-07-08' },
  { id: 'yt-0rp3pP2Xwhs', videoId: '0rp3pP2Xwhs', title: '《愛情你比我想的閣較偉大》', artist: '茄子蛋',          duration: 270, wordTiming: true, syllableTiming: true, published: '2021-03-14' },
  { id: 'yt-kfotI6bu_L0', videoId: 'kfotI6bu_L0', title: '《若是有一天》',     artist: '楊哲',                   duration: 271, wordTiming: true, syllableTiming: true, published: '2018-09-03' },
  { id: 'yt-G7wajiv02HA', videoId: 'G7wajiv02HA', title: '《愛你若性命》',     artist: '陳隨意',                 duration: 273, wordTiming: true, syllableTiming: true, published: '2018-05-25' },
  { id: 'yt-x3bDhtuC5yk', videoId: 'x3bDhtuC5yk', title: '《浪子回頭》',       artist: '茄子蛋',                 duration: 291, wordTiming: true, syllableTiming: true, published: '2017-12-03' },
  { id: 'yt-IR3iF4gVdhY', videoId: 'IR3iF4gVdhY', title: '《芒果花》',         artist: '喬幼',                   duration: 212, wordTiming: true, syllableTiming: true, published: '2016-12-15' },
  { id: 'yt-BBOX8nClhfs', videoId: 'BBOX8nClhfs', title: '《女人的一生》',     artist: '喬幼',                   duration: 243, wordTiming: true, syllableTiming: true, published: '2016-12-01' },
  { id: 'yt-Qd33i-OoOk4', videoId: 'Qd33i-OoOk4', title: '《心花開》',         artist: '李千娜',                 duration: 201, wordTiming: true, syllableTiming: true, published: '2014-05-09' },
  { id: 'yt-W4dOifzE6R4', videoId: 'W4dOifzE6R4', title: '《上水的花》',       artist: '蕭煌奇',                 duration: 334, wordTiming: true, syllableTiming: true, published: '2014-05-02' },
  { id: 'yt-ns_ju2JWyhw', videoId: 'ns_ju2JWyhw', title: '《雲中月圓》',       artist: '王識賢、孫淑媚',         duration: 267, wordTiming: true, syllableTiming: true, published: '2013-12-02' },
];

// Display songs newest YouTube publish date first.
window.PEHOEJI_SONGS.sort((a, b) => (b.published || '').localeCompare(a.published || ''));
