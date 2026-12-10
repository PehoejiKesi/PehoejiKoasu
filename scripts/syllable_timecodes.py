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


def fit_mms_durations(anchors, priors, window_start, window_end, energy, onset, hop):
    from align_word_timecodes import align_line_syllables_dp

    # On the pilot recording the CTC frames generally lagged the karaoke cue.
    # Search near an earlier onset without crossing the preceding lyric.
    starts = [max(a - .20, window_start + i * .001) for i, (a, _) in enumerate(anchors)]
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
    # CTC blank frames can cover sustained vowels. Fit durations around the
    # onsets, and keep rests where the audio supports a sustained quiet gap.
    spans = align_line_syllables_dp(start, end, priors, energy, onset, hop, anchor_starts=starts)
    if not spans:
        return None
    spans[0] = (start, spans[0][1])
    spans[-1] = (spans[-1][0], end)
    for i, (a, b) in enumerate(spans):
        if b - a < .055 or abs(a - starts[i]) > .65:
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
        previous = result[index - 1] if index else None
        following = result[index + 1] if index + 1 < len(result) else None
        lower = previous["syllables"][-1]["end"] if previous else 0
        upper = following["syllables"][0]["start"] if following else duration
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
        if line and str(line.get("source", "")).startswith(("screen-", "audio-mms-nan-")):
            references.setdefault(phrase_key(line), []).append(index)

    for index, line in enumerate(result):
        if not line or line.get("source") not in ("audio-onset-estimate", "audio-vocal-onset"):
            continue
        if base and base["lines"][index] is not None:
            continue
        previous = result[index - 1] if index else None
        following = result[index + 1] if index + 1 < len(result) else None
        lower = previous["syllables"][-1]["end"] if previous else 0
        upper = following["syllables"][0]["start"] if following else len(samples) / rate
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
        previous = result[index - 1] if index else None
        following = result[index + 2] if index + 2 < len(result) else None
        lower = previous["syllables"][-1]["end"] if previous else 0
        upper = following["syllables"][0]["start"] if following else len(samples) / rate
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
        previous = result[index - 1] if index else None
        following = result[index + 1] if index + 1 < len(result) else None
        lower = previous["syllables"][-1]["end"] if previous else 0
        upper = following["syllables"][0]["start"] if following else duration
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


def refine_phrase_edges(lyrics, result, features, samples, rate, base=None):
    import numpy as np
    from align_word_timecodes import continuing_vocal_release, isolated_phrase_onset

    energy, _, hop, duration = features
    for index, ((tag, _), line) in enumerate(zip(lyrics, result)):
        if not line or not str(line.get("source", "")).startswith("audio-"):
            continue
        if line["source"] == "audio-repeated-vocals" or (base and base["lines"][index] is not None):
            continue
        first = line["syllables"][0]
        previous = result[index - 1] if index else None
        lower = previous["syllables"][-1]["end"] if previous else 0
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
        following = result[index + 1] if index + 1 < len(result) else None
        upper = following["syllables"][0]["start"] if following else duration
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

    if not line["source"].startswith("audio-mms-nan-") or len(line["syllables"]) < 3:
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


def audio_draft(song_id, video_id, lyrics, wav, base, use_mms_nan=False, vocals=None):
    from align_word_timecodes import (
        align_line_syllables_dp, extract_vocal_features, frication_energy, internal_vocal_rests,
        load_ocr_events, match_ocr_end, vocal_release,
    )

    energy, onset, hop, duration = extract_vocal_features(wav)
    ocr = load_ocr_events(song_id)
    result = list(base["lines"]) if base else [None] * len(lyrics)
    aligner = None
    vocal_features = None
    vocal_samples = None
    model_inputs = [(None, energy, onset, "audio-mms-nan-ctc")]
    if use_mms_nan and any(line is None for line in result):
        try:
            from mms_nan_alignment import MmsNanAligner
            aligner = MmsNanAligner(wav)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            print(f"MMS Taigi adapter unavailable. Using audio onset estimates: {error}")
        if vocals is not None:
            candidate_features = extract_vocal_features(vocals)
            if abs(candidate_features[3] - duration) > .05:
                raise ValueError("The vocal stem must use the same duration and time origin as the original audio")
            if aligner is not None:
                candidate_samples = aligner.read_samples(vocals)
                if is_duplicate_audio_track(aligner.samples, candidate_samples):
                    print("Supplied vocal stem matches the original mix; ignoring it as independent evidence")
                else:
                    vocal_samples = candidate_samples
                    vocal_features = candidate_features
                    vocal_energy, vocal_onset, _, _ = vocal_features
                    model_inputs.insert(0, (vocal_samples, vocal_energy, vocal_onset, "audio-mms-nan-vocals"))

    for index, (start, text) in enumerate(lyrics):
        if result[index] is not None:
            continue
        next_start = lyrics[index + 1][0] if index + 1 < len(lyrics) else None
        syllables = list(tokens(text))
        if not syllables:
            continue
        previous_end = result[index - 1]["syllables"][-1]["end"] if index and result[index - 1] else 0
        window_start = max(0, start - .25, previous_end)
        next_timing = result[index + 1] if index + 1 < len(result) else None
        limit = next_timing["syllables"][0]["start"] if next_timing else next_start
        ocr_end = match_ocr_end(start, next_start, ocr)
        window_end = min(duration, limit if limit is not None else duration,
                         ocr_end if ocr_end is not None else start + max(3.5, len(syllables) * .65))
        if window_end <= window_start:
            continue
        priors = duration_priors(syllables)
        if aligner is not None:
            context_start = max(0, start - .6, previous_end)
            starts = (window_start, context_start) if context_start < window_start else (window_start,)
            for samples, model_energy, model_onset, source in model_inputs:
                try:
                    for begin in starts:
                        anchors = aligner.align(syllables, begin, window_end, samples=samples)
                        if not anchors:
                            continue
                        spans = fit_mms_durations(anchors, priors, begin, window_end, model_energy, model_onset, hop)
                        if spans:
                            result[index] = lyric_line(text, spans, source)
                            break
                except (RuntimeError, ValueError) as error:
                    print(f"Line {index + 1}: {source} alignment failed: {error}")
                if result[index] is not None:
                    break
            if result[index] is not None:
                continue

        spans = align_line_syllables_dp(window_start, window_end, priors, energy, onset, hop)
        if spans and spans[0][0] >= window_start - hop and spans[-1][1] <= window_end + hop:
            spans = [(max(a, window_start), min(b, window_end)) for a, b in spans]
            if all(b - a >= .001 for a, b in spans):
                fitted = fit_isolated_fallback(
                    priors, spans[0][0], window_start, window_end, start, vocal_features,
                ) if vocal_features else None
                result[index] = lyric_line(
                    text, fitted or spans, "audio-vocal-onset" if fitted else "audio-onset-estimate",
                )
    high = None
    if vocal_samples is not None:
        retry_with_neighbor_context(lyrics, result, aligner, vocal_samples, vocal_features, base)
        transfer_repeated_phrases(lyrics, result, vocal_samples, aligner.sample_rate, base)
        high = frication_energy(vocal_samples, aligner.sample_rate, vocal_features[2])
        retry_clipped_fallbacks(lyrics, result, aligner, vocal_samples, vocal_features, high, base)
    if vocal_features is not None:
        vocal_energy, _, vocal_hop, _ = vocal_features
        generated_lines = [line for index, line in enumerate(result)
                           if line is not None and not (base and base["lines"][index] is not None)]
        for line in generated_lines:
            if high is not None and line["source"] != "audio-repeated-vocals":
                refine_consonant_onsets(line, vocal_energy, high, vocal_hop)
            for unit in line["syllables"]:
                unit["end"] = round(vocal_release(unit["start"], unit["end"], vocal_energy, vocal_hop), 3)
        if vocal_samples is not None:
            refine_phrase_edges(lyrics, result, vocal_features, vocal_samples, aligner.sample_rate, base)
            for index, ((tag, _), line) in enumerate(zip(lyrics, result)):
                if line is None or (base and base["lines"][index] is not None):
                    continue
                previous = result[index - 1] if index else None
                following = result[index + 1] if index + 1 < len(result) else None
                lower = previous["syllables"][-1]["end"] if previous else 0
                upper = following["syllables"][0]["start"] if following else duration
                try:
                    refine_missed_first_syllable(line, tag, lower, upper, aligner, vocal_samples,
                                                 vocal_energy, high, vocal_hop)
                except (RuntimeError, ValueError) as error:
                    print(f"Line {index + 1}: MMS entrance retry failed: {error}")
            for line in generated_lines:
                for unit in line["syllables"]:
                    rests = internal_vocal_rests(unit["start"], unit["end"], vocal_energy, high, vocal_hop)
                    if rests:
                        unit["rests"] = rests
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
                command.add_argument("--vocals", type=Path, help="Optional time-aligned vocal-only 16 kHz mono WAV for MMS")
                command.add_argument(
                    "--mms-nan",
                    action="store_true",
                    help="Try the cached MMS Taigi adapter before estimating onsets",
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
            if args.vocals and not args.mms_nan:
                raise ValueError("--vocals requires --mms-nan")
            base = read_json(args.base) if args.base else None
            if base:
                validate(base, args.song_id, video_id, lyrics)
            data = audio_draft(args.song_id, video_id, lyrics, args.media, base, use_mms_nan=args.mms_nan, vocals=args.vocals)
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
