# GLOSSARY.md — project vocabulary

Terms this project uses in a specific way. Naming drift is a real failure mode
here: `targets_v7` was described as current in **23 places** while a different
file was actually loaded, and a headline composite of **0.960** was quoted for
months when the real number was **0.922**. Use these words as defined.

---

## Metric roles — the most important three words in the repo

| Term | Meaning |
|---|---|
| **scored** | (28 metrics) Has a defensible corpus band and discriminates. Enters the composite, carries a `WEIGHTS` entry. |
| **constraint** | (2) Validity check whose correct value is known *a priori*. Pass/fail. **Never** in the composite. |
| **reported** | (4) Computed and printed, deliberately not scored, because the evidence cannot support a band. Each carries its reason. |

**Free point** — a metric every valid input satisfies that nonetheless carries
weight, contributing its full weight unconditionally. Looks like evidence, is
arithmetic. The `scored`/`constraint` split exists to make free points
impossible; the invariant *role == "scored" iff it carries a weight* is asserted
in CI.

## Scoring

- **Composite** — the weighted sum over `scored` metrics. Says **legal, not
  good.** A composite of 1.000 was called a circular artifact in `DECISIONS.md`
  §4 and 0.989 earns no more trust.
- **Coverage** — the headline number. Given songs the bands were *never shown*,
  does each band contain the fraction of them it advertises? Currently **58%**
  against the **60%** a `[p20, p80]` band claims.
- **Calibration error** — how far coverage sits from nominal, in points.
  Currently **12**.
- **Band** — a `(lo, hi)` interval in `targets.py`, by default the corpus
  `[p20, p80]`.
- **`prec`** — `mean(edge-CI width) / band width`. **< 0.50 usable · 0.50–1.0
  weak · ≥ 1.00 decorative.** A decorative band cannot be resolved at that n.
  Read it before trusting a band.
- **Reporting scorer vs. search objective** — two functions, two jobs. The
  reporting scorer is a **flat plateau on purpose**: bands are intervals, so it
  correctly refuses to rank two candidates inside one. A search needs a gradient,
  so `search_objective.py` is separate. A test asserts that evaluating a
  candidate leaves the reporting scorer untouched.

## Corpus populations — do not conflate these

| Term | n | What |
|---|---|---|
| **The corpus** / QC corpus | **30 songs, 109 sections** | `data/validated_midis/`. Source of every corpus-derived band. |
| **HARD PASS set** | **22 songs** | `qcPassedSongs`. The shipped PPM model's training set. |
| **The holdout** | **147 songs** | 2016–2020, out-of-sample, single-section excerpts. Coverage is measured here. |
| **The full/historical corpus** | **1,144 songs** | Billboard 1958–2022, SheetSage. **Grammar only, never bands.** |

- **Theorytab / Hookpad** — Hooktheory's crowd-authored transcription format.
  One tab per song **section**, which is why no corpus song repeats a label.
- **HARD PASS** — the QC tier that admits a song to the corpus (`qc_report.md`).
- **UNVERIFIED BY EAR** — a string pinned by a regression test because it is
  still true: 24 of 30 corpus songs have never been listened to.

## Generation

- **The composer** — `compose.py`. Writes a whole song: form, harmony, melody,
  development. No hand-authored note or section tables, asserted by an **AST guard**.
- **The beam / the search** — `search.py`. Commits **phrase by phrase**, only at
  real phrase boundaries — anywhere else the sampler fabricates a phrase ending.
  Ranks by **rank-within-slot**, not a fixed threshold.
- **The family** — the 12 candidates the beam emits unattended, across the corpus
  tempo band and both harmony modes.
- **Cell** — the unit the verse is developed through, via the four
  transformations `motif.py` measured this corpus to actually use.
- **Retiming, not regeneration** — a repeated chorus is generated once and
  retimed, so repeats are note-identical *by construction*.
- **Seam** — a phrase boundary in the beam. "Seam-transparent" = a change that
  does not alter what the next phrase sees.
- **Pickup** — an anacrusis. Rate is corpus-derived.

## Validation

- **The ear check** — `ear_check.py`. Listening to *corpus* transcriptions to see
  if they are right. 6 of 30 done.
- **The A/B** — `listen_ab.py`. Blind listening on *generated* output vs real.
  Round 6 as of 2026-08-06. Round 3 was the first kit to pass its own audit.
- **Tell** — a cue that lets a listener identify the generated clip without
  musical judgment (a dropout, a register oddity, triads-only harmony). Tells
  invalidate the A/B; the build-time **adversarial sweep** hunts them before the
  listener does.
- **Canary** — a held-out corpus-measured property watched for regression while a
  knob is tuned elsewhere. **Bound: 1.25× |z|.** If a canary fails, revert; do
  not widen the bound. (`DECISIONS.md` §12.10)
- **The 10.5 trap** — the project's characteristic failure: a knob that improves
  the metric it aims at while degrading a corpus property it was not aiming at.
  Named §10.5, guarded §12.10, worked example §13.24.

## Theory terms as used here

- **Arch score** — melodic contour shape; a **mean over phrases**, which is
  exactly the axis a phrase-by-phrase beam commits along. That coupling is why it
  drifted in Phase 5.
- **NCT** — non-chord tone. `nct_classify.py`.
- **Frustrated leading tone** — a leading tone that resolves down rather than up;
  tolerated in an inner voice at lower cost.
- **Low interval limit** — the minimum pitch at which an interval of a given size
  stops sounding like mud. Indexed by interval size (Adler).
- **Close position** — adjacent voices within `CLOSE_POSITION_MAX = 4` semitones.
  **93.9%** of corpus voicings, measured.
- **IC / surprisal** — information content from the PPM model, in bits. The
  formalisation of "predictability" in the founding thesis.
- **PPM** — Prediction by Partial Matching, the n-gram model in `ppm_surprisal.py`.
- **Viewpoint** — a derived musical feature stream the PPM models. For generation,
  **condition** viewpoints on chord and metrical tag; do not marginalise.

## Process

- **The gate** — `scripts/check.sh`. Nothing advances on a red suite.
- **Parity** — the JS scorer in `app/hit-lab.html` must agree with `hitmetrics.py`
  (`verify_app_parity.py`) and `quirk_profile.py` (`verify_theory_parity.py`).
- **Supersede** — the only legal way to reverse a decision: append a new dated
  `DECISIONS.md` entry referencing the old one. Never edit or delete a past entry.
