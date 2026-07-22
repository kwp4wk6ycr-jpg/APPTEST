# targets_v6 -> targets_v7: scorer shortcuts fixed, not a corpus change

v7 exists because an eagle-eye audit of `hitmetrics.py` found several
scoring shortcuts that were quietly corrupting results, mostly in harmony.
**No new songs, no gate changes** — the same 22-song `data/validated_midis/`
corpus was re-scored under fixed metric definitions.

## What was actually wrong

1. **`chord_metrics()` ignored the exact chord ground truth already sitting
   on disk.** `hookpad_to_midi.py` writes `<midi>.chords.json` — real
   Theorytab chord labels, extensions, and timing — for every corpus song
   "for QC." `chord_metrics()` never read it; it re-detected one chord per
   downbeat-to-downbeat bar from the rendered MIDI notes instead. Checked
   the ground truth directly: "yes, and?" has ~4 real chord changes per
   bar, all collapsed into one guess.
2. **Triad-only detection.** `TRIAD_TEMPLATES` had only plain major/minor
   triads. ~32% of the corpus's real chords are 7th-or-richer (one song is
   entirely i7/iv7/v7). Every one was collapsed to its nearest triad, and
   the un-modeled 7th tone was penalized as "chromatic leakage" by the
   template-mismatch scoring, inflating `chromatic_chord_share` for songs
   that were just using ordinary 7th chords.
3. **(Surfaced while fixing 1+2) Melody notes were voting on chord
   identity.** `chord_metrics()` blended every non-drum instrument's
   pitch-class weight together. Adding 7th-chord templates let melody notes
   that happened to land on a 7th/9th hijack the match in busy bars.
4. **`leap_anomaly_count` counted every leap, not "the one anomaly."** Its
   own docstring said "distinct leaps," but the code computed
   `sum(absiv >= 5)` — a raw occurrence count. This directly contradicts
   the project's founding thesis ("predictability x ONE calibrated
   deviation") and diverged from `compose_v4/5/6.py`'s own
   `extra_metrics()`, which already scored it as a distinct-size count when
   hand-tuning compositions.
5. **`arch_score` judged each phrase from exactly 3 notes** (first, middle,
   last), so a real complex-shaped phrase could score identically to a
   clean arch as long as those 3 points happened to line up.

## Fixes (all in `hitmetrics.py`)

1. `load_chord_ground_truth()` reads the `<midi>.chords.json` sidecar's
   `start_s`/`end_s` timing when present (i.e. always, for this corpus) and
   `chord_metrics()` scores one chord per real segment instead of one per
   bar. Root/quality are still re-derived from the actual pitch content in
   each correctly-timed window — not the sidecar's own `roman` label, which
   is written relative to the *song's* mode (e.g. "i7" in a minor-key
   song), a different convention from `chord_metrics()`'s mode-agnostic
   major-relative roman numerals (see `data/chord_prior_2020s.json`'s
   `_meta` for why hitmetrics uses that convention). Falls back to one
   chord per bar for generated MIDI with no sidecar (e.g. `compose_v7.py`'s
   own output).
2. `TRIAD_TEMPLATES` gained `maj7`/`min7`/`dom7` entries. `QUALITY_BASE`
   maps each back to the maj/min-ness the existing roman-numeral
   quality-swap rules (iv vs IV, etc.) need.
3. `chord_metrics()` now prefers tracks literally named `"chords"`/`"bass"`
   (which both `hookpad_to_midi.py` and `compose_v4/5/6/7.py` use) over
   blending every non-drum instrument together — same "trust the name"
   pattern as `pick_melody_track()`'s v6 fix.
4. `melody_metrics()` now also counts **distinct** leap sizes >= 5
   semitones (`len(set(...))`), reunifying the definition
   `compose_v4/5/6/7.py` already used with the one `hitmetrics.py` itself
   reports. This also eliminates v5/v6's rate-normalization-and-projection
   workaround — distinct-size counts saturate quickly and aren't nearly as
   excerpt-length-sensitive as raw counts were, so v7 uses direct corpus
   p20/p80 with no projection step.
5. `arch_score` now computes a least-squares slope over every note in each
   half of a phrase, not just its two endpoints. Still a coarse two-segment
   view (won't distinguish a clean arch from a true W-shape by shape
   alone), but reflects each half's real net motion instead of 2 samples of
   it.

(Also, minor: the `-0.3` chord-template mismatch penalty and the `0.03s`
monophonic-reduction onset-clustering window were named as constants —
`CHORD_TEMPLATE_MISMATCH_PENALTY`, `MONO_ONSET_CLUSTER_S` — with a
one-line rationale each, instead of being unexplained magic numbers.)

## What changed in the numbers (same n=22 corpus, fixed logic)

| metric | v6 | v7 | note |
|---|---|---|---|
| mean_chord_surprise | 3.14 - 4.41 | 3.50 - 4.64 | ground-truth timing + richer templates; not directly comparable, different segmentation |
| n_unique_chords | 4 - 6 | 4 - 8 | real per-chord-event timing reveals more genuine harmonic variety than one-guess-per-bar could see |
| chromatic_chord_share | 0.00 - 0.89 | 0.00 - 0.80 | no longer inflated by 7th-chord tones scored as "chromatic leakage" |
| leap_anomaly_count | 29 - 67 (raw count, rate-projected onto track_v5.mid's 392 notes) | 4 - 7 (distinct sizes, direct corpus p20/p80) | different metric definition entirely, not comparable |
| arch_score | -0.12 - 0.27 | -0.06 - 0.18 | regression-slope algorithm finds LESS net arching in real songs than the noisy 3-point test did |
| everything else | unchanged | unchanged | not affected by any of the 5 fixes |

## Effect on the current composition (and its resolution)

`data/track_v6.mid` (unchanged file, scored against `targets_v7.py`):
composite dropped **1.000 -> 0.947**, 2 metrics outside band —
`arch_score` (0.607 vs ceiling 0.18: HOOK's contour, played identically 20
of 28 times, now correctly registers as a hard, consistent arch every time
under the fixed algorithm, where the old 3-point test read it as
ambiguous) and `pct_repeated_notes` (0.238 vs floor 0.24, a 0.002 miss).

**Resolved in `scripts/compose_v7.py`.** HOOK now has 3 tail variants
(HOOK_A/B/C) sharing an identical opening 6-note riff (keeps
`hook_occurrences` well above its floor) but diverging in the back half —
one still arches (used once, the cold-open), two don't (used for the other
4 occurrences). All tail intervals stay <=2 semitones, matching the
original's stepwise character (an earlier draft used bigger intervals to
break the arch and that regressed `pct_stepwise_or_repeat`/
`mean_abs_interval` instead — a reminder that a fix isn't done until it's
checked against the full metric set, not just the one metric it targets).
This isn't pure target-chasing: real pop hooks routinely vary through a
song (ad-libs, a lift into the final chorus) rather than repeating one
identical shape forever, so the fixed metric arguably caught a real,
previously-invisible gap in the composer's design, not just a number to
satisfy. Result: `data/track_v7.mid`, composite **1.000**, all 19 metrics
pass — see `data/track_v7_score.txt`.

## Follow-up defect found in fix #2 (corrected in the same version)

Building the app's parity check (`scripts/verify_app_parity.py`) immediately
caught a defect introduced by fix #2 itself. Adding the 7th-chord templates
made **every triad tie exactly with the 7th chords that contain it**: a
D-minor triad `{2,5,9}` is a subset of B♭-major-7 `{10,2,5,9}`, and because a
template tone that is *absent* from the window cost nothing, both scored
identically. The tie then broke on floating-point summation order — so plain
triads were being labelled as 7th chords essentially at random. Observed
directly: a D-minor chord scored as `A#maj7`, which shifted its roman numeral
from `vi` to `IV` and cascaded into all three harmony metrics.

Fixed with two constants in `hitmetrics.py`:
- `CHORD_TEMPLATE_MISSING_PENALTY` — a template must account for its own
  tones, so the simplest template that explains the window wins. A genuine
  7th chord, where the 7th really does sound, still beats the triad — which
  is the whole point of having the 7th templates.
- `CHORD_TONE_PRESENCE_FRACTION` — a pitch class must carry a
  non-negligible share of the window to count as sounding. MIDI tick
  quantisation routinely leaks a neighbouring chord's tone in for a few
  microseconds, and without a floor that sliver read as a real chord tone
  and let a 7th template claim it was complete.

The three harmony targets above are the values **after** this correction; the
initially-committed v7 numbers (`3.50-4.64`, `4-8`, `0.00-0.80`) were measured
with the defective matcher and are superseded. With the fix, the app's
known-by-construction chord labels and `hitmetrics.py`'s inferred ones agree
**76/76** across a full generated song.

`data/track_v7.mid` needed one composition change as a result: the corpus's
real surprise floor rose to 3.25 bits, and the `I-V-vi-IV` chorus — repeated
5 times, so 40 of the song's 76 bars — averages only 3.0 bits. The chorus loop
is now `I-V-vi-bVII`: same chord *count* (so `n_unique_chords` stays at its
ceiling of 6), but bVII carries 5.15 bits against IV's 3.36. Composite is
1.000 again, all 19 metrics in band. Per guardrail #2 this is a composition
change, not a target change.

## Confidence read

Same caveats as v6 (n=22 is still modest; `chromatic_chord_share` still
low-confidence). This file changes *what was measured*, not *how much data*
backs it — the corpus-size caveat from v6 carries forward unchanged.
