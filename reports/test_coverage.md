# Test coverage & parity report

Written by the test-integrity pass. Scope: add coverage for the untested
foundation, make Python→JS drift fail loudly, and put both parity harnesses
under CI.

## Starting state

71 tests, all covering the newest analysis layer (`corpus_align`,
`hookpad_to_midi`, `nct_classify`, `norm_model`, `ppm_surprisal`,
`quirk_profile`, `reduction`, `rhythm_analysis`, `riff_lift`, `schema_mine`,
`voice_leading`). Zero tests on `hitmetrics.py` — the 871-line, 27-metric
scorer everything else is defined against. No CI config anywhere in the repo.
Both parity checks were one-shot scripts requiring a human to open the app in
a browser, click "export analysis", and run them by hand.

## Ending state

**252 tests collected** (71 → 252). 118 of the new tests are mine; the rest
arrived from other agents working concurrently.

| Module | Tests | Covers |
|---|---:|---|
| `tests/test_hitmetrics_melody.py` | 27 | melody metrics, arch score, mono reduction, hook n-grams, `score_metric`, `detect_key` |
| `tests/test_hitmetrics_harmony.py` | 19 | `chord_metrics` roman-numeral mapping + quality swaps, surprise arithmetic, drum metrics, dynamics omission contract |
| `tests/test_hitmetrics_footguns.py` | 21 | `pick_melody_track` naming trust, `override` bounds, silent broad-except fallbacks, observability gap |
| `tests/test_app_parity_js.py` | 19 | **executable** JS↔Python parity on hand-built inputs |
| `tests/test_parity_fixtures.py` | 15 | executable parity across 5 new input fixtures |
| `tests/test_parity_harness.py` | 3 | wraps the two shipped parity scripts as pytest tests |
| `tests/test_pipeline_smoke.py` | 14 | `corpus_stats`, `qc_theorytab` gates, `compose_*` end-to-end |

Supporting modules: `tests/jsengine.py` (JS runtime discovery + function
extraction), `tests/midi_helpers.py` (by-construction MIDI builders).

## Did we get real executable parity? Yes.

Not a checksum. `tests/jsengine.py` slices the app's **actual** ported
functions out of `app/hit-lab.template.html` **by name** (never by line
number — the template moved 25 lines mid-session while I worked) and executes
them in a real JS engine, comparing output against `hitmetrics.py` on
identical inputs.

Runtime discovery order: `node` → `deno` → `bun` → macOS JavaScriptCore
(`jsc`) → `osascript -l JavaScript`. `node` is not installed on this machine,
but macOS ships `jsc` at
`/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc`,
so the parity tests run **unskipped locally today** and on GitHub's
ubuntu runners (which ship node).

Functions under live comparison: `melodyMetrics`, `monoReduce`, `slope`,
`syncFromOnsets`, `chordMetrics`, `hookMetrics`, `drumMetrics`, `scoreMetric`.

Two design choices worth stating:

- **Extraction fails loudly.** If a ported function is renamed or deleted,
  `extract_functions()` raises rather than returning empty — a silent empty
  extraction would make every parity test pass vacuously, which is the exact
  failure mode this work exists to prevent. There is a test for that.
- **The JS is fed Python's own constants.** `build_app.py` already guarantees
  constant parity, so injecting Python's `DIATONIC_MAJOR` / `CHORD_PRIOR` into
  the JS isolates the thing that is *not* guaranteed: the hand-ported logic.
  A failure is therefore a formula difference, never a stale table.

Fixtures are **inputs only** — no baked `js_metrics`. Both engines are run
live on the same rebuilt music, so fixtures cannot go stale against a formula
change.

## Real bugs found

### 1. `hihat_regularity` — genuine Python↔JS port bug (open)

Python uses `numpy.median`, which averages the two middle values of an
even-length array. The JS port uses `sorted[Math.floor(n/2)]` — the upper
middle. They disagree whenever the hi-hat interval count is even.

Concrete: hats at `[0.0, 0.25, 0.55, 0.80, 1.30]` → intervals
`[.25, .30, .25, .50]`. Python median `.275`, JS median `.30`. Result:
**Python 0.75, JS 0.25 — a 3× divergence.**

Pinned as `strict=True` xfail in `tests/test_app_parity_js.py`; flips to a
loud XPASS when the port is fixed.

### 2. `syncopation_index` — Python→JS drift, caught live and since resolved

The clearest demonstration that the harness works. Mid-session
`hitmetrics._sixteenth_positions` was rewritten to build its 16th grid from
the **actual** `get_beats()` intervals and phase-lock position 0 to a real
`get_downbeats()` downbeat, while the JS port (`syncFromOnsets`) still divided
by a single constant `beatLen` with no downbeat anchor — so its grid slid
against the music whenever onsets were not beat-aligned.

The new `parity_input_sparse_riff` fixture (0.75s onsets at 90bpm → 0.667s
beats) caught it automatically: **JS 0.6667 vs Python 0.6111**, within hours
of the Python change landing. The engines were subsequently reconciled and the
assertion is now plainly green.

Nothing in the repo would have flagged this before: the shipped export fixture
is beat-aligned 4/4 and does not exercise grid phase. The fixture is retained
as the tripwire for this whole bug class.

### 3. Silent data-path fallbacks with zero observability (open, by design?)

`_load_default_chord_prior()`, `load_section_labels()` and
`load_chord_ground_truth()` all catch broad exceptions and fall back silently.
Nothing in `analyze()`'s output says which data path was used.

Demonstrated concretely: the same song, scored **with** a `.chords.json`
sidecar (sub-bar chord changes captured) and **without** one (bar-per-downbeat
fallback blending chords together), produces materially different
`mean_chord_surprise` and different `chord_sequence` length — with no key at
any level of the result dict naming the path taken. A consumer cannot tell a
ground-truth-timed score from a fallback-timed one.

`tests/test_hitmetrics_footguns.py` asserts the divergence *and* the absence
of any provenance key, so adding provenance later will correctly turn that
assertion red.

### 4. Documented footguns now pinned

- `pick_melody_track()` trusts a track literally named `melody`
  unconditionally — a 1-note track beats a well-formed 30-note one; the
  `is_drum` and `>= 8 notes` filters apply only on the heuristic path.
- The name check is case-sensitive: `"Melody"` silently falls through to the
  heuristic.
- `override` has no bounds check — out-of-range raises a raw `IndexError`, and
  a **negative** override silently indexes from the end rather than erroring.

## Note on the 3/4 fixture

`hitmetrics`'s syncopation uses a hardcoded 16-step 4/4 weight template with
no time-signature check. The 3/4 fixture does **not** produce a parity
failure — Python and JS share the same 4/4-only template, so they are wrong
*together*, not apart. That is a correctness bug, not a parity bug, and it is
out of scope for a parity harness; flagging it here rather than forcing it
into a parity assertion where it does not belong.

## CI

`.github/workflows/tests.yml` — the repo's first CI config. On push to `main`,
any PR, and manual dispatch:

- Python 3.10 and 3.11 matrix
- installs Node 20 explicitly, then **asserts a JS runtime is present** before
  running tests, so the parity tests can never silently skip in CI
- runs the full `pytest` suite
- runs both parity scripts directly as well, so their full human-readable diff
  output lands in the CI log on failure

Heavy transcription/corpus-build extras (`librosa`, `datasets`, `pyarrow`,
`huggingface_hub`) are not installed — no test exercises them and they would
dominate CI time.

## Testing discipline used

Four agents were editing `scripts/` and `app/` concurrently during this work.
Every assertion is therefore **correct by construction** rather than an
observed snapshot: a line with all intervals ≤ 2 semitones asserts
`pct_stepwise_or_repeat == 1.0`; a pure arch asserts `arch_score == 1.0`; a
hand-specified prior makes `-log2(p)` exactly hand-computable. Where an exact
value was not derivable, tests assert documented inequalities or structural
invariants (shape, key presence, ordering) that survive a threshold retune.

Two places where an earlier draft pinned observed floats were deliberately
loosened back to structural claims for this reason.

## Known non-green

> **Superseded 2026-07-25 (ROADMAP Phase 0 + 1).** This section described
> **272 passed, 1 failed, 1 skipped, 1 xfailed** at the time of writing. All
> three of those are resolved and the numbers have moved substantially:
>
> - **Current: 375 passed, 1 skipped, 0 xfailed, 0 failed.**
> - The `test_compose_v9.py::test_bass_lands_on_chord_roots_on_downbeats`
>   failure below was in-flight churn and has since landed green.
> - The `hihat_regularity` Python/JS xfail described earlier in this report
>   is **fixed** — `hitmetrics.py` uses `np.median`, matching the JS port —
>   and the marker is gone. Do not go looking for it.
> - Phase 0 added `tests/test_section_slicing.py` (15 tests, tempo-bug
>   detectors), Phase 1.1 added `tests/test_targets_generated.py` (33 tests,
>   generated-file guards), and Phase 1.2 revived
>   `tests/test_voice_leading.py`, which had been collecting **zero** tests.
>
> The historical text below is kept for the reasoning, not the numbers.

Final full-suite run **at the time of this report**: 272 passed, 1 failed,
1 skipped, 1 xfailed.

The single failure was `tests/test_compose_v9.py::test_bass_lands_on_chord_roots_on_downbeats`
(169/206 downbeats vs a >0.95 threshold). That file belonged to the
composition/audio agent whose bass-track work was still landing as this pass
finished — in-flight churn, not a finding from this work, and the file was left
untouched.

All 116 tests from that pass were green (1 skipped: the drumless degenerate
fixture in the drum-parity parametrization; 1 xfailed: the then-open
`hihat_regularity` port bug).
