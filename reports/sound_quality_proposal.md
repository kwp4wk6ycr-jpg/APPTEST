# Making Hit Lab *sound good*: a solution proposal

*From two seats at once — a music-theory expert (what notes, when) and a
mixing/audio engineer (how those notes are rendered). Written 2026-07-23,
after diagnosing the generator (see the sound-quality diagnostic). Grounded in
the actual code paths in `app/hit-lab.template.html`, not generic advice.*

---

## 0. The core insight: these are two separate problems

"Doesn't sound good" is really two failures stacked on top of each other, and
they have to be fixed independently because they live in different parts of the
pipeline:

1. **Composition** — *which* notes are chosen. Today the melody is a random walk
   in scale-degree space that never looks at the chord underneath it. Measured:
   strong-beat chord-tone rate **0.425**, indistinguishable from the 0.429 you'd
   get by rolling dice. This is a music-theory problem.
2. **Production** — *how* those notes are turned into audio. Today every voice is
   a single bare oscillator (triangle lead, triangle pad, **square-wave** "snare"
   and "hi-hat", sine kick), no filter, no envelope shaping beyond a blip, no
   reverb, no compression, no stereo, perfectly quantized timing. Even a
   *perfect* melody would sound like a 1983 ringtone through this chain. This is
   an audio-engineering problem.

Fixing only one leaves the other audible. The good news: they're orthogonal, so
they can ship as two independent workstreams and each improves things on its own.
Composition also improves the **exported MIDI** (which a DAW renders with real
instruments); production improves the **in-app playback**.

---

## PART A — Composition (the music-theory seat)

The governing principle a theorist would insist on: **a melody is a structural
line of chord tones on the strong beats, decorated by non-chord tones that
resolve.** Almost everything below is a corollary of that one sentence. The v9
analysis layer already *describes* all of this (nct_classify, norm_model,
reduction, rhythm_analysis) — the proposal is to make it *generative*, and to
make it run in the **default path**, not only when a MIDI is imported.

### A1. Chord-tone-first melodic skeleton (the single biggest win)

Replace the harmony-blind walk in `buildPhrase` with a two-tier construction:

- **Structural tones** on metrically strong positions (beat 1, and beat 3 to a
  lesser degree) are drawn from the *sounding chord's* tones — root / 3rd / 5th
  (/ 7th when the chord is a 7th). The chord is already in scope at note-choice
  time in `generate` (`loop[(r*2+Math.floor(n.beat/4))%loop.length]`); we just
  aren't using it. Choose the structural tone by **voice-leading**: nearest
  chord tone to the previous structural tone, so the skeleton moves mostly by
  step and small leaps — the line a listener actually hums.
- **Embellishing tones** on weak positions fill the gap between structural tones
  (passing tones if the gap is a 3rd, neighbor tones if it's a repeat), and are
  *required to resolve* into the next structural tone. This is the NCT grammar in
  A2.

Expected effect: strong-beat chord-tone rate moves from ~0.43 to ~0.85+, which is
the difference between "aimless" and "in the song." Frame the control as a
**"harmonic strictness" knob** (0…1): at 0 it's the legacy random walk
(preserves the regression baseline and gives an A/B), at 1 it's strict
chord-tone-on-beat. Default ~0.7.

### A2. A generative non-chord-tone grammar

The v9 `nct_classify` taxonomy (passing / neighbor / appoggiatura / suspension /
anticipation / escape) is currently analysis-only. Invert it into a small set of
generation rules with **obligatory resolution**:

- Passing/neighbor tones approached and left by step.
- Suspensions: hold a chord tone across a chord change, resolve *down by step* on
  the next weak beat — the classic source of "tension that pays off."
- Appoggiatura: leap *in* to an accented NCT, resolve by step — pop melody's
  favorite expressive device, and today it's impossible because nothing lands
  NCTs on purpose.

The point isn't to eliminate dissonance — it's to make every dissonance
*intentional and resolved*, which is exactly what the ear reads as "musical."

### A3. Rhythm and meter (durations, not just onsets)

Two concrete defects:

- **Every note is a fixed 0.3 s.** No long notes, no short notes, no phrasing.
  Fix: derive duration from **metric weight and function** — structural tones on
  strong beats get longer values (quarter/half), passing tones get eighths/
  sixteenths, phrase-final notes get held. Durations must be **beat-relative**
  (currently 0.3 s is absolute seconds, so it doesn't even track tempo).
- **No rests.** Melodies breathe between phrases; silence is phrasing. Insert
  rests at phrase boundaries (the reduction module already finds them).

Layer in the v9 `rhythm_analysis` templates (tresillo 3+3+2, backbeat anticipation)
as **onset generators** for the strong-beat grid — the mechanism T5 built is
ready; it just needs to drive the default rhythm, not only the imported-riff path.

### A4. Phrase architecture and cadence

Right now phrases are interchangeable 11-note blobs reused verbatim across
sections. Add the structure a theorist hears as "a tune":

- **Antecedent / consequent** (question/answer): the first phrase ends
  unresolved (on 2̂/5̂/7̂ — a half cadence feel), the answering phrase ends
  resolved (on 1̂/3̂ over I — authentic). Today phrase endings are wherever the
  walk happens to stop.
- **Cadential targeting**: force the final structural tone of a section onto a
  strong chord tone of the final chord. This alone removes the "it just stopped"
  ending.
- **Tension arc across the form**: verse lower/narrower, pre-chorus climbing,
  chorus higher with the hook's signature leap landing on a chord tone. The
  section roles already exist; give each a register/tension target.

### A5. Register and contour discipline

The random walk has **no restoring force**, so hooks sprawl across 22–41
semitones (3+ octaves — unsingable). Add:

- A **tessitura band** per role (hooks ~an octave, verses narrower), with a gentle
  pull back toward center when the line drifts out.
- **Gap-fill / post-skip reversal** (Narmour): after a leap, bias the next motion
  stepwise in the opposite direction. This is *the* contour principle behind
  singable melodies and it's cheap to implement in the step chooser.

### A6. Lock it in at the fitness function

Generation improvements are worthless if the search un-selects them. `analyze`
currently scores ~19 global aggregates and **not one measures melody-harmony
fit.** Add two terms (as clearly separated components, matching the project's
existing "never fold into composite" discipline, then optionally into the
weighted objective):

- **Consonance term**: fraction of strong-beat notes that are chord tones (target
  high), plus fraction of NCTs that resolve by step (target high).
- **Cadence term**: did each section end on a chord tone of its final chord.

Without these, the optimizer keeps steering toward whatever the aggregates
reward and the new melodies get thrown away.

---

## PART B — Production (the audio-engineering seat)

The composition fixes make the **exported MIDI** good. The in-app *playback*
needs a real signal chain. Today it's `oscillator → gain → master → speakers`
per note — additive beeps, mono, dry. Here's the chain I'd build, in order of
audible payoff.

### B1. Real drum synthesis (biggest, cheapest realism win)

The current "snare" is a 190 Hz **square wave** and the "hi-hat" a 1150 Hz square
wave — pitched blips, not drums. Drums are noise. Fix with Web Audio primitives
(no samples needed):

- **Kick**: sine with a fast **pitch envelope** (≈120 Hz → 45 Hz over 60 ms) +
  amplitude decay. Gives the "thump" the current flat 52 Hz sine lacks.
- **Snare**: a burst of **white noise** (a `BufferSource` of random samples)
  through a bandpass ~1.8 kHz, plus a short tonal body ~180 Hz, fast decay.
- **Hat**: white noise through a **highpass** ~8 kHz, very fast decay; closed vs
  open by decay length.

This one change moves the groove from "chiptune" to "produced" more than anything
else on the list.

### B2. Instrument voices: subtractive, not a single oscillator

Replace the lone `triangle` osc per note with a small subtractive voice:

- **Lead**: 2–3 detuned oscillators (saw/triangle, ±5–8 cents) through a
  **lowpass filter with its own envelope** (filter opens on attack, closes on
  decay) → movement and body instead of a static blip. A touch of a second
  oscillator an octave down for weight.
- **Pad/chords**: detuned saws through a gentler lowpass, slow attack, so the
  harmonic bed *sustains* under the lead instead of re-triggering as blips. The
  code comment already notes the chords are barely audible — a proper pad fixes
  that at the source.

### B3. Articulation: a real ADSR, fed by real durations

Every note today is attack→exponential-decay with no sustain, clamped to a 0.12 s
floor. Give voices a proper **ADSR** (attack, decay, **sustain level**, release)
so held notes actually hold and short notes stay short — but this only matters
*after* A3 gives notes varied, beat-relative durations. B3 and A3 are a pair.

### B4. Master bus: glue, space, tone

Insert a real master chain between the voices and `destination`:

- **Bus compression / soft-clip limiter** (`DynamicsCompressorNode` or a
  WaveShaper soft-clip) — glues the mix and lets it be *louder* without the
  hand-tuned "keep peak under 0.43" tiptoeing that's in the code now.
- **Reverb send** — a `ConvolverNode` with a short synthesized impulse (or a
  simple feedback-delay network) on an aux send. Dry mono is the "cheap" tell;
  even 8–12% wet transforms it.
- **A high-pass ~30–40 Hz** to clear sub mud, and a gentle high-shelf for air.
- **Stereo**: pan the pad slightly wide, keep lead/kick centered
  (`StereoPannerNode`). Instant "it's a record, not a beeper."

### B5. Humanization (kills the robotic tell)

Timing is currently sample-accurate to the grid and velocities are deterministic.
Add small **micro-timing jitter** (±5–15 ms, drums tighter than melody) and
**velocity jitter** so the performance breathes. Cheap, high perceptual payoff,
and it must be *seeded* so results stay reproducible (the project's determinism
rule).

### B6. Carry the fidelity into the MIDI export

Make sure the improved **durations and velocities** (A3) are what
`downloadBytes`/`dlJson` write, so a user importing the MIDI into a DAW hears the
musical rhythm, not fixed 0.3 s blocks. The export path already writes per-note
`dur`/`vel`; it just needs the composition fixes upstream.

---

## How this fits the codebase (and the hard invariant)

- **Extension points already exist.** Melody choice is centralized in
  `buildPhrase` / the render loop in `generate`; scoring in `analyze` /
  `melodyMetrics`; playback in the `tone()` closure under `$("play").onclick`.
  The v9 modules (`nct_classify`, `rhythm_analysis`, `reduction`) already compute
  the theory objects Part A needs — this is mostly *wiring analysis into
  generation*, not new research.
- **The regression invariant changes on purpose.** This project pins a
  byte-identical golden reference (`composite === 0.9446082700421942`) at all
  blend knobs = 0. Part A intentionally revises the *stock baseline*, so that
  number will move. Recommended: expose a **"harmonic strictness" knob** whose
  `0` position is the exact legacy walk — then the invariant still holds at
  strictness 0 (regression test intact), and we **re-baseline** a new golden
  reference at the default strictness. Same pattern for production: a
  **"studio" / "raw" playback toggle** so the old chain remains for A/B and the
  invariant.
- **Determinism is preserved** — every stochastic addition (humanization, NCT
  choice) draws from the existing seeded RNG.
- **This does not conflict with the v9 theory engine.** It sits *underneath* it:
  the theory nudges would then perturb a musically-grounded melody instead of a
  random one, so imported-riff mode improves for free.

---

## Phasing (impact ÷ effort)

| Phase | Work | Effort | Audible payoff |
|---|---|---|---|
| **1** | A1 chord-tone skeleton + A6 consonance fitness term | M | **Huge** — fixes "aimless/off" |
| **2** | B1 real drums + B4 master bus (compressor + reverb) | S–M | **Huge** — "chiptune → produced" |
| **3** | A3 rhythmic durations + A4 cadences | M | High — "musical phrasing, real endings" |
| **4** | B2 subtractive voices + B3 ADSR | M | High — timbral richness |
| **5** | A2 NCT grammar + A5 register/contour + B5 humanization | M | Polish — the last 15% |

Phases 1 and 2 are independent and could run in parallel; either one alone is a
step-change. I'd do **Phase 1 first** (it also fixes exported MIDI and is the
root of the "sounds wrong" complaint), then Phase 2 for the in-app wow.

## How we prove it worked

- **Objective (composition):** re-run the same measurement from the diagnostic —
  strong-beat chord-tone rate should climb from ~0.42 to ~0.85+, NCT-resolution
  rate high, section-final cadence rate ~1.0, pitch range back inside target.
- **Objective (regression):** golden reference holds byte-identical at strictness
  0 / raw playback; new golden reference pinned at defaults.
- **Subjective:** an A/B in-app toggle (old vs new) on the same seed, so the
  improvement is directly auditionable rather than asserted.
