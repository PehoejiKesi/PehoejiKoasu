# Karaoke timecodes

The player reads reviewed syllable timings from `songs-syllables/<song-id>.json`. It shows the first lyric throughout the intro and later lyrics 500 ms before their first syllables and highlights each syllable from its audible start to its audible end. The Markdown in `songs/` supplies sentence timing for the rest of the catalog.

Each timing file identifies the exact YouTube recording with `songId` and `videoId`. Line order and POJ text match the Markdown. Each line lists its timed syllables in order, with start and end in seconds from the beginning of the video. Word exports in `songs-words/` use each word’s first syllable onset and last syllable end.

## Generate and review

Use the exact cut from the lyric file’s YouTube ID. Inspect sampled frames around each lyric change at the original resolution so the baseline or column position is clear. For example, seek to 26 seconds in the pilot to see its first two rows together.

```sh
ffmpeg -ss 26 -i video.mkv -frames:v 1 lyric-frame.png
```

Use one Markdown lyric line and one layout entry per horizontal row or vertical column. Start a new lyric line when the text moves to another row or column. Keep uninterrupted on-screen text on the same row or column together, including text separated by a blank gap. When several rows or columns are visible, use the order in which the singer or highlight reaches them. Skip unsung cues and keep sung repeats in playback order. The first two lines of *Little Umbrella* are separate rows, while the two `góa lâi` / `lí lâi` phrases share a row. The [pilot layout](../scripts/timecodes/yt-XaGs8W6MNpM-screen.json) records that structure.

```sh
uv run --with numpy scripts/syllable_timecodes.py screen <song-id> video.mkv screen-draft.json --layout layout.json
ffmpeg -i video.mkv -map 0:a:0 -ac 1 -ar 16000 audio.wav
uv run --with numpy --with scipy scripts/syllable_timecodes.py audio <song-id> audio.wav draft.json --base screen-draft.json
python3 scripts/syllable_timecodes.py export <song-id> draft.json word-draft.json
```

The screen pass uses native frame timestamps. In `lines`, key each sweep by its 1-based Markdown lyric line number. Set `row` to `[x, y, glyphCount]` within the subtitle crop. Omit `axis` for horizontal text or set it to `vertical` to advance down the same column. Use `gapAt` and `extraGap` for a space along that row or column. Use `glyphs` to override individual boxes within the same line. Choose nearby `reference` frames immediately before the fill starts and after the row or column fills.

If a sweep is missed, inspect its first unfilled and last filled frames before adjusting the box or reference times. If the glyph count and sung syllable count disagree, check for a misplaced line split, unsung text, or an omitted or repeated phrase before switching to the audio pass. Update the Markdown line breaks first, then regenerate the syllable file and derive the word file from it. The default color detector handles the pilot’s purple-blue fill. Set `fillRgbBounds` to `[[rMin,gMin,bMin],[rMax,gMax,bMax]]` for a different stable fill color. Leave a line out of the layout if it has a static caption, no reliable sweep, or a glyph-to-syllable mismatch. The audio pass fills unresolved lines using OCR line windows when available and the existing vocal-onset estimator. For a recording with only line captions, run the audio pass without `--base`.

Preview *Little Umbrella* on a locally served checkout at `/?song=yt-XaGs8W6MNpM&timing=draft&media=local`. The loopback server serves your matching local MP4 as `draft-media/XaGs8W6MNpM.mp4`. Keep that media outside the repository and use its original time origin. Use slow playback and listen for the first audible sound, then the end of the sung syllable, including any hold. Preserve rests as gaps between spans. Check starts against independently timed excerpts covering fast phrases, holds, pauses, and repeats.

```sh
python3 scripts/syllable_timecodes.py score <song-id> draft.json audible-onsets.json
```

The reference file contains `songId`, `videoId`, and an `onsets` array. Each mark uses 1-based `line` and `syllable` numbers, POJ syllable `text`, and `time` in video seconds. The score passes when at least 90% of marked onsets are within 150 ms. Missing predictions count against the score.

After reviewing and correcting every line, set `status` to `reviewed`, save the source in `songs-syllables/`, and set `syllableTiming: true` on the catalog entry. Export the word file from the reviewed source. The Studio’s existing word editor can still open legacy word files.
