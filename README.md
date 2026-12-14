# Tâi-gí Pe̍h-ōe-jī Koa-sû (台語白話字歌詞網 / Taigi POJ Lyrics Web)

**Sing and learn Taigi with time-coded Pe̍h-ōe-jī (POJ) song lyrics synced to YouTube music videos.**

- **Live site:** [https://koasu.poj.tw/](https://koasu.poj.tw/)
- **Word Wall:** [https://koasu.poj.tw/words](https://koasu.poj.tw/words)
- **Add / Edit PR Studio:** [https://koasu.poj.tw/editor](https://koasu.poj.tw/editor)

---

## Features

- **Synced Songbook & Karaoke Player (`index.html`)**
  - Watch official YouTube performances alongside pure **Pe̍h-ōe-jī (POJ)** Taigi Roman Orthography lyrics.
  - Supports **Sentence mode** (`songs/*.md`) and bouncing-dot **Syllable karaoke mode** (`songs-syllables/*.json`).
  - Practice tools: click any line to jump, replay (`R`) or loop (`L`) the active line, step between lines (`←` / `→`), adjust playback speed, or enter distraction-free **Focus mode** (`F`).
  - Tap any lyric token to inspect its frequency across the songbook, filter matching songs, or look it up directly on [ChhoeTaigi](https://chhoe.taigi.info/).

- **Pe̍h-ōe-jī Word Wall (`words.html`)**
  - Browse and search every unique POJ vocabulary token extracted from the songbook, ranked by frequency and song count.
  - Supports diacritic-free search (e.g., `tioh`, `ho`, `sim` match `tio̍h`, `hō͘`, `sim`), frequency tiers (*Core*, *Common*, *Rare*), and one-click links to hear words in context or look them up on ChhoeTaigi.

- **Add / Edit PR Studio (`editor.html`)**
  - Browser-based timing studio for adding new songs or refining existing lyrics and timecodes (sentence, syllable, and word layers).
  - Stamp timestamps live while watching the YouTube preview (`T`), auto-save drafts in `localStorage`, and open a pre-filled GitHub Pull Request or Issue without needing a local Git setup.

- **Multilingual & Accessible UI**
  - Switch the interface between **Traditional Chinese (`中文`)**, **English (`EN`)**, and **Taigi POJ (`POJ`)** while keeping all song lyrics in pure Pe̍h-ōe-jī.
  - Light/dark theme support, adjustable lyric text sizes, and unified Google **Huninn** webfont loading tailored to keep combining POJ diacritics intact.

---

## Project Structure

Pehoeji Koasu is a zero-build static web app—plain HTML, CSS, JavaScript, Markdown, and JSON.

```text
.
├── index.html              # Main Songbook & synced YouTube karaoke player
├── words.html              # Pe̍h-ōe-jī Word Wall (vocabulary explorer)
├── editor.html             # Browser-based Add / Edit Song PR Studio
├── css/style.css           # Shared styles, responsive layout, light/dark themes
├── js/
│   ├── songs-catalog.js    # Song registry (PEHOEJI_SONGS) shared by player & editor
│   ├── app.js              # Songbook player, Markdown parser, karaoke sync, word inspector
│   ├── words.js            # Word Wall filtering, sorting, and frequency tiers
│   ├── editor.js           # Live timestamping studio & GitHub PR generator
│   ├── i18n.js             # Runtime UI translation loader
│   └── theme.js            # Appearance & display preference controls
├── i18n/                   # Interface translations (zh-TW.js, en.js, poj.js)
├── songs/                  # Per-song Markdown files with YAML front matter & [M:SS] POJ lines
├── songs-syllables/        # Per-song 0.01s syllable karaoke timings (*.json)
├── songs-words/            # Per-song word timings (*.json) & karaoke timing docs
├── data/words.json         # Generated vocabulary frequency index for the Word Wall
├── data/songs-index.json   # Generated bundle of songs/*.md for lyric search (rebuilt by CI)
├── functions/              # Cloudflare Pages Function proxy for syllable timing JSON
└── scripts/                # Python utilities for Word Wall indexing & karaoke alignment
```

---

## Local Development

Because the app fetches Markdown and JSON files over HTTP and embeds the YouTube IFrame API, serve the repository root over `localhost` rather than opening `file://` URLs directly:

```sh
python3 -m http.server 8000
```

Then open:

- Songbook: `http://localhost:8000/`
- Word Wall: `http://localhost:8000/words.html`
- PR Studio: `http://localhost:8000/editor.html`

*(Note: Use `localhost` so YouTube's embed origin check succeeds.)*

---

## Contributing Songs & Timecodes

### Option 1: Web PR Studio (No Git setup required)
Open the **[Add / Edit PR Studio](https://koasu.poj.tw/editor)**, paste a YouTube URL or pick an existing song, stamp `[M:SS]` line timecodes (or syllable/word timings) while watching the video, and submit a pre-filled GitHub Pull Request or Issue.

### Option 2: Manual / Local Workflow
1. Add or edit `songs/yt-<videoId>.md` with YAML front matter and `[M:SS]` pure Pe̍h-ōe-jī lyric lines.
2. Register new songs in `PEHOEJI_SONGS` inside [`js/songs-catalog.js`](js/songs-catalog.js).
3. Rebuild the Word Wall vocabulary index:
   ```sh
   python3 scripts/build_words.py
   ```
   The lyric search bundle (`data/songs-index.json`) is rebuilt by GitHub Actions on every push to `main`; run `python3 scripts/build_song_index.py` only to refresh it for local testing.
4. *(Optional)* Generate or refine syllable and word karaoke timings—see [`ADD_SONG.md`](ADD_SONG.md) and [`songs-words/README.md`](songs-words/README.md) for the complete guide and alignment scripts.

---

## Notice

This project is intended for educational use in learning Taigi **Pe̍h-ōe-jī (POJ)** Roman Orthography. All rights to the songs, lyrics, and recordings belong to their respective creators, publishers, and performers. Music videos are streamed directly via the official YouTube embedded player under YouTube's Terms of Service.
