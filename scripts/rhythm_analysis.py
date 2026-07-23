#!/usr/bin/env python3
"""
scripts/rhythm_analysis.py -- T5 of the v9 theory-first analyzer: the rhythm
battery of reports/theory_analysis_design.md section 3.D.

Pitch-agnostic rhythm profiling over aligned records (the pinned contract of
the design doc).  Only these record fields are read:  bar, beatInBar,
durBeats, isRest.  Melody stream only.

WHAT IS COMPUTED
  1. metrical_histogram()  -- onset-probability distribution over grid
     positions within the bar (Palmer & Krumhansl-style metrical-position
     profile), optionally conditioned on phrase position.
  2. lhl_syncopation()     -- Longuet-Higgins & Lee (1984) metrical-weight
     syncopation, with each event typed anticipation vs hesitation.
     wnbd()                -- Gomez et al. (2005) Weighted Note-to-Beat
     Distance.  (The design doc keeps BOTH because they disagree
     informatively: e.g. the rock backbeat scores LHL 3 / WNBD 0 -- see the
     worked examples below.)
  3. template_match()      -- named nearly-even-grouping onset templates
     (tresillo, son clave 3-2, dembow, double tresillo) via best-rotation
     Jaccard similarity on the per-bar 16th-note onset grid.
  4. swing_profile_corpus() / swing_estimate() -- corpus swingFactor norm and
     a paired-eighth IOI-ratio estimator for lifted riffs.
  5. rhythm_norms() / rhythm_deviation() -- corpus norms over the QC-passed
     sections and a riff-vs-norm readout (per-cell log-odds on the metrical
     histogram, z-scores for the syncopation measures, template-rate and
     swing comparisons), every rate shipped with its evidence counts.

COORDINATE CONVENTIONS (pinned)
  All analysis functions in this module take ZERO-BASED records: bar 0 is the
  first bar and beatInBar 0 is the downbeat, matching riff_lift.py's output
  and nct_classify.py's fixtures.  Corpus records (corpus_align.py) are
  1-indexed; load_qc_segments() subtracts 1 from bar and beatInBar when it
  splits sections into uniform-meter segments.

  `meter` is everywhere the Hooktheory (numBeats, beatUnit) pair from the
  corpus meter events:  beatUnit 1 = simple meter, the beat axis counts
  quarter notes (4/4 -> (4,1), 2/4 -> (2,1), 6/4 -> (6,1));  beatUnit 3 =
  compound meter, the beat axis counts EIGHTH notes grouped in threes
  (12/8 -> (12,3), 6/8 -> (6,3)) -- verified against the corpus: the 12/8
  section alex-warren__ordinary__Bridge has beatInBar running 1..12 with
  durations 1/2/3 units.  ts_to_meter() converts a MIDI (numerator,
  denominator) time signature, and riff_records_to_units() rescales lifted
  records (which riff_lift.py expresses in quarter-note beats) into the
  beat-axis units of the equivalent Hooktheory meter.

THE GRID (16th-note level in every meter)
  Grid resolution is pinned at the sixteenth-note level:
    beatUnit 1 -> 4 cells per beat-axis unit (a quarter holds 4 sixteenths)
    beatUnit 3 -> 2 cells per beat-axis unit (an eighth holds 2 sixteenths)
  so 4/4 -> 16 cells/bar, 2/4 -> 8, 6/4 -> 24, 12/8 -> 24, 6/8 -> 12.
  This is the design doc's "16th-note grid for 4/4" made meter-generic:
  compound meters keep the same absolute subdivision depth (16ths), i.e.
  "grid per beat subdivision consistent with beatUnit".  Onsets are rounded
  to the nearest cell; positions further than GRID_OFFSET_TOL from a cell
  (the corpus's triplet subdivisions in simple meter: 160 of 4984 QC 4/4-bar
  onsets, 3.2% -- measured via rhythm_norms() over the current qcPassed
  sections) are counted in nOffgrid and included after rounding -- a
  documented smear, not silent data loss.

LONGUET-HIGGINS & LEE 1984 -- pinned definition and operationalization
  Source: H.C. Longuet-Higgins & C.S. Lee, "The Rhythmic Interpretation of
  Monophonic Music", Music Perception 1(4), 1984; operationalized per Fitch
  & Rosenfeld ("Perception and Production of Syncopated Rhythms", Music
  Perception 25(1), 2007), the formulation the syncopation-comparison
  literature (Gomez et al. 2005/2007; SynPy) uses.

  The meter defines a tree of duple/triple subdivisions; every grid position
  gets a metrical weight: 0 at the bar level, and each level further down
  the tree is one lower (-1, -2, ...).  Subdivision sequences used here
  (bar -> ... -> 16th):
      4/4  : 2,2,2,2   (bar > half > quarter > 8th > 16th)
             weights [0,-4,-3,-4,-2,-4,-3,-4,-1,-4,-3,-4,-2,-4,-3,-4]
      2/4  : 2,2,2
      6/4  : 2,3,2,2   (3+3 grouping of the six quarters)
      12/8 : 2,2,3,2   (bar > dotted half > dotted quarter > 8th > 16th)
      6/8  : 2,3,2
  A SYNCOPATION occurs when a rest or tied (still-sounding) position with
  metrical weight w_r follows a sounded note whose onset weight w_n is
  LOWER (w_r > w_n); its score is the difference w_r - w_n.  Pinned
  operationalization (deterministic): each note onset is paired with AT
  MOST ONE position -- the earliest maximum-weight position strictly
  between its onset and the next onset (all such positions are rests or
  continuations of this note by construction); an event is emitted iff that
  weight exceeds the onset's weight.  The total is the sum of event scores.
  cyclic=True treats the pattern as a loop (the convention for the clave /
  backbeat test rhythms in the literature): the scan after the last note
  wraps to the first onset.

  WORKED EXAMPLE 1 -- son clave 3-2, one 4/4 bar of 16ths, cyclic
  (onsets x..x..x...x.x... = cells 0,3,6,10,12; each note sounds to the
  next onset):
      note@0  (w 0):  scan 1(-4), 2(-3)          -> max -3 <= 0    no event
      note@3  (w-4):  scan 4(-2), 5(-4)          -> -2 > -4: score 2,
                      cell 4 still sounding (note 3..5)  -> ANTICIPATION
      note@6  (w-3):  scan 7(-4), 8(-1), 9(-4)   -> -1 > -3: score 2,
                      cell 8 still sounding (note 6..9)  -> ANTICIPATION
      note@10 (w-3):  scan 11(-4)                -> no event
      note@12 (w-2):  scan 13(-4), 14(-3), 15(-4) -> max -3 <= -2  no event
      TOTAL = 4  (2 events, both anticipations)
  WORKED EXAMPLE 2 -- backbeat (snare on beats 2 and 4), cyclic, each note
  a half note (cells 4 and 12, dur 8):
      note@4  (w-2):  scan 5..11, max weight -1 at cell 8 (sounding)
                      -> score 1, ANTICIPATION
      note@12 (w-2):  scan wraps: 13,14,15,0,1,2,3; max 0 at cell 0
                      (=16, still sounding: 12+8=20) -> score 2, ANTICIPATION
      TOTAL = 3
  WORKED EXAMPLE 3 -- tresillo 3+3+2 (cells 0,6,12), cyclic:
      note@0 (w 0): no event;  note@6 (w-3): max -1 at cell 8, sounding
      -> score 2;  note@12 (w-2): scan 13..15 max -3 -> no event.  TOTAL = 2.

  EVENT TYPING (pinned decision rule): for an LHL event pairing note n
  (onset cell c, duration d cells) with strong position r:
      ANTICIPATION  iff  r < c + d   (the note still sounds at r: it entered
                                      early and is tied through the stronger
                                      position)
      HESITATION    otherwise        (the note has ended; r is silent -- the
                                      stronger beat is skipped and whatever
                                      comes next enters late)

WEIGHTED NOTE-TO-BEAT DISTANCE (WNBD) -- pinned definition
  Source: F. Gomez, A. Melvin, D. Rappaport, G.T. Toussaint, "Mathematical
  Measures of Syncopation", BRIDGES 2005, section "The Weighted Note-to-Beat
  Distance".  Beats e_i are the felt beats of the meter (quarters in simple
  meter; dotted quarters in compound).  For a note starting at x (in beat
  units) with e_i <= x < e_{i+1}, let T(x) = distance from x to the NEAREST
  beat, in units of the beat duration.  The note's weight D(x) is:
      0        if x falls exactly on a beat,
      1/T(x)   if the note ends on or before e_{i+1},
      2/T(x)   if the note ends after e_{i+1} but on or before e_{i+2}
               (an off-beat note HELD THROUGH the next beat -- the
               archetypal syncopation -- is weighted double),
      1/T(x)   if the note ends after e_{i+2}.
  The WNBD measure of a rhythm = sum(D(x)) / (number of notes).  Onsets and
  durations are quantized to the 16th grid first (see THE GRID), which makes
  every T(x) an exact small rational and sidesteps 1/T blowups from float
  jitter in lifted MIDI.

  WORKED EXAMPLE -- son clave 3-2 (beats at cells 0,4,8,12; beat = 4 cells):
      x=0:  on beat                                    D=0
      x=3   (T=1/4, ends 6 in (e4, e8])               D=2/(1/4)=8
      x=6   (T=2/4, ends 10 in (e8, e12])             D=2/(1/2)=4
      x=10  (T=2/4, ends 12 = e12, i.e. <= e_{i+1})   D=1/(1/2)=2
      x=12: on beat                                    D=0
      WNBD = 14/5 = 2.8
  Backbeat (onsets on beats 2 and 4): both on-beat -> WNBD = 0 (vs LHL 3).
  Tresillo: 0 -> 0;  6 -> T=1/2, held through e8, ends 12=e12 -> 4;
  12 -> 0;  WNBD = 4/3.

NAMED ONSET TEMPLATES (16th-note cells of one 4/4 bar)
  tresillo        3+3+2 eighth pattern            -> cells {0,6,12}
  son_clave_32    son clave, 3-2 direction, in its standard one-bar 16-cell
                  form x..x..x...x.x..            -> cells {0,3,6,10,12}
  dembow          the dembow/reggaeton cycle = the habanera 3+1+2+2 eighth
                  cell repeated per half bar      -> cells {0,3,4,6,8,11,12,14}
  double_tresillo 3+3+3+3+2+2 in 16ths            -> cells {0,3,6,9,12,14}
  (Template family per design doc 3.D and the SMC 2024 Billboard tresillo
  corpus study.)  Similarity of a bar to a template = best-rotation Jaccard:
  max over the 16 cyclic rotations r of |A intersect (B+r)| / |A union (B+r)|
  on the binary onset sets.  Rotation is allowed because the tresillo
  literature counts displaced statements as the same figure; the winning
  rotation is reported.  A bar MATCHES a template when similarity >=
  TEMPLATE_MATCH_THRESHOLD = 0.75.  Provenance of 0.75: (a) it is strictly
  above every cross-similarity among the four templates themselves and
  against the straight four-on-the-floor bar (measured maxima: tresillo vs
  4-on-floor 0.40, son vs double-tresillo 0.57, tresillo vs son 0.60), so no
  straight or wrong-family bar can match; (b) it still admits a
  one-extra-onset embellishment of tresillo (3 shared of 4 total = 0.75).
  Bars with fewer than MIN_TEMPLATE_ONSETS = 2 onsets carry too little
  rhythm to name and are excluded from the eligible-bar count; only 16-cell
  (4/4) bars are eligible -- the templates are duple-meter figures.

SWING
  Corpus norm: the sections' own Hookpad swingFactor annotation (0 =
  straight; 0.5 < f <= ~0.75 = first eighth of each pair stretched to
  fraction f of the beat; corpus range 0.51-0.66).  Riff estimator
  (swing_estimate): for every felt beat containing EXACTLY two onsets --
  one within SWING_FIRST_TOL of the beat start and one at fraction f in
  [SWING_MIN_FRAC, SWING_MAX_FRAC) of the beat -- f is a paired-eighth IOI
  ratio sample; the estimate is the MEDIAN sample (robust to a few pushed
  notes), reported only when there are at least MIN_SWING_PAIRS samples.
  SWING_FIRST_TOL = 1/32 beat: half a grid cell, i.e. anything that would
  round to the beat-start cell.  [SWING_MIN_FRAC, SWING_MAX_FRAC) = [0.40,
  0.80): covers straight pairs (0.5) through the corpus's maximum swing
  0.66 with margin to hard swing 0.75; below 0.40 the second onset reads as
  a 16th figure, at/above 0.80 as a push into the next beat.  Beats with
  other onset counts (16th runs, offbeat-only hits) contribute no sample.
  MIN_SWING_PAIRS = 8: two 4/4 bars' worth of eighth pairs -- below that a
  couple of pushed onsets would dominate the median.

DEVIATION MACHINERY (rhythm_norms / rhythm_deviation)
  Same discipline as the melody side (design doc section 4): Jeffreys
  (alpha = 0.5) Dirichlet smoothing on the 16-cell histograms; per-cell
  deviation = log-odds ratio  ln[(p_riff/(1-p_riff)) / (p_corpus/
  (1-p_corpus))]; a cell is FLAGGED when |log-odds| >= LOG_ODDS_FLOOR =
  ln 2 (the riff at least doubles or halves the odds of an onset in that
  cell -- the effect-size floor) AND max(riff count, expected riff count
  under the corpus rate) >= MIN_CELL_EVIDENCE = 3 (enough evidence to
  detect either enrichment or depletion).  LHL-per-bar and WNBD-per-note
  are z-scored against the distribution of per-section corpus values
  (sample std, ddof=1).  Template rates and swing are compared directly,
  with counts.

Zero-coupling policy (same as nct_classify.py): the analysis functions are
standalone over record lists; corpus/MIDI I/O lives only in the CLI helpers
(load_corpus_sections / main), which read data/corpus_aligned.json and call
riff_lift.lift_midi_file.

Run:  python3 scripts/rhythm_analysis.py  [--midi data/track_v8.mid]
      -> prints the corpus norms (acceptance item 4) and the riff deviation
         readout (acceptance item 5).
"""

import json
import math
import os
import sys
from statistics import mean, median, stdev

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")

# ---------------------------------------------------------------------------
# Pinned constants (provenance: module docstring sections above)
# ---------------------------------------------------------------------------
SIXTEENTHS_PER_QUARTER = 4   # beatUnit 1: the beat-axis unit is a quarter
SIXTEENTHS_PER_EIGHTH = 2    # beatUnit 3: the beat-axis unit is an eighth
GRID_OFFSET_TOL = 1e-3       # cells; float jitter in lifted MIDI is ~1e-5
                             # cells (riff_lift rounds beats to 1e-6), while
                             # the nearest genuinely off-grid position (a
                             # triplet 16th) is 1/3 cell away -- 1e-3 cleanly
                             # separates noise from real off-grid onsets.

PHRASE_GAP_BEATS = 1.0
# Phrase-boundary silence threshold, in the section's own beat-axis units --
# the same convention and value as nct_classify.PHRASE_GAP_BEATS (cited
# there: one full beat is the smallest unambiguous breath at pop tempos).

TEMPLATE_GRID = 16           # templates are one-4/4-bar figures (16 cells)
TEMPLATES = {                # provenance: docstring "NAMED ONSET TEMPLATES"
    "tresillo": frozenset({0, 6, 12}),
    "son_clave_32": frozenset({0, 3, 6, 10, 12}),
    "dembow": frozenset({0, 3, 4, 6, 8, 11, 12, 14}),
    "double_tresillo": frozenset({0, 3, 6, 9, 12, 14}),
}
TEMPLATE_MATCH_THRESHOLD = 0.75   # derivation in docstring
MIN_TEMPLATE_ONSETS = 2           # a 0/1-onset bar carries no nameable rhythm

SWING_FIRST_TOL = 1.0 / 32        # beat fraction; half a 16th cell
SWING_MIN_FRAC = 0.40             # docstring "SWING"
SWING_MAX_FRAC = 0.80
MIN_SWING_PAIRS = 8

LOG_ODDS_FLOOR = math.log(2.0)    # doubled/halved odds -- effect-size floor
MIN_CELL_EVIDENCE = 3             # evidence floor (see docstring)
DIRICHLET_ALPHA = 0.5             # Jeffreys prior

BEAT_EPS = 1e-6                   # float tolerance on the beat axis (same
                                  # order as corpus_align.FLOAT_EPS)


# ---------------------------------------------------------------------------
# Meter plumbing
# ---------------------------------------------------------------------------
def meter_grid(meter):
    """(numBeats, beatUnit) -> (cells_per_bar, cells_per_unit,
    units_per_felt_beat).  See docstring THE GRID."""
    num, unit = meter
    if unit == 1:
        cpu, upf = SIXTEENTHS_PER_QUARTER, 1
    elif unit == 3:
        cpu, upf = SIXTEENTHS_PER_EIGHTH, 3
        if num % 3:
            raise ValueError(f"compound meter numBeats must be a multiple "
                             f"of 3, got {meter}")
    else:
        raise ValueError(f"unsupported beatUnit in meter {meter}")
    return num * cpu, cpu, upf


def ts_to_meter(ts):
    """MIDI time signature (numerator, denominator) -> Hooktheory
    (numBeats, beatUnit).  den 4 -> simple (unit = quarter); den 8 with a
    multiple-of-3 numerator -> compound (unit = eighth, grouped in 3s).
    Other signatures are outside the corpus's meter vocabulary."""
    num, den = ts
    if den == 4:
        return (num, 1)
    if den == 8 and num % 3 == 0:
        return (num, 3)
    raise ValueError(f"unsupported time signature {ts}")


def riff_records_to_units(records, ts):
    """Rescale lifted-riff records (riff_lift.py: beatInBar/durBeats in
    QUARTER-note beats, 0-based) into the beat-axis units of ts_to_meter(ts).
    Simple meters: identity.  Compound (x/8): quarters -> eighths (x2)."""
    meter = ts_to_meter(ts)
    if meter[1] == 1:
        return list(records), meter
    out = []
    for r in records:
        rr = dict(r)
        rr["beatInBar"] = r["beatInBar"] * 2.0
        rr["durBeats"] = r["durBeats"] * 2.0
        out.append(rr)
    return out, meter


def meter_timeline(meters):
    """Corpus meter-event list [{beat, numBeats, beatUnit}] (1-based absolute
    beats) -> [(first_bar_0based, (numBeats, beatUnit)), ...].  Bar counting
    mirrors corpus_align.build_meter_segments: a segment spanning `span`
    beats contains ceil(span / numBeats) bars (a mid-bar meter change starts
    a new bar, as in Hookpad)."""
    ms = sorted(meters or [], key=lambda m: m["beat"])
    if not ms or ms[0]["beat"] > 1:
        ms = [{"beat": 1, "numBeats": 4, "beatUnit": 1}] + ms
    out, bars_before = [], 0
    for i, m in enumerate(ms):
        out.append((bars_before, (m["numBeats"], m.get("beatUnit", 1))))
        if i + 1 < len(ms):
            span = ms[i + 1]["beat"] - m["beat"]
            bars_before += math.ceil(span / m["numBeats"] - BEAT_EPS)
    return out


def split_into_segments(records, meters):
    """1-indexed corpus records + meter events -> list of uniform-meter
    segments [{'meter': (num, unit), 'records': [...0-based...]}].  Each
    record's bar is renumbered relative to its segment's first bar and
    bar/beatInBar are shifted to the module's 0-based convention."""
    tl = meter_timeline(meters)
    segs = [{"meter": mt, "records": []} for _, mt in tl]
    for r in records:
        b0 = r["bar"] - 1
        idx = 0
        for i, (first_bar, _) in enumerate(tl):
            if first_bar <= b0:
                idx = i
        rr = dict(r)
        rr["bar"] = b0 - tl[idx][0]
        rr["beatInBar"] = r["beatInBar"] - 1
        segs[idx]["records"].append(rr)
    return segs


# ---------------------------------------------------------------------------
# Grid quantization
# ---------------------------------------------------------------------------
def grid_events(records, meter):
    """Sounded records -> (events, n_offgrid, n_bars).  events = sorted list
    of (cell, dur_cells) with cell absolute from bar 0 (cell = bar *
    cells_per_bar + round(beatInBar * cells_per_unit)); dur_cells >= 1 so a
    staccato note still occupies its own onset cell.  n_offgrid counts
    onsets further than GRID_OFFSET_TOL cells from the grid (triplet smear;
    rounded, kept, reported).  Duplicate onset cells (unisons) merge,
    keeping the longer duration."""
    cells, cpu, _ = meter_grid(meter)
    num = meter[0]
    by_cell, offgrid = {}, 0
    for r in records:
        if r.get("isRest"):
            continue
        pos = r["bar"] * num + r["beatInBar"]
        cf = pos * cpu
        cell = int(round(cf))
        if abs(cf - cell) > GRID_OFFSET_TOL:
            offgrid += 1
        dur = max(1, int(round(r["durBeats"] * cpu)))
        by_cell[cell] = max(by_cell.get(cell, 0), dur)
    events = sorted(by_cell.items())
    # n_bars = whole bars covering all ONSETS (durations may hang over the
    # cyclic loop end; non-cyclic LHL extends its own span for tie-overs).
    n_bars = math.ceil((events[-1][0] + 1) / cells) if events else 0
    return events, offgrid, n_bars


# ---------------------------------------------------------------------------
# 1. Metrical histogram
# ---------------------------------------------------------------------------
def metrical_histogram(records, meter=(4, 1), grid=None,
                       phrase_gap_beats=None):
    """Onset-probability distribution over within-bar grid positions.

    records : 0-based aligned records (any meter, uniform)
    meter   : (numBeats, beatUnit)
    grid    : cells per bar; default = the meter's 16th-note grid
              (meter_grid).  Passing a different value rescales cells_per
              _unit proportionally (grid=8 on 4/4 -> eighth-note grid).
    phrase_gap_beats : if not None, also return 'byPhrasePosition' with
              separate histograms for phrase-initial / medial / final
              onsets (gap >= phrase_gap_beats in beat-axis units, the
              nct_classify PHRASE_GAP_BEATS convention).

    Returns {'counts': [grid], 'probs': [grid] (None when no onsets),
             'nOnsets', 'nOffgrid', 'grid',
             'byPhrasePosition': {cls: {'counts','probs','nOnsets'}}?}."""
    cells_default, cpu, _ = meter_grid(meter)
    if grid is None:
        grid = cells_default
    else:
        if (grid * 1.0) % 1 or cells_default % grid:
            raise ValueError(f"grid {grid} must divide the meter's 16th "
                             f"grid {cells_default}")
        cpu = cpu * grid // cells_default
    num = meter[0]

    counts = [0] * grid
    offgrid = 0
    sounded = sorted((r for r in records if not r.get("isRest")),
                     key=lambda r: (r["bar"], r["beatInBar"]))
    cells_list = []
    for r in sounded:
        cf = r["beatInBar"] * cpu
        cell = int(round(cf)) % grid
        if abs(cf - round(cf)) > GRID_OFFSET_TOL:
            offgrid += 1
        counts[cell] += 1
        cells_list.append(cell)
    n = len(sounded)
    out = {
        "counts": counts,
        "probs": [c / n for c in counts] if n else None,
        "nOnsets": n, "nOffgrid": offgrid, "grid": grid,
    }
    if phrase_gap_beats is not None and n:
        # phrase segmentation on the absolute beat axis
        classes = []
        starts = [r["bar"] * num + r["beatInBar"] for r in sounded]
        ends = [s + r["durBeats"] for s, r in zip(starts, sounded)]
        breaks = [0]
        for i in range(1, n):
            if starts[i] - ends[i - 1] >= phrase_gap_beats - BEAT_EPS:
                breaks.append(i)
        breaks.append(n)
        for p in range(len(breaks) - 1):
            a, b = breaks[p], breaks[p + 1]
            for i in range(a, b):
                if i == a:
                    classes.append("initial")   # priority initial > final
                elif i == b - 1:
                    classes.append("final")
                else:
                    classes.append("medial")
        by = {}
        for cls in ("initial", "medial", "final"):
            idx = [i for i, c in enumerate(classes) if c == cls]
            cc = [0] * grid
            for i in idx:
                cc[cells_list[i]] += 1
            by[cls] = {"counts": cc,
                       "probs": [x / len(idx) for x in cc] if idx else None,
                       "nOnsets": len(idx)}
        out["byPhrasePosition"] = by
    return out


# ---------------------------------------------------------------------------
# 2a. LHL syncopation
# ---------------------------------------------------------------------------
def _duple_triple_split(n):
    """Factor a beat count into the metrical subdivision sequence, binary
    splits from the top (standard metrical trees: 4 -> 2x2; 6 -> 2 groups
    of 3, i.e. the 3+3 grouping; 12/8's 4 felt beats -> 2x2)."""
    seq = []
    while n % 2 == 0 and n > 1:
        seq.append(2)
        n //= 2
    while n % 3 == 0 and n > 1:
        seq.append(3)
        n //= 3
    if n != 1:
        raise ValueError(f"cannot build a duple/triple metrical tree "
                         f"for beat count remainder {n}")
    return seq


def lhl_weights(meter):
    """Per-cell LHL metrical weights for one bar at the 16th grid.
    Weight(pos) = -(first tree level whose stride divides pos); the bar
    start is level 0.  See docstring for the pinned subdivision sequences
    and the full 4/4 vector."""
    num, unit = meter
    cells, _, _ = meter_grid(meter)
    if unit == 3:
        seq = _duple_triple_split(num // 3) + [3, 2]
    else:
        seq = _duple_triple_split(num) + [2, 2]
    strides = [cells]
    s = cells
    for f in seq:
        s //= f
        strides.append(s)
    assert strides[-1] == 1
    weights = []
    for pos in range(cells):
        for level, st in enumerate(strides):
            if pos % st == 0:
                weights.append(-level)
                break
    return weights


def lhl_syncopation(records, meter=(4, 1), cyclic=False):
    """Longuet-Higgins & Lee (1984) syncopation battery -- pinned definition,
    operationalization, worked examples and the anticipation/hesitation
    typing rule in the module docstring.

    Returns {'total', 'perBar', 'nBars', 'nOnsets', 'nOffgrid',
             'events': [{'cell','weight','strongCell','strongWeight',
                         'score','type'}]}."""
    cells, _, _ = meter_grid(meter)
    w = lhl_weights(meter)
    events_g, offgrid, n_bars = grid_events(records, meter)
    if not events_g:
        return {"total": 0, "perBar": 0.0, "nBars": 0, "nOnsets": 0,
                "nOffgrid": offgrid, "events": []}
    if not cyclic:
        # extend the span so trailing sounding/rest positions (ties over the
        # last barline) are scanned
        n_bars = max(n_bars,
                     math.ceil(max(c + d for c, d in events_g) / cells))
    span = n_bars * cells
    events = []
    total = 0
    for k, (c, d) in enumerate(events_g):
        if k + 1 < len(events_g):
            nxt = events_g[k + 1][0]
        else:
            nxt = (events_g[0][0] + span) if cyclic else span
        best_p, best_w = None, None
        for p in range(c + 1, nxt):
            pw = w[p % cells]
            if best_w is None or pw > best_w:
                best_p, best_w = p, pw     # earliest maximum
        wn = w[c % cells]
        if best_p is not None and best_w > wn:
            etype = "anticipation" if best_p < c + d else "hesitation"
            events.append({"cell": c, "weight": wn,
                           "strongCell": best_p % span,
                           "strongWeight": best_w,
                           "score": best_w - wn, "type": etype})
            total += best_w - wn
    return {"total": total, "perBar": total / n_bars, "nBars": n_bars,
            "nOnsets": len(events_g), "nOffgrid": offgrid, "events": events}


# ---------------------------------------------------------------------------
# 2b. WNBD
# ---------------------------------------------------------------------------
def wnbd(records, meter=(4, 1)):
    """Gomez et al. (2005) Weighted Note-to-Beat Distance -- pinned formula
    and worked example in the module docstring.  Onsets/durations are
    16th-grid quantized first (exact rational T(x)).

    Returns {'perNote', 'total', 'nOnsets', 'nOffgrid', 'scores': [...]}."""
    _, cpu, upf = meter_grid(meter)
    beat_cells = cpu * upf          # cells per felt beat (4 simple, 6 comp.)
    events, offgrid, _ = grid_events(records, meter)
    scores = []
    for c, d in events:
        r = c % beat_cells
        if r == 0:
            scores.append(0.0)
            continue
        # T(x): distance to nearest beat in beat units
        t = min(r, beat_cells - r) / beat_cells
        e_next = (c // beat_cells + 1) * beat_cells       # e_{i+1}
        end = c + d
        if end <= e_next:
            dx = 1.0 / t
        elif end <= e_next + beat_cells:                  # <= e_{i+2}
            dx = 2.0 / t
        else:
            dx = 1.0 / t
        scores.append(dx)
    n = len(scores)
    total = sum(scores)
    return {"perNote": (total / n) if n else 0.0, "total": total,
            "nOnsets": n, "nOffgrid": offgrid, "scores": scores}


# ---------------------------------------------------------------------------
# 3. Named-template matching
# ---------------------------------------------------------------------------
def best_rotation_jaccard(onsets, template, grid=TEMPLATE_GRID):
    """Max over cyclic rotations r of Jaccard(A, B+r); returns
    (similarity, rotation).  Ties break toward the smallest rotation."""
    a = frozenset(onsets)
    best_s, best_r = 0.0, 0
    for r in range(grid):
        b = frozenset((t + r) % grid for t in template)
        inter = len(a & b)
        union = len(a | b)
        s = inter / union if union else 0.0
        if s > best_s:
            best_s, best_r = s, r
    return best_s, best_r


def template_match(records, meter=(4, 1), threshold=TEMPLATE_MATCH_THRESHOLD):
    """Per-bar named-pattern detection (docstring NAMED ONSET TEMPLATES).

    Returns {'rates': {name: {'nMatched','nBars','rate'}},
             'perBar': [{'bar','onsets','scores':{name:(sim,rot)},
                         'matched':[names]}],
             'nBarsTotal', 'nBarsEligible', 'threshold'} -- eligible = 16-cell
    bars with >= MIN_TEMPLATE_ONSETS onsets."""
    cells, _, _ = meter_grid(meter)
    events, _, n_bars = grid_events(records, meter)
    bars = {}
    for c, _d in events:
        bars.setdefault(c // cells, set()).add(c % cells)
    per_bar = []
    matched_counts = {name: 0 for name in TEMPLATES}
    eligible = 0
    for b in sorted(bars):
        onsets = sorted(bars[b])
        if cells != TEMPLATE_GRID or len(onsets) < MIN_TEMPLATE_ONSETS:
            continue
        eligible += 1
        scores = {name: best_rotation_jaccard(onsets, tpl)
                  for name, tpl in TEMPLATES.items()}
        matched = [name for name, (s, _r) in scores.items() if s >= threshold]
        for name in matched:
            matched_counts[name] += 1
        per_bar.append({"bar": b, "onsets": onsets, "scores": scores,
                        "matched": matched})
    rates = {name: {"nMatched": matched_counts[name], "nBars": eligible,
                    "rate": (matched_counts[name] / eligible) if eligible
                    else None}
             for name in TEMPLATES}
    return {"rates": rates, "perBar": per_bar, "nBarsTotal": n_bars,
            "nBarsEligible": eligible, "threshold": threshold}


# ---------------------------------------------------------------------------
# 4. Swing
# ---------------------------------------------------------------------------
def swing_estimate(records, meter=(4, 1)):
    """Paired-eighth IOI-ratio swing estimator for lifted riffs -- pinned
    estimator in the module docstring (SWING section).  Simple meters only
    (compound meters are inherently ternary; Hookpad swing is a simple-meter
    concept).  Returns {'estimate': median ratio or None, 'nPairs',
    'ratios'}; estimate None when nPairs < MIN_SWING_PAIRS."""
    num, unit = meter
    if unit != 1:
        return {"estimate": None, "nPairs": 0, "ratios": []}
    sounded = sorted((r for r in records if not r.get("isRest")),
                     key=lambda r: (r["bar"], r["beatInBar"]))
    starts = [r["bar"] * num + r["beatInBar"] for r in sounded]
    if not starts:
        return {"estimate": None, "nPairs": 0, "ratios": []}
    by_beat = {}
    for s in starts:
        by_beat.setdefault(math.floor(s + BEAT_EPS), []).append(s)
    ratios = []
    for b, group in sorted(by_beat.items()):
        if len(group) != 2:
            continue
        f1, f2 = sorted(x - b for x in group)
        if abs(f1) <= SWING_FIRST_TOL and SWING_MIN_FRAC <= f2 < SWING_MAX_FRAC:
            ratios.append(f2)
    est = median(ratios) if len(ratios) >= MIN_SWING_PAIRS else None
    return {"estimate": est, "nPairs": len(ratios), "ratios": ratios}


def swing_profile_corpus(sections, qc_only=True):
    """Corpus swing norm from the sections' Hookpad swingFactor annotation
    (docstring SWING).  Per section the maximum swingFactor across its tempo
    timeline is taken (sections carry one tempo event each in practice).
    Returns {'nSections','nSwung','swungValues','meanSwung','straightRate'}."""
    values = []
    for sec in sections.values():
        if qc_only and not sec.get("qcPassed"):
            continue
        sw = max((t.get("swingFactor") or 0) for t in (sec.get("tempos")
                                                       or [{}])) or 0
        values.append(sw)
    swung = [v for v in values if v > 0]
    n = len(values)
    return {
        "nSections": n,
        "nSwung": len(swung),
        "swungValues": sorted(swung),
        "meanSwung": mean(swung) if swung else None,
        "straightRate": ((n - len(swung)) / n) if n else None,
    }


# ---------------------------------------------------------------------------
# 5. Corpus norms and riff deviation
# ---------------------------------------------------------------------------
def load_corpus_sections(path=CORPUS_PATH):
    return json.load(open(path))["sections"]


def rhythm_norms(sections, qc_only=True, phrase_gap_beats=PHRASE_GAP_BEATS):
    """Corpus rhythm norms over (by default) the QC-passed sections.

    Sections are split into uniform-meter segments (meter_timeline); LHL and
    WNBD run per segment and combine per section; the 16-cell histogram,
    phrase-conditioned histograms and template matching aggregate over
    4/4 ((4,1)) segments only (81 of 84 QC sections are pure 4/4; the 6/4
    and 2/4 bars are excluded from the 16-grid objects and counted in
    nBarsOtherMeter).  Every aggregate ships its evidence counts."""
    hist_counts = [0] * TEMPLATE_GRID
    phrase_counts = {cls: [0] * TEMPLATE_GRID
                     for cls in ("initial", "medial", "final")}
    phrase_n = {cls: 0 for cls in ("initial", "medial", "final")}
    n_onsets = n_offgrid = 0
    n_bars_other = 0
    lhl_per_bar, wnbd_per_note = [], []
    tpl_matched = {name: 0 for name in TEMPLATES}
    tpl_bars = 0
    n_sections = 0
    for sec in sections.values():
        if qc_only and not sec.get("qcPassed"):
            continue
        n_sections += 1
        segs = split_into_segments(sec["records"], sec["meters"])
        s_lhl_total = s_lhl_bars = 0
        s_wnbd_total = s_wnbd_n = 0
        for seg in segs:
            recs, mt = seg["records"], seg["meter"]
            if not recs:
                continue
            lhl = lhl_syncopation(recs, mt)
            s_lhl_total += lhl["total"]
            s_lhl_bars += lhl["nBars"]
            wb = wnbd(recs, mt)
            s_wnbd_total += wb["total"]
            s_wnbd_n += wb["nOnsets"]
            if mt == (4, 1):
                h = metrical_histogram(recs, mt,
                                       phrase_gap_beats=phrase_gap_beats)
                for i in range(TEMPLATE_GRID):
                    hist_counts[i] += h["counts"][i]
                n_onsets += h["nOnsets"]
                n_offgrid += h["nOffgrid"]
                for cls in phrase_counts:
                    hp = h["byPhrasePosition"][cls]
                    for i in range(TEMPLATE_GRID):
                        phrase_counts[cls][i] += hp["counts"][i]
                    phrase_n[cls] += hp["nOnsets"]
                tm = template_match(recs, mt)
                tpl_bars += tm["nBarsEligible"]
                for name in TEMPLATES:
                    tpl_matched[name] += tm["rates"][name]["nMatched"]
            else:
                n_bars_other += lhl["nBars"]
        if s_lhl_bars:
            lhl_per_bar.append(s_lhl_total / s_lhl_bars)
        if s_wnbd_n:
            wnbd_per_note.append(s_wnbd_total / s_wnbd_n)

    def _dist(vals):
        return {"values": vals, "mean": mean(vals) if vals else None,
                "std": stdev(vals) if len(vals) > 1 else None,
                "n": len(vals)}

    return {
        "nSections": n_sections,
        "histogram16": {
            "counts": hist_counts,
            "probs": ([c / n_onsets for c in hist_counts]
                      if n_onsets else None),
            "nOnsets": n_onsets, "nOffgrid": n_offgrid,
        },
        "histogramByPhrasePos": {
            cls: {"counts": phrase_counts[cls],
                  "probs": ([c / phrase_n[cls] for c in phrase_counts[cls]]
                            if phrase_n[cls] else None),
                  "nOnsets": phrase_n[cls]}
            for cls in phrase_counts
        },
        "nBarsOtherMeter": n_bars_other,
        "lhlPerBar": _dist(lhl_per_bar),
        "wnbdPerNote": _dist(wnbd_per_note),
        "templates": {name: {"nMatched": tpl_matched[name],
                             "nBars": tpl_bars,
                             "rate": (tpl_matched[name] / tpl_bars)
                             if tpl_bars else None}
                      for name in TEMPLATES},
        "swing": swing_profile_corpus(sections, qc_only=qc_only),
    }


def _log_odds(p):
    return math.log(p / (1.0 - p))


def rhythm_deviation(riff_records, norms, ts=(4, 4)):
    """Riff-vs-corpus rhythm deviation (docstring DEVIATION MACHINERY).

    riff_records : 0-based lifted records (riff_lift.py convention,
                   quarter-note beats); ts is the riff's MIDI time signature.
    norms        : rhythm_norms() output.

    Returns a dict with 'histogram' (per-cell log-odds + counts + flagged
    cells), 'lhl'/'wnbd' (riff value, corpus mean/std/n, z), 'templates'
    (riff vs corpus rates with counts), 'swing'."""
    records, meter = riff_records_to_units(riff_records, ts)
    if meter != (4, 1):
        raise ValueError("rhythm_deviation's 16-cell histogram/templates "
                         f"are defined for 4/4 riffs; got meter {meter}")
    g = TEMPLATE_GRID
    a = DIRICHLET_ALPHA

    hist = metrical_histogram(records, meter,
                              phrase_gap_beats=PHRASE_GAP_BEATS)
    ch = norms["histogram16"]
    n_r, n_c = hist["nOnsets"], ch["nOnsets"]
    cells = []
    for i in range(g):
        k_r, k_c = hist["counts"][i], ch["counts"][i]
        p_r = (k_r + a) / (n_r + a * g)
        p_c = (k_c + a) / (n_c + a * g)
        lor = _log_odds(p_r) - _log_odds(p_c)
        expected = n_r * (k_c / n_c) if n_c else 0.0
        flagged = (abs(lor) >= LOG_ODDS_FLOOR
                   and max(k_r, expected) >= MIN_CELL_EVIDENCE)
        cells.append({"cell": i, "riffCount": k_r, "riffN": n_r,
                      "corpusCount": k_c, "corpusN": n_c,
                      "logOdds": lor, "expectedRiffCount": expected,
                      "flagged": flagged})

    def _z(value, dist):
        if dist["std"]:
            return (value - dist["mean"]) / dist["std"]
        return None

    lhl = lhl_syncopation(records, meter)
    wb = wnbd(records, meter)
    tm = template_match(records, meter)
    sw = swing_estimate(records, meter)

    return {
        "histogram": {"cells": cells,
                      "flagged": [c for c in cells if c["flagged"]],
                      "logOddsFloor": LOG_ODDS_FLOOR,
                      "minCellEvidence": MIN_CELL_EVIDENCE},
        "lhl": {"riffPerBar": lhl["perBar"], "riffTotal": lhl["total"],
                "riffBars": lhl["nBars"],
                "corpus": {k: norms["lhlPerBar"][k]
                           for k in ("mean", "std", "n")},
                "z": _z(lhl["perBar"], norms["lhlPerBar"]),
                "events": lhl["events"],
                "eventTypes": {
                    t: sum(1 for e in lhl["events"] if e["type"] == t)
                    for t in ("anticipation", "hesitation")}},
        "wnbd": {"riffPerNote": wb["perNote"], "riffOnsets": wb["nOnsets"],
                 "corpus": {k: norms["wnbdPerNote"][k]
                            for k in ("mean", "std", "n")},
                 "z": _z(wb["perNote"], norms["wnbdPerNote"])},
        "templates": {name: {"riff": tm["rates"][name],
                             "corpus": norms["templates"][name]}
                      for name in TEMPLATES},
        "swing": {"riff": sw, "corpus": norms["swing"]},
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def _fmt_hist(counts, probs, n):
    lines = []
    for beat in range(4):
        row = []
        for sub in range(4):
            i = beat * 4 + sub
            row.append(f"{i:>2}:{counts[i]:>5} ({probs[i]:.3f})")
        lines.append("   " + "  ".join(row))
    lines.append(f"   nOnsets={n}")
    return "\n".join(lines)


def print_norms(norms):
    h = norms["histogram16"]
    print(f"Corpus rhythm norms  ({norms['nSections']} QC sections)")
    print(f" 16-grid onset histogram (4/4 bars; {h['nOffgrid']} triplet-"
          f"smeared onsets included; {norms['nBarsOtherMeter']} non-4/4 "
          f"bars excluded):")
    print(_fmt_hist(h["counts"], h["probs"], h["nOnsets"]))
    for cls in ("initial", "medial", "final"):
        p = norms["histogramByPhrasePos"][cls]
        top = sorted(range(TEMPLATE_GRID), key=lambda i: -p["counts"][i])[:4]
        print(f" phrase-{cls:<7} n={p['nOnsets']:>5}  top cells: "
              + ", ".join(f"{i} ({p['probs'][i]:.3f})" for i in top))
    l, wdist = norms["lhlPerBar"], norms["wnbdPerNote"]
    print(f" LHL per bar : mean {l['mean']:.3f}  std {l['std']:.3f}  "
          f"(n={l['n']} sections)")
    print(f" WNBD per note: mean {wdist['mean']:.3f}  std {wdist['std']:.3f}"
          f"  (n={wdist['n']} sections)")
    print(" template rates (bars matched / eligible 4/4 bars, "
          f"threshold {TEMPLATE_MATCH_THRESHOLD}):")
    for name, t in norms["templates"].items():
        print(f"   {name:<16} {t['nMatched']:>4}/{t['nBars']} "
              f"= {t['rate']:.4f}")
    sw = norms["swing"]
    print(f" swing: {sw['nSwung']}/{sw['nSections']} sections swung "
          f"(straight rate {sw['straightRate']:.3f}); swung values "
          f"{sw['swungValues']}"
          + (f", mean {sw['meanSwung']:.3f}" if sw["meanSwung"] else ""))


def print_deviation(dev, label="riff"):
    print(f"Rhythm deviation: {label} vs corpus norms")
    hcells = dev["histogram"]["cells"]
    print(" metrical histogram, per-cell log-odds (riff vs corpus, "
          "Jeffreys-smoothed):")
    for beat in range(4):
        row = []
        for sub in range(4):
            c = hcells[beat * 4 + sub]
            mark = "*" if c["flagged"] else " "
            row.append(f"{c['cell']:>2}:{c['logOdds']:+.2f}{mark}")
        print("   " + "  ".join(row))
    print(f"   (* = |log-odds| >= ln2 with evidence floor "
          f"{dev['histogram']['minCellEvidence']}; riff n="
          f"{hcells[0]['riffN']}, corpus n={hcells[0]['corpusN']})")
    for c in dev["histogram"]["flagged"]:
        print(f"   flagged cell {c['cell']:>2}: riff {c['riffCount']}/"
              f"{c['riffN']} vs corpus {c['corpusCount']}/{c['corpusN']} "
              f"(expected {c['expectedRiffCount']:.1f})  "
              f"log-odds {c['logOdds']:+.2f}")
    l = dev["lhl"]
    print(f" LHL : riff {l['riffPerBar']:.3f}/bar "
          f"(total {l['riffTotal']} over {l['riffBars']} bars; "
          f"{l['eventTypes']['anticipation']} anticipations, "
          f"{l['eventTypes']['hesitation']} hesitations)  "
          f"corpus {l['corpus']['mean']:.3f}+-{l['corpus']['std']:.3f} "
          f"(n={l['corpus']['n']})  z={l['z']:+.2f}")
    wv = dev["wnbd"]
    print(f" WNBD: riff {wv['riffPerNote']:.3f}/note "
          f"(n={wv['riffOnsets']})  "
          f"corpus {wv['corpus']['mean']:.3f}+-{wv['corpus']['std']:.3f} "
          f"(n={wv['corpus']['n']})  z={wv['z']:+.2f}")
    print(" templates (riff rate vs corpus rate):")
    for name, t in dev["templates"].items():
        r, c = t["riff"], t["corpus"]
        print(f"   {name:<16} riff {r['nMatched']:>3}/{r['nBars']} "
              f"= {r['rate']:.4f}   corpus {c['nMatched']:>4}/{c['nBars']} "
              f"= {c['rate']:.4f}")
    sw = dev["swing"]
    est = sw["riff"]["estimate"]
    print(f" swing: riff estimate "
          + (f"{est:.3f}" if est is not None else "none (straight/too few "
             f"pairs, {sw['riff']['nPairs']} eighth pairs)")
          + f"; corpus: {sw['corpus']['nSwung']}/{sw['corpus']['nSections']}"
          f" sections swung, swung mean "
          + (f"{sw['corpus']['meanSwung']:.3f}"
             if sw["corpus"]["meanSwung"] else "-"))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Rhythm battery: corpus norms + riff deviation")
    ap.add_argument("--midi", default=os.path.join(ROOT, "data",
                                                   "track_v8.mid"))
    args = ap.parse_args(argv)

    sections = load_corpus_sections()
    norms = rhythm_norms(sections)
    print_norms(norms)
    print()

    from riff_lift import lift_midi_file    # deferred: needs pretty_midi
    records, meta = lift_midi_file(args.midi)
    ts = meta["meter"]
    dev = rhythm_deviation(records, norms, ts=ts)
    print_deviation(dev, label=os.path.basename(args.midi))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    sys.exit(main())
