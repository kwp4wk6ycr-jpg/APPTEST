# targets_v8_dynamics.py — MELODY DYNAMICS (MIDI velocity / performed
# loudness) targets for pop vocal melody. NOT chord voicing, NOT drums
# (drums already covered in targets_v7.py's literature/convention block).
#
# WHY LITERATURE-ONLY, NO CORPUS: this project's corpus (Hooktheory
# Theorytab transcriptions, n=22 songs -- see README "transcription
# problem: RESOLVED") has no velocity/dynamics data. Verified directly:
# the Theorytab note JSON schema is `{sd, octave, beat, duration,
# isRest}` -- no velocity field anywhere in the source data. Confirmed
# downstream too: scripts/hookpad_to_midi.py writes CONSTANT velocities
# for every corpus MIDI (melody=100, chords=70, bass=90, unconditional on
# any input data), so even re-deriving dynamics from validated_midis/
# would just recover those three constants, not real performed dynamics.
# This is the exact same blocker targets_v7.py's drum block describes
# ("Hooktheory has no drum data at all ... confirming there is nothing to
# recalibrate from") -- same resolution applies: literature/convention
# targets, explicitly lower-confidence, not corpus-validated, ready for a
# later phase to integrate and (if a velocity-bearing corpus ever shows
# up) recalibrate.
#
# PROVENANCE TAGS (matching targets_v7.py's existing vocabulary):
#   literature            = a specific number/range traceable to a cited
#                            published source (performance-cognition or
#                            production/mixing literature).
#   literature/convention = no single citable empirical number for this
#                            exact quantity; range reflects a documented
#                            production convention (DAW/MIDI practice,
#                            mixing-engineering guidance) and/or a
#                            reasonable inference from adjacent literature.
#                            Tag mirrors targets_v7.py's drum block usage
#                            of the identical string for the identical
#                            reason (no corpus, no direct empirical count).
#
# All targets are MIDI velocity units (0-127) or velocity-unit deltas,
# to match hookpad_to_midi.py's existing velocity convention. Ranges are
# [low, high] tuples, same style as targets_v7.py.
#
# STATUS: provisional / lower-confidence, same framing as targets_v7.py's
# drum block. Not integrated into TARGETS or hitmetrics.WEIGHTS by this
# file -- that is explicitly a later phase's job (see task scope).

DYNAMICS_TARGETS = {

    # --- 1. Metrical accent hierarchy -----------------------------------
    # How much louder are downbeats vs metrically weak beats in performed
    # (human-played/sung, not quantized) music. Grounded in the
    # generative/performance literature on metrical accent: Sundberg &
    # Verrillo (1980, "On the anatomy of the ritard") and, more directly,
    # the KTH performance rule system (Friberg, Bresin & Sundberg,
    # "Overview of the KTH rule system for musical performance", 2006)
    # quantify a "phrase arch"/"metrical accent" rule that adds roughly
    # +/- 3-6% to note intensity (loudness) for strong vs weak metrical
    # positions in a bar, consistent with earlier Clarke (1988) findings
    # that metrically strong tones in performed melodies average a few
    # percent louder than weak ones, not a large jump. Converted to MIDI
    # velocity units off a typical mid-velocity vocal baseline (~85-95):
    # a 3-6% loudness delta maps to roughly a 3-8 velocity-unit bump.
    # literature (specific % figures from Friberg et al.'s KTH rules;
    # the velocity-unit conversion itself is literature/convention).
    "downbeat_vs_weakbeat_velocity_delta": (3, 8),   # literature (KTH rules, converted to velocity units)

    # Related: strong-beat velocities should sit within a bounded band
    # above weak-beat velocities across the whole track, not an
    # unbounded/arbitrary spread -- convention derived from the above.
    "metrical_accent_consistency":  (0.6, 1.0),      # literature/convention (fraction of downbeats following the accent direction)

    # --- 2. Phrase-level dynamic arc ------------------------------------
    # Phrases in performed (sung or instrumentally performed) melody
    # conventionally follow an arch shape -- crescendo into the phrase's
    # emphasis point, decrescendo out -- documented as the "phrase arch"
    # / "final ritardando and diminuendo" performance rules in the KTH
    # rule system (Friberg et al. 2006) and earlier in Todd's "melodic
    # phrase model" (Todd, "A model of expressive timing in tonal music",
    # Music Perception, 1985 / 1992 follow-up on dynamics), which models
    # phrase loudness as a parabola peaking mid-to-late phrase. Neither
    # source gives a single universal velocity-range number (it scales
    # with piece and performer), so the range below is a
    # literature/convention estimate: a typical intra-phrase velocity
    # swing wide enough to be audible as a clear arc but not so wide it
    # reads as a dynamic-level change (mf->f) rather than expressive
    # shaping.
    "phrase_velocity_arc_range":    (8, 20),         # literature/convention (Todd phrase-arch model + KTH phrase rule, no single cited number)

    # Fraction of phrases in a melody that should show a
    # crescendo-then-decrescendo (or at least monotonic-then-release)
    # shape rather than flat/random velocity -- convention, not a cited
    # empirical proportion.
    "phrase_arc_prevalence":        (0.5, 0.9),      # literature/convention (inference from phrase-arch literature; no cited prevalence figure)

    # --- 3. Overall dynamic range ----------------------------------------
    # Typical full-track velocity spread for a pop vocal melody. Grounded
    # in general MIDI/production convention rather than a single
    # empirical study: mixing-engineering guidance (e.g. Izhaki,
    # "Mixing Audio: Concepts, Practices and Tools", routinely cited
    # convention of keeping programmed/performed velocity within a
    # musically usable ~40-90 velocity-unit working range, avoiding both
    # dead-flat quantized velocity and the full 1-127 extremes which read
    # as unnatural) and standard DAW/sample-library default vocal
    # velocity-range presets (typically low-to-mid-100s ceiling, rarely
    # using velocities below ~30 for a lead vocal melody). No published
    # empirical distribution of vocal-melody velocity specifically was
    # found; tagged literature/convention throughout this section.
    "melody_velocity_range_full_track": (35, 100),   # literature/convention (production/mixing convention, e.g. Izhaki)
    "melody_velocity_std_dev":          (8, 18),     # literature/convention (typical spread for expressively-varied, non-quantized velocity)

    # Chorus vs verse intensity: choruses are conventionally
    # louder/denser than verses -- widely documented as a structural
    #/arrangement convention in pop songwriting and production pedagogy
    # (e.g. Ashley Kahn/production-textbook treatments of pop form; also
    # consistent with loudness-arc findings in commercial pop analyzed
    # by Serra et al., "Measuring the Evolution of Contemporary Western
    # Popular Music", Scientific Reports 2012, which finds overall
    # loudness has trended up over decades but does not isolate a
    # verse-vs-chorus delta within a song). No study was found that
    # isolates an intra-song verse->chorus velocity delta specifically;
    # the number below is a literature/convention estimate scaled off
    # the accepted "chorus is the loud/energetic section" convention.
    "chorus_vs_verse_velocity_delta":   (5, 15),     # literature/convention (chorus-is-louder convention; no isolated cited delta found)

    # --- 4. Structural/arrangement dynamics: final-chorus lift ----------
    # The "final chorus lift" (last chorus repeat gets a boost -- new
    # backing vocals, extra layers, often a key change, generally
    # perceived/mixed as louder) is a well-documented ARRANGEMENT
    # convention in pop songwriting/production pedagogy (widely discussed
    # in commercial songwriting craft literature, e.g. Jimmy Webb,
    # "Tunesmith", and standard top-line/production guides on the "lift"
    # or "outro chorus" convention) but is not, to the extent this
    # research could find, quantified anywhere as a specific velocity or
    # dB number -- it is described qualitatively (more layers, higher
    # register, added harmony/ad-libs) rather than as a measured loudness
    # increment. Treat this figure as the WEAKEST-grounded target in this
    # file: a plausible-but-uncited estimate, not even
    # literature/convention in the stronger sense used above (no
    # convention document gives a number either) -- flagged distinctly.
    "final_chorus_velocity_lift":       (5, 12),     # convention (qualitative arrangement convention only; NO cited number for the magnitude -- weakest-grounded target in this file, treat as a rough placeholder)
}
