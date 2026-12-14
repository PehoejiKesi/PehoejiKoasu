#!/usr/bin/env python3
"""End-to-end curation and training pipeline for the Stage 2 Taigi POJ SOFA aligner.

Stages:
1. ``download``: CPU-only audio download (16 kHz mono PCM ``audio.wav``) for curated
   non-benchmark songs into ``/Volumes/AI4TB/orca/cache/koasu-sofa-train``.
2. ``demucs``: Sequential GPU Demucs vocal separation (``vocals.wav``) inside ``gpu-run``.
3. ``build-dataset``: Sequential GPU stanza slicing, ``poj_g2p`` phoneme + ``AP``/``SP``
   breath-pause construction, high-confidence (``conf >= 0.65``) phonetic-snapped
   ``mms-nan`` & optional lead-compensated KTV sweep supervision, and 10 ms mel+F0 caching.
4. ``train``: Pitch-aware ``SofaPojModel`` training with ``ForwardSum`` + Boundary BCE +
   1D TV smoothness + SpecAugment & accompaniment-bleed augmentation, saving the best
   checkpoint to ``/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt``.

Always run GPU stages sequentially via:
    ~/.local/bin/gpu-run env PYTORCH_ENABLE_MPS_FALLBACK=1 \\
      uv run --offline --with numpy --with scipy --with torch --with torchaudio \\
      --with transformers --with demucs python3 scripts/train_sofa_poj.py --stage ...
"""

from __future__ import annotations

import argparse
import json
import math
import random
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

from align_word_timecodes import (
    extract_vocal_features,
    frication_energy,
    nasal_murmur_energy,
    snap_poj_phonetic_boundaries,
    vocal_release,
)
from benchmark_aligners import (
    DEFAULT_CACHE_DIR as BENCHMARK_CACHE_DIR,
    prepare_song_media,
    separate_vocals_demucs,
)
from mms_nan_alignment import BaseSyllableAligner, DEFAULT_SOFA_CKPT, MmsNanAligner
from poj_g2p import analyze_syllable
from sofa_poj_model import (
    HOP_LENGTH,
    HOP_SEC,
    PHONE_TO_ID,
    SAMPLE_RATE,
    SofaModelConfig,
    extract_pitch_aware_features,
    decode_joint_viterbi,
)
from syllable_timecodes import (
    duration_priors,
    fit_mms_durations,
    group_lines_into_stanzas,
    lyric_line,
    read_json,
    read_song,
    tokens,
    write_json,
)

DEFAULT_TRAIN_CACHE = Path("/Volumes/AI4TB/orca/cache/koasu-sofa-train")


def load_benchmark_exclusion_ids(bench_dir: Path = BENCHMARK_CACHE_DIR) -> set[str]:
    """Return every Gold Benchmark song ID present under ``bench_dir``."""
    excluded: set[str] = set()
    if bench_dir.is_dir():
        for p in bench_dir.iterdir():
            if p.is_dir() and p.name.startswith("yt-"):
                excluded.add(p.name)
        res_file = bench_dir / "benchmark_results.json"
        if res_file.is_file():
            data = read_json(res_file)
            for sid in data.get("songs", []):
                excluded.add(str(sid))
    return excluded


def verify_no_benchmark_leakage(song_ids: list[str], bench_dir: Path = BENCHMARK_CACHE_DIR) -> None:
    bench_ids = load_benchmark_exclusion_ids(bench_dir)
    overlap = set(song_ids) & bench_ids
    if overlap:
        raise ValueError(f"DATA LEAKAGE DETECTED: benchmark songs in training manifest: {sorted(overlap)}")


def _detect_internal_breath_pause(
    energy: np.ndarray,
    hop: float,
    prev_end_sec: float,
    next_start_sec: float,
    min_pause_sec: float = 0.28,
) -> tuple[float, float] | None:
    """Return ``(pause_start, pause_end)`` if a >=280 ms vocal silence exists between syllables."""
    if next_start_sec - prev_end_sec < min_pause_sec:
        return None
    f0 = max(0, int(round(prev_end_sec / hop)))
    f1 = min(len(energy), int(round(next_start_sec / hop)))
    if f1 - f0 < int(round(min_pause_sec / hop)):
        return None
    seg = energy[f0:f1]
    quiet = seg < 0.055
    if float(np.mean(quiet)) >= 0.70:
        return (prev_end_sec, next_start_sec)
    return None


def _build_stanza_targets(
    stanza_syllables: list[tuple[str, int]],
    syl_spans: list[tuple[float, float]],
    syl_confs: list[float],
    stanza_start: float,
    stanza_end: float,
    vocal_energy: np.ndarray,
    vocal_hop: float,
    n_frames: int,
    *,
    min_conf: float = 0.65,
) -> tuple[list[int], np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """Build phoneme ID sequence, edge supervision targets/mask, and frame targets.

    Inserts ``SP`` at stanza edges and ``AP``/``SP`` where ``>= 280 ms`` internal
    vocal silences exist between consecutive syllables.
    """
    phone_ids: list[int] = [PHONE_TO_ID["SP"]]
    frame_targets = np.full(n_frames, -100, dtype=np.int64)
    edge_targets = np.zeros(n_frames, dtype=np.float32)
    edge_mask = np.zeros(n_frames, dtype=np.float32)
    syl_meta: list[dict[str, Any]] = []

    def mark_edge(frame_idx: int, conf_weight: float = 1.0) -> None:
        for delta, val in ((-1, 0.5), (0, 1.0), (1, 0.5)):
            idx = frame_idx + delta
            if 0 <= idx < n_frames:
                edge_targets[idx] = max(edge_targets[idx], val)
                edge_mask[idx] = max(edge_mask[idx], conf_weight)

    # Leading SP span
    first_rel = max(0.0, syl_spans[0][0] - stanza_start)
    first_f = min(n_frames - 1, max(1, int(round(first_rel / HOP_SEC))))
    if syl_confs[0] >= min_conf and first_f > 0:
        frame_targets[:first_f] = PHONE_TO_ID["SP"]
        edge_mask[: min(n_frames, first_f + 2)] = 1.0
        mark_edge(first_f, 1.0)

    for i, ((syl_text, _word), (s_abs, e_abs), conf) in enumerate(
        zip(stanza_syllables, syl_spans, syl_confs)
    ):
        # Optional internal breath/silence pause between syllables
        if i > 0:
            prev_e = syl_spans[i - 1][1]
            pause = _detect_internal_breath_pause(vocal_energy, vocal_hop, prev_e, s_abs)
            if pause is not None:
                p_dur = pause[1] - pause[0]
                tok = "SP" if p_dur >= 0.45 else "AP"
                tok_id = PHONE_TO_ID[tok]
                phone_ids.append(tok_id)
                pf0 = max(0, min(n_frames - 1, int(round((pause[0] - stanza_start) / HOP_SEC))))
                pf1 = max(pf0 + 1, min(n_frames, int(round((pause[1] - stanza_start) / HOP_SEC))))
                if conf >= min_conf and syl_confs[i - 1] >= min_conf:
                    frame_targets[pf0:pf1] = tok_id
                    edge_mask[pf0:pf1] = 1.0
                    mark_edge(pf0, 1.0)
                    mark_edge(pf1, 1.0)

        analysis = analyze_syllable(syl_text)
        syl_phones = [PHONE_TO_ID.get(p, PHONE_TO_ID["a"]) for p in analysis.phones]
        p_start_idx = len(phone_ids)
        phone_ids.extend(syl_phones)
        p_end_idx = len(phone_ids)

        s_rel = max(0.0, s_abs - stanza_start)
        e_rel = max(s_rel + 0.02, e_abs - stanza_start)
        f0 = max(0, min(n_frames - 1, int(round(s_rel / HOP_SEC))))
        f1 = max(f0 + 1, min(n_frames, int(round(e_rel / HOP_SEC))))

        syl_meta.append({
            "text": syl_text,
            "p_start": p_start_idx,
            "p_end": p_end_idx,
            "start_rel": round(s_rel, 4),
            "end_rel": round(e_rel, 4),
            "conf": round(float(conf), 4),
        })

        if conf >= min_conf and f1 > f0:
            edge_mask[f0:f1] = 1.0
            mark_edge(f0, 1.0)
            mark_edge(f1, 1.0)
            # Distribute phoneme frame targets inside the syllable using phonetic durations:
            # consonant initial ~22% (capped at 70 ms), vowel nucleus gets the bulk, coda ~18% (capped at 60 ms).
            n_p = len(syl_phones)
            span_f = f1 - f0
            if n_p == 1 or span_f <= n_p:
                edges = np.linspace(f0, f1, n_p + 1).round().astype(int)
            else:
                weights = []
                for pi, p_str in enumerate(analysis.phones):
                    if pi == 0 and analysis.initial_phone and p_str == analysis.initial_phone:
                        weights.append(0.22 if analysis.initial_phone != "q" else 0.08)
                    elif p_str.endswith("_c"):
                        weights.append(0.18)
                    else:
                        weights.append(1.0)
                w_arr = np.asarray(weights, dtype=np.float64)
                w_arr /= w_arr.sum()
                # Cap initial/coda to realistic ms durations
                dur_f = np.maximum(1, np.round(w_arr * span_f).astype(int))
                if analysis.initial_phone and dur_f[0] > 7 and n_p > 1:
                    excess = dur_f[0] - 7
                    dur_f[0] = 7
                    dur_f[1] += excess
                if analysis.phones[-1].endswith("_c") and dur_f[-1] > 6 and n_p > 1:
                    excess = dur_f[-1] - 6
                    dur_f[-1] = 6
                    dur_f[-2] += excess
                # Adjust sum to exact span_f
                diff = span_f - int(dur_f.sum())
                nuc_idx = 1 if (n_p > 1 and analysis.initial_phone) else 0
                dur_f[nuc_idx] = max(1, dur_f[nuc_idx] + diff)
                edges = np.concatenate([[f0], f0 + np.cumsum(dur_f)])
                edges[-1] = f1

            for pi, pid in enumerate(syl_phones):
                a_f = int(edges[pi])
                b_f = max(a_f + 1, int(edges[pi + 1]))
                frame_targets[a_f : min(n_frames, b_f)] = pid

    # Trailing SP
    phone_ids.append(PHONE_TO_ID["SP"])
    last_rel = max(0.0, syl_spans[-1][1] - stanza_start)
    last_f = min(n_frames - 1, int(round(last_rel / HOP_SEC)))
    if syl_confs[-1] >= min_conf and last_f < n_frames:
        frame_targets[last_f:] = PHONE_TO_ID["SP"]
        edge_mask[last_f:] = 1.0
        mark_edge(last_f, 1.0)

    return phone_ids, edge_targets, edge_mask, frame_targets, syl_meta


def stage_download(cache_dir: Path, manifest: dict[str, Any], max_songs: int | None = None) -> None:
    songs = manifest["songs"][:max_songs] if max_songs else manifest["songs"]
    verify_no_benchmark_leakage([s["song_id"] for s in songs])
    ok = 0
    failed = []
    for idx, entry in enumerate(songs, 1):
        sid = entry["song_id"]
        try:
            paths = prepare_song_media(sid, cache_dir, download_video=False)
            ok += 1
            if idx % 10 == 0 or idx == len(songs):
                print(f"[download] {idx}/{len(songs)} ok={ok} ({sid}: {paths['audio_wav'].stat().st_size // 1024} KB)")
        except Exception as exc:
            failed.append((sid, str(exc)[:100]))
            print(f"[download] WARN {sid} failed: {exc}")
    print(f"[download] Done: {ok}/{len(songs)} succeeded, {len(failed)} failed")


def stage_demucs(cache_dir: Path, manifest: dict[str, Any], max_songs: int | None = None) -> None:
    songs = manifest["songs"][:max_songs] if max_songs else manifest["songs"]
    verify_no_benchmark_leakage([s["song_id"] for s in songs])
    ok = 0
    for idx, entry in enumerate(songs, 1):
        sid = entry["song_id"]
        audio_wav = cache_dir / sid / "audio.wav"
        vocals_wav = cache_dir / sid / "vocals.wav"
        if not audio_wav.is_file():
            continue
        try:
            t0 = time.monotonic()
            separate_vocals_demucs(audio_wav, vocals_wav)
            # Clean up intermediate demucs subfolder to save disk space once vocals.wav is created
            demucs_dir = cache_dir / sid / "demucs"
            if demucs_dir.is_dir() and vocals_wav.is_file() and vocals_wav.stat().st_size > 10_000:
                import shutil
                shutil.rmtree(demucs_dir, ignore_errors=True)
            ok += 1
            print(f"[demucs] {idx}/{len(songs)} {sid} done in {time.monotonic() - t0:.1f}s")
        except Exception as exc:
            print(f"[demucs] WARN {sid} failed: {exc}")
    print(f"[demucs] Completed {ok}/{len(songs)} vocal stems")


def stage_build_dataset(
    cache_dir: Path,
    manifest: dict[str, Any],
    *,
    min_conf: float = 0.65,
    max_songs: int | None = None,
) -> None:
    songs = manifest["songs"][:max_songs] if max_songs else manifest["songs"]
    verify_no_benchmark_leakage([s["song_id"] for s in songs])

    stanza_dir = cache_dir / "stanzas"
    stanza_dir.mkdir(parents=True, exist_ok=True)

    aligner = MmsNanAligner(None, local_files_only=True)
    records: list[dict[str, Any]] = []
    total_stanzas = 0
    total_high_conf_syls = 0
    total_syls = 0

    for idx, entry in enumerate(songs, 1):
        sid = entry["song_id"]
        split = entry["split"]
        audio_wav = cache_dir / sid / "audio.wav"
        vocals_wav = cache_dir / sid / "vocals.wav"
        if not vocals_wav.is_file() or not audio_wav.is_file():
            continue

        try:
            _, lyrics = read_song(sid)
            vocal_samples = BaseSyllableAligner.read_samples(vocals_wav)
            mix_samples = BaseSyllableAligner.read_samples(audio_wav)
            vocal_features = extract_vocal_features(vocals_wav)
            v_energy, v_onset, v_hop, v_dur = vocal_features
            v_high = frication_energy(vocal_samples, SAMPLE_RATE, v_hop)
            v_murmur = nasal_murmur_energy(vocal_samples, SAMPLE_RATE, v_hop)
        except Exception as exc:
            print(f"[build] WARN {sid} load failed: {exc}")
            continue

        # Check optional cached KTV sweep supervision for this song (compensated for visual lead)
        ktv_path = cache_dir / sid / "ktv_screen.json"
        ktv_lines = read_json(ktv_path).get("lines", []) if ktv_path.is_file() else []

        stanzas = group_lines_into_stanzas(
            lyrics,
            [None] * len(lyrics),
            v_dur,
            vocal_features=vocal_features,
            min_stanza_sec=5.0,
            max_stanza_sec=24.0,
            quiet_gap_sec=1.2,
        )

        song_kept = 0
        for s_idx, (group, s_start, s_end) in enumerate(stanzas):
            if not (4.0 <= s_end - s_start <= 25.0):
                continue

            stanza_syls: list[tuple[str, int]] = []
            line_slices: list[tuple[int, int, int, list[tuple[str, int]]]] = []
            word_offset = 0
            for l_idx in group:
                ltoks = list(tokens(lyrics[l_idx][1]))
                if not ltoks:
                    continue
                lo = len(stanza_syls)
                for syl, w in ltoks:
                    stanza_syls.append((syl, w + word_offset))
                line_slices.append((l_idx, lo, len(stanza_syls), ltoks))
                word_offset += ltoks[-1][1] + 1

            if len(stanza_syls) < 4:
                continue

            # Run stanza-level MMS-nan on separated vocals
            try:
                aligned = aligner.align_with_confidence(
                    stanza_syls, s_start, s_end, samples=vocal_samples
                )
            except (RuntimeError, ValueError):
                aligned = None
            if aligned is None:
                continue
            anchors, confs = aligned
            if len(anchors) != len(stanza_syls):
                continue

            # Require strong overall alignment quality on the stanza
            high_ratio = sum(1 for c in confs if c >= min_conf) / len(confs)
            mean_conf = float(np.mean(confs))
            if mean_conf < 0.55 or high_ratio < 0.50:
                continue

            # Refine each line with fit_mms_durations + POJ phonetic snapping + vocal_release
            refined_spans: list[tuple[float, float]] = []
            refined_confs: list[float] = []
            ok_stanza = True
            prev_end = s_start
            for pos, (l_idx, lo, hi, ltoks) in enumerate(line_slices):
                l_anchors = anchors[lo:hi]
                l_confs = list(confs[lo:hi])
                next_start = anchors[line_slices[pos + 1][1]][0] if pos + 1 < len(line_slices) else s_end
                floor = max(prev_end, s_start)
                ceiling = min(s_end, max(l_anchors[-1][1] + 0.35, next_start))
                if ceiling <= floor + 0.08:
                    ok_stanza = False
                    break
                priors = duration_priors(ltoks)
                spans = fit_mms_durations(
                    l_anchors, priors, floor, ceiling, v_energy, v_onset, v_hop, confidences=l_confs
                )
                if not spans or len(spans) != len(ltoks):
                    ok_stanza = False
                    break

                # Phonetic boundary snapping & vocal release trimming on vocals.wav
                l_obj = lyric_line(lyrics[l_idx][1], spans, "audio-mms-nan-vocals")
                snap_poj_phonetic_boundaries(
                    l_obj, v_energy, v_high, v_murmur, v_hop, samples=vocal_samples, rate=SAMPLE_RATE
                )
                for u in l_obj["syllables"]:
                    u["end"] = round(vocal_release(u["start"], u["end"], v_energy, v_hop), 3)

                # If KTV sweep exists for this line, compensate visual lead against snapped vocal onset
                if l_idx < len(ktv_lines) and ktv_lines[l_idx] is not None:
                    ksyls = ktv_lines[l_idx].get("syllables", [])
                    if len(ksyls) == len(l_obj["syllables"]):
                        diffs = [u["start"] - float(k["start"]) for u, k in zip(l_obj["syllables"], ksyls)]
                        lead = float(median(diffs))
                        if -0.10 <= lead <= 0.45:
                            for u, k in zip(l_obj["syllables"], ksyls):
                                ks = max(prev_end, float(k["start"]) + lead)
                                ke = max(ks + 0.04, float(k["end"]) + lead)
                                if ke <= s_end:
                                    u["start"] = round(ks, 3)
                                    u["end"] = round(ke, 3)
                            l_confs = [max(c, 0.90) for c in l_confs]

                for u, c in zip(l_obj["syllables"], l_confs):
                    a, b = float(u["start"]), float(u["end"])
                    if a < prev_end:
                        a = prev_end
                    if b <= a + 0.02:
                        b = a + 0.04
                    refined_spans.append((a, b))
                    refined_confs.append(c)
                    prev_end = b

            if not ok_stanza or len(refined_spans) != len(stanza_syls):
                continue

            # Extract clip and features (clean vocals + mild accompaniment bleed variant)
            i0 = max(0, int(round(s_start * SAMPLE_RATE)))
            i1 = min(len(vocal_samples), int(round(s_end * SAMPLE_RATE)))
            if i1 - i0 < SAMPLE_RATE * 2:
                continue
            v_clip = vocal_samples[i0:i1]
            m_clip = mix_samples[i0 : min(len(mix_samples), i1)]
            if len(m_clip) < len(v_clip):
                m_clip = np.pad(m_clip, (0, len(v_clip) - len(m_clip)))
            # Accompaniment-bleed version: vocals + 22% accompaniment residual
            bleed_clip = np.clip(v_clip + 0.22 * (m_clip - v_clip), -1.0, 1.0).astype(np.float32)

            feats_vocal = extract_pitch_aware_features(v_clip, SAMPLE_RATE).astype(np.float16)
            feats_bleed = extract_pitch_aware_features(bleed_clip, SAMPLE_RATE).astype(np.float16)
            n_frames = feats_vocal.shape[1]

            phone_ids, edge_targets, edge_mask, frame_targets, syl_meta = _build_stanza_targets(
                stanza_syls,
                refined_spans,
                refined_confs,
                s_start,
                s_end,
                v_energy,
                v_hop,
                n_frames,
                min_conf=min_conf,
            )
            if len(phone_ids) >= n_frames:
                continue

            npz_name = f"{sid}_s{s_idx:02d}.npz"
            npz_path = stanza_dir / npz_name
            np.savez_compressed(
                npz_path,
                feats_vocal=feats_vocal,
                feats_bleed=feats_bleed,
                phone_ids=np.asarray(phone_ids, dtype=np.int16),
                edge_targets=edge_targets.astype(np.float16),
                edge_mask=edge_mask.astype(np.float16),
                frame_targets=frame_targets.astype(np.int16),
            )
            records.append({
                "id": f"{sid}_s{s_idx:02d}",
                "song_id": sid,
                "split": split,
                "npz": npz_name,
                "n_frames": int(n_frames),
                "n_phones": int(len(phone_ids)),
                "n_syllables": int(len(stanza_syls)),
                "mean_conf": round(mean_conf, 4),
                "high_conf_ratio": round(high_ratio, 4),
                "syllables": syl_meta,
            })
            song_kept += 1
            total_stanzas += 1
            total_syls += len(stanza_syls)
            total_high_conf_syls += sum(1 for c in refined_confs if c >= min_conf)

        if idx % 5 == 0 or idx == len(songs):
            print(f"[build] {idx}/{len(songs)} {sid}: +{song_kept} stanzas (total={total_stanzas})")

    train_recs = [r for r in records if r["split"] == "train"]
    val_recs = [r for r in records if r["split"] == "val"]
    dataset_meta = {
        "train_stanzas": len(train_recs),
        "val_stanzas": len(val_recs),
        "train_songs": len({r["song_id"] for r in train_recs}),
        "val_songs": len({r["song_id"] for r in val_recs}),
        "total_syllables": total_syls,
        "high_conf_syllables": total_high_conf_syls,
        "min_conf": min_conf,
        "records": records,
    }
    write_json(stanza_dir / "dataset.json", dataset_meta)
    print(
        f"[build] Saved {len(train_recs)} train ({dataset_meta['train_songs']} songs) + "
        f"{len(val_recs)} val ({dataset_meta['val_songs']} songs) stanzas, "
        f"{total_high_conf_syls}/{total_syls} high-conf syllables -> {stanza_dir / 'dataset.json'}"
    )


def _apply_spec_augment(feats: np.ndarray, rng: random.Random) -> np.ndarray:
    """Apply SpecAugment (freq & time masks on mel bins) + mild gain/pitch jitter."""
    out = feats.copy()
    n_mels = 80
    t_len = out.shape[1]

    # Frequency masking (up to 2 masks of width <= 10 bins)
    for _ in range(rng.randint(1, 2)):
        f_w = rng.randint(2, 10)
        f0 = rng.randint(0, n_mels - f_w)
        out[f0 : f0 + f_w, :] = 0.0

    # Time masking (up to 2 masks of width <= 20 frames = 200 ms)
    if t_len > 60:
        for _ in range(rng.randint(1, 2)):
            t_w = rng.randint(4, min(20, t_len // 10))
            t0 = rng.randint(0, t_len - t_w)
            out[:n_mels, t0 : t0 + t_w] = 0.0

    # Mild loudness & pitch jitter
    out[83, :] = np.clip(out[83, :] * rng.uniform(0.85, 1.15), 0.0, 1.5)
    if rng.random() < 0.5:
        voiced = out[81, :] >= 0.42
        out[80, voiced] = np.clip(out[80, voiced] + rng.uniform(-0.08, 0.08), -2.0, 2.0)
    return out


def stage_train(
    cache_dir: Path,
    ckpt_out: Path,
    *,
    epochs: int = 25,
    batch_size: int = 4,
    grad_accum: int = 4,
    lr: float = 4e-4,
    seed: int = 42,
) -> None:
    import torch
    import torch.nn.functional as F
    from sofa_poj_model import (
        SofaPojModel,
        boundary_bce_loss,
        forward_sum_loss,
        save_sofa_checkpoint,
        tv_smoothness_loss,
    )

    if batch_size > 8:
        raise ValueError("Keep batch_size <= 8 for shared 128 GB MPS memory discipline")

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    stanza_dir = cache_dir / "stanzas"
    dataset_meta = read_json(stanza_dir / "dataset.json")
    records = dataset_meta["records"]
    verify_no_benchmark_leakage(list({r["song_id"] for r in records}))

    train_recs = [r for r in records if r["split"] == "train"]
    val_recs = [r for r in records if r["split"] == "val"]
    if not train_recs or not val_recs:
        raise RuntimeError(f"Need both train ({len(train_recs)}) and val ({len(val_recs)}) stanzas")

    # Preload compressed arrays into RAM (compact float16: ~500 stanzas ~= 350 MB)
    def load_split(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        loaded = []
        for r in recs:
            d = np.load(stanza_dir / r["npz"])
            loaded.append({
                "meta": r,
                "feats_vocal": d["feats_vocal"],
                "feats_bleed": d["feats_bleed"],
                "phone_ids": d["phone_ids"].astype(np.int64),
                "edge_targets": d["edge_targets"].astype(np.float32),
                "edge_mask": d["edge_mask"].astype(np.float32),
                "frame_targets": d["frame_targets"].astype(np.int64),
            })
        return loaded

    print(f"[train] Loading {len(train_recs)} train + {len(val_recs)} val stanzas into memory...")
    train_data = load_split(train_recs)
    val_data = load_split(val_recs)

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    cfg = SofaModelConfig(
        base_channels=192,
        mid_channels=288,
        bottleneck_channels=384,
        conformer_layers=4,
        conformer_heads=6,
        conformer_ffn_dim=768,
        gru_hidden=160,
        dropout=0.15,
    )
    model = SofaPojModel(cfg).to(device)
    print(f"[train] SofaPojModel ({model.count_parameters() / 1e6:.2f}M params) on {device}")

    # Downweight SP slightly in frame CE so silence never dominates phoneme posteriors
    ce_class_weights = torch.ones(cfg.vocab_size, dtype=torch.float32, device=device)
    ce_class_weights[PHONE_TO_ID["SP"]] = 0.55
    ce_class_weights[PHONE_TO_ID["AP"]] = 0.80

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    total_opt_steps = max(1, epochs * math.ceil(len(train_data) / (batch_size * grad_accum)))
    warmup_steps = max(10, int(0.08 * total_opt_steps))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return float(step + 1) / float(warmup_steps)
        progress = (step - warmup_steps) / max(1, total_opt_steps - warmup_steps)
        return 0.05 + 0.95 * 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)

    def collate_batch(items: list[dict[str, Any]], augment: bool, rng: random.Random) -> dict[str, torch.Tensor]:
        max_t = max(item["feats_vocal"].shape[1] for item in items)
        max_m = max(len(item["phone_ids"]) for item in items)
        bsz = len(items)

        feats_arr = np.zeros((bsz, cfg.input_dim, max_t), dtype=np.float32)
        phones_arr = np.zeros((bsz, max_m), dtype=np.int64)
        edge_t_arr = np.zeros((bsz, max_t), dtype=np.float32)
        edge_m_arr = np.zeros((bsz, max_t), dtype=np.float32)
        frame_t_arr = np.full((bsz, max_t), -100, dtype=np.int64)
        t_lens = np.zeros(bsz, dtype=np.int64)
        m_lens = np.zeros(bsz, dtype=np.int64)

        for i, item in enumerate(items):
            fv = item["feats_vocal"].astype(np.float32)
            if augment and rng.random() < 0.55:
                fb = item["feats_bleed"].astype(np.float32)
                alpha = rng.uniform(0.25, 1.0)
                f = (1.0 - alpha) * fv + alpha * fb
            else:
                f = fv
            if augment:
                f = _apply_spec_augment(f, rng)
            t = f.shape[1]
            m = len(item["phone_ids"])
            feats_arr[i, :, :t] = f
            phones_arr[i, :m] = item["phone_ids"]
            edge_t_arr[i, :t] = item["edge_targets"]
            edge_m_arr[i, :t] = item["edge_mask"]
            frame_t_arr[i, :t] = item["frame_targets"]
            t_lens[i] = t
            m_lens[i] = m

        return {
            "feats": torch.from_numpy(feats_arr),
            "phones": torch.from_numpy(phones_arr),
            "edge_targets": torch.from_numpy(edge_t_arr),
            "edge_mask": torch.from_numpy(edge_m_arr),
            "frame_targets": torch.from_numpy(frame_t_arr),
            "t_lens": torch.from_numpy(t_lens),
            "m_lens": torch.from_numpy(m_lens),
        }

    def evaluate_val() -> dict[str, float]:
        model.eval()
        val_fs_losses: list[float] = []
        val_edge_losses: list[float] = []
        onset_errs_ms: list[float] = []
        rng_val = random.Random(0)

        with torch.inference_mode():
            for i in range(0, len(val_data), batch_size):
                chunk = val_data[i : i + batch_size]
                batch = collate_batch(chunk, augment=False, rng=rng_val)
                feats = batch["feats"].to(device)
                t_lens = batch["t_lens"].to(device)
                ph_logits, edge_logits = model(feats, t_lens)

                loss_fs = forward_sum_loss(
                    ph_logits,
                    batch["phones"],
                    batch["t_lens"],
                    batch["m_lens"],
                    ph_edge_logits=edge_logits,
                    edge_weight=0.20,
                )
                loss_edge = boundary_bce_loss(
                    edge_logits,
                    batch["edge_targets"].to(device),
                    batch["edge_mask"].to(device),
                    pos_weight=8.0,
                )
                val_fs_losses.append(float(loss_fs.item()))
                val_edge_losses.append(float(loss_edge.item()))

                lp_cpu = F.log_softmax(ph_logits.float().cpu(), dim=-1).numpy()
                ep_cpu = torch.sigmoid(edge_logits.float().cpu()).numpy()
                for bi, item in enumerate(chunk):
                    tl = int(batch["t_lens"][bi].item())
                    pids = item["phone_ids"].tolist()
                    spans = decode_joint_viterbi(
                        lp_cpu[bi, :tl, :], ep_cpu[bi, :tl], pids, hop_sec=HOP_SEC, edge_weight=cfg.edge_weight_decode
                    )
                    if spans is None:
                        continue
                    for sm in item["meta"]["syllables"]:
                        if sm["conf"] >= 0.70:
                            pred_s = spans[sm["p_start"]][0]
                            onset_errs_ms.append(abs(pred_s - sm["start_rel"]) * 1000.0)

        arr = np.asarray(onset_errs_ms, dtype=np.float64) if onset_errs_ms else np.asarray([999.0])
        return {
            "val_fs": float(np.mean(val_fs_losses)) if val_fs_losses else 99.0,
            "val_edge": float(np.mean(val_edge_losses)) if val_edge_losses else 99.0,
            "val_median_ms": float(np.median(arr)),
            "val_pct_100ms": float(np.mean(arr <= 100.0) * 100.0),
            "val_pct_150ms": float(np.mean(arr <= 150.0) * 100.0),
            "val_p95_ms": float(np.percentile(arr, 95)),
        }

    best_score = float("inf")
    rng = random.Random(seed)
    history: list[dict[str, Any]] = []

    for epoch in range(1, epochs + 1):
        t0 = time.monotonic()
        model.train()
        rng.shuffle(train_data)
        optimizer.zero_grad(set_to_none=True)

        # Warm up phoneme & edge heads with frame CE first (epochs 1-3) to prevent
        # blank-free ForwardSum SP-collapse, then ramp ForwardSum to refine acoustic boundaries.
        if epoch <= 3:
            fs_weight = 0.0
        elif epoch <= 6:
            fs_weight = 0.35 * ((epoch - 3) / 3.0)
        else:
            fs_weight = 0.35
        ce_weight = 2.0 if epoch <= 6 else 1.5

        tr_fs, tr_edge, tr_tv, tr_ce = [], [], [], []
        n_batches = math.ceil(len(train_data) / batch_size)

        for step_idx in range(n_batches):
            chunk = train_data[step_idx * batch_size : (step_idx + 1) * batch_size]
            batch = collate_batch(chunk, augment=True, rng=rng)
            feats = batch["feats"].to(device)
            t_lens = batch["t_lens"].to(device)

            ph_logits, edge_logits = model(feats, t_lens)
            if fs_weight > 0.0:
                loss_fs = forward_sum_loss(
                    ph_logits,
                    batch["phones"],
                    batch["t_lens"],
                    batch["m_lens"],
                    ph_edge_logits=edge_logits,
                    edge_weight=0.20,
                )
            else:
                loss_fs = ph_logits.sum() * 0.0
            loss_edge = boundary_bce_loss(
                edge_logits,
                batch["edge_targets"].to(device),
                batch["edge_mask"].to(device),
                pos_weight=8.0,
            )
            loss_tv = tv_smoothness_loss(
                ph_logits,
                t_lens,
                edge_targets=batch["edge_targets"].to(device),
            )
            frame_targets = batch["frame_targets"].to(device)
            if bool((frame_targets != -100).any()):
                loss_ce = F.cross_entropy(
                    ph_logits.reshape(-1, cfg.vocab_size),
                    frame_targets.reshape(-1),
                    weight=ce_class_weights,
                    ignore_index=-100,
                    label_smoothing=0.05,
                )
            else:
                loss_ce = ph_logits.sum() * 0.0

            loss = (
                fs_weight * loss_fs
                + 1.5 * loss_edge
                + 0.05 * loss_tv
                + ce_weight * loss_ce
            ) / float(grad_accum)
            loss.backward()

            tr_fs.append(float(loss_fs.item()))
            tr_edge.append(float(loss_edge.item()))
            tr_tv.append(float(loss_tv.item()))
            tr_ce.append(float(loss_ce.item()))

            if (step_idx + 1) % grad_accum == 0 or (step_idx + 1) == n_batches:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)

        val_metrics = evaluate_val()
        elapsed = time.monotonic() - t0
        cur_lr = scheduler.get_last_lr()[0]
        # Select checkpoint by validation onset median error (ms) with <=150ms tiebreaker
        score = val_metrics["val_median_ms"] - 0.5 * val_metrics["val_pct_150ms"]
        is_best = score < best_score
        if is_best:
            best_score = score
            save_sofa_checkpoint(
                ckpt_out,
                model,
                extra={
                    "epoch": epoch,
                    "val_metrics": val_metrics,
                    "train_stanzas": len(train_data),
                    "val_stanzas": len(val_data),
                    "train_songs": dataset_meta["train_songs"],
                    "val_songs": dataset_meta["val_songs"],
                },
            )
        row = {
            "epoch": epoch,
            "lr": round(cur_lr, 6),
            "train_fs": round(float(np.mean(tr_fs)), 4),
            "train_edge": round(float(np.mean(tr_edge)), 4),
            "train_tv": round(float(np.mean(tr_tv)), 4),
            "train_ce": round(float(np.mean(tr_ce)), 4),
            **{k: round(v, 3) for k, v in val_metrics.items()},
            "best": is_best,
            "sec": round(elapsed, 1),
        }
        history.append(row)
        star = " *BEST*" if is_best else ""
        print(
            f"[ep {epoch:02d}/{epochs}] lr={cur_lr:.2e} "
            f"tr_fs={row['train_fs']:.3f} tr_edge={row['train_edge']:.3f} tr_ce={row['train_ce']:.3f} | "
            f"val_fs={val_metrics['val_fs']:.3f} val_med={val_metrics['val_median_ms']:.1f}ms "
            f"<=100ms={val_metrics['val_pct_100ms']:.1f}% <=150ms={val_metrics['val_pct_150ms']:.1f}% "
            f"p95={val_metrics['val_p95_ms']:.1f}ms ({elapsed:.1f}s){star}"
        )

    write_json(cache_dir / "training_history.json", {"history": history, "ckpt": str(ckpt_out)})
    print(f"[train] Finished! Best checkpoint saved to {ckpt_out}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=("download", "demucs", "build-dataset", "train"),
        required=True,
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_TRAIN_CACHE)
    parser.add_argument("--ckpt-out", type=Path, default=DEFAULT_SOFA_CKPT)
    parser.add_argument("--max-songs", type=int, default=None)
    parser.add_argument("--min-conf", type=float, default=0.65)
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--grad-accum", type=int, default=4)
    parser.add_argument("--lr", type=float, default=4e-4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest_path = args.cache_dir / "manifest_songs.json"
    if args.stage != "train":
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Training manifest not found at {manifest_path}")
        manifest = read_json(manifest_path)

    if args.stage == "download":
        stage_download(args.cache_dir, manifest, max_songs=args.max_songs)
    elif args.stage == "demucs":
        stage_demucs(args.cache_dir, manifest, max_songs=args.max_songs)
    elif args.stage == "build-dataset":
        stage_build_dataset(args.cache_dir, manifest, min_conf=args.min_conf, max_songs=args.max_songs)
    elif args.stage == "train":
        stage_train(
            args.cache_dir,
            args.ckpt_out,
            epochs=args.epochs,
            batch_size=args.batch_size,
            grad_accum=args.grad_accum,
            lr=args.lr,
            seed=args.seed,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
