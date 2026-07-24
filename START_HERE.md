# Start here

You are picking up a project to quantify what makes music attractive to Gen Z
listeners (melody/rhythm/harmony only, purely quantitative) and to compose
original music to those specs.

1. Read `README.md` fully — it has full state, file map, and next steps.
2. The framework and app are DONE. The prior blocker (clean vocal
   transcription of hit songs, all-digital) is **RESOLVED**: instead of
   transcribing audio, the corpus now comes from Hooktheory's **Theorytab**
   public JSON (crowd-authored melody+chord transcriptions, fetched and
   QC-validated — see README "The transcription problem: RESOLVED").
   22 songs passed QC (`data/qc_report.md`) and calibrate `targets_v7.py`
   (grown from an original 8 after a self-censoring QC-gate bug and a
   melody-track-detection bug were found and fixed, then rescored under
   `targets_v7.py` after an eagle-eye audit found and fixed several
   `hitmetrics.py` scoring shortcuts — see README "Known issues",
   `reports/targets_v6_diff.md`, and `reports/targets_v7_diff.md`).
3. Source of truth for targets is `scripts/targets_v7.py` (22-song
   Hooktheory-Theorytab corpus + literature/csv where the corpus doesn't
   apply). `targets_v6.py`/`targets_v5.py` are previous generations —
   superseded but not contaminated. `targets_v3.py` is still live (imported
   by `compose_v4.py`, a pre-existing naming quirk). `targets_v2.py` and
   `targets_v4.py` have zero active code path and live in `archive/scripts/`.
4. **The corpus is n=22.** That's the current frontier, not a blocker —
   real observed ranges beat literature guesses, and n=22 now supports real
   [p20,p80] percentiles, but don't over-trust exact edges (see
   `reports/targets_v7_diff.md`'s confidence note, especially
   `chromatic_chord_share`). Growing the corpus via the now-proven, de-biased
   fetch→convert→QC pipeline is the highest-value next step.
5. **The app**: `Music Generation Lab.app` (repo root) is a double-clickable Mac app.
   Build/refresh it with `python3 scripts/build_app.py` (system python3 is
   fine). It is GENERATED from targets_v7.py + hitmetrics.py + the chord
   prior, so it cannot drift from the project; `scripts/verify_app_parity.py`
   proves its JS engine matches hitmetrics.py. Nearly every knob (targets,
   weights, prior, structure, melody params, drums) is editable in-app.
6. **v9: theory-first riff analysis is DONE too** — a music-theory-grounded
   replacement for the old chromatic-interval motif fingerprinting.
   `python3 scripts/quirk_profile.py data/track_v8.mid` prints a ranked
   quirk profile (melody-over-harmony deviations, NCT treatment, modal
   inflection, a typed rhythm battery, scale-degree schema mining, and —
   Python-CLI-only — per-note PPM expectancy/surprisal). The app's Theory
   analysis panel ports 3 of the 4 dimensions (not expectancy) to
   JavaScript; `scripts/verify_theory_parity.py` proves the two engines
   agree (100/100 quirks on `data/track_v8.mid`). Read
   `reports/theory_analysis_design.md` for the design, and README's
   "Theory-first riff analysis (v9)" section for the architecture.
7. Quick sanity check that everything runs. IMPORTANT: hitmetrics.py's bare
   CLI (no --targets) scores against its own old built-in preset, NOT any
   targets_vN.py file -- pass --targets explicitly or the numbers below won't
   match:
     pip install -r requirements.txt
     python scripts/hitmetrics.py data/track_v8.mid --targets targets_v8  # CURRENT canonical composition (voiced chords + melody dynamics, composite 1.000 vs targets_v8)
     python scripts/hitmetrics.py data/track_v7.mid --targets targets_v7  # v8's predecessor (root-position chords, flat velocity), composite 1.000 vs targets_v7
     python scripts/hitmetrics.py data/track_v3.mid    # v4 canonical composition
     python scripts/hitmetrics.py data/track_v6.mid    # v6 composition, superseded (see reports/targets_v7_diff.md for why its score changed)

Do not trust any pre-2026 corpus-derived values (the old 40-song
auto-transcription run) — those are stale and contaminated. The current
Hooktheory-Theorytab corpus was QC-validated including an ear-check; still
treat it as a small, provisional sample, not a settled calibration.
