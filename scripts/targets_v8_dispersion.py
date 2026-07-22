# targets_v8_dispersion.py — per-metric corpus DISPERSION (p80-p20 spread)
# for the melody-analysis mode's riff-centered target ranges.
#
# WHY THIS EXISTS: the new riff-centered mode needs a principled +/- width to
# put around a user-imported riff's own metric value (riff_value +/-
# DISPERSION[k]/2, blended against the universal corpus TARGETS on a
# slider). The project has a hard rule against unexplained magic numbers, so
# that width must come from the SAME statistic that already produced
# targets_v7.py/targets_v8.py's corpus-derived ranges -- not a new invented
# constant.
#
# SOURCE OF THE NUMBER: targets_v7.py's header ("STATISTIC USED: [p20, p80]")
# says every "corpus-hooktheory" target IS a [p20, p80] band computed by
# scripts/corpus_stats.py over the n=22 data/validated_midis/ corpus, scored
# under the current scripts/hitmetrics.py. That means the width of each
# corpus-hooktheory TARGETS entry (ceiling - floor) already IS the p80-p20
# corpus dispersion for that metric -- reusing it requires no new
# computation and cannot drift from TARGETS, since it's read back out of the
# same recalibration. Verified by re-running corpus_stats.py against the
# current hitmetrics.py (2026-07-22): the recomputed p20/p80 columns
# reproduce targets_v7.py/targets_v8.py's corpus-hooktheory numbers to
# within rounding (e.g. pitch_range_semitones recomputes to (19.0, 28.4) vs
# targets_v8.py's rounded (19, 28); n_unique_chords recomputes to
# (3.2, 6.0) vs targets_v8.py's floor-rounded (3, 6)) -- confirming
# TARGETS' own width is still the live corpus p80-p20 spread, not a stale
# number.
#
#   python scripts/corpus_stats.py --midi-dir data/validated_midis --json /tmp/persong.json
#
# DISPERSION[k] = targets_v8.TARGETS[k][1] - targets_v8.TARGETS[k][0], for
# every metric tagged "corpus-hooktheory" in targets_v8.py's trailing
# comments. This is literally the corpus's own [p20, p80] band width -- the
# riff-centered mode places (riff_value - DISPERSION[k]/2, riff_value +
# DISPERSION[k]/2) around the riff's measured value, i.e. "as wide as real
# songs actually vary on this metric," same width the universal targets
# themselves were built from.
#
# SKIPPED METRICS (present in targets_v8.TARGETS, absent here) and why:
#   tempo_bpm, duration_s            - tag "csv": derived from factual
#                                       public metadata (Spotify/tempo
#                                       lookups), not a MIDI-corpus
#                                       percentile computation. No p20/p80
#                                       dispersion was computed for these by
#                                       corpus_stats.py's MIDI-mode pass.
#   onset_density                    - tag "literature": excerpt-only
#                                       corpus can't ground a full-song
#                                       density distribution (see
#                                       targets_v7.py header); range is a
#                                       cited literature band, not a corpus
#                                       percentile spread.
#   time_to_first_hook_s,
#   hook_occurrences                 - tag "literature": full-song hook
#                                       structure isn't observable from
#                                       Hooktheory's excerpt-length
#                                       transcriptions (targets_v7.py
#                                       header, "structure: UNCHANGED from
#                                       v6"). No corpus sample to disperse.
#   kicks_per_bar, snare_backbeat_score,
#   hihat_regularity, drum_syncopation_index
#                                     - tag "literature/convention":
#                                       Hooktheory has NO drum data at all;
#                                       corpus_stats.py over
#                                       validated_midis/ returns 0.0 for
#                                       all four (confirmed directly, see
#                                       targets_v7.py header) -- there is
#                                       nothing to compute a dispersion
#                                       from.
#   downbeat_vs_weakbeat_velocity_delta, metrical_accent_consistency,
#   phrase_velocity_arc_range, phrase_arc_prevalence,
#   melody_velocity_range_full_track, melody_velocity_std_dev,
#   chorus_vs_verse_velocity_delta, final_chorus_velocity_lift
#                                     - all 8 targets_v8_dynamics.py
#                                       metrics: literature/convention only.
#                                       Hooktheory's Theorytab note schema
#                                       has no velocity field at all, and
#                                       every corpus MIDI hookpad_to_midi.py
#                                       writes uses constant per-track
#                                       velocity -- there is no real
#                                       performed-dynamics sample in this
#                                       corpus to disperse (same blocker
#                                       targets_v8_dynamics.py's own header
#                                       documents for why these are
#                                       literature-only in the first place).
#
# 10 corpus-hooktheory metrics remain, all melody-shape/rhythm/harmony --
# exactly the metrics a MIDI riff import can actually measure.
#
# Computed (not hand-copied) from targets_v8.TARGETS below, so DISPERSION
# can never drift out of sync with the target file it's derived from -- the
# same "don't hand-copy numbers that could drift" rule build_app.py's own
# header states for the app's injection.

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from targets_v8 import TARGETS  # noqa: E402

_CORPUS_HOOKTHEORY_METRICS = [
    "pct_stepwise_or_repeat",
    "pct_repeated_notes",
    "pitch_range_semitones",
    "mean_abs_interval",
    "leap_anomaly_count",
    "arch_score",
    "syncopation_index",
    "mean_chord_surprise",
    "n_unique_chords",
    "chromatic_chord_share",
]

DISPERSION = {
    k: round(TARGETS[k][1] - TARGETS[k][0], 4) for k in _CORPUS_HOOKTHEORY_METRICS
}
