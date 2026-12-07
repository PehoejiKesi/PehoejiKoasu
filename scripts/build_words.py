#!/usr/bin/env python3
"""
build_words.py

Parse every songs/<slug>.md, segment the POJ lyric lines into words,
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

import json, os, re, string
from collections import Counter

REPO = "/Volumes/AI4TB/githubs/PehoejiKesi/PehoejiKoasu"
SONG_DIR = os.path.join(REPO, "songs")
OUT = os.path.join(REPO, "data", "words.json")

# Characters to strip from the start/end of a token.
STRIP = string.punctuation + "“”‘’「」『』（）—–…"

DIACRITIC_MAP = {
    'ā':'a','ē':'e','ī':'i','ō':'o','ū':'u',
    'á':'a','é':'e','í':'i','ó':'o','ú':'u',
    'à':'a','è':'e','ì':'i','ò':'o','ù':'u',
    'â':'a','ê':'e','î':'i','ô':'o','û':'u',
    'ǖ':'u','ǘ':'u','ǚ':'u','ǜ':'u','ṵ':'u','ṳ':'u',
    'o͘':'o','ⁿ':'n',
}
def normalize(word):
    w = word.lower()
    out = []
    for ch in w:
        out.append(DIACRITIC_MAP.get(ch, ch))
    return "".join(out)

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
        tokens.append(tok)
    return tokens

def main():
    counter = Counter()
    song_count = 0
    for fname in sorted(os.listdir(SONG_DIR)):
        if not fname.endswith(".md"):
            continue
        path = os.path.join(SONG_DIR, fname)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        lines = parse_poj_lines(text)
        for line in lines:
            for tok in segment(line):
                counter[tok] += 1
        song_count += 1

    words = [
        {"word": w, "count": c, "norm": normalize(w)}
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
        print(f"  {w['count']:>4}  {w['word']}  (norm={w['norm']})")
    print(f"wrote {OUT}")

if __name__ == "__main__":
    main()
