/* ============================================================
   Pehoeji Koasu — Dynamic Song Document Metadata Helper
   ============================================================ */
(() => {
  const SITE_ORIGIN = 'https://koasu.poj.tw';

  function update(song, brandTitle) {
    if (!song) return;
    const titleText = song.artist
      ? `${song.title} — ${song.artist} | ${brandTitle}`
      : `${song.title} | ${brandTitle}`;
    if (document.title !== titleText) document.title = titleText;

    const canonical = document.querySelector('link[rel="canonical"]');
    if (canonical) {
      canonical.href = `${SITE_ORIGIN}/?song=${encodeURIComponent(song.id)}`;
    }

    const desc = document.querySelector('meta[name="description"]');
    if (desc) {
      const artistPart = song.artist ? ` (${song.artist})` : '';
      desc.content = `${song.title}${artistPart} — Synced Taigi Pe̍h-ōe-jī (POJ) song lyrics and karaoke on Tâi-gí Pe̍h-ōe-jī Koa-sû.`;
    }
  }

  window.PehoejiSongMeta = { update };
})();
