# Word-Level Timecode Data (`songs-words/`)

This directory stores optional **word-level karaoke timecode JSON files** (`songs-words/<slug>.json`), kept cleanly separate from the **sentence-level lyric files** in [`songs/`](../songs/).

## How the Two Timecode Modes Work

| Mode | Source File | Precision | Behavior |
| --- | --- | --- | --- |
| **Word Karaoke mode (`逐詞卡拉OK` — default)** | `songs-words/<slug>.json` (optional) | `0.01s` decimal seconds | Highlights active singing POJ word with a bouncing karaoke dot when `wordTiming: true` in `js/songs-catalog.js`; **automatically falls back to Sentence mode** when no word JSON exists |
| **Sentence mode (`逐句模式`)** | `songs/<slug>.md` (required) | `1s` (`[M:SS]`) | Required baseline for every song; users can also manually switch to Sentence mode anytime |

## JSON Schema (`songs-words/<slug>.json`)

```json
{
  "slug": "wu-zi-de-qing-pi",
  "videoId": "Jb3z-jMUdBk",
  "mode": "word",
  "lines": [
    {
      "start": 23.0,
      "end": 27.0,
      "words": [
        { "text": "A-má", "start": 23.1, "end": 24.0 },
        { "text": "m̄", "start": 24.0, "end": 24.6 },
        { "text": "pat", "start": 24.6, "end": 25.3 },
        { "text": "lī", "start": 25.3, "end": 26.4 }
      ]
    }
  ]
}
```

## Contributing Word Timecodes via PR

Use the web **[Add / Edit PR Studio](https://kesi.poj.tw/PehoejiKoasu/editor.html)** → switch to **詞時間碼 (`songs-words/*.json`)** → play the video and tap **`T`** as each Pe̍h-ōe-jī word is sung → click **Open Pre-filled Word Timecode PR on GitHub**.

When adding a song's first `songs-words/<slug>.json`, also set `wordTiming: true` on that song's entry in `js/songs-catalog.js`.
