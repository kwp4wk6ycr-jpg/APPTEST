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
  on 15–18 metrics across melody/rhythm/harmony/structure.
- **Composition: DONE.** `compose_v4.py` generates originals and iterates to
  composite >= 0.95. Canonical output = `track_v3.mid` (scores in-range on all
  literature targets).
- **Interactive app: DONE.** `app/hit-lab.jsx` — a React artifact that ports the
  full scoring + generation loop to client-side JS, with piano roll, live
  scorecard, Web Audio playback, and candidate families.
- **Corpus calibration: DONE (small-sample), current targets in `targets_v5.py`.**
  The two auto-transcription attempts (full-mix; then Demucs+pYIN) both
  produced contaminated melody data and were abandoned. The replacement
  pipeline uses **Hooktheory Theorytab** public JSON (fetch → convert →
  QC-validate), which sidesteps audio transcription entirely — see
  "Corpus acquisition pipeline" below. Of 30 candidate 2023–2025 hits run
  through QC, **8 passed all hard gates** and form the validated corpus in
  `data/validated_midis/` (full detail: `data/qc_report.md`). `targets_v5.py`
  derives the six melody-shape metrics + syncopation + three chord metrics
  from those 8 songs as **[min, max]** (not [p20, p80] — deliberately, see
  that file's header) precisely because n=8 is small; every corpus-derived
  range there is documented as provisional. Full per-metric confidence read
  and the v4→v5 diff: `reports/targets_v5_diff.md`.

## The one open problem
~~Getting clean vocal-topline MIDI transcriptions~~ — **solved** (see above).
The real open problem now is **corpus size**: n=8 validated songs is enough
to replace literature guesses with real observations, but not enough to
trust exact range edges (see `reports/targets_v5_diff.md`'s per-metric
confidence table — a few metrics, notably `arch_score` and
`chromatic_chord_share`, look like they may be small-sample artifacts
rather than settled findings). The fetch→convert→QC pipeline is proven and
repeatable; the highest-value next step is running more songs through it,
not changing how it works. See "Where the vision goes next" below.

## Trust tiers for the current targets (targets_v5.py)
- **Solid:** tempo (99–122), duration (150–220) — confirmed by 3 independent
  public-metadata sources (unchanged from v4; Theorytab excerpts can't
  ground full-song tempo/duration, see `targets_v5.py` header).
- **corpus-hooktheory (n=8, [min,max] range, low-confidence — see
  `reports/targets_v5_diff.md`):** all six melody-shape metrics
  (`pct_stepwise_or_repeat`, `pct_repeated_notes`, `pitch_range_semitones`,
  `mean_abs_interval`, `leap_anomaly_count`, `arch_score`), plus
  `syncopation_index`, `mean_chord_surprise`, `n_unique_chords`,
  `chromatic_chord_share`. Real observed data, not literature guesses — but
  n=8 means treat exact edges as provisional, not settled calibration.
- **Never trust the old purged corpus.** If you find pre-2026 corpus-derived
  values (the 40-song auto-transcription run), they are stale and
  contaminated — `targets_v5.py` is the current source of truth.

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
  [p20,p80] — `targets_v5.py` was NOT generated with the default statistic;
  see its header for why [min,max] was used instead at n=8.
- **compose_v4.py** — parametric composer, scored against the superseded
  `targets_v3.py`/`targets_v4.py`. Builds an arrangement to spec (cold-open
  hook, verse/pre/chorus/bridge, I–V–vi–IV chorus, surprise verse chord,
  medium syncopation), scores it, prints per-metric pass/fail. Canonical
  v4 output is `data/track_v3.mid`. Left as-is (not repointed at v5) so its
  documented v4 behavior stays reproducible — see `compose_v5.py`.
- **compose_v5.py** — melody-retuned fork of `compose_v4.py`, scored against
  `targets_v5.py`'s corpus-calibrated ranges instead. Same section/chord
  structure; the melody phrases (pitch range, contour shape) were adjusted
  to fit v5's narrower/shifted corpus bands — see the file's header comment
  for exactly what changed and why. Canonical v5 output:
  `data/track_v5.mid` (score report: `data/track_v5_score.txt`).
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
  (includes a mandatory ear-check checklist per passing song).
- **build_chord_prior.py** — builds an empirical chord-transition prior from
  the validated corpus. Output: `data/chord_prior_2020s.json`, usable via
  `hitmetrics.py --prior`.
- **sheetsage_to_midi.py** — companion converter used for the provisional
  era-contrast comparison below (SheetSage-derived MIDI, separate from the
  main Theorytab QC path).
- **targets_v5.py** — CURRENT canonical targets (8-song Hooktheory-Theorytab
  corpus + literature/csv where the corpus doesn't apply). Use this.
- **targets_v4.py** — previous canonical targets (corpus purged, literature/
  metadata-only). Superseded by targets_v5.py but not corpus-contaminated;
  kept as the historical "we didn't have a corpus yet" baseline and because
  `compose_v4.py`/`track_v3.mid` are still scored against it.
- **targets_v2.py / targets_v3.py** — historical, corpus-contaminated. Kept only
  to show what was rejected and why (provenance comments inside). DO NOT load.

### data/
- **track_v3.mid** — canonical v4 composition, passes all `targets_v4.py`
  literature targets (composite 0.94; see `reports/targets_v5_diff.md` for
  how it scores under v5 instead — 0.914, two new failures).
- **track_v5.mid** — canonical v5 composition (from `scripts/compose_v5.py`),
  scored against `targets_v5.py`'s corpus-calibrated targets. Composite
  0.998 — see `data/track_v5_score.txt` for the full per-metric report.
- **track_v4.mid** — variant with corpus-tuned syncopation (now out-of-spec
  under purged targets; kept for comparison).
- **test_song.mid** — synthetic validation track for the scorer.
- **full40_clean.json** — output of the rejected corpus run. Evidence of the
  contamination (melody ranges of 19–30 semitones). Reference only.
- **validated_midis/** — the 8 QC-hard-passed Theorytab-derived MIDIs that
  `targets_v5.py` was calibrated from. See `data/qc_report.md`.
- **qc_report.md** — full QC pass/fail detail for all 30 candidate songs run
  through the Theorytab pipeline, plus the mandatory ear-check checklist.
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
  or any React environment. `TARGETS` object at top mirrors `targets_v5.py` —
  edit there to recalibrate the whole tool. Only one song plays at a time.

---

## Known issues
- **`hitmetrics.py`'s `pick_melody_track()` mis-picks the wrong track for at
  least 2 of the 8 validated corpus songs** (Paint the Town Red, A Bar Song
  (Tipsy)): its "highest mean pitch among tracks with ≥8 notes" heuristic
  picks the `chords` track instead of the explicitly-named `melody` track
  for these two, because their chords happen to sit higher on average than
  their melody. Not fixed (out of scope for the v5 integration pass) —
  worked around by calling `analyze(path, melody_track=<index>)` with an
  explicit track index for affected songs when building `targets_v5.py`.
  A real fix should prefer a track literally named "melody" when one
  exists, before falling back to the mean-pitch heuristic. See
  `reports/targets_v5_diff.md` for full detail.

---

## How to pick up the work

### If continuing composition / analysis:
```
python scripts/hitmetrics.py data/track_v3.mid          # v4 canonical score
python scripts/hitmetrics.py data/track_v5.mid           # v5 composition (raw v4-target score; see track_v5_score.txt for the v5-target score)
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
instead of algorithmically-extracted ones). Of 30 candidate songs, **8
passed all hard gates** — see `data/qc_report.md`, including the mandatory
ear-check that both prior audio-transcription attempts skipped and died
from skipping.

`extract_pipeline.py` (Demucs+pYIN) is kept for reference only —
deprecated/historical, do not build on it further.

### The real current blocker: corpus size (n=8)
n=8 is enough to replace literature guesses with real, QC-validated
observations (see `targets_v5.py`), but not enough to trust exact range
edges — a few metrics (`arch_score`, `chromatic_chord_share`) may be
small-sample artifacts rather than settled findings (see the confidence
table in `reports/targets_v5_diff.md`). The fetch→convert→QC pipeline
itself is proven and repeatable at this point; the highest-value next step
is **expanding `data/corpus_songlist.csv` with more songs and re-running
fetch→convert→QC**, not changing how the pipeline works. See "Where the
vision goes next" below.

## Guardrails / lessons learned
1. **Validate transcriptions before trusting them.** Every metric a corpus
   changed, verify it changed for a real reason, not a transcription/QC
   artifact — and verify by ear, not just gate metrics (see `qc_report.md`).
2. **Never widen a target to make a composition pass** — fix the composition.
   (Also true in the opposite direction: don't narrow a target just because
   a small sample makes it look tighter than it is — see `targets_v5.py`'s
   [min,max]-not-[p20,p80] header for why this project chose the wider,
   more honest statistic at n=8.)
3. **Every number carries provenance:** corpus / literature / metadata /
   assumption. Label it.
4. **A small validated corpus beats a large contaminated one.** 8 QC-passing
   songs > 30 that don't — but a small corpus still means provisional targets;
   say so explicitly rather than presenting n=8 ranges as settled.
5. Melody-shape is the scientifically central layer. It's now corpus-grounded
   for the first time, but on a small sample — the critical path shifted from
   "get clean data" to "get *enough* clean data."

## Where the vision goes next
**Highest-value immediate next step:** expand `data/corpus_songlist.csv` with
more 2023–2025 hits and re-run `fetch_theorytab.py` → `hookpad_to_midi.py` →
`qc_theorytab.py`. The pipeline already has a proven ~27% hard-pass rate
(8/30); getting to a few dozen validated songs would let `targets_v5.py`'s
successor use a real percentile statistic ([p20,p80] or similar) instead of
[min,max], and would settle whether `arch_score` and `chromatic_chord_share`
are real findings or small-sample artifacts.

Once the corpus is bigger and targets are re-calibrated: generate a 12–18
member candidate family across tempo/hook/harmony space, produce the top 3–4
into rough demos, then validate against **real attention data** — 15-second
hook-clip retention / skip rates as paid social or organic posts. That
replaces chart-proxy calibration with the actual dependent variable
(attention), which is the strongest data the project could possibly use.
