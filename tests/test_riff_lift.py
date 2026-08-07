#!/usr/bin/env python3
"""
tests/test_riff_lift.py -- acceptance gate for scripts/riff_lift.py (T2 of
reports/theory_analysis_design.md).

Covers the task's acceptance criteria against the canonical
data/track_v8.mid plus unit checks on the pinned chromatic-spelling table
and the raw (no-MIDI-file) API path:

  1. key detection (C major -- cross-checked against compose_v8.py's own
     hand-authored constants), melody-track selection, 392 melody records
  2. the first hook's lifted scale-degree stream matches compose_v8.HOOK_A
     converted by hand: pitches [67,67,64,69,72,67,69,69] in C major ->
     degrees [5,5,3,6,1,5,6,6], all inflection 0, with the octave bump on
     the 72
  3. chord join: first chord = C major triad (I) -> chordRootSd=1,
     chordType=5; G over C -> intervalAboveChordRoot=4 (fifth above root in
     the 0-6 diatonic-steps convention); plus a chromatic-root join (bVII
     -> chordRootSd=7, chordRootInflection=-1)
  4. melody-only lift runs clean with every chord field None
  5. spelling-table and raw-API unit checks (b7/b6/#4 in major, #7 in
     minor; chord_name events; explicit tempo_bpm beat grid)

Run: python3 tests/test_riff_lift.py   (also pytest-compatible)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
# compose_v8 was relocated to legacy/ by B-15 (it is a hand-authored fork, not
# the shipped composer); this test uses its constants as ground-truth fixtures.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "legacy"))

import compose_v8
from riff_lift import DEGREE_SPELLING, lift_midi_file, lift_riff

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
TRACK_V8 = os.path.join(DATA_DIR, "track_v8.mid")

# Ground truth from compose_v8.py's own hand-authored constants:
# CH['I'] = [60, 64, 67] -- a C major triad on the tonic, i.e. the piece is
# authored in C major; and HOOK_A's first 8 pitches, converted by hand:
# 67=G(5), 67=G(5), 64=E(3), 69=A(6), 72=C(1, up an octave), 67=G(5),
# 69=A(6), 69=A(6).
EXPECTED_TONIC_PC = compose_v8.CH["I"][0] % 12          # 60 % 12 = 0 = C
HOOK_A_FIRST8_PITCHES = [p for p, _ in compose_v8.HOOK_A][:8]
HOOK_A_FIRST8_DEGREES = [5, 5, 3, 6, 1, 5, 6, 6]


def _lifted():
    if not hasattr(_lifted, "cache"):
        _lifted.cache = lift_midi_file(TRACK_V8)
    return _lifted.cache


def test_key_track_and_count():
    """Acceptance 1: C major, 'melody' track selected, 392 records."""
    records, meta = _lifted()
    assert meta["tonic_pc"] == EXPECTED_TONIC_PC, meta
    assert meta["mode"] == "major", meta
    assert meta["melody_track_name"] == "melody", meta
    assert len(records) == 392, len(records)
    print(f"  key: pc {meta['tonic_pc']} {meta['mode']} (expected tonic pc "
          f"{EXPECTED_TONIC_PC} from compose_v8.CH['I'])  "
          f"track: {meta['melody_track_name']}  records: {len(records)}")


def test_hook_a_degree_stream():
    """Acceptance 2: first 8 lifted records reproduce HOOK_A's hand-converted
    degrees with zero chromatic inflection."""
    records, _ = _lifted()
    first8 = records[:8]
    got_sd = [r["sd"] for r in first8]
    got_infl = [r["inflection"] for r in first8]
    got_pitch = [r["octave"] * 12 + 12 + r["pc"] for r in first8]
    assert got_pitch == HOOK_A_FIRST8_PITCHES, (got_pitch, HOOK_A_FIRST8_PITCHES)
    assert got_sd == HOOK_A_FIRST8_DEGREES, (got_sd, HOOK_A_FIRST8_DEGREES)
    assert got_infl == [0] * 8, got_infl
    # the 72 (high C) sits an octave above the opening 67 (G4, octave 4)
    assert first8[0]["octave"] == 4 and first8[4]["octave"] == 5, first8
    print("  first-8 lifted records (pitch -> sd/inflection):")
    for r, p in zip(first8, got_pitch):
        print(f"    bar {r['bar']} beat {r['beatInBar']:>4} pitch {p} -> "
              f"sd {r['sd']} inflection {r['inflection']} octave {r['octave']}")


def test_chord_join():
    """Acceptance 3: first chord (C major triad, I) joins with chordRootSd=1;
    G over C gives intervalAboveChordRoot=4 (root=0 ... fifth=4 in the 0-6
    diatonic-steps-above-root convention). Also: the bVII bar joins with the
    chromatic-root spelling chordRootSd=7, chordRootInflection=-1."""
    records, meta = _lifted()
    assert meta["n_chord_events"] > 0, meta
    first = records[0]
    assert first["chordRootSd"] == 1, first
    assert first["chordType"] == 5, first          # Theorytab convention: 5 = triad
    assert first["chordQuality"] == "maj", first
    assert first["chordBorrowed"] is None and first["chordApplied"] is None, first
    assert first["intervalAboveChordRoot"] == 4, first
    print(f"    first note: sd {first['sd']} over chordRootSd "
          f"{first['chordRootSd']} (type {first['chordType']}, "
          f"{first['chordQuality']}) -> intervalAboveChordRoot "
          f"{first['intervalAboveChordRoot']}")
    # chorus loop is I-V-vi-bVII (compose_v8.SECTIONS): find a record joined
    # to the bVII chord (track_v8's chord track anticipates it by a half
    # beat, so it first sounds at bar 2, beat 3.5)
    bvii = [r for r in records if r["chordRootSd"] == 7]
    assert bvii, "no bVII joins found"
    assert all(r["chordRootInflection"] == -1 for r in bvii), bvii[0]
    assert all(r["chordQuality"] == "maj" for r in bvii), bvii[0]
    print(f"    bVII joins: {len(bvii)} records, chordRootSd=7 "
          f"chordRootInflection=-1 (first at bar {bvii[0]['bar']} beat "
          f"{bvii[0]['beatInBar']})")
    # every record's isChordTone/chordFactor left for nct_classify.py
    assert all(r["isChordTone"] is None and r["chordFactor"] is None
               for r in records)


def test_melody_only_lift():
    """Acceptance 4: no chords -> every chord field None, nothing crashes."""
    records, meta = lift_midi_file(TRACK_V8, use_chords=False)
    assert len(records) == 392, len(records)
    assert meta["n_chord_events"] == 0, meta
    chord_keys = ["chordRootSd", "chordType", "chordInversion",
                  "chordBorrowed", "chordApplied", "chordRootInflection",
                  "chordQuality", "intervalAboveChordRoot"]
    for r in records:
        for k in chord_keys:
            assert r[k] is None, (k, r)
    print(f"    {len(records)} records, all {len(chord_keys)} chord fields None")


def test_spelling_table_and_raw_api():
    """Acceptance 5 (unit level): the pinned chromatic-spelling table on the
    documented convention cases, and the raw lift_riff() API with explicit
    tempo_bpm, chord_name events, and a forced key."""
    # convention table (provenance: corpus inflection counts, see riff_lift
    # docstring): major pc10=b7, pc8=b6, pc6=#4, pc3=b3, pc1=#1;
    # minor pc11=#7, pc9=#6, pc6=b5, pc4=#3, pc1=b2
    assert DEGREE_SPELLING["major"][10] == (7, -1)
    assert DEGREE_SPELLING["major"][8] == (6, -1)
    assert DEGREE_SPELLING["major"][6] == (4, +1)
    assert DEGREE_SPELLING["major"][3] == (3, -1)
    assert DEGREE_SPELLING["major"][1] == (1, +1)
    assert DEGREE_SPELLING["minor"][11] == (7, +1)
    assert DEGREE_SPELLING["minor"][9] == (6, +1)
    assert DEGREE_SPELLING["minor"][6] == (5, -1)
    assert DEGREE_SPELLING["minor"][4] == (3, +1)
    assert DEGREE_SPELLING["minor"][1] == (2, -1)

    # raw API: Bb over an Am chord in C major at 120 bpm (0.5 s/beat)
    melody = [
        {"pitch": 70, "start": 0.0, "dur": 0.5},   # Bb -> b7
        {"pitch": 60, "start": 2.5, "dur": 0.5},   # C in bar 1, beat 1
    ]
    chords = [{"start": 0.0, "end": 2.0, "chord_name": "Am"}]
    recs = lift_riff(melody, chords, tempo_bpm=120, meter=(4, 4),
                     key=(0, "major"))
    r0, r1 = recs
    assert (r0["sd"], r0["inflection"]) == (7, -1), r0          # Bb = b7
    assert r0["chordRootSd"] == 6 and r0["chordQuality"] == "min", r0
    assert r0["chordType"] == 5, r0
    assert r0["intervalAboveChordRoot"] == (7 - 6) % 7 == 1, r0  # b7 over vi
    assert (r0["bar"], r0["beatInBar"], r0["durBeats"]) == (0, 0.0, 1.0), r0
    # second note falls outside the chord event -> chord fields None
    assert r1["chordRootSd"] is None and r1["intervalAboveChordRoot"] is None, r1
    assert (r1["bar"], r1["beatInBar"]) == (1, 1.0), r1
    # pinned-contract keys all present on every record
    contract = {"sd", "inflection", "pc", "octave", "bar", "beatInBar",
                "durBeats", "isRest", "chordRootSd", "chordType",
                "chordInversion", "chordBorrowed", "chordApplied",
                "intervalAboveChordRoot", "isChordTone", "chordFactor"}
    assert contract <= set(r0.keys()), contract - set(r0.keys())
    print("    spelling table + raw-API/chord_name path + contract keys OK")


if __name__ == "__main__":
    tests = [test_key_track_and_count, test_hook_a_degree_stream,
             test_chord_join, test_melody_only_lift,
             test_spelling_table_and_raw_api]
    for t in tests:
        print(f"[{t.__name__}]")
        t()
        print("  PASS")
    print(f"\nAll {len(tests)} tests passed.")
