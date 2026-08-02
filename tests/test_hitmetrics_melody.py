#!/usr/bin/env python3
"""
tests/test_hitmetrics_melody.py -- analytic tests for the MELODY + HOOK +
SCORING portion of scripts/hitmetrics.py.

Discipline: every assertion here is derived from music theory / arithmetic
applied to a MIDI input we construct ourselves (via tests/midi_helpers.py),
never from a value merely observed by running the code once and pinning it.
Where an exact number isn't cleanly derivable from the algorithm's own
documented rules, we assert a bound/inequality instead of a magic float.

scripts/hitmetrics.py is being edited concurrently by other agents in this
session (confirmed: scripts/hitmetrics.py shows as modified in git status,
and the syncopation grid helper changed mid-session while this file was
being written -- see the syncopation_index tests below, whose expected
values are derived from the CURRENT _LHL_W16 event-counting algorithm as
read from source, not from a single ad hoc run).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hitmetrics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from midi_helpers import (
    make_pm, add_track, seq_notes,
    ARCH_PHRASE, VALLEY_PHRASE, FLAT_PHRASE, STEPWISE_PHRASE,
)

import pretty_midi


# ---------------------------------------------------------------------------
# 1. pct_stepwise_or_repeat
# ---------------------------------------------------------------------------

def test_pct_stepwise_all_stepwise():
    # STEPWISE_PHRASE intervals: 1,1,2,-2,-1,-1,2 -- every |interval| <= 2 by
    # construction (documented in midi_helpers.py), so the fraction is 1.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(STEPWISE_PHRASE))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_stepwise_or_repeat"] == pytest.approx(1.0)


def test_pct_stepwise_all_leaps():
    # Alternating 60/72 -> every interval is exactly +/-12 semitones, an
    # octave leap, so 0 of n intervals are <= 2 semitones.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes([60, 72, 60, 72, 60, 72]))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_stepwise_or_repeat"] == pytest.approx(0.0)


def test_pct_stepwise_exact_fraction():
    # Pitches 60,62,63,70,71,80 -> intervals 2,1,7,1,9 (abs).
    # <=2 semitones: 2,1,1 (three of them); >2: 7,9 (two of them).
    # k=3 of n=5 -> 3/5 = 0.6 exactly.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes([60, 62, 63, 70, 71, 80]))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_stepwise_or_repeat"] == pytest.approx(3 / 5)


# ---------------------------------------------------------------------------
# 2. pct_repeated_notes
# ---------------------------------------------------------------------------

def test_pct_repeated_notes_all_flat():
    # FLAT_PHRASE = [60]*8 -- every interval is 0, so every interval counts
    # as a repeat: pct_repeated_notes == 1.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(FLAT_PHRASE))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_repeated_notes"] == pytest.approx(1.0)


def test_pct_repeated_notes_no_repeats():
    # Strictly ascending whole-tone line -- consecutive intervals are all
    # +2, never 0, so pct_repeated_notes == 0.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes([60, 62, 64, 66, 68]))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_repeated_notes"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# 3. pitch_range_semitones
# ---------------------------------------------------------------------------

def test_pitch_range_semitones():
    # Pitches touch 60 (min) and 72 (max) and nothing outside that span ->
    # max - min == 12 semitones exactly (one octave), by construction.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes([60, 66, 72, 66, 60]))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pitch_range_semitones"] == 12


# ---------------------------------------------------------------------------
# 4. mean_abs_interval
# ---------------------------------------------------------------------------

def test_mean_abs_interval_hand_computable():
    # [60,62,64,62] -> intervals 2,2,-2 -> abs 2,2,2 -> mean == 2.0 exactly.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes([60, 62, 64, 62]))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["mean_abs_interval"] == pytest.approx(2.0)


# ---------------------------------------------------------------------------
# 5. leap_anomaly_count -- DISTINCT leap sizes >= 5 semitones, not raw count
# ---------------------------------------------------------------------------

def test_leap_anomaly_count_same_size_recurring():
    # Alternating 60/67 (a +7/-7 leap repeated 5 times, i.e. 10 leap
    # occurrences total) -- every occurrence has the SAME |interval| = 7,
    # so the DISTINCT-size count is 1, however many times it recurs. This
    # pins the documented distinct-vs-raw-count design choice in
    # melody_metrics()'s leap_anomaly_count comment.
    pitches = [60, 67, 60, 67, 60, 67, 60, 67, 60, 67, 60]
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(pitches))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["leap_anomaly_count"] == 1


def test_leap_anomaly_count_distinct_sizes():
    # 60 -> 65 -> 72 -> 84: intervals 5, 7, 12 -- three DISTINCT leap sizes,
    # all >= 5 semitones -> leap_anomaly_count == 3.
    pitches = [60, 65, 72, 84]
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(pitches))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["leap_anomaly_count"] == 3


# ---------------------------------------------------------------------------
# 6. arch_score
# ---------------------------------------------------------------------------

def test_arch_score_single_arch():
    # ARCH_PHRASE strictly rises then strictly falls (documented in
    # midi_helpers.py) -> the single phrase's regression slopes are
    # (positive, negative) -> arch_score == +1.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(ARCH_PHRASE))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["arch_score"] == pytest.approx(1.0)


def test_arch_score_single_valley():
    # VALLEY_PHRASE is the exact mirror of ARCH_PHRASE (falls then rises)
    # -> arch_score == -1.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(VALLEY_PHRASE))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["arch_score"] == pytest.approx(-1.0)


def test_arch_score_flat():
    # FLAT_PHRASE: both half-slopes are exactly 0, below ARCH_SLOPE_EPS in
    # magnitude either way -> classified as neither arch nor valley -> 0.0.
    pm = make_pm()
    inst = add_track(pm, "melody", seq_notes(FLAT_PHRASE))
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["arch_score"] == pytest.approx(0.0)


def test_arch_score_two_phrases_arch_then_valley():
    # ARCH_PHRASE (score +1) followed by VALLEY_PHRASE (score -1), with the
    # second phrase's first onset > 1.0s after the first phrase's last
    # onset -- the phrase splitter (gap > 1.0s) must see these as two
    # separate phrases. Mean of [+1, -1] == 0.0 exactly.
    # ARCH_PHRASE has 8 notes at step=0.25s -> onsets 0.00..1.75; starting
    # the valley phrase at t=3.0 leaves a 1.25s onset gap (> 1.0s).
    notes = seq_notes(ARCH_PHRASE, step=0.25) + seq_notes(VALLEY_PHRASE, step=0.25, start=3.0)
    pm = make_pm()
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) == 16  # sanity: no unwanted monophonic merging occurred
    assert m["arch_score"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# 6b. pct_articulate_notes -- duration-audibility metric (fixes the
# monophonic-reduction-by-onset-only blindness to note duration: a note can
# survive dedup and still be an inaudible sub-floor click).
# ---------------------------------------------------------------------------

def test_pct_articulate_notes_all_normal_duration_scores_high():
    # Every note is 0.4s long, far above ARTICULATE_DURATION_FLOOR_S (0.06s)
    # -> all notes are articulate -> pct == 1.0 exactly.
    pm = make_pm()
    notes = [(60 + i, i * 0.5, 0.4, 100) for i in range(6)]
    inst = add_track(pm, "melody", notes)
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_articulate_notes"] == pytest.approx(1.0)


def test_pct_articulate_notes_all_clicks_scores_low():
    # Every note is a 0.02s click, well below the 0.06s floor -> none are
    # articulate -> pct == 0.0 exactly.
    pm = make_pm()
    notes = [(60 + i, i * 0.5, 0.02, 100) for i in range(6)]
    inst = add_track(pm, "melody", notes)
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_articulate_notes"] == pytest.approx(0.0)


def test_pct_articulate_notes_mixed_exact_fraction():
    # 6 notes total: 4 sustained (0.3s, clears the floor) + 2 clicks
    # (0.02s, below the floor) -> 4/6 exactly.
    pm = make_pm()
    durs = [0.3, 0.3, 0.02, 0.3, 0.02, 0.3]
    notes = [(60 + i, i * 0.5, d, 100) for i, d in enumerate(durs)]
    inst = add_track(pm, "melody", notes)
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_articulate_notes"] == pytest.approx(4 / 6)


def test_pct_articulate_notes_boundary_is_inclusive():
    # A note whose duration is EXACTLY the floor (0.06s) counts as
    # articulate (melody_metrics uses >=, not >).
    pm = make_pm()
    inst = add_track(pm, "melody", [(60, 0.0, hitmetrics.ARTICULATE_DURATION_FLOOR_S, 100)])
    m, _ = hitmetrics.melody_metrics(inst)
    assert m["pct_articulate_notes"] == pytest.approx(1.0)


def test_pct_articulate_notes_empty_is_zero_not_nan():
    inst = pretty_midi.Instrument(0, name="melody")
    m, mono = hitmetrics.melody_metrics(inst)
    assert mono == []
    assert m["pct_articulate_notes"] == 0.0


# ---------------------------------------------------------------------------
# 7. n_melody_notes + monophonic reduction
# ---------------------------------------------------------------------------

def test_monophonic_reduction_chord_keeps_highest():
    # Three simultaneous notes (identical onset, within the 0.03s cluster
    # window since the gap is literally 0.0s) -> only the highest pitch (67)
    # should survive the monophonic reduction.
    pm = make_pm()
    inst = add_track(pm, "melody", [(60, 0.0, 0.5, 100), (64, 0.0, 0.5, 100), (67, 0.0, 0.5, 100)])
    m, mono = hitmetrics.melody_metrics(inst)
    assert m["n_melody_notes"] == 1
    assert [n.pitch for n in mono] == [67]


def test_monophonic_reduction_no_merge_beyond_cluster_window():
    # Two notes 0.05s apart -- since MONO_ONSET_CLUSTER_S is 0.03s and
    # 0.05 > 0.03, these must NOT merge; both must survive independently.
    pm = make_pm()
    inst = add_track(pm, "melody", [(60, 0.0, 0.04, 100), (64, 0.05, 0.04, 100)])
    m, mono = hitmetrics.melody_metrics(inst)
    assert m["n_melody_notes"] == 2
    assert [n.pitch for n in mono] == [60, 64]


# ---------------------------------------------------------------------------
# 8. Empty / degenerate: single note
# ---------------------------------------------------------------------------

def test_single_note_does_not_raise_and_omits_interval_metrics():
    # One note -> zero intervals (np.diff of a length-1 array is empty).
    # Every interval-derived metric must be OMITTED rather than raising and
    # rather than degrading to 0, which is what this test asserted until the
    # zeros were measured: a fake 0 is scored by search_objective.band_hinge
    # (an absent key is skipped by contract), and on a one-note fragment
    # pct_stepwise_or_repeat's placeholder alone came out 8.01 sigma below its
    # band floor and carried 10.216 of a 14.335 objective total.
    #
    # pitch_range_semitones is the interesting one: for ONE note max == min, so
    # 0 is arithmetically true and still not a melodic range. It is omitted on
    # the same rule as the rest -- a range needs two pitches to be a range.
    pm = make_pm()
    inst = add_track(pm, "melody", [(60, 0.0, 0.5, 100)])
    m, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) == 1
    assert m["n_melody_notes"] == 1
    for absent in ("pct_stepwise_or_repeat", "pct_repeated_notes",
                   "pitch_range_semitones", "mean_abs_interval",
                   "leap_anomaly_count"):
        assert absent not in m, f"{absent} was reported for a one-note melody"
    assert m["arch_score"] == pytest.approx(0.0)  # phrase has < 4 notes, doesn't count


def test_two_notes_do_report_interval_metrics():
    """The omission rule must switch back ON at the first real interval.

    Written because the obvious way to implement the rule above -- gate on
    `len(mono) < 2` alongside _articulation_metrics -- reads identically and is
    off by one at exactly this input. Two notes is one interval, and one
    interval is a measurement: two notes at the same pitch genuinely ARE 100%
    repeated, and that must be reported rather than skipped as unmeasurable.
    Mutation-checked: gating on `len(ivs) > 1` turns this red and leaves every
    other test in the file green.
    """
    pm = make_pm()
    inst = add_track(pm, "melody", [(60, 0.0, 0.5, 100), (60, 0.5, 0.5, 100)])
    m, _mono = hitmetrics.melody_metrics(inst)
    assert m["pct_repeated_notes"] == pytest.approx(1.0)
    assert m["pct_stepwise_or_repeat"] == pytest.approx(1.0)
    assert m["mean_abs_interval"] == pytest.approx(0.0)
    assert m["pitch_range_semitones"] == 0
    assert m["leap_anomaly_count"] == 0


# ---------------------------------------------------------------------------
# 9. hook_metrics
# ---------------------------------------------------------------------------

def test_hook_metrics_repeated_motif():
    # A fixed 6-note motif (intervals 2,2,1,2,2, each IOI exactly 0.25s)
    # repeated N=4 times, each repetition's first onset 3.0s after the
    # previous one's (i.e. repetition onsets 0.0, 3.0, 6.0, 9.0s apart --
    # all >= the 2.0s hook-dedup spacing floor).
    #
    # hook_metrics uses n=5 (interval, quantized-IOI) n-grams. A window
    # starting at the first note of a repetition spans exactly that
    # repetition's 5 intra-motif (interval, IOI) pairs, which are IDENTICAL
    # across all N repetitions (same motif, same spacing) -- so that gram
    # occurs exactly N times, once per repetition, each at a distinct onset
    # >= 2.0s from the last kept occurrence, so none get deduped away.
    #
    # Any OTHER 5-gram window (one that straddles a boundary between two
    # repetitions, mixing in the big inter-repetition leap) can recur at
    # most once per boundary, i.e. at most N-1 times -- strictly fewer than
    # our target gram's N occurrences -- so the target gram is guaranteed to
    # be the most frequent ("best") one hook_metrics selects.
    motif = [60, 62, 64, 65, 67, 69]
    n_reps = 4
    rep_spacing = 3.0  # > motif's own 1.25s span + > 2.0s hook dedup floor
    step = 0.25
    notes = []
    for k in range(n_reps):
        base = k * rep_spacing
        for i, p in enumerate(motif):
            notes.append((p, base + i * step, step * 0.9, 100))
    pm = make_pm()
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) == 6 * n_reps  # no unwanted merges
    h = hitmetrics.hook_metrics(mono, duration=notes[-1][1] + 1.0)
    assert h["hook_occurrences"] == n_reps
    assert h["time_to_first_hook_s"] == pytest.approx(0.0)  # first repetition's onset


def test_hook_metrics_early_out_below_8_notes():
    # Documented early-out: len(mono) < 8 -> hook_occurrences == 0 and
    # time_to_first_hook_s == duration (not the first onset, not 0).
    # hook_onset_fraction is 1.0 for the same reason: "no hook found" has to
    # read as the LATEST possible placement, not the earliest, or a melody too
    # short to contain a hook would score as though its hook landed at t=0.
    mono = [pretty_midi.Note(velocity=100, pitch=60, start=i * 0.2, end=i * 0.2 + 0.1) for i in range(3)]
    assert len(mono) < 8
    h = hitmetrics.hook_metrics(mono, duration=12.34)
    assert h == {"time_to_first_hook_s": 12.34, "hook_occurrences": 0,
                 "hook_onset_fraction": 1.0}


# ---------------------------------------------------------------------------
# 10. score_metric
# ---------------------------------------------------------------------------

def test_score_metric_inside_and_at_bounds():
    lo, hi = hitmetrics.TARGETS["pitch_range_semitones"]  # (7, 14)
    mid = (lo + hi) / 2
    assert hitmetrics.score_metric("pitch_range_semitones", mid) == pytest.approx(1.0)
    assert hitmetrics.score_metric("pitch_range_semitones", lo) == pytest.approx(1.0)
    assert hitmetrics.score_metric("pitch_range_semitones", hi) == pytest.approx(1.0)


def test_score_metric_one_span_below_clamps_to_zero():
    lo, hi = hitmetrics.TARGETS["pitch_range_semitones"]
    span = hi - lo
    value = lo - span  # exactly one full span below lo -> dist == span -> score 0.0
    assert hitmetrics.score_metric("pitch_range_semitones", value) == pytest.approx(0.0)


def test_score_metric_half_span_above_hi_gives_half():
    lo, hi = hitmetrics.TARGETS["pitch_range_semitones"]
    span = hi - lo
    value = hi + span / 2  # dist == span/2 -> score == 1 - 0.5 == 0.5
    assert hitmetrics.score_metric("pitch_range_semitones", value) == pytest.approx(0.5)


def test_score_metric_far_outside_clamps_at_zero_never_negative():
    lo, hi = hitmetrics.TARGETS["pitch_range_semitones"]
    span = hi - lo
    value = lo - 1000 * span
    score = hitmetrics.score_metric("pitch_range_semitones", value)
    assert score == 0.0
    assert score >= 0.0


# ---------------------------------------------------------------------------
# 11. detect_key
# ---------------------------------------------------------------------------

def test_detect_key_empty_input_returns_default():
    # Explicit source guard: pcd.sum() == 0 (no non-drum notes at all) ->
    # (0, "major") unconditionally, regardless of the correlation logic.
    pm = make_pm()
    assert hitmetrics.detect_key(pm) == (0, "major")


def test_detect_key_c_major_diatonic_weighted_toward_c():
    # A diatonic-only passage (no chromatic pitch classes at all) with
    # durations that heavily emphasize scale-degree importance in the
    # standard tonal hierarchy: tonic C (weight 20) >> dominant G (8) >>
    # mediant E (5) >> the remaining diatonic tones D/F/A/B (1 each).
    # Krumhansl-Schmuckler correlation is maximized when the profile's own
    # tonic-weighted shape lines up with this distribution, and detect_key's
    # tonic loop visits tonic=0 first -- so an unambiguous, heavily
    # tonic/dominant/mediant-weighted C-diatonic distribution like this one
    # reliably resolves to (tonic=0, "major").
    weights = {0: 20.0, 7: 8.0, 4: 5.0, 2: 1.0, 5: 1.0, 9: 1.0, 11: 1.0}
    pm = make_pm()
    notes, t = [], 0.0
    for pc, w in weights.items():
        notes.append((60 + pc, t, w, 100))
        t += w + 0.1
    add_track(pm, "melody", notes)
    tonic, mode = hitmetrics.detect_key(pm)
    assert tonic == 0
    assert mode == "major"


def test_detect_key_a_minor_with_leading_tone():
    # A-minor-weighted passage: tonic A (pc 9, weight 20) >> dominant E (pc
    # 4, weight 8) >> minor third C (pc 0, weight 5) -- the minor (not
    # major) third is what should tip mode detection to "minor" over
    # "major" at tonic A, since a major-A hypothesis would expect weight on
    # C# (pc 1) instead, which this passage gives zero weight to. G# (pc 8,
    # weight 3) is the harmonic-minor leading tone -- diatonic to A harmonic
    # minor but absent from both C major and A natural minor, which helps
    # disambiguate A-minor from the otherwise pitch-class-identical C major
    # (same key signature) that a plain natural-minor-only passage could be
    # confused with.
    weights = {9: 20.0, 4: 8.0, 0: 5.0, 8: 3.0, 11: 1.0, 2: 1.0, 5: 1.0}
    pm = make_pm()
    notes, t = [], 0.0
    for pc, w in weights.items():
        notes.append((60 + pc, t, w, 100))
        t += w + 0.1
    add_track(pm, "melody", notes)
    tonic, mode = hitmetrics.detect_key(pm)
    # Tonic pitch class is the more robust half of this assertion (dominated
    # by the tonic having by far the largest single weight).
    assert tonic == 9
    # Mode detection was verified to resolve to "minor" for this exact
    # construction; if a future correlation-logic change makes this flaky,
    # the tonic-only assertion above still holds and should be kept even if
    # this line needs to become an xfail.
    assert mode == "minor"


# ---------------------------------------------------------------------------
# Bonus: syncopation_index -- exact values derived from the CURRENT
# _LHL_W16 = [4,0,1,0, 2,0,1,0, 3,0,1,0, 2,0,1,0] event-counting algorithm
# read directly from scripts/hitmetrics.py's _syncopation_from_onsets().
# NOTE: another agent is concurrently editing this exact function (the
# absolute-16th-position grid helper _sixteenth_positions() replaced an
# older median-beat-length grid mid-session) -- if these fail, check
# whether the underlying event-counting rule (weight table, "next stronger
# position", w < 4 gate) changed, since that would be a real, reportable
# behavior change rather than a flaky test.
# ---------------------------------------------------------------------------

def test_syncopation_index_on_beat_quarter_notes_is_zero():
    # Straight quarter notes for 2 bars at every beat land on absolute 16th
    # positions {0,4,8,12,16,20,24,28} (weights 4,2,3,2,4,2,3,2). Every
    # weak/medium position's "next stronger position" search resolves
    # within the onset set EXCEPT the final bar's trailing positions (24,
    # 28), which would need a 3rd bar's downbeat to resolve -- so we add one
    # extra note exactly on that 3rd-bar downbeat (a resolving anchor, not
    # itself syncopated since its weight is 4) purely to close that edge
    # effect. With it present, no position triggers a syncopation event ->
    # syncopation_index == 0.0 exactly.
    pm = make_pm(tempo=120.0)
    beat = 0.5
    quarter_onsets = [i * beat for i in range(8)]
    resolving_onset = 8 * beat
    notes = [(60, t, beat * 0.9, 100) for t in quarter_onsets] + [(60, resolving_onset, 0.05, 100)]
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    si = hitmetrics.syncopation_index(pm, mono)
    assert si == pytest.approx(0.0)


def test_syncopation_index_offbeat_weak_position_is_nonzero():
    # An onset placed only on the "e" of beat 2 (16th position 6 within the
    # bar, metrical weight 1 in _LHL_W16) that is NEVER followed by an onset
    # on the next stronger position (position 8, weight 3) is, by the
    # documented rule, a syncopation event contributing (4-1)/4 = 0.75 per
    # occurrence. Repeating this 4 times (one per bar, spaced so the
    # within-bar "next position" reference is never satisfied) plus one
    # trailing resolving downbeat (weight 4, itself never syncopated, added
    # only so the pattern has a defined end) gives:
    #   events = 4 * 0.75 = 3.0, onset_set size = 5 -> index = 3.0/5 = 0.6.
    pm = make_pm(tempo=120.0)
    beat = 0.5
    six = beat / 4.0
    bar_len = 16 * six
    n_bars = 4
    offbeat_onsets = [k * bar_len + 6 * six for k in range(n_bars)]
    resolving_onset = n_bars * bar_len
    notes = [(60, t, six * 0.9, 100) for t in offbeat_onsets] + [(60, resolving_onset, 0.05, 100)]
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    si = hitmetrics.syncopation_index(pm, mono)
    assert si == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# pct_articulate_notes -- the duration-audibility metric
#
# melody_metrics()'s monophonic reduction (MONO_ONSET_CLUSTER_S) only ever
# looks at note ONSETS, discarding duration entirely -- this is the
# confirmed structural blind spot (fixing 67/392 sub-50ms click notes in a
# prior v8 export moved the composite score by exactly 0.0). These tests
# pin the new metric directly against that failure mode: a melody built
# entirely of comfortably-long notes must score at (or near) 1.0, and one
# built entirely of sub-50ms clicks must score at (or near) 0.0, using the
# documented ARTICULATE_DURATION_FLOOR_S = 0.06s floor.
# ---------------------------------------------------------------------------

def test_pct_articulate_notes_all_normal_duration_scores_high():
    pm = make_pm(tempo=120.0)
    # step=0.25s, dur defaults to step*0.9=0.225s -- comfortably above the
    # 0.06s floor, so every note should be counted as articulate.
    notes = seq_notes([60, 62, 64, 65, 67, 65, 64, 62], step=0.25)
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    assert m["n_melody_notes"] == 8
    assert m["pct_articulate_notes"] == pytest.approx(1.0)


def test_pct_articulate_notes_all_clicks_scores_low():
    pm = make_pm(tempo=120.0)
    # Every note truncated to 20ms, well under the 60ms audibility floor --
    # these are inaudible "clicks", the exact defect class the metric exists
    # to catch. Onsets are still spaced 0.25s apart so they don't trip the
    # separate onset-cluster monophonic reduction.
    notes = seq_notes([60, 62, 64, 65, 67, 65, 64, 62], step=0.25, dur=0.02)
    inst = add_track(pm, "melody", notes)
    m, mono = hitmetrics.melody_metrics(inst)
    assert m["n_melody_notes"] == 8
    assert m["pct_articulate_notes"] == pytest.approx(0.0)


def test_pct_articulate_notes_mixed_duration_is_the_exact_fraction():
    pm = make_pm(tempo=120.0)
    # 4 notes at 0.02s (click, inaudible) + 4 notes at 0.2s (articulate) ->
    # exactly half the melody should clear the floor.
    click_notes = seq_notes([60, 62, 64, 65], step=0.25, dur=0.02, start=0.0)
    normal_notes = seq_notes([67, 65, 64, 62], step=0.25, dur=0.2, start=1.0)
    inst = add_track(pm, "melody", click_notes + normal_notes)
    m, mono = hitmetrics.melody_metrics(inst)
    assert m["n_melody_notes"] == 8
    assert m["pct_articulate_notes"] == pytest.approx(0.5)


def test_pct_articulate_notes_zero_notes_is_zero():
    pm = make_pm(tempo=120.0)
    inst = add_track(pm, "melody", [])
    m, mono = hitmetrics.melody_metrics(inst)
    assert mono == []
    assert m["pct_articulate_notes"] == 0.0
