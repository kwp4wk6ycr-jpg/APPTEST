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
   22 songs passed QC (`data/qc_report.md`) and calibrate `targets_v6.py`
   (grown from an original 8 after a self-censoring QC-gate bug and a
   melody-track-detection bug were found and fixed — see README "Known
   issues" and `reports/targets_v6_diff.md`).
3. Source of truth for targets is `scripts/targets_v6.py` (22-song
   Hooktheory-Theorytab corpus + literature/csv where the corpus doesn't
   apply). `targets_v5.py`/`targets_v4.py` are previous generations —
   superseded but not contaminated. Ignore targets_v2/v3 except as a record
   of what was rejected.
4. **The corpus is n=22.** That's the current frontier, not a blocker —
   real observed ranges beat literature guesses, and n=22 now supports real
   [p20,p80] percentiles, but don't over-trust exact edges (see
   `reports/targets_v6_diff.md`'s confidence note, especially
   `chromatic_chord_share`). Growing the corpus via the now-proven, de-biased
   fetch→convert→QC pipeline is the highest-value next step.
5. Quick sanity check that everything runs:
     pip install -r requirements.txt
     python scripts/hitmetrics.py data/track_v3.mid    # v4 canonical composition
     python scripts/hitmetrics.py data/track_v6.mid    # CURRENT canonical composition (melody+chords+drums, composite 1.000 vs targets_v6)
     python scripts/hitmetrics.py data/track_v5.mid    # v5 composition, superseded (see data/track_v5_score.txt for its v5 score, reports/targets_v6_diff.md for its v6 score)

Do not trust any pre-2026 corpus-derived values (the old 40-song
auto-transcription run) — those are stale and contaminated. The current
Hooktheory-Theorytab corpus was QC-validated including an ear-check; still
treat it as a small, provisional sample, not a settled calibration.
