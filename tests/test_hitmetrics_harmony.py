#!/usr/bin/env python3
"""
tests/test_hitmetrics_harmony.py -- analytic tests for the HARMONY (chord
detection/roman-numeral mapping/surprise), DRUM, and DYNAMICS/velocity
portions of scripts/hitmetrics.py.

Every expected value here is derived from music theory or from the
documented behaviour in hitmetrics.py's own source/docstrings -- NEVER from
a value observed by running the code. Other agents are concurrently editing
scripts/voice_leading.py, scripts/compose_v*.py (chord register, bass track,
drum humanization) and app/hit-lab.template.html, none of which this file
imports, but hitmetrics.py itself is also a live target, so pinning an
observed float here would go stale fast. Where the exact value is
hand-computable (e.g. -log2(p) surprise, exact ratios, exact roman-numeral
labels) we assert it exactly with pytest.approx; where only a documented
ordering/omission property holds (e.g. "off-by-one bar count", "strictly
less than the perfect case") we assert that property instead.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hitmetrics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from midi_helpers import make_pm, add_track, notes_at

import numpy as np
import pretty_midi
import pytest

# ---------------------------------------------------------------------------
# Chord-building helper (local to this test file -- pure construction, same
# spirit as midi_helpers.py's builders: build content whose expected chord
# label/surprise is known from theory, not observed).
# ---------------------------------------------------------------------------


def _build_chord_track(pm, chords, seg_len=1.0, start=0.0, name="chords"):
    """`chords`: list of pitch tuples, one chord per contiguous seg_len-second
    window starting at `start`. Returns the matching (start_s, end_s)
    segment list to pass as chord_metrics()'s `segments=` -- windows are
    non-overlapping and each note spans its own window exactly, so there is
    no ambiguity about which chord "sounds" in which segment."""
    notes = []
    segments = []
    t = start
    for chord in chords:
        for p in chord:
            notes.append((p, t, seg_len))
        segments.append((t, t + seg_len))
        t += seg_len
    add_track(pm, name, notes)
    return segments


# Triads (MIDI pitches), chosen so root%12 and quality are unambiguous and
# each maps to exactly one TRIAD_TEMPLATES entry (see hitmetrics.py's
# CHORD_TEMPLATE_MISSING_PENALTY comment: a plain 3-tone match always beats
# a 4-tone template that has to eat a "missing tone" penalty).
C_MAJ = (60, 64, 67)   # C E G  -> pc {0,4,7}  -> I
G_MAJ = (67, 71, 74)   # G B D  -> pc {7,11,2} -> V
A_MIN = (57, 60, 64)   # A C E  -> pc {9,0,4}  -> vi
F_MAJ = (53, 57, 60)   # F A C  -> pc {5,9,0}  -> IV
D_MIN = (50, 53, 57)   # D F A  -> pc {2,5,9}  -> ii
F_MIN = (53, 56, 60)   # F Ab C -> pc {5,8,0}  -> iv (quality swap)
D_MAJ = (50, 54, 57)   # D F# A -> pc {2,6,9}  -> II (quality swap)
G_MIN = (55, 58, 62)   # G Bb D -> pc {7,10,2} -> v  (quality swap)
C_MIN = (48, 51, 55)   # C Eb G -> pc {0,3,7}  -> i  (quality swap)
E_MAJ = (52, 56, 59)   # E G# B -> pc {4,8,11} -> III (quality swap)
BB_MAJ = (58, 62, 65)  # Bb D F -> pc {10,2,5} -> bVII (chromatic, borrowed)


# ---------------------------------------------------------------------------
# CHORD METRICS
# ---------------------------------------------------------------------------


def test_chord_surprise_hand_computable_with_explicit_prior():
    # WHY: with an explicit prior dict, surprise is exactly -log2(p); an
    # all-I progression's mean surprise is that single value, and alternating
    # I/V is the arithmetic mean of the two.
    prior = {"I": 0.5, "V": 0.25, "vi": 0.125, "IV": 0.125, "other": 0.01}

    pm_i = make_pm()
    segs_i = _build_chord_track(pm_i, [C_MAJ, C_MAJ, C_MAJ, C_MAJ])
    out_i, labels_i = hitmetrics.chord_metrics(pm_i, 0, "major", prior=prior, segments=segs_i)
    assert labels_i == ["I", "I", "I", "I"]
    assert out_i["mean_chord_surprise"] == pytest.approx(-np.log2(0.5))  # == 1.0
    assert out_i["mean_chord_surprise"] == pytest.approx(1.0)

    pm_iv = make_pm()
    segs_iv = _build_chord_track(pm_iv, [C_MAJ, G_MAJ])
    out_iv, labels_iv = hitmetrics.chord_metrics(pm_iv, 0, "major", prior=prior, segments=segs_iv)
    assert labels_iv == ["I", "V"]
    expected_mean = (-np.log2(0.5) + -np.log2(0.25)) / 2.0  # (1.0 + 2.0) / 2
    assert out_iv["mean_chord_surprise"] == pytest.approx(expected_mean)
    assert out_iv["mean_chord_surprise"] == pytest.approx(1.5)


def test_chord_roman_numeral_mapping_diatonic():
    # WHY: I, V, vi, IV, ii are the plain (no quality-swap) roman-numeral
    # cases in a C-major key (tonic=0); each triad's root pitch-class and
    # quality determine the label per hitmetrics.py's rn_map_maj + qbase.
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MAJ, G_MAJ, A_MIN, F_MAJ, D_MIN])
    _, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=segs)
    assert labels == ["I", "V", "vi", "IV", "ii"]


def test_chord_quality_swap_rules():
    # WHY: hitmetrics.py has explicit "if rn == X and qbase == Y" swap rules
    # for borrowed/parallel-mode qualities on scale degrees that are
    # otherwise major/minor by default (iv, II, v, i, III).
    pm = make_pm()
    segs = _build_chord_track(pm, [F_MIN, D_MAJ, G_MIN, C_MIN, E_MAJ])
    _, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=segs)
    assert labels == ["iv", "II", "v", "i", "III"]


def test_n_unique_chords_over_repeated_loop():
    # WHY: a I-V-vi-IV loop repeated 4x uses only 4 distinct roman numerals
    # no matter how many times it repeats.
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MAJ, G_MAJ, A_MIN, F_MAJ] * 4)
    out, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=segs)
    assert len(labels) == 16
    assert out["n_unique_chords"] == 4
    assert set(labels) == {"I", "V", "vi", "IV"}


def test_chromatic_chord_share():
    # WHY: DIATONIC_MAJOR = {"I","ii","iii","IV","V","vi"}; bVII (a borrowed
    # chord, Bb major in the key of C) is not in that set, so 1 chromatic
    # chord out of 4 total gives an exact 0.25 share.
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MAJ, F_MAJ, G_MAJ, BB_MAJ])
    out, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=segs)
    assert labels == ["I", "IV", "V", "bVII"]
    assert out["chromatic_chord_share"] == pytest.approx(0.25)


def test_chromatic_chord_share_mode_aware_minor_key():
    # WHY: chord_metrics() previously ignored its own `mode` argument and
    # always tested labels against DIATONIC_MAJOR, so a minor-key song's own
    # tonic/subdominant/dominant/mediant chords (i, iv, v, bVII -- all
    # genuinely diatonic IN A MINOR KEY) were counted as "chromatic" purely
    # for being lowercase/flatted labels. That made chromatic_chord_share a
    # near-binary major/minor detector rather than a chromaticism measure
    # (holdout: major-key mean 0.055, minor-key mean 0.907 -- see
    # reports/holdout_validation.md). With mode="minor", these four labels
    # must now all be treated as diatonic (share == 0.0).
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MIN, F_MIN, G_MIN, BB_MAJ])
    out, labels = hitmetrics.chord_metrics(pm, 0, "minor", segments=segs)
    assert labels == ["i", "iv", "v", "bVII"]
    assert out["chromatic_chord_share"] == pytest.approx(0.0)


def test_chromatic_chord_share_minor_key_still_flags_true_borrowing():
    # WHY: mode-awareness shouldn't make chromatic_chord_share vacuous in the
    # other direction -- a minor-key song using a genuinely borrowed/altered
    # chord (major II, not in DIATONIC_MINOR) must still count as chromatic.
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MIN, D_MAJ, G_MIN, BB_MAJ])
    out, labels = hitmetrics.chord_metrics(pm, 0, "minor", segments=segs)
    assert labels == ["i", "II", "v", "bVII"]
    assert out["chromatic_chord_share"] == pytest.approx(0.25)


def test_chord_metrics_degenerate_empty_segments():
    # WHY: documented behaviour -- an empty segments list means the for-loop
    # never runs, labels stays [], and the "if not labels" branch returns the
    # all-zero dict + empty label list without raising.
    pm = make_pm()
    add_track(pm, "chords", [(60, 0, 1.0), (64, 0, 1.0), (67, 0, 1.0)])
    out, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=[])
    assert out == {"mean_chord_surprise": 0, "n_unique_chords": 0, "chromatic_chord_share": 0}
    assert labels == []


def test_chord_metrics_degenerate_silence():
    # WHY: segments are supplied but no notes fall inside them (a fully
    # silent/instrument-less pm) -- every window's pitch-class weight sums
    # to zero, so each segment is skipped ("continue") and the result is the
    # same all-zero/no-exception fallback as the empty-segments case.
    pm = make_pm()
    out, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=[(0.0, 1.0), (1.0, 2.0)])
    assert out == {"mean_chord_surprise": 0, "n_unique_chords": 0, "chromatic_chord_share": 0}
    assert labels == []


def test_chord_metrics_prefers_named_chords_track_over_melody():
    # WHY: chord_metrics() explicitly prefers tracks literally named
    # "chords"/"bass" over blending in every non-drum instrument (source
    # comment: avoids melody bleed distorting the detected chord). A
    # conflicting note on a "melody"-named track must not change the label.
    pm = make_pm()
    segs = _build_chord_track(pm, [C_MAJ], name="chords")
    add_track(pm, "melody", [(66, 0, 1.0)])  # F# -- foreign to C major, would
    # perturb the pitch-class-weight match if it were blended in.
    _, labels = hitmetrics.chord_metrics(pm, 0, "major", segments=segs)
    assert labels == ["I"]


# ---------------------------------------------------------------------------
# DRUM METRICS
# ---------------------------------------------------------------------------


def _pad_beat_grid(pm, inst, t):
    """Append a quiet, non-kick/snare/hihat pitch note just past a bar
    boundary so pm.get_beats()/get_downbeats() extend their grid to include
    that boundary. Without this, pretty_midi's beat grid stops at the last
    note's end time, which can leave the final bar's downbeat missing and
    undercounts n_bars by one (the documented "off-by-one at file end"
    quirk) -- this helper exists purely to get a clean, unambiguous bar
    count for kicks_per_bar, not to influence any other metric (pitch 100 is
    outside KICK_PITCHES/SNARE_PITCHES/HIHAT_PITCHES)."""
    inst.notes.append(pretty_midi.Note(velocity=1, pitch=100, start=t, end=t + 0.1))


def test_kicks_per_bar_four_on_the_floor_vs_two_per_bar():
    # WHY: at 120bpm 4/4, one bar = 2.0s. Four-on-the-floor (4 kicks/bar)
    # should read ~4.0; a half-time backbeat-simple kick (2/bar) should read
    # ~2.0 and strictly less than the four-per-bar case. n_bars is derived
    # from pm.get_downbeats(), whose count can be off by one depending on
    # exactly where the last note ends -- _pad_beat_grid() removes that
    # ambiguity here, but we still use a tolerance (not exact equality) since
    # this is a documented soft spot, not a guarantee.
    pm4 = make_pm()
    times4 = [bar * 2.0 + i * 0.5 for bar in range(4) for i in range(4)]
    inst4 = add_track(pm4, "drums", notes_at(36, times4, dur=0.1), is_drum=True)
    _pad_beat_grid(pm4, inst4, 8.05)
    kpb4 = hitmetrics.drum_metrics(pm4)["kicks_per_bar"]
    assert kpb4 == pytest.approx(4.0, abs=0.35)

    pm2 = make_pm()
    times2 = [bar * 2.0 + i * 1.0 for bar in range(4) for i in range(2)]
    inst2 = add_track(pm2, "drums", notes_at(36, times2, dur=0.1), is_drum=True)
    _pad_beat_grid(pm2, inst2, 8.05)
    kpb2 = hitmetrics.drum_metrics(pm2)["kicks_per_bar"]
    assert kpb2 == pytest.approx(2.0, abs=0.35)

    assert kpb2 < kpb4


def test_snare_backbeat_score_exact():
    # WHY: snare_backbeat_score is the fraction of snare onsets landing on
    # beat 2 or 4 of their bar. Snares placed EXACTLY on beats 2 & 4 (0-based
    # beat-within-bar offsets 0.5s and 1.5s at 120bpm) should score exactly
    # 1.0; snares placed on beats 1 & 3 (offsets 0.0s and 1.0s) should score
    # exactly 0.0 -- both are exact ratios of all-hit or all-miss, not
    # approximations.
    pm_on = make_pm()
    on_times = [bar * 2.0 + 0.5 for bar in range(4)] + [bar * 2.0 + 1.5 for bar in range(4)]
    add_track(pm_on, "drums", notes_at(38, on_times, dur=0.1), is_drum=True)
    assert hitmetrics.drum_metrics(pm_on)["snare_backbeat_score"] == pytest.approx(1.0)

    pm_off = make_pm()
    off_times = [bar * 2.0 + 0.0 for bar in range(4)] + [bar * 2.0 + 1.0 for bar in range(4)]
    add_track(pm_off, "drums", notes_at(38, off_times, dur=0.1), is_drum=True)
    assert hitmetrics.drum_metrics(pm_off)["snare_backbeat_score"] == pytest.approx(0.0)


def test_hihat_regularity_even_vs_irregular():
    # WHY: perfectly even 8th-note hats (0.25s apart at 120bpm) have every
    # consecutive interval equal to the median interval, so regularity is
    # exactly 1.0. A deliberately irregular pattern has intervals that
    # deviate from the median well beyond the tolerance band, so regularity
    # must come out strictly below 1.0 (exact fraction not asserted -- only
    # the documented "less regular scores lower" ordering).
    pm_even = make_pm()
    even_times = [i * 0.25 for i in range(16)]
    add_track(pm_even, "drums", notes_at(42, even_times, dur=0.05), is_drum=True)
    assert hitmetrics.drum_metrics(pm_even)["hihat_regularity"] == pytest.approx(1.0)

    pm_irregular = make_pm()
    irregular_times = [0.0, 0.2, 0.5, 0.55, 1.0, 1.5]
    add_track(pm_irregular, "drums", notes_at(42, irregular_times, dur=0.05), is_drum=True)
    assert hitmetrics.drum_metrics(pm_irregular)["hihat_regularity"] < 1.0


def test_drum_metrics_no_drum_track():
    # WHY: a MIDI with no is_drum instrument at all must not crash scoring,
    # AND must not be scored on drums it doesn't have. Empty dict, not an
    # all-zero one -- zero is a real value that scores 0.00 against bands
    # like (2,4). See drum_metrics()'s docstring for what that cost.
    pm = make_pm()
    add_track(pm, "melody", [(60, 0, 0.2), (62, 0.3, 0.2)])
    assert hitmetrics.drum_metrics(pm) == {}


def test_drum_metrics_drum_track_present_but_empty():
    # WHY: same skip applies when a drum-named/is_drum track exists
    # structurally but carries zero notes.
    pm = make_pm()
    add_track(pm, "drums", [], is_drum=True)
    assert hitmetrics.drum_metrics(pm) == {}


def test_drumless_file_is_not_scored_on_drum_metrics(tmp_path):
    # WHY: this is the regression that matters -- drum_metrics() returning
    # {} is only useful if analyze() actually omits the keys downstream.
    # Guards the whole path, not just the helper.
    pm = make_pm()
    add_track(pm, "melody", [(60 + (i % 5), i * 0.25, 0.2) for i in range(24)])
    add_track(pm, "chords", [(48, 0.0, 2.0), (52, 0.0, 2.0), (55, 0.0, 2.0)])
    path = str(tmp_path / "drumless.mid")
    pm.write(path)

    res = hitmetrics.analyze(path)
    for k in ("kicks_per_bar", "snare_backbeat_score",
              "hihat_regularity", "drum_syncopation_index"):
        assert k not in res["metrics"], f"{k} was computed for a drumless file"
        assert k not in res["scores"], f"{k} was scored for a drumless file"


# ---------------------------------------------------------------------------
# DYNAMICS / VELOCITY METRICS
# ---------------------------------------------------------------------------


def test_dynamics_metrics_constant_velocity_returns_empty_dict():
    # WHY: documented "skip, don't fake a value" convention -- constant
    # velocity (every note = 100, >= MIN_NOTES_FOR_VELOCITY_METRICS) must
    # OMIT every key, i.e. return {} exactly, not zeros.
    pm = make_pm()
    inst = add_track(pm, "melody", [(60 + i, i * 0.3, 0.2, 100) for i in range(8)])
    _, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) >= 8
    assert hitmetrics.dynamics_metrics(pm, mono, None) == {}


def test_dynamics_metrics_too_few_notes_returns_empty_dict():
    # WHY: fewer than MIN_NOTES_FOR_VELOCITY_METRICS (8) notes must return {}
    # even though velocity genuinely varies here -- the note-count floor is
    # checked before the degeneracy check.
    pm = make_pm()
    notes = [(60, 0, 0.2, 60), (62, 0.3, 0.2, 80), (64, 0.6, 0.2, 100),
             (65, 0.9, 0.2, 70), (67, 1.2, 0.2, 90)]
    inst = add_track(pm, "melody", notes)
    _, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) < 8
    assert hitmetrics.dynamics_metrics(pm, mono, None) == {}


def test_dynamics_metrics_varied_velocity_range_and_std_dev():
    # WHY: with real velocity variation over >= 8 notes,
    # melody_velocity_range_full_track and melody_velocity_std_dev are
    # exactly max-min and numpy.std of the constructed velocities -- both
    # hand-computable from the input, not observed from the code.
    vels = [50, 60, 70, 80, 90, 80, 70, 60]
    pm = make_pm()
    inst = add_track(pm, "melody", [(60 + i, i * 0.3, 0.2, vels[i]) for i in range(8)])
    _, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) == 8
    out = hitmetrics.dynamics_metrics(pm, mono, None)
    assert out["melody_velocity_range_full_track"] == pytest.approx(max(vels) - min(vels))
    assert out["melody_velocity_std_dev"] == pytest.approx(float(np.std(np.array(vels, dtype=float))))


def test_dynamics_metrics_section_labels_none_omits_section_keys():
    # WHY: without section_labels, the two section-dependent keys must be
    # ABSENT (not present-with-zero) from the returned dict.
    vels = [50, 60, 70, 80, 90, 80, 70, 60]
    pm = make_pm()
    inst = add_track(pm, "melody", [(60 + i, i * 0.3, 0.2, vels[i]) for i in range(8)])
    _, mono = hitmetrics.melody_metrics(inst)
    out = hitmetrics.dynamics_metrics(pm, mono, None)
    assert "chorus_vs_verse_velocity_delta" not in out
    assert "final_chorus_velocity_lift" not in out


def test_dynamics_metrics_chorus_vs_verse_velocity_delta_exact():
    # WHY: with hand-built section_labels and chorus velocities set exactly
    # 10 higher than verse velocities, chorus_vs_verse_velocity_delta (a
    # plain mean(chorus) - mean(verse)) must come out to exactly 10.0.
    verse_times = [0.0, 0.4, 0.8, 1.2]
    chorus_times = [2.0, 2.4, 2.8, 3.2]
    notes = [(60, t, 0.2, 70) for t in verse_times] + [(60, t, 0.2, 80) for t in chorus_times]
    pm = make_pm()
    inst = add_track(pm, "melody", notes)
    _, mono = hitmetrics.melody_metrics(inst)
    assert len(mono) == 8
    section_labels = [(0.0, 2.0, "verse"), (2.0, 4.0, "chorus")]
    out = hitmetrics.dynamics_metrics(pm, mono, section_labels)
    assert out["chorus_vs_verse_velocity_delta"] == pytest.approx(10.0)
    # Only one chorus section exists, so final_chorus_velocity_lift (which
    # needs >= 2 chorus sections to compare "last" vs "earlier") must be
    # absent, not zero.
    assert "final_chorus_velocity_lift" not in out


def test_velocity_is_degenerate():
    # WHY: _velocity_is_degenerate() is True either for constant velocity
    # OR for too few notes (< MIN_NOTES_FOR_VELOCITY_METRICS), and False
    # only when both a real spread AND enough notes are present.
    assert hitmetrics._velocity_is_degenerate([100] * 10) is True  # constant, count ok
    varied_enough = [50, 60, 70, 80, 90, 80, 70, 60]  # 8 varied values
    assert hitmetrics._velocity_is_degenerate(varied_enough) is False
    short_varied = [60, 80, 100]  # varied but only 3 -- fails the count floor
    assert hitmetrics._velocity_is_degenerate(short_varied) is True


if __name__ == "__main__":
    import pytest as _pytest
    sys.exit(_pytest.main([__file__, "-v"]))
