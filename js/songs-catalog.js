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
  { id: 'yt-wi-iK-787hM', videoId: 'wi-iK-787hM', title: '《無夢無望》',       artist: '王識賢',                 duration: 324, wordTiming: true, syllableTiming: true, published: '2024-07-22' },
  { id: 'yt-W8Sc4Uc4DSk', videoId: 'W8Sc4Uc4DSk', title: '《愛我你甘敢》',     artist: '林琇琪',                 duration: 240, wordTiming: true, syllableTiming: true, published: '2024-07-02' },
  { id: 'yt-PaAQlKhJbH4', videoId: 'PaAQlKhJbH4', title: '《愛情的限時批》',   artist: '伍佰 & 萬芳',            duration: 231, wordTiming: true, syllableTiming: true, published: '2024-04-03' },
  { id: 'yt-pFcTW7j1K0E', videoId: 'pFcTW7j1K0E', title: '《必巡》',           artist: '曾瑋中',                 duration: 265, wordTiming: true, syllableTiming: true, published: '2024-03-02' },
  { id: 'yt-FgsSsyIETTk', videoId: 'FgsSsyIETTk', title: '《阿嬤的話》',       artist: '蕭煌奇',                 duration: 287, wordTiming: true, syllableTiming: true, published: '2023-12-27' },
  { id: 'yt-YnpsrgZS4FQ', videoId: 'YnpsrgZS4FQ', title: '《夢中的情話》',     artist: '江蕙、阿杜',   duration: 289, wordTiming: true, syllableTiming: true, published: '2023-10-18' },
  { id: 'yt-y1yEIgpq7GY', videoId: 'y1yEIgpq7GY', title: '《落雨聲》',         artist: '江蕙',                   duration: 294, wordTiming: true, syllableTiming: true, published: '2023-07-11' },
  { id: 'yt-wCRJwwxFNNY', videoId: 'wCRJwwxFNNY', title: '《愛到才知痛》',     artist: '黃乙玲',                 duration: 261, wordTiming: true, syllableTiming: true, published: '2023-05-27' },
  { id: 'yt-wQbA60qD7rA', videoId: 'wQbA60qD7rA', title: '《無眠》',           artist: '蘇打綠',                 duration: 228, wordTiming: true, syllableTiming: true, published: '2023-04-30' },
  { id: 'yt-fSjAyvVu4A4', videoId: 'fSjAyvVu4A4', title: '《家後》',           artist: '江蕙',          duration: 251, wordTiming: true, syllableTiming: true, published: '2023-02-23' },
  { id: 'yt--v8DxrOVUds', videoId: '-v8DxrOVUds', title: '《粉紅超跑》',       artist: '林姍',                   duration: 269, wordTiming: true, syllableTiming: true, published: '2023-02-03' },
  { id: 'yt-Jb3z-jMUdBk', videoId: 'Jb3z-jMUdBk', title: '無字的情批',         artist: '黃乙玲',                 duration: 260, wordTiming: true, syllableTiming: true, published: '2022-09-25' },
  { id: 'yt-0vEbSYjqYmw', videoId: '0vEbSYjqYmw', title: '《無根的日頭花》',   artist: '蘇明淵',            duration: 288, wordTiming: true, syllableTiming: true, published: '2022-08-13' },
  { id: 'yt-bguNfb1Owq4', videoId: 'bguNfb1Owq4', title: '《含淚跳恰恰》',     artist: 'Jeannie Hsieh',          duration: 179, wordTiming: true, syllableTiming: true, published: '2022-08-03' },
  { id: 'yt-gn270DyRon4', videoId: 'gn270DyRon4', title: '《傷心酒店》',       artist: '江蕙 & 施文彬',          duration: 246, wordTiming: true, syllableTiming: true, published: '2022-06-22' },
  { id: 'yt-PJJhHihvDpo', videoId: 'PJJhHihvDpo', title: '《閣愛妳一擺》',     artist: '茄子蛋',                 duration: 308, wordTiming: true, syllableTiming: true, published: '2021-12-10' },
  { id: 'yt-N0_1iFy91bc', videoId: 'N0_1iFy91bc', title: '《憂愁》',           artist: '小安', duration: 242, wordTiming: true, syllableTiming: true, published: '2021-09-26' },
  { id: 'yt-DeDYZk992Lg', videoId: 'DeDYZk992Lg', title: '《人生的歌》',       artist: '黃乙玲',       duration: 275, wordTiming: true, syllableTiming: true, published: '2021-09-15' },
  { id: 'yt-XaGs8W6MNpM', videoId: 'XaGs8W6MNpM', title: '《一支小雨傘》',     artist: '洪榮宏',               duration: 163, wordTiming: true, syllableTiming: true, published: '2021-07-08' },
  { id: 'yt-I9ubijMNO3U', videoId: 'I9ubijMNO3U', title: '《寫一條歌，寫你我爾爾》', artist: '蕭煌奇、茄子蛋',    duration: 324, wordTiming: true, syllableTiming: true, published: '2021-04-14' },
  { id: 'yt-0rp3pP2Xwhs', videoId: '0rp3pP2Xwhs', title: '《愛情你比我想的閣較偉大》', artist: '茄子蛋',          duration: 270, wordTiming: true, syllableTiming: true, published: '2021-03-14' },
  { id: 'yt-w5POPn9LXAs', videoId: 'w5POPn9LXAs', title: '《錯愛的人》',       artist: '唐儷',                   duration: 267, wordTiming: true, syllableTiming: true, published: '2020-03-03' },
  { id: 'yt-CdcYu4eSD88', videoId: 'CdcYu4eSD88', title: '《風雨情路》',       artist: '鄔兆邦、喬幼',           duration: 281, wordTiming: true, syllableTiming: true, published: '2018-12-24' },
  { id: 'yt-kfotI6bu_L0', videoId: 'kfotI6bu_L0', title: '《若是有一天》',     artist: '楊哲',                   duration: 271, wordTiming: true, syllableTiming: true, published: '2018-09-03' },
  { id: 'yt-G7wajiv02HA', videoId: 'G7wajiv02HA', title: '《愛你若性命》',     artist: '陳隨意',                 duration: 273, wordTiming: true, syllableTiming: true, published: '2018-05-25' },
  { id: 'yt-1tyDacXXHmI', videoId: '1tyDacXXHmI', title: '《雲中花》',         artist: '洪榮宏、張瀞云',         duration: 235, wordTiming: true, syllableTiming: true, published: '2018-05-14' },
  { id: 'yt-RU5Z8GPxYIE', videoId: 'RU5Z8GPxYIE', title: '《倔強的愛》',       artist: '張秀卿',                 duration: 241, wordTiming: true, syllableTiming: true, published: '2018-05-04' },
  { id: 'yt-NXEgjlJ4pdo', videoId: 'NXEgjlJ4pdo', title: '《石頭心》',         artist: '阿吉仔',                 duration: 262, wordTiming: true, syllableTiming: true, published: '2018-01-31' },
  { id: 'yt-JQ1v8caY7-A', videoId: 'JQ1v8caY7-A', title: '《鬥陣》',           artist: '喬幼、莊振凱',           duration: 262, wordTiming: true, syllableTiming: true, published: '2018-01-02' },
  { id: 'yt-4dX1AyaIc_g', videoId: '4dX1AyaIc_g', title: '《用性命愛我》',     artist: '喬幼',                   duration: 261, wordTiming: true, syllableTiming: true, published: '2017-12-12' },
  { id: 'yt-x3bDhtuC5yk', videoId: 'x3bDhtuC5yk', title: '《浪子回頭》',       artist: '茄子蛋',                 duration: 291, wordTiming: true, syllableTiming: true, published: '2017-12-03' },
  { id: 'yt-IR3iF4gVdhY', videoId: 'IR3iF4gVdhY', title: '《芒果花》',         artist: '喬幼',                   duration: 212, wordTiming: true, syllableTiming: true, published: '2016-12-15' },
  { id: 'yt-W881UxL9qLg', videoId: 'W881UxL9qLg', title: '《再相逢》',         artist: '喬幼、楊哲',             duration: 253, wordTiming: true, syllableTiming: true, published: '2016-12-12' },
  { id: 'yt-ms-T5uzUwLI', videoId: 'ms-T5uzUwLI', title: '《送你送到這》',     artist: '林姍、翁立友',           duration: 281, wordTiming: true, syllableTiming: true, published: '2016-12-06' },
  { id: 'yt-BBOX8nClhfs', videoId: 'BBOX8nClhfs', title: '《女人的一生》',     artist: '喬幼',                   duration: 243, wordTiming: true, syllableTiming: true, published: '2016-12-01' },
  { id: 'yt-mu8C0N0GlEg', videoId: 'mu8C0N0GlEg', title: '《牽手作伴》',       artist: '楊哲、喬幼',             duration: 295, wordTiming: true, syllableTiming: true, published: '2016-08-19' },
  { id: 'yt-aMzkwrHrGuw', videoId: 'aMzkwrHrGuw', title: '《甲妳惜命命》',     artist: '謝金晶、翁立友',         duration: 265, wordTiming: true, syllableTiming: true, published: '2015-11-30' },
  { id: 'yt-Qd33i-OoOk4', videoId: 'Qd33i-OoOk4', title: '《心花開》',         artist: '李千娜',                 duration: 201, wordTiming: true, syllableTiming: true, published: '2014-05-09' },
  { id: 'yt-W4dOifzE6R4', videoId: 'W4dOifzE6R4', title: '《上水的花》',       artist: '蕭煌奇',                 duration: 334, wordTiming: true, syllableTiming: true, published: '2014-05-02' },
  { id: 'yt-ns_ju2JWyhw', videoId: 'ns_ju2JWyhw', title: '《雲中月圓》',       artist: '王識賢、孫淑媚',         duration: 267, wordTiming: true, syllableTiming: true, published: '2013-12-02' },
  { id: 'yt-PAREZioJE-M', videoId: 'PAREZioJE-M', title: '《反背》',           artist: '王識賢',                 duration: 235, wordTiming: true, syllableTiming: true, published: '2013-12-02' },
  { id: 'yt-A9YPOPznCiU', videoId: 'A9YPOPznCiU', title: '《媽媽的皺紋》',     artist: '陳雷',                   duration: 278, wordTiming: true, syllableTiming: true, published: '2012-10-11' },
  { id: 'yt-kEXCoQNY6Mc', videoId: 'kEXCoQNY6Mc', title: '《心愛的再會啦》',   artist: '伍佰 & China Blue',      duration: 332, wordTiming: true, syllableTiming: true, published: '2012-05-21' },
  { id: 'yt-jPu3u8kfxCw', videoId: 'jPu3u8kfxCw', title: '《世界第一等》',     artist: '劉德華',                 duration: 238, wordTiming: true, syllableTiming: true, published: '2012-05-21' },
  { id: 'yt-ce_MeFj_BWE', videoId: 'ce_MeFj_BWE', title: '《追追追》',         artist: '黃妃',                   duration: 330, wordTiming: true, syllableTiming: true, published: '2010-08-31' },
];

// Display songs newest YouTube publish date first.
window.PEHOEJI_SONGS.sort((a, b) => (b.published || '').localeCompare(a.published || ''));
