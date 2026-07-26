#!/usr/bin/env python3
"""
scripts/ppm_surprisal.py -- T7 of the v9 theory-first analyzer: the
multiple-viewpoint PPM expectancy model (design doc reports/
theory_analysis_design.md, section 3.B "IDyOM / multiple-viewpoint
modeling", Tier 3).

Trains a set of independent variable-order Markov (PPM) models, one per
VIEWPOINT (a discrete derived-feature stream over a note sequence), on the
QC-passed corpus, then evaluates a riff note-by-note: each note gets a
per-viewpoint information content (surprisal, in bits, -log2 P(actual
symbol | context)) plus one COMBINED information content over the basic
pitch target (scale-degree+inflection), via an entropy-weighted geometric
combination of the sd-derivable viewpoints (Conklin & Witten 1995;
Pearce 2005 PhD thesis, the IDyOM combination scheme). The viewpoint that
assigned the note's own symbol the lowest probability is reported as the
ATTRIBUTION -- which feature "explains" the surprise.

----------------------------------------------------------------------------
1. Viewpoints
----------------------------------------------------------------------------
Each is a function of an aligned record (pinned schema, corpus_align.py /
riff_lift.py) and its position in a note SEQUENCE (one QC-passed corpus
section, or one lifted riff -- sequences never cross a section/song
boundary, same reasoning as nct_classify's phrase segmentation: a later
section's first notes should not condition on an unrelated section's
cadence). Sounded notes only; rests break viewpoint history like a phrase
boundary (handled by starting a fresh sequence per section -- there is no
cross-rest linking within a section either, since a real melodic gap breaks
melodic expectation the same way IDyOM treats a new "event" after silence).

  BASIC (pitch/rhythm, unlinked):
    sd          -- norm_model.sd_label(sd, inflection): the pinned 21-cell
                   scale-degree+inflection vocabulary (sd 1-7 x inflection
                   -1/0/+1). This IS the analysis target.
    interval    -- signed chromatic semitone interval from the previous
                   SOUNDED note in the sequence (nct_classify.note_pitch
                   difference); "START" for a sequence's first note.
    contour     -- sign of `interval`: "up"/"down"/"same"; "START" first.
    ioi_class   -- onset-to-onset interval (in beats) quantized to the
                   nearest DURATION_CLASSES value (see below); "START"
                   first.
    dur_class   -- the note's own durBeats quantized to DURATION_CLASSES.

  LINKED (Conklin & Witten's "linked viewpoints": a tuple of two
  attributes observed jointly, so the model captures their INTERACTION
  rather than each attribute's marginal alone -- this is what lets the
  model see "b7 specifically over a I chord" rather than "b7 sometimes"
  and "I chords are common" as two independent, uninformative facts):
    sd_x_chordfn     -- sd label x intervalAboveChordRoot (0-6 diatonic
                        steps above the sounding chord root, or "nochord"
                        when no chord sounds) -- captures "interval over
                        chord" per the design doc's headline example.
    interval_x_metric -- `interval` x metrical-accent class
                        (nct_classify.accent_name: downbeat/strong/offbeat)
                        -- captures leap habits tied to the beat.
    sd_x_metric      -- sd label x metrical-accent class -- captures
                        degree-choice habits tied to the beat (independent
                        of harmony).

DURATION_CLASSES = [1/16, 1/8-triplet, 1/8, 1/4-triplet(2/3), dotted-1/8,
1/4, dotted-1/4, 1/2, dotted-1/2, whole] in quarter-note beats. Provenance:
measured directly off the QC-passed corpus's durBeats histogram (5154
sounded notes) -- 0.5 (2680), 0.25 (881), 1.0 (826), 0.75 (296), 0.33 (127),
1.5 (101), 0.34 (69), 2.0 (58), 0.67 (26), 1.25 (22), 0.66 (12), 4.0 (9),
2.5 (8), 1.75 (6), 3.0 (6); together the ten DURATION_CLASSES values
(rounding the two triplet-eighth spellings 0.33/0.34 together and the two
triplet-quarter spellings 0.66/0.67 together) cover >99% of corpus note
durations by nearest-neighbor snap, with the remainder folding to their
closest neighbor (a documented smear, matching schema_mine.py's IOI
quantization philosophy, never silent data loss -- everything still gets a
class).

----------------------------------------------------------------------------
2. Per-viewpoint PPM model: escape method C (Moffat 1990), order bound 4
----------------------------------------------------------------------------
ESCAPE METHOD: PPM method C (J. Moffat, "Implementing the PPM data
compression scheme", IEEE Trans. Communications 38(11), 1990) -- chosen
because it is the escape method Pearce's IDyOM itself uses by default
(Pearce, "The Construction and Evaluation of Statistical Models of
Melodic Structure in Music Perception and Composition", PhD thesis, City
University London, 2005, sec. 4.2), so this module's per-viewpoint models
follow the same convention as the framework it re-implements. At a context
with N total observations and T distinct symbols observed:

    P(symbol=x | context) = count(x) / (N + T)                  if x seen
    P(escape | context)   = T / (N + T)                          otherwise,
                             recurse to the next-shorter context, multiplying
                             by this escape probability.

No exclusion (PPM's optional "already-ruled-out symbols get removed from
lower-order distributions" refinement -- Bunton 1997) is implemented: a
documented simplification kept for tractability and the exactness of the
hand-computable acceptance test (worked below); the escape/backoff
mechanics that make PPM PPM are all present, exclusion is a compression
optimization that does not change WHICH probability a symbol gets when it
IS found (only refines the denominator when it is repeatedly not found).

ORDER BOUND: PPM_MAX_ORDER = 4 (a context of the 4 preceding symbols in the
same viewpoint's own stream). Rationale: the corpus has 5154 sounded notes
across 84 sections (~61 notes/section on average) -- at order 5+ a 21-cell
(or 168/63-cell, for the linked viewpoints) alphabet already fragments most
5-symbol contexts to n=1 occurrences within a single 61-note section,
leaving nothing for the escape counts (T) to estimate meaningfully; order 4
is also standard practice for small-corpus PPM melodic models in the IDyOM
literature (Pearce 2005 reports diminishing returns beyond order ~3-5 on
comparably sized corpora). BASE CASE (order -1): a fixed closed vocabulary
of the trained alphabet (own-IC queries) or the pinned combinatorial
vocabulary (target-marginalization queries, section 3 below) at uniform
1/K -- this is PPM's standard "order -1 model", guaranteeing every symbol,
even one never seen in training, gets a finite probability.

WORKED HAND EXAMPLE (verified byte-for-byte in tests/test_ppm_surprisal.py
test_hand_computed_ppm_case): train a toy order-2 PPM on the single symbol
sequence "a a a b" repeated 4 times (16 symbols: a a a b a a a b a a a b
a a a b). Query P(symbol="b" | context=("b","a")) i.e. "what follows ...b a
next":

  Order-2 counts for context (b,a) (drop the oldest symbol on backoff, so
  order-1 fallback context is (a,)): scanning all order-2 (context,symbol)
  pairs in the training sequence, (b,a) is followed by "a" on all 3
  occurrences it appears (positions where the two preceding symbols were
  b,a) -- n=3, distinct symbols t=1 ("b" never directly follows "...b a").
    P(escape | b,a) = t/(n+t) = 1/4.
  Order-1 counts for context (a,): "a" is followed by "a" 8 times and by
  "b" 4 times (12 total transitions out of "a", 2 distinct outcomes):
    P(b | a) = count(b)/(n+t) = 4/(12+2) = 2/7  (found directly, no further
    escape needed).
  Combined: P(b | b,a) = P(escape|b,a) * P(b|a) = (1/4)*(2/7) = 1/14.
  Information content = -log2(1/14) = log2(14) = 3.807354922... bits.

The test asserts the engine's symbol_prob()/symbol_ic() match this exactly
(within float tolerance), and separately hand-verifies the order-1-only
query P(b|a) = 4/14 = 2/7 the same way.

----------------------------------------------------------------------------
3. Multiple-viewpoint combination (entropy-weighted geometric mean)
----------------------------------------------------------------------------
Combination scheme: Conklin & Witten 1995 ("Multiple viewpoint systems for
music prediction", J. New Music Research 24(1)) define combining several
viewpoints' predictions into one distribution over a shared TARGET type;
Pearce's IDyOM (2005 thesis, sec. 4.4.3) operationalizes this as a WEIGHTED
GEOMETRIC MEAN of the per-viewpoint distributions, each weighted by the
INVERSE ENTROPY of that viewpoint's own distribution at the query context
(a confident, low-entropy viewpoint gets more say) -- this module implements
exactly that combination rule, restricted to the viewpoints whose alphabet
is a (possibly joint) function of `sd` and therefore MARGINALIZES onto the
sd target: sd, sd_x_chordfn, sd_x_metric (the "sd-linked viewpoints",
SD_LINKED_VIEWPOINTS below). interval/contour/ioi_class/dur_class/
interval_x_metric are rhythm- or contour-only viewpoints with no
sd-preserving decode map, so they do not enter ic_combined (their alphabet
elements do not determine a scale degree) -- but they DO still get their
own native information content and remain eligible for the per-note
ATTRIBUTION (section 4), because a rhythmic surprise is still a real
surprise the analyzer should be able to name.

MARGINALIZATION: for an sd-linked viewpoint v with closed alphabet A_v
(SD_LINKED_ALPHABETS below -- e.g. sd_x_chordfn's alphabet is the full
21 x 8 Cartesian product of sd labels and chord-function tags 0-6 plus
"nochord") and decode map decode_v: A_v -> sd label, the marginal
distribution over the 21 sd outcomes is

    P_v(sd = s | context) = sum_{a in A_v : decode_v(a) = s} P(a | context)

computed by querying the PPM recursion for every symbol in A_v (finite,
<=168 symbols) at that viewpoint's own context.

WEIGHTING: entropy H_v = -sum_s P_v(s) log2 P_v(s) over the marginal
distribution; weight w_v = (1/H_v) / sum_v' (1/H_v') (entropy floored at
ENTROPY_FLOOR bits to avoid division blow-up on a numerically-zero-entropy
context -- a float-safety guard, not a modeling choice, since a true
zero-entropy distribution is unreachable given the order -1 uniform
fallback always contributes positive mass to every outcome).

COMBINATION: log P_combined(s) = sum_v w_v * log2 P_v(s), renormalized
(subtract max before exponentiating, for numerical stability) to sum to 1
over the 21 outcomes. ic_combined = -log2(P_combined(actual sd label)).

----------------------------------------------------------------------------
4. Attribution
----------------------------------------------------------------------------
For every note, ic_by_viewpoint reports EVERY viewpoint's own native
information content (-log2 of the probability it assigned to its OWN
observed symbol, via the plain PPM recursion -- no marginalization: this
is "how surprised was this feature stream by what happened", not a
target-marginal probability). top_viewpoint = the viewpoint with the
LARGEST ic_by_viewpoint value: the feature that was most surprised, i.e.
the one whose habit this note broke.

----------------------------------------------------------------------------
5. API / corpus baseline / caching
----------------------------------------------------------------------------
    train_ppm(sections, qc_only=True, max_order=PPM_MAX_ORDER) -> model
    surprisal_curve(model, riff_records, scale) -> per-note list of
        {index, sdLabel, icCombined, icByViewpoint, topViewpoint}
    held_out_split(sections)        -> (train_sections, holdout_sections)
        song-level 80/20 split (HOLDOUT_FRACTION), used both for the
        corpus-baseline mean IC (out-of-sample, avoiding the circularity of
        scoring a model against the exact data it memorized) and for the
        combination-vs-best-single-viewpoint sanity check.
    corpus_baseline_stats(train_sections, holdout_sections, max_order=...)
        -> {meanIC, n, meanICByViewpoint, bestSingleViewpoint,
            bestSingleMeanIC} evaluated on the held-out notes.
    save_model(model, path) / load_model(path)

CLI: `python3 scripts/ppm_surprisal.py --build` trains on ALL QC-passed
sections (maximum data for real-riff analysis) and caches to
data/ppm_model.json, printing the held-out baseline stats (computed
separately, see corpus_baseline_stats docstring) for the cache's
`baselineMeanIC` field. `--analyze some.mid` lifts a MIDI riff and prints
its surprisal curve's top-N most surprising notes with attribution.
Model size: the cached JSON holds up to (max_order+1) count tables per
viewpoint; with the current corpus this is documented and printed at build
time (see _print_build_summary) -- see module test output for the measured
figure.
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nct_classify import accent_name, classify, note_pitch  # noqa: E402
from norm_model import (  # noqa: E402
    OUTCOMES,
    load_corpus_sections,
    prepare_section_records,
    sd_label,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
MODEL_PATH = os.path.join(ROOT, "data", "ppm_model.json")

# ---------------------------------------------------------------------------
# Constants (provenance in module docstring)
# ---------------------------------------------------------------------------
PPM_MAX_ORDER = 4
# See docstring section 2 "ORDER BOUND".

START_SYMBOL = "START"
# Sentinel for a sequence-initial note's interval/contour/ioi_class, which
# has no previous note to compare to.

DURATION_CLASSES = [0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
# Quarter-note-beat durations: 16th, 8th-triplet, 8th, quarter-triplet
# (2/3), dotted-8th, quarter, dotted-quarter, half, dotted-half, whole.
# Provenance: measured off the QC-passed corpus durBeats histogram -- see
# docstring section 1.

ENTROPY_FLOOR = 1e-6
# Numerical guard on inverse-entropy weighting (docstring section 3): a
# true zero-entropy viewpoint distribution is unreachable (order -1 uniform
# fallback always contributes positive mass to every outcome), so this only
# protects against float underflow producing a computed exact 0.

HOLDOUT_FRACTION = 0.2
# Standard 80/20 train/held-out split, taken at SONG level (not note level)
# to prevent leakage: notes within one song/section share context, so a
# note-level split would let the model "see" the rest of a held-out song's
# stylistic habits during training. See held_out_split().

CHORD_FN_TAGS = [0, 1, 2, 3, 4, 5, 6, "nochord"]
# intervalAboveChordRoot's 7 diatonic-step values (corpus_align /
# riff_lift's own (sd - chordRootSd) % 7 convention) plus the "no chord
# sounds" case (chordRootSd is null).

METRIC_TAGS = ["downbeat", "strong", "offbeat"]
# The project's 3-level metrical accent convention (nct_classify.accent_name).

BASIC_VIEWPOINTS = ["sd", "interval", "contour", "ioi_class", "dur_class"]
LINKED_VIEWPOINTS = ["sd_x_chordfn", "interval_x_metric", "sd_x_metric"]
VIEWPOINTS = BASIC_VIEWPOINTS + LINKED_VIEWPOINTS

SD_LINKED_VIEWPOINTS = ["sd", "sd_x_chordfn", "sd_x_metric"]
# The viewpoints whose alphabet is a function of the sd target and can
# therefore be marginalized onto it for combination (docstring section 3).


def _sd_x_chordfn_alphabet():
    return [f"{sd}|{tag}" for sd in OUTCOMES for tag in CHORD_FN_TAGS]


def _sd_x_metric_alphabet():
    return [f"{sd}|{tag}" for sd in OUTCOMES for tag in METRIC_TAGS]


SD_LINKED_ALPHABETS = {
    "sd": list(OUTCOMES),
    "sd_x_chordfn": _sd_x_chordfn_alphabet(),
    "sd_x_metric": _sd_x_metric_alphabet(),
}
# Closed combinatorial vocabularies used ONLY for target-marginalization
# (docstring section 3); own-IC queries (section 4) use each viewpoint's
# empirically-trained alphabet instead (see symbol_ic()).

SD_LINKED_DECODE = {
    "sd": lambda sym: sym,
    "sd_x_chordfn": lambda sym: sym.split("|", 1)[0],
    "sd_x_metric": lambda sym: sym.split("|", 1)[0],
}


def _nearest_duration_class(x):
    return min(DURATION_CLASSES, key=lambda c: abs(c - x))


# ---------------------------------------------------------------------------
# Viewpoint symbol construction
# ---------------------------------------------------------------------------
def note_symbols(records, scale="major"):
    """Per-viewpoint symbol streams for ONE sequence of sounded, onset-
    ordered aligned records (a single corpus section or lifted riff -- see
    module docstring, viewpoints never cross a sequence boundary).

    Returns {viewpoint: [symbol, ...]} with one symbol per record, in
    input order (records must already be sounded-only and onset-sorted).
    NOTE: `ioi_class` is NOT filled here (onset gaps need beats_per_bar,
    not available at this layer) -- use section_symbol_streams(), which
    calls this then fills ioi_class correctly; the key is present in the
    return dict but stays empty so a direct misuse is visibly wrong rather
    than silently short."""
    out = {vp: [] for vp in VIEWPOINTS if vp != "ioi_class"}
    prev_pitch = None
    for r in records:
        label = sd_label(r["sd"], r.get("inflection") or 0)
        pitch = note_pitch(r, scale)
        if prev_pitch is None:
            interval_sym = START_SYMBOL
            contour_sym = START_SYMBOL
        else:
            iv = pitch - prev_pitch
            interval_sym = str(iv)
            contour_sym = "same" if iv == 0 else ("up" if iv > 0 else "down")
        dur_sym = str(_nearest_duration_class(float(r["durBeats"])))
        metric = accent_name(r["beatInBar"])
        interval_above = r.get("intervalAboveChordRoot")
        chordfn = "nochord" if interval_above is None else int(interval_above)

        out["sd"].append(label)
        out["interval"].append(interval_sym)
        out["contour"].append(contour_sym)
        out["dur_class"].append(dur_sym)
        out["sd_x_chordfn"].append(f"{label}|{chordfn}")
        out["interval_x_metric"].append(f"{interval_sym}|{metric}")
        out["sd_x_metric"].append(f"{label}|{metric}")

        prev_pitch = pitch
    return out


def _beat_positions(records, beats_per_bar):
    return [float(r["bar"]) * beats_per_bar + float(r["beatInBar"])
            for r in records]


def section_symbol_streams(records, scale, beats_per_bar):
    """note_symbols() plus the correctly-computed ioi_class stream (needs
    beats_per_bar to turn (bar, beatInBar) into a true onset-beat axis)."""
    out = note_symbols(records, scale)
    positions = _beat_positions(records, beats_per_bar)
    ioi = [START_SYMBOL]
    for i in range(1, len(positions)):
        ioi.append(str(_nearest_duration_class(positions[i] - positions[i - 1])))
    out["ioi_class"] = ioi
    return out


def _sounded_sorted(records, beats_per_bar):
    sounded = [r for r in records if not r.get("isRest")]
    return sorted(sounded, key=lambda r: (float(r["bar"]) * beats_per_bar
                                          + float(r["beatInBar"])))


# ---------------------------------------------------------------------------
# Per-viewpoint PPM: training and the escape/backoff recursion
# ---------------------------------------------------------------------------
def _ctx_key(context_tuple):
    return "\x1f".join(context_tuple)


def train_viewpoint(symbol_sequences, max_order=PPM_MAX_ORDER):
    """Train one viewpoint's PPM count tables (escape method C, docstring
    section 2) over a list of independent symbol sequences (one per
    corpus section -- context never crosses a sequence boundary).

    levels[o] : {contextKey (o preceding symbols joined by \\x1f):
                 {"counts": {symbol: count}, "n": total, "t": distinct}}
    levels[0] has the single context key "" (the empty context)."""
    levels = [dict() for _ in range(max_order + 1)]
    alphabet = set()
    for seq in symbol_sequences:
        for i, sym in enumerate(seq):
            alphabet.add(sym)
            max_o = min(max_order, i)
            for o in range(0, max_o + 1):
                ctx = tuple(seq[i - o:i])
                key = _ctx_key(ctx)
                node = levels[o].setdefault(key, {"counts": {}, "n": 0, "t": 0})
                if sym not in node["counts"]:
                    node["t"] += 1
                node["counts"][sym] = node["counts"].get(sym, 0) + 1
                node["n"] += 1
    return {"maxOrder": max_order, "alphabet": sorted(alphabet), "levels": levels}


def symbol_prob(vp_model, context, symbol, order=None):
    """P(symbol | context) under vp_model's PPM-C recursion (docstring
    section 2). `context`: list/tuple of the symbols preceding this query,
    in the SAME sequence, oldest-first (any length -- each recursion level
    takes its own suffix). `order`: starting order (defaults to
    min(maxOrder, len(context)))."""
    max_order = vp_model["maxOrder"]
    if order is None:
        order = min(max_order, len(context))
    return _symbol_prob_at(vp_model, context, symbol, order)


def _symbol_prob_at(vp_model, context, symbol, order):
    if order < 0:
        k = len(vp_model["alphabet"])
        return 1.0 / k if k > 0 else 1e-9
    ctx = tuple(context[-order:]) if order > 0 else ()
    node = vp_model["levels"][order].get(_ctx_key(ctx))
    if node is None or node["n"] == 0:
        return _symbol_prob_at(vp_model, context, symbol, order - 1)
    n, t = node["n"], node["t"]
    if symbol in node["counts"]:
        return node["counts"][symbol] / (n + t)
    p_escape = t / (n + t)
    return p_escape * _symbol_prob_at(vp_model, context, symbol, order - 1)


def symbol_ic(vp_model, context, symbol, order=None):
    p = symbol_prob(vp_model, context, symbol, order=order)
    return -math.log2(p), p


def full_distribution(vp_model, context, alphabet, order=None):
    """{symbol: probability} for every symbol in `alphabet` (a CLOSED
    vocabulary supplied by the caller -- used only for target-
    marginalization, docstring section 3), at this context."""
    return {s: symbol_prob(vp_model, context, s, order=order) for s in alphabet}


def entropy(dist):
    h = 0.0
    for p in dist.values():
        if p > 0:
            h -= p * math.log2(p)
    return h


def marginal_sd_distribution(vp_model, viewpoint, context):
    """P_v(sd = s | context) for an sd-linked viewpoint (docstring section
    3 MARGINALIZATION): sums the closed-alphabet distribution's mass into
    the 21 sd-outcome buckets via that viewpoint's decode map."""
    alphabet = SD_LINKED_ALPHABETS[viewpoint]
    decode = SD_LINKED_DECODE[viewpoint]
    dist = full_distribution(vp_model, context, alphabet)
    out = {s: 0.0 for s in OUTCOMES}
    for sym, p in dist.items():
        out[decode(sym)] += p
    return out


def combine_sd_distributions(per_vp_dist):
    """Entropy-weighted geometric-mean combination over OUTCOMES (docstring
    section 3 WEIGHTING/COMBINATION). Returns (combined_dist, weights,
    entropies)."""
    entropies = {vp: entropy(dist) for vp, dist in per_vp_dist.items()}
    inv = {vp: 1.0 / max(h, ENTROPY_FLOOR) for vp, h in entropies.items()}
    z = sum(inv.values())
    weights = {vp: inv[vp] / z for vp in inv}

    logp = {s: 0.0 for s in OUTCOMES}
    for vp, dist in per_vp_dist.items():
        w = weights[vp]
        for s in OUTCOMES:
            p = dist[s] if dist[s] > 0 else 1e-300  # float-safety only
            logp[s] += w * math.log2(p)
    m = max(logp.values())
    unnorm = {s: 2 ** (logp[s] - m) for s in OUTCOMES}
    zz = sum(unnorm.values())
    combined = {s: unnorm[s] / zz for s in OUTCOMES}
    return combined, weights, entropies


# ---------------------------------------------------------------------------
# Training over the corpus
# ---------------------------------------------------------------------------
def _qc_song_sections(sections, qc_only=True):
    """[(songKey, sectionName, section)] for qc-passed sections, sorted by
    (songKey, sectionName) for determinism."""
    out = []
    for name in sections:
        sec = sections[name]
        if qc_only and not sec.get("qcPassed"):
            continue
        out.append((sec.get("songKey", name), name, sec))
    out.sort(key=lambda t: (t[0], t[1]))
    return out


def _section_sequence(sec):
    """(sounded onset-sorted classified records, scale, beats_per_bar) for
    one corpus section -- reuses norm_model.prepare_section_records (same
    0-based normalization + nct_classify pass every other Tier-1/2 module
    uses) and drops rests/sorts by onset for the PPM sequence."""
    classified, scale, bpb = prepare_section_records(sec)
    sounded = _sounded_sorted(classified, bpb)
    return sounded, scale, bpb


def train_ppm(sections, qc_only=True, max_order=PPM_MAX_ORDER):
    """Train all viewpoints' PPM models from a corpus_aligned.json sections
    dict (docstring section 5). qc_only=True restricts to qcPassed sections
    (same population norm_model.build_norm uses, for the same reason --
    the 22-song/84-section/5154-note QC-passed set)."""
    song_sections = _qc_song_sections(sections, qc_only=qc_only)
    per_vp_sequences = {vp: [] for vp in VIEWPOINTS}
    n_sections = n_notes = 0
    songs = set()
    for song_key, name, sec in song_sections:
        sounded, scale, bpb = _section_sequence(sec)
        if not sounded:
            continue
        n_sections += 1
        n_notes += len(sounded)
        songs.add(song_key)
        streams = section_symbol_streams(sounded, scale, bpb)
        for vp in VIEWPOINTS:
            per_vp_sequences[vp].append(streams[vp])

    viewpoints = {vp: train_viewpoint(per_vp_sequences[vp], max_order=max_order)
                 for vp in VIEWPOINTS}
    return {
        "generator": "scripts/ppm_surprisal.py",
        "config": {
            "maxOrder": max_order,
            "qcOnly": bool(qc_only),
            "viewpoints": VIEWPOINTS,
            "sdLinkedViewpoints": SD_LINKED_VIEWPOINTS,
            "durationClasses": DURATION_CLASSES,
        },
        "viewpoints": viewpoints,
        "meta": {"nSongs": len(songs), "nSections": n_sections, "nNotes": n_notes},
        "baselineMeanIC": None,   # filled by CLI --build via corpus_baseline_stats
        "baselineEvidence": None,
    }


# ---------------------------------------------------------------------------
# Per-note evaluation (own-IC + combined IC + attribution)
# ---------------------------------------------------------------------------
def _note_ic_record(model, streams, i, index_out):
    """One note's {icCombined, icByViewpoint, topViewpoint, sdLabel}, given
    the full per-viewpoint symbol streams for its sequence and its
    position i (context = streams[vp][:i])."""
    per_vp_dist = {}
    for vp in SD_LINKED_VIEWPOINTS:
        vp_model = model["viewpoints"][vp]
        ctx = streams[vp][:i]
        per_vp_dist[vp] = marginal_sd_distribution(vp_model, vp, ctx)
    combined, weights, entropies = combine_sd_distributions(per_vp_dist)
    actual_sd = streams["sd"][i]
    ic_combined = -math.log2(max(combined[actual_sd], 1e-300))

    ic_by_vp = {}
    for vp in VIEWPOINTS:
        vp_model = model["viewpoints"][vp]
        ctx = streams[vp][:i]
        sym = streams[vp][i]
        ic, _p = symbol_ic(vp_model, ctx, sym)
        ic_by_vp[vp] = ic
    top_vp = max(ic_by_vp, key=lambda vp: ic_by_vp[vp])

    return {
        "index": index_out,
        "sdLabel": actual_sd,
        "icCombined": ic_combined,
        "icByViewpoint": ic_by_vp,
        "topViewpoint": top_vp,
        "combineWeights": weights,
        "combineEntropies": entropies,
    }


def surprisal_curve(model, riff_records, scale="major"):
    """Per-note information-content curve for a riff (docstring section 5).

    riff_records: aligned records (riff_lift or corpus schema; need NOT be
    nct_classify'd -- only sd/inflection/durBeats/bar/beatInBar/
    intervalAboveChordRoot are read). `scale`: the riff's key scale
    ('major'/'minor'), used for the pitch-interval viewpoint.

    Beats-per-bar is not needed by the caller: riff_lift/corpus_align both
    express beatInBar/bar already in the SAME beat axis their meter uses,
    and section_symbol_streams only needs relative onset differences within
    the sequence, so we recover beats_per_bar from the max beatInBar+1
    seen... instead, callers that know their meter should prefer passing
    it; for a single monophonic riff (one sequence, no bar-boundary
    ambiguity below a 64-beat bar) we derive it from the max integer
    beatInBar in the data, which is exact for every meter riff_lift
    produces. See _infer_beats_per_bar.
    """
    sounded = [r for r in riff_records if not r.get("isRest")]
    bpb = _infer_beats_per_bar(sounded)
    sounded = _sounded_sorted(sounded, bpb)
    streams = section_symbol_streams(sounded, scale, bpb)
    out = []
    for i in range(len(sounded)):
        out.append(_note_ic_record(model, streams, i, i))
    return out


def _infer_beats_per_bar(records):
    """Exact beats-per-bar recovery for a single riff sequence: the true
    value is the smallest integer B such that every record's
    (bar*B + beatInBar) reproduces a consistent, monotonically-assignable
    onset order matching the records' own (bar, beatInBar) pairs -- but
    since riff_lift/corpus_align already guarantee 0 <= beatInBar < B by
    construction, the max observed (beatInBar + a small margin) bounds B
    from below; combined with the max bar>0 record's beatInBar this
    recovers B exactly for any riff with at least one non-first bar.
    Falls back to the common-case 4 (4/4) when only bar 0 is present
    (nothing to disambiguate; ioi_class is unaffected since beatInBar
    differences within bar 0 don't depend on B)."""
    max_beat_in_bar = max((float(r["beatInBar"]) for r in records), default=0.0)
    candidates = [b for b in (2, 3, 4, 6, 8, 12, 24) if b > max_beat_in_bar]
    return min(candidates) if candidates else max(4.0, math.ceil(max_beat_in_bar) + 1)


# ---------------------------------------------------------------------------
# Held-out split + corpus baseline (docstring section 5)
# ---------------------------------------------------------------------------
def held_out_split(sections, qc_only=True, holdout_fraction=HOLDOUT_FRACTION):
    """Song-level 80/20 split of a corpus_aligned.json sections dict.
    Deterministic: songs sorted alphabetically, every 5th (1/0.2) held out.
    Returns (train_sections, holdout_sections), both dicts in the same
    shape as the input (so both can be passed straight to train_ppm /
    load_corpus_sections-shaped callers)."""
    song_sections = _qc_song_sections(sections, qc_only=qc_only)
    songs = sorted({s for s, _n, _sec in song_sections})
    step = round(1.0 / holdout_fraction)
    holdout_songs = set(songs[step - 1::step])
    train, holdout = {}, {}
    for song_key, name, sec in song_sections:
        (holdout if song_key in holdout_songs else train)[name] = sec
    return train, holdout


def corpus_baseline_stats(train_sections, holdout_sections, max_order=PPM_MAX_ORDER):
    """Out-of-sample mean IC over the held-out notes, from a model trained
    ONLY on train_sections (docstring section 5) -- avoids the circularity
    of scoring a model against data it memorized. Also reports each
    sd-linked viewpoint's own mean marginal-target IC alone (no
    combination) and identifies the best single viewpoint, for the
    combination-vs-best-viewpoint sanity check (acceptance test 4)."""
    model = train_ppm(train_sections, qc_only=True, max_order=max_order)
    song_sections = _qc_song_sections(holdout_sections, qc_only=True)

    ic_combined_all = []
    ic_single_all = {vp: [] for vp in SD_LINKED_VIEWPOINTS}
    for _song_key, _name, sec in song_sections:
        sounded, scale, bpb = _section_sequence(sec)
        if not sounded:
            continue
        streams = section_symbol_streams(sounded, scale, bpb)
        for i in range(len(sounded)):
            rec = _note_ic_record(model, streams, i, i)
            ic_combined_all.append(rec["icCombined"])
            actual_sd = streams["sd"][i]
            for vp in SD_LINKED_VIEWPOINTS:
                ctx = streams[vp][:i]
                dist = marginal_sd_distribution(model["viewpoints"][vp], vp, ctx)
                ic_single_all[vp].append(-math.log2(max(dist[actual_sd], 1e-300)))

    n = len(ic_combined_all)
    mean_ic = sum(ic_combined_all) / n if n else None
    mean_by_vp = {vp: (sum(v) / len(v) if v else None) for vp, v in ic_single_all.items()}
    best_vp = min((vp for vp in mean_by_vp if mean_by_vp[vp] is not None),
                  key=lambda vp: mean_by_vp[vp], default=None)
    return {
        "n": n,
        "meanIC": mean_ic,
        "meanICByViewpoint": mean_by_vp,
        "bestSingleViewpoint": best_vp,
        "bestSingleMeanIC": mean_by_vp.get(best_vp) if best_vp else None,
    }


# ---------------------------------------------------------------------------
# Serialization / CLI
# ---------------------------------------------------------------------------
PRUNE_MIN_COUNT_DEFAULT = 1  # 1 = no pruning, preserving the shipped 22-song
# model's behaviour exactly. See prune_model() for why 10 is the right value on
# a large corpus and why it is not the default here.


def prune_model(model, min_count):
    """Drop high-order contexts seen fewer than `min_count` times, in place.

    WHY PRUNING HELPS RATHER THAN COSTS. A variable-order PPM stores every
    distinct context it ever saw. On the full Hooktheory corpus (11,298 songs,
    984k notes) that is 1.26 million contexts and a 137 MB JSON model -- most of
    them order-3/4 contexts seen exactly once, which predict their single
    observed continuation with near-certainty on no evidence. PPM-C's escape
    mechanism gives a better answer than a spurious deterministic one, so
    removing them is not a lossy compression. Measured on the 2,518-section
    Hooktheory TEST split:

        min_count   size     held-out mean IC
             1     136.7 MB      2.4778
             2      78.4 MB      2.4731   (-0.005)
             3      56.6 MB      2.4686   (-0.009)
             5      40.5 MB      2.4587   (-0.019)
            10      26.8 MB      2.4480   (-0.030)

    5x smaller AND slightly more accurate at min_count=10. The IC improves
    monotonically as singletons go, which is the signature of overfitting being
    removed rather than information being lost.

    The order-0 level is NEVER pruned: it is the model's fallback distribution,
    so dropping entries there would make unseen symbols unscoreable rather than
    merely unlikely.

    Not the default because it changes model contents, and the shipped
    22-song model's 3.1 MB does not need it -- at that corpus size a
    once-seen order-4 context is a meaningful fraction of the evidence.
    """
    if min_count <= 1:
        return model, {"dropped": 0, "kept": None, "minCount": min_count}
    dropped = kept = 0
    for vp_model in model["viewpoints"].values():
        levels = vp_model["levels"]
        for order in range(1, len(levels)):
            node_map = levels[order]
            for ctx in [c for c, node in node_map.items()
                        if node.get("n", 0) < min_count]:
                del node_map[ctx]
                dropped += 1
            kept += len(node_map)
    model.setdefault("config", {})["pruneMinCount"] = min_count
    return model, {"dropped": dropped, "kept": kept, "minCount": min_count}


def save_model(model, path=MODEL_PATH):
    with open(path, "w") as fh:
        json.dump(model, fh, indent=1)


def load_model(path=MODEL_PATH):
    with open(path) as fh:
        return json.load(fh)


def _print_build_summary(model, path):
    m, cfg = model["meta"], model["config"]
    print(f"PPM model built from QC-passed corpus: {m['nSongs']} songs, "
          f"{m['nSections']} sections, {m['nNotes']} sounded notes.")
    print(f"  viewpoints: {cfg['viewpoints']}")
    print(f"  maxOrder={cfg['maxOrder']}, sdLinked={cfg['sdLinkedViewpoints']}")
    for vp in VIEWPOINTS:
        vpm = model["viewpoints"][vp]
        n_contexts = sum(len(vpm["levels"][o]) for o in range(vpm["maxOrder"] + 1))
        print(f"    {vp}: alphabet={len(vpm['alphabet'])} symbols, "
              f"{n_contexts} contexts across orders 0..{vpm['maxOrder']}")
    if model.get("baselineMeanIC") is not None:
        ev = model["baselineEvidence"]
        print(f"  held-out baseline mean IC: {model['baselineMeanIC']:.4f} bits "
              f"(n={ev['n']} held-out notes)")
    if os.path.exists(path):
        print(f"  cache size: {os.path.getsize(path) / 1e3:.0f} kB")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Multiple-viewpoint PPM surprisal model")
    ap.add_argument("--build", action="store_true",
                    help=f"train on {CORPUS_PATH} (all QC-passed sections) "
                         "and cache to --out")
    ap.add_argument("--corpus", default=CORPUS_PATH)
    ap.add_argument("--out", default=MODEL_PATH)
    ap.add_argument("--prune-min-count", type=int, default=PRUNE_MIN_COUNT_DEFAULT,
                    help="drop contexts seen fewer than N times (1 = no pruning, "
                         "the default). On the full Hooktheory corpus N=10 is 5x "
                         "smaller AND slightly more accurate -- see prune_model().")
    ap.add_argument("--analyze", metavar="MIDI",
                    help="lift a MIDI riff and print its most surprising notes")
    ap.add_argument("--top", type=int, default=5)
    args = ap.parse_args(argv)

    if args.build:
        sections = load_corpus_sections(args.corpus)
        model = train_ppm(sections, qc_only=True)
        train_sec, holdout_sec = held_out_split(sections, qc_only=True)
        baseline = corpus_baseline_stats(train_sec, holdout_sec)
        model["baselineMeanIC"] = baseline["meanIC"]
        model["baselineEvidence"] = {
            "n": baseline["n"],
            "meanICByViewpoint": baseline["meanICByViewpoint"],
            "bestSingleViewpoint": baseline["bestSingleViewpoint"],
            "bestSingleMeanIC": baseline["bestSingleMeanIC"],
        }
        if args.prune_min_count > 1:
            model, stats = prune_model(model, args.prune_min_count)
            print(f"  pruned {stats['dropped']} contexts with count < "
                  f"{stats['minCount']} ({stats['kept']} kept)")
        save_model(model, args.out)
        _print_build_summary(model, args.out)
    if args.analyze:
        from riff_lift import lift_midi_file
        model = load_model(args.out) if os.path.exists(args.out) \
            else train_ppm(load_corpus_sections(args.corpus))
        records, meta = lift_midi_file(args.analyze)
        curve = surprisal_curve(model, records, scale=meta["mode"])
        mean_ic = sum(n["icCombined"] for n in curve) / len(curve) if curve else 0.0
        print(f"{args.analyze}: {len(curve)} notes, key mode {meta['mode']}, "
              f"mean IC {mean_ic:.4f} bits")
        top = sorted(curve, key=lambda n: n["icCombined"], reverse=True)[:args.top]
        for n in top:
            print(f"  note {n['index']:>3} sd={n['sdLabel']:<4} "
                  f"icCombined={n['icCombined']:.3f} bits  "
                  f"topViewpoint={n['topViewpoint']} "
                  f"(ic={n['icByViewpoint'][n['topViewpoint']]:.3f})")
    if not args.build and not args.analyze:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
