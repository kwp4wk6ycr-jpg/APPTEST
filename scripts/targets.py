"""targets.py -- GENERATED. Do not edit by hand.

Regenerate with:  python scripts/derive_targets.py
Check in CI with: python scripts/derive_targets.py --check

The project's single source of truth for target bands. Pure data: this
module imports nothing, so hitmetrics.py can import it without a cycle.
All rationale, citations and judgement calls live in derive_targets.py.

Corpus: 30 QC-validated Hooktheory Theorytab songs
        (109 labelled sections for the section-unit bands).

TARGET_META[metric]['prec'] = mean(edge-CI width) / band width.
  < 0.50   usable
  0.50-1.0 weak
  >= 1.00  decorative -- this n cannot resolve a band that narrow.
Read it before trusting any band.
"""

# Full-song unit. Use for scoring a complete multi-section generation.
TARGETS = {
    "pct_stepwise_or_repeat": (0.64, 0.82),  # corpus-hooktheory (n=30, prec=0.53)
    "pct_repeated_notes": (0.19, 0.47),  # corpus-hooktheory (n=30, prec=0.53)
    "pitch_range_semitones": (15, 31),  # corpus-hooktheory (n=30, prec=0.81)
    "mean_abs_interval": (1.4, 2.67),  # corpus-hooktheory (n=30, prec=0.82)
    "leap_anomaly_count": (3, 9),  # corpus-hooktheory (n=30, prec=0.75)
    "arch_score": (-0.2, 0.27),  # corpus-hooktheory (n=30, prec=0.89)
    "pct_articulate_notes": (0.85, 1),  # literature (reasoned placeholder; corpus is degenerate (all 1.0))
    "syncopation_index": (0.1, 0.4),  # corpus-hooktheory (n=30, prec=0.82)
    "tempo_bpm": (99, 122),  # csv (3 independent public-metadata sources)
    "onset_density": (0.96, 3.09),  # corpus-hooktheory (n=30, prec=0.9)
    "mean_chord_surprise": (2.93, 4.69),  # corpus-hooktheory (n=30, prec=0.49)
    "n_unique_chords": (3, 8),  # corpus-hooktheory (n=30, prec=1.0)
    "chromatic_chord_share": (0, 0.3),  # corpus-hooktheory (n=30, prec=1.47)
    "time_to_first_hook_s": (0.48, 93.04),  # corpus-hooktheory (n=30, prec=0.52)
    "hook_occurrences": (3, 8),  # corpus-hooktheory (n=30, prec=0.67)
    "duration_s": (150, 220),  # csv (3 independent public-metadata sources)
    "kicks_per_bar": (2, 4),  # literature/convention (backbeat-simple (2/bar) through four-on-floor (4/bar))
    "snare_backbeat_score": (0.9, 1),  # literature/convention (near-universal backbeat placement on beats 2 and 4)
    "hihat_regularity": (0.85, 1),  # literature/convention (consistent straight subdivision)
    "drum_syncopation_index": (0, 0.15),  # literature/convention (rhythm section is much less syncopated than melody)
    "downbeat_vs_weakbeat_velocity_delta": (3, 8),  # literature (KTH rules (Friberg et al. 2006), converted to velocity units)
    "metrical_accent_consistency": (0.6, 1),  # literature/convention (fraction of downbeats following the accent direction)
    "phrase_velocity_arc_range": (8, 20),  # literature/convention (Todd phrase-arch model + KTH phrase rule; no single cited number)
    "phrase_arc_prevalence": (0.5, 0.9),  # literature/convention (inference from phrase-arch literature; no cited prevalence figure)
    "melody_velocity_range_full_track": (35, 100),  # literature/convention (production/mixing convention, e.g. Izhaki)
    "melody_velocity_std_dev": (8, 18),  # literature/convention (typical spread for expressive, non-quantised velocity)
    "chorus_vs_verse_velocity_delta": (5, 15),  # literature/convention (chorus-is-louder convention; no isolated cited delta)
    "final_chorus_velocity_lift": (5, 12),  # convention (NO cited number for the magnitude -- weakest-grounded target here)
}

# Section unit. Matches the Billboard holdout's unit (single sections)
# and is the band set that was actually out-of-sample validated.
SECTION_TARGETS = {
    "pct_stepwise_or_repeat": (0.59, 0.87),  # corpus-hooktheory (n=109, prec=0.33)
    "pct_repeated_notes": (0.1, 0.51),  # corpus-hooktheory (n=109, prec=0.35)
    "pitch_range_semitones": (7, 17.8),  # corpus-hooktheory (n=109, prec=0.27)
    "mean_abs_interval": (1.33, 2.69),  # corpus-hooktheory (n=109, prec=0.25)
    "leap_anomaly_count": (1, 4),  # corpus-hooktheory (n=109, prec=0.1)
    "arch_score": (-0.25, 0.33),  # corpus-hooktheory (n=109, prec=1.6)
    "syncopation_index": (0.07, 0.37),  # corpus-hooktheory (n=109, prec=0.23)
    "onset_density": (1.6, 3.36),  # corpus-hooktheory (n=109, prec=0.37)
    "mean_chord_surprise": (2.99, 4.9),  # corpus-hooktheory (n=109, prec=0.19)
    "n_unique_chords": (2, 5),  # corpus-hooktheory (n=109, prec=0.33)
    "chromatic_chord_share": (0, 0.29),  # corpus-hooktheory (n=109, prec=1.0)
    "time_to_first_hook_s": (0.38, 9.6),  # corpus-hooktheory (n=109, prec=0.54)
    "hook_occurrences": (1, 4),  # corpus-hooktheory (n=109, prec=0.5)
}

# Evidence tier and precision per metric, at the full-song unit.
TARGET_META = {
    "pct_stepwise_or_repeat": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.53, "note": ""},
    "pct_repeated_notes": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.53, "note": ""},
    "pitch_range_semitones": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.81, "note": ""},
    "mean_abs_interval": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.82, "note": ""},
    "leap_anomaly_count": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.75, "note": ""},
    "arch_score": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.89, "note": ""},
    "pct_articulate_notes": {"tier": "literature", "n": None, "prec": None, "note": "reasoned placeholder; corpus is degenerate (all 1.0)"},
    "syncopation_index": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.82, "note": ""},
    "tempo_bpm": {"tier": "csv", "n": None, "prec": None, "note": "3 independent public-metadata sources"},
    "onset_density": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.9, "note": ""},
    "mean_chord_surprise": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.49, "note": ""},
    "n_unique_chords": {"tier": "corpus-hooktheory", "n": 30, "prec": 1.0, "note": ""},
    "chromatic_chord_share": {"tier": "corpus-hooktheory", "n": 30, "prec": 1.47, "note": ""},
    "time_to_first_hook_s": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.52, "note": ""},
    "hook_occurrences": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.67, "note": ""},
    "duration_s": {"tier": "csv", "n": None, "prec": None, "note": "3 independent public-metadata sources"},
    "kicks_per_bar": {"tier": "literature/convention", "n": None, "prec": None, "note": "backbeat-simple (2/bar) through four-on-floor (4/bar)"},
    "snare_backbeat_score": {"tier": "literature/convention", "n": None, "prec": None, "note": "near-universal backbeat placement on beats 2 and 4"},
    "hihat_regularity": {"tier": "literature/convention", "n": None, "prec": None, "note": "consistent straight subdivision"},
    "drum_syncopation_index": {"tier": "literature/convention", "n": None, "prec": None, "note": "rhythm section is much less syncopated than melody"},
    "downbeat_vs_weakbeat_velocity_delta": {"tier": "literature", "n": None, "prec": None, "note": "KTH rules (Friberg et al. 2006), converted to velocity units"},
    "metrical_accent_consistency": {"tier": "literature/convention", "n": None, "prec": None, "note": "fraction of downbeats following the accent direction"},
    "phrase_velocity_arc_range": {"tier": "literature/convention", "n": None, "prec": None, "note": "Todd phrase-arch model + KTH phrase rule; no single cited number"},
    "phrase_arc_prevalence": {"tier": "literature/convention", "n": None, "prec": None, "note": "inference from phrase-arch literature; no cited prevalence figure"},
    "melody_velocity_range_full_track": {"tier": "literature/convention", "n": None, "prec": None, "note": "production/mixing convention, e.g. Izhaki"},
    "melody_velocity_std_dev": {"tier": "literature/convention", "n": None, "prec": None, "note": "typical spread for expressive, non-quantised velocity"},
    "chorus_vs_verse_velocity_delta": {"tier": "literature/convention", "n": None, "prec": None, "note": "chorus-is-louder convention; no isolated cited delta"},
    "final_chorus_velocity_lift": {"tier": "convention", "n": None, "prec": None, "note": "NO cited number for the magnitude -- weakest-grounded target here"},
}

# Band width per corpus-derived metric. Was targets_v8_dispersion.py,
# which existed only to compute exactly this.
DISPERSION = {k: round(TARGETS[k][1] - TARGETS[k][0], 4)
               for k, m in TARGET_META.items() if m["tier"] == "corpus-hooktheory"}

METRIC_ORDER = [
    "pct_stepwise_or_repeat",
    "pct_repeated_notes",
    "pitch_range_semitones",
    "mean_abs_interval",
    "leap_anomaly_count",
    "arch_score",
    "pct_articulate_notes",
    "syncopation_index",
    "tempo_bpm",
    "onset_density",
    "mean_chord_surprise",
    "n_unique_chords",
    "chromatic_chord_share",
    "time_to_first_hook_s",
    "hook_occurrences",
    "duration_s",
    "kicks_per_bar",
    "snare_backbeat_score",
    "hihat_regularity",
    "drum_syncopation_index",
    "downbeat_vs_weakbeat_velocity_delta",
    "metrical_accent_consistency",
    "phrase_velocity_arc_range",
    "phrase_arc_prevalence",
    "melody_velocity_range_full_track",
    "melody_velocity_std_dev",
    "chorus_vs_verse_velocity_delta",
    "final_chorus_velocity_lift",
]
