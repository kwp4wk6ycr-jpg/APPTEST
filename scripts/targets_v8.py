# targets_v8.py — targets_v7.py's 19 targets, UNCHANGED, plus 8 new
# literature-derived melody-dynamics (MIDI velocity) targets folded in from
# targets_v8_dynamics.py's DYNAMICS_TARGETS.
#
# This is a PURE ADDITION, not a recalibration: none of the 19 pre-existing
# targets are touched (the corpus, gate, and every metric definition they
# depend on are all unchanged from v7 — no new songs, no scorer fixes this
# time). The only thing new is 8 more target ranges for metrics
# hitmetrics.py's dynamics_metrics() now computes (added earlier this
# session, additive-only, not yet wired into scoring before this file).
#
# WHY LITERATURE-ONLY FOR THE NEW 8: this project's 22-song Hooktheory
# Theorytab corpus has NO velocity/dynamics data at all (Theorytab's note
# JSON schema is `{sd, octave, beat, duration, isRest}` — no velocity
# field), and hookpad_to_midi.py writes constant per-track velocities
# (melody=100, chords=70, bass=90) for every corpus MIDI regardless of
# input. So there is nothing to recalibrate from, exactly the same
# structural blocker targets_v7.py's drum block already documents for
# kicks_per_bar/snare_backbeat_score/hihat_regularity/drum_syncopation_index
# — same resolution: literature/convention targets, explicitly
# lower-confidence, ready to recalibrate later if a velocity-bearing
# corpus ever appears. Full literature citations and reasoning for each of
# the 8 new targets live in targets_v8_dynamics.py — not repeated here to
# avoid drift between two copies of the same rationale; see that file.
#
# ============================================================================
# STATISTIC USED (19 pre-existing targets): [p20, p80], same convention as
# v6/v7 (n=22). The 8 new dynamics targets are literature-derived point
# estimates / conventions, not corpus percentiles — see targets_v8_dynamics.py.
# ============================================================================
#
# Provenance tags used below:
#   literature             = published research (unchanged from targets_v4.py)
#   csv                    = factual public metadata (unchanged from targets_v4.py)
#   corpus-hooktheory       = computed from the 22-song validated_midis corpus (n=22, [p20,p80])
#   literature/convention   = no single citable empirical number; range reflects
#                             documented production/performance convention or a
#                             reasonable inference from adjacent literature
#                             (same tag/meaning as targets_v7.py's drum block)
#   convention              = weakest tier: not even a convention DOCUMENT gives
#                             a number, just a qualitative, widely-agreed convention
#                             (used for exactly one target below, see comment)
#
# ----------------------------------------------------------------------------
# SECTION 1: targets_v7.py's 19 targets, VERBATIM, UNCHANGED.
# ----------------------------------------------------------------------------

from targets_v8_dynamics import DYNAMICS_TARGETS

TARGETS = {
    # --- melody-shape: corpus-hooktheory, n=22, [p20, p80] ---
    "pct_stepwise_or_repeat":  (0.67, 0.77),   # corpus-hooktheory (n=22, p20/p80; unchanged since v6/v7)
    "pct_repeated_notes":      (0.24, 0.43),   # corpus-hooktheory (n=22, p20/p80; unchanged since v6/v7)
    "pitch_range_semitones":   (19, 28),       # corpus-hooktheory (n=22, p20/p80; unchanged since v6/v7)
    "mean_abs_interval":       (1.83, 2.41),   # corpus-hooktheory (n=22, p20/p80; unchanged since v6/v7)
    "arch_score":              (-0.06, 0.18),  # corpus-hooktheory (n=22, p20/p80, regression-slope algorithm; unchanged from v7)
    "leap_anomaly_count":      (4, 7),         # corpus-hooktheory (n=22, p20/p80, distinct-size definition; unchanged from v7)

    # --- rhythm ---
    "syncopation_index":       (0.22, 0.35),   # corpus-hooktheory (n=22, p20/p80; unchanged since v6/v7)
    "tempo_bpm":               (99, 122),      # csv (unchanged since v6/v7)
    "onset_density":           (1.5, 5.0),     # literature (unchanged since v6/v7)

    # --- harmony: corpus-hooktheory, n=22, [p20, p80] (v7's corrected, post-3b numbers) ---
    "mean_chord_surprise":     (3.25, 4.31),   # corpus-hooktheory (n=22, p20/p80, ground-truth timing + empirical prior; unchanged from v7)
    "n_unique_chords":         (3, 6),         # corpus-hooktheory (n=22, p20/p80; unchanged from v7)
    "chromatic_chord_share":   (0.00, 0.79),   # corpus-hooktheory (n=22, p20/p80 -- still wide/low-confidence; unchanged from v7)

    # --- structure: unchanged since v6/v7 ---
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (unchanged)
    "hook_occurrences":        (3, 99),        # literature (unchanged)
    "duration_s":              (150, 220),     # csv (unchanged)

    # --- drums: literature/convention, unchanged since v6/v7 (Hooktheory has
    # no drum data; see targets_v7.py header and hitmetrics.py's
    # drum_metrics() docstring) ---
    "kicks_per_bar":           (2, 4),         # literature/convention
    "snare_backbeat_score":    (0.90, 1.0),    # literature/convention
    "hihat_regularity":        (0.85, 1.0),    # literature/convention
    "drum_syncopation_index":  (0.0, 0.15),    # literature/convention

    # ------------------------------------------------------------------------
    # SECTION 2: NEW in v8 — 8 literature-derived melody-dynamics (velocity)
    # targets, folded in from targets_v8_dynamics.py's DYNAMICS_TARGETS.
    # Full citations/derivation for each live there; kept as one source of
    # truth rather than duplicated inline here.
    # ------------------------------------------------------------------------
    **DYNAMICS_TARGETS,
}
