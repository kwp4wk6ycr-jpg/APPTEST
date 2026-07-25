#!/usr/bin/env python3
"""
tests/midi_helpers.py -- construction helpers for analytic hitmetrics tests.

The point of these helpers is to build MIDI whose metric values are known
*by construction* from music theory, so tests can assert the theoretically
correct answer rather than pinning whatever the code happens to emit today.
(Several agents are concurrently editing scripts/hitmetrics.py; snapshot
assertions would be obsolete within the hour.)

Nothing here imports hitmetrics -- these are pure builders.
"""
import os
import sys
import tempfile

import pretty_midi

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

DEFAULT_TEMPO = 120.0


def make_pm(tempo=DEFAULT_TEMPO):
    return pretty_midi.PrettyMIDI(initial_tempo=tempo)


def add_track(pm, name, notes, program=0, is_drum=False, velocity=100):
    """notes: iterable of (pitch, start, dur) or (pitch, start, dur, velocity)."""
    inst = pretty_midi.Instrument(program=program, name=name, is_drum=is_drum)
    for n in notes:
        pitch, start, dur = n[0], n[1], n[2]
        vel = int(n[3]) if len(n) > 3 else velocity
        inst.notes.append(
            pretty_midi.Note(velocity=vel, pitch=int(pitch),
                             start=float(start), end=float(start) + float(dur)))
    pm.instruments.append(inst)
    return inst


def seq_notes(pitches, step=0.25, dur=None, start=0.0, velocity=100):
    """A strictly sequential (monophonic, evenly spaced) note list.

    `step` is the inter-onset interval; `dur` defaults to a hair under
    `step` so notes never overlap (overlap would trip the monophonic
    onset-cluster reduction in melody_metrics()).
    """
    dur = step * 0.9 if dur is None else dur
    return [(p, start + i * step, dur, velocity) for i, p in enumerate(pitches)]


def notes_at(pitch, times, dur=0.1, velocity=100):
    """Same pitch struck at each time in `times` -- for drum patterns."""
    return [(pitch, t, dur, velocity) for t in times]


def write_temp_midi(pm, suffix=".mid", sidecars=None):
    """Write `pm` to a temp file and return its path.

    `sidecars`: optional {".chords.json": obj, ".sections.json": obj} written
    alongside as `<path><suffix>` -- the exact naming hitmetrics.py's
    load_chord_ground_truth() / load_section_labels() look for.

    Caller is responsible for the temp dir lifetime; use the `tmp_path`
    pytest fixture with `write_midi_to` instead when you need determinism.
    """
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    pm.write(path)
    if sidecars:
        import json
        for ext, obj in sidecars.items():
            with open(path + ext, "w") as fh:
                json.dump(obj, fh)
    return path


def write_midi_to(pm, tmp_path, name="t.mid", sidecars=None):
    """pytest-friendly variant of write_temp_midi using a tmp_path dir."""
    path = str(tmp_path / name)
    pm.write(path)
    if sidecars:
        import json
        for ext, obj in sidecars.items():
            with open(path + ext, "w") as fh:
                json.dump(obj, fh)
    return path


# --- musical constructs with known-by-construction metric values -----------

# A pure ascending-then-descending arch over a 4/4 bar grid. First half
# strictly rises, second half strictly falls -> arch_score == +1.0.
ARCH_PHRASE = [60, 62, 64, 65, 67, 65, 64, 62]
# Exact mirror -> arch_score == -1.0.
VALLEY_PHRASE = [67, 65, 64, 62, 60, 62, 64, 65]
# Flat: every interval is 0 -> pct_repeated_notes == 1.0, both half-slopes 0.
FLAT_PHRASE = [60] * 8
# Strictly stepwise (all intervals of 1 or 2) -> pct_stepwise_or_repeat == 1.0
STEPWISE_PHRASE = [60, 61, 62, 64, 62, 61, 60, 62]
