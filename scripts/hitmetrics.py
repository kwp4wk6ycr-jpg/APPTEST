#!/usr/bin/env python3
"""
hitmetrics.py — Quantitative hit-song scoring for MIDI files.

Computes per-song metrics across melody, rhythm, harmony, and structure,
then scores each against target ranges derived from:
  - Earworm/INMI research (Jakubowski et al. 2017): common arch contour,
    stepwise motion + note repetition, one anomalous interval feature.
  - Groove research (Witek et al. 2014 + replications): inverted-U —
    medium syncopation maximizes pleasure/urge to move.
  - Harmonic surprise research (Miles et al. 2017/2021): hits = higher
    average chord surprise + surprise DROP from verse to chorus.
  - Chart structure analytics (Hit Songs Deconstructed 2024-25, streaming
    skip data): hook by 0:15, chorus by ~0:45, >=3 hook occurrences,
    total length ~2:30-3:15.

Usage:
    python hitmetrics.py song.mid [--melody-track N] [--json out.json]

The melody track is auto-detected (highest mean pitch among sufficiently
dense non-drum tracks) unless specified.
"""

import argparse
import json
import math
import os
import re
import sys
import warnings
from collections import Counter, defaultdict

import numpy as np
import pretty_midi

# ---------------------------------------------------------------------------
# Target ranges. SINGLE SOURCE OF TRUTH: scripts/targets.py, generated from
# the QC-validated corpus by scripts/derive_targets.py (CI asserts
# regenerating it is a no-op). targets.py imports nothing, so this import
# cannot cycle.
#
# This module used to carry its OWN hardcoded TARGETS preset here, which is
# what made the bare `python hitmetrics.py song.mid` CLI score against a
# stale dict rather than any real targets file -- its numbers silently
# disagreed with every documented figure unless you passed --targets. That
# footgun is now retired: there is one dict, and this is it.
# ---------------------------------------------------------------------------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from targets import (  # noqa: E402,F401
    TARGETS, SECTION_TARGETS, TARGET_META, DISPERSION,
    METRIC_ROLE, CONSTRAINTS, REPORTED, ASPIRATIONAL, CORPUS_MOMENTS, WEIGHTS,
)


# WEIGHTS is imported above, from the generated targets.py. It used to be 28
# hand-assigned floats right here, each with a comment recording which
# rescale-don't-just-append episode produced values like 0.0525096. It is now
# derived from each metric's own precision ratio -- see the WEIGHTS block in
# derive_targets.py for the rule, and for why 1/prec rather than the
# inverse-variance the roadmap proposed (these 28 metrics do not share a unit,
# so raw sigmas are not comparable).
#
# Only SCORED metrics appear in it. That absence is the enforcement mechanism
# for METRIC_ROLE: a constraint or reported-only metric has no weight, so it
# cannot enter the composite even if some caller iterates TARGETS naively.
# tests/test_targets_generated.py asserts role == "scored" iff key in WEIGHTS.

# Corpus chord prior (major-key, roman-numeral triads). Hand-guessed
# fallback, approximating Hooktheory-style frequency rankings: I and V
# dominate, vi/IV next, steep drop-off after, chromatic chords rare. This
# is what CHORD_PRIOR held prior to 2026-07; kept as HAND_GUESSED_CHORD_PRIOR
# below only as the last-resort fallback when no real prior is available.
HAND_GUESSED_CHORD_PRIOR = {
    "I": .240, "V": .200, "vi": .150, "IV": .150, "ii": .070, "iii": .035,
    "bVII": .030, "iv": .020, "bVI": .018, "bIII": .015, "II": .012,
    "III": .010, "v": .010, "i": .010, "VII": .005, "other": .035,
}

# Default CHORD_PRIOR is now the empirical prior built by build_chord_prior.py
# from 38,686 2015+ pop/pop-rock songs (Chordonomicon dataset) --
# data/chord_prior_2020s.json -- instead of the hand-guessed dict above.
# Rationale: this project's whole discipline is measured corpus data over
# literature/hand-guessed defaults wherever real data exists (see DECISIONS.md
# section 2, the QC-gate de-bias); a hand-guessed chord prior
# was the one place still defaulting to a guess despite a validated empirical
# alternative sitting unused on disk. Falls back to the hand-guessed dict only if
# the file is missing (e.g. a fresh clone before running build_chord_prior.py) --
# and it does so LOUDLY (B-7). A silent fallback was the dangerous part: a
# checkout that lost the committed JSON would score every song against hand
# guesses while every report still read "corpus-backed", the exact drift this
# project exists to prevent. The warning names the missing path and the one
# command that regenerates it.
def _load_default_chord_prior(path=None):
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "data", "chord_prior_2020s.json")
    try:
        with open(path) as fh:
            data = json.load(fh)
        return data["unigram"] if isinstance(data, dict) and "unigram" in data else data
    except (OSError, json.JSONDecodeError, KeyError) as e:
        warnings.warn(
            f"chord prior {os.path.normpath(path)} could not be loaded "
            f"({type(e).__name__}: {e}); FALLING BACK TO HAND_GUESSED_CHORD_PRIOR. "
            f"Every chord_surprise number is now scored against hand guesses, not "
            f"the corpus, while reports may still read as corpus-backed. "
            f"Regenerate with: python scripts/build_chord_prior.py",
            RuntimeWarning, stacklevel=2)
        return dict(HAND_GUESSED_CHORD_PRIOR)


CHORD_PRIOR = _load_default_chord_prior()
DIATONIC_MAJOR = {"I", "ii", "iii", "IV", "V", "vi"}
# Natural/harmonic-minor diatonic set, in the same major-scale-relative roman
# numeral vocabulary chord_metrics() emits (rn_map_maj + the qbase-driven
# case fixups). "V"/"v" are both accepted because pop harmonic minor freely
# uses the major dominant (raised leading tone) alongside the natural-minor
# minor dominant. Chosen mode-aware so a song's own tonic-triad, subdominant,
# and modal-mixture-free borrowed chords aren't counted as "chromatic" just
# for being in a minor key -- see reports/chromatic_chord_share_audit.md.
DIATONIC_MINOR = {"i", "ii", "bIII", "iv", "v", "V", "bVI", "bVII"}

MAJOR_PROFILE = np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
MINOR_PROFILE = np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])

# (root, quality) -> pitch-class set. Includes 7th-chord qualities, not just
# plain triads -- the corpus ground truth (data/validated_midis/*.chords.json)
# is ~32% 7th-or-richer (e.g. "yes, and?" is entirely i7/iv7/v7), and
# hookpad_to_midi.py genuinely renders those extension tones into the MIDI
# (see build_chord_pitch_classes()). A triad-only template previously scored
# every 7th tone as "chromatic leakage" (the -0.3 mismatch penalty below),
# which both mislabeled quality in ambiguous cases and inflated
# chromatic_chord_share for songs that were just using ordinary 7th chords,
# not borrowed/chromatic harmony. QUALITY_BASE maps each extended quality to
# the maj/min-ness used by chord_metrics()'s existing roman-numeral
# quality-swap rules (e.g. iv vs IV) -- a dom7 has a major third so it swaps
# like "maj", a min7 like "min".
TRIAD_TEMPLATES = {}  # (root, quality) -> pitch-class set
QUALITY_BASE = {"maj": "maj", "min": "min", "maj7": "maj", "min7": "min", "dom7": "maj"}
for r in range(12):
    TRIAD_TEMPLATES[(r, "maj")] = {r, (r+4) % 12, (r+7) % 12}
    TRIAD_TEMPLATES[(r, "min")] = {r, (r+3) % 12, (r+7) % 12}
    TRIAD_TEMPLATES[(r, "maj7")] = {r, (r+4) % 12, (r+7) % 12, (r+11) % 12}
    TRIAD_TEMPLATES[(r, "min7")] = {r, (r+3) % 12, (r+7) % 12, (r+10) % 12}
    TRIAD_TEMPLATES[(r, "dom7")] = {r, (r+4) % 12, (r+7) % 12, (r+10) % 12}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def detect_key(pm):
    """Krumhansl-Schmuckler key finding over full note content. Returns (tonic_pc, mode)."""
    pcd = np.zeros(12)
    for inst in pm.instruments:
        if inst.is_drum:
            continue
        for n in inst.notes:
            pcd[n.pitch % 12] += n.end - n.start
    if pcd.sum() == 0:
        return 0, "major"
    best, best_score = (0, "major"), -2
    for tonic in range(12):
        for mode, prof in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
            rolled = np.roll(prof, tonic)
            score = np.corrcoef(pcd, rolled)[0, 1]
            if score > best_score:
                best_score, best = score, (tonic, mode)
    return best


def pick_melody_track(pm, override=None):
    if override is not None:
        return pm.instruments[override]
    # explicit track naming (e.g. hookpad_to_midi.py's "melody" instrument) is
    # ground truth when present -- trust it before falling back to a guess.
    named = [i for i in pm.instruments if i.name == "melody"]
    if named:
        return named[0]
    cands = []
    for i, inst in enumerate(pm.instruments):
        if inst.is_drum or len(inst.notes) < 8:
            continue
        pitches = [n.pitch for n in inst.notes]
        cands.append((i, np.mean(pitches), len(inst.notes)))
    if not cands:
        return None
    # highest mean pitch among tracks with enough notes = usual topline heuristic,
    # used only when no track is explicitly named (e.g. extract_pipeline.py output)
    cands.sort(key=lambda c: (-c[1], -c[2]))
    return pm.instruments[cands[0][0]]


MONO_ONSET_CLUSTER_S = 0.03  # onsets within this window are treated as "simultaneous"
# for monophonic reduction -- below the ~10-20ms JND for onset asynchrony
# perception (Rasch 1978), i.e. small enough to only merge genuinely-chorded
# notes rather than two deliberately-separate fast melody notes.

ARTICULATE_DURATION_FLOOR_S = 0.06  # 60ms. The monophonic reduction above
# keeps exactly one note per onset cluster but says nothing about how long
# that note SOUNDS -- a kept note can still be an inaudible click. Below
# roughly 50ms a pitched tone stops reading as a tone and reads as a click
# (perceptual "click fusion"/minimum audible duration for pitch perception);
# 60ms is set just above that floor so genuinely-short-but-audible
# sixteenth-note runs at moderate tempo aren't penalized, while true
# sub-50ms truncation artifacts (the kind hookpad_to_midi.py / riff-import
# were found producing -- see HANDOFF notes on the 67/392-click bug) are
# caught. This directly targets the bug melody_metrics() was blind to:
# reducing to monophony by ONSET ONLY discards duration entirely, so
# staccato clicks and notes that never sustain were invisible to every
# other metric in this function.
#
# pct_articulate_notes is a CONSTRAINT, not a style target (see METRIC_ROLE
# in targets.py). It reads 1.0 on all 30 corpus songs, so as a scored band it
# was a free point: constant weight awarded unconditionally. The audibility
# floor is still worth checking -- it just answers "is this output valid?",
# not "does this sound like a hit?". The metrics below are the ones that
# carry duration into the SCORED set.

STACCATO_LEGATO_RATIO = 0.5  # a note sounding for under half the time until
# the next onset reads as detached rather than connected. Conventional
# articulation boundary; nothing in the corpus grounds the exact cut, but the
# metric built on it (pct_staccato) is corpus-calibrated end to end, so a
# different cut shifts the band rather than invalidating it.

MONO_OVERLAP_TOLERANCE_S = 0.01  # 10ms. Past this, note i is still sounding
# when note i+1 starts, which for a monophonic vocal-topline proxy is a
# physical impossibility -- a singer cannot hold two pitches. Set at 10ms to
# absorb rounding in tick<->second conversion without absorbing real overlap
# (measured violations in this project's own output run 23-162ms).


def _articulation_metrics(mono):
    """Duration-aware melody metrics, computed on the monophonic reduction.

    WHY THIS EXISTS. Every other metric in melody_metrics() is a function of
    pitch and ONSET only -- the reduction keeps one note per onset cluster and
    then never looks at `end` again. Note duration was therefore invisible to
    the entire 28-metric suite, proven when fixing 17% of v8's melody durations
    moved exactly zero metrics. A search would have exploited that immediately:
    durations are free parameters no term in the objective can see.

    `pct_articulate_notes` was the first attempt and is not enough on its own.
    It thresholds at 60ms, and all 30 corpus songs clear it on every note, so
    it reads a constant 1.0 -- it detects the pathological case (truncated
    clicks) and is blind to everything between that and fully sustained.

    Measured on the 30-song corpus, the underlying durations are NOT flat --
    30 distinct values each for mean_legato_ratio (0.84-0.98) and dur_cv
    (0.16-1.20). The corpus can ground continuous articulation metrics; only
    the thresholded indicator was degenerate. So these are scored bands:

      mean_legato_ratio -- mean(duration / time-to-next-onset). How connected
        the line is. 1.0 = each note sustains exactly into the next.
      pct_staccato      -- fraction of notes below STACCATO_LEGATO_RATIO.
        Separates "uniformly slightly-detached" from "mostly legato with a few
        deliberately short notes", which the mean alone conflates.
      dur_cv            -- std/mean of note duration. Rhythmic variety in the
        duration domain, the counterpart to onset_density in the onset domain.

    and one CONSTRAINT:

      mono_overlap_share -- fraction of transitions where note i is still
        sounding MONO_OVERLAP_TOLERANCE_S past note i+1's onset. All 30 corpus
        songs measure exactly 0.0; every generated track in data/ measures
        0.46-0.52, i.e. half of every melody violates monophony by 23-162ms.
        For a line that is explicitly a vocal-topline proxy that is unsingable.
        Zero corpus variance means no band can be cut here, and none should be
        -- the correct value is 0, which is a constraint, not a style choice.

    The final ratio is dropped rather than divided by an IOI that does not
    exist: the last note has no following onset, so there is nothing to
    normalise against. All three ratio metrics therefore describe len(mono)-1
    transitions while dur_cv describes all len(mono) durations.
    """
    if len(mono) < 2:
        # A single note has no transition to measure and no duration spread.
        # Omit rather than emit a fake 0.0 -- same "skip, don't fake a value"
        # convention drum_metrics() and dynamics_metrics() follow.
        return {}
    durs = np.array([n.end - n.start for n in mono], dtype=float)
    iois = np.array([mono[i + 1].start - mono[i].start for i in range(len(mono) - 1)],
                    dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratios = durs[:-1] / np.where(iois > 0, iois, np.nan)
    ratios = ratios[np.isfinite(ratios)]
    overlaps = np.array([mono[i].end - mono[i + 1].start for i in range(len(mono) - 1)],
                        dtype=float)
    out = {
        "mono_overlap_share": float(np.mean(overlaps > MONO_OVERLAP_TOLERANCE_S)),
        "dur_cv": float(durs.std() / durs.mean()) if durs.mean() > 0 else 0.0,
    }
    if len(ratios):
        out["mean_legato_ratio"] = float(ratios.mean())
        out["pct_staccato"] = float(np.mean(ratios < STACCATO_LEGATO_RATIO))
    return out


def melody_metrics(inst):
    notes = sorted(inst.notes, key=lambda n: (n.start, n.pitch))
    # monophonic reduction: keep highest note at each onset cluster
    mono, last_t = [], -1
    for n in notes:
        if mono and abs(n.start - last_t) < MONO_ONSET_CLUSTER_S:
            if n.pitch > mono[-1].pitch:
                mono[-1] = n
        else:
            mono.append(n)
            last_t = n.start
    pitches = np.array([n.pitch for n in mono])
    onsets = np.array([n.start for n in mono])
    ivs = np.diff(pitches)
    absiv = np.abs(ivs)
    out = {
        "n_melody_notes": len(mono),
        # DISTINCT leap sizes >= 5 semitones, not total leap occurrences.
        # This project's founding thesis is "predictability x ONE calibrated
        # deviation" -- a raw occurrence count (e.g. the same +5 leap
        # repeated in every chorus) doesn't measure "how many distinct
        # signature intervals does this melody use," which is what
        # "anomaly" and the original (1,4)-range literature target meant.
        # compose_v4/v5/v6.py's own extra_metrics() already used this
        # distinct-count definition when hand-tuning against this metric
        # (see compose_v6.py); hitmetrics.py itself had drifted to a raw
        # count -- this reunifies the two into one definition.
        # pct of melody notes (post monophonic-reduction, same denominator as
        # n_melody_notes) whose sounding duration clears the audibility floor
        # -- see ARTICULATE_DURATION_FLOOR_S above for the threshold rationale.
        "pct_articulate_notes": float(np.mean([(n.end - n.start) >= ARTICULATE_DURATION_FLOOR_S for n in mono])) if mono else 0.0,
    }
    # THE INTERVAL METRICS ARE OMITTED, NOT ZEROED, WHEN THERE IS NO INTERVAL.
    #
    # This is the "skip, don't fake a value" convention _articulation_metrics()
    # states thirty lines above and drum_metrics() / dynamics_metrics() follow.
    # These five used to read `... if len(ivs) else 0` -- the opposite
    # convention, in the same dict, three lines from the comment declaring it.
    #
    # WHY IT MATTERED, MEASURED: search_objective.band_hinge skips absent
    # metrics on purpose ("absent means unmeasurable for this input ... and
    # hitmetrics' whole convention is that unmeasured is not bad") but it
    # SCORES a fake 0. On a one-note fragment that single placeholder put
    # pct_stepwise_or_repeat 8.01 sigma below its band floor and contributed
    # 10.216 of a 14.335 objective total -- 71% of the objective, from a metric
    # with no input. The finished 72-note melody scored 2.671; the one-note
    # fragment now scores 2.745 instead of 14.335.
    #
    # NOTHING CHANGES AT FULL LENGTH. analyze() requires >= 8 melody notes on
    # the unnamed path, all five keys are present whenever len(mono) >= 2, and
    # the composite already renormalises over whichever metrics are present
    # (`for k in TARGETS if k in metrics`), so an omission is not a zero score.
    # Verified: data/track_v9.mid still scores 0.88 and a generated song 0.989.
    #
    # Two of the five need their own justification, because a value IS
    # computable for them and it is still not a measurement:
    #   pitch_range_semitones  a range needs two pitches to BE a range. The old
    #                          guard was `if len(pitches) else 0`, so a ONE-note
    #                          fragment reported a real, legitimate-looking 0 --
    #                          the correct span of one note, and 1.13 sigma
    #                          below a band about melodic range.
    #   leap_anomaly_count     len(set()) == 0 is a defined count rather than a
    #                          0/0, so it is the weakest case here -- but "how
    #                          many distinct leap sizes does this line use" is
    #                          not answerable by a line with no intervals, and a
    #                          rule that covers four interval metrics and skips
    #                          the fifth is the drift this file keeps finding.
    if len(ivs):
        out["pct_stepwise_or_repeat"] = float(np.mean(absiv <= 2))
        out["pct_repeated_notes"] = float(np.mean(absiv == 0))
        out["mean_abs_interval"] = float(absiv.mean())
        out["pitch_range_semitones"] = int(pitches.max() - pitches.min())
        out["leap_anomaly_count"] = len(set(int(v) for v in absiv if v >= 5))
    out.update(_articulation_metrics(mono))
    phrase_scores = arch_phrase_scores(pitches, onsets)
    out["arch_score"] = float(np.mean(phrase_scores)) if phrase_scores else 0.0
    return out, mono


ARCH_SLOPE_EPS = 0.15  # semitones/note; below this, a half counts as flat


def arch_phrase_scores(pitches, onsets):
    """Per-phrase arch values in {-1, 0, +1}; `arch_score` is their mean.

    Split the melody into phrases at gaps > 1s; for each phrase, +1 if the
    first half net-rises and the second half net-falls (arch), -1 if inverse
    (valley), 0 otherwise. Each half's trend is a least-squares slope over ALL
    notes in that half, not just its two endpoints -- the previous version
    compared only seg[0]/seg[mid]/seg[-1], so a genuine rise-dip-rise-fall
    (W-shaped) phrase could score identically to a smooth single arch as long
    as its first, middle, and last notes happened to land right. A regression
    slope is still a coarse two-segment view (it won't distinguish a clean arch
    from a W by SHAPE), but it correctly reflects the phrase's actual NET trend
    across every note in each half, not just three of them. ARCH_SLOPE_EPS
    treats near-flat halves as neutral rather than letting single-semitone noise
    flip the sign.

    EXPOSED SEPARATELY because the MEAN and the DISTRIBUTION answer different
    questions and Phase 5 needs the second. `arch_score`'s band (-0.25, 0.33) is
    a band on the mean, so scoring a SINGLE phrase against it makes 0 the only
    legal value -- which the corpus does 71.6% of the time, not 100% (60 arches
    and 36 valleys in 338 phrases). A search told to put every phrase at 0 would
    hit the band exactly and delete phrase shape from the music. Callers that
    want a per-phrase target want these values and the corpus's distribution
    over them, not the band.
    """
    out, start = [], 0
    if len(pitches) < 2:
        return out
    for b in list(np.where(np.diff(onsets) > 1.0)[0] + 1) + [len(pitches)]:
        seg = pitches[start:b]
        if len(seg) >= 4:
            mid = len(seg) // 2
            first, second = seg[:mid], seg[mid:]
            slope1 = np.polyfit(np.arange(len(first)), first, 1)[0] if len(first) >= 2 else (first[-1] - first[0])
            slope2 = np.polyfit(np.arange(len(second)), second, 1)[0] if len(second) >= 2 else (second[-1] - second[0])
            if slope1 > ARCH_SLOPE_EPS and slope2 < -ARCH_SLOPE_EPS:
                out.append(1)
            elif slope1 < -ARCH_SLOPE_EPS and slope2 > ARCH_SLOPE_EPS:
                out.append(-1)
            else:
                out.append(0)
        start = b
    return out


# metrical weights for 16 sixteenth positions in a 4/4 bar (LHL-style)
_LHL_W16 = [4,0,1,0, 2,0,1,0, 3,0,1,0, 2,0,1,0]


def _round_half_up(x):
    """Quantise a grid position the way the app's JS port does.

    Python's built-in round() is round-half-to-even (round(4.5) == 4) while
    JavaScript's Math.round is round-half-up (Math.round(4.5) == 5). An onset
    sitting exactly on a half-sixteenth boundary therefore buckets to a
    different metrical slot in the two implementations, changing its LHL
    weight. The old Python grid happened to agree with the JS port only
    because its particular float expression landed a hair above .5; that is
    luck, not parity. Rounding half-up explicitly makes the agreement
    deterministic and independent of how the position was computed."""
    return int(math.floor(x + 0.5))


def _sixteenth_positions(pm, onset_times):
    """Map each onset time to an ABSOLUTE integer 16th-note position along the
    whole timeline, anchored to the real beat grid and the real bar phase.

    Positions are NOT reduced modulo the bar: they run 0,1,2,... across the
    entire song, so each bar's onsets keep their own slots and the LHL event
    count (which applies ``% 16`` only in the weight lookup) is evaluated bar
    by bar exactly as the original implementation did. The two things this
    changes versus the old ``round((t - beats[0]) / median_beat_len)`` grid:

      * subdivision uses the ACTUAL ``get_beats()`` intervals instead of one
        median seconds-per-beat, so on a song whose sections differ in tempo
        the 16th grid no longer slides against the music. That median-grid
        drift added +0.10 to +0.30 syncopation on the 8 multi-tempo songs in
        the n=22 corpus (worst: rose-bruno-mars/apt, +0.303).

      * position 0 is phase-locked to a real downbeat (``get_downbeats()``)
        rather than assumed at ``beats[0]``, so metrical weight 4 lands on the
        true "one" of the bar even when the grid begins on a pickup. For files
        whose grid already starts on a downbeat this is identical to the old
        anchor.

    Returns a set of ints. Empty when there are too few beats to establish
    intervals."""
    if not onset_times:
        return set()
    beats = np.asarray(pm.get_beats(), dtype=float)
    if len(beats) < 2:
        # Degenerate grid: get_beats() drops beats past get_end_time(), so a
        # clip shorter than one beat yields a single element (or none) and no
        # intervals to interpolate. Fall back to a uniform grid from the tempo
        # map. The previous implementation bailed out with 0.0 here via its
        # `len(beats) < 3` guard, which silently reported *zero* syncopation
        # for any very short clip regardless of content; this fallback is also
        # exactly what the app's JS port (syncFromOnsets, which takes beatLen
        # straight from the tempo and has no such guard) already does.
        tempi = pm.get_tempo_changes()[1]
        bpm = float(np.median(tempi)) if len(tempi) else 120.0
        if bpm <= 0:
            return set()
        six = (60.0 / bpm) / 4.0
        t0 = float(beats[0]) if len(beats) else 0.0
        return {_round_half_up((t - t0) / six) for t in onset_times}
    downbeats = pm.get_downbeats()
    # Phase anchor: shift every absolute 16th index so the first downbeat sits
    # on a multiple of 16, putting weight 4 on real downbeats.
    if len(downbeats):
        j = int(np.searchsorted(beats, float(downbeats[0]) + 1e-6,
                                side="right")) - 1
        phase = (max(j, 0) * 4) % 16
    else:
        phase = 0

    n = len(beats)

    def beat_index(t):
        """Fractional beat index of time t, linearly interpolating inside the
        grid and EXTRAPOLATING past either end using the edge interval.
        Extrapolation matters: get_beats() stops at get_end_time(), so the
        final onsets of a file routinely sit past beats[-1], and clamping them
        into the last interval would pile them all onto one position."""
        if t <= beats[0]:
            span = beats[1] - beats[0]
            return (t - beats[0]) / span if span > 0 else 0.0
        if t >= beats[-1]:
            span = beats[-1] - beats[-2]
            return (n - 1) + ((t - beats[-1]) / span if span > 0 else 0.0)
        i = int(np.searchsorted(beats, t, side="right")) - 1
        span = beats[i + 1] - beats[i]
        return i + ((t - beats[i]) / span if span > 0 else 0.0)

    positions = set()
    for t in onset_times:
        positions.add(_round_half_up(beat_index(t) * 4) - phase)
    return positions


def _syncopation_from_onsets(pm, onset_times):
    """Normalized LHL-flavored syncopation: metrical weight template per 16th
    position in 4/4; a syncopation event = onset on weak position not followed
    by an onset on the next stronger position. Index = weighted events / onsets.
    Shared core for syncopation_index() (melody) and drum_metrics()'s
    drum_syncopation_index (kick+snare onsets only).

    Grid derivation lives in ``_sixteenth_positions`` (real beat grid + real
    downbeat phase); this function is only the LHL event count over the
    resulting absolute 16th positions."""
    W = _LHL_W16
    onset_set = _sixteenth_positions(pm, onset_times)
    if not onset_set:
        return 0.0
    events = 0.0
    for pos in onset_set:
        w = W[pos % 16]
        # find next position with strictly greater weight
        nxt = pos + 1
        for k in range(1, 17):
            if W[(pos + k) % 16] > w:
                nxt = pos + k
                break
        if nxt not in onset_set and w < 4:
            events += (4 - w) / 4.0
    return float(events / max(len(onset_set), 1))


def syncopation_index(pm, mono):
    return _syncopation_from_onsets(pm, [n.start for n in mono])


# ---------------------------------------------------------------------------
# Drum metrics -- LITERATURE/CONVENTION provenance, NOT corpus-derived.
# Hooktheory Theorytab (this project's entire corpus source) transcribes
# only melody and chords; it has no drum data. These four metrics and their
# targets (see TARGETS below) are therefore grounded in general pop/EDM
# production convention -- backbeat snare placement, four-on-floor-or-similar
# kick patterns, straight-subdivision hi-hats, a mostly-on-grid rhythm
# section -- not in a specific cited study and not in the validated_midis/
# corpus. Treat these as considerably lower-confidence than the
# corpus-hooktheory melody/chord/rhythm metrics above. See README.md's
# "Known issues" and "Where the vision goes next" for the full rationale
# and the alternatives considered (a real drum corpus; leaving drums
# unscored entirely).
KICK_PITCHES = {35, 36}    # GM: Acoustic/Bass Drum
SNARE_PITCHES = {38, 40}   # GM: Acoustic/Electric Snare
HIHAT_PITCHES = {42, 44, 46}  # GM: Closed/Pedal/Open Hi-Hat

GHOST_VELOCITY_FRACTION = 0.55  # a snare hit under 55% of the track's loudest
# snare velocity is an ornament (ghost note), not a statement of the backbeat,
# and is excluded from snare_backbeat_score's ratio entirely. Set from the
# conventional ghost-note dynamic of roughly half the accented hit, with a
# little headroom so a merely-unaccented backbeat still counts as a statement.

HIHAT_HUMANIZE_TOLERANCE = 0.06  # intervals within +/-6% of the median count as
# fully regular. On a 270ms 8th note at 110bpm that is ~16ms, which comfortably
# contains normal performance microtiming and typical DAW humanize settings.
# This is the plateau that stops hihat_regularity from ranking a dead metronome
# above a human player -- see the long note in drum_metrics().

HIHAT_FALLOFF_SCALE = 0.20  # past the plateau, deviation this large (20% of the
# median interval, ~54ms on that same 8th note) takes an interval to 0. Sloppy
# at that point by any standard: a third of a sixteenth off the grid.


def drum_metrics(pm):
    """Find the drum track (prefer one literally named "drums", else the
    first is_drum instrument, mirroring pick_melody_track()'s naming
    preference), and compute four convention-grounded rhythm-section
    metrics.

    Returns an EMPTY dict if no drum track exists, so analyze()'s
    `for k in TARGETS if k in metrics` omits these metrics entirely rather
    than scoring them. This follows the module's "skip, don't fake a value"
    convention (see the dynamics_metrics() preamble below, and
    chord_metrics() returning empty results when there are no segments).

    It used to return an all-zero dict here. That looked like a harmless
    don't-crash guard, but zero is a real value that gets scored: with
    bands of (2,4)/(0.9,1.0)/(0.85,1.0), a drumless file scored 0.00 on
    three metrics and 1.00 on drum_syncopation_index (whose band starts at
    0.0), for a net ~6.7% of total weight. That silently penalised every
    file whose SOURCE FORMAT has no drums -- which is the entire Theorytab
    corpus, since Hooktheory transcribes melody and chords only. All 30
    validated corpus songs took the hit; the project's own generated tracks,
    which do write a drum track, did not. That asymmetry is what made a
    synthetic composition appear to outscore every real hit measured
    against these bands (0/30 real hits above it before this fix, 22/30
    after). Absent drums are unmeasured, not bad."""
    named = [i for i in pm.instruments if i.name == "drums" and i.is_drum]
    drum = named[0] if named else next((i for i in pm.instruments if i.is_drum), None)
    if drum is None or not drum.notes:
        return {}

    downbeats = pm.get_downbeats()
    beats = pm.get_beats()
    n_bars = max(len(downbeats) - 1, 1) if len(downbeats) > 1 else max(pm.get_end_time() / max(np.median(np.diff(beats)) * 4, 1e-6), 1)
    beat_len = np.median(np.diff(beats)) if len(beats) > 1 else 0.5

    kicks = [n for n in drum.notes if n.pitch in KICK_PITCHES]
    snares = [n for n in drum.notes if n.pitch in SNARE_PITCHES]
    hats = sorted(n.start for n in drum.notes if n.pitch in HIHAT_PITCHES)

    kicks_per_bar = len(kicks) / n_bars

    # snare_backbeat_score: velocity-weighted fraction of NON-GHOST snare onsets
    # landing on beat 2 or 4 (within a sixteenth-note tolerance) of their bar.
    #
    # Velocity weighting alone did not fix the ghost-note defect this metric was
    # flagged for. Measured on a synthetic 8-bar pattern with a clean backbeat
    # plus one ghost note per bar on the "and" of 3: a vel=25 ghost -- about as
    # quiet as an audible ghost gets -- still dragged the score to 0.8889,
    # BELOW the 0.90 band floor. Linear velocity weighting shrinks a ghost's
    # numerator contribution but keeps its full weight in the denominator, so
    # an ornament still reads as a missed backbeat statement.
    #
    # Ghost notes are an articulation of the backbeat, not competing statements
    # of it, so they are excluded from the ratio entirely. "Ghost" is defined
    # RELATIVE to the track's own loudest snare rather than as an absolute
    # velocity, because absolute MIDI velocity is arbitrary across producers and
    # a track mixed quiet would otherwise have all its snares read as ghosts.
    if snares and len(beats) > 1:
        t0 = beats[0]
        loudest = max(float(n.velocity) for n in snares)
        floor = GHOST_VELOCITY_FRACTION * loudest
        statements = [n for n in snares if float(n.velocity) >= floor]
        on_backbeat = 0.0
        total_weight = 0.0
        for n in statements:
            beat_pos = (n.start - t0) / beat_len
            frac_in_bar = beat_pos % 4.0
            w = max(float(n.velocity), 1.0)
            total_weight += w
            if min(abs(frac_in_bar - 1.0), abs(frac_in_bar - 3.0)) < 0.25:
                on_backbeat += w
        snare_backbeat_score = on_backbeat / total_weight if total_weight else 0.0
    else:
        snare_backbeat_score = 0.0

    # hihat_regularity: does the hat pattern hold a straight subdivision?
    #
    # Consecutive intervals are scored on relative deviation from the median,
    # with a TOLERANCE PLATEAU before the falloff begins. The plateau is the
    # fix. The previous version had a bare linear falloff from zero deviation,
    # which measured as follows on synthetic 8-bar patterns at 110bpm:
    #
    #     0ms jitter (dead metronome) -> 1.0000   <- best score in the range
    #     2ms                         -> 0.9458
    #     6ms                         -> 0.8725   <- already at the band floor
    #    12ms                         -> 0.6589
    #
    # Monotonically decreasing from an exact machine grid, so the metric ranked
    # dead-quantized ABOVE every humanized performance and crossed below its own
    # 0.85 band edge at roughly 7ms of jitter -- well inside normal performance
    # microtiming. The in-code comment claimed it "still scores highly without
    # saturating at a perfect 1.0"; measurement says it saturates at exactly 1.0
    # and nothing else can reach it.
    #
    # The right behaviour is INDIFFERENCE, not inversion. Programmed hats in pop
    # and EDM genuinely are machine-exact and that is idiomatic, so penalizing
    # exactness would be as wrong as rewarding it. This metric answers one
    # question -- is the subdivision straight? -- and both a dead grid and a
    # humanized grid answer it identically: yes. They now tie at 1.0, and only
    # genuinely sloppy playing (deviations approaching the interval itself)
    # falls off.
    #
    # "Is it humanized?" is a different question, so it gets a different number:
    # hihat_timing_std_ms below. That one is REPORTED, not scored -- there is no
    # corpus (Theorytab has no drums) and no literature figure for pop hat
    # microtiming, so a band would be invented. See METRIC_ROLE in targets.py.
    hihat_regularity = 0.0
    hihat_timing_std_ms = None
    if len(hats) > 2:
        intervals = np.diff(hats)
        med = np.median(intervals)
        if med > 0:
            rel_dev = np.abs(intervals - med) / med
            slack = np.clip(rel_dev - HIHAT_HUMANIZE_TOLERANCE, 0.0, None)
            hihat_regularity = float(np.mean(
                np.clip(1.0 - slack / HIHAT_FALLOFF_SCALE, 0.0, 1.0)))
            # Deviation of each interval from the median, in ms. Std (not mean
            # abs) so it is directly comparable to the jitter figures quoted in
            # the comment above, which were generated as Gaussian sigma.
            hihat_timing_std_ms = float(np.std(intervals - med) * 1000.0)

    drum_syncopation_index = _syncopation_from_onsets(
        pm, [n.start for n in kicks] + [n.start for n in snares])

    out = {"kicks_per_bar": float(kicks_per_bar),
           "snare_backbeat_score": float(snare_backbeat_score),
           "hihat_regularity": float(hihat_regularity),
           "drum_syncopation_index": float(drum_syncopation_index)}
    if hihat_timing_std_ms is not None:
        out["hihat_timing_std_ms"] = hihat_timing_std_ms
    return out


# ---------------------------------------------------------------------------
# Dynamics/velocity metrics -- role "aspirational" (B-11). They carry a
# defensible literature/convention band (targets.py's ASPIRATIONAL dict, with
# provenance in derive_targets.py's ASPIRATIONAL_BANDS block) but are NOT in
# TARGETS or WEIGHTS, so analyze()'s `for k in TARGETS if k in metrics` scoring
# loop never looks them up and they cannot affect used_weight/composite. That
# is deliberate: this generator emits constant velocity and no drums, so these
# dimensions are structurally unproducible here and scoring them would be
# arithmetic dressed as evidence. (Before B-11 they lived in scored/WEIGHTS,
# ~34% of the declared weight on output that can never populate them; the
# composite was unaffected only because they are always absent.) The guard
# below is the SECOND half: keep them out of `metrics` too when the input
# doesn't actually carry velocity variation, so a report never shows a
# degenerate 0 as if it were a measurement.
#
# hookpad_to_midi.py -- and therefore every MIDI in data/validated_midis/,
# plus data/track_v7.mid via compose_v7.py -- writes a CONSTANT velocity
# per instrument (melody=100, chords=70, bass=90), unconditional on any
# input data (verified directly against the Theorytab JSON schema, which
# has no velocity field at all -- see targets_v8_dynamics.py's docstring).
# So on every file this project currently has, melody velocity has zero
# variance and every metric below is undefined/degenerate. Per this
# module's existing "skip, don't fake a value" convention (e.g.
# drum_metrics() returning an EMPTY dict when there's no drum track,
# chord_metrics() returning empty results when there are no segments),
# these metrics are SKIPPED -- simply omitted from the returned dict --
# rather than reported as 0 or as a failing value, whenever the input
# doesn't carry real velocity variation or lacks the section labels a
# given metric needs.
MIN_NOTES_FOR_VELOCITY_METRICS = 8  # mirrors hook_metrics()'s own
# "too few notes to trust a statistic" floor.
VELOCITY_DEGENERATE_STD = 1e-6  # essentially-zero std == constant velocity
# (e.g. hookpad_to_midi.py's fixed per-instrument values) -- nothing real to measure.
MIN_PHRASE_NOTES_FOR_ARC = 4  # same floor melody_metrics() uses for arch_score phrases.


def _velocity_is_degenerate(velocities):
    return len(velocities) < MIN_NOTES_FOR_VELOCITY_METRICS or float(np.std(velocities)) <= VELOCITY_DEGENERATE_STD


# Theorytab section-type token embedded in hookpad_to_midi.py's per-source
# filenames (e.g. ".../ariana-grande__yes-and__Chorus__abc123.json") -- the
# `.sections.json` sidecar's own "name" field is the SONG title (see
# hookpad_to_midi.py's `load_hookpad_json()`), not the section type, so the
# type has to be recovered from the source `file` path instead.
SECTION_TYPE_RE = re.compile(r"__(Verse|Pre-?Chorus|Chorus|Bridge|Intro|Outro)\d*__", re.IGNORECASE)


def load_section_labels(midi_path):
    """Look for a hookpad_to_midi.py `<midi_path>.sections.json` sidecar and
    classify each section's timing as "verse"/"chorus"/"other" by scanning
    its `file` field for the Theorytab section-type token. Returns a list of
    (start_s, end_s, section_type) tuples, or None if no sidecar exists, it
    doesn't parse, or it carries no timing fields -- this is a best-effort
    label recovery (filename-token parsing, not a structured section-type
    field), so callers must treat an all-"other" or absent result as
    "section info not reliably available" and skip section-dependent
    metrics rather than guess boundaries."""
    path = midi_path + ".sections.json"
    if not os.path.exists(path):
        return None
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, list):
        return None
    out = []
    for r in data:
        if "start_beat_global_s" not in r or "end_beat_global_s" not in r:
            continue
        m = SECTION_TYPE_RE.search(r.get("file", ""))
        stype = m.group(1).lower().replace("-", "") if m else "other"
        out.append((r["start_beat_global_s"], r["end_beat_global_s"], stype))
    return out or None


def dynamics_metrics(pm, mono, section_labels=None):
    """Velocity/dynamics metrics computed from the melody instrument's actual
    note velocities (the `mono` monophonic-reduced note list melody_metrics()
    already builds -- same notes arch_score's phrase segmentation uses, reused
    here for phrase-level arc metrics). Returns only the metrics that are
    actually computable: constant/near-constant velocity (see
    VELOCITY_DEGENERATE_STD -- true of every file in this project today, per
    the module comment above) or missing section labels causes the
    corresponding key(s) to be OMITTED from the returned dict, never returned
    as 0 or another placeholder value."""
    out = {}
    if len(mono) < MIN_NOTES_FOR_VELOCITY_METRICS:
        return out
    velocities = np.array([n.velocity for n in mono], dtype=float)
    if _velocity_is_degenerate(velocities):
        return out

    out["melody_velocity_range_full_track"] = float(velocities.max() - velocities.min())
    out["melody_velocity_std_dev"] = float(velocities.std())

    # --- metrical accent: downbeat vs weak-beat velocity ---
    downbeats = pm.get_downbeats()
    beats = pm.get_beats()
    if len(downbeats) >= 1:
        beat_len = np.median(np.diff(beats)) if len(beats) > 1 else 0.5
        tol = beat_len * 0.25  # same onset->grid snapping tolerance flavor as drum_metrics()
        db_arr = np.array(downbeats)
        strong_v, weak_v = [], []
        for n in mono:
            nearest_db = db_arr[np.argmin(np.abs(db_arr - n.start))]
            (strong_v if abs(n.start - nearest_db) < tol else weak_v).append(n.velocity)
        if strong_v and weak_v:
            mean_weak = float(np.mean(weak_v))
            out["downbeat_vs_weakbeat_velocity_delta"] = float(np.mean(strong_v) - mean_weak)
            # fraction of downbeat notes louder than the mean weak-beat velocity,
            # i.e. following the expected accent direction (matches the target's
            # (0.6, 1.0) fractional-consistency framing).
            out["metrical_accent_consistency"] = float(np.mean(np.array(strong_v) > mean_weak))

    # --- phrase-level velocity arc: reuse melody_metrics()'s own phrase
    # segmentation (split at onset gaps > 1s), applied to the same `mono` list ---
    onsets = np.array([n.start for n in mono])
    gaps = np.where(np.diff(onsets) > 1.0)[0]
    bounds = list(gaps + 1) + [len(mono)]
    arc_ranges, arc_hits, start = [], [], 0
    for b in bounds:
        seg_v = velocities[start:b]
        if len(seg_v) >= MIN_PHRASE_NOTES_FOR_ARC:
            arc_ranges.append(float(seg_v.max() - seg_v.min()))
            peak, trough = int(np.argmax(seg_v)), int(np.argmin(seg_v))
            # "arc" shape = peak or trough falls strictly inside the phrase
            # (rises-then-falls or falls-then-rises), not at either end
            # (which reads as flat/monotonic rather than a genuine arc).
            arc_hits.append((0 < peak < len(seg_v) - 1) or (0 < trough < len(seg_v) - 1))
        start = b
    if arc_ranges:
        out["phrase_velocity_arc_range"] = float(np.mean(arc_ranges))
        out["phrase_arc_prevalence"] = float(np.mean(arc_hits))

    # --- section-dependent: chorus vs verse velocity, final-chorus lift ---
    # Only computed when a `.sections.json` sidecar with verse+chorus labels
    # is actually available (see load_section_labels()) -- otherwise skipped
    # rather than guessing section boundaries for arbitrary MIDI.
    if section_labels:
        chorus_secs = [(s, e) for (s, e, t) in section_labels if t == "chorus"]
        verse_secs = [(s, e) for (s, e, t) in section_labels if t == "verse"]
        chorus_v = [n.velocity for n in mono for (s, e) in chorus_secs if s <= n.start < e]
        verse_v = [n.velocity for n in mono for (s, e) in verse_secs if s <= n.start < e]
        if chorus_v and verse_v:
            out["chorus_vs_verse_velocity_delta"] = float(np.mean(chorus_v) - np.mean(verse_v))
        if len(chorus_secs) >= 2:
            chorus_secs_sorted = sorted(chorus_secs, key=lambda x: x[0])
            *earlier_choruses, last_chorus = chorus_secs_sorted
            last_v = [n.velocity for n in mono if last_chorus[0] <= n.start < last_chorus[1]]
            earlier_v = [n.velocity for n in mono for (s, e) in earlier_choruses if s <= n.start < e]
            if last_v and earlier_v:
                out["final_chorus_velocity_lift"] = float(np.mean(last_v) - np.mean(earlier_v))
    return out


CHORD_TEMPLATE_MISMATCH_PENALTY = 0.3  # per-pitch-class weight against a
# candidate template for pitch-class content it does NOT explain -- keeps
# a 3-note triad from beating a 4-note match on raw content alone while
# still tolerant of incidental melody/passing tones bleeding into the
# window (a hard 0 tolerance would make any melody note outside the chord
# flip the match).

CHORD_TONE_PRESENCE_FRACTION = 0.01  # a pitch class must carry at least this
# share of a window's total weight to count as actually sounding in it.

CHORD_TEMPLATE_MISSING_PENALTY = 0.5  # per template tone that is ENTIRELY
# absent from the window, scaled by the window's mean per-tone weight.
# Without this, adding the 7th-chord templates made every triad tie exactly
# with the 7th chords that contain it: a D-minor triad {2,5,9} is a subset
# of Bb-major-7 {10,2,5,9}, and since an absent template tone contributed
# nothing either way, both scored identically. The tie then broke on
# floating-point summation order, so plain triads were being labelled as
# 7th chords essentially at random (observed: D minor -> "A#maj7", which
# then shifted the roman numeral from vi to IV). Requiring a template to
# actually account for all of its own tones restores "simplest template
# that explains the content wins", while a genuine 7th chord -- where the
# 7th really does sound -- still beats the triad, which is the whole point
# of having the 7th templates.


def load_chord_ground_truth(midi_path):
    """Look for a hookpad_to_midi.py `<midi_path>.chords.json` sidecar (the
    exact chord ground truth Theorytab/Hookpad supplies -- root_degree,
    type/extension, borrowed, timing -- that this project's corpus was built
    from). Returns a list of (start_s, end_s) segment boundaries if found,
    else None. Only the TIMING is used, not the sidecar's own `roman` labels
    -- those are written relative to the song's own mode (e.g. "i7" in a
    minor-key song), a different convention from chord_metrics()'s
    mode-agnostic-major-relative roman numerals (see
    data/chord_prior_2020s.json's _meta for why hitmetrics uses that
    convention). Root/quality are still re-derived from the actual rendered
    pitch content within each ground-truth-timed window, via the same
    template match used when no sidecar exists -- this fixes the
    one-chord-per-downbeat segmentation (a real chord change mid-bar was
    previously invisible) without needing a second, parallel labeling path."""
    path = midi_path + ".chords.json"
    if not os.path.exists(path):
        return None
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    rows = data if isinstance(data, list) else data.get("chords", [])
    segs = [(r["start_s"], r["end_s"]) for r in rows
            if "start_s" in r and "end_s" in r and r["end_s"] > r["start_s"]]
    return segs or None


def chord_metrics(pm, tonic, mode, prior=None, segments=None):
    """Identify chords by triad/7th-template match against pitch-class
    content in each time segment, map to roman numeral relative to detected
    key, compute surprise vs CHORD_PRIOR (or an externally supplied `prior`
    dict, e.g. loaded via --prior).

    `segments`: optional list of (start_s, end_s) windows to score one chord
    per (e.g. from load_chord_ground_truth() -- real chord-change timing,
    which is frequently sub-bar and was previously collapsed to one chord
    per downbeat-to-downbeat bar regardless of how many chords actually
    sounded in it). Defaults to one segment per bar (pm.get_downbeats())
    when not supplied, e.g. for generated MIDI with no ground-truth sidecar."""
    prior = prior if prior is not None else CHORD_PRIOR
    if segments is None:
        downbeats = pm.get_downbeats()
        if len(downbeats) < 2:
            return {"mean_chord_surprise": 0, "n_unique_chords": 0,
                    "chromatic_chord_share": 0}, []
        segments = list(zip(downbeats[:-1], downbeats[1:]))
    # Prefer tracks actually named "chords"/"bass" (hookpad_to_midi.py and
    # compose_v4/5/6.py both use this convention) over blending every
    # non-drum instrument's pitch-class weight together. Same pattern as
    # pick_melody_track()'s "trust the name" fix: an unrestricted blend lets
    # melody notes that happen to land on a chord's 7th/9th (now scored,
    # unpenalized, since TRIAD_TEMPLATES gained 7th-chord entries) outvote
    # the actual chord tones in a long or busy bar, which previously showed
    # up as spuriously "richer" chord detections purely from melody bleed.
    # Falls back to all non-drum instruments for MIDI that doesn't use this
    # naming convention (e.g. extract_pipeline.py output).
    named = [i for i in pm.instruments if i.name in ("chords", "bass")]
    chord_insts = named if named else [i for i in pm.instruments if not i.is_drum]
    labels = []
    for s, e in segments:
        pcw = np.zeros(12)
        for inst in chord_insts:
            for n in inst.notes:
                ov = min(n.end, e) - max(n.start, s)
                if ov > 0:
                    pcw[n.pitch % 12] += ov
        if pcw.sum() == 0:
            continue
        # A pitch class only counts as *sounding* if it carries a
        # non-negligible share of the window. Note boundaries quantised to
        # MIDI ticks routinely leak a neighbouring chord's tone in for a
        # few microseconds; without this floor such a sliver reads as a
        # real chord tone and lets a 7th template claim it is complete.
        presence_floor = CHORD_TONE_PRESENCE_FRACTION * pcw.sum()
        sounding = [p for p in range(12) if pcw[p] > presence_floor]
        mean_tone_w = pcw.sum() / max(len(sounding), 1)
        best, best_s = None, -1e18
        for (root, qual), tpl in TRIAD_TEMPLATES.items():
            explained = sum(pcw[p] for p in tpl)
            unexplained = sum(pcw[p] for p in range(12) if p not in tpl)
            missing = sum(1 for p in tpl if pcw[p] <= presence_floor)
            sscore = (explained
                      - CHORD_TEMPLATE_MISMATCH_PENALTY * unexplained
                      - CHORD_TEMPLATE_MISSING_PENALTY * mean_tone_w * missing)
            if sscore > best_s:
                best_s, best = sscore, (root, qual)
        root, qual = best
        qbase = QUALITY_BASE[qual]  # collapse maj7/dom7->maj, min7->min for the roman-letter rules below
        deg = (root - tonic) % 12
        rn_map_maj = {0: "I", 2: "ii", 4: "iii", 5: "IV", 7: "V", 9: "vi",
                      10: "bVII", 3: "bIII", 8: "bVI", 1: "other", 6: "other", 11: "VII"}
        rn = rn_map_maj.get(deg, "other")
        # adjust for quality mismatches (e.g. minor iv, major II)
        if rn == "IV" and qbase == "min":
            rn = "iv"
        if rn == "ii" and qbase == "maj":
            rn = "II"
        if rn == "V" and qbase == "min":
            rn = "v"
        if rn == "I" and qbase == "min":
            rn = "i"
        if rn == "iii" and qbase == "maj":
            rn = "III"
        labels.append(rn)
    if not labels:
        return {"mean_chord_surprise": 0, "n_unique_chords": 0,
                "chromatic_chord_share": 0}, []
    surprises = [-math.log2(prior.get(l, prior["other"])) for l in labels]
    diatonic_set = DIATONIC_MINOR if mode == "minor" else DIATONIC_MAJOR
    chromatic = [l for l in labels if l not in diatonic_set]
    return {
        "mean_chord_surprise": float(np.mean(surprises)),
        "n_unique_chords": len(set(labels)),
        "chromatic_chord_share": len(chromatic) / len(labels),
    }, labels


def hook_metrics(mono, duration):
    """Hook proxy: most frequent melodic n-gram (interval+quantized-rhythm
    shape, n=5). Returns first-occurrence time, occurrence count, and the
    length-invariant onset fraction.

    `time_to_first_hook_s` is REPORTED, not scored (see METRIC_ROLE in
    targets.py). Its corpus band came out at (0.48, 93.04) -- a 93-second
    acceptance window on the one metric whose entire thesis is "the payoff
    arrives fast". That is not a calibration failure, it is a unit failure: the
    corpus MIDIs are section excerpts of wildly differing length, so an absolute
    seconds-from-start figure measures excerpt length as much as hook placement.

    `hook_onset_fraction` is the scored replacement -- first hook onset as a
    fraction of the material's own duration. Dividing by duration removes the
    length term, so the same band is meaningful for a 20-second section and a
    3-minute full track, and it stops being length-confounded (it is the one
    hook metric excluded from neither the calibration summary nor the composite).
    "Hook by 0:15 of a 3:00 track" and "hook by bar 2 of an 8-bar section" are
    the same musical claim, and this is the number that says it.
    """
    if len(mono) < 8:
        return {"time_to_first_hook_s": duration, "hook_occurrences": 0,
                "hook_onset_fraction": 1.0}
    ivs = [mono[i + 1].pitch - mono[i].pitch for i in range(len(mono) - 1)]
    iois = [round((mono[i + 1].start - mono[i].start) * 4) / 4
            for i in range(len(mono) - 1)]
    n = 5
    grams = defaultdict(list)
    for i in range(len(ivs) - n + 1):
        key = tuple(zip(ivs[i:i + n], iois[i:i + n]))
        grams[key].append(mono[i].start)
    if not grams:
        return {"time_to_first_hook_s": duration, "hook_occurrences": 0,
                "hook_onset_fraction": 1.0}
    # best gram: most occurrences, ties broken by earliest appearance;
    # de-overlap occurrences spaced < 2s apart
    def dedup(times):
        out = []
        for t in sorted(times):
            if not out or t - out[-1] >= 2.0:
                out.append(t)
        return out
    best = max(grams.items(), key=lambda kv: (len(dedup(kv[1])), -min(kv[1])))
    occ = dedup(best[1])
    return {"time_to_first_hook_s": float(occ[0]),
            "hook_occurrences": len(occ),
            "hook_onset_fraction": float(occ[0] / duration) if duration > 0 else 1.0}


def score_band(value, lo, hi):
    """The band-membership score: 1.0 inside [lo, hi], decaying linearly by the
    band's own width outside it, floored at 0. This is the WHOLE scoring formula;
    score_metric() is just this with the band looked up by name. It is factored
    out so the app-parity test can drive the real production formula with an
    explicit band, instead of a hand-copy of it (was tests/test_app_parity_js.py's
    `_score`, guarded by an `if False` that made the copy unconditional -- B-13).
    The app's JS `scoreMetric(value, lo, hi)` is the port of exactly this."""
    if lo <= value <= hi:
        return 1.0
    span = hi - lo if hi > lo else 1.0
    dist = (lo - value) if value < lo else (value - hi)
    return max(0.0, 1.0 - dist / span)


def score_metric(name, value):
    lo, hi = TARGETS[name]
    return score_band(value, lo, hi)


def load_external_prior(path):
    """Load an external chord prior JSON (e.g. data/chord_prior_2020s.json,
    built by scripts/build_chord_prior.py) for use in place of CHORD_PRIOR.
    Accepts either the build_chord_prior.py output format (a dict with a
    "unigram" sub-dict, plus "_meta"/"bigram"/etc.) or a plain flat
    {label: probability} dict."""
    with open(path) as fh:
        data = json.load(fh)
    if isinstance(data, dict) and "unigram" in data:
        return data["unigram"]
    return data


# ---------------------------------------------------------------------------
def analyze(path, melody_track=None, prior=None):
    pm = pretty_midi.PrettyMIDI(path)
    duration = pm.get_end_time()
    tonic, mode = detect_key(pm)
    mel_inst = pick_melody_track(pm, melody_track)
    if mel_inst is None:
        raise SystemExit("No suitable melody track found (need a non-drum track with >=8 notes).")

    m, mono = melody_metrics(mel_inst)
    tempi = pm.get_tempo_changes()[1]
    r = {
        "syncopation_index": syncopation_index(pm, mono),
        "tempo_bpm": float(np.median(tempi)) if len(tempi) else 0,
        "onset_density": len(mono) / duration if duration else 0,
    }
    chord_segments = load_chord_ground_truth(path)
    h, chord_labels = chord_metrics(pm, tonic, mode, prior=prior, segments=chord_segments)
    s = hook_metrics(mono, duration)
    s["duration_s"] = duration
    d = drum_metrics(pm)
    section_labels = load_section_labels(path)
    dyn = dynamics_metrics(pm, mono, section_labels)

    metrics = {**m, **r, **h, **s, **d, **dyn}
    scores = {k: score_metric(k, metrics[k]) for k in TARGETS if k in metrics}
    # Weighted mean over whichever WEIGHTS keys the active TARGETS dict
    # actually scored -- NOT a flat sum(WEIGHTS[k]*scores[k] for k in WEIGHTS).
    # TARGETS gets swapped at call time by compose_vN.py's full_score()
    # (e.g. hitmetrics.TARGETS = targets.TARGETS), and an older target file may
    # predate metrics added here -- a flat sum over the module's own WEIGHTS
    # would KeyError on those missing keys. Renormalizing by the weight actually
    # used keeps composite meaningfully on a 0-1 scale (1.0 = every metric THAT
    # DICT DEFINES scored 1.0) regardless of which target subset is active.
    #
    # `k in WEIGHTS` is also what keeps CONSTRAINTS out of the composite. They
    # carry a band (so they are in TARGETS and do get a score, which is worth
    # seeing) but no weight, so they cannot contribute -- see METRIC_ROLE.
    used_weight = sum(WEIGHTS[k] for k in scores if k in WEIGHTS)
    composite = (sum(WEIGHTS[k] * scores[k] for k in scores if k in WEIGHTS) / used_weight
                 if used_weight else 0.0)

    # Constraint violations are reported SEPARATELY and never averaged into the
    # composite. A composite is a trade-off; a constraint is not tradeable. An
    # unsingable melody is not redeemed by good syncopation, so a violation has
    # to be visible as a violation rather than as a slightly lower number.
    violations = {
        k: {"value": metrics[k], "allowed": CONSTRAINTS[k],
            "why": TARGET_META.get(k, {}).get("note", "")}
        for k in CONSTRAINTS
        if k in metrics and not (CONSTRAINTS[k][0] <= metrics[k] <= CONSTRAINTS[k][1])
    }

    return {
        "file": path,
        "detected_key": f"{pretty_midi.note_number_to_name(tonic + 60)[:-1]} {mode}",
        "melody_track": mel_inst.name or f"program {mel_inst.program}",
        "chord_sequence": chord_labels,
        "metrics": metrics,
        "scores": scores,
        "composite_score": round(composite, 3),
        "constraint_violations": violations,
        "constraints_ok": not violations,
    }


def report(res):
    print(f"\n=== {res['file']} ===")
    print(f"Key: {res['detected_key']}   Melody track: {res['melody_track']}")
    print(f"Chords (per bar): {' '.join(res['chord_sequence'][:16])}"
          + (" ..." if len(res['chord_sequence']) > 16 else ""))
    # Printed in three blocks, one per METRIC_ROLE, because they mean different
    # things and a single undifferentiated table is what let a free point hide
    # among real measurements for as long as it did.
    print(f"\n{'metric':30} {'value':>10} {'target':>14} {'score':>6}")
    print("-" * 64)
    for k in TARGETS:
        if METRIC_ROLE.get(k) != "scored":
            continue
        if k not in res["metrics"]:
            # Legitimately omitted, not an error -- e.g. dynamics_metrics()
            # skips its keys entirely for constant-velocity MIDI (true of every
            # file this project has generated so far). Matches analyze()'s own
            # `for k in TARGETS if k in metrics` scoring guard.
            print(f"{k:30} {'(n/a)':>10} {f'{TARGETS[k][0]}-{TARGETS[k][1]}':>14} "
                  f"{'--':>6}  <- not computed for this file")
            continue
        v = res["metrics"][k]
        lo, hi = TARGETS[k]
        vs = f"{v:.2f}" if isinstance(v, float) else str(v)
        flag = "" if res["scores"][k] >= 0.999 else ("  <- LOW" if v < lo else "  <- HIGH")
        print(f"{k:30} {vs:>10} {f'{lo}-{hi}':>14} {res['scores'][k]:>6.2f}{flag}")
    print("-" * 64)
    print(f"COMPOSITE SCORE: {res['composite_score']}  "
          f"(1.0 = all scored metrics in target range)")

    present = [k for k in CONSTRAINTS if k in res["metrics"]]
    if present:
        print(f"\nCONSTRAINTS (validity, not style -- never in the composite)")
        for k in present:
            v = res["metrics"][k]
            bad = k in res.get("constraint_violations", {})
            lo, hi = CONSTRAINTS[k]
            req = f"{lo}" if lo == hi else f"{lo}-{hi}"
            print(f"  {'FAIL' if bad else 'ok  '}  {k:28} {v:>8.3f}  (must be {req})"
                  + (f"  <- {TARGET_META.get(k, {}).get('note', '')}" if bad else ""))
        if not res.get("constraints_ok", True):
            print("  A constraint failure is not a lower score -- the output is "
                  "invalid regardless of composite.")

    rep = [k for k in REPORTED if k in res["metrics"]]
    if rep:
        print(f"\nREPORTED (not scored -- the evidence cannot support a band)")
        for k in rep:
            v = res["metrics"][k]
            vs = f"{v:.2f}" if isinstance(v, float) else str(v)
            print(f"  {k:30} {vs:>10}   {REPORTED[k]}")

    asp = [k for k in ASPIRATIONAL if k in res["metrics"]]
    if asp:
        print(f"\nASPIRATIONAL (not scored -- the generator cannot produce this "
              f"dimension; band shown is the target a future layer would aim at)")
        for k in asp:
            v = res["metrics"][k]
            vs = f"{v:.2f}" if isinstance(v, float) else str(v)
            lo, hi = ASPIRATIONAL[k]
            print(f"  {k:30} {vs:>10} {f'{lo}-{hi}':>14}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("midi", nargs="+")
    ap.add_argument("--melody-track", type=int, default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--prior", default=None,
                     help="Path to an external chord-prior JSON (e.g. "
                          "data/chord_prior_2020s.json) to use in place of the "
                          "default CHORD_PRIOR for mean_chord_surprise. Default "
                          "(omitted): CHORD_PRIOR itself, which is already "
                          "data/chord_prior_2020s.json's empirical prior if that "
                          "file is present, else the hand-guessed fallback.")
    ap.add_argument("--targets", default=None,
                     help="Name of a targets_vN module (e.g. targets_v8) to score "
                          "against, mirroring what compose_vN.py's full_score() "
                          "does internally by swapping hitmetrics.TARGETS at call "
                          "time. Default (omitted): this module's own built-in "
                          "TARGETS dict, an older/generic preset that is NOT the "
                          "same as any targets_vN.py file -- bare `python "
                          "hitmetrics.py some.mid` scores against that built-in "
                          "preset, not targets_v7/v8, which is a real footgun (see "
                          "the track_v7.mid CLI-vs-full_score() discrepancy this "
                          "flag was added to close). Pass --targets targets_v8 "
                          "(or targets_v7) to score against the project's actual "
                          "current corpus/literature targets instead.")
    args = ap.parse_args()
    if args.targets:
        TARGETS = __import__(args.targets).TARGETS
    external_prior = load_external_prior(args.prior) if args.prior else None
    results = []
    for f in args.midi:
        res = analyze(f, args.melody_track, prior=external_prior)
        report(res)
        results.append(res)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(results, fh, indent=2)
        print(f"\nJSON written to {args.json}")
