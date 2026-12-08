# How to add or edit a song (PR Studio & manual guide)

> **Quickest way:** Use the built-in web **[Add / Edit PR Studio](https://koasu.poj.tw/editor)** to edit lyrics, stamp timestamps while watching the video, and open a pre-filled GitHub Pull Request or Issue in one click.

Pehoeji Koasu is a **static** site. Each song is one markdown file in `songs/`. The site parses the `[M:SS]` time tags and highlights the current POJ line as the YouTube video plays.

## 1. Add a new song file

Create `songs/<slug>.md` with this front matter:

```markdown
---
videoId: <YouTube video ID>
title: 《歌名》
artist: 原唱歌手
coverArtists: ["翻唱歌手", "翻唱團體"]
duration: <seconds>
status: timestamps-needed
---

# 《歌名》
Artist: 原唱歌手
Video ID: <YouTube video ID>
Playlist: PLca1AlwOy10o-paLGvYApojmyLtusmPCw

## Lyrics (POJ / Pe̍h-ōe-jī)

[0:30] Lán nn̄g lâng chòe-tīn gia̍h tio̍h chi̍t ki sió hō͘-sòaⁿ
[0:35] Hō͘ lú tōa góa lâi chiàu-kò͘ lí lí lâi chiàu-kò͘ góa
[0:41] Khám-khia̍t sió-lō͘ iū pháiⁿ kiâⁿ lán tio̍h sió-sim kiâⁿ
```

Rules:
- One line per POJ sentence, in order.
- For a cover, list the credited vocalists and any group name in `coverArtists`. The site adds the Cover filter automatically. Omit the field for original recordings.
- Tag format: `[M:SS]` or `[MM:SS]` — start time of that sentence.
- The line displays until the next tag (or song end).
- Pure Pe̍h-ōe-jī (POJ) lyrics only (no Hanji glosses).
- Keep `status: timestamps-needed` until you've added real times, then change to `status: done`.

## 2. Register the song

Open `js/songs-catalog.js` and add an entry to the `PEHOEJI_SONGS` array:

```js
{ id: '<videoId>', file: '<slug>', title: '《歌名》', artist: '原唱歌手', duration: 240 },
```

The `file` must match the markdown filename (without `.md`).

## 3. Timestamp by ear (the part that needs a human)

1. Open `https://www.youtube.com/watch?v=<videoId>`.
2. Play the video and note the start time (M:SS) of each POJ sentence.
3. Replace every `[0:00]` placeholder with a real tag, in order.
4. Commit, push, and the site highlights the line whose range contains "now".

## 4. Deploy

This site deploys via GitHub Pages from the `main` branch (root folder). Push to `main` and Pages rebuilds automatically.

```
git add songs/<slug>.md js/app.js
git commit -m "add song: 《歌名》"
git push origin main
```

## File format reference

The parser in `js/app.js` (`parseSongMd`) reads:
- YAML front matter between `---` ... `---` (videoId, title, artist, duration).
- Body lines matching `^[MM:SS] POJ text`.

No build step, no database — just static HTML/CSS/JS + markdown.
