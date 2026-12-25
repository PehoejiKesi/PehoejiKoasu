# Karaoke timecodes

For the complete add-a-song workflow, use the [Taigi add-song skill](../.agents/skills/taigi-add-song/SKILL.md).

The player uses available syllable timings from `songs-syllables/<song-id>.json` when the catalog enables them. During the intro it previews the first lyric. After that it shows the next lyric whenever another line follows. The bouncing dot marks the current syllable, and completed text changes color. The Markdown in `songs/` supplies sentence timing for lines without usable syllable data.

Each timing file identifies the exact YouTube recording with `songId` and `videoId`. Line order and POJ text match the Markdown. Each line lists its timed syllables in order, with start and end in seconds from the beginning of the video. Word exports in `songs-words/` use each word’s first syllable onset and last syllable end.

## Generate timing

Use the exact cut from the lyric file’s YouTube ID. Inspect sampled frames around each lyric change at the original resolution so the baseline or column position is clear. For example, seek to 26 seconds in the pilot to see its first two rows together.

```sh
ffmpeg -ss 26 -i video.mkv -frames:v 1 lyric-frame.png
```

Use one Markdown lyric line and one layout entry per horizontal row or vertical column. Start a new lyric line when the text moves to another row or column. Keep uninterrupted on-screen text on the same row or column together, including text separated by a blank gap. When several rows or columns are visible, use the order in which the singer or highlight reaches them. Skip unsung cues and keep sung repeats in playback order. The first two lines of *Little Umbrella* are separate rows, while the two `góa lâi` / `lí lâi` phrases share a row. The [pilot layout](../scripts/timecodes/yt-XaGs8W6MNpM-screen.json) records that structure.

Set `song_id` to the catalog ID and `work_dir` to a directory outside the checkout containing the exact recording as `video.mkv` and, for a screen pass, its `layout.json`. Run from the repository root.

```sh
uv run --with numpy scripts/syllable_timecodes.py screen "$song_id" "$work_dir/video.mkv" "$work_dir/screen.json" --layout "$work_dir/layout.json"
ffmpeg -i "$work_dir/video.mkv" -map 0:a:0 -ac 1 -ar 16000 "$work_dir/audio.wav"
uv run --with numpy --with scipy scripts/syllable_timecodes.py audio "$song_id" "$work_dir/audio.wav" "songs-syllables/${song_id}.json" --base "$work_dir/screen.json"
python3 scripts/syllable_timecodes.py export "$song_id" "songs-syllables/${song_id}.json" "songs-words/${song_id}.json"
```

When the screen pass covers every line, use its output as the syllable file and go straight to word export. For audio-only generation, skip the screen pass and omit `--base`.

The screen pass uses native frame timestamps. In `lines`, key each sweep by its 1-based Markdown lyric line number. Set `row` to `[x, y, glyphCount]` within the subtitle crop. Omit `axis` for horizontal text or set it to `vertical` to advance down the same column. Use `gapAt` and `extraGap` for a space along that row or column. Use `glyphs` to override individual boxes within the same line. Choose nearby `reference` frames immediately before the fill starts and after the row or column fills.

If a sweep is missed, inspect its first unfilled and last filled frames before adjusting the box or reference times. If the glyph count and sung syllable count disagree, look for a misplaced line split, unsung text, or an omitted or repeated phrase. Fix the Markdown line breaks before regenerating both timing layers. The default color detector handles the pilot’s purple-blue fill. Set `fillRgbBounds` to `[[rMin,gMin,bMin],[rMax,gMax,bMax]]` for a different stable fill color. Leave a line out of the screen layout if its caption is static or the sweep cannot be matched to the syllables. The audio pass fills unresolved lines using the existing vocal-onset estimator and OCR line windows when available. It joins similar consecutive OCR reads within the same lyric window. A one-frame Hanji read can also join a stable following read when they share the same opening or closing glyphs and retain enough characters in common. A lone read that ends at least 0.75 seconds before the lyric tag leaves the audio window open for the following phrase.

Generated timing retains its `draft` status. Set `syllableTiming: true` for a usable syllable file and `wordTiming: true` for a complete word export. Exports into `songs-words/` require a timing row for every lyric line. Draft word exports can create a new file or replace an earlier generated draft export. Existing reviewed and legacy word files stay protected.

## Model-assisted audio timing

The audio timing engine supports multiple forced-alignment backends via `--aligner {breeze-mms300m,breeze-head,mms300m-head,mms-head,auto,mms-nan,mms-fa,omniasr,sofa,sofa-hybrid}` (default `breeze-mms300m`; keeping `--mms-nan` as a backward-compatible alias for `--aligner mms-nan`):

- `breeze-mms300m` (alias `e+f`, the default): runs `breeze-head` and `mms300m-head` on the same audio, averages their per-frame CTC log-probabilities (renormalised) and onset logits with equal weights, and decodes the average once. It does not average finished start times. Raw starts, voiced-run ends and the `--base` handling are the same as for `breeze-head` below. Lines are tagged `audio-breeze-mms300m-vocals`.
- `breeze-head` (alias `e`): a small trained head (LayerNorm, Linear, 2-layer BiLSTM; CTC over the `scripts/poj_g2p.py` phones plus a per-frame syllable-onset output, 20 ms frames) on the frozen Breeze POJ v2 Whisper encoder (hidden layers 16 + 32), implemented in `scripts/whole_song_aligner.py`. It decodes the **whole song** in one CTC forced alignment and moves each syllable start to the onset-head peak near its CTC frame. Starts are written **raw**: no constant shift, no walk-back snapping and no consonant/phrase-edge start refinement, since each of these made starts worse against hand-read onsets. Ends use the voiced-run rule: `min(next syllable start, end of the voiced run on the vocal stem)`. Lines are tagged `audio-breeze-head-vocals`. Pass `--vocals`; the head was trained on Demucs vocal stems. Lines the whole-song pass cannot place (for example, ones that would overlap a `--base` screen line) fall back to the onset estimator.
- `mms300m-head` (alias `f`): the same head design on frozen `facebook/mms-300m` (hidden layers 12 + 18).
- `mms-head` (alias `b2`): the same head design on frozen `facebook/mms-1b-all` (`nan` adapter, hidden layers 32 + 48). Use it as the second opinion: `--review-report "$work_dir/review.json"` runs it after the primary aligner and writes per-line disagreement flags (a line is flagged when its first-syllable starts differ by more than 150 ms, the median per-syllable difference exceeds 100 ms, or one side is missing). The report is a separate review file, not part of the site JSON; keep it outside `songs-syllables/`. The heads share a design and training targets, so their agreement can miss errors they all make: the flags catch lines that went badly wrong, not single slipped syllables.
- Weights stay outside the repository. `--head-ckpt` / `--encoder` override the paths of the chosen aligner (with `breeze-mms300m`, of its `breeze-head` half, while `--f-head-ckpt` / `--f-encoder` set the `mms300m-head` half); otherwise `KOASU_BREEZE_HEAD`, `KOASU_BREEZE_ENCODER`, `KOASU_MMS300M_HEAD`, `KOASU_MMS300M_ENCODER`, `KOASU_MMS_HEAD` and `KOASU_MMS_ENCODER` are read, then the local defaults under `/Volumes/AI4TB/orca/models/koasu-bakeoff/` and the local PehoejiSTT `breeze_poj_v2/best` checkpoint. If any head or encoder it needs is unavailable, the command prints a message and falls back to `--aligner auto`.

- `mms-nan`: Meta’s Massively Multilingual Speech (`facebook/mms-1b-all`, `nan` adapter) with stanza-level forced alignment (10–28 s blocks bounded by quiet vocal gaps), tone-9 (`U+030B`) stripping, anchor-preserving partial DP (`conf >= 0.40` locked directly; low-confidence and loanword spans interpolated between locked neighbors), and POJ phonetic boundary snapping on `vocals.wav`. [MMS model and license](https://huggingface.co/facebook/mms-1b-all) · [Taigi forced-alignment study](https://aclanthology.org/2026.rocling-main.42/)
- `mms-fa`: `torchaudio.pipelines.MMS_FA` (300M boundary aligner), mapping POJ syllables to `a–z` + `'` with `*` wildcard tokens for loanwords and OOVs.
- `omniasr`: `aadel4/omniASR-CTC-1B` (Hugging Face `Wav2Vec2ForCTC` port of Meta’s Apache-2.0 `facebook/omniASR-CTC-1B` supporting `nan_Latn`).
- `sofa`: Stage 2 pitch-aware 10 ms Taigi POJ singing forced aligner (`scripts/sofa_poj_model.py`, `scripts/train_sofa_poj.py`) using 80-bin log-mel + normalized log-F0 / voicing / delta-F0 / RMS features, a multi-scale 1D U-Net + Conformer + BiGRU backbone (~15M params), blank-free `ForwardSum` + Boundary BCE + 1D TV smoothness training, and a Joint Occupancy + Edge Viterbi decoder with optional inter-syllable `SP` silence states and optional 10 ms `mms-nan` posterior fusion. Reads `--sofa-ckpt`, `KOASU_SOFA_CKPT`, or `/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt` together with `scripts/poj_g2p.py` (45 Taigi phonemes including `AP`/`SP`).
- `sofa-hybrid`: Explicit hybrid mode combining `sofa` and `mms-nan`.
- `auto`: Picks `sofa` automatically when a trained checkpoint exists, otherwise uses `mms-nan`.

Audio-aligned syllable JSONs record true audible vocal attack and release timestamps (with zero hardcoded `-200 ms` bias). The web player applies a `+125 ms` karaoke read-ahead (`KARAOKE_AUDIO_READ_AHEAD_SEC = 0.125`) during playback on `audio-*` lines while keeping `screen-color-sweep` lines at `0 ms` extra offset and keeping line-looping, seeking, and Word Wall clips at exact unshifted timestamps.

Use a Python environment with NumPy, SciPy, Transformers, PyTorch, and matching TorchAudio with `torchaudio.functional.forced_align`. The audio command uses a 16 kHz mono 16-bit PCM WAV.

```sh
# Recommended: the default e+f average with the mms-head second opinion, on a separated vocal stem
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers \
  python3 scripts/syllable_timecodes.py audio "$song_id" "$work_dir/audio.wav" \
  "songs-syllables/${song_id}.json" --vocals "$work_dir/vocals.wav" --aligner breeze-mms300m \
  --review-report "$work_dir/review.json"

# Older path (SOFA checkpoint if present, else mms-nan), kept as the fallback
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers \
  python3 scripts/syllable_timecodes.py audio "$song_id" "$work_dir/audio.wav" \
  "songs-syllables/${song_id}.json" --vocals "$work_dir/vocals.wav" --aligner auto

# Backward-compatible --mms-nan alias (with optional --base screen sweeps)
python scripts/syllable_timecodes.py audio "$song_id" "$work_dir/audio.wav" \
  "songs-syllables/${song_id}.json" --base "$work_dir/screen.json" --mms-nan
```

### Automated KTV sweep extraction & Gold Benchmark

For KTV videos with progressive color-sweep lyrics, `scripts/ktv_sweep_extractor.py` auto-detects the active subtitle band and progressive fill timings without hand-coding per-line pixel boxes:

```sh
uv run --offline --with numpy python3 scripts/ktv_sweep_extractor.py \
  "$song_id" "$work_dir/video.mkv" "$work_dir/screen.json"
```

To prepare and run the multi-aligner Gold Benchmark (keeping all downloaded media, Demucs stems, and benchmark caches outside git under `/Volumes/AI4TB/orca/cache/koasu-aligner-bench`):

```sh
# 1. CPU-only media preparation
uv run --offline --with numpy --with scipy python3 scripts/benchmark_aligners.py --count 10 --prepare-only

# 2. Single sequential GPU benchmark run (Demucs + aligners)
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers --with demucs \
  python3 scripts/benchmark_aligners.py --count 10 --aligners legacy-mms-nan mms-nan sofa
```

### Stage 2 Pitch-Aware Taigi POJ SOFA Training & Held-Out Gold Benchmark

All training audio, Demucs vocal stems, and 10 ms mel+F0 caches live outside git under `/Volumes/AI4TB/orca/cache/koasu-sofa-train`, and the trained checkpoint is saved to `/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt` (strictly isolated from the 10 unseen Gold Benchmark songs):

```sh
# 1. CPU-only audio preparation for non-benchmark training songs
uv run --offline --with numpy --with scipy python3 scripts/train_sofa_poj.py --stage download

# 2. Sequential GPU Demucs vocal separation + stanza dataset curation
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers --with demucs \
  python3 scripts/train_sofa_poj.py --stage demucs
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers \
  python3 scripts/train_sofa_poj.py --stage build-dataset

# 3. Sequential GPU training (batch_size <= 8 + grad accumulation)
~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \
  uv run --offline --with numpy --with scipy --with torch --with torchaudio --with transformers \
  python3 scripts/train_sofa_poj.py --stage train --epochs 25 --batch-size 4 --grad-accum 4 --lr 6e-4
```

**Unseen 10-Song Gold Benchmark Comparison** (363 total lines across 10 unseen songs; 135 KTV gold onsets with constant visual lead compensated):

| Aligner | Median (ms) | <= 50 ms | <= 100 ms | <= 150 ms | p95 (ms) | % Fallback | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| `legacy-mms-nan` | 147.0 | 17.8% | 34.8% | 51.9% | 486.9 | 74.9% | Pre-Phase-1 per-line CTC (-200 ms bias, 0.65 s/syl cap), 45.7s |
| `mms-nan` | 124.0 | 17.8% | 39.3% | 64.4% | 309.4 | 14.0% | Phase 1 stanza CTC + partial DP + POJ snapping, 64.1s |
| `sofa` | **112.0** | **23.7%** | **45.2%** | **64.4%** | 324.6 | **0.6%** | Stage 2 10 ms pitch-aware SOFA + Joint Occupancy/Edge Viterbi (2/363 fallback lines, 8/10 songs at 0.0% fallback), 67.3s |

Deterministic Taigi POJ grapheme-to-phoneme conversion (~45 phonemes, tone 9 `U+0306`/`U+030B`, `o͘`, `ⁿ`, syllabic `m`/`ng`, loanword detection, and `SOFA` `AP`/`SP` export) lives in `scripts/poj_g2p.py`.

For audio only, omit `--base`. Model-aligned lines carry `audio-mms-nan-ctc` in their `source` field. The aligner combines model scores for tonal variants of a letter and keeps the original POJ in the output. The duration pass uses the model frames as onset cues, fits syllable lengths against the audio, and leaves gaps where the audio drops to a sustained quiet level. If the first window fails, the model can retry with more lead-in inside the preceding line boundary. The command uses the onset estimator when a model result is unavailable or the duration fit moves too far from the model cues. Use the scorer to measure timing accuracy against independent marks.

For songs with prominent accompaniment, supply a separated vocal track with `--vocals "$work_dir/vocals.wav"`. Export it as mono 16 kHz 16-bit PCM from the same video audio, preserving sample zero and the full recording length. The aligner tries the stem first and records accepted lines as `audio-mms-nan-vocals`. It falls back to MMS on the original mix and then to the mix's onset estimator. If the onset estimate starts at the search boundary and the stem has a clear later vocal attack after a quiet lead-in, the generator fits syllable timings on the stem from that attack and records `audio-vocal-onset`. The stem also helps trim sustained quiet tails from newly generated syllables while keeping a short margin for consonant releases. [Demucs vocal separation](https://github.com/facebookresearch/demucs#separating-tracks)

Before trusting a stem as independent evidence, compare it with the original mix at the same sample positions. A copied, resampled, or otherwise near-identical mix is not a vocal separation; the generator detects this case and skips the stem. Do not label mix-only alignments as vocal-stem results. Keep the original audio and separated vocal stem on the same zero point and duration.

Against 155 onsets from the screen sweeps in *Little Umbrella*, the duration fit reduced the median difference from 240 ms to 126 ms on the original mix. Using a vocal stem yielded a 130 ms median and reduced the largest difference from 3.21 s to 1.83 s. These comparisons used subtitle highlights as the reference.

When MMS cannot align a line on its own, the generator can try it with an adjacent line and use the context to locate the phrase. It requires the new span to fit between adjacent lyrics and retain vocal coverage. Large shifts must recover additional vocal audio. An independently measured vocal entrance stays in place. These lines use `audio-mms-nan-context`.

Forced alignment always produces a path, even for a phrase that is absent or poorly heard. Review low-confidence candidates against the real vocal signal and the neighboring lyric boundaries. If a whole-line path is unstable, compare a phrase-context window and confirm that the token locations stay consistent when the window changes. Use voice energy, consonant energy, and voicing together; a quiet syllabic nasal or vowel may be valid even when RMS is low. Reject alignments that land in unsupported silence or carry a token across the next lyric. Keep uncertain files in `draft` until reviewed.

If a repeated lyric was estimated from onsets, the generator can transfer timing from a screen- or MMS-aligned occurrence in the same recording. It checks several parts of the vocal waveform for the same time shift and verifies that the result fits between the adjacent lyrics. It can move two adjacent estimates together when two independently matched donor lines agree on the shift. An independently measured vocal entrance stays in place. Accepted transfers use `audio-repeated-vocals`.

On other generated lines, high-frequency energy in the vocal stem can refine syllable starts for consonants such as `chh` and `s` when the first estimate falls before a clear consonant attack.

Long syllables can include optional `rests` with absolute video `start` and `end` times. During these gaps the karaoke dot stays visible over the current syllable and pauses there until the vocal resumes. Word exports use the original syllable boundaries.

The vocal stem can also recover a clear phrase entrance that falls just before its cue or extend a clipped final vowel when vocal energy continues past its cutoff. It requires a continuous tail and a clear quiet release before extending the syllable, and stops before the next lyric.

If a model-aligned first syllable is almost silent, the generator can move its start to an audible attack after two MMS crops agree on the spacing of the first two syllables.

If an onset estimate puts a syllable in near-silence in both the speech and consonant frequency bands, MMS can retry with a wider window bounded by the adjacent lyrics. The generator keeps the retry when it places fewer syllables in near-silence and retains clear vocals from the original interval. Accepted lines use `audio-mms-nan-expanded`.

If MMS still cannot align a line with multiple syllables in near-silence, the generator can refit it within a single clearly separated vocal phrase. These estimates must preserve the original voiced material and move every affected syllable out of near-silence. They use `audio-vocal-envelope`.

### Transcription and timing

Where the adjacent `PehoejiSTT/LinshoufanWhisperFinetune` checkout is available, its `work/checkpoints/breeze_poj_v2/best` checkpoint can suggest POJ text from short clips via `pojstt.eval.run.WhisperBackend`. Use that checkout’s environment and pass mono 16 kHz float32 audio in clips of up to 30 seconds. Its reported results measure spoken POJ recognition. Use the established lyric text and the screen or audio timing pass for syllable boundaries.

## Preview or score on request

Preview *Little Umbrella* in Syllable mode at `/?song=yt-XaGs8W6MNpM` on the local site. To measure timing accuracy, use independently marked audible onsets from the same recording.

```sh
python3 scripts/syllable_timecodes.py score "$song_id" "songs-syllables/${song_id}.json" "$work_dir/audible-onsets.json"
```

The reference file contains `songId`, `videoId`, and an `onsets` array. Each mark uses 1-based `line` and `syllable` numbers, POJ syllable `text`, and `time` in video seconds. The scorer reports whether at least 90% of marked onsets are within 150 ms and counts missing predictions against the score. Set `status` to `reviewed` only after listening to and correcting the whole song.

## Audit and batch alignment

Use `scripts/audit_song.py` to check POJ orthography hygiene, `corpus-diff` minimal pairs against `origin/main:data/words.json`, timing canaries (including vocal-stem gap verification), and batch diff scope:

```sh
# Audit one or more songs (optionally checking >25s mid-song / >45s outro gaps against vocal stems)
python3 scripts/audit_song.py audit "$song_id" --vocals-dir "$work_dir"

# Include live YouTube IFrame embeddability verification (Check 3b; disabled by default)
python3 scripts/audit_song.py audit "$song_id" --check-embed

# Audit the entire catalog (add --json for machine-readable output or --strict to fail on warnings)
python3 scripts/audit_song.py audit --all

# Verify a batch branch against origin/main (3*N+2 scope, catalog duplicates/sort, words.json SHA-256)
python3 scripts/audit_song.py audit --batch-diff origin/main --vocals-dir "$work_dir"

# Verify YouTube IFrame embeddability BEFORE downloading audio or adding a song (accepts <videoId> or yt-<videoId>)
python3 scripts/audit_song.py check-embed "$video_id" "$song_id"
python3 scripts/audit_song.py check-embed --batch-diff origin/main
python3 scripts/audit_song.py check-embed --all --workers 4 --json --out /tmp/embed_audit.json
```

To run sequential Demucs vocal separation, `breeze-mms300m` syllable alignment (with the `mms-head` review report in `$work_dir/<song_id>/review.json`), word export, and a post-alignment audit across a batch under one `~/.local/bin/gpu-run` lock:

```sh
python3 scripts/audit_song.py align-batch "$song_id_1" "$song_id_2" --work-dir "$work_dir"
```

Each song reads `$work_dir/<song_id>/video.mkv` (or `$work_dir/<song_id>.mkv`), uses `$work_dir/<song_id>/screen.json` automatically when present, and falls back from Demucs `-d mps` to `-d cpu` inside the same GPU lock if needed.
