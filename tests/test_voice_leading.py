#!/usr/bin/env python3
"""
tests/test_voice_leading.py -- acceptance gate for scripts/voice_leading.py.

Loads the canonical data/track_v7.mid, reconstructs its chord_events +
melody notes, re-voices the chords via voice_leading.voice_progression(),
writes a new MIDI with ONLY the chords track replaced, and proves via
scripts/hitmetrics.py's own chord_metrics()/analyze() that harmony
inference is byte-for-byte identical before and after -- the hard
requirement from the task spec. Also reports a concrete before/after
voice-leading quality comparison (mean voice movement per transition,
common-tone retention rate) against the original root-position block-chord
approach.

Run: python3 tests/test_voice_leading.py
"""
import os
import sys
from collections import OrderedDict

import pretty_midi

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hitmetrics
from voice_leading import voice_progression

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
SRC = os.path.join(DATA_DIR, "track_v7.mid")
OUT = os.path.join(DATA_DIR, "track_v7_voiced_test.mid")


def load_chord_events(pm):
    """Reconstruct compose_v7.py's own chord_events shape from the
    rendered "chords" track: group notes by (start, end); insertion order
    within a group is root, 3rd, 5th (build()'s `for p in chord` loop),
    which is exactly the order voice_leading.py expects for pitches[0] ==
    root."""
    chords = next(i for i in pm.instruments if i.name == "chords")
    groups = OrderedDict()
    for n in chords.notes:
        key = (round(n.start, 6), round(n.end, 6))
        groups.setdefault(key, []).append(n.pitch)
    return [[s, e, pitches] for (s, e), pitches in groups.items()]


def load_melody_notes(pm):
    mel = next(i for i in pm.instruments if i.name == "melody")
    return [(n.start, n.end, n.pitch) for n in mel.notes]


def voicing_quality(chord_events):
    """Diagnostic: mean |semitone movement| per voice per transition, and
    the fraction of shared-pitch-class voices that stayed on the same
    pitch (common-tone retention rate)."""
    moves, retained, retainable = [], 0, 0
    for i in range(1, len(chord_events)):
        prev = sorted(chord_events[i - 1][2])
        curr = sorted(chord_events[i][2])
        n = min(len(prev), len(curr))
        moves.extend(abs(curr[k] - prev[k]) for k in range(n))
        prev_pcs = set(p % 12 for p in prev)
        curr_pcs = set(p % 12 for p in curr)
        shared = prev_pcs & curr_pcs
        for k in range(n):
            if curr[k] % 12 in shared and prev[k] % 12 in shared:
                retainable += 1
                if curr[k] == prev[k]:
                    retained += 1
    mean_move = sum(moves) / len(moves) if moves else 0.0
    retention = retained / retainable if retainable else 0.0
    return mean_move, retention


def build_voiced_midi(pm, new_chord_events):
    """Copy the original PrettyMIDI, replacing only the "chords"
    instrument's notes with the re-voiced ones. Tempo/melody/drums
    untouched."""
    out = pretty_midi.PrettyMIDI(initial_tempo=float(pm.get_tempo_changes()[1][0])
                                  if len(pm.get_tempo_changes()[1]) else 120.0)
    for inst in pm.instruments:
        if inst.name != "chords":
            out.instruments.append(inst)
    new_chords = pretty_midi.Instrument(0, name="chords")
    for start, end, pitches in new_chord_events:
        for p in pitches:
            new_chords.notes.append(pretty_midi.Note(72, p, start, end))
    out.instruments.append(new_chords)
    return out


def main():
    pm = pretty_midi.PrettyMIDI(SRC)
    chord_events = load_chord_events(pm)
    melody_notes = load_melody_notes(pm)

    voiced_events = voice_progression(chord_events, melody_notes)

    assert len(voiced_events) == len(chord_events)
    for (s0, e0, _), (s1, e1, _) in zip(chord_events, voiced_events):
        assert abs(s0 - s1) < 1e-6 and abs(e0 - e1) < 1e-6, "timing must be untouched"

    out_pm = build_voiced_midi(pm, voiced_events)
    out_pm.write(OUT)

    # --- identity-preservation proof: re-score with hitmetrics.py itself ---
    res_before = hitmetrics.analyze(SRC)
    res_after = hitmetrics.analyze(OUT)

    keys = ["mean_chord_surprise", "n_unique_chords", "chromatic_chord_share"]
    print("=== Identity-preservation check (hitmetrics.chord_metrics via analyze()) ===")
    all_ok = True
    for k in keys:
        b, a = res_before["metrics"][k], res_after["metrics"][k]
        ok = (b == a) if isinstance(b, int) else abs(b - a) < 1e-9
        all_ok &= ok
        print(f"  {k:26} before={b}  after={a}  {'OK' if ok else 'MISMATCH'}")
    rn_ok = res_before["chord_sequence"] == res_after["chord_sequence"]
    all_ok &= rn_ok
    print(f"  {'roman_numeral_sequence':26} {'identical' if rn_ok else 'DIFFERS'}")
    if not rn_ok:
        for i, (b, a) in enumerate(zip(res_before["chord_sequence"], res_after["chord_sequence"])):
            if b != a:
                print(f"    bar {i}: before={b} after={a}")

    # full metrics dict should also be untouched (chord voicing shouldn't
    # move anything melody/rhythm/structure-related)
    full_ok = res_before["metrics"] == res_after["metrics"]
    print(f"  {'full metrics dict':26} {'identical' if full_ok else 'DIFFERS'}")
    all_ok &= full_ok

    print()
    print("=== Voice-leading quality: before (root-position block chords) vs after ===")
    mv_before, ret_before = voicing_quality(chord_events)
    mv_after, ret_after = voicing_quality(voiced_events)
    print(f"  mean |semitone movement| / voice / transition: "
          f"before={mv_before:.2f}  after={mv_after:.2f}")
    print(f"  common-tone retention rate:                     "
          f"before={ret_before:.2%}  after={ret_after:.2%}")

    print()
    if all_ok:
        print("PASS: harmony identity fully preserved.")
    else:
        print("FAIL: harmony identity changed -- see mismatches above.")
        sys.exit(1)


if __name__ == "__main__":
    main()
