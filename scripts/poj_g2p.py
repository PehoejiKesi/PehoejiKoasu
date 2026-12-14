#!/usr/bin/env python3
"""Deterministic Taigi Pe̍h-ōe-jī (POJ) Grapheme-to-Phoneme (G2P) converter.

Maps NFC POJ syllables to a ~45-phoneme Taigi inventory suitable for:
- Phonetic acoustic boundary snapping on separated vocals (aspirated/fricative
  bursts, nasal/lateral murmurs, checked stop closures).
- Forced alignment adapters (MMS-FA, OmniASR, SOFA).
- Exporting SOFA-compatible phoneme sequences with ``AP`` (aspiration/breath)
  and ``SP`` (short pause/silence) tokens.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Iterable, Sequence

# All POJ combining tone diacritics in NFD, including both tone-9 forms.
TONE_MARK_TO_NUMBER: dict[str, int] = {
    "\u0301": 2,  # acute
    "\u0300": 3,  # grave
    "\u0302": 5,  # circumflex
    "\u030c": 6,  # caron
    "\u0304": 7,  # macron
    "\u030d": 8,  # vertical line above
    "\u0306": 9,  # breve (tone 9)
    "\u030b": 9,  # double acute (tone 9, e.g. kha̋ng-páng)
}
TONE_STRIP_TABLE = dict.fromkeys(map(ord, "".join(TONE_MARK_TO_NUMBER)))

DOT_ABOVE_RIGHT = "\u0358"
SUPERSCRIPT_N = "\u207f"

# Non-POJ Latin letters that signal English/Japanese loanwords.
NON_POJ_LATIN_RE = re.compile(r"[dfqrvwxyz]")
STRIP_PUNCT_RE = re.compile(
    r"^[\s.,!?:;\"'“”‘’「」『』()\[\]{}……—–·~，、。！？；：]+|"
    r"[\s.,!?:;\"'“”‘’「」『』()\[\]{}……—–·~，、。！？；：]+$"
)

# Ordered longest-first so digraphs/trigraphs match before single letters.
POJ_INITIALS: tuple[str, ...] = (
    "chh",
    "ch",
    "ph",
    "th",
    "kh",
    "ng",
    "p",
    "b",
    "m",
    "t",
    "l",
    "n",
    "k",
    "g",
    "s",
    "j",
    "h",
)

# 45-phoneme Taigi POJ inventory (18 initials + 6 oral vowels + 5 nasal vowels
# + 5 diphthongs + 2 syllabic nasals + 7 codas + 2 SOFA silence/breath tokens).
PHONEME_INVENTORY: tuple[str, ...] = (
    # Initials (18)
    "p", "ph", "b", "m",
    "t", "th", "l", "n",
    "k", "kh", "g", "ng",
    "ch", "chh", "s", "j",
    "h", "q",
    # Oral vowels (6)
    "a", "e", "i", "o", "oo", "u",
    # Nasalized vowels (5)
    "aN", "eN", "iN", "ooN", "uN",
    # Diphthongs (5)
    "ai", "au", "oa", "oe", "ui",
    # Syllabic nasals (2)
    "m_syl", "ng_syl",
    # Codas (7)
    "m_c", "n_c", "ng_c", "p_c", "t_c", "k_c", "h_c",
    # Silence / breath tokens for SOFA (2)
    "AP", "SP",
)
PHONEME_SET: frozenset[str] = frozenset(PHONEME_INVENTORY)

ASPIRATED_INITIALS = frozenset({"ph", "th", "kh", "chh"})
FRICATIVE_AFFRICATE_INITIALS = frozenset({"s", "ch", "chh", "ph", "th", "kh"})
NASAL_LATERAL_INITIALS = frozenset({"m", "n", "ng", "l"})
VOICED_STOP_INITIALS = frozenset({"b", "g", "j"})
UNASPIRATED_STOP_INITIALS = frozenset({"p", "t", "k"})
CHECKED_CODAS = frozenset({"p_c", "t_c", "k_c", "h_c"})

# Brief English/Japanese loanwords that lack [dfqrvwxyz] and might otherwise
# look phonotactically similar to POJ. Valid Taigi syllables like "in", "it",
# "to", "so", "oh" are intentionally excluded so they parse as POJ.
COMMON_LOANWORDS: frozenset[str] = frozenset({
    "baby", "blue", "bye", "cool", "hello", "hey", "honey", "kiss", "like",
    "love", "miss", "moon", "ok", "one", "please", "say", "stop", "sweet",
    "thank", "that", "the", "this", "time", "too", "up", "yes", "you",
    "sakura", "sushi", "onsen",
})

# Latin fallback phoneme mapping for loanwords.
_LATIN_FALLBACK_MAP: dict[str, str] = {
    "a": "a", "b": "b", "c": "k", "d": "t", "e": "e", "f": "h",
    "g": "g", "h": "h", "i": "i", "j": "j", "k": "k", "l": "l",
    "m": "m", "n": "n", "o": "o", "p": "p", "q": "k", "r": "l",
    "s": "s", "t": "t", "u": "u", "v": "b", "w": "u", "x": "s",
    "y": "i", "z": "j",
}


@dataclass(frozen=True)
class PojSyllableAnalysis:
    raw: str
    initial_phone: str
    nucleus_coda_phones: tuple[str, ...]
    tone: int
    phonetic_class: str
    initial_class: str
    coda_class: str
    is_checked: bool
    is_nasalized: bool
    is_loanword: bool

    @property
    def phones(self) -> tuple[str, ...]:
        if self.initial_phone:
            return (self.initial_phone, *self.nucleus_coda_phones)
        return self.nucleus_coda_phones

    def as_tuple(self) -> tuple[str, tuple[str, ...], int, str]:
        return (
            self.initial_phone,
            self.nucleus_coda_phones,
            self.tone,
            self.phonetic_class,
        )


def strip_tones(text: str) -> str:
    """Remove all POJ tone diacritics (including tone-9 U+0306 and U+030B)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).translate(TONE_STRIP_TABLE))


def _extract_tone_and_base(syllable: str) -> tuple[str, int, bool, bool]:
    """Return (ascii_base_with_oo_marker, tone_num_or_0, has_nasal_super, has_poj_diacritic).

    Replaces ``o͘`` (``o`` + ``U+0358``) with sentinel ``@`` so it stays distinct
    from plain ``o`` throughout parsing.
    """
    cleaned = STRIP_PUNCT_RE.sub("", unicodedata.normalize("NFC", syllable))
    nfd = unicodedata.normalize("NFD", cleaned).casefold()
    tone = 0
    has_nasal = SUPERSCRIPT_N in nfd
    has_poj_mark = has_nasal
    chars: list[str] = []
    for ch in nfd:
        if ch in TONE_MARK_TO_NUMBER:
            if tone == 0:
                tone = TONE_MARK_TO_NUMBER[ch]
            has_poj_mark = True
        elif ch == DOT_ABOVE_RIGHT:
            if chars and chars[-1] == "o":
                chars[-1] = "@"  # sentinel for o͘
            has_poj_mark = True
        elif ch == SUPERSCRIPT_N:
            continue
        elif unicodedata.category(ch) == "Mn":
            continue
        else:
            chars.append(ch)
    return "".join(chars), tone, has_nasal, has_poj_mark


def _loanword_fallback_phones(base: str) -> tuple[str, tuple[str, ...]]:
    letters = [ch for ch in base if "a" <= ch <= "z"]
    if not letters:
        return "q", ("a",)
    mapped = [_LATIN_FALLBACK_MAP.get(ch, "a") for ch in letters]
    if len(mapped) == 1:
        return "q", (mapped[0],)
    return mapped[0], tuple(mapped[1:])


def is_loanword(syllable: str) -> bool:
    """Return True if a token is a non-POJ English/Japanese loanword."""
    base, tone, has_nasal, has_poj_mark = _extract_tone_and_base(syllable)
    if not base:
        return False
    if NON_POJ_LATIN_RE.search(base):
        return True
    if not has_poj_mark and tone == 0 and not has_nasal and base in COMMON_LOANWORDS:
        return True
    # Digits or non-Latin characters are not POJ syllables.
    if any(ch not in "abceghijklmnopstu@" for ch in base):
        return True
    return False


def _initial_class(initial: str) -> str:
    if initial in ASPIRATED_INITIALS:
        return "aspirated"
    if initial in {"s", "ch"}:
        return "fricative"
    if initial in NASAL_LATERAL_INITIALS:
        return "nasal_lateral"
    if initial in VOICED_STOP_INITIALS:
        return "voiced_stop"
    if initial in UNASPIRATED_STOP_INITIALS:
        return "unaspirated_stop"
    if initial == "h":
        return "glottal_h"
    return "vowel_onset"


def _parse_nucleus_coda(rime: str, has_nasal: bool) -> tuple[tuple[str, ...], str, bool] | None:
    """Parse POJ rime (with ``@`` for ``o͘``) into (phones, coda_class, is_checked)."""
    if not rime:
        return None

    # Handle syllabic nasals: m, mh, ng, ngh (also hm/hng after initial 'h').
    if rime in {"m", "mh"}:
        checked = rime.endswith("h")
        phones = ("m_syl", "h_c") if checked else ("m_syl",)
        return phones, ("checked" if checked else "nasal"), checked
    if rime in {"ng", "ngh"}:
        checked = rime.endswith("h")
        phones = ("ng_syl", "h_c") if checked else ("ng_syl",)
        return phones, ("checked" if checked else "nasal"), checked

    # Split optional coda from vowel nucleus.
    coda = ""
    nucleus = rime
    if nucleus.endswith("ng") and len(nucleus) > 2:
        coda = "ng_c"
        nucleus = nucleus[:-2]
    elif nucleus[-1] in {"m", "n", "p", "t", "k", "h"} and len(nucleus) > 1:
        coda = f"{nucleus[-1]}_c"
        nucleus = nucleus[:-1]

    if not nucleus or any(ch not in "aeiou@" for ch in nucleus):
        return None

    # Decompose vowel sequence into oral/nasalized monophthongs & diphthongs.
    phones_list: list[str] = []
    if has_nasal:
        nasal_map = {"a": "aN", "e": "eN", "i": "iN", "o": "ooN", "@": "ooN", "u": "uN"}
        i = 0
        while i < len(nucleus):
            ch = nucleus[i]
            # Final vowel (or whole cluster) carries nasality; preserve glides.
            if i == len(nucleus) - 1:
                phones_list.append(nasal_map[ch])
            else:
                phones_list.append("oo" if ch == "@" else ch)
            i += 1
    else:
        # Match canonical diphthongs greedily when not nasalized.
        i = 0
        while i < len(nucleus):
            pair = nucleus[i : i + 2]
            if pair in {"ai", "au", "oa", "oe", "ui"}:
                phones_list.append(pair)
                i += 2
            else:
                ch = nucleus[i]
                phones_list.append("oo" if ch == "@" else ch)
                i += 1

    if coda:
        phones_list.append(coda)

    is_checked = coda in CHECKED_CODAS
    if is_checked:
        coda_class = "checked"
    elif coda in {"m_c", "n_c", "ng_c"} or has_nasal:
        coda_class = "nasal"
    else:
        coda_class = "open"
    return tuple(phones_list), coda_class, is_checked


def analyze_syllable(syllable: str) -> PojSyllableAnalysis:
    """Deterministically analyze a single POJ syllable or loanword."""
    raw = unicodedata.normalize("NFC", syllable)
    base, tone, has_nasal, has_poj_mark = _extract_tone_and_base(raw)

    if not base or is_loanword(raw):
        init_fb, rime_fb = _loanword_fallback_phones(base.replace("@", "o"))
        return PojSyllableAnalysis(
            raw=raw,
            initial_phone=init_fb,
            nucleus_coda_phones=rime_fb,
            tone=0,
            phonetic_class="LOANWORD",
            initial_class="loanword",
            coda_class="loanword",
            is_checked=False,
            is_nasalized=False,
            is_loanword=True,
        )

    # Pure syllabic nasal with no consonant onset: m, mh, ng, ngh.
    if base in {"m", "mh", "ng", "ngh"}:
        parsed = _parse_nucleus_coda(base, has_nasal)
        assert parsed is not None
        phones, coda_class, is_checked = parsed
        resolved_tone = tone if tone else (4 if is_checked else 1)
        return PojSyllableAnalysis(
            raw=raw,
            initial_phone="q",
            nucleus_coda_phones=phones,
            tone=resolved_tone,
            phonetic_class="SYLLABIC_NASAL",
            initial_class="nasal_lateral",
            coda_class=coda_class,
            is_checked=is_checked,
            is_nasalized=True,
            is_loanword=False,
        )

    # Match POJ initial consonant (longest first).
    initial = "q"
    rime = base
    for cand in POJ_INITIALS:
        if base.startswith(cand):
            rest = base[len(cand):]
            if rest:
                initial = cand
                rime = rest
                break

    parsed = _parse_nucleus_coda(rime, has_nasal)
    if parsed is None:
        # Unrecognized cluster (e.g. English/foreign token without [dfqrvwxyz] like "club" or "star").
        init_fb, rime_fb = _loanword_fallback_phones(base.replace("@", "o"))
        return PojSyllableAnalysis(
            raw=raw,
            initial_phone=init_fb,
            nucleus_coda_phones=rime_fb,
            tone=0,
            phonetic_class="LOANWORD",
            initial_class="loanword",
            coda_class="loanword",
            is_checked=False,
            is_nasalized=False,
            is_loanword=True,
        )

    phones, coda_class, is_checked = parsed
    resolved_tone = tone if tone else (4 if is_checked else 1)
    init_cls = _initial_class(initial)
    if phones and phones[0] in {"m_syl", "ng_syl"}:
        phonetic_class = "SYLLABIC_NASAL"
    else:
        suffix = "CHECKED" if is_checked else "OPEN"
        phonetic_class = f"{init_cls.upper()}_{suffix}"

    return PojSyllableAnalysis(
        raw=raw,
        initial_phone=initial,
        nucleus_coda_phones=phones,
        tone=resolved_tone,
        phonetic_class=phonetic_class,
        initial_class=init_cls,
        coda_class=coda_class,
        is_checked=is_checked,
        is_nasalized=has_nasal or coda_class == "nasal",
        is_loanword=False,
    )


def g2p_syllable(syllable: str) -> tuple[str, tuple[str, ...], int, str]:
    """Map an NFC POJ syllable to (initial_phone, nucleus_coda_phones, tone, phonetic_class)."""
    return analyze_syllable(syllable).as_tuple()


def to_mms_fa_token(syllable: str) -> str:
    """Convert a POJ syllable to an MMS_FA-compatible token (a-z + ') or '*' wildcard."""
    analysis = analyze_syllable(syllable)
    if analysis.is_loanword:
        return "*"
    cleaned = strip_tones(analysis.raw).casefold()
    cleaned = cleaned.replace("o\u0358", "oo").replace(SUPERSCRIPT_N, "nn")
    letters = "".join(ch for ch in cleaned if ("a" <= ch <= "z") or ch == "'")
    return letters if letters else "*"


def sofa_phonemes_for_syllables(
    syllables: Sequence[str],
    *,
    with_boundaries: bool = True,
    boundary_token: str = "SP",
) -> list[str]:
    """Export a flat SOFA-compatible phoneme sequence with optional SP/AP boundaries."""
    out: list[str] = [boundary_token] if with_boundaries else []
    for syl in syllables:
        analysis = analyze_syllable(syl)
        out.extend(analysis.phones)
    if with_boundaries:
        out.append(boundary_token)
    return out


def build_sofa_dictionary(syllables: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """Build a word/syllable -> phoneme-tuple dictionary for SOFA."""
    mapping: dict[str, tuple[str, ...]] = {"AP": ("AP",), "SP": ("SP",)}
    for syl in syllables:
        key = unicodedata.normalize("NFC", syl)
        if key and key not in mapping:
            mapping[key] = analyze_syllable(key).phones
    return mapping
