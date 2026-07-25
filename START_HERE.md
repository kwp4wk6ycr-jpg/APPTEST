# Start here

> **READ `ROADMAP.md` FIRST (written 2026-07-25).** A full-tree audit found two
> correctness bugs that make the numbers below wrong, and three different "current"
> target versions live at once. Specifically: **the composite for `track_v9` vs
> `targets_v10` is 0.922, not the 0.960 quoted in point 8** (0.960 is its score
> against `targets_v8`, which is what `compose_v9.py` actually imports), and the
> claim that the demo outscores every real hit is an artifact of drum metrics being
> scored as 0.0 on a corpus that has no drum tracks. `ROADMAP.md` carries
> one-command reproductions for all of it, plus the plan to build an actual
> composer. This file and `HANDOFF_PARALLEL_AUDIT.md` are superseded and are slated
> for deletion in that roadmap's Phase 1.

You are picking up a project to quantify what makes music attractive to Gen Z
listeners (melody/rhythm/harmony only, purely quantitative) and to compose
original music to those specs.

1. Read `README.md` fully — it has full state, file map, and next steps.
2. The framework and app are DONE. The prior blocker (clean vocal
   transcription of hit songs, all-digital) is **RESOLVED**: instead of
   transcribing audio, the corpus now comes from Hooktheory's **Theorytab**
   public JSON (crowd-authored melody+chord transcriptions, fetched and
   QC-validated — see README "The transcription problem: RESOLVED").
   30 songs pass QC (`data/qc_report.md`) and calibrate `targets_v10.py`
   (grown from an original 8, then 22, then 30, after a self-censoring
   QC-gate bug, a melody-track-detection bug, and a density/section-name
   gate bias were each found and fixed — see README "Known issues",
   `reports/targets_v6_diff.md`, `reports/targets_v7_diff.md`, and
   `reports/qc_gate_audit.md`). A separate 1,144-song 1958–2022 Billboard
   corpus also exists (`reports/corpus_expansion.md`), built from a local
   26k-entry SheetSage dataset with no fetching required, with an 80/20
   holdout split used for out-of-sample validation.
3. Source of truth for targets is `scripts/targets_v10.py` (30-song
   Hooktheory-Theorytab corpus, corrected for a tempo-map bug that had
   inflated `syncopation_index` — see point 4 — + literature/csv where the
   corpus doesn't apply). `targets_v9.py`/`targets_v8.py`/`targets_v7.py`/
   `targets_v6.py`/`targets_v5.py` are previous generations — superseded
   but not contaminated. `targets_v3.py` is still live (imported by
   `compose_v4.py`, a pre-existing naming quirk). `targets_v2.py` and
   `targets_v4.py` have zero active code path and live in `archive/scripts/`.
   `compose_v4.py`/`compose_v5.py`/`compose_v6.py`/`compose_v7.py` (and
   their `track_v4.mid`/`track_v5.mid`/`track_v6.mid` outputs) are also
   frozen historical artifacts, moved to `archive/scripts/`/`archive/data/`
   — see `archive/README.md`. `compose_v4.py` still imports `targets_v3.py`
   from its new archived location, so `targets_v3.py` stays live regardless.
4. **Corpus size is no longer the blocker it was.** The validated corpus
   grew 22→30 via a de-biased QC pass, and a 1,144-song historical corpus
   with a proven fetch pipeline now exists (see point 2). The real open
   issue is **band validity, not sample count**: a composite score of 1.000
   (e.g. `track_v8.mid` against `targets_v8.py`) is a **circular
   artifact**, not evidence of quality — it means the composition sits
   inside every band built from the same process, not that it sounds like
   a hit. **The "demo outscores all 163 real songs" claim that used to sit
   here was mostly a scoring bug, fixed 2026-07-25** (ROADMAP.md Phase 0.1):
   drumless files were scored 0.00 on three drum metrics instead of having
   them omitted, which penalised every Theorytab corpus song — the format
   has no drums — while the project's own drum-bearing output kept the
   points. Corrected, the real-hit median against `targets_v10` is 0.950 and
   21 of 30 real hits beat the demo. Circularity is still real; that
   particular piece of evidence for it was not.
   The proposed replacement validity metric is **holdout coverage /
   calibration error**, not composite score. Separately,
   `chromatic_chord_share` is flagged as unfalsifiable by construction
   (its CI spans [0,1] even at n=918) — a metric-design flaw, not something
   more data fixes.
5. **The app**: `Music Generation Lab.app` (repo root) is a double-clickable Mac app.
   Build/refresh it with `python3 scripts/build_app.py` (system python3 is
   fine). It is GENERATED from the project's real target file + hitmetrics.py
   + the chord prior, so it cannot drift from the project;
   `scripts/verify_app_parity.py` proves its JS engine matches hitmetrics.py.
   Nearly every knob (targets, weights, prior, structure, melody params,
   drums) is editable in-app. There is no `.jsx` file anywhere in this
   project — the app's source is `app/hit-lab.template.html`
   (plain HTML/vanilla JS), generated to `app/hit-lab.html`.
6. **v9: theory-first riff analysis is DONE too** — a music-theory-grounded
   replacement for the old chromatic-interval motif fingerprinting.
   `python3 scripts/quirk_profile.py data/track_v9.mid` prints a ranked
   quirk profile (melody-over-harmony deviations, NCT treatment, modal
   inflection, a typed rhythm battery, scale-degree schema mining, and —
   Python-CLI-only — per-note PPM expectancy/surprisal). The app's Theory
   analysis panel ports 3 of the 4 dimensions (not expectancy) to
   JavaScript; `scripts/verify_theory_parity.py` proves the two engines
   agree. Read `reports/theory_analysis_design.md` for the design, and
   README's "Theory-first riff analysis (v9)" section for the architecture.
   (This "v9" is the theory-analysis version; unrelated to `compose_v9.py`/
   `targets_v9.py`, which are a separate composition/targets version line.)
7. **Test coverage is DONE**: 300+ tests, first CI in repo history
   (`.github/workflows/tests.yml`), including an executable Python/JS
   parity check (not just a golden-file diff) — see
   `reports/test_coverage.md`.
8. Quick sanity check that everything runs. IMPORTANT: hitmetrics.py's bare
   CLI (no --targets) scores against its own old built-in preset, NOT any
   targets_vN.py file -- pass --targets explicitly or the numbers below won't
   match:
     pip install -r requirements.txt
     python scripts/hitmetrics.py data/track_v9.mid --targets targets_v10  # CURRENT canonical composition (real bass, humanized drums, repeating choruses). Composite 0.922 vs targets_v10 (NOT 0.960 -- that was its targets_v8 score; see the ROADMAP.md banner above)
     python scripts/hitmetrics.py data/track_v8.mid --targets targets_v8  # v9's predecessor (voiced chords + melody dynamics), composite 1.000 vs targets_v8 (this 1.000 is the circular artifact described in point 4)
     python scripts/hitmetrics.py data/track_v3.mid    # v4 canonical composition
     python scripts/hitmetrics.py archive/data/track_v6.mid    # v6 composition, superseded + archived (see reports/targets_v7_diff.md for why its score changed)
     pytest tests/ -q   # 300+ tests, should be green

Do not trust any pre-2026 corpus-derived values (the old 40-song
auto-transcription run) — those are stale and contaminated. The current
Hooktheory-Theorytab corpus was QC-validated, but the ear-check remains
genuinely **unverified** (`data/qc_report.md` says so explicitly — a
6-song listening queue is staged, not completed); still treat the corpus
as a provisional sample, not a settled calibration.
