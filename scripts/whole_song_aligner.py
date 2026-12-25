"""Whole-song CTC + onset-head syllable aligners from the 2026-12 aligner bake-off.

Three backends share one small trained head (LayerNorm -> Linear -> 2-layer BiLSTM -> CTC over POJ
phones + blank, plus a per-frame syllable-onset logit; 20 ms frames) on a frozen encoder:

- ``breeze-head`` (bake-off entrant "e"): frozen Breeze POJ v2 Whisper encoder, hidden layers 16 + 32.
- ``mms300m-head`` (bake-off entrant "f"): frozen ``facebook/mms-300m``, hidden layers 12 + 18.
- ``mms-head`` (bake-off entrant "b2", the second opinion): frozen ``facebook/mms-1b-all`` with the
  ``nan`` adapter, hidden layers 32 + 48.

``breeze-mms300m`` ("e+f", the default primary aligner) runs e and f on the same audio, averages their
per-frame log-probabilities and onset logits with equal weights, and decodes the average once. It
averages model outputs, not finished start times.

The whole song is decoded at once: CTC Viterbi forced alignment over every lyric syllable, then each
syllable start is refined to the onset-head peak near its CTC frame. Starts are returned raw: no
constant shift and no walk-back snapping (both made starts worse against hand-read onsets).

Weights stay outside the repository. Paths resolve from an explicit argument, then an environment
variable, then the default local path:

- ``KOASU_BREEZE_HEAD``    trained e head (``best.pt``)
- ``KOASU_BREEZE_ENCODER`` Breeze POJ v2 checkpoint directory (Hugging Face Whisper format)
- ``KOASU_MMS300M_HEAD``    trained f head (``best.pt``)
- ``KOASU_MMS300M_ENCODER`` MMS-300m model id or directory (default ``facebook/mms-300m``, local files only)
- ``KOASU_MMS_HEAD``       trained b2 head (``best.pt``)
- ``KOASU_MMS_ENCODER``    MMS model id or directory (default ``facebook/mms-1b-all``, local files only)

The decoding and cross-check helpers need only numpy; torch and transformers load lazily.
"""

from __future__ import annotations

import os
from pathlib import Path

HOP = 0.02
SAMPLE_RATE = 16000

DEFAULT_BREEZE_HEAD = Path("/Volumes/AI4TB/orca/models/koasu-bakeoff/e_breeze_head/best.pt")
DEFAULT_BREEZE_ENCODER = Path(
    "/Volumes/AI4TB/githubs/PehoejiSTT/LinshoufanWhisperFinetune/work/checkpoints/breeze_poj_v2/best"
)
DEFAULT_MMS300M_HEAD = Path("/Volumes/AI4TB/orca/models/koasu-bakeoff/f_mms300m_sweepA/best.pt")
DEFAULT_MMS300M_ENCODER = "facebook/mms-300m"
DEFAULT_MMS_HEAD = Path("/Volumes/AI4TB/orca/models/koasu-bakeoff/b2_mms1b_head/best.pt")
DEFAULT_MMS_ENCODER = "facebook/mms-1b-all"

WHOLE_SONG_ALIGNERS = ("breeze-mms300m", "breeze-head", "mms300m-head", "mms-head")
ALIASES = {"e+f": "breeze-mms300m", "e": "breeze-head", "f": "mms300m-head", "b2": "mms-head"}
DEFAULT_ALIGNER = "breeze-mms300m"

# Cross-check rule from the bake-off (round 2, section 3).
LINE_START_THRESHOLD = 0.150
SYLLABLE_MEDIAN_THRESHOLD = 0.100


def resolve_path(explicit, env_name, default):
    if explicit is not None:
        return explicit
    value = os.environ.get(env_name)
    return value if value else default


# ---------------------------------------------------------------------------
# Targets: POJ syllable -> CTC phone ids (same inventory and order the heads were trained on).
# ---------------------------------------------------------------------------

def ctc_phones():
    from poj_g2p import PHONEME_INVENTORY

    return [p for p in PHONEME_INVENTORY if p not in ("SP", "AP")]


def syllable_phones(syllable):
    from poj_g2p import PHONEME_INVENTORY, analyze_syllable

    inventory = set(PHONEME_INVENTORY)
    try:
        phones = [p for p in analyze_syllable(syllable).phones if p in inventory and p not in ("SP", "AP")]
    except Exception:  # noqa: BLE001 - loanwords and odd tokens fall back to a single vowel
        phones = []
    return phones or ["a"]


def targets(lines):
    """Flatten lines of syllables into CTC ids (0 = blank) and each syllable's first-token index."""
    index = {p: i + 1 for i, p in enumerate(ctc_phones())}
    ids, first = [], []
    for syllables in lines:
        for syllable in syllables:
            first.append(len(ids))
            ids += [index[p] for p in syllable_phones(syllable)]
    return ids, first


# ---------------------------------------------------------------------------
# Decoding (numpy only).
# ---------------------------------------------------------------------------

def log_softmax(x):
    import numpy as np

    x = np.asarray(x, dtype=np.float64)
    m = x.max(axis=-1, keepdims=True)
    return x - m - np.log(np.exp(x - m).sum(axis=-1, keepdims=True))


def ctc_forced_align(log_probs, ids, blank=0):
    """Viterbi CTC forced alignment. Returns the frame label path (length T) or None if infeasible."""
    import numpy as np

    lp = np.asarray(log_probs, dtype=np.float64)
    T = lp.shape[0]
    if not ids:
        return None
    states = np.full(2 * len(ids) + 1, blank, dtype=np.int64)
    states[1::2] = ids
    S = len(states)
    # A label state may skip the blank before it unless the previous label is the same.
    skip = np.zeros(S, dtype=bool)
    skip[3::2] = states[3::2] != states[1:-2:2]
    neg = -np.inf
    alpha = np.full(S, neg)
    alpha[0] = lp[0, states[0]]
    alpha[1] = lp[0, states[1]]
    back = np.zeros((T, S), dtype=np.int8)
    for t in range(1, T):
        stay = alpha
        step = np.concatenate(([neg], alpha[:-1]))
        jump = np.where(skip, np.concatenate(([neg, neg], alpha[:-2])), neg)
        choice = np.argmax(np.stack([stay, step, jump]), axis=0)
        best = np.choose(choice, [stay, step, jump])
        alpha = best + lp[t, states]
        back[t] = choice
    ends = [S - 1, S - 2] if S > 1 else [S - 1]
    s = max(ends, key=lambda k: alpha[k])
    if not np.isfinite(alpha[s]):
        return None
    path = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        path[t] = states[s]
        s -= int(back[t, s])
    if s != 0 and s != 1 and T > 0:
        return None
    return path


def average_logits(outputs):
    """Equal-weight average of several models' (ctc_logits, onset_logits) on the same 20 ms frame grid.

    CTC outputs are averaged as log-probabilities and renormalised, onset outputs as raw logits, over the
    frames all models share."""
    import numpy as np

    frames = min(len(ctc) for ctc, _ in outputs)
    ctc = sum(log_softmax(ctc[:frames]) for ctc, _ in outputs) / len(outputs)
    onset = sum(np.asarray(onset[:frames], dtype=np.float64) for _, onset in outputs) / len(outputs)
    return log_softmax(ctc), onset


def decode(logits, onset_logits, lines, refine=True, back=12, fwd=3, sigma=6.0):
    """Whole-window forced alignment -> [(start_s, end_s)] per syllable, relative to the window.

    Start: the CTC frame of the syllable's first phone, moved to the onset-head peak within
    [-back, +fwd] frames (Gaussian prior around the CTC frame, parabolic sub-frame fit).
    End: one frame after the syllable's last emitted phone (weak; callers replace it).
    """
    import numpy as np

    ids, first = targets(lines)
    lp = log_softmax(logits)
    T = lp.shape[0]
    if T < len(ids) + 1:
        return None
    path = ctc_forced_align(lp, ids)
    if path is None:
        return None
    token_frames = []
    previous = 0
    for t, label in enumerate(path):
        if label != 0 and label != previous:
            token_frames.append(t)
        previous = label
    if len(token_frames) != len(ids):
        return None
    onset = 1.0 / (1.0 + np.exp(-np.asarray(onset_logits, dtype=np.float64)))
    count = len(first)
    last_token = [first[i + 1] - 1 if i + 1 < count else len(ids) - 1 for i in range(count)]
    starts = []
    for k in first:
        c = token_frames[k]
        if not refine:
            starts.append(float(c))
            continue
        lo = max(0, c - back, int(np.ceil(starts[-1])) + 2 if starts else 0)
        hi = min(T - 1, c + fwd)
        if hi < lo:
            starts.append(float(c))
            continue
        frames = np.arange(lo, hi + 1)
        score = np.log(onset[frames] + 1e-6) - 0.5 * ((frames - c) / sigma) ** 2
        j = int(frames[np.argmax(score)])
        offset = 0.0
        if 0 < j < T - 1:
            a, b, cc = (np.log(onset[j + d] + 1e-6) for d in (-1, 0, 1))
            den = a - 2 * b + cc
            if den < 0:
                offset = float(np.clip(0.5 * (a - cc) / den, -0.5, 0.5))
        starts.append(j + offset)
    spans = []
    for i in range(count):
        end = token_frames[last_token[i]] + 1
        spans.append((starts[i] * HOP, max(end, starts[i] + 1) * HOP))
    return spans


def monotonic_spans(spans, min_gap=0.01):
    """Make starts strictly increasing and each end > start (decode can tie when a refine window closes)."""
    out = []
    previous = None
    for start, end in spans:
        if previous is not None and start <= previous + min_gap / 2:
            start = previous + min_gap
        out.append([start, max(end, start + min_gap)])
        previous = start
    for i in range(len(out) - 1):
        out[i][1] = min(out[i][1], out[i + 1][0])
    return [(a, b) for a, b in out]


def split_lines(spans, lines):
    """Regroup a flat span list into per-line lists (None for lines with no syllables)."""
    out, k = [], 0
    for syllables in lines:
        if not syllables:
            out.append(None)
            continue
        out.append(spans[k:k + len(syllables)])
        k += len(syllables)
    return out


# ---------------------------------------------------------------------------
# Cross-check: per-line disagreement flags between the primary and a second aligner.
# ---------------------------------------------------------------------------

def cross_check(primary, secondary, texts=None, *, counts=None, line_threshold=LINE_START_THRESHOLD,
                syllable_threshold=SYLLABLE_MEDIAN_THRESHOLD):
    """Compare per-line start lists. ``primary``/``secondary``: lists (per lyric line) of syllable start
    lists, or None where that aligner has no timing (None on both sides = a line with no syllables,
    left out of the summary unless ``counts`` gives it syllables). A line is flagged if one side is missing, the first starts differ by more than
    ``line_threshold``, or the median absolute per-syllable difference exceeds ``syllable_threshold``."""
    from statistics import median

    rows = []
    for index, (a, b) in enumerate(zip(primary, secondary)):
        row = {"line": index + 1}
        if texts is not None:
            row["text"] = texts[index]
        if a is None and b is None:
            missing = counts is not None and counts[index] > 0
            row.update(flagged=missing, reasons=["both-missing"] if missing else ["no-syllables"])
            rows.append(row)
            continue
        if a is None or b is None or len(a) != len(b):
            row.update(flagged=True, reasons=["missing-" + ("primary" if a is None else "secondary")])
            rows.append(row)
            continue
        deltas = [x - y for x, y in zip(a, b)]
        line_delta = deltas[0]
        median_abs = median(abs(d) for d in deltas)
        reasons = []
        if abs(line_delta) > line_threshold:
            reasons.append("line-start")
        if median_abs > syllable_threshold:
            reasons.append("syllable-median")
        row.update(
            flagged=bool(reasons),
            reasons=reasons,
            lineStartDeltaMs=round(1000 * line_delta, 1),
            medianSyllableDeltaMs=round(1000 * median_abs, 1),
            maxSyllableDeltaMs=round(1000 * max(abs(d) for d in deltas), 1),
        )
        rows.append(row)
    lines = [r for r in rows if r.get("reasons") != ["no-syllables"]]
    flagged = sum(r["flagged"] for r in lines)
    return {
        "rule": {"lineStartMs": round(1000 * line_threshold), "medianSyllableMs": round(1000 * syllable_threshold)},
        "summary": {"lines": len(lines), "flagged": flagged, "rate": round(flagged / len(lines), 4) if lines else 0.0},
        "lines": rows,
    }


# ---------------------------------------------------------------------------
# Models (torch; loaded lazily).
# ---------------------------------------------------------------------------

def _device():
    import torch

    return "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")


def build_head(din=2560, hidden=256, drop=0.2, n_out=None):
    import torch.nn as nn
    import torch.nn.functional as F

    n_out = n_out if n_out is not None else len(ctc_phones()) + 1

    class HeadB(nn.Module):
        def __init__(self):
            super().__init__()
            self.norm = nn.LayerNorm(din)
            self.proj = nn.Linear(din, 384)
            self.drop = nn.Dropout(drop)
            self.rnn = nn.LSTM(384, hidden, num_layers=2, batch_first=True, bidirectional=True, dropout=drop)
            self.ctc = nn.Linear(2 * hidden, n_out)
            self.onset = nn.Linear(2 * hidden, 1)

        def forward(self, x):
            z = self.drop(F.gelu(self.proj(self.norm(x))))
            z, _ = self.rnn(z)
            return self.ctc(z), self.onset(z).squeeze(-1)

    return HeadB()


def load_head(path):
    import numpy as np
    import torch

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Aligner head weights not found at {path}")
    allowed = [np.dtype, np.dtypes.Float64DType, np.dtypes.Float32DType]
    scalar = getattr(getattr(np, "_core", np.core), "multiarray").scalar
    with torch.serialization.safe_globals([scalar, *allowed]):
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    state = checkpoint["state_dict"]
    din = int(checkpoint.get("din", state["norm.weight"].shape[0]))
    n_out = state["ctc.weight"].shape[0]
    if n_out != len(ctc_phones()) + 1:
        raise ValueError(f"Head {path} predicts {n_out} CTC classes; poj_g2p has {len(ctc_phones()) + 1}")
    head = build_head(din=din, n_out=n_out)
    head.load_state_dict(state)
    return head.eval(), checkpoint.get("enc")


class BreezeEncoder:
    """Frozen Breeze POJ v2 Whisper encoder; hidden layers 16 + 32 at 20 ms frames.

    Whisper takes exactly 30 s: 26 s of content plus 2 s of context each side, zero-padded at edges."""

    layers = (16, 32)

    def __init__(self, path, device):
        import torch
        from transformers import WhisperFeatureExtractor, WhisperModel

        dtype = torch.float16 if device != "cpu" else torch.float32
        self.model = WhisperModel.from_pretrained(str(path), torch_dtype=dtype, local_files_only=True).encoder
        self.model.eval().to(device)
        self.extractor = WhisperFeatureExtractor(feature_size=80)
        self.device, self.dtype = device, dtype

    def __call__(self, x):
        import numpy as np
        import torch

        chunk, context, window = 26 * SAMPLE_RATE, 2 * SAMPLE_RATE, 30 * SAMPLE_RATE
        frames = len(x) // 320
        pieces = []
        for a in range(0, len(x), chunk):
            lo = max(0, a - context)
            seg = x[lo:lo + window]
            mel = self.extractor(seg, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_features
            with torch.inference_mode():
                hidden = self.model(mel.to(self.device, self.dtype), output_hidden_states=True).hidden_states
            h = torch.cat([hidden[k] for k in self.layers], -1)[0].float().cpu().numpy()
            f0 = (a - lo) // 320
            pieces.append(h[f0:f0 + min(chunk, len(x) - a) // 320])
        H = np.concatenate(pieces)[:frames]
        if len(H) < frames:
            H = np.pad(H, ((0, frames - len(H)), (0, 0)), mode="edge")
        return H


class MmsEncoder:
    """Frozen ``facebook/mms-1b-all`` (``nan`` adapter); hidden layers 32 + 48 at 20 ms frames.

    30 s chunks with 2 s context each side, each segment normalised to zero mean, unit variance."""

    layers = (32, 48)

    def __init__(self, path, device):
        self.model = self.load_model(str(path)).eval().to(device)
        self.device = device

    @staticmethod
    def load_model(path):
        from transformers import Wav2Vec2ForCTC

        return Wav2Vec2ForCTC.from_pretrained(
            path, target_lang="nan", ignore_mismatched_sizes=True, local_files_only=True,
        ).wav2vec2

    def __call__(self, x):
        import numpy as np
        import torch

        chunk, context = 30 * SAMPLE_RATE, 2 * SAMPLE_RATE
        frames = len(x) // 320
        pieces = []
        for a in range(0, len(x), chunk):
            lo, hi = max(0, a - context), min(len(x), a + chunk + context)
            seg = x[lo:hi]
            seg = (seg - seg.mean()) / (seg.std() + 1e-6)
            with torch.inference_mode():
                hidden = self.model(torch.from_numpy(np.ascontiguousarray(seg, dtype=np.float32))[None].to(self.device),
                                    output_hidden_states=True).hidden_states
            h = torch.cat([hidden[k] for k in self.layers], -1)[0].float().cpu().numpy()
            f0 = (a - lo) // 320
            pieces.append(h[f0:f0 + min(chunk, len(x) - a) // 320])
        H = np.concatenate(pieces)[:frames]
        if len(H) < frames:
            H = np.pad(H, ((0, frames - len(H)), (0, 0)), mode="edge")
        return H


class Mms300mEncoder(MmsEncoder):
    """Frozen ``facebook/mms-300m`` (pretrained only, no adapter); hidden layers 12 + 18, same chunking."""

    layers = (12, 18)

    @staticmethod
    def load_model(path):
        from transformers import Wav2Vec2Model

        return Wav2Vec2Model.from_pretrained(path, local_files_only=True)


class WholeSongAligner:
    """Frozen encoder + trained CTC/onset head, decoding a whole song in one forced alignment."""

    aligner_name = "base-head"
    sample_rate = SAMPLE_RATE

    def __init__(self, head_path, encoder_path, *, encoder=None, head=None, device=None):
        self.head_path = Path(head_path) if head_path is not None else None
        self.encoder_path = encoder_path
        self._encoder = encoder
        self._head = head
        self._device = device

    def load(self):
        """Load the head and encoder now, so missing weights or packages raise before any alignment."""
        if self._head is None:
            self._head, _ = load_head(self.head_path)
        self._device = self._device or _device()
        if self._encoder is None:
            self._encoder = self.encoder_class(self.encoder_path, self._device)

    def release(self):
        """Drop the encoder so a second aligner can load in the same process."""
        self._encoder = None
        try:
            import torch

            if torch.backends.mps.is_available():
                torch.mps.empty_cache()
        except ImportError:
            pass

    def logits(self, samples):
        """Return (ctc_logits [T, C], onset_logits [T]) as numpy arrays for 16 kHz mono float samples."""
        import numpy as np
        import torch

        self.load()
        features = self._encoder(np.asarray(samples, dtype=np.float32))
        head = self._head.to(self._device)
        with torch.no_grad():
            ctc, onset = head(torch.from_numpy(np.asarray(features, dtype=np.float32))[None].to(self._device))
        return ctc[0].float().cpu().numpy(), onset[0].float().cpu().numpy()

    def align_song(self, lines, samples):
        """``lines``: syllable lists per lyric line (empty for lines without syllables).
        Returns per-line [(start, end)] (None for empty lines), or None when the alignment fails."""
        active = [line for line in lines if line]
        if not active:
            return None
        ctc, onset = self.logits(samples)
        spans = decode(ctc, onset, active)
        if spans is None:
            return None
        return split_lines(monotonic_spans(spans), lines)


class BreezeHeadAligner(WholeSongAligner):
    aligner_name = "breeze-head"
    encoder_class = BreezeEncoder

    def __init__(self, head_path=None, encoder_path=None, **kwargs):
        super().__init__(
            resolve_path(head_path, "KOASU_BREEZE_HEAD", DEFAULT_BREEZE_HEAD),
            resolve_path(encoder_path, "KOASU_BREEZE_ENCODER", DEFAULT_BREEZE_ENCODER),
            **kwargs,
        )


class Mms300mHeadAligner(WholeSongAligner):
    aligner_name = "mms300m-head"
    encoder_class = Mms300mEncoder

    def __init__(self, head_path=None, encoder_path=None, **kwargs):
        super().__init__(
            resolve_path(head_path, "KOASU_MMS300M_HEAD", DEFAULT_MMS300M_HEAD),
            resolve_path(encoder_path, "KOASU_MMS300M_ENCODER", DEFAULT_MMS300M_ENCODER),
            **kwargs,
        )


class MmsHeadAligner(WholeSongAligner):
    aligner_name = "mms-head"
    encoder_class = MmsEncoder

    def __init__(self, head_path=None, encoder_path=None, **kwargs):
        super().__init__(
            resolve_path(head_path, "KOASU_MMS_HEAD", DEFAULT_MMS_HEAD),
            resolve_path(encoder_path, "KOASU_MMS_ENCODER", DEFAULT_MMS_ENCODER),
            **kwargs,
        )


class AveragedAligner(WholeSongAligner):
    """Equal-weight average of several whole-song aligners' frame outputs, decoded once."""

    aligner_name = "breeze-mms300m"

    def __init__(self, members):
        self.members = list(members)

    def load(self):
        for member in self.members:
            member.load()

    def release(self):
        for member in self.members:
            member.release()

    def logits(self, samples):
        return average_logits([member.logits(samples) for member in self.members])


def create_whole_song_aligner(name, *, head_path=None, encoder_path=None, f_head_path=None, f_encoder_path=None):
    """``head_path``/``encoder_path`` configure the named aligner; for ``breeze-mms300m`` they configure
    its e half and ``f_head_path``/``f_encoder_path`` its f half."""
    name = ALIASES.get(name, name)
    if name == "breeze-mms300m":
        return AveragedAligner([
            create_whole_song_aligner("breeze-head", head_path=head_path, encoder_path=encoder_path),
            create_whole_song_aligner("mms300m-head", head_path=f_head_path, encoder_path=f_encoder_path),
        ])
    if name == "breeze-head":
        aligner = BreezeHeadAligner(head_path, encoder_path)
    elif name == "mms300m-head":
        aligner = Mms300mHeadAligner(head_path, encoder_path)
    elif name == "mms-head":
        aligner = MmsHeadAligner(head_path, encoder_path)
    else:
        raise ValueError(f"Unsupported whole-song aligner {name!r}; choose from {WHOLE_SONG_ALIGNERS}")
    if not Path(aligner.head_path).is_file():
        raise FileNotFoundError(f"{name} head weights not found at {aligner.head_path}")
    return aligner
