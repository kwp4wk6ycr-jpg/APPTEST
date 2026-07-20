# targets_v5.py — first corpus-calibrated targets, derived from
# data/validated_midis/ (the 8-song, QC-validated Hooktheory Theorytab
# corpus: A Bar Song (Tipsy), Lose Control, Paint the Town Red, Manchild,
# Apt., Stick Season, Houdini, I Had Some Help).
#
# ============================================================================
# STATISTIC USED: [min, max], NOT [p20, p80]. READ THIS BEFORE TRUSTING A RANGE.
# ============================================================================
# corpus_stats.py's default convention is [p20, p80] of the corpus
# distribution — a reasonable choice for a corpus of dozens of songs. At
# n=8, p20/p80 are numpy-interpolated order statistics between roughly the
# 1st and 2nd, and 6th and 7th, ranked values. They carry no real
# distributional meaning at this sample size, and — worse — they can
# actively EXCLUDE a real, QC-validated song's value from its own "target"
# range (e.g. p20 of pct_stepwise_or_repeat trims out the lowest-but-real
# observation, Paint the Town Red). That is precisely the "widen/narrow the
# target to make things pass/fail" failure mode this project has been
# burned by twice already — just in the opposite direction (narrowing
# instead of widening).
#
# So v5 reports [min, max] of the 8 observed values for every
# corpus-derived metric: the full observed range, no interpolation, no
# implied confidence beyond "this is what we saw in 8 songs." This is NOT
# equivalent to a real percentile-based target and is not a claim that a
# 9th validated song would fall inside these bounds. Treat every
# "corpus-hooktheory" range below as a provisional, wide, low-n range —
# a floor to build on, not a settled calibration. See reports/targets_v5_diff.md
# for a per-metric confidence read (which of these look musically sane vs.
# which are likely small-sample artifacts).
#
# Provenance tags used below:
#   literature        = published research (unchanged from targets_v4.py)
#   csv                = factual public metadata (unchanged from targets_v4.py)
#   corpus-hooktheory  = computed from the 8-song validated_midis corpus (n=8, [min,max])
#   corpus-hooktheory (derived)  = corpus rate normalized/projected — see comment on that line
#
# ----------------------------------------------------------------------------
# KEPT AT v4 VALUES, UNCHANGED (4 metrics) — per task instructions:
#   tempo_bpm, duration_s, time_to_first_hook_s, hook_occurrences.
# Reason: the Theorytab MIDIs in validated_midis/ are Hooktheory "tab" view
# EXCERPTS (verse+chorus slices, ~50-103s each — see per-song duration_s in
# reports/targets_v5_diff.md), not full-song transcriptions. They cannot
# tell you a full song's tempo *when performed* (Theorytab time-doubles/
# halves are already a known headache — see qc_report.md's "BPM gate"
# column), overall duration, first-hook timing, or how many times a hook
# recurs across a full song structure (verse/pre/chorus/bridge/outro) that
# these excerpts don't contain. v4's csv/literature values for these four
# remain the best available grounding.
#
# NOT MIGRATED, KEPT AT v4 VALUE (1 metric, judgment call) — onset_density:
#   The task's migration list (melody-shape six + syncopation_index + three
#   chord metrics) does not name onset_density, and it isn't in the
#   explicit "keep unchanged" list either. onset_density (notes/sec) is
#   actually duration-invariant and would have been a legitimate corpus
#   candidate (measured 2.27-3.11 notes/sec across the 8 songs, comfortably
#   inside v4's existing (1.5, 5.0)) — but since it fell outside both named
#   lists, it was left untouched rather than assumed into scope. See
#   reports/targets_v5_diff.md for the corpus numbers if you want to
#   revisit this call.
# ----------------------------------------------------------------------------

TARGETS = {
    # --- melody-shape: corpus-hooktheory, n=8, [min, max] ---
    "pct_stepwise_or_repeat":  (0.57, 0.86),   # corpus-hooktheory (n=8, min/max; v4 was 0.75-0.92 literature)
    "pct_repeated_notes":      (0.23, 0.50),   # corpus-hooktheory (n=8, min/max; v4 was 0.15-0.45 literature)
    "pitch_range_semitones":   (14, 19),       # corpus-hooktheory (n=8, min/max; v4 was 7-14 literature — see diff report, this is a big move)
    "mean_abs_interval":       (1.40, 2.41),   # corpus-hooktheory (n=8, min/max; v4 was 1.2-2.6 literature)
    "arch_score":              (-0.13, 0.27),  # corpus-hooktheory (n=8, min/max; v4 was 0.3-1.0 literature — see diff report, flips sign)

    # leap_anomaly_count: corpus-hooktheory (derived), NOT a direct min/max copy.
    # hitmetrics.py's leap_anomaly_count is an unnormalized COUNT over the
    # whole transcribed melody, but the 8 Theorytab excerpts are partial
    # songs (51-103s each; median ~75s) vs. the ~150-220s full compositions
    # this target actually gets scored against (e.g. track_v3.mid, 392
    # melody notes over 178s). Copying the raw excerpt counts (9-55 leaps)
    # would systematically undercount for a full-length song and silently
    # bias every future composition toward "too few leaps." Instead: leap
    # rate was computed as leaps per 100 melody notes per song (duration-
    # invariant), giving [5.3, 21.2] leaps/100-notes across the 8 songs,
    # then projected onto track_v3.mid's own note count (392) as the
    # closest available full-composition reference: 392 * [0.053, 0.212]
    # = [20.8, 83.2] -> rounded to [21, 83]. This is the least-trusted
    # corpus-derived number in this file (n=8, plus an extra projection
    # step, plus a >4x range) — treat as a provisional order-of-magnitude
    # bound, not a tight target. See reports/targets_v5_diff.md.
    "leap_anomaly_count":      (21, 83),       # corpus-hooktheory (derived; v4 was 1-4 literature — see comment above, not comparable methodology)

    # --- rhythm ---
    "syncopation_index":       (0.22, 0.48),   # corpus-hooktheory (n=8, min/max; v4 was 0.15-0.45 literature)
    "tempo_bpm":               (99, 122),      # csv (UNCHANGED from v4 — excerpts can't ground full-song tempo, see header)
    "onset_density":           (1.5, 5.0),     # literature (UNCHANGED from v4 — out of migration scope, see header; corpus values 2.27-3.11 would have fit fine)

    # --- harmony: corpus-hooktheory, n=8, [min, max], built-in CHORD_PRIOR (hitmetrics.py default) ---
    "mean_chord_surprise":     (2.42, 6.10),   # corpus-hooktheory (n=8, min/max, default CHORD_PRIOR; v4 was 2.2-4.5 literature. Under --prior data/chord_prior_2020s.json corpus range is [2.88, 5.06] instead — see diff report)
    "n_unique_chords":         (2, 6),         # corpus-hooktheory (n=8, min/max; v4 was 3-6 literature)
    "chromatic_chord_share":   (0.00, 1.00),   # corpus-hooktheory (n=8, min/max; v4 was 0.02-0.25 literature — see diff report, huge widening, low confidence)

    # --- structure: UNCHANGED from v4, see header ---
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (UNCHANGED from v4 — excerpts don't contain a real song intro, see header)
    "hook_occurrences":        (3, 99),        # literature (UNCHANGED from v4 — excerpts don't contain full song structure, see header)
    "duration_s":              (150, 220),     # csv (UNCHANGED from v4 — excerpts are 51-103s, not full-song length, see header)
}
