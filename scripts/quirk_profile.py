#!/usr/bin/env python3
"""
scripts/quirk_profile.py -- T9 of the v9 theory-first analyzer (Wave 4,
reports/theory_analysis_design.md section 5): unifies every Wave 1-3 analysis
layer (nct_classify, norm_model, rhythm_analysis, schema_mine, ppm_surprisal,
reduction) into ONE ranked "quirk profile" -- the frozen contract the app
(Wave 5) and the generator consume.

This module does not compute any new music theory: it runs the existing
pipeline, normalizes each layer's very different output shape into one
COMMON quirk record, ranks all quirks on one comparable scale, and attaches
a top-level riff summary.

----------------------------------------------------------------------------
1. THE COMMON QUIRK RECORD
----------------------------------------------------------------------------
Every quirk, regardless of source layer, is:

    {
      id                 : stable string id, "{dimension}:{kind}:{slug(cell)}"
      dimension           : 'melody_harmony' | 'rhythm' | 'schema' | 'expectancy'
      kind                : the source layer's own entry-kind tag (e.g.
                            'sd_over_chord', 'nct_treatment', 'modal_inflection',
                            'rhythm_histogram', 'rhythm_template', 'rhythm_swing',
                            'rhythm_syncopation', 'schema_frame', 'ppm_surprisal')
      cell                : the source layer's own cell/frame-key label (raw,
                            for cross-referencing back to the source layer)
      name                : human-readable name, e.g. "b7 over I",
                            "tresillo-heavy", "avoids a common 4-note schema",
                            "high-surprisal b7 over I"
      evidence            : {riffCount, riffN, corpusCount, corpusN} -- None
                            where not applicable to this quirk's statistic
                            (documented per dimension below); every non-None
                            rate ships with BOTH its counts (project rule)
      effectSize          : SIGNED, cross-dimension-comparable effect
                            magnitude (see section 2 -- NORMALIZATION)
      significant         : bool (see section 2 -- SIGNIFICANCE)
      structuralOrSurface : 'structural' | 'surface' | 'unmatched' | 'n/a'
                            (reduction.tag_quirks's own three-way tag for
                            quirks reduction can map to notes; 'n/a' for
                            aggregate rhythm quirks that are not about any
                            particular note -- design doc section 5 spec)
      generationMechanism  : one of the exact 7 strings in the design doc
                            section 5 "Analysis -> generation mapping" table
                            (GENERATION_MECHANISMS below) -- every quirk maps
                            to exactly one (asserted in _mk())
      sourceLayer          : the scripts/*.py module that produced the raw
                            statistic ('norm_model' | 'rhythm_analysis' |
                            'schema_mine' | 'ppm_surprisal')
      rank                 : 1-based position in the final cross-dimension
                            ranking (filled after sorting)
      detail               : OPTIONAL extra diagnostic fields (not part of
                            the frozen contract's required shape -- present
                            only on some kinds, e.g. expectancy's
                            meanICBits/baselineMeanICBits/topViewpoint)
    }

----------------------------------------------------------------------------
2. NORMALIZATION -- one comparable scale across dimensions
----------------------------------------------------------------------------
The four source layers report deviation on THREE different native scales:

  (a) norm_model.deviation_profile (melody_harmony) and schema_mine.riff_frames
      (schema, all three of shared/novel/avoided): log-odds ratios with
      Woolf standard errors (Haldane-Anscombe corrected 2x2 counts) --
      norm_model.py's own documented statistics.  rankScore = |logOdds|/SE
      is exactly the Wald z statistic for "is this cell's riff-vs-corpus
      rate different from chance," already an evidence-WEIGHTED magnitude
      (more evidence -> smaller SE -> bigger z for the same rate gap, so no
      separate "evidence weight" multiplier is needed on top of it).

  (b) rhythm_analysis.rhythm_deviation's metrical-histogram cells and named
      templates ALSO reduce to 2x2 riff-vs-corpus counts (onset-in-cell /
      not, bar-matches-template / not) but rhythm_analysis.py itself only
      computes a plain log-odds + a floor/evidence gate, no SE.  This module
      applies the IDENTICAL Haldane-Anscombe + Woolf-SE + sign-consistency
      formula norm_model.py uses (same imported constants
      EFFECT_FLOOR_LOG_ODDS, Z_95; see _lor_stat below) to the SAME raw
      counts rhythm_analysis already reports, producing a Wald z on the
      SAME scale as (a) -- not a new statistic, the same one applied to a
      second layer's counts.  rhythm_analysis's own LHL/WNBD syncopation
      measures are ALREADY z-scores (riff value vs the per-section corpus
      distribution's mean/std) -- used as-is, same units (a z-score IS a
      Wald-style effect-over-SE statistic by construction).

  (c) ppm_surprisal.surprisal_curve (expectancy): per-note information
      content in BITS (-log2 P).  Riff notes are grouped by the SAME cell
      label norm_model.py's melody_harmony quirks use ("{sdLabel} over
      {chordLabel}", via norm_model.record_context/chord_label) so the
      cross-dimension link the acceptance criteria require -- "the b7-over-I
      signal that norm_model AND ppm_surprisal independently flag" -- is a
      literal shared `cell` string across two quirks with different
      `dimension`/`sourceLayer`.  Effect size: a one-sample z of the GROUP's
      mean information content against the model's cached corpus-wide
      held-out baseline mean (ppm_model.json's baselineMeanIC), using the
      GROUP's own sample standard error (stdev/sqrt(n), n>=2 required,
      ddof=1) -- exactly the same "value vs distribution mean/std" z-score
      pattern (b)'s LHL/WNBD measures already use in this project, extended
      to information content because the cached model does not expose a
      corpus-wide per-note IC standard deviation (only the mean -- see
      DISCREPANCIES below), so the riff's own within-group spread is used as
      the standard-error estimate instead of a corpus population one (a
      documented, weaker-but-honest substitute, not an invented number).
      NOTE: bits vs the natural-log ("nats") units the other layers' log-
      odds live in is IMMATERIAL here -- z = delta/SE is a ratio of two
      quantities in the SAME unit (bits), so any log-base conversion factor
      would appear in both numerator and denominator and cancel exactly.
      The result is dimensionless, exactly like every other layer's z.

So EVERY quirk's effectSize is, in the end, a signed z-style statistic
(effect magnitude divided by its own standard error), making
`sorted by |effectSize| descending` a single, honest, evidence-weighted
cross-dimension ranking.  Ties (equal |effectSize|, essentially never exact
in floating point but possible for hand-built fixtures) are broken by `id`
ascending (documented, deterministic, arbitrary tiebreak with no musical
meaning).

----------------------------------------------------------------------------
SIGNIFICANCE
----------------------------------------------------------------------------
For quirks built from a 2x2 log-odds statistic (melody_harmony, schema,
rhythm_histogram, rhythm_template): significant = BOTH norm_model's gates
(|logOdds| > EFFECT_FLOOR_LOG_ODDS = ln 2 AND the 95% CI excludes 0) --
melody_harmony quirks inherit this directly from norm_model.deviation_profile
(its own `significant` field is reused verbatim); schema/rhythm quirks built
here with _lor_stat apply literally the same two gates via the same imported
constants.  For quirks that are natively z-scores with no odds-ratio concept
(rhythm_syncopation's LHL/WNBD, rhythm_swing, expectancy): significant =
|z| > Z_95 alone (the odds-doubling floor has no meaning for a continuous
z-score; the 95%-CI-equivalent single gate is the standard test for "is this
z-score's underlying difference nonzero").

----------------------------------------------------------------------------
3. STRUCTURAL VS SURFACE
----------------------------------------------------------------------------
melody_harmony (norm_model cells) and schema (schema_mine frame keys) quirks
are run through reduction.tag_quirks (the SAME function, reused verbatim --
not reimplemented) because both kinds carry a 'cell'/'key' label
reduction.py's matchers already understand.  expectancy quirks are grouped
by explicit riff note indices (ppm_surprisal.surprisal_curve carries an
`index` per note), so this module applies reduction's own documented
any-skeleton-note-wins rule DIRECTLY against reduction.reduce()'s
`isSkeleton` array at those indices (same rule, no cell-string round-trip
needed since the note indices are already in hand).  rhythm quirks are
aggregate statistics over a whole riff (an onset-grid cell rate, a per-bar
syncopation score, a template-match rate, a swing estimate) with no specific
note(s) they "are," so structuralOrSurface = 'n/a' -- pinned by the design
doc's own task spec ("'n/a' for aggregate rhythm quirks -- document").

----------------------------------------------------------------------------
4. CONSUMED-SIGNATURE DISCREPANCIES (vs the task's assumed shapes)
----------------------------------------------------------------------------
  - riff_lift: the public entry point for raw (melody_notes, chord_events,
    tempo_bpm, meter) input is `lift_riff`, not `lift_midi_file` (that one
    is MIDI-file-specific and does its own key/tempo-map extraction from a
    pretty_midi.PrettyMIDI object). `analyze_riff` below calls
    riff_lift.estimate_key() once (mirroring lift_midi_file's own internal
    pattern) so the detected (tonic_pc, mode) is available for the summary
    and for nct_classify/deviation_profile's `scale` argument, THEN calls
    lift_riff with that key pinned (so estimate_key is not silently run
    twice with possibly different code paths). A separate convenience
    analyze_midi_file() extracts melody_notes/chord_events/tempo_bpm/meter
    from a real MIDI file (reusing riff_lift.pick_chord_track /
    chord_events_from_track and hitmetrics.pick_melody_track) and calls
    analyze_riff with them -- exercising the documented raw-input signature
    end-to-end even for file-based acceptance runs. Constant-tempo MIDI
    only (raises NotImplementedError on a real tempo map): lift_midi_file's
    tick-based time_to_beats exactness is NOT re-derived here since
    analyze_riff's own documented signature takes a single tempo_bpm float,
    not a callable -- both of this project's real fixtures (track_v8.mid,
    track_v3.mid) are single-tempo, so this is unexercised but real
    limitation, not a hidden approximation.
  - rhythm_analysis has NO cached corpus-norm JSON (unlike norm_model,
    schema_mine, ppm_surprisal, each of which caches to data/*.json).
    rhythm_norms() must be computed from data/corpus_aligned.json at
    call time; this module caches that computation in-process (lru_cache)
    rather than per-call, but the very first call still pays the cost of
    loading and scanning the QC corpus once. Documented, not hidden.
  - rhythm_analysis.rhythm_deviation raises ValueError for any riff whose
    meter is not 4/4 (its 16-cell histogram/template machinery is 4/4-only,
    per its own docstring). analyze_riff catches this and simply omits the
    rhythm dimension's histogram/template/lhl/wnbd/swing quirks for
    non-4/4 riffs (documented limitation, not silently wrong output).
"""

import argparse
import functools
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nct_classify  # noqa: E402
import norm_model  # noqa: E402
import ppm_surprisal  # noqa: E402
import reduction  # noqa: E402
import rhythm_analysis  # noqa: E402
import riff_lift  # noqa: E402
import schema_mine  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# Schema version -- the frozen contract. Bump on any breaking field change.
# ---------------------------------------------------------------------------
SCHEMA_VERSION = "1.0.0"

DIMENSIONS = ["melody_harmony", "rhythm", "schema", "expectancy"]

# Verbatim from reports/theory_analysis_design.md section 5, "Analysis ->
# generation mapping" table (the "Generation mechanism" column, in table
# order). Every quirk's generationMechanism must be one of these 7 strings
# (asserted in _mk()).
GENERATION_MECHANISMS = [
    "Bias degree choice when that chord sounds",             # 0
    "NCT insertion/resolution rules in phrase construction",  # 1
    "Scale substitution + borrowed-chord unlock",              # 2
    "Onset-grid template for phrase rhythms",                  # 3
    "Pre-beat onset shifting with tie-over",                   # 4
    "Quote machinery lifted to scale-degree space",             # 5
    "Leap-continuation bias in phrase building",                # 6
]
GM_SD_OVER_CHORD, GM_NCT, GM_MODAL, GM_RHYTHM_TEMPLATE, GM_SYNCOPATION, \
    GM_SCHEMA, GM_CONTOUR = GENERATION_MECHANISMS

# kind -> generationMechanism, for kinds whose mechanism is fixed regardless
# of content (design doc table rows 1-3, 4/6 (rhythm), 5 (schema)).
MECHANISM_BY_KIND = {
    "sd_over_chord": GM_SD_OVER_CHORD,
    "nct_treatment": GM_NCT,
    "modal_inflection": GM_MODAL,
    "rhythm_histogram": GM_RHYTHM_TEMPLATE,
    "rhythm_template": GM_RHYTHM_TEMPLATE,
    "rhythm_swing": GM_RHYTHM_TEMPLATE,
    "rhythm_syncopation": GM_SYNCOPATION,
    "schema_frame": GM_SCHEMA,
}

# ppm_surprisal VIEWPOINTS -> generationMechanism, for expectancy quirks
# (whose mechanism depends on WHICH feature stream was most surprised --
# ppm_surprisal.py's own "attribution", topViewpoint):
#   sd / sd_x_chordfn / sd_x_metric  -- all three predict the scale-degree
#     TARGET (marginalized onto it, ppm_surprisal.py docstring section 3),
#     so whichever fires, the generative lever is the same: bias the degree
#     distribution (chord-conditioned or metrically-conditioned).
#   interval / contour  -- pitch-motion-shape viewpoints -> the design doc's
#     own "Contour signature" mechanism.
#   ioi_class / dur_class  -- pure rhythm-grid viewpoints -> "Rhythm
#     template" mechanism (same as rhythm_histogram/rhythm_template above).
#   interval_x_metric  -- interval habit tied to metrical position ->
#     "Syncopation type" mechanism (the design doc's own pairing of
#     metrical-position-linked habits with pre-beat/tie-over shifting).
VIEWPOINT_MECHANISM = {
    "sd": GM_SD_OVER_CHORD,
    "sd_x_chordfn": GM_SD_OVER_CHORD,
    "sd_x_metric": GM_SD_OVER_CHORD,
    "interval": GM_CONTOUR,
    "contour": GM_CONTOUR,
    "ioi_class": GM_RHYTHM_TEMPLATE,
    "dur_class": GM_RHYTHM_TEMPLATE,
    "interval_x_metric": GM_SYNCOPATION,
}

# Candidate-list caps (documented, not a statistical constant): schema_mine
# can emit far more novel/shared frames than are useful to run the 2x2 stat
# over -- restrict to the top SCHEMA_TOP_K of each by schema_mine's OWN
# within-kind ranking (novel: len**2*count "score"; shared: corpus
# salience) before computing this module's cross-dimension statistic, so
# the profile computation stays bounded on a long riff without silently
# hiding a truly dominant frame's evidence (its counts are still exact when
# it IS in the candidate list). 10 = schema_mine.riff_frames's own default
# `top_n_avoid`, reused here as the SAME cap for symmetry across the three
# schema quirk kinds (novel/shared/avoided).
SCHEMA_TOP_K = 10

# Minimum group size for the expectancy dimension's one-sample z (module
# docstring section 2(c)): a sample standard error needs >= 2 observations
# (ddof=1 sample stdev is undefined at n=1).
MIN_EXPECTANCY_GROUP = 2

PC_NAMES = riff_lift.PC_NAMES


# ---------------------------------------------------------------------------
# id / name helpers
# ---------------------------------------------------------------------------
def _slug(s):
    out = []
    for ch in str(s).lower():
        out.append(ch if ch.isalnum() else "_")
    slug = "".join(out)
    while "__" in slug:
        slug = slug.replace("__", "_")
    return slug.strip("_")


def _mk(dimension, kind, cell, name, evidence, effect_size, significant,
        structural_or_surface, source_layer, generation_mechanism=None,
        detail=None):
    if generation_mechanism is None:
        generation_mechanism = MECHANISM_BY_KIND[kind]
    assert generation_mechanism in GENERATION_MECHANISMS, \
        f"unmapped generationMechanism for kind {kind!r}: {generation_mechanism!r}"
    q = {
        "id": f"{dimension}:{kind}:{_slug(cell)}",
        "dimension": dimension,
        "kind": kind,
        "cell": cell,
        "name": name,
        "evidence": evidence,
        "effectSize": effect_size,
        "significant": bool(significant),
        "structuralOrSurface": structural_or_surface,
        "generationMechanism": generation_mechanism,
        "sourceLayer": source_layer,
    }
    if detail:
        q["detail"] = detail
    return q


# ---------------------------------------------------------------------------
# Shared 2x2 log-odds statistic (module docstring section 2(b)): the SAME
# Haldane-Anscombe-corrected Woolf log-odds + CI + sign-consistency rule as
# norm_model.py's private _entry(), reproduced here (not imported -- it's
# underscore-private) for kinds outside norm_model's own domain (rhythm
# cells/templates, schema frames). Constants imported from norm_model, not
# re-derived, so there is exactly one set of numbers with that provenance.
# ---------------------------------------------------------------------------
def _lor_stat(a, n1, c, n2):
    lor, se = norm_model.log_odds_2x2(a, n1, c, n2)
    if (a == 0 and lor > 0) or (c == 0 and lor < 0):
        return None   # sign-inconsistent (norm_model.py docstring rule)
    lo, hi = lor - norm_model.Z_95 * se, lor + norm_model.Z_95 * se
    significant = (abs(lor) > norm_model.EFFECT_FLOOR_LOG_ODDS
                   and (lo > 0 or hi < 0))
    return {"logOdds": lor, "se": se, "ci95": [lo, hi],
            "z": abs(lor) / se, "significant": significant}


def _cell_name_16th(i):
    """Human label for a 16th-grid cell index (4/4, cell = beat*4 + sub)."""
    beat = i // 4 + 1
    suffix = {0: "", 1: " e", 2: " &", 3: " a"}[i % 4]
    return f"beat {beat}{suffix}"


def _frame_len_from_key(key):
    """Frame length from a schema_mine frame key 'L{n}|...' -- same parsing
    as schema_mine._frame_len (private), reproduced here (one-liner)."""
    return int(key[1:key.index("|")])


# ---------------------------------------------------------------------------
# Cached corpus-model loaders (module docstring DISCREPANCIES: rhythm_norms
# has no on-disk cache, so it is computed once per process and memoized).
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _load_norm():
    return norm_model.load_norm()


@functools.lru_cache(maxsize=1)
def _load_schema_table():
    return schema_mine.load_table()


@functools.lru_cache(maxsize=1)
def _load_ppm_model():
    return ppm_surprisal.load_model()


@functools.lru_cache(maxsize=1)
def _load_corpus_sections():
    return norm_model.load_corpus_sections()


@functools.lru_cache(maxsize=1)
def _load_rhythm_norms():
    return rhythm_analysis.rhythm_norms(_load_corpus_sections())


# ---------------------------------------------------------------------------
# Dimension builders
# ---------------------------------------------------------------------------
def _melody_harmony_quirks(tagged_devs):
    out = []
    for e in tagged_devs:
        se = e.get("se") or 0.0
        signed_z = (e["logOdds"] / se) if se else 0.0
        out.append(_mk(
            dimension="melody_harmony", kind=e["kind"], cell=e["cell"],
            name=e["cell"],
            evidence={"riffCount": e["riffCount"], "riffN": e["riffN"],
                      "corpusCount": e["corpusCount"], "corpusN": e["corpusN"]},
            effect_size=signed_z,
            significant=e["significant"],
            structural_or_surface=e["structuralTag"],
            source_layer="norm_model",
        ))
    return out


def _rhythm_quirks(riff_dev, rnorms):
    out = []
    if riff_dev is None:
        return out

    for c in riff_dev["histogram"]["cells"]:
        if not c["flagged"]:
            continue
        stat = _lor_stat(c["riffCount"], c["riffN"], c["corpusCount"], c["corpusN"])
        if stat is None:
            continue
        label = _cell_name_16th(c["cell"])
        out.append(_mk(
            dimension="rhythm", kind="rhythm_histogram",
            cell=f"onset rate at {label}",
            name=f"onset emphasis at {label}",
            evidence={"riffCount": c["riffCount"], "riffN": c["riffN"],
                      "corpusCount": c["corpusCount"], "corpusN": c["corpusN"]},
            effect_size=math.copysign(stat["z"], stat["logOdds"]),
            significant=stat["significant"],
            structural_or_surface="n/a", source_layer="rhythm_analysis",
        ))

    l = riff_dev["lhl"]
    if l["corpus"]["std"] and l["z"] is not None:
        out.append(_mk(
            dimension="rhythm", kind="rhythm_syncopation",
            cell="LHL syncopation per bar",
            name="syncopated (Longuet-Higgins & Lee)" if l["z"] > 0
                 else "unsyncopated (Longuet-Higgins & Lee)",
            evidence={"riffCount": None, "riffN": l["riffBars"],
                      "corpusCount": None, "corpusN": l["corpus"]["n"]},
            effect_size=l["z"], significant=abs(l["z"]) > norm_model.Z_95,
            structural_or_surface="n/a", source_layer="rhythm_analysis",
        ))

    w = riff_dev["wnbd"]
    if w["corpus"]["std"] and w["z"] is not None:
        out.append(_mk(
            dimension="rhythm", kind="rhythm_syncopation",
            cell="WNBD syncopation per note",
            name="syncopated (Weighted Note-to-Beat Distance)" if w["z"] > 0
                 else "unsyncopated (Weighted Note-to-Beat Distance)",
            evidence={"riffCount": None, "riffN": w["riffOnsets"],
                      "corpusCount": None, "corpusN": w["corpus"]["n"]},
            effect_size=w["z"], significant=abs(w["z"]) > norm_model.Z_95,
            structural_or_surface="n/a", source_layer="rhythm_analysis",
        ))

    for name, t in riff_dev["templates"].items():
        r, c = t["riff"], t["corpus"]
        if not r["nBars"] or not c["nBars"]:
            continue
        stat = _lor_stat(r["nMatched"], r["nBars"], c["nMatched"], c["nBars"])
        if stat is None:
            continue
        human = name.replace("_", " ")
        label = f"{human}-heavy" if stat["logOdds"] > 0 else f"{human}-avoidant"
        out.append(_mk(
            dimension="rhythm", kind="rhythm_template", cell=f"{name} rate",
            name=label,
            evidence={"riffCount": r["nMatched"], "riffN": r["nBars"],
                      "corpusCount": c["nMatched"], "corpusN": c["nBars"]},
            effect_size=math.copysign(stat["z"], stat["logOdds"]),
            significant=stat["significant"],
            structural_or_surface="n/a", source_layer="rhythm_analysis",
        ))

    sw = riff_dev["swing"]
    riff_est = sw["riff"]["estimate"]
    corpus_vals = rnorms["swing"]["swungValues"]
    if riff_est is not None and len(corpus_vals) >= 2:
        cm = statistics.mean(corpus_vals)
        cs = statistics.stdev(corpus_vals)
        if cs > 0:
            z = (riff_est - cm) / cs
            out.append(_mk(
                dimension="rhythm", kind="rhythm_swing", cell="swing ratio",
                name="swing feel" if z > 0 else "straighter-than-corpus feel",
                evidence={"riffCount": sw["riff"]["nPairs"],
                          "riffN": sw["riff"]["nPairs"],
                          "corpusCount": rnorms["swing"]["nSwung"],
                          "corpusN": rnorms["swing"]["nSections"]},
                effect_size=z, significant=abs(z) > norm_model.Z_95,
                structural_or_surface="n/a", source_layer="rhythm_analysis",
            ))
    return out


def _schema_quirks(frames_report, schema_table, records, red, mode, meter):
    totals = {int(k): v for k, v in schema_table["totalWindowsByLen"].items()}
    riff_wins = {int(k): v for k, v in frames_report["riffWindowsByLen"].items()}
    pending = []

    def add(key, a, n1, c, n2, name):
        stat = _lor_stat(a, n1, c, n2)
        if stat is None:
            return
        pending.append({
            "key": key,
            "evidence": {"riffCount": a, "riffN": n1, "corpusCount": c, "corpusN": n2},
            "effectSize": math.copysign(stat["z"], stat["logOdds"]),
            "significant": stat["significant"],
            "name": name,
        })

    for d in frames_report["novel"][:SCHEMA_TOP_K]:
        n = d["len"]
        add(d["key"], d["riffCount"], riff_wins.get(n, 0), 0, totals.get(n, 0),
            f"novel {n}-note melodic idea (unseen in corpus)")

    for d in frames_report["shared"][:SCHEMA_TOP_K]:
        n = _frame_len_from_key(d["key"])
        n1 = riff_wins.get(n, 0)
        stat_probe = _lor_stat(d["riffCount"], n1, d["corpusCount"], totals.get(n, 0))
        if stat_probe is None:
            continue
        verb = "overuses" if stat_probe["logOdds"] > 0 else "underuses"
        add(d["key"], d["riffCount"], n1, d["corpusCount"], totals.get(n, 0),
            f"{verb} a common {n}-note schema")

    for d in frames_report["avoided"]:
        if not d["flagged"]:
            continue
        n = _frame_len_from_key(d["key"])
        add(d["key"], 0, d["riffWindows"], d["corpusCount"], totals.get(n, 0),
            f"avoids a common {n}-note schema")

    if not pending:
        return []

    tagged = reduction.tag_quirks([{"key": p["key"]} for p in pending],
                                   records, red, scale=mode, meter=meter)
    out = []
    for p, t in zip(pending, tagged):
        out.append(_mk(
            dimension="schema", kind="schema_frame", cell=p["key"],
            name=p["name"], evidence=p["evidence"],
            effect_size=p["effectSize"], significant=p["significant"],
            structural_or_surface=t["structuralTag"], source_layer="schema_mine",
        ))
    return out


def _expectancy_quirks(curve, classified, ppm_model, mode, red):
    baseline = ppm_model.get("baselineMeanIC")
    if baseline is None or not curve:
        return []
    groups = defaultdict(list)
    for note in curve:
        idx = note["index"]
        rec = classified[idx]
        ctx = norm_model.record_context(rec, mode)
        cell = (f"{note['sdLabel']} over {norm_model.chord_label(ctx)}" if ctx
                else f"{note['sdLabel']} (no chord)")
        groups[cell].append((idx, note))

    out = []
    for cell, items in groups.items():
        ics = [n["icCombined"] for _, n in items]
        n = len(ics)
        if n < MIN_EXPECTANCY_GROUP:
            continue
        mean_ic = sum(ics) / n
        std = statistics.stdev(ics)
        if std <= 0:
            continue
        se = std / math.sqrt(n)
        z = (mean_ic - baseline) / se
        idxs = [i for i, _ in items]
        structural = any(red["isSkeleton"][i] for i in idxs)
        top_vp = Counter(n_["topViewpoint"] for _, n_ in items).most_common(1)[0][0]
        out.append(_mk(
            dimension="expectancy", kind="ppm_surprisal", cell=cell,
            name=(f"high-surprisal {cell}" if z > 0 else f"low-surprisal {cell}"),
            evidence={"riffCount": n, "riffN": len(curve),
                      "corpusCount": None, "corpusN": None},
            effect_size=z, significant=abs(z) > norm_model.Z_95,
            structural_or_surface=("structural" if structural else "surface"),
            source_layer="ppm_surprisal",
            generation_mechanism=VIEWPOINT_MECHANISM[top_vp],
            detail={"meanICBits": mean_ic, "baselineMeanICBits": baseline,
                    "topViewpoint": top_vp, "n": n},
        ))
    return out


# ---------------------------------------------------------------------------
# Top-level entry point
# ---------------------------------------------------------------------------
def analyze_riff(melody_notes, chord_events=None, tempo_bpm=None, meter=(4, 4),
                  key=None):
    """Run the full Wave 1-3 pipeline on a raw riff and return the unified,
    ranked quirk profile (module docstring, section 1 for the schema).

    melody_notes, chord_events, tempo_bpm, meter, key : same shapes/meaning
        as riff_lift.lift_riff (module docstring, DISCREPANCIES). key=None
        estimates the key exactly once via riff_lift.estimate_key.
    """
    norm = _load_norm()
    schema_table = _load_schema_table()
    ppm_model = _load_ppm_model()
    rnorms = _load_rhythm_norms()

    if key is None:
        key = riff_lift.estimate_key(melody_notes, chord_events)
    tonic_pc, mode = key
    records = riff_lift.lift_riff(melody_notes, chord_events, tempo_bpm=tempo_bpm,
                                   meter=meter, key=key)
    classified = nct_classify.classify(records, meter=meter, scale=mode)

    devs = norm_model.deviation_profile(classified, norm, scale=mode)
    red = reduction.reduce(records, meter=meter, scale=mode)
    tagged_devs = reduction.tag_quirks(devs, records, red, scale=mode, meter=meter)

    try:
        riff_dev = rhythm_analysis.rhythm_deviation(records, rnorms, ts=meter)
    except ValueError:
        riff_dev = None

    bpb = meter[0] * 4.0 / meter[1]
    frames_report = schema_mine.riff_frames(records, schema_table,
                                             top_n_avoid=SCHEMA_TOP_K,
                                             beats_per_bar=bpb)

    curve = ppm_surprisal.surprisal_curve(ppm_model, records, scale=mode)

    mh_quirks = _melody_harmony_quirks(tagged_devs)
    rh_quirks = _rhythm_quirks(riff_dev, rnorms)
    sc_quirks = _schema_quirks(frames_report, schema_table, records, red, mode, meter)
    ex_quirks = _expectancy_quirks(curve, classified, ppm_model, mode, red)

    all_quirks = mh_quirks + rh_quirks + sc_quirks + ex_quirks
    all_quirks.sort(key=lambda q: (-abs(q["effectSize"]), q["id"]))
    for i, q in enumerate(all_quirks, 1):
        q["rank"] = i

    treat = nct_classify.treatment_profile(classified)
    mean_ic = (sum(n["icCombined"] for n in curve) / len(curve)) if curve else None
    baseline_ic = ppm_model.get("baselineMeanIC")
    dominant_modal = next((q for q in all_quirks
                            if q["kind"] == "modal_inflection" and q["significant"]),
                           None)

    counts_by_dim = {d: 0 for d in DIMENSIONS}
    sig_by_dim = {d: 0 for d in DIMENSIONS}
    for q in all_quirks:
        counts_by_dim[q["dimension"]] += 1
        if q["significant"]:
            sig_by_dim[q["dimension"]] += 1

    profile = {
        "schemaVersion": SCHEMA_VERSION,
        "summary": {
            "key": {"tonicPc": tonic_pc, "tonicName": PC_NAMES[tonic_pc], "mode": mode},
            "meter": list(meter),
            "nNotes": len(records),
            "meanICBits": mean_ic,
            "corpusBaselineMeanICBits": baseline_ic,
            "meanICDeltaBits": ((mean_ic - baseline_ic)
                                 if (mean_ic is not None and baseline_ic is not None)
                                 else None),
            "chordToneRate": treat["chordToneRate"],
            "chordToneEvidence": {"nChordTones": treat["nChordTones"],
                                   "nNotes": treat["nNotes"]},
            "dominantModalInflection": (dominant_modal["cell"] if dominant_modal
                                         else None),
            "countsByDimension": counts_by_dim,
            "countsSignificantByDimension": sig_by_dim,
            "nQuirks": len(all_quirks),
            "nSignificant": sum(1 for q in all_quirks if q["significant"]),
        },
        "quirks": all_quirks,
    }
    return profile


# ---------------------------------------------------------------------------
# MIDI-file convenience wrapper (module docstring, DISCREPANCIES)
# ---------------------------------------------------------------------------
def _extract_midi_inputs(path, melody_track=None, use_chords=True):
    import pretty_midi
    from hitmetrics import detect_key, pick_melody_track

    pm = pretty_midi.PrettyMIDI(path)
    times, tempi = pm.get_tempo_changes()
    if len(times) > 1:
        raise NotImplementedError(
            f"{path} has a real tempo map ({len(times)} tempo events); "
            "analyze_riff's documented signature takes a single tempo_bpm "
            "float (see module docstring DISCREPANCIES) -- use "
            "riff_lift.lift_midi_file + the internal pipeline directly for "
            "tempo-changing files.")
    tempo_bpm = float(tempi[0])

    mel = pick_melody_track(pm, melody_track)
    if mel is None:
        raise SystemExit(f"No suitable melody track found in {path}.")
    chord_events = None
    if use_chords:
        chord_inst = riff_lift.pick_chord_track(pm, mel)
        if chord_inst is not None:
            chord_events = riff_lift.chord_events_from_track(chord_inst)

    ts = pm.time_signature_changes
    meter = (ts[0].numerator, ts[0].denominator) if ts else (4, 4)
    key = detect_key(pm)

    melody_notes = [{"pitch": n.pitch, "start": n.start, "dur": n.end - n.start}
                    for n in mel.notes]
    return melody_notes, chord_events, tempo_bpm, meter, key


def analyze_midi_file(path, melody_track=None, use_chords=True):
    """Convenience entry point: lift + analyze a real MIDI file, via the
    SAME raw-input analyze_riff() signature (module docstring,
    DISCREPANCIES) -- not a separate code path."""
    melody_notes, chord_events, tempo_bpm, meter, key = _extract_midi_inputs(
        path, melody_track, use_chords)
    return analyze_riff(melody_notes, chord_events, tempo_bpm=tempo_bpm,
                         meter=meter, key=key)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def print_profile(profile, top=15):
    s = profile["summary"]
    print(f"schemaVersion {profile['schemaVersion']}  "
          f"key {s['key']['tonicName']} {s['key']['mode']}  "
          f"notes {s['nNotes']}  meter {s['meter'][0]}/{s['meter'][1]}")
    print(f"  chordToneRate {s['chordToneRate']:.4f} "
          f"({s['chordToneEvidence']['nChordTones']}/{s['chordToneEvidence']['nNotes']})"
          + (f"  meanIC {s['meanICBits']:.3f} bits (corpus baseline "
             f"{s['corpusBaselineMeanICBits']:.3f}, delta "
             f"{s['meanICDeltaBits']:+.3f})" if s['meanICBits'] is not None else ""))
    print(f"  dominant modal inflection: {s['dominantModalInflection']}")
    print(f"  quirks by dimension: {s['countsByDimension']}  "
          f"(significant: {s['countsSignificantByDimension']})")
    print(f"\nTop {top} of {s['nQuirks']} ranked quirks "
          f"({s['nSignificant']} significant):")
    for q in profile["quirks"][:top]:
        star = "*" if q["significant"] else " "
        ev = q["evidence"]
        evstr = (f"{ev['riffCount']}/{ev['riffN']} vs {ev['corpusCount']}/{ev['corpusN']}"
                 if ev["riffCount"] is not None and ev["corpusCount"] is not None
                 else f"n={ev['riffN']}")
        print(f"  {q['rank']:>2}.{star} [{q['dimension']:<14}] {q['name']:<45} "
              f"effect={q['effectSize']:+7.3f}  {q['structuralOrSurface']:<10} "
              f"({evstr})  -> {q['generationMechanism']}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Unified ranked quirk profile (design doc section 5)")
    ap.add_argument("midi", nargs="?", default=os.path.join(ROOT, "data", "track_v8.mid"))
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--json", default=None, help="also write the full profile here")
    args = ap.parse_args(argv)

    profile = analyze_midi_file(args.midi)
    print_profile(profile, top=args.top)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(profile, fh, indent=1)
        print(f"\nWrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
