#!/usr/bin/env python3
"""
motif.py -- the motif transformation algebra, weighted by what the corpus
actually does rather than by the textbook.

ROADMAP Phase 4.2.  PPM produces locally-plausible, globally-aimless melodies;
that is the known failure mode of every n-gram melody model and it is exactly
what separates "generated" from "composed".  The fix is an explicit symbolic
layer above the sampler: generate one seed cell, then DEVELOP it, so that
material recurs on purpose instead of by chance.

WHAT THE CORPUS SAYS ABOUT THE PLAN'S LIST
==========================================
ROADMAP 4.2 enumerates six transformations -- "diatonic transposition,
inversion, retrograde-rhythm, augmentation/diminution, tail variation,
sequence".  That is a textbook list, so it was measured before it was
implemented, over every 2-bar window pair inside the 84 QC-passed sections of
data/corpus_aligned.json (1,255 pairs).  `python scripts/motif.py --measure`
reproduces the table:

    relation                pairs   sections having it
    literal repeat           5.5%      41.7%     <- the dominant device
    same rhythm, new pitch   4.3%      33.3%     <- NOT IN THE PLAN'S LIST
    tail variation           2.8%      20.2%
    diatonic transposition   0.3%       1.2%     <- 1 section of 84
    sequence                 0.2%       1.2%     <- 1 section of 84
    inversion                0.0%       0.0%
    retrograde (pitch)       0.0%       0.0%
    augmentation/diminution  0.0%       0.0%

Exact-match tests can manufacture a zero, so each transformation was re-tested
GRADED (LCS similarity under the transformation) against a null of window pairs
drawn from DIFFERENT songs.  A device the corpus really uses must beat that
baseline; one it does not will sit on it however the tail looks:

    transformation        within-p90   null-p90     lift   exact within/null
    identity(rhythm)          1.000      0.583    +0.417   10.12% / 0.08%
    identity(pitch)           0.833      0.500    +0.333    6.14% / 0.00%
    retrograde-rhythm         0.750      0.583    +0.167    2.15% / 0.08%
    inversion                 0.600      0.500    +0.100    0.00% / 0.00%
    retrograde(pitch)         0.583      0.500    +0.083    0.08% / 0.00%
    augmentation              0.400      0.455    -0.055    0.00% / 0.08%
    diminution                0.444      0.444    +0.000    0.00% / 0.00%

Inversion, retrograde and retro-inversion all land at the SAME +0.04 median
lift, which is the signature of a generic "these two windows share note
material" effect rather than of a transformational relation, and their exact
rate equals the cross-song null.  And retrograde-rhythm's apparent 2.15% is an
artifact: all 27 exact matches are PALINDROMIC cells, so they are identity
matches wearing a retrograde label -- genuinely retrograde pairs, 0.

So this module implements the three devices the corpus uses, plus diatonic
transposition (rare, but it does occur and it is the one classical device with
a non-zero section count).  Inversion, retrograde and augmentation/diminution
are deliberately ABSENT.  Implementing a transformation the corpus never uses
and then never selecting it is worse than not implementing it: it reads as
capability and measures as nothing.

WHY 2 BARS
==========
The same measurement at both window sizes.  At 2 bars the best-matching pair in
a section has median combined similarity 0.909 and 60.7% of sections contain
two windows with byte-identical onset patterns; at 4 bars those fall to 0.750
and 19.0%.  Pop repeats at the 2-bar cell, and ROADMAP 4.1's "2/4-bar units in
antecedent/consequent relation" is right about the unit.

WHY THE TARGET IS TWO-SIDED, AND WHY IT IS A MAX AND NOT A MEAN
===============================================================
The first measurement of this looked like a refutation -- mean pairwise
similarity across a section is only 0.409, which reads as "the corpus barely
repeats".  It was a normalisation artifact twice over: similarity divided by
the LONGER phrase penalises unequal-length pairs by construction, and a mean
over all pairs of a 5-phrase section averages the one real repeat against nine
pairs that were never meant to match.  Corrected (LCS, best pair per section),
the corpus repeats hard: median 0.909.

That is why `section_repetition()` reports BOTH the max and the mean, and why
`repetition_cost()` is two-sided on each.  A section whose max is low has no
hook; a section whose MEAN is high is one cell looped eight times, which
satisfies "repetition" and is not music.  Bounding only the max is precisely
the Goodhart hole this project keeps finding, so both ends are bounded -- the
same shape as ic_profile.py's IC bands, one layer up.

The bands are MEASURED AT RUN TIME by `corpus_repetition_profile()` and are
deliberately not pinned in targets.py.  Two reasons.  They are a function of
the window definition that lives in THIS module, so a pinned band would
silently become a band around an old definition of "window" the moment
WINDOW_BARS changed.  And targets.py is the published scorer: adding a metric
there changes the composite every document in the repo quotes, which is a
Phase 2-scale decision and not something a form layer should do on its way
past.  This is a generation-time target that is reported, exactly as Phase 3.4
treats the IC profile.

RHYTHM IS PRESERVED BY EVERY TRANSFORMATION, AND THAT IS DELIBERATE
===================================================================
`literal`, `transposed`, `rhythm_kept` and `tail_varied` all emit the ORIGINAL
onsets.  This is not an oversight in tail_varied; it is what protects Phase
3.2's best result.  Five of the 28 scored metrics -- onset_density,
syncopation_index, dur_cv, mean_legato_ratio, pct_staccato -- are functions of
onset times alone, and melody_gen guarantees them by sampling a rhythm and
keeping only one already in band.  A developed section that re-sampled its
rhythm would void that guarantee for every section after the first, and it
would do so silently, because nothing downstream re-checks it.  Preserving the
onsets means a developed section inherits its parent's in-band rhythm by
construction, which is the same argument that made rhythm-first the right
order in the first place.

The cost is real and is stated rather than hidden: **43% of the corpus's own
tail variations DO change the rhythm** (15 of 35 pairs; the other 20 keep it).
So this module implements the 57% case.  It also means the similarity between a
section and its variation has a FLOOR of `IOI_WEIGHT` (0.5) -- the rhythm term
is 1.0 by construction -- so a reported A/A' similarity of 0.90 is 0.5 of
arithmetic plus 0.4 of actual contour agreement.  compose.py reports the contour
term separately for exactly that reason; a combined number alone would look like
strong motivic relation even when the pitches were unrelated.

RECORD CONVENTION
=================
0-based bar/beatInBar throughout -- the convention melody_gen emits and every
analysis module expects.  See melody_gen.py's RECORD CONVENTION note.

NO DEPENDENCY ON THE SAMPLER
============================
Transformations that need new pitches take a `resample` callback rather than
importing melody_gen, so the algebra is testable against a stub and the
dependency runs one way (compose -> motif, compose -> melody_gen).
"""
import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WINDOW_BARS = 2
# MEASURED, see WHY 2 BARS above. The unit at which this corpus repeats.

TAIL_KEEP_FRACTION = 0.6
# Fraction of a cell's notes held fixed by `tail_varied`. The corpus's tail
# variations were detected at >= 0.6 of the step sequence matching; below that
# the pair stops reading as a variation of the same cell and starts reading as
# a different cell that happens to share an opening.

IOI_WEIGHT = 0.5
# similarity() weights rhythm and pitch-contour agreement equally. The measured
# lifts are not equal -- rhythm identity beats the cross-song null by +0.417 at
# p90 and pitch-contour identity by +0.333 -- so an evidence-weighted version
# would put slightly more on rhythm. Left at 0.5 deliberately: the difference is
# inside the noise of an 84-section sample, and a weight fitted on the same 84
# sections that set the band would make the band self-confirming.

MIN_CELL_NOTES = 3
# Below three notes a "cell" has one interval and one IOI, so its similarity to
# anything is 0, 0.5 or 1 and carries no information.


# ---------------------------------------------------------------------------
# Features
# ---------------------------------------------------------------------------
def degree_position(rec):
    """Absolute diatonic degree position: (sd - 1) + 7 * octave.

    schema_mine._sd_step's convention, and the reason a step is measured in
    DEGREES rather than semitones: a diatonic third is one thing whether it
    spans 3 or 4 semitones, and a motif transposed diatonically keeps its
    degree-step sequence exactly while its semitone sequence changes."""
    return (rec["sd"] - 1) + 7 * (rec.get("octave") or 0)


def _sounded(records):
    return [r for r in records if not r.get("isRest")]


def cell_features(records, beats_per_bar=4):
    """{steps, iois, onsets, startDegree, n} for one cell.

    `onsets` are in 16th cells relative to the cell's FIRST note, so two cells
    at different points in the song compare as shapes rather than as positions.
    """
    rs = _sounded(records)
    if not rs:
        return {"steps": [], "iois": [], "onsets": [], "startDegree": None, "n": 0}
    t0 = rs[0]["bar"] * beats_per_bar + rs[0]["beatInBar"]
    onsets = [round((r["bar"] * beats_per_bar + r["beatInBar"] - t0) * 4)
              for r in rs]
    pos = [degree_position(r) for r in rs]
    return {
        "steps": [pos[i + 1] - pos[i] for i in range(len(pos) - 1)],
        "iois": [onsets[i + 1] - onsets[i] for i in range(len(onsets) - 1)],
        "onsets": onsets,
        "startDegree": pos[0],
        "n": len(rs),
    }


def _lcs_length(a, b):
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def _seq_sim(a, b):
    """Longest common subsequence, normalised by the LONGER sequence.

    Positional comparison (element i vs element i) was the first version and it
    is wrong for this job: a cell with one extra passing note shifts every later
    element and scores near zero against the cell it is obviously a variant of.
    LCS is insertion-tolerant, which is what "variation" means."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return _lcs_length(a, b) / max(len(a), len(b))


def similarity(a, b, ioi_weight=IOI_WEIGHT):
    """Combined rhythm/contour similarity of two feature dicts, in [0, 1].

    The SAME function measures the corpus and scores generated output. That is
    not tidiness: a generator whose target is computed differently from the
    corpus statistic it claims to match is measuring nothing, and this project
    has already been bitten by exactly that (melody_gen's onset_density used a
    different denominator from hitmetrics' until a cross-implementation test
    caught it)."""
    return (ioi_weight * _seq_sim(a["iois"], b["iois"])
            + (1.0 - ioi_weight) * _seq_sim(a["steps"], b["steps"]))


# ---------------------------------------------------------------------------
# Windows and the section-level statistic
# ---------------------------------------------------------------------------
def windows(records, beats_per_bar=4, bars=WINDOW_BARS, min_notes=MIN_CELL_NOTES):
    """Records grouped into fixed `bars`-bar windows, keyed by window index.

    Fixed windows rather than rest-delimited phrases, deliberately. Phrases are
    the right unit for the IC profile (a shape needs a boundary the listener
    hears) but the wrong one here: they vary in length, and a similarity
    normalised by the longer of two unequal phrases measures length as much as
    resemblance. A bar grid is the unit repetition is actually built on."""
    groups = {}
    for r in _sounded(records):
        groups.setdefault(r["bar"] // bars, []).append(r)
    return [(k, v) for k, v in sorted(groups.items()) if len(v) >= min_notes]


def section_repetition(records, beats_per_bar=4, bars=WINDOW_BARS):
    """{max, mean, median, nPairs, nWindows} over the section's window pairs.

    `max` is "does this section repeat anything at all"; `mean` is "does it
    repeat EVERYTHING", which is the degenerate direction. Both are needed --
    see the module docstring."""
    ws = windows(records, beats_per_bar, bars)
    feats = [cell_features(w, beats_per_bar) for _, w in ws]
    sims = [similarity(feats[i], feats[j])
            for i in range(len(feats)) for j in range(i + 1, len(feats))]
    if not sims:
        return {"max": None, "mean": None, "median": None,
                "nPairs": 0, "nWindows": len(feats)}
    return {"max": max(sims), "mean": sum(sims) / len(sims),
            "median": statistics.median(sims),
            "nPairs": len(sims), "nWindows": len(feats)}


# ---------------------------------------------------------------------------
# The corpus bands, measured at run time
# ---------------------------------------------------------------------------
BAND_LO_PCT, BAND_HI_PCT = 25, 75
# Interquartile range, the convention ic_profile.py uses for its measured bands
# and derive_targets.py uses for every band in targets.py.


def _quantile(values, pct):
    if not values:
        return float("nan")
    v = sorted(values)
    return v[min(int(len(v) * pct / 100.0), len(v) - 1)]


def corpus_repetition_profile(sections=None, bars=WINDOW_BARS, qc_only=True):
    """Measure the (max, mean) repetition bands from the corpus itself.

    Returns {'maxBand': (lo, hi), 'meanBand': (lo, hi), 'n': sections used,
             'windowBars': bars}.

    Recomputed rather than pinned: these numbers are a property of THIS
    module's window definition, so pinning them in source is how they would
    come to describe a definition that no longer exists."""
    from norm_model import load_corpus_sections, prepare_section_records
    if sections is None:
        sections = load_corpus_sections()
    maxes, means = [], []
    for sec in sections.values():
        if qc_only and not sec.get("qcPassed"):
            continue
        recs, _scale, bpb = prepare_section_records(sec)
        rep = section_repetition(recs, bpb, bars)
        if rep["max"] is None:
            continue
        maxes.append(rep["max"])
        means.append(rep["mean"])
    return {
        "maxBand": (_quantile(maxes, BAND_LO_PCT), _quantile(maxes, BAND_HI_PCT)),
        "meanBand": (_quantile(means, BAND_LO_PCT), _quantile(means, BAND_HI_PCT)),
        "n": len(maxes), "windowBars": bars,
    }


def _hinge(x, band):
    """0 inside the band, else distance outside it in band-widths.

    Same hinge shape search_objective.band_hinge and ic_profile._hinge use --
    flat inside, linear outside. A peaked reward inside a band claims a
    within-band resolution this data does not have."""
    if x is None:
        return None
    lo, hi = band
    width = (hi - lo) or 1.0
    if x < lo:
        return (lo - x) / width
    if x > hi:
        return (x - hi) / width
    return 0.0


def repetition_cost(records, beats_per_bar=4, profile=None, bars=WINDOW_BARS):
    """Two-sided cost of a section's repetition structure. 0 is in band.

    Returns {'cost', 'max', 'mean', 'maxCost', 'meanCost', 'nWindows'};
    'cost' is None when the section has fewer than two scorable windows, which
    sorts as unscorable rather than as free."""
    profile = profile or corpus_repetition_profile(bars=bars)
    rep = section_repetition(records, beats_per_bar, bars)
    if rep["max"] is None:
        return {"cost": None, **rep, "maxCost": None, "meanCost": None}
    mx = _hinge(rep["max"], profile["maxBand"])
    mn = _hinge(rep["mean"], profile["meanBand"])
    return {"cost": mx + mn, "maxCost": mx, "meanCost": mn, **rep}


# ---------------------------------------------------------------------------
# The algebra
# ---------------------------------------------------------------------------
TRANSFORMS = ("literal", "rhythm_kept", "tail_varied", "transposed")
# The four the corpus supports. Inversion / retrograde / augmentation /
# diminution are absent BY MEASUREMENT, not by omission -- see the module
# docstring. If a later corpus shows them, add them here and the selection
# weights below become a measurement rather than a list.

CORPUS_TRANSFORM_WEIGHTS = {
    # P(relation | the two cells ARE related), over the 162 related window pairs
    # in the 84 QC sections. `python scripts/motif.py --measure` prints the
    # counts these come from: literal 69, rhythm_kept 54, tail_varied 35,
    # transposed 4.
    #
    # THE CONDITIONING IS THE POINT. Three different statistics are available
    # here and only one of them answers the question a per-cell sampler asks:
    #
    #   pair rate        literal is 5.5% of ALL 1,255 window pairs -- dominated
    #                    by the 88.7% of pairs that are simply unrelated cells,
    #                    so it answers "how repetitive is a section", not
    #                    "which device is this repeat"
    #   section presence 41.7% of sections contain at least one literal pair --
    #                    a per-SECTION question answered with a per-CELL number
    #   related-pair     42.6% of RELATED pairs are literal  <- this one
    #
    # A caller developing one cell into its variant has already decided the two
    # will be related; what it needs is the distribution over HOW. That is the
    # third line. An earlier version of this table used section-presence rates
    # and described them in the comment as pair rates -- two wrong labels for
    # numbers that, by coincidence, land within 0.015 of the right ones
    # (0.432/0.346/0.210/0.012 against 0.426/0.333/0.216/0.025). The values
    # barely moved; the justification was wrong and would have stopped being
    # harmless the moment the corpus changed.
    "literal": 0.426,
    "rhythm_kept": 0.333,
    "tail_varied": 0.216,
    "transposed": 0.025,
}


def retime(records, bar_offset):
    """Copy a cell to a different bar. The identity transformation, moved.

    This is what makes a hook a hook: the chorus's cell is not regenerated per
    chorus, it is retimed. `hook_occurrences` counts interval+IOI n-grams, so a
    retimed copy is the same hook by construction -- see compose.py."""
    out = []
    for r in records:
        c = dict(r)
        c["bar"] = r["bar"] + bar_offset
        out.append(c)
    return out


def transpose_diatonic(records, steps, bar_offset=0):
    """Move a cell by `steps` diatonic degrees, keeping its step sequence.

    Inflection is DROPPED (set to 0). A diatonic transposition is defined by
    scale membership, so a b6 does not transpose to a b7 -- it transposes to
    whatever degree the scale puts there. Keeping the alteration would produce
    a note outside the key that no chord asked for, and the caller cannot
    re-gate what it cannot see; dropping it is the honest reading and it is
    stated here because it is a real loss."""
    out = []
    for r in records:
        pos = degree_position(r) + steps
        c = dict(r)
        c["sd"] = pos % 7 + 1
        c["octave"] = pos // 7
        c["inflection"] = 0
        c["bar"] = r["bar"] + bar_offset
        c["intervalAboveChordRoot"] = (
            None if r.get("chordRootSd") is None
            else (c["sd"] - r["chordRootSd"]) % 7)
        out.append(c)
    return out


def onsets_of(records, bar_offset=0):
    """The rhythm of a cell as melody_gen.sample_pitches wants it:
    [{'bar', 'beatInBar', 'durBeats'}]. This is the seam that lets a motif's
    rhythm be reused while its pitches are resampled -- the corpus's second
    most common device, and the one the roadmap's list omitted."""
    return [{"bar": r["bar"] + bar_offset, "beatInBar": r["beatInBar"],
             "durBeats": r["durBeats"]} for r in _sounded(records)]


def develop(cell, kind, bar_offset=0, resample=None, steps=0,
            keep_fraction=TAIL_KEEP_FRACTION):
    """Apply one transformation to `cell`, returning new records.

    `resample(onsets, prefix)` is supplied by the caller (compose.py wires it to
    melody_gen's pitch sampler) and must return one record per onset. `prefix`
    is the records already fixed for this cell -- the held part of a tail
    variation -- so the resampler can keep its PPM context and its NCT
    obligations continuous instead of restarting mid-cell.
    """
    if kind == "literal":
        return retime(cell, bar_offset)
    if kind == "transposed":
        return transpose_diatonic(cell, steps, bar_offset)
    if resample is None:
        raise ValueError(f"transformation {kind!r} needs a resample callback")
    if kind == "rhythm_kept":
        return resample(onsets_of(cell, bar_offset), [])
    if kind == "tail_varied":
        sounded = _sounded(cell)
        k = max(1, int(round(len(sounded) * keep_fraction)))
        if k >= len(sounded):
            k = len(sounded) - 1
        head = retime(sounded[:k], bar_offset)
        tail_onsets = onsets_of(sounded[k:], bar_offset)
        if not tail_onsets:
            return head
        return head + resample(tail_onsets, head)
    raise ValueError(f"unknown transformation {kind!r}; the corpus-supported "
                     f"set is {TRANSFORMS}")


def relation(a, b, beats_per_bar=4):
    """Name the relation between two cells, for reporting and for tests.

    Returns one of TRANSFORMS, or 'unrelated'. The generator knows which
    transformation it applied; this re-derives it from the notes alone, which
    is what makes "the generated output shows motivic relation" a measurement
    rather than a claim about the code path taken."""
    fa, fb = cell_features(a, beats_per_bar), cell_features(b, beats_per_bar)
    same_rhythm = bool(fa["iois"]) and fa["iois"] == fb["iois"]
    same_steps = bool(fa["steps"]) and fa["steps"] == fb["steps"]
    if same_steps and same_rhythm:
        return ("literal" if fa["startDegree"] == fb["startDegree"]
                else "transposed")
    if same_steps:
        return "transposed" if fa["startDegree"] != fb["startDegree"] else "literal"
    # tail_varied BEFORE rhythm_kept, because every transformation this module
    # implements preserves the onsets exactly (see the RHYTHM IS PRESERVED note
    # in the module docstring) -- so a generated tail variation always satisfies
    # same_rhythm too, and testing the coarser relation first would report every
    # one of them as 'rhythm_kept'. It did, until a compose.py run showed three
    # applied tail variations coming back as five rhythm_kepts. The more
    # specific relation wins: 'the head matches and the tail does not' says
    # strictly more than 'the rhythm matches'.
    #
    # _label_pair() below does NOT need this ordering, because it is
    # multi-label by design and counts every relation that holds. The two must
    # stay different for that reason; they are not duplicates.
    k = max(2, int(round(len(fa["steps"]) * TAIL_KEEP_FRACTION)))
    if (len(fa["steps"]) == len(fb["steps"]) and len(fa["steps"]) >= 4
            and fa["steps"][:k] == fb["steps"][:k]):
        return "tail_varied"
    if same_rhythm:
        return "rhythm_kept"
    return "unrelated"


# ---------------------------------------------------------------------------
# CLI -- the measurement that justifies the algebra, reproducible
# ---------------------------------------------------------------------------
def measure_transform_rates(bars=WINDOW_BARS, qc_only=True):
    """Rate of each candidate relation between window pairs in the corpus.

    Includes the transformations this module does NOT implement, because the
    evidence for leaving them out has to stay re-runnable."""
    from norm_model import load_corpus_sections, prepare_section_records
    counts = {k: 0 for k in ("literal", "rhythm_kept", "tail_varied",
                             "transposed", "sequence", "inversion",
                             "retrograde", "augmentation", "diminution",
                             "unrelated")}
    sec_has = {k: 0 for k in counts}
    n_pairs = n_sections = 0
    for sec in load_corpus_sections().values():
        if qc_only and not sec.get("qcPassed"):
            continue
        recs, _scale, bpb = prepare_section_records(sec)
        ws = windows(recs, bpb, bars)
        if len(ws) < 2:
            continue
        n_sections += 1
        seen = set()
        feats = [(k, cell_features(w, bpb)) for k, w in ws]
        for i in range(len(feats)):
            for j in range(i + 1, len(feats)):
                (ki, a), (kj, b) = feats[i], feats[j]
                labels = _label_pair(a, b, adjacent=(kj - ki == 1))
                n_pairs += 1
                for lab in labels:
                    counts[lab] += 1
                seen.update(labels)
        for lab in seen:
            sec_has[lab] += 1
    return {"counts": counts, "sectionHas": sec_has,
            "nPairs": n_pairs, "nSections": n_sections, "windowBars": bars}


def _label_pair(a, b, adjacent):
    """Every relation that holds between two cells (they are not exclusive)."""
    sa, sb, ra, rb = a["steps"], b["steps"], a["iois"], b["iois"]
    same_steps = bool(sa) and sa == sb
    same_rhythm = bool(ra) and ra == rb
    out = []
    if same_steps and same_rhythm and a["startDegree"] == b["startDegree"]:
        out.append("literal")
    if same_steps and a["startDegree"] != b["startDegree"]:
        out.append("transposed")
        if adjacent and 1 <= abs(a["startDegree"] - b["startDegree"]) <= 2:
            out.append("sequence")
    if same_rhythm and not same_steps:
        out.append("rhythm_kept")
    if sa and len(sa) == len(sb) and sa == [-x for x in sb] and any(sa):
        out.append("inversion")
    if sa and len(sa) == len(sb) and sa == list(reversed(sb)) and sa != sb:
        out.append("retrograde")
    if ra and rb and len(ra) == len(rb):
        if ra == [2 * x for x in rb]:
            out.append("augmentation")
        if rb == [2 * x for x in ra]:
            out.append("diminution")
    k = max(2, int(round(len(sa) * TAIL_KEEP_FRACTION)))
    if (len(sa) == len(sb) and len(sa) >= 4
            and sa[:k] == sb[:k] and sa[k:] != sb[k:]):
        out.append("tail_varied")
    return out or ["unrelated"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--measure", action="store_true",
                    help="corpus rate of every candidate transformation")
    ap.add_argument("--profile", action="store_true",
                    help="the measured repetition bands")
    ap.add_argument("--bars", type=int, default=WINDOW_BARS)
    a = ap.parse_args(argv)
    if not (a.measure or a.profile):
        a.measure = a.profile = True
    if a.measure:
        m = measure_transform_rates(bars=a.bars)
        print(f"transformation rates, {a.bars}-bar windows: "
              f"{m['nPairs']} pairs across {m['nSections']} QC sections")
        order = sorted(m["counts"], key=lambda k: -m["counts"][k])
        for k in order:
            c, s = m["counts"][k], m["sectionHas"][k]
            print(f"  {k:16} {c:5} pairs {c / m['nPairs']:7.1%}   "
                  f"present in {s:3}/{m['nSections']} sections "
                  f"{s / m['nSections']:6.1%}"
                  + ("   <- NOT IMPLEMENTED (measured absent)"
                     if k not in TRANSFORMS and k != "unrelated" else ""))
    if a.profile:
        p = corpus_repetition_profile(bars=a.bars)
        print(f"\nrepetition bands from {p['n']} QC sections "
              f"({p['windowBars']}-bar windows), p{BAND_LO_PCT}-p{BAND_HI_PCT}:")
        print(f"  max  similarity in a section: "
              f"[{p['maxBand'][0]:.3f}, {p['maxBand'][1]:.3f}]"
              f"   <- does it repeat ANYTHING")
        print(f"  mean similarity in a section: "
              f"[{p['meanBand'][0]:.3f}, {p['meanBand'][1]:.3f}]"
              f"   <- does it repeat EVERYTHING")
    return 0


if __name__ == "__main__":
    sys.exit(main())
