# targets_v6.py — corpus targets recalibrated after fixing two pipeline bugs:
#
# 1. qc_theorytab.py's melody-sanity gate used a flat `pitch_range > 19
#    semitones` hard cap. Checked against Hooktheory's own published
#    melody_range for every rejected song, that cap was rejecting real,
#    verified-correct wide vocal lines (Vampire A2-E5=31st, Flowers G2-A4=26st,
#    Birds of a Feather A3-F#5=21st, etc. — all matched Hooktheory's published
#    range exactly). Worse: because 3 of targets_v5's 8 corpus songs sat
#    right at the 19st ceiling, the resulting target range was
#    self-censored by construction — it could not have contained a wider
#    value even though wide values are the modern-pop norm, not an anomaly.
#    Fixed: the hard gate now cross-checks computed range against
#    Hooktheory's published melody_range (agreement = genuine, regardless of
#    absolute width; disagreement = real transcription artifact). Falls back
#    to a generous 3-octave/36-semitone gross-artifact cap only when
#    Hooktheory publishes no range for a song. See qc_theorytab.py's
#    range_plausibility_gate().
# 2. hitmetrics.py's pick_melody_track() picked the highest-mean-pitch track
#    among candidates, which mis-selected the `chords` track over `melody`
#    for 2 of the old 8 corpus songs (their chord voicings averaged higher
#    than the vocal line). Fixed: it now prefers a track literally named
#    "melody" (which hookpad_to_midi.py always sets) before falling back to
#    the pitch heuristic.
#
# Re-running fetch -> convert -> QC with these fixes grew the validated
# corpus from 8 -> 22 songs (data/validated_midis/), with zero songs
# admitted on loosened evidence: every previously-rejected song that now
# passes does so because its wide range was independently confirmed against
# Hooktheory's own published stats, not because a threshold was widened to
# let it through. See data/qc_report.md for full per-song gate detail.
#
# ============================================================================
# STATISTIC USED: [p20, p80], corpus_stats.py's normal convention.
# ============================================================================
# targets_v5.py used [min, max] instead of [p20, p80] because n=8 was too
# small for percentile interpolation to mean anything. At n=22, p20/p80 are
# real order statistics (roughly the 4th-5th and 17th-18th ranked values)
# and behave as intended — trim outliers at both ends rather than reporting
# every song's exact extremes as the "target." This is still a modest
# sample; treat these as a working calibration, not a final one.
#
# Provenance tags used below:
#   literature        = published research (unchanged from targets_v4.py)
#   csv                = factual public metadata (unchanged from targets_v4.py)
#   corpus-hooktheory  = computed from the 22-song validated_midis corpus (n=22, [p20,p80])
#   corpus-hooktheory (derived)  = corpus rate normalized/projected — see comment on that line
#
# ----------------------------------------------------------------------------
# KEPT AT v4/v5 VALUES, UNCHANGED (4 metrics) — same reasoning as v5, still
# applies: tempo_bpm, duration_s, time_to_first_hook_s, hook_occurrences.
# The Theorytab MIDIs are still verse+chorus EXCERPTS (~50-140s each), not
# full-song transcriptions — they still cannot ground a full song's tempo
# *as performed*, overall duration, first-hook timing, or hook recurrence
# across a full arrangement. This is a structural limit of the Theorytab
# data source, not something the QC-gate fixes above could change.
#
# NOT MIGRATED, KEPT AT v4/v5 VALUE (1 metric, judgment call, unchanged) —
# onset_density: still duration-invariant and still comfortably inside
# (1.5, 5.0) for the corpus (n=22 p20/p80 = 2.0-2.7), still left out of the
# migration scope per the same reasoning as v5.
# ----------------------------------------------------------------------------

TARGETS = {
    # --- melody-shape: corpus-hooktheory, n=22, [p20, p80] ---
    "pct_stepwise_or_repeat":  (0.67, 0.77),   # corpus-hooktheory (n=22, p20/p80; v5 was 0.57-0.86 min/max, n=8)
    "pct_repeated_notes":      (0.24, 0.43),   # corpus-hooktheory (n=22, p20/p80; v5 was 0.23-0.50 min/max, n=8)
    "pitch_range_semitones":   (19, 28),       # corpus-hooktheory (n=22, p20/p80; v5 was 14-19 min/max, n=8 -- v5's range was self-censored by the QC gate's own 19st cap, see header. This is the biggest, most important correction in this file.)
    "mean_abs_interval":       (1.83, 2.41),   # corpus-hooktheory (n=22, p20/p80; v5 was 1.40-2.41 min/max, n=8)
    "arch_score":              (-0.12, 0.27),  # corpus-hooktheory (n=22, p20/p80; v5 was -0.13-0.27 min/max, n=8)

    # leap_anomaly_count: corpus-hooktheory (derived), same rate-normalization
    # methodology as v5 (raw counts aren't comparable across excerpt lengths).
    # Rate computed as leaps per 100 melody notes per song: p20/p80 across
    # the 22 songs = [7.44, 17.13] leaps/100-notes, then projected onto
    # data/track_v5.mid's own melody note count (392, the current canonical
    # composition) as the closest available full-length reference:
    # 392 * [0.0744, 0.1713] = [29.2, 67.1] -> rounded to [29, 67].
    "leap_anomaly_count":      (29, 67),        # corpus-hooktheory (derived; v5 was 21-83, n=8, projected onto track_v3.mid's 392 notes)

    # --- rhythm ---
    "syncopation_index":       (0.22, 0.35),   # corpus-hooktheory (n=22, p20/p80; v5 was 0.22-0.48 min/max, n=8)
    "tempo_bpm":               (99, 122),      # csv (UNCHANGED from v4/v5 — excerpts can't ground full-song tempo, see header)
    "onset_density":           (1.5, 5.0),     # literature (UNCHANGED from v4/v5 — out of migration scope; corpus n=22 p20/p80 = 2.0-2.7, comfortably inside)

    # --- harmony: corpus-hooktheory, n=22, [p20, p80] ---
    # mean_chord_surprise's number depends on which chord prior hitmetrics.py's
    # CHORD_PRIOR points to. As of this file, CHORD_PRIOR defaults to the
    # empirical data/chord_prior_2020s.json (38,686-song Chordonomicon-derived
    # prior) instead of the old hand-guessed dict -- see hitmetrics.py's
    # _load_default_chord_prior() and its rationale comment. This range was
    # recomputed under that empirical prior; under the old hand-guessed prior
    # it was (2.79, 5.75) instead (v5 was 2.42-6.10, n=8, also hand-guessed).
    "mean_chord_surprise":     (3.14, 4.41),   # corpus-hooktheory (n=22, p20/p80, empirical CHORD_PRIOR)
    "n_unique_chords":         (4, 6),         # corpus-hooktheory (n=22, p20/p80; v5 was 2-6 min/max, n=8)
    "chromatic_chord_share":   (0.00, 0.89),   # corpus-hooktheory (n=22, p20/p80; v5 was 0.00-1.00 min/max, n=8 -- still wide, still low confidence, but no longer the full unit interval)

    # --- structure: UNCHANGED from v4/v5, see header ---
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (UNCHANGED — excerpts don't contain a real song intro, see header)
    "hook_occurrences":        (3, 99),        # literature (UNCHANGED — excerpts don't contain full song structure, see header)
    "duration_s":              (150, 220),     # csv (UNCHANGED — excerpts are ~50-140s, not full-song length, see header)

    # --- drums: literature/convention, NOT corpus-derived. Hooktheory has no
    # drum data at all -- these are NOT migrated from anywhere, they're new
    # in v6, grounded in general pop/EDM production convention (backbeat
    # snare, four-on-floor-or-similar kick, straight hi-hat subdivision),
    # not a specific study or the validated_midis/ corpus. See
    # hitmetrics.py's drum_metrics() docstring and README.md's "Known
    # issues" for the full rationale and the alternatives considered. ---
    "kicks_per_bar":           (2, 4),         # literature/convention
    "snare_backbeat_score":    (0.90, 1.0),    # literature/convention
    "hihat_regularity":        (0.85, 1.0),    # literature/convention
    "drum_syncopation_index":  (0.0, 0.15),    # literature/convention
}
