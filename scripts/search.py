#!/usr/bin/env python3
"""
search.py -- ROADMAP Phase 5: beam search over phrase slots, and the
instrumentation that says whether the search is composing or cheating.

    python scripts/search.py --seed 0 --out /tmp/song.mid
    python scripts/search.py --family 12 --out-dir /tmp/family
    python scripts/search.py --measure-overfit 8

WHAT PHASE 5 REPLACES
=====================
melody_gen.generate_best() is whole-melody rejection sampling: draw N complete
sections, keep the one with the fewest metrics out of band. Its own docstring
says what it is not -- "WHAT THIS IS NOT: Phase 5. That is a beam search over
phrase slots with the hook locked, and it will replace the outer loop here."
This is that outer loop. The rhythm stage is untouched and still runs ONCE per
section, because the five structural metrics are in band by construction only
if the whole section's rhythm is accepted jointly (melody_gen.py:537-539). What
the beam searches is the PITCH assignment, phrase by phrase.

WHY THE CUT IS AT A PHRASE BOUNDARY AND NOWHERE ELSE
====================================================
sample_pitches() computes `ends_phrase` from the onset list it is handed and
forces the LAST entry True (melody_gen.py:803-804). So a chunk boundary IS a
phrase ending as far as the sampler is concerned: the final note is forced to a
chord tone (nxt is None, so no dissonance is admissible) and the cadence target
fires there. At a real phrase boundary all of that is correct and matches what
an un-split call would do. Anywhere else it is a fabrication -- measured at
16/16 forced chord tones against 5/16, and +46% spurious cadence firings.

This is not a preference. It is the only cut the sampler's own semantics permit,
and the rhythm stage already hands over the boundaries: sample_rhythm() carves
`phraseSpans` with a rest between each (melody_gen.py:480, 593-606), so they are
read off rather than guessed.

The one thing that was wrong at a phrase-boundary cut has been fixed in
melody_gen rather than worked around here: `phrase_prev` leaked the previous
phrase's last pitch across the rest on 33 of 33 measured seeds, letting a
dissonance be prepared over a gap nct_classify refuses to look across.

WHAT THE BEAM SCORES, AND THE METRICS IT MUST NOT
=================================================
Scoring a PREFIX against SECTION_TARGETS is length-confounded, measured over 24
seeds: two of the bands are EXTENSIVE statistics that accumulate with length
(pitch_range_semitones, leap_anomaly_count), so a five-note opening spanning
five semitones with no leaps is musically correct and the band charges it
anyway.

Restricting the per-slot hinge to the INTENSIVE (rate-like) metrics removes 71%
of the length bias: the slot-1-to-slot-4 mean gap falls 0.627 -> 0.181 and
P(a slot-1 candidate beats a slot-4 candidate) moves 0.304 -> 0.399 against a
length-neutral 0.500. The extensive bands are applied ONCE, as a gate on the
finished section -- which is the job melody_gen.py:1131-1136 already assigns to
whole-line properties.

arch_score was in that list and does not belong in it, and getting that wrong
cost this phase its exit criterion on the first attempt. It does not accumulate:
it is a MEAN over per-phrase values in {-1, 0, +1}, i.e. intensive at the phrase
unit, which is the unit a phrase-by-phrase beam commits along. What it looked
like at slot 1 was three-valued, and ternary got filed as extensive. Leaving it
out of the per-slot signal left the beam blind to the one metric defined exactly
where it makes its decisions, and the beam duly drifted on it. See
PER_PHRASE_SHAPE and arch_shape_cost().

And because the confound is structural rather than a scale factor (r(len, total)
is only -0.265 while the total's sd collapses 65x), it cannot be normalised
away. So the beam compares candidates by RANK WITHIN A SLOT and never against a
fixed threshold: at a cutoff of 3.2 a value threshold prunes 62% of slot-1 and
6% of slot-4 candidates drawn from the same generator.

THE OVERFITTING INSTRUMENT -- AND ITS OWN STRONGEST OBJECTION
=============================================================
Phase 5 requires that "every run reports optimized-metric score, held-out-metric
score, and corpus log-likelihood", so gaming is visible immediately. That needs
a split, and the split has to survive an argument. Measured over 960 candidates
(20 seeds x 48; n=40 gives the wrong answer -- at n=40 these same quantities
read max|r| 0.32-0.35 with leave-one-out R2 as low as -11.5, pure overfit):

  candidate            max |r| vs any optimized signal      R2 on all of them
  arch_score                    0.098 (ppm_mean_ic)               0.028
  hook_onset_fraction           0.097 (mean_legato_ratio)         0.028
  pct_repeated_notes            0.563 (mean_abs_interval)         0.382

The last two are HELD_OUT. arch_score was, and was moved into the objective
after the first A/B measured the beam degrading it -- for a structural reason,
with the check that the other two stayed clean, and with its own number still
reported. CANARY_NOTE and DECISIONS 12.10 carry that argument in full, because
"the failing metric is now optimised" is exactly how this kind of failure gets
buried and it should not be possible to read this file and miss it.

The second of the two is deliberately NOT clean, and that is the
point -- see CANARY_NOTE below. The five metrics the rhythm sampler accepts on
(onset_density, syncopation_index, dur_cv, mean_legato_ratio, pct_staccato) are
disqualified as canaries outright: they are 100% in band on 960 candidates
because a draw that missed was rejected, so they report "safe" from a gauge
whose needle is welded.

Corpus log-likelihood is reported under models the search never optimises
against, because data/ppm_model.json is trained on ALL 84 QC sections including
the held-out ones -- proof: 558 of 558 holdout-unique order-4 contexts are
present in it, and it scores holdout sections at 0.5841 bits against 0.6518 for
its own training sections, i.e. no generalisation gap at all. Its stored
`baselineMeanIC` of 3.0174 describes a DIFFERENT model than the weights beside
it. So the objective's PPM term is in-sample, and reporting it back would be
restating the objective rather than checking it.

RECORD CONVENTION
=================
Section-local, 0-based bar/beatInBar, as melody_gen produces. Placement into a
whole song is compose.py's job and happens exactly once, there.
"""
import argparse
import collections
import hashlib
import json
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compose
import form
import harmony_gen
import ic_profile
import melody_gen
import motif
import ppm_surprisal
import search_objective
import targets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# The metric split
# ---------------------------------------------------------------------------
HELD_OUT = ("hook_onset_fraction", "pct_repeated_notes")
# Computed and reported on every run, NEVER visible to the objective. Removing
# them from the hinge is a code change and not a labelling one: arch_score and
# pct_repeated_notes are both optimised today, because score_melody hands
# melody_metrics()' entire output to band_hinge and both have CORPUS_MOMENTS
# entries. A "held-out" list that the search is still climbing is a dead canary.

CANARY_NOTE = {
    # Printed next to each held-out number, so a reader can tell a real
    # divergence from the interval family moving as a block.
    "hook_onset_fraction": "independent (R2 0.028); highest weight in targets.py",
    "pct_repeated_notes": "ENTANGLED r=-0.563 with mean_abs_interval, by design",
}
# arch_score WAS held out here and is not any more, which needs saying plainly
# because "the metric the search was damaging is now in the objective" is the
# single most suspicious move available and is usually how a Goodhart failure
# gets buried rather than fixed.
#
# It is not that. The first A/B measured the beam degrading arch_score |z| 0.450
# -> 1.015 while improving its objective, and the diagnosis was that arch_score
# is a MEAN OVER PHRASES -- exactly the axis the beam commits along -- with
# nothing in the objective protecting it. The fix is not to score the band per
# slot: a band on a mean, applied to one phrase, makes 0 the only legal value,
# and the corpus is 17.8% arches and 10.7% valleys against 71.6% neutral. A
# search told to hit that band per phrase would delete phrase shape entirely and
# land dead centre of the band while doing it. See arch_shape_cost().
#
# So the band stays where it belongs -- on the finished section, in OPTIMIZED --
# and the per-slot signal is a DISTRIBUTION target, which is two-sided and
# cannot be won by flattening. Whether that actually fixed anything is not
# settled by this comment: it is settled by whether the REMAINING canaries and
# the held-out corpus log-likelihood stayed put, which is what measure_overfit
# reports and what DECISIONS 12.10 records.
# WHY ONE CANARY IS DELIBERATELY ENTANGLED -- the strongest objection to this
# split, stated here rather than buried:
#
#   A canary chosen for being statistically independent of everything the search
#   touches is, by the same token, a canary the search has almost no lever on.
#   That is the "instrument reads as safe when it is blind" failure, re-entering
#   through the door that decorrelation opened. The evidence is in the split's
#   own numbers: pushing selection from a 960-candidate pool to its top 2% by
#   optimized score moved the clean held-out composite by -0.0104, an effect 7x
#   SMALLER than the pool's own held-out standard deviation of 0.0739.
#
# Goodharting bites when the proxy and the goal share a latent cause that the
# search severs -- and a canary with no shared latent cause cannot see that
# happen. So pct_repeated_notes is held out precisely BECAUSE it is entangled:
# it is the one the search can move without seeing, its correlate
# (mean_abs_interval) stays optimized, and it is already the metric a shipped
# generated song misses, at 0.151 against a (0.19, 0.47) band. Its r is printed
# beside it rather than hidden, because an entangled canary read as an
# independent one is worse than no canary.

OPTIMIZED = tuple(sorted(
    set(targets.SECTION_TARGETS)
    & {k for k, v in targets.METRIC_ROLE.items() if v == "scored"}
    & set(targets.CORPUS_MOMENTS)
    - set(HELD_OUT)))
# Derived by intersection rather than typed out, so a change to targets.py
# propagates instead of silently disagreeing with it.

EXTENSIVE = ("pitch_range_semitones", "leap_anomaly_count")
# Bands on statistics that ACCUMULATE with length, so they are meaningless on a
# prefix and are applied only to the finished section.
#
# Both are already enforced note-by-note at their upper edge -- the running
# range filter (melody_gen.py:858-863) and the distinct-leap budget
# (melody_gen.py:870-874) -- so what the final gate adds is the LOWER edge, the
# one a short or timid section misses. Measured in-band rates 99.9% and 99.6%.

PER_PHRASE_SHAPE = ("arch_score",)
# Off the per-slot band hinge for a DIFFERENT reason, and the difference is one
# I got wrong the first time and is worth stating so it is not re-conflated.
#
# arch_score does not accumulate. It is a MEAN over per-phrase values in
# {-1, 0, +1}, which makes it intensive at the phrase unit -- the natural unit
# for a search that commits phrase by phrase. What it looked like at slot 1 was
# a three-valued metric, and "ternary" got filed as "extensive" alongside the
# two above. Ternary is quantisation, not accumulation, and lumping them cost
# this phase its exit criterion: the beam was left blind to the one metric
# defined on exactly the axis it commits along.
#
# It is still off the prefix hinge, because a band on a mean does not become a
# band on one sample. Scored per slot instead by arch_shape_cost(), against the
# corpus DISTRIBUTION over those values.

SLOT_METRICS = tuple(k for k in OPTIMIZED
                     if k not in EXTENSIVE and k not in PER_PHRASE_SHAPE)

BEAM_WIDTH = 4
PROPOSALS_PER_SLOT = 6
# B x K x P sample_pitches calls per section. At B=4, K=6 and the 3-4 phrases a
# corpus-length section carries, that is ~96 draws -- the same order as
# generate_best's 24 whole-section draws, spent where a decision is actually
# being made instead of on redrawing material that was already fine.

FAMILY_SIZE = 12
FAMILY_TEMPO_BAND = targets.TARGETS["tempo_bpm"]
# (99, 122) -- corpus-measured, not chosen. The family spreads over the band the
# corpus actually occupies rather than over a range that sounds wide.

HOOK_DUPLICATE_SIMILARITY = 0.9
# Above this, two family members are the same song twice. motif.similarity over
# aligned cells, the same measure compose.py reports for A/A'.
#
# THIS IS A DUPLICATE DETECTOR AND NOT A DIVERSITY FLOOR, which is what it was
# first called and is not what the measurement supports. Over 91 pairs of
# independently seeded hooks from one 14-member family:
#
#                   min     median    max     mean +- sd
#   combined       0.303    0.433    0.535   0.432 +- 0.044
#   contour        0.215    0.397    0.506   0.391 +- 0.053
#   a duplicate      --       --     1.000     1.000
#
# So distinct material and identical material are separated by a gap running
# from 0.535 to 1.000, with nothing in it, and any threshold inside that gap
# behaves identically on this generator. 0.9 is chosen inside the gap and near
# its top: the thing being caught scores exactly 1.000, so there is no reason to
# sit close to the 0.535 side and risk rejecting a merely similar pair. The
# original 0.98 was ~12.5 sd above the mean of the distribution it was screening
# -- not wrong, but a number nobody had measured, in a repo where that is the
# recurring defect.
#
# IT HAS NEVER FIRED ON REAL OUTPUT: 0 of 91 pairs, 0 of 12 members. Under the
# current family design it arguably cannot, because every member draws a
# distinct seed and therefore distinct material. Guardrail #7 says a guard that
# cannot fail is not a guard, so it is exercised directly instead --
# test_search.py feeds it a duplicated hook and asserts the rejection, and the
# distribution above is what says the threshold sits in empty space rather than
# in the tail of the real one.


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
def _targets_subset(names, section=True):
    """The band table for a unit, restricted to `names`.

    THE UNIT IS NOT COSMETIC AND THE SPLIT INVERTS ACROSS IT. At the section
    unit arch_score is 41.6% in band with sd 0.441 and hook_onset_fraction is
    23.0% -- live instruments with headroom in both directions. At the whole
    track both read 100% in band, because arch_score there is a mean over ~15
    phrases and its sd collapses to 0.086, while pct_repeated_notes goes the
    other way and drops to 10%. So the same three canaries read healthy at one
    scale and dead at the other, and a number that does not say which unit it
    used is not a number. Every caller here passes it explicitly.
    """
    table = targets.SECTION_TARGETS if section else targets.TARGETS
    return {k: v for k, v in table.items() if k in names}


def score_prefix(records, bpm, model, scale="major"):
    """Cost of a partial section, on the intensive metrics only.

    Comparable ONLY against siblings of the same slot -- see the module
    docstring. Returns the search_objective dict, so a caller can see why a
    candidate died rather than only that it did.
    """
    return _score(records, bpm, model, scale, SLOT_METRICS)


def score_section(records, bpm, model, scale="major", section=True):
    """Cost of a finished unit: the full optimized set, extensive bands
    included, constraints as a hard gate."""
    return _score(records, bpm, model, scale, OPTIMIZED, section=section)


def _score(records, bpm, model, scale, names, section=True):
    from hitmetrics import melody_metrics, syncopation_index
    if not records:
        return {"feasible": False, "total": search_objective.INFEASIBLE,
                "constraint_violations": {}, "n_metrics_out_of_band": 0,
                "why": "no notes", "metrics": {}}
    pm = melody_gen.records_to_pretty_midi(records, bpm, scale=scale)
    metrics, mono = melody_metrics(pm.instruments[0])
    metrics["syncopation_index"] = syncopation_index(pm, mono)
    end = pm.get_end_time()
    metrics["onset_density"] = len(mono) / end if end else 0.0
    out = search_objective.evaluate(
        metrics, records=records, model=model, scale=scale,
        targets=_targets_subset(names, section=section))
    out["metrics"] = metrics
    out["unit"] = "section" if section else "track"
    # arch_shape_cost needs exactly this monophonic reduction, so hand it back
    # rather than making it render the same records a second time. Strictly less
    # work, and MEASURABLY NOT THE BOTTLENECK: the Phase 5 A/B test moved 21.93 s
    # -> 21.75 s, i.e. not at all. The cost is ic_profile.profile_cost, which
    # re-runs PPM surprisal over the WHOLE prefix at every slot and is therefore
    # quadratic in slot count. Kept because it is free and correct; noted because
    # the obvious next optimisation is the wrong one.
    out["mono"] = mono
    return out


TRACKED = ("arch_score",)
# Reported with a z on every run like a canary, and explicitly NOT one: it is in
# OPTIMIZED. It stays visible because it is the metric this phase's failure was
# measured on, and a fix that stops reporting the number it fixed is
# indistinguishable from a fix that stopped measuring it.


def tracked_metrics(records, bpm, scale="major", section=True):
    """TRACKED metrics, in the same shape as the canaries but labelled optimized."""
    out = held_out_metrics(records, bpm, scale=scale, section=section,
                           names=TRACKED)
    for d in out.values():
        d["note"] = "IN the objective -- reported, not a canary"
    return out


def held_out_metrics(records, bpm, scale="major", section=True, names=None):
    """The canaries: value, z against the corpus moments, and in-band or not.

    Reported per metric rather than as a coverage percentage, and that is a
    measurement rather than a preference. In a selection run that ranked purely
    on optimized score, arch_score's BAND COVERAGE improved 43% -> 55% while its
    MEAN drifted -0.016 -> -0.167 -- the line was shifting toward valley-shaped
    phrases and a coverage readout showed green throughout.
    """
    from hitmetrics import hook_metrics, melody_metrics
    if not records:
        return {}
    pm = melody_gen.records_to_pretty_midi(records, bpm, scale=scale)
    metrics, mono = melody_metrics(pm.instruments[0])
    metrics.update(hook_metrics(mono, pm.get_end_time()))
    # score_melody never calls hook_metrics, so without this line the hook
    # canary would silently be absent rather than wrong -- and band_hinge skips
    # absent metrics by contract, so nothing would have complained.
    table = targets.SECTION_TARGETS if section else targets.TARGETS
    out = {}
    for k in (names if names is not None else HELD_OUT):
        if k not in metrics or k not in table:
            continue
        lo, hi = table[k]
        mom = targets.CORPUS_MOMENTS.get(k)
        v = metrics[k]
        z = ((v - mom["mu"]) / mom["sigma"]) if mom and mom["sigma"] else None
        out[k] = {"value": v, "band": (lo, hi), "inBand": lo <= v <= hi,
                  "z": z, "note": CANARY_NOTE.get(k, ""),
                  "unit": "section" if section else "track"}
    return out


# ---------------------------------------------------------------------------
# Corpus log-likelihood under models the search never saw
# ---------------------------------------------------------------------------
N_FOLDS = 5
REFERENCE_SECTIONS_PER_FOLD = 20
# A fold's reference mean is measured on a deterministic stride through the
# sections it did NOT train on. All of them would cost 5.3 s per process; 20 per
# fold costs ~1.3 s and the band is stable at two decimals.

_FOLD_CACHE = {}
_PROFILE_CACHE = {}
_ARCH_CACHE = {}

ARCH_VALUES = (1, 0, -1)


def corpus_arch_profile():
    """P(arch value) over every scorable phrase in the validated corpus.

    Measured at run time rather than pinned, for the reason
    motif.corpus_repetition_profile() gives: these numbers are a property of
    hitmetrics' own phrase split, so a pinned copy is how it comes to describe a
    definition that no longer exists. Read off the same MIDIs derive_targets.py
    builds the bands from, through the same mono reduction and the same
    arch_phrase_scores(), so there is exactly one definition of an arch phrase
    in the project.

    Measured 2026-08-02 over 338 phrases in 30 songs:
        arch (+1) 17.8%   neutral (0) 71.6%   valley (-1) 10.7%
    per-phrase mean +0.0710; per-song mean of means +0.0600, which reproduces
    CORPUS_MOMENTS['arch_score']['mu'] = 0.06 exactly and is the check that this
    is reading the same quantity targets.py was built from.
    """
    key = _corpus_digest()
    if key in _ARCH_CACHE:
        return _ARCH_CACHE[key]
    import glob
    import pretty_midi
    from hitmetrics import arch_phrase_scores, melody_metrics, pick_melody_track
    counts = collections.Counter()
    n_songs = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "data", "validated_midis",
                                              "*.mid"))):
        try:
            pm = pretty_midi.PrettyMIDI(path)
            inst = pick_melody_track(pm)
            if inst is None:
                continue
            _m, mono = melody_metrics(inst)
        except Exception:
            continue
        vals = arch_phrase_scores([n.pitch for n in mono],
                                  [n.start for n in mono])
        if vals:
            counts.update(vals)
            n_songs += 1
    total = sum(counts.values())
    if not total:
        raise RuntimeError("no scorable arch phrase in data/validated_midis/")
    share = {v: counts.get(v, 0) / total for v in ARCH_VALUES}
    prof = {"share": share, "nPhrases": total, "nSongs": n_songs,
            # The cost of the degenerate optimum a per-phrase BAND would have
            # produced -- every phrase neutral. Used to calibrate the scale, so
            # the scale is a measurement of this corpus rather than a number
            # someone liked.
            "allNeutralTvd": _tvd({0: 1.0}, share)}
    _ARCH_CACHE[key] = prof
    return prof


def _tvd(a, b):
    return 0.5 * sum(abs(a.get(v, 0.0) - b.get(v, 0.0)) for v in ARCH_VALUES)


def arch_shape_cost(records, bpm, scale="major", profile=None, mono=None):
    """How far a section's per-phrase arch MIX is from the corpus's.

    THE POINT IS THAT THIS IS TWO-SIDED AND A BAND WOULD NOT BE. `arch_score`'s
    band (-0.25, 0.33) is a band on the mean of values in {-1, 0, +1}. Applied
    per phrase it admits only 0, so a search would drive every phrase neutral,
    average exactly 0.0, sit dead centre of the band and have deleted phrase
    shape from the music -- scoring best precisely where it is worst. Measured:
    the corpus puts 17.8% of phrases at +1 and 10.7% at -1, so "every phrase
    neutral" is not a corpus behaviour, it is the band's degenerate optimum.

    A distribution target cannot be won that way: too few arches costs exactly
    what too many does. Same argument ic_profile makes for scoring a SHAPE
    rather than a quantity, and same shape form.cadence_targets uses for phrase
    landings.

    Scaled so the all-neutral section costs 1.0 -- one full band-width of
    IC-profile miss, the other term this is summed with. Calibrated from the
    measured distribution rather than chosen, so it moves if the corpus does.
    """
    from hitmetrics import arch_phrase_scores, melody_metrics
    profile = profile or corpus_arch_profile()
    if not records:
        return 0.0
    if mono is None:
        pm = melody_gen.records_to_pretty_midi(records, bpm, scale=scale)
        _m, mono = melody_metrics(pm.instruments[0])
    vals = arch_phrase_scores([n.pitch for n in mono], [n.start for n in mono])
    if not vals:
        # No phrase reached four notes, so there is no shape to score. Zero, not
        # a penalty: this is "unmeasurable", and hitmetrics' whole convention is
        # that unmeasured is not bad.
        return 0.0
    got = collections.Counter(vals)
    emp = {v: got.get(v, 0) / len(vals) for v in ARCH_VALUES}
    denom = profile["allNeutralTvd"] or 1.0
    return _tvd(emp, profile["share"]) / denom


def _ic_profile_for(model):
    """The corpus IC-shape target, measured once per process.

    ic_profile.corpus_ic_profile() re-measures the bands from held-out sections
    on every call, deliberately -- absolute IC depends entirely on the model, so
    a pinned band silently becomes wrong the moment the model is retrained. That
    is correct and it is also several seconds, and a beam calls for it once per
    slot per candidate. Cached on the model's own identity so a caller that
    swaps models still gets the right bands.
    """
    key = id(model)
    if key not in _PROFILE_CACHE:
        _PROFILE_CACHE[key] = ic_profile.corpus_ic_profile(model)
    return _PROFILE_CACHE[key]


def _corpus_digest():
    path = os.path.join(ROOT, "data", "corpus_aligned.json")
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def fold_models(n_folds=N_FOLDS):
    """`n_folds` PPM models, each trained on a disjoint fifth of the corpus.

    ONE fold is not an instrument. The same 70-note candidate scores 2.5055 to
    3.2971 bits across the five possible folds -- 0.79 bits of pure fold noise,
    larger than any plausible search effect -- because the split is by SONG and
    a fifth of this corpus is four songs, two of which are 62% of its notes. The
    ensemble is the fix; a bigger single holdout is not, because there is no
    more corpus.

    Deterministic: ppm_surprisal sorts by (songKey, sectionName) and strides,
    and imports no RNG at all.
    """
    key = (_corpus_digest(), n_folds)
    if key in _FOLD_CACHE:
        return _FOLD_CACHE[key]
    from norm_model import load_corpus_sections
    sections = load_corpus_sections()
    qc = {n: s for n, s in sections.items() if s.get("qcPassed")}
    songs = sorted({s.get("songKey") or n.split("__")[0] for n, s in qc.items()})
    folds = []
    for i in range(n_folds):
        mine = set(songs[i::n_folds])
        inside = {n: s for n, s in qc.items()
                  if (s.get("songKey") or n.split("__")[0]) in mine}
        outside = {n: s for n, s in qc.items()
                   if (s.get("songKey") or n.split("__")[0]) not in mine}
        if not inside or not outside:
            continue
        model = ppm_surprisal.train_ppm(inside, qc_only=True)
        ref = _reference_band(model, outside)
        folds.append({"model": model, "ref": ref, "nSections": len(inside)})
    _FOLD_CACHE[key] = folds
    return folds


def _reference_band(model, sections):
    """(mean, sd) of mean-IC when this fold's model scores REAL songs it never
    saw. The candidate's z is against this, never against raw bits."""
    from norm_model import prepare_section_records
    names = sorted(sections)
    step = max(1, len(names) // REFERENCE_SECTIONS_PER_FOLD)
    vals = []
    for name in names[::step][:REFERENCE_SECTIONS_PER_FOLD]:
        recs, scale, bpb = prepare_section_records(sections[name])
        ic, _sounded = ic_profile.ic_curve(model, recs, scale, bpb)
        if ic:
            vals.append(sum(ic) / len(ic))
    if len(vals) < 2:
        return {"mean": None, "sd": None, "n": len(vals)}
    return {"mean": statistics.fmean(vals),
            "sd": statistics.stdev(vals), "n": len(vals)}


def heldout_logprob(records, scale="major", beats_per_bar=4, n_folds=N_FOLDS):
    """Mean IC of a candidate under models trained on corpus it never saw.

    Returns {'z', 'bits', 'perFold', 'nFolds', 'caveat'}. The headline is z, not
    bits, for the fold-noise reason in fold_models().

    THE CAVEAT IS PART OF THE NUMBER. Measured across 40 melodies, a held-out
    PPM's mean IC correlates r = +0.9324 with the objective's own in-sample PPM
    term. So this satisfies the roadmap's requirement and it is NOT an
    independent canary: a flat held-out log-likelihood is not evidence against
    gaming, it is mostly evidence that the two models agree about English. The
    honest content is the +0.057 bits/note generalisation gap it exposes, and
    the fact that the objective's own term has none at all.
    """
    folds = fold_models(n_folds)
    zs, bits, per = [], [], []
    for f in folds:
        ic, _sounded = ic_profile.ic_curve(f["model"], records, scale,
                                           beats_per_bar)
        # beats_per_bar is passed rather than inferred: surprisal_curve guesses
        # it from the onsets and gets 2 instead of 4 on a phrase whose notes all
        # sit before beat 2, which moves the ioi_class viewpoint by ~1 bit.
        if not ic:
            continue
        b = sum(ic) / len(ic)
        bits.append(b)
        ref = f["ref"]
        z = ((b - ref["mean"]) / ref["sd"]) if ref["sd"] else None
        if z is not None:
            zs.append(z)
        per.append({"bits": b, "refMean": ref["mean"], "refSd": ref["sd"],
                    "z": z})
    if not bits:
        return {"z": None, "bits": None, "perFold": [], "nFolds": 0,
                "caveat": "no sounded notes"}
    return {"z": (statistics.fmean(zs) if zs else None),
            "bits": statistics.fmean(bits), "perFold": per,
            "nFolds": len(bits),
            "caveat": "r=+0.93 with the objective's own PPM term; not independent"}


# ---------------------------------------------------------------------------
# The beam
# ---------------------------------------------------------------------------
def phrase_chunks(onsets):
    """Split an onset list at its phrase boundaries.

    The same gap rule sample_pitches uses internally (nct_classify's
    PHRASE_GAP_BEATS), so the beam cannot cut anywhere the sampler would not
    already have called a phrase end.
    """
    from nct_classify import PHRASE_GAP_BEATS
    out, cur = [], []
    for i, on in enumerate(onsets):
        cur.append(on)
        if i + 1 >= len(onsets):
            break
        gap = ((onsets[i + 1]["bar"] * 4 + onsets[i + 1]["beatInBar"])
               - (on["bar"] * 4 + on["beatInBar"] + on["durBeats"]))
        if gap >= PHRASE_GAP_BEATS - 1e-9:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def onsets_of(rhythm, beats_per_bar=4):
    cells_per_beat = melody_gen.GRID_CELLS_PER_BAR // beats_per_bar
    out = []
    for cell, dur in zip(rhythm["cells"], rhythm["durCells"]):
        bar, within = divmod(cell, melody_gen.GRID_CELLS_PER_BAR)
        out.append({"bar": bar, "beatInBar": within / cells_per_beat,
                    "durBeats": dur / cells_per_beat})
    return out


def beam_section(rng, n_bars, bpm, chord_at, model, scale="major",
                 cadence=None, pickup_cells=0, width=BEAM_WIDTH,
                 proposals=PROPOSALS_PER_SLOT, temperature=None):
    """Beam search over the phrase slots of ONE section. Returns (records, info).

    The rhythm is sampled once and shared by every candidate, so the five
    structural metrics hold for all of them by construction and the beam is
    searching only the thing it can actually improve.
    """
    temperature = (melody_gen.SAMPLING_TEMPERATURE if temperature is None
                   else temperature)
    rh = melody_gen.sample_rhythm(rng, n_bars, bpm, model, section=True,
                                  pickup_cells=pickup_cells)
    chunks = phrase_chunks(onsets_of(rh))
    prof = _ic_profile_for(model)
    arch_prof = corpus_arch_profile()

    beam = [{"records": [], "cost": 0.0}]
    trace = []
    for slot, chunk in enumerate(chunks):
        pool = []
        for state in beam:
            for _k in range(proposals):
                try:
                    recs, _diag = melody_gen.sample_pitches(
                        rng, chunk, chord_at, model, scale=scale, section=True,
                        temperature=temperature, cadence=cadence,
                        prefix=state["records"] or None)
                except (RuntimeError, ValueError):
                    continue
                whole = state["records"] + recs
                sc = score_prefix(whole, bpm, model, scale=scale)
                if not sc["feasible"]:
                    continue
                shape = ic_profile.profile_cost(whole, model, scale=scale,
                                                profile=prof)
                arch = arch_shape_cost(whole, bpm, scale=scale,
                                       profile=arch_prof, mono=sc.get("mono"))
                # Summed, not lexicographic. Both are band-width-normalised
                # distances from a corpus-measured target, which is what makes
                # them commensurable -- the argument ic_profile._hinge's
                # docstring makes for its own units. A lexicographic order would
                # let whichever came first veto the other outright.
                pool.append({
                    "records": whole,
                    "cost": (math.inf if shape["cost"] is None
                             else shape["cost"] + arch),
                    "archCost": arch,
                    "total": sc["total"],
                    "outOfBand": sc["n_metrics_out_of_band"]})
        if not pool:
            # Every proposal at this slot was infeasible or raised. Carry the
            # beam rather than failing the section: the caller's final gate is
            # what decides admissibility, and a slot that cannot be extended is
            # information the diagnostics should carry, not an exception.
            trace.append({"slot": slot, "nPool": 0, "kept": len(beam),
                          "best": None})
            continue
        # RANK cutoff, never a value cutoff -- a fixed threshold prunes 62% of
        # slot-1 and 6% of slot-4 candidates from the same generator, because
        # the prefix objective still carries a length term no subset removes.
        #
        # AND THE TIEBREAK IS THE IC *PROFILE*, NOT THE OBJECTIVE TOTAL. This
        # was measured the hard way. The first version ranked on
        # `sc["total"]`, and because the band hinge is 0 whenever every metric
        # is in band -- which is nearly always, five of them structurally --
        # that reduces to "minimise mean information content". melody_gen's
        # generate_best docstring already recorded where that leads: minimising
        # surprisal selects the MODE of the corpus distribution while the bands
        # describe its SPREAD. The A/B caught it doing exactly that here:
        # against Phase 4 rejection sampling the objective improved 2.633 ->
        # 2.160 while held-out arch_score's |z| from the corpus mean went 0.299
        # -> 1.077, i.e. the beam bought a better objective with flatter,
        # valley-shaped phrases. The held-out corpus log-likelihood confirmed
        # the mechanism from the other side, at z = -0.52: more predictable
        # than the corpus is, not less.
        #
        # profile_cost is two-sided on a SHAPE, so too little surprise costs
        # exactly what too much does, and it cannot be won by flattening. It is
        # legitimate here only because a beam slot is a CLOSED phrase -- on a
        # truncated one the same cost swings by up to 2.44 on identical music,
        # purely from where the cut landed. `total` is kept in the pool rows as
        # a diagnostic; nothing ranks on it.
        pool.sort(key=lambda c: (c["outOfBand"], c["cost"], c["total"]))
        beam = pool[:width]
        trace.append({"slot": slot, "nPool": len(pool), "kept": len(beam),
                      "best": beam[0]["cost"],
                      "spread": pool[-1]["cost"] - pool[0]["cost"]})

    # The final gate: the extensive bands, on finished sections only.
    ranked = []
    for cand in beam:
        sc = score_section(cand["records"], bpm, model, scale=scale)
        if not sc["feasible"]:
            continue
        shape = ic_profile.profile_cost(cand["records"], model, scale=scale,
                                        profile=prof)
        ranked.append((sc["n_metrics_out_of_band"],
                       math.inf if shape["cost"] is None else shape["cost"],
                       sc, shape, cand))
    if not ranked:
        raise RuntimeError(
            f"beam produced no feasible section over {len(chunks)} phrase "
            f"slots at width {width}; this is information about the bands at "
            f"{bpm} BPM, not a case to route around")
    ranked.sort(key=lambda t: (t[0], t[1]))
    out_of_band, shape_cost, sc, shape, cand = ranked[0]
    return cand["records"], {
        "score": sc, "icProfile": shape, "rhythm": rh,
        "nPhraseSlots": len(chunks), "beamWidth": width,
        "proposals": proposals, "trace": trace,
        "nFeasibleFinal": len(ranked), "shapeCost": shape_cost,
        "attempts": len(chunks) * width * proposals,
    }


def rejection_section(rng, n_bars, bpm, chord_at, model, scale="major",
                      cadence=None, pickup_cells=0, draws=None,
                      temperature=None):
    """The MATCHED CONTROL for the beam: whole-section rejection sampling
    ranked by the beam's own objective.

    THIS EXISTS BECAUSE THE OBVIOUS CONTROL IS CONFOUNDED, and the confound was
    measured rather than reasoned about. Using melody_gen.generate_best as the
    Phase 4 arm looks right -- it is what compose.py actually ships -- but it
    ranks on `n_metrics_out_of_band` against the FULL SECTION_TARGETS, so it is
    OPTIMISING arch_score and pct_repeated_notes. Those are two of the three
    canaries. An A/B between an arm that can see a held-out metric and an arm
    that cannot does not measure search structure; it measures which arm was
    allowed to look, and it will report the honest arm as the one that games.

    First run of exactly that mistake: arch_score |z| 0.299 for "rejection"
    against 1.015 for the beam, which reads as a 3.4x regression and is mostly
    the confound. With selection removed from both (one draw each) the same
    quantity is 1.306 either way -- the phrase-chained beam at width 1 is
    bit-identical to an un-split single draw, so the seam contributes nothing.

    So the control draws whole sections and ranks them with score_section() and
    the IC profile: same objective, same metric split, same held-out set. The
    only difference left is the thing under test -- commit phrase by phrase, or
    draw the section entire.
    """
    draws = draws or (BEAM_WIDTH * PROPOSALS_PER_SLOT)
    prof = _ic_profile_for(model)
    best = None
    for _i in range(draws):
        try:
            recs, _info = melody_gen.generate(
                n_bars=n_bars, bpm=bpm, seed=rng.randrange(1 << 30),
                scale=scale, chord_at=chord_at, model=model, section=True,
                cadence=cadence, pickup_cells=pickup_cells,
                temperature=(melody_gen.SAMPLING_TEMPERATURE
                             if temperature is None else temperature))
        except (RuntimeError, ValueError):
            continue
        sc = score_section(recs, bpm, model, scale=scale)
        if not sc["feasible"]:
            continue
        shape = ic_profile.profile_cost(recs, model, scale=scale, profile=prof)
        key = (sc["n_metrics_out_of_band"],
               math.inf if shape["cost"] is None else shape["cost"])
        if best is None or key < best[0]:
            best = (key, recs, {"score": sc, "icProfile": shape,
                                "attempts": draws, "kind": "rejection"})
    if best is None:
        raise RuntimeError(
            f"no feasible section in {draws} draws at {bpm} BPM")
    return best[1], best[2]


def section_generator(width=BEAM_WIDTH, proposals=PROPOSALS_PER_SLOT,
                      kind="beam"):
    """A drop-in for melody_gen.generate_best, for compose.compose's seam.

    Same (records, info) contract, so the composer does not learn what kind of
    search is under it -- which is what lets the Phase 4 exit criteria be
    re-measured unchanged against Phase 5 output.
    """
    def generate(attempts=None, n_bars=8, bpm=108, scale="major", chord_at=None,
                 model=None, section=True, temperature=None, cadence=None,
                 pickup_cells=0, seed=0, **_ignored):
        rng = random.Random(seed)
        common = dict(scale=scale, cadence=cadence, pickup_cells=pickup_cells,
                      temperature=temperature)
        if kind == "rejection":
            return rejection_section(rng, n_bars, bpm, chord_at, model,
                                     draws=width * proposals, **common)
        return beam_section(rng, n_bars, bpm, chord_at, model, width=width,
                            proposals=proposals, **common)
    return generate


# ---------------------------------------------------------------------------
# A whole song, and a family of them
# ---------------------------------------------------------------------------
def search_song(seed=0, bpm=108, scale="major", template=None,
                width=BEAM_WIDTH, proposals=PROPOSALS_PER_SLOT, model=None,
                loops=None, prefer=None, kind="beam", **kw):
    """One song, composed with the beam in place of rejection sampling.

    THE HOOK IS LOCKED BY CONSTRUCTION, not by a refinement step that promises
    not to touch it. compose.py generates each material ONCE and every literal
    repeat is motif.retime() of that statement, so a search that runs at the
    material level cannot desynchronise two choruses -- there is only ever one
    chorus to search. Phase 5's "final note-level refinement with the hook
    locked" is satisfied by there being no note-level stage that could unlock
    it; the criterion is re-measured from the output by compose.measure()
    regardless, which is the only reading worth anything.
    """
    model = model or melody_gen.load_model()
    records, info = compose.compose(
        seed=seed, bpm=bpm, scale=scale, template=template, model=model,
        loops=loops, prefer=prefer,
        section_generator=section_generator(width, proposals, kind), **kw)
    info["search"] = {"kind": kind, "width": width, "proposals": proposals,
                      "optimized": list(OPTIMIZED), "heldOut": list(HELD_OUT),
                      "slotMetrics": list(SLOT_METRICS)}
    return records, info


def instrument(records, info, model=None):
    """The three numbers Phase 5 requires, on a finished song.

    Every one is re-derived from the NOTES. Nothing here reads info['search'] to
    decide whether the search worked, for the reason compose.measure() states:
    that would be asking the generator to grade its own homework.

    THE HEADLINE IS THE SECTION UNIT, because that is the unit the beam
    actually acts on -- it commits phrase by phrase inside a section and never
    sees the song. Scoring an 82-bar song against SECTION_TARGETS (which the
    first version of this function did) compares a three-minute track to bands
    the corpus measured over 14-bar excerpts, and the canaries go blind: at the
    track unit arch_score's sd collapses from 0.441 to 0.086 because it is a
    mean over ~15 phrases, so every song reads in band whatever the search did
    to the phrases. The track row is still reported, labelled, because Phase 5's
    exit criterion is stated over a family of whole songs -- but it is the
    second number, not the first.
    """
    model = model or melody_gen.load_model()
    bpm, scale = info["bpm"], info["scale"]

    per_section = []
    for s in info["sections"]:
        if s["variant"] != 0:
            continue        # a repeat is its statement; scoring it twice would
                            # weight whichever material the form repeats most
        local = compose._slot_records(records, s)
        if not local:
            continue
        sc = score_section(local, bpm, model, scale=scale, section=True)
        per_section.append({
            "label": s["label"], "bars": s["bars"],
            "total": sc["total"], "nOutOfBand": sc["n_metrics_out_of_band"],
            "feasible": sc["feasible"],
            "heldOut": held_out_metrics(local, bpm, scale=scale, section=True),
            "tracked": tracked_metrics(local, bpm, scale=scale, section=True),
        })

    track = score_section(records, bpm, model, scale=scale, section=False)
    finite = [p["total"] for p in per_section if math.isfinite(p["total"])]
    return {
        "unit": "section",
        "perSection": per_section,
        "optimized": {
            "total": statistics.fmean(finite) if finite else math.inf,
            "nOutOfBand": (statistics.fmean([p["nOutOfBand"]
                                             for p in per_section])
                           if per_section else 0),
            "feasible": all(p["feasible"] for p in per_section),
            "nSections": len(per_section),
            "ppmMeanIcBits": track.get("ppm_mean_ic_bits"),
        },
        "heldOut": _mean_held_out([p["heldOut"] for p in per_section]),
        "tracked": _mean_held_out([p["tracked"] for p in per_section],
                                  names=TRACKED),
        "wholeTrack": {
            "total": track["total"],
            "nOutOfBand": track["n_metrics_out_of_band"],
            "feasible": track["feasible"],
            "heldOut": held_out_metrics(records, bpm, scale=scale,
                                        section=False),
        },
        "corpusLogLik": heldout_logprob(records, scale=scale),
    }


def _mean_held_out(rows, names=None):
    """Mean of each reported metric over the song's distinct materials."""
    out = {}
    for k in (names if names is not None else HELD_OUT):
        vals = [r[k] for r in rows if k in r]
        if not vals:
            continue
        zs = [v["z"] for v in vals if v["z"] is not None]
        out[k] = {"value": statistics.fmean([v["value"] for v in vals]),
                  "band": vals[0]["band"],
                  "inBand": all(v["inBand"] for v in vals),
                  "inBandRate": sum(1 for v in vals if v["inBand"]) / len(vals),
                  "z": statistics.fmean(zs) if zs else None,
                  "note": vals[0].get("note", ""), "n": len(vals),
                  "unit": "section"}
    return out


def family(n=FAMILY_SIZE, seed=0, scale="major", template=None,
           width=BEAM_WIDTH, proposals=PROPOSALS_PER_SLOT, model=None,
           tempo_band=FAMILY_TEMPO_BAND, min_distance=None, **kw):
    """A candidate FAMILY across tempo / harmony / hook space, not one winner.

    Phase 5 asks for 12-18 because the ear gate is the next phase and a ranked
    list of one cannot be A/B'd. The three axes are the three things that are
    free once the corpus models are fixed:

      tempo    sampled across the corpus tempo band (99, 122), which is not a
               relabelling: melody_gen's articulation floors are in SECONDS, so
               the same rhythm is a different set of durations at 99 and at 122.
      harmony  'idiomatic' vs 'surprise' loop selection, harmony_gen's own axis.
      hook     the seed, which redraws every material.

    Members closer than `min_distance` in chorus similarity are dropped and
    redrawn -- see HOOK_DUPLICATE_SIMILARITY for what that threshold is measured
    against, and for the fact that it has never fired on real output.
    """
    model = model or melody_gen.load_model()
    min_distance = (HOOK_DUPLICATE_SIMILARITY if min_distance is None
                    else min_distance)
    lo, hi = tempo_band
    out, rejected, attempt = [], [], 0
    while len(out) < n and attempt < n * 4:
        i = len(out) + len(rejected)
        # Deterministic spread rather than a random draw: a family is a designed
        # grid, and a caller re-running with the same seed must get the same
        # family or the ear gate is comparing different things.
        bpm = int(round(lo + (hi - lo) * ((i % 4) / 3.0)))
        prefer = "surprise" if (i // 4) % 2 else "idiomatic"
        member_seed = seed * 1000 + attempt
        attempt += 1
        try:
            recs, info = search_song(
                seed=member_seed, bpm=bpm, scale=scale, template=template,
                width=width, proposals=proposals, model=model, prefer=prefer,
                **kw)
        except (RuntimeError, ValueError) as exc:
            rejected.append({"seed": member_seed, "bpm": bpm, "why": str(exc)})
            continue
        hook = _hook_records(recs, info)
        dup = next((m for m in out
                    if _similarity(hook, m["hook"]) >= min_distance), None)
        if dup is not None:
            rejected.append({"seed": member_seed, "bpm": bpm,
                             "why": f"hook duplicates member {dup['index']}"})
            continue
        out.append({"index": len(out), "seed": member_seed, "bpm": bpm,
                    "prefer": prefer, "records": recs, "info": info,
                    "hook": hook})
    return {"members": out, "rejected": rejected, "requested": n,
            "attempts": attempt}


def _hook_records(records, info):
    """The most-literally-repeated material's first statement.

    Derived from the form's own `literal` flag, never from the label "Chorus" --
    the same rule compose.measure() uses, so the two cannot disagree about which
    material is the hook.
    """
    by = collections.defaultdict(list)
    for s in info["sections"]:
        by[s["materialId"]].append(s)
    best = None
    for _mid, group in by.items():
        if not any(s["literal"] for s in group):
            continue
        if best is None or len(group) > len(best):
            best = group
    if best is None:
        return []
    first = next((s for s in best if s["variant"] == 0), best[0])
    lo, hi = first["startBar"], first["startBar"] + first["bars"]
    return [{**r, "bar": r["bar"] - lo} for r in records if lo <= r["bar"] < hi]


def _similarity(a, b):
    ca = [c for _k, c in motif.windows(a, beats_per_bar=4)]
    cb = [c for _k, c in motif.windows(b, beats_per_bar=4)]
    n = min(len(ca), len(cb))
    if not n:
        return 0.0
    fa = [motif.cell_features(c) for c in ca[:n]]
    fb = [motif.cell_features(c) for c in cb[:n]]
    return sum(motif.similarity(fa[i], fb[i]) for i in range(n)) / n


# ---------------------------------------------------------------------------
# The exit-criterion measurement
# ---------------------------------------------------------------------------
def measure_overfit(seeds=8, bpm=108, scale="major", template=None,
                    width=BEAM_WIDTH, proposals=PROPOSALS_PER_SLOT,
                    attempts=compose.SECTION_ATTEMPTS, model=None):
    """Phase 5's exit criterion, as an A/B rather than as a threshold.

    "Held-out metrics do not degrade relative to optimized ones" is a COMPARISON
    between two configurations, so it is measured as one: the same seeds
    composed by Phase 4's rejection sampling and by Phase 5's beam, with both
    halves of the split reported for each. An absolute number would be a
    threshold nobody derived.
    """
    model = model or melody_gen.load_model()
    arms = {}
    for name in ("rejection", "beam"):
        rows = []
        for s in range(seeds):
            try:
                recs, info = search_song(seed=s, bpm=bpm, scale=scale,
                                         template=template, width=width,
                                         proposals=proposals, model=model,
                                         kind=name)
            except (RuntimeError, ValueError):
                continue
            rows.append(instrument(recs, info, model=model))
        arms[name] = _summarise(rows)
    # Both arms get the same draw budget (width x proposals per section), the
    # same objective and the same held-out set -- see rejection_section(). The
    # unmatched version of this comparison, against the shipped
    # melody_gen.generate_best, is kept out on purpose: it optimises two of the
    # three canaries and therefore cannot answer the question being asked.
    return {"arms": arms, "seeds": seeds, "budget": width * proposals,
            "optimized": list(OPTIMIZED), "heldOut": list(HELD_OUT)}


def _summarise(rows):
    if not rows:
        return {"n": 0}
    out = {"n": len(rows),
           "optimizedTotal": statistics.fmean(
               [r["optimized"]["total"] for r in rows
                if math.isfinite(r["optimized"]["total"])] or [math.inf]),
           "optimizedOutOfBand": statistics.fmean(
               [r["optimized"]["nOutOfBand"] for r in rows]),
           "heldOut": {}, "tracked": {}, "corpusLogLikZ": None}
    for bucket, keys in (("heldOut", HELD_OUT), ("tracked", TRACKED)):
      for k in keys:
        vals = [r[bucket][k] for r in rows if k in r[bucket]]
        if not vals:
            continue
        out[bucket][k] = {
            "mean": statistics.fmean([v["value"] for v in vals]),
            "meanAbsZ": statistics.fmean([abs(v["z"]) for v in vals
                                          if v["z"] is not None] or [0.0]),
            "inBandRate": sum(1 for v in vals if v["inBand"]) / len(vals),
            "n": len(vals),
        }
    zs = [r["corpusLogLik"]["z"] for r in rows
          if r["corpusLogLik"].get("z") is not None]
    if zs:
        out["corpusLogLikZ"] = statistics.fmean(zs)
    return out


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def report_instrument(inst):
    o = inst["optimized"]
    ppm = ("" if o["ppmMeanIcBits"] is None
           else f"   PPM {o['ppmMeanIcBits']:.3f} bits/note (in-sample)")
    lines = ["", "PHASE 5 INSTRUMENTATION  (optimized / held-out / corpus LL)",
             f"  measured at the SECTION unit, over "
             f"{o['nSections']} distinct materials -- the unit the beam acts on",
             f"  optimized   mean total {o['total']:.4f}   "
             f"{o['nOutOfBand']:.2f} of {len(OPTIMIZED)} metrics out of "
             f"band{ppm}"]
    lines.append("  held out    (never in the objective -- if these degrade "
                 "while the line above improves, the search is gaming)")
    for k, d in inst["heldOut"].items():
        z = "n/a" if d["z"] is None else f"{d['z']:+.2f}"
        lines.append(f"    {k:<22} {d['value']:8.3f}  band "
                     f"{d['band'][0]}-{d['band'][1]}  z {z}  "
                     f"{d['inBandRate']:.0%} in band   {d['note']}")
    w = inst["wholeTrack"]
    lines.append(f"  whole track {w['nOutOfBand']} of {len(OPTIMIZED)} out of "
                 f"band against the TRACK bands -- reported, not the headline: "
                 f"arch_score's sd collapses 0.441 -> 0.086 at this unit")
    ll = inst["corpusLogLik"]
    if ll.get("bits") is not None:
        z = "n/a" if ll["z"] is None else f"{ll['z']:+.2f}"
        lines.append(f"  corpus LL   {ll['bits']:.3f} bits/note over "
                     f"{ll['nFolds']} held-out folds, z {z}")
        lines.append(f"              {ll['caveat']}")
    return "\n".join(lines)


def report_family(fam):
    lines = [f"CANDIDATE FAMILY  {len(fam['members'])} of {fam['requested']} "
             f"requested, {fam['attempts']} attempts, "
             f"{len(fam['rejected'])} rejected", ""]
    for m in fam["members"]:
        info = m["info"]
        lines.append(f"  #{m['index']:<3} seed {m['seed']:<7} {m['bpm']:3d} bpm  "
                     f"{m['prefer']:<10} {info['nBars']:3d} bars  "
                     f"{len(m['records']):4d} notes")
    for r in fam["rejected"]:
        lines.append(f"  --   seed {r['seed']:<7} {r['bpm']:3d} bpm  "
                     f"REJECTED: {r['why']}")
    return "\n".join(lines)


def report_overfit(res):
    lines = [f"OVERFITTING INSTRUMENTATION  ({res['seeds']} songs per arm)", "",
             "  Phase 5 exit criterion: held-out metrics must not degrade "
             "relative to optimized ones.", ""]
    a, b = res["arms"]["rejection"], res["arms"]["beam"]
    lines.append("  %-26s%22s%20s" % ("", "rejection (matched)", "beam (Phase 5)"))
    lines.append(f"  {'optimized: metrics out':<26}"
                 f"{a.get('optimizedOutOfBand', float('nan')):>22.3f}"
                 f"{b.get('optimizedOutOfBand', float('nan')):>20.3f}")
    lines.append(f"  {'optimized: objective':<26}"
                 f"{a.get('optimizedTotal', float('nan')):>22.4f}"
                 f"{b.get('optimizedTotal', float('nan')):>20.4f}")
    for bucket, keys, tag in (("tracked", TRACKED, "tracked "),
                              ("heldOut", HELD_OUT, "held out ")):
        for k in keys:
            ra, rb = a.get(bucket, {}).get(k), b.get(bucket, {}).get(k)
            if not ra or not rb:
                continue
            lines.append(f"  {tag + k:<26}"
                         f"{ra['mean']:>22.4f}{rb['mean']:>20.4f}")
            lines.append(f"  {'   |z| from corpus mean':<26}"
                         f"{ra['meanAbsZ']:>22.4f}{rb['meanAbsZ']:>20.4f}")
    if a.get("corpusLogLikZ") is not None and b.get("corpusLogLikZ") is not None:
        lines.append(f"  {'corpus LL z (held-out)':<26}"
                     f"{a['corpusLogLikZ']:>22.4f}{b['corpusLogLikZ']:>20.4f}")
    lines.append("")
    lines.append("  Read the held-out rows as |z| from the corpus mean: lower "
                 "is closer to the corpus.")
    lines.append("  A beam that improves the optimized rows while the held-out "
                 "|z| rows rise is gaming.")
    lines.append("  'tracked' is IN the objective -- reported because it is the "
                 "metric this phase failed on, not as a canary.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="ROADMAP Phase 5: beam search over phrase slots",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--bpm", type=int, default=108)
    ap.add_argument("--scale", default="major", choices=("major", "minor"))
    ap.add_argument("--template", default=form.DEFAULT_TEMPLATE,
                    choices=sorted(form.FORM_TEMPLATES))
    ap.add_argument("--width", type=int, default=BEAM_WIDTH)
    ap.add_argument("--proposals", type=int, default=PROPOSALS_PER_SLOT)
    ap.add_argument("--family", type=int, metavar="N",
                    help=f"emit a candidate family of N (Phase 5 asks 12-18)")
    ap.add_argument("--measure-overfit", type=int, metavar="SEEDS",
                    help="A/B the beam against Phase 4 rejection sampling on "
                         "both halves of the metric split")
    ap.add_argument("--out", help="write MIDI here (single song)")
    ap.add_argument("--out-dir", help="write the family's MIDI here")
    ap.add_argument("--json", help="write the full measurement JSON here")
    a = ap.parse_args(argv)

    if a.measure_overfit:
        res = measure_overfit(seeds=a.measure_overfit, bpm=a.bpm,
                              scale=a.scale, template=a.template,
                              width=a.width, proposals=a.proposals)
        print(report_overfit(res))
        if a.json:
            with open(a.json, "w") as fh:
                json.dump(res, fh, indent=2, default=float)
            print(f"\nwrote {a.json}")
        return 0

    if a.family:
        fam = family(n=a.family, seed=a.seed, scale=a.scale,
                     template=a.template, width=a.width,
                     proposals=a.proposals)
        print(report_family(fam))
        if a.out_dir:
            os.makedirs(a.out_dir, exist_ok=True)
            for m in fam["members"]:
                path = os.path.join(a.out_dir, f"candidate_{m['index']:02d}.mid")
                compose.render(m["records"], m["info"]).write(path)
            print(f"\nwrote {len(fam['members'])} files to {a.out_dir}")
        if a.json:
            with open(a.json, "w") as fh:
                json.dump({"members": [
                    {k: v for k, v in m.items()
                     if k not in ("records", "info", "hook")}
                    for m in fam["members"]], "rejected": fam["rejected"]},
                    fh, indent=2, default=float)
            print(f"wrote {a.json}")
        return 0

    records, info = search_song(seed=a.seed, bpm=a.bpm, scale=a.scale,
                                template=a.template, width=a.width,
                                proposals=a.proposals)
    m = compose.measure(records, info)
    print(compose.report(records, info, m))
    inst = instrument(records, info)
    print(report_instrument(inst))
    if a.out:
        compose.render(records, info).write(a.out)
        print(f"\nwrote {a.out}")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"info": info, "measurement": compose._jsonable(m),
                       "instrument": inst}, fh, indent=2, default=float)
        print(f"wrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
