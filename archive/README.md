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

Everything still actively used remains in `scripts/`: `targets_v3.py`
(imported by `compose_v4.py`), `targets_v5.py` (`compose_v5.py`),
`targets_v6.py` (`compose_v6.py`), `targets_v7.py` (`compose_v7.py`,
current canonical).
