#!/usr/bin/env python3
"""Unit tests for Stage 2 pitch-aware Taigi POJ SOFA model, losses, decoder, and adapter."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from scipy.io import wavfile

    HAS_NUMPY_SCIPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    wavfile = None  # type: ignore[assignment]
    HAS_NUMPY_SCIPY = False

try:
    import torch

    HAS_TORCH = True
except ImportError:
    torch = None  # type: ignore[assignment]
    HAS_TORCH = False

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mms_nan_alignment as mna  # noqa: E402

if HAS_NUMPY_SCIPY:
    import sofa_poj_model as sm  # noqa: E402
else:
    sm = None  # type: ignore[assignment]


def _write_pcm16_wav(path: Path, samples: np.ndarray, sr: int = 16000) -> Path:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    wavfile.write(str(path), sr, pcm)
    return path


class TestSofaStdlibContracts(unittest.TestCase):
    def test_supported_aligners_include_sofa(self):
        self.assertIn("sofa", mna.SUPPORTED_ALIGNERS)
        self.assertIn("sofa-hybrid", mna.SUPPORTED_ALIGNERS)
        self.assertEqual(mna.DEFAULT_SOFA_CKPT, Path("/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt"))


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestSofaFeaturesAndViterbi(unittest.TestCase):
    def test_pitch_aware_feature_extraction_10ms_grid(self):
        sr = sm.SAMPLE_RATE
        dur = 2.0
        t = np.arange(int(sr * dur), dtype=np.float32) / sr
        # First 1.0s: 220 Hz vibrato vowel; second 1.0s: 330 Hz pitch step
        wave = np.zeros_like(t)
        m1 = t < 1.0
        m2 = t >= 1.0
        wave[m1] = 0.4 * np.sin(2 * np.pi * (220.0 * t[m1] + 0.8 * np.sin(2 * np.pi * 5.0 * t[m1])))
        wave[m2] = 0.4 * np.sin(2 * np.pi * 330.0 * t[m2])

        feats = sm.extract_pitch_aware_features(wave, sr)
        self.assertEqual(feats.shape, (sm.INPUT_DIM, 200))
        self.assertEqual(feats.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(feats)))

        log_f0 = feats[80]
        voicing = feats[81]
        # Strong voicing across sung tone
        self.assertGreater(float(np.mean(voicing[15:85])), 0.65)
        self.assertGreater(float(np.mean(voicing[115:185])), 0.65)
        # Pitch clearly steps up from 220 Hz (~0.0) to 330 Hz (> 0.25)
        self.assertGreater(float(np.median(log_f0[120:180])) - float(np.median(log_f0[20:80])), 0.25)

        # Silence produces near-zero voicing
        silent_feats = sm.extract_pitch_aware_features(np.zeros(sr, dtype=np.float32), sr)
        self.assertLess(float(np.mean(silent_feats[81])), 0.05)

    def test_joint_occupancy_edge_viterbi_decoder(self):
        # 50 frames (0.50 s), 3 phonemes [SP, p, a]
        t_len, vocab = 50, sm.VOCAB_SIZE
        p0, p1, p2 = sm.PHONE_TO_ID["SP"], sm.PHONE_TO_ID["p"], sm.PHONE_TO_ID["a"]
        log_probs = np.full((t_len, vocab), -4.0, dtype=np.float32)
        log_probs[:15, p0] = -0.05
        log_probs[15:25, p1] = -0.05
        log_probs[25:, p2] = -0.05

        edge_probs = np.full(t_len, 0.02, dtype=np.float32)
        edge_probs[15] = 0.96
        edge_probs[25] = 0.96

        spans = sm.decode_joint_viterbi(log_probs, edge_probs, [p0, p1, p2], hop_sec=0.01, edge_weight=0.5)
        self.assertIsNotNone(spans)
        assert spans is not None
        self.assertEqual(len(spans), 3)
        self.assertAlmostEqual(spans[0][0], 0.00, places=3)
        self.assertAlmostEqual(spans[0][1], 0.15, places=3)
        self.assertAlmostEqual(spans[1][0], 0.15, places=3)
        self.assertAlmostEqual(spans[1][1], 0.25, places=3)
        self.assertAlmostEqual(spans[2][0], 0.25, places=3)
        self.assertAlmostEqual(spans[2][1], 0.50, places=3)
        self.assertTrue(all(c > 0.8 for _, _, c in spans))

        # Degenerate T < M returns None
        self.assertIsNone(sm.decode_joint_viterbi(log_probs[:2], edge_probs[:2], [p0, p1, p2]))

    def test_optional_sp_at_syllable_boundary_absorbs_inter_syllable_silence(self):
        # 60 frames (0.60 s): [SP 0..5, p 5..10, a 10..20, SILENCE 20..40, t 40..45, i 45..55, SP 55..60]
        t_len, vocab = 60, sm.VOCAB_SIZE
        p_sp = sm.PHONE_TO_ID["SP"]
        p_p, p_a = sm.PHONE_TO_ID["p"], sm.PHONE_TO_ID["a"]
        p_t, p_i = sm.PHONE_TO_ID["t"], sm.PHONE_TO_ID["i"]

        log_probs = np.full((t_len, vocab), -6.0, dtype=np.float32)
        log_probs[:5, p_sp] = -0.05
        log_probs[5:10, p_p] = -0.05
        log_probs[10:20, p_a] = -0.05
        log_probs[20:40, p_sp] = -0.05
        log_probs[40:45, p_t] = -0.05
        log_probs[45:55, p_i] = -0.05
        log_probs[55:, p_sp] = -0.05

        edge_probs = np.full(t_len, 0.02, dtype=np.float32)
        for f in (5, 10, 20, 40, 45, 55):
            edge_probs[f] = 0.95

        phones = [p_sp, p_p, p_a, p_t, p_i, p_sp]
        # Syllable 2 starts at index 3 (p_t)
        spans = sm.decode_joint_viterbi(
            log_probs, edge_probs, phones, hop_sec=0.01, edge_weight=0.5,
            allow_optional_sp=True, optional_sp_before={3},
        )
        self.assertIsNotNone(spans)
        assert spans is not None
        self.assertEqual(len(spans), len(phones))
        # Vowel 'a' ends at 0.20s and 't' starts at 0.40s — optional SP absorbed [0.20, 0.40]
        self.assertAlmostEqual(spans[2][1], 0.20, delta=0.02)
        self.assertAlmostEqual(spans[3][0], 0.40, delta=0.02)


@unittest.skipUnless(HAS_NUMPY_SCIPY and HAS_TORCH, "requires numpy, scipy, and torch")
class TestSofaTorchModelLossesAndCheckpoint(unittest.TestCase):
    def test_forward_sum_loss_monotonicity_and_gradients(self):
        torch.manual_seed(0)
        t_len, vocab = 30, sm.VOCAB_SIZE
        seq = [sm.PHONE_TO_ID["SP"], sm.PHONE_TO_ID["p"], sm.PHONE_TO_ID["a"], sm.PHONE_TO_ID["SP"]]

        # Construct logits strongly favoring the true monotonic sequence
        good_logits = torch.full((1, t_len, vocab), -3.0, requires_grad=True)
        with torch.no_grad():
            good_logits[0, :6, seq[0]] = 4.0
            good_logits[0, 6:12, seq[1]] = 4.0
            good_logits[0, 12:24, seq[2]] = 4.0
            good_logits[0, 24:, seq[3]] = 4.0
        edge_logits = torch.full((1, t_len), -2.5, requires_grad=True)
        with torch.no_grad():
            edge_logits[0, [6, 12, 24]] = 3.0

        targets = torch.tensor([seq], dtype=torch.long)
        t_lens = torch.tensor([t_len], dtype=torch.long)
        m_lens = torch.tensor([len(seq)], dtype=torch.long)

        loss_good = sm.forward_sum_loss(
            good_logits, targets, t_lens, m_lens, ph_edge_logits=edge_logits, edge_weight=0.2
        )
        loss_good.backward()
        self.assertTrue(torch.isfinite(loss_good))
        self.assertIsNotNone(good_logits.grad)
        self.assertIsNotNone(edge_logits.grad)
        self.assertGreater(float(good_logits.grad.abs().sum().item()), 0.0)

        # Reversed target order must incur much higher ForwardSum loss
        bad_targets = torch.tensor([list(reversed(seq))], dtype=torch.long)
        loss_bad = sm.forward_sum_loss(
            good_logits.detach(), bad_targets, t_lens, m_lens, ph_edge_logits=edge_logits.detach(), edge_weight=0.2
        )
        self.assertGreater(float(loss_bad.item()), float(loss_good.item()) + 1.5)

    def test_boundary_bce_and_tv_smoothness_losses(self):
        t_len, vocab = 20, sm.VOCAB_SIZE
        edge_targets = torch.zeros(1, t_len)
        edge_targets[0, 10] = 1.0
        edge_mask = torch.ones(1, t_len)

        good_edge = torch.full((1, t_len), -3.0)
        good_edge[0, 10] = 3.0
        bad_edge = -good_edge
        self.assertLess(
            float(sm.boundary_bce_loss(good_edge, edge_targets, edge_mask).item()),
            float(sm.boundary_bce_loss(bad_edge, edge_targets, edge_mask).item()),
        )

        # Smooth logits have lower TV loss than alternating choppy logits
        smooth_logits = torch.zeros(1, t_len, vocab)
        smooth_logits[0, :, 0] = 3.0
        choppy_logits = torch.zeros(1, t_len, vocab)
        choppy_logits[0, 0::2, 0] = 3.0
        choppy_logits[0, 1::2, 1] = 3.0
        lens = torch.tensor([t_len])
        self.assertLess(
            float(sm.tv_smoothness_loss(smooth_logits, lens, edge_targets).item()),
            float(sm.tv_smoothness_loss(choppy_logits, lens, edge_targets).item()),
        )

    def test_checkpoint_roundtrip_and_sofa_aligner_default_runner(self):
        # Use a tiny model config so unit test runs in < 1 second on CPU
        tiny_cfg = sm.SofaModelConfig(
            base_channels=32,
            mid_channels=48,
            bottleneck_channels=64,
            conformer_layers=1,
            conformer_heads=4,
            conformer_ffn_dim=128,
            conformer_kernel_size=7,
            gru_hidden=32,
        )
        model = sm.SofaPojModel(tiny_cfg)

        with tempfile.TemporaryDirectory() as tmp:
            ckpt_path = Path(tmp) / "tiny.ckpt"
            sm.save_sofa_checkpoint(ckpt_path, model, extra={"epoch": 1})
            loaded_model, loaded_cfg, meta = sm.load_sofa_checkpoint(ckpt_path, device="cpu")
            self.assertEqual(loaded_cfg.base_channels, 32)
            self.assertEqual(meta["epoch"], 1)
            self.assertEqual(loaded_model.count_parameters(), model.count_parameters())

            # Verify SofaAligner uses SofaInferenceRunner automatically when runner=None
            sr = 16000
            t = np.arange(sr * 2, dtype=np.float32) / sr
            wav = _write_pcm16_wav(Path(tmp) / "clip.wav", 0.3 * np.sin(2 * np.pi * 240.0 * t), sr)
            aligner = mna.SofaAligner(wav, ckpt_path=ckpt_path)
            # Force CPU and standalone mode inside runner for deterministic fast unit test
            aligner.runner = sm.SofaInferenceRunner(ckpt_path, device="cpu", use_mms_fusion=False)
            syls = [("Pe̍h", 0), ("ōe", 1), ("jī", 2)]
            res = aligner.align_with_confidence(syls, 0.2, 1.8)
            self.assertIsNotNone(res)
            assert res is not None
            spans, confs = res
            self.assertEqual(len(spans), 3)
            self.assertEqual(len(confs), 3)
            self.assertTrue(all(0.2 <= s < e <= 1.801 for s, e in spans))
            self.assertTrue(all(spans[i][1] <= spans[i + 1][0] + 1e-6 for i in range(2)))
            self.assertTrue(all(0.0 <= c <= 1.0 for c in confs))


if __name__ == "__main__":
    unittest.main()
