# Syncopation investigation — why the target band and the Billboard holdout were disjoint

**Date:** 2026-07-24
**Scope:** `scripts/hitmetrics.py`, `scripts/sheetsage_to_midi.py`, `tests/test_syncopation.py`
**Status:** resolved — root cause found, fixed, and covered by regression tests.

---

## 1. Verdict

**It was a converter bug, not an era difference, and not (primarily) a metric bug.**

The disjunction was manufactured almost entirely by `scripts/sheetsage_to_midi.py`, which
wrote every one of the 141 Billboard MIDIs with a **hardcoded 120 BPM tempo map** while
placing the notes at the song's **real** recording seconds, and which **kept each excerpt's
absolute offset inside the source recording** (median 44.0 s of leading silence) instead of
rebasing it to zero. Together those two defects put `hitmetrics.py`'s 16th-note grid at the
wrong *rate* and the wrong *phase*, so the LHL weight template was read against essentially
arbitrary metrical positions.

The decisive evidence is that the "finding" can be **manufactured from the calibration corpus
itself**: take the n=22 Theorytab MIDIs — known-good, correctly timed — rewrite only their
tempo map to a flat 120 BPM, change no note, and their syncopation distribution moves from
`p20=0.208 / med=0.242 / p80=0.344` to `p20=0.507 / med=0.569 / p80=0.686`. That is a paired
median shift of **+0.311**, and the result is statistically indistinguishable from the
"holdout" distribution that prompted this investigation (`p20=0.44 / med=0.55 / p80=0.66`).
The 141 Billboard songs never were more syncopated. They were measured on a broken clock.

When both corpora are measured correctly, the medians are **0.225 (n=22)** and
**0.156 (n=141)** — overlapping distributions, with the holdout very slightly *less*
syncopated, the opposite of the reported direction (Mann–Whitney p = 0.031, small effect).

A secondary, genuine bug also surfaced: `hitmetrics.py` quantised onsets on a single median
seconds-per-beat and assumed `get_beats()[0]` was a downbeat. That was harmless on the
existing single-tempo corpus MIDIs (verified: **exact no-op on all 22**) but made the metric
unable to read the multi-tempo/rubato files the fixed converter now produces. It is fixed.

A third bug, in a file this task does **not** own, is documented in §7 and is still open.

---

## 2. The claim under test

| | target band | holdout p20 | holdout median | holdout p80 | % of holdout in band |
|---|---|---|---|---|---|
| as reported | 0.22 – 0.35 | 0.44 | 0.55 | 0.66 | 4 % |

`syncopation_index` is the highest-weighted metric in the composite (0.094). Every other
melody metric was centred correctly across the two corpora and merely too narrow;
syncopation was the sole systematic offset, with the target's p80 sitting below the
holdout's p20.

---

## 3. Method: an appeal to a ground truth that has no clock

Both corpora ultimately derive from Hooktheory annotations in which **note onsets are given
in beats, not seconds**, on a clean 16th grid, with beat 0 (SheetSage) / beat 1 (Hookpad)
being a downbeat. Verified across the corpus: all 137 resolvable SheetSage entries have
consecutive integer refined-alignment beats starting at 0 with monotonic times, all are 4/4,
and 99.9 % of melody onsets land on exact 16th subdivisions.

That means the *correct* syncopation value can be computed **directly in beat space** — the
identical LHL algorithm, fed integer 16th positions straight from the annotation, never
touching seconds, tempo, or MIDI. This is the reference every experiment below is scored
against. It removes all timing ambiguity and makes the question decidable rather than a
matter of argument.

---

## 4. Experiment E0 — beat-space truth

| corpus | p20 | median | p80 |
|---|---|---|---|
| Hookpad n=22 (calibration) | 0.162 | 0.225 | 0.290 |
| SheetSage n=137 (holdout) | 0.072 | 0.156 | 0.316 |

**The two distributions overlap heavily and the holdout is not more syncopated.**
The reported 0.22-vs-0.55 gap does not exist in the underlying music. It is an artefact of
how one of the two corpora was rendered to MIDI.

---

## 5. Experiment E1 — manufacturing the "finding" from known-good music

Take the Hookpad corpus, rewrite **only** the MIDI tempo map to a flat 120 BPM, leave every
note's absolute time untouched, re-measure:

| | p20 | median | p80 |
|---|---|---|---|
| true tempo map | 0.208 | 0.242 | 0.344 |
| forced 120 BPM | 0.507 | 0.569 | 0.686 |
| **paired delta** | | **+0.311 (median), +0.316 (mean)** | |

The forced-120 distribution reproduces the holdout's reported `0.44 / 0.55 / 0.66` to within
noise. This independently replicates the statistical-rigor agent's +0.32 finding, and it is
larger than the entire disjunction under investigation. A hardcoded 120 BPM tempo map is
sufficient, on its own, to produce the whole effect.

---

## 6. Experiment E2 — which defect, and do they interact?

SheetSage melodies re-rendered four ways from the same annotations, scored against
beat-space truth (`mean |error|`, n=137):

| tempo map | time origin | p20 | median | p80 | mean err |
|---|---|---|---|---|---|
| flat 120 | absolute (**as shipped**) | 0.428 | 0.546 | 0.625 | 0.343 |
| flat 120 | rebased to 0 | 0.427 | 0.527 | 0.625 | 0.322 |
| real | absolute | 0.269 | 0.500 | 0.668 | 0.313 |
| real | rebased (**fixed**) | 0.072 | 0.156 | 0.316 | **0.000** |

**The two defects are not additive — they interact.** Fixing either alone barely moves the
median (0.546 → 0.527, or → 0.500). Only fixing both recovers the truth, and then it does so
*exactly*. This is the expected signature of a grid error: a 16th grid is wrong if either its
rate or its phase is wrong, so correcting one while the other is still broken buys almost
nothing. It also means any earlier partial fix would have looked like it "didn't help" and
could easily have been mistaken for evidence of a real era difference.

Corroborating detail (matches the coordinator's independent finding): shipped SheetSage MIDIs
carry **median 44.0 s** of leading silence (p90 106 s, max 190 s); after the fix, median 0.000 s.
Shipped `tempo_bpm` was **120.0 for all 141 songs**; it is now `p20=90 / med=107 / p80=140`
(range 55–190), i.e. real tempi.

---

## 7. Root causes

**(a) `scripts/sheetsage_to_midi.py` — flat 120 BPM tempo map.** *(fixed — owned)*
`PrettyMIDI(initial_tempo=120)` while note seconds came from `alignment.refined`, which
encodes real tempo including rubato. Only 5.8 % of the corpus is actually near 120 BPM
(real beat length: median 0.56 s, range 0.32–1.09 s). `get_beats()` therefore reported a beat
every 0.5 s regardless of the music.

**(b) `scripts/sheetsage_to_midi.py` — absolute recording times.** *(fixed — owned)*
An excerpt lifted from 80.9 s into "Hello" started at t = 80.9 s in the MIDI, so beat 0 did
not coincide with `get_beats()[0]` and the bar phase was arbitrary. This also corrupted
`duration_s` and `onset_density`, which counted the leading silence as song content.

**(c) `scripts/hitmetrics.py` — median-beat grid, downbeat assumed at `beats[0]`.** *(fixed — owned)*
`round((t - beats[0]) / median_beat_len)` collapses all tempo change to one average and
assumes the grid starts on a downbeat. Harmless on single-tempo corpus files (exact no-op on
all 22), but it cannot read a rubato/multi-tempo file, which is exactly what the corrected
converter now emits.

**(d) `scripts/hookpad_to_midi.py` — writes only the FIRST section's tempo. *(NOT OWNED — STILL OPEN)***
This file is owned by another agent and was **not** modified. It concatenates sections using
correct per-section tempi to compute note seconds, but writes a single
`initial_tempo=_first_tempo(paths[0])` into the MIDI. For the 8 of 22 songs whose sections
differ in tempo, the file's own tempo map contradicts its note times — the same class of bug
as (a), milder only because the tempo differences are small (e.g. 149 vs 150 BPM) and merely
accumulate:

| song | beat-space truth | MIDI-derived | inflation |
|---|---|---|---|
| rose-bruno-mars / apt | 0.176 | 0.479 | **+0.303** |
| teddy-swims / lose-control | 0.118 | 0.333 | +0.216 |
| dua-lipa / training-season | 0.143 | 0.341 | +0.198 |
| chappell-roan / pink-pony-club | 0.158 | 0.327 | +0.169 |
| huntr-x / golden | 0.306 | 0.412 | +0.105 |
| shaboozey / a-bar-song-tipsy | 0.190 | 0.276 | +0.086 |
| noah-kahan / stick-season | 0.464 | 0.475 | +0.011 |
| olivia-rodrigo / vampire | 0.277 | 0.227 | −0.050 |

The other 14 songs are single-tempo and measure **exactly** correct. This cannot be repaired
from `hitmetrics.py`: once a file claims one constant tempo, the information needed to
recover the true grid is gone. **Recommended patch** (for the owning agent): build the tempo
map from the concatenated per-section timeline instead of `initial_tempo=` alone — i.e. the
same `_tick_scales` technique now used in `sheetsage_to_midi.apply_tempo_map()`.

**Consequence: the shipped 0.22–0.35 band is itself inflated** by (d). Rederived from
beat-space truth, the n=22 band is **[0.162, 0.290]**.

---

## 8. What changed

### `scripts/sheetsage_to_midi.py`
- **:27–65** — new `TIMING CONTRACT` docstring block stating the self-consistency requirement
  and both original violations.
- **:144** `MIDI_RESOLUTION = 480` — finer ticks; keeps grid quantization error ~1e-5 s.
- **:148 `beat_grid(entry)`** — exposes the alignment knots (same refined→user→120 fallback
  chain as `make_beat_to_seconds`) so the tempo map can be built from the same data the note
  times come from.
- **:173 `annotated_meter(entry)`** — reads `beats_per_bar`/`beat_unit`; written as a MIDI
  time signature (all 137 are 4/4, but it is no longer assumed).
- **:186 `apply_tempo_map(...)`** — installs a real multi-tempo map via `_tick_scales`
  (pretty_midi exposes no public API for this), one tempo event per annotated beat, so
  rubato is preserved rather than averaged away. Extends past the last knot so extrapolated
  offsets still map to sane ticks.
- **:248 `convert_entry(...)`** — extends the grid backwards by whole **bars** if anything
  precedes beat 0 (never a partial bar: that would rotate bar phase and reintroduce the very
  defect being fixed), rebases the time origin so beat 0 sits at t = 0, and writes the time
  signature + tempo map.

Round-trip verified across all 137 entries: reconstructed `get_beats()` matches the
annotation grid to **max 4.6e-5 s**, note starts to **max 4.6e-5 s**, first downbeat at
exactly 0.0.

### `scripts/hitmetrics.py`
- **:306 `_round_half_up(x)`** — new. Python's `round()` is round-half-to-even, JavaScript's
  `Math.round` is round-half-up; an onset exactly on a half-16th boundary bucketed
  differently in the two engines. The old code agreed with the JS port only because its
  particular float expression happened to land a hair above .5 — luck, not parity. Now
  deterministic.
- **:320 `_sixteenth_positions(pm, onset_times)`** — new; extracted grid logic. Interpolates
  each onset against the **actual** `get_beats()` intervals (with linear **extrapolation**
  past either end — `get_beats()` stops at `get_end_time()`, so trailing onsets routinely sit
  past `beats[-1]` and must not be clamped), and phase-locks position 0 to a real
  `get_downbeats()` downbeat. Positions stay **absolute** along the timeline, `% 16` applied
  only in the weight lookup — matching the original semantics.
  - Degenerate-grid fallback: a clip shorter than one beat yields <2 beats and no intervals;
    it now falls back to a uniform tempo-map grid. The old `len(beats) < 3` guard silently
    reported **zero** syncopation for any such clip. The fallback is also exactly what the
    JS port does, improving parity.
- **:397 `_syncopation_from_onsets(...)`** — now just the LHL event count over those positions.

### `tests/test_syncopation.py` *(new, 9 tests)*
Hand-derived LHL values on controlled patterns; grid-recovery; **tempo invariance** (the same
pattern at 90/120/150 BPM must score identically — the property the old median grid violated);
and converter self-consistency (real tempo written, origin zeroed, and end-to-end agreement
with beat-space truth at a non-120 tempo with a nonzero recording offset).

---

## 9. Corrected numbers

**Metric change is a no-op on the calibration corpus** — 22/22 songs identical,
max |delta| = 0.0000. The `hitmetrics.py` rewrite is fully backward-compatible on
single-tempo, downbeat-at-zero MIDI; all correction on the holdout comes from the converter.

| corpus / build | p20 | median | p80 | % in 0.22–0.35 |
|---|---|---|---|---|
| SheetSage — as shipped | 0.429 | 0.544 | 0.625 | 6.4 % |
| SheetSage — **fixed converter + metric** | 0.069 | 0.156 | 0.317 | 15.6 % |
| SheetSage — beat-space truth | 0.072 | 0.156 | 0.316 | — |
| Hookpad n=22 — before and after (identical) | 0.217 | 0.259 | 0.352 | 40.9 % |
| Hookpad n=22 — beat-space truth | 0.162 | 0.225 | 0.290 | — |

The fixed pipeline reproduces beat-space truth **exactly** on 98.5 % of the holdout
(mean |error| = 0.0000).

> Note on staleness: `reports/era2016_2020_persong.json` predates v7's metric fixes. All
> "as shipped" figures above were recomputed directly from the MIDIs rather than read from
> that file (recomputed median 0.544 vs. the file's 0.552 — same conclusion either way).
> **That report should be regenerated from the rebuilt MIDIs**; every grid-relative metric in
> it (`syncopation_index`, `tempo_bpm`, `duration_s`, `onset_density`, `time_to_first_hook_s`)
> is affected, not just syncopation.

---

## 10. Implications for the `targets_v7` / `targets_v8` syncopation band

The shipped band `(0.22, 0.35)` is **inflated by root cause (d)** and was derived from n=22.
Candidate rederivations, all on beat-space truth:

| band | range | % n=22 in | % 141 in | % pooled (n=159) in |
|---|---|---|---|---|
| v7/v8 shipped | 0.22 – 0.35 | 40.9 | 16.1 | 19.5 |
| n=22 truth [p20,p80] | 0.162 – 0.290 | 54.5 | 26.3 | 30.2 |
| 141 holdout [p20,p80] | 0.072 – 0.316 | 81.8 | 59.1 | 62.3 |
| pooled [p20,p80] | 0.076 – 0.310 | 81.8 | 56.2 | 59.7 |
| pooled [p10,p90] | 0.034 – 0.417 | 95.5 | 77.4 | 79.9 |

**Recommendation:** do **not** simply re-cut the band yet. Root cause (d) still contaminates
the n=22 MIDIs, so any band derived from them today inherits it. Order of operations:

1. Fix `hookpad_to_midi.py` per §7(d), rebuild `data/validated_midis/`.
2. Regenerate `reports/era2016_2020_persong.json` from the rebuilt SheetSage MIDIs.
3. Then rederive the band from the **pooled** n≈159 corpus — provisionally
   **[0.08, 0.31]** at p20/p80, or **[0.03, 0.42]** at p10/p90 if the intent is a tolerance
   band rather than a target zone.

Note the wider structural point this exposes: an n=22 `[p20,p80]` band is a *description of
22 songs*, not a hit criterion, and by construction excludes 40 % of its own corpus. The
pooled band above is still narrow for the same reason. That is a calibration-philosophy
question beyond this task's scope, but syncopation is the metric where it bites hardest
because it carries the largest composite weight.

---

## 11. JS port — action required by the `app/**` owner

`app/hit-lab.template.html` contains a hand-written JS port of this function
(`syncFromOnsets`, ~line 697; called at ~line 1361 and ~line 767 for drums).

**No JS change is required for correctness today**, and none should be made casually:
the app scores generated candidates, which have a single constant tempo and a downbeat at
t = 0. Under those conditions the new Python is **mathematically identical** to the old, and
`syncFromOnsets`'s `Math.round(t/six)` with an implicit `t0 = 0` already matches it.

Verified: Python/JS syncopation parity is **exact (< 1e-9) on all 5 fixtures**, including
`parity_input_sparse_riff` — the one input sensitive to beat-grid phase.

The one latent divergence worth knowing about: if the app ever scores multi-tempo material,
or material not starting on a downbeat, `syncFromOnsets` would need the same treatment as
`_sixteenth_positions` (real per-beat intervals + downbeat phase anchor). Until then the
constant-`beatLen` shortcut is correct for its inputs.

---

## 12. Still open

1. **`scripts/hookpad_to_midi.py` root cause (d)** — not owned, not fixed. Inflates 8 of 22
   calibration songs by up to +0.303 and therefore inflates the shipped target band itself.
   This is the single highest-value remaining item.
2. **`reports/era2016_2020_persong.json` regeneration** from the rebuilt MIDIs — stale on two
   counts now (pre-v7 metrics, and pre-converter-fix).
3. **Where the rebuilt SheetSage MIDIs should live.** They were written to a scratch
   directory for this investigation; `data/sheetsage/midis_2016_2020/` has **not** been
   overwritten, so nothing downstream has silently changed. Rebuild command:
   ```
   .venv/bin/python scripts/sheetsage_to_midi.py data/sheetsage/Hooktheory.json \
       --ids-file <ids.json> --out-dir data/sheetsage/midis_2016_2020/
   ```
   Note 4 of the 141 ids begin with an underscore (`_NgbjDRbgQA`, `_NgbdayroQA`,
   `_NgbARzymQA`, `_NgbbwEXgQA`); deriving ids by splitting filenames on `__` drops that
   leading character and silently skips those songs.
4. **Non-4/4 metre.** The LHL template is still hardcoded 16 steps of 4/4. Irrelevant to
   both corpora as measured (every SheetSage entry and every Hookpad *MIDI* is 4/4), but 13
   of 109 Hookpad *source sections* are annotated 6/4, 6/8 or 12/8 and are currently rendered
   and measured as 4/4. Tracked as a correctness xfail elsewhere in the test suite.
5. **Swing.** `alignment.swing` is not modelled; swung 8ths render straight. This does not
   affect grid-quantized syncopation, but it does affect any future micro-timing metric.
