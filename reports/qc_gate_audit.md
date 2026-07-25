# QC gate audit: the corpus was selected by taste, not by quality

`scripts/qc_theorytab.py` decides which crowd-transcribed Hooktheory songs become
the calibration ground truth for every `targets_*.py` band in this project. Two
of its gates were not measuring transcription quality. They were measuring
**what kind of song it was**, and excluding a coherent musical class as a result.

This is the same failure mode README "Known issues" already records once — the
`pitch_range > 19` gate that self-censored `targets_v5.py` by construction — and
the same one README guardrail #2 explicitly warns about: *"gates that quietly
narrow a target by pre-filtering the sample that feeds it."* It recurred in a new
place, and this audit removes it.

Result: **22/30 → 30/30 hard-pass**, with every one of the 8 newly-admitted songs
passing on *positive independent evidence*, not on a weakened threshold. The
distinction is made explicit per song below, because it is the entire point.

---

## 1. The governing principle, now written into the script

> A hard gate may only detect a **transcription artifact** — evidence that the
> rendered MIDI does not faithfully represent the transcription it came from.
> A hard gate may **not** encode **musical taste**.

Any threshold expressing what a song *should* sound like — how busy, how fast,
what it calls its sections — pre-filters the sample that calibrates the targets,
and narrows every downstream band by exactly the amount it excludes. The
enumerated artifact modes a gate is allowed to detect:

| # | Artifact mode | Detected by |
|---|---|---|
| A1 | Conversion failure / empty melody | conversion + `n_notes` |
| A2 | Octave, key or scale-degree rendering error | published-range cross-check |
| A3 | Notes dropped or doubled in conversion | published-spacing cross-check |
| A4 | Truncated / single-fragment transcription | section coverage, `n_notes` |
| A5 | Wrong time base (tempo/meter misread) | BPM advisory + spacing (beat domain) |
| A6 | Sample too small for a stable per-song statistic | `n_notes >= 40` |
| A7 | Unvetted single-author transcription | contributor count (soft) |

---

## 2. Gate-by-gate: old rule, new rule, derivation

### Gate A — melody density → **note spacing** (the big one)

| | Rule |
|---|---|
| **Old** | HARD FAIL unless `1.5 <= notes_per_second <= 5.0` |
| **New** | HARD FAIL unless mean inter-onset interval (in **beats**) agrees with Hooktheory's own published `beats_per_note` within **30%**. No absolute density bound at all. |

**Why the old rule was illegitimate.** It has no stated provenance anywhere in
the code — it is an unsourced constant. It rejected **6 of the 8** failures, and
those six are not a random scatter of bad transcriptions; they are a *genre*:

| Song | old notes/s | song type |
|---|---|---|
| What Was I Made For? | 0.85 | ballad |
| Beautiful Things | 0.87 | ballad (6/8) |
| Ordinary | 0.92 | ballad (12/8) |
| Die With a Smile | 0.98 | slow duet (6/8) |
| End of Beginning | 1.31 | mid-tempo indie |
| Kill Bill | 1.42 | half-time R&B |

The gate encodes "busy uptempo pop" as the definition of a valid hit and excludes
sparse-delivery hits **as a class**. Worse, `notes/second` is not even a property
of the *transcription*: it is a property of the transcription **times the
tempo**. Re-notating identical music at half the tempo halves the measured
density. A quality gate whose verdict changes when you renotate the same music
is not measuring quality.

**Why the new rule is a strictly better artifact detector.** It asks the question
the old one pretended to ask — "did this transcription keep the right number of
notes on the right grid?" — by cross-checking against a number Hooktheory
publishes independently, exactly as the v5→v6 fix did for pitch range. It works
in the **beat domain**, so it is tempo- and meter-invariant by construction and
cannot express a genre preference.

**Derivation of the 30% tolerance** (from error modes, *not* fitted to make songs pass):

- Two independent estimates of the *same* transcription's spacing — our
  per-section mean IOI vs Hooktheory's published `beats_per_note` — agree to
  within **15.2%** across all 30 candidates (median ~3%). That residual is
  estimator-method noise (we pool IOIs within sections; Hooktheory's exact
  aggregation across section tabs is unpublished).
- A real note-count artifact moves spacing far more: dropping 1-in-3 notes is
  **+50%**, dropping every other note **+100%**, doubling notes **−50%**.
- Any threshold in (16%, 50%) separates honest method-noise from real artifacts.
  **0.30** sits mid-gap — ~2× the largest honest deviation, well below the
  smallest artifact deviation.

**This is not a loosening — it is 1.7× tighter on average.** Translating both
rules into the same units (admissible beats/note window per song):

| | mean admissible window width |
|---|---|
| old `1.5–5.0 notes/s` | 0.87 beats/note |
| new published cross-check | 0.50 beats/note |

The new gate is narrower for **25 of 30** songs. The 5 where it is wider
(Die With a Smile, Ordinary, What Was I Made For?, Beautiful Things, Vampire)
are precisely the slow/compound-meter songs where the old window was narrow
*only because the tempo was low* — the clearest possible demonstration that the
old window's width tracked tempo rather than evidence.

A wide fallback (`0.1–8.0` beats/note, flagged low-confidence) applies only when
no published statistic exists; it catches degenerate dumps, never a genre.

### Gate B — section coverage: names → **content**

| | Rule |
|---|---|
| **Old** | HARD FAIL unless some section's *name* regex-matched `verse` **and** some section's name matched `chorus`, each carrying notes |
| **New** | HARD FAIL unless **≥2 sections carry melody notes**. Section names are never inspected. |

**Why the old rule was illegitimate.** It tested transcriber vocabulary and song
form, neither of which is a transcription-fidelity property:

- **Not Like Us** (`Intro`, `Verse`): rap with no sung chorus fails **by
  construction**. The corpus structurally excluded a dominant genre of the target era.
- **Exes** (`Pre-Chorus`, `Chorus`, `Chorus Lead-Out`): rejected because the
  transcriber never typed the literal word "Verse". A **labeling artifact**.
- **What Was I Made For?** (`Intro and Verse`, `Verse`): no section named chorus.
- It was also internally incoherent: `"Pre-Chorus"` *substring-matches* `chorus`,
  so `"Verse and Pre-Chorus"` satisfied **both** requirements from a single
  section (Flowers, Dance The Night, Yes And? all passed this way), while Exes'
  explicit `Chorus` could not satisfy the verse half.

**Derivation of the new rule.** The gate's one legitimate purpose is A4: ensure
the excerpt is a multi-part song *sample*, not a single looped phrase. That is
measurable from content. `>=2` is the minimum at which contrast can exist at all.

A deliberate scope decision: requiring specific *roles* (a verse AND a chorus) is
a **sampling-design** choice, not an artifact check — it changes what the corpus
represents, not whether a transcription is accurate. Rather than silently
excluding songs for it, the per-section note counts are now **reported** in
`data/qc_report.md` so the targets owner can stratify or weight deliberately.

### Gate C — BPM: hard → **advisory**, and meter-aware

| | Rule |
|---|---|
| **Old** | HARD FAIL if manifest row 0's BPM missed metadata BPM at folds {×1, ×2, ÷2}, tol 8% |
| **New** | **Advisory only.** Checks *every* section's own tempo; licenses {×1, ×2, ÷2} always, plus the compound-meter 3:2 folds **only when that section's meter is actually compound**. |

Two independent defects:

1. **Compound-meter blindness.** Beautiful Things' chorus is 6/8 notated at 70
   dotted-beats; published BPM is 105. `105 × 2/3 = 70` **exactly** — a correct
   transcription, failed because the fold set only knew binary folds. The 3:2
   fold is licensed *only* for genuinely compound meters (`beatUnit == 3` or
   `numBeats` divisible by 3), so it cannot silently widen the check for 4/4 songs.
2. **First-section-only.** It read `rows[0]["bpm"]`, so a song with a genuine
   metric modulation was judged solely on whichever section happened to be first.

**Why demote to advisory.** Tempo feeds **no corpus-derived target**. Every band
in `targets_v7.py` is pitch-based or beat-relative (`pct_stepwise_or_repeat`,
`pitch_range_semitones`, `arch_score`, `syncopation_index`, the harmony metrics
…); `tempo_bpm` and `duration_s` are explicitly *not* corpus-measured because
Theorytab entries are excerpts. A disagreement with an external BPM database
therefore invalidates nothing that is actually measured — and the metadata is
itself often low-confidence (`seed_corpus_metadata.csv` marks several
`confidence: low`, and 14/30 songs have no metadata BPM at all, so the gate was
already inoperative for nearly half the sample).

It is retained as an advisory because it is the *only* check that compares the
transcription against something outside Hooktheory (see §4). **After the fix,
all 16 songs with metadata BPM match — zero mismatches.**

### Gate D — pitch range (unchanged, verified)

Retained from v6: computed span vs Hooktheory's published `melody_range`, 15%
tolerance, 36-semitone gross-artifact fallback. Independently re-verified during
this audit at a stronger standard than the gate itself applies: comparing
**absolute endpoints** rather than span, our render matches Hooktheory's published
low *and* high note **exactly for 29/30 songs** (Pink Pony Club is +1 semitone at
the top, explained by its page statistics covering fewer section tabs). No octave
or key-rendering errors exist anywhere in the corpus.

### Gate E — soft flags

- **Voice register** (≥80% in C3–A5): unchanged but noted as taste-adjacent; it
  fired on zero of 30 songs and is structurally near-impossible to trip for this
  source, since `hookpad_to_midi.py` names the melody track explicitly.
- **Cross-validation**: the old density arm compared notes/second against
  `bpm/(60 × beats_per_note)`. That was a **definitional error** —
  `beats_per_note` is note *spacing*, and the comparison also used the wrong
  per-section tempo, producing **10 spurious mismatch flags including on passing
  songs** (Espresso "48% off", Kill Bill "52% off"). Corrected to the beat-domain
  comparison; now also reports interval- and duration-histogram agreement and
  published note count.
- **Trust**: now reads `data/qc_contributor_cache.json` **offline by default**
  (the old version re-fetched 30 pages from hooktheory.com on every run);
  `--online` re-fetches on a cache miss.

---

## 3. Per-song status changes — *gate was WRONG* vs *gate was RELAXED*

All 8 changes are **no → YES**. No song lost its place. The test applied to each:
*does it now pass because a gate was measuring the wrong thing, or because a
threshold was moved to admit it?*

Every newly-admitted song matches Hooktheory's published melody range **exactly
(0.0% off)** and its published note count **exactly (0.0% off)**, and clears the
spacing check with large margin against a 30% tolerance.

| Song | Old failure | Verdict | Positive evidence for admission |
|---|---|---|---|
| **Ordinary** | density 0.92 | **Gate was WRONG** | spacing **0.6%** off published; range exact; duration histogram identical (L1 0.000); BPM matches. Confidence **0.93** — tied 5th of 30. |
| **Kill Bill** | density 1.42 | **Gate was WRONG** | spacing **3.3%** off; range exact; duration histogram identical; 7 contributors. Confidence **0.94** — **3rd of 30**. |
| **Die with a Smile** | density 0.98 | **Gate was WRONG** | spacing **3.8%** off; range exact; 9 contributors (most-vetted song in the set); n=455, the largest sample. Confidence 0.88. |
| **Beautiful Things** | density 0.87 **and** BPM | **Gate was WRONG (both)** | spacing **5.0%** off; range exact. BPM: its 6/8 sections are notated at 70 dotted-beats, and `105 × 2/3 = 70` exactly — the same pulse as the published 105, via the compound-meter fold the old gate could not express. The *transcription was right and the gate had no way to say so*. Confidence 0.82. |
| **End of Beginning** | density 1.31 | **Gate was WRONG** | spacing **10.4%** off; range exact; 5 contributors. Confidence 0.84. |
| **What Was I Made For?** | density 0.85 **and** section names | **Gate was WRONG (both)** | spacing **14.5%** off (within 30% tol, but the *largest* deviation in the corpus); range exact. **Weakest admission — ranked #1 in the human review queue.** Confidence 0.52. |
| **Not Like Us** | section names (`chorus_notes=0`) | **Gate was WRONG** | Rap with no sung chorus. 2 sections carry melody; spacing **2.5%** off; range exact; duration histogram identical; n=44 clears the unchanged `>=40` floor. Confidence 0.82. |
| **Exes** | section names (`verse_notes=0`) | **Gate was WRONG** | Pure labeling artifact — sections are Pre-Chorus/Chorus/Chorus-Lead-Out. 3 sections carry melody; spacing **7.4%** off; range exact; duration histogram identical. Sole caveat is pre-existing and unchanged: **1 contributor, low-trust** — queued for review. Confidence 0.65. |

**Was anything admitted on relaxed evidence? No.** The audit trail:

- `n_notes >= 40` — **unchanged**. Not Like Us (n=44) is the only song near it and
  clears it on the old rule.
- Pitch range check — **unchanged** (15% tolerance, same as v6).
- Section coverage — **not loosened but redirected**: it stopped testing a
  property (names) that was never evidence of anything, and now tests content.
  No song passes it with fewer than 2 note-carrying sections.
- Density → spacing — **tightened** (1.7× narrower admissible window on average,
  narrower for 25/30 songs) *and* re-anchored to an external published value.
- BPM → advisory — the only genuine relaxation, justified because the quantity
  gates nothing that is measured; and after the meter fix it would have excluded
  nobody anyway (0 mismatches across all 16 songs with metadata).

Sanity check on the claim that the excluded songs were not simply worse:
the 8 newly-admitted songs have a **median confidence of 0.83** against **0.86**
for the incumbent 22 — closely comparable, with Kill Bill (0.94) ranking **3rd of
30** and Ordinary (0.93) tied **5th of 30** on the automated evidence. The songs
the old floor threw away were not lower-quality transcriptions; several are among
the best-corroborated in the corpus.

---

## 4. The ear-check: unresolved, and now honestly labelled

`data/qc_report.md` declared an *"Ear-check (MANDATORY manual verification)"*
section containing **434 per-note checkboxes**. **Zero were ever ticked**, while
the corpus was treated downstream as validated ground truth — and README
guardrail #1 names ear-verification as the step *"both prior audio-transcription
attempts skipped and died from skipping."*

**I cannot listen to audio, and I did not tick any box.** Instead:

1. **The report now states plainly, in its own heading, that the corpus is
   `UNVERIFIED BY EAR`.** A regression test (`test_ear_check_boxes_are_not_silently_ticked`)
   asserts no `[x]` can ever appear without a human.
2. **The 434 checkboxes are deleted, not re-emitted.** An un-actionable 434-row
   checklist is precisely what produced a silent, permanently-unmet gate.
3. **An automated substitute ships** (`data/qc_crossval.json`), and a **6-song
   prioritized review queue** replaces the checklist.

### What the substitute proves — and what it cannot

It compares our rendered MIDI against Hooktheory's independently published page
statistics: melody range (absolute endpoints), `beats_per_note` spacing, the
melodic-interval histogram, the note-duration histogram, and the published note
count; plus contributor counts and the external-metadata tempo check.

**It PROVES** the conversion pipeline is faithful: scale-degree arithmetic,
key/mode handling, octave placement and the beat grid are all independently
corroborated (pitch endpoints exact on 29/30; note counts exact on 28/30;
spacing within 15.2% on 30/30). Notes dropped or doubled in conversion would be
caught.

**It does NOT prove the transcription matches the recording.** Hooktheory's
published statistics are computed from the *same community transcription* we
downloaded, so agreement is **not independent evidence about the record** — a
transcriber who heard the chorus a third too low would produce a tab whose
published statistics agree perfectly with our render of it. Only three weak,
indirect signals bear on transcription-vs-recording at all: contributor count
(crowd redundancy), the external BPM check, and the presence of a YouTube sync
offset. **None substitutes for listening.**

### The queue (in `data/qc_report.md`)

| # | Song | Conf | Why it is worth a human ear |
|---|---|---|---|
| 1 | What Was I Made For? | 0.52 | largest spacing deviation in the corpus (14.5%) |
| 2 | Golden | 0.53 | **47% of notes have off-grid durations** — a genuine rhythm-reading smell, found by this audit |
| 3 | Too Sweet | 0.60 | 229 notes rendered vs 193 published |
| 4 | Stick Season | 0.64 | single contributor — no second opinion exists |
| 5 | Pink Pony Club | 0.64 | 349 vs 246 notes; only song whose range endpoint disagrees |
| 6 | Exes | 0.65 | single contributor |

Note that **4 of the 6 lowest-confidence songs were in the original 22** — the
old gates were not merely excluding good songs, they were also failing to
surface the weakest transcriptions they had already admitted.

---

## 5. New corpus membership (for the targets owner)

**30/30 candidates pass. `data/validated_midis/` now holds 30 songs (was 22).**
Targets have **not** been regenerated — `corpus_stats.py` / `targets_v9.py` are
owned elsewhere.

Newly added (8): Beautiful Things · Die with a Smile · End of Beginning · Exes ·
Kill Bill · Not Like Us · Ordinary · What Was I Made For?

Retained (22): A Bar Song (Tipsy) · Apt. · Birds of a Feather · Cruel Summer ·
Dance The Night · Espresso · Flowers · Golden · Good Luck Babe! · Greedy ·
Houdini · I Had Some Help · Lose Control · Manchild · Paint the Town Red ·
Pink Pony Club · Please Please Please · Stick Season · Too Sweet ·
Training Season · Vampire · Yes, And?

Removed: **none.**

### Expected target movement (informational — re-derive properly)

Recomputed p20/p80 over n=22 vs n=30 under the current `hitmetrics.py`:

| metric | n=22 | n=30 | band width |
|---|---|---|---|
| pct_stepwise_or_repeat | 0.67 – 0.77 | 0.66 – 0.80 | +25% |
| pct_repeated_notes | 0.24 – 0.43 | 0.24 – 0.44 | +7% |
| pitch_range_semitones | 19.0 – 28.4 | 18.6 – 26.6 | −15% |
| mean_abs_interval | 1.83 – 2.41 | 1.81 – 2.41 | +3% |
| arch_score | −0.06 – 0.18 | −0.02 – 0.18 | −19% |
| leap_anomaly_count | 4.0 – 7.0 | 3.8 – 7.0 | +7% |
| syncopation_index | 0.22 – 0.35 | 0.21 – 0.34 | +1% |
| mean_chord_surprise | 3.25 – 4.31 | 3.20 – 4.35 | +9% |
| n_unique_chords | 3.2 – 6.0 | 4.0 – 6.0 | −29% |
| chromatic_chord_share | 0.00 – 0.79 | 0.00 – 0.82 | +4% |

**Honest read: the bands move less than the severity of the bug suggests.**
Eight songs on a base of 22 is not enough to reshape a p20/p80 range, and several
bands *narrow*. The win here is **legitimacy and sample size (+36%)**, not a
dramatic recalibration — and this audit **does not** resolve the separate,
larger finding that these targets are 2–3× too narrow against real Billboard
hits. That remains open and is not fixable by de-biasing a 30-song gate.

---

## 6. Reusability for the SheetSage expansion

The corrected gates are importable and are not hardwired to the 30-song list:
`section_coverage_gate` never reads names, and `spacing_gate` /
`range_plausibility_gate` degrade to explicitly-flagged low-confidence fallbacks
when no published Hooktheory statistic exists — which will be the common case for
the 26,175-entry local SheetSage corpus. **Caveat for that pipeline:** with no
published statistics, the two strongest artifact detectors fall back to wide
gross-artifact bounds. Those entries should be treated as a lower-evidence tier,
not silently pooled with cross-validated ones.

---

## 7. Verification

- `tests/test_qc_theorytab.py` — **31 new tests**, including explicit
  anti-genre-bias property tests: `test_spacing_gate_is_tempo_invariant`,
  `test_spacing_gate_admits_a_slow_sparse_ballad`,
  `test_section_coverage_is_indifferent_to_section_names`,
  `test_melody_sanity_has_no_absolute_density_floor`, plus regression tests
  asserting the 6 density-rejected and 2 name-rejected songs are admitted and
  that every admitted song carries affirmative published evidence.
- Full suite: **304 passed, 1 skipped, 1 xfailed.**
- No network access; no targets regenerated; no files outside this audit's
  ownership modified.
