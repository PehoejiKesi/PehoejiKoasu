# How to add a song (and add real timecodes)

Pehoeji Koasu is a **static** site. Each song is one markdown file in `songs/`. The site parses the `[M:SS]` time tags and highlights the current POJ line as the YouTube video plays.

## 1. Add a new song file

Create `songs/<slug>.md` with this front matter:

```markdown
---
videoId: <YouTube video ID>
title: 《歌名》
artist: 歌手 (COVER)
duration: <seconds>
status: timestamps-needed
---

# 《歌名》
Artist: 歌手
Video ID: <YouTube video ID>
Playlist: PLca1AlwOy10o-paLGvYApojmyLtusmPCw

## Lyrics (POJ / Pe̍h-ōe-jī)

[0:30] lán nn̄g lâng chòe-tīn gia̍h tio̍h chi̍t ki sió hō͘-sòaⁿ
[0:35] lán nn̄g lâng chòe-tīn gia̍h tio̍h chi̍t ki sió hō͘-sòaⁿ | 咱兩人，做陣攑著一支小雨傘
[0:41] hō͘ lú tōa góa lâi chiàu-kò͘ lí
```

Rules:
- One line per POJ sentence, in order.
- Tag format: `[M:SS]` or `[MM:SS]` — start time of that sentence.
- The line displays until the next tag (or song end).
- Optional ` | hanji` after the POJ adds a Hanji gloss in muted text.
- Keep `status: timestamps-needed` until you've added real times, then change to `status: done`.

## 2. Register the song

Open `js/app.js` and add an entry to the `SONGS` array:

```js
{ id: '<videoId>', title: '《歌名》', artist: '歌手 (COVER)', file: '<slug>' },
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
- Body lines matching `^[MM:SS] POJ text` or `^[MM:SS] POJ text | hanji`.

No build step, no database — just static HTML/CSS/JS + markdown.
