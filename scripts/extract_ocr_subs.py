#!/usr/bin/env python3
"""
extract_ocr_subs.py

Extract deduplicated on-screen burned-in subtitle events (start_sec, end_sec, text, hanji)
for all 21 songs using yt-dlp (360p) + ffmpeg (1 fps bottom crop) + macOS Vision OCR.
Saves cached results to scripts/ocr-subs/<song-id>.json so alignment can be iterated rapidly
without re-downloading videos.
"""

import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POJ_JSON = os.path.join(REPO, "scripts", "poj-lyrics", "poj-lyrics.json")
OUT_DIR = os.path.join(REPO, "scripts", "ocr-subs")
CACHE_BIN = os.path.join(tempfile.gettempdir(), "pehoeji_vision_ocr")

# Reuse Swift Vision OCR compiler from ocr_timecodes.py
sys.path.insert(0, os.path.join(REPO, "scripts"))
from ocr_timecodes import ensure_vision_ocr_binary, clean_hanji


def extract_frames_ocr(video_id):
    ocr_bin = ensure_vision_ocr_binary()
    tmpdir = tempfile.mkdtemp(prefix="poj_ocr_sub_")
    try:
        video_path = os.path.join(tmpdir, "video.mp4")
        frames_dir = os.path.join(tmpdir, "frames")
        os.makedirs(frames_dir, exist_ok=True)

        url = f"https://www.youtube.com/watch?v={video_id}"
        dl_cmd = [
            "yt-dlp",
            "--js-runtimes", "node",
            "--remote-components", "ejs:github",
            "-f", "worst[height>=360][ext=mp4]/worst[height>=240][ext=mp4]/worst[height>=240]/worst",
            "-o", video_path,
            "--no-playlist",
            "--quiet",
            url,
        ]
        subprocess.run(dl_cmd, check=True, timeout=180)

        # Crop bottom 34% where burned-in subtitles appear, 1 fps
        ff_cmd = [
            "ffmpeg",
            "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-vf", "fps=1,crop=iw:ih*0.34:0:ih*0.66",
            "-q:v", "4",
            os.path.join(frames_dir, "frame_%04d.jpg"),
        ]
        subprocess.run(ff_cmd, check=True, timeout=120)

        res = subprocess.run([ocr_bin, frames_dir], check=True, capture_output=True, text=True, timeout=180)
        return json.loads(res.stdout)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def is_noise_text(hanji, raw):
    """Filter channel watermarks, cover titles, subscribe cards, etc."""
    if not hanji and not raw.strip():
        return True
    # Common non-lyric UI strings in Tristan H. videos
    noise_patterns = [
        r"訂閱", r"按讚", r"分享", r"頻道", r"感謝收看", r"追蹤", r"開啟小鈴鐺",
        r"原唱", r"翻唱", r"吉他", r"編曲", r"詞曲", r"作詞", r"作曲",
        r"外國人唱", r"美國女生唱", r"崔璀璨", r"Tristan", r"SUBSCRIBE", r"COVER",
    ]
    if hanji and len(hanji) <= 1:
        return True
    for pat in noise_patterns:
        if re.search(pat, raw, re.I):
            # Only treat as noise if it's mostly credits/channel text
            if len(hanji) <= 14 or re.search(r"訂閱|按讚|感謝收看|原唱|作詞|作曲|編曲|吉他|崔璀璨|外國人唱", raw):
                return True
    return False


def group_subtitle_events(frames):
    """Collapse consecutive frames showing the same on-screen subtitle into timed events."""
    events = []
    cur = None

    for fr in frames:
        sec = fr["sec"]
        raw = fr["text"].strip()
        han = clean_hanji(raw)
        if not han or is_noise_text(han, raw):
            # Allow a 1-second OCR drop-out gap only if next frame matches
            if cur is not None and sec - cur["end"] > 1:
                events.append(cur)
                cur = None
            continue

        if cur is None:
            cur = {"start": sec, "end": sec, "hanji": han, "raw": raw, "samples": [han]}
        else:
            sim = difflib.SequenceMatcher(None, cur["hanji"], han).ratio()
            # Same subtitle if high similarity OR one contains the other (slight OCR jitter)
            same = (sim >= 0.68) or (len(han) >= 3 and (han in cur["hanji"] or cur["hanji"] in han))
            if same and (sec - cur["end"] <= 2):
                cur["end"] = sec
                cur["samples"].append(han)
                # Keep the longest/cleanest OCR read as representative
                if len(han) > len(cur["hanji"]):
                    cur["hanji"] = han
                    cur["raw"] = raw
            else:
                events.append(cur)
                cur = {"start": sec, "end": sec, "hanji": han, "raw": raw, "samples": [han]}

    if cur is not None:
        events.append(cur)

    # Drop single-frame 1s flashes that look like OCR glitches unless >= 3 CJK chars
    cleaned = []
    for ev in events:
        dur = ev["end"] - ev["start"] + 1
        if dur < 2 and len(ev["hanji"]) < 4:
            continue
        # Pick modal/longest sample
        del ev["samples"]
        cleaned.append(ev)
    return cleaned


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(POJ_JSON, encoding="utf-8") as f:
        songs = json.load(f)

    targets = sys.argv[1:] if len(sys.argv) > 1 else [s["songId"] for s in songs]
    by_song_id = {s["songId"]: s for s in songs}

    for song_id in targets:
        item = by_song_id.get(song_id)
        if not item:
            print(f"[skip] {song_id}")
            continue
        out_path = os.path.join(OUT_DIR, f"{song_id}.json")
        if os.path.exists(out_path) and "--force" not in sys.argv:
            print(f"[cached] {song_id}")
            continue
        vid = item["videoId"]
        print(f"Extracting {song_id} ({vid})...", flush=True)
        try:
            frames = extract_frames_ocr(vid)
            events = group_subtitle_events(frames)
            payload = {
                "songId": song_id,
                "videoId": vid,
                "title": item["title"],
                "frameCount": len(frames),
                "events": events,
                "frames": frames,
            }
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print(f"  -> {len(frames)} frames, {len(events)} subtitle events", flush=True)
        except Exception as e:
            print(f"  [ERROR] {song_id}: {e}", flush=True)


if __name__ == "__main__":
    main()
