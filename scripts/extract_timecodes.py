#!/usr/bin/env python3
"""
extract_timecodes.py

Download YouTube auto-captions (VTT) for each song and emit timestamped
segments that can be matched to POJ lyrics.

Usage:
    python3 extract_timecodes.py          # all songs
    python3 extract_timecodes.py little-umbrella   # one song

Output:  scripts/timecodes/<slug>.json
  { "videoId": "...", "segments": [ {"start": 25.0, "end": 35.0, "text": "..."}, ... ] }
"""

import json
import os
import subprocess
import sys
import tempfile
import re

REPO = "/Volumes/AI4TB/githubs/PehoejiKesi/PehoejiKoasu"
SONGS = [
    ("wu-zi-de-qing-pi",          "Jb3z-jMUdBk"),
    ("waves-wandering",           "Yab1kdVR8KE"),
    ("song-of-life",              "DeDYZk992Lg"),
    ("rift",                      "pFcTW7j1K0E"),
    ("sound-of-rainfall",         "y1yEIgpq7GY"),
    ("ruthless",                  "hsqdQa_fUzY"),
    ("please-take-care",          "z4HoPNWrmRY"),
    ("no-reason-to-love",         "lWpzoG_r9Xc"),
    ("express-love-letter",       "PaAQlKhJbH4"),
    ("grandmas-words",            "FgsSsyIETTk"),
    ("dream-love-words",          "YnpsrgZS4FQ"),
    ("you-chou",                  "N0_1iFy91bc"),
    ("love-hurts",                "wCRJwwxFNNY"),
    ("nothing-can-stop",          "wv3010ZfMxI"),
    ("chia-moe-nan-a",            "oGjSgb1c5fs"),
    ("wu-mian",                   "wQbA60qD7rA"),
    ("rootless-sunflower",        "0vEbSYjqYmw"),
    ("ke-au",                     "fSjAyvVu4A4"),
    ("come-back-to-me",           "gn270DyRon4"),
    ("little-umbrella",           "XaGs8W6MNpM"),
    ("tearful-cha-cha",           "bguNfb1Owq4"),
]

OUTDIR = os.path.join(REPO, "scripts", "timecodes")


def vtt_time(s):
    """Convert VTT timestamp HH:MM:SS.mmm to seconds (float)."""
    m = re.match(r"(\d+):(\d{2}):(\d{2})\.(\d{3})", s)
    if not m:
        return None
    h, mi, sec, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return h * 3600 + mi * 60 + sec + ms / 1000.0


def parse_vtt(text):
    segments = []
    blocks = re.split(r"\n\s*\n", text.strip())
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        time_line = None
        text_lines = []
        for ln in lines:
            if "-->" in ln:
                time_line = ln
            elif ln.strip() and not ln.startswith("WEBVTT") and not ln.startswith("Kind:"):
                text_lines.append(ln.strip())
        if not time_line or not text_lines:
            continue
        parts = time_line.split("-->")
        start = vtt_time(parts[0].strip())
        end = vtt_time(parts[1].strip())
        if start is None or end is None:
            continue
        segments.append({
            "start": round(start, 3),
            "end": round(end, 3),
            "text": " ".join(text_lines),
        })
    return segments


def download_subs(video_id, slug):
    """Download zh auto-captions VTT for a video. Returns parsed segments or None."""
    tmpdir = tempfile.mkdtemp()
    outbase = os.path.join(tmpdir, "subs")
    url = f"https://www.youtube.com/watch?v={video_id}"
    cmd = [
        "yt-dlp",
        "--write-auto-subs",
        "--sub-lang", "zh",
        "--sub-format", "vtt",
        "--skip-download",
        "-o", outbase + ".%(ext)s",
        url,
    ]
    try:
        subprocess.run(cmd, cwd=tmpdir, capture_output=True, check=True, timeout=120)
    except subprocess.TimeoutExpired:
        print(f"  [timeout] {slug}")
        return None
    except subprocess.CalledProcessError as e:
        print(f"  [error] {slug}: {e.stderr.decode() if e.stderr else e}")
        return None

    vtt_path = outbase + ".zh.vtt"
    if not os.path.exists(vtt_path):
        vtts = [f for f in os.listdir(tmpdir) if f.endswith(".vtt")]
        if not vtts:
            print(f"  [no-subs] {slug}")
            return None
        vtt_path = os.path.join(tmpdir, vtts[0])

    with open(vtt_path, encoding="utf-8") as f:
        text = f.read()
    return parse_vtt(text)


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    targets = sys.argv[1:] if len(sys.argv) > 1 else [s[0] for s in SONGS]
    song_map = {slug: vid for slug, vid in SONGS}

    for slug in targets:
        vid = song_map.get(slug)
        if not vid:
            print(f"[skip] unknown slug: {slug}")
            continue
        print(f"== {slug} ({vid}) ==")
        segs = download_subs(vid, slug)
        if not segs:
            continue
        out = {"videoId": vid, "segments": segs}
        outpath = os.path.join(OUTDIR, slug + ".json")
        with open(outpath, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"  wrote {outpath} ({len(segs)} segments)")
        for s in segs[:3]:
            print(f"    [{s['start']:>7.2f}-{s['end']:>7.2f}] {s['text'][:60]}")


if __name__ == "__main__":
    main()
