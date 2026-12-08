#!/usr/bin/env python3
"""
Align per-word Pe̍h-ōe-jī (POJ) karaoke timecodes for all songs in Pehoeji Koasu
by combining:
  1. On-screen subtitle OCR windows (scripts/ocr-subs/<song-id>.json)
  2. Sentence timecodes & POJ lyrics (songs/<song-id>.md)
  3. Real YouTube audio (vocal-bandpass energy + spectral flux syllable onset DP)

Outputs separate word-timecode JSON files to:
  songs-words/<song-id>.json

Run via:
  uv run --with numpy --with scipy python3 scripts/align_word_timecodes.py
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import maximum_filter1d, median_filter
from scipy.signal import butter, sosfiltfilt, stft

ROOT = Path(__file__).resolve().parent.parent
SONGS_DIR = ROOT / "songs"
OCR_DIR = ROOT / "scripts" / "ocr-subs"
OUT_DIR = ROOT / "songs-words"
AUDIO_CACHE = Path("/tmp/poj-audio-cache")

STRIP_PUNCT_RE = re.compile(
    r"^[\s.,!?:;\"'“”‘’「」『』()\[\]{}……—–·~，、。！？；：]+|"
    r"[\s.,!?:;\"'“”‘’「」『』()\[\]{}……—–·~，、。！？；：]+$"
)
TRAILING_PAUSE_RE = re.compile(r"[,，、.;；!?！？…]$")
TIME_LINE_RE = re.compile(r"^\[(\d+):(\d{2})\]\s*(.*)$")


def parse_song_md(path: Path) -> tuple[dict[str, str], list[dict]]:
    text = path.read_text(encoding="utf-8")
    front: dict[str, str] = {}
    body = text
    m = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                front[k.strip()] = v.strip()
        body = text[m.end() :]

    segs: list[dict] = []
    for raw in body.splitlines():
        line = raw.strip()
        tm = TIME_LINE_RE.match(line)
        if not tm:
            continue
        start = int(tm.group(1)) * 60 + int(tm.group(2))
        rest = tm.group(3)
        if " | " in rest:
            rest = rest.split(" | ", 1)[0]
        poj = rest.strip()
        if poj:
            segs.append({"start": float(start), "end": None, "poj": poj})

    for i, seg in enumerate(segs):
        nxt = None
        for j in range(i + 1, len(segs)):
            if segs[j]["start"] > seg["start"]:
                nxt = segs[j]["start"]
                break
        seg["end"] = nxt

    return front, segs


def load_ocr_events(song_id: str) -> list[dict]:
    p = OCR_DIR / f"{song_id}.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("events", [])
    except Exception:
        return []


def match_ocr_end(seg_start: float, next_start: float | None, events: list[dict]) -> float | None:
    """Find the matching on-screen OCR subtitle event's end timestamp."""
    if not events:
        return None
    best = None
    best_dist = 999.0
    for ev in events:
        ev_start = float(ev.get("start", -999))
        ev_end = float(ev.get("end", ev_start))
        dist = abs(ev_start - seg_start)
        if dist < best_dist and dist <= 2.5:
            best_dist = dist
            best = ev_end
    if best is None:
        return None
    # OCR samples at 1 Hz; actual subtitle disappears between ev_end and ev_end + 1.0
    cand = best + 0.9
    if next_start is not None:
        cand = min(cand, next_start + 0.05)
    return max(seg_start + 0.6, cand)


def syllable_phonetic_weight(syl: str, is_word_final: bool, is_line_final: bool, has_pause: bool) -> float:
    """Taigi POJ phonetic duration prior (checked tones shorter, open/final syllables longer)."""
    clean = unicodedata.normalize("NFD", STRIP_PUNCT_RE.sub("", syl)).lower()
    base = re.sub(r"[\u0300-\u036f]", "", clean)
    if not base:
        return 0.6

    # Checked / entering tones in POJ end in -p, -t, -k, -h (excluding -ch/-ng)
    is_checked = bool(re.search(r"(?:p|t|k|h)$", base)) and not base.endswith("ch")
    w = 0.78 if is_checked else 1.05

    # Diphthongs / nasalized vowels carry slightly more sung duration
    if len(re.findall(r"[aeiou]", base)) >= 2 or "ⁿ" in syl or "ng" in base:
        w *= 1.10

    if has_pause and is_word_final:
        w *= 1.28
    elif is_line_final:
        w *= 1.32

    return w


def split_poj_words_and_syllables(poj: str) -> tuple[list[str], list[dict]]:
    raw_words = [w for w in poj.strip().split() if w]
    syllables: list[dict] = []
    for wi, word in enumerate(raw_words):
        has_pause = bool(TRAILING_PAUSE_RE.search(word))
        cleaned = STRIP_PUNCT_RE.sub("", word)
        parts = [p for p in cleaned.split("-") if p] or [word]
        for si, part in enumerate(parts):
            is_word_final = si == len(parts) - 1
            is_line_final = (wi == len(raw_words) - 1) and is_word_final
            w = syllable_phonetic_weight(part, is_word_final, is_line_final, has_pause)
            syllables.append(
                {
                    "word_idx": wi,
                    "syl": part,
                    "weight": w,
                    "is_word_start": si == 0,
                }
            )
    return raw_words, syllables


def download_audio_wav(video_id: str, song_id: str) -> Path:
    AUDIO_CACHE.mkdir(parents=True, exist_ok=True)
    wav_path = AUDIO_CACHE / f"{song_id}.wav"
    if wav_path.exists() and wav_path.stat().st_size > 10_000:
        return wav_path

    raw_tmpl = str(AUDIO_CACHE / f"{song_id}.%(ext)s")
    url = f"https://www.youtube.com/watch?v={video_id}"
    cmd_dl = [
        "yt-dlp",
        "-f",
        "bestaudio[abr<=128]/bestaudio/worst",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "-o",
        raw_tmpl,
        url,
    ]
    subprocess.run(cmd_dl, check=True)

    # Find downloaded file
    downloaded = None
    for f in AUDIO_CACHE.glob(f"{song_id}.*"):
        if f.suffix != ".wav" and not f.name.endswith(".part"):
            downloaded = f
            break
    if downloaded is None:
        raise FileNotFoundError(f"Audio download failed for {song_id} ({video_id})")

    cmd_ff = [
        "ffmpeg",
        "-y",
        "-i",
        str(downloaded),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-vn",
        "-loglevel",
        "error",
        str(wav_path),
    ]
    subprocess.run(cmd_ff, check=True)
    try:
        downloaded.unlink()
    except OSError:
        pass
    return wav_path


def extract_vocal_features(wav_path: Path) -> tuple[np.ndarray, np.ndarray, float, float]:
    """
    Compute 10ms-hop vocal-band RMS energy and spectral-flux syllable onset strength.
    Returns (energy_norm, onset_norm, hop_sec, total_duration).
    """
    sr, data = wavfile.read(str(wav_path))
    if data.ndim > 1:
        data = data.mean(axis=1)
    if np.issubdtype(data.dtype, np.integer):
        data = data.astype(np.float32) / float(np.iinfo(data.dtype).max)
    else:
        data = data.astype(np.float32)

    total_dur = len(data) / float(sr)

    # Bandpass 180 Hz – 3400 Hz (singing voice fundamental + vowel/consonant formants)
    sos = butter(4, [180.0, 3400.0], btype="bandpass", fs=sr, output="sos")
    vocal = sosfiltfilt(sos, data).astype(np.float32)

    nperseg = 512  # 32ms window at 16kHz
    hop = 160      # 10ms hop
    hop_sec = hop / float(sr)
    _, _, Zxx = stft(vocal, fs=sr, nperseg=nperseg, noverlap=nperseg - hop, boundary="zeros")
    mag = np.abs(Zxx)

    # Log-compressed magnitude spectrogram (highlights consonant-vowel transitions even in soft singing)
    log_mag = np.log1p(12.0 * mag)

    # Vocal energy across formant bins (~220Hz..3200Hz)
    energy = np.sqrt(np.mean(mag[7:105, :] ** 2, axis=0) + 1e-12)
    energy = median_filter(energy, size=5)
    e_hi = float(np.percentile(energy, 95)) or 1e-6
    energy_norm = np.clip(energy / e_hi, 0.0, 1.5)

    # Spectral flux (positive frame-to-frame increase in log-magnitude across vocal band)
    diff = np.diff(log_mag[7:105, :], axis=1, prepend=log_mag[7:105, :1])
    flux = np.sum(np.maximum(0.0, diff), axis=0)
    # Local baseline subtraction so steady vibrato/sustained notes don't look like new onsets
    local_med = median_filter(flux, size=25)
    onset = np.maximum(0.0, flux - local_med)
    # Smooth slightly (~30ms) for clean peak picking
    onset = np.convolve(onset, np.array([0.2, 0.6, 0.2], dtype=np.float32), mode="same")
    o_hi = float(np.percentile(onset, 98)) or 1e-6
    onset_norm = np.clip(onset / o_hi, 0.0, 2.0)

    return energy_norm, onset_norm, hop_sec, total_dur


def align_line_syllables_dp(
    win_start: float,
    win_end: float,
    syllables: list[dict],
    energy: np.ndarray,
    onset: np.ndarray,
    hop_sec: float,
) -> list[tuple[float, float]]:
    """
    Monotonic Dynamic Programming aligning N syllables to vocal onsets & energy inside [win_start, win_end].
    """
    n_syl = len(syllables)
    if n_syl == 0:
        return []

    i0 = max(0, int(round(win_start / hop_sec)))
    i1 = min(len(energy) - 1, int(round(win_end / hop_sec)))
    if i1 <= i0 + 4:
        # Degenerate tiny window fallback
        span = max(0.4, win_end - win_start)
        weights = np.array([s["weight"] for s in syllables], dtype=np.float64)
        weights /= weights.sum()
        cur = win_start
        out = []
        for w in weights:
            nxt = cur + float(w) * span
            out.append((cur, nxt))
            cur = nxt
        return out

    seg_e = energy[i0 : i1 + 1]
    seg_o = onset[i0 : i1 + 1]

    # Step 1: Trim leading/trailing non-vocal silence inside the OCR subtitle window
    peak_e = float(np.max(seg_e)) if len(seg_e) else 0.0
    thresh = max(0.06, peak_e * 0.16)
    active = np.where(seg_e >= thresh)[0]
    if len(active) >= 8:
        # Start slightly before vocal energy rises (captures initial consonant), cap trim so we stay near seg.start
        trim_l = min(int(active[0]), int(round(1.0 / hop_sec)))
        trim_l = max(0, trim_l - 3)
        trim_r = min(len(seg_e) - 1, int(active[-1]) + 8)
        if trim_r - trim_l >= max(10, n_syl * 5):
            i0 = i0 + trim_l
            i1 = i0 + (trim_r - trim_l)
            seg_e = energy[i0 : i1 + 1]
            seg_o = onset[i0 : i1 + 1]

    # Downsample to 20ms grid for fast exact DP
    step = 2
    grid_sec = hop_sec * step
    g_e = seg_e[::step]
    g_o = maximum_filter1d(seg_o, size=3)[::step]
    T = len(g_e)
    total_span = max(0.4, (T - 1) * grid_sec)

    # Cap unrealistically huge gaps (e.g., if OCR stayed on screen over an instrumental break)
    weights = np.array([s["weight"] for s in syllables], dtype=np.float64)
    w_sum = float(weights.sum()) or 1.0
    max_sane_span = max(3.2, w_sum * 0.95)
    if total_span > max_sane_span:
        T = min(T, max(n_syl + 2, int(round(max_sane_span / grid_sec)) + 1))
        g_e = g_e[:T]
        g_o = g_o[:T]
        total_span = (T - 1) * grid_sec

    if n_syl == 1 or T <= n_syl + 2:
        t_start = i0 * hop_sec
        cur = t_start
        out = []
        for w in weights / w_sum:
            nxt = cur + float(w) * total_span
            out.append((cur, nxt))
            cur = nxt
        return out

    # Target duration (in 20ms frames) for each syllable
    expected_frames = (weights / w_sum) * (T - 1)

    # Cumulative vocal activity to reward placing syllables over active singing (not silence gaps)
    cum_e = np.concatenate([[0.0], np.cumsum(np.clip(g_e, 0.0, 1.0))])

    # DP over boundary frames b[0..n_syl], where b[0] = 0 and b[n_syl] = T - 1
    # State dp[k, t] = best score placing boundary k at frame t
    NEG_INF = -1e18
    dp = np.full((n_syl + 1, T), NEG_INF, dtype=np.float64)
    back = np.zeros((n_syl + 1, T), dtype=np.int32)
    dp[0, 0] = 0.0

    for k in range(1, n_syl + 1):
        exp_d = max(3.0, float(expected_frames[k - 1]))
        min_d = max(2, int(math.floor(exp_d * 0.35)))
        max_d = max(min_d + 2, int(math.ceil(exp_d * 2.45)))

        is_word_boundary = (k < n_syl) and syllables[k]["is_word_start"]
        onset_bonus_scale = 1.45 if is_word_boundary else 0.95

        t_min = k * 2
        t_max = T - 1 if k == n_syl else T - 1 - (n_syl - k) * 2
        if k == n_syl:
            t_range = [T - 1]
        else:
            t_range = range(t_min, t_max + 1)

        for t in t_range:
            p_lo = max(0, t - max_d)
            p_hi = min(t - min_d, T - 1)
            if p_hi < p_lo:
                continue
            prev_vals = dp[k - 1, p_lo : p_hi + 1]
            if not np.any(prev_vals > NEG_INF / 2):
                continue

            durs = (t - np.arange(p_lo, p_hi + 1)).astype(np.float64)
            # Smooth log-ratio duration penalty (symmetric for too-short vs too-long)
            dur_pen = -1.65 * (np.log(durs / exp_d) ** 2)

            # Mean vocal energy over syllable span (discourages spanning empty silence)
            mean_e = (cum_e[t] - cum_e[p_lo : p_hi + 1]) / np.maximum(1.0, durs)
            energy_score = 0.55 * mean_e

            # Onset peak bonus right at the start of the NEXT syllable (boundary t)
            onset_score = onset_bonus_scale * float(g_o[t]) if k < n_syl else 0.0

            scores = prev_vals + dur_pen + energy_score + onset_score
            best_rel = int(np.argmax(scores))
            dp[k, t] = float(scores[best_rel])
            back[k, t] = p_lo + best_rel

    # Backtrack boundaries
    if dp[n_syl, T - 1] <= NEG_INF / 2:
        # Safe proportional fallback if constraints were tight
        t_start = i0 * hop_sec
        cur = t_start
        out = []
        for w in weights / w_sum:
            nxt = cur + float(w) * total_span
            out.append((cur, nxt))
            cur = nxt
        return out

    bounds = [0] * (n_syl + 1)
    bounds[n_syl] = T - 1
    for k in range(n_syl, 0, -1):
        bounds[k - 1] = int(back[k, bounds[k]])

    base_sec = i0 * hop_sec
    return [
        (base_sec + bounds[k] * grid_sec, base_sec + bounds[k + 1] * grid_sec)
        for k in range(n_syl)
    ]


def align_song(song_id: str) -> dict:
    md_path = SONGS_DIR / f"{song_id}.md"
    front, segs = parse_song_md(md_path)
    video_id = front.get("videoId", "")
    if not video_id:
        raise ValueError(f"Missing videoId in {md_path}")

    ocr_events = load_ocr_events(song_id)
    wav_path = download_audio_wav(video_id, song_id)
    energy, onset, hop_sec, total_dur = extract_vocal_features(wav_path)

    aligned_lines: list[dict] = []
    prev_word_end = 0.0

    for idx, seg in enumerate(segs):
        s_start = float(seg["start"])
        next_start = seg["end"]
        ocr_end = match_ocr_end(s_start, next_start, ocr_events)

        raw_words, syllables = split_poj_words_and_syllables(seg["poj"])
        if not raw_words:
            continue

        # Window bounds combining sentence start, OCR end, and next sentence start
        win_start = max(prev_word_end, s_start - 0.15) if idx > 0 else max(0.0, s_start - 0.25)
        if ocr_end is not None:
            win_end = ocr_end
        elif next_start is not None:
            win_end = next_start
        else:
            win_end = min(total_dur, s_start + max(3.5, len(syllables) * 0.65))

        if next_start is not None:
            win_end = min(win_end, next_start + 0.05)
        win_end = min(total_dur, max(win_start + 0.5, win_end))

        syl_spans = align_line_syllables_dp(win_start, win_end, syllables, energy, onset, hop_sec)

        # Group syllables back into POJ words
        word_entries: list[dict] = []
        for wi, word_text in enumerate(raw_words):
            idxs = [si for si, s in enumerate(syllables) if s["word_idx"] == wi]
            w_start = round(syl_spans[idxs[0]][0], 2)
            w_end = round(syl_spans[idxs[-1]][1], 2)
            if word_entries and w_start < word_entries[-1]["end"]:
                w_start = word_entries[-1]["end"]
            if w_end <= w_start:
                w_end = round(w_start + 0.12, 2)
            word_entries.append({"text": word_text, "start": w_start, "end": w_end})

        line_start = word_entries[0]["start"]
        line_end = word_entries[-1]["end"]
        prev_word_end = line_end

        aligned_lines.append(
            {
                "start": line_start,
                "end": line_end,
                "words": word_entries,
            }
        )

    result = {
        "songId": song_id,
        "videoId": video_id,
        "mode": "word",
        "method": "audio-vocal-onset-dp+ocr-window",
        "lines": aligned_lines,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{song_id}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    targets = sys.argv[1:] if len(sys.argv) > 1 else sorted(p.stem for p in SONGS_DIR.glob("*.md"))
    total_lines = 0
    total_words = 0
    for idx, song_id in enumerate(targets, 1):
        res = align_song(song_id)
        n_lines = len(res["lines"])
        n_words = sum(len(l["words"]) for l in res["lines"])
        total_lines += n_lines
        total_words += n_words
        print(f"[{idx:02d}/{len(targets):02d}] {song_id}: {n_lines} lines, {n_words} words aligned", flush=True)
    print(f"DONE: {len(targets)} songs, {total_lines} lines, {total_words} timed POJ words.")


if __name__ == "__main__":
    main()
