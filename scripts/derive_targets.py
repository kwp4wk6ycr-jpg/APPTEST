#!/usr/bin/env python3
"""derive_targets.py -- regenerate `scripts/targets.py`, the project's single
source of truth for target bands.

    python scripts/derive_targets.py            # rewrite scripts/targets.py
    python scripts/derive_targets.py --check    # fail if regeneration differs

WHY THIS EXISTS
===============
This replaces targets_v3/v5/v6/v7/v8/v8_dispersion/v8_dynamics/v9/v10 --
ten modules, of which four were imported by nothing and the newest computed
its bands AT IMPORT TIME. That last property is the one worth naming: it
made the project's source of truth invisible to `git diff` and able to
change silently whenever data/validated_midis/ changed. It also forced a
choice between reproducibility and auditability.

The split here gets both:

  - THIS FILE is hand-written. All rationale, citations and judgement calls
    live here, in the LITERATURE_BANDS block below.
  - `targets.py` is GENERATED and pure data -- literal dicts, no imports, no
    computation. A band change shows up as a readable diff, and CI asserts
    that regenerating is a no-op (tests/test_targets_generated.py), so the
    literal cannot drift from the corpus it claims to describe.

Because targets.py imports nothing, hitmetrics.py can import it directly
without a cycle. That retires the project's longest-standing footgun: the
bare `hitmetrics.py song.mid` CLI used to score against a stale built-in
preset dict rather than any targets file, so its numbers silently disagreed
with every documented figure unless you passed --targets.

METHOD (unchanged from targets_v10; only the plumbing changed)
==============================================================
  - TARGETS: full-song unit, CI-band [p20 CI-lower, p80 CI-upper],
    B=10000 nonparametric percentile bootstrap (seeded), MIN_N=20.
  - SECTION_TARGETS: the same songs exploded into their labelled sections
    via the `.sections.json` sidecars, each re-analyzed as a standalone MIDI
    slice. This is the unit that matches the Billboard holdout (single
    sections) and the one that was actually out-of-sample validated.
  - `prec` = mean(edge-CI width) / band width, carried per metric into
    TARGET_META. The honesty knob: <0.50 usable, 0.50-1.00 weak, >=1.00 the
    band is decorative. Read it before trusting any band.
"""

import argparse
import difflib
import glob
import os
import sys
import tempfile

import pretty_midi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _bootstrap_targets_module():
    """Let this generator run against a targets.py that predates its own output.

    THE CYCLE. derive_targets imports hitmetrics (for analyze(), to measure the
    corpus); hitmetrics imports targets; and targets is what derive_targets
    WRITES. So the moment a new export is added to render(), the generator can
    no longer start: hitmetrics fails on `from targets import <new name>` before
    any measuring happens, and the only file that could fix it is the one that
    cannot be generated. Phase 2 hit this adding METRIC_ROLE/WEIGHTS.

    The tempting fix is a tolerant import in hitmetrics (getattr with a
    fallback). That would be the project's own worst pattern: a stale targets.py
    would then load silently and score against defaults, which is precisely the
    footgun Phase 1.1 retired when the bare CLI scored against a stale built-in
    preset. hitmetrics must keep failing loudly.

    So the escape hatch lives here, in the generator, where it is inert for
    scoring. Names absent from targets.py are seeded EMPTY -- not with plausible
    values -- so anything that actually depended on them during derivation would
    produce visibly empty output rather than quietly wrong numbers. Nothing on
    the measurement path does: analyze() needs metric definitions, and only its
    composite (which derivation ignores) reads WEIGHTS/METRIC_ROLE.

    After one successful run targets.py has the keys and this is a no-op. It
    stays because the next new export would hit the identical wall.
    """
    import targets
    for name, default in (("METRIC_ROLE", {}), ("CONSTRAINTS", {}),
                          ("REPORTED", {}), ("ASPIRATIONAL", {}),
                          ("CORPUS_MOMENTS", {}), ("WEIGHTS", {})):
        if not hasattr(targets, name):
            print(f"  [bootstrap] targets.py has no {name} yet; seeding empty "
                  f"for this derivation run only")
            setattr(targets, name, default)


_bootstrap_targets_module()

from hitmetrics import analyze, load_section_labels  # noqa: E402
from corpus_stats import summarize  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_DIR = os.path.join(REPO, "data", "validated_midis")
OUT_PATH = os.path.join(REPO, "scripts", "targets.py")
MIN_N = 20

# ---------------------------------------------------------------------------
# Bands that are NOT corpus-derived, with their provenance. Everything here is
# a judgement call and says so; the corpus cannot speak to any of it.
# ---------------------------------------------------------------------------
LITERATURE_BANDS = {
    # --- csv/metadata -------------------------------------------------------
    # Theorytab excerpts are section transcriptions, so they cannot ground
    # full-TRACK tempo or length: the corpus MIDIs' own duration_s covers only
    # 10% of this band by construction. Confirmed instead by three independent
    # public-metadata sources. Held as literature rather than being overridden
    # by a corpus artefact.
    "tempo_bpm": ((99, 122), "csv", "3 independent public-metadata sources"),
    "duration_s": ((150, 220), "csv", "3 independent public-metadata sources"),

    # --- degenerate in-corpus ----------------------------------------------
    # Every one of the 30 corpus songs scores exactly 1.0 here: hookpad_to_midi
    # writes clean fully-sustained durations, so the corpus contains zero
    # examples of the click/truncation failure mode this metric exists to
    # catch. A zero-variance sample cannot yield a CI band, so this stays a
    # reasoned placeholder rather than a fake band cut from all-1.0 data.
    "pct_articulate_notes": ((0.85, 1.0), "literature",
                             "reasoned placeholder; corpus is degenerate (all 1.0)"),
}

# ---------------------------------------------------------------------------
# ASPIRATIONAL tier (B-11, 2026-08-07). Metrics with a defensible band that
# the CURRENT generator structurally cannot produce, so scoring them on
# generated output would be dishonest arithmetic. These 12 (4 drum + 8
# velocity) all measure dimensions absent from the pipeline: Hooktheory
# transcribes melody and chords only -- no drums, no velocity field -- and
# hookpad_to_midi writes a CONSTANT per-track velocity and no drum track. So
# on every file this project has ever produced, dynamics_metrics()/drum_metrics()
# OMIT these keys entirely; they are inert against generated and corpus MIDI
# alike and only activate on external material carrying real drums/velocity.
#
# Before B-11 these sat in LITERATURE_BANDS and were therefore role="scored"
# with WEIGHTS entries -- ~34% of the composite's declared weight riding on
# dimensions no generated song can populate. The scorer renormalises over
# present metrics, so this never changed a composite VALUE (they are always
# absent), but the DECLARED weighting lied about what is measured. Demoting
# them to role="aspirational" makes the declaration match reality. The bands
# are kept (not deleted) because they are the target a future expressive layer
# (Phase 8, PLAN.md) would aim at -- they are aspirations, not guesses to bin.
# This mirrors the earlier demotions of chromatic_chord_share/duration_s to
# "reported" (DECISIONS.md 13.x), but "reported" means "no defensible band";
# these HAVE a band, they just describe unproducible output -- hence a distinct
# role. Same structure as LITERATURE_BANDS: (band, tier, note).
#
# NOTE two known drum design defects, unfixed as of Phase 1: snare_backbeat_score
# counts every snare onset unweighted so it PENALISES idiomatic ghost notes, and
# hihat_regularity awards a dead metronome a perfect 1.00 and cannot detect
# humanisation. See ROADMAP Phase 2.3.
# ---------------------------------------------------------------------------
ASPIRATIONAL_BANDS = {
    # --- drums: literature/convention --------------------------------------
    "kicks_per_bar": ((2, 4), "literature/convention",
                      "backbeat-simple (2/bar) through four-on-floor (4/bar)"),
    "snare_backbeat_score": ((0.90, 1.0), "literature/convention",
                             "near-universal backbeat placement on beats 2 and 4"),
    "hihat_regularity": ((0.85, 1.0), "literature/convention",
                         "consistent straight subdivision"),
    "drum_syncopation_index": ((0.0, 0.15), "literature/convention",
                               "rhythm section is much less syncopated than melody"),

    # --- dynamics/velocity: literature/convention --------------------------
    # 1. Metrical accent hierarchy. The KTH performance rule system (Friberg,
    # Bresin & Sundberg, "Overview of the KTH rule system for musical
    # performance", 2006) quantifies a metrical-accent rule adding roughly
    # +/-3-6% to note intensity for strong vs weak metrical positions,
    # consistent with Clarke (1988). Off a mid-velocity vocal baseline (~85-95)
    # a 3-6% loudness delta maps to roughly a 3-8 velocity-unit bump. The
    # percentages are literature; the velocity conversion is convention.
    "downbeat_vs_weakbeat_velocity_delta": ((3, 8), "literature",
                                            "KTH rules (Friberg et al. 2006), converted to velocity units"),
    "metrical_accent_consistency": ((0.6, 1.0), "literature/convention",
                                    "fraction of downbeats following the accent direction"),

    # 2. Phrase-level dynamic arc. The "phrase arch" rule in the KTH system and
    # Todd's melodic phrase model (Music Perception, 1985; 1992 follow-up on
    # dynamics) model phrase loudness as a parabola peaking mid-to-late phrase.
    # Neither gives a universal velocity number -- it scales with piece and
    # performer -- so the range is a convention estimate: wide enough to read as
    # a clear arc, not so wide it reads as a dynamic-level change (mf->f).
    "phrase_velocity_arc_range": ((8, 20), "literature/convention",
                                  "Todd phrase-arch model + KTH phrase rule; no single cited number"),
    "phrase_arc_prevalence": ((0.5, 0.9), "literature/convention",
                              "inference from phrase-arch literature; no cited prevalence figure"),

    # 3. Overall dynamic range. Mixing-engineering convention (e.g. Izhaki,
    # "Mixing Audio") of keeping velocity in a musically usable ~40-90 working
    # range, avoiding both dead-flat quantisation and the unnatural 1-127
    # extremes, plus standard DAW/sample-library vocal presets. No published
    # empirical distribution of vocal-melody velocity was found.
    "melody_velocity_range_full_track": ((35, 100), "literature/convention",
                                         "production/mixing convention, e.g. Izhaki"),
    "melody_velocity_std_dev": ((8, 18), "literature/convention",
                                "typical spread for expressive, non-quantised velocity"),

    # 4. Chorus-vs-verse intensity. A widely documented arrangement convention.
    # Serra et al. ("Measuring the Evolution of Contemporary Western Popular
    # Music", Scientific Reports 2012) find overall loudness trending up across
    # decades but do not isolate a within-song verse->chorus delta; no study
    # found that does. Scaled off the accepted convention instead.
    "chorus_vs_verse_velocity_delta": ((5, 15), "literature/convention",
                                       "chorus-is-louder convention; no isolated cited delta"),

    # 5. Final-chorus lift. Well documented QUALITATIVELY in songwriting and
    # production pedagogy (Webb, "Tunesmith"; standard top-line guides on the
    # "lift"/"outro chorus") as more layers, higher register, added harmony --
    # but never, as far as this research found, quantified as a velocity or dB
    # increment. THE WEAKEST-GROUNDED TARGET IN THE PROJECT: a plausible but
    # wholly uncited estimate. Treat as a rough placeholder.
    "final_chorus_velocity_lift": ((5, 12), "convention",
                                   "NO cited number for the magnitude -- weakest-grounded target here"),
}

# Metrics that are meaningless at the section unit (whole-track metadata, plus
# the literature blocks above, which no unit of analysis can improve).
NON_SECTION_KEYS = {
    "tempo_bpm", "duration_s",
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity",
    "drum_syncopation_index", "hihat_timing_std_ms",
}


# ---------------------------------------------------------------------------
# METRIC ROLES -- what each metric is FOR. Phase 2.
#
# Every metric used to be scored the same way: band membership, weighted into
# one composite. That single category is what manufactured "free points". A
# metric that every valid input satisfies (pct_articulate_notes reads exactly
# 1.0 on all 30 corpus songs) contributes its full weight unconditionally --
# it looks like evidence and is arithmetic. And a metric whose CI spans its
# whole range (chromatic_chord_share, prec=1.47) is scored as confidently as
# one with prec=0.19.
#
# Three roles, one job each:
#
#   "scored"     -- has a defensible band AND discriminates. Enters the
#                   composite; carries a weight.
#   "constraint" -- a validity check. The correct value is known a priori, not
#                   calibrated: melody notes must be audible, a monophonic line
#                   must not overlap itself. Checked and reported pass/fail,
#                   NEVER in the composite. A constraint cannot be a free point
#                   because it carries no weight to give away, and it must not
#                   be traded off against style -- an unsingable melody is not
#                   redeemed by good syncopation.
#   "reported"   -- computed and printed, deliberately not scored, because the
#                   evidence cannot support a band. Kept visible rather than
#                   deleted: they are informative to a human reading a report
#                   and they are the honest record of what this corpus cannot
#                   yet resolve.
#
# The invariant, asserted in tests/test_targets_generated.py: role == "scored"
# iff the metric is in WEIGHTS. Declaration and enforcement cannot drift.
# ---------------------------------------------------------------------------
CONSTRAINT_BANDS = {
    # Audibility. Below ~50ms a pitched note reads as a click, not a tone. Was
    # a scored band of (0.85, 1.0) and read a constant 1.0 across the entire
    # corpus -- 100% in-sample coverage, the only metric to hit that, i.e. a
    # pure free point. It still catches a real failure (the 67/392 sub-50ms
    # click notes a prior riff-import produced), so it is kept as what it
    # actually is: a check that the output is playable, not a style target.
    "pct_articulate_notes": ((1.0, 1.0), "every melody note must be audible"),

    # Monophony. A vocal-topline proxy cannot sound two pitches at once.
    # Measured: all 30 corpus songs are exactly 0.0; every generated track in
    # data/ is 0.46-0.52, so roughly half of every melody this project has ever
    # produced violates it, by 23-162ms. Zero corpus variance means no band can
    # be cut and none should be -- the correct value is 0, a priori.
    "mono_overlap_share": ((0.0, 0.0), "a monophonic line must not overlap itself"),
}

# Not scored: the evidence does not support a band. Each says why.
REPORTED_ONLY = {
    # Replaced by hook_onset_fraction, which is the same musical claim with the
    # length term divided out. The corpus band here came out (0.48, 93.04) -- a
    # 93-second acceptance window on the metric whose thesis is "fast payoff".
    "time_to_first_hook_s": "unit failure: absolute seconds over section "
                            "excerpts of differing length; use hook_onset_fraction",

    # 10% in-sample coverage against its own corpus (band 150-220s, corpus
    # p50 = 104s) because the corpus MIDIs are section excerpts, not tracks.
    # The csv band is right for a full track and cannot be validated here, so
    # it is documented rather than scored.
    "duration_s": "corpus is section excerpts; the 150-220s csv band is a "
                  "full-track claim this corpus cannot test (10% coverage)",

    # prec=1.47: the bootstrap CI on the band edges is half again as wide as
    # the band. At n=30 the CI effectively spans [0,1]. 93% in-sample coverage
    # on a band of (0, 0.3) whose corpus p50 and p20 are both 0.00 -- the
    # distribution is a spike at zero with a thin tail, which a percentile band
    # cannot describe. Unfalsifiable by construction.
    "chromatic_chord_share": "prec=1.47 -- CI wider than the band; corpus is a "
                             "spike at 0.0 that no percentile band can describe",

    # The humanization counterpart to hihat_regularity. Theorytab has no drums,
    # so there is no corpus, and no literature figure for pop hi-hat microtiming
    # was found. Reported so the question is answerable; not scored, because a
    # band would be invented.
    "hihat_timing_std_ms": "no corpus (Theorytab has no drums) and no cited "
                           "figure for pop hat microtiming",
}

# Display/emit order. Keeps the generated file readable and stable across runs.
METRIC_ORDER = [
    # melody -- pitch/onset
    "pct_stepwise_or_repeat", "pct_repeated_notes", "pitch_range_semitones",
    "mean_abs_interval", "leap_anomaly_count", "arch_score",
    # melody -- duration (Phase 2.2). Note duration was invisible to the whole
    # suite before these: every metric above is a function of pitch and onset
    # only. mean_legato_ratio/pct_staccato/dur_cv are corpus-calibrated;
    # pct_articulate_notes and mono_overlap_share are constraints.
    "pct_articulate_notes", "mono_overlap_share",
    "mean_legato_ratio", "pct_staccato", "dur_cv",
    # rhythm
    "syncopation_index", "tempo_bpm", "onset_density",
    # harmony
    "mean_chord_surprise", "n_unique_chords", "chromatic_chord_share",
    # structure
    "hook_onset_fraction", "time_to_first_hook_s", "hook_occurrences", "duration_s",
    # drums
    "kicks_per_bar", "snare_backbeat_score", "hihat_regularity",
    "drum_syncopation_index", "hihat_timing_std_ms",
    # dynamics
    "downbeat_vs_weakbeat_velocity_delta", "metrical_accent_consistency",
    "phrase_velocity_arc_range", "phrase_arc_prevalence",
    "melody_velocity_range_full_track", "melody_velocity_std_dev",
    "chorus_vs_verse_velocity_delta", "final_chorus_velocity_lift",
]


# ---------------------------------------------------------------------------
# Section slicing. Carried over from targets_v10.py WITH its Phase 0.2 fix --
# see tests/test_section_slicing.py for why both halves matter.
# ---------------------------------------------------------------------------
def slice_origin(pm, start_s):
    """Snap a section's start back to the latest downbeat at or before it.

    PHASE half of the tempo fix. Re-zeroing to an arbitrary second puts the
    16th-note grid at the wrong phase; the syncopation investigation showed
    rate and phase INTERACT, so fixing only one looks like it barely helped."""
    downbeats = pm.get_downbeats()
    prior = [d for d in downbeats if d <= start_s + 1e-6]
    return float(prior[-1]) if len(prior) else float(start_s)


def sliced_tick_scales(pm, origin_s, end_s, resolution):
    """Copy pm's tempo map over [origin_s, end_s), rebased so origin_s is tick
    0, as pretty_midi `_tick_scales` pairs.

    RATE half of the fix. 10 of the 30 corpus songs carry real multi-tempo
    maps, several of them musical half-time/double-time moves (beautiful-things
    140->70, vampire 68->137), so a first-tempo shortcut would reproduce
    exactly the converter bug this exists to avoid."""
    times, tempi = pm.get_tempo_changes()
    current = float(tempi[0]) if len(tempi) else 120.0
    knots = []
    for t, bpm in zip(times, tempi):
        if float(t) <= origin_s + 1e-9:
            current = float(bpm)
        elif float(t) < end_s:
            knots.append((float(t) - origin_s, float(bpm)))
    knots.insert(0, (0.0, current))

    scales = []
    tick = 0.0
    prev_t, prev_bpm = knots[0]
    scales.append((0, 60.0 / (prev_bpm * resolution)))
    for t, bpm in knots[1:]:
        sec_per_tick = 60.0 / (prev_bpm * resolution)
        tick += (t - prev_t) / sec_per_tick
        itick = int(round(tick))
        pair = (itick, 60.0 / (bpm * resolution))
        if scales and scales[-1][0] == itick:
            scales[-1] = pair
        else:
            scales.append(pair)
        prev_t, prev_bpm = t, bpm
    return scales


def slice_midi_to_tempfile(pm, start_s, end_s):
    """Materialise [start_s, end_s) as a standalone MIDI so the full analyze()
    pipeline can run on just that section, matching the holdout's unit."""
    origin_s = slice_origin(pm, start_s)
    sliced = pretty_midi.PrettyMIDI(resolution=pm.resolution)
    sliced._tick_scales = sliced_tick_scales(pm, origin_s, end_s, pm.resolution)

    for inst in pm.instruments:
        new_inst = pretty_midi.Instrument(program=inst.program, is_drum=inst.is_drum,
                                          name=inst.name)
        for n in inst.notes:
            if start_s <= n.start < end_s:
                new_inst.notes.append(pretty_midi.Note(
                    velocity=n.velocity, pitch=n.pitch,
                    start=n.start - origin_s,
                    end=max(n.end - origin_s, n.start - origin_s + 0.05)))
        if new_inst.notes:
            sliced.instruments.append(new_inst)
    if not sliced.instruments:
        return None

    span = max((n.end for i in sliced.instruments for n in i.notes), default=0.0)
    last_tick, last_spt = sliced._tick_scales[-1]
    sliced._update_tick_to_time(int(last_tick + span / last_spt) + 1)

    fd, path = tempfile.mkstemp(suffix=".mid")
    os.close(fd)
    sliced.write(path)
    return path


# ---------------------------------------------------------------------------
def run_full_song(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in METRIC_ORDER}
    for f in files:
        try:
            res = analyze(f)
        except Exception as e:
            print(f"  [skip full-song] {os.path.basename(f)}: {e}")
            continue
        for k in METRIC_ORDER:
            if k in res["metrics"]:
                vals[k].append(res["metrics"][k])
    return vals, len(files)


def run_sections(midi_dir=CORPUS_DIR):
    files = sorted(glob.glob(os.path.join(midi_dir, "*.mid")))
    vals = {k: [] for k in METRIC_ORDER if k not in NON_SECTION_KEYS}
    n_sections = 0
    for f in files:
        labels = load_section_labels(f)
        if not labels:
            continue
        try:
            pm = pretty_midi.PrettyMIDI(f)
        except Exception as e:
            print(f"  [skip sections] {os.path.basename(f)}: {e}")
            continue
        for start_s, end_s, _type in labels:
            tmp = slice_midi_to_tempfile(pm, start_s, end_s)
            if tmp is None:
                continue
            try:
                res = analyze(tmp)
                n_sections += 1
                for k in vals:
                    if k in res["metrics"]:
                        vals[k].append(res["metrics"][k])
            except Exception:
                pass  # too sparse/short for a full metric pass
            finally:
                os.remove(tmp)
    return vals, n_sections


def _fmt(band):
    lo, hi = band
    def one(v):
        if isinstance(v, float) and v.is_integer() and abs(v) < 1e6:
            return str(int(v)) if float(v) == int(v) else repr(v)
        return repr(v)
    return f"({one(lo)}, {one(hi)})"


# ---------------------------------------------------------------------------
# WEIGHTS -- Phase 2.4. Derived, not hand-assigned.
#
# What was here before: 28 hand-tuned floats, each carrying a comment about
# which rescale-don't-just-append episode produced it. The sum was maintained
# at 1.0 by multiplying every existing weight by (1 - new) each time a metric
# was added, so the numbers had drifted into things like 0.0525096. Nobody
# could say why pct_stepwise_or_repeat deserved 1.6x pct_repeated_notes. With
# n=30 and 28 weights the ratio is about 1:1 -- hand floats plus a search is
# the standard recipe for invisible overfitting.
#
# The rule: weight in proportion to how much the evidence can resolve the band.
#
#   raw[k] = 1 / prec[k]     for corpus-derived metrics
#   raw[k] = 1.0             for literature/convention metrics
#   WEIGHTS[k] = raw[k] / sum(raw)
#
# `prec` is mean(edge-CI width) / band width -- already the project's honesty
# rubric, and already carried per metric in TARGET_META. Inverting it means a
# metric whose band this corpus resolves tightly (mean_chord_surprise,
# prec=0.49) counts about twice a metric whose CI is as wide as its own band
# (n_unique_chords, prec=1.00). That is the same judgement a reader already
# makes by hand when told to "read prec before trusting any band"; this makes
# the composite make it too.
#
# ON THE ROADMAP'S SUGGESTION. Phase 2.4 proposed inverse-VARIANCE weighting
# from corpus dispersion. That is the right tool for pooling several estimates
# OF THE SAME QUANTITY, where the variances share a unit and comparing them is
# meaningful. These 28 metrics measure different quantities in different units
# -- semitones, seconds, dimensionless fractions, integer counts -- so their
# raw sigmas are not comparable and 1/sigma^2 would mostly rank metrics by how
# small their unit happens to be, handing pct_repeated_notes (sigma~0.1) roughly
# 10000x the weight of pitch_range_semitones (sigma~5) for no musical reason.
# `prec` is the unit-free version of the same idea: a ratio of two widths in
# the metric's own units, so it cancels. CORPUS_MOMENTS still carries the raw
# mu/sigma, because the search objective genuinely needs them (z-scores are
# per-metric, so units cancel there too).
#
# Constraints and reported-only metrics get NO weight, by construction -- that
# is what those roles mean, and the absent key is the enforcement.
# ---------------------------------------------------------------------------
LITERATURE_RAW_WEIGHT = 1.0  # a convention-grounded metric is worth the same as
# a corpus metric sitting exactly at the decorative threshold (prec = 1.00).
# Deliberately not higher: convention is weaker evidence than measurement, and
# this is the least generous defensible reading of it.

PREC_FLOOR = 0.25  # cap on 1/prec, so a single very tight band cannot come to
# dominate the composite if the corpus later grows enough to shrink one CI far
# faster than the rest. At n=30 nothing is near this (best prec is 0.19).


def derive_weights(scored, meta):
    """scored: metric names in composite order. meta: {metric: {tier, prec}}."""
    raw = {}
    for k in scored:
        m = meta[k]
        if m["tier"] == "corpus-hooktheory" and m.get("prec"):
            raw[k] = 1.0 / max(float(m["prec"]), PREC_FLOOR)
        else:
            raw[k] = LITERATURE_RAW_WEIGHT
    total = sum(raw.values())
    return {k: round(raw[k] / total, 6) for k in scored}


def render(full_ci, full_rows, sec_ci, sec_rows, n_songs, n_sections):
    """Emit targets.py. Trailing provenance comments are formatted so
    build_app.py's existing regex parses them unchanged."""
    L = []
    A = L.append
    A('"""targets.py -- GENERATED. Do not edit by hand.')
    A("")
    A("Regenerate with:  python scripts/derive_targets.py")
    A("Check in CI with: python scripts/derive_targets.py --check")
    A("")
    A("The project's single source of truth for target bands. Pure data: this")
    A("module imports nothing, so hitmetrics.py can import it without a cycle.")
    A("All rationale, citations and judgement calls live in derive_targets.py.")
    A("")
    A(f"Corpus: {n_songs} QC-validated Hooktheory Theorytab songs")
    A(f"        ({n_sections} labelled sections for the section-unit bands).")
    A("")
    A("TARGET_META[metric]['prec'] = mean(edge-CI width) / band width.")
    A("  < 0.50   usable")
    A("  0.50-1.0 weak")
    A("  >= 1.00  decorative -- this n cannot resolve a band that narrow.")
    A("Read it before trusting any band.")
    A("")
    A("METRIC_ROLE[metric] says what the metric is FOR, and it is the first")
    A("thing to read:")
    A("  'scored'       in the composite, carries a WEIGHTS entry")
    A("  'constraint'   validity check, pass/fail, NEVER in the composite")
    A("  'reported'     computed and printed, no defensible band")
    A("  'aspirational' has a band, but the generator cannot produce the")
    A("                 dimension (drums/velocity); documented, never scored")
    A("TARGETS holds scored + constraint bands; REPORTED explains the third;")
    A("ASPIRATIONAL holds the fourth's bands (see B-11).")
    A('"""')
    A("")
    A("# What each metric is for. See derive_targets.py's METRIC ROLES block.")
    A("METRIC_ROLE = {")
    for k in METRIC_ORDER:
        if k in REPORTED_ONLY:
            role = "reported"
        elif k in CONSTRAINT_BANDS:
            role = "constraint"
        elif k in ASPIRATIONAL_BANDS:
            role = "aspirational"
        elif k in LITERATURE_BANDS or k in full_ci:
            role = "scored"
        else:
            continue
        A(f'    "{k}": "{role}",')
    A("}")
    A("")
    A("# Validity checks. The correct value is known a priori, not calibrated.")
    A("# Reported pass/fail and excluded from the composite by construction: a")
    A("# constraint carries no weight, so it cannot become a free point, and it")
    A("# must not be traded off against style.")
    A("CONSTRAINTS = {")
    for k in METRIC_ORDER:
        if k in CONSTRAINT_BANDS:
            band, why = CONSTRAINT_BANDS[k]
            A(f'    "{k}": {_fmt(band)},  # {why}')
    A("}")
    A("")
    A("# Computed and printed, deliberately not scored -- the value is the")
    A("# reason. This is the honest record of what this corpus cannot resolve.")
    A("REPORTED = {")
    for k in METRIC_ORDER:
        if k in REPORTED_ONLY:
            A(f'    "{k}": "{REPORTED_ONLY[k]}",')
    A("}")
    A("")
    A("# Aspirational (B-11). Metrics with a defensible literature/convention band")
    A("# that the current generator structurally CANNOT produce -- drums and")
    A("# velocity, dimensions absent from the Hooktheory pipeline. Kept out of")
    A("# TARGETS/WEIGHTS so the composite's declared weighting reflects only what")
    A("# is measurable on generated output; kept HERE, with their bands, because")
    A("# they are the target a future expressive layer (Phase 8) would aim at.")
    A("# dynamics_metrics()/drum_metrics() omit these keys for the constant-velocity,")
    A("# drumless MIDI this project emits, so they never enter a score regardless.")
    A("ASPIRATIONAL = {")
    for k in METRIC_ORDER:
        if k in ASPIRATIONAL_BANDS:
            band, tier, note = ASPIRATIONAL_BANDS[k]
            A(f'    "{k}": {_fmt(band)},  # {tier} ({note})')
    A("}")
    A("")
    A("# Full-song unit. Use for scoring a complete multi-section generation.")
    A("# Holds scored bands AND constraint bands; METRIC_ROLE distinguishes them")
    A("# and WEIGHTS enforces it (a constraint has no weight, so it cannot enter")
    A("# the composite even if something iterates this dict naively).")
    A("TARGETS = {")
    for k in METRIC_ORDER:
        if k in REPORTED_ONLY:
            continue
        if k in CONSTRAINT_BANDS:
            band, why = CONSTRAINT_BANDS[k]
            A(f'    "{k}": {_fmt(band)},  # constraint ({why})')
        elif k in LITERATURE_BANDS:
            band, tier, note = LITERATURE_BANDS[k]
            A(f'    "{k}": {_fmt(band)},  # {tier} ({note})')
        elif k in full_ci:
            r = full_rows.get(k, {})
            A(f'    "{k}": {_fmt(full_ci[k])},  # corpus-hooktheory '
              f"(n={r.get('n')}, prec={r.get('precision')})")
    A("}")
    A("")
    A("# Section unit. Matches the Billboard holdout's unit (single sections)")
    A("# and is the band set that was actually out-of-sample validated.")
    A("SECTION_TARGETS = {")
    for k in METRIC_ORDER:
        if (k in NON_SECTION_KEYS or k in LITERATURE_BANDS
                or k in CONSTRAINT_BANDS or k in REPORTED_ONLY
                or k in ASPIRATIONAL_BANDS):
            continue
        if k in sec_ci:
            r = sec_rows.get(k, {})
            A(f'    "{k}": {_fmt(sec_ci[k])},  # corpus-hooktheory '
              f"(n={r.get('n')}, prec={r.get('precision')})")
    A("}")
    A("")
    A("# Evidence tier and precision per metric, at the full-song unit.")
    A("TARGET_META = {")
    meta = {}
    for k in METRIC_ORDER:
        if k in REPORTED_ONLY:
            continue
        if k in CONSTRAINT_BANDS:
            _band, why = CONSTRAINT_BANDS[k]
            meta[k] = {"tier": "constraint", "n": None, "prec": None, "note": why}
            A(f'    "{k}": {{"tier": "constraint", "n": None, "prec": None, "note": "{why}"}},')
        elif k in LITERATURE_BANDS:
            _band, tier, note = LITERATURE_BANDS[k]
            meta[k] = {"tier": tier, "n": None, "prec": None, "note": note}
            A(f'    "{k}": {{"tier": "{tier}", "n": None, "prec": None, "note": "{note}"}},')
        elif k in full_ci:
            r = full_rows.get(k, {})
            meta[k] = {"tier": "corpus-hooktheory", "n": r.get("n"),
                       "prec": r.get("precision"), "note": ""}
            A(f'    "{k}": {{"tier": "corpus-hooktheory", "n": {r.get("n")}, '
              f'"prec": {r.get("precision")}, "note": ""}},')
    A("}")
    A("")
    A("# Corpus mean/sd per corpus-derived metric, at the full-song unit. NOT used")
    A("# for any band -- every band here is a percentile band, deliberately, since")
    A("# these distributions are not assumed normal. Carried because the search")
    A("# objective needs a centroid to descend toward (scripts/search_objective.py);")
    A("# z-scores are per-metric so the differing units cancel there.")
    A("CORPUS_MOMENTS = {")
    for k in METRIC_ORDER:
        if k in REPORTED_ONLY or k in CONSTRAINT_BANDS or k in LITERATURE_BANDS:
            continue
        r = full_rows.get(k)
        if r and k in full_ci:
            A(f'    "{k}": {{"mu": {r["mean"]}, "sigma": {r["std"]}, "n": {r["n"]}}},')
    A("}")
    A("")
    A("# Contribution of each SCORED metric to the composite. DERIVED, not")
    A("# hand-assigned: weight goes as 1/prec for corpus metrics and a flat")
    A("# literature discount otherwise, renormalised to sum to 1.0. See the")
    A("# WEIGHTS block in derive_targets.py for the rule and why it is not")
    A("# inverse-variance. Constraints and reported metrics are absent by")
    A("# construction -- role == 'scored' iff the key is here.")
    A("WEIGHTS = {")
    scored = [k for k in METRIC_ORDER
              if k not in REPORTED_ONLY and k not in CONSTRAINT_BANDS
              and (k in LITERATURE_BANDS or k in full_ci)]
    weights = derive_weights(scored, meta)
    for k in scored:
        m = meta[k]
        src = f"prec={m['prec']}" if m["tier"] == "corpus-hooktheory" else m["tier"]
        A(f'    "{k}": {weights[k]},  # {src}')
    A("}")
    A("")
    A("# Band width per corpus-derived metric. Was targets_v8_dispersion.py,")
    A("# which existed only to compute exactly this.")
    A("DISPERSION = {k: round(TARGETS[k][1] - TARGETS[k][0], 4)")
    A('               for k, m in TARGET_META.items() if m["tier"] == "corpus-hooktheory"}')
    A("")
    A("METRIC_ORDER = [")
    for k in METRIC_ORDER:
        A(f'    "{k}",')
    A("]")
    A("")
    return "\n".join(L)


def build(midi_dir=CORPUS_DIR, min_n=MIN_N):
    print(f"Deriving full-song bands from {midi_dir} ...")
    full_vals, n_songs = run_full_song(midi_dir)
    full_rows, _full_point, full_ci = summarize(full_vals, min_n=min_n)

    print("Deriving section bands ...")
    sec_vals, n_sections = run_sections(midi_dir)
    sec_rows, _sec_point, sec_ci = summarize(sec_vals, min_n=min_n)
    print(f"  {n_sections} labelled sections from {n_songs} songs")

    return render(full_ci, full_rows, sec_ci, sec_rows, n_songs, n_sections)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if regenerating would change targets.py")
    ap.add_argument("--corpus", default=CORPUS_DIR)
    ap.add_argument("--out", default=OUT_PATH)
    args = ap.parse_args()

    text = build(args.corpus)

    if args.check:
        if not os.path.exists(args.out):
            print(f"FAIL: {args.out} does not exist")
            return 1
        with open(args.out) as fh:
            current = fh.read()
        if current != text:
            print(f"FAIL: {os.path.basename(args.out)} is stale.\n")
            sys.stdout.writelines(difflib.unified_diff(
                current.splitlines(keepends=True), text.splitlines(keepends=True),
                fromfile="targets.py (committed)", tofile="targets.py (regenerated)"))
            print("\nRun: python scripts/derive_targets.py")
            return 1
        print(f"OK: {os.path.basename(args.out)} matches the corpus.")
        return 0

    with open(args.out, "w") as fh:
        fh.write(text)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
