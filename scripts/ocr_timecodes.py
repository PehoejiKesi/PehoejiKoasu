#!/usr/bin/env python3
"""
ocr_timecodes.py

Check or update [M:SS] lyric timecodes by reading burned-in on-screen
Traditional Chinese / POJ subtitles directly from each YouTube video.

Pipeline:
  1. Download a compact 360p stream via yt-dlp to a temporary folder.
  2. Extract the bottom 30% subtitle region at 1 fps with ffmpeg.
  3. OCR every frame with macOS Apple Vision (VNRecognizeTextRequest, zh-Hant + en-US).
  4. Monotonically align the OCR timeline against reference Hanji (from
     scripts/poj-lyrics/poj-lyrics.json) or POJ text to find when each line
     first appears on screen.

Usage:
  python3 scripts/ocr_timecodes.py yt-Jb3z-jMUdBk            # check & print diff
  python3 scripts/ocr_timecodes.py yt-Jb3z-jMUdBk --apply    # update songs/<song-id>.md
  python3 scripts/ocr_timecodes.py --all --apply               # update all songs with references
"""

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SONG_DIR = os.path.join(REPO, "songs")
POJ_JSON = os.path.join(REPO, "scripts", "poj-lyrics", "poj-lyrics.json")
CACHE_BIN = os.path.join(tempfile.gettempdir(), "pehoeji_vision_ocr")

SWIFT_OCR_SRC = r"""
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("Usage: vision_ocr <frames_dir>\n", stderr)
    exit(1)
}
let dir = args[1]
let fm = FileManager.default
guard let files = try? fm.contentsOfDirectory(atPath: dir).filter({ $0.hasSuffix(".jpg") }).sorted() else {
    fputs("Failed to list frames dir\n", stderr)
    exit(1)
}

var results: [[String: Any]] = []
for name in files {
    let path = (dir as NSString).appendingPathComponent(name)
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        continue
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hant", "en-US"]
    req.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    let lines = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    // Filename frame_0001.jpg -> sec = 0 (ffmpeg 1-indexed)
    let digits = name.components(separatedBy: CharacterSet.decimalDigits.inverted).joined()
    let sec = max(0, (Int(digits) ?? 1) - 1)
    results.append(["sec": sec, "text": lines.joined(separator: " ")])
}

if let data = try? JSONSerialization.data(withJSONObject: results, options: []),
   let str = String(data: data, encoding: .utf8) {
    print(str)
}
"""


def ensure_vision_ocr_binary():
    if os.path.exists(CACHE_BIN):
        return CACHE_BIN
    src_path = CACHE_BIN + ".swift"
    with open(src_path, "w", encoding="utf-8") as f:
        f.write(SWIFT_OCR_SRC)
    subprocess.run(
        ["swiftc", "-O", src_path, "-o", CACHE_BIN],
        check=True,
        capture_output=True,
    )
    return CACHE_BIN


def fmt_ts(sec):
    sec = max(0, int(round(sec)))
    return f"{sec // 60}:{sec % 60:02d}"


def parse_ts(s):
    m = re.match(r"^(\d+):(\d{2})$", s.strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def clean_hanji(s):
    return "".join(ch for ch in (s or "") if "\u4e00" <= ch <= "\u9fff")


def clean_latin(s):
    return re.sub(r"[^a-z]+", " ", (s or "").lower()).strip()


def line_similarity(ref_hanji, ref_poj, ocr_text):
    oh = clean_hanji(ocr_text)
    best = 0.0
    if ref_hanji and oh:
        # Check sliding window overlap of CJK characters (handles multi-line burned-in subs)
        if len(ref_hanji) >= 2:
            # Character overlap + sequence matcher
            m = difflib.SequenceMatcher(None, ref_hanji, oh)
            match_chars = sum(block.size for block in m.get_matching_blocks())
            cov = match_chars / max(1, len(ref_hanji))
            # Also check first 6 chars (when a long lyric line splits across 2 subtitle screens)
            prefix = ref_hanji[: min(8, len(ref_hanji))]
            pm = difflib.SequenceMatcher(None, prefix, oh)
            p_chars = sum(block.size for block in pm.get_matching_blocks())
            p_cov = p_chars / max(1, len(prefix))
            best = max(cov, p_cov * 0.92)
    if best < 0.35 and ref_poj:
        ol = clean_latin(ocr_text)
        rp = clean_latin(ref_poj)
        if ol and rp:
            m = difflib.SequenceMatcher(None, rp[:30], ol)
            best = max(best, m.ratio())
    return best


def ocr_video_subtitles(video_id):
    ocr_bin = ensure_vision_ocr_binary()
    tmpdir = tempfile.mkdtemp(prefix="poj_ocr_")
    try:
        video_path = os.path.join(tmpdir, "video.mp4")
        frames_dir = os.path.join(tmpdir, "frames")
        os.makedirs(frames_dir, exist_ok=True)

        url = f"https://www.youtube.com/watch?v={video_id}"
        dl_cmd = [
            "yt-dlp",
            "--js-runtimes", "node",
            "--remote-components", "ejs:github",
            "-f", "worst[height>=240][ext=mp4]/worst[height>=240]/worst",
            "-o", video_path,
            "--no-playlist",
            "--quiet",
            url,
        ]
        subprocess.run(dl_cmd, check=True, timeout=180)

        # Crop bottom 32% where burned-in subtitles appear, 1 frame per second
        ff_cmd = [
            "ffmpeg",
            "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-vf", "fps=1,crop=iw:ih*0.32:0:ih*0.68",
            "-q:v", "4",
            os.path.join(frames_dir, "frame_%04d.jpg"),
        ]
        subprocess.run(ff_cmd, check=True, timeout=120)

        res = subprocess.run([ocr_bin, frames_dir], check=True, capture_output=True, text=True, timeout=180)
        return json.loads(res.stdout)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def align_lines_monotonic(ref_lines, ocr_frames):
    """Find best monotonically increasing start second for each reference line."""
    matched = []
    cursor_sec = 0
    total_secs = len(ocr_frames)

    for idx, ref in enumerate(ref_lines):
        rh = clean_hanji(ref.get("hanji", ""))
        rp = ref.get("poj", "")

        # Score every frame from cursor_sec onward
        best_sec = None
        best_score = 0.0
        # Prefer earliest strong hit after cursor_sec (within reasonable forward window, or full remaining)
        for frame in ocr_frames:
            sec = frame["sec"]
            if sec < cursor_sec:
                continue
            sc = line_similarity(rh, rp, frame["text"])
            if sc > best_score:
                best_score = sc
                best_sec = sec
            # Early stop once we have a very strong match and score starts dropping
            if best_score >= 0.72 and sec >= (best_sec or 0) + 4 and sc < 0.35:
                break

        if best_sec is not None and best_score >= 0.42:
            # Walk backward 1-2s if the exact same subtitle started slightly earlier
            first_sec = best_sec
            while first_sec > cursor_sec:
                prev_sc = line_similarity(rh, rp, ocr_frames[first_sec - 1]["text"])
                if prev_sc >= max(0.45, best_score * 0.78):
                    first_sec -= 1
                else:
                    break
            matched.append((first_sec, round(best_score, 2), ocr_frames[first_sec]["text"][:50]))
            # Advance past the duration of this subtitle line (~4s) so repeated prefixes don't collide
            cursor_sec = first_sec + 4
        else:
            matched.append((None, round(best_score, 2), ""))
    return matched


def load_song_md(song_id):
    path = os.path.join(SONG_DIR, f"{song_id}.md")
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    lyric_rows = []
    video_id = None
    for idx, raw in enumerate(lines):
        m_vid = re.match(r"^videoId:\s*(\S+)", raw.strip())
        if m_vid:
            video_id = m_vid.group(1)
        m_ts = re.match(r"^\[(\d+:\d{2})\]\s*(.*)$", raw.strip())
        if m_ts:
            lyric_rows.append((idx, parse_ts(m_ts.group(1)), m_ts.group(2)))
    return path, lines, video_id, lyric_rows


def process_song(song_id, poj_by_song_id, apply=False):
    path, raw_lines, video_id, lyric_rows = load_song_md(song_id)
    item = poj_by_song_id.get(song_id)
    ref_lines = []
    if item and item.get("sources"):
        src_lines = item["sources"][0]["lines"]
        if len(src_lines) == len(lyric_rows):
            ref_lines = src_lines
    if not ref_lines:
        ref_lines = [{"poj": poj, "hanji": ""} for _, _, poj in lyric_rows]

    print(f"== {song_id} (videoId={video_id}, {len(lyric_rows)} lines) ==")
    ocr_frames = ocr_video_subtitles(video_id)
    non_empty = sum(1 for f in ocr_frames if f["text"].strip())
    print(f"  OCR extracted {len(ocr_frames)} frames ({non_empty} with on-screen text)")

    aligned = align_lines_monotonic(ref_lines, ocr_frames)
    matched_count = sum(1 for sec, _, _ in aligned if sec is not None)
    print(f"  Matched {matched_count}/{len(lyric_rows)} lines against on-screen subtitles:")

    # Fill any unmatched line by linear interpolation between matched neighbors
    filled_secs = [sec for sec, _, _ in aligned]
    for i, sec in enumerate(filled_secs):
        if sec is not None:
            continue
        prev_i = next((k for k in range(i - 1, -1, -1) if filled_secs[k] is not None), None)
        next_i = next((k for k in range(i + 1, len(filled_secs)) if filled_secs[k] is not None), None)
        if prev_i is not None and next_i is not None:
            frac = (i - prev_i) / (next_i - prev_i)
            filled_secs[i] = int(round(filled_secs[prev_i] + frac * (filled_secs[next_i] - filled_secs[prev_i])))
        elif prev_i is not None:
            filled_secs[i] = filled_secs[prev_i] + 5 * (i - prev_i)
        elif next_i is not None:
            filled_secs[i] = max(0, filled_secs[next_i] - 5 * (next_i - i))
        else:
            filled_secs[i] = lyric_rows[i][1]

    for i, ((line_idx, old_sec, poj), (ocr_sec, score, sample)) in enumerate(zip(lyric_rows, aligned)):
        new_sec = filled_secs[i]
        tag = f"OCR({score:.2f})" if ocr_sec is not None else "INTERP"
        print(f"  {i+1:2d}. [{fmt_ts(old_sec)}] -> [{fmt_ts(new_sec)}] {tag:10s} | {poj[:42]}  <= {sample[:28]}")

    if apply and matched_count >= max(3, len(lyric_rows) // 2):
        for i, (line_idx, _, poj) in enumerate(lyric_rows):
            raw_lines[line_idx] = f"[{fmt_ts(filled_secs[i])}] {poj}\n"
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(raw_lines)
        print(f"  UPDATED {path}")
    elif apply:
        print(f"  SKIPPED write (too few confident OCR hits: {matched_count}/{len(lyric_rows)})")


def main():
    parser = argparse.ArgumentParser(description="Check/update POJ lyric timecodes via on-screen subtitle OCR.")
    parser.add_argument("song_ids", nargs="*", help="Song IDs (e.g. yt-Jb3z-jMUdBk yt-pFcTW7j1K0E)")
    parser.add_argument("--all", action="store_true", help="Process all songs")
    parser.add_argument("--apply", action="store_true", help="Write updated timestamps to songs/<song-id>.md")
    args = parser.parse_args()

    with open(POJ_JSON, encoding="utf-8") as f:
        poj_by_song_id = {item["songId"]: item for item in json.load(f)}

    targets = sorted(poj_by_song_id.keys()) if args.all else args.song_ids
    if not targets:
        parser.print_help()
        sys.exit(1)

    for song_id in targets:
        process_song(song_id, poj_by_song_id, apply=args.apply)


if __name__ == "__main__":
    main()
