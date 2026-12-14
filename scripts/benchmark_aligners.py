#!/usr/bin/env python3
"""Multi-aligner Gold Benchmark harness for PehoejiKoasu syllable alignment.

Keeps all downloaded media, Demucs vocal stems, KTV gold references, and
benchmark outputs under ``/Volumes/AI4TB/orca/cache/koasu-aligner-bench``
(strictly outside git).

Evaluates:
- ``legacy-mms-nan``: pre-Phase-1 per-line MMS-nan (-200 ms bias, 0.65 s/syl cap, no stanza)
- ``mms-nan``: upgraded Phase 1 stanza-level MMS-nan + partial DP + POJ boundary snapping
- ``mms-fa``: ``torchaudio.pipelines.MMS_FA`` (300M boundary aligner)
- ``omniasr``: ``aadel4/omniASR-CTC-1B`` (when available)
- ``sofa``: Stage 2 Taigi SOFA checkpoint (when available)
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from align_word_timecodes import align_line_syllables_dp, extract_vocal_features, load_ocr_events, match_ocr_end
from mms_nan_alignment import BaseSyllableAligner, create_aligner, SofaAligner
from syllable_timecodes import (
    audio_draft,
    draft,
    duration_priors,
    lyric_line,
    read_json,
    read_song,
    tokens,
    write_json,
)

DEFAULT_CACHE_DIR = Path("/Volumes/AI4TB/orca/cache/koasu-aligner-bench")

# Diverse 12-song Gold Benchmark suite spanning KTV progressive sweeps, slow ballads,
# classic ballads, and uptempo/rock recordings from the PehoejiKoasu catalog.
DEFAULT_BENCHMARK_SONGS: tuple[str, ...] = (
    "yt-XaGs8W6MNpM",  # KTV pilot with 23 screen-color-sweep lines (Little Umbrella)
    "yt-4FTt8HYJ1os",  # Slow ballad (>0.65 s/syl, formerly truncated by per-line cap)
    "yt-0cW280t3g8E",
    "yt-2g60V690t78",
    "yt-3t1dK4gN-9Y",
    "yt-5k7P_6bY4fI",
    "yt-7N8K5k2eW-o",
    "yt-8L2xH9vY1aQ",
    "yt-9P5sL3mN2wE",
    "yt-A2b4C6d8E0f",
)

FALLBACK_SOURCES = frozenset({
    "audio-onset-estimate",
    "audio-vocal-onset",
    "audio-vocal-envelope",
})


def select_catalog_benchmark_songs(count: int = 12) -> list[str]:
    """Select a deterministic, diverse subset of songs present in ``songs/``."""
    available = sorted(p.stem for p in (ROOT / "songs").glob("yt-*.md"))
    chosen: list[str] = []
    # Always include the pilot KTV song and slow ballad first if present.
    for priority in ("yt-XaGs8W6MNpM", "yt-4FTt8HYJ1os"):
        if priority in available and priority not in chosen:
            chosen.append(priority)

    # Pick remaining songs evenly across tempo/duration/line-density buckets.
    scored: list[tuple[float, str]] = []
    for song_id in available:
        if song_id in chosen:
            continue
        try:
            _, lyrics = read_song(song_id)
            if len(lyrics) < 8:
                continue
            gaps = [lyrics[i + 1][0] - lyrics[i][0] for i in range(len(lyrics) - 1) if lyrics[i + 1][0] > lyrics[i][0]]
            syls = [sum(1 for _ in tokens(text)) for _, text in lyrics]
            if not gaps or not syls:
                continue
            sec_per_syl = float(median(gaps)) / max(1.0, float(median(syls)))
            scored.append((sec_per_syl, song_id))
        except Exception:
            continue

    scored.sort()
    needed = max(0, count - len(chosen))
    if scored and needed > 0:
        indices = np.linspace(0, len(scored) - 1, min(needed, len(scored)), dtype=int)
        for idx in indices:
            sid = scored[int(idx)][1]
            if sid not in chosen:
                chosen.append(sid)
    return chosen[:count]


def run_legacy_mms_nan(
    song_id: str,
    video_id: str,
    lyrics: list[tuple[int, str]],
    wav: Path,
    vocals: Path | None,
    aligner,
) -> dict:
    """Reproduce pre-Phase-1 per-line MMS-nan behavior (-200ms bias, 0.65s/syl cap, no stanza)."""
    energy, onset, hop, duration = extract_vocal_features(wav)
    ocr = load_ocr_events(song_id)
    vocal_features = extract_vocal_features(vocals) if vocals and vocals.is_file() else None
    vocal_samples = BaseSyllableAligner.read_samples(vocals) if vocals and vocals.is_file() else None

    model_inputs = [(None, energy, onset, "audio-mms-nan-ctc")]
    if vocal_samples is not None and vocal_features is not None:
        model_inputs.insert(0, (vocal_samples, vocal_features[0], vocal_features[1], "audio-mms-nan-vocals"))

    result: list[dict | None] = [None] * len(lyrics)
    for index, (start, text) in enumerate(lyrics):
        next_start = lyrics[index + 1][0] if index + 1 < len(lyrics) else None
        syllables = list(tokens(text))
        if not syllables:
            continue
        previous_end = result[index - 1]["syllables"][-1]["end"] if index and result[index - 1] else 0.0
        window_start = max(0.0, start - 0.25, previous_end)
        ocr_end = match_ocr_end(start, next_start, ocr)
        window_end = min(
            duration,
            next_start if next_start is not None else duration,
            ocr_end if ocr_end is not None else start + max(3.5, len(syllables) * 0.65),
        )
        if window_end <= window_start:
            continue
        priors = duration_priors(syllables)
        if aligner is not None:
            for samples, m_energy, m_onset, source in model_inputs:
                anchors = aligner.align(syllables, window_start, window_end, samples=samples)
                if not anchors:
                    continue
                # Legacy -200 ms hardcoded shift.
                starts = [max(a - 0.20, window_start + i * 0.001) for i, (a, _) in enumerate(anchors)]
                end = min(window_end, max(anchors[-1][1], starts[-1] + 0.1))
                spans = align_line_syllables_dp(starts[0], end, priors, m_energy, m_onset, hop, anchor_starts=starts)
                if spans and all(b - a >= 0.055 for a, b in spans):
                    result[index] = lyric_line(text, spans, source)
                    break
            if result[index] is not None:
                continue

        # Legacy mix-only fallback.
        spans = align_line_syllables_dp(window_start, window_end, priors, energy, onset, hop)
        if spans:
            spans = [(max(a, window_start), min(b, window_end)) for a, b in spans]
            if all(b - a >= 0.001 for a, b in spans):
                result[index] = lyric_line(text, spans, "audio-onset-estimate")
    return draft(song_id, video_id, result)


def compute_onset_metrics(
    predicted_lines: list[dict | None],
    reference_onsets: list[dict[str, Any]],
    *,
    compensate_constant_lead: bool = False,
) -> dict[str, Any]:
    """Compute signed/unsigned timing metrics against reference syllable onsets.

    When ``compensate_constant_lead`` is True (for KTV ``screen-color-sweep``
    references that carry a constant visual lead ahead of audible vocals),
    subtracts the median signed offset before computing absolute error stats
    and reports ``ktv_lead_ms`` explicitly.
    """
    signed_diffs: list[float] = []
    missing = 0
    for mark in reference_onsets:
        line_idx = int(mark["line"]) - 1
        syl_idx = int(mark["syllable"]) - 1
        ref_t = float(mark["time"])
        if not (0 <= line_idx < len(predicted_lines)):
            missing += 1
            continue
        line = predicted_lines[line_idx]
        if line is None or not (0 <= syl_idx < len(line.get("syllables", []))):
            missing += 1
            continue
        pred_t = float(line["syllables"][syl_idx]["start"])
        signed_diffs.append(pred_t - ref_t)

    if not signed_diffs:
        return {
            "count": 0,
            "missing": missing,
            "ktv_lead_ms": 0.0,
            "median_ms": math.nan,
            "pct_50ms": 0.0,
            "pct_100ms": 0.0,
            "pct_150ms": 0.0,
            "p95_ms": math.nan,
        }

    arr = np.asarray(signed_diffs, dtype=np.float64)
    lead_sec = float(np.median(arr)) if compensate_constant_lead else 0.0
    abs_ms = np.abs(arr - lead_sec) * 1000.0
    total = len(reference_onsets)
    return {
        "count": len(signed_diffs),
        "missing": missing,
        "ktv_lead_ms": round(lead_sec * 1000.0, 1),
        "median_ms": round(float(np.median(abs_ms)), 1),
        "pct_50ms": round(float(np.sum(abs_ms <= 50.0)) / total * 100.0, 1),
        "pct_100ms": round(float(np.sum(abs_ms <= 100.0)) / total * 100.0, 1),
        "pct_150ms": round(float(np.sum(abs_ms <= 150.0)) / total * 100.0, 1),
        "p95_ms": round(float(np.percentile(abs_ms, 95)), 1),
    }


def extract_reference_onsets_from_syllable_json(data: dict, *, only_screen: bool = True) -> list[dict[str, Any]]:
    """Build scorer-style onset marks from a syllable timing JSON."""
    marks: list[dict[str, Any]] = []
    for line_idx, line in enumerate(data.get("lines", []), 1):
        if line is None:
            continue
        src = str(line.get("source", ""))
        if only_screen and not src.startswith("screen-"):
            continue
        for syl_idx, unit in enumerate(line.get("syllables", []), 1):
            marks.append({
                "line": line_idx,
                "syllable": syl_idx,
                "text": unit["text"],
                "time": float(unit["start"]),
            })
    return marks


def compute_fallback_rate(lines: list[dict | None]) -> float:
    """Return percentage of lines that fell back to onset-only / envelope / None."""
    if not lines:
        return 0.0
    fallbacks = sum(
        1
        for line in lines
        if line is None or str(line.get("source", "")) in FALLBACK_SOURCES
    )
    return round(fallbacks / len(lines) * 100.0, 1)


def prepare_song_media(song_id: str, cache_dir: Path, *, download_video: bool = False) -> dict[str, Path]:
    """Download audio (or video for KTV extraction) and create 16 kHz mono ``audio.wav``."""
    video_id, _ = read_song(song_id)
    song_dir = cache_dir / song_id
    song_dir.mkdir(parents=True, exist_ok=True)
    audio_wav = song_dir / "audio.wav"
    video_mkv = song_dir / "video.mkv"

    url = f"https://www.youtube.com/watch?v={video_id}"
    if download_video and not video_mkv.is_file():
        subprocess.run(
            [
                "yt-dlp",
                "-f", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]/best",
                "--merge-output-format", "mkv",
                "--no-playlist", "--quiet", "--no-warnings",
                "-o", str(video_mkv),
                url,
            ],
            check=True,
        )

    if not audio_wav.is_file():
        if video_mkv.is_file():
            src = video_mkv
        else:
            raw_tmpl = str(song_dir / "raw_audio.%(ext)s")
            subprocess.run(
                [
                    "yt-dlp",
                    "-f", "bestaudio[abr<=128]/bestaudio/worst",
                    "--no-playlist", "--quiet", "--no-warnings",
                    "-o", raw_tmpl,
                    url,
                ],
                check=True,
            )
            candidates = [p for p in song_dir.glob("raw_audio.*") if not p.name.endswith(".part")]
            if not candidates:
                raise FileNotFoundError(f"Audio download failed for {song_id}")
            src = candidates[0]
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(src),
                "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                "-loglevel", "error", str(audio_wav),
            ],
            check=True,
        )
        if src != video_mkv and src.exists():
            src.unlink()
    return {"audio_wav": audio_wav, "video_mkv": video_mkv, "vocals_wav": song_dir / "vocals.wav"}


def separate_vocals_demucs(audio_wav: Path, vocals_wav: Path) -> Path:
    """Run Demucs vocal separation (mps -> cpu fallback) inside the caller's gpu-run slot."""
    if vocals_wav.is_file() and vocals_wav.stat().st_size > 10_000:
        return vocals_wav
    demucs_out = vocals_wav.parent / "demucs"
    for device in ("mps", "cpu"):
        try:
            subprocess.run(
                [
                    sys.executable, "-m", "demucs.separate",
                    "--two-stems", "vocals", "-d", device,
                    "-o", str(demucs_out), str(audio_wav),
                ],
                check=True,
            )
            break
        except subprocess.CalledProcessError:
            if device == "cpu":
                raise
    matches = list(demucs_out.glob("**/vocals.wav"))
    if not matches:
        raise FileNotFoundError(f"Demucs did not produce vocals.wav under {demucs_out}")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(matches[0]),
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            "-loglevel", "error", str(vocals_wav),
        ],
        check=True,
    )
    return vocals_wav


def format_markdown_table(summary: dict[str, dict[str, Any]]) -> str:
    """Format benchmark summary as a GitHub-flavored Markdown table."""
    header = (
        "| Aligner | Median (ms) | <= 50 ms | <= 100 ms | <= 150 ms | p95 (ms) | % Fallback | Notes |\n"
        "|---|---:|---:|---:|---:|---:|---:|---|"
    )
    rows = [header]
    for name, stats in summary.items():
        if stats.get("status") != "ok":
            rows.append(f"| `{name}` | — | — | — | — | — | — | {stats.get('error', 'unavailable')} |")
            continue
        rows.append(
            f"| `{name}` | {stats['median_ms']:.1f} | {stats['pct_50ms']:.1f}% | "
            f"{stats['pct_100ms']:.1f}% | {stats['pct_150ms']:.1f}% | {stats['p95_ms']:.1f} | "
            f"{stats['fallback_pct']:.1f}% | {stats.get('notes', '')} |"
        )
    return "\n".join(rows)


def run_benchmark(
    song_ids: list[str],
    cache_dir: Path,
    aligners: list[str],
    *,
    run_demucs: bool = True,
    sofa_ckpt: Path | None = None,
) -> dict[str, Any]:
    """Run the sequential Gold Benchmark across ``song_ids`` and ``aligners``."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Step 1: Ensure audio.wav & vocals.wav exist for each song.
    media_map: dict[str, dict[str, Path]] = {}
    for sid in song_ids:
        paths = prepare_song_media(sid, cache_dir, download_video=False)
        if run_demucs:
            separate_vocals_demucs(paths["audio_wav"], paths["vocals_wav"])
        media_map[sid] = paths

    # Step 2: Load gold references (screen-color-sweep from songs-syllables or cache/gold/<id>.json).
    gold_refs: dict[str, tuple[list[dict[str, Any]], bool]] = {}
    for sid in song_ids:
        cached_gold = cache_dir / "gold" / f"{sid}.json"
        if cached_gold.is_file():
            gdata = read_json(cached_gold)
            if "onsets" in gdata:
                gold_refs[sid] = (gdata["onsets"], bool(gdata.get("is_ktv_screen", False)))
                continue
        repo_syl = ROOT / "songs-syllables" / f"{sid}.json"
        if repo_syl.is_file():
            sdata = read_json(repo_syl)
            screen_marks = extract_reference_onsets_from_syllable_json(sdata, only_screen=True)
            if screen_marks:
                gold_refs[sid] = (screen_marks, True)

    # Step 3: Load each aligner once and evaluate sequentially across all songs.
    loaded_aligners: dict[str, Any] = {}
    summary: dict[str, dict[str, Any]] = {}
    per_song_results: dict[str, dict[str, Any]] = {sid: {} for sid in song_ids}

    for aligner_key in aligners:
        t0 = time.monotonic()
        backend_name = "mms-nan" if aligner_key == "legacy-mms-nan" else aligner_key
        try:
            if backend_name not in loaded_aligners:
                if backend_name in ("sofa", "sofa-hybrid") and not SofaAligner.is_available(sofa_ckpt):
                    raise FileNotFoundError(f"No SOFA checkpoint at {SofaAligner.resolve_checkpoint(sofa_ckpt)}")
                loaded_aligners[backend_name] = create_aligner(
                    backend_name,
                    None,
                    sofa_ckpt=sofa_ckpt,
                    local_files_only=(backend_name in ("mms-nan", "sofa-hybrid")),
                )
            aligner_obj = loaded_aligners[backend_name]
        except Exception as exc:
            summary[aligner_key] = {"status": "unavailable", "error": str(exc)[:140]}
            continue

        all_signed_diffs_ms: list[float] = []
        total_ref_marks = 0
        total_lines = 0
        total_fallbacks = 0
        ktv_leads: list[float] = []

        for sid in song_ids:
            video_id, lyrics = read_song(sid)
            paths = media_map[sid]
            wav = paths["audio_wav"]
            vocals = paths["vocals_wav"] if paths["vocals_wav"].is_file() else None
            aligner_obj.samples = BaseSyllableAligner.read_samples(wav)

            if aligner_key == "legacy-mms-nan":
                pred = run_legacy_mms_nan(sid, video_id, lyrics, wav, vocals, aligner_obj)
            else:
                pred = audio_draft(
                    sid,
                    video_id,
                    lyrics,
                    wav,
                    None,
                    vocals=vocals,
                    aligner_name=backend_name,
                    aligner_instance=aligner_obj,
                )

            out_path = cache_dir / "predictions" / aligner_key / f"{sid}.json"
            write_json(out_path, pred)

            lines = pred["lines"]
            fb_count = sum(1 for l in lines if l is None or str(l.get("source", "")) in FALLBACK_SOURCES)
            total_lines += len(lines)
            total_fallbacks += fb_count

            song_entry: dict[str, Any] = {
                "lines": len(lines),
                "fallbacks": fb_count,
                "fallback_pct": compute_fallback_rate(lines),
            }
            if sid in gold_refs:
                marks, is_ktv = gold_refs[sid]
                m = compute_onset_metrics(lines, marks, compensate_constant_lead=is_ktv)
                song_entry["gold_metrics"] = m
                if is_ktv and m["count"] > 0:
                    ktv_leads.append(m["ktv_lead_ms"])
                # Accumulate lead-compensated absolute errors across all gold songs.
                lead_sec = (m["ktv_lead_ms"] / 1000.0) if is_ktv else 0.0
                for mark in marks:
                    li, si = int(mark["line"]) - 1, int(mark["syllable"]) - 1
                    if 0 <= li < len(lines) and lines[li] is not None and 0 <= si < len(lines[li]["syllables"]):
                        diff_ms = abs((float(lines[li]["syllables"][si]["start"]) - float(mark["time"])) - lead_sec) * 1000.0
                        all_signed_diffs_ms.append(diff_ms)
                total_ref_marks += len(marks)
            per_song_results[sid][aligner_key] = song_entry

        elapsed = time.monotonic() - t0
        fallback_pct = round(total_fallbacks / max(1, total_lines) * 100.0, 1)
        if all_signed_diffs_ms and total_ref_marks > 0:
            arr = np.asarray(all_signed_diffs_ms, dtype=np.float64)
            lead_note = f"ktv_lead={median(ktv_leads):+.0f}ms, " if ktv_leads else ""
            summary[aligner_key] = {
                "status": "ok",
                "median_ms": round(float(np.median(arr)), 1),
                "pct_50ms": round(float(np.sum(arr <= 50.0)) / total_ref_marks * 100.0, 1),
                "pct_100ms": round(float(np.sum(arr <= 100.0)) / total_ref_marks * 100.0, 1),
                "pct_150ms": round(float(np.sum(arr <= 150.0)) / total_ref_marks * 100.0, 1),
                "p95_ms": round(float(np.percentile(arr, 95)), 1),
                "fallback_pct": fallback_pct,
                "notes": f"{lead_note}{len(song_ids)} songs, {total_ref_marks} gold onsets, {elapsed:.1f}s",
            }
        else:
            summary[aligner_key] = {
                "status": "ok",
                "median_ms": 0.0,
                "pct_50ms": 0.0,
                "pct_100ms": 0.0,
                "pct_150ms": 0.0,
                "p95_ms": 0.0,
                "fallback_pct": fallback_pct,
                "notes": f"{len(song_ids)} songs (no gold marks), {elapsed:.1f}s",
            }

    report = {
        "songs": song_ids,
        "aligners": aligners,
        "summary": summary,
        "per_song": per_song_results,
        "markdown_table": format_markdown_table(summary),
    }
    write_json(cache_dir / "benchmark_results.json", report)
    (cache_dir / "benchmark_table.md").write_text(report["markdown_table"] + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--songs", nargs="*", default=None, help="Explicit song IDs (default: diverse 12-song suite)")
    parser.add_argument("--count", type=int, default=12, help="Number of songs when --songs is omitted")
    parser.add_argument(
        "--aligners",
        nargs="+",
        default=["legacy-mms-nan", "mms-nan", "mms-fa", "omniasr"],
        help="Aligners to evaluate sequentially",
    )
    parser.add_argument("--prepare-only", action="store_true", help="CPU-only: download audio.wav without GPU Demucs/aligners")
    parser.add_argument("--no-demucs", action="store_true", help="Skip Demucs vocal separation (use existing vocals.wav or mix)")
    parser.add_argument("--sofa-ckpt", type=Path, default=None)
    args = parser.parse_args()

    song_ids = args.songs if args.songs else select_catalog_benchmark_songs(args.count)
    if args.prepare_only:
        for sid in song_ids:
            paths = prepare_song_media(sid, args.cache_dir, download_video=False)
            print(f"[prepare] {sid}: {paths['audio_wav']}")
        return 0

    report = run_benchmark(
        song_ids,
        args.cache_dir,
        args.aligners,
        run_demucs=not args.no_demucs,
        sofa_ckpt=args.sofa_ckpt,
    )
    print("\n" + report["markdown_table"] + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
