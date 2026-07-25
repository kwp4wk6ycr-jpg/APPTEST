# archive/

Files with zero active code path in this project -- nothing imports them,
and (for the two targets files) nothing in the README's "how to pick up
the work" instructions runs them. Moved here rather than deleted, per this
project's own established pattern of keeping historical/rejected artifacts
as documented reference (see main README's "Never trust the old purged
corpus" guardrail) instead of erasing the record of what was tried.

- **scripts/targets_v2.py** — historical, corpus-contaminated (the first,
  rejected 40-song auto-transcription corpus). Never imported by any
  compose_vN.py. Kept only to show what was rejected and why (provenance
  comments inside). DO NOT load.
- **scripts/targets_v4.py** — literature/metadata-only targets (corpus
  purged after the transcription contamination was discovered). Despite
  being described as "canonical" in older prose, it was never actually
  imported by any script -- `compose_v4.py` imports `targets_v3.py`
  instead (a pre-existing quirk, documented in `compose_v5.py`'s header).
  Superseded by `targets_v5.py`/`targets_v6.py`/`targets_v7.py`.
- **scripts/extract_pipeline.py** — the original all-digital audio
  transcription attempt (Demucs + librosa pYIN + QC gates), superseded by
  the Hooktheory Theorytab acquisition pipeline (`fetch_theorytab.py` ->
  `hookpad_to_midi.py` -> `qc_theorytab.py`). Too slow / too low-yield
  (3/40 passed QC) and prone to instrument-bleed/pitch-tracking failure
  modes that audio transcription can't avoid. Kept for reference only —
  do not build on this path. `data/full40_clean.json` (still in `data/`,
  not moved) is the evidence of its contamination.

- **app/hit-lab.jsx** and **app/index.html** — the previous React-based
  interactive app and its zero-build CDN loader. Superseded by
  `app/hit-lab.template.html` + `scripts/build_app.py`, which generate a
  single self-contained `app/hit-lab.html` with no React, no Babel, no CDN
  and no `fetch()`. Two reasons for the rewrite: (1) the old app could not
  be launched as a Mac app at all — macOS TCC blocks a Finder-launched
  unsigned app from reading `~/Desktop`, so the local server it needed
  could never read `hit-lab.jsx`; (2) its targets and chord prior were
  hand-copied constants that had already drifted (it was pinned to
  `targets_v6` while the project moved to v7), which the generated build
  makes structurally impossible. Kept for reference; do not build on it.

- **scripts/compose_v4.py**, **scripts/compose_v5.py**,
  **scripts/compose_v6.py**, **scripts/compose_v7.py** — successive
  hand-tuned forks in the compose_vN lineage (v4 -> v5 -> v6 -> v7 -> v8),
  each retuned to score against its matching `targets_vN.py`. Superseded
  by `scripts/compose_v9.py` (current canonical) and, before that, kept
  alive only because `scripts/compose_v8.py` is a live test fixture
  (`tests/test_riff_lift.py`) that forks `compose_v7.py`'s structure.
  Verified as of 2026-07-25: no script or test imports `compose_v4.py`
  through `compose_v7.py` directly (`compose_v8.py` copies their
  approach, it does not `import` them; nothing else references them
  outside docstrings/comments). FROZEN HISTORICAL ARTIFACTS — do not
  audit their composition logic as live code.

  IMPORTANT CAVEAT ON THEIR SCORES: each of these files' near-1.000
  composite score is **circular, not evidence of composition quality**.
  Every compose_vN in this lineage was produced by hand-editing a
  hardcoded note table, rescoring against that version's target file,
  reading which metric missed, hand-editing the note table again, and
  repeating until the metrics landed in-band -- a score -> edit -> rescore
  loop against a target file written by looking at the very corpus being
  scored. A hardcoded note table that was iteratively massaged to hit its
  own targets will always eventually hit its own targets; that is not
  validation of anything about melody/chord/drum quality, and none of
  these composite scores should be cited as such (see
  `targets-fail-out-of-sample` in project memory: n=22-band composites
  don't generalize to real Billboard hits either).

  NOTE: these files locate `hitmetrics.py`/`targets_vN.py` via
  `sys.path.insert(0, os.path.dirname(__file__))`, which resolved to
  `scripts/` before the move. Now that they live in `archive/scripts/`,
  running them directly will fail to import `hitmetrics`/`targets_v3` etc.
  unless those modules are copied alongside or `PYTHONPATH` is set to
  `scripts/`. This is expected and not a regression to fix — these files
  are frozen and are not meant to be run.

- **data/track_v4.mid**, **data/track_v5.mid**, **data/track_v6.mid** —
  the canonical renders of `compose_v4.py`/`compose_v5.py`/`compose_v6.py`
  respectively, from the same lineage above. Verified as of 2026-07-25:
  no test or script reads these three files (only prose in `README.md`
  mentions them as historical scoring records). `data/track_v3.mid` and
  `data/track_v7.mid` are NOT archived here — they are live test fixtures
  (`tests/test_quirk_profile.py` and `tests/test_voice_leading.py`
  respectively read them directly) and must stay in `data/`.
  `data/track_v8.mid` and `data/track_v9.mid` are also NOT archived —
  they are the current parity fixture and canonical composition. MIDI
  files can't hold a code comment, so treat their presence in this
  directory (rather than `data/`) as the "archived" marker itself.

Everything still actively used remains in `scripts/`: `targets_v3.py`
(imported by `compose_v4.py`, which -- despite now living in
`archive/scripts/` -- is still the actual importer of record; see
`compose_v5.py`'s archived header for why that quirk was never fixed),
`targets_v5.py`, `targets_v6.py`, `targets_v7.py` (embedded into the
shipped app by `scripts/build_app.py`'s `TARGET_FILES` list and/or
imported by `targets_v8.py`/`targets_v9.py`/`targets_v10.py`/tests --
current canonical target files), and `scripts/compose_v8.py`/
`scripts/compose_v9.py` (current canonical composers, kept live by
`tests/test_riff_lift.py` and `tests/test_compose_v9.py` respectively).
