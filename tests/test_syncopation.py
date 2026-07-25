"""Regression coverage for the syncopation grid fix (2026-07-24).

Two independent defects made syncopation_index the only metric whose n=22
Theorytab corpus and 141-song Billboard holdout were near-disjoint (see
reports/syncopation_investigation.md):

  1. scripts/sheetsage_to_midi.py wrote a flat 120 BPM tempo map while placing
     notes at the song's real (non-120) recording seconds, so pretty_midi's
     beat grid drifted against the music and the 16th-note buckets were wrong.
     It also kept absolute recording times, so bar phase and duration were off.

  2. scripts/hitmetrics._syncopation_from_onsets quantised onsets on a single
     median seconds-per-beat and anchored position 0 at beats[0] (assumed a
     downbeat), which drifted on multi-tempo files and mis-phased pickups.

These tests pin the theoretically-correct value of the LHL index on hand-built
patterns, and assert the converter now writes self-consistent MIDI whose
beat grid reproduces the annotation and whose metric matches a pure beat-space
computation that never touches seconds or MIDI.
"""

import json
import os
import sys

import numpy as np
import pretty_midi
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import hitmetrics as H          # noqa: E402
import sheetsage_to_midi as S   # noqa: E402

W16 = [4, 0, 1, 0, 2, 0, 1, 0, 3, 0, 1, 0, 2, 0, 1, 0]


def _sync_beatspace(sixteenth_positions):
    """Reference LHL syncopation over absolute 16th positions -- the exact
    algorithm of _syncopation_from_onsets but fed integer positions directly,
    so it has zero timing ambiguity. This is the ground truth the MIDI path
    must reproduce."""
    s = set(sixteenth_positions)
    if not s:
        return 0.0
    events = 0.0
    for pos in s:
        w = W16[pos % 16]
        nxt = pos + 1
        for k in range(1, 17):
            if W16[(pos + k) % 16] > w:
                nxt = pos + k
                break
        if nxt not in s and w < 4:
            events += (4 - w) / 4.0
    return events / max(len(s), 1)


def _pm_at_positions(positions, bpm=120.0):
    """Build a single-tempo melody PrettyMIDI with one note per given 16th
    position (0 == downbeat). Beat = 60/bpm s; sixteenth = beat/4."""
    six = (60.0 / bpm) / 4.0
    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    inst = pretty_midi.Instrument(program=0, name="melody")
    for p in positions:
        t = p * six
        inst.notes.append(pretty_midi.Note(100, 67, float(t), float(t) + six * 0.5))
    pm.instruments.append(inst)
    return pm


# --------------------------------------------------------------------------
# 1. Hand-computed LHL values on controlled patterns
# --------------------------------------------------------------------------

# NOTE on the trailing-bar effect: positions are ABSOLUTE along the timeline,
# so the "next stronger position" after the last bar's late slots is position
# 16 -- the downbeat of a bar that never happens. A pattern that stops before
# that downbeat therefore always books its final events. This is inherent to
# the (unchanged) LHL event rule, not to the grid fix; the values below are
# hand-derived from it, slot by slot.
@pytest.mark.parametrize("positions,expected", [
    # {0,4,8,12} four on-beat onsets. pos0 w4 -> exempt. pos4 w2 -> next
    # stronger is pos8 (w3), present -> no event. pos8 w3 -> next stronger is
    # pos16 (w4), absent -> +0.25. pos12 w2 -> next stronger pos16, absent
    # -> +0.50. total 0.75 / 4 onsets = 0.1875
    ([0, 4, 8, 12], 0.1875),
    # every 16th of one bar filled: all interior slots are followed by their
    # stronger slot, so only the four that point past the bar fire --
    # pos8 +0.25, pos12 +0.50, pos14 +0.75, pos15 +1.00 = 2.5 / 16 = 0.15625
    (list(range(16)), 0.15625),
    # {0,3}: pos0 w4 exempt; pos3 w0, next stronger pos4 absent
    # -> +(4-0)/4 = 1.0 ; 1.0 / 2 = 0.5
    ([0, 3], 0.5),
    # {0,14} classic "push" on the 'and' of beat 4: pos14 w1, next stronger is
    # pos16 (the following downbeat), absent -> +(4-1)/4 = 0.75 ; /2 = 0.375
    ([0, 14], 0.375),
])
def test_lhl_known_patterns(positions, expected):
    assert _sync_beatspace(positions) == pytest.approx(expected)
    pm = _pm_at_positions(positions)
    got = H._syncopation_from_onsets(pm, [n.start for n in pm.instruments[0].notes])
    assert got == pytest.approx(expected, abs=1e-9)


def test_sixteenth_positions_match_intended():
    """The MIDI grid must recover the exact integer 16th positions it was
    built from (single tempo, downbeat at t=0)."""
    positions = [0, 3, 7, 10, 14, 16, 20]
    pm = _pm_at_positions(positions)
    got = H._sixteenth_positions(pm, [n.start for n in pm.instruments[0].notes])
    assert sorted(got) == sorted(positions)


def test_tempo_invariance():
    """Syncopation is a metrical-position property: the SAME pattern at 90 or
    150 BPM must score identically (the old median-seconds grid did not
    guarantee this once tempo varied)."""
    positions = [0, 3, 6, 11, 14]
    vals = []
    for bpm in (90.0, 120.0, 150.0):
        pm = _pm_at_positions(positions, bpm=bpm)
        vals.append(H._syncopation_from_onsets(
            pm, [n.start for n in pm.instruments[0].notes]))
    assert max(vals) - min(vals) < 1e-9
    assert vals[0] == pytest.approx(_sync_beatspace(positions))


# --------------------------------------------------------------------------
# 2. Converter self-consistency (the actual bug that caused the disjoint dist)
# --------------------------------------------------------------------------

def _synthetic_entry(bpm, onsets_beats, meter=(4, 4), start_time=17.3):
    """A minimal SheetSage-schema entry: a straight grid at `bpm` beginning at
    an arbitrary absolute recording time, with melody notes on the given beat
    positions. Exercises both defects (non-120 tempo + nonzero start time)."""
    spb = 60.0 / bpm
    n_beats = int(max(onsets_beats)) + 2
    beats = list(range(n_beats + 1))
    times = [start_time + b * spb for b in beats]
    melody = [{"onset": float(b), "offset": float(b) + 0.5,
               "octave": 0, "pitch_class": 0} for b in onsets_beats]
    return {
        "annotations": {
            "melody": melody,
            "harmony": [],
            "meters": [{"beat": 0, "beats_per_bar": meter[0], "beat_unit": meter[1]}],
        },
        "alignment": {"refined": {"beats": beats, "times": times}},
        "hooktheory": {"artist": "t", "song": "s"},
    }


def test_converter_writes_real_tempo(tmp_path):
    """A 96 BPM song must NOT come back as 120 BPM (the original bug)."""
    entry = _synthetic_entry(96.0, [0, 1, 2, 3, 4, 5, 6, 7])
    out = str(tmp_path / "x.mid")
    S.convert_entry("id", entry, out)
    pm = pretty_midi.PrettyMIDI(out)
    beat_len = float(np.median(np.diff(pm.get_beats())))
    assert beat_len == pytest.approx(60.0 / 96.0, abs=2e-3)


def test_converter_zeroes_time_origin(tmp_path):
    """Notes must be re-based so beat 0 is at t=0, not left at the excerpt's
    absolute offset inside the original recording."""
    entry = _synthetic_entry(120.0, [0, 2, 4], start_time=80.9)
    out = str(tmp_path / "x.mid")
    S.convert_entry("id", entry, out)
    pm = pretty_midi.PrettyMIDI(out)
    first = min(n.start for n in pm.instruments[-1].notes)
    assert first == pytest.approx(0.0, abs=1e-3)
    # first downbeat at the very start of the file
    assert float(pm.get_downbeats()[0]) == pytest.approx(0.0, abs=1e-3)


def test_converter_metric_matches_beatspace(tmp_path):
    """End to end: the syncopation read off the converted MIDI equals the
    pure beat-space value, at a non-120 tempo and nonzero recording offset --
    i.e. the metric no longer depends on how the file was timed."""
    onsets = [0, 3, 4, 8, 11, 12, 14]          # a mildly syncopated bar+
    entry = _synthetic_entry(101.0, onsets, start_time=42.5)
    out = str(tmp_path / "x.mid")
    S.convert_entry("id", entry, out)
    pm = pretty_midi.PrettyMIDI(out)
    mel = [i for i in pm.instruments if i.name == "melody"][0]
    got = H._syncopation_from_onsets(pm, [n.start for n in mel.notes])
    truth = _sync_beatspace([int(round(b * 4)) for b in onsets])
    assert got == pytest.approx(truth, abs=1e-6)
