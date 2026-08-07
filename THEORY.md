# THEORY.md — the invariants

Music-theory rules this project must not violate, written precisely enough to be
tests. **Most of these already have tests** — the point of collecting them here
is that a session can check a proposed change against them without reading
`voice_leading.py`, and can tell a *hard invariant* from a *tuned weight*.

**Two categories, and the difference matters:**

- **HARD** — a violation is a bug. Correct value known a priori, not from corpus
  statistics. Never trade these off against a metric.
- **SOFT** — a weighted preference in a cost function, tuned against the corpus.
  Changing one is a legitimate design act, but it needs a `DECISIONS.md` entry
  and a canary run.

Every constant below is quoted from the code with its file. **If you change a
number in the code, change it here in the same commit** — a THEORY.md that
disagrees with the code is worse than none, because it will be trusted.

---

## 1. Melody validity (HARD — these are `constraint` metrics)

Source: `scripts/targets.py` `METRIC_ROLE`, `scripts/hitmetrics.py`.

| Rule | Value | Constant |
|---|---|---|
| Every melody note must be audible | `pct_articulate_notes == 1` | `ARTICULATE_DURATION_FLOOR_S = 0.06` (60 ms) |
| A monophonic line must not overlap itself | `mono_overlap_share == 0` | `MONO_OVERLAP_TOLERANCE_S = 0.01` (10 ms) |

These are **pass/fail and carry no weight**, deliberately. A metric that every
valid input satisfies would otherwise contribute its full weight
unconditionally — a "free point" that looks like evidence and is arithmetic.
The invariant *role == "scored" iff the metric carries a weight* is asserted in
CI (`tests/test_suite_integrity.py`).

Related: onsets within `MONO_ONSET_CLUSTER_S = 0.03` (30 ms) are treated as
simultaneous when reducing to a monophonic line.

## 2. Register bounds (HARD floors, SOFT centering)

Source: `scripts/voice_leading.py`.

| Rule | Value | Kind |
|---|---|---|
| Bass voice register | MIDI 36–60 (≈C2–C4) | HARD bound |
| Upper voices register | MIDI 48–84 (≈C3–C6) | HARD bound |
| Chord voices never below | MIDI 48 (C3), `CHORD_BASS_FLOOR` | SOFT, `W_BASS_FLOOR = 1.2`/semitone |
| Voicing mean pitch target | MIDI 60 (C4), `REGISTER_CENTER` | SOFT, `W_REGISTER_CENTER = 0.6`/semitone |
| Outside register bounds | — | SOFT, `W_REGISTER = 2.0`/semitone |

**Why register centering exists at all:** movement-minimisation has no preferred
absolute register — every voicing transposed down an octave costs the same. The
consequence was found in rendered audio: a whole progression collapsed to D2–D3
with thirds at ~82 Hz, inaudible on a phone speaker, while the *input* chords
were written at C4.

## 3. Low interval limits (SOFT, but do not weaken)

Bottom note of an interval must sit at or above the limit for its size. Adler,
*The Study of Orchestration*. Penalty is **proportional** to how far below the
limit the bottom note sits, at `W_LOW_INTERVAL = 3.0` per semitone — so the
boundary is continuous and there is no `<` vs `<=` cliff. Intervals of an octave
or wider are unpenalised.

| Interval | m2 | M2 | m3 | M3 | P4 | TT | P5 | m6 | M6 | m7 | M7 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Min bottom (MIDI) | 52 | 51 | 48 | 46 | 41 | 41 | 34 | 41 | 39 | 39 | 41 |

> History worth not repeating: this was once a single flat threshold (40) tested
> with a strict `<`, so a bass sitting *exactly* on the limit escaped the penalty
> entirely. Both defects are fixed; do not reintroduce a single-threshold version.

## 4. Voice leading (SOFT weights)

Source: `scripts/voice_leading.py`. These are the DP's cost terms.

| Term | Weight | Meaning |
|---|---|---|
| `W_MOVEMENT` | 1.0 | total voice movement — smoother is cheaper |
| `W_COMMON_TONE` | −0.6 | **reward** for a voice that doesn't move |
| `W_CROSSING` | 4.0 | voice crossing |
| `W_SPACING` | 2.0 | per semitone beyond `MAX_ADJACENT_GAP = 12` |
| `W_CLOSE` | 3.0 | close-position bias (`CLOSE_POSITION_MAX = 4`; **93.9% measured**) |
| `W_PARALLEL` | 5.0 | parallel perfect 5th/octave between **outer** voices |
| `W_PARALLEL_INNER` | 2.5 | …between any other pair |
| `W_LEADING_TONE` | 3.5 | leading tone that neither rises a semitone nor resolves |
| `W_LEADING_TONE_FRUSTRATED` | 1.0 | the frustrated leading tone, inner voice only |
| `W_CHORDAL_SEVENTH` | 3.0 | chordal 7th that does not fall by step |
| `W_MELODY_GAP` | 1.5 | top voice too close to / above the melody (`MELODY_GAP_MIN = 3`) |
| `W_MELODY_CLASH` | 6.0 | semitone clash against the sounding melody (`MELODY_CLASH_INTERVAL = 1`) |

No gap between adjacent voices may exceed an octave (`MAX_ADJACENT_GAP = 12`);
the bass-to-next-voice gap is exempt from the close-position rule, because a wide
bass gap is normal keyboard/guitar voicing.

`DOMINANT_ROOT_MOTION = 7` — previous root a perfect 5th above the current root.

**Audit finding, do not undo:** 5 of 6 voice pairs were unpoliced for parallels
before Phase 3.3. All six are policed now.

## 5. Harmony

- **Roman numerals encode quality by CASE.** `I` is major, `i` is minor. Quality
  is derived from the chord's own **third**, never from its root degree alone.
  Getting this wrong scored every diatonic minor chord at the unseen-transition
  floor — 11–20 bits per transition that looked like data. (`DECISIONS.md`, Phase 3.3)
- Diatonic sets: major `{I, ii, iii, IV, V, vi}`; minor `{i, ii, bIII, iv, v, V, bVI, bVII}`
  (`hitmetrics.py:98,106`).
- **35.7% of real corpus chord events are sevenths or extensions.** A generator
  emitting triads only is the single discriminator six of six listeners heard.
  (`DECISIONS.md` §13; ROADMAP Phase 6.3)
- Key profiles are Krumhansl-Schmuckler (`MAJOR_PROFILE`/`MINOR_PROFILE`).

## 6. Form

- A repeat is **not** a regeneration. The chorus is generated once and retimed,
  so repeats are note-identical **by construction**. Asserted by an AST guard,
  not by claim.
- The section *sequence* is convention, **not** corpus-derived, and the reason is
  measured: **0 of 30 corpus songs repeats any section label**, because Theorytab
  publishes one tab per distinct section. Section lengths, cadence landings,
  pickup and swing rates *are* corpus-derived. `python scripts/form.py --measure`
  prints the split.

## 7. Rhythm and grid

- `ARCH_SLOPE_EPS = 0.15` semitones/note — below this an arch half counts as flat.
- `STACCATO_LEGATO_RATIO = 0.5` — a note sounding under half the time to the next
  onset is staccato.
- Corpus durations are **quantised**, which is why the shortest-note tell
  survives (`DECISIONS.md` §13.12).
- Drum pitches are General MIDI: kick `{35,36}`, snare `{38,40}`, hi-hat `{42,44,46}`.
  `GHOST_VELOCITY_FRACTION = 0.55` of the track's loudest snare.

## 8. The canary rule (HARD process invariant)

This project's characteristic failure — named in `DECISIONS.md` §10.5, §12.10 and
§13.24 — is **a knob that improves the metric it aims at while degrading a
corpus-measured property it was not aiming at.**

> Before shipping any tuning knob, run the held-out canaries. If a canary moves
> past the **1.25× |z| bound**, revert. **Do not widen the bound.**

§13.24 is the worked example: pitch-class concentration hit its target (0.84 →
0.96 top-5 share) and shipped a regression in `pct_repeated_notes` (|z| 0.323 →
0.484) that nobody was watching. The canaries did their job and the knob was
reverted.

---

## Gaps — rules that are NOT yet stated precisely enough to test

Flagged honestly rather than invented:

1. **No global pitch range per instrument.** Register bounds exist per *voice
   role* (bass/upper), not per instrument.
2. **Meter is assumed 4/4 throughout the generator**, but the corpus contains
   other meters — `corpus_aligned.json` carries `meters` with `numBeats: 12,
   beatUnit: 3` on at least one section. What the generator does with a non-4/4
   corpus section is undocumented.
3. **No stated quantisation grid constant.** Durations are known to be quantised
   (§13.12) but the grid is not named in one place.
4. **No dynamics range rule.** There is no velocity data anywhere in this
   pipeline and structurally cannot be — Theorytab transcribes melody and chords
   only. Every drum and dynamics target is literature/convention, not corpus-derived.
   As of B-11 (`DECISIONS.md` §13.25) the 12 drum/velocity metrics are role
   **`aspirational`**, not `scored`: they keep their literature bands (in
   `targets.py`'s `ASPIRATIONAL` dict) but carry no `WEIGHTS` entry, so they are
   out of the composite. Making them live is Phase 8 (an expressive dynamics +
   arrangement layer); until then the bands are targets, not measurements.
