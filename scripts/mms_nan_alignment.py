"""CTC timing candidates from the cached MMS Taigi adapter."""

from statistics import mean
import unicodedata


TONE_MARKS = dict.fromkeys(map(ord, "\u0300\u0301\u0302\u0304\u0306\u030c\u030d"))


def without_tones(text):
    return unicodedata.normalize("NFD", text).translate(TONE_MARKS)


class MmsNanAligner:
    sample_rate = 16000

    def __init__(self, wav):
        import torch
        from torchaudio.functional import forced_align, merge_tokens
        from transformers import AutoProcessor, Wav2Vec2ForCTC

        self.samples = self.read_samples(wav)
        self.torch = torch
        self.forced_align = forced_align
        self.merge_tokens = merge_tokens

        model_id = "facebook/mms-1b-all"
        self.processor = AutoProcessor.from_pretrained(model_id, target_lang="nan", local_files_only=True)
        self.model = Wav2Vec2ForCTC.from_pretrained(
            model_id, target_lang="nan", local_files_only=True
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

    @classmethod
    def read_samples(cls, wav):
        import numpy as np
        from scipy.io import wavfile

        sample_rate, samples = wavfile.read(wav)
        if sample_rate != cls.sample_rate or samples.ndim != 1 or samples.dtype != np.int16:
            raise ValueError("MMS alignment expects a 16 kHz mono 16-bit PCM WAV")
        return samples.astype(np.float32) / 32768

    def encode_syllable(self, syllable):
        text = without_tones(syllable.casefold().replace("ⁿ", "nn"))
        return [self.vocab[char] for char in text] if all(char in self.vocab for char in text) else []

    def align_with_confidence(self, syllables, start, end, *, samples=None):
        """Return CTC spans and per-syllable scores without filtering weak tokens."""
        targets = []
        ranges = []
        previous_word = None
        for syllable, word in syllables:
            labels = self.encode_syllable(syllable)
            if not labels:
                return None
            if targets:
                targets.append(self.vocab["-" if word == previous_word else "|"])
            first = len(targets)
            targets.extend(labels)
            ranges.append((first, len(targets)))
            previous_word = word

        first_sample = round(start * self.sample_rate)
        recording = self.samples if samples is None else samples
        samples = recording[first_sample:round(end * self.sample_rate)]
        if len(samples) < self.sample_rate / 4:
            return None

        inputs = self.processor(samples, sampling_rate=self.sample_rate, return_tensors="pt")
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
            labels = self.folded_labels.expand_as(probabilities)
            folded = self.torch.zeros_like(probabilities).scatter_add_(-1, labels, probabilities)
            emissions = folded.clamp_min(self.torch.finfo(folded.dtype).tiny).log()
        required_frames = len(targets) + sum(left == right for left, right in zip(targets, targets[1:]))
        if emissions.size(1) < required_frames:
            return None

        path, scores = self.forced_align(emissions, self.torch.tensor([targets]), blank=self.blank)
        tokens = self.merge_tokens(path[0], scores[0].exp(), blank=self.blank)
        if [token.token for token in tokens] != targets:
            return None

        # A forced path exists even when accompaniment masks the lyric.
        confidence = [mean(token.score for token in tokens[a:b]) for a, b in ranges]
        frame_seconds = len(samples) / (emissions.size(1) * self.sample_rate)
        origin = first_sample / self.sample_rate
        spans = [
            (origin + tokens[a].start * frame_seconds, origin + tokens[b - 1].end * frame_seconds)
            for a, b in ranges
        ]
        return spans, confidence

    def align(self, syllables, start, end, *, samples=None):
        result = self.align_with_confidence(syllables, start, end, samples=samples)
        if result is None:
            return None
        spans, confidence = result
        if min(confidence) < 0.25 or mean(confidence) < 0.5:
            return None
        return spans
