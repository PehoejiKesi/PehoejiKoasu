#!/usr/bin/env python3
"""Pitch-aware 10 ms Taigi POJ SOFA singing forced-alignment model and decoder.

Implements:
- 10 ms (16 kHz, hop=160, n_fft=1024) 80-bin log-mel + normalized log-F0,
  voicing confidence, delta log-F0, and vocal RMS energy features (84 channels).
- Multi-scale 1D U-Net + Conformer + BiGRU acoustic model (~18M params)
  predicting per-frame phoneme logits ``[B, T, V]`` and boundary edge logits ``[B, T]``.
- Blank-free monotonic ``ForwardSum`` alignment loss, masked boundary BCE loss,
  and 1D Total-Variation smoothness loss.
- Joint Occupancy + Edge Viterbi decoder matching ``SofaAligner``'s runner contract:
  ``runner(clip, sample_rate, phones, ckpt_path) -> list[(start_rel, end_rel, conf)]``.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    HAS_TORCH = True
except ImportError:
    torch = None  # type: ignore[assignment]
    nn = None  # type: ignore[assignment]
    F = None  # type: ignore[assignment]
    HAS_TORCH = False

from poj_g2p import PHONEME_INVENTORY

SAMPLE_RATE = 16000
HOP_LENGTH = 160  # 10.0 ms at 16 kHz
HOP_SEC = HOP_LENGTH / SAMPLE_RATE
N_FFT = 1024
WIN_LENGTH = 1024
N_MELS = 80
FMIN = 40.0
FMAX = 7600.0
N_PITCH_FEATS = 4
INPUT_DIM = N_MELS + N_PITCH_FEATS  # 84

PHONEME_VOCAB: tuple[str, ...] = PHONEME_INVENTORY
PHONE_TO_ID: dict[str, int] = {p: i for i, p in enumerate(PHONEME_VOCAB)}
ID_TO_PHONE: dict[int, str] = {i: p for i, p in enumerate(PHONEME_VOCAB)}
VOCAB_SIZE = len(PHONEME_VOCAB)

_MEL_BASIS_CACHE: dict[tuple[int, int, int, float, float], np.ndarray] = {}


def _hz_to_mel(hz: np.ndarray | float) -> np.ndarray | float:
    return 2595.0 * np.log10(1.0 + np.asarray(hz, dtype=np.float64) / 700.0)


def _mel_to_hz(mel: np.ndarray | float) -> np.ndarray | float:
    return 700.0 * (10.0 ** (np.asarray(mel, dtype=np.float64) / 2595.0) - 1.0)


def get_mel_filterbank(
    sr: int = SAMPLE_RATE,
    n_fft: int = N_FFT,
    n_mels: int = N_MELS,
    fmin: float = FMIN,
    fmax: float = FMAX,
) -> np.ndarray:
    """Build (and cache) an ``(n_mels, n_fft // 2 + 1)`` triangular mel filterbank."""
    key = (sr, n_fft, n_mels, fmin, fmax)
    cached = _MEL_BASIS_CACHE.get(key)
    if cached is not None:
        return cached

    n_freqs = n_fft // 2 + 1
    fft_freqs = np.linspace(0.0, sr / 2.0, n_freqs, dtype=np.float64)
    mel_pts = np.linspace(float(_hz_to_mel(fmin)), float(_hz_to_mel(fmax)), n_mels + 2)
    hz_pts = _mel_to_hz(mel_pts)

    fb = np.zeros((n_mels, n_freqs), dtype=np.float32)
    for m in range(n_mels):
        f_left, f_center, f_right = hz_pts[m], hz_pts[m + 1], hz_pts[m + 2]
        denom_l = max(1e-6, f_center - f_left)
        denom_r = max(1e-6, f_right - f_center)
        left_slope = (fft_freqs - f_left) / denom_l
        right_slope = (f_right - fft_freqs) / denom_r
        tri = np.maximum(0.0, np.minimum(left_slope, right_slope))
        # Area normalization (Slaney-style)
        enorm = 2.0 / max(1e-6, f_right - f_left)
        fb[m] = (tri * enorm).astype(np.float32)

    _MEL_BASIS_CACHE[key] = fb
    return fb


def _frame_signal(samples: np.ndarray, frame_len: int, hop_len: int, n_frames: int) -> np.ndarray:
    """Extract center-aligned frames of shape ``(n_frames, frame_len)``."""
    pad_left = frame_len // 2
    needed_len = pad_left + (n_frames - 1) * hop_len + frame_len
    pad_right = max(0, needed_len - (pad_left + len(samples)))
    padded = np.pad(samples, (pad_left, pad_right), mode="constant")
    strides = (padded.strides[0] * hop_len, padded.strides[0])
    return np.lib.stride_tricks.as_strided(
        padded, shape=(n_frames, frame_len), strides=strides
    ).copy()


def extract_f0_and_voicing(
    samples: np.ndarray,
    sr: int = SAMPLE_RATE,
    hop_length: int = HOP_LENGTH,
    n_frames: int | None = None,
    fmin: float = 75.0,
    fmax: float = 750.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fast vectorized FFT-autocorrelation F0, voicing, delta-log-F0, and RMS energy.

    Returns four float32 arrays of shape ``(T,)`` on the exact 10 ms frame grid:
    ``(log_f0_norm, voicing, delta_log_f0, rms_norm)``.
    """
    x = np.asarray(samples, dtype=np.float32)
    if n_frames is None:
        n_frames = max(1, int(round(len(x) / hop_length)))

    win_len = int(round(0.040 * sr))  # 40 ms window (640 samples at 16 kHz)
    frames = _frame_signal(x, win_len, hop_length, n_frames)
    frames = frames - frames.mean(axis=1, keepdims=True)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12).astype(np.float32)

    # Vectorized autocorrelation via zero-padded rfft
    fft_size = 1 << (2 * win_len - 1).bit_length()
    spec = np.fft.rfft(frames, n=fft_size, axis=1)
    acf = np.fft.irfft(spec * np.conj(spec), n=fft_size, axis=1)[:, :win_len]
    power = np.maximum(acf[:, 0], 1e-8)
    nacf = acf / power[:, None]

    min_lag = max(2, int(math.floor(sr / fmax)))
    max_lag = min(win_len - 2, int(math.ceil(sr / fmin)))
    search = nacf[:, min_lag : max_lag + 1]

    # Find local maxima inside [min_lag, max_lag]
    if search.shape[1] >= 3:
        is_peak = np.zeros_like(search, dtype=bool)
        is_peak[:, 1:-1] = (search[:, 1:-1] > search[:, :-2]) & (search[:, 1:-1] >= search[:, 2:])
        peak_vals = np.where(is_peak, search, -1.0)
        max_peak = np.max(peak_vals, axis=1)
        # Prefer first strong peak (>= 0.85 * max_peak) to avoid octave-halving jumps
        strong = peak_vals >= np.maximum(0.40, 0.85 * max_peak[:, None])
        has_strong = np.any(strong, axis=1)
        first_idx = np.argmax(strong, axis=1)
        best_lag = first_idx + min_lag
        voicing = np.where(has_strong, peak_vals[np.arange(n_frames), first_idx], 0.0)
    else:
        best_lag = np.full(n_frames, min_lag, dtype=np.int64)
        voicing = np.zeros(n_frames, dtype=np.float32)

    voicing = np.clip(voicing, 0.0, 1.0).astype(np.float32)
    voiced = (voicing >= 0.42) & (rms >= 0.006)

    f0_hz = np.where(voiced, sr / np.maximum(best_lag.astype(np.float32), 1.0), 0.0)
    log_f0_norm = np.zeros(n_frames, dtype=np.float32)
    if np.any(voiced):
        log_f0_norm[voiced] = np.clip(np.log2(f0_hz[voiced] / 220.0) / 1.5, -2.0, 2.0)

    # Frame-to-frame pitch delta (only across consecutive voiced frames)
    delta_log_f0 = np.zeros(n_frames, dtype=np.float32)
    if n_frames > 1:
        both_voiced = voiced[1:] & voiced[:-1]
        diff = log_f0_norm[1:] - log_f0_norm[:-1]
        delta_log_f0[1:] = np.where(both_voiced, np.clip(diff * 4.0, -2.0, 2.0), 0.0)

    # Normalized log-RMS vocal energy in [0, 1.5]
    log_rms = np.log1p(15.0 * rms)
    p95 = float(np.percentile(log_rms, 95)) if len(log_rms) else 1.0
    rms_norm = np.clip(log_rms / max(p95, 1e-4), 0.0, 1.5).astype(np.float32)

    return log_f0_norm, voicing, delta_log_f0, rms_norm


def extract_pitch_aware_features(
    samples: np.ndarray,
    sr: int = SAMPLE_RATE,
    *,
    hop_length: int = HOP_LENGTH,
    n_fft: int = N_FFT,
    n_mels: int = N_MELS,
) -> np.ndarray:
    """Extract ``(84, T)`` float32 features: 80-bin log-mel + 4 pitch/voicing/energy channels."""
    x = np.asarray(samples, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    n_frames = max(1, int(round(len(x) / hop_length)))

    frames = _frame_signal(x, n_fft, hop_length, n_frames)
    window = np.hanning(n_fft).astype(np.float32)
    spec = np.fft.rfft(frames * window[None, :], n=n_fft, axis=1)
    power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32)  # (T, n_freqs)

    mel_fb = get_mel_filterbank(sr=sr, n_fft=n_fft, n_mels=n_mels, fmin=FMIN, fmax=FMAX)
    mel = np.matmul(mel_fb, power.T)  # (n_mels, T)
    log_mel = np.log(np.maximum(mel, 1e-6)).astype(np.float32)

    # Per-clip CMVN on mel channels for loudness/channel invariance
    mean = log_mel.mean(axis=1, keepdims=True)
    std = np.maximum(log_mel.std(axis=1, keepdims=True), 1e-3)
    log_mel_norm = ((log_mel - mean) / std).astype(np.float32)

    log_f0, voicing, delta_f0, rms_norm = extract_f0_and_voicing(
        x, sr=sr, hop_length=hop_length, n_frames=n_frames
    )
    pitch_stack = np.stack([log_f0, voicing, delta_f0, rms_norm], axis=0).astype(np.float32)
    return np.concatenate([log_mel_norm, pitch_stack], axis=0)


@dataclass
class SofaModelConfig:
    input_dim: int = INPUT_DIM
    vocab_size: int = VOCAB_SIZE
    base_channels: int = 256
    mid_channels: int = 384
    bottleneck_channels: int = 512
    conformer_layers: int = 4
    conformer_heads: int = 8
    conformer_ffn_dim: int = 1024
    conformer_kernel_size: int = 15
    gru_hidden: int = 192
    dropout: float = 0.1
    sample_rate: int = SAMPLE_RATE
    hop_length: int = HOP_LENGTH
    n_fft: int = N_FFT
    n_mels: int = N_MELS
    edge_weight_decode: float = 0.35

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SofaModelConfig":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


if HAS_TORCH:

    class ResDilatedBlock1D(nn.Module):
        def __init__(self, channels: int, kernel_size: int = 5, dilation: int = 1, dropout: float = 0.1):
            super().__init__()
            pad = (kernel_size - 1) * dilation // 2
            self.net = nn.Sequential(
                nn.GroupNorm(8, channels),
                nn.SiLU(),
                nn.Conv1d(channels, channels, kernel_size, padding=pad, dilation=dilation),
                nn.GroupNorm(8, channels),
                nn.SiLU(),
                nn.Dropout(dropout),
                nn.Conv1d(channels, channels, 1),
            )

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return x + self.net(x)

    class ConformerBlock(nn.Module):
        """Macaron-style Conformer block operating on ``(B, T, D)``."""

        def __init__(
            self,
            d_model: int,
            n_heads: int = 8,
            ffn_dim: int = 1024,
            conv_kernel: int = 15,
            dropout: float = 0.1,
        ):
            super().__init__()
            self.ffn1 = nn.Sequential(
                nn.LayerNorm(d_model),
                nn.Linear(d_model, ffn_dim),
                nn.SiLU(),
                nn.Dropout(dropout),
                nn.Linear(ffn_dim, d_model),
                nn.Dropout(dropout),
            )
            self.attn_norm = nn.LayerNorm(d_model)
            self.attn = nn.MultiheadAttention(d_model, n_heads, dropout=dropout, batch_first=True)
            self.attn_drop = nn.Dropout(dropout)

            self.conv_norm = nn.LayerNorm(d_model)
            self.conv_pw1 = nn.Conv1d(d_model, 2 * d_model, kernel_size=1)
            self.conv_dw = nn.Conv1d(
                d_model,
                d_model,
                kernel_size=conv_kernel,
                padding=conv_kernel // 2,
                groups=d_model,
            )
            self.conv_gn = nn.GroupNorm(8, d_model)
            self.conv_pw2 = nn.Conv1d(d_model, d_model, kernel_size=1)
            self.conv_drop = nn.Dropout(dropout)

            self.ffn2 = nn.Sequential(
                nn.LayerNorm(d_model),
                nn.Linear(d_model, ffn_dim),
                nn.SiLU(),
                nn.Dropout(dropout),
                nn.Linear(ffn_dim, d_model),
                nn.Dropout(dropout),
            )
            self.final_norm = nn.LayerNorm(d_model)

        def forward(self, x: torch.Tensor, key_padding_mask: torch.Tensor | None = None) -> torch.Tensor:
            x = x + 0.5 * self.ffn1(x)
            h = self.attn_norm(x)
            attn_out, _ = self.attn(h, h, h, key_padding_mask=key_padding_mask, need_weights=False)
            x = x + self.attn_drop(attn_out)

            c = self.conv_norm(x).transpose(1, 2)  # (B, D, T)
            c = F.glu(self.conv_pw1(c), dim=1)
            c = self.conv_dw(c)
            c = F.silu(self.conv_gn(c))
            c = self.conv_drop(self.conv_pw2(c)).transpose(1, 2)
            x = x + c

            x = x + 0.5 * self.ffn2(x)
            return self.final_norm(x)

    class SofaPojModel(nn.Module):
        """Multi-scale 1D U-Net + Conformer + BiGRU model for 10 ms Taigi POJ alignment."""

        def __init__(self, config: SofaModelConfig | None = None):
            super().__init__()
            self.config = config or SofaModelConfig()
            c0 = self.config.base_channels
            c1 = self.config.mid_channels
            c2 = self.config.bottleneck_channels
            drop = self.config.dropout

            self.stem = nn.Sequential(
                nn.Conv1d(self.config.input_dim, c0, kernel_size=5, padding=2),
                nn.GroupNorm(8, c0),
                nn.SiLU(),
                ResDilatedBlock1D(c0, kernel_size=5, dilation=1, dropout=drop),
            )

            # Downsample x2 (20 ms)
            self.down1 = nn.Conv1d(c0, c1, kernel_size=4, stride=2, padding=1)
            self.enc1 = nn.Sequential(
                ResDilatedBlock1D(c1, kernel_size=5, dilation=1, dropout=drop),
                ResDilatedBlock1D(c1, kernel_size=5, dilation=2, dropout=drop),
            )

            # Downsample x4 (40 ms)
            self.down2 = nn.Conv1d(c1, c2, kernel_size=4, stride=2, padding=1)
            self.enc2 = nn.Sequential(
                ResDilatedBlock1D(c2, kernel_size=5, dilation=1, dropout=drop),
                ResDilatedBlock1D(c2, kernel_size=5, dilation=2, dropout=drop),
            )

            # Global melodic/phonetic context at 40 ms resolution
            self.conformers = nn.ModuleList([
                ConformerBlock(
                    d_model=c2,
                    n_heads=self.config.conformer_heads,
                    ffn_dim=self.config.conformer_ffn_dim,
                    conv_kernel=self.config.conformer_kernel_size,
                    dropout=drop,
                )
                for _ in range(self.config.conformer_layers)
            ])

            # Upsample x2 -> 20 ms
            self.up2 = nn.ConvTranspose1d(c2, c1, kernel_size=4, stride=2, padding=1)
            self.dec1 = nn.Sequential(
                nn.Conv1d(c1 * 2, c1, kernel_size=1),
                ResDilatedBlock1D(c1, kernel_size=5, dilation=1, dropout=drop),
            )

            # Upsample x2 -> 10 ms
            self.up1 = nn.ConvTranspose1d(c1, c0, kernel_size=4, stride=2, padding=1)
            self.dec0 = nn.Sequential(
                nn.Conv1d(c0 * 2, c0, kernel_size=1),
                ResDilatedBlock1D(c0, kernel_size=5, dilation=1, dropout=drop),
                ResDilatedBlock1D(c0, kernel_size=5, dilation=2, dropout=drop),
            )

            self.gru = nn.GRU(
                c0,
                self.config.gru_hidden,
                num_layers=1,
                batch_first=True,
                bidirectional=True,
            )
            self.head_proj = nn.Sequential(
                nn.Linear(self.config.gru_hidden * 2, c0),
                nn.SiLU(),
                nn.Dropout(drop),
            )
            self.ph_frame_head = nn.Linear(c0, self.config.vocab_size)
            self.ph_edge_head = nn.Linear(c0, 1)

        def forward(
            self,
            feats: torch.Tensor,
            lengths: torch.Tensor | None = None,
        ) -> tuple[torch.Tensor, torch.Tensor]:
            """Run forward pass.

            Args:
                feats: ``(B, 84, T)`` pitch-aware features at 10 ms resolution.
                lengths: Optional ``(B,)`` valid frame lengths.

            Returns:
                ``(ph_frame_logits [B, T, V], ph_edge_logits [B, T])``.
            """
            orig_t = feats.size(-1)
            pad_t = (4 - (orig_t % 4)) % 4
            if pad_t > 0:
                feats = F.pad(feats, (0, pad_t))

            s0 = self.stem(feats)  # (B, c0, T_pad)
            s1 = self.enc1(self.down1(s0))  # (B, c1, T_pad/2)
            s2 = self.enc2(self.down2(s1))  # (B, c2, T_pad/4)

            b_t = s2.size(-1)
            key_pad_mask = None
            if lengths is not None:
                down_lens = torch.clamp((lengths + 3) // 4, min=1, max=b_t)
                idx = torch.arange(b_t, device=feats.device).unsqueeze(0)
                key_pad_mask = idx >= down_lens.unsqueeze(1)

            h = s2.transpose(1, 2)  # (B, T_pad/4, c2)
            for layer in self.conformers:
                h = layer(h, key_padding_mask=key_pad_mask)
            h = h.transpose(1, 2)

            u1 = self.up2(h)
            if u1.size(-1) != s1.size(-1):
                u1 = u1[..., : s1.size(-1)]
            d1 = self.dec1(torch.cat([u1, s1], dim=1))

            u0 = self.up1(d1)
            if u0.size(-1) != s0.size(-1):
                u0 = u0[..., : s0.size(-1)]
            d0 = self.dec0(torch.cat([u0, s0], dim=1))

            if pad_t > 0:
                d0 = d0[..., :orig_t]

            seq = d0.transpose(1, 2)  # (B, orig_t, c0)
            seq, _ = self.gru(seq)
            seq = self.head_proj(seq)
            ph_frame_logits = self.ph_frame_head(seq)  # (B, orig_t, V)
            ph_edge_logits = self.ph_edge_head(seq).squeeze(-1)  # (B, orig_t)
            return ph_frame_logits, ph_edge_logits

        def count_parameters(self) -> int:
            return sum(p.numel() for p in self.parameters())


    def forward_sum_loss(
        ph_frame_logits: torch.Tensor,
        targets: torch.Tensor,
        feat_lengths: torch.Tensor,
        target_lengths: torch.Tensor,
        *,
        ph_edge_logits: torch.Tensor | None = None,
        edge_weight: float = 0.0,
    ) -> torch.Tensor:
        """Blank-free monotonic ForwardSum alignment loss.

        Forces every phoneme ``m in 0..M-1`` in ``[SP, p_1..p_{M-2}, SP]`` to occupy
        at least 1 contiguous frame, preventing sustained sung vowels from collapsing
        to 1-frame spikes.
        """
        # Batched log-domain monotonic ForwardSum on CPU (fast zero-launch recurrence
        # with exact autograd gradients back to the device tensor).
        orig_device = ph_frame_logits.device
        log_probs = F.log_softmax(ph_frame_logits.float(), dim=-1).to("cpu")  # (B, T, V)
        targets_cpu = targets.to("cpu", dtype=torch.long)  # (B, M)
        t_lens = feat_lengths.to("cpu", dtype=torch.long)
        m_lens = target_lengths.to("cpu", dtype=torch.long)

        valid_mask = (m_lens > 0) & (t_lens >= m_lens)
        if not bool(valid_mask.any()):
            return ph_frame_logits.sum() * 0.0

        log_probs = log_probs[valid_mask]
        targets_cpu = targets_cpu[valid_mask]
        t_lens = t_lens[valid_mask]
        m_lens = m_lens[valid_mask]

        bsz, max_t, _ = log_probs.shape
        max_m = targets_cpu.size(1)
        max_valid_t = int(t_lens.max().item())

        # Gather emission log-probs for target sequence: (B, T, M)
        safe_targets = targets_cpu.clamp(0, log_probs.size(-1) - 1)
        emit = torch.gather(
            log_probs[:, :max_valid_t, :],
            2,
            safe_targets.unsqueeze(1).expand(bsz, max_valid_t, max_m),
        )

        if ph_edge_logits is not None and edge_weight > 0.0:
            edge_cpu = ph_edge_logits.float().to("cpu")[valid_mask, :max_valid_t]
            log_move = F.logsigmoid(edge_cpu) * edge_weight  # (B, T)
            log_stay = F.logsigmoid(-edge_cpu) * edge_weight  # (B, T)
        else:
            log_move = None
            log_stay = None

        neg_inf = -1e9
        neg_col = torch.full((bsz, 1), neg_inf, dtype=torch.float32)
        alpha = torch.full((bsz, max_m), neg_inf, dtype=torch.float32)
        alpha[:, 0] = emit[:, 0, 0]

        batch_idx = torch.arange(bsz, dtype=torch.long)
        final_scores = torch.zeros(bsz, dtype=torch.float32)
        done_t0 = t_lens == 1
        if bool(done_t0.any()):
            final_scores = torch.where(done_t0, alpha[batch_idx, m_lens - 1], final_scores)

        for t in range(1, max_valid_t):
            if log_move is not None and log_stay is not None:
                stay = alpha + log_stay[:, t : t + 1]
                move = torch.cat([neg_col, alpha[:, :-1] + log_move[:, t : t + 1]], dim=1)
                next_alpha = emit[:, t, :] + torch.logaddexp(stay, move)
            else:
                move = torch.cat([neg_col, alpha[:, :-1]], dim=1)
                next_alpha = emit[:, t, :] + torch.logaddexp(alpha, move)
            active = (t < t_lens).unsqueeze(1)
            alpha = torch.where(active, next_alpha, alpha)
            just_done = t == (t_lens - 1)
            if bool(just_done.any()):
                final_scores = torch.where(just_done, alpha[batch_idx, m_lens - 1], final_scores)

        losses = -final_scores / t_lens.float().clamp_min(1.0)
        return losses.mean().to(orig_device)


    def boundary_bce_loss(
        ph_edge_logits: torch.Tensor,
        edge_targets: torch.Tensor,
        edge_mask: torch.Tensor,
        *,
        pos_weight: float = 8.0,
    ) -> torch.Tensor:
        """Weighted BCE loss on supervised onset/release boundary frames."""
        pw = torch.tensor(pos_weight, dtype=ph_edge_logits.dtype, device=ph_edge_logits.device)
        raw = F.binary_cross_entropy_with_logits(
            ph_edge_logits, edge_targets, pos_weight=pw, reduction="none"
        )
        masked = raw * edge_mask
        denom = edge_mask.sum().clamp_min(1.0)
        return masked.sum() / denom


    def tv_smoothness_loss(
        ph_frame_logits: torch.Tensor,
        feat_lengths: torch.Tensor,
        edge_targets: torch.Tensor | None = None,
    ) -> torch.Tensor:
        """1D Total-Variation smoothness loss on phoneme posteriors inside sustained spans."""
        if ph_frame_logits.size(1) < 2:
            return ph_frame_logits.sum() * 0.0
        probs = F.softmax(ph_frame_logits, dim=-1)
        diff = torch.abs(probs[:, 1:, :] - probs[:, :-1, :]).sum(dim=-1)  # (B, T-1)
        t_idx = torch.arange(diff.size(1), device=ph_frame_logits.device).unsqueeze(0)
        valid = (t_idx < (feat_lengths.unsqueeze(1) - 1)).float()
        if edge_targets is not None:
            # Do not penalize transitions right on supervised boundaries
            valid = valid * (1.0 - edge_targets[:, 1:].clamp(0.0, 1.0))
        return (diff * valid).sum() / valid.sum().clamp_min(1.0)


    def save_sofa_checkpoint(
        path: str | Path,
        model: SofaPojModel,
        extra: dict[str, Any] | None = None,
    ) -> Path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "format": "koasu-sofa-poj-v1",
            "config": model.config.to_dict(),
            "vocab": list(PHONEME_VOCAB),
            "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        }
        if extra:
            payload["meta"] = extra
        torch.save(payload, str(out_path))
        return out_path


    def load_sofa_checkpoint(
        path: str | Path,
        *,
        device: str | None = None,
    ) -> tuple[SofaPojModel, SofaModelConfig, dict[str, Any]]:
        ckpt = torch.load(str(path), map_location="cpu", weights_only=False)
        cfg = SofaModelConfig.from_dict(ckpt["config"])
        model = SofaPojModel(cfg)
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        if device is None:
            device = "mps" if torch.backends.mps.is_available() else "cpu"
        try:
            model.to(device)
        except RuntimeError:
            model.to("cpu")
        return model, cfg, ckpt.get("meta", {})


# Mapping from each Taigi POJ phoneme in PHONEME_VOCAB to primary MMS-nan base characters
# for optional 10 ms frame-posterior fusion inside the Joint Occupancy + Edge Viterbi decoder.
_PHONE_TO_MMS_CHARS: dict[str, str] = {
    "p": "p", "ph": "p", "b": "b", "m": "m",
    "t": "t", "th": "t", "l": "l", "n": "n",
    "k": "k", "kh": "k", "g": "g", "ng": "n",
    "ch": "c", "chh": "c", "s": "s", "j": "j",
    "h": "h", "q": "",
    "a": "a", "e": "e", "i": "i", "o": "o", "oo": "o", "u": "u",
    "aN": "a", "eN": "e", "iN": "i", "ooN": "o", "uN": "u",
    "ai": "ai", "au": "au", "oa": "oa", "oe": "oe", "ui": "ui",
    "m_syl": "m", "ng_syl": "ng",
    "m_c": "m", "n_c": "n", "ng_c": "ng", "p_c": "p", "t_c": "t", "k_c": "k", "h_c": "h",
    "AP": "", "SP": "",
}


def decode_joint_viterbi(
    ph_frame_log_probs: np.ndarray,
    ph_edge_probs: np.ndarray,
    phone_ids: Sequence[int],
    *,
    hop_sec: float = HOP_SEC,
    edge_weight: float = 0.55,
    allow_optional_sp: bool = True,
    optional_sp_before: set[int] | None = None,
    sp_enter_penalty: float = 0.45,
) -> list[tuple[float, float, float]] | None:
    """Exact Joint Occupancy + Edge monotonic Viterbi decoder.

    Every phoneme ``m in 0..M-1`` occupies ``>= 1`` contiguous frames on the
    10 ms grid, balancing frame occupancy log-probabilities with edge transition
    probabilities. When ``allow_optional_sp`` is True, optional 0-or-more-frame
    ``SP`` silence states are permitted at syllable boundaries (``optional_sp_before``,
    or between non-silence phonemes when omitted) so multi-line singing stanzas
    cleanly absorb breath pauses and inter-line gaps without splitting syllables.

    Returns:
        List of ``(start_rel, end_rel, conf)`` tuples of length ``len(phone_ids)``,
        or ``None`` if ``T < len(phone_ids)`` or ``len(phone_ids) == 0``.
    """
    t_len, vocab = ph_frame_log_probs.shape
    m_orig = len(phone_ids)
    if m_orig == 0 or t_len < m_orig:
        return None

    orig_ids = [int(pid) for pid in phone_ids]
    if any(pid < 0 or pid >= vocab for pid in orig_ids):
        return None

    sp_id = PHONE_TO_ID["SP"]
    ap_id = PHONE_TO_ID["AP"]

    # Build expanded state graph with optional SP at syllable boundaries
    states: list[int] = []
    is_opt: list[bool] = []
    orig_to_state: list[int] = []

    for idx, pid in enumerate(orig_ids):
        allow_here = (
            allow_optional_sp
            and idx > 0
            and pid not in (sp_id, ap_id)
            and orig_ids[idx - 1] not in (sp_id, ap_id)
            and (optional_sp_before is None or idx in optional_sp_before)
        )
        if allow_here:
            states.append(sp_id)
            is_opt.append(True)
        orig_to_state.append(len(states))
        states.append(pid)
        is_opt.append(False)

    m_len = len(states)
    state_arr = np.asarray(states, dtype=np.int64)
    emit = ph_frame_log_probs[:, state_arr].astype(np.float64)  # (T, M_exp)
    p_edge = np.clip(np.asarray(ph_edge_probs, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    log_move = edge_weight * np.log(p_edge)
    log_stay = edge_weight * np.log(1.0 - p_edge)

    neg_inf = -1e18
    dp = np.full((t_len, m_len), neg_inf, dtype=np.float64)
    back = np.zeros((t_len, m_len), dtype=np.int8)  # 0=stay, 1=prev(m-1), 2=skip opt(m-2)
    dp[0, 0] = emit[0, 0]

    opt_arr = np.asarray(is_opt, dtype=bool)
    opt_prev = np.array([is_opt[m - 1] if m >= 2 else False for m in range(m_len)], dtype=bool)
    has_opt = bool(np.any(opt_prev))
    enter_pen = np.where(opt_arr, -float(sp_enter_penalty), 0.0)

    for t in range(1, t_len):
        prev = dp[t - 1]
        stay = prev + log_stay[t]
        move1 = np.full(m_len, neg_inf, dtype=np.float64)
        move1[1:] = prev[:-1] + log_move[t] + enter_pen[1:]

        best = stay
        b = np.zeros(m_len, dtype=np.int8)
        m1_better = move1 > best
        best = np.where(m1_better, move1, best)
        b = np.where(m1_better, 1, b)

        if has_opt:
            move2 = np.full(m_len, neg_inf, dtype=np.float64)
            move2[2:] = np.where(opt_prev[2:], prev[:-2] + log_move[t], neg_inf)
            m2_better = move2 > best
            best = np.where(m2_better, move2, best)
            b = np.where(m2_better, 2, b)

        dp[t] = emit[t] + best
        back[t] = b

    if not math.isfinite(dp[t_len - 1, m_len - 1]) or dp[t_len - 1, m_len - 1] <= neg_inf * 0.5:
        return None

    # Backtrack state sequence
    path = np.empty(t_len, dtype=np.int64)
    m = m_len - 1
    for t in range(t_len - 1, -1, -1):
        path[t] = m
        if t > 0:
            step = back[t, m]
            if step == 1:
                m -= 1
            elif step == 2:
                m -= 2

    # Calibrated confidence: ratio of aligned phoneme posterior to frame top-1 posterior
    # (invariant to vocab size and label smoothing, maps cleanly to [0, 1]).
    frame_max_lp = np.max(ph_frame_log_probs, axis=-1).astype(np.float64)
    spans: list[tuple[float, float, float]] = []
    for s_idx in orig_to_state:
        frames = np.flatnonzero(path == s_idx)
        if len(frames) == 0:
            return None
        f0 = int(frames[0])
        f1 = int(frames[-1]) + 1
        rel_probs = np.exp(np.clip(emit[f0:f1, s_idx] - frame_max_lp[f0:f1], -30.0, 0.0))
        conf = float(np.mean(rel_probs))
        spans.append((f0 * hop_sec, f1 * hop_sec, max(0.0, min(1.0, conf))))
    return spans


class SofaInferenceRunner:
    """Callable inference backend implementing ``SofaAligner``'s runner contract."""

    def __init__(
        self,
        ckpt_path: str | Path,
        *,
        device: str | None = None,
        edge_weight: float | None = None,
        use_mms_fusion: bool = True,
        sofa_weight: float = 0.30,
        mms_aligner: Any = None,
    ):
        if not HAS_TORCH:
            raise ImportError("PyTorch is required for SOFA inference")
        self.ckpt_path = Path(ckpt_path)
        self.model, self.config, self.meta = load_sofa_checkpoint(self.ckpt_path, device=device)
        self.device = next(self.model.parameters()).device
        self.edge_weight = (
            float(edge_weight) if edge_weight is not None else 0.55
        )
        self.sofa_weight = float(sofa_weight)
        self.use_mms_fusion = bool(use_mms_fusion)
        self._mms_aligner = mms_aligner
        self._mms_load_attempted = mms_aligner is not None

    def _get_mms_aligner(self):
        if not self.use_mms_fusion:
            return None
        if self._mms_load_attempted:
            return self._mms_aligner
        self._mms_load_attempted = True
        try:
            from mms_nan_alignment import MmsNanAligner

            self._mms_aligner = MmsNanAligner(None, local_files_only=True)
        except Exception:
            self._mms_aligner = None
        return self._mms_aligner

    def _mms_phone_log_probs(self, clip: np.ndarray, sample_rate: int, target_t: int) -> np.ndarray | None:
        mms = self._get_mms_aligner()
        if mms is None:
            return None
        inputs = mms.processor(clip, sampling_rate=sample_rate, return_tensors="pt")
        with torch.inference_mode():
            try:
                logits = mms.model(**inputs.to(mms.device)).logits.cpu()
            except (NotImplementedError, RuntimeError):
                if mms.device == "cpu":
                    return None
                mms.device = "cpu"
                mms.model.to("cpu")
                logits = mms.model(**inputs.to("cpu")).logits
            probs = logits.softmax(-1)
            idx = mms.folded_labels.expand_as(probs)
            folded = torch.zeros_like(probs).scatter_add_(-1, idx, probs)[0]  # (T_20, V_mms)
            folded_10 = (
                F.interpolate(folded.T.unsqueeze(0), size=target_t, mode="linear", align_corners=False)[0]
                .T.numpy()
            )
        blank_p = folded_10[:, mms.blank]
        sep_p = folded_10[:, mms.vocab.get("|", mms.blank)]
        out = np.full((target_t, VOCAB_SIZE), 1e-6, dtype=np.float32)
        for pid, phone in enumerate(PHONEME_VOCAB):
            if phone in ("SP", "AP"):
                out[:, pid] = np.clip(blank_p + sep_p, 1e-6, 1.0)
            elif phone == "q":
                out[:, pid] = np.clip(blank_p * 0.5 + 0.05, 1e-6, 1.0)
            else:
                chars = _PHONE_TO_MMS_CHARS.get(phone, "")
                ids = [mms.vocab[c] for c in chars if c in mms.vocab]
                if ids:
                    p_ch = np.mean(folded_10[:, ids], axis=1)
                    out[:, pid] = np.clip(p_ch + 0.02 * blank_p, 1e-6, 1.0)
        out /= np.maximum(out.sum(axis=1, keepdims=True), 1e-8)
        return np.log(np.clip(out, 1e-7, 1.0)).astype(np.float32)

    def predict_posteriors(self, clip: np.ndarray, sample_rate: int) -> tuple[np.ndarray, np.ndarray]:
        """Return ``(ph_frame_log_probs [T, V], ph_edge_probs [T])`` for a 16 kHz mono clip."""
        if sample_rate != self.config.sample_rate:
            raise ValueError(f"SOFA expects {self.config.sample_rate} Hz audio, got {sample_rate}")
        feats = extract_pitch_aware_features(
            clip,
            sr=sample_rate,
            hop_length=self.config.hop_length,
            n_fft=self.config.n_fft,
            n_mels=self.config.n_mels,
        )
        x = torch.from_numpy(feats).unsqueeze(0)  # (1, 84, T)
        with torch.inference_mode():
            try:
                ph_logits, edge_logits = self.model(x.to(self.device))
            except (NotImplementedError, RuntimeError):
                if self.device.type == "cpu":
                    raise
                self.model.to("cpu")
                self.device = torch.device("cpu")
                ph_logits, edge_logits = self.model(x)
            log_probs = F.log_softmax(ph_logits[0].float().cpu(), dim=-1).numpy()
            edge_probs = torch.sigmoid(edge_logits[0].float().cpu()).numpy()

        if self.use_mms_fusion and self.sofa_weight < 1.0:
            mms_lp = self._mms_phone_log_probs(clip, sample_rate, log_probs.shape[0])
            if mms_lp is not None:
                w = self.sofa_weight
                log_probs = (w * log_probs + (1.0 - w) * mms_lp).astype(np.float32)
        return log_probs, edge_probs

    def __call__(
        self,
        clip: np.ndarray,
        sample_rate: int,
        phones: Sequence[str],
        ckpt_path: Path | None = None,
        *,
        optional_sp_before: set[int] | None = None,
    ) -> list[tuple[float, float, float]] | None:
        phone_ids = [PHONE_TO_ID.get(p, PHONE_TO_ID["SP"]) for p in phones]
        log_probs, edge_probs = self.predict_posteriors(clip, sample_rate)
        hop_sec = self.config.hop_length / float(sample_rate)
        spans = decode_joint_viterbi(
            log_probs,
            edge_probs,
            phone_ids,
            hop_sec=hop_sec,
            edge_weight=self.edge_weight,
            allow_optional_sp=True,
            optional_sp_before=optional_sp_before,
        )
        if spans is None:
            return None
        # Clamp end_rel to exact clip duration
        clip_dur = len(clip) / float(sample_rate)
        return [
            (min(s, clip_dur), min(max(e, s + 0.005), clip_dur), c)
            for s, e, c in spans
        ]
