# Hit-song quantification

Quantify what makes pop music attractive — strictly melody, rhythm, and
harmony; strictly quantitative, no lyrical/production analysis — then compose
original material to those specs and score it. The founding thesis, discovered
early and repeatedly re-confirmed against corpus data:

> **reward = predictability × one calibrated deviation.**
> Common melodic contour + one rare interval. On-grid rhythmic backbone +
> medium syncopation. Familiar chorus loop + one surprising verse chord. Each
> musical layer sits near the peak of an inverted-U, and only one layer
> "surprises" at a time.

The end goal is a **composer**: a system that generates original material from
corpus-derived models. See [`ROADMAP.md`](ROADMAP.md) for the plan to get
there and [`DECISIONS.md`](DECISIONS.md) for the hard-won findings behind
every number below.

## The headline number

**Holdout coverage 58%** against the 60% a `[p20, p80]` band claims, at a
**calibration error of 12 points**, over 13 corpus-grounded metrics (55% of the
suite's scored weight) measured against **147 out-of-sample songs** from
2016–2020 that no band in `targets.py` was derived from.

```bash
python scripts/validate_holdout.py --headline
```

This replaces composite score as the number to quote, per ROADMAP 6.1, and the
reason is that a composite cannot answer the question. It asks "does this track
sit inside bands built from a corpus" — and when the track was hand-tuned
against those bands, as the 1.000 demo was, a perfect score says only that a
loop closed. Coverage asks the opposite, and the bands cannot influence the
answer: *given songs the bands were never shown, does each band contain the
fraction of them it advertises?*

**Read it for what it is.** 58% against a nominal 60% means the bands are
honestly calibrated — they describe music they were not built from. It is
**not** a quality score, and a perfectly calibrated band file would still say
nothing about whether the songs inside it are any good. It also covers 55% of
the weight, not all of it: the 12 drum and dynamics metrics have no corpus data
at all, and three more are excluded as length-confounded (a holdout of
single-section excerpts against a corpus of full songs).

The worst-calibrated band is `tempo_bpm` at **27%** coverage — `(99, 122)`
contains barely a quarter of real 2016–2020 chart songs, which is a finding
about that band and not about the songs.

For contrast, the number this replaces: a generated song scores **composite
0.989 with both constraints passing**, and it is worth what this repo has always
said such numbers are worth. It covers 66% of the suite's weight; five of the
metrics it covers are in band *by construction* rather than by search; and the
rest were rejection-sampled against the same bands being reported. It says
**legal**, not good. Composite 1.000 was called a circular artifact in
[`DECISIONS.md`](DECISIONS.md) §4 and 0.989 earns no more trust.

## Current state — read this before trusting anything else

Measurement, analysis, generation and search all work. The composer writes whole
songs from corpus models and a beam search emits a family of them. What none of
it has is evidence that the results are good rather than merely legal — and the
search's own instrumentation still reports its output as *more predictable than
real songs are*, which is the one thing no metric here can adjudicate.

- **Measurement works.** [`scripts/hitmetrics.py`](scripts/hitmetrics.py)
  computes 34 metrics (melody/rhythm/harmony/structure/drums/dynamics) on any
  MIDI against [`scripts/targets.py`](scripts/targets.py), generated from a
  30-song validated corpus. Each metric has exactly one declared role:

  | Role | n | What it means |
  |---|---|---|
  | `scored` | 28 | Has a defensible band and discriminates. Enters the composite; carries a derived weight. |
  | `constraint` | 2 | Validity check whose correct value is known a priori (a melody note must be audible; a monophonic line must not overlap itself). Pass/fail, **never** in the composite. |
  | `reported` | 4 | Computed and printed, deliberately not scored, because the evidence cannot support a band. Each carries the reason. |

  The split exists because one undifferentiated "scored band" category
  manufactured **free points**: a metric every valid input satisfies
  contributes its full weight unconditionally, which looks like evidence and
  is arithmetic. Enforcement is weight membership, and the invariant
  *role == "scored" iff the metric carries a weight* is asserted in CI.
- **There is a search objective, separate from the score.**
  [`scripts/search_objective.py`](scripts/search_objective.py) is what a
  generator optimizes. The reporting scorer is a flat plateau on purpose —
  the bands are intervals, so it correctly refuses to rank two candidates
  inside one — and a search needs a gradient. Two jobs, two functions, and a
  test asserts evaluating a candidate leaves the reporting scorer untouched.
- **Theory analysis works.** [`scripts/quirk_profile.py`](scripts/quirk_profile.py)
  gives a ranked, evidence-scored profile of how a MIDI riff deviates from
  corpus norms (melody-over-harmony, non-chord-tone treatment, rhythm,
  scale-degree schemas, PPM surprisal).
- **There is a composer.** [`scripts/compose.py`](scripts/compose.py) writes a
  whole song — form, harmony, melody, development — with no hand-authored note
  or section tables, asserted by an AST guard rather than by claim. A repeat is
  not a regeneration: the chorus is generated once and retimed, so it is
  identical by construction, and the verse is developed cell by cell through
  the four transformations [`motif.py`](scripts/motif.py) measured this corpus
  to actually use. Both Phase 4 exit criteria are re-derived from the *output*
  — `hitmetrics`' own hook detector, which knows nothing about the form plan,
  finds the hook once per chorus.

  The section *sequence* is convention, not corpus-derived, and the reason is
  measured: **0 of 30 corpus songs repeats any section label**, because
  Theorytab publishes one tab per distinct section. Lengths, cadence landings,
  pickup and swing rates *are* corpus-derived. `python scripts/form.py
  --measure` prints the split.
- **There is a search, and it only just earns its place.**
  [`scripts/search.py`](scripts/search.py) is the Phase 5 beam: it commits
  phrase by phrase (only at real phrase boundaries — anywhere else the sampler
  fabricates a phrase ending), ranks by rank-within-slot rather than by any
  fixed threshold, and emits a **candidate family of 12 unattended** across the
  corpus tempo band and both harmony modes.

  Its other exit criterion **failed on the first attempt**, which is the most
  useful thing this phase produced. The roadmap asked for held-out
  instrumentation "from day one so overfitting is visible immediately rather
  than in six months"; it took one run, and it caught its own author's design.
  The beam improved its objective while drifting on held-out `arch_score`
  (|z| 0.4496 → 1.0152) — because `arch_score` is a **mean over phrases**, the
  exact axis a phrase-by-phrase beam commits along, and it had been wrongly
  classified as a length-accumulating metric and left out of the per-slot
  signal.

  It passes now, and the fix needed care: the obvious one is a trap. `arch_score`'s
  band is a band on a *mean*, so applied per phrase it admits only 0 — a search
  told to hit it would drive every phrase flat, land dead centre of the band, and
  have deleted phrase shape from the music. The corpus is 17.8% arches and 10.7%
  valleys against 71.6% neutral, so the per-slot target is that **distribution**,
  which is two-sided and cannot be won by flattening. Beam `arch_score` improved
  1.0152 → 0.7627, and at the section unit the sign reversed — from 1.19× an
  unselected draw to 0.79×.

  **Two residuals survive**: the beam still lags whole-section rejection on
  `arch_score` (it commits phrase 1 before the control has to commit anything),
  and its output is still *more predictable than real songs* by held-out
  log-likelihood. See [`DECISIONS.md`](DECISIONS.md) §12 — including two
  measurements that contradicted claims made earlier in the same phase: the
  first A/B was confounded by its own control and overstated the effect by ~40%,
  and a "regression" reported in §12.10 turned out to be a metric becoming
  visible rather than the music getting worse (§12.11).
- **The generated output has now been listened to, and the bottleneck is
  HARMONY.** A blind A/B of six generated hooks against six real choruses,
  rendered identically so nothing but the music could distinguish them:
  **6 of 6 identified correctly, exact binomial p = 0.016.** Five of the six
  reasons given were harmony ("the harmony is more pleasing", "even without a
  melody the chords just sound better"). **None cited melody.**

  *Caveat added later, and it is a large one.* Auditing that kit found **five
  cheap statistics that separated the two sides with no overlap** — all of them
  consequences of `compose.render(..., tonic_midi=60)` pinning every generated
  song to C while the corpus is in its original keys. "Pick the higher-sounding
  one" scores 6/6 without hearing anything, so neither scored round establishes
  that the listener was judging *music*. The stated reasons still point at
  harmony and the harmony work stands on its own measurements, but the p-values
  do not survive. Both sides are now register-normalised and a `tell_audit()`
  runs at build time. DECISIONS.md §13.6.

  That is expensive, because almost all the generative machinery in this repo is
  melodic — the 8-viewpoint PPM, the NCT resolution grammar, the motif algebra,
  the IC-profile shaping, and all of Phase 5's beam search. Harmony *was*, at the
  time of the test, one of 14 four-bar diatonic loops (17 now — §13.5), repeated unchanged, one
  chord per bar, in **triads only** — against a corpus where **35.7% of chord
  events are sevenths or extensions** and 17.8% of the chord prior's mass is
  non-diatonic and excluded. (Three of those four have since been addressed;
  see below. The 17.8% figure is also an overestimate of what a major-key
  generator is missing — §13.4.)

  And the metrics said harmony was fine: `mean_chord_surprise` (75% holdout
  coverage) and `n_unique_chords` (69%) are both in band, because both measure
  the chord *sequence* and neither can see chord *quality*. `chordType` enters
  no scored metric at all. This is the Goodhart gap in one line: five minutes of
  listening found what no amount of coverage or calibration could.
  See [`DECISIONS.md`](DECISIONS.md) §13.

  **Sevenths are now implemented** and emitted at 28.8% against the corpus's
  30.3%, conditioned on degree. The metric suite did not notice — composite
  0.9912 → 0.9899, `n_unique_chords` unchanged to four decimals — which is the
  same blindness restated, so the change is **corpus-calibrated and unverified**
  until a second blind A/B runs. §13.1.

  Round 2 ran: **4 of 4, p = 0.062** — a perfect score that cannot reach
  significance because the floor at n=4 is 0.5⁴. The useful part is that the
  *reasons* changed: three of four were recognition (*"i recognize the melody"*),
  none were harmony. Recognition says nothing about generation quality — the
  corpus side is famous chart material — so the harness is close to exhausted
  and needs clips the listener cannot name. §13.2.

  **Harmonic rhythm is now implemented**, and finding it uncovered two defects.
  `corpus_loops()` had been silently discarding **15.0% of chord events** via a
  `setdefault` while its docstring claimed to filter those bars out. And the
  pickup rotation reached the melody but never the accompaniment: on **25% of
  all sections, 100% of bars** had the melody written against a different chord
  from the one sounding. Splitting is modelled two-level because the corpus
  rejects the pooled one at **p = 0.0001**. §13.3.

  **Mode mixture is now implemented** — `bIII`, `bVI`, `bVII`, `iv` at 2.7%
  against the corpus's 2.70%, measured on major sections rather than from the
  prior's 17.8% (which pools minor-key songs where those degrees are diatonic).
  Secondary dominants stay out because the renderer does not tonicize: `V/V` and
  a plain `ii` are the same three pitches, so emitting one would move the
  chord-prior score without changing a note. §13.4.

  **The bigger finding is what none of that touches.** Sizing the corpus filter
  showed the dominant exclusion was never a degree — it was **rests**, and every
  rest in the corpus is a section's first event or its last, harmony entering a
  bar late or dropping out at the end. Trimming those edges took usable sections
  **30 → 38** and 4-bar windows **36 → 54**, losing no existing loop. But it also
  revealed that only 27 of those sections yield a window at all, and they come
  from **six songs — one of which is 44% of the population, two of which are
  68%**. Every generated song's harmony is drawn from that. A six-song
  vocabulary is a plausible reading of the round-1 remark that the output has
  *"a style from old versions of the app"*, and no amount of seventh-chord
  calibration addresses it. §13.5.

  **"The fix is corpus, not code" was wrong, and §13.15 corrected it.** That same
  function was discarding every 4-bar window containing a chord held across a
  barline — the bar it is held into has no entry, and `if all(win)` read that as
  a hole. **32 of 86 usable windows, 37%.** Carrying held chords forward instead:
  windows **54 → 86**, distinct loops **17 → 32**, songs **6 → 9**, top song
  **44% → 28%**. More corpus is still the larger remedy; it was not the only one.

  A generated song scores **composite 0.989 with both constraints passing**.
  That is not the headline number any more (see the top of this file) and it is
  worth what this repo has always said such numbers are worth: it covers 66% of
  the suite's weight, five of the metrics it covers are in band *by
  construction* rather than by search, and the rest were rejection-sampled
  against the same bands being reported. It says **legal**, not good.

- **The legacy composer is still there and is still hand-authored.**
  [`scripts/compose_v9.py`](scripts/compose_v9.py) is six hardcoded
  `(pitch, beat)` tables and a fixed 12-entry section list; it remains the
  only thing that writes drums, bass and a full arrangement, which is why it
  has not been deleted.

## Quickstart

```bash
pip install pretty_midi mido numpy pytest      # or: pip install -r requirements.txt
```

Every command below was verified against the current scripts, not copied from
an older doc.

```bash
# Score the current canonical composition against the current canonical targets.
# No --targets flag needed: targets.py is the only targets file and hitmetrics.py
# imports it directly.
python scripts/hitmetrics.py data/track_v9.mid
# -> COMPOSITE SCORE: 0.88
# -> CONSTRAINTS: FAIL mono_overlap_share 0.514 (must be 0)
# The composite is not the headline here. 51% of this track's melody transitions
# sound two pitches at once, which no amount of composite is allowed to redeem.

# What a search would optimize (NOT a quality score -- see search_objective.py)
python scripts/search_objective.py data/track_v9.mid
# -> INFEASIBLE: mono_overlap_share -- a constraint is not tradeable

# Generate a melody from the corpus models (rhythm first, then pitch)
python scripts/melody_gen.py --bars 8 --seed 3 --out-midi /tmp/mel.mid

# What shape does the corpus give its surprise? (the Phase 3.4 target)
python scripts/ic_profile.py --measure

# Which chord loops does the corpus actually use, and how idiomatic are they?
python scripts/harmony_gen.py --bars 4
# -> corpus: 14 distinct 4-bar diatonic major loops from 36 windows
# -> selected (idiomatic, best of 36): IV-I-V-vi -- 2.017 bits/transition

# Compose a WHOLE SONG: form, harmony, melody, development.
python scripts/compose.py --seed 0 --out /tmp/song.mid
# -> EXIT CRITERIA
# ->   literal repeats note-identical   2/2   PASS
# ->   hook occurrences (shipped scorer) 3  vs 3 literal-repeat slots   PASS
# ->   Verse variant 1: similarity 0.948 (contour 0.896)  cells: literalx5 rhythm_keptx2
# Both criteria are re-derived from the notes, not from the code path taken.

# Phase 5: beam search over phrase slots, with the overfitting instrument.
# Prints optimized score, held-out score and corpus log-likelihood every run.
python scripts/search.py --seed 0 --width 3 --proposals 4 --out /tmp/searched.mid
# ->   optimized   mean total 2.3673   0.00 of 12 metrics out of band
# ->   held out    arch_score 0.083  z +0.12  100% in band   <- the canary
# ->   corpus LL   2.971 bits/note over 5 held-out folds, z -0.29
# One seed is not the result: the degradation below is a mean over 8.

# A candidate FAMILY, not one winner (Phase 5 asks for 12-18)
python scripts/search.py --family 12 --out-dir /tmp/family
# -> CANDIDATE FAMILY  12 of 12 requested, 12 attempts, 0 rejected

# Does the beam game its own objective? (it does -- see DECISIONS.md 12.6)
python scripts/search.py --measure-overfit 8

# What can and cannot be sampled from this corpus, and the cadence landings
python scripts/form.py --measure

# Which motif transformations does the corpus actually use? (four of eight)
python scripts/motif.py --measure

# Regenerate the legacy arrangement (hand-authored, not generated — see above)
python scripts/compose_v9.py data/track_v9.mid

# Regenerate targets.py from data/validated_midis/ (the only way targets.py
# should ever change — do not hand-edit the generated file)
python scripts/derive_targets.py
python scripts/derive_targets.py --check     # CI check: must be a no-op

# Ranked theory-analysis profile of a MIDI riff (Python ground truth)
python scripts/quirk_profile.py data/track_v9.mid

# Full test suite
pytest tests/ -q                              # 722 passed, 2 skipped

# The full gate -- suite + targets freshness + app freshness + compose + parity.
# Run this before every commit. CI only triggers on main and PRs, so on a
# feature branch this script is the only guardrail.
scripts/check.sh

# Build/refresh the double-clickable Mac app from the project's real targets
python3 scripts/build_app.py
```

`Music Generation Lab.app` (repo root) is a double-clickable macOS app with no
server/Node/CDN. It reads a copy installed to `~/Library/Application
Support/Music Generation Lab/` (Finder-launched unsigned apps can't read
`~/Desktop` under macOS TCC — verified directly). Rebuild after any change to
`targets.py`, `hitmetrics.py`'s weights, or the chord prior.

## File map — `scripts/`

| File | Role |
|---|---|
| `targets.py` | **Generated, do not hand-edit.** Single source of truth for target bands. Literal dict; imports nothing. |
| `derive_targets.py` | Regenerates `targets.py` from `data/validated_midis/`. All rationale/citations live here. |
| `hitmetrics.py` | Core scorer. 34 metrics in 3 roles, imports `targets.py` directly. |
| `compose_v9.py` | Legacy composer — hand-authored note tables. Superseded for melody by `melody_gen.py`; still the only thing that writes drums, bass and a full arrangement. |
| `compose_v8.py` | `compose_v9`'s predecessor; kept for its historical scoring record. |
| `voice_leading.py` | DP chord-voicing engine (register-aware, low-interval-limit table). Used by `compose_v8/v9`. |
| `corpus_stats.py` | Batch MIDI analysis + percentile/CI summarization; used by `derive_targets.py`. |
| `fetch_theorytab.py` → `hookpad_to_midi.py` → `qc_theorytab.py` | Corpus acquisition: pull Hooktheory Theorytab JSON, convert to MIDI, QC-gate. Output: `data/validated_midis/`. |
| `build_chord_prior.py` | Builds `data/chord_prior_2020s.json`, an empirical chord-transition prior from the validated corpus. |
| `sheetsage_to_midi.py` / `expand_corpus.py` | Build the 1,144-song 1958–2022 historical corpus from a local SheetSage dataset (fit/holdout split, no fetching). |
| `search_objective.py` | **What a search optimizes** — band hinge + PPM plausibility, constraints as a hard gate. Deliberately separate from the reporting scorer. |
| `validate_holdout.py` | Scores a holdout split against `targets.py`; reports coverage/calibration error. Role-aware: constraints are excluded from calibration, since 100% is correct for them. |
| `corpus_align.py` / `riff_lift.py` | Build the pinned aligned-record contract (scale-degree/chord/metrical-position) from corpus data or a raw MIDI riff. |
| `nct_classify.py` | Classifies notes as chord tones or named non-chord-tones (passing, neighbor, suspension, appoggiatura, incomplete_neighbor, escape, anticipation, pedal) — **and reads backwards**: `resolution_options()` answers "which continuations would resolve this dissonance?", which is what makes it a generation constraint. |
| `melody_gen.py` | **The generator.** Rhythm first (five metrics in band by construction), then pitch from the PPM's scale-degree viewpoints behind hard filters. No hand-authored note tables — a test asserts it. Note durations are floored at the corpus's own shortest note (0.0938 s), not at the metric's 0.06 s pass/fail threshold — DECISIONS §13.7/§13.10. |
| `ic_profile.py` | **The deviation engine.** Measures the corpus's own per-phrase information-content shape and scores a candidate against it. Constrains *where* surprise lives, not how much. |
| `harmony_gen.py` | Samples a chord loop: proposes from the QC corpus's observed loops, selects with the Chordonomicon bigram prior, realises through the `voice_leading` DP. |
| `compose.py` | **The composer.** Whole songs: form → harmony → melody → development. A repeat is a function of its statement, not a second draw. Reports both Phase 4 exit criteria, re-derived from the output. |
| `search.py` | **The search.** Phase 5 beam over phrase slots (cutting only where the sampler already sees a phrase end), the OPTIMIZED/HELD-OUT metric split, the 5-fold held-out-PPM log-likelihood, and the candidate family. Reports the three Phase 5 numbers on every run — including when they say the beam is gaming. |
| `ear_check.py` | Phase 6.2: cuts the lowest-confidence corpus transcriptions into 30-second clips plus a listening sheet, so the corpus ear-check is small enough to actually run. Queue derived from `qc_crossval.json`, never typed out. |
| `listen_ab.py` | Phase 6.3: blind A/B of generated hooks against real choruses, normalised so the rendering carries no information (instruments, velocities, length, and register), audited at build time for statistics that separate the sides, scored against an exact binomial. |
| `form.py` | The song plan: section sequence (convention — the corpus has no playback order, and says so), lengths, and per-section-type cadence targets (corpus-measured). |
| `motif.py` | The transformation algebra, weighted by what the corpus does. Four devices implemented; inversion, retrograde and augmentation/diminution omitted **by measurement** — all 0.0%. |
| `norm_model.py` | `P(scale-degree \| chord, metrical position)`, Dirichlet-smoothed, with deviation reporting. |
| `rhythm_analysis.py` | Typed rhythm battery: metrical histograms, LHL/WNBD syncopation, grouping templates, swing. Supports 6/8, 12/8, compound meters — more than the generator does. |
| `schema_mine.py` | Mines recurring scale-degree/chord/metrical-position frames (Gjerdingen-style) from the corpus. |
| `ppm_surprisal.py` | Multi-viewpoint variable-order PPM model; per-note information content in bits. Python-CLI-only; never injected into the app. |
| `reduction.py` | GTTM/Schenkerian-lite structural-weight reduction; tags quirks structural vs. surface. |
| `quirk_profile.py` | Unified entry point over the six modules above; one comparable signed-z effect size per quirk. |
| `build_app.py` | Generates the standalone Mac app from `targets.py` (bands **and** derived weights) + `hitmetrics.py`'s chord-template constants + the chord prior. |
| `verify_app_parity.py` | Proves the app's JS scorer and `hitmetrics.py` agree on a real export. |
| `verify_theory_parity.py` | Proves the app's JS theory port and `quirk_profile.py` agree. |

The ten `targets_v3`–`v10` modules described in older docs no longer exist —
collapsed into `targets.py` + `derive_targets.py`. `compose_v4`–`v7` and their
target/track artifacts were deleted (recoverable from git history, see
[`DECISIONS.md`](DECISIONS.md)); `compose_v8.py`/`compose_v9.py` are the only
composer scripts left.

## Trust tiers and honest limitations

`targets.py`'s `TARGET_META[metric]['prec']` = mean(edge-CI width) / band
width — read it before trusting any band:

| `prec` | Meaning |
|---|---|
| < 0.50 | usable |
| 0.50 – 1.00 | weak |
| ≥ 1.00 | decorative — this sample size cannot resolve a band this narrow |

At the full-song unit (n=30), two metrics clear "usable":
**`hook_onset_fraction` (0.48)** and **`mean_chord_surprise` (0.49)**.
Everything else is weak (melody-shape and articulation metrics, 0.51–0.90) or
decorative (`n_unique_chords` 1.00). **Section-unit precisions are markedly
better** (0.10–0.54 at n=109 sections, most under 0.40) — that is the unit to
prefer, and it is the one the Phase 0 tempo-map fix repaired.

`chromatic_chord_share` (prec 1.47) is no longer scored at all. Its CI is half
again wider than its own band, and the corpus distribution is a spike at zero
with a thin tail, which no percentile band can describe — unfalsifiable by
construction rather than merely under-sampled. Same for `duration_s`, which
covered 10% of its own corpus because the corpus MIDIs are section excerpts and
the band is a full-track claim. Both are now `reported`.

Further limits, plain:

- **The ear-check is partial: 6 songs of 30, done 2026-08-02.** The six
  lowest-confidence transcriptions were played against their recordings and
  came back with no error found — verdict and its hedge recorded verbatim in
  `data/qc_report.md`. Run it yourself with `python scripts/ear_check.py
  --build --audio`. This matters because `data/qc_report.md`'s automated
  cross-validation can only prove the *conversion pipeline* is faithful to the
  Theorytab transcription; it cannot prove the transcription matches the
  recording, since Hooktheory's published stats come from the same crowd source
  (`qc_theorytab.py:809-816` states this itself). **The other 24 songs have
  still never been heard**, and six songs is evidence about six songs — so
  `targets.py` rests on six songs of direct evidence and 24 of machine
  cross-check.
- **Circularity is live out-of-sample.** A composite of 1.000 means a track
  sits inside every band built from the same process — not that it sounds
  like a hit. Re-measured against the 147-song out-of-sample holdout, **0 of
  147** real chart hits reach the hand-tuned demo's score. That holdout is now
  the project's headline number instead (see the top of this file). See
  [`DECISIONS.md`](DECISIONS.md) for the full analysis and why **holdout
  coverage / calibration error**, not composite score, is the proposed
  replacement headline number.
- **The app's JS scorer implements a subset of `targets.py`'s 28 metrics**
  (no dynamics/velocity port) and renormalizes over what it actually scores.

## What's next

Phases 0–5 are executed, Phase 5 on its second attempt and with three named
residuals. **Phase 6 is the ear check**, which has
never happened, which every automated gate in this repo is explicitly not a
substitute for, and which Phase 5's own result now argues for directly: a beam
that improves its objective while drifting away from the corpus on a metric it
cannot see is precisely the situation no further metric can adjudicate.

The open engineering items, smallest first: note-level refinement (the
hook-locking half is already satisfied by construction), and a search that beats
whole-section rejection sampling at an equal draw budget, which this one does
not.

[`ROADMAP.md`](ROADMAP.md) has the phased plan (fitness-function fixes →
package layout → a real generative core → form/motif → search →
non-circular validation → the app as a player, not a second engine) and an
honest assessment of which phases are engineering versus open research
problems. [`DECISIONS.md`](DECISIONS.md) has the durable findings — read it
before re-deriving something that has already been measured once.
