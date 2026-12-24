#!/usr/bin/env python3
"""Regression tests for audio syllable timing: no self-rejected drafts, and voiced-run end times."""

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

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import syllable_timecodes as st  # noqa: E402

if HAS_NUMPY_SCIPY:
    import align_word_timecodes as awt  # noqa: E402
else:
    awt = None  # type: ignore[assignment]

SR = 16000


def _write_wav(path, samples):
    wavfile.write(str(path), SR, (np.clip(samples, -1, 1) * 32767).astype(np.int16))
    return path


def _tone(duration, segments, freq=320.0):
    """Sine bursts at ``freq`` over the (start, end) ``segments`` of a ``duration``-second track."""
    t = np.arange(round(duration * SR)) / SR
    out = np.zeros_like(t)
    for a, b in segments:
        mask = (t >= a) & (t < b)
        out[mask] = 0.45 * np.sin(2 * np.pi * freq * t[mask])
    return out


def _line(text, spans, source="screen-test"):
    return st.lyric_line(text, spans, source)


class TestOverlapValidation(unittest.TestCase):
    """`audio` rejected its own output when a line was placed against an unresolved neighbor."""

    def test_resolved_bounds_skip_unresolved_lines(self):
        result = [_line("A", [(1.0, 6.0)]), None, None, _line("D", [(9.0, 9.5)]), None]
        self.assertEqual(st.resolved_bounds(result, 2, 20.0), (6.0, 9.0))
        self.assertEqual(st.resolved_bounds(result, 1, 20.0), (6.0, 9.0))
        self.assertEqual(st.resolved_bounds(result, 0, 20.0), (0, 9.0))
        self.assertEqual(st.resolved_bounds(result, 4, 20.0), (9.5, 20.0))

    def test_validate_still_rejects_real_overlaps(self):
        lyrics = [(1, "A"), (2, "B"), (3, "C")]
        ok = st.draft("yt-TESTSONG001", "TESTSONG001",
                      [_line("A", [(1.0, 2.0)]), None, _line("C", [(2.0, 2.5)])])
        st.validate(ok, "yt-TESTSONG001", "TESTSONG001", lyrics)
        for spans in ([(1.95, 2.5)], [(0.5, 0.9)]):  # small overlap, line placed before an earlier line
            bad = st.draft("yt-TESTSONG001", "TESTSONG001", [_line("A", [(1.0, 2.0)]), None, _line("C", spans)])
            with self.assertRaisesRegex(ValueError, "invalid or overlapping span"):
                st.validate(bad, "yt-TESTSONG001", "TESTSONG001", lyrics)

    @unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
    def test_first_syllable_snap_respects_previous_line_end(self):
        hop = 0.01
        energy = np.full(300, 0.35, dtype=np.float32)
        high = np.zeros(300, dtype=np.float32)
        murmur = np.zeros(300, dtype=np.float32)
        high[45:52] = 0.012  # fricative burst 50 ms before the 0.50 s estimate

        def line():
            return {"text": "chhiùⁿ", "source": "audio-sofa-vocals",
                    "syllables": [{"text": "chhiùⁿ", "start": 0.50, "end": 0.90}]}

        free = line()
        awt.snap_poj_phonetic_boundaries(free, energy, high, murmur, hop)
        self.assertLess(free["syllables"][0]["start"], 0.48)

        bounded = line()
        awt.snap_poj_phonetic_boundaries(bounded, energy, high, murmur, hop, lower=0.48)
        self.assertGreaterEqual(bounded["syllables"][0]["start"], 0.48)

    @unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
    def test_draft_after_unresolved_neighbor_passes_validation(self):
        # Line 1 is already timed 1.0-6.0 s. Line 2 is unresolved, and line 3's tag (0:03)
        # falls inside line 1. The fallback must not place line 3 before line 1 ends.
        lyrics = [(1, "Góa lâi chhiùⁿ"), (2, "Lí kah góa"), (3, "Chit tiâu koa")]
        base = st.draft("yt-TESTSONG001", "TESTSONG001", [
            _line(lyrics[0][1], [(1.0, 2.0), (2.0, 4.0), (4.0, 6.0)]), None, None,
        ])
        mix = _tone(14.0, [(1.0, 6.0), (6.6, 8.0), (8.6, 11.0)])
        with tempfile.TemporaryDirectory() as tmp:
            wav = _write_wav(Path(tmp) / "audio.wav", mix)
            data = st.audio_draft("yt-TESTSONG001", "TESTSONG001", lyrics, wav, base)
        st.validate(data, "yt-TESTSONG001", "TESTSONG001", lyrics)
        self.assertIsNotNone(data["lines"][2])
        self.assertGreaterEqual(data["lines"][2]["syllables"][0]["start"], 6.0)


@unittest.skipUnless(HAS_NUMPY_SCIPY, "requires numpy and scipy")
class TestVoicedRunEnds(unittest.TestCase):
    """End = min(next syllable start, end of the voiced run on the vocal stem)."""

    def test_voiced_run_end(self):
        voiced, times = awt.voiced_activity(_tone(6.0, [(1.0, 3.0), (4.0, 4.5)]), SR)
        self.assertAlmostEqual(awt.voiced_run_end(1.2, voiced, times), 3.0, delta=0.05)
        self.assertAlmostEqual(awt.voiced_run_end(0.95, voiced, times), 3.0, delta=0.05)  # run starts just after
        self.assertIsNone(awt.voiced_run_end(3.5, voiced, times))  # silence, no run within 80 ms

    def test_held_note_is_covered_and_capped_by_next_start(self):
        voiced, times = awt.voiced_activity(_tone(8.0, [(1.0, 3.0), (4.0, 7.0)]), SR)
        result = [
            _line("Góa lâi", [(1.0, 1.3), (1.5, 1.8)], "audio-sofa-vocals"),  # "lâi" held to 3.0 s
            None,
            _line("Lí kah", [(4.0, 4.3), (4.5, 4.7)], "audio-sofa-vocals"),
            _line("Chiah", [(6.0, 6.2)], "audio-sofa-vocals"),
        ]
        for index in (0, 2):
            st.extend_to_voiced_run_ends(result, index, voiced, times, 8.0)
        first, held = result[0]["syllables"]
        self.assertEqual(first["end"], 1.5)  # next syllable start
        self.assertAlmostEqual(held["end"], 3.0, delta=0.05)  # voiced release, not the native 1.8 s
        self.assertEqual(result[2]["syllables"][1]["end"], 6.0)  # run lasts to 7.0, next line starts at 6.0

    def test_unvoiced_start_keeps_native_end(self):
        voiced, times = awt.voiced_activity(_tone(6.0, [(1.0, 2.0)]), SR)
        result = [_line("Ah", [(3.0, 3.4)], "audio-sofa-vocals")]
        st.extend_to_voiced_run_ends(result, 0, voiced, times, 6.0)
        self.assertEqual(result[0]["syllables"][0]["end"], 3.4)

    def test_audio_draft_ends_at_vocal_release(self):
        t = np.arange(5 * SR) / SR
        mix = 0.35 * np.sin(2 * np.pi * 440 * t)
        vocals = _tone(5.0, [(1.6, 3.4)])
        lyrics = [(1, "Góa lâi chhiùⁿ")]
        with tempfile.TemporaryDirectory() as tmp:
            mix_wav = _write_wav(Path(tmp) / "audio.wav", mix)
            voc_wav = _write_wav(Path(tmp) / "vocals.wav", vocals)
            data = st.audio_draft("yt-TESTSONG001", "TESTSONG001", lyrics, mix_wav, None, vocals=voc_wav)
        st.validate(data, "yt-TESTSONG001", "TESTSONG001", lyrics)
        units = data["lines"][0]["syllables"]
        self.assertAlmostEqual(units[-1]["end"], 3.4, delta=0.06)
        for current, following in zip(units, units[1:]):
            self.assertEqual(current["end"], following["start"])

    def test_pass2_fallback_rejects_crushed_sub_25ms_window(self):
        # Line 1 ends at 2.00 s and Line 3 starts at 2.03 s, leaving only a 30 ms crack
        # for a 6-syllable Line 2. Pass 2 must leave Line 2 unresolved (None) instead of
        # emitting 5 ms garbage syllables.
        lyrics = [
            (1, "Góa lâi"),
            (2, "Kiâⁿ kòe lán ê bāng iáⁿ"),
            (2, "Lí khì"),
        ]
        base = st.draft("yt-TESTSONG001", "TESTSONG001", [
            _line(lyrics[0][1], [(1.0, 1.5), (1.5, 2.0)]),
            None,
            _line(lyrics[2][1], [(2.03, 2.5), (2.5, 3.0)]),
        ])
        mix = _tone(5.0, [(1.0, 3.0)])
        with tempfile.TemporaryDirectory() as tmp:
            wav = _write_wav(Path(tmp) / "audio.wav", mix)
            data = st.audio_draft("yt-TESTSONG001", "TESTSONG001", lyrics, wav, base)
        st.validate(data, "yt-TESTSONG001", "TESTSONG001", lyrics)
        self.assertIsNone(data["lines"][1])

    def test_extend_to_voiced_run_ends_guards_rounding_collapse(self):
        # When upper is only 0.4 ms above start, 3-decimal rounding must not set end == start.
        voiced, times = awt.voiced_activity(_tone(4.0, [(1.0, 3.0)]), SR)
        result = [
            _line("Góa", [(1.0, 1.0004)], "audio-sofa-vocals"),
            _line("lâi", [(1.0004, 1.4)], "audio-sofa-vocals"),
        ]
        # Force an exact unrounded sub-ms gap to exercise the rounding guard directly
        result[0]["syllables"][0]["start"] = 1.0
        result[0]["syllables"][0]["end"] = 1.001
        result[1]["syllables"][0]["start"] = 1.0004
        st.extend_to_voiced_run_ends(result, 0, voiced, times, 4.0)
        self.assertGreater(result[0]["syllables"][0]["end"], result[0]["syllables"][0]["start"])


if __name__ == "__main__":
    unittest.main()
