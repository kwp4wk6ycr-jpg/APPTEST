# targets_v7.py — corpus targets recalibrated after an eagle-eye audit of
# hitmetrics.py found several scoring shortcuts that were quietly
# corrupting the harmony metrics and two melody metrics' own definitions.
# All fixed in hitmetrics.py; this file re-derives every affected target
# from the SAME 22-song validated_midis/ corpus under the fixed logic (no
# new songs, no gate changes -- purely a metric-definition fix, same spirit
# as v6's QC-gate fix but for the scorer instead of the acquisition gate).
#
# Fixes (see hitmetrics.py comments at each site for full detail):
#
# 1+2. chord_metrics() used to ignore the exact chord ground truth
#    hookpad_to_midi.py already writes to `<midi>.chords.json` (roman
#    numeral, extension, timing) and instead re-detected one triad per
#    downbeat-to-downbeat BAR from the rendered MIDI notes. Real chord
#    changes are frequently sub-bar (checked: "yes, and?" has ~4
#    chords/bar). Fixed: chord_metrics() now takes ground-truth timing via
#    load_chord_ground_truth() when a sidecar exists (i.e. always, for this
#    corpus), collapsing multiple real chord changes into one guessed bar
#    no longer happens. Root/quality are still re-derived from the actual
#    pitch content in each correctly-timed window (not the sidecar's own
#    `roman` label, which is written relative to the SONG's own mode -- a
#    different convention from chord_metrics()'s mode-agnostic
#    major-relative roman numerals; see data/chord_prior_2020s.json's
#    _meta for why hitmetrics uses that convention).
# 3. TRIAD_TEMPLATES only had plain major/minor triads. ~32% of the
#    corpus's real chords are 7th-or-richer (one song, "yes, and?", is
#    ENTIRELY i7/iv7/v7). Every one was collapsed to its nearest plain
#    triad, and worse, the un-modeled 7th tone was penalized as
#    "chromatic leakage" by the mismatch penalty, inflating
#    chromatic_chord_share for songs that were just using ordinary 7th
#    chords, not borrowed/chromatic harmony. Fixed: maj7/min7/dom7
#    templates added.
#    (Fixing 1-3 together surfaced a related issue: chord_metrics() was
#    blending EVERY non-drum instrument's pitch-class weight together,
#    letting melody notes vote on chord identity. With richer templates
#    that let melody notes coincidentally matching a 7th/9th hijack the
#    match. Fixed: chord_metrics() now prefers tracks literally named
#    "chords"/"bass" when present -- same "trust the name" pattern as
#    pick_melody_track()'s v6 fix.)
# 4. leap_anomaly_count counted EVERY leap >=5 semitones (a raw
#    occurrence count), contradicting both its own docstring ("the one
#    anomaly") and this project's founding thesis ("predictability x ONE
#    calibrated deviation") -- and diverging from compose_v4/5/6.py's own
#    extra_metrics(), which already scored it as a DISTINCT-size count
#    when hand-tuning compositions. Fixed: hitmetrics.py now also counts
#    distinct leap sizes, reunifying the two definitions. This also
#    eliminates the need for v5/v6's rate-normalization-and-projection
#    workaround (distinct-size counts saturate quickly and aren't nearly
#    as excerpt-length-sensitive as raw counts were) -- v7 uses direct
#    corpus p20/p80, no projection step.
# 3b. FOLLOW-UP DEFECT IN FIX 3, found while building the app's parity check
#    (scripts/verify_app_parity.py) and corrected here: adding the 7th-chord
#    templates made every triad tie EXACTLY with the 7th chords that contain
#    it. A D-minor triad {2,5,9} is a subset of Bb-major-7 {10,2,5,9}, and
#    since a template tone that is absent from the window cost nothing, both
#    scored identically -- the tie then broke on floating-point summation
#    order, labelling plain triads as 7th chords essentially at random (a
#    D-minor chord came out as "A#maj7", which shifted its roman numeral from
#    vi to IV and cascaded into all three harmony metrics). Fixed with
#    CHORD_TEMPLATE_MISSING_PENALTY (a template must account for its own
#    tones) plus CHORD_TONE_PRESENCE_FRACTION (a pitch class must carry a
#    non-negligible share of the window to count as sounding, so MIDI tick
#    quantisation leaking a neighbouring chord's tone in for a few
#    microseconds can't make a 7th look complete). The three harmony targets
#    below are re-derived from the same 22 songs under the corrected matcher;
#    with it, the app's known-by-construction chord labels and hitmetrics.py's
#    inferred ones agree 76/76 on a full generated song.
# 5. arch_score judged each phrase's shape from exactly 3 notes (first,
#    middle, last), so a real W/M-shaped phrase could score identically
#    to a smooth arch as long as those 3 points happened to align. Fixed:
#    each half's trend is now a least-squares slope over every note in
#    that half, not just its endpoints -- still a coarse two-segment view,
#    but reflects each half's actual net motion instead of 2 samples of it.
#
# ============================================================================
# STATISTIC USED: [p20, p80], same convention as v6 (n=22).
# ============================================================================
#
# Provenance tags used below:
#   literature        = published research (unchanged from targets_v4.py)
#   csv                = factual public metadata (unchanged from targets_v4.py)
#   corpus-hooktheory  = computed from the 22-song validated_midis corpus (n=22, [p20,p80])
#
# ----------------------------------------------------------------------------
# UNCHANGED FROM v6 (6 metrics) — same reasoning as v6's header: excerpts
# can't ground full-song tempo/duration/hook-structure, onset_density stayed
# out of migration scope, and drums remain literature/convention (Hooktheory
# has no drum data at all -- corpus_stats.py over validated_midis/ returns
# 0.0 for all 4 drum metrics, confirming there is nothing to recalibrate
# from; kept at v6's literature/convention values).
# ----------------------------------------------------------------------------

TARGETS = {
    # --- melody-shape: corpus-hooktheory, n=22, [p20, p80] ---
    "pct_stepwise_or_repeat":  (0.67, 0.77),   # corpus-hooktheory (n=22, p20/p80; unchanged from v6 -- not affected by the fixes above)
    "pct_repeated_notes":      (0.24, 0.43),   # corpus-hooktheory (n=22, p20/p80; unchanged from v6)
    "pitch_range_semitones":   (19, 28),       # corpus-hooktheory (n=22, p20/p80; unchanged from v6)
    "mean_abs_interval":       (1.83, 2.41),   # corpus-hooktheory (n=22, p20/p80; unchanged from v6)

    # arch_score: recomputed under the regression-slope algorithm (fix #5).
    # v6's 3-point version was (-0.12, 0.27); the more robust version finds
    # LESS net arching in the real corpus, not more -- the old endpoint-only
    # test was apparently overcounting shape-matches on noisy 3-point reads.
    "arch_score":              (-0.06, 0.18),  # corpus-hooktheory (n=22, p20/p80, regression-slope algorithm; v6 was -0.12-0.27 under the old 3-point algorithm -- NOT comparable, different metric definition)

    # leap_anomaly_count: recomputed under the distinct-leap-size definition
    # (fix #4). Direct corpus p20/p80 -- no rate-normalization/projection
    # needed (see header). v6's (29,67) was a raw-occurrence-count range
    # projected onto track_v5.mid's note count; NOT comparable, different
    # metric definition entirely.
    "leap_anomaly_count":      (4, 7),         # corpus-hooktheory (n=22, p20/p80, distinct-size definition; v6 was 29-67 under the old raw-count definition -- NOT comparable)

    # --- rhythm ---
    "syncopation_index":       (0.22, 0.35),   # corpus-hooktheory (n=22, p20/p80; unchanged from v6)
    "tempo_bpm":               (99, 122),      # csv (UNCHANGED, see header)
    "onset_density":           (1.5, 5.0),     # literature (UNCHANGED, see header)

    # --- harmony: corpus-hooktheory, n=22, [p20, p80], recomputed under
    # ground-truth chord timing + richer templates + chords-track-only
    # pitch weighting (fixes #1/#2/#3) and the empirical CHORD_PRIOR
    # (unchanged default since v6). All three numbers moved meaningfully --
    # this is the headline fix in this file: real per-chord-event timing
    # instead of one-guess-per-bar, on real 7th/9th-inclusive harmony
    # instead of triad-collapsed harmony. ---
    # CORRECTED after first commit -- see the "template superset" note in the
    # header. The originally-committed v7 harmony numbers (3.50-4.64, 4-8,
    # 0.00-0.80) were derived while the 7th-chord templates could tie with,
    # and beat, the plain triads they contain, so a share of the corpus's
    # chords were mislabelled. These are the same 22 songs re-measured once
    # chord_metrics() picked the simplest template that explains the window.
    "mean_chord_surprise":     (3.25, 4.31),   # corpus-hooktheory (n=22, p20/p80, ground-truth timing + empirical prior)
    "n_unique_chords":         (3, 6),         # corpus-hooktheory (n=22, p20/p80)
    "chromatic_chord_share":   (0.00, 0.79),   # corpus-hooktheory (n=22, p20/p80 -- still wide/low-confidence)

    # --- structure: UNCHANGED from v6, see header ---
    "time_to_first_hook_s":    (0.0, 15.0),    # literature (UNCHANGED)
    "hook_occurrences":        (3, 99),        # literature (UNCHANGED)
    "duration_s":              (150, 220),     # csv (UNCHANGED)

    # --- drums: literature/convention, UNCHANGED from v6. Hooktheory has no
    # drum data; corpus_stats.py over validated_midis/ confirms this
    # directly (all 4 drum metrics read 0.0 -- no drum tracks exist in the
    # corpus to calibrate from). See hitmetrics.py's drum_metrics()
    # docstring and README.md's "Known issues". ---
    "kicks_per_bar":           (2, 4),         # literature/convention
    "snare_backbeat_score":    (0.90, 1.0),    # literature/convention
    "hihat_regularity":        (0.85, 1.0),    # literature/convention
    "drum_syncopation_index":  (0.0, 0.15),    # literature/convention
}
