# BACKLOG.md — the numbered task list

**This file did not exist before 2026-08-06, and its absence is the single
biggest mechanical cause of drift in this project.** `DECISIONS.md` §13.23 and
§13.24 close "Task #17" and "Task #23" — but no file in the repo has ever held
that numbered list. It lived only in a Claude session's working memory. When the
session ended or its context was compacted, the backlog evaporated, and the next
session had no way to know what #1–#23 were, which were closed, or what was next.
So it invented work instead.

> **ACTION REQUIRED FROM JONATHAN:** the original numbering is **not
> recoverable** from the repo. Only #17 and #23 are named anywhere. The entries
> below are reconstructed from `ROADMAP.md` and `DECISIONS.md` and given **new
> `B-` numbers** to avoid colliding with the old scheme. If you still have the
> old list in a Claude conversation, paste it in and we will reconcile. Otherwise
> `B-` numbering becomes the scheme from here on.

**Every task must have:** a verification command, and a `Source:` line pointing
at the ROADMAP section or DECISIONS § that justifies it. A task with no source is
invented work — delete it.

---

## Open

### B-1 — Per-section scale palette (the real fix for pitch concentration)
The corpus is both concentrated (0.96 top-5 pitch-class share) *and* inside its
`pct_repeated_notes` band, so concentration without extra repetition is
achievable. The mechanism is **not** re-weighting toward already-sung notes
(tried, reverted, §13.24). It is restricting the phrase's *scale* — dropping the
one or two degrees a pentatonic/hexatonic melody omits — then letting the line
move freely inside the smaller palette. Lowers class count directly without
rewarding returns. Interacts with chord tones; this is a design change, not a knob.
- **Verify:** top-5 share ≥ 0.93 AND §12.10 canaries all inside 1.25×, AND
  `test_cadence_targeting_changes_what_is_sung` passes.
- **Source:** `DECISIONS.md` §13.24 ("WHAT A REAL FIX LOOKS LIKE"). Successor to #23.
- **Size:** M. **State:** todo

### B-2 — Phase 6.3 round 7 (blind A/B)
Round 6 closed the harmony tell. The melody pitch-class tell was logged and not
chased — B-1 is that work. Next round needs a fresh cut once B-1 lands, or it
re-tests the same material.
- **Verify:** `scripts/ear_check.py` / `scripts/listen_ab.py` kit builds; record
  verdict + p-value in `DECISIONS.md`.
- **Source:** `DECISIONS.md` §13.20; `ROADMAP.md` Phase 6.3.
- **Size:** S per round. **State:** todo (blocked on B-1)

### B-3 — Phase 7: the app becomes a player, not a second engine
The JS scorer in `app/hit-lab.html` is a parallel implementation kept in sync by
two parity harnesses. ROADMAP recommends deleting it and making the app a player.
- **Verify:** parity harnesses removed *and* app still renders; or, if kept, both
  parity scripts green.
- **Source:** `ROADMAP.md` Phase 7 + Open judgment call #1. **Needs a human decision first.**
- **Size:** L. **State:** todo, blocked on decision

### B-4 — Ear-check the remaining 24 corpus songs
6 of 30 heard. `qc_report.md` still carries `UNVERIFIED BY EAR` for the rest, and
a regression test pins that string because it is still true.
- **Verify:** `scripts/ear_check.py`; update `data/qc_report.md`.
- **Source:** `ROADMAP.md` Phase 6.2. **Size:** M. **State:** todo

### B-5 — A large *clean* pop corpus (unblocks the held PPM model)
The full-corpus PPM model is +0.9 bits better as a predictor but ships worse
music: the Hooktheory dump is 4.4% chromatic vs the clean 30. Shipping it breaks
band membership. The blocker is corpus quality, not model size or file size.
- **Verify:** `test_generate_best_lands_in_every_band` passes with the full model.
- **Source:** `DECISIONS.md` §13.21; `ROADMAP.md` Phase 3.1. **Size:** L. **State:** todo

### B-6 — Phase 5's three residuals
Chiefly: the beam's own instrumentation reports its output as *more predictable
than real songs are*, and no metric in this repo can adjudicate whether that is
bad. This is a measurement-design problem, not a tuning problem.
- **Source:** `DECISIONS.md` §12 banner. **Size:** M. **State:** todo

### B-7 — Hardcoded absolute path in `build_chord_prior.py` (+ silent fallback) — ✅ **done 2026-08-07**
`scripts/build_chord_prior.py:288` wrote to a hardcoded
`/Users/.../Desktop/handoff/data/chord_prior_2020s.json`, so the corpus chord
prior was **non-regenerable** off that one machine. Compounded by
`hitmetrics.py`, where a missing prior **silently** fell back to
`HAND_GUESSED_CHORD_PRIOR` — a fresh clone that lost the JSON would run on
guesses while looking corpus-backed.
- **Fixed:** `build_chord_prior.py` now writes a **repo-relative** `DEFAULT_OUT`
  (`data/chord_prior_2020s.json`, derived from `__file__`), with an optional
  `--out` override and `os.makedirs`. `_load_default_chord_prior()` now emits a
  loud `RuntimeWarning` on fallback naming the path + the regenerate command; it
  takes an optional `path` arg for testability.
- **Also:** an existing `test_hitmetrics_footguns.py` PINNED the silent fallback
  as a documented footgun (`..._falls_back_silently`). Since B-7 fixes that
  footgun, those two tests were updated to assert the loud `RuntimeWarning`
  (renamed `..._LOUDLY`), and the good-path test now asserts the normal load is
  SILENT (warning is exceptional, not cry-wolf).
- **Verified:** `pytest tests/test_hitmetrics_footguns.py` green; `DEFAULT_OUT`
  resolves to repo `data/` and the file exists; script byte-compiles; no
  `Desktop/handoff` write path remains. `scripts/check.sh` GATE GREEN, 712/2, no
  warning leaks. (Full HuggingFace re-download NOT run — it would overwrite the
  committed prior and depends on network; path fix verified structurally.)
- **Source:** 2026-08-06 audit; re-confirmed `AUDIT_2026-08-07.md` §C3. **Size:** XS. **State:** done

### B-9 — Resolve the Phase 5 beam's status (shipped or experimental) and record its verdict
The 1,266-line beam (`search.py`) is **not** on the gated composer path:
`compose.py:270` defaults to `melody_gen.generate_best` (rejection sampling) and
`check.sh` step 4 runs `compose.py`, never the beam. And by the project's own A/B
(DECISIONS §12.10) the beam buys a better objective *total* while getting **worse
arch shape and more predictability** than its matched rejection control. "Phase 5
done" and "what the composer runs" must be made to agree, and the mixed verdict
must live where the next session sees it before extending the beam.
- **Verify:** PLAN.md/STATUS.md state which composer ships and why; a dated
  DECISIONS entry records the beam-vs-matched-rejection verdict (arch_score |z|,
  n out-of-band, corpus-LL z) and the decision; if the beam is wired in, a
  `check.sh` step exercises it and is green.
- **Source:** `AUDIT_2026-08-07.md` §A1; `search.py:707-733`; DECISIONS §12.10.
- **Size:** M. **State:** todo

### B-10 — A powered, independent over-predictability canary (new Phase 6.4)
The project's signature failure is output that is *more predictable than the
corpus* — the "one deviation" optimized toward the mode. The code admits it
(`search.py:722`) and admits its guards are blind: the clean canary's effect
(top-2% selection) is **7× smaller than the pool's held-out SD** (`search.py:180-183`),
and the held-out log-prob check is **"not independent"** (r=+0.93 with the
objective's own PPM term, `search.py:610`). An unfalsifiable guard is not a guard.
Build a two-sided held-out band on whole-song mean-IC-z that **fails when a song
is too predictable**, with demonstrated power, and wire it as a must-not-regress
canary in the A/B. This is the deepest "strongest-software" investment here.
- **Verify:** a new test (`tests/test_overpredictability_canary.py`) asserts the
  canary FAILS on a deliberately over-predictable input and PASSES on real corpus
  songs, AND that the perturbation's effect on the canary exceeds the pool
  held-out SD; the A/B harness refuses a candidate family that regresses it.
- **Source:** `AUDIT_2026-08-07.md` §A2; DECISIONS §12.10, §13.24; THEORY.md §8.
- **Size:** L. **State:** todo

### B-11 — Make the composite honest about what the composer produces — ✅ **done 2026-08-07**
Of ~28 scored composite metrics, 8 velocity + 4 drum metrics are for dimensions
the generator **cannot** produce (it emits constant velocity 92/64 and no drums;
Theorytab carries no velocity). The scorer correctly abstains and renormalizes,
so this is not an auto-fail — but `targets.py` still declared all 12 as `scored`
with weights (33.8% of the composite's declared weight), and `hitmetrics.py:704`
carried a **stale comment** referencing the defunct `targets_v8_dynamics.py`.
- **Fixed:** new fourth role **`aspirational`** (distinct from `reported`, which
  means "no defensible band" — these keep their literature bands). The 12 moved
  from `LITERATURE_BANDS` → new `ASPIRATIONAL_BANDS` in `derive_targets.py`,
  emitted as a new `ASPIRATIONAL` dict in `targets.py`, out of `TARGETS`/`WEIGHTS`.
  WEIGHTS renormalised over the surviving 16 (pure rescale, composite scores
  bit-identical). Stale `hitmetrics.py` comment rewritten; an aspirational report
  block added. New `test_aspirational_iff_declared_and_never_scored` + a frozen
  12-key regression guard. `validate_holdout` `weight_share` 0.50→0.827 (honest:
  dead weight left the denominator). THEORY.md gap #4 + `DECISIONS.md` §13.25.
- **Verified:** `derive_targets.py --check` OK; `test_scored_iff_weighted` green;
  `scripts/check.sh` GATE GREEN — **712 passed, 2 skipped** (was 722/2: −12
  parametrised band cases as TARGETS shrank 30→18, +2 new tier tests).
- **Source:** `AUDIT_2026-08-07.md` §B1; THEORY.md gap #4. **Size:** M. **State:** done

### B-12 — Parity-gate honesty (interim; Phase 7 is the durable fix)
`verify_app_parity.py:245` reads the "JS" side straight from the fixture
(`d["js_metrics"]`) and never runs JS, yet the gate step is named "app scorer
parity (JS engine vs hitmetrics.py)". And ~148 of 157 ported JS functions (the
whole theory engine + `voiceProgression`) have **no** live parity — only 9
scoring fns via `tests/jsengine.py`; theory parity rests on one frozen `track_v8`
fixture and is skipped without a JS runtime. Either make the check run JS live or
rename it to what it is and add a live-JS composite parity test.
- **Verify:** `verify_app_parity.py` recomputes `js_metrics` by executing the app
  JS via `jsengine` before diffing (or the step is renamed + a live-JS composite
  parity test added and run in `check.sh`); fixture `built_digest` asserted
  against the current template so a stale export is caught.
- **Source:** `AUDIT_2026-08-07.md` §C1. **Size:** M (subsumed by **B-3**/Phase 7). **State:** todo

### B-13 — Fix the tautological `if False` scoring-parity test — ✅ **done 2026-08-07**
`tests/test_app_parity_js.py:202` asserted
`float(js) == approx(H.score_metric.__wrapped__ if False else _score(v, lo, hi))`,
which always evaluated the test-local `_score` — JS was validated against a
hand-copy of the formula, never production `score_metric`.
- **Fixed:** factored the band-scoring formula out of `score_metric(name, value)`
  into a module-level `hitmetrics.score_band(value, lo, hi)` (score_metric is now
  just the band lookup + a call to it). The test asserts JS against
  `H.score_band(v, lo, hi)` — the real production formula, drivable with an
  explicit band the way the JS is. Deleted the `if False` and the shadow `_score`.
- **Verified:** `pytest tests/test_app_parity_js.py::test_score_metric_parity`
  green (7/7); **mutation-checked** — flipping `score_band`'s in-band return to
  0.5 fails 3 cases (proving the test now drives production, which the old
  tautology never did). `scripts/check.sh` GATE GREEN, 712/2.
- **Source:** `AUDIT_2026-08-07.md` §C2. **Size:** XS. **State:** done

### B-14 — One source of truth for the environment (+ decide the numpy mandate) — ✅ **done 2026-08-07**
Three disagreeing sources: `requirements.txt` said `numpy>=1.24` (unbounded),
CI hand-pinned `numpy<2` + old pretty_midi/mido/pytest, the dev venv ran numpy
2.4.6. `pip install -r requirements.txt` gave a stack CI never exercised.
- **Decision (user, 2026-08-07):** retire the `numpy<2` mandate, pin a tested
  modern set, lock it. `pretty_midi 0.2.11` no longer uses the numpy-2-removed
  APIs the mandate guarded.
- **Fixed:** new `constraints.txt` pins the exact stack (numpy==2.4.6,
  pretty_midi==0.2.11, mido==1.3.3, pytest==9.1.1); **both** CI and the venv
  install with `-c constraints.txt`. `requirements.txt` points at it as the
  authority; CI drops the `numpy<2` line; CLAUDE.md retires the mandate + gives a
  "how to move the stack" recipe. `DECISIONS.md` §13.26.
- **Verified:** `derive_targets.py --check` is a **no-op on numpy 2.4.6** (bands
  bit-identical to the `numpy<2`-era literal — the reproducibility gate); `pip
  install --dry-run -c constraints.txt ...` resolves cleanly; `scripts/check.sh`
  GATE GREEN, 712/2, on the pinned modern stack.
- **Source:** `AUDIT_2026-08-07.md` §C5; memory `env-numpy-mandate-stale`. **Size:** S. **State:** done

### B-15 — One composer in the tree; regression gate on the shipped one — ✅ **done 2026-08-07**
`compose_v8.py` + `compose_v9.py` lived in `scripts/` beside `compose.py`, and
the five-defect gate exercised `compose_v9`, not the shipped `compose.py`.
- **Conflict found:** the audit's "repoint the gate onto compose.py" is
  impossible as written — `compose.py` emits only melody + chords (no bass, no
  drums; the B-11 fact), so defects 3 (bass) and 4 (drums) test instruments it
  does not produce. Flagged to the user; **decision: split the gate.**
- **Fixed:** forks relocated `scripts/` → `legacy/` (fork `sys.path` + importing
  tests' paths repointed; provenance citations in 8 scripts updated). `scripts/`
  now has exactly one `compose*.py`. New `tests/test_compose_defects.py` guards
  the 3 defects `compose.py` CAN regress (clicks, chord register/low-thirds,
  chorus-repeat) against its rendered MIDI — verified it passes today (0 clicks,
  chord mean 62.1/min 50, 0 low-thirds, chorus Jaccard 1.00). Defects 3+4 stay in
  `test_compose_v9.py` as compose_v9 *prototype* coverage (docstring reframed).
  `DECISIONS.md` §13.27.
- **Verified:** `scripts/` has one `compose*.py`; the shipped composer now has an
  audio-level regression gate; suite green. `scripts/check.sh` GATE GREEN, 718/2.
- **Source:** `AUDIT_2026-08-07.md` §C4. **Size:** S (grew: architectural). **State:** done

### B-16 — Beam correctness residuals (`search.py`)
Two residuals in the beam that undercut its own discipline: (a) the pool sort
ranks on `total` as a tertiary key (`search.py:732`) while the adjacent comment
says "nothing ranks on it" — re-admitting flattening on the one axis the module
is most careful about; (b) an empty slot pool silently drops that phrase's notes
(`search.py:699`) with only a diagnostic trace, where `develop_section`
(`compose.py:215-220`) *raises* on a note-count mismatch by design.
- **Verify:** the sort no longer ranks on `total` (or the comment is corrected and
  the tiebreak justified against mode-selection); an empty pool raises or records
  a counted fallback in `info`; a test asserts the output onset count equals the
  sampled rhythm's; `python -m pytest tests/test_search.py -q` green.
- **Source:** `AUDIT_2026-08-07.md` §A2b. **Size:** S. **State:** todo

### B-17 — Finish the audit (the four lenses the weekly limit cut off)
The 2026-08-07 multi-agent audit was interrupted; these were never independently
audited and must be before a clean bill: `melody_gen.py` sampling knobs
(temperature/rejection/cadence) and their provenance; `norm_model.py` internals;
`motif.py` `CORPUS_TRANSFORM_WEIGHTS` (measured vs assigned); and the formulas for
`arch_score`, `syncopation_index`, `hook_occurrences`, `leap_anomaly_count`.
- **Verify:** each knob/weight is traced to corpus-derived or literature-cited
  origin (or flagged); resume workflow `wf_f28fcbb0-4aa` or re-run the audit.
- **Source:** `AUDIT_2026-08-07.md` "Not yet audited". **Size:** M. **State:** todo

### B-8 — Stale doc banners — ✅ **done 2026-08-06**
`ROADMAP.md` header said Phase 6 was "the next unstarted phase" (6.1–6.3 had all
shipped) and cited `667 passed`; `README.md` cited `667 passed`; ROADMAP's
appendix cited `634 passed`. Actual: **722 passed, 2 skipped**. Stale banners are
read by Claude as current state and are a direct drift source.
- **Fixed:** ROADMAP's status banner now says Phase 6 is under way and Phase 7 is
  next-unstarted, carries `722 passed, 2 skipped`, and opens with a pointer to
  `PLAN.md`/`STATUS.md` as the authority. README's Quickstart count corrected and
  `scripts/check.sh` added to it. The appendix's stale-warning count corrected.
- **Deliberately NOT touched:** the dated per-phase `EXECUTED` banners
  (`335 passed`, `375`, `634`, `653`) and `DECISIONS.md` §12's `652`. Those are
  historical records of what was true on a date, and ROADMAP says in its own text
  that the plan under each banner is left unedited on purpose.
- **Source:** 2026-08-06 audit. **Size:** XS. **State:** done

---

## Closed (recovered from DECISIONS.md)

| Old # | What | Outcome |
|---|---|---|
| #17 | Chord loop-boundary hold | **Closed measured-not-worth-it.** The hold requires a loop whose last chord equals its first; over 300 sampled loops that happens 0 times. Remaining gap is 0.7% of chord events. §13.23 |
| #23 | Pitch-class palette bias | **Closed reverted.** Hit its target, failed the §12.10 canaries. Successor is B-1. §13.24 |

---

## Rules

1. One task `doing` at a time. Mirror it into `PLAN.md`'s Current focus line.
2. A task moves to `done` only with pasted verification output.
3. Closing a task as *not worth doing* is a real outcome — record it with the
   measurement that justified it, as #17 was.
4. New task → give it a source. No source, no task.
