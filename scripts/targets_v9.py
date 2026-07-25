# targets_v9.py — the first targets file whose bands carry UNCERTAINTY and
# were checked OUT-OF-SAMPLE before being published.
#
# It supersedes targets_v8.py. It does not re-derive any metric DEFINITION
# (that was v7's job) and adds no new metric (that was v8's job). What it
# changes is the one thing every prior targets file got wrong: it stops
# publishing a percentile band as if it were a known constant, and it stops
# publishing bands that were never checked against anything but the 22 songs
# they were fit to.
#
# =============================================================================
# WHAT WAS WRONG WITH v3..v8 (the short version; full argument in
# reports/holdout_validation.md)
# =============================================================================
# 1. CIRCULARITY. The project's headline "composite = 1.000" was one hardcoded,
#    hand-edited melody (compose_v8.py's note table) scored against bands the
#    same author hand-tuned toward it, with at least one metric DEFINITION
#    moved to match the hand-tuning (targets_v7.py:40, leap_anomaly_count).
#    A melody and a scorer converging under mutual adjustment by one author is
#    not evidence about hit songs.
# 2. NO ERROR BARS. Every v3..v8 band is a pair of point estimates from n=22,
#    published with no interval. A 20th percentile of 22 numbers is not precise
#    enough to publish bare: its bootstrap 95% CI is often ~0.7x as wide as the
#    band itself (see `prec` below).
# 3. NEVER VALIDATED. A 141-song Billboard Year-End Hot 100 holdout (2016-2020,
#    SheetSage transcriptions) sat scored in the repo, never checked. When
#    checked (scripts/validate_holdout.py), v8's bands covered a mean of ~46%
#    of the holdout, not the ~60% a [p20,p80] band implies, and several metrics
#    covered <15% or >95%.
# 4. HOMOGENEITY-FILTERED CORPUS. The n=22 was selected by qc_theorytab.py's
#    1.5 notes/s density floor, which rejects ballads / half-time R&B as a
#    class (Beautiful Things, Die With a Smile, What Was I Made For?, Kill Bill
#    all failed exactly there). Bands fit to a deliberately narrowed slice come
#    out narrow; that is part of why the widths below had to roughly double.
#
# =============================================================================
# WHAT v9 DOES
# =============================================================================
# A. Every corpus band is the CI-BAND: (lower bound of p20's 95% CI, upper
#    bound of p80's 95% CI), from corpus_stats.py's nonparametric percentile
#    bootstrap (B=10000, seed=20260724). This is the widest band the n=22 data
#    cannot rule out. It deliberately OVER-covers in-sample (~82% not ~60%) —
#    that is the correct, conservative behaviour for a scoring GATE: do not
#    fail a track over a difference this little data can resolve.
# B. Each band is labelled with `prec` = mean(edge-CI width) / band width.
#    prec < 0.50 usable, 0.50-1.00 weak, >= 1.00 the band is decorative. This
#    is the honesty knob: it says out loud which numbers are real measurements
#    and which are placeholders waiting for a bigger corpus.
# C. UNIT OF ANALYSIS is made explicit and split in two, because it is the
#    single biggest driver of the cross-corpus gap:
#      - TARGETS (below): FULL-SONG unit, n=22 multi-section concatenations
#        (median ~229 melody notes). Use this to score full-song generations
#        — the project's own compose_v* output is a full multi-section song,
#        so this is the apples-to-apples frame for it.
#      - SECTION_TARGETS: SECTION unit, the same 22 songs exploded into their
#        84 labelled sections (median ~60 notes) via the .sections.json
#        sidecars. This matches the holdout's unit (single sections, median
#        ~60 notes) and is the band set that was actually OUT-OF-SAMPLE
#        VALIDATED. Cross-corpus coverage jumped from v8's 46% mean to ~78%
#        with these (see holdout_validation.md). Use this to compare against,
#        or generate to the length of, real single sections.
# D. LENGTH-CONFOUNDED metrics (pitch_range_semitones, duration_s,
#    leap_anomaly_count, hook_occurrences, time_to_first_hook_s) scale with how
#    much melody is measured, so their FULL-SONG and SECTION bands are
#    genuinely different targets, not the same target measured twice. They are
#    tagged [LENGTH-UNIT] on both. Never compare them across corpora of
#    different unit without matching the unit first.
#
# REGENERATE WHEN THE CORPUS GROWS. These bands are n=22 (full) / n=84
# (section). corpus_stats.py prints the n needed to reach a given precision; at
# n=22 median precision is 0.69, implying n~=42 for "usable" (0.50) and n~=96
# for "good" (0.33) on the full-song unit.
#
# STATUS OF THAT REGENERATION (measured 2026-07-24, see holdout_validation.md
# section 6): a 1,144-song Billboard corpus 1958-2022 has since landed at
# data/sheetsage/corpus/ with a pre-declared 918 fit / 226 holdout split. The
# SECTION_TARGETS below were re-checked against it and HELD UP: mean coverage
# 81% on the 226-song holdout, i.e. bands fit to 22 songs from 2023-2025
# generalise across six decades. Re-deriving from the 918-song fit split moves
# most bands by less than their own CI width (the exceptions tighten:
# leap_anomaly_count 5->3, n_unique_chords 5->4) and drops median precision
# 0.31 -> 0.11. So v9 is CORROBORATED, not superseded -- but a v10 built on
# n=918 would be strictly better-powered. Build it with --band POINT, not ci:
#   python scripts/corpus_stats.py --midi-dir <fit split> --band point --out targets_v10.py
#   python scripts/validate_holdout.py --targets targets_v10 --midi-dir <holdout split>
# At n in the hundreds the point band is already well calibrated (11 pts
# calibration error vs v8's 26) and the CI-band's deliberate leniency, which is
# the right call at n=22, is no longer needed. Honour the manifest's `split`
# column -- deriving on all 1,144 and "validating" on a subset of the same
# songs would reintroduce the exact circularity v9 exists to remove.
#
# =============================================================================
# STATISTIC: CI-band = (p20 CI-lower, p80 CI-upper), 95% percentile bootstrap.
# Provenance tags:
#   corpus-ci     = n=22 (full) or n=84 (section) Hooktheory corpus, CI-band
#   literature    = published research (unchanged from targets_v4.py)
#   csv           = factual public metadata (unchanged from targets_v4.py)
#   lit/convention= no citable empirical number; production/perf convention
#                   (drums + velocity — corpus has no data at all; see below)
# PROVISIONAL flag = a number known to be untrustworthy right now for a reason
#                    recorded inline; do not build on it.
# =============================================================================

from targets_v8_dynamics import DYNAMICS_TARGETS

# -----------------------------------------------------------------------------
# TARGETS — FULL-SONG unit (n=22). Supersedes targets_v8.TARGETS. Same unit as
# the corpus AND as the project's own full-song compositions, so this is what
# `compose_v*` output and track_v*.mid should be scored against.
# `prec` shown per band: >= 1.00 means n=22 cannot resolve that band at all.
# -----------------------------------------------------------------------------
TARGETS = {
    # --- melody-shape (corpus-ci, n=22) ---
    "pct_stepwise_or_repeat":  (0.63, 0.81),   # corpus-ci n=22 prec=0.75 (v8: 0.67-0.77, a point band w/ no CI)
    "pct_repeated_notes":      (0.23, 0.49),   # corpus-ci n=22 prec=0.57 (v8: 0.24-0.43)
    "pitch_range_semitones":   (15.4, 31.0),   # corpus-ci n=22 prec=0.65 [LENGTH-UNIT] (v8: 19-28; see SECTION_TARGETS for the section-unit band)
    "mean_abs_interval":       (1.69, 2.67),   # corpus-ci n=22 prec=0.71 (v8: 1.83-2.41)
    "leap_anomaly_count":      (4.0, 9.0),     # corpus-ci n=22 prec=0.67 [LENGTH-UNIT] (v8: 4-7)
    "arch_score":              (-0.24, 0.27),  # corpus-ci n=22 prec=0.85 (v8: -0.06-0.18; wide because n=22 barely resolves a signed slope mean)

    # --- rhythm ---
    # PROVISIONAL: syncopation_index was rewritten mid-project (real beat-grid
    # + downbeat phase, hitmetrics.py::_sixteenth_positions) and under that
    # rewrite the n=22 full-song corpus scores ~0 across the board, collapsing
    # the CI-band to (0,0). That is not a credible target — it is the symptom
    # of the open converter/metric investigation the brief flagged. DO NOT use
    # this band to gate anything. Carrying v8's value as a visible placeholder
    # until that investigation resolves; regenerate then.
    "syncopation_index":       (0.22, 0.35),   # PROVISIONAL — v8 value carried; corpus-ci degenerated to (0,0) under the in-flight syncopation rewrite (see note)
    "tempo_bpm":               (99, 122),      # csv (unchanged; full-song metadata, not excerpt-derivable)
    "onset_density":           (1.79, 3.08),   # corpus-ci n=22 prec=0.77 (v8 was literature 1.5-5.0; now corpus-grounded and much tighter)

    # --- harmony (corpus-ci, n=22) ---
    "mean_chord_surprise":     (2.89, 4.62),   # corpus-ci n=22 prec=0.59 (v8: 3.25-4.31)
    "n_unique_chords":         (2.2, 7.8),     # corpus-ci n=22 prec=0.82 (v8: 3-6)
    "chromatic_chord_share":   (0.0, 1.0),     # corpus-ci n=22 prec=0.34 — LOW-INFORMATION: even the CI edges span [0,1]; effectively unfalsifiable at n=22, kept only so the metric is not silently dropped (v8: 0.0-0.79)

    # --- structure ---
    "time_to_first_hook_s":    (0.47, 73.99),  # corpus-ci n=22 prec=0.45 [LENGTH-UNIT] — full-song hooks recur late; NOT the 0-15s literature value, which was a chart-analytics number for real full tracks (v8: 0.0-15.0). See holdout_validation.md.
    "hook_occurrences":        (3.0, 8.0),     # corpus-ci n=22 prec=1.00 [LENGTH-UNIT] — prec>=1.0, decorative at this n (v8: 3-99, a free-points band)
    "duration_s":              (150, 220),     # csv (unchanged) — kept at the literature/metadata full-TRACK length; the corpus MIDI are section concatenations (median ~103s) and UNDER-represent true track length, so the corpus band would be an artefact. See holdout_validation.md.

    # --- drums: lit/convention, UNCHANGED. Hooktheory has no drum data;
    # corpus_stats.py reads exactly 0.0 for all four on every corpus song, so
    # there is nothing to calibrate and the CI-band is correctly NOT emitted. ---
    "kicks_per_bar":           (2, 4),         # lit/convention
    "snare_backbeat_score":    (0.90, 1.0),    # lit/convention
    "hihat_regularity":        (0.85, 1.0),    # lit/convention
    "drum_syncopation_index":  (0.0, 0.15),    # lit/convention

    # --- dynamics (velocity): lit/convention, UNCHANGED. Corpus has constant
    # per-track velocity; dynamics_metrics() omits these keys for such MIDI, so
    # they are inert until a velocity-bearing corpus exists. See
    # targets_v8_dynamics.py for citations. ---
    **DYNAMICS_TARGETS,
}


# -----------------------------------------------------------------------------
# SECTION_TARGETS — SECTION unit (n=84). The SAME 22 songs split into their 84
# labelled sections. This is the unit that MATCHES the 141-song holdout, and
# these are the bands that were actually OUT-OF-SAMPLE VALIDATED. `hold_cov` =
# fraction of the 141 holdout sections the CI-band covers (target ~60%+; a CI-
# band is expected to run high). Drum/velocity/tempo/duration keys that are
# not section-derivable are intentionally absent here.
# -----------------------------------------------------------------------------
SECTION_TARGETS = {
    "pct_stepwise_or_repeat":  (0.58, 0.87),   # corpus-ci n=84 prec=0.35  hold_cov=67%  (v8 full-song band covered 30%)
    "pct_repeated_notes":      (0.09, 0.52),   # corpus-ci n=84 prec=0.39  hold_cov=73%  (v8 covered 33%)
    "pitch_range_semitones":   (7.0, 17.0),    # corpus-ci n=84 prec=0.31 [LENGTH-UNIT]  hold_cov=82%  (v8's 19-28 covered 11% — the flagship confound fix)
    "mean_abs_interval":       (1.30, 2.74),   # corpus-ci n=84 prec=0.30  hold_cov=72%  (v8 covered 30%)
    "leap_anomaly_count":      (1.0, 5.0),     # corpus-ci n=84 prec=0.27 [LENGTH-UNIT]  hold_cov=93%  (v8's 4-7 covered 9%)
    "arch_score":              (-0.25, 0.40),  # corpus-ci n=84 prec=1.95  hold_cov=75% — prec>=1.0, decorative; arch is noisy per-section
    "syncopation_index":       (0.0, 0.18),    # PROVISIONAL [LENGTH-independent] hold_cov=91% — same in-flight rewrite caveat as TARGETS; do not gate on this
    "onset_density":           (2.02, 3.49),   # corpus-ci n=84 prec=0.31  hold_cov=62%
    "mean_chord_surprise":     (2.91, 4.59),   # corpus-ci n=84 prec=0.28  hold_cov=72%
    "n_unique_chords":         (2.0, 5.0),     # corpus-ci n=84 prec=0.71  hold_cov=89%
    "chromatic_chord_share":   (0.0, 1.0),     # corpus-ci n=84 prec=0.14  hold_cov=100% — LOW-INFORMATION (spans [0,1])
    "time_to_first_hook_s":    (0.0, 5.26),    # corpus-ci n=84 prec=0.52 [LENGTH-UNIT]  hold_cov=82% — per-section, hook lands early
    "hook_occurrences":        (1.0, 4.0),     # corpus-ci n=84 prec=0.25 [LENGTH-UNIT]  hold_cov=88%
    "duration_s":              (14.14, 35.67), # corpus-ci n=84 prec=0.19 [LENGTH-UNIT]  hold_cov=75% — SECTION length, not track length
}
