#!/usr/bin/env python3
"""Unit tests for Phase 1 Taigi syllable alignment engine, POJ G2P, KTV extractor, and adapters."""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import numpy as np
    from scipy.io import wavfile
    HAS_NUMPY_SCIPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    wavfile = None  # type: ignore[assignment]
    HAS_NUMPY_SCIPY = False

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mms_nan_alignment as mna  # noqa: E402
import poj_g2p  # noqa: E402
import syllable_timecodes as st  # noqa: E402

if HAS_NUMPY_SCIPY:
    import align_word_timecodes as awt  # noqa: E402
    import benchmark_aligners as bench  # noqa: E402
    import ktv_sweep_extractor as ktv  # noqa: E402
else:
    awt = bench = ktv = None  # type: ignore[assignment]


def _write_pcm16_wav(path: Path, samples: np.ndarray, sr: int = 16000) -> Path:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    wavfile.write(str(path), sr, pcm)
    return path


class TestPojG2P(unittest.TestCase):
    def test_inventory_and_sofa_tokens(self):
        self.assertEqual(len(poj_g2p.PHONEME_INVENTORY), 45)
        self.assertIn("AP", poj_g2p.PHONEME_SET)
        self.assertIn("SP", poj_g2p.PHONEME_SET)
        self.assertIn("oo", poj_g2p.PHONEME_SET)
        self.assertIn("aN", poj_g2p.PHONEME_SET)

    def test_core_poj_syllables_and_tones(self):
        init, rime, tone, cls = poj_g2p.g2p_syllable("Pe̍h")
        self.assertEqual((init, rime, tone), ("p", ("e", "h_c"), 8))
        self.assertEqual(cls, "UNASPIRATED_STOP_CHECKED")

        # Tone 9 double acute (U+030B) and breve (U+0306)
        init9, rime9, tone9, cls9 = poj_g2p.g2p_syllable("kha̋ng")
        self.assertEqual((init9, rime9, tone9), ("kh", ("a", "ng_c"), 9))
        self.assertEqual(cls9, "ASPIRATED_OPEN")
        _, _, tone9_breve, _ = poj_g2p.g2p_syllable("a\u0306")
        self.assertEqual(tone9_breve, 9)

        # Dotted o (U+0358)
        init_o, rime_o, tone_o, _ = poj_g2p.g2p_syllable("hō͘")
        self.assertEqual((init_o, rime_o, tone_o), ("h", ("oo",), 7))

        # Superscript nasal ⁿ (U+207F)
        init_n, rime_n, tone_n, _ = poj_g2p.g2p_syllable("chhiùⁿ")
        self.assertEqual((init_n, rime_n, tone_n), ("chh", ("i", "uN"), 3))

        # Voiced j initial must NOT be treated as loanword
        init_j, rime_j, tone_j, cls_j = poj_g2p.g2p_syllable("jī")
        self.assertEqual((init_j, rime_j, tone_j, cls_j), ("j", ("i",), 7, "VOICED_STOP_OPEN"))

        # Syllabic m / ng
        self.assertEqual(poj_g2p.g2p_syllable("m̄"), ("q", ("m_syl",), 7, "SYLLABIC_NASAL"))
        self.assertEqual(poj_g2p.g2p_syllable("n̂g"), ("q", ("ng_syl",), 5, "SYLLABIC_NASAL"))
        self.assertEqual(poj_g2p.g2p_syllable("hm̍h"), ("h", ("m_syl", "h_c"), 8, "SYLLABIC_NASAL"))

    def test_loanwords_and_mms_fa_tokens(self):
        for word in ("Tokyo", "sorry", "baby", "furusato"):
            analysis = poj_g2p.analyze_syllable(word)
            self.assertTrue(analysis.is_loanword, f"{word} should be LOANWORD")
            self.assertEqual(analysis.phonetic_class, "LOANWORD")
            self.assertEqual(poj_g2p.to_mms_fa_token(word), "*")

        # Valid POJ syllables must not be misclassified as loanwords
        for valid in ("in", "it", "to", "góa", "hō͘", "chhiùⁿ"):
            self.assertFalse(poj_g2p.analyze_syllable(valid).is_loanword, f"{valid} is valid POJ")

        self.assertEqual(poj_g2p.to_mms_fa_token("hō͘"), "hoo")
        self.assertEqual(poj_g2p.to_mms_fa_token("chhiùⁿ"), "chhiunn")

    def test_sofa_export(self):
        seq = poj_g2p.sofa_phonemes_for_syllables(["Pe̍h", "ōe"])
        self.assertEqual(seq[0], "SP")
        self.assertEqual(seq[-1], "SP")
        self.assertIn("p", seq)
        self.assertIn("oe", seq)
        d = poj_g2p.build_sofa_dictionary(["Pe̍h", "ōe"])
        self.assertEqual(d["AP"], ("AP",))
        self.assertEqual(d["SP"], ("SP",))
        self.assertEqual(d["Pe̍h"], ("p", "e", "h_c"))


class TestAlignerAdapters(unittest.TestCase):
    def test_without_tones_strips_tone9_double_acute(self):
        self.assertEqual(mna.without_tones("kha̋ng"), "khang")
        self.assertEqual(mna.without_tones("a\u0306"), "a")
        self.assertEqual(mna.without_tones("Pe̍h-ōe-jī"), "Peh-oe-ji")

    def test_interpolate_missing_spans(self):
        raw = [(1.0, 1.3), None, None, (2.2, 2.5)]
        filled = mna._interpolate_missing_spans(raw, 0.5, 3.0)
        self.assertEqual(len(filled), 4)
        self.assertAlmostEqual(filled[1][0], 1.3, places=3)
        self.assertAlmostEqual(filled[1][1], 1.75, places=3)
        self.assertAlmostEqual(filled[2][0], 1.75, places=3)
        self.assertAlmostEqual(filled[2][1], 2.2, places=3)

    def test_sofa_adapter_contract_and_auto_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "best.ckpt"
            ckpt.write_bytes(b"stub-sofa-ckpt")

            self.assertTrue(mna.SofaAligner.is_available(ckpt))
            self.assertEqual(mna.resolve_auto_aligner_name(ckpt), "sofa")

            # Missing checkpoint falls back to DEFAULT_AUTO_ALIGNER
            missing = Path(tmp) / "missing.ckpt"
            self.assertFalse(mna.SofaAligner.is_available(missing))
            self.assertEqual(mna.resolve_auto_aligner_name(missing), mna.DEFAULT_AUTO_ALIGNER)

            # Env var resolution
            with mock.patch.dict(os.environ, {"KOASU_SOFA_CKPT": str(ckpt)}):
                self.assertEqual(mna.SofaAligner.resolve_checkpoint(), ckpt)

            if HAS_NUMPY_SCIPY:
                wav = _write_pcm16_wav(Path(tmp) / "audio.wav", np.zeros(16000 * 3, dtype=np.float32))

                def fake_runner(clip, sr, phones, ckpt_path):
                    dur = len(clip) / sr
                    step = dur / len(phones)
                    return [(i * step, (i + 1) * step, 0.92) for i in range(len(phones))]

                sofa = mna.SofaAligner(wav, ckpt_path=ckpt, runner=fake_runner)
                syls = [("Pe̍h", 0), ("ōe", 1), ("jī", 2)]
                spans, confs = sofa.align_with_confidence(syls, 0.5, 2.5)
                self.assertEqual(len(spans), 3)
                self.assertEqual(len(confs), 3)
                self.assertTrue(all(c >= 0.9 for c in confs))
                self.assertTrue(all(spans[i][0] < spans[i][1] <= spans[i + 1][0] + 1e-6 for i in range(2)))

    def test_mms_fa_wildcard_encoding(self):
        aligner = object.__new__(mna.MmsFaAligner)
        aligner.dictionary = {ch: idx + 1 for idx, ch in enumerate("abcdefghijklmnopqrstuvwxyz'")}
        aligner.dictionary["-"] = 0
        aligner.dictionary["*"] = 28
        self.assertTrue(len(aligner.encode_syllable("chhiùⁿ")) > 0)
        self.assertEqual(aligner.encode_syllable("Tokyo"), [])


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestStanzaPartialDpAndVocalRouting(unittest.TestCase):
    def test_stanza_grouping_respects_quiet_gaps_and_slow_ballads(self):
        # 6 slow ballad lines: lines 0-2 in stanza 1 (0..14s), 2.5s quiet gap at 14.5..17.0s, lines 3-5 in stanza 2
        lyrics = [
            (1, "Góa lâi chhiùⁿ"),
            (6, "Lí lâi thiaⁿ"),
            (11, "Sim-lāi ū ōe"),
            (18, "Bô lâng chai"),
            (24, "Chhiu-hong chhe"),
            (30, "Lo̍h hō͘ mî"),
        ]
        hop = 0.01
        dur = 38.0
        n_frames = int(dur / hop)
        energy = np.full(n_frames, 0.45, dtype=np.float32)
        # Carve a 2.5s quiet gap between stanza 1 and stanza 2 (14.5s..17.0s)
        energy[int(14.5 / hop) : int(17.0 / hop)] = 0.01
        onset = np.zeros(n_frames, dtype=np.float32)
        vocal_features = (energy, onset, hop, dur)

        stanzas = st.group_lines_into_stanzas(lyrics, [None] * len(lyrics), dur, vocal_features=vocal_features)
        self.assertEqual(len(stanzas), 2)
        self.assertEqual(stanzas[0][0], [0, 1, 2])
        self.assertEqual(stanzas[1][0], [3, 4, 5])
        # Stanza 2 extends well beyond old 0.65s/syl per-line cutoff (30 + 3*0.65 = 31.95s)
        self.assertGreater(stanzas[1][2], 34.0)

    def test_zero_minus_200ms_bias_in_fit_mms_durations(self):
        hop = 0.01
        n_frames = 1000
        energy = np.full(n_frames, 0.5, dtype=np.float32)
        onset = np.zeros(n_frames, dtype=np.float32)
        anchors = [(2.00, 2.30), (2.35, 2.70), (2.75, 3.10)]
        priors = st.duration_priors([("Góa", 0), ("lâi", 1), ("chhiùⁿ", 2)])
        spans = st.fit_mms_durations(anchors, priors, 1.50, 3.60, energy, onset, hop)
        self.assertIsNotNone(spans)
        # Must stay anchored at audible onset ~2.00s, NOT shifted back to 1.80s!
        self.assertGreaterEqual(spans[0][0], 1.98)
        self.assertLessEqual(spans[0][0], 2.02)

    def test_anchor_preserving_partial_dp_locks_strong_spans(self):
        hop = 0.01
        n_frames = 600
        energy = np.full(n_frames, 0.5, dtype=np.float32)
        onset = np.zeros(n_frames, dtype=np.float32)
        onset[205] = 1.5  # strong onset inside the weak/OOV middle span
        anchors = [(1.0, 1.4), (1.5, 1.9), (1.9, 2.3), (2.5, 2.9)]
        # Syllables 0 and 3 are high-confidence (>= 0.40); syllables 1 and 2 are OOV/weak (< 0.40)
        confidences = [0.91, 0.0, 0.15, 0.88]
        priors = st.duration_priors([("Góa", 0), ("Tokyo", 1), ("lâi", 2), ("chhiùⁿ", 3)])

        spans = st.fit_mms_durations(
            anchors, priors, 0.8, 3.2, energy, onset, hop, confidences=confidences, lock_threshold=0.40
        )
        self.assertIsNotNone(spans)
        # Locked spans 0 and 3 preserve their exact CTC anchor starts
        self.assertAlmostEqual(spans[0][0], 1.0, delta=0.02)
        self.assertAlmostEqual(spans[3][0], 2.5, delta=0.02)
        # Weak/OOV middle spans lie strictly between locked neighbors
        self.assertGreaterEqual(spans[1][0], spans[0][1] - 1e-6)
        self.assertLessEqual(spans[2][1], spans[3][0] + 1e-6)

    def test_vocal_features_routed_to_fallback_dp(self):
        sr = 16000
        t = np.arange(sr * 5, dtype=np.float32) / sr
        # Mix has loud continuous accompaniment; vocal stem has clear singing only in [1.5s, 3.5s]
        mix = 0.35 * np.sin(2 * np.pi * 440 * t)
        vocals = np.zeros_like(t)
        mask = (t >= 1.6) & (t <= 3.4)
        vocals[mask] = 0.45 * np.sin(2 * np.pi * 320 * t[mask])

        with tempfile.TemporaryDirectory() as tmp:
            mix_wav = _write_pcm16_wav(Path(tmp) / "audio.wav", mix, sr)
            voc_wav = _write_pcm16_wav(Path(tmp) / "vocals.wav", vocals, sr)
            lyrics = [(1, "Góa lâi chhiùⁿ")]

            seen_energies = []
            orig_dp = awt.align_line_syllables_dp

            def spy_dp(win_start, win_end, syllables, energy, onset, hop_sec, **kwargs):
                seen_energies.append(energy)
                return orig_dp(win_start, win_end, syllables, energy, onset, hop_sec, **kwargs)

            with mock.patch("align_word_timecodes.align_line_syllables_dp", side_effect=spy_dp):
                data = st.audio_draft(
                    "yt-TESTSONG001", "TESTSONG001", lyrics, mix_wav, None, use_mms_nan=False, vocals=voc_wav
                )

            self.assertEqual(len(data["lines"]), 1)
            self.assertIsNotNone(data["lines"][0])
            self.assertTrue(seen_energies, "Fallback DP should have been called")
            voc_e, _, _, _ = awt.extract_vocal_features(voc_wav)
            self.assertTrue(
                np.allclose(seen_energies[0], voc_e),
                "Fallback DP must receive vocal_energy when --vocals is supplied",
            )


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestPhoneticBoundarySnapping(unittest.TestCase):
    def test_fricative_nasal_checked_and_vibrato_guard(self):
        sr = 16000
        hop = 0.01
        n_frames = 300  # 3.0s
        energy = np.full(n_frames, 0.35, dtype=np.float32)
        high = np.zeros(n_frames, dtype=np.float32)
        murmur = np.zeros(n_frames, dtype=np.float32)

        # Syllable 0 ("chhiùⁿ"): fricative burst 50ms before initial estimate 0.50s -> 0.45s
        high[45:52] = 0.012
        # Syllable 1 ("lâi"): nasal/lateral murmur 50ms before 1.00s -> 0.95s
        murmur[95:102] = 0.045
        # Syllable 2 ("pe̍h"): checked final drops sharply at 1.65s instead of 1.95s
        energy[140:165] = 0.55
        energy[165:205] = 0.01

        line = {
            "text": "chhiùⁿ lâi pe̍h",
            "source": "audio-mms-nan-vocals",
            "syllables": [
                {"text": "chhiùⁿ", "start": 0.50, "end": 0.99},
                {"text": "lâi", "start": 1.00, "end": 1.39},
                {"text": "pe̍h", "start": 1.40, "end": 1.95},
            ],
        }
        awt.snap_poj_phonetic_boundaries(line, energy, high, murmur, hop, samples=None, rate=sr)

        # Fricative burst snapped earlier
        self.assertLess(line["syllables"][0]["start"], 0.48)
        # Nasal/lateral murmur snapped earlier
        self.assertLess(line["syllables"][1]["start"], 0.98)
        # Checked final snapped to sharp stop closure
        self.assertLess(line["syllables"][2]["end"], 1.75)

        # Vibrato continuity test: steady 220 Hz sine with mild ±2% vibrato -> F0 continuous
        t = np.arange(sr * 2, dtype=np.float64) / sr
        phase = 2 * np.pi * (220.0 * t + 1.0 * np.sin(2 * np.pi * 5.0 * t))
        vibrato_wave = (0.5 * np.sin(phase)).astype(np.float32)
        self.assertTrue(awt.is_f0_continuous(vibrato_wave, sr, 1.0))


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestKtvSweepExtractorAndBenchmark(unittest.TestCase):
    def test_synthetic_progressive_ktv_sweep(self):
        # 40 frames at 10 fps (0.0s .. 3.9s), 30x80 RGB ROI
        T, H, W = 40, 30, 80
        times = np.arange(T, dtype=np.float64) * 0.1
        frames = np.full((T, H, W, 3), 20, dtype=np.uint8)  # dark background

        # 4 white glyph blocks on row y=10..20, x in [4..16], [22..34], [40..52], [58..70]
        glyphs = [(4, 16), (22, 34), (40, 52), (58, 70)]
        for x0, x1 in glyphs:
            frames[:, 10:20, x0:x1, :] = (240, 240, 240)  # unfilled white

        # Progressive blue sweep across x=4..70 from t=0.6s to t=3.2s
        for fi, t_sec in enumerate(times):
            if t_sec < 0.6:
                continue
            progress = min(1.0, (t_sec - 0.6) / 2.6)
            sweep_x = int(round(4 + progress * 66))
            for x0, x1 in glyphs:
                fill_x1 = min(x1, sweep_x)
                if fill_x1 > x0:
                    frames[fi, 10:20, x0:fill_x1, :] = (40, 80, 245)  # filled blue

        spans = ktv.extract_line_sweep_from_frames(frames, times, 4, before_time=0.4, after_time=3.4)
        self.assertIsNotNone(spans)
        self.assertEqual(len(spans), 4)
        # Monotonic starts matching progressive fill order
        self.assertTrue(all(spans[i][0] < spans[i][1] <= spans[i + 1][0] + 1e-6 for i in range(3)))
        self.assertAlmostEqual(spans[0][0], 0.7, delta=0.25)
        self.assertAlmostEqual(spans[-1][1], 3.1, delta=0.35)

    def test_non_progressive_flash_rejected(self):
        T, H, W = 20, 20, 40
        times = np.arange(T, dtype=np.float64) * 0.1
        frames = np.full((T, H, W, 3), 20, dtype=np.uint8)
        frames[:10, 5:15, 5:35, :] = (240, 240, 240)
        frames[10:, 5:15, 5:35, :] = (40, 80, 245)  # instant all-at-once color flip
        spans = ktv.extract_line_sweep_from_frames(frames, times, 3, before_time=0.5, after_time=1.5)
        self.assertIsNone(spans)

    def test_benchmark_metrics_and_ktv_lead_compensation(self):
        # Predicted audio onsets are uniformly +130 ms after KTV screen-sweep visual lead
        pred_lines = [
            {
                "text": "Góa lâi chhiùⁿ",
                "source": "audio-mms-nan-vocals",
                "syllables": [
                    {"text": "Góa", "start": 1.13, "end": 1.40},
                    {"text": "lâi", "start": 1.63, "end": 1.90},
                    {"text": "chhiùⁿ", "start": 2.15, "end": 2.50},
                ],
            }
        ]
        ref_marks = [
            {"line": 1, "syllable": 1, "text": "Góa", "time": 1.00},
            {"line": 1, "syllable": 2, "text": "lâi", "time": 1.50},
            {"line": 1, "syllable": 3, "text": "chhiùⁿ", "time": 2.00},
        ]
        raw = bench.compute_onset_metrics(pred_lines, ref_marks, compensate_constant_lead=False)
        comp = bench.compute_onset_metrics(pred_lines, ref_marks, compensate_constant_lead=True)
        self.assertAlmostEqual(raw["median_ms"], 130.0, delta=1.0)
        self.assertAlmostEqual(comp["ktv_lead_ms"], 130.0, delta=1.0)
        self.assertLessEqual(comp["median_ms"], 20.0)
        self.assertEqual(comp["pct_50ms"], 100.0)
        self.assertEqual(bench.compute_fallback_rate(pred_lines), 0.0)


class TestPlayerKaraokeReadAhead(unittest.TestCase):
    def test_app_js_read_ahead_constant_and_source_preservation(self):
        app_js = (ROOT / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("const KARAOKE_AUDIO_READ_AHEAD_SEC = 0.125;", app_js)
        self.assertRegex(app_js, r"source:\s*typeof line\.source === 'string'")
        self.assertIn("function getKaraokeReadAheadSec(line)", app_js)
        self.assertIn("source.startsWith('screen-')", app_js)
        self.assertIn("source.startsWith('audio-')", app_js)


if __name__ == "__main__":
    unittest.main()
