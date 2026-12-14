#!/usr/bin/env python3
"""Automated KTV progressive color-sweep extractor for Taigi POJ karaoke videos.

Detects progressive fill-color sweeps (horizontal or vertical) directly from
video frames without requiring hand-coded per-line pixel boxes, and outputs a
standard ``syllable_timecodes.py`` draft JSON (``source: "screen-color-sweep"``).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from syllable_timecodes import draft, lyric_line, read_song, stable_crossing, tokens, write_json


def _rgb_to_saturation(rgb: np.ndarray) -> np.ndarray:
    """Compute simple HSV-style saturation [0, 1] from uint8/float RGB (..., 3)."""
    f = rgb.astype(np.float32) / 255.0
    cmax = np.max(f, axis=-1)
    cmin = np.min(f, axis=-1)
    delta = cmax - cmin
    return np.where(cmax > 1e-4, delta / np.maximum(cmax, 1e-4), 0.0)


def detect_progressive_sweep_band(
    frames_rgb: np.ndarray,
    times: np.ndarray,
    before_time: float,
    after_time: float,
    *,
    min_color_delta: float = 55.0,
    min_changed_pixels: int = 40,
    fill_rgb_bounds: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> dict | None:
    """Detect the dominant progressive-fill subtitle band and per-pixel flip mask.

    Args:
        frames_rgb: Array of shape ``(T, H, W, 3)`` uint8 RGB frames.
        times: Array of shape ``(T,)`` frame timestamps in seconds.
        before_time: Reference timestamp before the lyric fill starts.
        after_time: Reference timestamp after the lyric fill finishes.

    Returns:
        Dict with ``axis`` (``"horizontal"`` or ``"vertical"``), ``bbox``
        ``(x0, y0, x1, y1)``, ``changed`` bool mask ``(H, W)``, and ``filled``
        bool mask ``(T, H, W)``, or ``None`` if no clean progressive fill exists.
    """
    if frames_rgb.ndim != 4 or frames_rgb.shape[0] < 6:
        return None
    left_mask = times <= before_time
    right_mask = times >= after_time
    if int(left_mask.sum()) < 2 or int(right_mask.sum()) < 2:
        return None

    early = np.median(frames_rgb[left_mask].astype(np.float32), axis=0)
    late = np.median(frames_rgb[right_mask].astype(np.float32), axis=0)
    diff = late - early
    dist = np.linalg.norm(diff, axis=-1)

    if fill_rgb_bounds is not None:
        lo = np.asarray(fill_rgb_bounds[0], dtype=np.float32)
        hi = np.asarray(fill_rgb_bounds[1], dtype=np.float32)
        filled = ((frames_rgb >= lo) & (frames_rgb <= hi)).all(axis=-1)
        changed = (filled[left_mask].mean(axis=0) <= 0.30) & (filled[right_mask].mean(axis=0) >= 0.65)
    else:
        # Pixels that transition cleanly from early color to late color (e.g. white -> blue/gold/red).
        sat_early = _rgb_to_saturation(early)
        sat_late = _rgb_to_saturation(late)
        color_shift = (dist >= min_color_delta) & ((sat_late - sat_early >= 0.12) | (dist >= min_color_delta * 1.4))
        if int(color_shift.sum()) < min_changed_pixels:
            return None
        # Project each frame onto the early->late color vector to classify filled vs unfilled.
        denom = np.maximum(np.sum(diff * diff, axis=-1), 1.0)
        proj = np.sum((frames_rgb.astype(np.float32) - early[None, ...]) * diff[None, ...], axis=-1) / denom[None, ...]
        filled = proj >= 0.55
        changed = color_shift & (filled[left_mask].mean(axis=0) <= 0.25) & (filled[right_mask].mean(axis=0) >= 0.70)

    if int(changed.sum()) < min_changed_pixels:
        return None

    # Locate the strongest contiguous horizontal or vertical band of changed pixels.
    ys, xs = np.nonzero(changed)
    h, w = changed.shape
    row_counts = changed.sum(axis=1)
    col_counts = changed.sum(axis=0)

    # Determine dominant sweep axis by correlating pixel flip frame index with x vs y.
    changed_filled = filled[:, changed]  # (T, P)
    first_flip = np.argmax(changed_filled, axis=0).astype(np.float64)
    if np.std(first_flip) < 0.5:
        return None  # Instant flash, not a progressive KTV sweep.

    corr_x = float(np.corrcoef(xs.astype(np.float64), first_flip)[0, 1]) if np.std(xs) > 1.0 else 0.0
    corr_y = float(np.corrcoef(ys.astype(np.float64), first_flip)[0, 1]) if np.std(ys) > 1.0 else 0.0
    if max(abs(corr_x), abs(corr_y)) < 0.45:
        return None

    axis = "horizontal" if abs(corr_x) >= abs(corr_y) else "vertical"
    if axis == "horizontal":
        # Keep the main row band around the peak horizontal projection.
        peak_y = int(np.argmax(row_counts))
        row_thresh = max(2, int(row_counts[peak_y] * 0.12))
        y0 = peak_y
        while y0 > 0 and row_counts[y0 - 1] >= row_thresh:
            y0 -= 1
        y1 = peak_y + 1
        while y1 < h and row_counts[y1] >= row_thresh:
            y1 += 1
        band_mask = np.zeros_like(changed)
        band_mask[y0:y1, :] = changed[y0:y1, :]
        b_ys, b_xs = np.nonzero(band_mask)
        if len(b_xs) < min_changed_pixels:
            return None
        x0, x1 = int(b_xs.min()), int(b_xs.max()) + 1
    else:
        peak_x = int(np.argmax(col_counts))
        col_thresh = max(2, int(col_counts[peak_x] * 0.12))
        x0 = peak_x
        while x0 > 0 and col_counts[x0 - 1] >= col_thresh:
            x0 -= 1
        x1 = peak_x + 1
        while x1 < w and col_counts[x1] >= col_thresh:
            x1 += 1
        band_mask = np.zeros_like(changed)
        band_mask[:, x0:x1] = changed[:, x0:x1]
        b_ys, b_xs = np.nonzero(band_mask)
        if len(b_ys) < min_changed_pixels:
            return None
        y0, y1 = int(b_ys.min()), int(b_ys.max()) + 1

    return {
        "axis": axis,
        "bbox": (x0, y0, x1, y1),
        "changed": band_mask,
        "filled": filled,
        "correlation": corr_x if axis == "horizontal" else corr_y,
    }


def _partition_glyph_cells(
    changed_band: np.ndarray,
    bbox: tuple[int, int, int, int],
    axis: str,
    n_syllables: int,
) -> list[tuple[int, int, int, int]]:
    """Partition the detected subtitle band into ``n_syllables`` glyph boxes."""
    x0, y0, x1, y1 = bbox
    if axis == "horizontal":
        proj = changed_band[y0:y1, x0:x1].sum(axis=0) > 0
        # Find connected active x-runs (glyph blobs).
        edges = np.flatnonzero(np.diff(np.r_[False, proj, False]))
        runs = [(x0 + int(a), x0 + int(b)) for a, b in zip(edges[::2], edges[1::2]) if b - a >= 2]
        if len(runs) == n_syllables:
            return [(rx0, y0, rx1, y1) for rx0, rx1 in runs]
        edges_lin = np.linspace(x0, x1, n_syllables + 1)
        return [(int(round(edges_lin[i])), y0, max(int(round(edges_lin[i])) + 1, int(round(edges_lin[i + 1]))), y1) for i in range(n_syllables)]
    else:
        proj = changed_band[y0:y1, x0:x1].sum(axis=1) > 0
        edges = np.flatnonzero(np.diff(np.r_[False, proj, False]))
        runs = [(y0 + int(a), y0 + int(b)) for a, b in zip(edges[::2], edges[1::2]) if b - a >= 2]
        if len(runs) == n_syllables:
            return [(x0, ry0, x1, ry1) for ry0, ry1 in runs]
        edges_lin = np.linspace(y0, y1, n_syllables + 1)
        return [(x0, int(round(edges_lin[i])), x1, max(int(round(edges_lin[i])) + 1, int(round(edges_lin[i + 1])))) for i in range(n_syllables)]


def extract_line_sweep_from_frames(
    frames_rgb: np.ndarray,
    times: np.ndarray,
    n_syllables: int,
    before_time: float,
    after_time: float,
    *,
    fill_rgb_bounds: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> list[tuple[float, float]] | None:
    """Extract per-syllable ``(start, end)`` sweep spans from RGB frames for one lyric line."""
    if n_syllables <= 0:
        return None
    band = detect_progressive_sweep_band(
        frames_rgb,
        times,
        before_time,
        after_time,
        fill_rgb_bounds=fill_rgb_bounds,
    )
    if band is None:
        return None

    changed = band["changed"]
    filled = band["filled"]
    cells = _partition_glyph_cells(changed, band["bbox"], band["axis"], n_syllables)
    left_mask = times <= before_time

    observed: list[tuple[float, float]] = []
    for cx0, cy0, cx1, cy1 in cells:
        cell_changed = changed[cy0:cy1, cx0:cx1]
        if int(cell_changed.sum()) < 4:
            return None
        cell_filled = filled[:, cy0:cy1, cx0:cx1]
        coverage = cell_filled[:, cell_changed].mean(axis=1)
        try:
            onset_idx = stable_crossing(coverage, 0.17)
            finish_idx = stable_crossing(coverage, 0.86)
        except ValueError:
            return None
        if left_mask[onset_idx] or finish_idx <= onset_idx:
            return None
        observed.append((float(times[onset_idx]), float(times[finish_idx])))

    starts, finishes = zip(*observed)
    ends = (*starts[1:], finishes[-1])
    if any(a >= b for a, b in zip(starts, ends)):
        return None
    return list(zip(starts, ends))


def probe_video_info(video: Path) -> tuple[int, int, float]:
    """Return ``(width, height, duration_sec)`` via ffprobe."""
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(video),
        ],
        text=True,
    )
    data = json.loads(out)
    stream = data["streams"][0]
    return int(stream["width"]), int(stream["height"]), float(data["format"]["duration"])


def decode_window_rgb(
    video: Path,
    start_sec: float,
    end_sec: float,
    crop: tuple[int, int, int, int],
    *,
    fps: float = 15.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Decode cropped RGB24 frames in ``[start_sec, end_sec]`` at uniform ``fps``."""
    x, y, w, h = crop
    dur = max(0.2, end_sec - start_sec)
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
        "-ss", f"{start_sec:.3f}", "-t", f"{dur:.3f}",
        "-i", str(video),
        "-map", "0:v:0",
        "-vf", f"fps={fps},crop={w}:{h}:{x}:{y}",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    raw = subprocess.check_output(cmd)
    frame_bytes = w * h * 3
    n_frames = len(raw) // frame_bytes
    if n_frames == 0:
        return np.empty((0, h, w, 3), dtype=np.uint8), np.empty((0,), dtype=np.float64)
    frames = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape(n_frames, h, w, 3)
    times = start_sec + np.arange(n_frames, dtype=np.float64) / fps
    return frames, times


def extract_ktv_sweeps(
    song_id: str,
    video: Path,
    *,
    crop: tuple[int, int, int, int] | None = None,
    fps: float = 15.0,
    fill_rgb_bounds: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> dict:
    """Auto-extract progressive KTV sweep timings across all lines of ``song_id``."""
    video_id, lyrics = read_song(song_id)
    width, height, duration = probe_video_info(video)
    if crop is None:
        # Default subtitle ROI: lower 32% of frame.
        crop_y = int(round(height * 0.68))
        crop = (0, crop_y, width, height - crop_y)

    result = []
    prev_end = 0.0
    for idx, (tag, text) in enumerate(lyrics):
        syls = list(tokens(text))
        if not syls:
            result.append(None)
            continue
        next_tag = lyrics[idx + 1][0] if idx + 1 < len(lyrics) else duration
        win_start = max(0.0, tag - 0.8)
        win_end = min(duration, next_tag + 0.4, tag + max(4.5, len(syls) * 1.15))
        if win_end - win_start < 0.8:
            result.append(None)
            continue
        frames, times = decode_window_rgb(video, win_start, win_end, crop, fps=fps)
        before_time = max(win_start + 0.15, tag - 0.25)
        after_time = min(win_end - 0.15, max(before_time + 0.5, next_tag - 0.15))
        spans = extract_line_sweep_from_frames(
            frames,
            times,
            len(syls),
            before_time,
            after_time,
            fill_rgb_bounds=fill_rgb_bounds,
        )
        if spans and spans[0][0] >= prev_end:
            line = lyric_line(text, spans, "screen-color-sweep")
            result.append(line)
            prev_end = line["syllables"][-1]["end"]
        else:
            result.append(None)
    return draft(song_id, video_id, result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("song_id")
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--crop", type=str, default=None, help="Optional subtitle ROI as x,y,w,h")
    parser.add_argument("--fps", type=float, default=15.0, help="Frame sampling rate (default: 15)")
    args = parser.parse_args()

    crop_tuple = None
    if args.crop:
        parts = [int(p) for p in args.crop.split(",")]
        if len(parts) != 4:
            parser.error("--crop must be x,y,w,h")
        crop_tuple = tuple(parts)

    data = extract_ktv_sweeps(args.song_id, args.video, crop=crop_tuple, fps=args.fps)
    detected = sum(1 for line in data["lines"] if line is not None)
    write_json(args.output, data)
    print(f"{args.song_id}: extracted {detected}/{len(data['lines'])} progressive KTV lines -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
