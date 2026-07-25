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

## 6. Known metric-design defects

Unfixed as of Phase 1. These are design problems, not sample-size problems —
more data does not fix any of them. ROADMAP Phase 2 addresses them.

| Metric | Defect |
|---|---|
| `chromatic_chord_share` | **Unfalsifiable by construction.** CI spans [0,1] even at n=918; `prec` = 1.47 at n=30, i.e. decorative by the project's own rubric **(measured)**. |
| `melody_metrics()` (all of it) | **Structurally blind to note duration** — reduces to monophony by onset. Proven: fixing 17% of v8's melody notes moved *zero* metrics **(report)**. Any duration defect is invisible to the whole suite. |
| `snare_backbeat_score` | Counts every snare onset unweighted, so it **penalises idiomatic ghost notes**. Should be velocity-weighted. |
| `hihat_regularity` | A dead metronome scores a perfect 1.00; it cannot detect humanisation at all (±6 ms is ~5σ inside its tolerance). |
| `score_metric()` | **Flat plateau.** Any value inside the band scores exactly 1.0, so dead-centre and band-edge are indistinguishable. There is no gradient for a search to climb — this is the single biggest blocker to building a composer on top of it. |
| `time_to_first_hook_s` | Full-song band is (0.48, 93.04) — a 93-second window on a metric whose entire thesis is "fast payoff" **(measured)**. |
| `pct_articulate_notes`, `drum_syncopation_index` | 100% in-band across the corpus — free points **(measured)**. |
| Composite | Compensatory weighted mean, no gating: one catastrophic metric is washed out by the rest. |

### The scorer does discriminate, though

Adversarial check against `targets.py` **(measured)**: uniform random noise
0.525, endless chromatic run 0.601, one note repeated 360× 0.468, two-note
octave siren 0.517 — versus 0.922 for the real composition. So the floor is
~0.5, not 0. **Read every composite on a 0.5–1.0 scale**, not 0–1.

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
