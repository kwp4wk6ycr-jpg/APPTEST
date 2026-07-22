#!/usr/bin/env python3
"""
verify_app_parity.py — prove the app's JS engine agrees with hitmetrics.py.

The app (app/hit-lab.html) reimplements the scorer in JavaScript so it can run
with no Python, no server and no install. That reimplementation is exactly the
kind of thing the eagle-eye audit flagged as a drift risk (finding #9: "app and
Python score chords by different methods"), so it needs to be *checked*, not
trusted.

How it works: the app can export a candidate as JSON (its raw melody / chord /
drum events plus the metrics its own JS engine computed). This script rebuilds
that identical music as a pretty_midi object, scores it with the real
scripts/hitmetrics.py, and diffs the two metric sets.

    # in the app: generate, then "export analysis"  (or use --candidate)
    .venv/bin/python scripts/verify_app_parity.py /path/to/candidate.json

The candidate JSON must contain: tempo, melody [[pitch,start,dur]...],
chords [[roman,start,end]...], drums [[kind,start]...], root, and js_metrics.

Known-acceptable divergence: `mean_chord_surprise` / `chromatic_chord_share`
can differ slightly. The app knows its chord symbols exactly; hitmetrics.py
re-derives them from pitch content per bar (or per ground-truth chord segment
for corpus songs). Identical chords therefore land on the same labels but can
be *counted* a different number of times when one chord sustains across bars.
Everything else must match to within tolerance.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pretty_midi  # noqa: E402
import hitmetrics as h  # noqa: E402

# Roman numeral -> semitone offsets above the tonic. Must stay in sync with
# build_app.py's CHORD_TONES (the app voices chords from the same table).
CHORD_TONES = {
    "I": [0, 4, 7], "ii": [2, 5, 9], "iii": [4, 7, 11], "IV": [5, 9, 0],
    "V": [7, 11, 2], "vi": [9, 0, 4], "VII": [11, 3, 6],
    "bVII": [10, 2, 5], "bIII": [3, 7, 10], "bVI": [8, 0, 3],
    "i": [0, 3, 7], "iv": [5, 8, 0], "v": [7, 10, 2],
    "II": [2, 6, 9], "III": [4, 8, 11], "other": [0, 4, 7],
}
DRUM_PITCH = {"kick": 36, "snare": 38, "hat": 42}


def voice_chord(name):
    """Root-position voicing. The table lists the root first, but later tones
    can have a smaller pitch-class number (vi = [9,0,4]); rendering those
    literally puts the wrong note in the bass. Must match the app's
    voiceChord()."""
    tones = CHORD_TONES.get(name, [0, 4, 7])
    out = [tones[0]]
    for t in tones[1:]:
        while t < out[-1]:
            t += 12
        out.append(t)
    return out

# Metrics whose definition legitimately differs (see module docstring).
SOFT = {"mean_chord_surprise", "chromatic_chord_share"}


def rebuild_midi(d, out_path):
    tempo = d["tempo"]
    root_pc = int(d.get("root", 60)) % 12
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    mel = pretty_midi.Instrument(80, name="melody")
    ch = pretty_midi.Instrument(0, name="chords")
    dr = pretty_midi.Instrument(0, is_drum=True, name="drums")

    for pitch, start, dur in d["melody"]:
        mel.notes.append(pretty_midi.Note(92, int(pitch), float(start), float(start) + float(dur)))

    # Each chord gets its own note events, ending slightly early so MIDI tick
    # rounding can't bleed one chord's tones into the next chord's analysis
    # window (compose_v6/v7.py guard the same way with `BAR - 0.02`). Without
    # this, a segment picks up its neighbours' pitch classes and the
    # triad-template match lands on the wrong roman numeral.
    GAP = 0.03
    for name, s, e in d["chords"]:
        s, e = float(s), float(e)
        end = max(s + 0.05, e - GAP)
        for semi in voice_chord(name):
            ch.notes.append(pretty_midi.Note(70, 48 + root_pc + semi, s, end))

    for kind, s in d["drums"]:
        vel = 64 if kind == "hat" else 100
        dr.notes.append(pretty_midi.Note(vel, DRUM_PITCH[kind], float(s), float(s) + 0.05))

    pm.instruments += [mel, ch, dr]
    pm.write(out_path)
    return pm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate", help="JSON exported from the app")
    ap.add_argument("--targets", default="targets_v7",
                    help="target module to score against (default targets_v7)")
    ap.add_argument("--tol", type=float, default=0.02, help="relative tolerance")
    args = ap.parse_args()

    with open(args.candidate) as fh:
        d = json.load(fh)
    if "js_metrics" not in d:
        raise SystemExit("candidate JSON has no 'js_metrics' block")

    targets = __import__(args.targets).TARGETS
    h.TARGETS = targets

    tmp = os.path.join("/tmp", "app_parity_check.mid")
    rebuild_midi(d, tmp)
    res = h.analyze(tmp)
    py, js = res["metrics"], d["js_metrics"]

    print(f"{'metric':30}{'app (JS)':>12}{'hitmetrics.py':>15}   verdict")
    print("-" * 74)
    hard_fail = []
    for k in targets:
        if k not in js or k not in py:
            continue
        a, b = float(js[k]), float(py[k])
        tol = max(args.tol * max(abs(a), abs(b)), args.tol)
        ok = abs(a - b) <= tol
        if ok:
            verdict = "match"
        elif k in SOFT:
            verdict = "differs (expected)"
        else:
            verdict = "MISMATCH"
            hard_fail.append(k)
        print(f"{k:30}{a:>12.3f}{b:>15.3f}   {verdict}")
    print("-" * 74)

    if hard_fail:
        print(f"FAIL — {len(hard_fail)} metric(s) diverge: {', '.join(hard_fail)}")
        return 1
    print("PASS — the app's engine agrees with hitmetrics.py on every metric "
          "whose definition is shared.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
