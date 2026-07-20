# targets_v4.py — CORPUS PURGED per project decision.
# All values derived from the 40-song auto-transcription corpus (both the
# tool JSON and the MIDI files) are removed. Remaining provenance:
#   literature = published research (earworm/groove/harmonic-surprise/skip data)
#   csv        = factual metadata (tempo/duration/mode) from public databases,
#                independent of the transcription corpus
# Corpus-only metrics (offbeat_fraction, chord_change_rate, hook_lag_beats)
# are DELETED until re-measured from validated data.

TARGETS = {
    "pct_stepwise_or_repeat":  (0.75, 0.92),   # literature
    "pct_repeated_notes":      (0.15, 0.45),   # literature
    "pitch_range_semitones":   (7, 14),        # literature
    "mean_abs_interval":       (1.2, 2.6),     # literature
    "leap_anomaly_count":      (1, 4),         # literature (distinct leaps >=5 st)
    "arch_score":              (0.3, 1.0),     # literature
    "syncopation_index":       (0.15, 0.45),   # literature (REVERTED from 0.30-0.58)
    "tempo_bpm":               (99, 122),      # csv (103-120) union literature clusters
    "onset_density":           (1.5, 5.0),     # literature (REVERTED)
    "mean_chord_surprise":     (2.2, 4.5),     # literature
    "n_unique_chords":         (3, 6),         # literature (REVERTED)
    "chromatic_chord_share":   (0.02, 0.25),   # literature
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (skip data)
    "hook_occurrences":        (3, 99),        # literature
    "duration_s":              (150, 220),     # csv (173-219) union literature
}
