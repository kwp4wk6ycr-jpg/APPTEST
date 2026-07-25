# Hit-song quantification

Quantify what makes pop music attractive — strictly melody, rhythm, and
harmony; strictly quantitative, no lyrical/production analysis — then compose
original material to those specs and score it. The founding thesis, discovered
early and repeatedly re-confirmed against corpus data:

> **reward = predictability × one calibrated deviation.**
> Common melodic contour + one rare interval. On-grid rhythmic backbone +
> medium syncopation. Familiar chorus loop + one surprising verse chord. Each
> musical layer sits near the peak of an inverted-U, and only one layer
> "surprises" at a time.

The end goal is a **composer**: a system that generates original material from
corpus-derived models. See [`ROADMAP.md`](ROADMAP.md) for the plan to get
there and [`DECISIONS.md`](DECISIONS.md) for the hard-won findings behind
every number below.

## Current state — read this before trusting anything else

Two frameworks work. Nothing composes yet.

- **Measurement works.** [`scripts/hitmetrics.py`](scripts/hitmetrics.py)
  scores any MIDI on 28 metrics (melody/rhythm/harmony/structure/drums/
  dynamics) against [`scripts/targets.py`](scripts/targets.py), generated from
  a 30-song validated corpus.
- **Theory analysis works.** [`scripts/quirk_profile.py`](scripts/quirk_profile.py)
  gives a ranked, evidence-scored profile of how a MIDI riff deviates from
  corpus norms (melody-over-harmony, non-chord-tone treatment, rhythm,
  scale-degree schemas, PPM surprisal).
- **There is no composer.** [`scripts/compose_v9.py`](scripts/compose_v9.py)
  is six hardcoded `(pitch, beat)` note tables and a fixed 12-entry section
  list — hand-authored, not generated. `VERSE_B` is a hand-written second
  melody, not a transformation of `VERSE_A`. The only stochastic element in
  the file is a seeded RNG for ±ms humanization jitter. **No composer script
  imports the theory stack** (`nct_classify.py`, `schema_mine.py`,
  `ppm_surprisal.py`, `reduction.py`, `rhythm_analysis.py`,
  `quirk_profile.py` — verified by grepping the real import graph). The
  measurement engine and the analysis engine are both real; the thing meant
  to use them to generate music does not exist yet.

## Quickstart

```bash
pip install pretty_midi mido numpy pytest      # or: pip install -r requirements.txt
```

Every command below was verified against the current scripts, not copied from
an older doc.

```bash
# Score the current canonical composition against the current canonical targets.
# No --targets flag needed: targets.py is the only targets file and hitmetrics.py
# imports it directly.
python scripts/hitmetrics.py data/track_v9.mid
# -> COMPOSITE SCORE: 0.922  (arch_score and hook_occurrences out of band)

# Regenerate the composition (hand-authored, not generated — see above)
python scripts/compose_v9.py data/track_v9.mid

# Regenerate targets.py from data/validated_midis/ (the only way targets.py
# should ever change — do not hand-edit the generated file)
python scripts/derive_targets.py
python scripts/derive_targets.py --check     # CI check: must be a no-op

# Ranked theory-analysis profile of a MIDI riff (Python ground truth)
python scripts/quirk_profile.py data/track_v9.mid

# Full test suite
pytest tests/ -q                              # 375 passed, 1 skipped

# Build/refresh the double-clickable Mac app from the project's real targets
python3 scripts/build_app.py
```

`Music Generation Lab.app` (repo root) is a double-clickable macOS app with no
server/Node/CDN. It reads a copy installed to `~/Library/Application
Support/Music Generation Lab/` (Finder-launched unsigned apps can't read
`~/Desktop` under macOS TCC — verified directly). Rebuild after any change to
`targets.py`, `hitmetrics.py`'s weights, or the chord prior.

## File map — `scripts/`

| File | Role |
|---|---|
| `targets.py` | **Generated, do not hand-edit.** Single source of truth for target bands. Literal dict; imports nothing. |
| `derive_targets.py` | Regenerates `targets.py` from `data/validated_midis/`. All rationale/citations live here. |
| `hitmetrics.py` | Core scorer. 28 metrics, imports `targets.py` directly. |
| `compose_v9.py` | Current canonical composer — hand-authored note tables (see "Current state"). |
| `compose_v8.py` | `compose_v9`'s predecessor; kept for its historical scoring record. |
| `voice_leading.py` | DP chord-voicing engine (register-aware, low-interval-limit table). Used by `compose_v8/v9`. |
| `corpus_stats.py` | Batch MIDI analysis + percentile/CI summarization; used by `derive_targets.py`. |
| `fetch_theorytab.py` → `hookpad_to_midi.py` → `qc_theorytab.py` | Corpus acquisition: pull Hooktheory Theorytab JSON, convert to MIDI, QC-gate. Output: `data/validated_midis/`. |
| `build_chord_prior.py` | Builds `data/chord_prior_2020s.json`, an empirical chord-transition prior from the validated corpus. |
| `sheetsage_to_midi.py` / `expand_corpus.py` | Build the 1,144-song 1958–2022 historical corpus from a local SheetSage dataset (fit/holdout split, no fetching). |
| `validate_holdout.py` | Scores a holdout split against `targets.py`; reports coverage/calibration error. |
| `corpus_align.py` / `riff_lift.py` | Build the pinned aligned-record contract (scale-degree/chord/metrical-position) from corpus data or a raw MIDI riff. |
| `nct_classify.py` | Classifies notes as chord tones or named non-chord-tones (passing, neighbor, suspension, appoggiatura, escape, anticipation, pedal). Analyzer only — never a generation constraint. |
| `norm_model.py` | `P(scale-degree \| chord, metrical position)`, Dirichlet-smoothed, with deviation reporting. |
| `rhythm_analysis.py` | Typed rhythm battery: metrical histograms, LHL/WNBD syncopation, grouping templates, swing. Supports 6/8, 12/8, compound meters — more than the generator does. |
| `schema_mine.py` | Mines recurring scale-degree/chord/metrical-position frames (Gjerdingen-style) from the corpus. |
| `ppm_surprisal.py` | Multi-viewpoint variable-order PPM model; per-note information content in bits. Python-CLI-only; never injected into the app. |
| `reduction.py` | GTTM/Schenkerian-lite structural-weight reduction; tags quirks structural vs. surface. |
| `quirk_profile.py` | Unified entry point over the six modules above; one comparable signed-z effect size per quirk. |
| `build_app.py` | Generates the standalone Mac app from `targets.py` + `hitmetrics.py`'s weights + the chord prior. |
| `verify_app_parity.py` | Proves the app's JS scorer and `hitmetrics.py` agree on a real export. |
| `verify_theory_parity.py` | Proves the app's JS theory port and `quirk_profile.py` agree. |

The ten `targets_v3`–`v10` modules described in older docs no longer exist —
collapsed into `targets.py` + `derive_targets.py`. `compose_v4`–`v7` and their
target/track artifacts were deleted (recoverable from git history, see
[`DECISIONS.md`](DECISIONS.md)); `compose_v8.py`/`compose_v9.py` are the only
composer scripts left.

## Trust tiers and honest limitations

`targets.py`'s `TARGET_META[metric]['prec']` = mean(edge-CI width) / band
width — read it before trusting any band:

| `prec` | Meaning |
|---|---|
| < 0.50 | usable |
| 0.50 – 1.00 | weak |
| ≥ 1.00 | decorative — this sample size cannot resolve a band this narrow |

At the full-song unit (n=30), only **`mean_chord_surprise` (prec 0.49)**
clears "usable." Everything else is weak (most melody-shape metrics, 0.53–0.90)
or decorative (`n_unique_chords` 1.00, `chromatic_chord_share` 1.47 — the
latter is unfalsifiable by construction, not just under-sampled; see
[`DECISIONS.md`](DECISIONS.md)). **Section-unit precisions are markedly
better** (0.10–0.36 at n=109 sections) — that is the unit to prefer, and it is
the one the Phase 0 tempo-map fix repaired.

Further limits, plain:

- **The ear-check is unverified.** No song in the corpus has been confirmed
  by listening against its recording. `data/qc_report.md`'s automated
  cross-validation proves the *conversion pipeline* is faithful to the
  Theorytab transcription; it cannot prove the transcription matches the
  recording, because Hooktheory's own published stats come from the same
  crowd source (`qc_theorytab.py:809-816` states this itself). A 6-song
  priority listening queue is staged, not completed.
- **Circularity is live out-of-sample.** A composite of 1.000 means a track
  sits inside every band built from the same process — not that it sounds
  like a hit. Re-measured against a 147-song out-of-sample holdout, **0 of
  147** real chart hits reach the hand-tuned demo's score. See
  [`DECISIONS.md`](DECISIONS.md) for the full analysis and why **holdout
  coverage / calibration error**, not composite score, is the proposed
  replacement headline number.
- **The app's JS scorer implements a subset of `targets.py`'s 28 metrics**
  (no dynamics/velocity port) and renormalizes over what it actually scores.

## What's next

[`ROADMAP.md`](ROADMAP.md) has the phased plan (fitness-function fixes →
package layout → a real generative core → form/motif → search →
non-circular validation → the app as a player, not a second engine) and an
honest assessment of which phases are engineering versus open research
problems. [`DECISIONS.md`](DECISIONS.md) has the durable findings — read it
before re-deriving something that has already been measured once.
