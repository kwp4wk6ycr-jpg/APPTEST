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

**The ear-check has never been done.** `data/qc_report.md` says `UNVERIFIED BY
EAR` in its own heading, and a regression test forbids `[x]` from appearing
there. A 6-song listening queue is staged; start with `Golden`, which has 47%
off-grid note durations. Treat the corpus as provisional until someone
listens.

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
