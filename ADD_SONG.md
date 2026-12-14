# How to add or edit a song (PR Studio & manual guide)

> **Quickest way:** Use the built-in web **[Add / Edit PR Studio](https://koasu.poj.tw/editor)** to edit lyrics, stamp timestamps while watching the video, and open a pre-filled GitHub Pull Request or Issue in one click.

For the complete local workflow, including timing files and the Word Wall index, use the [Taigi add-song skill](.agents/skills/taigi-add-song/SKILL.md).

Pehoeji Koasu is a **static** site. Each song is one markdown file in `songs/`. The site parses the `[M:SS]` time tags and highlights the current POJ line as the YouTube video plays.

## 1. Add a new song file

Before downloading audio or drafting a song file, verify that the candidate YouTube video allows embedded IFrame playback on `koasu.poj.tw` (videos with embedding disabled trigger YouTube Error 101/150 in the player):

```sh
python3 scripts/audit_song.py check-embed <videoId>
```

Only proceed if `check-embed` exits `0` (`PASS`).

For a new song, paste its YouTube URL into the editor and use the generated song ID as `<id>`. Koasu prefixes the original, case-sensitive YouTube video ID with `yt-`. For example, `https://youtu.be/Jb3z-jMUdBk` becomes `yt-Jb3z-jMUdBk`. Watch URLs, share URLs, and bare video IDs for the same recording generate the same song ID.

Song IDs use `<platform-prefix>-<native-id>`. Each future platform gets a distinct lowercase prefix and defines how to extract and validate its native ID for use in paths. A future Vimeo integration could use `vm-123456789`, for example. Koasu stores the prefixed `id` for its own files and links and keeps the native `videoId` for the embed.

Create `songs/<id>.md` with this front matter:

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
- Match each horizontal lyric row or vertical column shown in the video to one POJ line, in sung order. Keep phrases on the same row or column together.
- For a cover, list the credited vocalists and any group name in `coverArtists`. The site adds the Cover filter automatically. Omit the field for original recordings.
- Tag format: `[M:SS]` or `[MM:SS]` — start time of that sentence.
- The line displays until the next tag (or song end).
- Pure Pe̍h-ōe-jī (POJ) lyrics only (no Hanji glosses).
- Keep `status: timestamps-needed` until you've added real times, then change to `status: done`.

## 2. Register the song

Open `js/songs-catalog.js` and add an entry to the `PEHOEJI_SONGS` array:

```js
{ id: 'yt-<videoId>', videoId: '<videoId>', title: '《歌名》', artist: '原唱歌手', duration: 240 },
```

The `id` must match the markdown filename without `.md`.

## 3. Timestamp by ear

1. Open `https://www.youtube.com/watch?v=<videoId>`.
2. Play the video and note the start time (M:SS) of each POJ sentence.
3. Replace every `[0:00]` placeholder with a real tag, in order.
4. The local player highlights each line at its timestamp.

## 4. Deploy

This site deploys via GitHub Pages from the `main` branch (root folder). Push to `main` and Pages rebuilds automatically.

```
git add songs/<id>.md js/songs-catalog.js
git commit -m "add song: 《歌名》"
git push origin main
```

## File format reference

The parser in `js/app.js` (`parseSongMd`) reads:
- YAML front matter between `---` ... `---` (videoId, title, artist, duration).
- Body lines matching `^[MM:SS] POJ text`.

No build step, no database — just static HTML/CSS/JS + markdown.

## Syllable karaoke

Use the [karaoke timing workflow](songs-words/README.md) to generate syllable timings and export the corresponding word timings. Run `python3 scripts/build_words.py` after updating the lyrics to rebuild the Word Wall index.
