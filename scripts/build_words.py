#!/usr/bin/env python3
"""
build_words.py

Parse every songs/<song-id>.md, segment the POJ lyric lines into words,
count frequencies, and write data/words.json.

POJ (Pe̍h-ōe-jī) is Latin-based with spaces between words, so we split on
whitespace, strip surrounding punctuation, and keep hyphenated enclitics
(e.g. tsit-ê) as single tokens. We also emit a diacritic-normalized form
for matching/search.

Output: data/words.json
  {
    "totalTokens": N,
    "uniqueWords": M,
    "words": [
      {"word": "tsit", "count": 42, "norm": "tsit"},
      {"word": "ê", "count": 31, "norm": "e"},
      ...
    ]  // sorted by count desc, then word asc
  }
"""

import json, os, re, string, unicodedata
from collections import Counter, defaultdict

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SONG_DIR = os.path.join(REPO, "songs")
OUT = os.path.join(REPO, "data", "words.json")

# Characters to strip from the start/end of a token.
STRIP = string.punctuation + "“”‘’「」『』（）—–…~"

def normalize(word):
    """Strip POJ tone marks, U+0358 dot-right, and map ⁿ -> n for diacritic-free search."""
    nfd = unicodedata.normalize("NFD", word.lower())
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped.replace("ⁿ", "n").replace("ᴺ", "n")

def parse_poj_lines(text):
    """Return list of POJ text strings (one per [M:SS] line), stripping hanji gloss."""
    lines = []
    body = text
    fm = re.match(r"---\r?\n([\s\S]*?)\r?\n---", text)
    if fm:
        body = text[fm.end():]
    for raw in body.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^\[[^\]]+\]\s*(.*)$", line)
        if not m:
            continue
        content = m.group(1)
        # drop hanji gloss after ' | '
        if " | " in content:
            content = content.split(" | ", 1)[0]
        lines.append(content.strip())
    return lines

def segment(text):
    """Split POJ text into word tokens."""
    tokens = []
    for part in text.split():
        # remove surrounding punctuation
        tok = part.strip(STRIP)
        if not tok:
            continue
        # skip pure digits/time remnants
        if re.fullmatch(r"[\d:\[\]]+", tok):
            continue
        tokens.append(unicodedata.normalize("NFC", tok.lower()))
    return tokens

def main():
    counter = Counter()
    word_songs = defaultdict(set)
    song_count = 0
    for fname in sorted(os.listdir(SONG_DIR)):
        if not fname.endswith(".md"):
            continue
        song_id = fname[:-3]
        path = os.path.join(SONG_DIR, fname)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        lines = parse_poj_lines(text)
        for line in lines:
            for tok in segment(line):
                counter[tok] += 1
                word_songs[tok].add(song_id)
        song_count += 1

    words = [
        {
            "word": w,
            "count": c,
            "songCount": len(word_songs[w]),
            "songs": sorted(word_songs[w]),
            "norm": normalize(w),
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
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"processed {song_count} songs")
    print(f"total tokens: {data['totalTokens']}, unique words: {data['uniqueWords']}")
    print("top 20:")
    for w in words[:20]:
        print(f"  {w['count']:>4} ({w['songCount']:>2} songs)  {w['word']}  (norm={w['norm']})")
    print(f"wrote {OUT}")

if __name__ == "__main__":
    main()
