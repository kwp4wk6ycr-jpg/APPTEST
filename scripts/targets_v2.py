# targets_v2.py — recalibrated from YOUR 40-song corpus (2023-2025 hits)
# merged with literature defaults where corpus data was absent or contaminated.
#
# PROVENANCE KEY:
#   corpus     = derived from your corpus_results.json, [p20, p80]
#   literature = retained research-derived default (see hitmetrics.py header)
#   CAUTION    = corpus value existed but was rejected; reason noted
#
# Corpus quality notes:
#   - Melody tracks are auto-transcriptions (YouTube audio rips): every song
#     read a melodic range of 21-30 semitones. Real lead-vocal toplines run
#     ~9-17. All 40 exceeding 19 = systematic contamination (backing vox /
#     ad-libs / octave errors merged into the melody stem). Melody-shape
#     metrics therefore keep literature targets.
#   - "Teddy Swims - Lose Control" tempo map is broken (reads 517 bars /
#     25+ min). Excluded from duration stats; retranscribe if convenient.
#   - Corpus syncopation (off-beat onset fraction, p20-p80 = 0.52-0.62) is a
#     DIFFERENT formula from hitmetrics' weighted LHL index; kept as a second,
#     separate metric rather than overwriting the first.

TARGETS = {
    # ---- melody (literature: corpus melody stems contaminated) ----
    "pct_stepwise_or_repeat":  (0.75, 0.92),   # literature
    "pct_repeated_notes":      (0.15, 0.45),   # literature
    "pitch_range_semitones":   (7, 14),        # literature (CAUTION: corpus said 25-29, rejected)
    "mean_abs_interval":       (1.2, 2.6),     # literature
    "leap_anomaly_count":      (1, 4),         # literature
    "arch_score":              (0.3, 1.0),     # literature
    # ---- rhythm ----
    "syncopation_index":       (0.15, 0.45),   # literature (weighted LHL)
    "offbeat_fraction":        (0.48, 0.65),   # corpus (their formula, n=40)
    "tempo_bpm":               (99, 126),      # corpus (n=40; converges with CSV-mode 103-120)
    "onset_density":           (2.2, 2.8),     # corpus (per-song tempo-converted, n=40)
    # ---- harmony ----
    "mean_chord_surprise":     (2.2, 4.5),     # literature
    "n_unique_chords":         (3, 6),         # literature
    "chromatic_chord_share":   (0.02, 0.25),   # literature
    "chord_change_rate":       (0.92, 1.69),   # corpus (changes per bar, n=40)
    # ---- structure ----
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (streaming skip data)
    "hook_occurrences":        (3, 99),        # literature
    "hook_lag_beats":          (3.8, 10.6),    # corpus: hook re-states within ~1-2.5 bars
    "duration_s":              (150, 228),     # corpus (n=39, artifact excluded)
}

# Additional corpus facts worth honoring in composition (not scored):
#   kick density p20-p80: 1.3-4.8 /bar (wide: trap half-time <-> four-on-floor)
#   snare density p20-p80: 1.6-3.4 /bar (backbeat 2&4 = 2.0 sits mid-range)
#   sanity outliers behaved correctly: "What Was I Made For?" scored lowest
#   syncopation (ballad), "Taste"/"Anxiety" highest -- the metric orders songs
#   the way ears would, which validates the corpus pipeline directionally.
