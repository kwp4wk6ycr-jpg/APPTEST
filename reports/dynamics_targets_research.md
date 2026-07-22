# Dynamics targets research (melody velocity / performed loudness)

Scope: MIDI-velocity targets for pop vocal MELODY dynamics only. Not chord
voicing (separate agent), not drums (already resolved in `targets_v7.py`
as literature/convention). Output: `scripts/targets_v8_dynamics.py`
(`DYNAMICS_TARGETS` dict, not integrated anywhere -- integration is a
later phase).

## Why this cannot be corpus-validated

The project's corpus is Hooktheory Theorytab transcriptions (n=22 songs;
see README "transcription problem: RESOLVED"). The Theorytab note JSON
schema is `{sd, octave, beat, duration, isRest}` -- there is no velocity
or dynamics field in the source data at all. Downstream,
`scripts/hookpad_to_midi.py` writes constant velocities per track
(melody=100, chords=70, bass=90) for every MIDI it renders, unconditional
on any transcription input, so even reading `validated_midis/*.mid`
directly would just recover those three hardcoded constants, not real
performed dynamics. This is the identical blocker `targets_v7.py`
documents for drums ("Hooktheory has no drum data at all... confirming
there is nothing to recalibrate from"). The resolution follows the same
precedent already established there: ship literature/convention targets,
tagged and weighted as lower-confidence, and leave them out of the
corpus-recalibration path entirely until (if ever) a velocity-bearing
corpus becomes available.

## What was found, by dimension

**1. Metrical accent hierarchy.** Best-grounded dimension. The KTH
performance-rule system (Friberg, Bresin & Sundberg, "Overview of the KTH
rule system for musical performance," 2006) and earlier work by Clarke
(1988) on generative performance quantify a modest loudness boost for
metrically strong positions -- on the order of a few percent of
intensity, not a large jump. Converted onto this project's velocity scale
(vocal baseline ~85-95, per `hookpad_to_midi.py`'s velocity=100
convention) that gives roughly a 3-8 velocity-unit downbeat-vs-weak-beat
delta. Tagged `literature` for the underlying percentage figures; the
velocity-unit conversion itself is an inference, called out inline.

**2. Phrase-level dynamic arc.** Well-documented qualitatively: phrases
follow an arch shape (crescendo toward an emphasis point, decrescendo
out), per the KTH phrase rule and Todd's melodic-phrase / expressive
timing-and-dynamics model (Todd, "A model of expressive timing in tonal
music," Music Perception, 1985, with a dynamics extension circa 1992).
Neither source gives one universal velocity-range number -- it's
performer/piece-dependent in the original research. The 8-20 velocity-unit
range and the ~50-90% phrase-arc-prevalence figure are
literature/convention estimates built on top of that qualitative model,
not numbers read directly off a source.

**3. Overall dynamic range, incl. verse/chorus delta.** Weakest citation
support of the four dimensions for a vocal-specific number. Used general
mixing/production convention (e.g., Izhaki, "Mixing Audio: Concepts,
Practices and Tools") for a plausible full-track working velocity range
(35-100) and spread (8-18 std dev), which reflects standard
DAW/sample-library practice rather than a study of vocal performance
specifically. For chorus-vs-verse: the "chorus is louder/denser" pattern
is a widely accepted pop-production convention, and adjacent large-scale
work (Serra et al., "Measuring the Evolution of Contemporary Western
Popular Music," Scientific Reports, 2012) documents rising loudness
trends across decades of pop but does not isolate an intra-song
verse-to-chorus delta. No source was found that measures this delta
directly; the 5-15 velocity-unit figure is a literature/convention
estimate, not a cited number.

**4. Final-chorus lift.** The convention itself (last chorus gets more
energy -- added harmonies, ad-libs, sometimes a key change) is
well-documented in commercial songwriting/production craft literature
(e.g., Jimmy Webb, "Tunesmith," and standard top-line/production guides
on the "lift"/outro-chorus convention), but every source describes it
qualitatively (more vocal layers, higher register, thicker arrangement)
-- none quantifies it as a specific loudness or velocity increment. This
is flagged in the code as the single weakest-grounded target in the
file: tagged plain `convention` rather than `literature/convention`,
explicitly called a rough placeholder, and should get the lowest
integration weight of anything in this set if/when a later phase wires
it in.

## Confidence summary

| Dimension | Confidence | Tag |
|---|---|---|
| Downbeat/weak-beat accent delta | Moderate — specific % from KTH rules, velocity conversion is inference | `literature` |
| Metrical accent consistency | Low-moderate — inferred from accent-rule literature | `literature/convention` |
| Phrase velocity arc range | Low-moderate — qualitative model has strong support, exact range does not | `literature/convention` |
| Phrase arc prevalence | Low — no cited prevalence figure | `literature/convention` |
| Full-track velocity range/std dev | Low — production convention, not vocal-specific research | `literature/convention` |
| Chorus vs verse delta | Low — convention is well-accepted, magnitude is not cited anywhere found | `literature/convention` |
| Final chorus lift magnitude | Lowest — convention itself is solid, magnitude is uncited anywhere | `convention` (placeholder) |

## Bottom line

Treat every target in `scripts/targets_v8_dynamics.py` as provisional,
same as `targets_v7.py`'s drum block: no corpus check is possible given
the Theorytab schema gap, so these numbers should carry lower scoring
weight than the corpus-recalibrated melody/harmony targets until a
velocity-bearing corpus (e.g. real MIDI performance capture, or a
Theorytab-adjacent source with dynamics) becomes available to validate
or replace them.
