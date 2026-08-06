# Roadmap: measurement framework → composer

**Written 2026-07-25, after a full-tree audit, when nothing in it had been
executed** and the tree was at commit `4ef7ffd`, suite green (`319 passed, 1
skipped`).

> **⚠️ THIS DOCUMENT IS HISTORY, NOT CURRENT STATE.** For where the project
> actually is, read **`PLAN.md`** (phase board + current focus) and
> **`STATUS.md`** (verified state). If they disagree with anything here,
> **they win** — and fix the banner below in the same commit.

**Status 2026-08-06: Phases 0–5 are executed and Phase 6 is under way (6.1,
6.2 and 6.3 all shipped); suite `722 passed, 2 skipped`.**
Phase 5 failed its second exit criterion on the first attempt and passes it on
the second — the failure, the fix, and the reason the fix is not simply
"optimise the metric that was failing" are all in DECISIONS.md §12. Three named
residuals survive and are listed in its banner. `compose.py`'s default path is
still the Phase 4 one; `search.py` is opt-in.
Each phase below carries its own dated EXECUTED banner and the measurements that
contradicted it. Phase 6 does not "complete" — it runs continuously, and its
6.3 blind A/B loop is on **round 6** as of 2026-08-06 (DECISIONS.md §13.20).
Phase 5's residuals argue for it directly — the search's output is
measurably more predictable than real songs and no metric here can say whether
that is bad. **Phase 7 (the app becomes a player) is the next unstarted phase**,
and it is blocked on a human judgment call. The plan text
under each banner is left unedited on purpose — this document is a record of what
was predicted as much as a plan for what is left, and the gap between the two is
the most useful thing in it.

The end goal is **a composer**: a system that generates original material from
corpus-derived models, not a scorer that grades hand-written material.

---

## Do not trust this document — verify it

Every load-bearing claim below was measured, and every measurement is reproducible
in one command. The appendix has the snippets. This project has repeatedly been
damaged by inherited claims that were true once and silently stopped being true
(`targets_v7` described as current in 23 places; a headline composite of 0.960 that
is actually 0.922). **Re-run the appendix checks before acting on Phase 0.**

If a check disagrees with this document, the check is right.

---

## The reframe: you already built a generative model and only used it backwards

`data/ppm_model.json` stores raw symbol **counts per context per order level**,
across 8 viewpoints including `sd_x_chordfn` (scale degree × chord function) and
`sd_x_metric` (scale degree × metrical position). `ppm_surprisal.py:456` exposes
`marginal_sd_distribution(vp_model, viewpoint, context)` — a predictive
distribution accessor. That is a complete sampling primitive for a chord-conditioned,
meter-aware melody generator.

It has only ever been called to compute surprisal.

So the composer is a wiring job plus a search loop over parts that already exist:

| Need | Exists as | Status |
|---|---|---|
| Melody grammar | `ppm_surprisal.py` (Moffat 1990 Method-C, 8 viewpoints) | correct; trained on 4% of available data |
| Harmonic legality | `nct_classify.py` | correct; analyzer only, never a constraint |
| Chord realization | `voice_leading.py` DP + Adler low-interval table | correct; missing LT/7th resolution rules |
| Chord vocabulary | `chord_prior_2020s.json`, corpus loop n-grams | ready |
| Stock frames | `schema_mine.py` (17k frames) | ready |
| Fitness function | `hitmetrics.py` | needs Phase 0 + 2 before it can be optimized against |
| Style corpus | 1,144 SheetSage songs (`data/sheetsage/`) | **unused for generation** |

`ppm_model.json`'s `meta` reads `nSongs: 22, nSections: 84, nNotes: 5154`. The
1,144-song corpus on disk would take that to roughly **250k notes (~45×)**. For an
order-4 model over a 16-symbol alphabet, that is the difference between sparse and
usable.

**What does not exist:** a composer. `compose_v9.py:76-107` is six hardcoded
`(pitch, beat)` tables plus a fixed 12-entry `SECTIONS` list. `VERSE_B` is
hand-written, not derived from `VERSE_A`. The only stochastic element in the file is
`random.Random(HUMANIZE_SEED)` for ±6ms timing jitter. No `compose_*.py` imports
`nct_classify`, `schema_mine`, `ppm_surprisal`, `reduction`, `rhythm_analysis`, or
`quirk_profile` — the entire theory stack is disconnected from generation, and
`theory_analysis_design.md`'s "Analysis → Generation mapping" table is aspirational.

---

## The governing risk

> **A metric-satisfying melody is not a good melody.**

Today a human is the optimizer, hand-editing notes until bands pass. Replace the
human with a search and Goodhart's law applies at full force: the search will find
degenerate optima that satisfy all 28 metrics and sound like nothing. Measured
evidence that the degenerate space is large — an endless chromatic run scores
**0.601 with 8 metrics in band** (appendix A5).

Four defenses, wired into the architecture rather than bolted on:

1. **Corpus log-likelihood as co-objective.** Band score says *legal*; PPM
   likelihood says *plausible*. Degenerate solutions are legal but improbable.
   This is the primary defense.
2. **Hard constraints as filters, never scored terms.** Voice-leading legality,
   range, NCT resolution → reject, don't penalize. Scored terms get traded away.
3. **Held-out metrics.** Optimize on a subset, validate on the rest. Divergence
   between them is the overfitting alarm.
4. **A human ear gate that actually runs** (Phase 6).

Most apparent ceremony below is one of these four.

---

# Phase 0 — Stop the fitness function from lying

**Blocking. Nothing downstream is meaningful until this lands.** Size: S

> ## ✅ EXECUTED 2026-07-25. Suite: **335 passed, 1 skipped** (was 319/1).
> Both parity scripts pass. Nothing committed yet.
>
> | Item | Result |
> |---|---|
> | 0.1 drum zeros | `drum_metrics()` returns `{}`. In-sample real-hit median **0.869 → 0.950**; real hits beating the demo **0/30 → 21/30**. |
> | 0.2 tempo regression | Slicer copies the source tempo map *and* snaps the origin to a bar line. Section `syncopation_index` band **(0.47, 0.75) → (0.07, 0.37)**, now overlapping the full-song band (0.1, 0.4). |
> | 0.3 guards | `tests/test_section_slicing.py`, 15 tests. **Verified to fail on the old code** (7 failures incl. both detectors) before being kept. Already in CI, which runs `pytest tests/`. |
> | 0.4 version drift | `compose_v9.py` → `targets_v10` (reports **0.922**, not 0.960). `build_app.py` deliberately NOT repointed — see below. |
>
> **Deviation from this plan, 0.4.** The app was left on `targets_v7` rather
> than repointed, for two reasons found during execution: `load_targets()`
> `ast.literal_eval`s a *literal* TARGETS dict and `targets_v10` computes its
> bands at import, so there is nothing to read; and the app's JS engine scores
> 19 metrics against v10's 28, so repointing would render 9 targets it cannot
> compute — more ambiguity, not less. Both dissolve in Phase 1 when targets
> collapse to one literal file. Instead the pin is now **explicit**:
> `CANONICAL_TARGET_SET` in `build_app.py`, a build-time `[STALE]` banner, and
> the gap stated in the app's own provenance line. Also fixed a hardcoded
> "22-song" corpus string there that had been stale since the corpus reached 30.
>
> **Correction to this document's own framing.** Phase 0.1 was described here
> as overturning "the demo outscores all 163 real hits." That is true
> **in-sample** only. Re-measured **out-of-sample**, the 147-song 2016-2020
> holdout moves median 0.522 → 0.662 and max 0.777 → 0.839, but **0 of 147**
> still reach the demo's 1.000 against `targets_v8` — those bands were
> hand-tuned toward it. Circularity survives as a live finding; the bug
> inflated the evidence and reversed the in-sample direction, but did not
> manufacture it. `reports/holdout_validation.md` carries the full correction.

### 0.1 Phantom drum zeros — `hitmetrics.py:512`

Theorytab transcribes melody + chords only, so **corpus MIDIs have no drum track**.
`drum_metrics()` returns an all-zero dict when no drums exist, and those zeros are
then *scored*, not omitted. Every real hit takes 0.00 on three metrics it
structurally cannot have; the synthetic demo has drums and collects the points.

Fix: return `{}`. `analyze()`'s `for k in TARGETS if k in metrics` already handles
omission — that is exactly how degenerate-velocity dynamics metrics work.

Measured effect (appendix A2):

| | as-shipped | corrected |
|---|---|---|
| real-hit median | 0.869 | **0.950** |
| real hits beating the demo (0.922) | **0/30** | **22/30** |
| top hit (`huntr-x__golden`) | 0.911 | **0.997** |

**This changes a published conclusion.** README, START_HERE, and
`holdout_validation.md` all state the demo outscores every real song measured. It
does not — the real songs were handicapped 6.7% of total weight. Circularity is
still real (`compose_v8`'s melody was hand-edited against these bands; documented in
`targets_v9.py`'s header), but the headline evidence for it is contaminated. Re-run
every validity number after this fix and rewrite those three documents.

### 0.2 Tempo-map regression — `targets_v10.py:75`

```python
sliced = pretty_midi.PrettyMIDI(initial_tempo=120)   # notes copied in SECONDS
```

This is the third occurrence of the defect `reports/syncopation_investigation.md`
already diagnosed and fixed in both converters — now inside the file that defines
the project's current targets.

Tell: `syncopation_index` full-song band `(0.1, 0.4)` vs section band
`(0.47, 0.75)` — **disjoint, for a length-normalized metric**. Impossible.

Measured across 85 corpus sections (appendix A3):

```
as-shipped (forced 120 BPM) : p20=0.519  med=0.603  p80=0.720
tempo-preserved (correct)   : p20=0.104  med=0.229  p80=0.377
paired median shift         : +0.359        (known signature: +0.311)
```

Corrected, the section band **agrees** with the full-song band. Blast radius is
contained: `syncopation_index` (+0.359), `mean_chord_surprise` (+0.062),
`tempo_bpm` (excluded from `SECTION_TARGETS` anyway). But `syncopation_index` is the
highest-weighted metric in the suite (0.0919) and `SECTION_TARGETS` is the band set
the docs recommend going forward.

Fix: pass the source tempo through. Re-cut `SECTION_TARGETS`.

### 0.3 Permanent guard against this bug family

Two tests, both cheap, both catch the entire class:

- **Lint**: any `initial_tempo=` literal in a function that also copies
  second-valued note times → fail.
- **Unit-agreement invariant**: for every length-normalized metric, the full-song
  band and the section band must overlap. This would have caught all three
  occurrences and is the cheapest detector available.

### 0.4 Version drift

Three "current" target versions are live simultaneously:

| Consumer | Uses | Evidence |
|---|---|---|
| `compose_v9.py` (canonical composer) | **v8** | `compose_v9.py:61` |
| `build_app.py` → the Mac app | **v7** | `build_app.py:43-44` |
| Docs / CLI | **v10** | `START_HERE.md` point 3 |

This also explains a doc error: `track_v9` scores **0.922** against `targets_v10`,
not the 0.960 claimed in three places. 0.960 is its score against `targets_v8` —
what the composer actually targets. The number survived a label change.

Point everything at one target set. Superseded by Phase 1, but must not be left
ambiguous in the interim.

**Phase 0 exit criteria:** all four fixed; suite green; the two new guards in CI;
README/START_HERE/`holdout_validation.md` restated against re-measured numbers.

---

# Phase 1 — Collapse to one spine

**Do this before writing new code, or you restructure twice.** Size: M

> ## Status 2026-07-25: 1.1, 1.2, 1.4 DONE. **1.3 deliberately deferred.**
> Suite **375 passed, 1 skipped** (was 319). Pipeline verified end to end:
> derive → compose → score → theory profile → app build.
>
> | Item | Result |
> |---|---|
> | 1.1 one targets file | Ten `targets_v*.py` → generated `targets.py` + hand-written `derive_targets.py`. Values byte-identical to v10 before deletion. CI asserts regeneration is a no-op. Retired the built-in-preset footgun and repointed the app at the canonical set, resolving the Phase 0.4 deviation. |
> | 1.2 one composer path | `tests/test_voice_leading.py` revived (0 → 8 tests) with a previously-unasserted quality gate. `archive/`, `full40_clean.json`, orphan score txts deleted. |
> | 1.3 package layout | **NOT DONE — see below.** |
> | 1.4 documentation | `README.md` rewritten, `DECISIONS.md` created, superseded handoff docs deleted. |
>
> ### Why 1.3 was deferred rather than attempted
>
> Measured scope: **45 files carry `sys.path.insert`, 60 carry hardcoded path
> constants.** The problem is not the count, it is that several of those paths
> are used to READ SOURCE FILES rather than to import: `build_app.py`
> ast-parses `scripts/hitmetrics.py` for WEIGHTS and the chord-template
> constants, `tests/jsengine.py` slices JS functions by name out of
> `app/hit-lab.template.html`, and both parity scripts resolve fixtures by
> path. Get one of those wrong and the failure is **silent** — an empty
> extraction, a stale parse, a check that passes vacuously.
>
> This repo's entire bug history is silent failures that survived because
> nothing loud broke. A 45-file path restructure is the single easiest way to
> add another one, and it carries no conceptual value — it is tidiness.
>
> **It is also less blocking than this document originally claimed.** The
> "restructure twice" argument assumed Phase 3 must live inside a moved tree.
> It does not: a new `hitlab/compose/` package can be created alongside
> `scripts/` and the rest migrated incrementally, one module per PR, each with
> the suite as the gate. Recommend doing exactly that, and treating 1.3 as
> ongoing hygiene rather than a milestone that blocks the composer.

### 1.1 One targets file

Ten targets modules exist. The real import graph (verified, comments excluded) is
only `targets_v10 → targets_v9 → targets_v8_dynamics` and
`targets_v8 → targets_v8_dynamics`. **`targets_v3/v5/v6/v7` are imported by
nothing** — `build_app.py` parses them as text.

Replace with:

- **`targets.py`** — frozen **literal** dict; each entry carries
  `(band, provenance_tier, n, precision)`. Literal matters: `targets_v10.py`
  currently computes at import time, so the source of truth is invisible to
  `git diff` and changes silently when `data/validated_midis/` changes.
- **`scripts/derive_targets.py`** — regenerates and rewrites `targets.py`.
- **CI check**: regeneration must be a no-op.

This buys reproducibility *and* auditability; the current design forces a choice.

Carry the `prec` honesty rubric forward — it is one of the best things in the repo.
Note what it currently says: at the full-song unit, **only `mean_chord_surprise`
(0.49) clears the project's own "usable" bar** (<0.50). Everything else is "weak"
(0.50–1.00) or "decorative" (≥1.00: `chromatic_chord_share` 1.47,
`n_unique_chords` 1.00). Section-unit precisions are far better (0.10–0.36) — that
is the right unit, and it is the one Phase 0.2 repairs.

### 1.2 One composer path

`compose_v9.py` is imported by nothing but its own test. `compose_v8.py` has real
dependents. Both become `compose/` in Phase 3. `data/track_v*.mid` collapses to a
single reference render.

### 1.3 Package layout — end the `sys.path.insert` sprawl

```
hitlab/
  corpus/     fetch.py  convert.py  qc.py  align.py
  analysis/   metrics.py  key.py  nct.py  rhythm.py  schema.py  ppm.py  norm.py  reduce.py
  compose/    form.py  harmony.py  melody.py  motif.py  realize.py  search.py
  targets.py
tests/
scripts/      thin CLI entry points only
data/
```

The 319-test suite is the safety net for what is otherwise mechanical churn.

### 1.4 Documentation

Currently 46KB README + 29KB handoff + START_HERE, describing v7 as current in 23
places, with a wrong headline number.

- **`README.md`** (~200 lines) — what it is, how to run, current state, honest limits.
- **`DECISIONS.md`** — the durable findings, condensed: the QC de-bias derivation,
  the tempo-bug 2×2 experiment, the circularity analysis, the holdout-coverage
  argument. **This content is a genuine asset; the format is the problem.**
- Delete `START_HERE.md`, `HANDOFF_PARALLEL_AUDIT.md`, `reports/targets_v*_diff.md`.
  Git history preserves them.

**Phase 1 exit criteria:** one targets file, one composer path, package imports with
no `sys.path` hacks, docs ≤ 3 files, suite green.

---

# Phase 2 — Make the scorer generation-grade

Size: M — **✅ EXECUTED 2026-07-25** (commits `89c1856`, `66e08a5`)

**Exit criteria, all measured:**

| Criterion | Result |
|---|---|
| Search objective exists, separate from the band gate | `scripts/search_objective.py`; a test asserts `evaluate()` leaves `TARGETS`/`WEIGHTS`/`score_metric` unchanged |
| No metric 100%-in-band on the corpus | Worst **scored** metric is now 90% (`pct_articulate_notes` was the only 100%) |
| Duration is observable | 5 new metrics; `dur_cv` prec 0.51, `pct_staccato` 0.59 |
| — bonus | mean coverage 79% → 82%, calibration error 25 → 22 pts; 413 → 427 tests |

**The organising change was not in the plan below.** Every metric now declares
exactly one role — `scored` / `constraint` / `reported` — because one
undifferentiated "scored band" category is what *manufactured* the free points
2.3 lists. A metric every valid input satisfies contributes full weight
unconditionally. Enforcement is weight membership (which `analyze()` already
keyed on), and the invariant *role == "scored" iff key in WEIGHTS* is asserted,
so declaration and behaviour cannot drift.

**Five things measurement contradicted** — full write-ups with tables in
[`DECISIONS.md`](DECISIONS.md) §8:

1. The corpus was **never duration-degenerate**. `derive_targets.py` said it
   was; only the thresholded indicator was. The raw durations carry 30 distinct
   values across 30 songs, so all three new articulation metrics carry real
   corpus bands.
2. `snare_backbeat_score` and `hihat_regularity` were listed in 2.3 as needing
   fixes that in-code comments claimed were **already made**. Neither was. A
   dead metronome scored exactly 1.0000 and ranked above every humanized
   performance; one *vel=25* ghost note still measured 0.8889, under its own
   0.90 floor.
3. **Half of every melody this project ever generated is unsingable.**
   `mono_overlap_share` is 0.0000 on all 30 corpus songs and 0.46–0.52 on every
   generated track — 23–162 ms of two-pitch overlap. `data/track_v9.mid`, the
   composite-1.000 demo, is now rejected outright as infeasible.
4. Weights are `1/prec`, **not** the inverse-variance 2.4 proposed: these
   metrics do not share a unit, so `1/sigma^2` would rank them by how small
   their unit happens to be.
5. Two test defects of the "looks like coverage" kind — a parity test iterating
   a hardcoded name list, and fixtures too saturated to exercise the metrics
   they compared. Both verified by mutation.

**Deviations from the plan, and why:** constraints **gate** rather than
contribute a `- gamma * violations` penalty term (a finite gamma is tradeable —
enough syncopation would buy an unsingable melody); and the target term is a
**hinge**, zero inside the band, rather than a distance to the corpus centroid
(a centroid pull has a gradient inside the band too, so optimising it produces
the most average possible song — contradicting the founding thesis and
Goodharting a number nobody claimed was a peak). Inside the bands the gradient
comes from PPM information content instead, measured at 0.70–3.36 bits/note
across corpus songs.

The original plan follows, unedited.

### 2.1 Add a search objective; do not corrupt the reporting scorer

`score_metric` (`hitmetrics.py:903`) is a flat plateau — dead-centre scores
identically to the band edge, so there is zero gradient. **Do not make it peaked.**
The flat band is honest: it correctly says this data cannot resolve within-band
differences. Add a separate objective used only by search:

```
search_objective = α·corpus_loglik(candidate)          # PPM — plausibility
                 + β·Σ z_penalty(metric, corpus_μ, σ)  # gradient toward centroid
                 − γ·constraint_violations             # should already be filtered
```

Band score stays the published gate. Two jobs, two functions.

### 2.2 Fix duration blindness

`melody_metrics()` reduces to monophony by onset, so note duration is invisible to
the whole suite — proven when fixing 17% of v8's melody moved zero metrics. A search
will exploit this immediately. Add articulation/legato metrics that bite.

Related, worth fixing while here: `data/track_v9.mid` has **201 of 391 melody
transitions carrying 23–162ms of two-pitch overlap**. For a track whose melody is
explicitly a vocal-topline proxy, that is a monophony violation a singer cannot
produce, and it is currently unmeasurable.

### 2.3 Fix free-point and unfalsifiable metrics

In-sample coverage by the 30 songs the bands came from (appendix A4):

- `drum_syncopation_index`, `pct_articulate_notes` — **100% in band. Free points.**
  Delete or redefine.
- `time_to_first_hook_s` — band is `(0.48, 93.04)`, a 93-second window on a metric
  whose entire thesis is "fast payoff". Redefine as section-relative position.
- `chromatic_chord_share` — CI spans [0,1] even at n=918; `prec=1.47`.
  Unfalsifiable by construction. Redefine (e.g. borrowed-chord count conditioned on
  mode) or drop.
- `snare_backbeat_score` — unweighted onset count, so it penalizes idiomatic ghost
  notes. Velocity-weight it.
- `hihat_regularity` — a dead metronome scores 1.00; cannot detect humanization
  (±6ms is ~5σ inside tolerance).
- `duration_s` — covers 10% of its own corpus, because the MIDIs are section
  excerpts and the band is 150–220s. Same unit-mismatch family as 0.1/0.2.

### 2.4 Weights

28 hand-assigned floats, no multiple-comparison correction, n=30 (ratio ~1:1).
Either derive them (inverse-variance from corpus dispersion) or cut to a documented
small set. Hand floats plus a search is how you get invisible overfitting.

**Phase 2 exit criteria:** search objective exists and is separate from the band
gate; no metric is 100%-in-band on the corpus; duration is observable.

---

# Phase 3 — The generative core

Size: L — **this is where the composer actually arrives**

> **EXECUTED 2026-07-26.** All four sub-phases are done and measured. The exit
> criteria are met: a melody is generated end-to-end from corpus models with no
> hardcoded note tables (`scripts/melody_gen.py`, and a test asserts the source
> holds no literal pitch table), out-of-sample PPM IC improved (3.1: 3.235 →
> 2.478 bits), and the NCT constraint is active AND kept (85 of 85 strong-beat
> dissonances resolve, verified by re-running the analyser on the generator's
> output). Harmony samples real corpus loops (`scripts/harmony_gen.py`).
>
> Measurement contradicted the plan four more times here; see DECISIONS.md §10.
> Details below, then the original plan unedited.

### ✅ 3.1 — measured, and the corpus is 500x bigger than the plan assumed

The plan said "the 1,144-song historical corpus". `data/sheetsage/Hooktheory.json`
actually holds **26,175 entries / 23,833 alignable sections / 13,994 songs /
1.21M notes**, in beat-space with the publisher's own TRAIN/TEST/VALID splits —
so no tempo-map bug is even possible here.

`scripts/hooktheory_align.py` (new) converts it to the existing aligned-record
contract, so `train_ppm()` runs on it **unchanged**. The derivation is provably
lossless: reconstructing each pitch class from the derived (degree, inflection)
is exact on **174,823 / 174,823** notes.

**The gate, on a single fixed holdout** (the stored 3.0174 and the naive 2.5500
are on *different* holdouts and are not comparable):

| model | songs | notes | HT_TEST IC | QC_HOLD IC |
|---|---|---|---|---|
| A — the shipped QC corpus | 18 | 3,994 | 3.2352 | 3.0174 *(in-sample)* |
| B — 18 songs from Hooktheory (size control) | 18 | 1,107 | 3.1946 | 3.1336 |
| **C — all of Hooktheory TRAIN** | **11,298** | **984,148** | **2.4778** | **2.6511** |
| D — C + QC corpus upweighted ×20 | 11,316 | 1,064,028 | 2.4948 | 2.6542 |

A vs B is the control that matters: 18 songs score the same whichever corpus
they come from, so **the gain is corpus size, not corpus source**. And C beats
the shipped model on `QC_HOLD` — the contemporary target domain — *despite never
having seen those songs*, while A's number there is in-sample. Gate met on the
strongest available reading.

**Domain adaptation did not work.** Model D is ROADMAP 3.1's proposal
(upweight contemporary songs for "currency"). Repeating the QC corpus 20× made
held-out IC *slightly worse* on both holdouts. Adding ~80k notes of a narrow
distribution to ~984k perturbs the grammar without adding information the big
corpus lacks. Not adopted; the plan's clean division of labour ("big corpus
teaches syntax, small corpus sets contemporary style") is already achieved by
using the big corpus for PPM and the 30-song corpus for target bands.

**Pruning is better than free.** Dropping contexts seen fewer than 10 times
takes the model from **136.7 MB → 26.8 MB** *and improves* held-out IC by 0.030
bits (2.4778 → 2.4480), monotonically across thresholds 2/3/5/10 — the signature
of removing overfitting, not information. Once-seen order-4 contexts predict
their single continuation with near-certainty on no evidence, and PPM-C's escape
mechanism answers better. Available as `--prune-min-count`; **not** the default,
because at the 22-song corpus's scale a once-seen order-4 context is a
meaningful fraction of the evidence.

The 27 MB model is **not committed** — it is a build artifact, regenerable in
~26 s:

```bash
python scripts/hooktheory_align.py --out data/corpus_aligned_full.json
python scripts/ppm_surprisal.py --build --corpus data/corpus_aligned_full.json \
    --out data/ppm_model_full.json --prune-min-count 10
```

### ✅ 3.3 — the two missing rules, and 5 of 6 voice pairs were unpoliced

Both roadmap claims verified against the source before fixing. A grep for
"leading tone" / "seventh" / "resolve" over `voice_leading.py` returned **zero
hits**: the two most basic tendency-tone rules in tonal part-writing were absent
from a module that policed low-interval limits to the semitone.

Both are now defined from the **local prev→curr root relationship**, never a
global key — deliberately, because a leading tone is not "degree 7 of the song",
it is the major third of a chord functioning as a dominant. That makes secondary
dominants (V/vi → vi) work for free and adds no key argument to the public API.
The frustrated leading tone (falling to the fifth) is discouraged rather than
penalised in inner voices, since it avoids an incomplete triad; a sustained 7th
into a chord that still spells it is exempt, because resolution is deferred, not
failed.

The parallel-5th/8ve check read only `prev_s[-1] - prev_s[0]`, so in four-part
writing **5 of the 6 voice pairs were unpoliced** and the DP could pick
parallel-riddled inner parts at zero cost. Now checks every pair, weighted
outer > inner. It also gained a direction test: the old version flagged
*contrary* fifths, which are not an error — "parallel" requires same-sign motion.

13 new tests, **both verified by mutation** (restoring the outer-only check, and
removing the resolution rules, each make them fail).

### ✅ 3.2 — the generator, and five metrics that are now structural

`scripts/melody_gen.py`. Rhythm first, because `onset_density` and
`syncopation_index` are functions of onset *times* alone — no later pitch
decision can move them, so they are satisfied by **construction**: sample,
measure exactly as `hitmetrics` measures, keep only what is already in band.
`dur_cv`, `mean_legato_ratio` and `pct_staccato` come free the same way. **Five
of the 28 scored metrics are structural rather than searched** — 8/8 seeds in
band on the first draw, no melody-level rejection involved. A metric satisfied by
construction has no gradient left to game.

That claim is only worth something if the two implementations agree, so the tests
render generated rhythms to MIDI and diff the generator's arithmetic against
`hitmetrics` to 1e-9. It immediately caught a real one: `hitmetrics` divides by
`get_end_time()` — the end of the **last note**, not of the last bar — and the
generator was reading 0.019 notes/s high.

**The NCT inversion, and the part the plan did not say.** On a strong beat a note
must be a chord tone unless `resolution_options()` offers it a legal resolution —
and then the generator *commits*: the next onset is masked to the resolving
pitches. Checking only that a resolution *exists* is not enough. Measured: 45% of
generated non-chord tones came back `unresolved` before the commitment, 0% of
strong-beat ones after.

### ✅ 3.4 — the deviation engine, half-confirmed and half-refuted

`scripts/ic_profile.py`. Measured over 40 held-out phrases:

| the plan said | the corpus says |
|---|---|
| low mean IC with a pronounced peak | **confirmed** — baseline 2.11/2.40/3.20 bits (p25/50/75), peak a median 2.98× that |
| — | **the peak is INTERIOR in 95% of phrases**, median position 0.64. Unasked for, and the most reliable fact in the measurement |
| "exactly one spike per phrase" | **rejected** — median 2 spikes, exactly one in 20%, *zero* in 25%; peak dominance over the runner-up 0.288, so it leads a cluster |
| "placed at the phrase climax" | **rejected** — IC peak and highest pitch coincide 15% of the time against ~8% by chance |

The bands are measured at run time from whatever model is loaded, never pinned in
source: the same phrases baseline at 0.35 bits under a model trained on them and
2.40 under one that was not.

This also resolved 3.2's tension. Ranking candidates by objective *total* drives
phrase baseline IC below the corpus band on 9/13 phrases; ranking by profile cost
leaves it below on 4/12, at a third of the cost. Minimising surprisal chases the
**mode** of the corpus distribution; the bands describe its **spread**. A
two-sided target on a shape does not have that failure mode.

### ⚠️ Still open in Phase 3

* **The better model is measured, and NOT shipped — the reason changed from
  size to corpus mismatch. §13.21 (2026-08-06).** The size/IC sweep is done: at
  `min_count=200` the full-corpus model is 4.2 MB (twice the shipped file) and
  held-out IC is nearly flat across the whole prune range, so size was never the
  real barrier. The gap is **+0.9 bits, not 0.03** — the 22-song model is badly
  overfit as a predictor. But shipping it makes the MUSIC worse, measured: the
  full Hooktheory corpus is 4.4% chromatic where the 30 QC songs the bands and
  the A/B use are clean, so the better-IC model generates messier melodies
  (pitch-class count 8-10 vs the corpus's 6, wider range) and breaks band
  membership — `test_generate_best_lands_in_every_band` fails. The last clause
  below ("everything gets better for free") is FALSE: lower IC on the crowd-
  sourced dump is a different objective than matching clean pop. What 3.1 needs
  is a large CLEAN pop corpus, which this repo does not have. The 22-song model
  is kept. ~~Everything in 3.2/3.4 runs against `data/ppm_model.json` and will
  simply get better when it does.~~
* ~~Chord-loop sampling~~ — **done**, `scripts/harmony_gen.py`. Proposes from the
  QC corpus's own observed loops (the most common 4-bar major loop is
  **I–ii–vi–IV**, seen 11×) and selects with the Chordonomicon bigram prior;
  `melody_gen --chords corpus` is now the default. Swapping the placeholder for a
  real corpus loop costs neither a band nor the NCT guarantee, which is asserted.
  One bug worth recording: the prior's Roman numerals encode quality by CASE, and
  labelling corpus chords uppercase from their root degree alone scored every
  diatonic minor chord at the unseen-transition floor — 11–20 bits per transition
  that looked like data. Quality is now derived from the chord's own third.
* `subagents/workflows/wf_8cb5d2e2-315`'s integration contracts were never
  adversarially verified. Two of its findings turned out to be **wrong in
  practice**: `combine_sd_distributions()` is the right entry point, but for
  generation the correct move is to *condition* the linked viewpoints on the
  known chord and metrical tag, not to marginalise over them as
  `marginal_sd_distribution()` does.

The original plan follows, unedited.

### 3.1 Retrain PPM on the full corpus

Train on the 1,144-song historical corpus for **grammar** (how melodies move);
adapt with upweighted 2023–25 songs for **currency**. Standard domain adaptation.
Keep the 30-song corpus for target bands. Clean division of labour: big corpus
teaches syntax, small corpus sets contemporary style.

Gate: out-of-sample mean IC must improve vs the current 22-song model.
`corpus_baseline_stats()` (`ppm_surprisal.py:655`) already computes this.

### 3.2 Melody generation — rhythm-first, pitch-conditioned

**Rhythm first**, because both rhythm metrics are pitch-independent — you hit them
by construction rather than by search. Sample onsets from the metrical-position
histogram + `ioi_class` viewpoint, conditioned on target `onset_density` and
`syncopation_index`.

**Then pitch.** At each onset, sample scale degree from the PPM `sd_x_chordfn` and
`sd_x_metric` viewpoints (precisely what those linked viewpoints are for), then
apply **hard filters**:

- within target `pitch_range`, centred on a declared tessitura
- chord tone on strong beats — *unless* an NCT with a legal resolution available
- leap followed by step in the opposite direction (gap-fill)
- **distinct-leap budget**: `leap_anomaly_count`'s band (3–9) becomes a
  generation-time budget rather than a post-hoc score — the founding thesis
  enforced structurally

**Invert `nct_classify.py` into a constraint.** It currently classifies
passing/neighbour/suspension/appoggiatura/escape/anticipation after the fact. Run it
in *generate* mode: a non-chord tone is admissible only if a legal resolution exists
in the continuation set. **This is the highest-leverage single change in the plan** —
it is the "theory-first generation" the design doc promised and never wired up.

Fix the two theory errors while in that file: unaccented leap-in/step-out is folded
into `"appoggiatura"` (`nct_classify.py:280-288`) although appoggiatura is defined by
metric accent; and `"pedal"` (`:405-412`) is inferred from a single melodic note's
approach/departure.

### 3.3 Harmony

Sample chord loops from `chord_prior_2020s.json` / corpus loop n-grams conditioned on
section type; one surprise chord in the verse per the founding thesis; realize with
the `voice_leading.py` DP.

**Add the missing rules first:** there is currently **no leading-tone and no
chordal-7th resolution rule anywhere** in that module (grep for "leading tone":
zero hits), and the parallel-5th/8ve check (`voice_leading.py:357-366`) inspects
only outer voices, leaving inner-voice parallels unpoliced.

### 3.4 The deviation engine — the founding thesis, made executable

> reward = predictability × one calibrated deviation

With a trained PPM you can compute per-note information content directly. Express
the thesis as a **target IC profile**: low mean IC, with exactly one spike per
phrase-group placed at the phrase climax — then optimize the melody to match it.

This is the strongest idea in the project, it has never been implemented, and it is
also the best structural anti-Goodhart defence available: it constrains *where*
surprise may live, not merely how much.

**Phase 3 exit criteria:** a melody generated end-to-end from corpus models with no
hardcoded note tables; PPM out-of-sample IC improved; NCT constraint active.

---

# Phase 4 — Form and motif

Size: M — **this is what n-gram models cannot do, and where musical quality comes from**

> **EXECUTED 2026-07-27.** `scripts/form.py`, `scripts/motif.py`,
> `scripts/compose.py`; swing and pickup bars in `melody_gen.py`. Suite
> **532 → 634 passed, 2 skipped**. Both exit criteria are met on 12/12 seeds
> and are re-derived from the OUTPUT, never from the code path taken:
>
> | Criterion | Result |
> |---|---|
> | identical hooks across choruses | every literal-repeat slot note-identical to its statement; `hitmetrics.hook_metrics()` — which knows nothing about slots — finds ≥1 occurrence per literal-repeat slot |
> | measurable motivic relation between sections | verse A′ contour similarity 0.59–0.95 across seeds, 0 of 12 identical, >½ of cells carrying a `motif.relation()`-named transformation |
> | without hand-authoring | AST guard: no literal pitch/section table in `compose.py`, and no section label named outside `form.py` (one exception, `Bridge`, for the surprise-chord choice) |
>
> Reproduce: `python scripts/compose.py --seed 0`,
> `python scripts/form.py --measure`, `python scripts/motif.py --measure`.
>
> **Measurement contradicted the plan four more times; see DECISIONS.md §11.**
> The largest is 4.1's opening instruction, which cannot be carried out at
> all — details below, then the original plan unedited.
>
> ### ⚠️ 4.1 — the corpus cannot supply section sequences
>
> "Sample section sequences from corpus `.sections.json` statistics" assumes
> the sidecars record a form. They do not: **0 of 30 songs repeats any section
> label**, because Theorytab publishes one tab per *distinct* section, so a
> song with three choruses contributes one `Chorus` entry. The order is a
> canonical type ordering from the fetcher, not a playback order. The
> 26,175-entry SheetSage release has no section field at all.
>
> A grammar sampled from this data would emit forms whose chorus occurs once —
> contradicting the next clause of the same bullet and making the exit
> criterion unreachable by construction. So the pieces are separated and each
> is labelled, following `derive_targets.py`'s `LITERATURE_BANDS` pattern:
> **order and repeat counts are convention** (`FORM_TEMPLATES`); **section
> lengths, inventory rates, cadence landings, pickup and swing rates are
> corpus-measured**. `form.corpus_form_repeats()` keeps the claim re-runnable
> and starts failing if a future corpus carries real playback order.
>
> ### ✅ 4.2 — the algebra, and the two devices the plan's list omitted
>
> The plan's six transformations were measured before being implemented, over
> all 1,255 two-bar window pairs in the 84 QC sections. **Inversion,
> augmentation and diminution are 0.0%; retrograde is 0.0%.** What the corpus
> actually uses is literal repetition (42.6% of related pairs), *same rhythm
> with new pitches* (33.3% — **not in the plan's list**) and tail variation
> (21.6%). Diatonic transposition is 2.5%, and is kept because it is the one
> classical device with a non-zero section count. The absent four are absent
> **by measurement**: implementing one and never selecting it reads as
> capability and measures as nothing.
>
> Every implemented transformation **preserves the onsets**, so a developed
> section inherits its parent's in-band rhythm by construction and Phase 3.2's
> five structural metrics survive development. The cost is stated: 43% of the
> corpus's own tail variations *do* change the rhythm, so this implements the
> 57% case, and A/A′ similarity has a floor of 0.5 that `compose.py` reports
> around by surfacing the contour term separately.
>
> ### ✅ 4.3 — the cadence rule is a tendency, and its taxonomy is incomplete
>
> "Endings land on 1/3/5; half-cadences on 2/7" — measured over 131 major-key
> phrases, the tonic triad takes **67.2%**, so the direction is right and the
> certainty is not. The specific gap: **degree 6 takes 13.7%, more than degree
> 5's 11.5%, and appears in neither list.** That is the deceptive landing, and
> in verses it reaches 22.0%.
>
> Section type matters more than cadence type — Chorus 45.7% on 1 and 0.0% on
> 7; **Pre-Chorus 6.7% on 1 but 40.0% on 5**, the pre-chorus's textbook job
> falling out of a measurement not looking for it. Targeting is therefore
> conditioned on section type and taken from the corpus distribution. It moves
> generated landings from TVD 0.251 to **0.147** against the corpus.
>
> ### ✅ swing and pickup bars
>
> Both minority phenomena, both measured before being exposed. Swing: 10.7% of
> QC sections (2.4% of the Hooktheory release), so it is an option and not a
> default; implemented as a render-time warp because the symbolic layer must
> stay straight for `nct_classify` and `motif` to read it. Pickup: **13.1%** —
> *not* the 56% a naive "first note is not on beat 1" test gives, because 42.9%
> of sections merely enter late over a downbeat already sounding.
>
> ### ⏳ Still open in Phase 4
>
> * **Meter beyond 4/4 is still unimplemented**, and the plan's own reason
>   stands: `hitmetrics._LHL_W16` is a 4/4-only template, so a non-4/4 rhythm
>   cannot be generated to its band honestly. `sample_rhythm()` raises rather
>   than pretending. Scope check: 4/4 is **92.3%** of the 26,175-entry release,
>   3/4 is 4.7% and all compound meters together are 0.4% — so this buys less
>   than the plan implies, and 3/4 rather than 6/8 is the first meter worth
>   adding.
> * **No modulation and single-tonic** — untouched, as planned.
> * **A/A′ variation distance has no corpus target.** The corpus never stores
>   two statements of the same section, so "how different should A′ be" is
>   unmeasurable from this data — the same root cause as the form-sequence
>   problem. The generator's 0.59–0.95 contour similarity is reported, not
>   scored against a band, because inventing one would be fabricating the
>   statistic the corpus is missing.
>
> The original plan follows, unedited.

PPM produces locally-plausible, globally-aimless melodies. That failure mode is well
known and it is exactly what separates "generated" from "composed". An explicit
symbolic layer above the sampler is required:

- **4.1 Form grammar.** Sample section sequences from corpus `.sections.json`
  statistics. Phrase plan per section: 2/4-bar units in antecedent/consequent
  relation. Explicit repetition scheme — chorus hook identical every time
  ("familiar chorus loop"), verse as A/A′.
- **4.2 Motif transformation algebra.** Generate one seed cell, then develop it:
  diatonic transposition, inversion, retrograde-rhythm, augmentation/diminution,
  tail variation, sequence. Choose transformations to hit a target self-similarity.
  This is what makes `VERSE_B` *a variation of* `VERSE_A` rather than a second
  hand-written tune.
- **4.3 Cadential targeting.** Phrase endings land on 1/3/5 by cadence type;
  half-cadences on 2/7. Partially present in `compose_v8`'s cadential targeting —
  generalize it.

**Also fix here:** the generator is 4/4-only, single-tonic, no modulation, no pickup
bars, no swing — while `rhythm_analysis.py:37-60` already supports 6/8, 12/8,
compound meters and swing estimation. The analyzer is strictly more capable than the
thing it analyzes. Minimum: swing and pickup bars. Meter beyond 4/4 requires
generalizing the hardcoded `_LHL_W16` template (`hitmetrics.py:360`).

**Phase 4 exit criteria:** generated output shows measurable motivic relation between
sections and identical hooks across choruses, without hand-authoring.

---

# Phase 5 — Search

Size: M

> **EXECUTED 2026-08-02, on the second attempt.** `scripts/search.py`,
> `tests/test_search.py`. Suite **634 → 653 passed, 2 skipped**. Full analysis in
> DECISIONS.md §12, including §12.10 on how the first attempt failed this and
> what was changed. `compose.py`'s default path is deliberately still the Phase 4
> one; `search.py` is opt-in.
>
> | Exit criterion | Result |
> |---|---|
> | a candidate family generated unattended | **PASS** — 12 of 12, 0 rejected, 99–122 bpm × 2 harmony modes, one command |
> | held-out metrics do not degrade relative to optimized ones | **PASS** — objective 2.4029 → 2.2852 while `hook_onset_fraction` \|z\| goes 1.0212 → 1.0170 (flat) and `pct_repeated_notes` \|z\| 1.6753 → **1.4419** (better) |
>
> **Read the second row with the first attempt in view.** It failed, on
> `arch_score` (\|z\| 0.4496 → 1.0152), and `arch_score` was subsequently moved
> *into* the objective — which is how this kind of failure normally gets buried
> rather than fixed. Two things say it was not: the canaries that were *not*
> moved stayed clean (the row above), and the beam's own `arch_score` improved
> 1.0152 → 0.7627, with the sign of the effect reversing at the section unit
> (1.19× an unselected draw, i.e. degrading, → 0.79×, i.e. improving). A relabel
> would have left the number where it was. The full argument, and the reason a
> per-phrase *band* would have been a trap while a per-phrase *distribution*
> target is not, is DECISIONS.md §12.10.
>
> **Three residuals remain and none is fixed.** The beam's 2% objective win is
> **a fact about the default form, not about the beam**: on the 4-section
> `short` template it is measurably *worse* than the matched control (2.4914
> against 2.4414 at 4 seeds), mechanism unexplained — DECISIONS.md §12.12. The
> beam also still lags the matched
> control on `arch_score` — 1.36× on \|z\| at the song unit, and 6 of 24 sections
> outside the band against the control's 0 of 24, which are the same residual
> seen twice: the control can select directly on `arch_score` across 12
> whole-section draws and a beam that has committed phrase 1 cannot. And the
> held-out corpus log-likelihood still drifts the wrong way (−0.3255 → −0.4934)
> — the output is more predictable than real songs, which the exit criterion
> never covered.
>
> A third was reported here and was **wrong**: "the beam now averages 0.250
> metrics out of band where it averaged 0.000" is an artefact of `arch_score`
> entering `OPTIMIZED`, where it had previously been held out and therefore
> uncounted. The music improved across the same change. DECISIONS.md §12.11.
>
> Reproduce: `python scripts/search.py --measure-overfit 8`,
> `python scripts/search.py --family 12`.
>
> **This is the instrumentation working, not the instrumentation failing.** The
> plan below asked for held-out reporting "from day one so overfitting is
> visible immediately rather than in six months". It took one run, and what it
> caught was this phase's own design.
>
> ### The headline
>
> **At an equal draw budget, phrase-by-phrase beam search buys almost nothing
> over whole-section rejection sampling on this objective, and what little it
> buys it takes out of a metric it cannot see.** One canary degrades materially,
> one is flat, one improves slightly; held-out corpus log-likelihood moves to
> −0.55, i.e. the beam's output is *more* predictable than the corpus is.
>
> The mechanism is structural rather than a tuning error: `arch_score` is a
> per-**phrase** shape, and a beam commits phrase 1 before it has seen phrases
> 2–4, where whole-section rejection can trade a weak phrase against a strong
> one. Greedy commitment is the whole idea of a beam. Removing selection
> entirely (width 1, one proposal) puts `arch_score` \|z\| back to 1.3062 —
> identical to an unselected single draw — so **selection is the cause**, and the
> phrase-chaining seam contributes nothing.
>
> ### Measurement contradicted the plan five more times; see DECISIONS.md §12
>
> * **The first A/B was confounded by its own control.** The obvious Phase 4 arm
>   (`melody_gen.generate_best`) ranks against the *full* `SECTION_TARGETS`, so
>   it optimises two of the three canaries. Run that way it reported a 3.4×
>   regression; matched, it is 2.3×. ~40% of the apparent effect was the
>   experiment.
> * **"Scored by the Phase-2 objective" cannot be taken literally per slot.**
>   Three section bands are *extensive* statistics that accumulate with length,
>   so a prefix is charged for being short — `arch_score` alone contributes 0.700
>   of hinge cost at slot 1 against 0.056 at slot 4. Restricting the per-slot
>   hinge to the intensive metrics removes 71% of the confound, and normalising
>   cannot fix it (`r(len, total)` = −0.265 while the sd collapses 65×).
> * **The shipped scorer faked four zeros** and the objective scored them: one
>   placeholder was 71% of a fragment's whole objective total. Fixed in
>   `hitmetrics.py`; nothing changes at full length.
> * **A latent bug in the prefix seam.** `phrase_prev` leaked across phrase
>   rests on 33 of 33 measured seeds, letting a dissonance be prepared over a gap
>   `nct_classify` refuses to look across. Fixed in `melody_gen.py`; a width-1
>   beam is now byte-identical to an un-split call.
> * **"Corpus log-likelihood" was not available as a third number.**
>   `data/ppm_model.json` is trained on all 84 QC sections including the
>   held-out 19 — it shows *no* generalisation gap (0.5841 holdout vs 0.6518
>   train) — so the objective's PPM term is in-sample. Reporting it back would
>   restate the objective. The instrument now uses 5 disjoint fold models, and
>   states plainly that even those correlate r = +0.93 with the term the search
>   optimises, so a flat held-out log-likelihood is *not* evidence against gaming.
>
> ### ⏳ Still open in Phase 5
>
> * **The beam does not yet earn its place.** It ships because it emits the
>   family, holds the hook identical by construction, and is the only path to
>   note-level refinement — not because it composes better. Nothing here
>   licenses putting a beam-searched track forward as better than a
>   rejection-sampled one.
> * **Note-level local refinement is not implemented.** The hook-locking half of
>   that clause is satisfied by construction (the beam runs at the material
>   level, so there is no stage that could unlock it), but the refinement itself
>   is absent.
> * ~~**The family's diversity guard has never fired.**~~ **Measured and
>   resolved** — see DECISIONS.md §12.9. It still has not fired on real output
>   (0 of 91 independently seeded hook pairs) and under the current design it
>   arguably cannot, so it is now exercised directly by a test that feeds it a
>   duplicate and one that collapses the threshold to prove the branch is
>   reachable. The threshold itself was renamed and re-derived: distinct hooks
>   run 0.303–0.535 and a duplicate scores 1.000, so it is a **duplicate
>   detector**, not the diversity floor its old name claimed.
> * **No human has heard any of it.** Phase 6.
>
> The original plan follows, unedited.

- Generate K candidates per phrase slot.
- **Beam search** over phrase-by-phrase decisions, scored by the Phase-2 objective,
  hard constraints as filters.
- Final note-level local refinement **with the hook locked** (it must stay identical
  across choruses).
- Emit a **candidate family** (12–18 across tempo/hook/harmony space), not one
  winner — already the stated vision, and the right shape for the ear gate.

**Overfitting instrumentation from day one:** every run reports optimized-metric
score, held-out-metric score, and corpus log-likelihood. If held-out degrades while
optimized improves, the search is gaming — visible immediately rather than in six
months.

**Phase 5 exit criteria:** a candidate family generated unattended; held-out metrics
do not degrade relative to optimized ones.

---

# Phase 6 — Validation that is not circular

Size: S per pass, but runs continuously from Phase 0

- **6.1 Holdout coverage replaces composite score as the headline number.**
  ✅ **DONE 2026-08-02.** `python scripts/validate_holdout.py --headline` is the
  number, and it is now the first section of the README:
  **coverage 58% against the 60% a [p20,p80] band claims, calibration error 12
  points**, over 13 corpus-grounded metrics (55% of scored weight) against 147
  out-of-sample 2016-2020 songs.

  Two corrections found while doing it. **The holdout is 147 songs, not the 226
  this line claimed** — `data/sheetsage/midis_2016_2020` has 147 and always did.
  And **the stored scoring was stale**: `reports/era2016_2020_persong.json` was
  scored in July with a hitmetrics that predated `dur_cv`, `mean_legato_ratio`,
  `pct_staccato`, `mono_overlap_share` and `hook_onset_fraction`, so validating
  against it silently summarised 9 metrics and called the result a headline. The
  holdout is re-scored with the current scorer and committed as
  `reports/holdout_2016_2020_persong.json` so the number reproduces from a clean
  clone — the MIDIs themselves are gitignored.

  Worst-calibrated band: `tempo_bpm` at **27%** — `(99, 122)` holds barely a
  quarter of real 2016-2020 chart songs. A test pins that it is the *only* band
  more than 25 points off nominal, because the aggregate alone is a guard that
  barely fires: mutation-checked, breaking one band entirely moves mean coverage
  only 0.577 → 0.541.

  Original plan, unedited: Composite 1.000 is a circular artifact. Report
  coverage / calibration error against the 226-song holdout instead.
- **6.2 The ear check finally happens.** ✅ **DONE 2026-08-02 for 6 of 30 songs.**
  `scripts/ear_check.py` builds the clips and the sheet; verdict recorded in
  `data/qc_report.md`. The six lowest-confidence transcriptions came back *"pretty
  right, no obvious systematic transcription errors"* — which retires the worst
  version of the risk (a systematic failure would have surfaced first in exactly
  those six) without retiring the risk: one listener, one pass, one section per
  song, not a note-level audit, and **24 songs still unheard**. The corpus is
  better supported than it was and is still not verified; a regression test keeps
  `UNVERIFIED BY EAR` in the report because it remains true of the remainder.
  Original plan, unedited: make it small enough to actually run — **6 songs ×
  30 seconds, one sitting** — starting with `Golden` (47% off-grid note durations
  — a real rhythm-reading smell). Until this happens the corpus is provisional
  regardless of how many gates pass: every automated gate cross-checks
  Hooktheory's published stats against a transcription derived from the same
  crowd source, so agreement there is **not** independent evidence about the
  recording. `qc_theorytab.py:809-816` says this itself.
- **6.3 Listening protocol for generated output.** ✅ **RUN 2026-08-02: 6 of 6,
  p = 0.016 — the generated material is distinguishable, and five of six reasons
  given were HARMONY.** Not one cited melody. Full analysis in DECISIONS.md §13;
  the short version is that the generator emitted **triads only** while 35.7% of
  real corpus chord events are sevenths or extensions, and excluded 17.8% of the
  chord prior's mass as non-diatonic (an overestimate — see §13.4) — while both harmony metrics
  (`mean_chord_surprise`, `n_unique_chords`) sit in band on the 147-song
  holdout, because neither can see chord *quality*. The next generative work
  belongs in `harmony_gen.py`, not in melody.

  **ROUND 4 cut 2026-08-06 at 8 pairs, and for the first time a tell was caught
  before the listener.** No perfect separation across the fixed 21 statistics
  (rounds 1-2 had five each), but a build-time adversarial sweep found — and
  inline recompute confirmed — two the audit does not compute: the melody drops
  out for 3-4.7s mid-clip (a phrase-start bar handed to the wrong phrase, fixed
  in §13.17: clip max-gap 3.07-4.70s → 1.11-1.67s, corpus median), and chord
  voicings scatter their adjacent-voice intervals where the corpus stacks thirds
  (§13.16 task 2, still open). Both are now build-time statistics in
  `tell_audit` (`melody_max_gap_s`, `melody_sounding_frac`,
  `chord_adj_spacing_mean/distinct`). A round 5 waits on the voicing fix.
  DECISIONS §13.16, §13.17.

  **ROUND 5 (2026-08-06) SCORED 6/6, HARMONY THE TELL EVERY TIME → block
  chords.** The melody-gap fix (§13.17) closed `melody_max_gap_s`; the voicing
  spread fell below the flag line via `W_CLOSE`. But the listener still picked
  the real song 6/6 and wrote "harmony" beside every one. The residual was the
  voice-leading DP itself — its inversions and smooth inner parts read as
  not-a-real-song. Instruction: return to block chords, no voice leading.
  `harmony_gen._block_pitches` now voices root-position stacked thirds (default
  in `compose.render`), which closes BOTH the voicing-spread tell (100% thirds,
  distinct-count 2 vs corpus 2-3) AND §13.6's chord-top-under-melody tell (chord
  top +3..+14 vs the melody, was -4..+2). The DP stays in the module, off by
  default. §13.18 (the fork), §13.19 (the resolution). Round 6 verifies.

  **First piece done 2026-08-02: sevenths.** `harmony_gen` samples chord quality
  conditioned on degree (ii 49.3%, vii 5.2% — a 9.5x spread a pooled rate would
  erase) and emits them at **28.8%** against the corpus's 30.3%. The whole stack
  below the sampler was already capable: `chord_pc_factors` has always returned
  four factors for a seventh and `voice_progression` has always voiced them —
  only a `TRIAD` constant stood in the way. **It has no metric evidence and
  cannot have any** (composite 0.9912 → 0.9899, `n_unique_chords` unchanged to
  four decimals), which is §13's finding reproducing; it is unverified until a
  second blind A/B runs. DECISIONS.md §13.1. `python scripts/listen_ab.py --build --audio` cuts six blind
  pairs (one generated hook against one real chorus each) and
  `--score A B ...` grades them against an exact binomial.

  **Round 2 ran 2026-08-03: 4 of 4, p = 0.062.** Perfect, and still short of
  significance — the floor at n=4 is 0.5⁴, so the sheet is too short to prove
  what the listener showed. The result is in the reasons: three of four were
  *recognition* of the real song, none were harmony, where round 1 was five of
  six harmony. Recognition is a discriminator that would beat a perfect
  generator, so the harness needs corpus clips the listener cannot name before
  round 3 means anything. DECISIONS.md §13.2.

  **Second piece done 2026-08-03: harmonic rhythm.** 12.7% of corpus bars carry
  more than one chord, and `corpus_loops()` had been dropping **15.0% of chord
  events** through a `setdefault` while its docstring claimed to filter those
  bars out. Modelled two-level — P(section splits) then P(bar splits | splitting
  section) — because the pooled per-bar model is rejected at **p = 0.0001** (20
  split-free sections observed, 10.1 expected). Rearticulation gets its own rate
  (17.4%) because the bigram prior gives self-transitions 1.3%, p = 1.4e-07.
  Emitted 11.9% against 12.7%.

  Replacing `loop[bar % len(loop)]` with a time-indexed schedule exposed a
  **shipped** bug: the pickup rotation reached the melody's `chord_at` and never
  the voicing, so on **9 of 36 sections (25%), 114 of 114 bars (100%)** the
  melody was written against a different chord from the one playing. Both
  readers now consume a recorded `harmonyOffset`. DECISIONS.md §13.3.

  **Third piece done 2026-08-03: mode mixture.** `bIII`, `bVI`, `bVII` and `iv`
  are emitted at **2.7%** against the corpus's 2.70% — measured mode-correctly
  on major sections, NOT from the prior's 17.8%, which pools minor-key songs
  where those degrees are diatonic. Secondary dominants stay excluded on
  purpose: the renderer does not tonicize, so `V/V` and a plain `ii` are the
  same three pitches, and emitting one would move the chord-prior score without
  changing a note. Sizing the corpus filter also found that **rests block +8
  sections against borrowed's +1 and applied's +2** — the dominant exclusion is
  a bar with no chord, not a degree. DECISIONS.md §13.4.

  **Fourth piece done 2026-08-04: edge rests, and a limitation bigger than any
  of them.** Every chord rest in the corpus is a section's first event or its
  last — harmony entering a bar late or dropping out at the end, never a hole
  mid-loop. Trimming those edges (re-basing the bar grid ONLY for sections
  actually trimmed; doing it unconditionally cost a loop while gaining sections)
  took usable sections **30 → 38**, windows **36 → 54**, distinct loops
  **14 → 17**, losing none. It also showed only 27 sections yield a window at
  all, from **six songs, one of them 44% of the population**. That is a
  plausible source of the "recognisable style" remark in round 1. A test pins the
  current diversity so it cannot silently narrow. DECISIONS.md §13.5.

  ⚠️ **"Not fixable in code — it needs more qc-passed corpus" was wrong.**
  §13.15 found the same function discarding every window containing a chord held
  across a barline (**32 of 86, 37%**), because the bar a chord is held into has
  no `per_bar` entry and `if all(win)` read that as a hole. Carrying held chords
  forward: windows **54 → 86**, loops **17 → 32**, songs **6 → 9**, top song
  **44% → 28%**. More corpus is still the larger remedy; it was not the only one,
  and the diversity-pinning test's floors had to be raised with it — left at 54
  and 17 they would have passed against a silently reverted vocabulary.

  Building it found three ways the test would have measured rendering instead of
  music, each enough to score 6/6 without hearing anything: the two sides shipped
  **different instruments** (corpus voice+piano against generated synth
  lead+strings); **1 of 6 generated clips had no harmony at all**, because
  `compose.render` selects notes by absolute bar and `_hook_records` returns
  section-local ones; and **file sizes separated perfectly** (real 356–373 KB,
  generated 210–306 KB) because a 14-bar chorus at 122 BPM is shorter than a
  30 s corpus clip. All three are now normalised away and guarded by tests.

  **A fourth was found afterwards, and both scored rounds are retrospectively
  uninterpretable because of it.** `compose.render(..., tonic_midi=60)` puts
  every generated song in C with a tonic-relative melody window, so generated
  melody cannot leave MIDI 50–67 by construction, while the corpus is in its
  original keys (10 distinct tonics, medians 57–78). Measured on the round-2
  kit: **five statistics separated the sides with no overlap** — melody top,
  chord top, chord bottom, melody median, melody bottom. "Pick the
  higher-sounding one" scores 6/6 deaf. Both sides are now transposed to a
  common melody median, semitone-exact (octave-quantising was measured and
  leaves chord-top separating perfectly).

  The fix that matters is not the transposition but **`tell_audit()`, which now
  runs at build time** and prints any cheap statistic that separates the sides
  with no overlap. Four tells found by hand, one per round, each after the
  listener had already scored, is one recurring failure and not four blunders.
  It checks the statistics someone thought to write down and cannot prove a kit
  is clean. `--obscure` clips a non-hook section on both sides, since three of
  four round-2 reasons were song recognition. DECISIONS.md §13.6.

  Two tells survive transposition and are reported rather than erased, because
  they are the generator's behaviour: chord top sits **below** the melody median
  where real arrangements put it at or above (6/6), and the **shortest generated
  note is under the corpus floor in every clip** — no note in the 6582-note
  corpus is below 0.094 s and the generator clamps to `hitmetrics`' 0.06 s
  pass/fail threshold. §13.7.

  **Fifth piece done 2026-08-05: the write floor, and the eight mutation claims
  §13.8 left unverified.** `WRITE_DURATION_FLOOR_S = 0.0938` is the corpus p0
  over all 6582 QC melody notes, separate from the metric's 0.06 threshold; the
  shortest generated note moves 0.0606 → 0.0934 and **all four articulation
  bands stay 12/12**. The predicted interaction with `pct_staccato` and
  `mean_legato_ratio` did not happen. The cost landed in the search instead: a
  fully in-band candidate is now rarer, so two tests running at *half or a third
  of the shipped `attempts` default* stopped clearing the band gate. Both now
  run at 24. §13.10.

  Of the eight recorded `Mutation-checked:` claims, **six hold and two were
  guards that could not fail**. `sample_qualities`' per-degree conditioning —
  §13.1's headline — had no guard at all; the named test only exercises the
  profile, and a pooled sampler left all 38 harmony tests green. And
  `test_chained_phrases_reproduce_an_unsplit_call` ran `range(4)` when none of
  the first four seeds can see the bug it guards. Fixing the second produced the
  session's most transferable finding: the five-seed list written to fix it was
  **emptied of all discriminating power by the write floor in the same session**,
  because the pre-floor and post-floor divergent seed sets are disjoint. A pinned
  seed list is a guard with a shelf life — now guardrail 7b. §13.9.

  **Round 3 is cut and is the first kit to pass its own audit** — 6 pairs,
  obscure sections both sides, 17 statistics checked, **0 separating with no
  overlap** against 0.04 expected false alarms. The audit caught the first
  build's tell before any listening: `_trim` was still clipping boundary notes
  to `hitmetrics`' 0.06 s, manufacturing a 0.08 s note neither side plays — the
  §13.7 conflation surviving one layer up in the harness. The sheet now carries
  the audit verdict, because that is what survives into the post-mortem. §13.11.

  **The shortest-note tell survives in weakened form, and the cause is
  quantisation, not the floor.** Measured over 4230 generated notes against the
  corpus's 6582: KS = 0.294 peaking at 0.139 s, with 34.9% of generated notes
  under 0.15 s against the corpus's 10.6%. Generated p5 = p10 = p25 = 0.1364 and
  p50 = p75 = 0.2727 — the generator lands on a handful of grid values where the
  corpus is continuous, so **its per-clip minimum is a constant while the
  corpus's is a draw**. No choice of floor fixes that; it is a change to how
  durations are drawn. §13.12.

  Three residuals closed: `arch_score`'s free 0.0 is **not** the same fact as
  the arch_score dropouts (the unscorable path fired 0 times in 16 seeds; the
  failing seeds carry a genuinely computed -0.5); the `prefix_ends_phrase` rule
  now has a deterministic mechanism-level guard (0 of 60 seeds divergent shipped
  against 25 of 60 reverted); and the voice-leading mutation claim holds but its
  phrasing is too broad — `test_voice_leading_resolution.py` does 100% of the
  killing while the other two files are blind to both mutations. §13.13.

  **⚠️ ROUND 3'S LISTENER REPORT, BEFORE SCORING: "there isn't any harmonic
  rhythm to the generated songs."** Confirmed and localised. **4 of 6 generated
  clips have exactly one chord interval — 4.0 beats**, one chord per bar on the
  downbeat for the whole clip. The generator's intervals are clean subdivisions
  (0.5, 1.0, 1.5, 2.0, 3.0, 4.0); the corpus clips carry **1.75, 2.25, 2.5, 3.5**
  — anticipations, the chord arriving before the beat it belongs to.

  It is structural. `chord_schedule` partitions each bar independently
  (`ends = onsets[1:] + [beats_per_bar]` inside `for bar in range(n_bars)`), so
  a chord can never cross a barline nor exceed 4 beats. Measured over all 1408
  corpus chord events: **15.2% of onsets are off the integer beat grid** (13 of
  30 songs) and **18.1% sound across a barline** (17 of 30 songs), with only
  34.7% exactly one bar long. The generator can emit none of it.

  **§13.3 measured and matched the RATE of bar-splitting and never modelled
  PLACEMENT** — the third Goodhart instance of the session, after the write
  floor sitting on the metric threshold and the quantised durations. `tell_audit`
  missed it too: it counts chord onsets and never looks at their spacing. Fixing
  it needs a corpus-measured joint distribution over (onset position, duration),
  a `chord_schedule` that drops the per-bar partition, and a `chord_at_for_loop`
  reader that survives a bar with no event of its own. §13.14.

  ✅ **FIXED, AND THE DIAGNOSIS ABOVE WAS HALF WRONG. §13.15.** Re-measured on
  the population the generator is actually fitted to — `corpus_aligned.json`,
  qc-passed major 4/4, which is what `corpus_loops` and `corpus_harmonic_rhythm`
  read — rather than all 30 songs' `*.chords.json`. Off-grid onsets are 12.7%
  there and `sample_harmonic_rhythm` **already emits them**; that half of the
  prediction was implemented. The row §13.14 never looked at: **51 of 306 events
  (16.7%) last two full bars as one sounding event, and the generator emits
  zero.** Every generated bar therefore begins with a chord attack, without
  exception — that is what "no harmonic rhythm" is.

  **The root cause is in the training data, one level above `chord_schedule`.**
  `corpus_loops` keys `per_bar` by the bar a chord STARTS in, so a held chord
  leaves the next bar empty and `if all(win)` discards the whole window:
  **32 of 86 usable 4-bar windows, 37%, thrown away, every one for containing a
  held chord.** The generator was faithfully reproducing a vocabulary filtered
  to windows where the chord changes on every downbeat. Same shape as §13.5's
  silent chord drop, one level over.

  Three changes, and the second is what makes the first work: `corpus_loops`
  carries held chords forward (17 → 32 loops, 6 → 9 songs, top song 44% → 28%);
  `loop_score` collapses adjacent repeats because **the prior is event-level and
  the loop is bar-level** — uncollapsed, `min(meanBits)` rejects every held loop
  on sight and change one is inert; `chord_schedule` merges a repeated bar into
  one held event at the measured **51/62 = 82.3%**, capped at two bars because
  the corpus has nothing longer. Generated intervals now track the corpus
  (4.0 beats 53.8% vs 54.6%, 8.0 beats 14.8% vs 16.7%), holds 21.5% vs 23.4%,
  with no constant fitted to close either gap. `tell_audit` gained the statistic
  it missed — `chord_ioi_*`, the spacing of chord onsets rather than their count.
  **§13.5 is corrected**: it said the remedy was more corpus "not a change here",
  and a third of the population was being discarded by that very function.

  Original plan, unedited: Blind A/B of candidates against corpus songs on a
  fixed scale. The only Goodhart defence that does not itself depend on a
  metric.
- **6.4 The real dependent variable.** Already named in the README: 15-second
  hook-clip retention / skip rate as paid social. Replaces chart-proxy calibration
  with attention. Keep on the roadmap.

---

# Phase 7 — The app becomes a player, not a second engine

Size: M — parallelizable with Phases 3–5

The largest bloat item: **204 hand-ported JS functions duplicating Python**, of which
**6 have live parity tests**. `verify_app_parity.py` compares one frozen export, so
if JS drifts and Python does not, it still passes. `tests/jsengine.py:45` defines
`BUILT` and never references it — no test ever executes the shipped file.

> **Partly addressed in Phase 1.** Two of the four complaints above are fixed:
> the app is no longer pinned to `targets_v7` (it reads the canonical
> `targets.py`, which is a literal dict the existing ast path parses natively),
> and CI now rebuilds the app and asserts a clean diff, so a hand-edit to the
> generated HTML or an un-rebuilt constant change fails the build. Making that
> guard work first required replacing the payload's `built_at:
> date.today()` — which changed the generated file daily regardless of inputs —
> with a `built_digest` sha256 over every injected input plus the template.
>
> **Still open, and still the real problem:** ~150 hand-ported JS functions with
> parity coverage on 6 of them, and one frozen-export golden check. The
> recommendation below stands.

**Recommendation: delete the JS scorer entirely.** Python generates candidates →
exports JSON → the app renders piano roll, plays audio, and displays **precomputed**
numbers. Removes ~150 functions, ends the parity problem permanently, keeps what is
genuinely good: the Web Audio chain and the UI.

Audio fixes while there:
- **No true limiter after the compressor** — a 6ms-attack 4:1 comp does not prevent
  overs when kick + snare + pad stack + lead land together; the browser hard-clamps.
- **Lead sub-oscillator (freq/2) overlaps the kick's 45–120Hz sweep with no ducking.**
- **DOM-XSS**: MIDI-import track names go unescaped into `innerHTML`
  (`hit-lab.template.html:3685`, `:3991`, `:4018`). Low impact — local `file://`, no
  cookies, no network — but the app already has a `_theoryEsc` helper used 9×
  elsewhere. Inconsistency, not ignorance.

---

## Delete list

All recoverable from git history.

| Item | Why | Status |
|---|---|---|
| `archive/` (13 files) | frozen artifacts, in history | ✅ done |
| `targets_v3/v5/v6/v7` | imported by nothing | ✅ done |
| `targets_v8`, `_dispersion`, `_dynamics`, `v9`, `v10` | collapse into `targets.py` | ✅ done |
| `data/full40_clean.json` | contaminated 40-song corpus; referenced by 0 files | ✅ done |
| `data/track_v5/v6/v7_score.txt`, `track_v7_voiced_test.mid` | orphaned artifacts | ✅ done |
| `START_HERE.md`, `HANDOFF_PARALLEL_AUDIT.md` | superseded by this file + `DECISIONS.md` | ✅ done |
| `reports/targets_v5–v8_diff.md` | durable findings folded into `DECISIONS.md` | ✅ done |
| `compose_v8.py`, `compose_v9.py` | become `compose/` | ⏳ Phase 3 |
| `data/track_v3/v7/v8/v9.mid` | keep one reference render | ⏳ **not done — see below** |
| App JS scorer (~150 fns) | Phase 7 | ⏳ Phase 7 |
| 2 stale worktrees | zero unique commits vs main | ⏳ never green-lit |

**On the track MIDIs:** these were *not* collapsed to one render, because
`data/track_v8.mid` turned out to be load-bearing — it is the reference riff
for **22 files** across the theory-analysis layer (`quirk_profile`,
`riff_lift`, `reduction`, `schema_mine`, `rhythm_analysis`,
`verify_theory_parity`, 11 test modules, the CI workflow and the app
template). `track_v7.mid` is the voice-leading acceptance gate's input and
`track_v9.mid` is the canonical output. Only `track_v3.mid` is a genuine
orphan (comment mentions only). Collapse these in Phase 3, when `compose/`
lands and there is a single generated reference render to point everything at.

## Test-suite repairs (folded into Phase 1) — ✅ mostly done

- ✅ **`tests/test_voice_leading.py` defined zero pytest functions** — only
  `main()` under `if __name__ == "__main__"`. It is the acceptance gate for
  `voice_leading.py`'s core invariant and it **silently never ran**. Now 8 real
  tests. Converting it surfaced a second defect the audit had not caught: the
  before/after voice-leading QUALITY comparison was computed and only
  *printed*, never asserted — and identity preservation alone is satisfiable by
  doing nothing, so the gate could have passed on a no-op. Now asserted, with
  real margin (mean voice movement 2.93 → 1.71, retention 66.7% → 100%).
- ✅ **CI dependency pinning** (was fully unpinned).
- ✅ **Generated-app staleness guard** in CI (see Phase 7 note).
- ⏳ **Still open: a CI assertion that collected-test count never drops.** This
  is the guard that would have caught the zero-test file in the first place,
  and it is the one repair not yet made.
- `build_app.py` and `targets_v10.py` have zero coverage; CI never runs
  `build_app.py` — which is how the v7 pinning survived.
- CI installs are unpinned (`pip install pretty_midi mido numpy pytest`).
- `reports/test_coverage.md` is stale (references a `hihat_regularity` xfail that is
  now fixed).

---

## Sequencing

```
Phase 0 ──▶ Phase 1 ──▶ Phase 2 ──┬──▶ Phase 3 ──▶ Phase 4 ──▶ Phase 5
(blocking)  (before      (fitness) │    (generate)   (form)      (search)
            new code)              │
                                   └──▶ Phase 7 (app — parallel)

Phase 6 (validation) runs continuously from Phase 0 onward.
```

Phases 0–2 are not optional prerequisites. They are the difference between a search
that finds music and one that finds exploits.

---

## Open judgment calls — need a human decision

1. **Deleting the JS scorer** (Phase 7). Irreversible in spirit even if git-recoverable;
   it is a lot of real work. Recommended, but it is a call.
2. **Dropping vs. redefining `chromatic_chord_share`** and the other unfalsifiable
   metrics (2.3). Redefinition changes what the project claims to measure.
3. **`tests/fixtures/app_export_track_v8.json` is a stale pre-fix export.** Still
   passes parity via quality-based tolerance but no longer reflects app output.
   Swapping a golden fixture is a human call; moot if Phase 7 lands.
4. **Whether the 1,144-song historical corpus should ever feed target bands**, or
   only the PPM grammar. This roadmap assumes grammar-only (it is 1958–2022, not
   Gen-Z-current). Pooling it with Hooktheory entries would need a lower evidence
   tier, not silent merging.

---

## Honest assessment

Phases 0–2 and 7 are well-understood engineering; high confidence in both the
estimates and the outcomes.

Phases 3–5 are a research problem with a known failure mode. Corpus-statistical
melody generation reliably produces output that is locally idiomatic and globally
forgettable, and no amount of metric satisfaction fixes that. The mitigations here
are real — PPM co-objective, hard theory constraints, explicit form layer, IC-profile
deviation targeting — and are substantially better than most attempts at this. But
**plan for the first generated candidates to be plausible and boring**, and for
Phase 4 to be where musical quality actually comes from. Over-invest there.

The encouraging part: the founding thesis — *predictability × one calibrated
deviation* — is unusually well matched to the tools already built. An
information-content profile is exactly the right formalization of that idea, and
there is a working IC model in the repo. That is the piece to build first once
Phase 0–2 clears.

---

# Appendix — verification snippets

Run from the repo root. `.venv/bin/python` or system `python3` both work.

> **These snippets are the PRE-PHASE-0 baseline (2026-07-25) and several no longer
> run.** Phase 1.1 collapsed `targets_v3`–`v10` into the generated `targets.py`, so
> every `--targets targets_v10` below now raises `ModuleNotFoundError`, and the
> suite counts are three phases stale. They are kept because they are the evidence
> for what Phase 0 found, not because they are current checks — the current ones
> live in `README.md`'s Quickstart, which is re-verified against the scripts on
> every doc-sync commit. A document that warns against inherited claims that
> silently stopped being true should say when its own did.

**A1 — baseline: suite and documented scores** *(as of 2026-07-25; both lines are
now stale — the suite is `722 passed, 2 skipped` and the `--targets` module is gone)*
```bash
.venv/bin/python -m pytest tests/ -q                  # then: 319 passed, 1 skipped
.venv/bin/python scripts/hitmetrics.py data/track_v9.mid --targets targets_v10 | tail -3
# then: COMPOSITE 0.922, NOT the 0.960 claimed in START_HERE/README
```

**A2 — the phantom drum bug (Phase 0.1)**
```bash
.venv/bin/python -c "
import sys,glob,os; sys.path.insert(0,'scripts')
import hitmetrics, targets_v10, statistics as st
hitmetrics.TARGETS=targets_v10.TARGETS
W=hitmetrics.WEIGHTS; D=['kicks_per_bar','snare_backbeat_score','hihat_regularity','drum_syncopation_index']
f=lambda s: sum(W[k]*s[k] for k in s)/sum(W[k] for k in s)
rows=[]
for p in sorted(glob.glob('data/validated_midis/*.mid')):
    r=hitmetrics.analyze(p); s=dict(r['scores'])
    for k in D: s.pop(k,None)
    rows.append((f(s), r['composite_score']))
demo=hitmetrics.analyze('data/track_v9.mid')['composite_score']
print('median  as-shipped %.3f -> corrected %.3f' % (st.median([r[1] for r in rows]), st.median([r[0] for r in rows])))
print('real hits beating demo (%.3f): %d/30 -> %d/30' % (demo, sum(1 for r in rows if r[1]>demo), sum(1 for r in rows if r[0]>demo)))"
```

**A3 — the tempo-map regression (Phase 0.2)**
```bash
.venv/bin/python -c "
import sys; sys.path.insert(0,'scripts')
import pretty_midi, hitmetrics, targets_v10, os
f='data/validated_midis/miley-cyrus__flowers.mid'
pm=pretty_midi.PrettyMIDI(f)
print('source tempo:', pm.get_tempo_changes()[1][0])
t=targets_v10.slice_midi_to_tempfile(pm, *hitmetrics.load_section_labels(f)[0][:2])
print('slice tempo :', pretty_midi.PrettyMIDI(t).get_tempo_changes()[1][0], '  <- forced 120')
print('full-song syncopation:', round(hitmetrics.analyze(f)['metrics']['syncopation_index'],3))
print('slice     syncopation:', round(hitmetrics.analyze(t)['metrics']['syncopation_index'],3))
os.remove(t)"
```

**A4 — per-metric in-sample coverage (Phase 2.3)** — a `[p20,p80]` CI-band should
cover ~60–80%; 100% means free points.
```bash
.venv/bin/python -c "
import sys,glob; sys.path.insert(0,'scripts')
import hitmetrics, targets_v10
from collections import defaultdict
hitmetrics.TARGETS=targets_v10.TARGETS
c=defaultdict(list)
for f in sorted(glob.glob('data/validated_midis/*.mid')):
    for k,v in hitmetrics.analyze(f)['scores'].items(): c[k].append(v>=1.0)
for k,v in sorted(c.items(), key=lambda x: sum(x[1])/len(x[1])):
    print('%6.1f%%  %s' % (100*sum(v)/len(v), k))"
```

**A5 — the scorer discriminates, but the floor is ~0.5 not 0** — read every composite
on a 0.5–1.0 scale. Feed it uniform random pitch, an endless chromatic run, one note
repeated 360×, and a two-note siren: they score **0.47–0.60** vs 0.92 for real
material, with 6–8 metrics still in band. The degenerate space is large; this is the
empirical basis for the governing risk above.

**A6 — real import graph** (comments excluded — most apparent dependencies are prose)
```bash
grep -rnE "^\s*(from|import)\s+(targets_v[0-9a-z_]*|compose_v[0-9])" scripts/*.py tests/*.py
```
