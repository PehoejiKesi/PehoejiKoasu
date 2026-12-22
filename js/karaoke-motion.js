/* ============================================================
   Pehoeji Koasu — Karaoke Playback Clock & Jumping Dot Motion
   Pure, DOM-free timing interpolation and ballistic arc math.
   Loaded as a classic script in index.html (window.PehoejiKaraokeMotion)
   and importable in Node.js unit tests via module.exports.
   ============================================================ */
(function initKaraokeMotion(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PehoejiKaraokeMotion = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, () => {
  const DEFAULT_CLOCK_OPTIONS = {
    maxExtrapolationSec: 0.45,
    snapThresholdSec: 0.5,
    slewTauSec: 0.12,
    minSlewFactor: 0.35,
    maxSlewFactor: 1.65,
    pendingSeekTimeoutMs: 1200,
    pendingSeekToleranceSec: 0.35,
  };

  const DEFAULT_DOT_OPTIONS = {
    directHopMaxSec: 0.75,
    minLongHopSec: 0.28,
    maxLongHopSec: 0.45,
    longHopRatio: 0.42,
    maxLocalBounceSec: 0.45,
    minLocalBounceSec: 0.04,
    stubLocalBounceSec: 0.24,
    arcScaleRefSec: 0.26,
    minArcScale: 0.38,
    restDimGapSec: 0.65,
    restDimDelaySec: 0.15,
  };

  function clamp(val, lo, hi) {
    return val < lo ? lo : (val > hi ? hi : val);
  }

  /**
   * Drift-corrected high-resolution playback clock layered over YouTube's
   * coarse (~200-250 ms) cross-origin getCurrentTime() updates.
   */
  function createPlaybackClock(userOptions = {}) {
    const opts = { ...DEFAULT_CLOCK_OPTIONS, ...userOptions };
    let initialized = false;
    let anchorMediaSec = 0;
    let anchorPerfMs = 0;
    let lastRawSec = 0;
    let lastSamplePerfMs = 0;
    let displaySec = 0;
    let currentRate = 1;
    let pendingSeek = null; // { targetSec, issuedPerfMs, expiresPerfMs, prevRawSec }

    function normalizeRate(rate) {
      return Number.isFinite(rate) && rate > 0 ? rate : currentRate;
    }

    function reset() {
      initialized = false;
      anchorMediaSec = 0;
      anchorPerfMs = 0;
      lastRawSec = 0;
      lastSamplePerfMs = 0;
      displaySec = 0;
      currentRate = 1;
      pendingSeek = null;
    }

    function notifySeek(targetSec, perfMs) {
      if (!Number.isFinite(targetSec)) return;
      const nowMs = Number.isFinite(perfMs) ? perfMs : 0;
      pendingSeek = {
        targetSec,
        issuedPerfMs: nowMs,
        expiresPerfMs: nowMs + opts.pendingSeekTimeoutMs,
        prevRawSec: initialized ? lastRawSec : null,
      };
      initialized = true;
      anchorMediaSec = targetSec;
      anchorPerfMs = nowMs;
      lastSamplePerfMs = nowMs;
      displaySec = targetSec;
    }

    function setRate(newRate, perfMs) {
      const valid = normalizeRate(newRate);
      if (valid === currentRate) return;
      if (initialized && Number.isFinite(perfMs)) {
        anchorMediaSec = displaySec;
        anchorPerfMs = perfMs;
        lastSamplePerfMs = perfMs;
      }
      currentRate = valid;
    }

    function isSeekPending(perfMs) {
      if (!pendingSeek) return false;
      if (Number.isFinite(perfMs) && perfMs >= pendingSeek.expiresPerfMs) {
        pendingSeek = null;
        return false;
      }
      return true;
    }

    function getDisplaySec() {
      return initialized ? displaySec : null;
    }

    function sample({ rawSec, playing, rate, perfMs }) {
      const nowMs = Number.isFinite(perfMs) ? perfMs : 0;
      const validRaw = Number.isFinite(rawSec);
      const nextRate = normalizeRate(rate);

      if (!initialized) {
        if (!validRaw) return 0;
        initialized = true;
        currentRate = nextRate;
        anchorMediaSec = rawSec;
        anchorPerfMs = nowMs;
        lastRawSec = rawSec;
        lastSamplePerfMs = nowMs;
        displaySec = rawSec;
        return displaySec;
      }

      if (nextRate !== currentRate) {
        anchorMediaSec = displaySec;
        anchorPerfMs = nowMs;
        currentRate = nextRate;
      }

      // Resolve any pending async seek (prevents post-seek snap-back and loop spam).
      if (pendingSeek) {
        let settled = false;
        if (validRaw) {
          const distToTarget = Math.abs(rawSec - pendingSeek.targetSec);
          const movedFromPrev = pendingSeek.prevRawSec === null
            || Math.abs(rawSec - pendingSeek.prevRawSec) > 1e-4;
          const movedCloser = pendingSeek.prevRawSec === null
            || distToTarget < Math.abs(pendingSeek.prevRawSec - pendingSeek.targetSec) - 0.05;
          if (distToTarget <= opts.pendingSeekToleranceSec || (movedFromPrev && movedCloser)) {
            settled = true;
          }
        }
        if (settled || nowMs >= pendingSeek.expiresPerfMs) {
          pendingSeek = null;
          if (validRaw) {
            lastRawSec = rawSec;
            anchorMediaSec = rawSec;
            anchorPerfMs = nowMs;
            if (!playing || Math.abs(rawSec - displaySec) > opts.snapThresholdSec) {
              displaySec = rawSec;
            }
          }
        } else {
          // Ignore stale pre-seek getCurrentTime() while YouTube finishes seeking.
          const dtSec = Math.max(0, (nowMs - lastSamplePerfMs) / 1000);
          lastSamplePerfMs = nowMs;
          if (playing) {
            const cap = anchorMediaSec + opts.maxExtrapolationSec;
            displaySec = Math.min(cap, displaySec + dtSec * currentRate);
          }
          return displaySec;
        }
      }

      if (!playing) {
        if (validRaw) {
          lastRawSec = rawSec;
          anchorMediaSec = rawSec;
          anchorPerfMs = nowMs;
          displaySec = rawSec;
        }
        lastSamplePerfMs = nowMs;
        return displaySec;
      }

      const dtSec = Math.max(0, Math.min(0.25, (nowMs - lastSamplePerfMs) / 1000));
      lastSamplePerfMs = nowMs;

      // Re-anchor target trajectory whenever YouTube emits a fresh raw timestamp.
      if (validRaw && Math.abs(rawSec - lastRawSec) > 1e-6) {
        lastRawSec = rawSec;
        anchorMediaSec = rawSec;
        anchorPerfMs = nowMs;
      }

      const elapsedFromAnchorSec = Math.max(0, (nowMs - anchorPerfMs) / 1000) * currentRate;
      const rawTargetSec = anchorMediaSec + elapsedFromAnchorSec;
      const stallCapSec = lastRawSec + opts.maxExtrapolationSec;
      const targetClamped = rawTargetSec > stallCapSec;
      const targetSec = targetClamped ? stallCapSec : rawTargetSec;

      if (Math.abs(targetSec - displaySec) > opts.snapThresholdSec) {
        displaySec = targetSec;
        return displaySec;
      }

      if (dtSec > 0) {
        const baseStep = dtSec * currentRate;
        const predictedNext = displaySec + baseStep;
        const err = targetSec - predictedNext;
        const alpha = 1 - Math.exp(-dtSec / opts.slewTauSec);
        const minStep = targetClamped ? 0 : baseStep * opts.minSlewFactor;
        const maxStep = baseStep * opts.maxSlewFactor;
        const step = clamp(baseStep + err * alpha, minStep, maxStep);
        const nextSec = displaySec + step;
        // Never overshoot the stall ceiling when rawSec has stopped advancing.
        displaySec = targetClamped ? Math.min(targetSec, Math.max(displaySec, nextSec)) : nextSec;
      }

      return displaySec;
    }

    return {
      sample,
      notifySeek,
      setRate,
      isSeekPending,
      getDisplaySec,
      reset,
    };
  }

  /**
   * Compute continuous jumping-dot coordinates (x, y) and resting state for
   * the active syllable at clockSec using pre-measured syllable layout items.
   *
   * Each layout item has: { centerX, restY, arcHeight, rowIndex }.
   */
  function computeKaraokeDotPosition({
    syllables,
    layoutItems,
    index,
    clockSec,
    isPlaying,
    reducedMotion,
    options = {},
  }) {
    const cur = layoutItems?.[index];
    const unit = syllables?.[index];
    if (!cur || !unit) return null;

    if (!isPlaying || reducedMotion) {
      return { x: cur.centerX, y: cur.restY, resting: !isPlaying };
    }

    const opts = { ...DEFAULT_DOT_OPTIONS, ...options };

    // Resolve explicit internal vocal rests within long syllables.
    let segStart = unit.start;
    let segEnd = unit.end;
    let inRest = false;
    let hasUpcomingRest = false;
    const rests = unit.rests;
    if (Array.isArray(rests) && rests.length) {
      for (let i = 0; i < rests.length; i++) {
        const rest = rests[i];
        if (clockSec < rest.start) {
          segEnd = rest.start;
          hasUpcomingRest = true;
          break;
        }
        if (clockSec < rest.end) {
          inRest = true;
          break;
        }
        segStart = rest.end;
      }
    }

    if (inRest) {
      return { x: cur.centerX, y: cur.restY, resting: true };
    }

    const nextUnit = syllables[index + 1];
    const next = layoutItems[index + 1];
    const sameRow = Boolean(nextUnit && next && next.rowIndex === cur.rowIndex);

    const arcScaleFor = (spanSec) => clamp(
      Math.sqrt(Math.max(0, spanSec) / opts.arcScaleRefSec),
      opts.minArcScale,
      1
    );

    // Same-row transition to the next syllable (without an intervening rest):
    // guarantees continuous horizontal + parabolic arrival at nextUnit.start,
    // even when nextUnit.start > unit.end (consonant gaps, pauses, or short stubs).
    if (sameRow && !hasUpcomingRest) {
      const travelStart = segStart;
      const travelEnd = nextUnit.start;
      const totalSpan = travelEnd - travelStart;

      if (totalSpan <= 1e-4) {
        return { x: cur.centerX, y: cur.restY, resting: false };
      }

      if (totalSpan <= opts.directHopMaxSec) {
        const u = clamp((clockSec - travelStart) / totalSpan, 0, 1);
        const x = cur.centerX + (next.centerX - cur.centerX) * u;
        const baseY = cur.restY + (next.restY - cur.restY) * u;
        const lift = 4 * u * (1 - u) * cur.arcHeight * arcScaleFor(totalSpan);
        return { x, y: baseY - lift, resting: false };
      }

      // Long sustained note or mid-line pause: hold calmly on the current
      // syllable, then launch a smooth pre-landing hop arriving on beat.
      const hopDur = clamp(totalSpan * opts.longHopRatio, opts.minLongHopSec, opts.maxLongHopSec);
      const hopStart = Math.max(travelStart, travelEnd - hopDur);
      if (clockSec < hopStart) {
        const gapAfterEnd = Math.max(0, travelEnd - segEnd);
        const isSilentPause = gapAfterEnd > opts.restDimGapSec && clockSec >= segEnd + opts.restDimDelaySec;
        return { x: cur.centerX, y: cur.restY, resting: isSilentPause };
      }

      const actualHopDur = travelEnd - hopStart;
      const u = actualHopDur > 1e-4 ? clamp((clockSec - hopStart) / actualHopDur, 0, 1) : 1;
      const x = cur.centerX + (next.centerX - cur.centerX) * u;
      const baseY = cur.restY + (next.restY - cur.restY) * u;
      const lift = 4 * u * (1 - u) * cur.arcHeight * arcScaleFor(actualHopDur);
      return { x, y: baseY - lift, resting: false };
    }

    // Row-wrap last syllable, line-final syllable, or segment before an internal rest:
    // perform a clean bounded local arc over the current syllable and settle cleanly.
    const rawSpan = Math.max(0, segEnd - segStart);
    let bounceDur;
    if (rawSpan >= opts.minLocalBounceSec) {
      bounceDur = Math.min(opts.maxLocalBounceSec, rawSpan);
    } else if (!hasUpcomingRest) {
      const avail = nextUnit ? Math.max(0, nextUnit.start - segStart) : opts.stubLocalBounceSec;
      bounceDur = Math.min(opts.stubLocalBounceSec, avail);
    } else {
      bounceDur = rawSpan;
    }

    if (bounceDur > 1e-4 && clockSec >= segStart && clockSec < segStart + bounceDur) {
      const u = clamp((clockSec - segStart) / bounceDur, 0, 1);
      const lift = 4 * u * (1 - u) * cur.arcHeight * 0.7 * arcScaleFor(bounceDur);
      return { x: cur.centerX, y: cur.restY - lift, resting: false };
    }

    return { x: cur.centerX, y: cur.restY, resting: false };
  }

  return {
    DEFAULT_CLOCK_OPTIONS,
    DEFAULT_DOT_OPTIONS,
    createPlaybackClock,
    computeKaraokeDotPosition,
  };
});
