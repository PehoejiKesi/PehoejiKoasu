#!/usr/bin/env python3
"""Generate, validate and score syllable karaoke timing for the exact video cut."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_song(song_id):
    if not re.fullmatch(r"yt-[A-Za-z0-9_-]{11}", song_id):
        raise ValueError(f"Invalid song ID: {song_id!r}")
    source = (ROOT / "songs" / f"{song_id}.md").read_text(encoding="utf-8")
    video_id = re.search(r"^videoId:\s*([\w-]{11})\s*$", source, flags=re.M)
    if not video_id:
        raise ValueError(f"No YouTube video ID in {song_id}.md")
    if song_id != f"yt-{video_id[1]}":
        raise ValueError(f"Song ID and YouTube video ID differ in {song_id}.md")
    lines = []
    for match in re.finditer(r"^\[(\d+):(\d{2})\][ \t]*(.+)$", source, flags=re.M):
        minutes, seconds, text = match.groups()
        lines.append((int(minutes) * 60 + int(seconds), text.split(" | ", 1)[0].strip()))
    return video_id[1], lines


def tokens(text):
    """Match the player’s runs of Unicode letters, marks and numbers."""
    offset = 0
    for word in re.findall(r"\S+", text):
        part = []
        for char in word:
            if unicodedata.category(char)[0] in "LMN":
                part.append(char)
            elif part:
                yield "".join(part), offset
                part.clear()
        if part:
            yield "".join(part), offset
        offset += 1


def lyric_line(text, spans, source):
    syllables = [item for item, _ in tokens(text)]
    if len(syllables) != len(spans):
        raise ValueError(f"Expected {len(syllables)} syllables in {text!r}, got {len(spans)}")
    return {
        "text": text,
        "source": source,
        "syllables": [
            {"text": item, "start": round(start, 3), "end": round(end, 3)}
            for item, (start, end) in zip(syllables, spans)
        ],
    }


def draft(song_id, video_id, lines):
    return {"songId": song_id, "videoId": video_id, "mode": "syllable", "status": "draft", "lines": lines}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def normalized(text):
    return unicodedata.normalize("NFC", text)


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate(data, song_id, video_id, lyrics):
    if (data["songId"], data["videoId"], data["mode"]) != (song_id, video_id, "syllable"):
        raise ValueError("Timing belongs to a different song or video")
    status = data["status"]
    if status not in {"draft", "reviewed"}:
        raise ValueError("Timing status must be draft or reviewed")
    if len(data["lines"]) != len(lyrics):
        raise ValueError("Timing and lyric line counts differ")

    previous_end = 0
    for index, (line, (_, text)) in enumerate(zip(data["lines"], lyrics), 1):
        if line is None and status == "draft":
            continue
        if line is None or normalized(line["text"]) != normalized(text):
            raise ValueError(f"Line {index}: missing or mismatched lyrics")
        expected = [item for item, _ in tokens(text)]
        units = line["syllables"]
        if not expected or [normalized(unit["text"]) for unit in units] != list(map(normalized, expected)):
            raise ValueError(f"Line {index}: syllables do not match the POJ lyrics")
        for unit in units:
            start, end = unit["start"], unit["end"]
            if not (valid_number(start) and valid_number(end) and previous_end <= start < end):
                raise ValueError(f"Line {index}: invalid or overlapping span {unit}")
            previous_end = end


def word_projection(data):
    lines = []
    for line in data["lines"]:
        if line is None:
            lines.append(None)
            continue
        text = line["text"]
        written_words = text.split()
        groups = {}
        for (_, offset), unit in zip(tokens(text), line["syllables"]):
            if offset not in groups:
                groups[offset] = {"text": written_words[offset], "start": unit["start"], "end": unit["end"]}
            else:
                groups[offset]["end"] = unit["end"]
        words = list(groups.values())
        lines.append({"start": words[0]["start"], "end": words[-1]["end"], "words": words})
    return {
        "songId": data["songId"], "videoId": data["videoId"], "mode": "word",
        "status": data["status"], "method": "derived-from-syllables", "lines": lines,
    }


def probe_frame_times(video):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
        "-show_streams", "-show_entries",
        "frame=best_effort_timestamp_time:stream=width,height,time_base,start_time",
        "-of", "json", str(video),
    ], text=True)
    data = json.loads(result)
    stream = data["streams"][0]
    if float(stream.get("start_time", 0)) != 0:
        raise ValueError("Video must start at time zero on the same timeline as the embed")
    return (stream["width"], stream["height"]), [
        float(frame["best_effort_timestamp_time"]) for frame in data["frames"]
    ]


def fill_mask(frames, rgb_bounds):
    if rgb_bounds is not None:
        lower, upper = rgb_bounds
        return ((frames >= lower) & (frames <= upper)).all(axis=3)

    red, green, blue = frames.astype("int16").transpose(3, 0, 1, 2)
    return (blue > 100) & (blue > green + 38) & (red > green + 2) & (blue > red + 24)


def decode_frames(video, crop, count, rgb_bounds):
    import numpy as np

    x, y, width, height = crop
    frames = np.empty((count, height, width), dtype=bool)
    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(video),
        "-map", "0:v:0", "-vf", f"crop={width}:{height}:{x}:{y}", "-fps_mode", "passthrough",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        for offset in range(0, count, 24):
            size = min(24, count - offset)
            pixels = process.stdout.read(size * width * height * 3)
            if len(pixels) != size * width * height * 3:
                raise ValueError("Decoded frame count differs from the recorded frame timestamps")
            rgb = np.frombuffer(pixels, dtype=np.uint8).reshape(size, height, width, 3)
            frames[offset:offset + size] = fill_mask(rgb, rgb_bounds)
        if process.stdout.read(1) or process.wait():
            raise ValueError("Decoded frame count differs from the recorded frame timestamps")
    return frames


def stable_crossing(values, threshold):
    for index in range(len(values) - 2):
        if min(values[index:index + 3]) >= threshold:
            return index
    raise ValueError("no stable color change")


def sweep(frames, times, glyph, before, after, after_duration):
    import numpy as np

    x, y, width, height = glyph
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > frames.shape[2] or y + height > frames.shape[1]:
        raise ValueError("glyph box leaves the subtitle crop")
    start, end = np.searchsorted(times, (before - 0.17, after + after_duration))
    region = frames[start:end, y:y + height, x:x + width]
    left = times[start:end] <= before
    right = times[start:end] >= after
    if left.sum() < 3 or right.sum() < 3:
        raise ValueError("before/after references need at least three frames")
    changed = (region[left].mean(axis=0) <= 0.30) & (region[right].mean(axis=0) >= 0.65)
    if changed.sum() < 12:
        raise ValueError("insufficient color change between reference frames")
    coverage = region[:, changed].mean(axis=1)
    onset = stable_crossing(coverage, 0.17)
    finish = stable_crossing(coverage, 0.86)
    if left[onset] or finish <= onset:
        raise ValueError("color was already changing at the reference or the sweep was too short")
    return float(times[start + onset]), float(times[start + finish])


def screen_glyph_boxes(track, layout):
    """Keep glyph regions on the single row or column assigned to this lyric."""
    axis = track.get("axis", "horizontal")
    if axis not in {"horizontal", "vertical"}:
        raise ValueError("axis must be horizontal or vertical")
    vertical = axis == "vertical"
    x, y, count = track["row"]
    advance = layout["advance"]
    width = layout.get("glyphWidth", advance)
    height = layout["glyphHeight"]
    boxes = []
    for cell in range(count):
        offset = cell * advance
        if cell >= track.get("gapAt", count):
            offset += track.get("extraGap", 0)
        boxes.append([x, y + offset, width, height] if vertical else [x + offset, y, width, height])
    for cell, box in track.get("glyphs", {}).items():
        left, top, box_width, box_height = box
        same_line = x <= left and left + box_width <= x + width if vertical else (
            y <= top and top + box_height <= y + height
        )
        if not same_line:
            raise ValueError(f"Glyph {int(cell) + 1} crosses into a different screen {axis} line")
        boxes[int(cell)] = box
    return boxes


def screen_draft(song_id, video_id, lyrics, video, layout):
    import numpy as np

    if layout["videoId"] != video_id:
        raise ValueError("Screen layout belongs to another video")
    tracks = layout["lines"]
    glyph_boxes = {}
    for key, track in tracks.items():
        index = int(key)
        if str(index) != key or not 1 <= index <= len(lyrics):
            raise ValueError(f"Screen line number {key} does not match the lyric file")
        if not isinstance(track, dict):
            raise ValueError(f"Line {index}: use one screen row or column per lyric line")
        boxes = screen_glyph_boxes(track, layout)
        expected = sum(1 for _ in tokens(lyrics[index - 1][1]))
        if not expected or len(boxes) != expected:
            raise ValueError(f"Line {index}: {len(boxes)} screen glyphs for {expected} POJ syllables")
        glyph_boxes[key] = boxes

    dimensions, times = probe_frame_times(video)
    if tuple(layout["frameSize"]) != dimensions:
        raise ValueError("The frame size differs from the layout")
    crop = layout["crop"]
    x, y, width, height = crop
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > dimensions[0] or y + height > dimensions[1]:
        raise ValueError("The subtitle crop must fit the frame")
    frames = decode_frames(video, crop, len(times), layout.get("fillRgbBounds"))
    times = np.asarray(times)
    result = []
    for index, (_, text) in enumerate(lyrics, 1):
        key = str(index)
        if key not in tracks:
            print(f"Line {index}: no usable screen sweep")
            result.append(None)
            continue
        track = tracks[key]
        before, after = track["reference"]
        try:
            observed = []
            for cell, box in enumerate(glyph_boxes[key], 1):
                try:
                    observed.append(sweep(frames, times, box, before, after, track.get("afterDuration", .20)))
                except ValueError as error:
                    raise ValueError(f"near {before:.2f} s, glyph {cell}: {error}") from error
            starts, finishes = zip(*observed)
            ends = (*starts[1:], finishes[-1])
            if any(start >= end for start, end in zip(starts, ends)):
                raise ValueError("color cues overlap or appear out of order")
            result.append(lyric_line(text, list(zip(starts, ends)), "screen-color-sweep"))
        except ValueError as error:
            print(f"Line {index}: {error}")
            result.append(None)
    return draft(song_id, video_id, result)


def audio_draft(song_id, video_id, lyrics, wav, base):
    from align_word_timecodes import (
        align_line_syllables_dp, extract_vocal_features, load_ocr_events, match_ocr_end,
        syllable_phonetic_weight,
    )

    energy, onset, hop, duration = extract_vocal_features(wav)
    ocr = load_ocr_events(song_id)
    result = list(base["lines"]) if base else [None] * len(lyrics)
    for index, (start, text) in enumerate(lyrics):
        if result[index] is not None:
            continue
        next_start = lyrics[index + 1][0] if index + 1 < len(lyrics) else None
        syllables = list(tokens(text))
        if not syllables:
            continue
        window_start = max(0, start - .25, result[index - 1]["syllables"][-1]["end"] if index and result[index - 1] else 0)
        next_timing = result[index + 1] if index + 1 < len(result) else None
        limit = next_timing["syllables"][0]["start"] if next_timing else next_start
        ocr_end = match_ocr_end(start, next_start, ocr)
        window_end = min(duration, limit if limit is not None else duration,
                         ocr_end if ocr_end is not None else start + max(3.5, len(syllables) * .65))
        if window_end <= window_start:
            continue
        priors = []
        for i, (item, word) in enumerate(syllables):
            word_start = i == 0 or word != syllables[i - 1][1]
            word_end = i == len(syllables) - 1 or word != syllables[i + 1][1]
            priors.append({"weight": syllable_phonetic_weight(item, word_end, i == len(syllables) - 1, False),
                           "is_word_start": word_start})
        spans = align_line_syllables_dp(window_start, window_end, priors, energy, onset, hop)
        if spans and spans[0][0] >= window_start - hop and spans[-1][1] <= window_end + hop:
            spans = [(max(a, window_start), min(b, window_end)) for a, b in spans]
            if all(b - a >= .001 for a, b in spans):
                result[index] = lyric_line(text, spans, "audio-onset-estimate")
    return draft(song_id, video_id, result)


def score(data, reference):
    if data["videoId"] != reference["videoId"] or data["songId"] != reference["songId"]:
        raise ValueError("Reference must use the exact same song and video")
    errors = []
    marks = reference["onsets"]
    seen = set()
    if not marks:
        raise ValueError("Provide independently marked audible onsets")
    for mark in marks:
        line_index, syllable_index = mark["line"], mark["syllable"]
        key = (line_index, syllable_index)
        if key in seen or not 1 <= line_index <= len(data["lines"]) or syllable_index < 1:
            raise ValueError(f"Invalid or duplicate reference mark {key}")
        seen.add(key)
        if not valid_number(mark["time"]) or mark["time"] < 0:
            raise ValueError(f"Invalid reference time at {key}")
        line = data["lines"][line_index - 1]
        if line is not None and syllable_index <= len(line["syllables"]):
            item = line["syllables"][syllable_index - 1]
            if normalized(mark["text"]) != normalized(item["text"]):
                raise ValueError(f"Mismatched reference text at {key}")
            errors.append(abs(mark["time"] - item["start"]))
    within = sum(error <= .150 + 1e-9 for error in errors)
    print(f"{within}/{len(marks)} onsets within 150 ms ({within / len(marks):.1%}); {len(marks) - len(errors)} missing")
    return within / len(marks) >= .90


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("screen", "audio", "export", "score"):
        command = commands.add_parser(name)
        command.add_argument("song_id")
        if name in {"screen", "audio"}:
            command.add_argument("media", type=Path)
            command.add_argument("output", type=Path)
            if name == "screen":
                command.add_argument("--layout", type=Path, required=True)
            else:
                command.add_argument("--base", type=Path)
        else:
            command.add_argument("timing", type=Path)
            command.add_argument("output" if name == "export" else "reference", type=Path)

    args = parser.parse_args()
    try:
        video_id, lyrics = read_song(args.song_id)

        if args.command == "screen":
            data = screen_draft(args.song_id, video_id, lyrics, args.media, read_json(args.layout))
        elif args.command == "audio":
            base = read_json(args.base) if args.base else None
            if base:
                validate(base, args.song_id, video_id, lyrics)
            data = audio_draft(args.song_id, video_id, lyrics, args.media, base)
        else:
            data = read_json(args.timing)
        validate(data, args.song_id, video_id, lyrics)

        if args.command == "score":
            return 0 if score(data, read_json(args.reference)) else 1
        if args.command == "export":
            if data["status"] == "draft" and args.output.resolve().parent == ROOT / "songs-words":
                raise ValueError("Export draft word timing outside songs-words until it has been reviewed")
            data = word_projection(data)
        write_json(args.output, data)
        return 0
    except (ValueError, IndexError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
