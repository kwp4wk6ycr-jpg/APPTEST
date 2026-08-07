#!/usr/bin/env python3
"""
melody_gen.py -- generate a melody from corpus models, rhythm first.

ROADMAP Phase 3.2.  This is the first module in the project that WRITES notes
from measured corpus statistics rather than scoring notes someone typed into a
table.  legacy/compose_v8/v9.py contain hand-authored pitch lists (CHORUS_HOOK,
VERSE_A, ...); nothing here does.

WHY RHYTHM FIRST
    Both rhythm metrics -- onset_density and syncopation_index -- are functions
    of onset TIMES alone.  Neither can be changed by any later pitch decision.
    So they can be satisfied by CONSTRUCTION: sample onsets, measure the two
    quantities exactly as hitmetrics.py measures them, and only keep rhythms
    that already land in band.  Nothing downstream can spoil them, and the
    search in Phase 5 never has to spend a single evaluation on them.

    Three more bands come free the same way, because they are also
    onset/duration-only: dur_cv, mean_legato_ratio and pct_staccato.  Five of
    the 28 scored metrics are therefore structural rather than searched.  This
    is the anti-Goodhart argument in its strongest form: a metric that is
    satisfied by construction cannot be gamed, because there is no gradient
    left to climb.

    The one honest caveat: `onset_density` is notes per SECOND, so it depends
    on tempo.  A rhythm in band at 108 BPM is not in band at 70.  The sampler
    therefore takes bpm and converts; ONSETS_PER_BAR is derived, never assumed.

HOW ONSETS ARE CHOSEN (stage 1)
    Proposal: the corpus metrical histogram (rhythm_analysis.metrical_histogram
    over the QC corpus) gives P(onset at 16th-cell c) directly.  Cells are drawn
    without replacement per bar, so the marginal position statistics match the
    corpus by construction too.

    Selection: each proposal is scored by the PPM `ioi_class` viewpoint's
    log-likelihood.  The histogram knows WHERE onsets like to sit; it knows
    nothing about which SEQUENCES of gaps are idiomatic -- 16 onsets on all 16
    cells matches the histogram perfectly and sounds like a machine gun.  So
    propose from the histogram, select by the sequence model.  (The roadmap
    asked for "histogram + ioi_class viewpoint"; those are two different
    distributions over two different sample spaces, so combining them as a
    product would be arithmetic without meaning.  Proposal-and-select is the
    coherent reading and is what this does.)

HOW PITCHES ARE CHOSEN (stage 2)
    At each onset, in order:

      1. Three sd-linked PPM viewpoints (`sd`, `sd_x_chordfn`, `sd_x_metric`)
         each give a distribution over the 21 scale-degree outcomes, CONDITIONED
         on what is already known -- the chord sounding at this onset and the
         onset's metrical accent.  This is deliberately not
         ppm_surprisal.marginal_sd_distribution(), which sums over the whole
         closed alphabet including chord functions the chord rules out; that
         function exists for target-marginalisation, where the tag is genuinely
         unknown.  Here it is known, so conditioning beats marginalising.
      2. combine_sd_distributions() fuses them (entropy-weighted geometric
         mean -- the module's own documented combination, and the one entry
         point of the three that normalises).
      3. Each of the 21 outcomes is realised at EVERY register inside the
         allowed window, and each resulting pitch is weighted by the `interval`
         viewpoint's probability for the interval it would make from the
         previous note.  Register is thus a corpus decision, not a
         nearest-octave heuristic -- which matters, because a
         nearest-register-only rule caps every interval at 6 semitones and
         makes the leap_anomaly_count band (3-9 distinct leap sizes >= 5)
         unreachable in principle.
      4. HARD FILTERS mask candidates to zero.  Renormalise, sample.

    The filters are the point of Phase 3.2.  A soft penalty can always be
    outvoted by the rest of an objective; a mask cannot:

      pitch window       -- inside the target pitch_range band around a
                            measured tessitura centre. Enforced by CONSTRUCTION
                            in _candidate_pitches (out-of-window pitches are
                            never candidates), with the running-range filter
                            below keeping the actual span inside the band too.
      chord tone on beat  -- on a downbeat or strong beat the note must be a
                            chord tone UNLESS
                            nct_classify.resolution_options() offers it a legal
                            resolution.  This is the inversion the design doc
                            promised: the analyser decides what may be written,
                            before it is written.
      committed resolution-- and then the generator HOLDS ITSELF TO IT: the next
                            onset is masked to the resolving pitches.  Checking
                            only that a resolution exists is not enough -- the
                            free sample declines to take it about half the time,
                            measured: 45% of generated non-chord tones came back
                            'unresolved' before the commitment was added, and 0%
                            of strong-beat ones do after (85 of 85 across 8
                            seeds, verified by running classify() on the
                            generator's own output).
      gap fill            -- a leap must be followed by a step in the opposite
                            direction (the standard gap-fill expectation, and
                            the reason a corpus melody's leaps do not read as
                            errors).
      distinct-leap budget-- leap_anomaly_count counts DISTINCT leap sizes >= 5
                            semitones.  Its band therefore is a budget, and it
                            is spent at generation time: once the budget is
                            full, no new distinct size may be introduced.  The
                            founding thesis ("predictability x ONE calibrated
                            deviation") enforced structurally rather than
                            scored after the fact.

RECORD CONVENTION
    Output records use the 0-BASED bar/beatInBar convention -- the one
    norm_model.prepare_section_records() produces and therefore the one
    nct_classify.classify(), rhythm_analysis.* and
    ppm_surprisal.section_symbol_streams() all expect.  corpus_aligned.json on
    disk is 1-based; to_section_records() converts back for anything that wants
    the file convention.  Getting this backwards is silent: every downbeat
    lands at beatInBar -1 and accent_name() reads it as an offbeat.
"""
import argparse
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import targets
from nct_classify import (PHRASE_GAP_BEATS, accent_name, chord_pc_factors,
                          classify, _member_factor, note_pitch)
from ppm_surprisal import (OUTCOMES, START_SYMBOL, _nearest_duration_class,
                           combine_sd_distributions, load_model, symbol_prob)
from rhythm_analysis import load_corpus_sections, meter_grid, rhythm_norms

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# Constants, and where each number comes from
# ---------------------------------------------------------------------------
GRID_CELLS_PER_BAR = 16
# One 4/4 bar of 16ths -- the same grid hitmetrics._LHL_W16 scores against.
# meter_grid() derives it for other meters; the LHL template is 4/4-only and
# generalising it is ROADMAP Phase 4's job, so sample_rhythm() refuses meters
# it cannot score honestly rather than scoring them wrongly.

LHL_W16 = [4, 0, 1, 0, 2, 0, 1, 0, 3, 0, 1, 0, 2, 0, 1, 0]
# Verbatim hitmetrics._LHL_W16. Duplicated rather than imported because
# hitmetrics imports pretty_midi and numpy, and the rhythm sampler must run
# without an audio stack; test_melody_gen asserts the two lists are identical,
# so the copy cannot rot.

LEAP_MIN_SEMITONES = 5
# hitmetrics.melody_metrics()'s own threshold for leap_anomaly_count.

STEP_MAX_SEMITONES = 2
# nct_classify.STEP_MAX_SEMITONES, restated for the gap-fill filter.

TESSITURA_CENTRE_SEMITONES = -1.66
# MEASURED: mean tonic-relative semitone over all 5154 QC-corpus melody notes
# (median exactly 0.0 -- the tonic; p5/p95 = -12/+9). Pop toplines sit centred
# just under the tonic, spanning roughly the octave below to the sixth above.
# Not a preference; recompute it with --measure-tessitura if the corpus changes.

STACCATO_LEGATO_RATIO = 0.5
# hitmetrics.STACCATO_LEGATO_RATIO: the pct_staccato threshold.

ARTICULATE_FLOOR_MARGIN_S = 0.001
# 1 ms of headroom over the floor. pct_articulate_notes tests `>= 0.06`, and
# writing a duration of exactly 0.06 s fails that test whenever the
# cells -> beats -> seconds round trip lands a hair low. Measured: without this
# margin 2 of 8 seeds violated the constraint on a single note each.

ARTICULATE_DURATION_FLOOR_S = 0.06
# hitmetrics.ARTICULATE_DURATION_FLOOR_S. pct_articulate_notes is a CONSTRAINT
# (band (1, 1)), so this is a hard floor on every written duration, not a
# preference. Restated here for the same reason LHL_W16 is; the test asserts
# both copies match hitmetrics.

WRITE_DURATION_FLOOR_S = 0.0938
# MEASURED: corpus p0 (shortest note anywhere) over all 6582 QC-corpus melody
# notes in data/validated_midis, via hitmetrics.pick_melody_track +
# melody_metrics (measured 2026-08-05): shortest note 0.09375 s; 4 notes
# (0.06%) under 0.10 s; 0 notes under 0.06 s. This is what the CORPUS does.
# ARTICULATE_DURATION_FLOOR_S above is a different quantity: it is what the
# pct_articulate_notes METRIC rejects, i.e. the pass/fail threshold, not a
# description of corpus practice. The generator was clamping every written
# duration up to ARTICULATE_DURATION_FLOOR_S, which sits it exactly on the
# gate the metric checks instead of anywhere near what real melodies do.
# ARTICULATE_DURATION_FLOOR_S must never again be used as a write floor --
# use WRITE_DURATION_FLOOR_S for that; ARTICULATE_DURATION_FLOOR_S remains
# only as the metric's own constraint value, folded in via
# WRITE_DURATION_FLOOR_CELLS_AT so the constraint is still guaranteed.

STACCATO_WRITE_RATIO = 0.35
# What a note the generator decides to clip actually gets. Comfortably below
# the 0.5 threshold so float noise cannot flip its classification, and well
# above the 60 ms audibility floor pct_articulate_notes enforces at any sane
# tempo/IOI.

SAMPLING_TEMPERATURE = 1.5
# CALIBRATED, not chosen. The three sd-linked viewpoints are fused by an
# entropy-weighted GEOMETRIC MEAN, which is sharper than any one of them, so
# sampling from it at T=1.0 is effectively low-temperature: measured phrase
# baseline IC came out at 1.66 bits against a corpus band of [2.11, 3.25] --
# every generated melody was more predictable than the corpus is. Sweeping T
# against ic_profile's measured baseline band over 24 seeds:
#
#   T     median baseline   baseline in band   median profile cost
#   1.00        1.661            3/25                0.578
#   1.30        1.888           10/25                0.632
#   1.50        2.300           28/49                0.369   <- argmin
#   1.75        2.373           36/49                0.643
#   1.90        2.433           31/49                0.814
#
# 1.50 minimises the profile cost. Higher T puts more phrase baselines inside
# the band but overshoots on the other profile terms and costs melodic-band
# compliance (mean_abs_interval and the leap budget both degrade), which is the
# real trade-off this project exists to manage -- so the temperature is set by
# the IC target and the melodic bands are handled by generate_best's gate.

RHYTHM_PROPOSALS = 96
# Proposals per generate() call, ranked by ioi_class log-likelihood. Enough
# that the selected rhythm is a genuine argmax rather than a lucky first draw;
# small enough that generation stays interactive.

RHYTHM_MAX_DRAWS = 4000
# Hard cap on rejection draws before giving up. Reaching it is reported, never
# silently worked around: an unreachable band is information about the bands.

PICKUP_CELLS_DEFAULT = 4
# One beat of 16ths. The corpus's pickups start a median of one beat before the
# downbeat they lead to (first-note positions cluster at beat 3, 3.25, 3.5,
# 3.75 of the pickup bar), so one beat of room is what they use.

PICKUP_MAX_ONSETS = 3
# An anacrusis is one to three notes. More than that and it stops reading as an
# upbeat and starts reading as a first bar that happens to be back-loaded.

CADENCE_FLOOR = 0.02
# Added to every degree's corpus landing share before the cadence weight is
# applied, so a degree the corpus never lands on in a small sample stays
# possible. At the measured shares (max 0.457) this floor is 4% of the largest
# weight -- enough to keep a zero reachable, small enough not to flatten the
# distribution it is protecting.

CADENCE_STRENGTH = 1.0
# Exponent on the cadence weight; 1.0 is a plain product of experts. MEASURED as
# the argmin of total-variation distance from the corpus landing distribution --
# 2.0 and 3.0 are both worse, for the reason set out at the application site in
# sample_pitches(). `compose.py --measure-cadence 16` reproduces the on/off
# comparison (TVD 0.251 -> 0.147).

PHRASE_BARS_DEFAULT = 4
MOTIF_DEFAULT = True
# Within-phrase rhythmic motif reuse (DECISIONS 13.22): each bar of a phrase
# restates the onset pattern of the phrase's first bar. Pop melodies repeat a
# rhythmic cell; sampling every bar fresh made the generator use ~11 distinct
# note-lengths per clip against the corpus's ~4. On by default; the seam it
# once broke (a phrase-by-phrase beam call diverging from an un-split one) was a
# fallback-iv bug, fixed separately, so a motif rhythm is now seam-transparent.
# 4-bar phrases. The corpus's own median phrase is 12-16 notes, and at the
# measured onset density that is roughly 4 bars. The full form grammar (2/4-bar
# antecedent/consequent units, an explicit repetition scheme) is ROADMAP 4.1;
# this is the minimum Phase 3.4 needs to exist at all, because an IC PROFILE
# over one 47-note "phrase" is not a profile. Measured before this was added:
# every generated melody segmented into exactly one phrase.

ARCH_PHRASE_GAP_S = 1.0
# hitmetrics.melody_metrics()'s arch_score splits phrases at onset gaps > 1.0
# SECOND, while nct_classify/ic_profile split at >= 1.0 BEAT. Those disagree at
# any tempo above 60 BPM, so the rest is sized to satisfy BOTH -- otherwise the
# melody has phrases for one half of the project and not the other, and
# arch_score keeps scoring the whole line as a single arch.

MIN_ONSETS_PER_BAR = 1
FINAL_NOTE_IOI_CELLS = 4
# The last note has no following onset, so its duration has no IOI to scale.
# It gets one beat (4 cells), and -- per hitmetrics._articulation_metrics --
# it is excluded from mean_legato_ratio/pct_staccato anyway.


# ---------------------------------------------------------------------------
# Stage 1: rhythm
# ---------------------------------------------------------------------------
def lhl_index(cells, grid=GRID_CELLS_PER_BAR):
    """Normalised LHL syncopation over ABSOLUTE grid cells.

    Line-for-line the same computation as hitmetrics._syncopation_from_onsets:
    for each onset, find the next position of strictly greater metrical weight;
    if nothing sounds there and this position is not the maximum weight, charge
    (4 - w) / 4.  Index = charged events / onsets.

    hitmetrics gets its cells by quantising seconds; this gets them from the
    generator's own grid.  test_melody_gen renders generated rhythms to MIDI and
    asserts the two agree, which is the only thing that makes generating to this
    number meaningful."""
    onset_set = set(int(c) for c in cells)
    if not onset_set:
        return 0.0
    events = 0.0
    for pos in sorted(onset_set):
        w = LHL_W16[pos % grid]
        nxt = pos + 1
        for k in range(1, grid + 1):
            if LHL_W16[(pos + k) % grid] > w:
                nxt = pos + k
                break
        if nxt not in onset_set and w < 4:
            events += (4 - w) / 4.0
    return float(events / len(onset_set))


def onsets_per_bar_band(density_band, bpm, beats_per_bar):
    """Convert an onset_density band (notes per SECOND) into onsets per bar.

    onset_density = n_notes / duration_seconds, and one bar lasts
    beats_per_bar * 60 / bpm seconds.  This is the whole reason the sampler
    needs a tempo: the same rhythm is in band at one tempo and out at another.
    """
    bar_seconds = beats_per_bar * 60.0 / bpm
    lo, hi = density_band
    return lo * bar_seconds, hi * bar_seconds


def onset_prior(norms=None, grid=GRID_CELLS_PER_BAR):
    """P(onset at each within-bar 16th cell) from the QC corpus.

    Reads rhythm_analysis.rhythm_norms()'s histogram, which is exactly the
    corpus statistic the roadmap names.  Cells the corpus never uses keep a
    floor of one pseudo-count so the sampler cannot deadlock on a bar length it
    has no legal placement for -- a Laplace floor, the same convention
    norm_model.ALPHA uses, not an invented weight."""
    if norms is None:
        norms = rhythm_norms(load_corpus_sections())
    counts = list(norms["histogram16"]["counts"])
    if len(counts) != grid:
        raise ValueError(f"corpus histogram has {len(counts)} cells, "
                         f"sampler grid is {grid}")
    smoothed = [c + 1.0 for c in counts]
    z = sum(smoothed)
    return [x / z for x in smoothed]


def _sample_cells(rng, prior, k, grid, allowed=None):
    """k distinct cells drawn without replacement, weighted by `prior`.

    `allowed` restricts the draw to a subset of within-bar cells -- how the
    phrase rest is carved out of the last bar of each phrase."""
    remaining = list(range(grid)) if allowed is None else list(allowed)
    weights = list(prior)
    out = []
    for _ in range(min(k, grid)):
        total = sum(weights[c] for c in remaining)
        if total <= 0:
            out.append(rng.choice(remaining))
        else:
            x = rng.random() * total
            acc = 0.0
            pick = remaining[-1]
            for c in remaining:
                acc += weights[c]
                if x <= acc:
                    pick = c
                    break
            out.append(pick)
        remaining.remove(out[-1])
    return sorted(out)


def _iois_and_durations(cells, legato_ratio, staccato_flags, cell_seconds=None,
                        stop_cells=None):
    """(ioi_cells, dur_cells) per onset. The final note has no IOI.

    `cell_seconds` enforces pct_articulate_notes, which is a CONSTRAINT (must be
    exactly 1.0), not a band: no note may be shorter than
    ARTICULATE_DURATION_FLOOR_S. Clipping a 16th to 0.35 of its IOI at 108 BPM
    yields 49 ms, under the 60 ms floor -- the first version of this module
    violated the constraint on 1 note in 47 for exactly that reason. Passing
    cell_seconds=None skips the clamp and is only for callers that have no
    tempo (the pure-arithmetic tests).

    `stop_cells` (absolute cell each note must end by, one per onset) is how the
    phrase rests survive: a phrase-final note whose IOI spans the whole rest
    would otherwise be sustained straight through it and there would be no gap
    left to segment on."""
    iois, durs = [], []
    for i, c in enumerate(cells):
        ioi = (cells[i + 1] - c) if i + 1 < len(cells) else FINAL_NOTE_IOI_CELLS
        ratio = STACCATO_WRITE_RATIO if staccato_flags[i] else legato_ratio
        dur = max(ioi * ratio, ioi / GRID_CELLS_PER_BAR)
        if cell_seconds:
            dur = max(dur, WRITE_DURATION_FLOOR_CELLS_AT(cell_seconds))
        if stop_cells is not None:
            dur = min(dur, max(stop_cells[i] - c,
                               WRITE_DURATION_FLOOR_CELLS_AT(cell_seconds)
                               if cell_seconds else 1.0))
        iois.append(ioi)
        durs.append(dur)
    return iois, durs


def WRITE_DURATION_FLOOR_CELLS_AT(cell_seconds):
    """The corpus-derived write floor expressed in grid cells at this tempo,
    with the pct_articulate_notes metric constraint still guaranteed via a
    max() against ARTICULATE_DURATION_FLOOR_S (plus its margin) -- so even if
    WRITE_DURATION_FLOOR_S is later lowered below the metric's threshold, the
    written duration can never violate the constraint."""
    return max(WRITE_DURATION_FLOOR_S,
               ARTICULATE_DURATION_FLOOR_S + ARTICULATE_FLOOR_MARGIN_S) / cell_seconds


def articulation_of(cells, legato_ratio, staccato_flags, cell_seconds=None,
                    stop_cells=None):
    """(mean_legato_ratio, pct_staccato, dur_cv) for a rhythm, computed the way
    hitmetrics._articulation_metrics computes them: the ratio metrics over the
    len-1 transitions (the last note has no IOI to normalise against), dur_cv
    over all durations."""
    iois, durs = _iois_and_durations(cells, legato_ratio, staccato_flags,
                                     cell_seconds, stop_cells)
    ratios = [durs[i] / iois[i] for i in range(len(cells) - 1)]
    if not ratios:
        return None, None, None
    mean_ratio = sum(ratios) / len(ratios)
    pct_stac = sum(1 for r in ratios if r < STACCATO_LEGATO_RATIO) / len(ratios)
    mean_d = sum(durs) / len(durs)
    var = sum((d - mean_d) ** 2 for d in durs) / len(durs)
    return mean_ratio, pct_stac, (math.sqrt(var) / mean_d if mean_d else 0.0)


def _solve_legato_ratio(legato_band, staccato_share):
    """The non-staccato ratio that lands mean_legato_ratio on its band centre.

    mean = (1 - s) * L + s * STACCATO_WRITE_RATIO, so L follows by algebra.
    Solved rather than searched: there is exactly one answer and no reason to
    spend samples finding it."""
    target = (legato_band[0] + legato_band[1]) / 2.0
    s = staccato_share
    if s >= 1.0:
        return STACCATO_WRITE_RATIO
    return min(1.0, (target - s * STACCATO_WRITE_RATIO) / (1.0 - s))


def _ioi_loglik(model, cells, n_bars):
    """PPM ioi_class log-likelihood of a rhythm -- the selection score.

    Same symbol alphabet ppm_surprisal builds at training time: the first onset
    is START, every later onset is its gap from the previous one snapped to the
    nearest DURATION_CLASS, measured in BEATS (4 cells per beat)."""
    vp = model["viewpoints"]["ioi_class"]
    syms = [START_SYMBOL]
    for i in range(1, len(cells)):
        gap_beats = (cells[i] - cells[i - 1]) / 4.0
        syms.append(str(_nearest_duration_class(gap_beats)))
    total = 0.0
    for i, s in enumerate(syms):
        total += math.log2(max(symbol_prob(vp, syms[max(0, i - 4):i], s), 1e-12))
    return total / len(syms)


def sample_rhythm(rng, n_bars, bpm, model, meter=(4, 4), norms=None,
                  section=False, prior=None, phrase_bars=PHRASE_BARS_DEFAULT,
                  pickup_cells=0, motif=MOTIF_DEFAULT):
    """Sample onset cells for `n_bars`, in band on every onset-only metric.

    Returns {'cells': [...absolute cells...], 'durCells': [...],
             'legatoRatio': float, 'staccato': [bool], 'metrics': {...},
             'draws': int, 'proposals': int, 'repaired': bool}.

    `section=True` uses the per-section bands (SECTION_TARGETS) rather than the
    whole-track ones -- a 4-bar phrase is not a 3-minute track and the corpus
    measured them separately.

    `pickup_cells` > 0 makes bar 0 an ANACRUSIS: onsets may fall only in its
    last `pickup_cells` cells, and bar 1 cell 0 is forced to carry one, so the
    upbeat actually arrives somewhere. That second half is what distinguishes a
    pickup from a section that merely starts late -- MEASURED in the corpus,
    where 13.1% of sections lead into a bar-1 downbeat this way against 42.9%
    that just enter late over a bar-0 downbeat that is already sounding.

    The bands still gate the result, so the five structural metrics stay in
    band by construction; a pickup bar simply makes some draws unacceptable
    (it removes most of a bar's onset room) and the rejection loop absorbs it.
    """
    if tuple(meter) != (4, 4):
        raise NotImplementedError(
            "syncopation_index's LHL template (hitmetrics._LHL_W16) is 4/4-only,"
            " so a non-4/4 rhythm cannot be generated to its band honestly."
            " Generalising the template is ROADMAP Phase 4.")
    band = targets.SECTION_TARGETS if section else targets.TARGETS
    dens_band = band["onset_density"]
    sync_band = band["syncopation_index"]
    cv_band = band["dur_cv"]
    legato_band = band["mean_legato_ratio"]
    stac_band = band["pct_staccato"]

    grid, _, _ = (GRID_CELLS_PER_BAR, None, None)
    if prior is None:
        prior = onset_prior(norms, grid=grid)
    beats_per_bar = meter[0]
    lo_pb, hi_pb = onsets_per_bar_band(dens_band, bpm, beats_per_bar)
    k_lo = max(MIN_ONSETS_PER_BAR, math.ceil(lo_pb))
    k_hi = min(grid, math.floor(hi_pb))
    if k_hi < k_lo:
        raise ValueError(
            f"onset_density band {dens_band} at {bpm} BPM allows "
            f"{lo_pb:.2f}-{hi_pb:.2f} onsets/bar, which contains no integer; "
            f"no rhythm on a {grid}-cell grid can be in band at this tempo")

    staccato_share = (stac_band[0] + stac_band[1]) / 2.0
    legato_ratio = _solve_legato_ratio(legato_band, staccato_share)
    cell_seconds = (beats_per_bar * 60.0 / bpm) / grid
    rest_cells = phrase_rest_cells(bpm, beats_per_bar, grid)
    spans = phrase_spans(n_bars, phrase_bars, rest_cells, grid)
    stop_of_bar = stop_of_bar_map(spans, n_bars, grid)
    # Each bar's phrase: the last span whose first cell is at or before it.
    phrase_starts = sorted(f // grid for f, _, _ in spans)
    phrase_first = {b: max(s for s in phrase_starts if s <= b)
                    for b in range(n_bars)}

    accepted, draws = [], 0
    while len(accepted) < RHYTHM_PROPOSALS and draws < RHYTHM_MAX_DRAWS:
        draws += 1
        placed = []
        bar_motif = {}       # phrase-first bar -> its within-bar onset pattern
        for b in range(n_bars):
            stop = stop_of_bar[b]
            room = min(grid, stop - b * grid)      # cells before the phrase rest
            if room <= 0:
                continue
            if pickup_cells and b == 0:
                # The anacrusis: only the tail of bar 0, and few notes in it.
                lo_cell = max(0, min(room, grid) - pickup_cells)
                k = min(rng.randint(1, PICKUP_MAX_ONSETS), room - lo_cell)
                if k <= 0:
                    continue
                for c in _sample_cells(rng, prior, k, grid,
                                       allowed=range(lo_cell, min(room, grid))):
                    placed.append((c, stop))
                continue
            pf = phrase_first[b]
            if motif and b != pf and pf in bar_motif:
                # Restate the phrase's opening bar, clipped to this bar's room
                # (the phrase-final bar's shorter room varies the restatement at
                # the cadence, as the corpus does). No draw: it is a motif.
                cells = [c for c in bar_motif[pf] if c < room]
                if not cells:
                    cells = _sample_cells(rng, prior,
                                          min(rng.randint(k_lo, k_hi), room),
                                          grid, allowed=range(room))
            else:
                cells = _sample_cells(rng, prior,
                                      min(rng.randint(k_lo, k_hi), room),
                                      grid, allowed=range(room))
                if motif and b == pf:
                    bar_motif[pf] = sorted(cells)
            for c in cells:
                placed.append((b * grid + c, stop))
        if pickup_cells and n_bars > 1:
            # Force the arrival. Without it the "pickup" is just a sparse first
            # bar, and the thing that makes an upbeat an upbeat -- that it
            # leads somewhere -- is absent.
            arrival = grid
            if arrival not in [c for c, _ in placed]:
                placed.append((arrival, stop_of_bar.get(1, 2 * grid)))
        placed.sort()
        cells = [c for c, _ in placed]
        stop_cells = [st for _, st in placed]
        if len(cells) < 2:
            continue
        n_stac = int(round(staccato_share * max(len(cells) - 1, 0)))
        flags = [False] * len(cells)
        # Clip only interior notes: the last note is excluded from both ratio
        # metrics, so clipping it would change nothing measurable.
        for idx in rng.sample(range(len(cells) - 1), n_stac) if n_stac else []:
            flags[idx] = True
        mean_ratio, pct_stac, cv = articulation_of(cells, legato_ratio, flags,
                                                  cell_seconds, stop_cells)
        if mean_ratio is None:
            continue
        sync = lhl_index(cells, grid=grid)
        density = onset_density_of(
            cells, durs_of(cells, legato_ratio, flags, cell_seconds, stop_cells),
            cell_seconds)
        ok = (_in(density, dens_band) and _in(sync, sync_band)
              and _in(cv, cv_band) and _in(mean_ratio, legato_band)
              and _in(pct_stac, stac_band))
        if ok:
            accepted.append((cells, flags, stop_cells, {
                "onset_density": density, "syncopation_index": sync,
                "dur_cv": cv, "mean_legato_ratio": mean_ratio,
                "pct_staccato": pct_stac}))

    if not accepted:
        raise RuntimeError(
            f"no rhythm in band after {draws} draws "
            f"(density {dens_band}, syncopation {sync_band}, dur_cv {cv_band}, "
            f"legato {legato_band}, staccato {stac_band} at {bpm} BPM). "
            f"This is information about the bands, not a bug to route around.")

    best = max(accepted, key=lambda t: _ioi_loglik(model, t[0], n_bars))
    cells, flags, stop_cells, metrics = best
    _, durs = _iois_and_durations(cells, legato_ratio, flags, cell_seconds,
                                  stop_cells)
    return {"cells": cells, "durCells": durs, "legatoRatio": legato_ratio,
            "staccato": flags, "metrics": metrics, "draws": draws,
            "proposals": len(accepted), "phraseBars": phrase_bars,
            "restCells": rest_cells, "phraseSpans": spans,
            "ioiLogLik": _ioi_loglik(model, cells, n_bars)}


def durs_of(cells, legato_ratio, flags, cell_seconds, stop_cells=None):
    return _iois_and_durations(cells, legato_ratio, flags, cell_seconds,
                               stop_cells)[1]


def onset_density_of(cells, durs, cell_seconds):
    """Onsets per SECOND, using hitmetrics' own denominator.

    hitmetrics divides by pretty_midi's get_end_time(), which is the END OF THE
    LAST NOTE measured from t=0 -- not the end of the last bar. The final note's
    duration therefore hangs over the barline and lengthens the denominator.
    Dividing by n_bars * bar_seconds instead put the generator 0.019 notes/s
    above the measurement, which the cross-implementation test caught; this is
    that fix."""
    if not cells:
        return 0.0
    end_cells = cells[-1] + durs[-1]
    return len(cells) / (end_cells * cell_seconds)


def phrase_rest_cells(bpm, beats_per_bar, grid=GRID_CELLS_PER_BAR):
    """Cells of silence at each phrase end, sized to clear BOTH phrase-gap
    conventions in this project at this tempo (see ARCH_PHRASE_GAP_S)."""
    cells_per_beat = grid / beats_per_bar
    by_beats = PHRASE_GAP_BEATS * cells_per_beat
    by_seconds = (ARCH_PHRASE_GAP_S * bpm / 60.0) * cells_per_beat
    return int(math.ceil(max(by_beats, by_seconds) + 1e-9))


def stop_of_bar_map(spans, n_bars, grid=GRID_CELLS_PER_BAR):
    """Bar -> the cell the music must stop by, one entry per bar.

    EACH BAR BELONGS TO THE PHRASE ITS FIRST CELL FALLS IN, and takes that
    phrase's stop. The previous version walked range(first // grid,
    ceil(stop / grid) + 1) and setdefault'd, which handed the bar just PAST a
    phrase to the phrase before it: phrase 1 stops at cell 56 (inside bar 3),
    ceil(56/16) = 4 pulled bar 4 into phrase 1's range, and setdefault then
    blocked phrase 2 -- which actually owns bar 4, its first cell being 64 --
    from claiming it. Bar 4 kept stop 56, so its room = 56 - 64 = -8, and
    sample_rhythm skipped it: the FIRST BAR OF EVERY PHRASE AFTER THE FIRST fell
    silent. The designed rest is rest_cells (~1.75 beats); the bug stacked a
    whole empty bar on top of it, the ~8-beat hole a listener hears as the
    melody dropping out mid-section (DECISIONS 13.16, the round-4
    melody_max_gap tell). Assigning by first-cell ownership leaves exactly the
    designed rest and nothing more.
    """
    firsts = sorted(first for first, _, _ in spans)
    stop_by_first = {first: stop for first, stop, _ in spans}
    out = {}
    for b in range(n_bars):
        c0 = b * grid
        owner = None
        for first in firsts:
            if first <= c0:
                owner = first
            else:
                break
        out[b] = stop_by_first[owner] if owner is not None else (b + 1) * grid
    return out


def phrase_spans(n_bars, phrase_bars, rest_cells, grid=GRID_CELLS_PER_BAR):
    """[(first_cell, last_playable_cell_exclusive, stop_cell)] per phrase.

    stop_cell is where the music must have stopped sounding; the gap between it
    and the next phrase's first cell is the rest."""
    out = []
    b = 0
    while b < n_bars:
        span = min(phrase_bars, n_bars - b)
        first = b * grid
        stop = first + span * grid - rest_cells
        out.append((first, stop, stop))
        b += span
    return out


def _in(x, band):
    return band[0] - 1e-12 <= x <= band[1] + 1e-12


# ---------------------------------------------------------------------------
# Stage 2: pitch
# ---------------------------------------------------------------------------
def _outcome_semitones(outcome, scale):
    """(raw tonic-relative semitone, degree, inflection) for a 21-cell outcome
    label like 'b6'.

    RAW, not mod 12, and that matters. note_pitch() computes
    _degree_semitones(sd-1) + inflection + 12*octave, and for '#7' that first
    part is 12 while for 'b1' it is -1. Deriving the record's octave from a
    mod-12 pitch class therefore emitted a record an octave away from the pitch
    the hard filters had just approved -- caught by the window test once the
    calibrated temperature started sampling those two outcomes at all.
    """
    from nct_classify import _degree_semitones
    infl = outcome.count("#") - outcome.count("b")
    degree = int(outcome.lstrip("#b"))
    return _degree_semitones(degree - 1, scale) + infl, degree, infl


def _outcome_of(rec):
    """The 21-cell outcome label for an existing record -- the inverse of
    _outcome_semitones()'s parse, used to seed contexts from a fixed prefix.

    Round-trips by construction: _outcome_semitones(_outcome_of(r)) returns
    r's own (degree, inflection), which is asserted in the tests because a
    prefix encoded differently from the way it is decoded would feed the PPM a
    context the model never saw and fail silently as a mild loss of accuracy.
    """
    infl = rec.get("inflection") or 0
    return ("#" * infl if infl > 0 else "b" * (-infl)) + str(rec["sd"])


def _conditioned_sd_dist(vp_model, context, tag=None):
    """P(sd | context [, known tag]) over the 21 outcomes, normalised.

    With `tag`, only the symbols consistent with what is already known (this
    onset's chord function, or its metrical accent) are considered -- see the
    module docstring on conditioning vs marginalising."""
    raw = {}
    for sd in OUTCOMES:
        sym = sd if tag is None else f"{sd}|{tag}"
        raw[sd] = symbol_prob(vp_model, context, sym)
    z = sum(raw.values())
    if z <= 0:
        return {sd: 1.0 / len(OUTCOMES) for sd in OUTCOMES}
    return {sd: p / z for sd, p in raw.items()}


def _chordfn_sd_dist(vp_model, context, chord, scale):
    """P(sd | context, this chord) over the 21 outcomes via `sd_x_chordfn`.

    Each outcome carries its OWN chord-function tag -- (degree - chordRoot) % 7,
    corpus_align.py's definition -- so the tag is a function of the outcome, not
    a free variable to marginalise over."""
    root = chord[0] if chord else None
    raw = {}
    for sd in OUTCOMES:
        _, degree, _ = _outcome_semitones(sd, scale)
        tag = "nochord" if root is None else int((degree - root) % 7)
        raw[sd] = symbol_prob(vp_model, context, f"{sd}|{tag}")
    z = sum(raw.values())
    if z <= 0:
        return {sd: 1.0 / len(OUTCOMES) for sd in OUTCOMES}
    return {sd: p / z for sd, p in raw.items()}


def _window(pitch_range_band, tessitura=TESSITURA_CENTRE_SEMITONES):
    """The allowed pitch window in tonic-relative semitones.

    Width is the band's TOP: the running-range filter is what keeps the actual
    span inside the band, so the window must be wide enough to reach the top of
    it, not merely the bottom."""
    width = pitch_range_band[1]
    lo = tessitura - width / 2.0
    return math.ceil(lo), math.floor(lo + width)


def _is_leap(iv):
    return abs(iv) > STEP_MAX_SEMITONES


def _candidate_pitches(win_lo, win_hi, scale):
    """[(pitch, outcome, octave)] for every register of every outcome inside the
    window, with the octave chosen so note_pitch() of the resulting record
    reproduces `pitch` exactly."""
    cands = []
    for o in OUTCOMES:
        semis, _degree, _infl = _outcome_semitones(o, scale)
        p = win_lo + ((semis - win_lo) % 12)   # lowest in-window pitch == semis
        while p <= win_hi:
            # (p - semis) is divisible by 12 by construction, so the octave is
            # exact and note_pitch(record) == p identically.
            cands.append((p, o, (p - semis) // 12))
            p += 12
    return cands


def _chord_record(chord, bar, beat, dur, sd, infl, octave):
    """One aligned record in the 0-based convention (see module docstring).

    `chord` is (degree, type) or (degree, type, borrowed). The third element
    must be carried: chord_pc_factors() builds a borrowed chord from the
    borrowed mode's scale, so dropping it here would have the MELODY written
    against a major IV while a minor iv sounded underneath -- the same two-
    readers-disagree failure the pickup rotation shipped with.
    """
    root, ctype = chord[0], chord[1]
    borrowed = chord[2] if len(chord) > 2 else None
    return {
        "sd": sd, "inflection": infl, "pc": None, "octave": octave,
        "bar": bar, "beatInBar": beat, "durBeats": dur, "isRest": False,
        "chordRootSd": root, "chordType": ctype, "chordInversion": 0,
        "chordBorrowed": borrowed, "chordApplied": None,
        "intervalAboveChordRoot": (None if root is None else (sd - root) % 7),
        "isChordTone": None, "chordFactor": None,
    }


def sample_pitches(rng, onsets, chord_at, model, scale="major", section=False,
                   tessitura=TESSITURA_CENTRE_SEMITONES,
                   temperature=SAMPLING_TEMPERATURE, cadence=None, prefix=None):
    """Choose a pitch for every onset. `onsets` is a list of
    {'bar', 'beatInBar', 'durBeats'}; `chord_at(bar, beat)` returns
    (chordRootSd, chordType) or (chordRootSd, chordType, chordBorrowed).
    The third element is optional so every existing caller keeps working, but a
    caller that emits mode mixture MUST supply it -- a borrowed iv and a
    diatonic IV share a root and a type and differ by a pitch class.

    `cadence` is an optional {'weights': {degree: share}, 'strength': float}
    from form.cadence_targets(), applied at phrase-final onsets only. None
    disables it entirely and the sampler behaves exactly as it did before
    ROADMAP 4.3 -- the default, so every existing caller is unaffected.

    `prefix` is an optional list of records already fixed immediately before
    `onsets` -- motif.develop()'s tail variation, where the head of a cell is
    held and only the tail is resampled, and ROADMAP Phase 5's beam search,
    where whole finished phrases are handed over. The prefix seeds the PPM
    contexts, the previous pitch, the running range and the leap budget, so the
    resampled tail continues the line rather than restarting mid-cell. Whether
    it also seeds the NCT rules' `phrase_prev` depends on the gap between it and
    `onsets[0]` -- see `prefix_ends_phrase` below, which is the difference
    between those two callers. Prefix records are NOT returned; the caller
    already holds them.

    Returns (records, diagnostics).  diagnostics records how often each hard
    filter was the thing that removed a candidate -- a filter that never fires
    is either redundant or misconfigured, and both are worth seeing.
    """
    band = targets.SECTION_TARGETS if section else targets.TARGETS
    win_lo, win_hi = _window(band["pitch_range_semitones"], tessitura)
    leap_budget = int(band["leap_anomaly_count"][1])
    all_cands = _candidate_pitches(win_lo, win_hi, scale)

    vp_sd = model["viewpoints"]["sd"]
    vp_chordfn = model["viewpoints"]["sd_x_chordfn"]
    vp_metric = model["viewpoints"]["sd_x_metric"]
    vp_interval = model["viewpoints"]["interval"]

    ctx = {"sd": [], "sd_x_chordfn": [], "sd_x_metric": [], "interval": []}
    chosen = []          # (pitch, outcome, record)
    leap_sizes = set()
    diag = {"range": 0, "chordtone": 0, "gapfill": 0, "resolution": 0,
            "leapbudget": 0, "empty_mask_fallbacks": 0, "notes": 0,
            "committed_resolutions": 0, "cadence_onsets": 0}
    # When a strong-beat dissonance is written, the generator COMMITS to
    # resolving it: the next onset's candidates are masked to the pitches that
    # actually give it its named figure. Checking only that a resolution EXISTS
    # (which is all nct_admissible answers) would leave the promise unkept
    # whenever the free sample declined to take it -- measured before this was
    # added: 45% of the generated non-chord tones came back 'unresolved'.
    pending = None

    # Phrase membership, derived from the onsets with the SAME rule
    # nct_classify.classify() uses (a gap of >= PHRASE_GAP_BEATS ends a phrase).
    # Deriving it rather than passing it in is what keeps the two in agreement:
    # a dissonance cannot be resolved across a rest, so a phrase-final strong
    # beat must be a chord tone. Committing to a resolution that lands in the
    # NEXT phrase produced exactly one 'unresolved' strong-beat note before this
    # was added -- the analyser does not look across the gap, and neither should
    # the promise.
    # Seed from the held head of a tail variation, if there is one. Everything
    # the sampler carries forward note-to-note is rebuilt here rather than being
    # left empty: contexts, previous pitch, the running range and the leap
    # budget. Leaving any of them empty would let the resampled tail violate a
    # constraint the head had already spent -- e.g. re-use a fourth distinct leap
    # size when the budget allows three.
    n_prefix = 0
    for pr in (prefix or []):
        outcome = _outcome_of(pr)
        pitch = note_pitch(pr, scale)
        tag = pr.get("intervalAboveChordRoot")
        tag = "nochord" if tag is None else int(tag)
        prev = chosen[-1][0] if chosen else None
        ctx["sd"].append(outcome)
        ctx["sd_x_chordfn"].append(f"{outcome}|{tag}")
        ctx["sd_x_metric"].append(f"{outcome}|{accent_name(pr['beatInBar'])}")
        ctx["interval"].append(START_SYMBOL if prev is None else str(pitch - prev))
        if prev is not None and abs(pitch - prev) >= LEAP_MIN_SEMITONES:
            leap_sizes.add(abs(pitch - prev))
        chosen.append((pitch, outcome, pr))
        n_prefix += 1

    # Does a PHRASE BOUNDARY separate the prefix from these onsets?
    #
    # The prefix seam has two callers with opposite needs and, until this was
    # measured, one answer. motif.develop()'s tail variation holds the head of a
    # 2-bar cell and resamples its tail: the held note is in the SAME phrase as
    # the first resampled one, so its pitch must carry, and that is what the
    # `if n_prefix` branch below was written for. A phrase-by-phrase search
    # (ROADMAP Phase 5) hands over a whole finished phrase, with the rhythm
    # sampler's own rest between -- and there the held note is on the far side
    # of a gap nct_classify refuses to look across. Taking it as `phrase_prev`
    # regardless let a dissonance be prepared or resolved over a rest, which is
    # the one thing the phrase rule exists to forbid.
    #
    # MEASURED before the fix: over 40 seeds, 33 put a strong beat immediately
    # after the first phrase rest of a 12-bar section, and the prefixed call
    # leaked the previous phrase's last pitch into the NCT check on 33 of 33 --
    # while the identical un-split call computes None at every one of them,
    # because ends_phrase[i-1] is True at a real boundary. The disagreement was
    # total, and it was invisible: both calls return a legal melody.
    #
    # Computed with the same gap rule ends_phrase uses below, so the two ends of
    # a boundary cannot disagree about where it is.
    prefix_ends_phrase = False
    if prefix and onsets:
        last = prefix[-1]
        gap = ((onsets[0]["bar"] * 4 + onsets[0]["beatInBar"])
               - (last["bar"] * 4 + last["beatInBar"] + last["durBeats"]))
        prefix_ends_phrase = gap >= PHRASE_GAP_BEATS - 1e-9

    ends_phrase = []
    for i, on in enumerate(onsets):
        if i + 1 >= len(onsets):
            ends_phrase.append(True)
            continue
        gap = ((onsets[i + 1]["bar"] * 4 + onsets[i + 1]["beatInBar"])
               - (on["bar"] * 4 + on["beatInBar"] + on["durBeats"]))
        ends_phrase.append(gap >= PHRASE_GAP_BEATS - 1e-9)

    for i, on in enumerate(onsets):
        bar, beat, dur = on["bar"], on["beatInBar"], on["durBeats"]
        chord = chord_at(bar, beat)
        metric = accent_name(beat)
        prev_pitch = chosen[-1][0] if chosen else None
        prev_iv = (chosen[-1][0] - chosen[-2][0]) if len(chosen) >= 2 else None
        # Next note IN THIS PHRASE, for the NCT rules only. The PPM contexts
        # deliberately keep running across phrase boundaries -- that is how the
        # model was trained.
        nxt = None if ends_phrase[i] else onsets[i + 1]
        # At i == 0 there IS a previous note in the phrase when a prefix was
        # supplied and no rest separates them -- the held head of a tail
        # variation is in the same phrase as the tail being resampled. Treating
        # it as phrase-initial would exempt the first resampled note from the
        # NCT preparation rules the head just created an obligation under.
        # Across a phrase rest the opposite holds, and `prefix_ends_phrase`
        # above is which of the two this call is.
        if i == 0:
            phrase_prev = (chosen[-1][0]
                           if n_prefix and not prefix_ends_phrase else None)
        else:
            phrase_prev = None if ends_phrase[i - 1] else prev_pitch

        # All three sd-linked viewpoints become distributions over the SAME 21
        # outcomes, then combine_sd_distributions() fuses them by entropy.
        # sd_x_chordfn's tag varies per outcome (it is the note's own diatonic
        # interval above the chord root), which is a per-outcome tag, not a
        # per-candidate one -- so it belongs here with the others rather than as
        # a fourth multiplication further down. Multiplying it in per candidate
        # is what made the first version's melodies measurably too smooth:
        # three experts that all mildly prefer stepwise motion compound into a
        # near-deterministic preference for it, and pct_stepwise_or_repeat came
        # out at 0.96 against a corpus band topping out at 0.87.
        per_vp = {
            "sd": _conditioned_sd_dist(vp_sd, ctx["sd"]),
            "sd_x_metric": _conditioned_sd_dist(vp_metric, ctx["sd_x_metric"],
                                                metric),
            "sd_x_chordfn": _chordfn_sd_dist(vp_chordfn, ctx["sd_x_chordfn"],
                                             chord, scale),
        }
        combined, _, _ = combine_sd_distributions(per_vp)

        scored = []
        for pitch, outcome, octave in all_cands:
            _semis, degree, infl = _outcome_semitones(outcome, scale)
            rec = _chord_record(chord, bar, beat, dur, degree, infl, octave)
            # a committed resolution outranks every other preference
            if pending is not None and pitch not in pending:
                diag["resolution"] += 1
                continue
            # running range
            if chosen:
                lo = min(min(p for p, _, _ in chosen), pitch)
                hi = max(max(p for p, _, _ in chosen), pitch)
                if hi - lo > band["pitch_range_semitones"][1]:
                    diag["range"] += 1
                    continue
            iv = None if prev_pitch is None else pitch - prev_pitch
            # gap fill: a leap must be answered by a step the other way
            if prev_iv is not None and _is_leap(prev_iv):
                if iv is None or _is_leap(iv) or iv == 0 or (iv > 0) == (prev_iv > 0):
                    diag["gapfill"] += 1
                    continue
            # distinct-leap budget
            if iv is not None and abs(iv) >= LEAP_MIN_SEMITONES:
                if abs(iv) not in leap_sizes and len(leap_sizes) >= leap_budget:
                    diag["leapbudget"] += 1
                    continue
            # chord tone on a strong beat unless a legal NCT resolution exists
            resolutions = None
            if metric in ("downbeat", "strong"):
                ok, resolutions = _admissible_on_beat(
                    pitch, phrase_prev, rec, chord_at, nxt, chosen,
                    win_lo, win_hi, scale)
                if not ok:
                    diag["chordtone"] += 1
                    continue
            p_interval = (1.0 if iv is None
                          else symbol_prob(vp_interval, ctx["interval"], str(iv)))
            scored.append([combined[outcome], max(p_interval, 1e-12),
                           pitch, outcome, rec, iv, resolutions])

        # Register choice: P(pitch) = P(outcome) x P(register | outcome), where
        # the register term is the `interval` viewpoint NORMALISED ACROSS THE
        # REGISTERS OF THAT OUTCOME. Normalising per outcome is what keeps this
        # a factorisation rather than a fourth vote on which degree to sing: the
        # degree marginal stays exactly the fused PPM distribution, and the
        # interval model decides only which octave realises it. Without the
        # per-outcome normalisation the interval model silently re-weights the
        # degrees too, and always toward whichever ones happen to sit near the
        # previous note.
        by_outcome = {}
        for row in scored:
            by_outcome.setdefault(row[3], []).append(row)
        scored = []
        for outcome, rows in by_outcome.items():
            zi = sum(r[1] for r in rows)
            for r in rows:
                w = r[0] * (r[1] / zi if zi > 0 else 1.0 / len(rows))
                scored.append((w, r[2], r[3], r[4], r[5], r[6]))

        # Cadence targeting (ROADMAP 4.3): at a phrase-final onset, re-weight
        # the degrees toward what the corpus lands sections of this type on.
        # form.cadence_targets() supplies the weights.
        #
        # Applied HERE -- after the per-outcome register normalisation, before
        # temperature -- so it re-weights which DEGREE is sung and not which
        # octave, and so the calibrated temperature then shapes one combined
        # distribution rather than leaving an untempered factor on top of a
        # tempered one.
        #
        # DECISIONS 10.5 warns that multiplying an extra expert onto the fused
        # PPM distribution made melodies measurably too smooth, because the
        # three sd viewpoints all mildly preferred stepwise motion and a fourth
        # vote compounded a preference three models already held. This factor
        # carries information none of them has -- no viewpoint in the model
        # knows a phrase is ending (DECISIONS 10.3 names the absent
        # phrase-boundary viewpoint as a known confound) -- so a product of
        # experts is the right combiner HERE.
        #
        # But only at unit strength, and that turned out to be a measurement
        # rather than a matter of taste. The information is new; the SUPPORT is
        # not. A cadence weight is a distribution over degrees, and its three
        # heaviest degrees (1, 3, 5) are the tonic triad -- exactly what the
        # strong-beat chord-tone rule is already pushing toward. So 10.5's
        # compounding does apply, just one level down. Sweeping the exponent
        # over 10 songs, against the corpus landing distribution:
        #
        #   strength   TVD from corpus   degree 1     degree 3
        #     1.0          0.178           14.4%       27.7%   (target 26.0%)
        #     2.0          0.221           20.2%       44.1%
        #     3.0          0.226           23.7%       45.7%
        #
        # Sharpening does pull the tonic up toward its 29.8% target, and it
        # still makes the distribution as a whole WORSE, because degree 3 -- a
        # chord tone with a high corpus weight -- runs away to 45%. Turning up
        # a knob improved the number it was aimed at and degraded the objective
        # it was aimed at on behalf of. 1.0 is the measured argmin.
        #
        # CADENCE_FLOOR keeps every degree reachable. Chorus phrases land on
        # degree 4 exactly 0% of the time in a 35-phrase sample; without a floor
        # that measured zero would become a hard prohibition, converting a
        # tendency into a constraint on the strength of one small sample. This
        # is a target, not a filter.
        if cadence is not None and ends_phrase[i] and scored:
            w = cadence.get("weights") or {}
            strength = cadence.get("strength", CADENCE_STRENGTH)
            scored = [(wt * ((w.get(r[2]["sd"], 0.0) + CADENCE_FLOOR)
                             ** strength),) + tuple(r)
                      for wt, *r in scored]
            diag["cadence_onsets"] += 1

        if not scored:
            # Every candidate masked out. Rather than invent a note outside the
            # constraints, fall back to chord tones only for this onset and
            # record it: a generator that silently relaxes its own constraints is
            # the failure this project keeps finding.
            diag["empty_mask_fallbacks"] += 1
            for pitch, outcome, octave in all_cands:
                _semis, degree, infl = _outcome_semitones(outcome, scale)
                rec = _chord_record(chord, bar, beat, dur, degree, infl, octave)
                if chord[0] is not None and _member_factor(
                        pitch, chord_pc_factors(rec, scale)) is None:
                    continue
                # iv must be the REAL interval, not None. The normal path
                # computes pitch - prev_pitch; the fallback hardcoding None here
                # meant a leap taken under the chord-tone fallback was never
                # added to leap_sizes -- while the prefix reconstruction (which
                # rebuilds leap_sizes as abs(pitch - prev) over the records)
                # counts it. That disagreement is invisible in a single call
                # but made a phrase-by-phrase (beam) call see a different leap
                # budget at the next chunk, so chained and un-split generation
                # of the same seed diverged (DECISIONS 13.9's seam, exposed by a
                # 13.22 motif rhythm at BARS=14 seed 11). The leap is real
                # whether or not the fallback chose the note; count it.
                scored.append((combined[outcome], pitch, outcome, rec,
                               None if prev_pitch is None else pitch - prev_pitch,
                               None))
            if not scored:
                raise RuntimeError(
                    f"onset {i} (bar {bar} beat {beat}) has no admissible pitch "
                    f"even with the chord-tone rule relaxed; window "
                    f"[{win_lo},{win_hi}] cannot contain a tone of {chord}")

        if temperature != 1.0:
            scored = [(w ** (1.0 / temperature),) + tuple(r)
                      for w, *r in scored]
        z = sum(w for w, *_ in scored)
        x = rng.random() * z
        acc = 0.0
        pick = scored[-1]
        for cand in scored:
            acc += cand[0]
            if x <= acc:
                pick = cand
                break
        _, pitch, outcome, rec, iv, resolutions = pick
        if iv is not None and abs(iv) >= LEAP_MIN_SEMITONES:
            leap_sizes.add(abs(iv))
        chosen.append((pitch, outcome, rec))
        diag["notes"] += 1
        pending = None
        if resolutions:
            pending = set(resolutions)
            diag["committed_resolutions"] += 1

        tag = rec["intervalAboveChordRoot"]
        tag = "nochord" if tag is None else int(tag)
        ctx["sd"].append(outcome)
        ctx["sd_x_chordfn"].append(f"{outcome}|{tag}")
        ctx["sd_x_metric"].append(f"{outcome}|{metric}")
        ctx["interval"].append(START_SYMBOL if iv is None else str(iv))

    diag["distinctLeapSizes"] = sorted(leap_sizes)
    diag["window_lo"], diag["window_hi"] = win_lo, win_hi
    diag["nPrefix"] = n_prefix
    diag["prefixEndsPhrase"] = prefix_ends_phrase
    return [r for _, _, r in chosen[n_prefix:]], diag


def _admissible_on_beat(pitch, prev_pitch, rec, chord_at, nxt, chosen,
                        win_lo, win_hi, scale):
    """nct_classify's generate mode, asked at a strong beat.

    Returns (admissible, resolution_pitches).  A chord tone is always fine and
    commits to nothing (resolution_pitches is None).  A dissonance is fine only
    if some pitch the generator could still write next would give it a named
    resolution -- and then the SET of those pitches comes back, so the caller can
    hold itself to one of them."""
    from nct_classify import resolution_options
    pcf = chord_pc_factors(rec, scale)
    if pcf is None or _member_factor(pitch, pcf) is not None:
        return True, None
    if nxt is None:
        return False, None    # nothing can follow, so nothing can resolve it
    nxt_chord = chord_at(nxt["bar"], nxt["beatInBar"])
    nxt_rec = _chord_record(nxt_chord, nxt["bar"], nxt["beatInBar"],
                            nxt["durBeats"], 1, 0, 0)
    nxt_pcf = chord_pc_factors(nxt_rec, scale)
    prev_prepared = False
    if prev_pitch is not None and chosen:
        prev_rec = chosen[-1][2]
        prev_pcf = chord_pc_factors(prev_rec, scale)
        # chordBorrowed is part of the chord's identity here: IV and a borrowed
        # iv share a root and a type but not a pitch-class set, so leaving it
        # out would call that a repeated chord and skip the preparation rule.
        prev_prepared = (
            (prev_rec.get("chordRootSd"), prev_rec.get("chordType"),
             prev_rec.get("chordBorrowed"))
            != (rec.get("chordRootSd"), rec.get("chordType"),
                rec.get("chordBorrowed"))
            and prev_pcf is not None
            and _member_factor(prev_pitch, prev_pcf) is not None)
    opts = resolution_options(pitch, prev_pitch, pcf, nxt_pcf,
                              rec["beatInBar"], nxt["beatInBar"],
                              list(range(win_lo, win_hi + 1)),
                              prev_was_prepared=prev_prepared)
    return bool(opts), (set(opts) if opts else None)


# ---------------------------------------------------------------------------
# Putting the two stages together
# ---------------------------------------------------------------------------
DEFAULT_LOOP = [(1, 5), (5, 5), (6, 5), (4, 5)]
# I-V-vi-IV, one chord per bar. A PLACEHOLDER so this module runs standalone,
# NOT a claim about harmony: sampling chord loops from data/chord_prior_2020s
# .json is harmony_gen.py's job (ROADMAP 3.3). generate() takes chord_at as a
# parameter precisely so the two can be developed and tested apart.


def loop_chord_at(loop=None):
    """chord_at(bar, beat) for a one-chord-per-bar loop."""
    loop = loop or DEFAULT_LOOP
    return lambda bar, beat: loop[int(bar) % len(loop)]


def generate(n_bars=8, bpm=108, seed=0, meter=(4, 4), scale="major",
             chord_at=None, model=None, norms=None, section=True,
             tessitura=TESSITURA_CENTRE_SEMITONES, phrase_bars=None,
             temperature=SAMPLING_TEMPERATURE, cadence=None, onsets=None,
             pickup_cells=0):
    """Rhythm, then pitch. Returns (records, info).

    `onsets` overrides the rhythm stage with a fixed onset list -- the seam
    motif.py's `rhythm_kept` transformation needs, where a cell's rhythm is
    reused and only its pitches are resampled. When it is supplied the rhythm
    sampler does not run at all, so info['rhythm'] is None and the caller owns
    the in-band-by-construction guarantee that sample_rhythm would otherwise
    provide.
    """
    rng = random.Random(seed)
    model = model or load_model()
    chord_at = chord_at or loop_chord_at()
    if onsets is not None:
        records, diag = sample_pitches(rng, onsets, chord_at, model, scale=scale,
                                       section=section, tessitura=tessitura,
                                       temperature=temperature, cadence=cadence)
        return records, {"rhythm": None, "pitch": diag, "nBars": n_bars,
                         "bpm": bpm, "meter": list(meter), "scale": scale,
                         "seed": seed, "temperature": temperature,
                         "onsetsSupplied": True}
    rh = sample_rhythm(rng, n_bars, bpm, model, meter=meter, norms=norms,
                       section=section, pickup_cells=pickup_cells,
                       phrase_bars=phrase_bars or PHRASE_BARS_DEFAULT)
    beats_per_bar = meter[0]
    cells_per_beat = GRID_CELLS_PER_BAR // beats_per_bar
    onsets = []
    for cell, dur_cells in zip(rh["cells"], rh["durCells"]):
        bar, within = divmod(cell, GRID_CELLS_PER_BAR)
        onsets.append({"bar": bar, "beatInBar": within / cells_per_beat,
                       "durBeats": dur_cells / cells_per_beat})
    records, diag = sample_pitches(rng, onsets, chord_at, model, scale=scale,
                                   section=section, tessitura=tessitura,
                                   temperature=temperature, cadence=cadence)
    return records, {"rhythm": rh, "pitch": diag,
                     "nBars": n_bars, "bpm": bpm, "meter": list(meter),
                     "scale": scale, "seed": seed,
                     "temperature": temperature}


def score_melody(records, bpm, model, scale="major", section=True,
                 tonic_midi=60):
    """Score a generated melody with the Phase 2 search objective.

    Renders to MIDI and measures with the real hitmetrics -- NOT with the
    generator's own arithmetic. The rhythm sampler's in-band claim is only worth
    anything if the shipped measurement agrees, and this is where that is
    checked in anger rather than in a unit test."""
    from hitmetrics import melody_metrics, syncopation_index
    import search_objective
    pm = records_to_pretty_midi(records, bpm, tonic_midi=tonic_midi, scale=scale)
    metrics, mono = melody_metrics(pm.instruments[0])
    metrics["syncopation_index"] = syncopation_index(pm, mono)
    end = pm.get_end_time()
    metrics["onset_density"] = len(mono) / end if end else 0.0
    band = targets.SECTION_TARGETS if section else targets.TARGETS
    out = search_objective.evaluate(metrics, records=records, model=model,
                                    scale=scale, targets=band)
    out["metrics"] = metrics
    return out


def generate_best(attempts=24, **kwargs):
    """Generate `attempts` melodies and return the lowest-cost one.

    WHAT THIS IS: whole-melody rejection sampling against the Phase 2
    objective. Five bands are already structural (see the module docstring), but
    four more -- pct_repeated_notes, mean_abs_interval, arch_score and
    pct_stepwise_or_repeat -- are properties of the WHOLE line that no
    note-by-note filter can see. At note 3 there is no way to know the finished
    melody will span only 10 semitones.

    WHAT THIS IS NOT: Phase 5. That is a beam search over phrase slots with the
    hook locked, and it will replace the outer loop here. This is the honest
    minimum that makes the module produce usable output today, and it reuses the
    shipped objective rather than inventing a second score to optimise -- which
    is the mistake that would let the two disagree.

    MEASURED, AND IT MATTERS: ranking purely by objective total makes band
    compliance WORSE. Sampled without selection, pct_stepwise_or_repeat came out
    0.733-0.809 across 8 seeds -- 8/8 inside its (0.59, 0.87) band. Selecting the
    lowest-cost of 24 pushed it to 0.875-0.882, i.e. OUT, on 2 of 3 seeds. The
    cause is not a bug: the objective's mean-IC term rewards predictability, and
    the most predictable melody the corpus model can produce is smoother than the
    corpus average is. Minimising surprisal selects the MODE of the distribution;
    the bands describe its SPREAD. Those are different targets and they pull
    apart exactly here.

    So bands are treated as a gate and IC as the tiebreaker, which is the same
    shape Phase 2 already uses for constraints-vs-bands, one level down. Pass
    prefer_in_band=False to rank on total alone and watch the effect yourself.
    The real resolution is ROADMAP Phase 3.4: target an IC PROFILE (low mean with
    one calibrated spike at the climax) instead of minimal IC, at which point the
    two terms stop disagreeing.

    Returns (records, info) with info['score'] and info['attempts'] filled in;
    info['attemptCosts'] keeps every cost so a caller can see whether the search
    is finding a needle or picking from a pile of equals.
    """
    prefer_in_band = kwargs.pop("prefer_in_band", True)
    tiebreak = kwargs.pop("tiebreak", "ic_profile")
    seed0 = kwargs.pop("seed", 0)
    model = kwargs.get("model") or load_model()
    kwargs["model"] = model
    bpm = kwargs.get("bpm", 108)
    section = kwargs.get("section", True)
    scale = kwargs.get("scale", "major")

    # Tiebreak metric: the Phase 3.4 IC-profile cost by default, the raw
    # objective total on request. 3.2 measured that ranking on total alone makes
    # band compliance worse, because minimising mean IC chases the mode of the
    # corpus distribution; the profile cost does not, because it is a two-sided
    # target on a SHAPE -- too little surprise costs exactly as much as too much.
    prof = None
    if tiebreak == "ic_profile":
        import ic_profile
        prof = ic_profile.corpus_ic_profile(None)

    def tiebreak_cost(records, sc):
        if tiebreak != "ic_profile":
            return sc["total"]
        import ic_profile
        out = ic_profile.profile_cost(records, model, scale=scale, profile=prof)
        sc["ic_profile"] = out
        # An unscorable candidate (no phrase long enough for a shape) sorts last
        # rather than sorting first with a cost of 0.
        return math.inf if out["cost"] is None else out["cost"]

    def rank(sc, cost):
        if not sc["feasible"]:
            return (2, math.inf, math.inf)
        if prefer_in_band:
            return (0, sc["n_metrics_out_of_band"], cost)
        return (0, 0, cost)

    best = best_key = None
    costs, out_counts = [], []
    for k in range(attempts):
        records, info = generate(seed=seed0 * 1000 + k, **kwargs)
        sc = score_melody(records, bpm, model, scale=scale, section=section)
        cost = tiebreak_cost(records, sc)
        costs.append(cost)
        out_counts.append(sc["n_metrics_out_of_band"])
        key = rank(sc, cost)
        if best is None or key < best_key:
            info["score"] = sc
            best, best_key = (records, info), key
    best[1]["attempts"] = attempts
    best[1]["attemptCosts"] = costs
    best[1]["attemptOutOfBand"] = out_counts
    best[1]["preferInBand"] = prefer_in_band
    best[1]["tiebreak"] = tiebreak
    return best


SWING_STRAIGHT = 0.5
# The identity ratio. Hookpad's own swingFactor uses the same convention, which
# is why the corpus values can be passed straight in.


def swing_warp(t_beats, ratio=None):
    """Warp a beat position for swing. Straight in, swung out.

    `ratio` is the share of the beat taken by the FIRST eighth of a pair --
    0.5 straight, 0.66 the corpus mode, 0.667 exact triplet feel. The map is
    piecewise linear on each beat and CONTINUOUS AND MONOTONIC, so it can never
    reorder two onsets or turn a positive duration negative; applying it to a
    note's start and end separately is therefore safe.

    WHY THIS IS A RENDER-TIME TRANSFORM AND NOT A RECORD EDIT
    Swing is a performance feel laid over a straight notation, and every
    analysis module in this project reads bar/beatInBar. Baking swung positions
    into the records would tell nct_classify that a note lands at beat 0.66 --
    a position its metrical-accent table has no name for -- and would make
    motif.cell_features' onset quantisation lossy. The symbolic layer stays
    straight; only the rendered seconds move.

    THE COST, MEASURED, NOT ASSUMED. hitmetrics measures the RENDERED MIDI, so
    swing does reach syncopation_index -- see swing_metric_shift() and the
    ROADMAP 4 notes. It is exposed as an option rather than a default for that
    reason, and because it is a minority feel: 9 of 84 QC sections swing
    (10.7%), and 2.4% of the 26,175-entry Hooktheory release.
    """
    if not ratio or abs(ratio - SWING_STRAIGHT) < 1e-9:
        return t_beats
    b = math.floor(t_beats)
    f = t_beats - b
    if f <= 0.5:
        f2 = f * (ratio / 0.5)
    else:
        f2 = ratio + (f - 0.5) * ((1.0 - ratio) / 0.5)
    return b + f2


def swing_metric_shift(records, bpm, ratios=(0.5, 0.57, 0.66), scale="major"):
    """What swing does to the five onset-only metrics, measured not assumed.

    Phase 3.2's strongest result is that those five are in band BY
    CONSTRUCTION, because the rhythm sampler measures exactly what hitmetrics
    measures. Swing moves the rendered onsets, so that guarantee has to be
    re-checked rather than inherited -- this is the function that checks it.
    """
    from hitmetrics import melody_metrics, syncopation_index
    out = {}
    for r in ratios:
        pm = records_to_pretty_midi(records, bpm, scale=scale, swing=r)
        metrics, mono = melody_metrics(pm.instruments[0])
        end = pm.get_end_time()
        out[r] = {
            "syncopation_index": syncopation_index(pm, mono),
            "onset_density": len(mono) / end if end else 0.0,
            "dur_cv": metrics.get("dur_cv"),
            "mean_legato_ratio": metrics.get("mean_legato_ratio"),
            "pct_staccato": metrics.get("pct_staccato"),
        }
    return out


def to_section_records(records):
    """The 1-based bar/beatInBar convention corpus_aligned.json uses, for
    anything that goes through norm_model.prepare_section_records()."""
    out = []
    for r in records:
        c = dict(r)
        c["bar"] = r["bar"] + 1
        c["beatInBar"] = r["beatInBar"] + 1
        out.append(c)
    return out


def records_to_pretty_midi(records, bpm, tonic_midi=60, scale="major",
                           velocity=92, program=80, swing=None):
    """Render to a pretty_midi object so hitmetrics can score the result.

    Imported lazily: the rhythm and pitch stages must run without an audio
    stack (they are pure arithmetic over the corpus models), and the test that
    proves lhl_index() agrees with hitmetrics is the only thing that needs
    pretty_midi at all.

    `swing` is a ratio in (0.5, 1.0): the fraction of the beat the FIRST of a
    pair of eighths occupies. None or 0.5 is straight and the identity. See
    swing_warp() for why this happens at render and not in the records."""
    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    inst = pretty_midi.Instrument(program=program, name="melody")
    spb = 60.0 / bpm
    for r in records:
        t = r["bar"] * 4 + r["beatInBar"]
        start = swing_warp(t, swing) * spb
        end = swing_warp(t + r["durBeats"], swing) * spb
        pitch = tonic_midi + note_pitch(r, scale)
        inst.notes.append(pretty_midi.Note(velocity=velocity,
                                           pitch=int(pitch),
                                           start=start, end=end))
    pm.instruments.append(inst)
    return pm


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def report(records, info, scale="major"):
    rh, pd = info["rhythm"], info["pitch"]
    band = targets.SECTION_TARGETS if True else targets.TARGETS
    print(f"melody_gen: {len(records)} notes over {info['nBars']} bars "
          f"@ {info['bpm']} BPM, seed {info['seed']}")
    print(f"  rhythm: {rh['proposals']} in-band proposals from {rh['draws']} "
          f"draws; selected by ioi_class loglik {rh['ioiLogLik']:.3f}")
    for k, v in sorted(rh["metrics"].items()):
        lo, hi = band.get(k, (None, None))
        print(f"    {k:<22} {v:8.4f}   band [{lo}, {hi}]  "
              f"{'ok' if lo is not None and lo <= v <= hi else 'OUT'}")
    print(f"  pitch window [{pd['window_lo']}, {pd['window_hi']}] semitones "
          f"from the tonic; distinct leap sizes {pd['distinctLeapSizes']}")
    print("  filter rejections: " + ", ".join(
        f"{k}={pd[k]}" for k in ("range", "chordtone", "gapfill", "resolution",
                                 "leapbudget", "empty_mask_fallbacks")))
    print(f"  committed resolutions: {pd['committed_resolutions']}")
    cl = classify(records, meter=(4, 4), scale=scale)
    nct = [r for r in cl if r["isChordTone"] is False]
    from nct_classify import RESOLVED_NCT_TYPES
    resolved = [r for r in nct if r["nctType"] in RESOLVED_NCT_TYPES]
    print(f"  nct check: {len(nct)} non-chord tones, "
          f"{len(resolved)} resolved "
          f"({len(resolved) / len(nct):.1%})" if nct else
          "  nct check: no non-chord tones")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--bars", type=int, default=8)
    ap.add_argument("--bpm", type=float, default=108)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--scale", default="major")
    ap.add_argument("--chords", choices=("corpus", "placeholder"),
                    default="corpus",
                    help="'corpus' samples a real loop via harmony_gen "
                         "(ROADMAP 3.3); 'placeholder' uses DEFAULT_LOOP")
    ap.add_argument("--whole-track-bands", action="store_true",
                    help="use TARGETS instead of SECTION_TARGETS")
    ap.add_argument("--out-midi", help="write the melody here")
    ap.add_argument("--out-json", help="write the aligned records here")
    ap.add_argument("--measure-tessitura", action="store_true",
                    help="recompute TESSITURA_CENTRE_SEMITONES from the corpus")
    a = ap.parse_args(argv)

    if a.measure_tessitura:
        from norm_model import prepare_section_records
        secs = load_corpus_sections()
        ps = []
        for sec in secs.values():
            if not sec.get("qcPassed"):
                continue
            cl, sc, _ = prepare_section_records(sec)
            ps += [note_pitch(r, sc) for r in cl if not r.get("isRest")]
        ps.sort()
        print(f"n={len(ps)} mean={sum(ps)/len(ps):.2f} "
              f"median={ps[len(ps)//2]} p5={ps[len(ps)//20]} "
              f"p95={ps[len(ps)*19//20]}")
        print(f"module constant TESSITURA_CENTRE_SEMITONES = "
              f"{TESSITURA_CENTRE_SEMITONES}")
        return 0

    chord_at, loop_info = None, None
    if a.chords == "corpus":
        import harmony_gen
        loop_info = harmony_gen.sample_loop(random.Random(a.seed),
                                            bars=4, mode=a.scale)
        chord_at = harmony_gen.chord_at_for_loop(loop_info["loop"])
    records, info = generate(n_bars=a.bars, bpm=a.bpm, seed=a.seed,
                             scale=a.scale, section=not a.whole_track_bands,
                             chord_at=chord_at)
    info["chordLoop"] = loop_info
    if loop_info:
        print(f"chords: {'-'.join(loop_info['loop'])} "
              f"(seen {loop_info['corpusCount']}x in the corpus, "
              f"{loop_info['meanBits']:.2f} bits/transition, worst "
              f"{loop_info['worstTransition']['from']}->"
              f"{loop_info['worstTransition']['to']})")
    else:
        print(f"chords: {DEFAULT_LOOP} (placeholder -- not a harmony claim)")
    report(records, info, scale=a.scale)
    if a.out_json:
        with open(a.out_json, "w") as fh:
            json.dump({"records": records, "info": info}, fh, indent=2)
        print(f"  wrote {a.out_json}")
    if a.out_midi:
        records_to_pretty_midi(records, a.bpm, scale=a.scale).write(a.out_midi)
        print(f"  wrote {a.out_midi}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
