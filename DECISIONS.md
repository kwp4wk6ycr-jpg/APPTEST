# Decisions and findings

Why things are the way they are. Each section is a finding that cost real
effort to establish, with the evidence attached. If you are about to "fix"
something in this repo, check here first — several obvious-looking
improvements have already been tried and were wrong.

Numbers marked **(measured)** were re-verified against the current tree on
2026-07-25. Numbers marked **(report)** come from a prior investigation's
write-up in `reports/` and were not independently re-run.

---

## 1. The corpus comes from Theorytab because audio transcription failed twice

Two attempts to get clean vocal-topline MIDI from audio were abandoned:

1. Full-mix pitch tracking.
2. Demucs source separation + pYIN monophonic F0.

Both produced contaminated melody data — melody "ranges" of 19–30 semitones
that were tracking accompaniment and harmonics, not the vocal. The pipeline
survives only as deleted history (`archive/scripts/extract_pipeline.py`,
removed in Phase 1.2, recoverable from git).

The replacement sidesteps transcription entirely: **Hooktheory Theorytab**
publishes crowd-authored melody+chord transcriptions as JSON per song section.
`fetch_theorytab.py` → `hookpad_to_midi.py` → `qc_theorytab.py` produces
`data/validated_midis/` (**30 songs, 109 labelled sections — measured**).

**The tradeoff you are accepting:** Theorytab transcribes melody and chords
only. There is no drum data and no velocity data anywhere in this pipeline,
and there structurally cannot be. Every drum and dynamics target in
`targets.py` is therefore literature/convention, not corpus-derived — see
`derive_targets.py`'s `LITERATURE_BANDS` for each one's citation and its
honest weakness.

A second, independent corpus exists: **1,144 Billboard songs, 1958–2022**,
built from a local SheetSage research release (CC BY-NC-SA 3.0), with an
80/20 fit/holdout split. Its 4,989 rejects are **100% "no annotation found"**,
not quality failures — so rejection is uncorrelated with the metrics being
measured, though match rate does fall with chart rank (36% at #1–10 vs 10%
at #91–100) **(report)**.

---

## 2. QC gates: the density floor was rejecting ballads as a class

The original gate hard-rejected any song outside **1.5–5.0 notes/second** — a
constant with no provenance. That is not a transcription-quality test; it is a
tempo test. It rejected Beautiful Things, Die With a Smile, What Was I Made
For?, Kill Bill and others *for being slow*.

This is the same failure mode as an earlier bug where the gate rejected any
song with `pitch_range > 19` semitones — and 3 of the then-8 corpus songs sat
exactly at that ceiling, so the resulting band was **self-censored by
construction**: it could never show a value the gate had pre-excluded.

Replaced with mean inter-onset interval **in beats**, cross-checked against
Hooktheory's own published `beats_per_note` at ±30%. Corpus went **22 → 30**,
and every admission was on positive independent evidence, not a loosened
threshold — the new window is on average **1.7× tighter** than the old one.
Kill Bill and Ordinary rank 3rd and 5th of 30 on automated confidence: the
discarded songs were among the *best*-corroborated **(report,
`reports/qc_gate_audit.md`)**.

**The generalizable lesson:** a gate that filters the sample also shapes every
band derived from it. Check whether your inclusion criterion correlates with
the thing you are measuring.

### What the QC gates do NOT prove

They compare our rendered MIDI against Hooktheory's *published stats for the
same transcription*. That verifies **the conversion pipeline**, not the
transcription's fidelity to the actual recording. A transcriber who heard the
chorus a third too low would produce a tab whose published stats agree with
our MIDI perfectly.

**The ear-check was done for 6 of 30 songs on 2026-08-02, and the other 24
remain unheard.** The six lowest-confidence songs were clipped by
`scripts/ear_check.py` and played against their recordings; the reviewer's
verdict was *"these all sound pretty right no obvious systematic transcription
errors"*, recorded verbatim in `data/qc_report.md` with its hedge intact.

That retires the worst version of this risk — a *systematic* transcription
failure would have shown up first in exactly those six, and did not. It does not
retire the risk. It is one listener, one pass, one section per song, not a
note-level audit, and it says nothing about the 24 songs nobody has heard. A
regression test still forbids `[x]` in the report and still asserts the corpus
is UNVERIFIED BY EAR, because it is. Treat `targets.py` as resting on six songs
of direct evidence and 24 of machine cross-check.

---

## 3. The tempo-map bug — three occurrences, and why it kept coming back

**The shape:** a MIDI tempo map that disagrees with the frame the note times
were measured in. Note times get copied in *seconds*; the file gets a tempo
the notes were never authored against; every beat-grid metric silently moves.

| # | Where | Effect |
|---|---|---|
| 1 | `sheetsage_to_midi.py` | Flat 120 BPM map + each excerpt's absolute offset kept (median 44 s leading silence). Wrong grid **rate** and wrong **phase**. |
| 2 | `hookpad_to_midi.py` | Wrote only the first section's tempo. Inflated 8 of 22 calibration songs. |
| 3 | `targets_v10.py` (Phase 0) | Section slicer built every slice as `PrettyMIDI(initial_tempo=120)`. Paired median `syncopation_index` shift **+0.359** across 85 sections **(measured)**. |

Occurrence 1 was originally reported as a **musical finding** — a 1958–2022
vs 2023–2025 "era difference" in syncopation. It was not. Two independent
demonstrations settled it **(report,
`reports/syncopation_investigation.md`)**:

- A beat-space ground truth running the same LHL algorithm on integer 16th
  positions straight from the annotations, never touching seconds or MIDI:
  medians 0.225 vs 0.156 — overlapping, and the holdout slightly *less*
  syncopated, i.e. **opposite the reported direction**.
- The "finding" was manufactured from known-good music by rewriting only the
  tempo map to flat 120, changing no note: **+0.311** median shift.

### Rate and phase interact — they do not add

A 2×2 showed fixing either defect alone moves the median only 0.546→0.527 or
0.546→0.500; both together hit truth exactly **(report)**. **This is why the
bug survived three times: any partial fix looks like it didn't work.** If two
transforms distort the same grid, use a paired 2×2, not one-at-a-time
debugging.

### The detectors that now exist

`tests/test_section_slicing.py` — both were verified to *fail* on the old code
before being kept:

1. **Unit-agreement invariant.** For every length-normalized metric (ratios,
   means, per-second rates), the full-song band and the section band must
   overlap. They are cut from the same corpus and the metric does not scale
   with duration, so disjoint bands are impossible. This is the cheapest
   detector available — it needs no ground truth, only internal consistency,
   and it would have caught all three occurrences. It is what exposed
   occurrence 3: section `syncopation_index` was **(0.47, 0.75)** against a
   full-song **(0.1, 0.4)**. Post-fix: **(0.07, 0.37)**, overlapping
   **(measured)**.
2. **AST lint** for any `PrettyMIDI(initial_tempo=<literal>)` in `scripts/`,
   with a reviewed allowlist.

**Do not "simplify" the slicer by taking the first tempo.** 10 of the 30
corpus songs carry real multi-tempo maps, several of them musically
significant half-time/double-time section changes (beautiful-things 140→70,
vampire 68→137) **(measured)**. That shortcut *is* occurrence 2.

---

## 4. Composite 1.000 is not a validity claim

`compose_v8.py`'s melody is a hardcoded note table that was hand-edited in a
loop: score → see which metric misses → edit notes → rescore. At least one
metric *definition* (`leap_anomaly_count`) was changed to match the
hand-tuning. A melody and a scorer converging under mutual adjustment by one
author is not evidence about hit songs — it is a fixed point of the editing
process.

**Replacement validity metric: holdout coverage / calibration error** — what
fraction of real out-of-sample hits land inside the band, against the ~60% a
`[p20,p80]` band implies. `validate_holdout.py` computes it.

The unit of analysis turned out to matter more than the band widths: the
corpus MIDIs are multi-section concatenations while the holdout is single
sections. Splitting the corpus into sections lifted mean coverage from **46%
to ~79%** **(report, `reports/holdout_validation.md`)**. This is why
`targets.py` ships `SECTION_TARGETS` alongside `TARGETS`, and why the section
unit is the one to prefer.

---

## 5. The phantom drum zeros (found Phase 0, 2026-07-25)

`hitmetrics.drum_metrics()` returned an **all-zero dict** when a file had no
drum track. Those zeros were then *scored*. Against bands of (2,4), (0.9,1.0)
and (0.85,1.0), a drumless file took 0.00 on three metrics — about **6.7% of
total weight** — while `drum_syncopation_index`, whose band starts at 0.0, was
a free 1.00.

Theorytab has no drums, so **all 30 corpus songs** took that penalty. The
project's own generated tracks, which write a drum track, did not.

The docstring described this as a don't-crash guard, and the `dynamics_metrics`
preamble cited it as an example of the module's *"skip, don't fake a value"*
convention. An all-zero dict is precisely faking a value. Fixed by returning
`{}`, so `analyze()`'s `for k in TARGETS if k in metrics` omits them — the
mechanism dynamics metrics already used.

**Effect, and be precise about its scope:**

| | before | after |
|---|---|---|
| In-sample real-hit median vs `targets.py` | 0.869 | **0.950** |
| In-sample real hits outscoring the demo | **0 / 30** | **21 / 30** |
| Out-of-sample holdout median (n=147, vs `targets_v8`) | 0.522 | **0.662** |
| Out-of-sample holdout max | 0.777 | 0.839 |
| Out-of-sample hits reaching the demo's 1.000 | 0 / 147 | **0 / 147** |

All **(measured)**. The widely-quoted claim "the demo outscores all 163 real
songs ever measured" was substantially this bug — **in-sample**. Out-of-sample
it survives untouched, because those bands were hand-tuned toward that demo.
The bug inflated the evidence for circularity and reversed its in-sample
direction; it did not manufacture it. Coverage/calibration findings are
unaffected — they are computed per-metric over corpus-grounded metrics, with
drums already excluded via `validate_holdout.py`'s `NON_CORPUS` set.

---

## 6. Known metric-design defects — RESOLVED IN PHASE 2

All were design problems, not sample-size problems. Status after Phase 2:

| Metric | Defect | Resolution |
|---|---|---|
| `chromatic_chord_share` | **Unfalsifiable by construction.** CI spans [0,1] even at n=918; `prec` = 1.47 at n=30 **(measured)**. | Demoted to `reported`. The corpus is a spike at 0.0 with a thin tail, which no percentile band can describe — this is not fixable with more data of the same kind. |
| `melody_metrics()` (all of it) | **Structurally blind to note duration** — reduces to monophony by onset. Fixing 17% of v8's melody notes moved *zero* metrics **(report)**. | 5 new metrics. See §8 — the premise that the corpus could not ground them turned out to be false. |
| `snare_backbeat_score` | Counts snare onsets unweighted, **penalising idiomatic ghost notes**. Should be velocity-weighted. | Velocity weighting was already added before Phase 2 **and did not fix it** — see §8. Ghosts are now excluded from the ratio. |
| `hihat_regularity` | A dead metronome scores a perfect 1.00; cannot detect humanisation. | Fixed with a tolerance plateau, but **not as previously believed to be already fixed** — see §8. |
| `score_metric()` | **Flat plateau.** No gradient for a search to climb — the single biggest blocker to building a composer on top of it. | **Deliberately left flat.** The plateau is the honest reading of an interval band. A separate `search_objective.py` supplies the gradient. Two jobs, two functions; a test asserts the search path cannot mutate the reporting path. |
| `time_to_first_hook_s` | Full-song band is (0.48, 93.04) — a 93-second window on a "fast payoff" metric **(measured)**. | Demoted to `reported`; replaced by `hook_onset_fraction` (the same claim with the length term divided out). prec 0.48 full-song, band (0.02, 0.26) at the section unit. |
| `pct_articulate_notes`, `drum_syncopation_index` | 100% in-band across the corpus — free points **(measured)**. | `pct_articulate_notes` → `constraint`. The `drum_syncopation_index` half of this claim was **already stale**: Phase 0's drum fix means drumless corpus files no longer score it at all, so it is not a free point on this corpus — it is simply unvalidatable, which is a different problem. |
| `duration_s` | 10% coverage against its own corpus (band 150–220s, corpus p50 104s) **(measured)**. | Demoted to `reported`. The csv band is a correct full-track claim that a corpus of section excerpts cannot test. |
| Composite | Compensatory weighted mean, no gating: one catastrophic metric is washed out by the rest. | Partly resolved. Constraints are now **outside** the mean entirely and reported pass/fail, so validity failures can no longer be averaged away. Scored metrics remain compensatory by design — that is what a style band should be. |

### The scorer does discriminate, though

Adversarial check against the pre-Phase-2 `targets.py` **(measured)**: uniform
random noise 0.525, endless chromatic run 0.601, one note repeated 360× 0.468,
two-note octave siren 0.517 — versus 0.922 for the real composition. So the
floor is ~0.5, not 0. **Read every composite on a 0.5–1.0 scale**, not 0–1.
(Post-Phase-2 the demo reads 0.88 and *fails a constraint*; the adversarial
figures have not been re-run against the new metric set.)

---

## 7. Guardrails

1. **Validate transcriptions before trusting them.** For every metric a corpus
   changes, verify it changed for a musical reason and not a pipeline
   artifact — and verify by ear, not just by gate metrics.
2. **Never widen a target to make a composition pass.** Fix the composition.
   The inverse also holds: do not narrow a target because a small sample looks
   tight, and watch for gates that quietly narrow a band by pre-filtering the
   sample that feeds it (§2).
3. **Every number carries provenance.** corpus / literature / csv / convention.
   `targets.py`'s `TARGET_META` enforces this, and a test asserts no band ships
   without a tier.
4. **A small validated corpus beats a large contaminated one** — but say
   "provisional" out loud rather than presenting n=30 ranges as settled.
5. **An out-of-sample metric that is *fully disjoint* from expectation is more
   likely a pipeline defect than a discovery.** Check converters, tempo maps
   and grid phase before theorising about era or genre (§3).
6. **Prefer detectors that need no ground truth.** The unit-agreement
   invariant caught a bug that three careful humans and 319 tests missed,
   because it only asks whether the system contradicts itself.
7. **Beware guards that cannot fail.** Before keeping a regression test, break
   the code and confirm it goes red. The Phase 0 detectors were verified this
   way; `tests/test_voice_leading.py` had been collecting **zero** tests for
   its entire existence without anyone noticing.
   **Make the mutation change the file's LENGTH, or bump its mtime.** Python
   validates its bytecode cache on (size, mtime-in-whole-seconds), so a
   same-length edit applied and reverted inside one second never lands and the
   suite silently runs the unmutated code — which looks exactly like a guard
   that cannot fail, and argues for deleting a good test (§13.8).
   **A pinned seed list is a guard with a shelf life.** It records which seeds
   discriminated on the code as it stood; anything upstream that moves the
   generator can retire the whole list at once, silently. Measured: a five-seed
   list written to fix exactly this problem was emptied of all discriminating
   power by an unrelated change in the same session (§13.9).
8. **A metric reading a constant does not mean its quantity is constant.**
   Check the distribution underneath before concluding "no signal here" — the
   corpus was declared duration-degenerate for a year on the strength of a
   saturated 60 ms threshold, while the underlying durations carried 30
   distinct values across 30 songs (§8.1).
9. **A comment describing a fix is not evidence of a fix.** Two drum defects
   carried comments asserting they were resolved; measurement showed one had
   its ranking exactly inverted and the other still failed its own band floor
   (§8.2). Assert the *ordering* a metric claims to produce, not just its
   arithmetic.
10. **Compare metrics at values where they can actually move.** A parity or
    regression check that only ever sees a saturated value is not testing
    anything; verify by mutation that it fails when the thing it guards
    changes (§8.5).
11. **Satisfy by construction whatever can be satisfied by construction.** If a
    metric depends on nothing a later stage can change, generate it in band and
    remove it from the search entirely. Five of the 28 scored metrics turned out
    to be like this (§10.1). What cannot be gamed is what has no gradient left.
12. **A generator that checks a constraint is possible has not met it.** The NCT
    rule verified that *some* resolution existed and then sampled freely; 45% of
    its own dissonances came back unresolved. Commit to the resolution, then ask
    the analyser whether the promise was kept (§10.2).
13. **Selecting for a likelihood is not selecting for a corpus.** Minimising mean
    surprisal picks the mode of the distribution the bands describe the *spread*
    of, so it walks a metric out of its own band. Measured in both directions
    (§10.4). Target a shape, not a quantity.
14. **Combining several models sharpens; sampling one of them does not.** Fusing
    three viewpoints by geometric mean made T=1.0 behave like a low temperature
    and the output measurably more predictable than the corpus. Calibrate the
    temperature against a measured quantity rather than leaving it at its
    nominal value (§10.5).

---

## 8. Phase 2 — five things measurement contradicted

Every item here was believed settled, by a document or by a code comment, and
was wrong. All figures **(measured)**.

### 8.1 The corpus was never duration-degenerate

`derive_targets.py` carried this, as justification for `pct_articulate_notes`
being a literature placeholder rather than a corpus band:

> Every one of the 30 corpus songs scores exactly 1.0 here: hookpad_to_midi
> writes clean fully-sustained durations, so the corpus contains zero examples
> of the click/truncation failure mode this metric exists to catch.

The first clause is true and the inference from it is false. Probing the raw
durations rather than the thresholded indicator:

| Candidate metric | min | p50 | max | distinct values (n=30) |
|---|---|---|---|---|
| `mean_legato_ratio` | 0.839 | 0.937 | 0.979 | 30 |
| `dur_cv` | 0.158 | 0.532 | 1.203 | 30 |
| `pct_staccato` | 0.022 | 0.054 | 0.186 | 30 |

Thirty distinct values out of thirty songs. The corpus carries plenty of
duration variation; what was degenerate was **the 60 ms threshold**, which every
real song clears on every note. A saturated indicator reads as "no signal here"
and is indistinguishable from "no data here" unless you look underneath it.

All three now carry corpus bands, and the derived precisions are among the
better ones in the file (`dur_cv` 0.51, `pct_staccato` 0.59 full-song; 0.30 and
0.16 at the section unit).

**Lesson:** a metric reading a constant does not license the conclusion that its
underlying quantity is constant. Check the distribution, not the score.

### 8.2 Two "already fixed" drum defects were not fixed

Both `hihat_regularity` and `snare_backbeat_score` carried in-code comments
asserting the §6 defects had been addressed. Neither had been, and both comments
described the intended behaviour rather than the achieved behaviour.

`hihat_regularity`, on synthetic 8-bar patterns at 110 bpm with Gaussian onset
jitter:

| Jitter | Score (before) | Score (after) |
|---|---|---|
| 0 ms — dead metronome | **1.0000** | 1.0000 |
| 2 ms | 0.9458 | 1.0000 |
| 6 ms | 0.8725 | 0.9995 |
| 12 ms | 0.6589 | 0.9418 |
| 50 ms — sloppy | 0.2672 | 0.5286 |

The comment claimed humanization "still scores highly without saturating at a
perfect 1.0". In fact only the dead metronome reached 1.0, the ranking was
strictly monotone away from it, and the metric crossed below its own 0.85 band
floor at about **7 ms** of jitter — inside normal performance microtiming. The
falloff had fixed the sloppy end and left the machine end inverted.

The fix is a tolerance plateau, and the reasoning matters: the right behaviour is
**indifference**, not inversion. Programmed pop/EDM hats genuinely are
machine-exact and that is idiomatic, so penalising exactness would be as wrong as
rewarding it. This metric asks one question — is the subdivision straight? — and a
dead grid and a human grid both answer yes. They now tie. "Is it humanized?" is a
different question and got a different number, `hihat_timing_std_ms`, which is
`reported` because Theorytab has no drums and no source quantifies pop hat
microtiming.

`snare_backbeat_score` had already been velocity-weighted, with a comment saying
ghost notes therefore "barely move the score". Measured, on a clean backbeat plus
one ghost per bar on the "and" of 3:

| Ghost velocity | Score (before) | Score (after) |
|---|---|---|
| none | 1.0000 | 1.0000 |
| 25 — about as quiet as audible gets | **0.8889** | 1.0000 |
| 45 | 0.8163 | 1.0000 |
| 100 — a full competing hit | 0.6667 | 0.6667 |

Still below the 0.90 band floor for a single quiet ghost. Linear velocity
weighting shrinks a ghost's share of the numerator but keeps its **full share of
the denominator**, so an ornament still reads as a missed backbeat statement.
Ghosts are now excluded from the ratio outright, defined relative to the track's
own loudest snare rather than as an absolute velocity — absolute MIDI velocity is
arbitrary across producers, and a quietly-mixed track would otherwise have all
its snares read as ghosts. A full-velocity off-backbeat hit is still penalised,
because that one *is* a competing statement.

**Lesson:** a comment describing a fix is not evidence of a fix. Both of these
would have been caught by a test that asserted the *ordering* the metric claims
to produce, which is what now exists.

### 8.3 Half of every melody this project generated was unsingable

`mono_overlap_share` — the fraction of melody transitions where note *i* is still
sounding more than 10 ms after note *i+1* begins:

| Material | Value |
|---|---|
| All 30 corpus songs | **0.0000** (single distinct value) |
| `test_song.mid` | 0.485 |
| `track_v3.mid` | 0.460 |
| `track_v7.mid` | 0.524 |
| `track_v8.mid` | 0.524 |
| `track_v9.mid` | 0.514 |

Overlaps run 23–162 ms. For a line that the project explicitly treats as a
vocal-topline proxy this is physically unperformable — a singer cannot hold two
pitches. It was invisible to all 28 metrics because every one of them was a
function of pitch and onset only.

This is a **constraint**, not a band: zero corpus variance means no percentile
band can be cut, and none should be, because the correct value is known a priori.
Consequently `data/track_v9.mid` — the demo whose composite 1.000 was the
project's headline result for several handoffs — is rejected outright by
`search_objective.py` as infeasible. That is now pinned as a test.

Note the interaction with §4: the circularity finding said the demo's perfect
score was an artifact of bands hand-tuned toward it. This is worse and simpler.
The track is not merely over-fitted to the scorer; it is invalid, and the scorer
had no vocabulary to say so.

### 8.4 Why weights are `1/prec` and not inverse-variance

ROADMAP 2.4 proposed deriving the 28 weights by inverse-variance from corpus
dispersion. Inverse-variance weighting is correct for pooling several estimates
**of the same quantity**, where the variances share a unit. These metrics measure
different quantities in different units — semitones, seconds, dimensionless
fractions, integer counts — so their raw sigmas are not comparable, and `1/sigma^2`
would rank metrics chiefly by how small their unit happens to be. It would hand
`pct_repeated_notes` (sigma ≈ 0.10) roughly 10,000× the weight of
`pitch_range_semitones` (sigma ≈ 5) for no musical reason whatsoever.

`prec` is the unit-free version of the same idea — a ratio of two widths in the
metric's own units, so the unit cancels — and it is already the project's honesty
rubric. Weighting by `1/prec` makes the composite perform the judgement a reader
is already instructed to make by hand ("read prec before trusting any band").

Resulting spread is 0.028–0.059, a factor of 2.1, against the hand floats'
0.0146–0.0919, a factor of 6.3. Flatter *and* justified. `CORPUS_MOMENTS` still
carries the raw mu/sigma, because the search objective's z-scores are per-metric
and units cancel there too.

### 8.5 Two test defects of the "looks like coverage" kind

Same family as the zero-test `test_voice_leading.py` in §7.7.

1. The JS-vs-Python parity test iterated a **hardcoded list of eight metric
   names**. Five new melody metrics were added to both engines and the test
   stayed green without examining any of them. It now compares every key both
   engines emit and requires the key sets to be equal, so there is no list to
   forget to update.
2. That was still not sufficient. Every note in the parametrized fixtures is
   0.05 s long on a 0.25 s grid, so the legato ratio is 0.2 for all of them and
   `pct_staccato` reads 1.0 regardless of the threshold. Confirmed by mutation:
   changing the JS threshold from 0.5 to 0.7 left the entire parity suite green.
   Fixtures now place each duration metric strictly between its extremes, and
   both mutations were verified to fail.

**Lesson:** comparing a metric at a saturated value is not testing it. A parity
test needs fixtures chosen so each quantity can actually move.

---

## 9. Phase 3.1 — corpus size is the whole story, and the plan's two ideas both fell

All figures **(measured)** on a single fixed holdout.

### 9.1 The two IC numbers in the repo were never comparable

The shipped model reports `baselineMeanIC` 3.0174, held out from the QC corpus.
A first pass at the full corpus scored 2.5500, held out from itself. Different
test distributions, so that gap could have been entirely "Hooktheory melodies are
easier to predict" rather than "more data helps". Four models on two fixed
holdouts settles it:

| model | songs | notes | HT_TEST IC | QC_HOLD IC |
|---|---|---|---|---|
| A — shipped QC corpus | 18 | 3,994 | 3.2352 | 3.0174 *(in-sample)* |
| B — 18 Hooktheory songs (size control) | 18 | 1,107 | 3.1946 | 3.1336 |
| **C — all Hooktheory TRAIN** | **11,298** | **984,148** | **2.4778** | **2.6511** |
| D — C + QC corpus ×20 | 11,316 | 1,064,028 | 2.4948 | 2.6542 |

**A vs B is the control that makes the result mean something.** Eighteen songs
score essentially the same whichever corpus they are drawn from (3.235 vs 3.195),
so the improvement is corpus SIZE and not corpus source. And C beats the shipped
model on `QC_HOLD` — the contemporary target domain — while never having seen
those songs, against a number that is in-sample for A.

### 9.2 Domain adaptation by upweighting made it worse

ROADMAP 3.1 proposed adapting the big model with upweighted contemporary songs
"for currency". For a count-based PPM, repeating a section IS upweighting it, so
this was cheap to test properly. Model D repeats the QC corpus 20×: held-out IC
got *worse* on both holdouts (2.4778 → 2.4948, 2.6511 → 2.6542).

Adding ~80k notes of a narrow distribution to ~984k perturbs the grammar without
supplying information the large corpus lacks. Not adopted. The clean division of
labour the plan wanted is already in place by other means: the big corpus trains
PPM, the 30-song QC corpus sets the target bands.

**Lesson:** "upweight the in-domain data" is a reflex worth measuring rather than
assuming. It helps when the big corpus is genuinely off-distribution; here it is
the same publisher, the same genre space, and merely older.

### 9.3 Pruning made the model 5x smaller AND more accurate

Dropping high-order contexts seen fewer than N times, evaluated on the
2,518-section TEST split:

| min count | size | held-out mean IC | delta |
|---|---|---|---|
| 1 (none) | 136.7 MB | 2.4778 | — |
| 2 | 78.4 MB | 2.4731 | −0.005 |
| 3 | 56.6 MB | 2.4686 | −0.009 |
| 5 | 40.5 MB | 2.4587 | −0.019 |
| **10** | **26.8 MB** | **2.4480** | **−0.030** |

Monotone improvement as singletons go, which is the signature of overfitting
being removed rather than information lost. A once-seen order-4 context predicts
its single observed continuation with near-certainty on no evidence; PPM-C's
escape mechanism gives a better answer than that spurious near-determinism.

Exposed as `--prune-min-count`, and deliberately **not** the default: at the
22-song corpus's scale a once-seen order-4 context is a meaningful fraction of
the total evidence, so the right threshold is a function of corpus size.

### 9.4 The degree derivation is provably lossless

`hooktheory_align.py` has to DERIVE scale degrees that `corpus_align.py` reads
straight out of Hookpad's JSON — the research release ships pitch classes only.
That derivation is where a real bug would live, and it needs no ground truth to
check: reconstructing the pitch class from the derived (degree, inflection) must
return the input exactly. **174,823 / 174,823 exact.** Pinned as a test.

Same family as the unit-agreement invariant in §7.6 — a detector that only asks
whether the system contradicts itself.

### 9.5 Two absent voice-leading rules, and 5 of 6 voice pairs unpoliced

A grep over `voice_leading.py` for "leading tone", "seventh" and "resolve"
returned **zero hits**. The two most basic tendency-tone rules in tonal
part-writing were entirely absent from a module that policed low-interval limits
to the semitone against a published orchestration table.

The parallel-5th/8ve check read `prev_s[-1] - prev_s[0]` against
`curr_s[-1] - curr_s[0]` — outer voices only. In four-part writing that leaves
**5 of the 6 voice pairs unchecked**, so the DP could select parallel-fifth-ridden
inner parts at zero cost. It also had no direction test, so it flagged *contrary*
fifths, which are not an error.

Both rules are now defined from the **local chord relationship**, not a global
key. That is not a shortcut — it is more correct: a leading tone is the major
third of a chord functioning as a dominant, which is as true of V/vi as of V, so
secondary dominants are handled for free and no key argument has to be threaded
through the public API. A minor third is not a leading tone and gets no rule,
which is precisely why minor-key v does not function as a dominant.

**Lesson:** the module's depth in one area was mistaken for depth overall. It had
an Adler low-interval-limit table to the semitone and no leading-tone rule at
all. Check for absence explicitly; a sophisticated cost model is not evidence
that the obvious terms are present.


---

## 10. Phase 3.2/3.4 — building the generator, and four more contradictions

Phase 3 is where the project stops scoring music and starts writing it. Every
sub-section below is something measurement said that the plan did not.

### 10.1 Five metrics never needed to be searched at all

`onset_density` and `syncopation_index` are functions of onset *times*. No pitch
decision downstream can move either. The same is true of `dur_cv`,
`mean_legato_ratio` and `pct_staccato` once durations are chosen. So they do not
belong in a search: sample a rhythm, measure it exactly as `hitmetrics.py`
measures it, and discard anything not already in band. Measured: **8/8 seeds in
band on all five, on the first draw**, with no melody-level rejection.

This is the strongest anti-Goodhart result in the project so far, and it is
structural rather than adversarial. A search cannot exploit a metric it never
optimises.

It only holds because the two implementations agree, which is why the tests
render generated rhythms to MIDI and diff the generator's arithmetic against the
shipped metrics to 1e-9. That caught a real definitional gap on the first run:
`hitmetrics` divides note count by `pretty_midi.get_end_time()` — the end of the
**last note**, not the end of the last bar. The final note hangs over the barline,
and the generator was reading 0.019 notes/s high. A plausible-looking denominator
would have quietly invalidated the whole "in band by construction" claim.

### 10.2 Checking that a constraint *can* be met is not meeting it

`nct_classify.resolution_options()` (Phase 3.2a) answers "which continuations
would give this dissonance a named resolution?". The obvious way to use it is to
require that the set be non-empty. That is what the first version did, and
**45% of the non-chord tones it generated came back `unresolved`** when the
analyser was run over its own output — because the sampler was free to decline
the resolution it had just been shown.

The fix is to commit: when a strong-beat dissonance is written, the next onset is
masked to the resolving pitches. After that, **85 of 85** strong-beat dissonances
across 8 seeds resolve.

A second correction followed from the same test. A dissonance cannot resolve
across a rest, so a phrase-final strong beat must be a chord tone; committing to a
resolution that landed in the *next* phrase left exactly one note unresolved,
because `classify()` does not look across the gap. Generation and analysis have to
share the phrase definition, not just the interval rules.

### 10.3 Two-thirds of the specified deviation profile is not what the corpus does

The founding thesis — `reward = predictability x one calibrated deviation` — was
specified as "low mean IC, with exactly one spike per phrase-group placed at the
phrase climax". Measured over 40 held-out corpus phrases under a model that never
saw them:

| claim | verdict | measurement |
|---|---|---|
| low baseline, pronounced peak | **confirmed** | baseline 2.11 / 2.40 / 3.20 bits (p25/50/75); peak a median 2.98× the baseline |
| the peak is interior | **confirmed, and never asked for** | 38 of 40 phrases (95%), median position 0.64 |
| "exactly one spike" | **rejected** | median 2 spikes/phrase; exactly one in 20%, *zero* in 25%; peak dominance over the runner-up 0.288 — it leads a cluster |
| "at the phrase climax" | **rejected** | IC peak = highest pitch in 15% of phrases, against ~8% by chance |

So the shipped profile scores three measured bands (baseline level,
peak-over-baseline, peak position) plus one hard requirement — that the peak be
interior — and *reports* the spike count and climax coincidence without scoring
them. The thesis survives in a corrected form: predictability, then one pronounced
late-and-interior deviation, **not** one isolated spike at the high note.

A confound worth stating: the PPM has no phrase-boundary viewpoint, so a
phrase-initial note is unpredictable partly because the model does not know a
phrase began. That is ignorance, not surprise, and it is a second reason to
require an interior peak — refusing to reward the model's own blind spot. Fixing
it properly means a phrase-position viewpoint, which needs Phase 4's form grammar
to define the phrase first.

The profile bands are measured **at run time** from whatever model is loaded, not
pinned in source. The same corpus phrases baseline at 0.35 bits under a model
trained on them and 2.40 bits under one that was not — a 7× difference from the
training split alone. A hardcoded band would have become a band around the model's
own memorisation the moment 3.1's retrain shipped.

### 10.4 Selecting by the objective made band compliance *worse*

Sampled freely, `pct_stepwise_or_repeat` came out 0.733–0.809 across 8 seeds —
8/8 inside its (0.59, 0.87) band. Adding "pick the lowest-cost of 24 candidates"
pushed it to 0.875–0.882, i.e. **out**, on 2 of 3 seeds.

Not a bug. The objective contains a mean-IC term, and the most predictable melody
a corpus model can produce is smoother than the corpus average is. **Minimising
surprisal selects the mode of the distribution; the bands describe its spread.**
Any objective mixing a likelihood with a calibrated band will pull apart exactly
here.

Two things follow. `generate_best()` treats bands as a gate and the scalar cost
only as a tiebreaker — the same shape Phase 2 already uses for
constraints-vs-bands, one level down. And the tiebreaker itself is now the §10.3
profile cost, which is two-sided: over 6 seeds × 8 attempts, ranking on objective
total leaves phrase baseline IC below the corpus band on **9/13** phrases (median
1.946) while the profile leaves it below on **4/12** (median 2.233) at a third of
the profile cost. Both land every seed in band, because the gate does that; the
difference is entirely *where the surprise ends up*.

### 10.5 Fusing viewpoints sharpens, and nobody had accounted for it

`combine_sd_distributions()` fuses the three scale-degree viewpoints by an
entropy-weighted **geometric mean**. A geometric mean of several distributions is
sharper than any of them — agreement compounds. So sampling from it at nominal
temperature 1.0 is not neutral sampling; measured phrase baseline IC was 1.66 bits
against a corpus band of [2.11, 3.25]. Every generated melody was more predictable
than the corpus, and nothing in the design said so.

The temperature is now **calibrated** against the measured baseline band rather
than left at its nominal value:

| T | median baseline IC | baselines in band | median profile cost |
|---|---|---|---|
| 1.00 | 1.661 | 3/25 | 0.578 |
| 1.30 | 1.888 | 10/25 | 0.632 |
| **1.50** | **2.300** | **28/49** | **0.369** |
| 1.75 | 2.373 | 36/49 | 0.643 |
| 1.90 | 2.433 | 31/49 | 0.814 |

1.50 is the argmin. Note the cost is *non-monotonic*: past 1.5 more baselines fall
inside the band but the other profile terms overshoot, and melodic-band compliance
(`mean_abs_interval`, the leap budget) degrades. That trade-off is the thing this
project exists to manage, so the temperature is set by the IC target and the
melodic bands are left to the gate.

An earlier version of the same mistake, found the same way: multiplying
`sd_x_chordfn` in per candidate **on top of** the fused distribution made three
experts that each mildly prefer stepwise motion compound into a near-deterministic
preference for it — `pct_stepwise_or_repeat` 0.96 against a band topping out at
0.87. Folding it into the fusion as a properly conditioned distribution, and
normalising the interval term *per outcome* so it chooses only the register, moved
it to 0.73–0.81.

### 10.6 A mod-12 pitch class is not a pitch

Record octaves were derived as `(pitch - pitch_class) // 12`, but `note_pitch()`
sums the **raw** degree semitones, which are 12 for `#7` and −1 for `b1`. For
those two outcomes the emitted record was an octave away from the pitch the hard
filters had just approved — a generator that says one thing to its constraints and
another to its output.

It survived until the calibrated temperature started sampling `#7`/`b1` at all,
and then the pitch-window test found it immediately. Two lessons: a filter is only
as trustworthy as the identity between what it inspects and what gets written, and
raising sampling entropy is a cheap way to reach code paths a low-temperature
sampler never visits.

---

## 11. Phase 4 — form, motif and cadence, and four more contradictions

Phase 4 is the layer PPM cannot supply: an n-gram model has no representation
of "this chorus is the same tune as the last one". All figures **(measured)**
on 2026-07-27.

### 11.1 The corpus cannot supply section sequences, and the reason is structural

ROADMAP 4.1 opens "Sample section sequences from corpus `.sections.json`
statistics". The measurement is one line and it settles the question:

| | |
|---|---|
| songs with a section sidecar | 30 |
| songs in which ANY section label occurs twice | **0** |

Every real pop song repeats its chorus; none of these do. **Theorytab publishes
one tab per DISTINCT section**, so a song with three choruses contributes a
single `Chorus` entry, and the order the sidecars list them in is a canonical
type ordering (Intro < Verse < Pre-Chorus < Chorus < Bridge < Solo < Outro)
imposed by the fetcher, not a playback order. The larger corpus is no help: the
26,175-entry SheetSage release has no section-type field at all — its
`annotations` are `num_beats`/`meters`/`keys`/`melody`/`harmony` and nothing
else.

A sequence grammar sampled from this data would emit forms whose chorus occurs
exactly once, which **contradicts the next clause of the same ROADMAP bullet**
("chorus hook identical every time") and makes the Phase 4 exit criterion
unreachable by construction.

The resolution is to split the grammar and label each part, the way
`derive_targets.py` already separates its drum conventions from its measured
melody bands:

| piece | provenance |
|---|---|
| section length in bars, per type | corpus-measured (mode 8; Chorus median 14.5, Verse 16, Pre-Chorus 8) |
| which optional sections a song has | corpus-measured (Bridge 14/30, Pre-Chorus 12/30, Intro 6/30) |
| phrase-final landing degree, per type | corpus-measured (131 phrases) |
| pickup and swing rates | corpus-measured (13.1%, 10.7%) |
| **the order, and the repeat counts** | **convention** — `FORM_TEMPLATES` |

**Lesson:** "sample it from the corpus" is a claim about the corpus, and it has
to be checked against the corpus before it becomes an architecture. The
inventory question ("which sections does this song have") and the sequence
question ("in what order, how many times") look like the same question and this
data answers only the first. `form.corpus_form_repeats()` keeps the finding
re-runnable and will start failing if a future corpus carries playback order.

### 11.2 Two thirds of the plan's transformation list is absent from the corpus

ROADMAP 4.2 enumerates "diatonic transposition, inversion, retrograde-rhythm,
augmentation/diminution, tail variation, sequence". That is a textbook list, so
it was measured before it was implemented, over all 1,255 two-bar window pairs
in the 84 QC sections:

| relation | pairs | sections having it |
|---|---|---|
| literal repeat | 5.5% | 41.7% |
| **same rhythm, new pitches** | 4.3% | 33.3% |
| tail variation | 2.8% | 20.2% |
| diatonic transposition | 0.3% | 1.2% |
| sequence | 0.2% | 1.2% |
| inversion | **0.0%** | 0.0% |
| retrograde | **0.0%** | 0.0% |
| augmentation / diminution | **0.0%** | 0.0% |

Exact-match tests can manufacture a zero, so each was re-tested *graded* (LCS
similarity under the transformation) against a null of pairs drawn from
different songs. Inversion, retrograde and retrograde-inversion all land at the
same +0.04 median lift — the signature of a generic "these two windows share
note material" effect rather than a transformational relation — and their exact
rate equals the cross-song null.

So the module implements four devices and **deliberately omits four**.
Implementing a transformation the corpus never uses and then never selecting it
reads as capability and measures as nothing.

The omission the plan's list makes is as interesting as the ones it includes:
**"same rhythm, new pitches" is the corpus's second most common device and is
not on the list at all.**

### 11.3 The transform weights were the right numbers for the wrong reason

Three different statistics are available and only one answers the question a
per-cell sampler asks:

| statistic | literal | what it answers |
|---|---|---|
| pair rate | 5.5% | how repetitive is a section (dominated by the 88.7% unrelated pairs) |
| section presence | 41.7% | a per-SECTION question |
| **P(relation \| related)** | **42.6%** | **which device is this repeat** |

The shipped table held section-presence rates and its comment described them as
pair rates — two wrong labels. The correct conditional lands within 0.015 of
them (0.426/0.333/0.216/0.025 against 0.432/0.346/0.210/0.012), so the values
barely moved.

**Lesson:** a justification that is wrong while the numbers are right is not
harmless. It is harmless *now*; it stops being harmless the moment the corpus
changes, and by then nobody remembers the derivation was never checked. A test
now recomputes the conditional rather than pinning the literals.

### 11.4 Turning up the cadence knob improved its own metric and degraded the objective

ROADMAP 4.3 says "phrase endings land on 1/3/5 by cadence type; half-cadences
on 2/7". Measured over 131 major-key phrases:

| landing degree | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| all phrases | 29.8% | 9.9% | 26.0% | 3.1% | 11.5% | **13.7%** | 6.1% |
| section-final | 40.0% | 13.3% | 15.6% | 4.4% | 11.1% | 8.9% | 6.7% |

The tonic triad takes 67.2%, so the rule's direction is right and its certainty
is not. **Degree 6 — the deceptive landing — takes more than degree 5 and
appears in neither of the plan's two lists**, reaching 22.0% in verses.

Section type conditions the result more strongly than cadence type does:
Chorus 45.7% on 1 and 0.0% on 7; **Pre-Chorus 6.7% on 1 but 40.0% on 5**. The
last is the pre-chorus's textbook function — withhold resolution so the chorus
supplies it — falling out of a measurement that was not looking for it.

Targeting these distributions moves generated landings from a total-variation
distance of 0.251 to **0.147**. Then the obvious next step failed:

| strength | TVD from corpus | degree 1 | degree 3 (target 26.0%) |
|---|---|---|---|
| **1.0** | **0.178** | 14.4% | 27.7% |
| 2.0 | 0.221 | 20.2% | 44.1% |
| 3.0 | 0.226 | 23.7% | 45.7% |

Sharpening pulls the tonic up toward its 29.8% target — the number the knob is
aimed at — and makes the distribution as a whole **worse**, because degree 3
runs away to 45%.

The cause is a narrower version of §10.5. The cadence factor's *information* is
new: no viewpoint in the PPM knows a phrase is ending, so a product of experts
is the right combiner. But its *support* is not new — its three heaviest
degrees (1, 3, 5) are the tonic triad, which is exactly what the strong-beat
chord-tone rule already pushes toward. Compounding returns one level down.

**Lesson:** "does this expert add information the others lack" is the wrong
question on its own. The right pair of questions is that one *and* "does it
concentrate its mass where another constraint already concentrates". A factor
can pass the first and still compound on the second.

### 11.5 Two bugs that only running the composer could find

Both were invisible to unit tests and to reading the code.

**`relation()` reported every tail variation as `rhythm_kept`.** Every
transformation in the algebra preserves the onsets — deliberately, because that
is what lets a developed section inherit its parent's in-band rhythm and keeps
Phase 3.2's five structural metrics true after development. The consequence is
that a generated tail variation satisfies "same rhythm" as well, and
`relation()` tested the coarser relation first. The transformation had been
applied correctly; only the re-derivation was wrong, so the measurement agreed
with a bug. Found by a composer run logging `tail_varied x3` and reporting
`rhythm_kept x5`.

**`develop_section()` inherited `windows()`'s `min_notes=3`.** That default is
correct for measuring — a two-note cell's similarity to anything is 0, 0.5 or 1
and carries no information — and silently destructive for generating, because
anything the loop does not iterate over never reaches the output. The current
dense generated rhythms have no cell that sparse, so nothing was being lost and
nothing would have been until a ballad-density section arrived and quietly lost
notes. A note-count check now makes it loud.

**Lesson:** a helper's correct default is a function of the caller's job. Both
of these were a measurement-oriented default reused in a generation path, which
is the same shape as the `hitmetrics.get_end_time()` denominator gap in §10.1.

### 11.6 A mutation that should have failed did not, because 82% is not 100%

The pickup implementation forces a note on the bar-1 downbeat, because an
upbeat that leads nowhere is not an upbeat. Deleting that forcing left the
whole suite green.

The rhythm sampler lands a note there **82% of the time anyway**, and the
test's four seeds were all in the 82%. Only measuring the rate exposed it. The
test now pins five seeds that produce no natural arrival (5, 8, 18, 24, 25), so
it can only pass if the code puts one there — re-verified against the same
mutation.

**Lesson:** mutation testing is only as good as the discriminating power of the
inputs. A test over "the first few seeds" of a stochastic generator samples the
common case by construction, which is exactly the case where the guard is
redundant. Find the inputs where the behaviour differs and pin those.

### 11.7 A pickup is not a late entry, and conflating them inflates the rate 4x

Melody entry across the 84 QC sections:

| | | |
|---|---|---|
| on the bar-0 downbeat | 37/84 | 44.0% |
| **pickup** (late in bar 0 → a bar-1 downbeat arrival) | 11/84 | **13.1%** |
| late entry over a sounding downbeat | 36/84 | 42.9% |

The obvious test — "the first note is not on beat 1" — merges the last two and
gives 56%, making anacruses more than four times as common as they are. The
distinguishing half is the arrival, and it is also what the generator has to
force.

Swing is similarly a minority: 9 of 84 QC sections (10.7%, ratios 0.51–0.66),
and 2.4% of the 26,175-entry Hooktheory release. Neither is a default.

Swing is applied as a **render-time warp** rather than baked into the records,
because every analysis module in the project reads `bar`/`beatInBar`: a swung
record would hand `nct_classify` a metrical position its accent table has no
name for and make `motif.cell_features`' onset quantisation lossy. The warp is
piecewise linear per beat, continuous and monotonic, so it cannot reorder
onsets or invert a note, and beat boundaries are fixed points — which is what
keeps chords under the melody they were written against.

Its cost was measured rather than assumed, because `hitmetrics` scores the
rendered MIDI and therefore does see swing. Over 10 generated sections,
`syncopation_index`, `onset_density`, `mean_legato_ratio` and `pct_staccato`
stay 10/10 in band at every ratio; **`dur_cv` drops to 9/10 at ratio 0.66**,
because compressing the first half of each beat and expanding the second turns
uniform durations bimodal.

---

## 12. Phase 5 — the search, and the negative result the instrument was built to find

Phase 5 is beam search over phrase slots, plus the overfitting instrumentation
the roadmap mandated "from day one so overfitting is visible immediately rather
than in six months". It took one run. All figures **(measured)** on 2026-08-02,
`scripts/search.py`, suite **634 → 652 passed, 2 skipped**.

**Phase 5's exit criterion is not met, and that is the finding.** The criterion
is "a candidate family generated unattended; held-out metrics do not degrade
relative to optimized ones". The first half holds — 12 of 12 members, 0
rejected, unattended. The second half does not.

### 12.1 The seam is exact, and proving it took fixing a bug first

A beam that commits phrase by phrase feeds each committed phrase back as
`prefix`. That seam already existed for `motif.develop`'s tail variation, and it
carries the PPM contexts, the previous pitch, the running range and the leap
budget. What it did **not** carry correctly is phrase membership.

`sample_pitches` sets `phrase_prev = chosen[-1][0] if n_prefix else None`, i.e.
the prefix's last pitch is treated as being in the same phrase **unconditionally**
— correct for a tail variation held mid-cell, wrong across a phrase rest. Over 40
seeds, 33 put a strong beat immediately after a 12-bar section's first phrase
rest, and the prefixed call leaked the previous phrase's last pitch into the NCT
check on **33 of 33**, while the identical un-split call computes `None` at every
one. A dissonance could be prepared or resolved across a gap `nct_classify`
refuses to look over. Both calls return a legal melody, so nothing complained.

Fixed by deriving `prefix_ends_phrase` with the same gap rule `ends_phrase` uses,
so the two ends of a boundary cannot disagree. After the fix, **33/33 → 0/33**,
and a width-1 single-proposal beam is **byte-identical** to an un-split call on
4/4 seeds — which is the real proof, and is now the first test in
`tests/test_search.py`.

### 12.2 The shipped scorer faked four zeros, and the objective scored them

`hitmetrics.melody_metrics` emitted a literal `0` for `pct_stepwise_or_repeat`,
`pct_repeated_notes`, `mean_abs_interval` and `pitch_range_semitones` when there
were no intervals — three lines below `_articulation_metrics`' own comment
declaring the opposite convention ("Omit rather than emit a fake 0.0 -- same
'skip, don't fake a value' convention drum_metrics() and dynamics_metrics()
follow").

`search_objective.band_hinge` skips **absent** metrics by contract and **scores**
fake ones. On a one-note fragment that single `pct_stepwise_or_repeat`
placeholder sat 8.01 sigma below its band floor and contributed **10.216 of a
14.335 objective total — 71% of the objective, from a metric with no input.** The
finished 72-note melody scored 2.671.

Now omitted, `leap_anomaly_count` included for consistency. Nothing changes at
full length: `analyze()` requires ≥8 melody notes, all five keys are present
whenever `len(mono) ≥ 2`, and the composite already renormalises over metrics
actually present. `track_v9.mid` still scores 0.88 and a generated song 0.989.
The two tests that pinned the old behaviour were *characterization* tests — the
footgun one's own comment called the all-zero dict "quietly returns an all-zero
dict instead of ever surfacing 'there was no melody here'".

### 12.3 Scoring a prefix against SECTION_TARGETS is length-confounded

Three of the section bands are **extensive** statistics that accumulate with
length, so a prefix is charged for being short. Measured over 24 seeds:

| prefix | mean objective | sd | P(out of band): pitch_range | arch_score |
|---|---|---|---|---|
| k=3 | 8.463 | 9.923 | 0.92 | 0.00 |
| k=10 | 3.533 | 0.992 | 0.50 | 0.25 |
| k=50 | 2.709 | 0.152 | 0.00 | 0.58 |

`arch_score` is the worst: with one phrase it is ternary `{-1, 0, +1}` and only
`0` is inside the `(-0.25, 0.33)` band, so it contributes **0.700** of hinge cost
at slot 1 against **0.056** at slot 4.

Restricting the per-slot hinge to the intensive (rate-like) metrics removes
**71%** of the confound — the slot-1-to-slot-4 mean gap falls **0.627 → 0.181**
and `P(a slot-1 candidate beats a slot-4 one)` moves **0.304 → 0.399** against a
length-neutral 0.500. Normalising cannot fix it: `r(len, total)` is only −0.265
while the total's sd collapses **65×**, so there is no divisor. The extensive
bands are applied once, on the finished section.

Consequence for the beam: **rank cutoff, never value cutoff.** At a threshold of
3.2 a fixed value prunes 62% of slot-1 and 6% of slot-4 candidates from the same
generator.

### 12.4 The metric split, and why one canary is deliberately entangled

Over **960 candidates** (20 seeds × 48; n=40 gives the wrong answer — the same
quantities read max|r| 0.32–0.35 there with leave-one-out R² as low as −11.5):

| held out | max abs(r) vs any optimized signal | R² on all of them |
|---|---|---|
| `arch_score` | 0.098 (`ppm_mean_ic`) | 0.028 |
| `hook_onset_fraction` | 0.097 (`mean_legato_ratio`) | 0.028 |
| `pct_repeated_notes` | **0.563** (`mean_abs_interval`) | **0.382** |

The five metrics the rhythm sampler accepts on (`onset_density`,
`syncopation_index`, `dur_cv`, `mean_legato_ratio`, `pct_staccato`) are
disqualified as canaries outright: 100% in band on all 960, because a draw that
missed was rejected. A gauge whose needle is welded reads "safe".

**The third canary is entangled on purpose, and this is the load-bearing
argument.** A canary chosen for independence from everything the search touches
is, by the same token, one the search has almost no lever on — the "instrument
reads as safe when it is blind" failure re-entering through the door
decorrelation opened. The evidence is in the split's own numbers: pushing
selection from the 960-candidate pool to its top 2% moved the *clean* held-out
composite by **−0.0104**, an effect **7× smaller** than the pool's own held-out
sd of 0.0739. Goodharting bites when proxy and goal share a latent cause the
search severs, and a canary with no shared latent cause cannot see that happen.
So `pct_repeated_notes` is held out **because** it is entangled — its correlate
stays optimized, and it is already the metric a shipped generated song misses,
at 0.151 against `(0.19, 0.47)`. Its r is printed beside it on every run.

### 12.5 The first A/B was confounded by its own control

The obvious Phase 4 arm is `melody_gen.generate_best` — it is what `compose.py`
ships. But it ranks on `n_metrics_out_of_band` against the **full**
`SECTION_TARGETS`, so it is *optimizing* `arch_score` and `pct_repeated_notes`,
two of the three canaries. An A/B between an arm that can see a held-out metric
and one that cannot does not measure search structure; it measures which arm was
allowed to look, **and it reports the honest arm as the one that games**:

| | unmatched control | matched control |
|---|---|---|
| `arch_score` \|z\| rejection → beam | 0.299 → 1.015 (**3.4×**) | 0.450 → 1.015 (2.3×) |

Roughly **40% of the apparent regression was the confound.** `search.py` now
carries `rejection_section()`, which draws whole sections at the *same* draw
budget and ranks them with the *same* objective and the *same* held-out set, so
the only difference left is the thing under test.

### 12.6 The result: the beam buys 2% and pays for it out of a blind spot

8 seeds, width 3, 4 proposals, both arms matched:

| | rejection (matched) | beam (Phase 5) |
|---|---|---|
| optimized: metrics out of band | 0.000 | 0.000 |
| optimized: objective | 2.2828 | **2.2305** |
| held out `arch_score` \|z\| | 0.4496 | **1.0152** |
| held out `hook_onset_fraction` \|z\| | 1.0149 | 1.0170 |
| held out `pct_repeated_notes` \|z\| | 1.4602 | 1.3545 |
| corpus log-lik z (held-out folds) | −0.4072 | **−0.5547** |

**A 2% objective improvement, bought with a 2.3× increase in `arch_score`'s
distance from the corpus.** One canary degrades materially, one is flat, one
improves slightly. The held-out log-likelihood moves the same way: the beam's
output is *more* predictable than the corpus is, not less.

The mechanism is legible and it is structural, not a tuning error.
`arch_score` is a per-**phrase** shape; the beam commits phrase 1 before it has
seen phrases 2–4, while whole-section rejection can trade a weak phrase against
a strong one. Greedy commitment is the whole idea of a beam, so this is a cost of
the method rather than of this implementation.

Two things were tried and did not fix it:

* **Ranking slots by the IC *profile* rather than the objective total.** With
  every metric in band the hinge is 0 and the total reduces to "minimise mean
  IC" — the trap `generate_best`'s docstring already records. Switching to
  `ic_profile.profile_cost` (legitimate here only because a beam slot is a
  *closed* phrase; on a truncated one the same cost swings by up to **2.44** on
  identical music) moved `arch_score` \|z\| **1.0772 → 1.0152**. Kept, because it
  is the more defensible ranking, but it is not the cause.
* **Removing selection entirely.** At width 1 / 1 proposal the beam's
  `arch_score` \|z\| is 1.3062 — identical to an unselected single draw. So the
  chaining contributes nothing and **selection is the cause**, which is the
  finding rather than a bug.

### 12.7 What this does and does not license

It does **not** license deleting the beam. It emits a candidate family
unattended, it holds the hook identical by construction (Phase 4's criteria are
re-derived from Phase 5 output and still pass), and it is the only path to
"final note-level refinement with the hook locked". What it licenses is refusing
to call Phase 5 done, and refusing to put a beam-searched track forward as
better than a rejection-sampled one on this evidence.

**The honest headline: at an equal draw budget, phrase-by-phrase beam search
buys almost nothing over whole-section rejection sampling on this objective.**
The roadmap's own framing is the right one — this is exactly the "search is
gaming, visible immediately" signal the instrumentation was mandated to produce,
and the instrument produced it on its first run against its own author's design.

### 12.8 Two limits stated rather than fixed

* **The corpus log-likelihood is not an independent canary and is reported as
  one anyway, with the caveat attached.** `data/ppm_model.json` is trained on all
  84 QC sections including the held-out 19 (558 of 558 holdout-unique order-4
  contexts present; holdout IC 0.5841 against 0.6518 for its own training
  sections — *no generalisation gap at all*), so the objective's PPM term is
  in-sample. The instrument therefore scores against 5 disjoint fold models the
  search never saw. But a held-out PPM still correlates **r = +0.9324** with the
  in-sample term across 40 melodies. A flat held-out log-likelihood is not
  evidence against gaming; the honest content is the +0.057 bits/note
  generalisation gap it exposes.
* **One fold is not an instrument.** The same 70-note candidate scores **2.5055
  to 3.2971** bits across the five possible folds — 0.79 bits of pure fold noise,
  larger than any plausible search effect — because the split is by song and a
  fifth of this corpus is four songs, two of which are 62% of its notes. Hence
  the 5-fold ensemble and a z against each fold's own measured reference, never
  raw bits. A bigger single holdout is not the fix; there is no more corpus.

### 12.9 The family's dedup threshold was a guard that could not fire, and was named wrong

`DIVERSITY_MIN = 0.98` rejected **0 of 12** family members on its first run.
Guardrail #7 ("beware guards that cannot fail") says that is not yet a guard, so
the pairwise distribution was measured rather than argued about. Over **91 pairs
of independently seeded hooks** from one 14-member family:

| | min | median | p95 | max | mean ± sd |
|---|---|---|---|---|---|
| combined similarity | 0.303 | 0.433 | 0.489 | **0.535** | 0.432 ± 0.044 |
| contour similarity | 0.215 | 0.397 | 0.472 | 0.506 | 0.391 ± 0.053 |
| a duplicate (or a retimed copy) | — | — | — | **1.000** | — |

Three findings, one of them a correction:

1. **It is a duplicate detector, not a diversity floor.** 0.98 sat ~12.5 sd above
   the mean of the distribution it was screening. Distinct and identical material
   are separated by an empty gap from 0.535 to 1.000, and *any* threshold inside
   that gap behaves identically here. Renamed `HOOK_DUPLICATE_SIMILARITY` and set
   to 0.9 — inside the gap, near its top, because the thing being caught scores
   exactly 1.000 and there is no reason to sit near the 0.535 side.
2. **It still cannot fire on real output, and that is now stated rather than
   implied.** Every family member draws a distinct seed and therefore distinct
   material. So it is exercised directly: one test feeds it a duplicate and a
   retimed copy, another collapses the threshold below every observed similarity
   and asserts the family actually shrinks — which is what proves the rejection
   branch is wired to the threshold at all, rather than being dead code that
   happens never to be reached.
3. **A correction to a claim made while measuring this.** The first reading was
   that combined similarity has a 0.5 floor from `motif.IOI_WEIGHT`, so the
   observed 0.535 max was "barely above the floor". That is wrong. The floor in
   `compose.py`'s docstring applies to A/A′ *development*, where every
   transformation preserves the rhythm and the IOI term is 1.0 by construction.
   Independently sampled hooks differ in rhythm too, so combined runs down to
   0.303 and there is no floor. Contour separates just as cleanly (0.506 vs
   1.000), so nothing hinged on it — but the claim was stated before it was
   checked, which is the failure mode this file exists for.

### 12.10 The fix, and the analytical error that caused the failure

§12.6 recorded the beam degrading held-out `arch_score` while improving its
objective. The diagnosis was greedy commitment; the *cause* was narrower and it
was mine.

**`arch_score` was misclassified as extensive.** `EXTENSIVE` is for bands on
statistics that accumulate with length — `pitch_range_semitones` and
`leap_anomaly_count` genuinely do. `arch_score` does not: it is a **mean over
per-phrase values in {−1, 0, +1}**, which makes it *intensive at the phrase
unit* — the exact unit a phrase-by-phrase beam commits along. What it looked
like at slot 1 was three-valued, and ternary got filed as extensive. The result
was that the beam was blind to the one metric defined precisely where it makes
its decisions, and it drifted on it.

**But the obvious fix is a trap, and the measurement caught it before the code
did.** Scoring the band per slot fails: `(−0.25, 0.33)` is a band on the mean,
so applied to one phrase it admits **only 0**. A search told to hit it per
phrase drives every phrase neutral, averages exactly 0.0, lands dead centre of
the band — and has deleted phrase shape from the music, scoring best exactly
where it is worst. The corpus refuses that shape:

| per-phrase value | count | share |
|---|---|---|
| arch (+1) | 60 | **17.8%** |
| neutral (0) | 242 | **71.6%** |
| valley (−1) | 36 | **10.7%** |

338 phrases, 30 songs. Per-phrase mean +0.0710; per-song mean of means +0.0600,
which reproduces `CORPUS_MOMENTS['arch_score']['mu']` exactly and is the check
that this reads the same quantity `targets.py` was built from.

**So the per-slot signal is a distribution target, not a band** —
`arch_shape_cost()`, total variation distance from that mix, scaled so the
all-neutral degenerate optimum costs 1.0 (one band-width of the IC-profile term
it is summed with; calibrated from the measured distribution, not chosen). Two-
sided: too few arches costs exactly what too many does, so it cannot be won by
flattening. Same argument `ic_profile` makes for scoring a shape, same form
`form.cadence_targets` uses for phrase landings. `hitmetrics.arch_phrase_scores`
was extracted so there is one definition of an arch phrase, not two.

#### Did it work? Partly, and the honest answer needs two numbers

**Section unit, 16 seeds, |z| from the corpus mean:**

| arm | before | after |
|---|---|---|
| no selection (1 draw) | 1.3071 | 1.3071 |
| matched rejection, 12 draws | 1.2272 (0.94×) | **0.8889** (0.68×) |
| beam w=2 k=2 | 1.2316 (0.94×) | 0.9130 (0.70×) |
| beam w=3 k=4 | 1.5535 (**1.19× — degrading**) | **1.0280** (**0.79× — improving**) |

**The sign reversed.** The beam went from 19% worse than doing nothing to 21%
better.

**Song unit, 8 seeds, matched arms:**

| | before (rej → beam) | after (rej → beam) |
|---|---|---|
| optimized: metrics out of band | 0.000 → 0.000 | 0.000 → **0.250** |
| optimized: objective | 2.2828 → 2.2305 | 2.4029 → 2.2852 |
| `arch_score` \|z\| | 0.4496 → **1.0152** | 0.5627 → **0.7627** |
| held out `hook_onset_fraction` \|z\| | 1.0149 → 1.0170 | 1.0212 → **1.0170** |
| held out `pct_repeated_notes` \|z\| | 1.4602 → 1.3545 | 1.6753 → **1.4419** |
| corpus log-lik z | −0.4072 → −0.5547 | −0.3255 → **−0.4934** |

#### Why this is not "burying the failure by optimising the failing metric"

That is the single most suspicious move available and it deserves the scrutiny,
so the argument is stated rather than assumed. Two independent pieces of
evidence:

1. **The canaries that did not move stayed clean.** `hook_onset_fraction` and
   `pct_repeated_notes` were held out before the change, are held out after it,
   and the change did not touch them. If the blind spot had merely relocated, it
   would relocate into these. It did not — one is flat and one improved. This is
   the actual test, and it is now asserted in `tests/test_search.py` with a
   bound that must not be widened to make it pass.
2. **The music changed.** A pure relabel leaves `arch_score` where it was and
   stops reporting it. Instead the beam's own arch \|z\| improved 1.0152 →
   0.7627, and at the section unit the sign of the effect reversed. Same metric,
   same seeds, same code path as the failure. `arch_score` is still reported on
   every run as `tracked`, explicitly labelled *in the objective, not a canary*.

#### Three residuals, none of them fixed

* **The beam still lags the matched control on arch** — 0.7627 against 0.5627 at
  the song unit (1.36×), 1.0280 against 0.8889 at the section unit (1.16×). Both
  now beat doing nothing, so the drift is neutralised rather than eliminated.
  Greedy commitment still costs something.
* **The corpus log-likelihood still drifts the same way** — −0.3255 → −0.4934.
  The beam's output remains more predictable than real songs are, and nothing in
  this fix addressed that. It was never part of the exit criterion, which is a
  fact about the criterion.
* ~~**A new regression, paid for the fix:** the beam now averages 0.250 metrics
  out of band per section where it averaged 0.000. The arch-shape term sometimes
  buys phrase shape with a band miss.~~ **WRONG — corrected in §12.11.** The
  0.000 was 0.000 because nothing was looking. All 6 of the 24 misses are
  `arch_score` itself, which was not in `OPTIMIZED` before the fix and therefore
  could not be counted as a band miss. The music improved over the same interval
  (\|z\| 1.0152 → 0.7627); only the counter changed.

### 12.11 Two corrections to §12.10, both from measuring it again

**The "new regression" was an artefact of the metric becoming visible.** Named
at the song unit, 8 seeds, 24 variant-0 sections:

| arm | misses | which |
|---|---|---|
| rejection (matched) | 0 / 24 | — |
| beam | 6 / 24 | **`arch_score`, all six** (Chorus 3, Verse 2, Bridge 1) |

Before the fix `arch_score` was in `HELD_OUT`, so `score_section` never counted
it and the beam scored 0.000 by not being asked. Adding it to `OPTIMIZED` is
what made its misses countable. So this is not a trade of phrase shape against
some other band — it is the **same residual as the 1.36× \|z\| gap, seen through
a different instrument**: the matched control can select directly on `arch_score`
across 12 whole-section draws, and a beam that has already committed phrase 1
cannot. Two residuals collapse into one.

**The per-slot distribution term does earn its place, and 16 seeds said it did
not.** A first ablation at 16 seeds read 2 band misses against 1 and mean \|z\|
1.0116 against 1.0280 — i.e. the term looked useless or mildly harmful, and the
whole improvement looked attributable to putting the band in the final gate. At
48 seeds:

| | arch band misses | rate | mean \|z\| |
|---|---|---|---|
| per-slot arch term OFF | 5 / 48 | 10.4% | 1.1900 |
| per-slot arch term ON | **1 / 48** | **2.1%** | **1.0028** |

So the fix decomposes: the final gate carries 1.5535 → 1.1900, and the per-slot
distribution term carries 1.1900 → 1.0028 while cutting band misses **5×**. Both
halves are load-bearing. The n=16 reading was noise, which is the second time in
this phase a sample that felt adequate gave the opposite answer — the first was
the n=40 correlation screen that needed n=960 (§12.4).

### 12.12 The beam's objective advantage is not robust to form length

Found by a test precondition failing, and worth more than the test was. Building
Phase 6.3 pushed `test_the_canaries_hold_while_the_objective_improves` over the
house runtime budget (21.9 s against ~15 s), so it was moved to the cheaper
4-section `short` template — and the assertion "the beam improves the objective"
immediately failed. Measured at 4 seeds, width 2, 2 proposals:

| template | sections | rejection | beam | beam better? |
|---|---|---|---|---|
| `verse-chorus` (default) | 6 | 2.6059 | **2.5774** | yes |
| `short` | 4 | 2.4414 | **2.4914** | **no** |

So the 2% objective win recorded in §12.6 and §12.10 is a fact about the default
form, not about the beam. On a shorter form the beam is *worse* than
whole-section rejection at the same draw budget. The mechanism is not
established — the `short` template differs in having two materials rather than
three and no Bridge, and the Bridge is the one section that draws its harmony
with `prefer="surprise"` — so this is recorded as measured and unexplained.

**It was tempting to keep the default template and eat the runtime, which would
have hidden this.** The test now asserts only the exit criterion (the canaries),
states in a comment that it deliberately does not assert the objective
advantage, and says why. A test that picks its own configuration until it passes
is worse than no test.

---

## 13. Phase 6.3 — the ear said harmony, and it was right

**Result 2026-08-02: 6 of 6 correct, exact binomial p = 0.016.** The generated
material is distinguishable from real charting songs by a listener who was given
no rendering cue. That is the expected outcome and it is not the finding.

**The finding is the reason column, and it is nearly unanimous.** Reviewer's
verbatim reasons, all marked *certain*:

| pair | verdict | reason |
|---|---|---|
| 1 | correct | "the harmony is just better, more pleasing" |
| 2 | correct | "there's a style from old versions of the app and A matches that style" |
| 3 | correct | "the harmony is great and pleasing compared with the other" |
| 4 | correct | "the harmony is more pleasing" |
| 5 | correct | "the harmony is more pleasing" |
| 6 | correct | "even without a melody the chords just sound better" |

**Five of six cite harmony. Not one cites melody.**

### Why that is the most expensive sentence in this repo

Essentially the entire generative effort has gone into melody. `ppm_surprisal.py`
is an 8-viewpoint variable-order PPM; `nct_classify.py` is a non-chord-tone
resolution grammar run as a generation constraint; `motif.py` is a
corpus-weighted transformation algebra; `ic_profile.py` shapes where surprise
falls within a phrase; `form.py` conditions cadence landings on section type;
all of Phase 5 is a beam search over *pitch*. Harmony is
`harmony_gen.sample_loop()`: pick one of **14** observed 4-bar diatonic loops,
score it with a bigram prior, repeat it unchanged for the whole section.

Two limits, both measured, and together they are most of the gap:

| | generator | validated corpus (30 songs, 1,408 chord events) |
|---|---|---|
| chord types | **triads only** (`harmony_gen.TRIAD = 5`, and `chord_at_for_loop` hands the sampler `(degree, 5)` unconditionally) | triads 906 (64.3%), **sevenths 427 (30.3%)**, ninths 35, elevenths 39, thirteenth 1 — **35.7% are not triads** |
| vocabulary | diatonic only; `excluded_prior_mass` drops `II, bIII, bVI, bVII, other` | **17.8% of the chord prior's unigram mass** is in exactly those excluded labels |
| harmonic rhythm | one chord per bar, fixed | free |
| repetition | one loop, repeated unchanged per section | free |

So a listener hears triads where the record has sevenths, in 36% of chord
events, over a loop that never varies. "Pleasing" is a precise description of
that difference.

### The metrics were not merely silent — they were confidently wrong

This is the Goodhart gap made concrete, and it is worse than a blind spot. The
two harmony metrics both sit comfortably in band against the 147-song holdout:

    mean_chord_surprise   band 2.93-4.69   holdout coverage 75%
    n_unique_chords       band 3-8         holdout coverage 69%

Both measure the chord *sequence* — which degrees, in what order, how surprising
the transitions. Neither can see chord *quality*, because `chordType` never
enters either of them. A generator that emits the corpus's most idiomatic
progressions as bare triads scores well on both and is identified instantly by
ear. No amount of coverage, calibration or held-out log-likelihood would have
surfaced this; a person did, in five minutes.

### What this licenses, and what it does not

It does **not** license "the melody work was wasted". The test cannot separate
melody quality from harmony quality when harmony is the louder defect — melody
may be equally weak and simply masked, and pair 6 is a warning in that direction:
the *real* clip there had 23 melody notes to the generated clip's 53, and won
anyway.

It does license **stopping melody work until harmony catches up**. The next
piece of generative effort belongs in `harmony_gen.py` — seventh chords first,
since they are 30.3% of real chord events and the single largest measurable gap,
then non-diatonic degrees, then harmonic rhythm. `voice_leading.py`'s DP already
handles four-note voicings, so the realisation layer is not the blocker; the
sampler's `TRIAD` constant is.

### Sample-size honesty

Six pairs, one listener, one sitting. That is enough to establish
distinguishability (p = 0.016) and **not** enough to rank the causes: "five of
six said harmony" is five observations. The stated reasons are a hypothesis with
strong convergent support from the vocabulary measurement above, not a measured
effect size. A second listener, or a pair set where harmony is held constant and
only melody varies, would test it properly.

### 13.1 Sevenths, and why the metrics agreeing proves nothing

Acting on §13: `harmony_gen` now samples chord QUALITY, not just degree.

**The whole stack below the sampler was already ready**, which is this repo's
oldest recurring finding in a new place. `nct_classify.chord_pc_factors()`
returns four factors for `chordType=7` (and five for 9) and always has;
`voice_leading.voice_progression()` voices a four-note chord correctly with no
change (checked directly: G7 → [50, 53, 55, 59]). The only thing standing
between this project and 30% of its corpus's harmony was `TRIAD = 5` written
into `chord_at_for_loop()` and `voice_loop()` as a constant. The analyser had
outrun the generator by two years of chord vocabulary.

**Quality is conditioned on degree, because the corpus is emphatic that it
must be.** Sampling at the pooled 30.3% would put sevenths on the leading-tone
chord as often as on the supertonic:

| degree | n | P(7th) | | degree | n | P(7th) |
|---|---|---|---|---|---|---|
| 1 | 461 | 26.9% | | 5 | 210 | 36.2% |
| 2 | 150 | **49.3%** | | 6 | 151 | 27.8% |
| 3 | 80 | 18.8% | | 7 | 58 | **5.2%** |
| 4 | 298 | 31.2% | | | | |

A 9.5× spread. `corpus_quality_profile()` measures it at run time from the same
sidecars `derive_targets.py` uses, restricted to {triad, seventh} and
renormalised — the 5.4% extension mass is redistributed rather than silently
becoming triads, which slightly inflates sevenths on degree 7 (6.8% against a
true 5.2%) and is stated rather than absorbed.

**Result: the generator emits sevenths at 28.8% over 288 chord slots in 24
songs, against the corpus's 30.3%.**

#### The metrics did not notice, and that is the point

Measured over 8 seeds, sevenths forced off against sevenths on:

| | triads | sevenths |
|---|---|---|
| composite score | 0.9912 | 0.9899 |
| `mean_chord_surprise` | 3.0416 | 2.9933 |
| `n_unique_chords` | 4.0000 | **4.0000** |
| `chromatic_chord_share` | 0.0000 | 0.0000 |
| `pct_repeated_notes` | 0.1618 | 0.1575 |
| `arch_score` | −0.0733 | +0.0222 |

`n_unique_chords` is identical to four decimal places because it counts distinct
chord *degrees*; adding a seventh to every one of them changes nothing it can
see. This is §13's diagnosis reproducing on demand.

**So this change has no metric evidence for it and cannot have any.** The defect
was found by ear and the fix can only be confirmed by ear. A composite that
moved 0.9912 → 0.9899 is not a regression and not an improvement; it is the
suite being blind in exactly the way that made this necessary. Anyone reading
this later should resist the temptation to cite the numbers above as validation
— the honest status is **implemented, corpus-calibrated, and unverified**, and
it stays that way until a second blind A/B is run.

#### What is still missing from harmony

Sevenths were the largest single gap and are not the only one. Untouched:
**non-diatonic degrees** (17.8% of the chord prior's mass, still excluded),
**harmonic rhythm** (one chord per bar, fixed -- addressed in 13.3),
**inversions** (the corpus sidecars record 0, so there is nothing to fit),
**extensions** (5.4%), and the fact that one loop repeats unchanged for a whole
section.

### 13.2 Round 2 of the blind A/B, and the instrument wearing out

4 of 4 correct, exact binomial **p = 0.062**. Two of the six pairs went
unanswered, and a short sheet is a weaker test rather than a cleaner one, so the
p-value is reported at n=4 and not padded out to n=6.

A perfect score that misses p<0.05 is not the same event as a near-chance score
that misses it, and `listen_ab.py` used to report both with one sentence
("Not distinguishable at this sample size"). At n=4 the floor is 0.5^4 = 0.062,
so no listener however good can clear 0.05 — the sheet is too short to prove
what the listener demonstrated. That branch is now split, because reading 4/4 as
"no difference detected" would have been the most flattering possible misreading
of the generator's position.

**The reasons changed, and that is the actual result.** Round 1: five of six
cited HARMONY, none cited melody. Round 2, verbatim: *"i recognize the melody"*,
*"i recognize the melody"*, *"i recognize A from another test"*. Three of four
answers are RECOGNITION, and recognition carries no information about generation
quality whatsoever — the corpus side is famous chart material (Flowers, Houdini,
Exes, Training Season) and knowing the song is a discriminator that would work
against a perfect generator.

So the A/B in its current form is close to exhausted as an instrument. Once
harmony stopped being the free tell, the listener fell back on a cue the test
was never meant to offer. A round 3 that means anything needs corpus clips the
listener cannot name — deeper cuts, or non-hook sections, or transposition. That
is a change to the harness, not to the generator, and it is not made here.

Round 2 does NOT establish that sevenths helped. It is consistent with them
having helped, having done nothing, or having helped while something else got
worse. §13.1's status is unchanged: implemented, corpus-calibrated, unverified.

### 13.3 Harmonic rhythm, and a one-bar rotation that shipped

**The generator played one chord per bar because a `setdefault` was throwing
away the evidence that it should not.** `corpus_loops()` claimed in its
docstring to skip sections whose bars carry more than one chord. It did no such
thing: it kept the bar's first chord and silently dropped the rest — 46 of 306
events, **15.0%**. The docstring described a filter nobody had implemented, and
the dropped events were invisible to every downstream number.

Measured on the qc-passed major 4/4 corpus: **12.7%** of 260 bars carry more
than one chord, across **10 of 30** sections.

**The obvious model is wrong, and the corpus says so at p=0.0001.** Flipping a
12.7% coin per bar predicts 10.1 split-free sections; there are **20**. Monte
Carlo, N=200,000: P(>= 20 split-free | independent bars) = **0.0001**. Splitting
is a section-level habit — *i-had-some-help* does it in all three of its
sections (57%, 50%, 57%) while two thirds of the corpus never does it at all. A
pooled rate would have given every generated song a little syncopation and no
song a lot, which is the one shape the corpus never takes.

So the model is two-level: P(section splits) = 10/30, then P(bar splits |
splitting section) = 33/93, with the onset pattern drawn from the five shapes
observed — `(0,2)` x13, `(0,1.5,3.5)` x12, `(0,1.5)` x5, `(0,3)` x2,
`(0,1.5,3)` x1.

**Rearticulation needed its own number.** Of 46 within-bar transitions, 8
(17.4%) restate the same degree. The bigram prior gives self-transitions a mean
of 1.3%, so drawing the second chord from it would emit them 13x too rarely —
P(>= 8 | prior) = **1.4e-07**. A chord restruck on beat 3 is a rhythmic event
and the prior only ever saw harmonic ones.

Emitted: pooled bar split rate **11.9%** against the corpus's 12.7%, pattern mix
within 5 points on every shape. The section-level rate reads 28.7% against
33.3%, which is arithmetic rather than error — a 4-bar loop at the 35.5% bar
rate shows no split at all 17% of the time, so 0.333 x 0.827 = 0.276 is what a
correct sampler emits at this length. It is inside the corpus figure's own 95%
CI of [0.165, 0.502]; 10 of 30 has a standard error of 8.6 points. Not tuned up
to close the gap, because dividing by a manifestation probability fits a
correction to n=30.

#### The bug this uncovered

`loop[bar % len(loop)]` cannot express two chords in one bar. Replacing it with
a time-indexed schedule meant touching both readers — the melody's `chord_at`
and the voicing — and that is when a **shipped** defect became visible.

For a pickup bar, `compose()` rotated the melody's `chord_at` back one bar so
the loop lands under the arrival rather than under the anacrusis. `voice_loop()`
was never told. **On every pickup section the melody was written against
IV-I-V-vi while vi-IV-I-V sounded underneath it** — a different chord in every
single bar.

    pickup sections                                    9 of 36   = 25%
    bars in them where melody and chords disagreed     114 of 114 = 100%

A quarter of all sections, every bar. Nothing raised, because both halves were
independently self-consistent; only comparing them shows it. The rotation is now
recorded as `harmonyOffset` on the section and both readers consume it, so there
is no path that rotates one without the other.

This is a plausible contributor to §13's finding that the ear picked harmony
every time — but it is not established as the cause, and the sevenths change is
confounded with it. Neither can be credited until a round 3 on a harness whose
corpus clips are unrecognisable.

#### Determinism, nearly lost

The passing-chord draw iterated `diatonic_labels()`, which returns a **set**.
Set order over strings varies with PYTHONHASHSEED, so seed 11 composed 473, 474
and 477 notes on three consecutive runs of identical code. `search.family()`
states that a caller re-running with the same seed must get the same family or
the ear gate is comparing different things — this would have quietly broken
that. Now sorted by degree, with a test that shuffles the label order and
asserts the draw is unchanged.

### 13.4 Non-diatonic degrees: mixture emitted, secondary dominants refused

The 17.8% figure that motivated this pointed at the wrong thing twice.

**First, the prior overstates it.** `excluded_prior_mass()` puts 17.8% of
unigram mass on `II`/`bIII`/`bVI`/`bVII`/`other`, and the arithmetic is right,
but `chord_prior_2020s.json` pools major and minor songs — its unigram carries
`i`, `iv`, `v`, `III` and `VII` beside `I` and `IV`. In a minor-key song bIII,
bVI and bVII are *diatonic*. Reading a major-key borrowing rate off that counts
ordinary minor-key writing as mixture. Measured mode-correctly on qc-passed
major 4/4 sections instead: **13 of 481 chord events (2.70%)**, every one of
them a minor iv, in two songs. The rate is taken from there; the *choice* of
which borrowed chord suits a context is left to the prior, which has full
bigram coverage (16 in, 16 out) for each label.

**Second, non-diatonic degrees are not what the corpus filter is mostly losing.**
`corpus_loops()` rejects a whole section for one offending chord. Sized:

    qc-passed major 4/4 sections                45
    currently usable                            30
    allow borrowed        -> 31   (+1)
    allow applied         -> 32   (+2)
    allow rests           -> 38   (+8)   <-- the actual gate
    allow all three       -> 45  (+15)

**Rests** — a bar with no chord — block more than twice as many sections as
borrowed and applied combined. That is a harmonic-rhythm question, not a degree
question, and it is not addressed here; recording it so the next pass aims at
the right thing.

#### What is emitted

`bIII`, `bVI`, `bVII` and `iv` as mode mixture, verified to spell the chords
they name in a major key with tonic C: Eb-G-Bb, Ab-C-Eb, Bb-D-F, F-Ab-C, each
differing from the diatonic chord on the same degree. Emitted at 2.7% against
the corpus's 2.70%. Mixture is a *substitution* — bVII sits on degree 7 where
the V it replaced sat on 5 — so `sample_loop` now reports `diatonicLoop`
alongside `loop`, keeping `corpusCount` and `meanBits` attributable to a
progression that was actually observed rather than to one the sampler invented.

Borrowed is sampled BEFORE quality, because it can change which degree a slot
holds and quality is conditioned on degree. The other order would condition on
the degree the slot was about to stop having.

#### What is refused, and why that is not conservatism

`II` is the single largest excluded label at 6.2% of prior mass, and it stays
excluded. `hookpad_to_midi.py` does not model tonicization — it prints

    WARNING: chord has 'applied'=5 (secondary function); rendering as a plain
    diatonic/borrowed chord on the written root

and `chord_pc_factors()` matches that deliberately so analysis agrees with what
sounds. Measured: degree 2 with `applied=5` returns [2, 5, 9] — D F A, a plain
ii — where V/V in C is D F# A. **A generated applied chord would be a diatonic
triad wearing a label.** It would move the chord-prior score without changing
one pitch, which is Goodharting the metric by construction. Doing it properly
means teaching the renderer to tonicize, which changes how the corpus itself is
rendered and analysed. A test asserts the two spellings are still identical, so
this exclusion fails loudly if that ever changes.

#### The seam this needed

`chord_at(bar, beat)` returned `(degree, type)` and `melody_gen._chord_record()`
hardcoded `chordBorrowed: None`. A borrowed iv and a diatonic IV share a root
and a type and differ by one pitch class, so mixture would have reached the
accompaniment and never the melody — the pickup bug of §13.3 in a second place,
found this time before it shipped rather than after. The contract is now a
3-tuple, optional so existing callers are untouched, and `prev_prepared` in the
NCT rules compares `chordBorrowed` too: without it, IV followed by a borrowed iv
reads as a repeated chord and skips the preparation requirement.

**Unverified by ear, like §13.1.** Composite and `n_unique_chords` cannot see
mixture any better than they could see sevenths.

### 13.5 Edge rests, and the six songs the harmony actually comes from

§13.4 sized the corpus filter and found the dominant exclusion was not a degree
at all: **rests blocked +8 sections against borrowed's +1 and applied's +2.**
This closes that.

**Every chord rest in the qc-passed major corpus is a section's first event or
its last.** All 8 of them, in 8 different sections, none in between:

    5 leading   bar 0 beat 0, harmony enters on bar 1
    3 trailing  the final bar, harmony drops out

That is not a hole in a progression, it is a section boundary. Rejecting the
whole section for one threw away 8 sections of loop vocabulary for a reason
having nothing to do with the chords. Edge rests are now trimmed; an INTERIOR
rest still disqualifies the section, because it genuinely is a hole in the loop
and this corpus contains no evidence about what to do with one. A test asserts
the interior count is still zero, so the premise fails loudly if it stops
holding.

Result, strictly additive:

    usable sections   30 -> 38     4-bar windows   36 -> 54  (+50%)
    distinct loops    14 -> 17     loops lost      none

#### The re-base that had to be scoped

Leading rests occupy all of bar 0, so the loop starts on bar 1 and keeping the
original numbering slides every non-overlapping window one bar off the
progression the section plays. So the grid is re-based to the first sounding
chord — **but only for a section whose leading rest was actually removed.**

Re-basing unconditionally was the first implementation and it was wrong in a way
worth recording: 12 rest-free sections also have their first chord on bar 1, and
shifting those too took the vocabulary from 14 distinct loops to **13**. Loops
were being lost while sections were being gained — an unmeasured change riding
as a silent passenger on a measured one. The scoped version loses nothing.

#### What this exposed, which matters more than the fix

Only **27 of the 38** usable sections yield a single 4-bar window, and they come
from **6 songs**:

    chappell-roan               24 windows   44.4%
    huntr-x                     13           24.1%
    shaboozey                    7           13.0%
    taylor-swift                 5            9.3%
    post-malone-morgan-wallen    4            7.4%
    rose-bruno-mars              1            1.9%

**Every generated song's harmony is drawn from a distribution where one artist
is 44% of the mass and two are 68%.** The corpus is 30 songs; six of them decide
what chords the generator can write.

This reframes §13. The blind A/B has been read as "the harmony is missing
colour" — triads, no mixture, one chord per bar — and three of those have now
been addressed. But a six-song loop vocabulary is a different defect entirely,
and it is consistent with the round-1 remark that the output has *"a style from
old versions of the app"*: a recognisable style is what a near-degenerate
vocabulary produces, and no amount of seventh-chord calibration touches it.

Not fixed here, because the fix is not code. It needs more qc-passed sections,
which is a corpus job. Recorded with a test that fails if the population ever
narrows further, so this cannot quietly get worse while looking like progress.

### 13.6 The fourth tell: the A/B was solvable without listening, again

`--obscure` and a register normalisation, but the finding is the audit.

Rounds 1 and 2 of the blind A/B produced 6/6 and 4/4. Both were read as
evidence about the *music*. Auditing the round-2 kit afterwards — the kit was
still on disk, so this is measurement, not reconstruction — found that **five
cheap statistics separated the two sides with no overlap at all**, over six
pairs:

    statistic          real (n=6)     generated (n=6)   separation
    melody top         68..74         65..67            perfect
    chord top          63..76         57..60            perfect
    chord bottom       46..51         36..45            perfect
    melody median      62..69         60..64            6/6 within-pair
    melody bottom      52..63         50..52            6/6 within-pair

**"Pick the higher-sounding one" scores 6/6 without hearing a phrase.** All five
follow from one line:

    compose.render(records, info, tonic_midi=60)

Every generated song is in C with its tonic pinned to middle C, and the melody
window is tonic-relative, so generated melody **cannot** leave 50..67 by
construction. The corpus is in its original keys: 10 distinct most-common pitch
classes across 30 songs, melody medians spanning 57 to 78.

#### This is the fourth time, and the pattern is the point

The kit has now shipped four tells, each found by hand after the listener had
already scored:

    1  the instruments      synth lead (80) against a voice patch (53)
    2  the missing harmony  1 of 6 generated clips had no chords at all
    3  the file sizes       210-306 KB against 356-373 KB, no overlap
    4  the register         five statistics, no overlap

Three were fixed and written up as one-off blunders. They are not: they are one
recurring failure, which is that **nobody checked whether the kit's answer was
in its own numbers before handing it to a listener**. So the fix is not the
transposition, it is `tell_audit()` — it runs at build time over every cheap
statistic and prints any that separates the sides with no overlap.

What it cannot do is stated in its own docstring: it checks the statistics
someone thought to write down, and all four of these were invisible to the
audit that existed when they shipped, because it did not exist. A clean report
means "not solvable by these", never "not solvable".

**And it reports its own null, because a free answer is cheap at small n.**
Splitting 2n exchangeable values into two labelled groups of n, exactly 2 of the
C(2n, n) splits separate perfectly, so one statistic separates by chance with
probability 2/C(2n, n):

    n=3   0.100        n=6   0.0022
    n=4   0.029        n=8   0.0002

Across the ~17 statistics checked that is **1.7 expected false alarms at n=3**
and **0.04 at n=6**. A three-pair kit is not worth auditing and the report says
so in those words. Six pairs — the size the listening test already runs at — is
enough for the audit even though it is nowhere near enough to establish
indistinguishability; the two sample-size questions are different and have
different answers. Without this the audit would have become exactly what it
exists to prevent: a number that looks like evidence because nobody stated what
chance would have produced.

#### Semitone-exact, and that precision is measured

Both sides are now transposed so their melody medians land on a common value.
Quantising the shift to whole octaves sounds like the more conservative choice —
it preserves each clip's pitch classes — and is worse: measured on the round-2
kit it leaves **chord top separating perfectly** (63..70 against 57..60),
because the generated voicing sits at a fixed offset from a fixed tonic. The
exact shift clears all five separations; the octave shift clears three.

One delta for every track, not one per track. Centring melody and chords
independently would flatten the melody-against-harmony relationship, which is
musical content and is the thing under test.

#### Two tells survive transposition, and they are not harness bugs

Reported by the audit rather than normalised away — erasing them would be
erasing the generator's actual behaviour:

- **Chord top relative to the melody median**: real +8..−2 semitones, generated
  0..−5, 6/6 within-pair. Real arrangements put the top of the voicing at or
  above the topline; this voicer sits under it. An arrangement defect.
- **Shortest note**: real ≥ 0.11 s, generated ≤ 0.10 s, no overlap — still a
  free answer after normalisation. See §13.7.

#### Recognition, and what `--obscure` is worth

Three of the four round-2 reasons were "I recognise the melody", which measures
corpus fame rather than generation quality: these are charting songs and the
clip was deliberately the chorus. `--obscure` clips the longest non-hook section
on **both** sides. Both, because a generated chorus against a real verse would
just replace the recognition tell with a structural one — the fourth tell's
lesson applied in advance for once.

Label matching is a substring test, not a prefix test: Hooktheory's labels
include `Chorus-Lead-Out` and `Pre-Chorus-and-Chorus`, both of which carry hook
material and both of which `startswith("chorus")` lets straight through.

**The first version of this used the prefix test and I checked it with the
prefix test**, which reported all 30 songs clean. The first end-to-end run then
returned a chorus. Measured properly: 29 songs have a section with no "chorus"
anywhere in its label, and `tate-mcrae__exes` has only Pre-Chorus / Chorus /
Chorus-Lead-Out — so there are two tiers, the second accepting a *bare*
`Pre-Chorus` (distinct material, a fair second choice) and nothing else. No song
is dropped. The chosen labels across the corpus are Verse 19, Bridge 5,
Instrumental 2, Intro 1, Intro-and-Verse 1, Outro 1, Pre-Chorus 1.

It lowers recognition. It cannot eliminate it, and a listener who names the song
should still say so on the sheet.

#### A trim artefact was corrupting one of the audit's own statistics

Clipping at the section boundary leaves fragments — a note starting 3 ms before
the cut becomes a 3 ms note — and `_trim` wrote them. They are inaudible, so
they are not part of what the listener hears, but they *are* part of every
duration statistic over the clip, and `melody_shortest_note_s` is one of the
tells the audit reports. Measured: an obscure-mode corpus clip came out with a
shortest note of **0.0 s**, which is not a fact about the song. Fragments below
the audibility floor are now dropped rather than written; the floor is
hitmetrics' own, so genuinely short generated notes survive and the §13.7 tell
stays visible. The audit found this, which is the first time the instrument has
caught something before a listener did.

### 13.8 Guardrail #7 has a silent failure mode, and it has been live all along

> *"Beware guards that cannot fail. Before keeping a regression test, break the
> code and confirm it goes red."*

Mutation M8 in this session's batch was reported as **not firing**. The test
looked like a guard that cannot fail, and the correct-looking response was to
weaken or delete it. Both the test and the code were fine.

Python validates a cached `.pyc` against the source's **size** and its **mtime
in whole seconds**. A mutation that changes neither is invisible: the interpreter
serves the cached bytecode and the suite runs the *unmutated* code. M8 swapped

    [s for s in secs if s[0].lower() == "pre-chorus"]
    [s for s in secs if "pre-chorus" in s[0].lower()]

which is **character-for-character the same length**, applied and reverted inside
the same second. Reduced to a two-line module and confirmed directly:

    baseline                          ORIGINAL
    after a same-size mutation        ORIGINAL   <- the edit never landed
    after restore                     ORIGINAL
    different-size mutation           MUTATED    <- lands
    same-size, mtime advanced 2 s     MUTATED    <- lands

Two things make this worse than an ordinary footgun here:

1. **The dangerous direction is the silent one.** A mutation that fails to land
   looks exactly like a test that cannot fail. The failure mode of guardrail #7
   is that it tells you to delete good tests.
2. **The cache is not where anyone looks.** Apple's system Python 3.9 — which is
   what `python3` is on this machine — writes to
   `~/Library/Caches/com.apple.python/<absolute source path>/`, not to
   `__pycache__`. `rm -rf __pycache__` does not clear it, and an hour was spent
   here reading correct source while the interpreter ran different bytecode.

Every mutation result in this repo predating this entry was taken at face value,
and any that used a length-preserving edit could have been wrong. The eight
mutations for §13.6 were re-run under a runner that bumps mtime after every
write; all eight fire, including M8. **Earlier sections' mutation claims have
not been re-verified.** The cheap check is that a mutation which changes the
file's length cannot hit this, and most do.

### 13.7 The generator writes notes shorter than any note in the corpus

Measured over all **6582** QC-corpus melody notes:

    shortest note anywhere        0.0938 s
    notes under 0.10 s            4  (0.06%)
    notes under 0.06 s            0

Generated clips in the round-2 kit had shortest notes of 0.06, 0.06, 0.06, 0.07,
0.08 and 0.10 s — below the corpus floor in every case, with no overlap.

The cause is a conflation of two constants that mean different things:

    hitmetrics.ARTICULATE_DURATION_FLOOR_S = 0.06   what the METRIC rejects
    corpus p0                              = 0.094  what the CORPUS does

`melody_gen` clamps every written duration up to the first one. That is the
pass/fail boundary of `pct_articulate_notes`, a constraint banded at (1, 1) — so
the generator is not writing corpus-like durations, it is **sitting exactly on
the threshold of the gate that checks it**, which is the shape of every
Goodhart failure in this repo. `pct_articulate_notes` reads 1.0 and is
technically correct while the durations are outside anything the corpus does.

Measured and recorded, not fixed here. The fix is a separate write-floor
constant taken from the corpus rather than from the metric, and it interacts
with `pct_staccato` and `mean_legato_ratio` — both banded — so it needs its own
before/after on band compliance rather than a one-line edit riding on this one.

**Fixed 2026-08-05, and the interaction was not the one predicted — see §13.10.**

### 13.9 Auditing the mutation claims: six held, two were guards that cannot fail

§13.8 left a stated debt: *"Earlier sections' mutation claims have not been
re-verified."* Eight docstrings in `tests/` carry a named `Mutation-checked:`
claim. All eight were re-run under a runner that bumps mtime and clears the
cache, each in its own git worktree so the temporary edits could not collide.

    J1  app JS STACCATO_LEGATO_RATIO 0.5 -> 0.7            FIRES
    J2  harmony_gen.sample_qualities -> pooled rate        DOES NOT FIRE
    J3  hitmetrics interval gate -> len(ivs) > 1           FIRES (and only that test)
    J4  listen_ab.normalise -> drop the program override   FIRES
    J5  melody_gen -> revert prefix_ends_phrase            DOES NOT FIRE
    J6  search.phrase_chunks -> cut at a fixed count       FIRES
    J7  search arch cost -> band hinge on the mean         FIRES (at line 447)
    J8  targets pct_stepwise_or_repeat -> (0.999, 1.0)     FIRES (per-metric assert)

J3 and J8 were checked on both halves of their claims and both halves hold: the
`len(ivs) > 1` mutation turns exactly one of 35 tests red, and the band break
fails the per-metric assertion while the aggregate coverage and calibration
assertions stay comfortably inside their bounds, which is the thing that entry
was written to say.

**The runner's own cache-clear was wrong on the first attempt**, and it is worth
recording because it is the same shape as the bug it exists to catch. It guessed
`<apple cache>/<dir>/__pycache__/<stem>.pyc`; the real path has no `__pycache__`
component, because the whole tree is relocated. It was deleting nothing. Checked
against `module.__cached__` and asserted from then on. The mtime bump was doing
all the work, and a cache-clear that cannot clear would have gone on looking
like belt-and-braces indefinitely.

#### J2 — the claim named the wrong function, and the sampler is unguarded

`test_seventh_rate_is_conditioned_on_degree_not_pooled` asserts on
`corpus_quality_profile()`. It never calls `sample_qualities`. Replacing the
per-degree draw with a flat 0.303 leaves **all 38 tests in the file green**.

So §13.1's headline — quality sampled conditioned on degree, a spread a pooled
rate would erase — had a guard on the *measurement* and none at all on the
*sampler*. Now guarded by `test_sample_qualities_conditions_on_degree_not_pooled`,
which drives `sample_qualities` directly over 4000 draws of a ii/vii loop.

**The first version of that guard was itself nearly a coin flip.** It asked
whether each empirical rate sat on its own side of the ii/vii midpoint, and
fired against the pooled sampler by 0.0014 — 0.30275 against a midpoint of
0.30416 — while one draw's standard error at n=4000 is 0.0073. A pooled rate
lands *on* the midpoint by construction, so that test would have passed or
failed on the seed. The gap between the two rates does not: pooling drives it to
0 ± 0.010 against a corpus spread of 0.472. Asserted on the spread, which is a
~24σ margin in both directions.

#### J5 — and a remedy with a shelf life

`test_chained_phrases_reproduce_an_unsplit_call` ran `for seed in range(4):`.
Reverting the `prefix_ends_phrase` guard leaves it green. Measured over 40
seeds, chained generation diverges from the un-split call on 10 of them — none
under 4. This is §11.6 recurring: *"a test over the first few seeds of a
stochastic generator samples the common case by construction."*

§11.6's remedy was to pin the seeds measured to discriminate, so that is what
was written first: 6, 9, 11, 13, 14. **The write floor below then emptied that
list of all discriminating power inside the same session.** Re-measured with the
floor, the divergent seeds are 4, 10, 19, 26, 29, 30, 38 — **disjoint from the
pre-floor set**, because changing note durations changes where the phrase gaps
fall, and the guard is about what happens at a gap.

> **Guardrail 7b. A pinned seed list is a guard with a shelf life.** It records
> which seeds discriminated *on the code as it stood*. Anything upstream that
> moves the generator's rhythm can retire every seed on the list at once,
> silently, and the test goes on passing. Prefer a range wide enough not to
> depend on any individual seed, and prefer an assertion on the mechanism over a
> sample of its consequences.

The test now runs `range(24)`, which holds 3 of the 7 currently divergent seeds.
That is a mitigation, not the fix. The fix is a deterministic assertion that
`phrase_prev` is `None` across a rest regardless of what preceded it, and it is
**not made here**.

### 13.10 The write floor: the cost was in the search, not in the bands

§13.7 predicted the corpus-derived floor would interact with `pct_staccato` and
`mean_legato_ratio`, both banded, and demanded a before/after. It was measured
over 12 seeds, and **the prediction was wrong in an interesting way**:

    shortest written note   0.060606 -> 0.093434   (corpus p0 is 0.09375)
    pct_staccato            12/12 in band -> 12/12
    mean_legato_ratio       12/12 in band -> 12/12
    dur_cv                  12/12 in band -> 12/12
    pct_articulate_notes    12/12 in band -> 12/12

`WRITE_DURATION_FLOOR_S = 0.0938` is the corpus p0 over all 6582 QC melody
notes, independently reproduced today. `ARTICULATE_DURATION_FLOOR_S` stays as
what the *metric* rejects, folded in with a `max()` so the constraint holds even
if the write floor is later lowered. The generator is no longer sitting on the
gate that checks it.

**The cost showed up somewhere else entirely.** Two tests went red, both at
`generate_best` budgets below the shipped default of 24:

    seeds fully in band, gated selection, 8 bars, 16 seeds
      no floor, attempts=12      16/16
      floor,    attempts=12      14/16    (seeds 2 and 10, both arch_score)
      floor,    attempts=24      16/16

The floor did not make the achievable melody worse — it made a fully in-band
candidate **rarer**, so a halved budget stopped finding one every time. The same
thing broke `test_ic_profile_tiebreak_holds_surprise_at_corpus_level` at
`attempts=8`, where seed 2 missed the gate on `arch_score` for both tiebreaks.
Both now run at 24, the number that ships, and the ic_profile table is
re-measured rather than carried forward — all three of its comparisons still
hold. Raising the budget is not the same as relaxing the assertion, and the
distinction is the whole content of this entry: **the honest reading is that the
objective got harder to satisfy, not that the music got worse**, and that is a
claim about the search budget which a band-compliance number alone would have
hidden.

Two things this does **not** license. The floor is the corpus *minimum*, so it
says nothing about whether generated duration distributions resemble the corpus
anywhere above p0 — the corpus median is 0.270 s and that comparison has not
been made. And `arch_score` being the metric that drops out both times is
unexplained; it is the metric §12.10 already flagged as taking a free 0.0 when
unscorable, and nobody has checked whether those two facts are the same fact.

### 13.11 Round 3 is cut, and it is the first kit to pass its own audit

`python scripts/listen_ab.py --build --obscure --audio --pairs 6 --seed 3`.
Six pairs, non-hook sections on both sides, 17 statistics checked, **0
separating with no overlap**, against a per-statistic chance of 0.0022 at n=6
and 0.04 expected false alarms across the suite. Every previous kit had at
least one free answer, and all four were found by hand *after* the listener had
scored.

**The audit caught one on the first attempt, and it was the harness again.**
The first build reported `melody_shortest_note_s` separating perfectly, with a
generated clip at **0.08 s** — shorter than anything the generator writes
(0.0934) and shorter than any note in the 6582-note corpus (0.09375). Neither
side plays that note. `_trim` was clipping boundary notes down to
`hitmetrics.ARTICULATE_DURATION_FLOOR_S`: **the same metric-versus-corpus
conflation §13.7 named, still live one layer up in the harness after the
generator was fixed.** It now trims at `WRITE_DURATION_FLOOR_S`. That is twice
the audit has caught something before a listener did, and both times the defect
was in the measuring apparatus rather than the music.

**What "passes" is worth stating precisely, because it is thinner than it
sounds.** The shortest-note statistic still runs in one direction on **5 of 6
pairs** — exact binomial p = 0.109, so it does not clear the audit's threshold,
and the overlap rests on a single pair:

    pair   corpus song                  real min   gen min
    1      tate-mcrae__exes               0.1095    0.0937
    2      sabrina-carpenter__espresso    0.1442    0.0969
    3      dua-lipa__dance-the-night      0.1278    0.1292   <- the only crossing
    4      kendrick-lamar__not-like-us    0.2970    0.1207
    5      dua-lipa__houdini              0.2564    0.1047
    6      chappell-roan__good-luck-babe  0.2564    0.0969

Drop pair 3 and it separates perfectly again. The write floor moved the
generator inside the corpus's *global* range without moving it inside the
corpus's distribution of *per-clip* minima, which cluster at 0.11–0.13 and reach
0.30. A hard floor cannot fix that in principle: **it makes the generated
minimum a constant, and a constant is itself a tell** — the corpus's minimum is
a random variable and the generator's is not. Raising the floor until the audit
goes quiet would be Goodharting the audit, which is the one instrument in this
repo that exists to not be gamed. The fix belongs in the duration model.

So the kit is honest enough to run and is not clean, and the sheet should say
so. Unlike register, this is not a tell a listener can exploit by ear — nobody
hears 0.09 s against 0.11 s — but it is evidence the generator is not
corpus-like, and it is the reason a 6-of-6 result in round 3 would still need
the audit printed beside it. **The sheet now carries the audit verdict**, for
that reason: the build printed it to whoever cut the kit, but the sheet is what
survives into the post-mortem, and a 6/6 next to a separating statistic means
something different from a 6/6 next to none.

### 13.12 Why the shortest-note tell survives: the durations are quantised

The obvious follow-up to §13.11 is whether the generator's durations resemble
the corpus's anywhere above the floor. Measured, 4230 generated notes over 12
seeds against the 6582-note corpus:

    percentile   corpus    generated
    p0           0.0938     0.0934
    p5           0.1351     0.1364
    p10          0.1500     0.1364
    p25          0.2190     0.1364
    p50          0.2703     0.2727
    p75          0.4054     0.2727
    p90          0.5714     0.5429
    p95          0.8824     0.6793
    p100         4.0336     1.3586

    two-sample KS  0.294, peaking at 0.139 s
    under 0.15 s   corpus 10.6%   generated 34.9%
    over  0.50 s   corpus 17.8%   generated 17.1%

**p5, p10 and p25 are the same number, and so are p50 and p75.** The generator
is not drawing from a distribution at all in that range — it is landing on a
handful of grid-derived values, because durations come from the IOI times a
ratio on a 16th grid. The corpus rises smoothly through the same interval. The
long tail agrees closely (17.8% vs 17.1% over 0.5 s); the divergence is
concentrated exactly where the write floor sits, with 3.3x too many notes under
0.15 s.

That explains §13.11 rather than contradicting it. The shortest-note statistic
separates not because the floor is in the wrong place but because **the
generated minimum is a constant** — it is the same grid value in every clip —
while the corpus's per-clip minimum is a draw from a continuous distribution
running 0.11 to 0.30. No choice of floor fixes a quantisation artefact. Not
fixed here; it is a change to how durations are drawn, not to a constant.

### 13.13 Three residuals closed, and one claim that is true but reads too broadly

**`arch_score`'s free 0.0 is NOT the same fact as the arch_score dropouts**
(§13.10 left this open). Over 16 seeds at `attempts=12`, the unscorable path
fired **0 times** — every section had at least 2 scorable phrases. Seeds 2 and
10 carry a genuinely computed `arch_score` of **-0.5**, from two phrases scoring
one valley and one neutral, which is below the band's -0.25 floor. The free 0.0
would have landed *inside* the band and passed. Two different facts; the
remaining question is why a reduced budget makes phrase-shape specifically hard
to satisfy, and that is a sampling question about a real statistic, not an
artefact.

**The `prefix_ends_phrase` rule now has the mechanism-level guard §13.9 said
was not made there.** It asserts the property directly instead of sampling its
consequences: with a real phrase rest between prefix and onsets, varying only
the pitch the prefix ends on must not change what is chosen at `onsets[0]`.
Two premises keep it honest — that the construction really does set
`prefixEndsPhrase`, and that with a *sub*-rest gap the pitch does change the
outcome, so the test can tell the two cases apart. Measured 0 of 60 seeds
divergent under the shipped guard against 25 of 60 under the reverted one.
`temperature=1e6` flattens the sampler's weights so a difference can only come
from the admitted candidate set rather than from continuous re-weighting, which
legitimately varies with the prefix's carried-forward previous pitch.

**The voice-leading claim is true and its phrasing is too broad.** ROADMAP's
*"13 new tests, both verified by mutation"* holds — reverting the parallel check
to outer-only and disabling the resolution rules each turn something red. But
all the killing is done by `test_voice_leading_resolution.py`: mutation 1 kills
1 of 30 tests across the three files, mutation 2 kills 2 of 30, and
`test_voice_leading.py` (8 tests) and `test_voice_leading_register.py` (9 tests)
are **blind to both**. Not a guard that cannot fail, but the sentence invites
the reading that all three files jointly cover these behaviours, and they do
not.

That closes the audit §13.8 opened: every recorded mutation claim in the repo
has now been re-run under a cache-safe runner.

### 13.14 "There isn't any harmonic rhythm" — the rate was matched, the placement was never modelled

The round-3 listener's report, before scoring: *the generated clips have no
harmonic rhythm.* §13.3 emits 11.9% of bars carrying more than one chord
against a corpus 12.7% and calls that harmonic rhythm. Both numbers are right
and the listener is also right, which means the number is not the thing.

**Measured on the round-3 kit itself,** chord inter-onset intervals in beats:

    pair  corpus song                real                      generated
    1     tate-mcrae__exes           1.0, 1.75, 2.0, 2.25      4.0
    2     sabrina-carpenter__espresso 1.0, 2.0, 4.0            4.0
    3     dua-lipa__dance-the-night  4.0                       0.5, 1.5, 2.0, 4.0
    4     kendrick-lamar__not-like-us 0.5, 1.0, 3.5            0.5, 1.0, 1.5, 2.0, 3.0, 4.0
    5     dua-lipa__houdini          1.0, 1.5, 2.0, 2.5        4.0
    6     chappell-roan__good-luck   4.0                       4.0

**Four of six generated clips have exactly one distinct interval, 4.0 beats.**
One chord per bar, on the downbeat, for the length of the clip — a metronome,
which is what "no harmonic rhythm" sounds like. Two of six real clips are also
uniform, so this is not a perfect separation and `tell_audit` did not flag it:
the audit counts chord onsets and never looks at their spacing. A listener
caught what 17 statistics did not.

The values are the sharper half. The generator's intervals are 0.5, 1.0, 1.5,
2.0, 3.0, 4.0 — clean subdivisions from the downbeat. The corpus clips carry
**1.75, 2.25, 2.5 and 3.5**, which are anticipations: the chord arrives an
eighth or a sixteenth *before* the beat it belongs to. That is the push that
gives pop harmony its groove, and the generator never produces one.

#### It is structural, not a tuning problem

`chord_schedule` partitions each bar independently:

    for bar in range(n_bars):
        onsets = list(rhythm[bar % len(rhythm)]) or [0.0]
        ends = onsets[1:] + [float(beats_per_bar)]

Every chord starts at a beat inside its own bar and ends at the barline. So a
chord **cannot be held across a barline** — it must be restated on the next
downbeat — and **cannot last more than 4 beats**, and an off-grid onset is
reachable only if a bar split happens to land exactly there.

Measured over all **1408 corpus chord events in 30 songs**:

    onsets off the integer beat grid   214 / 1408 = 15.2%   in 13 of 30 songs
    chords sounding across a barline   255 / 1408 = 18.1%   in 17 of 30 songs
    chords exactly one bar long        489 / 1408 = 34.7%
    onsets on the downbeat             930 / 1408 = 66.1%

Durations of 6, 8, 9, 12 and 24 beats are 13.3% of all events — chords held for
two, three and six bars as single sounding events. `chord_schedule` can emit
none of it. `ariana-grande__yes-and` is 48 of 75 onsets off-grid;
`dua-lipa__houdini` is 34 of 49 off-grid and 11 across barlines.

**This is the third Goodhart instance this session and the same shape as the
other two.** §13.7's floor sat on the metric's threshold; §13.12's durations
match at p0 and p50 while being quantised in between; here the *rate* of bar
splitting was measured and matched while the *placement* was never modelled at
all. Each time the statistic that was optimised is satisfied and the musical
property it stood for is absent.

#### A data trap, recorded because it produced a wrong number first

`*.chords.json`'s `beat` field is **loop-relative** — it restarts every time a
section's chord loop comes round. `tate-mcrae__exes` has 41 events at 20
distinct beats, two and three entries deep. Computing durations as differences
of consecutive `beat` values after sorting interleaves the repeats and
manufactured 676 zero-length chords out of 1408 on the first pass. Durations
come from the explicit `start_s`/`end_s`, which are absolute; `beat` is safe for
bar position (`(beat - 1) % 4`) because that is order-independent.

#### Not fixed here, and what fixing it needs

Three pieces, none of them a constant:

1. A corpus-measured joint distribution over (onset position in bar, duration
   in beats), replacing the current split-rate model. The marginals are above;
   they are not independent — an anticipation and a held chord are different
   gestures.
2. `chord_schedule` emitting events that can start off-grid and run past the
   barline, which means dropping the per-bar partition that currently makes the
   representation correct-by-construction.
3. `chord_at_for_loop`'s reader, which buckets events `by_bar` and takes
   `evs[0]` as the bar's head. A bar with no event of its own — the thing a
   held chord creates — has an empty bucket and raises. This is the same defect
   §13.3 fixed one level down, where `loop[bar % len(loop)]` was "a lookup whose
   key was the wrong type"; the key is still the wrong type for a chord that
   outlives its bar.

The audit should also gain the statistic it missed: the spread of chord
inter-onset intervals within a clip, not just their count.

### 13.15 The harmonic rhythm was filtered out of the training data

13.14 confirmed the listener's report and localised it to `chord_schedule`'s
per-bar partition, then predicted the fix: a joint distribution over (onset
position, duration) so chords could land off the beat grid. That prediction was
half wrong, and it was wrong because it measured the wrong corpus.

**THE POPULATION MATTERED MORE THAN THE STATISTIC.** 13.14 measured placement
over `data/validated_midis/*.chords.json` — all 30 songs, no filter.
`corpus_harmonic_rhythm()` and `corpus_loops()` read `data/corpus_aligned.json`
and keep only qc-passed major 4/4 sections with no rest, borrowed or applied
chord. Those are different bars, and the generator is fitted to the second.
Re-measured there, over 306 chord events in 30 sections:

    onset on the downbeat            251/306   82.0%
    onset off the integer grid        39/306   12.7%   (only 1.5 and 3.5)
    duration exactly one bar         167/306   54.6%
    duration exactly two bars         51/306   16.7%
    sounding across a barline         62/306   20.3%

The off-grid onsets are 12.7% and `sample_harmonic_rhythm` already emits them —
the pattern vocabulary contains `(0, 1.5, 3.5)` twelve times and `(0, 1.5)` five
times. That half of 13.14's prediction was already implemented. What is missing
is the row 13.14 did not look at: **51 chord events, 16.7%, last two full bars
as a single sounding event, and the generator emits zero of them.** Of 218
downbeat chords that last a whole bar or more, 51 are two-bar. Nothing in the
corpus is longer than two bars.

**WHAT THAT SOUNDS LIKE IS THE COMPLAINT.** With every event ending at the
barline, every bar of every generated song begins with a chord attack. Not
"chords change too rarely" — the opposite. There is an attack on every single
downbeat, without exception, forever. The corpus attacks on 82% of downbeats and
holds through the rest. Four of six round-3 clips having exactly one chord
inter-onset interval of 4.0 beats is that fact, and "no harmonic rhythm" is the
right name for it.

**THE ROOT CAUSE IS ONE LEVEL FURTHER UP THAN 13.14 SAID, IN THE TRAINING DATA.**
`corpus_loops()` builds `per_bar` keyed by the bar a chord STARTS in, then

    win = [per_bar.get(start + k) for k in range(bars)]
    if all(win):

A chord held across a barline leaves the bar it is held into with no entry, so
`all(win)` is False and the whole window is discarded. Measured: **32 of 86
usable 4-bar windows, 37%, thrown away — and every one of them for containing a
held chord.** The surviving vocabulary is by construction the windows in which
the chord changes on every downbeat. The generator was not failing to model
holds. It was faithfully reproducing a corpus that had been filtered to remove
them, and `corpus_harmonic_rhythm`'s 12.7% split rate was measured on the
unfiltered file, so the two never disagreed anywhere anyone could see it.

This is the same defect as 13.5's silent chord drop, one level over: there the
bar's second chord was dropped by a bare `setdefault`, here the bar's held chord
is dropped by a truthiness test on a `.get`. Both were invisible, both changed
what the generator could say, and neither raised.

**IT TAKES THREE CHANGES, NOT ONE, AND THE SECOND IS THE ONE THAT MATTERS.**

1. `corpus_loops()` carries a held chord forward into the bars it occupies. A
   bar with no event of its own is a held chord, not a hole. Vocabulary 17 -> 32
   distinct loops, 54 -> 86 windows.

2. `loop_score()` collapses adjacent repeats before scoring, because **the
   bigram prior is event-level and the loop is bar-level**. A two-bar V is one V
   in the corpus, so P(V|V) = 0.020 describes a thing the corpus representation
   never had the chance to say. Uncollapsed, `['I','I','V','V']` costs 3.27 bits
   against `['I','IV','V','vi']`'s 2.50 — and `sample_loop` selects
   `min(meanBits)`. Without this, change 1 is INERT: the held loops enter the
   vocabulary and the selector rejects every one of them on sight. Collapsed it
   is the progression I->V at 1.37 bits, which is what it actually is.

   A loop collapsing to one chord has no transitions; scoring it 0.0 would make
   a four-bar vamp maximally idiomatic and win every selection. It falls back to
   that chord's unigram surprisal — 4.75 bits for `ii` against a typical loop's
   2.5 — so a vamp is comparable and not free.

3. `chord_schedule()` merges a chord repeated on adjacent bars into one held
   event. `corpus_loops` writes a held chord and a genuine re-attack
   identically, so this is a DRAW at the measured rate, not a rewrite: of 62
   adjacent same-chord bar pairs the corpus holds 51 and re-strikes 11, so
   **51/62 = 82.3%**. About one repeated bar in six still gets its downbeat
   struck again, because that is what the corpus does. Capped at two bars, also
   measured: 167 one-bar, 51 two-bar, nothing longer.

**A BUG THIS INTRODUCED, CAUGHT AND GUARDED.** `chord_at_for_loop` and
`voice_loop` both computed the schedule's length as `max(e["bar"]) + 1`. A hold
that swallows the final bar removes that bar's event, so a 4-bar loop reports 3:
the loop wraps a bar early and every bar after it is written against a chord
that is not sounding. Nothing raises. `schedule_bars()` computes where the last
event ENDS instead. Same class as 13.3's harmonyOffset misalignment, and it was
created by the fix, not found by it.

**RESULT, MEASURED, NOT TUNED.** Over 300 sampled loops the generated
distribution against the corpus it was fitted to:

    interval (beats)   0.5   1.0   1.5   2.0   2.5   3.0   4.0   8.0
    generated         3.7%  1.5%  8.8% 14.2%  2.3%  1.0% 53.8% 14.8%
    corpus            1.0%  0.3%  6.2% 15.4%  4.6%  0.7% 54.6% 16.7%

Two-bar holds are 21.5% of generated downbeat chords against the corpus's 23.4%.
No constant was fitted to close either gap; both fall out of the 82.3% draw.
The corpus's 5.0-beat events — a hold starting off the grid — are still absent,
because a hold across the LOOP boundary has no representation in a schedule
built for one pass. Stated, not fixed.

**13.5 WAS WRONG AND IS CORRECTED.** It recorded that the loop vocabulary comes
from six songs with the top song at 44%, and concluded "the remedy is more
qc-passed corpus, not a change here." A third of the population was being
discarded by that very function. Recovering it: 9 songs, top song 28%, top two
45%. More corpus is still the larger remedy; it was not the only one, and the
claim that no change here would help was measurably false.

**THE AUDIT GAINED THE STATISTIC IT MISSED.** `surface_stats` computed
`chord_onsets`, a COUNT, and never their spacing — a clip attacking on every
downbeat and a clip attacking unevenly are identical to it. That is how 17
statistics passed the round-3 kit clean while a listener heard the tell in one
pass. `chord_ioi_distinct`, `chord_ioi_min_s`, `chord_ioi_max_s` and
`chord_ioi_spread_s` are now part of the audit. This does not make it complete;
it is one more statistic someone thought of late, after the ear had already
found it.

### 13.16 Round 4, and the first tells caught before the listener

Round 4 was cut after the held-chord fix (13.15): 8 pairs, seed 4, obscure
sections, both sides normalised to the same instruments, velocities, register
and length. n went from 6 to 8 -- 30 corpus songs allow it, and it drops a
statistic's chance of separating perfectly from 0.0022 to 0.0002 and makes a
clean sweep 1/256 rather than 1/64.

BUILD-TIME tell_audit: 0 perfect separations (rounds 1-2 had five each), 8
directional leans. That looked like progress, and it was -- but it was also
wrong, in the specific way the audit's own docstring says it always can be: it
checks the 21 statistics someone wrote down, and the tell was in two it did not.

A SIX-LENS ADVERSARIAL SWEEP (duration, harmonic-rhythm, pitch, voicing,
density, encoding), each lens blind to the others and hunting distribution
SHAPE rather than min/max/mean, found what the fixed audit could not. Five lenses
reported before the run hit its session limit; the verify phase died there, so
the two headline claims were re-verified BY HAND inline rather than trusted.
Both held.

TWO CONFIRMED PERFECT SEPARATIONS -- free answers, zero overlap, either one
sorts every pair without listening:

  1. VOICING SPACING. Real chord voicings are stacked thirds: adjacent voices
     sit 3-4 semitones apart, 2-3 distinct interval sizes, nothing else. The
     generator's voice-leading DP scatters them across 1-7 semitones with up to
     7 distinct sizes (pair 2 generated uses every interval from 1 to 7). Mean
     adjacent spacing: real 3.27-3.51, generated 3.56-4.21, real max < gen min.
     It is transposition-invariant -- about the intervals, not the key -- so the
     register normalisation cannot hide it, and chord_high/low/spread cannot see
     it because a wide-but-low voicing and a close one can share both extremes.
     Note the arithmetic trap recorded in the test: for ONE voicing the mean gap
     is exactly (top-bottom)/(voices-1), so mean alone is partly a restatement
     of spread; the spread-INDEPENDENT half is the count of distinct gap sizes,
     which stacked thirds (3 and 4) and a scattered voicing (many) cannot share.

  2. THE MELODY DROPS OUT. Every generated clip goes silent in the melody for
     3.07-4.70s mid-clip while the chords keep sounding -- a phrase-length hole
     at a section boundary. No real clip is silent past 1.83s. Verified INTERNAL,
     not a trailing-trim artefact: pair 1's melody stops at 18.33, the chords
     change at 19.39 and 21.82, the melody resumes at 23.03, and trailing
     silence is 0-1.45s across the kit. This is the more audible of the two and
     the more serious defect. notes_per_s could not see it: a clip can be sparse
     on average and never go quiet, or dense with one hole, and only the longest
     gap measures the hole.

FIRST TIME THE TELL WAS FOUND BEFORE THE LISTENER. Rounds 1-4 shipped four tells
(program number, file size, register, shortest note) and every one was found in
the post-mortem, after the listener had already scored -- the audit that would
have caught it did not exist yet. Here the sweep found two, and inline
verification confirmed them, before the kit was handed over. That is the whole
point of the audit-as-part-of-the-build discipline (13.6) finally paying off on
a live kit rather than in retrospect.

BOTH ARE NOW BUILD-TIME STATISTICS. surface_stats gained chord_adj_spacing_mean,
chord_adj_spacing_distinct, melody_max_gap_s and melody_sounding_frac; tell_audit
now checks 25 statistics and flags all three of round 4's perfect separations
(the fourth, melody_sounding_frac, is the same hole seen as a fraction). A
mutation-verified test pins each. The one-off expensive fan-out became the free
check -- which is the only way to stop the next tell from also waiting for the
post-mortem. It does NOT make the audit complete; it never can. It closes the
two holes a listener would have walked straight through.

LEADS, NOT YET TELLS (recorded honestly, underpowered at n=8):
  * Whole-bar harmonic-rhythm quantisation. The generator changes chords only on
    bar lines: chord IOIs collapse to {4, 8} beats, zero sub-bar changes, onsets
    never off the integer grid. Real clips carry 1-2.5-beat sub-bar changes and
    half-beat syncopation. This is the PLACEMENT half of 13.14 -- 13.15 added the
    holds, and the fast changes are still missing. Several forms separate 8/8 by
    sign (ioi_b_min, att_per_bar, frac_held_nonbar), which confirms the known
    chord_ioi_min lean and pins the mechanism.
  * Pitch-distribution flattening. Generated melodies use MORE distinct pitches
    and higher pitch-class and interval entropy than real, and wander more
    smoothly (higher lag-1 contour autocorrelation); real melodies concentrate
    mass on 2 pitch classes. The cluster is unanimous across ~10 shape measures
    but each sits at p~=0.07 at n=8. A repeated-pitch tic is sharper: one
    generated clip holds 7 identical notes in a row where the real side has 1.
  * Encoding leans (file size, note-on count) separate 8/8 but are shadows of
    the density tell -- fewer notes, smaller files -- not independent, and a
    listener hears neither.

WHAT ROUND 4 IS. Not a clean indistinguishability test -- it has two free
answers, so a listener told "the one that goes quiet in the middle, with the
looser-sounding chords, is generated" scores near-perfectly. But it is the
richest diagnostic kit yet, and both tells point at a specific fixable defect:
the melody's phrase-length hole (melody/compose phrase generation) and the
voicing spread (the voice_leading DP). Those are the next two pieces of generator
work, not audit work. A round 5 is worth cutting only after at least the melody
gap is closed -- it is the one a listener cannot miss.

### 13.17 The melody dropped out because a bar was handed to the wrong phrase

13.16's most audible tell: every round-4 generated clip goes silent in the
melody for 3-4.7s mid-section while the chords keep sounding. Traced to a
one-line off-by-one in sample_rhythm, not a missing feature.

WHAT IT LOOKED LIKE. Notes-per-bar over a 16-bar generated section:

    bar  14 15 16 17 | 18 | 19 20 21 | 22 | 23 24 25 | 26 | 27 28 29
    notes 6  6  6  6 |  0 |  6  5  6 |  0 |  4  6  5 |  0 |  6  5  6

Bars 18, 22, 26 -- the FIRST bar of every phrase after the first -- are empty,
in every section of every song (statement, developed and literal alike, so it
is upstream of motivic development). The designed phrase rest is rest_cells,
~1.75 beats, carved from the END of each phrase; this stacked a whole empty bar
on top of it at the phrase START, and the two together are the 8-beat hole.

THE BUG. sample_rhythm built stop_of_bar -- bar -> the cell the music must stop
by -- as:

    for first, stop, _ in spans:
        for b in range(first // grid, math.ceil(stop / grid) + 1):
            if b < n_bars:
                stop_of_bar.setdefault(b, stop)

Phrase 1 stops at cell 56, which lives in bar 3. ceil(56/16) = 4, so the range
runs 0..4 and pulls in bar 4 -- which belongs to phrase 2, whose first cell is
64. setdefault then locks bar 4 to phrase 1's stop of 56, and phrase 2 cannot
correct it. sample_rhythm computes room = min(grid, stop - b*grid) = 56 - 64 =
-8, hits `if room <= 0: continue`, and places no onset in the bar. The bar just
past every phrase boundary is silent by construction. It is the same shape of
error as the ceil-based off-by-one, made invisible by setdefault turning a
double-assignment into a silent first-writer-wins.

THE FIX. Assign each bar to the phrase its FIRST cell falls in -- the last span
whose `first <= b*grid` -- extracted as stop_of_bar_map() so the invariant is
testable without sampling a melody. Bar 4's first cell is 64, phrase 2's first
is 64, so it takes phrase 2's stop of 120 and plays the full bar. Nothing else
in sample_rhythm changed; the designed rest is untouched.

MEASURED, seeds 4000-4007 (the round-4 kit's own generated songs):

                              before        after       corpus real clips
    empty bars per section    3             0           --
    clip melody_max_gap_s     3.07-4.70     1.11-1.67   median 1.05, p90 2.98
    clip melody_sounding_frac 0.577-0.719   0.79-0.85   0.743-0.891

Both density-lens perfect separations 13.16 found are closed by this one change:
generated max-gap drops from above every real clip to the corpus median, and
sounding-fraction moves from entirely below the real range to entirely inside it
(8/8). Note count rose ~20% (seed 4000: 396 -> 478) -- the previously-silent
bars are now filled -- and every existing melody, compose and ic_profile test
still passes, so the section bands still hold with the bars filled. That last
point matters: the bands were measured on corpus melodies that do NOT have empty
phrase-start bars, so filling them moves the generator toward the corpus rather
than away, which is why the in-band draws did not get harder.

A deterministic guard (test_no_phrase_start_bar_is_skipped) asserts room > 0 for
every bar and a full bar for every multi-bar phrase's start, over the section
lengths and tempos compose uses. Mutation-verified: reverting to the
range/setdefault map turns it red. It is asserted on stop_of_bar_map directly
rather than on a sampled melody, because a stochastic band draw could refill a
skipped bar by luck and hide the regression -- the 13.16 lesson that a guard
must be watched to fail.

STILL OPEN. This closes the melody gap (13.16 task 1). The voicing-spread tell
(task 2, the scattered adjacent-voice intervals) is untouched and remains a free
answer in the audit. A round 5 is worth cutting once that is closed too; cutting
it now would still hand a listener the voicing giveaway.

### 13.18 The voicing tell is a design fork, and W_CLOSE only dents it

13.16's second tell: generated chord voicings scatter their adjacent-voice
intervals (mean 3.56-4.21, up to 7 distinct sizes) where the corpus stacks
thirds. MEASURED over all 30 corpus chord tracks, 3425 adjacent intervals:
**93.9% are 3 or 4 semitones** (3 = 52.1%, 4 = 41.8%), mean 3.47; only 2.9% are
5 (the perfect fourth of an inversion) and 0.6% are >= 6. The corpus chord track
is close-position stacked thirds in root position, ~97% of the time.

THE DP HAD NO PREFERENCE FOR CLOSE POSITION. W_SPACING only fired above a whole
octave (MAX_ADJACENT_GAP = 12), so between 1 and 12 semitones every spacing was
free and the DP scattered gaps to minimise voice movement. W_CLOSE penalises
each adjacent gap (bass included) beyond CLOSE_POSITION_MAX = 4, soft so an
inversion's fourth survives at roughly its corpus rate.

IT ONLY DENTS THE TELL. Measured on the post-13.17 pipeline, seeds 4000-4007:

                    W_CLOSE=0     W_CLOSE=3.0   corpus real clips
    adj mean        3.37-4.59     3.37-3.96     3.27-3.51
    adj distinct    3-7           3-7           2-3
    frac in {3,4}   0.670         0.723         0.939
    clips > 3.51    6/8           5/8           0/8

The perfect separation 13.16 found is already gone (the 13.17 melody change
shifted voicings enough that min adj-mean is 3.37 < the corpus's 3.51 even at
W_CLOSE=0), so the mean now LEANS rather than separates, and W_CLOSE softens the
lean. But adj_spacing_DISTINCT is untouched: generated voicings still use 3-7
distinct gap sizes against the corpus's 2-3, because the inversions that produce
fourths persist. That statistic still separates, so the tell is reduced, not
closed.

W_CLOSE CANNOT GO HIGHER WITHOUT BREAKING VOICE LEADING. At W_CLOSE = 4.0,
test_leading_tone_rule_fires_on_a_secondary_dominant fails: the close-position
penalty grows comparable to W_LEADING_TONE (3.5) and a correctly-resolved
voicing that happens to be wider costs MORE than an unresolved closer one, so
the DP would trade a resolution for a semitone of spacing. 3.5 is the ceiling
inside this DP, and 3.0 is shipped for margin.

WHY IT IS A FORK AND NOT A BUG. The corpus chord track is root-position block
comping -- its lowest note is the bottom of the triad, with the root's motion
carried by a SEPARATE bass instrument (the one the A/B normalisation drops).
voice_leading.py is the opposite thing: a part-writing engine that Phase 3.3
built to voice-lead smoothly, resolve leading tones and chordal sevenths, and
AVOID PARALLEL FIFTHS. Root-position triads a step apart are parallel fifths by
construction, so the corpus's own comping style is exactly what W_PARALLEL
penalises. The two cannot both be satisfied. Two examples the DP produced,
voicing a I chord: [52,55,60] (E-G-C, first inversion, gaps 3,5) and [50,55,59]
(D-G-B, second inversion, gaps 5,4) -- chosen for smooth movement and to sit
near REGISTER_CENTER = 60 under the melody, both correct part-writing, both a
fourth the corpus block-comp would not play.

Closing this tell fully means deciding what the generated chord track IS:

  (a) a voice-led inner-part texture -- keep the DP, accept that its inversions
      differ from the corpus's block comping, and leave the residual;
  (b) block root-position comping like the corpus -- voice each chord root
      -position close and relax the parallel-fifth / inversion machinery for
      the chord track, which trades against the ear-check's voice-leading; or
  (c) something in between -- a root-position bias term strong enough to
      dominate, with W_PARALLEL relaxed for the chord track so the two do not
      fight, retuned against the ear-check.

That is a decision about the music, not a bug to route around, so it is left to
the user rather than resolved here by gutting Phase 3.3. W_CLOSE = 3.0 is the
proportionate change that helps under EITHER (a) or (c) and harms neither: a
mild, corpus-grounded close-position bias, mutation-verified
(test_close_position_penalty_prefers_stacked_thirds), that reduces the lean
without touching the resolution rules. A round 5 that wants this tell CLOSED
needs the fork decided first.

### 13.19 The listener chose block chords, and they close two tells at once

Round 5 was scored 6 of 6, and the reason written next to every pair was the
same word: harmony. The generated chord track sounded wrong every time. The
instruction was direct -- return to block chords, no voice leading -- and that
retires the 13.18 fork: the chord track is now root-position block comping, not
the voice-leading DP.

_block_pitches stacks each chord tone in the lowest octave strictly above the
previous, turning the mod-12 pitch classes into an ascending stack of thirds,
then octave-shifts the whole voicing toward BLOCK_REGISTER_CENTER. voice_loop
gained block=True (now the default for compose.render); block=False still runs
the Phase 3.3a DP for the tests and callers that want it, so nothing was
deleted, only defaulted away from.

IT CLOSES BOTH VOICING TELLS, MEASURED (seeds 5000-5007, generated clips):

                              voice-led (13.18)   block          corpus real
    adj_spacing_distinct      3-7                 2-2            2-3
    adj_spacing_mean          3.37-3.96           3.47-3.57      3.27-3.51
    frac gaps in {3,4}        0.72                1.00           0.94
    chord_high_vs_melody      -4..+2              +3..+14        -5..+22

The first three are 13.16's voicing-spread tell: block voicing is 100% stacked
thirds, distinct-count 2 against the corpus's 2-3, no scatter left. The fourth
is 13.6's OTHER long-standing tell -- the generated voicing sat UNDER the topline
(chord top -4..+2 vs the melody) where real arrangements put it at or above.
Block root-position voicing centred at C4 stacks UP through the melody's
register, so the chord top now reaches +3..+14, inside the corpus's +/- range.
One change, two tells that had survived five rounds.

Why voice leading was the wrong model here, confirmed by ear rather than argued:
the corpus chord track is a comp, root-position triads with the root motion
carried by a separate bass instrument the A/B drops. The DP was voicing an
inner-part texture nobody was comparing against -- its smooth parts and
inversions were audible as not-a-real-song. The DP's leading-tone and
chordal-7th resolution logic is not wrong, it was just being applied to the
wrong instrument; it stays in the module, off by default.

Guard test_block_voicing_is_root_position_stacked_thirds pins root position and
all-thirds spacing across triads and sevenths; mutation-verified (a voicer that
does not stack fails it). 720 passed. The W_CLOSE close-position bias from 13.18
is now dead weight on the default path -- it only affects block=False -- but is
left in place for that path rather than removed. A round 6 verifies the harmony
tell is actually gone.

### 13.20 Round 6: harmony closed, and the treadmill made visible

Block chords (13.19) were verified. Round 6, 8 pairs, the extended 25-statistic
audit: every chord/voicing tell is gone from the flags -- no chord_high, no
chord_adj_spacing, no chord_high_vs_melody_median. The harmony tell the round-5
listener named 6/6 is closed. One mild chord register lean survives
(chord_low_vs_melody_median 7/8).

What the audit surfaces instead is entirely on the MELODY side: a perfect
separation on melody_pitch_classes (generated 7-8 distinct classes, real 2-6 --
real pop concentrates, often near-pentatonic; the generator wanders the whole
scale), plus leans on melody_range, melody_low and melody_shortest_note_s (the
13.12 quantised-duration residual). This is the pitch-flattening the round-4
sweep flagged at p~0.07 and could not resolve at n=8; with the harmony noise
removed it is now the top separator.

RECORDED, NOT CHASED. Each round has closed the loudest tell and revealed the
next -- register (r2) -> shortest-note/harmonic-rhythm (r3) -> melody-gap +
voicing (r4/r5) -> now melody pitch-class (r6). That is the Goodhart treadmill
this project named at the outset, and tell_audit's own docstring: a clean report
means "not solvable by these", never "indistinguishable". The listening protocol
did its job -- it drove five concrete generator fixes (sevenths, held chords,
write floor, phrase-gap, block voicing), each corpus-grounded and mutation-
guarded -- and the thing a human actually reported hearing (harmony) is fixed.
The remaining separations are statistical, melody-side, and known; the next one
is a melodic-focus model change (constrain pitch-class diversity toward the
corpus), not another round. Chasing them one A/B at a time is the swamp, so they
are logged as residuals and the loop is paused here rather than run a seventh
time to surface an eighth tell.

### 13.21 The better model is real, and shipping it would make the music worse

Phase 3.1's open item: the full-corpus PPM model is measured but unshipped, on
SIZE grounds (26.8 MB at min_count=10 vs the shipped 3.1 MB). Built the full
aligned corpus (data/corpus_aligned_full.json, 23,833 sections / 1.2M notes from
Hooktheory, TRAIN/TEST tagged) and swept prune thresholds, measuring held-out IC
on the 2,518-section TEST split against the shipped 22-song model on the SAME
split:

    model                 size     TEST mean IC
    22-song (shipped)      2.0 MB      3.4693
    full, min_count=200    4.2 MB      2.5447   (+0.92 bits)
    full, min_count=100    6.8 MB      2.5290   (+0.94)
    full, min_count=30    14.2 MB      2.5154   (+0.95, best)

TWO findings. First, the size barrier is gone: at min_count=200 the full model is
4.2 MB -- twice the shipped file, negligible -- and IC is nearly flat across the
whole range, so size, not accuracy, was ever the only question. Second, and the
reason it is STILL not shipped, the gap is +0.9 bits, not the 0.03 the roadmap
expected from the min_count=1-vs-10 comparison. The 22-song model is not merely
smaller; it is badly overfit as a PREDICTOR. That sounds like a clear win.

IT IS NOT, MEASURED. The full Hooktheory corpus is 4.4% chromatic where the 30
QC-passed songs the target bands and the A/B are built from are clean. A model
that predicts the messy corpus better GENERATES messier melodies: with the full
model shipped, generated clips used 8-10 distinct pitch classes (the 22-song
model already used 7-8; the corpus median is 6) and melody range widened to
10-17 semitones. It broke band membership outright --
test_generate_best_lands_in_every_band failed -- because generate_best could no
longer land a melody inside bands measured on the clean corpus. Five tests
failed, and the two that matter are the band-landing one and the widened pitch
content, not the IC-baseline recalibrations.

So roadmap 3.1's premise -- "everything in 3.2/3.4 runs against ppm_model.json
and will simply get better when it does" -- is FALSE, and the measurement says
why: lower held-out IC on Hooktheory is not the same objective as matching the
clean-pop target, and optimising the first moves generation away from the
second. The barrier changed from SIZE to CORPUS MISMATCH. The 22-song model is
kept. What Phase 3.1 actually needs is a large corpus that is clean pop, not the
full crowd-sourced Hooktheory dump; that corpus does not exist in this repo, and
training on the dump trades the ear gate (the only one that counts, per 6.3) for
a proxy. Held, not shipped, with the reason now quantified rather than assumed.
The sweep and the full aligned corpus are reproducible (scripts/hooktheory_align
builds the corpus in 8s; the sweep script is in the session scratchpad) but
gitignored, not committed.

### 13.22 The melody residuals are one problem: the generator does not repeat

Chasing the round-6 melody tells (pitch-class count, and the shortest-note lean
13.12 called a quantised-duration residual) turned up a single root cause, and
it corrects 13.12's framing. Measured on the obscure clips, real vs generated:

    per-clip distinct DURATION values   corpus  2-11 (median 4)   gen  7-12 (median 11)
    per-clip distinct PITCH CLASSES     corpus  2-8  (median 6)   gen  7-8  (all)
    shortest note (s)                   corpus  0.107-0.566       gen  0.094-0.097

13.12 read the shortest-note tell as the generator being too QUANTISED against a
continuous corpus, and guessed the fix was "how durations are drawn." Backwards.
The corpus is SIMPLER, not more continuous: a real pop melody in one clip uses
about four note-lengths (mostly an eighth and a quarter) and six pitch classes,
and rivets on them. The generator uses eleven note-lengths and all seven degrees,
riding the write floor for its shortest note every time. It OVER-diversifies
where pop repeats.

Both melody tells are that one fact. And the obvious patch -- bias the pitch/
rhythm sampler toward reusing recent material -- is exactly what DECISIONS 10.5
measured makes melodies "too smooth": three viewpoints already mildly prefer
stepwise motion, and a fourth reinforcing factor drove pct_stepwise_or_repeat to
0.96 against a corpus band topping 0.87. A concentration bias reinforces the same
support, one level over, and would regress the very metric 10.5 tuned. Turning
the sampler more repetitive is not a free knob.

What pop's repetition actually IS, structurally, is MOTIF: the same rhythmic cell
and contour restated across bars, with variation. This generator has motif
development BETWEEN sections (Phase 4.2) but samples every note fresh WITHIN a
phrase, so a four-bar phrase is four bars of independent draws -- diverse by
construction. Closing these tells means reusing a phrase-internal motif, not
biasing the note sampler. That is a Phase-4-scale change (a within-phrase motif
model), not a patch, and forcing it as a sampler bias would buy the pitch-class
number at the cost of the smoothness band 10.5 already paid for. Recorded as one
residual with a named cause, not shipped as a rushed bias. The offered
"duration-humanisation quick win" was a wrong read of the data and is withdrawn.

**Prototype, and why it is Phase-4 and not a patch (2026-08-06).** Implemented
within-phrase rhythmic motif reuse -- each bar restates the onset pattern of its
phrase's first bar -- and measured it: distinct durations per clip fell 11 -> 8
(corpus 4) and every articulation/density/syncopation band still passed, so the
DIRECTION is right and the mechanism is a motif rather than the 10.5 sampler
bias. But it broke test_chained_phrases_reproduce_an_unsplit_call at BARS=14,
seed 11: the motif changes note durations, which moves where the phrase GAPS
fall, and the beam search cuts phrase chunks AT those gaps, so the chained and
un-split generations of the same seed diverge -- the exact seam fragility 13.9
guards and the write floor (13.7) already tripped once. Reverted. A motif that
reduces the diversity WITHOUT moving the gaps the beam depends on -- or a beam
whose cut is motif-aware -- is a real, bounded task, but it is generation
structure, not a knob, which is what "Phase-4-scale" meant. The pitch half is
untouched by a rhythmic motif and needs a contour motif besides.

**COMPLETED for the rhythmic half, and the seam bug it needed is fixed
(2026-08-06).** The blocker was pinned and fixed, not worked around. Isolating
the seam divergence to pure sample_pitches (fixed motif onsets, varying the
pitch rng) turned an 8-minute beam search into a sub-second reproduction, and
per-onset state tracing found it: the chord-tone fallback (which fires when a
committed resolution's mask empties the candidate set) appended candidates with
iv=None instead of the real interval, so a leap taken under the fallback was
never added to leap_sizes OR to ctx["interval"] in the un-split call -- while
the prefix reconstruction, rebuilding both from the finished records, DID count
them. A motif rhythm's repeated bars make the fallback fire mid-phrase after a
leap, so chained and un-split generation saw different leap budgets at the next
chunk and diverged (BARS=14 seed 11). Fixed by computing iv in the fallback like
the normal path -- correct on its own, since the leap is real regardless of how
the note was chosen -- which is the same family as 13.9's prefix_ends_phrase and
was invisible for every natural rhythm (0 divergences over 600 configs).

With the seam robust, the rhythmic motif ships: each bar restates its phrase's
first-bar onset pattern, distinct durations per clip 11 -> 8 (corpus ~4), all
bands hold, the chained==un-split seam test passes with it on. It is a motif,
not the sampler repetition bias 10.5 warned would over-smooth.

THE PITCH HALF IS ASSESSED AND DEFERRED, not forgotten. A contour motif -- reuse
the phrase's first-bar pitch shape -- would bring the pitch-class count from 7-8
toward the corpus's 6, but pitch interacts with harmony (the same degrees hit
different chord tones as the chords change across the restated bars) in a way
rhythm does not, so it is a genuinely harder change with real 10.5 over-smoothing
risk. The payoff is marginal: 7-8 vs a corpus median of 6 whose own range
reaches 8, so it is a lean, not the stark separation round 6's particular kit
showed. Shipping a risky pitch-harmony change for a one-class median gain is the
wrong trade against the calibrated sampler; recorded as the remaining piece of
13.22 with its cost named, not rushed.

### 13.23 The loop-boundary hold (13.15 residual) is measured moot, not fixed

13.15 left a residual: _merge_held cannot hold a chord across the loop boundary
(last bar tying into the first on repeat), so the corpus's off-grid holds are
absent. Measured before implementing, and it does not earn the change.

The whole-bar cross-boundary case -- last bar and first bar carrying the same
chord, which on repeat would sound as one held chord -- requires a loop whose
last chord equals its first. Over 300 sampled loops, that happens 0 times: the
mined loop vocabulary (I-V-vi-IV, I-ii-vi-IV and their kin) never ends on the
chord it starts on. A fix for it would change nothing.

What remains is the corpus's 5.0-beat event -- a chord that starts off the grid
(beat 1.5 or 3.5) in a split bar and is held PAST the barline -- which is 0.7%
of corpus chord events, and the generated 2.5-beat interval running 2.3% against
the corpus's 4.6%. Producing it means letting a split bar's final chord extend
into the next bar instead of stopping at the barline, which is a real change to
chord_schedule's per-bar partition (the thing 13.3 deliberately made
correct-by-construction) for a sub-1% feature that is not a flagged A/B tell.
The generated chord-interval distribution already tracks the corpus closely
(4.0: 53.8% vs 54.6%, 8.0: 14.8% vs 16.7%, 2.0: 14.2% vs 15.4%); the gap is the
off-grid tail. Assessed and left, with the numbers, rather than risking the
schedule partition for 0.7%. Task #17 closed as measured-not-worth-it.

### 13.24 The pitch-class palette bias is the 10.5 trap, and the canaries caught it

Task #23, the pitch half of 13.22: real pop clips rivet on a small palette (96%
of notes in the top-5 pitch classes) where the generator spreads (83%, 7-8
distinct classes vs a corpus median of 6). Tried the obvious knob -- re-weight
each candidate toward the pitch classes the melody has already established,
computed from `chosen` so it stays seam-transparent. Swept the strength against
the corpus's 0.96 top-5 share and the pct_stepwise_or_repeat band (0.87):

    strength   top-5 share   pct_stepwise_or_repeat   seam
       0           0.84            0.73-0.81           ok
       3           0.93            0.75-0.82           ok
       5           0.96            0.79-0.87           ok

Against the ONE metric I was watching it looked clean -- concentration up to
0.93, smoothness with margin, seam intact, and the 10.5 reasoning (returning to
a class is orthogonal to stepwise motion) held for pct_stepwise_or_repeat. It
shipped a regression anyway, in a metric I was NOT watching: the 12.10 canaries
failed, pct_repeated_notes degrading 0.323 -> 0.484 (held-out |z|, past the 1.25x
bound). Concentrating onto fewer classes means returning to their pitches more
often, and some of those returns are literal repeats. Excluding the exact-repeat
candidate from the boost kept concentration (0.92) but did NOT clear the canary:
the extra repeats are not only immediate ones. It also broke
test_cadence_targeting_changes_what_is_sung -- the palette peaks the phrase-final
distribution enough that a forced cadence degree no longer moves the output,
even applied after it.

So this is exactly the failure 10.5 named and 12.10 guards: a knob that improves
the number it aims at by degrading a corpus-measured property it was not aiming
at. The canaries did their job; the honest move is to respect them, not widen
the bound. Reverted.

WHAT A REAL FIX LOOKS LIKE. The corpus is BOTH concentrated (0.96 top-5) AND in
its pct_repeated_notes band, so concentration without extra repetition is
achievable -- it just is not a re-weight toward already-sung notes. The corpus
uses a small set of pitch CLASSES realised across octaves and varied contour; a
mechanism that matches it would restrict the phrase's SCALE (drop the one or two
degrees a pentatonic/hexatonic melody omits) and then let the line move freely
within the smaller palette, which lowers the class COUNT directly without
rewarding returns. That is a per-section palette selection interacting with the
chord tones, a bigger change than a knob, and it is where #23 should go if it is
picked up -- not the re-weight tried here. The rhythmic half of 13.22 shipped
(13.22); the pitch half is left with its cost and its real direction named.

### 13.25 The composite declared 34% of its weight on output it cannot produce (B-11)

B-11, from the 2026-08-07 audit. Of the composite's 28 scored metrics, 12 -- the
4 drum metrics (`kicks_per_bar`, `snare_backbeat_score`, `hihat_regularity`,
`drum_syncopation_index`) and 8 velocity metrics (`downbeat_vs_weakbeat_velocity_delta`,
`metrical_accent_consistency`, `phrase_velocity_arc_range`, `phrase_arc_prevalence`,
`melody_velocity_range_full_track`, `melody_velocity_std_dev`,
`chorus_vs_verse_velocity_delta`, `final_chorus_velocity_lift`) -- measure
dimensions this generator STRUCTURALLY cannot emit. Theorytab transcribes melody
and chords only (no drums, no velocity field), and `hookpad_to_midi.py` writes a
constant per-track velocity and no drum track. So `drum_metrics()`/`dynamics_metrics()`
omit these keys on every file the project has ever produced.

THE DISHONESTY WAS IN THE DECLARATION, NOT THE ARITHMETIC. These 12 sat in
`targets.py`'s `WEIGHTS` at 0.028163 each -- **33.8% of the composite's declared
weight** riding on axes no generated song can populate. The composite VALUE was
never wrong: `analyze()` scores `for k in TARGETS if k in metrics` and
renormalises over present metrics (`composite = Σwᵢsᵢ / Σwᵢ`), so an always-absent
metric never entered either sum. That renormalisation is exactly why nobody
caught it -- the number was right, the stated weighting was a lie. A reader
auditing `WEIGHTS` would conclude a third of the score was drums and dynamics.

THE FIX: a fourth role, `aspirational`, distinct from the three in 2.x. Not
`scored` (it is not measured on real output), not `constraint` (no a-priori
correct value), and NOT `reported` -- `reported` means "the evidence cannot
support a band" (`chromatic_chord_share` at prec=1.47), whereas these HAVE a
defensible literature/convention band; the generator simply cannot be tested
against it yet. The bands are kept, in a new `ASPIRATIONAL` dict in `targets.py`,
because they are the target a future expressive layer (Phase 8) would aim at --
demoting is not deleting. Moved out of `LITERATURE_BANDS` into `ASPIRATIONAL_BANDS`
in `derive_targets.py`; `WEIGHTS` renormalised over the surviving 16 scored
metrics (ratios preserved -- pure rescale by 1/(1−0.338), so every composite
score is bit-identical). `role == "scored" iff key in WEIGHTS` still holds and is
still asserted; a new `test_aspirational_iff_declared_and_never_scored` plus a
frozen 12-key regression guard keep a metric from creeping back into scored.

MEASURED SIDE EFFECT, and it is the honest direction. `validate_holdout.py`'s
`weight_share` -- "what fraction of the SCORED weight do the holdout's corpus
metrics cover" -- rose 0.50 → 0.827, because its denominator no longer carries
the 12 dead weights. The 58% calibration coverage headline is unchanged (it is
band-membership, independent of `WEIGHTS`). Search is untouched: the 12 are in
neither `SECTION_TARGETS` nor `CORPUS_MOMENTS`, so `OPTIMIZED`/`HELD_OUT` never
saw them. This is the same act as the 13.x demotions of `chromatic_chord_share`
/`duration_s` to `reported`, one tier over. Suite 712/2 green (was 722/2: −12
parametrised `TARGETS` band cases, +2 new tier tests). THEORY.md gap #4 updated.

### 13.26 The numpy<2 mandate was a taboo standing in for a lockfile (B-14)

B-14. The environment had THREE disagreeing sources of truth: `requirements.txt`
said `numpy>=1.24` (unbounded), `.github/workflows/tests.yml` hand-pinned
`numpy<2` + `pretty_midi==0.2.10` + `mido==1.3.2` + `pytest==8.3.4`, and the dev
venv ran numpy 2.4.6 / pretty_midi 0.2.11 / mido 1.3.3 / pytest 9.1.1. So
`pip install -r requirements.txt` produced a stack CI never exercised, and
CLAUDE.md carried a `numpy<2` "do not upgrade" mandate the working venv already
violated.

THE DECISION (user, 2026-08-07): retire the mandate, pin a modern set, lock it.
The `numpy<2` rule was protective in an era when `pretty_midi` called numpy APIs
removed in 2.0; `pretty_midi 0.2.11` no longer does. The risk in retiring it was
never "does it run" (the suite is green on 2.x) but "are the target BANDS
bit-identical" -- a shifted float in any metric would move a percentile edge and
silently rewrite a band. That is now MEASURED, not assumed:
`python scripts/derive_targets.py --check` re-runs the whole `analyze()` pipeline
over all 30 corpus songs and asserts the regenerated bands equal the committed
literal byte-for-byte. It is a **no-op on numpy 2.4.6** against bands originally
cut under `numpy<2`. That passing check is the bit-identity evidence: the
band-derivation path is stable across the 1.x→2.x boundary. (It does not prove
every intermediate float in every script is identical, but it does prove the one
thing reproducibility hinges on here -- the published bands -- is unchanged.)

THE MECHANISM: a new `constraints.txt` pins the exact test/metric stack
(numpy==2.4.6, pretty_midi==0.2.11, mido==1.3.3, pytest==9.1.1). BOTH CI and the
venv install with `-c constraints.txt`, so the environment that produces the
bands is the environment CI verifies them in -- the thing the old split could
never guarantee. `requirements.txt` keeps compatibility floors and points at
constraints as the authority; CI installs `-c constraints.txt pretty_midi mido
numpy pytest` (still skipping the heavy transcription extras for speed); CLAUDE.md
records the retirement and the "how to move the stack" recipe. Reproducibility is
now pinned by a file under version control, not by a taboo. Full `scripts/check.sh`
GATE GREEN, 712/2, on the pinned modern stack. Supersedes the `numpy<2` line in
the previous CLAUDE.md Environment section and the ad-hoc CI pin.

### 13.27 One composer in scripts/, and the defect gate split along what ships (B-15)

B-15. Two hand-authored composer forks, `compose_v8.py` and `compose_v9.py`,
lived in `scripts/` beside the shipped `compose.py`, and the five-audio-defect
regression gate (`test_compose_v9.py`) exercised `compose_v9`, not `compose.py`.
The audit's worry: `compose.py` could regress those defects with the gate green.

Investigating it surfaced a conflict the audit's one-line fix ("repoint the gate
onto compose.py") could not survive. `compose.py`'s `render()` emits exactly two
instruments -- melody and chords, constant velocity, NO bass and NO drums (the
very fact B-11 / the aspirational tier rests on). But two of the five defects are
defect 3 (a bass track of >100 notes in bass register) and defect 4 (drums with
velocity and timbral spread, crashes, fills). Those test instruments compose.py
does not produce. "The five-defect gate runs against compose.py" is therefore
impossible for 2 of the 5 -- not a thing to force.

THE DECISION (user, 2026-08-07): split the gate along what actually ships.
  - Forks relocated `scripts/` -> `legacy/` (their `sys.path.insert` and the
    importing tests' paths repointed; provenance citations across 8 scripts
    updated). `scripts/` now holds exactly one `compose*.py`.
  - New `tests/test_compose_defects.py` guards the THREE defects the shipped
    composer can regress -- inaudible clicks, sunken chord register, and
    non-repeating choruses -- directly against `compose.py`'s rendered MIDI.
    Verified compose.py passes them today (0 clicks, chord mean pitch 62.1 / min
    50, 0 low-thirds, chorus Jaccard 1.00) -- so this is a true guard, not a
    green-by-construction stub.
  - Defects 3 and 4 STAY in `test_compose_v9.py` as coverage of the compose_v9
    PROTOTYPE, which is the closest thing the repo has to the Phase 8 arrangement
    layer. That file's docstring now says so, so no future reader mistakes it for
    a gate on the shipped path.
This draws the boundary the repo was missing: a gate on what ships, and separate,
labelled coverage of the prototype. Full `scripts/check.sh` GATE GREEN, 718/2
(+5 new defect tests, +1 test_suite_integrity per-module case). If Phase 8 ever
gives `compose.py` a real arrangement layer, defects 3/4 migrate here too.
