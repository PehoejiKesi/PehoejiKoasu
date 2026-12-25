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
            rests = unit.get("rests", [])
            if not isinstance(rests, list):
                raise ValueError(f"Line {index}: rests must be a list")
            last_rest = start
            for rest in rests:
                a, b = rest["start"], rest["end"]
                if not (valid_number(a) and valid_number(b) and last_rest < a < b < end):
                    raise ValueError(f"Line {index}: invalid or overlapping rest {rest}")
                last_rest = b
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


def fit_dense_durations(
    anchors,
    window_start,
    window_end,
    energy,
    hop,
):
    """Preserve dense 10 ms neural onset/release spans (SOFA) with quiet-tail trimming."""
    if not anchors:
        return None
    spans = []
    prev_end = window_start
    n = len(anchors)
    for i, (a, b) in enumerate(anchors):
        s = max(prev_end, float(a))
        e = min(window_end, max(s + 0.03, float(b)))
        if i + 1 < n:
            next_s = float(anchors[i + 1][0])
            if next_s > s + 0.03:
                e = min(e, next_s)
        if e - s < 0.025:
            return None
        # Trim clearly silent trailing tail while keeping neural onset intact
        earliest = math.ceil((s + 0.06) / hop)
        latest = math.floor(e / hop)
        if latest - earliest >= 12:
            peak = max(energy[round(s / hop):latest], default=0)
            quiet = max(0.06, float(peak) * 0.20)
            for frame in range(earliest, latest - 11):
                if max(energy[frame:latest - 3]) < quiet:
                    e = max(s + 0.045, frame * hop)
                    break
        spans.append((s, e))
        prev_end = e
    return spans


def fit_mms_durations(
    anchors,
    priors,
    window_start,
    window_end,
    energy,
    onset,
    hop,
    *,
    confidences=None,
    lock_threshold=0.40,
):
    from align_word_timecodes import align_line_syllables_dp, align_spans_with_locked_anchors

    # Keep true audible vocal attack/release timestamps (no hardcoded -200 ms shift);
    # the karaoke player applies +125 ms visual read-ahead on audio-aligned lines.
    starts = [max(a, window_start + i * .001) for i, (a, _) in enumerate(anchors)]
    start = starts[0]
    last_end = anchors[-1][1]
    tail = energy[math.ceil(last_end / hop):math.floor(window_end / hop)]
    before_tail = energy[max(0, round(last_end / hop) - 8):round(last_end / hop)]
    quiet = max(.06, float(before_tail.max()) * .20) if len(before_tail) else .06
    tail_limit = next(
        ((math.ceil(last_end / hop) + i) * hop for i in range(len(tail) - 7) if max(tail[i:i + 8]) < quiet),
        window_end,
    )
    end = min(window_end, max(last_end, min(last_end + .35, tail_limit)))
    # If per-syllable confidences contain both strong (>= lock_threshold) and weak/OOV spans,
    # lock strong CTC spans directly and DP-interpolate only the weak/OOV gaps between them.
    if (
        confidences is not None
        and len(confidences) == len(anchors)
        and any(c >= lock_threshold for c in confidences)
        and any(c < lock_threshold for c in confidences)
    ):
        spans = align_spans_with_locked_anchors(
            anchors,
            confidences,
            priors,
            window_start,
            end,
            energy,
            onset,
            hop,
            lock_threshold=lock_threshold,
        )
    else:
        # CTC blank frames can cover sustained vowels. Fit durations around the
        # onsets, and keep rests where the audio supports a sustained quiet gap.
        spans = align_line_syllables_dp(start, end, priors, energy, onset, hop, anchor_starts=starts)
    if not spans:
        return None
    spans[0] = (max(window_start, spans[0][0]), spans[0][1])
    spans[-1] = (spans[-1][0], min(window_end, max(spans[-1][0] + 0.055, end)))
    for i, (a, b) in enumerate(spans):
        conf = confidences[i] if confidences is not None and i < len(confidences) else 1.0
        if b - a < .045:
            return None
        if conf >= lock_threshold and abs(a - starts[i]) > .65:
            return None
        # Search for a quiet tail only after the model's last token and
        # leave room for a short pickup immediately before the next onset.
        earliest = math.ceil(max(a + .06, anchors[i][1]) / hop)
        latest = math.floor(b / hop)
        peak = max(energy[round(a / hop):latest], default=0)
        quiet = max(.06, float(peak) * .20)
        for frame in range(earliest, latest - 11):
            if max(energy[frame:latest - 3]) < quiet:
                spans[i] = (a, frame * hop)
                break
    return spans


def fit_isolated_fallback(priors, original_start, window_start, window_end, tag, features):
    from align_word_timecodes import align_line_syllables_dp, isolated_phrase_onset

    # Concentrate on fallback lines pinned to the search boundary without
    # moving a cue the original estimator found inside the window.
    if original_start - window_start > .04:
        return None
    energy, onset, hop, _ = features
    # The fallback accepts an attack up to .85 s after the lyric cue, so its
    # search must extend far enough to find attacks near that limit.
    attack = isolated_phrase_onset(energy, hop, tag, search_after=.90)
    if attack is None or attack < window_start or not .15 <= attack - original_start <= .85:
        return None
    if window_end - attack < len(priors) * .09:
        return None
    spans = align_line_syllables_dp(attack, window_end, priors, energy, onset, hop, fixed_start=True)
    if not spans:
        return None
    spans[0] = (attack, spans[0][1])
    spans[-1] = (spans[-1][0], min(spans[-1][1], window_end))
    return spans if all(b - a >= .055 for a, b in spans) else None


def duration_priors(syllables):
    from align_word_timecodes import syllable_phonetic_weight

    priors = []
    for i, (item, word) in enumerate(syllables):
        word_start = i == 0 or word != syllables[i - 1][1]
        word_end = i == len(syllables) - 1 or word != syllables[i + 1][1]
        priors.append({"weight": syllable_phonetic_weight(item, word_end, i == len(syllables) - 1, False),
                       "is_word_start": word_start})
    return priors


def resolved_bounds(result, index, default_end):
    """Return the nearest resolved line edges around ``index``: (previous end, next start).

    Lines that are still unresolved (``None``) are skipped, so a line can never be
    placed inside an earlier or later line just because its direct neighbor failed.
    """
    lower = next((line["syllables"][-1]["end"] for line in reversed(result[:index])
                  if line and line["syllables"]), 0)
    upper = next((line["syllables"][0]["start"] for line in result[index + 1:]
                  if line and line["syllables"]), default_end)
    return lower, upper


def is_duplicate_audio_track(original, candidate):
    """Reject a supplied vocal stem that is effectively the original mix."""
    import numpy as np

    sample_count = min(len(original), len(candidate))
    if sample_count == 0:
        return True
    stride = max(1, sample_count // 100_000)
    mix = np.asarray(original[:sample_count:stride], dtype=np.float64)
    stem = np.asarray(candidate[:sample_count:stride], dtype=np.float64)
    mix_rms = float(np.sqrt(np.mean(mix * mix)))
    stem_rms = float(np.sqrt(np.mean(stem * stem)))
    if mix_rms < 1e-8 or stem_rms < 1e-8:
        return False
    correlation = float(np.corrcoef(mix, stem)[0, 1])
    gain = stem_rms / mix_rms
    residual = float(np.sqrt(np.mean((stem - mix) ** 2)) / mix_rms)
    return correlation >= .9995 and .97 <= gain <= 1.03 and residual <= .04


def retains_vocal_coverage(before, after, energy, hop):
    """Reject a context path that cuts off a clear part of the original phrase."""
    import numpy as np

    old_start, old_end = before[0]["start"], before[-1]["end"]
    start, end = after[0][0], after[-1][1]
    first = max(0, round(min(start, old_start) / hop))
    last = min(len(energy), round(max(end, old_end) / hop))
    if first >= last:
        return False
    threshold = max(.065, float(np.quantile(energy[first:last], .85)) * .22)

    def voiced_seconds(a, b):
        return np.count_nonzero(energy[round(a / hop):round(b / hop)] >= threshold) * hop

    lost_start = voiced_seconds(old_start, min(start, old_end))
    lost_end = voiced_seconds(max(end, old_start), old_end)
    if max(lost_start, lost_end) > .18:
        return False

    largest_shift = max(abs(a - unit["start"]) for (a, _), unit in zip(after, before))
    if largest_shift <= .65:
        return True
    # A context path may move syllables within the same phrase when the old
    # boundaries leave quiet tails. Accept it when almost no voiced audio is
    # lost at either outside edge, even if the internal boundaries move farther.
    if lost_start <= .05 and lost_end <= .05:
        return True
    added = voiced_seconds(start, min(end, old_start)) + voiced_seconds(max(start, old_end), end)
    return added - lost_start - lost_end >= .25


def retry_with_neighbor_context(lyrics, result, aligner, samples, features, base=None):
    """Try the lyric and a neighboring line together when a single-line match failed."""
    energy, onset, hop, duration = features
    phrases = [list(tokens(text)) for _, text in lyrics]
    for index, line in enumerate(result):
        if not line or line.get("source") not in ("audio-onset-estimate", "audio-vocal-onset"):
            continue
        if base and base["lines"][index] is not None:
            continue
        lower, upper = resolved_bounds(result, index, duration)
        tag, text = lyrics[index]
        target = phrases[index]
        priors = duration_priors(target)
        for neighbor in (index + 1, index - 1):
            if not 0 <= neighbor < len(lyrics) or not phrases[neighbor]:
                continue
            left, right = sorted((index, neighbor))
            start = max(0, lyrics[left][0] - .55)
            end_tag = lyrics[right][0]
            stop = min(duration, end_tag + max(3.5, len(phrases[right]) * .65),
                       lyrics[right + 1][0] + .10 if right + 1 < len(lyrics) else duration)
            if not .25 <= stop - start <= 16:
                continue
            word_offset = phrases[left][-1][1] + 1
            combined = phrases[left] + [(s, w + word_offset) for s, w in phrases[right]]
            try:
                if hasattr(aligner, "align_with_confidence"):
                    aligned = aligner.align_with_confidence(combined, start, stop, samples=samples)
                    anchors, confidences = aligned if aligned else (None, None)
                else:
                    anchors = aligner.align(combined, start, stop, samples=samples)
                    confidences = [1.0] * len(anchors) if anchors else None
            except (RuntimeError, ValueError) as error:
                print(f"Line {index + 1}: MMS neighbor alignment failed: {error}")
                continue
            if not anchors:
                continue
            if index == left:
                anchors = anchors[:len(target)]
                confidences = confidences[:len(target)]
            else:
                anchors = anchors[-len(target):]
                confidences = confidences[-len(target):]
            low_confidence = min(confidences) < .25
            if low_confidence and (sum(confidences) / len(confidences) < .60
                                   or sum(score >= .25 for score in confidences) < .8 * len(confidences)):
                continue
            if anchors[0][0] < lower - .12 or anchors[-1][1] > upper + .15:
                continue
            floor = max(lower, tag - .60)
            ceiling = min(upper, stop)
            if floor >= ceiling:
                continue
            spans = fit_mms_durations(anchors, priors, floor, ceiling, energy, onset, hop)
            if not spans or abs(spans[0][0] - tag) > .85:
                continue
            if line["source"] == "audio-vocal-onset":
                attack = line["syllables"][0]["start"]
                if abs(attack - spans[0][0]) > .14 or spans[0][1] - attack < .055:
                    continue
                spans[0] = (attack, spans[0][1])
            if not all(lower <= a < b <= upper for a, b in spans):
                continue
            if not retains_vocal_coverage(line["syllables"], spans, energy, hop):
                continue
            if low_confidence:
                import numpy as np
                from align_word_timecodes import frication_energy

                high = frication_energy(samples, aligner.sample_rate, hop)

                def near_silent(candidate):
                    count = 0
                    for a, b in candidate:
                        first, last = max(0, round(a / hop)), min(len(energy), len(high), round(b / hop))
                        if last - first >= 7 and np.quantile(energy[first:last], .9) < .048 \
                                and np.quantile(high[first:last], .9) < .0016:
                            count += 1
                    return count

                old_spans = [(unit["start"], unit["end"]) for unit in line["syllables"]]
                if near_silent(spans) >= near_silent(old_spans):
                    continue
            result[index] = lyric_line(text, spans, "audio-mms-nan-context")
            break


def transfer_repeated_phrases(lyrics, result, samples, rate, base=None):
    from align_word_timecodes import repeated_phrase_shift

    def phrase_key(line):
        return tuple(tokens(normalized(line["text"]).casefold()))

    references = {}
    for index, line in enumerate(result):
        if line and str(line.get("source", "")).startswith(("screen-", "audio-mms-nan-", "audio-sofa-")):
            references.setdefault(phrase_key(line), []).append(index)

    for index, line in enumerate(result):
        if not line or line.get("source") not in ("audio-onset-estimate", "audio-vocal-onset"):
            continue
        if base and base["lines"][index] is not None:
            continue
        lower, upper = resolved_bounds(result, index, len(samples) / rate)
        old = line["syllables"]
        tag = lyrics[index][0]
        best = None
        for donor in references.get(phrase_key(line), ()):
            units = result[donor]["syllables"]
            match = repeated_phrase_shift(samples, rate, units[0]["start"], units[-1]["end"], tag - lyrics[donor][0])
            if match is None:
                continue
            shift, confidence = match
            candidate_start = units[0]["start"] + shift
            if line["source"] == "audio-vocal-onset":
                # Keep the measured entrance and take the donor's internal
                # intervals only when both entrances substantially agree.
                if abs(candidate_start - old[0]["start"]) > .12:
                    continue
                shift = old[0]["start"] - units[0]["start"]
            spans = [(unit["start"] + shift, unit["end"] + shift) for unit in units]
            if spans[0][0] < lower or spans[-1][1] > upper or abs(spans[0][0] - tag) > .85:
                continue
            if max(abs(a - unit["start"]) for (a, _), unit in zip(spans, old)) < .12:
                continue
            if best is None or confidence > best[0]:
                best = confidence, spans
        if best is not None:
            result[index] = lyric_line(line["text"], best[1], "audio-repeated-vocals")

    # Two estimates can block each other's corrected timing. Match both
    # waveforms before using the surrounding lines as the limits.
    for index in range(len(result) - 1):
        pair = result[index:index + 2]
        if any(not line or line.get("source") != "audio-onset-estimate" for line in pair):
            continue
        if base and any(line is not None for line in base["lines"][index:index + 2]):
            continue
        lower = resolved_bounds(result, index, None)[0]
        upper = resolved_bounds(result, index + 1, len(samples) / rate)[1]
        best = None
        second_key = phrase_key(pair[1])
        for donor in references.get(phrase_key(pair[0]), ()):
            if donor == index - 1 or donor + 1 >= len(result):
                continue
            second = result[donor + 1]
            if not second or phrase_key(second) != second_key:
                continue
            donor_units = [line["syllables"] for line in result[donor:donor + 2]]
            matches = [
                repeated_phrase_shift(samples, rate, units[0]["start"], units[-1]["end"],
                                      lyrics[index + offset][0] - lyrics[donor + offset][0])
                for offset, units in enumerate(donor_units)
            ]
            if not all(matches):
                continue
            (first_shift, first_score), (second_shift, second_score) = matches
            confidence = min(first_score, second_score)
            if confidence < .76 or abs(first_shift - second_shift) > .03:
                continue
            shift = (first_shift + second_shift) / 2
            spans = [[(unit["start"] + shift, unit["end"] + shift) for unit in units]
                     for units in donor_units]
            if not lower <= spans[0][0][0] < spans[0][-1][1] <= spans[1][0][0] < spans[1][-1][1] <= upper:
                continue
            if any(abs(line_spans[0][0] - lyrics[index + offset][0]) > .85
                   for offset, line_spans in enumerate(spans)):
                continue
            if best is None or confidence > best[0]:
                best = confidence, spans
        if best is not None:
            result[index:index + 2] = [lyric_line(line["text"], spans, "audio-repeated-vocals")
                                       for line, spans in zip(pair, best[1])]


def clear_vocal_envelope(tag, syllable_count, lower, upper, features, high):
    import numpy as np
    from align_word_timecodes import isolated_phrase_onset

    energy, _, hop, _ = features
    attacks = set()
    for probe in (tag, tag + .50):
        attack = isolated_phrase_onset(energy, hop, probe)
        if attack is not None and max(lower, tag - .65) <= attack <= min(upper - .55, tag + 1.05):
            attacks.add(attack)
    if len(attacks) != 1:
        return None
    start = attacks.pop()
    first = round(start / hop)
    last = min(len(energy), len(high), round(min(upper, start + max(3.4, syllable_count * .78)) / hop))
    region = energy[first:last]
    if len(region) < max(round(.55 / hop), round(syllable_count * .13 / hop)):
        return None
    peak = float(np.quantile(region, .88))
    quiet = (region < max(.035, peak * .11)) & (high[first:last] < .0025)
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    releases = []
    for a, b in zip(edges[::2], edges[1::2]):
        # The next aligned line can bound the gap before it reaches 320 ms.
        at_next_line = upper - (first + b) * hop <= .12
        minimum_gap = .24 if at_next_line else .32
        if (b - a) * hop >= minimum_gap and a * hop >= max(.45, syllable_count * .19):
            if np.mean(region[:a] > .10) > .55:
                releases.append((first + a) * hop + .04)
    if len(releases) != 1 or releases[0] > upper:
        return None
    return start, releases[0]


def fit_clear_vocal_envelope(start, end, priors, features):
    from align_word_timecodes import align_line_syllables_dp, vocal_release

    energy, onset, hop, _ = features
    spans = align_line_syllables_dp(start, end, priors, energy, onset, hop, fixed_start=True)
    if not spans:
        return None
    spans[0] = (start, spans[0][1])
    spans[-1] = (spans[-1][0], min(spans[-1][1], end))
    spans = [(a, vocal_release(a, b, energy, hop)) for a, b in spans]
    return spans if all(start <= a and a + .065 <= b <= end for a, b in spans) else None


def fit_mms_in_vocal_envelope(syllables, priors, lower, upper, attack, release, aligner, stem, features):
    energy, onset, hop, _ = features
    candidates = []
    for lead, tail in ((.23, .12), (.04, .32)):
        begin, end = max(lower, attack - lead), min(upper, release + tail)
        anchors = aligner.align(syllables, begin, end, samples=stem)
        if not anchors or not attack - .02 <= anchors[0][0] <= attack + .21:
            return None
        candidates.append(anchors)
    first, second = candidates
    if any(max(abs(a - c), abs(b - d)) > .09 for (a, b), (c, d) in zip(first, second)):
        return None
    spans = fit_mms_durations(first, priors, attack, release, energy, onset, hop)
    if not spans or spans[0][1] - attack < .065:
        return None
    spans[0] = (attack, spans[0][1])
    return spans if release - spans[-1][1] <= .20 else None


def retry_clipped_fallbacks(lyrics, result, aligner, stem, features, high, base=None):
    """Retry weak fallback lines without the original subtitle end cutoff."""
    import numpy as np
    from align_word_timecodes import vocal_release

    energy, onset, hop, duration = features
    frames = min(len(energy), len(high))

    def quiet_syllables(spans):
        count = 0
        for a, b in spans:
            lo, hi = round(a / hop), min(frames, round(b / hop))
            if hi - lo >= 7 and np.quantile(energy[lo:hi], .9) < .048 and np.quantile(high[lo:hi], .9) < .0016:
                count += 1
        return count

    for index, ((tag, text), line) in enumerate(zip(lyrics, result)):
        if not line or line.get("source") not in ("audio-onset-estimate", "audio-vocal-onset"):
            continue
        if base and base["lines"][index] is not None:
            continue
        old = line["syllables"]
        old_quiet = quiet_syllables([(unit["start"], unit["end"]) for unit in old])
        if not old_quiet:
            continue
        lower, upper = resolved_bounds(result, index, duration)
        syllables = list(tokens(text))
        priors = duration_priors(syllables)
        start = max(lower, tag - .65)
        end = min(upper, tag + min(10., max(4.6, len(syllables) * .90)), duration)
        if not .8 <= end - start <= 11:
            continue
        starts = dict.fromkeys((start, max(start, old[0]["start"] - .15)))
        for samples in (stem, None):
            for begin in starts:
                try:
                    anchors = aligner.align(syllables, begin, end, samples=samples)
                except (RuntimeError, ValueError) as error:
                    print(f"Line {index + 1}: MMS expanded-window alignment failed: {error}")
                    continue
                if not anchors:
                    continue
                spans = fit_mms_durations(anchors, priors, begin, end, energy, onset, hop)
                if not spans or abs(spans[0][0] - tag) > .85:
                    continue
                if line["source"] == "audio-vocal-onset":
                    attack = old[0]["start"]
                    if abs(attack - spans[0][0]) > .14 or spans[0][1] - attack < .055:
                        continue
                    spans[0] = (attack, spans[0][1])
                spans = [(a, vocal_release(a, b, energy, hop)) for a, b in spans]
                if not all(lower <= a < b <= upper for a, b in spans):
                    continue
                if quiet_syllables(spans) >= old_quiet or not retains_vocal_coverage(old, spans, energy, hop):
                    continue
                result[index] = lyric_line(text, spans, "audio-mms-nan-expanded")
                break
            if result[index] is not line:
                break
        if result[index] is line and line["source"] == "audio-onset-estimate" and old_quiet >= 2:
            envelope = clear_vocal_envelope(tag, len(priors), lower, upper, features, high)
            if envelope is None:
                continue
            attack, release = envelope
            try:
                spans = fit_mms_in_vocal_envelope(syllables, priors, lower, upper, attack, release,
                                                 aligner, stem, features)
            except (RuntimeError, ValueError) as error:
                print(f"Line {index + 1}: MMS vocal-envelope alignment failed: {error}")
                spans = None
            if spans and not quiet_syllables(spans):
                result[index] = lyric_line(text, spans, "audio-mms-nan-expanded")
                continue
            spans = fit_clear_vocal_envelope(attack, release, priors, features)
            if spans and not quiet_syllables(spans) and retains_vocal_coverage(old, spans, energy, hop):
                result[index] = lyric_line(text, spans, "audio-vocal-envelope")


def refine_consonant_onsets(line, energy, high, hop):
    from align_word_timecodes import consonant_attack, voiced_pause

    units = line["syllables"]
    pauses = []
    for index, (previous, current) in enumerate(zip(units, units[1:]), 1):
        pause = voiced_pause(energy, hop, previous["start"], current["start"], current["end"])
        if pause:
            pauses.append((index, *pause))

    for index, release, vowel in pauses:
        if sum(abs(vowel - other_vowel) < .05 for _, _, other_vowel in pauses) != 1:
            continue
        previous, current = units[index - 1:index + 1]
        if not current["text"].casefold().startswith(("ch", "s", "ph", "th", "kh")):
            continue
        attack = consonant_attack(high, hop, release, vowel, current["start"])
        if attack is None or not previous["start"] + .09 < attack < current["end"] - .10:
            continue
        end = release if current["start"] - previous["end"] < .06 else min(release, previous["end"])
        if min(end, attack) - previous["start"] < .055:
            continue
        previous["end"] = round(float(min(end, attack)), 3)
        current["start"] = round(float(attack), 3)


def refine_phrase_edges(lyrics, result, features, samples, rate, base=None, skip=()):
    import numpy as np
    from align_word_timecodes import continuing_vocal_release, isolated_phrase_onset

    energy, _, hop, duration = features
    for index, ((tag, _), line) in enumerate(zip(lyrics, result)):
        if not line or not str(line.get("source", "")).startswith("audio-") or index in skip:
            continue
        if line["source"] == "audio-repeated-vocals" or (base and base["lines"][index] is not None):
            continue
        first = line["syllables"][0]
        lower = resolved_bounds(result, index, duration)[0]
        if line["source"] != "audio-vocal-onset":
            attack = isolated_phrase_onset(energy, hop, tag)
            if (attack is not None and attack >= lower and .15 <= first["start"] - attack <= .38
                and first["end"] - attack <= 1.35):
                gained = energy[round(attack / hop):round(first["start"] / hop)]
                if np.mean(gained > .10) >= .52 and np.median(gained) >= .14:
                    first["start"] = round(attack, 3)

        last = line["syllables"][-1]
        if last["text"].casefold().endswith(("p", "t", "k", "h")):
            continue
        upper = resolved_bounds(result, index, duration)[1]
        extended = continuing_vocal_release(last["start"], last["end"], upper, energy, hop, samples, rate)
        if extended is None:
            from align_word_timecodes import extended_vocal_release
            extended = extended_vocal_release(last["start"], last["end"], upper, energy, hop)
        if extended is not None:
            last["end"] = extended


def refine_missed_first_syllable(line, tag, lower, upper, aligner, samples, energy, high, hop):
    """Refit a model-aligned entrance whose first syllable falls in near-silence."""
    import numpy as np
    from align_word_timecodes import isolated_phrase_onset

    if not line["source"].startswith(("audio-mms-nan-", "audio-sofa-")) or len(line["syllables"]) < 3:
        return
    first, second, third = line["syllables"][:3]
    begin, boundary = (round(first[key] / hop) for key in ("start", "end"))
    if (boundary - begin < 9 or np.quantile(energy[begin:boundary], .9) >= .048
            or np.quantile(high[begin:boundary], .9) >= .0016):
        return
    attack = isolated_phrase_onset(energy, hop, tag)
    if attack is None:
        # The initial vowel can be very short before a strong fricative.
        if not second["text"].casefold().startswith(("s", "ch", "ph", "th", "kh")):
            return
        voiced = np.flatnonzero(energy[begin:boundary + 1] >= .075)
        if len(voiced) < 3 or voiced[-1] - voiced[0] > 5:
            return
        lead = begin + voiced[0]
        consonant = np.flatnonzero(high[max(begin, lead - 6):lead] >= .001)
        if not len(consonant):
            return
        attack = (max(begin, lead - 6) + int(consonant[0])) * hop
    if not max(lower, first["start"] + .08) <= attack <= first["end"] + .09:
        return
    end = line["syllables"][-1]["end"]
    syllables = list(tokens(line["text"]))
    anchors = [aligner.align(syllables, max(lower, attack - lead), min(upper, end + pad), samples=samples)
               for lead, pad in ((.16, .02), (.08, .20))]
    if not all(anchors):
        return
    gaps = [pair[1][0] - pair[0][0] for pair in anchors]
    if abs(gaps[0] - gaps[1]) > .025:
        return
    if first["end"] - attack >= .065:
        first["start"] = round(float(attack), 3)
        return
    split = attack + sum(gaps) / 2
    if (abs(first["end"] - second["start"]) <= .025 and .11 <= split - attack <= .29
            and split - second["start"] <= .20 and min(second["end"], third["start"]) - split >= .09):
        first["start"], first["end"] = round(float(attack), 3), round(float(split), 3)
        second["start"] = first["end"]


def extend_to_voiced_run_ends(result, index, voiced, times, duration):
    """Set each syllable end to min(next syllable start, end of its voiced run on the vocal stem).

    The next syllable may sit in the nearest later resolved line. A syllable whose start has no
    voiced run (none containing it or starting within 80 ms) keeps its end, capped the same way.
    """
    from align_word_timecodes import voiced_run_end

    units = result[index]["syllables"]
    following = resolved_bounds(result, index, duration)[1]
    for position, unit in enumerate(units):
        upper = units[position + 1]["start"] if position + 1 < len(units) else following
        run_end = voiced_run_end(unit["start"], voiced, times)
        end = min(run_end if run_end is not None else unit["end"], upper)
        end = min(max(end, unit["start"] + .02), upper)
        rounded_end = round(float(end), 3)
        if rounded_end > unit["start"] and rounded_end <= upper + 1e-9:
            unit["end"] = rounded_end


def _has_quiet_gap(energy, hop, start_sec, end_sec, min_gap_sec=1.5):
    """Return True if [start_sec, end_sec] contains a contiguous quiet vocal gap >= min_gap_sec."""
    import numpy as np

    lo = max(0, int(round(start_sec / hop)))
    hi = min(len(energy), int(round(end_sec / hop)))
    if hi - lo < int(round(min_gap_sec / hop)):
        return False
    seg = energy[lo:hi]
    peak = float(np.quantile(seg, 0.90)) if len(seg) else 0.0
    quiet_thresh = min(0.06, max(0.025, peak * 0.12))
    quiet = seg < quiet_thresh
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    return any((b - a) * hop >= min_gap_sec for a, b in zip(edges[::2], edges[1::2]))


def group_lines_into_stanzas(
    lyrics,
    result,
    duration,
    vocal_features=None,
    *,
    min_stanza_sec=10.0,
    max_stanza_sec=28.0,
    quiet_gap_sec=1.5,
):
    """Group consecutive unresolved lines into contiguous 10-28 s vocal stanzas.

    Uses ``>= quiet_gap_sec`` quiet gaps on ``vocals.wav`` when available, or
    tag-spacing fallback when no vocal stem is supplied. Keeps ``[M:SS]`` tags
    as soft priors rather than hard per-line truncation windows.
    """
    stanzas = []
    n = len(lyrics)
    v_energy, _, v_hop, _ = vocal_features if vocal_features is not None else (None, None, None, None)

    i = 0
    while i < n:
        if result[i] is not None or not list(tokens(lyrics[i][1])):
            i += 1
            continue
        group = [i]
        group_first_tag = lyrics[i][0]
        j = i + 1
        while j < n:
            if result[j] is not None or not list(tokens(lyrics[j][1])):
                break
            prev_tag = lyrics[j - 1][0]
            curr_tag = lyrics[j][0]
            next_tag = lyrics[j + 1][0] if j + 1 < n else duration
            prev_syls = max(1, sum(1 for _ in tokens(lyrics[j - 1][1])))
            curr_syls = max(1, sum(1 for _ in tokens(lyrics[j][1])))
            est_end = min(duration, next_tag, curr_tag + max(4.5, curr_syls * 1.10))
            prospective_span = est_end - group_first_tag
            if prospective_span > max_stanza_sec:
                break

            current_span = curr_tag - group_first_tag
            tag_gap = curr_tag - prev_tag
            # Break at clear instrumental interludes even if < min_stanza_sec.
            if v_energy is not None:
                search_start = prev_tag + min(1.0, prev_syls * 0.25)
                has_interlude = tag_gap >= 4.0 and _has_quiet_gap(
                    v_energy, v_hop, search_start, curr_tag + 0.2, min_gap_sec=max(2.2, quiet_gap_sec)
                )
                has_breath_gap = current_span >= min_stanza_sec and _has_quiet_gap(
                    v_energy, v_hop, search_start, curr_tag + 0.2, min_gap_sec=quiet_gap_sec
                )
                if has_interlude or has_breath_gap:
                    break
            else:
                if tag_gap >= 6.0 or (current_span >= min_stanza_sec and tag_gap >= 3.5):
                    break
            group.append(j)
            j += 1

        first_idx = group[0]
        last_idx = group[-1]
        prev_bound = float(resolved_bounds(result, first_idx, None)[0])
        next_bound = resolved_bounds(result, last_idx, None)[1]
        stanza_start = max(prev_bound, lyrics[first_idx][0] - 0.80)

        last_syl_count = max(1, sum(1 for _ in tokens(lyrics[last_idx][1])))
        if last_idx + 1 < n and result[last_idx + 1] is not None:
            stanza_end = next_bound
        elif last_idx + 1 < n:
            next_tag = lyrics[last_idx + 1][0]
            stanza_end = min(duration, next_tag + 0.25, lyrics[last_idx][0] + max(6.0, last_syl_count * 1.45))
        else:
            stanza_end = min(duration, lyrics[last_idx][0] + max(6.5, last_syl_count * 1.45))
        if next_bound is not None:
            stanza_end = min(stanza_end, next_bound)
        if stanza_end > stanza_start + 0.4:
            stanzas.append((group, stanza_start, stanza_end))
        i = j

    return stanzas


MIN_FALLBACK_SYLLABLE_SEC = 0.025


def align_stanzas(lyrics, result, aligner, model_inputs, duration, vocal_features=None, *, lock_threshold=0.40):
    """Force-align contiguous vocal stanzas in one pass using [M:SS] tags as soft priors."""
    stanzas = group_lines_into_stanzas(lyrics, result, duration, vocal_features=vocal_features)
    for group, stanza_start, stanza_end in stanzas:
        if len(group) < 1:
            continue
        # Concatenate stanza syllables with unique word offsets across lines.
        stanza_syllables = []
        line_slices = []
        word_offset = 0
        for idx in group:
            line_toks = list(tokens(lyrics[idx][1]))
            start_pos = len(stanza_syllables)
            for syl, w in line_toks:
                stanza_syllables.append((syl, w + word_offset))
            line_slices.append((idx, start_pos, len(stanza_syllables), line_toks))
            if line_toks:
                word_offset += line_toks[-1][1] + 1

        if not stanza_syllables:
            continue

        for samples, model_energy, model_onset, source in model_inputs:
            try:
                if hasattr(aligner, "align_with_confidence"):
                    aligned = aligner.align_with_confidence(
                        stanza_syllables, stanza_start, stanza_end, samples=samples
                    )
                    if aligned is None:
                        continue
                    anchors, confidences = aligned
                else:
                    anchors = aligner.align(stanza_syllables, stanza_start, stanza_end, samples=samples)
                    if anchors is None:
                        continue
                    confidences = [1.0] * len(anchors)
            except (RuntimeError, ValueError) as error:
                print(f"Stanza lines {group[0] + 1}-{group[-1] + 1}: {source} alignment failed: {error}")
                continue

            if not anchors or len(anchors) != len(stanza_syllables):
                continue

            # Slice stanza alignment back to individual lines with soft [M:SS] sanity checks.
            accepted_any = False
            prev_end = float(resolved_bounds(result, group[0], None)[0])
            for pos, (idx, a_lo, a_hi, line_toks) in enumerate(line_slices):
                tag, text = lyrics[idx]
                line_anchors = anchors[a_lo:a_hi]
                line_confs = confidences[a_lo:a_hi]
                valid_confs = [c for c in line_confs if c > 0.0]
                strong_count = sum(c >= lock_threshold for c in line_confs)
                if not valid_confs:
                    continue
                # Accept line if it has strong anchors or decent mean confidence (tolerate isolated OOV/weak spans).
                if strong_count == 0 and (sum(valid_confs) / len(valid_confs)) < 0.45:
                    continue
                if strong_count < max(1, len(line_confs) // 4) and (sum(valid_confs) / len(valid_confs)) < 0.35:
                    continue

                next_line_start = (
                    anchors[line_slices[pos + 1][1]][0]
                    if pos + 1 < len(line_slices)
                    else stanza_end
                )
                floor = max(prev_end, stanza_start, min(tag - 1.5, line_anchors[0][0]))
                # Do not crush an immediately preceding skipped stanza line into an
                # unrecoverable sub-25ms crack; defer this line to Pass 2 instead.
                if pos > 0 and result[line_slices[pos - 1][0]] is None:
                    skipped_syls = len(line_slices[pos - 1][3])
                    min_skipped_gap = skipped_syls * MIN_FALLBACK_SYLLABLE_SEC
                    if line_anchors[0][0] < prev_end + min_skipped_gap:
                        continue
                    floor = max(floor, prev_end + min_skipped_gap)
                ceiling = min(stanza_end, max(line_anchors[-1][1] + 0.35, next_line_start))
                if ceiling <= floor + 0.08:
                    continue
                # Soft [M:SS] sanity prior: reject wild drift (> 3.0 s) from tag.
                if abs(line_anchors[0][0] - tag) > 3.0:
                    continue
                # For dense aligners, reject a stanza slice if a syllable jumped across
                # a >= 1.5 s inter-line silence into the next phrase (Pass 2 retries cleanly).
                is_dense = getattr(aligner, "aligner_name", "") in ("sofa", "sofa-hybrid")
                if is_dense and len(line_anchors) >= 2:
                    if any(line_anchors[k + 1][0] - line_anchors[k][1] >= 1.5 for k in range(len(line_anchors) - 1)):
                        continue

                priors = duration_priors(line_toks)
                if is_dense:
                    spans = fit_dense_durations(
                        line_anchors,
                        floor,
                        ceiling,
                        model_energy,
                        vocal_features[2] if vocal_features is not None else 0.01,
                    )
                else:
                    spans = fit_mms_durations(
                        line_anchors,
                        priors,
                        floor,
                        ceiling,
                        model_energy,
                        model_onset,
                        vocal_features[2] if vocal_features is not None else 0.01,
                        confidences=line_confs,
                        lock_threshold=lock_threshold,
                    )
                if not spans or spans[0][0] < prev_end - 1e-6:
                    continue
                if abs(spans[0][0] - tag) > 3.0:
                    continue
                # Ensure non-overlap with the following resolved line if one exists.
                next_resolved_start = resolved_bounds(result, idx, None)[1]
                if next_resolved_start is not None and spans[-1][1] > next_resolved_start:
                    continue
                result[idx] = lyric_line(text, spans, source)
                prev_end = result[idx]["syllables"][-1]["end"]
                accepted_any = True

            if accepted_any:
                break


def audio_draft(
    song_id,
    video_id,
    lyrics,
    wav,
    base,
    use_mms_nan=False,
    vocals=None,
    aligner_name=None,
    sofa_ckpt=None,
    aligner_instance=None,
    head_ckpt=None,
    encoder_path=None,
    f_head_ckpt=None,
    f_encoder_path=None,
    review_report=None,
    review_aligner_instance=None,
):
    from align_word_timecodes import (
        align_line_syllables_dp,
        extract_vocal_features,
        frication_energy,
        internal_vocal_rests,
        load_ocr_events,
        match_ocr_end,
        nasal_murmur_energy,
        snap_poj_phonetic_boundaries,
        vocal_release,
        voiced_activity,
    )
    from mms_nan_alignment import BaseSyllableAligner, create_aligner, resolve_auto_aligner_name

    energy, onset, hop, duration = extract_vocal_features(wav)
    ocr = load_ocr_events(song_id)
    result = list(base["lines"]) if base else [None] * len(lyrics)

    from whole_song_aligner import ALIASES, WHOLE_SONG_ALIGNERS, create_whole_song_aligner

    requested_aligner = ALIASES.get(aligner_name, aligner_name)
    if requested_aligner is None and use_mms_nan:
        requested_aligner = "mms-nan"

    aligner = aligner_instance
    # Whole-song aligners (bake-off "e+f" / "e" / "f" / "b2") time every line in one pass and replace the
    # stanza/per-line model passes; the SOFA / MMS-nan path stays as the fallback.
    whole = aligner if hasattr(aligner, "align_song") else None
    if whole is not None:
        aligner = None
    elif requested_aligner in WHOLE_SONG_ALIGNERS and any(line is None for line in result):
        try:
            whole = create_whole_song_aligner(requested_aligner, head_path=head_ckpt, encoder_path=encoder_path,
                                              f_head_path=f_head_ckpt, f_encoder_path=f_encoder_path)
            whole.load()
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            print(f"Aligner {requested_aligner!r} unavailable; falling back to --aligner auto: {error}")
            whole = None
            requested_aligner = "auto"
    resolved_label = getattr(aligner, "aligner_name", None) if aligner is not None else None
    if (whole is None and aligner is None and requested_aligner is not None
            and any(line is None for line in result)):
        try:
            resolved_label = (
                resolve_auto_aligner_name(sofa_ckpt) if requested_aligner == "auto" else requested_aligner
            )
            aligner = create_aligner(requested_aligner, wav, sofa_ckpt=sofa_ckpt)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            print(f"Aligner {requested_aligner!r} unavailable. Using audio onset estimates: {error}")

    if resolved_label is None:
        resolved_label = "mms-nan"

    vocal_features = None
    vocal_samples = None
    sample_rate = getattr(aligner, "sample_rate", 16000) if aligner is not None else 16000

    # Load and validate vocal stem whenever --vocals is passed (even if aligner is None).
    if vocals is not None:
        candidate_features = extract_vocal_features(vocals)
        if abs(candidate_features[3] - duration) > .05:
            raise ValueError("The vocal stem must use the same duration and time origin as the original audio")
        mix_samples = (
            aligner.samples
            if aligner is not None and getattr(aligner, "samples", None) is not None
            else BaseSyllableAligner.read_samples(wav)
        )
        candidate_samples = BaseSyllableAligner.read_samples(vocals)
        if is_duplicate_audio_track(mix_samples, candidate_samples):
            print("Supplied vocal stem matches the original mix; ignoring it as independent evidence")
        else:
            vocal_samples = candidate_samples
            vocal_features = candidate_features

    # Route vocal_features into ALL DP, silence-trimming, and release-trimming paths when available.
    dp_energy, dp_onset, dp_hop = (
        (vocal_features[0], vocal_features[1], vocal_features[2])
        if vocal_features is not None
        else (energy, onset, hop)
    )

    model_inputs = [(None, energy, onset, f"audio-{resolved_label}-ctc")]
    if vocal_samples is not None and vocal_features is not None:
        vocal_energy, vocal_onset, _, _ = vocal_features
        model_inputs.insert(0, (vocal_samples, vocal_energy, vocal_onset, f"audio-{resolved_label}-vocals"))

    # Pass 0: whole-song forced alignment with raw starts (no shift, no walk-back, no start refinement).
    whole_lines = set()
    if whole is not None and any(line is None for line in result):
        song_samples = vocal_samples if vocal_samples is not None else BaseSyllableAligner.read_samples(wav)
        if vocal_samples is None:
            print("Whole-song aligner is running on the mix; pass --vocals for the trained input")
        whole_lines = align_whole_song(lyrics, result, whole, song_samples, duration,
                                       "vocals" if vocal_samples is not None else "mix")

    # Pass 1: Stanza-level multi-line forced alignment (avoids per-line ballad truncation & [M:SS] clipping).
    if aligner is not None and any(line is None for line in result):
        align_stanzas(lyrics, result, aligner, model_inputs, duration, vocal_features=vocal_features)

    # Pass 2: Per-line forced alignment & vocal-feature DP fallback for any lines unresolved by stanza pass.
    for index, (start, text) in enumerate(lyrics):
        if result[index] is not None:
            continue
        next_start = lyrics[index + 1][0] if index + 1 < len(lyrics) else None
        syllables = list(tokens(text))
        if not syllables:
            continue
        previous_end, resolved_start = resolved_bounds(result, index, None)
        window_start = max(0, start - .25, previous_end)
        next_timing = result[index + 1] if index + 1 < len(result) else None
        limit = next_timing["syllables"][0]["start"] if next_timing else next_start
        if resolved_start is not None:
            limit = resolved_start if limit is None else min(limit, resolved_start)
        ocr_end = match_ocr_end(start, next_start, ocr)
        window_end = min(duration, limit if limit is not None else duration,
                         ocr_end if ocr_end is not None else start + max(4.5, len(syllables) * 1.05))
        if window_end <= window_start:
            continue
        priors = duration_priors(syllables)
        if aligner is not None:
            context_start = max(0, start - .6, previous_end)
            starts = (window_start, context_start) if context_start < window_start else (window_start,)
            for samples, model_energy, model_onset, source in model_inputs:
                try:
                    for begin in starts:
                        if hasattr(aligner, "align_with_confidence"):
                            aligned = aligner.align_with_confidence(syllables, begin, window_end, samples=samples)
                            if not aligned:
                                continue
                            anchors, confidences = aligned
                            valid_confs = [c for c in confidences if c > 0.0]
                            if not valid_confs:
                                continue
                            if not any(c >= 0.40 for c in confidences) and (sum(valid_confs) / len(valid_confs)) < 0.45:
                                continue
                        else:
                            anchors = aligner.align(syllables, begin, window_end, samples=samples)
                            confidences = None
                            if not anchors:
                                continue
                        is_dense = getattr(aligner, "aligner_name", "") in ("sofa", "sofa-hybrid")
                        if is_dense:
                            spans = fit_dense_durations(anchors, begin, window_end, model_energy, dp_hop)
                        else:
                            spans = fit_mms_durations(
                                anchors,
                                priors,
                                begin,
                                window_end,
                                model_energy,
                                model_onset,
                                dp_hop,
                                confidences=confidences,
                            )
                        if spans:
                            result[index] = lyric_line(text, spans, source)
                            break
                except (RuntimeError, ValueError) as error:
                    print(f"Line {index + 1}: {source} alignment failed: {error}")
                if result[index] is not None:
                    break
            if result[index] is not None:
                continue

        # Always use vocal_features (dp_energy, dp_onset) when --vocals is supplied.
        if window_end - window_start < len(syllables) * MIN_FALLBACK_SYLLABLE_SEC:
            continue
        spans = align_line_syllables_dp(window_start, window_end, priors, dp_energy, dp_onset, dp_hop)
        if spans and spans[0][0] >= window_start - dp_hop and spans[-1][1] <= window_end + dp_hop:
            spans = [(max(a, window_start), min(b, window_end)) for a, b in spans]
            non_overlapping = all(spans[i][1] <= spans[i + 1][0] + 1e-9 for i in range(len(spans) - 1))
            if non_overlapping and all(b - a >= MIN_FALLBACK_SYLLABLE_SEC for a, b in spans):
                fitted = fit_isolated_fallback(
                    priors, spans[0][0], window_start, window_end, start, vocal_features,
                ) if vocal_features else None
                result[index] = lyric_line(
                    text, fitted or spans, "audio-vocal-onset" if fitted else "audio-onset-estimate",
                )

    high = None
    murmur = None
    if vocal_samples is not None and vocal_features is not None:
        if aligner is not None:
            retry_with_neighbor_context(lyrics, result, aligner, vocal_samples, vocal_features, base)
        transfer_repeated_phrases(lyrics, result, vocal_samples, sample_rate, base)
        high = frication_energy(vocal_samples, sample_rate, vocal_features[2])
        murmur = nasal_murmur_energy(vocal_samples, sample_rate, vocal_features[2])
        if aligner is not None:
            retry_clipped_fallbacks(lyrics, result, aligner, vocal_samples, vocal_features, high, base)
    if vocal_features is not None:
        vocal_energy, _, vocal_hop, _ = vocal_features
        generated_lines = [(index, line) for index, line in enumerate(result)
                           if line is not None and not (base and base["lines"][index] is not None)]
        for index, line in generated_lines:
            if index in whole_lines:
                continue  # raw model starts; ends come from the voiced-run rule below
            if high is not None and line["source"] != "audio-repeated-vocals":
                refine_consonant_onsets(line, vocal_energy, high, vocal_hop)
                if murmur is not None:
                    # The first syllable may only move back as far as the previous line's end.
                    snap_poj_phonetic_boundaries(
                        line, vocal_energy, high, murmur, vocal_hop, samples=vocal_samples, rate=sample_rate,
                        lower=resolved_bounds(result, index, duration)[0],
                    )
            for unit in line["syllables"]:
                unit["end"] = round(vocal_release(unit["start"], unit["end"], vocal_energy, vocal_hop), 3)
        if vocal_samples is not None:
            refine_phrase_edges(lyrics, result, vocal_features, vocal_samples, sample_rate, base, skip=whole_lines)
            if aligner is not None:
                for index, ((tag, _), line) in enumerate(zip(lyrics, result)):
                    if line is None or (base and base["lines"][index] is not None):
                        continue
                    lower, upper = resolved_bounds(result, index, duration)
                    try:
                        refine_missed_first_syllable(line, tag, lower, upper, aligner, vocal_samples,
                                                     vocal_energy, high, vocal_hop)
                    except (RuntimeError, ValueError) as error:
                        print(f"Line {index + 1}: MMS entrance retry failed: {error}")
            # End rule: each syllable ends at min(next syllable start, end of its voiced run on the
            # vocal stem), so held notes are covered. Model-native ends are 0.4-1.1 s early.
            voiced, voiced_times = voiced_activity(vocal_samples, sample_rate)
            for index, line in generated_lines:
                extend_to_voiced_run_ends(result, index, voiced, voiced_times, duration)
            for _, line in generated_lines:
                for unit in line["syllables"]:
                    rests = internal_vocal_rests(unit["start"], unit["end"], vocal_energy, high, vocal_hop)
                    if rests:
                        unit["rests"] = rests
    data = draft(song_id, video_id, result)
    if review_report is not None:
        write_review_report(review_report, data, lyrics, whole, review_aligner_instance,
                            vocal_samples if vocal_samples is not None else BaseSyllableAligner.read_samples(wav))
    return data


def align_whole_song(lyrics, result, aligner, samples, duration, input_label):
    """Fill unresolved lines from one whole-song alignment; return the indexes it filled.

    A line is kept only when it fits between the already resolved lines (e.g. a --base screen
    draft), so the draft always validates; the rest fall through to the onset estimator.
    """
    syllable_lines = [[item for item, _ in tokens(text)] for _, text in lyrics]
    try:
        aligned = aligner.align_song(syllable_lines, samples)
    except (RuntimeError, ValueError, OSError) as error:
        print(f"Whole-song {aligner.aligner_name} alignment failed: {error}")
        return set()
    if aligned is None:
        print(f"Whole-song {aligner.aligner_name} alignment found no path; using the fallback passes")
        return set()
    source = f"audio-{aligner.aligner_name}-{input_label}"
    filled = set()
    for index, ((_, text), spans) in enumerate(zip(lyrics, aligned)):
        if spans is None or result[index] is not None:
            continue
        lower, upper = resolved_bounds(result, index, duration)
        # Stored times have 3 decimals; round first so touching lines don't look like sub-millisecond overlaps.
        spans = [(round(start, 3), round(min(end, upper), 3)) for start, end in spans]
        if spans[0][0] < lower or spans[-1][0] >= upper or any(b <= a for a, b in spans):
            continue
        result[index] = lyric_line(text, spans, source)
        filled.add(index)
    return filled


def write_review_report(path, data, lyrics, primary, second, samples):
    """Run the second-opinion aligner (bake-off "b2") and write per-line disagreement flags."""
    from whole_song_aligner import create_whole_song_aligner, cross_check

    syllable_lines = [[item for item, _ in tokens(text)] for _, text in lyrics]
    if primary is not None and hasattr(primary, "release"):
        primary.release()
    try:
        second = second or create_whole_song_aligner("mms-head")
        aligned = second.align_song(syllable_lines, samples)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Second-opinion aligner unavailable; no review report written: {error}")
        return None
    aligned = aligned or [None] * len(lyrics)
    first = [[unit["start"] for unit in line["syllables"]] if line else None for line in data["lines"]]
    other = [[a for a, _ in spans] if spans else None for spans in aligned]
    report = cross_check(first, other, [text for _, text in lyrics], counts=[len(x) for x in syllable_lines])
    sources = {line["source"] for line in data["lines"] if line}
    report = {
        "songId": data["songId"], "videoId": data["videoId"],
        "primary": sorted(sources), "secondary": getattr(second, "aligner_name", "second"),
        **report,
    }
    write_json(Path(path), report)
    summary = report["summary"]
    print(f"Review report: {summary['flagged']}/{summary['lines']} lines flagged ({summary['rate']:.1%}) -> {path}")
    return report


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
    from whole_song_aligner import DEFAULT_ALIGNER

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
                command.add_argument("--vocals", type=Path, help="Optional time-aligned vocal-only 16 kHz mono WAV")
                command.add_argument(
                    "--mms-nan",
                    action="store_true",
                    help="Backward-compatible alias for --aligner mms-nan",
                )
                command.add_argument(
                    "--aligner",
                    choices=("auto", "mms-nan", "mms-fa", "omniasr", "sofa", "sofa-hybrid",
                             "breeze-mms300m", "e+f", "breeze-head", "e", "mms300m-head", "f", "mms-head", "b2"),
                    default=None,
                    help=f"Forced-alignment backend (default: {DEFAULT_ALIGNER}, alias e+f: whole-song CTC on the "
                         "average of breeze-head and mms300m-head, raw starts). breeze-head (alias e) runs e "
                         "alone. auto picks SOFA if its checkpoint exists, else mms-nan",
                )
                command.add_argument(
                    "--head-ckpt",
                    type=Path,
                    default=None,
                    help="Trained head for the chosen whole-song aligner; with e+f, the e head (default: "
                         "KOASU_BREEZE_HEAD / KOASU_MMS300M_HEAD / KOASU_MMS_HEAD or the local model path; "
                         "weights stay outside the repository)",
                )
                command.add_argument(
                    "--encoder",
                    default=None,
                    help="Frozen encoder for the chosen whole-song aligner; with e+f, the e encoder (default: "
                         "KOASU_BREEZE_ENCODER / KOASU_MMS300M_ENCODER / KOASU_MMS_ENCODER or the local model)",
                )
                command.add_argument(
                    "--f-head-ckpt",
                    type=Path,
                    default=None,
                    help="With e+f, the trained f head (default: KOASU_MMS300M_HEAD or the local model path)",
                )
                command.add_argument(
                    "--f-encoder",
                    default=None,
                    help="With e+f, the frozen f encoder (default: KOASU_MMS300M_ENCODER or facebook/mms-300m)",
                )
                command.add_argument(
                    "--review-report",
                    type=Path,
                    default=None,
                    help="Also run the mms-head second opinion (bake-off b2) and write per-line "
                         "disagreement flags to this JSON file (keep it outside songs-syllables)",
                )
                command.add_argument(
                    "--sofa-ckpt",
                    type=Path,
                    default=None,
                    help="Optional path to a Stage 2 Taigi SOFA checkpoint",
                )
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
            data = audio_draft(
                args.song_id,
                video_id,
                lyrics,
                args.media,
                base,
                use_mms_nan=args.mms_nan,
                vocals=args.vocals,
                aligner_name=args.aligner or (None if args.mms_nan else DEFAULT_ALIGNER),
                sofa_ckpt=args.sofa_ckpt,
                head_ckpt=args.head_ckpt,
                encoder_path=args.encoder,
                f_head_ckpt=args.f_head_ckpt,
                f_encoder_path=args.f_encoder,
                review_report=args.review_report,
            )
        else:
            data = read_json(args.timing)
        validate(data, args.song_id, video_id, lyrics)

        if args.command == "score":
            return 0 if score(data, read_json(args.reference)) else 1
        if args.command == "export":
            output = args.output.resolve()
            site_word_dir = (ROOT / "songs-words").resolve()
            if output.is_relative_to(site_word_dir) and any(line is None for line in data["lines"]):
                raise ValueError("Word timing in songs-words requires every lyric line")
            if data["status"] == "draft" and output.parent == site_word_dir and output.exists():
                existing = read_json(output)
                if (not isinstance(existing, dict) or existing.get("status") != "draft"
                    or existing.get("method") != "derived-from-syllables"):
                    raise ValueError("Generated timing would replace an existing reviewed or legacy word file")
            data = word_projection(data)
        write_json(args.output, data)
        return 0
    except (ValueError, IndexError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
