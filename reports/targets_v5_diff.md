# targets_v4 → targets_v5 diff report

Corpus: `data/validated_midis/` — 8 QC-validated Hooktheory Theorytab songs
(A Bar Song (Tipsy), Lose Control, Paint the Town Red, Manchild, Apt.,
Stick Season, Houdini, I Had Some Help). n=8. **These MIDIs are Theorytab
"tab view" excerpts (verse+chorus slices, 51-103s each — see per-song table
below), not full-song transcriptions.** That shapes several judgment calls
below.

## Statistic used: [min, max], not [p20, p80]

`corpus_stats.py`'s default is `[p20, p80]`. At n=8 that is two
numpy-interpolated order statistics with no real distributional meaning,
and it can exclude a real validated song's own value from its "target"
range — exactly the "narrow the target until something looks clean"
failure mode this project has already been burned by (in the opposite
direction — widening — twice). So targets_v5.py reports **[min, max]** of
the 8 observed values instead: the literal envelope of what was measured,
no more, no less. Read every "corpus-hooktheory" row below as **wide,
provisional, n=8** — not a settled calibration.

## New finding: melody-track auto-detection bug (2/8 songs)

Before computing anything, cross-validating each song's `n_melody_notes`
and `pitch_range_semitones` against `data/theorytab_pagestats.json` and
`data/qc_report.md` surfaced a real bug, independent of the density bug the
task description mentions was already fixed elsewhere:

`hitmetrics.py`'s `pick_melody_track()` picks the track with the **highest
mean pitch** among tracks with ≥8 notes. For 2 of 8 songs (**Paint the Town
Red**, **A Bar Song (Tipsy)**) their MIDI's `chords` track has a higher mean
pitch than the `melody` track, so `pick_melody_track` silently picked
`chords` instead of the explicitly-named `melody` track:

| Song | Auto-picked | Notes (auto) | Correct track | Notes (correct) |
|---|---|---|---|---|
| Paint the Town Red | `chords` | 97 (after mono-reduction) | `melody` | 319 |
| A Bar Song (Tipsy) | `chords` | 39 | `melody` | 146 |

`scripts/qc_theorytab.py`'s own independent melody extraction used the
correct `melody` track for both (see `data/qc_report.md`: "n=319 range=19st"
and "n=146 range=19st" match the corrected numbers exactly), confirming
this is a `hitmetrics.py` track-selection bug, not a QC or corpus-data
problem. **Per the task constraints, `hitmetrics.py` was not modified.**
All corpus-derived numbers below were computed by calling
`hitmetrics.analyze(path, melody_track=2)` to explicitly select the
correct `melody` track for these two songs only (the other 6 auto-detected
correctly). This is worth fixing in `hitmetrics.py` itself at some point
(e.g. prefer a track literally named "melody" when one exists, before
falling back to the mean-pitch heuristic) — flagged here, not fixed here.

## Cross-validation vs. theorytab_pagestats.json / qc_report.md

Using the corrected track picks, computed `pitch_range_semitones` and
`onset_density` (notes/sec) match `qc_report.md`'s own independently-computed
values exactly for all 8 songs (both scripts now agree, since both are
reading the same corrected `melody` track). Density vs. the Theorytab page's
own displayed density was already cross-checked by the QC pass and is on
record as "OK" (<15% off) for 7/8 songs; **Apt.** is a known, already-flagged
26% mismatch (computed 2.19-2.34/s vs. page 2.96/s) that still passed QC's
other gates — not a new finding, carried over from `qc_report.md`, worth
keeping in mind if Apt.-driven numbers look off in future work.

Per-song excerpt length and note count (for context on every count-based
metric below):

| Song | Duration (excerpt) | Melody notes |
|---|---|---|
| Paint the Town Red | 103.2s | 319 |
| Houdini | 51.3s | 135 |
| Stick Season | 73.7s | 229 |
| I Had Some Help | 50.6s | 132 |
| Apt. | 96.3s | 225 |
| Manchild | 87.8s | 200 |
| A Bar Song (Tipsy) | 51.8s | 146 |
| Lose Control | 74.0s | 168 |

## Per-metric diff

| Metric | v4 | v5 | Direction | Confidence read |
|---|---|---|---|---|
| pct_stepwise_or_repeat | 0.75–0.92 | 0.57–0.86 | widened downward, shifted down | Plausible. Real hits sit lower than the literature default assumed; still a coherent 0.57-0.86 band. Medium confidence — trust the direction, not the exact edges. |
| pct_repeated_notes | 0.15–0.45 | 0.23–0.50 | narrowed at bottom, widened at top | Small, sane shift. Medium confidence. |
| pitch_range_semitones | 7–14 | 14–19 | **shifted up ~1 octave, barely overlaps** | Big move — but matches this project's own QC finding: every rejected song failed on pitch_range >19st, and the *passing* 8 cluster tight against that same ceiling (14-19st). The literature default (7-14, "~octave, singable") looks stale for 2023-2025 pop/rap-adjacent hits. Medium-high confidence in direction; low confidence the true ceiling is exactly 19 (that's the QC cutoff itself, not an independent observation) — could be circular. Flag for a bigger corpus. |
| mean_abs_interval | 1.2–2.6 | 1.4–2.41 | narrowed slightly, shifted up at floor | Small, sane shift. Medium confidence. |
| leap_anomaly_count | 1–4 | 21–83 (derived, see targets_v5.py) | **order-of-magnitude increase** | Lowest-confidence number in the file. Not a clean min/max — raw excerpt counts (9-55) were rate-normalized per 100 notes then projected onto track_v3.mid's note count, because excerpts (51-103s) are too short to compare a raw count against a target built for a full ~150-220s song. Even the raw, un-projected excerpt counts (9-55 leaps in under 2 minutes of music) are already 2-14x v4's whole-song target of 1-4, so the direction (v4 was much too low) looks real, but the specific bounds rest on a chain of small-n + projection assumptions. Treat as "v4's ceiling of 4 is clearly wrong" more than "83 is the right ceiling." |
| arch_score | 0.3–1.0 | -0.13–0.27 | **flips from mostly-positive to centered near 0** | Surprising and worth flagging hardest. 6 of 8 songs scored arch_score exactly 0.0 (no phrase in the excerpt cleanly rises-then-falls by this detector's per-phrase heuristic); only 2 had any positive arch. This may be a real finding (hooks/choruses in these songs don't have the "arch" shape the earworm literature predicted) — or it may be an artifact of how `melody_metrics()` segments phrases (>1s gap = new phrase) interacting badly with short Theorytab excerpts that don't contain full-song phrase structure. Low confidence either way; this is the metric most likely to be a small-sample/excerpt artifact rather than a real musical signal. Recommend re-checking on a bigger, full-song corpus before trusting this range. |
| syncopation_index | 0.15–0.45 | 0.22–0.48 | shifted up slightly | Small, sane shift, consistent with the literature's "medium syncopation" story. Medium confidence. |
| tempo_bpm | 99–122 | 99–122 (unchanged) | none | Kept per instructions — excerpts can't ground full-song tempo. |
| onset_density | 1.5–5.0 | 1.5–5.0 (unchanged) | none | Kept unchanged — not in the task's migration list, treated as out of scope (see targets_v5.py header). For reference, corpus values were 2.27-3.11 notes/sec, i.e. would have fit inside v4's range with no change even if migrated. |
| mean_chord_surprise (default prior) | 2.2–4.5 | 2.42–6.1 | widened upward | Plausible-but-wide. Under the alternate `data/chord_prior_2020s.json` prior, the same 8 songs' range compresses to 2.88-5.06 — noticeably tighter, and the built-in `CHORD_PRIOR` (hand-guessed) is probably overstating surprise for a few songs relative to the empirical 2020s prior. Kept the TARGETS dict consistent with hitmetrics.py's default (built-in prior), per task instructions, but flag: if hitmetrics.py's default prior is ever swapped, this target should be revisited using the tighter 2.88-5.06 range. Medium confidence in direction, low confidence in the exact ceiling. |
| n_unique_chords | 3–6 | 2–6 | widened slightly at bottom | Small, sane shift (one song, Paint the Town Red, uses only 2 chords in its excerpt). Medium confidence, though also subject to the excerpt-length caveat (a full song could introduce more unique chords in a bridge not present in this Theorytab slice) — this range should be read as a floor, not a ceiling guarantee. |
| chromatic_chord_share | 0.02–0.25 | 0.00–1.00 | **massive widening, nearly the full [0,1] range** | Low confidence / likely small-sample artifact. Two songs (Houdini, Lose Control) scored 0.9-1.0 chromatic share — essentially "almost every chord is non-diatonic," which is an extreme reading given these are mainstream pop/R&B hooks. Possibly a real signal (heavy borrowed-chord usage in 2023-2025 R&B-adjacent pop) but at n=8 a single genre-skewed song can blow this range open. Recommend treating the true target as somewhere well inside (0, 1) — this metric most needs a bigger corpus before being trusted operationally. |
| time_to_first_hook_s | 0.0–15.0 | 0.0–15.0 (unchanged) | none | Kept per instructions — excerpts don't contain a real song intro. |
| hook_occurrences | 3–99 | 3–99 (unchanged) | none | Kept per instructions — excerpts don't contain full song structure. |
| duration_s | 150–220 | 150–220 (unchanged) | none | Kept per instructions — excerpts (51-103s) aren't full-song length. |

## Overall read

Trust, roughly in order:
1. **High-ish**: pct_repeated_notes, mean_abs_interval, syncopation_index —
   small, sane shifts from v4, nothing structurally suspect.
2. **Medium**: pct_stepwise_or_repeat, pitch_range_semitones,
   n_unique_chords, mean_chord_surprise — real, plausible directional
   moves, but wide n=8 bounds; don't over-trust the exact edges.
3. **Low / would want a bigger corpus first**: leap_anomaly_count (chained
   projection on top of n=8), arch_score (flips sign, possibly an
   excerpt-segmentation artifact), chromatic_chord_share (near-[0,1],
   driven by 2 of 8 songs).

## track_v3.mid scored under v4 vs. v5

`hitmetrics.py` hardcodes its own module-level `TARGETS` dict and does not
import `targets_v4.py`/`targets_v5.py` — there is no built-in mechanism to
swap it at the CLI. Per the task constraint not to modify `hitmetrics.py`,
scoring was done by importing `hitmetrics` and `targets_v5` as modules and
temporarily reassigning `hitmetrics.TARGETS = targets_v5.TARGETS` in a
throwaway Python process before calling `hitmetrics.analyze()` /
`hitmetrics.report()` — no file on disk was changed.

**v4 composite: 0.94.** Single failure: `leap_anomaly_count` (26 vs.
target 1-4, score 0.00 — the metric v4's literature target most clearly
undersized, per the finding above).

**v5 composite: 0.914** (lower, despite fixing the leap_anomaly_count
failure — see below). Per-metric result, reported honestly, targets not
adjusted to make anything pass:

| Metric | Value | v4 target | v4 score | v5 target | v5 score |
|---|---|---|---|---|---|
| pct_stepwise_or_repeat | 0.88 | 0.75-0.92 | 1.00 | 0.57-0.86 | 0.91 (slightly HIGH) |
| pct_repeated_notes | 0.23 | 0.15-0.45 | 1.00 | 0.23-0.50 | 1.00 |
| pitch_range_semitones | 12 | 7-14 | 1.00 | 14-19 | 0.60 (LOW) |
| mean_abs_interval | 1.63 | 1.2-2.6 | 1.00 | 1.4-2.41 | 1.00 |
| leap_anomaly_count | 26 | 1-4 | 0.00 (HIGH) | 21-83 | 1.00 |
| arch_score | 0.67 | 0.3-1.0 | 1.00 | -0.13-0.27 | 0.01 (HIGH) |
| syncopation_index | 0.23 | 0.15-0.45 | 1.00 | 0.22-0.48 | 1.00 |
| tempo_bpm | 108.00 | 99-122 | 1.00 | 99-122 | 1.00 |
| onset_density | 2.21 | 1.5-5.0 | 1.00 | 1.5-5.0 | 1.00 |
| mean_chord_surprise | 2.74 | 2.2-4.5 | 1.00 | 2.42-6.1 | 1.00 |
| n_unique_chords | 6 | 3-6 | 1.00 | 2-6 | 1.00 |
| chromatic_chord_share | 0.10 | 0.02-0.25 | 1.00 | 0.0-1.0 | 1.00 |
| time_to_first_hook_s | 0.00 | 0-15 | 1.00 | 0-15 | 1.00 |
| hook_occurrences | 20 | 3-99 | 1.00 | 3-99 | 1.00 |
| duration_s | 177.76 | 150-220 | 1.00 | 150-220 | 1.00 |

Net: v5 fixes the one metric v4 clearly mis-sized (leap_anomaly_count) but
introduces two new failures — `pitch_range_semitones` (track_v3's melody
spans a 12-semitone octave; v5's corpus floor is 14) and, sharply,
`arch_score` (track_v3 was composed with a strong intentional arch shape,
0.67, which now falls far outside the corpus-observed -0.13-0.27 band).
`pct_stepwise_or_repeat` also ticks just over v5's new ceiling (0.88 vs.
0.86).

This is not being treated as "track_v3 is bad" or "v5 is bad" — it's an
honest signal that **the composer (`compose_v4.py`) was tuned against v4's
literature assumptions**, several of which (pitch range ceiling, arch
shape) the small validated corpus now disagrees with. Per the project's own
guardrail, the fix — if the arch_score and pitch_range findings hold up on
a bigger corpus — is to adjust the *composition*, not to widen these
targets back to make track_v3 pass. Given the low confidence flagged above
for arch_score in particular (possible excerpt-segmentation artifact),
the right next step is more corpus data before touching compose_v4.py on
this basis alone.
