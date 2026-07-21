# targets_v5 -> targets_v6: bug fixes, not a routine recalibration

v6 exists because two real bugs were found and fixed in the pipeline, not
because more songs were fetched. **No song list was expanded** — the same
30-candidate `data/corpus_songlist.csv` was re-run through fetch -> convert
-> QC with two code fixes applied.

## Bug 1: the QC range gate was self-censoring its own corpus

`qc_theorytab.py`'s melody-sanity gate hard-rejected any song with
`pitch_range > 19 semitones`. That number came from pre-corpus literature
guesses, not measurement. Checking the 22 songs it rejected against
Hooktheory's own published `melody_range` for each song showed the
rejections were **not** transcription artifacts — they matched Hooktheory's
numbers exactly (Vampire A2-E5 = 31st, Flowers G2-A4 = 26st, Birds of a
Feather A3-F#5 = 21st, Dance the Night B2-B5 = 36st, etc. — 7/7 spot-checked
matched to the semitone).

Worse, this was silently self-reinforcing: 3 of targets_v5's 8 corpus songs
sat exactly at the 19st ceiling (A Bar Song, Paint the Town Red, Manchild).
A target range built from a sample that was pre-filtered to `<=19` can
never show a value above 19 — the v5 `pitch_range_semitones: (14, 19)`
target wasn't measuring what real hit melodies look like, it was measuring
what survived a threshold that assumed the answer in advance.

**Fix:** `range_plausibility_gate()` in `qc_theorytab.py` now cross-checks
computed range against Hooktheory's published `melody_range` (agreement,
within the existing 15% tolerance = genuine, regardless of absolute width).
Falls back to a generous 36-semitone/3-octave gross-artifact cap only when
Hooktheory has no published range for a song. This is a *more* precise
artifact detector than the flat cap (a real octave-jump bug would now be
caught by disagreeing with Hooktheory), while no longer rejecting real wide
vocal lines.

**Result:** 8/30 -> 22/30 pass the hard gates, with zero admitted on loosened
evidence — every newly-passing song's range was independently confirmed
against Hooktheory's own stats.

## Bug 2: pick_melody_track() ignored available ground truth

`hitmetrics.py`'s `pick_melody_track()` picked "highest mean pitch among
tracks with >=8 notes" as its melody guess, even though
`hookpad_to_midi.py` always names its melody track literally `"melody"`.
For 2 of the old 8 corpus songs (chord voicings that happened to sit higher
than the vocal line), this picked the wrong track. It was worked around
per-song for v5 (`melody_track=<index>` override) but never fixed.

**Fix:** the function now checks for a track named `"melody"` first, before
falling back to the pitch heuristic (which remains the correct behavior for
untagged MIDI, e.g. `extract_pipeline.py` output). This didn't change which
songs pass QC (QC already looked up the named track directly), but it means
ad-hoc `hitmetrics.py` runs on any Theorytab-derived MIDI are now correct
without needing to know about the bug.

## What changed in the numbers (n=8 -> n=22)

Statistic convention also changed: v5 used `[min, max]` because n=8 was too
small for percentiles to mean anything; n=22 supports the normal
`[p20, p80]` convention (real order statistics, trims outliers at both
ends).

| metric | v5 (n=8, min/max) | v6 (n=22, p20/p80) | note |
|---|---|---|---|
| pct_stepwise_or_repeat | 0.57 - 0.86 | 0.67 - 0.77 | tighter, as expected with p20/p80 vs min/max |
| pct_repeated_notes | 0.23 - 0.50 | 0.24 - 0.43 | tighter |
| **pitch_range_semitones** | **14 - 19** | **19 - 28** | **the bug-fix delta. Old ceiling is the new floor.** |
| mean_abs_interval | 1.40 - 2.41 | 1.83 - 2.41 | tighter |
| arch_score | -0.13 - 0.27 | -0.12 - 0.27 | essentially unchanged |
| leap_anomaly_count (derived, projected onto track_v5.mid's 392 notes) | 21 - 83 | 29 - 67 | tighter, same rate-normalization method |
| syncopation_index | 0.22 - 0.48 | 0.22 - 0.35 | tighter |
| mean_chord_surprise | 2.42 - 6.10 | 2.79 - 5.75 | tighter |
| n_unique_chords | 2 - 6 | 4 - 6 | tighter |
| chromatic_chord_share | 0.00 - 1.00 | 0.00 - 0.89 | still wide, still low-confidence, no longer the full unit interval |

tempo_bpm, duration_s, time_to_first_hook_s, hook_occurrences, onset_density
unchanged — Theorytab MIDIs are still verse+chorus excerpts (~50-140s), not
full songs, so those five still can't be corpus-measured. Same reasoning as
v5, restated in `targets_v6.py`'s header.

## Effect on the current composition (and its resolution)

`data/track_v5.mid` (unchanged file, scored against the new targets and the
new default empirical CHORD_PRIOR — see `hitmetrics.py`'s
`_load_default_chord_prior()`):

| metric | value | v6 target | v5 verdict | v6 verdict |
|---|---|---|---|---|
| pitch_range_semitones | 17 | 19-28 | pass (14-19) | **fail — below new floor** |
| arch_score | -0.14 | -0.12-0.27 | fail (-0.13 floor) | fail (-0.12 floor, same miss) |
| syncopation_index | 0.377 | 0.22-0.35 | pass (0.22-0.48) | **fail — above new ceiling** |
| mean_chord_surprise | 2.74 (old hand-guessed prior) | 3.14-4.41 (new empirical prior) | pass (2.42-6.10, old prior) | **pass — 3.22, no composition change needed** |

Composite: 0.998 (v5, old target/prior) -> 0.956 (track_v5.mid re-scored
against v6 targets + empirical prior) — 3 real near-misses, not 4;
`mean_chord_surprise` turned out to be a prior-choice artifact, not a real
melody/chord problem.

**Resolved in `scripts/compose_v6.py`.** Per guardrail #2, every fix below
is a composition change, not a target change:
- `pitch_range_semitones`: VERSE_A/VERSE_B/BRIDGE's low dip lowered
  55 -> 52 (widens range without adding a new leap; raising HOOK's peak was
  tried first and rejected because it created a new >=5-semitone interval
  at every hook occurrence, breaking `leap_anomaly_count`'s own ceiling).
- `arch_score`: one of BRIDGE's 4 repeated dip-then-rise phrases replaced
  with a plain ascending contour (`BRIDGE_ASC`), moving the mean from
  -4/28 to -3/28 — 3/4 bridge reps are still anti-arch, so the original
  "not every phrase arches" intent survives.
- `syncopation_index`: the specific weak-beat onset positions contributing
  the most weighted syncopation events (computed directly from
  `hitmetrics.py`'s own weighting, not guessed) were snapped a half-beat
  closer to the downbeat across HOOK/VERSE_A/VERSE_B/BRIDGE.

Result: `data/track_v6.mid`, composite **0.999** on the 15 melody/chord
metrics — see `data/track_v6_score.txt` and `compose_v6.py`'s header for the
full per-metric accounting.

## Drums added (4 metrics, literature/convention provenance)

Separately from the melody/chord retune above, `hitmetrics.py` gained 4 drum
metrics (`kicks_per_bar`, `snare_backbeat_score`, `hihat_regularity`,
`drum_syncopation_index`) — see `drum_metrics()`'s docstring. These are
**not** corpus-hooktheory: Hooktheory Theorytab has no drum data at all, so
there's nothing in `validated_midis/` to derive a drum target from. The
ranges are grounded in general pop/EDM production convention instead
(backbeat snare, four-on-floor-or-similar kick, straight hi-hat
subdivision), weighted lower than the corpus-backed metrics (.03 each vs.
up to .1232) to reflect that lower confidence. `track_v6.mid`'s existing
hand-authored drum pattern passed all 4 with no composition change needed.
**Composite with drums included: 1.000, all 19 metrics pass.**

## Confidence read

Same caveat as v5, weaker now than before: n=22 is a real improvement over
n=8, but still small relative to the true population of "2020s pop hits."
`chromatic_chord_share` in particular remains flagged low-confidence (its
p20/p80 span is still nearly the full observable range). Treat v6 as a
materially better-grounded floor, not a finished calibration.
