# targets_v3.py — FINAL calibration from full 40-song MIDI corpus (my pipeline,
# cleaned stems) + tool JSON + metadata CSV + literature. Trust tiers:
#   A = multiple independent sources converge; use with confidence
#   B = corpus-measured with known noise; range widened/adjusted for it
#   C = corpus unusable (transcription artifacts); literature retained
#
# Corpus-wide measurement caveats affecting tiers:
#   - Melody stems: even after register filtering + de-glitter, artifacts
#     saturate the filter window (range pins at 19-20 = window edge) and
#     insert spurious intervals (stepwise reads 50-64%, mean interval 2.8-3.9
#     = instrumental-like, not vocal). All melody-SHAPE metrics -> tier C.
#   - Syncopation: grid-alignment errors create fake extremes both ways
#     (6/8 songs vs 4/4 template read high; wrong-grid quantization snaps two
#     songs to ~0). Grid-clean songs span 0.32-0.64 -> tier B, revised UP
#     from literature (0.15-0.45): real hits are more syncopated than the
#     lab-groove midpoint.
#   - Hook timing: exact-contour matching on noisy stems detects hooks LATE,
#     so measured p50 of 23s is an upper bound; streaming skip data still
#     governs -> keep <=15s.

TARGETS = {
    # melody shape — tier C (literature; corpus cannot measure until
    # vocal-isolated/hand-corrected toplines exist)
    "pct_stepwise_or_repeat":  (0.75, 0.92),
    "pct_repeated_notes":      (0.15, 0.45),
    "pitch_range_semitones":   (7, 14),
    "mean_abs_interval":       (1.2, 2.6),
    "leap_anomaly_count":      (1, 4),        # distinct leap sizes >= 5 st
    "arch_score":              (0.3, 1.0),
    # rhythm
    "syncopation_index":       (0.30, 0.58),  # tier B — REVISED UP from corpus
    "offbeat_fraction":        (0.48, 0.65),  # tier B — corpus tool scale
    "tempo_bpm":               (99, 126),     # tier A — 3 sources converge
    "onset_density":           (1.8, 2.6),    # tier B — bracketed between
                                              # cleaned (1.6-2.1) & raw (2.2-2.8)
    # harmony
    "mean_chord_surprise":     (2.2, 4.5),    # tier B — corpus p20 (~3.0) agrees;
                                              # upper corpus reads inflated by
                                              # modulation/misdetection
    "n_unique_chords":         (3, 7),        # tier B — widened +1; corpus says
                                              # real vocab exceeds pure loops
    "chromatic_chord_share":   (0.02, 0.25),  # tier C — corpus reads unreliable
    "chord_change_rate":       (0.92, 1.69),  # tier B — corpus JSON
    # structure
    "time_to_first_hook_s":    (0.0, 15.0),   # tier B — skip data; corpus consistent as upper bound
    "hook_occurrences":        (3, 99),       # tier B
    "hook_lag_beats":          (3.8, 10.6),   # tier B — corpus JSON
    "duration_s":              (150, 228),    # tier A — MIDI corpus (151-230),
                                              # JSON corpus, and CSV all agree
}
