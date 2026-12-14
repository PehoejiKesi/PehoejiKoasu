"""Multi-backend CTC / forced-alignment adapters for Taigi POJ syllable timing.

Supported aligners:
- ``mms-nan``: ``facebook/mms-1b-all`` with the Southern Min (``nan``) adapter.
- ``mms-fa``: ``torchaudio.pipelines.MMS_FA`` (300M boundary aligner with ``*`` wildcard).
- ``omniasr``: ``aadel4/omniASR-CTC-1B`` (HF Wav2Vec2ForCTC port of Meta's Apache-2.0
  ``facebook/omniASR-CTC-1B`` supporting ``nan_Latn``).
- ``sofa``: SOFA singing-oriented forced aligner adapter consuming ``poj_g2p.py``
  phoneme exports and ``--sofa-ckpt`` / ``KOASU_SOFA_CKPT`` / default model path.
"""

from __future__ import annotations

import os
from pathlib import Path
from statistics import mean
import unicodedata

# Strip all POJ combining tone marks in NFD, including both tone-9 forms (U+0306, U+030B).
TONE_MARKS = dict.fromkeys(map(ord, "\u0300\u0301\u0302\u0304\u0306\u030b\u030c\u030d"))

DEFAULT_SOFA_CKPT = Path("/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt")
# Updated from Gold Benchmark results; --aligner auto checks SOFA checkpoint first.
DEFAULT_AUTO_ALIGNER = "mms-nan"
SUPPORTED_ALIGNERS = ("auto", "mms-nan", "mms-fa", "omniasr", "sofa", "sofa-hybrid")


def without_tones(text: str) -> str:
    return unicodedata.normalize("NFD", text).translate(TONE_MARKS)


def _interpolate_missing_spans(
    raw_spans: list[tuple[float, float] | None],
    window_start: float,
    window_end: float,
) -> list[tuple[float, float]]:
    """Fill OOV/wildcard None entries proportionally between neighboring valid spans."""
    n = len(raw_spans)
    if n == 0:
        return []
    result: list[tuple[float, float] | None] = list(raw_spans)
    i = 0
    while i < n:
        if result[i] is not None:
            i += 1
            continue
        j = i
        while j < n and result[j] is None:
            j += 1
        left_t = result[i - 1][1] if i > 0 and result[i - 1] is not None else window_start
        right_t = result[j][0] if j < n and result[j] is not None else window_end
        if right_t <= left_t:
            right_t = left_t + 0.08 * (j - i)
        step = (right_t - left_t) / (j - i)
        for k in range(i, j):
            a = left_t + (k - i) * step
            b = left_t + (k - i + 1) * step
            result[k] = (a, max(a + 0.01, b))
        i = j
    return [span for span in result if span is not None]


class BaseSyllableAligner:
    """Common interface for all forced-alignment backends."""

    sample_rate = 16000
    aligner_name = "base"

    @classmethod
    def read_samples(cls, wav):
        import numpy as np
        from scipy.io import wavfile

        sample_rate, samples = wavfile.read(wav)
        if sample_rate != cls.sample_rate or samples.ndim != 1 or samples.dtype != np.int16:
            raise ValueError(f"{cls.aligner_name} alignment expects a 16 kHz mono 16-bit PCM WAV")
        return samples.astype(np.float32) / 32768.0

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        raise NotImplementedError

    def align(self, syllables, start, end, *, samples=None):
        result = self.align_with_confidence(syllables, start, end, samples=samples)
        if result is None:
            return None
        spans, confidence = result
        valid = [c for c in confidence if c > 0.0]
        if not valid:
            return None
        if min(valid) < 0.25 or mean(valid) < 0.5:
            return None
        return spans


class MmsNanAligner(BaseSyllableAligner):
    """CTC forced aligner using ``facebook/mms-1b-all`` with the ``nan`` adapter."""

    sample_rate = 16000
    aligner_name = "mms-nan"

    def __init__(self, wav, *, local_files_only=True):
        import torch
        from torchaudio.functional import forced_align, merge_tokens
        from transformers import AutoProcessor, Wav2Vec2ForCTC

        self.samples = self.read_samples(wav) if wav is not None else None
        self.torch = torch
        self.forced_align = forced_align
        self.merge_tokens = merge_tokens

        model_id = "facebook/mms-1b-all"
        self.processor = AutoProcessor.from_pretrained(
            model_id, target_lang="nan", local_files_only=local_files_only
        )
        self.model = Wav2Vec2ForCTC.from_pretrained(
            model_id, target_lang="nan", local_files_only=local_files_only
        ).eval()
        self.device = "cpu"
        if torch.backends.mps.is_available():
            try:
                self.model.to("mps")
                self.device = "mps"
            except RuntimeError:
                self.model.to("cpu")
        self.tokenizer = self.processor.tokenizer
        self.vocab = self.tokenizer.get_vocab()
        self.blank = self.tokenizer.pad_token_id
        self.folded_labels = torch.arange(self.model.config.vocab_size)
        for char, label in self.vocab.items():
            folded = without_tones(char)
            self.folded_labels[label] = self.vocab.get(folded, label) if folded else self.blank

    def encode_syllable(self, syllable: str) -> list[int]:
        text = without_tones(syllable.casefold().replace("ⁿ", "nn"))
        return [self.vocab[char] for char in text] if text and all(char in self.vocab for char in text) else []

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        """Return CTC spans and per-syllable scores, tolerating isolated OOV/loanword tokens."""
        targets: list[int] = []
        ranges: list[tuple[int, int] | None] = []
        previous_word = None
        sep_word = self.vocab.get("|", self.blank)
        sep_syl = self.vocab.get("-", sep_word)

        for syllable, word in syllables:
            labels = self.encode_syllable(syllable)
            if not labels:
                # Tolerate OOV / English / Japanese loanwords without discarding the line/stanza.
                if targets and sep_word != self.blank and targets[-1] != sep_word:
                    targets.append(sep_word)
                ranges.append(None)
                previous_word = word
                continue
            if targets:
                sep = sep_syl if word == previous_word else sep_word
                if sep != self.blank and targets[-1] != sep:
                    targets.append(sep)
            first = len(targets)
            targets.extend(labels)
            ranges.append((first, len(targets)))
            previous_word = word

        if not targets:
            return None

        first_sample = round(start * self.sample_rate)
        recording = self.samples if samples is None else samples
        if recording is None:
            return None
        clip = recording[first_sample : round(end * self.sample_rate)]
        if len(clip) < self.sample_rate / 4:
            return None

        inputs = self.processor(clip, sampling_rate=self.sample_rate, return_tensors="pt")
        with self.torch.inference_mode():
            try:
                logits = self.model(**inputs.to(self.device)).logits.cpu()
            except (NotImplementedError, RuntimeError):
                if self.device == "cpu":
                    raise
                self.device = "cpu"
                self.model.to("cpu")
                logits = self.model(**inputs.to("cpu")).logits
            probabilities = logits.softmax(-1)
            labels_idx = self.folded_labels.expand_as(probabilities)
            folded = self.torch.zeros_like(probabilities).scatter_add_(-1, labels_idx, probabilities)
            emissions = folded.clamp_min(self.torch.finfo(folded.dtype).tiny).log()
        required_frames = len(targets) + sum(left == right for left, right in zip(targets, targets[1:]))
        if emissions.size(1) < required_frames:
            return None

        path, scores = self.forced_align(emissions, self.torch.tensor([targets]), blank=self.blank)
        tokens = self.merge_tokens(path[0], scores[0].exp(), blank=self.blank)
        if [token.token for token in tokens] != targets:
            return None

        frame_seconds = len(clip) / (emissions.size(1) * self.sample_rate)
        origin = first_sample / self.sample_rate
        raw_spans: list[tuple[float, float] | None] = []
        confidence: list[float] = []
        for span_range in ranges:
            if span_range is None:
                raw_spans.append(None)
                confidence.append(0.0)
            else:
                a, b = span_range
                confidence.append(float(mean(token.score for token in tokens[a:b])))
                raw_spans.append(
                    (
                        origin + tokens[a].start * frame_seconds,
                        origin + tokens[b - 1].end * frame_seconds,
                    )
                )
        spans = _interpolate_missing_spans(raw_spans, origin, origin + len(clip) / self.sample_rate)
        return spans, confidence


class MmsFaAligner(BaseSyllableAligner):
    """Forced aligner using ``torchaudio.pipelines.MMS_FA`` (300M boundary aligner).

    Maps POJ syllables to ``a-z`` + ``'`` and inserts ``*`` wildcard tokens for
    OOV/loanword syllables and inter-line gaps.
    """

    sample_rate = 16000
    aligner_name = "mms-fa"

    def __init__(self, wav, *, bundle=None):
        import torch
        import torchaudio
        from torchaudio.functional import forced_align, merge_tokens

        self.samples = self.read_samples(wav) if wav is not None else None
        self.torch = torch
        self.forced_align = forced_align
        self.merge_tokens = merge_tokens

        self.bundle = bundle if bundle is not None else torchaudio.pipelines.MMS_FA
        self.model = self.bundle.get_model(with_star=True).eval()
        self.labels = self.bundle.get_labels(star="*")
        self.dictionary = self.bundle.get_dict(star="*")
        self.blank = self.dictionary.get("-", 0)
        self.star = self.dictionary.get("*")
        self.device = "cpu"
        if torch.backends.mps.is_available():
            try:
                self.model.to("mps")
                self.device = "mps"
            except RuntimeError:
                self.model.to("cpu")

    def encode_syllable(self, syllable: str) -> list[int]:
        from poj_g2p import to_mms_fa_token

        token = to_mms_fa_token(syllable)
        if token == "*":
            return []
        ids = [self.dictionary[ch] for ch in token if ch in self.dictionary]
        return ids

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        targets: list[int] = []
        ranges: list[tuple[int, int] | None] = []
        star_id = self.star

        for idx, (syllable, _word) in enumerate(syllables):
            ids = self.encode_syllable(syllable)
            if not ids:
                if star_id is not None and (not targets or targets[-1] != star_id):
                    targets.append(star_id)
                ranges.append(None)
                continue
            if idx == 0 and star_id is not None:
                targets.append(star_id)
            first = len(targets)
            targets.extend(ids)
            ranges.append((first, len(targets)))
        if star_id is not None and targets and targets[-1] != star_id:
            targets.append(star_id)

        if not any(r is not None for r in ranges):
            return None

        first_sample = round(start * self.sample_rate)
        recording = self.samples if samples is None else samples
        if recording is None:
            return None
        clip = recording[first_sample : round(end * self.sample_rate)]
        if len(clip) < self.sample_rate / 4:
            return None

        waveform = self.torch.from_numpy(clip).unsqueeze(0)
        with self.torch.inference_mode():
            try:
                emissions, _ = self.model(waveform.to(self.device))
                emissions = emissions.cpu()
            except (NotImplementedError, RuntimeError):
                if self.device == "cpu":
                    raise
                self.device = "cpu"
                self.model.to("cpu")
                emissions, _ = self.model(waveform.to("cpu"))
            if star_id is not None and emissions.size(-1) == len(self.labels) - 1:
                # Append star emission column if model did not include it natively.
                star_col = self.torch.zeros((emissions.size(0), emissions.size(1), 1), dtype=emissions.dtype)
                emissions = self.torch.cat([emissions, star_col], dim=-1)
            log_probs = self.torch.log_softmax(emissions, dim=-1)

        required_frames = len(targets) + sum(left == right for left, right in zip(targets, targets[1:]))
        if log_probs.size(1) < required_frames:
            return None

        path, scores = self.forced_align(log_probs, self.torch.tensor([targets], dtype=self.torch.int32), blank=self.blank)
        tokens = self.merge_tokens(path[0], scores[0].exp(), blank=self.blank)
        if [token.token for token in tokens] != targets:
            return None

        frame_seconds = len(clip) / (log_probs.size(1) * self.sample_rate)
        origin = first_sample / self.sample_rate
        raw_spans: list[tuple[float, float] | None] = []
        confidence: list[float] = []
        for span_range in ranges:
            if span_range is None:
                raw_spans.append(None)
                confidence.append(0.0)
            else:
                a, b = span_range
                confidence.append(float(mean(token.score for token in tokens[a:b])))
                raw_spans.append(
                    (
                        origin + tokens[a].start * frame_seconds,
                        origin + tokens[b - 1].end * frame_seconds,
                    )
                )
        spans = _interpolate_missing_spans(raw_spans, origin, origin + len(clip) / self.sample_rate)
        return spans, confidence


class OmniAsrAligner(BaseSyllableAligner):
    """CTC forced aligner using ``aadel4/omniASR-CTC-1B`` (HF port of Meta OmniASR-CTC-1B)."""

    sample_rate = 16000
    aligner_name = "omniasr"
    model_id = "aadel4/omniASR-CTC-1B"

    def __init__(self, wav, *, local_files_only=False):
        import torch
        from torchaudio.functional import forced_align, merge_tokens
        from transformers import AutoFeatureExtractor, AutoTokenizer, Wav2Vec2ForCTC

        self.samples = self.read_samples(wav) if wav is not None else None
        self.torch = torch
        self.forced_align = forced_align
        self.merge_tokens = merge_tokens

        try:
            self.feature_extractor = AutoFeatureExtractor.from_pretrained(
                self.model_id, local_files_only=local_files_only
            )
            self.tokenizer = AutoTokenizer.from_pretrained(
                self.model_id, local_files_only=local_files_only
            )
            self.model = Wav2Vec2ForCTC.from_pretrained(
                self.model_id, local_files_only=local_files_only
            ).eval()
        except Exception as exc:
            raise RuntimeError(
                f"OmniASR model {self.model_id!r} unavailable (local_files_only={local_files_only}): {exc}"
            ) from exc

        self.device = "cpu"
        if torch.backends.mps.is_available():
            try:
                self.model.to("mps")
                self.device = "mps"
            except RuntimeError:
                self.model.to("cpu")

        self.vocab = self.tokenizer.get_vocab()
        self.blank = self.tokenizer.pad_token_id if self.tokenizer.pad_token_id is not None else 0
        self.folded_labels = torch.arange(self.model.config.vocab_size)
        for char, label in self.vocab.items():
            if label >= self.model.config.vocab_size:
                continue
            folded = without_tones(char)
            if folded and folded in self.vocab and self.vocab[folded] < self.model.config.vocab_size:
                self.folded_labels[label] = self.vocab[folded]

    def encode_syllable(self, syllable: str) -> list[int]:
        text = without_tones(syllable.casefold().replace("ⁿ", "nn"))
        if not text:
            return []
        if all(ch in self.vocab for ch in text):
            return [self.vocab[ch] for ch in text]
        # Fallback to tokenizer encoding (handles subword / BPE vocabularies cleanly).
        ids = self.tokenizer.encode(text, add_special_tokens=False)
        unk = getattr(self.tokenizer, "unk_token_id", None)
        return [tok for tok in ids if tok != self.blank and tok != unk]

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        targets: list[int] = []
        ranges: list[tuple[int, int] | None] = []
        sep_word = self.vocab.get("|", self.vocab.get(" ", self.blank))

        for syllable, _word in syllables:
            labels = self.encode_syllable(syllable)
            if not labels:
                if targets and sep_word != self.blank and targets[-1] != sep_word:
                    targets.append(sep_word)
                ranges.append(None)
                continue
            if targets and sep_word != self.blank and targets[-1] != sep_word:
                targets.append(sep_word)
            first = len(targets)
            targets.extend(labels)
            ranges.append((first, len(targets)))

        if not targets:
            return None

        first_sample = round(start * self.sample_rate)
        recording = self.samples if samples is None else samples
        if recording is None:
            return None
        clip = recording[first_sample : round(end * self.sample_rate)]
        if len(clip) < self.sample_rate / 4:
            return None

        inputs = self.feature_extractor(clip, sampling_rate=self.sample_rate, return_tensors="pt")
        with self.torch.inference_mode():
            try:
                logits = self.model(**inputs.to(self.device)).logits.cpu()
            except (NotImplementedError, RuntimeError):
                if self.device == "cpu":
                    raise
                self.device = "cpu"
                self.model.to("cpu")
                logits = self.model(**inputs.to("cpu")).logits
            probabilities = logits.softmax(-1)
            labels_idx = self.folded_labels[: probabilities.size(-1)].expand_as(probabilities)
            folded = self.torch.zeros_like(probabilities).scatter_add_(-1, labels_idx, probabilities)
            emissions = folded.clamp_min(self.torch.finfo(folded.dtype).tiny).log()

        required_frames = len(targets) + sum(left == right for left, right in zip(targets, targets[1:]))
        if emissions.size(1) < required_frames:
            return None

        path, scores = self.forced_align(emissions, self.torch.tensor([targets]), blank=self.blank)
        tokens = self.merge_tokens(path[0], scores[0].exp(), blank=self.blank)
        if [token.token for token in tokens] != targets:
            return None

        frame_seconds = len(clip) / (emissions.size(1) * self.sample_rate)
        origin = first_sample / self.sample_rate
        raw_spans: list[tuple[float, float] | None] = []
        confidence: list[float] = []
        for span_range in ranges:
            if span_range is None:
                raw_spans.append(None)
                confidence.append(0.0)
            else:
                a, b = span_range
                confidence.append(float(mean(token.score for token in tokens[a:b])))
                raw_spans.append(
                    (
                        origin + tokens[a].start * frame_seconds,
                        origin + tokens[b - 1].end * frame_seconds,
                    )
                )
        spans = _interpolate_missing_spans(raw_spans, origin, origin + len(clip) / self.sample_rate)
        return spans, confidence


class SofaAligner(BaseSyllableAligner):
    """Adapter interface for Stage 2 Taigi SOFA singing-oriented forced aligner.

    Resolves checkpoint path in order:
    1. Explicit ``ckpt_path`` (``--sofa-ckpt``)
    2. ``KOASU_SOFA_CKPT`` environment variable
    3. ``/Volumes/AI4TB/orca/models/koasu-sofa-poj/best.ckpt``
    """

    sample_rate = 16000
    aligner_name = "sofa"

    @classmethod
    def resolve_checkpoint(cls, ckpt_path: str | Path | None = None) -> Path:
        if ckpt_path is not None:
            return Path(ckpt_path)
        env_path = os.environ.get("KOASU_SOFA_CKPT")
        if env_path:
            return Path(env_path)
        return DEFAULT_SOFA_CKPT

    @classmethod
    def is_available(cls, ckpt_path: str | Path | None = None) -> bool:
        return cls.resolve_checkpoint(ckpt_path).is_file()

    def __init__(self, wav, *, ckpt_path: str | Path | None = None, runner=None, edge_weight: float | None = None):
        self.ckpt_path = self.resolve_checkpoint(ckpt_path)
        self.runner = runner
        self.edge_weight = edge_weight
        self.samples = self.read_samples(wav) if wav is not None else None
        if self.runner is None and not self.ckpt_path.is_file():
            raise FileNotFoundError(
                f"SOFA checkpoint not found at {self.ckpt_path}. "
                "Provide --sofa-ckpt or set KOASU_SOFA_CKPT once Stage 2 training completes."
            )

    def _ensure_runner(self):
        if self.runner is not None:
            return self.runner
        from sofa_poj_model import SofaInferenceRunner

        self.runner = SofaInferenceRunner(self.ckpt_path, edge_weight=self.edge_weight)
        return self.runner

    def build_phoneme_plan(self, syllables):
        """Return (flat_phonemes, syllable_phone_ranges) using poj_g2p.py."""
        from poj_g2p import analyze_syllable

        phones: list[str] = ["SP"]
        ranges: list[tuple[int, int]] = []
        for syllable, _word in syllables:
            analysis = analyze_syllable(syllable)
            start_idx = len(phones)
            phones.extend(analysis.phones)
            ranges.append((start_idx, len(phones)))
        phones.append("SP")
        return phones, ranges

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        if not syllables:
            return None
        phones, ranges = self.build_phoneme_plan(syllables)
        first_sample = round(start * self.sample_rate)
        recording = self.samples if samples is None else samples
        if recording is None:
            return None
        clip = recording[first_sample : round(end * self.sample_rate)]
        if len(clip) < self.sample_rate / 4:
            return None

        runner = self._ensure_runner()
        # Runner contract: runner(clip, sample_rate, phones, ckpt_path) -> list[(start_rel, end_rel, conf)]
        syl_starts = {a for a, _ in ranges}
        try:
            phone_spans = runner(clip, self.sample_rate, phones, self.ckpt_path, optional_sp_before=syl_starts)
        except TypeError:
            phone_spans = runner(clip, self.sample_rate, phones, self.ckpt_path)
        if not phone_spans or len(phone_spans) != len(phones):
            return None

        origin = first_sample / self.sample_rate
        spans: list[tuple[float, float]] = []
        confidence: list[float] = []
        for a, b in ranges:
            seg = phone_spans[a:b]
            spans.append((origin + float(seg[0][0]), origin + float(seg[-1][1])))
            confidence.append(float(mean(item[2] for item in seg)))
        return spans, confidence


class SofaHybridAligner(BaseSyllableAligner):
    """Hybrid aligner combining 10 ms pitch-aware SOFA with MMS-nan CTC anchor fusion."""

    sample_rate = 16000
    aligner_name = "sofa-hybrid"

    def __init__(
        self,
        wav,
        *,
        ckpt_path: str | Path | None = None,
        local_files_only: bool = True,
        sofa_weight: float = 0.65,
    ):
        self.samples = self.read_samples(wav) if wav is not None else None
        self.sofa = SofaAligner(None, ckpt_path=ckpt_path)
        self.mms = MmsNanAligner(None, local_files_only=local_files_only)
        self.sofa_weight = float(sofa_weight)

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        recording = self.samples if samples is None else samples
        if recording is None or not syllables:
            return None

        sofa_res = self.sofa.align_with_confidence(syllables, start, end, samples=recording)
        mms_res = self.mms.align_with_confidence(syllables, start, end, samples=recording)

        if sofa_res is None:
            return mms_res
        if mms_res is None:
            return sofa_res

        sofa_spans, sofa_confs = sofa_res
        mms_spans, mms_confs = mms_res
        if len(sofa_spans) != len(mms_spans):
            return sofa_res

        fused_spans: list[tuple[float, float]] = []
        fused_confs: list[float] = []
        prev_end = start
        for (sa, sb), sc, (ma, mb), mc in zip(sofa_spans, sofa_confs, mms_spans, mms_confs):
            # When both agree within 250 ms, confidence-weighted blend favoring SOFA's 10 ms precision.
            # When they disagree strongly, trust the higher-confidence backend.
            if abs(sa - ma) <= 0.25 and mc > 0.0:
                w_s = self.sofa_weight * max(0.15, sc)
                w_m = (1.0 - self.sofa_weight) * max(0.15, mc)
                a = (w_s * sa + w_m * ma) / (w_s + w_m)
                b = max(a + 0.04, sb)
                conf = max(sc, 0.5 * (sc + mc))
            elif mc >= sc + 0.25:
                a, b, conf = ma, max(ma + 0.04, sb if sb > ma + 0.04 else mb), mc
            else:
                a, b, conf = sa, sb, sc
            a = max(prev_end, a)
            b = max(a + 0.04, b)
            fused_spans.append((a, b))
            fused_confs.append(float(conf))
            prev_end = b
        return fused_spans, fused_confs


def resolve_auto_aligner_name(sofa_ckpt: str | Path | None = None) -> str:
    """Choose ``sofa`` when a checkpoint exists, else the top-scoring verified aligner."""
    if SofaAligner.is_available(sofa_ckpt):
        return "sofa"
    return DEFAULT_AUTO_ALIGNER


def create_aligner(
    aligner_name: str,
    wav,
    *,
    sofa_ckpt: str | Path | None = None,
    local_files_only: bool = True,
) -> BaseSyllableAligner:
    """Instantiate the requested forced-alignment backend."""
    selected = resolve_auto_aligner_name(sofa_ckpt) if aligner_name == "auto" else aligner_name
    if selected == "mms-nan":
        return MmsNanAligner(wav, local_files_only=local_files_only)
    if selected == "mms-fa":
        return MmsFaAligner(wav)
    if selected == "omniasr":
        return OmniAsrAligner(wav, local_files_only=local_files_only)
    if selected == "sofa":
        return SofaAligner(wav, ckpt_path=sofa_ckpt)
    if selected == "sofa-hybrid":
        return SofaHybridAligner(wav, ckpt_path=sofa_ckpt, local_files_only=local_files_only)
    raise ValueError(f"Unsupported aligner {aligner_name!r}; choose from {SUPPORTED_ALIGNERS}")
