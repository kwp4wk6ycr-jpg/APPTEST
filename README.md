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
  `compose_v6.py` generates melody, chords, and drums together and scores
  all three against `targets_v6.py` via `hitmetrics.py`'s own weighted
  composite (19 metrics total). Canonical output = `data/track_v6.mid`,
  composite 1.000, every metric in-range (`compose_v4.py`/`track_v3.mid`
  remain as the literature-only predecessor). **Melody/chord metrics (15)
  are corpus-hooktheory-derived; the 4 drum metrics are literature/
  convention** — Hooktheory Theorytab (the entire corpus source) has no
  drum data, so there's no way for drum targets to be corpus-derived from
  this pipeline; see `hitmetrics.py`'s `drum_metrics()` docstring and
  "Known issues" for the full reasoning and lower-confidence caveat.
- **Interactive app: runnable, melody+chords only.** `app/hit-lab.jsx` — a
  React component that ports the melody+chord scoring + generation loop to
  client-side JS, with piano roll, live scorecard, Web Audio playback, and
  candidate families. It does not generate or score drums (out of scope for
  this pass — see "Known issues"). `app/index.html` is a zero-build dev
  harness (React + Babel Standalone from CDN, no npm install needed) that
  loads and runs it directly. To use it:
  ```
  cd app && python3 -m http.server 8000
  ```
  then open `http://localhost:8000` — click "generate + refine". (Must be
  served over http, not opened as a bare `file://` URL, since it fetches
  `hit-lab.jsx` at runtime.) If Node/npm are available later, `hit-lab.jsx`
  drops into any real Vite/CRA app unchanged — `index.html` is a loader, not
  a build step.
- **Corpus calibration: DONE (small-sample), current targets in `targets_v6.py`.**
  The two auto-transcription attempts (full-mix; then Demucs+pYIN) both
  produced contaminated melody data and were abandoned. The replacement
  pipeline uses **Hooktheory Theorytab** public JSON (fetch → convert →
  QC-validate), which sidesteps audio transcription entirely — see
  "Corpus acquisition pipeline" below. Of 30 candidate 2023–2025 hits run
  through QC, **22 passed all hard gates** (up from 8 in v5 — same 30-song
  list, no new fetches; a self-censoring QC bug was fixed, see "Known
  issues") and form the validated corpus in `data/validated_midis/` (full
  detail: `data/qc_report.md`). `targets_v6.py` derives the six
  melody-shape metrics + syncopation + three chord metrics from those 22
  songs as **[p20, p80]** (v5 used [min, max] at n=8; n=22 supports real
  percentiles — see that file's header). Full per-metric confidence read
  and the v5→v6 diff: `reports/targets_v6_diff.md`.

## The one open problem
~~Getting clean vocal-topline MIDI transcriptions~~ — **solved** (see above).
The real open problem now is **corpus size**: n=22 validated songs is enough
to replace literature guesses with real observations and use real
percentiles, but still not enough to trust exact range edges (see
`reports/targets_v6_diff.md`'s per-metric confidence table —
`chromatic_chord_share` still looks like it may be a small-sample artifact
rather than a settled finding). The fetch→convert→QC pipeline is proven,
repeatable, and — as of the v6 QC-gate fix — no longer self-censoring its
own results; the highest-value next step is running more songs through it,
not changing how it works. See "Where the vision goes next" below.

## Trust tiers for the current targets (targets_v6.py)
- **Solid:** tempo (99–122), duration (150–220) — confirmed by 3 independent
  public-metadata sources (unchanged from v4/v5; Theorytab excerpts can't
  ground full-song tempo/duration, see `targets_v6.py` header).
- **corpus-hooktheory (n=22, [p20,p80] range, moderate confidence — see
  `reports/targets_v6_diff.md`):** all six melody-shape metrics
  (`pct_stepwise_or_repeat`, `pct_repeated_notes`, `pitch_range_semitones`,
  `mean_abs_interval`, `leap_anomaly_count`, `arch_score`), plus
  `syncopation_index`, `mean_chord_surprise`, `n_unique_chords`,
  `chromatic_chord_share`. Real observed data, not literature guesses — n=22
  supports real percentiles, but treat exact edges as a working
  calibration, not a finished one (`chromatic_chord_share` especially).
- **Never trust the old purged corpus.** If you find pre-2026 corpus-derived
  values (the 40-song auto-transcription run), they are stale and
  contaminated — `targets_v6.py` is the current source of truth.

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
  [p20,p80] — this is what `targets_v6.py` used directly (n=22 is large
  enough for the default statistic; `targets_v5.py` at n=8 used [min,max]
  instead, see that file's header).
- **compose_v4.py** — parametric composer, scored against the superseded
  `targets_v3.py`/`targets_v4.py`. Builds an arrangement to spec (cold-open
  hook, verse/pre/chorus/bridge, I–V–vi–IV chorus, surprise verse chord,
  medium syncopation), scores it, prints per-metric pass/fail. Canonical
  v4 output is `data/track_v3.mid`. Left as-is (not repointed at v5/v6) so
  its documented v4 behavior stays reproducible — see `compose_v5.py`.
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
  exactly what changed and why. **CURRENT canonical composition:**
  `data/track_v6.mid`, composite **1.000**, all 19 metrics pass — 15
  corpus-hooktheory melody/chord metrics plus 4 literature/convention drum
  metrics (score report: `data/track_v6_score.txt`; see "Known issues" for
  the drum-metric addition).
- **extract_pipeline.py** — **deprecated/historical.** The original
  all-digital extraction attempt (Demucs + librosa pYIN + QC gates) that
  this project's corpus calibration used to depend on. It technically works
  but was too slow / too low-yield on real songs (3/40 passed QC) and has
  been superseded by the Theorytab acquisition pipeline below, which
  sidesteps audio transcription (and its inherent instrument-bleed/pitch-
  tracking failure modes) entirely. Kept for reference only; do not build
  on this path.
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
- **targets_v6.py** — CURRENT canonical targets (22-song Hooktheory-Theorytab
  corpus + literature/csv where the corpus doesn't apply). Use this.
- **targets_v5.py** — previous canonical targets (8-song corpus, [min,max]).
  Superseded by targets_v6.py after two QC-pipeline bugs were fixed (see
  "Known issues" and `reports/targets_v6_diff.md`); kept for the
  `compose_v5.py`/`track_v5.mid` historical scoring record.
- **targets_v4.py** — previous canonical targets (corpus purged, literature/
  metadata-only). Superseded by targets_v5.py/v6.py but not corpus-
  contaminated; kept as the historical "we didn't have a corpus yet"
  baseline and because `compose_v4.py`/`track_v3.mid` are still scored
  against it.
- **targets_v2.py / targets_v3.py** — historical, corpus-contaminated. Kept only
  to show what was rejected and why (provenance comments inside). DO NOT load.

### data/
- **track_v6.mid** — **CURRENT canonical composition** (from
  `scripts/compose_v6.py`), scored against `targets_v6.py`'s full 19-metric
  set — 15 corpus-hooktheory melody/chord metrics plus 4 literature/
  convention drum metrics (see "Known issues"). Composite **1.000**, every
  metric passes — see `data/track_v6_score.txt` for the full per-metric
  report.
- **track_v3.mid** — canonical v4 composition, passes all `targets_v4.py`
  literature targets (composite 0.94; see `reports/targets_v5_diff.md` for
  how it scores under v5 instead — 0.914, two new failures).
- **track_v5.mid** — canonical v5 composition (from `scripts/compose_v5.py`),
  scored against `targets_v5.py`'s corpus-calibrated targets. Composite
  0.998 — see `data/track_v5_score.txt` for the full per-metric report, and
  `reports/targets_v6_diff.md` for how it scores under `targets_v6.py`
  instead — 0.956, three near-misses, closed by `compose_v6.py`.
- **track_v4.mid** — variant with corpus-tuned syncopation (now out-of-spec
  under purged targets; kept for comparison).
- **test_song.mid** — synthetic validation track for the scorer.
- **full40_clean.json** — output of the rejected corpus run. Evidence of the
  contamination (melody ranges of 19–30 semitones). Reference only.
- **validated_midis/** — the 22 QC-hard-passed Theorytab-derived MIDIs that
  `targets_v6.py` was calibrated from. See `data/qc_report.md`.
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
- **seed_corpus_metadata.csv** — factual tempo/duration/mode for ~24 hits from
  public databases. This data is CLEAN (it's metadata, not transcription) and
  fed the "solid" tempo/duration targets. Now also backfilled (blank cells
  only, never overwriting existing values) with tempo/mode for songs that
  have Theorytab section data — duration is deliberately NOT backfilled from
  Theorytab since those MIDIs are excerpts, not full-song length. Extend it
  freely.

### app/
- **hit-lab.jsx** — React artifact. Self-contained; paste into a Claude artifact
  or any React environment. `TARGETS` object at top mirrors `targets_v6.py`'s
  15 melody/chord metrics — edit there to recalibrate the tool. Does NOT
  generate or score drums (`hitmetrics.py`/`targets_v6.py`'s 4 drum metrics
  have no JS-side equivalent — out of scope for this pass). Only one song
  plays at a time.

---

## Known issues (fixed)
- **Drums were generated but not scored against anything — now literature-
  validated.** `compose_v5.py`/`v6.py` (and `v4` before them) wrote a
  `drums` MIDI track, but there was zero drum scoring in `hitmetrics.py`/
  `targets_v6.py`, and there structurally can't be anything *corpus*-derived
  for it: Hooktheory Theorytab — the entire corpus source — only
  transcribes melody and chords, never drums. **Resolved via the
  literature/convention option** (of the three laid out previously — a
  second drum-bearing corpus, or leaving drums unscored by design, were the
  others): `hitmetrics.py`'s `drum_metrics()` adds 4 metrics grounded in
  general pop/EDM production convention (backbeat snare placement,
  four-on-floor-or-similar kick density, straight hi-hat subdivision,
  low rhythm-section syncopation relative to melody) — `kicks_per_bar`,
  `snare_backbeat_score`, `hihat_regularity`, `drum_syncopation_index` —
  tagged `literature/convention` provenance, explicitly NOT
  `corpus-hooktheory`, and weighted lower (.03 each vs. up to .1232 for the
  corpus-backed metrics) to reflect that lower confidence.
  `data/track_v6.mid`'s existing hand-authored drum pattern already passes
  all 4 with no composition change needed — composite is now **1.000**
  across all 19 metrics (was 0.999 across 15). The interactive app
  (`app/hit-lab.jsx`) does not implement drum generation/scoring — it
  remains melody+chords only.
- **`hitmetrics.py`'s `pick_melody_track()` used to mis-pick the wrong track**
  for at least 2 of the old 8-song corpus (Paint the Town Red, A Bar Song
  (Tipsy)): its "highest mean pitch among tracks with ≥8 notes" heuristic
  picked the `chords` track instead of the explicitly-named `melody` track
  for these two, because their chords happen to sit higher on average than
  their melody. **Fixed**: it now checks for a track literally named
  `"melody"` first (which `hookpad_to_midi.py` always sets) before falling
  back to the mean-pitch heuristic, which remains correct for untagged MIDI
  (e.g. `extract_pipeline.py` output). No corpus rebuild was needed for this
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
```
python scripts/hitmetrics.py data/track_v3.mid          # v4 canonical score
python scripts/hitmetrics.py data/track_v6.mid            # v6 composition (current canonical, composite 1.000, 19 metrics incl. drums)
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
`extract_pipeline.py` used, now applied to human-authored transcriptions
instead of algorithmically-extracted ones). Of 30 candidate songs, **22
passed all hard gates** (v6 fix, up from 8 — see `reports/targets_v6_diff.md`)
— see `data/qc_report.md`, including the mandatory ear-check that both
prior audio-transcription attempts skipped and died from skipping.

`extract_pipeline.py` (Demucs+pYIN) is kept for reference only —
deprecated/historical, do not build on it further.

### The real current blocker: corpus size (n=22)
n=22 is a real improvement over v5's n=8 — enough that `targets_v6.py` uses
real [p20, p80] percentiles instead of raw [min, max] — but still small
relative to the true population of 2020s pop hits. `chromatic_chord_share`
in particular is still flagged low-confidence (its p20/p80 span is nearly
the full observable range; see the confidence read in
`reports/targets_v6_diff.md`). The fetch→convert→QC pipeline itself is
proven, repeatable, and — as of the v6 fixes — no longer silently
self-censoring its own gate results. The highest-value next step is now
genuinely **expanding `data/corpus_songlist.csv` with more songs and
re-running fetch→convert→QC**, since the gates it will run through are
trustworthy. A `compose_v6.py` retune (see `reports/targets_v6_diff.md`'s
"Effect on the current composition") is a smaller, optional follow-up.
See "Where the vision goes next" below.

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
issues" for the 4 metrics added and their reasoning. `compose_v6.py` now
generates and scores melody + chords + drums together, composite 1.000.
**Still open, if a real drum corpus is ever wanted instead:** swap in
Magenta's Groove MIDI Dataset or percussion-onset-only audio analysis (NOT
pitch transcription — wouldn't reopen the two failed melody-transcription
attempts) to make `kicks_per_bar`/etc. corpus-derived like the melody/chord
metrics already are, rather than literature/convention.

**Also highest-value:** expand `data/corpus_songlist.csv` with
more 2023–2025 hits and re-run `fetch_theorytab.py` → `hookpad_to_midi.py` →
`qc_theorytab.py`. The pipeline now has a de-biased ~73% hard-pass rate
(22/30, up from 27% pre-v6-fix); getting to a few dozen+ validated songs
would tighten `targets_v6.py`'s [p20,p80] bands further and settle whether
`chromatic_chord_share` is a real finding or a small-sample artifact.

Once the corpus is bigger and targets are re-calibrated: generate a 12–18
member candidate family across tempo/hook/harmony space, produce the top 3–4
into rough demos, then validate against **real attention data** — 15-second
hook-clip retention / skip rates as paid social or organic posts. That
replaces chart-proxy calibration with the actual dependent variable
(attention), which is the strongest data the project could possibly use.
