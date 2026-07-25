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

METRIC_ROLE[metric] says what the metric is FOR, and it is the first
thing to read:
  'scored'     in the composite, carries a WEIGHTS entry
  'constraint' validity check, pass/fail, NEVER in the composite
  'reported'   computed and printed, deliberately not scored
TARGETS holds bands for the first two; REPORTED explains the third.
"""

# What each metric is for. See derive_targets.py's METRIC ROLES block.
METRIC_ROLE = {
    "pct_stepwise_or_repeat": "scored",
    "pct_repeated_notes": "scored",
    "pitch_range_semitones": "scored",
    "mean_abs_interval": "scored",
    "leap_anomaly_count": "scored",
    "arch_score": "scored",
    "pct_articulate_notes": "constraint",
    "mono_overlap_share": "constraint",
    "mean_legato_ratio": "scored",
    "pct_staccato": "scored",
    "dur_cv": "scored",
    "syncopation_index": "scored",
    "tempo_bpm": "scored",
    "onset_density": "scored",
    "mean_chord_surprise": "scored",
    "n_unique_chords": "scored",
    "chromatic_chord_share": "reported",
    "hook_onset_fraction": "scored",
    "time_to_first_hook_s": "reported",
    "hook_occurrences": "scored",
    "duration_s": "reported",
    "kicks_per_bar": "scored",
    "snare_backbeat_score": "scored",
    "hihat_regularity": "scored",
    "drum_syncopation_index": "scored",
    "hihat_timing_std_ms": "reported",
    "downbeat_vs_weakbeat_velocity_delta": "scored",
    "metrical_accent_consistency": "scored",
    "phrase_velocity_arc_range": "scored",
    "phrase_arc_prevalence": "scored",
    "melody_velocity_range_full_track": "scored",
    "melody_velocity_std_dev": "scored",
    "chorus_vs_verse_velocity_delta": "scored",
    "final_chorus_velocity_lift": "scored",
}

# Validity checks. The correct value is known a priori, not calibrated.
# Reported pass/fail and excluded from the composite by construction: a
# constraint carries no weight, so it cannot become a free point, and it
# must not be traded off against style.
CONSTRAINTS = {
    "pct_articulate_notes": (1, 1),  # every melody note must be audible
    "mono_overlap_share": (0, 0),  # a monophonic line must not overlap itself
}

# Computed and printed, deliberately not scored -- the value is the
# reason. This is the honest record of what this corpus cannot resolve.
REPORTED = {
    "chromatic_chord_share": "prec=1.47 -- CI wider than the band; corpus is a spike at 0.0 that no percentile band can describe",
    "time_to_first_hook_s": "unit failure: absolute seconds over section excerpts of differing length; use hook_onset_fraction",
    "duration_s": "corpus is section excerpts; the 150-220s csv band is a full-track claim this corpus cannot test (10% coverage)",
    "hihat_timing_std_ms": "no corpus (Theorytab has no drums) and no cited figure for pop hat microtiming",
}

# Full-song unit. Use for scoring a complete multi-section generation.
# Holds scored bands AND constraint bands; METRIC_ROLE distinguishes them
# and WEIGHTS enforces it (a constraint has no weight, so it cannot enter
# the composite even if something iterates this dict naively).
TARGETS = {
    "pct_stepwise_or_repeat": (0.64, 0.82),  # corpus-hooktheory (n=30, prec=0.53)
    "pct_repeated_notes": (0.19, 0.47),  # corpus-hooktheory (n=30, prec=0.53)
    "pitch_range_semitones": (15, 31),  # corpus-hooktheory (n=30, prec=0.81)
    "mean_abs_interval": (1.4, 2.67),  # corpus-hooktheory (n=30, prec=0.82)
    "leap_anomaly_count": (3, 9),  # corpus-hooktheory (n=30, prec=0.75)
    "arch_score": (-0.2, 0.27),  # corpus-hooktheory (n=30, prec=0.89)
    "pct_articulate_notes": (1, 1),  # constraint (every melody note must be audible)
    "mono_overlap_share": (0, 0),  # constraint (a monophonic line must not overlap itself)
    "mean_legato_ratio": (0.89, 0.96),  # corpus-hooktheory (n=30, prec=0.82)
    "pct_staccato": (0.03, 0.12),  # corpus-hooktheory (n=30, prec=0.59)
    "dur_cv": (0.41, 0.82),  # corpus-hooktheory (n=30, prec=0.51)
    "syncopation_index": (0.1, 0.4),  # corpus-hooktheory (n=30, prec=0.82)
    "tempo_bpm": (99, 122),  # csv (3 independent public-metadata sources)
    "onset_density": (0.96, 3.09),  # corpus-hooktheory (n=30, prec=0.9)
    "mean_chord_surprise": (2.93, 4.69),  # corpus-hooktheory (n=30, prec=0.49)
    "n_unique_chords": (3, 8),  # corpus-hooktheory (n=30, prec=1.0)
    "hook_onset_fraction": (0.01, 0.81),  # corpus-hooktheory (n=30, prec=0.48)
    "hook_occurrences": (3, 8),  # corpus-hooktheory (n=30, prec=0.67)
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
    "mean_legato_ratio": (0.91, 0.99),  # corpus-hooktheory (n=109, prec=0.45)
    "pct_staccato": (0, 0.09),  # corpus-hooktheory (n=109, prec=0.16)
    "dur_cv": (0.31, 0.72),  # corpus-hooktheory (n=109, prec=0.3)
    "syncopation_index": (0.07, 0.37),  # corpus-hooktheory (n=109, prec=0.23)
    "onset_density": (1.6, 3.36),  # corpus-hooktheory (n=109, prec=0.37)
    "mean_chord_surprise": (2.99, 4.9),  # corpus-hooktheory (n=109, prec=0.19)
    "n_unique_chords": (2, 5),  # corpus-hooktheory (n=109, prec=0.33)
    "hook_onset_fraction": (0.02, 0.26),  # corpus-hooktheory (n=109, prec=0.3)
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
    "pct_articulate_notes": {"tier": "constraint", "n": None, "prec": None, "note": "every melody note must be audible"},
    "mono_overlap_share": {"tier": "constraint", "n": None, "prec": None, "note": "a monophonic line must not overlap itself"},
    "mean_legato_ratio": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.82, "note": ""},
    "pct_staccato": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.59, "note": ""},
    "dur_cv": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.51, "note": ""},
    "syncopation_index": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.82, "note": ""},
    "tempo_bpm": {"tier": "csv", "n": None, "prec": None, "note": "3 independent public-metadata sources"},
    "onset_density": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.9, "note": ""},
    "mean_chord_surprise": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.49, "note": ""},
    "n_unique_chords": {"tier": "corpus-hooktheory", "n": 30, "prec": 1.0, "note": ""},
    "hook_onset_fraction": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.48, "note": ""},
    "hook_occurrences": {"tier": "corpus-hooktheory", "n": 30, "prec": 0.67, "note": ""},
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

# Corpus mean/sd per corpus-derived metric, at the full-song unit. NOT used
# for any band -- every band here is a percentile band, deliberately, since
# these distributions are not assumed normal. Carried because the search
# objective needs a centroid to descend toward (scripts/search_objective.py);
# z-scores are per-metric so the differing units cancel there.
CORPUS_MOMENTS = {
    "pct_stepwise_or_repeat": {"mu": 0.7228, "sigma": 0.0737, "n": 30},
    "pct_repeated_notes": {"mu": 0.332, "sigma": 0.0986, "n": 30},
    "pitch_range_semitones": {"mu": 22.0333, "sigma": 6.2061, "n": 30},
    "mean_abs_interval": {"mu": 2.0645, "sigma": 0.4114, "n": 30},
    "leap_anomaly_count": {"mu": 5.3667, "sigma": 2.2816, "n": 30},
    "arch_score": {"mu": 0.06, "sigma": 0.1903, "n": 30},
    "mean_legato_ratio": {"mu": 0.9281, "sigma": 0.0285, "n": 30},
    "pct_staccato": {"mu": 0.0665, "sigma": 0.0362, "n": 30},
    "dur_cv": {"mu": 0.5873, "sigma": 0.1932, "n": 30},
    "syncopation_index": {"mu": 0.2314, "sigma": 0.1049, "n": 30},
    "onset_density": {"mu": 2.1053, "sigma": 0.6855, "n": 30},
    "mean_chord_surprise": {"mu": 3.7372, "sigma": 0.6492, "n": 30},
    "n_unique_chords": {"mu": 4.9, "sigma": 1.7879, "n": 30},
    "hook_onset_fraction": {"mu": 0.3258, "sigma": 0.2964, "n": 30},
    "hook_occurrences": {"mu": 4.6, "sigma": 1.8495, "n": 30},
}

# Contribution of each SCORED metric to the composite. DERIVED, not
# hand-assigned: weight goes as 1/prec for corpus metrics and a flat
# literature discount otherwise, renormalised to sum to 1.0. See the
# WEIGHTS block in derive_targets.py for the rule and why it is not
# inverse-variance. Constraints and reported metrics are absent by
# construction -- role == 'scored' iff the key is here.
WEIGHTS = {
    "pct_stepwise_or_repeat": 0.053138,  # prec=0.53
    "pct_repeated_notes": 0.053138,  # prec=0.53
    "pitch_range_semitones": 0.03477,  # prec=0.81
    "mean_abs_interval": 0.034346,  # prec=0.82
    "leap_anomaly_count": 0.037551,  # prec=0.75
    "arch_score": 0.031644,  # prec=0.89
    "mean_legato_ratio": 0.034346,  # prec=0.82
    "pct_staccato": 0.047735,  # prec=0.59
    "dur_cv": 0.055222,  # prec=0.51
    "syncopation_index": 0.034346,  # prec=0.82
    "tempo_bpm": 0.028163,  # csv
    "onset_density": 0.031293,  # prec=0.9
    "mean_chord_surprise": 0.057476,  # prec=0.49
    "n_unique_chords": 0.028163,  # prec=1.0
    "hook_onset_fraction": 0.058674,  # prec=0.48
    "hook_occurrences": 0.042035,  # prec=0.67
    "kicks_per_bar": 0.028163,  # literature/convention
    "snare_backbeat_score": 0.028163,  # literature/convention
    "hihat_regularity": 0.028163,  # literature/convention
    "drum_syncopation_index": 0.028163,  # literature/convention
    "downbeat_vs_weakbeat_velocity_delta": 0.028163,  # literature
    "metrical_accent_consistency": 0.028163,  # literature/convention
    "phrase_velocity_arc_range": 0.028163,  # literature/convention
    "phrase_arc_prevalence": 0.028163,  # literature/convention
    "melody_velocity_range_full_track": 0.028163,  # literature/convention
    "melody_velocity_std_dev": 0.028163,  # literature/convention
    "chorus_vs_verse_velocity_delta": 0.028163,  # literature/convention
    "final_chorus_velocity_lift": 0.028163,  # convention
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
    "mono_overlap_share",
    "mean_legato_ratio",
    "pct_staccato",
    "dur_cv",
    "syncopation_index",
    "tempo_bpm",
    "onset_density",
    "mean_chord_surprise",
    "n_unique_chords",
    "chromatic_chord_share",
    "hook_onset_fraction",
    "time_to_first_hook_s",
    "hook_occurrences",
    "duration_s",
    "kicks_per_bar",
    "snare_backbeat_score",
    "hihat_regularity",
    "drum_syncopation_index",
    "hihat_timing_std_ms",
    "downbeat_vs_weakbeat_velocity_delta",
    "metrical_accent_consistency",
    "phrase_velocity_arc_range",
    "phrase_arc_prevalence",
    "melody_velocity_range_full_track",
    "melody_velocity_std_dev",
    "chorus_vs_verse_velocity_delta",
    "final_chorus_velocity_lift",
]
