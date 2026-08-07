#!/usr/bin/env python3
"""
scripts/norm_model.py -- the statistical core (T4 of the v9 theory-first
analyzer; see reports/theory_analysis_design.md sections 3.A and 4).

Builds the CORPUS NORM -- smoothed conditional distributions
P(scale-degree, inflection | chord identity), NCT-treatment norms, and
modal-inflection norms -- from the QC-passed subset of data/corpus_aligned.json,
and computes DEVIATION PROFILES of a riff against that norm as ranked
log-odds-ratio entries with confidence intervals and evidence counts.

Why QC-passed sections only: targets_v7/targets_v8 (the calibrated generation
targets this norm must stay commensurable with) were computed over the
22-song HARD-PASS set (data/validated_midis/, see data/qc_report.md).  Using
the same subset keeps "the norm" one consistent population: 22 songs,
84 sections, 5154 sounded notes (printed and asserted at build time).

----------------------------------------------------------------------------
Conditioning contexts and hierarchical backoff
----------------------------------------------------------------------------
The outcome space is the 21-cell vocabulary sd 1-7 x inflection {-1,0,+1}
(every chromatic note in the corpus is a single-semitone inflection -- design
doc section 2 tally; records outside this vocabulary are counted and skipped,
never silently folded).

Context levels, finest first:

  L3 "full"        : (keyModeFamily, chordRootSd, chordType, chordBorrowed)
  L2 "rootQuality" : (keyModeFamily, chordRootSd, thirdQuality maj|min)
  L1 "global"      : any chord (all sounded notes over any chord)
  L0 "uniform"     : 1/21

keyModeFamily ("major"/"minor") is the family of the section's key scale,
decided by the scale's third (SCALE_OFFSETS[scale][2]: 4 semitones -> major
family, 3 -> minor).  It must be part of the context because sd/inflection
are key-relative: "sd 3 over the 1-chord" means E-over-C-major in a major key
but Eb-over-C-minor in a minor key -- pooling them would destroy the very
cells the analyzer exists to find (Temperley & de Clercq's rock-corpus
statistics are likewise split by mode).  thirdQuality is the quality of the
chord's stacked diatonic third in its own scale (borrowed mode if annotated,
else the key scale) -- computed with nct_classify.chord_pc_factors, the same
chord-construction rule the NCT classifier and hookpad_to_midi use.

Applied-dominant chords (chordApplied) fold into their written-root cell --
the same convention nct_classify documents (30 applied chords corpus-wide);
applied is deliberately NOT a context dimension (task-pinned context is
rootSd+type+borrowed).

Smoothing: each level is a Dirichlet-smoothed multinomial whose prior MEAN is
the next-coarser level's distribution (recursive Dirichlet-backoff
interpolation -- the hierarchical-Dirichlet language-model scheme of MacKay &
Peto 1995, "A hierarchical Dirichlet language model", and the Bayesian
Dirichlet smoothing of Zhai & Lafferty 2004):

    P_L(x | ctx) = (count_L(x, ctx) + M * P_{L-1}(x | parent ctx)) / (N_L(ctx) + M)

with prior mass M = ALPHA * K pseudo-notes (K = 21 outcomes).  ALPHA = 1 is
the classical uninformative default -- Laplace's rule of succession (add-one
smoothing, Laplace 1814): at the base of the recursion (L1 backing off to
uniform 1/K) the formula is literally Laplace add-1, (c + 1) / (N + 21).
Justification of the magnitude: the corpus's common contexts carry hundreds
of notes (I-triad in major: >1200), so data dominates (N/(N+21) > 98%),
while a thin context with N = 10 notes leans 21/31 = 68% on its backoff --
the right behaviour for an n = 22-song corpus where rare-context cell
estimates would otherwise be pure noise.

Metrical-position split: the same conditionals are additionally tallied per
metrical position class -- downbeat / strong / offbeat, the project's
existing 3-level accent convention reused via nct_classify.accent_name()
(which cites legacy/compose_v8.py's velocity-accent tiers).  A positional
distribution backs off to the SAME context's position-free distribution
(position is the weakest, last conditioning):

    P(x | ctx, pos) = (count(x, ctx, pos) + M * P_L3(x | ctx)) / (N(ctx, pos) + M)

Index convention: corpus_align emits 1-indexed bar/beatInBar; riff_lift and
accent_name() use 0-based (0 = downbeat).  prepare_section_records()
normalizes corpus records to 0-based before classification/tallying, so both
sources meet accent_name()'s convention.

----------------------------------------------------------------------------
Deviation statistics
----------------------------------------------------------------------------
Deviations are frequentist 2x2 comparisons on RAW counts (riffCount/riffN vs
corpusCount/corpusN) -- smoothing is for the generative conditionals only,
never for evidence reporting (project rule: every rate ships with its
counts).  Per cell:

  log odds ratio  LOR = ln[(a+1/2)(d+1/2) / ((b+1/2)(c+1/2))]
  standard error  SE  = sqrt(1/(a+1/2) + 1/(b+1/2) + 1/(c+1/2) + 1/(d+1/2))
  ci95            LOR +/- 1.96 * SE

with the Haldane-Anscombe 0.5 continuity correction on every cell (Haldane
1956, Ann. Hum. Genet. 20; Anscombe 1956, Biometrika 43), SE per Woolf's
logit method (Woolf 1955, Ann. Hum. Genet. 19), and z = 1.959964 the exact
0.975 normal quantile.

A cell is SIGNIFICANT only if BOTH gates pass:
  1. |LOR| > EFFECT_FLOOR_LOG_ODDS = ln(2): the odds are at least doubled or
     halved.  Provenance: Chen, Cohen & Chen 2010 (Comm. Statist. 39) map
     OR = 1.68 to Cohen's d = 0.2 ("small"); a floor of OR = 2 sits just
     above "small", so surfaced quirks are at least small-to-medium effects.
  2. the 95% CI excludes 0 (equivalently |LOR|/SE > 1.96).

RANKING: rankScore = |LOR| / SE, i.e. |logOdds| times the inverse-standard-
error evidence weight (inverse-variance weighting, the standard
meta-analytic evidence weight); the score is exactly the Wald z statistic.
Entries are sorted by rankScore descending.

SIGN CONSISTENCY (no magic number -- pure logic): a cell with ZERO riff
occurrences can only deviate in the avoidance direction (negative LOR), and
a cell with zero CORPUS occurrences only in the over-use direction.  The
Haldane-Anscombe correction adds 0.5 phantom occurrences to both sides, so
when riffN << corpusN the phantom riff rate 0.5/(riffN+1) can exceed a tiny
real corpus rate and produce a spurious POSITIVE log odds for something the
riff never plays (e.g. 0/60 vs 1/5154 -> +3.35).  Such sign-inconsistent
cells carry no interpretable information and are dropped entirely.

SHADOWING (de-duplication, no magic number -- the criterion is 100%
overlap): a modal_inflection cell counts the same notes as the per-chord
sd_over_chord cells for that inflection.  When significant sd_over_chord
cells for inflection X already account for ALL of the modal cell's riff
occurrences, the modal cell is one quirk double-reported and is suppressed;
if even one occurrence falls outside significant per-chord cells, the modal
cell survives.

deviation_profile() consumes records that went through nct_classify.classify
(for the nct_treatment cells); on unclassified records those cells are
skipped gracefully (their denominators are 0).

Lifted-MIDI chord contexts: riff_lift emits chordBorrowed = None always and
spells chromatic roots as chordRootSd + chordRootInflection (e.g. bVII =
root 7, inflection -1), while the corpus spells the same chord as a diatonic
root + a `borrowed` mode (bVII = root 7 borrowed "minor" -- riff_lift's own
docstring documents this asymmetry).  record_context() inverts the encoding
for lifted records: it picks borrowed in {None, parallel mode} such that the
chord's root pitch class AND third quality (from the lift's chordQuality
extra) match -- recovering exactly the Theorytab convention (bVII/bVI/bIII
and borrowed iv/i in major; borrowed IV/I in minor).  Unmatched chords keep
borrowed = None and simply back off.

Serialization: the norm is a plain-JSON dict of raw counts (probabilities
are computed at query time from counts + ALPHA, so the cache is exact).
CLI `python3 scripts/norm_model.py --build` writes data/norm_model.json;
`--analyze some.mid` prints a riff's top deviations against the cache.

Public API:
    load_corpus_sections(path)      -> sections dict
    prepare_section_records(sec)    -> (classified 0-based records, scale, beatsPerBar)
    build_norm(sections)            -> norm dict (QC-passed sections only)
    save_norm(norm, path) / load_norm(path)
    sd_probability(norm, sd, inflection, ctx=None, position=None) -> (p, servedLevel)
    record_context(rec, scale)      -> context dict or None
    chord_label(ctx)                -> "I" / "bVII" / "V7" ...
    deviation_profile(riff_records, norm, scale="major") -> ranked entry list
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nct_classify import (  # noqa: E402
    RESOLVED_NCT_TYPES,
    accent_name,
    chord_pc_factors,
    classify,
    treatment_profile,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_PATH = os.path.join(ROOT, "data", "corpus_aligned.json")
NORM_PATH = os.path.join(ROOT, "data", "norm_model.json")

# ---------------------------------------------------------------------------
# Constants (provenance in module docstring)
# ---------------------------------------------------------------------------
ALPHA = 1.0
# Laplace add-one pseudo-count per outcome cell (Laplace's rule of
# succession, the classical uninformative Dirichlet default; see docstring).

OUTCOMES = [
    ("#" if infl > 0 else "b" if infl < 0 else "") + str(sd)
    for sd in range(1, 8) for infl in (-1, 0, 1)
]
# 21 cells: sd 1-7 x inflection -1/0/+1.  Every chromatic note in the corpus
# is a single-semitone inflection (design doc section 2 chromatic tally).

N_OUTCOMES = len(OUTCOMES)          # K = 21
PRIOR_MASS = ALPHA * N_OUTCOMES     # M = alpha*K = 21 pseudo-notes/context

EFFECT_FLOOR_LOG_ODDS = math.log(2.0)
# ln(2) ~ 0.693: odds at least doubled/halved (Chen, Cohen & Chen 2010 --
# OR 1.68 ~ Cohen's d 0.2 "small"; OR 2 sits just above "small").

Z_95 = 1.959964
# Exact 0.975 quantile of the standard normal (95% two-sided CI).

HALDANE_ANSCOMBE_C = 0.5
# Continuity correction added to every 2x2 cell (Haldane 1956; Anscombe
# 1956); makes log odds and Woolf SE finite for zero cells.

POSITIONS = ("downbeat", "strong", "offbeat")
# The project's 3-level metrical accent convention (nct_classify.accent_name,
# citing legacy/compose_v8.py's velocity-accent tiers).

MAJ_THIRD, MIN_THIRD = 4, 3   # semitone sizes of major/minor thirds

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]

# Lift chordQuality -> third quality (riff_lift.FACTOR_SEMITONES qualities).
_LIFT_QUALITY_THIRD = {"maj": "maj", "maj7": "maj", "dom7": "maj",
                       "min": "min", "min7": "min"}


def sd_label(sd, inflection):
    """21-cell outcome label: sd 6 inflection -1 -> 'b6'."""
    infl = int(inflection or 0)
    return ("#" if infl > 0 else "b") * abs(infl) + str(int(sd))


def mode_family(scale):
    """'major' or 'minor' family by the scale's third (docstring rule)."""
    fake = {"chordRootSd": 1, "chordType": 5, "chordBorrowed": None}
    pcf = chord_pc_factors(fake, scale or "major")
    third = (pcf[1][0] - pcf[0][0]) % 12
    return "major" if third == MAJ_THIRD else "minor"


# ---------------------------------------------------------------------------
# Chord context
# ---------------------------------------------------------------------------
def _stack_info(root_sd, chord_borrowed, scale):
    """(root_pc, third_semitones) of a triad stacked on root_sd in
    `scale` with optional borrowed-mode override -- via the shared
    nct_classify.chord_pc_factors construction rule."""
    fake = {"chordRootSd": root_sd, "chordType": 5,
            "chordBorrowed": chord_borrowed}
    pcf = chord_pc_factors(fake, scale)
    return pcf[0][0], (pcf[1][0] - pcf[0][0]) % 12


def _infer_lift_borrowed(rec, family_scale):
    """Invert Theorytab's borrowed-chord encoding for a lifted-MIDI record
    (module docstring, 'Lifted-MIDI chord contexts'): choose borrowed in
    {None, parallel mode} matching the chord's root pc (written root +
    chordRootInflection) and third quality (chordQuality)."""
    root = rec["chordRootSd"]
    root_infl = rec.get("chordRootInflection") or 0
    want_third = (MAJ_THIRD
                  if _LIFT_QUALITY_THIRD.get(rec.get("chordQuality")) == "maj"
                  else MIN_THIRD)
    plain_pc, _ = _stack_info(root, None, family_scale)
    expected_root_pc = (plain_pc + root_infl) % 12
    parallel = "minor" if family_scale == "major" else "major"
    for cand in (None, parallel):
        pc, third = _stack_info(root, cand, family_scale)
        if pc == expected_root_pc and third == want_third:
            return cand
    return None   # unmatched: stays un-borrowed, will back off


def record_context(rec, scale):
    """Chord-identity context of one aligned record, or None if no chord
    sounds.  `scale` = the section's key scale (corpus) or the lift's
    detected mode 'major'/'minor' (riff).  Returns
    {family, rootSd, chordType, borrowed, quality}."""
    root = rec.get("chordRootSd")
    if root is None:
        return None
    family = mode_family(scale)
    ctype = rec.get("chordType") or 5
    if rec.get("chordQuality") is not None:
        # Lifted-MIDI record: borrowed inferred, quality from the template.
        borrowed = _infer_lift_borrowed(rec, family)
        quality = _LIFT_QUALITY_THIRD.get(rec["chordQuality"], "min")
    else:
        borrowed = rec.get("chordBorrowed")
        _, third = _stack_info(root, borrowed, scale)
        quality = "maj" if third == MAJ_THIRD else "min"
    return {"family": family, "rootSd": int(root), "chordType": int(ctype),
            "borrowed": borrowed, "quality": quality}


def ctx_keys(ctx):
    """(full-level key, rootQuality-level key) as JSON-safe strings."""
    full = (f"{ctx['family']}|{ctx['rootSd']}|{ctx['chordType']}"
            f"|{ctx['borrowed'] or '-'}")
    rq = f"{ctx['family']}|{ctx['rootSd']}|{ctx['quality']}"
    return full, rq


def chord_label(ctx):
    """Human-readable roman numeral: case = third quality, b/# prefix when a
    borrowed mode shifts the root pc vs the plain key scale (bVII etc.),
    chordType suffix when beyond a triad.  The fifth quality is not
    inspected (no dim/aug symbol) -- the label is a cell name, not a full
    chord symbol; the statistics key is the context tuple."""
    family = ctx["family"]
    numeral = ROMAN[ctx["rootSd"] - 1]
    plain_pc, _ = _stack_info(ctx["rootSd"], None, family)
    real_pc, _ = _stack_info(ctx["rootSd"], ctx["borrowed"], family)
    diff = (real_pc - plain_pc) % 12
    prefix = "b" if diff == 11 else "#" if diff == 1 else ""
    if ctx["quality"] == "min":
        numeral = numeral.lower()
    suffix = str(ctx["chordType"]) if ctx["chordType"] != 5 else ""
    return prefix + numeral + suffix


# ---------------------------------------------------------------------------
# Norm building
# ---------------------------------------------------------------------------
def load_corpus_sections(path=CORPUS_PATH):
    with open(path) as fh:
        return json.load(fh)["sections"]


def prepare_section_records(section):
    """Normalize one corpus_aligned section to the analyzer's conventions
    and run nct_classify over it.

    - bar/beatInBar shifted 1-indexed -> 0-based (corpus_align emits
      1-indexed; accent_name()/riff_lift use 0 = downbeat).
    - meter = (numBeats of the section's FIRST meter, 4): classify() only
      consumes meter[0].  Sections with mid-section meter changes (1 QC
      section) have later-bar onsets slightly misplaced for phrase
      segmentation -- documented limitation, counted in build meta.
    - scale = the section's FIRST key scale.  No QC section changes key
      (verified at build: keyChangeSections == 0).

    Returns (classified records, scale, beats_per_bar).
    """
    keys = section.get("keys") or [{"scale": "major"}]
    scale = keys[0].get("scale") or "major"
    meters = section.get("meters") or [{"numBeats": 4}]
    beats_per_bar = meters[0].get("numBeats") or 4
    recs = []
    for r in section["records"]:
        r2 = dict(r)
        if r2.get("bar") is not None:
            r2["bar"] = r2["bar"] - 1
        if r2.get("beatInBar") is not None:
            r2["beatInBar"] = r2["beatInBar"] - 1
    # (classify copies records itself; we pass our already-copied dicts)
        recs.append(r2)
    return classify(recs, meter=(beats_per_bar, 4), scale=scale), scale, \
        beats_per_bar


def _new_node():
    return {"n": 0, "counts": {},
            "pos": {p: {"n": 0, "counts": {}} for p in POSITIONS}}


def _bump(node, label, pos):
    node["n"] += 1
    node["counts"][label] = node["counts"].get(label, 0) + 1
    pn = node["pos"][pos]
    pn["n"] += 1
    pn["counts"][label] = pn["counts"].get(label, 0) + 1


def build_norm(sections, qc_only=True):
    """Build the corpus norm from a corpus_aligned.json sections dict.

    qc_only=True (the documented default -- see module docstring) restricts
    to sections with qcPassed, matching the population targets_v7/v8 were
    calibrated on.
    """
    levels = {"full": {}, "rootQuality": {}, "global": _new_node()}
    modal_overall = {"n": 0, "counts": {}}
    modal_per_chord = {}
    all_classified = []
    songs = set()
    n_sections = n_sounded = n_with_chord = 0
    n_out_of_vocab = key_change_sections = meter_change_sections = 0
    family_counts = {"major": 0, "minor": 0}

    for name in sorted(sections):
        sec = sections[name]
        if qc_only and not sec.get("qcPassed"):
            continue
        n_sections += 1
        songs.add(sec.get("songKey", name))
        if len(sec.get("keys") or []) > 1:
            key_change_sections += 1
        if len(sec.get("meters") or []) > 1:
            meter_change_sections += 1
        classified, scale, _bpb = prepare_section_records(sec)
        all_classified.extend(classified)
        family_counts[mode_family(scale)] += 1
        for r in classified:
            if r.get("isRest"):
                continue
            infl = int(r.get("inflection") or 0)
            label = sd_label(r["sd"], infl)
            if label not in OUTCOMES:
                n_out_of_vocab += 1
                continue
            n_sounded += 1
            pos = accent_name(r["beatInBar"])
            modal_overall["n"] += 1
            if infl != 0:
                modal_overall["counts"][label] = \
                    modal_overall["counts"].get(label, 0) + 1
            ctx = record_context(r, scale)
            if ctx is None:
                continue
            n_with_chord += 1
            full_key, rq_key = ctx_keys(ctx)
            _bump(levels["global"], label, pos)
            _bump(levels["full"].setdefault(full_key, _new_node()), label, pos)
            _bump(levels["rootQuality"].setdefault(rq_key, _new_node()),
                  label, pos)
            mpc = modal_per_chord.setdefault(full_key, {"n": 0, "counts": {}})
            mpc["n"] += 1
            if infl != 0:
                mpc["counts"][label] = mpc["counts"].get(label, 0) + 1

    treatment = treatment_profile(all_classified)
    treatment["nResolved"] = sum(
        treatment["nctTypeHistogram"].get(t, 0) for t in RESOLVED_NCT_TYPES)

    return {
        "generator": "scripts/norm_model.py",
        "config": {
            "alpha": ALPHA,
            "priorMass": PRIOR_MASS,
            "outcomes": OUTCOMES,
            "qcOnly": bool(qc_only),
            "effectFloorLogOdds": EFFECT_FLOOR_LOG_ODDS,
            "z95": Z_95,
            "haldaneAnscombeC": HALDANE_ANSCOMBE_C,
        },
        "levels": levels,
        "modal": {"overall": modal_overall, "perChord": modal_per_chord},
        "treatment": treatment,
        "meta": {
            "nSongs": len(songs),
            "nSections": n_sections,
            "nSounded": n_sounded,
            "nWithChord": n_with_chord,
            "nOutOfVocab": n_out_of_vocab,
            "familySectionCounts": family_counts,
            "keyChangeSections": key_change_sections,
            "meterChangeSections": meter_change_sections,
            "nFullContexts": len(levels["full"]),
            "nRootQualityContexts": len(levels["rootQuality"]),
        },
    }


def save_norm(norm, path=NORM_PATH):
    with open(path, "w") as fh:
        json.dump(norm, fh, indent=1)


def load_norm(path=NORM_PATH):
    with open(path) as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# Probability queries (recursive Dirichlet-backoff interpolation)
# ---------------------------------------------------------------------------
def sd_probability(norm, sd, inflection, ctx=None, position=None):
    """P(sd, inflection | ctx[, position]) under the smoothed norm.

    Returns (probability, servedLevel).  servedLevel names the FINEST level
    of the backoff chain that had any corpus evidence (n > 0):
    'full+pos' > 'full' > 'rootQuality' > 'global' > 'uniform'.  The
    probability itself always interpolates the whole chain (docstring
    formula); servedLevel reports where its data support came from.
    """
    label = sd_label(sd, inflection)
    alpha = norm["config"]["alpha"]
    k = len(norm["config"]["outcomes"])
    mass = alpha * k

    g = norm["levels"]["global"]
    p = (g["counts"].get(label, 0) + alpha) / (g["n"] + mass)  # backoff=1/K
    served = "global" if g["n"] > 0 else "uniform"

    node = g
    if ctx is not None:
        full_key, rq_key = ctx_keys(ctx)
        rq = norm["levels"]["rootQuality"].get(rq_key)
        if rq is not None and rq["n"] > 0:
            p = (rq["counts"].get(label, 0) + mass * p) / (rq["n"] + mass)
            served = "rootQuality"
        full = norm["levels"]["full"].get(full_key)
        if full is not None and full["n"] > 0:
            p = (full["counts"].get(label, 0) + mass * p) / (full["n"] + mass)
            served = "full"
            node = full
        else:
            node = rq if rq is not None else g

    if position is not None:
        pn = node["pos"].get(position)
        if pn is not None and pn["n"] > 0:
            p = (pn["counts"].get(label, 0) + mass * p) / (pn["n"] + mass)
            served += "+pos"
    return p, served


# ---------------------------------------------------------------------------
# Deviation engine
# ---------------------------------------------------------------------------
def log_odds_2x2(a, n1, c, n2):
    """Log odds ratio + Woolf SE for riff a/n1 vs corpus c/n2, with the
    Haldane-Anscombe 0.5 correction on all four cells (docstring refs)."""
    h = HALDANE_ANSCOMBE_C
    b, d = n1 - a, n2 - c
    lor = math.log(((a + h) * (d + h)) / ((b + h) * (c + h)))
    se = math.sqrt(1 / (a + h) + 1 / (b + h) + 1 / (c + h) + 1 / (d + h))
    return lor, se


def _entry(kind, cell, a, n1, c, n2, corpus_level):
    """Build one deviation entry, or None for sign-inconsistent cells
    (module docstring, 'SIGN CONSISTENCY')."""
    lor, se = log_odds_2x2(a, n1, c, n2)
    if (a == 0 and lor > 0) or (c == 0 and lor < 0):
        return None
    lo, hi = lor - Z_95 * se, lor + Z_95 * se
    return {
        "kind": kind, "cell": cell,
        "riffCount": a, "riffN": n1,
        "corpusCount": c, "corpusN": n2,
        "corpusLevel": corpus_level,
        "logOdds": lor, "se": se, "ci95": [lo, hi],
        "rankScore": abs(lor) / se,   # |logOdds| * (1/SE) = Wald z
        "significant": (abs(lor) > EFFECT_FLOOR_LOG_ODDS
                        and (lo > 0 or hi < 0)),
    }


def _corpus_node_for(norm, ctx):
    """Finest count level with corpus evidence for a context (raw counts for
    the 2x2 tables; the CI naturally widens for thin levels, so no minimum-N
    threshold beyond n > 0 is imposed)."""
    full_key, rq_key = ctx_keys(ctx)
    full = norm["levels"]["full"].get(full_key)
    if full is not None and full["n"] > 0:
        return full, "full"
    rq = norm["levels"]["rootQuality"].get(rq_key)
    if rq is not None and rq["n"] > 0:
        return rq, "rootQuality"
    return norm["levels"]["global"], "global"


def deviation_profile(riff_records, norm, scale="major"):
    """Ranked deviation entries of a riff against the corpus norm.

    riff_records: aligned records (riff_lift or corpus schema), ideally
    already run through nct_classify.classify (else nct_treatment cells are
    skipped -- their denominators are 0).  `scale`: the riff's key scale
    ('major'/'minor' from riff_lift's detected mode).

    Entry schema, gates, ranking, and the modal shadowing rule are all
    documented in the module docstring.
    """
    entries = []

    # ---- kind 1: sd_over_chord --------------------------------------
    groups = {}
    sounded = [r for r in riff_records if not r.get("isRest")]
    for r in sounded:
        ctx = record_context(r, scale)
        if ctx is None:
            continue
        full_key, _ = ctx_keys(ctx)
        grp = groups.setdefault(full_key, {"ctx": ctx, "n": 0, "counts": {}})
        grp["n"] += 1
        label = sd_label(r["sd"], r.get("inflection") or 0)
        grp["counts"][label] = grp["counts"].get(label, 0) + 1

    sig_sd_by_label = {}   # outcome label -> riff notes covered by
    #                        significant sd_over_chord cells (shadowing)
    for grp in groups.values():
        node, level = _corpus_node_for(norm, grp["ctx"])
        cname = chord_label(grp["ctx"])
        for label in sorted(set(grp["counts"]) | set(node["counts"])):
            a = grp["counts"].get(label, 0)
            c = node["counts"].get(label, 0)
            if a == 0 and c == 0:
                continue
            e = _entry("sd_over_chord", f"{label} over {cname}",
                       a, grp["n"], c, node["n"], level)
            if e is None:
                continue
            entries.append(e)
            if e["significant"]:
                sig_sd_by_label[label] = sig_sd_by_label.get(label, 0) + a

    # ---- kind 2: modal_inflection ------------------------------------
    riff_n = len(sounded)
    riff_infl = {}
    for r in sounded:
        infl = int(r.get("inflection") or 0)
        if infl != 0:
            label = sd_label(r["sd"], infl)
            riff_infl[label] = riff_infl.get(label, 0) + 1
    overall = norm["modal"]["overall"]
    modal_entries = []
    if riff_n > 0 and overall["n"] > 0:
        for label in sorted(set(riff_infl) | set(overall["counts"])):
            a = riff_infl.get(label, 0)
            c = overall["counts"].get(label, 0)
            if a == 0 and c == 0:
                continue
            e = _entry("modal_inflection", f"{label} usage",
                       a, riff_n, c, overall["n"], "overall")
            if e is not None:
                modal_entries.append(e)
    # Shadowing: drop a modal cell fully explained by significant per-chord
    # cells for the same inflection (100%-overlap criterion, docstring).
    for e in modal_entries:
        label = e["cell"].split(" ")[0]
        covered = sig_sd_by_label.get(label, 0)
        if covered > 0 and covered >= e["riffCount"]:
            continue
        entries.append(e)

    # ---- kind 3: nct_treatment ---------------------------------------
    prof = treatment_profile(riff_records)
    corp = norm["treatment"]
    if prof["nNotes"] > 0 and corp["nNotes"] > 0:
        entries.append(_entry(
            "nct_treatment", "chord-tone rate",
            prof["nChordTones"], prof["nNotes"],
            corp["nChordTones"], corp["nNotes"], "treatment"))
    if prof["nNCTs"] > 0 and corp["nNCTs"] > 0:
        for t in sorted(set(prof["nctTypeHistogram"])
                        | set(corp["nctTypeHistogram"])):
            a = prof["nctTypeHistogram"].get(t, 0)
            c = corp["nctTypeHistogram"].get(t, 0)
            if a == 0 and c == 0:
                continue
            entries.append(_entry(
                "nct_treatment", f"NCT type: {t}",
                a, prof["nNCTs"], c, corp["nNCTs"], "treatment"))
        riff_resolved = sum(prof["nctTypeHistogram"].get(t, 0)
                            for t in RESOLVED_NCT_TYPES)
        entries.append(_entry(
            "nct_treatment", "NCT resolution rate",
            riff_resolved, prof["nNCTs"],
            corp["nResolved"], corp["nNCTs"], "treatment"))
        for posname in POSITIONS:
            a = prof["nctByMetricalPosition"].get(posname, 0)
            c = corp["nctByMetricalPosition"].get(posname, 0)
            if a == 0 and c == 0:
                continue
            entries.append(_entry(
                "nct_treatment", f"NCT on {posname}",
                a, prof["nNCTs"], c, corp["nNCTs"], "treatment"))

    entries.sort(key=lambda e: e["rankScore"], reverse=True)
    return entries


def format_entry(e):
    lo, hi = e["ci95"]
    star = "  <-- SIGNIFICANT" if e["significant"] else ""
    return (f"[{e['kind']}] {e['cell']}: riff {e['riffCount']}/{e['riffN']}"
            f" vs corpus {e['corpusCount']}/{e['corpusN']}"
            f" ({e['corpusLevel']})  logOdds {e['logOdds']:+.3f}"
            f" ci95 [{lo:+.3f}, {hi:+.3f}] z {e['rankScore']:.2f}{star}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_build_summary(norm):
    m, cfg = norm["meta"], norm["config"]
    print(f"Norm built from QC-passed corpus: {m['nSongs']} songs, "
          f"{m['nSections']} sections, {m['nSounded']} sounded notes "
          f"({m['nWithChord']} over a chord).")
    print(f"  outcome vocabulary K={len(cfg['outcomes'])}, alpha={cfg['alpha']}"
          f" (prior mass M={cfg['priorMass']:.0f} pseudo-notes/context)")
    print(f"  contexts: {m['nFullContexts']} full, "
          f"{m['nRootQualityContexts']} rootQuality; section families "
          f"{m['familySectionCounts']}")
    print(f"  out-of-vocab notes skipped: {m['nOutOfVocab']}; sections with "
          f"key change {m['keyChangeSections']}, meter change "
          f"{m['meterChangeSections']}")
    t = norm["treatment"]
    print(f"  treatment norm: chordToneRate {t['nChordTones']}/{t['nNotes']}"
          f" = {t['chordToneRate']:.4f}, resolutionRate "
          f"{t['nResolved']}/{t['nNCTs']} = {t['resolutionRate']:.4f}")
    print(f"  NCT types: {t['nctTypeHistogram']}")
    print(f"  modal inflections overall (n={norm['modal']['overall']['n']}): "
          f"{norm['modal']['overall']['counts']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Corpus norm model + deviation engine")
    ap.add_argument("--build", action="store_true",
                    help=f"build the norm from {CORPUS_PATH} and cache it")
    ap.add_argument("--corpus", default=CORPUS_PATH)
    ap.add_argument("--out", default=NORM_PATH)
    ap.add_argument("--analyze", metavar="MIDI",
                    help="lift a MIDI riff and print its deviation profile "
                         "against the cached norm")
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args(argv)

    if args.build:
        norm = build_norm(load_corpus_sections(args.corpus))
        save_norm(norm, args.out)
        _print_build_summary(norm)
        print(f"Wrote {args.out} ({os.path.getsize(args.out) / 1e3:.0f} kB)")
    if args.analyze:
        from riff_lift import lift_midi_file
        norm = load_norm(args.out) if os.path.exists(args.out) \
            else build_norm(load_corpus_sections(args.corpus))
        records, meta = lift_midi_file(args.analyze)
        classified = classify(records, meter=meta["meter"],
                              scale=meta["mode"])
        prof = deviation_profile(classified, norm, scale=meta["mode"])
        print(f"{args.analyze}: {len(records)} notes, key mode {meta['mode']}"
              f", {len(prof)} deviation cells examined, "
              f"{sum(e['significant'] for e in prof)} significant")
        for e in prof[:args.top]:
            print("  " + format_entry(e))
    if not args.build and not args.analyze:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
