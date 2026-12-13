#!/usr/bin/env python3
"""Audit Taigi POJ song files, timing canaries, batch diffs, and run sequential alignment."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import wave
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_words  # noqa: E402
import syllable_timecodes as st  # noqa: E402

# Combining marks used in POJ tone notation (NFD).
TONE_MARKS = {
    "\u0301": 2,  # acute
    "\u0300": 3,  # grave
    "\u0302": 5,  # circumflex
    "\u030c": 6,  # caron (rare)
    "\u0304": 7,  # macron
    "\u030d": 8,  # vertical line above
    "\u0306": 9,  # breve (rare)
    "\u030b": 9,  # double acute (tone 9, e.g. kha̋ng-páng)
}
DOT_ABOVE_RIGHT = "\u0358"
SUPERSCRIPT_N = "\u207f"
ALLOWED_COMBINING = set(TONE_MARKS) | {DOT_ABOVE_RIGHT}

CJK_KANA_RE = re.compile(
    r"[\u3040-\u309f\u30a0-\u30ff\u3100-\u312f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff65-\uff9f]"
)
KTV_CREDIT_RE = re.compile(r"(?:作詞|作曲|編曲|主唱|原唱|監製|詞|曲|(?:男|女|合)\s*[：:])")
CHORD_RE = re.compile(
    r"(?:\[[A-G][#b]?(?:m|maj|min|dim|aug|sus)?[24679]?(?:/[A-G][#b]?)?\]"
    r"|\([A-G][#b]?(?:m|maj|min|dim|aug|sus)?[24679]?(?:/[A-G][#b]?)?\)"
    r"|(?<![A-Za-z])[A-G][#b](?:m|maj|min|dim|aug|sus)?[24679]?(?![A-Za-z])"
    r"|(?<![A-Za-z])[A-G](?:maj|min|dim|aug|sus)[24679]?(?![A-Za-z])"
    r"|(?<![A-Za-z])[A-G]m?[24679](?![A-Za-z])"
    r"|(?<![A-Za-z])[A-G][#b]?m?/[A-G][#b]?(?![A-Za-z]))"
)

LYRIC_TAG_RE = re.compile(r"^\[(\d{1,2}):(\d{2})\] (.+)$")
ANY_BRACKET_LINE_RE = re.compile(r"^\[[^\]]*\]")

# Brief English loanwords commonly sung in Taigi songs that should not trip KPL rules.
ENGLISH_LOANWORDS = {
    "baby", "blue", "bye", "cool", "darling", "dear", "feeling", "forever",
    "good", "goodbye", "happy", "hello", "hey", "honey", "i", "in", "is",
    "it", "just", "kiss", "lady", "let", "like", "lonely", "look", "love",
    "lover", "mama", "miss", "money", "moon", "morning", "my", "night",
    "no", "oh", "ok", "okay", "one", "only", "party", "please", "queen",
    "rock", "rocking", "rolling", "say", "sing", "singing", "slow", "so",
    "somebody", "something", "sorry", "star", "stay", "stop", "story",
    "summer", "sweet", "thank", "that", "the", "this", "time", "to",
    "today", "together", "tokyo", "tonight", "too", "true", "two", "up",
    "waiting", "want", "way", "we", "with", "woman", "yeah", "yes", "you",
    "young", "your",
}

# Brief Japanese romaji place names / loanwords permitted in Taigi songs.
JAPANESE_LOANWORDS = {
    "arigatō", "asakusa", "densha", "fukuoka", "furusato", "ginza",
    "hokkaidō", "kamisama", "kanpai", "kimono", "kōbe", "kyōto",
    "nagasaki", "nagoya", "namida", "okinawa", "onsen", "ōsaka",
    "otoko", "ramen", "sakura", "sapporo", "sayonara", "shibuya",
    "shinjuku", "sushi", "tōkyō", "tsugaru", "ueno", "yokohama",
    "yūrakuchō",
}
NON_POJ_LATIN_RE = re.compile(r"[dfqrvwxyz]")

# Empirical minimal-pair watchlist (single words and space-separated bigrams).
MINIMAL_PAIR_WATCHLIST: dict[str, str] = {
    "mn̄g": "verify mn̂g (門 door, tone 5) vs mn̄g (問 ask, tone 7)",
    "òaⁿ": "verify ōaⁿ (換 exchange, tone 7) vs òaⁿ (晏 late, tone 3)",
    "chàu": "verify cháu (走 run/leave, tone 2) vs chàu (灶 stove, tone 3)",
    "lán-siá": "verify lân-siá (難捨, tone 5) vs lán (咱, tone 2)",
    "jî-hô͘": "verify jî-hô / jû-hô (如何, plain o) vs o͘",
    "chiân-têng": "verify chiân-thêng (前程, aspirated thêng)",
    "choh-hóe": "verify chò-hóe (作伙, tone 3) vs choh (作穡)",
    "pang-bōe-kì": "verify pàng-bōe-kì (放袂記, tone 3 pàng)",
    "bòe": "verify bōe (袂, tone 7) vs bòe",
    "thaⁿ-hiong": "verify tha-hiong (他鄉, non-nasal tha)",
    "bán-hōe": "verify bán-hôe (挽回, tone 5 hôe) vs hōe (會, tone 7)",
    "siūⁿ-khì": "verify siū-khì (受氣 angry) vs siūⁿ (想)",
    "teng-thâu": "verify têng-thâu (重頭, tone 5 têng)",
    "tāng": "verify tng / tong (當 when, tone 1) vs tāng (重 heavy, tone 7)",
    "gōa": "verify góa (我 pronoun) vs gōa (外/偌, valid in thang-gōa / gōa hn̄g)",
    "iú": "verify ū (有 vernacular) vs literary iú",
    "àm-bîn": "verify àm-mî (暗暝 night) vs bîn (眠)",
    "lí sióng": "verify lí-sióng (理想, missing compound hyphen)",
    "tio̍h-ê": "verify tio̍h--ê (著--的, double-hyphen enclitic)",
    "hō-hō": "verify hong-hong-hō͘-hō͘ (風風雨雨, hō͘ requires o͘)",
}

UI_FILES = ("js/words.js", "js/editor.js", "editor.html", "css/style.css")


@dataclass
class Finding:
    check: str
    severity: str  # "FAIL", "WARN", "PASS"
    message: str
    line: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "check": self.check,
            "severity": self.severity,
            "message": self.message,
        }
        if self.line is not None:
            out["line"] = self.line
        if self.detail:
            out["detail"] = self.detail
        return out


# ---------------------------------------------------------------------------
# Song Markdown parsing
# ---------------------------------------------------------------------------

def parse_front_matter(text: str) -> tuple[dict[str, str], str, int]:
    """Return (front_matter_dict, body_text, body_start_line_1based)."""
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)", text)
    if not match:
        return {}, text, 1
    fm: dict[str, str] = {}
    for raw in match.group(1).splitlines():
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*?)\s*$", raw)
        if m:
            fm[m.group(1)] = m.group(2)
    body_start_line = text[: match.end()].count("\n") + 1
    return fm, text[match.end() :], body_start_line


def parse_song_markdown(path: Path) -> dict[str, Any]:
    raw_text = path.read_text(encoding="utf-8")
    fm, body, body_start = parse_front_matter(raw_text)
    lyric_lines: list[dict[str, Any]] = []
    malformed_lines: list[tuple[int, str]] = []

    for offset, raw in enumerate(body.splitlines()):
        lineno = body_start + offset
        stripped = raw.strip()
        if not stripped:
            continue
        m = LYRIC_TAG_RE.match(stripped)
        if m:
            minutes, seconds, content = int(m.group(1)), int(m.group(2)), m.group(3)
            lyric_lines.append(
                {
                    "line": lineno,
                    "tag": f"[{m.group(1)}:{m.group(2)}]",
                    "minutes": minutes,
                    "seconds": seconds,
                    "time": minutes * 60 + seconds,
                    "text": content,
                }
            )
        elif ANY_BRACKET_LINE_RE.match(stripped):
            malformed_lines.append((lineno, stripped))

    return {
        "raw_text": raw_text,
        "front_matter": fm,
        "lyric_lines": lyric_lines,
        "malformed_lines": malformed_lines,
    }


# ---------------------------------------------------------------------------
# Check 8a — Mechanical POJ hygiene
# ---------------------------------------------------------------------------

def _expected_poj_tone_target(base_syllable: str) -> int | None:
    """Return the index in base_syllable (lowercase, tone-stripped, without ⁿ) that takes the tone mark.

    Canonical POJ rules:
    - Single vowel -> that vowel.
    - Two vowels:
      - oa / oe followed by consonant coda (n, t, k, h, m, p, ng) -> second vowel (a / e).
      - oa / oe open (or nasalized with ⁿ only) -> first vowel (o).
      - ai / au / ei / eu / oi -> first vowel.
      - ia / ie / io / iu -> second vowel.
      - ui -> first vowel (u).
    - Three vowels (oai / iau / etc.) -> middle vowel.
    - No vowels: syllabic 'm' -> 'm'; syllabic 'ng' -> 'n'.
    """
    vowels = [(i, ch) for i, ch in enumerate(base_syllable) if ch in "aeiou"]
    if not vowels:
        if "ng" in base_syllable:
            return base_syllable.index("ng")
        if "m" in base_syllable:
            return base_syllable.index("m")
        return None
    if len(vowels) == 1:
        return vowels[0][0]
    if len(vowels) >= 3:
        return vowels[1][0]

    # Exactly 2 vowels
    (i1, v1), (i2, v2) = vowels
    pair = v1 + v2
    trailing = base_syllable[i2 + 1 :]
    if pair in {"oa", "oe"}:
        return i2 if trailing else i1
    if pair in {"ia", "ie", "io", "iu"}:
        return i2
    # ai, au, ui, ei, eu, oi, etc.
    return i1


def _strip_word_punct(token: str) -> str:
    return token.strip(build_words.STRIP)


def _is_english_loanword(word_lower: str) -> bool:
    if any(ch in TONE_MARKS or ch == DOT_ABOVE_RIGHT for ch in unicodedata.normalize("NFD", word_lower)):
        return False
    if SUPERSCRIPT_N in word_lower:
        return False
    clean = word_lower.strip("'")
    if clean in ENGLISH_LOANWORDS:
        return True
    # Common English contractions
    if "'" in clean and clean.split("'", 1)[0] in ENGLISH_LOANWORDS:
        return True
    return False


def _is_loanword_or_romaji(word_lower: str) -> bool:
    """Return True for brief English loanwords or Japanese romaji place names/loanwords."""
    if _is_english_loanword(word_lower):
        return True
    clean = unicodedata.normalize("NFC", word_lower.strip("'"))
    if clean in JAPANESE_LOANWORDS:
        return True
    if SUPERSCRIPT_N in clean:
        return False
    nfd = unicodedata.normalize("NFD", clean)
    if DOT_ABOVE_RIGHT in nfd:
        return False
    # Allow only Hepburn macrons (\u0304) as combining marks on non-POJ-inventory tokens
    combining = [ch for ch in nfd if unicodedata.category(ch) == "Mn"]
    if any(ch != "\u0304" for ch in combining):
        return False
    base = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return bool(NON_POJ_LATIN_RE.search(base))


def check_poj_syllable(syllable: str, line_no: int) -> list[Finding]:
    """Validate a single POJ syllable for KPL leaks, diacritics, tone placement, and checked finals."""
    findings: list[Finding] = []
    if not syllable:
        return findings

    if "\u0131" in syllable:
        findings.append(
            Finding("8a", "FAIL", f"Dotless 'ı' (U+0131) in syllable {syllable!r}", line=line_no)
        )

    nfd = unicodedata.normalize("NFD", syllable)
    nfd_lower = nfd.lower()

    # Check combining marks and tone count
    tone_positions: list[tuple[int, str, int]] = []
    base_chars: list[str] = []
    dot_positions: list[int] = []
    stray_marks: list[str] = []

    for ch in nfd_lower:
        if unicodedata.category(ch) == "Mn":
            if ch in TONE_MARKS:
                tone_positions.append((len(base_chars) - 1, ch, TONE_MARKS[ch]))
            elif ch == DOT_ABOVE_RIGHT:
                dot_positions.append(len(base_chars) - 1)
            else:
                stray_marks.append(ch)
        else:
            base_chars.append(ch)

    base_with_nasal = "".join(base_chars)
    base_no_nasal = base_with_nasal.replace(SUPERSCRIPT_N, "")

    if stray_marks:
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"Non-POJ combining mark in syllable {syllable!r}",
                line=line_no,
            )
        )

    if len(tone_positions) > 1:
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"Multiple tone marks ({len(tone_positions)}) in syllable {syllable!r}",
                line=line_no,
            )
        )

    # Check U+0358 only on 'o'
    for idx in dot_positions:
        if idx < 0 or idx >= len(base_chars) or base_chars[idx] != "o":
            findings.append(
                Finding(
                    "8a",
                    "FAIL",
                    f"Combining dot U+0358 must attach to 'o' in {syllable!r}",
                    line=line_no,
                )
            )

    # Check superscript ⁿ placement (only at syllable coda: -Vⁿ, -Vⁿh, or -Vhⁿ)
    if SUPERSCRIPT_N in base_with_nasal:
        if not re.search(r"[aeiou](?:ⁿh?|hⁿ)$", base_with_nasal):
            findings.append(
                Finding(
                    "8a",
                    "FAIL",
                    f"Misplaced nasal superscript ⁿ in syllable {syllable!r}",
                    line=line_no,
                )
            )

    # KPL / Tâi-lô leaks (on diacritic-stripped lowercase syllable)
    if re.match(r"^tsh?", base_no_nasal):
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"KPL/Tâi-lô onset 'ts'/'tsh' leak in {syllable!r} (use ch/chh)",
                line=line_no,
            )
        )
    if "oo" in base_no_nasal:
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"KPL/Tâi-lô 'oo' leak in {syllable!r} (use o͘ with U+0358)",
                line=line_no,
            )
        )
    if re.search(r"[aeiou]nn(?:[ptkh])?$", base_no_nasal):
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"KPL/Tâi-lô '-nn' nasal leak in {syllable!r} (use superscript ⁿ)",
                line=line_no,
            )
        )
    if re.search(r"(?:^|[^aeiou])i(?:k|ng)$", base_no_nasal):
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"KPL/Tâi-lô '-ik'/'-ing' leak in {syllable!r} (use -ek/-eng)",
                line=line_no,
            )
        )
    if "ua" in base_no_nasal or "ue" in base_no_nasal:
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"KPL/Tâi-lô 'ua'/'ue' leak in {syllable!r} (use oa/oe)",
                line=line_no,
            )
        )

    # Checked finals -p/-t/-k/-h carry only tones 4 (unmarked) or 8 (U+030D)
    if re.search(r"[ptkh]$", base_no_nasal) and tone_positions:
        for _, _, tone_num in tone_positions:
            if tone_num != 8:
                findings.append(
                    Finding(
                        "8a",
                        "FAIL",
                        f"Checked syllable {syllable!r} has tone {tone_num} (only tone 4 or 8 allowed)",
                        line=line_no,
                    )
                )

    # Canonical POJ tone placement
    if len(tone_positions) == 1:
        actual_idx_with_nasal = tone_positions[0][0]
        # Map index in base_with_nasal to index in base_no_nasal
        if 0 <= actual_idx_with_nasal < len(base_chars) and base_chars[actual_idx_with_nasal] != SUPERSCRIPT_N:
            actual_idx = len("".join(base_chars[:actual_idx_with_nasal]).replace(SUPERSCRIPT_N, ""))
        else:
            actual_idx = -1
        expected_idx = _expected_poj_tone_target(base_no_nasal)
        if expected_idx is not None and actual_idx != expected_idx:
            findings.append(
                Finding(
                    "8a",
                    "FAIL",
                    f"Non-canonical POJ tone placement in {syllable!r} (expected tone on '{base_no_nasal[expected_idx]}')",
                    line=line_no,
                )
            )

    return findings


def check_8a_hygiene(song_id: str, song_path: Path) -> tuple[list[Finding], dict[str, Any]]:
    parsed = parse_song_markdown(song_path)
    findings: list[Finding] = []
    raw_text: str = parsed["raw_text"]
    fm: dict[str, str] = parsed["front_matter"]
    lyric_lines: list[dict[str, Any]] = parsed["lyric_lines"]
    malformed_lines: list[tuple[int, str]] = parsed["malformed_lines"]

    # 1. NFC normalization
    if raw_text != unicodedata.normalize("NFC", raw_text):
        bad_lines = [
            i
            for i, line in enumerate(raw_text.splitlines(), 1)
            if line != unicodedata.normalize("NFC", line)
        ]
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"File is not Unicode NFC normalized (lines: {bad_lines[:5]})",
                line=bad_lines[0] if bad_lines else None,
            )
        )

    # 2. Front matter videoId & duration
    video_id = fm.get("videoId", "").strip()
    if not video_id or song_id != f"yt-{video_id}":
        findings.append(
            Finding(
                "8a",
                "FAIL",
                f"Front matter videoId {video_id!r} does not match song ID {song_id!r}",
            )
        )

    duration_raw = fm.get("duration", "").strip()
    duration: int | None = None
    if not re.fullmatch(r"\d+", duration_raw) or int(duration_raw) <= 0:
        findings.append(
            Finding("8a", "FAIL", f"Invalid or missing integer duration in front matter: {duration_raw!r}")
        )
    else:
        duration = int(duration_raw)

    # 3. Malformed timestamp lines & monotonic timestamps
    for lineno, text in malformed_lines:
        findings.append(
            Finding("8a", "FAIL", f"Malformed timestamp line: {text!r}", line=lineno)
        )

    if not lyric_lines:
        findings.append(Finding("8a", "FAIL", "No [M:SS] lyric lines found"))

    prev_time = -1
    for entry in lyric_lines:
        lineno = entry["line"]
        if entry["seconds"] >= 60:
            findings.append(
                Finding("8a", "FAIL", f"Invalid seconds in timestamp {entry['tag']}", line=lineno)
            )
        if entry["time"] < prev_time:
            findings.append(
                Finding(
                    "8a",
                    "FAIL",
                    f"Non-monotonic timestamp {entry['tag']} ({entry['time']}s < {prev_time}s)",
                    line=lineno,
                )
            )
        prev_time = entry["time"]

        text = entry["text"]
        if KTV_CREDIT_RE.search(text):
            findings.append(
                Finding("8a", "FAIL", f"KTV credit/speaker marker in lyric line: {text!r}", line=lineno)
            )
        if CJK_KANA_RE.search(text):
            findings.append(
                Finding("8a", "FAIL", f"Hanji/CJK/kana character in lyric line: {text!r}", line=lineno)
            )
        if re.search(r"\d", text):
            findings.append(
                Finding("8a", "FAIL", f"Digit outside [M:SS] in lyric line: {text!r}", line=lineno)
            )
        if CHORD_RE.search(text):
            findings.append(
                Finding("8a", "FAIL", f"Chord marking in lyric line: {text!r}", line=lineno)
            )

        # Check syllables
        for raw_word in text.split():
            word = _strip_word_punct(raw_word)
            if not word:
                continue
            word_lower = unicodedata.normalize("NFC", word.lower())
            if _is_loanword_or_romaji(word_lower):
                continue
            for syl in re.split(r"-+", word):
                syl_clean = _strip_word_punct(syl)
                if not syl_clean:
                    continue
                if _is_loanword_or_romaji(unicodedata.normalize("NFC", syl_clean.lower())):
                    continue
                findings.extend(check_poj_syllable(syl_clean, lineno))

    parsed["duration"] = duration
    return findings, parsed


# ---------------------------------------------------------------------------
# Check 8b — corpus-diff & minimal-pair homophone check
# ---------------------------------------------------------------------------

def load_corpus_counts(repo_root: Path, corpus_ref: str | None) -> tuple[dict[str, int], str]:
    """Load baseline word counts from git ref `corpus_ref:data/words.json`, falling back to local."""
    if corpus_ref:
        try:
            out = subprocess.check_output(
                ["git", "show", f"{corpus_ref}:data/words.json"],
                cwd=str(repo_root),
                stderr=subprocess.DEVNULL,
                text=True,
            )
            data = json.loads(out)
            counts = {
                unicodedata.normalize("NFC", item["word"].lower()): int(item["count"])
                for item in data.get("words", [])
            }
            return counts, f"{corpus_ref}:data/words.json"
        except (subprocess.SubprocessError, json.JSONDecodeError, KeyError, OSError):
            pass

    local_path = repo_root / "data" / "words.json"
    if local_path.exists():
        data = json.loads(local_path.read_text(encoding="utf-8"))
        counts = {
            unicodedata.normalize("NFC", item["word"].lower()): int(item["count"])
            for item in data.get("words", [])
        }
        return counts, str(local_path)
    return {}, "none"


def _syllable_features(syl: str) -> dict[str, Any]:
    nfd = unicodedata.normalize("NFD", syl.lower())
    tones = "".join(ch for ch in nfd if ch in TONE_MARKS)
    has_dot = DOT_ABOVE_RIGHT in nfd
    has_nasal = SUPERSCRIPT_N in nfd
    base = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").replace(SUPERSCRIPT_N, "")
    # Canonicalize aspiration in onset: chh->ch, ph->p, th->t, kh->k
    if base.startswith("chh"):
        unaspirated = "ch" + base[3:]
        aspirated = True
    elif base.startswith(("ph", "th", "kh")):
        unaspirated = base[0] + base[2:]
        aspirated = True
    else:
        unaspirated = base
        aspirated = False
    return {
        "raw": unicodedata.normalize("NFC", syl.lower()),
        "base": base,
        "unaspirated": unaspirated,
        "aspirated": aspirated,
        "tones": tones,
        "has_dot": has_dot,
        "has_nasal": has_nasal,
    }


def _syllable_relation(s1: dict[str, Any], s2: dict[str, Any]) -> str | None:
    if s1["raw"] == s2["raw"]:
        return None
    if s1["unaspirated"] != s2["unaspirated"]:
        return None
    diffs: list[str] = []
    if s1["tones"] != s2["tones"]:
        diffs.append("tone")
    if s1["aspirated"] != s2["aspirated"]:
        diffs.append("aspiration")
    if s1["has_nasal"] != s2["has_nasal"]:
        diffs.append("nasal")
    if s1["has_dot"] != s2["has_dot"]:
        diffs.append("o/o͘")
    if not diffs:
        return None
    # Single-feature minimal pair, or a single non-tone feature accompanied by tone difference
    if len(diffs) == 1:
        return diffs[0]
    if len(diffs) == 2 and "tone" in diffs:
        other = [d for d in diffs if d != "tone"][0]
        return f"{other}+tone"
    return None


class CorpusIndex:
    """Fast lookup for minimal-pair neighbors in the baseline corpus."""

    def __init__(self, word_counts: dict[str, int], min_neighbor_count: int = 5):
        self.word_counts = word_counts
        self.min_neighbor_count = min_neighbor_count
        # Map (syllable_count, tuple_of_unaspirated_bases) -> list[(word, count, features)]
        self._by_skeleton: dict[tuple[str, ...], list[tuple[str, int, list[dict[str, Any]]]]] = defaultdict(list)
        for word, count in word_counts.items():
            if count < min_neighbor_count:
                continue
            parts = [p for p in re.split(r"-+", word) if p]
            if not parts:
                continue
            feats = [_syllable_features(p) for p in parts]
            key = tuple(f["unaspirated"] for f in feats)
            self._by_skeleton[key].append((word, count, feats))

    def find_minimal_pair_neighbors(self, word: str) -> list[dict[str, Any]]:
        parts = [p for p in re.split(r"-+", word.lower()) if p]
        if not parts:
            return []
        feats = [_syllable_features(p) for p in parts]
        key = tuple(f["unaspirated"] for f in feats)
        candidates = self._by_skeleton.get(key, [])
        neighbors: list[dict[str, Any]] = []
        for cand_word, cand_count, cand_feats in candidates:
            if cand_word == word.lower():
                continue
            rels: list[str] = []
            mismatch = False
            for f1, f2 in zip(feats, cand_feats):
                if f1["raw"] == f2["raw"]:
                    continue
                rel = _syllable_relation(f1, f2)
                if rel is None:
                    mismatch = True
                    break
                rels.append(rel)
            if not mismatch and len(rels) == 1:
                neighbors.append({"word": cand_word, "count": cand_count, "relation": rels[0]})
        neighbors.sort(key=lambda item: (-item["count"], item["word"]))
        return neighbors


def check_8b_corpus(parsed: dict[str, Any], corpus_index: CorpusIndex) -> list[Finding]:
    findings: list[Finding] = []
    seen_oov: set[str] = set()
    seen_rare: set[str] = set()
    seen_watchlist: set[str] = set()

    for entry in parsed["lyric_lines"]:
        lineno = entry["line"]
        tokens = build_words.segment(entry["text"])

        # Check bigrams on watchlist (e.g. "lí sióng")
        for i in range(len(tokens) - 1):
            bigram = f"{tokens[i]} {tokens[i + 1]}"
            if bigram in MINIMAL_PAIR_WATCHLIST and bigram not in seen_watchlist:
                seen_watchlist.add(bigram)
                findings.append(
                    Finding(
                        "8b",
                        "WARN",
                        f"Watchlist minimal pair {bigram!r}: {MINIMAL_PAIR_WATCHLIST[bigram]}",
                        line=lineno,
                        detail={"kind": "watchlist", "token": bigram},
                    )
                )

        for tok in tokens:
            if tok in MINIMAL_PAIR_WATCHLIST and tok not in seen_watchlist:
                seen_watchlist.add(tok)
                findings.append(
                    Finding(
                        "8b",
                        "WARN",
                        f"Watchlist minimal pair {tok!r}: {MINIMAL_PAIR_WATCHLIST[tok]}",
                        line=lineno,
                        detail={"kind": "watchlist", "token": tok},
                    )
                )

            if not corpus_index.word_counts:
                continue

            count = corpus_index.word_counts.get(tok, 0)
            if count == 0:
                if tok not in seen_oov:
                    seen_oov.add(tok)
                    neighbors = corpus_index.find_minimal_pair_neighbors(tok)
                    detail: dict[str, Any] = {"kind": "oov", "token": tok, "count": 0}
                    if neighbors:
                        top = neighbors[0]
                        detail["neighbors"] = neighbors[:3]
                        msg = (
                            f"OOV word {tok!r} (count=0); {top['relation']} neighbor "
                            f"{top['word']!r} (count={top['count']})"
                        )
                    else:
                        msg = f"OOV word {tok!r} (count=0)"
                    findings.append(Finding("8b", "WARN", msg, line=lineno, detail=detail))
            elif count <= 2:
                if tok not in seen_rare:
                    neighbors = corpus_index.find_minimal_pair_neighbors(tok)
                    if neighbors:
                        seen_rare.add(tok)
                        top = neighbors[0]
                        findings.append(
                            Finding(
                                "8b",
                                "WARN",
                                f"Rare minimal pair {tok!r} (count={count}) near {top['relation']} "
                                f"neighbor {top['word']!r} (count={top['count']})",
                                line=lineno,
                                detail={
                                    "kind": "rare_minimal_pair",
                                    "token": tok,
                                    "count": count,
                                    "neighbors": neighbors[:3],
                                },
                            )
                        )

    return findings


# ---------------------------------------------------------------------------
# Check 7 — 4-point canary & vocal-gap check
# ---------------------------------------------------------------------------

def find_vocals_wav(vocals_dir: Path | None, song_id: str) -> Path | None:
    if vocals_dir is None:
        return None
    candidates = [
        vocals_dir / song_id / "vocals.wav",
        vocals_dir / f"{song_id}.wav",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def analyze_vocal_gap(
    wav_path: Path,
    start_sec: float,
    end_sec: float,
    *,
    frame_ms: float = 50.0,
    rms_threshold: float = 0.018,
    min_voiced_frames: int = 10,
) -> dict[str, Any]:
    """Measure 50 ms frame RMS & voicing activity in [start_sec, end_sec] using stdlib wave."""
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        nchannels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        nframes = wf.getnframes()
        if sampwidth != 2:
            raise ValueError(f"Expected 16-bit PCM WAV, got sampwidth={sampwidth}: {wav_path}")

        start_frame = max(0, min(nframes, int(round(start_sec * sr))))
        end_frame = max(start_frame, min(nframes, int(round(end_sec * sr))))
        if end_frame <= start_frame:
            return {"has_vocals": False, "active_frames": 0, "max_rms": 0.0, "total_frames": 0}

        wf.setpos(start_frame)
        raw = wf.readframes(end_frame - start_frame)

    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder == "big":
        samples.byteswap()

    if nchannels > 1:
        # Downmix to mono by taking channel 0
        samples = samples[::nchannels]

    step = max(1, int(round(sr * frame_ms / 1000.0)))
    total_frames = len(samples) // step
    active_frames = 0
    max_consecutive = 0
    current_run = 0
    max_rms = 0.0

    for idx in range(total_frames):
        chunk = samples[idx * step : (idx + 1) * step]
        if not chunk:
            continue
        sq_sum = 0.0
        zero_crossings = 0
        prev = chunk[0]
        for s in chunk:
            norm = s / 32768.0
            sq_sum += norm * norm
            if (s >= 0) != (prev >= 0):
                zero_crossings += 1
            prev = s
        rms = math.sqrt(sq_sum / len(chunk))
        if rms > max_rms:
            max_rms = rms
        zcr = zero_crossings / len(chunk)
        # Voiced singing has sufficient RMS and moderate zero-crossing rate
        if rms >= rms_threshold and zcr <= 0.35:
            active_frames += 1
            current_run += 1
            if current_run > max_consecutive:
                max_consecutive = current_run
        else:
            current_run = 0

    has_vocals = active_frames >= min_voiced_frames or max_consecutive >= max(6, min_voiced_frames // 2)
    return {
        "has_vocals": has_vocals,
        "active_frames": active_frames,
        "max_consecutive_frames": max_consecutive,
        "max_rms": round(max_rms, 5),
        "total_frames": total_frames,
    }


def check_7_canary(
    song_id: str,
    repo_root: Path,
    parsed: dict[str, Any],
    vocals_dir: Path | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    lyric_lines = parsed["lyric_lines"]
    duration = parsed.get("duration")
    video_id = parsed["front_matter"].get("videoId", "").strip()

    syllable_path = repo_root / "songs-syllables" / f"{song_id}.json"
    words_path = repo_root / "songs-words" / f"{song_id}.json"

    syl_data: dict[str, Any] | None = None
    source_counts: Counter[str] = Counter()
    source_summary: dict[str, float] = {}

    if not syllable_path.is_file():
        findings.append(Finding("7", "FAIL", f"Missing syllable timing file: {syllable_path.name}"))
    else:
        try:
            syl_data = st.read_json(syllable_path)
            lyrics_tuples = [(entry["time"], entry["text"].split(" | ", 1)[0].strip()) for entry in lyric_lines]
            st.validate(syl_data, song_id, video_id, lyrics_tuples)
        except Exception as exc:  # noqa: BLE001
            findings.append(Finding("7", "FAIL", f"Syllable timing validation failed: {exc}"))
            syl_data = None

    if not words_path.is_file():
        findings.append(Finding("7", "FAIL", f"Missing word timing file: {words_path.name}"))
    else:
        try:
            word_data = st.read_json(words_path)
            if len(word_data.get("lines", [])) != len(lyric_lines):
                findings.append(
                    Finding(
                        "7",
                        "FAIL",
                        f"Word timing line count ({len(word_data.get('lines', []))}) != lyric lines ({len(lyric_lines)})",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            findings.append(Finding("7", "FAIL", f"Word timing file unreadable: {exc}"))

    vocals_wav = find_vocals_wav(vocals_dir, song_id)

    # Helper to get syllable timing start/end/rests for 0-based lyric index
    def line_timing(idx: int) -> tuple[float | None, float | None, bool, str | None]:
        if not syl_data or idx >= len(syl_data["lines"]):
            return None, None, False, None
        row = syl_data["lines"][idx]
        if row is None or not row.get("syllables"):
            return None, None, False, None
        syls = row["syllables"]
        has_rest = any(bool(u.get("rests")) for u in syls)
        return float(syls[0]["start"]), float(syls[-1]["end"]), has_rest, row.get("source")

    # (a) Mid-song tag gaps > 25s and outro gap > 45s (duration - last_end > 45s)
    for i in range(len(lyric_lines) - 1):
        curr = lyric_lines[i]
        nxt = lyric_lines[i + 1]
        tag_gap = nxt["time"] - curr["time"]
        if tag_gap > 25.0:
            _, curr_end, _, _ = line_timing(i)
            nxt_start, _, _, _ = line_timing(i + 1)
            gap_start = (curr_end if curr_end is not None else float(curr["time"])) + 0.5
            gap_end = (nxt_start if nxt_start is not None else float(nxt["time"])) - 0.5
            if vocals_wav is not None:
                stats = analyze_vocal_gap(vocals_wav, gap_start, gap_end)
                if stats["has_vocals"]:
                    findings.append(
                        Finding(
                            "7",
                            "FAIL",
                            f"Mid-song gap {curr['tag']}->{nxt['tag']} ({tag_gap:.1f}s): FAIL (unaligned vocals)",
                            line=curr["line"],
                            detail={"canary": "mid_gap", "gap_sec": tag_gap, **stats},
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            "7",
                            "PASS",
                            f"Mid-song gap {curr['tag']}->{nxt['tag']} ({tag_gap:.1f}s): PASS (instrumental)",
                            line=curr["line"],
                            detail={"canary": "mid_gap", "gap_sec": tag_gap, **stats},
                        )
                    )
            else:
                findings.append(
                    Finding(
                        "7",
                        "WARN",
                        f"Mid-song gap {curr['tag']}->{nxt['tag']} ({tag_gap:.1f}s > 25s; no vocal stem provided)",
                        line=curr["line"],
                        detail={"canary": "mid_gap", "gap_sec": tag_gap},
                    )
                )

    if lyric_lines and duration is not None:
        last_idx = len(lyric_lines) - 1
        _, last_end, _, _ = line_timing(last_idx)
        effective_last_end = last_end if last_end is not None else float(lyric_lines[-1]["time"])
        outro_gap = float(duration) - effective_last_end
        if outro_gap > 45.0:
            if vocals_wav is not None:
                stats = analyze_vocal_gap(vocals_wav, effective_last_end + 0.5, float(duration))
                if stats["has_vocals"]:
                    findings.append(
                        Finding(
                            "7",
                            "FAIL",
                            f"Outro gap {outro_gap:.1f}s (last_end={effective_last_end:.1f}s, duration={duration}s): FAIL (unaligned vocals)",
                            line=lyric_lines[-1]["line"],
                            detail={"canary": "outro_gap", "gap_sec": round(outro_gap, 2), **stats},
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            "7",
                            "PASS",
                            f"Outro gap {outro_gap:.1f}s (last_end={effective_last_end:.1f}s, duration={duration}s): PASS (instrumental)",
                            line=lyric_lines[-1]["line"],
                            detail={"canary": "outro_gap", "gap_sec": round(outro_gap, 2), **stats},
                        )
                    )
            else:
                findings.append(
                    Finding(
                        "7",
                        "WARN",
                        f"Outro gap {outro_gap:.1f}s > 45s (last_end={effective_last_end:.1f}s, duration={duration}s; no vocal stem provided)",
                        line=lyric_lines[-1]["line"],
                        detail={"canary": "outro_gap", "gap_sec": round(outro_gap, 2)},
                    )
                )

    # (b) Stretched line windows (> 9s single line without rest, or >= 3 consecutive lines averaging > 8s)
    # (c) Squeezed multi-syllable windows (<= 1.5s with >= 3 syllables)
    window_dts: list[tuple[int, float, bool]] = []  # (lyric_idx, dt, is_interlude)
    for i, entry in enumerate(lyric_lines):
        start_s, end_s, has_rest, _ = line_timing(i)
        if i < len(lyric_lines) - 1:
            tag_dt = float(lyric_lines[i + 1]["time"] - entry["time"])
        elif duration is not None:
            tag_dt = float(duration - entry["time"])
        else:
            tag_dt = (end_s - start_s) if (start_s is not None and end_s is not None) else 0.0

        is_interlude = tag_dt > 25.0
        span = (end_s - start_s) if (start_s is not None and end_s is not None) else tag_dt
        # Use actual syllable span when available for stretched detection, falling back to tag_dt
        effective_dt = span if (start_s is not None and end_s is not None) else tag_dt
        window_dts.append((i, effective_dt, is_interlude))

        if not has_rest and effective_dt > 9.0 and not is_interlude:
            findings.append(
                Finding(
                    "7",
                    "WARN",
                    f"Stretched line window {entry['tag']} ({effective_dt:.2f}s > 9s without rest)",
                    line=entry["line"],
                    detail={"canary": "stretched_line", "duration_sec": round(effective_dt, 3)},
                )
            )

        syl_count = sum(1 for _ in st.tokens(entry["text"]))
        # Check squeezed tag window (and syllable span if present)
        if i < len(lyric_lines) - 1 and syl_count >= 3 and tag_dt <= 1.5:
            findings.append(
                Finding(
                    "7",
                    "WARN",
                    f"Squeezed multi-syllable window {entry['tag']} ({tag_dt:.2f}s <= 1.5s for {syl_count} syllables)",
                    line=entry["line"],
                    detail={"canary": "squeezed_line", "window_sec": round(tag_dt, 3), "syllables": syl_count},
                )
            )

    # >= 3 consecutive lines averaging > 8s (excluding >25s interludes)
    i = 0
    while i <= len(window_dts) - 3:
        triad = window_dts[i : i + 3]
        if any(item[2] for item in triad):
            i += 1
            continue
        avg_dt = sum(item[1] for item in triad) / 3.0
        if avg_dt > 8.0:
            start_entry = lyric_lines[triad[0][0]]
            end_entry = lyric_lines[triad[-1][0]]
            findings.append(
                Finding(
                    "7",
                    "WARN",
                    f"Stretched 3-line run {start_entry['tag']}..{end_entry['tag']} averaging {avg_dt:.2f}s > 8s",
                    line=start_entry["line"],
                    detail={"canary": "stretched_run", "avg_sec": round(avg_dt, 3)},
                )
            )
            i += 3
        else:
            i += 1

    # (d) audio-onset-estimate clusters (>= 3 consecutive or > 35% of lines) + source % summary
    if syl_data:
        lines = syl_data.get("lines", [])
        total_lines = len(lines)
        run_len = 0
        run_start = 0
        clusters: list[tuple[int, int]] = []
        for idx, row in enumerate(lines):
            src = row.get("source", "unknown") if isinstance(row, dict) else "null"
            source_counts[src] += 1
            if src == "audio-onset-estimate":
                if run_len == 0:
                    run_start = idx
                run_len += 1
            else:
                if run_len >= 3:
                    clusters.append((run_start, idx - 1))
                run_len = 0
        if run_len >= 3:
            clusters.append((run_start, total_lines - 1))

        if total_lines > 0:
            source_summary = {
                src: round(cnt * 100.0 / total_lines, 1)
                for src, cnt in source_counts.most_common()
            }
            onset_pct = source_counts.get("audio-onset-estimate", 0) * 100.0 / total_lines
            for start_i, end_i in clusters:
                tag_a = lyric_lines[start_i]["tag"] if start_i < len(lyric_lines) else str(start_i + 1)
                tag_b = lyric_lines[end_i]["tag"] if end_i < len(lyric_lines) else str(end_i + 1)
                findings.append(
                    Finding(
                        "7",
                        "WARN",
                        f"audio-onset-estimate cluster ({end_i - start_i + 1} consecutive lines: {tag_a}..{tag_b})",
                        line=lyric_lines[start_i]["line"] if start_i < len(lyric_lines) else None,
                        detail={"canary": "onset_cluster", "count": end_i - start_i + 1},
                    )
                )
            if onset_pct > 35.0:
                findings.append(
                    Finding(
                        "7",
                        "WARN",
                        f"High audio-onset-estimate share: {onset_pct:.1f}% > 35%",
                        detail={"canary": "onset_ratio", "percent": round(onset_pct, 1)},
                    )
                )

    return findings, {"sources_pct": source_summary, "source_counts": dict(source_counts)}


# ---------------------------------------------------------------------------
# Optional --batch-diff <base_ref> (Checks 1, 2, 5, 6)
# ---------------------------------------------------------------------------

def parse_catalog_js(text: str) -> list[dict[str, Any]]:
    """Parse window.PEHOEJI_SONGS entries from js/songs-catalog.js without requiring Node."""
    m = re.search(r"window\.PEHOEJI_SONGS\s*=\s*\[([\s\S]*?)\];", text)
    if not m:
        return []
    block = m.group(1)
    entries: list[dict[str, Any]] = []
    for obj_match in re.finditer(r"\{([^{}]+)\}", block):
        body = obj_match.group(1)
        entry: dict[str, Any] = {}
        for key in ("id", "videoId", "title", "artist", "published"):
            km = re.search(rf"\b{key}\s*:\s*(['\"])((?:\\.|(?!\1).)*)\1", body)
            if km:
                entry[key] = km.group(2)
        dm = re.search(r"\bduration\s*:\s*(\d+)", body)
        if dm:
            entry["duration"] = int(dm.group(1))
        if entry.get("id"):
            entries.append(entry)
    return entries


def _norm_title_artist(title: str, artist: str) -> tuple[str, str]:
    def _clean(s: str) -> str:
        s = unicodedata.normalize("NFC", s).lower()
        s = re.sub(r"[《》「」『』()（）\[\]\s\-\.,!?！？、，。・+&]+", "", s)
        return s

    return _clean(title), _clean(artist)


def compute_words_json_sha256(repo_root: Path) -> str:
    """Compute exact SHA-256 of data/words.json as scripts/build_words.py would generate it."""
    song_dir = repo_root / "songs"
    counter: Counter[str] = Counter()
    word_songs: dict[str, set[str]] = defaultdict(set)
    song_count = 0
    for fname in sorted(os.listdir(song_dir)):
        if not fname.endswith(".md"):
            continue
        song_id = fname[:-3]
        text = (song_dir / fname).read_text(encoding="utf-8")
        for line in build_words.parse_poj_lines(text):
            for tok in build_words.segment(line):
                counter[tok] += 1
                word_songs[tok].add(song_id)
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
    rendered = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return hashlib.sha256(rendered).hexdigest()


def check_batch_diff(repo_root: Path, base_ref: str) -> tuple[list[Finding], list[str]]:
    """Run Checks 1, 2, 5, 6 against base_ref. Returns (findings, changed_song_ids)."""
    findings: list[Finding] = []
    changed_song_ids: set[str] = set()

    # Determine comparison base (merge-base if available, else base_ref)
    try:
        merge_base = subprocess.check_output(
            ["git", "merge-base", base_ref, "HEAD"],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except subprocess.SubprocessError:
        merge_base = base_ref

    try:
        diff_out = subprocess.check_output(
            ["git", "diff", "--name-status", merge_base],
            cwd=str(repo_root),
            stderr=subprocess.PIPE,
            text=True,
        )
    except subprocess.SubprocessError as exc:
        findings.append(Finding("batch-diff", "FAIL", f"git diff against {base_ref} failed: {exc}"))
        return findings, []

    changed_files: list[str] = []
    for line in diff_out.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        path = parts[-1].strip()
        changed_files.append(path)

    # Check 1: UI files untouched & 3*N + 2 scope
    touched_ui = [p for p in changed_files if p in UI_FILES]
    if touched_ui:
        findings.append(
            Finding("batch-diff", "FAIL", f"UI files modified: {', '.join(touched_ui)}")
        )

    song_md_ids: set[str] = set()
    syl_json_ids: set[str] = set()
    word_json_ids: set[str] = set()
    out_of_scope: list[str] = []

    for path in changed_files:
        if re.fullmatch(r"songs/[^/]+\.md", path):
            song_md_ids.add(Path(path).stem)
        elif re.fullmatch(r"songs-syllables/[^/]+\.json", path):
            syl_json_ids.add(Path(path).stem)
        elif re.fullmatch(r"songs-words/[^/]+\.json", path):
            word_json_ids.add(Path(path).stem)
        elif path in {"js/songs-catalog.js", "data/words.json"}:
            pass
        else:
            out_of_scope.append(path)

    changed_song_ids = song_md_ids | syl_json_ids | word_json_ids
    expected_count = 3 * len(changed_song_ids) + 2

    if out_of_scope:
        findings.append(
            Finding("batch-diff", "FAIL", f"Out-of-scope files in batch diff: {', '.join(out_of_scope)}")
        )

    for sid in sorted(changed_song_ids):
        missing = []
        if sid not in song_md_ids:
            missing.append(f"songs/{sid}.md")
        if sid not in syl_json_ids:
            missing.append(f"songs-syllables/{sid}.json")
        if sid not in word_json_ids:
            missing.append(f"songs-words/{sid}.json")
        if missing:
            findings.append(
                Finding("batch-diff", "FAIL", f"Incomplete triplet for {sid}: missing {', '.join(missing)}")
            )

    if changed_song_ids:
        for req in ("js/songs-catalog.js", "data/words.json"):
            if req not in changed_files:
                findings.append(
                    Finding("batch-diff", "FAIL", f"Expected {req} to be updated in batch diff")
                )
        if len(changed_files) != expected_count:
            findings.append(
                Finding(
                    "batch-diff",
                    "FAIL",
                    f"Diff file count {len(changed_files)} != 3*N+2 ({expected_count} for N={len(changed_song_ids)})",
                )
            )
    else:
        findings.append(Finding("batch-diff", "WARN", f"No song files changed relative to {base_ref}"))

    # Check 2 & 5: Catalog duplicates & descending published sort
    catalog_path = repo_root / "js" / "songs-catalog.js"
    if not catalog_path.is_file():
        findings.append(Finding("batch-diff", "FAIL", "Missing js/songs-catalog.js"))
    else:
        curr_entries = parse_catalog_js(catalog_path.read_text(encoding="utf-8"))
        try:
            base_catalog_text = subprocess.check_output(
                ["git", "show", f"{base_ref}:js/songs-catalog.js"],
                cwd=str(repo_root),
                stderr=subprocess.DEVNULL,
                text=True,
            )
            base_entries = parse_catalog_js(base_catalog_text)
        except subprocess.SubprocessError:
            base_entries = []

        base_ids = {e["id"] for e in base_entries}
        seen_ids: set[str] = set()
        seen_vids: set[str] = set()
        seen_ta: dict[tuple[str, str], str] = {}
        prev_pub: str | None = None

        for entry in curr_entries:
            eid = entry.get("id", "")
            vid = entry.get("videoId", "")
            pub = entry.get("published", "")
            ta = _norm_title_artist(entry.get("title", ""), entry.get("artist", ""))

            if eid in seen_ids:
                findings.append(Finding("batch-diff", "FAIL", f"Duplicate catalog id: {eid}"))
            seen_ids.add(eid)

            if vid and vid in seen_vids:
                findings.append(Finding("batch-diff", "FAIL", f"Duplicate catalog videoId: {vid} ({eid})"))
            if vid:
                seen_vids.add(vid)

            if ta != ("", ""):
                if ta in seen_ta:
                    # Report duplicate (title, artist) if either entry is newly added or in the batch
                    other_id = seen_ta[ta]
                    if eid not in base_ids or other_id not in base_ids or eid in changed_song_ids:
                        findings.append(
                            Finding(
                                "batch-diff",
                                "FAIL",
                                f"Duplicate normalized (title, artist): {eid} collides with {other_id} "
                                f"({entry.get('title')} / {entry.get('artist')})",
                            )
                        )
                else:
                    seen_ta[ta] = eid

            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", pub):
                findings.append(
                    Finding("batch-diff", "FAIL", f"Invalid published date {pub!r} for {eid}")
                )
            elif prev_pub is not None and pub > prev_pub:
                findings.append(
                    Finding(
                        "batch-diff",
                        "FAIL",
                        f"Catalog not sorted descending by published: {eid} ({pub}) appears after {prev_pub}",
                    )
                )
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", pub):
                prev_pub = pub

    # Check 6: data/words.json SHA-256 parity with scripts/build_words.py
    words_json_path = repo_root / "data" / "words.json"
    if not words_json_path.is_file():
        findings.append(Finding("batch-diff", "FAIL", "Missing data/words.json"))
    else:
        actual_sha = hashlib.sha256(words_json_path.read_bytes()).hexdigest()
        expected_sha = compute_words_json_sha256(repo_root)
        if actual_sha != expected_sha:
            findings.append(
                Finding(
                    "batch-diff",
                    "FAIL",
                    f"data/words.json SHA-256 mismatch (actual={actual_sha[:12]}, expected={expected_sha[:12]}); re-run scripts/build_words.py",
                )
            )
        else:
            findings.append(
                Finding(
                    "batch-diff",
                    "PASS",
                    f"data/words.json matches scripts/build_words.py (sha256={actual_sha[:12]})",
                )
            )

    return findings, sorted(changed_song_ids)


# ---------------------------------------------------------------------------
# Audit runner & formatting
# ---------------------------------------------------------------------------

def audit_song(
    song_id: str,
    repo_root: Path,
    corpus_index: CorpusIndex,
    vocals_dir: Path | None = None,
) -> dict[str, Any]:
    song_path = repo_root / "songs" / f"{song_id}.md"
    if not song_path.is_file():
        return {
            "songId": song_id,
            "status": "FAIL",
            "findings": [Finding("8a", "FAIL", f"Song file not found: {song_path}").to_dict()],
            "timing": {},
        }

    f8a, parsed = check_8a_hygiene(song_id, song_path)
    f8b = check_8b_corpus(parsed, corpus_index)
    f7, timing_meta = check_7_canary(song_id, repo_root, parsed, vocals_dir=vocals_dir)

    all_findings = f8a + f8b + f7
    severities = {f.severity for f in all_findings}
    if "FAIL" in severities:
        status = "FAIL"
    elif "WARN" in severities:
        status = "WARN"
    else:
        status = "PASS"

    return {
        "songId": song_id,
        "status": status,
        "counts": {
            "fail": sum(1 for f in all_findings if f.severity == "FAIL"),
            "warn": sum(1 for f in all_findings if f.severity == "WARN"),
            "pass": sum(1 for f in all_findings if f.severity == "PASS"),
        },
        "timing": timing_meta,
        "findings": [f.to_dict() for f in all_findings],
    }


def run_audit(
    song_ids: list[str],
    *,
    repo_root: Path = ROOT,
    all_songs: bool = False,
    vocals_dir: Path | None = None,
    corpus_ref: str | None = "origin/main",
    batch_diff: str | None = None,
    as_json: bool = False,
    strict: bool = False,
) -> tuple[int, dict[str, Any]]:
    batch_findings: list[Finding] = []
    diff_song_ids: list[str] = []
    if batch_diff:
        batch_findings, diff_song_ids = check_batch_diff(repo_root, batch_diff)

    if all_songs:
        songs_dir = repo_root / "songs"
        target_ids = sorted(p.stem for p in songs_dir.glob("*.md"))
    elif song_ids:
        target_ids = song_ids
    elif diff_song_ids:
        target_ids = diff_song_ids
    else:
        target_ids = []

    corpus_counts, corpus_source = load_corpus_counts(repo_root, corpus_ref)
    corpus_index = CorpusIndex(corpus_counts)

    results = [audit_song(sid, repo_root, corpus_index, vocals_dir=vocals_dir) for sid in target_ids]

    total_fail = sum(r["counts"]["fail"] for r in results if "counts" in r) + sum(
        1 for f in batch_findings if f.severity == "FAIL"
    )
    total_warn = sum(r["counts"]["warn"] for r in results if "counts" in r) + sum(
        1 for f in batch_findings if f.severity == "WARN"
    )
    # Count song-not-found FAILs that didn't include counts
    for r in results:
        if "counts" not in r and r["status"] == "FAIL":
            total_fail += 1

    overall = "FAIL" if total_fail > 0 else ("WARN" if total_warn > 0 else "PASS")
    payload = {
        "overall": overall,
        "corpusSource": corpus_source,
        "songsAudited": len(results),
        "totals": {"fail": total_fail, "warn": total_warn},
        "batchDiff": [f.to_dict() for f in batch_findings] if batch_diff else None,
        "songs": results,
    }

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_human_report(payload)

    exit_code = 1 if (total_fail > 0 or (strict and total_warn > 0)) else 0
    return exit_code, payload


def _print_human_report(payload: dict[str, Any]) -> None:
    print(
        f"Audit summary: {payload['overall']} | songs={payload['songsAudited']} "
        f"| fail={payload['totals']['fail']} | warn={payload['totals']['warn']} "
        f"| corpus={payload['corpusSource']}"
    )
    if payload.get("batchDiff") is not None:
        print("\n[batch-diff]")
        if not payload["batchDiff"]:
            print("  PASS: all batch-diff checks passed")
        for item in payload["batchDiff"]:
            print(f"  {item['severity']:4s} [{item['check']}] {item['message']}")

    for song in payload["songs"]:
        sources = song.get("timing", {}).get("sources_pct") or {}
        src_str = ", ".join(f"{k}={v}%" for k, v in sources.items()) if sources else "n/a"
        counts = song.get("counts", {"fail": 1 if song["status"] == "FAIL" else 0, "warn": 0})
        if song["status"] == "PASS" and not song["findings"]:
            print(f"\n{song['songId']}: PASS (sources: {src_str})")
            continue
        print(
            f"\n{song['songId']}: {song['status']} "
            f"(fail={counts['fail']}, warn={counts['warn']}; sources: {src_str})"
        )
        for f in song["findings"]:
            loc = f"L{f['line']} " if "line" in f else ""
            print(f"  {f['severity']:4s} [{f['check']}] {loc}{f['message']}")


# ---------------------------------------------------------------------------
# Subcommand 2: align-batch
# ---------------------------------------------------------------------------

def check_memory_pressure_free_pct() -> int | None:
    """Return free unified memory percentage from macOS memory_pressure, or None if unavailable."""
    if not shutil.which("memory_pressure"):
        return None
    try:
        out = subprocess.check_output(["memory_pressure"], stderr=subprocess.DEVNULL, text=True)
    except subprocess.SubprocessError:
        return None
    m = re.search(r"free percentage:\s*(\d+)%", out, flags=re.I)
    return int(m.group(1)) if m else None


def verify_wav_alignment_and_non_identity(audio_wav: Path, vocals_wav: Path) -> dict[str, Any]:
    """Verify 16 kHz mono 16-bit PCM sample-count parity and non-identity between audio and vocals."""
    with wave.open(str(audio_wav), "rb") as wa, wave.open(str(vocals_wav), "rb") as wv:
        for label, wf in (("audio.wav", wa), ("vocals.wav", wv)):
            if wf.getframerate() != 16000 or wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                raise ValueError(
                    f"{label} must be 16 kHz mono 16-bit PCM, got "
                    f"{wf.getframerate()} Hz, {wf.getnchannels()} ch, {wf.getsampwidth() * 8}-bit"
                )
        na, nv = wa.getnframes(), wv.getnframes()
        if na != nv:
            raise ValueError(f"Sample count mismatch: audio.wav={na}, vocals.wav={nv}")
        raw_a = wa.readframes(na)
        raw_v = wv.readframes(nv)

    if raw_a == raw_v:
        raise ValueError("vocals.wav is byte-identical to audio.wav (not a separated vocal stem)")

    sa = array.array("h")
    sv = array.array("h")
    sa.frombytes(raw_a)
    sv.frombytes(raw_v)
    if sys.byteorder == "big":
        sa.byteswap()
        sv.byteswap()

    # Sample strided RMS difference to catch near-identical copies quickly
    stride = max(1, len(sa) // 16000)
    diff_sq = 0.0
    count = 0
    for i in range(0, len(sa), stride):
        d = (sa[i] - sv[i]) / 32768.0
        diff_sq += d * d
        count += 1
    diff_rms = math.sqrt(diff_sq / max(1, count))
    if diff_rms < 1e-4:
        raise ValueError(f"vocals.wav is near-identical to audio.wav (diff_rms={diff_rms:.6f})")

    return {"sample_rate": 16000, "channels": 1, "samples": na, "diff_rms": round(diff_rms, 5)}


def locate_video_mkv(work_dir: Path, song_id: str) -> Path:
    candidates = [
        work_dir / song_id / "video.mkv",
        work_dir / f"{song_id}.mkv",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(
        f"Could not find video for {song_id}: checked {', '.join(str(c) for c in candidates)}"
    )


def run_align_batch(
    song_ids: list[str],
    work_dir: Path,
    *,
    gpu_run: Path | None = None,
    repo_root: Path = ROOT,
    corpus_ref: str | None = "origin/main",
    strict: bool = False,
) -> int:
    work_dir = work_dir.expanduser().resolve()
    gpu_run_path = gpu_run.expanduser() if gpu_run is not None else Path("~/.local/bin/gpu-run").expanduser()

    # Acquire ONE sequential gpu-run lock across the entire batch
    if os.environ.get("AUDIT_SONG_UNDER_GPU_LOCK") != "1":
        free_pct = check_memory_pressure_free_pct()
        if free_pct is not None and free_pct < 25:
            print(
                f"[align-batch] memory_pressure reports {free_pct}% free (< 25%); "
                f"delegating to {gpu_run_path} to wait for safe memory.",
                file=sys.stderr,
            )
        if gpu_run_path.is_file() and os.access(gpu_run_path, os.X_OK):
            cmd = [
                str(gpu_run_path),
                "env",
                "PYTORCH_ENABLE_MPS_FALLBACK=1",
                "AUDIT_SONG_UNDER_GPU_LOCK=1",
                sys.executable,
                str(Path(__file__).resolve()),
                "align-batch",
                *song_ids,
                "--work-dir",
                str(work_dir),
                "--gpu-run",
                str(gpu_run_path),
                "--repo-root",
                str(repo_root),
            ]
            if corpus_ref:
                cmd.extend(["--corpus-ref", corpus_ref])
            if strict:
                cmd.append("--strict")
            proc = subprocess.run(cmd)
            return proc.returncode
        else:
            print(
                f"[align-batch] warning: {gpu_run_path} not executable; running sequentially without external lock",
                file=sys.stderr,
            )

    env = os.environ.copy()
    env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"

    for song_id in song_ids:
        video_mkv = locate_video_mkv(work_dir, song_id)
        song_work = work_dir / song_id
        song_work.mkdir(parents=True, exist_ok=True)
        audio_wav = song_work / "audio.wav"
        demucs_dir = song_work / "demucs"
        vocals_wav = song_work / "vocals.wav"

        print(f"[align-batch] {song_id}: extracting 16 kHz mono PCM audio.wav", file=sys.stderr)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(video_mkv),
                "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                str(audio_wav),
            ],
            check=True,
            env=env,
        )

        print(f"[align-batch] {song_id}: separating vocals with Demucs (mps -> cpu fallback)", file=sys.stderr)
        demucs_base = [
            "uv", "run", "--offline", "--with", "numpy", "--with", "demucs",
            "python3", "-m", "demucs.separate", "--two-stems", "vocals",
        ]
        mps_cmd = [*demucs_base, "-d", "mps", "-o", str(demucs_dir), str(video_mkv)]
        mps_res = subprocess.run(mps_cmd, env=env)
        if mps_res.returncode != 0:
            print(f"[align-batch] {song_id}: Demucs -d mps failed; retrying with -d cpu", file=sys.stderr)
            cpu_cmd = [*demucs_base, "-d", "cpu", "-o", str(demucs_dir), str(video_mkv)]
            subprocess.run(cpu_cmd, check=True, env=env)

        demucs_vocals = demucs_dir / "htdemucs" / video_mkv.stem / "vocals.wav"
        if not demucs_vocals.is_file():
            # Fallback glob in case Demucs model subdir name differs
            matches = list(demucs_dir.glob("**/vocals.wav"))
            if not matches:
                raise FileNotFoundError(f"Demucs did not produce vocals.wav under {demucs_dir}")
            demucs_vocals = matches[0]

        print(f"[align-batch] {song_id}: resampling sample-zero-aligned vocals.wav", file=sys.stderr)
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(demucs_vocals),
                "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                str(vocals_wav),
            ],
            check=True,
            env=env,
        )

        verify_info = verify_wav_alignment_and_non_identity(audio_wav, vocals_wav)
        print(
            f"[align-batch] {song_id}: verified vocals.wav "
            f"({verify_info['samples']} samples, diff_rms={verify_info['diff_rms']})",
            file=sys.stderr,
        )

        syl_out = repo_root / "songs-syllables" / f"{song_id}.json"
        word_out = repo_root / "songs-words" / f"{song_id}.json"
        screen_json = song_work / "screen.json"

        audio_cmd = [
            "uv", "run", "--offline",
            "--with", "numpy", "--with", "scipy", "--with", "torch",
            "--with", "torchaudio", "--with", "transformers",
            "python3", str(repo_root / "scripts" / "syllable_timecodes.py"),
            "audio", song_id, str(audio_wav), str(syl_out),
            "--vocals", str(vocals_wav), "--mms-nan",
        ]
        if screen_json.is_file():
            audio_cmd.extend(["--base", str(screen_json)])

        print(f"[align-batch] {song_id}: aligning syllables with MMS-nan", file=sys.stderr)
        subprocess.run(audio_cmd, check=True, cwd=str(repo_root), env=env)

        print(f"[align-batch] {song_id}: exporting word timings", file=sys.stderr)
        subprocess.run(
            [
                sys.executable,
                str(repo_root / "scripts" / "syllable_timecodes.py"),
                "export", song_id, str(syl_out), str(word_out),
            ],
            check=True,
            cwd=str(repo_root),
            env=env,
        )

    print(f"[align-batch] running post-alignment audit across {len(song_ids)} song(s)", file=sys.stderr)
    exit_code, _ = run_audit(
        song_ids,
        repo_root=repo_root,
        vocals_dir=work_dir,
        corpus_ref=corpus_ref,
        strict=strict,
    )
    return exit_code


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_audit = subparsers.add_parser("audit", help="Audit POJ hygiene, corpus-diff, timing canaries, and batch diffs")
    p_audit.add_argument("song_ids", nargs="*", help="Song IDs to audit (e.g. yt-XaGs8W6MNpM)")
    p_audit.add_argument("--all", action="store_true", help="Audit every song in songs/")
    p_audit.add_argument("--vocals-dir", type=Path, help="Directory with <song_id>/vocals.wav or <song_id>.wav")
    p_audit.add_argument(
        "--corpus-ref",
        default="origin/main",
        help="Git ref for baseline data/words.json (default: origin/main; falls back to local)",
    )
    p_audit.add_argument("--batch-diff", metavar="BASE_REF", help="Verify batch diff scope, catalog, and words.json parity")
    p_audit.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON report")
    p_audit.add_argument("--strict", action="store_true", help="Return non-zero exit code on WARN as well as FAIL")
    p_audit.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)

    p_align = subparsers.add_parser("align-batch", help="Run sequential Demucs + MMS-nan alignment and post-audit")
    p_align.add_argument("song_ids", nargs="+", help="Song IDs to align sequentially")
    p_align.add_argument("--work-dir", type=Path, required=True, help="External working directory containing video MKVs")
    p_align.add_argument(
        "--gpu-run",
        type=Path,
        default=Path("~/.local/bin/gpu-run"),
        help="Path to gpu-run lock wrapper (default: ~/.local/bin/gpu-run)",
    )
    p_align.add_argument("--corpus-ref", default="origin/main", help="Git ref for post-alignment audit corpus baseline")
    p_align.add_argument("--strict", action="store_true", help="Fail post-alignment audit on WARN as well as FAIL")
    p_align.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "audit":
        if not args.all and not args.song_ids and not args.batch_diff:
            parser.error("Provide one or more <song_id>, --all, or --batch-diff <base_ref>")
        exit_code, _ = run_audit(
            args.song_ids,
            repo_root=args.repo_root.resolve(),
            all_songs=args.all,
            vocals_dir=args.vocals_dir.expanduser().resolve() if args.vocals_dir else None,
            corpus_ref=args.corpus_ref,
            batch_diff=args.batch_diff,
            as_json=args.as_json,
            strict=args.strict,
        )
        return exit_code

    if args.command == "align-batch":
        return run_align_batch(
            args.song_ids,
            args.work_dir,
            gpu_run=args.gpu_run,
            repo_root=args.repo_root.resolve(),
            corpus_ref=args.corpus_ref,
            strict=args.strict,
        )

    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        raise SystemExit(0)
