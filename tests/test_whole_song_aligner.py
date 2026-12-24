#!/usr/bin/env python3
"""Unit tests for the whole-song bake-off aligners (breeze-head "e", mms-head "b2"). No GPU or weights needed."""

from __future__ import annotations

import json
import os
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

try:
    import torch  # noqa: F401
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import syllable_timecodes as st  # noqa: E402
import whole_song_aligner as wsa  # noqa: E402

SR = 16000
SONG, VIDEO = "yt-TESTSONG001", "TESTSONG001"


def _write_wav(path, samples):
    wavfile.write(str(path), SR, (np.clip(samples, -1, 1) * 32767).astype(np.int16))
    return path


def _tone(duration, segments, freq=320.0):
    t = np.arange(round(duration * SR)) / SR
    out = np.zeros_like(t)
    for a, b in segments:
        mask = (t >= a) & (t < b)
        out[mask] = 0.45 * np.sin(2 * np.pi * freq * t[mask])
    return out


def _peaked_logits(T, n_classes, emissions, onsets=()):
    """CTC logits favouring blank everywhere except ``emissions`` {frame: label}; onset logits peak at ``onsets``."""
    logits = np.zeros((T, n_classes))
    logits[:, 0] = 6.0
    for frame, label in emissions.items():
        logits[frame, 0] = 0.0
        logits[frame, label] = 8.0
    onset = np.full(T, -6.0)
    for frame in onsets:
        onset[frame] = 4.0
    return logits, onset


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestCtcDecode(unittest.TestCase):
    def test_inventory_matches_trained_heads(self):
        # The e and b2 heads predict 44 classes: 43 POJ phones (no SP/AP) + blank.
        self.assertEqual(len(wsa.ctc_phones()) + 1, 44)

    def test_forced_align_follows_emissions(self):
        lp = wsa.log_softmax(_peaked_logits(12, 5, {2: 1, 3: 2, 7: 3})[0])
        path = wsa.ctc_forced_align(lp, [1, 2, 3])
        self.assertEqual([int(t) for t, label in enumerate(path) if label and (t == 0 or path[t - 1] != label)],
                         [2, 3, 7])

    def test_forced_align_repeated_label_needs_blank(self):
        lp = wsa.log_softmax(np.zeros((2, 3)))
        self.assertIsNone(wsa.ctc_forced_align(lp, [1, 1]))  # needs 3 frames: 1, blank, 1
        self.assertIsNotNone(wsa.ctc_forced_align(wsa.log_softmax(np.zeros((3, 3))), [1, 1]))

    def test_decode_snaps_to_onset_peak_without_shift(self):
        lines = [["a"], ["ma"]]
        ids, first = wsa.targets(lines)
        self.assertEqual(first, [0, 2])  # "a" = glottal onset q + a, "ma" = m + a
        T = 60
        emissions = {10: ids[0], 11: ids[1], 30: ids[2], 31: ids[3]}
        logits, onset = _peaked_logits(T, 44, emissions, onsets=(8, 27))
        spans = wsa.decode(logits, onset, lines)
        starts = [round(a / wsa.HOP) for a, _ in spans]
        self.assertEqual(starts, [8, 27])  # onset peaks within 12 frames before the CTC frame
        unrefined = wsa.decode(logits, onset, lines, refine=False)
        self.assertEqual([round(a / wsa.HOP) for a, _ in unrefined], [10, 30])
        self.assertAlmostEqual(spans[1][1], 32 * wsa.HOP)  # end = after the last phone of "ma"

    def test_decode_rejects_too_short_audio(self):
        logits, onset = _peaked_logits(2, 44, {})
        self.assertIsNone(wsa.decode(logits, onset, [["chhiùⁿ", "lâi"]]))

    def test_monotonic_and_split(self):
        spans = wsa.monotonic_spans([(1.0, 1.5), (1.0, 1.2), (2.0, 2.5)])
        self.assertTrue(all(a < b for a, b in spans))
        self.assertTrue(all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1)))
        self.assertEqual(wsa.split_lines(spans, [["a"], [], ["b", "c"]]), [spans[:1], None, spans[1:]])


class TestCrossCheck(unittest.TestCase):
    def test_flags_follow_bakeoff_rule(self):
        primary = [[1.0, 1.5, 2.0], [5.0, 5.3, 5.6], [8.0, 8.4], None, None, [12.0]]
        second = [[1.05, 1.52, 2.01], [5.2, 5.3, 5.6], [8.0, 8.65], [10.0], None, None]
        report = wsa.cross_check(primary, second, counts=[3, 3, 2, 1, 0, 1])
        rows = report["lines"]
        self.assertFalse(rows[0]["flagged"])
        self.assertEqual(rows[1]["reasons"], ["line-start"])  # 200 ms first-syllable gap
        self.assertEqual(rows[2]["reasons"], ["syllable-median"])  # median of 0 and 250 ms = 125 ms
        self.assertTrue(rows[3]["flagged"])  # primary missing
        self.assertEqual(rows[4]["reasons"], ["no-syllables"])
        self.assertTrue(rows[5]["flagged"])
        self.assertEqual(report["summary"], {"lines": 5, "flagged": 4, "rate": 0.8})

    def test_paths_resolve_from_flag_then_env_then_default(self):
        with mock.patch.dict(os.environ, {"KOASU_BREEZE_HEAD": "/tmp/env-head.pt"}):
            self.assertEqual(wsa.BreezeHeadAligner().head_path, Path("/tmp/env-head.pt"))
            self.assertEqual(wsa.BreezeHeadAligner("/tmp/flag.pt").head_path, Path("/tmp/flag.pt"))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(wsa.MmsHeadAligner().head_path, wsa.DEFAULT_MMS_HEAD)
            self.assertEqual(wsa.MmsHeadAligner().encoder_path, wsa.DEFAULT_MMS_ENCODER)

    def test_missing_weights_raise(self):
        with self.assertRaises(FileNotFoundError):
            wsa.create_whole_song_aligner("e", head_path="/nonexistent/best.pt")
        with self.assertRaises(ValueError):
            wsa.create_whole_song_aligner("sofa")


class FakeWholeSong:
    """Stands in for a loaded encoder + head: returns fixed per-line spans."""

    def __init__(self, name, spans):
        self.aligner_name = name
        self.spans = spans
        self.calls = 0

    def align_song(self, lines, samples):
        self.calls += 1
        assert [len(x) for x in lines] == [len(x) if x else 0 for x in self.spans]
        return self.spans


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestAudioDraftWholeSong(unittest.TestCase):
    lyrics = [(1, "Góa lâi chhiùⁿ"), (3, "Lí kah góa")]

    def _run(self, spans, base=None, review=None, second=None):
        mix = 0.3 * np.sin(2 * np.pi * 440 * np.arange(8 * SR) / SR)
        vocals = _tone(8.0, [(1.0, 2.6), (3.1, 5.0)])
        with tempfile.TemporaryDirectory() as tmp:
            mix_wav = _write_wav(Path(tmp) / "audio.wav", mix)
            voc_wav = _write_wav(Path(tmp) / "vocals.wav", vocals)
            report_path = Path(tmp) / "review.json" if review else None
            data = st.audio_draft(SONG, VIDEO, self.lyrics, mix_wav, base, vocals=voc_wav,
                                  aligner_instance=FakeWholeSong("breeze-head", spans),
                                  review_report=report_path, review_aligner_instance=second)
            report = json.loads(report_path.read_text()) if review else None
        st.validate(data, SONG, VIDEO, self.lyrics)
        return data, report

    def test_raw_starts_and_voiced_run_ends(self):
        spans = [[(1.03, 1.2), (1.41, 1.6), (1.87, 2.0)], [(3.12, 3.3), (3.55, 3.7), (4.02, 4.2)]]
        data, _ = self._run(spans)
        for line, expected in zip(data["lines"], spans):
            self.assertEqual(line["source"], "audio-breeze-head-vocals")
            self.assertEqual([u["start"] for u in line["syllables"]], [a for a, _ in expected])  # no shift/snap
        first, second = data["lines"]
        self.assertEqual(first["syllables"][0]["end"], 1.41)  # min(next start, run end)
        self.assertAlmostEqual(first["syllables"][-1]["end"], 2.6, delta=0.06)  # held to the voiced release
        self.assertAlmostEqual(second["syllables"][-1]["end"], 5.0, delta=0.06)

    def test_base_lines_are_kept_and_conflicts_fall_back(self):
        base = st.draft(SONG, VIDEO, [st.lyric_line(self.lyrics[0][1], [(1.0, 1.4), (1.4, 1.8), (1.8, 3.4)],
                                                    "screen-test"), None])
        # The aligner's line 2 starts inside the screen-timed line 1, so it must not be used.
        spans = [[(1.03, 1.2), (1.41, 1.6), (1.87, 2.0)], [(3.0, 3.3), (3.55, 3.7), (4.02, 4.2)]]
        data, _ = self._run(spans, base=base)
        self.assertEqual(data["lines"][0]["source"], "screen-test")
        self.assertNotEqual(data["lines"][1]["source"], "audio-breeze-head-vocals")

    def test_review_report_flags_disagreeing_lines(self):
        spans = [[(1.03, 1.2), (1.41, 1.6), (1.87, 2.0)], [(3.12, 3.3), (3.55, 3.7), (4.02, 4.2)]]
        other = [[(1.05, 1.2), (1.43, 1.6), (1.9, 2.0)], [(3.4, 3.5), (3.8, 3.9), (4.3, 4.4)]]
        data, report = self._run(spans, review=True, second=FakeWholeSong("mms-head", other))
        self.assertEqual(report["songId"], SONG)
        self.assertEqual(report["secondary"], "mms-head")
        self.assertEqual([row["flagged"] for row in report["lines"]], [False, True])
        self.assertEqual(report["summary"]["flagged"], 1)
        self.assertNotIn("review", json.dumps(data))  # the site JSON format is unchanged


@unittest.skipUnless(HAS_TORCH and HAS_NUMPY_SCIPY, "requires torch")
class TestHeadCheckpoint(unittest.TestCase):
    def test_head_roundtrip_and_shapes(self):
        import torch

        head = wsa.build_head(din=32)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "best.pt"
            torch.save({"state_dict": head.state_dict(), "ep": 1, "enc": "breeze", "din": 32}, path)
            loaded, enc = wsa.load_head(path)
        self.assertEqual(enc, "breeze")
        ctc, onset = loaded(torch.zeros(1, 10, 32))
        self.assertEqual(tuple(ctc.shape), (1, 10, 44))
        self.assertEqual(tuple(onset.shape), (1, 10))


if __name__ == "__main__":
    unittest.main()
