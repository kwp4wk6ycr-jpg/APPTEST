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
from collections import Counter, defaultdict

import numpy as np
import pretty_midi

# ---------------------------------------------------------------------------
# Target ranges (edit these as you re-derive norms from your own corpus)
# ---------------------------------------------------------------------------
TARGETS = {
    # melody
    "pct_stepwise_or_repeat":  (0.75, 0.92),   # share of intervals <= 2 semitones
    "pct_repeated_notes":      (0.15, 0.45),   # unison intervals (repetition figure)
    "pitch_range_semitones":   (7, 14),        # ~octave, singable
    "mean_abs_interval":       (1.2, 2.6),     # semitones
    "leap_anomaly_count":      (1, 4),         # distinct leaps >= 5 semitones (the "one anomaly")
    "arch_score":              (0.3, 1.0),     # phrase rise-then-fall tendency, -1..1
    "pct_articulate_notes":    (0.85, 1.0),    # LITERATURE-DEFAULT/REASONED, NOT
    # corpus-derived. Verified via targets_v10.py's build_targets() pipeline: every
    # one of the 30 validated_midis/ corpus songs scores exactly 1.0 (hookpad_to_midi.py
    # writes clean, fully-sustained note durations, so the corpus has zero examples of
    # the click/truncation failure mode this metric exists to catch) -- a degenerate,
    # zero-variance sample that can't yield a real CI band, so build_targets() leaves
    # this key at its TARGETS default rather than manufacturing a fake band from an
    # all-1.0 corpus. (0.85, 1.0) is a reasoned placeholder: real melodies should clear
    # a 60ms click floor on nearly every note, with slack for legitimately fast passages.
    # rhythm
    "syncopation_index":       (0.15, 0.45),   # normalized LHL-style, medium = peak of inverted U
    "tempo_bpm":               (88, 126),      # union of trap and dance-pop chart clusters
    "onset_density":           (1.5, 5.0),     # melody onsets per second
    # harmony
    "mean_chord_surprise":     (2.2, 4.5),     # bits, vs corpus chord distribution
    "n_unique_chords":         (3, 6),         # loop-based harmony
    "chromatic_chord_share":   (0.0, 0.3),     # corpus-derived (targets_v10.py,
    # n=30 full-song, prec=1.47) AFTER fixing chord_metrics() to use the
    # already-detected `mode` when deciding what counts as diatonic. Previously
    # chromatic_chord_share was computed against DIATONIC_MAJOR only, so every
    # minor-key song's OWN tonic-relative diatonic chords (i, iv, v, bIII,
    # bVI, bVII) were counted as "chromatic" -- this made the metric a near-
    # binary major/minor detector (holdout: major-key mean 0.055, minor-key
    # mean 0.907) rather than a measure of chromaticism, which is why its
    # band had collapsed to the full (0.0, 1.0) unit interval. With the
    # mode-aware fix the holdout distribution is genuinely concentrated near
    # 0 (real hit songs are mostly diatonic) with a real, informative tail
    # out to ~0.9 for songs that do borrow -- see reports/holdout_validation.md.
    # structure
    "time_to_first_hook_s":    (0.0, 15.0),
    "hook_occurrences":        (3, 99),
    "duration_s":              (150, 200),     # 2:30 - 3:20
    # drums -- LITERATURE/CONVENTION, NOT corpus-derived. Hooktheory has no
    # drum data; these come from general pop/EDM production convention, not
    # a specific study or the validated_midis/ corpus. See drum_metrics()'s
    # docstring and README.md's "Known issues" for full rationale.
    "kicks_per_bar":           (2, 4),         # backbeat-simple (2/bar) through four-on-floor (4/bar)
    "snare_backbeat_score":    (0.90, 1.0),    # near-universal backbeat placement (beats 2 & 4) in pop
    "hihat_regularity":        (0.85, 1.0),    # consistent straight subdivision
    "drum_syncopation_index":  (0.0, 0.15),    # rhythm-section backbone is much less syncopated than melody
    # dynamics (velocity) -- LITERATURE-ONLY, NOT corpus-derived, added
    # targets_v8. Same structural blocker as the drum block above: the
    # Hooktheory Theorytab corpus has no velocity field at all, and
    # hookpad_to_midi.py writes constant per-track velocities for every
    # corpus MIDI, so there is nothing to recalibrate from. Values here are
    # copied verbatim from targets_v8.py / targets_v8_dynamics.py (see that
    # file for full citations); dynamics_metrics() OMITS these keys entirely
    # for constant/near-constant-velocity MIDI (true of every corpus and
    # compose_v3-v7.py file as of v8), so in practice these targets are
    # inert no-ops against every MIDI this project has generated so far --
    # they only activate once a file carries real, varied velocity data.
    "downbeat_vs_weakbeat_velocity_delta": (3, 8),     # literature (KTH rules, converted to velocity units)
    "metrical_accent_consistency":         (0.6, 1.0), # literature/convention
    "phrase_velocity_arc_range":           (8, 20),    # literature/convention (Todd phrase-arch model + KTH phrase rule)
    "phrase_arc_prevalence":               (0.5, 0.9), # literature/convention
    "melody_velocity_range_full_track":    (35, 100),  # literature/convention (production/mixing convention, e.g. Izhaki)
    "melody_velocity_std_dev":             (8, 18),    # literature/convention
    "chorus_vs_verse_velocity_delta":      (5, 15),    # literature/convention (chorus-is-louder convention)
    "final_chorus_velocity_lift":          (5, 12),    # convention (weakest-grounded: no cited number for the magnitude)
}

# Weights sum to 1.0 (composite == 1.0 iff every metric scores 1.0). Adding
# the 4 drum metrics (.03 each = .12 total, reflecting their lower
# literature/convention confidence vs. the corpus-hooktheory metrics above)
# scaled every pre-existing weight by 0.88 to keep the sum exact, rather
# than just appending and letting the total drift past 1.0.

# 2026-07: added pct_articulate_notes (the duration-audibility metric --
# see ARTICULATE_DURATION_FLOOR_S -- fixing melody_metrics()'s blindness to
# note duration, where 67/392 sub-50ms click notes in a prior v8 export
# moved the composite by exactly 0.0). Weighted at .025 (modest -- one
# metric among 28 shouldn't dominate), and rather than just appending it
# and letting the sum drift past 1.0, every pre-existing weight below was
# rescaled by (1 - .025) = .975 -- the same rescale-don't-just-append
# technique the drum and dynamics blocks' own comments document using when
# THEY were added.
WEIGHTS = {  # contribution of each metric to composite (sums to 1.0)
    "pct_stepwise_or_repeat": 0.0525096, "pct_repeated_notes": 0.0328185,
    "pitch_range_semitones": 0.0328185, "mean_abs_interval": 0.0328185,
    "leap_anomaly_count": 0.0393822, "arch_score": 0.0393822,
    "pct_articulate_notes": 0.025,
    "syncopation_index": 0.0918918, "tempo_bpm": 0.0328185, "onset_density": 0.0262548,
    "mean_chord_surprise": 0.065637, "n_unique_chords": 0.0328185,
    "chromatic_chord_share": 0.0328185,
    "time_to_first_hook_s": 0.065637, "hook_occurrences": 0.0525096, "duration_s": 0.0262548,
    "kicks_per_bar": 0.02237625, "snare_backbeat_score": 0.02237625,
    "hihat_regularity": 0.02237625, "drum_syncopation_index": 0.02237625,
    # dynamics (velocity) -- added targets_v8, all literature-only (no
    # corpus, same as drums above). Weighted using the SAME per-metric
    # scale drums already established for literature/convention metrics
    # (.03 pre-rescale each), with two departures: the one target tagged
    # plain "literature" (a specific cited % figure, not just a documented
    # convention) gets a modest bump, and final_chorus_velocity_lift --
    # explicitly flagged in targets_v8_dynamics.py as the WEAKEST-grounded
    # target in the whole file (no source quantifies the magnitude at all,
    # not even as a convention) -- gets weighted lowest of all 27 metrics.
    # Adding these 8 (.235 pre-rescale total) and rescaling the pre-existing
    # 19 by 0.765 to keep the sum at exactly 1.0 is the same
    # rescale-don't-just-append technique the drum block's own comment
    # documents using when IT was added.
    "downbeat_vs_weakbeat_velocity_delta": 0.039,   # literature (KTH rules) -- bumped above the .03 convention baseline
    "metrical_accent_consistency": 0.02925,
    "phrase_velocity_arc_range": 0.02925,
    "phrase_arc_prevalence": 0.02925,
    "melody_velocity_range_full_track": 0.02925,
    "melody_velocity_std_dev": 0.02925,
    "chorus_vs_verse_velocity_delta": 0.02925,
    "final_chorus_velocity_lift": 0.014625,           # weakest-grounded target in the file -- lowest weight of all 28
}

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
# literature/hand-guessed defaults wherever real data exists (see targets_v6.py,
# the QC-gate fix in reports/targets_v6_diff.md); a hand-guessed chord prior
# was the one place still defaulting to a guess despite a validated empirical
# alternative sitting unused on disk. Falls back to the hand-guessed dict only
# if the file is missing (e.g. a fresh clone before running build_chord_prior.py).
def _load_default_chord_prior():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "chord_prior_2020s.json")
    try:
        with open(path) as fh:
            data = json.load(fh)
        return data["unigram"] if isinstance(data, dict) and "unigram" in data else data
    except (OSError, json.JSONDecodeError, KeyError):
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
        "pct_stepwise_or_repeat": float(np.mean(absiv <= 2)) if len(ivs) else 0,
        "pct_repeated_notes": float(np.mean(absiv == 0)) if len(ivs) else 0,
        "pitch_range_semitones": int(pitches.max() - pitches.min()) if len(pitches) else 0,
        "mean_abs_interval": float(absiv.mean()) if len(ivs) else 0,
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
        "leap_anomaly_count": len(set(int(v) for v in absiv if v >= 5)),
        # pct of melody notes (post monophonic-reduction, same denominator as
        # n_melody_notes) whose sounding duration clears the audibility floor
        # -- see ARTICULATE_DURATION_FLOOR_S above for the threshold rationale.
        "pct_articulate_notes": float(np.mean([(n.end - n.start) >= ARTICULATE_DURATION_FLOOR_S for n in mono])) if mono else 0.0,
    }
    # arch score: split melody into phrases at gaps > 1s; for each phrase,
    # +1 if first half net-rises and second half net-falls (arch), -1 if
    # inverse (valley), 0 otherwise. Each half's trend is a least-squares
    # slope over ALL notes in that half, not just its two endpoints -- the
    # previous version compared only seg[0]/seg[mid]/seg[-1], so a genuine
    # rise-dip-rise-fall (W-shaped) phrase could score identically to a
    # smooth single arch as long as its first, middle, and last notes
    # happened to land right. A regression slope is still a coarse
    # two-segment view (it won't distinguish a clean arch from a W by
    # SHAPE), but it correctly reflects the phrase's actual NET trend across
    # every note in each half, not just three of them. ARCH_SLOPE_EPS
    # treats near-flat halves as neutral rather than letting single-semitone
    # noise flip the sign.
    ARCH_SLOPE_EPS = 0.15  # semitones/note; below this, a half counts as flat
    phrase_scores, start = [], 0
    gaps = np.where(np.diff(onsets) > 1.0)[0]
    bounds = list(gaps + 1) + [len(mono)]
    for b in bounds:
        seg = pitches[start:b]
        if len(seg) >= 4:
            mid = len(seg) // 2
            first, second = seg[:mid], seg[mid:]
            slope1 = np.polyfit(np.arange(len(first)), first, 1)[0] if len(first) >= 2 else (first[-1] - first[0])
            slope2 = np.polyfit(np.arange(len(second)), second, 1)[0] if len(second) >= 2 else (second[-1] - second[0])
            if slope1 > ARCH_SLOPE_EPS and slope2 < -ARCH_SLOPE_EPS:
                phrase_scores.append(1)
            elif slope1 < -ARCH_SLOPE_EPS and slope2 > ARCH_SLOPE_EPS:
                phrase_scores.append(-1)
            else:
                phrase_scores.append(0)
        start = b
    out["arch_score"] = float(np.mean(phrase_scores)) if phrase_scores else 0.0
    return out, mono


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

    # snare_backbeat_score: velocity-weighted fraction of snare onsets landing
    # on beat 2 or 4 (within a sixteenth-note tolerance) of their bar. Weighting
    # by velocity means loud on-the-beat hits count fully while quiet ghost
    # notes (idiomatic feel-fills between the backbeat) barely move the score,
    # instead of every onset -- ghost note or not -- counting as a full hit/miss.
    if snares and len(beats) > 1:
        t0 = beats[0]
        on_backbeat = 0.0
        total_weight = 0.0
        for n in snares:
            beat_pos = (n.start - t0) / beat_len
            frac_in_bar = beat_pos % 4.0
            w = max(float(n.velocity), 1.0)
            total_weight += w
            if min(abs(frac_in_bar - 1.0), abs(frac_in_bar - 3.0)) < 0.25:
                on_backbeat += w
        snare_backbeat_score = on_backbeat / total_weight if total_weight else 0.0
    else:
        snare_backbeat_score = 0.0

    # hihat_regularity: consecutive hi-hat intervals scored against their
    # relative deviation from the median interval, with a smooth (not
    # binary) falloff. A deviation band of ~15% of the median interval is
    # used as the falloff scale -- realistic humanization (a few ms of
    # jitter on a ~150-250ms 8th/16th-note grid) sits well inside that band
    # and still scores highly without saturating at a perfect 1.0, while a
    # genuinely sloppy/irregular pattern (deviations on the order of the
    # interval itself) drops toward 0. This replaces a prior hard threshold
    # that was ~5 standard deviations wider than real humanization, which
    # gave a dead, robotic metronome the exact same 1.00 score as a
    # humanized performance.
    if len(hats) > 2:
        intervals = np.diff(hats)
        med = np.median(intervals)
        if med > 0:
            rel_dev = np.abs(intervals - med) / med
            hihat_regularity = float(np.mean(np.clip(1.0 - rel_dev / 0.15, 0.0, 1.0)))
        else:
            hihat_regularity = 0.0
    else:
        hihat_regularity = 0.0

    drum_syncopation_index = _syncopation_from_onsets(
        pm, [n.start for n in kicks] + [n.start for n in snares])

    return {"kicks_per_bar": float(kicks_per_bar),
            "snare_backbeat_score": float(snare_backbeat_score),
            "hihat_regularity": float(hihat_regularity),
            "drum_syncopation_index": float(drum_syncopation_index)}


# ---------------------------------------------------------------------------
# Dynamics/velocity metrics -- scored against targets_v8_dynamics.py's
# DYNAMICS_TARGETS (NOT yet wired into this module's own TARGETS/WEIGHTS --
# that's an explicitly later phase, see targets_v8_dynamics.py's docstring).
# These keys are simply absent from this file's TARGETS dict for now, so
# analyze()'s `scores = {k: ... for k in TARGETS if k in metrics}` loop
# never looks them up and they cannot affect used_weight/composite -- no
# extra guard needed here to keep them out of scoring, only to keep them
# out of `metrics` when they aren't actually measurable (see below).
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
    shape, n=5). Returns first-occurrence time and occurrence count."""
    if len(mono) < 8:
        return {"time_to_first_hook_s": duration, "hook_occurrences": 0}
    ivs = [mono[i + 1].pitch - mono[i].pitch for i in range(len(mono) - 1)]
    iois = [round((mono[i + 1].start - mono[i].start) * 4) / 4
            for i in range(len(mono) - 1)]
    n = 5
    grams = defaultdict(list)
    for i in range(len(ivs) - n + 1):
        key = tuple(zip(ivs[i:i + n], iois[i:i + n]))
        grams[key].append(mono[i].start)
    if not grams:
        return {"time_to_first_hook_s": duration, "hook_occurrences": 0}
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
    return {"time_to_first_hook_s": float(occ[0]), "hook_occurrences": len(occ)}


def score_metric(name, value):
    lo, hi = TARGETS[name]
    if lo <= value <= hi:
        return 1.0
    span = hi - lo if hi > lo else 1.0
    dist = (lo - value) if value < lo else (value - hi)
    return max(0.0, 1.0 - dist / span)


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
    # TARGETS gets swapped at call time by compose_v4/v5/v6.py's full_score()
    # (e.g. hitmetrics.TARGETS = targets_v5.TARGETS), and older target files
    # like targets_v5.py predate the 4 drum metrics added here -- a flat sum
    # over the module's own WEIGHTS would KeyError on those missing keys.
    # Renormalizing by the weight actually used keeps composite meaningfully
    # on a 0-1 scale (1.0 = every metric THAT DICT DEFINES scored 1.0)
    # regardless of which target file's metric subset is active.
    used_weight = sum(WEIGHTS[k] for k in scores if k in WEIGHTS)
    composite = (sum(WEIGHTS[k] * scores[k] for k in scores if k in WEIGHTS) / used_weight
                 if used_weight else 0.0)

    return {
        "file": path,
        "detected_key": f"{pretty_midi.note_number_to_name(tonic + 60)[:-1]} {mode}",
        "melody_track": mel_inst.name or f"program {mel_inst.program}",
        "chord_sequence": chord_labels,
        "metrics": metrics,
        "scores": scores,
        "composite_score": round(composite, 3),
    }


def report(res):
    print(f"\n=== {res['file']} ===")
    print(f"Key: {res['detected_key']}   Melody track: {res['melody_track']}")
    print(f"Chords (per bar): {' '.join(res['chord_sequence'][:16])}"
          + (" ..." if len(res['chord_sequence']) > 16 else ""))
    print(f"\n{'metric':26} {'value':>10} {'target':>14} {'score':>6}")
    print("-" * 60)
    for k in TARGETS:
        if k not in res["metrics"]:
            # Legitimately omitted, not an error -- e.g. dynamics_metrics()
            # (targets_v8) skips its keys entirely for constant/near-constant
            # velocity MIDI (true of every file this project has generated
            # so far). Matches analyze()'s own `for k in TARGETS if k in
            # metrics` scoring guard.
            print(f"{k:26} {'(n/a)':>10} {f'{TARGETS[k][0]}-{TARGETS[k][1]}':>14} {'--':>6}  <- not computed for this file")
            continue
        v = res["metrics"][k]
        lo, hi = TARGETS[k]
        vs = f"{v:.2f}" if isinstance(v, float) else str(v)
        flag = "" if res["scores"][k] >= 0.999 else ("  <- LOW" if v < lo else "  <- HIGH")
        print(f"{k:26} {vs:>10} {f'{lo}-{hi}':>14} {res['scores'][k]:>6.2f}{flag}")
    print("-" * 60)
    print(f"COMPOSITE SCORE: {res['composite_score']}  (1.0 = all metrics in target range)")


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
