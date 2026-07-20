# Start here

You are picking up a project to quantify what makes music attractive to Gen Z
listeners (melody/rhythm/harmony only, purely quantitative) and to compose
original music to those specs.

1. Read `README.md` fully — it has full state, file map, and next steps.
2. The framework and app are DONE. The one open blocker is getting clean vocal
   transcriptions of hit songs (all-digital). See README "solving the
   transcription problem."
3. Source of truth for targets is `scripts/targets_v4.py` (corpus purged).
   Ignore targets_v2/v3 except as a record of what was rejected.
4. Quick sanity check that everything runs:
     pip install -r requirements.txt
     python scripts/hitmetrics.py data/track_v3.mid

Do not trust any previously-generated corpus data. Validate transcriptions by
ear before calibrating anything from them.
