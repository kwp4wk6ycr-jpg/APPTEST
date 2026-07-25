# Holdout validation: retiring composite-1.000 as a validity claim

> ## Correction, 2026-07-25 (ROADMAP.md Phase 0.1)
>
> Every composite score in this report was measured while `drum_metrics()`
> returned an all-zero dict for files with no drum track, and those zeros
> were *scored*. **0 of 40 sampled holdout MIDIs have a drum track** (SheetSage,
> like Theorytab, transcribes melody and chords only), so every holdout song
> took 0.00 on three drum metrics — ~6.7% of total weight — while the
> hand-built demo, which writes drums, kept the points.
>
> **What changes.** Re-measuring the 2016-2020 holdout (n=147) against
> `targets_v8` with drums correctly omitted:
>
> | | as published here | corrected |
> |---|---|---|
> | holdout median composite | 0.522 | **0.662** |
> | holdout max composite | 0.777 | **0.839** |
> | demo `track_v8.mid` | 1.000 | 1.000 (has drums; unchanged) |
> | holdout songs reaching the demo | 0/141 | **0/147** |
>
> **What does NOT change — and this is the important part.** The coverage and
> calibration-error findings in §2-§4 are computed per-metric over
> corpus-grounded metrics only (`validate_holdout.py`'s `NON_CORPUS` set
> excludes all four drum metrics), so they are untouched by this bug. And
> out-of-sample **the circularity conclusion survives intact**: even
> corrected, not one of 147 real chart hits reaches the demo's 1.000, because
> `targets_v8`'s bands were hand-tuned toward that demo. The bug inflated the
> size of the gap; it did not create it.
>
> The gap it *did* create was in-sample. Against `targets_v10`, the 30-song
> validated corpus now shows a median of 0.950 with **21 of 30 real hits
> outscoring the demo** (was 0 of 30). Any restatement of "the demo beats
> every real hit" must say which corpus and which target set it means.

**Author:** statistical-rigor pass, 2026-07-24
**Scope:** `scripts/corpus_stats.py`, `scripts/validate_holdout.py`,
`scripts/targets_v9.py`, and this report. No scorer or composer files were
touched.

**One-line finding:** the project's headline number — `track_v8.mid` scores a
composite of exactly **1.000** — is circular and measures nothing about hit
songs. When the bands behind it are checked against 141 Billboard Year-End Hot
100 songs they were never fit to, they cover a mean of **46%** of that holdout
instead of the ~60% a `[p20,p80]` band implies, and the same 141 real hits
score a median composite of **0.52** (max 0.78) — i.e. **not one** of 141
chart hits reaches the score the hand-built demo hits trivially. The bands are
not describing hits; they are describing one narrow, homogeneity-filtered slice
measured at the wrong unit of analysis, with no error bars.

---

## 1. Why composite-1.000 cannot be a validity claim (circularity)

`compose_v8.py`'s "composition" is a **hardcoded note table**
(`HOOK_A = [(67,0),(67,.5),(64,1.0),...]`, `compose_v8.py:59`), copied verbatim
from v7, which copied v6/v5. The compose_v5/6/7 docstrings narrate the loop
explicitly: **score → see which metric misses → hand-edit the notes →
rescore.** Then the target bands were tuned toward that same fixed melody, and
in at least one case a metric *definition* was moved to match what the
hand-tuning had already been doing:

> `targets_v7.py:40` — `leap_anomaly_count` was redefined because
> "compose_v4/5/6.py's own `extra_metrics()` already used this definition when
> hand-tuning against this metric."

So three things were fit to each other by one author: the melody, the bands,
and a metric definition. A melody and a scorer converging under mutual
adjustment is not evidence — it is a tautology. Some bands are additionally
near-unfalsifiable free points: `hook_occurrences` `(3, 99)` and
`chromatic_chord_share` `(0.00, 0.79)` are so wide that essentially any input
scores 1.0 on them.

Concretely, under `targets_v8` (current scorer):

| MIDI | composite |
|---|---|
| `track_v8.mid` (the hand-built demo) | **1.000** |
| n=22 corpus that *defined* the bands (median / max) | 0.757 / 0.875 |
| 141 Billboard Hot 100 holdout (median / max) | **0.522 / 0.777** |

The demo outscores every real hit, including the 22 songs the bands were
derived from. That is the signature of overfitting to one point, not of a
validity metric.

---

## 2. Out-of-sample coverage (the real test)

A `[p20,p80]` band leaves 20% of a comparable sample below and 20% above, so on
an out-of-sample corpus it should contain **~60%** of songs. `validate_holdout.py`
measures this "inside %" per metric. Scored against the 141-song holdout under
the **current** scorer (the corpus MIDI are single short sections, median ~60
melody notes; the n=22 are multi-section concatenations, median ~229):

```
metric                  v8 band    holdout p20/med/p80   inside%   read
pct_stepwise_or_repeat  0.67-0.77   0.61  0.74  0.85       30%    centered, ~2x too narrow
pct_repeated_notes      0.24-0.43   0.14  0.31  0.48       33%    centered, ~2x too narrow
mean_abs_interval       1.83-2.41   1.48  1.97  2.51       30%    centered, ~2x too narrow
onset_density           1.5-5.0     0.52  0.92  1.56       22%    median LOW
mean_chord_surprise     3.25-4.31   3.31  3.90  4.68       45%    high side clipped
n_unique_chords         3-6         3.00  4.00  5.00       82%    a bit wide
chromatic_chord_share   0.0-0.79    0.00  0.40  1.00       60%    only "in" because band ≈ whole range
arch_score             -0.06-0.18   0.00  0.00  0.33       58%    ok
--- length-confounded (excluded from calibration, see §4) ---
pitch_range_semitones   19-28       7  10  15              11%    fully disjoint (confound)
leap_anomaly_count      4-7         1   2   3               9%    fully disjoint (confound)
time_to_first_hook_s    0.0-15.0    16.6 48.3 74.8          18%   confounded (leading silence)
hook_occurrences        3-99        2   3   4              51%    confounded, also a free band
duration_s              150-220     36.7 67.3 98.6           6%   confounded (section vs track)
```

**Calibration summary (v8, 10 corpus-grounded non-confounded metrics):** mean
coverage **46%**, calibration error **26 pts** (mean `|inside% − 60%|`).

Read carefully: for the top four melody metrics the holdout **median lands
inside the v8 band** — the *centers are right*, the *widths are ~2–3× too
narrow*. That is exactly what `[p20,p80]` point estimates on n=22 produce with
no confidence interval. Two metrics (`pitch_range`, `leap_anomaly_count`) are
fully disjoint, but that is a unit-of-analysis confound, not a real
disagreement — see §4.

### Root causes of the too-narrow widths
- **No CI, ever.** `corpus_stats.py` set bands to bare `[p20,p80]` of n=22 and
  emitted a band for any metric with **≥3 values** (`corpus_stats.py:41`, old)
  — a floor so low the "percentile" is a restatement of the sample minimum.
- **Homogeneity-filtered corpus.** `qc_theorytab.py:176` rejects any song
  outside `1.5–5.0` notes/s. That density floor rejects ballads / half-time R&B
  *as a class* — Beautiful Things, Die With a Smile, What Was I Made For?, Kill
  Bill all failed there in `data/qc_report.md`. Bands fit to a deliberately
  narrowed slice come out narrow. (A separate agent is de-biasing that gate.)

---

## 3. Uncertainty-aware bands (bootstrap CIs)

`corpus_stats.py` now emits, for every metric, a nonparametric percentile
bootstrap (B=10000, seeded) 95% CI on **each band edge**, plus a
**precision** ratio = mean(edge-CI width) / band width. `prec ≥ 1.00` means the
band's edges are less certain than the band is wide — decorative at this n.

The published v9 band is the **CI-band**: `(p20 CI-lower, p80 CI-upper)` — the
widest band the n=22 data cannot rule out. It deliberately over-covers
in-sample (~82%, not 60%), which is the correct conservative behaviour for a
scoring gate: don't fail a track over a difference this little data resolves.

Full-song unit (n=22), v8 point band → v9 CI-band:

```
metric                  v8 point     v9 CI-band     prec
pct_stepwise_or_repeat  0.67-0.77    0.63-0.81      0.75
pct_repeated_notes      0.24-0.43    0.23-0.49      0.57
mean_abs_interval       1.83-2.41    1.69-2.67      0.71
arch_score             -0.06-0.18   -0.24-0.27      0.85
onset_density           1.5-5.0*     1.79-3.08      0.77   (*v8 was literature)
mean_chord_surprise     3.25-4.31    2.89-4.62      0.59
n_unique_chords         3-6          2.2-7.8        0.82
chromatic_chord_share   0.0-0.79     0.0-1.0        0.34   LOW-INFO (edges span whole range)
hook_occurrences        3-99         3.0-8.0        1.00   decorative at n=22
```

**Median precision 0.69 at n=22.** By 1/√n scaling, corpus_stats.py reports
you need **n≈42** for "usable" (0.50) and **n≈96** for "good" (0.33) precision
on the full-song unit. This is the concrete target for the corpus-expansion
effort.

---

## 4. The excerpt-length confound, handled explicitly

The n=22 corpus and the 141 holdout differ in **unit of analysis**: full-song
concatenations (~229 notes) vs single sections (~60 notes). Five metrics scale
with how much melody is measured, so a raw cross-corpus gap on them is an
artefact. Measured length-sensitivity on the holdout (Spearman ρ vs
`n_melody_notes`): `hook_occurrences` +0.55, `pitch_range` +0.25,
`leap_anomaly_count` +0.17, all p<0.05; `duration_s` and `time_to_first_hook_s`
are length/offset by construction.

Two further, separable artefacts were found in the SheetSage converter output
and must be stated so they are not mistaken for musical facts:

- **Leading silence.** The 141 excerpts carry a median **44 s** of leading
  silence (the section starts partway into the song's absolute timeline; max
  189 s). `time_to_first_hook_s` and `duration_s` are measured from absolute
  t=0, so this alone explains their disjoint bands. Rebased to first onset, the
  holdout's `time_to_first_hook_s` p20/med/p80 drops from 16.6/48.3/74.8 to
  **0.0/0.8/4.7 s**, and `onset_density` rises from 0.9 to **2.8/s**.
- **Forced 120 BPM.** `sheetsage_to_midi.py` writes `initial_tempo=120` for
  every file regardless of the song's real tempo. This is a `tempo_bpm`
  artefact (holdout `tempo_bpm` is a constant 120) and, more importantly, it
  inflates `syncopation_index`: re-slicing the n=22 corpus into sections and
  forcing 120 BPM raises their syncopation by a paired median **+0.32**. This
  is why **`syncopation_index` is treated as PROVISIONAL** here and is excluded
  from every conclusion — a separate agent is investigating it as a converter
  bug, and it also collapsed to ~0 under the in-flight metric rewrite.

**Handling in v9:** length-confounded metrics are tagged `[LENGTH-UNIT]` and
given *two* bands — a full-song band in `TARGETS` and a section band in
`SECTION_TARGETS`. `duration_s` and `tempo_bpm` keep their literature/metadata
full-track values (the corpus MIDI under-represent true track length, so a
corpus band there would itself be an artefact). `validate_holdout.py` excludes
the length-confounded set from its calibration summary by default
(`--include-confounded` to override).

### Match the unit, and the disagreement mostly vanishes
Exploding the same 22 songs into their **84 labelled sections** (via the
`.sections.json` sidecars) puts them at the holdout's unit (median 60 vs 60
notes). The section-unit CI-bands (`targets_v9.SECTION_TARGETS`), validated on
the 141 holdout under the current scorer (excluding provisional syncopation):

```
metric                  v9 SECTION CI-band   holdout coverage   (v8 full-song band)
pct_stepwise_or_repeat  0.58-0.87                 69%             30%
pct_repeated_notes      0.09-0.52                 74%             33%
pitch_range_semitones   7.0-17.0                  82%             11%  <- confound resolved
mean_abs_interval       1.30-2.74                 72%             30%
leap_anomaly_count      1.0-5.0                   93%              9%  <- confound resolved
arch_score             -0.25-0.40                 75%             58%
onset_density           2.02-3.49                 62%             92%
mean_chord_surprise     2.91-4.59                 72%             47%
n_unique_chords         2.0-5.0                   89%             83%
chromatic_chord_share   0.0-1.0                  100%             60%  (low-info band)
time_to_first_hook_s    0.0-5.26                  82%             97%
hook_occurrences        1.0-4.0                   88%             51%
duration_s              14.14-35.67               75%              0%  <- confound resolved
```

**Mean holdout coverage rises from v8's 46% to ~79%** at the section unit. The
CI-bands run above the 60% ideal because they are deliberately conservative;
the *point* section bands (`p20,p80`, printed by `corpus_stats.py`) sit closer
to 60% and are the right choice if you want nominal calibration rather than a
lenient gate.

---

## 5. Recommended replacement headline metric

**Retire "composite = 1.000".** Replace it with an out-of-sample calibration
number produced by `validate_holdout.py`:

> **Holdout coverage / calibration error** — the mean fraction of a corpus the
> bands were *not* derived from that lands inside each band, versus the 60% a
> `[p20,p80]` band targets. Current state: **v8 = 46% (26 pts error);
> v9 section-unit CI-bands = ~79%** on the 141-song Billboard holdout.

Why this and not composite-1.000: it is measured on data outside the fitting
loop, it cannot be gamed by hand-editing one melody, it degrades honestly when
the bands are wrong, and it re-runs cheaply on a bigger corpus. Report it
alongside **median precision** (0.69 at n=22) so the audience knows how much of
the remaining gap is "wrong bands" vs "not enough data yet".

Regenerate both whenever the corpus grows:
```
python scripts/corpus_stats.py --midi-dir <corpus> --band ci --out scripts/targets_v10.py
python scripts/validate_holdout.py --targets targets_v10 --midi-dir <held-out slice>
```

---

## 6. Re-derivation against the new 1,144-song corpus (measured, not projected)

A parallel effort landed a 1,144-song Billboard corpus spanning 1958–2022
(`data/sheetsage/corpus/<era>/`, manifest `data/corpus_songlist_sheetsage.csv`,
report `reports/corpus_expansion.md`) with a pre-declared **918 fit / 226
holdout** split. Because all the machinery in this pass was built to re-run
cheaply, re-deriving was a ~2-minute job rather than a research project, so
this section reports **measured** numbers, not projections. (Same unit as the
141-song holdout — single sections, median 52–55 melody notes — and same
preprocessing: rebased to first onset. `syncopation_index` and `tempo_bpm` are
excluded throughout for the converter reasons in §4.)

**Result 1 — precision improves ~3×, as predicted.** Median precision
(edge-CI width / band width) falls from **0.31 at n=84 → 0.11 at n=918**. The
bands are now genuinely resolved; §3's estimate that n≈96 would reach "good"
(0.33) was conservative.

**Result 2 — v9's section bands hold up on a completely independent holdout.**
`targets_v9.SECTION_TARGETS` were derived from 84 sections of 22 songs, all
2023–2025. Applied to the 226-song 1958–2022 holdout they cover a mean
**81%** — i.e. bands fit to a handful of recent songs generalise across six
decades. That is real external validation, and the strongest evidence in this
report that the *widened* bands describe something about pop melody rather
than about one corpus.

**Result 3 — the n=918 bands largely confirm v9, they don't overturn it.**

```
metric                  v9 SECTION (n=84)   NEW fit (n=918) CI   prec   226-holdout cov
pct_stepwise_or_repeat  0.58-0.87           0.56-0.84            0.11        67%
pct_repeated_notes      0.09-0.52           0.13-0.48            0.11        69%
pitch_range_semitones   7.0-17.0            8.0-17.0             0.19        77%
mean_abs_interval       1.30-2.74           1.44-2.79            0.12        69%
leap_anomaly_count      1.0-5.0             1.0-3.0              0.00*       81%
arch_score             -0.25-0.40           0.0-0.33             0.12        62%
onset_density           2.02-3.49           1.70-3.14            0.10        63%
mean_chord_surprise     2.91-4.59           2.94-4.55            0.06        70%
n_unique_chords         2.0-5.0             2.0-4.0              0.00*       79%
chromatic_chord_share   0.0-1.0             0.0-1.0              0.00*      100%
time_to_first_hook_s    0.0-5.26            0.0-4.42             0.19        80%
hook_occurrences        1.0-4.0             1.0-4.0              0.50        95%
duration_s              14.14-35.67         15.22-31.99          0.08        63%
* prec=0.00 is degenerate, not perfect: small-integer metrics pin their
  percentile to a single integer, so the bootstrap CI collapses. Read those
  bands as "1-3 distinct leap sizes", not as high-precision measurements.
```

Most bands move by less than their own CI width. The material changes are
`leap_anomaly_count` (5→3 upper) and `n_unique_chords` (5→4 upper), both
tightening, and `chromatic_chord_share` remaining `[0,1]` — confirming §7's
verdict that it is unfalsifiable by construction, not merely under-powered.

**Result 4 — with n=918, point bands become well-calibrated.** The
`[p20,p80]` point bands from the 918-song fit set cover a mean **71%** of the
226-song holdout, a **calibration error of 11 pts** vs v8's 26. At this n the
CI-band's leniency is no longer needed: **point bands are the right choice
once n is in the hundreds**, and the CI-band should be reserved for small
corpora.

**Recommended next step (not done here — outside this pass's file ownership):**
generate `targets_v10.py` from the 918-song fit split and validate on the 226
holdout:
```
python scripts/corpus_stats.py --midi-dir <fit split> --band point --out scripts/targets_v10.py
python scripts/validate_holdout.py --targets targets_v10 --midi-dir <holdout split>
```
Use `--band point` (not `ci`) at this n, per Result 4. Note the fit/holdout
split must be honoured from the manifest's `split` column — do not re-derive on
all 1,144 and then "validate" on a subset of the same songs, which would
reintroduce exactly the circularity this report exists to remove.

---

## 7. What remains unresolvable at current n

*(§6 resolves several of these for anyone who adopts the 918-song corpus; the
list below describes the state of `targets_v9` as shipped, at n=22/n=84.)*

- **n=22 is too small for precise bands.** Median precision 0.69; two metrics
  (`hook_occurrences`, and `syncopation` when it is fixed) have edge-CIs wider
  than the band itself. No statistical trick fixes this — it needs n≈42+ (the
  corpus-expansion effort). v9's CI-bands are the honest interim: wide, labelled
  with `prec`, explicitly provisional.
- **`syncopation_index` is untrustworthy right now.** Length-independent, so it
  should have been the cleanest cross-corpus signal, but it is entangled in the
  120-BPM converter artefact *and* an in-flight metric rewrite that collapsed
  the corpus values to ~0. Marked PROVISIONAL in v9; excluded from all
  conclusions. Re-derive once that lands.
- **`chromatic_chord_share` is near-unfalsifiable.** Even the section CI-band
  spans `[0,1]`. Kept only so the metric is not silently dropped; it carries
  essentially no discriminative power at this n and possibly by construction.
- **Drums & velocity have no corpus data at all.** Hooktheory carries neither;
  the four drum metrics read exactly 0.0 for every corpus song (corpus_stats.py
  now correctly refuses to emit a `(0,0)` band and keeps the literature
  default). These stay literature/convention until a corpus with real drum and
  velocity data exists.
- **The corpus is still homogeneity-filtered.** Until `qc_theorytab.py`'s
  1.5-notes/s density gate is relaxed (separate agent), even a larger corpus
  built the same way will under-represent ballads and half-time R&B, and the
  bands will stay biased toward up-tempo material.
