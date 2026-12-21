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
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import maximum_filter1d, median_filter
from scipy.signal import butter, correlate, sosfiltfilt, stft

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
    for index, ev in enumerate(events):
        ev_start = float(ev.get("start", -999))
        dist = abs(ev_start - seg_start)
        if dist < best_dist and dist <= 2.5:
            best_dist = dist
            best = index
    if best is None:
        return None

    def label(event, field):
        return "".join(char for char in str(event.get(field, "")).casefold() if char.isalnum())

    initial = events[best]
    end = float(initial.get("end", initial["start"]))
    for event in events[best + 1:]:
        start = float(event.get("start", -999))
        if start > end + 1.05 or (next_start is not None and start >= next_start):
            break
        pairs = [(label(initial, field), label(event, field)) for field in ("hanji", "raw")]
        similar = any(min(len(a), len(b)) >= 4
                      and SequenceMatcher(None, a, b, autojunk=False).ratio() >= .72 for a, b in pairs)
        if not similar:
            # A single noisy read at a subtitle change can lose several glyphs.
            # Require an unchanged edge and a stable reading in the next frames.
            first, stable = ("".join(char for char in text if "\u4e00" <= char <= "\u9fff")
                             for text in pairs[0])
            similar = (end == float(initial["start"]) and start == end + 1
                       and float(event.get("end", start)) >= start + 1
                       and min(len(first), len(stable)) >= 5
                       and (first[:3] == stable[:3] or first[-4:] == stable[-4:])
                       and SequenceMatcher(None, first, stable, autojunk=False).ratio() >= .60)
        if not similar:
            break
        end = max(end, float(event.get("end", start)))

    # A lone read that disappeared before this lyric is weak evidence for its end.
    if end == float(initial["start"]) and end <= seg_start - .75:
        return None

    # OCR samples at 1 Hz; actual subtitle disappears between ev_end and ev_end + 1.0
    cand = end + 0.9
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


def isolated_phrase_onset(
    energy: np.ndarray, hop: float, tag: float, *, search_after: float = .65
) -> float | None:
    """Find an unambiguous vocal attack after a quiet lead-in near a lyric cue."""
    first = max(0, round((tag - .64) / hop))
    last = min(len(energy) - 24, round((tag + search_after) / hop))
    if last <= first:
        return None
    level = float(np.quantile(energy[first:last + 24], .85))
    if level < .10:
        return None
    quiet = max(.023, level * .105)
    active = max(.10, level * .38)
    attacks = []
    for i in range(max(first, 24), last + 1):
        if not energy[i - 1] < quiet <= energy[i]:
            continue
        lead = float(np.quantile(energy[i - 18:i - 3], .80))
        voice = float(np.quantile(energy[i + 3:i + 19], .55))
        if lead < quiet and voice > active:
            attacks.append((i, voice / (quiet + lead)))
    if not attacks or (attacks[-1][0] - attacks[0][0]) * hop >= .16:
        return None
    frame, contrast = attacks[0]
    # A breath or a faint spill from the accompaniment can cross the
    # threshold. Require clear separation before moving a published cue.
    return max(0, frame * hop - .02) if contrast >= 4 else None


def vocal_release(start: float, end: float, energy: np.ndarray, hop: float) -> float:
    """Trim a sustained quiet tail when the same span contains a clear vocal."""
    if end - start < .36:
        return end
    first, last = math.ceil(start / hop), math.floor(end / hop)
    if last > len(energy):
        return end
    section = energy[first:last]
    peak = float(np.quantile(section, .90))
    if peak < .18:
        return end
    quiet = min(.065, max(.025, peak * .10))
    last_active = int(np.flatnonzero(section >= quiet)[-1]) + first
    # Keep a short margin for the release or a final unvoiced consonant.
    release = max(start + .11, last_active * hop + .055)
    return release if end - release >= .21 else end


def extended_vocal_release(start: float, end: float, limit: float, energy: np.ndarray, hop: float) -> float | None:
    """Extend a clipped final vowel to its observed release across an MMS blank."""
    import numpy as np

    cap = min(limit, end + 1.25)
    if cap - end < .30 or end - start < .12:
        return None
    first, boundary, last = round(start / hop), round(end / hop), round(cap / hop)
    if first < 0 or last > len(energy) or boundary <= first or last <= boundary:
        return None
    section = energy[first:last]
    peak = float(np.quantile(section, .90))
    if peak < .18:
        return None
    quiet = min(.065, max(.025, peak * .10))
    before = energy[max(first, boundary - 8):boundary]
    after = energy[boundary:min(last, boundary + 8)]
    if len(before) < 6 or len(after) < 6 or min(float(np.median(before)), float(np.median(after))) < quiet:
        return None

    release = vocal_release(start, cap, energy, hop)
    if release <= end + .15 or release >= cap - .12:
        return None
    middle = energy[boundary:round(release / hop)]
    low = middle < quiet
    edges = np.flatnonzero(np.diff(np.r_[False, low, False]))
    if any((b - a) * hop >= .12 for a, b in zip(edges[::2], edges[1::2])):
        return None
    return release


def continuing_vocal_release(start, end, limit, energy, hop, samples, rate):
    """Extend a clipped final vowel only when voicing continues through the cue."""
    if limit - end < .30 or end - start < .16:
        return None
    first = round(end / hop)
    last = min(len(energy), round(min(limit, end + .90) / hop))
    lead = energy[max(round(start / hop), first - 15):first]
    after = energy[first:last]
    if len(lead) < 10 or len(after) < 28 or np.median(lead) < .18:
        return None
    if min(np.quantile(lead[-12:], .30), np.quantile(after[:12], .30)) < .10:
        return None

    def period_at(time):
        center, radius = round(time * rate), round(.023 * rate)
        lo, hi = round(rate / 600), round(rate / 85)
        frame = samples[center - radius:center + radius].astype(np.float64)
        if len(frame) != 2 * radius:
            return None
        frame -= frame.mean()
        power = np.dot(frame, frame)
        if power < 1e-5:
            return None
        correlations = correlate(frame, frame)[len(frame) - 1:] / power
        peaks = np.flatnonzero((correlations[1:-1] > correlations[:-2]) &
                               (correlations[1:-1] >= correlations[2:])) + 1
        peaks = peaks[(peaks >= lo) & (peaks <= hi)]
        if not len(peaks):
            return None
        threshold = max(.63, float(correlations[peaks].max()) * .88)
        return next((lag for lag in peaks if correlations[lag] >= threshold), None)

    before_period, after_period = period_at(end - .035), period_at(end + .035)
    if before_period is None or after_period is None or not .85 <= after_period / before_period <= 1.18:
        return None

    quiet = after < min(.055, float(np.median(lead)) * .13)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    for a, b in zip(edges[::2], edges[1::2]):
        if (b - a) * hop < .18:
            continue
        if not .14 <= a * hop <= .64 or np.mean(after[:a] > .09) < .73:
            return None
        return round(float(min(limit, (first + a) * hop + .045)), 3)
    return None


def frication_energy(samples, rate, hop):
    """Measure high-frequency consonant energy (3.5-7.4 kHz) on the vocal stem's timing grid."""
    band = butter(4, (3500, 7400), btype="bandpass", fs=rate, output="sos")
    filtered = sosfiltfilt(band, samples)
    squares = np.r_[0., np.cumsum(filtered**2, dtype=np.float64)]
    width = round(rate * hop)
    centers = np.arange(0, len(filtered) + 1, width)
    before = np.maximum(0, centers - width)
    after = np.minimum(len(filtered), centers + width)
    return median_filter(np.sqrt((squares[after] - squares[before]) / np.maximum(1, after - before)), size=3)


def nasal_murmur_energy(samples, rate, hop):
    """Measure low-frequency voiced nasal/lateral murmur energy (120-600 Hz) on the timing grid."""
    band = butter(4, (120, 600), btype="bandpass", fs=rate, output="sos")
    filtered = sosfiltfilt(band, samples)
    squares = np.r_[0., np.cumsum(filtered**2, dtype=np.float64)]
    width = round(rate * hop)
    centers = np.arange(0, len(filtered) + 1, width)
    before = np.maximum(0, centers - width)
    after = np.minimum(len(filtered), centers + width)
    return median_filter(np.sqrt((squares[after] - squares[before]) / np.maximum(1, after - before)), size=3)


def estimate_f0_period(samples, rate, time_sec):
    """Return autocorrelation fundamental period (in samples) for 85-600 Hz voicing, or None."""
    center = round(time_sec * rate)
    radius = round(0.023 * rate)
    if center - radius < 0 or center + radius > len(samples):
        return None
    frame = samples[center - radius : center + radius].astype(np.float64)
    if len(frame) != 2 * radius:
        return None
    frame -= frame.mean()
    power = float(np.dot(frame, frame))
    if power < 1e-5:
        return None
    lo, hi = round(rate / 600), round(rate / 85)
    correlations = correlate(frame, frame)[len(frame) - 1 :] / power
    peaks = np.flatnonzero(
        (correlations[1:-1] > correlations[:-2]) & (correlations[1:-1] >= correlations[2:])
    ) + 1
    peaks = peaks[(peaks >= lo) & (peaks <= hi)]
    if not len(peaks):
        return None
    threshold = max(0.60, float(correlations[peaks].max()) * 0.88)
    return next((int(lag) for lag in peaks if correlations[lag] >= threshold), None)


def is_f0_continuous(samples, rate, boundary_sec, *, delta=0.035):
    """Return True when voicing pitch continues smoothly across boundary_sec (vibrato guard)."""
    if samples is None or len(samples) == 0:
        return False
    p_before = estimate_f0_period(samples, rate, boundary_sec - delta)
    p_after = estimate_f0_period(samples, rate, boundary_sec + delta)
    if p_before is None or p_after is None:
        return False
    ratio = p_after / p_before
    return 0.86 <= ratio <= 1.16


def snap_poj_phonetic_boundaries(line, energy, high, murmur, hop, samples=None, rate=16000, lower=0.0):
    """Refine syllable boundaries on a vocal stem using POJ phonetic classes and F0 continuity.

    ``lower`` is the earliest time the line's first syllable may move to (the previous line's end).
    """
    line_lower = float(lower)
    from poj_g2p import analyze_syllable

    units = line["syllables"]
    if not units:
        return
    n_frames = min(len(energy), len(high), len(murmur))

    for i, unit in enumerate(units):
        analysis = analyze_syllable(unit["text"])
        prev_unit = units[i - 1] if i > 0 else None
        lower = (prev_unit["start"] + 0.06) if prev_unit is not None else line_lower
        cur_start = float(unit["start"])
        cur_end = float(unit["end"])

        # Protect sustained vibrato vowels from false internal splits.
        vibrato_continuous = False
        if prev_unit is not None and samples is not None and cur_start - prev_unit["end"] <= 0.04:
            mid_idx = max(0, min(n_frames - 1, round(cur_start / hop)))
            if energy[mid_idx] >= 0.14 and is_f0_continuous(samples, rate, cur_start):
                vibrato_continuous = True

        # 1. Aspirated/fricative initials (ph, th, kh, chh, s, ch): snap to 3.5-7.4 kHz burst onset.
        if not vibrato_continuous and analysis.initial_class in {"aspirated", "fricative"}:
            search_lo = max(0, round(max(lower, cur_start - 0.085) / hop))
            search_hi = min(n_frames, round((cur_start + 0.025) / hop))
            if search_hi - search_lo >= 3:
                seg_h = high[search_lo:search_hi]
                peak_h = float(np.max(seg_h))
                if peak_h >= 0.0025:
                    thresh_h = max(0.0014, peak_h * 0.28)
                    hits = np.flatnonzero(seg_h >= thresh_h)
                    if len(hits):
                        burst_frame = search_lo + int(hits[0])
                        lead_lo = max(0, burst_frame - 4)
                        lead_quiet = (
                            True
                            if burst_frame == lead_lo
                            else float(np.median(high[lead_lo:burst_frame])) < thresh_h * 0.75
                        )
                        cand = max(lower, burst_frame * hop - 0.005)
                        if lead_quiet and 0.02 <= cur_start - cand <= 0.085 and cur_end - cand >= 0.06:
                            unit["start"] = round(float(cand), 3)
                            if prev_unit is not None and prev_unit["end"] > unit["start"]:
                                prev_unit["end"] = unit["start"]

        # 2. Voiced nasals/laterals (m, n, ng, l): snap to 120-600 Hz murmur onset.
        elif not vibrato_continuous and analysis.initial_class == "nasal_lateral":
            search_lo = max(0, round(max(lower, cur_start - 0.075) / hop))
            search_hi = min(n_frames, round((cur_start + 0.02) / hop))
            if search_hi - search_lo >= 3:
                seg_m = murmur[search_lo:search_hi]
                peak_m = float(np.max(seg_m))
                if peak_m >= 0.015:
                    thresh_m = max(0.008, peak_m * 0.30)
                    hits = np.flatnonzero(seg_m >= thresh_m)
                    if len(hits):
                        m_frame = search_lo + int(hits[0])
                        lead_lo = max(0, m_frame - 4)
                        lead_quiet = (
                            True
                            if m_frame == lead_lo
                            else float(np.median(murmur[lead_lo:m_frame])) < thresh_m * 0.72
                        )
                        cand = max(lower, m_frame * hop)
                        if lead_quiet and 0.02 <= cur_start - cand <= 0.075 and cur_end - cand >= 0.06:
                            unit["start"] = round(float(cand), 3)
                            if prev_unit is not None and prev_unit["end"] > unit["start"]:
                                prev_unit["end"] = unit["start"]

        # 3. Checked finals (-p, -t, -k, -h): snap release to sharp stop closure.
        if analysis.is_checked and cur_end - unit["start"] >= 0.16:
            f0 = max(0, round(unit["start"] / hop))
            f1 = min(n_frames, round(cur_end / hop))
            if f1 - f0 >= 8:
                seg_e = energy[f0:f1]
                peak_idx = int(np.argmax(seg_e))
                peak_val = float(seg_e[peak_idx])
                if peak_val >= 0.14:
                    closure_thresh = max(0.04, peak_val * 0.16)
                    after_peak = seg_e[peak_idx + 1 :]
                    low_mask = after_peak < closure_thresh
                    # Require at least 30 ms of quiet closure after the stop.
                    for offset in range(len(low_mask) - 2):
                        if low_mask[offset] and low_mask[offset + 1] and low_mask[offset + 2]:
                            cand_end = (f0 + peak_idx + 1 + offset) * hop + 0.02
                            if cand_end >= unit["start"] + 0.07 and cur_end - cand_end >= 0.05:
                                unit["end"] = round(float(cand_end), 3)
                            break


VOICED_HOP = 0.005
VOICED_DB = 26.0
VOICED_FILL = 0.06


def voiced_activity(samples, rate, *, voice_db=VOICED_DB, fill=VOICED_FILL):
    """Mark voiced frames on a vocal stem (5 ms hop); return ``(mask, frame_times)``.

    A frame is voiced when its smoothed 80-1200 Hz band energy is within ``voice_db`` dB of the
    song's loud-vowel level (97th percentile). Dips of at most ``fill`` seconds inside a run
    (voiced consonants, short breaths) are filled so a held note stays one run.
    """
    from scipy.ndimage import uniform_filter1d

    samples = np.asarray(samples, dtype=np.float64)
    nperseg, step = round(.020 * rate), round(VOICED_HOP * rate)
    if len(samples) < nperseg:
        return np.zeros(0, dtype=bool), np.zeros(0)
    freqs, times, spectrum = stft(samples, rate, nperseg=nperseg, noverlap=nperseg - step,
                                  boundary=None, padded=False)
    band = (freqs >= 80) & (freqs < 1200)
    level = 10 * np.log10((np.abs(spectrum[band]) ** 2).sum(0) + 1e-12)
    level = uniform_filter1d(level, 6)
    voiced = level > float(np.percentile(level, 97)) - voice_db
    edges = np.flatnonzero(np.diff(np.r_[0, (~voiced).astype(np.int8), 0]))
    longest = round(fill / VOICED_HOP)
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a <= longest and a > 0 and b < len(voiced):
            voiced[a:b] = True
    return voiced, times


def voiced_run_end(start, voiced, times, lookahead=.08):
    """End time of the voiced run that contains ``start`` or begins within ``lookahead`` after it."""
    if not len(voiced):
        return None
    edges = np.flatnonzero(np.diff(np.r_[0, voiced.astype(np.int8), 0]))
    run_starts, run_ends = edges[::2], edges[1::2]
    frame = int(np.searchsorted(times, start))
    reach = frame + round(lookahead / VOICED_HOP)
    hits = np.flatnonzero((run_ends > frame) & (run_starts <= reach))
    if not len(hits):
        return None
    return float(times[min(len(times) - 1, run_ends[hits[0]] - 1)])


def internal_vocal_rests(start, end, energy, high, hop):
    """Identify long quiet gaps with clear singing on both sides."""
    if end - start < 1.25:
        return []
    first = math.ceil(start / hop)
    last = min(len(energy), len(high), math.floor(end / hop))
    segment = energy[first:last]
    if len(segment) < round(1.25 / hop):
        return []
    peak = float(np.quantile(segment, .85))
    if peak < .2:
        return []
    quiet = (segment < min(.055, peak * .1)) & (high[first:last] < .002)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    lead = round(.45 / hop)
    flank = round(.22 / hop)
    voice = max(.13, peak * .25)
    rests = []
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a < round(.40 / hop) or a < lead or b + flank > len(segment):
            continue
        # A sung note can fade gradually, but its return should be clear.
        if np.quantile(segment[a - lead:a], .65) < voice or np.median(segment[b:b + flank]) < voice:
            continue
        rests.append({
            "start": round(float((first + a) * hop + .065), 3),
            "end": round(float((first + b) * hop - .045), 3),
        })
    return rests


def voiced_pause(energy, hop, previous_start, boundary, current_end):
    """Find a quiet interval between two voiced regions near an existing boundary."""
    first = max(0, round(max(previous_start, boundary - .75) / hop))
    last = min(len(energy), round(min(current_end, boundary + .75) / hop))
    if last - first < 38:
        return None
    segment = energy[first:last]
    peak = float(np.quantile(segment, .90))
    if peak < .20:
        return None
    quiet = min(.07, max(.023, peak * .11))
    voiced = max(.16, peak * .30)
    low = np.r_[False, segment < quiet, False]
    edges = np.flatnonzero(low[1:] != low[:-1])
    candidates = []
    for a, b in zip(edges[::2], edges[1::2]):
        if a < 11 or b + 13 > len(segment) or b - a < 13:
            continue
        release, vowel = (first + a) * hop + .035, (first + b) * hop - .025
        if not .095 <= abs(vowel - boundary) <= .39 or abs(release - boundary) > .43:
            continue
        if release + .065 > vowel or release < previous_start + .09 or vowel + .105 > current_end:
            continue
        if np.quantile(segment[a - 11:a - 2], .65) >= voiced and np.quantile(segment[b + 2:b + 13], .65) >= voiced:
            candidates.append((release, vowel))
    return candidates[0] if len(candidates) == 1 else None


def consonant_attack(high, hop, release, vowel, boundary):
    """Use sustained frication or aspiration before the vowel as the sung onset."""
    first = round(max(0, release - .065, vowel - .27) / hop)
    last = min(len(high), round((vowel + .04) / hop))
    if last - first < 5:
        return None
    peak = float(np.quantile(high[first:last], .90))
    if peak < .003:
        return None
    loud = max(.0018, peak * .22)
    active = np.r_[False, high[first:last] > loud, False]
    edges = np.flatnonzero(active[1:] != active[:-1])
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a < 3 or (last - first - b) * hop > .14:
            continue
        lead = high[max(0, first + a - 11):max(0, first + a - 2)]
        if len(lead) < 6 or np.quantile(lead, .75) > loud * .70:
            continue
        attack = (first + a) * hop - .012
        if .065 <= attack - boundary <= .30 and attack < vowel + .025:
            return attack
    return None


def repeated_phrase_shift(samples, rate, begin, end, expected_shift):
    """Check multiple parts of a repeated phrase for the same waveform shift."""
    if end - begin < .65:
        return None
    width = round(.30 * rate)
    radius = round(.78 * rate)
    matches = []
    for position in np.linspace(begin + .045, end - .36, 5):
        first = round(position * rate)
        center = round((position + expected_shift) * rate)
        left = max(0, center - radius)
        reference = samples[first:first + width].astype(np.float64)
        search = samples[left:center + radius + width].astype(np.float64)
        if len(reference) != width or len(search) < width + 16 or reference.std() < .005:
            continue
        reference -= reference.mean()
        product = correlate(search, reference, mode="valid")
        integral = np.r_[0., np.cumsum(search)]
        squares = np.r_[0., np.cumsum(search**2)]
        variance = squares[width:] - squares[:-width] - (integral[width:] - integral[:-width])**2 / width
        normalized = product / np.sqrt(np.maximum(variance * np.sum(reference**2), 1e-9))
        best = int(np.argmax(normalized))
        if normalized[best] >= .55:
            matches.append((position, (left + best - first) / rate, float(normalized[best])))
    if len(matches) < 3:
        return None
    offset = float(np.median([shift for _, shift, _ in matches]))
    agreeing = [(pos, strength) for pos, shift, strength in matches if abs(shift - offset) <= .025]
    if len(agreeing) < 3 or agreeing[-1][0] - agreeing[0][0] < (end - begin - .40) * .5:
        return None
    confidence = float(np.median([strength for _, strength in agreeing]))
    return (offset, confidence) if confidence >= .64 else None


def align_line_syllables_dp(
    win_start: float,
    win_end: float,
    syllables: list[dict],
    energy: np.ndarray,
    onset: np.ndarray,
    hop_sec: float,
    *,
    anchor_starts: list[float] | None = None,
    fixed_start: bool = False,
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
    if anchor_starts is None and len(active) >= 8:
        # Start slightly before vocal energy rises (captures initial consonant), cap trim so we stay near seg.start
        trim_l = 0 if fixed_start else max(0, min(int(active[0]), int(round(1.0 / hop_sec))) - 3)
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
    if anchor_starts is None and total_span > max_sane_span:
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
    if anchor_starts is not None:
        model_frames = np.diff([*anchor_starts, win_end]) / grid_sec
        expected_frames = .35 * expected_frames + .65 * model_frames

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
        min_d = max(3 if anchor_starts is not None else 2, int(math.floor(exp_d * 0.35)))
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
            if anchor_starts is not None and k < n_syl:
                drift = abs(i0 * hop_sec + t * grid_sec - anchor_starts[k])
                onset_score -= 2.5 * min(drift / .20, 2.5)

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


def align_spans_with_locked_anchors(
    anchors: list[tuple[float, float]],
    confidences: list[float],
    priors: list[dict],
    win_start: float,
    win_end: float,
    energy: np.ndarray,
    onset: np.ndarray,
    hop_sec: float,
    *,
    lock_threshold: float = 0.40,
) -> list[tuple[float, float]]:
    """Lock high-confidence CTC spans (>= lock_threshold) and DP-interpolate only weak/OOV runs."""
    n = len(anchors)
    if n == 0:
        return []
    if len(confidences) != n or len(priors) != n:
        raise ValueError("anchors, confidences, and priors must have identical length")

    locked = [conf >= lock_threshold for conf in confidences]
    if not any(locked):
        # No high-confidence anchors at all; fall back to standard anchor-guided DP.
        starts = [max(a, win_start + i * 0.001) for i, (a, _) in enumerate(anchors)]
        return align_line_syllables_dp(
            max(win_start, starts[0]), win_end, priors, energy, onset, hop_sec, anchor_starts=starts
        )

    # First, place locked anchors monotonically inside [win_start, win_end].
    resolved: list[tuple[float, float] | None] = [None] * n
    cursor = win_start
    for i in range(n):
        if not locked[i]:
            continue
        a, b = anchors[i]
        a = max(cursor, min(a, win_end - 0.04))
        b = max(a + 0.04, min(b, win_end))
        resolved[i] = (a, b)
        cursor = b

    # Ensure locked spans do not overlap later locked spans if clamped near win_end.
    for i in range(n - 2, -1, -1):
        if resolved[i] is None:
            continue
        next_locked = next((j for j in range(i + 1, n) if resolved[j] is not None), None)
        if next_locked is not None and resolved[i][1] > resolved[next_locked][0]:
            end_cap = resolved[next_locked][0]
            start_val = min(resolved[i][0], end_cap - 0.04)
            resolved[i] = (max(win_start, start_val), max(win_start + 0.04, end_cap))

    # Fill each contiguous unlocked (low-confidence / OOV) run with localized DP.
    i = 0
    while i < n:
        if resolved[i] is not None:
            i += 1
            continue
        j = i
        while j < n and resolved[j] is None:
            j += 1
        left_bound = resolved[i - 1][1] if i > 0 and resolved[i - 1] is not None else max(win_start, anchors[i][0])
        right_bound = resolved[j][0] if j < n and resolved[j] is not None else min(win_end, max(anchors[j - 1][1], left_bound + 0.15 * (j - i)))
        if right_bound <= left_bound + 0.04 * (j - i):
            # Tight gap: distribute proportionally between bounds.
            span = max(0.04 * (j - i), right_bound - left_bound)
            weights = np.array([p["weight"] for p in priors[i:j]], dtype=np.float64)
            weights /= float(weights.sum()) or 1.0
            cur = left_bound
            for offset, w in enumerate(weights):
                nxt = cur + float(w) * span
                resolved[i + offset] = (cur, nxt)
                cur = nxt
        else:
            sub_spans = align_line_syllables_dp(
                left_bound,
                right_bound,
                priors[i:j],
                energy,
                onset,
                hop_sec,
                fixed_start=(i > 0),
            )
            if sub_spans and len(sub_spans) == j - i:
                sub_spans[0] = (left_bound, max(left_bound + 0.03, sub_spans[0][1]))
                sub_spans[-1] = (min(sub_spans[-1][0], right_bound - 0.03), right_bound)
                for offset, sp in enumerate(sub_spans):
                    resolved[i + offset] = sp
            else:
                step = (right_bound - left_bound) / (j - i)
                for offset in range(j - i):
                    a = left_bound + offset * step
                    resolved[i + offset] = (a, a + step)
        i = j

    # Final strict monotonicity pass.
    out: list[tuple[float, float]] = []
    for idx, sp in enumerate(resolved):
        assert sp is not None
        a, b = sp
        if out and a < out[-1][1]:
            a = out[-1][1]
        if b <= a:
            b = a + 0.04
        out.append((a, b))
    return out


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
