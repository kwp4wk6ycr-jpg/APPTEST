# Handoff: parallel remediation of the 2026-07-24 audit findings

Six Opus agents (+ 4 Sonnet test-writing subagents, + 1 accidental duplicate)
were dispatched in parallel to fix the problems found in that day's audit.
This session ran low on tokens before all of them finished/were reconciled.
**Nothing has been committed to git.** Read this before doing anything else.

## How to resume
The agents are addressable by name/id via `SendMessage` if still resumable;
otherwise just pick up their uncommitted diffs directly (`git status` above
this file's own listing). Check `.claude/worktrees/agent-a391b3e29259aca3f/`
too — one agent ran isolated there (see "the duplicate" below).

## Deliverables checklist (verified on disk at handoff time)
EXISTS:
- `reports/corpus_expansion.md` ✅ (agent 4, DONE)
- `reports/holdout_validation.md` ✅ (agent 3/6 — so that agent essentially finished;
  it was cut off only at the final test-suite run, not mid-deliverable)
- `scripts/expand_corpus.py`, `scripts/targets_v9.py`, `scripts/validate_holdout.py`,
  `scripts/compose_v9.py` ✅
- 8 new test files + 5 new parity fixtures + `tests/jsengine.py`, `tests/midi_helpers.py` ✅

**ALL LANDED as of 2026-07-25 — every agent finished:**
- `reports/syncopation_investigation.md` ✅ (agent 1 — verdict: CONVERTER BUG)
- `reports/audio_fixes.md` ✅ (agent 2)
- `reports/qc_gate_audit.md` ✅ (agent 7)
- `reports/test_coverage.md` ✅ and `.github/workflows/tests.yml` ✅ (agent 8 — repo's first CI)

**Suite verified green by the orchestrator: `304 passed, 1 skipped, 1 xfailed`** (the 1 xfail is the real `hihat_regularity` port bug, which must stay). Still **nothing committed**.

## Status per problem (from the original audit)

| # | Problem | Agent | Status |
|---|---|---|---|
| 1 | syncopation_index disjunction (4% out-of-sample) | `ae073249cb0d7e14a` | **DONE (2026-07-25). VERDICT: CONVERTER BUG — not an era difference, and not primarily a metric bug.** `sheetsage_to_midi.py` wrote all 141 Billboard MIDIs with a **hardcoded 120 BPM tempo map** while placing notes at real recording seconds, AND kept each excerpt's absolute offset in the source song (median 44.0 s leading silence) — putting hitmetrics' 16th grid at the wrong *rate* and the wrong *phase*. **Decisive evidence, two independent directions:** (a) built a **beat-space ground truth** running the same LHL algorithm on integer 16th positions straight from the Hooktheory annotations, never touching seconds or MIDI — medians are **0.225 (n=22) vs 0.156 (n=141)**: overlapping, with the holdout slightly *less* syncopated, i.e. **opposite the reported direction**; (b) manufactured the "finding" from known-good music — took the n=22 corpus, rewrote **only** the tempo map to flat 120, changed no note, and the distribution moved to `p20=0.507/med=0.569/p80=0.686`, a paired **+0.311** median shift reproducing the holdout's reported 0.44/0.55/0.66. Independently replicates the statistical agent's +0.32. **A 2x2 showed the two defects INTERACT, not add:** fixing either alone moves the median only 0.546→0.527 or →0.500; both together hit truth exactly (mean error 0.0000) — so any earlier partial fix would have looked like it "didn't help." Changes: `sheetsage_to_midi.py` real multi-tempo map via `_tick_scales` (:186), origin rebased to beat 0 with whole-**bar** backward extension (:248), time signature written, round-trips to max 4.6e-5 s; `hitmetrics.py` `_sixteenth_positions` (:320) interpolates actual `get_beats()` intervals with extrapolation past the ends and phase-locks to a real downbeat, `_round_half_up` (:306) makes JS parity deterministic rather than float-luck (**this supersedes duplicate 1b — no separate merge needed**); 9 new tests in `tests/test_syncopation.py`. **304 passed, 1 skipped, 1 xfailed.** Metric change is an **exact no-op on all 22** calibration songs; JS parity exact on all 5 fixtures (the concurrent agent's stale xfail resolved itself). **TWO ITEMS NEEDING ATTENTION: (1) `hookpad_to_midi.py` HAS THE SAME BUG, milder — it writes only the first section's tempo; 8 of 22 calibration songs are inflated up to +0.303 (rose-bruno-mars/apt: 0.176→0.479). THIS MEANS THE SHIPPED 0.22–0.35 BAND IS ITSELF INFLATED — true n=22 band is [0.162, 0.290]. The agent deliberately did NOT re-cut the band, since any band derived from those MIDIs today inherits the bug: fix `hookpad_to_midi.py` first, then rederive pooled.** (2) Rebuilt MIDIs went to scratch — `data/sheetsage/midis_2016_2020/` is untouched, so nothing downstream silently changed. Also: 4 of the 141 ids start with an underscore; splitting filenames on `__` drops it and silently skips those songs. Earlier notes: **RATE-LIMITED at 8pm ET, NOT DONE — resume via `SendMessage`.** Was writing its regression test when cut off. **Important finding before cutoff:** it verified the `test_syncopation_halfgrid_parity` XPASS is a **pre-existing defect in the concurrently-added test, NOT caused by its change** — the original unmodified code also returns 0.0441, identical to JS (the documented pos-2-vs-3 difference doesn't change the final index for that fixture). It could not edit `tests/` so it flagged this instead. Resume prompt: "Finish your regression test and `reports/syncopation_investigation.md`, and state your final verdict on whether the 4% out-of-sample disjunction is a converter bug or a genuine era difference." `scripts/hitmetrics.py` and `scripts/sheetsage_to_midi.py` show uncommitted diffs; a test subagent observed it mid-flight replacing a median-beat-length grid with one phase-locked to the absolute downbeat (real algorithmic fix, tempo-drift). Verify `reports/syncopation_investigation.md` exists (it did not at last check) and re-score both corpora before trusting this is done. |
| 1b | (duplicate, my error) Python/JS rounding-tie mismatch | `a391b3e29259aca3f` | **DONE, but isolated in worktree `.claude/worktrees/agent-a391b3e29259aca3f`, branch `worktree-agent-a391b3e29259aca3f` — NOT merged into main tree.** Found `round()` vs `Math.round()` disagreement on exact-tie onsets in `hitmetrics.py`. Confirmed to NOT affect any real MIDI in the repo (no exact ties exist). Real but minor; fold in after reconciling with #1's actual fix — may already be superseded by it. |
| 2,5 | Composer audio defects (22ms notes, chord register/mud, no bass, robotic drums, non-repeating choruses) | `ac372ac1355eec113` | **DONE (2026-07-25).** Before→after: melody notes <50ms **67/392 (17%) → 0**; chord/bass mean pitch 44.1/39.9 → **53.5/49.2**; voicings below the low-interval limit **64/80 → 3/92**; bass track none → 206 notes, 206/206 chord tones; drum sounds/velocities 3/4 (hat constant 64) → **11/68**; chorus 1↔2 similarity 0.66 → **0.96**. **Root cause of the chord mud, and it is a good one:** `W_REGISTER` only fired *outside* a 4-octave dead zone, so inside it the DP was pure movement-minimisation — which is **octave-invariant**, and therefore sank the whole progression for free. Fixed with a register-centre attractor (`REGISTER_CENTER=60`, `W_REGISTER_CENTER=0.6`, term 7b at `voice_leading.py:375`) + soft `CHORD_BASS_FLOOR`. Also replaced the flat `LOW_INTERVAL_LIMIT_MIDI=40` (strict `<`, so a bass at exactly 40 paid nothing) with an interval-size-indexed Adler table penalised linearly in semitones below the limit — no `<`/`<=` cliff remains. **THE HONEST HEADLINE: composite went 1.000 → 0.960 and that is the CORRECT outcome.** Two findings that indict the scorer, not the composition: (a) **fixing 17% of the melody moved zero metrics** — rebuilt v8 with the click fix and it still scores exactly 1.000, because `melody_metrics()` reduces to monophony by *onset*, so **the whole suite is structurally blind to note duration**; (b) `arch_score` 0.04 → 0.57 is the fix working — in v8, 21/28 phrases scored *neutral* because three different chorus melodies cancelled out, i.e. **v8 hit the arch target band precisely because the choruses didn't repeat**. Getting it back in band would mean undoing Defect 5, so it correctly refused to hand-tune. **Two metric-design bugs it flagged but could not fix (not its files): `snare_backbeat_score` counts every snare onset unweighted so it PENALISES idiomatic ghost notes — should be velocity-weighted; `hihat_regularity` gives a dead metronome a perfect 1.00 and cannot detect humanisation at all (±6ms is ~5σ inside its tolerance).** **Open decision for the human:** `tests/fixtures/app_export_track_v8.json` is a pre-fix export that no longer reflects app output — it still passes parity (quality-based tolerance) but refreshing it needs an edit under `tests/`, outside its ownership; a regenerated copy sits in that agent's scratchpad. Left `data/track_v4..v8.mid` untouched, ran no git commands. Earlier notes: **RATE-LIMITED AGAIN at 2nd pass, resets 8pm ET America/New_York on 2026-07-24. NOT DONE — resume via `SendMessage` to this agentId.** Progress confirmed: voice-leading parity exact (70/70), a real bass track was added (`scripts/compose_v9.py`/`data/track_v9.mid` exist), but last message before cutoff was mid-debugging a NEW self-inflicted issue: the new bass track's chromatic approach tones are bleeding into `chord_metrics()` (which includes any instrument named `bass`), producing a spurious 7th chord (`iii`) and noise — agent was about to shorten approach tones and thin ghost snares when cut off. **Resume with**: "Continue from exactly there — you were about to shorten the bass approach tones and thin the ghost snares to fix the chord-detection bleed you found. Finish that, then finish the rest of your original brief (22ms note-duration fix across v4-v8, drum humanization, chorus recurrence, reports/audio_fixes.md) and rebuild/verify the app." `reports/audio_fixes.md` still does not exist — do not trust this problem is solved until it does. |
| 4 | Corpus expansion from local 26k-entry SheetSage dataset | `adf316a8d79754820` | **DONE.** 1,144-song Billboard corpus (1958-2022), documented filter funnel (F1-F7) reproducing `era_contrast.md`'s method exactly, 80/20 holdout split (918/226), full bias report (rank skew: top-10 hits match 36% vs 10% for #91-100; temporal collapse: 2020=17%, 2021=11%, 2022=2% coverage). **Confirmed: 2023-2025 is NOT reachable from local data** (direct probes for Flowers/Kill Bill/Vampire/As It Was all absent) — live Theorytab path still required for current era; this is a historical baseline, not a replacement. MIDIs live under gitignored `data/sheetsage/corpus/<era>/` (4.5MB, won't bloat repo); manifests `data/corpus_songlist_sheetsage.csv` (1144 rows) + `..._rejects.csv` (4990 rows) are NOT gitignored — these are the actual deliverable. 41 new tests in `tests/test_expand_corpus.py`, all pass. Full report: `reports/corpus_expansion.md`. **Flagged for later:** this corpus should be regenerated once the syncopation and QC-gate fixes land — it deliberately used a beats-based completeness floor (F5) instead of `qc_theorytab.py`'s density gate so it isn't contaminated by that gate's current bias. |
| 3,6 | Circularity + band widths (composite 1.000 is meaningless; bands 2-3x too narrow) | `a66547c335d0f9075` | **DONE (2026-07-25).** Headline: the bands weren't wrong, **the unit of analysis was** — the n=22 corpus is multi-section concatenations, the holdout is single sections. Splitting the 22 songs into their 84 labelled sections matches the holdout exactly (median 60 vs 60 notes) and lifts mean band coverage **46% → ~79%**. Quantified circularity: `track_v8.mid`=1.000 while the n=22 corpus that *defined* the bands maxes at 0.875 and the 141-song holdout maxes at 0.777 — the demo outscores all 163 real hits ever measured. **New headline validity number to replace composite-1.000:** holdout coverage / calibration error (v8 = 46%, 26 pts off the 60% a [p20,p80] band targets; v9 section bands ≈79%), reported beside median precision. **Three defects the brief didn't have:** (a) `reports/era2016_2020_persong.json` was STALE (pre-v7 scorer) — rescored; (b) SheetSage MIDIs carry **44 s median leading silence** (excerpt keeps its absolute position in the source song) — rebasing to first onset moves `time_to_first_hook_s` 48.3→0.8 s and `onset_density` 0.9→2.8/s, so three "failing" metrics were a converter bug; (c) forced 120 BPM inflates syncopation by a median **+0.32** on identical music (paired experiment) — **hand this to agent 1, it bears directly on the 4% disjunction.** Also ran the 1,144-song re-derivation: v9's bands (from 2023–25 songs) cover **81%** of a 226-song 1958–2022 holdout, and at n=918 point bands become well-calibrated (11 pts error), so a v10 should use `--band point`, not `ci`. **Unresolvable at current n:** `syncopation_index` (carried v8's value as a visible PROVISIONAL placeholder), `chromatic_chord_share` (CI spans [0,1] even at n=918 — unfalsifiable by construction), drums/velocity (zero corpus data). Suite: 258 passed, 1 skipped with the one unrelated failure deselected. Earlier notes: New files exist: `scripts/targets_v9.py`, `scripts/validate_holdout.py`, `tests/test_validate_holdout.py`, `tests/test_corpus_stats.py`. `scripts/corpus_stats.py` shows diffs (bootstrap CI work, per a test subagent's observation the `summarize()` return arity changed from `(rows, targets)` to `(rows, point_targets, ci_targets)` and `min_n` default raised 3→20). **RATE-LIMITED at 8pm ET — was at "now the full test suite", i.e. essentially finished, just unverified.** Verify `reports/holdout_validation.md` landed and that the suite is green, then this one is likely complete. |
| 7 | QC gate de-bias (density floor rejects ballads as a class; rap excluded structurally; 0/434 ear-check boxes ever ticked) | `a5b21729107b87512` | **DONE (2026-07-25). Corpus 22/30 → 30/30, and every newly-admitted song is "the gate was WRONG", not "the gate was relaxed."** Gate changes with derivations: **density** `1.5–5.0 notes/s` HARD (a constant with *no provenance*) → mean inter-onset interval **in beats** vs Hooktheory's published `beats_per_note` ±30% (30% derived from error modes: honest estimator noise ≤15.2% across all 30, smallest real artifact = a 3:2 grid error at +33%, so 0.30 sits mid-gap). **Section coverage** regex for `verse` AND `chorus` in section *names* → ≥2 sections **carrying melody notes**, names never read. **BPM** → advisory, per-section tempo (it feeds **zero** corpus targets — all are pitch/beat-relative — and metadata is missing for 14/30 anyway). **Pitch range** unchanged, re-verified at a stronger standard (absolute endpoints match Hooktheory **exactly on 29/30**). **Found a definitional error:** `beats_per_note` is *note spacing*, not density; the old soft cross-check compared it as `bpm/(60×beats_per_note)`, producing **10 spurious mismatch flags including on passing songs** (Espresso "48% off"). Also made contributor lookup offline-by-default (it had been re-fetching 30 pages per run). **Crucially, nothing was admitted on weaker evidence:** `n_notes>=40` and the range check are unchanged, and the density→spacing swap is **1.7x TIGHTER on average** (narrower for 25/30; old mean window 0.87 beats/note, new 0.50) — the 5 songs where the new window is wider are exactly the slow/compound ones where the old window was narrow *only because tempo was low*, proving its width tracked tempo rather than evidence. Newly admitted: density-rejected Ordinary (0.6% off published range), Kill Bill (3.3%), Die with a Smile (3.8%), Beautiful Things (5.0%), End of Beginning (10.4%), What Was I Made For? (14.5%); name-rejected Not Like Us (rap, no sung chorus — **failed by construction**) and Exes (transcriber never typed "Verse"). **Kill Bill and Ordinary rank 3rd and 5th of 30 on automated confidence — the discarded songs were among the BEST-corroborated.** Old gate was also internally incoherent: `"Pre-Chorus"` substring-matches `chorus`, so `"Verse and Pre-Chorus"` satisfied *both* requirements from one section. **Ear-check: honestly unresolved.** It ticked no box; the report now reads `UNVERIFIED BY EAR` in its own heading and a regression test forbids `[x]` from ever appearing. The 434 checkboxes are deleted, replaced by a 6-song queue. Its substitute proves the *conversion pipeline* is faithful (endpoints exact 29/30, note counts exact 28/30) but **cannot prove the transcription matches the recording** — Hooktheory's stats derive from the same community transcription, so agreement is not independent evidence about the record. Notably **4 of the 6 lowest-confidence songs were already in the original 22**, and Golden has **47% off-grid note durations** — a real rhythm-reading smell the old gates never saw. **`data/validated_midis/` now holds 30 (none removed); targets were NOT regenerated.** Caution against over-reading: it computed the expected p20/p80 shift and the bands move *less* than the bug's severity suggests, several *narrowing* (`n_unique_chords` −29%, `pitch_range` −15%) — 8 songs on a base of 22 can't reshape a percentile range. The win is legitimacy and +36% sample, **not** a fix for the separate "bands are 2–3x too narrow" finding. For the SheetSage expansion: gates are importable and name-agnostic, but with no published Hooktheory stats the two strongest detectors fall back to wide bounds — **those entries should be a lower-evidence tier, not silently pooled.** Earlier notes: **RATE-LIMITED at 8pm ET, NOT DONE** — was mid-way through "add the crossval JSON dump and argparse" to `main`/`__main__`. Resume via `SendMessage`. Note the `qc_theorytab.py:149 TypeError` is NOT a bug in this agent's work — see "Known test failures" below. New file `data/qc_contributor_cache.json` exists (likely part of the ear-check substitute using contributor-count cross-validation). **Verify `reports/qc_gate_audit.md` exists and read it** for the actual before/after gate rules and new corpus membership — did not exist at last check. |
| 8 | Test coverage (0 tests on hitmetrics.py/compose/qc/corpus_stats) + parity CI (one hand-run golden file, no CI) | `a76a3fe9669add043` (parent) + 4 Sonnet subagents (all **DONE**) | **DONE (2026-07-25).** Tests **71 → 273 collected** (116 written by this agent). `.github/workflows/tests.yml` is the repo's **first CI**: Python 3.10/3.11 matrix, installs Node 20 and **asserts a JS runtime exists before testing so parity can never silently skip**, then runs both parity scripts directly for readable diffs. **Parity is now executable, not a checksum:** `tests/jsengine.py` slices the app's real ported JS functions out of the template **by name** (they moved 25 lines mid-session, so line numbers were never viable), feeds them Python's own constants, and runs them in a live engine — extraction *raises* if a function is renamed, so a silent empty extraction can't make parity pass vacuously. Runs unskipped locally via macOS's built-in JavaScriptCore `jsc` (Node isn't installed here). Fixtures are inputs-only; both engines run live, so fixtures can't rot. **The harness immediately paid for itself:** it caught agent 1's in-flight `_sixteenth_positions` rewrite diverging from the stale JS port (JS 0.6667 vs Python 0.6111) within hours, via the new sparse-riff fixture — nothing else in the repo would have flagged it, since the shipped export is beat-aligned 4/4 and never exercises grid phase. Since reconciled, now green. **Open bug pinned as strict xfail:** `hihat_regularity` port bug — Python `numpy.median` averages the two middle values, JS uses `sorted[floor(n/2)]`; even-length interval arrays diverge **3x** (0.75 vs 0.25). **Note on 3/4:** that fixture does NOT fail — Python and JS share the same 4/4-only template, so they are wrong *together*, not apart. Correctly reported as a correctness bug rather than forced into a parity assertion. Also pinned the silent-fallback footguns (same song ± a `.chords.json` sidecar yields materially different `mean_chord_surprise` with **no key at any level** naming the path taken) and the `pick_melody_track` footguns (case-sensitive name check, 1-note named track beats a 30-note one, negative `override` indexes from the end). Fixed two stale `qc_theorytab` signatures (`bpm_gate`, `cross_validation_gate`) that the gate-debiasing agent had changed underneath its subagents. Report: `reports/test_coverage.md`. Earlier notes: Subagents landed cleanly: `tests/test_hitmetrics_footguns.py` (21 tests), `tests/test_pipeline_smoke.py` (14 tests), `tests/test_hitmetrics_harmony.py` (19 tests), `tests/test_hitmetrics_melody.py` (27 tests) — 81 tests total, all passing individually. Also present: `tests/test_app_parity_js.py`, `tests/test_parity_fixtures.py`, `tests/test_parity_harness.py`, `tests/jsengine.py`, `tests/midi_helpers.py`, 5 new parity fixture JSONs (minor key, 3/4, sparse riff, degenerate, extreme tempo) — this is real progress toward "parity wired into CI with more than one fixture," a core ask. **Parent agent RATE-LIMITED at 8pm ET, NOT DONE — no `.github/workflows/` or `reports/test_coverage.md` confirmed to exist yet.** Before cutoff it diagnosed BOTH outstanding test failures — see "Known test failures" below, it was about to fix them. Resume via `SendMessage`: "Apply the two fixes you diagnosed, then finish the CI config and reports/test_coverage.md." |

## Current tree health (UPDATED 2026-07-25, all agents complete)
```
pytest tests/ -q: 304 passed, 1 skipped, 1 xfailed   <- green
reports/: all 4 outstanding reports landed
.github/workflows/tests.yml: exists (first CI in repo history)
git: still nothing staged or committed
```

## STATUS 2026-07-25 (final): COMMITTED on branch `audit-remediation-2026-07`
Two commits: `1288995` (converter fixes, QC de-bias, tests+CI) and `b759ada`
(duration/chromaticism metrics, evidence tiers). Suite **319 passed, 1 skipped,
0 xfailed**. Nothing pushed.

**The headline result:** regenerating the holdout with the fixed converter took
`syncopation_index` from **4% inside its band to 55%** — the apparent "era
difference" was a converter bug. `targets_v10` reaches **17 pts calibration
error / 65% mean coverage** vs a band targeting 60% (v9: 19 pts / 55%). Note the
error direction FLIPPED: bands are now marginally *wide*, not 2-3x too narrow.

Items 1-7 below are now RESOLVED (see per-problem table). Still open: **8 (ear
check — needs a human to listen)**, **9 (done)**, plus the new items at the
bottom of this section.

### Still open after all remediation
- **Ear-check.** Nobody has listened to anything. `qc_report.md` says
  `UNVERIFIED BY EAR`; a 6-song queue is staged. Start with `Golden` (47%
  off-grid note durations).
- **The holdout is 147 songs, not the 141 originally quoted.** The old id
  snapshot was overwritten and is not reproducible; the two sets are not in a
  subset relationship. Current set uses the documented deterministic frame.
  Any pre-2026-07-25 number quoted against "141 songs" is not comparable.
- **Cosmetic:** `corpus_stats.py` mislabels a constant-valued metric as
  "all-zero/absent" (`pct_articulate_notes` is a uniform 1.0 on the holdout).
- **Two worktrees still present**, both with zero unique commits vs main. The
  superseded rounding fix is preserved at `.claude/superseded-rounding-fix.patch`
  so removal is lossless. Removal not done — never green-lit.

## OPEN ITEMS (historical — see "Still open" above for what actually remains)
Ordered by consequence. These are the things the agents deliberately did NOT do
because they fell outside file ownership or required a judgement call.

1. **`hookpad_to_midi.py` carries the same tempo bug agent 1 fixed in
   `sheetsage_to_midi.py`** (writes only the first section's tempo). 8 of the 22
   original calibration songs are inflated up to +0.303. **The shipped
   syncopation band 0.22–0.35 is therefore itself inflated; true n=22 band is
   [0.162, 0.290].** Nobody owned this file. Fix it FIRST, then rederive pooled —
   any band cut from those MIDIs today inherits the bug.
2. **Targets have not been regenerated** against either the new 30-song validated
   corpus or the section-level unit of analysis. Three separate agents converged
   on "the targets need re-cutting" but all correctly declined to do it, since
   #1 must land first and `targets_v10.py` was outside every agent's ownership.
   When it happens: use **section-level** units, and at n≈918 use `--band point`,
   not `ci`.
3. **`tests/fixtures/app_export_track_v8.json` is a stale pre-fix export.** Still
   passes parity via quality-based tolerance, but no longer reflects app output.
   A regenerated copy sits in agent 2's scratchpad. Swapping a golden fixture is
   a human call — not done.
4. **Two metric-design bugs found but unfixed:** `snare_backbeat_score` counts
   every snare onset unweighted, so it **penalises idiomatic ghost notes**
   (should be velocity-weighted); `hihat_regularity` awards a dead metronome
   1.00 and cannot detect humanisation at all (±6ms is ~5σ inside tolerance).
   Separately it has a real Python/JS port divergence (pinned xfail).
5. **`melody_metrics()` is structurally blind to note duration** — it reduces to
   monophony by onset. Proven: fixing 17% of v8's melody moved zero metrics.
   Any duration-quality defect is invisible to the whole 27-metric suite.
6. **`chromatic_chord_share` is unfalsifiable by construction** — its CI spans
   [0,1] even at n=918. That is a design flaw, not a sample-size problem.
7. **SheetSage-derived corpus entries should be a lower-evidence tier**, not
   silently pooled with Hooktheory ones: the two strongest QC detectors fall back
   to wide bounds when no published stats exist.
8. **Ear-check remains genuinely unresolved.** `qc_report.md` now says
   `UNVERIFIED BY EAR` and a regression test forbids `[x]` from appearing. The
   automated substitute proves the *conversion pipeline* is faithful but cannot
   prove the *transcription matches the recording*. A 6-song listening queue is
   staged. `Golden` has 47% off-grid note durations — start there.
9. **README.md / START_HERE.md consolidation still not done** (see below). They
   are now MORE stale than at handoff time: n=22 → 30, targets_v7 → pending v10,
   composite 1.000 → 0.960, and the "corpus size is the blocker" framing is dead.

## Known test failures — RESOLVED, kept for history
The test-coverage parent agent diagnosed both immediately before being rate-limited.
Neither is a deep problem; both are cross-agent coordination artifacts.

1. **`test_pipeline_smoke.py::test_bpm_gate_obvious_pass_fail_and_missing_metadata`**
   (surfaces as `qc_theorytab.py:149 TypeError`) — **the test is wrong, not the code.**
   `bpm_gate()` expects a **list**; the Sonnet subagent that wrote this test passed a
   **scalar**. Fix the test, not `qc_theorytab.py`.
2. **`test_app_parity_js.py::test_syncopation_halfgrid_parity` XPASS(strict)** —
   the `xfail` marker is now stale and should be **removed**. Two independent agents
   confirmed this: the syncopation agent verified the *original unmodified* code
   already returns 0.0441 identical to JS, so the fixture never actually reproduced
   the bug it was written for.
3. **Separately, keep the `hihat` xfail** — the test-coverage agent re-confirmed that
   divergence is still real. Do not remove that one.

## File ownership map used (for reconciling, not enforcing anymore)
- `hitmetrics.py`, `sheetsage_to_midi.py` → agent 1 (syncopation)
- `compose_v*.py`, `voice_leading.py`, `app/hit-lab.template.html` (sole template owner) → agent 2 (audio)
- `expand_corpus.py`, new corpus CSVs → agent 4 (corpus expansion)
- `corpus_stats.py`, `validate_holdout.py`, `targets_v9.py` → agent 3/6 (statistical rigor)
- `qc_theorytab.py`, `qc_report.md` → agent 7 (QC gates)
- `tests/**`, `.github/workflows/` → agent 8 (test coverage) + its 4 subagents

## What I have NOT done
- Have not read any of the new `reports/*.md` files in full myself (token budget) — **read those first**, they contain each agent's actual findings/decisions, which is more reliable than this summary.
- Have not reconciled the duplicate syncopation fix (1b) with the real one (1).
- Have not touched `README.md`/`START_HERE.md` — deliberately left for a final consolidation pass once all agents' changes are known-good, since they reference several things (n=22, `hit-lab.jsx`, targets_v6) that are now stale or about to become stale.
- Have not run `git add`/`git commit` — nothing is committed. **Do not commit until the 2 known test failures are resolved and each agent's `reports/*.md` has been sanity-checked against its actual diff.**
- Have not pruned the fully-merged stale worktree `claude/infallible-stonebraker-c5e707` (confirmed empty diff vs main) — still awaiting a green light, unrelated to this session's work.

## Memory
Two project memories were saved earlier this session and are still accurate as background (not superseded by anything above): `targets-fail-out-of-sample.md`, `sheetsage-corpus-is-local.md`, both indexed in `MEMORY.md`. A new memory should be added once this remediation is confirmed complete and committed, summarizing what changed and any residual open items (e.g. if syncopation turns out to be a genuine era finding rather than a bug).
