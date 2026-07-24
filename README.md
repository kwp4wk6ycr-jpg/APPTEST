# Gen Z Hit-Song Quantification — Project Handoff

## What this project is
Quantify what makes music maximally attractive to Gen Z listeners — **strictly
melody, rhythm, and harmony; strictly quantitative** (no qualitative/lyrical/
production analysis) — then **compose original material to those specs** and
score it. Everything reduces to one principle discovered early and validated
repeatedly:

> **reward = predictability × one calibrated deviation.**
> Common melodic contour + one rare interval. On-grid rhythmic backbone +
> medium syncopation. Familiar chorus loop + one surprising verse chord.
> Fast payoff + dense hook recurrence. Each musical layer sits near the peak
> of an inverted-U, and only one layer "surprises" at a time.

## Current state (as of handoff)
- **Measurement framework: DONE and validated.** `hitmetrics.py` scores any MIDI
  on 19 metrics across melody/rhythm/harmony/structure/drums.
- **Composition: DONE for melody + chords + drums, all targets hit.**
  `compose_v7.py` generates melody, chords, and drums together and scores
  all three against `targets_v7.py` via `hitmetrics.py`'s own weighted
  composite (19 metrics total). Canonical output = `data/track_v7.mid`,
  composite 1.000, every metric in-range (`compose_v4.py`/`track_v3.mid`
  remain as the literature-only predecessor). **Melody/chord metrics (15)
  are corpus-hooktheory-derived; the 4 drum metrics are literature/
  convention** — Hooktheory Theorytab (the entire corpus source) has no
  drum data, so there's no way for drum targets to be corpus-derived from
  this pipeline; see `hitmetrics.py`'s `drum_metrics()` docstring and
  "Known issues" for the full reasoning and lower-confidence caveat.
- **Interactive app: DONE, launchable, generated from the project.**
  `Music Generation Lab.app` (repo root) is a double-clickable Mac app. It opens a single
  self-contained page — no server, no Node, no CDN — that ports the full
  19-metric v7 scorer (melody, rhythm, harmony, structure **and** drums) to
  JavaScript, with a piano roll, live scorecard, Web Audio playback,
  candidate families, MIDI export and analysis export.
  ```
  python3 scripts/build_app.py     # build + install, then double-click the app
  ```
  **It cannot drift from the project:** `scripts/build_app.py` generates it
  from `targets_v5/v6/v7.py`, `hitmetrics.py`'s `WEIGHTS` and
  `data/chord_prior_2020s.json`, so the app's numbers *are* the project's
  numbers, and `scripts/verify_app_parity.py` re-scores an app-generated
  song with the real `hitmetrics.py` to prove the two engines agree (they
  currently match on all 19 metrics). Nearly everything is editable live in
  the app — all 19 target ranges, all 19 weights, the chord prior, song
  structure, chord-progression pools, melody generation parameters, scale,
  key set, tempo range and drum pattern — with presets for v5/v6/v7 and
  JSON config import/export.
- **Corpus calibration: DONE (small-sample), current targets in `targets_v7.py`.**
  The two auto-transcription attempts (full-mix; then Demucs+pYIN) both
  produced contaminated melody data and were abandoned. The replacement
  pipeline uses **Hooktheory Theorytab** public JSON (fetch → convert →
  QC-validate), which sidesteps audio transcription entirely — see
  "Corpus acquisition pipeline" below. Of 30 candidate 2023–2025 hits run
  through QC, **22 passed all hard gates** and form the validated corpus in
  `data/validated_midis/` (full detail: `data/qc_report.md`). `targets_v7.py`
  derives the six melody-shape metrics + syncopation + three chord metrics
  from those 22 songs as **[p20, p80]**, under scoring logic that was
  audited and fixed (ground-truth chord timing, richer chord templates,
  distinct-leap counting, regression-based arch scoring — see
  `reports/targets_v7_diff.md` for exactly what was wrong and what changed).

- **Theory-first riff analysis (v9): DONE.** `scripts/quirk_profile.py`
  replaces the old harmony-blind, theory-free motif fingerprinting with a
  music-theory-grounded "quirk profile": import a MIDI riff and get a ranked
  list of *named* deviations from the corpus norm — melody-over-harmony
  cells (e.g. "b7 over I"), NCT treatment habits, modal inflection, a typed
  rhythm battery (metrical-position histograms, LHL/WNBD syncopation,
  named grouping templates like tresillo, swing), scale-degree schema
  mining (Gjerdingen-style stock frames the riff uses/avoids), and — Python
  CLI only — per-note expectancy/surprisal from a multiple-viewpoint PPM
  model. Every quirk ships with its evidence counts, a cross-dimension-
  comparable effect size (a signed Wald z), a significance flag, and a
  structural-vs-surface tag, so "this riff is leapier than the norm" becomes
  "this riff's leaps arpeggiate the underlying 7th chords, and it's a
  *structural* habit, not ornamentation."
  ```
  python3 scripts/quirk_profile.py data/track_v8.mid    # ranked quirk profile, Python ground truth
  ```
  The app ports the same engine to JavaScript for 3 of the 4 dimensions
  (melody_harmony, rhythm, schema — expectancy/PPM's corpus model is never
  injected into the app, so it stays Python-CLI-only): import a MIDI riff
  in the Theory analysis panel to see the same ranked quirks, toggle which
  ones to reinforce, and generate a "theory blend" biased toward them.
  Architecture: Python is the ground truth (`scripts/quirk_profile.py`
  unifies 5 analysis layers — `nct_classify.py`, `norm_model.py`,
  `rhythm_analysis.py`, `schema_mine.py`, `ppm_surprisal.py`, plus
  `reduction.py` for the structural/surface split); `scripts/build_app.py`
  injects slimmed corpus models (`norm_model.json`, a top-400-by-salience
  `schema_frames.json`, and computed rhythm norms) into the app at build
  time, and the app's JS is a faithful line-for-line port run against those
  SAME injected tables. `scripts/verify_theory_parity.py` proves the two
  engines agree (100/100 quirks matched on `data/track_v8.mid`, evidence
  counts exact, effect sizes within 1e-9) — see "Files" below and
  `reports/theory_analysis_design.md` for the full design survey (method
  literature, the pinned aligned-record contract, and the task
  decomposition across all 6 build waves).

## The one open problem
~~Getting clean vocal-topline MIDI transcriptions~~ — **solved** (see above).
The real open problem now is **corpus size**: n=22 validated songs is enough
to replace literature guesses with real observations and use real
percentiles, but still not enough to trust exact range edges (see
`reports/targets_v7_diff.md`'s confidence read —
`chromatic_chord_share` still looks like it may be a small-sample artifact
rather than a settled finding). The fetch→convert→QC pipeline is proven,
repeatable, and no longer self-censoring its own results (v6 fix) or
scoring harmony through a lossy re-detection that ignored ground truth
(v7 fix); the highest-value next step is running more songs through it,
not changing how it works. See "Where the vision goes next" below.

## Trust tiers for the current targets (targets_v7.py)
- **Solid:** tempo (99–122), duration (150–220) — confirmed by 3 independent
  public-metadata sources (unchanged from v4/v5; Theorytab excerpts can't
  ground full-song tempo/duration, see `targets_v7.py` header).
- **corpus-hooktheory (n=22, [p20,p80] range, moderate confidence — see
  `reports/targets_v7_diff.md`):** all six melody-shape metrics
  (`pct_stepwise_or_repeat`, `pct_repeated_notes`, `pitch_range_semitones`,
  `mean_abs_interval`, `leap_anomaly_count`, `arch_score`), plus
  `syncopation_index`, `mean_chord_surprise`, `n_unique_chords`,
  `chromatic_chord_share`. Real observed data, not literature guesses — n=22
  supports real percentiles, but treat exact edges as a working
  calibration, not a finished one (`chromatic_chord_share` especially).
- **Never trust the old purged corpus.** If you find pre-2026 corpus-derived
  values (the 40-song auto-transcription run), they are stale and
  contaminated — `targets_v7.py` is the current source of truth.

---

## Files

### scripts/
- **hitmetrics.py** — core scorer. `python hitmetrics.py song.mid [--json out]`.
  Computes all metrics, scores vs `TARGETS` dict at top of file, prints report.
  Melody-track auto-detection, Krumhansl key finding, LHL syncopation,
  chord-surprise in bits, n-gram hook detection. Supports `--prior <path>`
  to score `mean_chord_surprise` against an external empirical chord prior
  (e.g. `data/chord_prior_2020s.json`) instead of the built-in hand-guessed
  `CHORD_PRIOR`; additive, doesn't change default behavior.
- **corpus_stats.py** — batch analysis + target recalibration. Two modes:
  `--midi-dir DIR` (full recalibration from MIDIs) or `--csv FILE` (partial,
  from tempo/duration/mode metadata). Default emits a new TARGETS dict at
  [p20,p80] — this is what `targets_v6.py`/`targets_v7.py` used directly
  (n=22 is large enough for the default statistic; `targets_v5.py` at n=8
  used [min,max] instead, see that file's header).
- **compose_v4.py** — parametric composer, scored against `targets_v3.py`
  (see that file's entry below for why v3, not v4). Builds an arrangement
  to spec (cold-open hook, verse/pre/chorus/bridge, I–V–vi–IV chorus,
  surprise verse chord, medium syncopation), scores it, prints per-metric
  pass/fail. Canonical v4 output is `data/track_v3.mid`. Left as-is (not
  repointed at v5/v6/v7) so its documented v4 behavior stays reproducible —
  see `compose_v5.py`.
- **compose_v5.py** — melody-retuned fork of `compose_v4.py`, scored against
  `targets_v5.py`'s corpus-calibrated ranges. Same section/chord structure;
  the melody phrases (pitch range, contour shape) were adjusted to fit v5's
  narrower/shifted corpus bands — see the file's header comment for exactly
  what changed and why. Canonical v5 output: `data/track_v5.mid` (score
  report: `data/track_v5_score.txt`). Under `targets_v6.py` its composite
  drops to 0.956, 3 near-misses — see `reports/targets_v6_diff.md`. Superseded
  by `compose_v6.py`.
- **compose_v6.py** — melody-retuned fork of `compose_v5.py`, scored against
  `targets_v6.py` and `hitmetrics.py`'s now-empirical default `CHORD_PRIOR`.
  Closes all 3 of `compose_v5.py`'s v6 near-misses via composition changes
  only (never a target change, per guardrail #2) — see the file's header for
  exactly what changed and why. Under `targets_v7.py` its composite drops to
  0.947, 2 near-misses (see `scripts/compose_v7.py`'s header) — superseded
  by `compose_v7.py`.
- **compose_v7.py** — melody-retuned fork of `compose_v6.py`, scored against
  `targets_v7.py`, built after an eagle-eye audit found and fixed several
  scoring shortcuts in `hitmetrics.py` (ground-truth chord timing instead of
  one-guess-per-bar, 7th-chord templates, distinct-leap-size counting, a
  regression-based `arch_score` — see `targets_v7.py`'s header for full
  detail on each). Closes the 2 resulting near-misses via composition
  changes only — see the file's header for exactly what changed and why.
  **CURRENT canonical composition:** `data/track_v7.mid`, composite
  **1.000**, all 19 metrics pass (score report: `data/track_v7_score.txt`).
- **build_app.py** — generates `app/hit-lab.html` from the project's real
  target files, weights and chord prior, and installs it to
  `~/Library/Application Support/Music Generation Lab/` (where `Music Generation Lab.app` reads it).
  Runs on system `python3` — no venv, no numpy needed. Run it after any
  change to `targets_*.py`, `hitmetrics.py`'s `WEIGHTS`, or the chord prior.
- **verify_app_parity.py** — rebuilds a song exported from the app as a
  real MIDI file, scores it with `hitmetrics.py`, and diffs that against
  the metrics the app's own JS engine reported. This is what keeps the JS
  port honest (audit finding #9 was exactly this class of drift); it found
  two genuine bugs on its first run — see "Known issues".
- **verify_theory_parity.py** — the v9 sibling of `verify_app_parity.py`:
  given an app export JSON containing `imported_riff_theory_profile` (the
  app's `dlJson` "export analysis" button includes this whenever a MIDI
  riff has been imported), recomputes the Python quirk profile for the
  SAME riff (`--riff`, defaults to `data/track_v8.mid`) via
  `quirk_profile.analyze_midi_file`, patches the schema-table loader to
  `build_app.py`'s injected top-400 table (not the full ~17k-frame cache —
  the app is defined to use the slim table, so that's the only
  apples-to-apples comparison), and diffs the two quirk sets keyed by
  (dimension, name, cell): evidence counts exact, effect size within 1e-9,
  significance + structural/surface tags exact. Restricted to the 3
  dimensions the app ports (melody_harmony, rhythm, schema); expectancy is
  Python-CLI-only and excluded from the comparison.
  `.venv/bin/python scripts/verify_theory_parity.py <export.json> [--riff data/track_v8.mid] [--tol 1e-9]`
- **corpus_align.py / riff_lift.py / nct_classify.py** — v9 Wave 1: build
  the pinned aligned-record contract (`reports/theory_analysis_design.md`'s
  scale-degree/chord/metrical-position record) from `data/theorytab_raw/`
  (corpus side, `corpus_align.py`) or from a raw MIDI riff (`riff_lift.py`
  lifts pitches → scale degrees via key-finding + chord alignment), then
  classifies every note as a chord tone (with factor) or a named
  non-chord-tone (`nct_classify.py`: passing, neighbor, appoggiatura,
  escape, suspension, anticipation, pedal, or unresolved).
- **norm_model.py / rhythm_analysis.py / schema_mine.py / ppm_surprisal.py**
  — v9 Wave 2/3: the four corpus-conditional analysis layers.
  `norm_model.py` computes `P(scale-degree | chord, metrical position)`
  Dirichlet-smoothed conditionals with hierarchical backoff and reports
  riff-vs-corpus deviation as Haldane-Anscombe-corrected Woolf log-odds
  (`data/norm_model.json`). `rhythm_analysis.py` is the typed rhythm
  battery (16-cell metrical histograms, LHL + Weighted Note-to-Beat-
  Distance syncopation, named grouping templates, swing) — no on-disk
  cache, norms are computed from `data/corpus_aligned.json` at call time.
  `schema_mine.py` mines recurring `(scale-degree sequence, chord context,
  metrical position)` frames from the corpus — Gjerdingen-schema-style —
  and reports which a riff uses, overuses/underuses, or conspicuously
  avoids (`data/schema_frames.json`). `ppm_surprisal.py` trains a
  multiple-viewpoint variable-order PPM model over the corpus and scores
  a riff's per-note information content (bits) against it
  (`data/ppm_model.json`) — the expectancy/IDyOM-style dimension, Python
  CLI only (never injected into the app).
- **reduction.py** — v9 Wave 3: a GTTM/Schenkerian-lite structural-weight
  reduction (metrical weight + chord-tone status + duration) that tags
  each quirk `structural` (the underlying skeleton is unusual) vs
  `surface` (ornamentation over a normal skeleton) vs `unmatched`/`n/a`.
- **quirk_profile.py** — v9 Wave 4, the unified entry point. Runs all five
  layers above and normalizes their very different native statistics
  (log-odds/Woolf-SE, syncopation z-scores, PPM one-sample z) onto ONE
  comparable signed-z `effectSize` scale, so `sorted by |effectSize|`
  is a single honest, evidence-weighted, cross-dimension ranking.
  `python3 scripts/quirk_profile.py <riff>.mid [--top N] [--json out.json]`.
  `schemaVersion` `1.0.0` is the frozen contract the app and generator
  consume — see the module's own extensive docstring for the full schema,
  and `reports/theory_analysis_design.md` for the design rationale.
- **fetch_theorytab.py** — acquisition step 1: pulls Hooktheory Theorytab
  public JSON (melody+chords per song section) for a song list.
- **hookpad_to_midi.py** — acquisition step 2: converts fetched Theorytab
  JSON into MIDI.
- **qc_theorytab.py** — acquisition step 3: validates converted MIDI against
  hard gates (BPM cross-check, section coverage, melody sanity, cross-
  validation vs. the Theorytab page's own displayed stats). Only hard-pass
  songs go into `data/validated_midis/`. Output: `data/qc_report.md`
  (includes a mandatory ear-check checklist per passing song). The melody-
  sanity range check cross-validates against Hooktheory's own published
  `melody_range` per song (see "Known issues" for why — a flat semitone cap
  used to self-censor the corpus).
- **build_chord_prior.py** — builds an empirical chord-transition prior from
  the validated corpus. Output: `data/chord_prior_2020s.json`, usable via
  `hitmetrics.py --prior`.
- **sheetsage_to_midi.py** — companion converter used for the provisional
  era-contrast comparison below (SheetSage-derived MIDI, separate from the
  main Theorytab QC path).
- **targets_v7.py** — CURRENT canonical targets (22-song Hooktheory-Theorytab
  corpus, recomputed under hitmetrics.py's fixed scoring logic + literature/
  csv where the corpus doesn't apply). Use this.
- **targets_v6.py** — previous canonical targets (same 22-song corpus, but
  scored under the old one-chord-per-bar/triad-only/raw-leap-count/3-point-
  arch logic — see `targets_v7.py`'s header for what changed and why those
  numbers aren't comparable across the two files). Kept for the
  `compose_v6.py`/`track_v6.mid` historical scoring record.
- **targets_v5.py** — previous canonical targets (8-song corpus, [min,max]).
  Kept for the `compose_v5.py`/`track_v5.mid` historical scoring record.
- **targets_v3.py** — imported by `compose_v4.py` (a pre-existing quirk —
  `compose_v4.py`'s own docstring/description implies it targets v4, but it
  actually imports v3; left alone so its documented "DONE" v4 behavior
  stays reproducible, see `compose_v5.py`'s header). Still live, not
  archived, despite the version number suggesting otherwise.
- `archive/scripts/` — **targets_v2.py, targets_v4.py, extract_pipeline.py**:
  zero active code path (nothing imports them; `compose_v4.py` imports
  `targets_v3.py`, not `targets_v4.py`, despite older prose implying
  otherwise). Moved out of `scripts/`, not deleted — see
  `archive/README.md` for what each one was and why it's inactive.

### data/
- **track_v7.mid** — **CURRENT canonical composition** (from
  `scripts/compose_v7.py`), scored against `targets_v7.py`'s full 19-metric
  set — 15 corpus-hooktheory melody/chord metrics (under audited/fixed
  scoring logic, see `reports/targets_v7_diff.md`) plus 4 literature/
  convention drum metrics (see "Known issues"). Composite **1.000**, every
  metric passes — see `data/track_v7_score.txt` for the full per-metric
  report.
- **track_v6.mid** — previous canonical composition (from
  `scripts/compose_v6.py`). Composite 1.000 against `targets_v6.py`, but
  0.947 against `targets_v7.py` (2 near-misses caused by the v7 scorer
  fixes, closed in `compose_v7.py` — see `reports/targets_v7_diff.md`).
- **track_v3.mid** — canonical v4 composition, passes all `targets_v4.py`
  literature targets (composite 0.94; see `reports/targets_v5_diff.md` for
  how it scores under v5 instead — 0.914, two new failures).
- **track_v5.mid** — canonical v5 composition (from `scripts/compose_v5.py`),
  scored against `targets_v5.py`'s corpus-calibrated targets. Composite
  0.998 — see `data/track_v5_score.txt` for the full per-metric report, and
  `reports/targets_v6_diff.md` for how it scores under `targets_v6.py`
  instead — 0.956, three near-misses.
- **track_v4.mid** — variant with corpus-tuned syncopation (now out-of-spec
  under purged targets; kept for comparison).
- **test_song.mid** — synthetic validation track for the scorer.
- **full40_clean.json** — output of the rejected `archive/scripts/extract_pipeline.py`
  run. Evidence of the contamination (melody ranges of 19–30 semitones).
  Reference only.
- **validated_midis/** — the 22 QC-hard-passed Theorytab-derived MIDIs
  (with `.chords.json` ground-truth sidecars) that `targets_v7.py` was
  calibrated from. See `data/qc_report.md`.
- **qc_report.md** — full QC pass/fail detail for all 30 candidate songs run
  through the Theorytab pipeline (post-v6 fix), plus the mandatory ear-check
  checklist.
- **theorytab_pagestats.json** / **fetch_manifest.csv** — raw fetch output
  and per-section manifest (bpm, key, note/chord counts) from
  `fetch_theorytab.py`, one row per song section.
- **chord_prior_2020s.json** — empirical chord-transition prior built by
  `build_chord_prior.py` from the validated corpus.
- **corpus_songlist.csv** — the input song list for the fetch pipeline.
  Expanding this and re-running fetch→convert→QC is the highest-value next
  step (see "Where the vision goes next").
- **theorytab_raw/** — the raw, per-section Theorytab JSON (109 section
  files) the v9 theory pipeline reads directly: melody stored as scale
  degrees (incl. chromatic inflections — `b6`, `#7`, `#5`, `b3`...) and
  chords stored structurally (root scale degree, type, inversion, applied
  dominants, borrowed-mode annotations, sus/add tones), rather than
  flattened to MIDI pitches first — see `reports/theory_analysis_design.md`
  section 2 for why this matters.
- **corpus_aligned.json** — output of `corpus_align.py`: every QC-passed
  Theorytab section converted to the pinned aligned-record contract (the
  common representation `nct_classify.py`/`norm_model.py`/
  `rhythm_analysis.py`/`schema_mine.py`/`ppm_surprisal.py` all consume).
- **norm_model.json / schema_frames.json / ppm_model.json** — the v9
  corpus-conditional models built from `corpus_aligned.json` by
  `norm_model.py --build`, `schema_mine.py --build`, and
  `ppm_surprisal.py --build` respectively. `norm_model.json` and
  `schema_frames.json` are injected into the app (the latter trimmed to
  its top 400 frames by salience — see `build_app.py`'s
  `load_schema_frames()`); `ppm_model.json` is Python-CLI-only.
- **seed_corpus_metadata.csv** — factual tempo/duration/mode for ~24 hits from
  public databases. This data is CLEAN (it's metadata, not transcription) and
  fed the "solid" tempo/duration targets. Now also backfilled (blank cells
  only, never overwriting existing values) with tempo/mode for songs that
  have Theorytab section data — duration is deliberately NOT backfilled from
  Theorytab since those MIDIs are excerpts, not full-song length. Extend it
  freely.

### app/
- **hit-lab.template.html** — SOURCE of the interactive app. Plain HTML +
  vanilla JS: no React, no Babel, no CDN, no `fetch()`, no build toolchain
  and no Node. Contains a JS port of `hitmetrics.py`'s scorer (all 19 v7
  metrics including drums), the generator, piano roll, Web Audio playback,
  MIDI export, and the customisation UI. The `/*__PROJECT_DATA__*/` marker
  is where the build injects the project's real values.
- **hit-lab.html** — GENERATED, do not hand-edit. Produced by
  `scripts/build_app.py`; regenerate after changing any target file,
  `hitmetrics.py`'s weights, or the chord prior.

### Music Generation Lab.app (repo root)
Double-clickable macOS app — no Terminal, no Node/npm, no server, no
background process. It opens the self-contained page installed at
`~/Library/Application Support/Music Generation Lab/hit-lab.html`.

**Why it installs a copy instead of reading the repo:** macOS TCC blocks a
Finder-launched unsigned app from reading anything under `~/Desktop` —
verified directly, `ls` and `head` both return "Operation not permitted"
and no permission prompt is ever shown. That is why the earlier
server-based version silently failed to open. `~/Library/Application
Support` is not TCC-protected, so the app reads from there reliably.
`scripts/build_app.py` runs from a normal shell (which *does* have Desktop
access) and installs the copy.

Setup / update:
```
python3 scripts/build_app.py     # system python3 is fine — no venv needed
```
Then double-click `Music Generation Lab.app`, or drag it to `/Applications` or the Dock.
First launch may need right-click → Open once (unsigned app, Gatekeeper).
If the app was never built, it shows an alert telling you to run the build.

---

## Known issues (fixed)
- **Chord-template supersets made triads tie with the 7th chords containing
  them.** Found immediately by the new `scripts/verify_app_parity.py`. The
  v7 fix that added `maj7`/`min7`/`dom7` templates had a defect: a D-minor
  triad `{2,5,9}` is a subset of B♭maj7 `{10,2,5,9}`, and an *absent*
  template tone cost nothing, so both scored identically — the tie broke on
  floating-point summation order, labelling plain triads as 7th chords at
  random (a D minor came out `A#maj7`, shifting its numeral `vi`→`IV`).
  **Fixed** with `CHORD_TEMPLATE_MISSING_PENALTY` (a template must account
  for its own tones) and `CHORD_TONE_PRESENCE_FRACTION` (a pitch class must
  carry a non-negligible share of the window to count as sounding — MIDI
  tick quantisation leaks a neighbour's tone in for microseconds, which was
  letting incomplete 7ths look complete). `targets_v7.py`'s three harmony
  targets were re-derived from the same 22 songs under the corrected
  matcher; the app and `hitmetrics.py` now agree on 76/76 chord labels
  across a full song. See `reports/targets_v7_diff.md`.
- **The app could not be launched as a Mac app at all, and had drifted.**
  macOS TCC blocks a Finder-launched unsigned app from reading `~/Desktop`
  (verified: `ls`/`head` return EPERM, no prompt), so the old server-based
  launcher could never read its own `hit-lab.jsx`. Separately, the app's
  targets were hand-copied constants pinned to `targets_v6` while the
  project had moved to v7. **Fixed** by generating a self-contained page
  from the project (`scripts/build_app.py`) and installing it outside the
  TCC-protected tree. Two real bugs in the app surfaced while proving
  parity: chords were voiced at a fixed `48+semitone` so they played in C
  regardless of the melody's key, and the chord-tone table was rendered
  literally (`vi = [9,0,4]` → C-E-A) putting the wrong note in the bass.
- **Eagle-eye scoring audit (targets_v7): 5 shortcuts in `hitmetrics.py`
  found and fixed, all harmony-related except two melody-metric
  definitions.** Full detail and before/after numbers:
  `reports/targets_v7_diff.md`. Summary:
  1. `chord_metrics()` ignored the exact chord ground truth
     `hookpad_to_midi.py` already writes to `<midi>.chords.json` and
     re-detected one chord per BAR from the rendered MIDI instead (real
     corpus songs have ~4 chord changes per bar). Fixed: real per-chord-
     event timing is now used when a ground-truth sidecar exists.
  2. Chord detection only knew plain major/minor triads — ~32% of the
     corpus's real chords are 7th-or-richer, collapsed to their nearest
     triad and their extension tone penalized as "chromatic leakage."
     Fixed: `maj7`/`min7`/`dom7` templates added.
  3. (Surfaced while fixing 1+2) Melody notes were blended into chord
     pitch-class detection, letting them vote on chord identity. Fixed:
     `chord_metrics()` now prefers tracks named `"chords"`/`"bass"`.
  4. `leap_anomaly_count` counted every leap, not "the one anomaly" its
     own docstring and this project's founding thesis describe — and had
     drifted from `compose_v4/5/6.py`'s own distinct-count definition.
     Fixed: reunified on distinct leap sizes.
  5. `arch_score` judged each phrase from exactly 3 notes (first/middle/
     last). Fixed: least-squares slope over every note in each half.
  Recalibrating the same 22-song corpus under this fixed logic produced
  `targets_v7.py` (current canonical); `compose_v7.py` retunes the
  composition to hit it, composite 1.000.
- **Drums were generated but not scored against anything — now literature-
  validated.** `compose_v5.py`/`v6.py`/`v7.py` (and `v4` before them) wrote
  a `drums` MIDI track, but there was zero drum scoring in `hitmetrics.py`,
  and there structurally can't be anything *corpus*-derived for it:
  Hooktheory Theorytab — the entire corpus source — only transcribes
  melody and chords, never drums. **Resolved via the literature/convention
  option** (of the three laid out previously — a second drum-bearing
  corpus, or leaving drums unscored by design, were the others):
  `hitmetrics.py`'s `drum_metrics()` adds 4 metrics grounded in general
  pop/EDM production convention (backbeat snare placement,
  four-on-floor-or-similar kick density, straight hi-hat subdivision,
  low rhythm-section syncopation relative to melody) — `kicks_per_bar`,
  `snare_backbeat_score`, `hihat_regularity`, `drum_syncopation_index` —
  tagged `literature/convention` provenance, explicitly NOT
  `corpus-hooktheory`, and weighted lower (.03 each vs. up to .1232 for the
  corpus-backed metrics) to reflect that lower confidence. The interactive
  app (`app/hit-lab.jsx`) does not implement drum generation/scoring — it
  remains melody+chords only.
- **`hitmetrics.py`'s `pick_melody_track()` used to mis-pick the wrong track**
  for at least 2 of the old 8-song corpus (Paint the Town Red, A Bar Song
  (Tipsy)): its "highest mean pitch among tracks with ≥8 notes" heuristic
  picked the `chords` track instead of the explicitly-named `melody` track
  for these two, because their chords happen to sit higher on average than
  their melody. **Fixed**: it now checks for a track literally named
  `"melody"` first (which `hookpad_to_midi.py` always sets) before falling
  back to the mean-pitch heuristic, which remains correct for untagged MIDI
  (e.g. `archive/scripts/extract_pipeline.py` output). No corpus rebuild was needed for this
  one — QC already looked up the named track directly — but any ad-hoc
  `hitmetrics.py` run on a Theorytab-derived MIDI is now correct without
  needing to know about the old bug.
- **`qc_theorytab.py`'s melody-sanity gate used to hard-reject any song with
  `pitch_range > 19 semitones`**, a pre-corpus literature guess. Checked
  against Hooktheory's own published `melody_range` per song, every
  rejection matched Hooktheory's numbers exactly — these were genuinely
  wide vocal lines (Vampire A2-E5, Flowers G2-A4, Dance the Night B2-B5,
  etc.), not transcription artifacts. Worse, 3 of the old 8 corpus songs sat
  exactly at the 19st ceiling, so the resulting `targets_v5.py` range was
  self-censored by construction — it could never show a value the gate
  itself had pre-excluded. **Fixed**: the gate now cross-checks computed
  range against Hooktheory's published range (agreement = genuine
  regardless of width; disagreement = real artifact), falling back to a
  generous 36-semitone gross-artifact cap only when Hooktheory has no
  published range. Corpus grew 8 -> 22 songs on the same 30-song candidate
  list, no new fetches, zero songs admitted on loosened evidence — every
  newly-passing song's width was independently confirmed. See
  `reports/targets_v6_diff.md` for full detail and the resulting target
  deltas.

---

## How to pick up the work

### If continuing composition / analysis:

IMPORTANT: `hitmetrics.py`'s bare CLI (no `--targets`) scores against its own
old built-in preset dict, NOT any `targets_vN.py` file -- `compose_vN.py`'s
own `full_score()` swaps the right targets in automatically, but a direct
`python scripts/hitmetrics.py some.mid` call needs `--targets targets_vN`
passed explicitly or the composite/pass-fail numbers won't match what that
version's own docs claim (this is exactly the footgun that made
`data/track_v7.mid` look like it had regressed to 0.88 when it hadn't).

```
python scripts/hitmetrics.py data/track_v8.mid --targets targets_v8  # v8 composition (CURRENT canonical: voiced chords + melody dynamics, composite 1.000, 27 metrics)
python scripts/compose_v8.py data/track_v8.mid            # regenerate the v8 composition
python scripts/hitmetrics.py data/track_v7.mid --targets targets_v7  # v7 composition (v8's predecessor: root-position chords, flat velocity, composite 1.000, 19 metrics)
python scripts/compose_v7.py data/track_v7.mid            # regenerate the v7 composition
python scripts/hitmetrics.py data/track_v3.mid          # v4 canonical score
python scripts/hitmetrics.py data/track_v6.mid            # v6 composition, superseded (see reports/targets_v7_diff.md for why its score changed under v7)
python scripts/compose_v6.py data/track_v6.mid            # regenerate the v6 composition
python scripts/hitmetrics.py data/track_v5.mid           # v5 composition (raw v4-target score; see track_v5_score.txt for the v5-target score, reports/targets_v6_diff.md for its v6 score)
python scripts/compose_v4.py                             # generate a new v4-targeted one
python scripts/compose_v5.py data/track_v5.mid            # regenerate the v5 composition
```
Dependencies: `pip install pretty_midi mido numpy --break-system-packages`
(or, in this workspace, use the `.venv` already set up).

### The transcription problem: RESOLVED (see below for the real, current blocker)
The prior blocker — clean vocal-topline MIDI transcription of current hits,
all-digital, no manual work — is **resolved**, not by improving audio
transcription but by sidestepping it: Hooktheory's **Theorytab** product
already publishes crowd-authored melody+chord transcriptions (as a
searchable web tool) for thousands of songs, with a scrapeable public JSON
endpoint per song section. `scripts/fetch_theorytab.py` pulls it,
`scripts/hookpad_to_midi.py` converts it to MIDI, `scripts/qc_theorytab.py`
validates it against hard gates (the same spirit of gates
`archive/scripts/extract_pipeline.py` used, now applied to human-authored
transcriptions instead of algorithmically-extracted ones). Of 30 candidate
songs, **22 passed all hard gates** (v6 fix, up from 8 — see
`reports/targets_v6_diff.md`) — see `data/qc_report.md`, including the
mandatory ear-check that both prior audio-transcription attempts skipped
and died from skipping.

`archive/scripts/extract_pipeline.py` (Demucs+pYIN) is kept for reference
only — deprecated/historical, do not build on it further.

### The real current blocker: corpus size (n=22)
n=22 is a real improvement over v5's n=8 — enough that `targets_v7.py` uses
real [p20, p80] percentiles instead of raw [min, max] — but still small
relative to the true population of 2020s pop hits. `chromatic_chord_share`
in particular is still flagged low-confidence (its p20/p80 span is nearly
the full observable range; see the confidence read in
`reports/targets_v7_diff.md`). The fetch→convert→QC pipeline itself is
proven, repeatable, and — as of the v6 gate fix and v7 scorer-shortcut
audit — no longer silently self-censoring its own gate results or scoring
harmony through a lossy re-detection that ignored ground truth. The
highest-value next step is now genuinely **expanding
`data/corpus_songlist.csv` with more songs and re-running
fetch→convert→QC**, since both the gates and the scorer running through it
are trustworthy. See "Where the vision goes next" below.

## Guardrails / lessons learned
1. **Validate transcriptions before trusting them.** Every metric a corpus
   changed, verify it changed for a real reason, not a transcription/QC
   artifact — and verify by ear, not just gate metrics (see `qc_report.md`).
2. **Never widen a target to make a composition pass** — fix the composition.
   (Also true in the opposite direction: don't narrow a target just because
   a small sample makes it look tighter than it is — see `targets_v5.py`'s
   [min,max]-not-[p20,p80] header for why this project chose the wider,
   more honest statistic at n=8. And watch for gates that *quietly* narrow a
   target by pre-filtering the sample that feeds it — the v5→v6 fix was
   exactly this: a QC gate's own threshold had truncated the very
   distribution it was supposed to be measuring. See "Known issues".)
3. **Every number carries provenance:** corpus / literature / metadata /
   assumption. Label it.
4. **A small validated corpus beats a large contaminated one.** 22 QC-passing
   songs > 30 that don't — but a small corpus still means provisional targets;
   say so explicitly rather than presenting n=22 ranges as settled.
5. Melody-shape is the scientifically central layer. It's now corpus-grounded
   for the first time, on a growing sample — the critical path shifted from
   "get clean data" to "get *enough* clean data," and separately, "make sure
   the gates measuring that data aren't quietly biasing it."

## Where the vision goes next

**Decided: drums use literature/convention metrics, not a corpus.** Of the
three options previously laid out (literature-only; a second drum-bearing
corpus; unscored by design), literature/convention was chosen — see "Known
issues" for the 4 metrics added and their reasoning. `compose_v7.py` now
generates and scores melody + chords + drums together, composite 1.000.
**Still open, if a real drum corpus is ever wanted instead:** swap in
Magenta's Groove MIDI Dataset or percussion-onset-only audio analysis (NOT
pitch transcription — wouldn't reopen the two failed melody-transcription
attempts) to make `kicks_per_bar`/etc. corpus-derived like the melody/chord
metrics already are, rather than literature/convention.

**Also open:** `app/hit-lab.jsx`'s `TARGETS`/`CHORD_PRIOR` still mirror
`targets_v6.py`, not `targets_v7.py` — the app's JS scorer is a
from-scratch approximation, not a wrapper around `hitmetrics.py`, and
wasn't in scope for the v7 audit (which was Python-scorer-focused).
Syncing it, or auditing the JS scorer for its own version of these
shortcuts, is unclaimed follow-up work.

**Also highest-value:** expand `data/corpus_songlist.csv` with
more 2023–2025 hits and re-run `fetch_theorytab.py` → `hookpad_to_midi.py` →
`qc_theorytab.py`. The pipeline now has a de-biased ~73% hard-pass rate
(22/30, up from 27% pre-v6-fix); getting to a few dozen+ validated songs
would tighten `targets_v7.py`'s [p20,p80] bands further and settle whether
`chromatic_chord_share` is a real finding or a small-sample artifact.

Once the corpus is bigger and targets are re-calibrated: generate a 12–18
member candidate family across tempo/hook/harmony space, produce the top 3–4
into rough demos, then validate against **real attention data** — 15-second
hook-clip retention / skip rates as paid social or organic posts. That
replaces chart-proxy calibration with the actual dependent variable
(attention), which is the strongest data the project could possibly use.
