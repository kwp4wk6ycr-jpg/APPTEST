# Era contrast: 2016-2020 mainstream pop vs. 2023-2025 Gen Z hits

## Data sources

- **2016-2020 corpus (n=141 songs)**: derived from the open [SheetSage /
  HookTheory research dataset](https://github.com/chrisdonahue/sheetsage)
  (`Hooktheory.json`, ~26k crowd-sourced Hooktheory TheoryTab annotations,
  released by Donahue, Thickstun & Liang, *"Melody transcription via
  generative pre-training,"* ISMIR 2022). Licensed
  **CC BY-NC-SA 3.0** — non-commercial use, share-alike, attribution
  required; do not redistribute derived MIDI/JSON outside that license.
  Filtered to entries tagged `AUDIO_AVAILABLE` + `MELODY` + `HARMONY`,
  excluding `TEMPO_CHANGES` (per the dataset card's own recommendation),
  requiring a `REFINED_ALIGNMENT` beat→seconds mapping, then cross-referenced
  by artist/title against Billboard Year-End Hot 100 lists for 2016-2020
  (obtained via Wikipedia) to keep only mainstream chart hits rather than
  obscure crowd submissions. 16,266 dataset entries passed the tag filter;
  matching against the 500 Billboard year-end slots (100/year x 5 years)
  yielded **141 unique matched songs** (several Billboard songs had multiple
  competing TheoryTab annotations — the one with the most melody notes was
  kept per song). Converted to MIDI with the new
  `scripts/sheetsage_to_midi.py`.
- **2023-2025 corpus (n=8 songs at time of this report)**:
  `data/validated_midis/`, built in parallel by another agent from live
  Hooktheory/Hookpad data via `scripts/hookpad_to_midi.py`. This corpus was
  still being populated while this report was generated — **8 songs is far
  short of a usable comparison sample**. Re-run `scripts/corpus_stats.py
  --midi-dir data/validated_midis` once that corpus is larger (aim for
  n>=30, ideally matching the ~141 scale of the 2016-2020 side) and update
  the table below.

## IMPORTANT schema-mapping caveats (read before trusting any duration-based row)

1. **`tempo_bpm` is not meaningful for the 2016-2020 corpus.** The SheetSage
   dataset annotations carry no tempo/meter-change list — only a per-song
   beat→seconds alignment array, which `sheetsage_to_midi.py` uses directly
   to place note onsets in real time. No MIDI tempo meta-events are derived
   from that alignment, so every converted file reports the constructor's
   flat 120bpm default regardless of the song's actual tempo. `tempo_bpm` is
   included in the table for completeness but should be **ignored entirely**
   for the 2016-2020 side.
2. **`duration_s`, `time_to_first_hook_s`, and `hook_occurrences` likely
   understate real full-song values for the 2016-2020 corpus.** Many
   Hooktheory TheoryTab annotations cover only part of a song (e.g. a verse
   + chorus, not the full ~3:00 track) — the 2016-2020 median `duration_s`
   here is 67s vs. a real median pop-song length of ~200s. The live
   2023-2025 pipeline explicitly stitches multiple sections into a
   full-song-length MIDI, so its `duration_s` values are more realistic. This
   makes the two corpora **not directly comparable** on any duration-anchored
   metric. Treat the melody-shape, rhythm-density, and harmony metrics below
   as the reliable comparison; treat the three duration-dependent rows as
   unreliable / apples-to-oranges.
3. Both corpora estimate chords from rendered note content via
   `hitmetrics.py`'s triad-template matcher (not ground-truth roman numerals
   from either dataset), so `mean_chord_surprise` / `n_unique_chords` /
   `chromatic_chord_share` are subject to the same estimation approach on
   both sides — that part of the comparison is apples-to-apples.
4. Melody pitch is reconstructed as `60 + pitch_class + 12*octave` for the
   SheetSage side (absolute pitch class, no key-relative scale degree in
   that schema) vs. `60 + tonic_pc + scale_degree_semitones + 12*octave` for
   the live Hookpad side (key-relative). Both resolve to the same absolute
   MIDI pitch convention, so interval-based melody-shape metrics
   (`pct_stepwise_or_repeat`, `mean_abs_interval`, `leap_anomaly_count`,
   `pitch_range_semitones`, `arch_score`) should be comparable.

## Per-metric distributions

All values are corpus percentiles from `scripts/corpus_stats.py --midi-dir`.
n=141 (2016-2020) vs. n=8 (2023-2025, partial/in-progress corpus).

| metric | 2016-2020 median [p20,p80] | 2023-2025 median [p20,p80] (n=8, provisional) | reliable comparison? |
|---|---|---|---|
| pct_stepwise_or_repeat | 0.73 [0.58, 0.85] | 0.79 [0.70, 0.84] | yes |
| pct_repeated_notes | 0.29 [0.13, 0.48] | 0.36 [0.23, 0.42] | yes |
| pitch_range_semitones | 11.0 [7.0, 15.0] | 17.0 [14.4, 19.0] | yes |
| mean_abs_interval | 2.04 [1.49, 2.58] | 1.80 [1.51, 2.28] | yes |
| leap_anomaly_count | 5.0 [2.0, 10.0] | 15.5 [10.2, 21.6] | yes |
| arch_score | 0.0 [0.0, 0.5] | 0.0 [0.0, 0.12] | yes |
| syncopation_index | 0.55 [0.45, 0.66] | 0.29 [0.23, 0.42] | yes |
| tempo_bpm | 120.0 [120.0, 120.0] | 125.5 [115.2, 156.2] | **no — see caveat 1** |
| onset_density | 0.88 [0.45, 1.45] | 2.31 [1.47, 2.62] | yes, but affected by segment-length differences too |
| mean_chord_surprise | 4.06 [2.52, 6.11] | 3.91 [2.58, 5.63] | yes |
| n_unique_chords | 4.0 [3.0, 4.0] | 4.0 [3.4, 5.0] | yes |
| chromatic_chord_share | 0.42 [0.0, 1.0] | 0.27 [0.0, 0.83] | yes |
| time_to_first_hook_s | 48.27 [16.62, 74.81] | 2.9 [0.9, 27.3] | **no — see caveat 2** |
| hook_occurrences | 2.0 [2.0, 4.0] | 4.0 [3.4, 5.6] | **no — see caveat 2** |
| duration_s | 67.34 [36.69, 98.6] | 73.88 [51.48, 92.89] | **no — see caveat 2** |

## Honest summary

**Sample-size reality check first**: the 2023-2025 side has only 8 songs
against 141 on the 2016-2020 side. Eight songs is not enough to characterize
"Gen Z hits" as a population — percentiles computed from 8 points are noisy
and could easily shift with the next handful of songs added to
`data/validated_midis/`. Nothing below should be read as a statistically
significant finding; no hypothesis test was run, and none would be
trustworthy at n=8 regardless. These are **descriptive observations only**,
offered as a starting hypothesis for re-examination once the live corpus
grows.

With that caveat central, on the metrics judged reliable for comparison
above (melody-shape and chord metrics, not the duration-anchored ones):

- **Pitch range and leap anomalies are both notably higher** in the small
  2023-2025 sample (median range 17 semitones / ~15 leaps) than 2016-2020
  (median range 11 semitones / ~5 leaps). If this held up with more data, it
  would suggest recent hits use wider melodic range and more frequent
  large leaps rather than narrower, more stepwise motion — the opposite of
  a "simpler for short attention spans" narrative. But at n=8 this could
  easily be an artifact of which 8 songs happened to be transcribed first.
- **Syncopation is notably lower** in the 2023-2025 sample (median 0.29)
  than 2016-2020 (median 0.55). This cuts against an assumption that newer
  hits lean into groove/syncopation more; again, not enough data to trust.
- **Stepwise/repeated-note share and mean chord surprise look similar**
  across both eras (0.73 vs 0.79 stepwise share; 4.06 vs 3.91 bits chord
  surprise) — on the current small sample there's no visible shift in
  "singability" or harmonic surprise.
- **Onset density is higher** in 2023-2025 (median 2.31 vs 0.88 notes/sec),
  but this metric is likely inflated by the duration/segment-length
  difference described in caveat 2 (shorter excerpts can show locally denser
  passages), so treat this one with extra suspicion even relative to the
  other n=8-limited rows.

## Bottom line on the research question

The data collected here is **not yet sufficient to answer** "did melody
shape actually shift for Gen Z hits, or would the same targets describe
2016-2020 pop?" The 2016-2020 side is solid (n=141, real Billboard hits,
melody-shape metrics likely reliable). The 2023-2025 side is far too small
(n=8) to draw any conclusion, provisional or otherwise — the directional
notes above (wider pitch range / more leaps / less syncopation in the small
sample) are only worth re-checking once `data/validated_midis/` reaches a
comparable scale (n>=30-50 minimum), at which point re-running:

```
python scripts/corpus_stats.py --midi-dir data/validated_midis --json reports/era2023_2025_persong.json
```

and regenerating this table is the natural next step. The 2016-2020 corpus
and `scripts/sheetsage_to_midi.py` built here do not need to be redone —
only the 2023-2025 side needs more songs before a real comparison is
possible.

## Files produced

- `data/sheetsage/Hooktheory.json(.gz)` — full downloaded dataset (CC
  BY-NC-SA 3.0, cite Donahue et al. ISMIR 2022 per above)
- `scripts/sheetsage_to_midi.py` — new standalone converter, does not modify
  `scripts/hookpad_to_midi.py`
- `data/sheetsage/midis_2016_2020/` — 141 converted MIDI files (+ this
  report references them via `reports/era2016_2020_persong.json`)
- `reports/era2016_2020_persong.json` — full per-song `hitmetrics.py` output
  for the 2016-2020 corpus
- `reports/era2023_2025_persong.json` — full per-song `hitmetrics.py` output
  for the (currently 8-song, in-progress) 2023-2025 corpus
- `reports/era_contrast.md` — this file
