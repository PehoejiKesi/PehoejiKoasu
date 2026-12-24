"""Unit tests for scripts/audit_song.py."""

from __future__ import annotations

import array
import io
import json
import math
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import urllib.error
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import audit_song  # noqa: E402
import build_words  # noqa: E402
import syllable_timecodes as st  # noqa: E402


def write_wav(path: Path, samples: list[int], sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = array.array("h", samples)
    if sys.byteorder == "big":
        buf.byteswap()
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(buf.tobytes())


def make_sine_wav(
    path: Path,
    duration_sec: float,
    active_intervals: list[tuple[float, float]] | None = None,
    sample_rate: int = 16000,
    freq_hz: float = 220.0,
    amplitude: float = 0.25,
) -> None:
    total = int(round(duration_sec * sample_rate))
    samples = [0] * total
    for start_s, end_s in active_intervals or []:
        s_idx = max(0, int(round(start_s * sample_rate)))
        e_idx = min(total, int(round(end_s * sample_rate)))
        for i in range(s_idx, e_idx):
            val = int(round(amplitude * 32767 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)))
            samples[i] = max(-32768, min(32767, val))
    write_wav(path, samples, sample_rate=sample_rate)


def build_song_md(
    video_id: str,
    lines: list[tuple[str, str]],
    *,
    title: str = "《測試歌》",
    artist: str = "測試歌手",
    duration: int | str = 120,
    status: str = "done",
) -> str:
    body = "\n".join(f"[{tag}] {text}" for tag, text in lines)
    return (
        f"---\n"
        f"videoId: {video_id}\n"
        f"title: {title}\n"
        f"artist: {artist}\n"
        f"duration: {duration}\n"
        f"status: {status}\n"
        f"---\n\n"
        f"# {title}\n"
        f"Artist: {artist}\n"
        f"Video ID: {video_id}\n\n"
        f"## Lyrics (POJ / Pe̍h-ōe-jī)\n\n"
        f"{body}\n"
    )


def build_syllable_json(
    song_id: str,
    video_id: str,
    line_specs: list[tuple[str, float, float, str, list[dict[str, float]] | None]],
) -> dict:
    """Create a valid syllable timing JSON from (text, start, end, source, rests_on_first)."""
    rows = []
    for text, start, end, source, rests in line_specs:
        toks = [item for item, _ in st.tokens(text)]
        step = (end - start) / len(toks)
        syls = []
        for idx, tok in enumerate(toks):
            unit = {
                "text": tok,
                "start": round(start + idx * step, 3),
                "end": round(start + (idx + 1) * step, 3),
            }
            if idx == 0 and rests:
                unit["rests"] = rests
            syls.append(unit)
        rows.append({"text": text, "source": source, "syllables": syls})
    return {
        "songId": song_id,
        "videoId": video_id,
        "mode": "syllable",
        "status": "draft",
        "lines": rows,
    }


def write_song_triplet(
    repo_root: Path,
    song_id: str,
    video_id: str,
    md_text: str,
    syl_data: dict,
) -> None:
    (repo_root / "songs").mkdir(parents=True, exist_ok=True)
    (repo_root / "songs-syllables").mkdir(parents=True, exist_ok=True)
    (repo_root / "songs-words").mkdir(parents=True, exist_ok=True)
    (repo_root / "songs" / f"{song_id}.md").write_text(md_text, encoding="utf-8")
    st.write_json(repo_root / "songs-syllables" / f"{song_id}.json", syl_data)
    st.write_json(repo_root / "songs-words" / f"{song_id}.json", st.word_projection(syl_data))


def rebuild_words_json_in(repo_root: Path) -> None:
    song_dir = repo_root / "songs"
    counter: dict[str, int] = {}
    word_songs: dict[str, set[str]] = {}
    song_count = 0
    for fname in sorted(p.name for p in song_dir.glob("*.md")):
        sid = fname[:-3]
        text = (song_dir / fname).read_text(encoding="utf-8")
        for line in build_words.parse_poj_lines(text):
            for tok in build_words.segment(line):
                counter[tok] = counter.get(tok, 0) + 1
                word_songs.setdefault(tok, set()).add(sid)
        song_count += 1
    words = [
        {
            "word": w,
            "count": c,
            "songCount": len(word_songs[w]),
            "songs": sorted(word_songs[w]),
            "norm": build_words.normalize(w),
        }
        for w, c in counter.items()
    ]
    words.sort(key=lambda d: (-d["count"], d["word"]))
    data = {
        "songs": song_count,
        "totalTokens": sum(counter.values()),
        "uniqueWords": len(counter),
        "words": words,
    }
    out = repo_root / "data" / "words.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class TestCheck8aHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "songs").mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run_8a(self, lines: list[tuple[str, str]], **kwargs) -> list[audit_song.Finding]:
        vid = "AbCdEf12345"
        sid = f"yt-{vid}"
        path = self.root / "songs" / f"{sid}.md"
        md = build_song_md(vid, lines, **kwargs)
        path.write_text(md, encoding="utf-8")
        findings, _ = audit_song.check_8a_hygiene(sid, path)
        return findings

    def test_clean_poj_passes(self) -> None:
        findings = self._run_8a(
            [
                ("0:10", "Góa kah lí chòe-tīn khòaⁿ hō͘-sòaⁿ"),
                ("0:15", "Goân-lâi chúi-lâu tiâu-ti̍t sahⁿ hiahⁿ"),
                ("0:20", "Sorry baby m̄-thang khì mn̂g-kháu"),
            ]
        )
        self.assertEqual([f.message for f in findings], [])

    def test_nfd_fails(self) -> None:
        vid = "AbCdEf12345"
        sid = f"yt-{vid}"
        path = self.root / "songs" / f"{sid}.md"
        md = unicodedata.normalize("NFD", build_song_md(vid, [("0:10", "Góa lâi")]))
        path.write_text(md, encoding="utf-8")
        findings, _ = audit_song.check_8a_hygiene(sid, path)
        self.assertTrue(any("NFC" in f.message for f in findings))

    def test_non_monotonic_and_bad_duration_fail(self) -> None:
        findings = self._run_8a(
            [("0:20", "Góa lâi"), ("0:15", "Lí khì")],
            duration="invalid",
        )
        msgs = [f.message for f in findings]
        self.assertTrue(any("duration" in m for m in msgs))
        self.assertTrue(any("Non-monotonic" in m for m in msgs))

    def test_hanji_kana_digits_credits_chords_fail(self) -> None:
        findings = self._run_8a(
            [
                ("0:10", "詞：王小明 Góa lâi"),
                ("0:15", "Lí khì 123 テスト"),
                ("0:20", "[Am] Chhiùⁿ koa G7"),
            ]
        )
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("KTV credit", msgs)
        self.assertIn("Hanji/CJK/kana", msgs)
        self.assertIn("Digit outside", msgs)
        self.assertIn("Chord marking", msgs)

    def test_kpl_leaks_detected(self) -> None:
        findings = self._run_8a(
            [
                ("0:10", "tsit tshing hoo siann"),
                ("0:15", "tik ting kua kue lı"),
            ]
        )
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("'ts'/'tsh'", msgs)
        self.assertIn("'oo'", msgs)
        self.assertIn("'-nn'", msgs)
        self.assertIn("'-ik'/'-ing'", msgs)
        self.assertIn("'ua'/'ue'", msgs)
        self.assertIn("Dotless 'ı'", msgs)

    def test_tone_placement_and_checked_finals(self) -> None:
        findings = self._run_8a(
            [
                ("0:10", "goà chuí gôan"),
                ("0:15", "pát kòk góa\u0302"),
            ]
        )
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("Non-canonical POJ tone placement in 'goà'", msgs)
        self.assertIn("Non-canonical POJ tone placement in 'chuí'", msgs)
        self.assertIn("Non-canonical POJ tone placement in 'gôan'", msgs)
        self.assertIn("Checked syllable 'pát'", msgs)
        self.assertIn("Checked syllable 'kòk'", msgs)
        self.assertIn("Multiple tone marks", msgs)

    def test_tone9_double_acute_passes(self) -> None:
        findings = self._run_8a(
            [
                ("0:10", "Kha̋ng-páng a̋ ő góa lâi"),
            ]
        )
        self.assertEqual([f.message for f in findings], [])

    def test_japanese_romaji_exempt_while_kpl_leaks_still_fail(self) -> None:
        clean_findings = self._run_8a(
            [
                ("0:10", "Ginza Yūrakuchō Ueno Tōkyō"),
                ("0:15", "Tsugaru Fukuoka Yokohama"),
            ]
        )
        self.assertEqual([f.message for f in clean_findings], [])

        leak_findings = self._run_8a(
            [
                ("0:10", "tsàu tshù kue"),
            ]
        )
        msgs = "\n".join(f.message for f in leak_findings)
        self.assertIn("tsàu", msgs)
        self.assertIn("tshù", msgs)
        self.assertIn("kue", msgs)


class TestCheck8bCorpusDiff(unittest.TestCase):
    def setUp(self) -> None:
        self.counts = {
            "mn̂g": 20,
            "mn̄g": 2,
            "chiân-thêng": 12,
            "chiân-têng": 1,
            "tha-hiong": 15,
            "thaⁿ-hiong": 1,
            "jî-hô": 10,
            "jî-hô͘": 1,
            "góa": 500,
            "lâi": 300,
        }
        self.index = audit_song.CorpusIndex(self.counts)

    def test_oov_rare_minimal_pairs_and_watchlist(self) -> None:
        parsed = {
            "lyric_lines": [
                {"line": 12, "text": "mn̄g chiân-têng thaⁿ-hiong jî-hô͘"},
                {"line": 13, "text": "lí sióng tio̍h-ê hō-hō sin-sû-chhì"},
            ]
        }
        findings = audit_song.check_8b_corpus(parsed, self.index)
        msgs = [f.message for f in findings]
        self.assertTrue(any("mn̄g" in m and "tone neighbor 'mn̂g'" in m for m in msgs))
        self.assertTrue(any("chiân-têng" in m and "aspiration neighbor 'chiân-thêng'" in m for m in msgs))
        self.assertTrue(any("thaⁿ-hiong" in m and "nasal neighbor 'tha-hiong'" in m for m in msgs))
        self.assertTrue(any("jî-hô͘" in m and "o/o͘ neighbor 'jî-hô'" in m for m in msgs))
        self.assertTrue(any("OOV word 'sin-sû-chhì'" in m for m in msgs))
        self.assertTrue(any("Watchlist minimal pair 'lí sióng'" in m for m in msgs))
        self.assertTrue(any("Watchlist minimal pair 'tio̍h-ê'" in m for m in msgs))
        self.assertTrue(any("Watchlist minimal pair 'hō-hō'" in m for m in msgs))


class TestCheck7Canary(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vocals_dir = Path(self.tmp.name) / "vocals"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_gaps_with_silent_vs_vocal_wav_and_no_stem(self) -> None:
        vid = "GapTest1234"
        sid = f"yt-{vid}"
        lines = [
            ("0:05", "Góa lâi chhiùⁿ"),
            ("0:40", "Lí khì thiaⁿ"),
        ]
        md = build_song_md(vid, lines, duration=100)
        syl = build_syllable_json(
            sid,
            vid,
            [
                ("Góa lâi chhiùⁿ", 5.0, 8.0, "audio-mms-nan-vocals", None),
                ("Lí khì thiaⁿ", 40.0, 44.0, "audio-mms-nan-vocals", None),
            ],
        )
        write_song_triplet(self.root, sid, vid, md, syl)
        _, parsed = audit_song.check_8a_hygiene(sid, self.root / "songs" / f"{sid}.md")

        # 1. No vocal stem -> WARN for both mid-song gap (35s > 25s) and outro gap (56s > 45s)
        f_none, _ = audit_song.check_7_canary(sid, self.root, parsed, vocals_dir=None)
        warns = [f for f in f_none if f.severity == "WARN"]
        self.assertEqual(len(warns), 2)

        # 2. Silent vocal WAV in gaps -> PASS (instrumental)
        wav_path = self.vocals_dir / sid / "vocals.wav"
        make_sine_wav(wav_path, duration_sec=100.0, active_intervals=[(5.0, 8.0), (40.0, 44.0)])
        f_silent, _ = audit_song.check_7_canary(sid, self.root, parsed, vocals_dir=self.vocals_dir)
        passes = [f for f in f_silent if f.severity == "PASS" and "instrumental" in f.message]
        self.assertEqual(len(passes), 2)
        self.assertFalse(any(f.severity == "FAIL" for f in f_silent))

        # 3. Active singing inside both gaps -> FAIL (unaligned vocals)
        make_sine_wav(
            wav_path,
            duration_sec=100.0,
            active_intervals=[(5.0, 8.0), (15.0, 22.0), (40.0, 44.0), (60.0, 70.0)],
        )
        f_vocal, _ = audit_song.check_7_canary(sid, self.root, parsed, vocals_dir=self.vocals_dir)
        fails = [f for f in f_vocal if f.severity == "FAIL" and "unaligned vocals" in f.message]
        self.assertEqual(len(fails), 2)

    def test_stretched_squeezed_and_onset_clusters(self) -> None:
        vid = "Canary12345"
        sid = f"yt-{vid}"
        lines = [
            ("0:01", "Góa lâi chhiùⁿ"),       # squeezed: dt=1.0s with 3 syllables
            ("0:02", "Lí khì thiaⁿ"),         # stretched: 10.0s span, no rest
            ("0:13", "Chòe-tīn kiâⁿ"),        # 8.5s span (part of 3-line >8s avg run)
            ("0:22", "Hō͘-sòaⁿ phah"),        # 8.5s span
            ("0:31", "Sim-lāi ū lí"),         # 8.5s span, onset cluster #3
        ]
        md = build_song_md(vid, lines, duration=60)
        syl = build_syllable_json(
            sid,
            vid,
            [
                ("Góa lâi chhiùⁿ", 1.0, 1.9, "audio-mms-nan-vocals", None),
                ("Lí khì thiaⁿ", 2.0, 12.0, "audio-mms-nan-vocals", None),
                ("Chòe-tīn kiâⁿ", 13.0, 21.5, "audio-onset-estimate", None),
                ("Hō͘-sòaⁿ phah", 22.0, 30.5, "audio-onset-estimate", None),
                ("Sim-lāi ū lí", 31.0, 39.5, "audio-onset-estimate", None),
            ],
        )
        write_song_triplet(self.root, sid, vid, md, syl)
        _, parsed = audit_song.check_8a_hygiene(sid, self.root / "songs" / f"{sid}.md")
        findings, meta = audit_song.check_7_canary(sid, self.root, parsed)
        canaries = {f.detail.get("canary") for f in findings}
        self.assertIn("squeezed_line", canaries)
        self.assertIn("stretched_line", canaries)
        self.assertIn("stretched_run", canaries)
        self.assertIn("onset_cluster", canaries)
        self.assertIn("onset_ratio", canaries)
        self.assertEqual(meta["sources_pct"]["audio-onset-estimate"], 60.0)

    def test_stretched_line_with_rest_is_exempt(self) -> None:
        vid = "RestTest123"
        sid = f"yt-{vid}"
        lines = [("0:02", "Góa lâi")]
        md = build_song_md(vid, lines, duration=30)
        syl = build_syllable_json(
            sid,
            vid,
            [("Góa lâi", 2.0, 12.5, "audio-mms-nan-vocals", [{"start": 3.0, "end": 6.0}])],
        )
        write_song_triplet(self.root, sid, vid, md, syl)
        _, parsed = audit_song.check_8a_hygiene(sid, self.root / "songs" / f"{sid}.md")
        findings, _ = audit_song.check_7_canary(sid, self.root, parsed)
        self.assertFalse(any(f.detail.get("canary") == "stretched_line" for f in findings))

    def test_syllable_smoothness_canaries_catch_crushed_tiny_and_clipped_ends(self) -> None:
        vid = "SmoothCan01"
        sid = f"yt-{vid}"
        lines = [
            ("0:01", "Kiâⁿ kòe lán ê"),
            ("0:05", "Góa lâi chhiùⁿ koa hō͘ lí thiaⁿ koh chài kóng chi̍t pái"),
        ]
        md = build_song_md(vid, lines, duration=30)
        # Line 1: 4 syllables crushed into 40 ms (10 ms each -> crushed_syllable_line + tiny_syllable_duration)
        # Line 2: 12 syllables with 30 ms stubs followed by 270 ms gaps (> 25% -> clipped_syllable_ends)
        l2_toks = [item for item, _ in st.tokens(lines[1][1])]
        l2_syls = [
            {"text": tok, "start": round(5.0 + i * 0.30, 3), "end": round(5.0 + i * 0.30 + 0.03, 3)}
            for i, tok in enumerate(l2_toks)
        ]
        syl = {
            "songId": sid,
            "videoId": vid,
            "mode": "syllable",
            "status": "draft",
            "lines": [
                {
                    "text": lines[0][1],
                    "source": "audio-onset-estimate",
                    "syllables": [
                        {"text": "Kiâⁿ", "start": 1.00, "end": 1.01},
                        {"text": "kòe", "start": 1.01, "end": 1.02},
                        {"text": "lán", "start": 1.02, "end": 1.03},
                        {"text": "ê", "start": 1.03, "end": 1.04},
                    ],
                },
                {
                    "text": lines[1][1],
                    "source": "audio-sofa-vocals",
                    "syllables": l2_syls,
                },
            ],
        }
        write_song_triplet(self.root, sid, vid, md, syl)
        _, parsed = audit_song.check_8a_hygiene(sid, self.root / "songs" / f"{sid}.md")
        findings, _ = audit_song.check_7_canary(sid, self.root, parsed)
        canaries = {f.detail.get("canary") for f in findings}
        self.assertIn("crushed_syllable_line", canaries)
        self.assertIn("tiny_syllable_duration", canaries)
        self.assertIn("clipped_syllable_ends", canaries)


class TestBatchDiffAndAlignHelpers(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, check=True)

        # Baseline song on main
        vid1 = "BaseSong001"
        sid1 = f"yt-{vid1}"
        md1 = build_song_md(vid1, [("0:05", "Góa lâi"), ("0:10", "Lí khì")], title="《舊歌》", artist="甲歌手", duration=40)
        syl1 = build_syllable_json(
            sid1,
            vid1,
            [
                ("Góa lâi", 5.0, 8.0, "audio-mms-nan-vocals", None),
                ("Lí khì", 10.0, 13.0, "audio-mms-nan-vocals", None),
            ],
        )
        write_song_triplet(self.repo, sid1, vid1, md1, syl1)
        (self.repo / "js").mkdir(exist_ok=True)
        (self.repo / "js" / "words.js").write_text("// ui\n", encoding="utf-8")
        (self.repo / "js" / "songs-catalog.js").write_text(
            "window.PEHOEJI_SONGS = [\n"
            "  { id: 'yt-BaseSong001', videoId: 'BaseSong001', title: '《舊歌》', artist: '甲歌手', duration: 40, wordTiming: true, syllableTiming: true, published: '2025-01-01' },\n"
            "];\n",
            encoding="utf-8",
        )
        rebuild_words_json_in(self.repo)
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "checkout", "-b", "feature"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _add_new_song(
        self,
        vid: str = "NewSong0002",
        title: str = "《新歌》",
        artist: str = "乙歌手",
        published: str = "2026-02-01",
        sort_descending: bool = True,
        rebuild_words: bool = True,
    ) -> str:
        sid = f"yt-{vid}"
        md = build_song_md(vid, [("0:05", "Góa lâi"), ("0:10", "Lí khì")], title=title, artist=artist, duration=40)
        syl = build_syllable_json(
            sid,
            vid,
            [
                ("Góa lâi", 5.0, 8.0, "audio-mms-nan-vocals", None),
                ("Lí khì", 10.0, 13.0, "audio-mms-nan-vocals", None),
            ],
        )
        write_song_triplet(self.repo, sid, vid, md, syl)
        entry_new = f"  {{ id: '{sid}', videoId: '{vid}', title: '{title}', artist: '{artist}', duration: 40, wordTiming: true, syllableTiming: true, published: '{published}' }},\n"
        entry_old = "  { id: 'yt-BaseSong001', videoId: 'BaseSong001', title: '《舊歌》', artist: '甲歌手', duration: 40, wordTiming: true, syllableTiming: true, published: '2025-01-01' },\n"
        rows = (entry_new + entry_old) if sort_descending else (entry_old + entry_new)
        (self.repo / "js" / "songs-catalog.js").write_text(
            f"window.PEHOEJI_SONGS = [\n{rows}];\n",
            encoding="utf-8",
        )
        if rebuild_words:
            rebuild_words_json_in(self.repo)
        return sid

    def test_valid_batch_diff_passes(self) -> None:
        sid = self._add_new_song()
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        findings, changed = audit_song.check_batch_diff(self.repo, "main")
        self.assertEqual(changed, [sid])
        self.assertFalse(any(f.severity == "FAIL" for f in findings), [f.message for f in findings])

    def test_batch_diff_catches_ui_touch_unsorted_dup_and_stale_words(self) -> None:
        self._add_new_song(title="《舊歌》", artist="甲歌手", published="2026-02-01", sort_descending=False, rebuild_words=False)
        (self.repo / "js" / "words.js").write_text("// modified ui\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        findings, _ = audit_song.check_batch_diff(self.repo, "main")
        msgs = "\n".join(f.message for f in findings if f.severity == "FAIL")
        self.assertIn("UI files modified: js/words.js", msgs)
        self.assertIn("Duplicate normalized (title, artist)", msgs)
        self.assertIn("not sorted descending", msgs)
        self.assertIn("SHA-256 mismatch", msgs)

    def test_verify_wav_alignment_and_non_identity(self) -> None:
        work = Path(self.tmp.name) / "wav_check"
        a_path = work / "audio.wav"
        v_path = work / "vocals.wav"
        make_sine_wav(a_path, 1.0, [(0.0, 1.0)], freq_hz=220.0, amplitude=0.3)
        make_sine_wav(v_path, 1.0, [(0.0, 1.0)], freq_hz=440.0, amplitude=0.2)
        info = audit_song.verify_wav_alignment_and_non_identity(a_path, v_path)
        self.assertEqual(info["samples"], 16000)

        # Identical copy must fail
        make_sine_wav(v_path, 1.0, [(0.0, 1.0)], freq_hz=220.0, amplitude=0.3)
        with self.assertRaises(ValueError):
            audit_song.verify_wav_alignment_and_non_identity(a_path, v_path)

        # Different sample count must fail
        make_sine_wav(v_path, 0.5, [(0.0, 0.5)], freq_hz=440.0, amplitude=0.2)
        with self.assertRaises(ValueError):
            audit_song.verify_wav_alignment_and_non_identity(a_path, v_path)

    def test_cli_exit_codes_and_json_output(self) -> None:
        sid = self._add_new_song(vid="Strict00001", title="《嚴格測試》", artist="丙歌手")
        # Introduce a WARN (watchlist token 'mn̄g')
        md_path = self.repo / "songs" / f"{sid}.md"
        md_text = md_path.read_text(encoding="utf-8").replace("Góa lâi", "Góa mn̄g")
        md_path.write_text(md_text, encoding="utf-8")
        syl = build_syllable_json(
            sid,
            "Strict00001",
            [
                ("Góa mn̄g", 5.0, 8.0, "audio-mms-nan-vocals", None),
                ("Lí khì", 10.0, 13.0, "audio-mms-nan-vocals", None),
            ],
        )
        st.write_json(self.repo / "songs-syllables" / f"{sid}.json", syl)
        st.write_json(self.repo / "songs-words" / f"{sid}.json", st.word_projection(syl))

        proc_normal = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts" / "audit_song.py"),
                "audit", sid, "--repo-root", str(self.repo), "--corpus-ref", "main", "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_normal.returncode, 0)
        payload = json.loads(proc_normal.stdout)
        self.assertEqual(payload["overall"], "WARN")

        proc_strict = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts" / "audit_song.py"),
                "audit", sid, "--repo-root", str(self.repo), "--corpus-ref", "main", "--strict",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_strict.returncode, 1)


class _FakeHTTPResponse:
    def __init__(self, body: str, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._data = body.encode("utf-8")
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._data

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _make_embed_html(
    *,
    status: str = "OK",
    playable_in_embed: bool | None = True,
    video_flags_playable: bool | None = True,
    reason: str | None = None,
    error_screen: dict | None = None,
    channel: str = "Test Channel",
    title: str = "Test Song",
) -> str:
    pps: dict = {"status": status}
    if playable_in_embed is not None:
        pps["playableInEmbed"] = playable_in_embed
    if reason is not None:
        pps["reason"] = reason
    if error_screen is not None:
        pps["errorScreen"] = error_screen
    epr: dict = {
        "previewPlayabilityStatus": pps,
        "embedPreview": {
            "thumbnailPreviewRenderer": {
                "title": {"runs": [{"text": title}]},
                "videoDetails": {
                    "embeddedPlayerOverlayVideoDetailsRenderer": {
                        "expandedRenderer": {
                            "embeddedPlayerOverlayVideoDetailsExpandedRenderer": {
                                "title": {"runs": [{"text": channel}]}
                            }
                        }
                    }
                },
            }
        },
    }
    if video_flags_playable is not None:
        epr["videoFlags"] = {"playableInEmbed": video_flags_playable}
    cfg = {"PLAYER_VARS": {"embedded_player_response": json.dumps(epr, ensure_ascii=False)}}
    return f"<html><script>ytcfg.set({json.dumps(cfg, ensure_ascii=False)});</script></html>"


def _make_watch_html(
    *,
    status: str = "OK",
    playable_in_embed: bool | None = True,
    reason: str | None = None,
    error_screen: dict | None = None,
    is_private: bool = False,
    channel: str = "Test Channel",
    title: str = "Test Song",
) -> str:
    ps: dict = {"status": status}
    if playable_in_embed is not None:
        ps["playableInEmbed"] = playable_in_embed
    if reason is not None:
        ps["reason"] = reason
    if error_screen is not None:
        ps["errorScreen"] = error_screen
    pr = {
        "playabilityStatus": ps,
        "videoDetails": {
            "title": title,
            "author": channel,
            "isPrivate": is_private,
        },
    }
    return f"<html><script>var ytInitialPlayerResponse = {json.dumps(pr, ensure_ascii=False)};</script></html>"


class TestCheckEmbed(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_embeddable_video_passes_and_sends_referer(self) -> None:
        seen_headers: list[dict[str, str]] = []

        def fake_opener(req, timeout=15.0):
            seen_headers.append(dict(req.header_items()))
            if "/embed/" in req.full_url:
                return _FakeHTTPResponse(_make_embed_html(status="OK", playable_in_embed=True))
            return _FakeHTTPResponse(_make_watch_html(status="OK", playable_in_embed=True))

        out_file = self.repo / "out" / "embed.json"
        with mock.patch("sys.stdout", new=io.StringIO()):
            code, payload = audit_song.run_check_embed(
                ["XaGs8W6MNpM"],
                repo_root=self.repo,
                workers=1,
                referer="https://koasu.poj.tw/",
                as_json=True,
                out_path=out_file,
                request_delay=0.0,
                sleep_fn=lambda _: None,
                opener=fake_opener,
            )
        self.assertEqual(code, 0)
        self.assertEqual(payload["overall"], "PASS")
        self.assertEqual(payload["counts"], {"total": 1, "pass": 1, "fail": 0, "warn": 0, "error": 0})
        self.assertEqual(payload["results"][0]["songId"], "yt-XaGs8W6MNpM")
        self.assertEqual(payload["results"][0]["videoId"], "XaGs8W6MNpM")
        self.assertTrue(payload["results"][0]["playableInEmbed"])
        self.assertEqual(len(seen_headers), 1)
        for hdrs in seen_headers:
            self.assertEqual(hdrs.get("Referer"), "https://koasu.poj.tw/")
            self.assertIn("Mozilla/5.0", hdrs.get("User-agent", ""))
        self.assertTrue(out_file.is_file())
        written = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(written["overall"], "PASS")

    def test_playable_in_embed_false_fails(self) -> None:
        def fake_opener(req, timeout=15.0):
            if "/embed/" in req.full_url:
                return _FakeHTTPResponse(
                    _make_embed_html(
                        status="UNPLAYABLE",
                        playable_in_embed=False,
                        video_flags_playable=False,
                        reason="Playback on other websites has been disabled by the video owner",
                    )
                )
            return _FakeHTTPResponse(
                _make_watch_html(
                    status="OK",
                    playable_in_embed=False,
                )
            )

        with mock.patch("sys.stdout", new=io.StringIO()):
            code, payload = audit_song.run_check_embed(
                ["yt-Blocked1234"],
                repo_root=self.repo,
                workers=1,
                request_delay=0.0,
                sleep_fn=lambda _: None,
                opener=fake_opener,
            )
        self.assertEqual(code, 1)
        self.assertEqual(payload["overall"], "FAIL")
        res = payload["results"][0]
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIs(res["playableInEmbed"], False)
        self.assertIn("Playback on other websites has been disabled", res["reason"])

    def test_embed_unplayable_or_login_required_fails_even_when_watch_ok(self) -> None:
        for embed_status, err_title in (
            ("UNPLAYABLE", "Video unavailable"),
            ("LOGIN_REQUIRED", "Sign in to confirm your age"),
        ):
            def fake_opener(req, timeout=15.0, _st=embed_status, _title=err_title):
                if "/embed/" in req.full_url:
                    return _FakeHTTPResponse(
                        _make_embed_html(
                            status=_st,
                            playable_in_embed=None,
                            video_flags_playable=None,
                            error_screen={
                                "playerErrorMessageRenderer": {
                                    "reason": {"simpleText": _title},
                                    "subreason": {"runs": [{"text": "Watch on YouTube"}]},
                                }
                            },
                        )
                    )
                return _FakeHTTPResponse(_make_watch_html(status="OK", playable_in_embed=True))

            with mock.patch("sys.stdout", new=io.StringIO()):
                code, payload = audit_song.run_check_embed(
                    ["EmbedFail01"],
                    repo_root=self.repo,
                    workers=1,
                    verify_watch=True,
                    request_delay=0.0,
                    sleep_fn=lambda _: None,
                    opener=fake_opener,
                )
            self.assertEqual(code, 1)
            res = payload["results"][0]
            self.assertEqual(res["verdict"], "FAIL")
            self.assertEqual(res["status"], embed_status)
            self.assertIn(err_title, res["reason"])

    def test_raw_videoid_and_yt_prefix_normalization_and_dedup(self) -> None:
        self.assertEqual(audit_song.normalize_embed_target("XaGs8W6MNpM"), ("yt-XaGs8W6MNpM", "XaGs8W6MNpM"))
        self.assertEqual(audit_song.normalize_embed_target("yt-XaGs8W6MNpM"), ("yt-XaGs8W6MNpM", "XaGs8W6MNpM"))
        with self.assertRaises(ValueError):
            audit_song.normalize_embed_target("too-short")

        resolved = audit_song.resolve_embed_targets(
            ["XaGs8W6MNpM", "yt-XaGs8W6MNpM", "bad_id"],
            repo_root=self.repo,
        )
        self.assertEqual(len(resolved), 2)
        self.assertEqual(resolved[0]["songId"], "yt-XaGs8W6MNpM")
        self.assertEqual(resolved[0]["videoId"], "XaGs8W6MNpM")
        self.assertTrue(resolved[1]["invalid"])

    def test_batch_diff_target_resolution(self) -> None:
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, check=True)
        (self.repo / "songs").mkdir()
        (self.repo / "songs" / "yt-BaseSong001.md").write_text("---\nvideoId: BaseSong001\n---\n", encoding="utf-8")
        (self.repo / "songs" / "yt-DelSong0002.md").write_text("---\nvideoId: DelSong0002\n---\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "base"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "checkout", "-b", "feat"], cwd=self.repo, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Add one song, modify one song, delete one song
        (self.repo / "songs" / "yt-Added000003.md").write_text("---\nvideoId: Added000003\n---\n", encoding="utf-8")
        (self.repo / "songs" / "yt-BaseSong001.md").write_text("---\nvideoId: BaseSong001\ntitle: X\n---\n", encoding="utf-8")
        (self.repo / "songs" / "yt-DelSong0002.md").unlink()
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)

        song_ids = audit_song.resolve_batch_diff_song_ids(self.repo, "main")
        self.assertEqual(song_ids, ["yt-Added000003", "yt-BaseSong001"])

    def test_transient_network_retry_recovers_and_exhausted_retries_error(self) -> None:
        # 1. Recovers after transient 429 and URLError
        attempts = {"embed": 0, "watch": 0}
        sleeps: list[float] = []

        def flaky_opener(req, timeout=15.0):
            if "/embed/" in req.full_url:
                attempts["embed"] += 1
                if attempts["embed"] == 1:
                    raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
                return _FakeHTTPResponse(_make_embed_html(status="OK", playable_in_embed=True))
            attempts["watch"] += 1
            if attempts["watch"] == 1:
                raise urllib.error.URLError("temporary reset")
            return _FakeHTTPResponse(_make_watch_html(status="OK", playable_in_embed=True))

        with mock.patch("sys.stdout", new=io.StringIO()):
            code, payload = audit_song.run_check_embed(
                ["RetryPass01"],
                repo_root=self.repo,
                workers=1,
                verify_watch=True,
                max_retries=2,
                backoff_base=0.5,
                request_delay=0.0,
                sleep_fn=sleeps.append,
                opener=flaky_opener,
            )
        self.assertEqual(code, 0)
        self.assertEqual(payload["results"][0]["verdict"], "PASS")
        self.assertEqual(attempts, {"embed": 2, "watch": 2})
        self.assertEqual(len(sleeps), 2)

        # 2. Persistent network failure must report ERROR and non-zero exit code (never PASS)
        def always_fail_opener(req, timeout=15.0):
            raise urllib.error.URLError("connection refused")

        with mock.patch("sys.stdout", new=io.StringIO()):
            code_err, payload_err = audit_song.run_check_embed(
                ["NetFail0001"],
                repo_root=self.repo,
                workers=1,
                max_retries=2,
                backoff_base=0.1,
                request_delay=0.0,
                sleep_fn=lambda _: None,
                opener=always_fail_opener,
            )
        self.assertEqual(code_err, 1)
        self.assertEqual(payload_err["overall"], "ERROR")
        self.assertEqual(payload_err["results"][0]["verdict"], "ERROR")
        self.assertIn("connection refused", payload_err["results"][0]["reason"])

    def test_audit_check_embed_flag_default_offline_and_enabled_runs_3b(self) -> None:
        vid = "AuditEmb001"
        sid = f"yt-{vid}"
        md = build_song_md(vid, [("0:05", "Góa lâi"), ("0:10", "Lí khì")], duration=30)
        syl = build_syllable_json(
            sid,
            vid,
            [
                ("Góa lâi", 5.0, 8.0, "audio-mms-nan-vocals", None),
                ("Lí khì", 10.0, 13.0, "audio-mms-nan-vocals", None),
            ],
        )
        write_song_triplet(self.repo, sid, vid, md, syl)
        corpus = audit_song.CorpusIndex({"góa": 10, "lâi": 10, "lí": 10, "khì": 10})

        # Default (check_embed=False): zero network calls
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network must not be called")):
            res_offline = audit_song.audit_song(sid, self.repo, corpus)
        self.assertEqual(res_offline["status"], "PASS")
        self.assertFalse(any(f["check"] == "3b" for f in res_offline["findings"]))

        # Enabled (check_embed=True) with blocked video -> Check 3b FAIL
        def blocked_opener(req, timeout=15.0):
            if "/embed/" in req.full_url:
                return _FakeHTTPResponse(_make_embed_html(status="UNPLAYABLE", playable_in_embed=False, reason="Embedding disabled"))
            return _FakeHTTPResponse(_make_watch_html(status="OK", playable_in_embed=False))

        res_online = audit_song.audit_song(
            sid,
            self.repo,
            corpus,
            check_embed=True,
            embed_opener=blocked_opener,
        )
        self.assertEqual(res_online["status"], "FAIL")
        f3b = [f for f in res_online["findings"] if f["check"] == "3b"]
        self.assertEqual(len(f3b), 1)
        self.assertEqual(f3b[0]["severity"], "FAIL")


if __name__ == "__main__":
    unittest.main()
