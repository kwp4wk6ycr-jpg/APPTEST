# targets_v7.py -> targets_v8.py: additive dynamics integration, not a recalibration

v8 exists to fold in `targets_v8_dynamics.py`'s 8 literature-derived melody
velocity/dynamics targets (added earlier this session alongside
`hitmetrics.py`'s new `dynamics_metrics()` function) so they're actually
scored, not just computed and reported. **This is a pure addition.** All 19
targets_v7.py targets are carried into targets_v8.py byte-for-byte
unchanged — same corpus (n=22), same gate, same metric definitions as v7.
Nothing about v7's own recalibration (see `reports/targets_v7_diff.md`) is
revisited here.

## What was actually wrong

Nothing was *wrong* in the v6->v7 sense (no scoring bug). The gap being
closed here is that `hitmetrics.py`'s `dynamics_metrics()` (added this
session, additive-only) was computing 8 velocity-derived metrics and
returning them in `analyze()`'s `metrics` dict, but neither
`hitmetrics.TARGETS` nor `hitmetrics.WEIGHTS` had keys for them — so
`analyze()`'s scoring loop (`for k in TARGETS if k in metrics`) silently
never scored them. They were dead weight: computed, reported in raw JSON
output, contributing nothing to any composite.

## What changed in the numbers

### 1. `scripts/targets_v8.py` (new file)

- Sections 1 (19 targets) = `targets_v7.py`, verbatim, unchanged.
- Section 2 (8 new targets) = `targets_v8_dynamics.py`'s `DYNAMICS_TARGETS`,
  imported and spread in rather than copy-pasted, so there's one source of
  truth for the actual numbers/citations:

  | metric | range | provenance |
  |---|---|---|
  | `downbeat_vs_weakbeat_velocity_delta` | 3-8 | literature (KTH rule system, Friberg/Bresin/Sundberg 2006) |
  | `metrical_accent_consistency` | 0.6-1.0 | literature/convention |
  | `phrase_velocity_arc_range` | 8-20 | literature/convention (Todd 1985/1992 + KTH phrase rule) |
  | `phrase_arc_prevalence` | 0.5-0.9 | literature/convention |
  | `melody_velocity_range_full_track` | 35-100 | literature/convention (Izhaki mixing convention) |
  | `melody_velocity_std_dev` | 8-18 | literature/convention |
  | `chorus_vs_verse_velocity_delta` | 5-15 | literature/convention |
  | `final_chorus_velocity_lift` | 5-12 | convention — weakest-grounded, no source quantifies the magnitude |

  All 8 are **literature-only, not corpus-validated** — see "Corpus
  re-score" below for why (Hooktheory has no velocity data at all, and
  every MIDI this project currently generates has constant per-track
  velocity).

### 2. `scripts/hitmetrics.py`

- Added the same 8 keys/values to `hitmetrics.py`'s own module-level
  `TARGETS` dict (verbatim copies of the `targets_v8.py` numbers — not an
  import, matching the file's existing style of hardcoding its own
  default rather than importing any `targets_vN.py`; see "Architecture
  note" below for why that distinction matters here).
- Added 8 corresponding `WEIGHTS` entries and rescaled the pre-existing 19
  by a uniform 0.765 factor to keep the sum at exactly 1.0 — the same
  "rescale, don't just append" technique the file's own comment documents
  using when the 4 drum metrics were added:

  | metric | weight | rationale |
  |---|---|---|
  | `downbeat_vs_weakbeat_velocity_delta` | .04 | the one target tagged plain `literature` (specific cited KTH % figures) — bumped above the convention baseline |
  | `metrical_accent_consistency` | .03 | literature/convention baseline, matching drums' established .03-per-metric precedent |
  | `phrase_velocity_arc_range` | .03 | " |
  | `phrase_arc_prevalence` | .03 | " |
  | `melody_velocity_range_full_track` | .03 | " |
  | `melody_velocity_std_dev` | .03 | " |
  | `chorus_vs_verse_velocity_delta` | .03 | " |
  | `final_chorus_velocity_lift` | .015 | explicitly the weakest-grounded target in the whole file (targets_v8_dynamics.py flags it: no source quantifies the magnitude at all) — lowest weight of all 27 metrics |

  New-weight total: .235. Pre-existing 19 rescaled from their v7 values by
  ×0.765 (e.g. `syncopation_index` .1232 -> .094248) so the full 27-key
  `WEIGHTS` dict still sums to exactly 1.0.
- Fixed a latent bug in `report()` exposed by this change: it did
  `v = res["metrics"][k]` for every `k in TARGETS` unconditionally, which
  assumed every TARGETS key is always present in `metrics`. That was true
  before dynamics metrics existed (which are legitimately *omitted*, not
  zeroed, for constant-velocity MIDI — see `dynamics_metrics()`'s own
  docstring). Now prints `(n/a) ... <- not computed for this file` instead
  of `KeyError`-ing, mirroring `analyze()`'s own `if k in metrics` guard.

### Architecture note: `hitmetrics.TARGETS` does NOT import from `targets_vN.py`

Investigated this directly before touching anything, since the task brief
assumed it might: `hitmetrics.py`'s module-level `TARGETS`/`WEIGHTS` are a
**hardcoded, independent, stale legacy dict** — not an import of
`targets_v7.py` or any other version. Confirmed by inspection (its ranges
differ from targets_v7.py's, e.g. `pitch_range_semitones` (7,14) here vs.
(19,28) in targets_v7.py) and empirically: `python scripts/hitmetrics.py
data/track_v7.mid` scores composite **0.88**, not the 1.000 documented for
`targets_v7.py` scoring — this is the pre-existing discrepancy flagged in
the task brief as already known and separately tracked, not something v8
introduced or is fixing.

`compose_v4/5/6/7.py` each import their own `targets_vN.TARGETS as T2` and
temporarily monkeypatch `hitmetrics.TARGETS = T2` inside their own
`full_score()`, restoring the original in a `finally` block — a full
dict *replacement*, not a merge. Since `targets_v7.py` (used by
`compose_v7.py`) has no dynamics keys, they never enter `T2`, never enter
`scores`, and never touch `WEIGHTS` lookups either way. This means:

- Adding 8 keys to `hitmetrics.py`'s own `TARGETS`/`WEIGHTS` cannot affect
  `compose_v4/5/6/7.py`'s `full_score()` calls at all (verified below).
- It only affects the **direct CLI path**
  (`python scripts/hitmetrics.py <file>.mid`, no swap). But
  `dynamics_metrics()` omits all 8 keys entirely for constant/near-constant
  velocity MIDI, which is every file this project has generated so far
  (verified: `MIN_NOTES_FOR_VELOCITY_METRICS`/`_velocity_is_degenerate()`
  gate trips on `track_v3/v6/v7.mid` alike). So in practice the CLI default
  composite for every existing file is unaffected too — confirmed by
  direct rerun (see below).

Given that, no "which targets version does the CLI default to" decision
was actually needed: the 8 new keys are inert everywhere in this project's
current file set and only activate once a MIDI with real, varied velocity
data exists. `compose_v7.py` was left completely untouched, as instructed.

## Verification: compose_v4/5/6/7.py unaffected

`python scripts/hitmetrics.py <file>.mid` (CLI, no targets swap):

| file | before | after |
|---|---|---|
| `data/track_v7.mid` | 0.88 | 0.88 |
| `data/track_v3.mid` | 1.0 | 1.0 |

`compose_vN.full_score()` (each script's own targets swap):

| script / file | before | after |
|---|---|---|
| `compose_v7.full_score('data/track_v7.mid')` | 1.000 | 1.000 |
| `compose_v5.full_score('data/track_v3.mid')` | 0.895 | 0.895 |
| `compose_v4.full_score('data/track_v3.mid')` | 0.985 | 0.985 (doesn't use `hitmetrics.WEIGHTS` at all — its own "equal-weight, 18 metrics" scorer) |

One number did NOT reproduce cleanly: `compose_v6.full_score('data/track_v6.mid')`
read 0.920 in an initial check and 0.968 after my edits. Traced this
directly — it is **not caused by this change**. `data/track_v6.mid` itself
has a modification timestamp *after* the current HEAD commit and differs
byte-for-byte from the committed version (`git diff --stat` shows a binary
diff), and the working tree also has untracked
`scripts/voice_leading.py` / `tests/test_voice_leading.py` /
`data/track_v7_voiced_test.mid` — signs of unrelated, concurrent work in
this same session/repo that appears to have regenerated `data/track_v6.mid`
in place. Isolated the effect directly: swapping only `hitmetrics.WEIGHTS`
(old vs. new) while analyzing the *current* on-disk `track_v6.mid` gives
**0.968 both ways** — proving this file's WEIGHTS/TARGETS edit is
composite-neutral for `compose_v6`, and the 0.920->0.968 drift is entirely
attributable to the file's contents changing under me, not to anything in
this task. Per scope boundaries I did not touch, regenerate, or investigate
`data/track_v6.mid` further — flagging it here so it isn't mistaken for
fallout from v8.

## Corpus re-score under targets_v8

Ran `corpus_stats.py`'s MIDI mode (the same tool `targets_v6.py`/
`targets_v7.py`'s own percentiles were derived with) over
`data/validated_midis/*.mid` (n=22) with `TARGETS` pointed at
`targets_v8.TARGETS`. Result: **all 19 pre-existing metrics reproduce
percentile data exactly as before** (unaffected, as expected — pure
addition). **All 8 new dynamics metrics are absent from every one of the
22 songs' computed metrics** — `corpus_stats.py`'s `summarize()` found zero
values for all 8, so none appear in its percentile table at all. This is
expected, not an error: `dynamics_metrics()`'s own docstring states it
omits its keys for constant/near-constant velocity input, and
`targets_v8_dynamics.py`'s header already documents, verified directly,
that Hooktheory Theorytab's note schema has no velocity field and
`hookpad_to_midi.py` writes constant velocities (melody=100, chords=70,
bass=90) into every corpus MIDI regardless of input. There is no real
performed-dynamics data anywhere in this corpus to recalibrate the 8 new
targets against — they remain literature-only until a velocity-bearing
corpus exists.

Individual corpus composites (informational only — computed against the
27-metric `targets_v8.TARGETS`, but since the 8 dynamics keys are never
present for any corpus song, these numbers are mathematically identical to
what `targets_v7.TARGETS` alone would produce): range 0.497
(`rose-bruno-mars__apt.mid`) to 0.875 (`dua-lipa__training-season.mid`),
consistent with the range already documented for these songs against
`targets_v7.py` (they're not being re-scored against real corpus dynamics
data — nothing changed for them).

## Effect on current composition

`data/track_v7.mid` is the current canonical composition. Its
`compose_v7.full_score()` composite against `targets_v7` is documented as
1.000 (all 19 metrics pass). Rescoring it against `targets_v8.TARGETS` via
`compose_v7.py`'s own swap mechanism is not meaningfully different, because
`compose_v7.py` still imports `targets_v7.TARGETS as T2` (untouched, per
scope) — it was never pointed at `targets_v8.py` in this phase, so this is
explicitly a future `compose_v8.py` phase's job, not this one's.

Separately, and NOT part of this task: the direct CLI invocation
`python scripts/hitmetrics.py data/track_v7.mid` reads composite **0.88**,
not 1.000. This is the pre-existing, already-known discrepancy called out
in the task brief (`hitmetrics.py`'s CLI-default `TARGETS`/`WEIGHTS` is a
stale, independent legacy dict that was never kept in sync with
`targets_v7.py` — see "Architecture note" above) and is being investigated
separately. v8's changes do not affect this number (verified above: 0.88
before and after) and do not attempt to resolve it.

## Confidence read

- The 19 pre-existing targets carry forward v7's confidence exactly
  unchanged (n=22, still modest; `chromatic_chord_share` still
  low-confidence — see `reports/targets_v7_diff.md`).
- The 8 new dynamics targets are **literature-only, zero corpus
  validation, explicitly lower confidence than every other metric in the
  file** — by design, weighted below the corpus-hooktheory tier and mostly
  at or below the drums' existing literature/convention tier, with
  `final_chorus_velocity_lift` weighted lowest of all 27 metrics because
  it is explicitly the weakest-grounded number in `targets_v8_dynamics.py`
  (no source quantifies the magnitude, only the qualitative existence of
  a "final chorus lift" convention).
- These 8 targets are currently **inert** against every MIDI this project
  generates (constant velocity throughout) — they will only start
  affecting any composite once a file with real, varied velocity data is
  scored, which is not yet the case for any `data/track_*.mid`.
